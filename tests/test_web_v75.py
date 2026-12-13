"""Tests d'intégration V7.5 : dispatch web75, permissions serveur
(y compris délégation effective), Post/Redirect/Get, diff échappé,
aperçu de modèle sans écriture. Harnais factice identique à
test_web_v7 (aucune modification de l'existant requise ; le CSRF
reste vérifié par web.py avant dispatch, ici les formulaires le
portent).
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import empire55, web75  # noqa: E402
from imperium_os.db import Database  # noqa: E402
from imperium_os.empire55 import V55Service  # noqa: E402
from imperium_os.identity import IdentityService  # noqa: E402


class FakeApp:
    def __init__(self, db):
        self.db = db


class FakeHandler:
    def __init__(self):
        self.ip = "127.0.0.1"
        self.pages = []
        self.redirects = []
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


class WebV75Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="imperium-web-v75-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(os.path.join(self.tmp.name, "test.db"))
        empire55.ensure_schema(self.db)
        self.identity = IdentityService(self.db)
        self.empereur = self.identity.create_emperor(
            "empereur", "Empereur", "Phrase-de-passe-imperiale-7874!")
        self.admin = self.identity.create_account(
            self.empereur, "admin1", "Admin Un",
            "Phrase-de-passe-admin-1234!", "ADMINISTRATEUR")
        self.agent = self.identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "Phrase-de-passe-agent-1234!", "AGENT")
        self.agent2 = self.identity.create_account(
            self.empereur, "agent2", "Agent Deux",
            "Phrase-de-passe-agent-5678!", "AGENT")
        self.app = FakeApp(self.db)
        self.handler = FakeHandler()
        web75.register(self.app)
        self.v75 = self.app.v75

    def get(self, user, path, query=None):
        return web75.handle_get(self.app, self.handler, user, "csrf",
                                path, query or {}, {})

    def post(self, user, path, form=None):
        form = {"csrf": "csrf", **(form or {})}
        return web75.handle_post(self.app, self.handler, user,
                                 "csrf", path, form)

    def official(self):
        return self.db.execute(
            "INSERT INTO official_documents(kind, number, year, seq,"
            " title, recipient, body, created_at, created_by)"
            " VALUES ('decret', 'DEC-2026-001', 2026, 1, 'Acte', '',"
            " 'Corps.', '2026-12-13T08:00:00+00:00', 'empereur')")

    def test_pages_v75_empereur_et_agent(self):
        for path in ("/v75", "/v75/notifications", "/v75/versions",
                     "/v75/modeles", "/v75/signatures",
                     "/v75/delegations", "/v75/journal",
                     "/v75/statistiques"):
            self.assertTrue(self.get(self.empereur, path), path)
            self.assertTrue(self.get(self.agent, path), path)
        self.assertEqual(self.handler.forbidden_calls, 0)
        bodies = " ".join(body for _t, body in self.handler.pages)
        self.assertIn('name="csrf"', bodies)

    def test_route_inconnue_non_traitee(self):
        self.assertFalse(self.get(self.empereur, "/v75/zzz"))
        self.assertFalse(self.post(self.empereur, "/v75/zzz"))
        self.assertFalse(web75.handle(
            self.app, self.handler, self.empereur, "csrf", "DELETE",
            "/v75"))

    def test_permissions_serveur_agent(self):
        # Création de circuit et de délégation : refusées à l'AGENT.
        self.assertTrue(self.post(self.agent, "/v75/signatures"))
        self.assertTrue(self.post(self.agent, "/v75/delegations"))
        self.assertEqual(self.handler.forbidden_calls, 2)
        self.assertEqual(self.handler.redirects, [])

    def test_notifications_preferences_prg(self):
        form = {}
        from imperium_os.empire75 import (NOTIF_CATEGORIES,
                                          NOTIF_CHANNELS)
        for category in NOTIF_CATEGORIES:
            for channel in NOTIF_CHANNELS:
                if category != "taches":
                    form[f"pref_{category}_{channel}"] = "1"
        self.post(self.agent, "/v75/notifications/preferences", form)
        self.assertTrue(self.handler.redirects[-1].startswith(
            "/v75/notifications?notice="))
        prefs = self.v75.preferences(self.agent)
        self.assertFalse(prefs["matrix"]["taches"]["interne"])
        self.post(self.agent, "/v75/notifications/heures-calmes",
                  {"quiet_start": "22:00", "quiet_end": "07:00",
                   "utc_offset_minutes": "60", "digest_hour": "8"})
        self.assertTrue(self.handler.redirects[-1].startswith(
            "/v75/notifications?notice="))
        settings = self.v75.preferences(self.agent)["settings"]
        self.assertEqual(settings["quiet_start"], "22:00")

    def test_modele_apercu_sans_ecriture_puis_generation(self):
        self.post(self.agent, "/v75/modeles",
                  {"kind": "document", "name": "Note",
                   "body": "Bonjour {{nom}} <script>alert(1)</script>",
                   "visibility": "privé"})
        self.assertTrue(self.handler.redirects[-1].startswith(
            "/v75/modeles/"))
        template_id = int(
            self.handler.redirects[-1].split("?")[0].rsplit("/", 1)[1])
        before = self.db.query_one(
            "SELECT COUNT(*) FROM v55_rich_documents")[0]
        self.post(self.agent, f"/v75/modeles/{template_id}/apercu",
                  {"var_nom": "Ada"})
        body = self.handler.pages[-1][1]
        self.assertIn("Bonjour Ada", body)
        self.assertNotIn("<script>alert(1)</script>", body)
        self.assertIn("&lt;script&gt;", body)
        after = self.db.query_one(
            "SELECT COUNT(*) FROM v55_rich_documents")[0]
        self.assertEqual(before, after)  # aperçu : aucune écriture
        self.post(self.agent, f"/v75/modeles/{template_id}/generer",
                  {"var_nom": "Ada", "title": "Note Ada"})
        self.assertTrue(self.handler.redirects[-1].startswith(
            "/v75/modeles?notice="))
        count = self.db.query_one(
            "SELECT COUNT(*) FROM v55_rich_documents")[0]
        self.assertEqual(count, before + 1)

    def test_versions_diff_echappe_et_restauration_prg(self):
        v55 = V55Service(self.db)
        doc_id = v55.create_rich_document(
            self.empereur, "Doc", "avant <b>gras</b>\ncommun")
        v55.update_rich_document(self.empereur, doc_id, "Doc",
                                 "après\ncommun")
        self.get(self.empereur, "/v75/versions",
                 {"document": str(doc_id), "de": "1", "vers": "2"})
        body = self.handler.pages[-1][1]
        self.assertIn("diff-del", body)
        self.assertIn("diff-add", body)
        self.assertNotIn("avant <b>gras</b>", body)
        self.assertIn("&lt;b&gt;", body)
        self.post(self.empereur, "/v75/versions/restaurer",
                  {"document_id": str(doc_id), "version": "1"})
        self.assertIn("notice=", self.handler.redirects[-1])
        detail = self.v75.versions(self.empereur, doc_id)
        self.assertEqual(detail["document"]["version"], 3)

    def test_signature_flux_complet_prg(self):
        doc_id = self.official()
        self.post(self.admin, "/v75/signatures",
                  {"document_id": str(doc_id),
                   "signer_1": str(self.agent.id),
                   "signer_2": str(self.agent2.id)})
        self.assertTrue(self.handler.redirects[-1].startswith(
            "/v75/signatures/"))
        circuit_id = int(
            self.handler.redirects[-1].split("?")[0].rsplit("/", 1)[1])
        # Hors tour : erreur PRG, pas de signature.
        self.post(self.agent2, f"/v75/signatures/{circuit_id}/signer")
        self.assertIn("erreur=", self.handler.redirects[-1])
        self.post(self.agent, f"/v75/signatures/{circuit_id}/signer")
        self.assertIn("notice=", self.handler.redirects[-1])
        self.post(self.agent2,
                  f"/v75/signatures/{circuit_id}/refuser",
                  {"reason": "Désaccord motivé."})
        circuit = self.v75.circuit(self.admin, circuit_id)
        self.assertEqual(circuit["status"], "refuse")
        self.get(self.admin, f"/v75/signatures/{circuit_id}")
        self.assertIn("Désaccord motivé", self.handler.pages[-1][1])

    def test_delegation_effective_dans_le_dispatch(self):
        self.post(self.admin, "/v75/delegations",
                  {"grantee_id": str(self.agent.id),
                   "permission": "signatures.create", "hours": "24",
                   "reason": "absence"})
        self.assertIn("notice=", self.handler.redirects[-1])
        # L'AGENT peut maintenant ouvrir un circuit via le web.
        doc_id = self.official()
        self.post(self.agent, "/v75/signatures",
                  {"document_id": str(doc_id),
                   "signer_order": str(self.agent2.id)})
        self.assertIn("notice=", self.handler.redirects[-1])
        self.assertEqual(self.handler.forbidden_calls, 0)
        # Révocation : le dispatch refuse de nouveau.
        delegation_id = self.db.query_one(
            "SELECT id FROM v75_delegations")[0]
        self.post(self.admin, "/v75/delegations/revoquer",
                  {"delegation_id": str(delegation_id)})
        self.post(self.agent, "/v75/signatures",
                  {"document_id": str(doc_id),
                   "signer_order": str(self.agent2.id)})
        self.assertEqual(self.handler.forbidden_calls, 1)

    def test_statistiques_globales_refusees_agent(self):
        self.get(self.agent, "/v75/statistiques",
                 {"portee": "global"})
        body = self.handler.pages[-1][1]
        self.assertIn("réservées", body)
        self.get(self.empereur, "/v75/statistiques",
                 {"portee": "global", "jours": "7"})
        self.assertIn("Par événement", self.handler.pages[-1][1])


if __name__ == "__main__":
    unittest.main()
