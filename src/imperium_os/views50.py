"""Pages V5 d'IMPERIUM OS — objectifs, maintenance, calendrier, statistiques,
automatisations, qualité, focus, écran mural, recherche plein texte.

Même contrat que views30 : corps de page HTML retourné en chaîne,
layout par web.py, données fournies par l'appelant, échappement
systématique via esc(), aucune ressource externe. Le paramètre csrf
est présent partout pour une signature uniforme, même sans formulaire.
"""
from __future__ import annotations

from .empire50 import (ACTIONS, CRITICALITIES, EQUIPMENT_STATUSES,
                       EVENT_KINDS, GOAL_STATUSES, INTERVENTION_KINDS,
                       PROJECTS, TRIGGERS)
from .views import _alert, esc, etat_vide, h_pct_class, pct_class


def _alerts(notice="", error=""):
    """Délègue à views._alert : role=alert/status + action corrective."""
    return _alert(error) + _alert(notice, "ok")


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
        f'<option value="{esc(v)}"{" selected" if v == current else ""}>{esc(v)}</option>'
        for v in values)


def _badge(text):
    """Badge coloré selon le texte du statut ; texte échappé."""
    cls = {"TERMINÉ": "on", "EN COURS": "info", "EN PAUSE": "warn",
           "ABANDONNÉ": "muted-b", "En panne": "err-b", "Critique": "err-b",
           "Haute": "warn", "En service": "on", "Terminée": "on",
           "Planifiée": "info", "En cours": "info"}.get(text, "muted-b")
    return f'<span class="badge {cls}">{esc(text)}</span>'


def _bar(percent):
    """Barre de progression accessible, pourcentage borné 0-100."""
    try:
        percent = max(0, min(100, int(float(percent or 0))))
    except (TypeError, ValueError):
        percent = 0
    return (f'<div class="progress" role="progressbar" aria-valuenow="{percent}"'
            f' aria-valuemin="0" aria-valuemax="100" aria-label="Progression {percent} %">'
            f'<span class="{pct_class(percent)}"></span></div>')


# ------------------------------------------------------------------- hub V5
def v5_hub(user, csrf, stats, kpis, integrity, notice="", error=""):
    """Corps du Centre V5 : cartes vers les modules, avec compteurs réels (stats, kpis,
    intégrité). Retourne du HTML."""
    cards = [
        ("/goals", "Objectifs impériaux", f"{stats['goals']} objectif(s), {stats['goals_done']} terminé(s)"),
        ("/maintenance", "Maintenance", f"{kpis['equipment']} équipement(s), {kpis['en_retard']} en retard, {kpis['en_panne']} en panne"),
        ("/calendar", "Calendrier impérial", f"{stats['events']} événement(s), export iCalendar"),
        ("/stats", "Statistiques et exports", "Chiffres réels de la base, exports CSV"),
        ("/automations", "Automatisations", "Règles si → alors, alertes sans doublon"),
        ("/quality", "Qualité et intégrité", "Base saine" if integrity["ok"] else "Points à vérifier"),
        ("/focus", "Concentration", f"{stats['focus_minutes']} minute(s) de focus cumulées"),
        ("/wall", "Écran mural", "Horloge et indicateurs en plein écran"),
        ("/fulltext", "Recherche plein texte", "FTS5, classement par pertinence, extraits cités"),
        ("/webhooks", "Webhooks signés", "Signaux sortants HMAC-SHA256, EMPEREUR uniquement"),
    ]
    body = _head("IMPERIUM OS V5", "Centre V5",
                 "Objectifs, maintenance réelle, calendrier, automatisations, "
                 "qualité : les capacités de la V5, toutes fonctionnelles en local.",
                 notice, error)
    body += '<div class="grid">'
    for path, title, desc in cards:
        body += (f'<a class="card link-card" href="{path}"><h2>{esc(title)}</h2>'
                 f'<p class="muted">{esc(desc)}</p></a>')
    body += "</div>"
    return body


