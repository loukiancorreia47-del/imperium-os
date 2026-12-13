"""Routage V5 d'IMPERIUM OS : /v5, /goals, /maintenance, /calendar,
/stats, /automations, /quality, /focus, /wall, /fulltext, /export/*.csv.

Contrat identique à web30 : handle_get/handle_post retournent True si la
route est traitée. Permissions vérifiées côté serveur à chaque route.
"""
from __future__ import annotations

from datetime import datetime, timezone

from . import views50
from .empire50 import V5Error

GET_ROUTES = {"/v5", "/goals", "/maintenance", "/calendar", "/stats",
              "/automations", "/quality", "/focus", "/wall", "/fulltext", "/webhooks",
              "/calendar.ics"}
POST_ROUTES = {"/goals", "/goals/step", "/goals/step/toggle", "/goals/status",
               "/maintenance/equipment", "/maintenance/intervention",
               "/maintenance/complete", "/calendar", "/automations",
               "/automations/run", "/automations/toggle", "/quality/repair",
               "/focus", "/fulltext/reindex", "/webhooks", "/webhooks/test",
               "/webhooks/toggle", "/webhooks/delete"}


def _int(form, key, default=0):
    raw = str(form.get(key) or default)
    if len(raw) > 12:
        raise V5Error(f"Valeur numérique invalide : {key}.")
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise V5Error(f"Valeur numérique invalide : {key}.")


def _render(app, handler, user, csrf, path, notice="", error="",
            produced=None, repair=None, query="", new_secret=""):
    v5 = app.v5
    titles = {"/v5": "Centre V5", "/goals": "Objectifs impériaux",
              "/maintenance": "Maintenance", "/calendar": "Calendrier impérial",
              "/stats": "Statistiques", "/automations": "Automatisations",
              "/quality": "Qualité et intégrité", "/focus": "Concentration",
              "/wall": "Écran mural", "/fulltext": "Recherche plein texte",
              "/webhooks": "Webhooks signés"}
    if path == "/v5":
        body = views50.v5_hub(user, csrf, v5.statistics(),
                              v5.maintenance_kpis(), v5.integrity_report(),
                              notice, error)
    elif path == "/goals":
        goals = v5.list_goals()
        actions = {}
        try:
            from . import web60 as _web60
            states = _web60.get_service(app).fiche_states(
                user, "objectif", [g["id"] for g in goals])
            actions = {ref: _web60.views60.fiche_actions_html(
                csrf, "objectif", ref, state)
                for ref, state in states.items()}
        except Exception:
            actions = {}
        body = views50.goals_page(user, csrf, goals,
                                  user.can("goals.manage"), notice,
                                  error, actions_by_id=actions)
    elif path == "/maintenance":
        body = views50.maintenance_page(
            user, csrf, v5.list_equipment(), v5.list_interventions(),
            v5.maintenance_kpis(), user.can("maintenance.manage"),
            notice, error)
    elif path == "/calendar":
        now = datetime.now(timezone.utc)
        try:
            year = int(query.get("y") or now.year)
            month = int(query.get("m") or now.month)
            if not (2000 <= year <= 2100 and 1 <= month <= 12):
                raise ValueError
        except (TypeError, ValueError):
            year, month = now.year, now.month
        upcoming = [e for e in v5.list_events()
                    if e["starts_at"] >= now.strftime("%Y-%m-%d %H:%M")]
        body = views50.calendar_page(
            user, csrf, year, month, v5.calendar_month(year, month),
            upcoming, user.can("calendar.manage"), notice, error)
    elif path == "/stats":
        body = views50.stats_page(user, csrf, v5.statistics(),
                                  user.can("export.manage"), notice, error)
    elif path == "/automations":
        body = views50.automations_page(
            user, csrf, v5.list_automations(), produced or [],
            user.can("automations.manage"), notice, error)
    elif path == "/quality":
        body = views50.quality_page(
            user, csrf, v5.integrity_report(), v5.quality_log(), repair,
            user.can("quality.manage"), notice, error)
    elif path == "/focus":
        body = views50.focus_page(user, csrf, v5.focus_stats(user),
                                  notice, error)
    elif path == "/wall":
        # V7.5 : paramètres d'URL du mural validés par views50.
        # V8 : configuration persistée par utilisateur
        # (/v80/mural) ; l'URL explicite (configured=1) prime.
        from . import empire80_core as _core80
        query = query if isinstance(query, dict) else {}
        try:
            with app.db.transaction(immediate=False) as conn:
                stored = _core80.get_wall_config(conn, user)
            config = _core80.merge_wall_config(stored, query)
        except Exception:
            config = views50.parse_wall_params(query)
        body = views50.wall_page(
            user, csrf, v5.statistics(), v5.maintenance_kpis(),
            v5.list_goals(), notice, error, config=config)
    elif path == "/fulltext":
        q = (query.get("q") or "") if isinstance(query, dict) else ""
        body = views50.fulltext_page(user, csrf, q, v5.search_fulltext(q, user=user),
                                     v5.fts_available(), notice, error)
    elif path == "/webhooks":
        body = views50.webhooks_page(user, csrf, v5.list_webhooks(),
                                     notice, error, new_secret)
    else:
        return False
    handler.page(user, csrf, titles.get(path, "IMPERIUM OS V5"), body)
    return True


