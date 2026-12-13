"""Pages V5.5 d'IMPERIUM OS — messagerie, fichiers, documents riches,
disposition, thèmes, règles visuelles, rapports, transfert, activité,
aide, file des Gardiens.

Même contrat que views50 : corps de page HTML retourné en chaîne,
layout par web.py, données fournies par l'appelant, échappement
systématique via esc(), aucune ressource externe. Le paramètre csrf
est présent partout pour une signature uniforme, même sans formulaire.
Tous les champs de formulaire ont un label associé (for/id) côté
serveur, les listes sont paginées, les états vides sont explicites.
Seule exception à l'échappement : document['html'], rendu Markdown
déjà échappé en amont (voir document_detail_page).
"""
from __future__ import annotations

from urllib.parse import quote, urlencode

from .empire30 import GUARDIANS
from .empire55 import (EXPORT_MODULES, FILE_TYPES, PRIORITIES, RULE_ACTIONS,
                       RULE_FIELDS, RULE_OPS, VISIBILITIES, WIDGETS,
                       contrast_ratio, svg_bar_chart, svg_line_chart)
from .views import esc, pct_class, theme_style_element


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
    cls = {"non lu": "warn", "lu": "muted-b", "privé": "muted-b",
           "partagé": "info", "Active": "on", "Inactive": "muted-b",
           "En file": "info", "Prête": "warn", "En cours": "info",
           "Terminée": "on", "Échouée": "err-b", "Annulée": "muted-b",
           "Impériale": "err-b", "Haute": "warn"}.get(text, "muted-b")
    return f'<span class="badge {cls}">{esc(text)}</span>'


def _pagination(base_path, paging, params=None):
    """Liens de pagination d'une liste ; paging porte page, pages et total."""
    if paging["pages"] <= 1:
        return (f'<p class="muted">{paging["total"]} élément(s).</p>'
                if paging["total"] else "")
    params = dict(params or {})
    links = []
    for page in range(1, paging["pages"] + 1):
        if page == paging["page"]:
            links.append(f'<strong aria-current="page">{page}</strong>')
        else:
            query = urlencode({**params, "page": page})
            links.append(f'<a href="{esc(base_path)}?{esc(query)}">{page}</a>')
    return (f'<nav class="actions" aria-label="Pagination">'
            f'<span class="muted">Page {paging["page"]}/{paging["pages"]}'
            f' — {paging["total"]} élément(s) :</span> '
            + " ".join(links) + "</nav>")


def _empty(text):
    """État vide simple, texte échappé."""
    return f'<p class="empty">{esc(text)}</p>'


def _human_size(size):
    """Taille lisible en octets, Kio ou Mio, virgule française."""
    size = int(size or 0)
    if size < 1024:
        return f"{size} o"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} Kio".replace(".", ",")
    return f"{size / (1024 * 1024):.2f} Mio".replace(".", ",")


# --------------------------------------------------------------------- hub
def hub_page(user, csrf, summary, layout, theme, theme_css, notice="",
             error=""):
    """Corps du Centre V5.5 : widgets visibles du compte, thème courant et compteurs
    (summary). Retourne du HTML."""
    cards = {
        "messages": ("/v55/messages", "Messagerie interne",
                     f"{summary['unread']} message(s) non lu(s)"),
        "fichiers": ("/v55/files", "Fichiers gérés",
                     f"{summary['files']} fichier(s), "
                     f"{_human_size(summary['files_bytes'])} utilisés"),
        "documents": ("/v55/documents", "Documents riches",
                      f"{summary['documents']} document(s) à vous"),
        "objectifs": ("/goals", "Objectifs impériaux",
                      "Progression calculée depuis les étapes"),
        "maintenance": ("/maintenance", "Maintenance",
                        "Équipements, interventions, préventif"),
        "calendrier": ("/calendar", "Calendrier impérial",
                       "Événements et export iCalendar"),
        "statistiques": ("/v55/reports", "Rapports et graphiques",
                         "PDF réel et courbes SVG de votre base"),
        "activite": ("/v55/activity", "Journal d'activité",
                     "Audit filtrable, paginé"),
        "gardiens": ("/v55/guardians-queue", "File des Gardiens",
                     f"{summary['queue_pending']} mission(s) en attente"),
        "aide": ("/v55/help", "Centre d'aide",
                 f"{summary['favorites']} favori(s)"),
    }
    body = _head("IMPERIUM OS V5.5 · Sans relâche", "Centre V5.5",
                 "Messagerie, fichiers, documents riches, disposition et "
                 "thème à votre main, règles visuelles, rapports PDF : "
                 "tout est réel, local et vérifié.", notice, error)
    body += (theme_style_element(theme_css, "body .v55-theme-hub")
             + f'<section class="card v55-theme-hub">'
             f'<h2>Votre thème : {esc(theme["name"])}</h2>'
             f'<p>Contraste texte/fond : {esc(theme["contrast"])} '
             f'(minimum 4,5 en AA, 7 en option stricte AAA). '
             f'<a href="/v55/theme">Personnaliser</a> · '
             f'<a href="/v55/dashboard">Disposition des widgets</a> · '
             f'<a href="/v55/rules">Règles visuelles '
             f'({summary["rules_active"]} active(s))</a> · '
             f'<a href="/v55/transfer">Import / export</a></p></section>')
    visible = [w for w in layout if w["visible"]]
    if not visible:
        body += _empty("Tous vos widgets sont masqués. Réactivez-en depuis "
                       "la disposition du tableau de bord.")
    body += '<div class="grid">'
    for widget in visible:
        path, title, desc = cards[widget["id"]]
        body += (f'<a class="card link-card" href="{path}">'
                 f'<h2>{esc(title)}</h2>'
                 f'<p class="muted">{esc(desc)}</p></a>')
    body += "</div>"
    return body


