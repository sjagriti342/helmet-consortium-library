"""loc.gov + Helmet Finna discovery: fielded/advanced search, facets, browse, RSS/JSON/YAML, IIIF, MARC21."""

from __future__ import annotations

import json
from html import escape
from typing import Any

from helmet_ils.database import Database
from helmet_ils.models import (
    FINNA_SEARCH_FIELDS,
    FINNA_SORT_OPTIONS,
    LOC_FORMAT_SCOPES,
    NotFoundError,
    ValidationError,
)


TRENDING_SEARCHES: tuple[str, ...] = (
    "Helsinki",
    "Oodi",
    "Maps",
    "Sibelius",
    "Finnish Literature",
    "Periodicals",
)


def _to_yaml(value: Any, indent: int = 0) -> str:
    """Serialize Python structures to clean YAML without external dependencies."""
    pad = "  " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        lines: list[str] = []
        for k, v in value.items():
            if isinstance(v, (dict, list)) and v:
                lines.append(f"{pad}{k}:")
                lines.append(_to_yaml(v, indent + 1))
            else:
                lines.append(f"{pad}{k}: {_to_yaml(v, 0)}")
        return "\n".join(lines)
    if isinstance(value, list):
        if not value:
            return "[]"
        lines = []
        for item in value:
            if isinstance(item, (dict, list)) and item:
                rendered = _to_yaml(item, indent + 1)
                first_line, *rest = rendered.splitlines()
                lines.append(f"{pad}- {first_line.lstrip()}")
                lines.extend(rest)
            else:
                lines.append(f"{pad}- {_to_yaml(item, 0)}")
        return "\n".join(lines)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).replace('"', '\\"')
    if any(ch in text for ch in (":", "#", "\n", "{", "}", "[", "]")) or text == "":
        return f'"{text}"'
    return text


def _to_rss(payload: dict[str, Any]) -> str:
    """Render search results as an RSS 2.0 XML feed modeled on Helmet Finna."""
    results = payload.get("results", [])
    query = escape(str(payload.get("query", "")))
    items_xml: list[str] = []
    for r in results:
        title = escape(str(r.get("title", "")))
        creator = escape(str(r.get("creator", "")))
        summary = escape(str(r.get("summary", "")))
        item_id = r.get("id", "")
        items_xml.append(
            f"    <item>\n"
            f"      <title>{title}</title>\n"
            f"      <link>/item/{item_id}/</link>\n"
            f"      <guid isPermaLink=\"false\">helmet-title-{item_id}</guid>\n"
            f"      <description>{creator} — {summary}</description>\n"
            f"    </item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0">\n'
        "  <channel>\n"
        f"    <title>Helmet Consortium Search: {query or 'All Materials'}</title>\n"
        "    <link>/search/</link>\n"
        "    <description>Helmet Finna + loc.gov discovery feed</description>\n"
        + "\n".join(items_xml)
        + "\n  </channel>\n</rss>\n"
    )


def select_attribute(payload: Any, at_expr: str | None) -> Any:
    """Apply loc.gov-style `at=` dot-path attribute selector (e.g., `at=results.0.title`)."""
    if not at_expr:
        return payload
    current = payload
    for part in at_expr.strip().split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list):
            try:
                idx = int(part)
            except ValueError as exc:
                raise ValidationError(f"Invalid list index {part!r} in at={at_expr!r}.") from exc
            if idx < 0 or idx >= len(current):
                raise NotFoundError(f"Index {idx} out of range in at={at_expr!r}.")
            current = current[idx]
        else:
            raise NotFoundError(f"Attribute path {at_expr!r} not found.")
    return current


