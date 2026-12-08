import asyncio
import time

from app.clients.http import http_client

# Request lists change rarely but the dashboard polls every few seconds, so
# paginated request fetches are reused for a short time. Concurrent callers
# asking for the same list share a single in-flight fetch.
REQUEST_CACHE_TTL_SECONDS = 30.0

_request_cache: dict[tuple[str, str], tuple[float, asyncio.Task[list[dict]]]] = {}


def clear_request_cache() -> None:
    _request_cache.clear()


class SeerrClient:
    PAGE_SIZE = 100

    # Safety limit so a misbehaving server can't cause an endless loop.
    MAX_RESULTS = 10_000

    def __init__(
        self,
        base_url: str,
        api_key: str,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {
            "X-Api-Key": api_key,
        }

    async def get_user_by_jellyfin_id(
        self,
        jellyfin_user_id: str,
    ) -> dict | None:
        async with http_client() as client:
            response = await client.get(
                f"{self.base_url}/api/v1/user/jellyfin/{jellyfin_user_id}",
                timeout=10.0,
                headers=self.headers,
            )

            if response.status_code == 404:
                return None

            response.raise_for_status()

            data: dict = response.json()

            return data

    async def get_requests(self) -> list[dict]:
        return await self._get_all_pages_cached("/api/v1/request")

    async def get_requests_by_user(
        self,
        user_id: int,
    ) -> list[dict]:
        return await self._get_all_pages_cached(f"/api/v1/user/{user_id}/requests")

    async def _get_all_pages_cached(
        self,
        path: str,
    ) -> list[dict]:
        key = (self.base_url, path)
        now = time.monotonic()
        loop = asyncio.get_running_loop()

        cached = _request_cache.get(key)

        if (
            cached is not None
            and now - cached[0] < REQUEST_CACHE_TTL_SECONDS
            and cached[1].get_loop() is loop
        ):
            task = cached[1]
        else:
            task = asyncio.ensure_future(self._get_all_pages(path))
            _request_cache[key] = (now, task)

        try:
            results = await asyncio.shield(task)
        except Exception:
            # Never keep a failed fetch around; the next call retries.
            if _request_cache.get(key, (0.0, None))[1] is task:
                del _request_cache[key]

            raise

        # Callers get their own list so they can't modify the cached one.
        return list(results)

    async def _get_all_pages(
        self,
        path: str,
    ) -> list[dict]:
        """
        Seerr paginates list endpoints (default page size is 10), so keep
        requesting pages until every result has been retrieved.
        """
        results: list[dict] = []
        skip = 0

        async with http_client() as client:
            while True:
                response = await client.get(
                    f"{self.base_url}{path}",
                    timeout=10.0,
                    headers=self.headers,
                    params={
                        "take": self.PAGE_SIZE,
                        "skip": skip,
                    },
                )

                response.raise_for_status()

                data = response.json()
                page_results = data.get("results", [])

                results.extend(page_results)

                total = data.get("pageInfo", {}).get("results")

                if not page_results or len(page_results) < self.PAGE_SIZE:
                    break

                if total is not None and len(results) >= total:
                    break

                if skip >= self.MAX_RESULTS:
                    break

                skip += self.PAGE_SIZE

        return results
