"""Routage V10 Édition souveraine — vie courante, modules, outils.

Routes sous ``/v10/*`` (en plus du centre final de web100) :
Aujourd'hui, semaine, 44 modules CRUD + export CSV, graphiques,
outils/calculateurs, flashcards, calendrier unifié, kanban,
matrice d'Eisenhower, recherche globale, rapport hebdomadaire,
préférences/thèmes, liste des nouveautés.

Contrat des générations précédentes : ``handle_get``/``handle_post``
retournent True si la route est traitée, CSRF vérifié par web.py
avant dispatch, permission ``v10.modules.use`` revérifiée ici puis
dans empire101, données bornées au compte connecté.
Post/Redirect/Get sur les actions ; les outils répondent en direct
(un mot de passe généré ne transite jamais par une URL ni un journal).
"""
from __future__ import annotations

import re
from datetime import date
from http import HTTPStatus
from urllib.parse import quote

from . import views101
from .empire101 import (MODULES, V101Error, V101Service, calc_electrique,
                        calc_mtbf, calc_trs, convert_units,
                        generate_password, sha256_text, system_monitor,
                        world_clock)

NAV_ITEMS = (
    ("/v10/aujourdhui", "calendrier", "Aujourd'hui — vie courante",
     "v10.view"),
    ("/v10/modules", "archives", "Modules vie & Empire V10",
     "v10.view"),
    ("/v10/graphiques", "statistiques", "Graphiques V10", "v10.view"),
    ("/v10/outils", "atelier", "Outils & calculateurs V10",
     "v10.view"),
    ("/v10/flashcards", "aide", "Flashcards V10", "v10.view"),
    ("/v10/calendrier", "calendrier", "Calendrier unifié V10",
     "v10.view"),
    ("/v10/kanban", "objectifs", "Kanban projets V10", "v10.view"),
    ("/v10/eisenhower", "decisions", "Matrice d'Eisenhower",
     "v10.view"),
    ("/v10/recherche", "recherche", "Recherche globale V10",
     "v10.view"),
    ("/v10/rapport", "rapports", "Rapport hebdomadaire V10",
     "v10.view"),
    ("/v10/preferences", "parametres", "Thèmes & préférences V10",
     "v10.view"),
    ("/v10/nouveautes", "etoile", "Nouveautés V10", "v10.view"),
)

HELP_TOPICS = (
    {"id": "v10-vie-courante", "category": "Quotidien",
     "title": "Aujourd'hui et les modules de vie courante V10",
     "route": "/v10/aujourdhui",
     "keywords": "aujourd'hui vie courante habitudes frigo factures "
                 "voiture congés routines journée semaine",
     "summary": "La page Aujourd'hui assemble votre journée réelle "
                "depuis 44 modules : habitudes, routines, plan de "
                "journée, repas, rendez-vous, péremptions, factures, "
                "voiture, congés, pièces détachées…",
     "steps": ("Ouvrez /v10/aujourdhui chaque matin : retards, "
               "échéances du jour et demain en un coup d'œil.",
               "Ajoutez vos éléments dans /v10/modules : chaque "
               "module a statuts, priorités, échéances, recherche "
               "et export CSV.",
               "Le calendrier unifié et la semaine regroupent "
               "toutes les échéances, modules confondus."),
     "limits": "Vos données de modules sont par compte et locales ; "
               "rien n'est inventé, une journée vide le dit."},
    {"id": "v10-outils", "category": "Quotidien",
     "title": "Outils et calculateurs V10",
     "route": "/v10/outils",
     "keywords": "mtbf mttr trs oee électrique ohm convertisseur "
                 "unités mot de passe qr horloge système minuteur",
     "summary": "Calculateurs industriels (MTBF/MTTR, TRS, "
                "électricité), convertisseur d'unités, générateur "
                "de mots de passe, QR code, horloge mondiale, "
                "moniteur système réel, minuteur de concentration.",
     "steps": ("Choisissez l'outil dans /v10/outils et saisissez "
               "vos valeurs mesurées.",
               "Le résultat s'affiche et rejoint l'historique des "
               "calculs (sauf mots de passe, jamais stockés).",
               "Journalisez vos sessions de concentration : elles "
               "alimentent vos graphiques."),
     "limits": "Les calculateurs appliquent les formules "
               "standard ; la qualité du résultat dépend de vos "
               "mesures d'entrée."},
    {"id": "v10-flashcards-graphiques", "category": "Quotidien",
     "title": "Flashcards et graphiques V10",
     "route": "/v10/flashcards",
     "keywords": "flashcards leitner révision bts graphiques "
                 "statistiques courbe anneau thèmes effets",
     "summary": "Révision espacée Leitner pour le BTS et "
                "graphiques SVG sur vos données réelles ; thèmes "
                "et effets spéciaux réglables dans les préférences.",
     "steps": ("Créez vos cartes par paquet (ex. BTS MSP) dans "
               "/v10/flashcards.",
               "Révisez chaque jour les cartes dues : bonne "
               "réponse = intervalle plus long.",
               "Suivez votre activité dans /v10/graphiques et "
               "choisissez vos widgets dans /v10/preferences."),
     "limits": "Les graphiques ne montrent que vos saisies ; "
               "sans données, ils le disent au lieu d'inventer."},
)

