"""Pages V6.0 d'IMPERIUM OS — favoris, fiches commentées, listes
triables, vues enregistrées, import guidé, corbeille unifiée,
notifications temps réel.

Même contrat que views55 : corps de page HTML retourné en chaîne,
layout par web.py, données fournies par l'appelant, échappement
systématique via esc(), aucune ressource externe, labels associés
(for/id) côté serveur, états vides explicites. Le paramètre csrf est
présent partout pour une signature uniforme, même sans formulaire.
Les liens d'objets sont filtrés par safe_href80 avant d'être cliquables.
"""
from __future__ import annotations

from urllib.parse import urlencode

from .empire60 import (COMMENT_KINDS, FAVORITE_KINDS, KIND_LABELS,
                       LIST_MODULES)
from .hardening80 import safe_href80
from .views import esc, indent_class


def _alerts(notice="", error=""):
    """Alertes erreur/notice avec rôle ARIA adapté."""
    html = ""
    if error:
        html += f'<div class="alert err" role="alert">{esc(error)}</div>'
    if notice:
        html += f'<div class="alert ok" role="status">{esc(notice)}</div>'
    return html


def _csrf(csrf):
    """Champ caché portant le jeton CSRF du formulaire."""
    return f'<input type="hidden" name="csrf" value="{esc(csrf)}">'


def _head(kicker, title, sub, notice="", error=""):
    """En-tête de page : surtitre, titre, sous-titre échappés, puis alertes."""
    return (f'<div class="kicker">{esc(kicker)}</div><h1>{esc(title)}</h1>'
            f'<p class="sub">{esc(sub)}</p>' + _alerts(notice, error))


def _options(values, current=""):
    """Options d'un select, valeur courante marquée selected."""
    return "".join(
        f'<option value="{esc(v)}"{" selected" if v == current else ""}>'
        f'{esc(v)}</option>' for v in values)


def _badge(text):
    """Badge coloré selon le texte du statut ; texte échappé."""
    cls = {"VALIDÉ": "on", "EN COURS": "info", "PROPOSÉ": "warn",
           "À VÉRIFIER": "warn", "ARCHIVÉ": "muted-b", "Actif": "on",
           "Suspendu": "err-b", "Terminée": "on", "À faire": "info",
           "Impériale": "err-b", "Haute": "warn", "Critique": "err-b",
           "En panne": "err-b", "TERMINÉ": "on", "valide": "on",
           "erreur": "err-b",
           "ABANDONNÉ": "muted-b"}.get(text, "muted-b")
    return f'<span class="badge {cls}">{esc(text)}</span>'


def _empty(text):
    """État vide simple, texte échappé."""
    return f'<p class="empty">{esc(text)}</p>'


def _pagination(base_path, paging, params=None):
    """Liens de pagination d'une liste ; paging porte page, pages et total."""
    params = {k: v for k, v in dict(params or {}).items() if v != ""}
    if paging["pages"] <= 1:
        return (f'<p class="muted">{paging["total"]} élément(s).</p>'
                if paging["total"] else "")
    links = []
    for page in range(1, paging["pages"] + 1):
        if page == paging["page"]:
            links.append(f'<strong aria-current="page">{page}</strong>')
        else:
            query = urlencode({**params, "page": page})
            links.append(
                f'<a href="{esc(base_path)}?{esc(query)}" '
                f'aria-label="Page {page}">{page}</a>')
    return ('<nav class="actions" aria-label="Pagination">'
            f'<span class="muted">Page {paging["page"]}/'
            f'{paging["pages"]} — {paging["total"]} élément(s) :</span> '
            + " ".join(links) + "</nav>")


def _fav_form(csrf, kind, ref_id, is_favorite, label=None):
    """Bouton favori (ajouter/retirer) en formulaire POST avec jeton CSRF."""
    text = label or ("Retirer des favoris" if is_favorite
                     else "Ajouter aux favoris")
    return (f'<form method="post" action="/v60/favoris/basculer" '
            f'class="inline">{_csrf(csrf)}'
            f'<input type="hidden" name="kind" value="{esc(kind)}">'
            f'<input type="hidden" name="ref_id" value="{esc(ref_id)}">'
            f'<button type="submit" class="btn ghost small">'
            f'{esc(text)}</button></form>')


def fiche_actions_html(csrf, kind, ref_id, state):
    """Boutons favori + commentaire branchés sur une ancienne fiche
    (décision, archive, personnel, département, objectif…), en
    réutilisant les POST V6 existants. ``state`` vient de
    V60Service.fiche_states ; None (objet invisible) = rien affiché,
    aucune fuite. Le commentaire se publie sur place (retour à la
    fiche via Referer validé côté web60), le fil complet reste sur
    la fiche V6.0."""
    if not state:
        return ""
    comments = state.get("comments", 0)
    label = (f"Commentaires ({comments})" if comments
             else "Commenter")
    return (
        '<div class="fiche-actions">'
        + _fav_form(csrf, kind, ref_id, bool(state.get("favorite")))
        + f'<a class="btn ghost small" '
          f'href="/v60/objets/{esc(kind)}/{int(ref_id)}#discussion">'
          f'{esc(label)}</a>'
        + f'<details class="fiche-commenter"><summary>'
          f'Ajouter un commentaire</summary>'
          f'<form method="post" action="/v60/commentaires">{_csrf(csrf)}'
          f'<input type="hidden" name="kind" value="{esc(kind)}">'
          f'<input type="hidden" name="ref_id" value="{int(ref_id)}">'
          f'<label for="comment-{esc(kind)}-{int(ref_id)}">'
          f'Votre commentaire</label>'
          f'<textarea id="comment-{esc(kind)}-{int(ref_id)}" '
          f'name="body" rows="3" required maxlength="4000"></textarea>'
          f'<button class="btn small" type="submit">Publier</button>'
          f'</form></details></div>')


