"""Tests V5.5 cœur (db / empire30 / modules) : recherche mémoire indexée,
transactions multi-étapes, pagination bornée, performance anti N+1,
intégrité au démarrage.

Rapidité : aucun PBKDF2 réel — l'acteur est construit directement et la
ligne users porte un hash factice au format valide. La sécurité de
production (600 000 itérations, security.py hors domaine) est inchangée ;
ces tests ne s'authentifient jamais par mot de passe.
Base temporaire hors data/ (mémoire ou TemporaryDirectory).
"""
import hashlib
import hmac
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.db import Database, normalize_text, validate_pagination
from imperium_os.empire30 import V3Error, V3Service
from imperium_os.identity import User
from imperium_os.modules import EmpireService, ModuleError

NOW = "2026-12-13T00:00:00+00:00"
DUMMY_HASH = ("pbkdf2_sha256$600000$AAAAAAAAAAAAAAAAAAAAAA==$"
              "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")


def make_user(user_id=1, username="empereur", role="EMPEREUR"):
    return User(id=user_id, username=username, display_name="Sa Majesté",
                role=role, is_active=True, created_at=NOW,
                last_login_at=None)


class CoreBase(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.empire = EmpireService(self.db)
        self.v3 = V3Service(self.db, self.empire)
        self.emperor = make_user()
        self.agent = make_user(2, "agent1", "AGENT")
        # Ligne users sans PBKDF2 (FK/audit), jamais d'authentification.
        self.db.execute(
            "INSERT INTO users(id, username, display_name, password_hash,"
            " role, created_at) VALUES (1, 'empereur', 'Sa Majesté', ?,"
            " 'EMPEREUR', ?)", (DUMMY_HASH, NOW))

    def count(self, sql, params=()):
        return self.db.count(sql, params)

    def signed_payload(self, payload):
        payload = {"format": "imperium-pont/1", **payload}
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        payload["hash"] = hashlib.sha256(canonical.encode()).hexdigest()
        payload["signature"] = hmac.new(
            self.v3.bridge_key(self.emperor).encode(), canonical.encode(),
            hashlib.sha256).hexdigest()
        return json.dumps(payload)


class TestTransactions(CoreBase):
    def test_rollback_complet_audit_compris(self):
        with self.assertRaises(RuntimeError):
            with self.db.transaction():
                self.db.execute(
                    "INSERT INTO notes(title, created_at, updated_at)"
                    " VALUES ('perdue', ?, ?)", (NOW, NOW))
                self.db.audit("test.rollback", 1, "empereur", "ne doit"
                              " pas survivre")
                raise RuntimeError("échec simulé")
        self.assertEqual(self.count("SELECT COUNT(*) FROM notes"), 0)
        self.assertEqual(self.count(
            "SELECT COUNT(*) FROM audit_log WHERE event = 'test.rollback'"),
            0)

    def test_savepoint_imbrique(self):
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO notes(title, created_at, updated_at)"
                " VALUES ('a', ?, ?)", (NOW, NOW))
            with self.assertRaises(RuntimeError):
                with self.db.transaction():
                    self.db.execute(
                        "INSERT INTO notes(title, created_at, updated_at)"
                        " VALUES ('b', ?, ?)", (NOW, NOW))
                    raise RuntimeError("échec interne")
            self.db.execute(
                "INSERT INTO notes(title, created_at, updated_at)"
                " VALUES ('c', ?, ?)", (NOW, NOW))
        titles = [r[0] for r in self.db.query(
            "SELECT title FROM notes ORDER BY id")]
        self.assertEqual(titles, ["a", "c"])

    def test_ecriture_module_atomique_si_audit_echoue(self):
        original_audit = self.db.audit

        def broken_audit(*args, **kwargs):
            raise RuntimeError("audit indisponible (test)")

        self.db.audit = broken_audit
        try:
            with self.assertRaises(RuntimeError):
                self.empire.create_decision(
                    self.emperor, "Décision perdue", "2026-12-13", "corps",
                    "VALIDÉ", "Sa Majesté")
        finally:
            self.db.audit = original_audit
        self.assertEqual(self.empire.list_decisions(self.emperor), [])

    def test_pont_import_rollback_sur_date_invalide(self):
        payload = self.signed_payload({"decisions": [
            {"title": "Valide d'abord", "decision_date": "2026-12-13",
             "body": "ok", "status": "VALIDÉ"},
            {"title": "Date cassée", "decision_date": "13/12/2026",
             "body": "boom", "status": "VALIDÉ"},
        ]})
        with self.assertRaises(ModuleError):
            self.v3.bridge_import(self.emperor, payload)
        # Tout ou rien : même la première décision a été annulée.
        self.assertEqual(self.count("SELECT COUNT(*) FROM decisions"), 0)
        self.assertEqual(self.count(
            "SELECT COUNT(*) FROM bridge_exchanges"
            " WHERE direction = 'import'"), 0)

    def test_action_preparee_echec_sans_ecriture_partielle(self):
        class ExplodingControl:
            def __init__(self, empire, emperor):
                self.empire, self.emperor = empire, emperor

            def create_official(self, actor, kind, title, recipient, body,
                                ip=""):
                # Écriture partielle puis échec : le savepoint doit
                # l'annuler, le statut Échouée doit survivre.
                self.empire.create_decision(
                    actor, "Partielle", "2026-12-13", body, "VALIDÉ", "test")
                raise RuntimeError("scellement impossible (test)")

        self.v3.control = ExplodingControl(self.empire, self.emperor)
        action_id = self.v3.propose_action(
            self.emperor, "decret", "Décret test",
            {"title": "Décret test", "body": "texte"})
        result = self.v3.decide_action(self.emperor, action_id, True)
        self.assertEqual(result["status"], "Échouée")
        self.assertEqual(self.count("SELECT COUNT(*) FROM decisions"), 0)
        row = self.db.query_one(
            "SELECT status FROM pending_actions WHERE id = ?", (action_id,))
        self.assertEqual(row["status"], "Échouée")

    def test_import_documents_doublons_et_erreurs(self):
        docs = [{"title": "Rapport alpha", "content": "contenu alpha"},
                {"title": "Rapport alpha", "content": "contenu alpha"},
                "pas un dict"]
        report = self.v3.import_documents(self.emperor, docs)
        self.assertEqual(report["imported"], 1)
        self.assertEqual(report["duplicates"], 1)
        self.assertEqual(report["errors"], 1)
        again = self.v3.import_documents(self.emperor, docs[:1])
        self.assertEqual(again["duplicates"], 1)


