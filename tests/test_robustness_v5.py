"""Robustesse V5 : sauvegarde/restauration, concurrence, entrées limites,
webhooks UI service, LIKE littéral, scrutin normalisé, import sans symlink."""
import os
import stat
import tempfile
import threading
import unittest
from pathlib import Path

from imperium_os.control import ControlService
from imperium_os.db import Database
from imperium_os.empire30 import V3Service
from imperium_os.empire50 import V5Error, V5Service
from imperium_os.identity import IdentityService
from imperium_os.modules import EmpireService


def _empire(db):
    identity = IdentityService(db)
    emp = identity.create_emperor("empereur", "Sa Majesté", "MotDePasse-Imperial!2026")
    return identity, emp


class BackupRestoreTests(unittest.TestCase):
    def test_sauvegarde_restauration_bout_en_bout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "imperium.db")
            db = Database(path)
            _, emp = _empire(db)
            v5 = V5Service(db)
            v5.create_goal(emp, "Objectif sauvegarde", project="IMPERIUM OS")
            data = db.export_bytes()
            self.assertGreater(len(data), 1000)
            restored_path = os.path.join(tmp, "restauree.db")
            Path(restored_path).write_bytes(data)
            restored = Database(restored_path)
            self.assertEqual(restored.schema_version(), 14)
            goals = V5Service(restored).list_goals()
            self.assertEqual([g["title"] for g in goals],
                             ["Objectif sauvegarde"])
            self.assertTrue(V5Service(restored).integrity_report()["ok"])

    def test_permissions_base_0600(self):
        if os.name != "posix":
            self.skipTest("POSIX uniquement")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "imperium.db")
            Database(path)
            mode = stat.S_IMODE(os.stat(path).st_mode)
            self.assertEqual(mode, 0o600)

    def test_purge_tentatives_anciennes(self):
        db = Database(":memory:")
        db.execute(
            "INSERT INTO login_attempts(username, ip, success, created_at)"
            " VALUES ('x', '', 0, datetime('now', '-90 days'))")
        db.execute(
            "INSERT INTO login_attempts(username, ip, success, created_at)"
            " VALUES ('x', '', 0, datetime('now'))")
        db.initialize()
        row = db.query_one("SELECT COUNT(*) AS n FROM login_attempts")
        self.assertEqual(row["n"], 1)


class ConcurrencyTests(unittest.TestCase):
    def test_ecritures_concurrentes(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(os.path.join(tmp, "imperium.db"))
            _, emp = _empire(db)
            errors = []

            def worker(n):
                try:
                    v5 = V5Service(db)
                    for i in range(10):
                        v5.create_goal(emp, f"Objectif {n}-{i}")
                except Exception as exc:  # pragma: no cover
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(n,))
                       for n in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(errors, [])
            self.assertEqual(len(V5Service(db).list_goals()), 60)


class InputLimitsTests(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        _, self.emp = _empire(self.db)
        self.v5 = V5Service(self.db)

    def test_entrees_geantes_bornees(self):
        goal_id = self.v5.create_goal(self.emp, "x" * 5000)
        goal = [g for g in self.v5.list_goals() if g["id"] == goal_id][0]
        self.assertLessEqual(len(goal["title"]), 200)

    def test_like_litteral_pas_joker(self):
        modules = EmpireService(self.db)
        modules.create_decision(self.emp, "Remise 100% accordée",
                                "2026-12-13", "Corps", "VALIDÉ", "7874")
        modules.create_decision(self.emp, "Autre décision",
                                "2026-12-13", "Corps", "VALIDÉ", "7874")
        results = modules.search(self.emp, "100%")
        titles = [d["title"] for d in results["decisions"]]
        self.assertEqual(titles, ["Remise 100% accordée"])
        # % seul ne doit pas tout ramener.
        results = modules.search(self.emp, "%%")
        self.assertEqual(results["decisions"], [])

    def test_scrutin_cloture_normalisee(self):
        control = ControlService(self.db, EmpireService(self.db))
        poll = control.create_poll(
            self.emp, "Question ?", "", ["Oui", "Non"],
            closes_at="2999-12-31T23:59")
        self.assertTrue(poll["poll"]["closes_at"].endswith("+00:00"))
        option = poll["options"][0]["id"]
        control.vote(self.emp, poll["poll"]["id"], option)

    def test_import_dossier_sans_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "dehors.md"
            outside.write_text("# Secret hors dossier", encoding="utf-8")
            folder = Path(tmp) / "import"
            folder.mkdir()
            (folder / "dedans.md").write_text("# Dedans", encoding="utf-8")
            try:
                os.symlink(outside, folder / "lien.md")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks indisponibles")
            report = V3Service(self.db, EmpireService(self.db)).import_folder(self.emp, str(folder))
            self.assertEqual(report["imported"], 1)


class WebhookUiServiceTests(unittest.TestCase):
    def test_cycle_webhook(self):
        db = Database(":memory:")
        _, emp = _empire(db)
        v5 = V5Service(db)
        wid, secret = v5.create_webhook(emp, "Signal", "http://127.0.0.1:9/x")
        self.assertEqual(len(secret), 64)
        self.assertFalse(v5.toggle_webhook(emp, wid))
        with self.assertRaises(V5Error):
            v5.send_webhook_test(emp, wid)
        self.assertTrue(v5.toggle_webhook(emp, wid))
        status = v5.send_webhook_test(emp, wid)  # port fermé : échec honnête
        self.assertTrue(status.startswith("Échec"))
        v5.delete_webhook(emp, wid)
        self.assertEqual(v5.list_webhooks(), [])


if __name__ == "__main__":
    unittest.main()


class AuditBoucle4Tests(unittest.TestCase):
    def test_restauration_corrompue_refusee_base_intacte(self):
        from imperium_os.web import Application
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "imperium.db")
            db = Database(path)
            _, emp = _empire(db)
            V5Service(db).create_goal(emp, "Objectif survivant")
            Path(tmp, "imperium.db.restore-pending").write_bytes(
                b"ceci n'est pas une base sqlite")
            app = Application(path)
            goals = app.v5.list_goals()
            self.assertEqual([g["title"] for g in goals],
                             ["Objectif survivant"])
            refused = list(Path(tmp).glob("restauration-refusee-*.db"))
            self.assertEqual(len(refused), 1)

    def test_pont_payload_malforme_refuse_en_bloc(self):
        import hashlib
        import hmac as hmac_mod
        import json as json_mod
        db = Database(":memory:")
        _, emp = _empire(db)
        v3 = V3Service(db, EmpireService(db))
        payload = {"format": "imperium-pont/1",
                   "decisions": [{"title": "Valide", "body": "x"}, 42]}
        canonical = json_mod.dumps(payload, ensure_ascii=False,
                                   sort_keys=True)
        payload["hash"] = hashlib.sha256(canonical.encode()).hexdigest()
        payload["signature"] = hmac_mod.new(
            v3.bridge_key(emp).encode(), canonical.encode(),
            hashlib.sha256).hexdigest()
        from imperium_os.empire30 import V3Error
        with self.assertRaises(V3Error):
            v3.bridge_import(emp, json_mod.dumps(payload))
        count = db.query_one("SELECT COUNT(*) AS n FROM decisions")
        self.assertEqual(count["n"], 0)  # rien importé à moitié

    def test_clean_types_inattendus(self):
        from imperium_os.modules import _clean
        self.assertEqual(_clean(42, 10), "42")
        self.assertEqual(_clean(None, 10), "")
