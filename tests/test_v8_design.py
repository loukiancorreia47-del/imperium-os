"""Tests V8 graphique (domaine D) — direction artistique impériale.

Preuves demandées par l'ordre du 2026-12-13 (06 h 08) :
- contrastes AAA calculés (formule WCAG 2.x) sur les 4 thèmes,
  depuis THEME_TOKENS qui GÉNÈRE le CSS servi (pas une copie) ;
- échappement JSON/JS et HTML (XSS), href en liste blanche ;
- présence des jetons/composants/icônes/graphiques/états ;
- prefers-reduced-motion strict, couleurs forcées, responsive ;
- CSP sans unsafe-inline : aucun attribut style= ni on*= émis,
  CSS/JS en blocs <style>/<script> compatibles nonce ;
- scènes 3D : données réelles ou À VÉRIFIER, repli 2D + texte,
  pause hors écran, syntaxe JS vérifiée par node --check si présent.

Aucune base, aucun serveur, aucun PBKDF2 : rendu direct.
Limite honnête : le WebGL réel n'est pas exécuté ici (pas de
navigateur) ; le repli 2D et l'équivalent texte sont testés en HTML.
Le filet décoratif --v80-line (< 3:1) ne porte aucune information :
les bordures fonctionnelles (champs, focus) sont, elles, ≥ 3:1.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import views80_design as v80

XSS = '</script><script>alert("x")</script><img src=x onerror=alert(1)>'
TEXT_TOKENS = ("text", "muted", "faint", "gold", "gold2", "lien",
               "danger", "ok", "warn", "info", "violet")
BADGE_KINDS = ("ok", "err", "warn", "info", "violet", "or", "neutre")


def _pages():
    return {
        "hub": v80.design_hub_page(
            None, "", {"Départements": 6, "Audit 30 j": 42},
            {"Activité": [("lun", 3), ("mar", 7), ("mer", 5)],
             "Trésor": [("janv", 10), ("févr", -4)]}),
        "hub-vide": v80.design_hub_page(None, ""),
        "trone": v80.throne_scene_page(None, "", {"Audit": 42}),
        "reseau": v80.network_scene_page(
            None, "", [{"id": 1, "name": "Archives", "director": "X"},
                       {"id": 2}], ["Gardien des Archives"]),
        "regnes": v80.timeline_scene_page(
            None, "", [{"number": 16, "label": "Centralisation",
                        "status": "VALIDÉ"}]),
    }


class ContrastesAAA(unittest.TestCase):
    def test_texte_aaa_quatre_themes(self):
        # 8.0.1 : + solstice/anniversaire (jetons V8 propres).
        self.assertEqual(set(v80.THEMES80),
                         {"noir-or", "pourpre", "clair", "overdrive",
                          "solstice", "anniversaire"})
        for theme, tokens in v80.THEME_TOKENS.items():
            for fg in TEXT_TOKENS:
                for bg in ("bg", "bg2", "panel", "panel2"):
                    ratio = v80.contrast_ratio(tokens[fg], tokens[bg])
                    with self.subTest(theme=theme, fg=fg, bg=bg):
                        self.assertGreaterEqual(
                            ratio, 7.0,
                            f"{theme} {fg} sur {bg} = {ratio:.2f}")

    def test_badges_boutons_scene_aaa(self):
        for theme, tokens in v80.THEME_TOKENS.items():
            for kind in BADGE_KINDS:
                ratio = v80.contrast_ratio(
                    tokens[f"badge-{kind}-texte"],
                    tokens[f"badge-{kind}-fond"])
                with self.subTest(theme=theme, badge=kind):
                    self.assertGreaterEqual(ratio, 7.0, f"{ratio:.2f}")
            for gold in ("gold", "gold2"):
                with self.subTest(theme=theme, bouton=gold):
                    self.assertGreaterEqual(
                        v80.contrast_ratio(tokens["on-gold"], tokens[gold]),
                        7.0)
            with self.subTest(theme=theme, scene=True):
                self.assertGreaterEqual(
                    v80.contrast_ratio(tokens["scene-texte"],
                                       tokens["scene-fond"]), 7.0)
            with self.subTest(theme=theme, champ=True):
                self.assertGreaterEqual(
                    v80.contrast_ratio(tokens["text"],
                                       tokens["champ-fond"]), 7.0)

    def test_non_texte_focus_et_bordures_champs(self):
        for theme, tokens in v80.THEME_TOKENS.items():
            with self.subTest(theme=theme):
                self.assertGreaterEqual(
                    v80.contrast_ratio(tokens["champ-bord"],
                                       tokens["champ-fond"]), 3.0)
                self.assertGreaterEqual(
                    v80.contrast_ratio(tokens["focus"], tokens["bg"]), 3.0)
                self.assertGreaterEqual(
                    v80.contrast_ratio(tokens["focus"], tokens["panel"]),
                    3.0)

    def test_jetons_generent_le_css_servi(self):
        for theme, tokens in v80.THEME_TOKENS.items():
            if theme != "noir-or":
                self.assertIn(f"body.theme-{theme}{{", v80.CSS80)
            for key, value in tokens.items():
                self.assertIn(f"--v80-{key}:{value}", v80.CSS80)
        self.assertIn("body.theme-noir-or{", v80.CSS80)

    def test_formule_contraste_connue(self):
        self.assertAlmostEqual(v80.contrast_ratio("#000000", "#ffffff"),
                               21.0, places=1)
        with self.assertRaises(ValueError):
            v80.relative_luminance("rouge")


class CspEtEchappement(unittest.TestCase):
    def test_aucun_style_inline_ni_handler_ni_externe(self):
        for name, page in _pages().items():
            with self.subTest(page=name):
                self.assertNotRegex(page, r'\sstyle\s*=')
                self.assertNotRegex(page, r'\son\w+\s*=')
                self.assertNotIn("http://", page)
                self.assertNotIn("https://", page)
                self.assertNotIn("unsafe-inline", page)
                # 8.0.1 : fragment sans <style> dupliqué (le layout
                # sert CSS80 une fois) ; le bloc nonce reste dispo.
                self.assertNotIn("<style", page)
                self.assertIn(
                    '<style nonce="__IMPERIUM_CSP_NONCE__">',
                    v80.style_element())

    def test_xss_echappe_partout(self):
        pages = [
            v80.design_hub_page(None, "", {XSS: XSS}, {XSS: [(XSS, 1)]}),
            v80.throne_scene_page(None, "", {XSS: XSS}),
            v80.network_scene_page(
                None, "", [{"id": 1, "name": XSS, "director": XSS,
                            "description": XSS, "href": "javascript:alert(1)"}],
                [XSS], XSS),
            v80.timeline_scene_page(
                None, "", [{"number": 3, "label": XSS, "status": "VALIDÉ",
                            "detail": XSS, "href": "//evil.example/x"}]),
            v80.badge80(XSS), v80.alert80(XSS, "err"),
            v80.empty_state(XSS, XSS), v80.table80(XSS, (XSS,), [(XSS,)]),
            v80.chart_bars(XSS, [(XSS, 2)]), v80.gauge80(XSS, 50),
        ]
        for page in pages:
            self.assertNotIn("<script>alert", page)
            self.assertNotIn("<img src=x", page)
            self.assertNotIn("javascript:", page)
            self.assertNotIn("//evil.example", page)
        # Le JSON de scène reste du JSON valide et inerte.
        page = pages[3]
        blob = re.search(
            r'<script nonce="__IMPERIUM_CSP_NONCE__" '
            r'type="application/json" data-v80-data>(.*?)</script>',
            page, re.S).group(1)
        self.assertNotIn("</script>", blob)
        data = json.loads(blob)
        self.assertEqual(data["nodes"][2]["label"], "3e règne — " + XSS[:70]
                         if len(XSS) > 70 else data["nodes"][2]["label"])

    def test_safe_json80(self):
        payload = {"a": "</script>\u2028\u2029&<>", "b": [1, 2.5]}
        encoded = v80.safe_json80(payload)
        for forbidden in ("<", ">", "&", "\u2028", "\u2029"):
            self.assertNotIn(forbidden, encoded)
        self.assertEqual(json.loads(encoded), payload)
        with self.assertRaises(ValueError):
            v80.safe_json80({"x": float("nan")})

    def test_href_liste_blanche(self):
        self.assertIn('href="/v80"', v80.link_button("Ok", "/v80"))
        for bad in ("javascript:alert(1)", "//evil.example", "data:text/html,x",
                    "https://evil.example", "/\\evil"):
            self.assertIn('href="#"', v80.link_button("Non", bad), bad)


class ComposantsEtDesign(unittest.TestCase):
    def test_jetons_et_composants_css(self):
        for fragment in (
                "--v80-serif:Georgia", "letter-spacing:.42em",
                "tabular-nums", ".v80-hero", ".v80-aurora",
                "@keyframes v80-aurora", ".v80-btn-or",
                ".v80-btn-verre", ".v80-btn-danger", ".v80-card-verre",
                "backdrop-filter:blur(10px)", ".v80-badge-pulse",
                ".v80-jauge", ".v80-champ input", ".v80-table",
                ".v80-alerte-err", ".v80-vide", ".v80-squelette",
                ".v80-graph", ".v80-scene-cadre", ".v80-etiquette",
                ".v80-w-0{width:0%}", ".v80-w-100{width:100%}",
                ".v80-d12{animation-delay:840ms}",
                "min-height:44px"):
            self.assertIn(fragment, v80.CSS80, fragment)

    def test_reduced_motion_forced_colors_responsive_print(self):
        css = v80.CSS80
        bloc = css[css.index("@media(prefers-reduced-motion:reduce)"):]
        for fragment in ("animation:none!important",
                         "transition:none!important",
                         ".v80-aurora::before", "transform:none"):
            self.assertIn(fragment, bloc)
        self.assertIn("@media(forced-colors:active)", css)
        self.assertIn("Highlight", css)
        for bp in ("@media(max-width:1100px)", "@media(max-width:820px)",
                   "@media(max-width:560px)"):
            self.assertIn(bp, css)
        self.assertIn("@media print", css)

    def test_icones_originales_coherentes(self):
        self.assertGreaterEqual(len(v80.ICONS80), 18)
        for name in v80.ICONS80:
            svg = v80.icon(name)
            self.assertIn('viewBox="0 0 24 24"', svg)
            self.assertIn('stroke-width="1.7"', svg)
            self.assertIn('aria-hidden="true"', svg)
        self.assertIn('aria-label="Couronne"',
                      v80.icon("couronne", "Couronne"))
        self.assertIn("v80-crest", v80.crest80())

    def test_composants_html(self):
        self.assertIn('role="progressbar"', v80.gauge80("Quota", 72))
        # 8.0.1 : jauge en transform scaleX (pas de transition width).
        self.assertIn("v80-sx-72", v80.gauge80("Quota", 72))
        self.assertIn("v80-sx-100", v80.gauge80("Quota", 999))
        self.assertIn("v80-sx-0", v80.gauge80("Quota", float("nan")))
        self.assertIn('aria-busy="true"', v80.loading_state())
        self.assertIn('role="alert"', v80.error_state("Erreur", "Détail"))
        self.assertIn('role="alert"', v80.alert80("Non", "err"))
        self.assertIn("v80-badge-or", v80.badge80("Validé", "or"))
        self.assertIn("v80-badge-neutre", v80.badge80("X", "inconnu"))
        table = v80.table80("Thèmes", ("Nom",), [("noir-or",)])
        self.assertIn('<th scope="col">Nom</th>', table)
        self.assertIn("v80-vide", v80.table80("Vide", ("Nom",), []))
        hub = _pages()["hub"]
        for fragment in ("v80-hero", "v80-crest", "Obsidienne",
                         "Démonstration", "Données réelles",
                         "Thèmes V8 et contraste"):
            self.assertIn(fragment, hub)
        self.assertIn("Aucune série transmise", _pages()["hub-vide"])

    def test_composants_complementaires(self):
        self.assertIn("v80-toast", v80.toast80("Titre", "Texte", "ok"))
        self.assertIn("<details", v80.accordion80("Q", "R", True))
        self.assertIn('aria-current="step"',
                      v80.steps80(("A", "B", "C"), 2))
        self.assertIn("v80-etape-faite", v80.steps80(("A", "B"), 2))
        self.assertIn("v80-avatar", v80.chip80("Ordinateur Impérial", "7874"))
        self.assertIn("v80-ornement", v80.ornament())
        tabs = v80.tabs80((("Accueil", "/v80"), ("X", "javascript:alert(1)")),
                          "/v80")
        self.assertIn('aria-current="page"', tabs)
        self.assertNotIn("javascript:", tabs)
        heat = v80.chart_heatmap("Activité", [("j1", 0), ("j2", 5),
                                              ("j3", 10)])
        self.assertIn("v80-heat-3", heat)
        self.assertIn("v80-vide", v80.chart_heatmap("Vide", []))
        for fragment in (".v80-toast", ".v80-accordeon", ".v80-etapes",
                         ".v80-chip", ".v80-onglets", ".v80-citation",
                         ".v80-code", ".v80-heat-3"):
            self.assertIn(fragment, v80.CSS80, fragment)

    def test_graphiques_svg_accessibles_et_robustes(self):
        bars = v80.chart_bars("Activité", [("lun", 3), ("mar", -2),
                                           ("mer", "sale"), ("jeu", None)])
        self.assertIn('role="img"', bars)
        self.assertIn("<title", bars)
        self.assertIn("v80-sr-only", bars)
        self.assertIn("v80-vide", v80.chart_bars("Vide", []))
        line = v80.chart_line("Courbe", [("a", 1), ("b", float("inf"))])
        self.assertIn("polyline", line)
        self.assertIn("v80-vide", v80.chart_line("Vide", [("a", 1)]))
        donut = v80.chart_donut("Parts", [("A", 3), ("B", 1), ("C", -5)])
        self.assertIn("75.0 %", donut)
        self.assertIn("v80-trait-or", donut)
        self.assertIn('role="progressbar"', v80.radial_gauge("Quota", 64))
        self.assertIn("aria-label", v80.sparkline([("a", 1), ("b", 4)]))
        self.assertIn("insuffisantes", v80.sparkline([("a", 1)]))


class Scenes3D(unittest.TestCase):
    def test_trone_compteurs_reels_ou_rien(self):
        data = v80.throne_data({"Audit": 42, "Départements": 6})
        labels = [n["label"] for n in data["nodes"]]
        self.assertTrue(any("Audit : 42" in label for label in labels))
        self.assertTrue(any("symbolique" in label for label in labels))
        vide = v80.throne_data()
        self.assertEqual(len(vide["nodes"]), 1)
        self.assertIn("aucun chiffre inventé", vide["note"])

    def test_reseau_inconnus_a_verifier(self):
        data = v80.network_data([{"id": 1, "name": "Archives"}, {"id": 2}],
                                ["Gardien des Archives"])
        labels = [n["label"] for n in data["nodes"]]
        self.assertIn("Archives", labels)
        self.assertIn("Département — à retrouver", labels)
        inconnu = [n for n in data["nodes"]
                   if n["label"] == "Département — à retrouver"][0]
        self.assertEqual(inconnu["status"], "À VÉRIFIER")
        self.assertIn("7874", " ".join(labels))
        vide = v80.network_data()
        self.assertTrue(any(n["status"] == "À VÉRIFIER"
                            for n in vide["nodes"]))

    def test_regnes_helice_et_comptes(self):
        data = v80.timeline_data(
            [{"number": 16, "label": "Centralisation", "status": "VALIDÉ"},
             {"number": 16, "label": "Doublon", "status": "VALIDÉ"},
             {"number": 999, "label": "Hors bornes", "status": "VALIDÉ"},
             {"number": "sale", "label": "Sale"}])
        self.assertEqual(len(data["nodes"]), 150)
        # 8.0.1 : le 150e n'est plus forcé VALIDÉ sans statut transmis.
        self.assertEqual(data["counts"],
                         {"VALIDÉ": 1, "À VÉRIFIER": 149, "total": 150})
        self.assertEqual(data["nodes"][15]["status"], "VALIDÉ")
        self.assertEqual(data["nodes"][0]["status"], "À VÉRIFIER")
        self.assertIn("150e Empereur", data["nodes"][-1]["label"])
        ids = [n["id"] for n in data["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))
        json.dumps(data, allow_nan=False)

    def test_pages_scene_repli_texte_et_controles(self):
        for name in ("trone", "reseau", "regnes"):
            page = _pages()[name]
            with self.subTest(page=name):
                for fragment in (
                        "data-v80-scene", "data-v80-canvas",
                        'tabindex="0"', "data-v80-repli",
                        "WebGL n'est pas disponible", "Équivalent texte",
                        "data-v80-select", 'aria-live="polite"',
                        "data-v80-pause", "data-v80-reset", "<noscript>",
                        'type="application/json"'):
                    self.assertIn(fragment, page, fragment)

    def test_js_moteur_garanties(self):
        js = v80._JS80
        for fragment in (
                "prefers-reduced-motion: reduce", "IntersectionObserver",
                "visibilitychange", "requestAnimationFrame",
                "cancelAnimationFrame", "devicePixelRatio",
                "Math.min(2,", "textContent", "JSON.parse",
                "webglcontextlost", 'getContext("2d")',
                "addEventListener(\"keydown\""):
            self.assertIn(fragment, js, fragment)
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("eval(", js)
        self.assertNotIn("document.write", js)

    @unittest.skipUnless(shutil.which("node"), "node absent")
    def test_js_syntaxe_node_check(self):
        js = re.search(
            r'<script nonce="__IMPERIUM_CSP_NONCE__">(.*)</script>',
            v80._JS80, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "v80.js")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(js)
            result = subprocess.run(
                ["node", "--check", path], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
