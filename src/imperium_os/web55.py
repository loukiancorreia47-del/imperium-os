"""Routage V5.5 d'IMPERIUM OS — toutes les routes sous /v55/*.

Contrat identique à web50 : handle_get/handle_post retournent True si la
route est traitée, False sinon. Le CSRF est vérifié par web.py AVANT le
dispatch (comme pour web30/web50) ; les permissions sont revérifiées ici
à chaque route, côté serveur.

Intégration par le coordinateur (3 lignes dans web.py + navigation) :
1. ``from . import web55`` puis, dans _do_GET après web50 :
   ``if web55.handle_get(app, self, user, csrf, path, query, cookies): return``
2. Dans _do_POST, branche urlencoded après web50 :
   ``if web55.handle_post(app, self, user, csrf, path, form): return``
   ET branche multipart après web30 (indispensable pour l'upload) :
   ``if web55.handle_post(app, self, user, csrf, path, form, files): return``
3. Optionnel mais propre : ``web55.register(app)`` dans
   Application.__init__ (sinon le service est créé paresseusement au
   premier accès) et fusion de PERMISSIONS_55 dans identity.PERMISSIONS.
   Sans fusion, can55() retombe sur la table par rôle ci-dessous, donc
   rien n'est ouvert par défaut au-delà de ce qui est déclaré ici.

File des Gardiens : le traitement utilise ``app.assistant``
(AssistantService) — runner construit si ``probe()`` dit Ollama
joignable et le modèle configuré présent, attente honnête sinon.

Thème personnalisé global : ``app.v55.theme_css_global(user)``
retourne "" sans thème personnalisé (les thèmes prédéfinis du compte
décident), sinon les variables validées. web.py Handler.page les passe
à views.layout (``theme_css=…``), qui les émet en élément <style> à
nonce CSP — jamais en attribut style=, la CSP l'interdit.
"""
from __future__ import annotations

import re
from urllib.parse import quote

from . import views55
from .empire55 import (V55Error, V55Service, build_ollama_runner,
                       ollama_runner_status)

# Permissions V5.5 par rôle — à fusionner telles quelles dans
# identity.PERMISSIONS par le coordinateur.
_READ_55 = {"v55.view", "messages.use", "files.use", "richdocs.use",
            "dashboard.customize", "theme.customize", "rules.use",
            "reports.view", "transfer.use", "activity.view", "help.view",
            "guardians.queue.view"}
PERMISSIONS_55 = {
    "EMPEREUR": frozenset(_READ_55 | {"guardians.queue.manage"}),
    "ADMINISTRATEUR": frozenset(_READ_55 | {"guardians.queue.manage"}),
    "AGENT": frozenset(_READ_55),
}

# Entrées de navigation suggérées (section « V5.5 » dans views.layout).
NAV_ITEMS = (
    ("/v55", "control", "Centre V5.5", "v55.view"),
    ("/v55/messages", "chat", "Messagerie interne", "messages.use"),
    ("/v55/files", "archives", "Fichiers gérés", "files.use"),
    ("/v55/documents", "archives", "Documents riches", "richdocs.use"),
    ("/v55/rules", "settings", "Règles visuelles", "rules.use"),
    ("/v55/reports", "control", "Rapports et graphiques", "reports.view"),
    ("/v55/guardians-queue", "personnel", "File des Gardiens",
     "guardians.queue.view"),
    ("/v55/help", "search", "Centre d'aide", "help.view"),
)

GET_ROUTES = {"/v55", "/v55/messages", "/v55/files", "/v55/documents",
              "/v55/dashboard", "/v55/theme", "/v55/rules", "/v55/reports",
              "/v55/reports.pdf", "/v55/transfer",
              "/v55/transfer/export.json", "/v55/transfer/export.csv",
              "/v55/activity", "/v55/help", "/v55/guardians-queue"}
