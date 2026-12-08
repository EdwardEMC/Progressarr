"""Radarr/Sonarr/Seerr/Jellyfin API clients, against the fake upstream."""

import asyncio
import json

import httpx
import pytest

from app.clients.jellyfin import JellyfinClient
from app.clients.radarr import RadarrClient
from app.clients.seerr import SeerrClient
from app.clients.sonarr import SonarrClient
from tests.fakes import (
    JELLYFIN_KEY,
    JELLYFIN_URL,
    RADARR_KEY,
    RADARR_URL,
    SEERR_KEY,
    SEERR_URL,
    SONARR_KEY,
    SONARR_URL,
    FakeUpstream,
)


def last_request(upstream: FakeUpstream, path: str) -> httpx.Request:
    return [r for r in upstream.requests if r.url.path == path][-1]


# --------------------------------------------------------------------------
# Radarr / Sonarr
# --------------------------------------------------------------------------


def test_trailing_slash_in_base_url(upstream: FakeUpstream) -> None:
    upstream.queue_movie(1, 1)
    client = RadarrClient(RADARR_URL + "/", RADARR_KEY)

    queue = asyncio.run(client.get_queue())

    assert len(queue["records"]) == 1
    assert upstream.calls["radarr.test/api/v3/queue"] == 1


def test_radarr_queue_embeds_movies(upstream: FakeUpstream) -> None:
    asyncio.run(RadarrClient(RADARR_URL, RADARR_KEY).get_queue())

    params = last_request(upstream, "/api/v3/queue").url.params
    assert params["includeMovie"] == "true"
    assert int(params["pageSize"]) >= 100


def test_sonarr_queue_embeds_series_and_episodes(upstream: FakeUpstream) -> None:
    asyncio.run(SonarrClient(SONARR_URL, SONARR_KEY).get_queue())

    params = last_request(upstream, "/api/v3/queue").url.params
    assert params["includeSeries"] == "true"
    assert params["includeEpisode"] == "true"


@pytest.mark.parametrize(
    ("client", "embed"),
    [
        (RadarrClient(RADARR_URL, RADARR_KEY), ["includeMovie"]),
        (SonarrClient(SONARR_URL, SONARR_KEY), ["includeSeries", "includeEpisode"]),
    ],
)
def test_history_requests_imports_newest_first(
    upstream: FakeUpstream,
    client: RadarrClient | SonarrClient,
    embed: list[str],
) -> None:
    asyncio.run(client.get_history(page=3, page_size=50))

    params = last_request(upstream, "/api/v3/history").url.params
    assert params["page"] == "3"
    assert params["pageSize"] == "50"
    assert params["sortKey"] == "date"
    assert params["sortDirection"] == "descending"
    assert params["eventType"] == "3"

    for flag in embed:
        assert params[flag] == "true"


def test_api_key_header_sent(upstream: FakeUpstream) -> None:
    upstream.add_movie(1)

    asyncio.run(RadarrClient(RADARR_URL, RADARR_KEY).get_movie(1))

    assert last_request(upstream, "/api/v3/movie/1").headers["X-Api-Key"] == RADARR_KEY


def test_errors_raise(upstream: FakeUpstream) -> None:
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(RadarrClient(RADARR_URL, "wrong").get_queue())

    upstream.failures["sonarr.test"] = "connect"

    with pytest.raises(httpx.ConnectError):
        asyncio.run(SonarrClient(SONARR_URL, SONARR_KEY).get_queue())


@pytest.mark.parametrize(
    "image_url",
    [
        "/MediaCover/1/poster.jpg",
        "/radarr/MediaCover/1/poster.jpg",
        "http://radarr.test/MediaCover/1/poster.jpg",
        "/api/v3/MediaCover/1/poster.jpg",
    ],
)
def test_image_urls_rewritten_to_api(upstream: FakeUpstream, image_url: str) -> None:
    upstream.images["/api/v3/mediacover/1/poster.jpg"] = b"poster"

    data = asyncio.run(RadarrClient(RADARR_URL, RADARR_KEY).get_image(image_url))

    assert data == b"poster"
    request = last_request(upstream, "/api/v3/mediacover/1/poster.jpg")
    assert request.headers["X-Api-Key"] == RADARR_KEY


def test_sonarr_image_rewrite(upstream: FakeUpstream) -> None:
    upstream.images["/api/v3/mediacover/10/poster.jpg"] = b"poster"

    data = asyncio.run(
        SonarrClient(SONARR_URL, SONARR_KEY).get_image("/MediaCover/10/poster.jpg")
    )

    assert data == b"poster"


