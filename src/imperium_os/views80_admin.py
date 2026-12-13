"""Pages V8.0 administration d'IMPERIUM OS — centre d'administration,
rétention, confidentialité, maintenance planifiée, statut interne,
métriques de santé, alertes 7874, onboarding guidé, mentions.

Même contrat que views75 : corps de page HTML (layout par web.py),
échappement systématique via esc(), aucune ressource externe, aucun
attribut ``style=`` (CSP V7.5 ``style-src-attr 'none'``) — jauges via
les classes quantifiées ``u-w-*`` (``views.pct_class``), graphiques en
SVG inline sans animation (``prefers-reduced-motion`` respecté par
construction), français avec vouvoiement, états vides explicites,
formulaires POST avec jeton CSRF (vérifié par web.py avant dispatch).

Direction artistique : noir profond, or, lumière — cartes ``card``,
badges d'état, jauges dorées, sparklines SVG ``currentColor`` dans un
conteneur ``gold`` ; chaque graphique porte un libellé textuel et les
valeurs exactes, jamais la couleur seule (accessibilité).

En clair : la salle des machines — santé du système, rétention, maintenance et transparence.
"""
from __future__ import annotations

from .empire80_admin import ONBOARDING_STEPS
from .views import esc, pct_class

NAV80 = (
    ("/v80/admin", "Centre d'administration"),
    ("/v80/admin/statut", "Statut interne"),
    ("/v80/admin/alertes", "Alertes 7874"),
    ("/v80/admin/metriques", "Métriques de santé"),
    ("/v80/admin/retention", "Rétention des données"),
    ("/v80/admin/maintenance", "Maintenance planifiée"),
    ("/v80/confidentialite", "Vos données personnelles"),
    ("/v80/onboarding", "Tour guidé"),
    ("/v80/mentions", "Licences et mentions"),
)

_ETAT_BADGES = {
    "operationnel": ("ok-b", "opérationnel"),
    "degrade": ("err-b", "dégradé"),
    "inconnu": ("warn", "inconnu — non testé"),
    "non_configure": ("muted-b", "non configuré"),
    "maintenance": ("warn", "maintenance"),
    "critique": ("err-b", "critique"),
    "attention": ("warn", "attention"),
    "info": ("info", "information"),
    "planifiee": ("info", "planifiée"),
    "en_cours": ("warn", "en cours"),
    "terminee": ("ok-b", "terminée — levée automatiquement"),
    "annulee": ("muted-b", "annulée"),
    "termine": ("ok-b", "terminé"),
    "abandonne": ("muted-b", "en pause"),
    "non_commence": ("info", "non commencé"),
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


# Titre de page -> libellé de navigation (voir views80_core :
# sans cette table, aria-current manquait sur la moitié des pages).
_NAV_CURRENT = {
    "Alertes proactives de 7874": "Alertes 7874",
    "Métriques de santé historisées": "Métriques de santé",
    "Politiques de rétention des données": "Rétention des données",
    "Tour guidé d'IMPERIUM OS": "Tour guidé",
}


def _head(title, sub, notice="", error=""):
    current = _NAV_CURRENT.get(title, title)
    links = "".join(
        f'<a class="v80-sousnav-lien" href="{esc(path)}"'
        f'{" aria-current=\"page\"" if label == current else ""}>'
        f'{esc(label)}</a>'
        for path, label in NAV80)
    return (f'<div class="kicker">IMPERIUM OS V8.0 — MATURITÉ</div>'
            f"<h1>{esc(title)}</h1>"
            f'<p class="sub">{esc(sub)}</p>'
            f'<nav class="v80-sousnav" aria-label="Sections V8">'
                f'{links}</nav>'
            + _alerts(notice, error))


def _badge(etat):
    cls, label = _ETAT_BADGES.get(str(etat), ("muted-b", str(etat)))
    return f'<span class="badge {cls}">{esc(label)}</span>'


def _when(value):
    text = str(value or "")
    return esc(text[:16].replace("T", " ") + (" (UTC)" if text else "—"))


def _bytes(value):
    try:
        size = float(value or 0)
    except (TypeError, ValueError, OverflowError):
        size = 0.0
    if size != size or size in (float("inf"), float("-inf")) or size < 0:
        size = 0.0
    for unit in ("o", "Kio", "Mio", "Gio"):
        if size < 1024 or unit == "Gio":
            return f"{size:.0f} {unit}" if unit == "o" else \
                f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} Gio"  # pragma: no cover


