"""Vues HTML d'IMPERIUM OS : CSS intégré, aucune ressource externe."""
from __future__ import annotations

import html

CSS = """
:root{--bg:#07080d;--panel:#10121c;--panel2:#151827;--line:#2a2e45;--gold:#d4af37;
--gold2:#f3d97b;--text:#eceaf2;--muted:#9aa0b5;--danger:#ff5d6c;--ok:#3ddc97}
*{box-sizing:border-box;margin:0;padding:0}
body{background:radial-gradient(1200px 600px at 80% -10%,#23264a 0,transparent 60%),
radial-gradient(900px 500px at -10% 110%,#3a2c10 0,transparent 55%),var(--bg);
color:var(--text);font-family:"Segoe UI",system-ui,-apple-system,Roboto,Helvetica,Arial,sans-serif;
min-height:100vh}
a{color:var(--gold2);text-decoration:none}a:hover{text-decoration:underline}
.topbar{display:flex;align-items:center;gap:1.2rem;padding:.9rem 1.4rem;border-bottom:1px solid var(--line);
background:rgba(10,11,18,.85);backdrop-filter:blur(8px);position:sticky;top:0;z-index:10;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:.7rem;font-weight:800;letter-spacing:.18em}
.crest{width:34px;height:34px;transform:rotate(45deg);border:2px solid var(--gold);
display:grid;place-items:center;background:linear-gradient(135deg,#2a2107,#14101f)}
.crest span{transform:rotate(-45deg);color:var(--gold);font-size:15px}
nav{display:flex;gap:1rem;flex-wrap:wrap}nav a{color:var(--muted);font-weight:600}
nav a:hover{color:var(--gold2);text-decoration:none}
.spacer{flex:1}.who{color:var(--muted);font-size:.9rem}.who b{color:var(--text)}
.role{color:#0b0c12;background:linear-gradient(90deg,var(--gold),var(--gold2));
padding:.12rem .55rem;border-radius:999px;font-size:.72rem;font-weight:800;letter-spacing:.08em}
main{max-width:1180px;margin:0 auto;padding:2rem 1.4rem 3rem}
h1{font-size:2rem;letter-spacing:.04em}h1 .gold{color:var(--gold)}
.sub{color:var(--muted);margin:.4rem 0 1.6rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:1rem}
.card{background:linear-gradient(160deg,var(--panel2),var(--panel));border:1px solid var(--line);
border-radius:16px;padding:1.2rem;box-shadow:0 18px 40px rgba(0,0,0,.45)}
.card h3{color:var(--muted);font-size:.8rem;letter-spacing:.16em;text-transform:uppercase}
.big{font-size:2.4rem;font-weight:800;margin:.35rem 0;color:var(--gold2)}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);
border-radius:14px;overflow:hidden}
th,td{padding:.75rem .9rem;text-align:left;border-bottom:1px solid var(--line);font-size:.94rem}
th{color:var(--muted);letter-spacing:.1em;text-transform:uppercase;font-size:.72rem}
tr:last-child td{border-bottom:none}
.badge{padding:.1rem .55rem;border-radius:999px;font-size:.75rem;font-weight:700}
.on{background:rgba(61,220,151,.15);color:var(--ok)}.off{background:rgba(255,93,108,.15);color:var(--danger)}
.btn{display:inline-block;background:linear-gradient(90deg,var(--gold),var(--gold2));color:#141005;
border:none;padding:.7rem 1.3rem;border-radius:10px;font-weight:800;cursor:pointer;letter-spacing:.03em}
.btn:hover{filter:brightness(1.08)}.btn.ghost{background:transparent;color:var(--gold2);
border:1px solid var(--gold)}.btn.danger{background:transparent;color:var(--danger);
border:1px solid var(--danger);padding:.4rem .8rem}.btn.small{padding:.4rem .8rem}
label{display:block;color:var(--muted);font-size:.85rem;margin:.9rem 0 .3rem;font-weight:600}
input,select{width:100%;background:#0b0d16;border:1px solid var(--line);color:var(--text);
padding:.75rem .9rem;border-radius:10px;font-size:1rem}
input:focus,select:focus{outline:2px solid var(--gold);border-color:transparent}
.alert{padding:.85rem 1rem;border-radius:10px;margin-bottom:1rem;border:1px solid}
.alert.err{background:rgba(255,93,108,.12);border-color:var(--danger);color:#ffb3ba}
.alert.ok{background:rgba(61,220,151,.12);border-color:var(--ok);color:#a9f2d2}
.hero{min-height:100vh;display:grid;grid-template-columns:1.15fr .85fr}
.hero-left{padding:4rem;display:flex;flex-direction:column;justify-content:center;gap:1.2rem}
.hero-left .kicker{letter-spacing:.35em;color:var(--gold);font-weight:700;font-size:.8rem}
.hero-left h1{font-size:clamp(2.6rem,6vw,4.6rem);line-height:1.02}
.hero-left p{color:var(--muted);max-width:34rem;line-height:1.6}
.devise{border-left:3px solid var(--gold);padding-left:1rem;color:var(--gold2);font-style:italic}
.hero-right{display:flex;align-items:center;justify-content:center;padding:2rem}
.login-card{width:min(430px,100%);background:linear-gradient(165deg,#171a2c,#0e1019);
border:1px solid var(--line);border-radius:20px;padding:2rem;
box-shadow:0 30px 70px rgba(0,0,0,.6),0 0 0 1px rgba(212,175,55,.08),0 0 60px rgba(212,175,55,.07)}
.login-card h2{margin-bottom:.3rem}.login-card .sub{margin-bottom:.6rem}
.login-card .btn{width:100%;margin-top:1.2rem;padding:.85rem}
footer{color:var(--muted);text-align:center;padding:1.4rem;font-size:.85rem}
.module{display:flex;justify-content:space-between;align-items:center;gap:1rem}
textarea{width:100%;background:#0b0d16;border:1px solid var(--line);color:var(--text);
padding:.75rem .9rem;border-radius:10px;font-size:1rem;font-family:inherit}
textarea:focus{outline:2px solid var(--gold);border-color:transparent}
pre.doc{white-space:pre-wrap;word-break:break-word;background:var(--panel);
border:1px solid var(--line);border-radius:14px;padding:1.2rem;line-height:1.6}
code.secret{font-size:1.15rem;letter-spacing:.12em;color:var(--gold2);word-break:break-all}
.searchbar{display:flex;gap:.6rem}.searchbar input{flex:1}
.actions{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center}
h2.section{margin:2rem 0 1rem}
@media(max-width:860px){.hero{grid-template-columns:1fr}.hero-left{padding:2.2rem 1.4rem 0}}
"""


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _alert(message: str, kind: str = "err") -> str:
    return f'<div class="alert {kind}">{esc(message)}</div>' if message else ""


