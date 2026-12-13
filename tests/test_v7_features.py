"""Tests V7 : ordonnanceur idempotent, règles avancées ET/OU,
rapports programmés archivés, centre des automatisations, historique
par utilisateur, quotas/disque, archivage froid vérifié, recherche
fédérée à facettes, migration additive et rollback.

Base temporaire hors data/, nettoyée après chaque test.
"""
import io
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
import zipfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import empire55, empire65  # noqa: E402
from imperium_os.db import Database, iso, utcnow  # noqa: E402
from imperium_os.empire70 import (  # noqa: E402
    PERMISSIONS_V7, V70Error, V70Service, build_scheduler, migrate_v9,
    next_report_date)
from imperium_os.identity import IdentityService  # noqa: E402
from imperium_os.scheduler import Scheduler, SchedulerError  # noqa: E402

NOW = "2026-12-13T08:00:00+00:00"
TODAY = datetime.now(timezone.utc).date().isoformat()


class V7Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="imperium-v7-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = Database(os.path.join(self.tmp, "t.db"))
        empire55.ensure_schema(self.db)
        empire65.ensure_schema(self.db)
        self.identity = IdentityService(self.db)
        self.empereur = self.identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.agent = self.identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.v70 = V70Service(self.db)

    def task(self, title, due="", status="À faire"):
        return self.db.execute(
            "INSERT INTO tasks(title, due_at, priority, status,"
            " created_at, created_by, updated_at)"
            " VALUES (?, ?, 'Normale', ?, ?, 'test', ?)",
            (title, due, status, NOW, NOW))

    def decision(self, title, status="PROPOSÉ"):
        return self.db.execute(
            "INSERT INTO decisions(title, decision_date, body, status,"
            " created_at, updated_at) VALUES (?, ?, 'Corps.', ?, ?, ?)",
            (title, TODAY, status, NOW, NOW))


