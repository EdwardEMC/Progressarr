import time

import pytest
from fastapi.testclient import TestClient
from itsdangerous import URLSafeSerializer

from tests.conftest import (
    ADMIN_PASSWORD,
    complete_setup,
    configure_services,
    login_jellyfin,
    session_cookie,
    use_session,
)
from tests.fakes import FakeUpstream


@pytest.fixture
def ready(admin_client: TestClient) -> TestClient:
    """Setup done, Seerr configured (for user linking), signed out."""
    configure_services(admin_client, radarr=False, sonarr=False)
    admin_client.cookies.clear()

    return admin_client


# --------------------------------------------------------------------------
# Jellyfin login
# --------------------------------------------------------------------------


def test_login_creates_user_and_links_seerr(
    ready: TestClient,
    upstream: FakeUpstream,
) -> None:
    upstream.add_jellyfin_user("alice", password="pw", seerr_id=12)

    response = ready.post(
        "/api/auth/login", json={"username": "alice", "password": "pw"}
    )

    assert response.status_code == 200
    user = response.json()["user"]
    assert user["username"] == "alice"
    assert user["is_admin"] is False
    assert user["seerr_user_id"] == 12

    assert ready.get("/api/auth/me").json() == {
        "auth_type": "jellyfin",
        "user": user,
    }


def test_login_marks_jellyfin_admins(ready: TestClient, upstream: FakeUpstream) -> None:
    login_jellyfin(ready, upstream, "boss", is_admin=True)

    assert ready.get("/api/auth/me").json()["user"]["is_admin"] is True

    # Jellyfin admins can manage settings.
    assert ready.get("/api/settings").status_code == 200


def test_login_updates_admin_flag_on_next_login(
    ready: TestClient,
    upstream: FakeUpstream,
) -> None:
    login_jellyfin(ready, upstream, "carol", is_admin=True)
    upstream.jellyfin_users["carol"].is_admin = False

    login_jellyfin(ready, upstream, "carol")

    assert ready.get("/api/auth/me").json()["user"]["is_admin"] is False
    assert ready.get("/api/settings").status_code == 403


