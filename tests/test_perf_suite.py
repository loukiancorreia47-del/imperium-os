"""Lanceur parallèle de la suite IMPERIUM OS (bibliothèque standard).

Pourquoi : la suite complète est lente parce qu'elle exerce le vrai
hachage PBKDF2 (600 000 itérations) et de vrais parcours web. On ne
touche NI au hachage de production, NI aux tests : on les répartit sur
plusieurs processus.

Usage (depuis la racine du projet) :

    python3 tests/test_perf_suite.py              # parallèle (défaut)
    python3 tests/test_perf_suite.py --jobs 4     # 4 processus
    python3 tests/test_perf_suite.py --serial     # référence série
    python3 tests/test_perf_suite.py --list       # groupes, sans lancer
    python3 tests/test_perf_suite.py --filter web # sous-ensemble
    python3 tests/test_perf_suite.py --slowest 25

Principes, pour ne rien affaiblir :

- **Aucun test supprimé, sauté ou modifié** : le lanceur découvre la
  même suite que ``unittest discover -s tests`` et rapporte échecs,
  erreurs, skips, échecs attendus et succès inattendus avec leurs
  tracebacks. Code de sortie non nul dès qu'un test échoue.
- **Granularité = classe de test** : tous les tests d'une classe
  restent dans le même processus, dans l'ordre de découverte, pour que
  ``setUpClass``/``tearDownClass`` (serveur web de test, base
  temporaire) gardent exactement leur sémantique série.
- **Équilibrage** : les classes sont soumises aux processus par poids
  décroissant (les plus lourdes d'abord, ordonnancement dynamique du
  ``multiprocessing.Pool``). Le poids initial est une heuristique
  (parcours web et identité = PBKDF2 réel) ; après un premier passage,
  les durées mesurées sont mises en cache (JSON dans le dossier
  temporaire du système, jamais dans ``data/`` ni dans le dépôt) et
  servent de poids exacts au passage suivant. ``--no-cache`` désactive.
- **Isolation** : chaque test crée déjà sa base temporaire et les
  serveurs de test écoutent sur un port éphémère (port 0) ; la
  parallélisation ne partage donc ni base, ni port, ni fichier.
- Le rapport final donne le temps mural, la somme des durées, les
  tests et modules les plus lents : c'est l'outil d'identification des
  tests lents, pas seulement un accélérateur.

Limites honnêtes : le gain dépend du nombre de cœurs et de la classe la
plus lourde (un parcours web monolithique ne se découpe pas sans
modifier les tests, ce que ce lanceur refuse de faire). Sur une machine
à 1 cœur, ``--serial`` reste la référence. Sous Windows, le démarrage
des processus (spawn) coûte plus cher ; le lanceur y fonctionne, le
gain y est à mesurer sur la machine de Sa Majesté.

Ce fichier est aussi un module de tests : ``unittest discover`` y
trouve les tests rapides de la logique de répartition (aucun PBKDF2,
aucune base). Le lanceur ne s'exécute que via ``__main__`` — jamais
pendant la découverte, donc aucune récursion.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import multiprocessing
import os
import sys
import tempfile
import time
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CACHE = os.path.join(tempfile.gettempdir(),
                             "imperium-os-test-timings.json")

# Poids heuristiques (secondes supposées par test) quand aucune durée
# mesurée n'est en cache. Les parcours web créent un compte EMPEREUR et
# enchaînent les connexions : PBKDF2 réel à chaque fois. L'identité et
# le coffre hachent aussi pour de vrai. Le reste est surtout SQLite.
_HEAVY_MODULES = ("test_web", "test_identity", "test_security",
                  "test_robustness", "test_loop2")


def heuristic_weight(test_id: str) -> float:
    module = test_id.split(".", 1)[0]
    if module.startswith("test_web") and module != "test_web_v55":
        return 12.0  # un seul test, mais tout le parcours + PBKDF2
    if any(module.startswith(prefix) for prefix in _HEAVY_MODULES):
        return 1.5
    return 0.35


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def group_by_class(test_ids):
    """Regroupe les identifiants par classe, ordre de découverte gardé.

    Retourne une liste de (clé_classe, [ids...]). La clé est
    ``module.Classe`` ; les ids gardent leur ordre d'origine.
    """
    groups = {}
    order = []
    for test_id in test_ids:
        key = test_id.rsplit(".", 1)[0]
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(test_id)
    return [(key, groups[key]) for key in order]


def group_weight(ids, timings):
    """Poids d'un groupe : durées mesurées si connues, heuristique sinon."""
    return sum(timings.get(test_id, heuristic_weight(test_id))
               for test_id in ids)


