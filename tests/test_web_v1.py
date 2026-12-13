"""Tests d'intégration web v1.0 : modules, TOTP, mot de passe temporaire."""
import http.client
import re
import sys
import tempfile
import time
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.security import totp_code
from imperium_os.web import serve

PASSWORD = "mot-de-passe-tres-secret"


class Client:
    def __init__(self, port):
        self.port = port
        self.cookies = {}

    def request(self, method, path, data=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers, body = {}, None
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if data is not None:
            body = urlencode(data)
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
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
        return resp.status, dict(resp.getheaders()), raw.decode("utf-8", "replace")

    def csrf(self, html_text):
        return re.search(r'name="csrf" value="([^"]+)"', html_text).group(1)

    def post_form(self, get_path, post_path, data):
        _s, _h, body = self.request("GET", get_path)
        data = dict(data, csrf=self.csrf(body))
        return self.request("POST", post_path, data)


class TestWebV1(unittest.TestCase):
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

    def test_v1_flow(self):
        c = Client(self.port)
        _s, _h, body = c.request("GET", "/setup")
        status, headers, _b = c.request("POST", "/setup", {
            "csrf": c.csrf(body), "username": "empereur",
            "display_name": "Sa Majesté Impériale",
            "password": PASSWORD, "password2": PASSWORD})
        self.assertEqual(headers["Location"], "/dashboard")

        # Tableau de bord enrichi + départements (noms à retrouver)
        status, _h, body = c.request("GET", "/dashboard")
        self.assertIn("État des départements", body)
        self.assertIn("Poste vacant", body)
        status, _h, body = c.request("GET", "/departments")
        self.assertEqual(status, 200)
        self.assertIn("nom à retrouver", body)
        # Renommage par l'EMPEREUR
        status, _h, body = c.post_form("/departments", "/departments/1/edit", {
            "name": "Département I — nom à retrouver", "director": "",
            "description": "À retrouver.", "status": "À retrouver"})
        self.assertEqual(status, 200)

        # Décision : création, détail, recherche globale
        status, headers, _b = c.post_form("/decisions/new", "/decisions/new", {
            "title": "Arbitrage du 12 décembre", "decision_date": "2026-12-12",
            "status": "VALIDÉ", "author": "Sa Majesté",
            "body": "Autorité suprême."})
        self.assertEqual(status, 303)
        status, _h, body = c.request("GET", headers["Location"])
        self.assertIn("Autorité suprême", body)
        status, _h, body = c.request("GET", "/search?q=Arbitrage")
        self.assertIn("Arbitrage du 12 décembre", body)

        # Archives + personnel
        status, headers, _b = c.post_form("/archives/new", "/archives/new", {
            "title": "Constitution reconstituée", "category": "02 — Constitution",
            "status": "À VÉRIFIER", "content": "Vie, peuple ensemble."})
        self.assertEqual(status, 303)
        status, headers, _b = c.post_form("/personnel/new", "/personnel/new", {
            "name": "Agent Exemple", "rank": "Agent impérial", "function": "",
            "department_id": "", "status": "Actif", "notes": ""})
        self.assertEqual(headers["Location"], "/personnel")
        status, _h, body = c.request("GET", "/personnel")
        self.assertIn("vacant", body)

        # Sauvegarde par l'EMPEREUR
        _s, _h, body = c.request("GET", "/system")
        self.assertIn("NOVA CORE", body)
        status, headers, body = c.request(
            "POST", "/system/backup", {"csrf": c.csrf(body)})
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers.get("Content-Disposition", ""))

        # Agent : lecture des modules oui, écriture et sauvegarde non
        c.post_form("/users", "/users", {
            "username": "agent1", "display_name": "Agent", "role": "AGENT",
            "password": PASSWORD})
        agent = Client(self.port)
        _s, _h, body = agent.request("GET", "/login")
        agent.request("POST", "/login", {"csrf": agent.csrf(body),
                                         "username": "agent1", "password": PASSWORD})
        for path in ("/departments", "/decisions", "/archives", "/personnel",
                     "/search", "/account"):
            status, _h, _b = agent.request("GET", path)
            self.assertEqual(status, 200, path)
        status, _h, _b = agent.request("GET", "/decisions/new")
        self.assertEqual(status, 403)
        _s, _h, body = agent.request("GET", "/dashboard")
        status, _h, _b = agent.request("POST", "/system/backup",
                                       {"csrf": agent.csrf(body)})
        self.assertEqual(status, 403)
        status, _h, _b = agent.post_form("/departments", "/departments/1/edit", {
            "name": "Pirate", "director": "", "description": "", "status": "Actif"})
        self.assertEqual(status, 403)

        # Réinitialisation par l'EMPEREUR -> changement forcé à la connexion
        _s, _h, body = c.request("GET", "/users")
        agent_id = re.search(r"/users/(\d+)/reset-password", body).group(1)
        status, _h, body = c.request("POST", f"/users/{agent_id}/reset-password", {
            "csrf": c.csrf(body), "temporary_password": "temporaire-12345"})
        self.assertIn("réinitialisé", body)
        agent2 = Client(self.port)
        _s, _h, body = agent2.request("GET", "/login")
        _s, headers, _b = agent2.request("POST", "/login", {
            "csrf": agent2.csrf(body), "username": "agent1",
            "password": "temporaire-12345"})
        self.assertEqual(headers["Location"], "/account")
        _s, headers, _b = agent2.request("GET", "/dashboard")
        self.assertEqual(headers["Location"], "/account")
        status, _h, body = agent2.post_form("/account", "/account/password", {
            "current_password": "temporaire-12345",
            "new_password": "definitif-12345", "new_password2": "definitif-12345"})
        self.assertIn("Mot de passe modifié", body)
        status, _h, _b = agent2.request("GET", "/dashboard")
        self.assertEqual(status, 200)

        # Double authentification de bout en bout (compte EMPEREUR)
        status, _h, body = c.post_form("/account", "/account/totp/begin",
                                       {"password": PASSWORD})
        secret = re.search(r"Secret : <code[^>]*>([A-Z2-7]+)</code>", body).group(1)
        status, _h, body = c.request("POST", "/account/totp/confirm", {
            "csrf": c.csrf(body), "password": PASSWORD,
            "code": totp_code(secret)})
        self.assertIn("codes de secours", body)
        _s, _h, body = c.request("GET", "/dashboard")
        c.request("POST", "/logout", {"csrf": c.csrf(body)})
        _s, _h, body = c.request("GET", "/login")
        _s, headers, _b = c.request("POST", "/login", {
            "csrf": c.csrf(body), "username": "empereur", "password": PASSWORD})
        self.assertEqual(headers["Location"], "/login/totp")
        _s, _h, body = c.request("GET", "/login/totp")
        status, _h, body = c.request("POST", "/login/totp", {
            "csrf": c.csrf(body), "code": "000000"
            if totp_code(secret) != "000000" else "111111"})
        self.assertEqual(status, 401)
        _s, _h, body = c.request("GET", "/login/totp")
        _s, headers, _b = c.request("POST", "/login/totp", {
            "csrf": c.csrf(body),
            # code d'activation consommé : période suivante
            "code": totp_code(secret, time.time() + 30)})
        self.assertEqual(headers["Location"], "/dashboard")


if __name__ == "__main__":
    unittest.main()
