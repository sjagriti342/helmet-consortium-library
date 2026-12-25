"""Tests for UC-03 (Circulation & Inter-City Holds) and UC-04 (Boundaries & Patron Status)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from helmet_ils.config import AppConfig
from helmet_ils.models import ConflictError, ValidationError
from helmet_ils.server import HelmetApplication


class TestCirculationAndHolds(unittest.TestCase):
    """Covers UC-03 and UC-04 with real transactions."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmp_dir.name) / "test_circ.db")
        self.app = HelmetApplication(AppConfig(db_path=db_path), seed_demo=True)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_uc03_checkout_renewal_blocking_and_intercity_hold_routing(self) -> None:
        # 1. Patron A checks out HEL-000101 at HEL-OODI
        st, _, raw = self.app.handle_request(
            "POST",
            "/api/loans/checkout",
            json.dumps(
                {"barcode": "HEL-000101", "card_number": "HELMET-1001", "branch_code": "HEL-OODI"}
            ).encode(),
        )
        self.assertEqual(st, 201)
        loan = json.loads(raw.decode())
        loan_id = loan["id"]

        # 2. Patron A renews successfully while no hold exists
        st_ren, _, raw_ren = self.app.handle_request("POST", f"/api/loans/{loan_id}/renew", b"{}")
        self.assertEqual(st_ren, 200)
        self.assertEqual(json.loads(raw_ren.decode())["renewal_count"], 1)

        # 3. Patron B places hold on title_id=1 for pickup at ESP-OMENA
        st_hold, _, raw_hold = self.app.handle_request(
            "POST",
            "/api/reservations",
            json.dumps(
                {"title_id": 1, "card_number": "HELMET-1002", "pickup_branch": "ESP-OMENA"}
            ).encode(),
        )
        self.assertEqual(st_hold, 201)
        hold_id = json.loads(raw_hold.decode())["id"]

        # 4. Second renewal is blocked (409) because hold queue exists
        st_ren2, _, _ = self.app.handle_request("POST", f"/api/loans/{loan_id}/renew", b"{}")
        self.assertEqual(st_ren2, 409)

        # 5. Return at HEL-PASILA triggers automatic hold assignment & in_transit status
        st_ret, _, raw_ret = self.app.handle_request(
            "POST",
            "/api/loans/return",
            json.dumps({"barcode": "HEL-000101", "return_branch": "HEL-PASILA"}).encode(),
        )
        self.assertEqual(st_ret, 200)
        ret = json.loads(raw_ret.decode())
        self.assertEqual(ret["assigned_reservation_id"], hold_id)
        self.assertEqual(ret["new_item_status"], "in_transit")

        # Also verify return directly at pickup branch sets reserved_for_pickup
        self.app.circulation.checkout_item(
            barcode="ESP-000102", card_number="HELMET-1001", branch_code="ESP-OMENA"
        )
        self.app.circulation.create_reservation(
            title_id=1, card_number="HELMET-1003", pickup_branch="KAU-MAIN"
        )
        ret_direct = self.app.circulation.return_item(
            barcode="ESP-000102", return_branch="KAU-MAIN"
        )
        self.assertEqual(ret_direct["new_item_status"], "reserved_for_pickup")

        # Patron C can now check out the copy reserved for pickup for them
        pickup_loan = self.app.circulation.checkout_item(
            barcode="ESP-000102", card_number="HELMET-1003", branch_code="KAU-MAIN"
        )
        self.assertEqual(pickup_loan["patron_id"], 3)

    def test_uc04_reference_only_blocked_patron_and_gdpr_boundaries(self) -> None:
        # Reference-only item cannot be checked out
        with self.assertRaises(ConflictError):
            self.app.circulation.checkout_item(
                barcode="HEL-000301", card_number="HELMET-1001", branch_code="HEL-OODI"
            )

        # Blocked patron cannot borrow or place holds
        self.app.circulation.update_patron_status(1, "blocked")
        with self.assertRaises(ConflictError):
            self.app.circulation.checkout_item(
                barcode="HEL-000101", card_number="HELMET-1001", branch_code="HEL-OODI"
            )
        with self.assertRaises(ConflictError):
            self.app.circulation.create_reservation(
                title_id=1, card_number="HELMET-1001", pickup_branch="HEL-OODI"
            )

        # GDPR consent and Helmet municipality validation
        with self.assertRaises(ValidationError):
            self.app.circulation.register_patron(
                card_number="HELMET-9001",
                full_name="Test User",
                email="test@example.fi",
                municipality="Helsinki",
                home_branch="HEL-OODI",
                gdpr_consent=False,
            )
        with self.assertRaises(ValidationError):
            self.app.circulation.register_patron(
                card_number="HELMET-9002",
                full_name="Outside User",
                email="out@example.fi",
                municipality="Tampere",
                home_branch="HEL-OODI",
                gdpr_consent=True,
            )


if __name__ == "__main__":
    unittest.main()
