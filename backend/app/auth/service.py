import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db_models import User
from app.services.jellyfin_service import JellyfinService
from app.services.seerr_service import SeerrService


class JellyfinUnavailableError(Exception):
    """Raised when Jellyfin could not be reached or returned an unexpected error."""


# Status codes Jellyfin uses to reject a username/password combination.
_INVALID_CREDENTIALS_STATUS_CODES = {400, 401, 403}


class AuthService:
    def __init__(
        self,
        session: AsyncSession,
        jellyfin: JellyfinService | None = None,
        seerr: SeerrService | None = None,
    ) -> None:
        self.session = session
        self.jellyfin = jellyfin
        self.seerr = seerr

    async def get_user_by_jellyfin_id(
        self,
        jellyfin_user_id: str,
    ) -> User | None:
        result = await self.session.execute(
            select(User).where(User.jellyfin_user_id == jellyfin_user_id)
        )

        return result.scalar_one_or_none()

    async def get_user_by_seerr_id(
        self,
        seerr_user_id: int,
    ) -> User | None:
        result = await self.session.execute(
            select(User).where(User.seerr_user_id == seerr_user_id)
        )
        return result.scalar_one_or_none()

    async def authenticate(
        self,
        username: str,
        password: str,
    ) -> User | None:
        if self.jellyfin is None:
            raise RuntimeError("Jellyfin authentication is not configured.")

        try:
            result = await self.jellyfin.authenticate_user(
                username=username,
                password=password,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in _INVALID_CREDENTIALS_STATUS_CODES:
                return None

            raise JellyfinUnavailableError(
                f"Jellyfin returned HTTP {exc.response.status_code}."
            ) from exc
        except httpx.HTTPError as exc:
            raise JellyfinUnavailableError("Unable to connect to Jellyfin.") from exc

        jellyfin_user = result.get("User")

        if not jellyfin_user:
            return None

        jellyfin_user_id = jellyfin_user.get("Id")

        if not jellyfin_user_id:
            return None

        seerr_user_id = None
        seerr_lookup_succeeded = False

        if self.seerr is not None:
            try:
                seerr_user = await self.seerr.get_user_by_jellyfin_id(jellyfin_user_id)

                if seerr_user is not None:
                    seerr_user_id = seerr_user.get("id")

                seerr_lookup_succeeded = True

            except Exception:
                # Seerr being unavailable or unconfigured should not
                # prevent Jellyfin login.
                pass

        user = await self.get_user_by_jellyfin_id(jellyfin_user_id)

        is_admin = bool(
            jellyfin_user.get("Policy", {}).get(
                "IsAdministrator",
                False,
            )
        )

        if user is None:
            user = User(
                username=username,
                jellyfin_user_id=jellyfin_user_id,
                seerr_user_id=seerr_user_id,
                is_admin=is_admin,
            )

            self.session.add(user)

        else:
            user.jellyfin_user_id = jellyfin_user_id
            user.is_admin = is_admin

            # Only overwrite the stored Seerr link when Seerr actually
            # answered. A transient Seerr outage must not wipe the mapping.
            if seerr_lookup_succeeded:
                user.seerr_user_id = seerr_user_id

        await self.session.commit()
        await self.session.refresh(user)

        return user

    async def has_users(self) -> bool:
        result = await self.session.execute(select(User.id).limit(1))

        return result.scalar_one_or_none() is not None
