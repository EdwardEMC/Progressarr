"""Turning Seerr requests into lookups of who requested what."""

import asyncio

from app.services.request_service import RequestService


class StubSeerr:
    def __init__(self, requests: list[dict]) -> None:
        self.requests = requests
        self.user_calls: list[int] = []

    async def get_requests(self) -> list[dict]:
        return self.requests

    async def get_requests_by_user(self, user_id: int) -> list[dict]:
        self.user_calls.append(user_id)

        return [r for r in self.requests if r["requestedBy"]["id"] == user_id]


def movie(request_id: int, user: int, movie_id: int) -> dict:
    return {
        "id": request_id,
        "requestedBy": {"id": user, "displayName": f"user{user}"},
        "media": {"mediaType": "movie", "externalServiceId": movie_id},
    }


def show(request_id: int, user: int, series_id: int, seasons: list[int]) -> dict:
    return {
        "id": request_id,
        "requestedBy": {"id": user, "displayName": f"user{user}"},
        "seasons": [{"seasonNumber": s} for s in seasons],
        "media": {
            "mediaType": "tv",
            "externalServiceId": series_id,
            # Every season Seerr knows about, requested or not.
            "seasons": [{"seasonNumber": s} for s in range(1, 6)],
        },
    }


def service(requests: list[dict]) -> RequestService:
    return RequestService(seerr=StubSeerr(requests))  # type: ignore[arg-type]


def test_lookup_keys_movies_and_requested_seasons() -> None:
    lookup = asyncio.run(
        service([movie(1, 7, 100), show(2, 7, 200, [1, 3])]).get_requested_media_lookup(
            7
        )
    )

    assert lookup == {
        ("movie", 100, None): {"id": 7, "username": "user7"},
        ("tv", 200, 1): {"id": 7, "username": "user7"},
        ("tv", 200, 3): {"id": 7, "username": "user7"},
    }


def test_all_requests_lookup_labels_each_requester() -> None:
    lookup = asyncio.run(
        service(
            [movie(1, 7, 100), movie(2, 8, 101), show(3, 8, 200, [2])]
        ).get_all_requested_media_lookup()
    )

    assert lookup[("movie", 100, None)]["username"] == "user7"
    assert lookup[("movie", 101, None)]["username"] == "user8"
    assert lookup[("tv", 200, 2)]["id"] == 8


def test_unusable_requests_are_skipped() -> None:
    requests = [
        {"id": 1, "requestedBy": {"id": 7}},  # no media
        {"id": 2, "requestedBy": {"id": 7}, "media": None},
        {
            "id": 3,
            "requestedBy": {"id": 7},
            "media": {"mediaType": "music", "externalServiceId": 1},
        },
        # Not yet sent to Radarr/Sonarr, so there's no id to match on.
        {
            "id": 4,
            "requestedBy": {"id": 7},
            "media": {"mediaType": "movie", "externalServiceId": None},
        },
        movie(5, 7, 100),
    ]

    lookup = asyncio.run(service(requests).get_requested_media_lookup(7))

    assert list(lookup) == [("movie", 100, None)]


def test_tv_request_without_seasons_matches_nothing() -> None:
    request = show(1, 7, 200, [])

    lookup = asyncio.run(service([request]).get_requested_media_lookup(7))

    assert lookup == {}


def test_missing_requester_is_tolerated() -> None:
    request = movie(1, 7, 100)
    lookup = asyncio.run(
        service([{**request, "requestedBy": None}]).get_all_requested_media_lookup()
    )

    assert lookup == {("movie", 100, None): {"id": None, "username": None}}


def test_get_requester_for_media() -> None:
    svc = service([movie(1, 7, 100), show(2, 7, 200, [2])])

    def find(media_type: str, item_id: int, season: int | None = None) -> dict | None:
        return asyncio.run(svc.get_requester_for_media(7, media_type, item_id, season))

    found_movie = find("movie", 100)
    assert found_movie is not None
    assert found_movie["request_id"] == 1

    found_show = find("tv", 200, 2)
    assert found_show is not None
    assert found_show["request_id"] == 2

    assert find("tv", 200, 1) is None
    assert find("movie", 999) is None
    assert find("tv", 100, None) is None


def test_user_requests_passthrough() -> None:
    stub = StubSeerr([movie(1, 7, 100), movie(2, 8, 101)])
    svc = RequestService(seerr=stub)  # type: ignore[arg-type]

    requests = asyncio.run(svc.get_user_requests(8))

    assert [r["id"] for r in requests] == [2]
    assert stub.user_calls == [8]
