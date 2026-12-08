import asyncio
from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest

from app.clients import http as http_module
from app.clients import seerr as seerr_module
from app.clients.radarr import RadarrClient
from app.clients.seerr import SeerrClient
from app.clients.sonarr import SonarrClient
from app.services.artwork_service import ArtworkService
from app.services.download_service import DownloadService
from app.services.request_service import RequestService
from app.services.seerr_service import SeerrService

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    seerr_module.clear_request_cache()
    yield
    seerr_module.clear_request_cache()
    http_module._shared_client = None


def run_with_transport(handler: Handler, coro_factory: Callable[[], Any]) -> Any:
    """Run a coroutine with the shared HTTP client backed by a mock transport."""

    async def run() -> Any:
        http_module._shared_client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        )

        try:
            return await coro_factory()
        finally:
            await http_module.close_shared_client()

    return asyncio.run(run())


# --------------------------------------------------------------------------
# Shared HTTP client
# --------------------------------------------------------------------------


def test_http_client_falls_back_to_temporary_client() -> None:
    async def run() -> bool:
        async with http_module.http_client() as client:
            return isinstance(client, httpx.AsyncClient) and not client.is_closed

    assert http_module._shared_client is None
    assert asyncio.run(run())


def test_http_client_reuses_shared_client() -> None:
    async def run() -> bool:
        http_module.open_shared_client()
        shared = http_module._shared_client

        async with http_module.http_client() as first:
            pass

        async with http_module.http_client() as second:
            pass

        await http_module.close_shared_client()

        return (
            first is shared
            and second is shared
            and shared is not None
            and shared.is_closed
        )

    assert asyncio.run(run())


# --------------------------------------------------------------------------
# Seerr request cache
# --------------------------------------------------------------------------


def seerr_handler(calls: Counter[str], total: int = 3, fail: bool = False) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        calls[request.url.path] += 1

        if fail:
            return httpx.Response(500)

        take = int(request.url.params["take"])
        skip = int(request.url.params["skip"])
        results = [{"id": i} for i in range(skip, min(skip + take, total))]

        return httpx.Response(
            200,
            json={"pageInfo": {"results": total}, "results": results},
        )

    return handler


def test_seerr_requests_cached_and_shared() -> None:
    calls: Counter[str] = Counter()
    client = SeerrClient("http://seerr", "key")

    async def run() -> list[list[dict]]:
        # Two concurrent calls plus one later call should share one fetch.
        first, second = await asyncio.gather(
            client.get_requests(),
            client.get_requests(),
        )
        third = await client.get_requests()

        return [first, second, third]

    results = run_with_transport(seerr_handler(calls), run)

    assert calls["/api/v1/request"] == 1
    assert all(len(r) == 3 for r in results)

    # Each caller gets its own list.
    results[0].append({"id": 99})
    assert len(results[1]) == 3


def test_seerr_cache_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: Counter[str] = Counter()
    client = SeerrClient("http://seerr", "key")
    now = [1000.0]

    monkeypatch.setattr(seerr_module.time, "monotonic", lambda: now[0])

    async def run() -> None:
        await client.get_requests()

        now[0] += seerr_module.REQUEST_CACHE_TTL_SECONDS - 1
        await client.get_requests()

        now[0] += 2
        await client.get_requests()

    run_with_transport(seerr_handler(calls), run)

    assert calls["/api/v1/request"] == 2


def test_seerr_cache_is_per_path() -> None:
    calls: Counter[str] = Counter()
    client = SeerrClient("http://seerr", "key")

    async def run() -> None:
        await client.get_requests_by_user(1)
        await client.get_requests_by_user(2)
        await client.get_requests_by_user(1)

    run_with_transport(seerr_handler(calls), run)

    assert calls["/api/v1/user/1/requests"] == 1
    assert calls["/api/v1/user/2/requests"] == 1


def test_seerr_failures_are_not_cached() -> None:
    calls: Counter[str] = Counter()
    client = SeerrClient("http://seerr", "key")

    async def run() -> None:
        for _ in range(2):
            with pytest.raises(httpx.HTTPStatusError):
                await client.get_requests()

    run_with_transport(seerr_handler(calls, fail=True), run)

    assert calls["/api/v1/request"] == 2


# --------------------------------------------------------------------------
# Dashboard queue
# --------------------------------------------------------------------------


