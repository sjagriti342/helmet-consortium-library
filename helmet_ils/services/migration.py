"""Sierra ILS data migration pipeline (bibs/titles, items, patrons) with dry-run & audit."""

from __future__ import annotations

import json
from typing import Any

from helmet_ils.config import HELMET_MUNICIPALITIES
from helmet_ils.database import Database, utc_now_iso
from helmet_ils.models import ValidationError, normalize_format_scope, normalize_language


class SierraMigrationService:
    """Validates and imports Sierra ILS export payloads idempotently."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def migrate_sierra_export(
        self, payload: dict[str, Any], *, dry_run: bool = False
    ) -> dict[str, Any]:
        """Migrate Sierra bibs, items, and patrons with dry-run validation and audit logging."""
        if not isinstance(payload, dict):
            raise ValidationError("Sierra migration payload must be a JSON object.")

        bibs = payload.get("bibs", [])
        items = payload.get("items", [])
        patrons = payload.get("patrons", [])
        if not isinstance(bibs, list) or not isinstance(items, list) or not isinstance(patrons, list):
            raise ValidationError("Sierra payload keys 'bibs', 'items', and 'patrons' must be lists.")

        errors: list[str] = []
        bib_ids_in_payload: set[str] = set()
        for idx, b in enumerate(bibs):
            sid = str(b.get("sierra_bib_id", "")).strip()
            title = str(b.get("title", "")).strip()
            creator = str(b.get("creator", "")).strip()
            if not sid or not title or not creator:
                errors.append(f"bib[{idx}]: sierra_bib_id, title, and creator are required.")
                continue
            try:
                normalize_format_scope(b.get("format_scope", "books"))
                normalize_language(b.get("language", "fi"))
            except ValidationError as exc:
                errors.append(f"bib[{idx}] ({sid}): {exc}")
            bib_ids_in_payload.add(sid)

        for idx, p in enumerate(patrons):
            sid = str(p.get("sierra_patron_id", "")).strip()
            card = str(p.get("card_number", "")).strip()
            city = str(p.get("municipality", "")).strip()
            if not sid or not card or not p.get("full_name"):
                errors.append(f"patron[{idx}]: sierra_patron_id, card_number, and full_name are required.")
            if city not in HELMET_MUNICIPALITIES:
                errors.append(f"patron[{idx}] ({sid}): invalid Helmet municipality {city!r}.")

        for idx, it in enumerate(items):
            sid = str(it.get("sierra_item_id", "")).strip()
            bib_ref = str(it.get("sierra_bib_id", "")).strip()
            barcode = str(it.get("barcode", "")).strip()
            if not sid or not bib_ref or not barcode:
                errors.append(f"item[{idx}]: sierra_item_id, sierra_bib_id, and barcode are required.")

        report: dict[str, Any] = {
            "source_system": "Sierra ILS",
            "dry_run": dry_run,
            "counts": {
                "bibs_received": len(bibs),
                "items_received": len(items),
                "patrons_received": len(patrons),
                "bibs_imported": 0,
                "bibs_skipped_existing": 0,
                "items_imported": 0,
                "items_skipped_existing": 0,
                "patrons_imported": 0,
                "patrons_skipped_existing": 0,
            },
            "errors": errors,
            "status": "failed" if errors else ("validated" if dry_run else "completed"),
        }

        now = utc_now_iso()
        if errors or dry_run:
            with self.db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO migration_runs (source_system, dry_run, summary_json, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    ("Sierra ILS", 1 if dry_run else 0, json.dumps(report), now),
                )
            return report

        with self.db.transaction() as conn:
            for b in bibs:
                sid = str(b["sierra_bib_id"]).strip()
                existing = conn.execute(
                    "SELECT id FROM titles WHERE external_sierra_id = ?", (sid,)
                ).fetchone()
                if existing:
                    report["counts"]["bibs_skipped_existing"] += 1
                    continue
                conn.execute(
                    """
                    INSERT INTO titles (
                        external_sierra_id, title, creator, format_scope, language,
                        publication_year, isbn_issn, subjects_json, summary, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sid,
                        str(b["title"]).strip(),
                        str(b["creator"]).strip(),
                        normalize_format_scope(b.get("format_scope", "books")),
                        normalize_language(b.get("language", "fi")),
                        b.get("publication_year"),
                        str(b.get("isbn_issn", "")).strip(),
                        json.dumps(b.get("subjects", [])),
                        str(b.get("summary", "Migrated from Sierra ILS")).strip(),
                        now,
                    ),
                )
                report["counts"]["bibs_imported"] += 1

            for p in patrons:
                sid = str(p["sierra_patron_id"]).strip()
                card = str(p["card_number"]).strip()
                existing = conn.execute(
                    "SELECT id FROM patrons WHERE external_sierra_id = ? OR card_number = ?",
                    (sid, card),
                ).fetchone()
                if existing:
                    report["counts"]["patrons_skipped_existing"] += 1
                    continue
                branch = str(p.get("home_branch", "HEL-OODI")).strip().upper()
                b_ok = conn.execute("SELECT code FROM branches WHERE code = ?", (branch,)).fetchone()
                if not b_ok:
                    raise ValidationError(f"Unknown home_branch {branch!r} for Sierra patron {sid}.")
                conn.execute(
                    """
                    INSERT INTO patrons (
                        external_sierra_id, card_number, full_name, email,
                        municipality, home_branch, category, status, gdpr_consent, fines_eur, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        sid,
                        card,
                        str(p["full_name"]).strip(),
                        str(p.get("email", f"{card.lower()}@helmet.example.fi")).strip(),
                        str(p["municipality"]).strip(),
                        branch,
                        str(p.get("category", "adult")).strip().lower(),
                        str(p.get("status", "active")).strip().lower(),
                        float(p.get("fines_eur", 0.0)),
                        now,
                    ),
                )
                report["counts"]["patrons_imported"] += 1

            for it in items:
                sid = str(it["sierra_item_id"]).strip()
                barcode = str(it["barcode"]).strip()
                existing = conn.execute(
                    "SELECT id FROM items WHERE external_sierra_id = ? OR barcode = ?",
                    (sid, barcode),
                ).fetchone()
                if existing:
                    report["counts"]["items_skipped_existing"] += 1
                    continue
                title_row = conn.execute(
                    "SELECT id FROM titles WHERE external_sierra_id = ?",
                    (str(it["sierra_bib_id"]).strip(),),
                ).fetchone()
                if not title_row:
                    raise ValidationError(
                        f"Sierra item {sid} references unknown sierra_bib_id={it['sierra_bib_id']!r}."
                    )
                branch = str(it.get("branch", "HEL-OODI")).strip().upper()
                b_ok = conn.execute("SELECT code FROM branches WHERE code = ?", (branch,)).fetchone()
                if not b_ok:
                    raise ValidationError(f"Unknown branch {branch!r} for Sierra item {sid}.")
                conn.execute(
                    """
                    INSERT INTO items (
                        external_sierra_id, title_id, barcode, owning_branch,
                        current_branch, shelf_location, status, is_reference_only, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sid,
                        int(title_row["id"]),
                        barcode,
                        branch,
                        branch,
                        str(it.get("shelf_location", "General Stacks")).strip(),
                        str(it.get("status", "available")).strip().lower(),
                        1 if it.get("is_reference_only", False) else 0,
                        now,
                    ),
                )
                report["counts"]["items_imported"] += 1

            conn.execute(
                """
                INSERT INTO migration_runs (source_system, dry_run, summary_json, created_at)
                VALUES (?, 0, ?, ?)
                """,
                ("Sierra ILS", json.dumps(report), now),
            )
        return report

    def list_migration_runs(self) -> list[dict[str, Any]]:
        """List historical Sierra migration runs."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM migration_runs ORDER BY id DESC"
            ).fetchall()
        results = []
        for r in rows:
            d = dict(r)
            d["summary"] = json.loads(d.pop("summary_json"))
            results.append(d)
        return results
