"""Catalog management for titles, physical/digital items, and magazine/serial issues."""

from __future__ import annotations

import json
from typing import Any

from helmet_ils.database import Database, utc_now_iso
from helmet_ils.models import (
    NotFoundError,
    VALID_ITEM_STATUSES,
    ValidationError,
    normalize_format_scope,
    normalize_language,
    require_non_empty,
)


class CatalogService:
    """Manages bibliographic titles, physical/digital items, and serial issues."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def create_title(
        self,
        *,
        title: str,
        creator: str,
        format_scope: str = "books",
        language: str = "fi",
        publication_year: int | None = None,
        isbn_issn: str = "",
        subjects: list[str] | None = None,
        summary: str = "",
        collection_slug: str | None = None,
        digital_url: str = "",
        iiif_manifest_url: str = "",
        rights_statement: str = "In Copyright - Educational Use",
        external_sierra_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a bibliographic title in the Helmet union catalog."""
        clean_title = require_non_empty(title, "title")
        clean_creator = require_non_empty(creator, "creator")
        scope = normalize_format_scope(format_scope)
        lang = normalize_language(language)
        if publication_year is not None and not (1000 <= int(publication_year) <= 2100):
            raise ValidationError("publication_year must be between 1000 and 2100.")
        clean_subjects = [s.strip() for s in (subjects or []) if s and s.strip()]
        now = utc_now_iso()

        with self.db.transaction() as conn:
            if collection_slug:
                col = conn.execute(
                    "SELECT slug FROM collections WHERE slug = ?", (collection_slug,)
                ).fetchone()
                if not col:
                    raise NotFoundError(f"Collection {collection_slug!r} does not exist.")
            cur = conn.execute(
                """
                INSERT INTO titles (
                    external_sierra_id, title, creator, format_scope, language,
                    publication_year, isbn_issn, subjects_json, summary,
                    collection_slug, digital_url, iiif_manifest_url,
                    rights_statement, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    external_sierra_id,
                    clean_title,
                    clean_creator,
                    scope,
                    lang,
                    publication_year,
                    isbn_issn.strip(),
                    json.dumps(clean_subjects),
                    summary.strip(),
                    collection_slug,
                    digital_url.strip(),
                    iiif_manifest_url.strip(),
                    rights_statement.strip() or "In Copyright - Educational Use",
                    now,
                ),
            )
            title_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM titles WHERE id = ?", (title_id,)).fetchone()
        return self._title_row_to_dict(row)

    def add_item(
        self,
        *,
        title_id: int,
        barcode: str,
        owning_branch: str,
        shelf_location: str = "General Stacks",
        status: str = "available",
        is_reference_only: bool = False,
        external_sierra_id: str | None = None,
    ) -> dict[str, Any]:
        """Register a physical or digital item copy at a Helmet branch."""
        clean_barcode = require_non_empty(barcode, "barcode")
        clean_branch = require_non_empty(owning_branch, "owning_branch").upper()
        clean_status = status.strip().lower()
        if clean_status not in VALID_ITEM_STATUSES:
            raise ValidationError(f"Invalid item status {status!r}.")
        now = utc_now_iso()

        with self.db.transaction() as conn:
            title_row = conn.execute("SELECT id FROM titles WHERE id = ?", (title_id,)).fetchone()
            if not title_row:
                raise NotFoundError(f"Title id={title_id} not found.")
            branch_row = conn.execute(
                "SELECT code FROM branches WHERE code = ?", (clean_branch,)
            ).fetchone()
            if not branch_row:
                raise NotFoundError(f"Branch {clean_branch!r} not found.")
            existing_bc = conn.execute(
                "SELECT id FROM items WHERE barcode = ?", (clean_barcode,)
            ).fetchone()
            if existing_bc:
                raise ValidationError(f"Item barcode {clean_barcode!r} already exists.")

            cur = conn.execute(
                """
                INSERT INTO items (
                    external_sierra_id, title_id, barcode, owning_branch,
                    current_branch, shelf_location, status, is_reference_only, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    external_sierra_id,
                    title_id,
                    clean_barcode,
                    clean_branch,
                    clean_branch,
                    shelf_location.strip() or "General Stacks",
                    clean_status,
                    1 if is_reference_only else 0,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM items WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def check_in_serial_issue(
        self,
        *,
        title_id: int,
        issn: str,
        volume: str,
        issue_number: str,
        published_date: str,
        branch_code: str,
        loanable: bool = True,
    ) -> dict[str, Any]:
        """Check in a magazine/periodical issue at a Helmet branch."""
        clean_issn = require_non_empty(issn, "issn")
        clean_vol = require_non_empty(volume, "volume")
        clean_issue = require_non_empty(issue_number, "issue_number")
        clean_date = require_non_empty(published_date, "published_date")
        clean_branch = require_non_empty(branch_code, "branch_code").upper()
        now = utc_now_iso()

        with self.db.transaction() as conn:
            t_row = conn.execute("SELECT id FROM titles WHERE id = ?", (title_id,)).fetchone()
            if not t_row:
                raise NotFoundError(f"Title id={title_id} not found.")
            b_row = conn.execute("SELECT code FROM branches WHERE code = ?", (clean_branch,)).fetchone()
            if not b_row:
                raise NotFoundError(f"Branch {clean_branch!r} not found.")
            dup = conn.execute(
                """
                SELECT id FROM serial_issues
                WHERE title_id = ? AND volume = ? AND issue_number = ? AND branch_code = ?
                """,
                (title_id, clean_vol, clean_issue, clean_branch),
            ).fetchone()
            if dup:
                raise ValidationError(
                    f"Serial issue {clean_vol} / {clean_issue} is already checked in at {clean_branch}."
                )
            cur = conn.execute(
                """
                INSERT INTO serial_issues (
                    title_id, issn, volume, issue_number, published_date,
                    branch_code, received_at, loanable
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    title_id,
                    clean_issn,
                    clean_vol,
                    clean_issue,
                    clean_date,
                    clean_branch,
                    now,
                    1 if loanable else 0,
                ),
            )
            row = conn.execute("SELECT * FROM serial_issues WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def list_serial_issues(self, title_id: int | None = None) -> list[dict[str, Any]]:
        """List checked-in magazine/periodical issues."""
        with self.db.connect() as conn:
            if title_id is not None:
                rows = conn.execute(
                    """
                    SELECT s.*, t.title AS series_title, b.name AS branch_name, b.city
                    FROM serial_issues s
                    JOIN titles t ON t.id = s.title_id
                    JOIN branches b ON b.code = s.branch_code
                    WHERE s.title_id = ?
                    ORDER BY s.published_date DESC, s.id DESC
                    """,
                    (title_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT s.*, t.title AS series_title, b.name AS branch_name, b.city
                    FROM serial_issues s
                    JOIN titles t ON t.id = s.title_id
                    JOIN branches b ON b.code = s.branch_code
                    ORDER BY s.published_date DESC, s.id DESC
                    """
                ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _title_row_to_dict(row: Any) -> dict[str, Any]:
        d = dict(row)
        d["subjects"] = json.loads(d.pop("subjects_json", "[]") or "[]")
        return d
