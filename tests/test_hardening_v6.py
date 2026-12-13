"""Tests V6 — boucle robustesse/sécurité adversariale (Gardien G-002).

Chaque test de régression correspond à un défaut réel démontré avant
correction : fuite FTS confidentiel/corbeille, audit global dans les
rapports V5.5, secret webhook prévisible, injections CSV/ICS, action
d'automatisation cassée, exports de messages supprimés, JSON/CSV
d'import qui plantaient en 500, rejeu TOTP/code de secours en
parallèle, quotas contournables en concurrence, identifiant géant
stocké, URL Ollama à chemin (SSRF local), diagnostic fuité aux AGENT.
"""
import hashlib
import os
import shutil
import sys
import tempfile
import time
import threading
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os.assistant import AssistantService
from imperium_os.db import Database, iso, utcnow
from imperium_os.empire50 import V5Error, V5Service
from imperium_os.empire55 import V55Error, V55Service, render_markdown_safe
from imperium_os.hardening60 import (csv_cell_safe, host_allowed,
                                     ics_escape, json_depth_exceeded,
                                     loads_json_bounded,
                                     parse_content_length,
                                     validate_webhook_url, Hardening60Error)
from imperium_os.identity import IdentityError, IdentityService
from imperium_os.modules import EmpireService
from imperium_os.security import totp_code

PASSWORD = "motdepasse-tres-long-1"


class V6Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = Database(os.path.join(self.tmp, "t.db"))
        self.identity = IdentityService(self.db)
        self.emp = self.identity.create_emperor("empereur", "Sa Majesté",
                                                PASSWORD)
        self.admin = self.identity.create_account(
            self.emp, "admin1", "Admin", "motdepasse-admin-123",
            "ADMINISTRATEUR")
        self.agent = self.identity.create_account(
            self.emp, "agent1", "Agent", "motdepasse-agent-123", "AGENT")
        self.empire = EmpireService(self.db)
        self.v5 = V5Service(self.db)
        self.v55 = V55Service(self.db)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestPrimitives(unittest.TestCase):
    def test_content_length_strict(self):
        self.assertEqual(parse_content_length(["42"]), 42)
        self.assertEqual(parse_content_length([]), 0)
        for bad in (["-5"], ["5_0"], ["+5"], ["5 0"], ["5", "6"],
                    ["9999999999999"], ["abc"]):
            self.assertEqual(parse_content_length(bad), -1, bad)
        self.assertEqual(parse_content_length(["5", "5"]), 5)

    def test_host_allowed(self):
        for ok in ("127.0.0.1", "127.0.0.1:8787", "localhost:8787",
                   "[::1]:8787", "[::1]", "192.168.1.20:8787",
                   "10.0.0.5", "machine.local:8787"):
            self.assertTrue(host_allowed(ok), ok)
        for bad in ("evil.example.com", "127.0.0.1.evil.com", "0.0.0.0",
                    "192.0.2.1", "169.254.169.254", "user@127.0.0.1",
                    "127.0.0.1:99999", "127.0.0.1:abc", "::1",
                    "8.8.8.8", "", "local host"):
            self.assertFalse(host_allowed(bad), bad)

    def test_csv_ics_json(self):
        self.assertTrue(csv_cell_safe("=2+5").startswith("'="))
        self.assertTrue(csv_cell_safe("  @SUM(A1)").startswith("'"))
        self.assertEqual(csv_cell_safe("rapport"), "rapport")
        self.assertNotIn("\r", ics_escape("a\r\nBEGIN:VEVENT"))
        self.assertNotIn("\n", ics_escape("a\nb"))
        self.assertTrue(json_depth_exceeded("[" * 100 + "]" * 100))
        with self.assertRaises(Hardening60Error):
            loads_json_bounded("[" * 5000 + "]" * 5000, max_chars=10 ** 6)
        self.assertEqual(loads_json_bounded('{"a": [1]}', max_chars=100),
                         {"a": [1]})

    def test_webhook_url_ssrf(self):
        self.assertTrue(validate_webhook_url("https://example.com/hook"))
        self.assertTrue(validate_webhook_url("http://192.168.1.5:9000/h"))
        for bad in ("http://169.254.169.254/latest/meta-data/",
                    "http://0.0.0.0/x", "http://user:pass@example.com/",
                    "ftp://example.com/", "https://example.com/#frag"):
            with self.assertRaises(Hardening60Error, msg=bad):
                validate_webhook_url(bad)