def layout(title: str, body: str, user=None, csrf: str = "") -> str:
    nav = ""
    if user is not None:
        links = ['<a href="/dashboard">Tableau de bord</a>']
        if user.can("departments.view"):
            links.append('<a href="/departments">Départements</a>')
        if user.can("decisions.view"):
            links.append('<a href="/decisions">Décisions</a>')
        if user.can("archives.view"):
            links.append('<a href="/archives">Archives</a>')
        if user.can("personnel.view"):
            links.append('<a href="/personnel">Personnel</a>')
        if user.can("search.view"):
            links.append('<a href="/search">Recherche</a>')
        if user.can("users.view"):
            links.append('<a href="/users">Comptes</a>')
        if user.can("audit.view"):
            links.append('<a href="/audit">Journal d\'audit</a>')
        if user.can("system.view"):
            links.append('<a href="/system">NOVA CORE</a>')
        links.append('<a href="/account">Mon compte</a>')
        nav = f"""
        <header class="topbar">
          <div class="brand"><div class="crest"><span>◆</span></div>IMPERIUM&nbsp;OS</div>
          <nav>{''.join(links)}</nav><div class="spacer"></div>
          <div class="who"><b>{esc(user.display_name)}</b>
            <span class="role">{esc(user.role)}</span></div>
          <form method="post" action="/logout">
            <input type="hidden" name="csrf" value="{esc(csrf)}">
            <button class="btn ghost small" type="submit">Déconnexion</button>
          </form>
        </header>"""
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} — IMPERIUM OS</title><style>{CSS}</style></head>
<body>{nav}<main>{body}</main>
<footer>IMPERIUM OS v1.0 — « Vie, peuple ensemble » ·
Comprendre. Analyser. Organiser. Exécuter. Vérifier. Archiver.</footer>
</body></html>"""


def auth_page(title: str, heading: str, intro: str, action: str,
              csrf: str, error: str = "", setup: bool = False) -> str:
    display_field = """
      <label for="display_name">Nom affiché</label>
      <input id="display_name" name="display_name" autocomplete="name"
             placeholder="Sa Majesté Impériale">""" if setup else ""
    confirm_field = """
      <label for="password2">Confirmez le mot de passe</label>
      <input id="password2" name="password2" type="password"
             autocomplete="new-password" required>""" if setup else ""
    autocomplete = "new-password" if setup else "current-password"
    body = f"""
    <section class="hero">
      <div class="hero-left">
        <div class="kicker">ORDINATEUR IMPÉRIAL 7874 · ACCÈS RESTREINT</div>
        <h1>IMPERIUM <span class="gold">OS</span></h1>
        <p>L'environnement informatique de l'Empire : identité, rôles, permissions,
        supervision. Chaque accès est journalisé. Chaque décision laisse une trace.</p>
        <p class="devise">« Vie, peuple ensemble »</p>
      </div>
      <div class="hero-right"><div class="login-card">
        <h2>{esc(heading)}</h2><p class="sub">{esc(intro)}</p>
        {_alert(error)}
        <form method="post" action="{esc(action)}">
          <input type="hidden" name="csrf" value="{esc(csrf)}">
          <label for="username">Identifiant impérial</label>
          <input id="username" name="username" autocomplete="username" required autofocus>
          {display_field}
          <label for="password">Mot de passe</label>
          <input id="password" name="password" type="password"
                 autocomplete="{autocomplete}" required>
          {confirm_field}
          <button class="btn" type="submit">{'Fonder l’Empire' if setup else 'Entrer dans l’Empire'}</button>
        </form>
      </div></div>
    </section>"""
    # Page d'authentification plein écran, sans le <main> du layout classique.
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} — IMPERIUM OS</title><style>{CSS}main{{padding:0;max-width:none}}</style></head>
<body><main>{body}</main></body></html>"""


