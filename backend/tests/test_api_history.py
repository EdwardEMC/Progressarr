from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tests.conftest import configure_services, login_jellyfin
from tests.fakes import FakeUpstream

RECENT = "/api/downloads/recent"


def day(n: int) -> str:
    """ISO timestamp for noon UTC on the nth of January 2026."""
    return f"2026-01-{n:02}T12:00:00Z"


def ids(response_json: dict) -> list[str]:
    return [item["id"] for item in response_json["items"]]


@pytest.fixture
def history(upstream: FakeUpstream) -> FakeUpstream:
    """
    A small mixed history, newest first:

        radarr-1  Alpha        Jan 10  Bluray-1080p  2000
        sonarr-1  Show Ten     Jan 09  S01E01 WEBDL-1080p 1000
        radarr-2  Bravo        Jan 08  WEBDL-2160p   8000
        sonarr-2  Show Ten     Jan 07  S02E01 WEBDL-1080p 1000
        radarr-3  Charlie      Jan 05  Bluray-1080p  3000
        (radarr-4 grabbed, not imported, Jan 11)
    """
    upstream.add_movie(1, "Alpha")
    upstream.add_movie(2, "Bravo")
    upstream.add_movie(3, "Charlie")
    upstream.add_series(10, "Show Ten")

    upstream.movie_history(1, 1, day(10))
    upstream.movie_history(2, 2, day(8), quality="WEBDL-2160p", size=8000)
    upstream.movie_history(3, 3, day(5), size=3000)
    upstream.movie_history(4, 1, day(11), event="grabbed")

    upstream.episode_history(1, 10, 501, season=1, number=1, date=day(9))
    upstream.episode_history(2, 10, 502, season=2, number=1, date=day(7))

    # alice (Seerr user 7) requested Alpha and season 1 of Show Ten.
    upstream.request_movie(7, 1, "alice")
    upstream.request_seasons(7, 10, [1], "alice")

    return upstream


def test_history_requires_login(client: TestClient) -> None:
    assert client.get(RECENT).status_code == 401


def test_history_newest_first_imports_only(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    response = configured_client.get(RECENT)

    assert response.status_code == 200
    body = response.json()
    assert ids(body) == ["radarr-1", "sonarr-1", "radarr-2", "sonarr-2", "radarr-3"]
    assert body["page"] == 1
    assert body["page_size"] == 20
    assert body["has_more"] is False


def test_history_item_fields(
    configured_client: TestClient, history: FakeUpstream
) -> None:
    items = {item["id"]: item for item in configured_client.get(RECENT).json()["items"]}

    assert items["radarr-1"] == {
        "id": "radarr-1",
        "media_type": "movie",
        "service_item_id": 1,
        "title": "Alpha",
        "release": "Movie.1.Bluray-1080p",
        "artwork": {
            "poster_url": "/api/artwork/radarr/poster/1",
            "backdrop_url": "/api/artwork/radarr/fanart/1",
        },
        "season": None,
        "episode": None,
        "quality": "Bluray-1080p",
        "size": 2000,
        "imported_at": day(10),
        "source": "radarr",
    }

    episode = items["sonarr-2"]
    assert (episode["title"], episode["season"], episode["episode"]) == (
        "Show Ten",
        2,
        1,
    )
    assert episode["source"] == "sonarr"


def test_history_pagination(
    configured_client: TestClient, history: FakeUpstream
) -> None:
    first = configured_client.get(RECENT, params={"page_size": 2}).json()
    second = configured_client.get(RECENT, params={"page_size": 2, "page": 2}).json()
    last = configured_client.get(RECENT, params={"page_size": 2, "page": 3}).json()

    assert (ids(first), first["has_more"]) == (["radarr-1", "sonarr-1"], True)
    assert (ids(second), second["has_more"]) == (["radarr-2", "sonarr-2"], True)
    assert (ids(last), last["has_more"]) == (["radarr-3"], False)


def test_history_page_bounds_are_clamped(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    body = configured_client.get(RECENT, params={"page": 0, "page_size": 1000}).json()

    assert (body["page"], body["page_size"]) == (1, 100)
    assert len(body["items"]) == 5


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"search": "alp"}, ["radarr-1"]),
        ({"search": "  SHOW  "}, ["sonarr-1", "sonarr-2"]),
        # Matches the release name as well as the title.
        ({"search": "2160p"}, ["radarr-2"]),
        ({"media_type": "movie"}, ["radarr-1", "radarr-2", "radarr-3"]),
        ({"media_type": "episode"}, ["sonarr-1", "sonarr-2"]),
        ({"source": "sonarr"}, ["sonarr-1", "sonarr-2"]),
        ({"quality": "bluray-1080p"}, ["radarr-1", "radarr-3"]),
        ({"season": 2}, ["sonarr-2"]),
        ({"from_date": "2026-01-08T00:00:00Z"}, ["radarr-1", "sonarr-1", "radarr-2"]),
        ({"to_date": "2026-01-07T23:59:59Z"}, ["sonarr-2", "radarr-3"]),
        (
            {"from_date": "2026-01-07T00:00:00Z", "to_date": "2026-01-09T00:00:00Z"},
            ["radarr-2", "sonarr-2"],
        ),
        # Naive dates are treated as UTC instead of crashing.
        ({"from_date": "2026-01-09T00:00:00"}, ["radarr-1", "sonarr-1"]),
        ({"search": "nothing matches this"}, []),
    ],
)
def test_history_filters(
    configured_client: TestClient,
    history: FakeUpstream,
    params: dict,
    expected: list[str],
) -> None:
    response = configured_client.get(RECENT, params=params)

    assert response.status_code == 200
    assert ids(response.json()) == expected


