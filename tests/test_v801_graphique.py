"""Tests de régression V8.0.1 — boucle graphique du garde-fou 07 h 10.

Chaque test verrouille un défaut réel trouvé par l'audit adversarial
du 2026-12-13 (graphisme, accessibilité, sécurité/robustesse).
Rendu direct, aucune base sauf le comptage délégations (base
temporaire), aucun PBKDF2.
"""
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import empire55, hardening80, views, views80_admin
from imperium_os import views80_art as art
from imperium_os import views80_core as core_views
from imperium_os import views80_design as d
from imperium_os import views80_intro as intro


class Intro801(unittest.TestCase):
    def test_petites_hauteurs_non_clippees(self):
        self.assertIn("@media(max-height:780px)", intro.CSS_INTRO_V8)
        self.assertIn("overflow-y:auto", intro.CSS_INTRO_V8)

    def test_autofocus_pas_sous_overlay(self):
        self.assertNotIn("autofocus", intro.login_page_v8(csrf="x"))
        self.assertNotIn("autofocus", intro.setup_page_v8(csrf="x"))
        self.assertIn("autofocus",
                      intro.login_page_v8(csrf="x", intro_enabled=False))

    def test_tab_confine_echap_inert(self):
        js = intro.INTRO_JS_V8
        self.assertIn("e.key==='Tab'", js)
        self.assertIn("e.key==='Escape'", js)
        self.assertIn("fond.inert=true", js)
        self.assertIn("removeEventListener('resize'", js)
        self.assertIn("soundBtn.disabled=true", js)

    def test_action_formulaire_interne_stricte(self):
        page = intro.login_page_v8(csrf="x", action="javascript:alert(1)")
        self.assertNotIn("javascript:", page)
        self.assertIn('action="/login"', page)
        self.assertIn('action="/setup"',
                      intro.setup_page_v8(csrf="x", action="//evil.example"))

    def test_theme_et_uid_malformes(self):
        self.assertIn("IMPERIUM OS", intro.login_page_v8(csrf="x", theme=[]))
        self.assertIn("svg", intro.crest_svg_v8(uid=None))

    def test_erreur_invalide_les_deux_champs(self):
        page = intro.login_page_v8(csrf="x", error="Refusé")
        self.assertGreaterEqual(page.count('aria-invalid="true"'), 2)

    def test_totp_v8_continuite(self):
        page = intro.totp_page_v8(csrf="x", error="Code invalide")
        self.assertIn('action="/login/totp"', page)
        self.assertIn('autocomplete="one-time-code"', page)
        self.assertIn("i8-card", page)
        self.assertIn('name="code"', page)


