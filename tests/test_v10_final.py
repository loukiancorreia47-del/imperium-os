"""Tests V10.0 — version finale « Le Trône achevé ».

Couvre : version et schéma v13, migration v12 -> v13 sans perte,
permissions par rôle (sceau/manifeste EMPEREUR seul, jamais
délégables), audit mesuré à score transparent, bloqueur qui refuse
le scellement, chaîne de sceaux infalsifiable, manifeste final en
liste blanche revérifiable, et parcours HTTP réel /v10/* (pages,
POST PRG, téléchargement, refus agent, CSP sans unsafe-inline).
Bases temporaires hors ``data/``, serveur éphémère port 0.
"""
import ast
import http.client
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import __version__  # noqa: E402
from imperium_os.db import Database  # noqa: E402
from imperium_os.empire100 import V100Error, V100Service  # noqa: E402
from imperium_os.identity import PERMISSIONS  # noqa: E402
from imperium_os.security import new_token  # noqa: E402
from imperium_os.web import Application, serve  # noqa: E402

EMP_PWD = "Phrase-de-passe-imperiale-7874!"
AGENT_PWD = "Phrase-de-passe-agent-1234!"
ADMIN_PWD = "Phrase-de-passe-admin-1234!"


def make_app(tmp):
    """Application complète sur base temporaire + trois comptes."""
    app = Application(os.path.join(tmp, "test.db"))
    empereur = app.identity.create_emperor("empereur", "Sa Majesté",
                                           EMP_PWD)
    admin = app.identity.create_account(empereur, "admin1", "Admin Un",
                                        ADMIN_PWD, "ADMINISTRATEUR")
    agent = app.identity.create_account(empereur, "agent1", "Agent Un",
                                        AGENT_PWD, "AGENT")
    return app, empereur, admin, agent


