"""Pentest V8 — graphique/CSP d'abord, essentiel V7.5 ensuite.

Ordre de Sa Majesté (2026-12-13, 06 h 08) : concentration totale sur
le graphique, sécurité sans rien casser. Couverture :

1. CSP stricte sans unsafe-inline : en-tête réel, pages rendues
   (layout, V7.5, 3D), sources des vues (attributs style, handlers),
   comment CSS/JS sont servis (inline à nonce, aucune ressource
   externe) et si le design passe tel quel — oui, prouvé ici.
2. XSS graphique : JSON des scènes 3D (rupture </script>), puits DOM
   du moteur 3D (textContent, safeHref), thème CSS personnalisé,
   blason SVG, href javascript:/data:/antislash.
3. DÉFAUTS CONFIRMÉS (tests étiquetés ``test_defaut_*``, assertions
   sur le comportement actuel, à inverser après correctif) :
   D1 nonce CSP injecté dans toute balise script/style, y compris
      injectée — la CSP ne rattrape aucun oubli d'échappement ;
   D2 href non filtrés (views75 notifications, dispatch V7.5,
      _safe_link views30/views65 : javascript:/data:/\\/evil) ;
   D3 journal des changements forgeable par un AGENT ;
   D4 délégation survivant à la rétrogradation du délégant ;
   D5 notifications différées visibles avant livraison.
4. Helpers hardening80 (correctifs prêts à brancher) + fuzzing
   borné déterministe des entrées critiques.

Base temporaire hors data/, nettoyée après chaque test, aucun réseau.
"""
import itertools
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import (empire55, empire65, empire75, views, views25,
                        views30, views3d, views50, views55, views60,
                        views65, views70, views75, views_security)
from imperium_os.db import Database
from imperium_os.hardening80 import (
    CSP_NONCE_PLACEHOLDER, Hardening80Error, apply_csp_nonce_strict,
    audit_html_csp, csp_header80, css_color80,
    css_theme_declarations80, html_is_csp_clean, redact_secrets80,
    safe_href80, safe_json_script, strict_int80)
from imperium_os.identity import IdentityService
from imperium_os.security import apply_csp_nonce, content_security_policy

XSS = '</script><script>alert("x")</script><img src=x onerror=alert(1)>'
SRC = Path(__file__).parent.parent / "src" / "imperium_os"
VUES = ("views", "views25", "views30", "views50", "views55", "views60",
        "views65", "views70", "views75", "views3d", "views_security")


class _User:
    id = 2
    role = "AGENT"
    display_name = "Agent Un"
    username = "agent1"
    theme = "noir-or"
    briefing_enabled = False
    is_active = True

    def can(self, permission):
        return True


USER = _User()


def _prefs():
    matrix = {c: {ch: True for ch in empire75.NOTIF_CHANNELS}
              for c in empire75.NOTIF_CATEGORIES}
    return {"matrix": matrix,
            "settings": {"quiet_start": "", "quiet_end": "",
                         "utc_offset_minutes": 0, "digest_hour": 8}}


