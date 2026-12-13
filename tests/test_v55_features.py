"""Tests V5.5 : schéma v7, messagerie, fichiers, documents riches,
disposition, thèmes, règles visuelles, PDF/SVG, import/export, activité,
aide, file des Gardiens. Base temporaire hors data/."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os.db import Database
from imperium_os.empire55 import (HELP_TOPICS, V55Error, V55Service,
                                  build_ollama_runner, contrast_ratio,
                                  ensure_schema, generate_pdf,
                                  guardian_prompt, migrate_v7,
                                  ollama_runner_status,
                                  render_markdown_safe, svg_bar_chart,
                                  svg_line_chart, theme_css_global,
                                  validate_hex_color)
from imperium_os.identity import IdentityService


class V55Base(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = self._tmpdir.name
        self.db = Database(os.path.join(self.tmp, "t.db"))
        self.identity = IdentityService(self.db)
        self.empereur = self.identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        self.agent = self.identity.create_account(
            self.empereur, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.admin = self.identity.create_account(
            self.empereur, "admin1", "Admin Un",
            "motdepasse-admin-123", "ADMINISTRATEUR")
        self.v55 = V55Service(self.db)


class TestSchemaV7(V55Base):
    def test_migration_idempotente(self):
        self.assertGreaterEqual(migrate_v7(self.db), 7)
        self.assertGreaterEqual(migrate_v7(self.db), 7)  # rejouable
        ensure_schema(self.db)
        tables = {r[0] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("v55_messages", "v55_files", "v55_rich_documents",
                      "v55_rich_document_versions", "v55_dashboard_layouts",
                      "v55_user_themes", "v55_visual_rules",
                      "v55_visual_rule_runs", "v55_help_state",
                      "v55_guardian_queue"):
            self.assertIn(table, tables)
        # Les données existantes survivent à la migration.
        self.assertEqual(len(self.identity.list_users()), 3)


class TestMessagerie(V55Base):
    def test_envoi_lecture_suppression_par_cote(self):
        mid = self.v55.send_message(self.empereur, self.agent.id,
                                    "Ordre du jour", "Bonjour.")
        self.assertEqual(self.v55.unread_count(self.agent), 1)
        inbox = self.v55.inbox(self.agent)
        self.assertEqual(inbox["total"], 1)
        message = self.v55.get_message(self.agent, mid)
        self.assertEqual(message["subject"], "Ordre du jour")
        self.assertEqual(self.v55.unread_count(self.agent), 0)  # lu
        self.v55.delete_message(self.agent, mid)
        self.assertEqual(self.v55.inbox(self.agent)["total"], 0)
        # L'expéditeur garde sa copie.
        self.assertEqual(self.v55.inbox(self.empereur, "envoye")["total"], 1)

    def test_permissions_et_validation(self):
        mid = self.v55.send_message(self.empereur, self.agent.id, "Secret")
        with self.assertRaises(V55Error):  # tiers exclu, même admin
            self.v55.get_message(self.admin, mid)
        with self.assertRaises(V55Error):  # pas à soi-même
            self.v55.send_message(self.empereur, self.empereur.id, "Moi")
        with self.assertRaises(V55Error):  # destinataire inconnu
            self.v55.send_message(self.empereur, 9999, "Fantôme")
        with self.assertRaises(V55Error):  # objet obligatoire
            self.v55.send_message(self.empereur, self.agent.id, "  ")
        with self.assertRaises(V55Error):  # réponse à un message d'autrui
            self.v55.send_message(self.admin, self.agent.id, "Re",
                                  reply_to_id=mid)

    def test_pagination(self):
        for i in range(25):
            self.v55.send_message(self.empereur, self.agent.id, f"M{i}")
        page1 = self.v55.inbox(self.agent, page=1, per_page=10)
        page3 = self.v55.inbox(self.agent, page=3, per_page=10)
        self.assertEqual((page1["total"], page1["pages"]), (25, 3))
        self.assertEqual(len(page3["items"]), 5)


class TestFichiers(V55Base):
    def test_depot_partage_telechargement(self):
        fid = self.v55.upload_file(self.empereur, "notes.md",
                                   b"# Notes\ncontenu", "partagé")
        download = self.v55.download_file(self.agent, fid)
        self.assertEqual(download["data"], b"# Notes\ncontenu")
        self.assertEqual(len(download["sha256"]), 64)
        listing = self.v55.list_files(self.agent)
        self.assertEqual(listing["items"][0]["downloads"], 1)

    def test_prive_invisible_aux_autres(self):
        fid = self.v55.upload_file(self.empereur, "prive.txt", b"secret")
        with self.assertRaises(V55Error):
            self.v55.download_file(self.agent, fid)
        self.assertEqual(self.v55.list_files(self.agent)["total"], 0)
        with self.assertRaises(V55Error):  # suppression par autrui
            self.v55.delete_file(self.agent, fid)

    def test_types_signatures_et_bornes(self):
        with self.assertRaises(V55Error):  # extension interdite
            self.v55.upload_file(self.empereur, "virus.exe", b"MZ...")
        with self.assertRaises(V55Error):  # HTML interdit (XSS stocké)
            self.v55.upload_file(self.empereur, "page.html",
                                 b"<script>alert(1)</script>")
        with self.assertRaises(V55Error):  # fausse signature PDF
            self.v55.upload_file(self.empereur, "faux.pdf", b"pas un pdf")
        with self.assertRaises(V55Error):  # texte non UTF-8
            self.v55.upload_file(self.empereur, "bin.txt", b"\xff\xfe\x00")
        with self.assertRaises(V55Error):  # vide
            self.v55.upload_file(self.empereur, "vide.txt", b"")
        with self.assertRaises(V55Error):  # chemin neutralisé puis refusé
            self.v55.upload_file(self.empereur, "../../etc/passwd", b"x")

    def test_anti_doublon_et_quota(self):
        first = self.v55.upload_file(self.empereur, "a.txt", b"meme contenu")
        second = self.v55.upload_file(self.empereur, "b.txt", b"meme contenu")
        self.assertEqual(first, second)
        usage = self.v55.quota_usage(self.empereur)
        self.assertEqual(usage["files"], 1)
        self.assertGreater(usage["quota_bytes"], usage["used_bytes"])


class TestDocumentsRiches(V55Base):
    def test_versions_et_restauration(self):
        did = self.v55.create_rich_document(self.empereur, "Plan",
                                            "# V1\npremier")
        version = self.v55.update_rich_document(self.empereur, did, "Plan",
                                                "# V2\nsecond")
        self.assertEqual(version, 2)
        versions = self.v55.list_document_versions(self.empereur, did)
        self.assertEqual([v["version"] for v in versions], [2, 1])
        restored = self.v55.restore_document_version(self.empereur, did, 1)
        self.assertEqual(restored, 3)
        self.assertIn("premier",
                      self.v55.get_rich_document(self.empereur, did)["body_md"])

    def test_prive_et_partage(self):
        did = self.v55.create_rich_document(self.empereur, "Privé", "x")
        with self.assertRaises(V55Error):
            self.v55.get_rich_document(self.agent, did)
        self.v55.update_rich_document(self.empereur, did, "Privé", "x",
                                      "partagé")
        self.assertTrue(self.v55.get_rich_document(self.agent, did))
        with self.assertRaises(V55Error):  # lecture seule pour autrui
            self.v55.update_rich_document(self.agent, did, "Hack", "y")

    def test_markdown_sur_xss(self):
        html = render_markdown_safe(
            "# Titre\n<script>alert(1)</script>\n"
            "- **gras** et *italique* et `code`\n"
            "[ok](https://example.com) [ko](javascript:alert(1))\n"
            "> citation <img src=x onerror=alert(1)>")
        self.assertNotIn("<script>", html)
        self.assertNotIn("onerror=alert(1)>", html.replace("&gt;", ""))
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("<strong>gras</strong>", html)
        self.assertIn('href="https://example.com"', html)
        self.assertNotIn('href="javascript:', html)


class TestDispositionTheme(V55Base):
    def test_disposition_validee(self):
        layout = self.v55.save_layout(self.agent, [
            {"id": "aide", "visible": True},
            {"id": "messages", "visible": False}])
        self.assertEqual(layout[0]["id"], "aide")
        self.assertFalse(layout[1]["visible"])
        # Les widgets non cités sont ajoutés masqués, jamais perdus.
        self.assertEqual(len(layout), 10)
        self.assertEqual(self.v55.get_layout(self.agent)[0]["id"], "aide")
        with self.assertRaises(V55Error):
            self.v55.save_layout(self.agent, [{"id": "inconnu"}])
        with self.assertRaises(V55Error):
            self.v55.save_layout(self.agent, [{"id": "aide"},
                                               {"id": "aide"}])

    def test_theme_contraste(self):
        self.assertEqual(contrast_ratio("#000000", "#ffffff"), 21.0)
        theme = self.v55.save_theme(self.agent, "Nuit", "#000000",
                                    "#111111", "#ffffff", "#d4af37")
        self.assertEqual(theme["contrast"], 21.0)
        self.assertIn("--v55-accent:#d4af37",
                      self.v55.theme_css(self.v55.get_theme(self.agent)))
        with self.assertRaises(V55Error):  # illisible refusé
            self.v55.save_theme(self.agent, "Fade", "#ffffff", "#eeeeee",
                                "#dddddd", "#000000")
        with self.assertRaises(V55Error):  # injection CSS refusée
            self.v55.save_theme(self.agent, "X", "red;}", "#111111",
                                "#ffffff", "#d4af37")
        with self.assertRaises(V55Error):
            validate_hex_color("#fff")
        self.v55.reset_theme(self.agent)
        self.assertFalse(self.v55.get_theme(self.agent)["custom"])


class TestReglesVisuelles(V55Base):
    def test_validation_stricte(self):
        with self.assertRaises(V55Error):
            self.v55.create_visual_rule(
                self.empereur, "X",
                [{"field": "__import__", "op": ">", "value": 0}],
                [{"kind": "notification"}])
        with self.assertRaises(V55Error):
            self.v55.create_visual_rule(
                self.empereur, "X",
                [{"field": "heure", "op": "==", "value": 99}],
                [{"kind": "notification"}])
        with self.assertRaises(V55Error):
            self.v55.create_visual_rule(
                self.empereur, "X",
                [{"field": "heure", "op": "==", "value": 8}],
                [{"kind": "executer_code"}])
        with self.assertRaises(V55Error):
            self.v55.create_visual_rule(self.empereur, "X", [],
                                        [{"kind": "notification"}])

    def test_evaluation_pure(self):
        spec, _ = self.v55.validate_rule(
            [{"field": "taches_echues", "op": ">", "value": 2},
             {"field": "heure", "op": ">=", "value": 8}],
            [{"kind": "notification"}], "all")
        self.assertTrue(self.v55.evaluate_conditions(
            spec, {"taches_echues": 3, "heure": 9}))
        self.assertFalse(self.v55.evaluate_conditions(
            spec, {"taches_echues": 1, "heure": 9}))

    def test_execution_anti_doublon(self):
        self.v55.send_message(self.agent, self.empereur.id, "Bonjour")
        self.v55.create_visual_rule(
            self.empereur, "Non lus",
            [{"field": "messages_non_lus", "op": ">=", "value": 1}],
            [{"kind": "notification", "text": "Vous avez du courrier."},
             {"kind": "tache", "text": "Lire mes messages"}])
        first = self.v55.run_visual_rules(self.empereur)
        second = self.v55.run_visual_rules(self.empereur)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])  # anti-doublon
        notifs = self.db.query(
            "SELECT * FROM notifications WHERE user_id = ?",
            (self.empereur.id,))
        self.assertEqual(len(notifs), 1)
        tasks = self.db.query("SELECT * FROM tasks WHERE title = ?",
                              ("Lire mes messages",))
        self.assertEqual(len(tasks), 1)

    def test_regle_d_autrui_invisible(self):
        rid = self.v55.create_visual_rule(
            self.empereur, "Privée",
            [{"field": "heure", "op": ">=", "value": 0}],
            [{"kind": "journal"}])
        self.assertEqual(self.v55.list_visual_rules(self.agent), [])
        with self.assertRaises(V55Error):
            self.v55.toggle_visual_rule(self.agent, rid)


class TestPdfSvg(V55Base):
    def test_pdf_valide_multi_pages(self):
        sections = [("Section (test) \\ échappée",
                     [f"Ligne {i} avec accents éèà et (parenthèses)"
                      for i in range(200)])]
        data = generate_pdf("Rapport <test>", sections)
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", data)
        self.assertIn(b"/Type /Pages", data)
        self.assertGreaterEqual(data.count(b"/Type /Page "), 3)
        self.assertIn(b"\\(test\\)", data)  # texte échappé
        # xref cohérent : chaque offset pointe sur son objet.
        xref = data.rindex(b"\nxref\n") + 1
        lines = data[xref:].splitlines()
        count = int(lines[1].split()[1])
        for number in range(1, count):
            offset = int(lines[2 + number].split()[0])
            self.assertTrue(
                data[offset:].startswith(f"{number} 0 obj".encode()),
                f"offset objet {number}")

    def test_rapport_reel(self):
        self.v55.create_rich_document(self.empereur, "Doc", "contenu")
        data = self.v55.report_pdf(self.empereur)
        self.assertTrue(data.startswith(b"%PDF-"))
        self.assertIn("Documents riches : 1".encode("latin-1"), data)

    def test_svg_echappe_et_interactif(self):
        svg = svg_bar_chart([("<script>", 3), ("B", 5)], "Titre <b>")
        self.assertNotIn("<script>", svg)
        self.assertIn("&lt;script&gt;", svg)
        self.assertIn("<title>", svg)       # infobulle
        self.assertIn('tabindex="0"', svg)  # focus clavier
        line = svg_line_chart([("lun", 1), ("mar", 4), ("mer", 2)], "Courbe")
        self.assertIn("<polyline", line)
        self.assertIn("Aucune donnée", svg_bar_chart([], "Vide"))
        # Valeurs aberrantes neutralisées.
        svg2 = svg_bar_chart([("x", float("inf")), ("y", -5), ("z", "abc")],
                             "Bornes")
        self.assertNotIn("inf", svg2)


class TestTransfert(V55Base):
    def test_export_import_documents(self):
        self.v55.create_rich_document(self.empereur, "À transférer",
                                      "# Contenu")
        payload = self.v55.export_json(self.empereur, "documents")
        parsed = json.loads(payload)
        self.assertEqual(parsed["format"], "imperium-v55/1")
        result = self.v55.import_json(self.agent, "documents", payload)
        self.assertEqual(result, {"imported": 1, "ignored": 0})
        docs = self.v55.list_rich_documents(self.agent)
        self.assertEqual(docs["items"][0]["title"], "À transférer")

    def test_import_valide_et_borne(self):
        with self.assertRaises(V55Error):  # mauvais format
            self.v55.import_json(self.agent, "documents", '{"x": 1}')
        with self.assertRaises(V55Error):  # module incohérent
            self.v55.import_json(
                self.agent, "regles",
                self.v55.export_json(self.empereur, "documents"))
        with self.assertRaises(V55Error):  # module inconnu
            self.v55.export_json(self.empereur, "mots_de_passe")
        payload = json.dumps({
            "format": "imperium-v55/1", "module": "documents",
            "items": [{"title": "OK", "body_md": "x"},
                      {"title": "", "body_md": "invalide"},
                      "pas un objet"]})
        result = self.v55.import_json(self.agent, "documents", payload)
        self.assertEqual(result, {"imported": 1, "ignored": 2})

    def test_csv_anti_formule_et_import(self):
        self.v55.create_rich_document(self.empereur, "=2+2", "corps")
        csv_text = self.v55.export_csv(self.empereur, "documents")
        self.assertIn("'=2+2", csv_text)  # formule neutralisée
        result = self.v55.import_csv_documents(
            self.agent, "title;body_md;visibility\nImporté;# Titre;privé\n")
        self.assertEqual(result["imported"], 1)
        with self.assertRaises(V55Error):
            self.v55.import_csv_documents(self.agent, "sans;entete\nx;y\n")

    def test_export_import_theme_disposition_favoris(self):
        self.v55.save_theme(self.empereur, "Or", "#000000", "#111111",
                            "#ffffff", "#d4af37")
        payload = self.v55.export_json(self.empereur, "theme")
        self.v55.import_json(self.agent, "theme", payload)
        self.assertEqual(self.v55.get_theme(self.agent)["name"], "Or")
        self.v55.set_help_favorite(self.empereur, "fichiers", True)
        payload = self.v55.export_json(self.empereur, "favoris")
        self.v55.import_json(self.agent, "favoris", payload)
        favorites = [t for t in self.v55.search_help(self.agent)
                     if t["favorite"]]
        self.assertEqual([t["id"] for t in favorites], ["fichiers"])


class TestActiviteAide(V55Base):
    def test_activite_perimetre_par_role(self):
        self.v55.upload_file(self.empereur, "a.txt", b"contenu")
        self.v55.upload_file(self.agent, "b.txt", b"autre contenu")
        agent_view = self.v55.activity_log(self.agent, event="v55.")
        self.assertEqual(agent_view["scope"], "personnel")
        actors = {row["actor_username"] for row in agent_view["items"]}
        self.assertEqual(actors, {"agent1"})
        emperor_view = self.v55.activity_log(self.empereur, event="v55.")
        self.assertEqual(emperor_view["scope"], "tout")
        self.assertGreaterEqual(emperor_view["total"], 2)
        with self.assertRaises(V55Error):
            self.v55.activity_log(self.empereur, since="demain")

    def test_aide_recherche_favoris_vues(self):
        results = self.v55.search_help(self.agent, "quota")
        self.assertEqual(results[0]["id"], "fichiers")
        results = self.v55.search_help(self.agent, "regle")  # sans accent
        self.assertTrue(any(t["id"] == "regles-visuelles" for t in results))
        topic = self.v55.get_help_topic(self.agent, "fichiers")
        self.assertEqual(topic["views"], 1)
        self.assertTrue(self.v55.toggle_help_favorite(self.agent, "fichiers"))
        self.assertFalse(
            self.v55.toggle_help_favorite(self.agent, "fichiers"))
        with self.assertRaises(V55Error):
            self.v55.get_help_topic(self.agent, "inexistant")


class TestFileGardiens(V55Base):
    def test_file_honnete_sans_ollama(self):
        mid = self.v55.enqueue_guardian_mission(
            self.empereur, "G-002", "Auditer la V5.5", priority="Haute")
        outcomes = self.v55.process_guardian_queue(self.empereur)
        self.assertEqual(outcomes[0]["status"], "Prête")
        self.assertFalse(outcomes[0]["executed"])  # rien de prétendu
        mission = self.v55.list_guardian_queue(self.empereur)["items"][0]
        self.assertIn("Ollama", mission["result"])
        self.v55.cancel_guardian_mission(self.empereur, mid)
        self.v55.retry_guardian_mission(self.empereur, mid)
        mission = self.v55.list_guardian_queue(self.empereur)["items"][0]
        self.assertEqual(mission["status"], "En file")

    def test_execution_avec_runner_et_echec(self):
        self.v55.enqueue_guardian_mission(self.empereur, "G-001",
                                          "Mission OK")
        self.v55.enqueue_guardian_mission(self.empereur, "G-006",
                                          "Mission KO")

        def runner(mission):
            if "KO" in mission["title"]:
                raise RuntimeError("modèle absent")
            return "Rapport du Gardien."

        outcomes = self.v55.process_guardian_queue(
            self.empereur, runner=runner)
        statuses = {o["title"]: o["status"] for o in outcomes}
        self.assertEqual(statuses["Mission OK"], "Terminée")
        self.assertEqual(statuses["Mission KO"], "Échouée")

    def test_permissions_et_validation(self):
        with self.assertRaises(V55Error):  # AGENT ne planifie pas
            self.v55.enqueue_guardian_mission(self.agent, "G-002", "X")
        with self.assertRaises(V55Error):  # Gardien inconnu
            self.v55.enqueue_guardian_mission(self.empereur, "G-999", "X")
        with self.assertRaises(V55Error):  # échéance invalide
            self.v55.enqueue_guardian_mission(
                self.empereur, "G-002", "X", scheduled_for="demain")
        # Mission future : pas traitée avant son échéance.
        self.v55.enqueue_guardian_mission(
            self.empereur, "G-003", "Plus tard",
            scheduled_for="2999-01-01 08:00")
        self.assertEqual(self.v55.process_guardian_queue(self.empereur), [])


class FakeAssistant:
    """Faux AssistantService injecté : probe/settings/complete."""

    def __init__(self, reachable=True, model_present=True,
                 model="qwen2.5:7b", reply="Rapport du Gardien.",
                 error=None):
        self._reachable = reachable
        self._present = model_present
        self._model = model
        self._reply = reply
        self._error = error
        self.calls = []

    def settings(self):
        return {"ollama_url": "http://127.0.0.1:11434",
                "ollama_model": self._model}

    def probe(self):
        return {"url": "http://127.0.0.1:11434", "model": self._model,
                "reachable": self._reachable,
                "models": [self._model] if self._present else ["autre:1b"],
                "model_present": self._present if self._reachable else None,
                "error": "" if self._reachable else "URLError"}

    def complete(self, prompt, system="", kind="chat"):
        self.calls.append({"prompt": prompt, "system": system,
                           "kind": kind})
        if self._error:
            raise self._error
        return self._reply


class TestRunnerOllamaGardiens(V55Base):
    def test_runner_reel_resultat_consigné_et_etiquete(self):
        fake = FakeAssistant(reply="Constat : tout est en ordre.")
        runner = build_ollama_runner(fake, user=self.empereur)
        self.assertIsNotNone(runner)
        self.v55.enqueue_guardian_mission(
            self.empereur, "G-002", "Auditer la V5.5",
            detail="Vérifier la file.", priority="Haute")
        outcomes = self.v55.process_guardian_queue(self.empereur,
                                                   runner=runner)
        self.assertEqual(outcomes[0]["status"], "Terminée")
        self.assertTrue(outcomes[0]["executed"])
        mission = self.v55.list_guardian_queue(self.empereur)["items"][0]
        self.assertIn("qwen2.5:7b", mission["result"])  # étiqueté
        self.assertIn("G-002", mission["result"])
        self.assertIn("tout est en ordre", mission["result"])
        # Prompt borné et cadré par le Gardien des Systèmes.
        call = fake.calls[0]
        self.assertIn("Gardien des Systèmes", call["system"])
        self.assertIn("Auditer la V5.5", call["prompt"])
        self.assertIn("Vérifier la file.", call["prompt"])
        self.assertLessEqual(len(call["prompt"]), 4000)

    def test_attente_honnete_si_ollama_absent_ou_modele_absent(self):
        for fake in (None, FakeAssistant(reachable=False),
                     FakeAssistant(model_present=False),
                     FakeAssistant(model="")):
            status = ollama_runner_status(fake)
            self.assertFalse(status["available"], status)
            self.assertTrue(status["reason"])
            self.assertIsNone(build_ollama_runner(fake))
        self.v55.enqueue_guardian_mission(self.empereur, "G-001", "X")
        outcomes = self.v55.process_guardian_queue(
            self.empereur, runner=build_ollama_runner(
                FakeAssistant(reachable=False)))
        self.assertEqual(outcomes[0]["status"], "Prête")
        self.assertFalse(outcomes[0]["executed"])

    def test_echec_et_reponse_vide_consignes_jamais_termines(self):
        self.v55.enqueue_guardian_mission(self.empereur, "G-006", "KO")
        runner = build_ollama_runner(FakeAssistant(
            error=RuntimeError("connexion refusée")))
        outcomes = self.v55.process_guardian_queue(self.empereur,
                                                   runner=runner)
        self.assertEqual(outcomes[0]["status"], "Échouée")
        mission = self.v55.list_guardian_queue(self.empereur)["items"][0]
        self.assertIn("connexion refusée", mission["result"])
        self.assertEqual(mission["attempts"], 1)
        # Réponse vide du modèle : échec, pas un faux « Terminée ».
        self.v55.retry_guardian_mission(self.empereur, mission["id"])
        runner = build_ollama_runner(FakeAssistant(reply="   "))
        outcomes = self.v55.process_guardian_queue(self.empereur,
                                                   runner=runner)
        self.assertEqual(outcomes[0]["status"], "Échouée")

    def test_prompt_borne(self):
        system, prompt = guardian_prompt({
            "guardian": "G-005", "title": "T" * 500,
            "detail": "D" * 9000, "priority": "Impériale"})
        self.assertIn("Gardien des Machines", system)
        self.assertLessEqual(len(prompt), 4000)
        self.assertNotIn("D" * 3001, prompt)


class TestThemeGlobal(V55Base):
    def test_sans_theme_personnalise_chaine_vide(self):
        self.assertEqual(self.v55.theme_css_global(self.agent), "")
        self.assertEqual(self.v55.theme_css_global(None), "")
        self.assertEqual(theme_css_global(None), "")
        self.assertEqual(theme_css_global({"custom": False}), "")

    def test_variables_layout_validees(self):
        self.v55.save_theme(self.agent, "Nuit", "#000000", "#111111",
                            "#ffffff", "#d4af37")
        css = self.v55.theme_css_global(self.agent)
        for fragment in ("--bg:#000000", "--panel:#111111",
                         "--text:#ffffff", "--gold:#d4af37",
                         "--v55-accent:#d4af37", "--line-soft:rgba("):
            self.assertIn(fragment, css)
        # Aucune valeur libre : que des variables et des hex/rgba sûrs.
        for part in css.split(";"):
            name, _, value = part.partition(":")
            self.assertTrue(name.startswith("--"), part)
            self.assertRegex(value, r"^(#[0-9a-f]{6}|rgba\(\d+,\d+,\d+,\.25\))$")
        # L'autre compte n'est pas affecté.
        self.assertEqual(self.v55.theme_css_global(self.empereur), "")
        self.v55.reset_theme(self.agent)
        self.assertEqual(self.v55.theme_css_global(self.agent), "")

    def test_theme_corrompu_ne_casse_pas_le_layout(self):
        self.assertEqual(theme_css_global({
            "custom": True, "background": "red;}", "surface": "#111111",
            "text_color": "#ffffff", "accent": "#d4af37"}), "")


class TestReorderLayout(V55Base):
    def test_reordonne_en_preservant_visibilite(self):
        self.v55.save_layout(self.agent, [
            {"id": "messages", "visible": False},
            {"id": "aide", "visible": True}])
        layout = self.v55.reorder_layout(
            self.agent, ["aide", "messages", "fichiers"])
        self.assertEqual([w["id"] for w in layout[:3]],
                         ["aide", "messages", "fichiers"])
        self.assertFalse(layout[1]["visible"])  # visibilité préservée
        self.assertEqual(len(layout), 10)       # rien perdu
        self.assertEqual(self.v55.get_layout(self.agent)[0]["id"], "aide")

    def test_reorder_invalide(self):
        with self.assertRaises(V55Error):
            self.v55.reorder_layout(self.agent, ["inconnu"])
        with self.assertRaises(V55Error):
            self.v55.reorder_layout(self.agent, ["aide", "aide"])
        with self.assertRaises(V55Error):
            self.v55.reorder_layout(self.agent, [])


class TestAideV55Complete(V55Base):
    def test_sujets_v55_presents_et_cherchables(self):
        ids = {t["id"] for t in HELP_TOPICS}
        for expected in ("messagerie", "fichiers", "documents-riches",
                         "regles-visuelles", "rapports", "file-gardiens",
                         "https-local", "signature-mise-a-jour",
                         "raccourcis-clavier", "tableau-de-bord", "themes"):
            self.assertIn(expected, ids)
        for query, expected in (("https", "https-local"),
                                ("signature", "signature-mise-a-jour"),
                                ("raccourci", "raccourcis-clavier"),
                                ("glisser", "tableau-de-bord")):
            results = self.v55.search_help(self.agent, query)
            self.assertTrue(
                any(t["id"] == expected for t in results),
                f"{query} -> {expected}")
        topic = self.v55.get_help_topic(self.agent, "file-gardiens")
        self.assertIn("Ollama", topic["body"])
        self.assertIn("aucune exécution", topic["body"])


if __name__ == "__main__":
    unittest.main()
