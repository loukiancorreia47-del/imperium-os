"""Tests V7.5 domaine D : recherche fédérée étendue.

Au-delà du plafond V7 de 500 lignes/source : pagination par curseur
sans perte ni doublon, facettes exactes, visibilité/confidentialité
filtrées en SQL avant classement (aucune fuite, compteurs compris),
accents facultatifs, bornes anti-DoS et délai dur.
Base temporaire hors data/, nettoyée après chaque test.
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import empire55  # noqa: E402
from imperium_os.db import Database  # noqa: E402
from imperium_os.identity import IdentityService, User  # noqa: E402
from imperium_os.search75 import (  # noqa: E402
    FederatedSearch75, Search75Error, Search75Timeout,
    federated_search75)

NOW = "2026-12-13T08:00:00+00:00"


class SearchBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="imperium75-search-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = Database(os.path.join(self.tmp, "t.db"))
        empire55.ensure_schema(self.db)
        identity = IdentityService(self.db)
        self.empereur = identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.agent = identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.agent2 = identity.create_account(
            self.empereur, "agent2", "Agent Deux",
            "motdepasse-agent-456", "AGENT")
        self.search = FederatedSearch75(self.db)

    # ---------------------------------------------------------- fabriques
    def task(self, title, body="", status="À faire", due="2026-12-20",
             stamp=NOW, deleted=None):
        return self.db.execute(
            "INSERT INTO tasks(title, due_at, priority, status, notes,"
            " created_at, created_by, updated_at, deleted_at)"
            " VALUES (?, ?, 'Normale', ?, ?, ?, 'test', ?, ?)",
            (title, due, status, body, NOW, stamp, deleted))

    def note(self, title, body="", category="Note", stamp=NOW,
             deleted=None):
        return self.db.execute(
            "INSERT INTO notes(title, body, category, created_at,"
            " created_by, updated_at, deleted_at)"
            " VALUES (?, ?, ?, ?, 'test', ?, ?)",
            (title, body, category, NOW, stamp, deleted))

    def document(self, title, body="", category="10 — Rapports",
                 status="VALIDÉ", stamp=NOW, deleted=None):
        return self.db.execute(
            "INSERT INTO documents(title, category, status, content,"
            " created_at, updated_at, deleted_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (title, category, status, body, NOW, stamp, deleted))

    def decision(self, title, body="", status="PROPOSÉ", stamp=NOW):
        return self.db.execute(
            "INSERT INTO decisions(title, decision_date, body, status,"
            " created_at, updated_at) VALUES (?, '2026-12-01', ?, ?,"
            " ?, ?)", (title, body, status, NOW, stamp))

    def richdoc(self, owner, title, body="", visibility="privé",
                stamp=NOW):
        return self.db.execute(
            "INSERT INTO v55_rich_documents(owner_id, title, body_md,"
            " visibility, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (owner.id, title, body, visibility, NOW, stamp))

    def managed_file(self, owner, name, visibility="privé", stamp=NOW):
        return self.db.execute(
            "INSERT INTO v55_files(owner_id, name, content_type, size,"
            " sha256, visibility, data, created_at)"
            " VALUES (?, ?, 'text/plain; charset=utf-8', 3, ?, ?,"
            " ?, ?)",
            (owner.id, name, "a" * 64, visibility,
             sqlite3.Binary(b"abc"), stamp))

    def titles(self, result):
        return [r["title"] for r in result["results"]]

    def walk(self, user, query, limit=100, **kwargs):
        """Suit les curseurs jusqu'au bout ; retourne (résultats, pages)."""
        seen, cursor, pages = [], None, 0
        while True:
            result = self.search.search(
                user, query, limit=limit, cursor=cursor,
                include_facets=(pages == 0), **kwargs)
            seen += result["results"]
            pages += 1
            cursor = result["next_cursor"]
            if cursor is None:
                self.assertFalse(result["has_next"])
                return seen, pages, result
            self.assertTrue(result["has_next"])
            self.assertLess(pages, 1000)


