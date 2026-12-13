"""Routage V8.0 d'IMPERIUM OS — graphique total, admin et cœur.

Routes sous ``/v80/*`` (plus ``/v80/confidentialite``,
``/v80/onboarding``, ``/v80/mentions``) :

- **Graphique d'abord** : hub « Obsidienne & or liquide » ``/v80``
  et scènes 3D ``/v80/trone``, ``/v80/reseau``, ``/v80/regnes``
  (``views80_design``), alimentées par les compteurs, départements,
  Gardiens, Chancelier et règnes réels des services existants.
- **Administration** : centre, statut, alertes 7874, métriques,
  rétention, maintenance planifiée, confidentialité (export
  personnel, effacement préparé), onboarding, mentions
  (``empire80_admin`` / ``views80_admin``).
- **Cœur** : archive froide chiffrée EMPEREUR seul, délégations
  multi-permissions, journal instrumenté chaîné, configuration
  murale persistée, graphiques d'activité (``empire80_core`` /
  ``views80_core``).

Contrat identique à web75 : ``handle_get``/``handle_post``
retournent True si la route est traitée. Le CSRF est vérifié par
web.py AVANT le dispatch (urlencoded et multipart) ; les
permissions sont revérifiées ici à chaque route, côté serveur, en
tenant compte des délégations temporaires actives V7.5 et V8
(``can80``), et une troisième fois dans les services domaines.
Post/Redirect/Get sur les POST d'action ; seuls les téléchargements
(archive chiffrée, export personnel JSON) répondent directement,
en pièce jointe ``no-store``. Le gate maintenance
(``maintenance_gate``) est appliqué par web.py dans le dispatch
authentifié, avec liste blanche login/statut/mentions.
"""
from __future__ import annotations

import re
from http import HTTPStatus
from pathlib import Path
from urllib.parse import quote

from . import __version__, views80_admin, views80_core, views80_design
from .empire80_admin import V80AdminError, V80AdminService
from .empire80_core import V80Error
from . import empire80_core as core80

NAV_ITEMS = (
    ("/v80", "atelier", "Atelier graphique V8", "v80.view"),
    ("/v80/trone", "trone", "Salle du trône 3D", "v80.view"),
    ("/v80/reseau", "globe", "Réseau des départements 3D", "v80.view"),
    ("/v80/regnes", "chronology", "Hélice des 150 règnes", "v80.view"),
    ("/v80/graphiques", "statistiques", "Graphiques V8", "v80.view"),
    ("/v80/admin", "system", "Centre d'administration",
     "admin.center.view"),
    ("/v80/confidentialite", "vault", "Vos données personnelles",
     "privacy.export.own"),
    ("/v80/onboarding", "aide", "Tour guidé", "onboarding.use"),
    ("/v80/mentions", "audit", "Licences et mentions", "legal.view"),
)

