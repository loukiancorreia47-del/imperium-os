"""Tests web V6.0 : dispatch web60, permissions, échappement XSS,
labels for/id, Post/Redirect/Get, flux SSE, et intégration HTTP
réelle via web.py (CSRF vérifié avant dispatch, session requise).
"""
import http.client
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import views60, web60
from imperium_os.db import Database, iso, utcnow
from imperium_os.identity import IdentityService
from imperium_os.modules import EmpireService
from imperium_os.web import serve


class FakeApp:
    def __init__(self, db):
        self.db = db


class FakeHandler:
    """Handler factice fidèle au contrat réel (page/forbidden/
    not_found/redirect/send_json + écriture SSE)."""

    def __init__(self):
        self.ip = "127.0.0.1"
        self.pages = []
        self.redirects = []
        self.json_sent = []
        self.forbidden_calls = 0
        self.not_found_calls = 0
        self.headers = {}
        self.status = None
        self.sent_headers = {}
        self.stream = []
        self.close_connection = False

    def page(self, user, csrf, title, body, status=None, cookies=()):
        self.pages.append((title, body))
        return True

    def forbidden(self, user=None):
        self.forbidden_calls += 1
        return True

    def not_found(self, user, csrf, cookies=()):
        self.not_found_calls += 1
        return True

    def redirect(self, location, extra_cookies=()):
        self.redirects.append(location)
        return True

    def send_json(self, payload, status=None):
        self.json_sent.append(payload)
        return True

    # -- surface SSE
    def send_response(self, status):
        self.status = status

    def send_header(self, name, value):
        self.sent_headers[name] = value

    def end_headers(self):
        pass

    def _security_headers(self):
        self.sent_headers["X-Frame-Options"] = "DENY"

    def _write(self, data):
        self.stream.append(data.decode("utf-8"))

    @property
    def last_body(self):
        return self.pages[-1][1]


class WebV60Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = Database(os.path.join(self.tmp, "t.db"))
        self.identity = IdentityService(self.db)
        self.empereur = self.identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.agent = self.identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.app = FakeApp(self.db)
        self.handler = FakeHandler()
        self.csrf = "jeton-csrf-test"
        self.service = web60.register(self.app)
        self.empire = EmpireService(self.db)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def get(self, path, user=None, query=None):
        return web60.handle_get(self.app, self.handler,
                                user or self.empereur, self.csrf,
                                path, query or {}, ())

    def post(self, path, form, user=None, files=None):
        form = {"csrf": self.csrf, **form}
        return web60.handle_post(self.app, self.handler,
                                 user or self.empereur, self.csrf,
                                 path, form, files)


class TestDispatch(WebV60Base):
    def test_toutes_les_pages_get(self):
        for path in ("/v60", "/v60/favoris", "/v60/vues",
                     "/v60/import", "/v60/corbeille",
                     "/v60/notifications",
                     "/v60/listes/decisions", "/v60/listes/documents",
                     "/v60/listes/taches", "/v60/listes/objectifs",
                     "/v60/listes/personnel",
                     "/v60/listes/equipements"):
            self.assertTrue(self.get(path), path)
        self.assertFalse(self.get("/v60/inconnu"))
        self.assertFalse(self.get("/v60/listes/tresor"))

    def test_permissions_par_route(self):
        # Corbeille : trash.manage = EMPEREUR seul (existant).
        self.assertTrue(self.get("/v60/corbeille", user=self.agent))
        self.assertEqual(self.handler.forbidden_calls, 1)
        self.post("/v60/corbeille/restaurer",
                  {"source": "orphelin", "kind": "tache", "ref_id": "1"},
                  user=self.agent)
        self.assertEqual(self.handler.forbidden_calls, 2)
        # Favoris/commentaires/vues : ouverts à l'AGENT.
        self.assertTrue(self.get("/v60/favoris", user=self.agent))
        self.assertTrue(self.get("/v60/vues", user=self.agent))

    def test_fiche_objet_et_404_sans_fuite(self):
        decision = self.empire.create_decision(
            self.empereur, "Décision visible", "2026-12-13", "Corps",
            "PROPOSÉ", "7874")
        self.assertTrue(
            self.get(f"/v60/objets/decision/{decision['id']}",
                     user=self.agent))
        self.assertIn("Décision visible", self.handler.last_body)
        self.assertIn("Historique d'activité", self.handler.last_body)
        self.get("/v60/objets/decision/9999", user=self.agent)
        self.assertEqual(self.handler.not_found_calls, 1)


