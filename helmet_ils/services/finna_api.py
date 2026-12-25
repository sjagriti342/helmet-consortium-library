"""Finna API v1 compatibility layer and live api.finna.fi Helmet connector."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from typing import Any

from helmet_ils.database import Database
from helmet_ils.models import NotFoundError, ValidationError
from helmet_ils.services.catalog import CatalogService
from helmet_ils.services.discovery import DiscoveryService


FINNA_API_BASE = "https://api.finna.fi/api/v1"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 HelmetConsortiumILS/1.0"
)
FINNA_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-GB,en;q=0.9,fi;q=0.8",
}
JSONP_CALLBACK_RE = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$.]*$")

CITY_TO_FINNA_BUILDING: dict[str, str] = {
    "Helsinki": "1/Helmet/h/",
    "Espoo": "1/Helmet/e/",
    "Vantaa": "1/Helmet/v/",
    "Kauniainen": "1/Helmet/k/",
}

BRANCH_TO_FINNA_BUILDING: dict[str, tuple[str, str]] = {
    "HEL-OODI": ("2/Helmet/h/h00/", "Oodi"),
    "HEL-PASILA": ("2/Helmet/h/h01/", "Pasila"),
    "ESP-OMENA": ("2/Helmet/e/e10/", "Iso Omena"),
    "ESP-SELLO": ("2/Helmet/e/e02/", "Sello"),
    "VAN-TIKK": ("2/Helmet/v/v30/", "Tikkurila"),
    "VAN-MYYR": ("2/Helmet/v/v10/", "Myyrmäki"),
    "KAU-MAIN": ("2/Helmet/k/k01/", "Kauniainen"),
}

FINNA_BUILDING_TO_BRANCH: dict[str, str] = {
    "2/Helmet/h/h00/": "HEL-OODI",
    "2/Helmet/h/h01/": "HEL-PASILA",
    "2/Helmet/e/e10/": "ESP-OMENA",
    "2/Helmet/e/e02/": "ESP-SELLO",
    "2/Helmet/v/v30/": "VAN-TIKK",
    "2/Helmet/v/v10/": "VAN-MYYR",
    "2/Helmet/k/k01/": "KAU-MAIN",
    "1/Helmet/h/": "HEL-OODI",
    "1/Helmet/e/": "ESP-OMENA",
    "1/Helmet/v/": "VAN-TIKK",
    "1/Helmet/k/": "KAU-MAIN",
}

SCOPE_TO_FINNA_FORMAT: dict[str, tuple[str, dict[str, str]]] = {
    "books": ("0/Book/", {"fi": "Kirja", "sv": "Bok", "en-gb": "Book"}),
    "periodicals": ("0/Journal/", {"fi": "Lehti", "sv": "Tidskrift", "en-gb": "Journal"}),
    "newspapers": ("0/Journal/", {"fi": "Sanomalehti", "sv": "Tidning", "en-gb": "Newspaper"}),
    "maps": ("0/Map/", {"fi": "Kartta", "sv": "Karta", "en-gb": "Map"}),
    "notated-music": ("0/MusicalScore/", {"fi": "Nuotti", "sv": "Noter", "en-gb": "Musical score"}),
    "audio": ("0/Sound/", {"fi": "Äänite", "sv": "Ljud", "en-gb": "Sound"}),
    "film-and-videos": ("0/Video/", {"fi": "Video", "sv": "Video", "en-gb": "Video"}),
    "photos": ("0/Image/", {"fi": "Kuva", "sv": "Bild", "en-gb": "Image"}),
    "manuscripts": ("0/Manuscript/", {"fi": "Käsikirjoitus", "sv": "Handskrift", "en-gb": "Manuscript"}),
    "software": ("0/Software/", {"fi": "Ohjelmisto", "sv": "Programvara", "en-gb": "Software"}),
}

LANG_TO_ISO3: dict[str, str] = {"fi": "fin", "sv": "swe", "en": "eng", "other": "und"}
ISO3_TO_LANG: dict[str, str] = {"fin": "fi", "swe": "sv", "eng": "en", "fi-fi": "fi"}


def _map_finna_format_to_scope(formats: list[dict[str, Any]]) -> str:
    """Map Finna hierarchical format values (e.g., 0/Book/) to local format_scope."""
    for fmt in formats:
        val = str(fmt.get("value", "")).lower()
        if "book" in val:
            return "books"
        if "map" in val:
            return "maps"
        if "musicalscore" in val or "score" in val:
            return "notated-music"
        if "sound" in val or "audio" in val:
            return "audio"
        if "video" in val:
            return "film-and-videos"
        if "newspaper" in val:
            return "newspapers"
        if "journal" in val or "serial" in val:
            return "periodicals"
        if "image" in val:
            return "photos"
        if "manuscript" in val:
            return "manuscripts"
    return "books"


def _infer_branch_from_buildings(buildings: list[dict[str, Any]]) -> str:
    """Pick the most specific Helmet branch code from a Finna buildings array."""
    for b in reversed(buildings):
        val = str(b.get("value", ""))
        if val in FINNA_BUILDING_TO_BRANCH:
            return FINNA_BUILDING_TO_BRANCH[val]
        if val.startswith("2/Helmet/h/"):
            return "HEL-OODI"
        if val.startswith("2/Helmet/e/"):
            return "ESP-OMENA"
        if val.startswith("2/Helmet/v/"):
            return "VAN-TIKK"
        if val.startswith("2/Helmet/k/"):
            return "KAU-MAIN"
    return "HEL-OODI"


class FinnaApiService:
    """Implements Finna REST API v1 endpoints locally and queries/imports from api.finna.fi."""

    def __init__(
        self,
        db: Database,
        discovery: DiscoveryService,
        catalog: CatalogService,
    ) -> None:
        self.db = db
        self.discovery = discovery
        self.catalog = catalog

    def openapi_spec(self) -> dict[str, Any]:
        """Return an OpenAPI 3.0 spec compatible with Finna API v1 clients."""
        return {
            "openapi": "3.0.3",
            "info": {
                "title": "Helmet Consortium Finna-Compatible API v1",
                "version": "1.0.0",
                "description": (
                    "Finna API v1 compatible interface (/api/v1/search, /api/v1/record) "
                    "plus live upstream connector to https://api.finna.fi/api/v1."
                ),
            },
            "paths": {
                "/api/v1/search": {
                    "get": {
                        "summary": "Search Helmet records using Finna v1 parameters",
                        "parameters": [
                            {"name": "lookfor", "in": "query", "schema": {"type": "string"}},
                            {"name": "type", "in": "query", "schema": {"type": "string"}},
                            {"name": "filter[]", "in": "query", "schema": {"type": "array", "items": {"type": "string"}}},
                            {"name": "facet[]", "in": "query", "schema": {"type": "array", "items": {"type": "string"}}},
                            {"name": "field[]", "in": "query", "schema": {"type": "array", "items": {"type": "string"}}},
                            {"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 0, "maximum": 100}},
                            {"name": "page", "in": "query", "schema": {"type": "integer", "minimum": 1}},
                            {"name": "lng", "in": "query", "schema": {"type": "string", "enum": ["fi", "sv", "en-gb"]}},
                        ],
                    }
                },
                "/api/v1/record": {
                    "get": {
                        "summary": "Fetch one or more Helmet records by id or id[]",
                        "parameters": [
                            {"name": "id", "in": "query", "schema": {"type": "string"}},
                            {"name": "id[]", "in": "query", "schema": {"type": "array", "items": {"type": "string"}}},
                        ],
                    }
                },
            },
        }

    def v1_search(
        self,
        *,
        lookfor: str = "",
        search_type: str = "AllFields",
        filters: list[str] | None = None,
        facets: list[str] | None = None,
        fields: list[str] | None = None,
        page: int = 1,
        limit: int = 20,
        lng: str = "fi",
    ) -> dict[str, Any]:
        """Execute a Finna API v1 compatible /search query on the local Helmet catalog."""
        if limit < 0 or limit > 100:
            raise ValidationError("Parameter 'limit' must be between 0 and 100.")
        if page < 1:
            raise ValidationError("Parameter 'page' must be >= 1.")

        lang_ui = lng if lng in {"fi", "sv", "en-gb"} else "en-gb"
        type_map = {
            "allfields": "allfields",
            "title": "title",
            "author": "author",
            "subject": "subject",
            "isbn": "isbn",
        }
        mapped_type = type_map.get((search_type or "AllFields").strip().lower(), "allfields")
        query = "" if lookfor.strip() == "*" else lookfor.strip()

        # Pull full matching set first so Finna filter[] operators (-, ~, date range) work accurately
        base = self.discovery.search(
            query=query,
            search_type=mapped_type,
            per_page=100,
        )
        all_records = [self._to_finna_record(r, lang_ui) for r in base["results"]]
        filtered = self._apply_finna_filters(all_records, filters or [])

        result_count = len(filtered)
        facet_payload = self._build_finna_facets(filtered, facets or [], lang_ui)

        if limit == 0:
            page_records: list[dict[str, Any]] = []
        else:
            start = (page - 1) * limit
            page_records = filtered[start : start + limit]

        if fields:
            allowed = set(fields)
            page_records = [{k: v for k, v in rec.items() if k in allowed} for rec in page_records]

        response: dict[str, Any] = {
            "resultCount": result_count,
            "records": page_records,
            "status": "OK",
        }
        if facet_payload:
            response["facets"] = facet_payload
        return response

    def v1_record(
        self,
        *,
        ids: list[str],
        fields: list[str] | None = None,
        lng: str = "fi",
    ) -> dict[str, Any]:
        """Execute a Finna API v1 compatible /record lookup by id or id[]."""
        if not ids:
            raise ValidationError("Parameter 'id' or 'id[]' is required.")
        lang_ui = lng if lng in {"fi", "sv", "en-gb"} else "en-gb"
        found: list[dict[str, Any]] = []

        with self.db.connect() as conn:
            for raw_id in ids:
                clean = raw_id.strip()
                lookup_sierra = clean.removeprefix("helmet.")
                row = conn.execute(
                    """
                    SELECT id FROM titles
                    WHERE CAST(id AS TEXT) = ? OR external_sierra_id = ? OR external_sierra_id = ?
                    """,
                    (clean, clean, lookup_sierra),
                ).fetchone()
                if not row:
                    continue
                detail = self.discovery.get_item_detail(int(row["id"]))
                finna_rec = self._detail_to_finna_record(detail, lang_ui)
                if fields:
                    allowed = set(fields)
                    finna_rec = {k: v for k, v in finna_rec.items() if k in allowed}
                found.append(finna_rec)

        return {"resultCount": len(found), "records": found, "status": "OK"}

    @staticmethod
    def _strip_quotes(val: str) -> str:
        val = val.strip()
        if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
            return val[1:-1]
        return val

    def _apply_finna_filters(
        self, records: list[dict[str, Any]], filters: list[str]
    ) -> list[dict[str, Any]]:
        """Apply Finna filter[] expressions including negation (-), OR (~), and date intervals."""
        or_groups: dict[str, list[str]] = {}
        current = records

        for raw in filters:
            raw = raw.strip()
            if not raw or ":" not in raw:
                continue
            negate = False
            is_or = False
            if raw.startswith("-"):
                negate = True
                raw = raw[1:]
            elif raw.startswith("~"):
                is_or = True
                raw = raw[1:]

            field_name, raw_val = raw.split(":", 1)
            field_name = field_name.strip().lower()
            val = self._strip_quotes(raw_val)

            if is_or:
                or_groups.setdefault(field_name, []).append(val)
                continue

            current = [
                rec
                for rec in current
                if self._record_matches_filter(rec, field_name, val) != negate
            ]

        for field_name, vals in or_groups.items():
            current = [
                rec
                for rec in current
                if any(self._record_matches_filter(rec, field_name, v) for v in vals)
            ]
        return current

    @staticmethod
    def _record_matches_filter(rec: dict[str, Any], field_name: str, val: str) -> bool:
        if field_name == "format":
            return any(f["value"] == val or f["value"].startswith(val) for f in rec.get("formats", []))
        if field_name == "building":
            return any(b["value"] == val or b["value"].startswith(val) for b in rec.get("buildings", []))
        if field_name == "language":
            return val in rec.get("languages", []) or ISO3_TO_LANG.get(val, val) in rec.get("languages", [])
        if field_name in {"online_boolean", "online"}:
            want = val in {"1", "true", "yes"}
            return bool(rec.get("onlineUrls")) == want
        if field_name == "search_daterange_mv":
            m = re.match(r"\[(\d+)\s+TO\s+(\d+)\]", val, re.IGNORECASE)
            if not m:
                return True
            y_from, y_to = int(m.group(1)), int(m.group(2))
            try:
                yr = int(rec.get("year") or 0)
            except ValueError:
                return False
            return y_from <= yr <= y_to
        return True

    @staticmethod
    def _build_finna_facets(
        records: list[dict[str, Any]], requested: list[str], lng: str
    ) -> dict[str, list[dict[str, Any]]]:
        """Compute Finna-style facet arrays with value, translated, count, and href."""
        out: dict[str, list[dict[str, Any]]] = {}
        for facet_name in requested:
            fname = facet_name.strip()
            counts: dict[str, tuple[str, int]] = {}
            if fname == "format":
                for rec in records:
                    for f in rec.get("formats", []):
                        key = f["value"]
                        prev = counts.get(key, (f["translated"], 0))[1]
                        counts[key] = (f["translated"], prev + 1)
            elif fname == "building":
                for rec in records:
                    for b in rec.get("buildings", []):
                        key = b["value"]
                        prev = counts.get(key, (b["translated"], 0))[1]
                        counts[key] = (b["translated"], prev + 1)
            elif fname == "language":
                for rec in records:
                    for lang_code in rec.get("languages", []):
                        prev = counts.get(lang_code, (lang_code, 0))[1]
                        counts[lang_code] = (lang_code, prev + 1)
            out[fname] = [
                {
                    "value": k,
                    "translated": trans,
                    "count": cnt,
                    "href": f"?filter[]={urllib.parse.quote(fname)}:{urllib.parse.quote(k)}",
                }
                for k, (trans, cnt) in sorted(counts.items(), key=lambda kv: (-kv[1][1], kv[0]))
            ]
        return out

    def _to_finna_record(self, rec: dict[str, Any], lng: str) -> dict[str, Any]:
        """Convert an internal discovery result into Finna API v1 record shape."""
        buildings: list[dict[str, str]] = [
            {"value": "0/Helmet/", "translated": "Helmet-kirjastot" if lng == "fi" else "Helmet Libraries"}
        ]
        for city in rec.get("cities", []):
            if city in CITY_TO_FINNA_BUILDING:
                buildings.append({"value": CITY_TO_FINNA_BUILDING[city], "translated": city})
        for br in rec.get("branches", []):
            if br in BRANCH_TO_FINNA_BUILDING:
                code, label = BRANCH_TO_FINNA_BUILDING[br]
                buildings.append({"value": code, "translated": label})

        fmt_code, fmt_labels = SCOPE_TO_FINNA_FORMAT.get(
            rec.get("format_scope", "books"),
            ("0/Book/", {"fi": "Kirja", "sv": "Bok", "en-gb": "Book"}),
        )
        online_urls = (
            [{"url": rec["digital_url"], "desc": "Available online"}]
            if rec.get("digital_url")
            else []
        )
        ext_id = rec.get("external_sierra_id")
        rec_id = ext_id if ext_id and "." in str(ext_id) else f"helmet.{ext_id or rec['id']}"

        return {
            "id": rec_id,
            "local_id": rec["id"],
            "title": rec["title"],
            "year": str(rec["publication_year"]) if rec.get("publication_year") else "",
            "buildings": buildings,
            "formats": [{"value": fmt_code, "translated": fmt_labels.get(lng, fmt_labels["en-gb"])}],
            "languages": [LANG_TO_ISO3.get(rec.get("language", "fi"), "und")],
            "nonPresenterAuthors": [{"name": rec["creator"], "role": "kirjoittaja"}],
            "subjects": [[s] for s in rec.get("subjects", [])],
            "onlineUrls": online_urls,
            "summary": [rec["summary"]] if rec.get("summary") else [],
            "isbns": [rec["isbn_issn"]] if rec.get("isbn_issn") else [],
        }

    def _detail_to_finna_record(self, detail: dict[str, Any], lng: str) -> dict[str, Any]:
        cities = sorted({h["city"] for h in detail.get("holdings", [])})
        branches = sorted({h["current_branch"] for h in detail.get("holdings", [])})
        base = dict(detail)
        base["cities"] = cities
        base["branches"] = branches
        rec = self._to_finna_record(base, lng)
        rec["holdings"] = detail.get("holdings", [])
        return rec

    def fetch_live_helmet_search(
        self,
        *,
        lookfor: str = "Helsinki",
        search_type: str = "AllFields",
        format_filter: str = "",
        limit: int = 10,
        lng: str = "en-gb",
    ) -> dict[str, Any]:
        """Query the live public Finna API v1 scoped to Helmet Consortium libraries."""
        if limit < 1 or limit > 50:
            raise ValidationError("Live Finna limit must be between 1 and 50.")
        params: list[tuple[str, str]] = [
            ("lookfor", lookfor),
            ("type", search_type or "AllFields"),
            ("filter[]", 'building:"0/Helmet/"'),
            ("facet[]", "format"),
            ("facet[]", "building"),
            ("limit", str(limit)),
            ("lng", lng or "en-gb"),
        ]
        if format_filter:
            params.append(("filter[]", f'format:"{format_filter}"'))

        url = f"{FINNA_API_BASE}/search?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers=FINNA_HEADERS)
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        data["upstream_url"] = url
        return data

    def fetch_live_record(self, record_id: str, lng: str = "en-gb") -> dict[str, Any]:
        """Fetch a single live record from api.finna.fi by its Finna ID (e.g., helmet.1801859)."""
        clean_id = (record_id or "").strip()
        if not clean_id:
            raise ValidationError("record_id is required.")
        url = (
            f"{FINNA_API_BASE}/record?id={urllib.parse.quote(clean_id)}"
            f"&lng={urllib.parse.quote(lng or 'en-gb')}"
        )
        req = urllib.request.Request(url, headers=FINNA_HEADERS)
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        records = data.get("records") or []
        if not records:
            raise NotFoundError(f"Live Finna record {clean_id!r} not found.")
        return records[0]

    def import_finna_record(self, record: dict[str, Any]) -> dict[str, Any]:
        """Import a Finna API v1 record into the local Helmet Consortium SQLite catalog."""
        if not isinstance(record, dict) or not record.get("id") or not record.get("title"):
            raise ValidationError("Finna record must include 'id' and 'title'.")
        ext_id = str(record["id"]).strip()

        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM titles WHERE external_sierra_id = ?", (ext_id,)
            ).fetchone()
            if existing:
                return {"imported": False, "already_exists": True, "title_id": int(existing["id"]), "finna_id": ext_id}

        authors = record.get("nonPresenterAuthors") or []
        creator = (
            authors[0].get("name", "Unknown Creator")
            if authors and isinstance(authors[0], dict)
            else "Helmet Consortium Author"
        )
        langs = record.get("languages") or ["fin"]
        lang_short = ISO3_TO_LANG.get(str(langs[0]).lower(), "other")
        format_scope = _map_finna_format_to_scope(record.get("formats") or [])

        raw_year = str(record.get("year") or "").strip()
        pub_year = int(raw_year[:4]) if raw_year[:4].isdigit() else None

        subjects_flat: list[str] = []
        for group in record.get("subjects") or []:
            if isinstance(group, list):
                subjects_flat.extend(str(s) for s in group if s)
            elif isinstance(group, str):
                subjects_flat.append(group)

        summaries = record.get("summary") or []
        summary = " ".join(str(s) for s in summaries) if isinstance(summaries, list) else str(summaries)
        isbns = record.get("isbns") or []
        isbn_issn = str(isbns[0]) if isbns else ext_id
        online_urls = record.get("onlineUrls") or []
        digital_url = str(online_urls[0].get("url", "")) if online_urls and isinstance(online_urls[0], dict) else ""

        created = self.catalog.create_title(
            title=str(record["title"]),
            creator=str(creator),
            format_scope=format_scope,
            language=lang_short,
            publication_year=pub_year,
            isbn_issn=isbn_issn,
            subjects=subjects_flat,
            summary=summary or f"Imported from live Finna Open API ({ext_id})",
            digital_url=digital_url,
            external_sierra_id=ext_id,
        )
        branch = _infer_branch_from_buildings(record.get("buildings") or [])
        barcode = f"FINNA-{re.sub(r'[^A-Za-z0-9]+', '-', ext_id).strip('-')}"
        item = self.catalog.add_item(
            title_id=created["id"],
            barcode=barcode,
            owning_branch=branch,
            shelf_location="Finna Open API Import",
        )
        return {
            "imported": True,
            "already_exists": False,
            "finna_id": ext_id,
            "title_id": created["id"],
            "barcode": item["barcode"],
            "branch": branch,
        }


def format_finna_json_response(
    payload: Any, *, pretty: bool = False, callback: str | None = None
) -> tuple[str, str]:
    """Serialize Finna API v1 JSON with optional prettyPrint and safe JSONP wrapping."""
    body = json.dumps(payload, indent=2 if pretty else None, ensure_ascii=False)
    if callback:
        cb = callback.strip()
        if not JSONP_CALLBACK_RE.match(cb):
            raise ValidationError("Invalid JSONP callback name.")
        return f"{cb}({body});", "application/javascript; charset=utf-8"
    return body, "application/json; charset=utf-8"
