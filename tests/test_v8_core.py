"""Tests V8 domaine A : restes V7.5 / cœur de données.

Archive froide chiffrée EMPEREUR seul, métadonnées chiffrées, index
normalisé de recherche profonde, journal instrumenté expurgé et
chaîné, délégation effective multi-permissions, configuration murale
persistée, données pour graphiques + SVG CSP-safe.
Base temporaire hors data/, nettoyée après chaque test.
Itérations PBKDF2 au minimum autorisé pour la vitesse.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import empire80_core as core  # noqa: E402
from imperium_os import views80_core as views80  # noqa: E402
from imperium_os.db import Database  # noqa: E402
from imperium_os.files_crypto75 import MIN_ITERATIONS  # noqa: E402
from imperium_os.identity import IdentityService  # noqa: E402

IT = MIN_ITERATIONS
PASSWORD = "mot-de-passe-archive-tres-long"
NOW = datetime(2026, 12, 13, 8, 0, tzinfo=timezone.utc)


class CoreBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="imperium80-core-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = Database(os.path.join(self.tmp, "t.db"))
        core.ensure_schema(self.db)
        identity = IdentityService(self.db)
        self.empereur = identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.admin = identity.create_account(
            self.empereur, "admin1", "Admin Un",
            "motdepasse-admin-123", "ADMINISTRATEUR")
        self.agent = identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.agent2 = identity.create_account(
            self.empereur, "agent2", "Agent Deux",
            "motdepasse-agent-456", "AGENT")


class TestColdArchiveEncrypted(CoreBase):
    def setUp(self):
        super().setUp()
        self.db.execute(
            "INSERT INTO documents(title, category, status, content,"
            " created_at, updated_at) VALUES (?, '10 — Rapports',"
            " 'VALIDÉ', ?, '2026-12-13', '2026-12-13')",
            ("Rapport Zéphyrine confidentiel",
             "Contenu secret du rapport Zéphyrine."))
        self.export = core.export_encrypted_cold_archive(
            self.db, self.empereur, PASSWORD, iterations=IT, now=NOW)

    def test_export_chiffre_aucune_fuite(self):
        content = self.export["content"]
        self.assertTrue(self.export["encrypted"])
        self.assertNotIn(b"Zephyrine", content)
        self.assertNotIn("Zéphyrine".encode(), content)
        self.assertNotIn(b"manifest.json", content)
        self.assertNotIn(b"documents", content)
        self.assertNotIn(b"empereur", content)
        self.assertNotIn("empereur", self.export["filename"])
        self.assertTrue(self.export["filename"].endswith(".imp80"))
        public = core.inspect_encrypted_cold_archive(content)
        self.assertEqual(set(public),
                         {"format", "encrypted", "size", "sha256"})
        self.assertTrue(public["encrypted"])

    def test_empereur_seul(self):
        for user in (self.admin, self.agent):
            with self.subTest(role=user.role):
                with self.assertRaises(core.V80Error):
                    core.export_encrypted_cold_archive(
                        self.db, user, PASSWORD, iterations=IT)
                with self.assertRaises(core.V80Error):
                    core.verify_encrypted_cold_archive(
                        self.db, user, self.export["content"], PASSWORD)
                with self.assertRaises(core.V80Error):
                    core.restore_encrypted_cold_archive(
                        self.db, user, self.export["content"], PASSWORD,
                        self.tmp)

    def test_mot_de_passe_court_refuse(self):
        with self.assertRaises(core.V80Error):
            core.export_encrypted_cold_archive(
                self.db, self.empereur, "court", iterations=IT)

    def test_import_verifie(self):
        result = core.verify_encrypted_cold_archive(
            self.db, self.empereur, self.export["content"], PASSWORD)
        self.assertEqual(result["tables"]["documents"], 1)
        self.assertEqual(result["manifest"]["format"],
                         "imperium-os-archive-froide-v1")
        # Jamais les comptes/sessions dans l'archive.
        self.assertNotIn("users", result["tables"])
        self.assertNotIn("sessions", result["tables"])

    def test_mauvais_mot_de_passe_refus_generique(self):
        with self.assertRaises(core.V80Error) as ctx:
            core.verify_encrypted_cold_archive(
                self.db, self.empereur, self.export["content"],
                "autre-mot-de-passe-long")
        self.assertIn("illisible ou mot de passe incorrect",
                      str(ctx.exception))

    def test_alteration_refusee(self):
        for position in (0, 40, len(self.export["content"]) // 2,
                         len(self.export["content"]) - 1):
            altered = bytearray(self.export["content"])
            altered[position] ^= 0xFF
            with self.subTest(position=position):
                with self.assertRaises(core.V80Error):
                    core.verify_encrypted_cold_archive(
                        self.db, self.empereur, bytes(altered), PASSWORD)
        with self.assertRaises(core.V80Error):      # troncature
            core.verify_encrypted_cold_archive(
                self.db, self.empereur,
                self.export["content"][:-10], PASSWORD)

    def test_restauration_base_separee(self):
        target = os.path.join(self.tmp, "restaure")
        result = core.restore_encrypted_cold_archive(
            self.db, self.empereur, self.export["content"], PASSWORD,
            target)
        self.assertEqual(result["integrity"], "ok")
        self.assertEqual(result["counts"]["documents"], 1)
        self.assertTrue(os.path.exists(result["path"]))
        self.assertNotEqual(os.path.abspath(result["path"]),
                            os.path.abspath(self.db.path))

    def test_audit_sans_contenu(self):
        rows = self.db.query(
            "SELECT details FROM audit_log WHERE event LIKE 'v80.%'")
        self.assertTrue(rows)
        for row in rows:
            self.assertNotIn("Zéphyrine", row["details"])
            self.assertNotIn(PASSWORD, row["details"])


class TestFileMetadataEncrypted(unittest.TestCase):
    META = {"name": "rapport-zephyrine.pdf",
            "content_type": "application/pdf", "size": 123456,
            "sha256": "a" * 64, "visibility": "prive",
            "created_at": "2026-12-13T08:00:00+00:00"}

    def seal(self, meta=None, owner=2, file_id=7):
        return core.seal_file_metadata(
            PASSWORD, meta or self.META, owner, file_id, iterations=IT)

    def test_aller_retour_et_aucune_fuite(self):
        token = self.seal()
        self.assertNotIn("zephyrine", token)
        self.assertNotIn("application/pdf", token)
        self.assertNotIn("123456", token)
        public = core.public_file_metadata(token)
        self.assertEqual(set(public), {"encrypted", "envelope_chars"})
        self.assertTrue(public["encrypted"])
        self.assertEqual(
            core.open_file_metadata(PASSWORD, token, 2, 7), self.META)

    def test_rembourrage_par_paliers(self):
        short = self.seal({**self.META, "name": "a.pdf"})
        longer = self.seal({**self.META,
                            "name": "un-nom-beaucoup-plus-long.pdf"})
        self.assertEqual(len(short), len(longer))

    def test_mauvais_secret_contexte_alteration(self):
        token = self.seal()
        for args in (("autre-mot-de-passe-long", token, 2, 7),
                     (PASSWORD, token, 3, 7),          # autre compte
                     (PASSWORD, token, 2, 8),          # autre fichier
                     (PASSWORD, token[:-4] + "AAAA", 2, 7),
                     (PASSWORD, "pas-une-enveloppe", 2, 7)):
            with self.subTest(args=args[1][:20], owner=args[2]):
                with self.assertRaises(core.V80Error):
                    core.open_file_metadata(*args)

    def test_validation_stricte(self):
        for meta in ({**self.META, "name": "../evil.pdf"},
                     {**self.META, "name": ""},
                     {**self.META, "content_type": "pas un type"},
                     {**self.META, "size": -1},
                     {**self.META, "sha256": "xyz"},
                     {**self.META, "champ_inconnu": 1}):
            with self.subTest(meta=meta):
                with self.assertRaises(core.V80Error):
                    self.seal(meta)

    def test_cle_brute(self):
        key = b"k" * 32
        token = core.seal_file_metadata(key, self.META, 2, 7,
                                        iterations=IT)
        self.assertEqual(core.open_file_metadata(key, token, 2, 7),
                         self.META)


class TestDeepSearchIndex(CoreBase):
    def setUp(self):
        super().setUp()
        core.index_document(
            self.db, "document", 1, "Réparer le convoyeur DM12-1",
            "Zéphyrine et façade, œuvre du convoyeur convoyeur",
            owner_id=self.agent.id, visibility="prive",
            updated_at="2026-12-13", now=NOW)
        core.index_document(
            self.db, "note", 2, "Convoyeur secondaire",
            "maintenance ordinaire", owner_id=self.agent2.id,
            visibility="partage", updated_at="2026-12-12", now=NOW)
        core.index_document(
            self.db, "note", 3, "Secret d'agent2",
            "convoyeur topsecret", owner_id=self.agent2.id,
            visibility="prive", updated_at="2026-12-13", now=NOW)

    def titles(self, result):
        return [r["title"] for r in result["results"]]

    def test_accents_casse_ligatures_prefixe(self):
        for query in ("convoyeur", "CONVOYEUR", "convoy",
                      "zephyrine facade", "ZÉPHYRINE", "oeuvre",
                      "dm12"):
            with self.subTest(query=query):
                result = core.search_deep(self.db, self.empereur, query)
                self.assertIn("Réparer le convoyeur DM12-1",
                              self.titles(result))
                self.assertEqual(result["source"], "index")

    def test_semantique_et_et_classement(self):
        result = core.search_deep(self.db, self.empereur,
                                  "convoyeur zephyrine")
        self.assertEqual(self.titles(result),
                         ["Réparer le convoyeur DM12-1"])
        ranked = core.search_deep(self.db, self.empereur, "convoyeur")
        scores = [r["score"] for r in ranked["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        # Titre + répétitions : le document 1 devant la note partagée.
        self.assertEqual(ranked["results"][0]["source_id"], "1")

    def test_visibilite_sans_fuite(self):
        result = core.search_deep(self.db, self.agent, "convoyeur")
        self.assertNotIn("Secret d'agent2", self.titles(result))
        self.assertIn("Convoyeur secondaire", self.titles(result))
        self.assertEqual(result["total"], 2)
        secret = core.search_deep(self.db, self.agent, "topsecret")
        self.assertEqual(secret["total"], 0)

    def test_reindexation_et_suppression(self):
        core.index_document(self.db, "note", 2, "Titre remplacé",
                            "nouveau contenu", owner_id=self.agent2.id,
                            visibility="partage", now=NOW)
        self.assertEqual(core.search_deep(
            self.db, self.empereur, "secondaire")["total"], 0)
        self.assertEqual(core.search_deep(
            self.db, self.empereur, "remplace")["total"], 1)
        self.assertEqual(core.remove_document(self.db, "note", 2), 1)
        self.assertEqual(core.search_deep(
            self.db, self.empereur, "remplace")["total"], 0)

    def test_rebuild_et_stats(self):
        stats = core.rebuild_index(self.db, [
            {"source_type": "tache", "source_id": 9,
             "title": "Graissage DA700", "body": "palier",
             "visibility": "public"}])
        self.assertEqual(stats["documents"], 1)
        index = core.index_stats(self.db)
        self.assertTrue(index["index_ready"])
        self.assertEqual(index["by_source"], {"tache": 1})
        self.assertEqual(core.search_deep(
            self.db, self.agent, "da700")["total"], 1)

    def test_repli_honnete_index_absent(self):
        bare = Database(os.path.join(self.tmp, "bare.db"))
        # Schéma v12 intégré : l'index existe (vide) dès la création.
        # On le retire pour simuler une base d'avant V8.
        bare.execute("DROP TABLE v80_search_terms")
        bare.execute("DROP TABLE v80_search_docs")
        result = core.search_deep(bare, self.agent, "convoyeur")
        self.assertEqual(result["source"], "index_absent")
        self.assertEqual(result["results"], [])
        fallback = core.search_deep(
            bare, self.agent, "convoyeur",
            fallback=lambda q, limit, offset: {
                "results": [{"title": "Repli"}], "total": 1})
        self.assertEqual(fallback["source"], "repli")
        self.assertFalse(fallback["index_ready"])

    def test_bornes(self):
        result = core.search_deep(self.db, self.empereur,
                                  "convoyeur " * 50, limit=10_000)
        self.assertLessEqual(len(result["results"]),
                             core.MAX_SEARCH_LIMIT)
        self.assertEqual(core.search_deep(
            self.db, self.empereur, "le la les")["total"], 0)


class TestChangeJournal(CoreBase):
    def test_expurgation(self):
        snapshot = core.redact_snapshot({
            "title": "Rapport", "password": "clair",
            "api_token": "abc", "nested": {"totp_secret": "xyz",
                                           "ok": 1},
            "note": "Bearer abcdef et pbkdf2_sha256$600000$sel$hash",
            "sha256": "a" * 64, "blob": b"\x00\x01"})
        text = json.dumps(snapshot, ensure_ascii=False)
        for leaked in ("clair", "abcdef", "xyz", "a" * 64):
            self.assertNotIn(leaked, text)
        self.assertIn(core.REDACTED, text)
        self.assertEqual(snapshot["title"], "Rapport")

    def test_enregistrement_chaine_et_visibilite(self):
        core.record_change80(
            self.db, self.agent, "document.modification", "document",
            42, {"title": "Avant", "password": "x"},
            {"title": "Après", "password": "y"}, now=NOW)
        core.record_change80(
            self.db, self.admin, "document.validation", "document",
            42, {"status": "PROPOSÉ"}, {"status": "VALIDÉ"}, now=NOW)
        chain = core.verify_change_chain(self.db)
        self.assertTrue(chain["ok"])
        self.assertEqual(chain["entries"], 2)
        own = core.list_changes80(self.db, self.agent)
        self.assertEqual(len(own), 1)
        self.assertEqual(own[0]["fields"], ["password", "title"])
        self.assertEqual(own[0]["after"]["password"], core.REDACTED)
        self.assertEqual(
            len(core.list_changes80(self.db, self.empereur)), 2)

    def test_alteration_detectee(self):
        core.record_change80(self.db, self.agent, "note.creation",
                             "note", 1, None, {"title": "A"}, now=NOW)
        core.record_change80(self.db, self.agent, "note.modification",
                             "note", 1, {"title": "A"},
                             {"title": "B"}, now=NOW)
        self.db.execute("UPDATE v80_change_log SET after_json = ?"
                        " WHERE id = 1",
                        (json.dumps({"title": "Falsifié"}),))
        chain = core.verify_change_chain(self.db)
        self.assertFalse(chain["ok"])
        self.assertEqual(chain["broken_at"], 1)

    def test_recorder_et_decorateur(self):
        recorder = core.ChangeRecorder(self.db, self.agent)

        @recorder.instrument("tache.cloture", "tache",
                             lambda result: result["id"])
        def close(task_id):
            return ({"id": task_id, "status": "Terminée"},
                    {"status": "À faire"}, {"status": "Terminée"})

        self.assertEqual(close(5)["status"], "Terminée")
        entries = core.list_changes80(self.db, self.agent)
        self.assertEqual(entries[0]["action"], "tache.cloture")

    def test_validation(self):
        with self.assertRaises(core.V80Error):
            core.record_change80(self.db, self.agent, "Action Invalide!",
                                 "note", 1)
        with self.assertRaises(core.V80Error):
            core.record_change80(self.db, self.agent, "note.creation",
                                 "Type Invalide", 1)


class TestDelegation80(CoreBase):
    def delegate(self, **overrides):
        args = dict(grantee_id=self.agent.id,
                    permissions=["tasks.manage", "notes.manage"],
                    hours=24, now=NOW)
        args.update(overrides)
        user = args.pop("user", self.admin)
        return core.create_delegation80(self.db, user, **args)

    def test_creation_et_effet(self):
        self.assertFalse(core.can80(self.db, self.agent, "tasks.manage",
                                    NOW))
        delegation = self.delegate()
        self.assertEqual(delegation["state"], "active")
        self.assertEqual(delegation["permissions"],
                         ["notes.manage", "tasks.manage"])
        self.assertTrue(core.can80(self.db, self.agent, "tasks.manage",
                                   NOW))
        self.assertIn("notes.manage", core.effective_permissions80(
            self.db, self.agent, NOW))

    def test_aucune_escalade_ni_chaine(self):
        with self.assertRaises(core.V80Error):   # admin ne détient pas
            self.delegate(permissions=["users.create"])
        with self.assertRaises(core.V80Error):   # sensible, même EMPEREUR
            self.delegate(user=self.empereur,
                          permissions=["coldarchive.manage"])
        with self.assertRaises(core.V80Error):
            self.delegate(user=self.empereur,
                          permissions=["delegations80.create"])
        self.delegate()                          # agent reçoit tasks.manage
        with self.assertRaises(core.V80Error):   # mais ne peut re-déléguer
            core.create_delegation80(
                self.db, self.agent, self.agent2.id, ["tasks.manage"],
                24, now=NOW)

    def test_empereur_non_delegable(self):
        with self.assertRaises(core.V80Error):
            self.delegate(grantee_id=self.empereur.id)
        with self.assertRaises(core.V80Error):
            self.delegate(grantee_id=self.admin.id)      # soi-même
        with self.assertRaises(core.V80Error):
            self.delegate(user=self.agent)               # pas le droit

    def test_expiration_et_revocation(self):
        delegation = self.delegate(hours=1)
        later = NOW + timedelta(hours=2)
        self.assertFalse(core.can80(self.db, self.agent, "tasks.manage",
                                    later))
        second = self.delegate(
            permissions=["tasks.manage"], now=later)
        core.revoke_delegation80(self.db, self.admin, second["id"],
                                 now=later)
        self.assertFalse(core.can80(self.db, self.agent, "tasks.manage",
                                    later))
        with self.assertRaises(core.V80Error):   # tiers ne révoque pas
            third = self.delegate(permissions=["notes.manage"],
                                  now=later)
            core.revoke_delegation80(self.db, self.agent2, third["id"],
                                     now=later)
        self.assertEqual(delegation["state"], "active")

    def test_bornes_doublon_debut_differe(self):
        for hours in (0, 721, "abc"):
            with self.subTest(hours=hours):
                with self.assertRaises(core.V80Error):
                    self.delegate(hours=hours)
        self.delegate()
        with self.assertRaises(core.V80Error):
            self.delegate()
        future = core.create_delegation80(
            self.db, self.admin, self.agent2.id, ["tasks.manage"], 24,
            starts_in_hours=48, now=NOW)
        self.assertEqual(future["state"], "future")
        self.assertFalse(core.can80(self.db, self.agent2,
                                    "tasks.manage", NOW))
        self.assertTrue(core.can80(
            self.db, self.agent2, "tasks.manage",
            NOW + timedelta(hours=49)))

    def test_delegant_desactive_perd_effet(self):
        self.delegate()
        self.db.execute("UPDATE users SET is_active = 0 WHERE id = ?",
                        (self.admin.id,))
        self.assertFalse(core.can80(self.db, self.agent, "tasks.manage",
                                    NOW))

    def test_audit_et_journal(self):
        self.delegate()
        events = [r["event"] for r in self.db.query(
            "SELECT event FROM audit_log WHERE event LIKE 'v80.%'")]
        self.assertIn("v80.delegation.creee", events)
        entries = core.list_changes80(self.db, self.empereur,
                                      object_type="delegation")
        self.assertEqual(entries[0]["action"], "delegation.creation")


class TestWallConfig(CoreBase):
    def test_defauts_persistance_relecture(self):
        config = core.get_wall_config(self.db, self.agent)
        self.assertFalse(config["persisted"])
        self.assertEqual(config["interval"], 15)
        saved = core.set_wall_config(self.db, self.agent, {
            "rotation": False, "interval": 30,
            "panels": ["horloge", "objectifs"],
            "alerte_visuelle": True, "refresh": 0,
            "density": "grande", "show_clock_seconds": True}, now=NOW)
        self.assertTrue(saved["persisted"])
        reread = core.get_wall_config(self.db, self.agent)
        self.assertEqual(reread["interval"], 30)
        self.assertEqual(reread["panels"], ["horloge", "objectifs"])
        self.assertEqual(reread["density"], "grande")
        # Isolation par utilisateur.
        self.assertFalse(core.get_wall_config(
            self.db, self.agent2)["persisted"])

    def test_validation_stricte(self):
        for raw in ({"interval": 4}, {"interval": 121},
                    {"refresh": 30}, {"panels": ["inconnu"]},
                    {"panels": []}, {"density": "immense"},
                    {"rotation": "peut-être"}, {"cle_inconnue": 1}):
            with self.subTest(raw=raw):
                with self.assertRaises(core.V80Error):
                    core.set_wall_config(self.db, self.agent, raw)

    def test_validation_souple_url(self):
        config = core.validate_wall_config({
            "configured": "1", "interval": "999", "panels": "horloge",
            "refresh": "30"})
        self.assertEqual(config["interval"], 120)
        self.assertEqual(config["panels"], ["horloge"])
        self.assertEqual(config["refresh"], 60)
        self.assertFalse(config["rotation"])     # case décochée

    def test_query_compatible_v75_et_fusion(self):
        config = core.validate_wall_config({
            "rotation": False, "interval": 30, "panels": ["horloge"]})
        query = core.wall_config_query(config)
        self.assertIn("configured=1", query)
        self.assertIn("rotation=0", query)
        self.assertIn("panels=horloge", query)
        merged = core.merge_wall_config(config, {"interval": "45"})
        self.assertEqual(merged["interval"], 30)   # URL non explicite
        merged = core.merge_wall_config(
            config, {"configured": "1", "interval": "45"})
        self.assertEqual(merged["interval"], 45)

    def test_reset_et_autrui(self):
        core.set_wall_config(self.db, self.agent, {"interval": 30})
        with self.assertRaises(core.V80Error):
            core.get_wall_config(self.db, self.agent2,
                                 user_id=self.agent.id)
        self.assertEqual(core.get_wall_config(
            self.db, self.empereur, user_id=self.agent.id)["interval"],
            30)
        reset = core.reset_wall_config(self.db, self.agent)
        self.assertFalse(reset["persisted"])
        self.assertEqual(reset["interval"], 15)


class TestChartData(CoreBase):
    def test_daily_series_completee(self):
        series = core.daily_series({"2026-12-13": 3, "2026-12-11": 1},
                                   days=4, end=NOW)
        self.assertEqual(series["data"], [0, 1, 0, 3])
        self.assertEqual(series["total"], 4)
        self.assertEqual(series["max"], 3)
        self.assertEqual(series["labels"][-1], "13/12")

    def test_chart_payload_aligne(self):
        payload = core.chart_payload(
            ["a", "b", "c"],
            [{"label": "X", "data": [1, 2]},
             {"label": "Y", "data": [5, 5, 5, 5]}])
        self.assertEqual(payload["datasets"][0]["data"], [1, 2, 0])
        self.assertEqual(payload["datasets"][1]["data"], [5, 5, 5])
        self.assertEqual(payload["max"], 5)
        json.dumps(payload)                       # JSON-sérialisable

    def test_dashboard_chart_data(self):
        core.index_document(self.db, "note", 1, "Titre", "corps",
                            visibility="public", now=NOW)
        core.create_delegation80(self.db, self.admin, self.agent.id,
                                 ["tasks.manage"], 24, now=NOW)
        core.set_wall_config(self.db, self.agent, {"interval": 30},
                             now=NOW)
        data = core.dashboard_chart_data(self.db, self.empereur,
                                         days=7, now=NOW)
        self.assertEqual(len(data["activity"]["labels"]), 7)
        self.assertEqual(
            data["delegations_by_state"]["datasets"][0]["data"][0], 1)
        self.assertEqual(data["search_index"]["documents"], 1)
        self.assertEqual(data["wall_configs_persisted"], 1)
        self.assertTrue(data["change_chain"]["ok"])
        json.dumps(data)
        # Vue agent : ses propres compteurs, pas de fuite globale.
        own = core.dashboard_chart_data(self.db, self.agent, days=7,
                                        now=NOW)
        self.assertFalse(own["privileged"])


class TestViews80(CoreBase):
    def test_svg_csp_safe_et_echappe(self):
        payload = core.chart_payload(
            ["<script>", "b"], [{"label": "Série <b>", "data": [3, 1]}])
        svg = views80.bar_chart_svg(payload, "Titre <script>")
        self.assertIn('role="img"', svg)
        self.assertNotIn("style=", svg)
        self.assertNotIn("<script>", svg)
        self.assertIn("&lt;script&gt;", svg)
        table = views80.chart_table(payload)
        self.assertNotIn("<script>", table)

    def test_pages_sans_style_inline(self):
        data = core.dashboard_chart_data(self.db, self.empereur, now=NOW)
        pages = [
            views80.charts_page(self.empereur, "csrf", data),
            views80.cold_archive_page(self.empereur, "csrf"),
            views80.delegations80_page(
                self.admin, "csrf", [],
                [{"id": self.agent.id, "username": "agent1",
                  "role": "AGENT"}],
                core.delegable_permissions80(self.admin)),
            views80.changelog80_page(self.empereur, "csrf", []),
            views80.wall_config_page(
                self.agent, "csrf",
                core.get_wall_config(self.db, self.agent)),
        ]
        for page in pages:
            self.assertNotIn("style=", page)
        # CSRF sur les pages à formulaire (graphiques/journal : lecture).
        for page in (pages[1], pages[2], pages[4]):
            self.assertIn('name="csrf"', page)


if __name__ == "__main__":
    unittest.main()