# --------------------------------------------------------------------- hub
def hub_page(user, csrf, summary, can_import, can_trash, notice="",
             error=""):
    """Corps du Centre V6.0 : cartes favoris, listes, notifications, et
    import/corbeille selon les permissions. Retourne du HTML."""
    cards = [
        ("/v60/favoris", "Vos favoris et épingles",
         f"{summary['favoris']} favori(s), {summary['epingles']} "
         "épinglé(s)"),
        ("/v60/listes/decisions", "Listes triables et vues",
         f"{summary['vues']} vue(s) enregistrée(s)"),
        ("/v60/notifications", "Notifications temps réel",
         f"{summary['non_lues']} non lue(s) — flux SSE, repli "
         "automatique"),
    ]
    if can_import:
        cards.append(("/v60/import", "Import guidé CSV/JSON",
                      "Aperçu, correspondance de colonnes, validation "
                      "ligne par ligne"))
    if can_trash:
        cards.append(("/v60/corbeille", "Corbeille globale unifiée",
                      f"{summary['corbeille']} élément(s) récupérable(s)"))
    body = _head(
        "IMPERIUM OS V6.0 · Profondeur produit", "Centre V6.0",
        "Favoris, commentaires, historique par objet, vues "
        "enregistrées, import guidé, temps réel et corbeille unifiée : "
        "tout est réel, local et vérifié, Votre Majesté.", notice, error)
    body += '<section class="grid">'
    for link, title, sub in cards:
        body += (f'<a class="card link-card" href="{esc(link)}">'
                 f'<h2>{esc(title)}</h2><p class="muted">{esc(sub)}</p></a>')
    body += "</section>"
    body += ('<section class="card"><h2>Listes triables côté serveur</h2>'
             '<p class="muted">Tri, filtres et vues enregistrées sur '
             'les grandes listes de l\'Empire.</p><p class="actions">')
    for module, spec in LIST_MODULES.items():
        body += (f'<a class="btn ghost small" '
                 f'href="/v60/listes/{esc(module)}">'
                 f'{esc(spec["label"])}</a> ')
    body += "</p></section>"
    return body


# ------------------------------------------------------------------ favoris
def favorites_page(user, csrf, items, pages, kind="", q="",
                   notice="", error=""):
    """Corps des favoris et épingles du compte, plus les pages épinglables ; kind/q
    sont les filtres courants. Retourne du HTML."""
    body = _head(
        "V6.0 · Favoris", "Vos favoris et épingles",
        "Vos éléments épinglés d'abord, dans votre ordre. Les titres "
        "sont résolus en direct : un élément supprimé ou devenu "
        "inaccessible est signalé sans resservir son ancien titre.",
        notice, error)
    kind_options = '<option value="">Tous les types</option>' + "".join(
        f'<option value="{esc(k)}"{" selected" if k == kind else ""}>'
        f'{esc(KIND_LABELS[k])}</option>' for k in FAVORITE_KINDS)
    body += (
        f'<form method="get" action="/v60/favoris" class="searchbar">'
        f'<label for="fav-q">Rechercher</label>'
        f'<input id="fav-q" name="q" value="{esc(q)}">'
        f'<label for="fav-kind">Type</label>'
        f'<select id="fav-kind" name="kind">{kind_options}</select>'
        f'<button type="submit" class="btn">Filtrer</button></form>')
    if not items:
        body += _empty("Aucun favori pour le moment. Épinglez une "
                       "décision, un document, un objectif, une tâche "
                       "ou une page ci-dessous et dans les listes.")
    else:
        body += ('<section class="card"><div class="table-wrap"><table>'
                 '<thead><tr><th>Élément</th><th>Type</th><th>État</th>'
                 '<th>Ajouté le</th><th>Actions</th></tr></thead>'
                 '<tbody>')
        for item in items:
            # Lien filtré en plus d'être échappé : esc() seul laisserait
            # passer javascript:/data: si la donnée était forgée.
            lien = safe_href80(item["link"] or "")
            title = (f'<a href="{esc(lien)}">'
                     f'{esc(item["title"])}</a>'
                     if item["available"] and lien
                     else esc(item["title"]))
            pin_label = "Désépingler" if item["pinned"] else "Épingler"
            body += (
                f'<tr><td>{title}'
                + (f'<br><span class="muted">{esc(item["subtitle"])}'
                   '</span>' if item["subtitle"] else "")
                + f'</td><td>{esc(item["kind_label"])}</td>'
                f'<td>{"Épinglé" if item["pinned"] else "Favori"}</td>'
                f'<td>{esc(item["created_at"])}</td><td>'
                f'<form method="post" action="/v60/favoris/epingle" '
                f'class="inline">{_csrf(csrf)}'
                f'<input type="hidden" name="favorite_id" '
                f'value="{item["id"]}">'
                f'<input type="hidden" name="pinned" '
                f'value="{0 if item["pinned"] else 1}">'
                f'<button class="btn ghost small" type="submit">'
                f'{pin_label}</button></form> '
                f'<form method="post" action="/v60/favoris/deplacer" '
                f'class="inline">{_csrf(csrf)}'
                f'<input type="hidden" name="favorite_id" '
                f'value="{item["id"]}">'
                f'<button class="btn ghost small" type="submit" '
                f'name="direction" value="haut" '
                f'aria-label="Monter {esc(item["title"])}">↑</button>'
                f'<button class="btn ghost small" type="submit" '
                f'name="direction" value="bas" '
                f'aria-label="Descendre {esc(item["title"])}">↓</button>'
                f'</form> '
                + _fav_form(csrf, item["kind"], item["ref_id"], True,
                            "Retirer")
                + '</td></tr>')
        body += "</tbody></table></div></section>"
    body += ('<section class="card"><h2>Épingler une page</h2>'
             '<p class="muted">Pages internes connues uniquement.</p>'
             '<div class="table-wrap"><table><tbody>')
    for page in pages:
        body += (
            f'<tr><td><a href="{esc(safe_href80(page["path"] or "") or "#")}">'
            f'{esc(page["label"])}</a></td><td>'
            + _fav_form(csrf, "page", page["path"], page["favorite"])
            + '</td></tr>')
    body += "</tbody></table></div></section>"
    return body