# --------------------------------------------------------------------------
# Seerr
# --------------------------------------------------------------------------


def test_seerr_fetches_every_page(upstream: FakeUpstream) -> None:
    for n in range(250):
        upstream.request_movie(1, n + 1)

    requests = asyncio.run(SeerrClient(SEERR_URL, SEERR_KEY).get_requests())

    assert len(requests) == 250
    assert [r["media"]["externalServiceId"] for r in requests] == list(range(1, 251))

    pages = [r for r in upstream.requests if r.url.path == "/api/v1/request"]
    assert [(r.url.params["take"], r.url.params["skip"]) for r in pages] == [
        ("100", "0"),
        ("100", "100"),
        ("100", "200"),
    ]


def test_seerr_stops_on_exact_multiple_of_page_size(upstream: FakeUpstream) -> None:
    for n in range(200):
        upstream.request_movie(1, n + 1)

    requests = asyncio.run(SeerrClient(SEERR_URL, SEERR_KEY).get_requests())

    # pageInfo.results says there are 200, so no empty third page is needed.
    assert len(requests) == 200
    assert upstream.calls["seerr.test/api/v1/request"] == 2


def test_seerr_user_requests(upstream: FakeUpstream) -> None:
    upstream.request_movie(1, 10)
    upstream.request_movie(2, 20)
    upstream.request_movie(1, 30)

    requests = asyncio.run(SeerrClient(SEERR_URL, SEERR_KEY).get_requests_by_user(1))

    assert [r["media"]["externalServiceId"] for r in requests] == [10, 30]


def test_seerr_page_limit_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.clients import http as http_module

    calls = 0

    def endless(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1

        # A broken server that always returns a full page and no total.
        return httpx.Response(200, json={"results": [{"id": calls}] * 100})

    monkeypatch.setattr(SeerrClient, "MAX_RESULTS", 500)
    http_module._shared_client = httpx.AsyncClient(
        transport=httpx.MockTransport(endless)
    )

    requests = asyncio.run(SeerrClient(SEERR_URL, SEERR_KEY).get_requests())

    assert calls == 6
    assert len(requests) == 600


def test_seerr_user_lookup(upstream: FakeUpstream) -> None:
    upstream.seerr_users["jf-1"] = 5
    client = SeerrClient(SEERR_URL, SEERR_KEY)

    assert asyncio.run(client.get_user_by_jellyfin_id("jf-1")) == {"id": 5}
    assert asyncio.run(client.get_user_by_jellyfin_id("jf-unknown")) is None


def test_seerr_rejected_key_raises(upstream: FakeUpstream) -> None:
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(SeerrClient(SEERR_URL, "wrong").get_user_by_jellyfin_id("jf-1"))


# --------------------------------------------------------------------------
# Jellyfin
# --------------------------------------------------------------------------


def test_jellyfin_system_info(upstream: FakeUpstream) -> None:
    info = asyncio.run(
        JellyfinClient(JELLYFIN_URL + "/", JELLYFIN_KEY).get_system_info()
    )

    assert info == {"ServerName": "Fake Jellyfin"}
    request = last_request(upstream, "/System/Info")
    assert request.headers["Authorization"] == f'MediaBrowser Token="{JELLYFIN_KEY}"'


def test_jellyfin_authenticate(upstream: FakeUpstream) -> None:
    upstream.add_jellyfin_user("alice", password="pw")

    result = asyncio.run(
        JellyfinClient(JELLYFIN_URL, JELLYFIN_KEY).authenticate_user("alice", "pw")
    )

    assert result["User"]["Id"] == "jf-alice"

    request = last_request(upstream, "/Users/AuthenticateByName")
    assert json.loads(request.content) == {"Username": "alice", "Pw": "pw"}
    assert request.headers["Authorization"].startswith(
        'MediaBrowser Client="Progressarr"'
    )
    # The user's own credentials authenticate; the server API key isn't sent.
    assert JELLYFIN_KEY not in request.headers["Authorization"]


def test_jellyfin_bad_password_raises(upstream: FakeUpstream) -> None:
    upstream.add_jellyfin_user("alice", password="pw")

    with pytest.raises(httpx.HTTPStatusError) as error:
        asyncio.run(
            JellyfinClient(JELLYFIN_URL, JELLYFIN_KEY).authenticate_user("alice", "x")
        )

    assert error.value.response.status_code == 401
