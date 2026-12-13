"""Routage V7.5 d'IMPERIUM OS — routes sous /v75/*.

Contrat identique à web70 : ``handle_get``/``handle_post`` retournent
True si la route est traitée, False sinon (``handle`` dispatche les
deux). Le CSRF est vérifié par web.py AVANT le dispatch, comme pour
toutes les générations ; les permissions sont revérifiées ici à
chaque route, côté serveur — en tenant compte des délégations
temporaires actives (``can75``) — et une troisième fois dans
empire75. Post/Redirect/Get sur les POST d'action ; seul l'aperçu
de modèle répond directement en page (lecture seule, aucune
écriture, valeurs jamais mises dans l'URL).

Intégration par le coordinateur (points exacts dans le rapport) :
1. ``from . import web75`` (ligne d'import de web.py), puis dans le
   dispatch GET après web70 :
   ``if web75.handle_get(app, self, user, csrf, path, query, cookies): return``
   et dans les deux dispatch POST (urlencoded et multipart) après
   web70 :
   ``if web75.handle_post(app, self, user, csrf, path, form, files): return``
2. ``web75.register(app)`` dans ``Application.__init__`` après
   ``web70.register(self)`` ; fusion de
   ``empire75.PERMISSIONS_V75`` dans ``identity.PERMISSIONS`` ;
   entrées ``NAV_ITEMS`` dans ``views.layout``.
3. Schéma v11 additif : ``empire75.ensure_schema(conn)`` dans
   ``Database.initialize`` si ``version < 11`` et
   ``SCHEMA_VERSION = 11`` (v9/v10 déjà pris par V6.5/V7.0).
4. Aide : ajouter ``HELP_TOPICS`` à ``guide.TOPICS``.
5. Délégation dans tout le site (optionnel mais recommandé) :
   brancher ``empire75.can_effective`` dans le contrôle de
   permission de web.py ; sans cela elle n'agit que dans /v75/*.
"""
from __future__ import annotations

import re
from urllib.parse import quote

from . import views75
from .empire75 import (NOTIF_CATEGORIES, NOTIF_CHANNELS,
                       PERMISSIONS_V75, V75Error, V75Service)

NAV_ITEMS = (
    ("/v75", "control", "Centre V7.5", "v75.view"),
    ("/v75/notifications", "control", "Notifications unifiées",
     "notifications.center.use"),
    ("/v75/versions", "archives", "Versions de documents",
     "docversions.view"),
    ("/v75/modeles", "archives", "Modèles", "templates.use"),
    ("/v75/signatures", "audit", "Signatures", "signatures.view"),
    ("/v75/delegations", "users", "Délégations", "delegations.view"),
    ("/v75/journal", "audit", "Journal des changements",
     "changelog.view"),
    ("/v75/statistiques", "control", "Statistiques d'usage",
     "usage.view"),
)

