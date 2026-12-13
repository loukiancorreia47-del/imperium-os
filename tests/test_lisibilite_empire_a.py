"""Régressions de l'audit lisibilité (empire30/50/55/60).

Chaque test verrouille un défaut réel corrigé pendant l'audit :
comportement inchangé partout ailleurs. Base temporaire hors data/.
"""
import ast
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os.db import Database
from imperium_os.empire30 import (V3Error, V3Service, classify_document,
                                  detect_deadline, extract_pdf_text,
                                  extractive_summary)
from imperium_os.empire50 import V5Error, V5Service
from imperium_os.empire55 import V55Error, V55Service, generate_pdf
from imperium_os.empire60 import V60Error, V60Service
from imperium_os.identity import IdentityService
from imperium_os.modules import EmpireService

PASSWORD = "motdepasse-tres-long-1"
SRC = Path(__file__).resolve().parents[1] / "src" / "imperium_os"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.db = Database(os.path.join(self.tmp, "t.db"))
        self.identity = IdentityService(self.db)
        self.empereur = self.identity.create_emperor(
            "empereur", "Sa Majesté", PASSWORD)
        self.empire = EmpireService(self.db)
        self.v3 = V3Service(self.db, self.empire, None, None,
                            project_root=self.tmp)
        self.v5 = V5Service(self.db)
        self.v55 = V55Service(self.db)
        self.v60 = V60Service(self.db)


class TestEmpire30(Base):
    def test_resume_frequences_reelles_et_sans_doublon(self):
        # La phrase répétée sur le même sujet doit gagner (fréquence
        # réelle, pas seulement nombre de mots distincts), et une
        # phrase en double ne doit pas remplir tout le résumé.
        phrase_a = ("Le convoyeur DM12-1 demande une inspection "
                    "complète du moteur et des rouleaux.")
        phrase_b = ("Le convoyeur DM12-1 demande aussi le graissage "
                    "du moteur avant la reprise.")
        remplissage = " ".join([
            "Le jardinage printanier demande patience, arrosage "
            "régulier et taille soigneuse des rosiers anciens.",
            "Cette recette familiale mélange farine, beurre fondu, "
            "citron râpé puis cuisson lente au four traditionnel.",
            "Le voyage ferroviaire traverse plaines, tunnels, "
            "viaducs spectaculaires avant arrivée nocturne.",
            "La musique baroque privilégie clavecin, violoncelle, "
            "ornementations délicates et contrepoint savant.",
            "La peinture abstraite juxtapose pigments vifs, "
            "gestes spontanés, textures épaisses sur toile brute.",
            "L'astronomie amateur observe planètes lointaines, "
            "nébuleuses diffuses, comètes passagères au télescope.",
        ])
        texte = " ".join([phrase_a, phrase_a, phrase_b, remplissage])
        resume = extractive_summary(texte, sentences=2)
        self.assertIn("inspection", resume)
        self.assertEqual(resume.count("inspection"), 1)

    def test_echeance_apres_date_invalide(self):
        self.assertEqual(
            detect_deadline("Le 2026-02-30 puis le 2026-03-15."),
            "2026-03-15")
        self.assertEqual(detect_deadline("avant le 31/02/2026, "
                                          "sinon 15/03/2026"),
                         "2026-03-15")

    def test_classification_et_pdf_toleres(self):
        self.assertTrue(classify_document(None, None))
        self.assertTrue(classify_document("Titre", 12345))
        texte, note = extract_pdf_text(None)
        self.assertEqual(texte, "")
        self.assertTrue(note)

    def test_conseil_decide_une_seule_fois(self):
        sid = self.v3.council_ask(self.empereur, "Question de test ?")
        self.v3.council_decide(self.empereur, sid, "Décision retenue.")
        with self.assertRaises(V3Error):
            self.v3.council_decide(self.empereur, sid, "Encore.")

    def test_journal_jour_invalide_refuse(self):
        with self.assertRaises(V3Error):
            self.v3.generate_journal(self.empereur, "../../etc")

    def test_inbox_archive_une_seule_fois(self):
        iid = self.v3.inbox_add(self.empereur, "note", "Dépôt",
                                "Contenu du dépôt de test.")
        self.v3.inbox_archive(self.empereur, iid)
        with self.assertRaises(V3Error):
            self.v3.inbox_archive(self.empereur, iid)

    def test_import_contenu_non_textuel(self):
        rapport = self.v3.import_documents(
            self.empereur, [{"title": "Nombre", "content": 12345}])
        self.assertEqual(rapport["imported"], 1)
        self.assertEqual(rapport["errors"], 0)

    def test_tache_date_reelle_exigee(self):
        with self.assertRaises(V3Error):
            self.v3.create_task(self.empereur, "Tâche",
                                due_at="2026-02-30")

    def test_nombres_invalides_erreurs_metier(self):
        with self.assertRaises(V3Error):
            self.v3.economy_entry(self.empereur, "abc", "Libellé", "10")
        compte = self.v3.economy_account(self.empereur, "Budget test")
        with self.assertRaises(V3Error):
            self.v3.economy_entry(self.empereur, compte, "Libellé",
                                  "inf")
        with self.assertRaises(V3Error):
            self.v3.create_unit(self.empereur, "Unité", effectif="abc")
        with self.assertRaises(V3Error):
            self.v3.propose_amendment(self.empereur, "x", "Titre",
                                      "Corps")

    def test_sauvegarde_type_assaini(self):
        resultat = self.v3.backup_now(self.empereur,
                                      kind="../../echappe")
        self.assertNotIn("/", resultat["name"])
        self.assertNotIn("..", resultat["name"])
        self.assertTrue(
            (Path(self.tmp) / "sauvegardes" / resultat["name"]).is_file())

    def test_fichier_partage_et_signature_toleres(self):
        with self.assertRaises(V3Error):
            self.v3.shared_file_add(self.empereur, "x.txt", None)
        fid = self.v3.shared_file_add(
            self.empereur, "x.txt", b"bonjour",
            content_type="text/plain\r\nX-Injecte: 1")
        row = self.v3.shared_file_get(self.empereur, fid)
        self.assertNotIn("\r", row["content_type"])
        self.assertNotIn("\n", row["content_type"])
        with self.assertRaises(V3Error):
            self.v3.signature_save(self.empereur, None)