# --------------------------------------------------------------- fiche objet
def _comment_html(user, csrf, comment, kind, ref_id):
    """Un commentaire de fiche, indenté selon sa profondeur, actions selon l'auteur."""
    indent = comment["depth"] * 1.5
    if comment["deleted"]:
        content = ('<p class="muted"><em>Commentaire supprimé'
                   + (f' par {esc(comment["deleted_by"])}'
                      if comment["deleted_by"] else "")
                   + '.</em></p>')
    else:
        content = (f'<p>{esc(comment["body"]).replace(chr(10), "<br>")}'
                   '</p>')
    actions = ""
    if not comment["deleted"]:
        actions += (
            f'<details><summary>Répondre</summary>'
            f'<form method="post" action="/v60/commentaires">'
            f'{_csrf(csrf)}'
            f'<input type="hidden" name="kind" value="{esc(kind)}">'
            f'<input type="hidden" name="ref_id" value="{ref_id}">'
            f'<input type="hidden" name="parent_id" '
            f'value="{comment["id"]}">'
            f'<label for="rep-{comment["id"]}">Votre réponse</label>'
            f'<textarea id="rep-{comment["id"]}" name="body" rows="3" '
            f'required maxlength="4000"></textarea>'
            f'<button class="btn small" type="submit">'
            f'Publier la réponse</button></form></details>')
    if comment["can_delete"]:
        actions += (
            f'<form method="post" action="/v60/commentaires/supprimer" '
            f'class="inline">{_csrf(csrf)}'
            f'<input type="hidden" name="comment_id" '
            f'value="{comment["id"]}">'
            f'<button class="btn ghost small" type="submit">'
            f'Supprimer</button></form>')
    html = (f'<article class="card {indent_class(indent)}">'
            f'<p class="muted"><strong>{esc(comment["author_name"])}'
            f'</strong> · {esc(comment["created_at"])}</p>'
            f'{content}{actions}</article>')
    for reply in comment["replies"]:
        html += _comment_html(user, csrf, reply, kind, ref_id)
    return html


_FIELD_LABELS = {
    "status": "Statut", "decision_date": "Date", "author": "Auteur",
    "category": "Catégorie", "priority": "Priorité",
    "due_at": "Échéance", "project": "Projet", "progress": "Progression",
    "target_date": "Échéance", "created_at": "Créé le",
    "created_by": "Créé par", "updated_at": "Modifié le",
    "updated_by": "Modifié par", "function": "Fonction",
    "rank": "Grade", "director": "Directeur",
    "position": "Position", "description": "Description",
}
_BODY_FIELDS = ("body", "content", "notes", "description")


