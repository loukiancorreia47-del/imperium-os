"""Pages V7.5 d'IMPERIUM OS — notifications unifiées, versions de
documents, modèles, signatures multiples, délégations temporaires,
journal des changements, statistiques d'usage.

Même contrat que views70 : corps de page HTML (layout par web.py),
échappement systématique via esc() — y compris chaque ligne du diff
et chaque valeur de modèle — aucune ressource externe, français avec
vouvoiement, états vides explicites, formulaires POST avec jeton
CSRF (vérifié par web.py avant dispatch, PRG par web75).

En clair : les pages du quotidien documentaire — être prévenu, versionner, signer, déléguer.
"""
from __future__ import annotations

from .empire75 import (NOTIF_CATEGORIES, NOTIF_CHANNELS, OBJECT_TYPES,
                       TEMPLATE_KINDS)
from .hardening80 import safe_href80
from .views import esc

NAV75 = (
    ("/v75", "Centre V7.5"),
    ("/v75/notifications", "Notifications"),
    ("/v75/versions", "Versions de documents"),
    ("/v75/modeles", "Modèles"),
    ("/v75/signatures", "Signatures"),
    ("/v75/delegations", "Délégations"),
    ("/v75/journal", "Journal des changements"),
    ("/v75/statistiques", "Statistiques d'usage"),
)

_STATUS_LABELS = {
    "envoyee": "non lue", "lue": "lue", "differee": "différée",
    "en_cours": "en cours", "en_attente": "en attente",
    "signe": "signé", "refuse": "refusé", "ignore": "ignoré",
    "termine": "terminé", "annule": "annulé", "active": "active",
    "expiree": "expirée", "revoquee": "révoquée",
}


def _alerts(notice="", error=""):
    html = ""
    if error:
        html += f'<div class="alert err" role="alert">{esc(error)}</div>'
    if notice:
        html += f'<div class="alert ok" role="status">{esc(notice)}</div>'
    return html


def _csrf(csrf):
    return f'<input type="hidden" name="csrf" value="{esc(csrf)}">'


def _head(title, sub, notice="", error=""):
    links = " · ".join(f'<a href="{esc(path)}">{esc(label)}</a>'
                        for path, label in NAV75)
    return (f'<div class="kicker">IMPERIUM OS V7.5</div>'
            f"<h1>{esc(title)}</h1>"
            f'<p class="sub">{esc(sub)}</p>'
            f'<p class="muted">{links}</p>'
            + _alerts(notice, error))


# Contrat : les cellules arrivent DÉJÀ échappées (ou en HTML
# de confiance : badge, formulaire). Échapper ici doublerait
# l'échappement et casserait ces fragments volontaires.
def _table(headers, rows, empty):
    if not rows:
        return f'<p class="empty">{esc(empty)}</p>'
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row)
                   + "</tr>" for row in rows)
    return (f"<table><thead><tr>{head}</tr></thead>"
            f"<tbody>{body}</tbody></table>")


def _badge(status):
    cls = {"termine": "ok-b", "signe": "ok-b", "active": "ok-b",
           "refuse": "err-b", "annule": "err-b", "revoquee": "err-b",
           "en_cours": "info", "envoyee": "info",
           "differee": "warn"}.get(str(status), "muted-b")
    label = _STATUS_LABELS.get(str(status), str(status))
    return f'<span class="badge {cls}">{esc(label)}</span>'


def _options(pairs, selected=""):
    return "".join(
        f'<option value="{esc(value)}"'
        f'{" selected" if str(value) == str(selected) else ""}>'
        f"{esc(label)}</option>" for value, label in pairs)


