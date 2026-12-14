"""Tests V10 Édition souveraine — 50+ nouveautés, vie courante.

Sur ordre de Sa Majesté du 2026-12-14 au soir : au moins 50 vraies
fonctionnalités utiles, des systèmes de vie courante en plus,
refonte graphique totale et effets spéciaux. Ces tests prouvent le
compte, le fonctionnement réel, l'isolation par compte et le
parcours HTTP complet.
"""
import ast
import http.client
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.design100 import CSS100, chart_bars, chart_donut, chart_line  # noqa: E402
from imperium_os.empire101 import (  # noqa: E402
    FEATURES, MODULES, V101Error, calc_electrique, calc_mtbf, calc_trs,
    convert_units, generate_password, sha256_text, system_monitor,
    world_clock)
from imperium_os.identity import PERMISSIONS  # noqa: E402
from imperium_os.security import new_token  # noqa: E402
from imperium_os.web import Application, serve  # noqa: E402

EMP_PWD = "MotDePasseEmpereurV10!2026"
AGENT_PWD = "MotDePasseAgentV10!2026"


def make_app(tmp):
    """Application complète + empereur et agent."""
    app = Application(os.path.join(tmp, "test.db"))
    empereur = app.identity.create_emperor("empereur", "Sa Majesté",
                                           EMP_PWD)
    agent = app.identity.create_account(empereur, "agent1",
                                        "Agent Un", AGENT_PWD,
                                        "AGENT")
    return app, empereur, agent


class CompteNouveautesTest(unittest.TestCase):
    """Le compte promis : 50 nouveautés minimum, vie courante incluse."""

    def test_au_moins_50_nouveautes(self):
        self.assertGreaterEqual(len(FEATURES), 50)
        self.assertGreaterEqual(len(MODULES), 40)

    def test_vie_courante_presente(self):
        for slug in ("habitudes", "routines", "plan-journee", "frigo",
                     "factures", "vehicule", "conges",
                     "horaires-travail", "pieces-detachees",
                     "abonnements", "courses", "maison", "animaux",
                     "plantes", "colis", "epargne", "medicaments"):
            self.assertIn(slug, MODULES)

    def test_permissions_modules_trois_roles(self):
        for role in ("EMPEREUR", "ADMINISTRATEUR", "AGENT"):
            self.assertIn("v10.modules.use", PERMISSIONS[role])

    def test_effets_speciaux_dans_le_design(self):
        for marqueur in ("@keyframes v10-entree",
                         "@keyframes v10-or-liquide",
                         "@keyframes v10-particules",
                         ".v10-reveal", "prefers-reduced-motion",
                         ".v10-theme-ivoire", ".v10-theme-emeraude",
                         ".v10-theme-saphir"):
            self.assertIn(marqueur, CSS100)

    def test_graphiques_svg_reels(self):
        for html in (chart_bars("T", [("a", 3), ("b", 7)]),
                     chart_line("T", [("a", 1), ("b", 5), ("c", 2)]),
                     chart_donut("T", [("a", 3), ("b", 1)])):
            self.assertIn("<svg", html)
            self.assertNotIn(' style="', html)
        self.assertIn("Aucune donnée", chart_bars("T", []))


