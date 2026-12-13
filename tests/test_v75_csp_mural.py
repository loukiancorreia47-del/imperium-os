"""Tests V7.5 domaine A — CSP sans style inline, mural, thème AAA.

1. Plus aucun attribut style dans les vues autorisées : scan des
   sources + rendu des pages principales (analyse HTML réelle, donc
   le contenu utilisateur échappé ne fausse pas le verdict), en vue
   de retirer style-src-attr 'unsafe-inline' de la CSP (security.py,
   intégration coordinateur).
2. Écran mural : rotation, pause survol/clavier, mouvement réduit,
   alertes optionnelles désactivées par défaut, paramètres d'URL
   validés.
3. Thème personnalisé : option stricte AAA 7:1, ratio mesuré dans
   le message d'erreur.
"""
import os
import re
import sys
import unittest
from html.parser import HTMLParser

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import (views, views25, views30, views50, views55,
                        views60, views65, views70, views_security)

SRC = os.path.join(os.path.dirname(__file__), "..", "src", "imperium_os")
VUES = ("views", "views25", "views30", "views50", "views55", "views60",
        "views65", "views70", "views_security")
CSS_TOTAL = views.CSS + views.CSS25 + views.CSS50 + views.CSS55 + views.CSS60


class _User:
    role = "EMPEREUR"
    display_name = "Majesté"
    username = "empereur"
    theme = "noir-or"
    briefing_enabled = False

    def can(self, permission):
        return True


USER = _User()
THEME = {"name": "Test", "background": "#000000", "surface": "#111111",
         "text_color": "#ffffff", "accent": "#d4af37", "contrast": 21.0}
THEME_CSS = ("--v55-background:#000000;--v55-surface:#111111;"
             "--v55-text:#ffffff;--v55-accent:#d4af37")


class _Attrs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.attrs = []

    def handle_starttag(self, tag, attrs):
        self.attrs.append((tag, dict(attrs)))

    handle_startendtag = handle_starttag


def _style_attrs(html_text):
    parser = _Attrs()
    parser.feed(html_text)
    return [(tag, attrs["style"]) for tag, attrs in parser.attrs
            if "style" in attrs]


def _pages_principales():
    return {
        "layout+thème": views.layout(
            "Titre", "<p>corps</p>", user=USER, csrf="c",
            theme_css="--bg:#000000;--text:#ffffff;"
                      "--line-soft:rgba(212,175,55,.25)"),
        "erreur": views.error_page("Titre", "Message"),
        "intro": views.intro_overlay(),
        "document officiel": views25.official_print(
            {"number": "N1", "title": "T", "kind": "decret",
             "recipient": "R", "created_at": "2026-01-01",
             "body": "corps"}, views.CREST_SVG),
        "vote": views25.poll_detail(USER, "c", {
            "poll": {"id": 1, "question": "Q", "description": "D",
                     "status": "ouvert", "closes_at": "",
                     "allow_change": False},
            "options": [{"id": 1, "label": "Oui", "votes": 3},
                        {"id": 2, "label": "Non", "votes": 1}],
            "total": 4, "my_option_id": None}),
        "économie (barres %)": views30.economy_page(USER, "c", {
            "accounts": [], "entries": [], "total": 0,
            "chart": [{"label": "A", "value": 10},
                      {"label": "B", "value": 5}]}),
        "simulation": views30.simulation_page(USER, "c", {}),
        "mémoire": views30.knowledge_page(USER, "c", {}),
        "mural": views50.wall_page(
            USER, "c", {"tasks_open": 1, "decisions": 2, "goals": 3},
            {"en_retard": 1},
            [{"status": "EN COURS", "title": "Objectif",
              "progress": 40}]),
        "thème": views55.theme_page(USER, "c", THEME, THEME_CSS),
        "hub V5.5": views55.hub_page(
            USER, "c",
            {"unread": 0, "files": 0, "files_bytes": 0, "documents": 0,
             "queue_pending": 0, "favorites": 0, "rules_active": 0},
            [], THEME, THEME_CSS),
        "sécurité": views_security.security_audit_page(
            USER, "c", {"score": 42, "counts": {}, "checks": [],
                        "limites": ["limite"]}),
        "hub V6.5": views65.hub_page(USER, "c", {}),
        "hub V7": views70.hub_page(USER, "c", {
            "rules_active": 0, "schedules_active": 0,
            "reports_archived": 0, "jobs_done_today": 0,
            "scheduler": {"running": True},
            "disk": {"host_free": 1024}}),
    }