# ---------------------------------------------------------------- objectifs
def goals_page(user, csrf, goals, can_manage, notice="", error="",
               actions_by_id=None):
    """Corps des objectifs impériaux : progression calculée, étapes cochables ;
    actions_by_id porte les fragments d'actions déjà produits. Retourne du HTML."""
    body = _head("V5 · Objectifs", "Objectifs impériaux",
                 "Vos cinq projets au même niveau, des étapes cochables, "
                 "une progression calculée — pas déclarée.", notice, error)
    if can_manage:
        body += f'''<section class="card"><h2>Nouvel objectif</h2>
        <form method="post" action="/goals">{_csrf(csrf)}
        <label>Titre <input name="title" required maxlength="200" autocomplete="off"></label>
        <label>Projet <select name="project">{_options(PROJECTS)}</select></label>
        <label>Échéance <input type="date" name="target_date"></label>
        <label>Description <textarea name="description" rows="2" maxlength="2000"></textarea></label>
        <button class="btn" type="submit">Créer l'objectif</button></form></section>'''
    if not goals:
        body += etat_vide("Aucun objectif pour le moment. Le premier pas est le plus impérial : créez-en un ci-dessus.")
    for goal in goals:
        body += f'''<section class="card"><h2>{esc(goal['title'])} {_badge(goal['status'])}</h2>
        <p class="muted">{esc(goal['project'])}{(' · échéance ' + esc(goal['target_date'])) if goal['target_date'] else ''}
        · {goal['steps_done']}/{len(goal['steps'])} étape(s) · {goal['progress']} %</p>
        {_bar(goal['progress'])}
        {('<p>' + esc(goal['description']) + '</p>') if goal['description'] else ''}
        {(actions_by_id or {}).get(goal['id'], '')}'''
        if goal["steps"]:
            body += '<ul class="checklist">'
            for step in goal["steps"]:
                mark = "✓" if step["done"] else "○"
                label = f"<s>{esc(step['title'])}</s>" if step["done"] else esc(step["title"])
                if can_manage:
                    body += (f'<li><form method="post" action="/goals/step/toggle" class="inline">'
                             f'{_csrf(csrf)}<input type="hidden" name="step_id" value="{step["id"]}">'
                             f'<button class="btn ghost small" type="submit" aria-label="Basculer l\'étape">{mark}</button></form> {label}</li>')
                else:
                    body += f"<li>{mark} {label}</li>"
            body += "</ul>"
        if can_manage:
            body += f'''<form method="post" action="/goals/step" class="inline-form">{_csrf(csrf)}
            <input type="hidden" name="goal_id" value="{goal['id']}">
            <label class="sr-only" for="step-{goal['id']}">Nouvelle étape</label>
            <input id="step-{goal['id']}" name="title" required maxlength="200" placeholder="Nouvelle étape…">
            <button class="btn ghost small" type="submit">Ajouter</button></form>
            <form method="post" action="/goals/status" class="inline-form">{_csrf(csrf)}
            <input type="hidden" name="goal_id" value="{goal['id']}">
            <label>Statut <select name="status">{_options(GOAL_STATUSES, goal['status'])}</select></label>
            <button class="btn ghost small" type="submit">Appliquer</button></form>'''
        body += "</section>"
    return body


# --------------------------------------------------------------- maintenance
def maintenance_page(user, csrf, equipment, interventions, kpis, can_manage,
                     notice="", error=""):
    """Corps de la maintenance : équipements, interventions et indicateurs ; can_manage
    autorise les formulaires. Retourne du HTML."""
    body = _head("V5 · Maintenance", "Maintenance et équipements",
                 "Registre réel pour votre travail : équipements, interventions, "
                 "préventif par échéance. Aucun équipement inventé — le registre "
                 "part de ce que vous y inscrivez.", notice, error)
    body += f'''<div class="grid stats-grid">
    <div class="card"><div class="big">{kpis['equipment']}</div><p class="muted">Équipements</p></div>
    <div class="card"><div class="big">{kpis['en_panne']}</div><p class="muted">En panne</p></div>
    <div class="card"><div class="big">{kpis['en_retard']}</div><p class="muted">Maintenances en retard</p></div>
    <div class="card"><div class="big">{kpis['dues_30j']}</div><p class="muted">Dues sous 30 jours</p></div>
    <div class="card"><div class="big">{kpis['terminees']}</div><p class="muted">Interventions terminées</p></div>
    <div class="card"><div class="big">{kpis['minutes_total']}</div><p class="muted">Minutes d'intervention</p></div>
    </div>'''
    if can_manage:
        body += f'''<section class="card"><h2>Nouvel équipement</h2>
        <form method="post" action="/maintenance/equipment">{_csrf(csrf)}
        <label>Nom <input name="name" required maxlength="200" placeholder="Ex. Convoyeur DM12-1"></label>
        <label>Code <input name="code" maxlength="80" placeholder="Référence interne / GMAO"></label>
        <label>Emplacement <input name="location" maxlength="200"></label>
        <label>Criticité <select name="criticality">{_options(CRITICALITIES, 'Normale')}</select></label>
        <label>État <select name="status">{_options(EQUIPMENT_STATUSES, 'À vérifier')}</select></label>
        <label>Préventif tous les (jours, 0 = aucun) <input type="number" name="interval_days" min="0" max="3650" value="0"></label>
        <label>Prochaine maintenance <input type="date" name="next_service"></label>
        <label>Notes <textarea name="notes" rows="2" maxlength="2000"></textarea></label>
        <button class="btn" type="submit">Inscrire l'équipement</button></form></section>'''
    if equipment:
        body += '<section class="card"><h2>Équipements</h2><div class="table-wrap"><table>'
        body += ("<thead><tr><th>Nom</th><th>Code</th><th>Emplacement</th>"
                 "<th>Criticité</th><th>État</th><th>Dernière</th>"
                 "<th>Prochaine</th></tr></thead><tbody>")
        for eq in equipment:
            due = f" ({esc(eq['due'])})" if eq["due"] else ""
            body += (f"<tr><td>{esc(eq['name'])}</td><td>{esc(eq['code'])}</td>"
                     f"<td>{esc(eq['location'])}</td><td>{_badge(eq['criticality'])}</td>"
                     f"<td>{_badge(eq['status'])}</td><td>{esc(eq['last_service'] or '—')}</td>"
                     f"<td>{esc(eq['next_service'] or '—')}{due}</td></tr>")
        body += "</tbody></table></div></section>"
    else:
        body += etat_vide("Registre vide. Inscrivez votre premier équipement ci-dessus.")
    if can_manage and equipment:
        opts = "".join(f'<option value="{e["id"]}">{esc(e["name"])}</option>'
                       for e in equipment)
        body += f'''<section class="card"><h2>Planifier une intervention</h2>
        <form method="post" action="/maintenance/intervention">{_csrf(csrf)}
        <label>Équipement <select name="equipment_id">{opts}</select></label>
        <label>Titre <input name="title" required maxlength="200"></label>
        <label>Type <select name="kind">{_options(INTERVENTION_KINDS)}</select></label>
        <label>Date prévue <input type="date" name="planned_date"></label>
        <label>Notes <textarea name="notes" rows="2" maxlength="2000"></textarea></label>
        <button class="btn" type="submit">Planifier</button></form></section>'''
    if interventions:
        body += '<section class="card"><h2>Interventions</h2><div class="table-wrap"><table>'
        body += ("<thead><tr><th>Équipement</th><th>Titre</th><th>Type</th>"
                 "<th>Statut</th><th>Prévue</th><th>Faite</th><th>Durée</th>"
                 "<th></th></tr></thead><tbody>")
        for iv in interventions:
            action = ""
            if can_manage and iv["status"] in ("Planifiée", "En cours"):
                action = (f'<form method="post" action="/maintenance/complete" class="inline">'
                          f'{_csrf(csrf)}<input type="hidden" name="intervention_id" value="{iv["id"]}">'
                          f'<input type="number" name="duration_min" min="0" placeholder="min" aria-label="Durée en minutes" class="u-w-5em">'
                          f'<button class="btn ghost small" type="submit">Terminer</button></form>')
            body += (f"<tr><td>{esc(iv['equipment_name'])}</td><td>{esc(iv['title'])}</td>"
                     f"<td>{esc(iv['kind'])}</td><td>{_badge(iv['status'])}</td>"
                     f"<td>{esc(iv['planned_date'] or '—')}</td><td>{esc(iv['done_date'] or '—')}</td>"
                     f"<td>{iv['duration_min'] or '—'}</td><td>{action}</td></tr>")
        body += "</tbody></table></div></section>"
    return body