_GET_SIMPLE = {
    "/v10/aujourdhui", "/v10/semaine", "/v10/modules",
    "/v10/graphiques", "/v10/outils", "/v10/flashcards",
    "/v10/calendrier", "/v10/kanban", "/v10/eisenhower",
    "/v10/recherche", "/v10/rapport", "/v10/preferences",
    "/v10/nouveautes", "/v10/demarrage", "/v10/mur",
    "/v10/rapport/export.csv",
}
_MODULE_RE = re.compile(r"^/v10/modules/([a-z0-9-]+)$")
_EXPORT_RE = re.compile(r"^/v10/modules/([a-z0-9-]+)/export\.csv$")
_ITEM_RE = re.compile(
    r"^/v10/modules/([a-z0-9-]+)/(\d+)/(statut|supprimer|modifier|dupliquer)$")
_CARD_RE = re.compile(r"^/v10/flashcards/(\d+)/(reviser|supprimer)$")


def register(app):
    """Branche le service V10 Édition souveraine (schéma v14)."""
    if getattr(app, "v101", None) is None:
        app.v101 = V101Service(app.db)
    return app.v101


def get_service(app):
    """Service V10 Édition souveraine, créé au premier accès."""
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


def _allowed(handler, user) -> bool:
    """Permission modules V10, refus propre sinon."""
    if user is None or not user.can("v10.modules.use"):
        handler.forbidden(user)
        return False
    return True


def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET V10 Édition souveraine : True si traitée."""
    module_match = _MODULE_RE.match(path)
    export_match = _EXPORT_RE.match(path)
    if path not in _GET_SIMPLE and not module_match \
            and not export_match:
        return False
    if not _allowed(handler, user):
        return True
    service = get_service(app)
    prefs = service.prefs(user)
    notice, error = _notice_error(query)
    query = query or {}
    try:
        if path == "/v10/rapport/export.csv":
            data = service.weekly_csv(user)
            handler.send_response(HTTPStatus.OK)
            handler.send_header(
                "Content-Type", "text/csv; charset=utf-8")
            handler.send_header(
                "Content-Disposition",
                'attachment; filename="imperium-os-rapport-'
                'hebdomadaire.csv"')
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("Content-Length", str(len(data)))
            handler._security_headers()
            handler.end_headers()
            handler._write(data)
            return True
        if export_match:
            slug = export_match.group(1)
            data = service.export_csv(user, slug)
            handler.send_response(HTTPStatus.OK)
            handler.send_header(
                "Content-Type", "text/csv; charset=utf-8")
            handler.send_header(
                "Content-Disposition",
                f'attachment; filename="imperium-os-{slug}.csv"')
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("Content-Length", str(len(data)))
            handler._security_headers()
            handler.end_headers()
            handler._write(data)
            return True
        if module_match:
            slug = module_match.group(1)
            if slug not in MODULES:
                return False
            body = views101.module_page(
                user, csrf, prefs, slug,
                service.list_items(
                    user, slug, query=query.get("q", ""),
                    status=query.get("status", ""),
                    category=query.get("category", ""),
                    sort=query.get("sort", "echeance")),
                service.module_stats(user, slug),
                query=query.get("q", ""),
                status=query.get("status", ""),
                category=query.get("category", ""),
                sort=query.get("sort", "echeance"),
                notice=notice, error=error)
            handler.page(user, csrf,
                         f"{MODULES[slug]['title']} — V10", body)
            return True
        pages = {
            "/v10/aujourdhui": lambda: views101.today_page(
                user, csrf, prefs, service.today(user),
                notice=notice, error=error,
                brief=service.morning_brief(user),
                countdowns=service.countdowns(user),
                health=service.health_averages(user),
                focus=service.focus_today(user)),
            "/v10/semaine": lambda: views101.semaine_page(
                user, csrf, prefs, service.week_overview(user)),
            "/v10/modules": lambda: views101.modules_hub(
                user, csrf, prefs, _counts(service, user),
                notice=notice, error=error,
                query=query.get("q", "")),
            "/v10/graphiques": lambda: views101.dashboard_page(
                user, csrf, prefs, service.dashboard(user)),
            "/v10/outils": lambda: views101.tools_page(
                user, csrf, prefs,
                history=service.calculations(user),
                clock=world_clock(),
                system=system_monitor(app.db),
                notice=notice, error=error),
            "/v10/flashcards": lambda: views101.flashcards_page(
                user, csrf, prefs,
                service.flashcards(user, query.get("deck", "")),
                service.flashcards_due_count(user),
                notice=notice, error=error,
                deck=query.get("deck", "")),
            "/v10/calendrier": lambda: views101.calendar_page(
                user, csrf, prefs,
                service.calendar_month(user, query.get("annee"),
                                       query.get("mois"))),
            "/v10/kanban": lambda: views101.kanban_page(
                user, csrf, prefs,
                service.list_items(user, "projets")),
            "/v10/eisenhower": lambda: views101.eisenhower_page(
                user, csrf, prefs, service.eisenhower(user)),
            "/v10/recherche": lambda: views101.search_page(
                user, csrf, prefs, query.get("q", ""),
                service.search_all(user, query.get("q", ""))),
            "/v10/rapport": lambda: views101.report_page(
                user, csrf, prefs, service.weekly_report(user)),
            "/v10/preferences": lambda: views101.prefs_page(
                user, csrf, prefs, notice=notice, error=error),
            "/v10/nouveautes": lambda: views101.nouveautes_page(
                user, csrf, prefs),
            "/v10/mur": lambda: views101.mur_page(
                user, csrf, prefs, service.today(user),
                service.morning_brief(user)),
            "/v10/demarrage": lambda: views101.demarrage_page(
                user, csrf, prefs, service.onboarding(user),
                notice=notice, error=error),
        }
        body = pages[path]()
    except V101Error as exc:
        return _redirect(handler, "/v10/modules", error=str(exc))
    handler.page(user, csrf, "IMPERIUM OS V10", body)
    return True


def _counts(service, user) -> dict:
    """Nombre d'éléments par module pour le compte."""
    rows = service.db.query(
        "SELECT module, COUNT(*) AS n FROM v101_items"
        " WHERE owner_id=? AND deleted_at IS NULL GROUP BY module",
        (user.id,))
    return {row["module"]: row["n"] for row in rows}