def arr_handler(
    calls: Counter[str],
    embed: bool,
    seerr_fails: bool = False,
) -> Handler:
    """Fake Radarr (/radarr), Sonarr (/sonarr) and Seerr (/seerr)."""

    def movie(i: int) -> dict:
        return {"id": i, "title": f"Movie {i}", "images": [{"coverType": "poster"}]}

    def series(i: int) -> dict:
        return {"id": i, "title": f"Show {i}", "images": [{"coverType": "poster"}]}

    def episode(i: int) -> dict:
        return {"id": i, "seasonNumber": 2, "episodeNumber": i - 100}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls[path] += 1
        params = request.url.params

        if path == "/radarr/api/v3/queue":
            records = []
            for i in (1, 2):
                record: dict = {"id": i, "movieId": i, "size": 10, "sizeleft": 5}
                if embed and params.get("includeMovie") == "true":
                    record["movie"] = movie(i)
                records.append(record)
            return httpx.Response(200, json={"records": records})

        if path == "/sonarr/api/v3/queue":
            records = []
            for i in (101, 102, 103):
                record = {
                    "id": i,
                    "seriesId": 7,
                    "episodeId": i,
                    "seasonNumber": 2,
                    "size": 10,
                    "sizeleft": 0,
                }
                if embed and params.get("includeSeries") == "true":
                    record["series"] = series(7)
                if embed and params.get("includeEpisode") == "true":
                    record["episode"] = episode(i)
                records.append(record)
            return httpx.Response(200, json={"records": records})

        if path.startswith("/radarr/api/v3/movie/"):
            return httpx.Response(200, json=movie(int(path.rsplit("/", 1)[1])))

        if path.startswith("/sonarr/api/v3/series/"):
            return httpx.Response(200, json=series(int(path.rsplit("/", 1)[1])))

        if path.startswith("/sonarr/api/v3/episode/"):
            return httpx.Response(200, json=episode(int(path.rsplit("/", 1)[1])))

        if path.startswith("/seerr/"):
            if seerr_fails:
                return httpx.Response(503)

            # User 5 requested movie 1 and season 2 of show 7.
            requests = [
                {
                    "requestedBy": {"id": 5, "displayName": "alice"},
                    "seasons": [],
                    "media": {"mediaType": "movie", "externalServiceId": 1},
                },
                {
                    "requestedBy": {"id": 5, "displayName": "alice"},
                    "seasons": [{"seasonNumber": 2}],
                    "media": {"mediaType": "tv", "externalServiceId": 7},
                },
            ]
            return httpx.Response(
                200,
                json={"pageInfo": {"results": len(requests)}, "results": requests},
            )

        return httpx.Response(404)

    return handler


def make_service(with_seerr: bool = True) -> DownloadService:
    requests = (
        RequestService(seerr=SeerrService(seerr=SeerrClient("http://x/seerr", "k")))
        if with_seerr
        else None
    )

    return DownloadService(
        radarr=RadarrClient("http://x/radarr", "k"),
        sonarr=SonarrClient("http://x/sonarr", "k"),
        artwork=ArtworkService(cache_dir=None),  # type: ignore[arg-type]
        requests=requests,
    )


def summarise(downloads: list) -> list[tuple]:
    return sorted(
        (
            d.id,
            d.title,
            d.season,
            d.episode,
            d.requested_by_username,
            d.artwork.poster_url if d.artwork else None,
        )
        for d in downloads
    )


EXPECTED_ADMIN = [
    ("radarr-1", "Movie 1", None, None, "alice", "/api/artwork/radarr/poster/1"),
    ("radarr-2", "Movie 2", None, None, None, "/api/artwork/radarr/poster/2"),
    ("sonarr-101", "Show 7", 2, 1, "alice", "/api/artwork/sonarr/poster/7"),
    ("sonarr-102", "Show 7", 2, 2, "alice", "/api/artwork/sonarr/poster/7"),
    ("sonarr-103", "Show 7", 2, 3, "alice", "/api/artwork/sonarr/poster/7"),
]


def test_queue_uses_embedded_media_without_lookups() -> None:
    calls: Counter[str] = Counter()
    service = make_service()

    downloads = run_with_transport(
        arr_handler(calls, embed=True),
        lambda: service.get_downloads(is_admin=True),
    )

    assert summarise(downloads) == EXPECTED_ADMIN
    assert not any(
        "/movie/" in path or "/series/" in path or "/episode/" in path for path in calls
    )


def test_queue_falls_back_to_cached_lookups() -> None:
    calls: Counter[str] = Counter()
    service = make_service()

    downloads = run_with_transport(
        arr_handler(calls, embed=False),
        lambda: service.get_downloads(is_admin=True),
    )

    assert summarise(downloads) == EXPECTED_ADMIN

    # Three episodes of the same series: the series is fetched only once.
    assert calls["/sonarr/api/v3/series/7"] == 1
    assert calls["/radarr/api/v3/movie/1"] == 1
    assert calls["/radarr/api/v3/movie/2"] == 1


def test_non_admin_only_sees_requested_items() -> None:
    calls: Counter[str] = Counter()
    service = make_service()

    downloads = run_with_transport(
        arr_handler(calls, embed=False),
        lambda: service.get_downloads(seerr_user_id=5, is_admin=False),
    )

    assert [d[0] for d in summarise(downloads)] == [
        "radarr-1",
        "sonarr-101",
        "sonarr-102",
        "sonarr-103",
    ]

    # Movie 2 was never requested, so it is never looked up.
    assert calls["/radarr/api/v3/movie/2"] == 0


def test_admin_queue_survives_seerr_outage() -> None:
    calls: Counter[str] = Counter()
    service = make_service()

    downloads = run_with_transport(
        arr_handler(calls, embed=True, seerr_fails=True),
        lambda: service.get_downloads(is_admin=True),
    )

    assert len(downloads) == 5
    assert all(d.requested_by_username is None for d in downloads)


def test_non_admin_queue_fails_on_seerr_outage() -> None:
    service = make_service()

    with pytest.raises(httpx.HTTPStatusError):
        run_with_transport(
            arr_handler(Counter(), embed=True, seerr_fails=True),
            lambda: service.get_downloads(seerr_user_id=5, is_admin=False),
        )
