"""Tests for UC-09, UC-10, and UC-11 (Helmet Finna parity features)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from helmet_ils.config import AppConfig
from helmet_ils.server import HelmetApplication


class TestFinnaFeatures(unittest.TestCase):
    """Covers UC-09, UC-10, and UC-11 against real SQLite data."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmp_dir.name) / "test_finna.db")
        self.app = HelmetApplication(AppConfig(db_path=db_path), seed_demo=True)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_uc09_fielded_search_year_interval_online_sort_browse_and_rss(self) -> None:
        # Author field search + sort
        st, _, raw = self.app.handle_request("GET", "/search/?q=Linna&type=author&sort=year_desc")
        self.assertEqual(st, 200)
        res = json.loads(raw.decode())
        self.assertEqual(res["pagination"]["total_results"], 1)
        self.assertIn("Tuntematon sotilas", res["results"][0]["title"])

        # Year interval + online_only
        st2, _, raw2 = self.app.handle_request(
            "GET", "/search/?year_from=1930&year_to=1960&online_only=1"
        )
        self.assertEqual(st2, 200)
        res2 = json.loads(raw2.decode())
        self.assertEqual(res2["pagination"]["total_results"], 1)
        self.assertEqual(res2["results"][0]["format_scope"], "maps")

        # RSS output + Browse index
        st_rss, ctype_rss, raw_rss = self.app.handle_request("GET", "/search/?q=Oodi&fo=rss")
        self.assertEqual(st_rss, 200)
        self.assertIn("application/rss+xml", ctype_rss)
        self.assertIn("<rss version=\"2.0\">", raw_rss.decode())

        st_br, _, raw_br = self.app.handle_request("GET", "/api/browse?by=genre")
        self.assertEqual(st_br, 200)
        self.assertGreaterEqual(len(json.loads(raw_br.decode())["entries"]), 1)

        # Invalid year interval returns 400
        st_bad, _, _ = self.app.handle_request("GET", "/search/?year_from=2025&year_to=1990")
        self.assertEqual(st_bad, 400)

    def test_uc10_pin_login_reading_lists_saved_searches_and_feedback_marc(self) -> None:
        # Wrong PIN rejected
        st_bad, _, _ = self.app.handle_request(
            "POST",
            "/api/auth/login",
            json.dumps({"card_number": "HELMET-1001", "pin": "9999"}).encode(),
        )
        self.assertEqual(st_bad, 409)

        # Valid login returns sanitized patron (no pin_hash)
        st_ok, _, raw_ok = self.app.handle_request(
            "POST",
            "/api/auth/login",
            json.dumps({"card_number": "HELMET-1001", "pin": "1234"}).encode(),
        )
        self.assertEqual(st_ok, 200)
        session = json.loads(raw_ok.decode())
        self.assertNotIn("pin_hash", session["patron"])
        self.assertEqual(session["patron"]["card_number"], "HELMET-1001")

        # Save to reading list & save search
        st_list, _, _ = self.app.handle_request(
            "POST",
            "/api/lists",
            json.dumps(
                {"card_number": "HELMET-1001", "title_id": 2, "list_name": "Winter Classics"}
            ).encode(),
        )
        self.assertEqual(st_list, 201)

        st_ss, _, _ = self.app.handle_request(
            "POST",
            "/api/saved-searches",
            json.dumps(
                {
                    "card_number": "HELMET-1001",
                    "query": "Helsinki",
                    "alert_schedule": "weekly",
                }
            ).encode(),
        )
        self.assertEqual(st_ss, 201)

        # Feedback rating + MARC21 + BibTeX/RIS check
        st_fb, _, _ = self.app.handle_request(
            "POST",
            "/api/items/1/feedback",
            json.dumps({"patron_name": "Mikko", "rating": 4, "comment": "Great photos!"}).encode(),
        )
        self.assertEqual(st_fb, 201)
        detail = self.app.discovery.get_item_detail(1)
        self.assertEqual(detail["feedback"]["rating_count"], 2)
        self.assertEqual(detail["feedback"]["average_rating"], 4.5)
        self.assertTrue(any(m["tag"] == "245" for m in detail["marc21"]))
        self.assertIn("@book{helmet_1", detail["citations"]["bibtex"])

    def test_uc11_branches_open_status_events_and_acquisition_request(self) -> None:
        st_b, _, raw_b = self.app.handle_request("GET", "/api/branches")
        self.assertEqual(st_b, 200)
        branches = json.loads(raw_b.decode())["branches"]
        self.assertEqual(len(branches), 7)
        self.assertIn("is_open_now", branches[0])

        st_ev, _, raw_ev = self.app.handle_request("GET", "/api/events?category=Music")
        self.assertEqual(st_ev, 200)
        events = json.loads(raw_ev.decode())["events"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["city"], "Kauniainen")

        st_req, _, raw_req = self.app.handle_request(
            "POST",
            "/api/acquisitions/requests",
            json.dumps(
                {
                    "requester_name": "Aino Virtanen",
                    "requester_email": "aino@example.fi",
                    "title_name": "Clean Architecture in Libraries",
                    "creator": "Martin, Robert",
                    "format_scope": "books",
                }
            ).encode(),
        )
        self.assertEqual(st_req, 201)
        self.assertEqual(json.loads(raw_req.decode())["status"], "submitted")


if __name__ == "__main__":
    unittest.main()