def order_groups(groups, timings):
    """Plus lourds d'abord : les processus libres prennent la suite,
    ce qui borne le temps mural par la classe la plus lourde plutôt
    que par un mauvais découpage statique."""
    return sorted(groups,
                  key=lambda item: group_weight(item[1], timings),
                  reverse=True)


def discover_ids(pattern="test_*.py", name_filter=""):
    loader = unittest.TestLoader()
    suite = loader.discover(TESTS_DIR, pattern=pattern,
                            top_level_dir=TESTS_DIR)
    ids = [test.id() for test in flatten(suite)]
    if name_filter:
        needle = name_filter.lower()
        ids = [test_id for test_id in ids if needle in test_id.lower()]
    return ids


def load_timings(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict):
            return {str(k): float(v) for k, v in data.items()
                    if isinstance(v, (int, float)) and v >= 0}
    except (OSError, ValueError):
        pass
    return {}


def save_timings(path, timings):
    """Écriture atomique du cache de durées (jamais bloquante)."""
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".",
                                   prefix=".imperium-timings-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(timings, handle, ensure_ascii=False, sort_keys=True)
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
    except OSError:
        pass  # le cache est un confort, pas une condition de réussite


class _RecordingResult(unittest.TestResult):
    """Résultat unittest qui chronomètre chaque test et sérialise les
    échecs pour les rapporter depuis un processus fils."""

    def __init__(self):
        super().__init__()
        self.records = []
        self._started = None
        self._current = None

    def startTest(self, test):
        super().startTest(test)
        self._started = time.perf_counter()
        self._current = {"id": test.id(), "status": "ok", "detail": ""}

    def _finish(self, status, detail=""):
        if self._current is None:
            return
        self._current["status"] = status
        self._current["detail"] = detail
        self._current["seconds"] = time.perf_counter() - self._started
        self.records.append(self._current)
        self._current = None

    def addSuccess(self, test):
        super().addSuccess(test)
        self._finish("ok")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._finish("failure", self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self._finish("error", self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._finish("skipped", str(reason))

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._finish("expected_failure",
                     self._exc_info_to_string(err, test))

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._finish("unexpected_success")


def run_group(payload):
    """Exécute une classe entière dans le processus courant.

    Fonction de premier niveau (picklable) pour multiprocessing.
    Retourne (clé, enregistrements, sortie capturée, durée du groupe).
    """
    key, ids = payload
    if TESTS_DIR not in sys.path:
        sys.path.insert(0, TESTS_DIR)
    started = time.perf_counter()
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for test_id in ids:
        suite.addTests(loader.loadTestsFromName(test_id))
    result = _RecordingResult()
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured), \
            contextlib.redirect_stderr(captured):
        suite.run(result)
    return key, result.records, captured.getvalue(), \
        time.perf_counter() - started


def summarize(records):
    counts = {"ok": 0, "failure": 0, "error": 0, "skipped": 0,
              "expected_failure": 0, "unexpected_success": 0}
    for record in records:
        counts[record["status"]] = counts.get(record["status"], 0) + 1
    return counts


def slowest(records, limit):
    return sorted(records, key=lambda r: r.get("seconds", 0.0),
                  reverse=True)[:limit]


def module_totals(records):
    totals = {}
    for record in records:
        module = record["id"].split(".", 1)[0]
        totals[module] = totals.get(module, 0.0) + record.get("seconds", 0.0)
    return sorted(totals.items(), key=lambda item: item[1], reverse=True)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Suite IMPERIUM OS en parallèle (stdlib, sans "
                    "affaiblir aucun test ni le hachage réel).")
    parser.add_argument("--jobs", type=int, default=0,
                        help="processus (défaut : min(4, cœurs))")
    parser.add_argument("--serial", action="store_true",
                        help="un seul processus, référence de mesure")
    parser.add_argument("--pattern", default="test_*.py",
                        help="motif de découverte (défaut test_*.py)")
    parser.add_argument("--filter", default="",
                        help="ne lancer que les ids contenant ce texte")
    parser.add_argument("--list", action="store_true",
                        help="lister les groupes et poids, sans lancer")
    parser.add_argument("--slowest", type=int, default=15,
                        help="nombre de tests lents affichés (défaut 15)")
    parser.add_argument("--timings-cache", default=DEFAULT_CACHE,
                        help="cache JSON des durées mesurées")
    parser.add_argument("--no-cache", action="store_true",
                        help="ignorer et ne pas écrire le cache de durées")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    timings = {} if args.no_cache else load_timings(args.timings_cache)
    ids = discover_ids(args.pattern, args.filter)
    if not ids:
        print("Aucun test découvert (filtre ou motif trop restrictif).")
        return 2
    groups = order_groups(group_by_class(ids), timings)
    jobs = 1 if args.serial else (args.jobs or min(4, os.cpu_count() or 1))
    jobs = max(1, min(jobs, len(groups)))

    if args.list:
        print(f"{len(ids)} tests, {len(groups)} classes, "
              f"poids estimé total "
              f"{sum(group_weight(g[1], timings) for g in groups):.1f} s")
        for key, group_ids in groups:
            print(f"  {group_weight(group_ids, timings):7.2f} s  "
                  f"{len(group_ids):3d} tests  {key}")
        return 0

    print(f"IMPERIUM OS — {len(ids)} tests, {len(groups)} classes, "
          f"{jobs} processus"
          + (" (série, référence)" if jobs == 1 else "") + "…",
          flush=True)
    started = time.perf_counter()
    outcomes = []
    if jobs == 1:
        outcomes = [run_group(group) for group in groups]
    else:
        with multiprocessing.Pool(processes=jobs) as pool:
            for outcome in pool.imap_unordered(run_group, groups):
                outcomes.append(outcome)
                key, records, _out, seconds = outcome
                bad = sum(1 for r in records
                          if r["status"] in ("failure", "error",
                                             "unexpected_success"))
                print(f"  [{len(outcomes)}/{len(groups)}] {key} : "
                      f"{len(records)} tests, {seconds:.1f} s"
                      + (f", {bad} EN ÉCHEC" if bad else ""), flush=True)
    wall = time.perf_counter() - started

    records = [record for _key, group_records, _out, _s in outcomes
               for record in group_records]
    counts = summarize(records)
    total = sum(record.get("seconds", 0.0) for record in records)

    for _key, group_records, output, _s in outcomes:
        for record in group_records:
            if record["status"] in ("failure", "error",
                                    "unexpected_success"):
                print(f"\n=== {record['status'].upper()} : {record['id']} ===")
                print(record["detail"].rstrip())
                if output.strip():
                    print("--- sortie capturée du groupe (fin) ---")
                    print("\n".join(output.splitlines()[-30:]))

    if not args.no_cache:
        merged = dict(timings)
        merged.update({r["id"]: r.get("seconds", 0.0) for r in records})
        save_timings(args.timings_cache, merged)

    print(f"\nRésultat : {counts['ok']} OK, {counts['failure']} échecs, "
          f"{counts['error']} erreurs, {counts['skipped']} ignorés, "
          f"{counts['expected_failure']} échecs attendus, "
          f"{counts['unexpected_success']} succès inattendus "
          f"({len(records)} tests rapportés).")
    print(f"Temps mural : {wall:.1f} s · somme des durées des tests : "
          f"{total:.1f} s"
          + (f" · parallélisme effectif ≈ ×{total / wall:.2f} "
             "(estimation : la somme inclut les attentes)"
             if jobs > 1 and wall > 0 else ""))
    if args.slowest > 0:
        print(f"\nTests les plus lents (top {args.slowest}) :")
        for record in slowest(records, args.slowest):
            print(f"  {record.get('seconds', 0.0):7.2f} s  {record['id']}")
        print("\nModules les plus lents (somme des tests) :")
        for module, seconds in module_totals(records)[:10]:
            print(f"  {seconds:7.2f} s  {module}")
    failed = counts["failure"] + counts["error"] \
        + counts["unexpected_success"]
    print("\nSUITE VERTE." if not failed else "\nSUITE EN ÉCHEC.")
    return 0 if not failed else 1


# ------------------------------------------------------------------ tests
# Tests rapides de la logique de répartition. Aucun PBKDF2, aucune base :
# ils ne doivent jamais ralentir la suite qu'ils accélèrent.

class TestRepartition(unittest.TestCase):
    def test_classe_jamais_decoupee_et_ordre_garde(self):
        ids = ["test_a.ClasseUn.test_1", "test_b.ClasseDeux.test_1",
               "test_a.ClasseUn.test_2", "test_a.Autre.test_1"]
        groups = dict(group_by_class(ids))
        self.assertEqual(groups["test_a.ClasseUn"],
                         ["test_a.ClasseUn.test_1",
                          "test_a.ClasseUn.test_2"])
        self.assertEqual(len(groups), 3)

    def test_groupes_lourds_dabord(self):
        groups = [("test_x.Legere", ["test_x.Legere.test_1"]),
                  ("test_web.Lourde", ["test_web.Lourde.test_1"])]
        ordered = order_groups(groups, {})
        self.assertEqual(ordered[0][0], "test_web.Lourde")

    def test_durees_mesurees_priment_sur_heuristique(self):
        groups = [("test_web.Lourde", ["test_web.Lourde.test_1"]),
                  ("test_x.Legere", ["test_x.Legere.test_1"])]
        timings = {"test_web.Lourde.test_1": 0.01,
                   "test_x.Legere.test_1": 9.0}
        self.assertEqual(order_groups(groups, timings)[0][0],
                         "test_x.Legere")

    def test_heuristique_positive(self):
        for test_id in ("test_web.Flux.test_tout", "test_identity.A.test_b",
                        "test_v5.A.test_b"):
            self.assertGreater(heuristic_weight(test_id), 0)

    def test_cache_durees_aller_retour(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "timings.json")
            save_timings(path, {"test_a.A.test_1": 1.25})
            self.assertEqual(load_timings(path),
                             {"test_a.A.test_1": 1.25})
            self.assertEqual(load_timings(os.path.join(tmp, "absent.json")),
                             {})

    def test_resume_et_plus_lents(self):
        records = [
            {"id": "test_a.A.test_1", "status": "ok", "seconds": 2.0},
            {"id": "test_a.A.test_2", "status": "failure", "seconds": 5.0},
            {"id": "test_b.B.test_1", "status": "skipped", "seconds": 0.1},
        ]
        counts = summarize(records)
        self.assertEqual((counts["ok"], counts["failure"],
                          counts["skipped"]), (1, 1, 1))
        self.assertEqual(slowest(records, 1)[0]["id"], "test_a.A.test_2")
        self.assertEqual(module_totals(records)[0], ("test_a", 7.0))

    def test_enregistrement_echec_et_skip(self):
        class _Echantillon(unittest.TestCase):
            def test_ok(self):
                pass

            def test_ko(self):
                self.fail("exprès")

            @unittest.skip("raison")
            def test_ignore(self):
                pass

        result = _RecordingResult()
        unittest.TestLoader().loadTestsFromTestCase(_Echantillon).run(result)
        by_status = {r["status"] for r in result.records}
        self.assertEqual(by_status, {"ok", "failure", "skipped"})
        failure = next(r for r in result.records
                       if r["status"] == "failure")
        self.assertIn("exprès", failure["detail"])
        self.assertGreaterEqual(failure["seconds"], 0)

    def test_options_cli(self):
        args = build_parser().parse_args(["--jobs", "4", "--slowest", "5"])
        self.assertEqual((args.jobs, args.slowest, args.serial),
                         (4, 5, False))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrompu par Sa Majesté.")
        raise SystemExit(130)
