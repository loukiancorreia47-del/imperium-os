"""Tests identité visuelle V8 — blason, icônes, états vides, graphiques.

SVG bien formé (parse XML strict), échappement des libellés, contrastes
WCAG calculés, tailles bornées, aucune ressource externe, mouvement
réduit respecté. Aucune base, aucun serveur.
"""
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import views80_art as art

XSS = '<script>alert("x")</script>&\''
SVG_RE = re.compile(r"<svg.*?</svg>", re.S)


def parse_svg(html_text):
    match = SVG_RE.search(html_text)
    assert match, "aucun <svg> trouvé"
    return ET.fromstring(match.group(0))


class TestBlason(unittest.TestCase):
    def test_variantes_bien_formees_et_bornees(self):
        limites = {"complet": 6000, "monochrome": 6000,
                   "favicon": 2000, "ceremoniel": 11000}
        for variante, limite in limites.items():
            svg = art.crest(variante, 160, title="Blason impérial")
            ET.fromstring(svg)
            self.assertLess(len(svg), limite, variante)
            self.assertIn('role="img"', svg)

    def test_decoratif_par_defaut(self):
        svg = art.crest()
        self.assertIn('aria-hidden="true"', svg)
        self.assertIn('focusable="false"', svg)
        self.assertNotIn("<title>", svg)

    def test_monochrome_current_color(self):
        svg = art.crest("monochrome")
        self.assertIn("currentColor", svg)
        self.assertNotIn("#d4af37", svg.replace("var(--gold,#d4af37)", ""))

    def test_couleur_parametrable_validee(self):
        # V8 intégré : couleur en attributs SVG, aucun style inline
        # (CSP style-src-attr 'none').
        svg = art.crest(color="#123ABC")
        self.assertIn("#123abc", svg)
        self.assertNotIn("style=", svg)
        injection = art.crest(color='red}body{display:none')
        self.assertNotIn("display:none", injection)
        self.assertNotIn("style=", injection)

    def test_devise_et_initiales_echappees(self):
        svg = art.crest("ceremoniel", devise=XSS, initials="L<C>9!")
        ET.fromstring(svg)
        self.assertNotIn("<script>", svg)
        self.assertIn("&LT;SCRIPT&GT;", svg.upper())

    def test_favicon_data_uri_sans_reseau(self):
        uri = art.crest_favicon_data_uri()
        self.assertTrue(uri.startswith("data:image/svg+xml,"))
        self.assertNotIn("http://", uri.replace("http%3A%2F%2Fwww.w3.org", ""))
        self.assertLess(len(uri), 2600)

    def test_variante_inconnue_repli_complet(self):
        self.assertIn("art-crest-complet", art.crest("nimporte-quoi"))


class TestIcones(unittest.TestCase):
    NAVIGATION = ("tableau-de-bord", "archives", "decisions", "personnel",
                  "departements", "chronologie", "coffre", "vote",
                  "maintenance", "objectifs", "calendrier", "statistiques",
                  "automatisations", "messagerie", "fichiers", "documents",
                  "aide", "parametres", "securite", "pont", "gardiens",
                  "renseignement", "economie", "unites", "carte", "chat-7874")

    def test_couverture_navigation(self):
        for nom in self.NAVIGATION:
            self.assertIn(nom, art.ICONS)
        self.assertGreaterEqual(len(art.ICONS), 60)

    def test_toutes_bien_formees_et_legeres(self):
        for nom in art.ICONS:
            svg = art.icon(nom, label=nom)
            ET.fromstring(svg)
            self.assertLess(len(svg), 1200, nom)
            self.assertIn('stroke-width="1.6"', svg)

    def test_alias_historiques_views(self):
        for alias in ("dashboard", "chat", "departments", "vault", "polls",
                      "settings", "logout", "control", "users"):
            ET.fromstring(art.icon(alias))

    def test_decorative_ou_informative(self):
        self.assertIn('aria-hidden="true"', art.icon("archives"))
        informative = art.icon("archives", label="Archives " + XSS)
        ET.fromstring(informative)
        self.assertIn('role="img"', informative)
        self.assertNotIn("<script>", informative)

    def test_sprite_et_use(self):
        sprite = art.icon_sprite()
        ET.fromstring(sprite)
        self.assertLess(len(sprite), 22000)  # une fois par page
        for nom in art.ICONS:
            self.assertIn(f'id="art-ico-{nom}"', sprite)
        use = art.icon_use("coffre")
        ET.fromstring(use)
        self.assertIn('href="#art-ico-coffre"', use)
        self.assertLess(len(use), 420)

    def test_icone_inconnue_erreur_explicite(self):
        with self.assertRaises(KeyError):
            art.icon("icone-qui-nexiste-pas")


class TestEtatsVides(unittest.TestCase):
    def test_domaines_requis(self):
        for kind in ("archives", "taches", "messages", "recherche",
                     "erreur-404", "maintenance"):
            html_out = art.empty_state(kind)
            parse_svg(html_out)
            self.assertIn('aria-hidden="true"', html_out)  # illustration décorative
            self.assertLess(len(html_out), 4200, kind)

    def test_textes_echappes_et_action_validee(self):
        html_out = art.empty_state("archives", title=XSS, text=XSS,
                                   action=("/archives", "Ouvrir " + XSS))
        self.assertNotIn("<script>", html_out)
        self.assertIn('href="/archives"', html_out)
        for href in ("javascript:alert(1)", "https://evil.example",
                     '"/onmouseover="x'):
            refuse = art.empty_state("archives", action=(href, "X"))
            self.assertNotIn("<a ", refuse, href)

    def test_kind_inconnu_repli_generique(self):
        self.assertIn("art-empty-generique", art.empty_state("???"))


