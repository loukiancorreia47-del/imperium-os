"""Lisibilité des fondations + défauts réels corrigés (revue code).

Chaque test correspond à un défaut latent trouvé à la relecture des
modules fondations (db, identity, security, security_audit,
hardening55/60/75/80, qr_webauthn, files_crypto75, scheduler,
search75, __main__) : le comportement corrigé est verrouillé ici.
Bases temporaires ou :memory: uniquement, data/ n'est jamais touché.
"""
import ast
import base64
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.db import Database
from imperium_os.hardening55 import sqlite_diagnostic
from imperium_os.hardening60 import Hardening60Error, validate_webhook_url
from imperium_os.hardening80 import safe_href80
from imperium_os.qr_webauthn import b64url_decode, verify_assertion
from imperium_os.scheduler import Scheduler, SchedulerError
from imperium_os.security import (machine_key, new_totp_secret, seal_field,
                                  totp_code, totp_counter_for,
                                  vault_unlock_keys)
from imperium_os.security_audit import recent_security_events

RACINE = Path(__file__).resolve().parents[1]
MODULES_FONDATIONS = (
    "__init__.py", "__main__.py", "db.py", "identity.py", "security.py",
    "security_audit.py", "hardening55.py", "hardening60.py",
    "hardening75.py", "hardening80.py", "qr_webauthn.py",
    "files_crypto75.py", "scheduler.py", "search75.py",
)


class TestDocstringsFondations(unittest.TestCase):
    """Chaque module et fonction/classe publique du domaine est documenté."""

    def test_docstrings_presentes(self):
        manquantes = []
        for nom in MODULES_FONDATIONS:
            chemin = RACINE / "src" / "imperium_os" / nom
            arbre = ast.parse(chemin.read_text(encoding="utf-8"))
            if not ast.get_docstring(arbre):
                manquantes.append(f"{nom} (module)")
            for noeud in arbre.body:
                if not isinstance(noeud, (ast.FunctionDef, ast.ClassDef)):
                    continue
                if not noeud.name.startswith("_") \
                        and not ast.get_docstring(noeud):
                    manquantes.append(f"{nom}:{noeud.name}")
                if isinstance(noeud, ast.ClassDef):
                    for methode in noeud.body:
                        if isinstance(methode, ast.FunctionDef) \
                                and not methode.name.startswith("_") \
                                and not ast.get_docstring(methode):
                            manquantes.append(
                                f"{nom}:{noeud.name}.{methode.name}")
        self.assertEqual(manquantes, [])


class TestWebhookAntiSsrf(unittest.TestCase):
    """Formes numériques inet_aton de 169.254.169.254 : refusées."""

    def test_formes_numeriques_metadonnees_refusees(self):
        for url in ("http://0xA9FEA9FE/latest",
                    "http://2852039166/latest",
                    "http://169.254.43518/latest",
                    "http://169.254.169.254./latest",
                    "http://0251.0376.0251.0376/latest"):
            with self.assertRaises(Hardening60Error, msg=url):
                validate_webhook_url(url)

    def test_cibles_legitimes_toujours_acceptees(self):
        # LAN/loopback restent un choix assumé ; nom public aussi.
        self.assertTrue(validate_webhook_url("http://192.168.1.5:9000/h"))
        self.assertTrue(validate_webhook_url("https://example.com/hook"))
        self.assertTrue(validate_webhook_url("http://127.0.0.1:9000/h"))


class TestSecurityRobustesse(unittest.TestCase):
    def test_vault_verifier_altere_ne_plante_pas(self):
        sel = base64.b64encode(b"0" * 16).decode("ascii")
        # Vérificateur non-ASCII ou non-texte (base altérée) : refus
        # propre (None), pas TypeError de compare_digest.
        self.assertIsNone(vault_unlock_keys(
            "mot-de-passe-coffre-123", sel, "vérificateur-é", 100_000))
        self.assertIsNone(vault_unlock_keys(
            "mot-de-passe-coffre-123", sel, None, 100_000))

    def test_totp_compteur_zero(self):
        secret = new_totp_secret()
        code = totp_code(secret, timestamp=0)
        # La fenêtre inclut le compteur -1 : il doit être sauté, pas
        # masquer le code valide du compteur 0.
        self.assertEqual(totp_counter_for(secret, code, timestamp=0), 0)

    def test_cle_machine_corrompue_erreur_claire(self):
        with tempfile.TemporaryDirectory() as dossier:
            base = Path(dossier) / "imperium.db"
            (Path(dossier) / ".imperium-machine-key").write_bytes(b"")
            self.assertIsNone(machine_key(base, create=True))
            with self.assertRaises(ValueError) as contexte:
                seal_field(base, "test", "secret-technique")
            self.assertIn("Clé machine illisible", str(contexte.exception))


