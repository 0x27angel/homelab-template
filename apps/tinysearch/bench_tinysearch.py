#!/usr/bin/env python3
"""A/B web-retrieval benchmark: TinySearch MCP vs Hermes default (SearXNG + Firecrawl).

Both pipelines answer the same question from live pages. What is measured is the
payload the calling model must read: characters of tool output, and wall-clock.

  baseline : SearXNG JSON search (top 5) + Firecrawl scrape of the top 2 hits
             = what web_search + web_extract hand back to Assistant today.
  tinysearch: MCP search(items) + scrape_urls(items) with a focused query.

Usage: python3 bench_tinysearch.py [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.request
import uuid

SEARXNG = os.environ.get("SEARXNG_URL", "http://searxng:8080/search")
FIRECRAWL = os.environ.get("FIRECRAWL_URL", "http://firecrawl:3002/v1/scrape")
# Hermes web_extract truncates every page at this budget (head+tail). Uncapped
# Firecrawl output would make the baseline look ~20x worse than what Assistant
# actually pays for a page, so the comparison must use the same cap.
PAGE_CAP = 15_000
TS_MCP = os.environ.get("TINYSEARCH_MCP_URL", "http://127.0.0.1:18000/mcp")

QUERIES = [
    "What changed in the Docker 28.0 release?",
    "What is CrowdSec AppSec and what are its remediation components?",
    "How does restic handle restoring from Backblaze B2?",
]


def post_json(url: str, payload: dict, headers: dict, timeout: int = 120) -> tuple[str, dict]:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers=headers, method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode(), dict(r.headers)


def get_json(url: str, timeout: int = 60) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode())


# ---------------------------------------------------------------- tinysearch MCP


class MCP:
    def __init__(self, url: str):
        self.url = url
        self.sid = None

    def _h(self) -> dict:
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.sid:
            h["mcp-session-id"] = self.sid
        return h

    def open(self):
        body, hdrs = post_json(
            self.url,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "bench", "version": "0"},
                },
            },
            {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        )
        self.sid = hdrs.get("mcp-session-id") or hdrs.get("Mcp-Session-Id")
        # notifications/initialized completes the handshake
        post_json(
            self.url,
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            self._h(),
        )
        return body

    def call(self, name: str, args: dict) -> tuple[str, float]:
        t0 = time.time()
        body, _ = post_json(
            self.url,
            {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "tools/call",
             "params": {"name": name, "arguments": args}},
            self._h(),
        )
        dt = time.time() - t0
        text = _sse_data(body)
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            return text, dt
        if "error" in obj:
            return json.dumps(obj["error"]), dt
        result = obj.get("result", {})
        parts = [c.get("text", "") for c in result.get("content", []) if isinstance(c, dict)]
        return "\n".join(parts) or json.dumps(result), dt


def _sse_data(body: str) -> str:
    """Pull the JSON payload out of a single-event SSE response."""
    out = []
    for line in body.splitlines():
        if line.startswith("data:"):
            out.append(line[5:].strip())
    return "\n".join(out) if out else body


# ---------------------------------------------------------------- default tools


def baseline(query: str) -> dict:
    t0 = time.time()
    data = get_json(f"{SEARXNG}?q={urllib.parse.quote(query)}&format=json")
    results = data.get("results", [])[:5]
    search_chars = len(json.dumps(results, ensure_ascii=False))
    t_search = time.time() - t0

    scrape_chars = 0
    scraped = 0
    for hit in results[:2]:
        try:
            payload = {"url": hit["url"], "formats": ["markdown"]}
            body, _ = post_json(FIRECRAWL, payload, {"Content-Type": "application/json"})
            doc = json.loads(body)
            md = (doc.get("data") or {}).get("markdown") or ""
            raw_len = len(md)
            if raw_len > PAGE_CAP:
                # Hermes keeps head + tail and drops the middle; same budget here.
                head = PAGE_CAP * 2 // 3
                tail = PAGE_CAP - head
                md = md[:head] + "\n[...truncated...]\n" + md[-tail:]
            scrape_chars += len(md)
            scraped += 1
            print(f"    baseline page {hit.get('url')[:70]} raw={raw_len:,} sent={len(md):,}")
        except Exception as exc:  # a failed page still costs the attempt
            scrape_chars += 0
            print(f"    baseline scrape failed {hit.get('url')}: {exc}")
    return {
        "search_chars": search_chars,
        "scrape_chars": scrape_chars,
        "total_chars": search_chars + scrape_chars,
        "pages": scraped,
        "results": len(results),
        "search_s": round(t_search, 2),
        "total_s": round(time.time() - t0, 2),
    }


def tinysearch(mcp: MCP, query: str) -> dict:
    t0 = time.time()
    search_text, t_search = mcp.call("search", {"items": [{"query": query}]})
    urls = _urls_from_search(search_text)
    scrape_text, t_scrape = mcp.call(
        "scrape_urls", {"items": [{"url": u, "query": query} for u in urls[:2]]}
    )
    return {
        "search_chars": len(search_text),
        "scrape_chars": len(scrape_text),
        "total_chars": len(search_text) + len(scrape_text),
        "pages": len(urls[:2]),
        "urls": urls[:5],
        "search_s": round(t_search, 2),
        "scrape_s": round(t_scrape, 2),
        "total_s": round(time.time() - t0, 2),
        "sample": search_text[:400],
    }


def _urls_from_search(text: str) -> list[str]:
    import re

    seen, out = set(), []
    for m in re.finditer(r"<url>\s*(https?://[^<\s]+)\s*</url>", text):
        u = m.group(1)
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--queries", nargs="*")
    args = ap.parse_args()

    queries = args.queries or QUERIES
    mcp = MCP(TS_MCP)
    mcp.open()

    rows = []
    for q in queries:
        print(f"\n=== {q}")
        b = baseline(q)
        t = tinysearch(mcp, q)
        rows.append({"query": q, "baseline": b, "tinysearch": t})
        print(f"  baseline  : {b['total_chars']:>7,} chars  {b['total_s']:>5}s  "
              f"(search {b['search_chars']:,} + {b['pages']} pages {b['scrape_chars']:,})")
        print(f"  tinysearch: {t['total_chars']:>7,} chars  {t['total_s']:>5}s  "
              f"(search {t['search_chars']:,} + {t['pages']} pages {t['scrape_chars']:,})")

    bs = sum(r["baseline"]["total_chars"] for r in rows)
    ts = sum(r["tinysearch"]["total_chars"] for r in rows)
    bsec = sum(r["baseline"]["total_s"] for r in rows)
    tsec = sum(r["tinysearch"]["total_s"] for r in rows)
    summary = {
        "queries": len(rows),
        "baseline_chars": bs,
        "tinysearch_chars": ts,
        "chars_saved": bs - ts,
        "pct_saved": round(100 * (bs - ts) / bs, 1) if bs else None,
        "approx_tokens_baseline": round(bs / 4),
        "approx_tokens_tinysearch": round(ts / 4),
        "baseline_s": round(bsec, 1),
        "tinysearch_s": round(tsec, 1),
    }
    print("\n=== summary")
    print(json.dumps(summary, indent=2))
    if args.json:
        with open(args.json, "w") as fh:
            json.dump({"summary": summary, "rows": rows}, fh, indent=2)
        print(f"written: {args.json}")


if __name__ == "__main__":
    import urllib.parse  # noqa: F401  (used via urllib.parse.quote)

    main()