class TestFuites(V6Base):
    def test_fts_confidentiel_et_corbeille(self):
        self.empire.create_document(
            self.emp, "SecretZebra", "11 — Documents confidentiels",
            "VALIDÉ", "contenu zebraconfidentiel unique")
        trash = self.empire.create_document(
            self.emp, "TrashZebra", "01 — Histoire impériale", "VALIDÉ",
            "contenu zebracorbeille unique")
        self.db.execute("UPDATE documents SET deleted_at = ? WHERE id = ?",
                        (iso(utcnow()), trash["id"]))
        self.v5.rebuild_search_index(self.emp)
        # AGENT : ni confidentiel, ni corbeille (avant : les deux).
        self.assertEqual(
            self.v5.search_fulltext("zebraconfidentiel", user=self.agent),
            [])
        self.assertEqual(
            self.v5.search_fulltext("zebracorbeille", user=self.agent), [])
        self.assertEqual(
            self.v5.search_fulltext("zebracorbeille", user=self.emp), [])
        # EMPEREUR : le confidentiel reste cherchable par lui.
        self.assertTrue(
            self.v5.search_fulltext("zebraconfidentiel", user=self.emp))
        # Sans utilisateur : moindre privilège.
        self.assertEqual(self.v5.search_fulltext("zebraconfidentiel"), [])

    def test_rapport_agent_sans_audit_global(self):
        self.db.audit("test.secret", self.emp.id, self.emp.username,
                      "DETAIL-AUDIT-SECRET-XYZ", "1.2.3.4")
        self.assertNotIn("DETAIL-AUDIT-SECRET-XYZ",
                         str(self.v55.report_sections(self.agent)))
        self.assertIn("DETAIL-AUDIT-SECRET-XYZ",
                      str(self.v55.report_sections(self.admin)))

    def test_export_messages_supprimes_exclus(self):
        mid = self.v55.send_message(self.emp, self.agent.id, "Sujet",
                                    "corps secret supprime")
        self.v55.delete_message(self.agent, mid)
        self.assertNotIn("corps secret supprime",
                         self.v55.export_json(self.agent, "messages"))

    def test_diagnostic_ollama_empereur_seul(self):
        def transport(url, payload, timeout):
            raise OSError("panne simulee detail interne")
        assistant = AssistantService(self.db, transport=transport)
        result = assistant.ask(self.agent, "etat du systeme ?")
        self.assertEqual(result["error_detail"], "")
        result = assistant.ask(self.emp, "etat du systeme ?")
        self.assertTrue(result["error_detail"])


class TestInjections(V6Base):
    def test_csv_formule_neutralisee(self):
        self.v5.create_goal(self.emp, "=2+5+cmd|calc")
        self.v5.create_goal(self.emp, "  @SUM(1+1)")
        csv_text = self.v5.export_csv("objectifs")
        self.assertNotIn(";=2+5", csv_text)
        self.assertIn("'=2+5", csv_text)

    def test_ics_injection_lignes(self):
        self.v5.create_event(
            self.emp, "Titre\rBEGIN:VEVENT\rSUMMARY:Injecte",
            "2026-12-20 10:00")
        ics = self.v5.export_ics()
        self.assertNotIn("\rBEGIN:VEVENT\r", ics)
        self.assertEqual(
            [l for l in ics.split("\r\n") if l == "BEGIN:VEVENT"],
            ["BEGIN:VEVENT"])

    def test_markdown_placeholder_nul(self):
        html = render_markdown_safe("avant \x000\x00 `code` apres")
        self.assertEqual(html.count("<code>code</code>"), 1)
        self.assertNotIn("<script", render_markdown_safe(
            "<script>alert(1)</script> [x](javascript:alert(1))"))

    def test_nom_fichier_bidi(self):
        fid = self.v55.upload_file(self.emp, "rapport\u202Eexe.txt",
                                   b"contenu")
        row = self.db.query_one(
            "SELECT name FROM v55_files WHERE id = ?", (fid,))
        self.assertNotIn("\u202e", row["name"])


