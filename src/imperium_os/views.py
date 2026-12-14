"""Vues HTML d'IMPERIUM OS : le socle graphique noir/or et les pages de base.

Comment lire ce module : chaque fonction publique fabrique du HTML et
le retourne en chaîne ; elle ne lit ni base ni réseau. layout() produit
la page complète (entête, navigation), les fonctions *_page produisent
le corps de page que web.py insère dans layout(). Les données viennent
des services (dictionnaires, objets utilisateur) déjà chargés par
l'appelant.

Règles de sécurité, valables dans tout le domaine vues :
- toute donnée dynamique passe par esc() avant d'entrer dans le HTML ;
- seuls les fragments déjà produits par le serveur (body, actions_html,
  SVG internes) sont insérés tels quels, et c'est dit dans la docstring
  de la fonction concernée ;
- aucun attribut de style inline, aucun script sans marqueur de nonce CSP
  __IMPERIUM_CSP_NONCE__ (remplacé par web.py au moment de servir) ;
- côté client, le JavaScript n'insère que du textContent.

CSS et JavaScript sont intégrés, aucune ressource externe (ni CDN, ni
police web, ni image distante) : icônes et blason en SVG inline,
favicon en data URI.
"""
from __future__ import annotations

import html
import re
from urllib.parse import quote, urlencode

from . import __version__
from .hardening80 import css_color80 as _css_color80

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
  <circle class="crest-ring" cx="60" cy="60" r="54" fill="none"
          stroke="currentColor" stroke-width="1.5" stroke-dasharray="4 6"/>
  <rect class="crest-diamond" x="30" y="30" width="60" height="60" fill="none"
        stroke="currentColor" stroke-width="3" transform="rotate(45 60 60)"/>
  <path class="crest-crown" d="M42 68 L46 50 L55 60 L60 46 L65 60 L74 50 L78 68 Z"
        fill="currentColor"/>
  <rect x="42" y="70" width="36" height="4" fill="currentColor"/>
  <circle class="crest-star" cx="60" cy="84" r="3.2" fill="currentColor"/>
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
    "control": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.7 2.6 4 5.7 4 9s-1.3 6.4-4 9c-2.7-2.6-4-5.7-4-9s1.3-6.4 4-9z"/>',
    "chronology": '<path d="M3 12h18"/><circle cx="6" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="18" cy="12" r="2"/><path d="M6 12V6M12 12v6M18 12V6"/>',
    "nomination": '<path d="M4 18h16M5 18l-1-9 5 4 3-7 3 7 5-4-1 9z"/>',
    "official": '<path d="M6 2h9l5 5v15H6z"/><path d="M14 2v6h6"/><circle cx="12" cy="15" r="3"/><path d="M10.5 17.5L9 21l3-1.5L15 21l-1.5-3.5"/>',
    "polls": '<path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/>',
    "vault": '<rect x="3" y="5" width="18" height="15" rx="2"/><circle cx="12" cy="12.5" r="3.5"/><path d="M12 9v-1M12 17.5v-1M8.5 12.5h-1M16.5 12.5h-1"/>',
    "notifications": '<path d="M18 9a6 6 0 1 0-12 0c0 6-2 7-2 7h16s-2-1-2-7"/><path d="M10 20a2.2 2.2 0 0 0 4 0"/>',
    "api": '<path d="M8 12h-4a4 4 0 1 1 4-4M16 12h4a4 4 0 1 0-4 4"/><circle cx="8" cy="12" r="2"/><circle cx="16" cy="12" r="2"/>',
    "overdrive": '<path d="M13 2L4 14h6l-1 8 9-12h-6l1-8z"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5M21 12H9"/>',
}
# _ICONS ne sert plus que de repli à _icon() (définie plus bas, après
# l'import du sprite V8) pour les noms absents du sprite.


CSS = """
:root{
--bg:#06070c;--bg2:#0b0d17;--panel:#101322;--panel2:#161a2e;--panel3:#1c2138;
--line:#2b3050;--line-soft:rgba(212,175,55,.16);
--gold:#d4af37;--gold2:#f3d97b;--gold3:#8a6d1f;
--text:#f0eddf;--muted:#a7adc4;--faint:#8b92ad;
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
.crest-svg{color:var(--gold)}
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
 background:linear-gradient(90deg,var(--gold),var(--gold2));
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

CSS50 = """
/* ---- V5 : accessibilité et modules ---- */
.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;
 clip:rect(0 0 0 0);white-space:nowrap}