class TestCspStricteSansUnsafeInline(unittest.TestCase):
    """Le design passe sans unsafe-inline : c'est déjà le cas V7.5."""

    def test_entete_csp_aucun_unsafe(self):
        for csp in (content_security_policy(False, nonce="abc123"),
                    content_security_policy(True, nonce="abc123"),
                    csp_header80("a" * 24), csp_header80("a" * 24, True),
                    csp_header80(None)):
            self.assertNotIn("unsafe-inline", csp)
            self.assertNotIn("unsafe-eval", csp)
            self.assertIn("default-src 'none'", csp)
            self.assertIn("script-src-attr 'none'", csp)
            self.assertIn("style-src-attr 'none'", csp)
            self.assertIn("object-src 'none'", csp)
            self.assertIn("frame-ancestors 'none'", csp)
        csp = content_security_policy(False, nonce="abc123")
        self.assertIn("script-src 'nonce-abc123' 'strict-dynamic'", csp)
        self.assertIn("style-src-elem 'nonce-abc123'", csp)
        self.assertIn("script-src 'none'", content_security_policy(False))

    def test_css_js_servis_inline_aucune_ressource_externe(self):
        # Pas de fichiers statiques CSS/JS : tout est inline dans le
        # layout (nonce par réponse), favicon data:, manifest/sw.js
        # same-origin. Aucun @import/url()/police web dans les CSS.
        page = views.layout("Titre", "<p>corps</p>", user=USER, csrf="c",
                            theme_css="--bg:#000000;--text:#ffffff")
        report = audit_html_csp(page)
        self.assertEqual(report["inline_style_attrs"], [])
        self.assertEqual(report["event_handler_attrs"], [])
        self.assertEqual(report["unsafe_hrefs"], [])
        self.assertEqual(report["external_resources"], [])
        # V8 (D1) : CSS/JS inline à marqueur serveur uniquement.
        self.assertIn('<style nonce="__IMPERIUM_CSP_NONCE__">', page)
        self.assertIn('<script nonce="__IMPERIUM_CSP_NONCE__">', page)
        self.assertNotIn("http://", page.replace(
            "http://www.w3.org/2000/svg", ""))
        self.assertNotIn("https://", page)
        for nom in VUES:
            source = (SRC / f"{nom}.py").read_text(encoding="utf-8")
            self.assertNotIn("@import", source, nom)
            self.assertNotIn("@font-face", source, nom)
            self.assertNotIn("url(http", source, nom)

    def test_sources_vues_sans_style_ni_handler_inline(self):
        # Étend le scan V7.5 (test_v75_csp_mural) à views75/views3d,
        # absentes de sa liste : aucun attribut style=, aucun on*=.
        for nom in VUES:
            source = (SRC / f"{nom}.py").read_text(encoding="utf-8")
            for marker in (" style=", "\tstyle=", "'style=", '"style='):
                self.assertNotIn(marker, source, f"{nom}:{marker}")
            self.assertIsNone(
                re.search(r"\son(click|load|error|submit|change|input)"
                          r"\s*=\s*[\"']", source), nom)

    def test_pages_graphiques_rendues_propres_csp(self):
        pages = {
            "layout": views.layout(XSS, f"<p>{views.esc(XSS)}</p>",
                                   user=USER, csrf="c"),
            "hub75": views75.hub_page(USER, "c", {
                "unread": 0, "pending_digest": 0,
                "signatures_waiting": 0, "circuits_open": 0,
                "delegations_received": 0, "delegations_given": 0,
                "templates_mine": 0, "changes_today": 0}),
            "hub3d": views3d.hub_page(USER, "c", {}),
            "presentation": views65.presentation_page(
                {"title": XSS, "subtitle": XSS,
                 "sections": [{"title": XSS, "lines": [XSS]}]}),
        }
        for nom, page in pages.items():
            with self.subTest(page=nom):
                self.assertTrue(html_is_csp_clean(page), nom)
                self.assertNotIn("<script>alert", page)
                self.assertNotIn("<img src=x onerror", page)

    def test_defaut_d1_nonce_injecte_dans_tout_script(self):
        # D1 CORRIGÉ (V8) : seul le marqueur serveur reçoit le nonce ;
        # une balise injectée (oubli d'esc()) reste sans nonce et la
        # CSP la bloque.
        out = apply_csp_nonce(
            f"<p>ok</p>{XSS}<style>body{{display:none}}</style>"
            '<script nonce="__IMPERIUM_CSP_NONCE__">var ok=1;</script>',
            "NONCEV8")
        self.assertIn('<script>alert("x")</script>', out)
        self.assertNotIn('<script nonce="NONCEV8">alert', out)
        self.assertIn("<style>body{display:none}</style>", out)
        self.assertIn('<script nonce="NONCEV8">var ok=1;</script>', out)
        # Le contenu correctement échappé n'est pas touché (sain).
        out = apply_csp_nonce(views.esc(XSS), "NONCEV8")
        self.assertNotIn('nonce="NONCEV8"', out)

    def test_correctif_nonce_strict_marqueur_uniquement(self):
        page = (f'<script nonce="{CSP_NONCE_PLACEHOLDER}">var a=1;</script>'
                f"<style nonce='{CSP_NONCE_PLACEHOLDER}'>p{{}}</style>"
                f"{XSS}")
        out, count = apply_csp_nonce_strict(page, "a" * 24)
        self.assertEqual(count, 2)
        self.assertIn(f'<script nonce="{"a" * 24}">var a=1;</script>', out)
        # Le script injecté reste sans nonce : bloqué par la CSP.
        self.assertIn('<script>alert("x")</script>', out)
        self.assertNotIn(CSP_NONCE_PLACEHOLDER, out)
        for mauvais in ("", "court", 'x" onclick="y', None, 42):
            with self.assertRaises(Hardening80Error):
                apply_csp_nonce_strict(page, mauvais)

    def test_audit_csp_detecte_violations(self):
        sale = ('<p style="color:red" onclick="x()">a</p>'
                '<a href="javascript:alert(1)">b</a>'
                '<a href="/\\evil.example">c</a>'
                '<script src="https://evil.example/x.js"></script>'
                '<script>alert(1)</script>')
        report = audit_html_csp(sale)
        self.assertEqual(len(report["inline_style_attrs"]), 1)
        self.assertEqual(report["event_handler_attrs"],
                         [("p", "onclick")])
        self.assertEqual(len(report["unsafe_hrefs"]), 2)
        self.assertEqual(len(report["external_resources"]), 1)
        self.assertEqual(len(report["unnonced_script_style"]), 2)
        self.assertFalse(html_is_csp_clean(sale))
        # Échappé = propre (pas de faux positif).
        self.assertTrue(html_is_csp_clean(views.esc(sale)))


