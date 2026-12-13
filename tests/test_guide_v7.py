"""Tests guide V7 — sujets V6.5 / 3D / sécurité, docs à jour.

Chaque nouveau sujet doit pointer vers une route réellement branchée,
être trouvable avec ou sans accents, et le guide utilisateur Markdown
doit décrire les mêmes modules (pas de documentation inventée).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import guide

BASE = os.path.join(os.path.dirname(__file__), "..")
SRC = os.path.join(BASE, "src", "imperium_os")

NOUVEAUX = {
    "v65-suggestions-resume": "/v65/suggestions",
    "v65-recherche-semantique": "/v65/recherche",
    "v65-recurrences-rappels": "/v65/recurrences",
    "empire-3d": "/3d",
    "audit-securite": "/securite",
    "themes-accessibilite": "/account",
    "ecran-mural-kiosque": "/wall",
}


def _lire(*parties):
    with open(os.path.join(BASE, *parties), encoding="utf-8") as handle:
        return handle.read()


class SujetsV65(unittest.TestCase):
    def test_nouveaux_sujets_presents_et_routes_reelles(self):
        routage = "".join(
            _lire("src", "imperium_os", nom)
            for nom in ("web.py", "web50.py", "web65.py", "web3d.py"))
        for topic_id, route in NOUVEAUX.items():
            with self.subTest(sujet=topic_id):
                topic = guide.get_topic(topic_id)
                self.assertIsNotNone(topic)
                self.assertEqual(topic["route"], route)
                self.assertIn(f'"{route}"', routage)
                self.assertGreaterEqual(len(topic["steps"]), 3)
                self.assertTrue(topic["limits"])  # limite honnête

    def test_recherche_accents_facultatifs(self):
        paires = [("semantique", "sémantique"),
                  ("securite audit", "sécurité audit"),
                  ("recurrence", "récurrence"),
                  ("accessibilite", "accessibilité")]
        for sans, avec in paires:
            with self.subTest(requete=sans):
                self.assertTrue(guide.search(sans))
                self.assertEqual([t["id"] for t in guide.search(sans)],
                                 [t["id"] for t in guide.search(avec)])

    def test_recherches_ciblees(self):
        attendus = {
            "3d globe": "empire-3d",
            "solstice": "themes-accessibilite",
            "anniversaire regne": "themes-accessibilite",
            "kiosque": "ecran-mural-kiosque",
            "suggestions 7874": "v65-suggestions-resume",
            "repli lexical": "v65-recherche-semantique",
            "score audit": "audit-securite",
        }
        for requete, topic_id in attendus.items():
            with self.subTest(requete=requete):
                self.assertIn(topic_id,
                              [t["id"] for t in guide.search(requete)])

    def test_limites_honnetes_dites(self):
        texte = " ".join(
            guide.get_topic(t)["summary"] + guide.get_topic(t)["limits"]
            + " ".join(guide.get_topic(t)["steps"]) for t in NOUVEAUX)
        for fragment in ("repli lexical", "nomic-embed-text",
                         "aucun lieu réel", "non vérifié",
                         "toujours manuelle", "proposé, non livré",
                         "génération manuelle"):
            self.assertIn(fragment.lower(), texte.lower(), fragment)

    def test_rendu_detail_nouveaux_sujets(self):
        for topic_id in NOUVEAUX:
            with self.subTest(sujet=topic_id):
                page = guide.render_help(topic_id=topic_id)
                self.assertIn("Pas à pas", page)
                self.assertIn("Limite honnête", page)


class DocumentationV65(unittest.TestCase):
    def test_guide_utilisateur_v65(self):
        doc = _lire("docs", "GUIDE_UTILISATEUR.md")
        self.assertIn("Guide utilisateur (V6.5)", doc)
        for fragment in ("## 8. V6.5", "## 9. Empire en 3D",
                         "/v65/suggestions", "/v65/recherche",
                         "/v65/recurrences", "/v65/rappels", "/3d/globe",
                         "/securite", "repli lexical", "nomic-embed-text",
                         "sans faux vert", "Solstice",
                         "Anniversaire du", "manuelle uniquement",
                         "7:1", "44 px"):
            self.assertIn(fragment, doc, fragment)

    def test_depannage_v65(self):
        doc = _lire("docs", "DEPANNAGE.md")
        self.assertIn("Dépannage (V6.5)", doc)
        for fragment in ("repli lexical", "nomic-embed-text", "WebGL",
                         "non vérifié", "Générer les occurrences dues"):
            self.assertIn(fragment, doc, fragment)


if __name__ == "__main__":
    unittest.main()