# ---------------------------------------------------------------- calendrier
_MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
           "août", "septembre", "octobre", "novembre", "décembre")


def calendar_page(user, csrf, year, month, weeks, events, can_manage,
                  notice="", error=""):
    """Corps du calendrier impérial du mois year/month : semaines et événements.
    Retourne du HTML."""
    prev_y, prev_m = (year - 1, 12) if month == 1 else (year, month - 1)
    next_y, next_m = (year + 1, 1) if month == 12 else (year, month + 1)
    body = _head("V5 · Calendrier", f"{_MONTHS[month - 1].capitalize()} {year}",
                 "Événements, tâches à échéance et maintenances dues, "
                 "dans une seule vue. Export iCalendar pour votre téléphone.",
                 notice, error)
    body += (f'<p class="actions"><a class="btn ghost small" href="/calendar?y={prev_y}&m={prev_m}">← Mois précédent</a> '
             f'<a class="btn ghost small" href="/calendar">Aujourd\'hui</a> '
             f'<a class="btn ghost small" href="/calendar?y={next_y}&m={next_m}">Mois suivant →</a> '
             f'<a class="btn ghost small" href="/calendar.ics">Exporter .ics</a></p>')
    body += '<div class="table-wrap"><table class="calendar"><thead><tr>'
    body += "".join(f"<th>{d}</th>" for d in
                    ("Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"))
    body += "</tr></thead><tbody>"
    for week in weeks:
        body += "<tr>"
        for day in week:
            cls = "" if day["in_month"] else ' class="muted"'
            items = "".join(
                f'<div class="cal-item"><span class="badge info">{esc(i["kind"])}</span> {esc(i["title"])}</div>'
                for i in day["items"])
            body += f'<td{cls}><div class="cal-day">{day["day"]}</div>{items}</td>'
        body += "</tr>"
    body += "</tbody></table></div>"
    if can_manage:
        body += f'''<section class="card"><h2>Nouvel événement</h2>
        <form method="post" action="/calendar">{_csrf(csrf)}
        <label>Titre <input name="title" required maxlength="200"></label>
        <label>Début <input type="datetime-local" name="starts_at" required></label>
        <label>Fin <input type="datetime-local" name="ends_at"></label>
        <label>Type <select name="kind">{_options(EVENT_KINDS)}</select></label>
        <label>Notes <textarea name="notes" rows="2" maxlength="2000"></textarea></label>
        <button class="btn" type="submit">Ajouter au calendrier</button></form></section>'''
    if events:
        body += '<section class="card"><h2>Événements à venir</h2><ul>'
        for ev in events[:20]:
            body += (f"<li><b>{esc(ev['starts_at'])}</b> — {esc(ev['title'])} "
                     f"{_badge(ev['kind'])}</li>")
        body += "</ul></section>"
    return body