def _status_badge(status: str) -> str:
    kind = {"VALIDÉ": "on", "Actif": "on", "ARCHIVÉ": "off", "Archivé": "off",
            "Suspendu": "off", "À VÉRIFIER": "off"}.get(status, "")
    cls = f"badge {kind}".strip()
    return f'<span class="{cls}">{esc(status)}</span>'


def _events_table(events, with_ip: bool = False) -> str:
    rows = ""
    for e in events:
        ip_cell = f"<td>{esc(e['ip'] or '—')}</td>" if with_ip else ""
        rows += (f"<tr><td>{esc(e['created_at'])}</td><td>{esc(e['event'])}</td>"
                 f"<td>{esc(e['actor_username'] or '—')}</td>"
                 f"<td>{esc(e['details'])}</td>{ip_cell}</tr>")
    cols = 5 if with_ip else 4
    rows = rows or f'<tr><td colspan="{cols}">Aucun événement pour le moment.</td></tr>'
    ip_head = "<th>IP</th>" if with_ip else ""
    return (f"<table><tr><th>Date (UTC)</th><th>Événement</th><th>Acteur</th>"
            f"<th>Détail</th>{ip_head}</tr>{rows}</table>")


def dashboard(user, stats: dict, module_stats: dict, departments, events) -> str:
    chancellor = module_stats.get("grand_chancelier")
    chancellor_text = (esc(chancellor) if chancellor
                       else "Poste vacant — aucune nomination à ce jour")
    dept_rows = "".join(
        f"<tr><td>{esc(d['position'])}</td><td>{esc(d['name'])}</td>"
        f"<td>{esc(d['director'] or '—')}</td><td>{_status_badge(d['status'])}</td>"
        f"<td>{esc(d['effectif'])}</td></tr>" for d in departments)
    return f"""
    <h1>Tableau de bord <span class="gold">impérial</span></h1>
    <p class="sub">Bienvenue, {esc(user.display_name)}. L'Empire est en ordre,
    les archives veillent.</p>
    <div class="grid">
      <div class="card"><h3>Départements</h3>
        <div class="big">{module_stats['departements']}</div>
        <p class="sub">{module_stats['departements_a_retrouver']} nom(s) à retrouver</p></div>
      <div class="card"><h3>Décisions impériales</h3>
        <div class="big">{module_stats['decisions']}</div>
        <p class="sub">{module_stats['decisions_validees']} validée(s) ·
        {module_stats['decisions_a_verifier']} à vérifier</p></div>
      <div class="card"><h3>Archives documentaires</h3>
        <div class="big">{module_stats['documents']}</div>
        <p class="sub">Documents au registre</p></div>
      <div class="card"><h3>Personnel actif</h3>
        <div class="big">{module_stats['personnel_actif']}</div>
        <p class="sub">Grand Chancelier : {chancellor_text}</p></div>
      <div class="card"><h3>Comptes impériaux</h3><div class="big">{stats['utilisateurs']}</div>
        <p class="sub">{stats['utilisateurs_actifs']} actif(s) ·
        {stats['sessions_actives']} session(s) ouverte(s)</p></div>
      <div class="card"><h3>Événements d'audit</h3><div class="big">{stats['evenements_audit']}</div>
        <p class="sub">Traces conservées</p></div>
    </div>
    <h2 class="section">État des départements</h2>
    <table><tr><th>#</th><th>Département</th><th>Directeur</th><th>Statut</th>
    <th>Effectif actif</th></tr>{dept_rows}</table>
    <h2 class="section">Activité récente</h2>
    {_events_table(events)}
    """


def users_page(user, users, csrf: str, error: str = "", notice: str = "") -> str:
    rows = []
    for u in users:
        badge = ('<span class="badge on">Actif</span>' if u.is_active
                 else '<span class="badge off">Révoqué</span>')
        flags = []
        if u.totp_enabled:
            flags.append('<span class="badge on">2FA</span>')
        if u.must_change_password:
            flags.append('<span class="badge off">Mot de passe temporaire</span>')
        actions = []
        if user.can("users.revoke") and u.role != "EMPEREUR" and u.id != user.id:
            verb, label, cls = (("revoke", "Révoquer", "btn danger") if u.is_active
                                else ("reactivate", "Réactiver", "btn ghost small"))
            actions.append(
                f'<form method="post" action="/users/{u.id}/{verb}">'
                f'<input type="hidden" name="csrf" value="{esc(csrf)}">'
                f'<button class="{cls}" type="submit">{label}</button></form>')
        if user.can("users.reset") and u.id != user.id:
            actions.append(
                f'<form method="post" action="/users/{u.id}/reset-password">'
                f'<input type="hidden" name="csrf" value="{esc(csrf)}">'
                f'<input name="temporary_password" type="password" required '
                f'placeholder="Mot de passe temporaire (10+)" '
                f'autocomplete="new-password" style="width:auto">'
                f'<button class="btn ghost small" type="submit">Réinitialiser</button></form>')
            if u.totp_enabled:
                actions.append(
                    f'<form method="post" action="/users/{u.id}/reset-totp">'
                    f'<input type="hidden" name="csrf" value="{esc(csrf)}">'
                    f'<button class="btn ghost small" type="submit">Réinitialiser la 2FA</button></form>')
        rows.append(
            f"<tr><td><b>{esc(u.username)}</b></td><td>{esc(u.display_name)}</td>"
            f'<td><span class="role">{esc(u.role)}</span></td><td>{badge} {" ".join(flags)}</td>'
            f"<td>{esc(u.last_login_at or '—')}</td>"
            f'<td><div class="actions">{"".join(actions)}</div></td></tr>')
    create_form = ""
    if user.can("users.create"):
        create_form = f"""
        <div class="card" style="margin-top:1.6rem">
          <h2>Créer un compte</h2>
          <form method="post" action="/users">
            <input type="hidden" name="csrf" value="{esc(csrf)}">
            <label>Identifiant</label><input name="username" required>
            <label>Nom affiché</label><input name="display_name">
            <label>Rôle</label>
            <select name="role"><option>AGENT</option><option>ADMINISTRATEUR</option></select>
            <label>Mot de passe initial (10 caractères minimum)</label>
            <input name="password" type="password" autocomplete="new-password" required>
            <p style="margin-top:1.1rem"><button class="btn" type="submit">Créer le compte</button></p>
          </form>
        </div>"""
    return f"""
    <h1>Comptes <span class="gold">impériaux</span></h1>
    <p class="sub">IMPERIAL IDENTITY — rôles et permissions minimales, révocation
    immédiate, réinitialisation par l'EMPEREUR, double authentification TOTP.</p>
    {_alert(error)}{_alert(notice, 'ok')}
    <table><tr><th>Identifiant</th><th>Nom</th><th>Rôle</th><th>État</th>
    <th>Dernière connexion (UTC)</th><th>Actions</th></tr>{''.join(rows)}</table>
    {create_form}"""


def audit_page(events) -> str:
    return f"""
    <h1>Journal <span class="gold">d'audit</span></h1>
    <p class="sub">Connexions, comptes et chaque écriture des modules — rien
    n'échappe aux archives.</p>
    {_events_table(events, with_ip=True)}"""


def system_page(stats: dict, module_stats: dict, events, version: str,
                db_path: str, db_size: int, schema_version: int,
                csrf: str, can_backup: bool) -> str:
    size_kb = f"{db_size / 1024:.1f} Ko" if db_size else "—"
    backup = ""
    if can_backup:
        backup = f"""
    <h2 class="section">Sauvegarde</h2>
    <div class="card">
      <p class="sub">Export cohérent de la base SQLite complète (comptes,
      départements, décisions, archives, personnel, audit). L'export est
      journalisé. Restauration : arrêtez IMPERIUM OS, remplacez le fichier
      de base par la sauvegarde, relancez.</p>
      <form method="post" action="/system/backup">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <button class="btn" type="submit">Télécharger la sauvegarde</button>
      </form>
    </div>"""
    modules = [
        ("IMPERIAL IDENTITY", "Comptes, rôles, permissions, TOTP, révocation", "Actif", "on"),
        ("Départements", f"{module_stats['departements']} emplacements, "
         f"{module_stats['departements_a_retrouver']} nom(s) à retrouver", "Actif", "on"),
        ("Décisions impériales", f"{module_stats['decisions']} au registre", "Actif", "on"),
        ("Archives documentaires", f"{module_stats['documents']} document(s)", "Actif", "on"),
        ("Personnel impérial", f"{module_stats['personnel_actif']} actif(s)", "Actif", "on"),
        ("NOVA CORE", "Supervision, événements, traçabilité", "Actif", "on"),
        ("NOVA OS", "Projet distinct — IA locale (Ollama/Qwen)", "Non relié", "off"),
    ]
    module_cards = "".join(
        f'<div class="card module"><div><b>{esc(name)}</b>'
        f'<p class="sub">{esc(desc)}</p></div>'
        f'<span class="badge {cls}">{esc(state)}</span></div>'
        for name, desc, state, cls in modules)
    return f"""
    <h1>NOVA <span class="gold">CORE</span></h1>
    <p class="sub">Supervision de l'Empire : état, modules, sessions, événements.</p>
    <div class="grid">
      <div class="card"><h3>État</h3><div class="big">EN LIGNE</div>
        <p class="sub">IMPERIUM OS v{esc(version)} · schéma base v{esc(schema_version)}</p></div>
      <div class="card"><h3>Sessions actives</h3><div class="big">{stats['sessions_actives']}</div>
        <p class="sub">{stats['utilisateurs_actifs']} compte(s) actif(s)</p></div>
      <div class="card"><h3>Base locale</h3>
        <p style="margin-top:.6rem;word-break:break-all">{esc(db_path)}</p>
        <p class="sub">SQLite — {esc(size_kb)} · stockage local prioritaire</p></div>
      <div class="card"><h3>Événements d'audit</h3><div class="big">{stats['evenements_audit']}</div></div>
    </div>
    <h2 class="section">Modules</h2>
    <div class="grid">{module_cards}</div>
    {backup}
    <h2 class="section">Événements récents</h2>
    {_events_table(events)}"""


def account_page(user, csrf: str, error: str = "", notice: str = "",
                 recovery_remaining: int = 0, totp_setup: dict | None = None,
                 recovery_codes: list | None = None) -> str:
    forced = ""
    if user.must_change_password:
        forced = ('<div class="alert err">Votre mot de passe est temporaire : '
                  'veuillez le changer maintenant pour continuer.</div>')
    codes_html = ""
    if recovery_codes:
        items = "".join(f"<li><code class='secret'>{esc(c)}</code></li>"
                        for c in recovery_codes)
        codes_html = f"""
        <div class="card" style="margin-top:1.6rem">
          <h2>Vos codes de secours</h2>
          <p class="sub">Conservez-les en lieu sûr : ils ne seront plus jamais
          affichés. Chacun ne sert qu'une fois, si vous perdez votre
          application d'authentification.</p>
          <ul style="margin-left:1.4rem;line-height:2">{items}</ul>
        </div>"""
    if user.totp_enabled:
        totp_html = f"""
        <div class="card" style="margin-top:1.6rem">
          <h2>Double authentification</h2>
          <p class="sub"><span class="badge on">Active</span>
          {recovery_remaining} code(s) de secours restant(s).</p>
          <form method="post" action="/account/totp/disable">
            <input type="hidden" name="csrf" value="{esc(csrf)}">
            <label>Mot de passe actuel pour désactiver</label>
            <input name="password" type="password" autocomplete="current-password" required>
            <p style="margin-top:1.1rem"><button class="btn danger" type="submit">
            Désactiver la double authentification</button></p>
          </form>
        </div>"""
    elif totp_setup:
        totp_html = f"""
        <div class="card" style="margin-top:1.6rem">
          <h2>Activer la double authentification</h2>
          <p class="sub">Ajoutez ce secret à votre application
          d'authentification (ou l'URI complète), puis saisissez le code à
          6 chiffres qu'elle affiche pour confirmer.</p>
          <p>Secret : <code class="secret">{esc(totp_setup['secret'])}</code></p>
          <p style="margin-top:.6rem;word-break:break-all" class="sub">{esc(totp_setup['uri'])}</p>
          <form method="post" action="/account/totp/confirm">
            <input type="hidden" name="csrf" value="{esc(csrf)}">
            <label>Code à 6 chiffres</label>
            <input name="code" inputmode="numeric" autocomplete="one-time-code" required>
            <p style="margin-top:1.1rem"><button class="btn" type="submit">
            Confirmer et activer</button></p>
          </form>
        </div>"""
    else:
        totp_html = f"""
        <div class="card" style="margin-top:1.6rem">
          <h2>Double authentification</h2>
          <p class="sub"><span class="badge off">Inactive</span>
          Protégez votre compte avec un code temporaire (TOTP) en plus du
          mot de passe, et des codes de secours à usage unique.</p>
          <form method="post" action="/account/totp/begin">
            <input type="hidden" name="csrf" value="{esc(csrf)}">
            <button class="btn" type="submit">Activer la double authentification</button>
          </form>
        </div>"""
    return f"""
    <h1>Mon <span class="gold">compte</span></h1>
    <p class="sub">{esc(user.display_name)} · {esc(user.username)} ·
    <span class="role">{esc(user.role)}</span></p>
    {forced}{_alert(error)}{_alert(notice, 'ok')}{codes_html}
    <div class="card">
      <h2>Changer mon mot de passe</h2>
      <form method="post" action="/account/password">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Mot de passe actuel</label>
        <input name="current_password" type="password" autocomplete="current-password" required>
        <label>Nouveau mot de passe (10 caractères minimum)</label>
        <input name="new_password" type="password" autocomplete="new-password" required>
        <label>Confirmez le nouveau mot de passe</label>
        <input name="new_password2" type="password" autocomplete="new-password" required>
        <p style="margin-top:1.1rem"><button class="btn" type="submit">
        Changer le mot de passe</button></p>
      </form>
    </div>
    {totp_html}"""


