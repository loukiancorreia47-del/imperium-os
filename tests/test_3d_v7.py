"""Tests V7 des scènes 3D : indicateur territorial d'activité réel,
transitions caméra, visite guidée, visualisation des données
(économie/maintenance/activité), performance mesurée et replis.

Base temporaire hors data/, nettoyée après chaque test. Aucun réseau,
JS non exécuté (assertions sur le HTML/JS émis, comme test_3d).
"""
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os.db import Database, iso, utcnow
from imperium_os.empire3d import (
    ACTIVITY_DAYS, GENERATION_BUDGET_MS, MAX_BARS, MAX_VERTICES,
    Empire3DError, Empire3DService, audit_day_bars, data_visualization,
    economy_bars, estimate_vertices, guided_tour, maintenance_bars,
    relief_with_activity)
from imperium_os.identity import IdentityService
from imperium_os import views3d, web3d

XSS = '</script><script>alert("x")</script><img src=x onerror=alert(1)>'


def dept(position, name=None, director="", status="À retrouver"):
    return {"id": position, "position": position,
            "name": name or f"Département {position} — nom à retrouver",
            "director": director, "description": "Attributions.",
            "status": status}


def territory(tid, name, kind="Gouvernement national", alert=""):
    return {"id": tid, "name": name, "kind": kind, "governor": "",
            "status": "À définir", "alert": alert, "notes": "Notes."}


class ActivityIndicatorTests(unittest.TestCase):
    def test_heights_from_real_staff_and_director(self):
        data = relief_with_activity(
            [territory(1, "Capitale — à définir", kind="Capitale"),
             territory(2, "Territoire B", alert="Alerte réelle")],
            [dept(1, "Département Alpha", director="Directrice A",
                  status="VALIDÉ"),
             dept(2), dept(3, "Département Gamma", status="VALIDÉ")],
            {1: 9, 3: 1},
            decisions={"total": 5, "validees": 3, "a_verifier": 2},
            audit_recent=40, personnel_total=10)
        bars = {b["id"]: b for b in data["bars"]}
        # Territoires : hauteur neutre, couleur = alerte réelle.
        self.assertEqual(bars["territoire-1"]["height"], 1.0)
        self.assertEqual(bars["territoire-1"]["color_key"], "capital")
        self.assertEqual(bars["territoire-2"]["color_key"], "alert")
        self.assertIsNone(bars["territoire-2"]["value"])
        # Départements : valeur = personnel rattaché + directeur nommé.
        self.assertEqual(bars["activite-departement-1"]["value"], 10)
        self.assertEqual(bars["activite-departement-1"]["staff"], 9)
        self.assertEqual(bars["activite-departement-1"]["color_key"],
                         "active")
        self.assertEqual(bars["activite-departement-2"]["value"], 0)
        self.assertEqual(bars["activite-departement-2"]["color_key"],
                         "unknown")
        self.assertGreater(bars["activite-departement-1"]["height"],
                           bars["activite-departement-3"]["height"])
        self.assertGreater(bars["activite-departement-3"]["height"],
                           bars["activite-departement-2"]["height"])
        # Compteurs globaux étiquetés, valeurs brutes présentes.
        self.assertEqual(bars["activite-decisions-validees"]["value"], 3)
        self.assertEqual(bars["activite-audit-30j"]["value"], 40)
        self.assertIn("non ventilé",
                      bars["activite-decisions-validees"]["detail"])
        # Étiquetage honnête : activité, pas géographie ; formule dite.
        self.assertIn("pas une géographie", data["activity_label"])
        self.assertIn("log(1 + valeur)", data["height_note"])
        self.assertIn("Hauteur neutre", data["height_note"])
        self.assertEqual(data["activity"]["personnel_actif"], 10)

    def test_missing_permissions_omit_counters_not_estimate(self):
        data = relief_with_activity([territory(1, "T")], [dept(1)], {},
                                    decisions=None, audit_recent=None)
        ids = [b["id"] for b in data["bars"]]
        self.assertNotIn("activite-decisions-validees", ids)
        self.assertNotIn("activite-audit-30j", ids)
        self.assertIsNone(data["activity"]["decisions"])
        self.assertIsNone(data["activity"]["audit_30j"])

    def test_zero_activity_stays_visible_and_bounded(self):
        data = relief_with_activity(
            [territory(i, f"T{i}") for i in range(300)],
            [dept(i) for i in range(1, 7)], {},
            decisions={"total": 0, "validees": 0, "a_verifier": 0},
            audit_recent=0)
        self.assertLessEqual(len(data["bars"]), MAX_BARS)
        self.assertGreater(data["truncated"], 0)
        for bar in data["bars"]:
            self.assertTrue(0 < bar["height"] <= 3.2)


