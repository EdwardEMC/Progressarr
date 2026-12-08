import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import settings
from tests.conftest import configure_services, login_jellyfin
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

UNCONFIGURED = {"url": None, "configured": False}


# --------------------------------------------------------------------------
# Access control
# --------------------------------------------------------------------------

ADMIN_ONLY = [
    ("get", "/api/settings", None),
    ("put", "/api/settings", {}),
    ("post", "/api/settings/radarr/test", {"url": RADARR_URL, "api_key": "k"}),
    ("post", "/api/settings/sonarr/test", {"url": SONARR_URL, "api_key": "k"}),
    ("post", "/api/settings/seerr/test", {"url": SEERR_URL, "api_key": "k"}),
    ("post", "/api/settings/jellyfin/test", {"url": JELLYFIN_URL, "api_key": "k"}),
]


@pytest.mark.parametrize(("method", "path", "body"), ADMIN_ONLY)
def test_settings_require_login(
    admin_client: TestClient,
    method: str,
    path: str,
    body: dict | None,
) -> None:
    admin_client.cookies.clear()

    response = admin_client.request(method, path, json=body)

    assert response.status_code == 401


@pytest.mark.parametrize(("method", "path", "body"), ADMIN_ONLY)
def test_settings_forbidden_for_regular_users(
    admin_client: TestClient,
    upstream: FakeUpstream,
    method: str,
    path: str,
    body: dict | None,
) -> None:
    login_jellyfin(admin_client, upstream, "alice")

    response = admin_client.request(method, path, json=body)

    assert response.status_code == 403
    assert response.json()["detail"] == "Administrator access required."


def test_radarr_test_requires_login_even_before_setup(client: TestClient) -> None:
    # Only the Jellyfin test is open during setup; the others never are.
    response = client.post(
        "/api/settings/radarr/test",
        json={"url": RADARR_URL, "api_key": RADARR_KEY},
    )

    assert response.status_code == 401


# --------------------------------------------------------------------------
# Reading and updating
# --------------------------------------------------------------------------


def test_get_settings_after_setup(admin_client: TestClient) -> None:
    assert admin_client.get("/api/settings").json() == {
        "radarr": UNCONFIGURED,
        "sonarr": UNCONFIGURED,
        "seerr": UNCONFIGURED,
        "jellyfin": {"url": JELLYFIN_URL, "configured": True},
    }


def test_settings_never_expose_api_keys(configured_client: TestClient) -> None:
    body = configured_client.get("/api/settings").text

    for key in (RADARR_KEY, SONARR_KEY, SEERR_KEY, JELLYFIN_KEY):
        assert key not in body


def test_update_returns_new_settings(admin_client: TestClient) -> None:
    response = admin_client.put(
        "/api/settings",
        json={"radarr": {"url": RADARR_URL, "api_key": RADARR_KEY}},
    )

    assert response.status_code == 200
    assert response.json()["radarr"] == {"url": RADARR_URL, "configured": True}
    assert admin_client.get("/api/settings").json()["radarr"]["configured"] is True


def test_partial_update_leaves_other_services_alone(admin_client: TestClient) -> None:
    configure_services(admin_client)

    admin_client.put(
        "/api/settings",
        json={"sonarr": {"url": "http://new-sonarr.test", "api_key": "new"}},
    )

    current = admin_client.get("/api/settings").json()
    assert current["sonarr"] == {"url": "http://new-sonarr.test", "configured": True}
    assert current["radarr"] == {"url": RADARR_URL, "configured": True}
    assert current["seerr"] == {"url": SEERR_URL, "configured": True}
    assert current["jellyfin"] == {"url": JELLYFIN_URL, "configured": True}


def test_omitting_api_key_keeps_existing_key(
    configured_client: TestClient,
    upstream: FakeUpstream,
) -> None:
    configured_client.put(
        "/api/settings",
        json={"radarr": {"url": "http://radarr.test/"}},
    )

    assert configured_client.get("/api/settings").json()["radarr"] == {
        "url": "http://radarr.test/",
        "configured": True,
    }

    # The stored key is still the working one.
    upstream.add_movie(1)
    upstream.queue_movie(10, 1)

    downloads = configured_client.get("/api/downloads")
    assert downloads.status_code == 200
    assert len(downloads.json()) == 1


def test_url_without_key_is_not_configured(admin_client: TestClient) -> None:
    admin_client.put("/api/settings", json={"seerr": {"url": SEERR_URL}})

    assert admin_client.get("/api/settings").json()["seerr"] == {
        "url": SEERR_URL,
        "configured": False,
    }


def test_update_rejects_blank_url(admin_client: TestClient) -> None:
    response = admin_client.put(
        "/api/settings",
        json={"radarr": {"url": "", "api_key": RADARR_KEY}},
    )

    assert response.status_code == 422


def test_jellyfin_user_admin_can_update(
    admin_client: TestClient,
    upstream: FakeUpstream,
) -> None:
    login_jellyfin(admin_client, upstream, "boss", is_admin=True)

    response = admin_client.put(
        "/api/settings",
        json={"radarr": {"url": RADARR_URL, "api_key": RADARR_KEY}},
    )

    assert response.status_code == 200


def test_environment_seeds_settings_on_first_start(
    upstream: FakeUpstream,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "radarr_url", RADARR_URL)
    monkeypatch.setattr(settings, "radarr_api_key", RADARR_KEY)
    monkeypatch.setattr(settings, "jellyfin_url", JELLYFIN_URL)
    monkeypatch.setattr(settings, "jellyfin_api_key", JELLYFIN_KEY)

    with TestClient(main.app) as client:
        client.post(
            "/api/setup",
            json={
                "jellyfin_url": JELLYFIN_URL,
                "jellyfin_api_key": JELLYFIN_KEY,
                "admin_password": "admin-password",
            },
        )

        current = client.get("/api/settings").json()

    assert current["radarr"] == {"url": RADARR_URL, "configured": True}
    assert current["sonarr"] == UNCONFIGURED


