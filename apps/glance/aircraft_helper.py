#!/usr/bin/env python3
"""Glance aircraft helper — planes visible from a chosen observer viewpoint.

Primary position source: airplanes.live /v2/point/{lat}/{lon}/{radius}
(community ADS-B feed, successor of adsb.lol; richer fields than OpenSky:
aircraft type, registration, speed, RSSI). Destination enrichment:
OpenSky routes API per callsign.

Computes bearing/elevation/distance for every aircraft from a fixed
observer viewpoint (window), filters to those geometrically visible
through the window's azimuth range.

Config via env (the shipped defaults are generic; set your own observer position):
  OBS_LAT, OBS_LON, OBS_ALT_M      observer position (window)
  WINDOW_BEARING_MIN, WINDOW_BEARING_MAX   window azimuth range (deg, 0=N)
  MIN_ELEVATION_DEG                minimum elevation above horizon
  MAX_DISTANCE_KM                  maximum slant-range distance
  MIN_ALT_FT                       ignore aircraft below this altitude (feet)
  QUERY_RADIUS_NM                  airplanes.live point query radius (nm)
  STATES_CACHE_S                   0 = disabled (respect feed rate limits)
  ROUTES_CACHE_S                   per-callsign destination cache
  HTTP_PORT
"""
import json, math, os, re, sys, threading, time, urllib.parse, urllib.request

from helper_common import HelperHandler, TTLCache, http_json, make_server

OBS_LAT = float(os.environ.get("OBS_LAT", 51.5074))
OBS_LON = float(os.environ.get("OBS_LON", -0.1278))
OBS_ALT_M = float(os.environ.get("OBS_ALT_M", "20"))
BEAR_MIN = float(os.environ.get("WINDOW_BEARING_MIN", "110"))
BEAR_MAX = float(os.environ.get("WINDOW_BEARING_MAX", "180"))
MIN_ELEV = float(os.environ.get("MIN_ELEVATION_DEG", "1"))
MAX_KM = float(os.environ.get("MAX_DISTANCE_KM", "80"))
MIN_ALT_FT = float(os.environ.get("MIN_ALT_FT", "500"))
QUERY_RADIUS_NM = float(os.environ.get("QUERY_RADIUS_NM", "45"))
STATES_CACHE_S = float(os.environ.get("STATES_CACHE_S", "600"))
ROUTES_CACHE_S = float(os.environ.get("ROUTES_CACHE_S", "3600"))
PORT = int(os.environ.get("HTTP_PORT", "8787"))
LIVERY_MODE = os.environ.get("LIVERY_MODE", "raw")  # "raw" | "soft" (query param wins)

# --- Feed resilience: airplanes.live primary, OpenSky Network fallback -------
# airplanes.live (adsb.lol lineage) now HTTP-403s open datacenter/everyday IPs
# with "contact us ... your user base" (registration-gated, 2026-08). To stay
# healthy the helper falls back to OpenSky Network's anonymous bbox endpoint,
# which has a free daily credit budget (see x-rate-limit-remaining header).
# Configure:
#   FEEDS                 comma list in priority order: "airplanes.live,opensky"
#   STATES_CACHE_S        cache TTL (s) for the ACTIVE feed (throttles hit rate)
#   OPEN_SKY_RESERVE      stop querying OpenSky when remaining credits <= this,
#                         to avoid draining the whole free daily budget
#   OPEN_SKY_SOFT         when remaining credits drop below this, back off
#                         (multiply cache TTL by OPEN_SKY_BACKOFF)
#   OPEN_SKY_BACKOFF      cache-TTL multiplier under rate pressure
#   OPEN_SKY_BBOX         optional "lamin,lomin,lamax,lomax" override (else
#                         derived from OBS pos + QUERY_RADIUS_NM)
OPEN_SKY_ENABLED = "opensky" in os.environ.get("FEEDS", "airplanes.live,opensky")
OPEN_SKY_RESERVE = int(os.environ.get("OPEN_SKY_RESERVE", "60"))
OPEN_SKY_SOFT = int(os.environ.get("OPEN_SKY_SOFT", "200"))
OPEN_SKY_BACKOFF = float(os.environ.get("OPEN_SKY_BACKOFF", "2.0"))
_open_sky_bbox = None   # set lazily; tuple (lamin, lomin, lamax, lomax)
_open_sky_remaining = None  # last observed x-rate-limit-remaining


R_EARTH_M = 6371000.0
FT_TO_M = 0.3048

