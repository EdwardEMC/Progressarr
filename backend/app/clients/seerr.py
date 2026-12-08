import httpx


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
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{self.base_url}/api/v1/user/jellyfin/{jellyfin_user_id}",
                headers=self.headers,
            )

            if response.status_code == 404:
                return None

            response.raise_for_status()

            data: dict = response.json()


            return data

    async def get_requests(self) -> list[dict]:
        return await self._get_all_pages("/api/v1/request")

    async def get_requests_by_user(
        self,
        user_id: int,
    ) -> list[dict]:
        return await self._get_all_pages(f"/api/v1/user/{user_id}/requests")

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

        async with httpx.AsyncClient(timeout=10.0) as client:
            while True:
                response = await client.get(
                    f"{self.base_url}{path}",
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