POST_ROUTES = {"/v55/messages", "/v55/messages/delete", "/v55/files",
               "/v55/files/text", "/v55/files/delete",
               "/v55/files/download", "/v55/files/encrypt",
               "/v55/files/rotate", "/v55/documents",
               "/v55/documents/update", "/v55/documents/delete",
               "/v55/documents/restore", "/v55/dashboard",
               "/v55/dashboard/reorder", "/v55/theme",
               "/v55/theme/reset", "/v55/rules", "/v55/rules/toggle",
               "/v55/rules/delete", "/v55/rules/run",
               "/v55/transfer/import", "/v55/transfer/import-csv",
               "/v55/help/favorite", "/v55/guardians-queue",
               "/v55/guardians-queue/cancel", "/v55/guardians-queue/retry",
               "/v55/guardians-queue/process"}

_MESSAGE_RE = re.compile(r"^/v55/messages/(\d+)$")
_DOCUMENT_RE = re.compile(r"^/v55/documents/(\d+)$")
_DOWNLOAD_RE = re.compile(r"^/v55/files/(\d+)/download$")
_HELP_RE = re.compile(r"^/v55/help/([a-z0-9-]{1,60})$")

_GET_PERMISSION = {
    "/v55": "v55.view", "/v55/messages": "messages.use",
    "/v55/files": "files.use", "/v55/documents": "richdocs.use",
    "/v55/dashboard": "dashboard.customize",
    "/v55/theme": "theme.customize", "/v55/rules": "rules.use",
    "/v55/reports": "reports.view", "/v55/reports.pdf": "reports.view",
    "/v55/transfer": "transfer.use",
    "/v55/transfer/export.json": "transfer.use",
    "/v55/transfer/export.csv": "transfer.use",
    "/v55/activity": "activity.view", "/v55/help": "help.view",
    "/v55/guardians-queue": "guardians.queue.view",
}
_POST_PERMISSION = {
    "/v55/messages": "messages.use", "/v55/messages/delete": "messages.use",
    "/v55/files": "files.use", "/v55/files/text": "files.use",
    "/v55/files/delete": "files.use", "/v55/files/download": "files.use",
    "/v55/files/encrypt": "files.use", "/v55/files/rotate": "files.use",
    "/v55/documents": "richdocs.use",
    "/v55/documents/update": "richdocs.use",
    "/v55/documents/delete": "richdocs.use",
    "/v55/documents/restore": "richdocs.use",
    "/v55/dashboard": "dashboard.customize",
    "/v55/dashboard/reorder": "dashboard.customize",
    "/v55/theme": "theme.customize", "/v55/theme/reset": "theme.customize",
    "/v55/rules": "rules.use", "/v55/rules/toggle": "rules.use",
    "/v55/rules/delete": "rules.use", "/v55/rules/run": "rules.use",
    "/v55/transfer/import": "transfer.use",
    "/v55/transfer/import-csv": "transfer.use",
    "/v55/help/favorite": "help.view",
    "/v55/guardians-queue": "guardians.queue.manage",
    "/v55/guardians-queue/cancel": "guardians.queue.manage",
    "/v55/guardians-queue/retry": "guardians.queue.manage",
    "/v55/guardians-queue/process": "guardians.queue.manage",
}
# Page de retour après POST (ré-affichage avec notice/erreur, comme web50).
_POST_BACK = {
    "/v55/messages": "/v55/messages",
    "/v55/messages/delete": "/v55/messages",
    "/v55/files": "/v55/files", "/v55/files/text": "/v55/files",
    "/v55/files/delete": "/v55/files",
    "/v55/files/download": "/v55/files",
    "/v55/files/encrypt": "/v55/files",
    "/v55/files/rotate": "/v55/files",
    "/v55/documents": "/v55/documents",
    "/v55/documents/update": "/v55/documents",
    "/v55/documents/delete": "/v55/documents",
    "/v55/documents/restore": "/v55/documents",
    "/v55/dashboard": "/v55/dashboard",
    "/v55/dashboard/reorder": "/v55/dashboard", "/v55/theme": "/v55/theme",
    "/v55/theme/reset": "/v55/theme", "/v55/rules": "/v55/rules",
    "/v55/rules/toggle": "/v55/rules", "/v55/rules/delete": "/v55/rules",
    "/v55/rules/run": "/v55/rules", "/v55/transfer/import": "/v55/transfer",
    "/v55/transfer/import-csv": "/v55/transfer",
    "/v55/help/favorite": "/v55/help",
    "/v55/guardians-queue": "/v55/guardians-queue",
    "/v55/guardians-queue/cancel": "/v55/guardians-queue",
    "/v55/guardians-queue/retry": "/v55/guardians-queue",
    "/v55/guardians-queue/process": "/v55/guardians-queue",
}
_TITLES = {
    "/v55": "Centre V5.5", "/v55/messages": "Messagerie interne",
    "/v55/files": "Fichiers gérés", "/v55/documents": "Documents riches",
    "/v55/dashboard": "Votre tableau de bord",
    "/v55/theme": "Votre thème", "/v55/rules": "Règles visuelles",
    "/v55/reports": "Rapports et graphiques",
    "/v55/transfer": "Import et export",
    "/v55/activity": "Journal d'activité", "/v55/help": "Centre d'aide",
    "/v55/guardians-queue": "File des Gardiens",
}