def test_login_rejects_wrong_password(
    ready: TestClient, upstream: FakeUpstream
) -> None:
    upstream.add_jellyfin_user("alice", password="pw")

    response = ready.post(
        "/api/auth/login",
        json={"username": "alice", "password": "wrong"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid Jellyfin username or password."
    assert session_cookie(ready) is None


@pytest.mark.parametrize("failure", ["connect", 500])
def test_login_reports_jellyfin_outage(
    ready: TestClient,
    upstream: FakeUpstream,
    failure: int | str,
) -> None:
    upstream.add_jellyfin_user("alice", password="pw")
    upstream.failures["jellyfin.test"] = failure

    response = ready.post(
        "/api/auth/login", json={"username": "alice", "password": "pw"}
    )

    assert response.status_code == 502
    assert (
        response.json()["detail"] == "Unable to reach Jellyfin. Please try again later."
    )


def test_login_survives_seerr_outage_and_keeps_link(
    ready: TestClient,
    upstream: FakeUpstream,
) -> None:
    login_jellyfin(ready, upstream, "alice", seerr_id=12)

    upstream.failures["seerr.test"] = "connect"
    login_jellyfin(ready, upstream, "alice")

    assert ready.get("/api/auth/me").json()["user"]["seerr_user_id"] == 12


def test_login_clears_link_when_seerr_has_no_user(
    ready: TestClient,
    upstream: FakeUpstream,
) -> None:
    login_jellyfin(ready, upstream, "alice", seerr_id=12)

    del upstream.seerr_users["jf-alice"]
    login_jellyfin(ready, upstream, "alice")

    assert ready.get("/api/auth/me").json()["user"]["seerr_user_id"] is None


def test_login_works_without_seerr_configured(
    admin_client: TestClient,
    upstream: FakeUpstream,
) -> None:
    admin_client.cookies.clear()

    login_jellyfin(admin_client, upstream, "alice", seerr_id=12)

    assert admin_client.get("/api/auth/me").json()["user"]["seerr_user_id"] is None


def test_login_before_setup_reports_jellyfin_not_configured(
    client: TestClient,
    upstream: FakeUpstream,
) -> None:
    upstream.add_jellyfin_user("alice", password="pw")

    response = client.post(
        "/api/auth/login", json={"username": "alice", "password": "pw"}
    )

    assert response.status_code == 500
    assert response.json()["detail"] == "Jellyfin has not been configured."


def test_login_handles_reused_username(
    ready: TestClient, upstream: FakeUpstream
) -> None:
    login_jellyfin(ready, upstream, "alice")

    # The original account was renamed in Jellyfin and a new "alice" created.
    upstream.jellyfin_users["alice"].user_id = "jf-new-alice"

    response = ready.post(
        "/api/auth/login",
        json={"username": "alice", "password": "password"},
    )

    assert response.status_code == 200
    assert ready.get("/api/auth/me").json()["user"]["username"] == "alice"

    # The original account, now called "alice-old" in Jellyfin, can still log
    # in and gets its new name.
    upstream.add_jellyfin_user("alice-old", user_id="jf-alice")
    login_jellyfin(ready, upstream, "alice-old")

    assert ready.get("/api/auth/me").json()["user"]["username"] == "alice-old"


def test_login_moves_seerr_link_to_new_owner(
    ready: TestClient,
    upstream: FakeUpstream,
) -> None:
    login_jellyfin(ready, upstream, "alice", seerr_id=12)

    # Seerr account 12 is relinked to a different Jellyfin user.
    del upstream.seerr_users["jf-alice"]
    login_jellyfin(ready, upstream, "bob", seerr_id=12)

    assert ready.get("/api/auth/me").json()["user"]["seerr_user_id"] == 12

    login_jellyfin(ready, upstream, "alice")

    assert ready.get("/api/auth/me").json()["user"]["seerr_user_id"] is None


def test_login_stores_jellyfin_spelling_of_username(
    ready: TestClient,
    upstream: FakeUpstream,
) -> None:
    upstream.add_jellyfin_user("alice").name = "Alice"

    login_jellyfin(ready, upstream, "alice")

    assert ready.get("/api/auth/me").json()["user"]["username"] == "Alice"


def test_login_validates_payload(ready: TestClient) -> None:
    assert (
        ready.post(
            "/api/auth/login", json={"username": "", "password": "x"}
        ).status_code
        == 422
    )
    assert ready.post("/api/auth/login", json={"username": "x"}).status_code == 422


# --------------------------------------------------------------------------
# Admin login, /me and logout
# --------------------------------------------------------------------------


def test_admin_login(client: TestClient) -> None:
    complete_setup(client)
    client.cookies.clear()

    assert (
        client.post("/api/auth/admin-login", json={"password": "wrong"}).status_code
        == 401
    )
    assert session_cookie(client) is None

    response = client.post("/api/auth/admin-login", json={"password": ADMIN_PASSWORD})

    assert response.status_code == 200
    assert client.get("/api/auth/me").json()["auth_type"] == "local_admin"


def test_admin_login_before_setup_fails(client: TestClient) -> None:
    response = client.post("/api/auth/admin-login", json={"password": "anything"})

    assert response.status_code == 401


def test_me_requires_session(client: TestClient) -> None:
    assert client.get("/api/auth/me").status_code == 401


def test_me_rejects_tampered_session(admin_client: TestClient) -> None:
    token = session_cookie(admin_client)
    assert token is not None

    use_session(admin_client, token[:-3] + "xyz")

    assert admin_client.get("/api/auth/me").status_code == 401


def test_me_rejects_forged_session_with_empty_key(admin_client: TestClient) -> None:
    forged = URLSafeSerializer("").dumps({"auth_type": "local_admin"})
    use_session(admin_client, forged)

    assert admin_client.get("/api/auth/me").status_code == 401


def test_me_rejects_expired_session(
    admin_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    issued = time.time()
    monkeypatch.setattr(time, "time", lambda: issued + 25 * 60 * 60)

    assert admin_client.get("/api/auth/me").status_code == 401


def test_me_rejects_session_for_deleted_user(
    ready: TestClient,
    upstream: FakeUpstream,
) -> None:
    import asyncio

    from sqlalchemy import delete

    from app.database import async_session
    from app.db_models import User

    login_jellyfin(ready, upstream, "alice")

    async def remove_users() -> None:
        async with async_session() as session:
            await session.execute(delete(User))
            await session.commit()

    asyncio.run(remove_users())

    response = ready.get("/api/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "User no longer exists."


def test_logout_clears_cookie(admin_client: TestClient) -> None:
    response = admin_client.post("/api/auth/logout")

    assert response.status_code == 200
    assert 'progressarr_session=""' in response.headers["set-cookie"]
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert session_cookie(admin_client) is None
    assert admin_client.get("/api/auth/me").status_code == 401


def test_secure_cookie_setting(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "session_cookie_secure", True)

    response = client.post(
        "/api/setup",
        json={
            "jellyfin_url": "http://jellyfin.test",
            "jellyfin_api_key": "jellyfin-key",
            "admin_password": ADMIN_PASSWORD,
        },
    )

    assert "Secure" in response.headers["set-cookie"]


@pytest.mark.parametrize("status", [400, 403])
def test_login_treats_other_rejections_as_bad_credentials(
    ready: TestClient,
    upstream: FakeUpstream,
    status: int,
) -> None:
    upstream.failures["jellyfin.test"] = status

    response = ready.post("/api/auth/login", json={"username": "a", "password": "b"})

    assert response.status_code == 401