def format_api_payload(payload: Any, fo: str = "json", at_expr: str | None = None) -> tuple[str, str]:
    """Format an API response as JSON, YAML, or RSS after optional `at=` pruning."""
    fmt = (fo or "json").strip().lower()
    if fmt == "rss":
        if not isinstance(payload, dict) or "results" not in payload:
            raise ValidationError("RSS output (?fo=rss) is supported on search result feeds.")
        return _to_rss(payload), "application/rss+xml; charset=utf-8"
    selected = select_attribute(payload, at_expr)
    if fmt == "json":
        return json.dumps(selected, indent=2, ensure_ascii=False), "application/json; charset=utf-8"
    if fmt == "yaml":
        return _to_yaml(selected) + "\n", "application/yaml; charset=utf-8"
    raise ValidationError(f"Unsupported fo={fo!r}; expected 'json', 'yaml', or 'rss'.")


def parse_facets(fa_param: str | None) -> dict[str, list[str]]:
    """Parse loc.gov-style `fa=key:val|key2:val2` facet parameter."""
    facets: dict[str, list[str]] = {}
    if not fa_param:
        return facets
    for token in fa_param.split("|"):
        token = token.strip()
        if not token:
            continue
        if ":" not in token:
            raise ValidationError(f"Invalid facet token {token!r}; expected 'key:value'.")
        key, val = token.split(":", 1)
        facets.setdefault(key.strip().lower(), []).append(val.strip())
    return facets


LANGUAGE_KEYWORDS: dict[str, str] = {
    "fi": "fi fin finnish suomi",
    "sv": "sv swe swedish svenska",
    "en": "en eng english",
    "other": "other multilingual",
}


def _matches_query(
    query: str,
    search_type: str,
    match_mode: str,
    row: Any,
    subjects: list[str],
    cities: list[str],
    branch_names: list[str] | None = None,
) -> bool:
    """Evaluate Finna-style fielded and Boolean (AND/OR/NOT) search matching."""
    q_clean = query.strip().lower()
    if not q_clean:
        return True

    if search_type == "title":
        field_text = row["title"].lower()
    elif search_type == "author":
        field_text = row["creator"].lower()
    elif search_type == "subject":
        field_text = " ".join(subjects).lower()
    elif search_type == "isbn":
        field_text = (row["isbn_issn"] or "").lower()
    else:
        fmt_scope = row["format_scope"] or ""
        fmt_label = LOC_FORMAT_SCOPES.get(fmt_scope, "")
        lang_kw = LANGUAGE_KEYWORDS.get(row["language"] or "", row["language"] or "")
        field_text = " ".join(
            [
                row["title"],
                row["creator"],
                row["summary"],
                row["isbn_issn"] or "",
                row["genre"] or "",
                row["department"] or "",
                row["collection_slug"] or "",
                fmt_scope,
                fmt_label,
                lang_kw,
                " ".join(subjects),
                " ".join(cities),
                " ".join(branch_names or []),
            ]
        ).lower()

    if match_mode == "and":
        terms = [t for t in q_clean.split() if t]
        return all(term in field_text for term in terms)
    if match_mode == "or":
        terms = [t for t in q_clean.split() if t]
        return any(term in field_text for term in terms)
    if match_mode == "not":
        terms = [t for t in q_clean.split() if t]
        return all(term not in field_text for term in terms)
    return q_clean in field_text


