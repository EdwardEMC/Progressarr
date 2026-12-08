import asyncio
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main


def test_index_served_at_root(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.text == "<html>INDEX</html>"


def test_static_assets_served(client: TestClient) -> None:
    response = client.get("/assets/app.js")

    assert response.status_code == 200
    assert response.text == "console.log('app')"


@pytest.mark.parametrize("path", ["/history", "/settings/radarr", "/missing.png"])
def test_spa_routes_fall_back_to_index(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 200
    assert response.text == "<html>INDEX</html>"


def test_frontend_is_public(client: TestClient) -> None:
    # The SPA itself needs no session; the API calls it makes do.
    client.cookies.clear()

    assert client.get("/login").status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "../data/secret.txt",
        "../../data/secret.txt",
        "assets/../../../data/secret.txt",
        "..%2f..%2fdata%2fsecret.txt",
    ],
)
def test_path_traversal_never_leaves_build(
    isolated_environment: Path,
    path: str,
) -> None:
    # Call the route function directly: HTTP clients normalise "../"
    # before a request is ever sent, so this is the only reliable way to
    # hand the handler a raw traversal path.
    response = asyncio.run(main.serve_frontend(path))

    assert Path(response.path).resolve() == (
        isolated_environment / "frontend" / "dist" / "index.html"
    )


@pytest.mark.parametrize(
    "path",
    ["/..%2f..%2fdata%2fsecret.txt", "/%2e%2e/%2e%2e/data/secret.txt"],
)
def test_encoded_traversal_over_http(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert "TOP SECRET" not in response.text


def test_absolute_path_is_not_served(isolated_environment: Path) -> None:
    secret = isolated_environment / "data" / "secret.txt"

    response = asyncio.run(main.serve_frontend(str(secret)))

    assert Path(response.path).name == "index.html"


def test_missing_build_is_404(
    isolated_environment: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, "FRONTEND_DIST_DIR", isolated_environment / "nope")

    with pytest.raises(HTTPException) as error:
        asyncio.run(main.serve_frontend("anything"))

    assert error.value.status_code == 404


def test_unknown_api_paths_fall_back_to_index(client: TestClient) -> None:
    # Unknown /api/... GETs currently fall through to the SPA too; make sure
    # that at least never exposes anything other than index.html.
    response = client.get("/api/does-not-exist")

    assert response.text == "<html>INDEX</html>"