def object_page(user, csrf, detail, notice="", error=""):
    """Corps de la fiche d'un objet : détails, discussion commentée et historique
    d'activité ; detail porte tout l'objet. Retourne du HTML."""
    kind, ref_id = detail["kind"], detail["id"]
    favorite = detail["favorite"]
    body = _head(
        f'V6.0 · {detail["kind_label"]}', detail["title"],
        "Fiche, discussion et historique d'activité de cet élément.",
        notice, error)
    body += '<p class="actions">'
    body += _fav_form(csrf, kind, ref_id, bool(favorite))
    if favorite:
        body += (
            f'<form method="post" action="/v60/favoris/epingle" '
            f'class="inline">{_csrf(csrf)}'
            f'<input type="hidden" name="favorite_id" '
            f'value="{favorite["id"]}">'
            f'<input type="hidden" name="pinned" '
            f'value="{0 if favorite["pinned"] else 1}">'
            f'<button class="btn ghost small" type="submit">'
            f'{"Désépingler" if favorite["pinned"] else "Épingler"}'
            f'</button></form>')
    body += "</p>"
    fields = detail["fields"]
    body += '<section class="card"><h2>Détails</h2><dl>'
    for key, label in _FIELD_LABELS.items():
        value = fields.get(key)
        if value in (None, ""):
            continue
        rendered = _badge(str(value)) if key == "status" else esc(value)
        body += f'<dt>{esc(label)}</dt><dd>{rendered}</dd>'
    body += "</dl>"
    for key in _BODY_FIELDS:
        if fields.get(key):
            body += (f'<pre class="doc">{esc(fields[key])}</pre>')
            break
    body += "</section>"
    if kind in COMMENT_KINDS:
        body += '<section id="discussion"><h2>Discussion</h2>'
        if detail["comments"]:
            for comment in detail["comments"]:
                body += _comment_html(user, csrf, comment, kind, ref_id)
        else:
            body += _empty("Aucun commentaire pour le moment. "
                           "Ouvrez la discussion, Votre Majesté.")
        body += (
            f'<section class="card"><h3>Ajouter un commentaire</h3>'
            f'<form method="post" action="/v60/commentaires">'
            f'{_csrf(csrf)}'
            f'<input type="hidden" name="kind" value="{esc(kind)}">'
            f'<input type="hidden" name="ref_id" value="{ref_id}">'
            f'<label for="comment-body">Votre commentaire</label>'
            f'<textarea id="comment-body" name="body" rows="4" '
            f'required maxlength="4000"></textarea>'
            f'<button class="btn" type="submit">Publier</button>'
            f'</form></section></section>')
    body += ('<section class="card"><h2>Historique d\'activité</h2>'
             '<p class="muted">Audit, commentaires et dates de '
             'l\'objet, fusionnés. L\'audit ancien est rattaché par le '
             'titre cité : un homonyme peut apparaître, les '
             'événements V6.0 portent un marqueur exact.</p>')
    if detail["history"]:
        body += ('<div class="table-wrap"><table><thead><tr>'
                 '<th>Date (UTC)</th><th>Source</th><th>Acteur</th>'
                 '<th>Événement</th></tr></thead><tbody>')
        for entry in detail["history"]:
            label = entry["label"]
            if entry["detail"] and entry["source"] != "audit":
                label += f' — {entry["detail"]}'
            elif entry["detail"]:
                label = entry["detail"]
            body += (f'<tr><td>{esc(entry["at"])}</td>'
                     f'<td>{esc(entry["source"])}</td>'
                     f'<td>{esc(entry["actor"] or "—")}</td>'
                     f'<td>{esc(label)}</td></tr>')
        body += "</tbody></table></div>"
    else:
        body += _empty("Aucune activité enregistrée pour cet élément.")
    body += "</section>"
    return body


