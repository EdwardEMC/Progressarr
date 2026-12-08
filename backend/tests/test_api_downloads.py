import pytest
from fastapi.testclient import TestClient

from tests.conftest import (
    ADMIN_PASSWORD,
    configure_services,
    login_jellyfin,
    use_session,
)
from tests.fakes import FakeUpstream


def ids(response_json: list[dict]) -> list[str]:
    return sorted(item["id"] for item in response_json)


@pytest.fixture
def queue(upstream: FakeUpstream) -> FakeUpstream:
    """Two movies and two TV episodes in the queues; alice requested some."""
    upstream.add_movie(1, "Alpha")
    upstream.add_movie(2, "Bravo")
    upstream.queue_movie(101, 1)
    upstream.queue_movie(102, 2)

    upstream.add_series(10, "Show Ten")
    upstream.queue_episode(201, 10, episode_id=501, season=1, number=1)
    upstream.queue_episode(202, 10, episode_id=502, season=2, number=1)

    # alice (Seerr user 7) requested movie 1 and season 1 of show 10.
    upstream.request_movie(7, 1, "alice")
    upstream.request_seasons(7, 10, [1], "alice")

    # bob (Seerr user 8) requested movie 2.
    upstream.request_movie(8, 2, "bob")

    return upstream


def test_downloads_require_login(client: TestClient) -> None:
    assert client.get("/api/downloads").status_code == 401


