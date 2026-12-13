"""Routage V6.0 d'IMPERIUM OS — routes sous /v60/* et /events/stream.

Contrat identique à web55 : handle_get/handle_post retournent True si
la route est traitée, False sinon. Le CSRF est vérifié par web.py
AVANT le dispatch (urlencoded et multipart) ; les permissions sont
revérifiées ici à chaque route, côté serveur, et une troisième fois
dans empire60 (visibilité d'objet comprise). Post/Redirect/Get sur
les POST : un rechargement ne rejoue pas l'action.

Flux SSE ``GET /events/stream`` : authentifié (session vérifiée par
web.py avant dispatch, comme toutes les routes), permission
``events.stream`` + ``notifications.view``, curseur ``?since=`` ou
en-tête ``Last-Event-ID``, événement initial ``pret``, un événement
``notification`` par notification, battement de cœur en commentaire
SSE toutes les 15 s, fermeture propre après ~55 s (le navigateur se
reconnecte avec le curseur ; ``?duree=`` borné 0–60 s pour les
tests). Limites honnêtes : une connexion par onglet, pas de
WebSocket, les notifications restent en base — rien n'est perdu si
le flux tombe, le repli polling JSON (/v60/notifications.json) et le
polling existant de la salle de contrôle sont inchangés.

Intégration par le coordinateur (web.py) : import web60, dispatch
GET/POST (urlencoded + multipart) après web55, ``web60.register``
+ ``migrate_v8`` au démarrage, borne de restauration portée à 8.
"""
from __future__ import annotations

import json
import re
import time
from urllib.parse import quote, urlparse

from . import views60
from .empire60 import LIST_MODULES, PERMISSIONS_60, V60Error, V60Service

# Entrées de navigation suggérées (section « V6.0 » dans views.layout,
# à brancher par le coordinateur : views.py n'est pas touché ici).
NAV_ITEMS = (
    ("/v60", "control", "Centre V6.0", "v60.view"),
    ("/v60/favoris", "archives", "Vos favoris", "favorites.use"),
    ("/v60/listes/decisions", "decisions", "Listes et vues",
     "savedviews.use"),
    ("/v60/import", "archives", "Import guidé", "v60.view"),
    ("/v60/notifications", "notifications", "Temps réel",
     "events.stream"),
    ("/v60/corbeille", "archives", "Corbeille unifiée", "trash.manage"),
)

_OBJECT_RE = re.compile(
    r"^/v60/objets/(decision|document|objectif|tache|personnel|"
    r"departement)/(\d+)$")
_LIST_RE = re.compile(r"^/v60/listes/([a-z]+)$")
_IMPORT_RE = re.compile(r"^/v60/import/(\d+)$")
_IMPORT_ACTION_RE = re.compile(
    r"^/v60/import/(\d+)/(correspondance|confirmer|annuler)$")

_GET_PERMISSION = {
    "/v60": "v60.view",
    "/v60/favoris": "favorites.use",
    "/v60/vues": "savedviews.use",
    "/v60/import": "v60.view",
    "/v60/corbeille": "trash.manage",
    "/v60/notifications": "events.stream",
    "/v60/notifications.json": "notifications.view",
    "/events/stream": "events.stream",
}
_POST_PERMISSION = {
    "/v60/favoris/basculer": "favorites.use",
    "/v60/favoris/epingle": "favorites.use",
    "/v60/favoris/deplacer": "favorites.use",
    "/v60/commentaires": "comments.use",
    "/v60/commentaires/supprimer": "comments.use",
    "/v60/vues": "savedviews.use",
    "/v60/vues/supprimer": "savedviews.use",
    "/v60/import/apercu": "v60.view",
    "/v60/corbeille/restaurer": "trash.manage",
    "/v60/corbeille/purger": "trash.manage",
}
_TITLES = {
    "/v60": "Centre V6.0", "/v60/favoris": "Vos favoris",
    "/v60/vues": "Vos vues enregistrées", "/v60/import": "Import guidé",
    "/v60/corbeille": "Corbeille globale unifiée",
    "/v60/notifications": "Notifications en direct",
}

