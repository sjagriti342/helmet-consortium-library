"""Tests for UC-05 (Magazines/Serials) and UC-06 (Acquisitions & Budget Guardrails)."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from helmet_ils.config import AppConfig
from helmet_ils.server import HelmetApplication


class TestSerialsAndAcquisitions(unittest.TestCase):
    """Covers UC-05 and UC-06."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmp_dir.name) / "test_serials_acq.db")
        self.app = HelmetApplication(AppConfig(db_path=db_path), seed_demo=True)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_uc05_serial_checkin_duplicate_guard_and_magazine_loan_period(self) -> None:
        payload = {
            "title_id": 4,
            "issn": "0355-2047",
            "volume": "Vol. 43",
            "issue_number": "No. 1",
            "published_date": "2026-12-25",
            "branch_code": "KAU-MAIN",
            "loanable": True,
        }
        st1, _, _ = self.app.handle_request("POST", "/api/serials/checkin", json.dumps(payload).encode())
        self.assertEqual(st1, 201)

        # Duplicate check-in fails cleanly
        st_dup, _, _ = self.app.handle_request("POST", "/api/serials/checkin", json.dumps(payload).encode())
        self.assertEqual(st_dup, 400)

        # Periodical item loan duration is 14 days vs 28 days for books
        mag_loan = self.app.circulation.checkout_item(
            barcode="KAU-000401", card_number="HELMET-1003", branch_code="KAU-MAIN"
        )
        book_loan = self.app.circulation.checkout_item(
            barcode="HEL-000101", card_number="HELMET-1001", branch_code="HEL-OODI"
        )
        mag_days = (
            datetime.fromisoformat(mag_loan["due_at"]) - datetime.fromisoformat(mag_loan["checked_out_at"])
        ).days
        book_days = (
            datetime.fromisoformat(book_loan["due_at"]) - datetime.fromisoformat(book_loan["checked_out_at"])
        ).days
        self.assertEqual(mag_days, 14)
        self.assertEqual(book_days, 28)

    def test_uc06_acquisitions_budget_guardrail_and_receiving_into_catalog(self) -> None:
        # Over-budget order fails with 409 Conflict
        over_budget = {
            "po_number": "PO-OVER-1",
            "vendor_id": 1,
            "fund_id": 1,
            "lines": [
                {
                    "title_name": "Expensive Collection",
                    "creator": "Archive Press",
                    "target_branch": "HEL-OODI",
                    "quantity": 1000,
                    "unit_price_eur": 1000.0,
                }
            ],
        }
        st_over, _, _ = self.app.handle_request(
            "POST", "/api/acquisitions/orders", json.dumps(over_budget).encode()
        )
        self.assertEqual(st_over, 409)

        # Valid order succeeds and updates fund spend
        valid_po = {
            "po_number": "PO-HEL-2026-42",
            "vendor_id": 1,
            "fund_id": 1,
            "lines": [
                {
                    "title_name": "Suomi Architecture Yearbook 2026",
                    "creator": "Museum of Finnish Architecture",
                    "format_scope": "books",
                    "language": "en",
                    "target_branch": "HEL-OODI",
                    "quantity": 2,
                    "unit_price_eur": 45.0,
                }
            ],
        }
        st_po, _, raw_po = self.app.handle_request(
            "POST", "/api/acquisitions/orders", json.dumps(valid_po).encode()
        )
        self.assertEqual(st_po, 201)
        po = json.loads(raw_po.decode())

        # Receive PO -> creates catalog title + 2 searchable items
        st_rec, _, raw_rec = self.app.handle_request(
            "POST", f"/api/acquisitions/orders/{po['id']}/receive", b"{}"
        )
        self.assertEqual(st_rec, 200)
        rec = json.loads(raw_rec.decode())
        self.assertEqual(rec["status"], "received")
        self.assertEqual(len(rec["created_barcodes"]), 2)

        # Verify newly received material is searchable
        search_res = self.app.discovery.search(query="Yearbook 2026")
        self.assertEqual(search_res["pagination"]["total_results"], 1)
        self.assertEqual(search_res["results"][0]["total_copies"], 2)


if __name__ == "__main__":
    unittest.main()