class TestMatchingRanking(SearchBase):
    def test_accents_casse_ligatures(self):
        self.task("Réparer le convoyeur DM12-1")
        self.note("Décision sur l'œuvre", "Zéphyrine et façade")
        for query in ("convoyeur", "CONVOYEUR", "decision oeuvre",
                      "décision œuvre", "zephyrine facade",
                      "ZÉPHYRINE"):
            with self.subTest(query=query):
                self.assertGreaterEqual(
                    self.search.search(self.agent, query)["total"], 1)

    def test_tous_les_termes_requis(self):
        self.task("Convoyeur DM12-1", "maintenance")
        self.task("Convoyeur seul")
        self.task("DM12-1 seul")
        result = self.search.search(self.agent, "convoyeur dm12")
        self.assertEqual(self.titles(result), ["Convoyeur DM12-1"])

    def test_classement_titre_avant_corps(self):
        self.note("Autre sujet", "le convoyeur avance",
                  stamp="2026-12-13T09:00:00+00:00")
        self.task("Le convoyeur DM12-1",
                  stamp="2026-12-12T09:00:00+00:00")
        self.decision("Convoyeur", stamp="2026-12-11T09:00:00+00:00")
        self.document("Convoyeur : rapport",
                      stamp="2026-12-10T09:00:00+00:00")
        result = self.search.search(self.agent, "convoyeur")
        self.assertEqual(self.titles(result), [
            "Convoyeur",                 # titre exact
            "Convoyeur : rapport",       # préfixe
            "Le convoyeur DM12-1",       # titre contient
            "Autre sujet",               # corps seulement, plus récent
        ])
        scores = [r["score"] for r in result["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_requete_vide_recence(self):
        self.task("Ancienne", stamp="2026-12-01T08:00:00+00:00")
        self.task("Récente", stamp="2026-12-13T08:00:00+00:00")
        result = self.search.search(self.agent, "")
        self.assertEqual(self.titles(result)[:2],
                         ["Récente", "Ancienne"])

    def test_injection_et_jokers(self):
        self.task("100% convoyeur_v2")
        self.task("Autre")
        result = self.search.search(
            self.agent, "100% convoyeur'; DROP TABLE tasks; --")
        # Les termes d'injection sont cherchés littéralement (aucun
        # résultat), la table survit.
        self.assertEqual(result["total"], 0)
        self.assertEqual(
            self.search.search(self.agent, "100%")["total"], 1)
        self.assertEqual(
            self.db.query_one("SELECT COUNT(*) FROM tasks")[0], 2)

    def test_borne_corps_scanne(self):
        self.note("Lointain", "x" * 4500 + " zephyrine")
        self.note("Proche", "zephyrine " + "x" * 4500)
        result = self.search.search(self.agent, "zephyrine")
        self.assertEqual(self.titles(result), ["Proche"])

    def test_titre_extrait_tronques(self):
        self.note("T" * 500 + " convoyeur", "corps " * 200)
        result = self.search.search(self.agent, "convoyeur")
        self.assertLessEqual(len(result["results"][0]["title"]), 300)
        self.assertLessEqual(len(result["results"][0]["excerpt"]), 180)


class TestVisibility(SearchBase):
    def test_confidentiel_aucune_fuite_agent(self):
        self.document("Secret convoyeur",
                      "convoyeur confidentiel",
                      category="11 — Documents confidentiels")
        self.document("Public convoyeur", "convoyeur")
        agent = self.search.search(self.agent, "convoyeur")
        self.assertEqual(self.titles(agent), ["Public convoyeur"])
        # Ni compteur, ni facette ne trahissent la ligne confidentielle.
        self.assertEqual(agent["total"], 1)
        self.assertEqual(agent["total_matched"], 1)
        self.assertEqual(agent["facets"]["types"], {"document": 1})
        emperor = self.search.search(self.empereur, "convoyeur")
        self.assertEqual(emperor["total"], 2)
        self.assertIn("Secret convoyeur", self.titles(emperor))

    def test_proprietaire_partage_prive(self):
        self.richdoc(self.agent2, "Convoyeur privé autrui",
                     visibility="privé")
        self.richdoc(self.agent2, "Convoyeur partagé",
                     visibility="partagé")
        self.richdoc(self.agent, "Convoyeur à moi", visibility="privé")
        self.managed_file(self.agent2, "convoyeur-prive.txt", "privé")
        self.managed_file(self.agent2, "convoyeur-partage.txt", "partagé")
        self.managed_file(self.agent, "convoyeur-mien.txt", "privé")
        result = self.search.search(self.agent, "convoyeur")
        titles = self.titles(result)
        self.assertNotIn("Convoyeur privé autrui", titles)
        self.assertNotIn("convoyeur-prive.txt", titles)
        for expected in ("Convoyeur partagé", "Convoyeur à moi",
                         "convoyeur-partage.txt", "convoyeur-mien.txt"):
            self.assertIn(expected, titles)
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["total_matched"], 4)

    def test_supprimees_exclues(self):
        self.task("Convoyeur supprimée", deleted=NOW)
        self.note("Convoyeur supprimée", deleted=NOW)
        self.document("Convoyeur supprimée", deleted=NOW)
        self.task("Convoyeur vivante")
        result = self.search.search(self.agent, "convoyeur")
        self.assertEqual(self.titles(result), ["Convoyeur vivante"])
        self.assertEqual(result["total_matched"], 1)

    def test_session_et_permission(self):
        inactive = User(id=99, username="x", display_name="X",
                        role="AGENT", is_active=False, created_at=NOW,
                        last_login_at=None)
        with self.assertRaises(Search75Error):
            self.search.search(inactive, "convoyeur")
        no_perm = User(id=98, username="y", display_name="Y",
                       role="INCONNU", is_active=True, created_at=NOW,
                       last_login_at=None)
        with self.assertRaises(Search75Error):
            self.search.search(no_perm, "convoyeur")


class TestFacetsFilters(SearchBase):
    def seed(self):
        self.task("Convoyeur A", status="À faire", due="2026-12-20")
        self.task("Convoyeur B", status="Terminée", due="2027-01-05")
        self.decision("Convoyeur C", status="VALIDÉ")
        self.note("Convoyeur D", category="Maintenance")

    def test_facettes_avant_filtres(self):
        self.seed()
        result = self.search.search(self.agent, "convoyeur",
                                    types=["tache"])
        self.assertEqual(result["total_matched"], 4)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["facets"]["types"],
                         {"tache": 2, "decision": 1, "note": 1})
        self.assertIn("VALIDÉ", result["facets"]["statuses"])
        self.assertIn("2026-12", result["facets"]["months"])

    def test_filtres_statut_dates(self):
        self.seed()
        by_status = self.search.search(self.agent, "convoyeur",
                                       status="VALIDÉ")
        self.assertEqual(self.titles(by_status), ["Convoyeur C"])
        self.assertEqual(by_status["total"], 1)
        self.assertEqual(by_status["total_matched"], 4)
        future = self.search.search(self.agent, "convoyeur",
                                    date_from="2027-01-01")
        self.assertEqual(self.titles(future), ["Convoyeur B"])
        past = self.search.search(self.agent, "convoyeur",
                                  date_to="2026-12-01")
        # Décision datée 2026-12-01 ; note au 2026-12-13, tâches après.
        self.assertEqual(past["total"], 1)
        self.assertEqual(self.titles(past), ["Convoyeur C"])

    def test_match_corps_seul_et_mixte(self):
        # Régression corps paresseux : terme absent du titre (corps
        # normalisé) et termes répartis titre/corps.
        self.note("Sujet quelconque", "zephyrine puis le convoyeur")
        self.task("Convoyeur DM12-1", "maintenance zephyrine")
        self.assertEqual(
            self.search.search(self.agent, "zephyrine")["total"], 2)
        result = self.search.search(self.agent, "convoyeur zephyrine")
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["results"][0]["title"],
                         "Convoyeur DM12-1")

    def test_sans_total_pages_suivantes(self):
        self.seed()
        result = self.search.search(self.agent, "convoyeur",
                                    include_facets=False,
                                    include_total=False)
        self.assertIsNone(result["total"])
        self.assertEqual(len(result["results"]), 4)

    def test_sans_facettes(self):
        self.seed()
        result = self.search.search(self.agent, "convoyeur",
                                    include_facets=False)
        self.assertFalse(result["facets_included"])
        self.assertIsNone(result["total_matched"])
        self.assertEqual(result["total"], 4)


