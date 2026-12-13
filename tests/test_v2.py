"""Tests v2.0 : intro, chat 7874 (Ollama simulé + repli), paramètres, migration."""
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.assistant import (DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL,
                                   AssistantError, AssistantService,
                                   system_prompt)
from imperium_os.db import SCHEMA_V1, SCHEMA_V2, Database
from imperium_os.identity import IdentityService
from imperium_os.modules import EmpireService
from imperium_os.security import hash_password

PASSWORD = "mot-de-passe-impérial-7874"
STATS = {"departements": 6, "departements_a_retrouver": 6, "decisions": 2,
         "decisions_validees": 1, "decisions_a_verifier": 1, "documents": 3,
         "personnel_actif": 0, "grand_chancelier": None, "sessions_actives": 1}


def unreachable(*_args, **_kwargs):
    raise urllib.error.URLError("connexion refusée (simulée)")


class V2Base(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.identity = IdentityService(self.db)
        self.emperor = self.identity.create_emperor(
            "empereur", "Sa Majesté Impériale", PASSWORD)
        self.admin = self.identity.create_account(
            self.emperor, "admin", "Administrateur", PASSWORD, "ADMINISTRATEUR")
        self.agent = self.identity.create_account(
            self.emperor, "agent", "Agent", PASSWORD, "AGENT")
        self.assistant = AssistantService(
            self.db, transport=unreachable, probe_transport=unreachable)


class TestIntroPreference(V2Base):
    def test_default_enabled_and_toggle(self):
        self.assertTrue(self.emperor.intro_enabled)
        updated = self.identity.set_intro_preference(self.emperor, False)
        self.assertFalse(updated.intro_enabled)
        self.assertFalse(self.identity.get_user(self.emperor.id).intro_enabled)
        updated = self.identity.set_intro_preference(self.emperor, True)
        self.assertTrue(updated.intro_enabled)
        events = [e["event"] for e in self.identity.audit_events(10)]
        self.assertIn("compte.preference_intro", events)


class TestAssistantFallback(V2Base):
    def test_fallback_is_honest_and_stored(self):
        result = self.assistant.ask(
            self.emperor, "Quel est l'état du système ? secret-xyz", STATS)
        self.assertEqual(result["source"], "systeme")
        self.assertIn("sans IA", result["reply"])
        self.assertIn("6 départements", result["reply"])
        history = self.assistant.history(self.emperor)
        self.assertEqual([m["role"] for m in history], ["user", "assistant"])
        self.assertEqual(history[1]["source"], "systeme")
        # L'audit ne contient jamais le contenu des messages.
        details = " ".join(e["details"] for e in self.identity.audit_events(20))
        self.assertNotIn("secret-xyz", details)
        self.assertIn("chat.message",
                      [e["event"] for e in self.identity.audit_events(20)])

    def test_fallback_keywords(self):
        reply = self.assistant.fallback_reply(
            self.emperor, "Qui est le Grand Chancelier ?", STATS)
        self.assertIn("vacant", reply)
        reply = self.assistant.fallback_reply(self.agent, "Bonjour", STATS)
        self.assertIn("7874", reply)
        reply = self.assistant.fallback_reply(
            self.emperor, "Raconte-moi une histoire", STATS)
        self.assertIn("réponse système", reply)

    def test_message_validation_and_permissions(self):
        with self.assertRaises(AssistantError):
            self.assistant.ask(self.emperor, "   ", STATS)
        with self.assertRaises(AssistantError):
            self.assistant.ask(self.emperor, "x" * 2001, STATS)
        revoked = self.identity.set_active(self.emperor, self.agent.id, False)
        with self.assertRaises(AssistantError):
            self.assistant.ask(revoked, "Bonjour", STATS)
        # Historique propre à chaque compte.
        self.assistant.ask(self.emperor, "État ?", STATS)
        self.assertEqual(self.assistant.history(self.admin), [])

    def test_clear_history(self):
        self.assistant.ask(self.emperor, "État ?", STATS)
        self.assertEqual(self.assistant.clear_history(self.emperor), 2)
        self.assertEqual(self.assistant.history(self.emperor), [])


class TestAssistantOllama(V2Base):
    def test_ollama_reply_and_prompt(self):
        captured = {}

        def fake_transport(url, payload, timeout):
            captured.update(url=url, payload=payload, timeout=timeout)
            return {"message": {"role": "assistant",
                                "content": "Tout est en ordre, Votre Majesté."}}

        assistant = AssistantService(self.db, transport=fake_transport,
                                     probe_transport=unreachable)
        result = assistant.ask(self.emperor, "Rapport, 7874.", STATS)
        self.assertEqual(result["source"], "ollama")
        self.assertIn("Votre Majesté", result["reply"])
        self.assertTrue(captured["url"].endswith("/api/chat"))
        self.assertEqual(captured["payload"]["model"], DEFAULT_OLLAMA_MODEL)
        self.assertFalse(captured["payload"]["stream"])
        system = captured["payload"]["messages"][0]
        self.assertEqual(system["role"], "system")
        self.assertIn("7874", system["content"])
        self.assertIn("Votre Majesté", system["content"])
        self.assertIn("6 départements", system["content"])
        self.assertEqual(assistant.history(self.emperor)[1]["source"], "ollama")

    def test_empty_ollama_reply_falls_back(self):
        assistant = AssistantService(
            self.db, transport=lambda *a, **k: {"message": {"content": "  "}},
            probe_transport=unreachable)
        result = assistant.ask(self.emperor, "État ?", STATS)
        self.assertEqual(result["source"], "systeme")

    def test_probe_states(self):
        down = self.assistant.probe()
        self.assertFalse(down["reachable"])
        self.assertEqual(down["url"], DEFAULT_OLLAMA_URL)

        def fake_probe(url, timeout):
            self.assertTrue(url.endswith("/api/tags"))
            return {"models": [{"name": "qwen2.5"}, {"name": "llama3.1"}]}

        up = AssistantService(self.db, probe_transport=fake_probe).probe()
        self.assertTrue(up["reachable"])
        self.assertTrue(up["model_present"])
        self.assertIn("llama3.1", up["models"])

    def test_system_prompt_by_role(self):
        self.assertIn("Votre Majesté", system_prompt(self.emperor, STATS))
        self.assertIn("Agent", system_prompt(self.agent, STATS))


class TestSettings(V2Base):
    def test_defaults_and_update(self):
        self.assertEqual(self.assistant.settings(),
                         {"ollama_url": DEFAULT_OLLAMA_URL,
                          "ollama_model": DEFAULT_OLLAMA_MODEL,
                          "ollama_model_fast": "", "ollama_model_write": "",
                          "ollama_model_vision": "", "ollama_timeout": "300",
                          "ollama_last_error": ""})
        updated = self.assistant.update_settings(
            self.emperor, "http://127.0.0.1:11434/", "qwen2.5:7b")
        self.assertEqual(updated["ollama_url"], "http://127.0.0.1:11434")
        self.assertEqual(updated["ollama_model"], "qwen2.5:7b")
        self.assertEqual(self.assistant.settings()["ollama_model"], "qwen2.5:7b")

    def test_only_emperor_and_validation(self):
        for actor in (self.admin, self.agent):
            with self.assertRaises(AssistantError):
                self.assistant.update_settings(
                    actor, "http://127.0.0.1:11434", "qwen2.5")
        for url, model in (("pas-une-url", "qwen2.5"),
                           ("ftp://127.0.0.1", "qwen2.5"),
                           ("http://user:pass@127.0.0.1:11434", "qwen2.5"),
                           ("http://127.0.0.1:11434", "modèle invalide !"),
                           ("http://127.0.0.1:11434", "")):
            with self.assertRaises(AssistantError):
                self.assistant.update_settings(self.emperor, url, model)


class TestMigrationV1ToV2(unittest.TestCase):
    def test_v10_database_migrates_without_loss(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "imperium.db")
            conn = sqlite3.connect(path)
            conn.executescript(SCHEMA_V1)
            # Colonnes et tables de la v1.0 (schéma v2), comme une vraie base 1.0.
            for column, definition in (
                    ("must_change_password", "INTEGER NOT NULL DEFAULT 0"),
                    ("totp_secret", "TEXT NOT NULL DEFAULT ''"),
                    ("totp_enabled", "INTEGER NOT NULL DEFAULT 0")):
                conn.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
            conn.executescript(SCHEMA_V2)
            conn.execute(
                "INSERT INTO users(username, display_name, password_hash, role,"
                " is_active, created_at) VALUES (?, ?, ?, 'EMPEREUR', 1, ?)",
                ("empereur", "Sa Majesté", hash_password(PASSWORD),
                 "2026-12-12T18:00:00+00:00"))
            conn.execute("PRAGMA user_version = 2")
            conn.commit()
            conn.close()

            db = Database(path)  # migration schéma v2 -> v3
            self.assertEqual(db.schema_version(), 12)
            identity = IdentityService(db)
            user, _token = identity.authenticate("empereur", PASSWORD)
            self.assertTrue(user.intro_enabled)  # défaut v2.0
            assistant = AssistantService(db, transport=unreachable,
                                         probe_transport=unreachable)
            self.assertEqual(assistant.settings()["ollama_model"],
                             DEFAULT_OLLAMA_MODEL)
            result = assistant.ask(user, "État du système ?",
                                   EmpireService(db).stats(user))
            self.assertEqual(result["source"], "systeme")
            # Réouverture : idempotent, historique conservé.
            db2 = Database(path)
            self.assertEqual(db2.schema_version(), 12)
            self.assertEqual(
                db2.query_one("SELECT COUNT(*) AS n FROM chat_messages")["n"], 2)


if __name__ == "__main__":
    unittest.main()