# -------------------------------------------------------------- messagerie
def messages_page(user, csrf, listing, recipients, notice="", error="",
                  prefill=None):
    """Corps de la messagerie interne : boîte reçue/envoyée paginée et formulaire
    d'envoi ; prefill pré-remplit une réponse. Retourne du HTML."""
    prefill = prefill or {}
    box = listing["box"]
    body = _head("V5.5 · Messagerie", "Messagerie interne",
                 "Entre comptes d'IMPERIUM OS uniquement. Seuls "
                 "l'expéditeur et le destinataire voient un message ; "
                 "l'audit ne consigne jamais le contenu.", notice, error)
    body += ('<p class="actions">'
             f'<a class="btn ghost small" href="/v55/messages?box=recu">'
             f'Reçus ({listing["unread"]} non lu(s))</a> '
             f'<a class="btn ghost small" href="/v55/messages?box=envoye">'
             f'Envoyés</a></p>')
    if recipients:
        options = "".join(
            f'<option value="{r["id"]}"'
            f'{" selected" if str(r["id"]) == str(prefill.get("recipient_id", "")) else ""}>'
            f'{esc(r["display_name"])} ({esc(r["username"])}, '
            f'{esc(r["role"])})</option>' for r in recipients)
        body += f'''<section class="card"><h2>Nouveau message</h2>
        <form method="post" action="/v55/messages">{_csrf(csrf)}
        <input type="hidden" name="reply_to_id" value="{esc(prefill.get('reply_to_id', ''))}">
        <label for="msg-recipient">Destinataire</label>
        <select id="msg-recipient" name="recipient_id" required>{options}</select>
        <label for="msg-subject">Objet</label>
        <input id="msg-subject" name="subject" required maxlength="200"
               value="{esc(prefill.get('subject', ''))}" autocomplete="off">
        <label for="msg-body">Message</label>
        <textarea id="msg-body" name="body" rows="5" maxlength="10000"></textarea>
        <button class="btn" type="submit">Envoyer</button></form></section>'''
    else:
        body += _empty("Aucun autre compte actif : créez un compte depuis "
                       "Comptes pour pouvoir écrire à quelqu'un.")
    if not listing["items"]:
        body += _empty("Aucun message reçu pour le moment."
                       if box == "recu" else
                       "Vous n'avez encore envoyé aucun message.")
    else:
        body += '<section class="card"><div class="table-wrap"><table>'
        body += ("<thead><tr><th>Objet</th><th>"
                 + ("De" if box == "recu" else "À")
                 + "</th><th>Date</th><th>État</th><th></th></tr></thead>"
                 "<tbody>")
        for message in listing["items"]:
            who = (message["sender_name"] if box == "recu"
                   else message["recipient_name"])
            state = _badge("lu" if message["read_at"] else "non lu")
            body += (
                f'<tr><td><a href="/v55/messages/{message["id"]}">'
                f'{esc(message["subject"])}</a></td>'
                f'<td>{esc(who)}</td>'
                f'<td>{esc(message["created_at"][:16].replace("T", " "))}</td>'
                f'<td>{state}</td>'
                f'<td><form method="post" action="/v55/messages/delete"'
                f' class="inline">{_csrf(csrf)}'
                f'<input type="hidden" name="message_id"'
                f' value="{message["id"]}">'
                f'<button class="btn ghost small" type="submit">'
                f'Retirer de ma boîte</button></form></td></tr>')
        body += "</tbody></table></div>"
        body += _pagination("/v55/messages", listing, {"box": box})
        body += "</section>"
    return body


def message_detail_page(user, csrf, message, notice="", error=""):
    """Corps d'un message interne, avec lien de réponse si le lecteur est le
    destinataire. Retourne du HTML."""
    body = _head("V5.5 · Messagerie", message["subject"],
                 f"De {message['sender_name']} à "
                 f"{message['recipient_name']} — "
                 f"{message['created_at'][:16].replace('T', ' ')}",
                 notice, error)
    body += ('<section class="card"><p>'
             + esc(message["body"]).replace("\n", "<br>") + "</p>")
    if message["recipient_id"] == user.id:
        subject = message["subject"]
        if not subject.lower().startswith("re :"):
            subject = "Re : " + subject
        # quote() et pas seulement esc() : dans une URL, un objet
        # contenant & ou # casserait les paramètres (objet tronqué,
        # voire paramètre injecté). esc() protège l'attribut HTML,
        # quote() protège la structure de l'URL.
        body += (f'<p class="actions"><a class="btn ghost small" '
                 f'href="/v55/messages?reply_to={message["id"]}'
                 f'&amp;recipient_id={message["sender_id"]}'
                 f'&amp;subject={esc(quote(subject, safe=""))}">'
                 f'Répondre</a></p>')
    body += ('<p class="actions"><a class="btn ghost small" '
             'href="/v55/messages">Retour à la boîte</a></p></section>')
    return body


