# Use Cases — Helmet Consortium Library System

These use cases cover the `loc.gov`-inspired discovery experience and all core **Helmet Consortium** procurement requirements (`TED 896961-2026` / `Hilma 2026-201805`): multi-city catalog discovery, patron & circulation rules, magazines/serials, acquisitions, Sierra ILS migration, and SaaS/on-premise operational boundaries.

---

## UC-01: loc.gov-Style Scoped & Faceted Search with JSON/YAML Parity
- **Category:** Happy Path & API Contract
- **Preconditions:** Catalog contains titles and items across Helsinki, Espoo, Vantaa, and Kauniainen in multiple `LOC_FORMAT_SCOPES`.
- **Steps:**
  1. Call `GET /search/?q=Helsinki&in=everything&fa=city:Helsinki|language:en&fo=json`.
  2. Call `GET /books/?q=Oodi&fo=yaml`.
  3. Call `GET /search/?q=Oodi&at=results.0.title`.
- **Expected Outcome:**
  - Step 1 returns matching records, computed facet buckets (`format`, `language`, `city`, `subject`), and pagination metadata.
  - Step 2 returns valid YAML (`application/yaml`) scoped strictly to `books`.
  - Step 3 returns only the pruned `title` string via the `at=` selector.
- **Acceptance Criteria:**
  - All 16 `loc.gov` format scopes are recognized; invalid `fo=` or malformed `fa=` returns HTTP `400`.

## UC-02: Digital Collections & IIIF Presentation Manifest Retrieval
- **Category:** Happy Path
- **Preconditions:** Curated collections and digitized items exist in the catalog.
- **Steps:**
  1. Call `GET /collections/?fo=json`.
  2. Call `GET /item/1/?fo=json`.
  3. Call `GET /iiif/b100001/manifest.json`.
- **Expected Outcome:**
  - Collection list returns item counts and curator municipality.
  - Item detail returns bibliographic metadata, branch holdings, and active hold count.
  - IIIF endpoint returns an IIIF Presentation v3-compatible JSON manifest.
- **Acceptance Criteria:**
  - Missing item or manifest ID returns HTTP `404` with structured JSON error.

## UC-03: Consortium Loan Checkout, Renewal Blocking & Inter-City Return Routing
- **Category:** Happy Path & Edge Case
- **Preconditions:** Active Helmet patrons and an available circulating item exist (`HEL-000101` at `HEL-OODI`).
- **Steps:**
  1. Patron A (`HELMET-1001`) checks out `HEL-000101` at `HEL-OODI`.
  2. Patron A renews the loan while no reservation exists.
  3. Patron B (`HELMET-1002`) places a reservation on the title for pickup at `ESP-OMENA`.
  4. Patron A attempts to renew the loan again.
  5. Patron A returns `HEL-000101` at `HEL-PASILA`.
- **Expected Outcome:**
  - Initial checkout sets item status to `on_loan` and due date to +28 days.
  - First renewal increments `renewal_count` to `1`.
  - Second renewal is rejected (`409 Conflict`) because Patron B has an active queued reservation.
  - Return closes the loan and automatically assigns `HEL-000101` to Patron B's reservation with status `in_transit` (since `HEL-PASILA` != `ESP-OMENA`).
- **Acceptance Criteria:**
  - Returning at the pickup branch (`ESP-OMENA`) sets item status directly to `reserved_for_pickup` and reservation status to `ready_for_pickup`.

## UC-04: Circulation Boundary & Patron Status Enforcement
- **Category:** Error Handling & Security/Boundary Conditions
- **Preconditions:** A reference-only item (`HEL-000301`) and a patron record exist.
- **Steps:**
  1. Attempt to check out reference-only item `HEL-000301`.
  2. Update patron status to `blocked` and attempt checkout of an available item or placing a reservation.
  3. Attempt to register a patron without GDPR consent (`gdpr_consent=false`) or outside Helmet municipalities (`Tampere`).
- **Expected Outcome:**
  - Reference-only checkout fails with `ConflictError` (`409`).
  - Blocked patron cannot borrow or place holds (`409`).
  - Missing GDPR consent or non-Helmet municipality fails validation (`400`).
- **Acceptance Criteria:**
  - No partial database writes occur on rejected operations.

## UC-05: Magazine & Serial Issue Check-In and Loan Period Rules
- **Category:** Happy Path & Edge Case
- **Preconditions:** A periodical title (`format_scope="periodicals"`) exists in the catalog.
- **Steps:**
  1. Check in a new magazine issue (`Vol. 43`, `No. 1`) at `KAU-MAIN`.
  2. Attempt duplicate check-in of the exact same volume/issue at `KAU-MAIN`.
  3. Check out a loanable periodical item (`KAU-000401`) and inspect its due date.
- **Expected Outcome:**
  - First check-in succeeds and appears in `GET /api/serials`.
  - Duplicate check-in fails with `400` validation error.
  - Periodical checkout applies the shorter 14-day magazine loan window (`magazine_loan_days=14`).
- **Acceptance Criteria:**
  - Periodical due date is strictly shorter than standard 28-day book loans.

## UC-06: Acquisitions Order Encumbrance, Budget Guardrail & Catalog Receiving
- **Category:** Happy Path & Boundary Condition
- **Preconditions:** Vendor (`Kirjavälitys Oy`) and municipal budget fund (`HEL-2026-GEN`) exist.
- **Steps:**
  1. Create a purchase order exceeding remaining fund balance.
  2. Create a valid purchase order for 2 copies at 45.00 EUR each (`90.00 EUR` total).
  3. Receive the purchase order via `POST /api/acquisitions/orders/<id>/receive`.