# -------------------------------------------------------------- statistiques
def stats_page(user, csrf, stats, can_export, notice="", error=""):
    """Corps des statistiques et exports ; can_export autorise les liens d'export.
    Retourne du HTML."""
    body = _head("V5 · Statistiques", "L'Empire en chiffres",
                 "Uniquement des agrégats réels de votre base locale.",
                 notice, error)
    tiles = [
        ("Décisions", stats["decisions"]), ("Archives", stats["documents"]),
        ("Personnel", stats["personnel"]),
        ("Tâches ouvertes", stats["tasks_open"]),
        ("Tâches terminées", stats["tasks_done"]), ("Notes", stats["notes"]),
        ("Objectifs", stats["goals"]), ("Équipements", stats["equipment"]),
        ("Interventions terminées", stats["interventions_done"]),
        ("Événements", stats["events"]),
        ("Messages à 7874", stats["chat_messages"]),
        ("Minutes de focus", stats["focus_minutes"]),
        ("Événements d'audit", stats["audit_total"]),
        ("Base (Kio)", round(stats["db_bytes"] / 1024)),
    ]
    body += '<div class="grid stats-grid">'
    for label, value in tiles:
        body += (f'<div class="card"><div class="big">{value}</div>'
                 f'<p class="muted">{esc(label)}</p></div>')
    body += "</div>"
    if stats["decisions_by_status"]:
        body += '<section class="card"><h2>Décisions par statut</h2>'
        total = max(1, sum(stats["decisions_by_status"].values()))
        for status, n in sorted(stats["decisions_by_status"].items()):
            body += (f'<p>{_badge(status)} {n}</p>' + _bar(round(100 * n / total)))
        body += "</section>"
    if stats["audit_30d"]:
        peak = max(d["n"] for d in stats["audit_30d"]) or 1
        body += '<section class="card"><h2>Activité — 30 derniers jours</h2><div class="spark" role="img" aria-label="Activité quotidienne">'
        for d in stats["audit_30d"]:
            height = max(4, round(100 * d["n"] / peak))
            body += (f'<span class="spark-bar {h_pct_class(height)}"'
                     f' title="{esc(d["day"])} : {d["n"]} événement(s)"></span>')
        body += "</div></section>"
    if can_export:
        body += '<section class="card"><h2>Exports CSV</h2><p class="actions">'
        for module in ("decisions", "personnel", "objectifs", "equipements",
                       "interventions", "evenements", "audit"):
            body += f'<a class="btn ghost small" href="/export/{module}.csv">{esc(module)}.csv</a> '
        body += "</p></section>"
    return body


# ----------------------------------------------------------- automatisations
def automations_page(user, csrf, rules, produced, can_manage,
                     notice="", error=""):
    """Corps des automatisations : règles si-alors et productions récentes. Retourne du
    HTML."""
    body = _head("V5 · Automatisations", "Règles si → alors",
                 "7874 surveille vos échéances et produit des alertes, "
                 "sans doublon le même jour. Rien ne part vers l'extérieur.",
                 notice, error)
    if produced:
        body += '<section class="card"><h2>Alertes produites</h2><ul>'
        body += "".join(f"<li>{esc(p)}</li>" for p in produced)
        body += "</ul></section>"
    if can_manage:
        triggers = "".join(f'<option value="{esc(k)}">{esc(v)}</option>'
                           for k, v in TRIGGERS.items())
        actions = "".join(f'<option value="{esc(k)}">{esc(v)}</option>'
                          for k, v in ACTIONS.items())
        body += f'''<section class="card"><h2>Nouvelle règle</h2>
        <form method="post" action="/automations">{_csrf(csrf)}
        <label>Nom <input name="name" required maxlength="200" placeholder="Ex. Relance des tâches échues"></label>
        <label>Si… <select name="trigger_kind">{triggers}</select></label>
        <label>Alors… <select name="action_kind">{actions}</select></label>
        <label>Texte (optionnel) <input name="action_value" maxlength="500"></label>
        <button class="btn" type="submit">Créer la règle</button></form>
        <form method="post" action="/automations/run">{_csrf(csrf)}
        <button class="btn ghost" type="submit">Exécuter maintenant</button></form></section>'''
    if rules:
        body += '<section class="card"><h2>Règles</h2><div class="table-wrap"><table>'
        body += ("<thead><tr><th>Nom</th><th>Si</th><th>Alors</th><th>État</th>"
                 "<th>Exécutions</th><th></th></tr></thead><tbody>")
        for rule in rules:
            toggle = ""
            if can_manage:
                toggle = (f'<form method="post" action="/automations/toggle" class="inline">'
                          f'{_csrf(csrf)}<input type="hidden" name="automation_id" value="{rule["id"]}">'
                          f'<button class="btn ghost small" type="submit">'
                          f'{"Désactiver" if rule["enabled"] else "Activer"}</button></form>')
            body += (f"<tr><td>{esc(rule['name'])}</td>"
                     f"<td>{esc(TRIGGERS.get(rule['trigger_kind'], rule['trigger_kind']))}</td>"
                     f"<td>{esc(ACTIONS.get(rule['action_kind'], rule['action_kind']))}</td>"
                     f"<td>{_badge('Active' if rule['enabled'] else 'Inactive')}</td>"
                     f"<td>{rule['run_count']}</td><td>{toggle}</td></tr>")
        body += "</tbody></table></div></section>"
    else:
        body += etat_vide("Aucune règle d'automatisation. Créez la première ci-dessus.")
    return body


# -------------------------------------------------------------------- qualité
def quality_page(user, csrf, report, log, repair, can_manage,
                 notice="", error=""):
    """Corps de la qualité et de l'intégrité : rapport de contrôles, journal et
    réparation éventuelle. Retourne du HTML."""
    body = _head("V5 · Qualité", "Intégrité et auto-réparation",
                 "7874 vérifie sa propre base et répare ce qui peut l'être "
                 "sans risque. Jamais de suppression de données métier.",
                 notice, error)
    body += '<section class="card"><h2>Contrôles</h2><ul>'
    for check in report["checks"]:
        body += (f"<li>{'✓' if check['ok'] else '✗'} <b>{esc(check['name'])}</b>"
                 f" — {esc(check['detail'])}</li>")
    body += f"</ul><p class=\"muted\">Base : {round(report['db_bytes'] / 1024)} Kio</p>"
    if can_manage:
        body += (f'<form method="post" action="/quality/repair">{_csrf(csrf)}'
                 '<button class="btn" type="submit">Lancer l\'auto-réparation sûre</button></form>')
    body += "</section>"
    if repair:
        body += '<section class="card"><h2>Réparation effectuée</h2><ul>'
        body += "".join(f"<li>{esc(a)}</li>" for a in repair["actions"])
        body += "</ul></section>"
    if log:
        body += '<section class="card"><h2>Journal de qualité</h2><div class="table-wrap"><table>'
        body += "<thead><tr><th>Date</th><th>Type</th><th>Résumé</th></tr></thead><tbody>"
        for entry in log:
            body += (f"<tr><td>{esc(entry['created_at'][:19])}</td>"
                     f"<td>{esc(entry['kind'])}</td><td>{esc(entry['summary'])}</td></tr>")
        body += "</tbody></table></div></section>"
    return body