# -------------------------------------------------------------------- listes
def list_page(user, csrf, listing, saved_views, notice="", error=""):
    """Corps d'une liste triable côté serveur : tri, filtre, pagination et vues
    enregistrées ; listing porte la page de résultats. Retourne du HTML."""
    module = listing["module"]
    params = listing["params"]
    base = f"/v60/listes/{module}"
    body = _head(
        "V6.0 · Listes triables", listing["label"],
        "Tri, filtre et pagination côté serveur. Enregistrez ce "
        "filtre comme vue nommée pour le réappliquer en un clic.",
        notice, error)
    body += '<p class="actions">'
    for other, spec in LIST_MODULES.items():
        cls = "btn small" if other == module else "btn ghost small"
        body += (f'<a class="{cls}" href="/v60/listes/{esc(other)}">'
                 f'{esc(spec["label"])}</a> ')
    body += "</p>"
    if saved_views:
        body += '<p class="actions"><span class="muted">Vos vues :</span> '
        for view in saved_views:
            query = urlencode({k: v for k, v in view["params"].items()
                               if v})
            body += (f'<a class="btn ghost small" '
                     f'href="{esc(base)}?{esc(query)}">'
                     f'{esc(view["name"])}</a> ')
        body += (f'<a class="btn ghost small" href="/v60/vues">'
                 f'Gérer les vues</a></p>')
    body += (
        f'<form method="get" action="{esc(base)}" class="searchbar">'
        f'<label for="liste-q">Rechercher</label>'
        f'<input id="liste-q" name="q" value="{esc(params["q"])}">'
        f'<label for="liste-statut">Statut</label>'
        f'<select id="liste-statut" name="statut">'
        f'<option value="">Tous</option>'
        f'{_options(listing["statuses"], params["statut"])}</select>'
        f'<input type="hidden" name="tri" value="{esc(params["tri"])}">'
        f'<input type="hidden" name="sens" value="{esc(params["sens"])}">'
        f'<button type="submit" class="btn">Filtrer</button></form>')
    # Enregistrement de la vue courante.
    body += (
        f'<form method="post" action="/v60/vues" class="searchbar">'
        f'{_csrf(csrf)}'
        f'<input type="hidden" name="module" value="{esc(module)}">'
        f'<input type="hidden" name="q" value="{esc(params["q"])}">'
        f'<input type="hidden" name="statut" '
        f'value="{esc(params["statut"])}">'
        f'<input type="hidden" name="tri" value="{esc(params["tri"])}">'
        f'<input type="hidden" name="sens" value="{esc(params["sens"])}">'
        f'<label for="vue-nom">Nom de la vue</label>'
        f'<input id="vue-nom" name="name" required maxlength="80" '
        f'placeholder="Ex. : En cours, par échéance">'
        f'<button type="submit" class="btn ghost">'
        f'Enregistrer cette vue</button></form>')
    if not listing["items"]:
        body += _empty("Aucun élément ne correspond à ce filtre.")
        return body
    headers = ""
    for key, label in listing["columns"]:
        if params["tri"] == key:
            next_sens = "desc" if params["sens"] == "asc" else "asc"
            arrow = " ↑" if params["sens"] == "asc" else " ↓"
            aria = ' aria-sort="ascending"' if params["sens"] == "asc" \
                else ' aria-sort="descending"'
        else:
            next_sens, arrow, aria = "asc", "", ""
        query = urlencode({"q": params["q"], "statut": params["statut"],
                           "tri": key, "sens": next_sens})
        headers += (f'<th{aria}><a href="{esc(base)}?{esc(query)}">'
                    f'{esc(label)}{arrow}</a></th>')
    headers += "<th>Favori</th>"
    body += (f'<section class="card"><div class="table-wrap"><table>'
             f'<thead><tr>{headers}</tr></thead><tbody>')
    for item in listing["items"]:
        cells = ""
        lien = safe_href80(item.get("link") or "")
        for index, (key, _label) in enumerate(listing["columns"]):
            value = item.get(key)
            text = "" if value is None else str(value)
            if key == "status" and text:
                cells += f"<td>{_badge(text)}</td>"
            elif index == 0 and lien:
                cells += (f'<td><a href="{esc(lien)}">'
                          f'{esc(text)}</a></td>')
            else:
                cells += f"<td>{esc(text)}</td>"
        if item.get("favorite_kind"):
            cells += ("<td>" + _fav_form(
                csrf, item["favorite_kind"], item["id"],
                item["is_favorite"],
                "Retirer" if item["is_favorite"] else "Favori")
                + "</td>")
        else:
            cells += "<td></td>"
        body += f"<tr>{cells}</tr>"
    body += "</tbody></table></div>"
    body += _pagination(base, listing,
                        {"q": params["q"], "statut": params["statut"],
                         "tri": params["tri"], "sens": params["sens"]})
    body += "</section>"
    return body


def saved_views_page(user, csrf, views, notice="", error=""):
    """Corps de gestion des vues enregistrées du compte. Retourne du HTML."""
    body = _head(
        "V6.0 · Vues enregistrées", "Vos vues et filtres persistants",
        "Chaque vue réapplique son filtre, son tri et son sens sur la "
        "liste concernée. Elles sont personnelles à votre compte.",
        notice, error)
    if not views:
        body += _empty("Aucune vue enregistrée. Ouvrez une liste, "
                       "réglez le filtre, puis « Enregistrer cette "
                       "vue ».")
        return body
    body += ('<section class="card"><div class="table-wrap"><table>'
             '<thead><tr><th>Vue</th><th>Liste</th><th>Filtre</th>'
             '<th>Mise à jour</th><th>Actions</th></tr></thead><tbody>')
    for view in views:
        query = urlencode({k: v for k, v in view["params"].items() if v})
        filtre = ", ".join(
            f"{k}={v}" for k, v in view["params"].items() if v) \
            or "sans filtre"
        body += (
            f'<tr><td><a href="/v60/listes/{esc(view["module"])}'
            f'?{esc(query)}">{esc(view["name"])}</a></td>'
            f'<td>{esc(view["module_label"])}</td>'
            f'<td>{esc(filtre)}</td><td>{esc(view["updated_at"])}</td>'
            f'<td><form method="post" action="/v60/vues/supprimer" '
            f'class="inline">{_csrf(csrf)}'
            f'<input type="hidden" name="view_id" value="{view["id"]}">'
            f'<button class="btn ghost small" type="submit">'
            f'Supprimer</button></form></td></tr>')
    body += "</tbody></table></div></section>"
    return body