def hub_page(user, csrf, summary, notice="", error=""):
    """Page d'accueil V7.5 : compteurs notifications, signatures, délégations."""
    cards = [
        ("Notifications non lues", summary["unread"]),
        ("En attente du résumé quotidien",
         summary["pending_digest"]),
        ("Signatures attendues de vous",
         summary["signatures_waiting"]),
        ("Circuits ouverts par vous", summary["circuits_open"]),
        ("Délégations reçues actives",
         summary["delegations_received"]),
        ("Délégations données actives", summary["delegations_given"]),
        ("Vos modèles", summary["templates_mine"]),
        ("Vos changements journalisés aujourd'hui",
         summary["changes_today"]),
    ]
    body = "".join(
        f'<section class="card"><h2>{esc(label)}</h2>'
        f"<p>{esc(value)}</p></section>" for label, value in cards)
    return (_head("Centre V7.5 — profondeur produit",
                  "Notifications unifiées, versions, modèles, "
                  "signatures, délégations, journal et statistiques, "
                  "sous le contrôle de 7874.", notice, error)
            + f'<div class="grid">{body}</div>')


# ------------------------------------------------------- notifications
def notifications_page(user, csrf, center, preferences,
                       category="", notice="", error=""):
    """Centre de notifications, préférences par canal et heures calmes."""
    rows = []
    for item in center["items"]:
        action = ""
        if item["unread"]:
            action = (
                '<form method="post" '
                'action="/v75/notifications/lire">'
                f"{_csrf(csrf)}"
                f'<input type="hidden" name="source" '
                f'value="{esc(item["source"])}">'
                f'<input type="hidden" name="notification_id" '
                f'value="{esc(item["id"])}">'
                '<button class="btn ghost small" type="submit">'
                "Marquer lue</button></form>")
        # V8 (D2) : href en liste blanche, jamais le seul esc().
        safe_link = safe_href80(item.get("link") or "")
        link = (f' <a href="{esc(safe_link)}">Ouvrir</a>'
                if safe_link else "")
        deferred = (f'<br><span class="muted">Livraison différée '
                    f'au {esc(item["deliver_at"][:16])} (UTC, heures '
                    "calmes).</span>" if item["status"] == "differee"
                    else "")
        rows.append([
            esc(NOTIF_CATEGORIES.get(item["category"],
                                     item["category"])),
            f"<strong>{esc(item['title'])}</strong>"
            f"<br>{esc(item['body'])}{link}{deferred}",
            _badge(item["status"]),
            esc(item["created_at"][:16].replace("T", " ")),
            action])
    filter_form = (
        '<form method="get" action="/v75/notifications">'
        '<label>Catégorie <select name="categorie">'
        '<option value="">Toutes</option>'
        + _options(NOTIF_CATEGORIES.items(), category)
        + '</select></label> <label><input type="checkbox" '
          'name="non_lues" value="1"> Non lues seulement</label> '
          '<button class="btn ghost small" type="submit">'
          "Filtrer</button></form>")
    actions = (
        '<form method="post" action="/v75/notifications/tout-lire">'
        f"{_csrf(csrf)}"
        '<button class="btn ghost" type="submit">Tout marquer lu'
        "</button></form> "
        '<form method="post" action="/v75/notifications/resume">'
        f"{_csrf(csrf)}"
        '<button class="btn ghost" type="submit">Générer le résumé '
        f"quotidien ({center['pending_digest']} en attente)"
        "</button></form>")
    # Matrice de préférences : une case par catégorie × canal.
    pref_rows = []
    for cat, label in NOTIF_CATEGORIES.items():
        cells = [esc(label)]
        for channel in NOTIF_CHANNELS:
            enabled = preferences["matrix"][cat][channel]
            forced = cat == "securite" and channel == "interne"
            cells.append(
                f'<input type="checkbox" '
                f'name="pref_{esc(cat)}_{esc(channel)}" value="1"'
                f'{" checked" if enabled else ""}'
                f'{" disabled" if forced else ""}'
                f' aria-label="{esc(label)} — '
                f'{esc(NOTIF_CHANNELS[channel])}">'
                + (' <span class="muted">(toujours actif)</span>'
                   if forced else ""))
        pref_rows.append(cells)
    settings = preferences["settings"]
    prefs_form = (
        '<section class="card"><h2>Préférences par catégorie et '
        "canal</h2>"
        '<form method="post" action="/v75/notifications/preferences">'
        f"{_csrf(csrf)}"
        + _table(["Catégorie", NOTIF_CHANNELS["interne"],
                  NOTIF_CHANNELS["resume"]], pref_rows, "")
        + '<p><button class="btn" type="submit">Enregistrer les '
          "préférences</button></p>"
          '<p class="muted">Canal interne : notification immédiate '
          "dans ce centre (différée pendant vos heures calmes, sauf "
          "sécurité). Canal résumé : mise en file, agrégée une fois "
          "par jour dans le résumé quotidien.</p></form></section>")
    quiet_form = (
        '<section class="card"><h2>Heures calmes</h2>'
        '<form method="post" action="/v75/notifications/heures-calmes">'
        f"{_csrf(csrf)}"
        f'<p><label>Début <input name="quiet_start" type="time" '
        f'value="{esc(settings["quiet_start"])}"></label> '
        f'<label>Fin <input name="quiet_end" type="time" '
        f'value="{esc(settings["quiet_end"])}"></label></p>'
        f'<p><label>Décalage UTC (minutes, ex. 60 pour Paris en '
        f'hiver) <input name="utc_offset_minutes" type="number" '
        f'min="-720" max="840" '
        f'value="{esc(settings["utc_offset_minutes"])}"></label> '
        f'<label>Heure du résumé <input name="digest_hour" '
        f'type="number" min="0" max="23" '
        f'value="{esc(settings["digest_hour"])}"></label></p>'
        '<p><button class="btn" type="submit">Enregistrer les '
        "heures calmes</button></p>"
        '<p class="muted">Laissez début et fin vides pour '
        "désactiver. Pendant les heures calmes, les notifications "
        "internes sont différées (la sécurité passe toujours).</p>"
        "</form></section>")
    return (_head("Centre de notifications unifié",
                  f"{center['unread']} non lue(s), anciennes "
                  "notifications et nouvelles réunies, préférences "
                  "fines par catégorie et par canal.",
                  notice, error)
            + filter_form + actions
            + '<section class="card"><h2>Notifications</h2>'
            + _table(["Catégorie", "Contenu", "État", "Quand", ""],
                     rows,
                     "Aucune notification pour ce filtre, Votre "
                     "Majesté.")
            + "</section>" + prefs_form + quiet_form)


