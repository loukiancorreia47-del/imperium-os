"""Tests V8 — intro d'allumage cinématique et écrans d'entrée.

Couvre : échappement, champs/CSRF inchangés, reduced-motion,
bouton Passer + skip clavier/clic, jamais bloquant sans JS, aucun
attribut de style ni gestionnaire inline (CSP sans unsafe-inline),
nonce CSP injectable, aucune ressource externe, son jamais en
autoplay, animations transform/opacity uniquement, contrastes AAA
calculés (formule WCAG 2.x) sur les 4 thèmes.
"""
import os
import re
import sys
import unittest
from html.parser import HTMLParser

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import security, views80_intro as v8

EVIL = '"><script>alert(1)</script>'


class _Attrs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.attrs = []

    def handle_starttag(self, tag, attrs):
        self.attrs.append((tag, dict(attrs)))

    handle_startendtag = handle_starttag


def _parsed(html_text):
    parser = _Attrs()
    parser.feed(html_text)
    return parser.attrs


def _luminance(hexa):
    hexa = hexa.lstrip("#")
    canaux = [int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4)]

    def lineaire(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lineaire(c) for c in canaux)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ratio(a, b):
    l1, l2 = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


class TestIntro(unittest.TestCase):
    def test_contenu_ceremoniel(self):
        html_text = v8.intro_overlay_v8()
        for attendu in ("IMPERIUM OS", "Ordinateur Impérial 7874",
                        "Vie, peuple ensemble",
                        "Autorité impériale reconnue.",
                        "IMPERIAL IDENTITY", "NOVA CORE",
                        "Archives impériales", 'id="i8-skip"',
                        "Passer", 'class="i8-dust"'):
            self.assertIn(attendu, html_text)
        self.assertIn("En attente de fondation de l&#x27;Empire.",
                      v8.intro_overlay_v8(setup=True))

    def test_desactivable_par_preference(self):
        self.assertEqual(v8.intro_overlay_v8(enabled=False), "")
        self.assertNotIn('id="i8-intro"',
                         v8.login_page_v8("tok", intro_enabled=False))

    def test_skip_clic_et_touche(self):
        js = v8.INTRO_JS_V8
        self.assertIn("skip.addEventListener('click',finish)", js)
        self.assertIn("addEventListener('keydown'", js)
        # 8.0.1 : Tab confiné aux boutons, Échap seul ferme au
        # clavier (les flèches de lecture d'écran ne ferment plus).
        self.assertIn("e.key==='Tab'", js)
        self.assertIn("e.key==='Escape'", js)
        self.assertIn("fond.inert=true", js)
        self.assertIn("intro.addEventListener('click'", js)

    def test_duree_3_a_4_secondes(self):
        self.assertGreaterEqual(v8.INTRO_DURATION_MS, 3000)
        self.assertLessEqual(v8.INTRO_DURATION_MS, 4000)
        self.assertIn(f"setTimeout(finish,{v8.INTRO_DURATION_MS})",
                      v8.INTRO_JS_V8)

    def test_reduced_motion_instantane(self):
        # JS : suppression immédiate, sans allumage.
        self.assertIn("prefers-reduced-motion: reduce", v8.INTRO_JS_V8)
        self.assertIn("if(reduced.matches){intro.remove();return;}",
                      v8.INTRO_JS_V8)
        # CSS : ceinture-bretelles, intro masquée et animations coupées.
        self.assertIn("@media(prefers-reduced-motion:reduce)",
                      v8.CSS_INTRO_V8)
        self.assertIn(".i8-intro.i8-on{display:none!important}",
                      v8.CSS_INTRO_V8)

    def test_jamais_bloquant_sans_js(self):
        # Masquée par défaut ; seul le JS l'allume (classe i8-on).
        self.assertRegex(v8.CSS_INTRO_V8, r"\.i8-intro\{display:none\}")
        self.assertIn("intro.classList.add('i8-on')", v8.INTRO_JS_V8)
        # Le formulaire est présent dans le HTML servi, intro ou non.
        self.assertIn('name="password"', v8.login_page_v8("tok"))

    def test_son_optionnel_jamais_autoplay(self):
        html_text = v8.intro_overlay_v8()
        self.assertIn('id="i8-sound"', html_text)
        self.assertIn('aria-pressed="false"', html_text)
        js = v8.INTRO_JS_V8
        clic = js.index("soundBtn.addEventListener('click'")
        self.assertGreater(js.index("new AC()"), clic)
        self.assertNotIn(".play(", js)
        self.assertNotIn("autoplay", html_text)

    def test_particules_plafonnees(self):
        js = v8.INTRO_JS_V8
        self.assertIn("Math.min(90", js)
        self.assertIn("document.hidden", js)
        self.assertIn("cancelAnimationFrame", js)

    def test_ids_svg_uniques(self):
        # Intro + héros coexistent : aucun id dupliqué (dégradés SVG).
        for html_text in (v8.login_page_v8("t"), v8.setup_page_v8("t")):
            ids = [a["id"] for _t, a in _parsed(html_text) if "id" in a]
            self.assertEqual(len(ids), len(set(ids)), ids)

    def test_focus_rendu_au_formulaire(self):
        self.assertIn("data-i8-focus", v8.intro_overlay_v8())
        self.assertIn("#username", v8.intro_overlay_v8())


