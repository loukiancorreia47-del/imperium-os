"""Tests d'intégration V7 : dispatch web70, permissions serveur,
Post/Redirect/Get, téléchargements, restauration froide multipart.
Harnais factice identique à test_web_v65 (aucune modification de
l'existant requise).
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import empire55, empire65, web70  # noqa: E402
from imperium_os.db import Database  # noqa: E402
from imperium_os.identity import IdentityService  # noqa: E402


class FakeApp:
    def __init__(self, db, restore_dir):
        self.db = db
        self.v70_restore_dir = restore_dir


class FakeHandler:
    def __init__(self):
        self.ip = "127.0.0.1"
        self.pages = []
        self.redirects = []
        self.downloads = []
        self.forbidden_calls = 0

    def page(self, user, csrf, title, body, status=None, cookies=()):
        self.pages.append((title, body))
        return True

    def forbidden(self, user=None):
        self.forbidden_calls += 1
        return True

    def not_found(self, user, csrf, cookies=()):
        return True

    def redirect(self, location, extra_cookies=()):
        self.redirects.append(location)
        return True

    def send_bytes(self, data, content_type, status=None, disposition=""):
        self.downloads.append((data, content_type, disposition))
        return True


class WebV7Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="imperium-web-v7-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(os.path.join(self.tmp.name, "test.db"))
        empire55.ensure_schema(self.db)
        empire65.ensure_schema(self.db)
        self.identity = IdentityService(self.db)
        self.emperor = self.identity.create_emperor(
            "empereur", "Empereur", "Phrase-de-passe-imperiale-7874!")
        self.agent = self.identity.create_account(
            self.emperor, "agent1", "Agent Un",
            "Phrase-de-passe-agent-1234!", "AGENT")
        self.app = FakeApp(
            self.db, os.path.join(self.tmp.name, "restaurations"))
        self.handler = FakeHandler()
        web70.register(self.app)

    def get(self, user, path, query=None):
        return web70.handle_get(self.app, self.handler, user, "csrf",
                                path, query or {}, {})

    def post(self, user, path, form=None, files=None):
        return web70.handle_post(self.app, self.handler, user, "csrf",
                                 path, form or {}, files)

    def test_pages_v7_empereur_et_agent(self):
        for path in ("/v70", "/v70/ordonnanceur", "/v70/regles",
                     "/v70/rapports", "/v70/automatisations",
                     "/v70/historique", "/v70/quotas", "/v70/recherche"):
            self.assertTrue(self.get(self.emperor, path), path)
            self.assertTrue(self.get(self.agent, path), path)
        self.assertEqual(self.handler.forbidden_calls, 0)
        bodies = " ".join(body for _t, body in self.handler.pages)
        self.assertIn('name="csrf"', bodies)

    def test_route_inconnue_non_traitee(self):
        self.assertFalse(self.get(self.emperor, "/v70/zzz"))
        self.assertFalse(self.post(self.emperor, "/v70/zzz"))
        self.assertFalse(web70.handle(
            self.app, self.handler, self.emperor, "csrf", "DELETE",
            "/v70"))

    def test_permissions_serveur_agent(self):
        # Gestion ordonnanceur/quotas/archives froides : refusées.
        for path in ("/v70/ordonnanceur/executer", "/v70/quotas",
                     "/v70/archives-froides"):
            self.assertTrue(self.post(self.agent, path))
        self.assertEqual(self.handler.forbidden_calls, 3)
        self.assertEqual(self.handler.redirects, [])
        self.assertEqual(self.handler.downloads, [])

    def test_regle_post_prg_puis_execution(self):
        self.post(self.agent, "/v70/regles", {
            "name": "Toujours vraie", "field1": "heure", "op1": ">=",
            "value1": "0", "logic": "all",
            "action_kind": "notification", "action_text": "Bonjour",
            "cooldown_minutes": "0", "max_runs_per_day": "4"})
        self.assertTrue(self.handler.redirects[-1].startswith(
            "/v70/regles?notice="))
        self.post(self.agent, "/v70/regles/executer")
        self.assertIn("1", self.handler.redirects[-1])
        notifs = self.db.query(
            "SELECT id FROM notifications WHERE kind = 'regle-v70'")
        self.assertEqual(len(notifs), 1)

    def test_rapport_programme_prg_archive_telechargeable(self):
        self.post(self.agent, "/v70/rapports", {
            "name": "Synthèse", "kind": "synthese",
            "frequency": "quotidienne", "format": "texte",
            "next_run_on": "", "retention": "30"})
        self.assertTrue(self.handler.redirects[-1].startswith(
            "/v70/rapports?notice="))
        self.post(self.agent, "/v70/rapports/generer",
                  {"kind": "synthese", "format": "pdf"})
        archive_id = self.db.query_one(
            "SELECT id FROM v70_report_archives ORDER BY id DESC")[0]
        self.assertTrue(self.get(
            self.agent, f"/v70/rapports/archive/{archive_id}"))
        data, content_type, disposition = self.handler.downloads[-1]
        self.assertTrue(data.startswith(b"%PDF-"))
        self.assertEqual(content_type, "application/pdf")
        self.assertIn("attachment", disposition)

    def test_historique_export_csv_et_filtre(self):
        # Export en POST uniquement (V7.5) : le GET ne sert plus rien.
        self.assertFalse(self.get(self.agent, "/v70/historique.csv"))
        self.assertTrue(self.post(
            self.agent, "/v70/historique/export", {"format": "csv"}))
        data, content_type, _disp = self.handler.downloads[-1]
        self.assertIn(b"event", data)
        self.assertIn("text/csv", content_type)
        self.assertTrue(self.get(
            self.agent, "/v70/historique", {"evenement": "compte"}))
        body = self.handler.pages[-1][1]
        self.assertIn("Historique complet", body)

    def test_recherche_facettes_page(self):
        self.db.execute(
            "INSERT INTO tasks(title, status, created_at, created_by,"
            " updated_at) VALUES ('Convoyeur web', 'À faire',"
            " '2026-12-13T08:00:00+00:00', 'test',"
            " '2026-12-13T08:00:00+00:00')")
        self.assertTrue(self.get(self.agent, "/v70/recherche",
                                 {"q": "convoyeur"}))
        self.assertIn("Convoyeur web", self.handler.pages[-1][1])

    def test_archive_froide_telechargement_et_restauration(self):
        self.assertTrue(self.post(self.emperor, "/v70/archives-froides"))
        data, content_type, _disp = self.handler.downloads[-1]
        self.assertEqual(content_type, "application/zip")
        self.assertTrue(data.startswith(b"PK"))
        files = {"archive": {"filename": "archive.zip",
                             "content_type": "application/zip",
                             "data": data}}
        self.assertTrue(self.post(
            self.emperor, "/v70/archives-froides/restaurer", {}, files))
        self.assertTrue(self.handler.redirects[-1].startswith(
            "/v70/quotas?notice="))
        restored = os.listdir(self.app.v70_restore_dir)
        self.assertEqual(len(restored), 1)
        self.assertTrue(restored[0].endswith(".db"))

    def test_ordonnanceur_execution_manuelle_empereur(self):
        self.assertTrue(self.post(self.emperor,
                                  "/v70/ordonnanceur/executer"))
        self.assertTrue(self.handler.redirects[-1].startswith(
            "/v70/ordonnanceur?notice="))
        runs = self.db.query("SELECT job_key, status FROM v70_job_runs")
        self.assertGreaterEqual(len(runs), 5)


if __name__ == "__main__":
    unittest.main()
