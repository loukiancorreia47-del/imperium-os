"""Routage V6.5 d'IMPERIUM OS — routes sous /v65/*.

Contrat identique à web60 : handle_get/handle_post retournent True si
la route est traitée, False sinon. Le CSRF est vérifié par web.py
AVANT le dispatch ; les permissions sont revérifiées ici à chaque
route, côté serveur, et une troisième fois dans empire65.
Post/Redirect/Get sur les POST d'action ; le résumé répond en page
(aucun état modifié, aucun rejeu dangereux).

La présentation plein écran est un document HTML autonome (sans
layout) : elle est servie telle quelle, CSP inchangée (nonce par
réponse, aucune ressource externe).
"""
from __future__ import annotations

from urllib.parse import quote

from . import views65
from .empire65 import PERMISSIONS_65, V65Error, V65Service, ensure_schema

NAV_ITEMS = (
    ("/v65", "control", "Centre V6.5", "v65.view"),
    ("/v65/suggestions", "chat", "Suggestions de 7874",
     "suggestions.view"),
    ("/v65/recherche", "search", "Recherche sémantique", "semantic.view"),
    ("/v65/recurrences", "audit", "Planification récurrente",
     "recurrence.use"),
    ("/v65/rappels", "notifications", "Rappels intelligents",
     "reminders.use"),
    ("/v65/tableau", "control", "Tableau par rôle", "v65.view"),
    ("/v65/bureau", "control", "Bureau de l'Empereur", "v65.view"),
    ("/v65/presentation", "control", "Présentation plein écran",
     "presentation.view"),
)

_GET_PERMISSION = {
    "/v65": "v65.view",
    "/v65/suggestions": "suggestions.view",
    "/v65/resume": "v65.view",
    "/v65/recherche": "semantic.view",
    "/v65/recurrences": "recurrence.use",
    "/v65/rappels": "reminders.use",
    "/v65/tableau": "v65.view",
    "/v65/bureau": "v65.view",
    "/v65/presentation": "presentation.view",
}
_POST_PERMISSION = {
    "/v65/resume": "v65.view",
    "/v65/recurrences": "recurrence.manage",
    "/v65/recurrences/basculer": "recurrence.manage",
    "/v65/recurrences/generer": "recurrence.manage",
    "/v65/rappels/envoyer": "reminders.use",
}
_TITLES = {
    "/v65": "Centre V6.5",
    "/v65/suggestions": "Suggestions de 7874",
    "/v65/resume": "Résumé extractif",
    "/v65/recherche": "Recherche sémantique locale",
    "/v65/recurrences": "Planification récurrente",
    "/v65/rappels": "Rappels intelligents",
    "/v65/tableau": "Tableau par rôle",
    "/v65/bureau": "Bureau de l'Empereur",
}


def register(app):
    """Branche le service V6.5 (app.v65) et le schéma additif v9."""
    if getattr(app, "v65", None) is None:
        ensure_schema(app.db)
        app.v65 = V65Service(app.db)
    return app.v65


def get_service(app):
    """Service V6.5 de l'application, créé au premier accès si besoin."""
    return register(app)


def can65(user, permission):
    """Vrai si le compte actif a la permission (rôle fusionné ou table V6.5).
    Vrai si le compte actif a la permission (rôle fusionné ou table V6.5)."""
    if user is None or not getattr(user, "is_active", False):
        return False
    if user.can(permission):
        return True
    return permission in PERMISSIONS_65.get(user.role, frozenset())


def _notice_error(query):
    query = query or {}
    return (str(query.get("notice") or "")[:300],
            str(query.get("erreur") or "")[:300])


def _redirect(handler, path, notice="", error=""):
    if error:
        location = f"{path}?erreur={quote(error)}"
    elif notice:
        location = f"{path}?notice={quote(notice)}"
    else:
        location = path
    handler.redirect(location)
    return True


def _equipment(app):
    try:
        return app.db.query(
            "SELECT id, name FROM equipment ORDER BY name, id LIMIT 200")
    except Exception:
        return []


