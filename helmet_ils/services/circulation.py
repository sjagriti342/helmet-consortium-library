"""Circulation service: Patrons, PIN Login, Reading Lists, Loans, Renewals, Returns, and Holds."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from helmet_ils.config import AppConfig, HELMET_MUNICIPALITIES
from helmet_ils.database import Database, utc_now_iso
from helmet_ils.models import (
    ConflictError,
    NotFoundError,
    VALID_PATRON_CATEGORIES,
    VALID_PATRON_STATUSES,
    ValidationError,
    hash_pin,
    require_non_empty,
    verify_pin,
)


class CirculationService:
    """Handles customer accounts, loans, returns, renewals, reservations, lists, and saved searches."""

    def __init__(self, db: Database, config: AppConfig) -> None:
        self.db = db
        self.config = config

    @staticmethod
    def _sanitize_patron(row: Any) -> dict[str, Any]:
        d = dict(row)
        d.pop("pin_hash", None)
        return d

    def register_patron(
        self,
        *,
        card_number: str,
        full_name: str,
        email: str,
        municipality: str,
        home_branch: str,
        category: str = "adult",
        gdpr_consent: bool = True,
        pin: str = "1234",
        external_sierra_id: str | None = None,
    ) -> dict[str, Any]:
        """Register a new Helmet library customer."""
        clean_card = require_non_empty(card_number, "card_number")
        clean_name = require_non_empty(full_name, "full_name")
        clean_email = require_non_empty(email, "email")
        if "@" not in clean_email:
            raise ValidationError("Invalid email address.")
        clean_city = require_non_empty(municipality, "municipality")
        if clean_city not in HELMET_MUNICIPALITIES:
            raise ValidationError(
                f"Municipality must be one of {', '.join(HELMET_MUNICIPALITIES)}."
            )
        clean_branch = require_non_empty(home_branch, "home_branch").upper()
        clean_cat = category.strip().lower()
        if clean_cat not in VALID_PATRON_CATEGORIES:
            raise ValidationError(f"Unsupported patron category {category!r}.")
        if not gdpr_consent:
            raise ValidationError("GDPR consent is required to create a Helmet patron record.")
        pin_hash = hash_pin(pin)
        now = utc_now_iso()

        with self.db.transaction() as conn:
            b_row = conn.execute("SELECT code FROM branches WHERE code = ?", (clean_branch,)).fetchone()
            if not b_row:
                raise NotFoundError(f"Home branch {clean_branch!r} not found.")
            dup = conn.execute(
                "SELECT id FROM patrons WHERE card_number = ?", (clean_card,)
            ).fetchone()
            if dup:
                raise ValidationError(f"Patron card {clean_card!r} already exists.")
            cur = conn.execute(
                """
                INSERT INTO patrons (
                    external_sierra_id, card_number, full_name, email,
                    municipality, home_branch, category, status, gdpr_consent, fines_eur, pin_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', 1, 0.0, ?, ?)
                """,
                (
                    external_sierra_id,
                    clean_card,
                    clean_name,
                    clean_email,
                    clean_city,
                    clean_branch,
                    clean_cat,
                    pin_hash,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM patrons WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._sanitize_patron(row)

    def update_patron_status(self, patron_id: int, status: str) -> dict[str, Any]:
        """Update patron account status (active, blocked, expired)."""
        clean_status = status.strip().lower()
        if clean_status not in VALID_PATRON_STATUSES:
            raise ValidationError(f"Invalid patron status {status!r}.")
        with self.db.transaction() as conn:
            row = conn.execute("SELECT id FROM patrons WHERE id = ?", (patron_id,)).fetchone()
            if not row:
                raise NotFoundError(f"Patron id={patron_id} not found.")
            conn.execute("UPDATE patrons SET status = ? WHERE id = ?", (clean_status, patron_id))
            updated = conn.execute("SELECT * FROM patrons WHERE id = ?", (patron_id,)).fetchone()
        return self._sanitize_patron(updated)

    def list_patrons(self) -> list[dict[str, Any]]:
        """List registered Helmet patrons with active loan counts."""
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    p.*,
                    (SELECT COUNT(*) FROM loans l WHERE l.patron_id = p.id AND l.returned_at IS NULL) AS active_loans,
                    (SELECT COUNT(*) FROM reservations r WHERE r.patron_id = p.id AND r.status IN ('queued', 'ready_for_pickup')) AS active_holds
                FROM patrons p
                ORDER BY p.id DESC
                """
            ).fetchall()
        return [self._sanitize_patron(r) for r in rows]

    def authenticate_patron(self, *, card_number: str, pin: str) -> dict[str, Any]:
        """Verify Helmet Library Card + PIN and return patron account overview."""
        clean_card = require_non_empty(card_number, "card_number")
        clean_pin = require_non_empty(pin, "pin")
        with self.db.connect() as conn:
            patron = conn.execute(
                "SELECT * FROM patrons WHERE card_number = ?", (clean_card,)
            ).fetchone()
            if not patron or not verify_pin(clean_pin, patron["pin_hash"]):
                raise ConflictError("Invalid Helmet library card number or PIN.")
            pid = int(patron["id"])
            loans = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT l.*, i.barcode, t.title
                    FROM loans l
                    JOIN items i ON i.id = l.item_id
                    JOIN titles t ON t.id = i.title_id
                    WHERE l.patron_id = ? AND l.returned_at IS NULL
                    ORDER BY l.due_at ASC
                    """,
                    (pid,),
                ).fetchall()
            ]
            holds = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT r.*, t.title
                    FROM reservations r
                    JOIN titles t ON t.id = r.title_id
                    WHERE r.patron_id = ? AND r.status IN ('queued', 'ready_for_pickup', 'in_transit')
                    ORDER BY r.id DESC
                    """,
                    (pid,),
                ).fetchall()
            ]
        lists = self.list_reading_lists(card_number=clean_card)
        saved = self.list_saved_searches(card_number=clean_card)
        return {
            "patron": self._sanitize_patron(patron),
            "loans": loans,
            "reservations": holds,
            "reading_lists": lists,
            "saved_searches": saved,
        }

    def save_to_reading_list(
        self,
        *,
        card_number: str,
        title_id: int,
        list_name: str = "Favorites",
        notes: str = "",
    ) -> dict[str, Any]:
        """Save a catalog title to a patron's reading list (creating the list if needed)."""
        clean_card = require_non_empty(card_number, "card_number")
        clean_list = require_non_empty(list_name, "list_name")
        now = utc_now_iso()
        with self.db.transaction() as conn:
            patron = conn.execute(
                "SELECT id FROM patrons WHERE card_number = ?", (clean_card,)
            ).fetchone()
            if not patron:
                raise NotFoundError(f"Patron card {clean_card!r} not found.")
            title = conn.execute("SELECT id FROM titles WHERE id = ?", (title_id,)).fetchone()
            if not title:
                raise NotFoundError(f"Title id={title_id} not found.")

            rl = conn.execute(
                "SELECT id FROM reading_lists WHERE patron_id = ? AND name = ?",
                (patron["id"], clean_list),
            ).fetchone()
            if not rl:
                cur = conn.execute(
                    "INSERT INTO reading_lists (patron_id, name, created_at) VALUES (?, ?, ?)",
                    (patron["id"], clean_list, now),
                )
                list_id = int(cur.lastrowid)
            else:
                list_id = int(rl["id"])

            conn.execute(
                """
                INSERT OR IGNORE INTO reading_list_items (list_id, title_id, notes, added_at)
                VALUES (?, ?, ?, ?)
                """,
                (list_id, title_id, notes.strip(), now),
            )
            return {"list_id": list_id, "list_name": clean_list, "title_id": title_id}

    def list_reading_lists(self, *, card_number: str) -> list[dict[str, Any]]:
        """List a patron's reading lists and their saved titles."""
        clean_card = require_non_empty(card_number, "card_number")
        with self.db.connect() as conn:
            patron = conn.execute(
                "SELECT id FROM patrons WHERE card_number = ?", (clean_card,)
            ).fetchone()
            if not patron:
                raise NotFoundError(f"Patron card {clean_card!r} not found.")
            lists = conn.execute(
                "SELECT * FROM reading_lists WHERE patron_id = ? ORDER BY id DESC",
                (patron["id"],),
            ).fetchall()
            result = []
            for rl in lists:
                items = conn.execute(
                    """
                    SELECT rli.*, t.title, t.creator, t.format_scope
                    FROM reading_list_items rli
                    JOIN titles t ON t.id = rli.title_id
                    WHERE rli.list_id = ?
                    ORDER BY rli.id DESC
                    """,
                    (rl["id"],),
                ).fetchall()
                d = dict(rl)
                d["items"] = [dict(i) for i in items]
                result.append(d)
        return result

    def save_search(
        self,
        *,
        card_number: str,
        query: str = "",
        search_type: str = "allfields",
        format_scope: str = "everything",
        fa_param: str = "",
        alert_schedule: str = "none",
    ) -> dict[str, Any]:
        """Save a search query with optional Finna alert schedule (none/daily/weekly/monthly)."""
        clean_card = require_non_empty(card_number, "card_number")
        sched = (alert_schedule or "none").strip().lower()
        if sched not in {"none", "daily", "weekly", "monthly"}:
            raise ValidationError("alert_schedule must be none, daily, weekly, or monthly.")
        now = utc_now_iso()
        with self.db.transaction() as conn:
            patron = conn.execute(
                "SELECT id FROM patrons WHERE card_number = ?", (clean_card,)
            ).fetchone()
            if not patron:
                raise NotFoundError(f"Patron card {clean_card!r} not found.")
            cur = conn.execute(
                """
                INSERT INTO saved_searches (
                    patron_id, query, search_type, format_scope, fa_param, alert_schedule, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (patron["id"], query.strip(), search_type, format_scope, fa_param.strip(), sched, now),
            )
            row = conn.execute(
                "SELECT * FROM saved_searches WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return dict(row)

    def list_saved_searches(self, *, card_number: str) -> list[dict[str, Any]]:
        """List saved searches for a patron."""
        clean_card = require_non_empty(card_number, "card_number")
        with self.db.connect() as conn:
            patron = conn.execute(
                "SELECT id FROM patrons WHERE card_number = ?", (clean_card,)
            ).fetchone()
            if not patron:
                raise NotFoundError(f"Patron card {clean_card!r} not found.")
            rows = conn.execute(
                "SELECT * FROM saved_searches WHERE patron_id = ? ORDER BY id DESC",
                (patron["id"],),
            ).fetchall()
        return [dict(r) for r in rows]

    def checkout_item(
        self, *, barcode: str, card_number: str, branch_code: str
    ) -> dict[str, Any]:
        """Check out a physical/circulating item to a patron at a Helmet branch."""
        clean_barcode = require_non_empty(barcode, "barcode")
        clean_card = require_non_empty(card_number, "card_number")
        clean_branch = require_non_empty(branch_code, "branch_code").upper()
        now_dt = datetime.now(timezone.utc).replace(microsecond=0)
        now = now_dt.isoformat()

        with self.db.transaction() as conn:
            b_row = conn.execute("SELECT code FROM branches WHERE code = ?", (clean_branch,)).fetchone()
            if not b_row:
                raise NotFoundError(f"Checkout branch {clean_branch!r} not found.")

            patron = conn.execute(
                "SELECT * FROM patrons WHERE card_number = ?", (clean_card,)
            ).fetchone()
            if not patron:
                raise NotFoundError(f"Patron card {clean_card!r} not found.")
            if patron["status"] != "active":
                raise ConflictError(f"Patron {clean_card} cannot borrow while status is {patron['status']!r}.")

            active_loan_count = conn.execute(
                "SELECT COUNT(*) FROM loans WHERE patron_id = ? AND returned_at IS NULL",
                (patron["id"],),
            ).fetchone()[0]
            if active_loan_count >= self.config.max_loans_per_patron:
                raise ConflictError("Patron has reached maximum active loans limit.")

            item = conn.execute(
                """
                SELECT i.*, t.format_scope
                FROM items i
                JOIN titles t ON t.id = i.title_id
                WHERE i.barcode = ?
                """,
                (clean_barcode,),
            ).fetchone()
            if not item:
                raise NotFoundError(f"Item barcode {clean_barcode!r} not found.")
            if item["is_reference_only"]:
                raise ConflictError(f"Item {clean_barcode} is reference-only and cannot be loaned.")

            assigned_hold = None
            if item["status"] == "reserved_for_pickup":
                assigned_hold = conn.execute(
                    """
                    SELECT * FROM reservations
                    WHERE assigned_item_id = ? AND patron_id = ? AND status = 'ready_for_pickup'
                    """,
                    (item["id"], patron["id"]),
                ).fetchone()
                if not assigned_hold:
                    raise ConflictError(
                        f"Item {clean_barcode} is currently reserved for another patron."
                    )
            elif item["status"] != "available":
                raise ConflictError(
                    f"Item {clean_barcode} is not available for loan (status={item['status']!r})."
                )

            loan_days = (
                self.config.magazine_loan_days
                if item["format_scope"] == "periodicals"
                else self.config.default_loan_days
            )
            due_at = (now_dt + timedelta(days=loan_days)).isoformat()

            cur = conn.execute(
                """
                INSERT INTO loans (item_id, patron_id, checkout_branch, checked_out_at, due_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (item["id"], patron["id"], clean_branch, now, due_at),
            )
            conn.execute(
                "UPDATE items SET status = 'on_loan', current_branch = ?, updated_at = ? WHERE id = ?",
                (clean_branch, now, item["id"]),
            )
            if assigned_hold:
                conn.execute(
                    "UPDATE reservations SET status = 'fulfilled' WHERE id = ?",
                    (assigned_hold["id"],),
                )

            loan = conn.execute("SELECT * FROM loans WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(loan)

    def renew_loan(self, loan_id: int) -> dict[str, Any]:
        """Extend a loan's due date unless renewal cap or an active reservation queue blocks it."""
        with self.db.transaction() as conn:
            loan = conn.execute(
                """
                SELECT l.*, i.title_id, t.format_scope
                FROM loans l
                JOIN items i ON i.id = l.item_id
                JOIN titles t ON t.id = i.title_id
                WHERE l.id = ?
                """,
                (loan_id,),
            ).fetchone()
            if not loan:
                raise NotFoundError(f"Loan id={loan_id} not found.")
            if loan["returned_at"] is not None:
                raise ConflictError("Cannot renew a loan that has already been returned.")
            if int(loan["renewal_count"]) >= self.config.max_renewals_per_loan:
                raise ConflictError("Maximum renewal limit reached for this loan.")

            waiting_holds = conn.execute(
                "SELECT COUNT(*) FROM reservations WHERE title_id = ? AND status = 'queued'",
                (loan["title_id"],),
            ).fetchone()[0]
            if waiting_holds > 0:
                raise ConflictError("Loan cannot be renewed because another patron has reserved this title.")

            loan_days = (
                self.config.magazine_loan_days
                if loan["format_scope"] == "periodicals"
                else self.config.default_loan_days
            )
            new_due = (
                datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=loan_days)
            ).isoformat()
            conn.execute(
                "UPDATE loans SET due_at = ?, renewal_count = renewal_count + 1 WHERE id = ?",
                (new_due, loan_id),
            )
            updated = conn.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
        return dict(updated)

    def return_item(self, *, barcode: str, return_branch: str) -> dict[str, Any]:
        """Return a loaned item, assigning it to the oldest queued consortium hold if present."""
        clean_barcode = require_non_empty(barcode, "barcode")
        clean_branch = require_non_empty(return_branch, "return_branch").upper()
        now = utc_now_iso()

        with self.db.transaction() as conn:
            b_row = conn.execute("SELECT code FROM branches WHERE code = ?", (clean_branch,)).fetchone()
            if not b_row:
                raise NotFoundError(f"Return branch {clean_branch!r} not found.")
            item = conn.execute("SELECT * FROM items WHERE barcode = ?", (clean_barcode,)).fetchone()
            if not item:
                raise NotFoundError(f"Item barcode {clean_barcode!r} not found.")

            active_loan = conn.execute(
                "SELECT * FROM loans WHERE item_id = ? AND returned_at IS NULL",
                (item["id"],),
            ).fetchone()
            if not active_loan:
                raise ConflictError(f"Item {clean_barcode} has no active loan.")

            conn.execute(
                "UPDATE loans SET returned_at = ?, return_branch = ? WHERE id = ?",
                (now, clean_branch, active_loan["id"]),
            )

            next_hold = conn.execute(
                """
                SELECT * FROM reservations
                WHERE title_id = ? AND status = 'queued'
                ORDER BY created_at ASC, id ASC
                LIMIT 1
                """,
                (item["title_id"],),
            ).fetchone()

            assigned_hold_id = None
            if next_hold:
                pickup_branch = next_hold["pickup_branch"]
                new_item_status = (
                    "reserved_for_pickup" if pickup_branch == clean_branch else "in_transit"
                )
                hold_status = "ready_for_pickup" if pickup_branch == clean_branch else "in_transit"
                expires_at = (
                    datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=7)
                ).isoformat()
                conn.execute(
                    """
                    UPDATE reservations
                    SET status = ?, assigned_item_id = ?, expires_at = ?
                    WHERE id = ?
                    """,
                    (hold_status, item["id"], expires_at, next_hold["id"]),
                )
                assigned_hold_id = int(next_hold["id"])
            else:
                new_item_status = (
                    "available" if item["owning_branch"] == clean_branch else "in_transit"
                )

            conn.execute(
                "UPDATE items SET status = ?, current_branch = ?, updated_at = ? WHERE id = ?",
                (new_item_status, clean_branch, now, item["id"]),
            )

        return {
            "loan_id": int(active_loan["id"]),
            "barcode": clean_barcode,
            "returned_at": now,
            "return_branch": clean_branch,
            "new_item_status": new_item_status,
            "assigned_reservation_id": assigned_hold_id,
        }

    def create_reservation(
        self, *, title_id: int, card_number: str, pickup_branch: str
    ) -> dict[str, Any]:
        """Place a consortium-wide reservation (hold) with chosen Helmet pickup library."""
        clean_card = require_non_empty(card_number, "card_number")
        clean_branch = require_non_empty(pickup_branch, "pickup_branch").upper()
        now = utc_now_iso()

        with self.db.transaction() as conn:
            t_row = conn.execute("SELECT id FROM titles WHERE id = ?", (title_id,)).fetchone()
            if not t_row:
                raise NotFoundError(f"Title id={title_id} not found.")
            b_row = conn.execute("SELECT code FROM branches WHERE code = ?", (clean_branch,)).fetchone()
            if not b_row:
                raise NotFoundError(f"Pickup branch {clean_branch!r} not found.")
            patron = conn.execute(
                "SELECT * FROM patrons WHERE card_number = ?", (clean_card,)
            ).fetchone()
            if not patron:
                raise NotFoundError(f"Patron card {clean_card!r} not found.")
            if patron["status"] != "active":
                raise ConflictError("Blocked or expired patrons cannot place reservations.")

            dup = conn.execute(
                """
                SELECT id FROM reservations
                WHERE title_id = ? AND patron_id = ? AND status IN ('queued', 'ready_for_pickup', 'in_transit')
                """,
                (title_id, patron["id"]),
            ).fetchone()
            if dup:
                raise ConflictError("Patron already has an active reservation for this title.")

            cur = conn.execute(
                """
                INSERT INTO reservations (title_id, patron_id, pickup_branch, status, created_at)
                VALUES (?, ?, ?, 'queued', ?)
                """,
                (title_id, patron["id"], clean_branch, now),
            )
            row = conn.execute("SELECT * FROM reservations WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def cancel_reservation(self, reservation_id: int) -> dict[str, Any]:
        """Cancel an active reservation and free any assigned item back to available."""
        now = utc_now_iso()
        with self.db.transaction() as conn:
            res = conn.execute(
                "SELECT * FROM reservations WHERE id = ?", (reservation_id,)
            ).fetchone()
            if not res:
                raise NotFoundError(f"Reservation id={reservation_id} not found.")
            if res["status"] in {"cancelled", "fulfilled"}:
                raise ConflictError(f"Reservation is already {res['status']!r}.")
            conn.execute(
                "UPDATE reservations SET status = 'cancelled' WHERE id = ?", (reservation_id,)
            )
            if res["assigned_item_id"] is not None:
                conn.execute(
                    "UPDATE items SET status = 'available', updated_at = ? WHERE id = ?",
                    (now, res["assigned_item_id"]),
                )
            updated = conn.execute(
                "SELECT * FROM reservations WHERE id = ?", (reservation_id,)
            ).fetchone()
        return dict(updated)

    def list_active_loans(self) -> list[dict[str, Any]]:
        """List all currently active loans across Helmet branches."""
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT l.*, i.barcode, t.title, p.card_number, p.full_name
                FROM loans l
                JOIN items i ON i.id = l.item_id
                JOIN titles t ON t.id = i.title_id
                JOIN patrons p ON p.id = l.patron_id
                WHERE l.returned_at IS NULL
                ORDER BY l.due_at ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def list_reservations(self) -> list[dict[str, Any]]:
        """List reservations across Helmet branches."""
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT r.*, t.title, p.card_number, p.full_name
                FROM reservations r
                JOIN titles t ON t.id = r.title_id
                JOIN patrons p ON p.id = r.patron_id
                ORDER BY r.id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]