# -------------------------------------------------------------------- import
def import_page(user, csrf, targets, sessions, notice="", error=""):
    """Corps de l'import guidé : cibles d'import et sessions récentes. Retourne du
    HTML."""
    body = _head(
        "V6.0 · Import guidé", "Import CSV / JSON avec aperçu",
        "Déposez vos données, vérifiez la correspondance de colonnes "
        "et le rapport ligne par ligne : rien n'est écrit dans les "
        "registres avant votre confirmation explicite.", notice, error)
    if not targets:
        body += _empty("Votre rôle ne permet d'importer dans aucun "
                       "registre (permissions d'écriture requises).")
    else:
        target_options = "".join(
            f'<option value="{esc(t["key"])}">{esc(t["label"])}</option>'
            for t in targets)
        body += (
            f'<section class="card"><h2>Nouvel import</h2>'
            f'<form method="post" action="/v60/import/apercu" '
            f'enctype="multipart/form-data">{_csrf(csrf)}'
            f'<label for="import-cible">Registre cible</label>'
            f'<select id="import-cible" name="target">'
            f'{target_options}</select>'
            f'<label for="import-format">Format</label>'
            f'<select id="import-format" name="format">'
            f'<option value="csv">CSV (en-tête requis, ; ou ,)</option>'
            f'<option value="json">JSON (liste d\'objets)</option>'
            f'</select>'
            f'<label for="import-fichier">Fichier</label>'
            f'<input id="import-fichier" type="file" name="upload" '
            f'accept=".csv,.json,.txt">'
            f'<label for="import-payload">Ou collez le contenu</label>'
            f'<textarea id="import-payload" name="payload" rows="8" '
            f'placeholder="titre;date;statut&#10;Exemple;2026-12-13;'
            f'PROPOSÉ"></textarea>'
            f'<button class="btn" type="submit">'
            f'Analyser et prévisualiser</button></form>'
            f'<p class="muted">Maximum 500 lignes et 2 Mio par import. '
            f'L\'aperçu est conservé 24 h côté serveur, le temps de '
            f'la correspondance ; les registres ne bougent pas avant '
            f'confirmation.</p></section>')
        for target in targets:
            champs = ", ".join(
                label + (" *" if required else "")
                for _key, label, required in target["fields"])
            body += (f'<section class="card"><h2>{esc(target["label"])}'
                     f'</h2><p class="muted">Champs : {esc(champs)} '
                     f'(* obligatoire). Les colonnes sont rapprochées '
                     f'automatiquement (accents et casse ignorés), '
                     f'puis ajustables dans l\'aperçu.</p></section>')
    if sessions:
        body += ('<section class="card"><h2>Vos imports récents</h2>'
                 '<div class="table-wrap"><table><thead><tr>'
                 '<th>Date</th><th>Cible</th><th>Format</th><th>État</th>'
                 '<th>Résultat</th><th></th></tr></thead><tbody>')
        for session in sessions:
            result = session["result"] or {}
            resume = (f"{result.get('imported', 0)} importée(s), "
                      f"{result.get('ignored', 0)} ignorée(s)"
                      if result else "—")
            link = (f'<a href="/v60/import/{session["id"]}">'
                    f'Reprendre l\'aperçu</a>'
                    if session["status"] == "apercu" else "")
            body += (f'<tr><td>{esc(session["created_at"])}</td>'
                     f'<td>{esc(session["target_label"])}</td>'
                     f'<td>{esc(session["format"].upper())}</td>'
                     f'<td>{esc(session["status"])}</td>'
                     f'<td>{esc(resume)}</td><td>{link}</td></tr>')
        body += "</tbody></table></div></section>"
    return body


