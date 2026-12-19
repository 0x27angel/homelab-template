#!/usr/bin/env python3
"""reddit-helper: newsletter digest of top Reddit conversations.

Scrapes old.reddit.com top listings via the self-hosted Firecrawl instance
(rawHtml — structured data-* attributes), plus the top story pages for real
summaries. No Reddit OAuth required. Pure stdlib.

Config (env):
  FIRECRAWL_URL      default http://firecrawl:3002
  SUBREDDITS         comma list (default: the curated 7)
  PER_SUB            posts per subreddit  (default 6)
  SUMMARY_MAX        summary chars       (default 420)
  FEATURED_SUMMARIES how many featured stories get a scraped summary (default 2)
  FETCH_CACHE_S      digest cache        (default 900 = 15m)
  HTTP_PORT          default 8789
"""
import html
import json
import os
import re
import threading
import time

from helper_common import HelperHandler, http_json, make_server

FIRECRAWL_URL = os.environ.get("FIRECRAWL_URL", "http://firecrawl-api:3002")
SUBREDDITS = [s.strip() for s in os.environ.get(
    "SUBREDDITS",
    "selfhosted,Nuvio,koreader,at4k,hermes-agent,nixos,homeassistant",
).split(",") if s.strip()]
PER_SUB = int(os.environ.get("PER_SUB", "6"))
SUMMARY_MAX = int(os.environ.get("SUMMARY_MAX", "420"))
FEATURED_SUMMARIES = int(os.environ.get("FEATURED_SUMMARIES", "2"))
FETCH_CACHE_S = int(os.environ.get("FETCH_CACHE_S", "900"))
HTTP_PORT = int(os.environ.get("HTTP_PORT", "8789"))

STATE = {"digests": {}, "ts": {}, "errors": {}}  # keyed by comma-joined sub list
REQUESTED = set()  # sub-lists requested via ?subs=, kept warm by the loop
lock = threading.Lock()


def scrape(url, fmt="rawHtml", timeout=45000):
    data = http_json(FIRECRAWL_URL + "/v1/scrape",
                     data=json.dumps({"url": url, "formats": [fmt], "timeout": timeout}).encode(),
                     headers={"Content-Type": "application/json"},
                     timeout=timeout + 15)
    if data.get("error"):
        raise RuntimeError("firecrawl: %s" % data["error"])
    d = data.get("data") or {}
    return d.get(fmt, "") or ""


def parse_listing(html_text):
    posts = []
    idxs = [m.start() for m in re.finditer(r'<div class="[^"]*\bthing\b[^"]*"', html_text)]
    for i, start in enumerate(idxs):
        end = idxs[i + 1] if i + 1 < len(idxs) else len(html_text)
        chunk = html_text[start:end]
        score = re.search(r'data-score="(\d+)"', chunk)
        comments = re.search(r'data-comments-count="(\d+)"', chunk)
        perm = re.search(r'data-permalink="([^"]+)"', chunk)
        author = re.search(r'data-author="([^"]+)"', chunk)
        ts = re.search(r'data-timestamp="(\d+)"', chunk)
        title = re.search(r'class="[^"]*title[^"]*"[^>]*>(.*?)</a>', chunk, flags=re.S)
        flair = re.search(r'data-flair-text="([^"]*)"', chunk)
        if not score or not title:
            continue
        title_text = re.sub(r"<[^>]+>", "", title.group(1))
        title_text = html.unescape(title_text).strip()
        permalink = perm.group(1) if perm else ""
        created = int(ts.group(1)) / 1000 if ts else time.time()
        posts.append({
            "subreddit": "",
            "title": title_text,
            "summary": "",
            "score": score.group(1),
            "comments": comments.group(1) if comments else "0",
            "awards": "0",
            "ratio": "",
            "url": "https://reddit.com" + permalink if permalink else "",
            "author": author.group(1) if author else "",
            "age": _age(created),
            "flair": html.unescape(flair.group(1)) if flair else "",
            "id": re.sub(r"\W", "", permalink.split("/comments/")[-1]) if "/comments/" in permalink else "",
        })
    return posts


def extract_summary(html_text):
    """Pull the post body from old.reddit post-page HTML.

    Scope: the post's thing div (id="thing_t3_") up to the comment area.
    The post selftext is the last '.md' div in that region (comments and the
    sidebar are excluded). Link/video posts have no '.md' there.
    """
    ca = html_text.find('<div class="commentarea')
    post = html_text.find('id="thing_t3_')
    if post == -1:
        return ""
    end = ca if ca != -1 else len(html_text)
    region = html_text[post:end]
    mds = [m.start() for m in re.finditer(r'<div class="md"', region)]
    if not mds:
        return ""
    tail = region[mds[-1]:]
    cut = tail.find("</div></div>")
    if cut != -1:
        tail = tail[:cut]
    body = re.sub(r"<[^>]+>", " ", tail)
    body = html.unescape(body)
    body = re.sub(r"\s+", " ", body).strip()
    return body


