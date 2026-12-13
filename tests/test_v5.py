"""Tests V5 : objectifs, maintenance, calendrier, automatisations,
statistiques/exports, FTS5, intégrité/auto-réparation, focus, webhooks,
migration v3.0 (schéma v5) → V5 (schéma v6) sans perte."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os.db import Database
from imperium_os.empire50 import V5Error, V5Service
from imperium_os.identity import IdentityService


class V5Base(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = self._tmpdir.name
        self.db = Database(os.path.join(self.tmp, "t.db"))
        self.identity = IdentityService(self.db)
        self.user = self.identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.v5 = V5Service(self.db)


class TestGoals(V5Base):
    def test_progression_calculee(self):
        gid = self.v5.create_goal(self.user, "Lancer la V5", project="IMPERIUM OS")
        s1 = self.v5.add_goal_step(self.user, gid, "Coder")
        self.v5.add_goal_step(self.user, gid, "Tester")
        self.v5.toggle_goal_step(self.user, s1)
        goal = self.v5.list_goals()[0]
        self.assertEqual(goal["progress"], 50)
        self.assertEqual(goal["steps_done"], 1)

    def test_validation(self):
        with self.assertRaises(V5Error):
            self.v5.create_goal(self.user, "  ")
        with self.assertRaises(V5Error):
            self.v5.create_goal(self.user, "X", target_date="demain")
        with self.assertRaises(V5Error):
            self.v5.update_goal(self.user, 999, status="EN COURS")


class TestMaintenance(V5Base):
    def test_cycle_complet_preventif(self):
        eid = self.v5.create_equipment(
            self.user, "Convoyeur DM12-1", code="DM12-1", interval_days=90,
            next_service="2020-01-01")
        kpis = self.v5.maintenance_kpis()
        self.assertEqual(kpis["en_retard"], 1)
        iid = self.v5.create_intervention(self.user, eid, "Graissage complet")
        self.v5.complete_intervention(self.user, iid, duration_min=45)
        eq = self.v5.list_equipment()[0]
        self.assertGreater(eq["next_service"], "2020-01-01")
        self.assertTrue(eq["last_service"])
        self.assertEqual(self.v5.maintenance_kpis()["minutes_total"], 45)
        self.assertEqual(self.v5.maintenance_kpis()["en_retard"], 0)

    def test_registre_vide_honnete(self):
        self.assertEqual(self.v5.list_equipment(), [])
        with self.assertRaises(V5Error):
            self.v5.create_intervention(self.user, 42, "Fantôme")


class TestCalendar(V5Base):
    def test_evenement_et_ics(self):
        self.v5.create_event(self.user, "Soutenance BTS; ne pas oublier",
                             "2026-12-20 09:00", "2026-12-20 10:00",
                             kind="Échéance")
        ics = self.v5.export_ics()
        self.assertIn("BEGIN:VCALENDAR", ics)
        self.assertIn("Soutenance BTS\\; ne pas oublier", ics)
        self.assertIn("DTSTART:20261220T090000", ics)
        weeks = self.v5.calendar_month(2026, 12)
        flat = [d for w in weeks for d in w]
        day = [d for d in flat if d["date"] == "2026-12-20"][0]
        self.assertEqual(len(day["items"]), 1)

    def test_dates_invalides(self):
        with self.assertRaises(V5Error):
            self.v5.create_event(self.user, "X", "nimporte quoi")
        with self.assertRaises(V5Error):
            self.v5.create_event(self.user, "X", "2026-12-20 10:00",
                                 "2026-12-20 09:00")


class TestAutomations(V5Base):
    def test_alerte_sans_doublon(self):
        eid = self.v5.create_equipment(self.user, "DA700",
                                       next_service="2020-06-01")
        self.v5.create_automation(self.user, "Relance maintenance",
                                  "maintenance_due", "notification")
        first = self.v5.run_automations(self.user)
        second = self.v5.run_automations(self.user)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])  # anti-doublon le même jour
        notifs = self.db.query("SELECT * FROM notifications")
        self.assertEqual(len(notifs), 1)

    def test_regle_invalide(self):
        with self.assertRaises(V5Error):
            self.v5.create_automation(self.user, "X", "inconnu", "notification")


class TestStatsSearchQuality(V5Base):
    def test_stats_et_csv(self):
        self.v5.create_goal(self.user, "Objectif test")
        stats = self.v5.statistics()
        self.assertEqual(stats["goals"], 1)
        csv_text = self.v5.export_csv("objectifs")
        self.assertIn("Objectif test", csv_text)
        with self.assertRaises(V5Error):
            self.v5.export_csv("mot_de_passe")

    def test_fts5_accents(self):
        self.db.execute(
            "INSERT INTO documents(title, category, status, content,"
            " created_at, updated_at) VALUES (?, ?, 'VALIDÉ', ?,"
            " '2026-12-13', '2026-12-13')",
            ("Constitution impériale", "02-constitution",
             "La souveraineté de l'Empereur est établie."))
        count = self.v5.rebuild_search_index(self.user)
        self.assertGreaterEqual(count, 1)
        results = self.v5.search_fulltext("souverainete")  # sans accent
        self.assertTrue(any("Constitution" in r["title"] for r in results))

    def test_integrite_et_reparation(self):
        report = self.v5.integrity_report()
        self.assertTrue(report["ok"], report)
        result = self.v5.auto_repair(self.user)
        self.assertTrue(result["after"]["ok"])
        self.assertTrue(self.v5.quality_log())

    def test_focus(self):
        self.v5.record_focus(self.user, 25, "Code V5")
        stats = self.v5.focus_stats(self.user)
        self.assertEqual(stats["minutes_total"], 25)
        with self.assertRaises(V5Error):
            self.v5.record_focus(self.user, 0)


class TestWebhooks(V5Base):
    def test_creation_et_echec_honnete(self):
        wid, secret = self.v5.create_webhook(
            self.user, "Test local", "http://127.0.0.1:9/hook")
        self.assertEqual(len(secret), 64)
        status = self.v5.send_webhook_test(self.user, wid)
        self.assertTrue(status.startswith("Échec") or status.startswith("HTTP"))
        with self.assertRaises(V5Error):
            self.v5.create_webhook(self.user, "X", "pas-une-url")


class TestMigration(unittest.TestCase):
    def test_v5_vers_v6_sans_perte(self):
        tmpdir = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "t.db")
        db = Database(path)
        identity = IdentityService(db)
        identity.create_emperor("empereur", "Sa Majesté",
                                "motdepasse-tres-long-1")
        db.execute("PRAGMA user_version = 5")
        db2 = Database(path)  # réouverture = migration v6
        self.assertEqual(db2.schema_version(), 11)
        users = db2.query("SELECT username FROM users")
        self.assertEqual(users[0]["username"], "empereur")
        v5 = V5Service(db2)
        self.assertTrue(v5.integrity_report()["ok"])


if __name__ == "__main__":
    unittest.main()


class StreamingV5Tests(unittest.TestCase):
    def _setup(self, stream_transport):
        from imperium_os.assistant import AssistantService
        db = Database(":memory:")
        identity = IdentityService(db)
        emp = identity.create_emperor("empereur", "Sa Majesté",
                                      "MotDePasse-Imperial!2026")
        return db, AssistantService(db, stream_transport=stream_transport), emp

    def test_flux_fragments_puis_done(self):
        def fake_stream(url, payload, timeout):
            self.assertTrue(payload["stream"])
            yield "Bien reçu, "
            yield "Votre Majesté."
        db, assistant, emp = self._setup(fake_stream)
        events = list(assistant.ask_stream(emp, "Bonjour 7874"))
        self.assertEqual([e["type"] for e in events],
                         ["delta", "delta", "done"])
        self.assertEqual(events[-1]["reply"], "Bien reçu, Votre Majesté.")
        self.assertEqual(events[-1]["source"], "ollama")
        history = assistant.history(emp)
        self.assertEqual(history[-1]["content"], "Bien reçu, Votre Majesté.")

    def test_flux_echec_repli_etiquete(self):
        def broken(url, payload, timeout):
            raise ConnectionRefusedError("refusé")
            yield  # pragma: no cover
        db, assistant, emp = self._setup(broken)
        events = list(assistant.ask_stream(emp, "Bonjour"))
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["source"], "systeme")
        self.assertIn("sans IA", events[-1]["reply"])
