"""Vues HTML d'IMPERIUM OS v2.0 : refonte graphique impériale noir/or.

CSS et JavaScript intégrés, aucune ressource externe (ni CDN, ni police
web, ni image distante) : icônes et blason en SVG inline, favicon en
data URI. L'intro cinématique et le chat utilisent du JS inline — le
CSP est ajusté en conséquence dans web.py (voir
docs/ARCHITECTURE_V2_0.md). Tout contenu dynamique est échappé côté
serveur ; côté client, le chat n'insère que du textContent.
"""
from __future__ import annotations

import html
from urllib.parse import quote

from . import __version__

# Favicon : losange doré impérial, SVG inline en data URI.
_FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>"
    "<rect width='64' height='64' rx='14' fill='#0b0c14'/>"
    "<rect x='17' y='17' width='30' height='30' fill='none' "
    "stroke='#d4af37' stroke-width='4' transform='rotate(45 32 32)'/>"
    "<circle cx='32' cy='32' r='6' fill='#f3d97b'/></svg>")
FAVICON = "data:image/svg+xml," + quote(_FAVICON_SVG, safe="")

# Blason impérial animé (intro + connexion) : losange, couronne, étoile.
CREST_SVG = """
<svg class="crest-svg" viewBox="0 0 120 120" role="img" aria-label="Blason impérial">
  <defs>
    <linearGradient id="goldg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#f6e27a"/><stop offset=".5" stop-color="#d4af37"/>
      <stop offset="1" stop-color="#8a6d1f"/>
    </linearGradient>
  </defs>
  <circle class="crest-ring" cx="60" cy="60" r="54" fill="none"
          stroke="url(#goldg)" stroke-width="1.5" stroke-dasharray="4 6"/>
  <rect class="crest-diamond" x="30" y="30" width="60" height="60" fill="none"
        stroke="url(#goldg)" stroke-width="3" transform="rotate(45 60 60)"/>
  <path class="crest-crown" d="M42 68 L46 50 L55 60 L60 46 L65 60 L74 50 L78 68 Z"
        fill="url(#goldg)"/>
  <rect x="42" y="70" width="36" height="4" fill="url(#goldg)"/>
  <circle class="crest-star" cx="60" cy="84" r="3.2" fill="#f6e27a"/>
</svg>"""

_ICONS = {
    "dashboard": '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    "chat": '<path d="M21 11.5a8.5 8.5 0 0 1-12.4 7.5L3 21l2-5.6A8.5 8.5 0 1 1 21 11.5z"/><path d="M8.5 10.5h.01M12 10.5h.01M15.5 10.5h.01"/>',
    "departments": '<path d="M3 21h18M5 21V8l7-5 7 5v13"/><path d="M9 21v-6h6v6M12 8h.01"/>',
    "decisions": '<path d="M12 3v3M5 21h14M12 6v15"/><path d="M6 6l-3 6a3.5 3.5 0 0 0 6 0L6 6zM18 6l-3 6a3.5 3.5 0 0 0 6 0l-3-6z"/>',
    "archives": '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9M10 13h4"/>',
    "personnel": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.4 3.4-5 6.5-5s5.7 1.6 6.5 5"/><path d="M16 5.2a3.5 3.5 0 0 1 0 5.9M18.5 15.4c1.6.7 2.7 2.2 3.1 4.6"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.8-3.8"/>',
    "users": '<path d="M12 3l7 3v5c0 4.6-3 8.4-7 10-4-1.6-7-5.4-7-10V6l7-3z"/><path d="M9.5 12l2 2 3.5-4"/>',
    "audit": '<path d="M6 2h9l5 5v15H6z"/><path d="M14 2v6h6M9 13h6M9 17h6"/>',
    "system": '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="10" y="10" width="4" height="4"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    "settings": '<circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.5 5.5l2.1 2.1M16.4 16.4l2.1 2.1M18.5 5.5l-2.1 2.1M7.6 16.4l-2.1 2.1"/>',
    "account": '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4.2-6 8-6s7 2 8 6"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5M21 12H9"/>',
}


def _icon(name: str) -> str:
    return (f'<svg class="ico" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true">{_ICONS[name]}</svg>')


