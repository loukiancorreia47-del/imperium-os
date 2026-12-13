"""Tests V6.5 interface/données (Gardien des Systèmes) :

- toasts branchés sur les alertes serveur + squelette de navigation
  (aria-live, mouvement réduit, repli sans JS) ;
- boutons favori/commentaire sur les anciennes fiches (décisions,
  archives, personnel, départements, objectifs), migration des
  CHECK « kind » d'une base V6.0 sans perte ;
- import guidé documents/objectifs (validation, doublons,
  confidentiel, permissions) ;
- purge corbeille à double validation serveur + audit ;
- lanceur : intégrité en arrière-plan, .bat sans attente fixe.

Base temporaire hors data/, nettoyée (TemporaryDirectory).
"""
import http.client
import os
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import views, views50, views60, web60
from imperium_os.db import Database, iso, utcnow
from imperium_os.empire60 import (COMMENT_KINDS, FAVORITE_KINDS,
                                  IMPORT_TARGETS, V60Error, V60Service,
                                  ensure_schema)
from imperium_os.identity import IdentityService
from imperium_os.modules import CONFIDENTIAL_CATEGORY, EmpireService
from imperium_os.web import serve

ROOT = os.path.join(os.path.dirname(__file__), "..")


class _User:
    display_name = "Sa Majesté"
    username = "empereur"
    role = "EMPEREUR"
    theme = "noir-or"

    def can(self, permission):
        return True


