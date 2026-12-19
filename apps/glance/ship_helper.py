#!/usr/bin/env python3
"""Glance ship helper — cargo ships visible from a chosen observer viewpoint.

Primary source: VesselAPI (vesselapi.com) free tier REST API.
  - /v1/location/vessels/radius?filter.latitude=..&filter.longitude=..&filter.radius=..
      live positions within a radius of the window; queried with an explicit
      4-hour time window because the API's default 2h window flaps (moored
      ships re-broadcast only every 3 min, so a ship can fall out of a 2h
      window while still berthed).
  - /v1/vessels/positions?filter.ids=..&filter.idType=mmsi
      batch latest-position lookup for the WATCHLIST (ships seen recently) —
      continuity when a ship drops out of the radius query but still transmits.
  - /v1/vessel/{mmsi}?filter.idType=mmsi        -> type, country, length, breadth
  - /v1/vessel/{mmsi}/eta?filter.idType=mmsi    -> destination, draught, eta

Persistence: every poll appends one JSON line per ship to
{HISTORY_DIR}/polls_YYYY-MM-DD.jsonl. On startup the history is replayed to
rebuild draught trends, "alongside since" detection, and known-ship metadata
so restarts don't lose context.

Ghost grace: AIS research (CCG e-Nav, ITU-R M.1371) — moored Class A vessels
broadcast every ~3 minutes, so a moored ship missing from the feed for under
GRACE_MOORED_H is a reception gap, not a departure. Moored ghosts persist
(dimmed, "last seen" age) for the grace period; underway ships get a short
grace since they likely departed.

Config via env (the shipped defaults are generic; set your own observer position):
  OBS_LAT, OBS_LON            observer position (window)
  WINDOW_BEARING_MIN/MAX      window azimuth arc (deg, 0=N) — default 110..210
  MAX_DISTANCE_KM             max display distance from window
  QUERY_RADIUS_M              VesselAPI radius query size (meters)
  QUERY_WINDOW_H              radius query time window (hours, API max 4)
  POLL_INTERVAL_S             poll cadence (default 900 = 15 min)
  ENRICH_CACHE_S              vessel details/ETA cache TTL
  SHOW_HARBOUR_CRAFT          "true" to list tugs/passenger craft too
  DRAUGHT_TREND_M             |delta| draught over window that counts as loading/unloading
  DRAUGHT_WINDOW_S            trend lookback window
  STALE_MIN                   position age that marks a ship stale
  WATCHLIST_H                 keep tracking recently-seen ships for this long
  GRACE_MOORED_H              ghost grace for moored/anchored ships
  GRACE_UNDERWAY_H            ghost grace for underway ships
  ALONGSIDE_SOG_MAX           sog below this = considered alongside (with hysteresis)
  HISTORY_DIR                 writable dir for polls_*.jsonl (default /data)
  HISTORY_DAYS                keep N days of history files
  HTTP_PORT                   listen port
  VESSELAPI_API_KEY           API key (required — exit if missing)
"""
import base64, calendar, json, math, os, re, socket, ssl, sys, threading, time, urllib.request, zlib
from datetime import datetime, timedelta
from collections import deque

from helper_common import HelperHandler, make_server

OBS_LAT = float(os.environ.get("OBS_LAT", 51.5074))
OBS_LON = float(os.environ.get("OBS_LON", -0.1278))
BEAR_MIN = float(os.environ.get("WINDOW_BEARING_MIN", "110"))
BEAR_MAX = float(os.environ.get("WINDOW_BEARING_MAX", "210"))
# Optional SECOND visible sector (WINDOW_BEARING_2_MIN/MAX). Configure a
# second arc if your view has two gaps; ships inside either arc are visible,
# while everything else must be at a known berth (which bypasses the arc filter).
BEAR2_MIN = float(os.environ.get("WINDOW_BEARING_2_MIN", "nan"))
BEAR2_MAX = float(os.environ.get("WINDOW_BEARING_2_MAX", "nan"))
VISIBLE_ARCS = [(BEAR_MIN, BEAR_MAX)]
if not (math.isnan(BEAR2_MIN) or math.isnan(BEAR2_MAX)):
    VISIBLE_ARCS.append((BEAR2_MIN, BEAR2_MAX))
MAX_KM = float(os.environ.get("MAX_DISTANCE_KM", "6"))
QUERY_RADIUS_M = float(os.environ.get("QUERY_RADIUS_M", "8000"))
QUERY_WINDOW_H = float(os.environ.get("QUERY_WINDOW_H", "4"))
POLL_S = float(os.environ.get("POLL_INTERVAL_S", "900"))
ENRICH_CACHE_S = float(os.environ.get("ENRICH_CACHE_S", "1800"))
SHOW_HARBOUR = os.environ.get("SHOW_HARBOUR_CRAFT", "false").strip().lower() == "true"
TREND_M = float(os.environ.get("DRAUGHT_TREND_M", "0.3"))
TREND_WINDOW_S = float(os.environ.get("DRAUGHT_WINDOW_S", "21600"))
STALE_MIN = float(os.environ.get("STALE_MIN", "20"))
WATCHLIST_H = float(os.environ.get("WATCHLIST_H", "6"))
GRACE_MOORED_H = float(os.environ.get("GRACE_MOORED_H", "6"))
GRACE_UNDERWAY_H = float(os.environ.get("GRACE_UNDERWAY_H", "1"))
ALONGSIDE_SOG_MAX = float(os.environ.get("ALONGSIDE_SOG_MAX", "1.0"))
HISTORY_DIR = os.environ.get("HISTORY_DIR", "/data")
HISTORY_DAYS = int(os.environ.get("HISTORY_DAYS", "3"))
PORT = int(os.environ.get("HTTP_PORT", "8790"))
KEY = os.environ.get("VESSELAPI_API_KEY", "").strip()
# Free tier = 150 calls/month. The 7-day enrich cache keeps ships from being
# re-fetched, but a fleet change (several new ships arriving) could still burn
# the whole quota in one poll. ENRICH_DAILY_LIMIT caps how many NEW ships get
# details/ETA fetched per UTC day; ships over the cap render name-only.
ENRICH_DAILY_LIMIT = int(os.environ.get("ENRICH_DAILY_LIMIT", "1"))
# Skip the ETA endpoint entirely when false (saves 1 call per enriched ship —
# ETA/draught are nice-to-have; type classification is what the filter needs).
FETCH_ETA = os.environ.get("ENRICH_ETA", "false").strip().lower() == "true"
# Quota auto-throttle: when the remaining monthly calls drop to QUOTA_THROTTLE_AT,
# extend the poll interval to QUOTA_THROTTLE_S so the feed survives the month.
QUOTA_THROTTLE_AT = int(os.environ.get("QUOTA_THROTTLE_AT", "5"))
QUOTA_THROTTLE_S = int(os.environ.get("QUOTA_THROTTLE_S", "259200"))
# month-end reserve: once remaining credits drop to this floor, only the
# watchlist positions call is allowed (protects a call reserve so the widget
# never fully exhausts mid-month; 10 = keep ~2 weeks of 1-call-per-poll).
VESSELAPI_RESERVE = int(os.environ.get("VESSELAPI_RESERVE", "10"))
_rate_remaining = None  # last X-RateLimit-Remaining observed (int or None)
# Known-ship seed: pass comma-separated MMSIs in SEED_MMSIS to always batch-query
# specific vessels (useful when the radius feed misses a berthed ship).
SEED_MMSIS = [int(x.strip()) for x in os.environ.get("SEED_MMSIS", "").split(",") if x.strip()]
# Optional static metadata for seeded ships (MMSI -> name/type/berth/...).
# The template ships with no vessel seeds; add entries locally if you follow
# specific ships.
SEED_SHIPS = {}
# Optional berth map: configure BERTHS_JSON as a JSON list of
# {"name","lat","lon","radius_m","visible"} objects for the berths you watch.
# Ships within radius of a berth are tagged by it; blocked berths render dimmed.
_BERTH_JSON = os.environ.get("BERTHS_JSON", "")
BERTHS = []
if _BERTH_JSON:
    try:
        BERTHS = [(b["name"], b["lat"], b["lon"], b.get("radius_m", 400),
                   bool(b.get("visible", True))) for b in json.loads(_BERTH_JSON)]
    except Exception:
        BERTHS = []
if not BERTHS:
    BERTHS = []