class TestDbMemoireVisibilites(unittest.TestCase):
    def test_compteurs_intel_seul(self):
        db = Database(":memory:")
        db.sync_memory_index([{
            "kind": "intel_dossiers", "ref": "1", "title": "Dossier",
            "body": "corps", "visibility": "intel"}])
        # Combinaison non précalculée dans le cache : calcul SQL,
        # pas un dict vide mensonger.
        self.assertEqual(db.memory_counts(("intel",)),
                         {"intel_dossiers": 1})
        self.assertEqual(db.memory_counts(("public",)), {})


class TestSchedulerRobustesse(unittest.TestCase):
    def test_slot_fn_non_appelable_refuse_a_lenregistrement(self):
        scheduler = Scheduler()
        with self.assertRaises(SchedulerError):
            scheduler.register_job("j", 60, lambda: None,
                                   slot_fn="pas-une-fonction")

    def test_horodatage_sans_fuseau_ne_plante_pas(self):
        db = Database(":memory:")
        scheduler = Scheduler(db=db)
        scheduler.register_job("j", 60, lambda: "ok",
                               slot_fn=lambda now: "creneau-1")
        db.execute(
            "INSERT INTO v70_job_runs(job_key, slot_key, status,"
            " started_at, owner_token) VALUES"
            " ('j', 'creneau-1', 'en_cours', '2020-01-01T00:00:00', 'x')")
        # Créneau abandonné (2020, sans fuseau) : récupéré et exécuté.
        resultats = scheduler.run_once()
        self.assertEqual(resultats[0]["status"], "termine")


class TestAuditEtDiagnostic(unittest.TestCase):
    def test_limite_audit_tolerante(self):
        db = Database(":memory:")
        self.assertEqual(recent_security_events(db, limit="abc"), [])
        self.assertEqual(recent_security_events(db, limit=None), [])

    def test_diagnostic_chemin_avec_point_interrogation(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "base?mode=rwc.db"
            Database(chemin)
            rapport = sqlite_diagnostic(chemin)
            self.assertEqual(rapport["quick_check"], "ok")
            self.assertEqual(rapport["errors"], [])


class TestWebauthnEtHref(unittest.TestCase):
    def test_b64url_bourrage_strict(self):
        for invalide in ("====", "ab==="):
            with self.assertRaises(ValueError, msg=invalide):
                b64url_decode(invalide)
        self.assertEqual(b64url_decode(""), b"")
        self.assertEqual(b64url_decode("YWI="), b"ab")
        self.assertEqual(b64url_decode("YWI"), b"ab")

    def test_challenge_vide_refuse(self):
        # Deux challenges vides ne doivent jamais « correspondre ».
        import json
        client_data = base64.urlsafe_b64encode(json.dumps({
            "type": "webauthn.get", "challenge": "",
            "origin": "http://localhost:8787",
            "crossOrigin": False}).encode()).decode().rstrip("=")
        with self.assertRaises(ValueError):
            verify_assertion(1, 2, "AAAA", client_data, "AAAA", "",
                             "http://localhost:8787", "localhost", 0)

    def test_href_externe_port_hors_bornes(self):
        self.assertIsNone(safe_href80(
            "https://example.com:99999/x", allow_external_https=True))
        self.assertEqual(
            safe_href80("https://example.com:8443/x",
                        allow_external_https=True),
            "https://example.com:8443/x")


class TestMainPortEnvironnement(unittest.TestCase):
    def test_aide_ignore_port_environnement_invalide(self):
        env = dict(os.environ, IMPERIUM_PORT="pas-un-nombre",
                   PYTHONPATH=str(RACINE / "src"))
        resultat = subprocess.run(
            [sys.executable, "-m", "imperium_os", "--help"],
            capture_output=True, text=True, env=env, timeout=30,
            cwd=tempfile.gettempdir())
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("--port", resultat.stdout)


if __name__ == "__main__":
    unittest.main()