class BaseV65(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        cls.db = Database(os.path.join(cls._tmpdir.name, "t.db"))
        identity = IdentityService(cls.db)
        cls.empereur = identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        cls.agent = identity.create_account(
            cls.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        cls.admin = identity.create_account(
            cls.empereur, "admin1", "Admin Un",
            "motdepasse-admin-123", "ADMINISTRATEUR")
        cls.v60 = V60Service(cls.db)
        cls.empire = EmpireService(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()


class TestToastsSquelettes(unittest.TestCase):
    def test_layout_contient_squelette_et_toasts(self):
        html = views.layout(
            "Test", views._alert("Fait, Votre Majesté.", "ok"),
            _User(), "csrf")
        self.assertIn('<div id="toasts"></div>', html)
        self.assertIn('id="chargement" hidden role="status"', html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn('class="skeleton skeleton-title"', html)
        # Repli sans JS : l'alerte serveur reste dans le HTML.
        self.assertIn("Fait, Votre Majesté.", html)

    def test_js_branchement(self):
        js = views.A11Y_JS
        for fragment in (
                "aria-live", "'.alert.ok,.alert.info,[data-toast]'",
                "window.imperiumToast(texte,kind)",
                "el.hidden=true",
                "window.imperiumChargement",
                "getElementById('chargement')",
                "addEventListener('pageshow',cacherChargement)",
                "data-no-chargement", "aria-busy",
                "url.origin!==window.location.origin",
                "e.metaKey||e.ctrlKey"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, js)
        # Les erreurs ne sont jamais promues en toast éphémère.
        self.assertNotIn("'.alert.err", js)
        self.assertEqual(js.count("{"), js.count("}"))
        self.assertEqual(js.count("("), js.count(")"))

    def test_css_chargement_et_mouvement_reduit(self):
        css = views.CSS60
        for fragment in ("#chargement{position:fixed",
                         "#chargement[hidden]{display:none}",
                         ".fiche-actions{", ".danger-zone{",
                         "@media(prefers-reduced-motion:reduce)",
                         "#chargement .skeleton::after",
                         "animation:none!important",
                         ".stats-grid{grid-template-columns:",
                         "minmax(min(150px,100%),1fr)",
                         "h1,h2,h3,.alert,.toast p{overflow-wrap:"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, css)


class TestAnciennesFiches(BaseV65):
    def test_kinds_etendus(self):
        for kind in ("personnel", "departement"):
            self.assertIn(kind, FAVORITE_KINDS)
            self.assertIn(kind, COMMENT_KINDS)
        for kind in ("objectif", "tache"):
            self.assertIn(kind, COMMENT_KINDS)

    def test_favori_commentaire_personnel_departement(self):
        person = self.empire.create_person(
            self.empereur, "Agent Fiche", "Archiviste", None,
            "Agent impérial", "Actif", "")
        dept = self.empire.list_departments(self.empereur)[0]
        self.assertEqual(
            self.v60.toggle_favorite(self.agent, "personnel",
                                     person["id"]), "ajoute")
        self.assertEqual(
            self.v60.toggle_favorite(self.agent, "departement",
                                     dept["id"], pinned=True),
            "epingle")
        titles = {i["title"]
                  for i in self.v60.list_favorites(self.agent)}
        self.assertIn("Agent Fiche", titles)
        self.v60.add_comment(self.agent, "personnel", person["id"],
                             "Fiche vérifiée.")
        self.v60.add_comment(self.agent, "departement", dept["id"],
                             "Attributions à retrouver.")
        states = self.v60.fiche_states(
            self.agent, "personnel", [person["id"], 999999])
        self.assertEqual(states[person["id"]],
                         {"favorite": True, "comments": 1})
        self.assertNotIn(999999, states)  # invisible = absent
        detail = self.v60.object_detail(self.agent, "personnel",
                                        person["id"])
        self.assertEqual(detail["title"], "Agent Fiche")
        self.assertEqual(len(detail["comments"]), 1)

    def test_boutons_rendus_sur_anciennes_fiches(self):
        decision = self.empire.create_decision(
            self.empereur, "Décision fiche", "2026-12-13", "Corps.",
            "PROPOSÉ", "7874")
        document = self.empire.create_document(
            self.empereur, "Document fiche", "10 — Rapports",
            "VALIDÉ", "Contenu.")
        actions_dec = views60.fiche_actions_html(
            "csrf", "decision", decision["id"],
            {"favorite": True, "comments": 2})
        html = views.decision_detail(self.empereur, decision, "csrf",
                                     actions_dec)
        self.assertIn("/v60/favoris/basculer", html)
        self.assertIn("Retirer des favoris", html)
        self.assertIn("Commentaires (2)", html)
        self.assertIn("/v60/commentaires", html)
        self.assertIn(f'id="comment-decision-{decision["id"]}"', html)
        actions_doc = views60.fiche_actions_html(
            "csrf", "document", document["id"],
            {"favorite": False, "comments": 0})
        html = views.document_detail(self.empereur, document, "csrf",
                                     actions_doc)
        self.assertIn("Ajouter aux favoris", html)
        # Personnel + départements + objectifs : même mécanisme.
        self.empire.create_person(
            self.empereur, "Agent Boutons", "Archiviste", None,
            "Agent impérial", "Actif", "")
        people = self.empire.list_personnel(self.empereur)
        html = views.personnel_page(
            self.empereur, people, None, "csrf",
            actions_by_id={people[0]["id"]: actions_dec})
        self.assertIn("fiche-actions", html)
        departments = self.empire.list_departments(self.empereur)
        html = views.departments_page(
            self.empereur, departments, "csrf", statuses=(),
            actions_by_id={departments[0]["id"]: actions_doc})
        self.assertIn("fiche-actions", html)
        goal = {"id": 7, "title": "Objectif fiche", "status": "EN COURS",
                "project": "Autre", "target_date": "", "steps": [],
                "steps_done": 0, "progress": 0, "description": ""}
        html = views50.goals_page(
            self.empereur, "csrf", [goal], True,
            actions_by_id={7: actions_dec})
        self.assertIn("fiche-actions", html)
        # État absent (objet invisible) : aucun bouton, aucune fuite.
        self.assertEqual(
            views60.fiche_actions_html("csrf", "decision", 1, None),
            "")

    def test_migration_check_v60_sans_perte(self):
        with tempfile.TemporaryDirectory(
                ignore_cleanup_errors=True) as tmp:
            db = Database(os.path.join(tmp, "t.db"))
            identity = IdentityService(db)
            empereur = identity.create_emperor(
                "empereur", "Sa Majesté", "motdepasse-tres-long-1")
            # Simule une base V6.0 : anciens CHECK fermés.
            db.execute("DROP TABLE IF EXISTS v60_favorites")
            db.execute("DROP TABLE IF EXISTS v60_comments")
            db.execute(
                "CREATE TABLE v60_favorites ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " user_id INTEGER NOT NULL REFERENCES users(id),"
                " kind TEXT NOT NULL CHECK (kind IN ('decision',"
                "'document','objectif','tache','page')),"
                " ref_id TEXT NOT NULL,"
                " pinned INTEGER NOT NULL DEFAULT 0,"
                " position INTEGER NOT NULL DEFAULT 0,"
                " created_at TEXT NOT NULL,"
                " UNIQUE(user_id, kind, ref_id))")
            db.execute(
                "CREATE TABLE v60_comments ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " kind TEXT NOT NULL CHECK (kind IN"
                " ('decision','document')),"
                " ref_id INTEGER NOT NULL,"
                " parent_id INTEGER REFERENCES v60_comments(id),"
                " author_id INTEGER NOT NULL REFERENCES users(id),"
                " author_name TEXT NOT NULL DEFAULT '',"
                " body TEXT NOT NULL, created_at TEXT NOT NULL,"
                " deleted_at TEXT,"
                " deleted_by TEXT NOT NULL DEFAULT '')")
            now = iso(utcnow())
            db.execute(
                "INSERT INTO v60_favorites(user_id, kind, ref_id,"
                " pinned, position, created_at)"
                " VALUES (?, 'page', '/dashboard', 1, 1, ?)",
                (empereur.id, now))
            db.execute(
                "INSERT INTO v60_comments(kind, ref_id, author_id,"
                " author_name, body, created_at)"
                " VALUES ('decision', 1, ?, 'E', 'ancien', ?)",
                (empereur.id, now))
            ensure_schema(db)
            ensure_schema(db)  # idempotent
            self.assertEqual(
                db.query_one("SELECT COUNT(*) FROM v60_favorites")[0],
                1)
            self.assertEqual(
                db.query_one("SELECT body FROM v60_comments")[0],
                "ancien")
            # Les nouveaux kinds passent désormais le CHECK.
            db.execute(
                "INSERT INTO v60_favorites(user_id, kind, ref_id,"
                " created_at) VALUES (?, 'personnel', '1', ?)",
                (empereur.id, now))
            db.execute(
                "INSERT INTO v60_comments(kind, ref_id, author_id,"
                " body, created_at)"
                " VALUES ('departement', 1, ?, 'nouveau', ?)",
                (empereur.id, now))


class TestImportDocumentsObjectifs(BaseV65):
    def test_cibles_et_permissions(self):
        self.assertIn("documents", IMPORT_TARGETS)
        self.assertIn("objectifs", IMPORT_TARGETS)
        agent_targets = {t["key"]
                         for t in self.v60.import_targets(self.agent)}
        self.assertNotIn("documents", agent_targets)
        self.assertNotIn("objectifs", agent_targets)
        with self.assertRaises(V60Error):
            self.v60.start_import(self.agent, "documents", "csv",
                                  "titre\nX")
        with self.assertRaises(V60Error):
            self.v60.start_import(self.agent, "objectifs", "csv",
                                  "titre\nX")

    def test_import_documents_validation_doublons(self):
        payload = (
            "titre;categorie;statut;contenu\n"
            "Rapport importé;10;VALIDÉ;Texte du rapport.\n"
            "Rapport importé;10 — Rapports;VALIDÉ;Doublon.\n"
            "Sans catégorie;;PROPOSÉ;\n"
            "Mauvaise catégorie;99;VALIDÉ;X\n"
            ";10;VALIDÉ;Sans titre\n")
        preview = self.v60.start_import(
            self.admin, "documents", "csv", payload)
        report = preview["report"]
        self.assertEqual(report["total"], 5)
        self.assertEqual(report["valid"], 3)
        self.assertEqual(report["invalid"], 2)
        self.assertTrue(any("Doublon" in w
                            for w in report["lines"][1]["warnings"]))
        self.assertTrue(any("Catégorie absente" in w
                            for w in report["lines"][2]["warnings"]))
        result = self.v60.confirm_import(self.admin, preview["id"])
        self.assertEqual(result["imported"], 3)
        self.assertEqual(result["ignored"], 2)
        rows = self.db.query(
            "SELECT title, category FROM documents"
            " WHERE title LIKE 'Rapport importé%'"
            " OR title = 'Sans catégorie'")
        self.assertEqual(len(rows), 3)
        sans = next(r for r in rows if r["title"] == "Sans catégorie")
        self.assertEqual(sans["category"],
                         "12 — Éléments à valider")

    def test_import_document_confidentiel_refuse_sans_permission(self):
        # L'ADMINISTRATEUR a archives.confidential ; on simule un
        # rôle archives.manage sans confidentiel via un faux user.
        class _SansConfidentiel:
            id = self.admin.id
            username = "admin1"
            display_name = "Admin Un"
            role = "ADMINISTRATEUR"
            is_active = True

            def can(self, permission):
                return permission != "archives.confidential" and \
                    self._real.can(permission)

            _real = self.admin

        payload = ("titre;categorie\nSecret importé;"
                   + CONFIDENTIAL_CATEGORY + "\n")
        preview = self.v60.start_import(
            _SansConfidentiel(), "documents", "csv", payload)
        line = preview["report"]["lines"][0]
        self.assertFalse(line["ok"])
        self.assertTrue(any("confidentielle" in e
                            for e in line["errors"]))
        with self.assertRaises(V60Error):
            self.v60.confirm_import(_SansConfidentiel(),
                                    preview["id"])

    def test_import_objectifs_json(self):
        payload = (
            '[{"titre": "Objectif importé", "projet": "nova os",'
            ' "statut": "en pause", "progression": "40%",'
            ' "echeance": "2027-01-31", "description": "Détail."},'
            ' {"titre": "Objectif importé", "projet": "NOVA OS"},'
            ' {"titre": "Projet inconnu", "projet": "Mars"},'
            ' {"titre": "Progression folle", "progression": 140}]')
        preview = self.v60.start_import(
            self.admin, "objectifs", "json", payload)
        report = preview["report"]
        self.assertEqual(report["valid"], 2)
        self.assertEqual(report["invalid"], 2)
        self.assertTrue(any("Doublon" in w
                            for w in report["lines"][1]["warnings"]))
        result = self.v60.confirm_import(
            self.admin, preview["id"], mode="valides")
        self.assertEqual(result["imported"], 2)
        row = self.db.query_one(
            "SELECT * FROM goals WHERE title = 'Objectif importé'"
            " ORDER BY id LIMIT 1")
        self.assertEqual(row["project"], "NOVA OS")
        self.assertEqual(row["status"], "EN PAUSE")
        self.assertEqual(row["progress"], 40)
        self.assertEqual(row["target_date"], "2027-01-31")


class TestPurgeCorbeille(BaseV65):
    def _soft_delete_decision(self, title):
        decision = self.empire.create_decision(
            self.empereur, title, "2026-12-13", "Corps.", "PROPOSÉ",
            "7874")
        self.db.execute(
            "UPDATE decisions SET deleted_at = ? WHERE id = ?",
            (iso(utcnow()), decision["id"]))
        return decision

    def test_double_validation_serveur(self):
        self._soft_delete_decision("À purger validation")
        total = self.v60.unified_trash(self.empereur)["total_all"]
        self.assertGreaterEqual(total, 1)
        # Mot absent/faux, case non cochée, effectif périmé : refus.
        for kwargs in (
                {"confirmation": "", "acknowledged": True,
                 "expected_count": total},
                {"confirmation": "purge", "acknowledged": True,
                 "expected_count": total},
                {"confirmation": "PURGER", "acknowledged": False,
                 "expected_count": total},
                {"confirmation": "PURGER", "acknowledged": True,
                 "expected_count": total + 1},
                {"confirmation": "PURGER", "acknowledged": True,
                 "expected_count": "abc"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(V60Error):
                    self.v60.purge_trash(self.empereur, **kwargs)
        # AGENT : permission refusée même avec tout le reste.
        with self.assertRaises(V60Error):
            self.v60.purge_trash(self.agent, "PURGER", True, total)
        # Rien n'a bougé.
        self.assertEqual(
            self.v60.unified_trash(self.empereur)["total_all"], total)

    def test_purge_effective_et_audit_sans_titre(self):
        decision = self._soft_delete_decision("Titre secret à purger")
        document = self.empire.create_document(
            self.empereur, "Doc secret à purger",
            CONFIDENTIAL_CATEGORY, "VALIDÉ", "Contenu secret.")
        self.db.execute(
            "UPDATE documents SET deleted_at = ? WHERE id = ?",
            (iso(utcnow()), document["id"]))
        self.db.execute(
            "INSERT INTO document_versions(document_id, title,"
            " content, created_at) VALUES (?, 'v', 'secret', ?)",
            (document["id"], iso(utcnow())))
        self.db.execute(
            "INSERT INTO trash_items(kind, ref_id, title, deleted_at,"
            " deleted_by) VALUES ('decision', ?, 'Titre secret', ?,"
            " 'empereur')", (decision["id"], iso(utcnow())))
        # Copies dérivées : payload restauré + index mémoire.
        self.db.execute(
            "INSERT INTO trash_items(kind, ref_id, title, payload,"
            " deleted_at, deleted_by, restored_at) VALUES"
            " ('document', ?, 'Doc secret', 'contenu secret', ?,"
            " 'empereur', ?)",
            (document["id"], iso(utcnow()), iso(utcnow())))
        try:
            self.db.execute(
                "INSERT INTO memory_index(kind, ref_id, title, body)"
                " VALUES ('Archive', ?, 'Doc secret', 'secret')",
                (str(document["id"]),))
        except Exception:
            pass
        total = self.v60.unified_trash(self.empereur)["total_all"]
        result = self.v60.purge_trash(
            self.empereur, " purger ", acknowledged=True,
            expected_count=total)
        self.assertEqual(result["purged"], total)
        self.assertEqual(
            self.v60.unified_trash(self.empereur)["total_all"], 0)
        self.assertIsNone(self.db.query_one(
            "SELECT id FROM decisions WHERE id = ?",
            (decision["id"],)))
        self.assertIsNone(self.db.query_one(
            "SELECT id FROM documents WHERE id = ?",
            (document["id"],)))
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM document_versions"
            " WHERE document_id = ?", (document["id"],))[0], 0)
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM trash_items")[0], 0)
        self.assertEqual(self.db.query_one(
            "SELECT COUNT(*) FROM memory_index"
            " WHERE kind = 'Archive' AND ref_id = ?",
            (str(document["id"]),))[0], 0)
        audit = self.db.query_one(
            "SELECT details FROM audit_log"
            " WHERE event = 'v60.corbeille.purge'"
            " ORDER BY id DESC LIMIT 1")
        self.assertIsNotNone(audit)
        self.assertNotIn("secret", audit["details"].lower())
        # Corbeille vide : purge refusée proprement.
        with self.assertRaises(V60Error):
            self.v60.purge_trash(self.empereur, "PURGER", True, 0)

    def test_page_corbeille_zone_purge(self):
        self._soft_delete_decision("À purger page")
        trash = self.v60.unified_trash(self.empereur)
        html = views60.trash_page(self.empereur, "csrf", trash)
        self.assertIn("/v60/corbeille/purger", html)
        self.assertIn('name="confirmation"', html)
        self.assertIn('name="acknowledged"', html)
        self.assertIn(
            f'name="expected_count" value="{trash["total_all"]}"',
            html)
        self.assertIn("data-confirm=", html)


class TestLanceur(unittest.TestCase):
    def test_bat_sans_attente_fixe(self):
        with open(os.path.join(ROOT, "DEMARRER_IMPERIUM_OS.bat"),
                  encoding="utf-8") as f:
            bat = f.read()
        self.assertNotIn("timeout /t 2", bat)
        self.assertIn("Invoke-WebRequest", bat)
        self.assertIn("127.0.0.1:8787", bat)

    def test_main_integrite_parallele_et_import_differe(self):
        with open(os.path.join(ROOT, "src", "imperium_os",
                               "__main__.py"), encoding="utf-8") as f:
            main = f.read()
        self.assertIn("_integrity_in_background", main)
        self.assertIn("daemon=True", main)
        # hardening55 jamais importé au niveau module.
        head = main.split("def _env_port")[0]
        self.assertNotIn("from .hardening55 import", head)
        self.assertEqual(
            len(re.findall(r"from \.hardening55 import", main)), 3)


class TestNettoyageTempAnciensTests(unittest.TestCase):
    def test_plus_de_mkdtemp_sans_cleanup(self):
        # Tout mkdtemp restant doit avoir un rmtree dans le fichier.
        tests_dir = os.path.join(ROOT, "tests")
        for name in os.listdir(tests_dir):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(tests_dir, name),
                      encoding="utf-8") as f:
                content = f.read()
            if "mkdtemp" in content:
                with self.subTest(fichier=name):
                    self.assertIn("rmtree", content)


class TestIntegrationHttp(unittest.TestCase):
    """Parcours réel : anciennes fiches, commentaire, purge, import."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        cls.server = serve("127.0.0.1", 0,
                           str(Path(cls._tmpdir.name) / "test.db"))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.cookies = {}

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls._tmpdir.cleanup()

    def request(self, method, path, form=None, referer=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port,
                                          timeout=15)
        headers = {}
        if self.cookies:
            headers["Cookie"] = "; ".join(
                f"{k}={v}" for k, v in self.cookies.items())
        if referer:
            headers["Referer"] = f"http://127.0.0.1{referer}"
        body = None
        if form is not None:
            body = urlencode(form)
            headers["Content-Type"] = \
                "application/x-www-form-urlencoded"
        conn.request(method, path, body, headers)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", "replace")
        for name, value in resp.getheaders():
            if name.lower() == "set-cookie":
                pair = value.split(";", 1)[0]
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    if v:
                        self.cookies[k] = v
        headers_out = dict(resp.getheaders())
        conn.close()
        return resp.status, headers_out, text

    @staticmethod
    def csrf(html_text):
        return re.search(r'name="csrf" value="([^"]+)"',
                         html_text).group(1)

    def test_parcours(self):
        _s, _h, body = self.request("GET", "/setup")
        status, headers, _b = self.request("POST", "/setup", {
            "csrf": self.csrf(body), "username": "empereur",
            "display_name": "Sa Majesté Impériale",
            "password": "motdepasse-tres-long-1",
            "password2": "motdepasse-tres-long-1"})
        self.assertEqual(headers["Location"], "/dashboard")
        # Décision créée puis fiche ancienne avec boutons V6.
        _s, _h, body = self.request("GET", "/decisions/new")
        self.request("POST", "/decisions/new", {
            "csrf": self.csrf(body), "title": "Décision HTTP",
            "decision_date": "2026-12-13", "status": "PROPOSÉ",
            "author": "7874", "body": "Corps."})
        status, _h, body = self.request("GET", "/decisions/1")
        self.assertEqual(status, 200)
        self.assertIn("fiche-actions", body)
        self.assertIn('id="chargement"', body)
        # Commentaire depuis l'ancienne fiche : retour sur la fiche.
        status, headers, _b = self.request(
            "POST", "/v60/commentaires",
            {"csrf": self.csrf(body), "kind": "decision",
             "ref_id": "1", "body": "Vu, Votre Majesté."},
            referer="/decisions/1")
        self.assertEqual(status, 303)
        self.assertTrue(headers["Location"].startswith(
            "/decisions/1?notice="))
        status, _h, body = self.request(
            "GET", "/v60/objets/decision/1")
        self.assertIn("Vu, Votre Majesté.", body)
        # Personnel / départements / objectifs / import.
        for path in ("/personnel", "/departments", "/goals"):
            status, _h, body = self.request("GET", path)
            self.assertEqual(status, 200, path)
        status, _h, body = self.request("GET", "/v60/import")
        self.assertIn("Documents d&#x27;archives", body.replace(
            "Documents d'archives", "Documents d&#x27;archives"))
        self.assertIn("Objectifs impériaux", body)
        # Purge : mot faux refusé, double validation acceptée.
        db = self.server.app.db
        db.execute("UPDATE decisions SET deleted_at = ? WHERE id = 1",
                   (iso(utcnow()),))
        status, _h, body = self.request("GET", "/v60/corbeille")
        self.assertIn("/v60/corbeille/purger", body)
        csrf = self.csrf(body)
        status, headers, _b = self.request(
            "POST", "/v60/corbeille/purger",
            {"csrf": csrf, "confirmation": "non",
             "acknowledged": "1", "expected_count": "1"})
        self.assertIn("erreur=", headers["Location"])
        self.assertIsNotNone(db.query_one(
            "SELECT id FROM decisions WHERE id = 1"))
        status, headers, _b = self.request(
            "POST", "/v60/corbeille/purger",
            {"csrf": csrf, "confirmation": "PURGER",
             "acknowledged": "1", "expected_count": "1"})
        self.assertIn("notice=", headers["Location"])
        self.assertIsNone(db.query_one(
            "SELECT id FROM decisions WHERE id = 1"))


if __name__ == "__main__":
    unittest.main()
