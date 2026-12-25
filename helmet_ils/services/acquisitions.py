"""Acquisitions module: vendors, municipal budget funds, purchase orders, and receiving."""

from __future__ import annotations

from typing import Any

from helmet_ils.database import Database, utc_now_iso
from helmet_ils.models import (
    ConflictError,
    NotFoundError,
    ValidationError,
    normalize_format_scope,
    normalize_language,
    parse_positive_int,
    require_non_empty,
)
from helmet_ils.services.catalog import CatalogService


class AcquisitionsService:
    """Manages library material procurement, municipal funds, and catalog receiving."""

    def __init__(self, db: Database, catalog: CatalogService) -> None:
        self.db = db
        self.catalog = catalog

    def create_purchase_order(
        self,
        *,
        po_number: str,
        vendor_id: int,
        fund_id: int,
        lines: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Create a purchase order with validated municipal budget fund encumbrance."""
        clean_po = require_non_empty(po_number, "po_number")
        if not lines:
            raise ValidationError("Purchase order must include at least one order line.")
        now = utc_now_iso()

        validated_lines: list[dict[str, Any]] = []
        total_cost = 0.0
        for line in lines:
            qty = parse_positive_int(line.get("quantity"), "quantity")
            try:
                price = float(line.get("unit_price_eur", 0))
            except (TypeError, ValueError) as exc:
                raise ValidationError("unit_price_eur must be numeric.") from exc
            if price < 0:
                raise ValidationError("unit_price_eur cannot be negative.")
            total_cost += qty * price
            validated_lines.append(
                {
                    "title_name": require_non_empty(line.get("title_name"), "title_name"),
                    "creator": require_non_empty(line.get("creator"), "creator"),
                    "format_scope": normalize_format_scope(line.get("format_scope", "books")),
                    "isbn_issn": str(line.get("isbn_issn", "")).strip(),
                    "language": normalize_language(line.get("language", "fi")),
                    "target_branch": require_non_empty(line.get("target_branch"), "target_branch").upper(),
                    "quantity": qty,
                    "unit_price_eur": price,
                }
            )

        with self.db.transaction() as conn:
            vendor = conn.execute("SELECT id FROM vendors WHERE id = ?", (vendor_id,)).fetchone()
            if not vendor:
                raise NotFoundError(f"Vendor id={vendor_id} not found.")
            fund = conn.execute("SELECT * FROM budget_funds WHERE id = ?", (fund_id,)).fetchone()
            if not fund:
                raise NotFoundError(f"Budget fund id={fund_id} not found.")
            remaining = float(fund["allocated_eur"]) - float(fund["spent_eur"])
            if total_cost > remaining:
                raise ConflictError(
                    f"Order total {total_cost:.2f} EUR exceeds remaining fund balance {remaining:.2f} EUR."
                )
            dup = conn.execute(
                "SELECT id FROM purchase_orders WHERE po_number = ?", (clean_po,)
            ).fetchone()
            if dup:
                raise ValidationError(f"Purchase order {clean_po!r} already exists.")

            for vl in validated_lines:
                b_row = conn.execute(
                    "SELECT code FROM branches WHERE code = ?", (vl["target_branch"],)
                ).fetchone()
                if not b_row:
                    raise NotFoundError(f"Target branch {vl['target_branch']!r} not found.")

            cur = conn.execute(
                """
                INSERT INTO purchase_orders (po_number, vendor_id, fund_id, status, created_at)
                VALUES (?, ?, ?, 'ordered', ?)
                """,
                (clean_po, vendor_id, fund_id, now),
            )
            po_id = int(cur.lastrowid)
            for vl in validated_lines:
                conn.execute(
                    """
                    INSERT INTO purchase_order_lines (
                        po_id, title_name, creator, format_scope, isbn_issn,
                        language, target_branch, quantity, unit_price_eur
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        po_id,
                        vl["title_name"],
                        vl["creator"],
                        vl["format_scope"],
                        vl["isbn_issn"],
                        vl["language"],
                        vl["target_branch"],
                        vl["quantity"],
                        vl["unit_price_eur"],
                    ),
                )

            conn.execute(
                "UPDATE budget_funds SET spent_eur = spent_eur + ? WHERE id = ?",
                (total_cost, fund_id),
            )

        return self.get_purchase_order(po_id)

    def receive_purchase_order(self, po_id: int) -> dict[str, Any]:
        """Receive an ordered PO, auto-creating catalog titles and branch items."""
        now = utc_now_iso()
        with self.db.transaction() as conn:
            po = conn.execute("SELECT * FROM purchase_orders WHERE id = ?", (po_id,)).fetchone()
            if not po:
                raise NotFoundError(f"Purchase order id={po_id} not found.")
            if po["status"] == "received":
                raise ConflictError(f"Purchase order {po['po_number']} is already received.")
            lines = conn.execute(
                "SELECT * FROM purchase_order_lines WHERE po_id = ?", (po_id,)
            ).fetchall()

        created_items: list[str] = []
        for idx, line in enumerate(lines, start=1):
            created_title = self.catalog.create_title(
                title=line["title_name"],
                creator=line["creator"],
                format_scope=line["format_scope"],
                language=line["language"],
                isbn_issn=line["isbn_issn"],
                summary=f"Acquired via PO #{po_id}",
            )
            for copy_num in range(1, int(line["quantity"]) + 1):
                barcode = f"ACQ-{po_id}-{idx}-{copy_num}"
                self.catalog.add_item(
                    title_id=created_title["id"],
                    barcode=barcode,
                    owning_branch=line["target_branch"],
                    shelf_location="New Arrivals",
                )
                created_items.append(barcode)

        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE purchase_orders SET status = 'received', received_at = ? WHERE id = ?",
                (now, po_id),
            )
            conn.execute(
                "UPDATE purchase_order_lines SET received_quantity = quantity WHERE po_id = ?",
                (po_id,),
            )

        result = self.get_purchase_order(po_id)
        result["created_barcodes"] = created_items
        return result

    def get_purchase_order(self, po_id: int) -> dict[str, Any]:
        """Retrieve a purchase order with its lines, vendor, and fund."""
        with self.db.connect() as conn:
            po = conn.execute(
                """
                SELECT po.*, v.name AS vendor_name, f.code AS fund_code, f.city
                FROM purchase_orders po
                JOIN vendors v ON v.id = po.vendor_id
                JOIN budget_funds f ON f.id = po.fund_id
                WHERE po.id = ?
                """,
                (po_id,),
            ).fetchone()
            if not po:
                raise NotFoundError(f"Purchase order id={po_id} not found.")
            lines = conn.execute(
                "SELECT * FROM purchase_order_lines WHERE po_id = ? ORDER BY id", (po_id,)
            ).fetchall()
        data = dict(po)
        data["lines"] = [dict(l) for l in lines]
        return data

    def list_overview(self) -> dict[str, Any]:
        """Return vendors, municipal budget funds, and purchase orders."""
        with self.db.connect() as conn:
            vendors = [dict(r) for r in conn.execute("SELECT * FROM vendors ORDER BY name").fetchall()]
            funds = [dict(r) for r in conn.execute("SELECT * FROM budget_funds ORDER BY city, code").fetchall()]
            pos = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT po.*, v.name AS vendor_name, f.code AS fund_code
                    FROM purchase_orders po
                    JOIN vendors v ON v.id = po.vendor_id
                    JOIN budget_funds f ON f.id = po.fund_id
                    ORDER BY po.id DESC
                    """
                ).fetchall()
            ]
        return {"vendors": vendors, "funds": funds, "purchase_orders": pos}