class CspSansStyleInline(unittest.TestCase):
    def test_sources_des_vues_sans_attribut_style(self):
        for nom in VUES:
            with open(os.path.join(SRC, nom + ".py"),
                      encoding="utf-8") as flux:
                source = flux.read()
            self.assertNotIn(" style=", source, nom)
            self.assertNotIn("\tstyle=", source, nom)
            self.assertNotIn("'style=", source, nom)
            self.assertNotIn('"style=', source, nom)

    def test_pages_principales_sans_attribut_style(self):
        for nom, page in _pages_principales().items():
            with self.subTest(page=nom):
                self.assertEqual(_style_attrs(page), [])
                self.assertNotIn(" style=", page)
                self.assertNotIn(" style='", page)

    def test_contenu_utilisateur_echappe_ne_compte_pas(self):
        # Un titre utilisateur contenant style="…" est échappé : aucun
        # attribut style réel ne doit apparaître dans le HTML analysé.
        page = views.layout('x" style="color:red', "<p>corps</p>",
                            user=None)
        self.assertEqual(_style_attrs(page), [])
        self.assertIn("&quot;", page)

    def test_classes_utilitaires_definies(self):
        definies = set(re.findall(r"\.(u-[a-z0-9-]+)\.", CSS_TOTAL))
        for nom, page in _pages_principales().items():
            for classe in re.findall(r'class="([^"]+)"', page):
                for jeton in classe.split():
                    if jeton.startswith("u-"):
                        self.assertIn(jeton, definies,
                                      f"{nom} : {jeton}")

    def test_valeurs_dynamiques_quantifiees_bornees(self):
        self.assertEqual(views.pct_class(0), "u-w-0")
        self.assertEqual(views.pct_class(42.4), "u-w-42")
        self.assertEqual(views.pct_class(250), "u-w-100")
        self.assertEqual(views.pct_class(-3), "u-w-0")
        self.assertEqual(views.pct_class("abc"), "u-w-0")
        self.assertEqual(views.pct_class(None), "u-w-0")
        self.assertEqual(views.h_pct_class(75), "u-h-75")
        self.assertEqual(views.indent_class(0), "u-indent-0")
        self.assertEqual(views.indent_class(3.0), "u-indent-2")
        self.assertEqual(views.indent_class(999), "u-indent-10")
        for n in (0, 50, 100):
            self.assertIn(f".u-w-{n}.u-w-{n}{{width:{n}%}}", CSS_TOTAL)
            self.assertIn(f".u-h-{n}.u-h-{n}{{height:{n}%}}", CSS_TOTAL)

    def test_theme_personnalise_via_element_style_valide(self):
        page = views.layout("T", "<p>x</p>", user=None,
                            theme_css="--bg:#000000;--text:#ffffff")
        self.assertIn(
            "<style nonce='__IMPERIUM_CSP_NONCE__'>:root body"
            "{--bg:#000000;--text:#ffffff}</style>", page)
        # Injection refusée : déclarations non conformes abandonnées.
        hostile = views.theme_style_element(
            "--bg:#000000} </style><script>alert(1)</script>"
            ";--text:#ffffff;--x:expression(alert(1))"
            ";background:red;--y:url(javascript:alert(1))")
        self.assertNotIn("<script>", hostile)
        self.assertNotIn("expression", hostile)
        self.assertNotIn("url(", hostile)
        self.assertIn("--text:#ffffff", hostile)
        self.assertEqual(views.theme_style_element(""), "")
        self.assertEqual(views.theme_style_element("nimporte quoi"), "")
        self.assertEqual(
            views.theme_style_element("--bg:#000000", "body{}x"), "")

    def test_commentaires_indentes_sans_style(self):
        commentaire = {"id": 1, "author_name": "A",
                       "created_at": "2026-01-01", "body": "texte",
                       "depth": 3, "can_delete": False, "replies": [],
                       "deleted": False, "deleted_by": ""}
        page = views60._comment_html(USER, "c", commentaire,
                                     "decision", 1)
        self.assertIn("u-indent-3", page)
        self.assertEqual(_style_attrs(page), [])