class TestGraphiques(unittest.TestCase):
    def _check(self, html_out, limite=9000):
        parse_svg(html_out)
        self.assertIn('role="img"', html_out)
        self.assertIn("art-sr-only", html_out)      # valeurs en tableau
        self.assertIn("<caption>", html_out)
        self.assertLess(len(html_out), limite)
        return html_out

    def test_courbe_aire_degradee(self):
        out = self._check(art.area_chart(
            [("janv.", 12), ("févr.", 30), ("mars", 22), ("avr.", 41)],
            title="Décisions par mois"))
        self.assertIn("linearGradient", out)
        self.assertIn("maximum 41", out)

    def test_barres(self):
        out = self._check(art.bar_chart(
            {"Archives": 120, "Décisions": 45, "Votes": 8}, title="Volumes"))
        self.assertIn("la plus haute : Archives", out)

    def test_anneau_et_jauge_bornes(self):
        self._check(art.ring_progress(73, 100, label="Objectifs"))
        self.assertIn("100 %", art.ring_progress(9999, 100))
        self.assertIn("0 %", art.ring_progress(-5, 100))
        self._check(art.gauge(42, 0, 100, label="Charge", unit=" %"))
        self.assertIn("entre 0 et 100", art.gauge(9999))

    def test_sparkline_et_heatmap(self):
        self._check(art.sparkline([1, 4, 2, 8, 6], label="Activité"))
        jours = [(f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}", i % 9)
                 for i in range(182)]
        self._check(art.calendar_heatmap(jours, title="Activité 6 mois"),
                    limite=45000)

    def test_libelles_echappes_partout(self):
        sorties = [
            art.area_chart([(XSS, 1), ("b", 2)], title=XSS),
            art.bar_chart([(XSS, 3)], title=XSS),
            art.ring_progress(1, 2, label=XSS),
            art.gauge(1, label=XSS),
            art.sparkline([1, 2], label=XSS),
            art.calendar_heatmap([(XSS, 1)], title=XSS),
        ]
        for out in sorties:
            parse_svg(out)
            self.assertNotIn("<script>", out)

    def test_donnees_degenerees(self):
        for out in (art.area_chart([]), art.area_chart([("a", float("nan"))]),
                    art.bar_chart({}), art.sparkline([]),
                    art.calendar_heatmap([]), art.ring_progress("x", 0),
                    art.gauge(None, 10, 10)):
            parse_svg(out)

    def test_identifiants_degrades_uniques(self):
        page = art.area_chart([1, 2]) + art.area_chart([3, 4]) \
            + art.bar_chart([1]) + art.ring_progress(1)
        ids = re.findall(r'id="([^"]+)"', page)
        self.assertEqual(len(ids), len(set(ids)))


class TestContrastesEtCss(unittest.TestCase):
    def test_contrastes_declares_aa_aaa(self):
        for fg, bg, usage, niveau in art.CONTRAST_PAIRS:
            ratio = art.contrast_ratio(fg, bg)
            seuil = 7.0 if niveau == "AAA" else 4.5
            self.assertGreaterEqual(ratio, seuil, f"{usage} : {ratio:.2f}")

    def test_ratio_extremes(self):
        self.assertAlmostEqual(art.contrast_ratio("#000000", "#ffffff"), 21.0,
                               places=1)
        self.assertAlmostEqual(art.contrast_ratio("#d4af37", "#d4af37"), 1.0)

    def test_css_mouvement_reduit_et_couleurs_forcees(self):
        self.assertIn("prefers-reduced-motion:no-preference", art.CSS_ART)
        self.assertIn("prefers-reduced-motion:reduce", art.CSS_ART)
        self.assertIn("forced-colors:active", art.CSS_ART)
        avant = art.CSS_ART.split("prefers-reduced-motion:no-preference")[0]
        self.assertNotIn("animation:", avant)  # rien hors no-preference
        self.assertIn("animation:none!important", art.CSS_ART)

    def test_motifs_et_separateur(self):
        ET.fromstring(art.pattern_defs())
        for motif in ("grille", "losanges", "points"):
            self.assertIn(f"art-motif-{motif}", art.pattern_defs())
        sep = art.ornamental_divider("Empire " + XSS)
        self.assertNotIn("<script>", sep)
        self.assertIn('aria-hidden="true"', art.ornamental_divider())

    def test_aucune_ressource_externe(self):
        sorties = [art.CSS_ART, art.crest("ceremoniel"), art.icon_sprite(),
                   art.pattern_defs(), art.empty_state("erreur-404"),
                   art.area_chart([1, 2, 3])]
        for out in sorties:
            self.assertNotRegex(out, r"https?://(?!www\.w3\.org)")
            self.assertNotIn("@import", out)
            self.assertNotIn("url(http", out)


if __name__ == "__main__":
    unittest.main()
