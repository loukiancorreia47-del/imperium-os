"""Lisibilité et défauts corrigés des vues A (views, 25, 30, 50, 55, 60,
sécurité) — revue « code compréhensible par n'importe qui ».

Chaque test de défaut échoue sur le code d'avant correction :
- lien d'alerte du tableau de bord en javascript:/data: rendu cliquable ;
- paginer/pagination_html plantant sur une valeur illisible ;
- écran mural perdant notice/error transmis par l'appelant ;
- objet de message cassant l'URL du lien « Répondre » (&, #) ;
- liens d'objets V6.0 rendus cliquables sans filtrage de schéma ;
- URL brute servie au lieu de l'URL validée (télécommande, NOVA OS).
Le reste verrouille les invariants : docstrings publiques, CSP sans
style inline ni script sans marqueur de nonce, échappement.
"""
import ast
import inspect
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import (views, views25, views30, views50, views55,
                        views60, views_security)

MODULES = (views, views25, views30, views50, views55, views60,
           views_security)
SRC = os.path.join(os.path.dirname(__file__), "..", "src", "imperium_os")


class _User:
    id = 1
    role = "EMPEREUR"
    display_name = "Sa Majesté"
    briefing_enabled = True

    def can(self, permission):
        return True


USER = _User()


def _dashboard(alerts):
    stats = {"utilisateurs": 1, "utilisateurs_actifs": 1,
             "sessions_actives": 1}
    modules = {"departements": 6, "departements_a_retrouver": 0,
               "decisions": 0, "decisions_validees": 0,
               "decisions_a_verifier": 0, "documents": 0,
               "personnel_actif": 0, "grand_chancelier": None}
    return views.dashboard(USER, stats, modules, [], [], alerts=alerts)


class TestLiensAlertes(unittest.TestCase):
    def test_schema_dangereux_non_cliquable(self):
        for lien in ("javascript:alert(1)", "data:text/html,x",
                     "//evil.example", "/\\evil.example",
                     "https://evil.example"):
            html = _dashboard([{"niveau": "warn", "texte": "Alerte",
                                "lien": lien}])
            self.assertNotIn("Ouvrir</a>", html, lien)
            self.assertNotIn(lien, html, lien)

    def test_lien_interne_accentue_preserve(self):
        # Lien réel produit par control.py : espace et accent compris.
        html = _dashboard([{"niveau": "info", "texte": "À vérifier",
                            "lien": "/decisions?status=À VÉRIFIER"}])
        self.assertIn('href="/decisions?status=À VÉRIFIER"', html)
        self.assertIn("Ouvrir</a>", html)


class TestPaginationRobuste(unittest.TestCase):
    def test_par_page_illisible(self):
        tranche, page, total_pages, total = views.paginer(
            list(range(60)), 1, "abc")
        self.assertEqual((len(tranche), page, total), (25, 1, 60))
        self.assertEqual(total_pages, 3)

    def test_pagination_html_valeurs_illisibles(self):
        self.assertEqual(views.pagination_html(1, "abc", "/audit"), "")
        html = views.pagination_html("abc", 3, "/audit")
        self.assertIn('aria-current="page"', html)
        self.assertIn("Page 1 sur 3", html)


class TestEcranMural(unittest.TestCase):
    STATS = {"tasks_open": 0, "decisions": 0, "goals": 0}
    KPIS = {"en_retard": 0}

    def test_notice_et_erreur_affichees(self):
        html = views50.wall_page(USER, "c", self.STATS, self.KPIS, [],
                                 notice="Configuration enregistrée.",
                                 error="Panneau inconnu.")
        self.assertIn("Configuration enregistrée.", html)
        self.assertIn("Panneau inconnu.", html)

    def test_sans_message_html_inchange(self):
        html = views50.wall_page(USER, "c", self.STATS, self.KPIS, [])
        self.assertTrue(html.startswith('<section class="wall"'))


class TestReponseMessage(unittest.TestCase):
    def test_objet_encode_dans_url(self):
        message = {"id": 7, "sender_id": 2, "recipient_id": 1,
                   "sender_name": "Agent", "recipient_name": "Empereur",
                   "created_at": "2026-12-13T10:00:00",
                   "subject": "Budget & délais #1",
                   "body": "Bonjour"}
        html = views55.message_detail_page(USER, "c", message)
        # & et # encodés : l'objet ne casse pas les paramètres.
        self.assertIn("subject=Re%20%3A%20Budget%20%26%20d%C3%A9lais"
                      "%20%231", html)
        self.assertNotIn("subject=Re : Budget &", html)


