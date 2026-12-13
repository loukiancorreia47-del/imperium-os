"""Pages V7 d'IMPERIUM OS — ordonnanceur, règles avancées, rapports
programmés, centre des automatisations, historique, quotas et
archivage froid, recherche fédérée à facettes.

Même contrat que views65 : corps de page HTML (layout par web.py),
échappement systématique via esc(), aucune ressource externe,
français avec vouvoiement, états vides explicites, formulaires POST
avec jeton CSRF (vérifié par web.py avant dispatch).

En clair : les pages qui automatisent en arrière-plan et rendent compte de ce qui a tourné.
"""
from __future__ import annotations

from urllib.parse import quote

from .empire70 import (REPORT_FREQUENCIES, REPORT_KINDS, RULE_ACTIONS,
                       RULE_FIELDS, RULE_OPS, _human_bytes)
from .hardening80 import safe_href80
from .views import esc

NAV70 = (
    ("/v70", "Centre V7"),
    ("/v70/ordonnanceur", "Ordonnanceur"),
    ("/v70/regles", "Règles avancées"),
    ("/v70/rapports", "Rapports programmés"),
    ("/v70/automatisations", "Centre des automatisations"),
    ("/v70/historique", "Mon historique"),
    ("/v70/quotas", "Quotas et disque"),
    ("/v70/recherche", "Recherche fédérée"),
)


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
                        for path, label in NAV70)
    return (f'<div class="kicker">IMPERIUM OS V7</div><h1>{esc(title)}</h1>'
            f'<p class="sub">{esc(sub)}</p><p class="muted">{links}</p>'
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
    return (f'<table><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table>")


def _badge(text):
    cls = {"termine": "ok-b", "ok": "ok-b", "echoue": "err-b",
           "critique": "err-b", "alerte": "warn", "en_cours": "info",
           "ignore": "muted-b"}.get(str(text), "muted-b")
    return f'<span class="badge {cls}">{esc(text)}</span>'


def hub_page(user, csrf, summary, notice="", error=""):
    """Page d'accueil V7 : compteurs d'automatisation et état du disque."""
    disk = summary["disk"]
    cards = [
        ("Règles avancées actives", summary["rules_active"]),
        ("Rapports programmés actifs", summary["schedules_active"]),
        ("Rapports archivés", summary["reports_archived"]),
        ("Jobs terminés aujourd'hui", summary["jobs_done_today"]),
        ("Ordonnanceur", "en marche" if summary["scheduler"]["running"]
         else "à l'arrêt"),
        ("Disque hôte libre",
         _human_bytes(disk["host_free"]) if disk.get("host_free")
         is not None else "réservé aux administrateurs"),
    ]
    body = "".join(
        f'<section class="card"><h2>{esc(label)}</h2>'
        f"<p>{esc(value)}</p></section>" for label, value in cards)
    return (_head("Centre V7 — automatisation et mémoire",
                  "Ordonnanceur de fond, règles avancées, rapports "
                  "programmés et archivage, sous le contrôle de 7874.",
                  notice, error)
            + f'<div class="grid">{body}</div>')


def scheduler_page(user, csrf, status, can_manage, notice="", error=""):
    """Ordonnanceur de fond : jobs, exécutions récentes, lancement manuel."""
    rows = [[esc(r["job_key"]), esc(r["slot_key"]), _badge(r["status"]),
             esc(r["finished_at"] or r["started_at"]),
             esc(r["detail"] or r["error"])]
            for r in status["recent_runs"]]
    jobs = [[esc(j["name"]), esc(f"{j['interval_seconds']:.0f} s"),
             esc(j["last_result"].get("status", "—"))]
            for j in status["jobs"]]
    form = ""
    if can_manage:
        form = (f'<form method="post" action="/v70/ordonnanceur/executer">'
                f"{_csrf(csrf)}<button class=\"btn\" type=\"submit\">"
                "Exécuter les jobs dus maintenant</button>"
                '<p class="muted">Mêmes créneaux idempotents que le fil '
                "de fond : aucun doublon possible.</p></form>")
    state = "en marche" if status["running"] else "à l'arrêt"
    return (_head("Ordonnanceur de fond",
                  f"État : {state}. Dernier battement : "
                  f"{status.get('last_tick_at') or 'jamais'}. "
                  f"Ticks : {status.get('tick_count', 0)}.",
                  notice, error)
            + '<section class="card"><h2>Jobs enregistrés</h2>'
            + _table(["Job", "Intervalle", "Dernier résultat"], jobs,
                     "Aucun job enregistré dans ce processus : le "
                     "coordinateur branche build_scheduler au démarrage.")
            + "</section>"
            + '<section class="card"><h2>Exécutions récentes</h2>'
            + _table(["Job", "Créneau", "Statut", "Quand", "Détail"],
                     rows, "Aucune exécution journalisée pour le moment.")
            + "</section>" + form)


def _condition_text(spec):
    parts = []
    for cond in spec.get("conditions", []):
        label = RULE_FIELDS.get(cond["field"], cond["field"])
        prefix = "NON " if cond.get("negate") else ""
        parts.append(f"{prefix}{label} {cond['op']} {cond['value']}")
    for group in spec.get("groups", []):
        joiner = " ET " if group.get("logic") == "all" else " OU "
        # Même règle qu'au premier niveau : une condition niée
        # doit se lire « NON … », sinon le résumé ment sur la règle.
        parts.append("(" + joiner.join(
            f"{'NON ' if c.get('negate') else ''}"
            f"{RULE_FIELDS.get(c['field'], c['field'])} {c['op']} "
            f"{c['value']}" for c in group.get("conditions", [])) + ")")
    joiner = " ET " if spec.get("logic") == "all" else " OU "
    return joiner.join(parts)


def rules_page(user, csrf, rules, runs, can_manage, notice="", error=""):
    """Règles avancées ET/OU : création, activation et journal d'évaluation."""
    rows = []
    for rule in rules:
        toggle = ""
        if can_manage:
            toggle = (f'<form method="post" action="/v70/regles/basculer">'
                      f"{_csrf(csrf)}"
                      f'<input type="hidden" name="rule_id" '
                      f'value="{esc(rule["id"])}">'
                      f'<button class="btn ghost small" type="submit">'
                      f'{"Désactiver" if rule["enabled"] else "Activer"}'
                      "</button></form>")
        rows.append([esc(rule["name"]),
                     esc(_condition_text(rule["spec"])),
                     esc(", ".join(RULE_ACTIONS.get(a["kind"], a["kind"])
                                   for a in rule["actions"])),
                     _badge("active" if rule["enabled"] else "inactive"),
                     esc(f"{rule['fire_count']} déclenchement(s)"),
                     toggle])
    run_rows = [[esc(r["rule_name"]), esc(r["created_at"][:19]),
                 _badge("conditions remplies" if r["matched"]
                        else "non remplies"),
                 esc(r["result"])] for r in runs]
    field_options = "".join(
        f'<option value="{esc(key)}">{esc(label)}</option>'
        for key, label in RULE_FIELDS.items())
    op_options = "".join(f'<option value="{esc(op)}">{esc(op)}</option>'
                         for op in RULE_OPS)
    action_options = "".join(
        f'<option value="{esc(key)}">{esc(label)}</option>'
        for key, label in RULE_ACTIONS.items())
    conditions_form = ""
    for index in (1, 2, 3):
        required = " required" if index == 1 else ""
        conditions_form += (
            f'<p><label>Condition {index} '
            f'<select name="field{index}">{field_options}</select></label> '
            f'<select name="op{index}" aria-label="Opérateur">'
            f"{op_options}</select> "
            f'<input name="value{index}" type="number" value="0"{required}'
            ' aria-label="Valeur"></p>')
    create = ""
    if can_manage:
        create = (
            '<section class="card"><h2>Nouvelle règle avancée</h2>'
            '<form method="post" action="/v70/regles">' + _csrf(csrf)
            + '<p><label>Nom <input name="name" required maxlength="200">'
              "</label></p>"
            + conditions_form
            + '<p><label>Logique <select name="logic">'
              '<option value="all">ET (toutes)</option>'
              '<option value="any">OU (au moins une)</option>'
              "</select></label></p>"
            + f'<p><label>Action <select name="action_kind">'
              f"{action_options}</select></label> "
              '<label>Texte <input name="action_text" maxlength="300">'
              "</label></p>"
            + '<p><label>Refroidissement (minutes) '
              '<input name="cooldown_minutes" type="number" value="60" '
              'min="0" max="10080"></label> '
              '<label>Plafond / jour '
              '<input name="max_runs_per_day" type="number" value="4" '
              'min="1" max="96"></label></p>'
            + '<button class="btn" type="submit">Créer la règle</button>'
              "</form>"
            + '<form method="post" action="/v70/regles/executer">'
            + _csrf(csrf)
            + '<button class="btn ghost" type="submit">Évaluer mes '
              "règles maintenant</button></form></section>")
    return (_head("Règles avancées",
                  "Conditions multiples ET/OU, anti-boucle et journal "
                  "complet de chaque évaluation.", notice, error)
            + '<section class="card"><h2>Vos règles</h2>'
            + _table(["Nom", "Conditions", "Actions", "État", "Historique",
                      ""], rows,
                     "Aucune règle avancée pour le moment.")
            + "</section>" + create
            + '<section class="card"><h2>Journal des évaluations</h2>'
            + _table(["Règle", "Quand", "Résultat", "Détail"], run_rows,
                     "Aucune évaluation journalisée.")
            + "</section>")


def reports_page(user, csrf, schedules, archives, can_manage,
                 notice="", error=""):
    """Rapports programmés et archives téléchargables avec empreinte."""
    schedule_rows = []
    for schedule in schedules:
        toggle = ""
        if can_manage:
            toggle = ('<form method="post" action="/v70/rapports/basculer">'
                      + _csrf(csrf)
                      + f'<input type="hidden" name="schedule_id" '
                        f'value="{esc(schedule["id"])}">'
                      + '<button class="btn ghost small" type="submit">'
                      + ("Désactiver" if schedule["enabled"] else "Activer")
                      + "</button></form>")
        schedule_rows.append([
            esc(schedule["name"]),
            esc(REPORT_KINDS.get(schedule["kind"], schedule["kind"])),
            esc(schedule["frequency"]), esc(schedule["format"]),
            esc(schedule["next_run_on"]),
            esc(f"{schedule['archived']} archive(s)"),
            _badge("actif" if schedule["enabled"] else "inactif"), toggle])
    archive_rows = [[
        esc(a["title"]), esc(a["created_at"][:19]),
        esc(_human_bytes(a["size"])), esc(a["sha256"][:12] + "…"),
        f'<a href="/v70/rapports/archive/{esc(a["id"])}">Télécharger</a>']
        for a in archives]
    kind_options = "".join(
        f'<option value="{esc(k)}">{esc(v)}</option>'
        for k, v in REPORT_KINDS.items())
    freq_options = "".join(f'<option value="{esc(f)}">{esc(f)}</option>'
                           for f in REPORT_FREQUENCIES)
    forms = ""
    if can_manage:
        forms = (
            '<section class="card"><h2>Programmer un rapport</h2>'
            '<form method="post" action="/v70/rapports">' + _csrf(csrf)
            + '<p><label>Nom <input name="name" required maxlength="200">'
              "</label> "
            + f'<label>Type <select name="kind">{kind_options}</select>'
              "</label> "
            + f'<label>Fréquence <select name="frequency">{freq_options}'
              "</select></label> "
            + '<label>Format <select name="format">'
              '<option value="texte">Texte</option>'
              '<option value="pdf">PDF</option></select></label></p>'
            + '<p><label>Première échéance '
              '<input name="next_run_on" type="date"></label> '
              '<label>Rétention (archives) '
              '<input name="retention" type="number" value="30" min="1" '
              'max="365"></label></p>'
            + '<button class="btn" type="submit">Programmer</button>'
              "</form>"
            + '<form method="post" action="/v70/rapports/generer">'
            + _csrf(csrf)
            + f'<label>Type <select name="kind">{kind_options}</select>'
              "</label> "
              '<label>Format <select name="format">'
              '<option value="texte">Texte</option>'
              '<option value="pdf">PDF</option></select></label> '
              '<button class="btn ghost" type="submit">Générer et '
              "archiver maintenant</button></form></section>")
    return (_head("Rapports programmés",
                  "Générés par l'ordonnanceur, archivés avec empreinte "
                  "SHA-256, jamais en double pour une même période.",
                  notice, error)
            + '<section class="card"><h2>Programmes</h2>'
            + _table(["Nom", "Type", "Fréquence", "Format", "Prochaine",
                      "Archives", "État", ""], schedule_rows,
                     "Aucun rapport programmé pour le moment.")
            + "</section>" + forms
            + '<section class="card"><h2>Archives</h2>'
            + _table(["Rapport", "Généré le", "Taille", "SHA-256", ""],
                     archive_rows, "Aucun rapport archivé.")
            + "</section>")


def center_page(user, csrf, center, notice="", error=""):
    """Centre des automatisations : vue unifiée en lecture seule."""
    scheduler = center["scheduler"]
    sections = [
        ("Ordonnanceur", [
            f"État : {'en marche' if scheduler.get('running') else 'à l’arrêt'}",
            f"Dernier battement : {scheduler.get('last_tick_at') or 'jamais'}",
            f"Jobs enregistrés : {len(scheduler.get('jobs', []))}"]),
        ("Règles", [
            f"Avancées V7 actives (vous) : {center['rules70']['active']}"
            f" / {center['rules70']['total']}",
            f"Visuelles V5.5 actives (vous) : "
            f"{center['visual_rules']['active']}"
            f" / {center['visual_rules']['total']}",
            f"Automatisations V5 actives : "
            f"{center['automations_v5']['active']}"
            f" / {center['automations_v5']['total']}"]),
        ("Récurrences et rapports", [
            f"Récurrences V6.5 actives : {center['recurrences']['active']}"
            f" / {center['recurrences']['total']}",
            f"Rapports programmés actifs (vous) : "
            f"{center['report_schedules']['active']}"
            f" / {center['report_schedules']['total']}"]),
        ("Webhooks", [
            f"Actifs : {center['webhooks']['active']}"
            f" / {center['webhooks']['total']} "
            "(secrets jamais affichés)"]),
        ("File des Gardiens", [
            f"En file : {center['guardian_queue']['pending']}",
            f"En cours : {center['guardian_queue']['running']}",
            f"Échouées : {center['guardian_queue']['failed']}"]),
    ]
    body = "".join(
        f'<section class="card"><h2>{esc(title)}</h2><ul>'
        + "".join(f"<li>{esc(line)}</li>" for line in lines)
        + "</ul></section>" for title, lines in sections)
    queue_empty = ("Détails de la file réservés aux administrateurs."
                   if center["guardian_queue"]["pending"]
                   and not center["guardian_queue"]["items"]
                   else "File vide.")
    queue_rows = [[esc(i["guardian"]), esc(i["title"]),
                   esc(i["priority"]), _badge(i["status"]),
                   esc(i["created_at"][:19])]
                  for i in center["guardian_queue"]["items"]]
    webhook_rows = [[esc(w["name"]), esc(w["event"]),
                     _badge("actif" if w["enabled"] else "inactif"),
                     esc(w["last_status"] or "—")]
                    for w in center["webhooks"]["items"]]
    return (_head("Centre de contrôle des automatisations",
                  "Vue unifiée en lecture : règles, récurrences, "
                  "webhooks et file des Gardiens.", notice, error)
            + f'<div class="grid">{body}</div>'
            + '<section class="card"><h2>File des Gardiens (récent)</h2>'
            + _table(["Gardien", "Mission", "Priorité", "Statut", "Créée"],
                     queue_rows, queue_empty)
            + '</section><section class="card"><h2>Webhooks</h2>'
            + _table(["Nom", "Événement", "État", "Dernier statut"],
                     webhook_rows,
                     "Aucun webhook visible pour votre rôle.")
            + "</section>")


def history_page(user, csrf, history, filters, can_export,
                 notice="", error=""):
    """Historique d'un utilisateur, filtrable et exportable en CSV/JSON."""
    rows = [[esc(i["created_at"][:19]), esc(i["event"]),
             esc(i["details"]), esc(i["ip"])] for i in history["items"]]
    target = history["target"]
    export_links = ""
    if can_export:
        # Export en POST (V7.5) : jeton CSRF, filtres en champs
        # cachés, aucune URL de téléchargement rejouable.
        hidden = (
            f'<input type="hidden" name="cible" value="{esc(target["id"])}">'
            f'<input type="hidden" name="evenement" '
            f'value="{esc(filters.get("event", ""))}">'
            f'<input type="hidden" name="depuis" '
            f'value="{esc(filters.get("date_from", ""))}">'
            f'<input type="hidden" name="jusqua" '
            f'value="{esc(filters.get("date_to", ""))}">')
        export_links = (
            '<form method="post" action="/v70/historique/export" '
            'class="inline">' + _csrf(csrf) + hidden
            + '<input type="hidden" name="format" value="csv">'
              '<button class="btn ghost small" type="submit">'
              "Exporter en CSV</button></form> "
            '<form method="post" action="/v70/historique/export" '
            'class="inline">' + _csrf(csrf) + hidden
            + '<input type="hidden" name="format" value="json">'
              '<button class="btn ghost small" type="submit">'
              "Exporter en JSON</button></form>")
    form = (
        '<form method="get" action="/v70/historique">'
        f'<label>Événement contient <input name="evenement" '
        f'value="{esc(filters.get("event", ""))}"></label> '
        f'<label>Depuis <input name="depuis" type="date" '
        f'value="{esc(filters.get("date_from", ""))}"></label> '
        f'<label>Jusqu\'à <input name="jusqua" type="date" '
        f'value="{esc(filters.get("date_to", ""))}"></label> '
        '<button class="btn ghost" type="submit">Filtrer</button></form>')
    return (_head("Historique complet",
                  f"Utilisateur : {target['username'] or target['id']} — "
                  f"{history['total']} événement(s), page de "
                  f"{len(history['items'])}.", notice, error)
            + form + export_links
            + '<section class="card">'
            + _table(["Quand", "Événement", "Détails", "IP"], rows,
                     "Aucun événement pour ces filtres.")
            + "</section>")


def quotas_page(user, csrf, usage, cold_archives, can_manage,
                can_cold, notice="", error=""):
    """Quotas disque et archivage froid (création et restauration vérifiée)."""
    entries = [[esc(e["label"]), esc(_human_bytes(e["bytes"]))]
               for e in usage["entries"]]
    quotas = [[esc(q["scope"]),
               esc(f"{_human_bytes(q['used_bytes'])} / "
                   f"{_human_bytes(q['limit_bytes'])}"),
               esc(f"{q['percent']} %"), _badge(q["level"])]
              for q in usage["quotas"]]
    forms = ""
    if can_manage:
        forms += (
            '<section class="card"><h2>Définir un quota</h2>'
            '<form method="post" action="/v70/quotas">' + _csrf(csrf)
            + '<p><label>Portée <input name="scope" value="global">'
              "</label> "
              '<label>Limite (Mio) <input name="limit_mo" type="number" '
              'value="2048" min="1"></label> '
              '<label>Alerte à (%) <input name="warn_percent" '
              'type="number" value="80" min="1" max="99"></label></p>'
            + '<button class="btn" type="submit">Enregistrer</button>'
              "</form>"
            + '<form method="post" action="/v70/quotas/verifier">'
            + _csrf(csrf)
            + '<button class="btn ghost" type="submit">Vérifier les '
              "seuils maintenant</button></form></section>")
    if can_cold:
        cold_rows = [[esc(c["filename"]), esc(c["created_at"][:19]),
                      esc(_human_bytes(c["size"])), _badge(c["status"]),
                      esc(c["sha256"][:12] + "…")]
                     for c in cold_archives]
        forms += (
            '<section class="card"><h2>Archivage froid</h2>'
            '<p class="muted">ZIP compressé des tables métier avec '
            "manifeste SHA-256. Comptes, sessions, coffre et secrets "
            "n'y figurent jamais. La restauration se fait dans une "
            "base séparée vérifiée, jamais par-dessus la base "
            "vivante.</p>"
            '<form method="post" action="/v70/archives-froides">'
            + _csrf(csrf)
            + '<button class="btn" type="submit">Créer et télécharger '
              "une archive froide</button></form>"
            + '<form method="post" enctype="multipart/form-data" '
              'action="/v70/archives-froides/restaurer">' + _csrf(csrf)
            + '<p><label>Archive à restaurer (vérifiée) '
              '<input type="file" name="archive" accept=".zip" required>'
              "</label></p>"
            + '<button class="btn ghost" type="submit">Restaurer dans '
              "une base séparée</button></form>"
            + _table(["Archive", "Créée", "Taille", "Statut", "SHA-256"],
                     cold_rows, "Aucune archive froide créée.")
            + "</section>")
    host_line = (
        f"Disque hôte : {_human_bytes(usage['host_free'])} libres sur "
        f"{_human_bytes(usage['host_total'])} "
        f"({usage['host_used_percent']} % utilisés)."
        if usage.get("host_total") else
        "Vos postes et votre quota ; les mesures globales sont "
        "réservées aux administrateurs.")
    return (_head("Quotas et espace disque", host_line, notice, error)
            + '<section class="card"><h2>Mesures réelles</h2>'
            + _table(["Poste", "Taille"], entries, "Aucune mesure.")
            + '</section><section class="card"><h2>Quotas</h2>'
            + _table(["Portée", "Utilisé / limite", "Part", "Niveau"],
                     quotas, "Aucun quota.")
            + "</section>" + forms)


_TYPE_LABELS = {
    "tache": "Tâche", "objectif": "Objectif", "decision": "Décision",
    "document": "Archive", "note": "Note", "evenement": "Événement",
    "equipement": "Équipement", "document_riche": "Document riche",
    "fichier": "Fichier géré", "rapport": "Rapport archivé",
}


def search_page(user, csrf, result, filters, notice="", error=""):
    """Recherche fédérée à facettes, pagination par curseur."""
    facets = result["facets"] if result else {"types": {}, "statuses": {},
                                              "months": {}}
    type_links = " · ".join(
        f'<a href="/v70/recherche?q={quote(filters.get("q", ""))}'
        f'&type={quote(kind)}">'
        f'{esc(_TYPE_LABELS.get(kind, kind))} ({count})</a>'
        for kind, count in sorted(facets["types"].items()))
    status_links = " · ".join(
        f'<a href="/v70/recherche?q={quote(filters.get("q", ""))}'
        f'&statut={quote(status)}">{esc(status)} ({count})</a>'
        for status, count in sorted(facets["statuses"].items()))
    month_links = " · ".join(
        f"{esc(month)} ({count})"
        for month, count in sorted(facets["months"].items(),
                                   reverse=True))
    rows = []
    if result:
        for item in result["results"]:
            rows.append([
                esc(item["type_label"]),
                # Liste blanche, pas le seul esc() : esc() laisse
                # passer un href javascript: déjà en base.
                f'<a href="{esc(safe_href80(item["link"]) or "#")}">'
                f'{esc(item["title"])}</a>',
                esc(item["status"]), esc(item["date"]),
                esc(item["excerpt"])])
    form = (
        '<form method="get" action="/v70/recherche">'
        f'<label>Recherche <input name="q" data-search-input '
        f'value="{esc(filters.get("q", ""))}"></label> '
        f'<label>Type <input name="type" '
        f'value="{esc(filters.get("type", ""))}"></label> '
        f'<label>Statut <input name="statut" '
        f'value="{esc(filters.get("status", ""))}"></label> '
        f'<label>Depuis <input name="depuis" type="date" '
        f'value="{esc(filters.get("date_from", ""))}"></label> '
        f'<label>Jusqu\'à <input name="jusqua" type="date" '
        f'value="{esc(filters.get("date_to", ""))}"></label> '
        '<button class="btn" type="submit">Rechercher</button></form>')
    summary = ""
    if result:
        summary = (f"<p>{result['total']} résultat(s) après facettes, "
                   f"{result['total_matched']} avant.</p>"
                   f'<p class="muted">Types : {type_links or "—"}<br>'
                   f"Statuts : {status_links or '—'}<br>"
                   f"Mois : {month_links or '—'}</p>")
        if result.get("has_next") and result.get("next_cursor"):
            params = "&".join(
                f"{key}={quote(str(filters.get(field, '')))}"
                for key, field in (("q", "q"), ("type", "type"),
                                   ("statut", "status"),
                                   ("depuis", "date_from"),
                                   ("jusqua", "date_to"))
                if filters.get(field))
            href = "/v70/recherche?" + (params + "&" if params else "") \
                + "curseur=" + quote(result["next_cursor"])
            summary += (f'<p><a class="btn ghost" href="{esc(href)}">'
                        "Page suivante</a></p>")
    return (_head("Recherche fédérée",
                  "Toutes les sources du site, facettes par type, "
                  "statut et date, accents facultatifs.", notice, error)
            + form + summary
            + '<section class="card">'
            + _table(["Type", "Titre", "Statut", "Date", "Extrait"], rows,
                     "Aucun résultat pour ces critères.")
            + "</section>")
