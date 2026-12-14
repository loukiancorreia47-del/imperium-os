"""Tests d'intégration web v3.0 : pages maximales, Pont, actions,
multipart, siège, chat sourcé, WebAuthn options."""
import http.client
import json
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.web import serve

PASSWORD = "mot-de-passe-tres-secret"
PAGES = ["/memory", "/bridge", "/journal", "/guardians", "/council",
         "/actions", "/tasks", "/notes", "/inbox", "/import", "/trash",
         "/territories", "/economy", "/units", "/intel", "/constitution",
         "/simulation", "/weather", "/system30", "/remote", "/throne",
         "/security30", "/atelier", "/nova"]


class Client:
    def __init__(self, port):
        self.port = port
        self.cookies = {}

    def request(self, method, path, data=None, headers=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        hdrs = dict(headers or {})
        body = raw
        if self.cookies:
            hdrs["Cookie"] = "; ".join(
                f"{k}={v}" for k, v in self.cookies.items())
        if data is not None:
            body = urlencode(data)
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        conn.request(method, path, body=body, headers=hdrs)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", "replace")
        for name, value in resp.getheaders():
            if name.lower() == "set-cookie":
                pair = value.split(";", 1)[0]
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    if v:
                        self.cookies[k] = v
                    else:
                        self.cookies.pop(k, None)
        conn.close()
        return resp.status, dict(resp.getheaders()), text

    def csrf(self, html_text):
        return re.search(r'name="csrf" value="([^"]+)"', html_text).group(1)

    def post(self, path, data):
        _s, _h, body = self.request("GET", "/dashboard")
        return self.request("POST", path, {"csrf": self.csrf(body), **data})


class TestWebV3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.server = serve("127.0.0.1", 0, str(Path(cls.tmp.name) / "test.db"))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def emperor(self):
        c = Client(self.port)
        status, _h, body = c.request("GET", "/setup")
        if status == 200 and "Fonder" in body:
            c.request("POST", "/setup", {
                "csrf": c.csrf(body), "username": "empereur",
                "display_name": "Sa Majesté", "password": PASSWORD,
                "password2": PASSWORD})
            return c
        _s, _h, body = c.request("GET", "/login")
        c.request("POST", "/login", {
            "csrf": c.csrf(body), "username": "empereur",
            "password": PASSWORD})
        return c

    def test_a_health_and_all_pages(self):
        c = self.emperor()
        status, _h, body = c.request("GET", "/health")
        self.assertEqual(json.loads(body)["version"], "10.0.0")
        for page in PAGES:
            status, _h, body = c.request("GET", page)
            self.assertEqual(status, 200, f"{page} -> {status}")
            self.assertIn("IMPERIUM OS v10.0.0", body, page)

    def test_b_daily_flow_and_bridge(self):
        c = self.emperor()
        status, _h, body = c.post("/tasks", {
            "title": "Réviser le DM12-1", "category": "BTS MSP",
            "due_at": "2026-12-20", "priority": "Haute", "notes": ""})
        self.assertEqual(status, 200)
        self.assertIn("Réviser le DM12-1", body)
        status, _h, body = c.post("/notes", {
            "title": "Note de test", "body": "Contenu", "category": "Test"})
        self.assertIn("Note de test", body)
        status, _h, body = c.post("/bridge/export", {})
        self.assertEqual(status, 200)
        self.assertIn("imperium-pont/1", body)
        status, _h, body = c.request("GET", "/memory?q=DM12-1")
        self.assertEqual(status, 200)
        self.assertIn("DM12-1", body)
        status, _h, body = c.request("GET", "/memory/search?q=DM12-1")
        self.assertTrue(json.loads(body)["results"])

    def test_c_chat_prepares_action_not_executes(self):
        c = self.emperor()
        _s, _h, dash = c.request("GET", "/dashboard")
        status, _h, body = c.request("POST", "/chat/message", {
            "csrf": c.csrf(dash),
            "message": "Crée une décision : Tester la v3 maximale"})
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertIn("action_prepared", data)
        self.assertIn("validation", data["reply"])
        status, _h, body = c.request("GET", "/actions")
        self.assertIn("Tester la v3 maximale", body)
        status, _h, body = c.request("GET", "/decisions")
        self.assertNotIn("Tester la v3 maximale", body)

    def test_d_multipart_inbox_and_remote(self):
        c = self.emperor()
        _s, _h, dash = c.request("GET", "/dashboard")
        csrf = c.csrf(dash)
        boundary = "----imperiumtest"
        raw = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"csrf\"\r\n\r\n{csrf}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\nRapport déposé\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
            f"filename=\"rapport.txt\"\r\nContent-Type: text/plain\r\n\r\n"
            "Rapport important échéance 31/12/2027.\r\n"
            f"--{boundary}--\r\n").encode()
        status, _h, body = c.request(
            "POST", "/inbox", raw=raw,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        self.assertEqual(status, 200)
        self.assertIn("Rapport déposé", body)

    def test_e_webauthn_options_and_siege(self):
        c = self.emperor()
        _s, _h, dash = c.request("GET", "/dashboard")
        csrf = c.csrf(dash)
        status, headers, body = c.request(
            "POST", "/webauthn/register/options",
            raw=json.dumps({"csrf": csrf, "password": PASSWORD}).encode(),
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertIn("challenge", json.loads(body))
        self.assertIn("imperium_webauthn", c.cookies)
        # Agent bloqué en mode siège
        c.post("/users", {"username": "agentv3", "display_name": "Agent V3",
                          "password": PASSWORD, "role": "AGENT"})
        status, _h, body = c.post("/security30/siege", {"confirm": "CONFIRMER"})
        self.assertEqual(status, 200)
        agent = Client(self.port)
        _s, _h, login = agent.request("GET", "/login")
        agent.request("POST", "/login", {
            "csrf": agent.csrf(login), "username": "agentv3",
            "password": PASSWORD})
        status, _h, body = agent.request("GET", "/dashboard")
        self.assertEqual(status, 403)
        self.assertIn("siège", body.lower())
        status, _h, body = c.post("/security30/siege/off",
                                  {"confirm": "CONFIRMER"})
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()
