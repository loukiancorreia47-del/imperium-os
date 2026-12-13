"""Tests 3D V7.5 : fluidité, interactions utiles, robustesse.

- Génération des données : valeurs sales (texte, inf/NaN, positions
  mixtes) sans crash ni JSON non fini, id uniques, compteurs SQL
  exacts au-delà des plafonds d'affichage, liens vers les fiches.
- JS servi : syntaxe vérifiée par node --check si disponible,
  allocations par frame supprimées du chemin chaud (matrices et
  tampons réutilisés, emplacements en cache), culling étiquettes,
  qualité adaptative selon FPS mesuré, pause onglet caché/hors
  écran, sélection clavier, infobulles textContent, lien fiche,
  prefers-reduced-motion dynamique, aucun asset externe.
- Pages : infobulle/runtime présents, href dangereux filtrés,
  XSS échappé.

Base temporaire hors data/, nettoyée après chaque test.
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import views3d, web3d
from imperium_os.db import Database, iso, utcnow
from imperium_os.empire3d import (
    Empire3DService, audit_day_bars, data_visualization, economy_bars,
    estimate_vertices, globe_markers, grid_position, helix_position,
    hierarchy_graph, maintenance_bars, relief_with_activity,
    symbolic_sphere_positions)
from imperium_os.hardening75 import find_inline_handlers, find_unsafe_hrefs
from imperium_os.identity import IdentityService

XSS = '</script><script>alert("x")</script><img src=x onerror=alert(1)>'


def dept(position, name=None):
    return {"id": position, "position": position,
            "name": name or f"Département {position}",
            "director": "", "description": "Attributions.",
            "status": "À retrouver"}


class TestDonneesRobustes(unittest.TestCase):
    def test_geometrie_entrees_sales(self):
        self.assertEqual(symbolic_sphere_positions("abc"), [])
        positions = symbolic_sphere_positions(3, radius=float("nan"))
        self.assertEqual(len(positions), 3)
        json.dumps(positions, allow_nan=False)
        for pos in (helix_position("abc"), helix_position(10 ** 9),
                    grid_position("x", "y"), grid_position(-5, 0)):
            for value in pos.values():
                self.assertTrue(math.isfinite(value))

    def test_economie_inf_nan_texte_sans_crash_ni_faux_chiffre(self):
        data = economy_bars([
            {"id": 1, "name": "Trésor", "kind": "Trésor",
             "balance": float("inf"), "entries": "x"},
            {"id": 2, "name": "Budget", "kind": "Budget",
             "balance": "abc", "entries": None},
            {"id": 3, "name": "Budget 2", "kind": "Budget",
             "balance": float("nan"), "entries": 2},
            {"id": 3, "name": "Doublon id", "kind": "Budget",
             "balance": -50, "entries": 1},
        ])
        json.dumps(data, allow_nan=False)  # JSON navigateur sûr
        self.assertIn("non fini", data["bars"][0]["detail"])
        ids = [b["id"] for b in data["bars"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(b["href"] == "/economy"
                            for b in data["bars"]))
        for bar in data["bars"]:
            self.assertTrue(0 < bar["height"] <= 3.2)

    def test_positions_mixtes_et_ids_dupliques_globe(self):
        data = globe_markers(
            [{"position": "abc", "name": "D1"}, dept(1), dept(1)],
            [{"id": 5, "name": "T1", "kind": "X"},
             {"id": 5, "name": "T2", "kind": "Y"}])
        ids = [m["id"] for m in data["markers"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(m["href"].startswith("/")
                            for m in data["markers"]))

    def test_relief_maintenance_audit_valeurs_sales(self):
        relief = relief_with_activity(
            [{"id": 1, "name": "T", "kind": "X", "alert": "",
              "governor": "", "status": "", "notes": ""}],
            [dept(1)], {1: "abc"},
            decisions={"total": "x", "validees": None,
                       "a_verifier": float("inf")},
            audit_recent="beaucoup")
        json.dumps(relief, allow_nan=False)
        maintenance = maintenance_bars(
            [{"id": 1, "name": "Machine", "criticality": "???",
              "status": "En panne", "code": "", "location": "",
              "next_service": ""}], {1: "abc"})
        self.assertEqual(maintenance["bars"][0]["href"], "/maintenance")
        activity = audit_day_bars([("2026-01-01", "abc"),
                                   ("2026-01-02", -10)])
        self.assertEqual([b["value"] for b in activity["bars"]], [0, 0])
        viz = data_visualization(
            economy_bars([]), None, {"bars": [], "truncated": "x"})
        self.assertEqual(viz["sections"]["activite"]["truncated"], 0)
        self.assertGreaterEqual(estimate_vertices({"bars": "pas-une-liste"}), 0)
        hierarchy = hierarchy_graph([dept(1)])
        self.assertTrue(all(n["href"].startswith("/")
                            for n in hierarchy["nodes"]))


class ServiceBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="imperium-3d75-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = Database(os.path.join(self.tmp, "t.db"))
        self.identity = IdentityService(self.db)
        self.empereur = self.identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.service = Empire3DService(self.db)
        self.now = iso(utcnow())


class TestServiceCompteurs(ServiceBase):
    def test_compteurs_exact_au_dela_des_plafonds(self):
        for i in range(170):
            self.db.execute(
                "INSERT INTO territories(name, kind, status, created_at,"
                " updated_at) VALUES (?, 'Gouvernement national',"
                " 'À définir', ?, ?)", (f"Territoire {i}", self.now,
                                        self.now))
        summary = self.service.hub_summary(self.empereur)
        # Total réel, pas la longueur de la liste plafonnée (160).
        self.assertGreaterEqual(summary["territories"], 170)
        throne = self.service.throne_data(self.empereur)
        territoires = next(s for s in throne["screens"]
                           if s["id"] == "ecran-territoires")
        self.assertIn(str(summary["territories"]), territoires["detail"])
        self.assertTrue(all(s["href"].startswith("/")
                            for s in throne["screens"]))

    def test_solde_infini_en_base_page_donnees_sans_crash(self):
        account = self.db.execute(
            "INSERT INTO economy_accounts(name, kind, created_at)"
            " VALUES ('Trésor', 'Trésor', ?)", (self.now,))
        self.db.execute(
            "INSERT INTO economy_entries(account_id, amount, label,"
            " created_at) VALUES (?, 9e999, 'infini', ?)",
            (account, self.now))
        data = self.service.data_data(self.empereur)
        html = views3d.data_page(self.empereur, "csrf", data)
        self.assertIn("non fini", html)
        json.dumps(data, allow_nan=False)


class TestPagesEtJs(unittest.TestCase):
    def _globe_html(self):
        data = globe_markers([dept(1, XSS)],
                             [{"id": 1, "name": XSS, "kind": "Capitale",
                               "governor": "", "status": "", "alert": "",
                               "notes": XSS}])
        data["perf"] = {"generation_ms": 1, "generation_budget_ms": 1000,
                        "estimated_vertices": 10, "vertex_budget": 8192}
        return views3d.globe_page(None, "csrf", data,
                                  notice=XSS, error=XSS)

    def test_page_infobulle_runtime_clavier_et_xss(self):
        html = self._globe_html()
        self.assertIn("data-v3d-tooltip", html)
        self.assertIn("data-v3d-runtime", html)
        self.assertIn("data-v3d-panel-link", html)
        self.assertIn("Sélection au clavier", html)
        self.assertIn("Ouvrir la fiche correspondante", html)
        self.assertNotIn("<script>alert", html)
        self.assertEqual(find_inline_handlers(html), [])
        # Aucun asset externe : ni src=, ni http(s) dans la page 3D.
        self.assertNotIn("src=\"http", html)
        self.assertNotIn("href=\"http", html)
        for href in find_unsafe_hrefs(html):
            self.fail(f"href dangereux servi : {href}")

    def test_href_javascript_filtre_dans_scene(self):
        html = views3d._scene(
            "globe", {}, [{"id": "x", "label": "X", "detail": "d",
                           "href": "javascript:alert(1)"}],
            "aria", "hint")
        self.assertNotIn("javascript:", html)

    def test_reduced_motion_css_complet(self):
        self.assertIn(
            ".v3d,.v3d-wrap *,.v3d-controls *{animation:none!important",
            views3d._CSS3D)

    def test_js_syntaxe_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node indisponible")
        js = re.search(
            r'<script nonce="__IMPERIUM_CSP_NONCE__">(.*)</script>',
            views3d._JS3D, re.S).group(1)
        with tempfile.NamedTemporaryFile(
                "w", suffix=".js", delete=False) as handle:
            handle.write(js)
            path = handle.name
        try:
            result = subprocess.run([node, "--check", path],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        finally:
            os.unlink(path)

    def test_js_chemin_chaud_sans_allocations_par_frame(self):
        js = views3d._JS3D
        # Matrices et tampons réutilisés, emplacements GL en cache.
        for marker in ("new Float32Array(16)", "multiplyInto",
                       "glLoc", "bufferSubData", "haloData",
                       "gl.STATIC_DRAW"):
            self.assertIn(marker, js)
        # Plus de reconstruction du tableau points ni de recherche
        # d'emplacement à chaque frame.
        self.assertNotIn("var arr = []", js)
        draw_gl = js[js.index("function drawGL"):js.index("function draw2D")]
        self.assertNotIn("getAttribLocation", draw_gl)
        self.assertNotIn("getUniformLocation", draw_gl)
        self.assertNotIn("new Float32Array", draw_gl)
        # getBoundingClientRect seulement resize/pointeur, pas par
        # étiquette ni par point projeté.
        self.assertLessEqual(js.count("getBoundingClientRect"), 4)
        project = js[js.index("function project"):
                     js.index("function globeOccluded")]
        self.assertNotIn("getBoundingClientRect", project)

    def test_js_qualite_adaptative_culling_pause(self):
        js = views3d._JS3D
        for marker in ("QUALITY_DPR", "frameEma", "applyQuality",
                       "data-v3d-quality", "labelCap", "globeOccluded",
                       "cancelAnimationFrame", "visibilitychange",
                       "IntersectionObserver", "document.hidden",
                       "images/s"):
            self.assertIn(marker, js)
        # Pause réelle : stopLoop annule le rAF en attente.
        self.assertIn("function stopLoop()", js)
        self.assertIn("if (document.hidden) { stopLoop();", js)

    def test_js_interactions_clavier_infobulle_lien(self):
        js = views3d._JS3D
        for marker in ('key === "["', 'key === "]"', '"PageDown"',
                       '"Home"', '"End"', '"Escape"', '"Enter"',
                       "selectByOffset", "clearSelection",
                       "showTooltip", "tooltip.textContent",
                       "panelLink.href", "safeHref",
                       'motionQuery.addEventListener("change"'):
            self.assertIn(marker, js)
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("eval(", js)
        self.assertNotIn("document.write", js)
        # Respect reduced-motion conservé (assertions historiques).
        self.assertIn("autoRotate = !reduced", js)
        self.assertIn("if (reduced)", js)
        self.assertIn("MAX_VERTICES = 8192", js)


class FakeHandler:
    def __init__(self):
        self.pages = []
        self.forbidden_calls = 0

    def page(self, user, csrf, title, body):
        self.pages.append((title, body))

    def forbidden(self, user):
        self.forbidden_calls += 1


class TestWeb3d(ServiceBase):
    def test_routes_permissions_et_types_sales(self):
        handler = FakeHandler()
        app = type("App", (), {"db": self.db, "v3d": None})()
        self.assertTrue(web3d.handle_get(
            app, handler, self.empereur, "csrf", "/3d/globe",
            {"notice": ["pas", "une", "chaîne"], "erreur": 42}, {}))
        self.assertEqual(len(handler.pages), 1)
        self.assertFalse(web3d.handle_get(
            app, handler, self.empereur, "csrf", "/3d/../etc", {}, {}))
        self.assertFalse(web3d.handle_get(
            app, handler, self.empereur, "csrf", None, {}, {}))
        self.assertTrue(web3d.handle_get(
            app, handler, None, "csrf", "/3d/globe", {}, {}))
        self.assertEqual(handler.forbidden_calls, 1)
        self.assertFalse(web3d.handle_post(
            app, handler, self.empereur, "csrf", "/3d/globe", {}))


if __name__ == "__main__":
    unittest.main()