def _gauge(pct, label):
    """Jauge dorée accessible : valeur textuelle + progressbar ARIA."""
    try:
        pct = float(pct or 0)
    except (TypeError, ValueError, OverflowError):
        pct = 0.0
    if pct != pct or pct in (float("inf"), float("-inf")):
        pct = 0.0
    pct = max(0, min(100, round(pct)))
    return (f'<div class="gauge" role="progressbar" aria-valuenow="{pct}"'
            f' aria-valuemin="0" aria-valuemax="100"'
            f' aria-label="{esc(label)} : {pct} %">'
            f'<i class="{pct_class(pct)}"></i></div>'
            f'<p class="muted small">{esc(label)} : {pct} %</p>')


# detail = HTML de confiance déjà échappé par l'appelant (lien,
# _when) ; titre et valeur, eux, sont échappés ici.
def _card(title, value, detail=""):
    return (f'<section class="card"><h2>{esc(title)}</h2>'
            f'<p class="big">{esc(value)}</p>'
            + (f'<p class="muted">{detail}</p>' if detail else "")
            + "</section>")


# Contrat : les cellules arrivent DÉJÀ échappées (ou en HTML
# de confiance : badge, formulaire). Échapper ici doublerait
# l'échappement et casserait ces fragments volontaires.
def _table(headers, rows, empty, caption="Tableau de données"):
    if not rows:
        return f'<p class="empty">{esc(empty)}</p>'
    head = "".join(f'<th scope="col">{esc(h)}</th>' for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row)
                   + "</tr>" for row in rows)
    return (f'<div class="table-wrap" tabindex="0" role="region" '
            f'aria-label="{esc(caption)}"><table>'
            f"<caption>{esc(caption)}</caption>"
            f"<thead><tr>{head}</tr></thead>"
            f"<tbody>{body}</tbody></table></div>")


def sparkline_svg(values, label, unit=""):
    """Mini-graphique SVG (ligne or + aire douce), sans animation.

    Valeurs exactes dans le libellé accessible ; un seul point ou une
    série vide donnent un état honnête plutôt qu'une courbe inventée.
    """
    clean = []
    if isinstance(values, (list, tuple)):
        for value in list(values)[:200]:
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                continue
            if number == number and number not in (float("inf"),
                                                    float("-inf")):
                clean.append(max(-1e15, min(1e15, number)))
    if not clean:
        return (f'<p class="empty">Aucun échantillon pour '
                f"{esc(label)} : lancez un premier relevé.</p>")
    width, height, pad = 320, 90, 8
    low, high = min(clean), max(clean)
    span = (high - low) or 1.0
    points = []
    for index, value in enumerate(clean):
        x = pad + (width - 2 * pad) * (index / max(1, len(clean) - 1)
                                       if len(clean) > 1 else 0.5)
        y = height - pad - (height - 2 * pad) * ((value - low) / span)
        points.append((round(x, 1), round(y, 1)))
    coords = " ".join(f"{x},{y}" for x, y in points)
    area = (f"{points[0][0]},{height - pad} " + coords
            + f" {points[-1][0]},{height - pad}")
    last = clean[-1]
    shown = f"{last:.0f}" if float(last).is_integer() else f"{last:.1f}"
    aria = (f"{label} : {len(clean)} échantillon(s), minimum "
            f"{low:.0f}{unit}, maximum {high:.0f}{unit}, "
            f"dernier {shown}{unit}.")
    dots = "".join(
        f'<circle cx="{x}" cy="{y}" r="2.5" fill="currentColor"></circle>'
        for x, y in points[-1:])
    return (
        f'<figure class="gold"><svg viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" '
        f'aria-label="{esc(aria)}"><title>{esc(aria)}</title>'
        f'<polygon points="{area}" fill="currentColor" '
        f'fill-opacity="0.14" stroke="none"></polygon>'
        f'<polyline points="{coords}" fill="none" '
        f'stroke="currentColor" stroke-width="2.5" '
        f'stroke-linejoin="round" stroke-linecap="round"></polyline>'
        f"{dots}</svg>"
        f"<figcaption>{esc(label)} — dernier relevé : "
        f"<strong>{esc(shown)}{esc(unit)}</strong> "
        f'<span class="muted">(min {esc(f"{low:.0f}")}{esc(unit)}, '
        f'max {esc(f"{high:.0f}")}{esc(unit)}, '
        f"{len(clean)} échantillon(s))</span></figcaption></figure>")


# ------------------------------------------------- centre d'administration
def overview_page(user, csrf, overview, notice="", error=""):
    """Centre d'administration : état système agrégé, aucun secret affiché."""
    comptes, sessions = overview["comptes"], overview["sessions"]
    sauvegardes, integrite = overview["sauvegardes"], overview["integrite"]
    maintenance = overview["maintenance"]
    if maintenance["en_cours"]:
        maint_detail = ("Fenêtre en cours jusqu'au "
                        + _when(maintenance["en_cours"]["ends_at"])
                        + " ; seuls les EMPEREUR sont admis.")
        maint_value = "En cours"
    elif maintenance["prochaine"]:
        maint_detail = ("Prochaine fenêtre le "
                        + _when(maintenance["prochaine"]["starts_at"]) + ".")
        maint_value = "Planifiée"
    else:
        maint_detail = "Aucune fenêtre planifiée."
        maint_value = "Aucune"
    age = sauvegardes["age_heures"]
    cards = [
        _card("Version", overview["version"],
              f"Schéma de base v{esc(overview['schema_version'])} · "
              f"état généré le {_when(overview['genere_at'])}"),
        _card("Comptes", comptes["total"],
              f"{esc(comptes['actifs'])} actif(s) · "
              + esc(", ".join(f"{role} : {n}" for role, n
                              in sorted(comptes["par_role"].items()))
                    or "aucun rôle")),
        _card("Sessions", sessions["actives"],
              f"active(s) · {esc(sessions['expirees'])} expirée(s) "
              "en attente de purge"),
        _card("Base de données", _bytes(overview["base"]["octets"]),
              f"{esc(overview['base']['tables'])} tables SQLite locales"),
        _card("Sauvegardes", sauvegardes["total"],
              ("Dernière le " + _when(sauvegardes["derniere_at"])
               + (f" · il y a {esc(age)} h" if age is not None else "")
               if sauvegardes["total"] else
               "Aucune sauvegarde journalisée : veuillez en lancer une.")),
        _card("Intégrité", "Saine" if integrite["ok"] else "À vérifier",
              esc(integrite["detail"])),
        _card("Alertes 7874", overview["alertes"],
              '<a href="/v80/admin/alertes">Voir les alertes</a>'),
        _card("Maintenance", maint_value, maint_detail),
        _card("Rétention",
              f"{overview['retention']['actives']}/"
              f"{overview['retention']['politiques']}",
              "politique(s) active(s) / définie(s)"),
        _card("Tour guidé",
              f"{overview['onboarding']['termines']} terminé(s)",
              f"{esc(overview['onboarding']['en_cours'])} en cours"),
    ]
    pct_actifs = (100 * comptes["actifs"] / comptes["total"]
                  if comptes["total"] else 0)
    total_sessions = sessions["actives"] + sessions["expirees"]
    pct_sessions = (100 * sessions["actives"] / total_sessions
                    if total_sessions else 0)
    return (
        _head("Centre d'administration",
              "État système agrégé sous le contrôle de 7874 — aucun "
              "secret n'est affiché ici, Votre Majesté.",
              notice, error)
        + f'<div class="grid">{"".join(cards)}</div>'
        + '<section class="card"><h2>Jauges</h2>'
        + _gauge(pct_actifs, "Comptes actifs")
        + _gauge(pct_sessions, "Sessions encore valides")
        + "</section>")


# ------------------------------------------------------------ statut
def status_page(user, csrf, status, notice="", error=""):
    """Statut honnête des services, inconnu quand non testé en direct."""
    cards = []
    for service in status["services"]:
        cards.append(
            f'<section class="card"><h2>{esc(service["label"])}</h2>'
            f"<p>{_badge(service['etat'])}</p>"
            f'<p class="muted">{esc(service["detail"])}</p></section>')
    return (
        _head("Statut interne",
              "États honnêtes des services : « inconnu » signifie non "
              "testé en direct, jamais un faux « en ligne ». "
              # Texte brut ici : _head échappe le sous-titre,
              # _when() (déjà échappé) y serait doublé.
              f"Relevé le "
              f"{str(status['genere_at'] or '')[:16].replace('T', ' ')}"
              f"{' (UTC)' if status['genere_at'] else '—'}.",
              notice, error)
        + f'<div class="grid">{"".join(cards)}</div>')


def maintenance_blocked_page(message):
    """Page servie aux non-EMPEREUR pendant une fenêtre (dispatch)."""
    return (
        '<div class="kicker">IMPERIUM OS — MAINTENANCE PLANIFIÉE</div>'
        "<h1>Maintenance en cours</h1>"
        f'<div class="alert err" role="alert">{esc(message)}</div>'
        '<p class="sub">7874 vous rouvrira l\'accès automatiquement '
        "à la fin de la fenêtre. Veuillez patienter, s'il vous "
        "plaît.</p>")


# ------------------------------------------------------------ alertes
def alerts_page(user, csrf, alerts, notice="", error=""):
    """Alertes proactives de 7874, fondées sur des faits mesurés."""
    if not alerts:
        body = ('<section class="card"><h2>Tout est en ordre</h2>'
                '<p class="empty">Aucune alerte : 7874 ne signale que '
                "des faits mesurés (sauvegarde, intégrité, échéances, "
                "maintenance, erreurs).</p></section>")
    else:
        rows = [[_badge(a["niveau"]),
                 f"<strong>{esc(a['titre'])}</strong><br>"
                 f'<span class="muted">{esc(a["detail"])}</span>',
                 f"<code>{esc(a['code'])}</code>"] for a in alerts]
        body = _table(["Niveau", "Alerte de 7874", "Code"], rows, "")
    return (_head("Alertes proactives de 7874",
                  "Règles sur données réelles uniquement, sans fausse "
                  "alerte.", notice, error) + body)


# ------------------------------------------------------------ métriques
def metrics_page(user, csrf, history, notice="", error=""):
    """Métriques de santé historisées, graphiques et derniers relevés."""
    samples = history["echantillons"]
    charts = [
        ("Taille de la base (octets)", [s["db_bytes"] for s in samples],
         " o"),
        ("Comptes actifs", [s["active_users"] for s in samples], ""),
        ("Sessions actives", [s["active_sessions"] for s in samples], ""),
        ("Erreurs sur 24 h", [s["errors_24h"] for s in samples], ""),
    ]
    cards = "".join(
        f'<section class="card"><h2>{esc(label)}</h2>'
        f"{sparkline_svg(values, label, unit)}</section>"
        for label, values, unit in charts)
    rows = [[_when(s["sampled_at"]), esc(_bytes(s["db_bytes"])),
             esc(s["active_users"]), esc(s["active_sessions"]),
             esc(s["errors_24h"]),
             esc(s["backup_age_hours"]
                 if s["backup_age_hours"] is not None else "—"),
             _badge("operationnel" if s["integrity_ok"] else "degrade")]
            for s in reversed(samples[-20:])]
    record = (
        '<form method="post" action="/v80/admin/metriques/relever">'
        f"{_csrf(csrf)}"
        '<button class="btn ghost" type="submit">Relever un '
        "échantillon maintenant</button></form>")
    return (
        _head("Métriques de santé historisées",
              f"Échantillons bornés : rétention "
              f"{history['retention_jours']} jours, plafond "
              f"{history['plafond']} relevés. "
              f"{history['total']} échantillon(s) affiché(s).",
              notice, error)
        + record
        + f'<div class="grid">{cards}</div>'
        + "<h2>Derniers relevés</h2>"
        + _table(["Relevé", "Base", "Comptes actifs", "Sessions",
                  "Erreurs 24 h", "Âge sauvegarde (h)", "Intégrité"],
                 rows, "Aucun échantillon : lancez un premier relevé, "
                       "s'il vous plaît."))


# ------------------------------------------------------------ rétention
def retention_page(user, csrf, data, previews=None, notice="", error=""):
    """Politiques de rétention par catégorie, purge jamais sans confirmation."""
    previews = previews or {}
    is_emperor = getattr(user, "role", "") == "EMPEREUR"
    rows = []
    for cat in data["categories"]:
        policy = cat["policy"]
        preview = previews.get(cat["category"])
        policy_text = (
            f"{esc(policy['retention_days'])} j · "
            f"{esc(policy['action'])} · "
            f"{'active' if policy['enabled'] else 'désactivée'}"
            if policy else '<span class="muted">non définie</span>')
        eligible = (f"<br><strong>{esc(preview['eligibles'])} "
                    "éligible(s)</strong> au seuil du "
                    f"{_when(preview['seuil'])}"
                    if preview and preview.get("policy") else "")
        form = ""
        if is_emperor:
            options = "".join(
                f'<option value="{esc(a)}"'
                f'{" selected" if policy and policy["action"] == a else ""}>'
                f"{esc(a)}</option>" for a in cat["actions"])
            days = policy["retention_days"] if policy else cat["min_days"]
            checked = " checked" if policy and policy["enabled"] else ""
            form = (
                '<form method="post" action="/v80/admin/retention">'
                f"{_csrf(csrf)}"
                f'<input type="hidden" name="category" '
                f'value="{esc(cat["category"])}">'
                f'<label>Jours ({esc(cat["label"])}) '
                f'<input type="number" name="days" '
                f'value="{esc(days)}" min="{esc(cat["min_days"])}" '
                f'max="3650" required></label> '
                f'<label>Action ({esc(cat["label"])}) '
                f'<select name="action">{options}'
                "</select></label> "
                f'<label><input type="checkbox" name="enabled" '
                f'value="1"{checked}> active</label> '
                '<button class="btn ghost small" type="submit">'
                "Enregistrer</button></form>"
                '<form method="post" '
                'action="/v80/admin/retention/appliquer">'
                f"{_csrf(csrf)}"
                f'<input type="hidden" name="category" '
                f'value="{esc(cat["category"])}">'
                f'<button class="btn ghost small" name="mode" '
                f'value="simulation" type="submit" '
                f'aria-label="Simuler — {esc(cat["label"])}">'
                "Simuler</button> " 
                '<label><input type="checkbox" name="confirm_purge" '
                'value="1"> je confirme explicitement la purge</label> '
                f'<button class="btn danger small" name="mode" '
                f'value="appliquer" type="submit" '
                f'aria-label="Appliquer — {esc(cat["label"])}">'
                "Appliquer</button>" 
                "</form>")
        rows.append([
            f"<strong>{esc(cat['label'])}</strong><br>"
            f'<span class="muted">{esc(cat["note"])}</span>'
            + ("" if cat["table_presente"] else
               '<br><span class="badge muted-b">table absente</span>'),
            policy_text + eligible, form])
    runs = [[_when(r["created_at"]), esc(r["category"]),
             esc(r["action"]), esc(r["affected"]),
             "simulation" if r["dry_run"] else
             ("confirmée" if r["confirmed"] else "appliquée")]
            for r in data["dernieres_applications"]]
    return (
        _head("Politiques de rétention des données",
              "Règles par catégorie, application bornée et "
              "journalisée. Jamais de purge sans votre confirmation "
              "explicite ; les documents confidentiels et le "
              "coffre-fort sont hors de portée.",
              notice, error)
        + _table(["Catégorie", "Politique", "Gestion (EMPEREUR)"],
                 rows, "Aucune catégorie.")
        + "<h2>Dernières applications</h2>"
        + _table(["Date", "Catégorie", "Action", "Lignes", "Mode"],
                 runs, "Aucune application pour le moment."))


# ------------------------------------------------------------ confidentialité
def privacy_page(user, csrf, report=None, notice="", error=""):
    """Données personnelles : export JSON et rapport d'effacement préparé."""
    is_emperor = getattr(user, "role", "") == "EMPEREUR"
    target_field = (
        '<label>Identifiant de compte (vide = vous-même) '
        '<input type="number" name="target_id" min="1"></label> '
        if is_emperor else "")
    body = (
        '<section class="card"><h2>Exporter vos données personnelles</h2>'
        "<p>Profil, tâches, notes, messages internes vous concernant, "
        "notifications et historique avec 7874 — en JSON, expurgé des "
        "secrets (mot de passe, TOTP, jetons, clés) et des données "
        "d'autrui.</p>"
        '<form method="post" action="/v80/confidentialite/export">'
        f"{_csrf(csrf)}{target_field}"
        '<button class="btn" type="submit">Télécharger mon export '
        "JSON</button></form></section>"
        '<section class="card"><h2>Droit à l\'effacement — préparation</h2>'
        "<p>7874 prépare un rapport d'impact avant toute suppression : "
        "rien n'est effacé depuis cette page, aucune suppression "
        "aveugle.</p>"
        '<form method="post" action="/v80/confidentialite/effacement">'
        f"{_csrf(csrf)}{target_field}"
        '<button class="btn ghost" type="submit">Préparer le rapport '
        "d'impact</button></form></section>")
    if report:
        impact_rows = [[esc(k.replace("_", " ")), esc(v)]
                       for k, v in report["impact"].items()]
        blockers = "".join(f'<li>{esc(b)}</li>'
                           for b in report["bloqueurs"])
        protected = "".join(f"<li>{esc(p)}</li>"
                            for p in report["protege"])
        steps = "".join(f"<li>{esc(s)}</li>"
                        for s in report["etapes_requises"])
        body += (
            '<section class="card"><h2>Rapport d\'impact — compte '
            f"{esc(report['compte']['identifiant'])} "
            f"({esc(report['compte']['role'])})</h2>"
            f'<p class="muted">Généré le {_when(report["genere_at"])} · '
            "suppression effectuée : <strong>non</strong>.</p>"
            + (f'<div class="alert err" role="alert"><ul>{blockers}'
               "</ul></div>" if blockers else "")
            + _table(["Rubrique", "Éléments concernés"], impact_rows, "")
            + f"<h3>Protégé (non effaçable ici)</h3><ul>{protected}</ul>"
            + f"<h3>Étapes requises</h3><ol>{steps}</ol></section>")
    return (_head("Vos données personnelles",
                  "Conformité : export et effacement préparé, sous "
                  "votre contrôle.", notice, error) + body)


# ------------------------------------------------------------ maintenance
def maintenance_page(user, csrf, windows, notice="", error=""):
    """Fenêtres de maintenance planifiées, levée automatique à la fin."""
    is_emperor = getattr(user, "role", "") == "EMPEREUR"
    form = ""
    if is_emperor:
        form = (
            '<section class="card"><h2>Planifier une fenêtre</h2>'
            "<p>Pendant la fenêtre, seuls les comptes EMPEREUR sont "
            "admis ; la levée est automatique à la fin. Durée "
            "maximale 72 h. Heures en UTC.</p>"
            '<form method="post" action="/v80/admin/maintenance">'
            f"{_csrf(csrf)}"
            '<label>Début (UTC) <input type="datetime-local" '
            'name="starts_at" required></label> '
            '<label>Fin (UTC) <input type="datetime-local" '
            'name="ends_at" required></label> '
            '<label>Message aux utilisateurs <input type="text" '
            'name="message" maxlength="500"></label> '
            '<button class="btn" type="submit">Planifier</button>'
            "</form></section>")
    rows = []
    for window in windows:
        cancel = ""
        if is_emperor and window["statut"] in ("planifiee", "en_cours"):
            cancel = (
                '<form method="post" '
                'action="/v80/admin/maintenance/annuler">'
                f"{_csrf(csrf)}"
                f'<input type="hidden" name="window_id" '
                f'value="{esc(window["id"])}">'
                f'<button class="btn ghost small" type="submit" '
                f'aria-label="Annuler la fenêtre du '
                f'{esc(str(window["starts_at"])[:16])}">'
                "Annuler / lever</button></form>")
        rows.append([_when(window["starts_at"]), _when(window["ends_at"]),
                     _badge(window["statut"]),
                     esc(window["message"] or "—"), cancel])
    return (
        _head("Maintenance planifiée",
              "Fenêtres, message aux utilisateurs, blocage des "
              "non-EMPEREUR, levée automatique, audit complet.",
              notice, error)
        + form
        + _table(["Début", "Fin", "Statut", "Message", ""], rows,
                 "Aucune fenêtre de maintenance : tout est en ordre."))


