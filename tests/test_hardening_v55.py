"""Durcissement V5.5 : signature de mise à jour, HTTPS auto-signé,
fuzzing déterministe (graine fixe), récupération après crash, charge
locale bornée, robustesse assistant/Ollama. Bases et fichiers en
dossiers temporaires hors projet et hors data/."""
import hashlib
import io
import json
import os
import random
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import hardening55 as h
from imperium_os import security as sec
from imperium_os.assistant import (AssistantError, AssistantService,
                                   describe_ollama_error,
                                   extract_ollama_content)
from imperium_os.db import Database
from imperium_os.identity import IdentityService

SEED = 7874


def make_zip(files, compression=zipfile.ZIP_DEFLATED):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


GOOD_ZIP = make_zip({
    "imperium-os-main/src/imperium_os/__init__.py": "__version__='5.5.0'",
    "imperium-os-main/README.md": "# IMPERIUM OS",
})
KEY = bytes(range(32))


class UpdateSignatureTests(unittest.TestCase):
    def test_aller_retour_strict(self):
        manifest = h.sign_update_package(GOOD_ZIP, "5.5.0", KEY,
                                         signer="7874")
        self.assertEqual(manifest["format"], h.UPDATE_FORMAT)
        self.assertEqual(manifest["sha256"],
                         hashlib.sha256(GOOD_ZIP).hexdigest())
        report = h.verify_update_package(GOOD_ZIP, manifest, KEY,
                                         current_version="5.0.0")
        self.assertTrue(report["ok"] and report["signed"])
        # Manifeste accepté aussi en JSON texte/octets (fichier sidecar).
        self.assertTrue(h.verify_update_package(
            GOOD_ZIP, json.dumps(manifest), KEY)["ok"])
        self.assertTrue(h.verify_update_package(
            GOOD_ZIP, json.dumps(manifest).encode(), KEY)["ok"])

    def test_non_signe_refuse_strict_tolere_permissif(self):
        with self.assertRaises(h.HardeningError):
            h.verify_update_package(GOOD_ZIP, None, KEY)
        report = h.verify_update_package(GOOD_ZIP, None, KEY,
                                         policy="permissive")
        self.assertFalse(report["signed"])
        self.assertTrue(report["warnings"])

    def test_paquet_altere_ou_signature_invalide_toujours_refuses(self):
        manifest = h.sign_update_package(GOOD_ZIP, "5.5.0", KEY)
        with self.assertRaises(h.HardeningError):
            h.verify_update_package(GOOD_ZIP + b"x", manifest, KEY,
                                    policy="permissive")
        forged = dict(manifest, signature="0" * 64)
        with self.assertRaises(h.HardeningError):
            h.verify_update_package(GOOD_ZIP, forged, KEY,
                                    policy="permissive")
        other_key = bytes([9]) * 32
        with self.assertRaises(h.HardeningError):
            h.verify_update_package(GOOD_ZIP, manifest, other_key)
        # Version retouchée dans le manifeste : signature cassée.
        tampered = dict(manifest, version="9.9.9")
        with self.assertRaises(h.HardeningError):
            h.verify_update_package(GOOD_ZIP, tampered, KEY)

    def test_retrogradation_et_anciennete(self):
        manifest = h.sign_update_package(GOOD_ZIP, "5.5.0", KEY)
        with self.assertRaises(h.HardeningError):
            h.verify_update_package(GOOD_ZIP, manifest, KEY,
                                    current_version="6.0.0")
        self.assertTrue(h.verify_update_package(
            GOOD_ZIP, manifest, KEY, current_version="6.0.0",
            allow_downgrade=True)["ok"])
        old = h.sign_update_package(
            GOOD_ZIP, "5.5.0", KEY,
            created_at=datetime.now(timezone.utc) - timedelta(days=90))
        with self.assertRaises(h.HardeningError):
            h.verify_update_package(GOOD_ZIP, old, KEY, max_age_days=30)

    def test_cle_locale_protegee(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cle-mise-a-jour.txt")
            info = h.generate_update_key(path)
            self.assertEqual(len(info["key_id"]), 16)
            if os.name == "posix":
                self.assertEqual(
                    stat.S_IMODE(os.stat(path).st_mode), 0o600)
            key = h.load_update_key(path)
            self.assertEqual(h.key_id_of(key), info["key_id"])
            with self.assertRaises(h.HardeningError):
                h.generate_update_key(path)  # pas d'écrasement silencieux
            h.generate_update_key(path, force=True)
            with self.assertRaises(h.HardeningError):
                h.sign_update_package(GOOD_ZIP, "5.5.0", b"trop-courte")

    def test_fichiers_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = os.path.join(tmp, "maj.zip")
            manifest_path = zip_path + ".manifest.json"
            Path(zip_path).write_bytes(GOOD_ZIP)
            h.sign_update_file(zip_path, manifest_path, "5.5.0", KEY)
            self.assertTrue(h.verify_update_file(
                zip_path, manifest_path, KEY)["signed"])
            Path(zip_path).write_bytes(GOOD_ZIP + "altéré".encode())
            with self.assertRaises(h.HardeningError):
                h.verify_update_file(zip_path, manifest_path, KEY)
            with self.assertRaises(h.HardeningError):
                h.verify_update_file(zip_path, None, KEY)


class ZipInspectTests(unittest.TestCase):
    def test_archive_saine(self):
        report = h.inspect_zip_package(GOOD_ZIP, verify_crc=True)
        self.assertEqual(report["entries"], 2)
        self.assertEqual(report["roots"], ["imperium-os-main"])

    def test_chemins_dangereux(self):
        for name in ("../evil.py", "a/../../evil.py", "/absolu.py",
                     "C:/windows/evil.py", "a\\..\\evil.py",
                     "a//b.py", "a/\x01b.py"):
            with self.assertRaises(h.HardeningError, msg=name):
                h.inspect_zip_package(make_zip({name: "x"}))

    def test_symlink_et_doublons(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            info = zipfile.ZipInfo("lien")
            info.create_system = 3
            info.external_attr = 0o120777 << 16  # symlink Unix
            archive.writestr(info, "/etc/passwd")
        with self.assertRaises(h.HardeningError):
            h.inspect_zip_package(buffer.getvalue())
        with self.assertRaises(h.HardeningError):
            h.inspect_zip_package(make_zip(
                {"Src/A.py": "1", "src/a.py": "2"}))  # casse Windows

    def test_bombes_bornees(self):
        bomb = make_zip({"gros.bin": b"\x00" * (3 * 1024 * 1024)})
        with self.assertRaises(h.HardeningError):
            h.inspect_zip_package(bomb)  # ratio > 100
        with self.assertRaises(h.HardeningError):
            h.inspect_zip_package(GOOD_ZIP, max_total_bytes=10)
        with self.assertRaises(h.HardeningError):
            h.inspect_zip_package(GOOD_ZIP, max_entries=1)
        with self.assertRaises(h.HardeningError):
            h.inspect_zip_package(b"pas un zip")
        with self.assertRaises(h.HardeningError):
            h.inspect_zip_package(b"")


class BridgeValidateTests(unittest.TestCase):
    def _payload(self):
        return {"format": "imperium-pont/1", "version": "5.5.0",
                "decisions": [{"title": "T", "body": "x"}],
                "notes": [], "hash": "a" * 64, "signature": "b" * 64}

    def test_payload_sain_et_malforme(self):
        self.assertTrue(h.validate_bridge_payload(self._payload())["ok"])
        self.assertTrue(h.validate_bridge_payload(
            json.dumps(self._payload()))["ok"])
        for bad in (None, 42, "pas du json", [], {"format": "autre"},
                    {"format": "imperium-pont/1", "decisions": [42]},
                    {"format": "imperium-pont/1", "decisions": "x"},
                    {"format": "imperium-pont/1",
                     "notes": [{"title": {"imbriqué": 1}}]},
                    {"format": "imperium-pont/1", "hash": "zz"}):
            self.assertFalse(h.validate_bridge_payload(bad)["ok"], msg=repr(bad))

    def test_signature_pont(self):
        import hmac as hmac_mod
        payload = {"format": "imperium-pont/1", "notes": []}
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        payload["hash"] = hashlib.sha256(canonical.encode()).hexdigest()
        payload["signature"] = hmac_mod.new(
            b"cle-pont", canonical.encode(), hashlib.sha256).hexdigest()
        self.assertTrue(h.verify_bridge_signature(payload, "cle-pont"))
        self.assertFalse(h.verify_bridge_signature(payload, "autre"))
        payload["notes"].append({"title": "injection"})
        self.assertFalse(h.verify_bridge_signature(payload, "cle-pont"))
        self.assertFalse(h.verify_bridge_signature("garbage", "cle-pont"))


class TlsTests(unittest.TestCase):
    def test_generation_et_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp:
            cert = os.path.join(tmp, "cert.pem")
            key = os.path.join(tmp, "key.pem")
            result = h.generate_self_signed_cert(cert, key)
            self.assertEqual(result["algorithm"], "ECDSA P-256")
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(os.stat(key).st_mode), 0o600)
            report = h.tls_diagnostic(
                cert, key, hostnames=["localhost", "127.0.0.1", "::1"])
            self.assertTrue(report["ok"], report)
            self.assertTrue(report["handshake_ok"])
            self.assertTrue(report["self_signed"])
            self.assertIn("localhost", report["san"])
            self.assertGreater(report["days_left"], 800)
            with self.assertRaises(h.HardeningError):
                h.generate_self_signed_cert(cert, key)  # pas d'écrasement
            # Nom non couvert : avertissement explicite.
            report2 = h.tls_diagnostic(cert, key,
                                       hostnames=["autre.local"])
            self.assertTrue(any("autre.local" in w
                                for w in report2["warnings"]))

    def test_diagnostic_erreurs_propres(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(h.tls_diagnostic(
                os.path.join(tmp, "absent.pem"))["ok"])
            cert = os.path.join(tmp, "cert.pem")
            key = os.path.join(tmp, "key.pem")
            Path(cert).write_text("pas un certificat")
            Path(key).write_text("pas une clé")
            report = h.tls_diagnostic(cert, key)
            self.assertFalse(report["ok"])
            self.assertTrue(report["errors"])
            # Paire dépareillée : certificat A + clé B.
            cert_b, key_b = tmp + "/cb.pem", tmp + "/kb.pem"
            h.generate_self_signed_cert(cert, key, force=True)
            h.generate_self_signed_cert(cert_b, key_b)
            report = h.tls_diagnostic(cert, key_b)
            self.assertFalse(report["ok"])
            self.assertFalse(report["handshake_ok"])

    def test_instructions_et_openssl(self):
        text = h.https_setup_instructions()
        self.assertIn("--make-cert", text)
        self.assertIn("--check-tls", text)
        self.assertIn("auto-signé", text)
        info = h.openssl_available()
        self.assertIn("available", info)
        with self.assertRaises(h.HardeningError):
            h.generate_self_signed_cert("/tmp/x.pem", "/tmp/y.pem",
                                        hostnames=["nom invalide!"])
        with self.assertRaises(h.HardeningError):
            h.generate_self_signed_cert("/tmp/x.pem", "/tmp/y.pem", days=0)


class RecoveryTests(unittest.TestCase):
    def test_ecriture_atomique_et_orphelins(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "etat.json"
            h.atomic_write_text(target, "v1")
            h.atomic_write_text(target, "v2")
            self.assertEqual(target.read_text(), "v2")
            # Temporaire orphelin ancien + récent + fichier normal.
            orphan = Path(tmp) / "etat.json.imperium-tmp-abc123"
            orphan.write_text("crash")
            old = time.time() - 7200
            os.utime(orphan, (old, old))
            recent = Path(tmp) / "etat.json.imperium-tmp-def456"
            recent.write_text("en cours")
            normal = Path(tmp) / "a-garder.txt"
            normal.write_text("précieux")
            report = h.recover_orphan_temps(tmp, max_age_seconds=3600)
            self.assertEqual(report["removed"], [orphan.name])
            self.assertTrue(recent.exists() and normal.exists())
            dry = h.recover_orphan_temps(tmp, max_age_seconds=0,
                                         dry_run=True)
            self.assertEqual(dry["removed"], [recent.name])
            self.assertTrue(recent.exists())  # dry-run : rien supprimé

    def test_json_repli_et_quarantaine(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            h.write_json_atomic(path, {"version": 1})
            h.write_json_atomic(path, {"version": 2})
            value, report = h.read_json_recover(path)
            self.assertEqual(value, {"version": 2})
            self.assertEqual(report["source"], "principal")
            path.write_text("{corrompu par un crash")
            value, report = h.read_json_recover(path, quarantine=True)
            self.assertEqual(value, {"version": 1})  # repli .bak
            self.assertEqual(report["source"], "sauvegarde")
            self.assertTrue(Path(report["quarantined"]).exists())
            value, _ = h.read_json_recover(Path(tmp) / "absent.json")
            self.assertIsNone(value)

    def test_sqlite_diagnostic_et_verrou(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.db")
            conn = sqlite3.connect(path)
            conn.execute("CREATE TABLE t (x)")
            conn.commit()
            diag = h.sqlite_diagnostic(path)
            self.assertTrue(diag["exists"])
            self.assertEqual(diag["quick_check"], "ok")
            self.assertFalse(h.sqlite_diagnostic(
                os.path.join(tmp, "absente.db"))["exists"])
            Path(tmp, "corrompue.db").write_bytes(b"pas sqlite" * 100)
            diag = h.sqlite_diagnostic(os.path.join(tmp, "corrompue.db"))
            self.assertTrue(diag["errors"] or diag["quick_check"] != "ok")
            # Base verrouillée : réessais bornés puis succès après libération.
            conn.execute("BEGIN EXCLUSIVE")
            conn.execute("INSERT INTO t VALUES (1)")
            other = sqlite3.connect(path, timeout=0)
            released = []

            def write():
                other.execute("INSERT INTO t VALUES (2)")
                other.commit()
                return "écrit"

            def sleep_and_release(_delay):
                if not released:
                    released.append(True)
                    conn.commit()

            result = h.run_with_sqlite_lock_retry(
                write, attempts=5, base_delay=0.01,
                sleep=sleep_and_release)
            self.assertEqual(result, "écrit")
            # Erreur non-verrou : pas de réessai, remonte telle quelle.
            with self.assertRaises(sqlite3.OperationalError):
                h.run_with_sqlite_lock_retry(
                    lambda: other.execute("SELECT * FROM absente"),
                    attempts=3, sleep=lambda d: None)
            other.close()
            conn.close()


class RateLimiterTests(unittest.TestCase):
    def test_fenetre_et_bornes(self):
        limiter = h.RateLimiter(limit=3, window_seconds=60, max_keys=5)
        for _ in range(3):
            self.assertTrue(limiter.allow("ip1", now=1000.0)[0])
        allowed, retry = limiter.allow("ip1", now=1000.0)
        self.assertFalse(allowed)
        self.assertGreater(retry, 0)
        self.assertTrue(limiter.allow("ip1", now=1061.0)[0])
        self.assertTrue(limiter.allow("ip2", now=1000.0)[0])
        for i in range(20):
            limiter.allow(f"cle-{i}", now=1000.0)
        self.assertLessEqual(len(limiter), 5)  # mémoire bornée
        limiter.reset()
        self.assertEqual(len(limiter), 0)


class AssistantRobustnessTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = self._tmpdir.name
        self.db = Database(os.path.join(self.tmp, "t.db"))
        identity = IdentityService(self.db)
        self.emperor = identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")

    def _service(self, payload):
        return AssistantService(
            self.db, transport=lambda u, p, t: payload,
            probe_transport=lambda u, t: payload)

    def test_reponses_malformees_sans_crash_cause_reelle(self):
        for payload in (["liste"], "texte", 42, None,
                        {"message": {"content": 123}},
                        {"message": "x"}, {"message": {}},
                        {"error": "modèle absent"}):
            service = self._service(payload)
            with self.assertRaises(AssistantError, msg=repr(payload)):
                service.complete("salut")
            # ask() : repli système + cause technique, jamais un crash.
            result = service.ask(self.emperor, "état du système")
            self.assertEqual(result["source"], "systeme")
            self.assertTrue(result["error_detail"], msg=repr(payload))
            self.assertIn("Cause technique", result["reply"])
            # probe() : jamais d'exception.
            probe = service.probe()
            self.assertIn("reachable", probe)

    def test_extract_content(self):
        self.assertEqual(extract_ollama_content(
            {"message": {"content": " bonjour "}}), "bonjour")
        for bad in (None, [], {"message": None},
                    {"message": {"content": ["x"]}}):
            with self.assertRaises(AssistantError):
                extract_ollama_content(bad)

    def test_bornes_complete_et_ask(self):
        service = self._service({"message": {"content": "ok"}})
        self.assertEqual(service.complete("salut"), "ok")
        for kwargs in ({"prompt": ""}, {"prompt": "x" * 60001},
                       {"prompt": "ok", "images": ["a"] * 5},
                       {"prompt": "ok", "images": [123]},
                       {"prompt": "ok", "timeout": "lent"}):
            with self.assertRaises(AssistantError, msg=repr(kwargs)[:60]):
                service.complete(**kwargs)
        with self.assertRaises(AssistantError):
            service.ask(self.emperor, 42)
        with self.assertRaises(AssistantError):
            service.ask(self.emperor, "x" * 2001)
        self.assertEqual(len(service.history(self.emperor, limit=10 ** 9)),
                         len(service.history(self.emperor, limit=500)))

    def test_describe_error_types(self):
        import urllib.error
        for exc in (TimeoutError("timed out"),
                    urllib.error.URLError("refusé"),
                    ValueError("cause précise"),
                    AssistantError("cause assistant"),
                    RuntimeError("boom")):
            self.assertTrue(describe_ollama_error(exc))


class FakeOllamaServerTests(unittest.TestCase):
    """Vrai serveur HTTP local renvoyant des réponses malformées/lentes :
    le chemin urllib réel est exercé, bornes et causes vérifiées."""

    def _serve_once(self, raw_response: bytes, delay=0.0):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]

        def run():
            try:
                conn, _ = listener.accept()
                conn.recv(65536)
                if delay:
                    time.sleep(delay)
                conn.sendall(raw_response)
                conn.close()
            except OSError:
                pass
            finally:
                listener.close()

        threading.Thread(target=run, daemon=True).start()
        return f"http://127.0.0.1:{port}/api/chat"

    def test_http_garbage_et_json_invalide(self):
        for raw in (b"PAS DU HTTP\r\n\r\n",
                    b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\n{bad!",
                    b"HTTP/1.1 500 Erreur\r\nContent-Length: 24\r\n\r\n"
                    b'{"error": "VRAM pleine"}'):
            url = self._serve_once(raw)
            with self.assertRaises(Exception) as ctx:
                AssistantService._http_post_json(url, {}, timeout=5)
            self.assertTrue(describe_ollama_error(ctx.exception))

    def test_http_reponse_geante_bornee(self):
        body = b'{"message":{"content":"' + b"x" * 6_000_000 + b'"}}'
        raw = (b"HTTP/1.1 200 OK\r\nContent-Length: "
               + str(len(body)).encode() + b"\r\n\r\n" + body)
        url = self._serve_once(raw)
        with self.assertRaises(ValueError) as ctx:
            AssistantService._http_post_json(url, {}, timeout=10)
        self.assertTrue("volumineuse" in str(ctx.exception)
                        or "interrompue" in str(ctx.exception),
                        str(ctx.exception))

    def test_http_lent_timeout(self):
        url = self._serve_once(
            b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}",
            delay=2.0)
        started = time.monotonic()
        with self.assertRaises(Exception) as ctx:
            AssistantService._http_post_json(url, {}, timeout=0.3)
        self.assertLess(time.monotonic() - started, 1.8)
        self.assertIn("Délai", describe_ollama_error(ctx.exception))

    def test_flux_ndjson_malforme(self):
        lines = [
            b'{"message":{"content":"Bon"},"done":false}',
            b'pas du json',
            b'["liste"]',
            b'{"message":{"content":123}}',
            b'{"message":"x"}',
            b'{"message":{"content":"jour"},"done":true}',
        ]
        body = b"\n".join(lines) + b"\n"
        raw = (b"HTTP/1.1 200 OK\r\nContent-Length: "
               + str(len(body)).encode() + b"\r\n\r\n" + body)
        url = self._serve_once(raw)
        fragments = list(AssistantService._http_post_stream(
            url, {}, timeout=5))
        self.assertEqual("".join(fragments), "Bonjour")


class FuzzDeterministeTests(unittest.TestCase):
    """Plusieurs milliers de cas, graine fixe, 0 crash non géré :
    seules les exceptions déclarées (ValueError/HardeningError/
    AssistantError) ou des retours bornés sont acceptés."""

    def test_fuzz_parseurs_securite(self):
        rng = random.Random(SEED)
        alphabet = "abcXYZ019$./-_+=!@# éè\x00\x1f"
        cases = 0
        for _ in range(1500):
            text = "".join(rng.choice(alphabet)
                           for _ in range(rng.randrange(0, 80)))
            value = rng.choice([text, None, 42, 3.5, b"bytes", ["x"], {}])
            self.assertIn(sec.verify_password(value, text), (True, False))
            self.assertIn(sec.verify_password("motdepasse-long", value),
                          (True, False))
            self.assertIn(sec.verify_totp(value, text), (True, False))
            self.assertIn(sec.tokens_match(value, text), (True, False))
            self.assertEqual(len(sec.hash_token(value)), 64)
            self.assertEqual(len(sec.hash_recovery_code(value)), 64)
            try:
                sec.validate_username(value)
            except ValueError:
                pass
            try:
                sec.totp_code(value)
            except ValueError:
                pass
            self.assertIsNone(sec.vault_unlock_keys(
                value, text, text, rng.choice([-1, 0, 10 ** 12, "x", None])))
            self.assertIsNone(sec.vault_decrypt(
                (b"k" * 32, b"m" * 32), text, text, text))
            cases += 1
        self.assertEqual(cases, 1500)

    def test_fuzz_url_et_modele(self):
        rng = random.Random(SEED + 1)
        fragments = ["http://", "https://", "ftp://", "127.0.0.1", "localhost",
                     "exemple.com", "169.254.169.254", "10.0.0.5", ":11434",
                     ":99999", ":abc", "/api", "@", "user:pass@", "#frag",
                     ".local", " ", "\x00", "..", "qwen2.5:7b", "a/b", ""]
        for _ in range(800):
            candidate = "".join(rng.choice(fragments)
                                for _ in range(rng.randrange(1, 6)))
            try:
                url = h.validate_ollama_url(candidate)
                self.assertTrue(url.startswith(("http://", "https://")))
            except h.HardeningError:
                pass
            try:
                h.validate_model_name(candidate)
            except h.HardeningError:
                pass

    def test_fuzz_manifeste_et_pont(self):
        rng = random.Random(SEED + 2)
        manifest = h.sign_update_package(GOOD_ZIP, "5.5.0", KEY)
        refused = accepted = 0
        for _ in range(800):
            mutated = dict(manifest)
            field = rng.choice(list(manifest) + ["extra"])
            mutated[field] = rng.choice(
                [None, 0, -1, "x", "5.5.0", "0" * 64, [], {},
                 manifest.get(field), 10 ** 18])
            try:
                h.verify_update_package(GOOD_ZIP, mutated, KEY)
                accepted += 1
            except h.HardeningError:
                refused += 1
            payload = rng.choice([
                None, 42, "x", [], {"format": "imperium-pont/1"},
                {"format": "imperium-pont/1",
                 "decisions": [rng.choice([42, {}, {"t": "x" * 300000}])]},
                {"format": rng.choice([None, 1, "imperium-pont/1"])}])
            report = h.validate_bridge_payload(payload)
            self.assertIn(report["ok"], (True, False))
            self.assertIn(h.verify_bridge_signature(payload, KEY),
                          (True, False))
        # Seules les mutations neutres (champ extra, valeur identique)
        # peuvent passer ; l'immense majorité est refusée.
        self.assertGreater(refused, 600)
        self.assertLess(accepted, 200)

    def test_fuzz_zip_mutations(self):
        rng = random.Random(SEED + 3)
        for _ in range(400):
            data = bytearray(GOOD_ZIP)
            for _ in range(rng.randrange(1, 12)):
                if data:
                    data[rng.randrange(len(data))] = rng.randrange(256)
            try:
                report = h.inspect_zip_package(bytes(data))
                self.assertGreaterEqual(report["entries"], 0)
            except h.HardeningError:
                pass

    def test_fuzz_reponses_assistant(self):
        rng = random.Random(SEED + 4)
        atoms = [None, 0, "texte", [], {}, True, 3.5]
        for _ in range(400):
            payload = rng.choice(atoms + [
                {"message": rng.choice(atoms)},
                {"message": {"content": rng.choice(atoms)}},
                {"error": rng.choice(atoms)},
                {"models": rng.choice(atoms)}])
            try:
                content = extract_ollama_content(payload)
                self.assertIsInstance(content, str)
            except AssistantError:
                pass
            self.assertTrue(describe_ollama_error(
                rng.choice([ValueError("x"), RuntimeError(),
                            TimeoutError()])))


class ChargeBorneeTests(unittest.TestCase):
    """Charge locale bornée, seuils larges (pas de flakiness) ;
    les mesures sont imprimées pour le rapport."""

    def test_charge_rate_limiter(self):
        limiter = h.RateLimiter(limit=10 ** 9, window_seconds=60)
        errors = []

        def worker(n):
            try:
                for i in range(4000):
                    limiter.allow(f"ip-{n}-{i % 50}")
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        started = time.monotonic()
        threads = [threading.Thread(target=worker, args=(n,))
                   for n in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        elapsed = time.monotonic() - started
        print(f"\n[charge] rate-limiter 8×4000 : {elapsed:.2f} s "
              f"({32000 / max(elapsed, 0.001):.0f} ops/s)")
        self.assertEqual(errors, [])
        self.assertLess(elapsed, 20)

    def test_charge_signature_et_jetons(self):
        manifest = h.sign_update_package(GOOD_ZIP, "5.5.0", KEY)
        started = time.monotonic()
        for _ in range(2000):
            h.verify_update_package(GOOD_ZIP, manifest, KEY)
        elapsed = time.monotonic() - started
        print(f"[charge] vérification signature ×2000 : {elapsed:.2f} s")
        self.assertLess(elapsed, 20)
        started = time.monotonic()
        for i in range(20000):
            sec.hash_token(f"jeton-{i}")
        elapsed = time.monotonic() - started
        print(f"[charge] hash_token ×20000 : {elapsed:.2f} s")
        self.assertLess(elapsed, 20)

    def test_charge_ecritures_atomiques_et_assistant(self):
        with tempfile.TemporaryDirectory() as tmp:
            errors = []

            def writer(n):
                try:
                    for i in range(50):
                        h.atomic_write_text(
                            os.path.join(tmp, f"f-{n}-{i}.txt"), "x" * 100)
                except Exception as exc:  # pragma: no cover
                    errors.append(exc)

            started = time.monotonic()
            threads = [threading.Thread(target=writer, args=(n,))
                       for n in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            elapsed = time.monotonic() - started
            print(f"[charge] écritures atomiques 8×50 : {elapsed:.2f} s")
            self.assertEqual(errors, [])
            self.assertEqual(len(list(Path(tmp).glob("f-*.txt"))), 400)
            self.assertEqual(list(Path(tmp).glob("*.imperium-tmp-*")), [])

            db = Database(os.path.join(tmp, "t.db"))
            service = AssistantService(
                db, transport=lambda u, p, t:
                {"message": {"content": "réponse"}})
            results = []

            def asker():
                try:
                    for _ in range(50):
                        results.append(service.complete("question"))
                except Exception as exc:  # pragma: no cover
                    errors.append(exc)

            started = time.monotonic()
            threads = [threading.Thread(target=asker) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            elapsed = time.monotonic() - started
            print(f"[charge] assistant complete 8×50 (faux transport) : "
                  f"{elapsed:.2f} s")
            self.assertEqual(errors, [])
            self.assertEqual(results, ["réponse"] * 400)


class MainCliTests(unittest.TestCase):
    def _run(self, *args, cwd):
        env = dict(os.environ)
        env["PYTHONPATH"] = os.path.join(
            os.path.dirname(__file__), "..", "src")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run(
            [sys.executable, "-m", "imperium_os", *args],
            capture_output=True, text=True, cwd=cwd, env=env, timeout=60)

    def test_make_cert_puis_check_tls(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self._run("--make-cert", tmp, cwd=tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("auto-signé", result.stdout)
            cert = os.path.join(tmp, "imperium-cert.pem")
            key = os.path.join(tmp, "imperium-key.pem")
            self.assertTrue(os.path.isfile(cert) and os.path.isfile(key))
            result = self._run("--check-tls", "--cert", cert,
                               "--key", key, cwd=tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("sain", result.stdout)
            # Deuxième génération sans --force : refus propre.
            result = self._run("--make-cert", tmp, cwd=tmp)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)

    def test_erreurs_propres(self):
        with tempfile.TemporaryDirectory() as tmp:
            for args in (("--port", "99999"), ("--port", "abc"),
                         ("--cert", "x.pem"),
                         ("--check-tls",),
                         ("--check-tls", "--cert", "absent.pem",
                          "--key", "absente.pem"),
                         ("--cert", "absent.pem", "--key", "absente.pem")):
                result = self._run(*args, cwd=tmp)
                self.assertNotEqual(result.returncode, 0, args)
                self.assertNotIn("Traceback", result.stderr, args)


if __name__ == "__main__":
    unittest.main()
