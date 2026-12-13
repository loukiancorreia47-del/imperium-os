"""Tests accessibilité V7 — contrastes AAA calculés, thèmes saisonniers.

Mesure par calcul (formule WCAG 2.x) sur les variables effectives de
chaque thème, dans l'ordre de cascade servi. Avant V7 (mesuré le
2026-12-13, avant correction) les pires ratios texte normal étaient :
noir-or 5,15 (--faint sur --panel3), pourpre 4,86, overdrive 5,03
(--gold), clair 5,00 (--gold sur --bg) — AA partout, AAA nulle part
sur ces paires. Après V7 : >= 7:1 exigé ci-dessous sur le texte
normal et les composants, pour les 6 thèmes (4 historiques +
Solstice + Anniversaire du règne, sélection manuelle uniquement).

Limites honnêtes non couvertes par ce calcul : thème personnalisé
V5.5 injecté en style inline (AA imposé seulement), dégradés,
canvas 3D, états désactivés (exemptés WCAG).
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import identity, views

CSS_TOTAL = views.CSS + views.CSS25 + views.CSS50 + views.CSS55 + views.CSS60
THEMES = ("noir-or", "pourpre", "overdrive", "clair",
          "solstice", "anniversaire")
# Pires ratios mesurés AVANT le bloc V7 (régression documentée).
AVANT = {"noir-or": 5.15, "pourpre": 4.86, "overdrive": 5.03,
         "clair": 5.00}


def _blocs(selecteur):
    return re.findall(re.escape(selecteur) + r"\{([^}]*)\}", CSS_TOTAL)


def variables(theme):
    vars_ = {}
    for bloc in _blocs(":root"):
        vars_.update(re.findall(r"(--[\w-]+):([^;}]+)", bloc))
    for bloc in re.findall(r"(?:^|\n)body\{([^}]*)\}", CSS_TOTAL):
        vars_.update(re.findall(r"(--[\w-]+):([^;}]+)", bloc))
    for bloc in _blocs(f"body.theme-{theme}"):
        vars_.update(re.findall(r"(--[\w-]+):([^;}]+)", bloc))
    for _ in range(6):
        for nom, valeur in list(vars_.items()):
            m = re.fullmatch(r"var\((--[\w-]+)\)", valeur.strip())
            if m and m.group(1) in vars_:
                vars_[nom] = vars_[m.group(1)]
    return {nom: valeur.strip() for nom, valeur in vars_.items()}


def _luminance(hexa):
    hexa = hexa.lstrip("#")
    canaux = [int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4)]

    def lineaire(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lineaire(c) for c in canaux)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    l1, l2 = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


class _User:
    display_name = "Sa Majesté"
    username = "empereur"
    role = "EMPEREUR"
    theme = "solstice"
    intro_enabled = False
    briefing_enabled = True
    crest_initials = "LC"
    crest_emblem = "couronne"
    crest_color = "#d4af37"
    totp_enabled = False
    must_change_password = False

    def can(self, permission):
        return True


class ContrastesAAA(unittest.TestCase):
    def test_texte_normal_aaa_sur_fonds_principaux(self):
        textes = ["--text", "--muted", "--faint", "--gold", "--gold2",
                  "--lien", "--lien-survol", "--danger", "--ok",
                  "--warn", "--info", "--violet"]
        for theme in THEMES:
            vars_ = variables(theme)
            pire = 99.0
            for texte in textes:
                for fond in ("--bg", "--panel", "--panel2", "--panel3"):
                    r = ratio(vars_[texte], vars_[fond])
                    pire = min(pire, r)
                    with self.subTest(theme=theme, texte=texte, fond=fond):
                        self.assertGreaterEqual(
                            r, 7.0,
                            f"{texte} {vars_[texte]} sur {fond} "
                            f"{vars_[fond]} = {r:.2f}")
            if theme in AVANT:  # progrès mesuré, pas seulement affirmé
                self.assertGreater(pire, AVANT[theme], theme)

    def test_composants_aaa(self):
        paires = [
            ("--on-accent", "--gold"), ("--on-accent", "--gold2"),
            ("--on-danger", "--danger-fort"),
            ("--on-danger", "--danger-fort-survol"),
            ("--badge-ok-texte", "--badge-ok-fond"),
            ("--badge-err-texte", "--badge-err-fond"),
            ("--badge-warn-texte", "--badge-warn-fond"),
            ("--badge-info-texte", "--badge-info-fond"),
            ("--badge-violet-texte", "--badge-violet-fond"),
            ("--badge-neutre-texte", "--badge-neutre-fond"),
            ("--badge-or-texte", "--badge-or-fond"),
            ("--alerte-err-texte", "--alerte-err-fond"),
            ("--alerte-ok-texte", "--alerte-ok-fond"),
            ("--alerte-warn-texte", "--alerte-warn-fond"),
            ("--alerte-info-texte", "--alerte-info-fond"),
            ("--text", "--champ-fond"), ("--faint", "--champ-fond"),
        ]
        for theme in THEMES:
            vars_ = variables(theme)
            for texte, fond in paires:
                with self.subTest(theme=theme, texte=texte, fond=fond):
                    self.assertGreaterEqual(
                        ratio(vars_[texte], vars_[fond]), 7.0,
                        f"{texte} sur {fond}")

    def test_non_texte_focus_et_bordures_aa(self):
        # WCAG non-texte : 3:1 (pas de niveau AAA supérieur défini).
        for theme in THEMES:
            vars_ = variables(theme)
            with self.subTest(theme=theme):
                self.assertGreaterEqual(
                    ratio(vars_["--champ-bord"], vars_["--champ-fond"]), 3.0)
                self.assertGreaterEqual(
                    ratio(vars_["--focus"], vars_["--bg"]), 3.0)
                self.assertGreaterEqual(
                    ratio(vars_["--focus"], vars_["--panel"]), 3.0)


class BlocV7EtCibles(unittest.TestCase):
    def test_bloc_delimite_en_fin_de_feuille(self):
        css = views.CSS60
        self.assertEqual(css.count("V7 ACCESSIBILITÉ"), 1)
        # Après les couches V6/V6.5 : c'est la dernière couche servie.
        self.assertGreater(css.index("V7 ACCESSIBILITÉ"),
                           css.index("V6.5 interface"))

    def test_cibles_44px(self):
        decls = re.findall(r"--cible-petite:(\d+)px", CSS_TOTAL)
        self.assertEqual(decls[-1], "44")  # dernière déclaration gagne
        for fragment in (".btn.small,.btn.danger,.toast-close",
                         "min-height:44px", "min-width:44px",
                         'input[type="checkbox"],input[type="radio"]'
                         "{width:24px;height:24px}"):
            self.assertIn(fragment, views.CSS60)

    def test_focus_mouvement_couleurs_forcees(self):
        css = views.CSS60
        bloc = css[css.index("V7 ACCESSIBILITÉ"):]
        for fragment in (":focus-visible{outline:3px solid var(--focus)",
                         "outline-offset:3px",
                         "@media(prefers-reduced-motion:reduce)",
                         ".wall .stats-grid .card{animation:none!important}",
                         "@media(forced-colors:active)",
                         "a{color:LinkText}", "outline:3px solid Highlight",
                         "main p a,main li a{text-decoration:underline"):
            self.assertIn(fragment, bloc)

    def test_ordre_tabulation_et_aria_layout(self):
        # Aucun tabindex positif (ordre = ordre du document).
        src = os.path.join(os.path.dirname(__file__), "..", "src",
                           "imperium_os", "views.py")
        with open(src, encoding="utf-8") as handle:
            self.assertIsNone(re.search(r'tabindex="[1-9]', handle.read()))
        html = views.layout("Test", "<h1>Test</h1>", _User(), "csrf",
                            active="/wall")
        self.assertLess(html.index("skip-link"), html.index("<main"))
        self.assertIn('aria-label="Navigation impériale"', html)
        self.assertIn('id="contenu"', html)
        self.assertIn("theme-solstice", html)


class ThemesSaisonniersEtKiosque(unittest.TestCase):
    def test_saisonniers_selectionnables_manuellement(self):
        self.assertIn("solstice", identity.IdentityService.THEMES)
        self.assertIn("anniversaire", identity.IdentityService.THEMES)
        html = views.preferences_html(_User(), "csrf")
        self.assertIn('value="solstice" selected', html)
        self.assertIn('value="anniversaire"', html)
        self.assertIn("saisonnier, manuel", html)

    def test_aucune_activation_automatique_par_date(self):
        # Les thèmes saisonniers ne doivent apparaître ni dans le
        # routage ni dans un calcul de date : choix manuel seulement.
        base = os.path.join(os.path.dirname(__file__), "..", "src",
                            "imperium_os")
        for name in ("web.py", "identity.py"):
            with open(os.path.join(base, name), encoding="utf-8") as h:
                texte = h.read()
            for theme in ("solstice", "anniversaire"):
                for ligne in texte.splitlines():
                    if theme in ligne:
                        self.assertNotRegex(
                            ligne, r"date|month|day|today|now\(",
                            f"{name}: {ligne}")

    def test_kiosque_mural_css(self):
        bloc = views.CSS60[views.CSS60.index("V7 ACCESSIBILITÉ"):]
        for fragment in ("@keyframes wall-rotation",
                         ".wall .stats-grid .card:nth-child(4)",
                         ":fullscreen .sidebar",
                         ":fullscreen .has-sidebar .main-wrap",
                         "font-variant-numeric:tabular-nums"):
            self.assertIn(fragment, bloc)


if __name__ == "__main__":
    unittest.main()
