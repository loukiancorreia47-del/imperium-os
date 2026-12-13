"""Pages v2.5 « Salle de Contrôle Impériale ».

Globe impérial (canvas), chronologie des 150 règnes, cérémonie de
nomination, documents officiels, vote mondial, coffre-fort, notifications,
clés API, mode OVERDRIVE. JS/CSS/SVG inline uniquement, échappement
systématique, aucune ressource externe.

Même contrat que views.py : chaque fonction retourne le corps de page
en HTML, les données sont fournies par l'appelant, tout est échappé
par esc(). Le paramètre csrf est présent partout pour une signature
uniforme, même sur les pages sans formulaire.
"""
from __future__ import annotations

import json

from .hardening80 import safe_href80
from .views import (crest_svg, _alert, _events_table, _options,
                    _status_badge, esc, paginer, pagination_html, pct_class)

GLOBE_JS = """
(function(){
  var canvas=document.getElementById('globe');
  if(!canvas||!canvas.getContext)return;
  var markers=JSON.parse(canvas.getAttribute('data-markers')||'[]');
  var ctx=canvas.getContext('2d');
  var angle=0.6,tilt=0.42,scale=1,dragging=false,lastX=0,hover=false;
  var reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function resize(){
    var r=canvas.getBoundingClientRect(),d=window.devicePixelRatio||1;
    canvas.width=r.width*d;canvas.height=r.height*d;}
  resize();window.addEventListener('resize',resize);
  function project(lat,lon){
    var la=lat*Math.PI/180,lo=lon*Math.PI/180+angle;
    var x=Math.cos(la)*Math.sin(lo),y=Math.sin(la),z=Math.cos(la)*Math.cos(lo);
    var y2=y*Math.cos(tilt)-z*Math.sin(tilt);
    var z2=y*Math.sin(tilt)+z*Math.cos(tilt);
    var R=Math.min(canvas.width,canvas.height)*0.44*scale;
    return [canvas.width/2+x*R,canvas.height/2-y2*R,z2];}
  function draw(){
    var w=canvas.width,h=canvas.height,R=Math.min(w,h)*0.44*scale;
    ctx.clearRect(0,0,w,h);
    var grad=ctx.createRadialGradient(w/2-R*0.35,h/2-R*0.35,R*0.1,
      w/2,h/2,R*1.15);
    grad.addColorStop(0,'rgba(70,80,160,0.55)');
    grad.addColorStop(0.75,'rgba(20,24,48,0.85)');
    grad.addColorStop(1,'rgba(5,6,12,0.95)');
    ctx.fillStyle=grad;ctx.beginPath();
    ctx.arc(w/2,h/2,R,0,Math.PI*2);ctx.fill();
    ctx.strokeStyle='rgba(212,175,55,0.75)';ctx.lineWidth=1.6;
    ctx.stroke();
    ctx.lineWidth=0.7;
    for(var lat=-60;lat<=60;lat+=20){
      ctx.strokeStyle='rgba(150,165,230,0.28)';ctx.beginPath();
      for(var lon=-180;lon<=180;lon+=4){
        var p=project(lat,lon);
        if(p[2]<0)continue;
        if(lon===-180)ctx.moveTo(p[0],p[1]);else ctx.lineTo(p[0],p[1]);}
      ctx.stroke();}
    for(var lon2=-180;lon2<180;lon2+=20){
      ctx.strokeStyle='rgba(150,165,230,0.22)';ctx.beginPath();
      for(var lat2=-88;lat2<=88;lat2+=4){
        var q=project(lat2,lon2);
        if(q[2]<0)continue;
        if(lat2===-88)ctx.moveTo(q[0],q[1]);else ctx.lineTo(q[0],q[1]);}
      ctx.stroke();}
    markers.forEach(function(m){
      var p=project(m.lat,m.lon);
      if(p[2]<0.05)return;
      ctx.fillStyle=m.couleur||'#f3d97b';
      ctx.shadowColor=m.couleur||'#f3d97b';ctx.shadowBlur=14;
      ctx.beginPath();ctx.arc(p[0],p[1],5.5,0,Math.PI*2);ctx.fill();
      ctx.shadowBlur=0;
      ctx.fillStyle='rgba(240,237,223,0.95)';
      ctx.font='600 13px "Segoe UI",sans-serif';
      ctx.fillText(m.nom,p[0]+11,p[1]+4);});
  }
  function loop(){
    if(!dragging&&!hover&&!reduced)angle+=0.0022;
    draw();requestAnimationFrame(loop);}
  loop();
  canvas.addEventListener('pointerdown',function(e){
    dragging=true;lastX=e.clientX;canvas.setPointerCapture(e.pointerId);});
  canvas.addEventListener('pointermove',function(e){
    if(dragging){angle+=(e.clientX-lastX)*0.008;lastX=e.clientX;}});
  canvas.addEventListener('pointerup',function(){dragging=false;});
  canvas.addEventListener('mouseenter',function(){hover=true;});
  canvas.addEventListener('mouseleave',function(){hover=false;dragging=false;});
  canvas.addEventListener('wheel',function(e){
    e.preventDefault();
    scale=Math.max(0.7,Math.min(1.5,scale+(e.deltaY<0?0.06:-0.06)));},
    {passive:false});
  canvas.addEventListener('click',function(e){
    var r=canvas.getBoundingClientRect();
    var mx=(e.clientX-r.left)*(canvas.width/r.width);
    var my=(e.clientY-r.top)*(canvas.height/r.height);
    for(var i=0;i<markers.length;i++){
      var p=project(markers[i].lat,markers[i].lon);
      if(p[2]>0.05&&Math.hypot(mx-p[0],my-p[1])<26){
        window.location=markers[i].lien;return;}}});
})();
"""

