"""Tests des scènes 3D (empire3d + views3d) : logique de données,
échappement JSON/XSS, replis 2D, accessibilité, reduced-motion et
bornes, par assertions sur le HTML/JS émis (JS non exécuté).

Base temporaire hors data/, nettoyée après chaque test. Aucun réseau.
"""
import json
import math
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os.db import Database, iso, utcnow
from imperium_os.empire3d import (
    MAX_MARKERS, MAX_REIGNS, MAX_TERRITORIES, Empire3DError,
    Empire3DService, globe_markers, grid_position, helix_position,
    hierarchy_graph, reign_helix, relief_bars, symbolic_sphere_positions)
from imperium_os.identity import IdentityService
from imperium_os import views3d

XSS = '</script><script>alert("x")</script><img src=x onerror=alert(1)>'


def dept(position, name=None, director="", status="À retrouver"):
    return {"id": position, "position": position,
            "name": name or f"Département {position}",
            "director": director, "description": "Attributions.",
            "status": status}


def territory(tid, name, kind="Gouvernement national", alert="",
              governor="", status="À définir"):
    return {"id": tid, "name": name, "kind": kind, "governor": governor,
            "status": status, "alert": alert, "notes": "Notes."}


class PureLogicTests(unittest.TestCase):
    def test_sphere_positions_bounded_and_on_sphere(self):
        self.assertEqual(symbolic_sphere_positions(0), [])
        self.assertEqual(symbolic_sphere_positions(-5), [])
        positions = symbolic_sphere_positions(10_000, radius=1.04)
        self.assertEqual(len(positions), MAX_MARKERS)
        for pos in positions:
            norm = math.sqrt(pos["x"]**2 + pos["y"]**2 + pos["z"]**2)
            self.assertAlmostEqual(norm, 1.04, delta=0.01)
            self.assertTrue(-90 <= pos["lat"] <= 90)
            self.assertTrue(-180 <= pos["lon"] <= 180)
        # Déterministe : mêmes entrées, mêmes positions symboliques.
        self.assertEqual(symbolic_sphere_positions(7),
                         symbolic_sphere_positions(7))

    def test_helix_bounds(self):
        first, last = helix_position(1), helix_position(150)
        self.assertLess(first["y"], last["y"])
        self.assertEqual(helix_position(0), helix_position(1))
        self.assertEqual(helix_position(9999), helix_position(150))

    def test_grid_position_bounds(self):
        self.assertEqual(grid_position(0, 1), {"x": 0.0, "z": 0.0})
        pos = grid_position(500, 10_000)
        self.assertTrue(abs(pos["x"]) < 20 and abs(pos["z"]) < 20)

    def test_globe_markers_capital_departments_territories(self):
        data = globe_markers(
            [dept(2), dept(1, director="Directrice A")],
            [territory(9, "Capitale — à définir", kind="Capitale"),
             territory(10, "Territoire B", alert="Alerte réelle")])
        markers = data["markers"]
        self.assertEqual([m["kind"] for m in markers],
                         ["capitale", "departement", "departement",
                          "territoire"])
        self.assertFalse(markers[0]["defined"])
        self.assertIn("à définir", markers[0]["label"])
        self.assertEqual(markers[1]["director"], "Directrice A")
        self.assertEqual(markers[3]["alert"], "Alerte réelle")
        self.assertTrue(all(m["symbolic"] for m in markers))
        self.assertIn("symboliques", data["note"])
        self.assertEqual(data["truncated"], 0)

    def test_globe_without_capital_row_is_honest(self):
        data = globe_markers([], [])
        self.assertEqual(len(data["markers"]), 1)
        self.assertEqual(data["markers"][0]["label"],
                         "Capitale — à définir")
        self.assertFalse(data["markers"][0]["defined"])

    def test_globe_truncation_is_counted_not_silent(self):
        many = [territory(i, f"Territoire {i}") for i in range(200)]
        data = globe_markers([], many)
        self.assertEqual(len(data["markers"]), MAX_MARKERS)
        self.assertEqual(data["truncated"], 201 - MAX_MARKERS)

    def test_hierarchy_vacant_then_occupied(self):
        vacant = hierarchy_graph([dept(i) for i in range(1, 7)])
        self.assertTrue(vacant["chancellor_vacant"])
        ids = [n["id"] for n in vacant["nodes"]]
        self.assertEqual(len(ids), 3 + 6 + 6)
        self.assertIn("empereur", ids)
        self.assertIn("7874", ids)
        self.assertEqual(sum(1 for i in ids if i.startswith("gardien-")), 6)
        self.assertEqual(
            sum(1 for i in ids if i.startswith("departement-")), 6)
        chancellor = next(n for n in vacant["nodes"]
                          if n["id"] == "chancelier")
        self.assertIn("vacant", chancellor["label"])
        kinds = {(e["from"], e["to"], e["kind"]) for e in vacant["edges"]}
        self.assertIn(("empereur", "chancelier", "autorite"), kinds)
        self.assertIn(("empereur", "7874", "autorite"), kinds)
        self.assertIn(("chancelier", "7874", "cooperation"), kinds)
        self.assertIn(("chancelier", "departement-1", "coordination"),
                      kinds)
        self.assertTrue(any(e["from"] == "7874"
                            and e["to"].startswith("gardien-")
                            for e in vacant["edges"]))
        occupied = hierarchy_graph([], chancellor={"name": "Nom Réel"})
        self.assertFalse(occupied["chancellor_vacant"])
        label = next(n["label"] for n in occupied["nodes"]
                     if n["id"] == "chancelier")
        self.assertIn("Nom Réel", label)
        # Départements absents : fiches honnêtes, jamais de nom inventé.
        dept_node = next(n for n in occupied["nodes"]
                         if n["id"] == "departement-3")
        self.assertIn("nom à retrouver", dept_node["label"])

    def test_reign_helix_validated_vs_unknown(self):
        rows = [
            {"number": 17, "name": "Hugo Vargas", "facts": "Fait.",
             "status": "VALIDÉ"},
            {"number": 150, "name": "Sa Majesté", "facts": "Actuel.",
             "status": "VALIDÉ"},
            {"number": 18, "name": "Nom à valider", "facts": "?",
             "status": "À VÉRIFIER"},
            {"number": 999, "name": "Hors bornes", "facts": "",
             "status": "VALIDÉ"},
            {"number": "abc", "name": "Invalide", "facts": "",
             "status": "VALIDÉ"},
        ]
        data = reign_helix(rows)
        self.assertEqual(len(data["points"]), MAX_REIGNS)
        self.assertEqual(data["documented"], 3)
        by_number = {p["number"]: p for p in data["points"]}
        self.assertTrue(by_number[17]["validated"])
        self.assertGreater(by_number[17]["size"], by_number[18]["size"])
        self.assertTrue(by_number[150]["current"])
        self.assertFalse(by_number[18]["validated"])
        missing = by_number[42]
        self.assertEqual(missing["status"], "À VÉRIFIER")
        self.assertIn("absent des archives", missing["label"])
        self.assertEqual(data["counts"]["VALIDÉ"], 2)
        self.assertEqual(data["counts"]["À VÉRIFIER"], 148)

    def test_relief_neutral_height_and_honest_sufficiency(self):
        only_capital = relief_bars(
            [territory(1, "Capitale — à définir", kind="Capitale")])
        self.assertFalse(only_capital["sufficient"])
        self.assertIn("neutre", only_capital["height_note"])
        data = relief_bars([
            territory(1, "Capitale — à définir", kind="Capitale"),
            territory(2, "Territoire B", alert="Alerte réelle"),
            territory(3, "Territoire C")])
        self.assertTrue(data["sufficient"])
        self.assertTrue(all(b["height"] == 1.0 for b in data["bars"]))
        self.assertTrue(data["bars"][1]["alerting"])
        self.assertFalse(data["bars"][2]["alerting"])
        many = relief_bars([territory(i, f"T{i}") for i in range(300)])
        self.assertEqual(len(many["bars"]), MAX_TERRITORIES)
        self.assertEqual(many["truncated"], 300 - MAX_TERRITORIES)


