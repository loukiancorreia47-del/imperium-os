"""Tests d'intégration V8.0 : dispatch web80 en HTTP réel.

Serveur éphémère (port 0), base temporaire hors ``data/``, vrai
PBKDF2 pour les comptes de classe. Couvre : intro d'allumage sur
/login, pages V8 en 200 (design/admin/cœur), CSP à marqueur propre
sans unsafe-inline, permissions serveur par rôle, gate maintenance
(503 non-EMPEREUR, liste blanche statut/mentions), POST PRG
(mural persisté, onboarding, délégation, rétention simulée),
téléchargements (export personnel, archive froide chiffrée),
migration schéma v11 -> v13 sans perte (V8 puis V10), version 10.0.0.
"""
import http.client
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import web80  # noqa: E402
from imperium_os.db import Database  # noqa: E402
from imperium_os.security import new_token  # noqa: E402
from imperium_os.web import serve  # noqa: E402

EMP_PWD = "Phrase-de-passe-imperiale-7874!"
AGENT_PWD = "Phrase-de-passe-agent-1234!"


class WebV8Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(
            prefix="imperium-web-v8-", ignore_cleanup_errors=True)
        cls.server = serve("127.0.0.1", 0,
                           os.path.join(cls.tmp.name, "test.db"))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.app = cls.server.app
        cls.empereur = cls.app.identity.create_emperor(
            "empereur", "Sa Majesté", EMP_PWD)
        cls.agent = cls.app.identity.create_account(
            cls.empereur, "agent1", "Agent Un", AGENT_PWD, "AGENT")
        cls.cookies = {}
        cls.csrfs = {}
        for name, pwd in (("empereur", EMP_PWD), ("agent1", AGENT_PWD)):
            result = cls.app.identity.begin_login(
                name, pwd, ip="127.0.0.1")
            cls.csrfs[name] = new_token()
            cls.cookies[name] = (
                f"imperium_session={result['token']}; "
                f"imperium_csrf={cls.csrfs[name]}")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def req(self, method, path, user=None, form=None, raw=None,
            content_type=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port,
                                          timeout=30)
        headers = {"Host": "127.0.0.1"}
        if user:
            headers["Cookie"] = self.cookies[user]
        body = raw
        if form is not None:
            body = urllib.parse.urlencode(
                {"csrf": self.csrfs.get(user, ""), **form})
            headers["Content-Type"] = \
                "application/x-www-form-urlencoded"
        if content_type:
            headers["Content-Type"] = content_type
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        data = response.read()
        result = (response.status, dict(response.getheaders()),
                  data.decode("utf-8", "replace"))
        conn.close()
        return result

    def get(self, path, user="empereur"):
        return self.req("GET", path, user=user)

    # ---------------------------------------------------------- intro
    def test_login_intro_cinematique_et_csp(self):
        status, headers, body = self.req("GET", "/login")
        self.assertEqual(status, 200)
        # Intro d'allumage V8 + écran d'entrée refondu.
        self.assertIn("Autorité impériale reconnue", body)
        self.assertIn("Entrer dans l'Empire", body)
        self.assertIn('name="username"', body)
        self.assertIn('name="password"', body)
        csp = headers.get("Content-Security-Policy", "")
        self.assertNotIn("unsafe-inline", csp)
        self.assertIn("style-src-attr 'none'", csp)
        # D1 : chaque script/style servi porte le nonce de la réponse.
        nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
        tags = re.findall(r"<(?:script|style)[^>]*>", body)
        self.assertTrue(tags)
        for tag in tags:
            self.assertIn(f'nonce="{nonce}"', tag)
        self.assertNotIn("__IMPERIUM_CSP_NONCE__", body)

    def test_login_reel_redirige_dashboard(self):
        status, headers, body = self.req("GET", "/login")
        csrf = re.search(r'name="csrf" value="([^"]+)"', body).group(1)
        cookie = headers["Set-Cookie"].split(";")[0]
        conn = http.client.HTTPConnection("127.0.0.1", self.port,
                                          timeout=30)
        conn.request(
            "POST", "/login",
            body=urllib.parse.urlencode(
                {"csrf": csrf, "username": "empereur",
                 "password": EMP_PWD}),
            headers={"Host": "127.0.0.1", "Cookie": cookie,
                     "Content-Type":
                     "application/x-www-form-urlencoded"})
        response = conn.getresponse()
        response.read()
        self.assertEqual(response.status, 303)
        self.assertEqual(response.getheader("Location"), "/dashboard")
        conn.close()

    # ---------------------------------------------------------- pages
    def test_pages_v8_empereur_200(self):
        for path in ("/v80", "/v80/trone", "/v80/reseau", "/v80/regnes",
                     "/v80/graphiques", "/v80/archives-froides",
                     "/v80/delegations", "/v80/journal", "/v80/mural",
                     "/v80/admin", "/v80/admin/statut",
                     "/v80/admin/alertes", "/v80/admin/metriques",
                     "/v80/admin/retention", "/v80/admin/maintenance",
                     "/v80/confidentialite", "/v80/onboarding",
                     "/v80/mentions"):
            status, _headers, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertIn("IMPERIUM", body, path)

    def test_hub_et_scenes_donnees_reelles(self):
        _s, _h, hub = self.get("/v80")
        self.assertIn("Obsidienne", hub)
        self.assertIn("Comptes actifs", hub)
        _s, _h, trone = self.get("/v80/trone")
        self.assertIn("salle du trône", trone.lower())
        self.assertIn("application/json", trone)
        _s, _h, reseau = self.get("/v80/reseau")
        self.assertIn("7874", reseau)
        self.assertIn("Gardien des Systèmes", reseau)
        _s, _h, regnes = self.get("/v80/regnes")
        self.assertIn("150", regnes)
        self.assertIn("À VÉRIFIER", regnes)

    def test_csp_propre_pages_principales(self):
        for path in ("/dashboard", "/v80", "/v80/admin", "/chat",
                     "/departments", "/v75", "/aide"):
            status, headers, body = self.get(path)
            self.assertEqual(status, 200, path)
            csp = headers.get("Content-Security-Policy", "")
            self.assertNotIn("unsafe-inline", csp, path)
            self.assertNotIn("__IMPERIUM_CSP_NONCE__", body, path)
            self.assertNotIn(' style="', body, path)
            for tag in re.findall(r"<(?:script|style)[^>]*>", body):
                self.assertIn("nonce=", tag, (path, tag))

    def test_layout_graphique_v8(self):
        _s, _h, body = self.get("/dashboard")
        self.assertIn("art-crest", body)          # blason décliné
        self.assertIn("art-ico-", body)           # sprite d'icônes
        self.assertIn("art-motif-", body)         # motifs
        self.assertIn("--v80-gold", body)         # jetons design
        self.assertIn("--art-or", body)           # jetons art
        self.assertIn('class="v80"', body)        # conteneur V8
        self.assertIn("/v80/trone", body)         # navigation V8
        self.assertIn("data:image/svg+xml", body)  # favicon blason

    # ----------------------------------------------------- permissions
    def test_permissions_agent(self):
        for path in ("/v80", "/v80/trone", "/v80/graphiques",
                     "/v80/journal", "/v80/mural",
                     "/v80/confidentialite", "/v80/onboarding",
                     "/v80/mentions", "/v80/admin/statut",
                     "/v80/admin/maintenance"):
            status, _h, _b = self.get(path, user="agent1")
            self.assertEqual(status, 200, path)
        for path in ("/v80/archives-froides", "/v80/delegations",
                     "/v80/admin", "/v80/admin/alertes",
                     "/v80/admin/metriques", "/v80/admin/retention"):
            status, _h, _b = self.get(path, user="agent1")
            self.assertEqual(status, 403, path)

    def test_sans_session_redirige_login(self):
        status, headers, _b = self.req("GET", "/v80")
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/login")

    # ---------------------------------------------------------- POST
    def test_post_mural_persiste_prg(self):
        status, headers, _b = self.req(
            "POST", "/v80/mural", user="agent1",
            form={"interval": "30", "refresh": "300",
                  "density": "normale", "rotation": "1",
                  "panel_horloge": "1", "panel_objectifs": "1"})
        self.assertEqual(status, 303)
        self.assertTrue(headers["Location"].startswith("/v80/mural"))
        _s, _h, body = self.get("/v80/mural", user="agent1")
        self.assertIn("Configuration persistée", body)
        status, _h, _b = self.get("/wall", user="agent1")
        self.assertEqual(status, 200)

    def test_post_onboarding(self):
        status, headers, _b = self.req(
            "POST", "/v80/onboarding/demarrer", user="agent1",
            form={"restart": "1"})
        self.assertEqual(status, 303)
        status, _h, _b = self.req(
            "POST", "/v80/onboarding/avancer", user="agent1", form={})
        self.assertEqual(status, 303)
        _s, _h, body = self.get("/v80/onboarding", user="agent1")
        self.assertEqual(_s, 200)
        self.assertIn("Tour guidé", body)

    def test_post_delegation_et_effectivite(self):
        status, headers, _b = self.req(
            "POST", "/v80/delegations", user="empereur",
            form={"grantee_id": str(self.agent.id), "hours": "24",
                  "reason": "test intégration",
                  "permission_tasks.manage": "1"})
        self.assertEqual(status, 303, headers.get("Location"))
        self.assertNotIn("erreur", headers["Location"])
        # Effective immédiatement pour l'agent (vérifiée en base).
        self.assertTrue(
            web80.can80(self.app, self.agent, "tasks.manage"))
        # Jamais les permissions sensibles.
        self.assertFalse(web80.can80(
            self.app, self.agent, "admin.retention.purge"))

    def test_post_retention_simulation(self):
        status, _h, _b = self.req(
            "POST", "/v80/admin/retention", user="empereur",
            form={"category": "sessions_expirees", "days": "30",
                  "action": "purger", "enabled": "1"})
        self.assertEqual(status, 303)
        status, headers, _b = self.req(
            "POST", "/v80/admin/retention/appliquer", user="empereur",
            form={"category": "sessions_expirees", "mode": "simulation"})
        self.assertEqual(status, 303)
        self.assertIn("Simulation", urllib.parse.unquote(
            headers["Location"]))

    def test_export_personnel_agent(self):
        status, headers, body = self.req(
            "POST", "/v80/confidentialite/export", user="agent1",
            form={})
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers.get("Content-Disposition",
                                                ""))
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        data = json.loads(body)
        self.assertIn("agent1", json.dumps(data))
        self.assertNotIn("password_hash", body)
        self.assertNotIn(AGENT_PWD, body)

    def test_archive_froide_chiffree_empereur_seul(self):
        status, _h, _b = self.req(
            "POST", "/v80/archives-froides/export", user="agent1",
            form={"password": "mot-de-passe-archive-123",
                  "password_confirm": "mot-de-passe-archive-123"})
        self.assertEqual(status, 403)
        status, headers, body = self.req(
            "POST", "/v80/archives-froides/export", user="empereur",
            form={"password": "mot-de-passe-archive-123",
                  "password_confirm": "mot-de-passe-archive-123"})
        self.assertEqual(status, 200)
        self.assertIn(".imp80", headers.get("Content-Disposition", ""))
        # Aucune métadonnée de contenu en clair.
        self.assertNotIn("v80_delegations", body)
        self.assertNotIn("empereur", body)

    def test_csrf_requis(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port,
                                          timeout=30)
        conn.request(
            "POST", "/v80/mural",
            body=urllib.parse.urlencode({"csrf": "faux"}),
            headers={"Host": "127.0.0.1",
                     "Cookie": self.cookies["agent1"],
                     "Content-Type":
                     "application/x-www-form-urlencoded"})
        response = conn.getresponse()
        response.read()
        self.assertEqual(response.status, 403)
        conn.close()

    # ----------------------------------------------------- maintenance
    def test_gate_maintenance(self):
        now = datetime.now(timezone.utc)
        window = self.app.v80_admin.schedule_maintenance(
            self.empereur,
            (now - timedelta(minutes=5)).isoformat(),
            (now + timedelta(hours=1)).isoformat(),
            message="Fenêtre de test V8.")
        try:
            status, _h, body = self.get("/dashboard", user="agent1")
            self.assertEqual(status, 503)
            self.assertIn("Maintenance", body)
            # Liste blanche : statut et mentions restent ouverts.
            for path in ("/v80/admin/statut", "/v80/mentions"):
                status, _h, _b = self.get(path, user="agent1")
                self.assertEqual(status, 200, path)
            # L'EMPEREUR n'est jamais bloqué ; login reste ouvert.
            status, _h, _b = self.get("/dashboard", user="empereur")
            self.assertEqual(status, 200)
            status, _h, _b = self.req("GET", "/login")
            self.assertEqual(status, 200)
            # POST métier bloqué aussi.
            status, _h, _b = self.req(
                "POST", "/v80/mural", user="agent1",
                form={"interval": "30", "refresh": "300",
                      "density": "normale", "panel_horloge": "1"})
            self.assertEqual(status, 503)
        finally:
            self.app.v80_admin.cancel_maintenance(
                self.empereur, window["id"])
        status, _h, _b = self.get("/dashboard", user="agent1")
        self.assertEqual(status, 200)

    # ------------------------------------------------- version / santé
    def test_version_et_schema(self):
        status, _h, body = self.req("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["version"], "10.0.0")
        self.assertEqual(self.app.db.schema_version(), 14)


class MigrationV12Test(unittest.TestCase):
    def test_migration_v11_vers_v12_sans_perte(self):
        with tempfile.TemporaryDirectory(
                prefix="imperium-migration-v12-",
                ignore_cleanup_errors=True) as tmp:
            path = os.path.join(tmp, "v75.db")
            db = Database(path)
            db.execute(
                "INSERT INTO decisions(title, decision_date, body,"
                " status, created_at, updated_at) VALUES"
                " ('Décision V7.5', '2026-12-13', 'Corps.', 'VALIDÉ',"
                " '2026-12-13T00:00:00+00:00',"
                " '2026-12-13T00:00:00+00:00')")
            # Revenir à l'état V7.5 : schéma v11, tables v80 absentes.
            conn = sqlite3.connect(path)
            for table in ("v80_search_terms", "v80_search_docs",
                          "v80_change_log", "v80_delegations",
                          "v80_wall_configs", "v80_retention_policies",
                          "v80_retention_runs",
                          "v80_maintenance_windows", "v80_health_samples",
                          "v80_onboarding", "v80_privacy_requests"):
                conn.execute(f"DROP TABLE IF EXISTS {table}")
            conn.execute("PRAGMA user_version = 11")
            conn.commit()
            conn.close()
            migrated = Database(path)
            self.assertEqual(migrated.schema_version(), 14)
            rows = migrated.query(
                "SELECT title FROM decisions WHERE title = ?",
                ("Décision V7.5",))
            self.assertEqual(len(rows), 1)
            tables = {r[0] for r in migrated.query(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
                " AND name LIKE 'v80%'")}
            self.assertIn("v80_delegations", tables)
            self.assertIn("v80_maintenance_windows", tables)
            # Idempotent : rouvrir ne casse rien.
            again = Database(path)
            self.assertEqual(again.schema_version(), 14)


if __name__ == "__main__":
    unittest.main()