# ---------- EXTRA_VESSELS: name -> MarineTraffic URL (free, no quota) ----------
# A port call schedule may identify unseeded vessels by NAME only (no
# mmsi/imo/berth). Supply EXTRA_VESSELS as NAME=MarineTraffic-URL pairs; the
# shipid/mmsi/imo/vessel values embedded in the URL are parsed with a regex.
# Format:
#   EXTRA_VESSELS="VESSEL A=https://www.marinetraffic.com/en/ais/details/ships/shipid:123/mmsi:123456789/imo:1234567/vessel:VESSEL_A"
# Registry: {NAME_UPPER: {"mmsi": 229054000, "imo": 9389409, "shipid": 418784,
#                        "mt_url": "...", "flag": "MT", "type": "container ship"}}
MT_URL_RE = re.compile(r"/shipid:(\d+)/mmsi:(\d+)/imo:(\d+)/", re.I)
EXTRA_VESSELS = {}
_extra_raw = os.environ.get("EXTRA_VESSELS", "").strip()
for _pair in [p for p in _extra_raw.split(";") if p.strip()]:
    _name, _, _url = _pair.partition("=")
    _name = _name.strip().upper()
    if not _name or not _url.strip():
        continue
    _entry = {"shipid": None, "mmsi": None, "imo": None, "mt_url": _url.strip(),
              "flag": "MT", "type": "general cargo"}
    _m = MT_URL_RE.search(_url)
    if _m:
        _entry["shipid"] = int(_m.group(1))
        _entry["mmsi"] = int(_m.group(2))
        _entry["imo"] = int(_m.group(3))
    EXTRA_VESSELS[_name] = _entry


def _sched_identity(name):
    """Return the stable identity for a DP World schedule vessel NAME.
    Priority: seeded known ship -> EXTRA_VESSELS (pasted MT URL) -> stable
    synthetic mmsi derived from the name (so the card has a stable id + link).
    Returns (mmsi, type, flag, mt_url)."""
    name_u = name.upper()
    for mmsi, info in SEED_SHIPS.items():
        if info["name"].upper() == name_u:
            return mmsi, info["type"], info.get("flag", ""), \
                f"https://www.marinetraffic.com/en/ais/details/ships/mmsi:{mmsi}"
    ex = EXTRA_VESSELS.get(name_u)
    if ex:
        # stable synthetic id in a reserved range so it never collides with a
        # real MID-assigned MMSI (real ones are 20xxxxxxx..77xxxxxxx)
        synth = 800000000 + (zlib.crc32(name_u.encode()) % 90000000)
        return (ex.get("mmsi") or synth), ex["type"], ex["flag"], ex["mt_url"]
    synth = 800000000 + (zlib.crc32(name_u.encode()) % 90000000)
    return synth, "general cargo", "", \
        f"https://www.marinetraffic.com/en/ais/details/ships/mmsi:{synth}"


def _smart_name(name_u):
    """NICE display casing for a DP World schedule name (which arrives ALL-CAPS):
    title-case whole words, keep short tokens (<=3 chars) as acronyms so
    'CMA CGM DUTCH HARBOR' -> 'CMA CGM Dutch Harbor', 'MSC EXAMPLE' -> 'MSC Example'."""
    if not name_u:
        return name_u
    return " ".join(w if len(w) <= 3 else w.capitalize() for w in name_u.split())


def _dp_has_arrived(dp_entry):
    """True when the DP World row already has an Arrived date for a CURRENT call
    (not a future ETA). Filters out future-ETA schedule rows that have not
    physically arrived yet."""
    a = dp_entry.get("arrived", "")
    da = _days_between(a)
    return bool(a) and da is not None and da >= 0




# ISO 3166-1 alpha-2 -> English country name. VesselAPI returns the 2-letter
# code (country_code); the widget shows the full name (e.g. BS -> Bahamas).
# Full standard list; unknown codes fall back to the raw code.
ISO_COUNTRIES = {
    "AD": "Andorra", "AE": "United Arab Emirates", "AF": "Afghanistan", "AG": "Antigua and Barbuda",
    "AI": "Anguilla", "AL": "Albania", "AM": "Armenia", "AO": "Angola", "AQ": "Antarctica",
    "AR": "Argentina", "AS": "American Samoa", "AT": "Austria", "AU": "Australia", "AW": "Aruba",
    "AX": "Åland Islands", "AZ": "Azerbaijan", "BA": "Bosnia and Herzegovina", "BB": "Barbados",
    "BD": "Bangladesh", "BE": "Belgium", "BF": "Burkina Faso", "BG": "Bulgaria", "BH": "Bahrain",
    "BI": "Burundi", "BJ": "Benin", "BL": "Saint Barthélemy", "BM": "Bermuda", "BN": "Brunei",
    "BO": "Bolivia", "BQ": "Caribbean Netherlands", "BR": "Brazil", "BS": "Bahamas", "BT": "Bhutan",
    "BV": "Bouvet Island", "BW": "Botswana", "BY": "Belarus", "BZ": "Belize", "CA": "Canada",
    "CC": "Cocos Islands", "CD": "DR Congo", "CF": "Central African Republic", "CG": "Congo",
    "CH": "Switzerland", "CI": "Ivory Coast", "CK": "Cook Islands", "CL": "Chile", "CM": "Cameroon",
    "CN": "China", "CO": "Colombia", "CR": "Costa Rica", "CU": "Cuba", "CV": "Cape Verde",
    "CW": "Curaçao", "CX": "Christmas Island", "CY": "Cyprus", "CZ": "Czechia", "DE": "Germany",
    "DJ": "Djibouti", "DK": "Denmark", "DM": "Dominica", "DO": "Dominican Republic", "DZ": "Algeria",
    "EC": "Ecuador", "EE": "Estonia", "EG": "Egypt", "EH": "Western Sahara", "ER": "Eritrea",
    "ES": "Spain", "ET": "Ethiopia", "FI": "Finland", "FJ": "Fiji", "FK": "Falkland Islands",
    "FM": "Micronesia", "FO": "Faroe Islands", "FR": "France", "GA": "Gabon", "GB": "United Kingdom",
    "GD": "Grenada", "GE": "Georgia", "GF": "French Guiana", "GG": "Guernsey", "GH": "Ghana",
    "GI": "Gibraltar", "GL": "Greenland", "GM": "Gambia", "GN": "Guinea", "GP": "Guadeloupe",
    "GQ": "Equatorial Guinea", "GR": "Greece", "GS": "South Georgia", "GT": "Guatemala",
    "GU": "Guam", "GW": "Guinea-Bissau", "GY": "Guyana", "HK": "Hong Kong", "HM": "Heard Island",
    "HN": "Honduras", "HR": "Croatia", "HT": "Haiti", "HU": "Hungary", "ID": "Indonesia",
    "IE": "Ireland", "IL": "Israel", "IM": "Isle of Man", "IN": "India", "IO": "British Indian Ocean Territory",
    "IQ": "Iraq", "IR": "Iran", "IS": "Iceland", "IT": "Italy", "JE": "Jersey", "JM": "Jamaica",
    "JO": "Jordan", "JP": "Japan", "KE": "Kenya", "KG": "Kyrgyzstan", "KH": "Cambodia",
    "KI": "Kiribati", "KM": "Comoros", "KN": "Saint Kitts and Nevis", "KP": "North Korea",
    "KR": "South Korea", "KW": "Kuwait", "KY": "Cayman Islands", "KZ": "Kazakhstan", "LA": "Laos",
    "LB": "Lebanon", "LC": "Saint Lucia", "LI": "Liechtenstein", "LK": "Sri Lanka", "LR": "Liberia",
    "LS": "Lesotho", "LT": "Lithuania", "LU": "Luxembourg", "LV": "Latvia", "LY": "Libya",
    "MA": "Morocco", "MC": "Monaco", "MD": "Moldova", "ME": "Montenegro", "MF": "Saint Martin",
    "MG": "Madagascar", "MH": "Marshall Islands", "MK": "North Macedonia", "ML": "Mali",
    "MM": "Myanmar", "MN": "Mongolia", "MO": "Macau", "MP": "Northern Mariana Islands",
    "MQ": "Martinique", "MR": "Mauritania", "MS": "Montserrat", "MT": "Malta", "MU": "Mauritius",
    "MV": "Maldives", "MW": "Malawi", "MX": "Mexico", "MY": "Malaysia", "MZ": "Mozambique",
    "NA": "Namibia", "NC": "New Caledonia", "NE": "Niger", "NF": "Norfolk Island", "NG": "Nigeria",
    "NI": "Nicaragua", "NL": "Netherlands", "NO": "Norway", "NP": "Nepal", "NR": "Nauru",
    "NU": "Niue", "NZ": "New Zealand", "OM": "Oman", "PA": "Panama", "PE": "Peru",
    "PF": "French Polynesia", "PG": "Papua New Guinea", "PH": "Philippines", "PK": "Pakistan",
    "PL": "Poland", "PM": "Saint Pierre and Miquelon", "PN": "Pitcairn Islands", "PR": "Puerto Rico",
    "PS": "Palestine", "PT": "Portugal", "PW": "Palau", "PY": "Paraguay", "QA": "Qatar",
    "RE": "Réunion", "RO": "Romania", "RS": "Serbia", "RU": "Russia", "RW": "Rwanda",
    "SA": "Saudi Arabia", "SB": "Solomon Islands", "SC": "Seychelles", "SD": "Sudan",
    "SE": "Sweden", "SG": "Singapore", "SH": "Saint Helena", "SI": "Slovenia",
    "SJ": "Svalbard and Jan Mayen", "SK": "Slovakia", "SL": "Sierra Leone", "SM": "San Marino",
    "SN": "Senegal", "SO": "Somalia", "SR": "Suriname", "SS": "South Sudan", "ST": "São Tomé and Príncipe",
    "SV": "El Salvador", "SX": "Sint Maarten", "SY": "Syria", "SZ": "Eswatini", "TC": "Turks and Caicos Islands",
    "TD": "Chad", "TF": "French Southern Territories", "TG": "Togo", "TH": "Thailand", "TJ": "Tajikistan",
    "TK": "Tokelau", "TL": "Timor-Leste", "TM": "Turkmenistan", "TN": "Tunisia", "TO": "Tonga",
    "TR": "Turkey", "TT": "Trinidad and Tobago", "TV": "Tuvalu", "TW": "Taiwan", "TZ": "Tanzania",
    "UA": "Ukraine", "UG": "Uganda", "UM": "US Minor Outlying Islands", "US": "United States",
    "UY": "Uruguay", "UZ": "Uzbekistan", "VA": "Vatican City", "VC": "Saint Vincent and the Grenadines",
    "VE": "Venezuela", "VG": "British Virgin Islands", "VI": "US Virgin Islands", "VN": "Vietnam",
    "VU": "Vanuatu", "WF": "Wallis and Futuna", "WS": "Samoa", "YE": "Yemen", "YT": "Mayotte",
    "ZA": "South Africa", "ZM": "Zambia", "ZW": "Zimbabwe",
}