# ------------------------------------------------------------- versions
def versions_page(user, csrf, documents, detail=None, diff=None,
                  notice="", error=""):
    """Versions de documents riches, restauration et comparaison."""
    rows = []
    for doc in documents:
        rows.append([
            f'<a href="/v75/versions?document={esc(doc["id"])}">'
            f"{esc(doc['title'])}</a>",
            esc(doc["owner_name"]), esc(doc["visibility"]),
            esc(f"v{doc['version']}"),
            esc(f"{doc['versions']} version(s)"),
            esc(doc["updated_at"][:16].replace("T", " "))])
    page = (_head("Versions de documents",
                  "Historique des documents riches : comparaison "
                  "ligne à ligne et restauration sans effacer "
                  "l'historique.", notice, error)
            + '<section class="card"><h2>Documents versionnés</h2>'
            + _table(["Titre", "Propriétaire", "Visibilité",
                      "Actuelle", "Historique", "Modifié"], rows,
                     "Aucun document riche accessible pour le "
                     "moment.")
            + "</section>")
    if detail:
        document = detail["document"]
        version_rows = []
        for version in detail["versions"]:
            restore = ""
            if document["is_owner"] and \
                    version["version"] != document["version"]:
                restore = (
                    '<form method="post" '
                    'action="/v75/versions/restaurer">'
                    f"{_csrf(csrf)}"
                    f'<input type="hidden" name="document_id" '
                    f'value="{esc(document["id"])}">'
                    f'<input type="hidden" name="version" '
                    f'value="{esc(version["version"])}">'
                    '<button class="btn ghost small" type="submit">'
                    "Restaurer</button></form>")
            version_rows.append([
                esc(f"v{version['version']}"),
                esc(version["title"]), esc(version["created_by"]),
                esc(version["created_at"][:16].replace("T", " ")),
                esc(f"{version['body_chars']} caractères"), restore])
        version_options = _options(
            [(v["version"], f"v{v['version']}")
             for v in detail["versions"]])
        page += (
            f'<section class="card"><h2>{esc(document["title"])} — '
            f'historique</h2>'
            + _table(["Version", "Titre", "Par", "Quand", "Taille",
                      ""], version_rows, "Aucune version.")
            + '<form method="get" action="/v75/versions">'
              f'<input type="hidden" name="document" '
              f'value="{esc(document["id"])}">'
              f'<label>Comparer <select name="de">'
              f"{version_options}</select></label> "
              f'<label>à <select name="vers">{version_options}'
              "</select></label> "
              '<button class="btn" type="submit">Comparer</button>'
              "</form>"
              '<p class="muted">La restauration crée une nouvelle '
              "version au contenu choisi ; rien n'est effacé.</p>"
              "</section>")
    if diff:
        page += diff_html(diff)
    return page