def register(app):
    """Branche le service V5.5 sur l'application (app.v55)."""
    if getattr(app, "v55", None) is None:
        app.v55 = V55Service(app.db)
    return app.v55


def get_service(app):
    """Service V5.5 de l'application, créé au premier accès si besoin."""
    return register(app)


def can55(user, permission):
    """Permission V5.5 : identité si fusionnée, sinon table par rôle."""
    if user is None or not getattr(user, "is_active", False):
        return False
    if user.can(permission):
        return True
    return permission in PERMISSIONS_55.get(user.role, frozenset())


def _int(form, key, default=0):
    raw = str(form.get(key) or default)
    if len(raw) > 12:  # V6 : pas d'entier géant vers SQLite
        raise V55Error(f"Valeur numérique invalide : {key}.")
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise V55Error(f"Valeur numérique invalide : {key}.")


def _page(query):
    try:
        return max(1, min(100000, int((query or {}).get("page") or 1)))
    except (TypeError, ValueError):
        return 1


def _theme_style(service, user, theme):
    """Style du Centre V5.5 : variables globales du layout si un thème
    personnalisé existe (mêmes variables que views.layout recevra),
    sinon les --v55-* du thème par défaut pour l'aperçu."""
    return service.theme_css_global(user) or service.theme_css(theme)


