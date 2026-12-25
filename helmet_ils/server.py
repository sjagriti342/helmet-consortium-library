"""HTTP server and routing layer for the Helmet Consortium Library System."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from helmet_ils.config import AppConfig
from helmet_ils.database import Database
from helmet_ils.models import (
    ConflictError,
    LOC_FORMAT_SCOPES,
    NotFoundError,
    ValidationError,
)
from helmet_ils.services.acquisitions import AcquisitionsService
from helmet_ils.services.catalog import CatalogService
from helmet_ils.services.circulation import CirculationService
from helmet_ils.services.discovery import (
    DiscoveryService,
    TRENDING_SEARCHES,
    format_api_payload,
)
from helmet_ils.services.finna_api import FinnaApiService, format_finna_json_response
from helmet_ils.services.migration import SierraMigrationService
from helmet_ils.services.patron_services import PatronServices


WEB_DIR = Path(__file__).resolve().parent / "web"


class HelmetApplication:
    """Composable application core bundling database, services, and HTTP dispatch."""

    def __init__(self, config: AppConfig | None = None, *, seed_demo: bool = True) -> None:
        self.config = config or AppConfig.from_env()
        self.db = Database(self.config.db_path)
        if seed_demo:
            self.db.seed_demo_data()

        self.discovery = DiscoveryService(self.db)
        self.catalog = CatalogService(self.db)
        self.circulation = CirculationService(self.db, self.config)
        self.acquisitions = AcquisitionsService(self.db, self.catalog)
        self.migration = SierraMigrationService(self.db)
        self.patron_services = PatronServices(self.db, self.config)
        self.finna_api = FinnaApiService(self.db, self.discovery, self.catalog)

    def handle_request(
        self, method: str, target: str, body: bytes = b""
    ) -> tuple[int, str, bytes]:
        """Dispatch an HTTP request and return (status_code, content_type, body_bytes)."""
        parsed = urlparse(target)
        path = parsed.path or "/"
        qs = parse_qs(parsed.query, keep_blank_values=True)

        def q_one(name: str, default: str = "") -> str:
            vals = qs.get(name)
            return vals[0] if vals else default

        try:
            # Health & Deployment readiness endpoints
            if method == "GET" and path in {"/healthz", "/readyz"}:
                snap = asdict(self.patron_services.health_snapshot())
                snap["procurement_ref"] = self.config.procurement_ref
                return self._json_response(HTTPStatus.OK, snap)

            # Static UI assets
            if method == "GET" and path == "/":
                html = (WEB_DIR / "templates" / "index.html").read_text(encoding="utf-8")
                return HTTPStatus.OK, "text/html; charset=utf-8", html.encode("utf-8")
            if method == "GET" and path == "/static/styles.css":
                css = (WEB_DIR / "static" / "styles.css").read_text(encoding="utf-8")
                return HTTPStatus.OK, "text/css; charset=utf-8", css.encode("utf-8")
            if method == "GET" and path == "/static/app.js":
                js = (WEB_DIR / "static" / "app.js").read_text(encoding="utf-8")
                return HTTPStatus.OK, "application/javascript; charset=utf-8", js.encode("utf-8")

            # loc.gov + Helmet Finna discovery & JSON/YAML/RSS API endpoints
            if method == "GET" and path in {"/search/", "/search", "/api/search"}:
                scope = q_one("in") or q_one("scope") or "everything"
                yf = int(q_one("year_from")) if q_one("year_from") else None
                yt = int(q_one("year_to")) if q_one("year_to") else None
                online_only = q_one("online_only", "").lower() in {"1", "true", "yes"}
                payload = self.discovery.search(
                    query=q_one("q") or q_one("lookfor"),
                    format_scope=scope,
                    fa_param=q_one("fa") or None,
                    search_type=q_one("type", "allfields") or "allfields",
                    match_mode=q_one("match_mode", "and") or "and",
                    sort=q_one("sort", "relevance") or "relevance",
                    year_from=yf,
                    year_to=yt,
                    online_only=online_only,
                    page=int(q_one("page", "1") or "1"),
                    per_page=int(q_one("per_page", "20") or "20"),
                )
                payload["trending_searches"] = list(TRENDING_SEARCHES)
                payload["format_scopes"] = LOC_FORMAT_SCOPES
                return self._formatted_response(payload, q_one("fo", "json"), q_one("at") or None)

            if method == "GET" and path == "/api/browse":
                by = q_one("by", "topic") or "topic"
                return self._json_response(HTTPStatus.OK, self.discovery.browse_index(by))

            # Format-scoped endpoints like /books/, /periodicals/, /maps/, /audio/
            stripped = path.strip("/")
            if method == "GET" and stripped in LOC_FORMAT_SCOPES and stripped != "everything":
                payload = self.discovery.search(
                    query=q_one("q"),
                    format_scope=stripped,
                    fa_param=q_one("fa") or None,
                    page=int(q_one("page", "1") or "1"),
                    per_page=int(q_one("per_page", "20") or "20"),
                )
                return self._formatted_response(payload, q_one("fo", "json"), q_one("at") or None)

            if method == "GET" and path in {"/collections/", "/collections", "/api/collections"}:
                payload = {"collections": self.discovery.list_collections()}
                return self._formatted_response(payload, q_one("fo", "json"), q_one("at") or None)

            item_match = re.fullmatch(r"/(?:api/)?item/(\d+)/?", path)
            if method == "GET" and item_match:
                detail = self.discovery.get_item_detail(int(item_match.group(1)))
                return self._formatted_response(detail, q_one("fo", "json"), q_one("at") or None)

            iiif_match = re.fullmatch(r"/iiif/([^/]+)/manifest\.json", path)
            if method == "GET" and iiif_match:
                manifest = self.discovery.get_iiif_manifest(iiif_match.group(1))
                return self._json_response(HTTPStatus.OK, manifest)

            # Catalog & Serials
            if method == "POST" and path == "/api/titles":
                data = self._parse_json_body(body)
                created = self.catalog.create_title(**data)
                return self._json_response(HTTPStatus.CREATED, created)

            if method == "POST" and path == "/api/items":
                data = self._parse_json_body(body)
                created = self.catalog.add_item(**data)
                return self._json_response(HTTPStatus.CREATED, created)

            if method == "GET" and path == "/api/serials":
                tid = int(q_one("title_id")) if q_one("title_id") else None
                return self._json_response(HTTPStatus.OK, {"serial_issues": self.catalog.list_serial_issues(tid)})

            if method == "POST" and path == "/api/serials/checkin":
                data = self._parse_json_body(body)
                created = self.catalog.check_in_serial_issue(**data)
                return self._json_response(HTTPStatus.CREATED, created)

            # Patrons & Circulation
            if method == "GET" and path == "/api/patrons":
                return self._json_response(HTTPStatus.OK, {"patrons": self.circulation.list_patrons()})

            if method == "POST" and path == "/api/patrons":
                data = self._parse_json_body(body)
                created = self.circulation.register_patron(**data)
                return self._json_response(HTTPStatus.CREATED, created)

            if method == "GET" and path == "/api/loans":
                return self._json_response(HTTPStatus.OK, {"loans": self.circulation.list_active_loans()})

            if method == "POST" and path == "/api/loans/checkout":
                data = self._parse_json_body(body)
                loan = self.circulation.checkout_item(
                    barcode=data.get("barcode", ""),
                    card_number=data.get("card_number", ""),
                    branch_code=data.get("branch_code", ""),
                )
                return self._json_response(HTTPStatus.CREATED, loan)

            renew_match = re.fullmatch(r"/api/loans/(\d+)/renew", path)
            if method == "POST" and renew_match:
                loan = self.circulation.renew_loan(int(renew_match.group(1)))
                return self._json_response(HTTPStatus.OK, loan)

            if method == "POST" and path == "/api/loans/return":
                data = self._parse_json_body(body)
                result = self.circulation.return_item(
                    barcode=data.get("barcode", ""),
                    return_branch=data.get("return_branch", ""),
                )
                return self._json_response(HTTPStatus.OK, result)

            if method == "GET" and path == "/api/reservations":
                return self._json_response(
                    HTTPStatus.OK, {"reservations": self.circulation.list_reservations()}
                )

            if method == "POST" and path == "/api/reservations":
                data = self._parse_json_body(body)
                res = self.circulation.create_reservation(
                    title_id=int(data["title_id"]),
                    card_number=data.get("card_number", ""),
                    pickup_branch=data.get("pickup_branch", ""),
                )
                return self._json_response(HTTPStatus.CREATED, res)

            cancel_match = re.fullmatch(r"/api/reservations/(\d+)/cancel", path)
            if method == "POST" and cancel_match:
                res = self.circulation.cancel_reservation(int(cancel_match.group(1)))
                return self._json_response(HTTPStatus.OK, res)

            # Acquisitions
            if method == "GET" and path == "/api/acquisitions":
                return self._json_response(HTTPStatus.OK, self.acquisitions.list_overview())

            if method == "POST" and path == "/api/acquisitions/orders":
                data = self._parse_json_body(body)
                po = self.acquisitions.create_purchase_order(
                    po_number=data.get("po_number", ""),
                    vendor_id=int(data["vendor_id"]),
                    fund_id=int(data["fund_id"]),
                    lines=data.get("lines", []),
                )
                return self._json_response(HTTPStatus.CREATED, po)

            receive_match = re.fullmatch(r"/api/acquisitions/orders/(\d+)/receive", path)
            if method == "POST" and receive_match:
                po = self.acquisitions.receive_purchase_order(int(receive_match.group(1)))
                return self._json_response(HTTPStatus.OK, po)

            # Sierra ILS Migration
            if method == "GET" and path == "/api/migration/runs":
                return self._json_response(
                    HTTPStatus.OK, {"runs": self.migration.list_migration_runs()}
                )

            if method == "POST" and path == "/api/migration/sierra":
                data = self._parse_json_body(body)
                dry_run = bool(data.pop("dry_run", False))
                report = self.migration.migrate_sierra_export(data, dry_run=dry_run)
                status = HTTPStatus.OK if report["status"] != "failed" else HTTPStatus.BAD_REQUEST
                return self._json_response(status, report)

            # Patron Services & Consortium Metadata
            if method == "GET" and path == "/api/branches":
                return self._json_response(
                    HTTPStatus.OK, {"branches": self.patron_services.list_branches()}
                )

            if method == "GET" and path == "/api/notices":
                return self._json_response(
                    HTTPStatus.OK, {"notices": self.patron_services.list_notices()}
                )

            if method == "GET" and path == "/api/tickets":
                return self._json_response(
                    HTTPStatus.OK, {"tickets": self.patron_services.list_reference_tickets()}
                )

            if method == "POST" and path == "/api/tickets":
                data = self._parse_json_body(body)
                ticket = self.patron_services.submit_reference_ticket(
                    patron_name=data.get("patron_name", ""),
                    patron_email=data.get("patron_email", ""),
                    city=data.get("city", ""),
                    topic=data.get("topic", ""),
                    question=data.get("question", ""),
                )
                return self._json_response(HTTPStatus.CREATED, ticket)

            # Helmet Finna extensions: PIN login, lists, saved searches, feedback, events, acquisition requests
            if method == "POST" and path == "/api/auth/login":
                data = self._parse_json_body(body)
                session = self.circulation.authenticate_patron(
                    card_number=data.get("card_number", ""),
                    pin=data.get("pin", ""),
                )
                return self._json_response(HTTPStatus.OK, session)

            if method == "GET" and path == "/api/lists":
                lists = self.circulation.list_reading_lists(card_number=q_one("card_number"))
                return self._json_response(HTTPStatus.OK, {"reading_lists": lists})

            if method == "POST" and path == "/api/lists":
                data = self._parse_json_body(body)
                saved = self.circulation.save_to_reading_list(
                    card_number=data.get("card_number", ""),
                    title_id=int(data["title_id"]),
                    list_name=data.get("list_name", "Favorites"),
                    notes=data.get("notes", ""),
                )
                return self._json_response(HTTPStatus.CREATED, saved)

            if method == "GET" and path == "/api/saved-searches":
                searches = self.circulation.list_saved_searches(card_number=q_one("card_number"))
                return self._json_response(HTTPStatus.OK, {"saved_searches": searches})

            if method == "POST" and path == "/api/saved-searches":
                data = self._parse_json_body(body)
                entry = self.circulation.save_search(
                    card_number=data.get("card_number", ""),
                    query=data.get("query", ""),
                    search_type=data.get("search_type", "allfields"),
                    format_scope=data.get("format_scope", "everything"),
                    fa_param=data.get("fa_param", ""),
                    alert_schedule=data.get("alert_schedule", "none"),
                )
                return self._json_response(HTTPStatus.CREATED, entry)

            fb_match = re.fullmatch(r"/api/items/(\d+)/feedback", path)
            if method == "POST" and fb_match:
                data = self._parse_json_body(body)
                fb = self.patron_services.add_item_feedback(
                    title_id=int(fb_match.group(1)),
                    patron_name=data.get("patron_name", ""),
                    rating=data.get("rating"),
                    comment=data.get("comment", ""),
                )
                return self._json_response(HTTPStatus.CREATED, fb)

            if method == "GET" and path == "/api/events":
                events = self.patron_services.list_events(
                    category=q_one("category") or None,
                    query=q_one("q"),
                )
                return self._json_response(HTTPStatus.OK, {"events": events})

            if method == "GET" and path == "/api/acquisitions/requests":
                return self._json_response(
                    HTTPStatus.OK, {"requests": self.patron_services.list_acquisition_requests()}
                )

            if method == "POST" and path == "/api/acquisitions/requests":
                data = self._parse_json_body(body)
                req = self.patron_services.submit_acquisition_request(
                    requester_name=data.get("requester_name", ""),
                    requester_email=data.get("requester_email", ""),
                    title_name=data.get("title_name", ""),
                    creator=data.get("creator", ""),
                    format_scope=data.get("format_scope", "books"),
                    isbn_issn=data.get("isbn_issn", ""),
                    notes=data.get("notes", ""),
                )
                return self._json_response(HTTPStatus.CREATED, req)

            # Finna API v1 compatible endpoints (/api/v1/search, /api/v1/record, ?openapi)
            if method == "GET" and path in {"/api/v1", "/api/v1/", "/v1", "/v1/"}:
                if "openapi" in qs:
                    pretty = q_one("prettyPrint").lower() in {"1", "true"}
                    txt, ctype = format_finna_json_response(
                        self.finna_api.openapi_spec(),
                        pretty=pretty,
                        callback=q_one("callback") or None,
                    )
                    return int(HTTPStatus.OK), ctype, txt.encode("utf-8")
                return self._json_response(HTTPStatus.OK, self.finna_api.openapi_spec())

            if method == "GET" and path in {"/api/v1/search", "/v1/search"}:
                payload = self.finna_api.v1_search(
                    lookfor=q_one("lookfor"),
                    search_type=q_one("type", "AllFields") or "AllFields",
                    filters=qs.get("filter[]", []),
                    facets=qs.get("facet[]", []),
                    fields=qs.get("field[]", []),
                    page=int(q_one("page", "1") or "1"),
                    limit=int(q_one("limit", "20") or "20"),
                    lng=q_one("lng", "fi") or "fi",
                )
                pretty = q_one("prettyPrint").lower() in {"1", "true"}
                txt, ctype = format_finna_json_response(
                    payload, pretty=pretty, callback=q_one("callback") or None
                )
                return int(HTTPStatus.OK), ctype, txt.encode("utf-8")

            if method == "GET" and path in {"/api/v1/record", "/v1/record"}:
                ids = qs.get("id[]", []) + ([q_one("id")] if q_one("id") else [])
                payload = self.finna_api.v1_record(
                    ids=ids,
                    fields=qs.get("field[]", []),
                    lng=q_one("lng", "fi") or "fi",
                )
                pretty = q_one("prettyPrint").lower() in {"1", "true"}
                txt, ctype = format_finna_json_response(
                    payload, pretty=pretty, callback=q_one("callback") or None
                )
                return int(HTTPStatus.OK), ctype, txt.encode("utf-8")

            # Live upstream api.finna.fi Helmet open API explorer & importer
            if method == "GET" and path == "/api/finna/live-search":
                try:
                    data = self.finna_api.fetch_live_helmet_search(
                        lookfor=q_one("lookfor", "Helsinki") or "Helsinki",
                        search_type=q_one("type", "AllFields") or "AllFields",
                        format_filter=q_one("format", ""),
                        limit=int(q_one("limit", "8") or "8"),
                        lng=q_one("lng", "en-gb") or "en-gb",
                    )
                    return self._json_response(HTTPStatus.OK, data)
                except Exception as exc:
                    return self._json_response(
                        HTTPStatus.BAD_GATEWAY,
                        {"error": f"Upstream api.finna.fi request failed: {exc}"},
                    )

            if method == "POST" and path == "/api/finna/import":
                data = self._parse_json_body(body)
                if "record" in data and isinstance(data["record"], dict):
                    imported = self.finna_api.import_finna_record(data["record"])
                elif data.get("id"):
                    live_rec = self.finna_api.fetch_live_record(
                        str(data["id"]), lng=str(data.get("lng", "en-gb"))
                    )
                    imported = self.finna_api.import_finna_record(live_rec)
                else:
                    raise ValidationError("Provide either 'record' object or Finna 'id'.")
                return self._json_response(HTTPStatus.CREATED, imported)

            return self._json_response(
                HTTPStatus.NOT_FOUND, {"error": f"Endpoint {method} {path} not found."}
            )
        except ValidationError as exc:
            return self._json_response(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except NotFoundError as exc:
            return self._json_response(HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except ConflictError as exc:
            return self._json_response(HTTPStatus.CONFLICT, {"error": str(exc)})
        except (KeyError, TypeError, ValueError) as exc:
            return self._json_response(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    @staticmethod
    def _parse_json_body(body: bytes) -> dict[str, Any]:
        if not body:
            raise ValidationError("Request body cannot be empty.")
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError(f"Invalid JSON request body: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValidationError("JSON body must be an object.")
        return parsed

    @staticmethod
    def _json_response(status: int, payload: Any) -> tuple[int, str, bytes]:
        encoded = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        return int(status), "application/json; charset=utf-8", encoded

    @staticmethod
    def _formatted_response(
        payload: Any, fo: str, at_expr: str | None
    ) -> tuple[int, str, bytes]:
        text, content_type = format_api_payload(payload, fo=fo, at_expr=at_expr)
        return int(HTTPStatus.OK), content_type, text.encode("utf-8")


def create_http_server(app: HelmetApplication) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer bound to the configured host and port."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def _dispatch(self, method: str) -> None:
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(length) if length > 0 else b""
            status, content_type, raw = app.handle_request(method, self.path, body)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Access-Control-Allow-Origin", "*")
            if self.path in {"/", "/static/app.js", "/static/styles.css"}:
                self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return ThreadingHTTPServer((app.config.host, app.config.port), Handler)


def main() -> None:
    """CLI entrypoint for launching the Helmet Consortium Library System."""
    config = AppConfig.from_env()
    app = HelmetApplication(config=config, seed_demo=True)
    server = create_http_server(app)
    host, port = server.server_address
    print(
        f"Helmet Consortium Library System ({config.deploy_mode}) listening on http://{host}:{port}"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
