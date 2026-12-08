import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime

import httpx

from app.clients.radarr import RadarrClient
from app.clients.sonarr import SonarrClient
from app.models import (
    Download,
    DownloadStatus,
    RecentImport,
    RecentImportFilters,
    RecentImportResponse,
)
from app.services.artwork_service import ArtworkService
from app.services.request_service import (
    RequestedMediaLookup,
    RequestKey,
    RequestService,
)

# Number of history records requested per page from Radarr/Sonarr.
HISTORY_PAGE_SIZE = 250


async def _empty_page() -> dict:
    return {"records": []}


async def _value(value: dict | None) -> dict | None:
    return value


class _MediaLookupCache:
    """
    Fetches movie/series/episode details on demand, at most once per item,
    even when many history records refer to the same item concurrently.
    Failed lookups resolve to None.
    """

    def __init__(
        self,
        radarr: RadarrClient | None,
        sonarr: SonarrClient | None,
    ) -> None:
        self.radarr = radarr
        self.sonarr = sonarr
        self._tasks: dict[tuple[str, int], asyncio.Task[dict | None]] = {}

    async def movie(self, movie_id: int) -> dict | None:
        if self.radarr is None:
            return None

        return await self._get("movie", movie_id, self.radarr.get_movie)

    async def series(self, series_id: int) -> dict | None:
        if self.sonarr is None:
            return None

        return await self._get("series", series_id, self.sonarr.get_series)

    async def episode(self, episode_id: int) -> dict | None:
        if self.sonarr is None:
            return None

        return await self._get("episode", episode_id, self.sonarr.get_episode)

    async def _get(
        self,
        kind: str,
        item_id: int,
        fetch: Callable[[int], Awaitable[dict]],
    ) -> dict | None:
        key = (kind, item_id)

        if key not in self._tasks:
            self._tasks[key] = asyncio.ensure_future(self._safe(fetch(item_id)))

        return await self._tasks[key]

    @staticmethod
    async def _safe(request: Awaitable[dict]) -> dict | None:
        try:
            return await request
        except httpx.HTTPError:
            return None


