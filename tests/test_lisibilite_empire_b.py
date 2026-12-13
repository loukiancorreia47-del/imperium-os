"""Lisibilité empire B : docstrings et défauts réels corrigés.

Périmètre : empire65, empire70, empire75, empire80_core,
empire80_admin, empire3d. Chaque test ci-dessous correspond à un
défaut constaté avant correction (valeur sale qui plantait en
OverflowError, doublon d'id 3D, JSON invalide, cosinus faux) ou
au contrat de lisibilité (docstring française sur chaque fonction
publique et chaque module). Aucun réseau, aucune base dans data/ :
seules des bases SQLite en mémoire sont utilisées.
"""
import ast
import json
import math
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import (  # noqa: E402
    empire3d, empire65, empire70, empire75, empire80_admin,
    empire80_core)

MODULES = (empire65, empire70, empire75, empire80_core,
           empire80_admin, empire3d)
INF = float("inf")
NAN = float("nan")


class FakeUser:
    """Utilisateur minimal actif, rôle EMPEREUR par défaut."""

    def __init__(self, role="EMPEREUR", user_id=1):
        self.id = user_id
        self.role = role
        self.is_active = True
        self.username = "empereur"

    def can(self, permission):
        return True


class TestDocstrings(unittest.TestCase):
    """Contrat de lisibilité : tout est documenté en français."""

    def test_modules_documentes_en_francais_simple(self):
        for module in MODULES:
            with self.subTest(module=module.__name__):
                self.assertTrue(module.__doc__)
                self.assertIn("En résumé, pour un lecteur non "
                              "technique", module.__doc__)

    def test_fonctions_publiques_documentees(self):
        for module in MODULES:
            path = module.__file__
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            missing = [node.name for node in ast.walk(tree)
                       if isinstance(node, (ast.FunctionDef,
                                            ast.AsyncFunctionDef))
                       and not node.name.startswith("_")
                       and not ast.get_docstring(node)]
            with self.subTest(module=module.__name__):
                self.assertEqual(missing, [])


class TestBornesSansPlantation(unittest.TestCase):
    """_bounded_int : infini/booléen ne plantent plus, défaut rendu."""

    def test_infini_et_booleen_rendent_le_defaut(self):
        for module in MODULES:
            if not hasattr(module, "_bounded_int"):
                continue
            for value in (INF, -INF, NAN, True, False, "abc", None):
                with self.subTest(module=module.__name__, value=value):
                    self.assertEqual(
                        module._bounded_int(value, 7, 0, 100), 7)

    def test_valeurs_normales_inchangees(self):
        for module in MODULES:
            if not hasattr(module, "_bounded_int"):
                continue
            with self.subTest(module=module.__name__):
                self.assertEqual(module._bounded_int("12", 7, 0, 100), 12)
                self.assertEqual(module._bounded_int(3.9, 7, 0, 100), 3)
                self.assertEqual(module._bounded_int(999, 7, 0, 100), 100)
                self.assertEqual(module._bounded_int(-5, 7, 0, 100), 0)


class TestEmpire65(unittest.TestCase):
    def test_cosinus_vecteurs_opposes_tres_grands(self):
        # Avant : débordement inf/inf -> NaN -> borné à 1.0, soit
        # l'inverse de la vraie similarité.
        self.assertAlmostEqual(
            empire65.cosine_similarity([-1e308], [1e308]), -1.0)
        self.assertAlmostEqual(
            empire65.cosine_similarity([1e308, 1e308],
                                       [1e308, 1e308]), 1.0)
        self.assertAlmostEqual(
            empire65.cosine_similarity([1e308, 0], [0, 1e308]), 0.0)

    def test_cosinus_cas_normaux_inchanges(self):
        self.assertAlmostEqual(
            empire65.cosine_similarity([1, 0], [1, 0]), 1.0)
        self.assertEqual(empire65.cosine_similarity([], []), 0.0)
        self.assertEqual(empire65.cosine_similarity([NAN], [1]), 0.0)

    def test_embed_refuse_une_chaine(self):
        # Avant : « texte » était itéré caractère par caractère.
        embedder = empire65.OllamaEmbedder(
            transport=lambda url, payload, timeout: {})
        with self.assertRaises(empire65.V65Error):
            embedder.embed("texte")

    def test_timeout_non_fini_ou_booleen(self):
        for timeout in (NAN, INF, -INF, True, "abc"):
            with self.subTest(timeout=timeout):
                embedder = empire65.OllamaEmbedder(timeout=timeout)
                self.assertEqual(embedder.timeout,
                                 empire65.EMBED_TIMEOUT_DEFAULT)
        self.assertEqual(
            empire65.OllamaEmbedder(timeout=2).timeout, 2.0)


