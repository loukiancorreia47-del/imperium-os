"""Routage V10 d'IMPERIUM OS — centre final « Le Trône achevé ».

Routes sous ``/v10/*`` :

- ``/v10`` : centre final (compteurs réels, état de préparation,
  générations réunies) ;
- ``/v10/audit`` : audit de préparation mesuré, historisable ;
- ``/v10/sceaux`` : historique des audits/sceaux et vérification
  de la chaîne de hachage ;
- ``/v10/manifeste`` : export du manifeste final vérifiable
  (EMPEREUR seul) et revérification d'empreinte.

Contrat identique aux générations précédentes :
``handle_get``/``handle_post`` retournent True si la route est
traitée. Le CSRF est vérifié par web.py AVANT le dispatch ; les
permissions sont revérifiées ici puis dans ``empire100``. Les actes
de souveraineté (sceller, exporter) ne passent jamais par une
délégation temporaire : rôle EMPEREUR uniquement, vérifié deux fois.
Post/Redirect/Get sur les POST d'action ; seul l'export du
manifeste répond directement, en pièce jointe ``no-store``.
"""
from __future__ import annotations

from http import HTTPStatus
from urllib.parse import quote

from . import views100
from .empire100 import V100Error, V100Service

NAV_ITEMS = (
    ("/v10", "control", "Centre final V10", "v10.view"),
    ("/v10/audit", "audit", "Audit de préparation V10", "v10.view"),
    ("/v10/sceaux", "vault", "Sceaux de version", "v10.view"),
    ("/v10/manifeste", "archives", "Manifeste final", "v10.view"),
)

# Sujets d'aide au format guide._topic, ajoutés à guide.TOPICS.
HELP_TOPICS = (
    {"id": "v10-centre-final", "category": "Démarrage",
     "title": "Centre final V10 — Le Trône achevé",
     "route": "/v10",
     "keywords": "v10 version finale centre final trône achevé "
                 "boss de fin générations",
     "summary": "La V10 couronne toutes les générations : compteurs "
                "réels, état de préparation mesuré, accès à chaque "
                "centre (V5 à V8, 3D, sécurité) depuis un seul toit.",
     "steps": ("Ouvrez /v10 : le héros affiche les compteurs réels "
               "de l'Empire et le nombre de sceaux de version.",
               "L'état de préparation résume l'audit frais : score, "
               "bloqueurs, attentions — rien n'est arrondi.",
               "Chaque génération couronnée s'ouvre d'un clic ; "
               "rien de l'ancien ne disparaît."),
     "limits": "La V10 prouve et relie ; elle ne remplace ni la "
               "sauvegarde, ni votre arbitrage sur les décisions "
               "À VÉRIFIER."},
    {"id": "v10-audit-sceau", "category": "Système",
     "title": "Audit de préparation et sceau de version",
     "route": "/v10/audit",
     "keywords": "audit préparation score bloqueur sceller sceau "
                 "chaîne hachage version finale",
     "summary": "Audit déterministe sur faits mesurés (intégrité, "
                "souverain unique, TOTP, sauvegarde, disque, "
                "liaison 7874), score transparent, puis scellement "
                "EMPEREUR seul chaîné par SHA-256.",
     "steps": ("Ouvrez /v10/audit : chaque contrôle affiche sa "
               "preuve et l'action qui le répare.",
               "Historisez l'audit pour garder la trace datée "
               "(EMPEREUR ou ADMINISTRATEUR).",
               "Sans bloqueur, scellez depuis la même page : un "
               "audit frais précède le sceau, refus net sinon.",
               "Vérifiez la chaîne des sceaux dans /v10/sceaux : "
               "toute altération y est nommée."),
     "limits": "Un bloqueur interdit le scellement ; les attentions "
               "(décisions en attente, TOTP absent…) baissent le "
               "score sans l'interdire, et restent affichées."},
    {"id": "v10-manifeste", "category": "Système",
     "title": "Manifeste final vérifiable",
     "route": "/v10/manifeste",
     "keywords": "manifeste export json empreinte sha256 vérifier "
                 "preuve portable",
     "summary": "Export JSON en liste blanche stricte (version, "
                "compteurs, audit, dernier sceau — aucun secret), "
                "empreinte SHA-256 embarquée et revérifiable.",
     "steps": ("EMPEREUR : exportez le manifeste depuis "
               "/v10/manifeste et rangez-le hors du PC.",
               "Pour prouver plus tard qu'il n'a pas été retouché, "
               "collez son contenu dans le formulaire de "
               "revérification de la même page.",
               "Empreinte conforme = contenu intact depuis "
               "l'export ; non conforme = modification détectée."),
     "limits": "Le manifeste prouve l'état agrégé, il ne contient "
               "ni vos documents ni de quoi restaurer : la "
               "sauvegarde de la base reste indispensable."},
)

