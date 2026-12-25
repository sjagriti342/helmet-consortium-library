"""Tests for UC-07 (Sierra ILS Data Migration Pipeline)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from helmet_ils.config import AppConfig
from helmet_ils.server import HelmetApplication


class TestSierraMigration(unittest.TestCase):
    """Covers UC-07: validation, dry-run, live import, idempotency, and audit log."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmp_dir.name) / "test_sierra.db")
        self.app = HelmetApplication(AppConfig(db_path=db_path), seed_demo=True)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_uc07_sierra_validation_dry_run_and_idempotent_import(self) -> None:
        bad_payload = {
            "dry_run": True,
            "bibs": [{"sierra_bib_id": "b900", "title": "Bad City Bib", "creator": "Test"}],
            "patrons": [
                {
                    "sierra_patron_id": "p900",
                    "card_number": "HELMET-9900",
                    "full_name": "Invalid City Patron",
                    "municipality": "Oulu",
                }
            ],
            "items": [],
        }
        st_bad, _, raw_bad = self.app.handle_request(
            "POST", "/api/migration/sierra", json.dumps(bad_payload).encode()
        )
        self.assertEqual(st_bad, 400)
        self.assertEqual(json.loads(raw_bad.decode())["status"], "failed")

        valid_payload = {
            "bibs": [
                {
                    "sierra_bib_id": "b500001",
                    "title": "Kauniainen Local Heritage",
                    "creator": "Kauniainen Archive",
                    "format_scope": "books",
                    "language": "sv",
                    "publication_year": 2025,
                }
            ],
            "patrons": [
                {
                    "sierra_patron_id": "p500001",
                    "card_number": "HELMET-5001",
                    "full_name": "Erik Lindholm",
                    "municipality": "Kauniainen",
                    "home_branch": "KAU-MAIN",
                }
            ],
            "items": [
                {
                    "sierra_item_id": "i500001",
                    "sierra_bib_id": "b500001",
                    "barcode": "KAU-500001",
                    "branch": "KAU-MAIN",
                }
            ],
        }

        # Dry run writes nothing
        before_titles = self.app.patron_services.health_snapshot().title_count
        dry_req = dict(valid_payload, dry_run=True)
        st_dry, _, raw_dry = self.app.handle_request(
            "POST", "/api/migration/sierra", json.dumps(dry_req).encode()
        )
        self.assertEqual(st_dry, 200)
        self.assertEqual(json.loads(raw_dry.decode())["status"], "validated")
        self.assertEqual(self.app.patron_services.health_snapshot().title_count, before_titles)

        # Live import commits 1 bib, 1 patron, 1 item
        st_live, _, raw_live = self.app.handle_request(
            "POST", "/api/migration/sierra", json.dumps(valid_payload).encode()
        )
        self.assertEqual(st_live, 200)
        live_report = json.loads(raw_live.decode())
        self.assertEqual(live_report["status"], "completed")
        self.assertEqual(live_report["counts"]["bibs_imported"], 1)
        self.assertEqual(live_report["counts"]["patrons_imported"], 1)
        self.assertEqual(live_report["counts"]["items_imported"], 1)

        # Re-running same Sierra payload is idempotent
        st_re, _, raw_re = self.app.handle_request(
            "POST", "/api/migration/sierra", json.dumps(valid_payload).encode()
        )
        self.assertEqual(st_re, 200)
        re_report = json.loads(raw_re.decode())
        self.assertEqual(re_report["counts"]["bibs_imported"], 0)
        self.assertEqual(re_report["counts"]["bibs_skipped_existing"], 1)
        self.assertEqual(re_report["counts"]["patrons_skipped_existing"], 1)
        self.assertEqual(re_report["counts"]["items_skipped_existing"], 1)

        # Audit log records all 4 runs
        runs = self.app.migration.list_migration_runs()
        self.assertEqual(len(runs), 4)


if __name__ == "__main__":
    unittest.main()