def import_preview_page(user, csrf, preview, notice="", error=""):
    """Corps de l'aperçu d'import : correspondance de colonnes et validation ligne par
    ligne avant confirmation. Retourne du HTML."""
    report = preview["report"]
    body = _head(
        "V6.0 · Aperçu d'import",
        f"Aperçu — {preview['target_label']}",
        f"{report['total']} ligne(s) : {report['valid']} valide(s), "
        f"{report['invalid']} en erreur, {report['warnings']} "
        "avertissement(s). Aucune écriture n'a encore eu lieu.",
        notice, error)
    if preview["status"] != "apercu":
        result = preview["result"] or {}
        body += _empty(
            f"Cet import est {preview['status']}"
            + (f" : {result.get('imported', 0)} ligne(s) importée(s), "
               f"{result.get('ignored', 0)} ignorée(s)."
               if result else "."))
        body += ('<p><a class="btn ghost" href="/v60/import">'
                 'Retour à l\'import</a></p>')
        return body
    # Correspondance de colonnes.
    body += (f'<section class="card"><h2>Correspondance de colonnes</h2>'
             f'<form method="post" '
             f'action="/v60/import/{preview["id"]}/correspondance">'
             f'{_csrf(csrf)}<div class="table-wrap"><table><thead><tr>'
             f'<th>Champ du registre</th><th>Colonne du fichier</th>'
             f'</tr></thead><tbody>')
    for field, label, required in preview["fields"]:
        current = preview["mapping"].get(field, "")
        options = '<option value="">— ignorer —</option>' + "".join(
            f'<option value="{esc(c)}"'
            f'{" selected" if c == current else ""}>{esc(c)}</option>'
            for c in preview["columns"])
        body += (f'<tr><td><label for="map-{esc(field)}">'
                 f'{esc(label)}{" *" if required else ""}</label></td>'
                 f'<td><select id="map-{esc(field)}" '
                 f'name="map_{esc(field)}">{options}</select></td></tr>')
    body += ('</tbody></table></div>'
             '<button class="btn" type="submit">'
             'Revalider avec cette correspondance</button></form>'
             '</section>')
    # Rapport ligne par ligne.
    body += ('<section class="card"><h2>Rapport ligne par ligne</h2>'
             '<div class="table-wrap"><table><thead><tr><th>Ligne</th>'
             '<th>État</th><th>Valeurs retenues</th><th>Erreurs et '
             'avertissements</th></tr></thead><tbody>')
    for line in report["lines"][:100]:
        values = ", ".join(
            f"{k}={v}" for k, v in line["normalized"].items()
            if v not in ("", None))
        problems = line["errors"] + line["warnings"]
        body += (
            f'<tr><td>{line["line"]}</td>'
            f'<td>{_badge("valide" if line["ok"] else "erreur")}</td>'
            f'<td>{esc(values)}</td>'
            f'<td>{esc(" ".join(problems)) if problems else "—"}</td>'
            f'</tr>')
    body += "</tbody></table></div>"
    if report["total"] > 100:
        body += (f'<p class="muted">Affichage des 100 premières lignes '
                 f'sur {report["total"]} ; la validation couvre tout '
                 f'le fichier.</p>')
    body += "</section>"
    # Confirmation / annulation.
    body += (
        f'<section class="card"><h2>Confirmation</h2>'
        f'<form method="post" action="/v60/import/{preview["id"]}/'
        f'confirmer">{_csrf(csrf)}'
        f'<label for="import-mode">Mode</label>'
        f'<select id="import-mode" name="mode">'
        f'<option value="valides">Importer les lignes valides, '
        f'ignorer les erreurs</option>'
        f'<option value="tout">Tout ou rien : refuser si une ligne '
        f'est en erreur</option></select>'
        f'<button class="btn" type="submit">'
        f'Confirmer l\'import ({report["valid"]} ligne(s))</button>'
        f'</form>'
        f'<form method="post" action="/v60/import/{preview["id"]}/'
        f'annuler" class="inline">{_csrf(csrf)}'
        f'<button class="btn ghost" type="submit">'
        f'Annuler sans rien écrire</button></form></section>')
    return body


# ----------------------------------------------------------------- corbeille
def trash_page(user, csrf, trash, notice="", error=""):
    """Corps de la corbeille globale unifiée : éléments restaurables, filtrables et
    triables. Retourne du HTML."""
    body = _head(
        "V6.0 · Corbeille unifiée", "Corbeille globale",
        "Tous les éléments supprimés récupérables, quelle que soit "
        "leur origine : corbeille existante et suppressions douces "
        "orphelines. Restauration en un clic, auditée.",
        notice, error)
    kind_options = '<option value="">Tous les types</option>' + "".join(
        f'<option value="{esc(k)}"'
        f'{" selected" if k == trash["kind"] else ""}>{esc(label)}'
        f'</option>' for k, label in trash["kinds"])
    body += (
        f'<form method="get" action="/v60/corbeille" class="searchbar">'
        f'<label for="trash-q">Rechercher</label>'
        f'<input id="trash-q" name="q" value="{esc(trash["q"])}">'
        f'<label for="trash-kind">Type</label>'
        f'<select id="trash-kind" name="kind">{kind_options}</select>'
        f'<label for="trash-tri">Trier par</label>'
        f'<select id="trash-tri" name="tri">'
        + "".join(
            f'<option value="{esc(v)}"'
            f'{" selected" if trash["sort"] == v else ""}>{esc(l)}'
            f'</option>'
            for v, l in (("date", "Date de suppression"),
                         ("titre", "Titre"), ("type", "Type")))
        + f'</select>'
        f'<label for="trash-sens">Sens</label>'
        f'<select id="trash-sens" name="sens">'
        f'<option value="desc"'
        f'{" selected" if trash["direction"] == "desc" else ""}>'
        f'Décroissant</option>'
        f'<option value="asc"'
        f'{" selected" if trash["direction"] == "asc" else ""}>'
        f'Croissant</option></select>'
        f'<button type="submit" class="btn">Filtrer</button></form>')
    total_all = trash.get("total_all", trash["total"])
    if total_all:
        body += (
            '<section class="card danger-zone"><h2>Purge définitive'
            '</h2><p class="muted">Supprime définitivement les '
            f'{total_all} élément(s) de la corbeille (toutes '
            'origines, filtre ignoré), leurs versions, leurs '
            'commentaires et les copies de corbeille (payloads, '
            'y compris restaurés). Irréversible. Double validation : '
            'tapez '
            'PURGER et cochez la case ; le serveur revérifie aussi '
            'que l\'effectif n\'a pas changé depuis cet affichage.'
            '</p>'
            f'<form method="post" action="/v60/corbeille/purger" '
            f'data-confirm="Purger définitivement {total_all} '
            f'élément(s) de la corbeille ? Cette suppression est '
            f'irréversible, Votre Majesté.">{_csrf(csrf)}'
            f'<input type="hidden" name="expected_count" '
            f'value="{total_all}">'
            '<label for="purge-confirmation">Tapez PURGER pour '
            'confirmer</label>'
            '<input id="purge-confirmation" name="confirmation" '
            'required autocomplete="off" '
            'placeholder="PURGER">'
            '<label class="switch"><input type="checkbox" '
            'name="acknowledged" value="1" required> Je reconnais '
            'que cette purge est définitive et irréversible.'
            '</label>'
            '<button class="btn danger-solid" type="submit">'
            'Purger la corbeille</button></form></section>')
    if not trash["items"]:
        body += _empty("La corbeille est vide : tout est en ordre, "
                       "Votre Majesté." if not total_all else
                       "Aucun élément pour ce filtre ; la purge "
                       "ci-dessus concerne toute la corbeille.")
        return body
    body += ('<section class="card"><div class="table-wrap"><table>'
             '<thead><tr><th>Élément</th><th>Type</th><th>Supprimé le'
             '</th><th>Par</th><th>Origine</th><th></th></tr></thead>'
             '<tbody>')
    for item in trash["items"]:
        origin = "Corbeille" if item["source"] == "corbeille" \
            else "Suppression douce"
        body += (
            f'<tr><td>{esc(item["title"])}</td>'
            f'<td>{esc(item["kind_label"])}</td>'
            f'<td>{esc(item["deleted_at"])}</td>'
            f'<td>{esc(item["deleted_by"] or "—")}</td>'
            f'<td>{esc(origin)}</td><td>'
            f'<form method="post" action="/v60/corbeille/restaurer" '
            f'class="inline">{_csrf(csrf)}'
            f'<input type="hidden" name="source" '
            f'value="{esc(item["source"])}">'
            f'<input type="hidden" name="trash_id" '
            f'value="{esc(item["trash_id"] or "")}">'
            f'<input type="hidden" name="kind" value="{esc(item["kind"])}">'
            f'<input type="hidden" name="ref_id" value="{item["ref_id"]}">'
            f'<button class="btn ghost small" type="submit">'
            f'Restaurer</button></form></td></tr>')
    body += "</tbody></table></div>"
    body += _pagination("/v60/corbeille", trash,
                        {"q": trash["q"], "kind": trash["kind"],
                         "tri": trash["sort"],
                         "sens": trash["direction"]})
    body += "</section>"
    return body


