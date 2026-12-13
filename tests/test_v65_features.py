"""Tests V6.5 : suggestions sourcées, résumés extractifs, recherche
sémantique Ollama locale (faux transport injecté, aucun réseau réel),
récurrences idempotentes, rappels anti-doublon, tableaux par rôle,
présentation plein écran et échappement HTML.

Base temporaire hors data/, nettoyée après chaque test.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os.db import Database, iso, utcnow
from imperium_os.empire65 import (
    OllamaEmbedder, V65Error, V65Service, cosine_similarity,
    describe_rule, ensure_schema, extractive_summary, group_reminders,
    next_occurrences, occurrences_between, presentation_from_text,
    validate_rule)
from imperium_os.identity import IdentityService
from imperium_os.modules import CONFIDENTIAL_CATEGORY
from imperium_os import views65

TODAY = "2026-12-13"
NOW = "2026-12-13T08:00:00+00:00"


class V65Base(unittest.TestCase):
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
        self.v65 = V65Service(self.db)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- fabriques de données réelles -------------------------------------
    def task(self, title, due, priority="Normale", status="À faire"):
        return self.db.execute(
            "INSERT INTO tasks(title, due_at, priority, status,"
            " created_at, created_by, updated_at)"
            " VALUES (?, ?, ?, ?, ?, 'test', ?)",
            (title, due, priority, status, NOW, NOW))

    def goal(self, title, progress=10, target="", updated=NOW,
             status="EN COURS"):
        return self.db.execute(
            "INSERT INTO goals(title, description, project, status,"
            " progress, target_date, created_at, created_by, updated_at)"
            " VALUES (?, 'Description.', 'IMPERIUM OS', ?, ?, ?, ?,"
            " 'test', ?)",
            (title, status, progress, target, NOW, updated))

    def equipment(self, name, next_service, criticality="Normale",
                  status="En service"):
        return self.db.execute(
            "INSERT INTO equipment(name, criticality, status,"
            " next_service, created_at, created_by, updated_at)"
            " VALUES (?, ?, ?, ?, ?, 'test', ?)",
            (name, criticality, status, next_service, NOW, NOW))

    def decision(self, title, status="PROPOSÉ",
                 updated="2026-11-01T08:00:00+00:00"):
        return self.db.execute(
            "INSERT INTO decisions(title, decision_date, body, status,"
            " created_at, updated_at) VALUES (?, '2026-11-01', 'Corps.',"
            " ?, ?, ?)", (title, status, updated, updated))

    def document(self, title, content="Contenu.", category="10 — Rapports",
                 status="VALIDÉ", updated=NOW):
        return self.db.execute(
            "INSERT INTO documents(title, category, status, content,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (title, category, status, content, updated, updated))


class TestSchema(V65Base):
    def test_tables_additives_idempotentes_sans_version(self):
        before = self.db.schema_version()
        ensure_schema(self.db)
        ensure_schema(self.db)
        tables = {r[0] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("v65_recurrence_rules", "v65_recurrence_runs",
                      "v65_reminder_keys", "v65_embeddings"):
            self.assertIn(table, tables)
        self.assertEqual(self.db.schema_version(), before)


class TestSuggestions(V65Base):
    def seed(self):
        self.task("Tâche en retard", "2026-12-10", "Haute")
        self.task("Tâche du jour", TODAY, "Impériale")
        self.task("Tâche lointaine", "2027-02-01")
        self.task("Tâche terminée en retard", "2026-12-01",
                  status="Terminée")
        self.equipment("Convoyeur DM12-1", "2026-12-12", "Critique",
                       "En panne")
        self.equipment("Machine lointaine", "2027-03-01")
        self.goal("Objectif stagnant", 20, "",
                  updated="2026-10-01T08:00:00+00:00")
        self.goal("Objectif cible proche", 80, "2026-12-20")
        self.decision("Décision ancienne")
        self.db.execute(
            "INSERT INTO pending_actions(kind, title, status,"
            " created_at) VALUES ('test', 'Valider le rapport',"
            " 'En attente', ?)", (NOW,))
        self.db.execute(
            "INSERT INTO notifications(user_id, title, created_at)"
            " VALUES (?, 'Bonjour', ?)", (self.empereur.id, NOW))

    def test_suggestions_sourcesses_et_triees(self):
        self.seed()
        suggestions = self.v65.suggestions(self.empereur, TODAY)
        titles = [s["title"] for s in suggestions]
        self.assertTrue(any("Tâche en retard" in t for t in titles))
        self.assertTrue(any("Convoyeur DM12-1" in t for t in titles))
        self.assertTrue(any("sans mise à jour" in t for t in titles))
        self.assertTrue(any("Décision ancienne" in t for t in titles))
        self.assertTrue(any("Valider le rapport" in t for t in titles))
        self.assertFalse(any("lointaine" in t for t in titles))
        self.assertFalse(any("terminée" in t for t in titles))
        scores = [s["score"] for s in suggestions]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for suggestion in suggestions:
            self.assertIn(suggestion["source_table"],
                          {"tasks", "equipment", "interventions",
                           "goals", "decisions", "documents",
                           "pending_actions", "inbox_items",
                           "calendar_events", "notifications"})
            self.assertTrue(suggestion["link"].startswith("/"))
        # Déterminisme : même entrée, même sortie.
        self.assertEqual(suggestions,
                         self.v65.suggestions(self.empereur, TODAY))

    def test_filtrage_par_role_et_confidentiel(self):
        self.seed()
        self.document("Secret à vérifier", category=CONFIDENTIAL_CATEGORY,
                      status="À VÉRIFIER",
                      updated="2026-10-01T08:00:00+00:00")
        agent_titles = [s["title"] for s in
                        self.v65.suggestions(self.agent, TODAY)]
        emperor_titles = [s["title"] for s in
                          self.v65.suggestions(self.empereur, TODAY)]
        # L'action en attente et le confidentiel sont réservés.
        self.assertFalse(any("Valider le rapport" in t
                             for t in agent_titles))
        self.assertFalse(any("Secret à vérifier" in t
                             for t in agent_titles))
        self.assertTrue(any("Secret à vérifier" in t
                            for t in emperor_titles))
        # Les notifications sont personnelles.
        self.assertFalse(any("notification" in t.lower()
                             for t in agent_titles))


class TestResumeExtractif(V65Base):
    TEXT = ("Le convoyeur transporte les croquettes vers le remplissage. "
            "Le ciel est bleu ce matin. "
            "La maintenance du convoyeur exige un contrôle des rouleaux "
            "du convoyeur chaque semaine. "
            "Un chat dort sur le toit. "
            "Le remplissage dépend directement du convoyeur et de sa "
            "maintenance régulière.")

    def test_extractif_verbatim_et_etiquete(self):
        result = extractive_summary(self.TEXT, max_sentences=2)
        self.assertEqual(result["method"], "extractif")
        self.assertIn("sans IA", result["label"])
        self.assertEqual(len(result["sentences"]), 2)
        for sentence in result["sentences"]:
            self.assertIn(sentence, self.TEXT)  # mot pour mot
        self.assertTrue(any("convoyeur" in s
                            for s in result["sentences"]))
        self.assertEqual(result, extractive_summary(self.TEXT, 2))

    def test_vide_et_bornes(self):
        self.assertEqual(extractive_summary("")["summary"], "")
        self.assertEqual(extractive_summary(None)["sentence_count"], 0)
        long_sentence = "Mot " * 500 + "fin."
        result = extractive_summary(long_sentence, max_chars=100)
        self.assertLessEqual(len(result["summary"]), 100)

    def test_resume_fiche_et_confidentiel(self):
        doc = self.document("Fiche convoyeur", self.TEXT)
        result = self.v65.summarize_object(self.agent, "document", doc)
        self.assertEqual(result["title"], "Fiche convoyeur")
        self.assertTrue(result["summary"])
        secret = self.document("Secret", self.TEXT,
                               category=CONFIDENTIAL_CATEGORY)
        with self.assertRaises(V65Error):
            self.v65.summarize_object(self.agent, "document", secret)
        self.assertTrue(self.v65.summarize_object(
            self.empereur, "document", secret)["summary"])
        with self.assertRaises(V65Error):
            self.v65.summarize_object(self.agent, "inconnu", 1)
        with self.assertRaises(V65Error):
            self.v65.summarize_object(self.agent, "document", 999999)


def fake_transport_factory(calls):
    """Faux Ollama : synonymes -> même dimension, aucun réseau."""
    groups = (("convoyeur", "maintenance", "reparer", "réparer",
               "machine", "rouleaux"),
              ("recette", "cuisine", "gateau", "gâteau"),
              ("empire", "empereur", "decret", "décret"))

    def transport(url, payload, timeout):
        calls.append((url, payload, timeout))
        assert url.endswith("/api/embed")
        assert timeout <= 10
        vectors = []
        for text in payload["input"]:
            lowered = text.lower()
            vectors.append([float(sum(lowered.count(word)
                                       for word in group))
                            for group in groups] + [0.1])
        return {"embeddings": vectors}
    return transport


class TestSemantique(V65Base):
    def seed_corpus(self):
        self.document("Entretien du convoyeur",
                      "La maintenance du convoyeur et des rouleaux.")
        self.document("Recette de gâteau", "Cuisine : la recette du "
                                           "gâteau impérial.")
        self.document("Secret machine", "maintenance convoyeur secret",
                      category=CONFIDENTIAL_CATEGORY)

    def test_cosinus_pur(self):
        self.assertAlmostEqual(cosine_similarity([1, 0], [1, 0]), 1.0)
        self.assertAlmostEqual(cosine_similarity([1, 0], [0, 1]), 0.0)
        self.assertEqual(cosine_similarity([], []), 0.0)
        self.assertEqual(cosine_similarity([1], [1, 2]), 0.0)
        self.assertEqual(cosine_similarity([0, 0], [1, 1]), 0.0)
        self.assertEqual(cosine_similarity(["x"], [1]), 0.0)
        self.assertEqual(cosine_similarity([float("nan")], [1]), 0.0)

    def test_semantique_avec_faux_transport_et_cache(self):
        self.seed_corpus()
        calls = []
        embedder = OllamaEmbedder(
            "http://127.0.0.1:11434", "modele-test", timeout=2,
            transport=fake_transport_factory(calls))
        service = V65Service(self.db, embedder=embedder)
        result = service.semantic_search(self.agent, "réparer la machine")
        self.assertEqual(result["mode"], "semantique-ollama")
        self.assertEqual(result["model"], "modele-test")
        self.assertEqual(result["results"][0]["title"],
                         "Entretien du convoyeur")
        # Le document confidentiel n'est ni envoyé ni affiché à l'agent.
        self.assertNotIn("Secret machine",
                         [r["title"] for r in result["results"]])
        sent = " ".join(text for _u, payload, _t in calls
                        for text in payload["input"])
        self.assertNotIn("secret", sent.lower())
        first_calls = len(calls)
        again = service.semantic_search(self.agent, "réparer la machine")
        self.assertEqual(again["results"], result["results"])
        # Cache : seul le vecteur de la requête est recalculé.
        self.assertEqual(len(calls), first_calls + 1)

    def test_repli_lexical_honnete_si_ollama_absent(self):
        self.seed_corpus()

        def broken(url, payload, timeout):
            raise ConnectionRefusedError("connexion refusée")

        service = V65Service(self.db, embedder=OllamaEmbedder(
            transport=broken))
        result = service.semantic_search(self.agent, "convoyeur")
        self.assertEqual(result["mode"], "lexical-repli")
        self.assertIn("injoignable", result["reason"])
        self.assertEqual(result["results"][0]["title"],
                         "Entretien du convoyeur")

    def test_url_loopback_uniquement(self):
        for url in ("http://192.168.1.20:11434",
                    "https://example.com:11434",
                    "http://127.0.0.1:11434/chemin",
                    "http://user@127.0.0.1:11434"):
            with self.assertRaises(V65Error, msg=url):
                OllamaEmbedder(url)
        OllamaEmbedder("http://localhost:11434")
        OllamaEmbedder("http://[::1]:11434")

    def test_reponses_malformees(self):
        for payload in ({"embeddings": [[1.0]]},          # mauvaise taille
                        {"embeddings": [["x"], [1.0]]},   # non numérique
                        {"error": "modèle absent"},
                        {"rien": True}):
            embedder = OllamaEmbedder(
                transport=lambda u, p, t, payload=payload: payload)
            with self.assertRaises(V65Error):
                embedder.embed(["a", "b"])
        legacy = OllamaEmbedder(
            transport=lambda u, p, t: {"embedding": [1.0, 2.0]})
        self.assertEqual(legacy.embed(["a"]), [[1.0, 2.0]])


class TestRecurrencePure(unittest.TestCase):
    def test_quotidienne_intervalle_et_fin(self):
        rule = {"title": "Rapport", "frequency": "quotidienne",
                "interval_n": 3, "start_date": "2026-12-13",
                "until_date": "2026-12-22"}
        self.assertEqual(next_occurrences(rule, count=10),
                         ["2026-12-13", "2026-12-16", "2026-12-19",
                          "2026-12-22"])
        self.assertEqual(
            next_occurrences(rule, after="2026-12-13", count=2),
            ["2026-12-16", "2026-12-19"])

    def test_hebdomadaire_jour_et_intervalle(self):
        # 2026-12-13 est un dimanche ; lundi suivant = 2026-12-14.
        rule = {"title": "Revue", "frequency": "hebdomadaire",
                "weekday": 0, "interval_n": 2,
                "start_date": "2026-12-13"}
        self.assertEqual(next_occurrences(rule, count=3),
                         ["2026-12-14", "2026-12-28", "2027-01-11"])

    def test_mensuelle_bornee_fin_de_mois(self):
        rule = {"title": "Clôture", "frequency": "mensuelle",
                "month_day": 31, "start_date": "2026-01-31"}
        self.assertEqual(next_occurrences(rule, count=4),
                         ["2026-01-31", "2026-02-28", "2026-03-31",
                          "2026-04-30"])

    def test_occurrences_between_et_validation(self):
        rule = {"title": "Quotidien", "frequency": "quotidienne",
                "start_date": "2026-12-01"}
        self.assertEqual(
            occurrences_between(rule, "2026-12-10", "2026-12-12"),
            ["2026-12-10", "2026-12-11", "2026-12-12"])
        self.assertEqual(occurrences_between(rule, "x", "y"), [])
        for bad in ({"title": "", "frequency": "quotidienne",
                     "start_date": "2026-12-13"},
                    {"title": "X", "frequency": "annuelle",
                     "start_date": "2026-12-13"},
                    {"title": "X", "frequency": "quotidienne",
                     "start_date": "13/12/2026"},
                    {"title": "X", "frequency": "quotidienne",
                     "start_date": "2026-12-13",
                     "until_date": "2026-12-01"},
                    {"title": "X", "frequency": "quotidienne",
                     "target_kind": "maintenance",
                     "start_date": "2026-12-13"}):
            with self.assertRaises(V65Error):
                validate_rule(bad)
        self.assertIn("chaque lundi", describe_rule(
            {"title": "Revue", "frequency": "hebdomadaire",
             "weekday": 0, "start_date": "2026-12-14"}))


class TestRecurrenceDB(V65Base):
    def test_generation_idempotente_tache_rapport_maintenance(self):
        equipment = self.equipment("Convoyeur DM12-1", "2026-12-20")
        self.v65.create_rule(self.admin, {
            "title": "Contrôle quotidien", "frequency": "quotidienne",
            "start_date": TODAY})
        self.v65.create_rule(self.empereur, {
            "title": "Synthèse", "target_kind": "rapport",
            "frequency": "quotidienne", "start_date": TODAY})
        self.v65.create_rule(self.empereur, {
            "title": "Graissage", "target_kind": "maintenance",
            "equipment_id": equipment, "frequency": "hebdomadaire",
            "weekday": 6, "start_date": TODAY})  # dimanche
        first = self.v65.generate_due(self.empereur, TODAY)
        self.assertEqual(len(first["created"]), 3)
        second = self.v65.generate_due(self.empereur, TODAY)
        self.assertEqual(second["created"], [])
        self.assertEqual(second["skipped"], 3)
        tasks = self.db.query(
            "SELECT title, category, due_at FROM tasks ORDER BY id")
        self.assertEqual(len(tasks), 2)
        self.assertIn("Rapport : Synthèse",
                      [t["title"] for t in tasks])
        interventions = self.db.query(
            "SELECT title, planned_date FROM interventions")
        self.assertEqual(len(interventions), 1)
        self.assertEqual(interventions[0]["planned_date"], TODAY)
        rules = self.v65.list_rules(self.agent, TODAY)
        self.assertEqual(len(rules), 3)
        self.assertTrue(all(r["generated"] == 1 for r in rules))
        self.assertTrue(all(r["next"] for r in rules))

    def test_permissions_et_bascule(self):
        with self.assertRaises(V65Error):
            self.v65.create_rule(self.agent, {
                "title": "Interdite", "frequency": "quotidienne",
                "start_date": TODAY})
        rule = self.v65.create_rule(self.admin, {
            "title": "Revue", "frequency": "hebdomadaire",
            "start_date": TODAY})
        toggled = self.v65.toggle_rule(self.admin, rule["id"])
        self.assertFalse(toggled["enabled"])
        self.assertEqual(toggled["next"], [])
        result = self.v65.generate_due(self.admin, TODAY,
                                       horizon_days=30)
        self.assertEqual(result["created"], [])
        with self.assertRaises(V65Error):
            self.v65.create_rule(self.admin, {
                "title": "Orpheline", "target_kind": "maintenance",
                "equipment_id": 999999, "frequency": "quotidienne",
                "start_date": TODAY})


class TestRappels(V65Base):
    def test_groupement_pur_anti_doublon(self):
        groups = group_reminders([
            {"kind": "tache", "ref": 1, "title": "A", "urgency": 50,
             "due": "2026-12-14"},
            {"kind": "tache", "ref": 1, "title": "A bis", "urgency": 90,
             "due": "2026-12-13"},
            {"kind": "tache", "ref": 2, "title": "B", "urgency": 60,
             "due": "2026-12-13"},
            {"kind": "decision", "ref": 3, "title": "C", "urgency": 99,
             "due": ""},
            "pas un dict",
        ])
        self.assertEqual([g["kind"] for g in groups],
                         ["decision", "tache"])
        self.assertEqual(groups[1]["count"], 2)
        self.assertEqual(groups[1]["items"][0]["title"], "A bis")

    def test_envoi_groupe_idempotent(self):
        self.task("En retard", "2026-12-10")
        self.task("Aujourd'hui", TODAY)
        self.decision("À trancher")
        groups = self.v65.reminders(self.empereur, TODAY)
        self.assertEqual({g["kind"] for g in groups},
                         {"tache", "decision"})
        first = self.v65.dispatch_reminders(self.empereur, TODAY)
        self.assertEqual(len(first["created"]), 2)
        second = self.v65.dispatch_reminders(self.empereur, TODAY)
        self.assertEqual(second["created"], [])
        self.assertEqual(second["skipped"], 2)
        notifications = self.db.query(
            "SELECT title, kind FROM notifications"
            " WHERE user_id = ? AND kind = 'rappel-v65'",
            (self.empereur.id,))
        self.assertEqual(len(notifications), 2)
        # Le lendemain, un nouveau rappel groupé est légitime.
        third = self.v65.dispatch_reminders(self.empereur, "2026-12-14")
        self.assertTrue(third["created"])


class TestTableaux(V65Base):
    def test_widgets_par_role(self):
        self.task("Tâche", TODAY)
        self.document("Secret", category=CONFIDENTIAL_CATEGORY)
        self.db.execute(
            "INSERT INTO pending_actions(kind, title, status,"
            " created_at) VALUES ('test', 'Action', 'En attente', ?)",
            (NOW,))
        emperor_keys = {w["key"] for w in
                        self.v65.role_dashboard(self.empereur, TODAY)
                        ["widgets"]}
        admin_keys = {w["key"] for w in
                      self.v65.role_dashboard(self.admin, TODAY)
                      ["widgets"]}
        agent_keys = {w["key"] for w in
                      self.v65.role_dashboard(self.agent, TODAY)
                      ["widgets"]}
        self.assertTrue({"actions", "utilisateurs", "confidentiel",
                         "audit"} <= emperor_keys)
        self.assertNotIn("actions", admin_keys)
        self.assertIn("utilisateurs", admin_keys)
        self.assertTrue({"suggestions", "taches", "objectifs",
                         "notifications"} <= agent_keys)
        for reserved in ("actions", "utilisateurs", "confidentiel",
                         "audit"):
            self.assertNotIn(reserved, agent_keys)

    def test_bureau_empereur_uniquement(self):
        self.goal("Objectif bureau", 40, "2026-12-31")
        desk = self.v65.emperor_desk(self.empereur, TODAY)
        self.assertTrue(desk["widgets"])
        self.assertEqual(desk["goals"][0]["title"], "Objectif bureau")
        for user in (self.admin, self.agent):
            with self.assertRaises(V65Error):
                self.v65.emperor_desk(user, TODAY)


class TestPresentationEtVues(V65Base):
    XSS = "<script>alert('x')</script>"

    def test_rapport_et_texte(self):
        self.task("Tâche " + self.XSS, "2026-12-10")
        report = self.v65.presentation_report(self.empereur, TODAY)
        self.assertTrue(report["sections"])
        self.assertIn("État général",
                      [s["title"] for s in report["sections"]])
        parsed = presentation_from_text(
            "Titre", "Intro.\n# Première\nLigne A\n# Seconde\nLigne B")
        self.assertEqual([s["title"] for s in parsed["sections"]],
                         ["Introduction", "Première", "Seconde"])

    def test_presentation_autonome_clavier_et_echappement(self):
        report = {"title": "Rapport " + self.XSS, "subtitle": "Sous-titre",
                  "sections": [{"title": "Un", "lines": [self.XSS]},
                               {"title": "Deux", "lines": ["Ligne"]}]}
        page = views65.presentation_page(report)
        self.assertTrue(page.startswith("<!DOCTYPE html>"))
        self.assertNotIn(self.XSS, page)
        self.assertIn("&lt;script&gt;", page)
        for marker in ("ArrowRight", "ArrowLeft", "Escape", "Home",
                       "End", "requestFullscreen", "speechSynthesis",
                       "non prise en charge"):
            self.assertIn(marker, page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertNotIn("src=", page)

    def test_pages_echappees_raccourcis_et_voix(self):
        self.task("Tâche " + self.XSS, "2026-12-10")
        suggestions = self.v65.suggestions(self.empereur, TODAY)
        pages = [
            views65.hub_page(self.empereur, "csrf",
                             self.v65.hub_summary(self.empereur, TODAY)),
            views65.suggestions_page(self.empereur, "csrf", suggestions),
            views65.summary_page(
                self.empereur, "csrf",
                result=self.v65.summarize_text(
                    self.empereur, "Phrase unique " + self.XSS + "."),
                text=self.XSS),
            views65.semantic_page(
                self.empereur, "csrf",
                search={"mode": "lexical-repli", "reason": self.XSS,
                        "model": "", "query": "q", "results": []},
                query=self.XSS),
            views65.recurrence_page(self.empereur, "csrf",
                                    self.v65.list_rules(self.empereur),
                                    [], True),
            views65.reminders_page(self.empereur, "csrf",
                                   self.v65.reminders(self.empereur,
                                                      TODAY)),
            views65.dashboard_page(
                self.empereur, "csrf",
                self.v65.role_dashboard(self.empereur, TODAY)),
            views65.emperor_desk_page(
                self.empereur, "csrf",
                self.v65.emperor_desk(self.empereur, TODAY)),
        ]
        for page in pages:
            self.assertNotIn(self.XSS, page)
            self.assertIn("Raccourcis clavier", page)
            self.assertIn("SpeechRecognition", page)
            self.assertIn("non prise en charge", page)
            self.assertNotIn("https://", page)
        # Vouvoiement présent, aucun tutoiement d'interface.
        self.assertIn("vous", pages[0].lower())


if __name__ == "__main__":
    unittest.main()