# ---------------------------------------------------------------- fichiers
def files_page(user, csrf, listing, notice="", error=""):
    """Corps des fichiers gérés : quota, liste paginée et envoi ; listing porte
    fichiers et quota. Retourne du HTML."""
    quota = listing["quota"]
    # Borné des deux côtés : aria-valuenow ne doit jamais être négatif.
    percent = max(0, min(100, quota["percent"]))
    body = _head("V5.5 · Fichiers", "Fichiers gérés",
                 "Contenu borné en base, empreinte SHA-256, types "
                 "vérifiés. Privé = vous seul ; partagé = téléchargeable "
                 "par les autres comptes.", notice, error)
    body += f'''<section class="card"><h2>Votre quota</h2>
    <p>{_human_size(quota['used_bytes'])} / {_human_size(quota['quota_bytes'])}
    — {quota['files']} / {quota['max_files']} fichier(s)</p>
    <div class="progress" role="progressbar" aria-valuenow="{percent}"
         aria-valuemin="0" aria-valuemax="100"
         aria-label="Quota utilisé {percent} %">
    <span class="{pct_class(percent)}"></span></div></section>
    <section class="card"><h2>Déposer un fichier</h2>
    <form method="post" action="/v55/files" enctype="multipart/form-data">
    {_csrf(csrf)}
    <label for="file-upload">Fichier (5 Mio max : {esc(', '.join(sorted(FILE_TYPES)))})</label>
    <input id="file-upload" type="file" name="upload" required>
    <label for="file-visibility">Visibilité</label>
    <select id="file-visibility" name="visibility">{_options(VISIBILITIES)}</select>
    <label for="file-passphrase">Phrase secrète (optionnel : chiffre le
    fichier au repos, privé uniquement)</label>
    <input id="file-passphrase" type="password" name="passphrase"
           autocomplete="new-password" maxlength="256">
    <button class="btn" type="submit">Déposer</button></form>
    <p class="muted">Chiffrement optionnel : phrase perdue = fichier
    perdu, aucune clé de secours. Le nom, le type et la taille restent
    visibles ; seul le contenu est chiffré. Construction maison
    prudente (pas AES-GCM, absent de la bibliothèque standard), sans
    audit externe : elle protège la base volée, pas un serveur déjà
    compromis. Un fichier chiffré ne peut pas être partagé.</p>
    <form method="post" action="/v55/files/text">{_csrf(csrf)}
    <h3>Ou créer un fichier texte</h3>
    <label for="file-text-name">Nom (avec extension .txt, .md, .csv, .json)</label>
    <input id="file-text-name" name="name" maxlength="180"
           placeholder="ex. notes-bts.md" required>
    <label for="file-text-content">Contenu</label>
    <textarea id="file-text-content" name="content" rows="4"
              maxlength="200000"></textarea>
    <label for="file-text-visibility">Visibilité</label>
    <select id="file-text-visibility" name="visibility">{_options(VISIBILITIES)}</select>
    <label for="file-text-passphrase">Phrase secrète (optionnel)</label>
    <input id="file-text-passphrase" type="password" name="passphrase"
           autocomplete="new-password" maxlength="256">
    <button class="btn ghost" type="submit">Créer le fichier texte</button>
    </form></section>'''
    if not listing["items"]:
        body += _empty("Aucun fichier visible. Déposez le premier ci-dessus.")
    else:
        body += '<section class="card"><div class="table-wrap"><table>'
        body += ("<thead><tr><th>Nom</th><th>Taille</th><th>Propriétaire</th>"
                 "<th>Visibilité</th><th>Empreinte</th><th>Téléch.</th>"
                 "<th></th></tr></thead><tbody>")
        for entry in listing["items"]:
            delete = ""
            encrypted = bool(entry.get("encrypted"))
            own = entry["owner_id"] == user.id
            if own:
                delete = (f'<form method="post" action="/v55/files/delete"'
                          f' class="inline">{_csrf(csrf)}'
                          f'<input type="hidden" name="file_id"'
                          f' value="{entry["id"]}">'
                          f'<button class="btn ghost small" type="submit">'
                          f'Supprimer</button></form>')
            if encrypted and own:
                action = (
                    f'<form method="post" action="/v55/files/download"'
                    f' class="inline">{_csrf(csrf)}'
                    f'<input type="hidden" name="file_id"'
                    f' value="{entry["id"]}">'
                    f'<label class="sr-only" for="dl-pass-{entry["id"]}">'
                    f'Phrase secrète</label>'
                    f'<input id="dl-pass-{entry["id"]}" type="password"'
                    f' name="passphrase" autocomplete="current-password"'
                    f' required maxlength="256">'
                    f'<button class="btn ghost small" type="submit">'
                    f'Déchiffrer et télécharger</button></form>'
                    f'<form method="post" action="/v55/files/rotate"'
                    f' class="inline">{_csrf(csrf)}'
                    f'<input type="hidden" name="file_id"'
                    f' value="{entry["id"]}">'
                    f'<input type="password" name="old_passphrase"'
                    f' aria-label="Ancienne phrase secrète" required'
                    f' maxlength="256">'
                    f'<input type="password" name="new_passphrase"'
                    f' aria-label="Nouvelle phrase secrète" required'
                    f' maxlength="256">'
                    f'<button class="btn ghost small" type="submit">'
                    f'Changer la phrase</button></form>')
            elif encrypted:
                action = "Chiffré (propriétaire seul)"
            else:
                action = (f'<a class="btn ghost small" '
                          f'href="/v55/files/{entry["id"]}/download">'
                          f'Télécharger</a>')
                if own and entry["visibility"] != "partagé":
                    action += (
                        f' <form method="post" action="/v55/files/encrypt"'
                        f' class="inline">{_csrf(csrf)}'
                        f'<input type="hidden" name="file_id"'
                        f' value="{entry["id"]}">'
                        f'<input type="password" name="passphrase"'
                        f' aria-label="Phrase secrète de chiffrement"'
                        f' required maxlength="256">'
                        f'<button class="btn ghost small" type="submit">'
                        f'Chiffrer</button></form>')
            body += (
                f'<tr><td>{esc(entry["name"])}'
                f'{" " + _badge("chiffré") if encrypted else ""}</td>'
                f'<td>{_human_size(entry["size"])}</td>'
                f'<td>{esc(entry["owner_name"])}</td>'
                f'<td>{_badge(entry["visibility"])}</td>'
                f'<td><code title="{esc(entry["sha256"])}">'
                f'{esc(entry["sha256"][:12])}…</code></td>'
                f'<td>{entry["downloads"]}</td>'
                f'<td>{action} {delete}</td></tr>')
        body += "</tbody></table></div>"
        body += _pagination("/v55/files", listing)
        body += "</section>"
    return body


# ---------------------------------------------------------- documents riches
def documents_page(user, csrf, listing, notice="", error=""):
    """Corps des documents riches : liste paginée et création ; listing porte les
    documents. Retourne du HTML."""
    body = _head("V5.5 · Documents", "Documents riches",
                 "Markdown sûr : le HTML brut est échappé, jamais "
                 "interprété. Chaque modification crée une version.",
                 notice, error)
    body += f'''<section class="card"><h2>Nouveau document</h2>
    <form method="post" action="/v55/documents">{_csrf(csrf)}
    <label for="doc-title">Titre</label>
    <input id="doc-title" name="title" required maxlength="200"
           autocomplete="off">
    <label for="doc-visibility">Visibilité</label>
    <select id="doc-visibility" name="visibility">{_options(VISIBILITIES)}</select>
    <label for="doc-body">Contenu (Markdown : # titre, - liste, **gras**)</label>
    <textarea id="doc-body" name="body_md" rows="8" maxlength="50000"></textarea>
    <button class="btn" type="submit">Créer le document</button></form></section>'''
    if not listing["items"]:
        body += _empty("Aucun document visible. Le premier vous attend "
                       "ci-dessus.")
    else:
        body += '<section class="card"><div class="table-wrap"><table>'
        body += ("<thead><tr><th>Titre</th><th>Propriétaire</th>"
                 "<th>Visibilité</th><th>Version</th><th>Modifié</th>"
                 "</tr></thead><tbody>")
        for doc in listing["items"]:
            body += (
                f'<tr><td><a href="/v55/documents/{doc["id"]}">'
                f'{esc(doc["title"])}</a></td>'
                f'<td>{esc(doc["owner_name"])}</td>'
                f'<td>{_badge(doc["visibility"])}</td>'
                f'<td>v{doc["version"]}</td>'
                f'<td>{esc(doc["updated_at"][:16].replace("T", " "))}</td></tr>')
        body += "</tbody></table></div>"
        body += _pagination("/v55/documents", listing)
        body += "</section>"
    return body


