"""Tests v2.5 : salle de contrôle, chronologie, nomination, documents
officiels, vote mondial, coffre-fort, notifications, API, thèmes, migration."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.control import ControlError, ControlService
from imperium_os.db import SCHEMA_V1, SCHEMA_V2, SCHEMA_V3, Database
from imperium_os.identity import IdentityError, IdentityService
from imperium_os.modules import EmpireService

PASSWORD = "mot-de-passe-empereur-150"
VAULT_PASSWORD = "mot-de-passe-coffre-tres-long"


class TestV25(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.identity = IdentityService(self.db)
        self.empire = EmpireService(self.db)
        self.control = ControlService(self.db, self.empire)
        self.emperor = self.identity.create_emperor(
            "empereur", "Sa Majesté Impériale", PASSWORD)
        self.agent = self.identity.create_account(
            self.emperor, "agent1", "Agent Un", "mot-de-passe-agent-123",
            "AGENT")
        self.admin = self.identity.create_account(
            self.emperor, "admin1", "Admin Un", "mot-de-passe-admin-123",
            "ADMINISTRATEUR")

    # -- salle de contrôle / briefing / palette --------------------------------
    def test_control_state_and_briefing(self):
        state = self.control.control_state(self.emperor)
        self.assertIn("compteurs", state)
        self.assertTrue(any("vacant" in a["texte"] for a in state["alertes"]))
        self.assertEqual(state["compteurs"]["utilisateurs"], 3)
        briefing = self.control.briefing(self.emperor)
        self.assertIn("evenements", briefing)
        self.assertIn("decisions_en_attente", briefing)
        results = self.control.palette_search(self.agent, "chronologie")
        self.assertTrue(any(r["lien"] == "/chronology" for r in results))
        # L'agent ne voit pas les pages réservées dans la palette.
        results = self.control.palette_search(self.agent, "coffre")
        self.assertFalse(any(r["lien"] == "/vault" for r in results))

    # -- chronologie -------------------------------------------------------------
    def test_chronology_seed_and_edit(self):
        reigns = self.control.list_reigns(self.agent)
        self.assertEqual(len(reigns), 150)
        by_number = {r["number"]: r for r in reigns}
        self.assertEqual(by_number[17]["name"], "Hugo Vargas")
        self.assertEqual(by_number[17]["status"], "VALIDÉ")
        self.assertEqual(by_number[18]["status"], "À VÉRIFIER")
        self.assertIn("à valider", by_number[18]["name"])
        self.assertIn("150e Empereur", by_number[150]["name"])
        self.assertEqual(by_number[99]["status"], "À VÉRIFIER")
        with self.assertRaises(ControlError):
            self.control.update_reign(self.agent, 99, "Inventé", "", "VALIDÉ")
        updated = self.control.update_reign(
            self.emperor, 99, "Nom retrouvé", "Faits établis.", "VALIDÉ")
        self.assertEqual(updated["name"], "Nom retrouvé")

    # -- nomination + documents officiels ------------------------------------------
    def test_nomination_chancellor_complete(self):
        result = self.control.nominate(
            self.emperor, "Claire Exemple", "Grand Chancelier", "", "",
            remuneration="À fixer par Sa Majesté")
        official = result["official"]
        self.assertTrue(official["number"].startswith("NOM-"))
        self.assertIn("CONTRAT DE FONCTION DU GRAND CHANCELIER",
                      official["body"])
        self.assertIn("Claire Exemple", official["body"])
        self.assertIn("OVERDRIVE", official["body"])
        chancellor = self.empire.grand_chancellor(self.emperor)
        self.assertEqual(chancellor["name"], "Claire Exemple")
        decisions = self.empire.list_decisions(self.emperor)
        self.assertTrue(any("Grand Chancelier" in d["title"]
                            for d in decisions))
        documents = self.empire.list_documents(self.emperor)
        self.assertTrue(any(official["number"] in d["title"]
                            for d in documents))
        # Un second Grand Chancelier est refusé.
        with self.assertRaises(IdentityError):
            self.control.nominate(self.emperor, "Autre Personne",
                                  "Grand Chancelier", "", "")
        # L'agent ne peut pas nommer.
        with self.assertRaises(ControlError):
            self.control.nominate(self.agent, "X", "Agent impérial", "", "")

    def test_official_numbering(self):
        first = self.control.create_official(
            self.emperor, "decret", "Premier décret", "Empire", "Texte.")
        second = self.control.create_official(
            self.emperor, "decret", "Second décret", "Empire", "Texte.")
        order = self.control.create_official(
            self.emperor, "ordre", "Premier ordre", "Départements", "Texte.")
        self.assertTrue(first["number"].endswith("-001"))
        self.assertTrue(second["number"].endswith("-002"))
        self.assertTrue(order["number"].startswith("ORD-"))
        self.assertTrue(order["number"].endswith("-001"))
        with self.assertRaises(ControlError):
            self.control.create_official(
                self.admin, "decret", "Interdit", "", "Texte.")

    # -- vote mondial ----------------------------------------------------------------
    def test_poll_cycle_and_uniqueness(self):
        with self.assertRaises(ControlError):
            self.control.create_poll(self.agent, "Question ?", "", ["Oui", "Non"])
        data = self.control.create_poll(
            self.emperor, "Centralisation maintenue ?", "", ["Oui", "Non"])
        poll_id = data["poll"]["id"]
        yes, no = data["options"][0]["id"], data["options"][1]["id"]
        self.control.vote(self.agent, poll_id, yes)
        # Second vote refusé (changement non autorisé).
        with self.assertRaises(ControlError):
            self.control.vote(self.agent, poll_id, no)
        self.control.vote(self.admin, poll_id, no)
        self.control.vote(self.emperor, poll_id, yes)
        data = self.control.get_poll(self.emperor, poll_id)
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["options"][0]["votes"], 2)
        # L'audit ne révèle pas le choix.
        events = self.identity.audit_events(50)
        vote_events = [e for e in events if e["event"].startswith("vote.")]
        self.assertTrue(vote_events)
        for event in vote_events:
            self.assertNotIn("Oui", event["details"])
        closed = self.control.close_poll(self.emperor, poll_id)
        self.assertEqual(closed["poll"]["status"], "clos")
        self.assertIsNotNone(closed["poll"]["result_decision_id"])
        with self.assertRaises(ControlError):
            self.control.vote(self.agent, poll_id, yes)

    def test_poll_allow_change(self):
        data = self.control.create_poll(
            self.emperor, "Question modifiable ?", "", ["A", "B"],
            allow_change=True)
        poll_id = data["poll"]["id"]
        a, b = data["options"][0]["id"], data["options"][1]["id"]
        self.control.vote(self.agent, poll_id, a)
        data = self.control.vote(self.agent, poll_id, b)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["options"][1]["votes"], 1)

    # -- coffre-fort ---------------------------------------------------------------------
    def test_vault_cycle(self):
        self.assertFalse(self.control.vault_is_setup())
        with self.assertRaises(ControlError):
            self.control.vault_setup(self.agent, VAULT_PASSWORD)
        with self.assertRaises(ControlError):
            self.control.vault_setup(self.emperor, "trop-court")
        self.control.vault_setup(self.emperor, VAULT_PASSWORD)
        with self.assertRaises(ControlError):
            self.control.vault_unlock(self.emperor, "mauvais-mot-de-passe!!")
        token = self.control.vault_unlock(self.emperor, VAULT_PASSWORD)
        doc_id = self.control.vault_add(
            self.emperor, token, "Secret d'État", "Contenu très secret.")
        # Le chiffré en base ne contient pas le clair.
        row = self.db.query_one(
            "SELECT ciphertext FROM vault_documents WHERE id = ?", (doc_id,))
        self.assertNotIn("secret", row["ciphertext"].lower())
        read = self.control.vault_read(self.emperor, token, doc_id)
        self.assertEqual(read["content"], "Contenu très secret.")
        # Altération du chiffré : intégrité rompue, lecture refusée.
        self.db.execute(
            "UPDATE vault_documents SET mac = ? WHERE id = ?",
            ("0" * 64, doc_id))
        with self.assertRaises(ControlError):
            self.control.vault_read(self.emperor, token, doc_id)
        self.control.vault_lock(self.emperor, token)
        with self.assertRaises(ControlError):
            self.control.vault_list(self.emperor, token)

    # -- notifications ---------------------------------------------------------------------
    def test_notifications(self):
        self.control.notify("Alerte test", "Corps", kind="securite",
                            link="/dashboard")
        self.assertEqual(self.control.unread_count(self.emperor), 1)
        self.assertEqual(self.control.unread_count(self.agent), 1)
        items = self.control.notifications(self.agent)
        self.control.mark_notification_read(self.agent, items[0]["id"])
        self.assertEqual(self.control.unread_count(self.agent), 0)
        self.control.mark_all_notifications_read(self.emperor)
        self.assertEqual(self.control.unread_count(self.emperor), 0)

    # -- API ----------------------------------------------------------------------------------
    def test_api_keys_scopes_and_rate_limit(self):
        with self.assertRaises(ControlError):
            self.control.create_api_key(self.agent, "Interdite", ["read"])
        created = self.control.create_api_key(
            self.emperor, "NOVA OS", ["read"])
        raw = created["key"]
        self.assertTrue(raw.startswith("imp_"))
        key = self.control.authenticate_api_key(raw, "read")
        self.assertEqual(key["name"], "NOVA OS")
        with self.assertRaises(ControlError):
            self.control.authenticate_api_key(raw, "write:decisions")
        with self.assertRaises(ControlError):
            self.control.authenticate_api_key("imp_fausse", "read")
        # La clé en clair n'est pas en base.
        row = self.db.query_one("SELECT key_hash FROM api_keys")
        self.assertNotEqual(row["key_hash"], raw)
        self.control.revoke_api_key(self.emperor, created["id"])
        with self.assertRaises(ControlError):
            self.control.authenticate_api_key(raw, "read")

    def test_api_rate_limit(self):
        created = self.control.create_api_key(self.emperor, "Test", ["read"])
        for _ in range(60):
            self.control.authenticate_api_key(created["key"], "read")
        with self.assertRaises(ControlError):
            self.control.authenticate_api_key(created["key"], "read")

    # -- thèmes / préférences ---------------------------------------------------------------------
    def test_preferences(self):
        updated = self.identity.set_preferences(
            self.emperor, "pourpre", False, "lc", "aigle", "#C9A2FF")
        self.assertEqual(updated.theme, "pourpre")
        self.assertFalse(updated.briefing_enabled)
        self.assertEqual(updated.crest_initials, "LC")
        self.assertEqual(updated.crest_color, "#c9a2ff")
        with self.assertRaises(IdentityError):
            self.identity.set_preferences(
                self.emperor, "inconnu", True, "", "couronne", "#d4af37")
        with self.assertRaises(IdentityError):
            self.identity.set_preferences(
                self.emperor, "clair", True, "", "couronne", "rouge")

    # -- migration v2.0 (schéma v3) → v2.5 (schéma v4) ------------------------------------------------
    def test_migration_v20_to_v25(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "v20.db")
            conn = sqlite3.connect(path)
            conn.executescript(SCHEMA_V1)
            conn.executescript(SCHEMA_V2)
            # colonnes v2/v3 comme une vraie base v2.0
            for column, definition in (
                    ("must_change_password", "INTEGER NOT NULL DEFAULT 0"),
                    ("totp_secret", "TEXT NOT NULL DEFAULT ''"),
                    ("totp_enabled", "INTEGER NOT NULL DEFAULT 0"),
                    ("intro_enabled", "INTEGER NOT NULL DEFAULT 1")):
                conn.execute(
                    f"ALTER TABLE users ADD COLUMN {column} {definition}")
            conn.executescript(SCHEMA_V3)
            conn.execute("PRAGMA user_version = 3")
            conn.commit()
            conn.close()
            db = Database(path)
            self.assertEqual(db.schema_version(), 14)
            identity = IdentityService(db)
            emperor = identity.create_emperor(
                "empereur", "Sa Majesté", PASSWORD)
            control = ControlService(db, EmpireService(db))
            self.assertEqual(len(control.list_reigns(emperor)), 150)
            # Réouverture : idempotent, pas de doublon de règnes.
            db2 = Database(path)
            self.assertEqual(db2.schema_version(), 14)
            row = db2.query_one("SELECT COUNT(*) AS n FROM reigns")
            self.assertEqual(row["n"], 150)


if __name__ == "__main__":
    unittest.main()