CSS = """
:root{
--bg:#06070c;--bg2:#0b0d17;--panel:#101322;--panel2:#161a2e;--panel3:#1c2138;
--line:#2b3050;--line-soft:rgba(212,175,55,.16);
--gold:#d4af37;--gold2:#f3d97b;--gold3:#8a6d1f;
--text:#f0eddf;--muted:#a7adc4;--faint:#6e7592;
--danger:#ff5d6c;--ok:#3ddc97;--warn:#ffb84d;--info:#5db9ff;--violet:#b79cff;
--shadow:0 24px 60px rgba(0,0,0,.55);--radius:18px;
--serif:Georgia,"Times New Roman","Palatino Linotype",serif;
--sans:"Segoe UI",system-ui,-apple-system,Roboto,Helvetica,Arial,sans-serif}
*{box-sizing:border-box;margin:0;padding:0}
html{scroll-behavior:smooth}
body{background:
 radial-gradient(1100px 560px at 85% -10%,rgba(58,64,140,.5) 0,transparent 60%),
 radial-gradient(900px 520px at -10% 110%,rgba(122,90,20,.35) 0,transparent 55%),
 linear-gradient(180deg,var(--bg2),var(--bg));
 color:var(--text);font-family:var(--sans);min-height:100vh;line-height:1.55}
a{color:var(--gold2);text-decoration:none;transition:color .15s}
a:hover{color:#ffe9a3;text-decoration:underline}
::selection{background:rgba(212,175,55,.35)}
/* ---- structure : barre latérale ---- */
.sidebar{position:fixed;inset:0 auto 0 0;width:258px;z-index:30;display:flex;
 flex-direction:column;gap:.4rem;padding:1.3rem 1rem;
 background:linear-gradient(180deg,rgba(16,19,34,.97),rgba(8,9,16,.97));
 border-right:1px solid var(--line-soft);backdrop-filter:blur(10px)}
.brand{display:flex;align-items:center;gap:.8rem;padding:.2rem .4rem 1.1rem;
 border-bottom:1px solid var(--line-soft);margin-bottom:.9rem}
.brand .crest-svg{width:46px;height:46px;flex:none}
.brand-name{font-family:var(--serif);font-weight:700;letter-spacing:.22em;
 font-size:1.02rem;line-height:1.15}
.brand-name .gold{color:var(--gold)}
.brand-sub{color:var(--faint);font-size:.68rem;letter-spacing:.28em;margin-top:.25rem}
.navlink{display:flex;align-items:center;gap:.75rem;padding:.62rem .8rem;
 border-radius:12px;color:var(--muted);font-weight:600;font-size:.95rem;
 border:1px solid transparent;transition:all .15s}
.navlink:hover{color:var(--text);background:rgba(212,175,55,.07);text-decoration:none}
.navlink.active{color:var(--gold2);background:linear-gradient(90deg,rgba(212,175,55,.16),rgba(212,175,55,.03));
 border-color:var(--line-soft)}
.ico{width:20px;height:20px;flex:none}
.nav-section{color:var(--faint);font-size:.66rem;letter-spacing:.3em;
 text-transform:uppercase;margin:1rem .8rem .35rem}
.sidebar-foot{margin-top:auto;border-top:1px solid var(--line-soft);padding-top:1rem}
.who{padding:0 .4rem .7rem}.who b{display:block;font-size:.98rem}
.who .muted{color:var(--faint);font-size:.8rem}
.role{display:inline-block;color:#171106;background:linear-gradient(90deg,var(--gold),var(--gold2));
 padding:.14rem .6rem;border-radius:999px;font-size:.68rem;font-weight:800;
 letter-spacing:.1em;margin-top:.35rem}
.has-sidebar .main-wrap{margin-left:258px}
.main-wrap{min-height:100vh;display:flex;flex-direction:column}
main{flex:1;width:100%;max-width:1220px;margin:0 auto;padding:2.4rem 2rem 3rem}
footer{color:var(--faint);text-align:center;padding:1.5rem;font-size:.84rem;
 border-top:1px solid rgba(43,48,80,.5)}
footer .gold{color:var(--gold)}
/* ---- titres ---- */
.kicker{letter-spacing:.38em;color:var(--gold);font-weight:700;font-size:.72rem;
 text-transform:uppercase;margin-bottom:.5rem}
h1{font-family:var(--serif);font-size:2.15rem;letter-spacing:.02em;font-weight:700}
h1 .gold{color:var(--gold);font-style:italic}
h2{font-family:var(--serif);font-size:1.3rem}
h2.section{margin:2.4rem 0 1.1rem;display:flex;align-items:center;gap:.9rem}
h2.section::after{content:"";flex:1;height:1px;
 background:linear-gradient(90deg,var(--line-soft),transparent)}
.sub{color:var(--muted);margin:.45rem 0 1.6rem;max-width:70ch}
.muted{color:var(--muted)}
/* ---- cartes ---- */
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(235px,1fr));gap:1.1rem}
.card{position:relative;background:linear-gradient(165deg,var(--panel2),var(--panel));
 border:1px solid var(--line);border-radius:var(--radius);padding:1.35rem;
 box-shadow:var(--shadow);transition:transform .18s,border-color .18s}
.card::before{content:"";position:absolute;inset:0 0 auto 0;height:1px;
 background:linear-gradient(90deg,transparent,rgba(243,217,123,.55),transparent);
 border-radius:var(--radius) var(--radius) 0 0}
.card.hoverable:hover{transform:translateY(-3px);border-color:rgba(212,175,55,.45)}
.card h3{color:var(--faint);font-size:.74rem;letter-spacing:.22em;text-transform:uppercase}
.big{font-family:var(--serif);font-size:2.7rem;font-weight:700;margin:.3rem 0;
 color:var(--gold2);line-height:1.05}
.gauge{height:8px;border-radius:99px;background:rgba(255,255,255,.07);
 overflow:hidden;margin:.7rem 0 .2rem}
.gauge>i{display:block;height:100%;border-radius:99px;
 background:linear-gradient(90deg,var(--gold3),var(--gold),var(--gold2));
 transition:width .8s ease}
.module{display:flex;justify-content:space-between;align-items:center;gap:1rem}
.empty{border:1px dashed var(--line);border-radius:var(--radius);
 padding:2.2rem;text-align:center;color:var(--muted);background:rgba(16,19,34,.5)}
.empty .crest-svg{width:56px;height:56px;opacity:.55;margin-bottom:.7rem}
/* ---- tableaux ---- */
.table-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:var(--radius);
 box-shadow:var(--shadow)}
table{width:100%;border-collapse:collapse;background:rgba(13,15,26,.85);min-width:560px}
th,td{padding:.85rem 1rem;text-align:left;border-bottom:1px solid rgba(43,48,80,.65);
 font-size:.94rem;vertical-align:middle}
th{color:var(--faint);letter-spacing:.14em;text-transform:uppercase;font-size:.68rem;
 background:rgba(22,26,46,.7)}
tbody tr{transition:background .12s}tbody tr:hover{background:rgba(212,175,55,.05)}
tr:last-child td{border-bottom:none}
/* ---- badges ---- */
.badge{display:inline-block;padding:.16rem .65rem;border-radius:999px;
 font-size:.74rem;font-weight:700;letter-spacing:.04em;border:1px solid transparent;
 white-space:nowrap}
.badge.on{background:rgba(61,220,151,.13);color:var(--ok);border-color:rgba(61,220,151,.35)}
.badge.off{background:rgba(255,93,108,.12);color:var(--danger);border-color:rgba(255,93,108,.35)}
.badge.warn{background:rgba(255,184,77,.13);color:var(--warn);border-color:rgba(255,184,77,.4)}
.badge.info{background:rgba(93,185,255,.13);color:var(--info);border-color:rgba(93,185,255,.4)}
.badge.violet{background:rgba(183,156,255,.13);color:var(--violet);border-color:rgba(183,156,255,.4)}
.badge.muted-b{background:rgba(167,173,196,.12);color:var(--muted);border-color:rgba(167,173,196,.3)}
/* ---- boutons & formulaires ---- */
.btn{display:inline-flex;align-items:center;gap:.5rem;justify-content:center;
 background:linear-gradient(90deg,var(--gold3),var(--gold) 45%,var(--gold2));
 color:#171106;border:none;padding:.72rem 1.4rem;border-radius:12px;font-weight:800;
 cursor:pointer;letter-spacing:.03em;font-family:var(--sans);font-size:.95rem;
 box-shadow:0 10px 26px rgba(212,175,55,.22);transition:all .15s}
.btn:hover{filter:brightness(1.1);transform:translateY(-1px);text-decoration:none;color:#171106}
.btn:active{transform:translateY(0)}
.btn.ghost{background:transparent;color:var(--gold2);border:1px solid rgba(212,175,55,.55);
 box-shadow:none}
.btn.ghost:hover{background:rgba(212,175,55,.1);color:#ffe9a3}
.btn.danger{background:transparent;color:var(--danger);border:1px solid rgba(255,93,108,.6);
 box-shadow:none;padding:.45rem .9rem}
.btn.danger:hover{background:rgba(255,93,108,.12);color:#ffb3ba}
.btn.small{padding:.45rem .95rem;font-size:.88rem}
.btn.block{width:100%}
label{display:block;color:var(--muted);font-size:.85rem;margin:1rem 0 .35rem;font-weight:600}
input,select,textarea{width:100%;background:#0a0c15;border:1px solid var(--line);
 color:var(--text);padding:.78rem .95rem;border-radius:12px;font-size:1rem;
 font-family:var(--sans);transition:border-color .15s,box-shadow .15s}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--gold);
 box-shadow:0 0 0 3px rgba(212,175,55,.18)}
input::placeholder,textarea::placeholder{color:var(--faint)}
.switch{display:flex;align-items:center;gap:.8rem;cursor:pointer}
.switch input{width:auto;accent-color:var(--gold);transform:scale(1.25)}
.alert{padding:.9rem 1.1rem;border-radius:12px;margin-bottom:1.1rem;border:1px solid}
.alert.err{background:rgba(255,93,108,.1);border-color:rgba(255,93,108,.55);color:#ffb3ba}
.alert.ok{background:rgba(61,220,151,.1);border-color:rgba(61,220,151,.5);color:#a9f2d2}
.searchbar{display:flex;gap:.6rem;flex-wrap:wrap}.searchbar input{flex:1;min-width:200px}
.searchbar select{width:auto}
.actions{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center}
pre.doc{white-space:pre-wrap;word-break:break-word;background:rgba(13,15,26,.85);
 border:1px solid var(--line);border-radius:var(--radius);padding:1.4rem;line-height:1.7;
 font-family:var(--serif);font-size:1.02rem}
code.secret{font-size:1.12rem;letter-spacing:.1em;color:var(--gold2);word-break:break-all}
/* ---- pages d'authentification ---- */
.hero{min-height:100vh;display:grid;grid-template-columns:1.12fr .88fr;position:relative;
 overflow:hidden}
.hero::before{content:"";position:absolute;inset:0;pointer-events:none;
 background:radial-gradient(700px 420px at 22% 38%,rgba(212,175,55,.13),transparent 65%),
 radial-gradient(600px 500px at 88% 85%,rgba(58,64,140,.4),transparent 60%)}
.hero-left{padding:4.5rem;display:flex;flex-direction:column;justify-content:center;
 gap:1.3rem;position:relative}
.hero-left .crest-svg{width:118px;height:118px;
 filter:drop-shadow(0 0 26px rgba(212,175,55,.35))}
.hero-left h1{font-size:clamp(3rem,6.5vw,5rem);line-height:1.0}
.hero-left p{color:var(--muted);max-width:36rem;line-height:1.7;font-size:1.05rem}
.devise{border-left:3px solid var(--gold);padding-left:1.1rem;color:var(--gold2);
 font-family:var(--serif);font-style:italic;font-size:1.15rem}
.hero-stats{display:flex;gap:2.2rem;flex-wrap:wrap;margin-top:.6rem}
.hero-stats div b{display:block;font-family:var(--serif);font-size:1.5rem;color:var(--gold2)}
.hero-stats div span{color:var(--faint);font-size:.74rem;letter-spacing:.2em;
 text-transform:uppercase}
.hero-right{display:flex;align-items:center;justify-content:center;padding:2rem;
 position:relative}
.login-card{width:min(440px,100%);background:linear-gradient(165deg,#191d33,#0d0f1a);
 border:1px solid rgba(212,175,55,.3);border-radius:24px;padding:2.3rem;
 box-shadow:0 40px 90px rgba(0,0,0,.65),0 0 70px rgba(212,175,55,.08);
 animation:rise .7s ease both}
.login-card h2{font-size:1.6rem;margin-bottom:.3rem}
.login-card .btn{width:100%;margin-top:1.4rem;padding:.95rem;font-size:1rem}
@keyframes rise{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}
/* ---- intro cinématique ---- */
#intro{position:fixed;inset:0;z-index:100;display:flex;flex-direction:column;
 align-items:center;justify-content:center;gap:1.6rem;text-align:center;
 background:radial-gradient(800px 500px at 50% 42%,#171b31 0,#05060a 70%);
 animation:intro-out .7s ease 3.7s forwards}
#intro.done{opacity:0;visibility:hidden;transition:opacity .6s,visibility .6s}
@keyframes intro-out{to{opacity:0;visibility:hidden}}
#intro .crest-svg{width:170px;height:170px;
 filter:drop-shadow(0 0 34px rgba(212,175,55,.45));animation:crest-in 1.2s ease both}
@keyframes crest-in{from{opacity:0;transform:scale(.82) rotate(-4deg)}
 to{opacity:1;transform:none}}
.crest-ring{transform-origin:60px 60px;animation:spin 26s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
#intro .intro-title{font-family:var(--serif);font-size:clamp(2rem,6vw,3.4rem);
 letter-spacing:.3em;animation:rise .9s .25s ease both}
#intro .intro-title .gold{color:var(--gold)}
#intro .intro-sub{color:var(--gold2);letter-spacing:.42em;font-size:.72rem;
 text-transform:uppercase;animation:rise .9s .45s ease both}
.intro-lines{font-family:"Consolas","SF Mono",monospace;color:var(--muted);
 font-size:.88rem;line-height:1.9;min-height:6.2em}
.intro-lines div{opacity:0;animation:line-in .45s ease forwards}
.intro-lines .ok{color:var(--ok)}
@keyframes line-in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.intro-bar{width:min(420px,80vw);height:5px;border-radius:99px;
 background:rgba(255,255,255,.08);overflow:hidden}
.intro-bar>i{display:block;height:100%;width:0;border-radius:99px;
 background:linear-gradient(90deg,var(--gold3),var(--gold2));
 animation:fill 3.3s .2s cubic-bezier(.25,.7,.3,1) forwards}
@keyframes fill{to{width:100%}}
#intro-skip{position:absolute;right:1.6rem;bottom:1.6rem;background:transparent;
 border:1px solid rgba(212,175,55,.5);color:var(--gold2);padding:.55rem 1.2rem;
 border-radius:999px;cursor:pointer;font-family:var(--sans);font-weight:700}
#intro-skip:hover{background:rgba(212,175,55,.12)}
@media(prefers-reduced-motion:reduce){
 #intro{display:none}
 *,*::before,*::after{animation-duration:.01ms!important;transition-duration:.01ms!important}
 html{scroll-behavior:auto}}
/* ---- chat 7874 ---- */
.chat-shell{display:flex;flex-direction:column;height:calc(100vh - 270px);
 min-height:440px;background:linear-gradient(170deg,var(--panel2),var(--panel));
 border:1px solid var(--line);border-radius:var(--radius);box-shadow:var(--shadow);
 overflow:hidden}
.chat-head{display:flex;align-items:center;gap:1rem;padding:1rem 1.3rem;
 border-bottom:1px solid var(--line-soft);background:rgba(10,12,22,.6);flex-wrap:wrap}
.chat-head .crest-svg{width:44px;height:44px;flex:none}
.chat-head b{font-family:var(--serif);font-size:1.1rem}
.chat-head .muted{font-size:.85rem}
.liaison{margin-left:auto;display:flex;align-items:center;gap:.5rem;font-size:.85rem}
.dot{width:10px;height:10px;border-radius:50%;background:var(--danger);
 box-shadow:0 0 10px rgba(255,93,108,.8)}
.dot.on{background:var(--ok);box-shadow:0 0 10px rgba(61,220,151,.8)}
.chat-log{flex:1;overflow-y:auto;padding:1.4rem;display:flex;flex-direction:column;gap:1rem}
.msg{max-width:min(760px,88%);padding:.95rem 1.15rem;border-radius:18px;
 white-space:pre-wrap;word-break:break-word;line-height:1.65;
 animation:rise .35s ease both}
.msg .msg-meta{display:block;font-size:.7rem;letter-spacing:.16em;text-transform:uppercase;
 margin-bottom:.4rem;opacity:.75}
.msg.user{align-self:flex-end;background:linear-gradient(135deg,#3a2f10,#241c08);
 border:1px solid rgba(212,175,55,.45);border-bottom-right-radius:6px}
.msg.assistant{align-self:flex-start;background:rgba(28,33,56,.9);
 border:1px solid var(--line);border-bottom-left-radius:6px}
.msg .src-systeme{color:var(--warn)}.msg .src-ollama{color:var(--ok)}
.msg.typing{color:var(--muted);font-style:italic}
.chat-form{display:flex;gap:.7rem;padding:1rem 1.2rem;border-top:1px solid var(--line-soft);
 background:rgba(10,12,22,.6)}
.chat-form textarea{flex:1;resize:none;min-height:52px;max-height:140px}
.chat-form .btn{align-self:flex-end;padding:.85rem 1.5rem}
.chat-empty{margin:auto;text-align:center;color:var(--muted);max-width:460px}
.chat-empty .crest-svg{width:84px;height:84px;margin-bottom:1rem;opacity:.9}
.suggestions{display:flex;gap:.55rem;flex-wrap:wrap;justify-content:center;margin-top:1.2rem}
.suggestions button{background:rgba(212,175,55,.08);border:1px solid rgba(212,175,55,.4);
 color:var(--gold2);padding:.45rem 1rem;border-radius:999px;cursor:pointer;
 font-family:var(--sans);font-weight:600;transition:all .15s}
.suggestions button:hover{background:rgba(212,175,55,.18)}
/* ---- responsive ---- */
@media(max-width:920px){
 .sidebar{position:sticky;inset:0 0 auto 0;width:auto;flex-direction:row;
  align-items:center;flex-wrap:wrap;padding:.8rem 1rem;gap:.3rem}
 .brand{border:none;margin:0;padding:0 .6rem 0 0}
 .brand .crest-svg{width:36px;height:36px}.brand-sub{display:none}
 .nav-section{display:none}
 .navlink{padding:.5rem .65rem;font-size:.88rem}.navlink .ico{display:none}
 .sidebar-foot{margin:0 0 0 auto;border:none;padding:0;display:flex;
  align-items:center;gap:.8rem}
 .who{padding:0}.who .muted{display:none}
 .has-sidebar .main-wrap{margin-left:0}
 main{padding:1.6rem 1.1rem 2.4rem}
 .hero{grid-template-columns:1fr}
 .hero-left{padding:2.6rem 1.5rem .5rem}
 .hero-left .crest-svg{width:84px;height:84px}
 .chat-shell{height:calc(100vh - 320px)}
}
"""