class Design801(unittest.TestCase):
    def test_themes_saisonniers_aaa(self):
        for theme in ("solstice", "anniversaire"):
            self.assertIn(f"body.theme-{theme}", d.CSS80)
            tokens = d.THEME_TOKENS[theme]
            for fg in ("text", "muted", "faint", "gold", "gold2"):
                for bg in ("bg", "bg2", "panel", "panel2"):
                    self.assertGreaterEqual(
                        d.contrast_ratio(tokens[fg], tokens[bg]), 7.0,
                        f"{theme} {fg}/{bg}")

    def test_css_non_duplique_dans_les_pages(self):
        for page in (d.design_hub_page(None, ""),
                     d.throne_scene_page(None, "", {}),
                     d.timeline_scene_page(None, "", [])):
            self.assertNotIn("<style", page)

    def test_scene_h1_role_et_tactile(self):
        page = d.throne_scene_page(None, "", {"Audit": 1})
        self.assertEqual(page.count("<h1"), 1)
        self.assertIn('role="application"', page)
        self.assertIn("touch-action:pan-y", d.CSS80)
        self.assertIn("Ctrl+molette", page)
        self.assertIn("pinch", d._JS80)
        self.assertIn("if (!ev.ctrlKey)", d._JS80)
        self.assertIn("canvas.width !== w", d._JS80)
        self.assertIn("labelCount", d._JS80)
        self.assertIn('aria-current', d._JS80)

    def test_tableau_region_focalisable(self):
        table = d.table80("Cap", ["A"], [["1"]])
        self.assertIn('tabindex="0" role="region"', table)
        self.assertIn('aria-label="Cap"', table)

    def test_jauge_transform_pas_width(self):
        self.assertNotIn("transition:width", d.CSS80)
        self.assertIn("v80-sx-72", d.gauge80("x", 72))

    def test_graphique_scrollable_et_ids_uniques(self):
        self.assertIn("min-width:540px", d.CSS80)
        a = d.chart_bars("A", [("x", 1)])
        b = d.chart_bars("B", [("y", 2)])
        self.assertNotEqual(re.findall(r'id="([^"]+)-t"', a),
                            re.findall(r'id="([^"]+)-t"', b))
        self.assertIn('role="region"', a)

    def test_demo_sans_live_region(self):
        hub = d.design_hub_page(None, "")
        self.assertNotIn('role="status"', hub)
        self.assertIn('role="status"', d.toast80("t", "x"))
        self.assertNotIn('role="status"', d.toast80("t", "x", demo=True))

    def test_regne_150_non_force(self):
        data = d.timeline_data(
            [{"number": 150, "label": "", "status": "À VÉRIFIER"},
             {"number": 16, "label": "x", "status": "VALIDATION REFUSÉE"}])
        self.assertEqual(data["counts"]["VALIDÉ"], 0)

    def test_robustesse_composants(self):
        self.assertIn("svg", d.chart_donut("x", [("a", 1e308),
                                                 ("b", 1e308)]))
        self.assertEqual(d.throne_data(123)["scene"], "trone")
        net = d.network_data(departments=123, guardians="Archives")
        self.assertEqual(net["scene"], "reseau")
        self.assertIn("/v80", d.tabs80([("only",), ("ok", "/v80")]))
        self.assertIn("aria-current", d.steps80(["a"], current="1"))
        self.assertIn("card", d.stat_card("x", "1", delay=float("inf")))
        self.assertEqual(d.timeline_data(total=float("inf"))["counts"]
                         ["total"], 150)

    def test_serie_generateur_bornee(self):
        consumed = []

        def gen():
            n = 0
            while True:
                n += 1
                consumed.append(n)
                yield (str(n), n)
        self.assertEqual(len(d._clean_series(gen(), limit=5)), 5)
        self.assertLessEqual(len(consumed), 6)

    def test_theme_personnalise_pilote_v80(self):
        css = empire55.theme_css_global({
            "custom": True, "background": "#ffffff",
            "surface": "#f0f0f0", "text_color": "#111111",
            "accent": "#ffff00"})
        self.assertIn("--v80-panel:#f0f0f0", css)
        # Accent jaune illisible sur clair : repli texte.
        self.assertIn("--v80-gold:#111111", css)


class AdminCore801(unittest.TestCase):
    def test_tableaux_region_caption_scope(self):
        for table in (views80_admin._table(["A"], [["1"]], ""),
                      core_views._table(["A"], [["1"]], "")):
            self.assertIn('tabindex="0" role="region"', table)
            self.assertIn("<caption>", table)
            self.assertIn('<th scope="col">', table)

    def test_sousnav_structuree(self):
        head = views80_admin._head("Statut interne", "x")
        self.assertIn('<nav class="v80-sousnav"', head)
        self.assertIn('aria-current="page"', head)
        self.assertIn(".v80-sousnav-lien{min-height:44px", d.CSS80)

    def test_robustesse_admin_core(self):
        self.assertEqual(views80_admin._bytes("abc"), "0 o")
        self.assertIn("progressbar",
                      views80_admin._gauge(float("inf"), "x"))
        spark = views80_admin.sparkline_svg([1, float("inf"),
                                             float("nan")], "x")
        self.assertNotIn("nan", spark)
        self.assertNotIn("inf", spark)
        self.assertIn("svg", core_views.bar_chart_svg(None))
        self.assertIn("svg", core_views.bar_chart_svg(
            {"labels": ["x"],
             "datasets": [{"label": "s", "data": ["x"]}]},
            width=float("inf")))


