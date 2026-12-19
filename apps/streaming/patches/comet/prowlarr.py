import asyncio
import os

from comet.core.constants import INDEXER_TIMEOUT
from comet.core.logger import logger
from comet.core.models import settings
from comet.scrapers.base import (
    BaseScraper,
    deduplicate_torrents,
    gather_with_error_logging,
)
from comet.scrapers.models import ScrapeRequest, ScrapeResult
from comet.services.indexer_manager import indexer_manager
from comet.services.torrent_manager import (
    add_torrent_queue,
    download_torrent,
    extract_torrent_metadata,
    extract_trackers_from_magnet,
)

# --- local patch: bounded Prowlarr grab fan-out (Forgejo #224) --------------
# Prowlarr serialises the /<id>/download leg: measured 1.7 s single, 4.7 s at
# 4-way, 9.0 s at 8-way, 17 s at 16-way. Upstream fires one grab per
# downloadUrl-only result in a single unbounded gather, so a 50-result title
# query is ~85 s of grab work and the tail times out.
#
# PROWLARR_GRAB_CONCURRENCY   max in-flight grabs (default 4)
# PROWLARR_MAX_GRABS_PER_QUERY  keep only the top-N seeders of the
#                             downloadUrl-only results (0 = unlimited)
# PROWLARR_GRAB_SKIP_KNOWN_HASHES  skip the .torrent fetch when the result
#                             already carries infoHash (default off)
GRAB_CONCURRENCY = max(1, int(os.environ.get("PROWLARR_GRAB_CONCURRENCY") or 4))
MAX_GRABS_PER_QUERY = max(
    0, int(os.environ.get("PROWLARR_MAX_GRABS_PER_QUERY") or 0)
)
SKIP_KNOWN_HASH_GRABS = (
    os.environ.get("PROWLARR_GRAB_SKIP_KNOWN_HASHES") or ""
).strip().lower() in ("1", "true", "yes", "on")

_GRAB_SEMAPHORE = asyncio.Semaphore(GRAB_CONCURRENCY)


def _needs_grab(result: dict) -> bool:
    if "downloadUrl" not in result:
        return False
    if SKIP_KNOWN_HASH_GRABS and result.get("infoHash"):
        return False
    return True


def _seeders(result: dict) -> int:
    try:
        return int(result.get("seeders") or 0)
    except (TypeError, ValueError):
        return 0


