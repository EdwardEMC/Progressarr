"""
In-memory fakes of Radarr, Sonarr, Seerr and Jellyfin.

`FakeUpstream.handle` is an httpx MockTransport handler. Tests install it as
Progressarr's shared HTTP client (see conftest.py) so the real API clients,
services and endpoints run end to end without any network access.
"""

import json
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import httpx

RADARR_URL = "http://radarr.test"
SONARR_URL = "http://sonarr.test"
SEERR_URL = "http://seerr.test"
JELLYFIN_URL = "http://jellyfin.test"

RADARR_KEY = "radarr-key"
SONARR_KEY = "sonarr-key"
SEERR_KEY = "seerr-key"
JELLYFIN_KEY = "jellyfin-key"

IMPORT_EVENT = "downloadFolderImported"


@dataclass
class JellyfinUser:
    password: str
    user_id: str
    is_admin: bool = False
    # Jellyfin's own spelling of the name (logins are case-insensitive).
    name: str | None = None


@dataclass
class FakeUpstream:
    # When False, behave like an older Radarr/Sonarr that ignores the
    # include*/eventType query parameters.
    modern: bool = True

    # Per-host failure injection: host -> HTTP status code, "connect" to
    # simulate the service being unreachable or "timeout" for a slow one.
    failures: dict[str, int | str] = field(default_factory=dict)

    # Some Jellyfin versions/proxies ignore the Authorization header and only
    # accept the legacy X-Emby-Token header.
    jellyfin_emby_token_only: bool = False

    movies: dict[int, dict] = field(default_factory=dict)
    series: dict[int, dict] = field(default_factory=dict)
    episodes: dict[int, dict] = field(default_factory=dict)

    radarr_queue: list[dict] = field(default_factory=list)
    sonarr_queue: list[dict] = field(default_factory=list)
    radarr_history: list[dict] = field(default_factory=list)
    sonarr_history: list[dict] = field(default_factory=list)

    jellyfin_users: dict[str, JellyfinUser] = field(default_factory=dict)
    seerr_users: dict[str, int] = field(default_factory=dict)
    seerr_requests: list[dict] = field(default_factory=list)

    images: dict[str, bytes] = field(default_factory=dict)

    calls: Counter[str] = field(default_factory=Counter)
    requests: list[httpx.Request] = field(default_factory=list)

    # ------------------------------------------------------------------ data

    def add_movie(self, movie_id: int, title: str | None = None) -> dict:
        movie = {
            "id": movie_id,
            "title": title or f"Movie {movie_id}",
            "images": [
                {"coverType": "poster", "url": f"/MediaCover/{movie_id}/poster.jpg"},
                {"coverType": "fanart", "url": f"/MediaCover/{movie_id}/fanart.jpg"},
            ],
        }
        self.movies[movie_id] = movie
        return movie

    def add_series(self, series_id: int, title: str | None = None) -> dict:
        series = {
            "id": series_id,
            "title": title or f"Show {series_id}",
            "images": [
                {"coverType": "poster", "url": f"/MediaCover/{series_id}/poster.jpg"},
            ],
        }
        self.series[series_id] = series
        return series

    def add_episode(self, episode_id: int, season: int, number: int) -> dict:
        episode = {"id": episode_id, "seasonNumber": season, "episodeNumber": number}
        self.episodes[episode_id] = episode
        return episode

    def queue_movie(self, queue_id: int, movie_id: int, **extra: Any) -> None:
        if movie_id not in self.movies:
            self.add_movie(movie_id)

        self.radarr_queue.append(
            {
                "id": queue_id,
                "movieId": movie_id,
                "title": f"Movie.{movie_id}.1080p",
                "size": 1000,
                "sizeleft": 250,
                "status": "downloading",
                "protocol": "torrent",
                "downloadClient": "qBittorrent",
                "indexer": "Indexer",
                **extra,
            }
        )

    def queue_episode(
        self,
        queue_id: int,
        series_id: int,
        episode_id: int,
        season: int,
        number: int,
        **extra: Any,
    ) -> None:
        if series_id not in self.series:
            self.add_series(series_id)

        self.add_episode(episode_id, season, number)

        self.sonarr_queue.append(
            {
                "id": queue_id,
                "seriesId": series_id,
                "episodeId": episode_id,
                "seasonNumber": season,
                "title": f"Show.{series_id}.S{season:02}E{number:02}",
                "size": 500,
                "sizeleft": 0,
                "status": "completed",
                "protocol": "usenet",
                "downloadClient": "SABnzbd",
                "indexer": "Indexer",
                **extra,
            }
        )

    def movie_history(
        self,
        record_id: int,
        movie_id: int,
        date: str,
        event: str = IMPORT_EVENT,
        quality: str = "Bluray-1080p",
        size: int = 2000,
    ) -> None:
        if movie_id not in self.movies:
            self.add_movie(movie_id)

        self.radarr_history.append(
            {
                "id": record_id,
                "movieId": movie_id,
                "eventType": event,
                "date": date,
                "sourceTitle": f"Movie.{movie_id}.{quality}",
                "quality": {"quality": {"name": quality}},
                "data": {"size": str(size)},
            }
        )

    def episode_history(
        self,
        record_id: int,
        series_id: int,
        episode_id: int,
        season: int,
        number: int,
        date: str,
        event: str = IMPORT_EVENT,
        quality: str = "WEBDL-1080p",
        size: int = 1000,
    ) -> None:
        if series_id not in self.series:
            self.add_series(series_id)

        self.add_episode(episode_id, season, number)

        self.sonarr_history.append(
            {
                "id": record_id,
                "seriesId": series_id,
                "episodeId": episode_id,
                "eventType": event,
                "date": date,
                "sourceTitle": f"Show.{series_id}.S{season:02}E{number:02}.{quality}",
                "quality": {"quality": {"name": quality}},
                "data": {"size": str(size)},
            }
        )

    def add_jellyfin_user(
        self,
        username: str,
        password: str = "password",
        user_id: str | None = None,
        is_admin: bool = False,
        seerr_id: int | None = None,
    ) -> JellyfinUser:
        user = JellyfinUser(
            password=password,
            user_id=user_id or f"jf-{username}",
            is_admin=is_admin,
        )
        self.jellyfin_users[username] = user

        if seerr_id is not None:
            self.seerr_users[user.user_id] = seerr_id

        return user

    def request_movie(self, seerr_user_id: int, movie_id: int, name: str = "") -> None:
        self.seerr_requests.append(
            {
                "id": len(self.seerr_requests) + 1,
                "requestedBy": {
                    "id": seerr_user_id,
                    "displayName": name or f"user{seerr_user_id}",
                },
                "seasons": [],
                "media": {"mediaType": "movie", "externalServiceId": movie_id},
            }
        )

    def request_seasons(
        self,
        seerr_user_id: int,
        series_id: int,
        seasons: list[int],
        name: str = "",
    ) -> None:
        self.seerr_requests.append(
            {
                "id": len(self.seerr_requests) + 1,
                "requestedBy": {
                    "id": seerr_user_id,
                    "displayName": name or f"user{seerr_user_id}",
                },
                "seasons": [{"seasonNumber": season} for season in seasons],
                # media.seasons deliberately lists every season, to make sure
                # Progressarr uses the request's own seasons instead.
                "media": {
                    "mediaType": "tv",
                    "externalServiceId": series_id,
                    "seasons": [{"seasonNumber": n} for n in range(1, 10)],
                },
            }
        )

    def calls_matching(self, fragment: str) -> int:
        return sum(count for key, count in self.calls.items() if fragment in key)

    # --------------------------------------------------------------- routing

    def handle(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        path = request.url.path

        self.calls[f"{host}{path}"] += 1
        self.requests.append(request)

        failure = self.failures.get(host)

        if failure == "connect":
            raise httpx.ConnectError("Connection refused", request=request)

        if failure == "timeout":
            raise httpx.ReadTimeout("Timed out", request=request)

        if isinstance(failure, int):
            return httpx.Response(failure)

        if host == "radarr.test":
            return self._radarr(request, path)

        if host == "sonarr.test":
            return self._sonarr(request, path)

        if host == "seerr.test":
            return self._seerr(request, path)

        if host == "jellyfin.test":
            return self._jellyfin(request, path)

        return httpx.Response(404)

    @staticmethod
    def _flag(request: httpx.Request, name: str) -> bool:
        value: str = request.url.params.get(name, "")
        return value.lower() == "true"

    def _arr_auth_ok(self, request: httpx.Request, key: str) -> bool:
        api_key: str | None = request.headers.get("X-Api-Key")
        return api_key == key

    def _paged(self, records: list[dict], request: httpx.Request) -> dict:
        page = int(request.url.params.get("page", 1))
        page_size = int(request.url.params.get("pageSize", 10))
        start = (page - 1) * page_size

        return {
            "page": page,
            "pageSize": page_size,
            "totalRecords": len(records),
            "records": records[start : start + page_size],
        }

    def _history(self, records: list[dict], request: httpx.Request) -> list[dict]:
        if self.modern and request.url.params.get("eventType") == "3":
            records = [r for r in records if r["eventType"] == IMPORT_EVENT]

        # Newest first, as requested by Progressarr.
        return sorted(records, key=lambda r: r["date"], reverse=True)

    def _image(self, path: str) -> httpx.Response:
        if path in self.images:
            return httpx.Response(
                200,
                content=self.images[path],
                headers={"Content-Type": "image/jpeg"},
            )

        return httpx.Response(404)

    def _radarr(self, request: httpx.Request, path: str) -> httpx.Response:
        if not self._arr_auth_ok(request, RADARR_KEY):
            return httpx.Response(401)

        if path == "/api/v3/system/status":
            return httpx.Response(200, json={"version": "5.0"})

        if path == "/api/v3/queue":
            records = [dict(r) for r in self.radarr_queue]

            if self.modern and self._flag(request, "includeMovie"):
                for record in records:
                    record["movie"] = self.movies.get(record["movieId"])

            return httpx.Response(200, json=self._paged(records, request))

        if path.startswith("/api/v3/movie/"):
            movie = self.movies.get(int(path.rsplit("/", 1)[1]))
            return httpx.Response(200, json=movie) if movie else httpx.Response(404)

        if path == "/api/v3/history":
            records = [dict(r) for r in self._history(self.radarr_history, request)]

            if self.modern and self._flag(request, "includeMovie"):
                for record in records:
                    record["movie"] = self.movies.get(record["movieId"])

            return httpx.Response(200, json=self._paged(records, request))

        if path.startswith("/api/v3/mediacover/"):
            return self._image(path)

        return httpx.Response(404)

    def _sonarr(self, request: httpx.Request, path: str) -> httpx.Response:
        if not self._arr_auth_ok(request, SONARR_KEY):
            return httpx.Response(401)

        if path == "/api/v3/system/status":
            return httpx.Response(200, json={"version": "4.0"})

        def embed(records: list[dict]) -> list[dict]:
            out = []

            for record in records:
                record = dict(record)

                if self.modern and self._flag(request, "includeSeries"):
                    record["series"] = self.series.get(record["seriesId"])

                if self.modern and self._flag(request, "includeEpisode"):
                    record["episode"] = self.episodes.get(record["episodeId"])

                out.append(record)

            return out

        if path == "/api/v3/queue":
            return httpx.Response(
                200, json=self._paged(embed(self.sonarr_queue), request)
            )

        if path.startswith("/api/v3/series/"):
            series = self.series.get(int(path.rsplit("/", 1)[1]))
            return httpx.Response(200, json=series) if series else httpx.Response(404)

        if path.startswith("/api/v3/episode/"):
            episode = self.episodes.get(int(path.rsplit("/", 1)[1]))
            return httpx.Response(200, json=episode) if episode else httpx.Response(404)

        if path == "/api/v3/history":
            records = embed(self._history(self.sonarr_history, request))
            return httpx.Response(200, json=self._paged(records, request))

        if path.startswith("/api/v3/mediacover/"):
            return self._image(path)

        return httpx.Response(404)

    def _seerr(self, request: httpx.Request, path: str) -> httpx.Response:
        if request.headers.get("X-Api-Key") != SEERR_KEY:
            return httpx.Response(403)

        if path == "/api/v1/status":
            return httpx.Response(200, json={"version": "1.0"})

        if path.startswith("/api/v1/user/jellyfin/"):
            jellyfin_id = path.rsplit("/", 1)[1]
            seerr_id = self.seerr_users.get(jellyfin_id)

            if seerr_id is None:
                return httpx.Response(404)

            return httpx.Response(200, json={"id": seerr_id})

        def page(items: list[dict]) -> httpx.Response:
            take = int(request.url.params.get("take", 10))
            skip = int(request.url.params.get("skip", 0))

            return httpx.Response(
                200,
                json={
                    "pageInfo": {"results": len(items)},
                    "results": items[skip : skip + take],
                },
            )

        if path == "/api/v1/request":
            return page(self.seerr_requests)

        if path.startswith("/api/v1/user/") and path.endswith("/requests"):
            user_id = int(path.split("/")[4])

            return page(
                [r for r in self.seerr_requests if r["requestedBy"]["id"] == user_id]
            )

        return httpx.Response(404)

    def _jellyfin(self, request: httpx.Request, path: str) -> httpx.Response:
        if path == "/System/Info":
            authorization = request.headers.get("Authorization", "")
            header_ok = (
                not self.jellyfin_emby_token_only
                and f'Token="{JELLYFIN_KEY}"' in authorization
            )
            token_ok = header_ok or request.headers.get("X-Emby-Token") == JELLYFIN_KEY

            if not token_ok:
                return httpx.Response(401)

            return httpx.Response(200, json={"ServerName": "Fake Jellyfin"})

        if path == "/Users/AuthenticateByName":
            payload = json.loads(request.content or b"{}")
            user = self.jellyfin_users.get(payload.get("Username", ""))

            if user is None or user.password != payload.get("Pw"):
                return httpx.Response(401)

            return httpx.Response(
                200,
                json={
                    "User": {
                        "Id": user.user_id,
                        "Name": user.name or payload["Username"],
                        "Policy": {"IsAdministrator": user.is_admin},
                    },
                    "AccessToken": "token",
                },
            )

        return httpx.Response(404)