# Positions symboliques des marqueurs (l'Empire est mondial et secret ;
# la capitale reste à définir : aucun lieu réel n'est affirmé).
_DEPT_POSITIONS = [(48, 10), (35, -95), (-15, -55), (25, 78), (5, 22), (-28, 140)]


def globe_page(user, departments, chancellor_name) -> str:
    """Corps du globe impérial : marqueurs des départements sur un canvas, Grand
    Chancelier et tableau des départements. Retourne du HTML."""
    markers = [{"nom": "Capitale — à définir", "lat": 47, "lon": 3,
                "lien": "/departments", "couleur": "#ff5d6c"}]
    rows = ""
    for dept, (lat, lon) in zip(departments, _DEPT_POSITIONS):
        markers.append({"nom": dept["name"][:38], "lat": lat, "lon": lon,
                        "lien": "/departments", "couleur": "#f3d97b"})
        rows += (f"<tr><td>{esc(dept['position'])}</td>"
                 f"<td><b>{esc(dept['name'])}</b></td>"
                 f"<td>{esc(dept['director'] or 'non nommé')}</td>"
                 f"<td>{_status_badge(dept['status'])}</td>"
                 f"<td>{esc(dept['effectif'])}</td></tr>")
    chancellor = (esc(chancellor_name) if chancellor_name
                  else "poste vacant")
    return f"""
    <div class="kicker">Empire mondial · existence secrète depuis le 21e règne</div>
    <h1>Globe <span class="gold">impérial</span></h1>
    <p class="sub">L'Empire est mondial ; ses gouvernements nationaux conservent
    leur autonomie locale. Les marqueurs sont symboliques : la capitale reste
    <b>à définir</b> par Sa Majesté, les noms des départements <b>à retrouver</b>.
    Glissez pour tourner, molette pour zoomer, cliquez un marqueur.</p>
    <div class="globe-wrap">
      <div>
        <canvas id="globe" data-markers="{esc(json.dumps(markers, ensure_ascii=False))}"
          aria-label="Globe impérial interactif"></canvas>
        <noscript><p class="sub">Globe interactif indisponible sans JavaScript :
        les départements sont listés ci-contre.</p></noscript>
      </div>
      <div>
        <div class="card u-mb-1-1rem">
          <h3>Grand Chancelier</h3>
          <p class="u-mt-0-5rem"><b>{chancellor}</b></p>
          <p class="sub">Coordination du gouvernement et des six départements,
          sous l'autorité suprême de Sa Majesté.</p>
        </div>
        <div class="table-wrap"><table><thead><tr><th>#</th><th>Département</th>
        <th>Directeur</th><th>Statut</th><th>Effectif</th></tr></thead>
        <tbody>{rows}</tbody></table></div>
      </div>
    </div>
    <script nonce="__IMPERIUM_CSP_NONCE__">{GLOBE_JS}</script>"""


CHRONOLOGY_JS = """
(function(){
  var detail=document.getElementById('reign-detail');
  var buttons=document.querySelectorAll('.reign');
  function select(btn){
    buttons.forEach(function(b){b.classList.remove('sel');});
    btn.classList.add('sel');
    detail.innerHTML='';
    var h=document.createElement('h2');
    h.textContent=btn.getAttribute('data-number')+'e règne — '
      +btn.getAttribute('data-name');
    var st=document.createElement('p');st.className='sub';
    st.textContent='Statut : '+btn.getAttribute('data-status');
    var facts=document.createElement('p');
    facts.textContent=btn.getAttribute('data-facts');
    detail.appendChild(h);detail.appendChild(st);detail.appendChild(facts);
    var edit=document.getElementById('reign-edit-link');
    if(edit)edit.href='/chronology/'+btn.getAttribute('data-number')+'/edit';}
  buttons.forEach(function(b){
    b.addEventListener('click',function(){select(b);});});
  var current=document.querySelector('.reign.current');
  if(current){select(current);
    current.scrollIntoView({inline:'center',block:'nearest'});}
})();
"""


def chronology_page(user, reigns, csrf: str) -> str:
    """Corps de la chronologie des 150 règnes : boutons par règne et panneau de détail
    rempli côté client en textContent. Retourne du HTML."""
    items = ""
    for r in reigns:
        known = " known" if r["status"] == "VALIDÉ" else ""
        current = " current" if r["number"] == 150 else ""
        short = r["name"].split("—")[0].strip()
        items += (
            f'<button type="button" class="reign{known}{current}" '
            f'data-number="{r["number"]}" data-name="{esc(r["name"])}" '
            f'data-status="{esc(r["status"])}" data-facts="{esc(r["facts"])}">'
            f'<span class="dot2"></span><b>{r["number"]}</b>'
            f'<span>{esc(short[:26])}</span></button>')
    edit = ('<p class="u-mt-1rem"><a class="btn ghost small" '
            'id="reign-edit-link" href="/chronology/150/edit">'
            'Corriger / valider ce règne</a></p>'
            ) if user.can("chronology.manage") else ""
    documented = sum(1 for r in reigns if r["status"] == "VALIDÉ")
    return f"""
    <div class="kicker">Dynasties et succession · 150 règnes</div>
    <h1>Chronologie des <span class="gold">150 règnes</span></h1>
    <p class="sub">{documented} règne(s) documenté(s) et validé(s) ; les autres
    restent <b>À VÉRIFIER</b> — aucun nom n'est inventé. Les 18e et 19e règnes
    portent un nom transmis mais <b>non validé</b>, donc non inscrit. Cliquez
    un règne pour le consulter ; le 150e, en or, est le vôtre.</p>
    <div class="card"><div class="timeline">{items}</div></div>
    <div class="card u-mt-1-4rem" id="reign-detail"></div>
    {edit}
    <script nonce="__IMPERIUM_CSP_NONCE__">{CHRONOLOGY_JS}</script>"""


def reign_form(user, csrf: str, reign, error: str = "", statuses=()) -> str:
    """Corps du formulaire de correction/validation d'un règne. Retourne du HTML."""
    return f"""
    <h1>{reign['number']}<sup>e</sup> <span class="gold">règne</span></h1>
    <p class="sub"><a href="/chronology">← Chronologie</a> · Correction et
    validation réservées à l'EMPEREUR ; chaque modification est auditée.
    Ne validez que ce qui est établi.</p>
    {_alert(error)}
    <div class="card">
      <form method="post" action="/chronology/{reign['number']}/edit">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Nom du règne</label>
        <input name="name" value="{esc(reign['name'])}" required>
        <label>Statut</label>
        <select name="status">{_options(statuses, reign['status'])}</select>
        <label>Faits établis</label>
        <textarea name="facts" rows="9">{esc(reign['facts'])}</textarea>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
        Enregistrer le règne</button></p>
      </form>
    </div>"""


def nominations_page(user, csrf: str, departments, chancellor,
                     ranks=(), error: str = "", notice: str = "") -> str:
    """Corps de la cérémonie de nomination : départements, Grand Chancelier et
    formulaires de nomination. Retourne du HTML."""
    if chancellor:
        state = (f'<div class="alert ok">Grand Chancelier en fonction : '
                 f"<b>{esc(chancellor['name'])}</b>. Pour nommer un successeur, "
                 f"archivez ou suspendez d'abord sa fiche personnel.</div>")
    else:
        state = ('<div class="alert err" role="status">Poste de Grand Chancelier : '
                 '<b>vacant</b>. Le contrat préparé le 2026-12-12 attend '
                 'votre nomination.</div>')
    dept_options = '<option value="">— Aucun département —</option>' + "".join(
        f'<option value="{d["id"]}">{esc(d["name"])}</option>'
        for d in departments)
    return f"""
    <div class="kicker">Acte souverain</div>
    <h1>Cérémonie de <span class="gold">nomination</span></h1>
    <p class="sub">Nommer depuis la salle de contrôle : acte officiel numéroté,
    contrat de fonction pour le Grand Chancelier (issu du modèle archivé),
    sceau impérial, inscription automatique au personnel, au registre des
    décisions et aux archives. Tout est audité.</p>
    {_alert(error)}{_alert(notice, 'ok')}{state}
    <div class="card">
      <div class="u-d-flex u-gap-1-4rem u-ai-center u-fw-wrap">
        <div class="u-w-92px u-h-92px">{crest_svg()}</div>
        <p class="sub u-flex-1 u-minw-240px">« Nul ne peut prétendre à
        la fonction sans acte de nomination impérial. » La nomination relève de
        la seule décision de Sa Majesté.</p>
      </div>
      <form method="post" action="/nominations">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Nom du titulaire</label><input name="name" required>
        <label>Rang dans la hiérarchie</label>
        <select name="rank">{_options(ranks, 'Grand Chancelier')}</select>
        <label>Fonction précise (optionnel)</label><input name="function">
        <label>Département (optionnel)</label>
        <select name="department_id">{dept_options}</select>
        <label>Rémunération (Grand Chancelier, optionnel)</label>
        <input name="remuneration" placeholder="À fixer par Sa Majesté">
        <label class="switch u-mt-1-1rem">
          <input type="checkbox" name="confirm" value="1" required>
          Je nomme solennellement ce titulaire, en pleine autorité impériale.
        </label>
        <p class="u-mt-1-3rem"><button class="btn" type="submit">
        Prononcer la nomination</button></p>
      </form>
    </div>"""


_KIND_LABELS = {"decret": "Décret impérial", "ordre": "Ordre impérial",
                "nomination": "Acte de nomination"}