class EcranMural(unittest.TestCase):
    STATS = {"tasks_open": 1, "decisions": 2, "goals": 3}

    def _mur(self, retard=0, config=None, goals=None):
        return views50.wall_page(USER, "c", self.STATS,
                                 {"en_retard": retard}, goals or [],
                                 config=config)

    def test_parametres_defaut_et_bornes(self):
        cfg = views50.parse_wall_params(None)
        self.assertEqual(cfg, {"rotation": True, "interval": 15,
                               "panels": ["horloge", "indicateurs",
                                          "objectifs"],
                               "alerte_visuelle": False,
                               "alerte_sonore": False, "refresh": 300})
        cfg = views50.parse_wall_params(
            {"interval": "9999", "refresh": "30", "panels": "horloge,xx",
             "rotation": "non", "alerte_visuelle": "oui",
             "alerte_sonore": "1"})
        self.assertEqual(cfg["interval"], 120)
        self.assertEqual(cfg["refresh"], 60)
        self.assertEqual(cfg["panels"], ["horloge"])
        self.assertFalse(cfg["rotation"])
        self.assertTrue(cfg["alerte_visuelle"])
        self.assertTrue(cfg["alerte_sonore"])
        cfg = views50.parse_wall_params(
            {"interval": "abc", "refresh": "0",
             "panels": ["objectifs", "horloge"]})
        self.assertEqual(cfg["interval"], 15)
        self.assertEqual(cfg["refresh"], 0)
        # Ordre canonique des panneaux, pas celui de l'URL.
        self.assertEqual(cfg["panels"], ["horloge", "objectifs"])

    def test_formulaire_configure_cases_decochees(self):
        cfg = views50.parse_wall_params({"configured": "1"})
        self.assertFalse(cfg["rotation"])
        self.assertFalse(cfg["alerte_visuelle"])
        self.assertEqual(cfg["panels"], list(views50.WALL_PANELS))

    def test_rotation_pause_et_mouvement_reduit(self):
        page = self._mur()
        for fragment in ("data-wall-panel=\"horloge\"",
                         "data-wall-panel=\"indicateurs\"",
                         "data-wall-panel=\"objectifs\"",
                         "prefers-reduced-motion: reduce",
                         "mouseenter", "mouseleave", "focusin",
                         "ArrowRight", "ArrowLeft", "Escape",
                         "visibilitychange", "wall-pause",
                         "aria-live=\"polite\""):
            self.assertIn(fragment, page)
        self.assertIn('data-rotation="1"', page)
        self.assertIn('data-interval="15"', page)
        page = self._mur(config={"rotation": "0", "interval": "30",
                                 "panels": "indicateurs"})
        self.assertIn('data-rotation="0"', page)
        self.assertIn('data-interval="30"', page)
        self.assertNotIn('data-wall-panel="horloge"', page)

    def test_alertes_desactivees_par_defaut(self):
        page = self._mur(retard=3)
        self.assertNotIn('class="wall-alert"', page)
        self.assertNotIn('role="alert"', page)
        self.assertNotIn("AudioContext", page)

    def test_alertes_optionnelles_activees(self):
        page = self._mur(retard=3, config={"alerte_visuelle": "1",
                                           "alerte_sonore": "1"})
        self.assertIn('class="wall-alert" role="alert"', page)
        self.assertIn("3 maintenance(s) en retard", page)
        self.assertIn("AudioContext", page)
        # Sans retard, pas d'alerte même activée.
        page = self._mur(retard=0, config={"alerte_visuelle": "1"})
        self.assertNotIn('role="alert"', page)


class ThemeAaa(unittest.TestCase):
    def test_calcul_contraste_connu(self):
        # Noir sur blanc : 21:1 ; même couleur : 1:1.
        self.assertEqual(
            views55.validate_theme_contrast("#ffffff", "#000000",
                                            strict_aaa=True), 21.0)
        with self.assertRaises(ValueError):
            views55.validate_theme_contrast("#808080", "#808080")

    def test_aa_accepte_aaa_refuse_avec_ratio(self):
        # #767676 sur blanc ≈ 4,54:1 : AA oui, AAA non.
        ratio = views55.validate_theme_contrast("#ffffff", "#767676")
        self.assertGreaterEqual(ratio, 4.5)
        self.assertLess(ratio, 7.0)
        with self.assertRaises(ValueError) as ctx:
            views55.validate_theme_contrast("#ffffff", "#767676",
                                            strict_aaa=True)
        message = str(ctx.exception)
        self.assertIn("AAA", message)
        self.assertIn("7,00:1", message)
        self.assertIn(f"{ratio:.2f}".replace(".", ",") + ":1", message)

    def test_aaa_surface_mesuree(self):
        # Texte noir : fond blanc 21:1, surface #767676 ≈ 4,62:1.
        with self.assertRaises(ValueError) as ctx:
            views55.validate_theme_contrast(
                "#ffffff", "#000000", strict_aaa=True,
                surface="#767676")
        self.assertIn("texte/surface", str(ctx.exception))
        # Sans surface fournie, seul le fond est exigé.
        self.assertEqual(views55.validate_theme_contrast(
            "#ffffff", "#000000", strict_aaa=True), 21.0)

    def test_couleur_invalide(self):
        with self.assertRaises(ValueError):
            views55.validate_theme_contrast("blanc", "#000000",
                                            strict_aaa=True)
        with self.assertRaises(ValueError):
            views55.validate_theme_contrast("#fff", "#000000")

    def test_page_theme_option_stricte(self):
        page = views55.theme_page(USER, "c", THEME, THEME_CSS)
        self.assertIn('name="strict_aaa"', page)
        self.assertIn("7:1", page)
        self.assertIn("AAA atteint", page)
        self.assertNotIn("checked", page.split('name="strict_aaa"')[1]
                         .split(">")[0])
        page = views55.theme_page(USER, "c", THEME, THEME_CSS,
                                  strict_aaa=True)
        self.assertIn("checked", page.split('name="strict_aaa"')[1]
                      .split(">")[0])
        theme_aa = {**THEME, "contrast": 4.54}
        page = views55.theme_page(USER, "c", theme_aa, THEME_CSS)
        self.assertIn("AA seulement", page)


if __name__ == "__main__":
    unittest.main()