class DiscoveryService:
    """Provides loc.gov + Helmet Finna discovery, faceted search, browse, collections, and IIIF."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def search(
        self,
        query: str = "",
        format_scope: str = "everything",
        fa_param: str | None = None,
        search_type: str = "allfields",
        match_mode: str = "and",
        sort: str = "relevance",
        year_from: int | None = None,
        year_to: int | None = None,
        online_only: bool = False,
        page: int = 1,
        per_page: int = 20,
    ) -> dict[str, Any]:
        """Search catalog with loc.gov scopes + Finna fields, year intervals, online toggle, and sorting."""
        scope = (format_scope or "everything").strip().lower()
        if scope not in LOC_FORMAT_SCOPES:
            raise ValidationError(f"Unknown format scope: {format_scope!r}")

        stype = (search_type or "allfields").strip().lower()
        if stype not in FINNA_SEARCH_FIELDS:
            raise ValidationError(
                f"Unsupported search_type {search_type!r}. Expected one of: {', '.join(sorted(FINNA_SEARCH_FIELDS))}"
            )

        mmode = (match_mode or "and").strip().lower()
        if mmode not in {"and", "or", "not"}:
            raise ValidationError(f"Unsupported match_mode {match_mode!r}; expected 'and', 'or', or 'not'.")

        sort_by = (sort or "relevance").strip().lower()
        if sort_by not in FINNA_SORT_OPTIONS:
            raise ValidationError(
                f"Unsupported sort {sort!r}. Expected one of: {', '.join(sorted(FINNA_SORT_OPTIONS))}"
            )

        if year_from is not None and year_to is not None and year_from > year_to:
            raise ValidationError("year_from cannot be greater than year_to.")

        if page < 1 or per_page < 1 or per_page > 100:
            raise ValidationError("Pagination parameters must satisfy page >= 1 and 1 <= per_page <= 100.")

        facets = parse_facets(fa_param)
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    t.*,
                    COUNT(i.id) AS total_copies,
                    SUM(CASE WHEN i.status = 'available' THEN 1 ELSE 0 END) AS available_copies
                FROM titles t
                LEFT JOIN items i ON i.title_id = t.id
                GROUP BY t.id
                ORDER BY t.id DESC
                """
            ).fetchall()

            item_rows = conn.execute(
                """
                SELECT i.title_id, i.status, i.shelf_location, b.city, b.code AS branch_code, b.name AS branch_name
                FROM items i
                JOIN branches b ON b.code = i.current_branch
                """
            ).fetchall()

        cities_by_title: dict[int, set[str]] = {}
        branches_by_title: dict[int, set[str]] = {}
        branch_names_by_title: dict[int, set[str]] = {}
        holdings_preview_by_title: dict[int, list[dict[str, str]]] = {}
        for ir in item_rows:
            tid = int(ir["title_id"])
            cities_by_title.setdefault(tid, set()).add(ir["city"])
            branches_by_title.setdefault(tid, set()).add(ir["branch_code"])
            branch_names_by_title.setdefault(tid, set()).add(ir["branch_name"])
            holdings_preview_by_title.setdefault(tid, []).append(
                {
                    "branch_code": ir["branch_code"],
                    "branch_name": ir["branch_name"],
                    "city": ir["city"],
                    "shelf_location": ir["shelf_location"],
                    "status": ir["status"],
                }
            )

        records: list[dict[str, Any]] = []
        for row in rows:
            tid = int(row["id"])
            subjects = json.loads(row["subjects_json"] or "[]")
            cities = sorted(cities_by_title.get(tid, set()))
            branches = sorted(branches_by_title.get(tid, set()))
            branch_names = sorted(branch_names_by_title.get(tid, set()))
            is_online = bool((row["digital_url"] or "").strip() or (row["iiif_manifest_url"] or "").strip())

            if scope != "everything" and row["format_scope"] != scope:
                continue
            if online_only and not is_online:
                continue

            pub_year = row["publication_year"]
            if year_from is not None and (pub_year is None or int(pub_year) < year_from):
                continue
            if year_to is not None and (pub_year is None or int(pub_year) > year_to):
                continue

            if not _matches_query(query, stype, mmode, row, subjects, cities, branch_names):
                continue

            if "format" in facets and row["format_scope"] not in facets["format"]:
                continue
            if "language" in facets and row["language"] not in facets["language"]:
                continue
            if "city" in facets and not any(c in cities for c in facets["city"]):
                continue
            if "branch" in facets and not any(b in branches for b in facets["branch"]):
                continue
            if "department" in facets and row["department"] not in facets["department"]:
                continue
            if "genre" in facets and row["genre"] not in facets["genre"]:
                continue
            if "collection" in facets and row["collection_slug"] not in facets["collection"]:
                continue
            if "subject" in facets and not any(
                any(s.lower() == req.lower() for s in subjects) for req in facets["subject"]
            ):
                continue
            if "available" in facets:
                want_avail = facets["available"][0].lower() in {"true", "1", "yes"}
                has_avail = int(row["available_copies"] or 0) > 0
                if want_avail != has_avail:
                    continue

            records.append(
                {
                    "id": tid,
                    "external_sierra_id": row["external_sierra_id"],
                    "title": row["title"],
                    "creator": row["creator"],
                    "format_scope": row["format_scope"],
                    "format_label": LOC_FORMAT_SCOPES.get(row["format_scope"], row["format_scope"]),
                    "language": row["language"],
                    "publication_year": pub_year,
                    "isbn_issn": row["isbn_issn"],
                    "department": row["department"],
                    "genre": row["genre"],
                    "shelfmark": row["shelfmark"],
                    "subjects": subjects,
                    "summary": row["summary"],
                    "collection_slug": row["collection_slug"],
                    "digital_url": row["digital_url"],
                    "iiif_manifest_url": row["iiif_manifest_url"],
                    "available_online": is_online,
                    "rights_statement": row["rights_statement"],
                    "cities": cities,
                    "branches": branches,
                    "holdings_preview": holdings_preview_by_title.get(tid, []),
                    "total_copies": int(row["total_copies"] or 0),
                    "available_copies": int(row["available_copies"] or 0),
                }
            )

        records = self._sort_records(records, sort_by, query)
        facet_counts = self._compute_facets(records)
        total = len(records)
        start = (page - 1) * per_page
        paged = records[start : start + per_page]

        return {
            "query": query,
            "search_type": stype,
            "match_mode": mmode,
            "sort": sort_by,
            "scope": scope,
            "online_only": online_only,
            "year_from": year_from,
            "year_to": year_to,
            "applied_facets": facets,
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total_results": total,
                "total_pages": max(1, (total + per_page - 1) // per_page),
            },
            "facets": facet_counts,
            "results": paged,
        }

    @staticmethod
    def _sort_records(
        records: list[dict[str, Any]], sort_by: str, query: str = ""
    ) -> list[dict[str, Any]]:
        if sort_by == "year_desc":
            return sorted(records, key=lambda r: (r["publication_year"] or 0), reverse=True)
        if sort_by == "year_asc":
            return sorted(records, key=lambda r: (r["publication_year"] or 9999))
        if sort_by == "title":
            return sorted(records, key=lambda r: r["title"].lower())
        if sort_by == "author":
            return sorted(records, key=lambda r: r["creator"].lower())
        if sort_by == "recent":
            return sorted(records, key=lambda r: r["id"], reverse=True)
        q_clean = query.strip().lower()
        if not q_clean:
            return records
        terms = [t for t in q_clean.split() if t]

        def score(rec: dict[str, Any]) -> tuple[int, int]:
            title_l = rec["title"].lower()
            creator_l = rec["creator"].lower()
            subj_l = " ".join(rec.get("subjects", [])).lower()
            fmt_l = f"{rec.get('format_scope', '')} {rec.get('format_label', '')}".lower()
            pts = 0
            if q_clean in title_l:
                pts += 100
            for t in terms:
                if t in title_l:
                    pts += 30
                if t in creator_l:
                    pts += 15
                if t in subj_l:
                    pts += 12
                if t in fmt_l:
                    pts += 6
            return (pts, rec["id"])

        return sorted(records, key=score, reverse=True)

    def _compute_facets(self, records: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        """Build loc.gov + Helmet Finna facet buckets from matching records."""
        buckets: dict[str, dict[str, int]] = {
            "city": {},
            "branch": {},
            "format": {},
            "department": {},
            "genre": {},
            "language": {},
            "subject": {},
        }

        for rec in records:
            buckets["format"][rec["format_scope"]] = buckets["format"].get(rec["format_scope"], 0) + 1
            buckets["language"][rec["language"]] = buckets["language"].get(rec["language"], 0) + 1
            if rec.get("department"):
                buckets["department"][rec["department"]] = buckets["department"].get(rec["department"], 0) + 1
            if rec.get("genre"):
                buckets["genre"][rec["genre"]] = buckets["genre"].get(rec["genre"], 0) + 1
            for city in rec["cities"]:
                buckets["city"][city] = buckets["city"].get(city, 0) + 1
            for branch in rec["branches"]:
                buckets["branch"][branch] = buckets["branch"].get(branch, 0) + 1
            for subj in rec["subjects"]:
                buckets["subject"][subj] = buckets["subject"].get(subj, 0) + 1

        def to_list(counts: dict[str, int]) -> list[dict[str, Any]]:
            return [
                {"value": k, "count": v}
                for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            ]

        return {
            "city": to_list(buckets["city"]),
            "branch": to_list(buckets["branch"]),
            "format": to_list(buckets["format"]),
            "department": to_list(buckets["department"]),
            "genre": to_list(buckets["genre"]),
            "language": to_list(buckets["language"]),
            "subject": to_list(buckets["subject"])[:12],
        }

    def browse_index(self, by: str = "topic") -> dict[str, Any]:
        """Browse catalog index by author, topic, genre, or city (modeled on Finna /Browse/Home)."""
        category = (by or "topic").strip().lower()
        if category not in {"author", "topic", "genre", "city"}:
            raise ValidationError("Browse 'by' must be one of: author, topic, genre, city.")
        full = self.search(per_page=100)
        counts: dict[str, int] = {}
        for rec in full["results"]:
            if category == "author":
                counts[rec["creator"]] = counts.get(rec["creator"], 0) + 1
            elif category == "genre":
                g = rec.get("genre") or "General"
                counts[g] = counts.get(g, 0) + 1
            elif category == "city":
                for c in rec["cities"]:
                    counts[c] = counts.get(c, 0) + 1
            else:
                for s in rec["subjects"]:
                    counts[s] = counts.get(s, 0) + 1
        entries = [
            {"value": k, "count": v}
            for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        return {"by": category, "entries": entries}

    def get_item_detail(self, title_id: int) -> dict[str, Any]:
        """Return bibliographic record, MARC21 view, citations, holdings with due dates, and feedback."""
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM titles WHERE id = ?", (title_id,)).fetchone()
            if not row:
                raise NotFoundError(f"Title id={title_id} not found.")
            items = conn.execute(
                """
                SELECT
                    i.*,
                    b.name AS branch_name,
                    b.city AS city,
                    (
                        SELECT l.due_at
                        FROM loans l
                        WHERE l.item_id = i.id AND l.returned_at IS NULL
                        LIMIT 1
                    ) AS due_at
                FROM items i
                JOIN branches b ON b.code = i.current_branch
                WHERE i.title_id = ?
                ORDER BY i.id
                """,
                (title_id,),
            ).fetchall()
            serials = conn.execute(
                """
                SELECT s.*, b.name AS branch_name, b.city
                FROM serial_issues s
                JOIN branches b ON b.code = s.branch_code
                WHERE s.title_id = ?
                ORDER BY s.published_date DESC, s.id DESC
                """,
                (title_id,),
            ).fetchall()
            holds_count = conn.execute(
                "SELECT COUNT(*) FROM reservations WHERE title_id = ? AND status IN ('queued', 'ready_for_pickup')",
                (title_id,),
            ).fetchone()[0]
            feedback_rows = conn.execute(
                "SELECT * FROM item_feedback WHERE title_id = ? ORDER BY id DESC",
                (title_id,),
            ).fetchall()

        subjects = json.loads(row["subjects_json"] or "[]")
        ratings = [int(f["rating"]) for f in feedback_rows if f["rating"] is not None]
        avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else None
        holdings = [dict(i) for i in items]

        marc21 = [
            {"tag": "020/022", "label": "ISBN/ISSN", "value": row["isbn_issn"] or "—"},
            {"tag": "084", "label": "Shelfmark (YKL)", "value": row["shelfmark"] or "—"},
            {"tag": "100", "label": "Main Creator", "value": row["creator"]},
            {"tag": "245", "label": "Title", "value": row["title"]},
            {"tag": "264", "label": "Publication Year", "value": str(row["publication_year"] or "n.d.")},
            {"tag": "650", "label": "Subjects", "value": "; ".join(subjects) or "—"},
            {"tag": "655", "label": "Genre / Department", "value": f"{row['genre']} / {row['department']}"},
            {"tag": "852", "label": "Holdings Count", "value": f"{len(holdings)} item(s) across Helmet"},
            {"tag": "999", "label": "Sierra Bib ID", "value": row["external_sierra_id"] or "Native"},
        ]

        year_str = str(row["publication_year"] or "n.d.")
        citations = {
            "bibtex": (
                f"@book{{helmet_{row['id']},\n"
                f"  title = {{{row['title']}}},\n"
                f"  author = {{{row['creator']}}},\n"
                f"  year = {{{year_str}}},\n"
                f"  publisher = {{Helmet Consortium}}\n"
                f"}}"
            ),
            "ris": (
                f"TY  - BOOK\n"
                f"TI  - {row['title']}\n"
                f"AU  - {row['creator']}\n"
                f"PY  - {year_str}\n"
                f"SN  - {row['isbn_issn'] or ''}\n"
                f"ER  - "
            ),
        }

        return {
            "id": int(row["id"]),
            "external_sierra_id": row["external_sierra_id"],
            "title": row["title"],
            "creator": row["creator"],
            "format_scope": row["format_scope"],
            "format_label": LOC_FORMAT_SCOPES.get(row["format_scope"], row["format_scope"]),
            "language": row["language"],
            "publication_year": row["publication_year"],
            "isbn_issn": row["isbn_issn"],
            "department": row["department"],
            "genre": row["genre"],
            "shelfmark": row["shelfmark"],
            "subjects": subjects,
            "summary": row["summary"],
            "collection_slug": row["collection_slug"],
            "digital_url": row["digital_url"],
            "iiif_manifest_url": row["iiif_manifest_url"],
            "rights_statement": row["rights_statement"],
            "active_holds": int(holds_count),
            "holdings": holdings,
            "serial_issues": [dict(s) for s in serials],
            "marc21": marc21,
            "citations": citations,
            "feedback": {
                "average_rating": avg_rating,
                "rating_count": len(ratings),
                "comments": [dict(f) for f in feedback_rows],
            },
        }

    def list_collections(self) -> list[dict[str, Any]]:
        """List curated digital collections inspired by loc.gov/collections."""
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT c.*, COUNT(t.id) AS item_count
                FROM collections c
                LEFT JOIN titles t ON t.collection_slug = c.slug
                GROUP BY c.slug
                ORDER BY c.featured DESC, c.title ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def get_iiif_manifest(self, key: str) -> dict[str, Any]:
        """Return an IIIF Presentation-compatible manifest stub for digitized Helmet resources."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM titles WHERE external_sierra_id = ? OR CAST(id AS TEXT) = ?",
                (key, key),
            ).fetchone()
        if not row:
            raise NotFoundError(f"Resource {key!r} not found for IIIF manifest.")
        return {
            "@context": "http://iiif.io/api/presentation/3/context.json",
            "id": f"/iiif/{key}/manifest.json",
            "type": "Manifest",
            "label": {"en": [row["title"]]},
            "rights": row["rights_statement"],
            "metadata": [
                {"label": {"en": ["Creator"]}, "value": {"en": [row["creator"]]}},
                {"label": {"en": ["Format"]}, "value": {"en": [row["format_scope"]]}},
                {"label": {"en": ["Language"]}, "value": {"en": [row["language"]]}},
            ],
            "digital_resource": row["digital_url"],
        }