# Sujets d'aide au format guide._topic, ajoutés à guide.TOPICS.
HELP_TOPICS = (
    {"id": "v80-graphique", "category": "Démarrage",
     "title": "Atelier graphique V8 et scènes 3D",
     "route": "/v80",
     "keywords": "graphique design obsidienne or liquide trône 3d "
                 "réseau départements règnes hélice atelier",
     "summary": "La direction artistique « Obsidienne & or liquide » "
                "et ses trois scènes 3D : salle du trône aux "
                "compteurs réels, réseau des départements autour de "
                "7874, hélice des 150 règnes (or = validé, gris-bleu "
                "= à vérifier).",
     "steps": ("Ouvrez l'atelier /v80 : le héros affiche les "
               "compteurs réels de l'Empire.",
               "Salle du trône, réseau et règnes : cliquez ou "
               "naviguez au clavier (flèches, +/−, 0) ; le panneau "
               "décrit chaque élément.",
               "Sans WebGL, un repli 2D et l'équivalent texte "
               "complet prennent le relais, sans perte."),
     "limits": "Le décor 3D est symbolique et étiqueté ; seuls les "
               "compteurs, noms et statuts transmis sont réels."},
    {"id": "v80-admin", "category": "Système",
     "title": "Centre d'administration, alertes et métriques",
     "route": "/v80/admin",
     "keywords": "administration centre statut alertes 7874 "
                 "métriques santé rétention maintenance planifiée",
     "summary": "État agrégé du système sans aucun secret, alertes "
                "proactives de 7874 sur faits mesurés, métriques "
                "historisées, politiques de rétention et fenêtres "
                "de maintenance planifiée.",
     "steps": ("Centre d'administration : comptes, sessions, base, "
               "sauvegardes, intégrité en un coup d'œil.",
               "Alertes 7874 : sauvegarde ancienne, intégrité, "
               "échéances, erreurs répétées — jamais de fausse "
               "alerte.",
               "Rétention : simulez d'abord ; la purge exige votre "
               "confirmation explicite (EMPEREUR seul).",
               "Maintenance : planifiez une fenêtre (72 h max) ; "
               "pendant la fenêtre, seuls les EMPEREUR entrent."),
     "limits": "Statut Ollama/Pont « inconnu » = non testé en "
               "direct, jamais un faux « en ligne »."},
    {"id": "v80-donnees", "category": "Système",
     "title": "Archive froide chiffrée, délégations et journal V8",
     "route": "/v80/archives-froides",
     "keywords": "archive froide chiffrée export délégations "
                 "multi-permissions journal instrumenté chaîne "
                 "mural persisté graphiques",
     "summary": "Archive froide chiffrée réservée à l'EMPEREUR "
                "(aucune métadonnée en clair), délégations "
                "temporaires multi-permissions bornées et révocables, "
                "journal des changements chaîné par hachage, écran "
                "mural persisté et graphiques d'activité.",
     "steps": ("Archive froide : choisissez un mot de passe "
               "d'archive (12 caractères minimum) ; perdu, "
               "l'archive est perdue — il n'est jamais stocké.",
               "Délégations : sous-ensemble de vos permissions de "
               "rôle, 1 h à 30 jours, révocable à tout moment.",
               "Journal instrumenté : avant/après expurgés des "
               "secrets, chaîne de hachage vérifiable.",
               "Mural : votre configuration est persistée et "
               "réappliquée à chaque ouverture de /wall."),
     "limits": "Chiffrement maison documenté (non standardisé, pas "
               "d'audit externe) ; la restauration se fait toujours "
               "en base séparée, jamais sur la base vivante."},
    {"id": "v80-confidentialite", "category": "Quotidien",
     "title": "Vos données personnelles et tour guidé",
     "route": "/v80/confidentialite",
     "keywords": "confidentialité export données personnelles "
                 "effacement onboarding tour guidé mentions licences",
     "summary": "Export JSON de vos données personnelles expurgé "
                "des secrets, rapport d'impact d'effacement préparé "
                "(aucune suppression aveugle), tour guidé en 8 "
                "étapes reprenable, licences et mentions.",
     "steps": ("Exportez vos données en JSON (pièce jointe, "
               "jamais mise en cache).",
               "Préparez un effacement : le rapport liste compteurs, "
               "éléments protégés et bloqueurs avant tout acte.",
               "Suivez le tour guidé /v80/onboarding, reprenable "
               "après pause."),
     "limits": "L'effacement effectif reste un acte séparé validé "
               "par Sa Majesté ; la licence du projet est à définir "
               "par Sa Majesté (affichée comme telle)."},
)