def document_detail_page(user, csrf, document, versions, notice="",
                         error=""):
    """Corps d'un document riche : contenu rendu en amont (document['html'], déjà
    échappé par le rendu Markdown sûr), édition si propriétaire, versions. Retourne
    du HTML."""
    body = _head("V5.5 · Documents", document["title"],
                 f"Version {document['version']} — {document['owner_name']}"
                 f" — {document['visibility']}", notice, error)
    # document["html"] vient du rendu Markdown sûr (tout est échappé en
    # amont dans empire55.render_markdown_safe).
    body += f'<section class="card">{document["html"]}</section>'
    if document["is_owner"]:
        body += f'''<section class="card"><h2>Modifier</h2>
        <form method="post" action="/v55/documents/update">{_csrf(csrf)}
        <input type="hidden" name="document_id" value="{document['id']}">
        <label for="doc-edit-title">Titre</label>
        <input id="doc-edit-title" name="title" required maxlength="200"
               value="{esc(document['title'])}">
        <label for="doc-edit-visibility">Visibilité</label>
        <select id="doc-edit-visibility" name="visibility">
        {_options(VISIBILITIES, document['visibility'])}</select>
        <label for="doc-edit-body">Contenu Markdown</label>
        <textarea id="doc-edit-body" name="body_md" rows="12"
                  maxlength="50000">{esc(document['body_md'])}</textarea>
        <button class="btn" type="submit">Enregistrer (nouvelle version)</button>
        </form>
        <form method="post" action="/v55/documents/delete">{_csrf(csrf)}
        <input type="hidden" name="document_id" value="{document['id']}">
        <button class="btn ghost" type="submit">Supprimer le document</button>
        </form></section>'''
    if versions:
        body += '<section class="card"><h2>Versions</h2><ul>'
        for version in versions:
            restore = ""
            if document["is_owner"] and version["version"] != document["version"]:
                restore = (f'<form method="post"'
                           f' action="/v55/documents/restore" class="inline">'
                           f'{_csrf(csrf)}'
                           f'<input type="hidden" name="document_id"'
                           f' value="{document["id"]}">'
                           f'<input type="hidden" name="version"'
                           f' value="{version["version"]}">'
                           f'<button class="btn ghost small" type="submit">'
                           f'Restaurer</button></form>')
            body += (f'<li>v{version["version"]} — {esc(version["title"])}'
                     f' <span class="muted">({esc(version["created_at"][:16].replace("T", " "))},'
                     f' {esc(version["created_by"])},'
                     f' {version["body_chars"]} caractères)</span> {restore}</li>')
        body += "</ul></section>"
    body += ('<p class="actions"><a class="btn ghost small" '
             'href="/v55/documents">Retour aux documents</a></p>')
    return body


# ------------------------------------------------------- disposition / thème
# Glisser-déposer HTML5 + boutons monter/descendre (clavier) : les deux
# renumérotent les champs order_* du formulaire existant ET persistent
# aussitôt via POST /v55/dashboard/reorder (jeton CSRF du formulaire).
# Sans JavaScript, le formulaire numéroté reste entièrement utilisable.
_DASHBOARD_JS = """
(function(){
  var tbody=document.getElementById('dash-rows');
  if(!tbody)return;
  var status=document.getElementById('dash-status');
  var csrfInput=tbody.closest('form').querySelector('input[name="csrf"]');
  var dragged=null;
  function rows(){return Array.prototype.slice.call(
    tbody.querySelectorAll('tr[data-widget]'));}
  function announce(text){if(status)status.textContent=text;}
  function refresh(){
    rows().forEach(function(row,index){
      var input=row.querySelector('input[name^="order_"]');
      if(input)input.value=index+1;
      var up=row.querySelector('button[data-move="-1"]');
      var down=row.querySelector('button[data-move="1"]');
      if(up)up.disabled=index===0;
      if(down)down.disabled=index===rows().length-1;});}
  function persist(){
    refresh();
    var order=rows().map(function(r){return r.getAttribute('data-widget');});
    var data=new URLSearchParams();
    data.set('csrf',csrfInput?csrfInput.value:'');
    data.set('order_csv',order.join(','));
    fetch('/v55/dashboard/reorder',{method:'POST',body:data,
      headers:{'Content-Type':'application/x-www-form-urlencoded'}})
      .then(function(resp){
        announce(resp.ok?'Ordre enregistré.'
          :'Ordre non enregistré : cliquez « Enregistrer la disposition ».');})
      .catch(function(){
        announce('Ordre non enregistré : cliquez '
          +'« Enregistrer la disposition ».');});}
  rows().forEach(function(row){
    var handle=row.querySelector('.dash-handle');
    if(handle){
      handle.addEventListener('dragstart',function(event){
        dragged=row;
        event.dataTransfer.effectAllowed='move';
        event.dataTransfer.setData('text/plain',
          row.getAttribute('data-widget'));
        row.classList.add('dragging');});
      handle.addEventListener('dragend',function(){
        row.classList.remove('dragging');dragged=null;refresh();});}
    row.addEventListener('dragover',function(event){
      if(!dragged||dragged===row)return;
      event.preventDefault();
      event.dataTransfer.dropEffect='move';
      var rect=row.getBoundingClientRect();
      var after=(event.clientY-rect.top)>rect.height/2;
      tbody.insertBefore(dragged,after?row.nextSibling:row);});
    row.addEventListener('drop',function(event){
      event.preventDefault();
      if(dragged){persist();
        announce('Widget déplacé, ordre enregistré.');}});
    row.querySelectorAll('button[data-move]').forEach(function(button){
      button.addEventListener('click',function(){
        var delta=parseInt(button.getAttribute('data-move'),10);
        var sibling=delta<0?row.previousElementSibling
                           :row.nextElementSibling;
        if(!sibling)return;
        if(delta<0)tbody.insertBefore(row,sibling);
        else tbody.insertBefore(sibling,row);
        persist();
        button.focus();
        announce('Widget '+(delta<0?'monté':'descendu')
          +', ordre enregistré.');});});});
  refresh();
})();
"""


