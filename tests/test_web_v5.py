"""Tests web V5 : pages, formulaires, permissions, exports."""
import http.cookiejar
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os.web import Application, _Server, make_handler


class WebV5(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        cls.tmp = cls._tmpdir.name
        cls.app = Application(os.path.join(cls.tmp, "t.db"))
        cls.server = _Server(("127.0.0.1", 0), make_handler(cls.app))
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.cj = http.cookiejar.CookieJar()
        cls.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cls.cj))
        _, html = cls.get("/setup")
        cls.post("/setup", {"csrf": cls.csrf(html), "username": "empereur",
                            "display_name": "Sa Majesté",
                            "password": "motdepasse-tres-long-1",
                            "password2": "motdepasse-tres-long-1"})

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls._tmpdir.cleanup()

    @classmethod
    def get(cls, path):
        with cls.opener.open(f"http://127.0.0.1:{cls.port}{path}",
                             timeout=15) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")

    @classmethod
    def post(cls, path, data):
        body = urllib.parse.urlencode(data).encode()
        with cls.opener.open(f"http://127.0.0.1:{cls.port}{path}",
                             data=body, timeout=15) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")

    @staticmethod
    def csrf(html):
        return re.search(r'name="csrf" value="([^"]+)"', html).group(1)

    def test_pages_v5(self):
        for path in ("/v5", "/goals", "/maintenance", "/calendar", "/stats",
                     "/automations", "/quality", "/focus", "/wall",
                     "/fulltext?q=empire", "/calendar.ics",
                     "/export/objectifs.csv"):
            status, _ = self.get(path)
            self.assertEqual(status, 200, path)

    def test_version_55(self):
        _, html = self.get("/health")
        self.assertIn('"10.0.0"', html)

    def test_creation_objectif_et_equipement(self):
        _, html = self.get("/goals")
        status, html = self.post("/goals", {
            "csrf": self.csrf(html), "title": "Objectif <script>alert(1)</script>",
            "project": "BTS MSP", "target_date": "", "description": ""})
        self.assertEqual(status, 200)
        self.assertNotIn("<script>alert(1)</script>", html)  # XSS échappé
        self.assertIn("Objectif", html)
        _, html = self.get("/maintenance")
        status, html = self.post("/maintenance/equipment", {
            "csrf": self.csrf(html), "name": "DA700", "code": "",
            "location": "", "criticality": "Haute", "status": "En service",
            "interval_days": "30", "next_service": "", "notes": ""})
        self.assertIn("DA700", html)

    def test_csrf_obligatoire(self):
        try:
            self.post("/goals", {"title": "Sans jeton"})
            self.fail("Le POST sans CSRF aurait dû être refusé")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 403)

    def test_agent_sans_qualite(self):
        # Un AGENT ne doit pas voir Qualité ni Automatisations.
        self.app.identity.create_account(
            self.app.identity.user_for_token(
                [c.value for c in self.cj
                 if c.name == "imperium_session"][0]),
            "agent1", "Agent Un", "motdepasse-agent-123", "AGENT")
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj))
        with opener.open(f"http://127.0.0.1:{self.port}/login",
                         timeout=15) as resp:
            html = resp.read().decode()
        body = urllib.parse.urlencode({
            "csrf": self.csrf(html), "username": "agent1",
            "password": "motdepasse-agent-123"}).encode()
        with opener.open(f"http://127.0.0.1:{self.port}/login", data=body,
                         timeout=15) as resp:
            resp.read()
        for path in ("/quality", "/automations", "/export/audit.csv"):
            try:
                with opener.open(f"http://127.0.0.1:{self.port}{path}",
                                 timeout=15) as resp:
                    self.assertEqual(resp.status, 403, path)
            except urllib.error.HTTPError as exc:
                self.assertEqual(exc.code, 403, path)
        # Mais les pages de lecture V5 lui sont ouvertes.
        with opener.open(f"http://127.0.0.1:{self.port}/goals",
                         timeout=15) as resp:
            self.assertEqual(resp.status, 200)


if __name__ == "__main__":
    unittest.main()