def official_page(user, csrf: str, documents, error: str = "",
                  notice: str = "") -> str:
    """Corps des documents officiels : liste et formulaire de création. Retourne du
    HTML."""
    if documents:
        rows = "".join(
            f"<tr><td><code>{esc(d['number'])}</code></td>"
            f"<td><a href=\"/official/{d['id']}\"><b>{esc(d['title'])}</b></a></td>"
            f"<td>{esc(_KIND_LABELS.get(d['kind'], d['kind']))}</td>"
            f"<td>{esc(d['recipient'] or '—')}</td>"
            f"<td>{esc(d['created_at'])}</td></tr>" for d in documents)
        table = (f'<div class="table-wrap"><table><thead><tr><th>Numéro</th>'
                 f'<th>Titre</th><th>Type</th><th>Destinataire</th>'
                 f'<th>Date (UTC)</th></tr></thead><tbody>{rows}</tbody>'
                 f'</table></div>')
    else:
        table = (f'<div class="empty" role="status">{crest_svg()}<p>Aucun document officiel. '
                 f'Le premier décret attend votre signature.</p></div>')
    form = ""
    if user.can("official.manage"):
        form = f"""
    <div class="card u-mt-1-6rem">
      <h2>Générer un document officiel</h2>
      <p class="sub">Numérotation séquentielle par type et par année, sceau
      impérial, archivage automatique.</p>
      <form method="post" action="/official">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Type</label>
        <select name="kind">
          <option value="decret">Décret impérial</option>
          <option value="ordre">Ordre impérial</option>
        </select>
        <label>Titre</label><input name="title" required>
        <label>Destinataire / portée</label><input name="recipient">
        <label>Texte officiel</label>
        <textarea name="body" rows="9" required></textarea>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
        Signer et archiver</button></p>
      </form>
    </div>"""
    return f"""
    <div class="kicker">Actes de l'Empire</div>
    <h1>Documents <span class="gold">officiels</span></h1>
    <p class="sub">Décrets, ordres et actes de nomination numérotés, scellés et
    archivés. Téléchargeables en version imprimable ou texte.</p>
    {_alert(error)}{_alert(notice, 'ok')}{table}{form}"""


def official_detail(user, doc, csrf: str) -> str:
    """Corps de la fiche d'un document officiel, avec liens vers la version imprimable
    et le téléchargement. Retourne du HTML."""
    return f"""
    <div class="kicker">{esc(_KIND_LABELS.get(doc['kind'], doc['kind']))} ·
    {esc(doc['number'])}</div>
    <h1>{esc(doc['title'])}</h1>
    <p class="sub"><a href="/official">← Documents officiels</a> ·
    Destinataire : {esc(doc['recipient'] or '—')} · {esc(doc['created_at'])} ·
    par {esc(doc['created_by'])}</p>
    <p class="actions no-print u-mb-1-2rem">
      <a class="btn" href="/official/{doc['id']}/print">Version imprimable scellée</a>
      <a class="btn ghost" href="/official/{doc['id']}/download">Télécharger (.txt)</a>
    </p>
    <pre class="doc">{esc(doc['body'])}</pre>"""


