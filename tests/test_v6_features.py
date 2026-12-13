"""Tests V6.0 : schéma v8, favoris/épingles, commentaires, historique,
vues enregistrées, import guidé, notifications, corbeille unifiée,
listes triables. Base temporaire hors data/, nettoyée après chaque test.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os.db import Database, iso, utcnow
from imperium_os.empire60 import (V60Error, V60Service, ensure_schema,
                                  migrate_v8)
from imperium_os.identity import IdentityService
from imperium_os.modules import CONFIDENTIAL_CATEGORY, EmpireService


class V60Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = Database(os.path.join(self.tmp, "t.db"))
        self.identity = IdentityService(self.db)
        self.empereur = self.identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.agent = self.identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.admin = self.identity.create_account(
            self.empereur, "admin1", "Admin Un",
            "motdepasse-admin-123", "ADMINISTRATEUR")
        self.v60 = V60Service(self.db)
        self.empire = EmpireService(self.db)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def decision(self, title="Décision de test", status="PROPOSÉ"):
        return self.empire.create_decision(
            self.empereur, title, "2026-12-13", "Corps.", status,
            "7874")

    def document(self, title="Document de test",
                 category="10 — Rapports"):
        return self.empire.create_document(
            self.empereur, title, category, "VALIDÉ", "Contenu.")


class TestSchemaV8(V60Base):
    def test_migration_idempotente_sans_perte(self):
        decision = self.decision()
        self.assertGreaterEqual(migrate_v8(self.db), 8)
        self.assertGreaterEqual(migrate_v8(self.db), 8)  # rejouable
        ensure_schema(self.db)
        tables = {r[0] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("v60_favorites", "v60_comments",
                      "v60_saved_views", "v60_import_sessions"):
            self.assertIn(table, tables)
        self.assertEqual(len(self.identity.list_users()), 3)
        self.assertIsNotNone(
            self.empire.get_decision(self.empereur, decision["id"]))


class TestFavoris(V60Base):
    def test_cycle_complet_et_ordre(self):
        d1 = self.decision("Première")
        d2 = self.decision("Deuxième")
        self.assertEqual(
            self.v60.toggle_favorite(self.agent, "decision", d1["id"]),
            "ajoute")
        self.assertEqual(
            self.v60.toggle_favorite(self.agent, "decision", d2["id"],
                                     pinned=True), "epingle")
        items = self.v60.list_favorites(self.agent)
        # Épinglé d'abord.
        self.assertEqual([i["title"] for i in items],
                         ["Deuxième", "Première"])
        # Ordre personnel dans le groupe non épinglé.
        d3 = self.decision("Troisième")
        self.v60.toggle_favorite(self.agent, "decision", d3["id"])
        fav3 = next(i for i in self.v60.list_favorites(self.agent)
                    if i["title"] == "Troisième")
        self.assertTrue(
            self.v60.move_favorite(self.agent, fav3["id"], "haut"))
        titles = [i["title"] for i in self.v60.list_favorites(self.agent)]
        self.assertEqual(titles, ["Deuxième", "Troisième", "Première"])
        # Bascule : retrait, puis épingle/désépingle.
        self.assertEqual(
            self.v60.toggle_favorite(self.agent, "decision", d1["id"]),
            "retire")
        self.assertEqual(
            self.v60.toggle_favorite(self.agent, "decision", d2["id"],
                                     pinned=True), "desepingle")
        # Isolation par utilisateur.
        self.assertEqual(self.v60.list_favorites(self.admin), [])

    def test_page_epinglable_et_liste_blanche(self):
        self.assertEqual(
            self.v60.toggle_favorite(self.agent, "page", "/dashboard",
                                     pinned=True), "epingle")
        items = self.v60.list_favorites(self.agent, kind="page")
        self.assertEqual(items[0]["title"], "Salle de contrôle")
        with self.assertRaises(V60Error):  # URL externe refusée
            self.v60.toggle_favorite(self.agent, "page",
                                     "https://exemple.invalid")
        with self.assertRaises(V60Error):  # page inconnue refusée
            self.v60.toggle_favorite(self.agent, "page", "/pirate")
        with self.assertRaises(V60Error):  # type inconnu
            self.v60.toggle_favorite(self.agent, "tresor", 1)

    def test_confidentiel_invisible_et_disparu_sans_fuite(self):
        secret = self.document("Secret d'État", CONFIDENTIAL_CATEGORY)
        with self.assertRaises(V60Error):  # l'AGENT ne peut pas épingler
            self.v60.toggle_favorite(self.agent, "document",
                                     secret["id"])
        self.v60.toggle_favorite(self.empereur, "document",
                                 secret["id"])
        # Suppression douce : le titre n'est plus resservi.
        self.db.execute(
            "UPDATE documents SET deleted_at = ? WHERE id = ?",
            (iso(utcnow()), secret["id"]))
        items = self.v60.list_favorites(self.empereur)
        self.assertFalse(items[0]["available"])
        self.assertNotIn("Secret", items[0]["title"])

    def test_objectif_et_tache(self):
        now = iso(utcnow())
        goal_id = self.db.execute(
            "INSERT INTO goals(title, created_at, updated_at)"
            " VALUES ('Objectif test', ?, ?)", (now, now))
        task_id = self.db.execute(
            "INSERT INTO tasks(title, created_at, updated_at)"
            " VALUES ('Tâche test', ?, ?)", (now, now))
        self.v60.toggle_favorite(self.agent, "objectif", goal_id)
        self.v60.toggle_favorite(self.agent, "tache", task_id)
        titles = {i["title"] for i in self.v60.list_favorites(self.agent)}
        self.assertEqual(titles, {"Objectif test", "Tâche test"})


class TestCommentaires(V60Base):
    def test_fil_reponse_suppression_permissions(self):
        decision = self.decision()
        root = self.v60.add_comment(self.agent, "decision",
                                    decision["id"], "Premier avis.")
        reply = self.v60.add_comment(self.admin, "decision",
                                     decision["id"], "Réponse.",
                                     parent_id=root)
        thread = self.v60.list_comments(self.empereur, "decision",
                                        decision["id"])
        self.assertEqual(len(thread), 1)
        self.assertEqual(thread[0]["replies"][0]["id"], reply)
        # Un tiers ne supprime pas le commentaire d'autrui.
        with self.assertRaises(V60Error):
            self.v60.delete_comment(self.admin, root)
        # L'EMPEREUR peut ; le fil reste lisible, corps masqué.
        self.v60.delete_comment(self.empereur, root)
        thread = self.v60.list_comments(self.agent, "decision",
                                        decision["id"])
        self.assertTrue(thread[0]["deleted"])
        self.assertEqual(thread[0]["body"], "")
        self.assertEqual(len(thread[0]["replies"]), 1)
        # L'auteur supprime le sien.
        self.v60.delete_comment(self.admin, reply)
        self.assertEqual(
            self.v60.comment_count(self.empereur, "decision",
                                   decision["id"]), 0)

    def test_validation_et_parent_et_audit_sans_corps(self):
        decision = self.decision()
        other = self.decision("Autre décision")
        foreign = self.v60.add_comment(self.agent, "decision",
                                       other["id"], "Ailleurs.")
        with self.assertRaises(V60Error):  # parent d'un autre objet
            self.v60.add_comment(self.agent, "decision", decision["id"],
                                 "Réponse orpheline", parent_id=foreign)
        with self.assertRaises(V60Error):  # vide
            self.v60.add_comment(self.agent, "decision", decision["id"],
                                 "   ")
        with self.assertRaises(V60Error):  # trop long
            self.v60.add_comment(self.agent, "decision", decision["id"],
                                 "x" * 4001)
        with self.assertRaises(V60Error):  # type non commentable
            self.v60.add_comment(self.agent, "tache", 1, "Non.")
        self.v60.add_comment(self.agent, "decision", decision["id"],
                             "Corps confidentiel du commentaire")
        audit = " ".join(r["details"] for r in self.db.query(
            "SELECT details FROM audit_log"
            " WHERE event LIKE 'v60.commentaire.%'"))
        self.assertNotIn("Corps confidentiel", audit)
        self.assertIn(f"[decision#{decision['id']}]", audit)

    def test_document_confidentiel_et_notification(self):
        secret = self.document("Secret", CONFIDENTIAL_CATEGORY)
        with self.assertRaises(V60Error):
            self.v60.add_comment(self.agent, "document", secret["id"],
                                 "Je ne devrais pas voir ceci.")
        decision = self.decision()
        self.v60.add_comment(self.agent, "decision", decision["id"],
                             "Avis de l'agent.")
        # L'EMPEREUR est notifié, l'auteur non.
        self.assertEqual(
            self.v60.notifications_since(self.empereur, 0)["unread"], 1)
        self.assertEqual(
            self.v60.notifications_since(self.agent, 0)["unread"], 0)


class TestHistorique(V60Base):
    def test_fusion_audit_commentaires_objet(self):
        decision = self.decision("Décision historique")
        self.v60.toggle_favorite(self.agent, "decision", decision["id"])
        self.v60.add_comment(self.agent, "decision", decision["id"],
                             "Note de suivi.")
        history = self.v60.object_history(self.empereur, "decision",
                                          decision["id"])
        sources = {e["source"] for e in history}
        self.assertEqual(sources, {"objet", "audit", "commentaire"})
        details = " ".join(e["detail"] for e in history)
        self.assertIn("Décision historique", details)  # audit ancien
        self.assertIn("Note de suivi.", details)
        # Objet invisible : historique refusé sans fuite.
        secret = self.document("Secret", CONFIDENTIAL_CATEGORY)
        with self.assertRaises(V60Error):
            self.v60.object_history(self.agent, "document", secret["id"])


class TestListesEtVues(V60Base):
    def setUp(self):
        super().setUp()
        self.decision("Alpha", "VALIDÉ")
        self.decision("Beta", "PROPOSÉ")
        self.decision("Gamma", "VALIDÉ")

    def test_tri_filtre_pagination_serveur(self):
        listing = self.v60.list_module(
            self.agent, "decisions",
            {"statut": "VALIDÉ", "tri": "title", "sens": "desc"})
        self.assertEqual([i["title"] for i in listing["items"]],
                         ["Gamma", "Alpha"])
        listing = self.v60.list_module(
            self.agent, "decisions", {"q": "alph", "tri": "title"})
        self.assertEqual(listing["total"], 1)
        # Tri inconnu / injection : retombe sur le défaut, pas de SQL.
        listing = self.v60.list_module(
            self.agent, "decisions",
            {"tri": "title; DROP TABLE decisions", "sens": "x"})
        self.assertEqual(listing["params"]["tri"], "title")
        self.assertEqual(listing["total"], 3)
        with self.assertRaises(V60Error):
            self.v60.list_module(self.agent, "tresor", {})

    def test_documents_confidentiels_filtres(self):
        self.document("Public")
        self.document("Secret", CONFIDENTIAL_CATEGORY)
        listing = self.v60.list_module(self.agent, "documents", {})
        titles = [i["title"] for i in listing["items"]]
        self.assertIn("Public", titles)
        self.assertNotIn("Secret", titles)
        listing = self.v60.list_module(self.empereur, "documents", {})
        self.assertIn("Secret", [i["title"] for i in listing["items"]])

    def test_vues_enregistrees_cycle(self):
        view_id = self.v60.save_view(
            self.agent, "decisions", "Validées A→Z",
            {"statut": "VALIDÉ", "tri": "title", "sens": "asc"})
        views = self.v60.list_saved_views(self.agent, "decisions")
        self.assertEqual(len(views), 1)
        self.assertEqual(views[0]["params"]["statut"], "VALIDÉ")
        # Réapplication : le filtre produit bien la liste attendue.
        listing = self.v60.list_module(self.agent, "decisions",
                                       views[0]["params"])
        self.assertEqual([i["title"] for i in listing["items"]],
                         ["Alpha", "Gamma"])
        # Même nom : remplacement, pas de doublon.
        self.v60.save_view(self.agent, "decisions", "Validées A→Z",
                           {"statut": "PROPOSÉ"})
        self.assertEqual(
            len(self.v60.list_saved_views(self.agent)), 1)
        # Isolation et suppression.
        self.assertEqual(self.v60.list_saved_views(self.admin), [])
        with self.assertRaises(V60Error):
            self.v60.delete_saved_view(self.admin, view_id)
        self.v60.delete_saved_view(self.agent, view_id)
        self.assertEqual(self.v60.list_saved_views(self.agent), [])


class TestImport(V60Base):
    def test_csv_apercu_sans_ecriture_puis_confirmation(self):
        payload = ("Titre;Échéance;Priorité\n"
                   "Tâche A;2026-12-20;Haute\n"
                   ";2026-13-40;Urgentissime\n"
                   "Tâche B;;Basse\n")
        preview = self.v60.start_import(self.empereur, "taches", "csv",
                                        payload)
        self.assertEqual(preview["mapping"]["titre"], "Titre")
        self.assertEqual(preview["mapping"]["echeance"], "Échéance")
        report = preview["report"]
        self.assertEqual((report["valid"], report["invalid"]), (2, 1))
        self.assertTrue(report["lines"][1]["errors"])
        # Aucune écriture avant confirmation.
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM tasks")[0], 0)
        result = self.v60.confirm_import(self.empereur, preview["id"])
        self.assertEqual(result["imported"], 2)
        self.assertEqual(result["ignored"], 1)
        titles = [r[0] for r in self.db.query(
            "SELECT title FROM tasks ORDER BY id")]
        self.assertEqual(titles, ["Tâche A", "Tâche B"])
        # Double confirmation refusée, rien de réimporté.
        with self.assertRaises(V60Error):
            self.v60.confirm_import(self.empereur, preview["id"])
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM tasks")[0], 2)

    def test_json_correspondance_manuelle_et_tout_ou_rien(self):
        payload = json.dumps([
            {"intitule": "Décision JSON", "etat": "validé",
             "quand": "2026-12-13"},
            {"intitule": "", "etat": "???", "quand": "demain"},
        ])
        preview = self.v60.start_import(self.empereur, "decisions",
                                        "json", payload)
        # « quand » n'est pas un alias de date : correspondance manuelle.
        preview = self.v60.import_preview(
            self.empereur, preview["id"],
            {"titre": "intitule", "statut": "etat", "date": "quand",
             "corps": "", "auteur": ""})
        self.assertEqual(preview["report"]["valid"], 1)
        with self.assertRaises(V60Error):  # tout ou rien
            self.v60.confirm_import(self.empereur, preview["id"],
                                    mode="tout")
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM decisions")[0], 0)
        result = self.v60.confirm_import(self.empereur, preview["id"])
        self.assertEqual(result["imported"], 1)
        row = self.db.query_one("SELECT * FROM decisions")
        self.assertEqual(row["status"], "VALIDÉ")

    def test_personnel_et_equipements(self):
        preview = self.v60.start_import(
            self.empereur, "personnel", "csv",
            "nom,fonction,grade,departement\n"
            "Jeanne Test,Archiviste,Agent impérial,\n"
            "Fantôme,,,Département Inexistant\n")
        self.assertEqual(preview["report"]["valid"], 1)
        self.assertIn("Département introuvable",
                      preview["report"]["lines"][1]["errors"][0])
        self.v60.confirm_import(self.empereur, preview["id"])
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM personnel")[0], 1)

        preview = self.v60.start_import(
            self.empereur, "equipements", "json", json.dumps([
                {"nom": "Convoyeur test", "code": "CT-1",
                 "criticite": "Critique", "intervalle_jours": 30,
                 "prochain_entretien": "2027-01-15"},
                {"nom": "Machine douteuse", "intervalle_jours": -5},
            ]))
        self.assertEqual(preview["report"]["valid"], 1)
        self.v60.confirm_import(self.empereur, preview["id"])
        row = self.db.query_one("SELECT * FROM equipment")
        self.assertEqual(row["code"], "CT-1")
        self.assertEqual(row["interval_days"], 30)

    def test_permissions_annulation_et_erreurs(self):
        with self.assertRaises(V60Error):  # AGENT : pas d'écriture tâches
            self.v60.start_import(self.agent, "taches", "csv",
                                  "titre\nX\n")
        targets_agent = self.v60.import_targets(self.agent)
        self.assertEqual(targets_agent, [])
        with self.assertRaises(V60Error):  # JSON illisible
            self.v60.start_import(self.empereur, "taches", "json",
                                  "{pas du json")
        with self.assertRaises(V60Error):  # CSV sans lignes
            self.v60.start_import(self.empereur, "taches", "csv",
                                  "titre\n")
        preview = self.v60.start_import(self.empereur, "taches", "csv",
                                        "titre\nÀ annuler\n")
        self.v60.cancel_import(self.empereur, preview["id"])
        with self.assertRaises(V60Error):
            self.v60.confirm_import(self.empereur, preview["id"])
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM tasks")[0], 0)
        # Session d'un autre utilisateur : invisible.
        preview = self.v60.start_import(self.empereur, "taches", "csv",
                                        "titre\nPrivée\n")
        with self.assertRaises(V60Error):
            self.v60.import_preview(self.admin, preview["id"])

    def test_doublons_signales_en_avertissement(self):
        self.decision("Déjà là")
        preview = self.v60.start_import(
            self.empereur, "decisions", "csv",
            "titre\nDéjà là\nNouvelle\nNouvelle\n")
        warnings = [l["warnings"] for l in preview["report"]["lines"]]
        self.assertTrue(any("existe déjà" in w for w in warnings[0]))
        self.assertTrue(any("Doublon" in w for w in warnings[2]))
        self.assertEqual(preview["report"]["valid"], 3)


class TestNotifications(V60Base):
    def test_curseur_et_isolation(self):
        now = iso(utcnow())
        for title in ("Un", "Deux"):
            self.db.execute(
                "INSERT INTO notifications(user_id, title, created_at)"
                " VALUES (?, ?, ?)", (self.agent.id, title, now))
        state = self.v60.notifications_since(self.agent, 0)
        self.assertEqual(state["items"], [])  # curseur initial
        self.assertEqual(state["unread"], 2)
        cursor = state["last_id"]
        self.db.execute(
            "INSERT INTO notifications(user_id, title, created_at)"
            " VALUES (?, 'Trois', ?)", (self.agent.id, now))
        state = self.v60.notifications_since(self.agent, cursor)
        self.assertEqual([i["title"] for i in state["items"]], ["Trois"])
        # Isolation : l'admin ne voit pas celles de l'agent.
        self.assertEqual(
            self.v60.notifications_since(self.admin, 0)["unread"], 0)


class TestCorbeilleUnifiee(V60Base):
    def test_sources_restauration_permissions(self):
        decision = self.decision("À restaurer")
        task_id = self.db.execute(
            "INSERT INTO tasks(title, created_at, updated_at)"
            " VALUES ('Tâche orpheline', ?, ?)",
            (iso(utcnow()), iso(utcnow())))
        now = iso(utcnow())
        # Source 1 : trash_items existant.
        trash_id = self.db.execute(
            "INSERT INTO trash_items(kind, ref_id, title, deleted_at,"
            " deleted_by) VALUES ('decision', ?, ?, ?, 'empereur')",
            (decision["id"], decision["title"], now))
        self.db.execute(
            "UPDATE decisions SET deleted_at = ? WHERE id = ?",
            (now, decision["id"]))
        # Source 2 : suppression douce orpheline.
        self.db.execute(
            "UPDATE tasks SET deleted_at = ? WHERE id = ?",
            (now, task_id))
        trash = self.v60.unified_trash(self.empereur)
        self.assertEqual(trash["total"], 2)
        sources = {i["source"] for i in trash["items"]}
        self.assertEqual(sources, {"corbeille", "orphelin"})
        # Filtre par type.
        trash = self.v60.unified_trash(self.empereur, kind="tache")
        self.assertEqual(trash["total"], 1)
        # Permissions : trash.manage est EMPEREUR seul (existant).
        with self.assertRaises(V60Error):
            self.v60.unified_trash(self.admin)
        with self.assertRaises(V60Error):
            self.v60.restore_trash_item(self.agent, "orphelin",
                                        kind="tache", ref_id=task_id)
        # Restaurations.
        self.v60.restore_trash_item(self.empereur, "corbeille",
                                    trash_id=trash_id)
        self.assertIsNotNone(
            self.empire.get_decision(self.empereur, decision["id"]))
        self.v60.restore_trash_item(self.empereur, "orphelin",
                                    kind="tache", ref_id=task_id)
        self.assertEqual(self.v60.unified_trash(self.empereur)["total"],
                         0)
        with self.assertRaises(V60Error):  # déjà restauré
            self.v60.restore_trash_item(self.empereur, "corbeille",
                                        trash_id=trash_id)


if __name__ == "__main__":
    unittest.main()
