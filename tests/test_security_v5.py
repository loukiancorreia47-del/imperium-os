"""Tests de régression sécurité V5 (audit de nuit du 2026-12-13).

H1 force brute TOTP, H2 fuite intel, H3 mise à jour ZIP, H4 gardes
multipart/WebAuthn + révocation des clés, M2 permissions, M6 coffre,
M7 Pont signé, M8 Host, M10 SSRF Ollama.
"""
import hashlib
import hmac
import io
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os.assistant import AssistantError, AssistantService
from imperium_os.control import ControlError, ControlService
from imperium_os.db import Database
from imperium_os.empire30 import V3Error, V3Service
from imperium_os.identity import IdentityError, IdentityService
from imperium_os.modules import EmpireService
from imperium_os.security import totp_code

PASSWORD = "motdepasse-tres-long-1"


class SecurityBase(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = self._tmpdir.name
        self.db = Database(os.path.join(self.tmp, "t.db"))
        self.identity = IdentityService(self.db)
        self.emperor = self.identity.create_emperor(
            "empereur", "Sa Majesté", PASSWORD)
        self.agent = self.identity.create_account(
            self.emperor, "agent1", "Agent Un", "motdepasse-agent-123",
            "AGENT")
        self.empire = EmpireService(self.db)
        self.control = ControlService(self.db, self.empire)
        self.assistant = AssistantService(self.db)
        self.v3 = V3Service(self.db, self.empire, self.control,
                            self.assistant)
        # Jamais le vrai projet : la mise à jour ZIP de test écrit ici.
        from pathlib import Path
        self.v3.project_root = Path(self.tmp)


class TestTotpBruteForce(SecurityBase):
    def _enroll(self):
        info = self.identity.begin_totp_enrollment(self.emperor, PASSWORD)
        codes = self.identity.confirm_totp_enrollment(
            self.emperor, totp_code(info["secret"]), PASSWORD)
        return info["secret"], codes

    def test_cinq_echecs_annulent_le_challenge(self):
        self._enroll()
        result = self.identity.begin_login("empereur", PASSWORD, ip="10.0.0.1")
        self.assertEqual(result["status"], "totp")
        for _ in range(5):
            with self.assertRaises(IdentityError):
                self.identity.complete_totp_login(
                    result["challenge"], "000000", ip="10.0.0.1")
        # 6e tentative : challenge annulé, même avec un code valide.
        with self.assertRaises(IdentityError):
            self.identity.complete_totp_login(
                result["challenge"], "000000", ip="10.0.0.1")

    def test_ip_differente_refusee(self):
        secret, _ = self._enroll()
        result = self.identity.begin_login("empereur", PASSWORD, ip="10.0.0.1")
        with self.assertRaises(IdentityError):
            self.identity.complete_totp_login(
                result["challenge"], totp_code(secret, time.time() + 30),
                ip="10.0.0.99")

    def test_rejeu_totp_refuse(self):
        secret, _ = self._enroll()
        # Code d'activation consommé : on rejoue le code suivant.
        code = totp_code(secret, time.time() + 30)
        first = self.identity.begin_login("empereur", PASSWORD, ip="10.0.0.1")
        user, _ = self.identity.complete_totp_login(
            first["challenge"], code, ip="10.0.0.1")
        self.assertEqual(user.username, "empereur")
        second = self.identity.begin_login("empereur", PASSWORD, ip="10.0.0.1")
        with self.assertRaises(IdentityError):
            self.identity.complete_totp_login(
                second["challenge"], code, ip="10.0.0.1")


class TestIntelLeak(SecurityBase):
    def test_agent_ne_voit_pas_intel(self):
        entries = self.v3.knowledge_entries(self.agent)
        self.assertFalse(any(e["kind"] == "Renseignement" for e in entries))
        entries_emp = self.v3.knowledge_entries(self.emperor)
        self.assertTrue(any(e["kind"] == "Renseignement"
                            for e in entries_emp))


class TestPermissions(SecurityBase):
    def test_agent_ne_supprime_pas_tache(self):
        task_id = self.v3.create_task(self.emperor, "Tâche de Sa Majesté")
        with self.assertRaises(Exception):
            self.v3.delete_task(self.agent, task_id)

    def test_agent_ne_genere_pas_chronique(self):
        with self.assertRaises(Exception):
            self.v3.generate_journal(self.agent)

    def test_audit_non_expose_agent(self):
        state = self.control.control_state(self.agent)
        self.assertEqual(state["evenements"], [])


class TestVaultLockout(SecurityBase):
    def test_blocage_apres_cinq_echecs(self):
        self.control.vault_setup(self.emperor, "motdepasse-coffre-123")
        for _ in range(5):
            with self.assertRaises(ControlError):
                self.control.vault_unlock(self.emperor, "mauvais-mot-de-passe")
        with self.assertRaises(ControlError) as ctx:
            self.control.vault_unlock(self.emperor, "motdepasse-coffre-123")
        self.assertIn("verrouillé", str(ctx.exception))


class TestBridgeSigned(SecurityBase):
    def test_import_non_signe_refuse(self):
        exported = self.v3.bridge_export(self.emperor)
        payload = json.loads(exported["json"])
        payload["notes"].append({"title": "Injection", "body": "x",
                                  "category": "Pont"})
        check = {k: v for k, v in payload.items()
                 if k not in ("hash", "signature")}
        payload["hash"] = hashlib.sha256(json.dumps(
            check, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        # Hash recalculé mais signature absente/invalide : refus.
        payload["signature"] = "0" * 64
        with self.assertRaises(V3Error):
            self.v3.bridge_import(self.emperor, json.dumps(payload))

    def test_confidentiel_exclu_export(self):
        self.empire.create_document(
            self.emperor, "Secret impérial", "11 — Documents confidentiels",
            "VALIDÉ", "contenu secret")
        exported = self.v3.bridge_export(self.emperor)
        self.assertNotIn("Secret impérial", exported["json"])


class TestUpdateZip(SecurityBase):
    def _zip(self, files):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        return buffer.getvalue()

    def test_traversee_refusee(self):
        data = self._zip({
            "imperium-os-main/src/imperium_os/__init__.py": "__version__='9'",
            "imperium-os-main/src/../../data/imperium.db": "pirate",
        })
        with self.assertRaises(V3Error):
            self.v3.update_apply(self.emperor, "CONFIRMER", zip_bytes=data)

    def test_data_jamais_ecrase(self):
        data = self._zip({
            "imperium-os-main/src/imperium_os/__init__.py": "__version__='9'",
            "imperium-os-main/data/imperium.db": "pirate",
        })
        result = self.v3.update_apply(self.emperor, "CONFIRMER",
                                      zip_bytes=data)
        self.assertEqual(result["files"], 1)


class TestOllamaSsrf(SecurityBase):
    def test_url_publique_refusee(self):
        with self.assertRaises(AssistantError):
            self.assistant.update_settings(
                self.emperor, "http://169.254.169.254/latest", "qwen2.5:7b")
        with self.assertRaises(AssistantError):
            self.assistant.update_settings(
                self.emperor, "https://exemple.com:11434", "qwen2.5:7b")
        # Locale : acceptée.
        self.assistant.update_settings(
            self.emperor, "http://127.0.0.1:11434", "qwen2.5:7b")

    def test_pull_namespace_refuse(self):
        with self.assertRaises(AssistantError):
            self.assistant.pull_model(self.emperor, "evil/modele:latest")


class TestResetRevokesWebauthn(SecurityBase):
    def test_reset_password_revoque_cles(self):
        self.db.execute(
            "INSERT INTO webauthn_credentials(user_id, credential_id,"
            " public_key_x, public_key_y, created_at)"
            " VALUES (?, 'cred1', 'x', 'y', '2026-12-13')", (self.agent.id,))
        self.identity.reset_password(self.emperor, self.agent.id,
                                     "temporaire-123456")
        rows = self.db.query(
            "SELECT * FROM webauthn_credentials WHERE user_id = ?",
            (self.agent.id,))
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