def _render(app, handler, user, csrf, path, query=None, notice="",
            error="", produced=None, outcomes=None):
    service = get_service(app)
    query = query or {}
    if path == "/v55":
        theme = service.get_theme(user)
        body = views55.hub_page(
            user, csrf, service.hub_summary(user), service.get_layout(user),
            theme, _theme_style(service, user, theme), notice, error)
    elif path == "/v55/messages":
        box = query.get("box") if query.get("box") in ("recu", "envoye") \
            else "recu"
        prefill = {}
        if query.get("reply_to"):
            prefill = {"reply_to_id": query.get("reply_to", ""),
                       "recipient_id": query.get("recipient_id", ""),
                       "subject": query.get("subject", "")}
        body = views55.messages_page(
            user, csrf, service.inbox(user, box, _page(query)),
            service.list_recipients(user), notice, error, prefill)
    elif path == "/v55/files":
        body = views55.files_page(
            user, csrf, service.list_files(user, _page(query)),
            notice, error)
    elif path == "/v55/documents":
        body = views55.documents_page(
            user, csrf, service.list_rich_documents(user, _page(query)),
            notice, error)
    elif path == "/v55/dashboard":
        body = views55.dashboard_page(user, csrf, service.get_layout(user),
                                      notice, error)
    elif path == "/v55/theme":
        theme = service.get_theme(user)
        body = views55.theme_page(
            user, csrf, theme, _theme_style(service, user, theme),
            notice, error,
            strict_aaa=str(query.get("strict_aaa", "")) == "1")
    elif path == "/v55/rules":
        body = views55.rules_page(
            user, csrf, service.list_visual_rules(user),
            service.rule_metrics(user), produced, notice, error)
    elif path == "/v55/reports":
        body = views55.reports_page(
            user, csrf, service.chart_series(user),
            service.report_sections(user), notice, error)
    elif path == "/v55/transfer":
        body = views55.transfer_page(user, csrf, notice, error)
    elif path == "/v55/activity":
        filters = {key: query.get(key, "")
                   for key in ("event", "actor", "since", "until")}
        try:
            listing = service.activity_log(user, page=_page(query), **filters)
        except V55Error as exc:
            listing = service.activity_log(user, page=1)
            error = error or str(exc)
            filters = {key: "" for key in filters}
        body = views55.activity_page(user, csrf, listing, filters,
                                     notice, error)
    elif path == "/v55/help":
        body = views55.help_page(
            user, csrf, service.search_help(user, query.get("q", "")),
            query.get("q", ""), notice, error)
    elif path == "/v55/guardians-queue":
        status = query.get("status", "")
        try:
            listing = service.list_guardian_queue(user, status,
                                                  _page(query))
        except V55Error as exc:
            listing = service.list_guardian_queue(user, "", 1)
            status, error = "", error or str(exc)
        body = views55.guardians_queue_page(
            user, csrf, listing, can55(user, "guardians.queue.manage"),
            status, outcomes, notice, error,
            liaison=ollama_runner_status(getattr(app, "assistant", None)))
    else:
        return False
    handler.page(user, csrf, _TITLES.get(path, "IMPERIUM OS V5.5"), body)
    return True


