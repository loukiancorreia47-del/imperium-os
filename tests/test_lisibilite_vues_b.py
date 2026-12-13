"""Lisibilité et défauts corrigés — vues B (65/70/75/3D/V8).

Chaque test verrouille un défaut réel constaté avant correction :
badge de sévérité toujours gris, condition niée perdue dans les
groupes, lien javascript: en recherche, diff qui plantait sur un
type inconnu, série tronquée par un None, aria-describedby en
double, maximum inventé, graphique qui plantait sur payload sale,
barre négative hors viewBox, aria-current absent, double
échappement. Plus : docstring française sur chaque fonction
publique des neuf modules du domaine.
"""
import ast
import os
import pathlib
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import (views3d, views65, views70, views75,
                         views80_admin, views80_art, views80_core,
                         views80_design, views80_intro)

MODULES = (views65, views70, views75, views3d, views80_design,
           views80_intro, views80_art, views80_core, views80_admin)


class _User:
    id = 1
    role = "EMPEREUR"


class TestDefautsCorriges(unittest.TestCase):
    def test_badge_severite_casse(self):
        # Le libellé affiché (« Critique ») doit colorer comme la clé.
        self.assertIn("err-b", views65._badge("Critique"))
        self.assertIn("warn", views65._badge("Haute"))
        self.assertIn("err-b", views65._badge("critique"))

    def test_presentation_mouvement_reduit(self):
        page = views65.presentation_page({})
        self.assertIn("prefers-reduced-motion:reduce", page)
        self.assertIn("#progress-bar{transition:none}", page)

    def test_condition_groupe_niée(self):
        texte = views70._condition_text({
            "logic": "all", "conditions": [],
            "groups": [{"logic": "all", "conditions": [
                {"field": "x", "op": ">", "value": 1,
                 "negate": True}]}]})
        self.assertIn("NON x > 1", texte)

    def test_recherche_lien_dangereux_neutralise(self):
        result = {"facets": {"types": {}, "statuses": {}, "months": {}},
                  "results": [{"type_label": "T",
                               "link": "javascript:alert(1)",
                               "title": "x", "status": "s",
                               "date": "d", "excerpt": "e"}],
                  "total": 1, "total_matched": 1}
        page = views70.search_page(_User(), "csrf", result, {})
        self.assertNotIn("javascript:", page)
        self.assertIn('href="#"', page)

    def test_diff_type_inconnu_ne_plante_pas(self):
        html = views75.diff_html({
            "lines": [{"type": "inconnu", "old_no": 1, "new_no": 1,
                       "text": "<b>x</b>"}],
            "truncated": False, "title_changed": False,
            "old_version": 1, "new_version": 2, "additions": 0,
            "deletions": 0, "unchanged": 1})
        self.assertIn("diff-eq", html)
        self.assertNotIn("<b>x</b>", html)

    def test_statistiques_pas_double_echappement(self):
        stats = {"scope": "own", "days": 7, "since": "2026-12-01",
                 "total": 3, "distinct_actors": 1, "by_event": [],
                 "by_category": [], "by_day": [], "by_actor": []}
        page = views75.statistics_page(_User(), "csrf", stats, False)
        self.assertIn("depuis le 2026-12-01 : 3", page)

    def test_3d_lien_panneau_liste_blanche_js(self):
        page = views3d.hub_page(_User(), "csrf", {})
        self.assertNotIn("panelLink.href", page)  # hub sans scène
        scene = views3d.globe_page(_User(), "csrf",
                                   {"markers": [], "note": ""})
        self.assertIn('found.href.charAt(0) === "/"', scene)
        self.assertIn('found.href.charAt(1) !== "/"', scene)

    def test_design_serie_none_ne_tronque_pas(self):
        data = views80_design._clean_series(
            [("a", 1), None, ("b", 2)])
        self.assertEqual([label for label, _ in data],
                         ["a", "", "b"])

    def test_design_tableau_chaine_etat_vide(self):
        html = views80_design.table80("Titre", ["a"], "abc")
        self.assertIn("v80-vide", html)
        self.assertNotIn("<table", html)

    def test_design_uid_uniques(self):
        ids = {views80_design._uid("", "g") for _ in range(50)}
        self.assertEqual(len(ids), 50)

    def test_intro_aria_describedby_unique(self):
        champ = views80_intro._password_field(
            "password", "Mot de passe", "current-password",
            hint="aide", invalid=True)
        self.assertEqual(champ.count("aria-describedby"), 1)
        self.assertIn('aria-describedby="password-hint i8-error"',
                      champ)
        self.assertIn('aria-invalid="true"', champ)

    def test_art_contraste_invalide_erreur_claire(self):
        with self.assertRaises(ValueError):
            views80_art.contrast_ratio("rouge", "#000000")
        self.assertGreater(
            views80_art.contrast_ratio("#ffffff", "#000000"), 20)

    def test_art_esc_none_et_maximum_reel(self):
        self.assertEqual(views80_art._esc(None), "")
        self.assertNotIn("maximum 1",
                         views80_art.calendar_heatmap([]))
        self.assertIn("maximum 0",
                      views80_art.calendar_heatmap([]))

    def test_art_anneau_maximum_negatif(self):
        html = views80_art.ring_progress(50, maximum=-5)
        self.assertIn("sur 100", html)

    def test_core_chart_table_payload_sale(self):
        for payload in (None, "x", {"labels": "x", "datasets": [1]},
                        {"labels": ["a"], "datasets": [{"data": "x"}]}):
            self.assertIn("Données du graphique",
                          views80_core.chart_table(payload))

    def test_core_barre_negative_a_l_axe(self):
        svg = views80_core.bar_chart_svg(
            {"labels": ["a", "b"],
             "datasets": [{"label": "s", "data": [10, -5]}]})
        # Aucun rectangle hors du viewBox (hauteur 240).
        self.assertNotIn('y="295', svg)
        self.assertIn("b : -5.0", svg)  # valeur réelle conservée

    def test_aria_current_pages(self):
        page = views80_core.changelog80_page(_User(), "csrf", [])
        self.assertIn('href="/v80/journal" aria-current="page"', page)
        page = views80_admin.alerts_page(_User(), "csrf", [])
        self.assertIn('href="/v80/admin/alertes" aria-current="page"',
                      page)

    def test_admin_statut_pas_double_echappement(self):
        page = views80_admin.status_page(
            _User(), "csrf",
            {"services": [], "genere_at": "2026-12-13T10:00:00"})
        self.assertIn("Relevé le 2026-12-13 10:00 (UTC)", page)


class TestLisibilite(unittest.TestCase):
    def test_docstrings_fonctions_publiques(self):
        manquantes = []
        for module in MODULES:
            source = pathlib.Path(module.__file__).read_text(
                encoding="utf-8")
            tree = ast.parse(source)
            self.assertTrue(ast.get_docstring(tree), module.__name__)
            for node in tree.body:
                if (isinstance(node, ast.FunctionDef)
                        and not node.name.startswith("_")
                        and not ast.get_docstring(node)):
                    manquantes.append(
                        f"{module.__name__}.{node.name}")
        self.assertEqual(manquantes, [])

    def test_aucun_style_ni_gestionnaire_inline(self):
        pages = [
            views65.presentation_page({}),
            views80_intro.login_page_v8("csrf"),
            views80_design.design_hub_page(_User(), "csrf"),
            views80_art.empty_state(),
        ]
        for page in pages:
            self.assertNotIn(" style=", page)
            self.assertNotIn(" onclick=", page)
            self.assertNotIn("unsafe-inline", page)


if __name__ == "__main__":
    unittest.main()
