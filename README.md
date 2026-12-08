# Progressarr

> A unified dashboard for your *Arr media stack.

Progressarr is a lightweight, self-hosted dashboard that brings download activity, history, requests, and media-processing information together in one place.

![Dashboard](docs/images/dashboard.png)

Instead of jumping between multiple applications, Progressarr provides a single visibility layer across your media pipeline.

**Radarr → Download → Import → Jellyfin**

**Sonarr → Download → Import → Jellyfin**

Progressarr is designed to complement the tools that already do the heavy lifting rather than replace them.

---

## Features

- Unified download monitoring
- Download history
- Sonarr history
- Radarr history
- User-scoped requests and downloads
- Download status information
- Media and service metadata
- Search
- Advanced filtering
- Date/time filtering
- Sorting
- Jellyfin integration
- Seerr integration
- Session-based authentication
- Centralised service configuration
- Responsive UI
- Docker-first deployment

---

## Supported Services

| Service | Integration |
|---|---|
| Radarr | Movies, downloads, history, grabs, imports |
| Sonarr | Series, episodes, downloads, history, grabs, imports |
| Seerr | User requests |
| Jellyfin | Media-server information |
| SABnzbd | Download information |

Progressarr is designed so additional services can be integrated without tightly coupling their configuration to the rest of the application.

---

## Screenshots

Screenshots will be added as the UI continues to evolve.

### Dashboard
![Dashboard](docs/images/dashboard_filters.png)

### History
![History](docs/images/history.png)

### Settings
![Settings](docs/images/settings.png)


---

# Getting Started

The recommended way to run Progressarr is with Docker.

### Prerequisites

You will need:

- Docker
- Docker Compose
- A running Radarr instance
- A running Sonarr instance
- A running Seerr instance

Jellyfin is optional.

Progressarr is designed primarily for self-hosted environments.

### Quick Start

Add Progressarr to your existing Docker Compose stack:

```yaml
progressarr:
  image: ghcr.io/edwardemc/progressarr:latest
  container_name: progressarr
  ports:
    - ${VM_IP}:8181:8000
  volumes:
    - ../progressarr/data:/app/data
  networks:
    - media
  restart: unless-stopped
```

Then start the container:

```bash
docker compose up -d progressarr
```

Open Progressarr in your browser and complete the first-time setup.

For the complete installation and configuration guide, see [Getting Started](docs/GETTING_STARTED.md).

---

# First-Time Setup

When Progressarr is first opened, the setup screen guides you through the initial configuration.

The setup process:

1. Connects Progressarr to your Jellyfin server.
2. Creates the default administrator account.

Once setup is complete, configure your Radarr, Sonarr, and Seerr connections through **Settings**.

Users can log in using their existing Jellyfin account credentials. Administrators can additionally log in using the default administrator account created during setup.

---

# Docker Networking

When Progressarr is running on a shared Docker network, services should be configured using their Docker service/container name rather than the host IP address.

For example:

```text
http://jellyfin:8096
```

instead of:

```text
http://192.168.0.1:8096
```

This allows Docker's internal DNS to resolve the service directly over the shared network.

Progressarr and the services it communicates with must share a Docker network for this approach to work.

---

# Dashboard

Progressarr provides a central dashboard for monitoring media activity across the configured services.

The dashboard currently provides:

- Download overview
- Download history
- Sonarr history
- Radarr history
- User-scoped requests
- Download status information
- Media/service metadata
- Search
- Advanced filtering
- Sorting
- Date/time filtering

---

# Download Filtering

The download interface supports filtering across a number of download attributes.

The primary search control is displayed by default, while additional filters can be expanded when required.

Filters can be combined to narrow large download and history datasets.

---

# History

Progressarr processes historical activity from:

- Sonarr
- Radarr

History information can be used to understand what happened to downloads after they were grabbed, including processing and import activity.

History is scoped by user requests, meaning standard users only see relevant historical data while administrators can see all history.

---

# Authentication

Progressarr includes application-level authentication using session-based authentication.

The authentication system supports:

- Administrator sessions
- Standard user sessions
- Secure session cookies
- Protected API endpoints
- Login/logout functionality

Unauthenticated requests to protected endpoints are rejected.

---

# Service Configuration

Service configuration is stored centrally and can be bootstrapped from environment configuration.

Currently supported service configuration includes:

- Radarr
- Sonarr
- Seerr
- Jellyfin

The external media services remain the source of truth for media and download information.

---

# Architecture

Progressarr consists of two primary applications:

```text
┌─────────────────────────────┐
│           Browser           │
│                             │
│       Vue / TypeScript      │
└─────────────┬───────────────┘
              │
              │ HTTP / API
              ▼
┌─────────────────────────────┐
│       FastAPI Backend       │
│                             │
│  ┌───────────────────────┐  │
│  │ Authentication         │  │
│  │ Service Configuration  │  │
│  │ Download Processing    │  │
│  │ History Processing     │  │
│  │ API Routes             │  │
│  └───────────────────────┘  │
└─────────────┬───────────────┘
              │
       ┌──────┼─────────┬──────────┐
       │      │         │          │
       ▼      ▼         ▼          ▼
    Radarr  Sonarr   Jellyfin    Seerr
       │      │
       └──┬───┘
          │
          ▼
       SABnzbd
```

---

# Technology Stack

## Backend

- Python
- FastAPI
- SQLAlchemy
- SQLite
- Pydantic
- Pydantic Settings
- Uvicorn

## Frontend

- Vue 3
- TypeScript
- Vite
- Tailwind CSS
- Pinia
- Vue Router
- Vue I18n

## Deployment

- Docker
- Docker Compose
- Nginx/reverse-proxy compatible

---

# Project Structure

```text
Progressarr/
│
├── backend/
│   ├── app/
│   │   ├── auth/
│   │   ├── clients/
│   │   ├── routers/
│   │   ├── services/
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── db_models.py
│   │   └── main.py
│   │
│   ├── Dockerfile
│   └── ...
│
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── components/
│   │   ├── views/
│   │   ├── router/
│   │   ├── stores/
│   │   └── ...
│   │
│   ├── Dockerfile
│   └── ...
│
├── docker-compose.yml
├── docs/
│   └── GETTING_STARTED.md
└── README.md
```

The exact structure may evolve as the project develops.

---

# Development

## Backend

From the backend directory, install the pinned dependencies (including development tools):

```bash
pip install -r requirements.txt -r requirements-dev.txt
```

Start the API:

```bash
python -m uvicorn app.main:app --reload
```

The `--reload` option automatically reloads the application when Python source files change.

Run the same checks as CI:

```bash
python -m ruff check .
python -m ruff format --check .
python -m mypy app tests
python -m pytest --cov
```

Format the code with `python -m ruff format .`.

### Backend tests

The tests in `backend/tests` never touch the network or your real data. Each test gets its own temporary database, artwork cache and frontend build, and Radarr, Sonarr, Seerr and Jellyfin are replaced by an in-memory fake (`tests/fakes.py`), so the real API clients, services and endpoints run end to end.

- `python -m pytest` runs everything; add `-k <name>` to run a subset.
- `python -m pytest --cov` also reports coverage and fails below 85% (see `.coveragerc`).
- Known bugs are recorded as `xfail(strict=True)` tests. When a fix lands, the test starts passing, pytest reports it as an error, and the marker can be removed.

## Frontend

From the frontend directory, install dependencies exactly as locked:

```bash
npm ci
```

Start the development server:

```bash
npm run dev
```

The frontend development server is provided by Vite.

Run the same checks as CI:

```bash
npm run lint
npm run format:check
npm run test:coverage
npm run build
```

`npm run build` type checks the app and the tests with `vue-tsc` before building. Format the code with `npm run format`.

### Frontend tests