def diff_html(diff):
    """Diff visuel échappé : + ajout, − suppression, contexte."""
    rows = []
    symbols = {"ajout": "+", "suppression": "−", "egal": " "}
    classes = {"ajout": "diff-add", "suppression": "diff-del",
               "egal": "diff-eq"}
    for line in diff["lines"]:
        rows.append(
            # Type inconnu (donnée future/corrompue) : ligne de
            # contexte plutôt qu'un plantage de toute la page.
            f'<tr class="{classes.get(line["type"], "diff-eq")}">'
            f'<td class="muted">{esc(line["old_no"] or "")}</td>'
            f'<td class="muted">{esc(line["new_no"] or "")}</td>'
            f'<td aria-hidden="true">{symbols.get(line["type"], " ")}</td>'
            f"<td><code>{esc(line['text'])}</code></td></tr>")
    truncated = ('<p class="muted">Comparaison bornée : document '
                 "tronqué pour l'affichage.</p>"
                 if diff["truncated"] else "")
    title_note = ""
    if diff["title_changed"]:
        title_note = (f'<p>Titre : « {esc(diff["old_title"])} » → '
                      f'« {esc(diff["new_title"])} »</p>')
    return (
        f'<section class="card"><h2>Comparaison v'
        f'{esc(diff["old_version"])} → v{esc(diff["new_version"])}'
        "</h2>"
        f'<p>{esc(diff["additions"])} ajout(s), '
        f'{esc(diff["deletions"])} suppression(s), '
        f'{esc(diff["unchanged"])} ligne(s) inchangée(s).</p>'
        + title_note + truncated
        + '<table class="diff"><thead><tr><th>Avant</th>'
          "<th>Après</th><th></th><th>Ligne</th></tr></thead>"
          f"<tbody>{''.join(rows)}</tbody></table></section>")