class SafeJsonTests(unittest.TestCase):
    def test_safe_json_neutralises_script_breakout(self):
        encoded = views3d.safe_json({"x": XSS, "y": "a & b < c > d"})
        self.assertNotIn("</script>", encoded)
        self.assertNotIn("<", encoded)
        self.assertNotIn(">", encoded)
        self.assertNotIn("&", encoded)
        self.assertEqual(json.loads(encoded)["x"], XSS)

    def test_safe_json_escapes_line_separators(self):
        encoded = views3d.safe_json({"x": "a\u2028b\u2029c"})
        self.assertNotIn("\u2028", encoded)
        self.assertNotIn("\u2029", encoded)
        self.assertEqual(json.loads(encoded)["x"], "a\u2028b\u2029c")


class ServiceAndPagesTests(unittest.TestCase):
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

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pages(self):
        return {
            "hub": views3d.hub_page(self.empereur, "csrf",
                                    self.svc.hub_summary(self.empereur)),
            "globe": views3d.globe_page(self.empereur, "csrf",
                                        self.svc.globe_data(self.empereur)),
            "hierarchie": views3d.hierarchy_page(
                self.empereur, "csrf",
                self.svc.hierarchy_data(self.empereur)),
            "regnes": views3d.reigns_page(
                self.empereur, "csrf", self.svc.reigns_data(self.empereur)),
            "relief": views3d.relief_page(
                self.empereur, "csrf", self.svc.relief_data(self.empereur)),
            "trone": views3d.throne_page(
                self.empereur, "csrf", self.svc.throne_data(self.empereur)),
        }

    def test_service_reads_real_seeded_tables(self):
        summary = self.svc.hub_summary(self.empereur)
        self.assertEqual(summary["departments"], 6)
        self.assertEqual(summary["territories"], 1)
        self.assertEqual(summary["reigns_documented"], 150)
        self.assertGreaterEqual(summary["reigns_validated"], 1)
        self.assertTrue(summary["chancellor_vacant"])
        globe = self.svc.globe_data(self.empereur)
        self.assertEqual(globe["markers"][0]["label"],
                         "Capitale — à définir")
        reigns = self.svc.reigns_data(self.empereur)
        self.assertEqual(len(reigns["points"]), 150)
        validated = [p for p in reigns["points"] if p["validated"]]
        self.assertTrue(any(p["number"] == 17 for p in validated))
        self.assertFalse(self.svc.relief_data(self.empereur)["sufficient"])

    def test_chancellor_occupied_from_personnel(self):
        now = iso(utcnow())
        self.db.execute(
            "INSERT INTO personnel(name, function, rank, status,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES ('Titulaire Réel', '', 'Grand Chancelier', 'Actif',"
            " ?, 'test', ?, 'test')", (now, now))
        data = self.svc.hierarchy_data(self.empereur)
        self.assertFalse(data["chancellor_vacant"])
        self.assertIn("Titulaire Réel",
                      next(n["label"] for n in data["nodes"]
                           if n["id"] == "chancelier"))
        throne = self.svc.throne_data(self.empereur)
        self.assertTrue(any("Titulaire Réel" in s["detail"]
                            for s in throne["screens"]))

    def test_permissions_enforced(self):
        class Nobody:
            def can(self, permission):
                return False
        for method in (self.svc.hub_summary, self.svc.globe_data,
                       self.svc.hierarchy_data, self.svc.reigns_data,
                       self.svc.relief_data, self.svc.throne_data):
            with self.assertRaises(Empire3DError):
                method(Nobody())
            with self.assertRaises(Empire3DError):
                method(None)
        # L'AGENT a les permissions de lecture réutilisées.
        self.assertEqual(len(self.svc.reigns_data(self.agent)["points"]),
                         150)

    def test_pages_fallback_accessibility_reduced_motion(self):
        for name, html in self.pages().items():
            if name == "hub":
                for path, _, _ in views3d.ROUTES_3D[1:]:
                    self.assertIn(f'href="{path}"', html)
                continue
            with self.subTest(page=name):
                # Repli 2D honnête + équivalent texte + noscript.
                self.assertIn("data-v3d-fallback", html)
                self.assertIn("WebGL n'est pas disponible", html)
                self.assertIn("repli 2D", html)
                self.assertIn("Équivalent texte de la scène", html)
                self.assertIn("data-v3d-select", html)
                self.assertIn("<noscript>", html)
                # Accessibilité : canvas focalisable, aria, panneau live.
                self.assertIn('tabindex="0"', html)
                self.assertIn('role="img"', html)
                self.assertIn("aria-label=", html)
                self.assertIn('aria-live="polite"', html)
                # Reduced-motion : JS et CSS.
                self.assertIn("prefers-reduced-motion: reduce", html)
                self.assertIn("autoRotate = !reduced", html)
                # Performance bornée : pause hors écran / onglet caché,
                # DPR plafonné, rAF.
                self.assertIn("IntersectionObserver", html)
                self.assertIn("visibilitychange", html)
                self.assertIn("requestAnimationFrame", html)
                self.assertIn("Math.min(2, window.devicePixelRatio", html)
                # Interactions requises.
                self.assertIn("pointermove", html)
                self.assertIn('"wheel"', html)
                self.assertIn("pinchDist", html)
                # Aucune ressource externe, aucun eval.
                self.assertNotIn("http://", html)
                self.assertNotIn("https://", html)
                self.assertNotIn("eval(", html)
                self.assertNotIn("<script src", html)
                self.assertNotIn("<link", html)

    def test_throne_controls_and_bounded_movement(self):
        html = self.pages()["trone"]
        for move in ("avant", "arriere", "gauche", "droite"):
            self.assertIn(f'data-v3d-move="{move}"', html)
        self.assertIn("Math.max(-4, Math.min(4, cam.x))", html)
        self.assertIn("Spectacle", html)
        self.assertIn("aucune donnée fictive", html)

    def test_xss_data_escaped_in_html_and_json(self):
        now = iso(utcnow())
        self.db.execute(
            "INSERT INTO territories(name, kind, governor, status, alert,"
            " notes, created_at, updated_at) VALUES (?, 'Gouvernement"
            " national', ?, 'À définir', ?, ?, ?, ?)",
            (XSS, XSS, XSS, XSS, now, now))
        self.db.execute(
            "UPDATE departments SET name = ? WHERE position = 1", (XSS,))
        self.db.execute(
            "UPDATE reigns SET name = ?, facts = ? WHERE number = 42",
            (XSS, XSS))
        for name, html in self.pages().items():
            with self.subTest(page=name):
                self.assertNotIn(XSS, html)
                self.assertNotIn("<img src=x", html)
                # Seuls les deux blocs script légitimes (JSON + moteur).
                if name != "hub":
                    self.assertEqual(html.count("<script"), 2)
                    self.assertEqual(html.count("</script>"), 2)
        globe = self.pages()["globe"]
        payload = re.search(r"data-v3d-data>(.*?)</script>", globe,
                            re.S).group(1)
        self.assertNotIn("<", payload)
        decoded = json.loads(payload)
        labels = [m["label"] for m in decoded["markers"]]
        self.assertIn(XSS, labels)  # donnée intacte, juste échappée

    def test_reigns_page_lists_all_150_in_text(self):
        html = self.pages()["regnes"]
        self.assertEqual(html.count("data-v3d-select="), 150)
        self.assertIn("Hugo Vargas", html)
        self.assertIn("À VÉRIFIER", html)
        self.assertIn("VALIDÉ", html)

    def test_relief_page_honest_when_insufficient(self):
        html = self.pages()["relief"]
        self.assertIn("Données encore insuffisantes", html)
        self.assertIn("Hauteur neutre", html)


if __name__ == "__main__":
    unittest.main()
