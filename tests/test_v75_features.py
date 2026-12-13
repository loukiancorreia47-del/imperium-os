"""Tests V7.5 domaine B : notifications unifiées et préférences,
versions/diff/restauration, modèles, signatures multiples,
délégations temporaires, journal des changements, statistiques.

Base temporaire hors data/, nettoyée après chaque test. Fonctions
pures testées sur connexion sqlite brute et via V75Service.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import empire55, empire75  # noqa: E402
from imperium_os.db import Database  # noqa: E402
from imperium_os.empire55 import V55Service  # noqa: E402
from imperium_os.empire75 import (PERMISSIONS_V75, V75Error,  # noqa: E402
                                  V75Service, diff_lines,
                                  ensure_schema, extract_variables,
                                  render_template_text)
from imperium_os.identity import IdentityService  # noqa: E402

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)


@dataclass
class StubUser:
    id: int
    username: str
    role: str
    is_active: bool = True

    def can(self, permission):
        return permission in empire75.role_permissions(self.role)


class V75Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="imperium-v75-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = Database(os.path.join(self.tmp, "t.db"))
        empire55.ensure_schema(self.db)
        self.identity = IdentityService(self.db)
        self.empereur = self.identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.admin = self.identity.create_account(
            self.empereur, "admin1", "Admin Un",
            "motdepasse-admin-123", "ADMINISTRATEUR")
        self.agent = self.identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.agent2 = self.identity.create_account(
            self.empereur, "agent2", "Agent Deux",
            "motdepasse-agent-456", "AGENT")
        self.v75 = V75Service(self.db)
        self.v55 = V55Service(self.db)

    def official(self, title="Acte de test", body="Corps officiel."):
        seq = self.db.query_one(
            "SELECT COALESCE(MAX(seq),0)+1 AS n"
            " FROM official_documents WHERE kind='decret'"
            " AND year=2026")[0]
        return self.db.execute(
            "INSERT INTO official_documents(kind, number, year, seq,"
            " title, recipient, body, created_at, created_by)"
            " VALUES ('decret', ?, 2026, ?, ?, '', ?,"
            " '2026-12-13T08:00:00+00:00', 'empereur')",
            (f"DEC-2026-{seq:03d}", seq, title, body))

    def audit_details(self):
        return " ".join(r[0] for r in self.db.query(
            "SELECT details FROM audit_log"))


class TestSchema(V75Base):
    def test_ensure_schema_idempotent_sans_version(self):
        before = self.db.schema_version()
        ensure_schema(self.db)
        ensure_schema(self.db)
        self.assertEqual(self.db.schema_version(), before)
        tables = {r[0] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("v75_notifications", "v75_notif_prefs",
                      "v75_notif_settings", "v75_digests",
                      "v75_templates", "v75_signature_circuits",
                      "v75_signature_steps", "v75_delegations",
                      "v75_change_log"):
            self.assertIn(table, tables)

    def test_ensure_schema_connexion_brute_rollback(self):
        raw = sqlite3.connect(os.path.join(self.tmp, "brute.db"))
        try:
            raw.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
            raw.execute("CREATE TABLE official_documents"
                        " (id INTEGER PRIMARY KEY)")
            raw.commit()
            raw.execute("BEGIN")
            ensure_schema(raw)
            ensure_schema(raw)  # rejeu sans erreur
            raw.rollback()
            names = {r[0] for r in raw.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn("v75_templates", names)
            ensure_schema(raw)
            raw.commit()
            names = {r[0] for r in raw.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("v75_templates", names)
        finally:
            raw.close()

    def test_permissions_par_role(self):
        self.assertIn("delegations.manage",
                      PERMISSIONS_V75["EMPEREUR"])
        self.assertNotIn("delegations.manage",
                         PERMISSIONS_V75["ADMINISTRATEUR"])
        self.assertIn("delegations.create",
                      PERMISSIONS_V75["ADMINISTRATEUR"])
        self.assertNotIn("delegations.create",
                         PERMISSIONS_V75["AGENT"])
        self.assertNotIn("signatures.create",
                         PERMISSIONS_V75["AGENT"])
        self.assertIn("signatures.sign", PERMISSIONS_V75["AGENT"])


class TestNotifications(V75Base):
    def test_preferences_defauts_et_securite_forcee(self):
        prefs = self.v75.preferences(self.agent)
        self.assertTrue(prefs["matrix"]["documents"]["interne"])
        self.assertFalse(prefs["matrix"]["documents"]["resume"])
        with self.assertRaises(V75Error):
            self.v75.set_preference(self.agent, "securite",
                                    "interne", False)
        with self.assertRaises(V75Error):
            self.v75.set_preference(self.agent, "inconnue",
                                    "interne", True)

    def test_dispatch_respecte_preferences(self):
        self.v75.set_preference(self.agent, "documents", "interne",
                                False)
        result = self.v75.dispatch(self.agent.id, "documents",
                                   "Titre", "Corps", "/v75/modeles")
        self.assertTrue(result["suppressed"])
        self.assertEqual(
            self.v75.notifications(self.agent)["items"], [])
        result = self.v75.dispatch(self.agent.id, "taches", "Tâche")
        self.assertEqual(result["interne"], "envoyee")
        center = self.v75.notifications(self.agent)
        self.assertEqual(center["unread"], 1)
        self.assertEqual(center["items"][0]["category"], "taches")

    def test_lien_externe_neutralise(self):
        self.v75.dispatch(self.agent.id, "general", "X", "",
                          "https://exemple.invalid/phish")
        item = self.v75.notifications(self.agent)["items"][0]
        self.assertEqual(item["link"], "")

    def test_resume_quotidien_idempotent(self):
        self.v75.set_preference(self.agent, "documents", "resume",
                                True)
        with self.db.transaction() as conn:
            empire75.dispatch_notification(
                conn, self.agent.id, "documents", "Doc A", now=NOW)
            empire75.dispatch_notification(
                conn, self.agent.id, "documents", "Doc B", now=NOW)
            digest = empire75.generate_daily_digest(
                conn, self.agent, now=NOW)
            again = empire75.generate_daily_digest(
                conn, self.agent, now=NOW)
        self.assertTrue(digest["created"])
        self.assertEqual(digest["item_count"], 2)
        self.assertFalse(again["created"])
        center = self.v75.notifications(self.agent)
        self.assertEqual(center["pending_digest"], 0)
        titles = [i["title"] for i in center["items"]]
        self.assertTrue(any("Résumé quotidien" in t for t in titles))

    def test_heures_calmes_report_et_liberation(self):
        night = datetime(2026, 12, 13, 23, 30,
                         tzinfo=timezone.utc)
        with self.db.transaction() as conn:
            empire75.set_quiet_hours(conn, self.agent, "22:00",
                                     "07:00", 0, 8, now=NOW)
            result = empire75.dispatch_notification(
                conn, self.agent.id, "documents", "De nuit",
                now=night)
            self.assertEqual(result["interne"], "differee")
            # La sécurité traverse les heures calmes.
            urgent = empire75.dispatch_notification(
                conn, self.agent.id, "securite", "Alerte", now=night)
            self.assertEqual(urgent["interne"], "envoyee")
            released = empire75.release_deferred_notifications(
                conn, self.agent.id,
                now=night + timedelta(hours=8))
            self.assertEqual(released, 1)
        center = self.v75.notifications(self.agent)
        self.assertEqual(center["unread"], 2)

    def test_heures_calmes_decalage_utc(self):
        # 21:30 UTC = 22:30 à Paris (UTC+1) : dans les heures calmes.
        moment = datetime(2026, 12, 13, 21, 30,
                          tzinfo=timezone.utc)
        with self.db.transaction() as conn:
            empire75.set_quiet_hours(conn, self.agent, "22:00",
                                     "07:00", 60, 8, now=NOW)
            result = empire75.dispatch_notification(
                conn, self.agent.id, "general", "Soir", now=moment)
        self.assertEqual(result["interne"], "differee")

    def test_centre_unifie_ancien_et_nouveau(self):
        self.db.execute(
            "INSERT INTO notifications(user_id, kind, title, body,"
            " link, created_at) VALUES (?, 'officiel', 'Ancien décret',"
            " '', '/official/1', '2026-12-12T08:00:00+00:00')",
            (self.agent.id,))
        self.v75.dispatch(self.agent.id, "signatures", "Nouvelle")
        center = self.v75.notifications(self.agent)
        self.assertEqual(len(center["items"]), 2)
        categories = {i["category"] for i in center["items"]}
        self.assertEqual(categories, {"documents", "signatures"})
        legacy = next(i for i in center["items"]
                      if i["source"] == "historique")
        self.v75.mark_read(self.agent, "historique", legacy["id"])
        with self.assertRaises(V75Error):  # déjà lue / pas à autrui
            self.v75.mark_read(self.agent2, "v75",
                               center["items"][0]["id"])
        self.assertEqual(self.v75.mark_all_read(self.agent), 1)
        self.assertEqual(
            self.v75.notifications(self.agent)["unread"], 0)

    def test_maintenance_ordonnanceur(self):
        self.v75.set_preference(self.agent, "documents", "resume",
                                True)
        with self.db.transaction() as conn:
            empire75.set_quiet_hours(conn, self.agent, "22:00",
                                     "07:00", 0, 8, now=NOW)
            empire75.dispatch_notification(
                conn, self.agent.id, "documents", "En file", now=NOW)
            # Avant l'heure du résumé (8 h) : rien.
            early = empire75.run_notification_maintenance(
                conn, now=datetime(2026, 12, 13, 7, 0,
                                   tzinfo=timezone.utc))
            self.assertEqual(early["digests"], 0)
            # À 10 h : résumé généré, rejeu idempotent.
            done = empire75.run_notification_maintenance(conn, now=NOW)
            self.assertEqual(done["digests"], 1)
            again = empire75.run_notification_maintenance(conn,
                                                          now=NOW)
            self.assertEqual(again["digests"], 0)

    def test_filtre_categorie(self):
        self.v75.dispatch(self.agent.id, "taches", "T")
        self.v75.dispatch(self.agent.id, "documents", "D")
        center = self.v75.notifications(self.agent, "taches")
        self.assertEqual([i["title"] for i in center["items"]],
                         ["T"])
        with self.assertRaises(V75Error):
            self.v75.notifications(self.agent, "zzz")


class TestVersions(V75Base):
    def make_doc(self, visibility="privé"):
        doc_id = self.v55.create_rich_document(
            self.empereur, "Rapport", "ligne un\nligne deux\n"
            "ligne trois", visibility)
        self.v55.update_rich_document(
            self.empereur, doc_id, "Rapport v2",
            "ligne un\nligne DEUX modifiée\nligne quatre")
        return doc_id

    def test_diff_ligne_a_ligne(self):
        doc_id = self.make_doc()
        diff = self.v75.diff(self.empereur, doc_id, 1, 2)
        self.assertEqual(diff["additions"], 2)
        self.assertEqual(diff["deletions"], 2)
        self.assertEqual(diff["unchanged"], 1)
        self.assertTrue(diff["title_changed"])
        types = [line["type"] for line in diff["lines"]]
        self.assertIn("ajout", types)
        self.assertIn("suppression", types)

    def test_diff_pur_borne(self):
        result = diff_lines("\n".join(str(i) for i in range(3000)),
                            "x", max_lines=100)
        self.assertTrue(result["truncated"])
        self.assertLessEqual(len(result["lines"]), 200)

    def test_restauration_nouvelle_version(self):
        doc_id = self.make_doc()
        result = self.v75.restore(self.empereur, doc_id, 1)
        self.assertEqual(result["new_version"], 3)
        detail = self.v75.versions(self.empereur, doc_id)
        self.assertEqual(len(detail["versions"]), 3)
        self.assertEqual(detail["document"]["title"], "Rapport")
        with self.assertRaises(V75Error):  # déjà actuelle
            self.v75.restore(self.empereur, doc_id, 3)

    def test_partage_lit_mais_ne_restaure_pas(self):
        doc_id = self.make_doc(visibility="partagé")
        diff = self.v75.diff(self.agent, doc_id, 1, 2)
        self.assertFalse(diff["is_owner"])
        with self.assertRaises(V75Error):
            self.v75.restore(self.agent, doc_id, 1)

    def test_document_prive_invisible(self):
        doc_id = self.make_doc()
        with self.assertRaises(V75Error):
            self.v75.versions(self.agent, doc_id)


class TestModeles(V75Base):
    def test_variables_validees(self):
        self.assertEqual(
            extract_variables("{{nom}} et {{ date }} et {{nom}}"),
            ["nom", "date"])
        for bad in ("{{Nom}}", "{{ }}", "{{a-b}}", "{{nom}",
                    "texte }}"):
            with self.assertRaises(V75Error, msg=bad):
                extract_variables(bad)

    def test_rendu_manquant_et_imbrique(self):
        with self.assertRaises(V75Error):
            render_template_text("Bonjour {{nom}}", {})
        with self.assertRaises(V75Error):
            render_template_text("Bonjour {{nom}}",
                                 {"nom": "{{autre}}"})
        self.assertEqual(
            render_template_text("Bonjour {{nom}}", {"nom": "Ada"}),
            "Bonjour Ada")

    def test_crud_et_partage(self):
        template = self.v75.create_template(
            self.empereur, "document", "Lettre",
            "Bonjour {{nom}}.", "partagé")
        self.assertEqual(template["variables"], ["nom"])
        preview = self.v75.preview_template(
            self.agent, template["id"], {"nom": "Ada"})
        self.assertEqual(preview["rendered"], "Bonjour Ada.")
        with self.assertRaises(V75Error):  # pas propriétaire
            self.v75.update_template(
                self.agent, template["id"], "document", "Lettre",
                "Autre {{nom}}.", "partagé")
        with self.assertRaises(V75Error):  # doublon nom+type
            self.v75.create_template(
                self.empereur, "document", "Lettre", "X {{nom}}.")

    def test_generation_document(self):
        template = self.v75.create_template(
            self.agent, "document", "Note", "Note pour {{sujet}}.")
        generated = self.v75.generate(
            self.agent, template["id"], {"sujet": "le convoyeur"},
            title="Note convoyeur")
        self.assertEqual(generated["kind"], "document")
        detail = self.v75.versions(self.agent, generated["id"])
        self.assertEqual(detail["document"]["version"], 1)

    def test_generation_decret_numerote_empereur_seul(self):
        template = self.v75.create_template(
            self.empereur, "decret", "Nomination",
            "{{nom}} est nommé {{fonction}}.", "partagé")
        with self.assertRaises(V75Error):  # AGENT : pas official.*
            self.v75.generate(self.agent, template["id"],
                              {"nom": "Ada", "fonction": "Gardienne"})
        with self.assertRaises(V75Error):  # ADMINISTRATEUR non plus
            self.v75.generate(self.admin, template["id"],
                              {"nom": "Ada", "fonction": "Gardienne"})
        generated = self.v75.generate(
            self.empereur, template["id"],
            {"nom": "VALEUR-SECRETE-TEST", "fonction": "Gardienne"},
            title="Nomination test", recipient="Ada")
        self.assertRegex(generated["number"], r"^DEC-\d{4}-001$")
        # La valeur de variable n'apparaît jamais dans l'audit.
        self.assertNotIn("VALEUR-SECRETE-TEST", self.audit_details())


class TestSignatures(V75Base):
    def test_circuit_ordonne_complet(self):
        doc_id = self.official()
        circuit = self.v75.create_circuit(
            self.admin, doc_id, [self.agent.id, self.agent2.id])
        self.assertEqual(circuit["status"], "en_cours")
        self.assertEqual(circuit["steps"][0]["status"], "en_cours")
        self.assertEqual(circuit["steps"][1]["status"], "en_attente")
        # Hors tour : refusé.
        with self.assertRaises(V75Error):
            self.v75.sign(self.agent2, circuit["id"])
        # Premier signataire notifié.
        center = self.v75.notifications(self.agent)
        self.assertTrue(any(i["category"] == "signatures"
                            for i in center["items"]))
        circuit = self.v75.sign(self.agent, circuit["id"])
        self.assertEqual(circuit["steps"][1]["status"], "en_cours")
        circuit = self.v75.sign(self.agent2, circuit["id"])
        self.assertEqual(circuit["status"], "termine")
        self.assertTrue(circuit["completed_at"])

    def test_refus_motive_clos_le_circuit(self):
        doc_id = self.official()
        circuit = self.v75.create_circuit(
            self.empereur, doc_id, [self.agent.id, self.agent2.id])
        with self.assertRaises(V75Error):  # motif obligatoire
            self.v75.refuse(self.agent, circuit["id"], "  ")
        circuit = self.v75.refuse(self.agent, circuit["id"],
                                  "MOTIF-SECRET-TEST désaccord")
        self.assertEqual(circuit["status"], "refuse")
        self.assertEqual(circuit["steps"][1]["status"], "ignore")
        self.assertIn("MOTIF-SECRET-TEST",
                      circuit["steps"][0]["refusal_reason"])
        self.assertNotIn("MOTIF-SECRET-TEST", self.audit_details())

    def test_document_modifie_bloque_signature(self):
        doc_id = self.official()
        circuit = self.v75.create_circuit(
            self.empereur, doc_id, [self.agent.id])
        self.db.execute(
            "UPDATE official_documents SET body = 'Modifié.'"
            " WHERE id = ?", (doc_id,))
        with self.assertRaises(V75Error):
            self.v75.sign(self.agent, circuit["id"])

    def test_un_seul_circuit_actif_et_annulation(self):
        doc_id = self.official()
        circuit = self.v75.create_circuit(
            self.empereur, doc_id, [self.agent.id])
        with self.assertRaises(V75Error):
            self.v75.create_circuit(self.empereur, doc_id,
                                    [self.agent2.id])
        circuit = self.v75.cancel_circuit(self.empereur,
                                          circuit["id"])
        self.assertEqual(circuit["status"], "annule")
        # Après annulation, un nouveau circuit est possible.
        self.v75.create_circuit(self.empereur, doc_id,
                                [self.agent2.id])

    def test_visibilite_et_creation_reservee(self):
        doc_id = self.official()
        with self.assertRaises(V75Error):  # AGENT ne crée pas
            self.v75.create_circuit(self.agent, doc_id,
                                    [self.agent.id])
        circuit = self.v75.create_circuit(
            self.admin, doc_id, [self.agent.id])
        with self.assertRaises(V75Error):  # tiers non participant
            self.v75.circuit(self.agent2, circuit["id"])
        self.assertEqual(
            [c["id"] for c in self.v75.circuits(self.agent)],
            [circuit["id"]])


class TestDelegations(V75Base):
    def test_delegation_effective_puis_revocation(self):
        self.assertFalse(self.v75.can(self.agent, "signatures.create"))
        delegation = self.v75.create_delegation(
            self.admin, self.agent.id, "signatures.create", 24,
            reason="RAISON-SECRETE-TEST")
        self.assertEqual(delegation["state"], "active")
        self.assertTrue(self.v75.can(self.agent, "signatures.create"))
        # La permission déléguée agit réellement dans le domaine.
        doc_id = self.official()
        circuit = self.v75.create_circuit(self.agent, doc_id,
                                          [self.agent2.id])
        self.assertEqual(circuit["status"], "en_cours")
        self.assertNotIn("RAISON-SECRETE-TEST", self.audit_details())
        self.v75.revoke_delegation(self.admin, delegation["id"])
        self.assertFalse(self.v75.can(self.agent, "signatures.create"))
        with self.assertRaises(V75Error):  # déjà révoquée
            self.v75.revoke_delegation(self.admin, delegation["id"])

    def test_garde_fous(self):
        cases = [
            # jamais délégable, même détenue
            (self.empereur, self.agent.id, "vault.manage", 24),
            (self.empereur, self.agent.id, "delegations.create", 24),
            (self.empereur, self.agent.id, "official.manage", 24),
            # au-delà de ses propres droits (admin n'a pas
            # departments.manage, pourtant délégable en soi)
            (self.admin, self.agent.id, "departments.manage", 24),
            # vers l'EMPEREUR
            (self.admin, self.empereur.id, "signatures.create", 24),
            # à soi-même
            (self.admin, self.admin.id, "signatures.create", 24),
            # durée hors bornes
            (self.admin, self.agent.id, "signatures.create", 0),
            (self.admin, self.agent.id, "signatures.create", 721),
            # déjà détenue par le rôle du bénéficiaire
            (self.admin, self.agent.id, "signatures.sign", 24),
        ]
        for grantor, grantee, permission, hours in cases:
            with self.assertRaises(V75Error,
                                   msg=f"{permission} {hours}"):
                self.v75.create_delegation(grantor, grantee,
                                           permission, hours)
        with self.assertRaises(V75Error):  # AGENT ne délègue pas
            self.v75.create_delegation(self.agent, self.agent2.id,
                                       "templates.use", 24)

    def test_doublon_et_expiration(self):
        with self.db.transaction() as conn:
            delegation = empire75.create_delegation(
                conn, self.admin, self.agent.id,
                "signatures.create", 2, now=NOW)
            with self.assertRaises(V75Error):
                empire75.create_delegation(
                    conn, self.admin, self.agent.id,
                    "signatures.create", 2, now=NOW)
            self.assertTrue(empire75.can_effective(
                conn, self.agent, "signatures.create",
                now=NOW + timedelta(hours=1)))
            self.assertFalse(empire75.can_effective(
                conn, self.agent, "signatures.create",
                now=NOW + timedelta(hours=3)))
        listed = self.v75.delegations(self.agent)
        self.assertEqual(listed[0]["id"], delegation["id"])

    def test_pas_de_chaine(self):
        # L'agent reçoit signatures.create mais ne peut pas la
        # redéléguer : delegations.create est non délégable et
        # absent de son rôle.
        self.v75.create_delegation(self.admin, self.agent.id,
                                   "signatures.create", 24)
        with self.assertRaises(V75Error):
            self.v75.create_delegation(self.agent, self.agent2.id,
                                       "signatures.create", 24)


class TestJournalEtStats(V75Base):
    def test_journal_champs_sans_valeurs(self):
        template = self.v75.create_template(
            self.empereur, "document", "Journalisé",
            "Corps {{nom}}.")
        entries = self.v75.object_history(
            self.empereur, "modele", template["id"])
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["actor_username"], "empereur")
        self.assertIn("texte", entries[0]["fields"])
        # L'AGENT ne voit pas les actions d'autrui.
        self.assertEqual(self.v75.object_history(
            self.agent, "modele", template["id"]), [])
        own = self.v75.create_template(self.agent, "document",
                                       "À moi", "X {{nom}}.")
        self.assertEqual(len(self.v75.object_history(
            self.agent, "modele", own["id"])), 1)

    def test_champs_sensibles_retires(self):
        with self.db.transaction() as conn:
            empire75.record_change(
                conn, self.empereur, "document", 42, "modification",
                ["titre", "password_hash", "body_md", "token"])
            entries = empire75.object_history(
                conn, self.empereur, "document", 42)
        self.assertEqual(entries[0]["fields"], ["titre"])
        with self.assertRaises(V75Error):
            with self.db.transaction() as conn:
                empire75.record_change(conn, self.empereur, "zzz",
                                       1, "creation")

    def test_statistiques_agregats_sans_contenu(self):
        self.db.audit("test.evenement", self.empereur.id,
                      "empereur", "DETAIL-SECRET-TEST", "127.0.0.1")
        self.db.audit("test.evenement", self.agent.id, "agent1",
                      "autre", "")
        stats = self.v75.usage(self.empereur, 30, "global")
        events = {r["event"]: r["n"] for r in stats["by_event"]}
        self.assertGreaterEqual(events.get("test.evenement", 0), 2)
        self.assertNotIn("DETAIL-SECRET-TEST", json.dumps(stats))
        own = self.v75.usage(self.agent, 30, "own")
        self.assertEqual(own["by_actor"], [])
        with self.assertRaises(V75Error):  # global réservé
            self.v75.usage(self.agent, 30, "global")

    def test_hub_et_rollback(self):
        self.v75.dispatch(self.agent.id, "general", "Bonjour")
        summary = self.v75.hub(self.agent)
        self.assertEqual(summary["unread"], 1)
        with self.assertRaises(RuntimeError):
            with self.db.transaction() as conn:
                empire75.create_template(
                    conn, self.agent, "document", "Annulé",
                    "X {{nom}}.")
                raise RuntimeError("annulation simulée")
        names = [t["name"] for t in self.v75.templates(self.agent)]
        self.assertNotIn("Annulé", names)


class TestFonctionsPuresConnexionBrute(unittest.TestCase):
    """API pure sur sqlite3 brut : schéma minimal miroir."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="imperium-v75-pur-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.conn = sqlite3.connect(os.path.join(self.tmp, "p.db"))
        self.addCleanup(self.conn.close)
        self.conn.executescript("""
            CREATE TABLE users (id INTEGER PRIMARY KEY,
                username TEXT, display_name TEXT, role TEXT,
                is_active INTEGER DEFAULT 1);
            CREATE TABLE audit_log (id INTEGER PRIMARY KEY,
                created_at TEXT, actor_id INTEGER,
                actor_username TEXT, event TEXT, details TEXT,
                ip TEXT);
            CREATE TABLE notifications (id INTEGER PRIMARY KEY,
                user_id INTEGER, kind TEXT, title TEXT, body TEXT,
                link TEXT, read_at TEXT, created_at TEXT);
            CREATE TABLE official_documents (id INTEGER PRIMARY KEY,
                kind TEXT, number TEXT, year INTEGER, seq INTEGER,
                title TEXT, recipient TEXT, body TEXT,
                personnel_id INTEGER, archive_document_id INTEGER,
                created_at TEXT, created_by TEXT);
            INSERT INTO users VALUES (1, 'empereur', 'Majesté',
                'EMPEREUR', 1);
            INSERT INTO users VALUES (2, 'agent1', 'Agent',
                'AGENT', 1);
        """)
        ensure_schema(self.conn)
        self.conn.commit()
        self.empereur = StubUser(1, "empereur", "EMPEREUR")
        self.agent = StubUser(2, "agent1", "AGENT")

    def test_dispatch_et_centre_purs(self):
        result = empire75.dispatch_notification(
            self.conn, 2, "documents", "Pur", now=NOW)
        self.assertEqual(result["interne"], "envoyee")
        center = empire75.list_notifications(self.conn, self.agent,
                                             now=NOW)
        self.assertEqual(center["unread"], 1)
        self.conn.rollback()  # rien n'a été commité par les fonctions
        center = empire75.list_notifications(self.conn, self.agent,
                                             now=NOW)
        self.assertEqual(center["items"], [])

    def test_diff_et_rendu_purs(self):
        self.assertEqual(diff_lines("a\nb", "a\nc")["additions"], 1)
        self.assertEqual(
            render_template_text("{{x}}", {"x": "1"}), "1")


if __name__ == "__main__":
    unittest.main()