def _strip_md(text):
    text = html.unescape(text)
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', text)
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'^#{1,6}\s?', '', text, flags=re.M)
    text = re.sub(r'\*\*|__|\*|`|~~', '', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def _age(ts):
    d = max(0, time.time() - ts)
    if d < 3600:
        return "%dm" % max(1, int(d // 60))
    if d < 86400:
        return "%dh" % int(d // 3600)
    return "%dd" % int(d // 86400)


def fetch_sub(sub):
    url = "https://old.reddit.com/r/%s/top/?t=day&limit=%d" % (sub, PER_SUB)
    html_text = scrape(url, "rawHtml")
    posts = parse_listing(html_text)
    for p in posts:
        p["subreddit"] = sub
    return posts


def build_news(subs=None):
    subs = list(subs or SUBREDDITS)
    key = ",".join(subs)
    if STATE["digests"].get(key) and time.time() - STATE["ts"].get(key, 0) < FETCH_CACHE_S:
        return STATE["digests"][key]
    groups, seen = [], set()
    loop_err = ""
    for sub in subs:
        try:
            stories = fetch_sub(sub)
            fresh = [s for s in stories if s["id"] and s["id"] not in seen]
            for s in fresh:
                seen.add(s["id"])
            groups.append({"subreddit": sub, "stories": fresh, "count": str(len(fresh))})
        except Exception as e:
            groups.append({"subreddit": sub, "stories": [], "count": "0", "error": str(e)})
            loop_err = "%s: %s" % (sub, e)
    all_stories = [s for g in groups for s in g["stories"]]
    all_stories.sort(key=lambda s: int(s["score"]), reverse=True)
    featured = all_stories[:FEATURED_SUMMARIES]
    # scrape summaries for featured stories (best-effort, one scrape each)
    for f in featured:
        if not f.get("url"):
            continue
        try:
            page_url = f["url"].replace("https://reddit.com", "https://old.reddit.com")
            page_html = scrape(page_url, "rawHtml", 45000)
            summary = extract_summary(page_html)[:SUMMARY_MAX]
            if summary:
                f["summary"] = summary + ("…" if len(summary) >= SUMMARY_MAX else "")
        except Exception:
            pass
    digest = {
        "updated": time.strftime("%H:%M"),
        "featured": featured,
        "groups": groups,
        "total": str(len(all_stories)),
    }
    STATE["digests"][key] = digest
    STATE["ts"][key] = time.time()
    STATE["errors"][key] = loop_err
    return digest


def news_loop():
    while True:
        try:
            # warm the default digest plus every sub-list ever requested
            for subs in list(REQUESTED) or [tuple(SUBREDDITS)]:
                try:
                    build_news(subs)
                except Exception as e:
                    with lock:
                        STATE["errors"][",".join(subs)] = "loop: %s" % e
        except Exception as e:
            with lock:
                STATE["errors"]["default"] = "loop: %s" % e
        time.sleep(FETCH_CACHE_S)


class Handler(HelperHandler):
    def do_GET(self):
        if self.path == "/healthz":
            with lock:
                err = "; ".join(v for v in STATE["errors"].values() if v)
            self._send({"ok": True, "ready": bool(STATE["digests"]) or bool(err), "error": err})
            return
        if self.path.startswith("/api/news"):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            subs = SUBREDDITS
            if q.get("subs"):
                subs = tuple(s.strip() for s in q["subs"][0].split(",") if s.strip()) or SUBREDDITS
            key = ",".join(subs)
            with lock:
                REQUESTED.add(tuple(subs))
            try:
                digest = build_news(list(subs))
                with lock:
                    err = STATE["errors"].get(key, "")
                out = dict(digest)
                if err:
                    out["error"] = err
                self._send(out)
                return
            except Exception as e:
                self._send({"error": str(e)})
                return
        self._send({"error": "not found"}, 404)


def main():
    t = threading.Thread(target=news_loop, daemon=True)
    t.start()
    srv = make_server(Handler, HTTP_PORT)
    print("reddit-helper listening on :%d (firecrawl %s)" % (HTTP_PORT, FIRECRAWL_URL), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