class DataBarsTests(unittest.TestCase):
    def test_economy_negative_zero_treasury(self):
        data = economy_bars([
            {"id": 1, "name": "Trésor impérial", "kind": "Trésor",
             "balance": 1200.5, "entries": 4},
            {"id": 2, "name": "Budget B", "kind": "Budget",
             "balance": -300, "entries": 2},
            {"id": 3, "name": "Budget vide", "kind": "Budget",
             "balance": 0, "entries": 0}])
        bars = {b["id"]: b for b in data["bars"]}
        self.assertEqual(bars["economie-1"]["color_key"], "capital")
        self.assertEqual(bars["economie-1"]["value"], 1200.5)
        self.assertLess(bars["economie-2"]["y"], 0)  # sous le plan
        self.assertEqual(bars["economie-2"]["color_key"], "negative")
        self.assertGreater(bars["economie-3"]["height"], 0)
        self.assertIn("0 écriture", bars["economie-3"]["detail"])
        self.assertEqual(data["total"], 900.5)
        self.assertFalse(data["empty"])
        self.assertTrue(economy_bars([])["empty"])
        many = economy_bars([{"id": i, "name": f"C{i}", "kind": "Budget",
                              "balance": i, "entries": 0}
                             for i in range(100)])
        self.assertEqual(len(many["bars"]), 24)
        self.assertEqual(many["truncated"], 76)

    def test_maintenance_criticality_and_status(self):
        equipment = [
            {"id": 1, "name": "DM12-1", "code": "DM12-1", "location": "MBP",
             "criticality": "Critique", "status": "En panne",
             "next_service": "2026-12-20"},
            {"id": 2, "name": "DA700", "code": "", "location": "",
             "criticality": "Basse", "status": "En service",
             "next_service": ""}]
        data = maintenance_bars(equipment, {1: 2})
        self.assertGreater(data["bars"][0]["height"],
                           data["bars"][1]["height"])
        self.assertEqual(data["bars"][0]["value"], 4)
        self.assertEqual(data["bars"][0]["color_key"], "alert")
        self.assertIn("2 intervention(s) ouverte(s)",
                      data["bars"][0]["detail"])
        self.assertIn("aucune échéance", data["bars"][1]["detail"])
        self.assertEqual(data["en_panne"], 1)
        self.assertTrue(maintenance_bars([])["empty"])

    def test_audit_days_zeroes_are_real(self):
        data = audit_day_bars([("2026-12-11", 0), ("2026-12-12", 7),
                               ("2026-12-13", 3)])
        self.assertEqual(data["total"], 10)
        self.assertEqual(data["bars"][0]["value"], 0)
        self.assertEqual(data["bars"][0]["color_key"], "idle")
        self.assertGreater(data["bars"][1]["height"],
                           data["bars"][2]["height"])
        self.assertTrue(audit_day_bars([])["empty"])

    def test_visualization_sections_and_permission_absence(self):
        data = data_visualization(
            economy_bars([{"id": 1, "name": "Trésor", "kind": "Trésor",
                           "balance": 10, "entries": 1}]),
            None,  # maintenance sans permission : rien ne fuit
            audit_day_bars([("2026-12-13", 2)]))
        self.assertFalse(data["sections"]["maintenance"]["available"])
        self.assertEqual(data["sections"]["maintenance"]["count"], 0)
        groups = {b["group"] for b in data["bars"]}
        self.assertEqual(groups, {"economie", "activite"})
        zs = {b["group"]: b["z"] for b in data["bars"]}
        self.assertLess(zs["economie"], zs["activite"])


class GuidedTourTests(unittest.TestCase):
    def test_tour_only_validated_facts(self):
        data = guided_tour(
            {"territories": 1, "reigns_documented": 150,
             "reigns_validated": 6},
            [{"number": 17, "name": "Hugo Vargas"},
             {"number": 150, "name": "Sa Majesté Impériale"}],
            [dept(i) for i in range(1, 7)],
            "Capitale — à définir", chancellor_name=None)
        text = " ".join(s["body"] for s in data["steps"])
        self.assertIn("Hugo Vargas", text)
        self.assertIn("capitale reste « à définir »", text)
        self.assertIn("« à retrouver »", text)
        self.assertIn("poste de Grand Chancelier est vacant", text)
        self.assertIn("À VÉRIFIER", text)
        self.assertNotIn("Salazar", text)
        hrefs = [s["href"] for s in data["steps"]]
        self.assertEqual(hrefs, ["/3d/globe", "/3d/hierarchie",
                                 "/3d/hierarchie", "/3d/regnes",
                                 "/3d/relief", "/3d/donnees", "/3d/trone"])
        orders = [s["order"] for s in data["steps"]]
        self.assertEqual(orders, list(range(1, 8)))
        self.assertIn("rien n'est inventé", data["note"])


