from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.conftest import login_jellyfin
from tests.fakes import FakeUpstream

POSTER = b"\xff\xd8poster-bytes"
FANART = b"\xff\xd8fanart-bytes"


@pytest.fixture
def images(upstream: FakeUpstream) -> FakeUpstream:
    upstream.add_movie(1, "Alpha")
    upstream.add_series(10, "Show Ten")

    # Radarr/Sonarr hand out /MediaCover/... URLs, served from the API at
    # /api/v3/mediacover/...
    upstream.images["/api/v3/mediacover/1/poster.jpg"] = POSTER
    upstream.images["/api/v3/mediacover/1/fanart.jpg"] = FANART
    upstream.images["/api/v3/mediacover/10/poster.jpg"] = POSTER

    return upstream


def test_artwork_requires_login(client: TestClient) -> None:
    assert client.get("/api/artwork/radarr/poster/1").status_code == 401


@pytest.mark.parametrize(
    ("path", "content"),
    [
        ("/api/artwork/radarr/poster/1", POSTER),
        ("/api/artwork/radarr/fanart/1", FANART),
        ("/api/artwork/sonarr/poster/10", POSTER),
    ],
)
def test_artwork_is_proxied(
    configured_client: TestClient,
    images: FakeUpstream,
    path: str,
    content: bytes,
) -> None:
    response = configured_client.get(path)

    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "private, max-age=86400"


def test_artwork_requests_send_api_key(
    configured_client: TestClient,
    images: FakeUpstream,
) -> None:
    configured_client.get("/api/artwork/radarr/poster/1")

    image_request = next(r for r in images.requests if "mediacover" in r.url.path)
    assert image_request.headers["X-Api-Key"] == "radarr-key"


def test_artwork_is_cached_on_disk(
    configured_client: TestClient,
    images: FakeUpstream,
    isolated_environment: Path,
) -> None:
    configured_client.get("/api/artwork/radarr/poster/1")
    images.calls.clear()

    response = configured_client.get("/api/artwork/radarr/poster/1")

    assert response.content == POSTER
    assert not images.calls
    assert (isolated_environment / "artwork" / "radarr" / "1" / "poster.jpg").exists()


def test_artwork_available_to_regular_users(
    configured_client: TestClient,
    images: FakeUpstream,
) -> None:
    login_jellyfin(configured_client, images, "alice")

    assert configured_client.get("/api/artwork/radarr/poster/1").status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/api/artwork/lidarr/poster/1",
        "/api/artwork/radarr/banner/1",
        # Sonarr series 10 has no fanart.
        "/api/artwork/sonarr/fanart/10",
    ],
)
def test_unknown_artwork_is_404(
    configured_client: TestClient,
    images: FakeUpstream,
    path: str,
) -> None:
    assert configured_client.get(path).status_code == 404


def test_non_numeric_id_is_rejected(configured_client: TestClient) -> None:
    assert configured_client.get("/api/artwork/radarr/poster/abc").status_code == 422


@pytest.mark.parametrize("failure", ["connect", 500])
def test_artwork_upstream_failure_is_502(
    configured_client: TestClient,
    images: FakeUpstream,
    failure: int | str,
) -> None:
    images.failures["radarr.test"] = failure

    response = configured_client.get("/api/artwork/radarr/poster/1")

    assert response.status_code == 502
    assert response.json()["detail"] == "Unable to retrieve artwork"


def test_missing_image_file_is_502(
    configured_client: TestClient,
    images: FakeUpstream,
) -> None:
    del images.images["/api/v3/mediacover/1/poster.jpg"]

    assert configured_client.get("/api/artwork/radarr/poster/1").status_code == 502


def test_artwork_for_unconfigured_service_is_404(
    admin_client: TestClient,
    images: FakeUpstream,
) -> None:
    assert admin_client.get("/api/artwork/radarr/poster/1").status_code == 404