class TestParcours(WebV60Base):
    def test_favori_commentaire_vue_prg(self):
        decision = self.empire.create_decision(
            self.empereur, "À épingler", "2026-12-13", "", "PROPOSÉ",
            "7874")
        self.post("/v60/favoris/basculer",
                  {"kind": "decision", "ref_id": str(decision["id"]),
                   "pinned": "1"}, user=self.agent)
        self.assertIn("notice=", self.handler.redirects[-1])
        self.get("/v60/favoris", user=self.agent)
        self.assertIn("À épingler", self.handler.last_body)
        self.assertIn("Épinglé", self.handler.last_body)

        self.post("/v60/commentaires",
                  {"kind": "decision", "ref_id": str(decision["id"]),
                   "body": "Avis <script>alert(1)</script>"},
                  user=self.agent)
        self.assertTrue(self.handler.redirects[-1].startswith(
            f"/v60/objets/decision/{decision['id']}"))
        self.get(f"/v60/objets/decision/{decision['id']}",
                 user=self.empereur)
        body = self.handler.last_body
        self.assertIn("&lt;script&gt;", body)  # échappé
        self.assertNotIn("<script>alert", body)

        self.post("/v60/vues",
                  {"module": "decisions", "name": "Mes proposées",
                   "statut": "PROPOSÉ", "tri": "title", "sens": "asc"},
                  user=self.agent)
        self.get("/v60/listes/decisions", user=self.agent,
                 query={"statut": "PROPOSÉ"})
        self.assertIn("Mes proposées", self.handler.last_body)
        self.assertIn("À épingler", self.handler.last_body)

    def test_import_complet_via_web(self):
        self.post("/v60/import/apercu",
                  {"target": "taches", "format": "csv",
                   "payload": "titre;priorite\nVia web;Haute\n;Basse\n"})
        location = self.handler.redirects[-1]
        self.assertRegex(location, r"^/v60/import/\d+$")
        session_id = location.rsplit("/", 1)[1]
        # Rien d'écrit avant confirmation.
        self.assertEqual(
            self.db.query_one("SELECT COUNT(*) FROM tasks")[0], 0)
        self.get(location)
        self.assertIn("Rapport ligne par ligne",
                      self.handler.last_body)
        self.assertIn("Correspondance de colonnes",
                      self.handler.last_body)
        self.post(f"/v60/import/{session_id}/confirmer",
                  {"mode": "valides"})
        self.assertIn("Import%20confirm", self.handler.redirects[-1])
        self.assertEqual(
            self.db.query_one("SELECT COUNT(*) FROM tasks")[0], 1)
        # L'AGENT ne peut pas importer (permission d'écriture absente).
        self.post("/v60/import/apercu",
                  {"target": "taches", "format": "csv",
                   "payload": "titre\nInterdite\n"}, user=self.agent)
        self.assertIn("erreur=", self.handler.redirects[-1])

    def test_import_multipart_fichier_json(self):
        files = {"upload": {
            "filename": "taches.json",
            "data": b'[{"titre": "Depuis fichier"}]',
            "content_type": "application/json"}}
        self.post("/v60/import/apercu",
                  {"target": "taches", "format": "csv", "payload": ""},
                  files=files)
        location = self.handler.redirects[-1]
        self.assertRegex(location, r"^/v60/import/\d+$")
        self.get(location)
        self.assertIn("Depuis fichier", self.handler.last_body)

    def test_corbeille_restauration_via_web(self):
        decision = self.empire.create_decision(
            self.empereur, "À restaurer", "2026-12-13", "", "PROPOSÉ",
            "7874")
        now = iso(utcnow())
        self.db.execute(
            "UPDATE decisions SET deleted_at = ? WHERE id = ?",
            (now, decision["id"]))
        self.get("/v60/corbeille")
        self.assertIn("À restaurer", self.handler.last_body)
        self.assertIn("Suppression douce", self.handler.last_body)
        self.post("/v60/corbeille/restaurer",
                  {"source": "orphelin", "kind": "decision",
                   "ref_id": str(decision["id"])})
        self.assertIn("notice=", self.handler.redirects[-1])
        self.assertIsNotNone(
            self.empire.get_decision(self.empereur, decision["id"]))


class TestSSE(WebV60Base):
    def test_flux_initial_et_notification(self):
        now = iso(utcnow())
        self.db.execute(
            "INSERT INTO notifications(user_id, title, body, created_at)"
            " VALUES (?, 'Ancienne', '', ?)", (self.agent.id, now))
        cursor = self.service.notifications_since(
            self.agent, 0)["last_id"]
        self.db.execute(
            "INSERT INTO notifications(user_id, title, body, created_at)"
            " VALUES (?, 'Nouvelle <b>', 'Détail', ?)",
            (self.agent.id, now))
        self.assertTrue(self.get(
            "/events/stream", user=self.agent,
            query={"since": str(cursor), "duree": "0"}))
        self.assertEqual(self.handler.status, 200)
        self.assertEqual(self.handler.sent_headers["Content-Type"],
                         "text/event-stream; charset=utf-8")
        self.assertEqual(self.handler.sent_headers["Cache-Control"],
                         "no-cache")
        flux = "".join(self.handler.stream)
        self.assertIn("event: pret", flux)
        self.assertIn("event: notification", flux)
        self.assertIn("Nouvelle <b>", flux)  # JSON, pas du HTML
        self.assertNotIn("Ancienne", flux)  # curseur respecté
        self.assertTrue(self.handler.close_connection)

    def test_polling_json_de_repli(self):
        self.assertTrue(self.get("/v60/notifications.json",
                                 user=self.agent,
                                 query={"since": "0"}))
        payload = self.handler.json_sent[-1]
        self.assertIn("last_id", payload)
        self.assertIn("unread", payload)

    def test_page_notifications_js(self):
        self.get("/v60/notifications", user=self.agent)
        body = self.handler.last_body
        self.assertIn("EventSource", body)
        self.assertIn("/events/stream", body)
        self.assertIn("/v60/notifications.json", body)  # repli polling