INTRO_JS = """
(function(){
  var intro=document.getElementById('intro');
  if(!intro)return;
  function done(){intro.classList.add('done');
    setTimeout(function(){intro.remove();},700);
    var f=document.querySelector('.login-card input[autofocus]');
    if(f)f.focus();}
  if(window.matchMedia('(prefers-reduced-motion: reduce)').matches){done();return;}
  var timer=setTimeout(done,3900);
  var skip=document.getElementById('intro-skip');
  if(skip)skip.addEventListener('click',function(){clearTimeout(timer);done();});
  intro.addEventListener('click',function(e){
    if(e.target===intro){clearTimeout(timer);done();}});
})();
"""

CHAT_JS = """
(function(){
  var form=document.getElementById('chat-form');
  var log=document.getElementById('chat-log');
  var input=document.getElementById('chat-input');
  if(!form||!log||!input)return;
  function scroll(){log.scrollTop=log.scrollHeight;}
  function bubble(role,meta,metaClass,text){
    var empty=log.querySelector('.chat-empty');
    if(empty)empty.remove();
    var div=document.createElement('div');
    div.className='msg '+role;
    if(meta){var m=document.createElement('span');
      m.className='msg-meta '+(metaClass||'');m.textContent=meta;div.appendChild(m);}
    div.appendChild(document.createTextNode(text));
    log.appendChild(div);scroll();return div;}
  scroll();
  document.querySelectorAll('[data-suggestion]').forEach(function(b){
    b.addEventListener('click',function(){
      input.value=b.getAttribute('data-suggestion');
      form.dispatchEvent(new Event('submit',{cancelable:true}));});});
  input.addEventListener('keydown',function(e){
    if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();
      form.dispatchEvent(new Event('submit',{cancelable:true}));}});
  form.addEventListener('submit',function(e){
    e.preventDefault();
    var text=input.value.trim();if(!text)return;
    bubble('user','Vous','',text);
    input.value='';input.disabled=true;
    var typing=bubble('assistant','Ordinateur Impérial 7874','','7874 réfléchit…');
    typing.classList.add('typing');
    var body=new URLSearchParams();
    body.set('csrf',form.querySelector('input[name=csrf]').value);
    body.set('message',text);
    fetch('/chat/message',{method:'POST',
      headers:{'Content-Type':'application/x-www-form-urlencoded'},
      body:body.toString()})
    .then(function(r){return r.json().then(function(d){
      return {ok:r.ok,data:d};});})
    .then(function(res){
      typing.remove();
      if(!res.ok){bubble('assistant','7874','src-systeme',
        res.data.error||'Requête refusée.');return;}
      var meta=res.data.source==='ollama'
        ? '7874 · modèle local '+res.data.model
        : '7874 · réponse système (sans IA)';
      bubble('assistant',meta,'src-'+res.data.source,res.data.reply);})
    .catch(function(){typing.remove();
      bubble('assistant','7874','src-systeme',
        'Liaison interrompue avec IMPERIUM OS. Rechargez la page.');})
    .finally(function(){input.disabled=false;input.focus();});
  });
})();
"""


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _alert(message: str, kind: str = "err") -> str:
    return f'<div class="alert {kind}">{esc(message)}</div>' if message else ""


