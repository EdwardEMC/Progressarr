"""
Shared fixtures.

Every test runs against its own temporary SQLite database, artwork cache and
frontend build, so the real backend/data directory and any local .env file are
never touched. Tests that talk to Radarr/Sonarr/Seerr/Jellyfin use the
`upstream` fake, which is installed as Progressarr's shared HTTP client.
"""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app import database, main
from app.auth import session as auth_session
from app.clients import http as http_module
from app.clients import seerr as seerr_module
from app.config import settings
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

ADMIN_PASSWORD = "admin-password"

_ENV_SETTINGS = (
    "radarr_url",
    "radarr_api_key",
    "sonarr_url",
    "sonarr_api_key",
    "seerr_url",
    "seerr_api_key",
    "jellyfin_url",
    "jellyfin_api_key",
    "session_secret",
)


@pytest.fixture(autouse=True)
def isolated_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Path]:
    # Ignore anything picked up from a local .env file.
    for name in _ENV_SETTINGS:
        monkeypatch.setattr(settings, name, None)

    monkeypatch.setattr(settings, "session_cookie_secure", False)
    monkeypatch.setattr(settings, "session_expiry_hours", 24)

    # Fresh database per test. NullPool avoids sharing connections between
    # the different event loops used by tests and TestClient.
    original_engine = database.engine
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'progressarr.db'}",
        poolclass=NullPool,
    )
    monkeypatch.setattr(database, "engine", engine)
    database.async_session.configure(bind=engine)

    # Artwork cache and a minimal frontend build.
    monkeypatch.setattr(main, "ARTWORK_CACHE_DIR", tmp_path / "artwork")

    dist = tmp_path / "frontend" / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>INDEX</html>")
    (dist / "assets" / "app.js").write_text("console.log('app')")
    monkeypatch.setattr(main, "FRONTEND_DIST_DIR", dist)

    # Secret data placed next to the build, to prove it can't be reached.
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "secret.txt").write_text("TOP SECRET")

    seerr_module.clear_request_cache()
    auth_session.initialize_session_serializer("test-session-secret")

    yield tmp_path

    seerr_module.clear_request_cache()
    http_module._shared_client = None
    database.async_session.configure(bind=original_engine)
    asyncio.run(engine.dispose())


@pytest.fixture
def upstream() -> Iterator[FakeUpstream]:
    """Fake Radarr/Sonarr/Seerr/Jellyfin behind the shared HTTP client."""
    fake = FakeUpstream()

    http_module._shared_client = httpx.AsyncClient(
        transport=httpx.MockTransport(fake.handle),
    )

    yield fake

    client = http_module._shared_client

    if client is not None and not client.is_closed:
        asyncio.run(client.aclose())


@pytest.fixture
def client(upstream: FakeUpstream) -> Iterator[TestClient]:
    """The app with its startup/shutdown lifecycle, before first-run setup."""
    with TestClient(main.app) as test_client:
        yield test_client


def complete_setup(client: TestClient) -> None:
    response = client.post(
        "/api/setup",
        json={
            "jellyfin_url": JELLYFIN_URL,
            "jellyfin_api_key": JELLYFIN_KEY,
            "admin_password": ADMIN_PASSWORD,
        },
    )
    assert response.status_code == 200, response.text


def configure_services(
    client: TestClient,
    *,
    radarr: bool = True,
    sonarr: bool = True,
    seerr: bool = True,
) -> None:
    payload = {}

    if radarr:
        payload["radarr"] = {"url": RADARR_URL, "api_key": RADARR_KEY}

    if sonarr:
        payload["sonarr"] = {"url": SONARR_URL, "api_key": SONARR_KEY}

    if seerr:
        payload["seerr"] = {"url": SEERR_URL, "api_key": SEERR_KEY}

    response = client.put("/api/settings", json=payload)
    assert response.status_code == 200, response.text


def session_cookie(client: TestClient) -> str | None:
    token: str | None = client.cookies.get(settings.session_cookie_name)
    return token


def use_session(client: TestClient, token: str | None) -> None:
    client.cookies.clear()

    if token is not None:
        client.cookies.set(settings.session_cookie_name, token)


def login_jellyfin(
    client: TestClient,
    upstream: FakeUpstream,
    username: str,
    *,
    is_admin: bool = False,
    seerr_id: int | None = None,
) -> str:
    """Log in as a Jellyfin user and return their session token."""
    if username not in upstream.jellyfin_users:
        upstream.add_jellyfin_user(username, is_admin=is_admin, seerr_id=seerr_id)

    user = upstream.jellyfin_users[username]

    client.cookies.clear()
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": user.password},
    )
    assert response.status_code == 200, response.text

    token = session_cookie(client)
    assert token is not None

    return token


@pytest.fixture
def admin_client(client: TestClient) -> TestClient:
    """Setup completed; signed in as the local administrator."""
    complete_setup(client)

    return client


@pytest.fixture
def configured_client(admin_client: TestClient) -> TestClient:
    """Setup completed, Radarr/Sonarr/Seerr configured, signed in as admin."""
    configure_services(admin_client)

    return admin_client
