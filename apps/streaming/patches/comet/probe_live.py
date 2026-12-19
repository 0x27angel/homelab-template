"""Live probe: patched scraper against the real Prowlarr (indexer 24).

Read-only. The torrent queue write is stubbed so nothing persistent changes.
Prints timings and counters only; no URLs (they carry an API key).
"""
import asyncio
import time

import aiohttp

import comet.scrapers.prowlarr as p
from comet.scrapers.models import ScrapeRequest


async def fake_add(*args, **kwargs):
    return None


async def main():
    p.add_torrent_queue.add_torrent = fake_add
    async with aiohttp.ClientSession() as session:
        scraper = p.ProwlarrScraper(None, session, "http://prowlarr:9696")
        req = ScrapeRequest(
            media_type="movie", media_id="tt0133093",
            media_only_id="tt0133093", title="matrix",
        )
        t0 = time.perf_counter()
        out = await scraper.scrape(req)
        dt = time.perf_counter() - t0
        print(
            f"wall={dt:.1f}s attempted={scraper._grabs_attempted} "
            f"ok={scraper._grabs_ok} failed={scraper._grabs_failed} "
            f"capped={scraper._grabs_capped} out={len(out)} "
            f"concurrency={p.GRAB_CONCURRENCY} cap={p.MAX_GRABS_PER_QUERY}"
        )


asyncio.run(main())