class TestXssGraphique(unittest.TestCase):

    def test_json_3d_aucune_rupture_script(self):
        data = {"markers": [{
            "id": "x", "label": XSS + "\u2028\u2029&<>",
            "detail": XSS, "status": "s", "href": "javascript:alert(1)",
            "x": 0, "y": 0, "z": 0, "kind": "territoire"}], "perf": {}}
        page = views3d.globe_page(USER, "c", data)
        self.assertNotIn("</script><script>alert", page)
        self.assertNotIn("<img src=x onerror", page)
        # Le href dangereux n'apparaît que dans le JSON (jamais en
        # attribut) ; le JS le filtre par safeHref, la liste texte
        # par safe_internal_href.
        self.assertNotIn('href="javascript:', page)
        bloc = re.search(
            r'<script nonce="__IMPERIUM_CSP_NONCE__" '
            r'type="application/json" data-v3d-data>(.*?)</script>',
            page, re.S).group(1)
        self.assertNotIn("<", bloc)
        relu = json.loads(bloc)
        self.assertEqual(relu["markers"][0]["label"],
                         XSS + "\u2028\u2029&<>")

    def test_puits_dom_moteur_3d(self):
        source = (SRC / "views3d.py").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", source)
        self.assertNotIn("insertAdjacentHTML", source)
        self.assertNotIn("document.write", source)
        self.assertIn("textContent", source)
        self.assertIn("function safeHref", source)
        self.assertIn("JSON.parse", source)

    def test_safe_json_script_bornes(self):
        self.assertEqual(json.loads(safe_json_script({"a": "</script>"})),
                         {"a": "</script>"})
        self.assertNotIn("<", safe_json_script({"a": "<b>&\u2028"}))
        with self.assertRaises(Hardening80Error):
            safe_json_script({"a": float("nan")})
        with self.assertRaises(Hardening80Error):
            safe_json_script({"a": object()})
        with self.assertRaises(Hardening80Error):
            safe_json_script({"a": "x" * 300000})

    def test_theme_css_injection_refusee(self):
        hostile = ("--bg:#000000} </style><script>alert(1)</script>"
                   ";--text:#ffffff;--x:expression(alert(1))"
                   ";background:red;--y:url(javascript:alert(1))"
                   ";--z:rgba(999,999,999,1)")
        rendu = views.theme_style_element(hostile)
        self.assertNotIn("<script>", rendu)
        self.assertNotIn("expression", rendu)
        self.assertNotIn("url(", rendu)
        # Mineur CORRIGÉ (V8) : rgba hors plage refusé aussi par
        # views.theme_style_element (validation en valeur).
        self.assertNotIn("rgba(999,999,999,1)", rendu)
        self.assertIn("--text:#ffffff", rendu)
        decls = css_theme_declarations80(hostile)
        # La déclaration polluée par } </style> est abandonnée entière.
        self.assertNotIn("--bg:#000000", decls)
        self.assertIn("--text:#ffffff", decls)
        self.assertEqual(
            css_theme_declarations80("--bg:#000000;--text:#ffffff"),
            ["--bg:#000000", "--text:#ffffff"])
        self.assertFalse(any("999" in d or "url(" in d or "expression" in d
                             for d in decls))
        self.assertEqual(css_color80("rgba(212,175,55,.25)"),
                         "rgba(212,175,55,.25)")
        self.assertIsNone(css_color80("rgba(256,0,0,1)"))
        self.assertIsNone(css_color80("red"))
        self.assertEqual(
            css_theme_declarations80("--bg:#000000;--autre:#ffffff",
                                     allowed_vars={"--bg"}),
            ["--bg:#000000"])

    def test_blason_svg_valide(self):
        svg = views.crest_custom(
            initials='"><script>alert(1)</script>', emblem="inconnu",
            color='red" onclick="alert(1)', css_class='x" onclick="y')
        self.assertNotIn("<script>", svg)
        self.assertNotIn('onclick="alert', svg)
        self.assertIn("#d4af37", svg)  # couleur de repli

    def test_defaut_d2_href_notifications_non_filtres(self):
        # D2 CORRIGÉ (V8) : views75 filtre le lien par safe_href80 ;
        # javascript:/data:/\\/evil ne sont plus émis en href.
        for lien in ("javascript:alert(1)", "data:text/html,x",
                     "/\\evil.example/x"):
            page = views75.notifications_page(USER, "c", {
                "items": [{"source": "v75", "id": 1,
                           "category": "general", "title": "t",
                           "body": "b", "link": lien,
                           "status": "envoyee", "unread": True,
                           "deliver_at": "",
                           "created_at": "2026-01-01"}],
                "unread": 1, "pending_digest": 0}, _prefs())
            self.assertNotIn(f'href="{lien}"', page, lien)
            self.assertIsNone(safe_href80(lien), lien)
        # Même famille corrigée : _safe_link views30/views65 refuse
        # /\evil (protocole-relatif pour le navigateur).
        self.assertEqual(views30._safe_link("/\\evil.example/x"), "")
        self.assertEqual(views65._safe_link("/\\evil.example/x"),
                         "/v65")

    def test_safe_href80_corpus(self):
        for mauvais in ("javascript:alert(1)", "JaVaScRiPt:alert(1)",
                        " java\tscript:alert(1)", "data:text/html,x",
                        "vbscript:x", "//evil.example", "/\\evil.example",
                        "\\\\evil.example", "/ok\\evil", "https://evil.example",
                        "/ok\" onclick=\"x", "/ok x", "", None, 42,
                        "/\x01evil", "relative/path", "#frag"):
            self.assertIsNone(safe_href80(mauvais), repr(mauvais))
        for bon in ("/v75/notifications", "/3d/globe",
                    "/v70/recherche?q=empire&statut=VALID%C3%89",
                    "/archives/12#detail"):
            self.assertEqual(safe_href80(bon), bon)
        self.assertEqual(
            safe_href80("https://example.fr/x",
                        allow_external_https=True),
            "https://example.fr/x")
        self.assertIsNone(safe_href80(
            "https://user:pass@example.fr/", allow_external_https=True))
        self.assertIsNone(safe_href80(
            "http://example.fr/", allow_external_https=True))

    def test_fuzz_borne_href_et_css(self):
        # Fuzzing déterministe borné : aucune sortie dangereuse.
        morceaux = ["/", "\\", "javascript:", "data:", "a", ".", "?",
                    "#", '"', "'", "<", ">", " ", "\t", "evil", "="]
        for combo in itertools.product(morceaux, repeat=3):
            candidat = "".join(combo)
            sortie = safe_href80(candidat)
            if sortie is not None:
                self.assertTrue(sortie.startswith("/"), candidat)
                self.assertNotIn("\\", sortie)
                self.assertNotIn(":", sortie.split("?")[0])
        for valeur in ("#000000", "#GGGGGG", "rgba(0,0,0,2)",
                       "rgba(-1,0,0,1)", "url(x)", "expression(x)",
                       "var(--bg)", "var(x)", "#000"):
            decls = css_theme_declarations80(f"--bg:{valeur}")
            for decl in decls:
                self.assertNotIn("url(", decl)
                self.assertNotIn("expression", decl)


