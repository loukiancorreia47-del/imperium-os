"""Tests web V5.5 : dispatch web55 (contrat web50), permissions,
échappement XSS dans les vues, labels for/id, pagination, téléchargements.

Le branchement dans web.py est fait par le coordinateur ; ici on teste
handle_get/handle_post directement avec un handler factice fidèle au
contrat réel (page/forbidden/not_found/send_bytes/ip). Le CSRF est
vérifié par web.py avant dispatch ; on vérifie que chaque formulaire
émis porte bien le jeton.
"""
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import views55, web55
from imperium_os.db import Database
from imperium_os.identity import IdentityService


class FakeAssistant:
    """Faux AssistantService : probe/settings/complete, injecté sur app."""

    def __init__(self, reachable=True, model_present=True,
                 reply="Rapport réel du modèle.", error=None):
        self._reachable = reachable
        self._present = model_present
        self._reply = reply
        self._error = error
        self.calls = []

    def settings(self):
        return {"ollama_url": "http://127.0.0.1:11434",
                "ollama_model": "qwen2.5:7b"}

    def probe(self):
        return {"url": "http://127.0.0.1:11434", "model": "qwen2.5:7b",
                "reachable": self._reachable,
                "models": ["qwen2.5:7b"] if self._present else [],
                "model_present": self._present if self._reachable else None,
                "error": ""}

    def complete(self, prompt, system="", kind="chat"):
        self.calls.append(prompt)
        if self._error:
            raise self._error
        return self._reply


class FakeApp:
    def __init__(self, db, assistant=None):
        self.db = db
        self.assistant = assistant


class FakeHandler:
    def __init__(self):
        self.ip = "127.0.0.1"
        self.pages = []        # (title, body)
        self.bytes_sent = []   # (data, content_type, disposition)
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

    def send_bytes(self, data, content_type, status=None, disposition=""):
        self.bytes_sent.append((data, content_type, disposition))
        return True

    @property
    def last_body(self):
        return self.pages[-1][1]


class WebV55Base(unittest.TestCase):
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
        self.app = FakeApp(self.db)
        self.handler = FakeHandler()
        self.csrf = "jeton-csrf-test"
        self.service = web55.register(self.app)

    def get(self, path, user=None, query=None):
        return web55.handle_get(self.app, self.handler,
                                user or self.empereur, self.csrf,
                                path, query or {}, ())

    def post(self, path, form, user=None, files=None):
        form = {"csrf": self.csrf, **form}
        return web55.handle_post(self.app, self.handler,
                                 user or self.empereur, self.csrf,
                                 path, form, files)


class TestDispatch(WebV55Base):
    def test_toutes_les_pages_get(self):
        for path in ("/v55", "/v55/messages", "/v55/files",
                     "/v55/documents", "/v55/dashboard", "/v55/theme",
                     "/v55/rules", "/v55/reports", "/v55/transfer",
                     "/v55/activity", "/v55/help", "/v55/guardians-queue"):
            self.assertTrue(self.get(path), path)
        self.assertEqual(self.handler.forbidden_calls, 0)

    def test_route_inconnue_non_traitee(self):
        self.assertFalse(self.get("/v55/inconnu"))
        self.assertFalse(self.post("/v55/inconnu", {}))
        self.assertFalse(self.get("/goals"))  # territoire de web50

    def test_register_et_service_paresseux(self):
        app = FakeApp(self.db)
        self.assertIs(web55.get_service(app), app.v55)
        self.assertIs(web55.register(app), app.v55)  # idempotent


class TestPermissionsWeb(WebV55Base):
    def test_agent_file_gardiens_lecture_seule(self):
        self.assertTrue(self.get("/v55/guardians-queue", user=self.agent))
        self.assertIn("La file est vide", self.handler.last_body)
        self.post("/v55/guardians-queue",
                  {"guardian": "G-002", "title": "Interdit"},
                  user=self.agent)
        self.assertEqual(self.handler.forbidden_calls, 1)
        self.post("/v55/guardians-queue/process", {"limit": "5"},
                  user=self.agent)
        self.assertEqual(self.handler.forbidden_calls, 2)

    def test_agent_modules_personnels_ouverts(self):
        for path in ("/v55", "/v55/messages", "/v55/files",
                     "/v55/documents", "/v55/dashboard", "/v55/theme",
                     "/v55/rules", "/v55/reports", "/v55/activity",
                     "/v55/help"):
            self.assertTrue(self.get(path, user=self.agent), path)
        self.assertEqual(self.handler.forbidden_calls, 0)

    def test_message_d_autrui_404(self):
        mid = self.service.send_message(self.empereur, self.agent.id,
                                        "Confidentiel")
        admin = self.identity.create_account(
            self.empereur, "admin1", "Admin Un",
            "motdepasse-admin-123", "ADMINISTRATEUR")
        self.get(f"/v55/messages/{mid}", user=admin)
        self.assertEqual(self.handler.not_found_calls, 1)