def test_admin_sees_everything_with_requesters(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    response = configured_client.get("/api/downloads")

    assert response.status_code == 200
    downloads = {item["id"]: item for item in response.json()}

    assert sorted(downloads) == [
        "radarr-101",
        "radarr-102",
        "sonarr-201",
        "sonarr-202",
    ]
    assert downloads["radarr-101"]["requested_by_username"] == "alice"
    assert downloads["radarr-102"]["requested_by_username"] == "bob"
    assert downloads["sonarr-201"]["requested_by_username"] == "alice"

    # Season 2 was never requested; admins still see it, unlabelled.
    assert downloads["sonarr-202"]["requested_by_id"] is None


def test_download_fields(configured_client: TestClient, queue: FakeUpstream) -> None:
    downloads = {
        item["id"]: item for item in configured_client.get("/api/downloads").json()
    }

    movie = downloads["radarr-101"]
    assert movie["title"] == "Alpha"
    assert movie["media_type"] == "movie"
    assert movie["service_item_id"] == 1
    assert movie["status"] == "downloading"
    assert movie["progress"] == 75.0
    assert movie["download_client"] == "qBittorrent"
    assert movie["artwork"] == {
        "poster_url": "/api/artwork/radarr/poster/1",
        "backdrop_url": "/api/artwork/radarr/fanart/1",
    }

    episode = downloads["sonarr-201"]
    assert episode["title"] == "Show Ten"
    assert episode["media_type"] == "episode"
    assert (episode["season"], episode["episode"]) == (1, 1)
    assert episode["status"] == "completed"
    assert episode["progress"] == 100.0
    assert episode["artwork"] == {
        "poster_url": "/api/artwork/sonarr/poster/10",
        "backdrop_url": None,
    }


def test_movie_download_release_name(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    downloads = {
        item["id"]: item for item in configured_client.get("/api/downloads").json()
    }

    assert downloads["radarr-101"]["release"] == "Movie.1.1080p"
    assert downloads["sonarr-201"]["release"] == "Show.10.S01E01"


def test_user_only_sees_their_requests_and_seasons(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, queue, "alice", seerr_id=7)

    response = configured_client.get("/api/downloads")

    assert response.status_code == 200
    assert ids(response.json()) == ["radarr-101", "sonarr-201"]


def test_other_user_sees_only_theirs(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, queue, "bob", seerr_id=8)

    assert ids(configured_client.get("/api/downloads").json()) == ["radarr-102"]


def test_jellyfin_admin_sees_everything(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, queue, "boss", is_admin=True)

    assert len(configured_client.get("/api/downloads").json()) == 4


def test_user_without_seerr_link_sees_nothing(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, queue, "carol")
    queue.calls.clear()

    assert configured_client.get("/api/downloads").json() == []

    # No point asking Radarr/Sonarr for anything.
    assert not queue.calls


def test_user_sees_nothing_when_seerr_not_configured(
    admin_client: TestClient,
    queue: FakeUpstream,
) -> None:
    configure_services(admin_client, seerr=False)
    login_jellyfin(admin_client, queue, "alice", seerr_id=7)

    assert admin_client.get("/api/downloads").json() == []


def test_admin_without_seerr_sees_unlabelled_queue(
    admin_client: TestClient,
    queue: FakeUpstream,
) -> None:
    configure_services(admin_client, seerr=False)

    downloads = admin_client.get("/api/downloads").json()

    assert len(downloads) == 4
    assert all(item["requested_by_id"] is None for item in downloads)


def test_only_radarr_configured(admin_client: TestClient, queue: FakeUpstream) -> None:
    configure_services(admin_client, sonarr=False, seerr=False)

    assert ids(admin_client.get("/api/downloads").json()) == [
        "radarr-101",
        "radarr-102",
    ]


def test_nothing_configured_returns_empty(
    admin_client: TestClient,
    queue: FakeUpstream,
) -> None:
    response = admin_client.get("/api/downloads")

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("failure", ["connect", 500])
def test_arr_outage_is_502(
    configured_client: TestClient,
    queue: FakeUpstream,
    failure: int | str,
) -> None:
    queue.failures["sonarr.test"] = failure

    response = configured_client.get("/api/downloads")

    assert response.status_code == 502
    assert response.json()["detail"].startswith("Unable to retrieve download data")


def test_admin_queue_survives_seerr_outage(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    queue.failures["seerr.test"] = "connect"

    response = configured_client.get("/api/downloads")

    assert response.status_code == 200
    assert len(response.json()) == 4


def test_user_queue_reports_seerr_outage(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, queue, "alice", seerr_id=7)
    queue.failures["seerr.test"] = "connect"

    # Without Seerr there is no way to tell which items are the user's.
    assert configured_client.get("/api/downloads").status_code == 502


def test_legacy_arr_without_embedded_media(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    queue.modern = False

    downloads = {
        item["id"]: item for item in configured_client.get("/api/downloads").json()
    }

    assert downloads["radarr-101"]["title"] == "Alpha"
    assert downloads["sonarr-202"]["title"] == "Show Ten"
    assert (downloads["sonarr-202"]["season"], downloads["sonarr-202"]["episode"]) == (
        2,
        1,
    )

    # Each movie/series/episode is looked up at most once.
    assert queue.calls["sonarr.test/api/v3/series/10"] == 1
    assert queue.calls["radarr.test/api/v3/movie/1"] == 1


def test_queue_status_mapping(
    configured_client: TestClient,
    upstream: FakeUpstream,
) -> None:
    upstream.queue_movie(1, 1, trackedDownloadState="importPending")
    upstream.queue_movie(2, 2, trackedDownloadState="importBlocked", errorMessage="x")
    upstream.queue_movie(3, 3, status="queued")
    upstream.queue_movie(4, 4, status="paused")

    statuses = {
        item["id"]: item["status"]
        for item in configured_client.get("/api/downloads").json()
    }

    assert statuses == {
        "radarr-1": "import_pending",
        "radarr-2": "failed",
        "radarr-3": "downloading",
        "radarr-4": "unknown",
    }


# --------------------------------------------------------------------------
# /api/requests
# --------------------------------------------------------------------------


def test_requests_for_linked_user(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, queue, "alice", seerr_id=7)

    response = configured_client.get("/api/requests")

    assert response.status_code == 200
    assert [r["requestedBy"]["id"] for r in response.json()] == [7, 7]


def test_requests_for_unlinked_user(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, queue, "carol")

    assert configured_client.get("/api/requests").json() == []


def test_requests_need_a_jellyfin_user(configured_client: TestClient) -> None:
    # The local administrator has no Seerr account of its own.
    assert configured_client.get("/api/requests").status_code == 401


def test_requests_report_seerr_outage(
    configured_client: TestClient,
    queue: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, queue, "alice", seerr_id=7)
    queue.failures["seerr.test"] = 500

    response = configured_client.get("/api/requests")

    assert response.status_code == 502
    assert response.json()["detail"] == "Unable to retrieve requests from Seerr."


def test_requests_without_seerr_configured(
    admin_client: TestClient,
    queue: FakeUpstream,
) -> None:
    # alice was linked while Seerr was configured...
    configure_services(admin_client, radarr=False, sonarr=False)
    alice = login_jellyfin(admin_client, queue, "alice", seerr_id=7)

    # ...then the administrator removed the Seerr API key.
    admin_client.cookies.clear()
    admin_client.post("/api/auth/admin-login", json={"password": ADMIN_PASSWORD})
    removed = admin_client.put(
        "/api/settings",
        json={"seerr": {"url": "http://seerr.test", "api_key": ""}},
    )
    assert removed.json()["seerr"]["configured"] is False

    use_session(admin_client, alice)
    response = admin_client.get("/api/requests")

    assert response.status_code == 200
    assert response.json() == []