# --------------------------------------------------------------- modèles
def templates_page(user, csrf, templates, notice="", error=""):
    """Modèles de documents et décrets : liste et création."""
    rows = []
    for template in templates:
        rows.append([
            f'<a href="/v75/modeles/{esc(template["id"])}">'
            f"{esc(template['name'])}</a>",
            esc(TEMPLATE_KINDS.get(template["kind"],
                                   template["kind"])),
            esc(template["owner_name"]), esc(template["visibility"]),
            esc(", ".join("{{" + v + "}}"
                          for v in template["variables"]) or "—"),
            esc(template["updated_at"][:16].replace("T", " "))])
    create = (
        '<section class="card"><h2>Nouveau modèle</h2>'
        '<form method="post" action="/v75/modeles">'
        f"{_csrf(csrf)}"
        '<p><label>Type <select name="kind">'
        + _options(TEMPLATE_KINDS.items())
        + '</select></label> '
          '<label>Nom <input name="name" required maxlength="160">'
          "</label> "
          '<label>Visibilité <select name="visibility">'
          '<option value="privé">privé</option>'
          '<option value="partagé">partagé</option></select></label>'
          "</p>"
          '<p><label>Corps du modèle (variables {{nom}} en '
          "minuscules)<br>"
          '<textarea name="body" rows="10" cols="80" required '
          'placeholder="Par décret impérial, {{beneficiaire}} est '
          'nommé {{fonction}} à compter du {{date}}."></textarea>'
          "</label></p>"
          '<p><button class="btn" type="submit">Créer le modèle'
          "</button></p></form></section>")
    return (_head("Modèles de documents et de décrets",
                  "Variables {{...}} validées, aperçu avant "
                  "génération ; un décret généré est numéroté "
                  "DEC-AAAA-NNN (permission official.manage).",
                  notice, error)
            + '<section class="card"><h2>Modèles accessibles</h2>'
            + _table(["Nom", "Type", "Propriétaire", "Visibilité",
                      "Variables", "Modifié"], rows,
                     "Aucun modèle pour le moment : créez le premier "
                     "ci-dessous.")
            + "</section>" + create)


def template_page(user, csrf, template, preview=None, notice="",
                  error=""):
    """Un modèle : corps, aperçu, génération, modification si propriétaire."""
    var_inputs = "".join(
        f'<p><label>{esc(variable)} '
        f'<input name="var_{esc(variable)}" maxlength="2000" '
        f'required></label></p>'
        for variable in template["variables"])
    preview_html = ""
    if preview is not None:
        preview_html = (
            '<section class="card"><h2>Aperçu (aucune écriture)</h2>'
            f"<pre>{esc(preview['rendered'])}</pre></section>")
    edit = ""
    if template["is_owner"]:
        edit = (
            '<section class="card"><h2>Modifier le modèle</h2>'
            f'<form method="post" '
            f'action="/v75/modeles/{esc(template["id"])}/modifier">'
            f"{_csrf(csrf)}"
            '<p><label>Type <select name="kind">'
            + _options(TEMPLATE_KINDS.items(), template["kind"])
            + '</select></label> '
              f'<label>Nom <input name="name" required '
              f'maxlength="160" value="{esc(template["name"])}">'
              "</label> "
              '<label>Visibilité <select name="visibility">'
            + _options([("privé", "privé"), ("partagé", "partagé")],
                       template["visibility"])
            + "</select></label></p>"
              '<p><label>Corps<br><textarea name="body" rows="10" '
              f'cols="80" required>{esc(template["body"])}'
              "</textarea></label></p>"
              '<p><button class="btn" type="submit">Enregistrer'
              "</button></p></form>"
              f'<form method="post" '
              f'action="/v75/modeles/{esc(template["id"])}/supprimer">'
              f"{_csrf(csrf)}"
              '<button class="btn ghost" type="submit">Supprimer le '
              "modèle</button></form></section>")
    return (_head(f"Modèle — {template['name']}",
                  f"Type : {TEMPLATE_KINDS.get(template['kind'], template['kind'])}"
                  f" · propriétaire : {template['owner_name']} · "
                  f"visibilité : {template['visibility']}.",
                  notice, error)
            + f'<section class="card"><h2>Corps du modèle</h2>'
              f"<pre>{esc(template['body'])}</pre></section>"
            + '<section class="card"><h2>Aperçu et génération</h2>'
              f'<form method="post" '
              f'action="/v75/modeles/{esc(template["id"])}/apercu">'
              f"{_csrf(csrf)}{var_inputs}"
              '<p><button class="btn ghost" type="submit">Aperçu'
              "</button></p></form>"
              f'<form method="post" '
              f'action="/v75/modeles/{esc(template["id"])}/generer">'
              f"{_csrf(csrf)}{var_inputs}"
              '<p><label>Titre du document généré '
              '<input name="title" maxlength="200"></label> '
              '<label>Destinataire (décret) '
              '<input name="recipient" maxlength="200"></label></p>'
              '<p><button class="btn" type="submit">Générer'
              "</button></p>"
              '<p class="muted">Document : créé en document riche '
              "versionné. Décret : document officiel numéroté, "
              "réservé à official.manage.</p></form></section>"
            + preview_html + edit)