def test_history_quality_filter_matches_partial_text(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    body = configured_client.get(RECENT, params={"quality": "1080p"}).json()

    assert ids(body) == ["radarr-1", "sonarr-1", "sonarr-2", "radarr-3"]


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        (
            {"sort": "title", "sort_direction": "asc"},
            ["radarr-1", "radarr-2", "radarr-3"],
        ),
        ({"sort": "size", "sort_direction": "desc"}, ["radarr-2", "radarr-3"]),
        (
            {"sort": "imported_at", "sort_direction": "asc"},
            ["radarr-3", "sonarr-2", "radarr-2"],
        ),
    ],
)
def test_history_sorting(
    configured_client: TestClient,
    history: FakeUpstream,
    params: dict,
    expected: list[str],
) -> None:
    body = configured_client.get(RECENT, params=params).json()

    assert ids(body)[: len(expected)] == expected


@pytest.mark.parametrize(
    "params",
    [
        {"media_type": "music"},
        {"source": "lidarr"},
        {"sort": "random"},
        {"sort_direction": "sideways"},
        {"from_date": "yesterday"},
        {"page": "first"},
        {"season": "one"},
    ],
)
def test_history_rejects_invalid_parameters(
    configured_client: TestClient,
    history: FakeUpstream,
    params: dict,
) -> None:
    assert configured_client.get(RECENT, params=params).status_code == 422