class TestEcransEntree(unittest.TestCase):
    def test_login_champs_inchanges(self):
        html_text = v8.login_page_v8("jeton-csrf")
        self.assertIn('<form method="post" action="/login">', html_text)
        self.assertIn('<input type="hidden" name="csrf" '
                      'value="jeton-csrf">', html_text)
        self.assertIn('name="username"', html_text)
        self.assertIn('name="password"', html_text)
        self.assertIn('autocomplete="current-password"', html_text)
        self.assertIn('autocomplete="username"', html_text)
        self.assertIn("Entrer dans l'Empire", html_text)
        # WebAuthn : identifiants et routes de l'écran actuel.
        self.assertIn('id="webauthn-login-btn"', html_text)
        self.assertIn('id="webauthn-login-status"', html_text)
        self.assertIn("/webauthn/login/options", html_text)
        self.assertIn("/webauthn/login'", html_text)

    def test_setup_champs_inchanges(self):
        html_text = v8.setup_page_v8("jeton-csrf")
        self.assertIn('<form method="post" action="/setup">', html_text)
        for champ in ("csrf", "username", "display_name", "password",
                      "password2"):
            self.assertIn(f'name="{champ}"', html_text)
        self.assertEqual(html_text.count('autocomplete="new-password"'), 2)
        self.assertIn("Fonder l'Empire", html_text)
        self.assertIn("12 caractères minimum", html_text)

    def test_labels_et_accessibilite(self):
        for html_text in (v8.login_page_v8("t"), v8.setup_page_v8("t")):
            attrs = _parsed(html_text)
            ids = {a["id"] for _tag, a in attrs if "id" in a}
            for tag, a in attrs:
                if tag == "label":
                    self.assertIn(a.get("for"), ids)
                if tag == "input" and a.get("type") != "hidden":
                    self.assertIn("id", a)
            self.assertIn('lang="fr"', html_text)
            self.assertIn("i8-skip-link", html_text)
        self.assertIn(":focus-visible", v8.CSS_INTRO_V8)
        self.assertIn("forced-colors", v8.CSS_INTRO_V8)

    def test_erreur_elegante_et_annoncee(self):
        html_text = v8.login_page_v8("t", error="Identifiants refusés.")
        self.assertIn('role="alert"', html_text)
        self.assertIn('aria-invalid="true"', html_text)
        self.assertIn("Identifiants refusés.", html_text)

    def test_auth_page_compatible(self):
        login = v8.auth_page_v8("Connexion", "Connexion impériale",
                                "Identifiez-vous.", "/login", "tok")
        self.assertIn('action="/login"', login)
        setup = v8.auth_page_v8("Initialisation", "Fonder l'Empire",
                                "Premier lancement.", "/setup", "tok",
                                setup=True, intro_enabled=False)
        self.assertIn('action="/setup"', setup)
        self.assertNotIn('id="i8-intro"', setup)