# ------------------------------------------------------------ signatures
def signatures_page(user, csrf, circuits, officials, users,
                    can_create, notice="", error=""):
    """Circuits de signature ouverts et ouverture d'un nouveau circuit."""
    rows = []
    for circuit in circuits:
        rows.append([
            f'<a href="/v75/signatures/{esc(circuit["id"])}">'
            f"{esc(circuit['document_number'])}</a>",
            esc(circuit["document_title"] or ""),
            _badge(circuit["status"]),
            esc(f"{circuit['steps_signed']}/{circuit['steps_total']}"
                " signature(s)"),
            esc(circuit["created_at"][:16].replace("T", " "))])
    create = ""
    if can_create:
        official_options = _options(
            [(o["id"], f"{o['number']} — {o['title']}")
             for o in officials])
        signer_options = '<option value="">— aucun —</option>' \
            + _options(
                [(u["id"], f"{u['display_name']} ({u['role']})")
                 for u in users])
        signer_selects = "".join(
            f'<p><label>Signataire {position} '
            f'<select name="signer_{position}">{signer_options}'
            "</select></label></p>"
            for position in range(1, 6))
        create = (
            '<section class="card"><h2>Ouvrir un circuit de '
            "signature</h2>"
            '<form method="post" action="/v75/signatures">'
            f"{_csrf(csrf)}"
            '<p><label>Document officiel <select name="document_id">'
            + official_options + "</select></label></p>"
            + signer_selects
            + '<p><label>Ou identifiants dans l\'ordre exact, '
              'séparés par des virgules (prioritaire) '
              '<input name="signer_order" placeholder="3, 5, 2">'
              "</label></p>" 
            '<p><button class="btn" type="submit">Ouvrir le circuit'
            "</button></p>"
            '<p class="muted">Chaque signataire est notifié à son '
            "tour. Si le document est modifié après l'ouverture, la "
            "signature est bloquée (empreinte SHA-256).</p>"
            "</form></section>")
    return (_head("Signatures multiples",
                  "Circuits de signature ordonnés sur les documents "
                  "officiels : état, tour de chacun, refus motivé.",
                  notice, error)
            + '<section class="card"><h2>Circuits</h2>'
            + _table(["Document", "Titre", "État", "Avancement",
                      "Ouvert le"], rows,
                     "Aucun circuit de signature pour le moment.")
            + "</section>" + create)