class TestWebhookEtAutomations(V6Base):
    def test_secret_webhook_imprevisible(self):
        _, secret = self.v5.create_webhook(self.emp, "Signal",
                                           "http://127.0.0.1:9/x")
        for offset in range(-3, 4):
            candidate = hashlib.sha256(
                f"Signal:http://127.0.0.1:9/x:"
                f"{iso(utcnow() + timedelta(seconds=offset))}:"
                f"{self.emp.id}".encode()).hexdigest()
            self.assertNotEqual(secret, candidate)
        self.assertGreaterEqual(len(secret), 32)
        with self.assertRaises(V5Error):
            self.v5.create_webhook(
                self.emp, "Meta", "http://169.254.169.254/latest/")

    def test_automation_action_tache_reelle(self):
        self.db.execute(
            "INSERT INTO tasks(title, status, due_at, created_at,"
            " created_by, updated_at) VALUES ('Tache echue', 'À faire',"
            " '2020-01-01', ?, 'x', ?)", (iso(utcnow()), iso(utcnow())))
        self.v5.create_automation(self.emp, "RegleTache", "tache_echue",
                                  "tache", "Suivi cree")
        produced = self.v5.run_automations(self.emp)
        self.assertTrue(produced)
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM tasks WHERE title = 'Suivi cree'")
        self.assertEqual(row["n"], 1)
        # Anti-doublon : second passage, pas de seconde tâche.
        self.v5.run_automations(self.emp)
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM tasks WHERE title = 'Suivi cree'")
        self.assertEqual(row["n"], 1)

    def test_intervention_cloture_repetee_refusee(self):
        eid = self.v5.create_equipment(self.emp, "DM12-1", interval_days=30)
        iid = self.v5.create_intervention(self.emp, eid, "Preventive")
        self.v5.complete_intervention(self.emp, iid)
        with self.assertRaises(V5Error):
            self.v5.complete_intervention(self.emp, iid)


class TestImportRobuste(V6Base):
    def test_import_json_profond_refus_propre(self):
        payload = "[" * 20000 + "]" * 20000
        with self.assertRaises(V55Error):
            self.v55.import_json(self.agent, "documents", payload)

    def test_import_csv_champ_geant_refus_propre(self):
        with self.assertRaises(V55Error):
            self.v55.import_csv_documents(
                self.agent, "title;body_md\n" + "x" * 200000 + ";z")
        with self.assertRaises(V55Error):
            self.v55.import_csv_documents(
                self.agent, 'title;body_md\n"x\x00y";z')


class TestIdentiteV6(V6Base):
    def _enroll(self):
        info = self.identity.begin_totp_enrollment(self.emp, PASSWORD)
        codes = self.identity.confirm_totp_enrollment(
            self.emp, totp_code(info["secret"]), PASSWORD)
        return info["secret"], codes

    def test_rejeu_parallele_totp_et_secours(self):
        secret, codes = self._enroll()
        challenges = [
            self.identity.begin_login("empereur", PASSWORD,
                                      ip="10.0.0.1")["challenge"]
            for _ in range(2)]
        code = totp_code(secret, time.time() + 30)  # activation consommée
        outcomes = []

        def attempt(challenge, value):
            try:
                self.identity.complete_totp_login(challenge, value,
                                                  ip="10.0.0.1")
                outcomes.append("ok")
            except IdentityError:
                outcomes.append("refus")
        threads = [threading.Thread(target=attempt, args=(c, code))
                   for c in challenges]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(sorted(outcomes), ["ok", "refus"])
        # Même chose pour un code de secours.
        challenges = [
            self.identity.begin_login("empereur", PASSWORD,
                                      ip="10.0.0.1")["challenge"]
            for _ in range(2)]
        outcomes.clear()
        threads = [threading.Thread(target=attempt, args=(c, codes[0]))
                   for c in challenges]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(sorted(outcomes), ["ok", "refus"])

    def test_reset_invalide_challenge_totp(self):
        self._enroll()
        result = self.identity.begin_login("empereur", PASSWORD,
                                           ip="10.0.0.1")
        # L'EMPEREUR réinitialise le mot de passe d'un compte avec TOTP :
        # ici auto-réinitialisation interdite, on passe par l'agent.
        info = self.identity.begin_totp_enrollment(
            self.agent, "motdepasse-agent-123")
        self.identity.confirm_totp_enrollment(
            self.agent, totp_code(info["secret"]),
            "motdepasse-agent-123")
        agent_login = self.identity.begin_login(
            "agent1", "motdepasse-agent-123", ip="10.0.0.2")
        self.identity.reset_password(self.emp, self.agent.id,
                                     "temporaire-tres-long-1")
        with self.assertRaises(IdentityError):
            self.identity.complete_totp_login(
                agent_login["challenge"], totp_code(info["secret"]),
                ip="10.0.0.2")
        self.assertEqual(result["status"], "totp")

    def test_identifiant_geant_borne(self):
        with self.assertRaises(IdentityError):
            self.identity.begin_login("x" * 100000,
                                      "mauvais-mot-de-passe", ip="9.9.9.9")
        row = self.db.query_one(
            "SELECT MAX(LENGTH(username)) AS n FROM login_attempts")
        self.assertLessEqual(row["n"], 128)
        row = self.db.query_one(
            "SELECT MAX(LENGTH(actor_username)) AS n FROM audit_log")
        self.assertLessEqual(row["n"], 128)

    def test_audit_events_borne(self):
        for i in range(5):
            self.db.audit(f"test.{i}", self.emp.id, "empereur", "x")
        self.assertLessEqual(len(self.identity.audit_events(-1)), 1)
        self.assertLessEqual(len(self.identity.audit_events(10 ** 9)),
                             1000)


