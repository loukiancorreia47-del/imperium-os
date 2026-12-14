"""Tests v1.0 : TOTP, comptes renforcés, modules, migration, sauvegarde."""
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.db import SCHEMA_V1, Database
from imperium_os.identity import IdentityError, IdentityService
from imperium_os.modules import EmpireService, ModuleError
from imperium_os.security import hash_password, totp_code, verify_totp

PASSWORD = "mot-de-passe-tres-secret"
TEMP = "temporaire-12345"


class V1TestCase(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.identity = IdentityService(self.db)
        self.empire = EmpireService(self.db)
        self.emperor = self.identity.create_emperor(
            "empereur", "Sa Majesté Impériale", PASSWORD)
        self.admin = self.identity.create_account(
            self.emperor, "admin1", "Admin", PASSWORD, "ADMINISTRATEUR")
        self.agent = self.identity.create_account(
            self.emperor, "agent1", "Agent", PASSWORD, "AGENT")


class TestTotpPrimitives(unittest.TestCase):
    def test_rfc6238_vector(self):
        # Vecteur RFC 6238 : secret ASCII "12345678901234567890", T=59 -> 94287082
        import base64
        secret = base64.b32encode(b"12345678901234567890").decode().rstrip("=")
        self.assertEqual(totp_code(secret, 59), "287082")
        self.assertTrue(verify_totp(secret, "287082", 59))
        self.assertFalse(verify_totp(secret, "000000", 59))


class TestAccountsV1(V1TestCase):
    def test_change_password(self):
        _u, token = self.identity.authenticate("agent1", PASSWORD)
        with self.assertRaises(IdentityError):
            self.identity.change_password(self.agent, "mauvais", "nouveau-mot-de-passe")
        updated = self.identity.change_password(
            self.agent, PASSWORD, "nouveau-mot-de-passe", keep_token=token)
        self.assertFalse(updated.must_change_password)
        self.assertIsNotNone(self.identity.user_for_token(token))
        with self.assertRaises(IdentityError):
            self.identity.authenticate("agent1", PASSWORD)
        self.identity.authenticate("agent1", "nouveau-mot-de-passe")

    def test_reset_password_forces_change(self):
        _u, token = self.identity.authenticate("agent1", PASSWORD)
        reset = self.identity.reset_password(self.emperor, self.agent.id, TEMP)
        self.assertTrue(reset.must_change_password)
        self.assertIsNone(self.identity.user_for_token(token))  # sessions tuées
        user, _t = self.identity.authenticate("agent1", TEMP)
        self.assertTrue(user.must_change_password)
        updated = self.identity.change_password(user, TEMP, "definitif-12345")
        self.assertFalse(updated.must_change_password)

    def test_reset_password_permissions(self):
        with self.assertRaises(IdentityError):
            self.identity.reset_password(self.admin, self.agent.id, TEMP)
        with self.assertRaises(IdentityError):
            self.identity.reset_password(self.emperor, self.emperor.id, TEMP)

    def test_totp_full_cycle_and_recovery_code(self):
        setup = self.identity.begin_totp_enrollment(self.agent, PASSWORD)
        with self.assertRaises(IdentityError):
            self.identity.confirm_totp_enrollment(
                self.agent, "000000"
                if totp_code(setup["secret"]) != "000000" else "111111",
                PASSWORD)
        codes = self.identity.confirm_totp_enrollment(
            self.agent, totp_code(setup["secret"]), PASSWORD)
        self.assertEqual(len(codes), 8)
        self.assertTrue(self.identity.get_user(self.agent.id).totp_enabled)
        # Connexion directe refusée, flux en deux étapes requis
        with self.assertRaises(IdentityError):
            self.identity.authenticate("agent1", PASSWORD)
        result = self.identity.begin_login("agent1", PASSWORD)
        self.assertEqual(result["status"], "totp")
        with self.assertRaises(IdentityError):
            self.identity.complete_totp_login(result["challenge"], "000000"
                                              if totp_code(setup["secret"]) != "000000"
                                              else "111111")
        # Le code d'activation est consommé (non rejouable) : connexion
        # avec le code de la période suivante.
        user, token = self.identity.complete_totp_login(
            result["challenge"],
            totp_code(setup["secret"], time.time() + 30))
        self.assertEqual(user.username, "agent1")
        self.assertIsNotNone(self.identity.user_for_token(token))
        # Code de secours : usage unique
        result = self.identity.begin_login("agent1", PASSWORD)
        self.identity.complete_totp_login(result["challenge"], codes[0])
        self.assertEqual(self.identity.recovery_codes_remaining(self.agent.id), 7)
        result = self.identity.begin_login("agent1", PASSWORD)
        with self.assertRaises(IdentityError):
            self.identity.complete_totp_login(result["challenge"], codes[0])

    def test_totp_disable_and_emperor_reset(self):
        setup = self.identity.begin_totp_enrollment(self.agent, PASSWORD)
        self.identity.confirm_totp_enrollment(
            self.agent, totp_code(setup["secret"]), PASSWORD)
        with self.assertRaises(IdentityError):
            self.identity.disable_totp(self.agent, "mauvais-mot-de-passe")
        updated = self.identity.disable_totp(
            self.identity.get_user(self.agent.id), PASSWORD)
        self.assertFalse(updated.totp_enabled)
        self.identity.authenticate("agent1", PASSWORD)
        # Réinitialisation par l'EMPEREUR
        setup = self.identity.begin_totp_enrollment(self.agent, PASSWORD)
        self.identity.confirm_totp_enrollment(
            self.agent, totp_code(setup["secret"]), PASSWORD)
        with self.assertRaises(IdentityError):
            self.identity.reset_totp(self.admin, self.agent.id)
        reset = self.identity.reset_totp(self.emperor, self.agent.id)
        self.assertFalse(reset.totp_enabled)
        self.identity.authenticate("agent1", PASSWORD)


class TestDepartments(V1TestCase):
    def test_six_seeded_unknown_names(self):
        departments = self.empire.list_departments(self.agent)
        self.assertEqual(len(departments), 6)
        self.assertTrue(all(d["status"] == "À retrouver" for d in departments))
        self.assertTrue(all("nom à retrouver" in d["name"] for d in departments))

    def test_rename_emperor_only(self):
        dept = self.empire.list_departments(self.emperor)[0]
        with self.assertRaises(ModuleError):
            self.empire.update_department(self.admin, dept["id"], "X", "", "", "Actif")
        with self.assertRaises(ModuleError):
            self.empire.update_department(self.agent, dept["id"], "X", "", "", "Actif")
        updated = self.empire.update_department(
            self.emperor, dept["id"], "Département retrouvé", "Directeur Un",
            "Attributions retrouvées.", "Actif")
        self.assertEqual(updated["name"], "Département retrouvé")
        events = [e["event"] for e in self.identity.audit_events()]
        self.assertIn("departement.modifie", events)


class TestDecisions(V1TestCase):
    def test_crud_and_permissions(self):
        with self.assertRaises(ModuleError):
            self.empire.create_decision(self.agent, "T", "2026-12-12", "B",
                                        "VALIDÉ", "A")
        decision = self.empire.create_decision(
            self.admin, "Arbitrage constitutionnel", "2026-12-12",
            "L'Empereur est l'autorité suprême.", "VALIDÉ", "Sa Majesté")
        self.assertEqual(self.empire.get_decision(self.agent, decision["id"])["status"],
                         "VALIDÉ")
        updated = self.empire.update_decision(
            self.emperor, decision["id"], "Arbitrage constitutionnel",
            "2026-12-12", "Texte révisé.", "EN COURS", "Sa Majesté")
        self.assertEqual(updated["status"], "EN COURS")
        with self.assertRaises(ModuleError):
            self.empire.create_decision(self.admin, "T", "pas-une-date", "",
                                        "VALIDÉ", "")
        with self.assertRaises(ModuleError):
            self.empire.create_decision(self.admin, "T", "2026-12-12", "",
                                        "STATUT INVENTÉ", "")
        self.empire.delete_decision(self.admin, decision["id"])
        self.assertIsNone(self.empire.get_decision(self.emperor, decision["id"]))
        events = [e["event"] for e in self.identity.audit_events()]
        for expected in ("decision.creee", "decision.modifiee", "decision.supprimee"):
            self.assertIn(expected, events)


class TestArchives(V1TestCase):
    def test_crud_search_and_confidential(self):
        doc = self.empire.create_document(
            self.admin, "Constitution reconstituée", "02 — Constitution",
            "À VÉRIFIER", "Vie, peuple ensemble.")
        secret = self.empire.create_document(
            self.emperor, "Dossier personnel", "11 — Documents confidentiels",
            "VALIDÉ", "Contenu confidentiel unique-xyz.")
        # L'agent ne voit pas le confidentiel, ni en liste, ni en détail, ni en recherche
        titles = [d["title"] for d in self.empire.list_documents(self.agent)]
        self.assertIn("Constitution reconstituée", titles)
        self.assertNotIn("Dossier personnel", titles)
        self.assertIsNone(self.empire.get_document(self.agent, secret["id"]))
        self.assertEqual(self.empire.search(self.agent, "unique-xyz")["documents"], [])
        self.assertEqual(len(self.empire.search(self.admin, "unique-xyz")["documents"]), 1)
        # Recherche plein texte et catégorie
        self.assertEqual(len(self.empire.list_documents(self.agent, query="peuple")), 1)
        self.assertEqual(len(self.empire.list_documents(
            self.agent, category="02 — Constitution")), 1)
        with self.assertRaises(ModuleError):
            self.empire.create_document(self.agent, "T", "02 — Constitution",
                                        "PROPOSÉ", "")
        with self.assertRaises(ModuleError):
            self.empire.create_document(self.admin, "T", "99 — Inventée",
                                        "PROPOSÉ", "")
        self.empire.update_document(self.admin, doc["id"], "Constitution",
                                    "02 — Constitution", "VALIDÉ", "Texte.")
        self.empire.delete_document(self.admin, doc["id"])
        self.assertIsNone(self.empire.get_document(self.emperor, doc["id"]))


class TestPersonnel(V1TestCase):
    def test_chancellor_vacancy_and_uniqueness(self):
        self.assertIsNone(self.empire.grand_chancellor(self.agent))
        self.assertIsNone(self.empire.stats(self.agent)["grand_chancelier"])
        with self.assertRaises(ModuleError):
            self.empire.create_person(self.agent, "X", "", "", "Agent impérial",
                                      "Actif", "")
        chancellor = self.empire.create_person(
            self.admin, "Nom Exemple", "Coordination du gouvernement", "",
            "Grand Chancelier", "Actif", "")
        self.assertEqual(self.empire.grand_chancellor(self.agent)["name"],
                         "Nom Exemple")
        with self.assertRaises(ModuleError):
            self.empire.create_person(self.admin, "Autre", "", "",
                                      "Grand Chancelier", "Actif", "")
        # Après archivage, le poste redevient vacant
        self.empire.update_person(self.admin, chancellor["id"], "Nom Exemple",
                                  "", "", "Grand Chancelier", "Archivé", "")
        self.assertIsNone(self.empire.grand_chancellor(self.agent))

    def test_personnel_department_link_and_delete(self):
        dept = self.empire.list_departments(self.emperor)[0]
        person = self.empire.create_person(
            self.admin, "Agent Exemple", "Archives", dept["id"],
            "Agent impérial", "Actif", "")
        self.assertEqual(person["department_name"], dept["name"])
        with self.assertRaises(ModuleError):
            self.empire.create_person(self.admin, "X", "", 9999,
                                      "Agent impérial", "Actif", "")
        with self.assertRaises(ModuleError):
            self.empire.create_person(self.admin, "X", "", "", "Rang inventé",
                                      "Actif", "")
        self.empire.delete_person(self.admin, person["id"])
        self.assertIsNone(self.empire.get_person(self.emperor, person["id"]))


class TestSearchAndStats(V1TestCase):
    def test_global_search(self):
        self.empire.create_decision(self.admin, "Ordre manifestations",
                                    "2026-12-12", "Interdites dans la capitale.",
                                    "EN COURS", "Sa Majesté")
        self.empire.create_document(self.admin, "Rapport capitale",
                                    "10 — Rapports", "PROPOSÉ", "capitale")
        self.empire.create_person(self.admin, "Capitale Exemple", "", "",
                                  "Agent impérial", "Actif", "")
        results = self.empire.search(self.agent, "capitale")
        self.assertEqual(len(results["decisions"]), 1)
        self.assertEqual(len(results["documents"]), 1)
        self.assertEqual(len(results["personnel"]), 1)
        self.assertEqual(self.empire.search(self.agent, "x")["decisions"], [])
        stats = self.empire.stats(self.agent)
        self.assertEqual(stats["departements"], 6)
        self.assertEqual(stats["decisions"], 1)


class TestMigrationAndBackup(unittest.TestCase):
    def test_v01_database_migrates_without_loss(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "imperium.db")
            conn = sqlite3.connect(path)
            conn.executescript(SCHEMA_V1)  # base v0.1, user_version = 0
            conn.execute(
                "INSERT INTO users(username, display_name, password_hash, role,"
                " is_active, created_at) VALUES (?, ?, ?, 'EMPEREUR', 1, ?)",
                ("empereur", "Sa Majesté", hash_password(PASSWORD),
                 "2026-12-12T18:00:00+00:00"))
            conn.commit()
            conn.close()
            db = Database(path)  # migration v0.1 -> schéma courant
            self.assertEqual(db.schema_version(), 14)  # schéma V10.0
            identity = IdentityService(db)
            user, _token = identity.authenticate("empereur", PASSWORD)
            self.assertEqual(user.role, "EMPEREUR")
            self.assertFalse(user.totp_enabled)
            self.assertEqual(len(EmpireService(db).list_departments(user)), 6)
            # Réouverture : idempotent, pas de doublon de départements
            db2 = Database(path)
            self.assertEqual(
                db2.query_one("SELECT COUNT(*) AS n FROM departments")["n"], 6)

    def test_backup_export_is_valid_database(self):
        db = Database(":memory:")
        identity = IdentityService(db)
        identity.create_emperor("empereur", "Sa Majesté", PASSWORD)
        data = db.export_bytes()
        self.assertTrue(data.startswith(b"SQLite format 3"))
        with tempfile.TemporaryDirectory() as tmp:
            restored = Path(tmp) / "restauree.db"
            restored.write_bytes(data)
            user, _t = IdentityService(Database(str(restored))).authenticate(
                "empereur", PASSWORD)
            self.assertEqual(user.username, "empereur")


if __name__ == "__main__":
    unittest.main()
