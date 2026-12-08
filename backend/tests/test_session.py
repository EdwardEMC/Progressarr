import asyncio
import time

import pytest
from fastapi import Response
from itsdangerous import URLSafeSerializer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth import session as auth_session
from app.config import settings
from app.database import Base
from app.db_models import AppConfig
from app.services.config_bootstrap import bootstrap_app_config

SECRET = "test-secret"


@pytest.fixture(autouse=True)
def serializer() -> None:
    auth_session.initialize_session_serializer(SECRET)


# --------------------------------------------------------------------------
# Token signing and expiry
# --------------------------------------------------------------------------


def test_user_token_round_trip() -> None:
    token = auth_session.create_user_session_token(42)

    assert auth_session.get_session_data(token) == {
        "auth_type": "jellyfin",
        "user_id": 42,
    }


def test_admin_token_round_trip() -> None:
    token = auth_session.create_admin_session_token()

    assert auth_session.get_session_data(token) == {"auth_type": "local_admin"}


def test_tampered_token_rejected() -> None:
    token = auth_session.create_user_session_token(1)

    tampered = token[:-2] + ("AA" if not token.endswith("AA") else "BB")

    assert auth_session.get_session_data(tampered) is None


def test_token_from_other_secret_rejected() -> None:
    token = auth_session.create_admin_session_token()

    auth_session.initialize_session_serializer("a-different-secret")

    assert auth_session.get_session_data(token) is None


def test_legacy_untimed_token_rejected() -> None:
    legacy = URLSafeSerializer(SECRET).dumps({"auth_type": "local_admin"})

    assert auth_session.get_session_data(legacy) is None


def test_token_valid_within_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "session_expiry_hours", 1)

    token = auth_session.create_admin_session_token()
    issued = time.time()

    monkeypatch.setattr(time, "time", lambda: issued + 59 * 60)

    assert auth_session.get_session_data(token) is not None


def test_token_expires_server_side(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "session_expiry_hours", 1)

    token = auth_session.create_admin_session_token()
    issued = time.time()

    monkeypatch.setattr(time, "time", lambda: issued + 61 * 60)

    assert auth_session.get_session_data(token) is None


# --------------------------------------------------------------------------
# Cookie attributes
# --------------------------------------------------------------------------


@pytest.mark.parametrize("secure", [True, False])
def test_set_session_cookie_flags(
    monkeypatch: pytest.MonkeyPatch,
    secure: bool,
) -> None:
    monkeypatch.setattr(settings, "session_cookie_secure", secure)
    monkeypatch.setattr(settings, "session_expiry_hours", 2)

    response = Response()
    auth_session.set_session_cookie(response, "token-value")

    cookie = response.headers["set-cookie"]

    assert cookie.startswith(f"{settings.session_cookie_name}=token-value")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Max-Age=7200" in cookie
    assert ("Secure" in cookie) is secure


@pytest.mark.parametrize("secure", [True, False])
def test_clear_session_cookie_matches_flags(
    monkeypatch: pytest.MonkeyPatch,
    secure: bool,
) -> None:
    monkeypatch.setattr(settings, "session_cookie_secure", secure)

    response = Response()
    auth_session.clear_session_cookie(response)

    cookie = response.headers["set-cookie"]

    assert cookie.startswith(f'{settings.session_cookie_name}=""')
    assert "Max-Age=0" in cookie
    assert ("Secure" in cookie) is secure


# --------------------------------------------------------------------------
# SESSION_SECRET bootstrapping
# --------------------------------------------------------------------------


def _bootstrap(env_secret: str | None, stored_secret: str | None) -> tuple[str, str]:
    """
    Run bootstrap_app_config against a fresh in-memory database.
    Returns (returned_secret, secret_now_stored).
    """

    async def run() -> tuple[str, str]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

        async with sessions() as db:
            if stored_secret is not None:
                db.add(AppConfig(session_secret=stored_secret, setup_complete=True))
                await db.commit()

            returned = await bootstrap_app_config(db)

        async with sessions() as db:
            stored = (await db.execute(select(AppConfig))).scalar_one().session_secret

        await engine.dispose()

        return returned, stored

    original = settings.session_secret
    settings.session_secret = env_secret

    try:
        return asyncio.run(run())
    finally:
        settings.session_secret = original


def test_first_boot_without_env_generates_secret() -> None:
    returned, stored = _bootstrap(env_secret=None, stored_secret=None)

    assert len(returned) >= 32
    assert stored == returned


def test_first_boot_blank_env_generates_secret() -> None:
    # .env.example ships "SESSION_SECRET=" which loads as an empty string.
    # That must never be used as the signing key.
    returned, stored = _bootstrap(env_secret="", stored_secret=None)

    assert returned != ""
    assert len(returned) >= 32
    assert stored == returned


def test_first_boot_uses_env_secret() -> None:
    returned, stored = _bootstrap(env_secret="from-env", stored_secret=None)

    assert returned == stored == "from-env"


def test_changed_env_secret_overrides_stored() -> None:
    returned, stored = _bootstrap(env_secret="new-secret", stored_secret="old-secret")

    assert returned == stored == "new-secret"


def test_unset_env_keeps_stored_secret() -> None:
    returned, stored = _bootstrap(env_secret=None, stored_secret="stored-secret")

    assert returned == stored == "stored-secret"


@pytest.mark.parametrize("env_secret", [None, ""])
def test_stored_empty_secret_is_replaced(env_secret: str | None) -> None:
    # Installs bootstrapped by older versions with "SESSION_SECRET=" have an
    # empty signing key stored, which lets anyone forge a session.
    returned, stored = _bootstrap(env_secret=env_secret, stored_secret="")

    assert returned != ""
    assert len(returned) >= 32
    assert stored == returned


def test_blank_env_keeps_stored_secret() -> None:
    returned, stored = _bootstrap(env_secret="", stored_secret="stored-secret")

    assert returned == stored == "stored-secret"