def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET V5 : True si traitée, False si ce n'est pas une route V5."""
    if path.startswith("/export/") and path.endswith(".csv"):
        if user is None or not user.can("export.manage"):
            handler.forbidden(user)
            return True
        module = path[len("/export/"):-len(".csv")]
        try:
            data = app.v5.export_csv(module)
        except V5Error:
            handler.not_found(user, csrf, cookies)
            return True
        handler.send_bytes(data.encode("utf-8-sig"), "text/csv; charset=utf-8",
                           disposition=f'attachment; filename="imperium-{module}.csv"')
        return True
    if path == "/calendar.ics":
        if user is None or not user.can("calendar.view"):
            handler.forbidden(user)
            return True
        handler.send_bytes(app.v5.export_ics().encode("utf-8"),
                           "text/calendar; charset=utf-8",
                           disposition='attachment; filename="imperium-calendrier.ics"')
        return True
    if path not in GET_ROUTES:
        return False
    query = query if isinstance(query, dict) else {}
    permission = {"/v5": "v5.view", "/goals": "goals.view",
                  "/maintenance": "maintenance.view",
                  "/calendar": "calendar.view", "/stats": "stats.view",
                  "/automations": "automations.manage",
                  "/quality": "quality.manage", "/focus": "focus.view",
                  "/wall": "wall.view", "/fulltext": "search.view",
                  "/webhooks": "webhooks.manage"}[path]
    if user is None or not user.can(permission):
        handler.forbidden(user)
        return True
    return _render(app, handler, user, csrf, path, query=query,
                   notice=str(query.get("notice") or "")[:300])