class TestPaginationBeyond500(SearchBase):
    def test_1900_lignes_deux_sources_sans_perte(self):
        rows = [(f"Convoyeur tâche {i}", "2026-12-20",
                 "À faire" if i % 2 else "Terminée",
                 f"2026-{(i % 12) + 1:02d}-15T08:00:00+00:00")
                for i in range(1200)]
        self.db.executemany(
            "INSERT INTO tasks(title, due_at, priority, status, notes,"
            " created_at, created_by, updated_at)"
            " VALUES (?, ?, 'Normale', ?, '', ?, 'test', ?)",
            [(t, d, s, NOW, stamp) for t, d, s, stamp in rows])
        self.db.executemany(
            "INSERT INTO notes(title, body, category, created_at,"
            " created_by, updated_at) VALUES (?, '', 'Note', ?,"
            " 'test', ?)",
            [(f"Convoyeur note {i}", NOW,
              f"2026-{(i % 12) + 1:02d}-16T08:00:00+00:00")
             for i in range(700)])
        first = self.search.search(self.agent, "convoyeur", limit=100)
        self.assertEqual(first["total"], 1900)
        self.assertEqual(first["total_matched"], 1900)
        self.assertEqual(first["facets"]["types"],
                         {"tache": 1200, "note": 700})
        self.assertEqual(first["facets"]["statuses"]["À faire"], 600)
        seen, pages, _last = self.walk(self.agent, "convoyeur",
                                       limit=100)
        self.assertEqual(pages, 19)
        self.assertEqual(len(seen), 1900)
        keys = [(r["type"], r["id"]) for r in seen]
        self.assertEqual(len(set(keys)), 1900)   # aucun doublon
        # Ordre global non croissant (score, puis stamp).
        order = [(r["score"], r["stamp"]) for r in seen]
        self.assertEqual(order, sorted(order, reverse=True))

    def test_egalites_stables_petites_pages(self):
        # Même score, même stamp, sources différentes : ordre total
        # déterministe, pagination de 2 sans perte.
        for i in range(5):
            self.task(f"Convoyeur égal {i}", stamp=NOW)
            self.note(f"Convoyeur égal {i}", stamp=NOW)
        seen, pages, _ = self.walk(self.agent, "convoyeur", limit=2)
        self.assertEqual(len(seen), 10)
        self.assertEqual(len({(r["type"], r["id"]) for r in seen}), 10)
        again, _, _ = self.walk(self.agent, "convoyeur", limit=3)
        self.assertEqual([(r["type"], r["id"]) for r in seen],
                         [(r["type"], r["id"]) for r in again])

    def test_curseur_contexte_lie(self):
        for i in range(10):
            self.task(f"Convoyeur {i}")
        first = self.search.search(self.agent, "convoyeur", limit=3)
        cursor = first["next_cursor"]
        self.assertIsNotNone(cursor)
        # Autre utilisateur, autre requête, autre filtre : refus.
        for user, query, kwargs in (
                (self.agent2, "convoyeur", {}),
                (self.agent, "autre", {}),
                (self.agent, "convoyeur", {"status": "Terminée"})):
            with self.assertRaises(Search75Error):
                self.search.search(user, query, limit=3, cursor=cursor,
                                   **kwargs)
        # Taille de page modifiable entre pages : autorisé.
        second = self.search.search(self.agent, "convoyeur", limit=5,
                                    cursor=cursor)
        self.assertEqual(len(second["results"]), 5)
        ids1 = {r["id"] for r in first["results"]}
        ids2 = {r["id"] for r in second["results"]}
        self.assertFalse(ids1 & ids2)

    def test_curseurs_invalides(self):
        self.task("Convoyeur")
        for bad in ("nimporte-quoi", "a" * 9000, "eyJ2IjoxfQ",
                    12345, ["x"]):
            with self.subTest(cursor=str(bad)[:20]):
                with self.assertRaises(Search75Error):
                    self.search.search(self.agent, "convoyeur",
                                       cursor=bad)


