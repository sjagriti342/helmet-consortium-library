"""Patron services: Ask a Librarian, branches with open status, events, ratings, acquisition requests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from helmet_ils.config import AppConfig
from helmet_ils.database import Database, utc_now_iso
from helmet_ils.models import (
    HealthSnapshot,
    NotFoundError,
    ValidationError,
    normalize_format_scope,
    require_non_empty,
)


def _compute_is_open(opening_hours: str) -> bool:
    """Determine if a branch is currently open in Helsinki local time (UTC+2)."""
    if "-" not in opening_hours:
        return False
    try:
        start_s, end_s = opening_hours.split("-", 1)
        sh, sm = [int(x) for x in start_s.strip().split(":")]
        eh, em = [int(x) for x in end_s.strip().split(":")]
        helsinki_now = datetime.now(timezone(timedelta(hours=2)))
        cur_minutes = helsinki_now.hour * 60 + helsinki_now.minute
        return (sh * 60 + sm) <= cur_minutes < (eh * 60 + em)
    except (ValueError, TypeError):
        return False


class PatronServices:
    """Handles reference requests, branches, events, feedback ratings, and acquisition requests."""

    def __init__(self, db: Database, config: AppConfig) -> None:
        self.db = db
        self.config = config

    def submit_reference_ticket(
        self, *, patron_name: str, patron_email: str, city: str, topic: str, question: str
    ) -> dict[str, Any]:
        """Create an Ask a Librarian ticket."""
        clean_name = require_non_empty(patron_name, "patron_name")
        clean_email = require_non_empty(patron_email, "patron_email")
        if "@" not in clean_email:
            raise ValidationError("Invalid patron_email.")
        clean_city = require_non_empty(city, "city")
        clean_topic = require_non_empty(topic, "topic")
        clean_question = require_non_empty(question, "question")
        now = utc_now_iso()

        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO reference_tickets (
                    patron_name, patron_email, city, topic, question, status, created_at
                ) VALUES (?, ?, ?, ?, ?, 'open', ?)
                """,
                (clean_name, clean_email, clean_city, clean_topic, clean_question, now),
            )
            row = conn.execute(
                "SELECT * FROM reference_tickets WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return dict(row)

    def list_reference_tickets(self) -> list[dict[str, Any]]:
        """List Ask a Librarian inquiries."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reference_tickets ORDER BY id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def list_notices(self) -> list[dict[str, Any]]:
        """List active service and holiday operating-hour notices."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM notices WHERE active = 1 ORDER BY id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def list_branches(self) -> list[dict[str, Any]]:
        """List Helmet Consortium library branches with live Open/Closed status."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM branches ORDER BY city, code"
            ).fetchall()
        branches = []
        for r in rows:
            d = dict(r)
            d["is_open_now"] = _compute_is_open(d["opening_hours"])
            branches.append(d)
        return branches

    def list_events(self, category: str | None = None, query: str = "") -> list[dict[str, Any]]:
        """List library events across Helmet branches (modeled on helmet.finna.fi Events)."""
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT e.*, b.name AS branch_name
                FROM events e
                JOIN branches b ON b.code = e.branch_code
                ORDER BY e.event_date ASC, e.start_time ASC
                """
            ).fetchall()
        cat_clean = (category or "").strip().lower()
        q_clean = query.strip().lower()
        out = []
        for r in rows:
            d = dict(r)
            if cat_clean and cat_clean != "all" and d["category"].lower() != cat_clean:
                continue
            if q_clean and q_clean not in f"{d['title']} {d['city']} {d['branch_name']} {d['description']}".lower():
                continue
            out.append(d)
        return out

    def add_item_feedback(
        self, *, title_id: int, patron_name: str, rating: int | None = None, comment: str = ""
    ) -> dict[str, Any]:
        """Add a 1-5 Finna star rating and/or comment to a catalog title."""
        clean_name = require_non_empty(patron_name, "patron_name")
        if rating is not None:
            try:
                rating = int(rating)
            except (TypeError, ValueError) as exc:
                raise ValidationError("rating must be an integer between 1 and 5.") from exc
            if not (1 <= rating <= 5):
                raise ValidationError("rating must be between 1 and 5.")
        clean_comment = comment.strip()
        if rating is None and not clean_comment:
            raise ValidationError("Provide either a star rating (1-5) or a comment.")
        now = utc_now_iso()
        with self.db.transaction() as conn:
            t_row = conn.execute("SELECT id FROM titles WHERE id = ?", (title_id,)).fetchone()
            if not t_row:
                raise NotFoundError(f"Title id={title_id} not found.")
            cur = conn.execute(
                """
                INSERT INTO item_feedback (title_id, patron_name, rating, comment, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (title_id, clean_name, rating, clean_comment, now),
            )
            row = conn.execute(
                "SELECT * FROM item_feedback WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return dict(row)

    def submit_acquisition_request(
        self,
        *,
        requester_name: str,
        requester_email: str,
        title_name: str,
        creator: str,
        format_scope: str = "books",
        isbn_issn: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        """Submit a customer purchase request (modeled on Helmet Finna AcquisitionRequest)."""
        clean_name = require_non_empty(requester_name, "requester_name")
        clean_email = require_non_empty(requester_email, "requester_email")
        if "@" not in clean_email:
            raise ValidationError("Invalid requester_email.")
        clean_title = require_non_empty(title_name, "title_name")
        clean_creator = require_non_empty(creator, "creator")
        scope = normalize_format_scope(format_scope)
        now = utc_now_iso()

        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO acquisition_requests (
                    requester_name, requester_email, title_name, creator,
                    format_scope, isbn_issn, notes, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'submitted', ?)
                """,
                (
                    clean_name,
                    clean_email,
                    clean_title,
                    clean_creator,
                    scope,
                    isbn_issn.strip(),
                    notes.strip(),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM acquisition_requests WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return dict(row)

    def list_acquisition_requests(self) -> list[dict[str, Any]]:
        """List customer acquisition requests."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM acquisition_requests ORDER BY id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def health_snapshot(self) -> HealthSnapshot:
        """Return operational health and deployment mode status."""
        with self.db.connect() as conn:
            title_count = int(conn.execute("SELECT COUNT(*) FROM titles").fetchone()[0])
            item_count = int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0])
            patron_count = int(conn.execute("SELECT COUNT(*) FROM patrons").fetchone()[0])
        return HealthSnapshot(
            status="ok",
            deploy_mode=self.config.deploy_mode,
            consortium=self.config.consortium_name,
            database_ok=True,
            title_count=title_count,
            item_count=item_count,
            patron_count=patron_count,
        )
