"""Routage 3D d'IMPERIUM OS — routes GET sous /3d/*, lecture seule.

Contrat identique à web65 : handle_get retourne True si la route est
traitée, False sinon. Permissions existantes revérifiées ici et dans
Empire3DService. Aucun POST : les scènes sont en lecture seule.
"""
from __future__ import annotations

from . import views3d
from .empire3d import Empire3DError, Empire3DService

_ROUTES = {
    "/3d": ("territories.view", "hub_summary", "hub_page",
            "Empire en 3D"),
    "/3d/globe": ("territories.view", "globe_data", "globe_page",
                  "Globe impérial 3D"),
    "/3d/hierarchie": ("guardians.view", "hierarchy_data",
                       "hierarchy_page", "Hiérarchie impériale 3D"),
    "/3d/regnes": ("chronology.view", "reigns_data", "reigns_page",
                   "Les 150 règnes en 3D"),
    "/3d/relief": ("territories.view", "relief_data", "relief_page",
                   "Carte territoriale en relief"),
    "/3d/trone": ("throne.view", "throne_data", "throne_page",
                  "Salle du trône 3D"),
    "/3d/visite": ("territories.view", "tour_data", "tour_page",
                   "Visite guidée de l'Empire"),
    "/3d/donnees": ("economy.view", "data_data", "data_page",
                    "Données en 3D"),
}


def register(app):
    """Branche le service 3D (app.v3d) s'il ne l'est pas déjà, et le retourne.
    Branche le service 3D (app.v3d) s'il ne l'est pas déjà, et le retourne."""
    if getattr(app, "v3d", None) is None:
        app.v3d = Empire3DService(app.db)
    return app.v3d


def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET /3d/* en lecture seule : True si traitée, False sinon."""
    if not isinstance(path, str):
        return False
    route = _ROUTES.get(path)
    if route is None:
        return False
    permission, service_method, view_name, title = route
    if user is None or not user.can(permission):
        handler.forbidden(user)
        return True
    service = register(app)
    query = query if isinstance(query, dict) else {}
    notice = query.get("notice", "")
    error = query.get("erreur", "")
    notice = notice[:300] if isinstance(notice, str) else ""
    error = error[:300] if isinstance(error, str) else ""
    try:
        data = getattr(service, service_method)(user)
    except Empire3DError as exc:
        if "permission" in str(exc).lower():
            handler.forbidden(user)
            return True
        try:
            summary = service.hub_summary(user)
        except Empire3DError:
            handler.forbidden(user)
            return True
        handler.page(user, csrf, title,
                     views3d.hub_page(user, csrf, summary, "", str(exc)))
        return True
    handler.page(user, csrf, title,
                 getattr(views3d, view_name)(user, csrf, data,
                                             notice, error))
    return True


def handle_post(app, handler, user, csrf, path, form, files=None) -> bool:
    """Aucun POST en 3D : retourne toujours False (lecture seule)."""
    return False