class TestBounds(SearchBase):
    def test_requete_bornes(self):
        with self.assertRaises(Search75Error):
            self.search.search(self.agent, "x" * 301)
        with self.assertRaises(Search75Error):
            self.search.search(self.agent,
                               "un deux trois quatre cinq six sept"
                               " huit neuf")
        with self.assertRaises(Search75Error):
            self.search.search(self.agent, "!!! ???")
        with self.assertRaises(Search75Error):
            self.search.search(self.agent, "convoyeur",
                               types=["inconnu"])
        with self.assertRaises(Search75Error):
            self.search.search(self.agent, "convoyeur",
                               date_from="13/12/2026")
        with self.assertRaises(Search75Error):
            self.search.search(self.agent, "convoyeur",
                               date_from="2027-01-01",
                               date_to="2026-01-01")

    def test_page_bornee(self):
        for i in range(5):
            self.task(f"Convoyeur {i}")
        self.assertEqual(
            self.search.search(self.agent, "convoyeur",
                               limit=10000)["page_size"], 100)
        self.assertEqual(
            self.search.search(self.agent, "convoyeur",
                               limit=0)["page_size"], 1)
        self.assertEqual(
            self.search.search(self.agent, "convoyeur",
                               limit="abc")["page_size"], 50)

    def test_delai_dur(self):
        body = "mot " * 1000
        self.db.executemany(
            "INSERT INTO notes(title, body, category, created_at,"
            " created_by, updated_at) VALUES (?, ?, 'Note', ?,"
            " 'test', ?)",
            [(f"Note {i}", body, NOW, NOW) for i in range(20000)])
        with self.assertRaises(Search75Timeout):
            self.search.search(self.agent, "zephyrine-introuvable",
                               deadline_seconds=0.05)


class TestConnectionVariants(SearchBase):
    def test_chemin_et_connexion_fournie(self):
        self.task("Convoyeur chemin")
        by_path = FederatedSearch75(
            os.path.join(self.tmp, "t.db")).search(self.agent,
                                                   "convoyeur")
        self.assertEqual(by_path["total"], 1)
        raw = sqlite3.connect(os.path.join(self.tmp, "t.db"))
        try:
            factory_before = raw.row_factory
            by_conn = FederatedSearch75(raw).search(self.agent,
                                                    "convoyeur")
            self.assertEqual(by_conn["total"], 1)
            self.assertEqual(raw.row_factory, factory_before)
            # Connexion non fermée par la recherche.
            self.assertEqual(
                raw.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],
                1)
        finally:
            raw.close()

    def test_point_entree_fonction(self):
        self.task("Convoyeur fonction")
        result = federated_search75(self.db, self.agent, "convoyeur")
        self.assertEqual(result["total"], 1)
        self.assertIn("tache", result["sources_searched"])


if __name__ == "__main__":
    unittest.main()