# Sujets d'aide au format guide._topic, à ajouter à guide.TOPICS.
HELP_TOPICS = (
    {"id": "v75-notifications", "category": "Quotidien",
     "title": "Centre de notifications unifié et heures calmes",
     "route": "/v75/notifications",
     "keywords": "notification préférences catégorie canal résumé "
                 "quotidien heures calmes différée",
     "summary": "Toutes vos notifications au même endroit, avec "
                "des préférences fines par catégorie et par canal "
                "(interne immédiat ou résumé quotidien) et des "
                "heures calmes qui diffèrent la livraison.",
     "steps": ("Cochez, par catégorie, le canal interne et/ou le "
               "résumé quotidien, puis enregistrez.",
               "Réglez vos heures calmes et votre décalage UTC ; "
               "les notifications internes seront différées, sauf "
               "la sécurité.",
               "Générez le résumé quotidien quand vous voulez : un "
               "seul par jour, il agrège la file « résumé »."),
     "limits": "Les notifications de sécurité internes ne peuvent "
               "pas être désactivées."},
    {"id": "v75-versions-modeles", "category": "Quotidien",
     "title": "Versions de documents et modèles",
     "route": "/v75/versions",
     "keywords": "version comparaison diff restauration modèle "
                 "décret variable génération",
     "summary": "Comparez deux versions d'un document riche ligne "
                "à ligne, restaurez-en une sans effacer "
                "l'historique, et générez documents ou décrets "
                "depuis des modèles à variables {{nom}}.",
     "steps": ("Versions : choisissez un document, comparez deux "
               "versions, restaurez si vous êtes propriétaire.",
               "Modèles : créez un modèle avec des variables "
               "{{nom}}, prévisualisez, puis générez.",
               "Un modèle décret généré devient un document "
               "officiel numéroté DEC-AAAA-NNN."),
     "limits": "La génération d'un décret exige official.manage ; "
               "la restauration est réservée au propriétaire."},
    {"id": "v75-signatures-delegations", "category": "Empire",
     "title": "Signatures multiples et délégations temporaires",
     "route": "/v75/signatures",
     "keywords": "signature circuit signataire refus délégation "
                 "permission temporaire révocation",
     "summary": "Circuits de signature ordonnés sur les documents "
                "officiels (refus motivé possible) et délégations "
                "de permissions bornées dans le temps, révocables "
                "et auditées.",
     "steps": ("Ouvrez un circuit en désignant les signataires "
               "dans l'ordre ; chacun est notifié à son tour.",
               "Signez ou refusez avec motif quand vient votre "
               "tour.",
               "Déléguez une de vos permissions pour 1 heure à 30 "
               "jours maximum, révocable à tout moment."),
     "limits": "Jamais de délégation vers l'EMPEREUR, jamais au-delà "
               "de vos droits, jamais les permissions sensibles. "
               "Si le document change après l'ouverture du circuit, "
               "la signature est bloquée."},
    {"id": "v75-journal-statistiques", "category": "Empire",
     "title": "Journal des changements et statistiques d'usage",
     "route": "/v75/journal",
     "keywords": "journal changements historique objet "
                 "statistiques usage audit agrégats",
     "summary": "Historique par objet (qui, quoi, quand, champs "
                "modifiés sans valeurs) et statistiques d'usage "
                "agrégées depuis le journal d'audit, sans contenu.",
     "steps": ("Filtrez le journal par type d'objet et "
               "identifiant.",
               "Statistiques : choisissez la période ; la portée "
               "globale est réservée à la gestion."),
     "limits": "Sans la vue globale, vous ne voyez que vos propres "
               "actions."},
)

_GET_PERMISSION = {
    "/v75": "v75.view",
    "/v75/notifications": "notifications.center.use",
    "/v75/versions": "docversions.view",
    "/v75/modeles": "templates.use",
    "/v75/signatures": "signatures.view",
    "/v75/delegations": "delegations.view",
    "/v75/journal": "changelog.view",
    "/v75/statistiques": "usage.view",
}
_POST_PERMISSION = {
    "/v75/notifications/lire": "notifications.center.use",
    "/v75/notifications/tout-lire": "notifications.center.use",
    "/v75/notifications/preferences": "notifications.center.use",
    "/v75/notifications/heures-calmes": "notifications.center.use",
    "/v75/notifications/resume": "notifications.center.use",
    "/v75/versions/restaurer": "docversions.restore",
    "/v75/modeles": "templates.use",
    "/v75/signatures": "signatures.create",
    "/v75/delegations": "delegations.create",
    "/v75/delegations/revoquer": "delegations.view",
}
_TEMPLATE_RE = re.compile(r"^/v75/modeles/(\d+)$")
_TEMPLATE_ACTION_RE = re.compile(
    r"^/v75/modeles/(\d+)/(apercu|generer|modifier|supprimer)$")
_CIRCUIT_RE = re.compile(r"^/v75/signatures/(\d+)$")
_CIRCUIT_ACTION_RE = re.compile(
    r"^/v75/signatures/(\d+)/(signer|refuser|annuler)$")
_TITLES = {
    "/v75": "Centre V7.5",
    "/v75/notifications": "Notifications unifiées",
    "/v75/versions": "Versions de documents",
    "/v75/modeles": "Modèles",
    "/v75/signatures": "Signatures multiples",
    "/v75/delegations": "Délégations temporaires",
    "/v75/journal": "Journal des changements",
    "/v75/statistiques": "Statistiques d'usage",
}