class TestEmpire70(unittest.TestCase):
    SPEC = {"logic": "all",
            "conditions": [{"field": "x", "op": ">", "value": 1}]}

    def test_evaluate_spec_metrique_sale(self):
        # Avant : ValueError/OverflowError/TypeError selon la valeur.
        for metrics in ({"x": "abc"}, {"x": INF}, {"x": None},
                        {"x": True}, {}, None, "pas un dict"):
            with self.subTest(metrics=metrics):
                self.assertFalse(
                    empire70.V70Service.evaluate_spec(self.SPEC, metrics))

    def test_evaluate_spec_cas_normal_inchange(self):
        self.assertTrue(
            empire70.V70Service.evaluate_spec(self.SPEC, {"x": 5}))

    def test_set_quota_limite_invalide(self):
        # Sans base : la validation rejette avant tout accès disque.
        service = object.__new__(empire70.V70Service)
        for limit in (INF, NAN, True, "abc"):
            with self.subTest(limit=limit):
                with self.assertRaises(empire70.V70Error):
                    service.set_quota(FakeUser(), "global", limit)


class TestEmpire75(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        empire75.ensure_schema(self.conn)
        self.conn.execute(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, role TEXT,"
            " is_active INTEGER)")
        self.conn.execute(
            "CREATE TABLE official_documents (id INTEGER PRIMARY KEY,"
            " number TEXT, title TEXT)")
        self.conn.execute("INSERT INTO users VALUES (1, 'EMPEREUR', 1)")
        self.conn.execute(
            "INSERT INTO official_documents VALUES (1, 'DEC-1', 'Titre')")
        self.user = FakeUser()

    def test_signataires_invalides(self):
        # Avant : « 12 » devenait les signataires 1 et 2, True le
        # compte 1, infini plantait en OverflowError.
        for signer_ids in ("12", [True], [INF], [NAN], ["abc"]):
            with self.subTest(signer_ids=signer_ids):
                with self.assertRaises(empire75.V75Error):
                    empire75.create_signature_circuit(
                        self.conn, self.user, 1, signer_ids)

    def test_delegation_duree_invalide(self):
        for hours in (INF, NAN, True, "abc"):
            with self.subTest(hours=hours):
                with self.assertRaises(empire75.V75Error):
                    empire75.create_delegation(
                        self.conn, self.user, 2, "templates.use", hours)


class TestEmpire80Core(unittest.TestCase):
    def test_delegation80_duree_invalide(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        user = FakeUser()
        for hours, starts in ((INF, 0), (NAN, 0), (24, INF),
                              (24, True)):
            with self.subTest(hours=hours, starts=starts):
                with self.assertRaises(empire80_core.V80Error):
                    empire80_core.create_delegation80(
                        conn, user, 2, ["v80.view"], hours,
                        starts_in_hours=starts)

    def test_daily_series_compteur_sale(self):
        # Avant : OverflowError/ValueError sur compteur non entier.
        series = empire80_core.daily_series(
            {"2026-12-13": INF, "2026-12-12": "abc",
             "2026-12-11": True, "2026-12-10": 3},
            days=4, end="2026-12-13")
        self.assertEqual(series["data"], [3, 0, 0, 0])
        self.assertEqual(series["total"], 3)

    def test_chart_payload_json_valide(self):
        # Avant : Infinity/NaN dans le JSON, donc JSON invalide.
        payload = empire80_core.chart_payload(
            ["a", "b", "c", "d"],
            [{"label": "x",
              "data": [INF, NAN, True, 2.5]}])
        self.assertEqual(payload["datasets"][0]["data"],
                         [0, 0, 0, 2.5])
        json.dumps(payload, allow_nan=False)  # ne doit pas lever
        self.assertTrue(math.isfinite(payload["total"]))

    def test_chart_payload_cas_normal_inchange(self):
        payload = empire80_core.chart_payload(
            ["a", "b"], [{"label": "x", "data": [1, 2]}])
        self.assertEqual(payload["datasets"][0]["data"], [1, 2])
        self.assertEqual(payload["total"], 3)


class TestEmpire80Admin(unittest.TestCase):
    def test_retention_duree_invalide(self):
        # Avant : True valait 1 jour, infini plantait en
        # OverflowError au lieu de l'erreur métier.
        for days in (INF, NAN, True, "abc"):
            with self.subTest(days=days):
                with self.assertRaises(empire80_admin.V80AdminError):
                    empire80_admin.set_retention_policy(
                        None, FakeUser(), "sessions_expirees", days,
                        "purger")


class TestEmpire3d(unittest.TestCase):
    def test_unique_ids_sans_collision_avec_suffixe_existant(self):
        # Avant : [a, a, a-2] devenait [a, a-2, a-2], doublon réel.
        items = [{"id": "a"}, {"id": "a"}, {"id": "a-2"}]
        result = [item["id"] for item in empire3d._unique_ids(items)]
        self.assertEqual(len(result), len(set(result)))
        self.assertEqual(result[0], "a")
        self.assertEqual(result[2], "a-2")

    def test_unique_ids_cas_normaux_inchanges(self):
        items = [{"id": "a"}, {"id": "a"}, {"id": "a"}]
        self.assertEqual(
            [i["id"] for i in empire3d._unique_ids(items)],
            ["a", "a-2", "a-3"])
        items = [{"id": "x"}, {"id": "y"}]
        self.assertEqual(
            [i["id"] for i in empire3d._unique_ids(items)], ["x", "y"])


if __name__ == "__main__":
    unittest.main()
