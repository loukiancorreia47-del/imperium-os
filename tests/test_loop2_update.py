"""Boucle 2 V5.5 : signature de mise à jour + assistant d'installation.

ZIP synthétiques minimaux et project_root temporaire uniquement :
aucune écriture dans le vrai projet ni dans son data/.
"""
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os import views30
from imperium_os.db import Database
from imperium_os.empire30 import V3Error, V3Service
from imperium_os.hardening55 import load_update_key, sign_update_package
from imperium_os.identity import IdentityService
from imperium_os.modules import EmpireService

PASSWORD = "MotDePasseTest-7874!"
KEY = b"cle-de-test-boucle2-0123456789abcdef"  # >= 32 octets, synthétique


def make_zip(marker="nouvelle-version"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("imperium-os-main/src/imperium_os/__init__.py",
                    f'__version__ = "{marker}"\n')
        zf.writestr("imperium-os-main/README.md", "# IMPERIUM OS test\n")
        zf.writestr("imperium-os-main/data/secret.txt", "ne pas copier")
    return buf.getvalue()


class Loop2Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db = Database(":memory:")
        self.identity = IdentityService(self.db)
        self.empire = EmpireService(self.db)
        self.v3 = V3Service(self.db, self.empire, project_root=self.root)
        self.emperor = self.identity.create_emperor(
            "empereur", "Sa Majesté", PASSWORD)
        self.agent = self.identity.create_account(
            self.emperor, "agent1", "Agent Un", PASSWORD, "AGENT")
        # Installation préexistante, pour prouver refus = inchangé.
        target = self.root / "src" / "imperium_os" / "__init__.py"
        target.parent.mkdir(parents=True)
        target.write_text('__version__ = "ancienne"\n', encoding="utf-8")
        self.target = target

    def tearDown(self):
        self._tmp.cleanup()

    def audit_text(self):
        return "\n".join(
            f"{r['event']} {r['details']}"
            for r in self.db.query(
                "SELECT event, details FROM audit_log ORDER BY id"))


class TestSignedUpdate(Loop2Base):
    def test_signed_manifest_accepted(self):
        data = make_zip()
        manifest = sign_update_package(data, "5.5.0", KEY)
        result = self.v3.update_apply(
            self.emperor, "CONFIRMER", zip_bytes=data,
            manifest=json.dumps(manifest), signing_key=KEY)
        self.assertTrue(result["signed"])
        self.assertIn("vérifiées", result["signature_status"])
        self.assertEqual(result["warnings"], [])
        self.assertIn("nouvelle-version",
                      self.target.read_text(encoding="utf-8"))
        self.assertFalse((self.root / "data" / "secret.txt").exists())
        audit = self.audit_text()
        self.assertIn("signé, signature et empreinte vérifiées", audit)
        self.assertNotIn(KEY.decode(), audit)
        self.assertNotIn(manifest["signature"], audit)

    def test_invalid_signature_refused(self):
        data = make_zip()
        manifest = sign_update_package(data, "5.5.0", KEY)
        manifest["signature"] = ("0" if manifest["signature"][0] != "0"
                                 else "1") + manifest["signature"][1:]
        with self.assertRaises(V3Error):
            self.v3.update_apply(
                self.emperor, "CONFIRMER", zip_bytes=data,
                manifest=manifest, signing_key=KEY, policy="permissive")
        self.assertIn("ancienne", self.target.read_text(encoding="utf-8"))
        self.assertIn("systeme.mise_a_jour_refusee", self.audit_text())

    def test_divergent_fingerprint_refused(self):
        manifest = sign_update_package(make_zip("autre"), "5.5.0", KEY)
        with self.assertRaises(V3Error):
            self.v3.update_apply(
                self.emperor, "CONFIRMER", zip_bytes=make_zip(),
                manifest=manifest, signing_key=KEY, policy="permissive")
        self.assertIn("ancienne", self.target.read_text(encoding="utf-8"))

    def test_manifest_without_key_refused_even_permissive(self):
        data = make_zip()
        manifest = sign_update_package(data, "5.5.0", KEY)
        with self.assertRaises(V3Error):
            self.v3.update_apply(
                self.emperor, "CONFIRMER", zip_bytes=data,
                manifest=manifest, policy="permissive")
        self.assertIn("ancienne", self.target.read_text(encoding="utf-8"))

    def test_local_key_generation_then_signed_via_local_key(self):
        generated = self.v3.generate_update_signing_key(self.emperor)
        self.assertTrue(generated["key_id"])
        state = self.v3.update_signing_state(self.emperor)
        self.assertTrue(state["key_present"])
        self.assertEqual(state["key_id"], generated["key_id"])
        with self.assertRaises(V3Error):  # jamais d'écrasement silencieux
            self.v3.generate_update_signing_key(self.emperor)
        local_key = load_update_key(self.v3.update_key_path())
        data = make_zip()
        manifest = sign_update_package(data, "5.5.0", local_key)
        # Sans signing_key : la clé locale data/ (temporaire ici) vérifie.
        result = self.v3.update_apply(
            self.emperor, "CONFIRMER", zip_bytes=data, manifest=manifest)
        self.assertTrue(result["signed"])
        self.assertEqual(result["key_id"], generated["key_id"])
        self.assertNotIn(local_key.hex(), self.audit_text())


class TestUnsignedPolicies(Loop2Base):
    def test_unsigned_permissive_accepted_with_warning(self):
        result = self.v3.update_apply(
            self.emperor, "CONFIRMER", zip_bytes=make_zip())
        self.assertFalse(result["signed"])
        self.assertEqual(result["policy"], "permissive")
        self.assertTrue(result["warnings"])
        self.assertIn("NON SIGNÉ", result["note"])
        self.assertIn("nouvelle-version",
                      self.target.read_text(encoding="utf-8"))
        self.assertIn("NON SIGNÉ", self.audit_text())

    def test_unsigned_strict_refused(self):
        with self.assertRaises(V3Error):
            self.v3.update_apply(
                self.emperor, "CONFIRMER", zip_bytes=make_zip(),
                policy="strict")
        self.assertIn("ancienne", self.target.read_text(encoding="utf-8"))
        self.assertIn("systeme.mise_a_jour_refusee", self.audit_text())

    def test_unknown_policy_refused(self):
        with self.assertRaises(V3Error):
            self.v3.update_apply(
                self.emperor, "CONFIRMER", zip_bytes=make_zip(),
                policy="laxiste")


class TestInstallGuideAndUi(Loop2Base):
    def test_install_guide_page_labels(self):
        self.assertIn("/install-guide", views30.PAGES)
        html = views30.install_guide_page(
            self.emperor, "csrf-test",
            self.v3.install_guide_state(self.emperor))
        for label in ("Assistant d'installation", "Étape 1", "ZIP",
                      "data/", "INSTALLER.bat", "DEMARRER_IMPERIUM_OS.bat",
                      "Ollama", "qwen2.5:7b", "ollama pull qwen2.5:7b",
                      "HTTPS local guidé", "--make-cert", "--check-tls",
                      "certificat auto-signé", "Pont Impérial",
                      "Vérifications finales", "127.0.0.1:8787"):
            self.assertIn(label, html)

    def test_install_guide_requires_system30_manage(self):
        with self.assertRaises(V3Error):
            self.v3.install_guide_state(self.agent)

    def test_system30_page_signature_ui(self):
        html = views30.system30_page(
            self.emperor, "csrf-test",
            {"signing": self.v3.update_signing_state(self.emperor)})
        for label in ("Signature de mise à jour", "Aucune clé locale",
                      "Générer la clé locale de signature",
                      "manifest_json", "update_policy", "permissive",
                      "strict", "pas signé", "avertissement",
                      "/install-guide", "Assistant d'installation guidé"):
            self.assertIn(label, html)

    def test_system30_page_shows_only_key_id(self):
        generated = self.v3.generate_update_signing_key(self.emperor)
        html = views30.system30_page(
            self.emperor, "csrf-test",
            {"signing": self.v3.update_signing_state(self.emperor)})
        self.assertIn(generated["key_id"], html)
        self.assertIn("Clé locale présente", html)
        local_key = load_update_key(self.v3.update_key_path())
        self.assertNotIn(local_key.hex(), html)


if __name__ == "__main__":
    unittest.main()
