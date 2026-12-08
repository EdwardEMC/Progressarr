import httpx

from app.clients.http import http_client

DOWNLOAD_FOLDER_IMPORTED_EVENT = 3


class SonarrClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {
            "X-Api-Key": api_key,
        }

    async def get_queue(self) -> dict:
        async with http_client() as client:
            response = await client.get(
                f"{self.base_url}/api/v3/queue",
                timeout=10.0,
                headers=self.headers,
                params={
                    "page": 1,
                    "pageSize": 100,
                    # Embed the related media so callers don't need a
                    # separate lookup request per queue item.
                    "includeSeries": "true",
                    "includeEpisode": "true",
                },
            )

            response.raise_for_status()

            data: dict = response.json()

            return data

    async def get_series(
        self,
        series_id: int,
    ) -> dict:
        async with http_client() as client:
            response = await client.get(
                f"{self.base_url}/api/v3/series/{series_id}",
                timeout=10.0,
                headers=self.headers,
            )

            response.raise_for_status()

            data: dict = response.json()

            return data

    async def get_episode(
        self,
        episode_id: int,
    ) -> dict:
        async with http_client() as client:
            response = await client.get(
                f"{self.base_url}/api/v3/episode/{episode_id}",
                timeout=10.0,
                headers=self.headers,
            )

            response.raise_for_status()

            data: dict = response.json()

            return data

    async def get_image(
        self,
        image_url: str,
    ) -> bytes:
        async with http_client() as client:
            if "mediacover" in image_url.lower():
                parts = image_url.lower().split("mediacover")
                image_url = f"/api/v3/mediacover{parts[1]}"

            full_url = f"{self.base_url.rstrip('/')}/{image_url.lstrip('/')}"

            response = await client.get(
                full_url,
                timeout=30.0,
                follow_redirects=True,
                headers={
                    **self.headers,
                    "Accept": "image/*",
                },
            )

            if "login" in str(response.url):
                raise httpx.HTTPError(
                    "Sonarr rejected authentication and redirected to login."
                )

            response.raise_for_status()

            return response.content

    async def get_history(
        self,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        async with http_client() as client:
            response = await client.get(
                f"{self.base_url}/api/v3/history",
                timeout=30.0,
                headers=self.headers,
                params={
                    "page": page,
                    "pageSize": page_size,
                    "sortKey": "date",
                    "sortDirection": "descending",
                    # Only import events; 3 == downloadFolderImported in both
                    # Radarr and Sonarr.
                    "eventType": DOWNLOAD_FOLDER_IMPORTED_EVENT,
                    # Embed the related media so callers don't need a
                    # separate lookup request per history record.
                    "includeSeries": "true",
                    "includeEpisode": "true",
                },
            )

            response.raise_for_status()

            data: dict = response.json()

            return data
