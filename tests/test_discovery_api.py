"""Tests for UC-01 (loc.gov-style search/facets/JSON/YAML/at=) and UC-02 (Collections & IIIF)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from helmet_ils.config import AppConfig
from helmet_ils.server import HelmetApplication


class TestDiscoveryAndIIIF(unittest.TestCase):
    """Covers UC-01 and UC-02 against real SQLite catalog data."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmp_dir.name) / "test_discovery.db")
        self.app = HelmetApplication(AppConfig(db_path=db_path), seed_demo=True)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_uc01_scoped_faceted_search_json_yaml_and_at(self) -> None:
        # Step 1: Scoped & pipe-faceted JSON search
        status, ctype, raw = self.app.handle_request(
            "GET", "/search/?q=Oodi&in=everything&fa=city:Helsinki|language:en&fo=json"
        )
        self.assertEqual(status, 200)
        self.assertIn("application/json", ctype)
        payload = json.loads(raw.decode("utf-8"))
        self.assertGreaterEqual(payload["pagination"]["total_results"], 1)
        self.assertEqual(payload["results"][0]["title"], "Oodi: Architecture of an Open Civic Space")
        self.assertIn("format", payload["facets"])
        self.assertIn("city", payload["facets"])

        # Step 2: Format-scoped YAML endpoint (/books/)
        status_y, ctype_y, raw_y = self.app.handle_request("GET", "/books/?q=Oodi&fo=yaml")
        self.assertEqual(status_y, 200)
        self.assertIn("application/yaml", ctype_y)
        yaml_text = raw_y.decode("utf-8")
        self.assertIn("scope: books", yaml_text)
        self.assertIn("Oodi: Architecture of an Open Civic Space", yaml_text)

        # Step 3: Attribute pruning via at=
        status_at, _, raw_at = self.app.handle_request("GET", "/search/?q=Oodi&at=results.0.title")
        self.assertEqual(status_at, 200)
        self.assertEqual(json.loads(raw_at.decode("utf-8")), "Oodi: Architecture of an Open Civic Space")

        # Error cases: invalid fo= and malformed fa=
        bad_fo_status, _, _ = self.app.handle_request("GET", "/search/?fo=xml")
        self.assertEqual(bad_fo_status, 400)
        bad_fa_status, _, _ = self.app.handle_request("GET", "/search/?fa=invalidtoken")
        self.assertEqual(bad_fa_status, 400)

    def test_uc02_collections_item_detail_and_iiif_manifest(self) -> None:
        # Collections list
        status, _, raw = self.app.handle_request("GET", "/collections/?fo=json")
        self.assertEqual(status, 200)
        cols = json.loads(raw.decode("utf-8"))["collections"]
        self.assertGreaterEqual(len(cols), 3)

        # Item detail with holdings
        status_item, _, raw_item = self.app.handle_request("GET", "/item/1/?fo=json")
        self.assertEqual(status_item, 200)
        item = json.loads(raw_item.decode("utf-8"))
        self.assertGreaterEqual(len(item["holdings"]), 2)

        # IIIF manifest
        status_iiif, _, raw_iiif = self.app.handle_request("GET", "/iiif/b100001/manifest.json")
        self.assertEqual(status_iiif, 200)
        manifest = json.loads(raw_iiif.decode("utf-8"))
        self.assertEqual(manifest["type"], "Manifest")
        self.assertIn("iiif.io", manifest["@context"])

        # Missing item/manifest returns 404
        missing_status, _, _ = self.app.handle_request("GET", "/item/99999/")
        self.assertEqual(missing_status, 404)
        missing_iiif, _, _ = self.app.handle_request("GET", "/iiif/nonexistent/manifest.json")
        self.assertEqual(missing_iiif, 404)

    def test_search_matches_format_keyword_book_and_branch_names(self) -> None:
        st, _, raw = self.app.handle_request("GET", "/search/?q=book")
        self.assertEqual(st, 200)
        res = json.loads(raw.decode("utf-8"))
        self.assertGreaterEqual(res["pagination"]["total_results"], 2)

        st_br, _, raw_br = self.app.handle_request("GET", "/search/?q=Iso+Omena")
        self.assertEqual(st_br, 200)
        res_br = json.loads(raw_br.decode("utf-8"))
        self.assertGreaterEqual(res_br["pagination"]["total_results"], 1)


if __name__ == "__main__":
    unittest.main()