class PerformanceTests(unittest.TestCase):
    def test_vertex_budget_estimate(self):
        self.assertLessEqual(
            estimate_vertices({"bars": [{}] * MAX_BARS}), MAX_VERTICES)
        self.assertLessEqual(
            estimate_vertices({"markers": [{}] * 64}), MAX_VERTICES)
        self.assertLessEqual(
            estimate_vertices({"screens": [{}] * 5}), MAX_VERTICES)

    def test_pure_generation_under_threshold_at_max_size(self):
        started = time.perf_counter()
        relief_with_activity(
            [territory(i, f"T{i}") for i in range(300)],
            [dept(i) for i in range(1, 7)], {1: 50},
            decisions={"total": 999, "validees": 500, "a_verifier": 499},
            audit_recent=10000)
        data_visualization(
            economy_bars([{"id": i, "name": f"C{i}", "kind": "Budget",
                           "balance": i - 50, "entries": i}
                          for i in range(200)]),
            maintenance_bars([{"id": i, "name": f"E{i}", "code": "",
                               "location": "", "criticality": "Haute",
                               "status": "En service", "next_service": ""}
                              for i in range(200)]),
            audit_day_bars([(f"2026-11-{d:02d}", d)
                            for d in range(1, ACTIVITY_DAYS + 1)]))
        elapsed_ms = (time.perf_counter() - started) * 1000
        self.assertLess(elapsed_ms, GENERATION_BUDGET_MS)