def dashboard_page(user, csrf, layout, notice="", error=""):
    """Corps de la disposition du tableau de bord : ordre et visibilité des widgets du
    compte. Retourne du HTML."""
    body = _head("V5.5 · Disposition", "Votre tableau de bord",
                 "Glissez-déposez la poignée d'un widget, ou utilisez "
                 "les boutons Monter / Descendre au clavier : l'ordre "
                 "est enregistré aussitôt. Visibilité et champs d'ordre "
                 "numérotés restent réglables par le formulaire. "
                 "Propre à votre compte.", notice, error)
    body += f'''<section class="card">
    <form method="post" action="/v55/dashboard">{_csrf(csrf)}
    <p id="dash-status" class="muted" role="status" aria-live="polite"></p>
    <div class="table-wrap"><table>
    <thead><tr><th>Déplacer</th><th>Widget</th><th>Ordre</th>
    <th>Visible</th></tr></thead>
    <tbody id="dash-rows">'''
    total = len(layout)
    for position, widget in enumerate(layout, start=1):
        # Échappé comme le libellé : l'id finit dans des attributs
        # (data-widget, id, name), même s'il vient d'une liste interne.
        widget_id = esc(widget["id"])
        label = esc(widget["label"])
        checked = " checked" if widget["visible"] else ""
        up_disabled = " disabled" if position == 1 else ""
        down_disabled = " disabled" if position == total else ""
        body += f'''<tr data-widget="{widget_id}">
        <td><span class="dash-handle" draggable="true" tabindex="0"
             role="button"
             aria-label="Glisser-déposer le widget {label}"
             title="Glisser-déposer">⠿ Glisser</span>
        <button class="btn ghost small" type="button" data-move="-1"
                aria-label="Monter le widget {label}"{up_disabled}>
        ↑ Monter</button>
        <button class="btn ghost small" type="button" data-move="1"
                aria-label="Descendre le widget {label}"{down_disabled}>
        ↓ Descendre</button></td>
        <td>{label}</td>
        <td><label class="sr-only" for="order-{widget_id}">
        Ordre de {label}</label>
        <input id="order-{widget_id}" name="order_{widget_id}" type="number"
               min="1" max="{len(WIDGETS)}" value="{position}"
               class="u-w-5em"></td>
        <td><label for="visible-{widget_id}">Afficher</label>
        <input id="visible-{widget_id}" name="visible_{widget_id}"
               type="checkbox" value="1"{checked}></td></tr>'''
    body += '''</tbody></table></div>
    <button class="btn" type="submit">Enregistrer la disposition</button>
    </form></section>'''
    body += f"<script nonce='__IMPERIUM_CSP_NONCE__'>{_DASHBOARD_JS}</script>"
    return body



# ------------------------------------------------- thème : contraste AAA
# V7.5 : option stricte AAA (7:1) en plus du minimum AA historique
# (4,5:1, imposé par empire55.save_theme). La validation vit ici pour
# que le coordinateur la branche dans web55/empire55 sans dupliquer le
# calcul : avant save_theme, si le formulaire porte strict_aaa=1,
# appeler validate_theme_contrast(fond, texte, strict_aaa=True,
# surface=surface) et servir le ValueError comme erreur de formulaire.

AA_MINIMUM = 4.5
AAA_MINIMUM = 7.0


def _ratio_fr(ratio) -> str:
    """Ratio de contraste formaté avec virgule française."""
    return f"{ratio:.2f}".replace(".", ",")


def validate_theme_contrast(background, text_color, strict_aaa=False,
                            surface=None):
    """Valide le contraste d'un thème personnalisé ; retourne le ratio.

    Minimum AA 4,5:1 par défaut ; 7:1 (AAA, texte normal WCAG 1.4.6)
    si ``strict_aaa``. En mode strict, le texte sur la surface (cartes)
    est aussi mesuré quand ``surface`` est fournie. Lève ValueError
    avec le ratio mesuré et le seuil exigé si le thème est illisible,
    ou si une couleur n'est pas au format #rrggbb.
    """
    seuil = AAA_MINIMUM if strict_aaa else AA_MINIMUM
    niveau = "AAA" if strict_aaa else "AA"
    try:
        ratio = contrast_ratio(text_color, background)
    except ValueError:
        raise ValueError(
            "Couleur invalide : format attendu #rrggbb pour le fond "
            "et le texte.") from None
    if ratio < seuil:
        raise ValueError(
            f"Contraste texte/fond insuffisant : {_ratio_fr(ratio)}:1 "
            f"mesuré, minimum {niveau} {_ratio_fr(seuil)}:1 exigé. "
            "Éclaircissez le texte ou foncez le fond (ou l'inverse) "
            "pour augmenter l'écart.")
    if strict_aaa and surface:
        try:
            ratio_surface = contrast_ratio(text_color, surface)
        except ValueError:
            raise ValueError(
                "Couleur invalide : format attendu #rrggbb pour la "
                "surface.") from None
        if ratio_surface < seuil:
            raise ValueError(
                f"Contraste texte/surface insuffisant : "
                f"{_ratio_fr(ratio_surface)}:1 mesuré, minimum AAA "
                f"{_ratio_fr(seuil)}:1 exigé (le texte des cartes se "
                "lit sur la surface). Ajustez la surface ou le texte.")
    return ratio


def theme_page(user, csrf, theme, theme_css, notice="", error="",
               strict_aaa=False):
    """Corps du thème personnalisé : aperçu, couleurs et contraste mesuré ; strict_aaa
    exige 7:1. Retourne du HTML."""
    body = _head("V5.5 · Thème", "Votre thème personnalisé",
                 "Couleurs #rrggbb, contraste texte/fond calculé et "
                 "imposé à 4,5 minimum (AA) ou 7 en option stricte "
                 "AAA (WCAG).", notice, error)
    try:
        ratio = float(theme.get("contrast"))
    except (TypeError, ValueError):
        ratio = 0.0
    niveau = ("AAA atteint (≥ 7:1)" if ratio >= AAA_MINIMUM
              else "AA seulement (< 7:1)" if ratio >= AA_MINIMUM
              else "sous le minimum AA")
    coche = " checked" if strict_aaa else ""
    body += theme_style_element(theme_css, "body .v55-theme-preview")
    body += f'''<section class="card v55-theme-preview">
    <h2>Aperçu : {esc(theme['name'])}</h2>
    <p class="u-bg-var-v55-surface u-p-0-6rem">
    Surface et texte de démonstration, accent
    <span class="u-c-var-v55-accent">impérial</span>.
    Contraste actuel : {esc(theme['contrast'])}:1 — {niveau}.</p></section>
    <section class="card"><h2>Définir le thème</h2>
    <form method="post" action="/v55/theme">{_csrf(csrf)}
    <label for="theme-name">Nom du thème</label>
    <input id="theme-name" name="name" maxlength="80"
           value="{esc(theme['name'])}">
    <label for="theme-background">Fond (#rrggbb)</label>
    <input id="theme-background" name="background" required
           pattern="#[0-9a-fA-F]{{6}}" value="{esc(theme['background'])}">
    <label for="theme-surface">Surface (#rrggbb)</label>
    <input id="theme-surface" name="surface" required
           pattern="#[0-9a-fA-F]{{6}}" value="{esc(theme['surface'])}">
    <label for="theme-text">Texte (#rrggbb)</label>
    <input id="theme-text" name="text_color" required
           pattern="#[0-9a-fA-F]{{6}}" value="{esc(theme['text_color'])}">
    <label for="theme-accent">Accent (#rrggbb)</label>
    <input id="theme-accent" name="accent" required
           pattern="#[0-9a-fA-F]{{6}}" value="{esc(theme['accent'])}">
    <label class="switch" for="theme-strict-aaa">
      <input id="theme-strict-aaa" name="strict_aaa" type="checkbox"
             value="1"{coche}>
      Option stricte AAA : exiger un contraste texte/fond (et
      texte/surface) d'au moins 7:1, sinon le thème est refusé avec
      le ratio mesuré.</label>
    <button class="btn" type="submit">Appliquer le thème</button></form>
    <form method="post" action="/v55/theme/reset">{_csrf(csrf)}
    <button class="btn ghost" type="submit">Revenir au noir et or</button>
    </form></section>'''
    return body