_states_cache = {"t": 0, "data": None}
_routes_cache = TTLCache()   # callsign -> (dest_city, dest_icao, origin_city, airline)
_owner_cache = TTLCache()    # hex -> (owner,)
_MISS = object()             # distinguishes a cached None owner from a cache miss
_lock = threading.Lock()

def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * (R_EARTH_M/1000) * math.asin(math.sqrt(a))

def bearing_deg(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1)*math.sin(p2) - math.sin(p1)*math.cos(p2)*math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360

def elevation_deg(obs_alt, ac_alt, ground_km):
    """Line-of-sight elevation with earth curvature correction."""
    d_m = ground_km * 1000.0
    drop = (d_m * d_m) / (2 * R_EARTH_M)
    alt_diff = ac_alt - obs_alt - drop
    return math.degrees(math.atan2(alt_diff, d_m)), alt_diff

def in_azimuth(bearing, lo, hi):
    # handles wrap-around (e.g. 350..10)
    if lo <= hi:
        return lo <= bearing <= hi
    return bearing >= lo or bearing <= hi

def opensky_bbox():
    """Return the OpenSky bbox (lamin, lomin, lamax, lomax) covering the
    configured query radius around the observer (env override wins)."""
    global _open_sky_bbox
    if _open_sky_bbox is not None:
        return _open_sky_bbox
    override = os.environ.get("OPEN_SKY_BBOX")
    if override:
        parts = [float(x) for x in override.split(",")]
        if len(parts) == 4:
            _open_sky_bbox = tuple(parts)
            return _open_sky_bbox
    # radius nm -> km -> degrees (approx), with a little margin
    deg_km = QUERY_RADIUS_NM * 1.852
    dlat = max(0.6, deg_km / 111.0)
    dlon = max(0.8, deg_km / (111.0 * math.cos(math.radians(OBS_LAT))))
    _open_sky_bbox = (OBS_LAT - dlat, OBS_LON - dlon, OBS_LAT + dlat, OBS_LON + dlon)
    return _open_sky_bbox


def _map_opensky_state(st):
    """Map one OpenSky v2 states array element to the airplanes.live `ac` dict
    shape the builder expects. OpenSky reports altitude in METERS (x3.28084 ->
    ft), velocity in m/s (x1.943844 -> kt), vertical rate in m/s (x196.85 ->
    fpm). No type/desc/registration in the bbox feed, so helicopter detection
    and registration metadata degrade gracefully on fallback."""
    def _num(i):
        try:
            v = st[i]
            return float(v) if v is not None else None
        except (IndexError, TypeError, ValueError):
            return None
    alt_baro_m = _num(7)
    alt_geom_m = _num(13)
    vel_ms = _num(9)
    track = _num(10)
    vrate_ms = _num(11)
    seen_raw = _num(4)  # last_contact epoch
    ac = {
        "hex": st[0],
        "flight": (st[1] or "").strip(),
        "lat": _num(6),
        "lon": _num(5),
        "alt_baro": (alt_baro_m * 3.28084) if alt_baro_m is not None else None,
        "alt_geom": (alt_geom_m * 3.28084) if alt_geom_m is not None else None,
        "gs": (vel_ms * 1.943844) if vel_ms is not None else None,
        "track": track,
        "baro_rate": (vrate_ms * 196.8504) if vrate_ms is not None else None,
        "seen": (int(time.time()) - seen_raw) if seen_raw else None,
    }
    return ac


def _fetch_airplanes_live():
    """Return {'ac': [...]} or None on failure (any HTTP status/hard error)."""
    url = (f"https://api.airplanes.live/v2/point/{OBS_LAT}/{OBS_LON}/{QUERY_RADIUS_NM}")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "hermes-glance/0.1"})
        with urllib.request.urlopen(req, timeout=20) as r:
            code = getattr(r, "status", 200)
            if code != 200:
                return None
            return json.loads(r.read().decode())
    except Exception:
        return None