class TestEmpire50(Base):
    def test_automatisation_action_note_reelle(self):
        # Avant correction : 5 paramètres pour 4 « ? » et updated_at
        # manquant — la note n'était jamais créée.
        self.v5.create_goal(self.empereur, "Objectif atteint",
                            project="Autre")
        gid = self.db.query_one("SELECT id FROM goals")["id"]
        self.v5.update_goal(self.empereur, gid, progress=100)
        self.v5.create_automation(self.empereur, "Note auto",
                                  "objectif_termine", "note",
                                  "Objectif terminé, bravo")
        produits = self.v5.run_automations(self.empereur)
        self.assertTrue(produits)
        notes = self.db.query("SELECT title FROM notes")
        self.assertEqual([n["title"] for n in notes],
                         ["Objectif terminé, bravo"])

    def test_objectif_validation_avant_ecriture(self):
        gid = self.v5.create_goal(self.empereur, "Objectif")
        with self.assertRaises(V5Error):
            self.v5.update_goal(self.empereur, gid, status="EN PAUSE",
                                progress="abc")
        goal = self.v5.list_goals()[0]
        self.assertEqual(goal["status"], "EN COURS")  # rien n'a bougé

    def test_limites_et_mois_invalides_toleres(self):
        self.assertEqual(self.v5.list_interventions("abc"), [])
        self.assertEqual(self.v5.quality_log(None), [])
        with self.assertRaises(V5Error):
            self.v5.calendar_month(2026, 13)


class TestEmpire55(Base):
    def test_csv_anti_formule_espaces(self):
        doc_id = self.v55.create_rich_document(
            self.empereur, "Document", "  =2+5+cmd")
        self.assertTrue(doc_id)
        csv_text = self.v55.export_csv(self.empereur, "documents")
        self.assertIn("'  =2+5+cmd", csv_text)

    def test_regle_corrompue_en_base_ne_plante_pas(self):
        self.db.execute(
            "INSERT INTO v55_visual_rules(owner_id, name,"
            " conditions_json, actions_json, enabled, created_at)"
            " VALUES (?, 'Cassée', ?, ?, 1, '2026-01-01')",
            (self.empereur.id, json.dumps({"logic": "all",
                                           "conditions": ["nimporte"]}),
             json.dumps([{"kind": "inconnu", "text": "x"}])))
        self.assertEqual(self.v55.run_visual_rules(self.empereur), [])
        regles = self.v55.list_visual_rules(self.empereur)
        self.assertEqual(regles[0]["spec"]["conditions"], [])

    def test_theme_corrompu_repli_defaut(self):
        self.db.execute(
            "INSERT INTO v55_user_themes(user_id, name, background,"
            " surface, text_color, accent, updated_at)"
            " VALUES (?, 'Cassé', 'rouge', '#111111', '#ffffff',"
            " '#d4af37', '2026-01-01')", (self.empereur.id,))
        theme = self.v55.get_theme(self.empereur)
        self.assertFalse(theme["custom"])

    def test_condition_valeur_non_entiere_refusee(self):
        with self.assertRaises(V55Error):
            self.v55.validate_rule(
                [{"field": "heure", "op": ">", "value": 1.9}],
                [{"kind": "note", "text": "x"}])
        with self.assertRaises(V55Error):
            self.v55.validate_rule(
                [{"field": "heure", "op": ">", "value": True}],
                [{"kind": "note", "text": "x"}])

    def test_doublon_fichier_type_mis_a_jour(self):
        contenu = b"meme contenu texte\n"
        fid = self.v55.upload_file(self.empereur, "note.txt", contenu)
        fid2 = self.v55.upload_file(self.empereur, "note.md", contenu)
        self.assertEqual(fid, fid2)
        telecharge = self.v55.download_file(self.empereur, fid)
        self.assertEqual(telecharge["name"], "note.md")
        self.assertIn("markdown", telecharge["content_type"])

    def test_pdf_ligne_texte_simple(self):
        pdf = generate_pdf("Titre", [("Section", "Une seule ligne")])
        self.assertIn(b"Une seule ligne", pdf)