def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET /v55/* : True si traitée, False sinon (permission
    revérifiée)."""
    query = query or {}
    service = None

    def svc():
        """Service V5.5, créé seulement si la route en a besoin."""
        nonlocal service
        if service is None:
            service = get_service(app)
        return service

    match = _DOWNLOAD_RE.match(path)
    if match:
        if not can55(user, "files.use"):
            handler.forbidden(user)
            return True
        try:
            download = svc().download_file(user, int(match.group(1)),
                                           handler.ip)
        except V55Error as exc:
            if "phrase secrète" in str(exc):
                return _render(app, handler, user, csrf, "/v55/files",
                               error=str(exc), query={})
            handler.not_found(user, csrf, cookies)
            return True
        safe_name = re.sub(r'[^A-Za-z0-9._-]', "_", download["name"]) \
            or "fichier"
        handler.send_bytes(
            download["data"], download["content_type"],
            disposition=f'attachment; filename="{safe_name}"')
        return True
    match = _MESSAGE_RE.match(path)
    if match:
        if not can55(user, "messages.use"):
            handler.forbidden(user)
            return True
        try:
            message = svc().get_message(user, int(match.group(1)))
        except V55Error:
            handler.not_found(user, csrf, cookies)
            return True
        handler.page(user, csrf, message["subject"],
                     views55.message_detail_page(user, csrf, message))
        return True
    match = _DOCUMENT_RE.match(path)
    if match:
        if not can55(user, "richdocs.use"):
            handler.forbidden(user)
            return True
        try:
            document = svc().get_rich_document(user, int(match.group(1)))
            versions = svc().list_document_versions(user, document["id"])
        except V55Error:
            handler.not_found(user, csrf, cookies)
            return True
        handler.page(user, csrf, document["title"],
                     views55.document_detail_page(user, csrf, document,
                                                  versions))
        return True
    match = _HELP_RE.match(path)
    if match and path not in GET_ROUTES:
        if not can55(user, "help.view"):
            handler.forbidden(user)
            return True
        try:
            topic = svc().get_help_topic(user, match.group(1))
        except V55Error:
            handler.not_found(user, csrf, cookies)
            return True
        handler.page(user, csrf, topic["title"],
                     views55.help_topic_page(user, csrf, topic))
        return True
    if path not in GET_ROUTES:
        return False
    if not can55(user, _GET_PERMISSION[path]):
        handler.forbidden(user)
        return True
    if path == "/v55/reports.pdf":
        handler.send_bytes(
            svc().report_pdf(user, handler.ip), "application/pdf",
            disposition='attachment; filename="rapport-imperial-v55.pdf"')
        return True
    if path in ("/v55/transfer/export.json", "/v55/transfer/export.csv"):
        module = query.get("module", "")
        try:
            if path.endswith(".json"):
                data = svc().export_json(
                    user, module,
                    include_data=query.get("data") == "1", ip=handler.ip)
                handler.send_bytes(
                    data.encode("utf-8"), "application/json; charset=utf-8",
                    disposition=f'attachment; filename="imperium-v55-'
                                f'{module}.json"')
            else:
                data = svc().export_csv(user, module, handler.ip)
                handler.send_bytes(
                    data.encode("utf-8-sig"), "text/csv; charset=utf-8",
                    disposition=f'attachment; filename="imperium-v55-'
                                f'{module}.csv"')
        except V55Error:
            handler.not_found(user, csrf, cookies)
        return True
    return _render(app, handler, user, csrf, path, query=query,
                   notice=str(query.get("notice", ""))[:300])


def handle_post(app, handler, user, csrf, path, form, files=None) -> bool:
    """Routes POST /v55/* (CSRF déjà vérifié) : True si traitée, False sinon.
    Routes POST /v55/* (CSRF déjà vérifié) : True si traitée, False sinon."""
    if path not in POST_ROUTES:
        return False
    if not can55(user, _POST_PERMISSION[path]):
        handler.forbidden(user)
        return True
    service = get_service(app)
    ip = handler.ip
    form = form or {}
    files = files or {}
    produced = outcomes = None
    try:
        if path == "/v55/messages":
            reply_to = form.get("reply_to_id") or None
            service.send_message(
                user, _int(form, "recipient_id"), form.get("subject"),
                form.get("body", ""),
                _int(form, "reply_to_id") if reply_to else None, ip)
            notice = "Message envoyé. 7874 le garde sous scellés."
        elif path == "/v55/messages/delete":
            service.delete_message(user, _int(form, "message_id"), ip)
            notice = "Message retiré de votre boîte."
        elif path == "/v55/files":
            upload = files.get("upload") or {}
            if not upload.get("data"):
                raise V55Error("Aucun fichier reçu : choisissez un fichier "
                               "à déposer.")
            passphrase = form.get("passphrase") or None
            service.upload_file(user, upload.get("filename", ""),
                                upload["data"],
                                form.get("visibility", "privé"), ip,
                                passphrase=passphrase)
            notice = ("Fichier déposé, chiffré et scellé (SHA-256 "
                      "consignée). Gardez votre phrase secrète : sans "
                      "elle, le fichier est perdu."
                      if passphrase else
                      "Fichier déposé et scellé (SHA-256 consignée).")
        elif path == "/v55/files/text":
            passphrase = form.get("passphrase") or None
            service.upload_file(
                user, form.get("name", ""),
                str(form.get("content", "")).encode("utf-8"),
                form.get("visibility", "privé"), ip,
                passphrase=passphrase)
            notice = ("Fichier texte créé et chiffré."
                      if passphrase else "Fichier texte créé.")
        elif path == "/v55/files/delete":
            service.delete_file(user, _int(form, "file_id"), ip)
            notice = "Fichier supprimé, quota libéré."
        elif path == "/v55/files/download":
            download = service.download_file(
                user, _int(form, "file_id"), ip,
                passphrase=form.get("passphrase") or None)
            safe_name = re.sub(r'[^A-Za-z0-9._-]', "_",
                               download["name"]) or "fichier"
            handler.send_bytes(
                download["data"], download["content_type"],
                disposition=f'attachment; filename="{safe_name}"')
            return True
        elif path == "/v55/files/encrypt":
            service.encrypt_existing_file(
                user, _int(form, "file_id"),
                form.get("passphrase") or "", ip)
            notice = ("Fichier chiffré. Gardez votre phrase secrète : "
                      "sans elle, le fichier est perdu.")
        elif path == "/v55/files/rotate":
            service.rotate_file_passphrase(
                user, _int(form, "file_id"),
                form.get("old_passphrase") or "",
                form.get("new_passphrase") or "", ip)
            notice = "Phrase secrète du fichier changée."
        elif path == "/v55/documents":
            service.create_rich_document(
                user, form.get("title"), form.get("body_md", ""),
                form.get("visibility", "privé"), ip)
            notice = "Document créé (version 1)."
        elif path == "/v55/documents/update":
            version = service.update_rich_document(
                user, _int(form, "document_id"), form.get("title"),
                form.get("body_md", ""), form.get("visibility"), ip)
            notice = f"Document enregistré en version {version}."
        elif path == "/v55/documents/delete":
            service.delete_rich_document(user, _int(form, "document_id"), ip)
            notice = "Document supprimé."
        elif path == "/v55/documents/restore":
            version = service.restore_document_version(
                user, _int(form, "document_id"), _int(form, "version"), ip)
            notice = f"Ancienne version restaurée comme version {version}."
        elif path == "/v55/dashboard":
            service.save_layout(user, service.parse_layout_form(form), ip)
            notice = "Disposition enregistrée. Le Centre V5.5 est à vous."
        elif path == "/v55/dashboard/reorder":
            # Glisser-déposer / boutons monter-descendre (fetch, CSRF
            # vérifié par web.py avant dispatch comme tout POST).
            ordered = [part.strip() for part in
                       str(form.get("order_csv", "")).split(",")
                       if part.strip()]
            service.reorder_layout(user, ordered, ip)
            notice = "Ordre des widgets enregistré."
        elif path == "/v55/theme":
            strict_aaa = str(form.get("strict_aaa", "")) == "1"
            if strict_aaa:
                # V7.5 : seuil AAA 7:1 (fond ET surface) vérifié
                # avant tout enregistrement ; l'erreur porte le
                # ratio mesuré.
                try:
                    views55.validate_theme_contrast(
                        form.get("background"), form.get("text_color"),
                        strict_aaa=True, surface=form.get("surface"))
                except ValueError as exc:
                    raise V55Error(str(exc)) from None
            theme = service.save_theme(
                user, form.get("name"), form.get("background"),
                form.get("surface"), form.get("text_color"),
                form.get("accent"), ip)
            notice = (f"Thème « {theme['name']} » appliqué "
                      f"(contraste {theme['contrast']}"
                      f"{', AAA strict vérifié' if strict_aaa else ''}).")
        elif path == "/v55/theme/reset":
            service.reset_theme(user, ip)
            notice = "Thème noir et or restauré."
        elif path == "/v55/rules":
            conditions = []
            for index in (1, 2, 3):
                if form.get(f"field_{index}"):
                    conditions.append({
                        "field": form.get(f"field_{index}"),
                        "op": form.get(f"op_{index}", ">"),
                        "value": _int(form, f"value_{index}")})
            actions = []
            for index in (1, 2):
                if form.get(f"action_kind_{index}"):
                    actions.append({
                        "kind": form.get(f"action_kind_{index}"),
                        "text": form.get(f"action_text_{index}", "")})
            service.create_visual_rule(user, form.get("name"), conditions,
                                       actions, form.get("logic", "all"),
                                       ip)
            notice = "Règle visuelle créée et active."
        elif path == "/v55/rules/toggle":
            enabled = service.toggle_visual_rule(user, _int(form, "rule_id"),
                                                 ip)
            notice = "Règle activée." if enabled else "Règle désactivée."
        elif path == "/v55/rules/delete":
            service.delete_visual_rule(user, _int(form, "rule_id"), ip)
            notice = "Règle supprimée."
        elif path == "/v55/rules/run":
            produced = service.run_visual_rules(user, ip)
            notice = (f"{len(produced)} déclenchement(s)."
                      if produced else
                      "Aucun déclenchement : tout est en ordre, "
                      "Votre Majesté.")
        elif path == "/v55/transfer/import":
            result = service.import_json(user, form.get("module", ""),
                                         form.get("payload", ""), ip)
            notice = (f"Import terminé : {result['imported']} élément(s) "
                      f"importé(s), {result['ignored']} ignoré(s).")
        elif path == "/v55/transfer/import-csv":
            result = service.import_csv_documents(
                user, form.get("payload", ""), ip)
            notice = (f"Import CSV terminé : {result['imported']} "
                      f"document(s), {result['ignored']} ignoré(s).")
        elif path == "/v55/help/favorite":
            favorite = service.toggle_help_favorite(
                user, form.get("topic_id", ""), ip)
            notice = ("Sujet ajouté à vos favoris." if favorite
                      else "Sujet retiré de vos favoris.")
        elif path == "/v55/guardians-queue":
            service.enqueue_guardian_mission(
                user, form.get("guardian"), form.get("title"),
                form.get("detail", ""), form.get("priority", "Normale"),
                form.get("scheduled_for", ""), ip)
            notice = "Mission mise en file pour le Gardien choisi."
        elif path == "/v55/guardians-queue/cancel":
            service.cancel_guardian_mission(user, _int(form, "mission_id"),
                                            ip)
            notice = "Mission annulée."
        elif path == "/v55/guardians-queue/retry":
            service.retry_guardian_mission(user, _int(form, "mission_id"), ip)
            notice = "Mission remise en file."
        elif path == "/v55/guardians-queue/process":
            # Runner Ollama réel, construit seulement si la sonde dit
            # le modèle configuré joignable ET présent ; sinon attente
            # honnête inchangée (missions « Prête », rien de prétendu).
            assistant = getattr(app, "assistant", None)
            liaison = ollama_runner_status(assistant)
            runner = build_ollama_runner(assistant, user=user,
                                         status=liaison)
            outcomes = service.process_guardian_queue(
                user, runner=runner, limit=_int(form, "limit", 5), ip=ip)
            if not outcomes:
                notice = "Aucune mission due pour le moment."
            elif runner is None:
                notice = (f"{len(outcomes)} mission(s) due(s) marquée(s) "
                          f"prête(s). {liaison['reason']}")
            else:
                done = sum(1 for o in outcomes
                           if o["status"] == "Terminée")
                failed = sum(1 for o in outcomes
                             if o["status"] == "Échouée")
                notice = (f"File traitée par le modèle local "
                          f"« {liaison['model']} » : {done} terminée(s), "
                          f"{failed} échouée(s). Rapports consignés "
                          "dans la file, à votre validation.")
        else:  # pragma: no cover
            return False
    except V55Error as exc:
        query = {}
        if path == "/v55/theme" and str(form.get("strict_aaa", "")) == "1":
            query = {"strict_aaa": "1"}
        return _render(app, handler, user, csrf, _POST_BACK[path],
                       error=str(exc), query=query)
    # Post/Redirect/Get (V5.5) : un rechargement ne rejoue pas l'action.
    if hasattr(handler, "redirect"):
        handler.redirect(
            f"{_POST_BACK[path]}?notice={quote(notice)}")
        return True
    return _render(app, handler, user, csrf, _POST_BACK[path],
                   notice=notice, produced=produced, outcomes=outcomes,
                   query={})