def _fetch_opensky():
    """Return {'ac': [...]} via OpenSky Network anonymous bbox, or None on
    failure / exhausted free budget. Honors x-rate-limit-remaining reserve."""
    global _open_sky_remaining
    if _open_sky_remaining is not None and _open_sky_remaining <= OPEN_SKY_RESERVE:
        return None  # don't drain the free daily budget
    lamin, lomin, lamax, lomax = opensky_bbox()
    url = (f"https://opensky-network.org/api/states/all"
           f"?lamin={lamin}&lomin={lomin}&lamax={lamax}&lomax={lomax}")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "hermes-glance/0.1"})
        with urllib.request.urlopen(req, timeout=25) as r:
            rem = r.headers.get("x-rate-limit-remaining")
            if rem is not None:
                try:
                    _open_sky_remaining = int(rem)
                except ValueError:
                    pass
            body = json.loads(r.read().decode())
    except Exception:
        return None
    states = body.get("states") or []
    acs = [_map_opensky_state(st) for st in states if isinstance(st, list)]
    return {"ac": acs}


def get_aircraft():
    """Fetch aircraft via the ordered feed chain (airplanes.live -> opensky),
    cached. On total failure returns the previous snapshot (stale), or None
    when there is no cache at all."""
    with _lock:
        now = time.time()
        if _states_cache["data"] is not None and (now - _states_cache["t"]) < STATES_CACHE_S:
            return _states_cache["data"]
    feeds = [f.strip() for f in os.environ.get("FEEDS", "airplanes.live,opensky").split(",")]
    data = None
    for feed in feeds:
        if feed == "airplanes.live":
            data = _fetch_airplanes_live()
        elif feed == "opensky" and OPEN_SKY_ENABLED:
            data = _fetch_opensky()
        if data is not None:
            break
    if data is None:
        with _lock:
            return _states_cache["data"]  # stale on failure (may be None)
    with _lock:
        _states_cache["t"] = time.time()
        _states_cache["data"] = data
    return data

def get_dest(callsign):
    """Return (dest_city, dest_icao, origin_city, airline) via adsbdb callsign lookup.
    Cached per callsign; None on any failure."""
    cs = callsign.strip()
    if not cs:
        return None, None, None, None
    cached = _routes_cache.get(cs, ROUTES_CACHE_S)
    if cached is not None:
        return cached
    dest_city = dest_icao = origin_city = airline = None
    try:
        url = "https://api.adsbdb.com/v0/callsign/" + urllib.parse.quote(cs)
        d = http_json(url, timeout=12)
        fr = (d.get("response") or {}).get("flightroute") or {}
        airline = (fr.get("airline") or {}).get("name")
        dest = fr.get("destination") or {}
        org = fr.get("origin") or {}
        if dest.get("iata_code"):
            dest_icao = dest.get("iata_code")
            dest_city = dest.get("municipality")
        if org.get("iata_code"):
            origin_city = org.get("municipality")
    except Exception:
        pass
    _routes_cache.put(cs, (dest_city, dest_icao, origin_city, airline))
    return dest_city, dest_icao, origin_city, airline

def get_owner(hex_id):
    """Return operator/owner name via adsbdb aircraft lookup by Mode-S hex.
    Cached; None on any failure (many GA planes are unknown)."""
    if not hex_id:
        return None
    cached = _owner_cache.get(hex_id, ROUTES_CACHE_S, _MISS)
    if cached is not _MISS:
        return cached[0]
    owner = None
    try:
        url = "https://api.adsbdb.com/v0/aircraft/" + urllib.parse.quote(hex_id)
        d = http_json(url, timeout=12)
        ac = (d.get("response") or {}).get("aircraft") or {}
        owner = ac.get("registered_owner")
    except Exception:
        pass
    _owner_cache.put(hex_id, (owner,))
    return owner

