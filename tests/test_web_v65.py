"""Tests d'intégration V6.5 : dispatch web65/web3d, permissions,
présentation autonome, migration schéma v9 sans perte."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import web3d, web65
from imperium_os.db import Database
from imperium_os.identity import IdentityService


class FakeApp:
    def __init__(self, db):
        self.db = db


class FakeHandler:
    def __init__(self):
        self.ip = "127.0.0.1"
        self.pages = []
        self.redirects = []
        self.html = []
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

    def send_html(self, body, status=None, extra_cookies=()):
        self.html.append(body)
        return True


class WebV65Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(os.path.join(self.tmp.name, "test.db"))
        self.identity = IdentityService(self.db)
        self.emperor = self.identity.create_emperor(
            "empereur", "Empereur", "Phrase-de-passe-imperiale-7874!")
        self.agent = self.identity.create_account(
            self.emperor, "agent1", "Agent Un",
            "Phrase-de-passe-agent-1234!", "AGENT")
        self.app = FakeApp(self.db)
        self.handler = FakeHandler()

    def test_schema_v9_et_migration_sans_perte(self):
        web65.register(self.app)
        self.assertEqual(self.db.schema_version(), 12)
        rows = self.db.query(
            "SELECT name FROM sqlite_master WHERE type='table'"
            " AND name LIKE 'v65_%'")
        self.assertEqual(len(rows), 4)
        self.assertIsNotNone(self.identity.get_user(self.emperor.id))

    def test_pages_v65_empereur(self):
        for path in ("/v65", "/v65/suggestions", "/v65/resume",
                     "/v65/recherche", "/v65/recurrences",
                     "/v65/rappels", "/v65/tableau", "/v65/bureau"):
            self.assertTrue(web65.handle_get(
                self.app, self.handler, self.emperor, "csrf", path,
                {}, {}), path)
        self.assertEqual(self.handler.forbidden_calls, 0)
        self.assertEqual(len(self.handler.pages), 8)

    def test_presentation_autonome(self):
        self.assertTrue(web65.handle_get(
            self.app, self.handler, self.emperor, "csrf",
            "/v65/presentation", {}, {}))
        self.assertIn("<!DOCTYPE html>", self.handler.html[-1])

    def test_bureau_refuse_agent(self):
        web65.handle_get(self.app, self.handler, self.agent, "csrf",
                         "/v65/bureau", {}, {})
        # Permission de lecture présente, mais le service exige
        # EMPEREUR : page d'erreur, jamais le bureau.
        bodies = " ".join(body for _t, body in self.handler.pages)
        self.assertNotIn("Bureau de l'Empereur — widgets", bodies)

    def test_recurrence_post_agent_refuse(self):
        web65.handle_post(
            self.app, self.handler, self.agent, "csrf",
            "/v65/recurrences",
            {"title": "X", "frequency": "quotidienne",
             "start_date": "2026-12-14"})
        self.assertEqual(self.handler.forbidden_calls, 1)
        self.assertEqual(self.handler.redirects, [])

    def test_recurrence_post_empereur_prg(self):
        web65.handle_post(
            self.app, self.handler, self.emperor, "csrf",
            "/v65/recurrences",
            {"title": "Rapport quotidien", "target_kind": "rapport",
             "frequency": "quotidienne", "interval_n": "1",
             "start_date": "2026-12-14", "priority": "Normale"})
        self.assertTrue(self.handler.redirects[-1].startswith(
            "/v65/recurrences?notice="))

    def test_pages_3d(self):
        for path in ("/3d", "/3d/globe", "/3d/hierarchie",
                     "/3d/regnes", "/3d/relief", "/3d/trone"):
            self.assertTrue(web3d.handle_get(
                self.app, self.handler, self.emperor, "csrf", path,
                {}, {}), path)
        self.assertEqual(self.handler.forbidden_calls, 0)

    def test_route_inconnue_non_traitee(self):
        self.assertFalse(web65.handle_get(
            self.app, self.handler, self.emperor, "csrf", "/v65/zzz",
            {}, {}))
        self.assertFalse(web3d.handle_get(
            self.app, self.handler, self.emperor, "csrf", "/3d/zzz",
            {}, {}))


if __name__ == "__main__":
    unittest.main()
