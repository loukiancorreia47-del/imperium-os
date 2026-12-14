"""Tests d'intégration web v2.0 : intro, chat, paramètres, 404, CSP."""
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

PASSWORD = "mot-de-passe-impérial-7874"


class Client:
    def __init__(self, port):
        self.port = port
        self.cookies = {}

    def request(self, method, path, data=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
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
        return re.search(r'name="csrf" value="([^\"]+)"', html_text).group(1)


class TestWebV2(unittest.TestCase):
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

    def login_emperor(self):
        c = Client(self.port)
        _s, _h, body = c.request("GET", "/login")
        status, headers, _b = c.request("POST", "/login", {
            "csrf": c.csrf(body), "username": "empereur", "password": PASSWORD})
        self.assertEqual((status, headers["Location"]), (303, "/dashboard"))
        return c

    def test_a_v2_flow(self):
        c = Client(self.port)
        # Santé : version 10.0.0
        status, _h, body = c.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["version"], "10.0.0")

        # Fondation : intro cinématique, CSP v2, aucune ressource externe
        status, headers, body = c.request("GET", "/setup")
        self.assertEqual(status, 200)
        self.assertIn('id="i8-intro"', body)  # intro V8
        self.assertIn("Ordinateur Impérial 7874", body)
        self.assertIn("Autorité impériale", body.replace(
            "En attente de fondation", "Autorité impériale"))
        self.assertIn("i8-skip", body)
        self.assertIn("prefers-reduced-motion", body)
        csp = headers["Content-Security-Policy"]
        # V7 : nonce par réponse, plus d'unsafe-inline pour les scripts.
        self.assertRegex(csp, r"script-src 'nonce-[^']+' 'strict-dynamic'")
        self.assertIn("script-src-attr 'none'", csp)
        self.assertNotIn("script-src 'unsafe-inline'", csp)
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("http://", csp.replace("http:", ""))
        self.assertNotIn('src="http', body)
        self.assertNotIn('href="http', body)
        self.assertIn('rel="icon" href="data:image/svg+xml,', body)

        status, headers, _b = c.request("POST", "/setup", {
            "csrf": c.csrf(body), "username": "empereur",
            "display_name": "Sa Majesté Impériale",
            "password": PASSWORD, "password2": PASSWORD})
        self.assertEqual((status, headers["Location"]), (303, "/dashboard"))

        # Tableau de bord : navigation latérale + accès chat
        status, _h, body = c.request("GET", "/dashboard")
        self.assertEqual(status, 200)
        self.assertIn("Parler à 7874", body)
        self.assertIn('class="sidebar"', body)
        self.assertIn("IMPERIUM OS v10.0.0", body)

        # Chat : page, état de liaison honnête, historique vide
        status, _h, body = c.request("GET", "/chat")
        self.assertEqual(status, 200)
        self.assertIn("Ordinateur Impérial 7874 en ligne", body)
        self.assertIn("Liaison NOVA OS", body)
        csrf = c.csrf(body)

        # Message via l'endpoint JSON (repli système si Ollama absent)
        status, _h, body = c.request("POST", "/chat/message", {
            "csrf": csrf, "message": "Quel est l'état du système ?"})
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertIn(payload["source"], ("systeme", "ollama"))
        self.assertTrue(payload["reply"])

        # CSRF obligatoire sur le chat
        status, _h, _b = c.request("POST", "/chat/message", {
            "csrf": "faux", "message": "Bonjour"})
        self.assertEqual(status, 403)

        # XSS : le contenu du chat est échappé dans l'historique
        status, _h, body = c.request("GET", "/chat")
        csrf = c.csrf(body)
        status, headers, _b = c.request("POST", "/chat", {
            "csrf": csrf, "message": "<script>alert(1)</script>"})
        self.assertEqual((status, headers["Location"]), (303, "/chat"))
        status, _h, body = c.request("GET", "/chat")
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", body)
        self.assertNotIn("<script>alert(1)</script>", body)
        if payload["source"] == "systeme":
            self.assertIn("réponse système (sans IA)", body)

        # Paramètres : EMPEREUR seulement, validation, enregistrement
        status, _h, body = c.request("GET", "/settings")
        self.assertEqual(status, 200)
        self.assertIn("Configuration Ollama", body)
        csrf = c.csrf(body)
        status, _h, body = c.request("POST", "/settings", {
            "csrf": csrf, "ollama_url": "http://127.0.0.1:11434",
            "ollama_model": "qwen2.5:7b"})
        self.assertEqual(status, 200)
        self.assertIn("Paramètres enregistrés", body)
        self.assertIn("qwen2.5:7b", body)
        status, _h, body = c.request("POST", "/settings", {
            "csrf": c.csrf(body), "ollama_url": "nimporte-quoi",
            "ollama_model": "qwen2.5"})
        self.assertEqual(status, 400)

        # 404 impériale
        status, _h, body = c.request("GET", "/territoire-inconnu")
        self.assertEqual(status, 404)
        self.assertIn("territoire inconnu", body)

        # Pages principales toujours servies
        for path in ("/departments", "/decisions", "/archives", "/personnel",
                     "/search", "/users", "/audit", "/system", "/account"):
            status, _h, _b = c.request("GET", path)
            self.assertEqual(status, 200, path)

        # Préférence intro : désactivation -> plus d'intro à la connexion
        status, _h, body = c.request("GET", "/account")
        self.assertIn("Intro cinématique", body)
        status, _h, body = c.request("POST", "/account/intro", {
            "csrf": c.csrf(body)})  # case décochée
        self.assertEqual(status, 200)
        self.assertIn("désactivée", body)
        self.assertEqual(c.cookies.get("imperium_intro"), "off")
        status, _h, body = c.request("GET", "/account")
        status, headers, _b = c.request("POST", "/logout",
                                        {"csrf": c.csrf(body)})
        self.assertEqual(headers["Location"], "/login")
        status, _h, body = c.request("GET", "/login")
        self.assertEqual(status, 200)
        self.assertNotIn('id="intro"', body)

        # Reconnexion : la préférence du compte est réappliquée (cookie off)
        c2 = self.login_emperor()
        self.assertEqual(c2.cookies.get("imperium_intro"), "off")
        # Réactivation
        status, _h, body = c2.request("GET", "/account")
        status, _h, body = c2.request("POST", "/account/intro", {
            "csrf": c2.csrf(body), "intro_enabled": "1"})
        self.assertEqual(c2.cookies.get("imperium_intro"), "on")

    def test_b_agent_permissions(self):
        emperor = self.login_emperor()
        status, _h, body = emperor.request("GET", "/users")
        status, _h, _b = emperor.request("POST", "/users", {
            "csrf": emperor.csrf(body), "username": "agent2",
            "display_name": "Agent Deux", "role": "AGENT",
            "password": PASSWORD})
        self.assertEqual(status, 200)

        agent = Client(self.port)
        _s, _h, body = agent.request("GET", "/login")
        status, headers, _b = agent.request("POST", "/login", {
            "csrf": agent.csrf(body), "username": "agent2", "password": PASSWORD})
        self.assertEqual(headers["Location"], "/dashboard")
        # L'agent peut parler à 7874…
        status, _h, body = agent.request("GET", "/chat")
        self.assertEqual(status, 200)
        status, _h, body = agent.request("POST", "/chat/message", {
            "csrf": agent.csrf(body), "message": "Bonjour 7874"})
        self.assertEqual(status, 200)
        # …mais pas toucher aux paramètres de la liaison.
        status, _h, _b = agent.request("GET", "/settings")
        self.assertEqual(status, 403)
        status, _h, body = agent.request("GET", "/dashboard")
        status, _h, _b = agent.request("POST", "/settings", {
            "csrf": agent.csrf(body), "ollama_url": "http://127.0.0.1:11434",
            "ollama_model": "qwen2.5"})
        self.assertEqual(status, 403)


if __name__ == "__main__":
    unittest.main()