# ICAO -> city for common Canadian airports and destinations; fallback = raw code
AIRPORTS = {
    # Canada
    "CYVR": "Vancouver", "CYXX": "Abbotsford", "CYYJ": "Victoria", "CYXS": "Prince George",
    "CYLW": "Kelowna", "CYYC": "Calgary", "CYEG": "Edmonton", "CYXE": "Saskatoon",
    "CYQR": "Regina", "CYWG": "Winnipeg", "CYYZ": "Toronto", "CYOW": "Ottawa",
    "CYUL": "Montreal", "CYQB": "Quebec City", "CYHZ": "Halifax", "CYYT": "St. John's",
    "CYQX": "Gander", "CZBB": "Boundary Bay", "CYNJ": "Langley",
    "CYCW": "Chilliwack", "CYYF": "Penticton", "CYYQ": "Churchill",
    "CYGK": "Kingston", "CYHM": "Hamilton", "CYKF": "Kitchener",
    "CYXU": "London", "CYAM": "Sault Ste. Marie", "CYQT": "Thunder Bay", "CYFB": "Iqaluit",
    "CYYB": "North Bay", "CYTS": "Timmins",
    # US West / hubs
    "KSEA": "Seattle", "KPDX": "Portland", "KSFO": "San Francisco", "KOAK": "Oakland",
    "KLAX": "Los Angeles", "KSAN": "San Diego", "KLAS": "Las Vegas", "KPHX": "Phoenix",
    "KDEN": "Denver", "KSLC": "Salt Lake City", "KBOI": "Boise",
    "KANC": "Anchorage", "KORD": "Chicago", "KDFW": "Dallas", "KIAH": "Houston",
    "KATL": "Atlanta", "KMSP": "Minneapolis", "KDTW": "Detroit", "KJFK": "New York",
    "KEWR": "Newark", "KBOS": "Boston", "KMIA": "Miami", "KPHL": "Philadelphia",
    "KIAD": "Washington", "KBWI": "Baltimore", "PHNL": "Honolulu", "PHOG": "Kahului",
    "PHKO": "Kona",
    # Asia / Pacific
    "RJAA": "Tokyo (NRT)", "RJTT": "Tokyo (HND)", "RKSI": "Seoul", "RJCC": "Sapporo",
    "RJBB": "Osaka", "ZSPD": "Shanghai", "ZBAA": "Beijing", "VHHH": "Hong Kong",
    "RCTP": "Taipei", "WSSS": "Singapore", "VTBS": "Bangkok", "OMDB": "Dubai",
    "VIDP": "Delhi", "VABB": "Mumbai", "NZAA": "Auckland", "YSSY": "Sydney",
    "YMML": "Melbourne", "YBBN": "Brisbane",
    # Europe
    "EGLL": "London", "LFPG": "Paris", "EDDF": "Frankfurt", "EHAM": "Amsterdam",
    "LSZH": "Zurich", "EDDM": "Munich", "EKCH": "Copenhagen", "EFHK": "Helsinki",
    "ESSA": "Stockholm", "EIDW": "Dublin", "LEMD": "Madrid", "LEBL": "Barcelona",
    "LIRF": "Rome", "LTFM": "Istanbul", "LOWW": "Vienna", "EGPH": "Edinburgh",
    "EGKK": "London Gatwick", "LPPT": "Lisbon", "ENGM": "Oslo", "EBBR": "Brussels",
    # Mexico / Caribbean
    "MMMX": "Mexico City", "MMUN": "Cancun", "MMGL": "Guadalajara", "MDPC": "Punta Cana",
    "MDSD": "Santo Domingo", "MKJP": "Kingston", "TJSJ": "San Juan",
}

def city_for(icao):
    if not icao:
        return None
    return AIRPORTS.get(icao.upper(), icao.upper())