class Securite801(unittest.TestCase):
    def test_art_href_protocole_relatif_refuse(self):
        self.assertNotIn("evil", art.empty_state(
            action=("//evil.example/phish", "Ouvrir")))
        self.assertNotIn("evil", art.empty_state(
            action=("/\\evil.example/phish", "Ouvrir")))
        self.assertIn('href="/v80"',
                      art.empty_state(action=("/v80", "Ouvrir")))
        self.assertIn("art-empty", art.empty_state(action="x"))

    def test_redact_secrets_complet(self):
        for texte, secret in (
                ('{"password": "hunter2secret"}', "hunter2secret"),
                ("Authorization: Basic dXNlcjpwYXNzd29yZA==",
                 "dXNlcjpwYXNzd29yZA=="),
                ("password = correct horse battery staple", "horse")):
            self.assertNotIn(secret, hardening80.redact_secrets80(texte))
        propre = hardening80.redact_secrets80(
            "password=abc evenement=v75.modele.cree modele=3")
        self.assertIn("v75.modele.cree", propre)

    def test_nonce_saut_de_ligne_refuse(self):
        with self.assertRaises(hardening80.Hardening80Error):
            hardening80.csp_header80("A" * 16 + "\n")

    def test_json_surrogates_encodables(self):
        self.assertEqual(hardening80.safe_json_script("\ud800"),
                         '"\\ud800"')
        d.safe_json80("\ud800").encode("utf-8")

    def test_audit_csp_srcset_meta_refresh(self):
        self.assertFalse(hardening80.html_is_csp_clean(
            '<img srcset="https://evil.example/x.png">'
            '<meta http-equiv="refresh" '
            'content="0;url=https://evil.example">'))

    def test_revoke_id_borne(self):
        from imperium_os import web80
        self.assertIsNone(web80._REVOKE_RE.match(
            "/v80/delegations/" + "9" * 5000 + "/revoquer"))
        self.assertIsNotNone(web80._REVOKE_RE.match(
            "/v80/delegations/12/revoquer"))


class Shell801(unittest.TestCase):
    def test_cibles_44_et_toasts_persistants_au_focus(self):
        self.assertNotIn("--cible-petite:40px", views.CSS60)
        self.assertIn("toast.contains(document.activeElement)",
                      views.A11Y_JS if hasattr(views, "A11Y_JS")
                      else open(views.__file__).read())

    def test_color_scheme_et_prefers_contrast(self):
        self.assertIn("color-scheme:dark", d.CSS80)
        self.assertIn("body.theme-clair{color-scheme:light}", d.CSS80)
        self.assertIn("@media(prefers-contrast:more)", d.CSS80)
        self.assertIn("scroll-margin-top:88px", d.CSS80)


class DelegationsCount801(unittest.TestCase):
    def test_comptage_au_dela_de_200(self):
        from imperium_os import empire80_core as core
        from imperium_os.db import Database
        from imperium_os.identity import IdentityService
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(os.path.join(tmp, "t.sqlite3"))
            identity = IdentityService(db)
            emperor = identity.create_emperor(
                "empereur", "Empereur", "phrase-de-passe-tres-longue")
            with db.transaction() as conn:
                core.ensure_schema(conn)
                for _ in range(205):
                    conn.execute(
                        "INSERT INTO v80_delegations (grantor_id,"
                        " grantee_id, permissions_json, reason,"
                        " starts_at, expires_at, created_at, revoked_at,"
                        " revoked_by) VALUES (?, ?, '[\"v80.view\"]', '',"
                        " '2020-01-01T00:00:00+00:00',"
                        " '2999-01-01T00:00:00+00:00',"
                        " '2020-01-01T00:00:00+00:00', '', NULL)",
                        (emperor.id, emperor.id))
                data = core.dashboard_chart_data(conn, emperor, days=7)
            total = sum(data["delegations_by_state"]["datasets"][0]["data"])
            self.assertEqual(total, 205)


if __name__ == "__main__":
    unittest.main()