class TestMigration(V7Base):
    def test_migrate_v9_idempotente_sans_perte_ni_version(self):
        before = self.db.schema_version()
        migrate_v9(self.db)
        migrate_v9(self.db)
        tables = {r[0] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("v70_scheduler_state", "v70_job_runs", "v70_rules",
                      "v70_rule_runs", "v70_report_schedules",
                      "v70_report_archives", "v70_quotas",
                      "v70_quota_alerts", "v70_cold_archives"):
            self.assertIn(table, tables)
        # Le schéma actuel est déjà v9 : la migration ne le touche pas.
        self.assertEqual(self.db.schema_version(), before)
        self.assertIsNotNone(self.identity.get_user(self.empereur.id))

    def test_migrate_v9_connexion_brute_et_rollback(self):
        raw = sqlite3.connect(os.path.join(self.tmp, "brute.db"))
        try:
            raw.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
            raw.commit()
            raw.execute("BEGIN")
            migrate_v9(raw)
            migrate_v9(raw)  # rejeu sans erreur
            raw.rollback()
            # Rollback : rien n'est resté (transaction non commitée).
            names = {r[0] for r in raw.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn("v70_rules", names)
            migrate_v9(raw)
            raw.commit()
            names = {r[0] for r in raw.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("v70_rules", names)
        finally:
            raw.close()

    def test_rollback_transaction_service(self):
        with self.assertRaises(RuntimeError):
            with self.db.transaction():
                self.v70.set_quota(self.empereur, "global", 2048)
                raise RuntimeError("annulation simulée")
        self.assertEqual(self.db.query(
            "SELECT scope FROM v70_quotas WHERE scope = 'global'"), [])

    def test_permissions_v7_par_role(self):
        self.assertIn("coldarchive.manage", PERMISSIONS_V7["EMPEREUR"])
        self.assertNotIn("coldarchive.manage",
                         PERMISSIONS_V7["ADMINISTRATEUR"])
        self.assertNotIn("scheduler.manage", PERMISSIONS_V7["AGENT"])
        self.assertNotIn("quotas.manage", PERMISSIONS_V7["AGENT"])
        self.assertIn("rules.advanced.manage", PERMISSIONS_V7["AGENT"])


class TestScheduler(V7Base):
    def test_idempotence_par_creneau_en_base(self):
        calls = []
        scheduler = Scheduler(self.db)
        scheduler.register_job(
            "job-test", 3600, lambda: calls.append(1) or "fait",
            slot_fn=lambda now: "2026-12-13")
        first = scheduler.run_once()
        second = scheduler.run_once()
        # Même un nouvel ordonnanceur (redémarrage) ne rejoue pas.
        scheduler2 = Scheduler(self.db)
        scheduler2.register_job(
            "job-test", 3600, lambda: calls.append(2) or "refait",
            slot_fn=lambda now: "2026-12-13")
        third = scheduler2.run_once()
        self.assertEqual(first[0]["status"], "termine")
        self.assertEqual(second[0]["status"], "ignore")
        self.assertEqual(third[0]["status"], "ignore")
        self.assertEqual(calls, [1])

    def test_echec_retentable_et_job_isole(self):
        attempts = {"n": 0}

        def flaky():
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise RuntimeError("panne simulée")
            return "réussi"

        scheduler = Scheduler(self.db)
        scheduler.register_job("fragile", 60, flaky,
                               slot_fn=lambda now: "slot-1")
        scheduler.register_job("stable", 60, lambda: "ok",
                               slot_fn=lambda now: "slot-1")
        results = {r["job"]: r["status"] for r in scheduler.run_once()}
        self.assertEqual(results, {"fragile": "echoue",
                                   "stable": "termine"})
        results = {r["job"]: r["status"] for r in scheduler.run_once()}
        self.assertEqual(results["fragile"], "termine")
        self.assertEqual(results["stable"], "ignore")

    def test_creneau_abandonne_recuperable(self):
        old = iso(utcnow() - timedelta(hours=2))
        self.db.execute(
            "INSERT INTO v70_job_runs(job_key, slot_key, status,"
            " started_at, owner_token) VALUES ('job-x', 's1',"
            " 'en_cours', ?, 'mort')", (old,))
        scheduler = Scheduler(self.db, stale_seconds=60)
        scheduler.register_job("job-x", 60, lambda: "repris",
                               slot_fn=lambda now: "s1")
        self.assertEqual(scheduler.run_once()[0]["status"], "termine")

    def test_fil_propre_arret_propre_double_demarrage_refuse(self):
        calls = []
        scheduler = Scheduler(self.db, tick_seconds=0.05)
        scheduler.register_job("rapide", 1,
                               lambda: calls.append(1) or "tick",
                               slot_fn=lambda now: now.strftime(
                                   "%Y-%m-%dT%H:%M:%S"))
        self.assertTrue(scheduler.start())
        self.assertFalse(scheduler.start())  # déjà démarré ici
        rival = Scheduler(self.db, tick_seconds=0.05)
        rival.register_job("rapide", 1, lambda: "rival")
        with self.assertRaises(SchedulerError):
            rival.start()  # battement frais d'un autre propriétaire
        deadline = time.time() + 5
        while not calls and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(calls)
        self.assertTrue(scheduler.stop(timeout=5))
        self.assertFalse(scheduler.status()["running"])
        # Après arrêt propre, un successeur peut démarrer.
        self.assertTrue(rival.start())
        self.assertTrue(rival.stop(timeout=5))

    def test_jobs_reels_recurrences_rappels_rapports(self):
        # Récurrence V6.5 due aujourd'hui + rapport programmé dû.
        v65 = empire65.V65Service(self.db)
        v65.create_rule(self.empereur, {
            "title": "Rapport quotidien", "target_kind": "rapport",
            "frequency": "quotidienne", "interval_n": 1,
            "start_date": TODAY, "priority": "Normale"})
        self.v70.create_report_schedule(
            self.empereur, "Synthèse du jour", next_run_on=TODAY)
        scheduler = build_scheduler(self.db)
        results = {r["job"]: r for r in scheduler.run_once()}
        for job in ("recurrences-v65", "rappels-v65",
                    "rapports-programmes", "regles-avancees",
                    "quotas-disque"):
            self.assertEqual(results[job]["status"], "termine",
                             results[job])
        tasks = self.db.query(
            "SELECT title FROM tasks WHERE title LIKE 'Rapport%'")
        self.assertEqual(len(tasks), 1)
        self.assertEqual(len(self.v70.list_report_archives(
            self.empereur)), 1)
        # Deuxième passage : tout est ignoré, aucun doublon créé.
        again = scheduler.run_once()
        self.assertTrue(all(r["status"] == "ignore" for r in again))
        self.assertEqual(len(self.db.query(
            "SELECT id FROM tasks WHERE title LIKE 'Rapport%'")), 1)
        self.assertEqual(len(self.v70.list_report_archives(
            self.empereur)), 1)


class TestRules(V7Base):
    def test_et_ou_groupes_et_negation(self):
        metrics = {"taches_ouvertes": 5, "taches_echues": 0,
                   "heure": 8}
        spec_et = {"logic": "all", "conditions": [
            {"field": "taches_ouvertes", "op": ">=", "value": 3},
            {"field": "heure", "op": "==", "value": 8}]}
        spec_ou = {"logic": "any", "conditions": [
            {"field": "taches_echues", "op": ">", "value": 0},
            {"field": "taches_ouvertes", "op": ">=", "value": 3}]}
        spec_groupe = {"logic": "all", "conditions": [
            {"field": "taches_echues", "op": ">", "value": 0,
             "negate": True}],
            "groups": [{"logic": "any", "conditions": [
                {"field": "heure", "op": "<", "value": 6},
                {"field": "taches_ouvertes", "op": ">", "value": 10}]}]}
        self.assertTrue(V70Service.evaluate_spec(spec_et, metrics))
        self.assertTrue(V70Service.evaluate_spec(spec_ou, metrics))
        self.assertFalse(V70Service.evaluate_spec(spec_groupe, metrics))
        with self.assertRaises(V70Error):
            V70Service.validate_rule_spec(
                {"logic": "all", "conditions": [
                    {"field": "champ_invente", "op": ">", "value": 1}]},
                [{"kind": "notification", "text": "x"}])
        with self.assertRaises(V70Error):
            V70Service.validate_rule_spec(
                spec_et, [{"kind": "eval", "text": "x"}])

    def test_declenchement_actions_journal_anti_doublon(self):
        self.task("En retard", "2020-01-01")
        # Action « tache » : permission tasks.manage requise (V7.5),
        # donc règle de l'EMPEREUR ici ; l'AGENT est refusé (pentest).
        self.v70.create_rule(
            self.empereur, "Alerte retards",
            {"logic": "all", "conditions": [
                {"field": "taches_echues", "op": ">=", "value": 1}]},
            [{"kind": "notification", "text": "Tâches échues !"},
             {"kind": "tache", "text": "Traiter les retards"}],
            cooldown_minutes=0)
        produced = self.v70.run_rules(self.empereur)
        self.assertEqual(len(produced), 1)
        notifs = self.db.query(
            "SELECT * FROM notifications WHERE user_id = ?"
            " AND kind = 'regle-v70'", (self.empereur.id,))
        self.assertEqual(len(notifs), 1)
        self.assertEqual(len(self.db.query(
            "SELECT id FROM tasks WHERE title = 'Traiter les retards'")),
            1)
        # Même jour, mêmes métriques : anti-doublon, rien de nouveau.
        self.assertEqual(self.v70.run_rules(self.empereur), [])
        self.assertEqual(len(self.db.query(
            "SELECT id FROM notifications WHERE kind = 'regle-v70'")), 1)
        runs = self.v70.rule_runs(self.empereur)
        self.assertTrue(any(r["matched"] for r in runs))

    def test_anti_boucle_profondeur_refroidissement_plafond(self):
        self.task("Ouverte")
        rule = self.v70.create_rule(
            self.agent, "Boucle interdite",
            {"logic": "all", "conditions": [
                {"field": "taches_ouvertes", "op": ">=", "value": 1}]},
            [{"kind": "note", "text": "Note de règle"}],
            cooldown_minutes=600, max_runs_per_day=1)
        with self.assertRaises(V70Error):
            self.v70.run_rules(self.agent, depth=1)
        self.assertEqual(len(self.v70.run_rules(self.agent)), 1)
        # Refroidissement actif : pas de second déclenchement.
        self.assertEqual(self.v70.run_rules(self.agent), [])
        self.assertEqual(
            self.v70.get_rule(self.agent, rule["id"])["fire_count"], 1)

    def test_propriete_des_regles(self):
        rule = self.v70.create_rule(
            self.agent, "Privée",
            {"logic": "all", "conditions": [
                {"field": "heure", "op": ">=", "value": 0}]},
            [{"kind": "journal", "text": "x"}])
        with self.assertRaises(V70Error):
            self.v70.get_rule(self.empereur, rule["id"])
        self.assertEqual(self.v70.list_rules(self.empereur), [])


class TestReports(V7Base):
    def test_rapport_manuel_texte_et_pdf_archives(self):
        text = self.v70.generate_report(self.agent, "synthese", "texte")
        archive = self.v70.get_report_archive(self.agent, text["id"])
        self.assertIn("Rapport impérial", archive["content"].decode())
        pdf = self.v70.generate_report(self.agent, "synthese", "pdf")
        content = self.v70.get_report_archive(
            self.agent, pdf["id"])["content"]
        self.assertTrue(content.startswith(b"%PDF-"))
        with self.assertRaises(V70Error):
            self.v70.generate_report(self.agent, "inconnu")
        # L'EMPEREUR peut relire l'archive d'un agent (supervision),
        # mais un autre agent ne le peut pas.
        self.assertEqual(
            self.v70.get_report_archive(self.empereur, text["id"])["id"],
            text["id"])

    def test_programme_idempotent_avance_et_retention(self):
        schedule = self.v70.create_report_schedule(
            self.agent, "Quotidien", frequency="quotidienne",
            next_run_on=TODAY, retention=1)
        result = self.v70.run_due_reports(self.empereur)
        self.assertEqual(len(result["created"]), 1)
        # Rejeu le même jour : plus rien de dû, aucun doublon.
        self.assertEqual(
            self.v70.run_due_reports(self.empereur)["created"], [])
        updated = self.v70.get_report_schedule(self.agent, schedule["id"])
        self.assertGreater(updated["next_run_on"], TODAY)
        # Lendemain simulé : nouvelle période, rétention = 1 archive.
        tomorrow = (datetime.now(timezone.utc).date()
                    + timedelta(days=1)).isoformat()
        self.db.execute(
            "UPDATE v70_report_schedules SET next_run_on = ?"
            " WHERE id = ?", (tomorrow, schedule["id"]))
        result = self.v70.run_due_reports(
            self.empereur, today=tomorrow)
        self.assertEqual(len(result["created"]), 1)
        self.assertEqual(len(self.v70.list_report_archives(self.agent)),
                         1)

    def test_next_report_date_mensuelle_bornee(self):
        self.assertEqual(
            next_report_date("mensuelle", "2026-01-31").isoformat(),
            "2026-02-28")
        self.assertEqual(
            next_report_date("hebdomadaire", "2026-12-13").isoformat(),
            "2026-12-20")


class TestCenterHistory(V7Base):
    def test_centre_unifie_sans_secret_webhook(self):
        self.db.execute(
            "INSERT INTO webhooks(name, url, event, secret, enabled,"
            " created_at, created_by) VALUES ('Hook',"
            " 'https://exemple.invalid/x', 'test', 'SECRET-A-NE-PAS-"
            "EXPOSER', 1, ?, 'test')", (NOW,))
        self.db.execute(
            "INSERT INTO v55_guardian_queue(guardian, title, status,"
            " created_at, updated_at) VALUES ('Gardien des Systèmes',"
            " 'Mission test', 'En file', ?, ?)", (NOW, NOW))
        center = self.v70.automation_center(self.empereur)
        self.assertEqual(center["webhooks"]["active"], 1)
        self.assertEqual(center["guardian_queue"]["pending"], 1)
        self.assertNotIn("SECRET-A-NE-PAS-EXPOSER", repr(center))
        self.assertNotIn("exemple.invalid", repr(center))
        agent_center = self.v70.automation_center(self.agent)
        self.assertEqual(agent_center["webhooks"]["items"], [])

    def test_historique_filtre_pagine_exporte(self):
        self.v70.generate_report(self.agent, "synthese", "texte")
        self.v70.generate_report(self.agent, "activite", "texte")
        history = self.v70.user_history(self.agent, event="v70.rapport")
        self.assertGreaterEqual(history["total"], 1)
        self.assertTrue(all("v70.rapport" in i["event"]
                            for i in history["items"]))
        page = self.v70.user_history(self.agent, limit=1, offset=0)
        self.assertEqual(len(page["items"]), 1)
        self.assertGreater(page["total"], 1)
        # Autrui sans audit.view : refusé.
        with self.assertRaises(V70Error):
            self.v70.user_history(self.agent, self.empereur.id)
        # L'EMPEREUR (audit.view) peut consulter et exporter.
        other = self.v70.user_history(self.empereur, self.agent.id)
        self.assertGreater(other["total"], 0)
        export = self.v70.export_history(self.agent, fmt="csv")
        self.assertIn(b"event", export["content"])
        export_json = self.v70.export_history(self.agent, fmt="json")
        self.assertIn(b"evenements", export_json["content"])
        self.assertEqual(export["exported"], export["total"])


class TestQuotasCold(V7Base):
    def test_mesures_reelles_seuils_alertes_anti_doublon(self):
        # Mesures globales réservées aux administrateurs (V7.5).
        usage = self.v70.disk_usage(self.empereur)
        base = next(e for e in usage["entries"] if e["key"] == "base")
        self.assertGreater(base["bytes"], 0)
        self.assertGreater(usage["host_total"], 0)
        agent_usage = self.v70.disk_usage(self.agent)
        self.assertIsNone(agent_usage["host_total"])
        self.assertEqual(
            {e["key"] for e in agent_usage["entries"]},
            {"fichiers", "rapports"})
        self.assertEqual(
            [q["scope"] for q in agent_usage["quotas"]],
            [f"user:{self.agent.id}"])
        # Quota global minuscule : niveau critique garanti.
        self.v70.set_quota(self.empereur, "global", 1024, 50)
        with self.assertRaises(V70Error):
            self.v70.set_quota(self.agent, "global", 1024)
        alerts = self.v70.check_quotas(self.empereur)
        self.assertTrue(any(a["level"] == "critique" for a in alerts))
        # Même jour, même niveau : aucune nouvelle alerte.
        self.assertEqual(self.v70.check_quotas(self.empereur), [])
        notifs = self.db.query(
            "SELECT id FROM notifications WHERE kind = 'quota-v70'")
        self.assertEqual(len(notifs), len(alerts))

    def test_archive_froide_manifeste_restauration_verifiee(self):
        self.decision("Décision à archiver", "VALIDÉ")
        self.task("Tâche à archiver")
        archive = self.v70.export_cold_archive(self.empereur)
        self.assertTrue(archive["content"].startswith(b"PK"))
        with zipfile.ZipFile(io.BytesIO(archive["content"])) as zf:
            names = zf.namelist()
        self.assertIn("manifest.json", names)
        self.assertNotIn("tables/users.json", names)
        verified = self.v70.verify_cold_archive(
            self.empereur, archive["content"])
        self.assertGreaterEqual(verified["tables"]["decisions"], 1)
        target = os.path.join(self.tmp, "restaurations")
        result = self.v70.restore_cold_archive(
            self.empereur, archive["content"], target)
        self.assertEqual(result["integrity"], "ok")
        self.assertTrue(os.path.exists(result["path"]))
        conn = sqlite3.connect(result["path"])
        try:
            titles = [r[0] for r in conn.execute(
                "SELECT title FROM decisions")]
        finally:
            conn.close()
        self.assertIn("Décision à archiver", titles)
        # Agent : ni export ni restauration.
        with self.assertRaises(V70Error):
            self.v70.export_cold_archive(self.agent)
        with self.assertRaises(V70Error):
            self.v70.restore_cold_archive(
                self.agent, archive["content"], target)

    def test_archive_froide_alteree_refusee(self):
        archive = self.v70.export_cold_archive(self.empereur)
        # Réécrire le ZIP avec un contenu altéré, manifeste inchangé.
        buffer = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(archive["content"])) as src, \
                zipfile.ZipFile(buffer, "w") as dst:
            for name in src.namelist():
                data = src.read(name)
                if name == "tables/decisions.json":
                    data = data.replace(b"rows", b"rows", 1) + b" "
                dst.writestr(name, data)
        with self.assertRaises(V70Error):
            self.v70.verify_cold_archive(self.empereur,
                                         buffer.getvalue())
        # Chemin dangereux : refusé avant toute écriture.
        evil = io.BytesIO()
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("../evil.txt", "x")
            zf.writestr("manifest.json", "{}")
        with self.assertRaises(V70Error):
            self.v70.restore_cold_archive(
                self.empereur, evil.getvalue(),
                os.path.join(self.tmp, "r2"))


class TestFederatedSearch(V7Base):
    def seed(self):
        self.task("Réparer le convoyeur DM12-1", TODAY, "À faire")
        self.task("Autre tâche", TODAY, "Terminée")
        self.decision("Convoyeur : décision validée", "VALIDÉ")
        self.db.execute(
            "INSERT INTO documents(title, category, status, content,"
            " created_at, updated_at) VALUES ('Note convoyeur',"
            " '10 — Rapports', 'VALIDÉ', 'Le convoyeur avance.', ?, ?)",
            (NOW, NOW))
        self.db.execute(
            "INSERT INTO documents(title, category, status, content,"
            " created_at, updated_at) VALUES ('Secret convoyeur',"
            " '11 — Documents confidentiels', 'VALIDÉ', 'convoyeur',"
            " ?, ?)", (NOW, NOW))

    def test_facettes_type_statut_date(self):
        self.seed()
        result = self.v70.federated_search(self.agent, "convoyeur")
        # Confidentiel exclu pour l'AGENT.
        titles = [r["title"] for r in result["results"]]
        self.assertNotIn("Secret convoyeur", titles)
        self.assertGreaterEqual(result["facets"]["types"]["tache"], 1)
        self.assertIn("VALIDÉ", result["facets"]["statuses"])
        only_tasks = self.v70.federated_search(
            self.agent, "convoyeur", types=["tache"])
        self.assertTrue(all(r["type"] == "tache"
                            for r in only_tasks["results"]))
        self.assertLess(only_tasks["total"], result["total_matched"])
        by_status = self.v70.federated_search(
            self.agent, "convoyeur", status="VALIDÉ")
        self.assertTrue(all(r["status"] == "VALIDÉ"
                            for r in by_status["results"]))
        future = self.v70.federated_search(
            self.agent, "convoyeur", date_from="2999-01-01")
        self.assertEqual(future["total"], 0)
        # Accents facultatifs.
        self.assertGreater(
            self.v70.federated_search(self.agent, "décision")["total"], 0)
        # L'EMPEREUR voit le confidentiel.
        emperor = self.v70.federated_search(self.empereur, "convoyeur")
        self.assertIn("Secret convoyeur",
                      [r["title"] for r in emperor["results"]])


if __name__ == "__main__":
    unittest.main()