class TestLiensV60(unittest.TestCase):
    def _favori(self, link):
        item = {"available": True, "link": link, "title": "Titre",
                "subtitle": "", "kind_label": "Décision",
                "pinned": False, "created_at": "2026-12-13",
                "id": 3, "kind": "decision", "ref_id": 3}
        return views60.favorites_page(USER, "c", [item], [])

    def test_favori_schema_dangereux(self):
        html = self._favori("javascript:alert(1)")
        self.assertNotIn("javascript:", html)
        self.assertIn("Titre", html)

    def test_favori_lien_interne_preserve(self):
        html = self._favori("/v60/objets/decision/3")
        self.assertIn('href="/v60/objets/decision/3"', html)

    def test_liste_schema_dangereux(self):
        listing = {"module": "decisions", "label": "Décisions",
                   "params": {"q": "", "statut": "", "tri": "title",
                              "sens": "asc"},
                   "statuses": [], "columns": (("title", "Titre"),),
                   "items": [{"title": "Titre",
                              "link": "javascript:alert(1)"}],
                   "page": 1, "pages": 1, "total": 1}
        html = views60.list_page(USER, "c", listing, [])
        self.assertNotIn("javascript:", html)
        self.assertIn("Titre", html)


class TestUrlValideeServie(unittest.TestCase):
    def test_nova_url_nettoyee(self):
        html = views30.nova_page(
            USER, "c", {"reachable": True,
                        "url": "  https://example.invalid/ollama  "})
        self.assertIn('href="https://example.invalid/ollama"', html)

    def test_nova_schema_dangereux_non_cliquable(self):
        html = views30.nova_page(
            USER, "c", {"reachable": False, "url": "javascript:alert(1)"})
        self.assertNotIn('href="javascript:', html)


class TestInvariants(unittest.TestCase):
    def test_docstrings_publiques(self):
        for module in MODULES:
            self.assertTrue(module.__doc__, module.__name__)
            for nom, fonction in inspect.getmembers(module,
                                                    inspect.isfunction):
                if fonction.__module__ != module.__name__:
                    continue
                if nom.startswith("_"):
                    continue
                self.assertTrue(fonction.__doc__,
                                f"{module.__name__}.{nom} sans docstring")

    def test_csp_sans_style_inline_ni_script_sans_marqueur(self):
        for module in MODULES:
            chemin = os.path.join(
                SRC, module.__name__.rsplit(".", 1)[1] + ".py")
            with open(chemin, encoding="utf-8") as fichier:
                # Les commentaires citent parfois les balises : hors scan.
                source = "\n".join(
                    ligne for ligne in fichier
                    if not ligne.lstrip().startswith("#"))
            # Aucun attribut style= dans le HTML produit (les mentions
            # en commentaire/docstring ne contiennent pas de guillemet).
            self.assertNotIn('style="', source, chemin)
            self.assertNotIn("style='", source, chemin)
            for balise in re.findall(r"<script(?=[\s>])[^>]*>", source):
                if "\\b" in balise:
                    continue  # expression régulière, pas une balise servie
                self.assertTrue(
                    'nonce="__IMPERIUM_CSP_NONCE__"' in balise
                    or "nonce='__IMPERIUM_CSP_NONCE__'" in balise,
                    f"{chemin} : {balise}")
            for balise in re.findall(r"<style(?=[\s>])[^>]*>", source):
                self.assertIn("nonce=", balise, f"{chemin} : {balise}")

    def test_aucune_fonction_en_double(self):
        # _icon était définie deux fois dans views.py : la première
        # définition, masquée, était du code mort trompeur.
        for module in MODULES:
            chemin = os.path.join(
                SRC, module.__name__.rsplit(".", 1)[1] + ".py")
            with open(chemin, encoding="utf-8") as fichier:
                arbre = ast.parse(fichier.read())
            noms = [n.name for n in arbre.body
                    if isinstance(n, ast.FunctionDef)]
            self.assertEqual(len(noms), len(set(noms)),
                             f"{chemin} : {noms}")

    def test_echappement_texte_utilisateur(self):
        html = views.error_page("Titre", "<script>alert(1)</script>")
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)


if __name__ == "__main__":
    unittest.main()