SSE_DEFAULT_SECONDS = 55
SSE_MAX_SECONDS = 60
SSE_HEARTBEAT_SECONDS = 15
SSE_POLL_SECONDS = 1.0


def register(app):
    """Branche le service V6.0 sur l'application (app.v60)."""
    if getattr(app, "v60", None) is None:
        app.v60 = V60Service(app.db)
    return app.v60


def get_service(app):
    """Service V6.0 de l'application, créé au premier accès si besoin."""
    return register(app)


def can60(user, permission):
    """Permission V6.0 : identité si fusionnée, sinon table par rôle ;
    les permissions existantes (trash.manage…) passent par user.can."""
    if user is None or not getattr(user, "is_active", False):
        return False
    if user.can(permission):
        return True
    return permission in PERMISSIONS_60.get(user.role, frozenset())


def _int(form, key, default=0):
    raw = str(form.get(key) or default)
    if len(raw) > 12:  # comme V5/V5.5 : pas d'entier géant vers SQLite
        raise V60Error(f"Valeur numérique invalide : {key}.")
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise V60Error(f"Valeur numérique invalide : {key}.")


def _back_path(handler, default):
    """Page de retour après POST : Referer interne validé, sinon
    défaut. Jamais d'URL externe (anti open-redirect)."""
    headers = getattr(handler, "headers", None)
    referer = ""
    if headers is not None:
        try:
            referer = headers.get("Referer", "") or ""
        except Exception:
            referer = ""
    path = urlparse(referer).path if referer else ""
    if path.startswith("/") and not path.startswith("//") and \
            "\\" not in path and len(path) <= 300:
        return path
    return default


def _redirect(handler, path, notice="", error=""):
    if error:
        location = f"{path}?erreur={quote(error)}"
    elif notice:
        location = f"{path}?notice={quote(notice)}"
    else:
        location = path
    handler.redirect(location)
    return True


def _notice_error(query):
    query = query or {}
    return (str(query.get("notice") or "")[:300],
            str(query.get("erreur") or "")[:300])