class ProwlarrScraper(BaseScraper):
    def __init__(self, manager, session, url: str):
        super().__init__(manager, session, url)
        self._grabs_attempted = 0
        self._grabs_ok = 0
        self._grabs_failed = 0
        self._grabs_capped = 0

    async def process_torrent(self, result: dict, media_id: str, season: int):
        base_torrent = {
            "title": result["title"],
            "infoHash": None,
            "fileIndex": None,
            "seeders": int(result["seeders"])
            if result["seeders"] is not None
            else None,
            "size": result["size"],
            "tracker": result["indexer"],
            "sources": [],
        }

        torrents = []

        if _needs_grab(result):
            self._grabs_attempted += 1
            async with _GRAB_SEMAPHORE:
                content, magnet_hash, magnet_url = await download_torrent(
                    self.session, result["downloadUrl"]
                )
            if content or magnet_hash:
                self._grabs_ok += 1
            else:
                self._grabs_failed += 1

            if content:
                metadata = await asyncio.to_thread(extract_torrent_metadata, content)
                if metadata:
                    for file in metadata["files"]:
                        torrent = base_torrent.copy()
                        torrent["title"] = file["title"]
                        torrent["infoHash"] = metadata["info_hash"].lower()
                        torrent["fileIndex"] = file["index"]
                        torrent["size"] = file["size"]
                        torrent["sources"] = metadata["sources"]
                        torrents.append(torrent)
                    return torrents

            if magnet_hash:
                base_torrent["infoHash"] = magnet_hash.lower()
                base_torrent["sources"] = extract_trackers_from_magnet(magnet_url)

                await add_torrent_queue.add_torrent(
                    magnet_url,
                    base_torrent["seeders"],
                    base_torrent["tracker"],
                    media_id,
                    season,
                    base_torrent["infoHash"],
                )

                torrents.append(base_torrent)
                return torrents

        if result.get("infoHash"):
            base_torrent["infoHash"] = result["infoHash"].lower()
            if "guid" in result and result["guid"].startswith("magnet:"):
                base_torrent["sources"] = extract_trackers_from_magnet(result["guid"])

                await add_torrent_queue.add_torrent(
                    result["guid"],
                    base_torrent["seeders"],
                    base_torrent["tracker"],
                    media_id,
                    season,
                    base_torrent["infoHash"],
                )

            torrents.append(base_torrent)

        return torrents

    async def _fetch_search_results(self, query):
        url = f"{self.url}/api/v1/search"
        params = [
            ("query", query),
            *(("indexerIds", indexer_id) for indexer_id in settings.PROWLARR_INDEXERS),
            ("type", "search"),
        ]
        async with self.session.get(
            url,
            params=params,
            headers={"X-Api-Key": settings.PROWLARR_API_KEY},
            timeout=INDEXER_TIMEOUT,
        ) as response:
            if response.status != 200:
                raise RuntimeError(f"HTTP {response.status}")
            data = await response.json()
            if not isinstance(data, list):
                raise ValueError("response payload is not a list")
            return data

    async def scrape(self, request: ScrapeRequest):
        if not settings.PROWLARR_INDEXERS:
            try:
                await asyncio.wait_for(
                    indexer_manager.prowlarr_initialized.wait(),
                    timeout=settings.INDEXER_MANAGER_WAIT_TIMEOUT,
                )
            except TimeoutError:
                logger.warning(
                    "Timed out waiting for Prowlarr indexers; skipping scrape."
                )
                return []

        if not settings.PROWLARR_INDEXERS:
            logger.warning("No Prowlarr indexers available, skipping scrape.")
            return []

        torrents: list[ScrapeResult] = []
        seen: set[str] = set()

        self._grabs_attempted = 0
        self._grabs_ok = 0
        self._grabs_failed = 0
        self._grabs_capped = 0

        queries = request.title_queries(include_episode_variants=True)

        try:
            responses = await gather_with_error_logging(
                (
                    f"Prowlarr query {query!r} ({self.url})",
                    self._fetch_search_results(query),
                )
                for query in queries
            )
            all_results = []
            for response in responses:
                all_results.extend(response)

            candidates = []
            for result in all_results:
                if not isinstance(result, dict):
                    continue
                info_url = result.get("infoUrl")
                if not isinstance(info_url, str) or not info_url or info_url in seen:
                    continue

                seen.add(info_url)
                candidates.append(result)

            # Cap the number of .torrent grabs per query. Hash-less results
            # beyond the cap would yield nothing anyway, so dropping them only
            # removes wasted work, never a usable stream.
            if MAX_GRABS_PER_QUERY:
                grab_candidates = [r for r in candidates if _needs_grab(r)]
                if len(grab_candidates) > MAX_GRABS_PER_QUERY:
                    grab_candidates.sort(key=_seeders, reverse=True)
                    keep = {
                        id(r) for r in grab_candidates[:MAX_GRABS_PER_QUERY]
                    }
                    self._grabs_capped = len(grab_candidates) - MAX_GRABS_PER_QUERY
                    candidates = [
                        r for r in candidates
                        if not _needs_grab(r) or id(r) in keep
                    ]

            torrent_tasks = [
                (
                    f"Prowlarr result {result.get('infoUrl')!r}",
                    self.process_torrent(
                        result, request.media_only_id, request.season
                    ),
                )
                for result in candidates
            ]

            processed_torrents = await gather_with_error_logging(torrent_tasks)
            for sublist in processed_torrents:
                for t in sublist:
                    if isinstance(t, dict) and t.get("infoHash"):
                        torrents.append(t)

            if self._grabs_attempted or self._grabs_capped:
                logger.info(
                    f"Prowlarr grabs for {request.title!r}: "
                    f"attempted={self._grabs_attempted} ok={self._grabs_ok} "
                    f"failed={self._grabs_failed} capped={self._grabs_capped} "
                    f"concurrency={GRAB_CONCURRENCY}"
                )

        except Exception as e:
            logger.warning(
                f"Exception while getting torrents for {request.title} with Prowlarr: {e}"
            )

        return deduplicate_torrents(torrents)