class TestMemorySearch(CoreBase):
    def setUp(self):
        super().setUp()
        self.empire.create_decision(
            self.emperor, "Manifestations capitale", "2026-12-12",
            "Interdiction des manifestations dans la capitale.",
            "VALIDÉ", "Sa Majesté")
        self.empire.create_decision(
            self.emperor, "Manifestations capitale", "2026-12-12",
            "Autre version contradictoire.", "À VÉRIFIER", "Rapport reçu")
        self.empire.create_document(
            self.emperor, "Secret zéphyrine",
            "11 — Documents confidentiels", "VALIDÉ",
            "contenu zéphyrine confidentiel")
        self.empire.create_document(
            self.emperor, "Convoyeur DM12-1", "08 — Projets informatiques",
            "EN COURS", "Maintenance du convoyeur, pièces détachées.")

    def test_recherche_indexee_sourcie_datee_statutee(self):
        found = self.v3.knowledge_search(self.emperor,
                                         "manifestations capitale")
        self.assertEqual(found["engine"], "fts5")
        self.assertEqual(found["total"], 2)
        first = found["results"][0]
        for key in ("kind", "title", "status", "date", "source", "link",
                    "excerpt", "score"):
            self.assertIn(key, first)
        self.assertTrue(found["contradictions"])
        self.assertGreaterEqual(found["counts"]["Décision"], 2)

    def test_accents_ignores(self):
        # Requête sans accent sur contenu accentué, et inversement.
        self.assertEqual(
            self.v3.knowledge_search(self.emperor, "zephyrine")["total"], 1)
        self.assertEqual(
            self.v3.knowledge_search(self.emperor, "pièces détachées")
            ["total"], 1)
        self.assertEqual(
            self.v3.knowledge_search(self.emperor, "pieces detachees")
            ["total"], 1)
        self.assertEqual(normalize_text("Œuvre ÀÉÎ"), "oeuvre aei")

    def test_visibilite_confidentiel_et_renseignement(self):
        self.assertEqual(
            self.v3.knowledge_search(self.agent, "zephyrine")["total"], 0)
        agent_entries = self.v3.knowledge_entries(self.agent)
        self.assertFalse(any(e["kind"] == "Renseignement"
                             for e in agent_entries))
        self.assertFalse(any("zéphyrine" in e["title"].lower()
                             for e in agent_entries))
        emperor_entries = self.v3.knowledge_entries(self.emperor)
        self.assertTrue(any(e["kind"] == "Renseignement"
                            for e in emperor_entries))

    def test_resynchronisation_apres_ecriture_et_suppression(self):
        self.assertEqual(
            self.v3.knowledge_search(self.emperor, "convoyeur")["total"], 1)
        doc = self.empire.list_documents(self.emperor, query="Convoyeur")[0]
        self.empire.update_document(
            self.emperor, doc["id"], "Convoyeur DM12-1",
            "08 — Projets informatiques", "VALIDÉ",
            "Remplacement par un portique quantique.")
        self.assertEqual(
            self.v3.knowledge_search(self.emperor, "quantique")["total"], 1)
        self.empire.delete_document(self.emperor, doc["id"])
        self.assertEqual(
            self.v3.knowledge_search(self.emperor, "quantique")["total"], 0)

    def test_repli_like_borne_sans_fts5(self):
        self.v3.knowledge_search(self.emperor, "convoyeur")  # sync
        self.db._fts_cache = False  # simule un SQLite sans FTS5
        try:
            found = self.db.search_memory_index(
                ["convoyeur"], "convoyeur",
                ("public", "confidential", "intel"), limit=8)
        finally:
            self.db._fts_cache = None
        self.assertEqual(found["engine"], "like-borne")
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["rows"][0]["title"], "Convoyeur DM12-1")

    def test_bornes_recherche(self):
        for i in range(12):
            self.v3.create_note(self.emperor, f"Note borne {i}",
                                "motunique partout")
        page1 = self.v3.knowledge_search(self.emperor, "motunique",
                                         limit=5, offset=0)
        page2 = self.v3.knowledge_search(self.emperor, "motunique",
                                         limit=5, offset=5)
        self.assertEqual(page1["total"], 12)
        self.assertEqual(len(page1["results"]), 5)
        titles1 = {r["title"] for r in page1["results"]}
        titles2 = {r["title"] for r in page2["results"]}
        self.assertFalse(titles1 & titles2)
        # limit démesuré borné à 50, limit invalide refusé proprement.
        self.assertEqual(self.v3.knowledge_search(
            self.emperor, "motunique", limit=10000)["limit"], 50)
        with self.assertRaises(V3Error):
            self.v3.knowledge_search(self.emperor, "motunique", limit=0)
        with self.assertRaises(V3Error):
            self.v3.knowledge_search(self.emperor, "motunique", offset=-1)

    def test_titre_classe_avant_corps(self):
        self.v3.create_note(self.emperor, "Sans rapport",
                            "Le mot balistique apparaît dans le corps.")
        self.v3.create_note(self.emperor, "Balistique impériale",
                            "Corps sans le mot cherché.")
        found = self.v3.knowledge_search(self.emperor, "balistique")
        self.assertEqual(found["results"][0]["title"],
                         "Balistique impériale")