def country_name(code):
    """ISO 3166-1 alpha-2 -> English name; unknown codes pass through."""
    if not code:
        return ""
    return ISO_COUNTRIES.get(code.upper(), code)

# ---------- Port berth schedule (optional, free) ----------
# Set DPWORLD_URL to a compatible vessel call schedule page you are allowed to
# read: per ship, line/operator, voyage, LOADING/DISCHARGING, ETA, Arrived Date,
# ERD and Cut-Off. Scraped once per DPWORLD_CACHE_H; failures keep the last
# good cache. Disabled when DPWORLD_URL is empty (the template default).
DPWORLD_URL = os.environ.get("DPWORLD_URL", "").strip()
DPWORLD_CACHE_H = float(os.environ.get("DPWORLD_CACHE_H", "12"))
# Cache value: {NAME: {"op": "LOAD"/"DISCHARGE", "eta": "MM/DD/YYYY" or "",
#                      "arrived": ..., "erd": ..., "cutoff": ...}}
_dpworld_cache = {"ts": 0.0, "ops": {}}
import html as _html


def _strip_html(s):
    return _html.unescape(s).replace("\xa0", " ").strip()


def _dp_date(cell):
    """Extract the first MM/DD/YYYY date from a DP World cell, else ''."""
    m = re.search(r"\d{2}/\d{2}/\d{4}", cell)
    return m.group(0) if m else ""


def _parse_dpworld(raw):
    """Parse the schedule HTML into {NAME: {op, eta, arrived, erd, cutoff}}."""
    ops = {}
    # rows look like:
    # <tr><td>Example Vessel</td><td>Example Line</td><td>0000</td><td>DISCHARGE</td>
    #     <td>...</td><td>01/01/2026</td><td>01/01/2026</td>
    #     <td>12/20/2025 (OPEN)</td><td>01/02/2026 16:00 (OPEN)</td>
    # Column order: Vessel, Line, Voyage, Load/Discharge, VRID, Agent,
    #               ETA, Arrived Date, ERD, Cut-Off.
    # Voyage may be absent, shifting earlier columns, so
    # scan for the first LOAD/DISCHARGE cell instead of assuming a position.
    # The four date columns always follow the Agent cell CONTIGUOUSLY, so we
    # keep cell indices (including empties — an empty ERD must not shift the
    # mapping) and anchor dates at the first date-bearing cell after the op.
    for row in raw.split("<tr"):
        idx_cells = []  # (index, text) for every <td>, empty ones included
        for i, cell in enumerate(row.split("<td")):
            if i == 0:
                continue  # chunk before the first <td is the <tr...> tag prefix
            if ">" not in cell:
                continue
            txt = _strip_html(cell.split(">", 1)[1].split("</td>")[0])
            idx_cells.append((i, txt))
        texts = [t for _, t in idx_cells]
        if len(texts) < 4:
            continue
        name = texts[0].upper()
        op_idx = next((i for i, t in enumerate(texts) if t in ("LOAD", "DISCHARGE")), None)
        if op_idx is None:
            continue
        entry = {"op": texts[op_idx], "eta": "", "arrived": "", "erd": "", "cutoff": ""}
        # First date cell after the op = ETA; the next three columns are
        # Arrived, ERD, Cut-Off (may be empty; indices stay anchored).
        first_date = next((i for i, t in idx_cells if i > op_idx and _dp_date(t)), None)
        if first_date is not None:
            cols = dict(idx_cells)
            entry["eta"] = _dp_date(cols.get(first_date, ""))
            entry["arrived"] = _dp_date(cols.get(first_date + 1, ""))
            entry["erd"] = _dp_date(cols.get(first_date + 2, ""))
            entry["cutoff"] = _dp_date(cols.get(first_date + 3, ""))
        # Multiple rows per vessel (one per voyage: 2605E DISCHARGE, 2605W
        # LOAD, plus future calls). Keep the entry with the most complete
        # dates — future calls lack ERD/Cut-Off and would blank the current one.
        prev = ops.get(name)
        if prev is None or _dp_completeness(entry) > _dp_completeness(prev):
            ops[name] = entry
    return ops


def _dp_completeness(entry):
    """Score how many date fields are filled (cutoff matters most)."""
    return sum(1 for k in ("eta", "arrived", "erd", "cutoff") if entry.get(k)) + (
        1 if entry.get("cutoff") else 0
    )


def _depart_approx(cutoff, days=2):
    """Fallback departure estimate: Cut-Off + days (DP World shows no ETD).
    Returns 'MM/DD/YYYY' string or '' when cutoff is unparseable."""
    try:
        dt = datetime.strptime(cutoff, "%m/%d/%Y") + timedelta(days=days)
        return dt.strftime("%m/%d/%Y")
    except Exception:
        return ""


def _depart_usable(dp_depart, dp_arrived, moored):
    """True if a DP World departure estimate is plausible to display.

    Guards against stale/misaligned schedule data (for example, a departure
    date that predates the arrival date):
    - a ship still alongside cannot have a departure in the past,
    - departure must not precede the arrival date (cutoff from a prior call).
    """
    if not dp_depart:
        return False
    dd = _days_between(dp_depart)
    if dd is None:
        return True  # unparseable — let the widget show the raw estimate
    if dd > 0 and moored:
        return False  # still at berth — can't have departed in the past
    if dp_arrived:
        da = _days_between(dp_arrived)
        if da is not None and dd > da:
            return False  # departure before arrival — stale cutoff
    return True


def _days_between(date_str):
    """Whole days from MM/DD/YYYY to today (positive = past). None on error."""
    try:
        dt = datetime.strptime(date_str, "%m/%d/%Y")
        return (datetime.now().date() - dt.date()).days
    except Exception:
        return None


def _rel_phrase(days, future):
    """Human relative phrase from a _days_between value.
    future=True → 'in N days' for upcoming targets (departure).
    future=False → 'N days ago' for past targets (arrival)."""
    if days is None:
        return ""
    if days == 0:
        return "today"
    if future:
        if days < 0:
            return "tomorrow" if days == -1 else f"in {-days} days"
        return "yesterday" if days == 1 else f"{days} days ago"
    if days > 0:
        return "yesterday" if days == 1 else f"{days} days ago"
    return "tomorrow" if days == -1 else f"in {-days} days"