_GET_PERMISSION = {
    "/v10": "v10.view",
    "/v10/audit": "v10.view",
    "/v10/sceaux": "v10.view",
    "/v10/manifeste": "v10.view",
}
_POST_PERMISSION = {
    "/v10/audit/historiser": "v10.audit",
    "/v10/sceaux/sceller": "v10.seal",
    "/v10/manifeste/exporter": "v10.export",
    "/v10/manifeste/verifier": "v10.view",
}
_TITLES = {
    "/v10": "Centre final V10 — Le Trône achevé",
    "/v10/audit": "Audit de préparation V10",
    "/v10/sceaux": "Sceaux de version V10",
    "/v10/manifeste": "Manifeste final V10",
}


def register(app):
    """Branche le service V10 (app.v100) et garantit le schéma v13."""
    if getattr(app, "v100", None) is None:
        app.v100 = V100Service(app.db)
    return app.v100


def get_service(app):
    """Service V10, créé au premier accès si besoin."""
    return register(app)


def _notice_error(query):
    """(notice, erreur) bornées depuis la query string."""
    query = query or {}
    return (str(query.get("notice") or "")[:300],
            str(query.get("erreur") or "")[:300])


def _redirect(handler, path, notice="", error=""):
    """Redirection Post/Redirect/Get avec message borné et encodé."""
    if error:
        location = f"{path}?erreur={quote(error)}"
    elif notice:
        location = f"{path}?notice={quote(notice)}"
    else:
        location = path
    handler.redirect(location)
    return True


def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET /v10/* : True si traitée, False sinon."""
    permission = _GET_PERMISSION.get(path)
    if permission is None:
        return False
    if user is None or not user.can(permission):
        handler.forbidden(user)
        return True
    notice, error = _notice_error(query)
    service = get_service(app)
    title = _TITLES.get(path, "IMPERIUM OS V10")
    try:
        if path == "/v10":
            body = views100.hub_page(
                user, csrf, service.counters(user),
                service.run_audit(user), service.verify_chain(user),
                notice=notice, error=error)
        elif path == "/v10/audit":
            body = views100.audit_page(
                user, csrf, service.run_audit(user),
                can_audit=user.can("v10.audit"),
                can_seal=user.can("v10.seal"),
                notice=notice, error=error)
        elif path == "/v10/sceaux":
            body = views100.seals_page(
                user, csrf, service.history(user),
                service.verify_chain(user),
                can_seal=user.can("v10.seal"),
                notice=notice, error=error)
        elif path == "/v10/manifeste":
            body = views100.manifest_page(
                user, csrf, can_export=user.can("v10.export"),
                notice=notice, error=error)
        else:  # pragma: no cover - table ci-dessus exhaustive
            return False
    except V100Error as exc:
        if path == "/v10":
            from .views import esc
            body = (f'<div class="alert err" role="alert">'
                    f"{esc(exc)}</div>")
            handler.page(user, csrf, title, body)
            return True
        return _redirect(handler, "/v10", error=str(exc))
    handler.page(user, csrf, title, body)
    return True


def handle_post(app, handler, user, csrf, path, form, files=None) -> bool:
    """Routes POST /v10/* (CSRF déjà vérifié) : True si traitée."""
    form = form or {}
    permission = _POST_PERMISSION.get(path)
    if permission is None:
        return False
    if user is None or not user.can(permission):
        handler.forbidden(user)
        return True
    service = get_service(app)
    ip = handler.ip
    try:
        if path == "/v10/audit/historiser":
            report = service.record_audit(user, ip=ip)
            return _redirect(
                handler, "/v10/audit",
                notice=f"Audit historisé : {report['score']}/100, "
                       f"{report['blockers']} bloqueur(s), "
                       f"{report['warnings']} attention(s).")
        if path == "/v10/sceaux/sceller":
            sealed = service.seal(user, ip=ip)
            return _redirect(
                handler, "/v10/sceaux",
                notice=f"Version finale scellée, Votre Majesté. "
                       f"Score {sealed['score']}/100, empreinte "
                       f"{sealed['seal_hash'][:16]}…")
        if path == "/v10/manifeste/exporter":
            data = service.export_manifest(user, ip=ip)
            handler.send_response(HTTPStatus.OK)
            handler.send_header("Content-Type",
                                "application/json; charset=utf-8")
            handler.send_header(
                "Content-Disposition",
                'attachment; filename="imperium-os-manifeste-'
                'final.json"')
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("Content-Length", str(len(data)))
            handler._security_headers()
            handler.end_headers()
            handler._write(data)
            return True
        if path == "/v10/manifeste/verifier":
            verdict = service.verify_manifest(
                user, form.get("manifeste", ""))
            body = views100.manifest_page(
                user, csrf, can_export=user.can("v10.export"),
                verdict=verdict)
            handler.page(user, csrf, _TITLES["/v10/manifeste"], body)
            return True
    except V100Error as exc:
        back = {"/v10/audit/historiser": "/v10/audit",
                "/v10/sceaux/sceller": "/v10/sceaux",
                "/v10/manifeste/exporter": "/v10/manifeste",
                "/v10/manifeste/verifier": "/v10/manifeste"}
        return _redirect(handler, back.get(path, "/v10"),
                         error=str(exc))
    return False  # pragma: no cover - table ci-dessus exhaustive