class TestEmpire60(Base):
    def _import_objectifs(self, payload):
        return self.v60.start_import(self.empereur, "objectifs",
                                     "csv", payload)

    def test_import_nombres_non_finis_rapport_propre(self):
        apercu = self._import_objectifs(
            "titre;progression\nObjectif A;inf\nObjectif B;1e999\n")
        lignes = apercu["report"]["lines"]
        self.assertEqual(apercu["report"]["invalid"], 2)
        for ligne in lignes:
            self.assertTrue(any("Progression invalide" in e
                                for e in ligne["errors"]))

    def test_import_categorie_chiffre_unicode(self):
        apercu = self.v60.start_import(
            self.empereur, "documents", "csv",
            "titre;categorie\nDoc A;²\n")
        ligne = apercu["report"]["lines"][0]
        self.assertTrue(any("Catégorie inconnue" in e
                            for e in ligne["errors"]))

    def test_vues_et_sessions_corrompues_tolerees(self):
        self.db.execute(
            "INSERT INTO v60_saved_views(user_id, module, name,"
            " params_json, created_at, updated_at)"
            " VALUES (?, 'module_disparu', 'Vue', '{}',"
            " '2026-01-01', '2026-01-01')", (self.empereur.id,))
        self.assertEqual(self.v60.list_saved_views(self.empereur), [])
        self.db.execute(
            "INSERT INTO v60_import_sessions(user_id, target, format,"
            " created_at) VALUES (?, 'cible_disparue', 'csv',"
            " '2026-01-01')", (self.empereur.id,))
        sessions = self.v60.list_import_sessions(self.empereur)
        self.assertEqual(sessions[0]["target_label"], "cible_disparue")

    def test_fiche_states_visibilite(self):
        decision = self.empire.create_decision(
            self.empereur, "Décision visible", "2026-12-13", "Corps.",
            "VALIDÉ", "7874")
        self.v60.toggle_favorite(self.empereur, "decision",
                                 decision["id"])
        etats = self.v60.fiche_states(
            self.empereur, "decision", [decision["id"], 999999, "abc"])
        self.assertEqual(list(etats), [decision["id"]])
        self.assertTrue(etats[decision["id"]]["favorite"])


class TestLisibilite(unittest.TestCase):
    """Le contrat de lisibilité : chaque fonction publique des quatre
    modules a une docstring en français simple."""

    def test_docstrings_fonctions_publiques(self):
        manquantes = []
        for nom in ("empire30", "empire50", "empire55", "empire60"):
            arbre = ast.parse((SRC / f"{nom}.py").read_text(
                encoding="utf-8"))
            self.assertTrue(ast.get_docstring(arbre), nom)
            # API publique = niveau module + méthodes des classes
            # (les petites fonctions imbriquées sont internes).
            publics = []
            for noeud in arbre.body:
                if isinstance(noeud, (ast.FunctionDef, ast.ClassDef)):
                    publics.append(noeud)
                if isinstance(noeud, ast.ClassDef):
                    publics.extend(
                        m for m in noeud.body
                        if isinstance(m, ast.FunctionDef))
            for noeud in publics:
                if noeud.name.startswith("_"):
                    continue
                if not ast.get_docstring(noeud):
                    manquantes.append(
                        f"{nom}:{noeud.lineno} {noeud.name}")
        self.assertEqual(manquantes, [])


if __name__ == "__main__":
    unittest.main()