_GET_PERMISSION = {
    "/v80": "v80.view",
    "/v80/trone": "v80.view",
    "/v80/reseau": "v80.view",
    "/v80/regnes": "v80.view",
    "/v80/graphiques": "v80.view",
    "/v80/archives-froides": "coldarchive.encrypted.manage",
    "/v80/delegations": "delegations80.create",
    "/v80/journal": "changelog80.view",
    "/v80/mural": "wall.config.use",
    "/v80/admin": "admin.center.view",
    "/v80/admin/statut": "admin.status.view",
    "/v80/admin/alertes": "admin.alerts.view",
    "/v80/admin/metriques": "admin.metrics.view",
    "/v80/admin/retention": "admin.retention.view",
    "/v80/admin/maintenance": "admin.maintenance.view",
    "/v80/confidentialite": "privacy.export.own",
    "/v80/onboarding": "onboarding.use",
    "/v80/mentions": "legal.view",
}
_POST_PERMISSION = {
    "/v80/archives-froides/export": "coldarchive.encrypted.manage",
    "/v80/archives-froides/import": "coldarchive.encrypted.manage",
    "/v80/delegations": "delegations80.create",
    "/v80/mural": "wall.config.use",
    "/v80/mural/reinitialiser": "wall.config.use",
    "/v80/admin/metriques/relever": "admin.metrics.view",
    "/v80/admin/retention": "admin.retention.manage",
    "/v80/admin/retention/appliquer": "admin.retention.manage",
    "/v80/admin/maintenance": "admin.maintenance.manage",
    "/v80/admin/maintenance/annuler": "admin.maintenance.manage",
    "/v80/confidentialite/export": "privacy.export.own",
    "/v80/confidentialite/effacement": "privacy.erasure.prepare",
    "/v80/onboarding/demarrer": "onboarding.use",
    "/v80/onboarding/avancer": "onboarding.use",
    "/v80/onboarding/etape": "onboarding.use",
    "/v80/onboarding/pause": "onboarding.use",
}
_REVOKE_RE = re.compile(r"^/v80/delegations/(\d{1,18})/revoquer$")
_TITLES = {
    "/v80": "Atelier graphique V8",
    "/v80/trone": "Salle du trône 3D",
    "/v80/reseau": "Réseau des départements 3D",
    "/v80/regnes": "Hélice des 150 règnes",
    "/v80/graphiques": "Graphiques V8",
    "/v80/archives-froides": "Archive froide chiffrée",
    "/v80/delegations": "Délégations temporaires V8",
    "/v80/journal": "Journal instrumenté",
    "/v80/mural": "Écran mural — configuration persistée",
    "/v80/admin": "Centre d'administration",
    "/v80/admin/statut": "Statut interne",
    "/v80/admin/alertes": "Alertes proactives de 7874",
    "/v80/admin/metriques": "Métriques de santé",
    "/v80/admin/retention": "Politiques de rétention",
    "/v80/admin/maintenance": "Maintenance planifiée",
    "/v80/confidentialite": "Vos données personnelles",
    "/v80/onboarding": "Tour guidé",
    "/v80/mentions": "Licences et mentions",
}
# Routes GET admises pendant une fenêtre de maintenance (en plus de
# /login et /setup, gérés avant authentification par web.py).
MAINTENANCE_WHITELIST = frozenset({
    "/v80/admin/statut", "/v80/mentions", "/logout",
})


def register(app):
    """Branche le service admin V8 (app.v80_admin) et le schéma v12."""
    if getattr(app, "v80_admin", None) is None:
        app.v80_admin = V80AdminService(app.db, app_version=__version__)
        with app.db.transaction() as conn:
            core80.ensure_schema(conn)
    return app.v80_admin


def get_admin(app):
    """Service d'administration V8, créé au premier accès si besoin."""
    return register(app)


def can80(app, user, permission):
    """Permission effective : rôle, ou délégation temporaire active
    V7.5/V8 vérifiée en base (jamais de cache, jamais les
    permissions sensibles — les services les excluent)."""
    if user is None or not getattr(user, "is_active", False):
        return False
    if user.can(permission):
        return True
    try:
        with app.db.transaction(immediate=False) as conn:
            if core80.can80(conn, user, permission):
                return True
            from . import empire75
            return empire75.can_effective(conn, user, permission)
    except Exception:
        return False


def maintenance_gate(app, user):
    """(autorisé, message) — pendant une fenêtre, seuls les
    EMPEREUR passent. Échec du contrôle = accès laissé ouvert
    (la maintenance est une fonction de disponibilité, pas un
    verrou de sécurité ; le mode siège reste le verrou dur)."""
    if user is None or getattr(user, "role", "") == "EMPEREUR":
        return True, ""
    try:
        return get_admin(app).maintenance_gate(user)
    except Exception:
        return True, ""


def maintenance_blocked_body(message):
    """Corps de la page 503 affichée pendant une maintenance planifiée."""
    return views80_admin.maintenance_blocked_page(message)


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


