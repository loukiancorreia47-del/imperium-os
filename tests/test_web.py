"""Tests d'intégration web : setup, connexion, CSRF, permissions HTTP."""
import http.client
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.web import serve

PASSWORD = "mot-de-passe-tres-solide"


class Client:
    def __init__(self, port):
        self.port = port
        self.cookies = {}

    def request(self, method, path, data=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        body = None
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if data is not None:
            body = urlencode(data)
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8")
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


class TestWebFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.server = serve("127.0.0.1", 0, str(Path(cls.tmp.name) / "test.db"))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def test_full_flow(self):
        c = Client(self.port)
        # Santé
        status, _h, body = c.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertIn('"ok"', body)
        # Première visite : redirection vers l'initialisation
        status, headers, _b = c.request("GET", "/")
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/setup")
        # Page de setup + création de l'EMPEREUR
        status, _h, body = c.request("GET", "/setup")
        self.assertEqual(status, 200)
        self.assertIn("Fonder l", body)
        status, headers, _b = c.request("POST", "/setup", {
            "csrf": c.csrf(body), "username": "empereur",
            "display_name": "Sa Majesté Impériale",
            "password": PASSWORD, "password2": PASSWORD})
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/dashboard")
        # Tableau de bord accessible, en-têtes de sécurité présents
        status, headers, body = c.request("GET", "/dashboard")
        self.assertEqual(status, 200)
        self.assertIn("Salle de contrôle", body)  # v2.5 : salle de contrôle
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        # Création d'un agent par l'EMPEREUR
        status, _h, body = c.request("GET", "/users")
        self.assertEqual(status, 200)
        status, _h, body = c.request("POST", "/users", {
            "csrf": c.csrf(body), "username": "agent1", "display_name": "Agent",
            "role": "AGENT", "password": PASSWORD})
        self.assertEqual(status, 200)
        self.assertIn("agent1", body)
        # CSRF invalide refusé
        status, _h, _b = c.request("POST", "/users", {
            "csrf": "faux", "username": "pirate", "role": "AGENT",
            "password": PASSWORD})
        self.assertEqual(status, 403)
        # Déconnexion puis accès refusé sans session
        status, _h, body = c.request("GET", "/dashboard")
        status, headers, _b = c.request("POST", "/logout",
                                        {"csrf": c.csrf(body)})
        self.assertEqual(status, 303)
        status, headers, _b = c.request("GET", "/dashboard")
        self.assertEqual(headers["Location"], "/login")
        # Connexion agent : dashboard oui, comptes non (permissions minimales)
        status, _h, body = c.request("GET", "/login")
        self.assertIn("Connexion impériale", body)
        status, headers, _b = c.request("POST", "/login", {
            "csrf": c.csrf(body), "username": "agent1", "password": PASSWORD})
        self.assertEqual(headers["Location"], "/dashboard")
        status, _h, _b = c.request("GET", "/users")
        self.assertEqual(status, 403)
        status, _h, _b = c.request("GET", "/audit")
        self.assertEqual(status, 403)
        # Mauvais mot de passe : 401, message générique
        c2 = Client(self.port)
        _s, _h, body = c2.request("GET", "/login")
        status, _h, body = c2.request("POST", "/login", {
            "csrf": c2.csrf(body), "username": "empereur",
            "password": "mauvais-mot-de-passe"})
        self.assertEqual(status, 401)
        self.assertIn("incorrect", body)


if __name__ == "__main__":
    unittest.main()