def handle_post(app, handler, user, csrf, path, form, files=None) -> bool:
    """Routes POST V10 Édition souveraine (CSRF déjà vérifié)."""
    form = form or {}
    module_match = _MODULE_RE.match(path)
    item_match = _ITEM_RE.match(path)
    card_match = _CARD_RE.match(path)
    import_match = re.match(
        r"^/v10/modules/([a-z0-9-]+)/(import|modeles|archiver)$", path)
    if path not in ("/v10/flashcards", "/v10/outils",
                    "/v10/preferences", "/v10/ajout-rapide",
                    "/v10/demarrage/pack") and not import_match and not module_match \
            and not item_match and not card_match:
        return False
    if not _allowed(handler, user):
        return True
    service = get_service(app)
    ip = handler.ip
    try:
        if module_match:
            slug = module_match.group(1)
            service.create_item(user, slug, form, ip=ip)
            return _redirect(
                handler, f"/v10/modules/{slug}",
                notice="Élément ajouté. Il apparaît dans votre "
                       "page Aujourd'hui si son échéance approche.")
        if path == "/v10/demarrage/pack":
            result = service.starter_pack(user, ip=ip)
            return _redirect(
                handler, "/v10/demarrage",
                notice=f"Pack de démarrage installé : "
                       f"{result['crees']} modèle(s) créé(s) dans "
                       "vos modules vides.")
        if import_match and import_match.group(2) == "archiver":
            slug = import_match.group(1)
            result = service.archive_done(user, slug, ip=ip)
            return _redirect(
                handler, f"/v10/modules/{slug}",
                notice=f"{result['archives']} élément(s) terminé(s) "
                       "archivé(s).")
        if import_match and import_match.group(2) == "modeles":
            slug = import_match.group(1)
            result = service.install_templates(user, slug, ip=ip)
            return _redirect(
                handler, f"/v10/modules/{slug}",
                notice=f"{result['crees']} modèle(s) installé(s), "
                       "sans doublon.")
        if import_match:
            slug = import_match.group(1)
            result = service.import_csv(user, slug,
                                        form.get("csv", ""), ip=ip)
            return _redirect(
                handler, f"/v10/modules/{slug}",
                notice=f"Import terminé : {result['importes']} "
                       f"élément(s) ajouté(s), "
                       f"{result['ignores']} ligne(s) ignorée(s).")
        if path == "/v10/ajout-rapide":
            slug = str(form.get("module") or "courses")
            service.create_item(user, slug, form, ip=ip)
            return _redirect(handler, "/v10/aujourdhui",
                             notice="Ajouté à votre journée.")
        if item_match:
            slug, item_id, action = item_match.groups()
            if action == "dupliquer":
                service.duplicate_item(user, item_id, ip=ip)
                return _redirect(handler, f"/v10/modules/{slug}",
                                 notice="Élément dupliqué.")
            if action == "modifier":
                service.update_item(user, item_id, form, ip=ip)
                return _redirect(handler, f"/v10/modules/{slug}",
                                 notice="Élément modifié.")
            if action == "statut":
                service.set_status(user, item_id,
                                   form.get("status", ""), ip=ip)
                return _redirect(handler, f"/v10/modules/{slug}",
                                 notice="Statut mis à jour.")
            service.delete_item(user, item_id, ip=ip)
            return _redirect(handler, f"/v10/modules/{slug}",
                             notice="Élément supprimé.")
        if path == "/v10/flashcards":
            service.create_flashcard(user, form, ip=ip)
            return _redirect(handler, "/v10/flashcards",
                             notice="Carte créée, due aujourd'hui.")
        if card_match:
            card_id, action = card_match.groups()
            if action == "reviser":
                result = service.review_flashcard(
                    user, card_id, form.get("correct") == "1")
                return _redirect(
                    handler, "/v10/flashcards",
                    notice=f"Boîte {result['box']}/5, prochaine "
                           f"révision le {result['next_review']}.")
            service.delete_flashcard(user, card_id)
            return _redirect(handler, "/v10/flashcards",
                             notice="Carte supprimée.")
        if path == "/v10/preferences":
            service.save_prefs(user, form, ip=ip)
            return _redirect(
                handler, "/v10/preferences",
                notice="Préférences enregistrées sur votre compte.")
        if path == "/v10/outils":
            return _run_tool(app, handler, user, csrf, service, form)
    except V101Error as exc:
        back = "/v10/modules"
        if module_match or item_match:
            slug = (module_match or item_match).group(1)
            back = f"/v10/modules/{slug}"
        elif path.startswith("/v10/flashcards"):
            back = "/v10/flashcards"
        elif path == "/v10/preferences":
            back = "/v10/preferences"
        elif path == "/v10/outils":
            back = "/v10/outils"
        return _redirect(handler, back, error=str(exc))
    return False  # pragma: no cover - table ci-dessus exhaustive