def _page(handler, user, csrf, title, body):
    # Le layout sert déjà CSS80 : retirer le doublon des pages design.
    body = body.replace(views80_design.style_element(), "", 1)
    handler.page(user, csrf, title, body)
    return True


# ------------------------------------------------------- données réelles
def _summary(app, user):
    """Compteurs réels pour le héros et les écrans du trône."""
    identity = app.identity.stats()
    empire = app.empire.stats(user)
    return {
        "Comptes actifs": identity["utilisateurs_actifs"],
        "Sessions actives": identity["sessions_actives"],
        "Décisions validées": empire["decisions_validees"],
        "Documents d'archives": empire["documents"],
        "Départements": empire["departements"],
        "Personnel actif": empire["personnel_actif"],
        "Événements d'audit": identity["evenements_audit"],
    }


def _series(app, user):
    """Séries réelles d'activité (14 jours) pour les graphiques."""
    with app.db.transaction(immediate=False) as conn:
        data = core80.dashboard_chart_data(conn, user, days=14)
    activity = data.get("activity") or {}
    labels = activity.get("labels") or []
    series = {}
    for dataset in activity.get("datasets") or []:
        series[dataset["label"]] = list(
            zip(labels, dataset.get("data") or []))
    return series


def _departments(app, user):
    return [{"id": row["id"], "name": row["name"],
             "status": row["status"], "director": row["director"],
             "description": row["description"]}
            for row in app.empire.list_departments(user)]


def _guardians():
    from .empire30 import GUARDIANS
    return [f"{code} — {name}" for code, name, _service, _domain
            in GUARDIANS]


def _chancellor_label(app, user):
    chancellor = app.empire.grand_chancellor(user)
    if chancellor:
        return f"Grand Chancelier — {chancellor['name']}"
    return ""


def _reigns(app, user):
    return [{"number": row["number"],
             "label": row["name"] if row["status"] == "VALIDÉ" else "",
             "status": row["status"],
             "detail": row["facts"] if row["status"] == "VALIDÉ" else "",
             "href": "/chronology"}
            for row in app.control.list_reigns(user)]


def _users(app):
    return [{"id": u.id, "username": u.username, "role": u.role}
            for u in app.identity.list_users() if u.is_active]


def _ollama_probe(app):
    try:
        return bool(app.assistant.probe().get("reachable"))
    except Exception:
        return None