class VersionSchemaTest(unittest.TestCase):
    """Version finale et schéma v13, migration sans perte."""

    def test_version_finale(self):
        self.assertEqual(__version__, "10.0.0")

    def test_schema_v13_et_table_v100(self):
        with tempfile.TemporaryDirectory(
                ignore_cleanup_errors=True) as tmp:
            db = Database(os.path.join(tmp, "t.db"))
            self.assertEqual(db.schema_version(), 14)
            tables = {r[0] for r in db.query(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("v100_release_checks", tables)

    def test_migration_v12_vers_v13_sans_perte(self):
        with tempfile.TemporaryDirectory(
                ignore_cleanup_errors=True) as tmp:
            path = os.path.join(tmp, "v802.db")
            db = Database(path)
            db.execute(
                "INSERT INTO decisions(title, decision_date, body,"
                " status, created_at, updated_at) VALUES"
                " ('Décision V8.0.2', '2026-12-13', 'Corps.', 'VALIDÉ',"
                " '2026-12-13T00:00:00+00:00',"
                " '2026-12-13T00:00:00+00:00')")
            conn = sqlite3.connect(path)
            conn.execute("DROP TABLE IF EXISTS v100_release_checks")
            conn.execute("PRAGMA user_version = 12")
            conn.commit()
            conn.close()
            migrated = Database(path)
            self.assertEqual(migrated.schema_version(), 14)
            rows = migrated.query(
                "SELECT title FROM decisions WHERE title = ?",
                ("Décision V8.0.2",))
            self.assertEqual(len(rows), 1)
            again = Database(path)  # idempotent
            self.assertEqual(again.schema_version(), 14)


class PermissionsV10Test(unittest.TestCase):
    """Répartition des permissions V10 par rôle."""

    def test_permissions_par_role(self):
        self.assertTrue({"v10.view", "v10.audit", "v10.seal",
                         "v10.export"} <= PERMISSIONS["EMPEREUR"])
        self.assertIn("v10.view", PERMISSIONS["ADMINISTRATEUR"])
        self.assertIn("v10.audit", PERMISSIONS["ADMINISTRATEUR"])
        self.assertNotIn("v10.seal", PERMISSIONS["ADMINISTRATEUR"])
        self.assertNotIn("v10.export", PERMISSIONS["ADMINISTRATEUR"])
        self.assertIn("v10.view", PERMISSIONS["AGENT"])
        self.assertNotIn("v10.audit", PERMISSIONS["AGENT"])
        self.assertNotIn("v10.seal", PERMISSIONS["AGENT"])
        self.assertNotIn("v10.export", PERMISSIONS["AGENT"])


class AuditSceauManifesteTest(unittest.TestCase):
    """Audit mesuré, scellement chaîné, manifeste vérifiable."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        self.app, self.empereur, self.admin, self.agent = make_app(
            self.tmp.name)
        self.svc = self.app.v100

    def tearDown(self):
        self.tmp.cleanup()

    def test_compteurs_reels(self):
        counters = self.svc.counters(self.empereur)
        self.assertEqual(counters["version"], "10.0.0")
        self.assertEqual(counters["schema_version"], 14)
        self.assertEqual(counters["comptes_actifs"], 3)
        self.assertEqual(counters["departements"], 6)
        self.assertEqual(counters["sceaux"], 0)

    def test_audit_score_transparent(self):
        report = self.svc.run_audit(self.agent)  # lecture ouverte
        statuts = {c["id"]: c["statut"] for c in report["checks"]}
        self.assertEqual(statuts["version"], "OK")
        self.assertEqual(statuts["schema"], "OK")
        self.assertEqual(statuts["integrite"], "OK")
        self.assertEqual(statuts["empereur"], "OK")
        # Base neuve : TOTP absent et aucune sauvegarde journalisée
        # doivent être nommés, pas masqués.
        self.assertEqual(statuts["totp"], "ATTENTION")
        self.assertEqual(statuts["sauvegarde"], "ATTENTION")
        attendu = max(0, 100 - 25 * report["blockers"]
                      - 5 * report["warnings"])
        self.assertEqual(report["score"], attendu)
        self.assertLess(report["score"], 100)

    def test_historiser_reserve_aux_roles_superieurs(self):
        with self.assertRaises(V100Error):
            self.svc.record_audit(self.agent)
        report = self.svc.record_audit(self.admin)
        self.assertIn("id", report)
        self.assertEqual(len(self.svc.history(self.agent)), 1)

    def test_sceau_empereur_seul_et_chaine(self):
        with self.assertRaises(V100Error):
            self.svc.seal(self.admin)
        with self.assertRaises(V100Error):
            self.svc.seal(self.agent)
        premier = self.svc.seal(self.empereur)
        self.assertTrue(premier["sealed"])
        self.assertEqual(premier["prev_seal_hash"], "")
        second = self.svc.seal(self.empereur)
        self.assertEqual(second["prev_seal_hash"],
                         premier["seal_hash"])
        chain = self.svc.verify_chain(self.agent)
        self.assertTrue(chain["ok"])
        self.assertEqual(chain["seals"], 2)
        self.assertEqual(self.svc.counters(self.empereur)["sceaux"], 2)

    def test_chaine_detecte_alteration(self):
        self.svc.seal(self.empereur)
        self.app.db.execute(
            "UPDATE v100_release_checks SET seal_hash = ? "
            "WHERE sealed = 1", ("0" * 64,))
        chain = self.svc.verify_chain(self.empereur)
        self.assertFalse(chain["ok"])

    def test_bloqueur_refuse_le_scellement(self):
        # Aucun EMPEREUR actif = bloqueur de souveraineté. (Deux
        # EMPEREUR sont déjà impossibles : index unique en base.)
        self.app.db.execute(
            "UPDATE users SET is_active = 0 WHERE username = ?",
            ("empereur",))
        report = self.svc.run_audit(self.empereur)
        self.assertGreaterEqual(report["blockers"], 1)
        with self.assertRaises(V100Error):
            self.svc.seal(self.empereur)

    def test_manifeste_liste_blanche_et_verification(self):
        with self.assertRaises(V100Error):
            self.svc.export_manifest(self.admin)
        raw = self.svc.export_manifest(self.empereur)
        manifest = json.loads(raw.decode("utf-8"))
        self.assertEqual(manifest["format"],
                         "imperium-os-manifeste-final")
        self.assertEqual(manifest["version"], "10.0.0")
        texte = raw.decode("utf-8")
        for secret in ("password_hash", "totp_secret", "token_hash",
                       EMP_PWD):
            self.assertNotIn(secret, texte)
        verdict = self.svc.verify_manifest(self.agent, raw)
        self.assertTrue(verdict["ok"])
        falsifie = raw.replace(b'"10.0.0"', b'"9.9.9"')
        self.assertFalse(
            self.svc.verify_manifest(self.agent, falsifie)["ok"])
        with self.assertRaises(V100Error):
            self.svc.verify_manifest(self.agent, "pas du json")
        with self.assertRaises(V100Error):
            self.svc.verify_manifest(self.agent, '{"format": "autre"}')
        with self.assertRaises(V100Error):
            self.svc.verify_manifest(self.agent, "x" * 300000)


class DocstringsV10Test(unittest.TestCase):
    """Modules V10 documentés comme le reste du code (V8.0.2)."""

    def test_docstrings_presentes(self):
        racine = Path(__file__).resolve().parents[1]
        manquantes = []
        for nom in ("empire100.py", "views100.py", "web100.py"):
            chemin = racine / "src" / "imperium_os" / nom
            arbre = ast.parse(chemin.read_text(encoding="utf-8"))
            if not ast.get_docstring(arbre):
                manquantes.append(f"{nom} (module)")
            for noeud in arbre.body:
                if not isinstance(noeud, (ast.FunctionDef, ast.ClassDef)):
                    continue
                if not noeud.name.startswith("_") \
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


class WebV10Test(unittest.TestCase):
    """Parcours HTTP réel /v10/* sur serveur éphémère."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(
            prefix="imperium-web-v10-", ignore_cleanup_errors=True)
        cls.server = serve("127.0.0.1", 0,
                           os.path.join(cls.tmp.name, "test.db"))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.app = cls.server.app
        cls.empereur = cls.app.identity.create_emperor(
            "empereur", "Sa Majesté", EMP_PWD)
        cls.agent = cls.app.identity.create_account(
            cls.empereur, "agent1", "Agent Un", AGENT_PWD, "AGENT")
        cls.cookies, cls.csrfs = {}, {}
        for name, pwd in (("empereur", EMP_PWD), ("agent1", AGENT_PWD)):
            result = cls.app.identity.begin_login(
                name, pwd, ip="127.0.0.1")
            cls.csrfs[name] = new_token()
            cls.cookies[name] = (
                f"imperium_session={result['token']}; "
                f"imperium_csrf={cls.csrfs[name]}")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def req(self, method, path, user=None, form=None):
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

    def test_pages_v10_en_200_et_csp(self):
        for path, marqueur in (
                ("/v10", "Le Trône"),
                ("/v10/audit", "Audit de préparation"),
                ("/v10/sceaux", "Sceaux de version"),
                ("/v10/manifeste", "Manifeste final")):
            status, headers, body = self.req("GET", path,
                                             user="empereur")
            self.assertEqual(status, 200, path)
            self.assertIn(marqueur, body, path)
            self.assertIn("Centre final", body, path)  # navigation
            csp = headers.get("Content-Security-Policy", "")
            self.assertNotIn("unsafe-inline", csp, path)
            self.assertNotIn(' style="', body, path)

    def test_agent_lit_mais_ne_scelle_pas(self):
        status, _h, _b = self.req("GET", "/v10", user="agent1")
        self.assertEqual(status, 200)
        status, _h, _b = self.req("POST", "/v10/sceaux/sceller",
                                  user="agent1", form={})
        self.assertEqual(status, 403)
        status, _h, _b = self.req("POST", "/v10/manifeste/exporter",
                                  user="agent1", form={})
        self.assertEqual(status, 403)
        status, _h, _b = self.req("POST", "/v10/audit/historiser",
                                  user="agent1", form={})
        self.assertEqual(status, 403)

    def test_parcours_complet_empereur(self):
        status, headers, _b = self.req(
            "POST", "/v10/audit/historiser", user="empereur", form={})
        self.assertEqual(status, 303)
        self.assertIn("/v10/audit", headers.get("Location", ""))
        status, headers, _b = self.req(
            "POST", "/v10/sceaux/sceller", user="empereur", form={})
        self.assertEqual(status, 303)
        self.assertIn("/v10/sceaux", headers.get("Location", ""))
        status, _h, body = self.req("GET", "/v10/sceaux",
                                    user="empereur")
        self.assertEqual(status, 200)
        self.assertIn("Chaîne intacte", body)
        status, headers, body = self.req(
            "POST", "/v10/manifeste/exporter", user="empereur",
            form={})
        self.assertEqual(status, 200)
        self.assertIn("attachment",
                      headers.get("Content-Disposition", ""))
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        manifest = json.loads(body)
        self.assertEqual(manifest["version"], "10.0.0")
        status, _h, body = self.req(
            "POST", "/v10/manifeste/verifier", user="empereur",
            form={"manifeste": body})
        self.assertEqual(status, 200)
        self.assertIn("Empreinte conforme", body)

    def test_sante_version_finale(self):
        status, _h, body = self.req("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["version"], "10.0.0")
        self.assertEqual(self.app.db.schema_version(), 14)

    def test_guide_et_palette_connaissent_la_v10(self):
        status, _h, body = self.req("GET", "/aide?q=sceau",
                                    user="empereur")
        self.assertEqual(status, 200)
        self.assertIn("Sceaux", body)
        resultats = self.app.control.palette_search(
            self.empereur, "centre final")
        liens = [r["lien"] for r in resultats]
        self.assertIn("/v10", liens)


if __name__ == "__main__":
    unittest.main()