class ServiceAndPagesV7Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = Database(os.path.join(self.tmp, "t.db"))
        self.identity = IdentityService(self.db)
        self.empereur = self.identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.agent = self.identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.svc = Empire3DService(self.db)
        self.now = iso(utcnow())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def seed_activity(self):
        dept_id = self.db.query_one(
            "SELECT id FROM departments WHERE position = 1")["id"]
        self.db.execute(
            "UPDATE departments SET name = 'Département Alpha',"
            " director = 'Directrice A', status = 'VALIDÉ'"
            " WHERE position = 1")
        for name in ("Agent A", "Agent B"):
            self.db.execute(
                "INSERT INTO personnel(name, function, department_id,"
                " rank, status, created_at, created_by, updated_at,"
                " updated_by) VALUES (?, '', ?, 'Agent impérial',"
                " 'Actif', ?, 'test', ?, 'test')",
                (name, dept_id, self.now, self.now))
        for title, status in (("Décision une", "VALIDÉ"),
                              ("Décision deux", "À VÉRIFIER")):
            self.db.execute(
                "INSERT INTO decisions(title, decision_date, body, status,"
                " author, created_at, created_by, updated_at, updated_by)"
                " VALUES (?, '2026-12-13', '', ?, '', ?, 'test', ?, 'test')",
                (title, status, self.now, self.now))
        account_id = self.db.query_one(
            "SELECT id FROM economy_accounts"
            " WHERE name = 'Trésor impérial'")["id"]
        self.db.execute(
            "INSERT INTO economy_entries(account_id, label, amount,"
            " created_at, created_by) VALUES (?, 'Dotation', 500, ?,"
            " 'test')", (account_id, self.now))
        self.db.execute(
            "INSERT INTO economy_accounts(name, kind, created_at)"
            " VALUES ('Budget B', 'Budget', ?)", (self.now,))
        budget_id = self.db.query_one(
            "SELECT id FROM economy_accounts WHERE name = 'Budget B'")["id"]
        self.db.execute(
            "INSERT INTO economy_entries(account_id, label, amount,"
            " created_at, created_by) VALUES (?, 'Dépense', -80, ?,"
            " 'test')", (budget_id, self.now))
        self.db.execute(
            "INSERT INTO equipment(name, code, location, criticality,"
            " status, next_service, created_at, created_by, updated_at)"
            " VALUES ('Convoyeur DM12-1', 'DM12-1', 'MBP', 'Critique',"
            " 'En panne', '2026-12-20', ?, 'test', ?)",
            (self.now, self.now))
        equipment_id = self.db.query_one(
            "SELECT id FROM equipment")["id"]
        self.db.execute(
            "INSERT INTO interventions(equipment_id, title, kind, status,"
            " planned_date, created_at, created_by) VALUES (?,"
            " 'Réparation', 'Corrective', 'En cours', '2026-12-14', ?,"
            " 'test')", (equipment_id, self.now))

    def test_relief_service_real_counts_and_agent_audit_hidden(self):
        self.seed_activity()
        data = self.svc.relief_data(self.empereur)
        bars = {b["id"]: b for b in data["bars"]}
        self.assertEqual(bars["activite-departement-1"]["value"], 3)
        self.assertEqual(bars["activite-decisions-validees"]["value"], 1)
        self.assertEqual(
            bars["activite-decisions-a-verifier"]["value"], 1)
        self.assertGreaterEqual(bars["activite-audit-30j"]["value"], 1)
        self.assertEqual(data["activity"]["personnel_actif"], 2)
        # L'AGENT n'a pas audit.view : compteur absent, pas estimé.
        agent_data = self.svc.relief_data(self.agent)
        self.assertIsNone(agent_data["activity"]["audit_30j"])
        self.assertNotIn("activite-audit-30j",
                         [b["id"] for b in agent_data["bars"]])
        html = views3d.relief_page(self.agent, "csrf", agent_data)
        self.assertIn("pas une géographie", html)
        self.assertIn("permission audit.view requise", html)
        self.assertIn("Indicateur d'activité", html)

    def test_data_service_sections_and_agent(self):
        self.seed_activity()
        data = self.svc.data_data(self.empereur)
        self.assertTrue(data["sections"]["economie"]["available"])
        self.assertEqual(data["sections"]["economie"]["total"], 420)
        self.assertEqual(data["sections"]["maintenance"]["en_panne"], 1)
        self.assertTrue(data["sections"]["activite"]["available"])
        self.assertEqual(
            len([b for b in data["bars"] if b["group"] == "activite"]),
            ACTIVITY_DAYS)
        negative = [b for b in data["bars"] if b["value"] == -80]
        self.assertEqual(len(negative), 1)
        self.assertLess(negative[0]["y"], 0)
        # AGENT : économie + maintenance oui, audit non (renforcé).
        agent_data = self.svc.data_data(self.agent)
        self.assertFalse(agent_data["sections"]["activite"]["available"])
        self.assertNotIn("activite",
                         {b["group"] for b in agent_data["bars"]})
        html = views3d.data_page(self.agent, "csrf", agent_data)
        self.assertIn("non affichée : permission audit.view", html)
        self.assertIn("en panne", html)

    def test_data_empty_states_honest(self):
        data = self.svc.data_data(self.empereur)
        self.assertTrue(data["sections"]["maintenance"]["empty"])
        html = views3d.data_page(self.empereur, "csrf", data)
        self.assertIn("aucun équipement enregistré", html)
        self.assertIn("état vide honnête", html)
        # Trésor semé à zéro : barre réelle étiquetée, pas inventée.
        treasury = [b for b in data["bars"]
                    if b["label"] == "Trésor impérial"]
        self.assertEqual(treasury[0]["value"], 0)

    def test_tour_service_and_page(self):
        data = self.svc.tour_data(self.empereur)
        text = " ".join(s["body"] for s in data["steps"])
        self.assertIn("Hugo Vargas", text)
        self.assertIn("à définir", text)
        self.assertIn("à retrouver", text)
        html = views3d.tour_page(self.empereur, "csrf", data)
        self.assertIn("data-v3d-tour-prev", html)
        self.assertIn("data-v3d-tour-next", html)
        self.assertIn("data-v3d-tour-progress", html)
        self.assertIn('href="/3d/regnes"', html)
        self.assertIn("Aucun avancement automatique", html)

    def test_permissions_new_methods(self):
        class Nobody:
            def can(self, permission):
                return False
        for method in (self.svc.tour_data, self.svc.data_data):
            with self.assertRaises(Empire3DError):
                method(Nobody())
            with self.assertRaises(Empire3DError):
                method(None)

    def test_transitions_reduced_motion_and_fallback_in_js(self):
        self.seed_activity()
        pages = {
            "visite": views3d.tour_page(
                self.empereur, "csrf", self.svc.tour_data(self.empereur)),
            "donnees": views3d.data_page(
                self.empereur, "csrf", self.svc.data_data(self.empereur)),
            "relief": views3d.relief_page(
                self.empereur, "csrf", self.svc.relief_data(self.empereur)),
        }
        for name, html in pages.items():
            with self.subTest(page=name):
                self.assertIn("animateCameraTo", html)
                self.assertIn("easeInOut", html)
                self.assertIn("angleLerp", html)
                self.assertIn("cancelTransition", html)
                self.assertIn("data-v3d-transition", html)
                self.assertIn("@keyframes v3d-enter", html)
                self.assertIn("prefers-reduced-motion: reduce", html)
                self.assertIn("if (reduced)", html)
                self.assertIn("MAX_VERTICES = 8192", html)
                self.assertIn("webglcontextlost", html)
                self.assertIn("data-v3d-fallback", html)
                self.assertIn("repli 2D", html)
                self.assertIn("Équivalent texte de la scène", html)
                self.assertIn("Performance mesurée côté serveur", html)
                self.assertIn("sommets estimés", html)
                self.assertNotIn("eval(", html)
                self.assertNotIn("<script src", html)
                self.assertEqual(html.count("<script"), 2)

    def test_perf_measured_all_scenes_under_budget(self):
        self.seed_activity()
        for method in (self.svc.globe_data, self.svc.hierarchy_data,
                       self.svc.reigns_data, self.svc.relief_data,
                       self.svc.throne_data, self.svc.tour_data,
                       self.svc.data_data):
            data = method(self.empereur)
            perf = data["perf"]
            self.assertLess(perf["generation_ms"], GENERATION_BUDGET_MS,
                            method.__name__)
            self.assertLessEqual(perf["estimated_vertices"],
                                 perf["vertex_budget"], method.__name__)
            self.assertEqual(perf["vertex_budget"], MAX_VERTICES)
            # JSON sûr : aucun NaN, sérialisable tel quel.
            json.dumps(data, allow_nan=False)

    def test_xss_escaped_in_new_scenes(self):
        self.db.execute(
            "INSERT INTO economy_accounts(name, kind, created_at)"
            " VALUES (?, 'Budget', ?)", (XSS, self.now))
        self.db.execute(
            "INSERT INTO equipment(name, criticality, status, created_at,"
            " created_by, updated_at) VALUES (?, 'Haute', 'En service',"
            " ?, 'test', ?)", (XSS, self.now, self.now))
        self.db.execute(
            "UPDATE departments SET name = ? WHERE position = 2", (XSS,))
        for html in (
                views3d.data_page(self.empereur, "csrf",
                                  self.svc.data_data(self.empereur)),
                views3d.relief_page(self.empereur, "csrf",
                                    self.svc.relief_data(self.empereur)),
                views3d.tour_page(self.empereur, "csrf",
                                  self.svc.tour_data(self.empereur))):
            self.assertNotIn(XSS, html)
            self.assertNotIn("<img src=x", html)
            self.assertEqual(html.count("<script"), 2)
            payload = re.search(r"data-v3d-data>(.*?)</script>", html,
                                re.S).group(1)
            self.assertNotIn("<", payload)
            json.loads(payload)

    def test_web3d_routes_and_permission_gate(self):
        self.assertEqual(web3d._ROUTES["/3d/visite"][0],
                         "territories.view")
        self.assertEqual(web3d._ROUTES["/3d/donnees"][0], "economy.view")
        self.assertFalse(web3d.handle_post(
            None, None, self.empereur, "csrf", "/3d/visite", {}))

        class App:
            pass

        class Handler:
            def __init__(self):
                self.pages = []
                self.forbidden_calls = 0

            def page(self, user, csrf, title, body):
                self.pages.append((title, body))

            def forbidden(self, user):
                self.forbidden_calls += 1

        app = App()
        app.db = self.db
        handler = Handler()
        self.assertTrue(web3d.handle_get(
            app, handler, self.empereur, "csrf", "/3d/visite", {}, {}))
        self.assertIn("Visite guidée", handler.pages[0][0])
        self.assertTrue(web3d.handle_get(
            app, handler, self.agent, "csrf", "/3d/donnees", {}, {}))
        self.assertIn("Données en 3D", handler.pages[1][0])

        class Nobody:
            def can(self, permission):
                return False
        self.assertTrue(web3d.handle_get(
            app, handler, Nobody(), "csrf", "/3d/donnees", {}, {}))
        self.assertEqual(handler.forbidden_calls, 1)
        self.assertFalse(web3d.handle_get(
            app, handler, self.empereur, "csrf", "/3d/inconnu", {}, {}))


if __name__ == "__main__":
    unittest.main()
