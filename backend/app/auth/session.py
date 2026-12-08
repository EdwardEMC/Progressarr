from fastapi import Response
from itsdangerous import BadSignature, URLSafeTimedSerializer

from app.config import settings

_serializer: URLSafeTimedSerializer | None = None


def initialize_session_serializer(
    session_secret: str,
) -> None:
    global _serializer

    _serializer = URLSafeTimedSerializer(
        session_secret,
    )


def get_serializer() -> URLSafeTimedSerializer:
    if _serializer is None:
        raise RuntimeError(
            "Session serializer has not been initialized.",
        )

    return _serializer


def session_max_age_seconds() -> int:
    return settings.session_expiry_hours * 60 * 60


def create_user_session_token(
    user_id: int,
) -> str:
    return get_serializer().dumps(
        {
            "auth_type": "jellyfin",
            "user_id": user_id,
        }
    )


def create_admin_session_token() -> str:
    return get_serializer().dumps(
        {
            "auth_type": "local_admin",
        }
    )


def get_session_data(
    token: str,
) -> dict[str, object] | None:
    # The token carries its issue time, so expiry is enforced server-side
    # regardless of how long the browser keeps the cookie. Expired tokens
    # raise SignatureExpired, which is a subclass of BadSignature.
    try:
        data = get_serializer().loads(
            token,
            max_age=session_max_age_seconds(),
        )
    except BadSignature:
        return None

    if not isinstance(data, dict):
        return None

    return data


def set_session_cookie(
    response: Response,
    token: str,
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        max_age=session_max_age_seconds(),
    )


def clear_session_cookie(
    response: Response,
) -> None:
    # Attributes must match the ones used when setting the cookie for
    # browsers to reliably remove it.
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )
