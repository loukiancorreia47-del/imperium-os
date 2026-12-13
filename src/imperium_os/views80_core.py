"""Pages/fragments V8 domaine A — cœur de données + graphiques.

Même contrat que views75 : corps de page HTML (layout par web.py),
échappement systématique via ``views.esc``, aucune ressource externe,
aucun attribut ``style`` (CSP V7.5 sans ``style-src-attr``), français
avec vouvoiement, formulaires POST avec jeton CSRF.

Graphique : ``bar_chart_svg`` rend un histogramme SVG serveur depuis
``empire80_core.chart_payload`` — attributs de présentation SVG
uniquement (``fill="currentColor"``, opacités), ``role="img"`` +
``<title>``/``<desc>`` pour l'accessibilité, et tableau de données
équivalent en repli (``chart_table``). Aucun JavaScript requis.

En clair : graphiques du tableau de bord, archive chiffrée, délégations et écran mural.
"""
from __future__ import annotations

from .empire80_core import WALL_DENSITIES, WALL_PANELS80
from .views import esc

NAV80_CORE = (
    ("/v80", "Centre V8"),
    ("/v80/archives-froides", "Archive froide chiffrée"),
    ("/v80/delegations", "Délégations"),
    ("/v80/journal", "Journal instrumenté"),
    ("/v80/mural", "Écran mural"),
    ("/v80/graphiques", "Graphiques"),
)

_STATE_LABELS = {"active": "active", "future": "future",
                 "expiree": "expirée", "revoquee": "révoquée"}


def _alerts(notice="", error=""):
    html = ""
    if error:
        html += f'<div class="alert err" role="alert">{esc(error)}</div>'
    if notice:
        html += f'<div class="alert ok" role="status">{esc(notice)}</div>'
    return html


def _csrf(csrf):
    return f'<input type="hidden" name="csrf" value="{esc(csrf)}">'


# Titre de page -> libellé de navigation : les titres sont plus
# longs que les libellés, l'égalité stricte ne marquait jamais la
# page courante pour les lecteurs d'écran (aria-current absent).
_NAV_CURRENT = {
    "Délégations temporaires": "Délégations",
    "Journal des changements instrumenté": "Journal instrumenté",
    "Écran mural — configuration persistée": "Écran mural",
}


def _head(title, sub, notice="", error=""):
    current = _NAV_CURRENT.get(title, title)
    links = "".join(
        f'<a class="v80-sousnav-lien" href="{esc(path)}"'
        f'{" aria-current=\"page\"" if label == current else ""}>'
        f'{esc(label)}</a>'
        for path, label in NAV80_CORE)
    return (f'<div class="kicker">IMPERIUM OS V8</div>'
            f"<h1>{esc(title)}</h1>"
            f'<p class="sub">{esc(sub)}</p>'
            f'<nav class="v80-sousnav" aria-label="Sections V8">'
                f'{links}</nav>'
            + _alerts(notice, error))


# Contrat : les cellules arrivent DÉJÀ échappées (ou en HTML
# de confiance : badge, formulaire). Échapper ici doublerait
# l'échappement et casserait ces fragments volontaires.
def _table(headers, rows, empty, caption="Tableau de données"):
    if not rows:
        return f'<p class="muted">{esc(empty)}</p>'
    head = "".join(f'<th scope="col">{esc(h)}</th>' for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row)
                   + "</tr>" for row in rows)
    return (f'<div class="table-wrap" tabindex="0" role="region" '
            f'aria-label="{esc(caption)}"><table>'
            f"<caption>{esc(caption)}</caption>"
            f"<thead><tr>{head}</tr></thead>"
            f"<tbody>{body}</tbody></table></div>")


# ------------------------------------------------------------ graphique
def bar_chart_svg(payload, title="Graphique", width=720, height=240):
    """Histogramme SVG serveur, CSP-safe (aucun style inline).

    ``payload`` : sortie de ``empire80_core.chart_payload``. Une seule
    série est tracée en barres (la première) ; les autres restent dans
    le tableau équivalent. Échelle linéaire depuis 0, valeur maximale
    annotée, étiquettes espacées pour rester lisibles."""
    if not isinstance(payload, dict):
        payload = {}
    labels = payload.get("labels") or []
    datasets = payload.get("datasets") or []
    if not isinstance(labels, (list, tuple)):
        labels = []
    if not isinstance(datasets, (list, tuple)):
        datasets = []
    first = datasets[0] if datasets and isinstance(datasets[0], dict) else {}
    raw = first.get("data") or []
    data = []
    if isinstance(raw, (list, tuple)):
        for value in list(raw)[:366]:
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                number = 0.0
            if number != number or number in (float("inf"),
                                               float("-inf")):
                number = 0.0
            data.append(max(-1e15, min(1e15, number)))
    labels = list(labels)[:366]
    series_label = first.get("label", "")
    try:
        width = max(320, min(1200, int(width)))
    except (TypeError, ValueError, OverflowError):
        width = 720
    try:
        height = max(160, min(480, int(height)))
    except (TypeError, ValueError, OverflowError):
        height = 240
    top, bottom, left, right = 28, 34, 44, 12
    plot_w = width - left - right
    plot_h = height - top - bottom
    peak = max(data) if data else 0
    scale = (plot_h / peak) if peak else 0
    count = max(1, len(data))
    slot = plot_w / count
    bar_w = max(2.0, min(48.0, slot * 0.72))
    step = max(1, (count + 11) // 12)     # ≤ 12 étiquettes visibles
    parts = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" '
        f'role="img" aria-label="{esc(title)}">',
        f"<title>{esc(title)}</title>",
        f"<desc>{esc(series_label)} : {len(data)} valeurs, "
        f"maximum {esc(peak)}, total "
        f"{esc(first.get('total', sum(data)))}.</desc>",
        f'<line x1="{left}" y1="{top + plot_h}" x2="{width - right}" '
        f'y2="{top + plot_h}" stroke="currentColor" '
        f'stroke-opacity="0.35"/>',
        f'<text x="{left - 6}" y="{top + 4}" text-anchor="end" '
        f'fill="currentColor" font-size="11">{esc(peak)}</text>',
        f'<text x="{left - 6}" y="{top + plot_h}" text-anchor="end" '
        f'fill="currentColor" font-size="11">0</text>',
    ]
    for index, value in enumerate(data):
        # Échelle depuis 0 : une valeur négative reste à l'axe
        # (hauteur 0, valeur réelle dans le <title>) au lieu d'un
        # rectangle dessiné hors du viewBox, invisible et faux.
        bar_h = max(0.0, value) * scale
        x = left + index * slot + (slot - bar_w) / 2
        y = top + plot_h - bar_h
        label = labels[index] if index < len(labels) else ""
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" '
            f'height="{max(bar_h, 1.0 if value else 0):.1f}" '
            f'fill="currentColor" fill-opacity="0.75">'
            f"<title>{esc(label)} : {esc(value)}</title></rect>")
        if index % step == 0:
            parts.append(
                f'<text x="{left + index * slot + slot / 2:.1f}" '
                f'y="{height - 12}" text-anchor="middle" '
                f'fill="currentColor" font-size="11">'
                f"{esc(label)}</text>")
    parts.append("</svg>")
    return "".join(parts)


def chart_table(payload, caption="Données du graphique"):
    """Équivalent tabulaire accessible du graphique (toutes séries)."""
    # Même tolérance que bar_chart_svg : payload sale = tableau
    # vide honnête, jamais un plantage de la page graphiques.
    if not isinstance(payload, dict):
        payload = {}
    labels = payload.get("labels") or []
    datasets = payload.get("datasets") or []
    if not isinstance(labels, (list, tuple)):
        labels = []
    if not isinstance(datasets, (list, tuple)):
        datasets = []
    datasets = [d for d in datasets if isinstance(d, dict)]
    rows = []
    for index, label in enumerate(list(labels)[:366]):
        row = [esc(label)]
        for dataset in datasets:
            data = dataset.get("data") or []
            if not isinstance(data, (list, tuple)):
                data = []
            row.append(esc(data[index] if index < len(data) else 0))
        rows.append(row)
    return (f"<details><summary>{esc(caption)}</summary>"
            + _table([""] + [d.get("label", "") for d in datasets],
                     rows, "Aucune donnée.")
            + "</details>")


def charts_page(user, csrf, data, notice="", error=""):
    """Page graphiques du tableau de bord (données empire80_core)."""
    activity = data.get("activity") or {}
    delegations = data.get("delegations_by_state") or {}
    index = data.get("search_index_by_source") or {}
    chain = data.get("change_chain") or {}
    chain_text = ("chaîne du journal intacte "
                  f"({chain.get('entries', 0)} entrées)"
                  if chain.get("ok") else
                  "CHAÎNE DU JOURNAL ROMPUE à l'entrée "
                  f"{chain.get('broken_at')}")
    return (
        _head("Graphiques", "Activité, délégations et index de "
              f"recherche sur {data.get('days', 30)} jours — "
              "compteurs uniquement, aucun contenu.", notice, error)
        + '<section class="card"><h2>Activité par jour</h2>'
        + bar_chart_svg(activity, "Activité par jour")
        + chart_table(activity)
        + '</section><section class="card"><h2>Délégations par '
          "état</h2>"
        + bar_chart_svg(delegations, "Délégations par état")
        + chart_table(delegations)
        + '</section><section class="card"><h2>Index de recherche '
          "par source</h2>"
        + bar_chart_svg(index, "Documents indexés par source")
        + chart_table(index)
        + f'<p class="muted">Configurations murales persistées : '
          f"{esc(data.get('wall_configs_persisted', 0))} · "
          f"{esc(chain_text)}.</p></section>")


# ------------------------------------------------------------ pages cœur
def cold_archive_page(user, csrf, notice="", error=""):
    """Archive froide chiffrée : EMPEREUR seul (revérifié serveur)."""
    return (
        _head("Archive froide chiffrée",
              "Export chiffré authentifié réservé à Sa Majesté "
              "Impériale. Le mot de passe n'est jamais stocké : "
              "perdu, l'archive est perdue.", notice, error)
        + '<section class="card"><h2>Exporter</h2>'
          '<form method="post" action="/v80/archives-froides/export">'
        + _csrf(csrf)
        + '<label>Mot de passe d\'archive (12 caractères minimum) '
          '<input type="password" name="password" '
          'autocomplete="new-password" required minlength="12">'
          "</label>"
          '<label>Confirmation <input type="password" '
          'name="password_confirm" autocomplete="new-password" '
          'required minlength="12"></label>'
          '<button class="btn" type="submit">Exporter l\'archive '
          "chiffrée</button></form></section>"
          '<section class="card"><h2>Vérifier / restaurer</h2>'
          '<form method="post" enctype="multipart/form-data" '
          'action="/v80/archives-froides/import">'
        + _csrf(csrf)
        + '<label>Archive chiffrée <input type="file" name="archive" '
          'required></label>'
          '<label>Mot de passe <input type="password" '
          'name="password" autocomplete="current-password" required>'
          "</label>"
          '<label><input type="checkbox" name="restore" value="1"> '
          "Restaurer en base séparée après vérification</label>"
          '<button class="btn" type="submit">Vérifier</button>'
          "</form>"
          '<p class="muted">Aucune métadonnée de contenu ne figure '
          "en clair dans le fichier : ni tables, ni auteur, ni "
          "manifeste. Altération ou mauvais mot de passe : refus "
          "générique, rien n'est écrit.</p></section>")


def delegations80_page(user, csrf, delegations, users, delegable,
                       notice="", error=""):
    """Délégations V8 : création par cases à cocher et révocation."""
    rows = []
    for d in delegations:
        revoke = ""
        if d["state"] in ("active", "future") and (
                d["grantor_id"] == user.id
                or getattr(user, "role", "") == "EMPEREUR"):
            revoke = (
                '<form method="post" action="/v80/delegations/'
                f'{esc(d["id"])}/revoquer">' + _csrf(csrf)
                + f'<button class="btn ghost" type="submit" '
                  f'aria-label="Révoquer la délégation {esc(d["id"])} '
                  f'pour {esc(d.get("grantee_name", ""))}">'
                  "Révoquer</button></form>")
        rows.append([
            esc(d["id"]), esc(d.get("grantor_name", "")),
            esc(d.get("grantee_name", "")),
            esc(", ".join(d.get("permissions") or [])),
            esc(_STATE_LABELS.get(d["state"], d["state"])),
            esc(str(d["expires_at"])[:16].replace("T", " ")), revoke])
    user_options = "".join(
        f'<option value="{esc(u["id"])}">{esc(u["username"])} '
        f'({esc(u["role"])})</option>' for u in users
        if u.get("role") != "EMPEREUR" and u.get("id") != user.id)
    # Cases à cocher permission_<nom> : le parseur de formulaires
    # ne conserve qu'une valeur par champ (multi-select perdrait
    # les permissions suivantes).
    perm_options = "".join(
        f'<label><input type="checkbox" name="permission_{esc(p)}" '
        f'value="1"> {esc(p)}</label>'
        for p in delegable)
    return (
        _head("Délégations temporaires",
              "Sous-ensemble de vos permissions de rôle, expiration "
              "bornée, révocable, audité. Aucune escalade, aucune "
              "chaîne, jamais le rôle EMPEREUR.", notice, error)
        + '<section class="card"><h2>Nouvelle délégation</h2>'
          '<form method="post" action="/v80/delegations">'
        + _csrf(csrf)
        + f'<label>Bénéficiaire <select name="grantee_id" required>'
          f"{user_options}</select></label>"
          f'<fieldset><legend>Permissions</legend>{perm_options}'
          "</fieldset>"
          '<label>Durée (heures, 1 à 720) <input type="number" '
          'name="hours" min="1" max="720" value="24" required>'
          "</label>"
          '<label>Motif (optionnel) <input type="text" '
          'name="reason" maxlength="300"></label>'
          '<button class="btn" type="submit">Déléguer</button>'
          "</form></section>"
          '<section class="card"><h2>Délégations</h2>'
        + _table(["#", "Délégant", "Bénéficiaire", "Permissions",
                  "État", "Expiration (UTC)", ""], rows,
                 "Aucune délégation.")
        + "</section>")


