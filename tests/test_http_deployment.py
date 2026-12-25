"""Tests for UC-08 (Cloud SaaS vs On-Premise Deployment & Live HTTP Server)."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from helmet_ils.config import AppConfig
from helmet_ils.server import HelmetApplication, create_http_server


class TestHttpAndDeployment(unittest.TestCase):
    """Covers UC-08 config boundaries, health probes, and real TCP HTTP requests."""

    def test_uc08_config_validation_rejects_invalid_mode_and_port(self) -> None:
        old_mode = os.environ.get("HELMET_DEPLOY_MODE")
        old_port = os.environ.get("HELMET_PORT")
        try:
            os.environ["HELMET_DEPLOY_MODE"] = "invalid-mode"
            with self.assertRaises(ValueError):
                AppConfig.from_env()

            os.environ["HELMET_DEPLOY_MODE"] = "on-premise"
            os.environ["HELMET_PORT"] = "not-a-port"
            with self.assertRaises(ValueError):
                AppConfig.from_env()

            os.environ.pop("HELMET_PORT", None)
            os.environ["PORT"] = "10000"
            cfg_render = AppConfig.from_env()
            self.assertEqual(cfg_render.port, 10000)
            self.assertEqual(cfg_render.host, "0.0.0.0")
        finally:
            os.environ.pop("PORT", None)
            if old_mode is None:
                os.environ.pop("HELMET_DEPLOY_MODE", None)
            else:
                os.environ["HELMET_DEPLOY_MODE"] = old_mode
            if old_port is None:
                os.environ.pop("HELMET_PORT", None)
            else:
                os.environ["HELMET_PORT"] = old_port

    def test_uc08_live_http_on_premise_server_health_ui_and_tickets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = str(Path(tmp_dir) / "onprem.db")
            cfg = AppConfig(deploy_mode="on-premise", db_path=db_path, host="127.0.0.1", port=0)
            app = HelmetApplication(cfg, seed_demo=True)
            server = create_http_server(app)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{port}"
                with urllib.request.urlopen(f"{base}/healthz") as resp:
                    self.assertEqual(resp.status, 200)
                    health = json.loads(resp.read().decode())
                    self.assertEqual(health["deploy_mode"], "on-premise")
                    self.assertTrue(health["database_ok"])

                with urllib.request.urlopen(f"{base}/") as resp:
                    self.assertEqual(resp.status, 200)
                    html = resp.read().decode()
                    self.assertIn("Helmet Consortium", html)

                with urllib.request.urlopen(f"{base}/static/styles.css") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("--accent-primary", resp.read().decode())

                # Submit an Ask a Librarian ticket over live HTTP
                req = urllib.request.Request(
                    f"{base}/api/tickets",
                    data=json.dumps(
                        {
                            "patron_name": "Liisa Nieminen",
                            "patron_email": "liisa@example.fi",
                            "city": "Vantaa",
                            "topic": "Digital Collections",
                            "question": "How do I export search results as YAML?",
                        }
                    ).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 201)
                    ticket = json.loads(resp.read().decode())
                    self.assertEqual(ticket["status"], "open")
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
