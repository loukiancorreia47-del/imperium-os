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
        if user.can("users.view"):
            links.append('<a href="/users">Comptes</a>')
        if user.can("audit.view"):
            links.append('<a href="/audit">Journal d\'audit</a>')
        if user.can("system.view"):
            links.append('<a href="/system">NOVA CORE</a>')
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
<footer>IMPERIUM OS v0.1 — « Vie, peuple ensemble » ·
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


def dashboard(user, stats: dict, events) -> str:
    rows = "".join(
        f"<tr><td>{esc(e['created_at'])}</td><td>{esc(e['event'])}</td>"
        f"<td>{esc(e['actor_username'])}</td><td>{esc(e['details'])}</td></tr>"
        for e in events) or '<tr><td colspan="4">Aucun événement pour le moment.</td></tr>'
    return f"""
    <h1>Tableau de bord <span class="gold">impérial</span></h1>
    <p class="sub">Bienvenue, {esc(user.display_name)}. L'Empire est en ordre,
    les archives veillent.</p>
    <div class="grid">
      <div class="card"><h3>Comptes impériaux</h3><div class="big">{stats['utilisateurs']}</div>
        <p class="sub">{stats['utilisateurs_actifs']} actif(s)</p></div>
      <div class="card"><h3>Sessions ouvertes</h3><div class="big">{stats['sessions_actives']}</div>
        <p class="sub">Connexions en cours</p></div>
      <div class="card"><h3>Événements d'audit</h3><div class="big">{stats['evenements_audit']}</div>
        <p class="sub">Traces conservées</p></div>
      <div class="card"><h3>Modules</h3><div class="big">2</div>
        <p class="sub">IMPERIAL IDENTITY · NOVA CORE</p></div>
    </div>
    <h2 style="margin:2rem 0 1rem">Activité récente</h2>
    <table><tr><th>Date (UTC)</th><th>Événement</th><th>Acteur</th><th>Détail</th></tr>{rows}</table>
    """


def users_page(user, users, csrf: str, error: str = "", notice: str = "") -> str:
    rows = []
    for u in users:
        badge = ('<span class="badge on">Actif</span>' if u.is_active
                 else '<span class="badge off">Révoqué</span>')
        action = ""
        if user.can("users.revoke") and u.role != "EMPEREUR" and u.id != user.id:
            if u.is_active:
                action = (f'<form method="post" action="/users/{u.id}/revoke">'
                          f'<input type="hidden" name="csrf" value="{esc(csrf)}">'
                          f'<button class="btn danger" type="submit">Révoquer</button></form>')
            else:
                action = (f'<form method="post" action="/users/{u.id}/reactivate">'
                          f'<input type="hidden" name="csrf" value="{esc(csrf)}">'
                          f'<button class="btn ghost small" type="submit">Réactiver</button></form>')
        rows.append(
            f"<tr><td><b>{esc(u.username)}</b></td><td>{esc(u.display_name)}</td>"
            f"<td><span class=\"role\">{esc(u.role)}</span></td><td>{badge}</td>"
            f"<td>{esc(u.last_login_at or '—')}</td><td>{action}</td></tr>")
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
    <p class="sub">IMPERIAL IDENTITY — rôles et permissions minimales, révocation immédiate.</p>
    {_alert(error)}{_alert(notice, 'ok')}
    <table><tr><th>Identifiant</th><th>Nom</th><th>Rôle</th><th>État</th>
    <th>Dernière connexion (UTC)</th><th>Action</th></tr>{''.join(rows)}</table>
    {create_form}"""


def audit_page(events) -> str:
    rows = "".join(
        f"<tr><td>{esc(e['created_at'])}</td><td>{esc(e['event'])}</td>"
        f"<td>{esc(e['actor_username'] or '—')}</td><td>{esc(e['details'])}</td>"
        f"<td>{esc(e['ip'] or '—')}</td></tr>" for e in events) \
        or '<tr><td colspan="5">Aucun événement.</td></tr>'
    return f"""
    <h1>Journal <span class="gold">d'audit</span></h1>
    <p class="sub">Connexions, échecs, créations et révocations — rien n'échappe aux archives.</p>
    <table><tr><th>Date (UTC)</th><th>Événement</th><th>Acteur</th><th>Détail</th><th>IP</th></tr>
    {rows}</table>"""


def system_page(stats: dict, events, version: str, db_path: str) -> str:
    rows = "".join(
        f"<tr><td>{esc(e['created_at'])}</td><td>{esc(e['event'])}</td>"
        f"<td>{esc(e['details'])}</td></tr>" for e in events) \
        or '<tr><td colspan="3">Aucun événement.</td></tr>'
    return f"""
    <h1>NOVA <span class="gold">CORE</span></h1>
    <p class="sub">Supervision embryonnaire : état du système, modules, événements récents.</p>
    <div class="grid">
      <div class="card"><h3>État</h3><div class="big">EN LIGNE</div>
        <p class="sub">IMPERIUM OS v{esc(version)}</p></div>
      <div class="card"><h3>Sessions actives</h3><div class="big">{stats['sessions_actives']}</div></div>
      <div class="card"><h3>Base locale</h3><p style="margin-top:.6rem;word-break:break-all">
        {esc(db_path)}</p><p class="sub">SQLite — stockage local prioritaire</p></div>
    </div>
    <h2 style="margin:2rem 0 1rem">Modules</h2>
    <div class="grid">
      <div class="card module"><div><b>IMPERIAL IDENTITY</b>
        <p class="sub">Comptes, rôles, permissions, révocation</p></div>
        <span class="badge on">Actif</span></div>
      <div class="card module"><div><b>NOVA CORE</b>
        <p class="sub">Supervision, événements, traçabilité</p></div>
        <span class="badge on">Embryonnaire</span></div>
      <div class="card module"><div><b>NOVA OS</b>
        <p class="sub">Projet distinct — IA locale (Ollama/Qwen)</p></div>
        <span class="badge off">Non relié</span></div>
    </div>
    <h2 style="margin:2rem 0 1rem">Événements récents</h2>
    <table><tr><th>Date (UTC)</th><th>Événement</th><th>Détail</th></tr>{rows}</table>"""