:focus-visible{outline:3px solid var(--gold2);outline-offset:2px;border-radius:6px}
.skip-link{position:absolute;left:-9999px;top:0;background:var(--gold);
 color:#171106;padding:.6rem 1rem;z-index:100;font-weight:800}
.skip-link:focus{left:0}
.progress{height:10px;border-radius:99px;background:rgba(255,255,255,.08);
 overflow:hidden;margin:.6rem 0}
.progress>span{display:block;height:100%;border-radius:99px;
 background:linear-gradient(90deg,var(--gold3),var(--gold2));
 transition:width .4s ease}
.checklist{list-style:none;margin:.8rem 0;display:grid;gap:.45rem}
.checklist li{display:flex;align-items:center;gap:.6rem}
.inline{display:inline}.inline-form{display:flex;gap:.6rem;flex-wrap:wrap;
 align-items:end;margin-top:.8rem}
.link-card{display:block;color:inherit}
.link-card:hover{border-color:var(--gold3);text-decoration:none}
.stats-grid{grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
table.calendar td{vertical-align:top;min-width:110px;height:92px}
.cal-day{font-weight:800;color:var(--gold2);margin-bottom:.3rem}
.cal-item{font-size:.8rem;margin:.25rem 0;word-break:break-word}
.spark{display:flex;align-items:flex-end;gap:3px;height:90px}
.spark-bar{flex:1;background:linear-gradient(180deg,var(--gold2),var(--gold3));
 border-radius:3px 3px 0 0;min-height:4px}
.focus-card{text-align:center}
.focus-clock{font-family:var(--serif);font-size:4.2rem;color:var(--gold2);
 letter-spacing:.08em;margin:1rem 0}
.wall{text-align:center}
.wall-clock{font-family:var(--serif);font-size:clamp(3rem,12vw,7rem);
 color:var(--gold2);letter-spacing:.06em;line-height:1.1}
.wall-date{color:var(--muted);font-size:1.2rem;text-transform:capitalize;
 margin-bottom:2rem}
.badge.err-b{background:rgba(255,93,108,.18);color:#ffb3ba;
 border:1px solid rgba(255,93,108,.5)}
@media(max-width:920px){
 table.calendar td{min-width:86px;height:auto}
 .focus-clock{font-size:3rem}
 main{overflow-x:hidden}
}
/* V5 accessibilité / responsive / impression */
.table-wrap{overflow-x:auto;-webkit-overflow-scrolling:touch}
img,svg,canvas,video{max-width:100%;height:auto}
input,select,textarea,button{font:inherit}
button,.btn{min-height:40px}
@media(max-width:640px){
 .grid{grid-template-columns:1fr}
 .form-grid{grid-template-columns:1fr}
 h1{font-size:1.7rem}
 .chat-form{flex-direction:column}
 .chat-form .btn{align-self:stretch}
 table{font-size:.88rem}
}
@media(prefers-reduced-motion:reduce){
 *,*::before,*::after{animation-duration:.001s!important;
  animation-iteration-count:1!important;transition-duration:.001s!important;
  scroll-behavior:auto!important}
}
@media print{
 .sidebar,.skip-link,.chat-form,form{display:none!important}
 body{background:#fff;color:#111}
 main{margin:0;padding:0}
 .card{border:1px solid #999;break-inside:avoid}
 a{color:#111;text-decoration:none}
}
/* Boucle 4 (audit interface) : navigation défilante, mobile, contrastes */
.sidebar{overflow-y:auto;scrollbar-width:thin;
 scrollbar-color:rgba(212,175,55,.4) transparent}
.sidebar nav{display:flex;flex-direction:column;gap:.4rem;min-height:100%}
button:disabled,.btn:disabled{opacity:.45;cursor:not-allowed}
.notif-badge{background:#c81e2b}
body.theme-clair{--danger:#b4232f;--ok:#0c6b45;--warn:#8a5a00;
 --info:#0b5cad;--violet:#5b3ea8;--faint:#6d6248}
body.theme-clair .alert.err{background:rgba(180,35,47,.1);color:#8f1d27;
 border-color:rgba(180,35,47,.45)}
body.theme-clair .alert.ok{background:rgba(12,107,69,.1);color:#0a5c3c;
 border-color:rgba(12,107,69,.45)}
body.theme-clair .msg.user{background:#efe3bd;color:#241d0e}
body.theme-clair .empty{background:rgba(255,253,244,.7)}
body.theme-clair .badge.on{background:rgba(12,107,69,.14);color:#0a5c3c}
body.theme-clair .badge.off{background:rgba(180,35,47,.12);color:#8f1d27}
body.theme-clair .badge.warn{background:rgba(138,90,0,.14);color:#7a4e00}
body.theme-clair .badge.info{background:rgba(11,92,173,.12);color:#0a4d8f}
body.theme-clair .throne{color:#f0eddf}
body.theme-clair .throne h1,body.theme-clair .throne .muted{color:#f0eddf}
@media(max-width:920px){
 .sidebar{overflow-x:auto;overflow-y:hidden;flex-wrap:nowrap;
  max-height:76px;scrollbar-width:none}
 .sidebar nav{flex-direction:row;align-items:center;min-height:0}
 .navlink{white-space:nowrap;min-height:44px}
 .sidebar-foot{flex:none}
 .brand{flex:none}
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
    var started=Date.now();
    var timer=setInterval(function(){
      var secs=Math.round((Date.now()-started)/1000);
      typing.lastChild.textContent='7874 réfléchit… '+secs+' s'
        +(secs>20?' (génération locale, parfois lente au premier '
          +'chargement du modèle — patience, Votre Majesté)':'');
    },1000);
    var body=new URLSearchParams();
    body.set('csrf',form.querySelector('input[name=csrf]').value);
    body.set('message',text);
    function finish(meta,metaClass,replyText){
      clearInterval(timer);typing.remove();
      bubble('assistant',meta,metaClass,replyText);
      if(window.__imperiumSpeak)window.__imperiumSpeak(replyText);
      input.disabled=false;input.focus();}
    function fail(msg){clearInterval(timer);typing.remove();
      bubble('assistant','7874','src-systeme',msg);
      input.disabled=false;input.focus();}
    // Flux V5 : la réponse s'écrit en direct (NDJSON chunked).
    fetch('/chat/stream',{method:'POST',
      headers:{'Content-Type':'application/x-www-form-urlencoded'},
      body:body.toString()})
    .then(function(r){
      if(!r.ok||!r.body||!r.body.getReader){
        return r.json().then(function(d){
          fail(d.error||'Requête refusée.');});}
      var reader=r.body.getReader();
      var decoder=new TextDecoder();
      var buffer='';var replyText='';var live=null;var doneEvent=null;
      function handle(ev){
        if(ev.type==='delta'){
          if(ev.replace)replyText=ev.text;else replyText+=ev.text;
          if(!live){clearInterval(timer);typing.remove();
            live=bubble('assistant','Ordinateur Impérial 7874','','');}
          live.lastChild.textContent=replyText;scroll();}
        else if(ev.type==='done'){doneEvent=ev;}}
      function pump(){
        return reader.read().then(function(chunk){
          if(chunk.done){
            if(buffer.trim()){try{handle(JSON.parse(buffer));}catch(e){}}
            if(doneEvent){
              var meta=doneEvent.source==='ollama'
                ? '7874 · modèle local '+doneEvent.model
                : '7874 · réponse système (sans IA)';
              if(live){live.querySelector('.msg-meta').textContent=meta;
                live.querySelector('.msg-meta').className=
                  'msg-meta src-'+doneEvent.source;
                live.lastChild.textContent=doneEvent.reply||replyText;
                clearInterval(timer);
                if(window.__imperiumSpeak)
                  window.__imperiumSpeak(doneEvent.reply||replyText);
                input.disabled=false;input.focus();}
              else finish(meta,'src-'+doneEvent.source,
                doneEvent.reply||replyText);}
            else fail('Flux interrompu. Rechargez la page.');
            return;}
          buffer+=decoder.decode(chunk.value,{stream:true});
          var lines=buffer.split('\\n');buffer=lines.pop();
          lines.forEach(function(line){
            if(line.trim()){try{handle(JSON.parse(line));}catch(e){}}});
          return pump();});}
      return pump();})
    .catch(function(){
      fail('Liaison interrompue avec IMPERIUM OS. Rechargez la page.');});
  });
})();
"""



A11Y_JS = """
(function(){
  // Filet de sécurité : les labels sont associés côté serveur
  // (associer_labels) ; ceci couvre les champs ajoutés en JS.
  var n=0;
  document.querySelectorAll('label:not([for])').forEach(function(label){
    if(label.querySelector('input,select,textarea'))return;
    var el=label.nextElementSibling;
    while(el&&!/INPUT|SELECT|TEXTAREA/.test(el.tagName))el=el.nextElementSibling;
    if(!el)return;
    if(!el.id)el.id='champ-'+(++n);
    label.setAttribute('for',el.id);});
  document.querySelectorAll('input[placeholder],textarea[placeholder]')
    .forEach(function(el){
      if(!el.getAttribute('aria-label')&&!el.id)
        el.setAttribute('aria-label',el.getAttribute('placeholder'));});
  // Toasts impériaux : window.imperiumToast(message, type) où type
  // vaut ok, err, warn ou info. Annoncés aux lecteurs d'écran,
  // fermables au clavier, disparition automatique après 6 s.
  var zoneToasts=document.getElementById('toasts');
  if(zoneToasts){zoneToasts.setAttribute('aria-live','polite');
    zoneToasts.setAttribute('aria-atomic','false');}
  window.imperiumToast=function(message,type){
    var zone=document.getElementById('toasts');
    if(!zone)return;
    var kind=['ok','err','warn','info'].indexOf(type)>=0?type:'info';
    var toast=document.createElement('div');
    toast.className='toast '+kind;
    toast.setAttribute('role',kind==='err'?'alert':'status');
    var texte=document.createElement('p');
    texte.textContent=message;
    var fermer=document.createElement('button');
    fermer.type='button';fermer.className='toast-close';
    fermer.setAttribute('aria-label','Fermer cette notification');
    fermer.textContent='✕';
    toast.appendChild(texte);toast.appendChild(fermer);
    zone.appendChild(toast);
    var minuteur=null;
    function retirer(){
      if(toast.contains(document.activeElement)){programmer();return;}
      toast.classList.add('sortie');
      setTimeout(function(){toast.remove();},220);}
    function programmer(){clearTimeout(minuteur);
      minuteur=setTimeout(retirer,8000);}
    fermer.addEventListener('click',function(){
      clearTimeout(minuteur);toast.remove();});
    toast.addEventListener('mouseenter',function(){
      clearTimeout(minuteur);});
    toast.addEventListener('mouseleave',programmer);
    toast.addEventListener('focusin',function(){
      clearTimeout(minuteur);});
    toast.addEventListener('focusout',programmer);
    programmer();};
  // Branchement pages : les confirmations serveur (alertes ok/info
  // sans lien ni bouton, ex. ?notice= après Post/Redirect/Get) et
  // les éléments [data-toast] deviennent des toasts ; l'alerte
  // d'origine est masquée (elle reste le repli sans JavaScript).
  // Erreurs et avertissements restent en ligne, persistants : un
  // message qui exige une correction ne doit pas s'évaporer.
  document.querySelectorAll('.alert.ok,.alert.info,[data-toast]')
    .forEach(function(el){
      if(el.querySelector('a,button,input,select,textarea'))return;
      var kind=el.getAttribute('data-toast')||
        (el.classList.contains('info')?'info':'ok');
      var texte=(el.textContent||'').trim();
      if(!texte)return;
      el.hidden=true;
      window.imperiumToast(texte,kind);});
  // Squelette de chargement branché sur la navigation réelle :
  // liens internes et soumissions de formulaires (après la modale
  // de confirmation, jamais si l'envoi est annulé ou intercepté,
  // ex. chat en flux). Affichage différé de 180 ms pour ne pas
  // clignoter sur les pages rapides ; pageshow (retour arrière /
  // bfcache) le masque. Animation coupée en mouvement réduit (CSS).
  var chargement=document.getElementById('chargement');
  var minuteurChargement=null;
  function montrerChargement(){
    if(!chargement||minuteurChargement)return;
    minuteurChargement=setTimeout(function(){
      minuteurChargement=null;
      chargement.hidden=false;
      var main=document.getElementById('contenu');
      if(main)main.setAttribute('aria-busy','true');},180);}
  function cacherChargement(){
    if(minuteurChargement){clearTimeout(minuteurChargement);
      minuteurChargement=null;}
    if(chargement)chargement.hidden=true;
    var main=document.getElementById('contenu');
    if(main)main.removeAttribute('aria-busy');}
  window.imperiumChargement=function(montrer){
    if(montrer)montrerChargement();else cacherChargement();};
  window.addEventListener('pageshow',cacherChargement);
  document.addEventListener('click',function(e){
    if(e.defaultPrevented||e.button!==0||e.metaKey||e.ctrlKey||
       e.shiftKey||e.altKey)return;
    var lien=e.target.closest?e.target.closest('a[href]'):null;
    if(!lien||lien.target==='_blank'||lien.hasAttribute('download')||
       lien.hasAttribute('data-no-chargement'))return;
    var href=lien.getAttribute('href')||'';
    if(!href||href.charAt(0)==='#')return;
    var url;
    try{url=new URL(lien.href,window.location.href);}
    catch(err){return;}
    if(url.origin!==window.location.origin)return;
    if(url.pathname===window.location.pathname&&
       url.search===window.location.search&&url.hash)return;
    montrerChargement();});
  document.querySelectorAll('form').forEach(function(form){
    form.addEventListener('submit',function(e){
      if(e.defaultPrevented||
         form.hasAttribute('data-no-chargement'))return;
      montrerChargement();});});
  // Modale de confirmation élégante (remplace confirm() natif) :
  // piège de focus, Échap annule, focus initial sur « Annuler »
  // (choix sûr), focus rendu au bouton d'origine après fermeture.
  var modal=document.getElementById('confirm-modal');
  var modalTexte=document.getElementById('confirm-texte');
  var btnOui=document.getElementById('confirm-oui');
  var btnNon=document.getElementById('confirm-non');
  var enAttente=null;
  function fermerModal(){
    if(!modal)return;
    modal.classList.remove('open');modal.hidden=true;
    document.querySelectorAll('.sidebar,.main-wrap').forEach(function(el){
      if('inert' in el)el.inert=false;});
    if(enAttente&&enAttente.bouton&&enAttente.bouton.focus)
      enAttente.bouton.focus();
    enAttente=null;}
  function ouvrirModal(form,bouton,label,message){
    enAttente={form:form,bouton:bouton};
    modalTexte.textContent=message||
      (label+' — confirmez-vous, Votre Majesté ? '
       +'Cette action sera journalisée.');
    btnOui.textContent=label||'Confirmer';
    modal.hidden=false;modal.classList.add('open');
    document.querySelectorAll('.sidebar,.main-wrap').forEach(function(el){
      if('inert' in el)el.inert=true;});
    setTimeout(function(){btnNon.focus();},30);}
  if(modal&&btnOui&&btnNon){
    btnNon.addEventListener('click',fermerModal);
    modal.addEventListener('click',function(e){
      if(e.target===modal)fermerModal();});
    btnOui.addEventListener('click',function(){
      if(!enAttente){fermerModal();return;}
      var form=enAttente.form,bouton=enAttente.bouton;
      form.dataset.confirme='1';
      enAttente=null;
      modal.classList.remove('open');modal.hidden=true;
      document.querySelectorAll('.sidebar,.main-wrap').forEach(
        function(el){if('inert' in el)el.inert=false;});
      if(form.requestSubmit){form.requestSubmit(bouton||undefined);}
      else{form.submit();}});
    document.addEventListener('keydown',function(e){
      if(!modal.classList.contains('open'))return;
      if(e.key==='Escape'){e.preventDefault();fermerModal();}
      else if(e.key==='Tab'){
        e.preventDefault();
        var cible=document.activeElement===btnOui?btnNon:btnOui;
        cible.focus();}});}
  // Anti-double-soumission + confirmation des actions destructrices.
  // Un formulaire peut aussi porter data-confirm="message…" pour
  // exiger la modale quel que soit le libellé du bouton.
  var destructeur=/^(Supprimer|Révoquer|Effacer|Détruire|Retirer|Purger|Vider)/;
  document.querySelectorAll('form[method="post"],form[method="POST"]')
    .forEach(function(form){
      form.addEventListener('submit',function(e){
        var btn=e.submitter||
          form.querySelector('button[type="submit"],button:not([type])');
        var label=btn?btn.textContent.trim():'';
        var message=form.getAttribute('data-confirm')||
          (btn?btn.getAttribute('data-confirm'):null);
        if((message||destructeur.test(label))&&!form.dataset.confirme){
          if(modal){e.preventDefault();
            ouvrirModal(form,btn,label,message);return;}
          // Repli sans modale dans le DOM : ne jamais soumettre
          // une action destructrice sans confirmation explicite.
          e.preventDefault();return;}
        if(form.dataset.envoi){e.preventDefault();return;}
        form.dataset.envoi='1';
        if(btn)btn.setAttribute('aria-busy','true');
        setTimeout(function(){
          form.querySelectorAll('button[type="submit"]').forEach(
            function(b){b.disabled=true;});},0);});});
})();
"""

# Modale de confirmation partagée + zone de toasts (layout uniquement).
CONFIRM_HTML = """
<div id="confirm-modal" role="alertdialog" aria-modal="true"
     aria-labelledby="confirm-titre" aria-describedby="confirm-texte" hidden>
  <div class="confirm-box">
    <div class="kicker">Confirmation impériale</div>
    <h2 id="confirm-titre">Votre Majesté, confirmez-vous ?</h2>
    <p id="confirm-texte"></p>
    <div class="confirm-actions">
      <button type="button" class="btn secondary" id="confirm-non">Annuler</button>
      <button type="button" class="btn danger-solid" id="confirm-oui">Confirmer</button>
    </div>
  </div>
</div>
<div id="toasts"></div>
<div id="chargement" hidden role="status" aria-live="polite"
     aria-label="Chargement en cours, Votre Majesté…">
  <div class="skeleton-card" aria-hidden="true">
    <div class="skeleton skeleton-title"></div>
    <div class="skeleton skeleton-line"></div>
    <div class="skeleton skeleton-line"></div>
    <div class="skeleton skeleton-line courte"></div>
  </div>
  <span class="sr-only">Chargement en cours, Votre Majesté…</span>
</div>"""

def esc(value) -> str:
    """Échappe une valeur pour l'insérer sans risque dans du HTML (texte ou attribut
    entre guillemets). None devient une chaîne vide. Retourne du texte échappé."""
    return html.escape("" if value is None else str(value), quote=True)

# -- V7.5 CSP : plus aucun attribut style dans les vues ---------------------
# Les anciennes déclarations inline sont des classes utilitaires u-*
# définies en fin de CSS60 (spécificité doublée .u-x.u-x pour approcher
# la priorité de l'ancien style inline, sans !important : l'impression
# et les couleurs forcées gardent la main). Les valeurs dynamiques
# bornées sont quantifiées en classes (pourcentages entiers 0-100,
# indentation par pas), jamais interpolées dans un attribut style.

def _pct_borne(value) -> int:
    """Pourcentage entier borné 0-100 ; valeur illisible = 0. Sert à quantifier les
    largeurs en classes CSS (CSP sans style inline)."""
    try:
        return max(0, min(100, round(float(value))))
    except (TypeError, ValueError):
        return 0


def pct_class(value) -> str:
    """Classe de largeur quantifiée : u-w-<0..100> (width en %)."""
    return f"u-w-{_pct_borne(value)}"


def h_pct_class(value) -> str:
    """Classe de hauteur quantifiée : u-h-<0..100> (height en %)."""
    return f"u-h-{_pct_borne(value)}"


def indent_class(rem) -> str:
    """Indentation quantifiée par pas de 1,5 rem, plafonnée à 15 rem."""
    try:
        pas = round(float(rem) / 1.5)
    except (TypeError, ValueError):
        pas = 0
    return f"u-indent-{max(0, min(10, pas))}"


# -- V8.0 graphique total « Obsidienne & or liquide » -----------------------
# Importé ici, après esc/pct_class : views80_design importe views.esc
# (cycle maîtrisé). Le layout sert CSS_ART + CSS80 dans le <style>
# principal (sélecteurs .art-*/.v80-* scopés, variables par thème
# body.theme-*), le sprite d'icônes et les motifs en tête de <body>,
# le blason décliné views80_art.crest et son favicon. Aucune
# ressource externe, aucun style inline (CSP à marqueur, D1).
from . import views80_art as _art80
from . import views80_design as _design80
from . import design100 as _design100

FAVICON = _art80.crest_favicon_data_uri()
CREST_SVG = _art80.crest("complet", 92, title="Blason impérial",
                         css_class="crest-svg")


def crest_svg() -> str:
    """Blason impérial frais à chaque appel.

    Pourquoi pas la constante ``CREST_SVG`` dans les pages : le SVG
    contient des identifiants de dégradés uniques (``crest-N-or``) ;
    réutiliser la même chaîne deux fois dans une page duplique ces
    ``id`` (HTML invalide, dégradés ambigus). La constante reste
    pour compatibilité (tests, usages isolés).
    """
    return _art80.crest("complet", 92, title="Blason impérial",
                        css_class="crest-svg")

# Icônes réellement utilisées par la navigation et les boutons du
# layout (sous-ensemble du sprite : pas les 75 à chaque page).
_NAV_ICONS80 = (
    "control", "chat", "globe", "chronology", "departments",
    "decisions", "archives", "personnel", "nomination", "official",
    "polls", "search", "notifications", "vault", "users", "audit",
    "system", "api", "overdrive", "settings", "account", "logout",
    "atelier", "trone", "statistiques", "delegations", "journal",
    "mural", "securite", "aide", "couronne",
)
_SPRITE80 = _art80.icon_sprite(_NAV_ICONS80) + _art80.pattern_defs()


def _icon(name: str) -> str:
    """Icône V8 (sprite views80_art) ; repli historique si inconnue."""
    try:
        return _art80.icon_use(name, css_class="ico art-ico")
    except (KeyError, ValueError):
        return (f'<svg class="ico" viewBox="0 0 24 24" fill="none" '
                f'stroke="currentColor" stroke-width="1.8" '
                f'stroke-linecap="round" stroke-linejoin="round" '
                f'aria-hidden="true">{_ICONS[name]}</svg>')


_THEME_DECL = re.compile(
    r"^(--[a-z0-9-]+):(#[0-9a-fA-F]{6}"
    r"|rgba\(\d{1,3},\d{1,3},\d{1,3},(?:0?\.\d+|1(?:\.0)?)\)"
    r"|var\(--[a-z0-9-]+\))$")
_THEME_SELECTOR = re.compile(r"^[a-z0-9 .#:_-]+$")


def theme_style_element(theme_css: str, selector: str = ":root body") -> str:
    """Variables d'un thème personnalisé dans un élément <style nonce="__IMPERIUM_CSP_NONCE__">.

    Remplace l'ancien attribut style du <body> (V7.5, CSP
    style-src-attr sans 'unsafe-inline') : web.py injecte le nonce CSP
    dans chaque <style nonce="__IMPERIUM_CSP_NONCE__"> servi (security.apply_csp_nonce). Seules les
    déclarations de variables CSS aux valeurs strictement validées
    (#rrggbb, rgba() numérique, var(--…)) sont conservées ; toute
    déclaration suspecte est abandonnée, jamais échappée puis servie.
    Sélecteur par défaut « :root body » : même spécificité que
    body.theme-* mais servi après la feuille principale, donc prioritaire.
    """
    if not theme_css or not _THEME_SELECTOR.match(selector or ""):
        return ""
    decls = []
    for part in str(theme_css).split(";"):
        part = part.strip()
        match = _THEME_DECL.match(part)
        # V8 : validation en valeur aussi (rgba(999,…) refusé).
        if match and (match.group(2).startswith("var(")
                      or _css_color80(match.group(2)) is not None):
            decls.append(part)
    if not decls:
        return ""
    return f"<style nonce='__IMPERIUM_CSP_NONCE__'>{selector}{{{';'.join(decls)}}}</style>"


# -- V5.5 « Sans relâche » : qualité, accessibilité, composants --------------

CSS55 = """
/* V5.5 : finitions — espacements, focus, dialogues, pagination, impression */
:root{--espace:.5rem;--espace-2:1rem;--espace-3:1.6rem;--rayon:14px}
h1{font-size:clamp(1.75rem,4vw,2.15rem);line-height:1.18;text-wrap:balance}
h2{line-height:1.3}.sub{line-height:1.65}
main>*{animation:rise .45s ease both}
.card{padding:1.4rem}.grid{gap:1.15rem}
a:focus-visible,button:focus-visible,input:focus-visible,
select:focus-visible,textarea:focus-visible,[tabindex]:focus-visible{
 outline:3px solid var(--gold2);outline-offset:2px}
input:focus,select:focus,textarea:focus{outline:2px solid var(--gold);
 outline-offset:1px}
kbd{font-family:var(--sans);font-size:.78em;border:1px solid var(--line);
 border-bottom-width:2px;border-radius:6px;padding:.08rem .42rem;
 background:rgba(127,127,127,.14);color:var(--text);white-space:nowrap}
.alert{display:flex;gap:.7rem;align-items:flex-start;line-height:1.55}
.alert .alert-ico{flex:none;width:20px;height:20px;margin-top:.12rem}
.alert .alert-conseil{display:block;margin-top:.3rem;opacity:.92}
.empty{padding:2.4rem 1.6rem}
.empty-svg{width:64px;height:64px;opacity:.85;margin-bottom:.8rem}
.empty p{max-width:52ch;margin:0 auto}
.empty .btn{margin-top:1.1rem}
tbody tr{transition:background .15s ease}
.btn{transition:filter .15s ease,transform .15s ease,background .15s ease}
.navlink{transition:background .15s ease,color .15s ease}
.palette-box{position:relative}
.palette-head{display:flex;align-items:center;gap:.6rem}
.palette-head input{flex:1}
.palette-close{flex:none;margin-right:.7rem;background:transparent;
 border:1px solid var(--line);color:var(--muted);border-radius:10px;
 width:40px;height:40px;cursor:pointer;font-size:1.05rem;line-height:1}
.palette-close:hover{color:var(--text);border-color:var(--gold)}
.palette-item[aria-selected="true"]{background:rgba(212,175,55,.16);
 box-shadow:inset 3px 0 0 var(--gold)}
.palette-hint{padding:.6rem 1.3rem;color:var(--faint);font-size:.8rem;
 border-top:1px solid var(--line-soft);display:flex;gap:1.1rem;flex-wrap:wrap}
#shortcuts{position:fixed;inset:0;z-index:95;background:rgba(3,4,8,.72);
 display:none;align-items:flex-start;justify-content:center;
 padding:10vh 1rem 1rem}
#shortcuts.open{display:flex}
.shortcuts-box{width:min(560px,100%);max-height:78vh;overflow-y:auto;
 background:linear-gradient(165deg,var(--panel2),var(--panel));
 border:1px solid rgba(212,175,55,.4);border-radius:20px;
 box-shadow:var(--shadow);padding:1.6rem 1.8rem;animation:rise .25s ease both}
.shortcuts-box h2{margin-bottom:.4rem}
.shortcuts-box table{min-width:0;background:transparent}
.shortcuts-box td{border-bottom:1px solid var(--line-soft);padding:.6rem .4rem}
.shortcuts-box td:first-child{white-space:nowrap;width:38%}
.pagination{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap;
 margin:1.3rem 0 .4rem}
.pagination a,.pagination span{padding:.5rem .85rem;border-radius:10px;
 border:1px solid var(--line);color:var(--muted);font-weight:700;
 min-height:42px;display:inline-flex;align-items:center}
.pagination a:hover{color:var(--gold2);border-color:var(--gold);
 text-decoration:none}
.pagination [aria-current="page"]{background:linear-gradient(90deg,
 var(--gold),var(--gold2));color:#171106;border-color:transparent}
.pagination .page-info{border:none;color:var(--faint);font-weight:600;
 margin-left:auto}
.pagination .disabled{opacity:.45}
@media(max-width:640px){
 #palette,#shortcuts{padding:4vh .6rem .6rem}
 .palette-results{max-height:60vh}
 .palette-item .ptype{min-width:70px}
 .pagination a,.pagination span{padding:.5rem .65rem}
 .pagination .page-info{margin-left:0;width:100%}
 .empty{padding:1.8rem 1rem}
 .card{padding:1.15rem}
 .searchbar select,.searchbar .btn{flex:1}
}
@media(prefers-reduced-motion:reduce){
 main>*,.palette-box,.shortcuts-box{animation:none!important}
}
@media print{
 .sidebar,footer,#palette,#shortcuts,.skip-link,.pagination,.btn,
 .no-print,form{display:none!important}
 .has-sidebar .main-wrap{margin:0}
 body{background:#fff!important;color:#111}
 main{max-width:none;padding:0}
 .card,.table-wrap,.empty{border:1px solid #999;box-shadow:none;
  break-inside:avoid;background:#fff}
 table{background:#fff;min-width:0}th{background:#eee;color:#111}
 th,td{border-bottom:1px solid #bbb}
 a{color:#111}.muted,.sub{color:#333}
 h1,h2{color:#111}
}
"""

CSS60 = """
/* ================================================================
   V6 — système de composants impérial (couche finale, prioritaire)
   Jetons d'espacement / typographie / rayons / ombres, composants
   cohérents (boutons, champs, badges, cartes, tableaux, alertes,
   toasts, modale de confirmation, squelettes), états complets
   (hover / focus-visible / active / disabled), responsive tactile,
   thèmes clair / sombre / OVERDRIVE / pourpre aux contrastes AA.
   Aucune ressource externe. Les alias sémantiques sont définis sur
   body{} pour suivre aussi le thème personnalisé injecté en style
   inline sur <body> par le Pont (variables --bg/--panel/--gold…). */
/* ---- jetons : échelles ---- */
:root{
--space-1:.25rem;--space-2:.5rem;--space-3:.75rem;--space-4:1rem;
--space-5:1.25rem;--space-6:1.5rem;--space-7:2rem;--space-8:2.75rem;
--text-xs:.74rem;--text-sm:.86rem;--text-base:1rem;--text-lg:1.13rem;
--text-xl:1.32rem;--text-2xl:clamp(1.75rem,4vw,2.15rem);
--leading-tight:1.22;--leading:1.58;--leading-loose:1.75;
--radius-sm:9px;--radius-md:13px;--radius-lg:18px;--radius-xl:24px;
--radius-pill:999px;--radius:var(--radius-lg);
--shadow-sm:0 4px 14px rgba(0,0,0,.32);
--shadow-md:0 14px 36px rgba(0,0,0,.42);
--shadow-lg:0 28px 70px rgba(0,0,0,.58);--shadow:var(--shadow-lg);
--cible:44px;--cible-petite:44px;
--duree:.16s;--duree-lente:.32s;
--mono:"Consolas","SF Mono","Liberation Mono",monospace}
/* ---- jetons sémantiques par thème (défaut : noir et or) ---- */
body{
--surface:var(--panel);--surface-2:var(--panel2);--surface-3:var(--panel3);
--accent:var(--gold);--accent-fort:var(--gold2);--on-accent:#171106;
--lien:var(--gold2);--lien-survol:#ffe9a3;
--champ-fond:#0a0c15;--champ-bord:#5a628c;--champ-bord-survol:#7c84ad;
--table-fond:rgba(13,15,26,.88);--table-entete:rgba(28,33,56,.92);
--table-zebre:rgba(255,255,255,.025);--table-survol:rgba(212,175,55,.07);
--voile:rgba(3,4,8,.74);--focus:var(--gold2);
--danger-fort:#c81e2b;--danger-fort-survol:#a81624;--on-danger:#ffffff;
--badge-ok-fond:#123528;--badge-ok-texte:#3ddc97;
--badge-err-fond:#3a1620;--badge-err-texte:#ff8a94;
--badge-warn-fond:#38270e;--badge-warn-texte:#ffb84d;
--badge-info-fond:#122f45;--badge-info-texte:#5db9ff;
--badge-violet-fond:#2a2145;--badge-violet-texte:#b79cff;
--badge-neutre-fond:#232842;--badge-neutre-texte:#c3c9dd;
--badge-or-fond:#38300f;--badge-or-texte:#f3d97b;
--alerte-err-fond:#2b1218;--alerte-err-texte:#ffb3ba;
--alerte-ok-fond:#0f2b20;--alerte-ok-texte:#a9f2d2;
--alerte-warn-fond:#2e2110;--alerte-warn-texte:#ffd9a0;
--alerte-info-fond:#102636;--alerte-info-texte:#b3ddff;
--squelette:rgba(167,173,196,.16);--squelette-reflet:rgba(240,237,223,.13)}
body.theme-pourpre{--champ-fond:#140a1f;--champ-bord:#7a5aa8;
--champ-bord-survol:#9a7cc4;--lien-survol:#f2e7ff;
--table-fond:rgba(20,10,32,.9);--table-entete:rgba(48,28,78,.92);
--table-survol:rgba(201,162,255,.09)}
body.theme-overdrive{--champ-fond:#140408;--champ-bord:#9c4453;
--champ-bord-survol:#c05a6a;--lien-survol:#ffd6da;
--table-fond:rgba(24,5,9,.9);--table-entete:rgba(56,14,24,.94);
--table-survol:rgba(255,70,85,.09);
--badge-err-fond:#451019;--badge-err-texte:#ffb3ba}
body.theme-clair{
--warn:#7a4e00;--faint:#665c42;
--on-accent:#fffdf4;--lien:#6d5513;--lien-survol:#4a3d0e;
--champ-fond:#fffef8;--champ-bord:#8a7c55;--champ-bord-survol:#6d6248;
--table-fond:rgba(255,253,244,.94);--table-entete:#f3ecd9;
--table-zebre:rgba(117,92,23,.05);--table-survol:rgba(117,92,23,.1);
--voile:rgba(46,38,16,.55);--focus:#6d5513;
--shadow-sm:0 4px 14px rgba(80,64,20,.14);
--shadow-md:0 14px 34px rgba(80,64,20,.17);
--shadow-lg:0 26px 60px rgba(80,64,20,.22);--shadow:var(--shadow-lg);
--badge-ok-fond:#dff2e6;--badge-ok-texte:#0a5c3c;
--badge-err-fond:#fbe3e5;--badge-err-texte:#8f1d27;
--badge-warn-fond:#f7ead0;--badge-warn-texte:#7a4e00;
--badge-info-fond:#ddebf8;--badge-info-texte:#0a4d8f;
--badge-violet-fond:#e9e2fb;--badge-violet-texte:#5b3ea8;
--badge-neutre-fond:#ece7d8;--badge-neutre-texte:#5c543e;
--badge-or-fond:#f3e5bd;--badge-or-texte:#6d5513;
--alerte-err-fond:#fbe3e5;--alerte-err-texte:#8f1d27;
--alerte-ok-fond:#dff2e6;--alerte-ok-texte:#0a5c3c;
--alerte-warn-fond:#f7ead0;--alerte-warn-texte:#7a4e00;
--alerte-info-fond:#ddebf8;--alerte-info-texte:#0a4d8f;
--squelette:rgba(92,84,62,.16);--squelette-reflet:rgba(255,253,244,.65)}
/* ---- base ---- */
html{overflow-x:clip}
body{font-size:var(--text-base);line-height:var(--leading);
 overflow-x:clip;-webkit-text-size-adjust:100%}
main{min-width:0}
h1{font-size:var(--text-2xl);line-height:var(--leading-tight)}
h2{font-size:var(--text-xl);line-height:1.3}
h3{line-height:1.35}
p,li,td,th{overflow-wrap:break-word}
code,kbd,.mono{font-family:var(--mono)}
a{color:var(--lien)}
a:hover{color:var(--lien-survol)}
a:active{color:var(--accent)}
::selection{background:var(--accent);color:var(--on-accent)}
:focus-visible{outline:3px solid var(--focus);outline-offset:2px}
.skip-link{background:var(--accent);color:var(--on-accent);
 border-radius:0 0 var(--radius-md) 0;min-height:var(--cible);
 align-items:center}
.skip-link:focus{left:0;display:inline-flex}
/* ---- boutons : primaire / secondaire / ghost / danger, tailles ---- */
.btn,.btn.primary,.btn-primary{min-height:var(--cible);
 padding:.72rem 1.4rem;border-radius:var(--radius-md);
 font-size:.97rem;line-height:1.25;text-align:center;
 background:linear-gradient(90deg,var(--gold),var(--gold2));
 color:var(--on-accent);border:1px solid transparent;
 box-shadow:var(--shadow-sm);cursor:pointer;
 transition:filter var(--duree),transform var(--duree),
 background var(--duree),border-color var(--duree),color var(--duree)}
.btn:hover,.btn.primary:hover{filter:brightness(1.08);
 transform:translateY(-1px);color:var(--on-accent);text-decoration:none}
.btn:active{transform:translateY(0);filter:brightness(.96)}
.btn.secondary,.btn-secondary{background:var(--surface-3);
 color:var(--text);border:1px solid var(--champ-bord);box-shadow:none}
.btn.secondary:hover,.btn-secondary:hover{filter:none;
 border-color:var(--accent);color:var(--text);
 background:var(--surface-2)}
.btn.ghost{background:transparent;color:var(--lien);
 border:1px solid var(--accent);box-shadow:none}
.btn.ghost:hover{background:var(--table-survol);color:var(--lien-survol);
 filter:none}
.btn.danger{background:transparent;color:var(--badge-err-texte);
 border:1px solid var(--danger);box-shadow:none;
 padding:.55rem 1rem;min-height:var(--cible-petite)}
.btn.danger:hover{background:var(--badge-err-fond);
 color:var(--badge-err-texte);filter:none}
.btn.danger-solid{background:var(--danger-fort);color:var(--on-danger);
 border:1px solid transparent;box-shadow:var(--shadow-sm)}
.btn.danger-solid:hover{background:var(--danger-fort-survol);
 color:var(--on-danger);filter:none}
.btn.small{min-height:var(--cible-petite);padding:.5rem 1rem;
 font-size:var(--text-sm)}
.btn.large,.btn-lg{min-height:52px;padding:.9rem 1.9rem;
 font-size:var(--text-lg);border-radius:var(--radius-lg)}
.btn.block{width:100%}
.btn:disabled,button:disabled,.btn[aria-disabled="true"]{
 opacity:.48;cursor:not-allowed;transform:none!important;
 filter:grayscale(.35);pointer-events:none}
.btn[aria-busy="true"]{cursor:progress;opacity:.85}
.btn[aria-busy="true"]::after{content:"";width:1em;height:1em;flex:none;
 border-radius:50%;border:2px solid currentColor;
 border-top-color:transparent;animation:tourne .8s linear infinite}
@keyframes tourne{to{transform:rotate(360deg)}}
/* ---- champs ---- */
label{font-size:var(--text-sm);margin:var(--space-4) 0 var(--space-2)}
input,select,textarea{background:var(--champ-fond);
 border:1px solid var(--champ-bord);color:var(--text);
 padding:.78rem .95rem;border-radius:var(--radius-md);
 font-size:1rem;line-height:1.4;min-height:var(--cible)}
textarea{min-height:calc(var(--cible) * 2)}
input:hover,select:hover,textarea:hover{border-color:var(--champ-bord-survol)}
input:focus,select:focus,textarea:focus{outline:3px solid var(--focus);
 outline-offset:1px;border-color:var(--accent);box-shadow:none}
input::placeholder,textarea::placeholder{color:var(--faint);opacity:1}
input:disabled,select:disabled,textarea:disabled{opacity:.55;
 cursor:not-allowed;background:var(--surface-2)}
input[readonly],textarea[readonly]{background:var(--surface-2);
 border-style:dashed}
input[aria-invalid="true"],select[aria-invalid="true"],
textarea[aria-invalid="true"]{border-color:var(--danger);
 box-shadow:0 0 0 2px var(--badge-err-fond)}
input[type="checkbox"],input[type="radio"]{width:22px;height:22px;
 min-height:0;flex:none;accent-color:var(--accent);cursor:pointer}
input[type="color"]{padding:.3rem;cursor:pointer}
input[type="file"]{padding:.55rem .8rem;cursor:pointer}
input[type="range"]{accent-color:var(--accent);padding:0;border:none;
 background:transparent}
.field{margin-bottom:var(--space-4)}
.field-hint{display:block;color:var(--muted);font-size:var(--text-sm);
 margin-top:var(--space-1);line-height:1.5}
.field-error{display:block;color:var(--badge-err-texte);
 font-size:var(--text-sm);font-weight:700;margin-top:var(--space-1)}
.form-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr));
 gap:var(--space-4)}
.switch{min-height:var(--cible);padding:var(--space-1) 0}
.switch input{transform:none}
/* ---- badges ---- */
.badge{font-size:var(--text-xs);padding:.22rem .68rem;
 border-radius:var(--radius-pill);line-height:1.45}
.badge.on,.badge.ok{background:var(--badge-ok-fond);
 color:var(--badge-ok-texte);border-color:var(--badge-ok-texte)}
.badge.off,.badge.err,.badge.err-b{background:var(--badge-err-fond);
 color:var(--badge-err-texte);border-color:var(--badge-err-texte)}
.badge.warn{background:var(--badge-warn-fond);
 color:var(--badge-warn-texte);border-color:var(--badge-warn-texte)}
.badge.info{background:var(--badge-info-fond);
 color:var(--badge-info-texte);border-color:var(--badge-info-texte)}
.badge.violet{background:var(--badge-violet-fond);
 color:var(--badge-violet-texte);border-color:var(--badge-violet-texte)}
.badge.muted-b,.badge.neutral{background:var(--badge-neutre-fond);
 color:var(--badge-neutre-texte);border-color:var(--badge-neutre-texte)}
.badge.gold{background:var(--badge-or-fond);color:var(--badge-or-texte);
 border-color:var(--badge-or-texte)}
.role{background:linear-gradient(90deg,var(--gold),var(--gold2));
 color:var(--on-accent)}
.notif-badge{background:var(--danger-fort);color:var(--on-danger)}
/* ---- cartes ---- */
.grid{grid-template-columns:repeat(auto-fit,minmax(min(235px,100%),1fr));
 gap:var(--space-5)}
.grid>*{min-width:0}
.card{border-radius:var(--radius-lg);padding:var(--space-6);
 box-shadow:var(--shadow-md);min-width:0;overflow-wrap:break-word}
.card.hoverable,.link-card{transition:transform var(--duree),
 border-color var(--duree),box-shadow var(--duree)}
.card.hoverable:hover,.link-card:hover{transform:translateY(-3px);
 border-color:var(--accent);box-shadow:var(--shadow-lg)}
.link-card:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
.card:focus-within{border-color:var(--accent)}
.empty{border-radius:var(--radius-lg);color:var(--muted)}
pre.doc{border-radius:var(--radius-lg);overflow-x:auto;
 line-height:var(--leading-loose)}
/* ---- tableaux : défilement, en-tête collant, zébrure ---- */
.table-wrap{overflow:auto;-webkit-overflow-scrolling:touch;
 max-height:min(78vh,900px);border-radius:var(--radius-lg);
 box-shadow:var(--shadow-md);overscroll-behavior:contain}
table{background:var(--table-fond)}
thead th{position:sticky;top:0;z-index:2;background:var(--table-entete);
 color:var(--muted);box-shadow:inset 0 -1px 0 var(--line)}
tbody tr:nth-child(even){background:var(--table-zebre)}
tbody tr:hover{background:var(--table-survol)}
tbody tr:focus-within{background:var(--table-survol)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
caption{caption-side:top;text-align:left;padding:var(--space-3) var(--space-4);
 color:var(--muted);font-weight:700}
/* ---- alertes ---- */
.alert{border-radius:var(--radius-md);padding:var(--space-4) var(--space-5);
 border-left-width:5px}
.alert.err{background:var(--alerte-err-fond);color:var(--alerte-err-texte);
 border-color:var(--danger)}
.alert.ok{background:var(--alerte-ok-fond);color:var(--alerte-ok-texte);
 border-color:var(--badge-ok-texte)}
.alert.warn{background:var(--alerte-warn-fond);color:var(--alerte-warn-texte);
 border-color:var(--badge-warn-texte)}
.alert.info{background:var(--alerte-info-fond);color:var(--alerte-info-texte);
 border-color:var(--badge-info-texte)}
/* ---- navigation ---- */
.navlink{min-height:var(--cible)}
.navlink:active{background:var(--table-survol)}
.navlink[aria-current="page"]{color:var(--lien);
 background:linear-gradient(90deg,var(--table-survol),transparent);
 border-color:var(--line-soft);box-shadow:inset 3px 0 0 var(--accent)}
.palette-open{min-height:var(--cible)}
.pagination a,.pagination span{min-height:var(--cible)}
.pagination [aria-current="page"]{color:var(--on-accent)}
/* ---- toasts ---- */
#toasts{position:fixed;right:var(--space-4);bottom:var(--space-4);
 z-index:120;display:flex;flex-direction:column;gap:var(--space-3);
 width:min(380px,calc(100vw - 2rem));pointer-events:none}
.toast{pointer-events:auto;display:flex;gap:var(--space-3);
 align-items:flex-start;background:linear-gradient(165deg,
 var(--surface-2),var(--surface));color:var(--text);
 border:1px solid var(--line);border-left:5px solid var(--accent);
 border-radius:var(--radius-md);box-shadow:var(--shadow-lg);
 padding:var(--space-4);line-height:1.5;
 animation:toast-in var(--duree-lente) ease both}
.toast.ok{border-left-color:var(--badge-ok-texte)}
.toast.err{border-left-color:var(--danger)}
.toast.warn{border-left-color:var(--badge-warn-texte)}
.toast.info{border-left-color:var(--badge-info-texte)}
.toast p{flex:1;min-width:0}
.toast-close{flex:none;width:var(--cible-petite);height:var(--cible-petite);
 border-radius:var(--radius-sm);border:1px solid var(--line);
 background:transparent;color:var(--muted);cursor:pointer;font-size:1rem}
.toast-close:hover{color:var(--text);border-color:var(--accent)}
.toast.sortie{opacity:0;transform:translateY(8px);
 transition:opacity var(--duree),transform var(--duree)}
@keyframes toast-in{from{opacity:0;transform:translateY(14px)}
 to{opacity:1;transform:none}}
/* ---- modale de confirmation (remplace confirm() natif) ---- */
#confirm-modal{position:fixed;inset:0;z-index:130;background:var(--voile);
 display:none;align-items:center;justify-content:center;
 padding:var(--space-4)}
#confirm-modal.open{display:flex}
.confirm-box{width:min(480px,100%);max-height:calc(100vh - 2rem);
 overflow-y:auto;background:linear-gradient(165deg,var(--surface-2),
 var(--surface));border:1px solid var(--accent);
 border-radius:var(--radius-xl);box-shadow:var(--shadow-lg);
 padding:var(--space-7);animation:rise var(--duree-lente) ease both}
.confirm-box h2{margin-bottom:var(--space-3)}
.confirm-box p{color:var(--muted);line-height:var(--leading-loose)}
.confirm-actions{display:flex;gap:var(--space-3);flex-wrap:wrap;
 justify-content:flex-end;margin-top:var(--space-6)}
.confirm-actions .btn{flex:1 1 160px}
/* ---- squelettes de chargement ---- */
.skeleton{position:relative;overflow:hidden;background:var(--squelette);
 border-radius:var(--radius-md);min-height:1rem}
.skeleton::after{content:"";position:absolute;inset:0;
 background:linear-gradient(100deg,transparent 30%,
 var(--squelette-reflet) 50%,transparent 70%);
 animation:squelette 1.5s ease-in-out infinite}
@keyframes squelette{from{transform:translateX(-100%)}
 to{transform:translateX(100%)}}
.skeleton-card{padding:var(--space-6);display:grid;gap:var(--space-3);
 border:1px solid var(--line);border-radius:var(--radius-lg);
 background:var(--surface)}
.skeleton-title{height:1.5rem;width:55%}
.skeleton-line{height:.95rem}
.skeleton-line.courte{width:68%}
.skeleton-avatar{width:52px;height:52px;border-radius:50%}
/* ---- divers composants existants harmonisés ---- */
.gauge,.progress,.poll-bar{background:var(--squelette)}
.chat-shell{border-radius:var(--radius-lg)}
.suggestions button{min-height:var(--cible-petite);color:var(--lien);
 border-color:var(--accent)}
.suggestions button:hover{color:var(--lien-survol)}
.suggestions button:active{transform:translateY(1px)}
#intro-skip{min-height:var(--cible)}
.palette-close{min-width:var(--cible);min-height:var(--cible)}
.actions{gap:var(--space-2)}
.searchbar{gap:var(--space-3)}
.searchbar input{min-width:min(200px,100%)}
::-webkit-scrollbar{width:11px;height:11px}
::-webkit-scrollbar-thumb{background:var(--champ-bord);
 border-radius:var(--radius-pill);border:2px solid transparent;
 background-clip:content-box}
::-webkit-scrollbar-track{background:transparent}
/* ---- responsive ---- */
@media(max-width:920px){
 .sidebar{max-height:none}
 .navlink{min-height:var(--cible);padding:.55rem .75rem}
 .sidebar-foot .btn{min-height:var(--cible-petite)}
 main{padding:1.5rem 1rem 2.4rem}
 .table-wrap{max-height:min(72vh,760px)}
}
@media(max-width:640px){
 :root{--cible:46px}
 h1{font-size:1.68rem}
 .grid,.stats-grid{grid-template-columns:1fr}
 .card{padding:var(--space-5)}
 .actions .btn{flex:1 1 auto}
 .searchbar{flex-direction:column;align-items:stretch}
 .searchbar select,.searchbar .btn{width:100%}
 .inline-form{flex-direction:column;align-items:stretch}
 .inline-form .btn{width:100%}
 table{min-width:520px}
 th,td{padding:.75rem .8rem}
 .confirm-box{padding:var(--space-6)}
 .confirm-actions{flex-direction:column-reverse}
 .confirm-actions .btn{width:100%}
 #toasts{right:.6rem;bottom:.6rem;width:calc(100vw - 1.2rem)}
 .hero-left{padding:2.2rem 1.2rem .5rem}
 .hero-right{padding:1.1rem}
 .login-card{padding:1.6rem 1.3rem;border-radius:var(--radius-xl)}
 .chat-form{flex-direction:column}
 .chat-form .btn{width:100%}
 .msg{max-width:94%}
 footer{padding:1.2rem .8rem}
}
/* ---- mouvement réduit, couleurs forcées, impression ---- */
@media(prefers-reduced-motion:reduce){
 *,*::before,*::after{animation-duration:.001s!important;
  animation-iteration-count:1!important;transition-duration:.001s!important;
  scroll-behavior:auto!important}
 .skeleton::after,.btn[aria-busy="true"]::after{animation:none!important}
 .card.hoverable:hover,.link-card:hover,.btn:hover{transform:none}
}
@media(forced-colors:active){
 .btn,.badge,.alert,.card,.toast,.confirm-box,input,select,textarea{
  border:1px solid ButtonText}
 :focus-visible{outline:3px solid Highlight}
 .skeleton{background:GrayText}
}
/* ---- V6.5 interface : chargement, fiches anciennes, cohérence ---- */
#chargement{position:fixed;inset:0;z-index:125;background:var(--voile);
 display:flex;align-items:center;justify-content:center;
 padding:var(--space-4);pointer-events:none}
#chargement[hidden]{display:none}
#chargement .skeleton-card{width:min(560px,100%);
 box-shadow:var(--shadow-lg)}
.fiche-actions{display:flex;gap:var(--space-2);flex-wrap:wrap;
 align-items:flex-start;margin:var(--space-3) 0}
.fiche-actions form.inline{display:inline-flex}
.fiche-commenter{flex:1 1 260px;min-width:min(260px,100%)}
.fiche-commenter summary,.card summary{cursor:pointer;
 min-height:var(--cible-petite);display:inline-flex;align-items:center;
 color:var(--lien);font-weight:700;padding:.35rem .2rem}
.fiche-commenter summary:hover,.card summary:hover{
 color:var(--lien-survol)}
.danger-zone{border-color:var(--danger)}
.danger-zone h2{color:var(--badge-err-texte)}
.switch{display:flex;gap:var(--space-3);align-items:center;
 min-height:var(--cible);cursor:pointer}
dl{display:grid;grid-template-columns:minmax(130px,220px) 1fr;
 gap:var(--space-2) var(--space-4);margin:var(--space-3) 0}
dt{color:var(--muted);font-weight:700}dd{min-width:0;
 overflow-wrap:break-word}
h1,h2,h3,.alert,.toast p{overflow-wrap:break-word}
.stats-grid{grid-template-columns:
 repeat(auto-fit,minmax(min(150px,100%),1fr))}
@media(max-width:920px){
 .sidebar nav{scroll-padding-inline:var(--space-3)}
 .navlink:focus-visible{outline-offset:-3px}
}
@media(max-width:640px){
 dl{grid-template-columns:1fr}
 .fiche-actions .btn,.fiche-actions form{flex:1 1 auto}
 #chargement{align-items:flex-end}
}
@media(prefers-reduced-motion:reduce){
 #chargement .skeleton::after{animation:none!important}
}
@media(forced-colors:active){
 #chargement .skeleton-card{border:1px solid ButtonText}
}
@media print{
 #toasts,#confirm-modal,#palette,#shortcuts,.sidebar,footer,.btn,
 .pagination,.skip-link,form,.no-print,#chargement,.fiche-actions
 {display:none!important}
 body{background:#fff!important;color:#111}
 .has-sidebar .main-wrap{margin:0}
 main{max-width:none;padding:0}
 .card,.table-wrap,.empty,.alert{border:1px solid #999;box-shadow:none;
  break-inside:avoid;background:#fff!important;color:#111}
 .table-wrap{overflow:visible;max-height:none}
 table{background:#fff;min-width:0}
 thead th{position:static;background:#eee;color:#111}
 tbody tr{background:#fff!important}
 th,td{border-bottom:1px solid #bbb}
 a{color:#111;text-decoration:underline}
 .muted,.sub,.field-hint{color:#333}
 h1,h2,h3,.big{color:#111}
 @page{margin:16mm}
}
/* ================================================================
   V7 ACCESSIBILITÉ + THÈMES SAISONNIERS + KIOSQUE MURAL
   (bloc unique, en fin de feuille de style — ne pas disperser :
   un autre chantier modifie web.py/views.py pour le nonce CSP,
   ce bloc évite les conflits de fusion)
   Objectif : contraste AAA 7:1 du texte normal sur les fonds
   principaux de chaque thème (mesuré par
   tests/test_accessibility_v7.py), cibles >= 44px, focus renforcé.
   Limites honnêtes : thème personnalisé V5.5 injecté en style
   inline (AA imposé seulement, il écrase ces variables), états
   désactivés (exemptés WCAG), dégradés et images/canvas 3D non
   mesurables par calcul de variables. */
:root{--cible-petite:44px}
body{--danger-fort:#9e1420;--danger-fort-survol:#84101b}
/* -- noir et or : faint/danger/violet relevés au niveau AAA -- */
body.theme-noir-or{--muted:#b3b9cf;--faint:#b0b7d0;--danger:#ff97a0;
--violet:#c9b3ff;--badge-info-texte:#8fd0ff;--badge-violet-texte:#d0bfff;
--badge-err-texte:#ffb3ba}
/* -- pourpre : fonds plus clairs, relèvement plus fort -- */
body.theme-pourpre{--muted:#bcc2d8;--faint:#b8bed6;--danger:#ffa3ab;
--violet:#d0bfff;--badge-info-texte:#8fd0ff;--badge-violet-texte:#d0bfff;
--badge-err-texte:#ffb3ba}
/* -- OVERDRIVE : or rouge lisible en texte (AAA) -- */
body.theme-overdrive{--gold:#ff8a94;--muted:#bcc2d8;--faint:#b0b7d0;
--danger:#ff97a0;--violet:#c9b3ff;--badge-info-texte:#8fd0ff;
--badge-violet-texte:#d0bfff;--badge-err-texte:#ffb3ba}
/* -- clair : or et couleurs d'état foncés au niveau AAA -- */
body.theme-clair{--gold:#54400c;--gold2:#4d3a0a;--muted:#4a4230;
--faint:#4f4630;--danger:#7f1822;--ok:#085234;--warn:#5f3d00;
--info:#08457f;--violet:#4f3494;--lien:#4d3a0a;--lien-survol:#3d2d07;
--focus:#4d3a0a;
--badge-ok-fond:#e6f5ec;--badge-ok-texte:#085234;
--badge-err-fond:#fdeef0;--badge-err-texte:#7f1822;
--badge-warn-fond:#faf0dc;--badge-warn-texte:#5f3d00;
--badge-info-fond:#e8f2fb;--badge-info-texte:#08457f;
--badge-violet-fond:#f0eafc;--badge-violet-texte:#4f3494;
--badge-neutre-texte:#4a4230;
--badge-or-fond:#f7ecc9;--badge-or-texte:#4d3a0a;
--alerte-err-fond:#fdeef0;--alerte-err-texte:#7f1822;
--alerte-ok-fond:#e6f5ec;--alerte-ok-texte:#085234;
--alerte-warn-fond:#faf0dc;--alerte-warn-texte:#5f3d00;
--alerte-info-fond:#e8f2fb;--alerte-info-texte:#08457f}
/* -- saisonnier : Solstice (bleu nuit et glace, or pâle) --
   Sélection manuelle uniquement (Mon compte), jamais automatique. */
body.theme-solstice{--bg:#04141c;--bg2:#071e29;--panel:#0a2733;
--panel2:#0e3140;--panel3:#123a4c;--line:#2e627a;--gold:#e8c766;
--gold2:#f6dc8f;--gold3:#a8873a;--text:#f2f7f5;--muted:#c9dde6;
--faint:#bcd2dd;--danger:#ffbcc2;--ok:#6fe3ae;--warn:#ffcf87;
--info:#8fd0ff;--violet:#d0bfff;--line-soft:rgba(143,208,255,.25);
--on-accent:#171106;--lien:#f6dc8f;--lien-survol:#fff0b8;
--focus:#f6dc8f;--champ-fond:#04141c;--champ-bord:#7fb0c4;
--champ-bord-survol:#a8cbdb;--table-fond:rgba(7,30,41,.92);
--table-entete:rgba(18,58,76,.95);--table-survol:rgba(143,208,255,.09);
--badge-info-texte:#8fd0ff;--badge-violet-texte:#d0bfff;
--badge-err-texte:#ffb3ba}
body.theme-solstice .sidebar{background:linear-gradient(180deg,rgba(10,39,51,.97),rgba(4,20,28,.97))}
/* -- saisonnier : Anniversaire du règne (bordeaux et champagne) --
   Sélection manuelle uniquement (Mon compte), jamais automatique. */
body.theme-anniversaire{--bg:#170a0e;--bg2:#200e13;--panel:#2a1218;
--panel2:#35171f;--panel3:#421d27;--line:#7a4350;--gold:#eec27a;
--gold2:#f8dd9f;--gold3:#b08a45;--text:#faf0e6;--muted:#ecd8c8;
--faint:#e0c6b2;--danger:#ffa3ab;--ok:#6fe3ae;--warn:#ffcf87;
--info:#8fd0ff;--violet:#d0bfff;--line-soft:rgba(238,194,122,.28);
--on-accent:#171106;--lien:#f8dd9f;--lien-survol:#fff0c4;
--focus:#f8dd9f;--champ-fond:#170a0e;--champ-bord:#c08d7a;
--champ-bord-survol:#d8ab98;--table-fond:rgba(32,14,19,.92);
--table-entete:rgba(66,29,39,.95);--table-survol:rgba(238,194,122,.09);
--badge-info-texte:#8fd0ff;--badge-violet-texte:#d0bfff;
--badge-err-texte:#ffb3ba}
body.theme-anniversaire .sidebar{background:linear-gradient(180deg,rgba(42,18,24,.97),rgba(23,10,14,.97))}
/* -- focus visible renforcé (contour + séparation du fond) -- */
:focus-visible{outline:3px solid var(--focus);outline-offset:3px;
 box-shadow:0 0 0 6px var(--bg)}
input:focus,select:focus,textarea:focus{outline:3px solid var(--focus);
 outline-offset:2px}
/* -- cibles tactiles >= 44px (AAA 2.5.5, hors liens en ligne) -- */
.btn.small,.btn.danger,.toast-close,.suggestions button,
.palette-close,.pagination a,.pagination span,summary,
.fiche-commenter summary,.card summary,.reign{min-height:44px}
.palette-close,.toast-close{min-width:44px}
input[type="checkbox"],input[type="radio"]{width:24px;height:24px}
.switch{min-height:44px}
/* -- liens dans le texte : identifiables sans la couleur (AAA 1.4.9) -- */
main p a,main li a{text-decoration:underline;text-underline-offset:.18em}
main p{max-width:78ch}
.wall p,.empty p{margin-inline:auto}
/* -- écran mural / kiosque : horloge lisible de loin, rotation
   visuelle douce de la mise en avant des panneaux, plein écran
   sans barre latérale. Lecture seule inchangée (permission
   wall.view côté serveur) ; aucune donnée nouvelle affichée. -- */
.wall-clock{font-variant-numeric:tabular-nums;letter-spacing:.02em}
.wall .big{font-variant-numeric:tabular-nums}
.wall .stats-grid .card{animation:wall-rotation 24s ease-in-out infinite}
.wall .stats-grid .card:nth-child(2){animation-delay:6s}
.wall .stats-grid .card:nth-child(3){animation-delay:12s}
.wall .stats-grid .card:nth-child(4){animation-delay:18s}
@keyframes wall-rotation{0%,18%,100%{border-color:var(--line)}
 6%,12%{border-color:var(--accent);box-shadow:0 0 0 2px var(--accent)}}
:fullscreen .sidebar,:fullscreen footer{display:none}
:fullscreen .has-sidebar .main-wrap{margin-left:0}
:fullscreen main{max-width:none}
:fullscreen .wall{padding-top:4vh}
/* -- mouvement réduit : aucune rotation, aucun défilement doux -- */
@media(prefers-reduced-motion:reduce){
 .wall .stats-grid .card{animation:none!important}
 html{scroll-behavior:auto!important}
 .card.hoverable:hover,.link-card:hover,.btn:hover{transform:none!important}
}
/* -- couleurs forcées (Windows HC) : laisser le système décider -- */
@media(forced-colors:active){
 a{color:LinkText}
 .btn,.badge,.alert,.card,.toast,.confirm-box,.wall .stats-grid .card,
 input,select,textarea,summary{border:1px solid ButtonText}
 .wall .stats-grid .card{animation:none}
 :focus-visible{outline:3px solid Highlight;box-shadow:none}
 .big,.wall-clock,h1,h2,h3{color:CanvasText}
 .gauge>i,.poll-bar>i,.intro-bar>i{background:Highlight}
}
@media print{
 .muted,.sub,.field-hint{color:#333}
 main p{max-width:none}
}

/* ================================================================
   V7.5 CSP SANS style-src-attr 'unsafe-inline'
   Classes utilitaires u-* remplaçant les anciens attributs style
   des vues (spécificité doublée, pas de !important). Les valeurs
   dynamiques bornées sont quantifiées : u-w-N/u-h-N (N entier
   0-100, %), u-indent-N (pas de 1,5 rem, plafond 15 rem),
   u-ad-* (délais d'animation de l'intro, valeurs fixes).
   Le thème personnalisé passe par un élément <style nonce="__IMPERIUM_CSP_NONCE__"> à nonce
   (views.theme_style_element), plus par un attribut style. */
.u-ai-center.u-ai-center{align-items:center}
.u-b-1px-solid-var-line.u-b-1px-solid-var-line{border:1px solid var(--line)}
.u-bg-0a0c15.u-bg-0a0c15{background:#0a0c15}
.u-bg-linear-gradient-90deg-var-gold3-var-gold-var-gold2.u-bg-linear-gradient-90deg-var-gold3-var-gold-var-gold2{background:linear-gradient(90deg, var(--gold3),var(--gold),var(--gold2))}
.u-bg-rgba-255-255-255-0-06.u-bg-rgba-255-255-255-0-06{background:rgba(255,255,255,.06)}
.u-bg-var-v55-surface.u-bg-var-v55-surface{background:var(--v55-surface)}
.u-br-12px.u-br-12px{border-radius:12px}
.u-br-99px.u-br-99px{border-radius:99px}
.u-c-var-danger.u-c-var-danger{color:var(--danger)}
.u-c-var-v55-accent.u-c-var-v55-accent{color:var(--v55-accent)}
.u-d-block.u-d-block{display:block}
.u-d-contents.u-d-contents{display:contents}
.u-d-flex.u-d-flex{display:flex}
.u-d-inline.u-d-inline{display:inline}
.u-flex-0-0-110px.u-flex-0-0-110px{flex:0 0 110px}
.u-flex-0-0-150px.u-flex-0-0-150px{flex:0 0 150px}
.u-flex-1.u-flex-1{flex:1}
.u-fs-0-88rem.u-fs-0-88rem{font-size:.88rem}
.u-fs-0-9rem.u-fs-0-9rem{font-size:.9rem}
.u-fs-1-05rem.u-fs-1-05rem{font-size:1.05rem}
.u-fs-1-7rem.u-fs-1-7rem{font-size:1.7rem}
.u-fs-1-9rem.u-fs-1-9rem{font-size:1.9rem}
.u-fw-wrap.u-fw-wrap{flex-wrap:wrap}
.u-gap-0-9rem.u-gap-0-9rem{gap:.9rem}
.u-gap-1-4rem.u-gap-1-4rem{gap:1.4rem}
.u-gap-1rem.u-gap-1rem{gap:1rem}
.u-h-100pct.u-h-100pct{height:100%}
.u-h-16px.u-h-16px{height:16px}
.u-h-52px.u-h-52px{height:52px}
.u-h-92px.u-h-92px{height:92px}
.u-h-96px.u-h-96px{height:96px}
.u-jc-space-between.u-jc-space-between{justify-content:space-between}
.u-lh-1-8.u-lh-1-8{line-height:1.8}
.u-lh-1-9.u-lh-1-9{line-height:1.9}
.u-lh-2.u-lh-2{line-height:2}
.u-ls-0-14em.u-ls-0-14em{letter-spacing:.14em}
.u-m-0.u-m-0{margin:0}
.u-m-0-3rem-0-0.u-m-0-3rem-0-0{margin:.3rem 0 0}
.u-m-0-45rem-0.u-m-0-45rem-0{margin:.45rem 0}
.u-m-0-4rem-0-0.u-m-0-4rem-0-0{margin:.4rem 0 0}
.u-m-0-4rem-0-0-9rem.u-m-0-4rem-0-0-9rem{margin:.4rem 0 .9rem}
.u-m-0-5rem-0.u-m-0-5rem-0{margin:.5rem 0}
.u-m-0-5rem-0-0.u-m-0-5rem-0-0{margin:.5rem 0 0}
.u-m-0-6rem-0.u-m-0-6rem-0{margin:.6rem 0}
.u-m-0-6rem-0-0.u-m-0-6rem-0-0{margin:.6rem 0 0}
.u-m-0-6rem-0-0-1-3rem.u-m-0-6rem-0-0-1-3rem{margin:.6rem 0 0 1.3rem}
.u-m-0-7rem-0.u-m-0-7rem-0{margin:.7rem 0}
.u-m-0-8rem-0.u-m-0-8rem-0{margin:.8rem 0}
.u-m-1rem-auto.u-m-1rem-auto{margin:1rem auto}
.u-maxw-240px.u-maxw-240px{max-width:240px}
.u-maxw-62ch.u-maxw-62ch{max-width:62ch}
.u-maxw-none.u-maxw-none{max-width:none}
.u-mb-0-8rem.u-mb-0-8rem{margin-bottom:.8rem}
.u-mb-0-9rem.u-mb-0-9rem{margin-bottom:.9rem}
.u-mb-1-1rem.u-mb-1-1rem{margin-bottom:1.1rem}
.u-mb-1-2rem.u-mb-1-2rem{margin-bottom:1.2rem}
.u-mb-1-4rem.u-mb-1-4rem{margin-bottom:1.4rem}
.u-mb-1-6rem.u-mb-1-6rem{margin-bottom:1.6rem}
.u-mb-1rem.u-mb-1rem{margin-bottom:1rem}
.u-minw-240px.u-minw-240px{min-width:240px}
.u-ml-1-3rem.u-ml-1-3rem{margin-left:1.3rem}
.u-ml-1-4rem.u-ml-1-4rem{margin-left:1.4rem}
.u-ml-auto.u-ml-auto{margin-left:auto}
.u-mr-auto.u-mr-auto{margin-right:auto}
.u-mt-0-4rem.u-mt-0-4rem{margin-top:.4rem}
.u-mt-0-5rem.u-mt-0-5rem{margin-top:.5rem}
.u-mt-0-6rem.u-mt-0-6rem{margin-top:.6rem}
.u-mt-0-7rem.u-mt-0-7rem{margin-top:.7rem}
.u-mt-0-8rem.u-mt-0-8rem{margin-top:.8rem}
.u-mt-0-9rem.u-mt-0-9rem{margin-top:.9rem}
.u-mt-1-1rem.u-mt-1-1rem{margin-top:1.1rem}
.u-mt-1-2rem.u-mt-1-2rem{margin-top:1.2rem}
.u-mt-1-3rem.u-mt-1-3rem{margin-top:1.3rem}
.u-mt-1-4rem.u-mt-1-4rem{margin-top:1.4rem}
.u-mt-1-6rem.u-mt-1-6rem{margin-top:1.6rem}
.u-mt-1rem.u-mt-1rem{margin-top:1rem}
.u-mt-3rem.u-mt-3rem{margin-top:3rem}
.u-ov-hidden.u-ov-hidden{overflow:hidden}
.u-p-0.u-p-0{padding:0}
.u-p-0-3rem.u-p-0-3rem{padding:.3rem}
.u-p-0-6rem.u-p-0-6rem{padding:.6rem}
.u-ta-center.u-ta-center{text-align:center}
.u-ta-right.u-ta-right{text-align:right}
.u-touch-none.u-touch-none{touch-action:none}
.u-w-100pct.u-w-100pct{width:100%}
.u-w-210px.u-w-210px{width:210px}
.u-w-5em.u-w-5em{width:5em}
.u-w-6em.u-w-6em{width:6em}
.u-w-92px.u-w-92px{width:92px}
.u-w-96px.u-w-96px{width:96px}
.u-wb-break-all.u-wb-break-all{word-break:break-all}
.u-w-0.u-w-0{width:0%}.u-w-1.u-w-1{width:1%}.u-w-2.u-w-2{width:2%}.u-w-3.u-w-3{width:3%}.u-w-4.u-w-4{width:4%}.u-w-5.u-w-5{width:5%}
.u-w-6.u-w-6{width:6%}.u-w-7.u-w-7{width:7%}.u-w-8.u-w-8{width:8%}.u-w-9.u-w-9{width:9%}.u-w-10.u-w-10{width:10%}.u-w-11.u-w-11{width:11%}
.u-w-12.u-w-12{width:12%}.u-w-13.u-w-13{width:13%}.u-w-14.u-w-14{width:14%}.u-w-15.u-w-15{width:15%}.u-w-16.u-w-16{width:16%}.u-w-17.u-w-17{width:17%}
.u-w-18.u-w-18{width:18%}.u-w-19.u-w-19{width:19%}.u-w-20.u-w-20{width:20%}.u-w-21.u-w-21{width:21%}.u-w-22.u-w-22{width:22%}.u-w-23.u-w-23{width:23%}
.u-w-24.u-w-24{width:24%}.u-w-25.u-w-25{width:25%}.u-w-26.u-w-26{width:26%}.u-w-27.u-w-27{width:27%}.u-w-28.u-w-28{width:28%}.u-w-29.u-w-29{width:29%}
.u-w-30.u-w-30{width:30%}.u-w-31.u-w-31{width:31%}.u-w-32.u-w-32{width:32%}.u-w-33.u-w-33{width:33%}.u-w-34.u-w-34{width:34%}.u-w-35.u-w-35{width:35%}
.u-w-36.u-w-36{width:36%}.u-w-37.u-w-37{width:37%}.u-w-38.u-w-38{width:38%}.u-w-39.u-w-39{width:39%}.u-w-40.u-w-40{width:40%}.u-w-41.u-w-41{width:41%}
.u-w-42.u-w-42{width:42%}.u-w-43.u-w-43{width:43%}.u-w-44.u-w-44{width:44%}.u-w-45.u-w-45{width:45%}.u-w-46.u-w-46{width:46%}.u-w-47.u-w-47{width:47%}
.u-w-48.u-w-48{width:48%}.u-w-49.u-w-49{width:49%}.u-w-50.u-w-50{width:50%}.u-w-51.u-w-51{width:51%}.u-w-52.u-w-52{width:52%}.u-w-53.u-w-53{width:53%}
.u-w-54.u-w-54{width:54%}.u-w-55.u-w-55{width:55%}.u-w-56.u-w-56{width:56%}.u-w-57.u-w-57{width:57%}.u-w-58.u-w-58{width:58%}.u-w-59.u-w-59{width:59%}
.u-w-60.u-w-60{width:60%}.u-w-61.u-w-61{width:61%}.u-w-62.u-w-62{width:62%}.u-w-63.u-w-63{width:63%}.u-w-64.u-w-64{width:64%}.u-w-65.u-w-65{width:65%}
.u-w-66.u-w-66{width:66%}.u-w-67.u-w-67{width:67%}.u-w-68.u-w-68{width:68%}.u-w-69.u-w-69{width:69%}.u-w-70.u-w-70{width:70%}.u-w-71.u-w-71{width:71%}
.u-w-72.u-w-72{width:72%}.u-w-73.u-w-73{width:73%}.u-w-74.u-w-74{width:74%}.u-w-75.u-w-75{width:75%}.u-w-76.u-w-76{width:76%}.u-w-77.u-w-77{width:77%}
.u-w-78.u-w-78{width:78%}.u-w-79.u-w-79{width:79%}.u-w-80.u-w-80{width:80%}.u-w-81.u-w-81{width:81%}.u-w-82.u-w-82{width:82%}.u-w-83.u-w-83{width:83%}
.u-w-84.u-w-84{width:84%}.u-w-85.u-w-85{width:85%}.u-w-86.u-w-86{width:86%}.u-w-87.u-w-87{width:87%}.u-w-88.u-w-88{width:88%}.u-w-89.u-w-89{width:89%}
.u-w-90.u-w-90{width:90%}.u-w-91.u-w-91{width:91%}.u-w-92.u-w-92{width:92%}.u-w-93.u-w-93{width:93%}.u-w-94.u-w-94{width:94%}.u-w-95.u-w-95{width:95%}
.u-w-96.u-w-96{width:96%}.u-w-97.u-w-97{width:97%}.u-w-98.u-w-98{width:98%}.u-w-99.u-w-99{width:99%}.u-w-100.u-w-100{width:100%}
.u-h-0.u-h-0{height:0%}.u-h-1.u-h-1{height:1%}.u-h-2.u-h-2{height:2%}.u-h-3.u-h-3{height:3%}.u-h-4.u-h-4{height:4%}.u-h-5.u-h-5{height:5%}
.u-h-6.u-h-6{height:6%}.u-h-7.u-h-7{height:7%}.u-h-8.u-h-8{height:8%}.u-h-9.u-h-9{height:9%}.u-h-10.u-h-10{height:10%}.u-h-11.u-h-11{height:11%}
.u-h-12.u-h-12{height:12%}.u-h-13.u-h-13{height:13%}.u-h-14.u-h-14{height:14%}.u-h-15.u-h-15{height:15%}.u-h-16.u-h-16{height:16%}.u-h-17.u-h-17{height:17%}
.u-h-18.u-h-18{height:18%}.u-h-19.u-h-19{height:19%}.u-h-20.u-h-20{height:20%}.u-h-21.u-h-21{height:21%}.u-h-22.u-h-22{height:22%}.u-h-23.u-h-23{height:23%}
.u-h-24.u-h-24{height:24%}.u-h-25.u-h-25{height:25%}.u-h-26.u-h-26{height:26%}.u-h-27.u-h-27{height:27%}.u-h-28.u-h-28{height:28%}.u-h-29.u-h-29{height:29%}
.u-h-30.u-h-30{height:30%}.u-h-31.u-h-31{height:31%}.u-h-32.u-h-32{height:32%}.u-h-33.u-h-33{height:33%}.u-h-34.u-h-34{height:34%}.u-h-35.u-h-35{height:35%}
.u-h-36.u-h-36{height:36%}.u-h-37.u-h-37{height:37%}.u-h-38.u-h-38{height:38%}.u-h-39.u-h-39{height:39%}.u-h-40.u-h-40{height:40%}.u-h-41.u-h-41{height:41%}
.u-h-42.u-h-42{height:42%}.u-h-43.u-h-43{height:43%}.u-h-44.u-h-44{height:44%}.u-h-45.u-h-45{height:45%}.u-h-46.u-h-46{height:46%}.u-h-47.u-h-47{height:47%}
.u-h-48.u-h-48{height:48%}.u-h-49.u-h-49{height:49%}.u-h-50.u-h-50{height:50%}.u-h-51.u-h-51{height:51%}.u-h-52.u-h-52{height:52%}.u-h-53.u-h-53{height:53%}
.u-h-54.u-h-54{height:54%}.u-h-55.u-h-55{height:55%}.u-h-56.u-h-56{height:56%}.u-h-57.u-h-57{height:57%}.u-h-58.u-h-58{height:58%}.u-h-59.u-h-59{height:59%}
.u-h-60.u-h-60{height:60%}.u-h-61.u-h-61{height:61%}.u-h-62.u-h-62{height:62%}.u-h-63.u-h-63{height:63%}.u-h-64.u-h-64{height:64%}.u-h-65.u-h-65{height:65%}
.u-h-66.u-h-66{height:66%}.u-h-67.u-h-67{height:67%}.u-h-68.u-h-68{height:68%}.u-h-69.u-h-69{height:69%}.u-h-70.u-h-70{height:70%}.u-h-71.u-h-71{height:71%}
.u-h-72.u-h-72{height:72%}.u-h-73.u-h-73{height:73%}.u-h-74.u-h-74{height:74%}.u-h-75.u-h-75{height:75%}.u-h-76.u-h-76{height:76%}.u-h-77.u-h-77{height:77%}
.u-h-78.u-h-78{height:78%}.u-h-79.u-h-79{height:79%}.u-h-80.u-h-80{height:80%}.u-h-81.u-h-81{height:81%}.u-h-82.u-h-82{height:82%}.u-h-83.u-h-83{height:83%}
.u-h-84.u-h-84{height:84%}.u-h-85.u-h-85{height:85%}.u-h-86.u-h-86{height:86%}.u-h-87.u-h-87{height:87%}.u-h-88.u-h-88{height:88%}.u-h-89.u-h-89{height:89%}
.u-h-90.u-h-90{height:90%}.u-h-91.u-h-91{height:91%}.u-h-92.u-h-92{height:92%}.u-h-93.u-h-93{height:93%}.u-h-94.u-h-94{height:94%}.u-h-95.u-h-95{height:95%}
.u-h-96.u-h-96{height:96%}.u-h-97.u-h-97{height:97%}.u-h-98.u-h-98{height:98%}.u-h-99.u-h-99{height:99%}.u-h-100.u-h-100{height:100%}
.u-indent-0.u-indent-0{margin-left:0rem}.u-indent-1.u-indent-1{margin-left:1.5rem}.u-indent-2.u-indent-2{margin-left:3rem}.u-indent-3.u-indent-3{margin-left:4.5rem}.u-indent-4.u-indent-4{margin-left:6rem}.u-indent-5.u-indent-5{margin-left:7.5rem}.u-indent-6.u-indent-6{margin-left:9rem}.u-indent-7.u-indent-7{margin-left:10.5rem}.u-indent-8.u-indent-8{margin-left:12rem}.u-indent-9.u-indent-9{margin-left:13.5rem}.u-indent-10.u-indent-10{margin-left:15rem}
.u-maxw-100pct.u-maxw-100pct{max-width:100%}
.u-h-auto.u-h-auto{height:auto}
.u-ad-055.u-ad-055{animation-delay:.55s}
.u-ad-115.u-ad-115{animation-delay:1.15s}
.u-ad-170.u-ad-170{animation-delay:1.7s}
.u-ad-225.u-ad-225{animation-delay:2.25s}
.u-ad-280.u-ad-280{animation-delay:2.8s}
/* -- aperçu du thème personnalisé V5.5 (variables posées par
   theme_style_element sur .v55-theme-preview / .v55-theme-hub) -- */
.v55-theme-preview{background:var(--v55-background,var(--panel));
 color:var(--v55-text,var(--text));
 border:1px solid var(--v55-accent,var(--gold))}
.v55-theme-hub{background:var(--v55-surface,var(--panel));
 color:var(--v55-text,var(--text));
 border:1px solid var(--v55-accent,var(--gold))}
/* -- écran mural V7.5 : panneaux en rotation, contrôles, alertes
   optionnelles (désactivées par défaut côté vues50). La rotation
   JS respecte prefers-reduced-motion ; l'alerte visuelle ne
   clignote jamais en mouvement réduit. -- */
.wall-panel[hidden]{display:none}
.wall-controls{display:flex;gap:.6rem;justify-content:center;
 flex-wrap:wrap;margin-top:1.2rem}
.wall-config{margin-top:1.6rem;text-align:left}
.wall-config .wall-config-grid{display:flex;gap:1rem;flex-wrap:wrap;
 align-items:end}
.wall-alert{border:2px solid var(--danger);border-radius:var(--radius);
 padding:1rem 1.2rem;margin:1.2rem auto;max-width:62ch;
 color:var(--danger);font-weight:700;
 animation:wall-alert-pulse 1.6s ease-in-out infinite}
@keyframes wall-alert-pulse{0%,100%{box-shadow:0 0 0 0 transparent}
 50%{box-shadow:0 0 0 4px var(--danger)}}
@media(prefers-reduced-motion:reduce){
 .wall-alert{animation:none!important}
}
@media(forced-colors:active){
 .wall-alert{border-color:Highlight;color:CanvasText;animation:none}
}
"""

EMPTY_SVG = (
    '<svg class="empty-svg" viewBox="0 0 64 64" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true" focusable="false">'
    '<rect x="14" y="14" width="36" height="36" fill="none" '
    'transform="rotate(45 32 32)" opacity=".55"/>'
    '<path d="M22 40 L25 27 L30 34 L32 25 L34 34 L39 27 L42 40 Z" '
    'fill="currentColor" stroke="none" opacity=".8"/>'
    '<path d="M22 44h20"/></svg>')


def squelette_html(lignes: int = 3,
                   message: str = "Chargement en cours, Votre Majesté…"
                   ) -> str:
    """Squelette de chargement accessible (annoncé, décor masqué).

    À afficher pendant une attente côté client ; le bloc visuel est
    aria-hidden, seul le message role=status est lu. L'animation de
    reflet est coupée par prefers-reduced-motion (CSS60).
    """
    try:
        lignes = int(lignes)
    except (TypeError, ValueError):
        lignes = 3
    lignes = min(max(lignes, 1), 8)
    corps = ['<div class="skeleton skeleton-title"></div>']
    for i in range(lignes):
        courte = " courte" if i == lignes - 1 else ""
        corps.append(f'<div class="skeleton skeleton-line{courte}"></div>')
    return (f'<div class="skeleton-card" role="status" '
            f'aria-label="{esc(message)}">'
            f'<span class="sr-only">{esc(message)}</span>'
            f'<div aria-hidden="true" class="u-d-contents">'
            + "".join(corps) + "</div></div>")


def etat_vide(message: str, action_html: str = "") -> str:
    """État vide illustré (SVG inline) et annoncé poliment."""
    action = f"<p>{action_html}</p>" if action_html else ""
    return (f'<div class="empty" role="status">{EMPTY_SVG}'
            f'<p>{esc(message)}</p>{action}</div>')


def paginer(items, page: int = 1, par_page: int = 25):
    """Découpe une liste : (tranche, page bornée, pages totales, total)."""
    items = list(items or [])
    try:
        par_page = max(1, int(par_page or 25))
    except (TypeError, ValueError):
        # Même tolérance que pour page : une valeur illisible retombe
        # sur le défaut au lieu de faire échouer la page entière.
        par_page = 25
    total_pages = max(1, -(-len(items) // par_page))
    try:
        page = int(page)
    except (TypeError, ValueError):
        page = 1
    page = min(max(1, page), total_pages)
    debut = (page - 1) * par_page
    return items[debut:debut + par_page], page, total_pages, len(items)


def pagination_html(page: int, total_pages: int, base_url: str,
                    params: dict | None = None,
                    aria_label: str = "Pagination") -> str:
    """Pagination réutilisable : précédent/suivant, fenêtre de pages, aria.

    Les liens portent ?page=N (et les paramètres de filtre fournis) ;
    la page courante est marquée aria-current, les bornes désactivées
    sont des <span aria-disabled> non focalisables.
    """
    try:
        total_pages = int(total_pages)
    except (TypeError, ValueError):
        return ""
    if total_pages <= 1:
        return ""
    try:
        page = int(page)
    except (TypeError, ValueError):
        page = 1
    page = min(max(1, page), total_pages)
    params = {k: v for k, v in (params or {}).items()
              if v not in (None, "")}

    def url(n: int) -> str:
        """Aide locale : voir le contexte de la fonction englobante."""
        q = urlencode({**params, "page": n})
        sep = "&" if "?" in base_url else "?"
        return esc(f"{base_url}{sep}{q}")

    fenetre = sorted({1, total_pages, page - 2, page - 1, page,
                      page + 1, page + 2} & set(range(1, total_pages + 1)))
    morceaux = []
    if page > 1:
        morceaux.append(f'<a href="{url(page - 1)}" rel="prev" '
                        f'aria-label="Page précédente">← Précédent</a>')
    else:
        morceaux.append('<span class="disabled" aria-disabled="true">'
                        '← Précédent</span>')
    precedent = 0
    for n in fenetre:
        if precedent and n - precedent > 1:
            morceaux.append('<span class="disabled" aria-hidden="true">…</span>')
        if n == page:
            morceaux.append(f'<span aria-current="page" '
                            f'aria-label="Page {n}, page courante">{n}</span>')
        else:
            morceaux.append(f'<a href="{url(n)}" '
                            f'aria-label="Aller à la page {n}">{n}</a>')
        precedent = n
    if page < total_pages:
        morceaux.append(f'<a href="{url(page + 1)}" rel="next" '
                        f'aria-label="Page suivante">Suivant →</a>')
    else:
        morceaux.append('<span class="disabled" aria-disabled="true">'
                        'Suivant →</span>')
    morceaux.append(f'<span class="page-info">Page {page} sur '
                    f'{total_pages}</span>')
    return (f'<nav class="pagination" aria-label="{esc(aria_label)}">'
            + "".join(morceaux) + "</nav>")


_NOMS_CHAMPS = {
    "q": "Recherche", "query": "Recherche", "category": "Catégorie",
    "status": "Statut", "message": "Message à 7874",
    "temporary_password": "Mot de passe temporaire",
    "code": "Code de vérification", "username": "Identifiant",
    "password": "Mot de passe", "name": "Nom", "title": "Titre",
    "search": "Recherche",
}

_CTRL_RE = re.compile(r"<(input|select|textarea)\b([^>]*)>", re.IGNORECASE)
_ATTR_RE = lambda nom: re.compile(
    r"\b" + nom + r"\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", re.IGNORECASE)


def _attr(attrs: str, nom: str) -> str:
    """Valeur d'un attribut HTML dans une balise, ou chaîne vide."""
    m = _ATTR_RE(nom).search(attrs or "")
    return (m.group(1) or m.group(2) or "") if m else ""


def associer_labels(fragment: str) -> str:
    """Associe labels et champs côté serveur (for/id systématiques).

    Parcourt le HTML rendu (hors <script nonce="__IMPERIUM_CSP_NONCE__">/<style nonce="__IMPERIUM_CSP_NONCE__">) : chaque <label>
    sans for= est relié au champ qu'il enveloppe ou au premier champ
    qui le suit (id unique généré si besoin, jamais de doublon même
    pour les formulaires répétés en boucle). Tout champ visible sans
    label reçoit un aria-label dérivé de son placeholder ou de son nom.
    """
    if not fragment:
        return fragment
    morceaux = re.split(r"(<script\b.*?</script>|<style\b.*?</style>)",
                        fragment, flags=re.IGNORECASE | re.DOTALL)
    return "".join(
        m if m[:7].lower() in ("<script", "<style")
        else _associer_labels_html(m) for m in morceaux)


def _associer_labels_html(s: str) -> str:
    """Associe chaque champ sans label visible à un libellé accessible, hors blocs
    script/style."""
    ids_existants = set(re.findall(r'\bid="([^"]+)"', s))
    ids_existants |= set(re.findall(r"\bid='([^']+)'", s))
    compteur = [0]

    def nouvel_id(nom: str) -> str:
        """Aide locale : voir le contexte de la fonction englobante."""
        base = re.sub(r"[^a-zA-Z0-9_-]+", "-",
                      (nom or "champ").strip()) or "champ"
        while True:
            compteur[0] += 1
            candidat = f"champ-{base}-{compteur[0]}"
            if candidat not in ids_existants:
                ids_existants.add(candidat)
                return candidat

    insertions: list[tuple[int, str]] = []  # (position, texte à insérer)
    champs_revendiques: set[int] = set()    # positions des champs étiquetés
    ids_etiquetes: set[str] = set()

    def champ_visible(m) -> bool:
        """Aide locale : voir le contexte de la fonction englobante."""
        return _attr(m.group(2), "type").lower() != "hidden"

    for lab in re.finditer(r"<label\b([^>]*)>(.*?)</label>", s,
                           flags=re.IGNORECASE | re.DOTALL):
        attrs, inner = lab.group(1), lab.group(2)
        cible = _attr(attrs, "for")
        if cible:
            ids_etiquetes.add(cible)
            continue
        # 1) champ enveloppé par le label ; 2) premier champ suivant.
        ctrl = None
        for m in _CTRL_RE.finditer(inner):
            if champ_visible(m):
                ctrl = (lab.start(2) + m.start(), m)
                break
        if ctrl is None:
            zone = s[lab.end():lab.end() + 900]
            stop = min([i for i in (zone.lower().find("<label"),
                                    zone.lower().find("</form>"))
                        if i >= 0] or [len(zone)])
            for m in _CTRL_RE.finditer(zone[:stop]):
                if champ_visible(m):
                    ctrl = (lab.end() + m.start(), m)
                    break
        if ctrl is None or ctrl[0] in champs_revendiques:
            continue
        pos, m = ctrl
        champs_revendiques.add(pos)
        cid = _attr(m.group(2), "id")
        if not cid:
            cid = nouvel_id(_attr(m.group(2), "name"))
            insertions.append((pos + 1 + len(m.group(1)), f' id="{cid}"'))
        ids_etiquetes.add(cid)
        insertions.append((lab.start() + len("<label"), f' for="{cid}"'))

    # Champs restants sans nom accessible : aria-label serveur.
    for m in _CTRL_RE.finditer(s):
        if not champ_visible(m) or m.start() in champs_revendiques:
            continue
        attrs = m.group(2)
        if _attr(attrs, "aria-label") or _attr(attrs, "aria-labelledby"):
            continue
        if _attr(attrs, "id") in ids_etiquetes:
            continue
        nom = (_attr(attrs, "placeholder").rstrip("… ").strip()
               or _NOMS_CHAMPS.get(_attr(attrs, "name"))
               or _attr(attrs, "name").replace("_", " ").strip().capitalize()
               or "Champ")
        insertions.append((m.start() + 1 + len(m.group(1)),
                           f' aria-label="{esc(nom)}"'))

    for pos, texte in sorted(insertions, reverse=True):
        s = s[:pos] + texte + s[pos:]
    return s



_ALERT_ICONS = {
    "err": '<circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5h.01"/>',
    "ok": '<circle cx="12" cy="12" r="9"/><path d="M8.5 12.5l2.5 2.5 4.5-5"/>',
    "warn": '<path d="M12 3 22 20H2Z"/><path d="M12 10v5M12 17.8h.01"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5h.01"/>',
}


def _alert(message: str, kind: str = "err", conseil: str = "") -> str:
    """Message exemplaire : rôle ARIA, icône, action corrective si utile."""
    if not message:
        return ""
    if kind not in _ALERT_ICONS:
        kind = "err"
    role = "alert" if kind == "err" else "status"
    if kind == "err" and not conseil:
        bas = message.lower()
        if any(mot in bas for mot in ("mot de passe", "identifiant",
                                      "code", "requis", "invalide",
                                      "incorrect", "minimum", "format")):
            conseil = ("Vérifiez les informations saisies, corrigez-les "
                       "puis réessayez.")
    conseil_html = (f'<span class="alert-conseil">{esc(conseil)}</span>'
                    if conseil else "")
    icone = (f'<svg class="alert-ico" viewBox="0 0 24 24" fill="none" '
             f'stroke="currentColor" stroke-width="1.9" '
             f'stroke-linecap="round" stroke-linejoin="round" '
             f'aria-hidden="true" focusable="false">'
             f'{_ALERT_ICONS.get(kind, _ALERT_ICONS["err"])}</svg>')
    return (f'<div class="alert {kind}" role="{role}">{icone}'
            f'<span>{esc(message)}{conseil_html}</span></div>')


def _head(title: str) -> str:
    """Entête du document : titre échappé, favicon, feuille de style unique avec
    marqueur de nonce CSP."""
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="IMPERIUM OS — environnement informatique impérial, Ordinateur Impérial 7874.">
<title>{esc(title)} — IMPERIUM OS</title>
<link rel="icon" href="{FAVICON}">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#0b0c14">
<style nonce="__IMPERIUM_CSP_NONCE__">{CSS}{CSS25}{CSS50}{CSS55}{CSS60}{_art80.CSS_ART}{_design80.CSS80}{_design100.CSS100}</style></head>"""


def layout(title: str, body: str, user=None, csrf: str = "",
           active: str = "", unread: int = 0, theme_css: str = "") -> str:
    """Page complète : entête HTML, barre latérale de navigation selon les permissions
    de user, puis body (HTML déjà produit par une vue, inséré tel quel). Retourne le
    document HTML entier."""
    sidebar = ""
    if user is not None:
        def link(path, icon, label, permission=None):
            """Aide locale : voir le contexte de la fonction englobante."""
            if permission and not user.can(permission):
                return ""
            cls = "navlink active" if active == path else "navlink"
            courant = ' aria-current="page"' if active == path else ""
            return (f'<a class="{cls}" href="{path}"{courant}>'
                    f'{_icon(icon)}{label}</a>')

        sidebar = f"""
        <aside class="sidebar"><nav aria-label="Navigation impériale">
          <div class="brand">{crest_svg()}
            <div><div class="brand-name">IMPERIUM <span class="gold">OS</span></div>
            <div class="brand-sub">ORDINATEUR 7874</div></div>
          </div>
          <div class="nav-section">V10 — Version finale</div>
          {link('/v10/aujourdhui', 'calendrier', "Aujourd'hui — vie courante", 'v10.view')}
          {link('/v10/demarrage', 'etoile', 'Mise en route V10', 'v10.view')}
          {link('/v10', 'trone', 'Centre final — Le Trône achevé', 'v10.view')}
          {link('/v10/modules', 'archives', 'Modules vie & Empire', 'v10.view')}
          {link('/v10/graphiques', 'statistiques', 'Graphiques V10', 'v10.view')}
          {link('/v10/outils', 'atelier', 'Outils & calculateurs', 'v10.view')}
          {link('/v10/flashcards', 'aide', 'Flashcards', 'v10.view')}
          {link('/v10/calendrier', 'calendrier', 'Calendrier unifié', 'v10.view')}
          {link('/v10/audit', 'audit', 'Audit de préparation', 'v10.view')}
          {link('/v10/sceaux', 'vault', 'Sceaux de version', 'v10.view')}
          {link('/v10/manifeste', 'archives', 'Manifeste final', 'v10.view')}
          {link('/v10/preferences', 'parametres', 'Thèmes & préférences V10', 'v10.view')}
          {link('/dashboard', 'control', 'Salle de contrôle', 'control.view')}
          {link('/chat', 'chat', 'Parler à 7874', 'chat.view')}
          {link('/globe', 'globe', 'Globe impérial', 'control.view')}
          {link('/chronology', 'chronology', 'Chronologie', 'chronology.view')}
          <div class="nav-section">Empire</div>
          {link('/departments', 'departments', 'Départements', 'departments.view')}
          {link('/decisions', 'decisions', 'Décisions', 'decisions.view')}
          {link('/archives', 'archives', 'Archives', 'archives.view')}
          {link('/personnel', 'personnel', 'Personnel', 'personnel.view')}
          {link('/nominations', 'nomination', 'Nominations', 'nominations.manage')}
          {link('/official', 'official', 'Documents officiels', 'official.view')}
          {link('/polls', 'polls', 'Vote mondial', 'polls.view')}
          {link('/search', 'search', 'Recherche', 'search.view')}
          <div class="nav-section">Mémoire et Pont</div>
          {link('/memory', 'archives', 'Mémoire unifiée', 'memory.view')}
          {link('/bridge', 'globe', 'Pont Impérial', 'bridge.manage')}
          {link('/journal', 'audit', 'Chronique du règne', 'journal.view')}
          {link('/guardians', 'personnel', 'Les six Gardiens', 'guardians.view')}
          {link('/council', 'decisions', 'Salle du Conseil', 'council.view')}
          {link('/actions', 'control', 'Actions préparées', 'actions.manage')}
          <div class="nav-section">Quotidien</div>
          {link('/tasks', 'audit', "Bureau de l'Empereur", 'tasks.view')}
          {link('/notes', 'chat', 'Notes rapides', 'notes.view')}
          {link('/inbox', 'archives', 'Boîte de réception', 'inbox.view')}
          {link('/import', 'archives', 'Import en masse', 'import.manage')}
          {link('/trash', 'audit', 'Corbeille et versions', 'trash.manage')}
          <div class="nav-section">Empire gouverné</div>
          {link('/territories', 'globe', 'Carte territoriale', 'territories.view')}
          {link('/economy', 'decisions', 'Économie impériale', 'economy.view')}
          {link('/units', 'personnel', 'Unités impériales', 'units.view')}
          {link('/intel', 'search', 'Renseignement', 'intel.view')}
          {link('/constitution', 'decisions', 'Constitution vivante', 'constitution.view')}
          {link('/simulation', 'globe', 'Simulation', 'simulation.view')}
          {link('/weather', 'globe', 'Ciel de la capitale', 'weather.view')}
          <div class="nav-section">Machine et présence</div>
          {link('/nova', 'system', 'NOVA OS intégré', 'nova.view')}
          {link('/system30', 'system', 'Diagnostic et machine', 'system30.manage')}
          {link('/remote', 'chat', 'Télécommande', 'remote.view')}
          {link('/throne', 'control', 'Mode trône', 'throne.view')}
          {link('/atelier', 'search', 'Atelier 7874', 'atelier.view')}
          {link('/security30', 'users', "Sécurité d'État", 'security30.manage')}
          <div class="nav-section">V5</div>
          {link('/v5', 'control', 'Centre V5', 'v5.view')}
          {link('/goals', 'decisions', 'Objectifs impériaux', 'goals.view')}
          {link('/maintenance', 'system', 'Maintenance', 'maintenance.view')}
          {link('/calendar', 'audit', 'Calendrier impérial', 'calendar.view')}
          {link('/stats', 'control', 'Statistiques', 'stats.view')}
          {link('/automations', 'settings', 'Automatisations', 'automations.manage')}
          {link('/quality', 'vault', 'Qualité et intégrité', 'quality.manage')}
          {link('/focus', 'chat', 'Concentration', 'focus.view')}
          {link('/wall', 'globe', 'Écran mural', 'wall.view')}
          {link('/fulltext', 'search', 'Recherche plein texte', 'search.view')}
          {link('/webhooks', 'control', 'Webhooks signés', 'webhooks.manage')}
          <div class="nav-section">V5.5 Sans relâche</div>
          {link('/v55', 'control', 'Centre V5.5', 'v55.view')}
          {link('/v55/messages', 'chat', 'Messagerie interne', 'messages.use')}
          {link('/v55/files', 'archives', 'Fichiers gérés', 'files.use')}
          {link('/v55/documents', 'archives', 'Documents riches', 'richdocs.use')}
          {link('/v55/rules', 'settings', 'Règles visuelles', 'rules.use')}
          {link('/v55/reports', 'control', 'Rapports et graphiques', 'reports.view')}
          {link('/v55/guardians-queue', 'personnel', 'File des Gardiens', 'guardians.queue.view')}
          {link('/v55/help', 'search', "Centre d'aide", 'help.view')}
          <div class="nav-section">V6.0 Profondeur</div>
          {link('/v60', 'control', 'Centre V6.0', 'v60.view')}
          {link('/v60/favoris', 'archives', 'Vos favoris', 'favorites.use')}
          {link('/v60/listes/decisions', 'decisions', 'Listes et vues', 'savedviews.use')}
          {link('/v60/import', 'archives', 'Import guidé', 'v60.view')}
          {link('/v60/notifications', 'notifications', 'Temps réel', 'events.stream')}
          {link('/v60/corbeille', 'archives', 'Corbeille unifiée', 'trash.manage')}
          <div class="nav-section">V6.5 Intelligence, 3D, sécurité</div>
          {link('/v65', 'control', 'Centre V6.5', 'v65.view')}
          {link('/v65/suggestions', 'chat', 'Suggestions de 7874', 'suggestions.view')}
          {link('/v65/recherche', 'search', 'Recherche sémantique', 'semantic.view')}
          {link('/v65/recurrences', 'audit', 'Planification récurrente', 'recurrence.use')}
          {link('/v65/rappels', 'notifications', 'Rappels intelligents', 'reminders.use')}
          {link('/v65/tableau', 'control', 'Tableau par rôle', 'v65.view')}
          {link('/v65/bureau', 'control', "Bureau de l'Empereur", 'v65.view')}
          {link('/v65/presentation', 'control', 'Présentation plein écran', 'presentation.view')}
          {link('/3d', 'globe', 'Empire en 3D', 'territories.view')}
          {link('/3d/globe', 'globe', 'Globe impérial 3D', 'territories.view')}
          {link('/3d/hierarchie', 'personnel', 'Hiérarchie 3D', 'guardians.view')}
          {link('/3d/regnes', 'chronology', '150 règnes en 3D', 'chronology.view')}
          {link('/3d/relief', 'globe', 'Carte en relief', 'territories.view')}
          {link('/3d/trone', 'control', 'Salle du trône 3D', 'throne.view')}
          {link('/3d/visite', 'globe', 'Visite guidée 3D', 'territories.view')}
          {link('/3d/donnees', 'control', 'Données en 3D', 'territories.view')}
          <div class="nav-section">V7.0 Autonomie</div>
          {link('/v70', 'control', 'Centre V7', 'v70.view')}
          {link('/v70/ordonnanceur', 'control', 'Ordonnanceur', 'scheduler.view')}
          {link('/v70/regles', 'settings', 'Règles avancées', 'rules.advanced.use')}
          {link('/v70/rapports', 'control', 'Rapports programmés', 'reports.scheduled.use')}
          {link('/v70/automatisations', 'control', 'Centre des automatisations', 'automation.center.view')}
          {link('/v70/historique', 'audit', 'Mon historique', 'history.view')}
          {link('/v70/quotas', 'control', 'Quotas et disque', 'quotas.view')}
          {link('/v70/recherche', 'search', 'Recherche fédérée', 'search.faceted.view')}
          <div class="nav-section">V7.5 Profondeur produit</div>
          {link('/v75', 'control', 'Centre V7.5', 'v75.view')}
          {link('/v75/notifications', 'control', 'Notifications unifiées', 'notifications.center.use')}
          {link('/v75/versions', 'archives', 'Versions de documents', 'docversions.view')}
          {link('/v75/modeles', 'archives', 'Modèles', 'templates.use')}
          {link('/v75/signatures', 'audit', 'Signatures', 'signatures.view')}
          {link('/v75/delegations', 'users', 'Délégations', 'delegations.view')}
          {link('/v75/journal', 'audit', 'Journal des changements', 'changelog.view')}
          {link('/v75/statistiques', 'control', "Statistiques d'usage", 'usage.view')}
          <div class="nav-section">V8.0 Obsidienne &amp; or liquide</div>
          {link('/v80', 'atelier', 'Atelier graphique V8', 'v80.view')}
          {link('/v80/trone', 'trone', 'Salle du trône 3D', 'v80.view')}
          {link('/v80/reseau', 'globe', 'Réseau des départements 3D', 'v80.view')}
          {link('/v80/regnes', 'chronology', "Hélice des 150 règnes", 'v80.view')}
          {link('/v80/graphiques', 'statistiques', 'Graphiques V8', 'v80.view')}
          {link('/v80/delegations', 'delegations', 'Délégations V8', 'delegations80.create')}
          {link('/v80/journal', 'journal', 'Journal instrumenté', 'changelog80.view')}
          {link('/v80/mural', 'mural', 'Écran mural persisté', 'wall.config.use')}
          {link('/v80/admin', 'system', "Centre d'administration", 'admin.center.view')}
          {link('/v80/confidentialite', 'vault', 'Vos données personnelles', 'privacy.export.own')}
          {link('/v80/onboarding', 'aide', 'Tour guidé', 'onboarding.use')}
          {link('/v80/mentions', 'audit', 'Licences et mentions', 'legal.view')}
          {link('/securite', 'vault', 'Audit de sécurité', 'vault.manage')}
          {link('/aide', 'search', 'Guide impérial', 'help.view')}
          <div class="nav-section">Système</div>
          {link('/notifications', 'notifications', 'Notifications' + (f' <span class="notif-badge">{unread}</span>' if unread else ''), 'notifications.view')}
          {link('/vault', 'vault', 'Coffre-fort', 'vault.manage')}
          {link('/users', 'users', 'Comptes', 'users.view')}
          {link('/audit', 'audit', "Journal d'audit", 'audit.view')}
          {link('/system', 'system', 'NOVA CORE', 'system.view')}
          {link('/api-keys', 'api', 'Clés API', 'api.manage')}
          {link('/overdrive', 'overdrive', 'OVERDRIVE', 'overdrive.view')}
          {link('/settings', 'settings', 'Paramètres', 'settings.manage')}
          {link('/install-guide', 'system', "Guide d'installation", 'system30.manage')}
          {link('/account', 'account', 'Mon compte', 'account.view')}
          <button class="navlink palette-open" type="button" id="palette-open" aria-haspopup="dialog" aria-controls="palette" aria-expanded="false">{_icon('search')}Palette <kbd>Ctrl+K</kbd></button>
          <button class="navlink palette-open" type="button" id="shortcuts-open" aria-haspopup="dialog" aria-controls="shortcuts" aria-expanded="false">{_icon('audit')}Raccourcis clavier <kbd>?</kbd></button>
          <div class="sidebar-foot">
            <div class="who"><b>{esc(user.display_name)}</b>
              <span class="muted">{esc(user.username)}</span><br>
              <span class="role">{esc(user.role)}</span></div>
            <form method="post" action="/logout">
              <input type="hidden" name="csrf" value="{esc(csrf)}">
              <button class="btn ghost small" type="submit">{_icon('logout')}Déconnexion</button>
            </form>
          </div>
        </nav></aside>"""
    theme = getattr(user, "theme", "noir-or") if user is not None else "noir-or"
    body_class = (f' class="has-sidebar theme-{esc(theme)}"'
                  if user is not None else f' class="theme-{esc(theme)}"')
    palette = ((PALETTE_HTML + SHORTCUTS_HTML + CONFIRM_HTML)
               if user is not None else "")
    return associer_labels(f"""{_head(title)}
<body{body_class}>{theme_style_element(theme_css)}{_SPRITE80}<a class="skip-link" href="#contenu">Aller au contenu</a>{sidebar}{palette}<div class="main-wrap"><main id="contenu" class="v80" tabindex="-1">{body}</main>
<footer>{_art80.ornamental_divider()}IMPERIUM OS v{esc(__version__)} · <span class="gold">« Vie, peuple ensemble »</span> ·
Comprendre. Analyser. Organiser. Exécuter. Vérifier. Archiver.</footer>
</div><script nonce="__IMPERIUM_CSP_NONCE__">{PALETTE_JS}</script><script nonce="__IMPERIUM_CSP_NONCE__">{SHORTCUTS_JS}</script><script nonce="__IMPERIUM_CSP_NONCE__">{A11Y_JS}</script><script nonce="__IMPERIUM_CSP_NONCE__">{SW_JS}</script></body></html>""")


def intro_overlay(setup: bool = False) -> str:
    """Fragment d'intro cinématique (blason, lignes de démarrage, bouton Passer)
    affiché avant la connexion. setup=True adapte la dernière ligne à la fondation.
    Retourne du HTML."""
    lines = [
        ("Ordinateur Impérial 7874 — démarrage des systèmes…", "", "055"),
        ("IMPERIAL IDENTITY ............ <span class='ok'>EN LIGNE</span>", "", "115"),
        ("NOVA CORE .................... <span class='ok'>EN LIGNE</span>", "", "170"),
        ("Archives impériales .......... <span class='ok'>VÉRIFIÉES</span>", "", "225"),
        ("Autorité impériale reconnue." if not setup
         else "En attente de fondation de l'Empire.", "ok", "280"),
    ]
    lines_html = "".join(
        f'<div class="u-ad-{delay}">{text}</div>'
        for text, _cls, delay in lines)
    return f"""
    <div id="intro" role="presentation">
      {crest_svg()}
      <div>
        <div class="intro-title">IMPERIUM <span class="gold">OS</span></div>
        <div class="intro-sub">Vie, peuple ensemble</div>
      </div>
      <div class="intro-lines">{lines_html}</div>
      <div class="intro-bar"><i></i></div>
      <button id="intro-skip" type="button">Passer ▸</button>
    </div>
    <script nonce="__IMPERIUM_CSP_NONCE__">{INTRO_JS}</script>"""


def auth_page(title: str, heading: str, intro: str, action: str,
              csrf: str, error: str = "", setup: bool = False,
              intro_enabled: bool = True) -> str:
    """Page de connexion (ou de fondation si setup) : titre, introduction, formulaire
    posté vers action avec le jeton csrf, erreur éventuelle. Retourne le document
    HTML entier."""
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
        {crest_svg()}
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
        {_alert(error, conseil="Vérifiez votre identifiant et votre mot de passe, puis réessayez. Mot de passe oublié : demandez une réinitialisation à l'EMPEREUR.")}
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
        {'' if setup else '''
        <button class="btn ghost u-mt-0-8rem u-w-100pct" type="button" id="webauthn-login-btn"
         >Connexion biométrique (WebAuthn)</button>
        <p class="sub u-mt-0-5rem" id="webauthn-login-status"></p>
        <script nonce="__IMPERIUM_CSP_NONCE__">(function(){
          var btn=document.getElementById('webauthn-login-btn');
          var status=document.getElementById('webauthn-login-status');
          if(!window.PublicKeyCredential||!navigator.credentials){
            btn.disabled=true;
            status.textContent='Biométrie non disponible sur cette '
              +'configuration (navigateur ou contexte non sécurisé). '
              +'Mot de passe et double authentification restent actifs.';
            return;}
          function b64u(buf){var bin='';new Uint8Array(buf).forEach(
            function(b){bin+=String.fromCharCode(b);});
            return btoa(bin).split('+').join('-').split('/').join('_')
              .replace(/=+$/,'');}
          function unb64u(str){str=str.replace(/-/g,'+').replace(/_/g,'/');
            while(str.length%4)str+='=';
            var bin=atob(str);var buf=new Uint8Array(bin.length);
            for(var i=0;i<bin.length;i++)buf[i]=bin.charCodeAt(i);
            return buf.buffer;}
          function postJson(url,data){return fetch(url,{method:'POST',
            headers:{'Content-Type':'application/json'},
            body:JSON.stringify(data)}).then(function(r){
              return r.json().then(function(d){
                if(!r.ok)throw new Error(d.error||'Refusé.');return d;});});}
          btn.addEventListener('click',function(){
            status.textContent='Vérification biométrique en cours…';
            postJson('/webauthn/login/options',{}).then(function(opts){
              return navigator.credentials.get({publicKey:{
                challenge:unb64u(opts.challenge),rpId:opts.rpId,
                userVerification:'required',timeout:60000}});
            }).then(function(cred){
              return postJson('/webauthn/login',{id:cred.id,
                authenticatorData:b64u(cred.response.authenticatorData),
                clientDataJSON:b64u(cred.response.clientDataJSON),
                signature:b64u(cred.response.signature)});
            }).then(function(){window.location='/dashboard';})
            .catch(function(err){
              status.textContent='Biométrie refusée ou clé non '
                +'enregistrée ('+err.message+'). Enregistrez-la d\\'abord '
                +'dans Sécurité d\\'État, connecté par mot de passe.';});
          });
        })();</script>'''}
      </div></div>
    </section>"""
    return associer_labels(f"""{_head(title)}
<body><main class="u-maxw-none u-p-0">{body}</main></body></html>""")


def error_page(heading: str, message: str) -> str:
    """Corps de page d'erreur : heading est un libellé HTML littéral du serveur (jamais
    une donnée utilisateur), message est échappé. Retourne du HTML."""
    return f"""
    <div class="empty u-mt-3rem">{crest_svg()}
      <h1>{heading}</h1>
      <p class="sub u-m-1rem-auto">{esc(message)}</p>
      <p><a class="btn" href="/dashboard">Retour au tableau de bord</a></p>
    </div>"""


def _status_badge(status: str) -> str:
    """Badge coloré selon le statut ; le texte reste échappé."""
    kind = {"VALIDÉ": "on", "Actif": "on", "ARCHIVÉ": "muted-b",
            "Archivé": "muted-b", "Suspendu": "off", "À VÉRIFIER": "warn",
            "EN COURS": "info", "PROPOSÉ": "violet", "À retrouver": "warn",
            "En organisation": "info"}.get(status, "muted-b")
    return f'<span class="badge {kind}">{esc(status)}</span>'


def _events_table(events, with_ip: bool = False) -> str:
    """Tableau des événements d'audit ; with_ip ajoute la colonne IP."""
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
    """Jauge de progression part/total, largeur quantifiée en classe CSS."""
    pct = round(100 * part / total) if total else 0
    return f'<div class="gauge"><i class="{pct_class(pct)}"></i></div>'


def _lien_interne(lien) -> str:
    """Lien d'alerte sûr, ou chaîne vide s'il ne faut pas le rendre cliquable.

    Pourquoi pas safe_href80 ici : un lien réel du tableau de bord est
    « /decisions?status=À VÉRIFIER » (espace et accent), que la liste
    blanche stricte refuse. On garde donc les chemins internes tels
    quels, mais on refuse tout le reste : schéma javascript:/data:,
    protocole-relatif (//, /\\), antislash, contrôles et guillemets.
    L'échappement esc() à l'insertion reste nécessaire en plus.
    """
    lien = str(lien or "")
    if not lien.startswith("/") or lien.startswith(("//", "/\\")):
        return ""
    if "\\" in lien or any(ord(c) <= 0x20 and c != " " or ord(c) == 0x7F
                           for c in lien):
        return ""
    if any(c in lien for c in "\"'<>`"):
        return ""
    return lien


def dashboard(user, stats: dict, module_stats: dict, departments, events,
              briefing: dict | None = None, alerts=None) -> str:
    """Corps de la salle de contrôle : statistiques, départements, événements, briefing
    et alertes éventuels. Retourne du HTML."""
    chancellor = module_stats.get("grand_chancelier")
    chancellor_text = (esc(chancellor) if chancellor
                       else "Poste vacant — aucune nomination à ce jour")
    dept_rows = "".join(
        f"<tr><td>{esc(d['position'])}</td><td><b>{esc(d['name'])}</b></td>"
        f"<td>{esc(d['director'] or '—')}</td><td>{_status_badge(d['status'])}</td>"
        f"<td>{esc(d['effectif'])}</td></tr>" for d in departments)
    found = module_stats['departements'] - module_stats['departements_a_retrouver']
    address = "Votre Majesté" if user.role == "EMPEREUR" else esc(user.display_name)
    briefing_html = ""
    if briefing is not None and getattr(user, "briefing_enabled", True):
        b_events = "".join(
            f"<li>{esc(e['created_at'])} — {esc(e['details'] or e['event'])}</li>"
            for e in briefing["evenements"][:6])
        b_pending = "".join(
            f"<li><a href=\"/decisions/{d['id']}\">{esc(d['title'])}</a> "
            f"{_status_badge(d['status'])}</li>"
            for d in briefing["decisions_en_attente"][:5])
        briefing_html = f"""
    <section class="briefing" id="briefing">
      <div class="kicker">Briefing de 7874 · depuis votre dernière connexion</div>
      <h2>Ordinateur Impérial 7874 en ligne. À votre service, {address}.</h2>
      <p class="sub u-m-0-6rem-0">Depuis le {esc(briefing['depuis'])} :
      {len(briefing['evenements'])} événement(s) au journal,
      {len(briefing['decisions_en_attente'])} décision(s) en attente,
      {len(briefing['alertes'])} alerte(s).</p>
      {'<ul class="u-ml-1-3rem u-lh-1-8">' + b_events + '</ul>' if b_events else '<p class="sub">Aucun événement depuis votre dernière connexion. Le silence des archives.</p>'}
      {'<p class="u-mt-0-8rem"><b>Décisions en attente :</b></p><ul class="u-ml-1-3rem u-lh-1-9">' + b_pending + '</ul>' if b_pending else ''}
      <p class="actions u-mt-1rem">
        <button class="btn ghost small" type="button" id="briefing-speak">🔊 Écouter le briefing</button>
        <a class="btn ghost small" href="/account">Désactiver le briefing</a>
      </p>
      <script nonce="__IMPERIUM_CSP_NONCE__">
      document.getElementById('briefing-speak').addEventListener('click',function(){{
        if(!('speechSynthesis' in window))return;
        var u=new SpeechSynthesisUtterance(
          'Ordinateur Impérial 7874 en ligne. À votre service. '+
          '{len(briefing["evenements"])} événements depuis votre dernière connexion, '+
          '{len(briefing["alertes"])} alertes. Tout est en ordre.');
        u.lang='fr-FR';window.speechSynthesis.speak(u);}});
      </script>
    </section>"""
    alerts_html = ""
    if alerts:
        # Le lien n'est cliquable que s'il est interne et sûr : un
        # schéma javascript:/data: ne doit jamais survivre à esc().
        rows = "".join(
            f'<div class="alert-row"><span class="badge '
            f'{"warn" if a["niveau"] == "warn" else "info"}">'
            f'{"ALERTE" if a["niveau"] == "warn" else "INFO"}</span>'
            f'<span>{esc(a["texte"])}</span>'
            + (f'<a href="{esc(lien)}" class="u-ml-auto">Ouvrir</a>'
               if (lien := _lien_interne(a["lien"])) else "")
            + '</div>'
            for a in alerts)
        alerts_html = f'<div class="alert-list" id="control-alerts">{rows}</div>'
    return f"""
    <div class="control-head">
      <div>
        <div class="kicker"><span class="live-dot"></span>Salle de contrôle · Ordinateur Impérial 7874</div>
        <h1>Salle de <span class="gold">contrôle</span> impériale</h1>
        <p class="sub">Bienvenue, {address}. État de l'Empire en temps réel,
        flux d'événements, alertes. Tout est en ordre.</p>
      </div>
      <div class="clock"><small>Heure impériale</small><span id="imperial-clock">--:--:--</span></div>
    </div>
    <section class="v10-hero">
      <p class="kicker">V10 — Édition souveraine · vie courante</p>
      <h1>Votre journée, <span class="v10-or">en un coup d'œil</span></h1>
      <p class="v10-lead">84 nouveautés : 44 modules de vie courante
      et d'Empire, outils industriels, flashcards, graphiques sur
      données réelles, refonte graphique totale et effets spéciaux.</p>
      <div class="v10-actions">
        <a class="btn" href="/v10/aujourdhui">Aujourd'hui</a>
        <a class="btn ghost" href="/v10/modules">Modules</a>
        <a class="btn ghost" href="/v10/outils">Outils</a>
        <a class="btn ghost" href="/v10/graphiques">Graphiques</a>
        <a class="btn ghost" href="/v10/demarrage">Mise en route</a>
      </div>
    </section>
    {briefing_html}{alerts_html}
    <div class="grid">
      <div class="card hoverable"><h3>Départements</h3>
        <div class="big" data-count="{module_stats['departements']}">{module_stats['departements']}</div>
        {_gauge(found, module_stats['departements'])}
        <p class="sub">{found} nom(s) retrouvé(s) ·
        {module_stats['departements_a_retrouver']} à retrouver</p></div>
      <div class="card hoverable"><h3>Décisions impériales</h3>
        <div class="big" data-count="{module_stats['decisions']}">{module_stats['decisions']}</div>
        {_gauge(module_stats['decisions_validees'], module_stats['decisions'])}
        <p class="sub">{module_stats['decisions_validees']} validée(s) ·
        {module_stats['decisions_a_verifier']} à vérifier</p></div>
      <div class="card hoverable"><h3>Archives documentaires</h3>
        <div class="big" data-count="{module_stats['documents']}">{module_stats['documents']}</div>
        <p class="sub">Documents au registre, 12 catégories</p></div>
      <div class="card hoverable"><h3>Personnel actif</h3>
        <div class="big" data-count="{module_stats['personnel_actif']}">{module_stats['personnel_actif']}</div>
        <p class="sub">Grand Chancelier : {chancellor_text}</p></div>
      <div class="card hoverable"><h3>Comptes impériaux</h3>
        <div class="big" data-count="{stats['utilisateurs']}">{stats['utilisateurs']}</div>
        <p class="sub">{stats['utilisateurs_actifs']} actif(s) ·
        {stats['sessions_actives']} session(s) ouverte(s)</p></div>
      <div class="card hoverable"><h3>Parler à 7874</h3>
        <p class="sub u-mt-0-6rem">L'Ordinateur Impérial vous
        répond depuis IMPERIUM OS, via le modèle local de NOVA OS quand la
        liaison est établie.</p>
        <p><a class="btn" href="/chat">{_icon('chat')}Ouvrir la conversation</a></p></div>
    </div>
    <h2 class="section">État des départements</h2>
    <div class="table-wrap"><table><thead><tr><th>#</th><th>Département</th>
    <th>Directeur</th><th>Statut</th><th>Effectif actif</th></tr></thead>
    <tbody>{dept_rows}</tbody></table></div>
    <h2 class="section">Flux d'événements <span class="live-dot"></span></h2>
    <div id="control-events">{_events_table(events)}</div>
    <p class="sub u-mt-0-8rem">Rafraîchissement automatique toutes
    les 15 secondes. <a href="/globe">Ouvrir le globe impérial</a> ·
    <a href="/chronology">Chronologie des 150 règnes</a></p>
    <script nonce="__IMPERIUM_CSP_NONCE__">{CONTROL_JS}</script>
    """


def users_page(user, users, csrf: str, error: str = "", notice: str = "") -> str:
    """Corps de la page des comptes : liste des utilisateurs et actions permises
    (révocation, réinitialisations), formulaire de création si permis. Retourne du
    HTML."""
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
                f'autocomplete="new-password" class="u-w-210px">'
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
        <div class="card u-mt-1-6rem">
          <h2>Créer un compte</h2>
          <form method="post" action="/users">
            <input type="hidden" name="csrf" value="{esc(csrf)}">
            <label>Identifiant</label><input name="username" required>
            <label>Nom affiché</label><input name="display_name">
            <label>Rôle</label>
            <select name="role"><option>AGENT</option><option>ADMINISTRATEUR</option></select>
            <label>Mot de passe initial (10 caractères minimum)</label>
            <input name="password" type="password" autocomplete="new-password" required>
            <p class="u-mt-1-2rem"><button class="btn" type="submit">Créer le compte</button></p>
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


def audit_page(events, page: int = 1, par_page: int = 50) -> str:
    """Corps du journal d'audit : événements paginés avec adresses IP. Retourne du
    HTML."""
    events, page, total_pages, total = paginer(events, page, par_page)
    return f"""
    <div class="kicker">Traçabilité</div>
    <h1>Journal <span class="gold">d'audit</span></h1>
    <p class="sub">Connexions, comptes, chaque écriture des modules et chaque
    échange avec 7874 (sans le contenu des messages) — rien n'échappe aux
    archives.</p>
    <p class="sub">{total} événement(s) au journal.</p>
    {_events_table(events, with_ip=True)}
    {pagination_html(page, total_pages, '/audit',
                     aria_label="Pagination du journal d'audit")}"""


def system_page(stats: dict, module_stats: dict, events, version: str,
                db_path: str, db_size: int, schema_version: int,
                csrf: str, can_backup: bool, liaison: dict | None = None) -> str:
    """Corps de la page NOVA CORE : état du système, modules, base de données et
    sauvegarde si can_backup. Retourne du HTML."""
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
        f'<p class="sub u-m-0-3rem-0-0">{desc if name.startswith("NOVA OS") else esc(desc)}</p></div>'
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
        <p class="u-mt-0-7rem u-wb-break-all">{esc(db_path)}</p>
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
    """Corps de la page Mon compte : mot de passe, double authentification
    (totp_setup), codes de récupération et préférences. Retourne du HTML."""
    forced = ""
    if user.must_change_password:
        forced = ('<div class="alert err" role="alert">Votre mot de passe '
                  'est temporaire : changez-le ci-dessous pour continuer '
                  'à utiliser IMPERIUM OS.</div>')
    codes_html = ""
    if recovery_codes:
        items = "".join(f"<li><code class='secret'>{esc(c)}</code></li>"
                        for c in recovery_codes)
        codes_html = f"""
        <div class="card u-mt-1-6rem">
          <h2>Vos codes de secours</h2>
          <p class="sub">Conservez-les en lieu sûr : ils ne seront plus jamais
          affichés. Chacun ne sert qu'une fois, si vous perdez votre
          application d'authentification.</p>
          <ul class="u-ml-1-4rem u-lh-2">{items}</ul>
        </div>"""
    if user.totp_enabled:
        totp_html = f"""
        <div class="card u-mt-1-6rem">
          <h2>Double authentification</h2>
          <p class="sub"><span class="badge on">Active</span>
          {recovery_remaining} code(s) de secours restant(s).</p>
          <form method="post" action="/account/totp/disable">
            <input type="hidden" name="csrf" value="{esc(csrf)}">
            <label>Mot de passe actuel pour désactiver</label>
            <input name="password" type="password" autocomplete="current-password" required>
            <p class="u-mt-1-2rem"><button class="btn danger" type="submit">
            Désactiver la double authentification</button></p>
          </form>
        </div>"""
    elif totp_setup:
        totp_html = f"""
        <div class="card u-mt-1-6rem">
          <h2>Activer la double authentification</h2>
          <p class="sub">Ajoutez ce secret à votre application
          d'authentification (ou l'URI complète), puis saisissez le code à
          6 chiffres qu'elle affiche pour confirmer.</p>
          <p>Secret : <code class="secret">{esc(totp_setup['secret'])}</code></p>
          <p  class="sub u-mt-0-6rem u-wb-break-all">{esc(totp_setup['uri'])}</p>
          <form method="post" action="/account/totp/confirm">
            <input type="hidden" name="csrf" value="{esc(csrf)}">
            <label>Mot de passe actuel (re-saisie exigée)</label>
            <input name="password" type="password" autocomplete="current-password" required>
            <label>Code à 6 chiffres</label>
            <input name="code" inputmode="numeric" autocomplete="one-time-code" required>
            <p class="sub">Ce code d'activation sera consommé : il ne pourra
            pas être rejoué à la connexion, attendez le code suivant pour
            vous connecter avec la double authentification.</p>
            <p class="u-mt-1-2rem"><button class="btn" type="submit">
            Confirmer et activer</button></p>
          </form>
        </div>"""
    else:
        totp_html = f"""
        <div class="card u-mt-1-6rem">
          <h2>Double authentification</h2>
          <p class="sub"><span class="badge off">Inactive</span>
          Protégez votre compte avec un code temporaire (TOTP) en plus du
          mot de passe, et des codes de secours à usage unique.</p>
          <form method="post" action="/account/totp/begin">
            <input type="hidden" name="csrf" value="{esc(csrf)}">
            <label>Mot de passe actuel (re-saisie exigée)</label>
            <input name="password" type="password" autocomplete="current-password" required>
            <p class="u-mt-1-2rem"><button class="btn" type="submit">Activer la double authentification</button></p>
          </form>
        </div>"""
    intro_checked = " checked" if user.intro_enabled else ""
    intro_html = f"""
    <div class="card u-mt-1-6rem">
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
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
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
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
        Changer le mot de passe</button></p>
      </form>
    </div>
    {totp_html}
    {intro_html}
    {preferences_html(user, csrf)}"""


def totp_login_page(csrf: str, error: str = "") -> str:
    """Corps de la page de saisie du code de double authentification après le mot de
    passe. Retourne du HTML."""
    body = f"""
    <section class="hero">
      <div class="hero-left">
        {crest_svg()}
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
    return associer_labels(f"""{_head('Vérification')}
<body><main class="u-maxw-none u-p-0">{body}</main></body></html>""")


def _options(values, current: str) -> str:
    """Options d'un select, valeur courante marquée selected."""
    return "".join(
        f'<option value="{esc(v)}"{" selected" if v == current else ""}>{esc(v)}</option>'
        for v in values)


def departments_page(user, departments, csrf: str, error: str = "",
                     notice: str = "", statuses=(),
                     actions_by_id=None) -> str:
    """Corps de la page des six départements : cartes, statuts et formulaires de mise à
    jour si permis. Retourne du HTML."""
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
            <p class="u-mt-1rem"><button class="btn small" type="submit">
            Mettre à jour</button></p>
          </form>"""
        pos = d['position']
        label = roman[pos - 1] if 1 <= pos <= 6 else str(pos)
        cards.append(f"""
        <div class="card hoverable">
          <h3>Département {esc(label)} / VI</h3>
          <h2 class="u-m-0-45rem-0">{esc(d['name'])}</h2>
          <p class="sub">{_status_badge(d['status'])} · Directeur :
          {esc(d['director'] or 'non nommé')} · Effectif actif : {esc(d['effectif'])}</p>
          <p>{esc(d['description'])}</p>
          {(actions_by_id or {}).get(d['id'], '')}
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
                   error: str = "", notice: str = "", statuses=(),
                   page: int = 1, par_page: int = 50) -> str:
    """Corps du registre des décisions : liste paginée et filtrable par statut.
    Retourne du HTML."""
    decisions, page, total_pages, _total = paginer(decisions, page, par_page)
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
        table = etat_vide(
            "Aucune décision au registre pour ce filtre. "
            "Les archives attendent la première.",
            '<a class="btn" href="/decisions/new">Nouvelle décision</a>'
            if user.can("decisions.manage") else "")
    new_link = ('<p class="u-mb-1-2rem"><a class="btn" href="/decisions/new">'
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
    {table}
    {pagination_html(page, total_pages, '/decisions',
                     {'status': status_filter},
                     aria_label="Pagination des décisions")}"""


def decision_form(user, csrf: str, decision=None, error: str = "", statuses=()) -> str:
    """Corps du formulaire de décision : création si decision est None, modification
    sinon. Retourne du HTML."""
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
    <form method="post" action="/decisions/{d['id']}/delete" class="u-mt-1-6rem">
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
        <p class="u-mt-1-2rem"><button class="btn" type="submit">Enregistrer</button></p>
      </form>
    </div>{delete}"""


def decision_detail(user, decision, csrf: str,
                    actions_html: str = "") -> str:
    """Corps de la fiche d'une décision ; actions_html est un fragment déjà produit par
    le serveur, inséré tel quel. Retourne du HTML."""
    d = decision
    edit = (f'<p class="u-mb-1-2rem"><a class="btn" '
            f'href="/decisions/{d["id"]}/edit">Modifier</a></p>'
            ) if user.can("decisions.manage") else ""
    return f"""
    <div class="kicker">Décision impériale</div>
    <h1>{esc(d['title'])}</h1>
    <p class="sub"><a href="/decisions">← Registre des décisions</a> ·
    {esc(d['decision_date'])} · {_status_badge(d['status'])} ·
    Auteur : {esc(d['author'] or '—')} · Dernière modification par
    {esc(d['updated_by'])} le {esc(d['updated_at'])}</p>
    {edit}{actions_html}
    <pre class="doc">{esc(d['body'] or 'Aucun texte.')}</pre>"""


def archives_page(user, documents, csrf: str, category: str = "", query: str = "",
                  error: str = "", notice: str = "", categories=(),
                  page: int = 1, par_page: int = 50) -> str:
    """Corps des archives documentaires : liste paginée, filtrable par catégorie et
    recherche. Retourne du HTML."""
    documents, page, total_pages, _total = paginer(documents, page, par_page)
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
        table = etat_vide(
            "Aucun document ne correspond à cette recherche. "
            "Essayez d'autres mots, ou videz le filtre de catégorie.",
            '<a class="btn ghost" href="/archives">Tout afficher</a>')
    new_link = ('<p class="u-mb-1-2rem"><a class="btn" href="/archives/new">'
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
    <form method="get" action="/archives" class="searchbar u-mb-1-2rem">
      <input name="q" value="{esc(query)}" placeholder="Recherche plein texte…">
      <select name="category">{cat_options}</select>
      <button class="btn" type="submit">Rechercher</button>
    </form>
    {table}
    {pagination_html(page, total_pages, '/archives',
                     {'q': query, 'category': category},
                     aria_label="Pagination des archives")}"""


def document_form(user, csrf: str, document=None, error: str = "",
                  categories=(), statuses=()) -> str:
    """Corps du formulaire de document d'archive : création si document est None,
    modification sinon. Retourne du HTML."""
    d = document
    action = f"/archives/{d['id']}/edit" if d else "/archives/new"
    delete = ""
    if d and user.can("archives.manage"):
        delete = f"""
    <form method="post" action="/archives/{d['id']}/delete" class="u-mt-1-6rem">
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
        <p class="u-mt-1-2rem"><button class="btn" type="submit">Enregistrer</button></p>
      </form>
    </div>{delete}"""


def document_detail(user, document, csrf: str,
                    actions_html: str = "") -> str:
    """Corps de la fiche d'un document d'archive ; actions_html est un fragment déjà
    produit par le serveur, inséré tel quel. Retourne du HTML."""
    d = document
    edit = (f'<p class="u-mb-1-2rem"><a class="btn" '
            f'href="/archives/{d["id"]}/edit">Modifier</a></p>'
            ) if user.can("archives.manage") else ""
    return f"""
    <div class="kicker">Archive impériale</div>
    <h1>{esc(d['title'])}</h1>
    <p class="sub"><a href="/archives">← Archives</a> · {esc(d['category'])} ·
    {_status_badge(d['status'])} · Dernière modification par
    {esc(d['updated_by'])} le {esc(d['updated_at'])}</p>
    {edit}{actions_html}
    <pre class="doc">{esc(d['content'] or 'Document vide.')}</pre>"""


def personnel_page(user, people, chancellor, csrf: str, error: str = "",
                   notice: str = "", page: int = 1,
                   par_page: int = 50, actions_by_id=None) -> str:
    """Corps de la page du personnel impérial : fiches paginées et Grand Chancelier.
    Retourne du HTML."""
    people, page, total_pages, _total = paginer(people, page, par_page)
    if people:
        rows = "".join(
            f"<tr><td><b>{esc(p['name'])}</b></td><td>{esc(p['rank'])}</td>"
            f"<td>{esc(p['function'] or '—')}</td>"
            f"<td>{esc(p['department_name'] or '—')}</td>"
            f"<td>{_status_badge(p['status'])}</td>"
            f"<td>{('<a href=/personnel/' + str(p['id']) + '/edit>Modifier</a>') if user.can('personnel.manage') else ''}"
            f"{(actions_by_id or {}).get(p['id'], '')}</td></tr>"
            for p in people)
        table = (f'<div class="table-wrap"><table><thead><tr><th>Nom</th>'
                 f'<th>Rang</th><th>Fonction</th><th>Département</th>'
                 f'<th>Statut</th><th></th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div>')
    else:
        table = etat_vide(
            "Aucune fiche personnel. L'Empire attend ses serviteurs.",
            '<a class="btn" href="/personnel/new">Nouvelle fiche</a>'
            if user.can("personnel.manage") else "")
    if chancellor:
        chancellor_html = (f'<div class="alert ok">Grand Chancelier en fonction : '
                           f"<b>{esc(chancellor['name'])}</b></div>")
    else:
        chancellor_html = ('<div class="alert err" role="status">Poste de '
                           'Grand Chancelier : <b>vacant</b> — aucune '
                           'nomination à ce jour. Le contrat préparé attend '
                           'la décision de Sa Majesté : '
                           '<a href="/nominations">ouvrir les nominations</a>.</div>')
    new_link = ('<p class="u-mb-1-2rem"><a class="btn" href="/personnel/new">'
                'Nouvelle fiche</a></p>') if user.can("personnel.manage") else ""
    return f"""
    <div class="kicker">Hiérarchie impériale</div>
    <h1>Personnel <span class="gold">impérial</span></h1>
    <p class="sub">Grand Chancelier, directeurs, vice-directeurs, préfets de
    service, commandants d'unité, agents impériaux.</p>
    {_alert(error)}{_alert(notice, 'ok')}{chancellor_html}{new_link}
    {table}
    {pagination_html(page, total_pages, '/personnel',
                     aria_label="Pagination du personnel")}"""


def person_form(user, csrf: str, departments, person=None, error: str = "",
                ranks=(), statuses=()) -> str:
    """Corps du formulaire de fiche personnel : création si person est None,
    modification sinon, départements proposés en liste. Retourne du HTML."""
    p = person
    action = f"/personnel/{p['id']}/edit" if p else "/personnel/new"
    dept_options = '<option value="">— Aucun département —</option>' + "".join(
        f'<option value="{d["id"]}"'
        f'{" selected" if p and p["department_id"] == d["id"] else ""}>'
        f"{esc(d['name'])}</option>" for d in departments)
    delete = ""
    if p and user.can("personnel.manage"):
        delete = f"""
    <form method="post" action="/personnel/{p['id']}/delete" class="u-mt-1-6rem">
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
        <p class="u-mt-1-2rem"><button class="btn" type="submit">Enregistrer</button></p>
      </form>
    </div>{delete}"""


def search_page(query: str, results: dict) -> str:
    """Corps des résultats de recherche globale, regroupés par type (décisions,
    archives, personnel, départements). Retourne du HTML."""
    def section(title, rows_html, empty):
        """Aide locale : voir le contexte de la fonction englobante."""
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
    {f'<p class="sub u-mt-1rem">{total} résultat(s) pour « {esc(query)} ».</p>' if query else ''}
    {section('Décisions', decisions, 'Aucune décision trouvée.') if query else ''}
    {section('Archives', documents, 'Aucun document trouvé.') if query else ''}
    {section('Personnel', personnel, 'Aucune fiche trouvée.') if query else ''}
    {section('Départements', departments, 'Aucun département trouvé.') if query else ''}
    """


# -- Ordinateur Impérial 7874 : chat et paramètres -----------------------------

def chat_page(user, csrf: str, history, liaison: dict,
              error: str = "", notice: str = "") -> str:
    """Corps de la conversation avec 7874 : historique, état de la liaison NOVA OS,
    formulaire d'envoi. Retourne du HTML."""
    if liaison.get("reachable") and liaison.get("model_present"):
        liaison_html = (f'<span class="dot on"></span>'
                        f'<span>Liaison NOVA OS établie · modèle local '
                        f'« {esc(liaison["model"])} »</span>'
                        f'<span class="muted" id="prewarm-status">'
                        f'Chargement du modèle en mémoire…</span>'
                        f'<script nonce="__IMPERIUM_CSP_NONCE__">(function(){{'
                        f'var el=document.getElementById("prewarm-status");'
                        f'var body=new URLSearchParams();'
                        f'body.set("csrf","{esc(csrf)}");'
                        f'fetch("/chat/prewarm",{{method:"POST",headers:'
                        f'{{"Content-Type":"application/x-www-form-urlencoded"}},'
                        f'body:body.toString()}}).then(function(r){{return r.json();}})'
                        f'.then(function(d){{el.textContent=d.ok?'
                        f'"Modèle chargé ("+d.duration+" s), prêt.":'
                        f'"Chargement en échec : "+d.detail;}})'
                        f'.catch(function(){{el.textContent='
                        f'"Pré-chauffage interrompu, le premier message '
                        f'chargera le modèle.";}});}})();</script>')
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
        <div class="chat-empty">{crest_svg()}
          <h2>Ordinateur Impérial 7874 en ligne.</h2>
          <p class="u-mt-0-6rem">À votre service, {address}. Posez votre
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
    des messages. Voix : parlez au micro et écoutez 7874 — la reconnaissance
    vocale dépend de votre navigateur et peut, selon lui, transiter par ses
    propres services ; la lecture à voix haute reste locale.</p>
    <p class="sub" id="voice-status"></p>
    {_alert(error)}{_alert(notice, 'ok')}
    <div class="chat-shell">
      <div class="chat-head">{crest_svg()}
        <div><b>Ordinateur Impérial 7874</b><br>
        <span class="muted">Comprendre. Analyser. Organiser. Exécuter.
        Vérifier. Archiver.</span></div>
        <div class="liaison">{liaison_html}</div>
        <div class="actions">
          <button class="btn ghost small" type="button" id="voice-mic">🎙 Parler à 7874</button>
          <button class="btn ghost small" type="button" id="voice-speak">🔇 Voix de 7874 : coupée</button>
        </div>
        {clear}
      </div>
      <div class="chat-log" id="chat-log" role="log" aria-live="polite" aria-label="Conversation avec 7874">{log_html}</div>
      <form class="chat-form" id="chat-form" method="post" action="/chat">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <textarea id="chat-input" name="message" rows="2" maxlength="2000"
          placeholder="Votre message à 7874… (Entrée pour envoyer, Maj+Entrée pour un saut de ligne)"
          required></textarea>
        <button class="btn" type="submit">Envoyer</button>
      </form>
    </div>
    <script nonce="__IMPERIUM_CSP_NONCE__">{CHAT_JS}</script><script nonce="__IMPERIUM_CSP_NONCE__">{VOICE_JS}</script>"""


def settings_page(user, csrf: str, settings: dict, liaison: dict,
                  error: str = "", notice: str = "") -> str:
    """Corps des paramètres : réglages courants et état de la liaison Ollama/NOVA OS.
    Retourne du HTML."""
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
        <p class="sub u-mt-0-6rem">Modèles présents dans Ollama :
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
    <div class="card u-mb-1-6rem">
      <h2>État de la liaison</h2>
      <div class="u-mt-0-8rem">{liaison_html}</div>
    </div>
    <div class="card">
      <h2>Configuration Ollama</h2>
      <form method="post" action="/settings">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>URL d'Ollama</label>
        <input name="ollama_url" value="{esc(settings['ollama_url'])}" required>
        <p class="sub u-m-0-4rem-0-0">Par défaut
        http://127.0.0.1:11434 (cette machine uniquement).</p>
        <label>Modèle</label>
        <input name="ollama_model" value="{esc(settings['ollama_model'])}" required>
        <p class="sub u-m-0-4rem-0-0">Le nom exact du modèle
        installé, tel qu'affiché par <code>ollama list</code>
        (par exemple qwen2.5 ou qwen2.5:7b).</p>
        <p class="u-mt-1-3rem"><button class="btn" type="submit">
        Enregistrer et tester la liaison</button></p>
      </form>
      <form method="post" action="/settings/models" class="u-mt-1-6rem">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <h2>Modèle selon la tâche</h2>
        <label>Modèle rapide (chat, résumés)</label>
        <input name="ollama_model_fast" value="{esc(settings.get('ollama_model_fast',''))}" placeholder="vide = modèle par défaut">
        <label>Modèle rédaction (Gardiens, traduction)</label>
        <input name="ollama_model_write" value="{esc(settings.get('ollama_model_write',''))}" placeholder="vide = modèle par défaut">
        <label>Modèle vision (Atelier)</label>
        <input name="ollama_model_vision" value="{esc(settings.get('ollama_model_vision',''))}" placeholder="ex. llava:7b">
        <label>Délai de génération maximal (secondes)</label>
        <input name="ollama_timeout" type="number" min="30" max="1800" value="{esc(settings.get('ollama_timeout','300'))}">
        <p class="sub u-m-0-4rem-0-0">Le premier chargement du modèle
        en mémoire vidéo peut être très lent : 300 s par défaut, pré-chauffage
        automatique à l'ouverture du chat.</p>
        <p class="u-mt-1rem"><button class="btn ghost" type="submit">
        Enregistrer les modèles par tâche</button></p>
      </form>
    </div>"""


# -- v2.5 : thèmes, palette, salle de contrôle, globe, chronologie, voix -------

CSS25 = """
/* thèmes v2.5 */
body.theme-pourpre{--bg:#0d0614;--bg2:#150a20;--panel:#1d1030;--panel2:#26163e;
--panel3:#301c4e;--line:#4a2f73;--gold:#c9a2ff;--gold2:#e6d4ff;--gold3:#7b4fc4;
--line-soft:rgba(201,162,255,.22)}
body.theme-overdrive{--bg:#0c0305;--bg2:#160509;--panel:#20080d;--panel2:#2b0b12;
--panel3:#380e18;--line:#6e1b29;--gold:#ff4655;--gold2:#ffb3ba;--gold3:#a41325;
--line-soft:rgba(255,70,85,.28)}
body.theme-clair{--bg:#e9e4d4;--bg2:#f6f1e2;--panel:#fffdf4;--panel2:#fbf7ea;
--panel3:#f3ecd9;--line:#cfc3a3;--gold:#755c17;--gold2:#6d5513;--gold3:#b08d2e;
--text:#241d0e;--muted:#5c543e;--faint:#857b5e;--line-soft:rgba(138,109,31,.3);
--shadow:0 18px 44px rgba(80,64,20,.18)}
body.theme-clair .sidebar{background:linear-gradient(180deg,#fbf7ea,#efe7d2)}
body.theme-clair table{background:rgba(255,253,244,.92)}
body.theme-clair th{background:rgba(243,236,217,.9)}
body.theme-clair input,body.theme-clair select,body.theme-clair textarea{
background:#fffef8;color:var(--text)}
body.theme-clair .chat-head,body.theme-clair .chat-form{background:rgba(243,236,217,.7)}
body.theme-clair .msg.assistant{background:#f3ecd9}
body.theme-clair pre.doc{background:rgba(255,253,244,.92)}
.notif-badge{background:var(--danger);color:#fff;border-radius:999px;
padding:.05rem .5rem;font-size:.72rem;font-weight:800;margin-left:.3rem}
.palette-open{width:100%;background:transparent;cursor:pointer;
font-family:var(--sans);text-align:left}
.palette-open kbd{margin-left:auto;color:var(--faint);border:1px solid var(--line);
border-radius:6px;padding:.05rem .4rem;font-size:.72rem}
#palette{position:fixed;inset:0;z-index:90;background:rgba(3,4,8,.72);
display:none;align-items:flex-start;justify-content:center;padding:12vh 1rem 1rem}
#palette.open{display:flex}
.palette-box{width:min(640px,100%);background:linear-gradient(165deg,var(--panel2),var(--panel));
border:1px solid rgba(212,175,55,.4);border-radius:20px;box-shadow:var(--shadow);
overflow:hidden;animation:rise .25s ease both}
.palette-box input{border:none;border-radius:0;font-size:1.08rem;padding:1.1rem 1.3rem;
background:transparent}
.palette-results{max-height:52vh;overflow-y:auto;border-top:1px solid var(--line-soft)}
.palette-item{display:flex;gap:.8rem;align-items:center;width:100%;text-align:left;
background:transparent;border:none;color:var(--text);padding:.85rem 1.3rem;
cursor:pointer;font-family:var(--sans);font-size:.97rem}
.palette-item .ptype{color:var(--gold);font-size:.68rem;letter-spacing:.18em;
text-transform:uppercase;min-width:92px}
.palette-item.sel,.palette-item:hover{background:rgba(212,175,55,.13)}
/* salle de contrôle */
.control-head{display:flex;flex-wrap:wrap;gap:1rem;align-items:flex-end;
justify-content:space-between}
.clock{font-family:var(--serif);font-size:1.7rem;color:var(--gold2)}
.clock small{display:block;font-family:var(--sans);color:var(--faint);
font-size:.68rem;letter-spacing:.28em;text-transform:uppercase}
.alert-list{display:flex;flex-direction:column;gap:.6rem;margin:1.2rem 0}
.alert-row{display:flex;gap:.8rem;align-items:center;padding:.8rem 1.1rem;
border-radius:14px;border:1px solid var(--line);background:rgba(16,19,34,.55)}
body.theme-clair .alert-row{background:rgba(255,253,244,.8)}
.live-dot{display:inline-block;width:9px;height:9px;border-radius:50%;
background:var(--ok);box-shadow:0 0 10px rgba(61,220,151,.9);
animation:pulse 1.8s ease infinite;vertical-align:middle;margin-right:.45rem}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.35}}
.briefing{border:1px solid rgba(212,175,55,.45);border-radius:var(--radius);
padding:1.4rem;background:linear-gradient(160deg,rgba(212,175,55,.1),transparent);
margin-bottom:1.6rem;box-shadow:var(--shadow)}
/* globe */
.globe-wrap{display:grid;grid-template-columns:minmax(300px,560px) 1fr;gap:1.6rem;
align-items:start}
#globe{width:100%;aspect-ratio:1;border-radius:50%;cursor:grab;
background:radial-gradient(circle at 38% 34%,rgba(58,64,140,.35),rgba(5,6,12,.2) 70%)}
.globe-fallback{display:none}
@media(max-width:920px){.globe-wrap{grid-template-columns:1fr}}
/* chronologie */
.timeline{display:flex;gap:.35rem;overflow-x:auto;padding:1.2rem .4rem 1.6rem;
scrollbar-width:thin}
.reign{flex:none;width:74px;text-align:center;cursor:pointer;background:transparent;
border:none;color:var(--muted);font-family:var(--sans);position:relative;
padding-top:1.5rem}
.reign::before{content:"";position:absolute;top:.55rem;left:0;right:0;height:2px;
background:linear-gradient(90deg,var(--line),rgba(212,175,55,.5),var(--line))}
.reign .dot2{position:absolute;top:.28rem;left:50%;transform:translateX(-50%);
width:14px;height:14px;border-radius:50%;background:var(--panel3);
border:2px solid var(--faint);transition:all .15s}
.reign.known .dot2{border-color:var(--gold);background:rgba(212,175,55,.35)}
.reign.current{color:var(--gold2);font-weight:800}
.reign.current .dot2{width:20px;height:20px;top:.02rem;background:var(--gold);
border-color:var(--gold2);box-shadow:0 0 18px rgba(212,175,55,.8)}
.reign.sel{color:var(--text)}
.reign.sel .dot2{border-color:var(--gold2);box-shadow:0 0 12px rgba(212,175,55,.7)}
.reign b{display:block;font-family:var(--serif);font-size:1.05rem}
.reign span{font-size:.66rem;letter-spacing:.06em;display:block;line-height:1.35}
/* vote */
.poll-bar{height:14px;border-radius:99px;background:rgba(255,255,255,.07);
overflow:hidden;margin:.45rem 0 .2rem}
body.theme-clair .poll-bar{background:rgba(36,29,14,.1)}
.poll-bar>i{display:block;height:100%;border-radius:99px;width:0;
background:linear-gradient(90deg,var(--gold3),var(--gold),var(--gold2));
transition:width 1s cubic-bezier(.25,.7,.3,1)}
/* overdrive */
.overdrive-zone{border:1px solid rgba(255,70,85,.55);border-radius:var(--radius);
padding:1.4rem;background:linear-gradient(160deg,rgba(255,70,85,.09),transparent);
margin-bottom:1.6rem}
.mono{font-family:"Consolas","SF Mono",monospace;font-size:.88rem}
/* document officiel imprimable */
.seal{width:110px;height:110px}
@media print{.sidebar,footer,#palette,.no-print{display:none!important}
.has-sidebar .main-wrap{margin:0}body{background:#fff;color:#111}}
"""

PALETTE_HTML = """
<div id="palette" role="dialog" aria-modal="true"
     aria-labelledby="palette-title" hidden>
  <div class="palette-box">
    <h2 id="palette-title" class="sr-only">Palette de commande</h2>
    <div class="palette-head">
      <label class="sr-only" for="palette-input">Rechercher dans l'Empire</label>
      <input id="palette-input" type="text" autocomplete="off"
        role="combobox" aria-expanded="true" aria-controls="palette-results"
        aria-autocomplete="list" aria-activedescendant=""
        placeholder="Rechercher une page, une décision, une archive…">
      <button type="button" class="palette-close" id="palette-close"
        aria-label="Fermer la palette de commande">✕</button>
    </div>
    <div class="palette-results" id="palette-results" role="listbox"
      aria-label="Résultats de la palette"></div>
    <p class="sr-only" id="palette-status" role="status"
      aria-live="polite"></p>
    <div class="palette-hint" aria-hidden="true">
      <span><kbd>↑</kbd><kbd>↓</kbd> naviguer</span>
      <span><kbd>Entrée</kbd> ouvrir</span>
      <span><kbd>Échap</kbd> fermer</span>
    </div>
  </div>
</div>"""

PALETTE_JS = """
(function(){
  var box=document.getElementById('palette');
  if(!box)return;
  var input=document.getElementById('palette-input');
  var results=document.getElementById('palette-results');
  var status=document.getElementById('palette-status');
  var closeBtn=document.getElementById('palette-close');
  var opener=document.getElementById('palette-open');
  var items=[],sel=0,timer=null,lastFocused=null;
  function isOpen(){return box.classList.contains('open');}
  function announce(){
    if(!items.length){status.textContent='Aucun résultat dans l\\'Empire.';
      input.setAttribute('aria-activedescendant','');return;}
    var it=items[sel];
    input.setAttribute('aria-activedescendant','palette-opt-'+sel);
    status.textContent=items.length+' résultat'+(items.length>1?'s':'')
      +'. Sélection : '+it.type+', '+it.titre+'.';}
  function render(){
    results.innerHTML='';
    items.forEach(function(it,i){
      var b=document.createElement('div');
      b.id='palette-opt-'+i;b.setAttribute('role','option');
      b.setAttribute('aria-selected',i===sel?'true':'false');
      b.className='palette-item'+(i===sel?' sel':'');
      var t=document.createElement('span');t.className='ptype';
      t.textContent=it.type;b.appendChild(t);
      b.appendChild(document.createTextNode(it.titre));
      b.addEventListener('click',function(){window.location=it.lien;});
      b.addEventListener('mousemove',function(){
        if(sel!==i){sel=i;render();}});
      results.appendChild(b);});
    if(!items.length){
      var d=document.createElement('div');d.className='palette-item';
      d.setAttribute('role','option');d.setAttribute('aria-selected','false');
      d.setAttribute('aria-disabled','true');
      d.textContent='Aucun résultat dans l\\'Empire. Essayez un autre mot.';
      results.appendChild(d);}
    var current=document.getElementById('palette-opt-'+sel);
    if(current&&current.scrollIntoView)
      current.scrollIntoView({block:'nearest'});
    announce();}
  function query(){
    fetch('/palette?q='+encodeURIComponent(input.value))
    .then(function(r){return r.json();})
    .then(function(d){items=d.resultats||[];sel=0;render();})
    .catch(function(){items=[];render();
      status.textContent='Palette indisponible : la recherche n\\'a pas '
        +'répondu. Fermez avec Échap puis réessayez.';});}
  function setInert(on){
    document.querySelectorAll('.sidebar,.main-wrap').forEach(function(el){
      if('inert' in el)el.inert=on;});}
  function open(){
    if(isOpen())return;
    lastFocused=document.activeElement;
    box.hidden=false;box.classList.add('open');setInert(true);
    if(opener)opener.setAttribute('aria-expanded','true');
    input.value='';query();
    setTimeout(function(){input.focus();},30);}
  function close(){
    if(!isOpen())return;
    box.classList.remove('open');box.hidden=true;setInert(false);
    if(opener)opener.setAttribute('aria-expanded','false');
    if(lastFocused&&lastFocused.focus)lastFocused.focus();}
  function move(delta){
    if(!items.length)return;
    sel=(sel+delta+items.length)%items.length;render();}
  document.addEventListener('keydown',function(e){
    if((e.ctrlKey||e.metaKey)&&(e.key==='k'||e.key==='K')){
      e.preventDefault();isOpen()?close():open();return;}
    if(!isOpen())return;
    if(e.key==='Escape'){e.preventDefault();close();}
    else if(e.key==='ArrowDown'){e.preventDefault();move(1);}
    else if(e.key==='ArrowUp'){e.preventDefault();move(-1);}
    else if(e.key==='Home'){e.preventDefault();sel=0;render();}
    else if(e.key==='End'){e.preventDefault();
      sel=Math.max(items.length-1,0);render();}
    else if(e.key==='PageDown'){e.preventDefault();
      sel=Math.min(sel+8,Math.max(items.length-1,0));render();}
    else if(e.key==='PageUp'){e.preventDefault();
      sel=Math.max(sel-8,0);render();}
    else if(e.key==='Enter'&&items[sel]&&document.activeElement===input){
      e.preventDefault();window.location=items[sel].lien;}
    else if(e.key==='Tab'){
      // Piège de focus : seuls le champ et le bouton fermer sont atteignables.
      var focusables=[input,closeBtn];
      var idx=focusables.indexOf(document.activeElement);
      e.preventDefault();
      var next=e.shiftKey
        ? focusables[(idx<=0?focusables.length:idx)-1]
        : focusables[(idx+1)%focusables.length];
      next.focus();}});
  box.addEventListener('click',function(e){if(e.target===box)close();});
  if(closeBtn)closeBtn.addEventListener('click',close);
  if(opener)opener.addEventListener('click',open);
  input.addEventListener('input',function(){
    clearTimeout(timer);timer=setTimeout(query,140);});
})();
"""

SHORTCUTS_HTML = """
<div id="shortcuts" role="dialog" aria-modal="true"
     aria-labelledby="shortcuts-title" hidden>
  <div class="shortcuts-box">
    <div class="palette-head">
      <h2 id="shortcuts-title" class="u-flex-1">Raccourcis clavier</h2>
      <button type="button" class="palette-close" id="shortcuts-close"
        aria-label="Fermer l'aide des raccourcis clavier">✕</button>
    </div>
    <p class="sub">Les raccourcis à une touche sont inactifs pendant la
    saisie dans un champ, une zone de texte ou une liste déroulante.</p>
    <table><tbody>
      <tr><td><kbd>Ctrl</kbd>+<kbd>K</kbd></td>
          <td>Ouvrir / fermer la palette de commande</td></tr>
      <tr><td><kbd>?</kbd></td><td>Cette aide</td></tr>
      <tr><td><kbd>/</kbd></td>
          <td>Aller au champ de recherche de la page (sinon, la palette)</td></tr>
      <tr><td><kbd>Échap</kbd></td>
          <td>Fermer la palette ou cette aide, focus rendu</td></tr>
      <tr><td><kbd>↑</kbd> <kbd>↓</kbd> <kbd>Entrée</kbd></td>
          <td>Choisir et ouvrir un résultat de la palette</td></tr>
      <tr><td><kbd>g</kbd> puis <kbd>d</kbd></td><td>Salle de contrôle</td></tr>
      <tr><td><kbd>g</kbd> puis <kbd>c</kbd></td><td>Parler à 7874</td></tr>
      <tr><td><kbd>g</kbd> puis <kbd>a</kbd></td><td>Archives</td></tr>
      <tr><td><kbd>g</kbd> puis <kbd>t</kbd></td><td>Bureau de l'Empereur (tâches)</td></tr>
      <tr><td><kbd>g</kbd> puis <kbd>n</kbd></td><td>Notifications</td></tr>
    </tbody></table>
  </div>
</div>"""

SHORTCUTS_JS = """
(function(){
  var box=document.getElementById('shortcuts');
  if(!box)return;
  var closeBtn=document.getElementById('shortcuts-close');
  var opener=document.getElementById('shortcuts-open');
  var lastFocused=null,pendingG=0;
  function isOpen(){return box.classList.contains('open');}
  function setInert(on){
    document.querySelectorAll('.sidebar,.main-wrap').forEach(function(el){
      if('inert' in el)el.inert=on;});}
  function open(){
    if(isOpen())return;
    lastFocused=document.activeElement;
    box.hidden=false;box.classList.add('open');setInert(true);
    if(opener)opener.setAttribute('aria-expanded','true');
    setTimeout(function(){closeBtn.focus();},30);}
  function close(){
    if(!isOpen())return;
    box.classList.remove('open');box.hidden=true;setInert(false);
    if(opener)opener.setAttribute('aria-expanded','false');
    if(lastFocused&&lastFocused.focus)lastFocused.focus();}
  function enSaisie(el){
    if(!el)return false;
    if(el.isContentEditable)return true;
    return /INPUT|TEXTAREA|SELECT/.test(el.tagName||'');}
  var destinations={d:'/dashboard',c:'/chat',a:'/archives',
                    t:'/tasks',n:'/notifications'};
  document.addEventListener('keydown',function(e){
    var palette=document.getElementById('palette');
    if(palette&&palette.classList.contains('open'))return;
    if(isOpen()){
      if(e.key==='Escape'){e.preventDefault();close();}
      else if(e.key==='Tab'){e.preventDefault();closeBtn.focus();}
      return;}
    if(e.ctrlKey||e.metaKey||e.altKey)return;
    if(enSaisie(document.activeElement))return;
    if(e.key==='?'){e.preventDefault();open();return;}
    if(e.key==='/'){
      e.preventDefault();
      var champ=document.querySelector(
        'main input[name="q"],main input[type="search"]');
      if(champ){champ.focus();champ.select&&champ.select();}
      else{var b=document.getElementById('palette-open');
        if(b)b.click();}
      return;}
    var now=Date.now();
    if(e.key==='g'||e.key==='G'){pendingG=now;return;}
    if(pendingG&&now-pendingG<1200&&destinations[e.key]){
      var lien=document.querySelector(
        '.sidebar a[href="'+destinations[e.key]+'"]');
      pendingG=0;
      if(lien){e.preventDefault();window.location=destinations[e.key];}}
    else pendingG=0;});
  box.addEventListener('click',function(e){if(e.target===box)close();});
  if(closeBtn)closeBtn.addEventListener('click',close);
  if(opener)opener.addEventListener('click',open);
})();
"""

SW_JS = """
if('serviceWorker' in navigator){
  window.addEventListener('load',function(){
    navigator.serviceWorker.register('/sw.js').catch(function(){});
  });
}
"""

VOICE_JS = """
(function(){
  var mic=document.getElementById('voice-mic');
  var speakBtn=document.getElementById('voice-speak');
  var input=document.getElementById('chat-input');
  var form=document.getElementById('chat-form');
  var status=document.getElementById('voice-status');
  var speakOn=false;
  function say(text){
    if(!('speechSynthesis' in window))return;
    window.speechSynthesis.cancel();
    var u=new SpeechSynthesisUtterance(text);
    u.lang='fr-FR';
    var voices=window.speechSynthesis.getVoices();
    for(var i=0;i<voices.length;i++){
      if(voices[i].lang&&voices[i].lang.indexOf('fr')===0){u.voice=voices[i];break;}}
    window.speechSynthesis.speak(u);}
  window.__imperiumSpeak=function(text){if(speakOn)say(text);};
  if(speakBtn){
    if(!('speechSynthesis' in window)){
      speakBtn.disabled=true;
      if(status)status.textContent='Lecture vocale non disponible dans ce navigateur.';
    }
    speakBtn.addEventListener('click',function(){
      speakOn=!speakOn;
      speakBtn.textContent=speakOn?'🔊 Voix de 7874 : activée':'🔇 Voix de 7874 : coupée';
      if(!speakOn&&'speechSynthesis' in window)window.speechSynthesis.cancel();
      if(speakOn)say('Ordinateur Impérial 7874 en ligne. À votre service, Votre Majesté.');});}
  var Rec=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(mic){
    if(!Rec){mic.disabled=true;mic.textContent='🎙 Micro non disponible';
      if(status)status.textContent='Reconnaissance vocale non disponible dans ce navigateur (essayez Chrome ou Edge).';}
    else mic.addEventListener('click',function(){
      var rec=new Rec();rec.lang='fr-FR';rec.interimResults=false;
      mic.textContent='🎙 Écoute… parlez';
      rec.onresult=function(e){
        var text=e.results[0][0].transcript;
        if(input){input.value=text;
          form.dispatchEvent(new Event('submit',{cancelable:true}));}};
      rec.onerror=function(){
        if(status)status.textContent='Micro refusé ou inaudible. Vérifiez l\\'autorisation du navigateur.';};
      rec.onend=function(){mic.textContent='🎙 Parler à 7874';};
      rec.start();});}
})();
"""

_EMBLEM_PATHS = {
    "couronne": "M42 68 L46 50 L55 60 L60 46 L65 60 L74 50 L78 68 Z",
    "losange": "M60 40 L80 60 L60 80 L40 60 Z",
    "etoile": "M60 38 L66 54 L83 54 L69 64 L74 81 L60 71 L46 81 L51 64 L37 54 L54 54 Z",
    "aigle": "M60 42 L70 58 L88 50 L76 66 L84 78 L64 70 L60 82 L56 70 L36 78 L44 66 L32 50 L50 58 Z",
    "tour": "M46 82 V46 h7 v-6 h6 v6 h2 v-6 h6 v6 h7 v36 Z",
}


def crest_custom(initials: str = "", emblem: str = "couronne",
                 color: str = "#d4af37", css_class: str = "crest-svg") -> str:
    """Blason personnalisable : emblème SVG + initiales + couleur choisis."""
    path = _EMBLEM_PATHS.get(emblem, _EMBLEM_PATHS["couronne"])
    safe_color = color if re.fullmatch(r"#[0-9a-fA-F]{6}", color or "") \
        else "#d4af37"
    initials = "".join(ch for ch in (initials or "").upper()
                       if ch.isalnum())[:3]
    text = (f'<text x="60" y="102" text-anchor="middle" font-size="15" '
            f'font-family="Georgia,serif" font-weight="bold" '
            f'fill="{safe_color}">{esc(initials)}</text>') if initials else ""
    return f"""
<svg class="{esc(css_class)}" viewBox="0 0 120 120" role="img"
     aria-label="Blason impérial personnalisé">
  <circle cx="60" cy="60" r="54" fill="none" stroke="{safe_color}"
          stroke-width="1.5" stroke-dasharray="4 6"/>
  <rect x="30" y="30" width="60" height="60" fill="none"
        stroke="{safe_color}" stroke-width="3" transform="rotate(45 60 60)"/>
  <path d="{path}" fill="{safe_color}"/>
  {text}
</svg>"""


CONTROL_JS = """
(function(){
  var clock=document.getElementById('imperial-clock');
  function tick(){if(clock)clock.textContent=
    new Date().toLocaleTimeString('fr-FR');}
  tick();setInterval(tick,1000);
  var reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  document.querySelectorAll('[data-count]').forEach(function(el){
    var target=parseInt(el.getAttribute('data-count'),10)||0;
    if(reduced||target===0){el.textContent=target;return;}
    var start=null;
    function step(ts){if(!start)start=ts;
      var p=Math.min((ts-start)/900,1);
      el.textContent=Math.round(target*(1-Math.pow(1-p,3)));
      if(p<1)requestAnimationFrame(step);}
    requestAnimationFrame(step);});
  function refresh(){
    fetch('/control/state').then(function(r){return r.json();})
    .then(function(d){
      var box=document.getElementById('control-events');
      if(!box||!d.evenements)return;
      var html='<div class="table-wrap"><table><thead><tr><th>Date (UTC)</th>'
        +'<th>Événement</th><th>Acteur</th><th>Détail</th></tr></thead><tbody>';
      d.evenements.slice(0,8).forEach(function(e){
        var tr=document.createElement('tr');
        [e.created_at,e.event,e.actor_username||'—',e.details].forEach(
          function(v){var td=document.createElement('td');
            td.textContent=v;tr.appendChild(td);});
        html+=tr.outerHTML;});
      box.innerHTML=html+'</tbody></table></div>';})
    .catch(function(){});}
  setInterval(refresh,15000);
})();
"""


def preferences_html(user, csrf: str) -> str:
    """Thème, briefing et blason personnalisé (v2.5)."""
    themes = (("noir-or", "Noir et or (défaut)"),
              ("pourpre", "Cérémoniel pourpre"),
              ("overdrive", "OVERDRIVE rouge"),
              ("clair", "Clair impérial"),
              ("solstice", "Solstice (saisonnier, manuel)"),
              ("anniversaire", "Anniversaire du règne (saisonnier, manuel)"))
    emblems = (("couronne", "Couronne"), ("losange", "Losange"),
               ("etoile", "Étoile"), ("aigle", "Aigle"), ("tour", "Tour"))
    theme_options = "".join(
        f'<option value="{esc(v)}"{" selected" if user.theme == v else ""}>'
        f'{esc(label)}</option>' for v, label in themes)
    emblem_options = "".join(
        f'<option value="{esc(v)}"'
        f'{" selected" if user.crest_emblem == v else ""}>{esc(label)}</option>'
        for v, label in emblems)
    briefing_checked = " checked" if user.briefing_enabled else ""
    return f"""
    <div class="card u-mt-1-6rem">
      <h2>Thème, briefing et blason</h2>
      <div class="u-d-flex u-gap-1-4rem u-ai-center u-fw-wrap">
        <div class="u-w-96px u-h-96px">
          {crest_custom(user.crest_initials, user.crest_emblem, user.crest_color)}
        </div>
        <p class="sub u-flex-1 u-minw-240px">Votre blason personnalisé
        et le thème de votre salle de contrôle. Le briefing de 7874 vous
        accueille à la connexion avec les événements depuis votre dernière
        visite.</p>
      </div>
      <form method="post" action="/account/preferences">
        <input type="hidden" name="csrf" value="{esc(csrf)}">
        <label>Thème</label><select name="theme">{theme_options}</select>
        <label>Emblème du blason</label>
        <select name="crest_emblem">{emblem_options}</select>
        <label>Initiales du blason (3 caractères max)</label>
        <input name="crest_initials" maxlength="3"
               value="{esc(user.crest_initials)}" placeholder="LC">
        <label>Couleur du blason</label>
        <input name="crest_color" type="color" value="{esc(user.crest_color)}"
               class="u-h-52px u-p-0-3rem">
        <label class="switch u-mt-1-1rem">
          <input type="checkbox" name="briefing_enabled" value="1"{briefing_checked}>
          Briefing de 7874 à la connexion
        </label>
        <p class="u-mt-1-2rem"><button class="btn" type="submit">
        Enregistrer mes préférences</button></p>
      </form>
    </div>"""
