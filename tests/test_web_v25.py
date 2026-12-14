"""Tests d'intégration web v2.5 : salle de contrôle, globe, chronologie,
nomination, vote, coffre, PWA, API, OVERDRIVE, abandon de connexion."""
import http.client
import json
import re
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.web import serve

PASSWORD = "mot-de-passe-empereur-150"
VAULT_PASSWORD = "mot-de-passe-coffre-tres-long"


class Client:
    def __init__(self, port):
        self.port = port
        self.cookies = {}

    def request(self, method, path, data=None, headers=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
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


class TestWebV25(unittest.TestCase):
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

    def login(self, username="empereur", password=PASSWORD):
        c = Client(self.port)
        _s, _h, body = c.request("GET", "/login")
        status, headers, _b = c.request("POST", "/login", {
            "csrf": c.csrf(body), "username": username, "password": password})
        self.assertEqual((status, headers["Location"]), (303, "/dashboard"))
        return c

    def test_a_v25_flow(self):
        c = Client(self.port)
        status, _h, body = c.request("GET", "/health")
        self.assertEqual(json.loads(body)["version"], "10.0.0")

        # PWA publique : manifest, service worker, icônes, hors-ligne
        status, headers, body = c.request("GET", "/manifest.webmanifest")
        self.assertEqual(status, 200)
        manifest = json.loads(body)
        self.assertEqual(manifest["display"], "standalone")
        status, _h, body = c.request("GET", "/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("/offline", body)
        self.assertNotIn("/dashboard", body.split("SHELL=")[1].split(";")[0])
        status, headers, _b = c.request("GET", "/icon-192.png")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/png")
        status, _h, body = c.request("GET", "/offline")
        self.assertEqual(status, 200)
        self.assertIn("Hors", body)

        # Fondation
        _s, _h, body = c.request("GET", "/setup")
        status, headers, _b = c.request("POST", "/setup", {
            "csrf": c.csrf(body), "username": "empereur",
            "display_name": "Sa Majesté Impériale",
            "password": PASSWORD, "password2": PASSWORD})
        self.assertEqual((status, headers["Location"]), (303, "/dashboard"))

        # Salle de contrôle + briefing + palette + état JSON
        status, _h, body = c.request("GET", "/dashboard")
        self.assertEqual(status, 200)
        self.assertIn("Salle de", body)
        self.assertIn("Briefing de 7874", body)
        self.assertIn('id="palette"', body)
        self.assertIn("Ctrl+K", body)
        self.assertIn("manifest.webmanifest", body)
        csrf = c.csrf(body)
        status, _h, body = c.request("GET", "/control/state")
        state = json.loads(body)
        self.assertIn("compteurs", state)
        self.assertTrue(state["alertes"])
        status, _h, body = c.request("GET", "/palette?q=vote")
        results = json.loads(body)["resultats"]
        self.assertTrue(any(r["lien"] == "/polls" for r in results))

        # Globe + chronologie
        status, _h, body = c.request("GET", "/globe")
        self.assertEqual(status, 200)
        self.assertIn('id="globe"', body)
        self.assertIn("Capitale — à définir", body)
        status, _h, body = c.request("GET", "/chronology")
        self.assertEqual(status, 200)
        self.assertIn("Hugo Vargas", body)
        self.assertIn("150", body)

        # Cérémonie de nomination du Grand Chancelier
        status, _h, body = c.request("GET", "/nominations")
        self.assertIn("vacant", body)
        status, headers, _b = c.request("POST", "/nominations", {
            "csrf": c.csrf(body), "name": "Claire Exemple",
            "rank": "Grand Chancelier", "function": "",
            "department_id": "", "remuneration": "", "confirm": "1"})
        self.assertEqual(status, 303)
        official_url = headers["Location"]
        status, _h, body = c.request("GET", official_url)
        self.assertIn("CONTRAT DE FONCTION", body)
        self.assertIn("Claire Exemple", body)
        status, _h, body = c.request("GET", official_url + "/print")
        self.assertEqual(status, 200)
        self.assertIn("Vie, peuple ensemble", body)
        status, headers, body = c.request("GET", official_url + "/download")
        self.assertIn("attachment", headers["Content-Disposition"])
        status, _h, body = c.request("GET", "/personnel")
        self.assertIn("Claire Exemple", body)

        # Document officiel numéroté
        status, _h, body = c.request("GET", "/official")
        status, headers, _b = c.request("POST", "/official", {
            "csrf": c.csrf(body), "kind": "decret",
            "title": "Décret de test", "recipient": "Empire",
            "body": "Par la présente, l'Empire décrète."})
        self.assertEqual(status, 303)

        # Vote mondial : création, vote, doublon refusé, clôture
        status, _h, body = c.request("GET", "/polls")
        status, headers, _b = c.request("POST", "/polls", {
            "csrf": c.csrf(body), "question": "Question de test ?",
            "description": "", "options": "Oui\nNon", "closes_at": ""})
        self.assertEqual(status, 303)
        poll_url = headers["Location"]
        status, _h, body = c.request("GET", poll_url)
        option_id = re.search(
            r'name="option_id" value="(\d+)"', body).group(1)
        status, _h, _b = c.request("POST", poll_url + "/vote", {
            "csrf": c.csrf(body), "option_id": option_id})
        self.assertEqual(status, 303)
        status, _h, body = c.request("GET", poll_url)
        self.assertIn("1 voix", body)
        status, _h, body = c.request("POST", poll_url + "/vote", {
            "csrf": csrf, "option_id": option_id})
        self.assertEqual(status, 400)  # déjà voté, changement non autorisé
        status, _h, body = c.request("GET", poll_url)
        status, _h, _b = c.request("POST", poll_url + "/close", {
            "csrf": c.csrf(body), "confirm": "1"})
        self.assertEqual(status, 303)
        status, _h, body = c.request("GET", "/decisions")
        self.assertIn("Résultat du vote mondial", body)

        # Coffre-fort : initialisation, déverrouillage, dépôt, lecture
        status, _h, body = c.request("GET", "/vault")
        self.assertIn("Initialiser le coffre-fort", body)
        self.assertIn("contenu perdu", body)
        status, _h, _b = c.request("POST", "/vault/setup", {
            "csrf": c.csrf(body), "vault_password": VAULT_PASSWORD,
            "vault_password2": VAULT_PASSWORD})
        self.assertEqual(status, 303)
        status, _h, body = c.request("GET", "/vault")
        self.assertIn("Coffre verrouillé", body)
        status, _h, body = c.request("POST", "/vault/unlock", {
            "csrf": c.csrf(body), "vault_password": "mauvais-mot-de-passe!!"})
        self.assertEqual(status, 400)
        status, _h, body = c.request("GET", "/vault")
        status, _h, _b = c.request("POST", "/vault/unlock", {
            "csrf": c.csrf(body), "vault_password": VAULT_PASSWORD})
        self.assertEqual(status, 303)
        status, _h, body = c.request("GET", "/vault")
        self.assertIn("Coffre déverrouillé", body)
        status, _h, _b = c.request("POST", "/vault/add", {
            "csrf": c.csrf(body), "title": "Secret",
            "content": "Contenu du coffre."})
        self.assertEqual(status, 303)
        status, _h, body = c.request("GET", "/vault")
        doc_url = re.search(r'href="(/vault/\d+)"', body).group(1)
        status, _h, body = c.request("GET", doc_url)
        self.assertIn("Contenu du coffre.", body)

        # Notifications + OVERDRIVE + voix dans le chat
        status, _h, body = c.request("GET", "/notifications")
        self.assertEqual(status, 200)
        self.assertIn("Nomination", body)
        status, _h, body = c.request("GET", "/overdrive")
        self.assertEqual(status, 200)
        self.assertIn("aucune légitimité politique", body)
        status, _h, body = c.request("GET", "/chat")
        self.assertIn("voice-mic", body)
        self.assertIn("SpeechRecognition", body)
        self.assertIn("speechSynthesis", body)

        # Préférences : thème pourpre appliqué
        status, _h, body = c.request("GET", "/account")
        status, _h, body = c.request("POST", "/account/preferences", {
            "csrf": c.csrf(body), "theme": "pourpre",
            "briefing_enabled": "1", "crest_initials": "LC",
            "crest_emblem": "aigle", "crest_color": "#c9a2ff"})
        self.assertEqual(status, 200)
        self.assertIn("theme-pourpre", body)

        # Clé API + appels REST
        status, _h, body = c.request("GET", "/api-keys")
        status, _h, body = c.request("POST", "/api-keys", {
            "csrf": c.csrf(body), "name": "NOVA OS", "scope_read": "1",
            "scope_write_decisions": "1"})
        self.assertEqual(status, 200)
        api_key = re.search(r"(imp_[A-Za-z0-9_\-]+)", body).group(1)
        anon = Client(self.port)
        status, _h, body = anon.request(
            "GET", "/api/v1/etat",
            headers={"Authorization": f"Bearer {api_key}"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["version"], "10.0.0")
        status, _h, body = anon.request(
            "POST", "/api/v1/decisions",
            headers={"Authorization": f"Bearer {api_key}",
                     "Content-Type": "application/json"},
            raw=json.dumps({"title": "Décision API", "body": "Via NOVA OS",
                            "status": "PROPOSÉ"}))
        self.assertEqual(status, 201)
        status, _h, _b = anon.request(
            "POST", "/api/v1/personnel",
            headers={"Authorization": f"Bearer {api_key}",
                     "Content-Type": "application/json"},
            raw=json.dumps({"name": "Interdit"}))
        self.assertEqual(status, 403)  # scope write:personnel absent
        status, _h, _b = anon.request("GET", "/api/v1/etat")
        self.assertEqual(status, 403)  # sans clé

    def test_b_agent_permissions(self):
        emperor = self.login()
        _s, _h, body = emperor.request("GET", "/users")
        status, _h, _b = emperor.request("POST", "/users", {
            "csrf": emperor.csrf(body), "username": "agent25",
            "display_name": "Agent 25",
            "password": "mot-de-passe-agent-123", "role": "AGENT"})
        self.assertEqual(status, 200)
        agent = self.login("agent25", "mot-de-passe-agent-123")
        for path in ("/vault", "/overdrive", "/api-keys", "/nominations"):
            status, _h, _b = agent.request("GET", path)
            self.assertEqual(status, 403, path)
        for path in ("/dashboard", "/globe", "/chronology", "/polls",
                     "/notifications", "/official"):
            status, _h, _b = agent.request("GET", path)
            self.assertEqual(status, 200, path)

    def test_c_client_abort_no_traceback(self):
        """Retour terrain v2.0 : navigateur qui abandonne en pleine réponse.

        On ouvre une connexion, on demande une grosse page, on coupe
        brutalement (RST) : le serveur doit rester vivant et silencieux.
        """
        emperor = self.login()
        cookie = "; ".join(f"{k}={v}" for k, v in emperor.cookies.items())
        for _ in range(5):
            sock = socket.create_connection(("127.0.0.1", self.port),
                                            timeout=5)
            sock.sendall(
                f"GET /chronology HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                f"Cookie: {cookie}\r\nConnection: close\r\n\r\n".encode())
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                            b"\x01\x00\x00\x00\x00\x00\x00\x00")
            sock.close()
        # Le serveur répond toujours normalement ensuite.
        status, _h, body = emperor.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["version"], "10.0.0")


if __name__ == "__main__":
    unittest.main()