class TestPagination(CoreBase):
    def test_validate_pagination(self):
        self.assertEqual(validate_pagination(None, 0), (50, 0))
        self.assertEqual(validate_pagination("25", "10"), (25, 10))
        self.assertEqual(validate_pagination(99999, 0), (500, 0))
        for bad in (0, -1, "abc", 1.5, True):
            with self.assertRaises(ValueError):
                validate_pagination(bad, 0)
        with self.assertRaises(ValueError):
            validate_pagination(10, -5)

    def test_modules_pages_et_totaux(self):
        for i in range(7):
            self.empire.create_decision(
                self.emperor, f"Décision {i}", "2026-12-13", "corps",
                "VALIDÉ", "Sa Majesté")
        # Compatibilité : sans limit, liste complète historique.
        self.assertEqual(len(self.empire.list_decisions(self.emperor)), 7)
        page = self.empire.decisions_page(self.emperor, limit=3, offset=3)
        self.assertEqual(page["total"], 7)
        self.assertEqual(len(page["items"]), 3)
        self.assertTrue(page["has_next"])
        self.assertTrue(page["has_previous"])
        last = self.empire.decisions_page(self.emperor, limit=3, offset=6)
        self.assertEqual(len(last["items"]), 1)
        self.assertFalse(last["has_next"])
        with self.assertRaises(ModuleError):
            self.empire.list_decisions(self.emperor, limit=0)
        with self.assertRaises(ModuleError):
            self.empire.documents_page(self.emperor, limit="abc")

    def test_etats_pagines_totaux_et_retard_sql(self):
        for i in range(6):
            self.v3.create_task(self.emperor, f"Tâche {i}",
                                due_at="2020-01-01")
        state = self.v3.tasks_state(self.emperor, limit=2, offset=0)
        self.assertEqual(len(state["tasks"]), 2)
        self.assertEqual(state["total"], 6)
        self.assertEqual(state["overdue"], 6)  # tout l'ensemble, pas la page
        notes = self.v3.notes_state(self.emperor, limit=1)
        self.assertIn("total", notes)
        with self.assertRaises(V3Error):
            self.v3.tasks_state(self.emperor, limit=-1)


