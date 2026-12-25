# Helmet Consortium Library System (loc.gov + Helmet Finna Discovery & Modern ILS)

Modern, zero-dependency Python 3 library platform designed for the **Helmet Consortium** (**Helsinki, Espoo, Vantaa, and Kauniainen** — TED Notice `896961-2026` / Hilma `2026-201805`, Internal ID `537801 HEL 2024-013929`), migrating from **Sierra ILS** and combining **Library of Congress (`loc.gov`)** open-data discovery with **Helmet Finna (`helmet.finna.fi`)** patron & catalog workflows.

## Feature Mapping: `loc.gov` + `helmet.finna.fi` + Helmet Consortium ILS

| Feature Area | `loc.gov` / `helmet.finna.fi` Inspiration | Helmet Consortium Implementation |
| --- | --- | --- |
| Scoped & Fielded Search | 16 `loc.gov` format scopes + Finna `All fields / Title / Author / Subject / ISBN` + Boolean `AND/OR/NOT` + year range | `/search/?q=...&in=<scope>&type=<field>&match_mode=<and\|or\|not>&year_from=...&year_to=...&online_only=1` |
| Faceted Filtering & Browse | `fa=` pipe facets + Finna `Library / Branch / Department / Genre / Language` + `/Browse/Home` | `fa=format:books\|city:Helsinki\|language:fi` + `/api/browse?by=author\|topic\|genre\|city` |
| Open Data API & Feeds | `?fo=json`, `?fo=yaml`, `at=` pruning + Finna REST API v1 (`api.finna.fi`) | `/search/` (`json`, `yaml`, `rss`), `/api/v1/search`, `/api/v1/record`, `/api/v1/?openapi`, plus live `api.finna.fi` search & import (`/api/finna/live-search`, `/api/finna/import`) |
| Digital Collections & IIIF | Curated collections & IIIF manifests | `/collections/` and `/iiif/<id>/manifest.json` |
| Patron Account & Lists | Finna `Library Card + PIN` login, `Save to List`, `Saved Searches`, 5-star ratings & comments | `/api/auth/login` (PBKDF2 PIN), `/api/lists`, `/api/saved-searches`, `/api/items/<id>/feedback` |
| Multilingual & Services | `EN / FI / SV` UI switcher, live Open/Closed branches, Events, Ask a Librarian, Acquisition Requests | `EN/FI/SV` switcher, `/api/branches` (`is_open_now`), `/api/events`, `/api/tickets`, `/api/acquisitions/requests` |
| Consortium Circulation | — | Patrons, Loans, Renewals (hold-aware), Returns, FIFO inter-city Holds |
| Material & Acquisitions | — | Titles, barcode items, Magazines/Serials check-in, Vendors, Funds, PO receiving |
| Sierra ILS Migration | — | `/api/migration/sierra` with dry-run validation, idempotent upserts & audit log |
| Cloud SaaS & On-Premise | — | `HELMET_DEPLOY_MODE=saas\|on-premise`, `/healthz`, `/readyz`, Docker profiles |

## Project Structure

- `helmet_ils/` — Core package (`config.py`, `models.py`, `database.py`, `server.py`)
- `helmet_ils/services/` — `discovery.py`, `catalog.py`, `circulation.py`, `acquisitions.py`, `migration.py`, `patron_services.py`
- `helmet_ils/web/` — Web portal (`templates/index.html`, `static/styles.css`, `static/app.js`)
- `deploy/` — SaaS and on-premise `.env` templates
- `Dockerfile` & `docker-compose.yml` — Containerized `saas` and `on-premise` deployment profiles
- `USE_CASES.md` — Detailed `UC-01`..`UC-08` specifications
- `tests/` — Automated unit and live-HTTP tests mapped to `UC-01`..`UC-08`

## Running Locally

```bash
python -m helmet_ils.server
```

Open `http://127.0.0.1:8080/` in your browser.

### On-Premise vs. SaaS Mode

```bash
# On-Premise
set HELMET_DEPLOY_MODE=on-premise
set HELMET_DB_PATH=./onprem.db
python -m helmet_ils.server
```

Or via Docker Compose:

```bash
docker compose --profile saas up --build
docker compose --profile on-premise up --build
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```