def signature_page(user, csrf, circuit, notice="", error=""):
    """Un circuit : signataires dans l'ordre, signer ou refuser motivé."""
    rows = []
    for step in circuit["steps"]:
        detail = ""
        if step["status"] == "signe":
            detail = esc(step["signed_at"][:16].replace("T", " "))
        elif step["status"] == "refuse":
            detail = esc("Motif : " + step["refusal_reason"])
        rows.append([esc(step["position"]),
                     esc(f"{step['display_name']} ({step['role']})"),
                     _badge(step["status"]), detail])
    actions = ""
    if circuit["can_act"]:
        actions = (
            '<section class="card"><h2>Votre signature est '
            "attendue</h2>"
            f'<form method="post" '
            f'action="/v75/signatures/{esc(circuit["id"])}/signer">'
            f"{_csrf(csrf)}"
            '<button class="btn" type="submit">Signer ce document'
            "</button></form>"
            f'<form method="post" '
            f'action="/v75/signatures/{esc(circuit["id"])}/refuser">'
            f"{_csrf(csrf)}"
            '<p><label>Motif du refus (obligatoire, visible des '
            'participants)<br><textarea name="reason" rows="3" '
            'cols="70" required></textarea></label></p>'
            '<button class="btn ghost" type="submit">Refuser avec '
            "motif</button></form></section>")
    if circuit["can_cancel"]:
        actions += (
            f'<form method="post" '
            f'action="/v75/signatures/{esc(circuit["id"])}/annuler">'
            f"{_csrf(csrf)}"
            '<button class="btn ghost" type="submit">Annuler le '
            "circuit</button></form>")
    return (_head(f"Circuit — {circuit['document_number']}",
                  f"{circuit['document_title'] or ''} · ouvert par "
                  f"{circuit['creator_name']} · état : "
                  f"{_STATUS_LABELS.get(circuit['status'], circuit['status'])}.",
                  notice, error)
            + '<section class="card"><h2>Signataires, dans '
              "l'ordre</h2>"
            + _table(["Étape", "Signataire", "État", "Détail"],
                     rows, "Aucun signataire.")
            + "</section>" + actions)


# ----------------------------------------------------------- délégations
def delegations_page(user, csrf, delegations, users, delegable,
                     can_create, notice="", error=""):
    """Délégations temporaires de permissions, révocables à tout moment."""
    rows = []
    for delegation in delegations:
        revoke = ""
        if delegation["state"] == "active" and \
                delegation["grantor_id"] == user.id:
            revoke = (
                '<form method="post" '
                'action="/v75/delegations/revoquer">'
                f"{_csrf(csrf)}"
                f'<input type="hidden" name="delegation_id" '
                f'value="{esc(delegation["id"])}">'
                '<button class="btn ghost small" type="submit">'
                "Révoquer</button></form>")
        rows.append([
            esc(delegation["permission"]),
            esc(delegation["grantor_name"]),
            esc(f"{delegation['grantee_name']} "
                f"({delegation['grantee_role']})"),
            _badge(delegation["state"]),
            esc(delegation["expires_at"][:16].replace("T", " ")
                + " UTC"),
            revoke])
    create = ""
    if can_create:
        user_options = _options(
            [(u["id"], f"{u['display_name']} ({u['role']})")
             for u in users if u["role"] != "EMPEREUR"
             and u["id"] != user.id])
        permission_options = _options(
            [(p, p) for p in delegable])
        create = (
            '<section class="card"><h2>Déléguer temporairement</h2>'
            '<form method="post" action="/v75/delegations">'
            f"{_csrf(csrf)}"
            '<p><label>Bénéficiaire <select name="grantee_id">'
            + user_options + "</select></label> "
            '<label>Permission <select name="permission">'
            + permission_options + "</select></label> "
            '<label>Durée (heures, 1 à 720) '
            '<input name="hours" type="number" min="1" max="720" '
            'value="24" required></label></p>'
            '<p><label>Raison (facultative, non journalisée) '
            '<input name="reason" maxlength="300"></label></p>'
            '<p><button class="btn" type="submit">Déléguer</button>'
            "</p>"
            '<p class="muted">Jamais vers l\'EMPEREUR, jamais une '
            "permission que votre rôle ne détient pas, jamais les "
            "permissions sensibles (comptes, coffre, OVERDRIVE, "
            "délégation elle-même…). Révocation à tout moment, "
            "expiration automatique.</p></form></section>")
    return (_head("Délégations temporaires de permissions",
                  "Délégations bornées, révocables et auditées ; "
                  "aucune élévation au-delà de vos propres droits.",
                  notice, error)
            + '<section class="card"><h2>Délégations</h2>'
            + _table(["Permission", "Délégant", "Bénéficiaire",
                      "État", "Expire le", ""], rows,
                     "Aucune délégation pour le moment.")
            + "</section>" + create)