- **Expected Outcome:**
  - Over-budget PO is rejected (`409 Conflict`) without altering `spent_eur`.
  - Valid PO deducts `90.00 EUR` from fund remaining balance.
  - Receiving transitions PO to `received` and automatically creates the new title and 2 barcode-tracked items in the catalog.
- **Acceptance Criteria:**
  - Newly received items are immediately searchable via `/search/`.

## UC-07: Sierra ILS Data Migration (Dry-Run Validation, Idempotent Import & Error Rejection)
- **Category:** Happy Path, Edge Case & Error Handling
- **Preconditions:** Legacy Sierra export payload containing `bibs`, `items`, and `patrons`.
- **Steps:**
  1. Submit a Sierra payload containing an invalid municipality (`Oulu`) with `dry_run=true`.
  2. Submit a valid Sierra payload with `dry_run=true`.
  3. Submit the same valid payload with `dry_run=false`.
  4. Re-submit the same payload a second time with `dry_run=false`.
- **Expected Outcome:**
  - Invalid payload reports `status="failed"` with line-level errors and writes zero records.
  - Valid dry-run reports `status="validated"` and writes zero records.
  - Live run imports all bibs, patrons, and items and records an audit entry in `migration_runs`.
  - Re-run is idempotent: `*_imported == 0` and `*_skipped_existing` matches existing counts.
- **Acceptance Criteria:**
  - Audit log persists every migration run (`GET /api/migration/runs`).

## UC-08: SaaS Cloud vs. On-Premise Deployment Configuration & HTTP Readiness
- **Category:** Operational & Security Boundary
- **Preconditions:** Application configured via `HELMET_DEPLOY_MODE`.
- **Steps:**
  1. Start/configure app in `on-premise` mode with an isolated temp DB path.
  2. Probe `GET /healthz` and `GET /readyz`.
  3. Attempt to load configuration with an invalid `HELMET_DEPLOY_MODE=invalid` or invalid `HELMET_PORT`.
- **Expected Outcome:**
  - `/healthz` and `/readyz` return HTTP `200` with `deploy_mode="on-premise"` and `database_ok=true`.
  - Invalid deployment mode or port raises `ValueError` immediately at startup (fail-closed).
- **Acceptance Criteria:**
  - Live HTTP server serves UI (`GET /`), static CSS/JS, and JSON/YAML APIs over TCP without external dependencies.
## UC-09: Helmet Finna Fielded Search, Year Interval, Online Filter, Sort, Browse & RSS
- **Category:** Happy Path & Boundary Condition
- **Preconditions:** Catalog contains items across multiple publication years, digital availability states, and branches.
- **Steps:**
  1. Query `GET /search/?q=Linna&type=author&sort=year_desc`.
  2. Query `GET /search/?year_from=1930&year_to=1960&online_only=1`.
  3. Query `GET /search/?q=Oodi&fo=rss` and `GET /api/browse?by=genre`.
  4. Query `GET /search/?year_from=2025&year_to=1990` (invalid interval).
- **Expected Outcome:**
  - Author search returns matching titles; year-interval + online filter constrains to digitized items within `[1930, 1960]`.
  - RSS returns valid `application/rss+xml` `<rss version="2.0">` feed; browse returns genre counts.
  - Inverted year interval fails cleanly with HTTP `400`.

## UC-10: Library Card + PIN Login, Reading Lists, Saved Searches & Item Feedback
- **Category:** Happy Path & Security Boundary
- **Preconditions:** Patron `HELMET-1001` exists with hashed PIN `1234`.
- **Steps:**
  1. Attempt login via `POST /api/auth/login` with wrong PIN `9999`.
  2. Login with `HELMET-1001` and PIN `1234`.
  3. Save a title to reading list (`POST /api/lists`) and save a search (`POST /api/saved-searches`).
  4. Submit a 5-star rating and comment (`POST /api/items/1/feedback`) and verify `/item/1/` includes MARC21, BibTeX/RIS citations, and updated average rating.
- **Expected Outcome:**
  - Wrong PIN returns `409`; valid login returns sanitized patron object (never exposing `pin_hash`) plus loans, holds, reading lists, and saved searches.
  - Item detail returns updated `rating_count`, `average_rating`, `marc21`, and `citations`.

## UC-11: Branch Open/Closed Status, Events Filtering & Customer Acquisition Request
- **Category:** Happy Path & Error Handling
- **Preconditions:** Seeded Helmet branches and events exist.
- **Steps:**
  1. Fetch `GET /api/branches` and verify `is_open_now` boolean is present per branch.
  2. Fetch `GET /api/events?category=Music`.
  3. Submit a customer acquisition request (`POST /api/acquisitions/requests`).
- **Expected Outcome:**
  - All 7 branches expose live `is_open_now`; event filter returns only matching category; acquisition request persists with `status="submitted"`.

## UC-12: Finna Open API v1 Parity (/api/v1/search, /record, ?openapi) & Live Import
- **Category:** Happy Path & Security Boundary
- **Preconditions:** Local catalog seeded; Finna API v1 service active.
- **Steps:**
  1. Request `GET /api/v1/?openapi` and `GET /api/v1/search` with `filter[]`, `facet[]`, `field[]`, `limit=0`, `-format` negation, `search_daterange_mv`, and `callback=`.
  2. Request `GET /api/v1/search?callback=alert(1)//` (invalid JSONP identifier).
  3. Request `GET /api/v1/record?id[]=helmet.b100001&id[]=helmet.b100003`.
  4. Import a Finna API v1 record (`POST /api/finna/import`) twice.
- **Expected Outcome:**
  - Valid queries return Finna-compliant `status: "OK"`, `resultCount`, `records`, and `facets` with CORS enabled.
  - Unsafe JSONP callbacks are rejected with HTTP `400`.
  - Finna record import creates the title + branch-mapped item idempotently.