# ---------------------------------------------------------------------- focus
def focus_page(user, csrf, stats, notice="", error=""):
    """Corps de la concentration : sessions de focus et totaux. Retourne du HTML."""
    body = _head("V5 · Concentration", "Session de concentration",
                 "Un minuteur impérial : choisissez une durée, travaillez, "
                 "7874 enregistre la session terminée.", notice, error)
    body += f'''<div class="grid stats-grid">
    <div class="card"><div class="big">{stats['sessions']}</div><p class="muted">Sessions</p></div>
    <div class="card"><div class="big">{stats['minutes_total']}</div><p class="muted">Minutes au total</p></div>
    <div class="card"><div class="big">{stats['minutes_7j']}</div><p class="muted">Minutes sur 7 jours</p></div>
    </div>
    <section class="card focus-card">
    <div class="focus-clock" id="focus-clock" aria-live="polite">25:00</div>
    <label>Tâche <input id="focus-task" maxlength="200" placeholder="Sur quoi travaillez-vous ?"></label>
    <label>Durée (minutes) <input id="focus-minutes" type="number" min="1" max="600" value="25"></label>
    <p class="actions">
      <button class="btn" type="button" id="focus-start">Commencer</button>
      <button class="btn ghost" type="button" id="focus-stop" disabled>Arrêter</button>
    </p>
    <form method="post" action="/focus" id="focus-form">{_csrf(csrf)}
      <input type="hidden" name="minutes" id="focus-done-minutes" value="25">
      <input type="hidden" name="task" id="focus-done-task" value="">
    </form>
    <p class="muted">À la fin du minuteur, la session est enregistrée automatiquement.</p>
    </section>
    <script nonce="__IMPERIUM_CSP_NONCE__">
    (function() {{
      var timer = null, remaining = 0, total = 0;
      var clock = document.getElementById('focus-clock');
      var startBtn = document.getElementById('focus-start');
      var stopBtn = document.getElementById('focus-stop');
      function fmt(s) {{ var m = Math.floor(s / 60), r = s % 60;
        return (m < 10 ? '0' : '') + m + ':' + (r < 10 ? '0' : '') + r; }}
      function tick() {{ remaining -= 1; clock.textContent = fmt(Math.max(0, remaining));
        if (remaining <= 0) {{ clearInterval(timer); timer = null;
          document.getElementById('focus-done-minutes').value = total;
          document.getElementById('focus-done-task').value =
            document.getElementById('focus-task').value;
          document.getElementById('focus-form').submit(); }} }}
      startBtn.addEventListener('click', function() {{
        total = Math.max(1, Math.min(600,
          parseInt(document.getElementById('focus-minutes').value, 10) || 25));
        remaining = total * 60; clock.textContent = fmt(remaining);
        startBtn.disabled = true; stopBtn.disabled = false;
        timer = setInterval(tick, 1000); }});
      stopBtn.addEventListener('click', function() {{
        if (timer) clearInterval(timer); timer = null;
        clock.textContent = fmt(total * 60);
        startBtn.disabled = false; stopBtn.disabled = true; }});
    }})();
    </script>'''
    return body


# ----------------------------------------------------------------- écran mural
# V7.5 : rotation automatique des panneaux, pause au survol/clavier,
# prefers-reduced-motion respecté, alertes visuelles/sonores
# optionnelles désactivées par défaut. Aucun mécanisme de persistance
# n'existe pour l'écran mural : la configuration vit dans les
# paramètres d'URL validés ci-dessous (formulaire GET de la page,
# lien partageable/mémorisable par le navigateur kiosque).
# Branchement coordinateur (web50.py) :
#   views50.wall_page(user, csrf, ..., notice, error,
#                     config=views50.parse_wall_params(query))

WALL_PANELS = ("horloge", "indicateurs", "objectifs")
_WALL_TRUE = {"1", "true", "oui", "on", "yes"}
_WALL_FALSE = {"0", "false", "non", "off", "no", ""}


def _wall_first(value):
    """Première valeur d'un paramètre d'URL répété, ou la valeur telle quelle."""
    if isinstance(value, (list, tuple)):
        return value[0] if value else ""
    return value


def _wall_bool(query, name, default, configured):
    """Booléen d'URL de l'écran mural ; configured distingue case décochée et paramètre
    absent."""
    if name not in query:
        return False if configured else default
    raw = str(_wall_first(query.get(name)) or "").strip().lower()
    if raw in _WALL_TRUE:
        return True
    if raw in _WALL_FALSE:
        return False
    return default


def _wall_int(query, name, default, minimum, maximum):
    """Entier d'URL borné, défaut si illisible : jamais d'exception."""
    try:
        value = int(str(_wall_first(query.get(name))).strip())
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def parse_wall_params(query=None):
    """Valide les paramètres d'URL de l'écran mural ; jamais d'exception.

    rotation (défaut oui), intervalle en secondes (5-120, défaut 15),
    panels (sous-ensemble de WALL_PANELS, défaut tous),
    alerte_visuelle / alerte_sonore (défaut non), refresh en secondes
    (0 = jamais, sinon 60-3600, défaut 300). Le marqueur
    ``configured=1`` du formulaire distingue « case décochée » de
    « paramètre absent ». Toute valeur invalide retombe sur le défaut.
    """
    query = query if isinstance(query, dict) else {}
    configured = str(_wall_first(query.get("configured")) or "") == "1"
    raw_panels = query.get("panels")
    if isinstance(raw_panels, (list, tuple)):
        wanted = [str(p).strip().lower() for p in raw_panels]
    elif raw_panels:
        wanted = [p.strip().lower() for p in str(raw_panels).split(",")]
    else:
        wanted = []
    panels = [p for p in WALL_PANELS if p in wanted] or list(WALL_PANELS)
    refresh = _wall_int(query, "refresh", 300, 0, 3600)
    if 0 < refresh < 60:
        refresh = 60
    return {
        "rotation": _wall_bool(query, "rotation", True, configured),
        "interval": _wall_int(query, "interval", 15, 5, 120),
        "panels": panels,
        "alerte_visuelle": _wall_bool(query, "alerte_visuelle", False,
                                      configured),
        "alerte_sonore": _wall_bool(query, "alerte_sonore", False,
                                    configured),
        "refresh": refresh,
    }


_WALL_SOUND_JS = """
      // Alerte sonore opt-in : les navigateurs interdisent le son sans
      // geste de l'utilisateur, le bip part donc au premier geste
      // (clic ou touche) si une alerte est présente. Aucun fichier.
      var soundArmed = true;
      function beep() {
        if (!soundArmed) { return; }
        soundArmed = false;
        try {
          var ctx = new (window.AudioContext ||
                         window.webkitAudioContext)();
          var osc = ctx.createOscillator(), gain = ctx.createGain();
          osc.frequency.value = 880; gain.gain.value = 0.08;
          osc.connect(gain); gain.connect(ctx.destination);
          osc.start(); osc.stop(ctx.currentTime + 0.35);
        } catch (e) { /* son indisponible : l'alerte visuelle reste */ }
      }
      if (wall.getAttribute('data-alerte') === '1') {
        document.addEventListener('pointerdown', beep, {once: true});
        document.addEventListener('keydown', beep, {once: true});
      }
"""


def wall_page(user, csrf, stats, kpis, goals, notice="", error="",
              config=None):
    """Corps de l'écran mural plein écran : horloge, indicateurs, objectifs ; config
    porte les paramètres validés de l'URL. Retourne du HTML."""
    cfg = parse_wall_params(config)
    active_goals = [g for g in goals if g["status"] == "EN COURS"][:5]
    try:
        retard = int(kpis.get("en_retard") or 0)
    except (TypeError, ValueError, AttributeError):
        retard = 0
    panels_html = {}
    panels_html["horloge"] = (
        '<section class="wall-panel" data-wall-panel="horloge" '
        'aria-label="Horloge">'
        '<div class="wall-clock" id="wall-clock" aria-label="Heure">'
        '--:--:--</div><div class="wall-date" id="wall-date"></div>'
        '</section>')
    panels_html["indicateurs"] = f'''<section class="wall-panel"
    data-wall-panel="indicateurs" aria-label="Indicateurs">
    <div class="grid stats-grid">
      <div class="card"><div class="big">{esc(stats['tasks_open'])}</div><p class="muted">Tâches ouvertes</p></div>
      <div class="card"><div class="big">{esc(kpis['en_retard'])}</div><p class="muted">Maintenances en retard</p></div>
      <div class="card"><div class="big">{esc(stats['decisions'])}</div><p class="muted">Décisions au registre</p></div>
      <div class="card"><div class="big">{esc(stats['goals'])}</div><p class="muted">Objectifs</p></div>
    </div></section>'''
    if active_goals:
        objectifs = ('<section class="wall-panel card" '
                     'data-wall-panel="objectifs" '
                     'aria-label="Objectifs en cours">'
                     '<h2>Objectifs en cours</h2>')
        for goal in active_goals:
            objectifs += (f"<p>{esc(goal['title'])} — "
                          f"{esc(goal['progress'])} %</p>"
                          + _bar(goal["progress"]))
        objectifs += "</section>"
    else:
        objectifs = ('<section class="wall-panel card" '
                     'data-wall-panel="objectifs" '
                     'aria-label="Objectifs en cours">'
                     '<h2>Objectifs en cours</h2>'
                     '<p class="muted">Aucun objectif en cours.</p>'
                     '</section>')
    panels_html["objectifs"] = objectifs

    alert_html = ""
    if cfg["alerte_visuelle"] and retard > 0:
        alert_html = (f'<div class="wall-alert" role="alert">'
                      f'{retard} maintenance(s) en retard — '
                      f'attention requise, Votre Majesté.</div>')
    sound_js = _WALL_SOUND_JS if cfg["alerte_sonore"] else ""

    def coche(name):
        """Aide locale : voir le contexte de la fonction englobante."""
        return " checked" if cfg[name] else ""

    panel_boxes = "".join(
        f'<label><input type="checkbox" name="panels" value="{p}"'
        f'{" checked" if p in cfg["panels"] else ""}> {p}</label>'
        for p in WALL_PANELS)
    # notice/error viennent de l'appelant (message flash) : les
    # afficher, sinon ils disparaissent sans trace. Vide = aucun
    # changement du HTML produit.
    body = _alerts(notice, error) + f'''<section class="wall" id="wall"
    data-rotation="{1 if cfg['rotation'] else 0}"
    data-interval="{cfg['interval']}" data-refresh="{cfg['refresh']}"
    data-alerte="{1 if retard > 0 else 0}">
    {alert_html}
    {''.join(panels_html[p] for p in cfg['panels'])}
    <p class="muted" id="wall-status" aria-live="polite"></p>
    <p class="wall-controls">
      <button class="btn ghost" type="button" id="wall-prev">
      ← Panneau précédent</button>
      <button class="btn ghost" type="button" id="wall-pause"
      aria-pressed="false">Pause</button>
      <button class="btn ghost" type="button" id="wall-next">
      Panneau suivant →</button>
      <button class="btn ghost" type="button" id="wall-fullscreen">
      Plein écran</button>
    </p>
    <details class="wall-config card">
      <summary>Configuration de l'écran mural</summary>
      <p class="muted">Réglages portés par l'adresse (paramètres
      d'URL validés) : mémorisez le lien sur l'écran kiosque.
      Alertes désactivées par défaut ; le son exige un premier geste
      (règle des navigateurs).</p>
      <form method="get" action="/wall">
        <input type="hidden" name="configured" value="1">
        <div class="wall-config-grid">
          <label><input type="checkbox" name="rotation" value="1"
            {coche('rotation')}> Rotation automatique</label>
          <label>Intervalle (s)
            <input type="number" name="interval" min="5" max="120"
              value="{cfg['interval']}" class="u-w-5em"></label>
          <label>Rafraîchissement (s, 0 = jamais)
            <input type="number" name="refresh" min="0" max="3600"
              value="{cfg['refresh']}" class="u-w-6em"></label>
          <label><input type="checkbox" name="alerte_visuelle"
            value="1"{coche('alerte_visuelle')}> Alerte visuelle</label>
          <label><input type="checkbox" name="alerte_sonore"
            value="1"{coche('alerte_sonore')}> Alerte sonore</label>
          <fieldset><legend>Panneaux</legend>{panel_boxes}</fieldset>
          <button class="btn" type="submit">Appliquer</button>
        </div>
      </form>
    </details>
    <script nonce="__IMPERIUM_CSP_NONCE__">
    (function() {{
      var wall = document.getElementById('wall');
      var panels = Array.prototype.slice.call(
        wall.querySelectorAll('[data-wall-panel]'));
      var status = document.getElementById('wall-status');
      var pauseBtn = document.getElementById('wall-pause');
      var reduced = window.matchMedia(
        '(prefers-reduced-motion: reduce)').matches;
      var rotation = wall.getAttribute('data-rotation') === '1'
        && !reduced && panels.length > 1;
      var interval = parseInt(wall.getAttribute('data-interval'), 10)
        || 15;
      var index = 0, timer = null, manualPause = false, hoverPause = false;
      function label(panel) {{
        return panel.getAttribute('aria-label') || 'Panneau'; }}
      function show(i) {{
        index = ((i % panels.length) + panels.length) % panels.length;
        panels.forEach(function(panel, j) {{
          panel.hidden = rotation && j !== index; }});
        status.textContent = rotation
          ? 'Panneau ' + (index + 1) + ' sur ' + panels.length
            + ' : ' + label(panels[index])
            + ((manualPause || hoverPause) ? ' (en pause)' : '')
          : (reduced
             ? 'Rotation désactivée (mouvement réduit demandé).'
             : 'Rotation désactivée : tous les panneaux sont affichés.');
      }}
      function schedule() {{
        if (timer) {{ clearInterval(timer); timer = null; }}
        if (rotation && !manualPause && !hoverPause
            && !document.hidden) {{
          timer = setInterval(function() {{ show(index + 1); }},
                              interval * 1000);
        }}
        pauseBtn.setAttribute('aria-pressed',
                              manualPause ? 'true' : 'false');
        pauseBtn.textContent = manualPause ? 'Reprendre' : 'Pause';
      }}
      function step(delta) {{ manualPause = true; show(index + delta);
        schedule(); }}
      document.getElementById('wall-prev')
        .addEventListener('click', function() {{ step(-1); }});
      document.getElementById('wall-next')
        .addEventListener('click', function() {{ step(1); }});
      pauseBtn.addEventListener('click', function() {{
        manualPause = !manualPause; show(index); schedule(); }});
      // Pause au survol et au focus clavier dans l'écran mural.
      wall.addEventListener('mouseenter', function() {{
        hoverPause = true; show(index); schedule(); }});
      wall.addEventListener('mouseleave', function() {{
        hoverPause = false; show(index); schedule(); }});
      wall.addEventListener('focusin', function() {{
        hoverPause = true; schedule(); }});
      wall.addEventListener('focusout', function() {{
        hoverPause = false; schedule(); }});
      wall.addEventListener('keydown', function(e) {{
        if (e.target.closest('input, select, textarea')) {{ return; }}
        if (e.key === 'ArrowRight') {{ step(1); }}
        else if (e.key === 'ArrowLeft') {{ step(-1); }}
        else if (e.key === 'Escape' || e.key === 'p') {{
          manualPause = !manualPause; show(index); schedule(); }}
      }});
      document.addEventListener('visibilitychange', schedule);
      document.getElementById('wall-fullscreen')
        .addEventListener('click', function() {{
          if (document.documentElement.requestFullscreen) {{
            document.documentElement.requestFullscreen(); }}
        }});
      function pad(n) {{ return (n < 10 ? '0' : '') + n; }}
      function tick() {{
        var clock = document.getElementById('wall-clock');
        var date = document.getElementById('wall-date');
        if (!clock) {{ return; }}
        var d = new Date();
        clock.textContent = pad(d.getHours()) + ':'
          + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
        if (date) {{ date.textContent = d.toLocaleDateString('fr-FR',
          {{weekday: 'long', day: 'numeric', month: 'long',
            year: 'numeric'}}); }}
      }}
      tick(); setInterval(tick, 1000);
      var refresh = parseInt(wall.getAttribute('data-refresh'), 10);
      if (refresh > 0) {{
        setTimeout(function() {{ location.reload(); }}, refresh * 1000);
      }}
      show(0); schedule();
      {sound_js}
    }})();
    </script></section>'''
    return body