def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET /v65/* : True si traitée, False sinon (permission
    revérifiée)."""
    if path not in _GET_PERMISSION:
        return False
    if not can65(user, _GET_PERMISSION[path]):
        handler.forbidden(user)
        return True
    service = get_service(app)
    notice, error = _notice_error(query)
    try:
        if path == "/v65/presentation":
            handler.send_html(views65.presentation_page(
                service.presentation_report(user)))
            return True
        if path == "/v65":
            body = views65.hub_page(user, csrf,
                                    service.hub_summary(user),
                                    notice, error)
        elif path == "/v65/suggestions":
            body = views65.suggestions_page(
                user, csrf, service.suggestions(user), notice, error)
        elif path == "/v65/resume":
            body = views65.summary_page(user, csrf, None, "",
                                       notice, error)
        elif path == "/v65/recherche":
            q = str((query or {}).get("q", ""))[:300]
            search = service.semantic_search(user, q) if q else None
            body = views65.semantic_page(user, csrf, search, q,
                                         notice, error)
        elif path == "/v65/recurrences":
            body = views65.recurrence_page(
                user, csrf, service.list_rules(user), _equipment(app),
                can65(user, "recurrence.manage"), None, notice, error)
        elif path == "/v65/rappels":
            body = views65.reminders_page(
                user, csrf, service.reminders(user), None,
                notice, error)
        elif path == "/v65/tableau":
            body = views65.dashboard_page(
                user, csrf, service.role_dashboard(user), notice, error)
        elif path == "/v65/bureau":
            body = views65.emperor_desk_page(
                user, csrf, service.emperor_desk(user), notice, error)
        else:  # pragma: no cover
            return False
    except V65Error as exc:
        try:
            body = views65.hub_page(user, csrf,
                                    service.hub_summary(user),
                                    "", str(exc))
        except V65Error:
            # Même cause au hub : alerte échappée plutôt qu'un 500
            # (même repli que web70/web75).
            from .views import esc
            body = (f'<div class="alert err" role="alert">'
                    f"{esc(exc)}</div>")
        handler.page(user, csrf, _TITLES.get(path, "IMPERIUM OS V6.5"),
                     body)
        return True
    handler.page(user, csrf, _TITLES.get(path, "IMPERIUM OS V6.5"),
                 body)
    return True


def handle_post(app, handler, user, csrf, path, form, files=None) -> bool:
    """Routes POST /v65/* (CSRF déjà vérifié) : True si traitée, False sinon.
    Routes POST /v65/* (CSRF déjà vérifié) : True si traitée, False sinon."""
    if path not in _POST_PERMISSION:
        return False
    if not can65(user, _POST_PERMISSION[path]):
        handler.forbidden(user)
        return True
    service = get_service(app)
    ip = getattr(handler, "ip", "")
    try:
        if path == "/v65/resume":
            max_sentences = form.get("max_sentences") or 3
            text = str(form.get("text", ""))[:20000]
            kind = str(form.get("kind", "")).strip()
            ref_id = str(form.get("ref_id", "")).strip()
            if kind and ref_id:
                result = service.summarize_object(
                    user, kind, ref_id, max_sentences)
            else:
                result = service.summarize_text(
                    user, text, max_sentences)
            handler.page(user, csrf, _TITLES[path],
                         views65.summary_page(user, csrf, result, text))
            return True
        if path == "/v65/recurrences":
            rule = {key: form.get(key, "") for key in (
                "title", "target_kind", "equipment_id", "frequency",
                "interval_n", "weekday", "month_day", "start_date",
                "until_date", "priority", "notes")}
            service.create_rule(user, rule, ip)
            return _redirect(handler, "/v65/recurrences",
                             notice="Règle récurrente créée, "
                                    "Votre Majesté.")
        if path == "/v65/recurrences/basculer":
            service.toggle_rule(user, form.get("rule_id", ""), ip)
            return _redirect(handler, "/v65/recurrences",
                             notice="Règle basculée.")
        if path == "/v65/recurrences/generer":
            result = service.generate_due(
                user, horizon_days=form.get("horizon_days") or 0,
                catchup_days=form.get("catchup_days") or 0, ip=ip)
            return _redirect(
                handler, "/v65/recurrences",
                notice=f"Génération terminée : "
                       f"{len(result['created'])} occurrence(s) "
                       f"créée(s), {result['skipped']} déjà présente(s).")
        if path == "/v65/rappels/envoyer":
            result = service.dispatch_reminders(user, ip=ip)
            sent = len(result.get("created", [])) \
                if isinstance(result, dict) else 0
            return _redirect(
                handler, "/v65/rappels",
                notice=f"Rappels envoyés : {sent} groupe(s) "
                       f"(anti-doublon actif).")
    except V65Error as exc:
        back = "/v65/recurrences" if path.startswith(
            "/v65/recurrences") else (
            "/v65/rappels" if path.startswith("/v65/rappels")
            else "/v65/resume")
        return _redirect(handler, back, error=str(exc))
    return False  # pragma: no cover