# Airline/operator livery colors (primary + accent) keyed by name fragments.
# Order matters: multi-word keys match as substrings, single-word keys match
# whole words only (so "ana" never matches "...Atlantic").
LIVERIES = [
    (("air canada",), "Air Canada", "#d40f14", "#e8e8e8"),
    (("westjet", "west jet"), "WestJet", "#b50028", "#00a9e0"),
    (("porter",), "Porter Airlines", "#cf142b", "#ffffff"),
    (("flair",), "Flair Airlines", "#e31c1c", "#3b3b3b"),
    (("delta",), "Delta Air Lines", "#c8102e", "#0a2240"),
    (("united",), "United Airlines", "#002244", "#f5a623"),
    (("american",), "American Airlines", "#0078d2", "#e8e8e8"),
    (("alaska",), "Alaska Airlines", "#00315e", "#00a9e0"),
    (("southwest",), "Southwest Airlines", "#c40e2e", "#ffc72c"),
    (("jetblue",), "JetBlue", "#003876", "#00a8e1"),
    (("spirit",), "Spirit Airlines", "#5c1f06", "#fce300"),
    (("skywest",), "SkyWest", "#002d62", "#c8102e"),
    (("lufthansa",), "Lufthansa", "#002855", "#f0ab00"),
    (("klm",), "KLM", "#00a1de", "#006b9e"),
    (("british",), "British Airways", "#075aaa", "#e8e8e8"),
    (("air france",), "Air France", "#002157", "#ff0033"),
    (("emirates",), "Emirates", "#d71921", "#f9bf3b"),
    (("qatar",), "Qatar Airways", "#6d1e3b", "#e8e8e8"),
    (("etihad",), "Etihad Airways", "#7b2d26", "#e8e8e8"),
    (("qantas",), "Qantas", "#e0001b", "#5a3a8c"),
    (("virgin",), "Virgin Atlantic", "#e10a0a", "#e8e8e8"),
    (("singapore",), "Singapore Airlines", "#d71921", "#f2c86b"),
    (("cathay",), "Cathay Pacific", "#006d5b", "#e8e8e8"),
    (("japan airlines", "jal"), "Japan Airlines", "#d62f2f", "#e8e8e8"),
    (("ana",), "ANA", "#002da1", "#e8e8e8"),
    (("korean air",), "Korean Air", "#00256b", "#e74a2f"),
    (("asiana",), "Asiana Airlines", "#c2262f", "#e8e8e8"),
    (("eva air",), "EVA Air", "#5e6b74", "#2e7c31"),
    (("china eastern",), "China Eastern", "#1e3a8a", "#d7000f"),
    (("china southern",), "China Southern", "#003366", "#f2a900"),
    (("air china",), "Air China", "#a81e22", "#e8e8e8"),
    (("hainan",), "Hainan Airlines", "#b5152b", "#e8e8e8"),
    (("xiamen",), "XiamenAir", "#003087", "#d52b1e"),
    (("philippine",), "Philippine Airlines", "#0032a0", "#e8e8e8"),
    (("turkish",), "Turkish Airlines", "#c8102e", "#e8e8e8"),
    (("fiji",), "Fiji Airways", "#0085ca", "#e31b23"),
    (("hawaiian",), "Hawaiian Airlines", "#8b1d41", "#e8e8e8"),
    (("icelandair",), "Icelandair", "#003a70", "#b02e26"),
    (("aeromexico",), "Aeroméxico", "#c8a200", "#003a60"),
    (("avianca",), "Avianca", "#c2102b", "#f5c400"),
    (("copa",), "Copa Airlines", "#e0002d", "#e8e8e8"),
    (("air new zealand",), "Air New Zealand", "#171c8f", "#00b6c6"),
]
LIVERY_FALLBACK = {"name": "Unknown", "primary": "#a89984", "accent": "#a89984", "source": "default"}

# External livery extension: liveries.json next to this file adds/overrides entries.
# Format: {"id": {"keys": ["alias"...], "name": "Display", "primary": "#hex", "accent": "#hex"}}
# Single-word keys match whole words only; multi-word keys match as substrings
# (same rules as the built-in table). Inserted first, so they win on ties.
_LIVERY_EXT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "liveries.json")
try:
    with open(_LIVERY_EXT) as _f:
        for _lid, _entry in json.load(_f).items():
            LIVERIES.insert(0, (tuple(_entry.get("keys") or [_lid]),
                                _entry.get("name") or _lid,
                                _entry["primary"], _entry["accent"]))
except (OSError, ValueError, KeyError, TypeError) as _e:
    print(f"WARNING: liveries.json failed to load ({type(_e).__name__}: {_e}); "
          f"only built-in liveries active", file=sys.stderr, flush=True)

def resolve_livery(text):
    """Return {'name','primary','accent','source'} for an airline/operator name, or None."""
    if not text:
        return None
    low = text.lower()
    words = set(re.sub(r"[^a-z0-9 ]", " ", low).split())
    for keys, name, primary, accent in LIVERIES:
        for k in keys:
            if " " in k:
                if k in low:
                    return {"name": name, "primary": primary, "accent": accent, "source": "livery"}
            else:
                if k in words:
                    return {"name": name, "primary": primary, "accent": accent, "source": "livery"}
    return None

# Unknown-operator capture: operators that resolve to no livery get logged once
# (deduped per process) so the color base can grow from real feed evidence.
_UNKNOWN_LOG = os.environ.get("UNKNOWN_OPERATORS_LOG", "/app/unknown-operators.log")
_seen_unknown = set()

def log_unknown_operator(text):
    if not text or text in _seen_unknown:
        return
    _seen_unknown.add(text)
    try:
        with open(_UNKNOWN_LOG, "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass

COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]

def compass_dir(brg):
    return COMPASS[int(round(brg / 22.5)) % 16]

def rgb_to_hsl(r, g, b):
    r, g, b = r / 255.0, g / 255.0, b / 255.0
    mx, mn = max(r, g, b), min(r, g, b)
    l = (mx + mn) / 2
    if mx == mn:
        return 0.0, 0.0, l
    d = mx - mn
    s = d / (2 - mx - mn) if l > 0.5 else d / (mx + mn)
    if mx == r:
        h = (g - b) / d + (6 if g < b else 0)
    elif mx == g:
        h = (b - r) / d + 2
    else:
        h = (r - g) / d + 4
    return h / 6, s, l

