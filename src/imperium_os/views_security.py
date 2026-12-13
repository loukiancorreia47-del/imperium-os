"""Vue « Sécurité » (V6.5) : audit intégré, anomalies, sauvegarde chiffrée.

Nouveau fichier : le coordinateur câble la route (suggestion :
GET /securite, EMPEREUR uniquement — la posture de sécurité ne se
montre pas aux autres rôles) :

    from . import security_audit, views_security
    report = security_audit.run_security_audit(
        app.db, bind_host=host, is_tls=is_tls)
    handler.page(user, csrf, "Sécurité",
                 views_security.security_audit_page(user, csrf, report))

Aucune ressource externe, échappement systématique via esc().
"""
from __future__ import annotations

from .views import esc

_STATUS_LABELS = {"ok": ("Conforme", "on"), "alerte": ("À corriger", "warn"),
                  "non_verifie": ("Non vérifié", "muted-b")}
_SEVERITY_LABELS = {"critique": "Critique", "haute": "Haute",
                    "moyenne": "Moyenne", "basse": "Basse",
                    "info": "Info", "non_verifie": "Non vérifié"}


def _badge(text: str, kind: str = "") -> str:
    return f'<span class="badge {esc(kind)}">{esc(text)}</span>'


def encrypted_backup_card(csrf: str) -> str:
    """Sauvegarde chiffrée proposée par défaut (V6.5).

    Formulaire vers la route existante /system30/encrypted-backup.
    Avertissement explicite : mot de passe perdu = sauvegarde perdue,
    aucune clé de secours n'existe. La copie locale en clair reste
    disponible mais reléguée en option secondaire dans la page
    Diagnostic (views30)."""
    return f"""
      <div class="card">
        <h2>Sauvegarde chiffrée <span class="gold">(recommandée)</span></h2>
        <p class="sub">Export complet de la base, chiffré par un mot de
        passe que vous choisissez ici : c'est la seule forme à déposer
        hors de cette machine (Drive, clé USB, autre PC). Sans ce mot
        de passe, le fichier est illisible.</p>
        <div class="alert err" role="note" style="margin:.8rem 0">
          <b>Mot de passe perdu = sauvegarde perdue.</b> Il n'existe
          aucune clé de secours, aucun moyen de récupération : notez ce
          mot de passe séparément du fichier (gestionnaire de mots de
          passe ou papier en lieu sûr), jamais dans le même dossier.</div>
        <form method="post" action="/system30/encrypted-backup">
          <input type="hidden" name="csrf" value="{esc(csrf)}">
          <label for="backup-password">Mot de passe de la sauvegarde
            (phrase de passe unique recommandée)</label>
          <input id="backup-password" name="password" type="password"
                 required minlength="12" autocomplete="new-password"
                 placeholder="Phrase de passe de la sauvegarde">
          <p style="margin-top:1.1rem"><button class="btn" type="submit">
            Télécharger la sauvegarde chiffrée</button></p>
        </form>
      </div>"""


def security_audit_page(user, csrf: str, report: dict,
                        notice: str = "", error: str = "") -> str:
    """Corps de page de l'audit de sécurité (layout appliqué par web.py)."""
    report = report if isinstance(report, dict) else {}
    checks = report.get("checks") or []
    counts = report.get("counts") or {}
    score = report.get("score", 0)
    try:
        score = max(0, min(100, int(score)))
    except (TypeError, ValueError):
        score = 0

    rows = []
    for check in checks:
        status_label, status_kind = _STATUS_LABELS.get(
            check.get("statut"), ("Non vérifié", "muted-b"))
        rows.append(
            f"<tr><td><b>{esc(check.get('titre'))}</b></td>"
            f"<td>{_badge(status_label, status_kind)}<br>"
            f"<span class=\"sub\">Gravité : "
            f"{esc(_SEVERITY_LABELS.get(check.get('gravite'), check.get('gravite')))}"
            f"</span></td>"
            f"<td>{esc(check.get('detail'))}</td>"
            f"<td>{esc(check.get('remede'))}</td></tr>")
    checks_html = (
        '<div class="table-wrap"><table><thead><tr><th>Contrôle</th>'
        "<th>État</th><th>Constat réel</th><th>Remède</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
        if rows else '<p class="sub">Aucun contrôle exécuté.</p>')

    at_rest_rows = "".join(
        f"<tr><td><b>{esc(item.get('element'))}</b></td>"
        f"<td>{esc(item.get('etat'))}</td>"
        f"<td>{esc(item.get('detail'))}</td></tr>"
        for item in (report.get("at_rest") or []))
    at_rest_html = (
        '<div class="table-wrap"><table><thead><tr><th>Élément</th>'
        "<th>État au repos</th><th>Détail honnête</th></tr></thead>"
        f"<tbody>{at_rest_rows}</tbody></table></div>"
        if at_rest_rows else "")

    events = report.get("recent_events") or []
    if events:
        event_rows = "".join(
            f"<tr><td>{esc(e.get('created_at'))}</td>"
            f"<td><b>{esc(e.get('kind'))}</b></td>"
            f"<td>{esc(_SEVERITY_LABELS.get(e.get('severity'), e.get('severity')))}</td>"
            f"<td>{esc(e.get('actor_username') or '—')}</td>"
            f"<td>{esc(e.get('ip') or '—')}</td>"
            f"<td><code>{esc(e.get('details'))}</code></td></tr>"
            for e in events)
        events_html = (
            '<div class="table-wrap"><table><thead><tr><th>Quand (UTC)</th>'
            "<th>Incident</th><th>Gravité</th><th>Compte</th><th>IP</th>"
            f"<th>Détails (sans secrets)</th></tr></thead>"
            f"<tbody>{event_rows}</tbody></table></div>")
    else:
        events_html = ('<p class="sub">Aucune anomalie détectée pour le'
                       " moment. La détection surveille les rafales"
                       " d'échecs, les IP nouvelles des comptes"
                       " privilégiés, les verrouillages répétés et les"
                       " actions sensibles hors horaires habituels.</p>")

    limites = "".join(f"<li>{esc(item)}</li>"
                      for item in (report.get("limites") or []))
    alerts = ""
    if notice:
        alerts += f'<div class="alert ok" role="status">{esc(notice)}</div>'
    if error:
        alerts += f'<div class="alert err" role="alert">{esc(error)}</div>'

    return f"""
    <p class="kicker">Ordinateur Impérial 7874 · Gardien des Systèmes</p>
    <h1>Sécurité <span class="gold">impériale</span></h1>
    <p class="sub">Audit réel de la posture de sécurité, calculé à
    l'instant sur la base et les réglages effectifs. Aucun faux vert :
    un contrôle non vérifiable est étiqueté « Non vérifié », jamais
    compté comme conforme. Généré le {esc(report.get('generated_at'))}
    (UTC).</p>
    {alerts}
    <div class="grid" style="margin-top:1.4rem">
      <div class="card"><h3>Score de sécurité</h3>
        <p class="big" style="margin-top:.6rem">{score}<span
          class="sub"> / 100</span></p>
        <div class="gauge"><i style="width:{score}%"></i></div>
        <p style="margin-top:.7rem">{_badge(report.get('grade') or '—')}</p>
        <p class="sub" style="margin-top:.6rem">Formule :
        {esc(report.get('score_formula'))}</p></div>
      <div class="card"><h3>Contrôles</h3>
        <p class="big" style="margin-top:.6rem">{esc(counts.get('ok', 0))}
          <span class="sub">conformes</span></p>
        <p class="sub" style="margin-top:.6rem">
        {esc(counts.get('alerte', 0))} à corriger ·
        {esc(counts.get('non_verifie', 0))} non vérifié(s) ·
        {esc(counts.get('total', 0))} au total.</p></div>
      {encrypted_backup_card(csrf)}
    </div>
    <h2 class="section">Constats et remèdes</h2>
    {checks_html}
    <h2 class="section">Chiffrement au repos — état honnête</h2>
    {at_rest_html}
    <h2 class="section">Anomalies récentes</h2>
    {events_html}
    <h2 class="section">Limites assumées</h2>
    <div class="card"><ul style="margin-left:1.3rem;line-height:1.9">
    {limites}</ul></div>
    """
