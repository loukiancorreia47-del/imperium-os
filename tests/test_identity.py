"""Tests IMPERIAL IDENTITY : hachage, comptes, auth, révocation, permissions."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.db import Database
from imperium_os.identity import IdentityError, IdentityService
from imperium_os.security import hash_password, verify_password

PASSWORD = "mot-de-passe-tres-solide"


class TestPasswordHashing(unittest.TestCase):
    def test_hash_and_verify(self):
        encoded = hash_password(PASSWORD)
        self.assertTrue(encoded.startswith("pbkdf2_sha256$"))
        self.assertNotIn(PASSWORD, encoded)
        self.assertTrue(verify_password(PASSWORD, encoded))
        self.assertFalse(verify_password("mauvais-mot-de-passe", encoded))

    def test_salts_differ(self):
        self.assertNotEqual(hash_password(PASSWORD), hash_password(PASSWORD))

    def test_short_password_rejected(self):
        with self.assertRaises(ValueError):
            hash_password("court")

    def test_invalid_hash_rejected(self):
        self.assertFalse(verify_password(PASSWORD, "pas-un-hash"))


class IdentityTestCase(unittest.TestCase):
    def setUp(self):
        self.service = IdentityService(Database(":memory:"))
        self.emperor = self.service.create_emperor(
            "empereur", "Sa Majesté Impériale", PASSWORD, ip="127.0.0.1")


class TestInitialization(IdentityTestCase):
    def test_emperor_created_with_role(self):
        self.assertEqual(self.emperor.role, "EMPEREUR")
        self.assertTrue(self.service.is_initialized())

    def test_second_emperor_refused(self):
        with self.assertRaises(IdentityError):
            self.service.create_emperor("autre", "Autre", PASSWORD)


class TestAccounts(IdentityTestCase):
    def test_create_agent_and_admin(self):
        agent = self.service.create_account(
            self.emperor, "agent1", "Agent Un", PASSWORD, "AGENT")
        admin = self.service.create_account(
            self.emperor, "admin1", "Admin Un", PASSWORD, "ADMINISTRATEUR")
        self.assertEqual(agent.role, "AGENT")
        self.assertEqual(admin.role, "ADMINISTRATEUR")
        self.assertEqual(len(self.service.list_users()), 3)

    def test_duplicate_username_refused(self):
        self.service.create_account(self.emperor, "agent1", "A", PASSWORD, "AGENT")
        with self.assertRaises(IdentityError):
            self.service.create_account(self.emperor, "AGENT1", "B", PASSWORD, "AGENT")

    def test_cannot_create_second_emperor_role(self):
        with self.assertRaises(IdentityError):
            self.service.create_account(
                self.emperor, "usurpateur", "U", PASSWORD, "EMPEREUR")

    def test_agent_cannot_create_accounts(self):
        agent = self.service.create_account(
            self.emperor, "agent1", "A", PASSWORD, "AGENT")
        with self.assertRaises(IdentityError):
            self.service.create_account(agent, "agent2", "B", PASSWORD, "AGENT")


class TestAuthentication(IdentityTestCase):
    def test_login_success_and_session(self):
        user, token = self.service.authenticate("empereur", PASSWORD, ip="127.0.0.1")
        self.assertEqual(user.username, "empereur")
        self.assertEqual(self.service.user_for_token(token).id, user.id)
        self.service.logout(token)
        self.assertIsNone(self.service.user_for_token(token))

    def test_login_wrong_password_generic_error(self):
        with self.assertRaises(IdentityError) as ctx:
            self.service.authenticate("empereur", "mauvais-mot-de-passe")
        self.assertIn("incorrect", str(ctx.exception))

    def test_login_unknown_user_same_error(self):
        with self.assertRaises(IdentityError) as ctx:
            self.service.authenticate("inconnu", PASSWORD)
        self.assertIn("incorrect", str(ctx.exception))

    def test_rate_limit_after_failures(self):
        for _ in range(5):
            with self.assertRaises(IdentityError):
                self.service.authenticate("empereur", "mauvais-mot-de-passe",
                                          ip="10.0.0.9")
        with self.assertRaises(IdentityError) as ctx:
            self.service.authenticate("empereur", PASSWORD, ip="10.0.0.9")
        self.assertIn("Trop de tentatives", str(ctx.exception))


class TestRevocationAndPermissions(IdentityTestCase):
    def setUp(self):
        super().setUp()
        self.agent = self.service.create_account(
            self.emperor, "agent1", "Agent", PASSWORD, "AGENT")
        self.admin = self.service.create_account(
            self.emperor, "admin1", "Admin", PASSWORD, "ADMINISTRATEUR")

    def test_permissions_by_role(self):
        self.assertTrue(self.emperor.can("users.create"))
        self.assertTrue(self.emperor.can("users.revoke"))
        self.assertTrue(self.admin.can("users.view"))
        self.assertTrue(self.admin.can("audit.view"))
        self.assertFalse(self.admin.can("users.create"))
        self.assertFalse(self.admin.can("users.revoke"))
        self.assertTrue(self.agent.can("dashboard.view"))
        self.assertFalse(self.agent.can("users.view"))
        self.assertFalse(self.agent.can("system.view"))

    def test_revocation_kills_sessions_and_login(self):
        _user, token = self.service.authenticate("agent1", PASSWORD)
        self.service.set_active(self.emperor, self.agent.id, active=False)
        self.assertIsNone(self.service.user_for_token(token))
        with self.assertRaises(IdentityError):
            self.service.authenticate("agent1", PASSWORD)
        self.service.set_active(self.emperor, self.agent.id, active=True)
        user, _token = self.service.authenticate("agent1", PASSWORD)
        self.assertTrue(user.is_active)

    def test_cannot_revoke_emperor_or_self(self):
        with self.assertRaises(IdentityError):
            self.service.set_active(self.emperor, self.emperor.id, active=False)

    def test_admin_cannot_revoke(self):
        with self.assertRaises(IdentityError):
            self.service.set_active(self.admin, self.agent.id, active=False)


class TestAudit(IdentityTestCase):
    def test_events_recorded(self):
        self.service.create_account(self.emperor, "agent1", "A", PASSWORD, "AGENT")
        with self.assertRaises(IdentityError):
            self.service.authenticate("agent1", "mauvais-mot-de-passe")
        self.service.authenticate("agent1", PASSWORD)
        events = [e["event"] for e in self.service.audit_events()]
        for expected in ("empereur.cree", "compte.cree",
                         "connexion.echec", "connexion.reussie"):
            self.assertIn(expected, events)


if __name__ == "__main__":
    unittest.main()