def test_media_type_filter_only_queries_relevant_service(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    configured_client.get(RECENT, params={"media_type": "movie"})

    assert history.calls_matching("radarr.test/api/v3/history") == 1
    assert history.calls_matching("sonarr.test") == 0


def test_history_requests_imports_with_embedded_media(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    configured_client.get(RECENT)

    radarr = next(r for r in history.requests if r.url.path == "/api/v3/history")
    assert radarr.url.params["eventType"] == "3"
    assert radarr.url.params["sortDirection"] == "descending"

    # Embedded media means no per-item lookups.
    assert history.calls_matching("/api/v3/movie/") == 0
    assert history.calls_matching("/api/v3/series/") == 0
    assert history.calls_matching("/api/v3/episode/") == 0


def test_history_legacy_arr(
    configured_client: TestClient, history: FakeUpstream
) -> None:
    history.modern = False

    body = configured_client.get(RECENT).json()

    # Non-import events are still filtered out, and titles come from lookups.
    assert ids(body) == ["radarr-1", "sonarr-1", "radarr-2", "sonarr-2", "radarr-3"]
    assert body["items"][0]["title"] == "Alpha"
    assert history.calls["radarr.test/api/v3/movie/1"] == 1


# --------------------------------------------------------------------------
# Crawling large histories
# --------------------------------------------------------------------------


def big_history(upstream: FakeUpstream, count: int) -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)

    for n in range(count):
        date = (start - timedelta(hours=n)).isoformat().replace("+00:00", "Z")
        upstream.movie_history(n + 1, (n % 50) + 1, date)


def test_newest_first_stops_once_page_is_full(
    admin_client: TestClient,
    upstream: FakeUpstream,
) -> None:
    configure_services(admin_client, sonarr=False, seerr=False)
    big_history(upstream, 1000)

    body = admin_client.get(RECENT, params={"page_size": 20}).json()

    assert len(body["items"]) == 20
    assert body["has_more"] is True
    assert upstream.calls["radarr.test/api/v3/history"] == 1


def test_unmatched_filter_crawls_each_page_once(
    admin_client: TestClient,
    upstream: FakeUpstream,
) -> None:
    configure_services(admin_client, sonarr=False, seerr=False)
    big_history(upstream, 1000)

    body = admin_client.get(RECENT, params={"search": "no such title"}).json()

    assert body["items"] == []
    # 1000 records / 250 per page, and no per-item lookups.
    assert upstream.calls["radarr.test/api/v3/history"] == 4
    assert upstream.calls_matching("/api/v3/movie/") == 0


def test_from_date_stops_crawl_at_older_records(
    admin_client: TestClient,
    upstream: FakeUpstream,
) -> None:
    configure_services(admin_client, sonarr=False, seerr=False)
    big_history(upstream, 1000)

    # Only the newest ~10 hours qualify, which all live on the first page.
    body = admin_client.get(
        RECENT,
        params={"from_date": "2025-12-31T14:30:00Z", "sort": "title"},
    ).json()

    assert len(body["items"]) == 10
    assert upstream.calls["radarr.test/api/v3/history"] == 1


# --------------------------------------------------------------------------
# Regular users
# --------------------------------------------------------------------------


def test_user_only_sees_requested_history(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, history, "alice", seerr_id=7)

    assert ids(configured_client.get(RECENT).json()) == ["radarr-1", "sonarr-1"]


def test_user_filters_combine_with_permissions(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, history, "alice", seerr_id=7)

    body = configured_client.get(RECENT, params={"media_type": "episode"}).json()

    assert ids(body) == ["sonarr-1"]


def test_user_without_link_gets_nothing_without_crawling(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, history, "carol")
    history.calls.clear()

    body = configured_client.get(RECENT).json()

    assert body["items"] == []
    assert not history.calls


def test_user_with_no_requests_gets_nothing_without_crawling(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, history, "dave", seerr_id=99)
    history.calls.clear()

    assert configured_client.get(RECENT).json()["items"] == []
    assert history.calls_matching("/api/v3/history") == 0


def test_user_skips_lookups_for_unrequested_media(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    history.modern = False
    login_jellyfin(configured_client, history, "alice", seerr_id=7)

    configured_client.get(RECENT)

    assert history.calls["radarr.test/api/v3/movie/1"] == 1
    assert history.calls["radarr.test/api/v3/movie/2"] == 0
    assert history.calls["radarr.test/api/v3/movie/3"] == 0


# --------------------------------------------------------------------------
# Configuration and failures
# --------------------------------------------------------------------------


def test_history_with_nothing_configured(
    admin_client: TestClient,
    history: FakeUpstream,
) -> None:
    body = admin_client.get(RECENT).json()

    assert body == {"items": [], "page": 1, "page_size": 20, "has_more": False}


def test_history_upstream_failure_is_502(
    configured_client: TestClient,
    history: FakeUpstream,
) -> None:
    history.failures["radarr.test"] = 500

    response = configured_client.get(RECENT)

    assert response.status_code == 502
    assert response.json()["detail"].startswith("Unable to retrieve recent downloads")