The tests in `frontend/tests` use [Vitest](https://vitest.dev) and Vue Test Utils in a simulated browser (jsdom). `fetch` is replaced per test by `mockFetch()` from `tests/helpers.ts`, so no backend is needed.

- `npm test` runs the suite once; `npm run test:watch` re-runs it as files change.
- `npm run test:coverage` also writes an HTML report to `frontend/coverage/` and fails if coverage drops below the thresholds in `vitest.config.ts`.
- Known bugs are recorded as `it.fails(...)` tests, which start failing once the bug is fixed.

---

# Dependencies

All dependencies are pinned to exact versions so builds are reproducible.

**Backend:** edit `backend/requirements.in` (runtime) or `backend/requirements-dev.in` (tooling), then regenerate the pinned files with [uv](https://docs.astral.sh/uv/):

```bash
cd backend
uv pip compile requirements.in -o requirements.txt --universal --python-version 3.13
uv pip compile requirements-dev.in -o requirements-dev.txt --universal --python-version 3.13
```

Never edit `requirements.txt` or `requirements-dev.txt` by hand.

**Frontend:** `package-lock.json` pins every package. Use `npm install <package>` to add or change a dependency and commit the updated lock file.

Dependabot opens grouped pull requests each week for Python, npm, GitHub Actions and Docker base image updates. CI runs on each one before it is merged.

---

# Releasing

Releases are created manually:

1. Make sure everything to be released is merged into `main` and CI is passing.
2. In GitHub, open **Actions → Release → Run workflow**.
3. Choose the version bump (`patch`, `minor` or `major`) and run it from `main`.

The workflow runs the full CI, then publishes the Docker image to GHCR (tagged with the version and `latest`), tags the commit (for example `v0.2.0`) and creates a GitHub release with generated notes.

Pushing to `main` only runs CI; it never publishes a release.

---

# Docker Development

The recommended development environment is Docker Compose when working with the complete Progressarr/media stack.

Build the containers:

```bash
docker compose build
```

Start them:

```bash
docker compose up -d
```

Follow logs:

```bash
docker compose logs -f
```

Rebuild a specific service:

```bash
docker compose build backend
docker compose up -d backend
```

Stop the stack:

```bash
docker compose down
```

---

# Troubleshooting

## Progressarr cannot connect to Radarr or Sonarr

First check that the services are running:

```bash
docker compose ps
```

Then check the Docker networks:

```bash
docker network ls
```

If Progressarr and the *Arr services are running in different Docker networks, they may not be able to communicate using their service names.

Make sure the relevant containers share a Docker network.

## API returns `401 Unauthorized`

A `401` response generally means the request is not authenticated or a configured service API key is invalid.

Check:

1. The Progressarr session is valid.
2. The relevant service is reachable.
3. The configured API key is correct.
4. The service URL is correct.

## Configuration changes are not appearing

Progressarr bootstraps configuration during startup.

After changing environment variables, restart the application:

```bash
docker compose restart backend
```

If the application already has configuration stored in the database, existing configuration may take precedence over newly supplied environment variables.

## Database schema changes

When database models change during development, the local database may no longer match the current SQLAlchemy models.

For development environments where the database can safely be recreated:

```bash
docker compose down -v
docker compose up -d
```

**Warning:** Removing volumes deletes data stored in those volumes.

Do not use this command against a production database unless you intentionally want to destroy the stored data.

---

# Security

Progressarr is intended primarily for trusted/self-hosted environments.

When exposing Progressarr outside the local network:

- Use HTTPS, and set `SESSION_COOKIE_SECURE=true`.
- Protect the application behind a suitable reverse proxy where appropriate.
- Do not commit API keys to source control.
- Do not expose `.env` files.
- Use strong authentication credentials.
- Restrict access using your network or VPN infrastructure where possible.

API keys for Radarr, Sonarr, and Jellyfin should be treated as secrets.

---

# Roadmap

Progressarr is actively being developed.

Potential future improvements include:

- Additional *Arr integrations
- Improved download status tracking
- More detailed media statistics
- Enhanced history analysis
- Dashboard statistics
- More advanced filtering
- Improved caching
- Background synchronization
- Improved mobile UI
- More granular user permissions
- Additional authentication options
- Expanded Jellyfin integration
- Improved performance for very large histories

---

# Contributing

Contributions, bug reports, and feature suggestions are welcome.

Before submitting a pull request:

1. Keep changes focused.
2. Follow the existing project structure.
3. Keep backend and frontend responsibilities separated.
4. Avoid introducing unnecessary dependencies.
5. Run the backend and frontend checks listed under [Development](#development); CI runs the same checks on every pull request.
6. Update documentation when behaviour changes.

---

# License

Progressarr is licensed under the [MIT License](LICENSE).

---

## About Progressarr

Progressarr is designed to sit alongside an existing self-hosted media stack and provide a single, clean interface for understanding what is happening across the download and media-processing pipeline.

Instead of replacing the tools that already do the heavy lifting, Progressarr brings their information together into one dashboard.

**Radarr → Download → Import → Jellyfin**

**Sonarr → Download → Import → Jellyfin**

Progressarr provides the visibility layer across that workflow.
