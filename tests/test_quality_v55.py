"""Tests qualité V5.5 « Sans relâche » — domaine vues uniquement.

Palette Ctrl+K en dialogue modal accessible, labels for/id côté
serveur, contrastes WCAG AA des variables principales, raccourcis
clavier documentés, pagination réutilisable, états vides illustrés,
messages d'erreur exemplaires. Aucune base, aucun serveur : rendu
direct des vues.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import views, views25, views30, views50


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


def page(body):
    return views.layout("Test", body, USER, "csrf-test")


def sans_scripts(html):
    return re.sub(r"<script\b.*?</script>|<style\b.*?</style>", "",
                  html, flags=re.IGNORECASE | re.DOTALL)


def problemes_labels(html):
    """Labels sans for, ids dupliqués, champs sans nom accessible."""
    clean = sans_scripts(html)
    problemes = []
    for attrs in re.findall(r"<label\b([^>]*)>", clean):
        if "for=" not in attrs:
            problemes.append(f"label sans for : {attrs.strip()}")
    ids = re.findall(r'\bid="([^"]+)"', clean)
    for ident in sorted(set(ids)):
        if ids.count(ident) > 1:
            problemes.append(f"id dupliqué : {ident}")
    cibles = set(re.findall(r'<label\b[^>]*\bfor="([^"]+)"', clean))
    for _tag, attrs in re.findall(r"<(input|select|textarea)\b([^>]*)>",
                                  clean):
        if 'type="hidden"' in attrs or "aria-label=" in attrs:
            continue
        m = re.search(r'\bid="([^"]+)"', attrs)
        if m and m.group(1) in cibles:
            continue
        problemes.append(f"champ sans nom accessible : {attrs.strip()[:70]}")
    return problemes


class PaletteModale(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = page("<h1>Test</h1>")

    def test_dialogue_modal_accessible(self):
        self.assertIn('id="palette" role="dialog" aria-modal="true"',
                      self.html)
        self.assertIn('aria-labelledby="palette-title"', self.html)
        self.assertIn('id="palette-title"', self.html)
        # Fermée au départ, bouton d'ouverture annoncé comme dialogue.
        self.assertRegex(self.html, r'id="palette"[^>]*\bhidden\b')
        self.assertIn('id="palette-open" aria-haspopup="dialog" '
                      'aria-controls="palette" aria-expanded="false"',
                      self.html)

    def test_combobox_listbox_activedescendant(self):
        self.assertIn('role="combobox"', self.html)
        self.assertIn('aria-controls="palette-results"', self.html)
        self.assertIn('aria-activedescendant=""', self.html)
        self.assertIn('id="palette-results" role="listbox"', self.html)
        self.assertIn("setAttribute('aria-activedescendant',"
                      "'palette-opt-'+sel)", views.PALETTE_JS)
        self.assertIn("setAttribute('role','option')", views.PALETTE_JS)
        self.assertIn("setAttribute('aria-selected'", views.PALETTE_JS)

    def test_annonce_lecteur_ecran(self):
        self.assertIn('id="palette-status" role="status"', self.html)
        self.assertIn('aria-live="polite"', self.html)
        self.assertIn("status.textContent", views.PALETTE_JS)

    def test_piege_focus_echap_restauration(self):
        js = views.PALETTE_JS
        self.assertIn("lastFocused=document.activeElement", js)
        self.assertIn("lastFocused.focus()", js)          # focus rendu
        self.assertIn("e.key==='Escape'", js)
        self.assertIn("e.key==='Tab'", js)                # piège de focus
        self.assertIn("focusables=[input,closeBtn]", js)
        self.assertIn("el.inert=on", js)                  # arrière-plan inerte
        self.assertIn("id=\"palette-close\"", self.html)

    def test_navigation_clavier(self):
        js = views.PALETTE_JS
        for touche in ("ArrowDown", "ArrowUp", "Home", "End",
                       "PageDown", "PageUp", "Enter"):
            self.assertIn(f"e.key==='{touche}'", js)
        self.assertIn("(e.ctrlKey||e.metaKey)", js)
        self.assertIn("scrollIntoView({block:'nearest'})", js)


class LabelsServeur(unittest.TestCase):
    def test_helper_unitaire(self):
        out = views.associer_labels(
            '<label>Nom</label><input name="name">'
            '<label class="switch"><input type="checkbox" name="actif">'
            ' Actif</label>'
            '<input name="q" placeholder="Rechercher…">'
            '<label>Nom</label><input name="name">'
            '<label for="deja">Déjà</label><input id="deja" name="x">'
            '<input type="hidden" name="csrf" value="1">'
            '<script>var x="<label>piège</label>";</script>')
        self.assertEqual(problemes_labels(out), [])
        self.assertIn('<label>piège</label>', out)  # script intact
        fors = re.findall(r'<label[^>]*\bfor="([^"]+)"', out)
        self.assertEqual(len(fors), len(set(fors)))  # jamais de doublon

    def test_formulaires_rendus(self):
        departments = [
            {"id": i, "position": i, "name": f"Département {i}",
             "director": "", "description": "", "status": "Actif",
             "effectif": 0} for i in range(1, 7)]
        bodies = {
            "comptes": views.users_page(USER, [], "c"),
            "compte": views.account_page(USER, "c"),
            "départements (formulaires répétés)":
                views.departments_page(USER, departments, "c",
                                       statuses=("Actif",)),
            "décision": views.decision_form(USER, "c",
                                            statuses=("PROPOSÉ",)),
            "archives": views.archives_page(USER, [], "c",
                                            categories=("01 — Histoire",)),
            "paramètres": views.settings_page(
                USER, "c", {"ollama_url": "http://127.0.0.1:11434",
                            "ollama_model": "qwen2.5:7b"}, {}),
            "chat": views.chat_page(USER, "c", [], {}),
            "recherche": views.search_page(
                "", {"decisions": [], "documents": [],
                     "personnel": [], "departments": []}),
            "clés API": views25.api_keys_page(USER, "c", []),
            "scrutins": views25.polls_page(USER, "c", []),
            "objectifs": views50.goals_page(USER, "c", [], True),
            "plein texte": views50.fulltext_page(USER, "c", "mot", [], True),
        }
        for nom, body in bodies.items():
            with self.subTest(page=nom):
                self.assertEqual(problemes_labels(page(body)), [])

    def test_pages_v30_data_vide(self):
        for nom in dir(views30):
            if not nom.endswith("_page"):
                continue
            with self.subTest(page=nom):
                body = getattr(views30, nom)(USER, "c", {})
                self.assertEqual(problemes_labels(page(body)), [])

    def test_connexion_hors_layout(self):
        html = views.auth_page("Connexion", "Connexion", "Intro",
                               "/login", "c", setup=True,
                               intro_enabled=False)
        self.assertEqual(problemes_labels(html), [])
        html = views.totp_login_page("c")
        self.assertEqual(problemes_labels(html), [])


def _luminance(hexa):
    hexa = hexa.lstrip("#")
    canaux = [int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    canaux = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
              for c in canaux]
    return 0.2126 * canaux[0] + 0.7152 * canaux[1] + 0.0722 * canaux[2]


def ratio(a, b):
    la, lb = _luminance(a), _luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def variables(css, selecteur):
    # Fusionne toutes les occurrences (surcharges tardives incluses).
    blocs = re.findall(re.escape(selecteur) + r"\{([^}]*)\}", css)
    assert blocs, selecteur
    vars_ = {}
    for bloc in blocs:
        vars_.update(re.findall(r"(--[\w-]+):(#[0-9a-fA-F]{6})", bloc))
    return vars_


class Contrastes(unittest.TestCase):
    """WCAG AA : 4.5:1 pour le texte des variables principales."""

    def verifier_theme(self, nom, vars_, fonds):
        textes = ["--text", "--muted", "--faint", "--gold", "--gold2"]
        for var in textes:
            if var not in vars_:
                continue
            for fond in fonds:
                if fond not in vars_:
                    continue
                with self.subTest(theme=nom, texte=var, fond=fond):
                    self.assertGreaterEqual(
                        ratio(vars_[var], vars_[fond]), 4.5,
                        f"{var} {vars_[var]} sur {fond} {vars_[fond]}")

    def test_themes(self):
        css = views.CSS + views.CSS25 + views.CSS50 + views.CSS55
        base = variables(css, ":root")
        self.verifier_theme("noir-or", base, ["--bg", "--panel", "--panel2"])
        for theme in ("pourpre", "overdrive", "clair"):
            vars_ = dict(base)
            vars_.update(variables(css, f"body.theme-{theme}"))
            self.verifier_theme(theme, vars_,
                                ["--bg", "--panel", "--panel2"])

    def test_bouton_principal(self):
        # Texte sombre #171106 sur le dégradé or (gold -> gold2).
        css = views.CSS + views.CSS25
        base = variables(css, ":root")
        bouton = re.search(r"\.btn\{[^}]*\}", views.CSS).group(0)
        self.assertNotIn("var(--gold3)", bouton)
        for var in ("--gold", "--gold2"):
            self.assertGreaterEqual(ratio("#171106", base[var]), 4.5)

    def test_alertes_et_badges(self):
        base = variables(views.CSS, ":root")
        for var in ("--danger", "--ok", "--warn", "--info", "--violet"):
            self.assertGreaterEqual(ratio(base[var], base["--panel"]), 4.5)
        self.assertGreaterEqual(ratio("#ffb3ba", base["--panel"]), 4.5)
        self.assertGreaterEqual(ratio("#a9f2d2", base["--panel"]), 4.5)
        self.assertGreaterEqual(ratio("#ffffff", "#c81e2b"), 4.5)


class Raccourcis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = page("<h1>Test</h1>")

    def test_aide_documentee(self):
        self.assertIn('id="shortcuts" role="dialog" aria-modal="true"',
                      self.html)
        self.assertIn("Raccourcis clavier", self.html)
        for touche in ("Ctrl", "?", "/", "Échap", "Entrée"):
            self.assertIn(f"<kbd>{touche}</kbd>", self.html)
        self.assertIn('id="shortcuts-open"', self.html)

    def test_saisie_non_cassee(self):
        js = views.SHORTCUTS_JS
        self.assertIn("enSaisie(document.activeElement)", js)
        self.assertIn("INPUT|TEXTAREA|SELECT", js)
        self.assertIn("isContentEditable", js)
        self.assertIn("e.ctrlKey||e.metaKey||e.altKey", js)
        # La palette ouverte garde la main.
        self.assertIn("palette.classList.contains('open')", js)

    def test_sequences_et_piege(self):
        js = views.SHORTCUTS_JS
        self.assertIn("destinations={d:'/dashboard'", js)
        self.assertIn("pendingG", js)
        self.assertIn("lastFocused.focus()", js)
        self.assertIn("e.key==='Tab'", js)


class Pagination(unittest.TestCase):
    def test_paginer_bornes(self):
        items = list(range(120))
        tranche, page_c, total_pages, total = views.paginer(items, 2, 50)
        self.assertEqual((len(tranche), page_c, total_pages, total),
                         (50, 2, 3, 120))
        self.assertEqual(views.paginer(items, 99, 50)[1], 3)
        self.assertEqual(views.paginer(items, 0, 50)[1], 1)
        self.assertEqual(views.paginer([], 1, 50), ([], 1, 1, 0))
        self.assertEqual(views.paginer(items, "abc", 50)[1], 1)

    def test_composant_aria(self):
        html = views.pagination_html(5, 12, "/audit",
                                     aria_label="Pagination du journal")
        self.assertIn('<nav class="pagination" '
                      'aria-label="Pagination du journal">', html)
        self.assertIn('href="/audit?page=4" rel="prev"', html)
        self.assertIn('href="/audit?page=6" rel="next"', html)
        self.assertIn('aria-current="page"', html)
        self.assertIn("Page 5 sur 12", html)
        self.assertIn("…", html)
        # Une seule page : pas de composant.
        self.assertEqual(views.pagination_html(1, 1, "/audit"), "")
        # Bornes désactivées non focalisables.
        debut = views.pagination_html(1, 3, "/audit")
        self.assertIn('aria-disabled="true"', debut)
        self.assertNotIn('rel="prev"', debut)
        # Filtres conservés dans les liens.
        filtre = views.pagination_html(2, 4, "/decisions",
                                       {"status": "VALIDÉ", "q": ""})
        self.assertIn("status=VALID%C3%89", filtre)
        self.assertIn("page=3", filtre)
        self.assertNotIn("q=", filtre)

    def test_appliquee_aux_grandes_listes(self):
        events = [{"created_at": "2026-12-13", "event": f"evt-{i}",
                   "actor_username": "empereur", "details": "d",
                   "ip": "127.0.0.1"} for i in range(120)]
        html = views.audit_page(events, page=2, par_page=50)
        self.assertIn("evt-50", html)
        self.assertNotIn("evt-0<", html)
        self.assertIn('href="/audit?page=3"', html)
        self.assertIn("120 événement(s)", html)
        # Signature historique toujours valable (page 1 par défaut).
        self.assertIn("evt-0", views.audit_page(events))

        decisions = [{"id": i, "decision_date": "2026-12-13",
                      "title": f"Décision {i}", "status": "VALIDÉ",
                      "author": "Sa Majesté"} for i in range(60)]
        html = views.decisions_page(USER, decisions, "c",
                                    status_filter="VALIDÉ", page=2)
        self.assertIn("Décision 59", html)
        self.assertIn("status=VALID%C3%89", html)

        notifs = [{"id": i, "created_at": "2026-12-13", "read_at": None,
                   "link": "", "title": f"Notif {i}", "body": "b",
                   "kind": "info"} for i in range(60)]
        html = views25.notifications_page(USER, "c", notifs, page=2)
        self.assertIn("Notif 59", html)
        self.assertIn('href="/notifications?page=1"', html)


class QualiteVisuelleEtErreurs(unittest.TestCase):
    def test_css55(self):
        css = views.CSS55
        self.assertIn(":focus-visible", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("@media(max-width:640px)", css)
        self.assertIn("@media print", css)
        self.assertIn(".pagination", css)
        self.assertIn(".empty-svg", css)
        self.assertIn("text-wrap:balance", css)
        html = page("<h1>Test</h1>")
        self.assertIn(css[:60], html)  # bien inclus dans le <head>

    def test_etat_vide_illustre(self):
        html = views.etat_vide("Rien pour le moment.",
                               '<a class="btn" href="/x">Créer</a>')
        self.assertIn('class="empty" role="status"', html)
        self.assertIn("<svg", html)
        self.assertIn('aria-hidden="true"', html)
        self.assertIn("Créer", html)
        # Appliqué aux listes vides des trois modules de vues.
        self.assertIn("empty-svg", views.decisions_page(USER, [], "c"))
        self.assertIn("empty-svg", views30._empty("Vide."))
        self.assertIn("empty-svg",
                      views50.goals_page(USER, "c", [], True))

    def test_js_equilibre(self):
        # Régression : CHAT_JS était tronqué (accolade manquante) et son
        # split('\n') devenait un vrai saut de ligne dans le JS servi.
        for nom in ("PALETTE_JS", "SHORTCUTS_JS", "CHAT_JS", "A11Y_JS"):
            js = getattr(views, nom)
            with self.subTest(js=nom):
                self.assertEqual(js.count("{"), js.count("}"))
                self.assertEqual(js.count("("), js.count(")"))
        self.assertIn(r"buffer.split('\n')", views.CHAT_JS)

    def test_messages_erreur_exemplaires(self):
        html = views._alert("Mot de passe incorrect.")
        self.assertIn('role="alert"', html)
        self.assertIn("alert-conseil", html)      # action corrective
        self.assertIn("corrigez-les puis réessayez", html)
        html = views._alert("Enregistré.", "ok")
        self.assertIn('role="status"', html)
        self.assertEqual(views._alert(""), "")
        # Les helpers v3/v5 délèguent (même qualité partout).
        self.assertIn('role="alert"', views30._alerts(error="Code invalide."))
        self.assertIn('role="alert"', views50._alerts(error="Code invalide."))
        self.assertIn('role="status"', views30._alerts(notice="Fait."))


if __name__ == "__main__":
    unittest.main()
