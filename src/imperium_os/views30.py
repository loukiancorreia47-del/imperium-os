"""Pages v3.0 d'IMPERIUM OS — Ordinateur Impérial 7874.

Chaque fonction retourne le HTML du corps de page ; le layout (barre
latérale, CSS noir/or) est appliqué par web.py. Classes réutilisées de
views.py : card, btn, btn ghost small, btn danger, alert ok/err, sub,
muted, gold, badge (+ variantes on/off/warn/info/violet/muted-b),
table-wrap, grid, big, kicker, empty, actions, searchbar, switch, doc.

Aucune ressource externe. JS inline minimal uniquement là où la page
l'exige (dictée, mode trône, WebAuthn, signature), toujours avec le
marqueur de nonce CSP. Échappement systématique via esc() ; seuls
qr_svg et poster_svg, produits par le serveur lui-même, sont insérés
tels quels. Chaque fonction tolère un data partiel ou vide sans
planter : _d/_list/_g lisent les données en douceur, c'est pourquoi
les pages n'ont pas de garde partout. Le paramètre csrf est présent
partout pour une signature uniforme, même sans formulaire.
"""
from __future__ import annotations

from urllib.parse import quote

from .hardening80 import safe_href80
from .views import _alert, esc, etat_vide, pct_class
from .views_security import encrypted_backup_card


# ---------------------------------------------------------------- helpers

def _d(data) -> dict:
    """data s'il s'agit d'un dict, sinon dict vide : les pages tolèrent un data absent.
    data s'il s'agit d'un dict, sinon dict vide : les pages tolèrent un data absent."""
    return data if isinstance(data, dict) else {}


def _list(data: dict, key: str) -> list:
    """Liste portée par data[key], ou liste vide si absente ou d'un autre type."""
    value = data.get(key)
    return list(value) if isinstance(value, (list, tuple)) else []


def _g(item, key: str, default=""):
    """Lit une clé d'un dict (ou un attribut) sans jamais planter."""
    if isinstance(item, dict):
        value = item.get(key, default)
    else:
        value = getattr(item, key, default)
    return default if value is None else value


def _alerts(notice: str = "", error: str = "") -> str:
    """Délègue à views._alert : role=alert/status + action corrective."""
    return _alert(error) + _alert(notice, "ok")


def _csrf(csrf: str) -> str:
    """Champ caché portant le jeton CSRF du formulaire."""
    return f'<input type="hidden" name="csrf" value="{esc(csrf)}">'


def _head(kicker: str, title_html: str, sub: str,
          notice: str = "", error: str = "") -> str:
    """title_html est un littéral du module (jamais une donnée)."""
    return (f'<div class="kicker">{esc(kicker)}</div>'
            f'<h1>{title_html}</h1>'
            f'<p class="sub">{esc(sub)}</p>'
            f'{_alerts(notice, error)}')


def _badge(status) -> str:
    """Badge coloré déduit des mots du statut ; texte échappé."""
    text = str(status or "").strip()
    if not text:
        return '<span class="badge muted-b">—</span>'
    low = text.lower()
    if any(w in low for w in ("vérifier", "verifier", "conflit", "alerte",
                              "retard", "critique", "élev", "elev", "siège",
                              "siege", "intrusion", "en attente", "proposé",
                              "propose")):
        kind = "warn"
    elif any(w in low for w in ("valid", "actif", "termin", "fait", "ok",
                                "en ligne", "adopt", "approuv", "résolu",
                                "resolu", "classé", "classe", "restaur")):
        kind = "on"
    elif any(w in low for w in ("refus", "rejet", "suspend", "échec",
                                "echec", "injoignable", "hors", "danger",
                                "supprim", "annul")):
        kind = "off"
    elif any(w in low for w in ("cours", "simulation", "info", "nouveau",
                                "ouvert")):
        kind = "info"
    else:
        kind = "muted-b"
    return f'<span class="badge {kind}">{esc(text)}</span>'


def _empty(text: str) -> str:
    """État vide illustré (délègue à views.etat_vide)."""
    return etat_vide(text)


