#!/usr/bin/env python3
"""mtg-helper: MTG feeds for the Glance dashboard MTG page.

Endpoints:
  /api/commander  — Commander of the Day (Scryfall, date-seeded, stable all day)
  /api/schedule   — MTG Arena events (Draftsim schedule table via Firecrawl, 6h cache)
  /api/sets       — Next upcoming set + countdown (Scryfall /sets, 24h cache)
  /healthz

Commander selection: deterministic per day — seed = YYYYMMDD, index into the
top-175 commanders on Scryfall (ordered by edhrec rank). Dedupes against the
last 7 days (best-effort history in /tmp). Falls back to a curated list if
Scryfall is unreachable.

Config (env):
  FIRECRAWL_URL     default http://firecrawl-api:3002
  HTTP_PORT         default 8791
  SCHEDULE_CACHE_S  default 21600 (6h)
  SETS_CACHE_S      default 86400 (24h)
"""
import html
import json
import os
import re
import threading
import time
import urllib.error
from datetime import date, datetime

from helper_common import HelperHandler, http_get, http_json, make_server

FIRECRAWL_URL = os.environ.get("FIRECRAWL_URL", "http://firecrawl-api:3002")
HTTP_PORT = int(os.environ.get("HTTP_PORT", "8791"))
SCHEDULE_CACHE_S = int(os.environ.get("SCHEDULE_CACHE_S", "43200"))
SETS_CACHE_S = int(os.environ.get("SETS_CACHE_S", "86400"))
REDDIT_CACHE_S = int(os.environ.get("REDDIT_CACHE_S", "43200"))
SCRYFALL = "https://api.scryfall.com"
SCHEDULE_URL = "http://mtgpile.com/api/v1/events/arena/upcoming.json"
OFFICIAL_SCHEDULE_URL = "https://magic.wizards.com/en/news/mtg-arena/the-hobbit-event-schedule"
SCHEDULE_MAX = int(os.environ.get("SCHEDULE_MAX", "10"))
UA = "Assistant-glance-mtg/1.0 (homelab dashboard)"
REDDIT_UA = "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0"


def _json_get(url, timeout=30):
    return http_json(url, headers={"User-Agent": UA, "Accept": "application/json"}, timeout=timeout)

lock = threading.Lock()
STATE = {
    "commander": None, "commander_ts": 0, "commander_error": "",
    "schedule": None, "schedule_ts": 0, "schedule_error": "",
    "sets": None, "sets_ts": 0, "sets_error": "",
    "reddit": {}, "reddit_ts": {}, "reddit_error": {}, "reddit_err_ts": {},
    "reddit_loading": set(),
}

