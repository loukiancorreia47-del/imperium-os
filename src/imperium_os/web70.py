"""Routage V7 d'IMPERIUM OS — routes sous /v70/*.

Contrat identique à web65 : ``handle_get``/``handle_post`` retournent
True si la route est traitée, False sinon (``handle`` dispatche les
deux). Le CSRF est vérifié par web.py AVANT le dispatch, comme pour
toutes les générations ; les permissions sont revérifiées ici à
chaque route, côté serveur, et une troisième fois dans empire70.
Post/Redirect/Get sur les POST d'action ; les téléchargements
(rapport archivé, export d'historique, archive froide) répondent en
pièce jointe via ``handler.send_bytes``.

Intégration par le coordinateur :
1. ``from . import web70`` puis, dans le dispatch GET après web65 :
   ``if web70.handle_get(app, self, user, csrf, path, query, cookies): return``
   et dans le dispatch POST (urlencoded ET multipart, ce dernier pour
   la restauration d'archive froide) :
   ``if web70.handle_post(app, self, user, csrf, path, form, files): return``
2. ``web70.register(app)`` dans Application.__init__ (service +
   schéma), fusion de ``empire70.PERMISSIONS_V7`` dans
   ``identity.PERMISSIONS``, entrées ``NAV_ITEMS`` dans la navigation.
3. Ordonnanceur : ``app.scheduler = empire70.build_scheduler(app.db)``
   puis ``start()`` au démarrage du serveur, ``stop()`` à l'arrêt
   propre. Rien ne démarre sans cette décision du coordinateur.
4. Schéma : ``empire70.migrate_v9(conn)`` dans Database.initialize ;
   le schéma actuel étant déjà v9, passer SCHEMA_VERSION à 10.
5. Restauration froide : ``app.v70_restore_dir`` (optionnel) fixe le
   dossier des bases restaurées ; défaut : à côté de la base, sous
   ``restaurations-v70/`` — jamais dans ``data/`` en test si le
   coordinateur pointe la base ailleurs.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import quote

from . import views70
from .empire70 import PERMISSIONS_V7, V70Error, V70Service
from .search75 import Search75Error

NAV_ITEMS = (
    ("/v70", "control", "Centre V7", "v70.view"),
    ("/v70/ordonnanceur", "control", "Ordonnanceur", "scheduler.view"),
    ("/v70/regles", "settings", "Règles avancées", "rules.advanced.use"),
    ("/v70/rapports", "control", "Rapports programmés",
     "reports.scheduled.use"),
    ("/v70/automatisations", "control", "Centre des automatisations",
     "automation.center.view"),
    ("/v70/historique", "audit", "Mon historique", "history.view"),
    ("/v70/quotas", "control", "Quotas et disque", "quotas.view"),
    ("/v70/recherche", "search", "Recherche fédérée",
     "search.faceted.view"),
)

_GET_PERMISSION = {
    "/v70": "v70.view",
    "/v70/ordonnanceur": "scheduler.view",
    "/v70/regles": "rules.advanced.use",
    "/v70/rapports": "reports.scheduled.use",
    "/v70/automatisations": "automation.center.view",
    "/v70/historique": "history.view",
    # Export d'historique : POST uniquement (V7.5, CSRF + pas d'URL
    # rejouable/partageable pour un téléchargement sensible).
    "/v70/quotas": "quotas.view",
    "/v70/recherche": "search.faceted.view",
}
_POST_PERMISSION = {
    "/v70/historique/export": "history.export",
    "/v70/ordonnanceur/executer": "scheduler.manage",
    "/v70/regles": "rules.advanced.manage",
    "/v70/regles/basculer": "rules.advanced.manage",
    "/v70/regles/executer": "rules.advanced.use",
    "/v70/rapports": "reports.scheduled.manage",
    "/v70/rapports/basculer": "reports.scheduled.manage",
    "/v70/rapports/generer": "reports.scheduled.manage",
    "/v70/quotas": "quotas.manage",
    "/v70/quotas/verifier": "quotas.manage",
    "/v70/archives-froides": "coldarchive.manage",
    "/v70/archives-froides/restaurer": "coldarchive.manage",
}
_TITLES = {
    "/v70": "Centre V7",
    "/v70/ordonnanceur": "Ordonnanceur de fond",
    "/v70/regles": "Règles avancées",
    "/v70/rapports": "Rapports programmés",
    "/v70/automatisations": "Centre des automatisations",
    "/v70/historique": "Historique complet",
    "/v70/quotas": "Quotas et espace disque",
    "/v70/recherche": "Recherche fédérée",
}
_ARCHIVE_RE = re.compile(r"^/v70/rapports/archive/(\d+)$")


def register(app):
    """Branche le service V7 (app.v70) et le schéma additif."""
    if getattr(app, "v70", None) is None:
        app.v70 = V70Service(app.db)
    return app.v70


def get_service(app):
    """Service V7 de l'application, créé au premier accès si besoin."""
    return register(app)


def can70(user, permission):
    """Vrai si le compte actif a la permission (rôle fusionné ou table V7)."""
    if user is None or not getattr(user, "is_active", False):
        return False
    if user.can(permission):
        return True
    return permission in PERMISSIONS_V7.get(user.role, frozenset())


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