def official_print(doc, crest_html: str) -> str:
    """Document officiel autonome, imprimable, avec sceau."""
    body_html = esc(doc["body"]).replace("\n", "<br>")
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<title>{esc(doc['number'])} — {esc(doc['title'])}</title>
<style nonce="__IMPERIUM_CSP_NONCE__">
body{{font-family:Georgia,"Times New Roman",serif;color:#1c1710;
background:#f7f2e2;margin:0;padding:3rem 1rem}}
.sheet{{max-width:780px;margin:0 auto;background:#fffdf4;
border:2px solid #8a6d1f;outline:6px double rgba(138,109,31,.35);
padding:3.2rem 3.4rem;box-shadow:0 24px 60px rgba(60,45,10,.25)}}
.head{{text-align:center;border-bottom:1px solid #cbbd8f;padding-bottom:1.4rem}}
.head .crest-svg{{width:104px;height:104px}}
.kicker{{letter-spacing:.4em;color:#8a6d1f;font-size:.72rem;
text-transform:uppercase;margin-top:.8rem}}
h1{{font-size:1.9rem;margin:.6rem 0 .3rem}}
.meta{{color:#5c543e;font-size:.92rem}}
.body{{margin-top:2rem;line-height:1.85;font-size:1.04rem;text-align:justify}}
.sign{{margin-top:3rem;display:flex;justify-content:space-between;
align-items:flex-end;gap:2rem}}
.seal{{width:128px;height:128px;opacity:.92;transform:rotate(-6deg)}}
.doc-title{{text-align:center;margin-top:1.8rem}}
.devise{{text-align:center;font-style:italic;color:#8a6d1f;margin-top:2.6rem;
border-top:1px solid #cbbd8f;padding-top:1.1rem}}
@media print{{body{{background:#fff;padding:0}}.sheet{{box-shadow:none}}}}
</style></head><body>
<div class="sheet">
  <div class="head">{crest_html}
    <div class="kicker">Empire · Sa Majesté Impériale, le 150e Empereur</div>
    <h1>{esc(_KIND_LABELS.get(doc['kind'], doc['kind']))}</h1>
    <div class="meta">{esc(doc['number'])} · {esc(doc['created_at'][:10])}</div>
  </div>
  <h2 class="doc-title">{esc(doc['title'])}</h2>
  <div class="body">{body_html}</div>
  <div class="sign">
    <div>Sa Majesté Impériale,<br>le 150e Empereur<br><br>
    <i>Signature impériale</i></div>
    <div class="seal">{crest_html}</div>
  </div>
  <div class="devise">« Vie, peuple ensemble »</div>
</div></body></html>"""


def polls_page(user, csrf: str, polls, error: str = "",
               notice: str = "") -> str:
    """Corps du vote mondial : liste des scrutins et formulaire de création. Retourne
    du HTML."""
    if polls:
        rows = "".join(
            f"<tr><td><a href=\"/polls/{p['id']}\"><b>{esc(p['question'])}</b></a></td>"
            f"<td>{'<span class=\"badge on\">Ouvert</span>' if p['status'] == 'ouvert' else '<span class=\"badge muted-b\">Clos</span>'}</td>"
            f"<td>{esc(p['created_at'])}</td><td>{esc(p['created_by'])}</td></tr>"
            for p in polls)
        table = (f'<div class="table-wrap"><table><thead><tr><th>Question</th>'
                 f'<th>État</th><th>Créé le (UTC)</th><th>Par</th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div>')
    else:
        table = (f'<div class="empty" role="status">{crest_svg()}<p>Aucun scrutin. Le vote '
                 f'mondial contraignant attend sa première question.</p></div>')
    form = ""
    if user.can("polls.manage"):
        form = f"""
    <div class="card u-mt-1-6rem">
      <h2>Ouvrir un vote mondial</h2>
      <form method="post" action="/polls">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Question soumise au vote</label><input name="question" required>
        <label>Description</label><textarea name="description" rows="3"></textarea>
        <label>Options (une par ligne, deux minimum)</label>
        <textarea name="options" rows="4" required
          placeholder="Oui&#10;Non"></textarea>
        <label>Date de clôture (optionnel, format AAAA-MM-JJTHH:MM)</label>
        <input name="closes_at" placeholder="2026-12-31T23:59">
        <label class="switch u-mt-1rem">
          <input type="checkbox" name="allow_change" value="1">
          Autoriser le changement de vote avant clôture
        </label>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
        Ouvrir le scrutin</button></p>
      </form>
    </div>"""
    return f"""
    <div class="kicker">Constitution · vote mondial contraignant</div>
    <h1>Vote <span class="gold">mondial</span></h1>
    <p class="sub">Un vote par compte, dépouillement en direct, résultat archivé
    au registre des décisions. L'audit ne révèle jamais le choix individuel.</p>
    {_alert(error)}{_alert(notice, 'ok')}{table}{form}"""


def poll_detail(user, csrf: str, data: dict, error: str = "",
                notice: str = "") -> str:
    """Corps d'un scrutin : options, résultats en barres et vote ; data regroupe
    scrutin, options et vote courant. Retourne du HTML."""
    poll, options, total = data["poll"], data["options"], data["total"]
    bars = ""
    for o in options:
        pct = round(100 * o["votes"] / total) if total else 0
        mine = (' <span class="badge info">votre vote</span>'
                if data["my_option_id"] == o["id"] else "")
        vote_btn = ""
        if poll["status"] == "ouvert" and user.can("polls.vote") and (
                data["my_option_id"] is None or poll["allow_change"]):
            vote_btn = (f'<form method="post" action="/polls/{poll["id"]}/vote" '
                        f'class="u-d-inline">'
                        f'<input type="hidden" name="csrf" value="{esc(csrf)}">'
                        f'<input type="hidden" name="option_id" value="{o["id"]}">'
                        f'<button class="btn ghost small" type="submit">'
                        f'Voter</button></form>')
        bars += f"""
        <div class="card u-mb-0-9rem">
          <div class="u-d-flex u-jc-space-between u-gap-1rem u-ai-center u-fw-wrap">
            <b>{esc(o['label'])}</b>{mine}
            <span class="muted">{o['votes']} voix · {pct} %</span>{vote_btn}
          </div>
          <div class="poll-bar"><i class="{pct_class(pct)}"></i></div>
        </div>"""
    close_form = ""
    if poll["status"] == "ouvert" and user.can("polls.manage"):
        close_form = f"""
    <form method="post" action="/polls/{poll['id']}/close" class="u-mt-1-4rem">
      <input type="hidden" name="csrf" value="{esc(csrf)}">
      <label class="switch">
        <input type="checkbox" name="confirm" value="1" required>
        Clore définitivement et archiver le résultat au registre
      </label>
      <p class="u-mt-1rem"><button class="btn danger" type="submit">
      Clore le scrutin</button></p>
    </form>"""
    state = ('<span class="badge on">Ouvert</span>'
             if poll["status"] == "ouvert"
             else '<span class="badge muted-b">Clos</span>')
    return f"""
    <div class="kicker">Vote mondial</div>
    <h1>{esc(poll['question'])}</h1>
    <p class="sub"><a href="/polls">← Tous les scrutins</a> · {state} ·
    {total} voix exprimée(s)
    {('· clôture prévue le ' + esc(poll['closes_at'])) if poll['closes_at'] else ''}
    {('· changement de vote autorisé' if poll['allow_change'] else '· vote définitif')}</p>
    {_alert(error)}{_alert(notice, 'ok')}
    {f'<pre class="doc u-mb-1-4rem">{esc(poll["description"])}</pre>' if poll['description'] else ''}
    {bars}{close_form}"""


def vault_page(user, csrf: str, is_setup: bool, unlocked: bool,
               documents=(), error: str = "", notice: str = "") -> str:
    """Corps du coffre-fort : initialisation, déverrouillage ou liste des documents
    chiffrés selon is_setup/unlocked. Retourne du HTML."""
    if not is_setup:
        content = f"""
    <div class="card">
      <h2>Initialiser le coffre-fort</h2>
      <p class="sub">Choisissez le mot de passe du coffre (12 caractères
      minimum), distinct de votre mot de passe de compte. Les documents seront
      chiffrés au repos ; la clé n'est jamais stockée.</p>
      <div class="alert err" role="alert"><span>Mot de passe du coffre
      perdu = contenu perdu. Aucune clé de secours n'existe, pas même pour
      7874. <b>Notez-le dans un endroit sûr avant de continuer.</b></span></div>
      <form method="post" action="/vault/setup">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Mot de passe du coffre</label>
        <input name="vault_password" type="password"
               autocomplete="new-password" required>
        <label>Confirmez</label>
        <input name="vault_password2" type="password"
               autocomplete="new-password" required>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
        Sceller le coffre</button></p>
      </form>
    </div>"""
    elif not unlocked:
        content = f"""
    <div class="card">
      <h2>Coffre verrouillé</h2>
      <p class="sub">Déverrouillage réservé à l'EMPEREUR, session courte de
      10 minutes, chaque accès audité sans le contenu.</p>
      <form method="post" action="/vault/unlock">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Mot de passe du coffre</label>
        <input name="vault_password" type="password"
               autocomplete="current-password" required autofocus>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
        Déverrouiller</button></p>
      </form>
    </div>"""
    else:
        if documents:
            rows = "".join(
                f"<tr><td><a href=\"/vault/{d['id']}\"><b>{esc(d['title'])}</b></a></td>"
                f"<td>{esc(d['updated_at'])}</td>"
                f"<td><form method=\"post\" action=\"/vault/{d['id']}/delete\">"
                f"<input type=\"hidden\" name=\"csrf\" value=\"{esc(csrf)}\">"
                f"<button class=\"btn danger\" type=\"submit\">Supprimer</button>"
                f"</form></td></tr>" for d in documents)
            table = (f'<div class="table-wrap"><table><thead><tr><th>Titre</th>'
                     f'<th>Modifié le (UTC)</th><th></th></tr></thead>'
                     f'<tbody>{rows}</tbody></table></div>')
        else:
            table = (f'<div class="empty" role="status">{crest_svg()}<p>Coffre vide. '
                     f'Les secrets de l\'Empire attendent.</p></div>')
        content = f"""
    <p class="actions u-mb-1-2rem">
      <span class="badge on">Coffre déverrouillé</span>
      <form method="post" action="/vault/lock" class="u-d-inline">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <button class="btn ghost small" type="submit">Verrouiller maintenant</button>
      </form>
    </p>
    {table}
    <div class="card u-mt-1-6rem">
      <h2>Déposer un document chiffré</h2>
      <form method="post" action="/vault/add">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Titre</label><input name="title" required>
        <label>Contenu secret</label>
        <textarea name="content" rows="9" required></textarea>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
        Chiffrer et déposer</button></p>
      </form>
    </div>"""
    return f"""
    <div class="kicker">Réservé à l'EMPEREUR · chiffrement au repos</div>
    <h1>Coffre-fort <span class="gold">impérial</span></h1>
    <p class="sub">Documents chiffrés avec une clé dérivée de votre mot de passe
    du coffre (PBKDF2 + flux HMAC-SHA256 + MAC, construction documentée).
    Même la base de données ne contient que du chiffré.</p>
    {_alert(error)}{_alert(notice, 'ok')}{content}"""


def vault_document_page(document: dict) -> str:
    """Corps d'un document du coffre déchiffré en session (titre et contenu échappés).
    Retourne du HTML."""
    return f"""
    <div class="kicker">Coffre-fort · document déchiffré en session</div>
    <h1>{esc(document['title'])}</h1>
    <p class="sub"><a href="/vault">← Retour au coffre</a> ·
    modifié le {esc(document['updated_at'])} (UTC)</p>
    <pre class="doc">{esc(document['content'])}</pre>"""


def notifications_page(user, csrf: str, notifications,
                       page: int = 1, par_page: int = 50) -> str:
    """Corps des notifications paginées ; seuls les liens internes validés deviennent
    cliquables. Retourne du HTML."""
    notifications, page, total_pages, _total = paginer(
        notifications, page, par_page)
    if notifications:
        rows = ""
        for n in notifications:
            unread = n["read_at"] is None
            safe_link = safe_href80(n["link"] or "")  # V8 (D2)
            link = (f'<a href="{esc(safe_link)}">Ouvrir</a>'
                    if safe_link else "")
            mark = ""
            if unread:
                mark = (f'<form method="post" '
                        f'action="/notifications/{n["id"]}/read" '
                        f'class="u-d-inline">'
                        f'<input type="hidden" name="csrf" value="{esc(csrf)}">'
                        f'<button class="btn ghost small" type="submit">'
                        f'Marquer lu</button></form>')
            rows += (f"<tr><td>{esc(n['created_at'])}</td>"
                     f"<td>{'<b>' if unread else ''}{esc(n['title'])}"
                     f"{'</b>' if unread else ''}<br>"
                     f"<span class='muted'>{esc(n['body'])}</span></td>"
                     f"<td><span class='badge info'>{esc(n['kind'])}</span></td>"
                     f"<td><div class='actions'>{link}{mark}</div></td></tr>")
        table = (f'<div class="table-wrap"><table><thead><tr><th>Date (UTC)</th>'
                 f'<th>Notification</th><th>Type</th><th></th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div>')
    else:
        table = (f'<div class="empty" role="status">{crest_svg()}<p>Aucune notification. '
                 f'L\'Empire est calme.</p></div>')
    return f"""
    <div class="kicker">Alertes et événements</div>
    <h1>Notifications <span class="gold">impériales</span></h1>
    <p class="sub">Sécurité, décisions en attente, votes, nominations.</p>
    <p class="actions u-mb-1-2rem">
      <form method="post" action="/notifications/read-all" class="u-d-inline">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <button class="btn ghost small" type="submit">Tout marquer lu</button>
      </form>
      <button class="btn ghost small" type="button" id="notif-permission">
      Activer les notifications du navigateur</button>
    </p>
    {table}
    {pagination_html(page, total_pages, '/notifications',
                     aria_label="Pagination des notifications")}
    <script nonce="__IMPERIUM_CSP_NONCE__">
    document.getElementById('notif-permission').addEventListener('click',function(){{
      if(!('Notification' in window)){{(window.imperiumToast?window.imperiumToast('Notifications non disponibles dans ce navigateur.','warn'):void 0);return;}}
      Notification.requestPermission().then(function(p){{
        if(p==='granted')new Notification('IMPERIUM OS',
          {{body:'Notifications impériales activées, Votre Majesté.'}});}});}});
    </script>"""


def api_keys_page(user, csrf: str, keys, error: str = "", notice: str = "",
                  new_key: dict | None = None) -> str:
    """Corps des clés API : liste, création, révocation ; new_key n'est affichée qu'une
    fois, à la création. Retourne du HTML."""
    created = ""
    if new_key:
        created = f"""
    <div class="card u-mb-1-6rem">
      <h2>Votre clé « {esc(new_key['name'])} »</h2>
      <p class="sub">Copiez-la maintenant : elle ne sera plus jamais affichée.
      Seule son empreinte est conservée.</p>
      <p><code class="secret">{esc(new_key['key'])}</code></p>
    </div>"""
    if keys:
        rows = ""
        for k in keys:
            state = ('<span class="badge off">Révoquée</span>'
                     if k["revoked_at"] else '<span class="badge on">Active</span>')
            revoke = ""
            if not k["revoked_at"]:
                revoke = (f'<form method="post" action="/api-keys/{k["id"]}/revoke">'
                          f'<input type="hidden" name="csrf" value="{esc(csrf)}">'
                          f'<button class="btn danger" type="submit">Révoquer</button>'
                          f'</form>')
            rows += (f"<tr><td><b>{esc(k['name'])}</b></td>"
                     f"<td><code>{esc(k['prefix'])}…</code></td>"
                     f"<td>{esc(k['scopes'])}</td><td>{state}</td>"
                     f"<td>{esc(k['last_used_at'] or 'jamais')}</td>"
                     f"<td>{revoke}</td></tr>")
        table = (f'<div class="table-wrap"><table><thead><tr><th>Nom</th>'
                 f'<th>Préfixe</th><th>Scopes</th><th>État</th>'
                 f'<th>Dernier usage</th><th></th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div>')
    else:
        table = (f'<div class="empty" role="status">{crest_svg()}<p>Aucune clé API. NOVA OS '
                 f'attend son laissez-passer.</p></div>')
    return f"""
    <div class="kicker">Réservé à l'EMPEREUR</div>
    <h1>API <span class="gold">impériale</span></h1>
    <p class="sub">Clés d'accès pour NOVA OS et vos outils : hachées en base,
    affichées une seule fois, périmètres (scopes) stricts, 60 requêtes/minute.
    Documentation complète : <code>docs/API.md</code> et ci-dessous.</p>
    {_alert(error)}{_alert(notice, 'ok')}{created}{table}
    <div class="card u-mt-1-6rem">
      <h2>Créer une clé</h2>
      <form method="post" action="/api-keys">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Nom (ex. NOVA OS)</label><input name="name" required>
        <label class="switch u-mt-0-8rem">
          <input type="checkbox" name="scope_read" value="1" checked>
          read — lecture (état, départements, décisions, personnel)
        </label>
        <label class="switch u-mt-0-8rem">
          <input type="checkbox" name="scope_write_decisions" value="1">
          write:decisions — créer des décisions
        </label>
        <label class="switch u-mt-0-8rem">
          <input type="checkbox" name="scope_write_personnel" value="1">
          write:personnel — créer des fiches personnel
        </label>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
        Émettre la clé</button></p>
      </form>
    </div>
    <div class="card u-mt-1-6rem">
      <h2>Endpoints</h2>
      <pre class="doc">GET  /api/v1/etat           (scope read)
GET  /api/v1/departements   (scope read)
GET  /api/v1/decisions      (scope read)
GET  /api/v1/personnel      (scope read)
POST /api/v1/decisions      (scope write:decisions)  JSON: title, body, status, author
POST /api/v1/personnel      (scope write:personnel)  JSON: name, rank, function

En-tête : Authorization: Bearer &lt;votre clé&gt;</pre>
    </div>"""


def overdrive_page(user, csrf: str, sessions, events, stats: dict,
                   schema_version: int, db_size: int,
                   error: str = "", notice: str = "") -> str:
    """Corps du mode OVERDRIVE : sessions, événements et statistiques système. Retourne
    du HTML."""
    rows = ""
    for s in sessions:
        rows += (f"<tr><td><b>{esc(s['username'])}</b></td>"
                 f"<td>{esc(s['role'])}</td><td>{esc(s['ip'] or '—')}</td>"
                 f"<td>{esc(s['created_at'])}</td>"
                 f"<td>{esc(s['expires_at'])}</td>"
                 f"<td><form method=\"post\" action=\"/overdrive/revoke-session\">"
                 f"<input type=\"hidden\" name=\"csrf\" value=\"{esc(csrf)}\">"
                 f"<input type=\"hidden\" name=\"token_hash\" "
                 f"value=\"{esc(s['token_hash'])}\">"
                 f"<button class=\"btn danger\" type=\"submit\">Révoquer</button>"
                 f"</form></td></tr>")
    sessions_table = (
        f'<div class="table-wrap"><table><thead><tr><th>Compte</th><th>Rôle</th>'
        f'<th>IP</th><th>Ouverte (UTC)</th><th>Expire (UTC)</th><th></th></tr>'
        f'</thead><tbody>{rows}</tbody></table></div>' if rows else
        '<p class="sub">Aucune session active.</p>')
    size_kb = f"{db_size / 1024:.1f} Ko" if db_size else "—"
    return f"""
    <div class="kicker u-c-var-danger">Protocole d'administration informatique</div>
    <h1>Mode <span class="gold">OVERDRIVE</span></h1>
    <div class="overdrive-zone">
      <p><b>Rappel constitutionnel :</b> OVERDRIVE est un code d'administration
      <i>informatique</i> de 7874 (paramètres, priorités, règles internes).
      Il ne confère aucune légitimité politique, ne modifie ni la succession
      ni la Constitution. Contrôler 7874 ne fait pas de son détenteur un
      Empereur. Chaque action ici est confirmée et auditée à la seconde.</p>
    </div>
    {_alert(error)}{_alert(notice, 'ok')}
    <div class="grid">
      <div class="card"><h3>Sessions actives</h3>
        <div class="big">{stats['sessions_actives']}</div></div>
      <div class="card"><h3>Comptes</h3>
        <div class="big">{stats['utilisateurs']}</div>
        <p class="sub">{stats['utilisateurs_actifs']} actif(s)</p></div>
      <div class="card"><h3>Base locale</h3>
        <div class="big u-fs-1-7rem">{esc(size_kb)}</div>
        <p class="sub">Schéma v{esc(schema_version)} · SQLite local</p></div>
      <div class="card"><h3>Événements d'audit</h3>
        <div class="big">{stats['evenements_audit']}</div></div>
    </div>
    <h2 class="section">Sessions actives — révocation d'urgence</h2>
    {sessions_table}
    <h2 class="section">Actions sensibles</h2>
    <div class="card">
      <form method="post" action="/overdrive/revoke-all-sessions">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label class="switch">
          <input type="checkbox" name="confirm" value="1" required>
          Révoquer toutes les sessions sauf la mienne, immédiatement
        </label>
        <p class="u-mt-1rem"><button class="btn danger" type="submit">
        Révocation générale</button></p>
      </form>
      <p class="sub u-mt-1-2rem">Sauvegarde, paramètres Ollama et
      clés API restent dans <a href="/system">NOVA CORE</a>,
      <a href="/settings">Paramètres</a> et <a href="/api-keys">Clés API</a>.</p>
    </div>
    <h2 class="section">Journal en direct</h2>
    <div id="control-events">{_events_table(events, with_ip=True)}</div>
    <script nonce="__IMPERIUM_CSP_NONCE__">
    setInterval(function(){{
      fetch('/control/state').then(function(r){{return r.json();}})
      .then(function(){{}}).catch(function(){{}});}},15000);
    </script>"""


def offline_page() -> str:
    """Corps de la page hors-ligne servie sans connexion. Retourne du HTML."""
    return f"""
    <div class="empty u-mt-3rem">{crest_svg()}
      <h1>Hors <span class="gold">ligne</span></h1>
      <p class="sub u-m-1rem-auto">IMPERIUM OS est injoignable pour
      le moment. 7874 conserve les archives ; reconnectez-vous à votre machine
      pour reprendre la salle de contrôle.</p>
      <p><button class="btn" type="button" id="offline-retry">Réessayer la connexion</button></p>
      <p class="devise">« Vie, peuple ensemble »</p>
    </div>
    <script nonce="__IMPERIUM_CSP_NONCE__">
    document.getElementById('offline-retry')
      .addEventListener('click', function () {{ location.reload(); }});
    </script>"""