class TestParcoursWeb(WebV55Base):
    def test_messagerie_complete_xss_echappe(self):
        self.post("/v55/messages", {
            "recipient_id": str(self.agent.id),
            "subject": "Ordre <script>alert(1)</script>",
            "body": "Corps <b>gras</b>"})
        body = self.handler.last_body
        self.assertNotIn("<script>alert(1)</script>", body)
        self.assertIn("Message envoyé", body)
        self.get("/v55/messages", user=self.agent)
        self.assertIn("1 non lu", self.handler.last_body)
        mid = self.service.inbox(self.agent)["items"][0]["id"]
        self.get(f"/v55/messages/{mid}", user=self.agent)
        self.assertNotIn("<b>gras</b>", self.handler.last_body)
        self.assertEqual(self.service.unread_count(self.agent), 0)

    def test_upload_multipart_et_telechargement(self):
        self.post("/v55/files", {"visibility": "partagé"}, files={
            "upload": {"filename": "rapport.txt",
                       "content_type": "text/plain",
                       "data": b"contenu du rapport"}})
        self.assertIn("rapport.txt", self.handler.last_body)
        fid = self.service.list_files(self.empereur)["items"][0]["id"]
        self.get(f"/v55/files/{fid}/download", user=self.agent)
        data, content_type, disposition = self.handler.bytes_sent[-1]
        self.assertEqual(data, b"contenu du rapport")
        self.assertIn("attachment", disposition)
        self.assertIn("rapport.txt", disposition)

    def test_upload_refuse_affiche_erreur(self):
        self.post("/v55/files", {"visibility": "privé"}, files={
            "upload": {"filename": "malveillant.html",
                       "content_type": "text/html",
                       "data": b"<script>alert(1)</script>"}})
        self.assertIn("Type de fichier refusé", self.handler.last_body)

    def test_document_regle_theme_disposition(self):
        self.post("/v55/documents", {
            "title": "Doc <script>", "body_md": "# Titre\n**gras**",
            "visibility": "privé"})
        self.assertNotIn("<script>", self.handler.last_body)
        did = self.service.list_rich_documents(self.empereur)["items"][0]["id"]
        self.get(f"/v55/documents/{did}")
        self.assertIn("<strong>gras</strong>", self.handler.last_body)
        self.post("/v55/rules", {
            "name": "Règle test", "logic": "all",
            "field_1": "heure", "op_1": ">=", "value_1": "0",
            "action_kind_1": "notification", "action_text_1": "Ping"})
        self.assertIn("Règle visuelle créée", self.handler.last_body)
        self.post("/v55/rules/run", {})
        self.assertIn("1 déclenchement", self.handler.last_body)
        self.post("/v55/theme", {
            "name": "Nuit", "background": "#000000", "surface": "#111111",
            "text_color": "#ffffff", "accent": "#d4af37"})
        self.assertIn("contraste 21.0", self.handler.last_body)
        form = {}
        for index, widget_id in enumerate(
                ("aide", "messages", "fichiers", "documents", "objectifs",
                 "maintenance", "calendrier", "statistiques", "activite",
                 "gardiens"), start=1):
            form[f"order_{widget_id}"] = str(index)
            if widget_id != "messages":
                form[f"visible_{widget_id}"] = "1"
        self.post("/v55/dashboard", form)
        self.assertIn("Disposition enregistrée", self.handler.last_body)
        self.get("/v55")
        self.assertNotIn("message(s) non lu(s)", self.handler.last_body)

    def test_rapports_exports_aide_activite(self):
        self.get("/v55/reports.pdf")
        data, content_type, disposition = self.handler.bytes_sent[-1]
        self.assertTrue(data.startswith(b"%PDF-"))
        self.assertEqual(content_type, "application/pdf")
        self.get("/v55/transfer/export.json", query={"module": "documents"})
        self.assertIn(b"imperium-v55/1", self.handler.bytes_sent[-1][0])
        self.get("/v55/transfer/export.csv", query={"module": "documents"})
        self.assertIn("text/csv", self.handler.bytes_sent[-1][1])
        self.get("/v55/transfer/export.json", query={"module": "inconnu"})
        self.assertEqual(self.handler.not_found_calls, 1)
        self.get("/v55/help", query={"q": "quota"})
        self.assertIn("Fichiers gérés et quotas", self.handler.last_body)
        self.get("/v55/help/fichiers")
        self.assertIn("25 Mio", self.handler.last_body)
        self.post("/v55/help/favorite", {"topic_id": "fichiers"})
        self.assertIn("favoris", self.handler.last_body)
        self.get("/v55/activity", user=self.agent,
                 query={"event": "v55."})
        self.assertIn("votre activité uniquement", self.handler.last_body)

    def test_file_gardiens_parcours(self):
        self.post("/v55/guardians-queue", {
            "guardian": "G-002", "title": "Auditer <script>",
            "detail": "", "priority": "Haute", "scheduled_for": ""})
        self.assertNotIn("<script>", self.handler.last_body)
        self.assertIn("mise en file", self.handler.last_body)
        self.post("/v55/guardians-queue/process", {"limit": "5"})
        self.assertIn("marquée(s) prête(s)", self.handler.last_body)
        self.assertIn("Prête", self.handler.last_body)


