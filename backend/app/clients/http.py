"""
Shared HTTP client for calls to Radarr, Sonarr, Seerr and Jellyfin.

Reusing one client keeps connections alive between requests instead of
opening a new TCP (and possibly TLS) connection for every call, which matters
for the dashboard because it polls every few seconds.

The shared client is opened and closed by the application lifespan. Outside
of that (for example in tests or scripts) a short-lived client is used, so
callers never need to care which one they get.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx

_shared_client: httpx.AsyncClient | None = None


def open_shared_client() -> None:
    global _shared_client

    if _shared_client is None:
        _shared_client = httpx.AsyncClient()


async def close_shared_client() -> None:
    global _shared_client

    if _shared_client is not None:
        client = _shared_client
        _shared_client = None

        await client.aclose()


@asynccontextmanager
async def http_client() -> AsyncIterator[httpx.AsyncClient]:
    """
    Yield the shared client when available, otherwise a temporary one.

    Callers should pass `timeout=` (and `follow_redirects=` if needed) on each
    request, since the shared client is used for many different services.
    """
    if _shared_client is not None:
        yield _shared_client

        return

    async with httpx.AsyncClient() as client:
        yield client