def _run_tool(app, handler, user, csrf, service, form) -> bool:
    """Exécute un outil V10 et rend le résultat en direct."""
    kind = str(form.get("kind") or "")
    prefs = service.prefs(user)
    qr_html = ""
    if kind == "mtbf":
        result, title = calc_mtbf(form), "MTBF / MTTR / disponibilité"
    elif kind == "trs":
        result, title = calc_trs(form), "TRS / OEE"
    elif kind == "electrique":
        result, title = calc_electrique(form), "Électricité"
    elif kind == "conversion":
        result, title = convert_units(form), "Conversion d'unités"
    elif kind == "motdepasse":
        result, title = generate_password(form), \
            "Mot de passe généré (non stocké)"
    elif kind == "sha256":
        result, title = sha256_text(form.get("texte")), \
            "Empreinte SHA-256"
    elif kind == "qr":
        from .qr_webauthn import qr_svg
        texte = str(form.get("texte") or "").strip()[:500]
        if not texte:
            raise V101Error("Texte ou URL à encoder requis.")
        qr_html = qr_svg(texte, size=240)
        result, title = {"Contenu encodé": texte[:120]}, "QR code"
    elif kind == "concentration":
        try:
            duree = max(1, min(600, int(form.get("duree") or 25)))
        except (TypeError, ValueError):
            duree = 25
        sujet = str(form.get("sujet") or "Session de concentration") \
            [:200]
        service.create_item(user, "concentration", {
            "title": sujet, "status": "Terminée",
            "value_num": duree, "due_date": date.today().isoformat(),
            "category": "Code"}, ip=handler.ip)
        return _redirect(
            handler, "/v10/outils",
            notice=f"Session de {duree} min journalisée. "
                   "Beau travail.")
    else:
        raise V101Error("Outil inconnu.")
    if kind not in ("motdepasse", "qr", "sha256"):
        resume = " · ".join(f"{k} {v}" for k, v in
                            list(result.items())[:3])
        service.record_calculation(user, kind, title, resume)
    body = views101.tools_page(
        user, csrf, prefs, result=result, result_title=title,
        history=service.calculations(user), clock=world_clock(),
        system=system_monitor(app.db), qr_html=qr_html)
    handler.page(user, csrf, "Outils V10", body)
    return True