# --------------------------------------------------------- règles visuelles
def _condition_row(index):
    """Ligne de condition du formulaire de règle visuelle (mesure, comparaison,
    valeur)."""
    fields = "".join(f'<option value="{esc(k)}">{esc(v)}</option>'
                     for k, v in RULE_FIELDS.items())
    ops = "".join(f'<option value="{esc(op)}">{esc(op)}</option>'
                  for op in RULE_OPS)
    return f'''<fieldset><legend>Condition {index}</legend>
    <label for="rule-field-{index}">Mesure</label>
    <select id="rule-field-{index}" name="field_{index}">
    <option value="">— aucune —</option>{fields}</select>
    <label for="rule-op-{index}">Comparaison</label>
    <select id="rule-op-{index}" name="op_{index}">{ops}</select>
    <label for="rule-value-{index}">Valeur</label>
    <input id="rule-value-{index}" name="value_{index}" type="number"
           min="-1000000" max="1000000" value="0"></fieldset>'''


def _action_row(index):
    """Ligne d'action du formulaire de règle visuelle."""
    kinds = "".join(f'<option value="{esc(k)}">{esc(v)}</option>'
                    for k, v in RULE_ACTIONS.items())
    return f'''<fieldset><legend>Action {index}</legend>
    <label for="rule-action-{index}">Action</label>
    <select id="rule-action-{index}" name="action_kind_{index}">
    <option value="">— aucune —</option>{kinds}</select>
    <label for="rule-action-text-{index}">Texte (optionnel)</label>
    <input id="rule-action-text-{index}" name="action_text_{index}"
           maxlength="300"></fieldset>'''


def rules_page(user, csrf, rules, metrics, produced=None, notice="",
               error=""):
    """Corps des règles visuelles : mesures courantes, création et liste des règles ;
    produced liste les déclenchements récents. Retourne du HTML."""
    body = _head("V5.5 · Règles visuelles", "Automatisations visuelles",
                 "Conditions mesurées sur vos données réelles, actions "
                 "structurées, aucun code libre, anti-doublon journalier.",
                 notice, error)
    if produced:
        body += '<section class="card"><h2>Déclenchements</h2><ul>'
        body += "".join(f"<li>{esc(item)}</li>" for item in produced)
        body += "</ul></section>"
    body += '<section class="card"><h2>Mesures actuelles</h2><ul>'
    for field, label in RULE_FIELDS.items():
        body += f"<li>{esc(label)} : <strong>{metrics.get(field, 0)}</strong></li>"
    body += "</ul></section>"
    body += f'''<section class="card"><h2>Nouvelle règle</h2>
    <form method="post" action="/v55/rules">{_csrf(csrf)}
    <label for="rule-name">Nom de la règle</label>
    <input id="rule-name" name="name" required maxlength="200"
           placeholder="Ex. Relance si tâches échues">
    <label for="rule-logic">Logique des conditions</label>
    <select id="rule-logic" name="logic">
    <option value="all">Toutes les conditions (ET)</option>
    <option value="any">Au moins une condition (OU)</option></select>
    {_condition_row(1)}{_condition_row(2)}{_condition_row(3)}
    {_action_row(1)}{_action_row(2)}
    <button class="btn" type="submit">Créer la règle</button></form>
    <form method="post" action="/v55/rules/run">{_csrf(csrf)}
    <button class="btn ghost" type="submit">Exécuter mes règles maintenant</button>
    </form></section>'''
    if not rules:
        body += _empty("Aucune règle visuelle. Composez la première "
                       "ci-dessus : une condition, une action, et 7874 "
                       "surveille pour vous.")
    else:
        body += '<section class="card"><h2>Vos règles</h2><ul>'
        for rule in rules:
            conditions = (" ET " if rule["spec"]["logic"] == "all"
                          else " OU ").join(
                f"{RULE_FIELDS.get(c['field'], c['field'])} {c['op']} "
                f"{c['value']}" for c in rule["spec"]["conditions"])
            actions = ", ".join(
                RULE_ACTIONS.get(a["kind"], a["kind"])
                for a in rule["actions"])
            state = _badge("Active" if rule["enabled"] else "Inactive")
            body += f'''<li><strong>{esc(rule['name'])}</strong> {state}<br>
            <span class="muted">Si {esc(conditions)} → {esc(actions)}
            · {rule['run_count']} exécution(s)</span>
            <form method="post" action="/v55/rules/toggle" class="inline">
            {_csrf(csrf)}<input type="hidden" name="rule_id"
            value="{rule['id']}">
            <button class="btn ghost small" type="submit">
            {"Désactiver" if rule["enabled"] else "Activer"}</button></form>
            <form method="post" action="/v55/rules/delete" class="inline">
            {_csrf(csrf)}<input type="hidden" name="rule_id"
            value="{rule['id']}">
            <button class="btn ghost small" type="submit">Supprimer</button>
            </form></li>'''
        body += "</ul></section>"
    return body