def _head(title: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="IMPERIUM OS — environnement informatique impérial, Ordinateur Impérial 7874.">
<title>{esc(title)} — IMPERIUM OS</title>
<link rel="icon" href="{FAVICON}"><style>{CSS}</style></head>"""


def layout(title: str, body: str, user=None, csrf: str = "",
           active: str = "") -> str:
    sidebar = ""
    if user is not None:
        def link(path, icon, label, permission=None):
            if permission and not user.can(permission):
                return ""
            cls = "navlink active" if active == path else "navlink"
            return f'<a class="{cls}" href="{path}">{_icon(icon)}{label}</a>'

        sidebar = f"""
        <aside class="sidebar">
          <div class="brand">{CREST_SVG}
            <div><div class="brand-name">IMPERIUM <span class="gold">OS</span></div>
            <div class="brand-sub">ORDINATEUR 7874</div></div>
          </div>
          {link('/dashboard', 'dashboard', 'Tableau de bord', 'dashboard.view')}
          {link('/chat', 'chat', 'Parler à 7874', 'chat.view')}
          <div class="nav-section">Empire</div>
          {link('/departments', 'departments', 'Départements', 'departments.view')}
          {link('/decisions', 'decisions', 'Décisions', 'decisions.view')}
          {link('/archives', 'archives', 'Archives', 'archives.view')}
          {link('/personnel', 'personnel', 'Personnel', 'personnel.view')}
          {link('/search', 'search', 'Recherche', 'search.view')}
          <div class="nav-section">Système</div>
          {link('/users', 'users', 'Comptes', 'users.view')}
          {link('/audit', 'audit', "Journal d'audit", 'audit.view')}
          {link('/system', 'system', 'NOVA CORE', 'system.view')}
          {link('/settings', 'settings', 'Paramètres', 'settings.manage')}
          {link('/account', 'account', 'Mon compte', 'account.view')}
          <div class="sidebar-foot">
            <div class="who"><b>{esc(user.display_name)}</b>
              <span class="muted">{esc(user.username)}</span><br>
              <span class="role">{esc(user.role)}</span></div>
            <form method="post" action="/logout">
              <input type="hidden" name="csrf" value="{esc(csrf)}">
              <button class="btn ghost small" type="submit">{_icon('logout')}Déconnexion</button>
            </form>
          </div>
        </aside>"""
    body_class = ' class="has-sidebar"' if user is not None else ""
    return f"""{_head(title)}
<body{body_class}>{sidebar}<div class="main-wrap"><main>{body}</main>
<footer>IMPERIUM OS v{esc(__version__)} · <span class="gold">« Vie, peuple ensemble »</span> ·
Comprendre. Analyser. Organiser. Exécuter. Vérifier. Archiver.</footer>
</div></body></html>"""


def intro_overlay(setup: bool = False) -> str:
    lines = [
        ("Ordinateur Impérial 7874 — démarrage des systèmes…", "", "0.55s"),
        ("IMPERIAL IDENTITY ............ <span class='ok'>EN LIGNE</span>", "", "1.15s"),
        ("NOVA CORE .................... <span class='ok'>EN LIGNE</span>", "", "1.7s"),
        ("Archives impériales .......... <span class='ok'>VÉRIFIÉES</span>", "", "2.25s"),
        ("Autorité impériale reconnue." if not setup
         else "En attente de fondation de l'Empire.", "ok", "2.8s"),
    ]
    lines_html = "".join(
        f'<div style="animation-delay:{delay}">{text}</div>'
        for text, _cls, delay in lines)
    return f"""
    <div id="intro" aria-hidden="true">
      {CREST_SVG}
      <div>
        <div class="intro-title">IMPERIUM <span class="gold">OS</span></div>
        <div class="intro-sub">Vie, peuple ensemble</div>
      </div>
      <div class="intro-lines">{lines_html}</div>
      <div class="intro-bar"><i></i></div>
      <button id="intro-skip" type="button">Passer ▸</button>
    </div>
    <script>{INTRO_JS}</script>"""


def auth_page(title: str, heading: str, intro: str, action: str,
              csrf: str, error: str = "", setup: bool = False,
              intro_enabled: bool = True) -> str:
    display_field = """
      <label for="display_name">Nom affiché</label>
      <input id="display_name" name="display_name" autocomplete="name"
             placeholder="Sa Majesté Impériale">""" if setup else ""
    confirm_field = """
      <label for="password2">Confirmez le mot de passe</label>
      <input id="password2" name="password2" type="password"
             autocomplete="new-password" required>""" if setup else ""
    autocomplete = "new-password" if setup else "current-password"
    overlay = intro_overlay(setup=setup) if intro_enabled else ""
    body = f"""
    {overlay}
    <section class="hero">
      <div class="hero-left">
        {CREST_SVG}
        <div class="kicker">Ordinateur Impérial 7874 · Accès restreint</div>
        <h1>IMPERIUM <span class="gold">OS</span></h1>
        <p>L'environnement informatique de l'Empire : identité, départements,
        décisions, archives, personnel — et 7874 à votre écoute. Chaque accès
        est journalisé. Chaque décision laisse une trace.</p>
        <p class="devise">« Vie, peuple ensemble »</p>
        <div class="hero-stats">
          <div><b>150<sup>e</sup></b><span>Règne</span></div>
          <div><b>6</b><span>Départements</span></div>
          <div><b>12</b><span>Catégories d'archives</span></div>
          <div><b>7874</b><span>Ordinateur central</span></div>
        </div>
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
    return f"""{_head(title)}
<body><main style="max-width:none;padding:0">{body}</main></body></html>"""


def error_page(heading: str, message: str) -> str:
    return f"""
    <div class="empty" style="margin-top:3rem">{CREST_SVG}
      <h1>{heading}</h1>
      <p class="sub" style="margin:1rem auto">{esc(message)}</p>
      <p><a class="btn" href="/dashboard">Retour au tableau de bord</a></p>
    </div>"""


def _status_badge(status: str) -> str:
    kind = {"VALIDÉ": "on", "Actif": "on", "ARCHIVÉ": "muted-b",
            "Archivé": "muted-b", "Suspendu": "off", "À VÉRIFIER": "warn",
            "EN COURS": "info", "PROPOSÉ": "violet", "À retrouver": "warn",
            "En organisation": "info"}.get(status, "muted-b")
    return f'<span class="badge {kind}">{esc(status)}</span>'


def _events_table(events, with_ip: bool = False) -> str:
    rows = ""
    for e in events:
        ip_cell = f"<td>{esc(e['ip'] or '—')}</td>" if with_ip else ""
        rows += (f"<tr><td>{esc(e['created_at'])}</td>"
                 f"<td><code>{esc(e['event'])}</code></td>"
                 f"<td>{esc(e['actor_username'] or '—')}</td>"
                 f"<td>{esc(e['details'])}</td>{ip_cell}</tr>")
    cols = 5 if with_ip else 4
    rows = rows or (f'<tr><td colspan="{cols}">Aucun événement pour le '
                    f'moment. Les archives attendent.</td></tr>')
    ip_head = "<th>IP</th>" if with_ip else ""
    return (f'<div class="table-wrap"><table><thead><tr><th>Date (UTC)</th>'
            f'<th>Événement</th><th>Acteur</th><th>Détail</th>{ip_head}</tr>'
            f'</thead><tbody>{rows}</tbody></table></div>')


def _gauge(part: int, total: int) -> str:
    pct = round(100 * part / total) if total else 0
    return f'<div class="gauge"><i style="width:{pct}%"></i></div>'


def dashboard(user, stats: dict, module_stats: dict, departments, events) -> str:
    chancellor = module_stats.get("grand_chancelier")
    chancellor_text = (esc(chancellor) if chancellor
                       else "Poste vacant — aucune nomination à ce jour")
    dept_rows = "".join(
        f"<tr><td>{esc(d['position'])}</td><td><b>{esc(d['name'])}</b></td>"
        f"<td>{esc(d['director'] or '—')}</td><td>{_status_badge(d['status'])}</td>"
        f"<td>{esc(d['effectif'])}</td></tr>" for d in departments)
    found = module_stats['departements'] - module_stats['departements_a_retrouver']
    address = "Votre Majesté" if user.role == "EMPEREUR" else esc(user.display_name)
    return f"""
    <div class="kicker">Ordinateur Impérial 7874 · Rapport d'état</div>
    <h1>Tableau de bord <span class="gold">impérial</span></h1>
    <p class="sub">Bienvenue, {address}. L'Empire est en ordre,
    les archives veillent. Tout est en ordre.</p>
    <div class="grid">
      <div class="card hoverable"><h3>Départements</h3>
        <div class="big">{module_stats['departements']}</div>
        {_gauge(found, module_stats['departements'])}
        <p class="sub">{found} nom(s) retrouvé(s) ·
        {module_stats['departements_a_retrouver']} à retrouver</p></div>
      <div class="card hoverable"><h3>Décisions impériales</h3>
        <div class="big">{module_stats['decisions']}</div>
        {_gauge(module_stats['decisions_validees'], module_stats['decisions'])}
        <p class="sub">{module_stats['decisions_validees']} validée(s) ·
        {module_stats['decisions_a_verifier']} à vérifier</p></div>
      <div class="card hoverable"><h3>Archives documentaires</h3>
        <div class="big">{module_stats['documents']}</div>
        <p class="sub">Documents au registre, 12 catégories</p></div>
      <div class="card hoverable"><h3>Personnel actif</h3>
        <div class="big">{module_stats['personnel_actif']}</div>
        <p class="sub">Grand Chancelier : {chancellor_text}</p></div>
      <div class="card hoverable"><h3>Comptes impériaux</h3>
        <div class="big">{stats['utilisateurs']}</div>
        <p class="sub">{stats['utilisateurs_actifs']} actif(s) ·
        {stats['sessions_actives']} session(s) ouverte(s)</p></div>
      <div class="card hoverable"><h3>Parler à 7874</h3>
        <p class="sub" style="margin-top:.6rem">L'Ordinateur Impérial vous
        répond depuis IMPERIUM OS, via le modèle local de NOVA OS quand la
        liaison est établie.</p>
        <p><a class="btn" href="/chat">{_icon('chat')}Ouvrir la conversation</a></p></div>
    </div>
    <h2 class="section">État des départements</h2>
    <div class="table-wrap"><table><thead><tr><th>#</th><th>Département</th>
    <th>Directeur</th><th>Statut</th><th>Effectif actif</th></tr></thead>
    <tbody>{dept_rows}</tbody></table></div>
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
            flags.append('<span class="badge info">2FA</span>')
        if u.must_change_password:
            flags.append('<span class="badge warn">Mot de passe temporaire</span>')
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
                f'<form method="post" action="/users/{u.id}/reset-password" class="actions">'
                f'<input type="hidden" name="csrf" value="{esc(csrf)}">'
                f'<input name="temporary_password" type="password" required '
                f'placeholder="Mot de passe temporaire (10+)" '
                f'autocomplete="new-password" style="width:210px">'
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
            <p style="margin-top:1.2rem"><button class="btn" type="submit">Créer le compte</button></p>
          </form>
        </div>"""
    return f"""
    <div class="kicker">Imperial Identity</div>
    <h1>Comptes <span class="gold">impériaux</span></h1>
    <p class="sub">Rôles et permissions minimales, révocation immédiate,
    réinitialisation par l'EMPEREUR, double authentification TOTP.</p>
    {_alert(error)}{_alert(notice, 'ok')}
    <div class="table-wrap"><table><thead><tr><th>Identifiant</th><th>Nom</th>
    <th>Rôle</th><th>État</th><th>Dernière connexion (UTC)</th><th>Actions</th>
    </tr></thead><tbody>{''.join(rows)}</tbody></table></div>
    {create_form}"""


def audit_page(events) -> str:
    return f"""
    <div class="kicker">Traçabilité</div>
    <h1>Journal <span class="gold">d'audit</span></h1>
    <p class="sub">Connexions, comptes, chaque écriture des modules et chaque
    échange avec 7874 (sans le contenu des messages) — rien n'échappe aux
    archives.</p>
    {_events_table(events, with_ip=True)}"""


def system_page(stats: dict, module_stats: dict, events, version: str,
                db_path: str, db_size: int, schema_version: int,
                csrf: str, can_backup: bool, liaison: dict | None = None) -> str:
    size_kb = f"{db_size / 1024:.1f} Ko" if db_size else "—"
    backup = ""
    if can_backup:
        backup = f"""
    <h2 class="section">Sauvegarde</h2>
    <div class="card">
      <p class="sub">Export cohérent de la base SQLite complète (comptes,
      départements, décisions, archives, personnel, audit, conversations).
      L'export est journalisé. Restauration : arrêtez IMPERIUM OS, remplacez
      le fichier de base par la sauvegarde, relancez.</p>
      <form method="post" action="/system/backup">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <button class="btn" type="submit">Télécharger la sauvegarde</button>
      </form>
    </div>"""
    if liaison and liaison.get("reachable"):
        liaison_state = ('<span class="badge on">Liaison établie</span> '
                         f"modèle « {esc(liaison['model'])} »"
                         + ("" if liaison.get("model_present")
                            else ' <span class="badge warn">modèle absent d\'Ollama</span>'))
    elif liaison:
        liaison_state = ('<span class="badge off">Liaison indisponible</span> '
                         "Ollama ne répond pas : 7874 répond en mode système.")
    else:
        liaison_state = '<span class="badge muted-b">Non testée</span>'
    modules = [
        ("IMPERIAL IDENTITY", "Comptes, rôles, permissions, TOTP, révocation", "Actif", "on"),
        ("Ordinateur Impérial 7874", "Conversation intégrée, historique par compte", "Actif", "on"),
        ("Départements", f"{module_stats['departements']} emplacements, "
         f"{module_stats['departements_a_retrouver']} nom(s) à retrouver", "Actif", "on"),
        ("Décisions impériales", f"{module_stats['decisions']} au registre", "Actif", "on"),
        ("Archives documentaires", f"{module_stats['documents']} document(s)", "Actif", "on"),
        ("Personnel impérial", f"{module_stats['personnel_actif']} actif(s)", "Actif", "on"),
        ("NOVA CORE", "Supervision, événements, traçabilité", "Actif", "on"),
        ("NOVA OS (Ollama local)", liaison_state, "", ""),
    ]
    module_cards = "".join(
        f'<div class="card module hoverable"><div><b>{esc(name)}</b>'
        f'<p class="sub" style="margin:.3rem 0 0">{desc if name.startswith("NOVA OS") else esc(desc)}</p></div>'
        + (f'<span class="badge {cls}">{esc(state)}</span>' if state else "")
        + '</div>'
        for name, desc, state, cls in modules)
    return f"""
    <div class="kicker">Supervision</div>
    <h1>NOVA <span class="gold">CORE</span></h1>
    <p class="sub">État de l'Empire : modules, sessions, base locale, liaison
    avec NOVA OS, événements.</p>
    <div class="grid">
      <div class="card"><h3>État</h3><div class="big">EN LIGNE</div>
        <p class="sub">IMPERIUM OS v{esc(version)} · schéma base v{esc(schema_version)}</p></div>
      <div class="card"><h3>Sessions actives</h3><div class="big">{stats['sessions_actives']}</div>
        <p class="sub">{stats['utilisateurs_actifs']} compte(s) actif(s)</p></div>
      <div class="card"><h3>Base locale</h3>
        <p style="margin-top:.7rem;word-break:break-all">{esc(db_path)}</p>
        <p class="sub">SQLite — {esc(size_kb)} · stockage local prioritaire</p></div>
      <div class="card"><h3>Événements d'audit</h3><div class="big">{stats['evenements_audit']}</div>
        <p class="sub">Traces conservées</p></div>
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
            <p style="margin-top:1.2rem"><button class="btn danger" type="submit">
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
            <p style="margin-top:1.2rem"><button class="btn" type="submit">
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
    intro_checked = " checked" if user.intro_enabled else ""
    intro_html = f"""
    <div class="card" style="margin-top:1.6rem">
      <h2>Intro cinématique</h2>
      <p class="sub">La séquence d'ouverture impériale à l'écran de connexion
      (blason, systèmes, autorité reconnue). Désactivable ici ; le bouton
      « Passer » reste toujours disponible, et le réglage
      <i>prefers-reduced-motion</i> de votre appareil est respecté.</p>
      <form method="post" action="/account/intro">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label class="switch">
          <input type="checkbox" name="intro_enabled" value="1"{intro_checked}>
          Afficher l'intro à la connexion
        </label>
        <p style="margin-top:1.2rem"><button class="btn" type="submit">
        Enregistrer la préférence</button></p>
      </form>
    </div>"""
    return f"""
    <div class="kicker">Imperial Identity</div>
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
        <p style="margin-top:1.2rem"><button class="btn" type="submit">
        Changer le mot de passe</button></p>
      </form>
    </div>
    {totp_html}
    {intro_html}"""


def totp_login_page(csrf: str, error: str = "") -> str:
    body = f"""
    <section class="hero">
      <div class="hero-left">
        {CREST_SVG}
        <div class="kicker">Ordinateur Impérial 7874 · Vérification</div>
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
    return f"""{_head('Vérification')}
<body><main style="max-width:none;padding:0">{body}</main></body></html>"""


def _options(values, current: str) -> str:
    return "".join(
        f'<option value="{esc(v)}"{" selected" if v == current else ""}>{esc(v)}</option>'
        for v in values)


def departments_page(user, departments, csrf: str, error: str = "",
                     notice: str = "", statuses=()) -> str:
    roman = ("I", "II", "III", "IV", "V", "VI")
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
        pos = d['position']
        label = roman[pos - 1] if 1 <= pos <= 6 else str(pos)
        cards.append(f"""
        <div class="card hoverable">
          <h3>Département {esc(label)} / VI</h3>
          <h2 style="margin:.45rem 0">{esc(d['name'])}</h2>
          <p class="sub">{_status_badge(d['status'])} · Directeur :
          {esc(d['director'] or 'non nommé')} · Effectif actif : {esc(d['effectif'])}</p>
          <p>{esc(d['description'])}</p>
          {form}
        </div>""")
    return f"""
    <div class="kicker">Gouvernement impérial</div>
    <h1>Départements <span class="gold">impériaux</span></h1>
    <p class="sub">Les six départements dirigés par le Grand Chancelier. Leurs
    noms et attributions historiques sont <b>à retrouver</b> dans les archives :
    seul l'EMPEREUR peut les renommer, rien n'est inventé.</p>
    {_alert(error)}{_alert(notice, 'ok')}
    <div class="grid">{''.join(cards)}</div>"""


def decisions_page(user, decisions, csrf: str, status_filter: str = "",
                   error: str = "", notice: str = "", statuses=()) -> str:
    if decisions:
        rows = "".join(
            f"<tr><td>{esc(d['decision_date'])}</td>"
            f"<td><a href=\"/decisions/{d['id']}\"><b>{esc(d['title'])}</b></a></td>"
            f"<td>{_status_badge(d['status'])}</td><td>{esc(d['author'] or '—')}</td></tr>"
            for d in decisions)
        table = (f'<div class="table-wrap"><table><thead><tr><th>Date</th>'
                 f'<th>Titre</th><th>Statut</th><th>Auteur</th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div>')
    else:
        table = (f'<div class="empty">{CREST_SVG}<p>Aucune décision au '
                 f'registre pour ce filtre. Les archives attendent la '
                 f'première.</p></div>')
    new_link = ('<p style="margin-bottom:1.2rem"><a class="btn" href="/decisions/new">'
                'Nouvelle décision</a></p>') if user.can("decisions.manage") else ""
    filters = " · ".join(
        [f'<a href="/decisions">Toutes</a>'] +
        [f'<a href="/decisions?status={esc(s)}">{esc(s)}</a>' for s in statuses])
    return f"""
    <div class="kicker">Registre officiel</div>
    <h1>Registre des <span class="gold">décisions</span></h1>
    <p class="sub">Décisions impériales et leur statut : VALIDÉ, EN COURS,
    PROPOSÉ, À VÉRIFIER, ARCHIVÉ.</p>
    {_alert(error)}{_alert(notice, 'ok')}{new_link}
    <p class="sub">{filters}</p>
    {table}"""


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
        <p style="margin-top:1.2rem"><button class="btn" type="submit">Enregistrer</button></p>
      </form>
    </div>{delete}"""


def decision_detail(user, decision, csrf: str) -> str:
    d = decision
    edit = (f'<p style="margin-bottom:1.2rem"><a class="btn" '
            f'href="/decisions/{d["id"]}/edit">Modifier</a></p>'
            ) if user.can("decisions.manage") else ""
    return f"""
    <div class="kicker">Décision impériale</div>
    <h1>{esc(d['title'])}</h1>
    <p class="sub"><a href="/decisions">← Registre des décisions</a> ·
    {esc(d['decision_date'])} · {_status_badge(d['status'])} ·
    Auteur : {esc(d['author'] or '—')} · Dernière modification par
    {esc(d['updated_by'])} le {esc(d['updated_at'])}</p>
    {edit}
    <pre class="doc">{esc(d['body'] or 'Aucun texte.')}</pre>"""


def archives_page(user, documents, csrf: str, category: str = "", query: str = "",
                  error: str = "", notice: str = "", categories=()) -> str:
    if documents:
        rows = "".join(
            f"<tr><td><a href=\"/archives/{d['id']}\"><b>{esc(d['title'])}</b></a></td>"
            f"<td>{esc(d['category'])}</td><td>{_status_badge(d['status'])}</td>"
            f"<td>{esc(d['updated_at'])}</td></tr>"
            for d in documents)
        table = (f'<div class="table-wrap"><table><thead><tr><th>Titre</th>'
                 f'<th>Catégorie</th><th>Statut</th><th>Modifié le (UTC)</th>'
                 f'</tr></thead><tbody>{rows}</tbody></table></div>')
    else:
        table = (f'<div class="empty">{CREST_SVG}<p>Aucun document ne '
                 f'correspond. Les archives sont patientes.</p></div>')
    new_link = ('<p style="margin-bottom:1.2rem"><a class="btn" href="/archives/new">'
                'Nouveau document</a></p>') if user.can("archives.manage") else ""
    cat_options = '<option value="">Toutes les catégories</option>' + "".join(
        f'<option value="{esc(c)}"{" selected" if c == category else ""}>{esc(c)}</option>'
        for c in categories)
    return f"""
    <div class="kicker">Mémoire de l'Empire</div>
    <h1>Archives <span class="gold">documentaires</span></h1>
    <p class="sub">Les 12 catégories des archives impériales. Les documents
    confidentiels (catégorie 11) sont réservés à l'EMPEREUR et aux administrateurs.</p>
    {_alert(error)}{_alert(notice, 'ok')}{new_link}
    <form method="get" action="/archives" class="searchbar" style="margin-bottom:1.2rem">
      <input name="q" value="{esc(query)}" placeholder="Recherche plein texte…">
      <select name="category">{cat_options}</select>
      <button class="btn" type="submit">Rechercher</button>
    </form>
    {table}"""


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
        <p style="margin-top:1.2rem"><button class="btn" type="submit">Enregistrer</button></p>
      </form>
    </div>{delete}"""


def document_detail(user, document, csrf: str) -> str:
    d = document
    edit = (f'<p style="margin-bottom:1.2rem"><a class="btn" '
            f'href="/archives/{d["id"]}/edit">Modifier</a></p>'
            ) if user.can("archives.manage") else ""
    return f"""
    <div class="kicker">Archive impériale</div>
    <h1>{esc(d['title'])}</h1>
    <p class="sub"><a href="/archives">← Archives</a> · {esc(d['category'])} ·
    {_status_badge(d['status'])} · Dernière modification par
    {esc(d['updated_by'])} le {esc(d['updated_at'])}</p>
    {edit}
    <pre class="doc">{esc(d['content'] or 'Document vide.')}</pre>"""


def personnel_page(user, people, chancellor, csrf: str, error: str = "",
                   notice: str = "") -> str:
    if people:
        rows = "".join(
            f"<tr><td><b>{esc(p['name'])}</b></td><td>{esc(p['rank'])}</td>"
            f"<td>{esc(p['function'] or '—')}</td>"
            f"<td>{esc(p['department_name'] or '—')}</td>"
            f"<td>{_status_badge(p['status'])}</td>"
            f"<td>{('<a href=/personnel/' + str(p['id']) + '/edit>Modifier</a>') if user.can('personnel.manage') else ''}</td></tr>"
            for p in people)
        table = (f'<div class="table-wrap"><table><thead><tr><th>Nom</th>'
                 f'<th>Rang</th><th>Fonction</th><th>Département</th>'
                 f'<th>Statut</th><th></th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div>')
    else:
        table = (f'<div class="empty">{CREST_SVG}<p>Aucune fiche personnel. '
                 f'L\'Empire attend ses serviteurs.</p></div>')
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
    <div class="kicker">Hiérarchie impériale</div>
    <h1>Personnel <span class="gold">impérial</span></h1>
    <p class="sub">Grand Chancelier, directeurs, vice-directeurs, préfets de
    service, commandants d'unité, agents impériaux.</p>
    {_alert(error)}{_alert(notice, 'ok')}{chancellor_html}{new_link}
    {table}"""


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
        <p style="margin-top:1.2rem"><button class="btn" type="submit">Enregistrer</button></p>
      </form>
    </div>{delete}"""


def search_page(query: str, results: dict) -> str:
    def section(title, rows_html, empty):
        return (f'<h2 class="section">{esc(title)}</h2>'
                + (f'<div class="table-wrap"><table><tbody>{rows_html}'
                   f'</tbody></table></div>' if rows_html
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
    <div class="kicker">Archives et registres</div>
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


# -- Ordinateur Impérial 7874 : chat et paramètres -----------------------------

def chat_page(user, csrf: str, history, liaison: dict,
              error: str = "", notice: str = "") -> str:
    if liaison.get("reachable") and liaison.get("model_present"):
        liaison_html = (f'<span class="dot on"></span>'
                        f'<span>Liaison NOVA OS établie · modèle local '
                        f'« {esc(liaison["model"])} »</span>')
    elif liaison.get("reachable"):
        liaison_html = (f'<span class="dot"></span>'
                        f'<span>Ollama répond, mais le modèle '
                        f'« {esc(liaison["model"])} » n\'y est pas installé — '
                        f'réponses système en attendant</span>')
    else:
        liaison_html = ('<span class="dot"></span>'
                        '<span>Liaison NOVA OS indisponible — réponses '
                        'système intégrées, sans IA</span>')
    if history:
        bubbles = []
        for m in history:
            if m["role"] == "user":
                bubbles.append(
                    f'<div class="msg user"><span class="msg-meta">Vous</span>'
                    f'{esc(m["content"])}</div>')
            else:
                meta = ("7874 · modèle local" if m["source"] == "ollama"
                        else "7874 · réponse système (sans IA)")
                bubbles.append(
                    f'<div class="msg assistant">'
                    f'<span class="msg-meta src-{esc(m["source"])}">{esc(meta)}</span>'
                    f'{esc(m["content"])}</div>')
        log_html = "".join(bubbles)
    else:
        address = "Votre Majesté" if user.role == "EMPEREUR" else esc(user.display_name)
        log_html = f"""
        <div class="chat-empty">{CREST_SVG}
          <h2>Ordinateur Impérial 7874 en ligne.</h2>
          <p style="margin-top:.6rem">À votre service, {address}. Posez votre
          question : état de l'Empire, départements, décisions, archives,
          personnel… Quand Ollama tourne sur cette machine, je vous réponds
          avec le modèle local de NOVA OS ; sinon, mes réponses système
          prennent le relais, et je vous le dis.</p>
          <div class="suggestions">
            <button type="button" data-suggestion="Quel est l'état du système ?">État du système</button>
            <button type="button" data-suggestion="Où en sont les départements ?">Départements</button>
            <button type="button" data-suggestion="Qui est le Grand Chancelier ?">Grand Chancelier</button>
            <button type="button" data-suggestion="Que peux-tu faire ?">Aide</button>
          </div>
        </div>"""
    clear = ""
    if history:
        clear = f"""
        <form method="post" action="/chat/clear">
          <input type="hidden" name="csrf" value="{esc(csrf)}">
          <button class="btn ghost small" type="submit">Effacer l'historique</button>
        </form>"""
    return f"""
    <div class="kicker">Intelligence centrale de l'Empire</div>
    <h1>Parler à <span class="gold">7874</span></h1>
    <p class="sub">Conversation en lecture seule : 7874 ne peut rien modifier
    depuis ici. Historique conservé sur votre compte, audit sans le contenu
    des messages.</p>
    {_alert(error)}{_alert(notice, 'ok')}
    <div class="chat-shell">
      <div class="chat-head">{CREST_SVG}
        <div><b>Ordinateur Impérial 7874</b><br>
        <span class="muted">Comprendre. Analyser. Organiser. Exécuter.
        Vérifier. Archiver.</span></div>
        <div class="liaison">{liaison_html}</div>
        {clear}
      </div>
      <div class="chat-log" id="chat-log">{log_html}</div>
      <form class="chat-form" id="chat-form" method="post" action="/chat">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <textarea id="chat-input" name="message" rows="2" maxlength="2000"
          placeholder="Votre message à 7874… (Entrée pour envoyer, Maj+Entrée pour un saut de ligne)"
          required></textarea>
        <button class="btn" type="submit">Envoyer</button>
      </form>
    </div>
    <script>{CHAT_JS}</script>"""


def settings_page(user, csrf: str, settings: dict, liaison: dict,
                  error: str = "", notice: str = "") -> str:
    if liaison.get("reachable"):
        models = liaison.get("models") or []
        models_html = (", ".join(esc(m) for m in models)
                       if models else "aucun modèle installé")
        present = liaison.get("model_present")
        state = ('<span class="badge on">Liaison établie</span> '
                 + ('Le modèle configuré est installé.' if present else
                    '<span class="badge warn">Modèle configuré absent</span> '
                    'choisissez un modèle installé ci-dessous.'))
        liaison_html = f"""
        <p>{state}</p>
        <p class="sub" style="margin-top:.6rem">Modèles présents dans Ollama :
        {models_html}</p>"""
    else:
        liaison_html = ('<p><span class="badge off">Liaison indisponible</span> '
                        'Ollama ne répond pas à cette adresse. Démarrez Ollama '
                        'sur cette machine, puis rechargez cette page. En '
                        'attendant, 7874 répond en mode système, sans IA.</p>')
    return f"""
    <div class="kicker">Réservé à l'EMPEREUR</div>
    <h1>Paramètres <span class="gold">impériaux</span></h1>
    <p class="sub">Liaison entre IMPERIUM OS et NOVA OS : le modèle local
    servi par Ollama sur cette machine. Aucune donnée ne part dans le cloud.</p>
    {_alert(error)}{_alert(notice, 'ok')}
    <div class="card" style="margin-bottom:1.6rem">
      <h2>État de la liaison</h2>
      <div style="margin-top:.8rem">{liaison_html}</div>
    </div>
    <div class="card">
      <h2>Configuration Ollama</h2>
      <form method="post" action="/settings">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>URL d'Ollama</label>
        <input name="ollama_url" value="{esc(settings['ollama_url'])}" required>
        <p class="sub" style="margin:.4rem 0 0">Par défaut
        http://127.0.0.1:11434 (cette machine uniquement).</p>
        <label>Modèle</label>
        <input name="ollama_model" value="{esc(settings['ollama_model'])}" required>
        <p class="sub" style="margin:.4rem 0 0">Le nom exact du modèle
        installé, tel qu'affiché par <code>ollama list</code>
        (par exemple qwen2.5 ou qwen2.5:7b).</p>
        <p style="margin-top:1.3rem"><button class="btn" type="submit">
        Enregistrer et tester la liaison</button></p>
      </form>
    </div>"""