def dpworld_ops():
    """Return {NAME: {...}} with a cache; refreshes if stale. Never raises."""
    if not DPWORLD_URL:
        return {}
    now = time.time()
    if _dpworld_cache["ops"] and (now - _dpworld_cache["ts"]) < DPWORLD_CACHE_H * 3600:
        return _dpworld_cache["ops"]
    try:
        # Some port schedule sites have incomplete TLS chains (default
        # verification can fail in python:3.12-alpine). This is a public
        # read-only schedule page (cosmetic dashboard data) — an unverified
        # context for THIS fetch only is acceptable.
        import ssl
        ctx = ssl._create_unverified_context()
        req = urllib.request.Request(DPWORLD_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
            raw = r.read().decode("utf-8", "replace")
        ops = _parse_dpworld(raw)
        if ops:
            _dpworld_cache["ops"] = ops
            _dpworld_cache["ts"] = now
    except Exception:
        pass  # keep stale cache
    return _dpworld_cache["ops"]


def nearest_berth(lat, lon):
    """Return (name, visible) for the nearest berth within radius, else (None, True)."""
    best, best_d = None, None
    for name, b_lat, b_lon, rad, vis in BERTHS:
        d = haversine_km(lat, lon, b_lat, b_lon) * 1000
        if d <= rad and (best_d is None or d < best_d):
            best, best_d = (name, vis), d
    return best if best else (None, True)
if not KEY:
    print("FATAL: VESSELAPI_API_KEY not set — add it to glance/.env", flush=True)
    sys.exit(1)

API = "https://api.vesselapi.com/v1"
R_EARTH_M = 6371000.0
H = 3600.0

NAV_STATUS = {
    0: "Under way", 1: "At anchor", 2: "Not under command", 3: "Restricted",
    4: "Constrained by draught", 5: "Moored", 6: "Aground", 7: "Fishing",
    8: "Under way (sailing)", 15: "SART",
}
MOORED_NAV = {1, 5}  # at anchor, moored

CARGO_HINTS = ("cargo", "container", "bulk", "tanker", "carrier", "roro", "ro-ro",
               "lng", "lpg", "chemical", "cement", "vehicle", "livestock", "heavy lift")

_snapshot = {"updated": "", "error": "starting up", "feed_status": "starting", "count": 0, "ships": []}
_enrich = {}          # mmsi -> (details_dict, eta_dict, ts)
_enrich_day = ""      # UTC date string for the daily enrich budget
_enrich_used = 0      # NEW ships enriched so far today
_draught_hist = {}    # mmsi -> deque of (ts, draught)
_seen = {}            # mmsi -> last record dict {t, sog, nav, name, type, type_class, lat, lon, moored}
_alongside = {}       # mmsi -> epoch ts when current alongside episode started
_lock = threading.Lock()

# ---------- AISStream (live WS position slot) ----------
# AISStream.io provides a free-tier websocket push of live AIS positions. This is
# the LIVE position source between the (daily) VesselAPI polls — it keeps moored
# ships fresh so the widget shows "AIS live" instead of schedule-only. It is an
# OPTIONAL enrichment: if the key is missing/empty or the socket is down the
# helper simply keeps using VesselAPI + DP World (no degradation).
AISSTREAM_KEY = os.environ.get("AISSTREAM_API_KEY", "").strip()
AISSTREAM_WS_HOST = os.environ.get("AISSTREAM_WS_HOST", "stream.aisstream.io")
AISSTREAM_WS_PATH = os.environ.get("AISSTREAM_WS_PATH", "/v0/stream")
AISSTREAM_TTL_S = float(os.environ.get("AISSTREAM_TTL_S", "1200"))  # treat WS pos as live for 20 min
AISSTREAM_BOX_DEG = float(os.environ.get("AISSTREAM_BOX_DEG", "0.035"))  # bounding box half-side around observer
_ws_pos = {}          # mmsi(int) -> {"t": epoch, "ts": iso, "lat", "lon", "sog", "nav"}
_ws_alive = {"t": 0.0}  # epoch of last successfully parsed WS message
_ws_lock = threading.Lock()
# Message types we ask the stream to send. Narrowing helps: the service drops
# messages when an uncompressed consumer cannot keep up (bandwidth limits from
# 2026-09), so skip binary/safety chatter and keep positions + static identity.
LOCAL_DEST_RX = os.environ.get("LOCAL_DEST_RX", "").strip()
DEST_RX = re.compile(LOCAL_DEST_RX, re.I) if LOCAL_DEST_RX else re.compile(r"(?!)")
AISSTREAM_FILTER_TYPES = [t.strip() for t in os.environ.get(
    "AISSTREAM_FILTER_TYPES",
    "PositionReport,StandardClassBPositionReport,ExtendedClassBPositionReport,"
    "StaticDataReport,ShipStaticData").split(",") if t.strip()]
# ---- what the AIS slot sees -------------------------------------------------
# _ws_names/_ws_meta are the widget's own name/destination memory, filled by the
# websocket handler below and read when a vessel is named or its river match is
# decided. The capture instrumentation that used to sit here (per-vessel fix
# counts, berth coverage, a raw JSONL and a summary file for an offline schema
# pass) was removed 2026-09-22: nothing rendered it and the pass it fed is not
# recurring (#70).
_ws_names = {}          # mmsi(int) -> name seen on the wire (static reports)
_ws_meta = {}           # mmsi(int) -> {"name","dest","eta"} (static/voyage data)


def _ws_note(mmsi, name):
    """Remember a name seen on the wire - position reports carry one too."""
    if name:
        _ws_names[mmsi] = name


def _mins_phrase(m):
    m = int(round(m))
    if m < 60:
        return "%dm" % m
    return "%dh%02dm" % (m // 60, m % 60)


def _in_phrase(h):
    if h is None:
        return "unknown"
    if h < 1:
        return "today"
    if h < 24:
        return "in ~%dh" % int(round(h))
    return "in ~%dd" % int(round(h / 24.0))


def predict_block(snap):
    """Forward-looking view: when does a visible berth next change?

    1. schedule - the occupant's port schedule cut-off implies departure ~+2 days
       (many ports publish no ETD), so day resolution.
    2. AIS - a live vessel broadcasting a Destination that names our river and
       closing at speed gets an ETA from distance / speed over ground.
    """
    now = time.time()
    departures = []
    for s in (snap.get("ships") or []):
        if not s.get("berth_visible"):
            continue
        d = _days_between(s.get("dp_depart") or "")
        if d is None or d > 0:
            continue
        departures.append({"kind": "departure", "vessel": s.get("name") or "",
                           "berth": s.get("berth") or "", "in_h": -d * 24.0,
                           "when": s.get("dp_depart") or "", "source": "schedule",
                           "detail": "port schedule cut-off + 2d (no published ETD)"})
    with _ws_lock:
        fresh = {m: dict(w) for m, w in _ws_pos.items()
                 if now - w.get("t", 0) <= AISSTREAM_TTL_S}
    inbound = []
    for m, w in fresh.items():
        meta = _ws_meta.get(m) or {}
        dest = (meta.get("dest") or "").upper()
        if not DEST_RX.search(dest):
            continue
        try:
            sog = float(w.get("sog") or 0)
        except (TypeError, ValueError):
            sog = 0.0
        if sog < 1.5:
            continue
        nearest = None
        for bname, blat, blon, brad, bvis in BERTHS:
            if not bvis:
                continue
            km = haversine_km(blat, blon, w["lat"], w["lon"])
            if nearest is None or km < nearest[1]:
                nearest = (bname, km)
        if nearest is None or not (1.0 <= nearest[1] <= 45.0):
            continue
        inbound.append({"kind": "inbound",
                        "vessel": meta.get("name") or _ws_names.get(m) or ("MMSI %d" % m),
                        "berth": nearest[0], "dist_km": round(nearest[1], 1),
                        "sog": round(sog, 1), "dest": dest,
                        "eta_min": round(nearest[1] / (sog * 1.852) * 60.0),
                        "source": "ais"})
    inbound.sort(key=lambda x: x["eta_min"])
    departures.sort(key=lambda x: x["in_h"])
    if inbound:
        i = inbound[0]
        headline = "NEXT - %s inbound - ~%s to %s" % (
            i["vessel"], _mins_phrase(i["eta_min"]), i["berth"])
    elif departures:
        e = departures[0]
        headline = "NEXT - %s sails %s" % (e["vessel"], _in_phrase(e["in_h"]))
    else:
        headline = "NEXT - no movement forecast yet"
    # Only `headline` has a consumer: config/glance.yml reads predict.headline.
    # The old inbound/departures/signals lists were serialized but never read.
    return {"generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "headline": headline}


# ---------- geo ----------
def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * (R_EARTH_M / 1000) * math.asin(math.sqrt(a))


def bearing_deg(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def in_arc(bearing, lo, hi):
    return lo <= bearing <= hi if lo <= hi else (bearing >= lo or bearing <= hi)


def compass(b):
    pts = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return pts[int((b % 360) / 22.5 + 0.5) % 16]


# ---------- VesselAPI ----------
def api_get(path, params, timeout=25):
    global _rate_remaining
    # month-end reserve gate: once the observed remaining credits fall to the
    # reserve floor, stop all non-essential calls. Watchlist positions polling is
    # the one continuity call still allowed (it keeps the widget alive with ~1
    # cached call/poll). Enrichment/radius stop first.
    if _rate_remaining is not None and _rate_remaining <= VESSELAPI_RESERVE:
        if path != "/vessels/positions":
            raise RuntimeError(
                f"vesselapi reserve guard: remaining={_rate_remaining} <= {VESSELAPI_RESERVE}")
    qs = "&".join(f"{k}={v}" for k, v in params.items())
    req = urllib.request.Request(f"{API}{path}?{qs}",
                                 headers={"Authorization": f"Bearer {KEY}", "User-Agent": "hermes-glance/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        v = r.headers.get("X-RateLimit-Remaining")
        if v and v.strip().isdigit():
            _rate_remaining = int(v.strip())
        return json.loads(r.read().decode())


def get_enrich(mmsi, known_type=""):
    """Return (details, eta) for a vessel, cached ENRICH_CACHE_S. Falls back to
    history-seeded type when the details call fails. Enforces the daily new-ship
    enrichment budget (free tier = 150 calls/month)."""
    now = time.time()
    with _lock:
        hit = _enrich.get(mmsi)
        if hit and (now - hit[2]) < ENRICH_CACHE_S:
            return hit[0], hit[1]
    # daily budget: allow at most ENRICH_DAILY_LIMIT NEW ships per UTC day
    global _enrich_day, _enrich_used
    day = time.strftime("%Y-%m-%d", time.gmtime())
    with _lock:
        if _enrich_day != day:
            _enrich_day = day
            _enrich_used = 0
        if _enrich_used >= ENRICH_DAILY_LIMIT:
            details = {"vessel_type": known_type} if known_type else {}
            return details, {}
        _enrich_used += 1
    details, eta = {}, {}
    try:
        details = api_get(f"/vessel/{mmsi}", {"filter.idType": "mmsi"}).get("vessel", {})
    except Exception:
        if known_type:
            details = {"vessel_type": known_type}
    if FETCH_ETA:
        try:
            eta = api_get(f"/vessel/{mmsi}/eta", {"filter.idType": "mmsi"}).get("vesselEta", {})
        except Exception:
            pass
    with _lock:
        _enrich[mmsi] = (details, eta, now)
    return details, eta


# ---------- classification ----------
def size_class(length):
    if not length:
        return ""
    if length < 50:
        return "Harbour craft"
    if length < 120:
        return "Feeder"
    if length < 200:
        return "Feedermax"
    if length < 280:
        return "Panamax"
    if length < 366:
        return "New Panamax"
    return "ULCS"


def type_class(vtype):
    t = (vtype or "").lower()
    return "cargo" if any(h in t for h in CARGO_HINTS) else "harbour"


# ---------- history ----------
def _hist_path(day):
    return os.path.join(HISTORY_DIR, f"polls_{day}.jsonl")


def prune_history():
    try:
        cutoff = time.time() - HISTORY_DAYS * 86400
        for fn in os.listdir(HISTORY_DIR):
            if fn.startswith("polls_") and fn.endswith(".jsonl"):
                p = os.path.join(HISTORY_DIR, fn)
                if os.path.getmtime(p) < cutoff:
                    os.unlink(p)
    except Exception:
        pass


def load_history():
    """Replay history files: rebuild _seen, _draught_hist, _alongside, and seed
    the enrichment cache with type/name from history."""
    try:
        files = sorted(f for f in os.listdir(HISTORY_DIR) if f.startswith("polls_") and f.endswith(".jsonl"))
    except Exception:
        return
    samples = {}  # mmsi -> list of (t, sog)
    d_samps = {}  # mmsi -> list of (t, draught)
    for fn in files:
        try:
            with open(os.path.join(HISTORY_DIR, fn)) as f:
                for line in f:
                    try:
                        rec = json.loads(line)
                    except Exception:
                        continue
                    m = rec.get("m")
                    if not m:
                        continue
                    t = rec.get("t")
                    t_epoch = 0
                    if t:
                        try:
                            t_epoch = calendar.timegm(time.strptime(t[:19], "%Y-%m-%dT%H:%M:%S"))  # UTC
                        except Exception:
                            t_epoch = 0
                    _seen.setdefault(m, {
                        "t": t_epoch, "sog": rec.get("sog"), "nav": rec.get("nav"),
                        "name": rec.get("n"), "type": rec.get("ty"), "type_class": rec.get("tc"),
                        "lat": rec.get("lat"), "lon": rec.get("lon"), "moored": rec.get("sog", 9) < ALONGSIDE_SOG_MAX,
                        "km": rec.get("km", 0), "br": rec.get("br", 0),
                    })
                    if t_epoch:
                        samples.setdefault(m, []).append((t_epoch, rec.get("sog", 9)))
                    d = rec.get("d")
                    if d and t_epoch:
                        d_samps.setdefault(m, []).append((t_epoch, d))
                    if m not in _enrich and rec.get("ty"):
                        _enrich[m] = ({"vessel_type": rec["ty"], "name": rec.get("n")}, {}, time.time())
        except Exception:
            continue
    # alongside-since reconstruction (walk samples; sog < threshold starts, >= clears)
    for m, s in samples.items():
        s.sort()
        alongside_since = None
        for t, sog in s:
            if sog < ALONGSIDE_SOG_MAX:
                if alongside_since is None:
                    alongside_since = t
            elif sog >= ALONGSIDE_SOG_MAX + 0.5:
                alongside_since = None
        if alongside_since:
            _alongside[m] = alongside_since
    # draught history must be chronological regardless of file order
    for m, lst in d_samps.items():
        lst.sort()
        _draught_hist[m] = deque((x for x in lst), maxlen=96)


def append_history(ships):
    try:
        day = time.strftime("%Y-%m-%d", time.localtime())
        with open(_hist_path(day), "a") as f:
            for s in ships:
                rec = {
                    "t": s["ts"], "m": s["mmsi"], "n": s["name"], "lat": s["lat"], "lon": s["lon"],
                    "sog": s["sog"], "nav": s["nav_code"], "ty": s["type"], "tc": s["type_class"],
                    "d": s["draught"], "dst": s["dest"], "km": s["dist_km"], "br": s["bearing"],
                }
                f.write(json.dumps(rec) + "\n")
    except Exception:
        pass


# ---------- trends ----------
def draught_trend(mmsi, draught):
    if not draught or draught <= 0:
        return "unknown", ""
    now = time.time()
    hist = _draught_hist.setdefault(mmsi, deque(maxlen=96))
    if draught and draught > 0:
        if not hist or hist[-1][1] != draught:
            hist.append((now, draught))
    if len(hist) < 2:
        return "unknown", ""
    first = next((x for x in hist if now - x[0] <= TREND_WINDOW_S), hist[0])
    delta = draught - first[1]
    if abs(delta) < TREND_M:
        return "steady", "—"
    return ("loading", "▲") if delta > 0 else ("unloading", "▼")


def alongside_disp(mmsi, now):
    since = _alongside.get(mmsi)
    if not since:
        return ""
    mins = int((now - since) / 60)
    if mins < 0:
        return ""
    hm = time.strftime("%H:%M", time.localtime(since))
    if mins < 90:
        return f"since {hm} ({mins}m)"
    return f"since {hm} ({mins // 60}h{mins % 60:02d}m)"


def minutes_ago(ts_iso):
    if not ts_iso:
        return None
    try:
        t = calendar.timegm(time.strptime(ts_iso[:19], "%Y-%m-%dT%H:%M:%S"))  # AIS timestamps are UTC
        return max(0, int((time.time() - t) / 60))
    except Exception:
        return None


def parse_ts(ts_iso):
    try:
        return calendar.timegm(time.strptime(ts_iso[:19], "%Y-%m-%dT%H:%M:%S"))  # UTC
    except Exception:
        return 0


# ---------- poll ----------
def poll_once():
    """Fetch + filter + enrich + build snapshot. Raises on total feed failure."""
    now = time.time()
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    from_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - QUERY_WINDOW_H * H))

    # 1. radius query with explicit time window (API default 2h is too flappy)
    rows = api_get("/location/vessels/radius",
                   {"filter.latitude": OBS_LAT, "filter.longitude": OBS_LON,
                    "filter.radius": int(QUERY_RADIUS_M),
                    "time.from": from_iso, "time.to": now_iso}).get("vessels", [])

    # 2. watchlist batch for continuity (ships seen recently, may have left radius window)
    #    + seeded known ships (VesselAPI radius omits berthed cargo — direct lookup works)
    with _lock:
        watch = [m for m, r in _seen.items() if now - r["t"] < WATCHLIST_H * H]
    watch = list(dict.fromkeys(watch + SEED_MMSIS))
    if watch:
        try:
            batch = api_get("/vessels/positions",
                            {"filter.ids": ",".join(str(m) for m in watch[:25]), "filter.idType": "mmsi"}).get("vesselPositions", [])
            rows.extend(batch)
        except Exception:
            pass  # continuity is best-effort; radius alone still works

    # 3. dedupe by mmsi keeping newest
    best = {}
    for r in rows:
        m = r.get("mmsi")
        if not m:
            continue
        cur = best.get(m)
        if cur is None or (r.get("timestamp") or "") > (cur.get("timestamp") or ""):
            best[m] = r

    # 4. build live ships (viewport filter) + ghost ships (grace)
    ships = []
    for mmsi, r in best.items():
        lat, lon = r.get("latitude"), r.get("longitude")
        if lat is None or lon is None:
            continue
        dist = haversine_km(OBS_LAT, OBS_LON, lat, lon)
        brg = bearing_deg(OBS_LAT, OBS_LON, lat, lon)
        bname, _bvis = nearest_berth(lat, lon)
        in_view = any(in_arc(brg, lo, hi) for lo, hi in VISIBLE_ARCS) and dist <= MAX_KM
        # ships at a known berth bypass the arc (they're at the port regardless);
        # everything else must be inside the calibrated visible wedge
        if not in_view and bname is None:
            continue
        ships.append(("live", mmsi, r, lat, lon, dist, brg))

    # ghosts: known ships not in live viewport, still within grace
    live_mmsi = {s[1] for s in ships}
    with _lock:
        for m, rec in list(_seen.items()):
            if m in live_mmsi:
                continue
            age = now - rec["t"]
            grace = GRACE_MOORED_H * H if rec.get("moored") else GRACE_UNDERWAY_H * H
            if age >= grace:
                continue
            ships.append(("ghost", m, rec, rec["lat"], rec["lon"], rec.get("km", 0), rec.get("br", 0)))

    # known ships absent from the live feed + still in the DP World schedule:
    # render them as SCHEDULE cards (source_detail=dpworld) at their assigned
    # berth. NO fabricated position and NO assumed "Moored" — presence is gated
    # on an active LOAD/DISCHARGE op in dpworld_ops(). When a vessel leaves the
    # DP World schedule it leaves the widget (no seed-forever stale card). A
    # live feed (VesselAPI / future AISStream) that reports the vessel overrides
    # the schedule card via the normal best[] merge.
    _dp_ops_here = dpworld_ops()  # {NAME(upper): {...}}, cached 12h
    present = {s[1] for s in ships}
    present_names = {s[2].get("name", "").upper() for s in ships}
    with _lock:
        # Surface EVERY vessel DP World shows in an active LOAD/DISCHARGE op,
        # not just the seeded 3. Seeded/mapped ships keep their known berth;
        # unseeded vessels get a stable synthetic identity + render at the
        # terminal (position from the first visible berth) as schedule cards.
        for dp_name, dp_entry in _dp_ops_here.items():
            if dp_entry.get("op") not in ("LOAD", "DISCHARGE"):
                continue  # not actively worked at this terminal -> don't render
            if not _dp_has_arrived(dp_entry):
                continue  # future ETA call — not physically here yet
            mmsi, vtype, flag, mt_url = _sched_identity(dp_name)
            berth = None
            # seeded/mapped ship -> use its known berth
            for _bm, _bi in SEED_SHIPS.items():
                if _bi["name"].upper() == dp_name:
                    berth = next((b for b in BERTHS if b[0] == _bi["berth"]), None)
                    break
            if berth is None:
                # unseeded -> first VISIBLE berth (blocked berths are behind buildings)
                berth = next((b for b in BERTHS if b[4] == True), None)
            if not berth:
                continue
            if mmsi in present or dp_name in present_names:
                continue
            _bn, b_lat, b_lon, _rad, _bvis = berth
            dist = haversine_km(OBS_LAT, OBS_LON, b_lat, b_lon)
            brg = bearing_deg(OBS_LAT, OBS_LON, b_lat, b_lon)
            # schedule card: no live AIS position fields (lat/lon absent) —
            # identity + op from the schedule, position from the berth map
            rec = {"t": now, "sog": None, "nav": None, "name": _smart_name(dp_name),
                   "type": vtype, "type_class": "cargo", "lat": b_lat,
                   "lon": b_lon, "moored": True, "km": round(dist, 1),
                   "br": int(brg), "flag": flag, "mt_url": mt_url,
                   "from_schedule": True, "dp_op": dp_entry.get("op", "")}
            ships.append(("sched", mmsi, rec, b_lat, b_lon, dist, brg))


    out = []
    _dpworld_ops_upper = dpworld_ops()  # {NAME: {op, eta, arrived, erd, cutoff}}, cached 12h
    for kind, mmsi, r, lat, lon, dist, brg in ships:
        last_ts = r.get("timestamp") or (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(r["t"])) if kind in ("ghost", "seed", "sched") else "")
        last_min = minutes_ago(last_ts)
        if kind in ("ghost", "seed", "sched"):
            if kind == "ghost":
                with _lock:
                    rec = _seen.get(mmsi, {})
            else:
                rec = r  # seed/sched rec built in the synthesis/schedule loop
            vtype = rec.get("type") or ""
            tcls = rec.get("type_class") or type_class(vtype)
            if tcls != "cargo" and not SHOW_HARBOUR:
                continue
            with _lock:
                hist = _draught_hist.get(mmsi)
            draught = hist[-1][1] if hist else 0
            details, eta = {}, {}
            name = rec.get("name") or f"MMSI {mmsi}"
            flag = rec.get("flag") or ""
            nav_code = rec.get("nav")
            sog = rec.get("sog")
            dest = ""
            eta_disp = ""
            length = None
        else:
            details, eta = get_enrich(mmsi)
            vtype = details.get("vessel_type") or ""
            tcls = type_class(vtype)
            # seeded known ships: positions lookup omits vessel_type, so force
            # cargo classification from the static table (else cargo-only drops them)
            if mmsi in SEED_SHIPS and tcls != "cargo":
                vtype = SEED_SHIPS[mmsi]["type"]
                tcls = "cargo"
            if tcls != "cargo" and not SHOW_HARBOUR:
                continue
            length = details.get("length")
            draught = eta.get("draught") or 0
            name = r.get("vessel_name") or details.get("name") or f"MMSI {mmsi}"
            flag = details.get("country_code") or ""
            nav_code = r.get("nav_status")
            try:
                nav_code = int(nav_code)
            except (TypeError, ValueError):
                nav_code = None
            sog = r.get("sog")
            dest = (eta.get("destination") or "").strip()
            eta_iso = eta.get("eta") or ""
            eta_disp = ""
            if dest and eta_iso and not eta_iso.startswith("0001-"):
                try:
                    y, mo, d = eta_iso[:10].split("-")
                    eta_disp = f"{mo}-{d}"
                except Exception:
                    eta_disp = ""

        trend, arrow = draught_trend(mmsi, draught)
        stale = last_min is not None and last_min > STALE_MIN
        nav_label = NAV_STATUS.get(nav_code, f"Status {nav_code}") if nav_code is not None else "—"
        alongside = alongside_disp(mmsi, now)
        arc_desc = " + ".join(f"{int(lo)}°–{int(hi)}°" for lo, hi in VISIBLE_ARCS)
        tip_pos = (f"{dist:.1f} km from your window at {int(brg)}° ({compass(brg)}) — "
                   f"inside your visible arc {arc_desc}")
        tip_identity = f"{name} · {vtype or 'Unknown type'}"
        if flag:
            tip_identity += f" · {flag} flag"
        if length:
            tip_identity += f" · {length} m LOA"
        if details.get("breadth"):
            tip_identity += f" × {details['breadth']} m"
        if dest:
            tip_dest = (f"Crew-reported destination: {dest}" +
                        (f" · ETA {eta_disp}" if eta_disp else "") +
                        " — reported via AIS, can be stale or generic")
        else:
            tip_dest = "No destination reported — crew-reported via AIS, often generic or missing at berth"
        tip_draught = {
            "loading": f"{draught:.1f} m draught and rising → loading (sitting deeper)",
            "unloading": f"{draught:.1f} m draught and falling → unloading (getting lighter)",
            "steady": f"{draught:.1f} m draught — steady",
            "unknown": (f"{draught:.1f} m draught" if draught else "Draught not reported by this vessel"),
        }[trend]
        if last_min is not None:
            tip_seen = (f"Last AIS position {last_min} min ago. Moored ships broadcast every ~3 min; "
                        "a gap over 15 min is usually coverage loss, not departure.")
        elif kind == "sched":
            tip_seen = (f"DP World schedule: {r.get('dp_op', 'worked here')} — no live AIS position. "
                        f"Rendered from the berth map; live AIS resumes when a feed reports it.")
        elif kind == "seed":
            tip_seen = (f"Position from berth map — VesselAPI feed is omitting this known ship "
                        f"(data quirk). Live AIS resumes when the feed returns it.")
        else:
            tip_seen = "Position age unknown"

        # update _seen + alongside state
        berth_name, berth_visible = nearest_berth(lat, lon)
        # visible-only: ships at blocked berths are behind buildings — skip them
        if not berth_visible:
            continue
        # DP World schedule operation (LOAD/DISCHARGE) + dates, matched by vessel name
        dp_entry = _dpworld_ops_upper.get(name.upper(), {})
        cargo_op = dp_entry.get("op", "")
        dp_eta = dp_entry.get("eta", "")
        dp_arrived = dp_entry.get("arrived", "")
        dp_erd = dp_entry.get("erd", "")
        dp_cutoff = dp_entry.get("cutoff", "")
        dp_depart = _depart_approx(dp_cutoff) if dp_cutoff else ""
        dp_arrived_rel = _rel_phrase(_days_between(dp_arrived), future=False)
        dp_depart_rel = _rel_phrase(_days_between(dp_depart), future=True)
        # plausibility guard: don't show a departure that predates arrival or
        # falls in the past while the ship is still moored (stale cutoff)
        moored_now = (sog is not None and sog < ALONGSIDE_SOG_MAX) or (
            nav_code is not None and nav_code in MOORED_NAV)
        if not _depart_usable(dp_depart, dp_arrived, moored_now):
            dp_depart = ""
            dp_depart_rel = ""
        # capacity / build-year from the static seed table where verified
        cap = SEED_SHIPS.get(mmsi, {})
        dwt = cap.get("dwt")
        built = cap.get("built")
        with _lock:
            _seen[mmsi] = {
                "t": parse_ts(last_ts) or now, "sog": sog, "nav": nav_code,
                "name": name, "type": vtype, "type_class": tcls, "lat": lat, "lon": lon,
                "moored": (sog is not None and sog < ALONGSIDE_SOG_MAX) or nav_code in MOORED_NAV,
                "km": round(dist, 1), "br": int(brg),
            }
            if kind == "live":
                if sog is not None and sog < ALONGSIDE_SOG_MAX and mmsi not in _alongside:
                    _alongside[mmsi] = parse_ts(last_ts) or now
                elif sog is not None and sog >= ALONGSIDE_SOG_MAX + 0.5:
                    _alongside.pop(mmsi, None)

        out.append({
            "ts": last_ts, "mmsi": str(mmsi), "name": name, "type": vtype, "type_class": tcls,
            "size_class": size_class(length) if tcls == "cargo" else (size_class(length) or "Harbour craft"),
            "flag": flag, "flag_name": country_name(flag), "len_m": length, "beam_m": details.get("breadth"),
            "sog": sog, "nav_code": nav_code, "nav_status": nav_label,
            "dest": dest, "eta_disp": eta_disp, "draught": round(draught, 1) if draught else None,
            "trend": trend, "trend_arrow": arrow, "dist_km": round(dist, 1),
            "bearing": int(brg), "bearing_disp": compass(brg), "last_seen_min": last_min,
            "stale": stale, "ghost": kind == "ghost",
            "synthetic": kind in ("seed", "sched"), "alongside_disp": alongside,
            "berth": berth_name or "", "berth_visible": berth_visible,
            "source_detail": (
                "aisstream" if r.get("_ws_berth") else
                "vesselapi" if kind == "live" else
                "dpworld" if kind == "sched" else
                "vesselapi" if kind == "ghost" else
                "seed" if kind == "seed" else "dpworld"
            ),
            "berth_identity": berth_name or "",
            "cargo_op": cargo_op, "dwt": dwt, "built": built,
            "dp_eta": dp_eta, "dp_arrived": dp_arrived, "dp_erd": dp_erd,
            "dp_cutoff": dp_cutoff, "dp_depart": dp_depart,
            "dp_arrived_rel": dp_arrived_rel, "dp_depart_rel": dp_depart_rel,
            "mt_url": r.get("mt_url") or f"https://www.marinetraffic.com/en/ais/details/ships/mmsi:{mmsi}",
            "tip_identity": tip_identity, "tip_pos": tip_pos, "tip_dest": tip_dest,
            "tip_draught": tip_draught, "tip_seen": tip_seen,
        })

    out.sort(key=lambda s: (s["ghost"], not s.get("berth_visible", True),
                            s["type_class"] != "cargo", s["dist_km"]))
    harbour = sum(1 for s in out if s["type_class"] != "cargo")
    append_history(out)
    return {
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "error": None, "feed_status": "ok", "count": len(out), "harbour_count": harbour,
        "ships": out,
    }


def degraded_snapshot(reason=""):
    """Feed-independent fallback: port schedule + berth map + seed ships.

    Built when the live VesselAPI feed is down / quota-throttled / errored, so
    the widget shows known ships (name, type, berth, cargo op, dist/bearing)
    instead of 'feed unavailable'. No AIS calls — DP World schedule is free
    (no quota), positions come from the calibrated BERTHS map.
    """
    now = time.time()
    ops = dpworld_ops()  # free, no quota — works while VesselAPI is dead
    out = []
    for dp_name, dp_entry in ops.items():
        # only render vessels still actively worked at this terminal per the
        # DP World schedule (no stale seed-forever cards)
        if dp_entry.get("op") not in ("LOAD", "DISCHARGE"):
            continue
        if not _dp_has_arrived(dp_entry):
            continue  # future ETA call — not physically here yet
        mmsi, vtype, flag, mt_url = _sched_identity(dp_name)
        berth = None
        for _bm, _bi in SEED_SHIPS.items():
            if _bi["name"].upper() == dp_name:
                berth = next((b for b in BERTHS if b[0] == _bi["berth"]), None)
                break
        if berth is None:
            berth = next((b for b in BERTHS if b[4] == True), None)
        if not berth:
            continue
        _bn, b_lat, b_lon, _rad, bvis = berth
        if not bvis:
            continue  # blocked berth — not visible from the window
        dist = haversine_km(OBS_LAT, OBS_LON, b_lat, b_lon)
        brg = bearing_deg(OBS_LAT, OBS_LON, b_lat, b_lon)
        name = _smart_name(dp_name)
        vtype = vtype
        berth_label = next((_bi["berth"] for _bm, _bi in SEED_SHIPS.items()
                            if _bi["name"].upper() == dp_name), berth[0])
        cargo_op = dp_entry.get("op", "")
        dp_arrived = dp_entry.get("arrived", "")
        dp_cutoff = dp_entry.get("cutoff", "")
        dp_depart = _depart_approx(dp_cutoff) if dp_cutoff else ""
        dp_arrived_rel = _rel_phrase(_days_between(dp_arrived), future=False)
        dp_depart_rel = _rel_phrase(_days_between(dp_depart), future=True)
        # plausibility guard: degraded mode ships are always moored, so a
        # past departure estimate is stale data — suppress it
        if not _depart_usable(dp_depart, dp_arrived, moored=True):
            dp_depart = ""
            dp_depart_rel = ""
        alongside = alongside_disp(mmsi, now)
        out.append({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
            "mmsi": str(mmsi), "name": name, "type": vtype, "type_class": "cargo",
            "size_class": "Handysize",
            "flag": flag, "flag_name": country_name(flag),
            "len_m": None, "beam_m": None,
            "sog": 0, "nav_code": None, "nav_status": "—",
            "dest": "", "eta_disp": "", "draught": None,
            "trend": "unknown", "trend_arrow": "—",
            "dist_km": round(dist, 1), "bearing": int(brg), "bearing_disp": compass(brg),
            "last_seen_min": None, "stale": False, "ghost": False,
            "synthetic": True, "alongside_disp": alongside,
            "berth": berth_label, "berth_visible": True,
            "source_detail": "dpworld", "berth_identity": berth_label,
            "cargo_op": cargo_op, "dwt": None, "built": None,
            "dp_eta": dp_entry.get("eta", ""), "dp_arrived": dp_arrived,
            "dp_erd": dp_entry.get("erd", ""), "dp_cutoff": dp_cutoff,
            "dp_depart": dp_depart, "dp_arrived_rel": dp_arrived_rel,
            "dp_depart_rel": dp_depart_rel,
            "mt_url": mt_url or f"https://www.marinetraffic.com/en/ais/details/ships/mmsi:{mmsi}",
            "tip_identity": f"{name} · {vtype}",
            "tip_pos": f"Berth map position — DP World schedule has {name} in {cargo_op or 'service'} here",
            "tip_dest": "Destination not available — live AIS offline (schedule mode)",
            "tip_draught": "Draught not available in schedule mode",
            "tip_seen": f"DP World schedule: {cargo_op or 'worked here'} — no live AIS position. Schedule data only.",
        })
    out.sort(key=lambda s: s["dist_km"])
    return {
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "error": None, "feed_status": "degraded", "count": len(out), "harbour_count": 0,
        "ships": out,
    }


def poll_loop():
    global _snapshot
    while True:
        try:
            snap = poll_once()
            with _lock:
                _snapshot = snap
        except Exception as e:
            # build the degraded snapshot OUTSIDE the lock (it does a DP World
            # network fetch — holding _lock would block /api/ships for seconds)
            degraded = None
            if not _snapshot.get("ships"):
                try:
                    degraded = degraded_snapshot(str(e))
                except Exception as e2:
                    degraded = {"error": f"feed error: {e} (degraded: {e2})",
                                "feed_status": "error", "count": 0, "ships": []}
            with _lock:
                if degraded is not None:
                    _snapshot = degraded
                else:
                    prev = _snapshot
                    prev["error"] = f"feed error: {e}"
                    prev["feed_status"] = "stale"
        # quota auto-throttle: keep the feed alive through the month
        sleep_s = POLL_S
        if _rate_remaining is not None and _rate_remaining <= QUOTA_THROTTLE_AT:
            sleep_s = QUOTA_THROTTLE_S
        time.sleep(sleep_s)


# ---------- AISStream websocket consumer (stdlib RFC6455, no deps) ----------
def _ws_send_frame(sock, opcode, payload):
    """Send a client->server WS frame (masked)."""
    mask = os.urandom(4)
    masked = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
    ln = len(payload)
    if ln < 126:
        hdr = bytes([0x80 | opcode, 0x80 | ln])
    elif ln < 65536:
        hdr = bytes([0x80 | opcode, 0x80 | 126]) + ln.to_bytes(2, "big")
    else:
        hdr = bytes([0x80 | opcode, 0x80 | 127]) + ln.to_bytes(8, "big")
    sock.sendall(hdr + mask + masked)


def _ws_recv_frame(sock):
    """Read a single server->client WS frame, masking applied.
    Returns (opcode, payload_bytes). Assumes messages < 64 KiB."""
    h = sock.recv(2)
    while len(h) < 2:
        c = sock.recv(2 - len(h))
        if not c:
            raise ConnectionError("ws closed mid-header")
        h += c
    b1, b2 = h
    opcode = b1 & 0x0F
    masked = (b2 >> 7) & 1
    ln = b2 & 0x7F
    if ln == 126:
        ext = sock.recv(2)
        while len(ext) < 2:
            ext += sock.recv(2 - len(ext))
        ln = int.from_bytes(ext, "big")
    elif ln == 127:
        ext = sock.recv(8)
        ln = int.from_bytes(ext, "big")
    mask = sock.recv(4) if masked else b""
    payload = b""
    while len(payload) < ln:
        chunk = sock.recv(ln - len(payload))
        if not chunk:
            raise ConnectionError("ws closed mid-frame")
        payload += chunk
    if masked and len(mask) == 4:
        payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
    return opcode, payload


def _ws_record(mmsi, lat, lon, sog, nav):
    if not mmsi:
        return
    with _ws_lock:
        _ws_pos[int(mmsi)] = {"t": time.time(),
                              "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                              "lat": lat, "lon": lon, "sog": sog, "nav": nav}
        _ws_alive["t"] = time.time()


def ais_ws_loop():
    """Connect to AISStream, subscribe to a bounding box around the observer,
    and record PositionReport messages into _ws_pos. Reconnects with backoff;
    never crashes the process."""
    if not AISSTREAM_KEY:
        return
    retry = 5.0
    while True:
        sock = None
        try:
            ctx = ssl.create_default_context()
            raw = socket.create_connection((AISSTREAM_WS_HOST, 443), timeout=20)
            sock = ctx.wrap_socket(raw, server_hostname=AISSTREAM_WS_HOST)
            wkey = base64.b64encode(os.urandom(16)).decode()
            req = (f"GET {AISSTREAM_WS_PATH} HTTP/1.1\r\n"
                   f"Host: {AISSTREAM_WS_HOST}\r\n"
                   "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {wkey}\r\nSec-WebSocket-Version: 13\r\n\r\n")
            sock.sendall(req.encode())
            resp = b""
            while b"\r\n\r\n" not in resp:
                chunk = sock.recv(4096)
                if not chunk:
                    raise ConnectionError("closed during handshake")
                resp += chunk
            st = resp.split(b"\r\n", 1)[0].decode(errors="replace")
            if " 101 " not in st:
                raise ConnectionError(f"ws handshake failed: {st}")
            # subscribe: bounding box around the observer (optional slot — on
            # failure we just relay the stream's own close and back off)
            bb = [[[OBS_LAT - AISSTREAM_BOX_DEG, OBS_LON - AISSTREAM_BOX_DEG],
                   [OBS_LAT + AISSTREAM_BOX_DEG, OBS_LON + AISSTREAM_BOX_DEG]]]
            sub = {"APIKey": AISSTREAM_KEY, "BoundingBoxes": bb}
            if AISSTREAM_FILTER_TYPES:
                sub["FilterMessageTypes"] = AISSTREAM_FILTER_TYPES
            _ws_send_frame(sock, 0x1, json.dumps(sub).encode())
            # Moored Class A vessels re-broadcast every ~3 min, so use a generous
            # recv timeout (otherwise an idle-but-healthy stream times out before
            # the first fix arrives).
            sock.settimeout(90)
            retry = 5.0  # connected — reset backoff
            while True:
                op, payload = _ws_recv_frame(sock)
                if op == 0x9:      # ping -> pong
                    _ws_send_frame(sock, 0xA, payload)
                    continue
                if op == 0x8:      # close
                    raise ConnectionError("server close")
                if op not in (0x1, 0x2):  # text OR binary(JSON) frames
                    continue
                try:
                    d = json.loads(payload.decode(errors="replace"))
                except Exception:
                    continue
                meta = d.get("MetaData", {}) or {}
                msg = d.get("Message", {}) or {}
                mt = d.get("MessageType") or ""
                body = msg.get(mt) if isinstance(msg.get(mt), dict) else msg
                mmsi = meta.get("MMSI") or body.get("UserID") or msg.get("UserID")
                if mmsi is None:
                    continue
                name = (body.get("Name") or meta.get("ShipName") or "").strip()
                if mt in ("StaticDataReport", "ShipStaticData") or (
                        not mt and name and body.get("Latitude") is None):
                    if name or body.get("Destination"):
                        if name:
                            _ws_names[int(mmsi)] = name
                        prev = _ws_meta.get(int(mmsi)) or {}
                        _ws_meta[int(mmsi)] = {
                            "name": name or prev.get("name", ""),
                            "dest": (body.get("Destination") or "").strip() or prev.get("dest", ""),
                            "eta": body.get("Eta") or prev.get("eta", ""),
                        }
                        _ws_note(int(mmsi), name)
                    continue
                # AISStream sends position in 1/600000 deg in Message, and
                # plain degrees in MetaData.latitude/longitude. Prefer Message,
                # but only rescale when the magnitude proves it's raw units
                # (real degrees are always |lat|<=90, |lon|<=180).
                lat = body.get("Latitude")
                lon = body.get("Longitude")
                if lat is not None and lon is not None:
                    if abs(lat) > 90 or abs(lon) > 180:
                        lat = lat / 600000.0
                        lon = lon / 600000.0
                else:
                    lat = meta.get("latitude")
                    lon = meta.get("longitude")
                if lat is None or lon is None:
                    continue
                sog_raw = body.get("Sog")
                sog = sog_raw
                if sog is not None and sog > 60:   # raw 0.1-kt units
                    sog = sog / 10.0
                nav = body.get("NavigationalStatus")
                _ws_record(mmsi, float(lat), float(lon), sog, nav)
                _ws_note(int(mmsi), name)
        except Exception as e:
            print(f"aisstream ws error: {e}", flush=True)
        finally:
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
        time.sleep(retry)
        retry = min(retry * 2, 120)


def _ws_overlay(snap):
    """Apply fresh AISStream positions onto a snapshot's ships at request time.
    Any ship with a fresh WS fix is promoted to source_detail='aisstream' (live)
    and its position/SOG refreshed; feed_status flips to 'live' when the WS
    slot is actively delivering. No-op when AISStream is disabled or silent."""
    if not AISSTREAM_KEY:
        snap["predict"] = predict_block(snap)
        return snap
    now = time.time()
    with _ws_lock:
        alive = (now - _ws_alive["t"]) <= AISSTREAM_TTL_S
        fresh = {m: w for m, w in _ws_pos.items() if now - w["t"] <= AISSTREAM_TTL_S}
    if not fresh:
        snap["predict"] = predict_block(snap)
        return snap  # keep existing feed_status; AIS just not reporting right now
    out = []
    touched = 0
    for s in snap.get("ships", []):
        try:
            m = int(s.get("mmsi"))
        except (TypeError, ValueError):
            m = None
        w = fresh.get(m) if m is not None else None
        if w:
            s = dict(s)
            s["source_detail"] = "aisstream"
            s["synthetic"] = False if s.get("synthetic") else False
            if s.get("ghost"):
                s["ghost"] = False
            s["lat"] = round(w["lat"], 6)
            s["lon"] = round(w["lon"], 6)
            if w["sog"] is not None:
                s["sog"] = round(w["sog"], 1)
            if w["nav"] is not None:
                s["nav_code"] = w["nav"]
                s["nav_status"] = NAV_STATUS.get(w["nav"], f"Status {w['nav']}")
            s["stale"] = False
            s["last_seen_min"] = 0
            if s.get("berth") is None or not s.get("berth"):
                bname, _bvis = nearest_berth(w["lat"], w["lon"])
                if bname:
                    s["berth"] = bname
            touched += 1
        out.append(s)
    snap = dict(snap)
    snap["ships"] = out
    if touched:
        snap["ais_status"] = "live"
        snap["predict"] = predict_block(snap)
        snap["feed_status"] = "live"
    else:
        snap["ais_status"] = "stale"
    return snap


class Handler(HelperHandler):
    def do_GET(self):
        if self.path in ("/api/ships", "/"):
            with _lock:
                body = json.dumps(_ws_overlay(_snapshot)).encode()
            self._send_bytes(200, body)
        elif self.path == "/healthz":
            self._send_bytes(200, b"ok")
        else:
            self._send_bytes(404, b"not found")


if __name__ == "__main__":
    os.makedirs(HISTORY_DIR, exist_ok=True)
    prune_history()
    load_history()
    if AISSTREAM_KEY:
        threading.Thread(target=ais_ws_loop, daemon=True).start()
    t = threading.Thread(target=poll_loop, daemon=True)
    t.start()
    try:
        make_server(Handler, PORT).serve_forever()
    except KeyboardInterrupt:
        pass