# ------------------------------------------------------ rapports / transfert
def reports_page(user, csrf, series, sections, notice="", error=""):
    """Corps des rapports et graphiques : courbes SVG produites par le serveur et
    sections de chiffres. Retourne du HTML."""
    body = _head("V5.5 · Rapports", "Rapports PDF et graphiques",
                 "Chiffres réels de votre base locale. Graphiques SVG "
                 "interactifs : survolez ou tabulez pour les valeurs.",
                 notice, error)
    body += ('<p class="actions"><a class="btn" href="/v55/reports.pdf">'
             'Télécharger le rapport PDF</a></p>')
    body += ('<section class="card"><h2>Activité — 14 derniers jours</h2>'
             + svg_line_chart(series["activite"],
                              "Événements d'audit par jour")
             + "</section>")
    body += ('<section class="card"><h2>Vos modules V5.5</h2>'
             + svg_bar_chart(series["modules"], "Compteurs V5.5")
             + "</section>")
    for heading, lines in sections:
        body += f'<section class="card"><h2>{esc(heading)}</h2><ul>'
        body += "".join(f"<li>{esc(line)}</li>" for line in lines)
        body += "</ul></section>"
    return body


def transfer_page(user, csrf, notice="", error=""):
    """Corps de l'import/export universels JSON et CSV. Retourne du HTML."""
    body = _head("V5.5 · Transfert", "Import et export universels",
                 "JSON (format imperium-v55/1) et CSV, validés et bornés. "
                 "Vos données vous appartiennent.", notice, error)
    body += '<section class="card"><h2>Exporter</h2><div class="table-wrap"><table>'
    body += "<thead><tr><th>Module</th><th>JSON</th><th>CSV</th></tr></thead><tbody>"
    labels = {"documents": "Documents riches", "regles": "Règles visuelles",
              "fichiers": "Fichiers (métadonnées)",
              "messages": "Messages (consultation)",
              "disposition": "Disposition", "theme": "Thème",
              "favoris": "Favoris d'aide"}
    for module in EXPORT_MODULES:
        body += (f'<tr><td>{esc(labels.get(module, module))}</td>'
                 f'<td><a class="btn ghost small" '
                 f'href="/v55/transfer/export.json?module={module}">JSON</a></td>'
                 f'<td><a class="btn ghost small" '
                 f'href="/v55/transfer/export.csv?module={module}">CSV</a></td></tr>')
    body += "</tbody></table></div>"
    body += ('<p class="muted">L\'export JSON des fichiers avec contenu '
             '(data_b64) est disponible via '
             '<a href="/v55/transfer/export.json?module=fichiers&amp;data=1">'
             'ce lien</a>, borné par votre quota à la réimportation.</p>'
             '</section>')
    module_options = "".join(
        f'<option value="{m}">{esc(labels.get(m, m))}</option>'
        for m in EXPORT_MODULES if m != "messages")
    body += f'''<section class="card"><h2>Importer (JSON)</h2>
    <form method="post" action="/v55/transfer/import">{_csrf(csrf)}
    <label for="import-module">Module</label>
    <select id="import-module" name="module">{module_options}</select>
    <label for="import-payload">Contenu JSON exporté (imperium-v55/1)</label>
    <textarea id="import-payload" name="payload" rows="8" required></textarea>
    <button class="btn" type="submit">Importer</button></form>
    <h2>Importer des documents (CSV)</h2>
    <form method="post" action="/v55/transfer/import-csv">{_csrf(csrf)}
    <label for="import-csv-payload">CSV avec en-tête title;body_md;visibility</label>
    <textarea id="import-csv-payload" name="payload" rows="6" required></textarea>
    <button class="btn ghost" type="submit">Importer les documents</button>
    </form></section>'''
    return body


# ------------------------------------------------------------------ activité
def activity_page(user, csrf, listing, filters, notice="", error=""):
    """Corps du journal d'activité filtrable et paginé ; filters porte les filtres
    courants. Retourne du HTML."""
    scope = ("tout l'Empire" if listing["scope"] == "tout"
             else "votre activité uniquement")
    body = _head("V5.5 · Activité", "Journal d'activité",
                 f"Événements d'audit filtrables — périmètre : {scope}.",
                 notice, error)
    body += f'''<form method="get" action="/v55/activity" class="searchbar"
    role="search">
    <label for="act-event">Événement contient</label>
    <input id="act-event" name="event" value="{esc(filters.get('event', ''))}"
           placeholder="ex. v55.">
    <label for="act-actor">Acteur contient</label>
    <input id="act-actor" name="actor" value="{esc(filters.get('actor', ''))}">
    <label for="act-since">Depuis le</label>
    <input id="act-since" name="since" type="date"
           value="{esc(filters.get('since', ''))}">
    <label for="act-until">Jusqu'au</label>
    <input id="act-until" name="until" type="date"
           value="{esc(filters.get('until', ''))}">
    <button class="btn" type="submit">Filtrer</button></form>'''
    if not listing["items"]:
        body += _empty("Aucun événement ne correspond à ces filtres.")
    else:
        body += '<section class="card"><div class="table-wrap"><table>'
        body += ("<thead><tr><th>Date</th><th>Acteur</th><th>Événement</th>"
                 "<th>Détails</th></tr></thead><tbody>")
        for row in listing["items"]:
            body += (f'<tr><td>{esc(row["created_at"][:19].replace("T", " "))}</td>'
                     f'<td>{esc(row["actor_username"] or "système")}</td>'
                     f'<td><code>{esc(row["event"])}</code></td>'
                     f'<td>{esc(row["details"])}</td></tr>')
        body += "</tbody></table></div>"
        body += _pagination("/v55/activity", listing,
                            {k: v for k, v in filters.items() if v})
        body += "</section>"
    return body


# ---------------------------------------------------------------------- aide
def help_page(user, csrf, topics, query="", notice="", error=""):
    """Corps du centre d'aide : sujets, recherche et favoris. Retourne du HTML."""
    body = _head("V5.5 · Aide", "Centre d'aide impérial",
                 "Cherchez un module, marquez vos favoris. Contenu réel "
                 "sur le fonctionnement d'IMPERIUM OS.", notice, error)
    body += f'''<form method="get" action="/v55/help" class="searchbar"
    role="search">
    <label class="sr-only" for="help-q">Rechercher dans l'aide</label>
    <input id="help-q" name="q" value="{esc(query)}"
           placeholder="ex. quota, contraste, gardien…">
    <button class="btn" type="submit">Rechercher</button></form>'''
    if not topics:
        body += _empty("Aucun sujet ne correspond. Essayez un mot plus "
                       "simple, sans accent si besoin.")
    for topic in topics:
        star = "★ Favori" if topic["favorite"] else "☆ Marquer favori"
        body += f'''<section class="card">
        <h2><a href="/v55/help/{esc(topic['id'])}">{esc(topic['title'])}</a></h2>
        <p class="muted">{esc(topic['category'])} · consulté
        {topic['views']} fois</p>
        <p>{esc(topic['body'][:220])}…</p>
        <form method="post" action="/v55/help/favorite" class="inline">
        {_csrf(csrf)}<input type="hidden" name="topic_id"
        value="{esc(topic['id'])}">
        <button class="btn ghost small" type="submit">{star}</button>
        </form></section>'''
    return body