def register(app):
    """Branche le service V7.5 (app.v75) et le schéma additif."""
    if getattr(app, "v75", None) is None:
        app.v75 = V75Service(app.db)
    return app.v75


def get_service(app):
    """Service V7.5 de l'application, créé au premier accès si besoin."""
    return register(app)


def can75(app, user, permission):
    """Permission effective : rôle, table V7.5, ou délégation
    temporaire active (vérifiée en base, jamais de cache)."""
    if user is None or not getattr(user, "is_active", False):
        return False
    if user.can(permission):
        return True
    if permission in PERMISSIONS_V75.get(user.role, frozenset()):
        return True
    try:
        return get_service(app).can(user, permission)
    except Exception:
        return False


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


def _values_from_form(form):
    return {key[4:]: value for key, value in (form or {}).items()
            if key.startswith("var_")}


def _signer_ids_from_form(form):
    # web.py ne garde qu'une valeur par champ : sélecteurs ordonnés
    # signer_1..signer_10, ou liste d'identifiants prioritaire.
    order = str(form.get("signer_order", "")).strip()
    if order:
        return [part.strip() for part in order.split(",")
                if part.strip()]
    selected = [str(form.get(f"signer_{position}", "")).strip()
                for position in range(1, 11)]
    selected = [value for value in selected if value]
    if selected:
        return selected
    raw = form.get("signer_ids", "")
    if isinstance(raw, (list, tuple)):
        return list(raw)
    return [raw] if raw else []