# -------------------------------------------------------------- notifications
def notifications_page(user, csrf, state, notice="", error=""):
    """Corps des notifications temps réel : état du flux et dernières notifications.
    Retourne du HTML."""
    body = _head(
        "V6.0 · Temps réel", "Notifications en direct",
        "Flux SSE authentifié (/events/stream) : les nouvelles "
        "notifications arrivent sans recharger. Si le flux tombe, la "
        "page bascule seule sur le polling JSON, et le polling "
        "existant de la salle de contrôle reste inchangé.",
        notice, error)
    body += (
        '<section class="card"><p>État du flux : '
        '<strong id="sse-etat">connexion…</strong> · '
        f'Non lues : <strong id="sse-nonlues">{state["unread"]}'
        '</strong></p>'
        '<p class="muted">Limites honnêtes : le flux se reconnecte '
        'automatiquement (curseur Last-Event-ID), une connexion par '
        'onglet, battement de cœur toutes les 15 s, fermeture propre '
        'au bout d\'environ une minute puis reconnexion du '
        'navigateur. Aucune notification n\'est perdue : elles '
        'restent en base et dans la page Notifications.</p>'
        '<ul id="sse-liste" aria-live="polite"></ul></section>')
    body += f"""
<script nonce="__IMPERIUM_CSP_NONCE__">
(function(){{
  var etat=document.getElementById('sse-etat');
  var compteur=document.getElementById('sse-nonlues');
  var liste=document.getElementById('sse-liste');
  var curseur={int(state["last_id"])};
  function afficher(n){{
    var li=document.createElement('li');
    li.textContent=n.title+(n.body?' — '+n.body:'');
    liste.insertBefore(li,liste.firstChild);
  }}
  function polling(){{
    etat.textContent='polling de repli (15 s)';
    fetch('/v60/notifications.json?since='+curseur)
      .then(function(r){{return r.json();}})
      .then(function(d){{
        curseur=d.last_id;compteur.textContent=d.unread;
        d.items.forEach(afficher);
      }}).catch(function(){{}});
  }}
  if(window.EventSource){{
    var source=new EventSource('/events/stream?since='+curseur);
    source.addEventListener('pret',function(e){{
      var d=JSON.parse(e.data);curseur=d.last_id;
      compteur.textContent=d.unread;etat.textContent='flux SSE actif';
    }});
    source.addEventListener('notification',function(e){{
      var d=JSON.parse(e.data);curseur=d.id;
      afficher(d);
      compteur.textContent=parseInt(compteur.textContent||'0',10)+1;
    }});
    source.onerror=function(){{
      etat.textContent='flux interrompu, reconnexion…';
      setTimeout(function(){{
        if(source.readyState===EventSource.CLOSED){{
          polling();setInterval(polling,15000);
        }}
      }},5000);
    }};
  }}else{{
    polling();setInterval(polling,15000);
  }}
}})();
</script>"""
    return body