def help_topic_page(user, csrf, topic, notice="", error=""):
    """Corps d'un sujet d'aide, avec bouton favori. Retourne du HTML."""
    star = "★ Retirer des favoris" if topic["favorite"] else "☆ Marquer favori"
    body = _head(f"Aide · {topic['category']}", topic["title"],
                 f"Consulté {topic['views']} fois par votre compte.",
                 notice, error)
    body += f'''<section class="card"><p>{esc(topic['body'])}</p>
    <form method="post" action="/v55/help/favorite" class="inline">
    {_csrf(csrf)}<input type="hidden" name="topic_id"
    value="{esc(topic['id'])}">
    <button class="btn ghost small" type="submit">{star}</button></form>
    <p class="actions"><a class="btn ghost small" href="/v55/help">
    Retour au centre d'aide</a></p></section>'''
    return body


# ------------------------------------------------------------ file Gardiens
def guardians_queue_page(user, csrf, listing, can_manage, status="",
                         outcomes=None, notice="", error="", liaison=None):
    """Corps de la file des Gardiens : missions planifiées, planification si
    can_manage, liaison Ollama éventuelle. Retourne du HTML."""
    body = _head("V5.5 · Gardiens", "File des Gardiens",
                 "Missions planifiées en arrière-plan pour les six "
                 "Gardiens. Si le modèle local Ollama est joignable, le "
                 "traitement les lui envoie réellement et consigne son "
                 "rapport ; sinon elles passent « Prête » en attente — "
                 "aucune exécution prétendue.", notice, error)
    if liaison is not None:
        state = ("Modèle local prêt" if liaison.get("available")
                 else "En attente du modèle local")
        body += (f'<section class="card"><h2>Liaison Ollama : '
                 f'{esc(state)}</h2><p>{esc(liaison.get("reason", ""))}'
                 f'</p></section>')
    if outcomes:
        body += '<section class="card"><h2>Traitement</h2><ul>'
        for outcome in outcomes:
            excerpt = esc(str(outcome.get("result", ""))[:200])
            body += (f'<li>{esc(outcome["title"])} → '
                     f'{_badge(outcome["status"])}'
                     f'{("<br><span class=muted>" + excerpt + "</span>") if excerpt else ""}'
                     f'</li>')
        body += "</ul></section>"
    if can_manage:
        guardian_options = "".join(
            f'<option value="{code}">{code} — {esc(name)}</option>'
            for code, name, _service, _domain in GUARDIANS)
        body += f'''<section class="card"><h2>Planifier une mission</h2>
        <form method="post" action="/v55/guardians-queue">{_csrf(csrf)}
        <label for="queue-guardian">Gardien</label>
        <select id="queue-guardian" name="guardian">{guardian_options}</select>
        <label for="queue-title">Titre de la mission</label>
        <input id="queue-title" name="title" required maxlength="200">
        <label for="queue-detail">Détail</label>
        <textarea id="queue-detail" name="detail" rows="3"
                  maxlength="4000"></textarea>
        <label for="queue-priority">Priorité</label>
        <select id="queue-priority" name="priority">
        {_options(PRIORITIES, 'Normale')}</select>
        <label for="queue-scheduled">Échéance (optionnel)</label>
        <input id="queue-scheduled" name="scheduled_for"
               type="datetime-local">
        <button class="btn" type="submit">Mettre en file</button></form>
        <form method="post" action="/v55/guardians-queue/process">
        {_csrf(csrf)}
        <label for="queue-limit">Missions dues à traiter (max 20)</label>
        <input id="queue-limit" name="limit" type="number" min="1" max="20"
               value="5" class="u-w-6em">
        <button class="btn ghost" type="submit">Traiter la file</button>
        </form></section>'''
    body += f'''<form method="get" action="/v55/guardians-queue"
    class="searchbar">
    <label for="queue-status">Filtrer par statut</label>
    <select id="queue-status" name="status">
    <option value="">Tous</option>
    {_options(('En file', 'Prête', 'En cours', 'Terminée', 'Échouée', 'Annulée'), status)}
    </select>
    <button class="btn ghost small" type="submit">Filtrer</button></form>'''
    if not listing["items"]:
        body += _empty("La file est vide. Planifiez une mission ci-dessus, "
                       "ou profitez du calme, Votre Majesté.")
    else:
        body += '<section class="card"><div class="table-wrap"><table>'
        body += ("<thead><tr><th>Gardien</th><th>Mission</th><th>Priorité</th>"
                 "<th>Statut</th><th>Échéance</th><th>Résultat</th><th></th>"
                 "</tr></thead><tbody>")
        for mission in listing["items"]:
            actions = ""
            if can_manage and mission["status"] in ("En file", "Prête"):
                actions += (f'<form method="post"'
                            f' action="/v55/guardians-queue/cancel"'
                            f' class="inline">{_csrf(csrf)}'
                            f'<input type="hidden" name="mission_id"'
                            f' value="{mission["id"]}">'
                            f'<button class="btn ghost small" type="submit">'
                            f'Annuler</button></form>')
            if can_manage and mission["status"] in ("Échouée", "Annulée"):
                actions += (f'<form method="post"'
                            f' action="/v55/guardians-queue/retry"'
                            f' class="inline">{_csrf(csrf)}'
                            f'<input type="hidden" name="mission_id"'
                            f' value="{mission["id"]}">'
                            f'<button class="btn ghost small" type="submit">'
                            f'Remettre en file</button></form>')
            body += (
                f'<tr><td>{esc(mission["guardian"])}<br>'
                f'<span class="muted">{esc(mission["guardian_name"])}</span></td>'
                f'<td><strong>{esc(mission["title"])}</strong>'
                f'{("<br>" + esc(mission["detail"])) if mission["detail"] else ""}</td>'
                f'<td>{_badge(mission["priority"])}</td>'
                f'<td>{_badge(mission["status"])}</td>'
                f'<td>{esc(mission["scheduled_for"] or "—")}</td>'
                f'<td>{esc(mission["result"][:200])}</td>'
                f'<td>{actions}</td></tr>')
        body += "</tbody></table></div>"
        body += _pagination("/v55/guardians-queue", listing,
                            {"status": status} if status else {})
        body += "</section>"
    return body
