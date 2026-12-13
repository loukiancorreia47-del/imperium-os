"""Tests design V6 — système de composants impérial (views.py uniquement).

Jetons et composants CSS60, contrastes WCAG AA calculés sur les quatre
thèmes (noir-or, pourpre, OVERDRIVE, clair), modale de confirmation
sans confirm() natif, toasts, squelettes, responsive tactile,
accessibilité (focus, mouvement réduit, couleurs forcées, impression).
Aucune base, aucun serveur : rendu direct + analyse du CSS servi.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import views


class _User:
    display_name = "Sa Majesté"
    username = "empereur"
    role = "EMPEREUR"
    theme = "noir-or"
    intro_enabled = True
    briefing_enabled = True
    crest_initials = "LC"
    crest_emblem = "couronne"
    crest_color = "#d4af37"
    totp_enabled = False
    must_change_password = False

    def can(self, permission):
        return True


USER = _User()
CSS_TOTAL = views.CSS + views.CSS25 + views.CSS50 + views.CSS55 + views.CSS60


def _blocs(selecteur):
    return re.findall(re.escape(selecteur) + r"\{([^}]*)\}", CSS_TOTAL)


def variables(theme=None):
    """Variables effectives d'un thème, dans l'ordre de cascade du <head>.

    :root, puis body{} (alias sémantiques V6), puis body.theme-*.
    Les alias var(--x) sont résolus. La dernière déclaration d'un bloc
    peut ne pas avoir de point-virgule : le parseur l'accepte.
    """
    vars_ = {}
    for bloc in _blocs(":root"):
        vars_.update(re.findall(r"(--[\w-]+):([^;}]+)", bloc))
    for bloc in re.findall(r"(?:^|\n)body\{([^}]*)\}", CSS_TOTAL):
        vars_.update(re.findall(r"(--[\w-]+):([^;}]+)", bloc))
    if theme:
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


THEMES = (None, "pourpre", "overdrive", "clair")


class ContrastesV6(unittest.TestCase):
    """WCAG AA : 4,5:1 texte, 3:1 bordures de champ et focus."""

    def test_texte_sur_fonds_principaux(self):
        textes = ["--text", "--muted", "--faint", "--gold", "--gold2",
                  "--lien", "--lien-survol", "--danger", "--ok", "--warn",
                  "--info", "--violet"]
        for theme in THEMES:
            vars_ = variables(theme)
            for texte in textes:
                for fond in ("--bg", "--panel", "--panel2"):
                    with self.subTest(theme=theme or "noir-or",
                                      texte=texte, fond=fond):
                        self.assertRegex(vars_[texte], r"^#[0-9a-fA-F]{6}$")
                        self.assertGreaterEqual(
                            ratio(vars_[texte], vars_[fond]), 4.5,
                            f"{texte} {vars_[texte]} sur {fond} {vars_[fond]}")

    def test_composants(self):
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
                with self.subTest(theme=theme or "noir-or",
                                  texte=texte, fond=fond):
                    self.assertGreaterEqual(
                        ratio(vars_[texte], vars_[fond]), 4.5,
                        f"{texte} {vars_[texte]} sur {fond} {vars_[fond]}")

    def test_non_texte_focus_et_bordures(self):
        for theme in THEMES:
            vars_ = variables(theme)
            with self.subTest(theme=theme or "noir-or"):
                self.assertGreaterEqual(
                    ratio(vars_["--champ-bord"], vars_["--champ-fond"]), 3.0)
                self.assertGreaterEqual(
                    ratio(vars_["--focus"], vars_["--bg"]), 3.0)
                self.assertGreaterEqual(
                    ratio(vars_["--focus"], vars_["--panel"]), 3.0)

    def test_regression_theme_clair(self):
        # Avant V6 : texte #171106 sur bouton brun clair (2,95:1) et
        # survol de lien #ffe9a3 quasi invisible sur fond clair.
        vars_ = variables("clair")
        self.assertEqual(vars_["--on-accent"], "#fffdf4")
        self.assertGreaterEqual(ratio(vars_["--on-accent"], vars_["--gold"]),
                                4.5)
        self.assertGreaterEqual(
            ratio(vars_["--lien-survol"], vars_["--bg"]), 4.5)
        self.assertNotEqual(vars_["--lien-survol"], "#ffe9a3")


class JetonsEtComposants(unittest.TestCase):
    def test_jetons(self):
        css = views.CSS60
        for jeton in ("--space-1", "--space-8", "--text-xs", "--text-2xl",
                      "--leading", "--radius-sm", "--radius-md",
                      "--radius-lg", "--radius-xl", "--radius-pill",
                      "--shadow-sm", "--shadow-md", "--shadow-lg",
                      "--cible:44px", "--cible-petite:44px"):
            with self.subTest(jeton=jeton):
                self.assertIn(jeton, css)

    def test_composants_et_etats(self):
        css = views.CSS60
        for selecteur in (
                ".btn.primary", ".btn.secondary", ".btn.ghost",
                ".btn.danger", ".btn.danger-solid", ".btn.small",
                ".btn.large", ".btn.block", ".btn[aria-busy=\"true\"]",
                ".field-hint", ".field-error", ".form-grid",
                ".badge.ok", ".badge.err", ".badge.warn", ".badge.info",
                ".badge.violet", ".badge.neutral", ".badge.gold",
                ".card.hoverable:hover", ".link-card:focus-visible",
                ".alert.err", ".alert.ok", ".alert.warn", ".alert.info",
                ".toast", ".toast.ok", ".toast.err", ".toast-close",
                "#confirm-modal", ".confirm-box", ".confirm-actions",
                ".skeleton", ".skeleton-card", ".skeleton-line",
                ".skeleton-title", ".skeleton-avatar",
                "thead th{position:sticky", ".table-wrap{overflow:auto",
                "td.num", ".navlink[aria-current=\"page\"]"):
            with self.subTest(selecteur=selecteur):
                self.assertIn(selecteur, css)
        for etat in (".btn:hover", ".btn:active", ".btn:disabled",
                     "input:hover", "input:focus", "input:disabled",
                     "input[aria-invalid=\"true\"]", ":focus-visible",
                     ".navlink:active", "tbody tr:hover",
                     "tbody tr:focus-within"):
            with self.subTest(etat=etat):
                self.assertIn(etat, css)

    def test_responsive_et_accessibilite_css(self):
        css = views.CSS60
        for fragment in ("@media(max-width:920px)", "@media(max-width:640px)",
                         "@media(prefers-reduced-motion:reduce)",
                         "@media(forced-colors:active)", "@media print",
                         "overflow-x:clip", "minmax(min(235px,100%),1fr)",
                         "min-height:var(--cible)",
                         "min-height:var(--cible-petite)",
                         ".skeleton::after", "animation:none!important",
                         "@page{margin:16mm}", "thead th{position:static"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, css)

    def test_aucune_ressource_externe(self):
        for nom, contenu in (("CSS60", views.CSS60),
                             ("A11Y_JS", views.A11Y_JS),
                             ("CONFIRM_HTML", views.CONFIRM_HTML)):
            with self.subTest(nom=nom):
                self.assertNotIn("http://", contenu)
                self.assertNotIn("https://", contenu)
                self.assertNotIn("@import", contenu)
                self.assertNotIn("url(", contenu)

    def test_css60_servie_en_derniere_couche(self):
        html = views.layout("Test", "<h1>Test</h1>", USER, "csrf",
                            active="/dashboard")
        self.assertIn("V6 — système de composants", html)
        self.assertLess(html.index("V5.5 : finitions"),
                        html.index("V6 — système de composants"))


class ModaleToastsSquelette(unittest.TestCase):
    def test_plus_de_confirm_natif(self):
        self.assertNotIn("window.confirm", views.A11Y_JS)
        self.assertNotIn("confirm(", views.A11Y_JS.replace(
            "remplace confirm() natif", ""))

    def test_modale_dans_layout(self):
        html = views.layout("Test", "<h1>Test</h1>", USER, "csrf",
                            active="/dashboard")
        self.assertIn('id="confirm-modal" role="alertdialog" '
                      'aria-modal="true"', html)
        self.assertIn('aria-labelledby="confirm-titre"', html)
        self.assertIn('aria-describedby="confirm-texte"', html)
        self.assertIn('id="confirm-non"', html)
        self.assertIn('id="confirm-oui"', html)
        self.assertIn('class="btn danger-solid" id="confirm-oui"', html)
        self.assertIn('class="btn secondary" id="confirm-non"', html)
        self.assertIn('<div id="toasts"></div>', html)
        # Navigation : page courante annoncée.
        self.assertIn('href="/dashboard" aria-current="page"', html)

    def test_js_modale_et_toasts(self):
        js = views.A11Y_JS
        for fragment in ("window.imperiumToast", "role",
                         "'alert':'status'", "btnNon.focus()",
                         "e.key==='Escape'", "e.key==='Tab'",
                         "form.requestSubmit", "data-confirm",
                         "aria-busy", "destructeur",
                         "Supprimer|Révoquer|Effacer|Détruire|Retirer"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, js)
        self.assertEqual(js.count("{"), js.count("}"))
        self.assertEqual(js.count("("), js.count(")"))

    def test_squelette_accessible(self):
        html = views.squelette_html(3)
        self.assertIn('class="skeleton-card" role="status"', html)
        self.assertIn('aria-label="Chargement en cours', html)
        self.assertIn('class="sr-only"', html)
        self.assertIn('aria-hidden="true"', html)
        self.assertEqual(html.count("skeleton-line"), 3)
        # Bornes : jamais 0 ni une avalanche de lignes.
        self.assertEqual(views.squelette_html(0).count("skeleton-line"), 1)
        self.assertEqual(views.squelette_html(99).count("skeleton-line"), 8)

    def test_alertes_warn_info(self):
        html = views._alert("Attention, Votre Majesté.", "warn")
        self.assertIn('class="alert warn" role="status"', html)
        html = views._alert("Information.", "info")
        self.assertIn('class="alert info" role="status"', html)
        # Type inconnu : repli erreur, jamais de classe injectée.
        html = views._alert("X", '"><script>')
        self.assertIn('class="alert err"', html)
        self.assertNotIn("<script>", html)

    def test_page_composants_rendue(self):
        corps = """
        <h1>Composants</h1>
        <p class="actions">
          <button class="btn primary" type="button">Primaire</button>
          <button class="btn secondary" type="button">Secondaire</button>
          <button class="btn ghost" type="button">Ghost</button>
          <button class="btn danger" type="button">Supprimer</button>
          <button class="btn large" type="button" disabled>Désactivé</button>
        </p>
        <span class="badge ok">OK</span><span class="badge warn">Alerte</span>
        <form method="post" action="/x">
          <label>Nom</label><input name="nom" aria-invalid="true">
          <span class="field-error">Nom requis.</span>
          <span class="field-hint">Votre nom impérial.</span>
        </form>
        <div class="table-wrap"><table><thead><tr><th>Nom</th>
        <th class="num">Valeur</th></tr></thead>
        <tbody><tr><td>7874</td><td class="num">42</td></tr></tbody>
        </table></div>
        """ + views.squelette_html(2) + views.etat_vide("Rien ici.")
        html = views.layout("Composants", corps, USER, "csrf")
        for fragment in ('class="btn primary"', 'class="btn secondary"',
                         'class="badge ok"', 'class="field-error"',
                         'class="table-wrap"', 'class="skeleton-card"',
                         'for="champ-nom-'):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, html)

    def test_syntaxe_js(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node absent : syntaxe JS non vérifiée ici")
        for nom in ("PALETTE_JS", "SHORTCUTS_JS", "CHAT_JS", "A11Y_JS",
                    "INTRO_JS", "SW_JS", "VOICE_JS", "CONTROL_JS"):
            with self.subTest(js=nom):
                with tempfile.NamedTemporaryFile(
                        "w", suffix=".js", delete=False,
                        encoding="utf-8") as f:
                    f.write(getattr(views, nom))
                    chemin = f.name
                try:
                    res = subprocess.run([node, "--check", chemin],
                                         capture_output=True, text=True,
                                         timeout=30)
                    self.assertEqual(res.returncode, 0, res.stderr)
                finally:
                    os.unlink(chemin)


if __name__ == "__main__":
    unittest.main()