class DownloadService:
    def __init__(
        self,
        radarr: RadarrClient | None,
        sonarr: SonarrClient | None,
        artwork: ArtworkService,
        requests: RequestService | None,
    ) -> None:
        self.radarr = radarr
        self.sonarr = sonarr
        self.artwork = artwork
        self.requests = requests

    async def get_downloads(
        self,
        seerr_user_id: int | None = None,
        is_admin: bool = False,
    ) -> list[Download]:
        # Non-admins only ever see media they requested through Seerr. Without
        # a Seerr link (or with Seerr unconfigured) there is nothing to show.
        if not is_admin and (seerr_user_id is None or self.requests is None):
            return []

        # Fetch both queues and the Seerr request data at the same time.
        radarr_queue, sonarr_queue, requested_media = await asyncio.gather(
            self.radarr.get_queue() if self.radarr is not None else _empty_page(),
            self.sonarr.get_queue() if self.sonarr is not None else _empty_page(),
            self._get_queue_requested_media(seerr_user_id, is_admin),
        )

        # Admins see everything. Non-admins only see what they requested, so
        # discard other queue items before doing any further work.
        requested_ids = (
            None
            if is_admin or requested_media is None
            else {(key[0], key[1]) for key in requested_media}
        )

        lookups = _MediaLookupCache(radarr=self.radarr, sonarr=self.sonarr)

        radarr_downloads, sonarr_downloads = await asyncio.gather(
            asyncio.gather(
                *(
                    self._build_radarr_download(item, lookups)
                    for item in radarr_queue.get("records", [])
                    if self._may_be_permitted(item, "movie", "movieId", requested_ids)
                )
            ),
            asyncio.gather(
                *(
                    self._build_sonarr_download(item, lookups)
                    for item in sonarr_queue.get("records", [])
                    if self._may_be_permitted(item, "tv", "seriesId", requested_ids)
                )
            ),
        )

        downloads = [*radarr_downloads, *sonarr_downloads]

        if requested_media is None:
            return downloads

        visible_downloads = []

        for download in downloads:
            key = self._request_key(download)

            requester = requested_media.get(key) if key else None

            if requester is not None:
                download.requested_by_id = requester.get("id")
                download.requested_by_username = requester.get("username")

            # Non-admins need an exact match (including the TV season).
            if is_admin or requester is not None:
                visible_downloads.append(download)

        return visible_downloads

    async def _get_queue_requested_media(
        self,
        seerr_user_id: int | None,
        is_admin: bool,
    ) -> RequestedMediaLookup | None:
        if self.requests is None:
            return None

        if not is_admin:
            if seerr_user_id is None:
                return None

            return await self.requests.get_requested_media_lookup(seerr_user_id)

        # For admins the requester is just a label, so a Seerr problem should
        # not stop the queue from being shown.
        try:
            return await self.requests.get_all_requested_media_lookup()
        except httpx.HTTPError:
            return None

    async def _build_radarr_download(
        self,
        item: dict,
        lookups: "_MediaLookupCache",
    ) -> Download:
        size = item.get("size", 0)
        size_remaining = item.get("sizeleft", 0)

        movie_id = item.get("movieId")

        title = item.get("title", "Unknown")
        artwork = None

        movie = item.get("movie") or (
            await lookups.movie(movie_id) if movie_id else None
        )

        if movie and movie_id:
            title = movie.get("title", title)

            artwork = self.artwork.get_artwork(
                source="radarr",
                item_id=movie_id,
                images=movie.get("images", []),
            )

        return Download(
            id=f"radarr-{item['id']}",
            media_type="movie",
            service_item_id=movie_id,
            title=title,
            release=item.get("releaseTitle"),
            artwork=artwork,
            status=self._get_status(item),
            progress=self._calculate_progress(
                size,
                size_remaining,
            ),
            size=size,
            size_remaining=size_remaining,
            time_left=item.get("timeleft"),
            estimated_completion_time=item.get("estimatedCompletionTime"),
            download_client=item.get("downloadClient"),
            protocol=item.get("protocol"),
            indexer=item.get("indexer"),
            error_message=item.get("errorMessage"),
        )

    async def _build_sonarr_download(
        self,
        item: dict,
        lookups: "_MediaLookupCache",
    ) -> Download:
        size = item.get("size", 0)
        size_remaining = item.get("sizeleft", 0)

        series_id = item.get("seriesId")
        episode_id = item.get("episodeId")

        title = item.get("title", "Unknown")
        artwork = None

        series_data, episode_data = await asyncio.gather(
            _value(item.get("series"))
            if item.get("series") or not series_id
            else lookups.series(series_id),
            _value(item.get("episode"))
            if item.get("episode") or not episode_id
            else lookups.episode(episode_id),
        )

        if series_data and series_id:
            title = series_data.get("title", title)

            artwork = self.artwork.get_artwork(
                source="sonarr",
                item_id=series_id,
                images=series_data.get("images", []),
            )

        season = item.get("seasonNumber")
        episode = None

        if episode_data:
            episode = episode_data.get("episodeNumber")

            if season is None:
                season = episode_data.get("seasonNumber")

        return Download(
            id=f"sonarr-{item['id']}",
            media_type="episode",
            service_item_id=series_id,
            title=title,
            release=item.get("title"),
            artwork=artwork,
            season=season,
            episode=episode,
            status=self._get_status(item),
            progress=self._calculate_progress(
                size,
                size_remaining,
            ),
            size=size,
            size_remaining=size_remaining,
            time_left=item.get("timeleft"),
            estimated_completion_time=item.get("estimatedCompletionTime"),
            download_client=item.get("downloadClient"),
            protocol=item.get("protocol"),
            indexer=item.get("indexer"),
            error_message=item.get("errorMessage"),
        )

    async def get_recent_imports(
        self,
        seerr_user_id: int | None = None,
        is_admin: bool = False,
        page: int = 1,
        page_size: int = 20,
        filters: RecentImportFilters | None = None,
    ) -> RecentImportResponse:
        page = max(page, 1)
        page_size = min(max(page_size, 1), 100)

        if filters is None:
            filters = RecentImportFilters()

        empty_response = RecentImportResponse(
            items=[],
            page=page,
            page_size=page_size,
            has_more=False,
        )

        required_count = page * page_size + 1

        history_page = 1

        filtered_imports: list[RecentImport] = []

        # Only query the services that can actually contain
        # the requested media type.
        radarr = self.radarr
        sonarr = self.sonarr

        radarr_has_more = radarr is not None and filters.media_type != "episode"
        sonarr_has_more = sonarr is not None and filters.media_type != "movie"

        can_stop_early = (
            filters.sort == "imported_at"
            and filters.sort_direction == "desc"
        )

        requested_media = None

        if not is_admin:
            # Non-admins only see media they requested. Without a Seerr link
            # nothing can match, so avoid crawling the full history.
            if seerr_user_id is None or self.requests is None:
                return empty_response

            requested_media = (
                await self.requests.get_requested_media_lookup(
                    seerr_user_id,
                )
            )

            if not requested_media:
                return empty_response

        # (media_type, service_item_id) pairs the user requested, used to
        # discard unrelated records before any lookups happen.
        requested_ids = (
            {(key[0], key[1]) for key in requested_media}
            if requested_media is not None
            else None
        )

        # Per-request cache for media lookups. Only used when Radarr/Sonarr
        # didn't embed the movie/series/episode in the history records
        # (older versions), and ensures each item is fetched at most once.
        lookups = _MediaLookupCache(radarr=radarr, sonarr=sonarr)

        while radarr_has_more or sonarr_has_more:
            fetch_radarr = radarr_has_more and radarr is not None
            fetch_sonarr = sonarr_has_more and sonarr is not None

            radarr_history, sonarr_history = await asyncio.gather(
                radarr.get_history(
                    page=history_page,
                    page_size=HISTORY_PAGE_SIZE,
                )
                if fetch_radarr and radarr is not None
                else _empty_page(),
                sonarr.get_history(
                    page=history_page,
                    page_size=HISTORY_PAGE_SIZE,
                )
                if fetch_sonarr and sonarr is not None
                else _empty_page(),
            )

            batch_imports: list[RecentImport] = []

            if fetch_radarr:
                radarr_has_more = self._history_has_more(
                    radarr_history,
                    history_page,
                    filters,
                )

                batch_imports.extend(
                    await self._process_history(
                        radarr_history,
                        filters,
                        requested_media,
                        lambda item: self._process_radarr_history_item(
                            item,
                            lookups,
                        ),
                        lambda item: self._may_be_permitted(
                            item,
                            "movie",
                            "movieId",
                            requested_ids,
                        ),
                    )
                )

            if fetch_sonarr:
                sonarr_has_more = self._history_has_more(
                    sonarr_history,
                    history_page,
                    filters,
                )

                batch_imports.extend(
                    await self._process_history(
                        sonarr_history,
                        filters,
                        requested_media,
                        lambda item: self._process_sonarr_history_item(
                            item,
                            lookups,
                        ),
                        lambda item: self._may_be_permitted(
                            item,
                            "tv",
                            "seriesId",
                            requested_ids,
                        ),
                    )
                )

            filtered_imports.extend(
                self._filter_recent_imports(
                    batch_imports,
                    filters,
                )
            )

            history_page += 1

            # For newest-first sorting we can stop as soon as
            # we have enough matching results.
            if (
                can_stop_early
                and len(filtered_imports) >= required_count
            ):
                break

        # ------------------------------------------------------
        # Sorting
        # ------------------------------------------------------

        sort_reverse = filters.sort_direction == "desc"

        sort_keys = {
            "imported_at": lambda item: item.imported_at,
            "title": lambda item: item.title.lower(),
            "size": lambda item: item.size or 0,
            "quality": lambda item: (
                item.quality or ""
            ).lower(),
        }

        filtered_imports.sort(
            key=sort_keys[filters.sort],
            reverse=sort_reverse,
        )

        # ------------------------------------------------------
        # Pagination
        # ------------------------------------------------------

        start = (page - 1) * page_size
        end = start + page_size

        items = filtered_imports[start:end]

        return RecentImportResponse(
            items=items,
            page=page,
            page_size=page_size,
            has_more=end < len(filtered_imports),
        )

    def _history_has_more(
        self,
        history: dict,
        history_page: int,
        filters: RecentImportFilters,
    ) -> bool:
        records = history.get("records", [])

        if not records:
            return False

        total_records = history.get("totalRecords")

        if total_records is not None:
            has_more = history_page * HISTORY_PAGE_SIZE < int(total_records)
        else:
            has_more = len(records) >= HISTORY_PAGE_SIZE

        # History is requested newest-first, so once a page reaches
        # records older than the "from" date nothing further back can
        # match and there is no need to keep crawling.
        if has_more and filters.from_date is not None:
            oldest = records[-1].get("date")

            try:
                if oldest and self._parse_import_date(oldest) < filters.from_date:
                    return False
            except ValueError:
                pass

        return has_more

    async def _process_history(
        self,
        history: dict,
        filters: RecentImportFilters,
        requested_media: RequestedMediaLookup | None,
        build_item: Callable[[dict], Awaitable[RecentImport | None]],
        may_be_permitted: Callable[[dict], bool],
    ) -> list[RecentImport]:
        # Cheap checks on the raw record first, so records that can't
        # match never trigger any further work.
        candidates = [
            record
            for record in history.get("records", [])
            if self._matches_raw_history_filters(record, filters)
            and may_be_permitted(record)
        ]

        results = await asyncio.gather(
            *(build_item(record) for record in candidates)
        )

        imports = [item for item in results if item is not None]

        if requested_media is None:
            return imports

        return [
            item
            for item in imports
            if self._request_key(item) in requested_media
        ]

    @staticmethod
    def _may_be_permitted(
        record: dict,
        media_type: str,
        id_field: str,
        requested_ids: set[tuple[str, int]] | None,
    ) -> bool:
        """
        For non-admins, discard records for media the user never requested
        before doing any lookups. (The exact season check for TV happens
        later, once the episode is known.)
        """
        if requested_ids is None:
            return True

        return (media_type, record.get(id_field)) in requested_ids

    @staticmethod
    def _request_key(
        item: Download | RecentImport,
    ) -> RequestKey | None:
        """
        Key used to match a download/import against Seerr requests, or None
        when the item has no Radarr/Sonarr id (and so can never match).
        """
        if item.service_item_id is None:
            return None

        if item.media_type == "movie":
            return ("movie", item.service_item_id, None)

        return ("tv", item.service_item_id, item.season)

    async def _process_radarr_history_item(
        self,
        item: dict,
        lookups: "_MediaLookupCache",
    ) -> RecentImport | None:
        movie_id = item.get("movieId")

        if movie_id is None:
            return None

        imported_at = item.get("date")

        if not imported_at:
            return None

        title = item.get("sourceTitle", "Unknown")
        artwork = None

        movie = item.get("movie") or await lookups.movie(movie_id)

        if movie:
            title = movie.get("title", title)

            artwork = self.artwork.get_artwork(
                source="radarr",
                item_id=movie_id,
                images=movie.get("images", []),
            )

        return RecentImport(
            id=f"radarr-{item.get('id')}",
            media_type="movie",
            service_item_id=movie_id,
            title=title,
            release=item.get("sourceTitle"),
            artwork=artwork,
            quality=self._history_quality(item),
            size=self._history_size(item),
            imported_at=imported_at,
            source="radarr",
        )

    async def _process_sonarr_history_item(
        self,
        item: dict,
        lookups: "_MediaLookupCache",
    ) -> RecentImport | None:
        series_id = item.get("seriesId")
        episode_id = item.get("episodeId")

        if series_id is None:
            return None

        imported_at = item.get("date")

        if not imported_at:
            return None

        title = item.get("sourceTitle", "Unknown")
        artwork = None

        series = item.get("series") or await lookups.series(series_id)

        if series:
            title = series.get("title", title)

            artwork = self.artwork.get_artwork(
                source="sonarr",
                item_id=series_id,
                images=series.get("images", []),
            )

        season = None
        episode = None

        episode_data = item.get("episode")

        if not episode_data and episode_id is not None:
            episode_data = await lookups.episode(episode_id)

        if episode_data:
            season = episode_data.get("seasonNumber")
            episode = episode_data.get("episodeNumber")

        return RecentImport(
            id=f"sonarr-{item.get('id')}",
            media_type="episode",
            service_item_id=series_id,
            title=title,
            release=item.get("sourceTitle"),
            artwork=artwork,
            season=season,
            episode=episode,
            quality=self._history_quality(item),
            size=self._history_size(item),
            imported_at=imported_at,
            source="sonarr",
        )

    @staticmethod
    def _history_quality(item: dict) -> str | None:
        quality_data = item.get("quality", {})

        if not isinstance(quality_data, dict):
            return None

        name = quality_data.get("quality", {}).get("name")

        return name if isinstance(name, str) else None

    @staticmethod
    def _history_size(item: dict) -> int | None:
        size = item.get("data", {}).get("size")

        try:
            return int(size) if size is not None else None
        except (TypeError, ValueError):
            return None

    def _filter_recent_imports(
        self,
        imports: list[RecentImport],
        filters: RecentImportFilters,
    ) -> list[RecentImport]:
        filtered = imports

        if filters.search:
            search = filters.search.strip().lower()

            filtered = [
                item
                for item in filtered
                if search in item.title.lower()
                or (
                    item.release is not None
                    and search in item.release.lower()
                )
            ]

        if filters.media_type:
            filtered = [
                item
                for item in filtered
                if item.media_type == filters.media_type
            ]

        if filters.source:
            filtered = [
                item
                for item in filtered
                if item.source == filters.source
            ]

        if filters.quality:
            quality = filters.quality.strip().lower()

            filtered = [
                item
                for item in filtered
                if item.quality is not None
                and item.quality.lower() == quality
            ]

        if filters.season is not None:
            filtered = [
                item
                for item in filtered
                if item.season == filters.season
            ]

        if filters.from_date is not None:
            filtered = [
                item
                for item in filtered
                if self._parse_import_date(
                    item.imported_at
                ) >= filters.from_date
            ]

        if filters.to_date is not None:
            filtered = [
                item
                for item in filtered
                if self._parse_import_date(
                    item.imported_at
                ) <= filters.to_date
            ]

        return filtered

    def _parse_import_date(self, value: str) -> datetime:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

    def _matches_raw_history_filters(
        self,
        item: dict,
        filters: RecentImportFilters,
    ) -> bool:
        if item.get("eventType") != "downloadFolderImported":
            return False

        # Quality
        if filters.quality:
            quality_data = item.get("quality", {})
            quality = None

            if isinstance(quality_data, dict):
                quality = (
                    quality_data
                    .get("quality", {})
                    .get("name")
                )

            if (
                quality is None
                or filters.quality.lower() not in quality.lower()
            ):
                return False

        # Import date
        imported_at = item.get("date")

        if not imported_at:
            return False

        try:
            imported_at_dt = self._parse_import_date(imported_at)
        except ValueError:
            return False

        if (
            filters.from_date is not None
            and imported_at_dt < filters.from_date
        ):
            return False

        if (
            filters.to_date is not None
            and imported_at_dt > filters.to_date
        ):
            return False

        return True
    
    @staticmethod
    def _calculate_progress(
        size: int,
        size_remaining: int,
    ) -> float:
        if size <= 0:
            return 0.0

        downloaded = size - size_remaining

        return round(
            max(
                0.0,
                min(
                    100.0,
                    downloaded / size * 100,
                ),
            ),
            2,
        )

    @staticmethod
    def _get_status(item: dict) -> DownloadStatus:
        tracked_state = item.get("trackedDownloadState")
        status = item.get("status")

        if tracked_state == "importPending":
            return DownloadStatus.IMPORT_PENDING

        if tracked_state == "importBlocked":
            return DownloadStatus.FAILED

        if status == "completed":
            return DownloadStatus.COMPLETED

        if status in {"downloading", "queued"}:
            return DownloadStatus.DOWNLOADING

        return DownloadStatus.UNKNOWN