# ------------------------------------------------------------ onboarding
def onboarding_page(user, csrf, state, notice="", error=""):
    """Tour guidé d'IMPERIUM OS, progression enregistrée et reprenable."""
    step = state["etape"]
    items = []
    for index, item in enumerate(ONBOARDING_STEPS):
        done = item["id"] in state["completed"]
        current = index == state["current_step"] \
            and state["status"] != "termine"
        marker = "✓" if done else ("●" if current else "○")
        etat = ("terminée" if done else
                "étape en cours" if current else "à venir")
        courant = ' aria-current="step"' if current else ""
        items.append(
            f"<li{courant}><span aria-hidden=\"true\">{marker}</span> "
            f'<span class="v80-sr-only">({etat})</span> '
            f'<form method="post" action="/v80/onboarding/etape" '
            f'class="inline-form">{_csrf(csrf)}'
            f'<input type="hidden" name="step" value="{index}">'
            f'<button class="btn ghost small" type="submit">'
            f"{esc(item['titre'])}</button></form></li>")
    if state["status"] == "termine":
        action = (
            "<p>Tour terminé : vous connaissez l'essentiel. "
            "7874 veille, Votre Majesté.</p>"
            '<form method="post" action="/v80/onboarding/demarrer">'
            f"{_csrf(csrf)}"
            '<input type="hidden" name="restart" value="1">'
            '<button class="btn ghost" type="submit">Refaire le tour'
            "</button></form>")
    else:
        last = state["current_step"] >= state["total"] - 1
        action = (
            '<form method="post" action="/v80/onboarding/avancer">'
            f"{_csrf(csrf)}"
            '<button class="btn" type="submit">'
            + ("Terminer le tour" if last
               else "J'ai compris, étape suivante")
            + "</button></form> "
            '<form method="post" action="/v80/onboarding/pause">'
            f"{_csrf(csrf)}"
            '<button class="btn ghost" type="submit">Mettre en pause '
            "(reprendre plus tard)</button></form>")
    return (
        _head("Tour guidé d'IMPERIUM OS",
              "Onboarding interactif : votre progression est "
              "enregistrée, reprenez quand vous voulez.",
              notice, error)
        + '<section class="card">'
        + f"<p>{_badge(state['status'])} "
          f"Étape {esc(state['current_step'] + 1)} / "
          f"{esc(state['total'])}</p>"
        + _gauge(state["progression_pct"], "Progression du tour")
        + f"<h2>{esc(step['titre'])}</h2><p>{esc(step['texte'])}</p>"
        + f'<p><a href="{esc(step["route"])}">Ouvrir le module '
          "concerné</a></p>"
        + action
        + f"<h3>Toutes les étapes</h3><ol>{''.join(items)}</ol>"
        + "</section>")


# ------------------------------------------------------------ mentions
def legal_page(user, csrf, mentions, notice="", error=""):
    """Licences et mentions : transparence sur les composants utilisés."""
    rows = [[f"<strong>{esc(c['nom'])}</strong>", esc(c["detail"])]
            for c in mentions["composants"]]
    return (
        _head("Licences et mentions",
              "Transparence complète : aucun composant caché, aucune "
              "ressource externe.", notice, error)
        + '<section class="card">'
        + f"<h2>{esc(mentions['produit'])}</h2>"
        + f"<p>Responsable : {esc(mentions['responsable'])}<br>"
          f"Souverain : {esc(mentions['souverain'])}</p>"
        + f"<p><strong>Licence du projet :</strong> "
          f"{esc(mentions['licence_projet'])}</p>"
        + f"<p><strong>Ressources externes :</strong> "
          f"{esc(mentions['ressources_externes'])}</p>"
        + f"<p><strong>Données :</strong> {esc(mentions['donnees'])}</p>"
        + "</section>"
        + _table(["Composant", "Détail"], rows, ""))