def _table(headers: list, rows: list, empty_text: str) -> str:
    """Tableau simple ; rows sont des fragments déjà échappés, en-têtes échappés ici."""
    if not rows:
        return _empty(empty_text)
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join(rows)
    return (f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def _options(values, current="") -> str:
    """Options d'un select, paires (valeur, libellé) ou valeurs simples."""
    html = ""
    for value in values or []:
        if isinstance(value, (tuple, list)) and len(value) == 2:
            val, label = value
        else:
            val = label = value
        selected = ' selected' if str(val) == str(current) else ""
        html += (f'<option value="{esc(val)}"{selected}>'
                 f'{esc(label)}</option>')
    return html


def _url_id(item) -> str:
    """Identifiant encodé pour un segment d'URL (aucun caractère spécial ne survit)."""
    return quote(str(_g(item, "id", "")), safe="")


def _safe_link(link) -> str:
    """Lien interne ou https externe uniquement ; sinon aucun lien.

    V8 (D2) : liste blanche unique ``safe_href80`` — refuse
    javascript:/data:, protocole-relatif et antislash (``/\\evil``
    était accepté). Les liens http:// externes ne sont plus
    cliquables (texte seul), choix de sécurité assumé.
    """
    return safe_href80(str(link or "").strip(),
                       allow_external_https=True) or ""


def _amount(value) -> str:
    """Montant formaté à la française, ou valeur échappée si non numérique."""
    try:
        return f"{float(value):,.2f}".replace(",", " ").replace(".", ",")
    except (TypeError, ValueError):
        return esc(value if value not in (None, "") else "—")


def _post_form(action: str, csrf: str, inner: str,
               multipart: bool = False, cls: str = "") -> str:
    """cls : classes CSS utilitaires (V7.5, plus d'attribut style)."""
    enctype = ' enctype="multipart/form-data"' if multipart else ""
    cls_attr = f' class="{esc(cls)}"' if cls else ""
    return (f'<form method="post" action="{esc(action)}"{enctype}'
            f'{cls_attr}>{_csrf(csrf)}{inner}</form>')


def _small_post(action: str, csrf: str, label: str,
                cls: str = "btn ghost small") -> str:
    """Petit formulaire POST à un seul bouton, jeton CSRF inclus."""
    return _post_form(action, csrf,
                      f'<button class="{esc(cls)}" type="submit">'
                      f'{esc(label)}</button>',
                      cls="u-d-inline")


# ------------------------------------------------------- 1. Mémoire unifiée

def knowledge_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la Mémoire unifiée : recherche dans les archives, résultats cités et
    contradictions signalées ; data porte requête, résultats et compteurs. Retourne
    du HTML."""
    data = _d(data)
    query = data.get("query", "")
    results = _list(data, "results")
    contradictions = _list(data, "contradictions")
    counts = data.get("counts") if isinstance(data.get("counts"), dict) else {}

    counts_html = ""
    if counts:
        cards = "".join(
            f'<div class="card"><h3>{esc(label)}</h3>'
            f'<div class="big">{esc(value)}</div></div>'
            for label, value in counts.items())
        counts_html = f'<div class="grid u-mb-1-4rem">{cards}</div>'

    contra_html = ""
    if contradictions:
        items = "".join(
            f'<li><b>{esc(_g(c, "subject", "Sujet non précisé"))}</b> — '
            f'{esc(_g(c, "detail"))}</li>' for c in contradictions)
        contra_html = f"""
    <div class="alert err u-mt-1-4rem" role="alert">
      <b>Contradictions signalées par 7874</b> — à trancher par Votre Majesté,
      aucune n'est résolue d'office :
      <ul class="u-m-0-6rem-0-0-1-3rem u-lh-1-8">{items}</ul>
    </div>"""

    if results:
        cards = ""
        for r in results:
            link = _safe_link(_g(r, "link"))
            title = esc(_g(r, "title", "Sans titre"))
            title_html = (f'<a href="{esc(link)}"><b>{title}</b></a>'
                          if link else f"<b>{title}</b>")
            cards += f"""
        <div class="card u-mb-1rem">
          <p class="actions">{_badge(_g(r, "kind", "document"))}
            {_badge(_g(r, "status"))} {title_html}</p>
          <p class="u-m-0-7rem-0">{esc(_g(r, "excerpt"))}</p>
          <p class="muted u-fs-0-88rem">Source :
            {esc(_g(r, "source", "non précisée"))} ·
            {esc(_g(r, "date", "date non précisée"))} ·
            statut : {esc(_g(r, "status", "non précisé"))}</p>
        </div>"""
        results_html = cards
    elif query:
        results_html = _empty(
            "Aucun résultat pour cette recherche, Votre Majesté. "
            "Les archives ne contiennent rien de tel — rien n'est inventé.")
    else:
        results_html = _empty(
            "Posez votre question : 7874 cherche dans l'ensemble des "
            "archives, décisions, notes et documents, avec citation de la "
            "source, de la date et du statut de chaque élément.")

    return f"""
    {_head("Mémoire de l'Empire · 7874",
           'Mémoire <span class="gold">unifiée</span>',
           "Une seule recherche dans toutes les archives impériales. "
           "Chaque réponse cite sa source ; les contradictions entre "
           "documents vous sont signalées, jamais tranchées sans vous.",
           notice, error)}
    {counts_html}
    <form method="get" action="/memory" class="searchbar">
      <input name="q" value="{esc(query)}"
             placeholder="Que cherchez-vous, Votre Majesté ?" autofocus>
      <button class="btn" type="submit">Interroger la mémoire</button>
    </form>
    {contra_html}
    <h2 class="section">Résultats</h2>
    {results_html}"""


# --------------------------------------------------------- 2. Pont Impérial

def bridge_page(user, csrf, data, notice="", error="") -> str:
    """Corps du Pont Impérial : échanges et exports entre appareils ; data porte l'état
    du pont. Retourne du HTML."""
    data = _d(data)
    folder = data.get("folder", "")
    exchanges = _list(data, "exchanges")
    conflicts = _list(data, "conflicts")
    export_json = data.get("export_json", "") or ""

    rows = []
    for e in exchanges:
        direction = str(_g(e, "direction", ""))
        label = {"export": "Export →", "import": "← Import"}.get(
            direction.lower(), direction or "—")
        rows.append(
            f"<tr><td>{_badge(label)}</td>"
            f"<td>{esc(_g(e, 'created_at'))}</td>"
            f"<td>{esc(_g(e, 'summary'))}</td>"
            f"<td><code>{esc(str(_g(e, 'hash'))[:16])}</code></td></tr>")
    exchanges_html = _table(
        ["Sens", "Date (UTC)", "Résumé", "Empreinte"], rows,
        "Aucun échange pour le moment. Le pont attend son premier passage.")

    if conflicts:
        cards = ""
        for c in conflicts:
            cid = _url_id(c)
            resolved = str(_g(c, "status", "")).lower() in (
                "résolu", "resolu", "tranché", "tranche")
            form = "" if resolved else _post_form(
                f"/bridge/conflict/{cid}/resolve", csrf, f"""
              <label class="switch u-mt-0-8rem">
                <input type="radio" name="choice" value="local" required>
                Garder la version locale (IMPERIUM OS)</label>
              <label class="switch u-mt-0-5rem">
                <input type="radio" name="choice" value="remote" required>
                Adopter la version distante (reçue)</label>
              <p class="u-mt-1rem"><button class="btn small"
                type="submit">Trancher ce conflit</button></p>""")
            cards += f"""
        <div class="card u-mb-1rem">
          <p class="actions">{_badge(_g(c, "status", "conflit"))}
            <b>{esc(_g(c, "subject", "Sujet non précisé"))}</b></p>
          <div class="grid u-mt-0-9rem">
            <div><h3>Version locale</h3>
              <pre class="doc u-mt-0-5rem">{esc(_g(c, "local"))}</pre></div>
            <div><h3>Version distante</h3>
              <pre class="doc u-mt-0-5rem">{esc(_g(c, "remote"))}</pre></div>
          </div>{form}
        </div>"""
        conflicts_html = cards
    else:
        conflicts_html = _empty(
            "Aucun conflit. Les deux rives du pont sont en accord.")

    export_html = ""
    if export_json:
        export_html = f"""
    <h2 class="section">Dernier export généré</h2>
    <div class="card">
      <p class="sub">Copiez ce texte vers l'autre rive, ou déposez-le dans le
      dossier du pont. Empreinte et journal d'échange tenus par 7874.</p>
      <textarea rows="12" readonly>{esc(export_json)}</textarea>
    </div>"""

    return f"""
    {_head("Échanges avec l'extérieur · sous votre contrôle",
           'Pont <span class="gold">Impérial</span>',
           "Exporter et importer l'état de l'Empire en texte signé par "
           "empreinte. Tout conflit entre versions vous est soumis : "
           "7874 n'écrase jamais rien sans votre décision.",
           notice, error)}
    <div class="grid">
      <div class="card"><h3>Dossier du pont</h3>
        <p class="u-mt-0-6rem u-wb-break-all">
          {esc(folder) if folder else '<span class="muted">Non réglé</span>'}</p></div>
      <div class="card"><h3>Dernier export</h3>
        <p class="u-mt-0-6rem">{esc(data.get("last_export") or "—")}</p></div>
      <div class="card"><h3>Dernier import</h3>
        <p class="u-mt-0-6rem">{esc(data.get("last_import") or "—")}</p></div>
    </div>
    <h2 class="section">Exporter</h2>
    <div class="card">
      <p class="sub">Génère l'instantané complet de l'Empire (texte JSON
      signé par empreinte) et le journalise.</p>
      {_post_form("/bridge/export", csrf,
                  '<button class="btn" type="submit">Exporter l’Empire</button>')}
    </div>
    {export_html}
    <h2 class="section">Importer</h2>
    <div class="card">
      {_post_form("/bridge/import", csrf, '''
        <label>Texte reçu de l'autre rive</label>
        <textarea name="payload" rows="9"
          placeholder="Collez ici l'export à importer…"></textarea>
        <p class="actions u-mt-1-1rem">
          <button class="btn" type="submit">Importer ce texte</button>
          <button class="btn ghost" type="submit" name="from_folder" value="1"
            formnovalidate>Importer depuis le dossier du pont</button>
        </p>''')}
    </div>
    <h2 class="section">Conflits à trancher</h2>
    {conflicts_html}
    <h2 class="section">Réglage du dossier</h2>
    <div class="card">
      {_post_form("/bridge/folder", csrf, f'''
        <label>Chemin du dossier du pont (sur cette machine)</label>
        <input name="folder" value="{esc(folder)}"
               placeholder="C:\\Imperium\\pont">
        <p class="u-mt-1-1rem"><button class="btn ghost" type="submit">
          Enregistrer le dossier</button></p>''')}
    </div>
    <h2 class="section">Clé partagée du Pont (signature V5)</h2>
    <div class="card">
      <p class="sub">Transmettez cette clé <b>une seule fois</b> à
      l'Ordinateur Impérial externe : sans elle, aucun import n'est accepté.
      Ne la partagez avec personne d'autre.</p>
      <p class="u-wb-break-all"><code>{esc(data.get("bridge_key") or "—")}</code></p>
    </div>
    <h2 class="section">Journal des échanges</h2>
    {exchanges_html}"""


# ---------------------------------------------------- 3. Chronique du règne

def journal_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la Chronique du règne : entrées du journal ; data porte les entrées.
    Retourne du HTML."""
    data = _d(data)
    entries = _list(data, "entries")
    if entries:
        cards = "".join(f"""
        <div class="card u-mb-1-1rem">
          <div class="kicker">{esc(_g(e, "day"))}</div>
          <h2>{esc(_g(e, "title", "Journée du règne"))}</h2>
          <pre class="doc u-mt-0-9rem">{esc(_g(e, "body"))}</pre>
          <p class="muted u-mt-0-7rem u-fs-0-88rem">
            Consigné le {esc(_g(e, "created_at"))} (UTC) par 7874,
            à partir du journal d'audit — faits établis uniquement.</p>
        </div>""" for e in entries)
    else:
        cards = _empty(
            "La chronique est encore vierge, Votre Majesté. Générez la "
            "première journée : 7874 la rédige depuis le journal d'audit, "
            "sans rien inventer.")
    return f"""
    {_head("150e règne · mémoire quotidienne",
           'Chronique du <span class="gold">règne</span>',
           "Le récit jour par jour de votre règne, rédigé par 7874 depuis "
           "les événements réellement journalisés.",
           notice, error)}
    <div class="card u-mb-1-6rem">
      <p class="sub">Rédiger la chronique du jour à partir du journal
      d'audit (décisions, nominations, échanges, alertes).</p>
      {_post_form("/journal/generate", csrf,
                  '<button class="btn" type="submit">'
                  'Générer la chronique du jour</button>')}
    </div>
    {cards}"""


# ------------------------------------------------------- 4. Les six Gardiens

def guardians_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la page des six Gardiens : services et missions ; data porte gardiens
    et missions. Retourne du HTML."""
    data = _d(data)
    guardians = _list(data, "guardians")
    missions = _list(data, "missions")

    if guardians:
        cards = "".join(f"""
        <div class="card hoverable">
          <h3>{esc(_g(g, "code"))} · Gardien</h3>
          <p class="u-m-0-5rem-0"><b>{esc(_g(g, "name", "Sans nom"))}</b></p>
          <p class="sub u-m-0">Service :
            {esc(_g(g, "service", "—"))}</p>
          <p class="u-mt-0-7rem">{_badge(str(_g(g, "missions_open", 0))
                                            + " mission(s) ouverte(s)")}</p>
        </div>""" for g in guardians)
        guardians_html = f'<div class="grid">{cards}</div>'
        options = _options(
            [(_g(g, "code"), f'{_g(g, "name")} — {_g(g, "service")}')
             for g in guardians])
    else:
        guardians_html = _empty(
            "Les six Gardiens ne sont pas encore constitués dans les "
            "registres. Ils sont des fonctions internes de 7874, sous "
            "votre autorité directe.")
        options = ""

    rows = []
    for m in missions:
        status = str(_g(m, "status", ""))
        run = ""
        if status.lower() not in ("terminée", "terminee", "terminé",
                                  "termine", "faite", "fait"):
            run = _small_post(f"/guardians/mission/{_url_id(m)}/run",
                              csrf, "Exécuter")
        result = _g(m, "result")
        rows.append(
            f"<tr><td>{esc(_g(m, 'created_at'))}</td>"
            f"<td>{esc(_g(m, 'guardian'))}</td>"
            f"<td><b>{esc(_g(m, 'title'))}</b>"
            + (f"<br><span class='muted'>{esc(result)}</span>"
               if result else "")
            + f"</td><td>{_badge(status)}</td><td>{run}</td></tr>")
    missions_html = _table(
        ["Créée le (UTC)", "Gardien", "Mission / résultat", "Statut", ""],
        rows, "Aucune mission confiée pour le moment.")

    return f"""
    {_head("Hiérarchie sous 7874 · six services",
           'Les six <span class="gold">Gardiens</span>',
           "Archives, Systèmes, Quotidien, Mondes, Machines, Vigilance : "
           "des fonctions internes de 7874, coordonnées par lui et "
           "responsables devant vous seul.",
           notice, error)}
    {guardians_html}
    <h2 class="section">Confier une mission</h2>
    <div class="card">
      {_post_form("/guardians/mission", csrf, f'''
        <label>Gardien</label>
        <select name="guardian" required>{options}</select>
        <label>Titre de la mission</label>
        <input name="title" required>
        <label>Détail / consignes</label>
        <textarea name="detail" rows="4"></textarea>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
          Confier la mission</button></p>''')}
    </div>
    <h2 class="section">Missions</h2>
    {missions_html}"""


# ------------------------------------------------------ 5. Salle du Conseil

def council_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la Salle du Conseil : sessions et avis ; data porte sessions, opinions
    et synthèse éventuelle. Retourne du HTML."""
    data = _d(data)
    sessions = _list(data, "sessions")
    if sessions:
        cards = ""
        for s in sessions:
            opinions = _list(s, "opinions") if isinstance(s, dict) else []
            opinions_html = "".join(
                f'<div class="card u-mb-0-8rem">'
                f'<h3>{esc(_g(o, "guardian", "Gardien"))}</h3>'
                f'<p class="u-mt-0-5rem">{esc(_g(o, "opinion"))}</p>'
                f'</div>' for o in opinions)
            synthesis = _g(s, "synthesis")
            decision = _g(s, "decision")
            if decision:
                decision_html = f"""
          <div class="alert ok u-mt-1rem">
            <b>Décision impériale :</b> {esc(decision)}</div>"""
            else:
                decision_html = _post_form(
                    f"/council/{_url_id(s)}/decide", csrf, """
              <label>Votre décision, Votre Majesté</label>
              <textarea name="decision" rows="3" required></textarea>
              <p class="u-mt-1rem"><button class="btn" type="submit">
                Prononcer la décision</button></p>""")
            cards += f"""
        <div class="card u-mb-1-4rem">
          <p class="muted u-fs-0-88rem">Séance du
            {esc(_g(s, "created_at"))} (UTC)</p>
          <h2 class="u-m-0-4rem-0-0-9rem">{esc(_g(s, "question"))}</h2>
          {opinions_html}
          {f'<h3 class="u-mt-1rem">Synthèse de 7874</h3>'
           f'<pre class="doc u-mt-0-6rem">{esc(synthesis)}</pre>'
           if synthesis else ""}
          {decision_html}
        </div>"""
        sessions_html = cards
    else:
        sessions_html = _empty(
            "Le Conseil n'a pas encore siégé. Posez une question : chaque "
            "Gardien donne son avis, 7874 synthétise, vous décidez.")

    return f"""
    {_head("Délibération · avis des Gardiens, décision de l'Empereur",
           'Salle du <span class="gold">Conseil</span>',
           "Six avis, une synthèse, votre décision. Le Conseil conseille ; "
           "seul l'Empereur tranche.",
           notice, error)}
    <div class="card u-mb-1-6rem">
      {_post_form("/council", csrf, '''
        <label>Question soumise au Conseil</label>
        <textarea name="question" rows="3" required
          placeholder="Votre Majesté, quelle question soumettez-vous ?"></textarea>
        <p class="u-mt-1-1rem"><button class="btn" type="submit">
          Convoquer le Conseil</button></p>''')}
    </div>
    {sessions_html}"""


# --------------------------------------------- 6. Actions préparées par 7874

def actions_page(user, csrf, data, notice="", error="") -> str:
    """Corps des actions préparées par 7874, à valider ou refuser ; data porte les
    actions. Retourne du HTML."""
    data = _d(data)
    actions = _list(data, "actions")
    if actions:
        cards = ""
        for a in actions:
            status = str(_g(a, "status", ""))
            pending = status.lower() in ("", "en attente", "proposée",
                                         "proposee", "proposé", "propose",
                                         "à valider", "a valider")
            buttons = ""
            if pending:
                buttons = f"""
          <p class="actions u-mt-1rem">
            {_small_post(f"/actions/{_url_id(a)}/approve", csrf,
                         "Approuver et exécuter", "btn small")}
            {_small_post(f"/actions/{_url_id(a)}/reject", csrf,
                         "Rejeter", "btn danger")}
          </p>"""
            payload = _g(a, "payload_text")
            cards += f"""
        <div class="card u-mb-1-1rem">
          <p class="actions">{_badge(_g(a, "kind", "action"))}
            {_badge(status or "en attente")}
            <span class="muted">{esc(_g(a, "created_at"))} (UTC)</span></p>
          <h2 class="u-m-0-6rem-0">{esc(_g(a, "title", "Sans titre"))}</h2>
          {f'<pre class="doc">{esc(payload)}</pre>' if payload else ""}
          {buttons}
        </div>"""
        actions_html = cards
    else:
        actions_html = _empty(
            "Aucune action préparée en attente. Quand 7874 prépare un "
            "envoi, un document ou une opération, elle apparaîtra ici "
            "avant toute exécution.")

    return f"""
    {_head("Anticipation de 7874 · validation impériale",
           'Actions <span class="gold">préparées</span>',
           "7874 prépare, vous validez. C'est la règle de la maison.",
           notice, error)}
    <div class="alert err" role="note"><b>Note honnête :</b> rien de ce qui figure ici
    n'est exécuté sans votre validation impériale explicite. Approuver
    exécute ; rejeter archive la proposition. Tout est journalisé.</div>
    {actions_html}"""


# ------------------------------------------------- 7. Bureau de l'Empereur

def tasks_page(user, csrf, data, notice="", error="") -> str:
    """Corps du Bureau de l'Empereur : tâches, échéances et retards ; data porte les
    tâches. Retourne du HTML."""
    data = _d(data)
    tasks = _list(data, "tasks")
    categories = [str(c) for c in _list(data, "categories")]
    try:
        overdue = int(data.get("overdue") or 0)
    except (TypeError, ValueError):
        overdue = 0

    overdue_html = ""
    if overdue:
        overdue_html = (f'<div class="alert err" role="alert"><b>{overdue} tâche(s) en '
                        f'retard</b>, Votre Majesté. 7874 vous les signale '
                        f'sans insister davantage.</div>')

    rows = []
    for t in tasks:
        status = str(_g(t, "status", ""))
        done = status.lower() in ("faite", "fait", "terminée", "terminee",
                                  "terminé", "termine", "close", "clos")
        buttons = ""
        if not done:
            buttons += _small_post(f"/tasks/{_url_id(t)}/done", csrf,
                                   "Marquer faite", "btn small")
        buttons += " " + _small_post(f"/tasks/{_url_id(t)}/delete", csrf,
                                     "Supprimer", "btn danger")
        notes = _g(t, "notes")
        rows.append(
            f"<tr><td><b>{esc(_g(t, 'title'))}</b>"
            + (f"<br><span class='muted'>{esc(notes)}</span>" if notes else "")
            + f"</td><td>{esc(_g(t, 'category') or '—')}</td>"
            f"<td>{esc(_g(t, 'due_at') or '—')}</td>"
            f"<td>{_badge(_g(t, 'priority') or 'normale')}</td>"
            f"<td>{_badge(status or 'ouverte')}</td>"
            f"<td><div class='actions'>{buttons}</div></td></tr>")
    tasks_html = _table(
        ["Tâche", "Catégorie", "Échéance", "Priorité", "Statut", ""], rows,
        "Bureau impeccable : aucune tâche en cours, Votre Majesté.")

    datalist = "".join(f'<option value="{esc(c)}">' for c in categories)
    return f"""
    {_head("Quotidien impérial · échéances et priorités",
           'Bureau de <span class="gold">l’Empereur</span>',
           "Vos tâches, leurs échéances et leurs priorités. 7874 veille "
           "sur les retards et vous les signale dans les rapports.",
           notice, error)}
    {overdue_html}
    <div class="card u-mb-1-6rem">
      <h2>Nouvelle tâche</h2>
      {_post_form("/tasks", csrf, f'''
        <label>Titre</label><input name="title" required>
        <label>Catégorie</label>
        <input name="category" list="task-categories"
               placeholder="Ex. BTS MSP, NOVA OS, Empire…">
        <datalist id="task-categories">{datalist}</datalist>
        <label>Échéance</label><input name="due_at" type="date">
        <label>Priorité</label>
        <select name="priority">{_options(
            ["basse", "normale", "haute", "critique"], "normale")}</select>
        <label>Notes</label><textarea name="notes" rows="3"></textarea>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
          Ajouter au bureau</button></p>''')}
    </div>
    {tasks_html}"""


# ---------------------------------------------------------- 8. Notes rapides

_NOTES_JS = """
(function(){
  var btn=document.getElementById('note-dictate');
  var area=document.getElementById('note-body');
  var status=document.getElementById('note-dictate-status');
  if(!btn||!area)return;
  var SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SR){btn.disabled=true;
    if(status)status.textContent='Dictée vocale non disponible dans ce '
      +'navigateur : saisissez votre note au clavier, Votre Majesté.';
    return;}
  var rec=null,listening=false;
  btn.addEventListener('click',function(){
    if(listening&&rec){rec.stop();return;}
    rec=new SR();rec.lang='fr-FR';rec.interimResults=false;
    rec.onresult=function(e){
      var text='';
      for(var i=0;i<e.results.length;i++)text+=e.results[i][0].transcript;
      area.value=(area.value?area.value.replace(/\\s+$/,'')+' ':'')+text;
      area.focus();};
    rec.onerror=function(e){
      if(status)status.textContent='Dictée interrompue ('+e.error+'). '
        +'Vérifiez l\\'autorisation du micro.';};
    rec.onend=function(){listening=false;
      btn.textContent='Dicter la note';
      if(status&&!status.textContent)status.textContent='';};
    listening=true;btn.textContent='Arrêter la dictée';
    if(status)status.textContent='7874 écoute… parlez, Votre Majesté.';
    rec.start();});
})();
"""


def notes_page(user, csrf, data, notice="", error="") -> str:
    """Corps des notes rapides ; data porte les notes. Retourne du HTML."""
    data = _d(data)
    notes = _list(data, "notes")
    if notes:
        cards = "".join(f"""
        <div class="card u-mb-1rem">
          <p class="actions">{_badge(_g(n, "category") or "note")}
            <span class="muted">{esc(_g(n, "created_at"))} (UTC)</span></p>
          <h2 class="u-m-0-5rem-0">{esc(_g(n, "title", "Sans titre"))}</h2>
          <pre class="doc">{esc(_g(n, "body"))}</pre>
        </div>""" for n in notes)
    else:
        cards = _empty(
            "Aucune note pour le moment. Une idée, un rappel, une phrase "
            "à retenir : déposez-la ici, 7874 la classe dans la mémoire.")
    return f"""
    {_head("Capture rapide · clavier ou voix",
           'Notes <span class="gold">rapides</span>',
           "Déposez une note en quelques secondes ; elle rejoint la "
           "mémoire unifiée de l'Empire.",
           notice, error)}
    <div class="card u-mb-1-6rem">
      {_post_form("/notes", csrf, '''
        <label>Titre</label><input name="title">
        <label>Catégorie</label><input name="category"
          placeholder="Ex. idée, rappel, projet…">
        <label>Note</label>
        <textarea id="note-body" name="body" rows="6" required></textarea>
        <p class="actions u-mt-1-1rem">
          <button class="btn" type="submit">Consigner la note</button>
          <button class="btn ghost" type="button" id="note-dictate">
            Dicter la note</button>
          <span class="muted" id="note-dictate-status"></span>
        </p>''')}
    </div>
    {cards}
    <script nonce="__IMPERIUM_CSP_NONCE__">{_NOTES_JS}</script>"""


# --------------------------------------------- 9. Boîte de réception impériale

def inbox_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la boîte de réception impériale ; data porte les messages reçus.
    Retourne du HTML."""
    data = _d(data)
    items = _list(data, "items")
    rows = []
    for item in items:
        extract = _g(item, "extract_note")
        deadline = _g(item, "deadline")
        rows.append(
            f"<tr><td>{_badge(_g(item, 'kind') or 'document')}</td>"
            f"<td><b>{esc(_g(item, 'title', 'Sans titre'))}</b>"
            + (f"<br><span class='muted'>{esc(_g(item, 'summary'))}</span>"
               if _g(item, "summary") else "")
            + (f"<br><span class='muted'>Extraction : {esc(extract)}</span>"
               if extract else "")
            + f"</td><td>{esc(deadline or '—')}</td>"
            f"<td>{_badge(_g(item, 'status') or 'à traiter')}</td>"
            f"<td>{esc(_g(item, 'created_at'))}</td>"
            f"<td><div class='actions'>"
            f"{_small_post(f'/inbox/{_url_id(item)}/archive', csrf, 'Classer', 'btn small')} "
            f"{_small_post(f'/inbox/{_url_id(item)}/reminder', csrf, 'Rappel')}"
            f"</div></td></tr>")
    items_html = _table(
        ["Type", "Élément", "Échéance", "Statut", "Reçu le (UTC)", ""], rows,
        "Boîte de réception vide. Déposez un fichier ou un texte : "
        "7874 l'analyse, le résume et le classe.")

    return f"""
    {_head("Entrées de l'Empire · analyse par 7874",
           'Boîte de réception <span class="gold">impériale</span>',
           "Déposez un fichier, un texte ou un lien : 7874 extrait, "
           "résume, détecte les échéances et propose le classement.",
           notice, error)}
    <div class="grid u-mb-1-6rem">
      <div class="card">
        <h2>Déposer un fichier</h2>
        {_post_form("/inbox", csrf, '''
          <label>Fichier (document, image, texte…)</label>
          <input name="file" type="file" required>
          <p class="u-mt-1-1rem"><button class="btn" type="submit">
            Déposer et analyser</button></p>''', multipart=True)}
      </div>
      <div class="card">
        <h2>Déposer un texte ou un lien</h2>
        {_post_form("/inbox/text", csrf, '''
          <label>Titre</label><input name="title">
          <label>Contenu</label>
          <textarea name="content" rows="5"></textarea>
          <label>Ou lien</label>
          <input name="link" type="url" placeholder="https://…">
          <p class="u-mt-1-1rem"><button class="btn" type="submit">
            Déposer et analyser</button></p>''')}
      </div>
    </div>
    {items_html}"""


# -------------------------------------------------------- 10. Import en masse

def import_page(user, csrf, data, notice="", error="") -> str:
    """Corps de l'import en masse : envoi de fichier et rapport d'import ; data porte
    le rapport éventuel. Retourne du HTML."""
    data = _d(data)
    report = data.get("report") if isinstance(data.get("report"), dict) else None
    report_html = ""
    if report is not None:
        labels = {"imported": "Importés", "importes": "Importés",
                  "duplicates": "Doublons écartés", "doublons": "Doublons écartés",
                  "classified": "Classés", "classes": "Classés",
                  "errors": "Erreurs", "erreurs": "Erreurs",
                  "total": "Total examiné"}
        cards = ""
        details = ""
        for key, value in report.items():
            if isinstance(value, (list, tuple)):
                if value:
                    lis = "".join(f"<li>{esc(v)}</li>" for v in value)
                    details += (f"<p class='u-mt-0-9rem'><b>"
                                f"{esc(labels.get(key, key))} :</b></p>"
                                f"<ul class='u-ml-1-3rem u-lh-1-8'>{lis}</ul>")
            elif isinstance(value, dict):
                lis = "".join(f"<li>{esc(k)} : {esc(v)}</li>"
                              for k, v in value.items())
                details += (f"<p class='u-mt-0-9rem'><b>"
                            f"{esc(labels.get(key, key))} :</b></p>"
                            f"<ul class='u-ml-1-3rem u-lh-1-8'>{lis}</ul>")
            else:
                cards += (f'<div class="card"><h3>'
                          f'{esc(labels.get(key, key))}</h3>'
                          f'<div class="big">{esc(value)}</div></div>')
        report_html = f"""
    <h2 class="section">Rapport d'import</h2>
    {f'<div class="grid">{cards}</div>' if cards else ''}
    {f'<div class="card u-mt-1-1rem">{details}</div>'
     if details else ''}
    <p class="sub u-mt-1rem">Les doublons sont écartés par
    empreinte ; chaque document importé est classé dans les archives et
    journalisé. Rien n'est écrasé.</p>"""

    return f"""
    {_head("Archives · alimentation en masse",
           'Import en <span class="gold">masse</span>',
           "Importez un dossier entier ou une série de documents : "
           "dédoublonnage par empreinte, classement automatique, rapport "
           "complet à l'appui.",
           notice, error)}
    <div class="card">
      {_post_form("/import", csrf, '''
        <label>Dossier sur cette machine (chemin serveur)</label>
        <input name="folder" placeholder="C:\\Imperium\\archives-a-importer">
        <label>Ou documents collés, séparés par une ligne ---</label>
        <textarea name="documents" rows="12"
          placeholder="Premier document…&#10;---&#10;Second document…"></textarea>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
          Lancer l'import</button></p>''')}
    </div>
    {report_html}"""


# --------------------------------------------------- 11. Corbeille et versions

def trash_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la corbeille et des versions restaurables ; data porte éléments
    supprimés et versions. Retourne du HTML."""
    data = _d(data)
    items = _list(data, "items")
    versions = _list(data, "versions")

    rows = [f"<tr><td>{_badge(_g(i, 'kind') or 'élément')}</td>"
            f"<td><b>{esc(_g(i, 'title', 'Sans titre'))}</b></td>"
            f"<td>{esc(_g(i, 'deleted_at'))}</td>"
            f"<td>{_small_post(f'/trash/{_url_id(i)}/restore', csrf, 'Restaurer', 'btn small')}</td></tr>"
            for i in items]
    trash_html = _table(
        ["Type", "Élément supprimé", "Supprimé le (UTC)", ""], rows,
        "Corbeille vide. Ici, rien ne disparaît sans laisser de trace.")

    vrows = [f"<tr><td>{esc(_g(v, 'document_id'))}</td>"
             f"<td><b>{esc(_g(v, 'title', 'Sans titre'))}</b></td>"
             f"<td>{esc(_g(v, 'created_at'))}</td></tr>"
             for v in versions]
    versions_html = _table(
        ["Document", "Version", "Créée le (UTC)"], vrows,
        "Aucune version antérieure conservée pour le moment.")

    return f"""
    {_head("Filet de sécurité · rien n'est perdu",
           'Corbeille et <span class="gold">versions</span>',
           "Tout élément supprimé peut être restauré ; chaque document "
           "conserve ses versions antérieures. Et le bouton d'annulation "
           "défait la dernière opération.",
           notice, error)}
    <div class="card u-mb-1-6rem">
      <p class="sub">Annuler la dernière opération effectuée dans
      IMPERIUM OS.</p>
      {_post_form("/undo", csrf,
                  '<button class="btn ghost" type="submit">'
                  'Annuler la dernière opération</button>')}
    </div>
    <h2 class="section">Corbeille</h2>
    {trash_html}
    <h2 class="section">Versions conservées</h2>
    {versions_html}"""


# ------------------------------------------------------ 12. Carte territoriale

def territories_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la carte territoriale : territoires et capitale ; data porte les
    territoires. Retourne du HTML."""
    data = _d(data)
    territories = _list(data, "territories")
    capital = str(data.get("capital") or "").strip()

    if capital:
        capital_html = (f'<div class="alert ok">Capitale impériale : '
                        f'<b>{esc(capital)}</b>.</div>')
    else:
        capital_html = ('<div class="alert err" role="note"><b>Capitale à définir</b> '
                        'par Sa Majesté. Tant qu\'elle n\'est pas fixée, '
                        'aucun lieu n\'est affirmé : rien n\'est inventé.</div>')

    rows = []
    for t in territories:
        alert = _g(t, "alert")
        notes = _g(t, "notes")
        rows.append(
            f"<tr><td><b>{esc(_g(t, 'name'))}</b>"
            + (f"<br><span class='muted'>{esc(notes)}</span>" if notes else "")
            + f"</td><td>{esc(_g(t, 'kind') or '—')}</td>"
            f"<td>{esc(_g(t, 'governor') or '—')}</td>"
            f"<td>{_badge(_g(t, 'status') or '—')}</td>"
            f"<td>{_badge(alert) if alert else '—'}</td>"
            f"<td>{_small_post(f'/territories/{_url_id(t)}/delete', csrf, 'Retirer', 'btn danger')}</td></tr>")
    territories_html = _table(
        ["Territoire", "Type", "Gouverneur", "Statut", "Alerte", ""], rows,
        "Aucun territoire inscrit. L'Empire est mondial et secret ; "
        "inscrivez ici ses gouvernements et départements au fur et à mesure.")

    kinds = ["gouvernement national", "département", "capitale", "autre"]
    return f"""
    {_head("Empire mondial · gouvernements autonomes",
           'Carte <span class="gold">territoriale</span>',
           "Gouvernements nationaux, départements et capitale : l'état "
           "territorial de l'Empire, tel que vous le fixez.",
           notice, error)}
    {capital_html}
    {territories_html}
    <h2 class="section">Inscrire un territoire</h2>
    <div class="card">
      {_post_form("/territories", csrf, f'''
        <label>Nom</label><input name="name" required>
        <label>Type</label>
        <select name="kind">{_options(kinds)}</select>
        <label>Gouverneur / responsable</label><input name="governor">
        <label>Statut</label><input name="status"
          placeholder="Ex. actif, en organisation, à vérifier…">
        <label>Alerte éventuelle</label><input name="alert">
        <label>Notes</label><textarea name="notes" rows="3"></textarea>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
          Inscrire au registre territorial</button></p>''')}
    </div>"""


# ------------------------------------------------------ 13. Économie impériale

def economy_page(user, csrf, data, notice="", error="") -> str:
    """Corps de l'économie impériale : comptes, écritures et graphique ; data porte
    comptes et mouvements. Retourne du HTML."""
    data = _d(data)
    accounts = _list(data, "accounts")
    entries = _list(data, "entries")
    chart = _list(data, "chart")
    total = data.get("total", 0)

    if accounts:
        cards = "".join(f"""
        <div class="card"><h3>{esc(_g(a, "name", "Compte"))}</h3>
          <div class="big u-fs-1-9rem">
            {_amount(_g(a, "balance", 0))}</div></div>""" for a in accounts)
        accounts_html = f'<div class="grid">{cards}</div>'
        account_options = _options(
            [(_g(a, "id"), _g(a, "name")) for a in accounts])
    else:
        accounts_html = _empty(
            "Aucun compte impérial. Ouvrez le premier ci-dessous.")
        account_options = ""

    chart_html = ""
    if chart:
        values = []
        for point in chart:
            try:
                values.append(abs(float(_g(point, "value", 0))))
            except (TypeError, ValueError):
                values.append(0.0)
        peak = max(values) if values else 0.0
        bars = ""
        for point, magnitude in zip(chart, values):
            pct = round(100 * magnitude / peak) if peak else 0
            bars += f"""
          <div class="u-d-flex u-ai-center u-gap-0-9rem u-m-0-45rem-0">
            <span  class="muted u-flex-0-0-150px u-ta-right">
              {esc(_g(point, "label"))}</span>
            <span class="u-flex-1 u-bg-rgba-255-255-255-0-06 u-br-99px u-h-16px u-ov-hidden">
              <span class="u-d-block u-h-100pct {pct_class(pct)} u-br-99px u-bg-linear-gradient-90deg-var-gold3-var-gold-var-gold2"></span></span>
            <span class="u-flex-0-0-110px">{_amount(_g(point, "value", 0))}</span>
          </div>"""
        chart_html = (f'<h2 class="section">Évolution</h2>'
                      f'<div class="card">{bars}</div>')

    rows = []
    for e in entries:
        amount = _g(e, "amount", 0)
        try:
            negative = float(amount) < 0
        except (TypeError, ValueError):
            negative = False
        try:
            shown = ("− " if negative else "+ ") + _amount(abs(float(amount)))
        except (TypeError, ValueError):
            shown = str(amount)
        rows.append(
            f"<tr><td>{esc(_g(e, 'created_at'))}</td>"
            f"<td>{esc(_g(e, 'account') or '—')}</td>"
            f"<td>{esc(_g(e, 'label'))}</td>"
            f"<td>{_badge(shown)}</td></tr>")
    entries_html = _table(
        ["Date (UTC)", "Compte", "Libellé", "Montant"], rows,
        "Aucune écriture. Le trésor attend sa première ligne.")

    return f"""
    {_head("Trésor de l'Empire · registres locaux",
           'Économie <span class="gold">impériale</span>',
           "Comptes et écritures de l'Empire, tenus localement par 7874. "
           "Montants dans l'unité que vous avez choisie pour vos registres.",
           notice, error)}
    <div class="card u-mb-1-4rem">
      <h3>Solde total</h3>
      <div class="big">{_amount(total)}</div>
    </div>
    {accounts_html}
    {chart_html}
    <h2 class="section">Nouvelle écriture</h2>
    <div class="card">
      {_post_form("/economy/entry", csrf, f'''
        <label>Compte</label>
        <select name="account_id" required>{account_options}</select>
        <label>Libellé</label><input name="label" required>
        <label>Montant (négatif pour une dépense)</label>
        <input name="amount" type="number" step="0.01" required>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
          Inscrire l'écriture</button></p>''')}
    </div>
    <h2 class="section">Ouvrir un compte</h2>
    <div class="card">
      {_post_form("/economy/account", csrf, '''
        <label>Nom du compte</label><input name="name" required>
        <label>Solde initial</label>
        <input name="balance" type="number" step="0.01" value="0">
        <p class="u-mt-1-2rem"><button class="btn ghost" type="submit">
          Ouvrir le compte</button></p>''')}
    </div>
    <h2 class="section">Écritures récentes</h2>
    {entries_html}"""


# ------------------------------------------------------ 14. Unités impériales

def units_page(user, csrf, data, notice="", error="") -> str:
    """Corps des unités impériales : unités et ordres ; data porte les unités. Retourne
    du HTML."""
    data = _d(data)
    units = _list(data, "units")
    orders = _list(data, "orders")

    rows = [f"<tr><td><b>{esc(_g(u, 'name'))}</b></td>"
            f"<td>{esc(_g(u, 'commander') or '—')}</td>"
            f"<td>{esc(_g(u, 'effectif') if _g(u, 'effectif') != '' else '—')}</td>"
            f"<td>{_badge(_g(u, 'status') or '—')}</td></tr>"
            for u in units]
    units_html = _table(
        ["Unité", "Commandant", "Effectif", "Statut"], rows,
        "Aucune unité inscrite. Les Unités impériales sont coordonnées "
        "par 7874, sous votre autorité.")
    unit_options = _options([(_g(u, "id"), _g(u, "name")) for u in units])

    orows = []
    for o in orders:
        status = str(_g(o, "status", ""))
        done = status.lower() in ("exécuté", "execute", "exécutée",
                                  "terminé", "termine", "fait", "faite")
        button = "" if done else _small_post(
            f"/units/order/{_url_id(o)}/done", csrf,
            "Marquer exécuté", "btn small")
        orows.append(
            f"<tr><td>{esc(_g(o, 'created_at'))}</td>"
            f"<td>{esc(_g(o, 'unit') or '—')}</td>"
            f"<td><b>{esc(_g(o, 'title'))}</b></td>"
            f"<td>{_badge(status or 'en cours')}</td><td>{button}</td></tr>")
    orders_html = _table(
        ["Date (UTC)", "Unité", "Ordre", "Statut", ""], orows,
        "Aucun ordre transmis pour le moment.")

    return f"""
    {_head("Forces de l'Empire · coordination 7874",
           'Unités <span class="gold">impériales</span>',
           "Registre des unités et des ordres transmis. La suspension "
           "d'ordre de 72 heures par un commandant habilité reste régie "
           "par la Constitution.",
           notice, error)}
    {units_html}
    <div class="grid u-mt-1-6rem">
      <div class="card">
        <h2>Inscrire une unité</h2>
        {_post_form("/units", csrf, f'''
          <label>Nom de l'unité</label><input name="name" required>
          <label>Commandant</label><input name="commander">
          <label>Effectif</label>
          <input name="effectif" type="number" min="0">
          <label>Statut</label>
          <select name="status">{_options(
              ["actif", "en organisation", "en réserve", "suspendu"],
              "actif")}</select>
          <p class="u-mt-1-2rem"><button class="btn" type="submit">
            Inscrire l'unité</button></p>''')}
      </div>
      <div class="card">
        <h2>Transmettre un ordre</h2>
        {_post_form("/units/order", csrf, f'''
          <label>Unité destinataire</label>
          <select name="unit_id" required>{unit_options}</select>
          <label>Ordre</label>
          <textarea name="title" rows="4" required></textarea>
          <p class="u-mt-1-2rem"><button class="btn" type="submit">
            Transmettre l'ordre</button></p>''')}
      </div>
    </div>
    <h2 class="section">Ordres transmis</h2>
    {orders_html}"""


# ------------------------------------------------------------ 15. Renseignement

def intel_page(user, csrf, data, notice="", error="") -> str:
    """Corps du renseignement : dossiers et preuves ; data porte les dossiers. Retourne
    du HTML."""
    data = _d(data)
    dossiers = _list(data, "dossiers")
    if dossiers:
        cards = ""
        for d in dossiers:
            status = str(_g(d, "status", ""))
            verify = ("vérifier" in status.lower()
                      or "verifier" in status.lower())
            verify_badge = (' <span class="badge warn">À VÉRIFIER</span>'
                            if verify else "")
            cards += f"""
        <div class="card u-mb-1-1rem">
          <p class="actions">{_badge("menace : " + str(_g(d, "threat") or "à évaluer"))}
            {_badge(status or "ouvert")}{verify_badge}
            <span class="muted">mis à jour le
              {esc(_g(d, "updated_at"))} (UTC)</span></p>
          <h2 class="u-m-0-6rem-0">{esc(_g(d, "subject", "Sans sujet"))}</h2>
          {f'<p>{esc(_g(d, "summary"))}</p>' if _g(d, "summary") else ""}
          {f'<h3 class="u-mt-1rem">Éléments / preuves</h3>'
           f'<pre class="doc u-mt-0-6rem">{esc(_g(d, "evidence"))}</pre>'
           if _g(d, "evidence") else ""}
        </div>"""
        dossiers_html = cards
    else:
        dossiers_html = _empty(
            "Aucun dossier de renseignement. Toute allégation non "
            "confirmée y portera l'étiquette À VÉRIFIER — 7874 ne "
            "transforme jamais une rumeur en fait.")

    threats = ["à évaluer", "faible", "moyenne", "élevée", "critique"]
    return f"""
    {_head("Vigilance · allégations distinguées des faits",
           'Renseignement <span class="gold">impérial</span>',
           "Dossiers de vigilance. Ce qui n'est pas établi est étiqueté "
           "À VÉRIFIER, en toutes lettres, jusqu'à confirmation.",
           notice, error)}
    <div class="card u-mb-1-6rem">
      <h2>Ouvrir un dossier</h2>
      {_post_form("/intel", csrf, f'''
        <label>Sujet</label><input name="subject" required>
        <label>Niveau de menace</label>
        <select name="threat">{_options(threats, "à évaluer")}</select>
        <label>Résumé</label><textarea name="summary" rows="4"></textarea>
        <label>Éléments / preuves (sources datées)</label>
        <textarea name="evidence" rows="4"></textarea>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
          Ouvrir le dossier</button></p>''')}
    </div>
    {dossiers_html}"""


# ----------------------------------------------------- 16. Constitution vivante

def constitution_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la Constitution vivante : articles et amendements ; data porte articles
    et amendements. Retourne du HTML."""
    data = _d(data)
    articles = _list(data, "articles")
    amendments = _list(data, "amendments")

    if articles:
        cards = ""
        for a in articles:
            number = _g(a, "number", "?")
            revision = ""
            if str(number) == "2":
                revision = ('<div class="alert ok u-m-0-8rem-0">'
                            '<b>Révision du 2026-12-12 :</b> par décision '
                            'du 150e Empereur, l\'ancien article 2 '
                            '(« Empereur soumis à la Constitution ») est '
                            'révisé — l\'Empereur est l\'autorité suprême, '
                            'détient les trois pouvoirs et n\'est soumis '
                            'à rien.</div>')
            cards += f"""
        <div class="card u-mb-1rem">
          <p class="actions">{_badge("Article " + str(number))}
            {_badge(_g(a, "status") or "en vigueur")}
            <b>{esc(_g(a, "title", ""))}</b></p>
          {revision}
          <pre class="doc u-mt-0-8rem">{esc(_g(a, "body"))}</pre>
        </div>"""
        articles_html = cards
    else:
        articles_html = _empty(
            "Aucun article chargé. La copie de référence reconstituée "
            "(22 articles) peut être importée dans les archives.")

    if amendments:
        cards = ""
        for am in amendments:
            status = str(_g(am, "status", ""))
            pending = status.lower() in ("", "proposé", "propose",
                                         "proposée", "proposee",
                                         "en attente")
            buttons = ""
            if pending:
                buttons = f"""
          <p class="actions u-mt-1rem">
            {_small_post(f"/constitution/amendment/{_url_id(am)}/adopt",
                         csrf, "Adopter", "btn small")}
            {_small_post(f"/constitution/amendment/{_url_id(am)}/reject",
                         csrf, "Rejeter", "btn danger")}
          </p>"""
            cards += f"""
        <div class="card u-mb-1rem">
          <p class="actions">{_badge("Article " + str(_g(am, "article", "?")))}
            {_badge(status or "proposé")}
            <span class="muted">{esc(_g(am, "created_at"))} (UTC)</span></p>
          <h2 class="u-m-0-6rem-0">{esc(_g(am, "title", "Sans titre"))}</h2>
          <pre class="doc">{esc(_g(am, "body"))}</pre>
          {buttons}
        </div>"""
        amendments_html = cards
    else:
        amendments_html = _empty(
            "Aucun amendement proposé. Toute proposition reste PROPOSÉE "
            "jusqu'à votre adoption expresse.")

    return f"""
    {_head("Loi fondamentale · copie de référence reconstituée",
           'Constitution <span class="gold">vivante</span>',
           "Les articles en vigueur et les amendements proposés. "
           "L'article 2 est affiché dans sa révision du 2026-12-12.",
           notice, error)}
    {articles_html}
    <h2 class="section">Proposer un amendement</h2>
    <div class="card">
      {_post_form("/constitution/amendment", csrf, '''
        <label>Article concerné</label>
        <input name="article" required placeholder="Ex. 7">
        <label>Titre de l'amendement</label><input name="title" required>
        <label>Texte proposé</label>
        <textarea name="body" rows="6" required></textarea>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
          Déposer la proposition</button></p>''')}
    </div>
    <h2 class="section">Amendements</h2>
    {amendments_html}"""


# -------------------------------------- 17. Événements et citoyens (simulation)

def simulation_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la simulation : événements, citoyens et crises simulés ; data porte
    l'état de la simulation. Retourne du HTML."""
    data = _d(data)
    events = _list(data, "events")
    citizens = _list(data, "citizens")
    crisis = data.get("crisis") if isinstance(data.get("crisis"), dict) else None

    banner = """
    <div class="alert err u-ta-center u-fs-1-05rem u-ls-0-14em" role="note">
      <b>SIMULATION</b> — Événements et citoyens fictifs, générés pour
      l'entraînement. Rien ici n'est réel, rien n'engage l'Empire.
    </div>"""

    if events:
        cards = ""
        for e in events:
            decision = _g(e, "decision")
            if decision:
                decision_html = (f'<div class="alert ok u-mt-1rem">'
                                 f'<b>Votre '
                                 f'décision (simulation) :</b> '
                                 f'{esc(decision)}</div>')
            else:
                decision_html = _post_form(
                    f"/simulation/event/{_url_id(e)}/decide", csrf, """
              <label>Votre décision face à cet événement simulé</label>
              <textarea name="decision" rows="3" required></textarea>
              <p class="u-mt-1rem"><button class="btn small"
                type="submit">Décider (simulation)</button></p>""")
            cards += f"""
        <div class="card u-mb-1-1rem">
          <p class="actions">{_badge("SIMULATION")}
            {_badge(_g(e, "status") or "en cours")}</p>
          <h2 class="u-m-0-6rem-0">{esc(_g(e, "title", "Événement simulé"))}</h2>
          <pre class="doc">{esc(_g(e, "body"))}</pre>
          {decision_html}
        </div>"""
        events_html = cards
    else:
        events_html = _empty(
            "Aucun événement simulé. Générez-en un pour vous entraîner "
            "à décider, sans conséquence réelle.")

    citizens_html = ""
    if citizens:
        cards = "".join(f"""
        <div class="card">
          <h3>Citoyen simulé</h3>
          <p class="u-m-0-5rem-0"><b>{esc(_g(c, "name", "Anonyme"))}</b>
            <span class="muted">· {esc(_g(c, "role") or "citoyen")}</span></p>
          <p>{_badge("humeur : " + str(_g(c, "mood") or "neutre"))}</p>
          {f'<p class="u-mt-0-7rem">{esc(_g(c, "reaction"))}</p>'
           if _g(c, "reaction") else ""}
        </div>""" for c in citizens)
        citizens_html = (f'<h2 class="section">Citoyens simulés</h2>'
                         f'<div class="grid">{cards}</div>')

    crisis_html = ""
    if crisis:
        crisis_html = f"""
    <div class="card u-mt-1-4rem">
      <p class="actions">{_badge("SIMULATION DE CRISE")}
        <b>{esc(_g(crisis, "scenario", "Scénario"))}</b></p>
      <pre class="doc u-mt-0-9rem">{esc(_g(crisis, "result"))}</pre>
    </div>"""

    scenarios = ["crise énergétique", "cyberattaque", "épidémie",
                 "troubles dans la capitale", "catastrophe naturelle",
                 "crise économique", "conflit aux frontières"]
    return f"""
    {_head("Entraînement impérial · monde fictif",
           'Événements et citoyens <span class="gold">simulés</span>',
           "Un terrain d'entraînement à la décision : événements, "
           "réactions de citoyens fictifs et crises simulées.",
           notice, error)}
    {banner}
    <div class="grid u-mb-1-6rem">
      <div class="card">
        <h2>Générer un événement</h2>
        <p class="sub">7874 invente une situation fictive et attend
        votre décision.</p>
        {_post_form("/simulation/event", csrf,
                    '<button class="btn" type="submit">'
                    'Générer un événement simulé</button>')}
      </div>
      <div class="card">
        <h2>Simuler une crise</h2>
        {_post_form("/simulation/crisis", csrf, f'''
          <label>Scénario de crise (fictif)</label>
          <select name="scenario">{_options(scenarios)}</select>
          <p class="u-mt-1-1rem"><button class="btn ghost"
            type="submit">Lancer la simulation de crise</button></p>''')}
      </div>
    </div>
    {events_html}
    {citizens_html}
    {crisis_html}
    {banner}"""


# ------------------------------------------------------- 18. Ciel de la capitale

def weather_page(user, csrf, data, notice="", error="") -> str:
    """Corps du ciel de la capitale : météo courante et anniversaires ; data porte les
    relevés. Retourne du HTML."""
    data = _d(data)
    current = data.get("current") if isinstance(data.get("current"), dict) else None
    anniversaries = _list(data, "anniversaries")

    if current:
        current_html = f"""
    <div class="card u-mb-1-4rem">
      <h3>Ciel actuel</h3>
      <div class="big">{esc(_g(current, "temperature", "—"))}°</div>
      <p><b>{esc(_g(current, "condition", "Non précisé"))}</b></p>
      <p class="muted u-mt-0-5rem">Relevé du
        {esc(_g(current, "updated_at"))} · source :
        {esc(_g(current, "source", "saisie manuelle"))}</p>
    </div>"""
    else:
        current_html = _empty(
            "Aucun relevé pour le moment. La capitale étant à définir, "
            "7874 ne prétend à aucune météo automatique : saisissez le "
            "ciel que vous observez.")

    if anniversaries:
        rows = [f"<tr><td><b>{esc(_g(a, 'label'))}</b></td>"
                f"<td>{esc(_g(a, 'detail'))}</td></tr>"
                for a in anniversaries]
        anniversaries_html = _table(["Anniversaire", "Détail"], rows, "")
    else:
        anniversaries_html = _empty(
            "Aucun anniversaire de règne à signaler aujourd'hui.")

    return f"""
    {_head("Capitale à définir · relevés honnêtes",
           'Ciel de la <span class="gold">capitale</span>',
           "Météo saisie manuellement et étiquetée comme telle, et "
           "anniversaires du règne signalés par 7874.",
           notice, error)}
    {current_html}
    <div class="card u-mb-1-6rem">
      <h2>Saisir le ciel observé</h2>
      <p class="sub">Saisie manuelle, étiquetée comme telle dans les
      registres — aucune donnée météo n'est inventée.</p>
      {_post_form("/weather", csrf, '''
        <label>Condition observée</label>
        <input name="condition" required
               placeholder="Ex. ciel dégagé, pluie fine, orage…">
        <label>Température (°C)</label>
        <input name="temperature" type="number" step="0.1" required>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
          Consigner le relevé manuel</button></p>''')}
    </div>
    <h2 class="section">Anniversaires de règne</h2>
    {anniversaries_html}"""


# ------------------------------------------------- 19. Diagnostic et machine

def system30_page(user, csrf, data, notice="", error="") -> str:
    """Corps du diagnostic et de la machine : état, sauvegardes (dont chiffrée) et
    mises à jour ; data porte le diagnostic. Retourne du HTML."""
    data = _d(data)
    diagnostics = _list(data, "diagnostics")
    pc = data.get("pc") if isinstance(data.get("pc"), dict) else {}
    nova = data.get("nova") if isinstance(data.get("nova"), dict) else {}
    updates = data.get("updates") if isinstance(data.get("updates"), dict) else {}
    backups = _list(data, "backups")
    signing = data.get("signing") if isinstance(data.get("signing"), dict) else {}
    update_result = data.get("update_result") \
        if isinstance(data.get("update_result"), dict) else {}
    models = [str(m) for m in _list(data, "models_available")]
    if "qwen2.5:7b" not in models:
        models.append("qwen2.5:7b")

    rows = [f"<tr><td><b>{esc(_g(d, 'name'))}</b></td>"
            f"<td>{_badge(_g(d, 'status') or '—')}</td>"
            f"<td>{esc(_g(d, 'detail'))}</td>"
            f"<td>{esc(_g(d, 'remedy') or '—')}</td></tr>"
            for d in diagnostics]
    diagnostics_html = _table(
        ["Contrôle", "État", "Détail", "Remède"], rows,
        "Aucun diagnostic disponible pour le moment.")

    nova_models = nova.get("models")
    if isinstance(nova_models, (list, tuple)):
        nova_models_text = ", ".join(str(m) for m in nova_models) or "—"
    else:
        nova_models_text = str(nova_models or "—")
    nova_state = ("joignable" if nova.get("reachable")
                  else "injoignable — 7874 répond en mode système")

    backup_rows = [f"<tr><td><b>{esc(_g(b, 'name'))}</b></td>"
                   f"<td>{esc(_g(b, 'created_at'))}</td>"
                   f"<td>{esc(_g(b, 'size'))}</td></tr>" for b in backups]
    backups_html = _table(
        ["Sauvegarde", "Créée le (UTC)", "Taille"], backup_rows,
        "Aucune sauvegarde enregistrée. Créez-en une maintenant, "
        "Votre Majesté — c'est le genre de chose qu'on regrette après.")
    backup_options = _options([_g(b, "name") for b in backups])

    # Signature de mise à jour (V5.5) : seul le key_id public est affiché,
    # jamais la clé elle-même.
    if signing.get("key_present"):
        signing_state_html = (
            f'<p class="u-mt-0-6rem">{_badge("Clé locale présente")}</p>'
            f'<p class="sub u-m-0-5rem-0-0">Identifiant public '
            f'(key_id) : <code>{esc(signing.get("key_id") or "illisible")}</code>'
            f'<br>Emplacement : <code>{esc(signing.get("key_location") or "data/")}</code>'
            f'<br>La clé elle-même n\'est jamais affichée ni journalisée.</p>')
        if signing.get("warning"):
            signing_state_html += (
                f'<div class="alert err u-mt-0-8rem" role="alert">'
                f'{esc(signing["warning"])}</div>')
        key_generate_html = (
            '<p class="sub">Une clé existe déjà : sa génération est '
            'refusée pour ne pas rendre les paquets déjà signés '
            'invérifiables.</p>')
    else:
        signing_state_html = (
            f'<p class="u-mt-0-6rem">{_badge("Aucune clé locale")}</p>'
            '<p class="sub u-m-0-5rem-0-0">Sans clé locale, un '
            'manifeste signé ne peut pas être vérifié (refus). Le ZIP '
            'GitHub non signé reste accepté en politique permissive, '
            'avec avertissement.</p>')
        key_generate_html = _post_form(
            "/system30/update-key-generate", csrf,
            '<button class="btn ghost" type="submit">'
            'Générer la clé locale de signature</button>')

    update_result_html = ""
    if update_result:
        signed = bool(update_result.get("signed"))
        warnings = [str(w) for w in _list(update_result, "warnings")]
        warnings_html = "".join(
            f'<div class="alert err u-mt-0-7rem" role="alert">'
            f'{esc(w)}</div>' for w in warnings)
        update_result_html = f"""
      <div class="card u-mt-1-4rem">
        <h2>Dernière mise à jour appliquée</h2>
        <p class="u-mt-0-6rem">{_badge(
            "Paquet signé vérifié" if signed else "Paquet NON SIGNÉ")}
          {esc(update_result.get("signature_status") or "")}</p>
        <p class="sub u-m-0-5rem-0-0">Politique :
          {esc(update_result.get("policy") or "permissive")} ·
          Empreinte SHA-256 :
          <code>{esc(str(update_result.get("sha256") or "")[:16])}…</code>
          {('· key_id : <code>' + esc(update_result.get("key_id")) + '</code>')
           if update_result.get("key_id") else ""}</p>
        {warnings_html}
      </div>"""

    return f"""
    {_head("NOVA CORE · santé de la machine",
           'Diagnostic et <span class="gold">machine</span>',
           "État des systèmes, ressources du PC, liaison NOVA OS, mises "
           "à jour et sauvegardes. Les actions sensibles exigent une "
           "double validation écrite.",
           notice, error)}
    <div class="grid">
      <div class="card"><h3>Processeur</h3>
        <p class="u-mt-0-6rem">{esc(pc.get("cpu") or "—")}</p></div>
      <div class="card"><h3>Mémoire vive</h3>
        <p class="u-mt-0-6rem">{esc(pc.get("ram") or "—")}</p></div>
      <div class="card"><h3>Disque</h3>
        <p class="u-mt-0-6rem">{esc(pc.get("disk") or "—")}</p></div>
      <div class="card"><h3>Plateforme</h3>
        <p class="u-mt-0-6rem">{esc(pc.get("platform") or "—")}</p></div>
      <div class="card"><h3>NOVA OS (Ollama local)</h3>
        <p class="u-mt-0-6rem">{_badge(nova_state)}</p>
        <p class="sub u-m-0-5rem-0-0">Modèle actif :
          {esc(nova.get("model") or "—")}<br>
          Modèles présents : {esc(nova_models_text)}</p></div>
      <div class="card"><h3>Mises à jour IMPERIUM OS</h3>
        <p class="u-mt-0-6rem">{_badge(updates.get("status") or "non vérifié")}</p>
        <p class="sub u-m-0-5rem-0-0">Version actuelle :
          {esc(updates.get("current") or "—")}<br>
          Dernière connue : {esc(updates.get("latest") or "—")}</p>
        <p class="u-mt-0-9rem"><a class="btn ghost small"
          href="/install-guide">Assistant d'installation guidé</a></p></div>
      <div class="card"><h3>Signature de mise à jour</h3>
        {signing_state_html}
        <div class="u-mt-0-9rem">{key_generate_html}</div></div>
    </div>
    {update_result_html}
    <h2 class="section">Diagnostics</h2>
    {diagnostics_html}
    <h2 class="section">Sauvegardes</h2>
    {backups_html}
    <div class="grid u-mt-1-6rem">
      {encrypted_backup_card(csrf)}
      <div class="card">
        <h2>Sauvegarde locale immédiate</h2>
        <p class="sub">Copie complète et cohérente de la base impériale,
        <b>en clair</b> dans <code>data/sauvegardes</code> : pratique pour
        une restauration rapide sur cette machine, mais ne la déposez
        jamais hors de la machine telle quelle — pour cela, la
        sauvegarde chiffrée ci-dessus est le défaut recommandé.</p>
        {_post_form("/system30/backup-now", csrf,
                    '<button class="btn ghost" type="submit">'
                    'Sauvegarder maintenant (copie locale en clair)</button>')}
      </div>
      <div class="card">
        <h2>Restaurer une sauvegarde</h2>
        <p class="sub">Double validation : choisissez la sauvegarde et
        tapez CONFIRMER. L'état actuel est remplacé.</p>
        {_post_form("/system30/restore", csrf, f'''
          <label>Sauvegarde</label>
          <select name="backup" required>{backup_options}</select>
          <label>Confirmation (tapez CONFIRMER)</label>
          <input name="confirm" required pattern="CONFIRMER"
                 placeholder="CONFIRMER" autocomplete="off">
          <p class="u-mt-1-1rem"><button class="btn danger"
            type="submit">Restaurer</button></p>''')}
      </div>
      <div class="card">
        <h2>Mises à jour</h2>
        <p class="sub">Vérifier d'abord ; appliquer ensuite, avec double
        validation écrite. Inspection du ZIP et vérification de signature
        ont lieu <b>avant</b> toute extraction ; une sauvegarde préalable
        est automatique et <code>data/</code> n'est jamais touché.</p>
        <div class="alert err u-m-0-8rem-0" role="note">
          <b>Signature, en toute honnêteté :</b> le ZIP téléchargé depuis
          GitHub n'est <b>pas signé</b>. En politique <b>permissive</b>
          (défaut), il est accepté avec un avertissement explicite,
          journalisé dans l'audit. Si vous fournissez un manifeste JSON
          signé (avec la clé locale ci-dessus), la vérification devient
          <b>stricte</b> : signature invalide ou empreinte divergente =
          refus, toujours. En politique <b>strict</b> sans manifeste,
          tout paquet non signé est refusé.</div>
        {_post_form("/system30/update-check", csrf,
                    '<button class="btn ghost" type="submit">'
                    'Vérifier les mises à jour</button>')}
        {_post_form("/system30/update-apply", csrf, f'''
          <label>Politique de signature</label>
          <select name="update_policy">
            <option value="permissive" selected>Permissive — ZIP GitHub
              non signé accepté avec avertissement</option>
            <option value="strict">Strict — signature obligatoire,
              non signé refusé</option>
          </select>
          <label>Manifeste de signature JSON (optionnel)</label>
          <textarea name="manifest_json" rows="5"
            placeholder="Collez ici le manifeste signé (.manifest.json)…"></textarea>
          <p class="sub">Manifeste fourni = vérification stricte avec la
          clé locale, quelle que soit la politique choisie. Sans clé
          locale, le manifeste est refusé (jamais ignoré en silence).</p>
          <label>Confirmation (tapez CONFIRMER)</label>
          <input name="confirm" required pattern="CONFIRMER"
                 placeholder="CONFIRMER" autocomplete="off">
          <p class="u-mt-1-1rem"><button class="btn" type="submit">
            Appliquer la mise à jour</button></p>''')}
        <p class="u-mt-1rem"><a class="btn ghost small"
          href="/install-guide">Installation ou réinstallation pas à pas</a></p>
      </div>
      <div class="card">
        <h2>Installer un modèle local</h2>
        <p class="sub">Modèle conseillé pour votre RTX 2060 :
        <b>qwen2.5:7b</b>. Téléchargement par Ollama, en local ensuite.</p>
        {_post_form("/system30/model-install", csrf, f'''
          <label>Modèle</label>
          <select name="model">{_options(models, "qwen2.5:7b")}</select>
          <p class="u-mt-1-1rem"><button class="btn ghost"
            type="submit">Installer via Ollama</button></p>''')}
      </div>
    </div>"""


# --------------------------------------- 19 bis. Assistant d'installation

def install_guide_page(user, csrf, data, notice="", error="") -> str:
    """Installation guidée Windows, pas à pas, sans rien promettre de faux.

    Lecture seule : aucune action n'est exécutée depuis cette page, les
    commandes sont à lancer par Sa Majesté dans un terminal Windows."""
    data = _d(data)
    version = data.get("version") or "—"
    signing = data.get("signing") if isinstance(data.get("signing"), dict) else {}
    if signing.get("key_present"):
        signing_line = (
            f'Clé locale de signature présente (key_id '
            f'<code>{esc(signing.get("key_id") or "illisible")}</code>) : '
            'elle vit dans <code>data/</code>, conservez-la avec vos '
            'données et ne la partagez jamais.')
    else:
        signing_line = (
            'Aucune clé locale de signature pour le moment : vous pourrez '
            'en générer une depuis <a href="/system30">Diagnostic et '
            'machine</a> (seul son identifiant public key_id s\'affichera, '
            'jamais la clé).')

    steps = [
        ("Étape 1 — Récupérer le ZIP",
         """<p>Téléchargez le ZIP du projet depuis GitHub (bouton
         <b>Code → Download ZIP</b> du dépôt), puis décompressez-le dans un
         dossier <b>nouveau</b> (par exemple
         <code>C:\\Imperium\\imperium-os</code>). Ne décompressez jamais
         par-dessus votre installation actuelle : gardez l'ancien dossier
         intact jusqu'à ce que la nouvelle installation soit vérifiée,
         c'est votre filet de sécurité.</p>
         <p class="sub">Honnêteté : ce ZIP GitHub n'est pas signé. La mise
         à jour intégrée l'accepte en politique permissive avec
         avertissement journalisé ; avec un manifeste signé et la clé
         locale, la vérification devient stricte (voir Diagnostic et
         machine).</p>"""),
        ("Étape 2 — Conserver vos données : le dossier data/",
         """<p>Tout ce qui compte vit dans <code>data\\</code> : base
         impériale (<code>imperium.db</code>), sauvegardes, dossier du
         Pont, certificats et clé de signature. Pour une réinstallation,
         copiez l'ancien dossier <code>data\\</code> entier dans le
         nouveau dossier du projet, <b>avant</b> le premier lancement.
         Ne supprimez jamais l'ancien <code>data\\</code> tant que la
         nouvelle installation n'est pas vérifiée.</p>
         <p class="sub">La mise à jour intégrée, elle, ne touche jamais
         <code>data/</code> : elle ne remplace que le code, après
         sauvegarde automatique.</p>"""),
        ("Étape 3 — Installer et démarrer (Windows)",
         """<p>Dans le dossier du projet, double-cliquez
         <code>INSTALLER.bat</code> : il vérifie Python (3.10 minimum,
         cochez « Add python.exe to PATH » si vous l'installez), les
         fichiers du projet et le dossier <code>data</code>, puis fait un
         test de démarrage à blanc. Aucune dépendance à installer :
         Python suffit.</p>
         <p>Ensuite, double-cliquez <code>DEMARRER_IMPERIUM_OS.bat</code>
         (ou le raccourci bureau) et laissez la fenêtre noire ouverte :
         IMPERIUM OS écoute sur <code>http://127.0.0.1:8787</code>, sur
         cette machine uniquement. Au premier lancement, créez votre
         compte <b>EMPEREUR</b> avec un mot de passe solide.</p>"""),
        ("Étape 4 — NOVA OS : Ollama et qwen2.5:7b",
         """<p>Installez Ollama depuis son site officiel, puis, dans un
         terminal Windows :</p>
         <pre class="doc">ollama pull qwen2.5:7b
ollama list</pre>
         <p><code>qwen2.5:7b</code> est le modèle conseillé pour votre
         configuration. Dans IMPERIUM OS, vérifiez les réglages Ollama :
         adresse <code>http://127.0.0.1:11434</code>, modèle
         <code>qwen2.5:7b</code>. Tout reste local : aucun envoi cloud.
         Sans Ollama, 7874 répond en mode système et le dit honnêtement,
         sans simuler de réponse IA.</p>"""),
        ("Étape 5 — HTTPS local guidé (optionnel)",
         """<p>Pour chiffrer les échanges sur votre réseau local (utile
         avec le téléphone), générez un certificat auto-signé. Depuis le
         dossier du projet, dans un terminal Windows :</p>
         <pre class="doc">set PYTHONPATH=src
python -m imperium_os --make-cert data
python -m imperium_os --check-tls --cert data\\imperium-cert.pem --key data\\imperium-key.pem</pre>
         <p>Si le diagnostic est bon, démarrez avec le certificat :</p>
         <pre class="doc">set PYTHONPATH=src
python -m imperium_os --cert data\\imperium-cert.pem --key data\\imperium-key.pem</pre>
         <p>Puis ouvrez <code>https://127.0.0.1:8787</code>.</p>
         <div class="alert err" role="note"><b>Avertissement
         certificat auto-signé :</b> le navigateur affichera un
         avertissement tant que le certificat n'est pas importé dans le
         magasin de confiance de la machine — c'est normal, il n'est pas
         émis par une autorité reconnue. Le chiffrement, lui, est réel
         dès la connexion acceptée. Ne partagez jamais
         <code>imperium-key.pem</code> (clé privée) et ne l'envoyez
         nulle part.</div>"""),
        ("Étape 6 — Pont Impérial",
         """<p>Ouvrez la page <a href="/bridge">Pont Impérial</a>,
         choisissez un dossier synchronisé (par exemple un dossier
         Drive synchronisé sur cette machine) et transmettez la clé
         partagée du Pont <b>une seule fois</b> à l'Ordinateur Impérial
         externe, par un canal sûr. Sans cette clé, aucun import n'est
         accepté.</p>
         <p>Exportez une première fois, vérifiez que le fichier JSON
         apparaît dans le dossier, puis importez un export de test : les
         doublons sont ignorés et tout conflit vous est présenté pour
         arbitrage — rien n'est écrasé en silence. Les documents
         confidentiels ne quittent jamais la machine via le Pont.</p>"""),
        ("Étape 7 — Vérifications finales",
         f"""<ul class="u-ml-1-3rem u-lh-1-9">
         <li>Connexion avec votre compte EMPEREUR réussie.</li>
         <li>Page <a href="/system30">Diagnostic et machine</a> : aucun
         contrôle en échec non expliqué, version affichée
         (installation actuelle : v{esc(version)}).</li>
         <li>Sauvegarde immédiate créée depuis Diagnostic et machine,
         et visible dans la liste des sauvegardes.</li>
         <li>Chat 7874 : une question simple reçoit une réponse du
         modèle local <code>qwen2.5:7b</code> (ou l'indisponibilité
         d'Ollama est annoncée honnêtement).</li>
         <li>État de signature de mise à jour vérifié. {signing_line}</li>
         <li>Pont Impérial : premier export présent dans le dossier
         synchronisé.</li>
         <li>Ancien dossier d'installation conservé jusqu'à validation
         complète, puis archivé ou supprimé par vos soins.</li></ul>
         <p class="sub">Si un contrôle échoue, ne forcez rien : le
         diagnostic indique le remède, et vos données restent dans
         <code>data/</code>, intactes.</p>"""),
    ]
    cards = "".join(
        f'<div class="card u-mb-1-2rem">'
        f'<h2>{esc(title)}</h2><div class="u-mt-0-7rem">{body}</div></div>'
        for title, body in steps)

    return f"""
    {_head("Installation Windows · pas à pas, sous votre contrôle",
           "Assistant d'installation <span class=\"gold\">guidé</span>",
           "ZIP, données, lanceurs Windows, Ollama local, HTTPS guidé, "
           "Pont Impérial et vérifications finales. Cette page ne lance "
           "rien toute seule : chaque commande est exécutée par vous, "
           "Votre Majesté, en connaissance de cause.",
           notice, error)}
    {cards}
    <p class="actions">
      <a class="btn ghost" href="/system30">Retour à Diagnostic et machine</a>
      <a class="btn ghost" href="/bridge">Ouvrir le Pont Impérial</a>
    </p>"""


# ------------------------------------------------- 20. Télécommande impériale

def remote_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la télécommande impériale : actions à valider, presse-papiers, fichiers
    partagés et adresse locale ; data porte cet état. Retourne du HTML."""
    data = _d(data)
    url = str(data.get("url") or "")
    qr_svg = data.get("qr_svg") or ""  # produit par le serveur, inséré tel quel
    pending = _list(data, "pending")
    notifications = _list(data, "notifications")
    clipboard = data.get("clipboard") or ""
    files = _list(data, "files")

    if pending:
        pending_html = "".join(f"""
        <div class="card u-mb-0-9rem">
          <p class="actions">{_badge(_g(a, "kind") or "action")}
            {_badge(_g(a, "status") or "en attente")}
            <span class="muted">{esc(_g(a, "created_at"))}</span></p>
          <p class="u-mt-0-5rem"><b>{esc(_g(a, "title", "Sans titre"))}</b></p>
          <p class="u-mt-0-7rem"><a class="btn ghost small"
            href="/actions">Valider dans les actions préparées</a></p>
        </div>""" for a in pending)
    else:
        pending_html = _empty("Aucune action en attente de validation.")

    if notifications:
        notif_html = "".join(f"""
        <div class="card u-mb-0-9rem">
          <p><b>{esc(_g(n, "title", "Notification"))}</b>
            <span class="muted">· {esc(_g(n, "created_at"))}</span></p>
          <p class="u-mt-0-4rem">{esc(_g(n, "body"))}</p>
        </div>""" for n in notifications)
    else:
        notif_html = _empty("Aucune notification récente.")

    rows = [f"<tr><td><a href=\"/remote/file/{_url_id(f)}\">"
            f"<b>{esc(_g(f, 'name', 'fichier'))}</b></a></td>"
            f"<td>{esc(_g(f, 'size'))}</td>"
            f"<td>{esc(_g(f, 'created_at'))}</td></tr>" for f in files]
    files_html = _table(
        ["Fichier partagé", "Taille", "Déposé le (UTC)"], rows,
        "Aucun fichier partagé entre vos appareils pour le moment.")

    # On sert l'URL validée (nettoyée), pas la valeur brute : ce qui
    # a été contrôlé doit être exactement ce qui est cliquable.
    lien_sur = _safe_link(url)
    url_html = (f'<p class="u-wb-break-all u-mt-0-6rem">'
                f'<a href="{esc(lien_sur)}">{esc(lien_sur)}</a></p>'
                if lien_sur
                else '<p class="muted u-mt-0-6rem">'
                     'Adresse locale non déterminée.</p>')

    return f"""
    {_head("Depuis votre téléphone · réseau local",
           'Télécommande <span class="gold">impériale</span>',
           "Pilotez l'Empire depuis votre téléphone : actions à valider, "
           "notifications, presse-papiers et fichiers partagés.",
           notice, error)}
    <div class="alert err" role="note"><b>Note honnête :</b> cette télécommande ne
    fonctionne que sur votre réseau local (même Wi-Fi que cette machine).
    Aucun accès depuis Internet n'est ouvert, et c'est très bien ainsi.</div>
    <div class="grid">
      <div class="card u-ta-center">
        <h3>Scannez avec votre téléphone</h3>
        <div class="u-m-1rem-auto u-maxw-240px">{qr_svg}</div>
        {url_html}
      </div>
      <div class="card">
        <h2>Presse-papiers partagé</h2>
        {f'<pre class="doc u-m-0-8rem-0">{esc(clipboard)}</pre>'
         if clipboard else '<p class="sub">Vide pour le moment.</p>'}
        {_post_form("/remote/clipboard", csrf, '''
          <label>Texte à partager entre appareils</label>
          <textarea name="text" rows="4"></textarea>
          <p class="u-mt-1rem"><button class="btn" type="submit">
            Partager ce texte</button></p>''')}
      </div>
      <div class="card">
        <h2>Partager un fichier</h2>
        {_post_form("/remote/file", csrf, '''
          <label>Fichier</label>
          <input name="file" type="file" required>
          <p class="u-mt-1-1rem"><button class="btn" type="submit">
            Déposer le fichier</button></p>''', multipart=True)}
      </div>
    </div>
    <h2 class="section">Actions en attente de votre validation</h2>
    {pending_html}
    <h2 class="section">Notifications</h2>
    {notif_html}
    <h2 class="section">Fichiers partagés</h2>
    {files_html}"""


# ------------------------------------------------------------ 21. Mode trône

_THRONE_CSS = """
.throne{position:relative;border:1px solid rgba(212,175,55,.4);
 border-radius:24px;padding:3rem 2rem;text-align:center;overflow:hidden;
 background:radial-gradient(700px 420px at 50% 0%,rgba(212,175,55,.16),
 transparent 65%),linear-gradient(180deg,#141830,#07080f);
 transition:background 1.2s ease}
.throne[data-mood="alert"]{background:radial-gradient(700px 420px at 50% 0%,
 rgba(255,93,108,.22),transparent 65%),linear-gradient(180deg,#1d1226,#0a070f)}
.throne[data-mood="night"]{background:radial-gradient(700px 420px at 50% 0%,
 rgba(93,120,255,.18),transparent 65%),linear-gradient(180deg,#0b1026,#04050a)}
.throne[data-mood="dawn"]{background:radial-gradient(700px 420px at 50% 0%,
 rgba(255,184,77,.22),transparent 65%),linear-gradient(180deg,#1c1830,#090812)}
.throne-crest{width:92px;height:92px;margin:0 auto 1.4rem;position:relative}
.throne-crest i{position:absolute;inset:14px;border:3px solid var(--gold);
 transform:rotate(45deg);border-radius:8px;display:block}
.throne-crest b{position:absolute;inset:0;display:flex;align-items:center;
 justify-content:center;font-family:var(--serif);color:var(--gold2);
 font-size:1.5rem}
.throne h1{font-size:clamp(2.2rem,6vw,3.6rem);letter-spacing:.06em}
.throne .devise-throne{font-family:var(--serif);font-style:italic;
 color:var(--gold2);font-size:1.2rem;margin:1rem 0 2rem}
.throne-stats{display:flex;gap:1rem;justify-content:center;flex-wrap:wrap;
 margin-bottom:2rem}
.throne-stats .card{min-width:150px}
.throne .actions{justify-content:center}
"""

_THRONE_JS = """
(function(){
  var throne=document.getElementById('throne');
  if(!throne)return;
  var alerts=parseInt(throne.getAttribute('data-alerts')||'0',10);
  function mood(){
    var h=new Date().getHours(),m='day';
    if(alerts>0)m='alert';
    else if(h>=22||h<6)m='night';
    else if(h<9||h>=18)m='dawn';
    throne.setAttribute('data-mood',m);
    var label=document.getElementById('throne-mood');
    if(label)label.textContent={alert:'Ambiance d\\'alerte : des points '
      +'attendent votre attention.',night:'Ambiance de nuit.',
      dawn:'Ambiance d\\'aube ou de crépuscule.',
      day:'Ambiance de jour, tout est en ordre.'}[m];}
  mood();setInterval(mood,60000);
  var fs=document.getElementById('throne-fullscreen');
  if(fs)fs.addEventListener('click',function(){
    if(document.fullscreenElement)document.exitFullscreen();
    else if(throne.requestFullscreen)throne.requestFullscreen();});
  var audioCtx=null,osc=null,gain=null;
  var amb=document.getElementById('throne-ambiance');
  if(amb)amb.addEventListener('click',function(){
    if(osc){osc.stop();osc=null;amb.textContent='Activer l\\'ambiance';return;}
    var AC=window.AudioContext||window.webkitAudioContext;
    if(!AC){amb.textContent='Ambiance non disponible dans ce navigateur';
      amb.disabled=true;return;}
    audioCtx=audioCtx||new AC();
    osc=audioCtx.createOscillator();gain=audioCtx.createGain();
    osc.type='sine';osc.frequency.value=110;
    var osc2=audioCtx.createOscillator();osc2.type='sine';
    osc2.frequency.value=164.8;
    gain.gain.value=0.0;
    gain.gain.linearRampToValueAtTime(0.045,audioCtx.currentTime+2);
    osc.connect(gain);osc2.connect(gain);gain.connect(audioCtx.destination);
    osc.start();osc2.start();
    var first=osc;
    osc={stop:function(){gain.gain.linearRampToValueAtTime(0,
      audioCtx.currentTime+0.6);
      setTimeout(function(){first.stop();osc2.stop();},700);}};
    amb.textContent='Couper l\\'ambiance';});
  var wake=document.getElementById('throne-wake');
  var wakeStatus=document.getElementById('throne-wake-status');
  var SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(wake&&!SR){wake.disabled=true;
    if(wakeStatus)wakeStatus.textContent='Réveil vocal non disponible '
      +'dans ce navigateur.';}
  else if(wake){var rec=null,on=false;
    wake.addEventListener('click',function(){
      if(on&&rec){rec.stop();return;}
      rec=new SR();rec.lang='fr-FR';rec.continuous=true;
      rec.interimResults=true;
      rec.onresult=function(e){
        var text='';
        for(var i=0;i<e.results.length;i++)
          text+=e.results[i][0].transcript+' ';
        if(/7874|sept mille huit cent soixante[- ]quatorze/i.test(text)){
          if(wakeStatus)wakeStatus.textContent='7874 en ligne. '
            +'À votre service, Votre Majesté.';
          if('speechSynthesis' in window){
            var u=new SpeechSynthesisUtterance(
              'Ordinateur Impérial 7874 en ligne. À votre service, '
              +'Votre Majesté.');
            u.lang='fr-FR';window.speechSynthesis.speak(u);}
          rec.stop();}};
      rec.onerror=function(e){
        if(wakeStatus)wakeStatus.textContent='Écoute interrompue ('
          +e.error+'). Vérifiez l\\'autorisation du micro.';};
      rec.onend=function(){on=false;
        wake.textContent='Activer le réveil vocal « 7874 »';};
      on=true;wake.textContent='Arrêter l\\'écoute';
      if(wakeStatus)wakeStatus.textContent='7874 écoute : dites « 7874 »…';
      rec.start();});}
})();
"""


def throne_page(user, csrf, data, notice="", error="") -> str:
    """Corps du mode trône plein écran : alertes, décisions en attente et statistiques
    ; data porte cet état. Retourne du HTML."""
    data = _d(data)
    try:
        alerts = int(data.get("alerts") or 0)
    except (TypeError, ValueError):
        alerts = 0
    try:
        pending = int(data.get("pending") or 0)
    except (TypeError, ValueError):
        pending = 0
    stats = data.get("stats") if isinstance(data.get("stats"), dict) else {}

    stats_cards = "".join(
        f'<div class="card"><h3>{esc(label)}</h3>'
        f'<div class="big">{esc(value)}</div></div>'
        for label, value in stats.items())

    return f"""
    {_alerts(notice, error)}
    <style nonce="__IMPERIUM_CSP_NONCE__">{_THRONE_CSS}</style>
    <section class="throne" id="throne" data-alerts="{alerts}"
             data-mood="day">
      <div class="throne-crest" aria-hidden="true"><i></i><b>7874</b></div>
      <div class="kicker">150e règne · Ordinateur Impérial 7874</div>
      <h1>Sa Majesté Impériale,<br>le <span class="gold">150e Empereur</span></h1>
      <p class="devise-throne">« Vie, peuple ensemble »</p>
      <div class="throne-stats">
        <div class="card"><h3>Alertes</h3>
          <div class="big">{alerts}</div></div>
        <div class="card"><h3>En attente de validation</h3>
          <div class="big">{pending}</div></div>
        {stats_cards}
      </div>
      <p class="muted" id="throne-mood"></p>
      <p class="actions u-mt-1-6rem">
        <button class="btn" type="button" id="throne-fullscreen">
          Plein écran cérémoniel</button>
        <button class="btn ghost" type="button" id="throne-ambiance">
          Activer l'ambiance</button>
        <button class="btn ghost" type="button" id="throne-wake">
          Activer le réveil vocal « 7874 »</button>
      </p>
      <p class="muted u-mt-1rem" id="throne-wake-status"></p>
      <p class="muted u-mt-1-4rem u-maxw-62ch u-ml-auto u-mr-auto u-fs-0-9rem">
        Limites honnêtes : le réveil vocal n'écoute que lorsque cette page
        est ouverte et le micro autorisé par votre navigateur — ce n'est
        pas une écoute permanente en arrière-plan. L'ambiance sonore est
        générée localement (WebAudio), aucun fichier n'est chargé.
        L'ambiance visuelle suit l'heure et les alertes.</p>
      <p class="u-mt-1-6rem"><a href="/dashboard">← Salle de contrôle</a></p>
    </section>
    <script nonce="__IMPERIUM_CSP_NONCE__">{_THRONE_JS}</script>"""


# --------------------------------------------------------- 22. Sécurité d'État

_WEBAUTHN_JS = """
(function(){
  var status=document.getElementById('webauthn-status');
  var regBtn=document.getElementById('webauthn-register');
  var loginBtn=document.getElementById('webauthn-login');
  function say(t){if(status)status.textContent=t;}
  if(!window.PublicKeyCredential||!navigator.credentials){
    if(regBtn)regBtn.disabled=true;
    if(loginBtn)loginBtn.disabled=true;
    say('WebAuthn indisponible dans ce navigateur ou ce contexte '
      +'(HTTPS ou localhost requis). Le mot de passe et la double '
      +'authentification restent vos voies d\\'accès.');
    return;}
  var csrfEl=document.getElementById('webauthn-csrf');
  var csrf=csrfEl?csrfEl.value:'';
  function b64ToBuf(s){
    s=s.replace(/-/g,'+').replace(/_/g,'/');
    while(s.length%4)s+='=';
    var bin=atob(s),buf=new Uint8Array(bin.length);
    for(var i=0;i<bin.length;i++)buf[i]=bin.charCodeAt(i);
    return buf.buffer;}
  function bufToB64(buf){
    var bin='',bytes=new Uint8Array(buf);
    for(var i=0;i<bytes.length;i++)bin+=String.fromCharCode(bytes[i]);
    return btoa(bin).replace(/\\+/g,'-').replace(/\\//g,'_')
      .replace(/=+$/,'');}
  function prepare(opts){
    if(opts.challenge)opts.challenge=b64ToBuf(opts.challenge);
    if(opts.user&&opts.user.id)opts.user.id=b64ToBuf(opts.user.id);
    ['allowCredentials','excludeCredentials'].forEach(function(k){
      if(opts[k])opts[k].forEach(function(c){
        if(c.id)c.id=b64ToBuf(c.id);});});
    return opts;}
  function postJson(url,payload){
    payload.csrf=csrf;
    return fetch(url,{method:'POST',
      headers:{'Content-Type':'application/json','X-CSRF':csrf},
      body:JSON.stringify(payload)}).then(function(r){
        return r.json().catch(function(){return {};}).then(function(d){
          if(!r.ok)throw new Error(d.error||('HTTP '+r.status));
          return d;});});}
  if(regBtn)regBtn.addEventListener('click',function(){
    say('Préparation de l\\'enregistrement…');
    var pwEl=document.getElementById('webauthn-password');
    var pw=pwEl?pwEl.value:'';
    if(!pw){say('Re-saisissez votre mot de passe pour enregistrer une clé.');return;}
    postJson('/webauthn/register/options',{password:pw}).then(function(opts){
      return navigator.credentials.create({publicKey:prepare(opts)});
    }).then(function(cred){
      var labelEl=document.getElementById('webauthn-label');
      return postJson('/webauthn/register',{
        id:cred.id,type:cred.type,password:pw,
        label:labelEl?labelEl.value:'',
        response:{attestationObject:bufToB64(cred.response.attestationObject),
          clientDataJSON:bufToB64(cred.response.clientDataJSON)}});
    }).then(function(){
      if(pwEl)pwEl.value='';
      say('Clé enregistrée, Votre Majesté. Rechargez la page pour la voir.');
    }).catch(function(e){if(pwEl)pwEl.value='';
      say('Enregistrement refusé : '+e.message);});});
  if(loginBtn)loginBtn.addEventListener('click',function(){
    say('Présentez votre clé ou votre empreinte…');
    postJson('/webauthn/login/options',{}).then(function(opts){
      return navigator.credentials.get({publicKey:prepare(opts)});
    }).then(function(cred){
      return postJson('/webauthn/login',{
        id:cred.id,type:cred.type,
        response:{authenticatorData:bufToB64(cred.response.authenticatorData),
          clientDataJSON:bufToB64(cred.response.clientDataJSON),
          signature:bufToB64(cred.response.signature),
          userHandle:cred.response.userHandle
            ?bufToB64(cred.response.userHandle):null}});
    }).then(function(){
      say('Identité confirmée. Bienvenue, Votre Majesté.');
    }).catch(function(e){say('Connexion refusée : '+e.message);});});
})();
"""


def security30_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la Sécurité d'État : siège, intrusions et identifiants WebAuthn ; data
    porte cet état. Retourne du HTML."""
    data = _d(data)
    intrusions = _list(data, "intrusions")
    siege = bool(data.get("siege"))
    webauthn = data.get("webauthn") if isinstance(data.get("webauthn"), dict) else {}
    credentials = _list(webauthn, "credentials")

    rows = [f"<tr><td><code>{esc(_g(i, 'ip'))}</code></td>"
            f"<td>{esc(_g(i, 'attempts'))}</td>"
            f"<td>{esc(_g(i, 'last_at'))}</td></tr>" for i in intrusions]
    intrusions_html = _table(
        ["Adresse IP", "Tentatives", "Dernière tentative (UTC)"], rows,
        "Aucune tentative d'intrusion relevée. Les murs tiennent.")

    if siege:
        siege_html = f"""
    <div class="alert err" role="alert"><b>ÉTAT DE SIÈGE ACTIF.</b> Les accès sont
    restreints au strict nécessaire jusqu'à votre levée expresse.</div>
    <div class="card u-mb-1-6rem">
      {_post_form("/security30/siege/off", csrf,
                  '<button class="btn" type="submit">'
                  'Lever l’état de siège</button>')}
    </div>"""
    else:
        siege_html = f"""
    <div class="card u-mb-1-6rem">
      <h2>Déclarer l'état de siège</h2>
      <p class="sub">Verrouillage d'urgence : sessions révoquées, accès
      restreints. Double validation écrite, code TOTP si vous l'avez
      activé. Chaque étape est auditée.</p>
      {_post_form("/security30/siege", csrf, '''
        <label>Confirmation (tapez CONFIRMER)</label>
        <input name="confirm" required pattern="CONFIRMER"
               placeholder="CONFIRMER" autocomplete="off">
        <label>Code de double authentification (si activée)</label>
        <input name="totp_code" inputmode="numeric"
               autocomplete="one-time-code">
        <p class="u-mt-1-2rem"><button class="btn danger"
          type="submit">Déclarer l'état de siège</button></p>''')}
    </div>"""

    if credentials:
        crows = [f"<tr><td><b>{esc(_g(c, 'label') or 'Clé sans nom')}</b></td>"
                 f"<td><code>{esc(str(_g(c, 'id'))[:24])}…</code></td>"
                 f"<td>{esc(_g(c, 'created_at'))}</td></tr>"
                 for c in credentials]
        credentials_html = _table(
            ["Clé / appareil", "Identifiant", "Enregistrée le (UTC)"],
            crows, "")
    else:
        credentials_html = _empty(
            "Aucune clé WebAuthn enregistrée pour le moment.")

    return f"""
    {_head("Protection de l'Empereur et de l'Empire",
           'Sécurité <span class="gold">d’État</span>',
           "Tentatives d'intrusion, état de siège et clés de sécurité "
           "WebAuthn (empreinte, visage ou clé physique).",
           notice, error)}
    {siege_html}
    <h2 class="section">Tentatives d'intrusion</h2>
    {intrusions_html}
    <h2 class="section">Clés WebAuthn</h2>
    <div class="card">
      <p class="sub">{esc(webauthn.get("available_note") or
          "WebAuthn permet de vous connecter par empreinte, visage ou clé "
          "physique, selon votre appareil et votre navigateur.")}</p>
      <input type="hidden" id="webauthn-csrf" value="{esc(csrf)}">
      <label>Mot de passe actuel (re-saisie exigée pour enregistrer)</label>
      <input id="webauthn-password" type="password"
        autocomplete="current-password">
      <label>Nom de la clé à enregistrer</label>
      <input id="webauthn-label" placeholder="Ex. iPhone de Sa Majesté">
      <p class="actions u-mt-1-1rem">
        <button class="btn" type="button" id="webauthn-register">
          Enregistrer une clé</button>
        <button class="btn ghost" type="button" id="webauthn-login">
          Tester la connexion par clé</button>
      </p>
      <p class="muted u-mt-1rem" id="webauthn-status"></p>
    </div>
    <div class="u-mt-1-4rem">{credentials_html}</div>
    <script nonce="__IMPERIUM_CSP_NONCE__">{_WEBAUTHN_JS}</script>"""


# ------------------------------------------------------------ 23. Atelier 7874

_SIGNATURE_JS = """
(function(){
  var canvas=document.getElementById('signature-canvas');
  if(!canvas||!canvas.getContext)return;
  var ctx=canvas.getContext('2d');
  ctx.lineWidth=2.4;ctx.lineCap='round';ctx.strokeStyle='#f3d97b';
  var drawing=false,last=null;
  function pos(e){
    var r=canvas.getBoundingClientRect();
    var src=e.touches?e.touches[0]:e;
    return [(src.clientX-r.left)*(canvas.width/r.width),
            (src.clientY-r.top)*(canvas.height/r.height)];}
  function start(e){drawing=true;last=pos(e);e.preventDefault();}
  function move(e){if(!drawing)return;var p=pos(e);
    ctx.beginPath();ctx.moveTo(last[0],last[1]);
    ctx.lineTo(p[0],p[1]);ctx.stroke();last=p;e.preventDefault();}
  function end(){drawing=false;}
  canvas.addEventListener('mousedown',start);
  canvas.addEventListener('mousemove',move);
  canvas.addEventListener('mouseup',end);
  canvas.addEventListener('mouseleave',end);
  canvas.addEventListener('touchstart',start,{passive:false});
  canvas.addEventListener('touchmove',move,{passive:false});
  canvas.addEventListener('touchend',end);
  var clear=document.getElementById('signature-clear');
  if(clear)clear.addEventListener('click',function(){
    ctx.clearRect(0,0,canvas.width,canvas.height);});
  var form=document.getElementById('signature-form');
  if(form)form.addEventListener('submit',function(){
    var field=document.getElementById('signature-data');
    if(field)field.value=canvas.toDataURL('image/png');});
})();
"""


def atelier_page(user, csrf, data, notice="", error="") -> str:
    """Corps de l'Atelier 7874 : signature et affiche générée ; data porte l'état de
    l'atelier. Retourne du HTML."""
    data = _d(data)
    result = data.get("result") or ""
    poster_svg = data.get("poster_svg") or ""  # SVG procédurale du serveur
    signature_saved = bool(data.get("signature_saved"))

    result_html = ""
    if result:
        result_html = f"""
    <h2 class="section">Résultat de l'atelier</h2>
    <pre class="doc">{esc(result)}</pre>"""
    poster_html = ""
    if poster_svg:
        poster_html = f"""
    <h2 class="section">Affiche générée</h2>
    <div class="card u-ta-center">{poster_svg}</div>"""

    targets = [("fr", "Français"), ("en", "Anglais"), ("es", "Espagnol"),
               ("de", "Allemand"), ("it", "Italien"), ("pt", "Portugais")]
    return f"""
    {_head("Création assistée · tout en local",
           'Atelier <span class="gold">7874</span>',
           "Vision, affiches procédurales, traduction et signature "
           "impériale — avec les limites réelles de chaque outil, "
           "affichées sans détour.",
           notice, error)}
    {result_html}{poster_html}
    <div class="grid u-mt-1-6rem">
      <div class="card">
        <h2>Vision — analyser une image</h2>
        <p class="sub">{esc(data.get("vision_note") or
            "L'analyse dépend du modèle local disponible dans NOVA OS ; "
            "sans modèle de vision, 7874 le dira au lieu d'inventer.")}</p>
        {_post_form("/atelier/vision", csrf, '''
          <label>Image à analyser</label>
          <input name="image" type="file" accept="image/*" required>
          <label>Question sur l'image (optionnel)</label>
          <input name="question">
          <p class="u-mt-1-1rem"><button class="btn" type="submit">
            Analyser l'image</button></p>''', multipart=True)}
      </div>
      <div class="card">
        <h2>Affiche impériale</h2>
        <p class="sub">{esc(data.get("image_note") or
            "Affiche SVG générée de façon procédurale par 7874 : "
            "blason, titre et sous-titre, sans ressource externe.")}</p>
        {_post_form("/atelier/poster", csrf, '''
          <label>Titre</label><input name="title" required>
          <label>Sous-titre</label><input name="subtitle">
          <p class="u-mt-1-1rem"><button class="btn" type="submit">
            Générer l'affiche</button></p>''')}
      </div>
      <div class="card">
        <h2>Traduction</h2>
        <p class="sub">Traduction par le modèle local de NOVA OS quand la
        liaison est établie ; sinon, 7874 le signale honnêtement.</p>
        {_post_form("/atelier/translate", csrf, f'''
          <label>Texte à traduire</label>
          <textarea name="text" rows="5" required></textarea>
          <label>Langue cible</label>
          <select name="target">{_options(targets, "en")}</select>
          <p class="u-mt-1-1rem"><button class="btn" type="submit">
            Traduire</button></p>''')}
      </div>
      <div class="card">
        <h2>Signature impériale</h2>
        <p class="sub">{'Une signature est déjà conservée ; en dessiner '
            'une nouvelle la remplacera.' if signature_saved else
            'Aucune signature conservée pour le moment.'}
          Dessinez au doigt ou à la souris.</p>
        <form method="post" action="/atelier/signature"
              id="signature-form">
          {_csrf(csrf)}
          <input type="hidden" name="data_url" id="signature-data">
          <canvas id="signature-canvas" width="640" height="220"
            class="u-w-100pct u-bg-0a0c15 u-b-1px-solid-var-line u-br-12px u-touch-none"
            aria-label="Zone de signature"></canvas>
          <p class="actions u-mt-1rem">
            <button class="btn" type="submit">Conserver la signature</button>
            <button class="btn ghost" type="button" id="signature-clear">
              Effacer</button>
          </p>
        </form>
      </div>
    </div>
    <script nonce="__IMPERIUM_CSP_NONCE__">{_SIGNATURE_JS}</script>"""


# --------------------------------------------------------- 24. NOVA OS intégré

def nova_page(user, csrf, data, notice="", error="") -> str:
    """Corps de la page NOVA OS intégré : liaison Ollama, modèles et file d'attente ;
    data porte cet état. Retourne du HTML."""
    data = _d(data)
    reachable = bool(data.get("reachable"))
    url = str(data.get("url") or "")
    models = [str(m) for m in _list(data, "models")]
    queue = _list(data, "queue")
    pc = data.get("pc") if isinstance(data.get("pc"), dict) else {}

    state = ("en ligne — liaison établie" if reachable
             else "injoignable — 7874 répond en mode système, sans IA")
    lien_sur = _safe_link(url)
    url_html = (f'<a href="{esc(lien_sur)}">{esc(lien_sur)}</a>'
                if lien_sur else esc(url or "—"))

    models_html = ""
    if models:
        items = "".join(
            f'<li>{esc(m)}'
            + (' <span class="badge on">modèle actif</span>'
               if m == str(data.get("model") or "") else "")
            + '</li>' for m in models)
        models_html = (f'<ul class="u-ml-1-3rem u-lh-2">'
                       f'{items}</ul>')
    else:
        models_html = _empty(
            "Aucun modèle détecté. Installez qwen2.5:7b depuis "
            "Diagnostic et machine, ou lancez Ollama.")

    if queue:
        rows = []
        for mission in queue:
            if isinstance(mission, dict):
                rows.append(
                    f"<tr><td>{esc(_g(mission, 'created_at'))}</td>"
                    f"<td><b>{esc(_g(mission, 'title', 'Mission'))}</b></td>"
                    f"<td>{esc(_g(mission, 'guardian') or '—')}</td>"
                    f"<td>{_badge(_g(mission, 'status') or 'en file')}</td></tr>")
            else:
                rows.append(
                    f"<tr><td>—</td><td><b>{esc(mission)}</b></td>"
                    f"<td>—</td><td>{_badge('en file')}</td></tr>")
        queue_html = _table(
            ["Créée le (UTC)", "Mission en file", "Gardien", "Statut"],
            rows, "")
    else:
        queue_html = _empty(
            "File de missions vide : NOVA OS est au repos, prêt à servir.")

    return f"""
    {_head("IA locale · Ollama / Qwen · aucun cloud",
           'NOVA OS <span class="gold">intégré</span>',
           "Le moteur d'intelligence local de l'Empire, supervisé par "
           "7874. Vos données ne quittent pas cette machine.",
           notice, error)}
    <div class="grid">
      <div class="card"><h3>Liaison NOVA OS</h3>
        <p class="u-mt-0-7rem">{_badge(state)}</p>
        <p class="sub u-m-0-6rem-0-0">Adresse : {url_html}<br>
          Modèle actif : {esc(data.get("model") or "—")}</p></div>
      <div class="card"><h3>Machine hôte</h3>
        <p class="sub u-mt-0-7rem">
          Processeur : {esc(pc.get("cpu") or "—")}<br>
          Mémoire : {esc(pc.get("ram") or "—")}<br>
          Disque : {esc(pc.get("disk") or "—")}<br>
          Plateforme : {esc(pc.get("platform") or "—")}</p></div>
      <div class="card"><h3>Parler à 7874</h3>
        <p class="sub u-mt-0-7rem">La conversation utilise
        ce modèle local quand la liaison est établie.</p>
        <p><a class="btn" href="/chat">Ouvrir la conversation</a></p></div>
    </div>
    <h2 class="section">Modèles locaux présents</h2>
    <div class="card">{models_html}</div>
    <h2 class="section">File des missions</h2>
    {queue_html}"""


# ------------------------------------------------------------------- registre
# (défini après les fonctions, qu'il référence ; web.py l'importe tel quel)

PAGES = {
    "/memory": ("Mémoire unifiée", knowledge_page),
    "/bridge": ("Pont Impérial", bridge_page),
    "/journal": ("Chronique du règne", journal_page),
    "/guardians": ("Les six Gardiens", guardians_page),
    "/council": ("Salle du Conseil", council_page),
    "/actions": ("Actions préparées", actions_page),
    "/tasks": ("Bureau de l'Empereur", tasks_page),
    "/notes": ("Notes rapides", notes_page),
    "/inbox": ("Boîte de réception impériale", inbox_page),
    "/import": ("Import en masse", import_page),
    "/trash": ("Corbeille et versions", trash_page),
    "/territories": ("Carte territoriale", territories_page),
    "/economy": ("Économie impériale", economy_page),
    "/units": ("Unités impériales", units_page),
    "/intel": ("Renseignement", intel_page),
    "/constitution": ("Constitution vivante", constitution_page),
    "/simulation": ("Événements et citoyens — SIMULATION", simulation_page),
    "/weather": ("Ciel de la capitale", weather_page),
    "/system30": ("Diagnostic et machine", system30_page),
    "/install-guide": ("Assistant d'installation guidé", install_guide_page),
    "/remote": ("Télécommande impériale", remote_page),
    "/throne": ("Mode trône", throne_page),
    "/security30": ("Sécurité d'État", security30_page),
    "/atelier": ("Atelier 7874", atelier_page),
    "/nova": ("NOVA OS intégré", nova_page),
}