def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET /v75/* : True si traitée, False sinon (délégations
    comprises)."""
    template_match = _TEMPLATE_RE.match(path)
    circuit_match = _CIRCUIT_RE.match(path)
    permission = _GET_PERMISSION.get(path)
    if template_match:
        permission = "templates.use"
    if circuit_match:
        permission = "signatures.view"
    if permission is None:
        return False
    if not can75(app, user, permission):
        handler.forbidden(user)
        return True
    service = get_service(app)
    query = query or {}
    notice, error = _notice_error(query)
    title = _TITLES.get(path, "IMPERIUM OS V7.5")
    try:
        if template_match:
            template = service.template(
                user, int(template_match.group(1)))
            body = views75.template_page(user, csrf, template,
                                         notice=notice, error=error)
            title = f"Modèle — {template['name']}"
        elif circuit_match:
            circuit = service.circuit(
                user, int(circuit_match.group(1)))
            body = views75.signature_page(user, csrf, circuit,
                                          notice, error)
            title = f"Circuit — {circuit['document_number']}"
        elif path == "/v75":
            body = views75.hub_page(user, csrf, service.hub(user),
                                    notice, error)
        elif path == "/v75/notifications":
            category = str(query.get("categorie", ""))[:40]
            center = service.notifications(
                user, category,
                unread_only=query.get("non_lues") == "1")
            body = views75.notifications_page(
                user, csrf, center, service.preferences(user),
                category, notice, error)
        elif path == "/v75/versions":
            detail = diff = None
            if query.get("document"):
                detail = service.versions(user, query["document"])
                if query.get("de") and query.get("vers"):
                    diff = service.diff(user, query["document"],
                                        query["de"], query["vers"])
            body = views75.versions_page(
                user, csrf, service.documents(user), detail, diff,
                notice, error)
        elif path == "/v75/modeles":
            body = views75.templates_page(
                user, csrf, service.templates(user), notice, error)
        elif path == "/v75/signatures":
            body = views75.signatures_page(
                user, csrf, service.circuits(user),
                service.officials(user), service.users(user),
                can75(app, user, "signatures.create"),
                notice, error)
        elif path == "/v75/delegations":
            can_create = can75(app, user, "delegations.create")
            body = views75.delegations_page(
                user, csrf, service.delegations(user),
                service.users(user),
                service.delegable(user) if can_create else [],
                can_create, notice, error)
        elif path == "/v75/journal":
            object_type = str(query.get("type", ""))[:40]
            object_id = str(query.get("id", ""))[:80]
            if object_type and object_id:
                entries = service.object_history(user, object_type,
                                                 object_id)
            else:
                entries = service.recent_changes(user, object_type)
            body = views75.changelog_page(user, csrf, entries,
                                          object_type, object_id,
                                          notice, error)
        elif path == "/v75/statistiques":
            stats = service.usage(
                user, query.get("jours") or 30,
                query.get("portee") or "own")
            body = views75.statistics_page(
                user, csrf, stats,
                can75(app, user, "usage.global.view"),
                notice, error)
        else:  # pragma: no cover
            return False
    except V75Error as exc:
        try:
            body = views75.hub_page(user, csrf, service.hub(user),
                                    "", str(exc))
        except V75Error:
            from .views import esc
            body = (f'<div class="alert err" role="alert">'
                    f"{esc(exc)}</div>")
        handler.page(user, csrf, title, body)
        return True
    handler.page(user, csrf, title, body)
    return True


def handle_post(app, handler, user, csrf, path, form,
                files=None) -> bool:
    """Routes POST /v75/* (CSRF déjà vérifié) : True si traitée, False sinon.
    Routes POST /v75/* (CSRF déjà vérifié) : True si traitée, False sinon."""
    template_action = _TEMPLATE_ACTION_RE.match(path)
    circuit_action = _CIRCUIT_ACTION_RE.match(path)
    permission = _POST_PERMISSION.get(path)
    if template_action:
        permission = "templates.use"
    if circuit_action:
        permission = "signatures.sign" \
            if circuit_action.group(2) in ("signer", "refuser") \
            else "signatures.view"
    if permission is None:
        return False
    if not can75(app, user, permission):
        handler.forbidden(user)
        return True
    service = get_service(app)
    form = form or {}
    ip = getattr(handler, "ip", "")
    back = "/v75"
    if path.startswith("/v75/notifications"):
        back = "/v75/notifications"
    elif path.startswith("/v75/versions"):
        back = "/v75/versions"
        if form.get("document_id"):
            back += f"?document={quote(str(form['document_id']))}"
    elif template_action:
        back = f"/v75/modeles/{template_action.group(1)}"
    elif path.startswith("/v75/modeles"):
        back = "/v75/modeles"
    elif circuit_action:
        back = f"/v75/signatures/{circuit_action.group(1)}"
    elif path.startswith("/v75/signatures"):
        back = "/v75/signatures"
    elif path.startswith("/v75/delegations"):
        back = "/v75/delegations"
    try:
        if path == "/v75/notifications/lire":
            service.mark_read(user, form.get("source", ""),
                              form.get("notification_id", ""))
            return _redirect(handler, back,
                             notice="Notification marquée lue.")
        if path == "/v75/notifications/tout-lire":
            count = service.mark_all_read(user, ip)
            return _redirect(handler, back,
                             notice=f"{count} notification(s) "
                                    "marquée(s) lue(s).")
        if path == "/v75/notifications/preferences":
            matrix = {
                category: {
                    channel: True if (category == "securite"
                                      and channel == "interne")
                    else form.get(
                        f"pref_{category}_{channel}") == "1"
                    for channel in NOTIF_CHANNELS}
                for category in NOTIF_CATEGORIES}
            service.set_preferences(user, matrix, ip)
            return _redirect(handler, back,
                             notice="Préférences enregistrées.")
        if path == "/v75/notifications/heures-calmes":
            service.set_quiet_hours(
                user, form.get("quiet_start", ""),
                form.get("quiet_end", ""),
                form.get("utc_offset_minutes") or 0,
                form.get("digest_hour") or 8, ip)
            return _redirect(handler, back,
                             notice="Heures calmes enregistrées.")
        if path == "/v75/notifications/resume":
            digest = service.generate_digest(user, ip)
            if digest is None:
                return _redirect(
                    handler, back,
                    notice="Aucune notification en attente de résumé "
                           "pour aujourd'hui.")
            if not digest["created"]:
                return _redirect(
                    handler, back,
                    notice="Le résumé du jour existe déjà "
                           "(idempotent).")
            return _redirect(
                handler, back,
                notice=f"Résumé quotidien généré : "
                       f"{digest['item_count']} notification(s) "
                       "agrégée(s).")
        if path == "/v75/versions/restaurer":
            result = service.restore(user, form.get("document_id", ""),
                                     form.get("version", ""), ip)
            return _redirect(
                handler, back,
                notice=f"Version v{result['restored_version']} "
                       f"restaurée comme nouvelle version "
                       f"v{result['new_version']}.")
        if path == "/v75/modeles":
            template = service.create_template(
                user, form.get("kind", "document"),
                form.get("name", ""), form.get("body", ""),
                form.get("visibility", "privé"), ip)
            return _redirect(handler, f"/v75/modeles/{template['id']}",
                             notice="Modèle créé.")
        if template_action:
            template_id = int(template_action.group(1))
            action = template_action.group(2)
            if action == "apercu":
                # Lecture seule : page directe, aucune écriture,
                # valeurs jamais dans l'URL (exception PRG assumée).
                template = service.template(user, template_id)
                preview = service.preview_template(
                    user, template_id, _values_from_form(form))
                handler.page(
                    user, csrf, f"Modèle — {template['name']}",
                    views75.template_page(user, csrf, template,
                                          preview=preview))
                return True
            if action == "generer":
                generated = service.generate(
                    user, template_id, _values_from_form(form),
                    title=form.get("title", ""),
                    recipient=form.get("recipient", ""), ip=ip)
                if generated["kind"] == "decret":
                    notice = (f"Décret {generated['number']} généré "
                              "et numéroté.")
                else:
                    notice = ("Document généré (document riche "
                              f"n° {generated['id']}, version 1).")
                return _redirect(handler, "/v75/modeles",
                                 notice=notice)
            if action == "modifier":
                service.update_template(
                    user, template_id, form.get("kind", "document"),
                    form.get("name", ""), form.get("body", ""),
                    form.get("visibility", "privé"), ip)
                return _redirect(handler, back,
                                 notice="Modèle enregistré.")
            if action == "supprimer":
                service.delete_template(user, template_id, ip)
                return _redirect(handler, "/v75/modeles",
                                 notice="Modèle supprimé.")
        if path == "/v75/signatures":
            circuit = service.create_circuit(
                user, form.get("document_id", ""),
                _signer_ids_from_form(form), ip)
            return _redirect(handler, f"/v75/signatures/{circuit['id']}",
                             notice="Circuit de signature ouvert, "
                                    "premier signataire notifié.")
        if circuit_action:
            circuit_id = int(circuit_action.group(1))
            action = circuit_action.group(2)
            if action == "signer":
                circuit = service.sign(user, circuit_id, ip)
                notice = "Signature enregistrée." + (
                    " Circuit terminé." if circuit["status"]
                    == "termine" else " Signataire suivant notifié.")
                return _redirect(handler, back, notice=notice)
            if action == "refuser":
                service.refuse(user, circuit_id,
                               form.get("reason", ""), ip)
                return _redirect(handler, back,
                                 notice="Refus motivé enregistré, "
                                        "circuit clos.")
            if action == "annuler":
                service.cancel_circuit(user, circuit_id, ip)
                return _redirect(handler, back,
                                 notice="Circuit annulé.")
        if path == "/v75/delegations":
            delegation = service.create_delegation(
                user, form.get("grantee_id", ""),
                form.get("permission", ""), form.get("hours", ""),
                reason=form.get("reason", ""), ip=ip)
            return _redirect(
                handler, back,
                notice=f"Délégation active jusqu'au "
                       f"{delegation['expires_at'][:16].replace('T', ' ')}"
                       " (UTC), bénéficiaire notifié.")
        if path == "/v75/delegations/revoquer":
            service.revoke_delegation(
                user, form.get("delegation_id", ""), ip)
            return _redirect(handler, back,
                             notice="Délégation révoquée.")
    except (V75Error, ValueError, OverflowError) as exc:
        return _redirect(handler, back, error=str(exc)[:300])
    return False  # pragma: no cover


def handle(app, handler, user, csrf, method, path, payload=None,
           cookies=None, files=None) -> bool:
    """Dispatch unique GET/POST (même alias que web70)."""
    if str(method).upper() == "GET":
        return handle_get(app, handler, user, csrf, path,
                          payload or {}, cookies or {})
    if str(method).upper() == "POST":
        return handle_post(app, handler, user, csrf, path,
                           payload or {}, files)
    return False