class TestConcurrence(V6Base):
    def test_quota_fichiers_parallele(self):
        # 8 dépôts parallèles de 4 Mio : quota 25 Mio => 6 max.
        results = []

        def upload(index):
            try:
                self.v55.upload_file(
                    self.agent, f"f{index}.txt",
                    (str(index).encode() * (4 * 1024 * 1024))[:4 * 1024 * 1024])
                results.append("ok")
            except V55Error:
                results.append("refus")
        threads = [threading.Thread(target=upload, args=(i,))
                   for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        usage = self.v55.quota_usage(self.agent)
        self.assertLessEqual(usage["used_bytes"],
                             usage["quota_bytes"])
        self.assertEqual(results.count("ok"), usage["files"])

    def test_file_gardiens_reclamation_unique(self):
        self.v55.enqueue_guardian_mission(self.emp, "G-002", "Mission")
        calls = []

        def runner(mission):
            calls.append(mission["id"])
            return "Rapport."
        outcomes = []

        def process():
            outcomes.extend(self.v55.process_guardian_queue(
                self.emp, runner=runner, limit=5))
        threads = [threading.Thread(target=process) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            len([o for o in outcomes if o["status"] == "Terminée"]), 1)

    def test_regles_visuelles_paralleles_sans_doublon(self):
        self.v55.create_visual_rule(
            self.agent, "Toujours", [{"field": "heure", "op": ">=",
                                      "value": 0}],
            [{"kind": "notification", "text": "Ping unique"}])
        threads = [threading.Thread(
            target=lambda: self.v55.run_visual_rules(self.agent))
            for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM notifications"
            " WHERE body = 'Ping unique'")
        self.assertEqual(row["n"], 1)

    def test_ecritures_paralleles_sans_perte(self):
        def write(worker):
            for i in range(25):
                self.db.execute(
                    "INSERT INTO quality_log(created_at, kind, summary,"
                    " details) VALUES (?, 'concurrence', ?, '')",
                    (iso(utcnow()), f"w{worker}-{i}"))
        threads = [threading.Thread(target=write, args=(w,))
                   for w in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM quality_log"
            " WHERE kind = 'concurrence'")
        self.assertEqual(row["n"], 200)
        report = self.db.verify_integrity(quick=True)
        self.assertTrue(report["ok"], report)


class TestAssistantV6(V6Base):
    def test_url_ollama_chemin_refusee_et_revalidee(self):
        assistant = AssistantService(self.db)
        with self.assertRaises(Exception):
            assistant.update_settings(
                self.emp, "http://127.0.0.1:11434/admin/delete?x=1",
                "qwen2.5:7b")
        # Base altérée directement : revalidation à la lecture.
        self.db.execute(
            "INSERT INTO settings(key, value, updated_at, updated_by)"
            " VALUES ('ollama_url', 'http://127.0.0.1:9999/evil', ?, 'x')"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (iso(utcnow()),))
        self.assertEqual(assistant.settings()["ollama_url"],
                         "http://127.0.0.1:11434")


if __name__ == "__main__":
    unittest.main()
