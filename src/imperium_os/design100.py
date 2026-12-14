"""Design system V10 d'IMPERIUM OS — refonte graphique totale.

Direction : les codes des grands logiciels modernes (Linear,
Raycast, Notion, Arc) traduits en impérial — obsidienne profonde,
or liquide en accent, verre dépoli, coins très arrondis, ombres
douces et profondes, micro-interactions au survol, typographie
respirante. Le CSS100 surcharge les générations précédentes sans
les casser : mêmes classes, nouvelle peau. Quatre thèmes V10
(Obsidienne, Ivoire clair, Émeraude, Saphir) scopés aux pages V10,
préférences d'accessibilité (texte, mouvement, contraste).

Graphiques SVG serveur sur données réelles : courbes, barres,
anneaux — attributs de présentation uniquement, aucun ``style=``
(CSP stricte), équivalent texte pour les lecteurs d'écran.
"""
from __future__ import annotations

import math

import html as _html


def esc(value) -> str:
    """Échappement HTML (copie locale anti-cycle d'import)."""
    return _html.escape(str(value), quote=True)

CSS100 = """
/* ===== IMPERIUM OS V10 — refonte graphique totale ===== */
:root{--v10-or:#e3c565;--v10-or2:#b8912f;--v10-rayon:18px;
--v10-ombre:0 18px 50px rgba(0,0,0,.45),0 2px 10px rgba(0,0,0,.35);
--v10-verre:linear-gradient(160deg,rgba(255,255,255,.07),rgba(255,255,255,.02));
--v10-bord:1px solid rgba(227,197,101,.18)}
html{scroll-behavior:smooth}
body{background:
 radial-gradient(1100px 600px at 85% -10%,rgba(227,197,101,.14),transparent 60%),
 radial-gradient(900px 700px at -10% 110%,rgba(70,90,200,.12),transparent 60%),
 linear-gradient(180deg,#0a0b13,#07080f 40%,#05060b)!important;
 color:#ece7d9;font-family:"Segoe UI",system-ui,-apple-system,Roboto,"Helvetica Neue",Arial,sans-serif;
 letter-spacing:.01em}
::selection{background:rgba(227,197,101,.35)}
::-webkit-scrollbar{width:11px;height:11px}
::-webkit-scrollbar-thumb{background:linear-gradient(#8a6d2a,#5c4718);
 border-radius:8px;border:2px solid #0a0b13}
::-webkit-scrollbar-track{background:transparent}
.sidebar{background:linear-gradient(180deg,rgba(20,21,34,.92),rgba(10,11,19,.96))!important;
 backdrop-filter:blur(18px);border-right:var(--v10-bord);
 box-shadow:24px 0 60px rgba(0,0,0,.35)}
.brand-name{font-size:1.25rem;letter-spacing:.14em}
.brand-sub{letter-spacing:.42em;color:var(--v10-or)}
.nav-section{color:#9a8f6d;letter-spacing:.34em;margin-top:1.1rem}
.navlink{border-radius:12px;padding:.58rem .8rem;margin:.12rem .35rem;
 transition:background .18s ease,transform .18s ease,color .18s ease}
.navlink:hover{background:rgba(227,197,101,.10);transform:translateX(3px)}
.navlink.active{background:linear-gradient(90deg,rgba(227,197,101,.24),rgba(227,197,101,.05));
 color:#ffe9a8;box-shadow:inset 2px 0 0 var(--v10-or)}
.main-wrap{max-width:1440px;margin:0 auto;padding:0 clamp(.8rem,2.5vw,2.4rem)}
main{padding-top:1.4rem}
h1{font-size:clamp(1.9rem,3.4vw,2.9rem);line-height:1.08;letter-spacing:-.01em}
h2{letter-spacing:.01em}
.kicker,.v80-kicker{color:var(--v10-or);letter-spacing:.36em;text-transform:uppercase}
.card,.v80-card,.login-card{background:var(--v10-verre)!important;
 border:var(--v10-bord)!important;border-radius:var(--v10-rayon)!important;
 box-shadow:var(--v10-ombre);backdrop-filter:blur(14px);
 transition:transform .22s ease,box-shadow .22s ease,border-color .22s ease}
.card:hover,.v80-card-hover:hover{transform:translateY(-4px);
 border-color:rgba(227,197,101,.45)!important;
 box-shadow:0 26px 60px rgba(0,0,0,.55),0 0 0 1px rgba(227,197,101,.12)}
.btn,.v80-btn{border-radius:999px!important;padding:.62rem 1.25rem;
 font-weight:650;letter-spacing:.02em;transition:transform .16s ease,box-shadow .16s ease,filter .16s ease}
.btn:hover,.v80-btn:hover{transform:translateY(-2px);filter:brightness(1.08)}
.btn:not(.ghost),.v80-btn-or{background:linear-gradient(135deg,#f0d47c,#c9a13b 55%,#9a741f)!important;
 color:#1c1503!important;border:none;box-shadow:0 10px 26px rgba(201,161,59,.35)}
.btn.ghost,.v80-btn-verre{background:rgba(255,255,255,.06)!important;
 border:1px solid rgba(227,197,101,.35)!important;color:#f3e9c8!important}
input,select,textarea{background:rgba(8,9,16,.72)!important;color:#f2ecd9!important;
 border:1px solid rgba(227,197,101,.28)!important;border-radius:12px!important;
 padding:.62rem .8rem;transition:border-color .16s ease,box-shadow .16s ease}
input:focus,select:focus,textarea:focus{outline:none;
 border-color:var(--v10-or)!important;box-shadow:0 0 0 4px rgba(227,197,101,.18)}
label{font-weight:600;color:#d8cfb2}
table{border-collapse:separate;border-spacing:0;width:100%}
th{color:var(--v10-or);letter-spacing:.08em;text-transform:uppercase;font-size:.78rem;
 border-bottom:1px solid rgba(227,197,101,.35);padding:.7rem .8rem;text-align:left}
td{padding:.65rem .8rem;border-bottom:1px solid rgba(255,255,255,.06)}
tr:hover td{background:rgba(227,197,101,.05)}
.alert,.v80-alerte{border-radius:14px;border:var(--v10-bord);
 background:rgba(255,255,255,.05);padding:.9rem 1.1rem}
a{color:#f0d47c}
a:hover{color:#ffe9a8}
footer{opacity:.75;padding:2rem 0}
:focus-visible{outline:3px solid rgba(227,197,101,.75);outline-offset:2px;border-radius:8px}
/* --- composants V10 --- */
.v10-hero{position:relative;overflow:hidden;border-radius:26px;
 padding:clamp(1.8rem,4vw,3.4rem);border:var(--v10-bord);
 background:radial-gradient(800px 420px at 80% -20%,rgba(227,197,101,.28),transparent 60%),
 radial-gradient(600px 500px at 0% 120%,rgba(80,100,220,.20),transparent 60%),
 linear-gradient(150deg,#141527,#0a0b15 70%);box-shadow:var(--v10-ombre)}
.v10-hero h1{font-size:clamp(2.2rem,5vw,4rem);margin:.4rem 0}
.v10-or{background:linear-gradient(92deg,#f7e08a,#c9a13b 55%,#f0d47c);
 -webkit-background-clip:text;background-clip:text;color:transparent}
.v10-lead{font-size:1.08rem;line-height:1.65;color:#cfc7ab;max-width:46rem}
.v10-grille{display:grid;gap:1.1rem;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));margin:1.2rem 0}
.v10-grille-2{display:grid;gap:1.1rem;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));margin:1.2rem 0}
.v10-kpi{padding:1.2rem 1.3rem}
.v10-kpi .valeur{font-size:2.3rem;font-weight:800;line-height:1;
 background:linear-gradient(92deg,#fff3cf,#e3c565);-webkit-background-clip:text;
 background-clip:text;color:transparent}
.v10-kpi .libelle{color:#a99e7c;letter-spacing:.18em;text-transform:uppercase;font-size:.75rem;margin-top:.45rem}
.v10-kpi .note{color:#cfc7ab;margin-top:.4rem;line-height:1.5}
.v10-module{padding:1.15rem 1.25rem;display:flex;flex-direction:column;gap:.45rem}
.v10-module h3{margin:0;font-size:1.12rem}
.v10-module p{color:#c9c0a2;line-height:1.55;margin:0;flex:1}
.v10-module .meta{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center}
.v10-badge{display:inline-block;padding:.18rem .6rem;border-radius:999px;
 font-size:.78rem;font-weight:700;border:1px solid rgba(227,197,101,.4);
 background:rgba(227,197,101,.10);color:#ffe9a8}
.v10-badge.ok{border-color:rgba(90,200,140,.5);background:rgba(90,200,140,.12);color:#b9f2d2}
.v10-badge.warn{border-color:rgba(240,180,80,.55);background:rgba(240,180,80,.12);color:#ffe1ae}
.v10-badge.err{border-color:rgba(240,100,100,.55);background:rgba(240,100,100,.12);color:#ffc4c4}
.v10-badge.info{border-color:rgba(120,160,255,.5);background:rgba(120,160,255,.12);color:#c9dcff}
.v10-actions{display:flex;gap:.7rem;flex-wrap:wrap;margin:1rem 0}
.v10-form{display:grid;gap:.8rem;grid-template-columns:repeat(auto-fit,minmax(200px,1fr))}
.v10-form .plein{grid-column:1/-1}
.v10-outil{padding:1.3rem}
.v10-resultat{font-size:1.05rem;line-height:1.8}
.v10-resultat b{color:#ffe9a8}
.v10-kanban{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(240px,1fr))}
.v10-colonne{padding:1rem;min-height:180px}
.v10-carte-item{padding:.8rem .9rem;margin:.6rem 0;border-radius:14px;
 background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.09)}
.v10-carte-item h4{margin:.1rem 0 .3rem}
.v10-matrice{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(280px,1fr))}
.v10-cal{display:grid;gap:.6rem;grid-template-columns:repeat(auto-fill,minmax(150px,1fr))}
.v10-jour{padding:.8rem;min-height:110px}
.v10-jour.aujourdhui{border-color:var(--v10-or)!important;
 box-shadow:0 0 0 1px rgba(227,197,101,.4),var(--v10-ombre)}
.v10-jour .num{font-weight:800;font-size:1.15rem;color:#ffe9a8}
.v10-chart{width:100%;height:auto;display:block}
.v10-chart text{fill:#cfc7ab;font-size:11px}
.v10-sr{position:absolute;width:1px;height:1px;overflow:hidden;
 clip:rect(0 0 0 0);white-space:nowrap}
.v10-densite-compacte .v10-carte-item{padding:.45rem .6rem;margin:.35rem 0}
.v10-densite-compacte .v10-module{padding:.7rem .85rem}
.v10-densite-compacte td{padding:.35rem .6rem}
.v10-texte-grand{font-size:1.12rem}
.v10-texte-tres-grand{font-size:1.28rem}
.v10-contraste{filter:contrast(1.18)}
.v10-mouvement-reduit *{transition:none!important;animation:none!important}
.v10-theme-ivoire{background:linear-gradient(180deg,#f6f1e3,#efe6d0);
 color:#2a2110;border-radius:22px;padding:1rem}
.v10-theme-ivoire .card,.v10-theme-ivoire .v80-card{background:#fffdf6!important;
 color:#2a2110;border-color:rgba(140,110,40,.35)!important}
.v10-theme-ivoire p,.v10-theme-ivoire .v10-lead{color:#4c3f22}
.v10-theme-emeraude{background:radial-gradient(800px 500px at 85% -10%,rgba(60,220,160,.18),transparent 60%),linear-gradient(160deg,#06231a,#04150f);border-radius:22px;padding:1rem}
.v10-theme-saphir{background:radial-gradient(800px 500px at 85% -10%,rgba(90,140,255,.22),transparent 60%),linear-gradient(160deg,#0a1430,#050a1c);border-radius:22px;padding:1rem}

/* --- effets spéciaux V10 : animations & transitions --- */
@keyframes v10-entree{from{opacity:0;transform:translateY(22px) scale(.985)}
 to{opacity:1;transform:none}}
@keyframes v10-or-liquide{0%{background-position:0% 50%}
 50%{background-position:100% 50%}100%{background-position:0% 50%}}
@keyframes v10-particules{0%{transform:translateY(0) rotate(0deg);opacity:.9}
 50%{opacity:.35}100%{transform:translateY(-46px) rotate(180deg);opacity:.9}}
@keyframes v10-halo{0%,100%{box-shadow:0 0 0 0 rgba(227,197,101,.0)}
 50%{box-shadow:0 0 42px 4px rgba(227,197,101,.22)}}
@keyframes v10-briller{from{transform:translateX(-130%) skewX(-18deg)}
 to{transform:translateX(230%) skewX(-18deg)}}
@keyframes v10-flotter{0%,100%{transform:translateY(0)}
 50%{transform:translateY(-7px)}}
main>*{animation:v10-entree .65s cubic-bezier(.22,.9,.3,1) both}
main>*:nth-child(2){animation-delay:.06s}
main>*:nth-child(3){animation-delay:.12s}
main>*:nth-child(4){animation-delay:.18s}
main>*:nth-child(5){animation-delay:.24s}
main>*:nth-child(n+6){animation-delay:.3s}
.v10-or{background-size:220% auto;animation:v10-or-liquide 7s ease infinite}
.v10-hero::before{content:"";position:absolute;inset:0;pointer-events:none;
 background-image:radial-gradient(2px 2px at 12% 78%,rgba(240,212,124,.95),transparent 60%),
 radial-gradient(1.6px 1.6px at 28% 62%,rgba(240,212,124,.8),transparent 60%),
 radial-gradient(2.4px 2.4px at 46% 84%,rgba(255,233,168,.9),transparent 60%),
 radial-gradient(1.5px 1.5px at 63% 70%,rgba(240,212,124,.75),transparent 60%),
 radial-gradient(2px 2px at 79% 88%,rgba(255,233,168,.95),transparent 60%),
 radial-gradient(1.7px 1.7px at 91% 58%,rgba(240,212,124,.8),transparent 60%);
 animation:v10-particules 9s ease-in-out infinite alternate}
.v10-hero::after{content:"";position:absolute;inset:-40% -20%;pointer-events:none;
 background:linear-gradient(105deg,transparent 42%,rgba(255,240,190,.10) 50%,transparent 58%);
 animation:v10-briller 8s ease-in-out infinite}
.v10-hero>*{position:relative;z-index:1}
.card,.v80-card{position:relative;overflow:hidden}
.card::after,.v80-card::after{content:"";position:absolute;top:0;bottom:0;
 width:45%;left:0;pointer-events:none;
 background:linear-gradient(100deg,transparent,rgba(255,240,190,.09),transparent);
 transform:translateX(-140%) skewX(-18deg)}
.card:hover::after,.v80-card:hover::after{animation:v10-briller 1.1s ease}
.v10-kpi .valeur{animation:v10-flotter 6s ease-in-out infinite}
.btn:not(.ghost),.v80-btn-or{animation:v10-halo 5s ease-in-out infinite}
.navlink{position:relative}
.navlink::after{content:"";position:absolute;left:14px;right:14px;bottom:4px;
 height:2px;border-radius:2px;background:linear-gradient(90deg,#f0d47c,transparent);
 transform:scaleX(0);transform-origin:left;transition:transform .3s ease}
.navlink:hover::after,.navlink.active::after{transform:scaleX(1)}
.v10-reveal{opacity:0;transform:translateY(26px);
 transition:opacity .7s ease,transform .7s cubic-bezier(.22,.9,.3,1)}
.v10-reveal.visible{opacity:1;transform:none}
.v10-badge{transition:transform .18s ease}
.v10-badge:hover{transform:translateY(-2px) scale(1.04)}
details{transition:all .3s ease}
@media (prefers-reduced-motion:reduce){
 main>*,.v10-or,.v10-hero::before,.v10-hero::after,.v10-kpi .valeur,
 .btn:not(.ghost),.v80-btn-or{animation:none!important}
 .v10-reveal{opacity:1;transform:none;transition:none}}
@media (max-width:820px){.v10-hero{padding:1.4rem}.main-wrap{padding:0 .7rem}}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
@media print{.sidebar,footer,.v10-actions{display:none!important}
 body{background:#fff!important;color:#111}.card,.v80-card{box-shadow:none}}
"""


def _finite(value) -> float:
    """Nombre fini borné pour la géométrie SVG."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return max(-1e9, min(1e9, number)) if math.isfinite(number) else 0.0


def chart_bars(title, series, width=720, height=260) -> str:
    """Histogramme SVG serveur, données réelles, texte équivalent."""
    data = [(str(label)[:18], _finite(value))
            for label, value in list(series or [])[:31]]
    if not data:
        return f"<p>Aucune donnée pour « {esc(title)} » pour le moment.</p>"
    peak = max([abs(v) for _l, v in data] + [1.0])
    plot_h, base = height - 56, height - 34
    slot = (width - 24) / len(data)
    bars, labels = [], []
    for i, (label, value) in enumerate(data):
        h = max(2.0, abs(value) / peak * plot_h)
        x = 12 + i * slot + slot * 0.16
        bars.append(
            f'<rect x="{x:.1f}" y="{base - h:.1f}" '
            f'width="{slot * 0.68:.1f}" height="{h:.1f}" rx="5" '
            f'fill="url(#v10gold)"><title>{esc(label)} : '
            f'{esc(format(value, 'g'))}</title></rect>')
        if len(data) <= 14 or i % 3 == 0:
            labels.append(
                f'<text x="{x + slot * 0.34:.1f}" y="{height - 12}" '
                f'text-anchor="middle">{esc(label)}</text>')
    desc = ", ".join(f"{label} : {value:g}" for label, value in data)
    return (
        f'<svg class="v10-chart" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{esc(title)}">'
        f"<title>{esc(title)}</title><desc>{esc(desc)}</desc>"
        '<defs><linearGradient id="v10gold" x1="0" y1="0" x2="0" '
        'y2="1"><stop offset="0" stop-color="#f0d47c"/>'
        '<stop offset="1" stop-color="#9a741f"/></linearGradient></defs>'
        f'<line x1="12" y1="{base}" x2="{width - 12}" y2="{base}" '
        'stroke="rgba(227,197,101,.4)"/>'
        + "".join(bars) + "".join(labels) + "</svg>")


def chart_line(title, series, width=720, height=260) -> str:
    """Courbe SVG serveur avec aire dorée, données réelles."""
    data = [(str(label)[:18], _finite(value))
            for label, value in list(series or [])[:62]]
    if len(data) < 2:
        return chart_bars(title, data, width, height)
    peak = max([abs(v) for _l, v in data] + [1.0])
    plot_h, base = height - 56, height - 34
    step = (width - 48) / (len(data) - 1)
    points = [(24 + i * step, base - abs(v) / peak * plot_h)
              for i, (_l, v) in enumerate(data)]
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    area = (f"M{points[0][0]:.1f},{base} "
            + " ".join(f"L{x:.1f},{y:.1f}" for x, y in points)
            + f" L{points[-1][0]:.1f},{base} Z")
    dots = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="#f0d47c">'
        f"<title>{esc(data[i][0])} : {esc(format(data[i][1], 'g'))}</title>"
        "</circle>"
        for i, (x, y) in enumerate(points)
        if len(data) <= 31 or i % 2 == 0)
    labels = "".join(
        f'<text x="{points[i][0]:.1f}" y="{height - 12}" '
        f'text-anchor="middle">{esc(data[i][0])}</text>'
        for i in range(0, len(data), max(1, len(data) // 8)))
    desc = ", ".join(f"{label} : {value:g}" for label, value in data)
    return (
        f'<svg class="v10-chart" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{esc(title)}">'
        f"<title>{esc(title)}</title><desc>{esc(desc)}</desc>"
        f'<path d="{area}" fill="rgba(227,197,101,.16)"/>'
        f'<polyline points="{poly}" fill="none" stroke="#e3c565" '
        'stroke-width="3" stroke-linejoin="round" '
        'stroke-linecap="round"/>'
        + dots + labels + "</svg>")


def chart_donut(title, series, size=260) -> str:
    """Anneau de répartition SVG, légende texte à côté."""
    data = [(str(label)[:28], max(0.0, _finite(value)))
            for label, value in list(series or [])[:8]
            if _finite(value) > 0]
    total = sum(v for _l, v in data)
    if not data or total <= 0:
        return f"<p>Aucune donnée pour « {esc(title)} » pour le moment.</p>"
    colors = ("#e3c565", "#7ea6ff", "#5ac88c", "#f0b450", "#e06c9f",
              "#9a7eff", "#4fd1c5", "#f08a5d")
    radius, centre = 92, size // 2
    circumference = 2 * math.pi * radius
    offset, segments, legend = 0.0, [], []
    for i, (label, value) in enumerate(data):
        fraction = value / total
        dash = fraction * circumference
        segments.append(
            f'<circle cx="{centre}" cy="{centre}" r="{radius}" '
            f'fill="none" stroke="{colors[i % len(colors)]}" '
            f'stroke-width="30" stroke-dasharray="{dash:.1f} '
            f'{circumference - dash:.1f}" '
            f'stroke-dashoffset="{-offset:.1f}" '
            f'transform="rotate(-90 {centre} {centre})">'
            f"<title>{esc(label)} : {esc(format(value, 'g'))} "
            f"({fraction * 100:.0f} %)</title></circle>")
        legend.append(
            f'<li><span class="v10-badge">{esc(label)}</span> '
            f"{esc(format(value, 'g'))} ({fraction * 100:.0f} %)</li>")
        offset += dash
    return (
        f'<svg class="v10-chart" viewBox="0 0 {size} {size}" '
        f'role="img" aria-label="{esc(title)}">'
        f"<title>{esc(title)}</title>"
        + "".join(segments)
        + f'<text x="{centre}" y="{centre}" text-anchor="middle" '
          f'font-size="30" font-weight="800" fill="#ffe9a8">'
          f"{esc(format(total, 'g'))}</text></svg>"
        f"<ul>{''.join(legend)}</ul>")


def kpi_card(label, value, note="") -> str:
    """Carte indicateur V10 : grande valeur dorée, libellé, note."""
    return (f'<article class="v80-card v10-kpi">'
            f'<div class="valeur">{esc(value)}</div>'
            f'<div class="libelle">{esc(label)}</div>'
            + (f'<p class="note">{esc(note)}</p>' if note else "")
            + "</article>")


EFFETS_JS = """
(function(){
  var reduire = document.querySelector('.v10-mouvement-reduit');
  if (reduire) { return; }
  var observateur = ('IntersectionObserver' in window)
    ? new IntersectionObserver(function(entrees){
        entrees.forEach(function(e){
          if (e.isIntersecting) {
            e.target.classList.add('visible');
            observateur.unobserve(e.target);
          }
        });
      }, {threshold: 0.12})
    : null;
  document.querySelectorAll('.v10-reveal').forEach(function(el){
    if (observateur) { observateur.observe(el); }
    else { el.classList.add('visible'); }
  });
  document.addEventListener('keydown', function(e){
    if (e.metaKey || e.ctrlKey || e.altKey) { return; }
    var cible = e.target;
    if (cible && (cible.tagName === 'INPUT' ||
        cible.tagName === 'TEXTAREA' || cible.tagName === 'SELECT' ||
        cible.isContentEditable)) { return; }
    var routes = {a: '/v10/aujourdhui', m: '/v10/modules',
      o: '/v10/outils', g: '/v10/graphiques',
      f: '/v10/flashcards', c: '/v10/calendrier'};
    if (e.key === '/') {
      e.preventDefault();
      window.location.href = '/v10/recherche';
    } else if (routes[e.key]) {
      window.location.href = routes[e.key];
    }
  });
  document.querySelectorAll('.v10-kpi .valeur').forEach(function(el){
    var cible = parseFloat(String(el.textContent).replace(/[^0-9.,-]/g,'')
      .replace(',', '.'));
    if (!isFinite(cible) || cible <= 0 || cible > 100000) { return; }
    var debut = null, duree = 900;
    function pas(t){
      if (!debut) { debut = t; }
      var p = Math.min(1, (t - debut) / duree);
      var valeur = cible * (1 - Math.pow(1 - p, 3));
      el.textContent = (Math.round(valeur * 10) / 10)
        .toLocaleString('fr-FR');
      if (p < 1) { requestAnimationFrame(pas); }
    }
    requestAnimationFrame(pas);
  });
})();
"""