# ------------------------------------------------------------------ GET
def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET /v80/* : True si traitée, False sinon (délégations
    comprises)."""
    permission = _GET_PERMISSION.get(path)
    if permission is None:
        return False
    if not can80(app, user, permission):
        handler.forbidden(user)
        return True
    notice, error = _notice_error(query)
    title = _TITLES.get(path, "IMPERIUM OS V8")
    admin = get_admin(app)
    try:
        if path == "/v80":
            body = views80_design.design_hub_page(
                user, csrf, summary=_summary(app, user),
                series=_series(app, user), notice=notice, error=error)
        elif path == "/v80/trone":
            body = views80_design.throne_scene_page(
                user, csrf, counters=_summary(app, user),
                notice=notice, error=error)
        elif path == "/v80/reseau":
            body = views80_design.network_scene_page(
                user, csrf, departments=_departments(app, user),
                guardians=_guardians(),
                chancellor_label=_chancellor_label(app, user),
                notice=notice, error=error)
        elif path == "/v80/regnes":
            body = views80_design.timeline_scene_page(
                user, csrf, reigns=_reigns(app, user),
                notice=notice, error=error)
        elif path == "/v80/graphiques":
            with app.db.transaction(immediate=False) as conn:
                data = core80.dashboard_chart_data(conn, user, days=30)
            body = views80_core.charts_page(
                user, csrf, data, notice=notice, error=error)
        elif path == "/v80/archives-froides":
            body = views80_core.cold_archive_page(
                user, csrf, notice=notice, error=error)
        elif path == "/v80/delegations":
            with app.db.transaction(immediate=False) as conn:
                delegations = core80.list_delegations80(conn, user)
            body = views80_core.delegations80_page(
                user, csrf, delegations, _users(app),
                core80.delegable_permissions80(user),
                notice=notice, error=error)
        elif path == "/v80/journal":
            with app.db.transaction(immediate=False) as conn:
                entries = core80.list_changes80(conn, user, limit=100)
            body = views80_core.changelog80_page(
                user, csrf, entries, notice=notice, error=error)
        elif path == "/v80/mural":
            with app.db.transaction(immediate=False) as conn:
                config = core80.get_wall_config(conn, user)
            body = views80_core.wall_config_page(
                user, csrf, config, notice=notice, error=error)
        elif path == "/v80/admin":
            body = views80_admin.overview_page(
                user, csrf, admin.overview(user),
                notice=notice, error=error)
        elif path == "/v80/admin/statut":
            body = views80_admin.status_page(
                user, csrf,
                admin.status(user, ollama_probe=_ollama_probe(app)),
                notice=notice, error=error)
        elif path == "/v80/admin/alertes":
            body = views80_admin.alerts_page(
                user, csrf, admin.alerts(user),
                notice=notice, error=error)
        elif path == "/v80/admin/metriques":
            body = views80_admin.metrics_page(
                user, csrf, admin.health(user),
                notice=notice, error=error)
        elif path == "/v80/admin/retention":
            data = admin.retention_policies(user)
            previews = {}
            for category in data["categories"]:
                try:
                    previews[category["category"]] = \
                        admin.preview_retention(
                            user, category["category"])
                except V80AdminError:
                    previews[category["category"]] = None
            body = views80_admin.retention_page(
                user, csrf, data, previews=previews,
                notice=notice, error=error)
        elif path == "/v80/admin/maintenance":
            body = views80_admin.maintenance_page(
                user, csrf, admin.maintenance_windows(user),
                notice=notice, error=error)
        elif path == "/v80/confidentialite":
            body = views80_admin.privacy_page(
                user, csrf, notice=notice, error=error)
        elif path == "/v80/onboarding":
            body = views80_admin.onboarding_page(
                user, csrf, admin.onboarding(user),
                notice=notice, error=error)
        elif path == "/v80/mentions":
            body = views80_admin.legal_page(
                user, csrf, admin.legal(user),
                notice=notice, error=error)
        else:  # pragma: no cover - table ci-dessus exhaustive
            return False
    except (V80Error, V80AdminError) as exc:
        if path == "/v80":
            # Rediriger vers /v80 bouclerait si le hub échoue pour la
            # même cause : alerte échappée sur place (repli web70/75).
            from .views import esc
            body = (f'<div class="alert err" role="alert">'
                    f"{esc(exc)}</div>")
            return _page(handler, user, csrf, title, body)
        return _redirect(handler, "/v80", error=str(exc))
    return _page(handler, user, csrf, title, body)


# ----------------------------------------------------------------- POST
def _int(form, name, default=0):
    raw = str(form.get(name, "")).strip()
    if len(raw) > 12:  # pas d'entier géant vers SQLite (défaut retenu)
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _download(handler, data: bytes, content_type, filename):
    handler.send_response(HTTPStatus.OK)
    handler.send_header("Content-Type", content_type)
    # Nom assaini comme send_bytes : jamais de guillemet ni de CR/LF
    # dans un en-tête (injection d'en-têtes).
    safe = str(filename).replace("\r", "").replace("\n", "") \
        .replace('"', "_") or "fichier"
    handler.send_header(
        "Content-Disposition", f'attachment; filename="{safe}"')
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(data)))
    handler._security_headers()
    handler.end_headers()
    handler._write(data)
    return True


def handle_post(app, handler, user, csrf, path, form, files=None) -> bool:
    """Routes POST /v80/* (CSRF déjà vérifié) : True si traitée, False sinon.
    Routes POST /v80/* (CSRF déjà vérifié) : True si traitée, False sinon."""
    files = files or {}
    form = form or {}
    revoke = _REVOKE_RE.match(path)
    permission = _POST_PERMISSION.get(path)
    if revoke:
        permission = "delegations80.create"
    if permission is None:
        return False
    if not can80(app, user, permission):
        handler.forbidden(user)
        return True
    admin = get_admin(app)
    ip = handler.ip
    back = {
        "/v80/archives-froides/export": "/v80/archives-froides",
        "/v80/archives-froides/import": "/v80/archives-froides",
        "/v80/delegations": "/v80/delegations",
        "/v80/mural": "/v80/mural",
        "/v80/mural/reinitialiser": "/v80/mural",
        "/v80/admin/metriques/relever": "/v80/admin/metriques",
        "/v80/admin/retention": "/v80/admin/retention",
        "/v80/admin/retention/appliquer": "/v80/admin/retention",
        "/v80/admin/maintenance": "/v80/admin/maintenance",
        "/v80/admin/maintenance/annuler": "/v80/admin/maintenance",
        "/v80/confidentialite/export": "/v80/confidentialite",
        "/v80/confidentialite/effacement": "/v80/confidentialite",
        "/v80/onboarding/demarrer": "/v80/onboarding",
        "/v80/onboarding/avancer": "/v80/onboarding",
        "/v80/onboarding/etape": "/v80/onboarding",
        "/v80/onboarding/pause": "/v80/onboarding",
    }.get(path, "/v80/delegations" if revoke else "/v80")
    try:
        if path == "/v80/archives-froides/export":
            password = form.get("password", "")
            if password != form.get("password_confirm", ""):
                raise V80Error(
                    "Les deux mots de passe d'archive ne "
                    "correspondent pas.")
            with app.db.transaction() as conn:
                result = core80.export_encrypted_cold_archive(
                    conn, user, password, ip=ip)
            return _download(
                handler, result["content"],
                "application/octet-stream", result["filename"])
        if path == "/v80/archives-froides/import":
            upload = files.get("archive") or {}
            data = upload.get("data") or b""
            if not data:
                raise V80Error("Aucune archive transmise.")
            password = form.get("password", "")
            if form.get("restore") == "1":
                target = Path(app.db_path).parent / "restaurations-v80"
                with app.db.transaction() as conn:
                    result = core80.restore_encrypted_cold_archive(
                        conn, user, data, password,
                        target_dir=str(target), ip=ip)
                notice = ("Archive vérifiée et restaurée en base "
                          f"séparée : {result.get('path', target)} "
                          "(la base vivante est intacte).")
            else:
                with app.db.transaction() as conn:
                    result = core80.verify_encrypted_cold_archive(
                        conn, user, data, password, ip=ip)
                notice = ("Archive chiffrée vérifiée : "
                          f"{result.get('rows', 0)} ligne(s), "
                          f"{len(result.get('tables') or [])} "
                          "table(s), empreintes conformes.")
            return _redirect(handler, back, notice=notice)
        if path == "/v80/delegations":
            raw = form.get("permissions", "")
            if isinstance(raw, (list, tuple)):
                permissions = list(raw)
            else:
                permissions = [p.strip() for p in str(raw).split(",")
                               if p.strip()]
            # Cases à cocher permission_<nom> (formulaire sans
            # multi-select, le parseur ne garde qu'une valeur/champ).
            permissions += [key[len("permission_"):] for key, value
                            in form.items()
                            if key.startswith("permission_")
                            and value == "1"]
            with app.db.transaction() as conn:
                core80.create_delegation80(
                    conn, user, _int(form, "grantee_id"), permissions,
                    _int(form, "hours"), reason=form.get("reason", ""),
                    ip=ip)
            return _redirect(handler, back,
                             notice="Délégation créée et auditée.")
        if revoke:
            with app.db.transaction() as conn:
                core80.revoke_delegation80(
                    conn, user, int(revoke.group(1)), ip=ip)
            return _redirect(handler, back,
                             notice="Délégation révoquée.")
        if path == "/v80/mural":
            # Formulaire -> clés connues seulement (validation
            # stricte) ; cases décochées = "0" explicite.
            raw = {key: form[key] for key in
                   ("interval", "refresh", "density") if key in form}
            for key in ("rotation", "alerte_visuelle", "alerte_sonore",
                        "show_clock_seconds"):
                raw[key] = "1" if form.get(key) == "1" else "0"
            raw["panels"] = [key[len("panel_"):] for key, value
                             in form.items()
                             if key.startswith("panel_") and value == "1"] \
                or form.get("panels", "")
            with app.db.transaction() as conn:
                core80.set_wall_config(conn, user, raw, ip=ip)
            return _redirect(
                handler, back,
                notice="Configuration murale persistée.")
        if path == "/v80/mural/reinitialiser":
            with app.db.transaction() as conn:
                core80.reset_wall_config(conn, user, ip=ip)
            return _redirect(handler, back,
                             notice="Configuration murale réinitialisée.")
        if path == "/v80/admin/metriques/relever":
            admin.record_sample(user)
            return _redirect(handler, back,
                             notice="Échantillon de santé relevé.")
        if path == "/v80/admin/retention":
            admin.set_retention(
                user, form.get("category", ""), _int(form, "days"),
                form.get("action", ""),
                enabled=form.get("enabled") == "1", ip=ip)
            return _redirect(handler, back,
                             notice="Politique de rétention enregistrée.")
        if path == "/v80/admin/retention/appliquer":
            dry_run = form.get("mode") != "appliquer"
            result = admin.apply_retention(
                user, form.get("category", ""), dry_run=dry_run,
                confirm_purge=form.get("confirm_purge") == "1", ip=ip)
            verb = "Simulation" if dry_run else "Application"
            return _redirect(
                handler, back,
                notice=f"{verb} de rétention : "
                       f"{result.get('touchees', 0)} ligne(s) "
                       f"({result.get('action', '')}).")
        if path == "/v80/admin/maintenance":
            admin.schedule_maintenance(
                user, form.get("starts_at", ""),
                form.get("ends_at", ""),
                message=form.get("message", ""), ip=ip)
            return _redirect(handler, back,
                             notice="Fenêtre de maintenance planifiée.")
        if path == "/v80/admin/maintenance/annuler":
            admin.cancel_maintenance(
                user, _int(form, "window_id"), ip=ip)
            return _redirect(handler, back,
                             notice="Fenêtre de maintenance annulée.")
        if path == "/v80/confidentialite/export":
            target = _int(form, "target_id") or None
            payload = admin.export_personal_json(
                user, target_id=target, ip=ip)
            return _download(
                handler, payload.encode("utf-8"),
                "application/json; charset=utf-8",
                "imperium-os-mes-donnees.json")
        if path == "/v80/confidentialite/effacement":
            target = _int(form, "target_id") or None
            report = admin.erasure_report(
                user, target_id=target, ip=ip)
            body = views80_admin.privacy_page(
                user, csrf, report=report,
                notice="Rapport d'impact préparé : aucune "
                       "suppression n'a été effectuée.")
            return _page(handler, user, csrf,
                         "Vos données personnelles", body)
        if path == "/v80/onboarding/demarrer":
            admin.onboarding_start(
                user, restart=form.get("restart") == "1", ip=ip)
            return _redirect(handler, back,
                             notice="Tour guidé démarré.")
        if path == "/v80/onboarding/avancer":
            admin.onboarding_advance(user, ip=ip)
            return _redirect(handler, back)
        if path == "/v80/onboarding/etape":
            admin.onboarding_goto(user, _int(form, "step"), ip=ip)
            return _redirect(handler, back)
        if path == "/v80/onboarding/pause":
            admin.onboarding_abandon(user, ip=ip)
            return _redirect(
                handler, back,
                notice="Tour guidé mis en pause : votre progression "
                       "est conservée.")
    except (V80Error, V80AdminError) as exc:
        return _redirect(handler, back, error=str(exc))
    return False


def handle(app, handler, user, csrf, method, path, payload,
           cookies=None, files=None) -> bool:
    """Dispatch unique GET/POST V8 ; toute autre méthode retourne False."""
    # Comme web70/web75 : seules GET et POST existent ici ; toute
    # autre méthode n'est pas traitée (jamais un POST déguisé).
    if str(method).upper() == "GET":
        return handle_get(app, handler, user, csrf, path, payload,
                          cookies or {})
    if str(method).upper() == "POST":
        return handle_post(app, handler, user, csrf, path, payload, files)
    return False