def hsl_to_hex(h, s, l):
    def hue2rgb(p, q, t):
        if t < 0: t += 1
        if t > 1: t -= 1
        if t < 1 / 6: return p + (q - p) * 6 * t
        if t < 1 / 2: return q
        if t < 2 / 3: return p + (q - p) * (2 / 3 - t) * 6
        return p
    if s == 0:
        r = g = b = l
    else:
        q = l * (1 + s) if l < 0.5 else l + s - l * s
        p = 2 * l - q
        r = hue2rgb(p, q, h + 1 / 3)
        g = hue2rgb(p, q, h)
        b = hue2rgb(p, q, h - 1 / 3)
    return "#{:02x}{:02x}{:02x}".format(round(r * 255), round(g * 255), round(b * 255))

def soften_color(hexcolor):
    """Gruvbox-friendly livery: desaturate ~45% and pull lightness into the
    mid-range that reads well on the Glance dark theme."""
    hexc = hexcolor.lstrip("#")
    r = int(hexc[0:2], 16); g = int(hexc[2:4], 16); b = int(hexc[4:6], 16)
    h, s, l = rgb_to_hsl(r, g, b)
    s2 = min(1.0, s * 0.55)
    l2 = max(0.32, min(0.60, 0.35 + (l - 0.35) * 0.6))
    return hsl_to_hex(h, s2, l2)


def side_of_window(brg):
    """Left/right of the window's azimuth center, as seen looking out."""
    center = (BEAR_MIN + BEAR_MAX) / 2
    off = ((brg - center + 180) % 360) - 180
    if abs(off) < 8:
        return "almost dead center"
    return "left of center" if off < 0 else "right of center"

def motion_hint(track, brg):
    """Approaching / moving away / passing, from heading vs line of sight."""
    if not isinstance(track, (int, float)):
        return ""
    diff = abs(((track - brg + 180) % 360) - 180)
    if diff >= 120:
        return "coming closer"
    if diff <= 60:
        return "moving away"
    return "passing across your view"

# Rotorcraft ICAO type designators (Doc 8643). Backstop signals: ADS-B
# emitter category "A7" (rotorcraft) and desc keywords. List covers common
# civil/military types; unknown types are caught by category/desc anyway.
HELI_TYPES = {
    # Robinson
    "R22", "R44", "R66",
    # Bell
    "B06", "B07", "B08", "B09", "B12", "B17", "B20", "B23", "B25", "B30",
    "B35", "B40", "B41", "B47", "B49", "B50", "UH1",
    # Sikorsky
    "S58", "S61", "S62", "S64", "S65", "S70", "S76", "S92", "UH60", "CH53",
    # Airbus / Eurocopter
    "AS32", "AS33", "AS50", "AS55", "AS65", "EC20", "EC30", "EC35", "EC45",
    "EC55", "H120", "H125", "H130", "H135", "H145", "H155", "H160", "H175",
    "H215", "H225", "SA31", "SA33", "SA34", "SA36",
    # Leonardo / AgustaWestland
    "A109", "A119", "A139", "A149", "A169", "A189",
    # MD Helicopters
    "MD5", "MD6", "MD9", "M60",
    # Boeing / military rotorcraft + tiltrotors
    "CH47", "V22",
    # Hughes / Schweizer
    "H269",
}

# Whole-word tokens that only appear in rotorcraft descriptions (safe:
# no fixed-wing desc uses these as standalone words — "BELLANCA" never
# trips "BELL" because token matching is exact).
HELI_DESC_WORDS = {"HELICOPTER", "ROTORCRAFT", "AUTOGYRO", "ROBINSON",
                   "SIKORSKY", "EUROCOPTER", "AGUSTA", "ENSTROM", "KAMOV",
                   "BELL", "HUGHES"}

def is_helicopter(type_code, desc, category):
    """True when an aircraft is a rotorcraft: ADS-B category A7, an ICAO
    type designator in the rotorcraft set, or a rotorcraft-only word in the
    description (token match so 'BELLANCA' never trips 'BELL')."""
    if category == "A7":
        return True
    if type_code and type_code.upper() in HELI_TYPES:
        return True
    if desc:
        d = desc.upper()
        if "HELICOPTER" in d or "ROTORCRAFT" in d or "AUTOGYRO" in d:
            return True
        if set(d.split()) & HELI_DESC_WORDS:
            return True
    return False