class TestVuesQualite(WebV55Base):
    def _all_pages_html(self):
        pages = []
        for path in ("/v55", "/v55/messages", "/v55/files",
                     "/v55/documents", "/v55/dashboard", "/v55/theme",
                     "/v55/rules", "/v55/reports", "/v55/transfer",
                     "/v55/activity", "/v55/help", "/v55/guardians-queue"):
            self.get(path)
            pages.append(self.handler.last_body)
        return pages

    def test_labels_associes_for_id(self):
        for body in self._all_pages_html():
            ids = set(re.findall(r'id="([^"]+)"', body))
            for target in re.findall(r'<label[^>]*for="([^"]+)"', body):
                self.assertIn(target, ids,
                              f"label for={target} sans champ associé")

    def test_csrf_dans_chaque_formulaire_post(self):
        for body in self._all_pages_html():
            forms = re.findall(
                r'<form method="post".*?</form>', body, re.S)
            for form in forms:
                self.assertIn(f'name="csrf" value="{self.csrf}"', form)

    def test_etats_vides_soignes(self):
        self.get("/v55/messages", user=self.agent)
        self.assertIn("Aucun message reçu", self.handler.last_body)
        self.get("/v55/files")
        self.assertIn("Aucun fichier visible", self.handler.last_body)
        self.get("/v55/documents")
        self.assertIn("Aucun document visible", self.handler.last_body)
        self.get("/v55/rules")
        self.assertIn("Aucune règle visuelle", self.handler.last_body)
        self.get("/v55/help", query={"q": "zzzzintrouvable"})
        self.assertIn("Aucun sujet ne correspond", self.handler.last_body)

    def test_pagination_vue(self):
        for i in range(25):
            self.service.send_message(self.empereur, self.agent.id, f"M{i}")
        self.get("/v55/messages", user=self.agent, query={"page": "2"})
        body = self.handler.last_body
        self.assertIn("Page 2/2", body)
        self.assertIn("25 élément(s)", body)

    def test_vues_directes_echappement(self):
        # Même appelée directement, une vue n'injecte pas de HTML brut.
        listing = {"items": [], "total": 0, "page": 1, "pages": 1,
                   "per_page": 20, "offset": 0, "box": "recu", "unread": 0}
        body = views55.messages_page(
            self.empereur, self.csrf, listing, [],
            notice="<script>alert(1)</script>")
        self.assertNotIn("<script>alert(1)</script>", body)