class TestPerformance(CoreBase):
    def _count_queries(self, fn):
        calls = {"n": 0}
        original = self.db.query

        def counting(sql, params=()):
            calls["n"] += 1
            return original(sql, params)

        self.db.query = counting
        try:
            result = fn()
        finally:
            self.db.query = original
        return result, calls["n"]

    def test_economie_sans_n_plus_1(self):
        for a in range(10):
            account = self.v3.economy_account(self.emperor, f"Compte {a}")
            self.v3.economy_entry(self.emperor, account, "entrée", "10,50")
            self.v3.economy_entry(self.emperor, account, "sortie", -0.5)
        state, queries = self._count_queries(
            lambda: self.v3.economy_state(self.emperor))
        # 10 comptes + trésor ; avant V5.5 : 1 + 11 SUM + 1 = 13 requêtes.
        self.assertLessEqual(queries, 4)
        balances = {a["name"]: a["balance"] for a in state["accounts"]}
        self.assertEqual(balances["Compte 3"], 10.0)
        self.assertEqual(state["entries_total"], 20)

    def test_stats_et_gardiens_requetes_bornees(self):
        stats, queries = self._count_queries(
            lambda: self.empire.stats(self.emperor))
        self.assertLessEqual(queries, 2)
        self.assertEqual(stats["departements"], 6)
        self.v3.create_mission(self.emperor, "G-001", "Mission test")
        guardians, queries = self._count_queries(
            lambda: self.v3.guardians_state(self.emperor))
        self.assertLessEqual(queries, 4)
        g1 = next(g for g in guardians["guardians"] if g["code"] == "G-001")
        self.assertEqual(g1["missions_open"], 1)

    def test_index_v55_presents(self):
        names = {r[0] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type = 'index'")}
        for expected in ("idx_tasks_live_status_due",
                         "idx_documents_live_updated",
                         "idx_economy_entries_account",
                         "idx_memory_visibility", "idx_attempts_fail_ip"):
            self.assertIn(expected, names)
        triggers = {r[0] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type = 'trigger'")}
        self.assertIn("memory_dirty_decisions_insert", triggers)
        self.assertIn("memory_fts_ai", triggers)


class TestIntegrity(CoreBase):
    def test_rapport_structure_et_demarrage(self):
        self.assertIsNotNone(self.db.startup_integrity)
        self.assertTrue(self.db.startup_integrity["ok"])
        report = self.db.verify_integrity()
        self.assertTrue(report["ok"])
        self.assertEqual(report["schema_version"], 11)
        self.assertEqual(report["tables"]["missing"], [])
        self.assertTrue(all("name" in c and "ok" in c and "detail" in c
                            for c in report["checks"]))
        self.assertEqual(report["repairs"], [])

    def test_reparation_objets_manquants_sans_perte(self):
        self.empire.create_decision(
            self.emperor, "À conserver", "2026-12-13", "corps précieux",
            "VALIDÉ", "Sa Majesté")
        self.v3.knowledge_search(self.emperor, "conserver")  # index rempli
        self.db.execute("DROP INDEX idx_tasks_live_status_due")
        self.db.execute("DROP TABLE memory_index_state")
        report = self.db.verify_integrity(repair=True, vacuum=True)
        self.assertTrue(report["ok"], report["checks"])
        self.assertTrue(all(r["ok"] for r in report["repairs"]))
        self.assertEqual(self.count("SELECT COUNT(*) FROM decisions"), 1)
        # Recherche toujours fonctionnelle après réparation.
        self.assertEqual(
            self.v3.knowledge_search(self.emperor, "précieux")["total"], 1)

    def test_cle_etrangere_cassee_detectee_pas_supprimee(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "imperium.db")
            db = Database(path)
            raw = sqlite3.connect(path)
            raw.execute("PRAGMA foreign_keys = OFF")
            raw.execute(
                "INSERT INTO personnel(name, department_id, created_at,"
                " updated_at) VALUES ('Orphelin', 9999, ?, ?)", (NOW, NOW))
            raw.commit()
            raw.close()
            report = db.verify_integrity(repair=True)
            self.assertFalse(report["ok"])
            fk = next(c for c in report["checks"]
                      if c["name"] == "Clés étrangères")
            self.assertFalse(fk["ok"])
            # Réparation guidée : aucune suppression de donnée métier.
            self.assertEqual(db.count(
                "SELECT COUNT(*) FROM personnel WHERE name = 'Orphelin'"), 1)


if __name__ == "__main__":
    unittest.main()
