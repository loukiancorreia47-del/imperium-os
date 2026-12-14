"""Tests v3.0 : mémoire unifiée, Pont, Gardiens, actions, quotidien,
Empire gouverné, machine, sécurité, migration v2.5 -> v3.0."""
import io
import json
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.assistant import AssistantService
from imperium_os.control import ControlService
from imperium_os.db import Database
from imperium_os.empire30 import (V3Error, V3Service, classify_document,
                                  detect_deadline, extract_pdf_text,
                                  extractive_summary)
from imperium_os.identity import IdentityService
from imperium_os.modules import EmpireService

PASSWORD = "mot-de-passe-tres-secret"


def fake_transport(url, payload, timeout):
    return {"message": {"content": "Réponse du modèle local simulé pour test."}}


def dead_transport(url, payload, timeout):
    raise OSError("Ollama absent (test)")


def dead_probe(url, timeout):
    raise OSError("Ollama absent (test)")


class V3Base(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.identity = IdentityService(self.db)
        self.empire = EmpireService(self.db)
        self.control = ControlService(self.db, self.empire)
        self.assistant = AssistantService(
            self.db, transport=fake_transport, probe_transport=dead_probe)
        self.v3 = V3Service(self.db, self.empire, self.control, self.assistant)
        self.emperor = self.identity.create_emperor(
            "empereur", "Sa Majesté", PASSWORD)
        self.agent = self.identity.create_account(
            self.emperor, "agent1", "Agent Un", PASSWORD, "AGENT")


class TestMemoryBridge(V3Base):
    def test_knowledge_search_sourced_and_contradictions(self):
        self.empire.create_decision(
            self.emperor, "Manifestations capitale", "2026-12-12",
            "Interdiction des manifestations dans la capitale.", "VALIDÉ",
            "Sa Majesté")
        self.empire.create_decision(
            self.emperor, "Manifestations capitale", "2026-12-12",
            "Autre version contradictoire.", "À VÉRIFIER", "Rapport reçu")
        found = self.v3.knowledge_search(self.emperor, "manifestations capitale")
        self.assertTrue(found["results"])
        self.assertIn("source", found["results"][0])
        self.assertTrue(found["contradictions"])
        context, sources = self.v3.knowledge_context(
            self.emperor, "manifestations")
        self.assertIn("VALIDÉ", context)
        self.assertTrue(sources)

    def test_bridge_export_import_conflicts(self):
        self.empire.create_decision(
            self.emperor, "Décision pont", "2026-12-13", "Texte local.",
            "VALIDÉ", "Sa Majesté")
        exported = self.v3.bridge_export(self.emperor)
        self.assertTrue(exported["payload"]["hash"])
        again = self.v3.bridge_import(self.emperor, exported["json"])
        self.assertEqual(again["added"], 0)
        self.assertGreaterEqual(again["duplicates"], 1)
        self.assertTrue(again["hash_ok"])
        payload = json.loads(exported["json"])
        payload["decisions"][0]["body"] = "Texte distant différent."
        payload["notes"].append({"title": "Note distante", "body": "Bonjour",
                                  "category": "Pont"})
        # hash + signature recalculés comme le ferait l'autre côté,
        # avec la clé partagée du Pont (V5)
        import hashlib, hmac
        check = {k: v for k, v in payload.items()
                 if k not in ("hash", "signature")}
        canonical = json.dumps(check, ensure_ascii=False, sort_keys=True)
        payload["hash"] = hashlib.sha256(canonical.encode()).hexdigest()
        payload["signature"] = hmac.new(
            self.v3.bridge_key(self.emperor).encode(), canonical.encode(),
            hashlib.sha256).hexdigest()
        result = self.v3.bridge_import(self.emperor, json.dumps(payload))
        self.assertEqual(result["conflicts"], 1)
        self.assertEqual(result["added"], 1)
        state = self.v3.bridge_state(self.emperor)
        self.assertEqual(len(state["conflicts"]), 1)
        self.v3.resolve_conflict(
            self.emperor, state["conflicts"][0]["id"], "remote")
        self.assertEqual(self.v3.bridge_state(self.emperor)["conflicts"], [])
        with self.assertRaises(Exception):
            self.v3.bridge_import(self.agent, exported["json"])

    def test_journal_generation(self):
        result = self.v3.generate_journal(self.emperor, "2026-12-13")
        self.assertIn("Chronique", result["body"])
        self.assertEqual(len(self.v3.list_journal(self.emperor)), 1)


class TestGuardiansCouncilActions(V3Base):
    def test_mission_with_and_without_ollama(self):
        mid = self.v3.create_mission(self.emperor, "G-001", "Vérifier les archives")
        done = self.v3.run_mission(self.emperor, mid)
        self.assertEqual(done["status"], "Terminée")
        self.assertEqual(done["source"], "ollama")
        self.v3.assistant = AssistantService(
            self.db, transport=dead_transport, probe_transport=dead_probe)
        mid2 = self.v3.create_mission(self.emperor, "G-006", "Veille")
        waiting = self.v3.run_mission(self.emperor, mid2)
        self.assertEqual(waiting["status"], "En attente")
        self.assertIn("Aucun résultat simulé", waiting["result"])

    def test_council_and_decision(self):
        sid = self.v3.council_ask(self.emperor, "Faut-il nommer un Chancelier ?")
        state = self.v3.council_state(self.emperor)
        self.assertEqual(len(state["sessions"][0]["opinions"]), 6)
        self.v3.council_decide(self.emperor, sid, "Pas encore.")
        decisions = self.empire.list_decisions(self.emperor)
        self.assertTrue(any("Conseil" in d["title"] for d in decisions))

    def test_action_prepared_then_validated_only(self):
        proposed = self.v3.propose_from_chat(
            self.emperor, "Crée une décision : Interdire les manifestations")
        self.assertIsNotNone(proposed)
        self.assertEqual(self.empire.list_decisions(self.emperor), [])
        result = self.v3.decide_action(self.emperor, proposed["id"], True)
        self.assertEqual(result["status"], "Exécutée")
        self.assertEqual(len(self.empire.list_decisions(self.emperor)), 1)
        proposed2 = self.v3.propose_from_chat(
            self.emperor, "Rappelle-moi de réviser le BTS le 20/12/2026")
        self.v3.decide_action(self.emperor, proposed2["id"], False)
        self.assertEqual(self.v3.tasks_state(self.emperor)["tasks"], [])


class TestDaily(V3Base):
    def test_tasks_notes_inbox_import_trash_undo(self):
        tid = self.v3.create_task(self.emperor, "Réviser DM12-1", "BTS MSP",
                                  "2026-12-20", "Haute")
        self.v3.complete_task(self.emperor, tid)
        self.v3.undo_last(self.emperor)
        task = self.v3.tasks_state(self.emperor)["tasks"][0]
        self.assertEqual(task["status"], "À faire")
        self.v3.create_note(self.emperor, "Idée", "Contenu de note")
        iid = self.v3.inbox_add(
            self.emperor, "texte", "Attestation reçue",
            "Attestation de tiers payant valable jusqu'au 31/12/2027. "
            "Document important à conserver précieusement pour la pharmacie.")
        item = self.v3.inbox_state(self.emperor)["items"][0]
        self.assertEqual(item["deadline"], "2027-12-31")
        archived = self.v3.inbox_archive(self.emperor, iid)
        self.assertIn("confidentiels", archived["category"])
        report = self.v3.import_documents(self.emperor, [
            {"title": "Rapport hebdomadaire", "content": "Rapport de la semaine."},
            {"title": "Rapport hebdomadaire", "content": "Rapport de la semaine."},
            {"title": "Constitution note", "content": "Article 2 de la constitution."},
        ])
        self.assertEqual((report["imported"], report["duplicates"]), (2, 1))
        doc = self.empire.list_documents(self.emperor)[0]
        self.v3.update_document_versioned(
            self.emperor, doc["id"], doc["title"], doc["category"],
            doc["status"], "Nouveau contenu versionné.")
        self.assertEqual(len(self.v3.trash_state(self.emperor)["versions"]), 1)
        self.v3.trash_document(self.emperor, doc["id"])
        self.assertNotIn(doc["id"], [d["id"] for d in
                                     self.empire.list_documents(self.emperor)])
        trash_id = self.v3.trash_state(self.emperor)["items"][0]["id"]
        self.v3.restore_trash(self.emperor, trash_id)
        self.assertIn(doc["id"], [d["id"] for d in
                                  self.empire.list_documents(self.emperor)])

    def test_helpers(self):
        self.assertEqual(detect_deadline("avant le 05/01/2027 merci"),
                         "2027-01-05")
        self.assertIn("Constitution",
                      classify_document("x", "article de la constitution"))
        self.assertTrue(extractive_summary("Phrase une importante. " * 30))
        text, note = extract_pdf_text(b"%PDF-1.4 pas de texte")
        self.assertEqual(text, "")
        self.assertIn("scanné", note)


class TestEmpireGoverned(V3Base):
    def test_territories_economy_units_intel(self):
        self.assertIn("à définir",
                      self.v3.territories_state(self.emperor)["capital"])
        self.v3.create_territory(self.emperor, "Gouvernement du Nord",
                                 "Gouvernement national", "Gouverneur Test")
        account = self.v3.economy_account(self.emperor, "Budget G-002")
        self.v3.economy_entry(self.emperor, account, "Dotation", "1000,50")
        self.v3.economy_entry(self.emperor, account, "Dépense", -200)
        state = self.v3.economy_state(self.emperor)
        self.assertEqual(state["total"], 800.50)
        unit = self.v3.create_unit(self.emperor, "Unité Vigilance", "Cmdt", 12)
        order = self.v3.unit_order(self.emperor, unit, "Patrouille archives")
        self.v3.complete_order(self.emperor, order)
        intel = self.v3.intel_state(self.emperor)["dossiers"]
        self.assertTrue(any("Salazar" in d["subject"] and
                            d["status"] == "À VÉRIFIER" for d in intel))
        with self.assertRaises(Exception):
            self.v3.intel_state(self.agent)

    def test_constitution_simulation_weather(self):
        state = self.v3.constitution_state(self.emperor)
        self.assertEqual(len(state["articles"]), 22)
        self.assertIn("révision", state["articles"][1]["title"].lower())
        aid = self.v3.propose_amendment(self.emperor, 13, "Vote précisé",
                                        "Modalités du vote mondial.")
        self.v3.decide_amendment(self.emperor, aid, True)
        article13 = self.v3.constitution_state(self.emperor)["articles"][12]
        self.assertIn("Amendement validé", article13["body"])
        event = self.v3.simulation_event(self.emperor)
        self.v3.simulation_decide(self.emperor, event, "Accordé.")
        citizens = self.v3.simulation_state(self.emperor)["citizens"]
        self.assertEqual(len(citizens), 5)
        self.assertIn("SIMULATION", citizens[0]["reaction"])
        crisis = self.v3.crisis_simulation(self.emperor, "chancelier")
        self.assertIn("SIMULATION", crisis["result"])
        self.assertIn("vacant", crisis["result"])
        self.v3.weather_set(self.emperor, "Dégagé", "4")
        weather = self.v3.weather_state(self.emperor)
        self.assertIn("manuelle", weather["current"]["source"])
        self.assertTrue(weather["anniversaries"])


class TestMachineSecurity(V3Base):
    def test_diagnostics_backup_encrypted_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.v3.project_root = Path(tmp)
            db_file = Path(tmp) / "imperium.db"
            self.db.path = db_file
            diagnostics = self.v3.diagnostics(self.emperor)
            self.assertTrue(any(d["name"].startswith("Liaison")
                                for d in diagnostics))
            backup = self.v3.backup_now(self.emperor)
            self.assertTrue((Path(tmp) / "sauvegardes" / backup["name"]).exists())
            sealed = self.v3.encrypted_backup(
                self.emperor, "mot-de-passe-coffre-123")
            self.assertIn(b"imperium-sauvegarde-chiffree", sealed)
            check = self.v3.update_check(
                self.emperor,
                fetcher=lambda url: {"sha": "abc123def456",
                                     "commit": {"message": "v3"}})
            self.assertEqual(check["latest"], "abc123def456")
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr("imperium-os-main/src/imperium_os/__init__.py",
                            '__version__ = "3.0.1"\n')
                zf.writestr("imperium-os-main/data/secret.txt", "ne pas copier")
            result = self.v3.update_apply(
                self.emperor, "CONFIRMER", zip_bytes=buf.getvalue())
            self.assertEqual(result["files"], 1)
            self.assertTrue((Path(tmp) / "src/imperium_os/__init__.py").exists())
            self.assertFalse((Path(tmp) / "data/secret.txt").exists())
            with self.assertRaises(V3Error):
                self.v3.update_apply(self.emperor, "CONFIRMER",
                                     zip_bytes=b"pas un zip")

    def test_siege_and_intrusions(self):
        self.db.execute(
            "INSERT INTO login_attempts(username, ip, success, created_at)"
            " VALUES ('empereur', '203.0.113.9', 0, '2026-12-13T00:00:00+00:00')")
        intrusions = self.v3.intrusions(self.emperor)
        self.assertEqual(intrusions[0]["attempts"], 1)
        with self.assertRaises(V3Error):
            self.v3.siege_on(self.emperor, "oui")
        self.v3.siege_on(self.emperor, "CONFIRMER")
        self.assertTrue(self.v3.siege_active())
        self.v3.siege_off(self.emperor, "CONFIRMER")
        self.assertFalse(self.v3.siege_active())

    def test_atelier_honest_fallbacks(self):
        self.v3.assistant = AssistantService(
            self.db, transport=dead_transport, probe_transport=dead_probe)
        vision = self.v3.vision_analyze(self.emperor, "photo.png",
                                        b"\x89PNG\r\n\x1a\n" + b"\x00" * 30)
        self.assertEqual(vision["source"], "indisponible")
        self.assertIn("rien n'est simulé", vision["result"])
        poster = self.v3.poster_svg(self.emperor, "Affiche <b>test</b>")
        self.assertIn("&lt;b&gt;", poster)
        translation = self.v3.translate(self.emperor, "Bonjour", "anglais")
        self.assertEqual(translation["source"], "indisponible")


class TestMigration(unittest.TestCase):
    def test_v25_database_migrates_to_v3_without_loss(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "imperium.db"
            conn = sqlite3.connect(path)
            conn.executescript("""
            CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL, password_hash TEXT NOT NULL,
                role TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL, created_by INTEGER,
                last_login_at TEXT, must_change_password INTEGER NOT NULL DEFAULT 0,
                totp_secret TEXT NOT NULL DEFAULT '',
                totp_enabled INTEGER NOT NULL DEFAULT 0,
                intro_enabled INTEGER NOT NULL DEFAULT 1,
                theme TEXT NOT NULL DEFAULT 'noir-or',
                briefing_enabled INTEGER NOT NULL DEFAULT 1,
                crest_initials TEXT NOT NULL DEFAULT '',
                crest_emblem TEXT NOT NULL DEFAULT 'couronne',
                crest_color TEXT NOT NULL DEFAULT '#d4af37',
                previous_login_at TEXT);
            CREATE TABLE decisions (id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL, decision_date TEXT NOT NULL,
                body TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'PROPOSÉ',
                author TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
                created_by TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL DEFAULT '');
            INSERT INTO decisions(title, decision_date, body, status, created_at, updated_at)
                VALUES ('Ancienne décision', '2026-12-12', 'Conservée.', 'VALIDÉ',
                        '2026-12-12', '2026-12-12');
            PRAGMA user_version = 4;
            """)
            conn.commit(); conn.close()
            db = Database(path)
            self.assertEqual(db.schema_version(), 14)
            row = db.query_one("SELECT title FROM decisions")
            self.assertEqual(row["title"], "Ancienne décision")
            self.assertEqual(
                db.query_one("SELECT COUNT(*) AS n FROM constitution_articles")["n"],
                22)
            db2 = Database(path)  # réouverture idempotente
            self.assertEqual(db2.schema_version(), 14)


class TestOllamaFieldFailure(V3Base):
    """Retour terrain v2.5 : sonde OK, génération en échec à chaque envoi.
    La cause réelle doit être visible (diagnostic EMPEREUR), jamais avalée."""

    def _assistant_with(self, transport):
        return AssistantService(self.db, transport=transport,
                                probe_transport=lambda url, timeout: {
                                    "models": [{"name": "qwen2.5:7b"}]})

    def test_http_404_model_name_surfaced(self):
        import io as _io
        import urllib.error

        def transport(url, payload, timeout):
            raise urllib.error.HTTPError(
                url, 404, "Not Found", {},
                _io.BytesIO(b'{"error": "model \'qwen2.5\' not found"}'))
        assistant = self._assistant_with(transport)
        result = assistant.ask(self.emperor, "Bonjour 7874")
        self.assertEqual(result["source"], "systeme")
        self.assertIn("HTTP 404", result["error_detail"])
        self.assertIn("qwen2.5:7b", result["reply"])  # diagnostic EMPEREUR
        self.assertIn("HTTP 404", assistant.settings()["ollama_last_error"])
        agent_result = assistant.ask(self.agent, "Bonjour")
        self.assertNotIn("Cause technique", agent_result["reply"])

    def test_http_500_and_timeout_surfaced(self):
        import io as _io
        import urllib.error

        def t500(url, payload, timeout):
            raise urllib.error.HTTPError(
                url, 500, "Internal", {},
                _io.BytesIO(b'{"error": "out of memory"}'))
        result = self._assistant_with(t500).ask(self.emperor, "État ?")
        self.assertIn("HTTP 500", result["error_detail"])
        self.assertIn("out of memory", result["error_detail"])

        def slow(url, payload, timeout):
            raise TimeoutError("timed out")
        result = self._assistant_with(slow).ask(self.emperor, "État ?")
        self.assertIn("timeout", result["error_detail"].lower())
        self.assertIn("chargement", result["error_detail"].lower())

    def test_prewarm_keep_alive_and_generous_timeout(self):
        seen = {}

        def transport(url, payload, timeout):
            seen.update(url=url, payload=payload, timeout=timeout)
            return {"done": True}
        assistant = self._assistant_with(transport)
        result = assistant.prewarm(self.emperor)
        self.assertTrue(result["ok"])
        self.assertTrue(seen["url"].endswith("/api/generate"))
        self.assertEqual(seen["payload"]["keep_alive"], "30m")
        self.assertGreaterEqual(seen["timeout"], 300)

        def failing(url, payload, timeout):
            raise TimeoutError("timed out")
        result = self._assistant_with(failing).prewarm(self.emperor)
        self.assertFalse(result["ok"])
        self.assertIn("timeout", result["detail"].lower())


if __name__ == "__main__":
    unittest.main()