MONTHS = {m[:3].lower(): i + 1 for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"])}
MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# WUBRG identity colors (used for the colored dots beside the commander name)
COLOR_HEX = {"W": "#f8f6e3", "U": "#1f6fd6", "B": "#3b3b3b",
             "R": "#d43f2a", "G": "#2f8f3e", "C": "#8a8f98"}


def _identity(ci):
    """color_identity list -> [{"code","color"}, ...] for template dots."""
    return [{"code": c, "color": COLOR_HEX.get(c, "#8a8f98")} for c in ci]

# Curated fallback commanders (used only when Scryfall is unreachable)
FALLBACK_COMMANDERS = [
    ("Atraxa, Praetors' Voice", "{G}{W}{U}{B}", "Legendary Creature — Phyrexian Owner", "New Phyrexia", "mythic", ["G", "W", "U", "B"]),
    ("Kaalia of the Vast", "{1}{W}{B}{R}", "Legendary Creature — Human Cleric", "Commander 2013", "mythic", ["W", "B", "R"]),
    ("The Ur-Dragon", "{4}{W}{U}{B}{R}{G}", "Legendary Creature — Dragon Avatar", "Commander 2017", "mythic", ["W", "U", "B", "R", "G"]),
    ("Edgar Markov", "{3}{W}{B}", "Legendary Creature — Vampire Knight", "Commander 2017", "mythic", ["W", "B"]),
    ("Muldrotha, the Gravetide", "{3}{B}{G}{U}", "Legendary Creature — Elemental Avatar", "Commander 2018", "mythic", ["B", "G", "U"]),
    ("Kenrith, the Returned King", "{4}{W}", "Legendary Creature — Human Noble", "Throne of Eldraine", "mythic", ["W", "U", "B", "R", "G"]),
    ("Yuriko, the Tiger's Shadow", "{1}{U}{B}", "Legendary Creature — Human Ninja", "C18", "mythic", ["U", "B"]),
    ("Ghyrson Starn, Kelermorph", "{1}{U}{R}", "Legendary Creature — Tyranid", "Warhammer 40k", "mythic", ["U", "R"]),
    ("Krenko, Mob Boss", "{2}{R}{R}", "Legendary Creature — Goblin Warrior", "Magic 2013", "mythic", ["R"]),
    ("Chatterfang, Squirrel General", "{2}{G}{B}", "Legendary Creature — Squirrel Noble", "MH2", "mythic", ["G", "B"]),
    ("Lathril, Blade of the Elves", "{2}{B}{G}", "Legendary Creature — Elf Noble", "Kaldheim", "mythic", ["B", "G"]),
    ("Wilhelt, the Rotcleaver", "{2}{U}{B}", "Legendary Creature — Zombie Warlock", "MID", "mythic", ["U", "B"]),
    ("Narset, Enlightened Master", "{3}{U}{R}{W}", "Legendary Creature — Human Monk", "Khans of Tarkir", "mythic", ["U", "R", "W"]),
    ("Oloro, Ageless Ascetic", "{W}{U}{B}", "Legendary Creature — Giant Wizard", "Commander 2013", "mythic", ["W", "U", "B"]),
    ("Miirym, Sentinel Wyrm", "{3}{G}{U}{R}", "Legendary Creature — Dragon Spirit", "C20", "mythic", ["G", "U", "R"]),
    ("Aesi, Tyrant of Gyre Strait", "{4}{G}{U}", "Legendary Creature — Serpent", "C20", "mythic", ["G", "U"]),
    ("Animar, Soul of Elements", "{U}{R}{G}", "Legendary Creature — Elemental", "Commander 2011", "mythic", ["U", "R", "G"]),
    ("Korvold, Fae-Cursed King", "{1}{B}{R}{G}", "Legendary Creature — Dragon Noble", "Commander 2019", "mythic", ["B", "R", "G"]),
    ("Gishath, Sun's Avatar", "{5}{R}{G}{W}", "Legendary Creature — Dinosaur Avatar", "IXL", "mythic", ["R", "G", "W"]),
    ("Kinnan, Bonder Prodigy", "{G}{U}", "Legendary Creature — Human Druid", "IKO", "mythic", ["G", "U"]),
]


def scryfall_get(path):
    return http_json(SCRYFALL + path, headers={
        "User-Agent": UA, "Accept": "application/json"}, timeout=30)


def firecrawl_scrape(url, fmt="rawHtml", timeout=60000):
    data = http_json(FIRECRAWL_URL + "/v1/scrape",
                     data=json.dumps({"url": url, "formats": [fmt], "timeout": timeout}).encode(),
                     headers={"Content-Type": "application/json"},
                     timeout=timeout + 30)
    if data.get("error"):
        raise RuntimeError("firecrawl: %s" % data["error"])
    d = data.get("data") or {}
    return d.get(fmt, "") or ""


# ---------------------------------------------------------------- commander

def _commander_history():
    try:
        with open("/tmp/mtg_commander_history.json") as f:
            return json.load(f)
    except Exception:
        return {"dates": [], "ids": []}


def _save_commander_history(h):
    try:
        with open("/tmp/mtg_commander_history.json", "w") as f:
            json.dump(h, f)
    except Exception:
        pass


def fetch_commander():
    today = date.today()
    seed = int(today.strftime("%Y%m%d"))
    try:
        data = scryfall_get("/cards/search?q=is%3Acommander&order=edhrec&unique=cards&page=1")
        cards = data.get("data") or []
        if not cards:
            raise RuntimeError("empty commander list")
        hist = _commander_history()
        recent_ids = set(hist.get("ids", [])[-7:])
        idx = seed % len(cards)
        chosen = None
        for _ in range(min(len(cards), 175)):
            cand = cards[idx % len(cards)]
            if cand.get("id") not in recent_ids or len(recent_ids) == 0:
                chosen = cand
                break
            idx += 1
        if chosen is None:
            chosen = cards[seed % len(cards)]
        img = ""
        if chosen.get("image_uris"):
            img = chosen["image_uris"].get("png") or ""
        elif chosen.get("card_faces") and chosen["card_faces"][0].get("image_uris"):
            img = chosen["card_faces"][0]["image_uris"].get("png") or ""
        uri = (chosen.get("scryfall_uri") or "").split("?")[0]
        result = {
            "date": today.isoformat(),
            "name": chosen.get("name", ""),
            "mana_cost": chosen.get("mana_cost", ""),
            "type_line": chosen.get("type_line", ""),
            "set_name": chosen.get("set_name", ""),
            "rarity": chosen.get("rarity", ""),
            "image": img,
            "scryfall_uri": uri,
            "colors": "".join(chosen.get("color_identity", [])),
            "color_identity": _identity(chosen.get("color_identity", [])),
        }
        hist["dates"] = (hist.get("dates", []) + [today.isoformat()])[-7:]
        hist["ids"] = (hist.get("ids", []) + [chosen.get("id", "")])[-7:]
        _save_commander_history(hist)
        return result
    except Exception as e:
        # curated fallback, indexed by day-of-year
        i = (today.timetuple().tm_yday - 1) % len(FALLBACK_COMMANDERS)
        name, mana, tl, s, r, ci = FALLBACK_COMMANDERS[i]
        return {
            "date": today.isoformat(),
            "name": name, "mana_cost": mana, "type_line": tl,
            "set_name": s, "rarity": r, "image": "",
            "scryfall_uri": "https://scryfall.com/search?q=!%22" + name.replace(" ", "%20") + "%22",
            "colors": "".join(ci),
            "color_identity": _identity(ci), "fallback": "true",
        }


# ---------------------------------------------------------------- sets

def fetch_sets():
    data = scryfall_get("/sets")
    today = date.today().isoformat()
    keep = ("expansion", "masters", "commander", "draft_innovation")
    up = [s for s in data.get("data", [])
          if s.get("released_at") and s["released_at"] >= today
          and s.get("set_type") in keep]
    up.sort(key=lambda s: s["released_at"])
    out = []
    for s in up[:6]:
        out.append({
            "name": s.get("name", ""),
            "code": s.get("code", ""),
            "released_at": s["released_at"],
            "set_type": s.get("set_type", ""),
            "days_until": (datetime.strptime(s["released_at"], "%Y-%m-%d").date() - date.today()).days,
        })
    if not out:
        raise RuntimeError("no upcoming sets")
    return {
        "sets": out,
        "active": out[0],
        "active_days_until": out[0]["days_until"],
        "upcoming": out[1:],
    }


# ---------------------------------------------------------------- schedule

def _clean(td):
    t = re.sub(r"<[^>]+>", "", td)
    t = html.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def _short_name(name):
    """Trim 'Magic: The Gathering | ' prefixes: 'Premier Draft: Magic: The
    Gathering | Marvel Super Heroes' -> 'Premier Draft: Marvel Super Heroes'."""
    n = re.sub(r"Magic: The Gathering[®™]?\s*[|–-]\s*", "", name, count=1)
    return n.strip()


def _short_entry(e):
    """'1,500 gems or 10,000 gold' -> '1.5k gems/10k gold'; 'Free' stays."""
    e = e.strip()
    if e.lower() == "free":
        return "Free"
    def num(m):
        n = int(m.group(0).replace(",", ""))
        return "%gk" % (n / 1000) if n >= 1000 else str(n)
    e = re.sub(r"\d[\d,]*", num, e)
    e = e.replace(" gems or ", " gems/").replace(" gold or ", " gold/")
    return e


def _type_prio(name):
    nl = name.lower()
    if nl.startswith("premier draft"):
        return 1
    if nl.startswith("quick draft"):
        return 2
    if nl.startswith("sealed"):
        return 3
    if nl.startswith("traditional"):
        return 4
    return 5


# ---------------------------------------------------------------- schedule


def _parse_mtgpile_date(s):
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except Exception:
        return None


def parse_schedule_json(payload):
    today = date.today()
    events = []
    raw = payload.get("events", []) if isinstance(payload, dict) else payload
    for e in raw:
        name = (e.get("full_title") or e.get("title") or "").strip()
        if not name:
            continue
        nl = name.lower()
        if not (nl.startswith("premier draft") or nl.startswith("quick draft")):
            continue
        start = _parse_mtgpile_date(e.get("start"))
        end = _parse_mtgpile_date(e.get("end")) or start
        if not start or end < today:
            continue
        set_name = (e.get("set") or "").strip()
        if set_name and set_name not in name:
            name_short = set_name
        else:
            name_short = name.replace(" - ", " ").replace(": ", " ")
            name_short = re.sub(r"^(premier|quick)\s+draft\s+", "", name_short, flags=re.IGNORECASE).strip()
        events.append({
            "name": name,
            "name_short": name_short,
            "set_name": set_name,
            "draft_type": "Premier" if nl.startswith("premier draft") else "Quick",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "start_disp": "%s %d" % (MONTH_ABBR[start.month - 1], start.day),
            "end_disp": "%s %d" % (MONTH_ABBR[end.month - 1], end.day),
            "draft": "true" if "draft" in name.lower() else "",
            "sealed": "true" if "sealed" in name.lower() else "",
            "midweek": "true" if "midweek" in name.lower() else "",
            "free": "true" if (e.get("category") or "").lower() == "other" or "free" in name.lower() else "",
            "live": "true" if start <= today <= end else "",
            "days": max(0, (start - today).days),
            "days_left": max(0, (end - today).days),
        })
    events.sort(key=lambda e: (0 if e["live"] == "true" else 1,
                               _type_prio(e["name"]), e["start"], e["name"]))
    return events


def fetch_schedule():
    payload = _json_get(SCHEDULE_URL, timeout=30)
    if not payload or not isinstance(payload, dict):
        raise RuntimeError("mtgpile: invalid response")
    all_ev = parse_schedule_json(payload)
    if not all_ev:
        raise RuntimeError("no current/upcoming events from mtgpile")
    quick = sum(1 for e in all_ev if e["name"].lower().startswith("quick draft"))
    # Compact widget: show only drafts in the next 7 days
    today = date.today()
    events = [e for e in all_ev if e["days"] <= 7][:SCHEDULE_MAX]
    return {
        "updated": time.strftime("%Y-%m-%d %H:%M"),
        "source": "mtgpile.com / Wizards schedule",
        "official": OFFICIAL_SCHEDULE_URL,
        "as_of": payload.get("as_of", ""),
        "events": events,
        "count": str(len(events)),
        "quick_draft_count": quick,
    }


# ---------------------------------------------------------------- reddit

def _rss_age(iso):
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        d = time.time() - t.timestamp()
        if d < 3600:
            return "%dm" % max(1, int(d // 60))
        if d < 86400:
            return "%dh" % int(d // 3600)
        return "%dd" % int(d // 86400)
    except Exception:
        return ""


def _sanitize_xml(data):
    """Reddit's RSS sometimes ships stray & and control chars — make it
    parseable XML 1.0 without dropping content."""
    text = data.decode("utf-8", "replace")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+);)", "&amp;", text)
    return text


def _parse_reddit_feed(xml_text):
    """Extract entry/title/link/updated via regex + html.unescape. Reddit's
    Atom feed is NOT guaranteed well-formed XML (stray &, bad char refs), so
    avoid a strict XML parse entirely — no ParseError possible."""
    posts = []
    for entry in re.findall(r"<entry>(.*?)</entry>", xml_text, re.S):
        title = re.search(r"<title>(.*?)</title>", entry, re.S)
        link = re.search(r'<link[^>]*href="([^"]+)"', entry)
        updated = re.search(r"<updated>(.*?)</updated>", entry, re.S)
        if not title or not link:
            continue
        t = re.sub(r"<[^>]+>", "", title.group(1))
        t = html.unescape(t).strip()
        if not t:
            continue
        posts.append({
            "title": t,
            "url": link.group(1),
            "age": _rss_age(updated.group(1) if updated else ""),
        })
    return posts


def _fetch_sub_rss(sub):
    """Fetch one subreddit's RSS text. Tries www (top/day) then old.reddit,
    backing off on 429 rate limits (3 attempts each)."""
    urls = [
        "https://www.reddit.com/r/%s/top/.rss?t=day" % sub,
        "https://old.reddit.com/r/%s/.rss" % sub,
    ]
    last = None
    for url in urls:
        for attempt in range(3):
            try:
                return http_get(url, headers={
                    "User-Agent": REDDIT_UA,
                    "Accept": "application/rss+xml, application/xml, */*",
                }, timeout=25)
            except urllib.error.HTTPError as e:
                last = e
                if e.code == 429:
                    time.sleep(15 * (attempt + 1))
                else:
                    break
    if last:
        raise last
    raise RuntimeError("reddit fetch failed")


def fetch_reddit(subs):
    groups = []
    for i, sub in enumerate(subs):
        raw = _fetch_sub_rss(sub)
        posts = _parse_reddit_feed(_sanitize_xml(raw))
        groups.append({"subreddit": sub, "posts": posts, "count": str(len(posts))})
        if i < len(subs) - 1:
            time.sleep(3)  # stagger sub fetches to stay under rate limits
    return {"updated": time.strftime("%H:%M"), "groups": groups}


def reddit_refresh_async(key, subs):
    """Fetch reddit in a background thread. A Glance request must NEVER block on
    reddit: cold/rate-limited upstreams (25s x 3 attempts per sub) exceed the
    widget timeout and surface as "context deadline exceeded"."""
    with lock:
        if key in STATE["reddit_loading"]:
            return
        STATE["reddit_loading"].add(key)

    def _work():
        try:
            res = fetch_reddit(subs)
            with lock:
                STATE["reddit"][key] = res
                STATE["reddit_ts"][key] = time.time()
                STATE["reddit_error"][key] = ""
        except Exception as e:
            with lock:
                STATE["reddit_error"][key] = "reddit: %s" % e
                STATE["reddit_err_ts"][key] = time.time()
        finally:
            with lock:
                STATE["reddit_loading"].discard(key)

    threading.Thread(target=_work, daemon=True).start()


def reddit_prewarm_loop():
    """Keep the default subs warm from boot so the first page render after a
    helper restart serves cache instead of a warming placeholder."""
    key = "magicTCG,EDH"
    subs = tuple(s for s in key.split(",") if s)
    while True:
        reddit_refresh_async(key, subs)
        time.sleep(max(300, REDDIT_CACHE_S // 2))


# ---------------------------------------------------------------- server

def schedule_loop():
    while True:
        try:
            res = fetch_schedule()
            with lock:
                STATE["schedule"] = res
                STATE["schedule_ts"] = time.time()
                STATE["schedule_error"] = ""
        except Exception as e:
            with lock:
                STATE["schedule_error"] = "schedule: %s" % e
        time.sleep(SCHEDULE_CACHE_S)


class Handler(HelperHandler):
    def do_GET(self):
        if self.path == "/healthz":
            with lock:
                sched_ready = bool(STATE["schedule"]) or bool(STATE["schedule_error"])
                err = STATE["schedule_error"] or STATE["commander_error"] or STATE["sets_error"]
            self._send({"ok": True, "ready": sched_ready, "error": err})
            return
        if self.path == "/api/commander":
            with lock:
                cmd = STATE["commander"]
                ts = STATE["commander_ts"]
                err = STATE["commander_error"]
            today = date.today().isoformat()
            if cmd and cmd.get("date") == today:
                self._send(cmd)
                return
            if not cmd and err:
                self._send({"error": err})
                return
            try:
                res = fetch_commander()
                with lock:
                    STATE["commander"] = res
                    STATE["commander_ts"] = time.time()
                    STATE["commander_error"] = ""
                self._send(res)
            except Exception as e:
                with lock:
                    STATE["commander_error"] = "commander: %s" % e
                self._send({"error": "commander: %s" % e})
            return
        if self.path == "/api/schedule":
            with lock:
                sched = STATE["schedule"]
                err = STATE["schedule_error"]
            if not sched:
                self._send({"error": err or "schedule not built yet"})
                return
            self._send(sched)
            return
        if self.path == "/api/sets":
            with lock:
                sets = STATE["sets"]
                ts = STATE["sets_ts"]
                err = STATE["sets_error"]
            if sets and time.time() - ts < SETS_CACHE_S:
                self._send(sets)
                return
            if not sets and err:
                self._send({"error": err})
                return
            try:
                res = fetch_sets()
                with lock:
                    STATE["sets"] = res
                    STATE["sets_ts"] = time.time()
                    STATE["sets_error"] = ""
                self._send(res)
            except Exception as e:
                with lock:
                    STATE["sets_error"] = "sets: %s" % e
                self._send({"error": "sets: %s" % e})
            return
        if self.path.startswith("/api/reddit"):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            subs = tuple(s.strip() for s in q.get("subs", ["magicTCG,EDH"])[0].split(",") if s.strip())
            key = ",".join(subs)
            with lock:
                cached = STATE["reddit"].get(key)
                ts = STATE["reddit_ts"].get(key, 0)
                err = STATE["reddit_error"].get(key, "")
                err_ts = STATE["reddit_err_ts"].get(key, 0)
            fresh = cached and (time.time() - ts < REDDIT_CACHE_S)
            if fresh:
                self._send(cached)
                return
            if cached:
                # stale-while-revalidate: serve old posts, refresh out of band
                reddit_refresh_async(key, subs)
                self._send(cached)
                return
            # transient errors (429 etc.) fail fast for 1 min, then retry
            if err and time.time() - err_ts < 60:
                self._send({"error": err})
                return
            reddit_refresh_async(key, subs)
            self._send({"error": "reddit: warming up (first fetch in progress)"})
            return
        self._send({"error": "not found"}, 404)


def main():
    t = threading.Thread(target=schedule_loop, daemon=True)
    t.start()
    threading.Thread(target=reddit_prewarm_loop, daemon=True).start()
    srv = make_server(Handler, HTTP_PORT)
    print("mtg-helper listening on :%d (firecrawl %s)" % (HTTP_PORT, FIRECRAWL_URL), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
