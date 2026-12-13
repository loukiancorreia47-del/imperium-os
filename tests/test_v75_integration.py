"""Intégration V7.5 — branchements empire70/web70/scheduler,
empire55/web55/views55/views70.

Recherche fédérée déléguée (curseur, facette fichier), thème AAA
strict, chiffrement des fichiers gérés (upload/download/rotation/
migration), limites de débit, export d'historique en POST, SVG sans
style inline. Base temporaire hors data/, aucun réseau.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import empire55, empire65, views55, views70, web55, web70
from imperium_os.db import Database, iso, utcnow
from imperium_os.empire55 import V55Error, V55Service, svg_bar_chart
from imperium_os.empire70 import V70Error, V70Service
from imperium_os.identity import IdentityService
from imperium_os.search75 import Search75Error

PASS = "Phrase-secrete-fichier-7874!"
PASS2 = "Nouvelle-phrase-fichier-7874!"
NOW = iso(utcnow())


class FakeApp:
    def __init__(self, db):
        self.db = db
        self.assistant = None
        self.v70_restore_dir = ""


class FakeHandler:
    def __init__(self):
        self.ip = "127.0.0.1"
        self.pages = []
        self.redirects = []
        self.downloads = []
        self.forbidden_calls = 0
        self.not_found_calls = 0

    def page(self, user, csrf, title, body, status=None, cookies=()):
        self.pages.append((title, body))
        return True

    def forbidden(self, user=None):
        self.forbidden_calls += 1
        return True

    def not_found(self, user, csrf, cookies=()):
        self.not_found_calls += 1
        return True

    def redirect(self, location, extra_cookies=()):
        self.redirects.append(location)
        return True

    def send_bytes(self, data, content_type, status=None, disposition=""):
        self.downloads.append((data, content_type, disposition))
        return True

    @property
    def last_body(self):
        return self.pages[-1][1] if self.pages else ""


class IntegrationBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="imperium-v75-int-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = Database(os.path.join(self.tmp, "t.db"))
        empire55.ensure_schema(self.db)
        empire65.ensure_schema(self.db)
        self.identity = IdentityService(self.db)
        self.empereur = self.identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.agent = self.identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.v70 = V70Service(self.db)
        self.v55 = V55Service(self.db)
        self.app = FakeApp(self.db)
        self.handler = FakeHandler()


class TestRechercheDeleguee(IntegrationBase):
    def _tasks(self, count):
        for index in range(count):
            self.db.execute(
                "INSERT INTO tasks(title, status, created_at, created_by,"
                " updated_at) VALUES (?, 'À faire', ?, 'test', ?)",
                (f"Convoyeur numéro {index}", NOW, NOW))

    def test_curseur_sans_doublon_ni_saut(self):
        self._tasks(25)
        page1 = self.v70.federated_search(self.agent, "convoyeur",
                                          limit=10)
        self.assertTrue(page1["has_next"])
        self.assertTrue(page1["next_cursor"])
        page2 = self.v70.federated_search(
            self.agent, "convoyeur", limit=10,
            cursor=page1["next_cursor"])
        ids1 = {(r["type"], r["id"]) for r in page1["results"]}
        ids2 = {(r["type"], r["id"]) for r in page2["results"]}
        self.assertEqual(len(ids1), 10)
        self.assertFalse(ids1 & ids2)
        self.assertEqual(page1["total"], 25)
        with self.assertRaises(Search75Error):
            self.v70.federated_search(self.agent, "convoyeur",
                                      cursor="curseur-forgé")

    def test_facette_fichier_et_lien_page_suivante_web(self):
        self._tasks(60)
        self.v55.upload_file(self.agent, "convoyeur-notes.txt",
                             b"notes du convoyeur", "privé")
        result = self.v70.federated_search(self.agent, "convoyeur")
        self.assertGreaterEqual(result["facets"]["types"]["fichier"], 1)
        self.assertTrue(result["has_next"])
        html = views70.search_page(
            self.agent, "csrf", result,
            {"q": "convoyeur", "type": "", "status": "",
             "date_from": "", "date_to": ""})
        self.assertIn("Fichier géré (1)", html)
        self.assertIn("Page suivante", html)
        self.assertIn("curseur=", html)
        # Route web : curseur transmis, erreur affichable en page.
        web70.register(self.app)
        self.assertTrue(web70.handle_get(
            self.app, self.handler, self.agent, "csrf", "/v70/recherche",
            {"q": "convoyeur", "curseur": result["next_cursor"]}, {}))
        self.assertIn("résultat(s)", self.handler.last_body)
        self.assertTrue(web70.handle_get(
            self.app, self.handler, self.agent, "csrf", "/v70/recherche",
            {"q": "convoyeur", "curseur": "forgé"}, {}))
        self.assertIn("Curseur de recherche", self.handler.last_body)

    def test_limites_debit_recherche_et_regles(self):
        for _ in range(20):
            self.v70.run_rules(self.agent)
        with self.assertRaises(V70Error):
            self.v70.run_rules(self.agent)
        # Le job système (manual=False) n'est pas borné par ce débit.
        self.assertEqual(self.v70.run_rules(self.agent, manual=False), [])
        for _ in range(60):
            self.v70.federated_search(self.agent, "rien")
        with self.assertRaises(V70Error):
            self.v70.federated_search(self.agent, "rien")


class TestThemeAaa(IntegrationBase):
    def _post_theme(self, **form):
        base = {"name": "Test", "background": "#ffffff",
                "surface": "#ffffff", "text_color": "#767676",
                "accent": "#d4af37"}
        base.update(form)
        return web55.handle_post(self.app, self.handler, self.agent,
                                 "csrf", "/v55/theme", base)

    def test_strict_aaa_refuse_avec_ratio_sans_enregistrer(self):
        # #767676 sur blanc ≈ 4,54:1 : AA oui, AAA non.
        self.assertTrue(self._post_theme(strict_aaa="1"))
        self.assertIn("4,54:1", self.handler.last_body)
        self.assertIn("AAA", self.handler.last_body)
        self.assertFalse(self.v55.get_theme(self.agent)["custom"])
        # Sans l'option stricte, le même thème AA est accepté.
        self.assertTrue(self._post_theme())
        self.assertTrue(self.v55.get_theme(self.agent)["custom"])

    def test_strict_aaa_accepte_contraste_7(self):
        self.assertTrue(self._post_theme(
            strict_aaa="1", text_color="#000000"))
        self.assertTrue(self.handler.redirects)
        self.assertIn("AAA", self.handler.redirects[-1])
        self.assertTrue(self.v55.get_theme(self.agent)["custom"])


class TestFichiersChiffres(IntegrationBase):
    def test_cycle_complet_service(self):
        fid = self.v55.upload_file(
            self.agent, "secret.txt", b"contenu tres secret", "privé",
            passphrase=PASS)
        row = self.db.query_one(
            "SELECT * FROM v55_files WHERE id = ?", (fid,))
        self.assertEqual(row["encrypted"], 1)
        self.assertNotIn(b"contenu tres secret", bytes(row["data"]))
        listing = self.v55.list_files(self.agent)
        self.assertEqual(listing["items"][0]["encrypted"], 1)
        # Sans phrase / mauvaise phrase / autre compte.
        with self.assertRaises(V55Error):
            self.v55.download_file(self.agent, fid)
        with self.assertRaises(V55Error) as ctx:
            self.v55.download_file(self.agent, fid,
                                   passphrase=PASS2)
        self.assertEqual(str(ctx.exception),
                         "Fichier chiffré illisible ou clé incorrecte.")
        with self.assertRaises(V55Error):
            self.v55.download_file(self.empereur, fid, passphrase=PASS)
        download = self.v55.download_file(self.agent, fid,
                                          passphrase=PASS)
        self.assertEqual(download["data"], b"contenu tres secret")
        self.assertTrue(download["encrypted"])
        # Audit sans secret.
        audit = " ".join(
            r["details"] for r in self.db.query(
                "SELECT details FROM audit_log"))
        self.assertNotIn(PASS, audit)
        # Rotation : ancienne phrase morte, nouvelle vivante.
        self.v55.rotate_file_passphrase(self.agent, fid, PASS, PASS2)
        with self.assertRaises(V55Error):
            self.v55.download_file(self.agent, fid, passphrase=PASS)
        self.assertEqual(
            self.v55.download_file(self.agent, fid,
                                   passphrase=PASS2)["data"],
            b"contenu tres secret")
        # Export : métadonnées seulement, jamais les données chiffrées.
        export = self.v55.export_json(self.agent, "fichiers",
                                      include_data=True)
        self.assertIn('"encrypted": true', export)
        self.assertNotIn("data_b64", export)

    def test_refus_partage_et_phrase_faible(self):
        with self.assertRaises(V55Error):
            self.v55.upload_file(self.agent, "a.txt", b"x", "partagé",
                                 passphrase=PASS)
        with self.assertRaises(V55Error):
            self.v55.upload_file(self.agent, "a.txt", b"x", "privé",
                                 passphrase="court")
        self.assertEqual(self.v55.list_files(self.agent)["total"], 0)

    def test_migration_clair_vers_chiffre(self):
        fid = self.v55.upload_file(self.agent, "clair.txt", b"a chiffrer",
                                   "privé")
        self.v55.encrypt_existing_file(self.agent, fid, PASS)
        row = self.db.query_one(
            "SELECT encrypted, data FROM v55_files WHERE id = ?", (fid,))
        self.assertEqual(row["encrypted"], 1)
        self.assertNotIn(b"a chiffrer", bytes(row["data"]))
        self.assertEqual(
            self.v55.download_file(self.agent, fid,
                                   passphrase=PASS)["data"],
            b"a chiffrer")
        with self.assertRaises(V55Error):
            self.v55.encrypt_existing_file(self.agent, fid, PASS)

    def test_colonne_encrypted_idempotente_sur_ancienne_base(self):
        path = os.path.join(self.tmp, "ancienne.db")
        db = Database(path)
        db.execute(
            "CREATE TABLE v55_files (id INTEGER PRIMARY KEY,"
            " owner_id INTEGER NOT NULL, name TEXT NOT NULL,"
            " content_type TEXT NOT NULL, size INTEGER NOT NULL,"
            " sha256 TEXT NOT NULL, visibility TEXT NOT NULL"
            " DEFAULT 'privé', data BLOB NOT NULL,"
            " downloads INTEGER NOT NULL DEFAULT 0,"
            " created_at TEXT NOT NULL)")
        empire55.ensure_schema(db)
        empire55.ensure_schema(db)  # rejeu sans effet
        columns = {r[1] for r in db.query("PRAGMA table_info(v55_files)")}
        self.assertIn("encrypted", columns)

    def test_parcours_web_chiffre(self):
        web55.register(self.app)
        self.assertTrue(web55.handle_post(
            self.app, self.handler, self.agent, "csrf", "/v55/files",
            {"visibility": "privé", "passphrase": PASS},
            files={"upload": {"filename": "web-secret.txt",
                              "data": b"secret web"}}))
        self.assertTrue(web55.handle_get(
            self.app, self.handler, self.agent, "csrf", "/v55/files",
            {}, {}))
        body = self.handler.last_body
        self.assertIn("chiffré", body)
        self.assertIn("phrase perdue = fichier", body)
        self.assertIn('action="/v55/files/download"', body)
        fid = self.v55.list_files(self.agent)["items"][0]["id"]
        # GET direct : erreur explicite, pas de contenu.
        self.assertTrue(web55.handle_get(
            self.app, self.handler, self.agent, "csrf",
            f"/v55/files/{fid}/download", {}, {}))
        self.assertIn("phrase secrète", self.handler.last_body)
        self.assertEqual(self.handler.downloads, [])
        # POST avec phrase : déchiffré.
        self.assertTrue(web55.handle_post(
            self.app, self.handler, self.agent, "csrf",
            "/v55/files/download",
            {"file_id": str(fid), "passphrase": PASS}))
        self.assertEqual(self.handler.downloads[-1][0], b"secret web")


class TestDiversIntegration(IntegrationBase):
    def test_svg_sans_style_inline(self):
        html = svg_bar_chart([("a", 1), ("b", 2)], "Test")
        self.assertIn('class="u-maxw-100pct u-h-auto"', html)
        self.assertNotIn("style=", html)

    def test_export_historique_formulaire_post(self):
        history = self.v70.user_history(self.agent)
        html = views70.history_page(
            self.agent, "csrf", history,
            {"event": "", "date_from": "", "date_to": ""}, True)
        self.assertIn('method="post" action="/v70/historique/export"',
                      html)
        self.assertNotIn("/v70/historique.csv", html)
        self.assertNotIn("/v70/historique.json", html)

    def test_files_page_limites_affichees(self):
        html = views55.files_page(
            self.agent, "csrf", self.v55.list_files(self.agent))
        self.assertIn("aucune clé de secours", html)
        self.assertIn("pas AES-GCM", html)
        self.assertIn('name="passphrase"', html)


if __name__ == "__main__":
    unittest.main()