class TestSecuriteCSP(unittest.TestCase):
    PAGES = staticmethod(lambda: (
        v8.login_page_v8("tok", error=EVIL, username=EVIL),
        v8.setup_page_v8("tok", error=EVIL, username=EVIL,
                         display_name=EVIL),
        v8.intro_overlay_v8(),
    ))

    def test_echappement(self):
        for html_text in self.PAGES():
            self.assertNotIn("<script>alert(1)</script>", html_text)
            self.assertNotIn('value="' + EVIL, html_text)
        self.assertIn("&lt;script&gt;", v8.login_page_v8("t", error=EVIL))

    def test_aucun_style_inline_ni_gestionnaire(self):
        for html_text in self.PAGES():
            for _tag, a in _parsed(html_text):
                self.assertNotIn("style", a)
                for nom in a:
                    self.assertFalse(nom.startswith("on"), nom)
            self.assertNotIn("unsafe-inline", html_text)

    def test_aucune_ressource_externe(self):
        for html_text in self.PAGES():
            for _tag, a in _parsed(html_text):
                for cle in ("src", "href"):
                    valeur = a.get(cle, "")
                    self.assertFalse(
                        valeur.startswith(("http://", "https://", "//")),
                        valeur)
            self.assertNotIn("@import", html_text)
            self.assertNotIn("url(http", html_text)

    def test_nonce_csp_injectable_et_politique_stricte(self):
        html_text = security.apply_csp_nonce(v8.login_page_v8("tok"),
                                             "nonce-test")
        self.assertIn('<style nonce="nonce-test">', html_text)
        self.assertIn('<script nonce="nonce-test">', html_text)
        csp = security.content_security_policy(False, "nonce-test")
        self.assertNotIn("unsafe-inline", csp)
        self.assertIn("style-src-attr 'none'", csp)
        self.assertIn("script-src-attr 'none'", csp)


class TestThemesEtPerformance(unittest.TestCase):
    def test_quatre_themes_et_validation(self):
        self.assertEqual(set(v8.THEMES),
                         {"noir-or", "pourpre", "clair", "overdrive"})
        for theme in v8.THEMES:
            self.assertIn(f'data-i8-theme="{theme}"',
                          v8.login_page_v8("t", theme=theme))
            self.assertIn(f'.i8[data-i8-theme="{theme}"]', v8.CSS_INTRO_V8)
        # Thème inconnu / hostile : repli noir-or, jamais interpolé.
        html_text = v8.login_page_v8("t", theme=EVIL)
        self.assertIn('data-i8-theme="noir-or"', html_text)
        self.assertNotIn(EVIL, html_text)

    def test_contrastes_aaa_calcules(self):
        premiers = ("--i8-text", "--i8-muted", "--i8-accent",
                    "--i8-accent2", "--i8-danger", "--i8-ok")
        fonds = ("--i8-bg", "--i8-bg2", "--i8-surface", "--i8-surface2")
        for theme, variables in v8.THEME_VARS.items():
            for fg in premiers:
                for bg in fonds:
                    ratio = _ratio(variables[fg], variables[bg])
                    self.assertGreaterEqual(
                        ratio, 7.0,
                        f"{theme} {fg} sur {bg} : {ratio:.2f} < 7 (AAA)")
            for bg in ("--i8-accent", "--i8-accent2"):
                ratio = _ratio(variables["--i8-on-accent"], variables[bg])
                self.assertGreaterEqual(
                    ratio, 7.0,
                    f"{theme} on-accent sur {bg} : {ratio:.2f} < 7 (AAA)")

    def test_animations_transform_opacity_uniquement(self):
        blocs = re.findall(r"@keyframes[^{]+\{((?:[^{}]|\{[^{}]*\})*)\}",
                           v8.CSS_INTRO_V8, re.S)
        self.assertGreaterEqual(len(blocs), 10)
        for bloc in blocs:
            for propriete in re.findall(r"([a-z-]+)\s*:", bloc):
                self.assertIn(propriete, ("transform", "opacity"),
                              f"propriété animée interdite : {propriete}")


if __name__ == "__main__":
    unittest.main()
