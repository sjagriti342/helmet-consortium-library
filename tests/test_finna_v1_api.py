"""Tests for UC-12 (Finna API v1 Compatibility & Helmet Record Import)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from helmet_ils.config import AppConfig
from helmet_ils.server import HelmetApplication


class TestFinnaV1OpenApi(unittest.TestCase):
    """Covers UC-12: Finna v1 endpoints (/api/v1/search, /record, ?openapi) and import."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmp_dir.name) / "test_finna_v1.db")
        self.app = HelmetApplication(AppConfig(db_path=db_path), seed_demo=True)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_uc12_finna_v1_search_filters_facets_fields_jsonp_and_record(self) -> None:
        # 1. OpenAPI spec endpoint
        st_spec, _, raw_spec = self.app.handle_request("GET", "/api/v1/?openapi")
        self.assertEqual(st_spec, 200)
        spec = json.loads(raw_spec.decode())
        self.assertIn("/api/v1/search", spec["paths"])

        # 2. Search with filter[] (format & building), facet[], field[], prettyPrint
        st, _, raw = self.app.handle_request(
            "GET",
            "/api/v1/search?lookfor=Oodi&filter[]=building:0/Helmet/&filter[]=format:0/Book/&facet[]=building&field[]=id&field[]=title&lng=en-gb&prettyPrint=1",
        )
        self.assertEqual(st, 200)
        data = json.loads(raw.decode())
        self.assertEqual(data["status"], "OK")
        self.assertEqual(data["resultCount"], 1)
        self.assertEqual(set(data["records"][0].keys()), {"id", "title"})
        self.assertIn("building", data["facets"])

        # 3. Negation filter (-format) + limit=0 returns counts/facets only
        st_neg, _, raw_neg = self.app.handle_request(
            "GET", "/api/v1/search?lookfor=*&filter[]=-format:0/Book/&limit=0&facet[]=format"
        )
        self.assertEqual(st_neg, 200)
        neg = json.loads(raw_neg.decode())
        self.assertGreaterEqual(neg["resultCount"], 1)
        self.assertEqual(neg["records"], [])
        self.assertTrue(all(f["value"] != "0/Book/" for f in neg["facets"]["format"]))

        # 4. Date range filter & JSONP callback (plus XSS callback rejection)
        st_dr, ctype_dr, raw_dr = self.app.handle_request(
            "GET",
            '/api/v1/search?filter[]=search_daterange_mv:"[1930 TO 1960]"&callback=processFinna',
        )
        self.assertEqual(st_dr, 200)
        self.assertIn("application/javascript", ctype_dr)
        self.assertTrue(raw_dr.decode().startswith("processFinna("))

        st_xss, _, _ = self.app.handle_request(
            "GET", "/api/v1/search?callback=alert(1)//"
        )
        self.assertEqual(st_xss, 400)

        # 5. /api/v1/record lookup with id[]
        st_rec, _, raw_rec = self.app.handle_request(
            "GET", "/api/v1/record?id[]=helmet.b100001&id[]=helmet.b100003&lng=fi"
        )
        self.assertEqual(st_rec, 200)
        recs = json.loads(raw_rec.decode())
        self.assertEqual(recs["resultCount"], 2)
        self.assertIn("holdings", recs["records"][0])

    def test_uc12_import_finna_record_into_local_catalog_idempotently(self) -> None:
        sample_finna_record = {
            "id": "helmet.1801859",
            "title": "Oodi rakkaudelle",
            "year": "2007",
            "languages": ["fin"],
            "formats": [{"value": "0/Book/", "translated": "Kirja"}],
            "buildings": [
                {"value": "0/Helmet/", "translated": "Helmet-kirjastot"},
                {"value": "1/Helmet/h/", "translated": "Helsinki"},
                {"value": "2/Helmet/h/h00/", "translated": "Oodi"},
            ],
            "nonPresenterAuthors": [{"name": "Timonen, Tuomas", "role": "kirjoittaja"}],
            "subjects": [["rakkaus"]],
            "isbns": ["978-951-0-33000-0"],
        }

        st1, _, raw1 = self.app.handle_request(
            "POST",
            "/api/finna/import",
            json.dumps({"record": sample_finna_record}).encode(),
        )
        self.assertEqual(st1, 201)
        res1 = json.loads(raw1.decode())
        self.assertTrue(res1["imported"])
        self.assertEqual(res1["branch"], "HEL-OODI")

        # Re-importing same Finna ID is idempotent
        st2, _, raw2 = self.app.handle_request(
            "POST",
            "/api/finna/import",
            json.dumps({"record": sample_finna_record}).encode(),
        )
        self.assertEqual(st2, 201)
        res2 = json.loads(raw2.decode())
        self.assertFalse(res2["imported"])
        self.assertTrue(res2["already_exists"])

        # Imported record is searchable via both /search/ and /api/v1/search
        v1 = self.app.finna_api.v1_search(lookfor="rakkaudelle")
        self.assertEqual(v1["resultCount"], 1)
        self.assertEqual(v1["records"][0]["id"], "helmet.1801859")


if __name__ == "__main__":
    unittest.main()