class ModulesTest(unittest.TestCase):
    """CRUD modules, isolation par compte, stats, export, vues."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        self.app, self.emp, self.agent = make_app(self.tmp.name)
        self.svc = self.app.v101
        self.today = date.today().isoformat()

    def tearDown(self):
        self.tmp.cleanup()

    def test_crud_et_isolation_par_compte(self):
        item_id = self.svc.create_item(self.emp, "frigo", {
            "title": "Lait", "status": "À consommer vite",
            "due_date": self.today, "value_num": "2"})
        self.assertEqual(
            len(self.svc.list_items(self.emp, "frigo")), 1)
        # L'agent ne voit pas les données de l'empereur.
        self.assertEqual(
            len(self.svc.list_items(self.agent, "frigo")), 0)
        with self.assertRaises(V101Error):
            self.svc.set_status(self.agent, item_id, "Consommé")
        with self.assertRaises(V101Error):
            self.svc.delete_item(self.agent, item_id)
        self.svc.set_status(self.emp, item_id, "Consommé")
        self.svc.delete_item(self.emp, item_id)
        self.assertEqual(
            len(self.svc.list_items(self.emp, "frigo")), 0)

    def test_validations(self):
        with self.assertRaises(V101Error):
            self.svc.create_item(self.emp, "frigo", {"title": ""})
        with self.assertRaises(V101Error):
            self.svc.create_item(self.emp, "inconnu",
                                 {"title": "X"})
        with self.assertRaises(V101Error):
            self.svc.create_item(self.emp, "frigo", {
                "title": "X", "status": "Statut inventé"})
        with self.assertRaises(V101Error):
            self.svc.create_item(self.emp, "frigo", {
                "title": "X", "due_date": "32/13/2026"})
        with self.assertRaises(V101Error):
            self.svc.create_item(self.emp, "frigo", {
                "title": "X", "value_num": "beaucoup"})

    def test_stats_serie_et_export_csv_sur(self):
        self.svc.create_item(self.emp, "habitudes", {
            "title": "Sport", "status": "Fait",
            "due_date": self.today})
        self.svc.create_item(self.emp, "abonnements", {
            "title": "=FORMULE()", "status": "Actif",
            "value_num": "12,99"})
        stats = self.svc.module_stats(self.emp, "habitudes")
        self.assertEqual(stats["serie_habitudes"], 1)
        stats_abo = self.svc.module_stats(self.emp, "abonnements")
        self.assertAlmostEqual(stats_abo["somme"], 12.99)
        csv_data = self.svc.export_csv(self.emp, "abonnements") \
            .decode("utf-8-sig")
        self.assertIn("'=FORMULE()", csv_data)  # anti-injection

    def test_aujourdhui_calendrier_eisenhower_recherche(self):
        hier = (date.today() - timedelta(days=1)).isoformat()
        self.svc.create_item(self.emp, "factures", {
            "title": "Électricité", "status": "À payer",
            "due_date": hier, "priority": "5"})
        self.svc.create_item(self.emp, "rendez-vous", {
            "title": "Garage 206+", "status": "Confirmé",
            "due_date": self.today, "priority": "4"})
        jour = self.svc.today(self.emp)
        self.assertEqual(len(jour["en_retard"]), 1)
        self.assertEqual(len(jour["echeances_jour"]), 1)
        cal = self.svc.calendar_month(self.emp)
        self.assertIn(self.today, cal["par_jour"])
        matrice = self.svc.eisenhower(self.emp)
        self.assertTrue(matrice["faire"])
        resultats = self.svc.search_all(self.emp, "Garage")
        self.assertEqual(len(resultats), 1)
        rapport = self.svc.weekly_report(self.emp)
        self.assertEqual(len(rapport["retards"]), 1)
        semaine = self.svc.week_overview(self.emp)
        self.assertEqual(len(semaine["par_jour"]), 7)
        dash = self.svc.dashboard(self.emp)
        self.assertEqual(dash["total"], 2)
        self.assertEqual(len(dash["activite_30j"]), 30)

    def test_import_csv_duplication_pack_demarrage(self):
        self.svc.create_item(self.emp, "courses",
                             {"title": "Café", "status": "À acheter"})
        export = self.svc.export_csv(self.emp, "courses") \
            .decode("utf-8-sig")
        result = self.svc.import_csv(self.emp, "courses", export)
        self.assertEqual(result["importes"], 1)
        self.assertEqual(
            len(self.svc.list_items(self.emp, "courses")), 2)
        item = self.svc.list_items(self.emp, "courses")[0]
        self.svc.duplicate_item(self.emp, item["id"])
        self.assertEqual(
            len(self.svc.list_items(self.emp, "courses")), 3)
        pack = self.svc.starter_pack(self.emp)
        self.assertGreater(pack["crees"], 0)
        self.assertEqual(self.svc.starter_pack(self.emp)["crees"], 0)
        etat = self.svc.onboarding(self.emp)
        self.assertTrue(etat["premier_element"])
        self.assertTrue(etat["habitudes"])

    def test_flashcards_leitner(self):
        card_id = self.svc.create_flashcard(self.emp, {
            "deck": "BTS MSP", "question": "MTBF ?",
            "answer": "Temps moyen entre pannes"})
        self.assertEqual(self.svc.flashcards_due_count(self.emp), 1)
        result = self.svc.review_flashcard(self.emp, card_id, True)
        self.assertEqual(result["box"], 2)
        self.assertEqual(self.svc.flashcards_due_count(self.emp), 0)
        result = self.svc.review_flashcard(self.emp, card_id, False)
        self.assertEqual(result["box"], 1)
        with self.assertRaises(V101Error):
            self.svc.review_flashcard(self.agent, card_id, True)

    def test_resume_matin_et_suggestions(self):
        hier = (date.today() - timedelta(days=1)).isoformat()
        self.svc.create_item(self.emp, "factures", {
            "title": "Électricité", "status": "À payer",
            "due_date": hier})
        brief = self.svc.morning_brief(self.emp)
        self.assertTrue(any("retard" in p for p in brief["phrases"]))
        self.assertTrue(brief["suggestions"])
        self.svc.save_prefs(self.emp, {"theme_v10": "auto"})
        self.assertEqual(self.svc.prefs(self.emp)["theme_v10"],
                         "auto")

    def test_moyennes_sante_et_comptes_a_rebours(self):
        self.svc.create_item(self.emp, "sommeil", {
            "title": "Nuit", "status": "Enregistré",
            "value_num": "7,5", "due_date": self.today})
        sante = self.svc.health_averages(self.emp)
        self.assertEqual(sante["sommeil"][7]["moyenne"], 7.5)
        self.assertIsNone(sante["sport"][7]["moyenne"])
        dans10 = (date.today() + timedelta(days=10)).isoformat()
        self.svc.create_item(self.emp, "evenements", {
            "title": "Grande cérémonie", "status": "À venir",
            "due_date": dans10})
        rebours = self.svc.countdowns(self.emp)
        self.assertEqual(rebours[0]["jours_restants"], 10)
        self.assertEqual(self.svc.countdowns(self.agent), [])

    def test_preferences_persistees_et_validees(self):
        self.svc.save_prefs(self.emp, {
            "theme_v10": "ivoire", "text_size": "grand",
            "motion": "reduire", "contrast": "renforce",
            "widgets": "activite,statuts,inconnu"})
        prefs = self.svc.prefs(self.emp)
        self.assertEqual(prefs["theme_v10"], "ivoire")
        self.assertEqual(prefs["widgets"], "activite,statuts")
        self.svc.save_prefs(self.emp, {"theme_v10": "pirate"})
        self.assertEqual(self.svc.prefs(self.emp)["theme_v10"],
                         "obsidienne")


class OutilsTest(unittest.TestCase):
    """Calculateurs, conversions, générateurs, horloge, système."""

    def test_mtbf_trs_electrique(self):
        r = calc_mtbf({"heures": "1000", "pannes": "10",
                       "reparation": "50"})
        self.assertEqual(r["MTBF (h)"], 100.0)
        self.assertEqual(r["MTTR (h)"], 5.0)
        self.assertAlmostEqual(r["Disponibilité (%)"], 95.24)
        r = calc_trs({"disponibilite": "90", "performance": "95",
                      "qualite": "99"})
        self.assertAlmostEqual(r["TRS / OEE (%)"], 84.65, places=1)
        with self.assertRaises(V101Error):
            calc_trs({"disponibilite": "110", "performance": "90",
                      "qualite": "90"})
        r = calc_electrique({"tension": "230", "courant": "10",
                             "cosphi": "0,9"})
        self.assertEqual(r["Puissance monophasée (W)"], 2070.0)
        self.assertGreater(r["Puissance triphasée (W)"], 3500)

    def test_conversions(self):
        r = convert_units({"famille": "pression", "valeur": "1",
                           "de": "bar", "vers": "kPa"})
        self.assertIn("100", list(r.values())[0])
        r = convert_units({"famille": "temperature", "valeur": "100",
                           "de": "°C", "vers": "°F"})
        self.assertIn("212", list(r.values())[0])
        with self.assertRaises(V101Error):
            convert_units({"famille": "pression", "valeur": "1",
                           "de": "bar", "vers": "kg"})

    def test_motdepasse_phrase_sha(self):
        r = generate_password({"mode": "motdepasse",
                               "longueur": "24", "symboles": "1"})
        self.assertEqual(len(r["Mot de passe"]), 24)
        r = generate_password({"mode": "phrase", "longueur": "5"})
        self.assertEqual(r["Phrase secrète"].count("-"), 5)
        r = sha256_text("empire")
        self.assertEqual(len(r["SHA-256"]), 64)

    def test_horloge_et_systeme(self):
        villes = world_clock()
        self.assertGreaterEqual(len(villes), 8)
        self.assertEqual(villes[0]["ville"], "Paris")
        with tempfile.TemporaryDirectory(
                ignore_cleanup_errors=True) as tmp:
            app, _emp, _agent = make_app(tmp)
            info = system_monitor(app.db)
            self.assertIn("Python", info)
            self.assertNotEqual(info["Taille de la base"], "inconnu")


class DocstringsTest(unittest.TestCase):
    """Documentation française des nouveaux modules publics."""

    def test_docstrings_nouveaux_modules(self):
        racine = Path(__file__).resolve().parents[1] / "src" \
            / "imperium_os"
        manquantes = []
        for nom in ("empire101.py", "views101.py", "web101.py",
                    "design100.py"):
            arbre = ast.parse((racine / nom).read_text(
                encoding="utf-8"))
            if not ast.get_docstring(arbre):
                manquantes.append(nom)
            for noeud in arbre.body:
                if isinstance(noeud, (ast.FunctionDef, ast.ClassDef)) \
                        and not noeud.name.startswith("_") \
                        and not ast.get_docstring(noeud):
                    manquantes.append(f"{nom}:{noeud.name}")
                if isinstance(noeud, ast.ClassDef):
                    for methode in noeud.body:
                        if isinstance(methode, ast.FunctionDef) \
                                and not methode.name.startswith("_") \
                                and not ast.get_docstring(methode):
                            manquantes.append(
                                f"{nom}:{noeud.name}.{methode.name}")
        self.assertEqual(manquantes, [])


class WebSouveraineTest(unittest.TestCase):
    """Parcours HTTP réel de l'Édition souveraine."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(
            prefix="imperium-web-v101-", ignore_cleanup_errors=True)
        cls.server = serve("127.0.0.1", 0,
                           os.path.join(cls.tmp.name, "test.db"))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.app = cls.server.app
        cls.empereur = cls.app.identity.create_emperor(
            "empereur", "Sa Majesté", EMP_PWD)
        cls.cookies, cls.csrfs = {}, {}
        result = cls.app.identity.begin_login(
            "empereur", EMP_PWD, ip="127.0.0.1")
        cls.csrfs["empereur"] = new_token()
        cls.cookies["empereur"] = (
            f"imperium_session={result['token']}; "
            f"imperium_csrf={cls.csrfs['empereur']}")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def req(self, method, path, user="empereur", form=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port,
                                          timeout=30)
        headers = {"Host": "127.0.0.1"}
        if user:
            headers["Cookie"] = self.cookies[user]
        body = None
        if form is not None:
            body = urllib.parse.urlencode(
                {"csrf": self.csrfs.get(user, ""), **form})
            headers["Content-Type"] = \
                "application/x-www-form-urlencoded"
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        data = response.read()
        result = (response.status, dict(response.getheaders()),
                  data.decode("utf-8", "replace"))
        conn.close()
        return result

    def test_pages_en_200_sans_style_inline(self):
        for path, marqueur in (
                ("/v10/aujourdhui", "Aujourd'hui"),
                ("/v10/semaine", "semaine"),
                ("/v10/modules", "modules"),
                ("/v10/modules/frigo", "Frigo"),
                ("/v10/modules/pieces-detachees", "pièces détachées"),
                ("/v10/graphiques", "graphiques"),
                ("/v10/outils", "MTBF"),
                ("/v10/flashcards", "Leitner"),
                ("/v10/calendrier", "Calendrier unifié"),
                ("/v10/kanban", "Kanban"),
                ("/v10/eisenhower", "Eisenhower"),
                ("/v10/recherche", "Recherche globale"),
                ("/v10/rapport", "Rapport hebdomadaire"),
                ("/v10/preferences", "Préférences V10"),
                ("/v10/nouveautes", "nouveautés"),
                ("/v10/demarrage", "Mise en route")):
            status, headers, body = self.req("GET", path)
            self.assertEqual(status, 200, path)
            self.assertIn(marqueur, body, path)
            self.assertNotIn(' style="', body, path)
            self.assertNotIn(
                "unsafe-inline",
                headers.get("Content-Security-Policy", ""), path)

    def test_parcours_vie_courante_complet(self):
        status, headers, _b = self.req(
            "POST", "/v10/modules/courses", form={
                "title": "Café", "status": "À acheter",
                "due_date": date.today().isoformat()})
        self.assertEqual(status, 303)
        status, _h, body = self.req("GET", "/v10/aujourdhui")
        self.assertIn("Café", body)
        status, headers, body = self.req(
            "GET", "/v10/modules/courses/export.csv")
        self.assertEqual(status, 200)
        self.assertIn("Café", body)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        status, _h, body = self.req(
            "POST", "/v10/outils", form={
                "kind": "mtbf", "heures": "1000", "pannes": "10",
                "reparation": "50"})
        self.assertEqual(status, 200)
        self.assertIn("95.24", body)
        status, _h, body = self.req(
            "POST", "/v10/outils", form={
                "kind": "qr", "texte": "https://example.invalid"})
        self.assertEqual(status, 200)
        self.assertIn("<svg", body)
        status, headers, _b = self.req(
            "POST", "/v10/flashcards", form={
                "deck": "BTS", "question": "DA700 ?",
                "answer": "Équipement du projet"})
        self.assertEqual(status, 303)
        status, _h, body = self.req("GET", "/v10/flashcards")
        self.assertIn("DA700", body)
        status, headers, _b = self.req(
            "POST", "/v10/preferences", form={
                "theme_v10": "saphir", "text_size": "grand",
                "motion": "auto", "contrast": "normal",
                "widgets": "activite,modules"})
        self.assertEqual(status, 303)
        status, _h, body = self.req("GET", "/v10/graphiques")
        self.assertIn("v10-theme-saphir", body)


if __name__ == "__main__":
    unittest.main()