def test_saved_settings_win_over_environment_after_restart(
    upstream: FakeUpstream,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TestClient(main.app) as client:
        client.post(
            "/api/setup",
            json={
                "jellyfin_url": JELLYFIN_URL,
                "jellyfin_api_key": JELLYFIN_KEY,
                "admin_password": "admin-password",
            },
        )
        configure_services(client)
        cookies = dict(client.cookies)

    monkeypatch.setattr(settings, "radarr_url", "http://env-radarr.test")

    with TestClient(main.app, cookies=cookies) as client:
        assert client.get("/api/settings").json()["radarr"]["url"] == RADARR_URL


# --------------------------------------------------------------------------
# Connection tests
# --------------------------------------------------------------------------

ARR_SERVICES = [
    ("radarr", "Radarr", RADARR_URL, RADARR_KEY, "radarr.test"),
    ("sonarr", "Sonarr", SONARR_URL, SONARR_KEY, "sonarr.test"),
    ("seerr", "Seerr", SEERR_URL, SEERR_KEY, "seerr.test"),
    ("jellyfin", "Jellyfin", JELLYFIN_URL, JELLYFIN_KEY, "jellyfin.test"),
]


@pytest.mark.parametrize(("slug", "name", "url", "key", "host"), ARR_SERVICES)
def test_connection_success(
    admin_client: TestClient,
    slug: str,
    name: str,
    url: str,
    key: str,
    host: str,
) -> None:
    response = admin_client.post(
        f"/api/settings/{slug}/test",
        json={"url": url + "/", "api_key": key},
    )

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "message": f"Successfully connected to {name}.",
    }


@pytest.mark.parametrize(("slug", "name", "url", "key", "host"), ARR_SERVICES)
def test_connection_rejected_key(
    admin_client: TestClient,
    slug: str,
    name: str,
    url: str,
    key: str,
    host: str,
) -> None:
    response = admin_client.post(
        f"/api/settings/{slug}/test",
        json={"url": url, "api_key": "wrong"},
    )

    result = response.json()
    assert result["success"] is False
    assert result["message"].startswith(f"{name} rejected the API key")


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        ("connect", "Unable to connect to {name}."),
        ("timeout", "{name} connection timed out."),
        (500, "{name} returned HTTP 500."),
    ],
)
@pytest.mark.parametrize(("slug", "name", "url", "key", "host"), ARR_SERVICES)
def test_connection_failures(
    admin_client: TestClient,
    upstream: FakeUpstream,
    slug: str,
    name: str,
    url: str,
    key: str,
    host: str,
    failure: int | str,
    message: str,
) -> None:
    upstream.failures[host] = failure

    response = admin_client.post(
        f"/api/settings/{slug}/test",
        json={"url": url, "api_key": key},
    )

    assert response.status_code == 200
    assert response.json() == {
        "success": False,
        "message": message.format(name=name),
    }


def test_jellyfin_test_falls_back_to_emby_token_header(
    admin_client: TestClient,
    upstream: FakeUpstream,
) -> None:
    upstream.jellyfin_emby_token_only = True
    upstream.calls.clear()

    response = admin_client.post(
        "/api/settings/jellyfin/test",
        json={"url": JELLYFIN_URL, "api_key": JELLYFIN_KEY},
    )

    assert response.json()["success"] is True
    # Tried the Authorization header first, then retried with X-Emby-Token.
    assert upstream.calls["jellyfin.test/System/Info"] == 2


def test_jellyfin_rejection_reports_status(admin_client: TestClient) -> None:
    response = admin_client.post(
        "/api/settings/jellyfin/test",
        json={"url": JELLYFIN_URL, "api_key": "wrong"},
    )

    assert response.json() == {
        "success": False,
        "message": "Jellyfin rejected the API key (HTTP 401).",
    }


def test_connection_test_requires_url_and_key(admin_client: TestClient) -> None:
    missing_key = admin_client.post(
        "/api/settings/radarr/test",
        json={"url": RADARR_URL, "api_key": ""},
    )
    missing_url = admin_client.post(
        "/api/settings/radarr/test",
        json={"url": "", "api_key": RADARR_KEY},
    )

    assert missing_key.status_code == 422
    assert missing_url.status_code == 422


def test_connection_test_does_not_save(admin_client: TestClient) -> None:
    admin_client.post(
        "/api/settings/radarr/test",
        json={"url": RADARR_URL, "api_key": RADARR_KEY},
    )

    assert admin_client.get("/api/settings").json()["radarr"] == UNCONFIGURED


# --------------------------------------------------------------------------
# Jellyfin system info
# --------------------------------------------------------------------------


def test_jellyfin_system_info(admin_client: TestClient) -> None:
    response = admin_client.get("/api/jellyfin/system")

    assert response.status_code == 200
    assert response.json() == {"ServerName": "Fake Jellyfin"}


def test_jellyfin_system_info_is_admin_only(
    admin_client: TestClient,
    upstream: FakeUpstream,
) -> None:
    login_jellyfin(admin_client, upstream, "alice")

    assert admin_client.get("/api/jellyfin/system").status_code == 403


def test_jellyfin_system_info_outage(
    admin_client: TestClient,
    upstream: FakeUpstream,
) -> None:
    upstream.failures["jellyfin.test"] = "connect"

    response = admin_client.get("/api/jellyfin/system")

    assert response.status_code == 502
    assert response.json()["detail"] == "Unable to retrieve Jellyfin system info."