# --------------------------------------------------------------------- GET
def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET /v60/* et flux SSE : True si traitée, False sinon."""
    query = query or {}
    service = get_service(app)
    notice, error = _notice_error(query)

    match = _OBJECT_RE.match(path)
    if match:
        if not can60(user, "v60.view"):
            handler.forbidden(user)
            return True
        try:
            detail = service.object_detail(
                user, match.group(1), int(match.group(2)))
        except V60Error:
            handler.not_found(user, csrf, cookies)
            return True
        handler.page(user, csrf, detail["title"],
                     views60.object_page(user, csrf, detail,
                                         notice, error))
        return True

    match = _LIST_RE.match(path)
    if match:
        module = match.group(1)
        if module not in LIST_MODULES:
            return False
        if not can60(user, LIST_MODULES[module]["permission"]):
            handler.forbidden(user)
            return True
        listing = service.list_module(user, module, query)
        handler.page(
            user, csrf, listing["label"],
            views60.list_page(user, csrf, listing,
                              service.list_saved_views(user, module),
                              notice, error))
        return True

    match = _IMPORT_RE.match(path)
    if match:
        if not can60(user, "v60.view"):
            handler.forbidden(user)
            return True
        try:
            preview = service.import_preview(
                user, int(match.group(1)))
        except V60Error:
            handler.not_found(user, csrf, cookies)
            return True
        handler.page(user, csrf, "Aperçu d'import",
                     views60.import_preview_page(user, csrf, preview,
                                                 notice, error))
        return True

    if path not in _GET_PERMISSION:
        return False
    if not can60(user, _GET_PERMISSION[path]):
        handler.forbidden(user)
        return True

    if path == "/events/stream":
        return _stream_events(app, handler, user, query)
    if path == "/v60/notifications.json":
        try:
            since = int(query.get("since") or 0)
        except (TypeError, ValueError):
            since = 0
        handler.send_json(service.notifications_since(user, since))
        return True
    if path == "/v60":
        body = views60.hub_page(
            user, csrf, service.hub_summary(user),
            can_import=bool(service.import_targets(user)),
            can_trash=user.can("trash.manage"),
            notice=notice, error=error)
    elif path == "/v60/favoris":
        try:
            items = service.list_favorites(
                user, query.get("kind", ""), query.get("q", ""))
        except V60Error as exc:
            items, error = service.list_favorites(user), error or str(exc)
        body = views60.favorites_page(
            user, csrf, items, service.pinnable_pages(user),
            query.get("kind", ""), query.get("q", ""), notice, error)
    elif path == "/v60/vues":
        body = views60.saved_views_page(
            user, csrf, service.list_saved_views(user), notice, error)
    elif path == "/v60/import":
        body = views60.import_page(
            user, csrf, service.import_targets(user),
            service.list_import_sessions(user), notice, error)
    elif path == "/v60/corbeille":
        try:
            page = max(1, int(query.get("page") or 1))
        except (TypeError, ValueError):
            page = 1
        trash = service.unified_trash(
            user, kind=query.get("kind", ""), q=query.get("q", ""),
            sort=query.get("tri", "date"),
            direction=query.get("sens", "desc"), page=page)
        body = views60.trash_page(user, csrf, trash, notice, error)
    elif path == "/v60/notifications":
        body = views60.notifications_page(
            user, csrf, service.notifications_since(user, 0),
            notice, error)
    else:  # pragma: no cover
        return False
    handler.page(user, csrf, _TITLES.get(path, "IMPERIUM OS V6.0"), body)
    return True


# --------------------------------------------------------------------- SSE
def _sse_write(handler, text):
    data = text.encode("utf-8")
    write = getattr(handler, "_write", None)
    if callable(write):
        write(data)
    else:
        handler.wfile.write(data)
    flush = getattr(getattr(handler, "wfile", None), "flush", None)
    if callable(flush):
        flush()


def _stream_events(app, handler, user, query):
    """Flux SSE borné : événement initial, notifications nouvelles,
    battement de cœur, fermeture propre (reconnexion navigateur)."""
    service = get_service(app)
    if not can60(user, "notifications.view"):
        handler.forbidden(user)
        return True
    headers = getattr(handler, "headers", None)
    last_event_id = ""
    if headers is not None:
        try:
            last_event_id = headers.get("Last-Event-ID", "") or ""
        except Exception:
            last_event_id = ""
    try:
        since = int(query.get("since") or last_event_id or 0)
    except (TypeError, ValueError):
        since = 0
    try:
        duration = float(query.get("duree", SSE_DEFAULT_SECONDS))
    except (TypeError, ValueError):
        duration = SSE_DEFAULT_SECONDS
    duration = max(0.0, min(float(SSE_MAX_SECONDS), duration))

    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("X-Accel-Buffering", "no")
    security = getattr(handler, "_security_headers", None)
    if callable(security):
        security()
    handler.end_headers()
    # Pas de Content-Length : le flux se termine par fermeture, le
    # navigateur reconnecte avec Last-Event-ID.
    handler.close_connection = True

    deadline = time.monotonic() + duration
    last_heartbeat = time.monotonic()
    try:
        state = service.notifications_since(user, since)
        _sse_write(
            handler,
            f"id: {state['last_id']}\nevent: pret\n"
            f"data: {json.dumps({'last_id': state['last_id'], 'unread': state['unread']}, ensure_ascii=False)}\n\n")
        since = state["last_id"]
        for item in state["items"]:
            _sse_write(
                handler,
                f"id: {item['id']}\nevent: notification\n"
                f"data: {json.dumps(item, ensure_ascii=False)}\n\n")
        while time.monotonic() < deadline:
            time.sleep(min(SSE_POLL_SECONDS,
                           max(0.0, deadline - time.monotonic())))
            state = service.notifications_since(user, since)
            for item in state["items"]:
                _sse_write(
                    handler,
                    f"id: {item['id']}\nevent: notification\n"
                    f"data: {json.dumps(item, ensure_ascii=False)}\n\n")
                since = item["id"]
                last_heartbeat = time.monotonic()
            if time.monotonic() - last_heartbeat >= \
                    SSE_HEARTBEAT_SECONDS:
                _sse_write(handler, ": battement de coeur 7874\n\n")
                last_heartbeat = time.monotonic()
    except (BrokenPipeError, ConnectionAbortedError,
            ConnectionResetError, TimeoutError, OSError):
        # Onglet fermé / navigateur parti : fin normale du flux.
        handler.close_connection = True
    return True


# -------------------------------------------------------------------- POST
def handle_post(app, handler, user, csrf, path, form, files=None) -> bool:
    """Routes POST /v60/* (CSRF déjà vérifié) : True si traitée, False sinon.
    Routes POST /v60/* (CSRF déjà vérifié) : True si traitée, False sinon."""
    form = form or {}
    files = files or {}
    service = get_service(app)
    ip = handler.ip

    import_match = _IMPORT_ACTION_RE.match(path)
    if import_match:
        if not can60(user, "v60.view"):
            handler.forbidden(user)
            return True
        session_id = int(import_match.group(1))
        action = import_match.group(2)
        back = f"/v60/import/{session_id}"
        try:
            if action == "correspondance":
                mapping = {}
                preview = service.import_preview(user, session_id)
                for field, _label, _req in preview["fields"]:
                    mapping[field] = form.get(f"map_{field}", "")
                service.import_preview(user, session_id, mapping)
                return _redirect(
                    handler, back,
                    notice="Correspondance appliquée et revalidée.")
            if action == "confirmer":
                result = service.confirm_import(
                    user, session_id, form.get("mode", "valides"), ip)
                return _redirect(
                    handler, "/v60/import",
                    notice=f"Import confirmé : {result['imported']} "
                           f"ligne(s) importée(s), "
                           f"{result['ignored']} ignorée(s).")
            service.cancel_import(user, session_id, ip)
            return _redirect(
                handler, "/v60/import",
                notice="Aperçu annulé : rien n'a été écrit.")
        except V60Error as exc:
            return _redirect(handler, back, error=str(exc))

    if path not in _POST_PERMISSION:
        return False
    if not can60(user, _POST_PERMISSION[path]):
        handler.forbidden(user)
        return True

    try:
        if path == "/v60/favoris/basculer":
            state = service.toggle_favorite(
                user, form.get("kind", ""), form.get("ref_id", ""),
                pinned=form.get("pinned") == "1", ip=ip)
            messages = {
                "ajoute": "Ajouté à vos favoris.",
                "epingle": "Épinglé en tête de vos favoris.",
                "desepingle": "Désépinglé (reste en favori).",
                "retire": "Retiré de vos favoris.",
            }
            return _redirect(
                handler, _back_path(handler, "/v60/favoris"),
                notice=messages[state])
        if path == "/v60/favoris/epingle":
            pinned = service.set_pinned(
                user, _int(form, "favorite_id"),
                form.get("pinned") == "1", ip)
            return _redirect(
                handler, _back_path(handler, "/v60/favoris"),
                notice="Épinglé." if pinned else "Désépinglé.")
        if path == "/v60/favoris/deplacer":
            moved = service.move_favorite(
                user, _int(form, "favorite_id"),
                form.get("direction", ""), ip)
            return _redirect(
                handler, "/v60/favoris",
                notice="Ordre mis à jour." if moved else
                "Déjà en limite de votre ordre.")
        if path == "/v60/commentaires":
            kind, ref_id = form.get("kind", ""), _int(form, "ref_id")
            parent = form.get("parent_id") or None
            service.add_comment(
                user, kind, ref_id, form.get("body", ""),
                _int(form, "parent_id") if parent else None, ip)
            # Retour à la fiche d'origine (ancienne fiche ou fiche
            # V6.0) : Referer interne validé, jamais d'URL externe.
            return _redirect(
                handler,
                _back_path(handler, f"/v60/objets/{kind}/{ref_id}"),
                notice="Commentaire publié.")
        if path == "/v60/commentaires/supprimer":
            service.delete_comment(user, _int(form, "comment_id"), ip)
            return _redirect(
                handler, _back_path(handler, "/v60"),
                notice="Commentaire supprimé.")
        if path == "/v60/vues":
            module = form.get("module", "")
            service.save_view(
                user, module, form.get("name", ""),
                {key: form.get(key, "")
                 for key in ("q", "statut", "tri", "sens")}, ip)
            return _redirect(
                handler, f"/v60/listes/{module}",
                notice=f"Vue « {form.get('name', '')} » enregistrée.")
        if path == "/v60/vues/supprimer":
            service.delete_saved_view(user, _int(form, "view_id"), ip)
            return _redirect(handler, "/v60/vues",
                             notice="Vue supprimée.")
        if path == "/v60/import/apercu":
            payload = form.get("payload", "")
            fmt = form.get("format", "csv")
            upload = files.get("upload") or {}
            if upload.get("data"):
                payload = upload["data"].decode("utf-8-sig", "replace")
                if str(upload.get("filename", "")).lower() \
                        .endswith(".json"):
                    fmt = "json"
            preview = service.start_import(
                user, form.get("target", ""), fmt, payload, ip)
            return _redirect(handler, f"/v60/import/{preview['id']}")
        if path == "/v60/corbeille/purger":
            result = service.purge_trash(
                user, form.get("confirmation", ""),
                acknowledged=form.get("acknowledged") == "1",
                expected_count=form.get("expected_count"), ip=ip)
            return _redirect(
                handler, "/v60/corbeille",
                notice=f"Corbeille purgée définitivement : "
                       f"{result['purged']} élément(s) supprimé(s).")
        if path == "/v60/corbeille/restaurer":
            result = service.restore_trash_item(
                user, form.get("source", ""),
                trash_id=form.get("trash_id") or None,
                kind=form.get("kind", ""),
                ref_id=form.get("ref_id") or None, ip=ip)
            return _redirect(
                handler, "/v60/corbeille",
                notice=f"« {result['title']} » restauré.")
    except V60Error as exc:
        # Réaffichage avec erreur sur la page concernée (PRG aussi
        # pour les erreurs : le message voyage en paramètre borné).
        defaults = {
            "/v60/favoris/basculer": "/v60/favoris",
            "/v60/favoris/epingle": "/v60/favoris",
            "/v60/favoris/deplacer": "/v60/favoris",
            "/v60/vues": "/v60/vues",
            "/v60/vues/supprimer": "/v60/vues",
            "/v60/import/apercu": "/v60/import",
            "/v60/corbeille/restaurer": "/v60/corbeille",
            "/v60/corbeille/purger": "/v60/corbeille",
            "/v60/commentaires/supprimer": "/v60",
        }
        if path == "/v60/commentaires":
            kind = form.get("kind", "")
            ref_id = form.get("ref_id", "")
            if kind in ("decision", "document", "objectif", "tache",
                        "personnel", "departement") and \
                    str(ref_id).isdigit():
                return _redirect(
                    handler,
                    _back_path(handler,
                               f"/v60/objets/{kind}/{ref_id}"),
                    error=str(exc))
            return _redirect(handler, "/v60", error=str(exc))
        return _redirect(
            handler,
            _back_path(handler, defaults.get(path, "/v60"))
            if path.startswith("/v60/favoris") else
            defaults.get(path, "/v60"),
            error=str(exc))
    return False  # pragma: no cover