# ---------------------------------------------------------------- journal
def changelog_page(user, csrf, entries, object_type="",
                   object_id="", notice="", error=""):
    """Journal des changements par objet, sans jamais les valeurs."""
    rows = [[esc(entry["created_at"][:16].replace("T", " ")),
             esc(entry["actor_username"] or "système"),
             esc(entry["object_type"]),
             esc(entry["object_id"]),
             esc(entry["action"]),
             esc(", ".join(entry["fields"]) or "—")]
            for entry in entries]
    type_options = '<option value="">Tous les types</option>' \
        + _options([(t, t) for t in sorted(OBJECT_TYPES)],
                   object_type)
    filter_form = (
        '<form method="get" action="/v75/journal">'
        '<label>Type d\'objet <select name="type">'
        + type_options + "</select></label> "
        f'<label>Identifiant <input name="id" '
        f'value="{esc(object_id)}"></label> '
        '<button class="btn ghost small" type="submit">Filtrer'
        "</button></form>")
    return (_head("Journal des changements par objet",
                  "Qui, quoi, quand et champs modifiés — jamais les "
                  "valeurs. Sans la vue globale, vous ne voyez que "
                  "vos propres actions.", notice, error)
            + filter_form
            + '<section class="card"><h2>Changements</h2>'
            + _table(["Quand", "Qui", "Objet", "Id", "Action",
                      "Champs modifiés"], rows,
                     "Aucun changement journalisé pour ce filtre.")
            + "</section>")


# ------------------------------------------------------------ statistiques
def statistics_page(user, csrf, stats, can_global, notice="",
                    error=""):
    """Statistiques d'usage agrégées depuis le journal d'audit."""
    def rows_of(pairs):
        """Aide locale : voir le contexte de la fonction englobante."""
        return [[esc(label), esc(n)] for label, n in pairs]

    scope_options = _options(
        [("own", "Mes actions")] +
        ([("global", "Tout l'Empire")] if can_global else []),
        stats["scope"])
    filter_form = (
        '<form method="get" action="/v75/statistiques">'
        '<label>Période (jours) <input name="jours" type="number" '
        f'min="1" max="365" value="{esc(stats["days"])}"></label> '
        '<label>Portée <select name="portee">'
        + scope_options + "</select></label> "
        '<button class="btn ghost small" type="submit">Calculer'
        "</button></form>")
    actor_section = ""
    if stats["scope"] == "global":
        actor_section = (
            '<section class="card"><h2>Par acteur</h2>'
            + _table(["Acteur", "Actions"],
                     rows_of([(r["actor_username"], r["n"])
                              for r in stats["by_actor"]]),
                     "Aucune action sur la période.")
            + "</section>")
    return (_head("Statistiques d'usage",
                  # _head échappe déjà le sous-titre : ne pas
                  # échapper ici, sinon double échappement visible.
                  f"Agrégats réels du journal d'audit depuis le "
                  f"{stats['since']} : {stats['total']} "
                  f"action(s), {stats['distinct_actors']} "
                  "acteur(s) distinct(s). Aucun contenu n'est lu.",
                  notice, error)
            + filter_form
            + '<section class="card"><h2>Par événement</h2>'
            + _table(["Événement", "Nombre"],
                     rows_of([(r["event"], r["n"])
                              for r in stats["by_event"]]),
                     "Aucune action sur la période.")
            + '</section><section class="card"><h2>Par famille</h2>'
            + _table(["Famille", "Nombre"],
                     rows_of([(r["category"], r["n"])
                              for r in stats["by_category"]]),
                     "Aucune action sur la période.")
            + '</section><section class="card"><h2>Par jour</h2>'
            + _table(["Jour", "Actions"],
                     rows_of([(r["day"], r["n"])
                              for r in stats["by_day"]]),
                     "Aucune action sur la période.")
            + "</section>" + actor_section)