def handle_post(app, handler, user, csrf, path, form, files=None) -> bool:
    """Routes POST V5 (CSRF déjà vérifié) : True si traitée, False sinon."""
    if path not in POST_ROUTES:
        return False
    v5 = app.v5
    ip = handler.ip
    # Page de retour et permission par route.
    routes = {
        "/goals": ("/goals", "goals.manage"),
        "/goals/step": ("/goals", "goals.manage"),
        "/goals/step/toggle": ("/goals", "goals.manage"),
        "/goals/status": ("/goals", "goals.manage"),
        "/maintenance/equipment": ("/maintenance", "maintenance.manage"),
        "/maintenance/intervention": ("/maintenance", "maintenance.manage"),
        "/maintenance/complete": ("/maintenance", "maintenance.manage"),
        "/calendar": ("/calendar", "calendar.manage"),
        "/automations": ("/automations", "automations.manage"),
        "/automations/run": ("/automations", "automations.manage"),
        "/automations/toggle": ("/automations", "automations.manage"),
        "/quality/repair": ("/quality", "quality.manage"),
        "/focus": ("/focus", "focus.view"),
        "/fulltext/reindex": ("/fulltext", "quality.manage"),  # V6 : coûteux, EMPEREUR
        "/webhooks": ("/webhooks", "webhooks.manage"),
        "/webhooks/test": ("/webhooks", "webhooks.manage"),
        "/webhooks/toggle": ("/webhooks", "webhooks.manage"),
        "/webhooks/delete": ("/webhooks", "webhooks.manage"),
    }
    back, permission = routes[path]
    form = form or {}
    if user is None or not user.can(permission):
        handler.forbidden(user)
        return True
    produced, repair, new_secret = None, None, ""
    try:
        if path == "/goals":
            v5.create_goal(user, form.get("title"), form.get("description"),
                           form.get("project"), form.get("target_date"), ip)
            notice = "Objectif créé. À vous de le conquérir, Votre Majesté."
        elif path == "/goals/step":
            v5.add_goal_step(user, _int(form, "goal_id"), form.get("title"), ip)
            notice = "Étape ajoutée."
        elif path == "/goals/step/toggle":
            v5.toggle_goal_step(user, _int(form, "step_id"), ip)
            notice = "Étape mise à jour."
        elif path == "/goals/status":
            v5.update_goal(user, _int(form, "goal_id"),
                           status=form.get("status"), ip=ip)
            notice = "Statut de l'objectif mis à jour."
        elif path == "/maintenance/equipment":
            v5.create_equipment(
                user, form.get("name"), form.get("code"), form.get("location"),
                form.get("criticality"), form.get("status"), form.get("notes"),
                _int(form, "interval_days"), form.get("next_service"), ip)
            notice = "Équipement inscrit au registre."
        elif path == "/maintenance/intervention":
            v5.create_intervention(
                user, _int(form, "equipment_id"), form.get("title"),
                form.get("kind"), form.get("planned_date"), form.get("notes"), ip)
            notice = "Intervention planifiée."
        elif path == "/maintenance/complete":
            v5.complete_intervention(
                user, _int(form, "intervention_id"),
                _int(form, "duration_min"), form.get("notes", ""), ip)
            notice = ("Intervention terminée ; la prochaine échéance "
                      "préventive a été recalculée si un intervalle est défini.")
        elif path == "/calendar":
            v5.create_event(user, form.get("title"), form.get("starts_at"),
                            form.get("ends_at"), form.get("kind"),
                            form.get("notes"), ip)
            notice = "Événement ajouté au calendrier impérial."
        elif path == "/automations":
            v5.create_automation(user, form.get("name"),
                                 form.get("trigger_kind"),
                                 form.get("action_kind"),
                                 form.get("action_value"), ip)
            notice = "Règle d'automatisation créée."
        elif path == "/automations/run":
            produced = v5.run_automations(user, ip)
            notice = (f"{len(produced)} alerte(s) produite(s)."
                      if produced else
                      "Aucune alerte : tout est en ordre, Votre Majesté.")
        elif path == "/automations/toggle":
            v5.toggle_automation(user, _int(form, "automation_id"), ip)
            notice = "Règle mise à jour."
        elif path == "/quality/repair":
            repair = v5.auto_repair(user, ip)
            notice = "Auto-réparation terminée."
        elif path == "/focus":
            v5.record_focus(user, _int(form, "minutes"), form.get("task"), ip)
            notice = "Session de concentration enregistrée. Beau travail."
        elif path == "/fulltext/reindex":
            count = v5.rebuild_search_index(user, ip)
            notice = f"Index reconstruit : {count} entrée(s)."
        elif path == "/webhooks":
            _wid, new_secret = v5.create_webhook(
                user, form.get("name"), form.get("url"),
                form.get("event") or "test", ip)
            notice = "Webhook créé. Copiez son secret ci-dessous."
        elif path == "/webhooks/test":
            status = v5.send_webhook_test(user, _int(form, "webhook_id"), ip)
            notice = f"Signal de test envoyé : {status}."
        elif path == "/webhooks/toggle":
            enabled = v5.toggle_webhook(user, _int(form, "webhook_id"), ip)
            notice = "Webhook activé." if enabled else "Webhook désactivé."
        elif path == "/webhooks/delete":
            v5.delete_webhook(user, _int(form, "webhook_id"), ip)
            notice = "Webhook supprimé."
        else:  # pragma: no cover
            return False
    except V5Error as exc:
        return _render(app, handler, user, csrf, back, error=str(exc),
                       query={})
    return _render(app, handler, user, csrf, back, notice=notice,
                   produced=produced, repair=repair, query={}, new_secret=new_secret)