def changelog80_page(user, csrf, entries, notice="", error=""):
    """Journal des changements instrumenté, champs modifiés listés."""
    rows = [[esc(e["id"]), esc(str(e["created_at"])[:16]
                                 .replace("T", " ")),
             esc(e["actor_username"]), esc(e["action"]),
             esc(f"{e['object_type']}:{e['object_id']}"),
             esc(", ".join(e.get("fields") or []))]
            for e in entries]
    return (
        _head("Journal des changements instrumenté",
              "Avant/après expurgés des secrets, chaîne de hachage "
              "vérifiable.", notice, error)
        + '<section class="card">'
        + _table(["#", "Quand (UTC)", "Acteur", "Action", "Objet",
                  "Champs modifiés"], rows, "Aucun changement journalisé.")
        + "</section>")


def wall_config_page(user, csrf, config, notice="", error=""):
    """Configuration persistée de l'écran mural et réinitialisation."""
    panels = set(config.get("panels") or [])
    panel_boxes = "".join(
        f'<label><input type="checkbox" name="panel_{esc(p)}" '
        f'value="1"{" checked" if p in panels else ""}> '
        f"{esc(p)}</label>" for p in WALL_PANELS80)
    density_options = "".join(
        f'<option value="{esc(d)}"'
        f'{" selected" if config.get("density") == d else ""}>'
        f"{esc(d)}</option>" for d in WALL_DENSITIES)

    def checked(name):
        """Aide locale : voir le contexte de la fonction englobante."""
        return " checked" if config.get(name) else ""

    persisted = ("Configuration persistée, mise à jour le "
                 + esc(str(config.get("updated_at", ""))[:16]
                       .replace("T", " ")) + " (UTC)."
                 if config.get("persisted") else
                 "Aucune configuration persistée : valeurs par défaut.")
    return (
        _head("Écran mural — configuration persistée",
              "Votre configuration est conservée en base et "
              "réappliquée à chaque ouverture de /wall.", notice, error)
        + f'<p class="muted">{persisted}</p>'
          '<section class="card"><form method="post" '
          'action="/v80/mural">'
        + _csrf(csrf)
        + '<input type="hidden" name="configured" value="1">'
          f'<label><input type="checkbox" name="rotation" value="1"'
          f'{checked("rotation")}> Rotation automatique</label>'
          '<label>Intervalle (secondes, 5 à 120) '
          f'<input type="number" name="interval" min="5" max="120" '
          f'value="{esc(config.get("interval", 15))}"></label>'
          f"<fieldset><legend>Panneaux</legend>{panel_boxes}</fieldset>"
          '<label><input type="checkbox" name="alerte_visuelle" '
          f'value="1"{checked("alerte_visuelle")}> Alerte visuelle'
          "</label>"
          '<label><input type="checkbox" name="alerte_sonore" '
          f'value="1"{checked("alerte_sonore")}> Alerte sonore</label>'
          '<label>Rafraîchissement (secondes, 0 = jamais, sinon '
          '60 à 3600) <input type="number" name="refresh" min="0" '
          f'max="3600" value="{esc(config.get("refresh", 300))}">'
          "</label>"
          f'<label>Densité <select name="density">{density_options}'
          "</select></label>"
          '<label><input type="checkbox" name="show_clock_seconds" '
          f'value="1"{checked("show_clock_seconds")}> Secondes à '
          "l'horloge</label>"
          '<button class="btn" type="submit">Enregistrer</button> '
          '<a class="btn ghost" href="/wall">Ouvrir l\'écran mural'
          "</a></form>"
          '<form method="post" action="/v80/mural/reinitialiser">'
        + _csrf(csrf)
        + '<button class="btn ghost" type="submit">Réinitialiser'
          "</button></form></section>")
