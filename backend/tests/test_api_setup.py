from fastapi.testclient import TestClient

from tests.conftest import ADMIN_PASSWORD, complete_setup, session_cookie
from tests.fakes import JELLYFIN_KEY, JELLYFIN_URL, FakeUpstream


def setup_payload(**overrides: str) -> dict[str, str]:
    payload = {
        "jellyfin_url": JELLYFIN_URL,
        "jellyfin_api_key": JELLYFIN_KEY,
        "admin_password": ADMIN_PASSWORD,
    }
    payload.update(overrides)
    return payload


def test_health(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_setup_required_on_fresh_install(client: TestClient) -> None:
    assert client.get("/api/setup/status").json() == {"setup_required": True}


def test_setup_completes_and_signs_in_admin(client: TestClient) -> None:
    response = client.post("/api/setup", json=setup_payload())

    assert response.status_code == 200
    assert client.get("/api/setup/status").json() == {"setup_required": False}

    # The setup response signs the administrator in.
    assert session_cookie(client) is not None
    assert client.get("/api/auth/me").json() == {
        "auth_type": "local_admin",
        "user": None,
    }

    # Jellyfin is stored as configured.
    settings = client.get("/api/settings").json()
    assert settings["jellyfin"] == {"url": JELLYFIN_URL, "configured": True}


def test_setup_admin_password_works_for_admin_login(client: TestClient) -> None:
    complete_setup(client)
    client.cookies.clear()

    wrong = client.post("/api/auth/admin-login", json={"password": "nope"})
    right = client.post("/api/auth/admin-login", json={"password": ADMIN_PASSWORD})

    assert wrong.status_code == 401
    assert right.status_code == 200


def test_setup_cannot_run_twice(client: TestClient) -> None:
    complete_setup(client)
    client.cookies.clear()

    response = client.post(
        "/api/setup",
        json=setup_payload(admin_password="takeover-password"),
    )

    assert response.status_code == 403

    # The original admin password still works; the takeover attempt didn't.
    assert (
        client.post(
            "/api/auth/admin-login",
            json={"password": ADMIN_PASSWORD},
        ).status_code
        == 200
    )


def test_setup_rejects_short_admin_password(client: TestClient) -> None:
    response = client.post("/api/setup", json=setup_payload(admin_password="short"))

    assert response.status_code == 422
    assert client.get("/api/setup/status").json() == {"setup_required": True}


def test_setup_rejects_bad_jellyfin_api_key(client: TestClient) -> None:
    response = client.post(
        "/api/setup",
        json=setup_payload(jellyfin_api_key="wrong-key"),
    )

    assert response.status_code == 400
    assert "rejected the API key" in response.json()["detail"]
    assert client.get("/api/setup/status").json() == {"setup_required": True}


def test_setup_rejects_unreachable_jellyfin(
    client: TestClient,
    upstream: FakeUpstream,
) -> None:
    upstream.failures["jellyfin.test"] = "connect"

    response = client.post("/api/setup", json=setup_payload())

    assert response.status_code == 400
    assert response.json()["detail"] == "Unable to connect to Jellyfin."
    assert client.get("/api/setup/status").json() == {"setup_required": True}


# --------------------------------------------------------------------------
# Jellyfin connection test endpoint: open during setup, admin-only afterwards
# --------------------------------------------------------------------------

JELLYFIN_TEST = "/api/settings/jellyfin/test"


def test_jellyfin_test_is_open_before_setup(client: TestClient) -> None:
    response = client.post(
        JELLYFIN_TEST,
        json={"url": JELLYFIN_URL, "api_key": JELLYFIN_KEY},
    )

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "message": "Successfully connected to Jellyfin.",
    }


def test_jellyfin_test_requires_login_after_setup(client: TestClient) -> None:
    complete_setup(client)
    client.cookies.clear()

    response = client.post(
        JELLYFIN_TEST,
        json={"url": JELLYFIN_URL, "api_key": JELLYFIN_KEY},
    )

    assert response.status_code == 401


def test_jellyfin_test_allowed_for_admin_after_setup(admin_client: TestClient) -> None:
    response = admin_client.post(
        JELLYFIN_TEST,
        json={"url": JELLYFIN_URL, "api_key": JELLYFIN_KEY},
    )

    assert response.status_code == 200
    assert response.json()["success"] is True