class TestEssentielV75(unittest.TestCase):
    """Défauts essentiels hors graphique, base temporaire hors data/."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="imperium-v8-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = Database(os.path.join(self.tmp, "t.db"))
        empire55.ensure_schema(self.db)
        empire65.ensure_schema(self.db)
        identity = IdentityService(self.db)
        self.empereur = identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-empereur-123")
        self.agent = identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.admin = identity.create_account(
            self.empereur, "admin1", "Admin Un",
            "motdepasse-admin-123", "ADMINISTRATEUR")
        self.v75 = empire75.V75Service(self.db)

    def test_defaut_d3_journal_forgeable_par_agent(self):
        # D3 CORRIGÉ (V8) : record_change exige changelog.write
        # (EMPEREUR/ADMINISTRATEUR) ; un AGENT ne peut plus forger
        # une entrée, l'ADMINISTRATEUR le peut toujours.
        with self.assertRaises(empire75.V75Error):
            with self.db.transaction() as conn:
                empire75.record_change(
                    conn, self.agent, "document", "999",
                    "suppression", ["titre", "texte"])
        with self.db.transaction() as conn:
            empire75.record_change(conn, self.admin, "document", "999",
                                   "modification", ["titre"])
            historique = empire75.object_history(
                conn, self.empereur, "document", "999")
        self.assertEqual(len(historique), 1)
        self.assertEqual(historique[0]["actor_username"], "admin1")

    def test_defaut_d4_delegation_survit_retrogradation(self):
        # D4 CORRIGÉ (V8) : active_delegations_for revérifie que le
        # délégant détient encore la permission par son rôle actuel ;
        # la rétrogradation éteint la délégation.
        with self.db.transaction() as conn:
            empire75.create_delegation(
                conn, self.admin, self.agent.id, "templates.manage", 24)
            self.assertTrue(empire75.can_effective(
                conn, self.agent, "templates.manage"))
            conn.execute("UPDATE users SET role = 'AGENT' WHERE id = ?",
                         (self.admin.id,))
            self.assertFalse(empire75.can_effective(
                conn, self.agent, "templates.manage"))

    def test_defaut_d5_notif_differee_visible_avant_heure(self):
        # D5 CORRIGÉ (V8) : les différées (heures calmes) ne sont ni
        # listées ni exposées avant livraison ; seul leur nombre
        # est connu (deferred_pending, sans contenu).
        with self.db.transaction() as conn:
            empire75.set_quiet_hours(conn, self.agent, "00:00", "23:59",
                                     0, 8)
            empire75.dispatch_notification(
                conn, self.agent.id, "general", "Titre différé",
                "Corps différé", "/v75")
            centre = empire75.list_notifications(conn, self.agent)
        titres = [i["title"] for i in centre["items"]]
        self.assertNotIn("Titre différé", titres)
        self.assertEqual(centre["deferred_pending"], 1)
        self.assertEqual(centre["unread"], 0)

    def test_delegation_garde_fous_sains(self):
        with self.db.transaction() as conn:
            for permission in ("vault.manage", "delegations.create",
                               "archives.confidential", "official.manage"):
                with self.assertRaises(empire75.V75Error):
                    empire75.create_delegation(
                        conn, self.empereur, self.agent.id, permission, 24)
            # Aucune chaîne : l'AGENT ne délègue pas ce qu'il n'a pas,
            # et personne ne délègue vers l'EMPEREUR.
            with self.assertRaises(empire75.V75Error):
                empire75.create_delegation(
                    conn, self.agent, self.admin.id,
                    "templates.manage", 24)
            with self.assertRaises(empire75.V75Error):
                empire75.create_delegation(
                    conn, self.admin, self.empereur.id,
                    "templates.manage", 24)
            for heures in (0, 721, -1, "abc"):
                with self.assertRaises(empire75.V75Error):
                    empire75.create_delegation(
                        conn, self.admin, self.agent.id,
                        "templates.manage", heures)

    def test_modele_prive_inaccessible_agent(self):
        with self.db.transaction() as conn:
            modele = empire75.create_template(
                conn, self.admin, "document", "Secret", "Corps {{nom}}",
                "privé")
            with self.assertRaises(empire75.V75Error):
                empire75.get_template(conn, self.agent, modele["id"])
            with self.assertRaises(empire75.V75Error):
                empire75.preview_template(
                    conn, self.agent, modele["id"], {"nom": "x"})

    def test_dispatch_lien_antislash_stocke(self):
        # D2 CORRIGÉ (V8), volet base : le lien antislash est
        # neutralisé au stockage par safe_href80 (stocké vide).
        with self.db.transaction() as conn:
            resultat = empire75.dispatch_notification(
                conn, self.agent.id, "general", "T", "B",
                "/\\evil.example/x")
            lien = conn.execute(
                "SELECT link FROM v75_notifications WHERE id = ?",
                (resultat["notification_id"],)).fetchone()[0]
        self.assertEqual(lien, "")


class TestHelpersV8(unittest.TestCase):

    def test_strict_int80(self):
        self.assertEqual(strict_int80("24", 1, 720), 24)
        self.assertEqual(strict_int80(24, 1, 720), 24)
        for mauvais in (True, False, 1.9, 24.0, "24h", " 24x", "",
                        None, "9" * 11, 0, 721):
            with self.assertRaises(Hardening80Error, msg=repr(mauvais)):
                strict_int80(mauvais, 1, 720)

    def test_redact_secrets80(self):
        texte = ("password=hunter2 token: abc123 Bearer abcdefghij.klm "
                 "enc:v1:QUJDREVGR0hJSg api_key=xyz "
                 "evenement=v75.modele.cree modele=3")
        propre = redact_secrets80(texte)
        for secret in ("hunter2", "abc123", "abcdefghij",
                       "QUJDREVGR0hJSg", "xyz"):
            self.assertNotIn(secret, propre)
        self.assertIn("v75.modele.cree", propre)
        self.assertEqual(redact_secrets80(propre), propre)  # idempotent


if __name__ == "__main__":
    unittest.main()