class TestVuesHtml(WebV60Base):
    def test_labels_et_csrf_dans_les_formulaires(self):
        self.get("/v60/import")
        body = self.handler.last_body
        for champ in ("import-cible", "import-format",
                      "import-fichier", "import-payload"):
            self.assertIn(f'for="{champ}"', body)
            self.assertIn(f'id="{champ}"', body)
        self.assertIn(f'name="csrf" value="{self.csrf}"', body)
        self.get("/v60/favoris")
        self.assertIn('for="fav-q"', self.handler.last_body)
        self.get("/v60/listes/decisions")
        self.assertIn('for="liste-q"', self.handler.last_body)
        self.assertIn('for="vue-nom"', self.handler.last_body)

    def test_echappement_titres(self):
        self.empire.create_decision(
            self.empereur, 'Titre "piège" <img src=x>',
            "2026-12-13", "", "PROPOSÉ", "7874")
        self.get("/v60/listes/decisions")
        body = self.handler.last_body
        self.assertNotIn("<img src=x>", body)
        self.assertIn("&lt;img", body)


class Client:
    def __init__(self, port):
        self.port = port
        self.cookies = {}

    def request(self, method, path, data=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port,
                                          timeout=10)
        headers = {}
        body = None
        if self.cookies:
            headers["Cookie"] = "; ".join(
                f"{k}={v}" for k, v in self.cookies.items())
        if data is not None:
            body = urlencode(data)
            headers["Content-Type"] = \
                "application/x-www-form-urlencoded"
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
        return re.search(r'name="csrf" value="([^"]+)"',
                         html_text).group(1)


class TestIntegrationHttpReelle(unittest.TestCase):
    """Branchement web.py : session, CSRF avant dispatch, SSE réel."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.server = serve("127.0.0.1", 0,
                           str(Path(cls.tmp.name) / "test.db"))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def test_parcours_v60_et_sse(self):
        c = Client(self.port)
        # Sans session : le flux SSE redirige vers la connexion.
        status, headers, _b = c.request("GET", "/events/stream?duree=0")
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/login")
        # Initialisation de l'EMPEREUR.
        _s, _h, body = c.request("GET", "/setup")
        status, headers, _b = c.request("POST", "/setup", {
            "csrf": c.csrf(body), "username": "empereur",
            "display_name": "Sa Majesté Impériale",
            "password": "motdepasse-tres-long-1",
            "password2": "motdepasse-tres-long-1"})
        self.assertEqual(headers["Location"], "/dashboard")
        # Schéma porté à v8 par le démarrage.
        self.assertEqual(self.server.app.db.schema_version(), 14)
        # Centre V6.0 et favoris accessibles.
        status, _h, body = c.request("GET", "/v60")
        self.assertEqual(status, 200)
        self.assertIn("Centre V6.0", body)
        status, _h, body = c.request("GET", "/v60/favoris")
        self.assertEqual(status, 200)
        # CSRF invalide : refusé avant dispatch.
        status, _h, _b = c.request("POST", "/v60/favoris/basculer", {
            "csrf": "faux", "kind": "page", "ref_id": "/dashboard"})
        self.assertEqual(status, 403)
        # POST valide : Post/Redirect/Get.
        status, headers, _b = c.request("POST", "/v60/favoris/basculer", {
            "csrf": c.csrf(body), "kind": "page",
            "ref_id": "/dashboard", "pinned": "1"})
        self.assertEqual(status, 303)
        self.assertIn("notice=", headers["Location"])
        status, _h, body = c.request("GET", "/v60/favoris")
        self.assertIn("Salle de contrôle", body)
        # Flux SSE réel, borné à 0 s : événement initial puis fermeture.
        status, headers, body = c.request(
            "GET", "/events/stream?since=0&duree=0")
        self.assertEqual(status, 200)
        self.assertIn("text/event-stream", headers["Content-Type"])
        self.assertIn("event: pret", body)


if __name__ == "__main__":
    unittest.main()