class TestBoucle2(WebV55Base):
    def test_file_gardiens_runner_ollama_reel(self):
        self.app.assistant = FakeAssistant()
        self.post("/v55/guardians-queue", {
            "guardian": "G-002", "title": "Auditer", "detail": "Détail",
            "priority": "Haute", "scheduled_for": ""})
        self.get("/v55/guardians-queue")
        self.assertIn("Modèle local prêt", self.handler.last_body)
        self.assertIn("qwen2.5:7b", self.handler.last_body)
        self.post("/v55/guardians-queue/process", {"limit": "5"})
        self.assertIn("1 terminée(s), 0 échouée(s)",
                      self.handler.last_body)
        mission = self.service.list_guardian_queue(
            self.empereur)["items"][0]
        self.assertEqual(mission["status"], "Terminée")
        self.assertIn("Rapport réel du modèle.", mission["result"])
        self.assertEqual(len(self.app.assistant.calls), 1)

    def test_file_gardiens_attente_sans_ollama(self):
        self.app.assistant = FakeAssistant(reachable=False)
        self.post("/v55/guardians-queue", {
            "guardian": "G-001", "title": "En attente", "detail": "",
            "priority": "Normale", "scheduled_for": ""})
        self.get("/v55/guardians-queue")
        self.assertIn("En attente du modèle local", self.handler.last_body)
        self.post("/v55/guardians-queue/process", {"limit": "5"})
        self.assertIn("injoignable", self.handler.last_body)
        mission = self.service.list_guardian_queue(
            self.empereur)["items"][0]
        self.assertEqual(mission["status"], "Prête")
        self.assertEqual(self.app.assistant.calls, [])  # rien prétendu

    def test_file_gardiens_echec_modele_consigné(self):
        self.app.assistant = FakeAssistant(
            error=RuntimeError("VRAM insuffisante"))
        self.post("/v55/guardians-queue", {
            "guardian": "G-006", "title": "Mission KO", "detail": "",
            "priority": "Normale", "scheduled_for": ""})
        self.post("/v55/guardians-queue/process", {"limit": "5"})
        self.assertIn("0 terminée(s), 1 échouée(s)",
                      self.handler.last_body)
        mission = self.service.list_guardian_queue(
            self.empereur)["items"][0]
        self.assertEqual(mission["status"], "Échouée")
        self.assertIn("VRAM insuffisante", mission["result"])

    def test_dashboard_drag_drop_et_boutons_clavier(self):
        self.get("/v55/dashboard")
        body = self.handler.last_body
        self.assertIn('draggable="true"', body)
        self.assertIn("dragstart", body)
        self.assertIn("dragover", body)
        self.assertIn("drop", body)
        self.assertIn('data-move="-1"', body)
        self.assertIn('data-move="1"', body)
        self.assertIn("Monter le widget", body)      # aria-label clavier
        self.assertIn("Descendre le widget", body)
        self.assertIn("/v55/dashboard/reorder", body)
        self.assertIn('aria-live="polite"', body)
        # Le formulaire numéroté sans JS reste présent, avec CSRF.
        self.assertIn('name="order_messages"', body)
        self.assertIn(f'name="csrf" value="{self.csrf}"', body)

    def test_dashboard_reorder_endpoint_persiste(self):
        self.service.save_layout(self.agent, [
            {"id": "messages", "visible": False},
            {"id": "aide", "visible": True}])
        self.post("/v55/dashboard/reorder",
                  {"order_csv": "aide,messages,fichiers"},
                  user=self.agent)
        self.assertIn("Ordre des widgets enregistré",
                      self.handler.last_body)
        layout = self.service.get_layout(self.agent)
        self.assertEqual([w["id"] for w in layout[:3]],
                         ["aide", "messages", "fichiers"])
        self.assertFalse(layout[1]["visible"])
        # Widget inconnu : erreur affichée, ordre inchangé.
        self.post("/v55/dashboard/reorder", {"order_csv": "pirate"},
                  user=self.agent)
        self.assertIn("Widget inconnu", self.handler.last_body)
        self.assertEqual(self.service.get_layout(self.agent)[0]["id"],
                         "aide")

    def test_theme_global_au_centre(self):
        self.post("/v55/theme", {
            "name": "Nuit", "background": "#000000", "surface": "#111111",
            "text_color": "#ffffff", "accent": "#d4af37"})
        self.get("/v55")
        body = self.handler.last_body
        self.assertIn("--bg:#000000", body)       # variables du layout
        self.assertIn("--panel:#111111", body)
        self.assertIn("--gold:#d4af37", body)
        self.assertIn("--v55-accent:#d4af37", body)
        css = self.service.theme_css_global(self.empereur)
        self.assertIn("--text:#ffffff", css)

    def test_aide_nouveaux_sujets(self):
        for query, title in (("https", "HTTPS local"),
                             ("signature", "Signature des mises à jour"),
                             ("raccourci", "Raccourcis clavier")):
            self.get("/v55/help", query={"q": query})
            self.assertIn(title, self.handler.last_body, query)
        self.get("/v55/help/https-local")
        self.assertIn("--make-cert", self.handler.last_body)
        self.get("/v55/help/raccourcis-clavier")
        self.assertIn("Ctrl+K", self.handler.last_body)


if __name__ == "__main__":
    unittest.main()
