"""Tests V8.0 domaine B administration/maturité : centre d'admin,
rétention, conformité/export/effacement préparé, maintenance,
statut interne, métriques historisées, alertes 7874, onboarding,
mentions, vues (échappement, SVG, aucun style inline).

Base temporaire hors data/, nettoyée après chaque test.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import empire55, empire80_admin, views80_admin  # noqa: E402
from imperium_os.db import Database, iso  # noqa: E402
from imperium_os.empire80_admin import (  # noqa: E402
    PERMISSIONS_V80_ADMIN, V80AdminError, V80AdminService, ensure_schema)
from imperium_os.identity import IdentityService  # noqa: E402

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
SECRET = "SECRET-NE-DOIT-JAMAIS-SORTIR-42"


class V80Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="imperium-v80-admin-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = Database(os.path.join(self.tmp, "t.db"))
        empire55.ensure_schema(self.db)
        identity = IdentityService(self.db)
        self.empereur = identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.admin = identity.create_account(
            self.empereur, "admin1", "Admin Un",
            "motdepasse-admin-123", "ADMINISTRATEUR")
        self.agent = identity.create_account(
            self.empereur, "agent1", "Agent <Un>",
            "motdepasse-agent-123", "AGENT")
        self.agent2 = identity.create_account(
            self.empereur, "agent2", "Agent Deux",
            "motdepasse-agent-456", "AGENT")
        self.svc = V80AdminService(self.db, app_version="8.0.0-test")

    def audit_text(self):
        return " ".join(f"{r[0]} {r[1]}" for r in self.db.query(
            "SELECT event, details FROM audit_log"))

    def set_setting(self, key, value):
        self.db.execute(
            "INSERT INTO settings(key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value, iso(NOW)))


class TestSchemaPermissions(V80Base):
    def test_ensure_schema_idempotent_sans_version(self):
        before = self.db.schema_version()
        ensure_schema(self.db)
        ensure_schema(self.db)
        self.assertEqual(self.db.schema_version(), before)
        tables = {r[0] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("v80_retention_policies", "v80_retention_runs",
                      "v80_maintenance_windows", "v80_health_samples",
                      "v80_onboarding", "v80_privacy_requests"):
            self.assertIn(table, tables)

    def test_ensure_schema_connexion_brute_rollback(self):
        raw = sqlite3.connect(os.path.join(self.tmp, "brute.db"))
        try:
            raw.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
            raw.commit()
            raw.execute("BEGIN")
            ensure_schema(raw)
            ensure_schema(raw)
            raw.rollback()
            names = {r[0] for r in raw.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn("v80_onboarding", names)
            ensure_schema(raw)
            raw.commit()
            names = {r[0] for r in raw.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("v80_onboarding", names)
        finally:
            raw.close()

    def test_permissions_par_role(self):
        self.assertIn("admin.retention.purge",
                      PERMISSIONS_V80_ADMIN["EMPEREUR"])
        self.assertNotIn("admin.retention.purge",
                         PERMISSIONS_V80_ADMIN["ADMINISTRATEUR"])
        self.assertNotIn("admin.center.view",
                         PERMISSIONS_V80_ADMIN["AGENT"])
        self.assertIn("privacy.export.own",
                      PERMISSIONS_V80_ADMIN["AGENT"])
        self.assertIn("legal.view", PERMISSIONS_V80_ADMIN["AGENT"])


class TestCentreAdmin(V80Base):
    def test_overview_agrege_sans_secret(self):
        self.set_setting("bridge_key", SECRET)
        self.set_setting("ollama_url", "http://127.0.0.1:11434")
        self.db.execute(
            "INSERT INTO backups_log(name, size, kind, created_at)"
            " VALUES ('sauvegarde.db', 1234, 'manuelle', ?)",
            (iso(NOW - timedelta(hours=2)),))
        self.db.execute(
            "INSERT INTO sessions(token_hash, user_id, created_at,"
            " expires_at) VALUES (?, ?, ?, ?)",
            (SECRET, self.agent.id, iso(NOW), iso(NOW + timedelta(hours=5))))
        overview = self.svc.overview(self.admin, now=NOW)
        self.assertEqual(overview["version"], "8.0.0-test")
        self.assertEqual(overview["comptes"]["total"], 4)
        self.assertEqual(overview["comptes"]["par_role"]["EMPEREUR"], 1)
        self.assertEqual(overview["sessions"]["actives"], 1)
        self.assertGreater(overview["base"]["octets"], 0)
        self.assertEqual(overview["sauvegardes"]["total"], 1)
        self.assertAlmostEqual(overview["sauvegardes"]["age_heures"], 2.0)
        self.assertTrue(overview["integrite"]["ok"])
        self.assertNotIn(SECRET, json.dumps(overview, ensure_ascii=False))
        self.assertNotIn("password", json.dumps(overview).lower())

    def test_overview_refuse_agent_et_inactif(self):
        with self.assertRaises(V80AdminError):
            self.svc.overview(self.agent, now=NOW)
        with self.assertRaises(V80AdminError):
            self.svc.overview(None, now=NOW)


class TestRetention(V80Base):
    def _old_task(self, title, days=200, status="Terminée"):
        stamp = iso(NOW - timedelta(days=days))
        return self.db.execute(
            "INSERT INTO tasks(title, status, created_at, created_by,"
            " updated_at) VALUES (?, ?, ?, 'agent1', ?)",
            (title, status, stamp, stamp))

    def test_politique_validation_bornes(self):
        with self.assertRaises(V80AdminError):  # admin ne gère pas
            self.svc.set_retention(self.admin, "taches_terminees", 180,
                                   "archiver")
        with self.assertRaises(V80AdminError):  # catégorie inconnue
            self.svc.set_retention(self.empereur, "inconnue", 180,
                                   "purger")
        with self.assertRaises(V80AdminError):  # action non autorisée
            self.svc.set_retention(self.empereur, "sessions_expirees",
                                   30, "archiver")
        with self.assertRaises(V80AdminError):  # sous le minimum audit
            self.svc.set_retention(self.empereur, "journal_audit", 30,
                                   "purger")
        policy = self.svc.set_retention(self.empereur, "taches_terminees",
                                        180, "archiver", now=NOW)
        self.assertEqual(policy["retention_days"], 180)
        self.assertIn("v80.retention.politique", self.audit_text())

    def test_simulation_puis_archivage_borne_journalise(self):
        old = [self._old_task(f"vieille {i}") for i in range(3)]
        recent = self._old_task("récente", days=10)
        self.svc.set_retention(self.empereur, "taches_terminees", 180,
                               "archiver", now=NOW)
        preview = self.svc.preview_retention(self.admin, "taches_terminees",
                                             now=NOW)
        self.assertEqual(preview["eligibles"], 3)
        sim = self.svc.apply_retention(self.empereur, "taches_terminees",
                                       dry_run=True, now=NOW)
        self.assertEqual((sim["eligibles"], sim["touchees"]), (3, 0))
        self.assertEqual(self.db.query_one(
            "SELECT status FROM tasks WHERE id = ?", (old[0],))[0],
            "Terminée")
        done = self.svc.apply_retention(self.empereur, "taches_terminees",
                                        dry_run=False, now=NOW)
        self.assertEqual(done["touchees"], 3)
        statuses = {r[0] for r in self.db.query(
            "SELECT status FROM tasks WHERE id IN (?, ?, ?)",
            tuple(old))}
        self.assertEqual(statuses, {"Archivée"})
        self.assertEqual(self.db.query_one(
            "SELECT status FROM tasks WHERE id = ?", (recent,))[0],
            "Terminée")
        runs = self.db.query("SELECT dry_run, affected"
                             " FROM v80_retention_runs ORDER BY id")
        self.assertEqual([(r[0], r[1]) for r in runs], [(1, 3), (0, 3)])
        self.assertIn("v80.retention.application", self.audit_text())

    def test_purge_jamais_sans_confirmation_explicite(self):
        self.db.execute(
            "INSERT INTO sessions(token_hash, user_id, created_at,"
            " expires_at) VALUES ('vieux', ?, ?, ?)",
            (self.agent.id, iso(NOW - timedelta(days=90)),
             iso(NOW - timedelta(days=60))))
        self.svc.set_retention(self.empereur, "sessions_expirees", 30,
                               "purger", now=NOW)
        with self.assertRaises(V80AdminError):
            self.svc.apply_retention(self.empereur, "sessions_expirees",
                                     dry_run=False, confirm_purge=False,
                                     now=NOW)
        with self.assertRaises(V80AdminError):  # admin : pas de purge
            self.svc.apply_retention(self.admin, "sessions_expirees",
                                     dry_run=False, confirm_purge=True,
                                     now=NOW)
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM sessions")[0], 1)
        done = self.svc.apply_retention(self.empereur, "sessions_expirees",
                                        dry_run=False, confirm_purge=True,
                                        now=NOW)
        self.assertEqual(done["touchees"], 1)
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM sessions")[0], 0)

    def test_documents_confidentiels_proteges(self):
        stamp = iso(NOW - timedelta(days=800))
        for category in ("09 — Archives",
                         empire80_admin.CONFIDENTIAL_CATEGORY):
            self.db.execute(
                "INSERT INTO documents(title, category, status, content,"
                " created_at, updated_at) VALUES (?, ?, 'ARCHIVÉ', 'x',"
                " ?, ?)", (category, category, stamp, stamp))
        self.svc.set_retention(self.empereur, "documents_archives", 365,
                               "purger", now=NOW)
        preview = self.svc.preview_retention(self.empereur,
                                             "documents_archives", now=NOW)
        self.assertEqual(preview["eligibles"], 1)  # confidentiel exclu
        self.svc.apply_retention(self.empereur, "documents_archives",
                                 dry_run=False, confirm_purge=True, now=NOW)
        remaining = [r[0] for r in self.db.query(
            "SELECT category FROM documents")]
        self.assertEqual(remaining,
                         [empire80_admin.CONFIDENTIAL_CATEGORY])

    def test_politique_desactivee_ou_absente_refusee(self):
        with self.assertRaises(V80AdminError):
            self.svc.apply_retention(self.empereur, "notes_en_corbeille",
                                     dry_run=True, now=NOW)
        self.svc.set_retention(self.empereur, "notes_en_corbeille", 30,
                               "purger", enabled=False, now=NOW)
        with self.assertRaises(V80AdminError):
            self.svc.apply_retention(self.empereur, "notes_en_corbeille",
                                     dry_run=True, now=NOW)


class TestConformite(V80Base):
    def setUp(self):
        super().setUp()
        stamp = iso(NOW)
        self.db.execute(
            "INSERT INTO tasks(title, created_at, created_by, updated_at)"
            " VALUES ('Tâche agent1', ?, 'agent1', ?)", (stamp, stamp))
        self.db.execute(
            "INSERT INTO tasks(title, created_at, created_by, updated_at)"
            " VALUES ('Tâche agent2', ?, 'agent2', ?)", (stamp, stamp))
        self.db.execute(
            "INSERT INTO notes(title, body, created_at, created_by,"
            " updated_at) VALUES ('Note agent1', 'corps', ?, 'agent1', ?)",
            (stamp, stamp))
        self.db.execute(
            "INSERT INTO v55_messages(sender_id, recipient_id, subject,"
            " body, created_at) VALUES (?, ?, 'Bonjour', 'message partagé',"
            " ?)", (self.agent.id, self.agent2.id, stamp))
        self.db.execute(
            "INSERT INTO v55_messages(sender_id, recipient_id, subject,"
            " body, created_at) VALUES (?, ?, 'Privé', 'ne concerne pas"
            " agent1', ?)", (self.agent2.id, self.admin.id, stamp))
        self.set_setting("bridge_key", SECRET)

    def test_export_soi_meme_expurgé(self):
        export = self.svc.export_personal(self.agent, now=NOW)
        self.assertEqual(export["compte"]["identifiant"], "agent1")
        self.assertEqual([t["title"] for t in export["taches"]],
                         ["Tâche agent1"])
        self.assertEqual(len(export["notes"]), 1)
        self.assertEqual(len(export["messages_envoyes"]), 1)
        self.assertEqual(export["messages_recus"], [])
        blob = json.dumps(export, ensure_ascii=False)
        self.assertNotIn(SECRET, blob)
        self.assertNotIn("password_hash", blob)
        self.assertNotIn("totp", blob.lower().replace(
            "secret totp", ""))  # mention d'exclusion seulement
        self.assertNotIn("ne concerne pas", blob)
        self.assertNotIn("Tâche agent2", blob)
        self.assertIn("v80.confidentialite.export", self.audit_text())
        self.assertNotIn("message partagé", self.audit_text())

    def test_export_autrui_empereur_seul(self):
        with self.assertRaises(V80AdminError):
            self.svc.export_personal(self.agent, self.agent2.id, now=NOW)
        with self.assertRaises(V80AdminError):
            self.svc.export_personal(self.admin, self.agent.id, now=NOW)
        export = self.svc.export_personal(self.empereur, self.agent.id,
                                          now=NOW)
        self.assertEqual(export["compte"]["id"], self.agent.id)
        text = self.svc.export_personal_json(self.agent, now=NOW)
        self.assertEqual(json.loads(text)["format"],
                         "imperium-os-export-personnel-v1")

    def test_effacement_prepare_sans_suppression(self):
        report = self.svc.erasure_report(self.agent, now=NOW)
        self.assertFalse(report["suppression_effectuee"])
        self.assertEqual(report["impact"]["taches_creees"], 1)
        self.assertEqual(report["impact"]["messages_envoyes"], 1)
        self.assertTrue(report["protege"])
        self.assertTrue(report["etapes_requises"])
        # Rien n'a été supprimé.
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM tasks")[0], 2)
        self.assertIsNotNone(self.db.query_one(
            "SELECT id FROM users WHERE id = ?", (self.agent.id,)))
        self.assertIn("v80.confidentialite.effacement_prepare",
                      self.audit_text())

    def test_effacement_empereur_bloqueur(self):
        report = self.svc.erasure_report(self.empereur, self.empereur.id,
                                         now=NOW)
        self.assertTrue(report["bloqueurs"])
        with self.assertRaises(V80AdminError):
            self.svc.erasure_report(self.agent, self.agent2.id, now=NOW)


class TestMaintenance(V80Base):
    def test_fenetre_blocage_levee_automatique_audit(self):
        window = self.svc.schedule_maintenance(
            self.empereur, iso(NOW - timedelta(hours=1)),
            iso(NOW + timedelta(hours=2)), "Mise à jour <V8>", now=NOW)
        allowed, message = self.svc.maintenance_gate(self.agent, now=NOW)
        self.assertFalse(allowed)
        self.assertEqual(message, "Mise à jour <V8>")
        allowed, _ = self.svc.maintenance_gate(self.empereur, now=NOW)
        self.assertTrue(allowed)
        allowed, _ = self.svc.maintenance_gate(self.admin, now=NOW)
        self.assertFalse(allowed)
        # Levée automatique après la fin, sans action.
        allowed, _ = self.svc.maintenance_gate(
            self.agent, now=NOW + timedelta(hours=3))
        self.assertTrue(allowed)
        windows = self.svc.maintenance_windows(self.agent, now=NOW)
        self.assertEqual(windows[0]["statut"], "en_cours")
        self.assertIn("v80.maintenance.planifiee", self.audit_text())
        self.assertNotIn("Mise à jour", self.audit_text())
        self.svc.cancel_maintenance(self.empereur, window["id"], now=NOW)
        allowed, _ = self.svc.maintenance_gate(self.agent, now=NOW)
        self.assertTrue(allowed)

    def test_validation_fenetres(self):
        with self.assertRaises(V80AdminError):  # admin ne planifie pas
            self.svc.schedule_maintenance(
                self.admin, iso(NOW), iso(NOW + timedelta(hours=1)))
        with self.assertRaises(V80AdminError):  # fin avant début
            self.svc.schedule_maintenance(
                self.empereur, iso(NOW + timedelta(hours=2)), iso(NOW))
        with self.assertRaises(V80AdminError):  # trop longue
            self.svc.schedule_maintenance(
                self.empereur, iso(NOW), iso(NOW + timedelta(days=10)))
        with self.assertRaises(V80AdminError):  # dates invalides
            self.svc.schedule_maintenance(self.empereur, "demain", "après")
        self.svc.schedule_maintenance(
            self.empereur, iso(NOW + timedelta(days=1)),
            iso(NOW + timedelta(days=1, hours=2)), now=NOW)
        with self.assertRaises(V80AdminError):  # chevauchement
            self.svc.schedule_maintenance(
                self.empereur, iso(NOW + timedelta(days=1, hours=1)),
                iso(NOW + timedelta(days=1, hours=3)), now=NOW)


class TestStatutMetriquesAlertes(V80Base):
    def test_statut_honnete_sans_sonde(self):
        status = self.svc.status(self.agent, now=NOW)
        by_id = {s["id"]: s for s in status["services"]}
        self.assertEqual(by_id["base"]["etat"], "operationnel")
        self.assertEqual(by_id["ollama"]["etat"], "non_configure")
        self.assertEqual(by_id["pont"]["etat"], "non_configure")
        self.assertEqual(by_id["sauvegardes"]["etat"], "degrade")
        self.set_setting("ollama_model", "qwen-test")
        self.set_setting("bridge_key", SECRET)
        status = self.svc.status(self.agent, now=NOW)
        by_id = {s["id"]: s for s in status["services"]}
        self.assertEqual(by_id["ollama"]["etat"], "inconnu")
        self.assertIn("non testé", by_id["ollama"]["detail"])
        self.assertNotIn(SECRET, json.dumps(status, ensure_ascii=False))
        status = self.svc.status(self.agent, ollama_probe=lambda: True,
                                 bridge_probe=lambda: False, now=NOW)
        by_id = {s["id"]: s for s in status["services"]}
        self.assertEqual(by_id["ollama"]["etat"], "operationnel")
        self.assertEqual(by_id["pont"]["etat"], "degrade")

        def boom():
            raise RuntimeError("sonde cassée")
        status = self.svc.status(self.agent, ollama_probe=boom, now=NOW)
        by_id = {s["id"]: s for s in status["services"]}
        self.assertEqual(by_id["ollama"]["etat"], "degrade")

    def test_metriques_echantillons_et_retention(self):
        sample = self.svc.record_sample(now=NOW)  # ordonnanceur interne
        self.assertGreater(sample["db_bytes"], 0)
        self.assertEqual(sample["active_users"], 4)
        self.assertEqual(sample["integrity_ok"], 1)
        with self.assertRaises(V80AdminError):
            self.svc.record_sample(self.agent, now=NOW)
        for i in range(3):
            self.svc.record_sample(now=NOW + timedelta(hours=i + 1))
        history = self.svc.health(self.admin, limit=2)
        self.assertEqual(history["total"], 2)
        stamps = [s["sampled_at"] for s in history["echantillons"]]
        self.assertEqual(stamps, sorted(stamps))
        with self.assertRaises(V80AdminError):
            self.svc.health(self.agent)
        # Rétention : un échantillon très ancien est purgé au relevé.
        self.db.execute(
            "INSERT INTO v80_health_samples(sampled_at) VALUES (?)",
            (iso(NOW - timedelta(days=400)),))
        self.svc.record_sample(now=NOW + timedelta(days=1))
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM v80_health_samples"
            " WHERE sampled_at < ?", (iso(NOW - timedelta(days=180)),))[0],
            0)

    def test_alertes_reelles_sans_fausse_alerte(self):
        codes = [a["code"] for a in self.svc.alerts(self.admin, now=NOW)]
        self.assertEqual(codes, ["sauvegarde.absente"])
        self.db.execute(
            "INSERT INTO backups_log(name, size, kind, created_at)"
            " VALUES ('s.db', 1, 'manuelle', ?)",
            (iso(NOW - timedelta(hours=1)),))
        self.assertEqual(self.svc.alerts(self.admin, now=NOW), [])
        self.db.execute(
            "INSERT INTO tasks(title, due_at, status, created_at,"
            " created_by, updated_at) VALUES ('en retard', ?, 'À faire',"
            " ?, 'agent1', ?)",
            (iso(NOW - timedelta(days=1)), iso(NOW), iso(NOW)))
        self.db.execute(
            "INSERT INTO backups_log(name, size, kind, created_at)"
            " VALUES ('vieux.db', 1, 'manuelle', ?)",
            (iso(NOW - timedelta(days=30)),))
        # La plus récente reste celle d'il y a 1 h : pas d'alerte sauvegarde.
        codes = [a["code"] for a in self.svc.alerts(self.empereur, now=NOW)]
        self.assertEqual(codes, ["echeances.depassees"])
        with self.assertRaises(V80AdminError):
            self.svc.alerts(self.agent, now=NOW)

    def test_alerte_sauvegarde_ancienne_critique(self):
        self.db.execute(
            "INSERT INTO backups_log(name, size, kind, created_at)"
            " VALUES ('vieux.db', 1, 'manuelle', ?)",
            (iso(NOW - timedelta(days=30)),))
        alerts = self.svc.alerts(self.admin, now=NOW)
        self.assertEqual(alerts[0]["code"], "sauvegarde.ancienne")
        self.assertEqual(alerts[0]["niveau"], "critique")


class TestOnboardingMentions(V80Base):
    def test_progression_persistee_reprise_fin(self):
        state = self.svc.onboarding(self.agent)
        self.assertEqual(state["status"], "non_commence")
        state = self.svc.onboarding_start(self.agent, now=NOW)
        self.assertEqual(state["current_step"], 0)
        state = self.svc.onboarding_advance(self.agent, now=NOW)
        self.assertEqual(state["current_step"], 1)
        self.assertEqual(state["completed"], ["bienvenue"])
        state = self.svc.onboarding_abandon(self.agent, now=NOW)
        self.assertEqual(state["status"], "abandonne")
        state = self.svc.onboarding_start(self.agent, now=NOW)  # reprise
        self.assertEqual(state["status"], "en_cours")
        self.assertEqual(state["current_step"], 1)
        state = self.svc.onboarding_goto(self.agent, 99, now=NOW)
        self.assertEqual(state["current_step"], state["total"] - 1)
        state = self.svc.onboarding_advance(self.agent, now=NOW)
        self.assertEqual(state["status"], "termine")
        self.assertTrue(state["completed_at"])
        state = self.svc.onboarding_start(self.agent, restart=True, now=NOW)
        self.assertEqual((state["status"], state["current_step"],
                          state["completed"]), ("en_cours", 0, []))
        # Progression par utilisateur : agent2 intact.
        self.assertEqual(self.svc.onboarding(self.agent2)["status"],
                         "non_commence")
        self.assertIn("v80.onboarding.termine", self.audit_text())

    def test_mentions_sans_licence_inventee(self):
        mentions = self.svc.legal(self.agent)
        self.assertIn("À définir par Sa Majesté",
                      mentions["licence_projet"])
        self.assertIn("Aucune", mentions["ressources_externes"])
        names = " ".join(c["nom"] for c in mentions["composants"])
        self.assertIn("Python", names)
        self.assertIn("SQLite", names)


class TestVues(V80Base):
    def _pages(self):
        overview = self.svc.overview(self.empereur, now=NOW)
        status = self.svc.status(self.empereur, now=NOW)
        alerts = self.svc.alerts(self.empereur, now=NOW)
        self.svc.record_sample(now=NOW)
        self.svc.record_sample(now=NOW + timedelta(hours=1))
        history = self.svc.health(self.empereur)
        retention = self.svc.retention_policies(self.empereur)
        windows = self.svc.maintenance_windows(self.empereur, now=NOW)
        report = self.svc.erasure_report(self.empereur, now=NOW)
        onboarding = self.svc.onboarding_start(self.empereur, now=NOW)
        mentions = self.svc.legal(self.empereur)
        return [
            views80_admin.overview_page(self.empereur, "csrf", overview),
            views80_admin.status_page(self.empereur, "csrf", status),
            views80_admin.alerts_page(self.empereur, "csrf", alerts),
            views80_admin.metrics_page(self.empereur, "csrf", history),
            views80_admin.retention_page(self.empereur, "csrf", retention),
            views80_admin.privacy_page(self.empereur, "csrf", report),
            views80_admin.maintenance_page(self.empereur, "csrf", windows),
            views80_admin.onboarding_page(self.empereur, "csrf",
                                          onboarding),
            views80_admin.legal_page(self.empereur, "csrf", mentions),
            views80_admin.maintenance_blocked_page("Message <b>test</b>"),
        ]

    def test_pages_sans_style_inline_ni_ressource_externe(self):
        for page in self._pages():
            self.assertNotIn('style="', page)
            self.assertNotIn("http://", page)
            self.assertNotIn("https://", page)
            self.assertNotIn(SECRET, page)

    def test_echappement_html(self):
        page = views80_admin.maintenance_blocked_page("<script>x</script>")
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)
        report = self.svc.erasure_report(self.agent, now=NOW)
        page = views80_admin.privacy_page(self.agent, "csrf", report)
        self.assertIn("agent1", page)

    def test_sparkline_svg_accessible_et_honnete(self):
        svg = views80_admin.sparkline_svg([1, 5, 3], "Comptes actifs")
        self.assertIn("<svg", svg)
        self.assertIn('role="img"', svg)
        self.assertIn("aria-label", svg)
        self.assertIn("dernier relevé", svg)
        self.assertNotIn("style=", svg)
        empty = views80_admin.sparkline_svg([], "Erreurs")
        self.assertIn("Aucun échantillon", empty)
        single = views80_admin.sparkline_svg([7], "Sessions")
        self.assertIn("<svg", single)

    def test_metriques_page_graphiques_et_jauges(self):
        self.svc.record_sample(now=NOW)
        history = self.svc.health(self.empereur)
        page = views80_admin.metrics_page(self.empereur, "csrf", history)
        self.assertGreaterEqual(page.count("<svg"), 4)
        overview = self.svc.overview(self.empereur, now=NOW)
        page = views80_admin.overview_page(self.empereur, "csrf", overview)
        self.assertIn('role="progressbar"', page)
        self.assertIn("Centre d&#x27;administration", page)

    def test_retention_page_confirmation_purge_visible(self):
        retention = self.svc.retention_policies(self.empereur)
        page = views80_admin.retention_page(self.empereur, "csrf",
                                            retention)
        self.assertIn("je confirme explicitement la purge", page)
        page_agent = views80_admin.retention_page(self.agent, "csrf",
                                                  retention)
        self.assertNotIn("je confirme explicitement la purge", page_agent)


if __name__ == "__main__":
    unittest.main()