def _send_download(handler, content, content_type, filename):
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
    handler.send_bytes(
        content, content_type,
        disposition=f'attachment; filename="{safe}"')
    return True


def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET /v70/* : True si traitée, False sinon (permission
    revérifiée)."""
    archive_match = _ARCHIVE_RE.match(path)
    permission = _GET_PERMISSION.get(path)
    if archive_match:
        permission = "reports.scheduled.use"
    if permission is None:
        return False
    if not can70(user, permission):
        handler.forbidden(user)
        return True
    service = get_service(app)
    query = query or {}
    notice, error = _notice_error(query)
    ip = getattr(handler, "ip", "")
    try:
        if archive_match:
            archive = service.get_report_archive(
                user, int(archive_match.group(1)))
            content_type = "application/pdf" \
                if archive["format"] == "pdf" \
                else "text/plain; charset=utf-8"
            return _send_download(handler, archive["content"],
                                  content_type, archive["filename"])
        if path == "/v70":
            body = views70.hub_page(user, csrf, service.hub_summary(user),
                                    notice, error)
        elif path == "/v70/ordonnanceur":
            body = views70.scheduler_page(
                user, csrf, service.scheduler_status(user),
                can70(user, "scheduler.manage"), notice, error)
        elif path == "/v70/regles":
            body = views70.rules_page(
                user, csrf, service.list_rules(user),
                service.rule_runs(user),
                can70(user, "rules.advanced.manage"), notice, error)
        elif path == "/v70/rapports":
            body = views70.reports_page(
                user, csrf, service.list_report_schedules(user),
                service.list_report_archives(user),
                can70(user, "reports.scheduled.manage"), notice, error)
        elif path == "/v70/automatisations":
            body = views70.center_page(
                user, csrf, service.automation_center(user), notice, error)
        elif path == "/v70/historique":
            filters = {"event": str(query.get("evenement", ""))[:128],
                       "date_from": str(query.get("depuis", ""))[:10],
                       "date_to": str(query.get("jusqua", ""))[:10]}
            history = service.user_history(
                user, query.get("cible") or None, filters["event"],
                filters["date_from"], filters["date_to"],
                limit=query.get("limite") or 100,
                offset=query.get("decalage") or 0)
            body = views70.history_page(
                user, csrf, history, filters,
                can70(user, "history.export"), notice, error)
        elif path == "/v70/quotas":
            cold = service.list_cold_archives(user) \
                if can70(user, "coldarchive.manage") else []
            body = views70.quotas_page(
                user, csrf, service.disk_usage(user), cold,
                can70(user, "quotas.manage"),
                can70(user, "coldarchive.manage"), notice, error)
        elif path == "/v70/recherche":
            filters = {"q": str(query.get("q", ""))[:300],
                       "type": str(query.get("type", ""))[:40],
                       "status": str(query.get("statut", ""))[:80],
                       "date_from": str(query.get("depuis", ""))[:10],
                       "date_to": str(query.get("jusqua", ""))[:10]}
            try:
                result = service.federated_search(
                    user, filters["q"],
                    types=[filters["type"]] if filters["type"] else None,
                    status=filters["status"],
                    date_from=filters["date_from"],
                    date_to=filters["date_to"],
                    cursor=str(query.get("curseur", ""))[:8192] or None)
            except Search75Error as exc:
                body = views70.search_page(user, csrf, None, filters,
                                           notice, str(exc))
            else:
                body = views70.search_page(user, csrf, result, filters,
                                           notice, error)
        else:  # pragma: no cover
            return False
    except V70Error as exc:
        try:
            body = views70.hub_page(user, csrf,
                                    service.hub_summary(user),
                                    "", str(exc))
        except V70Error:
            from .views import esc
            body = (f'<div class="alert err" role="alert">'
                    f"{esc(exc)}</div>")
        handler.page(user, csrf, _TITLES.get(path, "IMPERIUM OS V7"),
                     body)
        return True
    handler.page(user, csrf, _TITLES.get(path, "IMPERIUM OS V7"), body)
    return True


def _rule_spec_from_form(form):
    conditions = []
    for index in (1, 2, 3):
        field = str(form.get(f"field{index}", "")).strip()
        value = str(form.get(f"value{index}", "")).strip()
        if index > 1 and not value:
            continue
        conditions.append({"field": field,
                           "op": str(form.get(f"op{index}", ">=")),
                           "value": value or "0"})
    return {"logic": str(form.get("logic", "all")),
            "conditions": conditions}


def handle_post(app, handler, user, csrf, path, form, files=None) -> bool:
    """Routes POST /v70/* (CSRF déjà vérifié) : True si traitée, False sinon.
    Routes POST /v70/* (CSRF déjà vérifié) : True si traitée, False sinon."""
    if path not in _POST_PERMISSION:
        return False
    if not can70(user, _POST_PERMISSION[path]):
        handler.forbidden(user)
        return True
    service = get_service(app)
    form = form or {}
    files = files or {}
    ip = getattr(handler, "ip", "")
    back = {"/v70/historique/export": "/v70/historique",
            "/v70/ordonnanceur/executer": "/v70/ordonnanceur",
            "/v70/quotas": "/v70/quotas",
            "/v70/quotas/verifier": "/v70/quotas",
            "/v70/archives-froides": "/v70/quotas",
            "/v70/archives-froides/restaurer": "/v70/quotas"}.get(
                path, "/v70/regles" if path.startswith("/v70/regles")
                else "/v70/rapports")
    try:
        if path == "/v70/historique/export":
            fmt = str(form.get("format", "csv"))
            if fmt not in ("csv", "json"):
                raise V70Error("Format d'export inconnu (csv ou json).")
            export = service.export_history(
                user, form.get("cible") or None, fmt,
                event=form.get("evenement", ""),
                date_from=form.get("depuis", ""),
                date_to=form.get("jusqua", ""), ip=ip)
            return _send_download(handler, export["content"],
                                  export["content_type"],
                                  export["filename"])
        if path == "/v70/ordonnanceur/executer":
            results = service.run_scheduler_once(user, ip)
            done = sum(1 for r in results if r["status"] == "termine")
            return _redirect(
                handler, back,
                notice=f"Ordonnanceur exécuté : {done} job(s) terminé(s), "
                       f"{len(results) - done} ignoré(s) ou échoué(s) "
                       "(idempotence par créneau).")
        if path == "/v70/regles":
            service.create_rule(
                user, form.get("name", ""), _rule_spec_from_form(form),
                [{"kind": form.get("action_kind", "notification"),
                  "text": form.get("action_text", "")}],
                cooldown_minutes=form.get("cooldown_minutes") or 60,
                max_runs_per_day=form.get("max_runs_per_day") or 4, ip=ip)
            return _redirect(handler, back, notice="Règle avancée créée.")
        if path == "/v70/regles/basculer":
            service.toggle_rule(user, form.get("rule_id", ""), ip)
            return _redirect(handler, back, notice="Règle basculée.")
        if path == "/v70/regles/executer":
            produced = service.run_rules(user, ip=ip)
            return _redirect(
                handler, back,
                notice=f"Évaluation terminée : {len(produced)} "
                       "déclenchement(s).")
        if path == "/v70/rapports":
            service.create_report_schedule(
                user, form.get("name", ""), form.get("kind", "synthese"),
                form.get("frequency", "quotidienne"),
                form.get("format", "texte"),
                next_run_on=form.get("next_run_on", ""),
                retention=form.get("retention") or 30, ip=ip)
            return _redirect(handler, back,
                             notice="Rapport programmé créé.")
        if path == "/v70/rapports/basculer":
            service.toggle_report_schedule(
                user, form.get("schedule_id", ""), ip)
            return _redirect(handler, back, notice="Programme basculé.")
        if path == "/v70/rapports/generer":
            service.generate_report(user, form.get("kind", "synthese"),
                                    form.get("format", "texte"), ip=ip)
            return _redirect(handler, back,
                             notice="Rapport généré et archivé.")
        if path == "/v70/quotas":
            limit_mo = float(form.get("limit_mo") or 0)
            service.set_quota(user, form.get("scope", "global"),
                              int(limit_mo * 1024 * 1024),
                              form.get("warn_percent") or 80, ip=ip)
            return _redirect(handler, back, notice="Quota enregistré.")
        if path == "/v70/quotas/verifier":
            alerts = service.check_quotas(user, ip=ip)
            return _redirect(
                handler, back,
                notice=f"Contrôle terminé : {len(alerts)} nouvelle(s) "
                       "alerte(s) (anti-doublon quotidien actif).")
        if path == "/v70/archives-froides":
            archive = service.export_cold_archive(user, ip=ip)
            return _send_download(handler, archive["content"],
                                  "application/zip", archive["filename"])
        if path == "/v70/archives-froides/restaurer":
            upload = files.get("archive") or {}
            data = upload.get("data") if isinstance(upload, dict) else None
            if not data:
                raise V70Error("Aucun fichier d'archive reçu.")
            target = getattr(app, "v70_restore_dir", "") or str(
                Path(app.db.path).parent / "restaurations-v70")
            result = service.restore_cold_archive(user, data, target,
                                                  ip=ip)
            total = sum(result["counts"].values())
            return _redirect(
                handler, back,
                notice=f"Restauration vérifiée : {total} ligne(s) dans "
                       f"{os.path.basename(result['path'])} "
                       "(base séparée, intégrité OK).")
    except (V70Error, ValueError, OverflowError) as exc:
        return _redirect(handler, back, error=str(exc)[:300])
    return False  # pragma: no cover


def handle(app, handler, user, csrf, method, path, payload=None,
           cookies=None, files=None) -> bool:
    """Dispatch unique GET/POST (alias demandé par la mission V7)."""
    if str(method).upper() == "GET":
        return handle_get(app, handler, user, csrf, path,
                          payload or {}, cookies or {})
    if str(method).upper() == "POST":
        return handle_post(app, handler, user, csrf, path,
                           payload or {}, files)
    return False
