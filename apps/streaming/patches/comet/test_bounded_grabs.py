"""Functional test for the bounded Prowlarr grab fan-out patch.

Proves, against the patched module shipped in the image:
  * in-flight grabs never exceed PROWLARR_GRAB_CONCURRENCY
  * only PROWLARR_MAX_GRABS_PER_QUERY downloadUrl-only results are grabbed,
    highest seeders first, and the rest are capped not failed
  * the results still come back with hashes

Run:
  docker run --rm -e PROWLARR_INDEXERS='["17"]' -e PROWLARR_GRAB_CONCURRENCY=4 \
    -e PROWLARR_MAX_GRABS_PER_QUERY=12 --entrypoint python3 \
    <image> /test_bounded_grabs.py
"""

import asyncio

import comet.scrapers.prowlarr as p
from comet.scrapers.models import ScrapeRequest

state = {"cur": 0, "max": 0, "grabbed": []}


async def fake_download(session, url):
    state["cur"] += 1
    state["max"] = max(state["max"], state["cur"])
    state["grabbed"].append(url)
    try:
        await asyncio.sleep(0.15)
    finally:
        state["cur"] -= 1
    i = int(url.rsplit("/", 1)[-1])
    h = f"{i:040d}"
    return None, h, f"magnet:?xt=urn:btih:{h}"


async def fake_search(self, query):
    return [
        {
            "title": f"fake {i}",
            "infoHash": None,
            "seeders": i,
            "size": 100,
            "indexer": "fake",
            "infoUrl": f"fake-info-{i}",
            "downloadUrl": f"http://fake/{i}",
        }
        for i in range(40)
    ]


async def fake_add(*args, **kwargs):
    return None


async def main():
    p.download_torrent = fake_download
    p.ProwlarrScraper._fetch_search_results = fake_search
    p.add_torrent_queue.add_torrent = fake_add

    scraper = p.ProwlarrScraper(None, None, "http://fake")
    req = ScrapeRequest(
        media_type="movie", media_id="tt0000001", media_only_id="tt0000001",
        title="matrix",
    )
    out = await scraper.scrape(req)

    failures = []
    if p.GRAB_CONCURRENCY != 4:
        failures.append(f"concurrency constant {p.GRAB_CONCURRENCY} != 4")
    if p.MAX_GRABS_PER_QUERY != 12:
        failures.append(f"cap constant {p.MAX_GRABS_PER_QUERY} != 12")
    if state["max"] > 4:
        failures.append(f"observed {state['max']} concurrent grabs > 4")
    if scraper._grabs_attempted != 12:
        failures.append(f"attempted {scraper._grabs_attempted} != 12")
    if scraper._grabs_capped != 28:
        failures.append(f"capped {scraper._grabs_capped} != 28")
    if len(out) != 12:
        failures.append(f"returned {len(out)} torrents != 12")
    top = sorted(int(u.rsplit('/', 1)[-1]) for u in state["grabbed"])
    if top != list(range(28, 40)):
        failures.append(f"grabbed seeders-rank {top} != 28..39")

    print(
        f"max_concurrent={state['max']} attempted={scraper._grabs_attempted} "
        f"ok={scraper._grabs_ok} capped={scraper._grabs_capped} out={len(out)}"
    )
    if failures:
        print("FAIL: " + "; ".join(failures))
        raise SystemExit(1)
    print("PASS")


asyncio.run(main())