# ---------------------------------------------------------- recherche FTS5
def fulltext_page(user, csrf, query, results, fts_ok, notice="", error=""):
    """Corps de la recherche plein texte : requête et résultats classés ; fts_ok dit si
    FTS5 est disponible. Retourne du HTML."""
    body = _head("V5 · Recherche", "Recherche plein texte",
                 "Archives, décisions, notes et tâches classées par pertinence"
                 + (" (FTS5)." if fts_ok else " (repli LIKE : FTS5 absent de ce SQLite)."),
                 notice, error)
    body += f'''<form method="get" action="/fulltext" class="searchbar" role="search">
    <label class="sr-only" for="ft-q">Rechercher</label>
    <input id="ft-q" name="q" value="{esc(query)}" placeholder="Mots-clés… (accents facultatifs)">
    <button class="btn" type="submit">Rechercher</button></form>
    <form method="post" action="/fulltext/reindex" class="inline-form">{_csrf(csrf)}
    <button class="btn ghost small" type="submit">Reconstruire l'index</button></form>'''
    if query and not results:
        body += etat_vide("Aucun résultat. Essayez d'autres mots, vérifiez l'orthographe, ou reconstruisez l'index ci-dessus.")
    for result in results:
        body += (f'<section class="card"><h2>{esc(result["title"])}</h2>'
                 f'<p class="muted">{esc(result["kind"])}'
                 f'{(" · " + esc(result["status"])) if result["status"] else ""}</p>'
                 f'{("<p>" + esc(result["extract"]) + "</p>") if result["extract"] else ""}</section>')
    return body


# ----------------------------------------------------------------- webhooks
def webhooks_page(user, csrf, hooks, notice="", error="", new_secret=""):
    """Corps des webhooks signés : liste et gestion ; new_secret n'est affiché qu'à la
    création. Retourne du HTML."""
    body = _head("Intégrations V5", "Webhooks signés",
                 "Signaux sortants signés HMAC-SHA256 (en-tête "
                 "X-Imperium-Signature). Aucune redirection suivie, "
                 "délai 5 secondes, statut honnête. EMPEREUR uniquement.",
                 notice, error)
    if new_secret:
        body += ('<div class="card"><h2>Secret du nouveau webhook</h2>'
                 '<p class="muted">Copiez-le maintenant : il ne sera plus '
                 'affiché. Le destinataire vérifie la signature avec ce '
                 'secret.</p><p class="u-wb-break-all"><code>'
                 + esc(new_secret) + "</code></p></div>")
    rows = ""
    for h in hooks:
        state = "Actif" if h["enabled"] else "Désactivé"
        rows += (
            "<tr><td><strong>" + esc(h["name"]) + "</strong></td>"
            "<td class='u-wb-break-all'>" + esc(h["url"]) + "</td>"
            "<td>" + esc(h["event"]) + "</td><td>" + _badge(state) + "</td>"
            "<td>" + esc(h["last_status"] or "—") + "</td>"
            "<td><form method='post' action='/webhooks/test' class='inline'>"
            + _csrf(csrf)
            + f"<input type='hidden' name='webhook_id' value='{int(h['id'])}'>"
            "<button class='btn ghost small' type='submit'>Tester</button></form> "
            "<form method='post' action='/webhooks/toggle' class='inline'>"
            + _csrf(csrf)
            + f"<input type='hidden' name='webhook_id' value='{int(h['id'])}'>"
            "<button class='btn ghost small' type='submit'>"
            + ("Désactiver" if h["enabled"] else "Activer") + "</button></form> "
            "<form method='post' action='/webhooks/delete' class='inline'>"
            + _csrf(csrf)
            + f"<input type='hidden' name='webhook_id' value='{int(h['id'])}'>"
            "<button class='btn ghost small' type='submit'>Supprimer</button>"
            "</form></td></tr>")
    if rows:
        body += ("<div class='card table-wrap'><table><thead><tr><th>Nom</th>"
                 "<th>URL</th><th>Événement</th><th>État</th><th>Dernier test</th>"
                 "<th>Actions</th></tr></thead><tbody>" + rows
                 + "</tbody></table></div>")
    else:
        body += ('<div class="card"><p class="muted">Aucun webhook. '
                 "Créez-en un pour signaler un événement à un autre système "
                 "de votre réseau.</p></div>")
    body += f"""
    <div class="card"><h2>Nouveau webhook</h2>
      <form method="post" action="/webhooks" class="form-grid">{_csrf(csrf)}
        <label>Nom <input name="name" maxlength="120" required
          placeholder="Ex. Signal vers NOVA OS"></label>
        <label>URL <input name="url" maxlength="500" required
          placeholder="http://192.168.1.50:9000/hook"></label>
        <label>Événement <input name="event" maxlength="60" value="test"></label>
        <button class="btn" type="submit">Créer le webhook</button>
      </form></div>"""
    return body