CALLSIGN_RE = re.compile(r"^[A-Z0-9]{2,4}[0-9]{1,4}$")

def is_callsign_like(text):
    """True when a string looks like an ATC callsign (e.g. ACA123, DLH4567)
    rather than a registration (C-FEGI, N12345, G-EZBB)."""
    return bool(CALLSIGN_RE.match(text or ""))

def build_aircraft(mode="raw", sort="distance"):
    """Build the aircraft response payload.

    sort: "distance" (default), "bearing" or "altitude" — query param ?sort=
    picks the ordering; unknown values fall back to distance."""
    data = get_aircraft()
    if data is None:
        # feed is unreachable and we have no cached snapshot at all -> error
        return {"count": 0, "heli_count": 0, "aircraft": [], "helicopters": [],
                "error": "feed unavailable",
                "view": {"lat": OBS_LAT, "lon": OBS_LON, "bearing": [BEAR_MIN, BEAR_MAX]},
                "source": "airplanes.live", "next_update_s": 0,
                "next_update_epoch": 0}
    ac = (data or {}).get("ac") or []
    out = []
    for a in ac:
        try:
            lat, lon = a.get("lat"), a.get("lon")
            alt_baro = a.get("alt_baro")   # feet; "ground" string when on ground
            alt_geom = a.get("alt_geom")   # feet
            gs = a.get("gs")               # knots
        except (AttributeError, TypeError):
            continue
        # altitude: prefer geometric, fallback baro; skip "ground"/None
        if isinstance(alt_geom, (int, float)) and alt_geom:
            alt_ft = float(alt_geom)
        elif isinstance(alt_baro, (int, float)) and alt_baro:
            alt_ft = float(alt_baro)
        else:
            continue
        if alt_ft < MIN_ALT_FT:
            continue
        if lat is None or lon is None:
            continue
        alt_m = alt_ft * FT_TO_M
        dist = haversine_km(OBS_LAT, OBS_LON, lat, lon)
        if dist > MAX_KM:
            continue
        brg = bearing_deg(OBS_LAT, OBS_LON, lat, lon)
        if not in_azimuth(brg, BEAR_MIN, BEAR_MAX):
            continue
        elev, _ = elevation_deg(OBS_ALT_M, alt_m, dist)
        if elev < MIN_ELEV:
            continue
        callsign = (a.get("flight") or "").strip()
        hex_id = a.get("hex")
        dest_city, dest_icao, origin_city, airline = get_dest(callsign) if callsign else (None, None, None, None)
        own_op = a.get("ownOp") or None
        owner = own_op if own_op else (get_owner(hex_id) if hex_id else None)
        # livery colors: match airline name first, fall back to operator
        livery = resolve_livery(airline or owner)
        if livery is None:
            livery = dict(LIVERY_FALLBACK)
            livery["name"] = airline or owner or callsign or "Unknown"
        if mode == "soft" and livery.get("source") != "default":
            livery = dict(livery)
            livery["primary"] = soften_color(livery["primary"])
            livery["accent"] = soften_color(livery["accent"])
        if livery.get("source") == "default":
            log_unknown_operator(airline or owner or callsign or "")
        vr = a.get("baro_rate")
        vert_disp = ""
        tip_vertical = ""
        if isinstance(vr, (int, float)) and vr:
            vert_dir = "↑" if vr > 0 else "↓"
            vert_disp = f"{vert_dir} {abs(vr):.0f}fpm"
            tip_vertical = f"{abs(vr) * 0.00508:.1f} m/s"
        motion = motion_hint(a.get("track"), brg)
        tip_distance = f"{side_of_window(brg)} · {motion}" if motion else side_of_window(brg)
        reg = a.get("r") or ""
        # meta line shows the registration; if it is missing or looks like a
        # callsign (feed anomaly), fall back to the callsign (helper-side fix,
        # keeps the Glance template dumb)
        meta_reg = callsign if (not reg or is_callsign_like(reg)) else reg
        # flight phase from vertical rate: climbing/descending/cruising
        if isinstance(vr, (int, float)):
            phase = "climbing" if vr > 300 else ("descending" if vr < -300 else "cruising")
        else:
            phase = ""
        seen = a.get("seen")
        heli = is_helicopter(a.get("t"), a.get("desc"), a.get("category"))
        out.append({
            "callsign": callsign or hex_id or "?",
            "icao24": hex_id,
            "type": a.get("t"),              # ICAO type code e.g. B789
            "desc": a.get("desc"),           # e.g. "BOEING 787-9 Dreamliner"
            "reg": a.get("r"),               # registration (raw)
            "meta_reg": meta_reg,            # reg with callsign fallback (#3)
            "operator": owner,               # adsbdb owner, fallback feed ownOp
            "airline": airline,              # e.g. "Air Canada" from route lookup
            "year": a.get("year"),           # build year e.g. "2006"
            "vert_rate_fpm": round(vr) if isinstance(vr, (int, float)) else None,
            "vert_disp": vert_disp,          # pre-formatted "↑ 128fpm" / "↓ 1472fpm"
            "tip_vertical": tip_vertical,    # tooltip "↓ 1,472 ft/min · 7.5 m/s"
            "seen": seen,                    # seconds since last contact
            "stale": bool(seen is not None and seen > 30),  # stale dimming (#4)
            "phase": phase,                  # climbing/descending/cruising (#9)
            "heli": heli,                    # rotorcraft (A7 / type code / desc)
            "alt_m": round(alt_m),
            "alt_ft": round(alt_ft),
            "dist_km": round(dist, 1),
            "bearing": round(brg, 0),
            "bearing_disp": f"{brg:.0f}° {compass_dir(brg)}",
            "tip_bearing": "Look in this direction from your window",
            "tip_altitude": f"{alt_m:,.0f} m",
            "tip_distance": tip_distance,
            "elevation": round(elev, 1),
            "tip_elevation": "Elevation above horizon",
            "speed_kt": round(gs) if isinstance(gs, (int, float)) else None,
            "speed_kmh": round(gs * 1.852) if isinstance(gs, (int, float)) else None,
            "speed_mph": round(gs * 1.15078) if isinstance(gs, (int, float)) else None,
            "tip_speed": (f"{round(gs * 1.852)} km/h • {round(gs * 1.15078)} mph"
                          if isinstance(gs, (int, float)) and gs else ""),
            "livery": livery,
            "track": a.get("track"),
            "rssi": a.get("rssi"),
            "mlat": bool(a.get("mlat")),
            "origin": origin_city,           # e.g. "Calgary"
            "dest": dest_city,               # e.g. "Vancouver"
            "dest_icao": dest_icao,
        })
    # ?sort= param: distance (default, closest first), bearing (azimuth),
    # altitude (highest first)
    if sort == "bearing":
        out.sort(key=lambda a: a["bearing"])
    elif sort == "altitude":
        out.sort(key=lambda a: a["alt_ft"], reverse=True)
    else:
        out.sort(key=lambda a: a["dist_km"])
    # split rotorcraft out of the plane list; order within each group is
    # preserved from the sort above
    planes = [x for x in out if not x["heli"]]
    helis = [x for x in out if x["heli"]]
    # seconds until the next airplanes.live refresh (cache TTL minus age)
    now = time.time()
    with _lock:
        age = now - _states_cache["t"] if _states_cache["data"] is not None else STATES_CACHE_S
    next_update_s = max(0, int(STATES_CACHE_S - age))
    next_update_epoch = now + next_update_s
    return {"count": len(planes), "heli_count": len(helis), "aircraft": planes,
            "helicopters": helis, "error": None,
            "view": {"lat": OBS_LAT, "lon": OBS_LON, "bearing": [BEAR_MIN, BEAR_MAX]},
            "source": "airplanes.live", "next_update_s": next_update_s,
            "next_update_epoch": next_update_epoch}

class Handler(HelperHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        # Liveness only — MUST NOT touch the feed chain so the Docker healthcheck
        # doesn't consume upstream feed credits while the dashboard is idle.
        if parsed.path == "/healthz":
            self._send_bytes(200, b'{"status":"ok"}\n')
            return
        if parsed.path != "/api/aircraft":
            self.send_response(404); self.end_headers(); return
        qs = urllib.parse.parse_qs(parsed.query)
        mode = (qs.get("mode") or [LIVERY_MODE])[0]
        if mode not in ("raw", "soft"):
            mode = "raw"
        sort = (qs.get("sort") or ["distance"])[0]
        if sort not in ("distance", "bearing", "altitude"):
            sort = "distance"
        body = json.dumps(build_aircraft(mode, sort)).encode()
        self._send_bytes(200, body, extra_headers={"Cache-Control": "no-store"})

if __name__ == "__main__":
    make_server(Handler, PORT).serve_forever()