def totp_login_page(csrf: str, error: str = "") -> str:
    body = f"""
    <section class="hero">
      <div class="hero-left">
        <div class="kicker">ORDINATEUR IMPÉRIAL 7874 · VÉRIFICATION</div>
        <h1>Double <span class="gold">authentification</span></h1>
        <p>Mot de passe accepté. Saisissez le code à 6 chiffres de votre
        application d'authentification, ou l'un de vos codes de secours.</p>
        <p class="devise">« Vie, peuple ensemble »</p>
      </div>
      <div class="hero-right"><div class="login-card">
        <h2>Code de vérification</h2>
        <p class="sub">Cette étape expire dans cinq minutes.</p>
        {_alert(error)}
        <form method="post" action="/login/totp">
          <input type="hidden" name="csrf" value="{esc(csrf)}">
          <label for="code">Code</label>
          <input id="code" name="code" autocomplete="one-time-code" required autofocus>
          <button class="btn" type="submit">Entrer dans l'Empire</button>
        </form>
      </div></div>
    </section>"""
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vérification — IMPERIUM OS</title><style>{CSS}main{{padding:0;max-width:none}}</style></head>
<body><main>{body}</main></body></html>"""


def _options(values, current: str) -> str:
    return "".join(
        f'<option value="{esc(v)}"{" selected" if v == current else ""}>{esc(v)}</option>'
        for v in values)


def departments_page(user, departments, csrf: str, error: str = "",
                     notice: str = "", statuses=()) -> str:
    cards = []
    for d in departments:
        form = ""
        if user.can("departments.manage"):
            form = f"""
          <form method="post" action="/departments/{d['id']}/edit">
            <input type="hidden" name="csrf" value="{esc(csrf)}">
            <label>Nom officiel</label><input name="name" value="{esc(d['name'])}" required>
            <label>Directeur impérial</label>
            <input name="director" value="{esc(d['director'])}">
            <label>Description / attributions</label>
            <textarea name="description" rows="3">{esc(d['description'])}</textarea>
            <label>Statut</label>
            <select name="status">{_options(statuses, d['status'])}</select>
            <p style="margin-top:1rem"><button class="btn small" type="submit">
            Mettre à jour</button></p>
          </form>"""
        cards.append(f"""
        <div class="card">
          <h3>Département {esc(d['position'])} / 6</h3>
          <h2 style="margin:.4rem 0">{esc(d['name'])}</h2>
          <p class="sub">{_status_badge(d['status'])} · Directeur :
          {esc(d['director'] or 'non nommé')} · Effectif actif : {esc(d['effectif'])}</p>
          <p>{esc(d['description'])}</p>
          {form}
        </div>""")
    return f"""
    <h1>Départements <span class="gold">impériaux</span></h1>
    <p class="sub">Les six départements dirigés par le Grand Chancelier. Leurs
    noms et attributions historiques sont <b>à retrouver</b> dans les archives :
    seul l'EMPEREUR peut les renommer, rien n'est inventé.</p>
    {_alert(error)}{_alert(notice, 'ok')}
    <div class="grid">{''.join(cards)}</div>"""


def decisions_page(user, decisions, csrf: str, status_filter: str = "",
                   error: str = "", notice: str = "", statuses=()) -> str:
    rows = "".join(
        f"<tr><td>{esc(d['decision_date'])}</td>"
        f"<td><a href=\"/decisions/{d['id']}\"><b>{esc(d['title'])}</b></a></td>"
        f"<td>{_status_badge(d['status'])}</td><td>{esc(d['author'] or '—')}</td></tr>"
        for d in decisions) or '<tr><td colspan="4">Aucune décision au registre.</td></tr>'
    new_link = ('<p style="margin-bottom:1.2rem"><a class="btn" href="/decisions/new">'
                'Nouvelle décision</a></p>') if user.can("decisions.manage") else ""
    filters = " · ".join(
        [f'<a href="/decisions">Toutes</a>'] +
        [f'<a href="/decisions?status={esc(s)}">{esc(s)}</a>' for s in statuses])
    return f"""
    <h1>Registre des <span class="gold">décisions</span></h1>
    <p class="sub">Décisions impériales et leur statut : VALIDÉ, EN COURS,
    PROPOSÉ, À VÉRIFIER, ARCHIVÉ.</p>
    {_alert(error)}{_alert(notice, 'ok')}{new_link}
    <p class="sub">{filters}</p>
    <table><tr><th>Date</th><th>Titre</th><th>Statut</th><th>Auteur</th></tr>{rows}</table>"""


def decision_form(user, csrf: str, decision=None, error: str = "", statuses=()) -> str:
    d = decision
    action = f"/decisions/{d['id']}/edit" if d else "/decisions/new"
    title = d["title"] if d else ""
    date_value = d["decision_date"] if d else ""
    body = d["body"] if d else ""
    status = d["status"] if d else "PROPOSÉ"
    author = d["author"] if d else user.display_name
    delete = ""
    if d and user.can("decisions.manage"):
        delete = f"""
    <form method="post" action="/decisions/{d['id']}/delete" style="margin-top:1.6rem">
      <input type="hidden" name="csrf" value="{esc(csrf)}">
      <button class="btn danger" type="submit">Supprimer cette décision</button>
    </form>"""
    return f"""
    <h1>{'Modifier' if d else 'Nouvelle'} <span class="gold">décision</span></h1>
    <p class="sub"><a href="/decisions">← Retour au registre</a></p>
    {_alert(error)}
    <div class="card">
      <form method="post" action="{action}">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Titre</label><input name="title" value="{esc(title)}" required>
        <label>Date (AAAA-MM-JJ)</label>
        <input name="decision_date" value="{esc(date_value)}" placeholder="2026-12-12">
        <label>Statut</label><select name="status">{_options(statuses, status)}</select>
        <label>Auteur</label><input name="author" value="{esc(author)}">
        <label>Texte de la décision</label>
        <textarea name="body" rows="10">{esc(body)}</textarea>
        <p style="margin-top:1.1rem"><button class="btn" type="submit">Enregistrer</button></p>
      </form>
    </div>{delete}"""


def decision_detail(user, decision, csrf: str) -> str:
    d = decision
    edit = (f'<p style="margin-bottom:1.2rem"><a class="btn" '
            f'href="/decisions/{d["id"]}/edit">Modifier</a></p>'
            ) if user.can("decisions.manage") else ""
    return f"""
    <h1>{esc(d['title'])}</h1>
    <p class="sub"><a href="/decisions">← Registre des décisions</a> ·
    {esc(d['decision_date'])} · {_status_badge(d['status'])} ·
    Auteur : {esc(d['author'] or '—')} · Dernière modification par
    {esc(d['updated_by'])} le {esc(d['updated_at'])}</p>
    {edit}
    <pre class="doc">{esc(d['body'] or 'Aucun texte.')}</pre>"""


def archives_page(user, documents, csrf: str, category: str = "", query: str = "",
                  error: str = "", notice: str = "", categories=()) -> str:
    rows = "".join(
        f"<tr><td><a href=\"/archives/{d['id']}\"><b>{esc(d['title'])}</b></a></td>"
        f"<td>{esc(d['category'])}</td><td>{_status_badge(d['status'])}</td>"
        f"<td>{esc(d['updated_at'])}</td></tr>"
        for d in documents) or '<tr><td colspan="4">Aucun document.</td></tr>'
    new_link = ('<p style="margin-bottom:1.2rem"><a class="btn" href="/archives/new">'
                'Nouveau document</a></p>') if user.can("archives.manage") else ""
    cat_options = '<option value="">Toutes les catégories</option>' + "".join(
        f'<option value="{esc(c)}"{" selected" if c == category else ""}>{esc(c)}</option>'
        for c in categories)
    return f"""
    <h1>Archives <span class="gold">documentaires</span></h1>
    <p class="sub">Les 12 catégories des archives impériales. Les documents
    confidentiels (catégorie 11) sont réservés à l'EMPEREUR et aux administrateurs.</p>
    {_alert(error)}{_alert(notice, 'ok')}{new_link}
    <form method="get" action="/archives" class="searchbar" style="margin-bottom:1.2rem">
      <input name="q" value="{esc(query)}" placeholder="Recherche plein texte…">
      <select name="category" style="width:auto">{cat_options}</select>
      <button class="btn" type="submit">Rechercher</button>
    </form>
    <table><tr><th>Titre</th><th>Catégorie</th><th>Statut</th>
    <th>Modifié le (UTC)</th></tr>{rows}</table>"""


def document_form(user, csrf: str, document=None, error: str = "",
                  categories=(), statuses=()) -> str:
    d = document
    action = f"/archives/{d['id']}/edit" if d else "/archives/new"
    delete = ""
    if d and user.can("archives.manage"):
        delete = f"""
    <form method="post" action="/archives/{d['id']}/delete" style="margin-top:1.6rem">
      <input type="hidden" name="csrf" value="{esc(csrf)}">
      <button class="btn danger" type="submit">Supprimer ce document</button>
    </form>"""
    return f"""
    <h1>{'Modifier' if d else 'Nouveau'} <span class="gold">document</span></h1>
    <p class="sub"><a href="/archives">← Retour aux archives</a></p>
    {_alert(error)}
    <div class="card">
      <form method="post" action="{action}">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Titre</label>
        <input name="title" value="{esc(d['title'] if d else '')}" required>
        <label>Catégorie</label>
        <select name="category">{_options(categories, d['category'] if d else categories[0])}</select>
        <label>Statut</label>
        <select name="status">{_options(statuses, d['status'] if d else 'PROPOSÉ')}</select>
        <label>Contenu</label>
        <textarea name="content" rows="16">{esc(d['content'] if d else '')}</textarea>
        <p style="margin-top:1.1rem"><button class="btn" type="submit">Enregistrer</button></p>
      </form>
    </div>{delete}"""


def document_detail(user, document, csrf: str) -> str:
    d = document
    edit = (f'<p style="margin-bottom:1.2rem"><a class="btn" '
            f'href="/archives/{d["id"]}/edit">Modifier</a></p>'
            ) if user.can("archives.manage") else ""
    return f"""
    <h1>{esc(d['title'])}</h1>
    <p class="sub"><a href="/archives">← Archives</a> · {esc(d['category'])} ·
    {_status_badge(d['status'])} · Dernière modification par
    {esc(d['updated_by'])} le {esc(d['updated_at'])}</p>
    {edit}
    <pre class="doc">{esc(d['content'] or 'Document vide.')}</pre>"""


def personnel_page(user, people, chancellor, csrf: str, error: str = "",
                   notice: str = "") -> str:
    rows = "".join(
        f"<tr><td><b>{esc(p['name'])}</b></td><td>{esc(p['rank'])}</td>"
        f"<td>{esc(p['function'] or '—')}</td>"
        f"<td>{esc(p['department_name'] or '—')}</td>"
        f"<td>{_status_badge(p['status'])}</td>"
        f"<td>{('<a href=/personnel/' + str(p['id']) + '/edit>Modifier</a>') if user.can('personnel.manage') else ''}</td></tr>"
        for p in people) or '<tr><td colspan="6">Aucune fiche personnel.</td></tr>'
    if chancellor:
        chancellor_html = (f'<div class="alert ok">Grand Chancelier en fonction : '
                           f"<b>{esc(chancellor['name'])}</b></div>")
    else:
        chancellor_html = ('<div class="alert err">Poste de Grand Chancelier : '
                           '<b>vacant</b> — aucune nomination à ce jour. '
                           'Le contrat préparé attend la décision de Sa Majesté.</div>')
    new_link = ('<p style="margin-bottom:1.2rem"><a class="btn" href="/personnel/new">'
                'Nouvelle fiche</a></p>') if user.can("personnel.manage") else ""
    return f"""
    <h1>Personnel <span class="gold">impérial</span></h1>
    <p class="sub">Hiérarchie : Grand Chancelier, directeurs, vice-directeurs,
    préfets de service, commandants d'unité, agents impériaux.</p>
    {_alert(error)}{_alert(notice, 'ok')}{chancellor_html}{new_link}
    <table><tr><th>Nom</th><th>Rang</th><th>Fonction</th><th>Département</th>
    <th>Statut</th><th></th></tr>{rows}</table>"""


def person_form(user, csrf: str, departments, person=None, error: str = "",
                ranks=(), statuses=()) -> str:
    p = person
    action = f"/personnel/{p['id']}/edit" if p else "/personnel/new"
    dept_options = '<option value="">— Aucun département —</option>' + "".join(
        f'<option value="{d["id"]}"'
        f'{" selected" if p and p["department_id"] == d["id"] else ""}>'
        f"{esc(d['name'])}</option>" for d in departments)
    delete = ""
    if p and user.can("personnel.manage"):
        delete = f"""
    <form method="post" action="/personnel/{p['id']}/delete" style="margin-top:1.6rem">
      <input type="hidden" name="csrf" value="{esc(csrf)}">
      <button class="btn danger" type="submit">Supprimer cette fiche</button>
    </form>"""
    return f"""
    <h1>{'Modifier' if p else 'Nouvelle'} <span class="gold">fiche personnel</span></h1>
    <p class="sub"><a href="/personnel">← Retour au personnel</a></p>
    {_alert(error)}
    <div class="card">
      <form method="post" action="{action}">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Nom</label>
        <input name="name" value="{esc(p['name'] if p else '')}" required>
        <label>Rang dans la hiérarchie</label>
        <select name="rank">{_options(ranks, p['rank'] if p else 'Agent impérial')}</select>
        <label>Fonction</label>
        <input name="function" value="{esc(p['function'] if p else '')}">
        <label>Département</label><select name="department_id">{dept_options}</select>
        <label>Statut</label>
        <select name="status">{_options(statuses, p['status'] if p else 'Actif')}</select>
        <label>Notes</label>
        <textarea name="notes" rows="5">{esc(p['notes'] if p else '')}</textarea>
        <p style="margin-top:1.1rem"><button class="btn" type="submit">Enregistrer</button></p>
      </form>
    </div>{delete}"""


def search_page(query: str, results: dict) -> str:
    def section(title, rows_html, empty):
        return (f'<h2 class="section">{esc(title)}</h2>'
                + (f"<table>{rows_html}</table>" if rows_html
                   else f'<p class="sub">{esc(empty)}</p>'))

    decisions = "".join(
        f"<tr><td>{esc(d['decision_date'])}</td>"
        f"<td><a href=\"/decisions/{d['id']}\"><b>{esc(d['title'])}</b></a></td>"
        f"<td>{_status_badge(d['status'])}</td></tr>"
        for d in results["decisions"])
    documents = "".join(
        f"<tr><td><a href=\"/archives/{d['id']}\"><b>{esc(d['title'])}</b></a></td>"
        f"<td>{esc(d['category'])}</td><td>{_status_badge(d['status'])}</td></tr>"
        for d in results["documents"])
    personnel = "".join(
        f"<tr><td><b>{esc(p['name'])}</b></td><td>{esc(p['rank'])}</td>"
        f"<td>{esc(p['department_name'] or '—')}</td></tr>"
        for p in results["personnel"])
    departments = "".join(
        f"<tr><td>{esc(d['position'])}</td><td><b>{esc(d['name'])}</b></td>"
        f"<td>{esc(d['director'] or '—')}</td></tr>"
        for d in results["departments"])
    total = sum(len(v) for v in results.values())
    return f"""
    <h1>Recherche <span class="gold">impériale</span></h1>
    <p class="sub">Décisions, archives, personnel et départements — vos
    permissions sont respectées.</p>
    <form method="get" action="/search" class="searchbar">
      <input name="q" value="{esc(query)}" placeholder="Rechercher dans l'Empire…" autofocus>
      <button class="btn" type="submit">Rechercher</button>
    </form>
    {f'<p class="sub" style="margin-top:1rem">{total} résultat(s) pour « {esc(query)} ».</p>' if query else ''}
    {section('Décisions', decisions, 'Aucune décision trouvée.') if query else ''}
    {section('Archives', documents, 'Aucun document trouvé.') if query else ''}
    {section('Personnel', personnel, 'Aucune fiche trouvée.') if query else ''}
    {section('Départements', departments, 'Aucun département trouvé.') if query else ''}
    """
