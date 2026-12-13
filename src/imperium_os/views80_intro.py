"""IMPERIUM OS V8 — intro d'allumage cinématique et écrans d'entrée.

Module autonome (bibliothèque standard uniquement, aucune ressource
externe) livré pour intégration par le coordinateur : il ne modifie
aucune vue existante. Il fournit :

- ``intro_overlay_v8`` : séquence d'allumage (~3,6 s, skippable au
  clic et au clavier, jamais bloquante sans JavaScript, supprimée
  d'emblée si ``prefers-reduced-motion``) ;
- ``login_page_v8`` : écran de connexion refondu, champs et CSRF
  strictement identiques au formulaire actuel (``csrf``,
  ``username``, ``password``, action ``/login``, bouton WebAuthn
  ``webauthn-login-btn`` / statut ``webauthn-login-status``) ;
- ``setup_page_v8`` : écran cérémoniel « Fonder l'Empire »
  (``csrf``, ``username``, ``display_name``, ``password``,
  ``password2``, action ``/setup``) ;
- ``auth_page_v8`` : signature compatible avec ``views.auth_page``
  pour un remplacement en une ligne côté ``web.py``.

CSP : aucun attribut de style, aucun gestionnaire inline, aucune
source externe. Le CSS et le JS sont émis en éléments ``<style nonce="__IMPERIUM_CSP_NONCE__">`` /
``<script nonce="__IMPERIUM_CSP_NONCE__">`` nus : ``web.py`` (``send_html``) injecte le nonce CSP
par réponse via ``security.apply_csp_nonce`` et la politique servie
ne contient aucun ``'unsafe-inline'`` (voir
``docs/DESIGN_INTRO_V8.md``). Tout contenu dynamique est échappé.

Performance : les animations CSS ne portent que sur ``transform``
et ``opacity`` (vérifié par ``tests/test_v8_intro.py``) ; les
particules de poussière d'or sont un canvas 2D plafonné (90 points,
DPR 1, pause si l'onglet est masqué, arrêt à la fin de l'intro).
Le son éventuel est synthétisé en WebAudio, désactivé par défaut et
déclenché uniquement par un bouton explicite : aucun autoplay.

En clair : la porte d'entrée — l'allumage cinématique, puis connexion, fondation et double authentification.
"""
from __future__ import annotations

import html
from urllib.parse import quote

INTRO_DURATION_MS = 3600          # avant fondu de sortie (~3-4 s)
INTRO_FADE_MS = 600

# -- Thèmes -----------------------------------------------------------------
# Variables CSS --i8-* par thème. Les blocs CSS sont générés depuis
# ces valeurs : ce que les tests de contraste mesurent est exactement
# ce qui est servi. Tous les couples texte/fond visent AAA (>= 7:1).
THEME_VARS: dict[str, dict[str, str]] = {
    "noir-or": {
        "--i8-bg": "#030308", "--i8-bg2": "#0a0c1a",
        "--i8-surface": "#0d0f1c", "--i8-surface2": "#141830",
        "--i8-text": "#f7f2df", "--i8-muted": "#ccd2e4",
        "--i8-accent": "#e8c766", "--i8-accent2": "#fff0b3",
        "--i8-on-accent": "#1a1200", "--i8-danger": "#ffa3ab",
        "--i8-ok": "#7df0bc", "--i8-line": "#8a6d1f",
        "--i8-glow": "rgba(232,199,102,.55)",
    },
    "pourpre": {
        "--i8-bg": "#0d0418", "--i8-bg2": "#1a0b30",
        "--i8-surface": "#1c0f30", "--i8-surface2": "#281647",
        "--i8-text": "#f6efff", "--i8-muted": "#d8ccf2",
        "--i8-accent": "#e8c766", "--i8-accent2": "#e6c8ff",
        "--i8-on-accent": "#1a1200", "--i8-danger": "#ffa3ab",
        "--i8-ok": "#7df0bc", "--i8-line": "#7a5aa8",
        "--i8-glow": "rgba(190,140,255,.55)",
    },
    "clair": {  # ivoire
        "--i8-bg": "#f7f1de", "--i8-bg2": "#efe4c8",
        "--i8-surface": "#fffdf4", "--i8-surface2": "#fbf3da",
        "--i8-text": "#241c08", "--i8-muted": "#463b1e",
        "--i8-accent": "#54400c", "--i8-accent2": "#45340a",
        "--i8-on-accent": "#fff8e0", "--i8-danger": "#7d1620",
        "--i8-ok": "#084a2e", "--i8-line": "#8a6d1f",
        "--i8-glow": "rgba(138,109,31,.45)",
    },
    "overdrive": {
        "--i8-bg": "#0a0205", "--i8-bg2": "#1c050c",
        "--i8-surface": "#1c060c", "--i8-surface2": "#2b0b12",
        "--i8-text": "#fff1f2", "--i8-muted": "#eecdd2",
        "--i8-accent": "#ff9aa5", "--i8-accent2": "#ffd166",
        "--i8-on-accent": "#2a0006", "--i8-danger": "#ffb3ba",
        "--i8-ok": "#7df0bc", "--i8-line": "#9c4453",
        "--i8-glow": "rgba(255,90,110,.55)",
    },
}
THEMES = tuple(THEME_VARS)
DEFAULT_THEME = "noir-or"


def esc(value) -> str:
    """Échappe une valeur pour l'insérer sans risque dans du HTML."""
    return html.escape("" if value is None else str(value), quote=True)


def _theme(theme: str) -> str:
    """Thème validé contre la liste blanche (jamais interpolé brut)."""
    return theme if isinstance(theme, str) and theme in THEME_VARS \
        else DEFAULT_THEME


def _safe_action(action, default: str) -> str:
    """Action de formulaire interne stricte (jamais javascript:)."""
    text = str(action or "")
    if text.startswith("/") and not text.startswith(("//", "/\\")) \
            and not any(c in text for c in ' \t\r\n"\'<>\\'):
        return text
    return default


_FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>"
    "<rect width='64' height='64' rx='14' fill='#030308'/>"
    "<rect x='17' y='17' width='30' height='30' fill='none' "
    "stroke='#e8c766' stroke-width='4' transform='rotate(45 32 32)'/>"
    "<circle cx='32' cy='32' r='6' fill='#fff0b3'/></svg>")
FAVICON = "data:image/svg+xml," + quote(_FAVICON_SVG, safe="")


def crest_svg_v8(css_class: str = "i8-crest", uid: str = "crest",
                 decorative: bool = False) -> str:
    """Blason impérial original V8, dessiné en SVG inline.

    Anneaux concentriques, douze rayons, double losange, couronne à
    trois pointes gemmées, étoile à quatre branches et arcs de
    laurier. L'« allumage » est une chorégraphie transform/opacity
    (échelle, rotation, fondu) : aucun tracé animé coûteux.
    """
    rays = "".join(
        f'<g transform="rotate({angle} 120 120)">'
        f'<line class="i8-ray" x1="120" y1="10" x2="120" y2="24"/>'
        f"</g>"
        for angle in range(0, 360, 30))
    uid = "".join(c for c in str(uid or "")
                  if c.isalnum() or c in "-_") or "crest"
    a11y = ('aria-hidden="true" focusable="false"' if decorative
            else 'role="img" aria-label="Blason impérial"')
    return f"""
<svg class="{esc(css_class)}" viewBox="0 0 240 240" {a11y}>
  <defs>
    <linearGradient id="i8-gold-{uid}" x1="0" y1="0" x2="0" y2="1">
      <stop class="i8-stop-hi" offset="0"/>
      <stop class="i8-stop-lo" offset="1"/>
    </linearGradient>
  </defs>
  <g class="i8-rays" aria-hidden="true">{rays}</g>
  <circle class="i8-ring i8-ring-out" cx="120" cy="120" r="108"/>
  <circle class="i8-ring i8-ring-in" cx="120" cy="120" r="96"/>
  <path class="i8-laurel" d="M52 176 A84 84 0 0 1 52 64"/>
  <path class="i8-laurel" d="M188 176 A84 84 0 0 0 188 64"/>
  <polygon class="i8-diamond" stroke="url(#i8-gold-{uid})"
           points="120,36 204,120 120,204 36,120"/>
  <polygon class="i8-diamond i8-diamond-in" stroke="url(#i8-gold-{uid})"
           points="120,52 188,120 120,188 52,120"/>
  <path class="i8-crown" fill="url(#i8-gold-{uid})"
        d="M76 140 L87 94 L108 118 L120 84 L132 118 L153 94 L164 140 Z"/>
  <rect class="i8-crown-band" x="76" y="144" width="88" height="7" rx="2"/>
  <circle class="i8-gem" cx="87" cy="104" r="4"/>
  <circle class="i8-gem" cx="120" cy="96" r="5"/>
  <circle class="i8-gem" cx="153" cy="104" r="4"/>
  <path class="i8-star"
        d="M120 158 L126 172 L140 178 L126 184 L120 198 L114 184 L100 178 L114 172 Z"/>
</svg>"""


def _theme_css() -> str:
    blocks = []
    for name, variables in THEME_VARS.items():
        decls = ";".join(f"{k}:{v}" for k, v in variables.items())
        blocks.append(f'.i8[data-i8-theme="{name}"]{{{decls}}}')
    return "\n".join(blocks)


CSS_INTRO_V8 = _theme_css() + """
/* ===== IMPERIUM OS V8 — écrans d'entrée ===== */
.i8{--i8-serif:Georgia,"Palatino Linotype","Times New Roman",serif;
 --i8-sans:"Segoe UI",system-ui,-apple-system,Roboto,Helvetica,Arial,sans-serif;
 --i8-mono:"Cascadia Mono",Consolas,"SF Mono",monospace;
 color:var(--i8-text);font-family:var(--i8-sans)}
.i8 *{box-sizing:border-box}
.i8-sr{position:absolute;width:1px;height:1px;overflow:hidden;
 clip:rect(0 0 0 0);white-space:nowrap}
.i8-skip-link{position:absolute;left:-9999px;top:0;z-index:120;
 background:var(--i8-accent);color:var(--i8-on-accent);
 padding:.7rem 1.2rem;font-weight:800;border-radius:0 0 12px 0}
.i8-skip-link:focus{left:0}
.i8 :focus-visible{outline:3px solid var(--i8-accent2);
 outline-offset:3px;border-radius:6px}
.i8-gold{color:var(--i8-accent)}

/* ---- blason ---- */
.i8-crest{color:var(--i8-accent);overflow:visible}
.i8-stop-hi{stop-color:var(--i8-accent2)}
.i8-stop-lo{stop-color:var(--i8-accent)}
.i8-ring{fill:none;stroke:currentColor;transform-box:fill-box;
 transform-origin:center}
.i8-ring-out{stroke-width:1.4;stroke-dasharray:3 7;opacity:.75}
.i8-ring-in{stroke-width:1;opacity:.45}
.i8-ray{stroke:currentColor;stroke-width:2.4;stroke-linecap:round;
 opacity:.8;transform-box:fill-box;transform-origin:center bottom}
.i8-laurel{fill:none;stroke:currentColor;stroke-width:2;
 stroke-linecap:round;stroke-dasharray:1 6;opacity:.65;
 transform-box:fill-box;transform-origin:center}
.i8-diamond{fill:none;stroke-width:3;
 transform-box:fill-box;transform-origin:center}
.i8-diamond-in{stroke-width:1.2;opacity:.7}
.i8-crown{transform-box:fill-box;transform-origin:center}
.i8-crown-band{fill:currentColor;transform-box:fill-box;
 transform-origin:center}
.i8-gem{fill:var(--i8-bg);stroke:currentColor;stroke-width:1.4;
 transform-box:fill-box;transform-origin:center}
.i8-star{fill:var(--i8-accent2);transform-box:fill-box;transform-origin:center}

/* ---- intro d'allumage ---- */
/* Masquée par défaut : sans JavaScript elle n'apparaît jamais et ne
   bloque donc jamais le formulaire. Le JS l'allume (classe i8-on). */
.i8-intro{display:none}
.i8-intro.i8-on{position:fixed;inset:0;z-index:110;display:flex;
 flex-direction:column;align-items:center;justify-content:center;
 text-align:center;overflow-x:hidden;overflow-y:auto;padding:2rem 1.2rem 6rem;
 background:
  radial-gradient(900px 560px at 50% 40%,var(--i8-bg2) 0,transparent 68%),
  radial-gradient(1400px 900px at 50% 115%,var(--i8-bg2) 0,transparent 60%),
  var(--i8-bg);
 transition:opacity .6s ease}
.i8-intro.i8-done{opacity:0;pointer-events:none}
.i8-dust{position:absolute;inset:0;width:100%;height:100%}
.i8-vignette{position:absolute;inset:0;pointer-events:none;
 background:radial-gradient(ellipse at center,transparent 52%,
  rgba(0,0,0,.55) 100%)}
.i8[data-i8-theme="clair"] .i8-vignette{
 background:radial-gradient(ellipse at center,transparent 55%,
  rgba(84,64,12,.28) 100%)}
.i8-stage{position:relative;display:flex;flex-direction:column;
 align-items:center;gap:1.15rem;max-width:56rem}
.i8-halo-wrap{position:relative;width:min(300px,62vw);aspect-ratio:1;
 display:grid;place-items:center}
.i8-halo{position:absolute;inset:-16%;border-radius:50%;pointer-events:none;
 background:conic-gradient(from 0deg,transparent 0deg,var(--i8-glow) 40deg,
  transparent 90deg,transparent 180deg,var(--i8-glow) 220deg,
  transparent 270deg);
 opacity:.55;animation:i8-halo-turn 14s linear infinite}
.i8-halo-core{position:absolute;inset:6%;border-radius:50%;
 pointer-events:none;
 background:radial-gradient(circle,var(--i8-glow) 0,transparent 62%);
 animation:i8-breathe 3.2s ease-in-out infinite}
.i8-intro .i8-crest{position:relative;width:100%;height:100%;
 filter:drop-shadow(0 0 26px var(--i8-glow))}
.i8-intro .i8-ring-out{animation:i8-turn 40s linear infinite,
 i8-fade .9s ease both}
.i8-intro .i8-ring-in{animation:i8-turn-rev 55s linear infinite,
 i8-fade 1.1s .1s ease both}
.i8-intro .i8-ray{animation:i8-ray-in .7s ease both}
.i8-intro .i8-diamond{animation:i8-diamond-in 1.15s cubic-bezier(.2,.8,.25,1) both}
.i8-intro .i8-diamond-in{animation-delay:.18s}
.i8-intro .i8-crown{animation:i8-rise-in 1s .45s cubic-bezier(.2,.8,.25,1) both}
.i8-intro .i8-crown-band{animation:i8-rise-in .8s .6s ease both}
.i8-intro .i8-gem{animation:i8-pop .55s .85s ease both}
.i8-intro .i8-star{animation:i8-star-in .9s .95s cubic-bezier(.2,.8,.25,1) both}
.i8-intro .i8-laurel{animation:i8-fade 1.2s .7s ease both}
.i8-kicker{letter-spacing:.5em;text-indent:.5em;font-size:.72rem;
 font-weight:700;text-transform:uppercase;color:var(--i8-muted);
 animation:i8-rise-in .8s .55s ease both}
.i8-title{font-family:var(--i8-serif);font-weight:700;line-height:1.02;
 font-size:clamp(2.6rem,9vw,5.2rem);letter-spacing:.16em;text-indent:.16em;
 background:linear-gradient(180deg,var(--i8-accent2),var(--i8-accent));
 -webkit-background-clip:text;background-clip:text;color:transparent;
 animation:i8-title-in 1.25s .7s cubic-bezier(.2,.8,.25,1) both}
.i8-devise{font-family:var(--i8-serif);font-style:italic;
 font-size:clamp(1.05rem,2.6vw,1.35rem);color:var(--i8-accent2);
 letter-spacing:.14em;animation:i8-rise-in .9s 1.15s ease both}
.i8-rule{display:flex;align-items:center;gap:.9rem;width:min(460px,80vw);
 animation:i8-fade .9s 1.3s ease both}
.i8-rule::before,.i8-rule::after{content:"";flex:1;height:1px;
 background:linear-gradient(90deg,transparent,var(--i8-accent),transparent)}
.i8-rule i{width:9px;height:9px;background:var(--i8-accent);
 transform:rotate(45deg);flex:none}
.i8-lines{list-style:none;margin:0;padding:0;font-family:var(--i8-mono);
 font-size:.9rem;line-height:2;color:var(--i8-muted);min-height:11em;
 text-align:left}
.i8-lines li{opacity:0;animation:i8-line-in .5s ease forwards}
.i8-lines li:nth-child(1){animation-delay:.55s}
.i8-lines li:nth-child(2){animation-delay:1.05s}
.i8-lines li:nth-child(3){animation-delay:1.5s}
.i8-lines li:nth-child(4){animation-delay:1.95s}
.i8-lines li:nth-child(5){animation-delay:2.5s}
.i8-lines .i8-ok{color:var(--i8-ok);font-weight:700}
.i8-lines li.i8-final-line{text-align:center;margin-top:.4rem}
.i8-lines .i8-final{font-family:var(--i8-serif);font-size:1.12rem;
 letter-spacing:.06em;color:var(--i8-accent2)}
.i8-progress{width:min(440px,80vw);height:4px;border-radius:99px;
 background:var(--i8-surface2);overflow:hidden}
.i8-progress i{display:block;height:100%;border-radius:99px;
 background:linear-gradient(90deg,var(--i8-accent),var(--i8-accent2));
 transform-origin:left center;transform:scaleX(0);
 animation:i8-fill 3.35s .15s cubic-bezier(.25,.7,.3,1) forwards}
.i8-intro-actions{position:absolute;right:1.4rem;bottom:1.4rem;
 display:flex;gap:.7rem;flex-wrap:wrap;justify-content:flex-end}
.i8-ghost-btn{min-height:44px;padding:.6rem 1.25rem;border-radius:999px;
 background:transparent;color:var(--i8-accent2);
 border:1px solid var(--i8-accent);font:inherit;font-weight:700;
 cursor:pointer;transition:transform .15s ease,opacity .15s ease}
.i8-ghost-btn:hover{transform:translateY(-1px)}
.i8-ghost-btn[aria-pressed="true"]{background:var(--i8-accent);
 color:var(--i8-on-accent)}

/* ---- écrans d'entrée (connexion / fondation) ---- */
body.i8-body{margin:0}
.i8-auth{min-height:100vh;position:relative;overflow:hidden;
 background:
  radial-gradient(1000px 560px at 18% 30%,var(--i8-bg2) 0,transparent 62%),
  radial-gradient(900px 620px at 92% 92%,var(--i8-bg2) 0,transparent 58%),
  var(--i8-bg);
 display:grid;grid-template-columns:1.1fr .9fr;align-items:center}
.i8-auth::before{content:"";position:absolute;inset:14px;pointer-events:none;
 border:1px solid var(--i8-line);opacity:.5}
.i8-auth::after{content:"";position:absolute;inset:20px;pointer-events:none;
 border:1px solid var(--i8-line);opacity:.28}
.i8-hero{position:relative;padding:4rem 3.5rem;display:flex;
 flex-direction:column;gap:1.25rem;align-items:flex-start}
.i8-hero .i8-halo-wrap{width:150px}
.i8-hero .i8-crest{position:relative;width:100%;height:100%;
 filter:drop-shadow(0 0 20px var(--i8-glow))}
.i8-hero h1{font-family:var(--i8-serif);margin:0;line-height:1.02;
 font-size:clamp(2.8rem,6vw,4.6rem);letter-spacing:.14em;
 background:linear-gradient(180deg,var(--i8-accent2),var(--i8-accent));
 -webkit-background-clip:text;background-clip:text;color:transparent}
.i8-hero p{margin:0;color:var(--i8-muted);max-width:34rem;line-height:1.75;
 font-size:1.04rem}
.i8-hero .i8-devise{animation:none;border-left:3px solid var(--i8-accent);
 padding-left:1.1rem}
.i8-stats{display:flex;gap:2.4rem;flex-wrap:wrap;margin:.4rem 0 0}
.i8-stats div b{display:block;font-family:var(--i8-serif);
 font-size:1.55rem;color:var(--i8-accent2)}
.i8-stats div span{color:var(--i8-muted);font-size:.72rem;
 letter-spacing:.22em;text-transform:uppercase}
.i8-card-wrap{position:relative;display:flex;justify-content:center;
 padding:2.5rem 2rem}
.i8-card{position:relative;width:min(460px,100%);
 background:linear-gradient(165deg,var(--i8-surface2),var(--i8-surface));
 border:1px solid var(--i8-line);border-radius:22px;padding:2.4rem 2.3rem;
 box-shadow:0 40px 90px rgba(0,0,0,.5),0 0 70px var(--i8-glow);
 animation:i8-rise-in .7s ease both}
.i8-card::before,.i8-card::after{content:"";position:absolute;width:26px;
 height:26px;border:2px solid var(--i8-accent);pointer-events:none}
.i8-card::before{top:10px;left:10px;border-right:none;border-bottom:none;
 border-top-left-radius:14px}
.i8-card::after{bottom:10px;right:10px;border-left:none;border-top:none;
 border-bottom-right-radius:14px}
.i8-card h2,.i8-card h1{font-family:var(--i8-serif);margin:0 0 .35rem;
 font-size:1.75rem;letter-spacing:.04em;color:var(--i8-text)}
.i8-sub{margin:0 0 1.2rem;color:var(--i8-muted);line-height:1.65}
.i8-alert{display:flex;gap:.7rem;align-items:flex-start;
 border:1px solid var(--i8-danger);border-radius:14px;
 padding:.95rem 1.05rem;margin-bottom:1.15rem;color:var(--i8-danger);
 background:var(--i8-surface);line-height:1.55;font-weight:600}
.i8-alert svg{flex:none;width:20px;height:20px;margin-top:.12rem}
.i8-alert .i8-conseil{display:block;font-weight:400;color:var(--i8-muted);
 margin-top:.3rem}
.i8-field{margin-top:1.05rem}
.i8-field label{display:block;font-weight:700;font-size:.9rem;
 color:var(--i8-text);margin-bottom:.4rem;letter-spacing:.03em}
.i8-field input{width:100%;min-height:50px;padding:.8rem 1rem;
 border-radius:13px;border:1px solid var(--i8-line);
 background:var(--i8-bg);color:var(--i8-text);font:inherit;font-size:1rem}
.i8-field input::placeholder{color:var(--i8-muted)}
.i8-field input[aria-invalid="true"]{border-color:var(--i8-danger);
 border-width:2px}
.i8-hint{margin:.45rem 0 0;color:var(--i8-muted);font-size:.86rem;
 line-height:1.55}
.i8-pass-row{display:flex;gap:.6rem}
.i8-pass-row input{flex:1;min-width:0}
.i8-toggle{min-height:50px;padding:.6rem 1rem;border-radius:13px;
 background:transparent;color:var(--i8-accent2);
 border:1px solid var(--i8-accent);font:inherit;font-weight:700;
 cursor:pointer;flex:none}
.i8-submit{width:100%;min-height:54px;margin-top:1.6rem;border:none;
 border-radius:14px;cursor:pointer;font:inherit;font-size:1.02rem;
 font-weight:800;letter-spacing:.05em;color:var(--i8-on-accent);
 background:linear-gradient(90deg,var(--i8-accent),var(--i8-accent2));
 box-shadow:0 14px 34px var(--i8-glow);
 transition:transform .15s ease,opacity .15s ease}
.i8-submit:hover{transform:translateY(-1px)}
.i8-submit:active{transform:translateY(0)}
.i8-webauthn{width:100%;min-height:50px;margin-top:.85rem}
.i8-status{margin:.6rem 0 0;color:var(--i8-muted);font-size:.9rem;
 line-height:1.6;min-height:1.4em}
.i8-foot{position:relative;text-align:center;color:var(--i8-muted);
 font-size:.82rem;letter-spacing:.12em;padding:0 1rem 1.6rem;
 grid-column:1/-1}
/* fondation : colonne cérémonielle centrée */
.i8-auth.i8-fondation{grid-template-columns:1fr;justify-items:center;
 padding:3rem 1.2rem 0}
.i8-fondation .i8-card{width:min(600px,100%);text-align:left}
.i8-fondation-head{text-align:center;display:flex;flex-direction:column;
 align-items:center;gap:.9rem;margin-bottom:1.4rem}
.i8-fondation-head .i8-halo-wrap{width:170px}
.i8-fondation-head .i8-crest{position:relative;width:100%;height:100%;
 filter:drop-shadow(0 0 22px var(--i8-glow))}
.i8-serment{font-family:var(--i8-serif);font-style:italic;
 color:var(--i8-accent2);line-height:1.75;margin:0;text-align:center}
.i8-steps{display:flex;gap:1rem;flex-wrap:wrap;justify-content:center;
 list-style:none;margin:0 0 1.2rem;padding:0;color:var(--i8-muted);
 font-size:.88rem}
.i8-steps li{display:flex;align-items:center;gap:.5rem}
.i8-steps b{display:grid;place-items:center;width:26px;height:26px;
 border-radius:50%;border:1px solid var(--i8-accent);
 color:var(--i8-accent2);font-family:var(--i8-serif)}

/* ---- chorégraphie : transform / opacity uniquement ---- */
@keyframes i8-fade{from{opacity:0}to{opacity:1}}
@keyframes i8-rise-in{from{opacity:0;transform:translateY(18px)}
 to{opacity:1;transform:translateY(0)}}
@keyframes i8-line-in{from{opacity:0;transform:translateY(7px)}
 to{opacity:1;transform:translateY(0)}}
@keyframes i8-title-in{from{opacity:0;transform:scale(.94) translateY(14px)}
 to{opacity:1;transform:scale(1) translateY(0)}}
@keyframes i8-diamond-in{from{opacity:0;transform:scale(.55) rotate(-10deg)}
 to{opacity:1;transform:scale(1) rotate(0deg)}}
@keyframes i8-ray-in{from{opacity:0;transform:scaleY(0)}
 to{opacity:.8;transform:scaleY(1)}}
@keyframes i8-pop{from{opacity:0;transform:scale(0)}
 to{opacity:1;transform:scale(1)}}
@keyframes i8-star-in{from{opacity:0;transform:scale(0) rotate(-90deg)}
 to{opacity:1;transform:scale(1) rotate(0deg)}}
@keyframes i8-turn{to{transform:rotate(360deg)}}
@keyframes i8-turn-rev{to{transform:rotate(-360deg)}}
@keyframes i8-halo-turn{from{transform:rotate(0deg)}
 to{transform:rotate(360deg)}}
@keyframes i8-breathe{0%,100%{opacity:.45;transform:scale(.94)}
 50%{opacity:.9;transform:scale(1.05)}}
@keyframes i8-fill{from{transform:scaleX(0)}to{transform:scaleX(1)}}

@media(max-height:780px){
 .i8-intro .i8-halo-wrap{width:min(170px,38vh)}
 .i8-intro .i8-title{font-size:clamp(2rem,7vh,3.4rem)}
 .i8-lines{min-height:0;line-height:1.65;font-size:.82rem}
 .i8-stage{gap:.7rem}
}
@media(max-width:920px){
 .i8-auth{grid-template-columns:1fr}
 .i8-hero{padding:3rem 1.6rem .5rem;align-items:center;text-align:center}
 .i8-hero .i8-devise{border-left:none;padding-left:0}
 .i8-stats{justify-content:center}
 .i8-card-wrap{padding:1.6rem 1.1rem 2.2rem}
 .i8-lines{font-size:.8rem}
}
@media(prefers-reduced-motion:reduce){
 .i8-intro.i8-on{display:none!important}
 .i8 *, .i8 *::before, .i8 *::after{
  animation-duration:.001s!important;animation-iteration-count:1!important;
  transition-duration:.001s!important}
 .i8-lines li{opacity:1}
 .i8-progress i{transform:scaleX(1)}
}
@media print{
 .i8-title,.i8-hero h1{color:#241c08;background:none}
 .i8-intro{display:none!important}
}
@media(forced-colors:active){
 .i8-title,.i8-hero h1{color:CanvasText;background:none}
 .i8-card,.i8-field input{border:1px solid CanvasText}
 .i8-submit,.i8-ghost-btn,.i8-toggle{border:1px solid ButtonText}
 .i8-halo,.i8-halo-core,.i8-dust{display:none}
}
"""


# -- JavaScript de l'intro ---------------------------------------------------
# Aucun eval, aucun gestionnaire inline, aucune requête réseau.
# Le son WebAudio n'est créé que dans le gestionnaire de clic du
# bouton dédié : jamais d'autoplay sonore.
INTRO_JS_V8 = """
(function(){
  var intro=document.getElementById('i8-intro');
  if(!intro)return;
  var reduced=window.matchMedia('(prefers-reduced-motion: reduce)');
  function focusTarget(){
    var sel=intro.getAttribute('data-i8-focus')||'#username';
    var el=document.querySelector(sel)
      ||document.querySelector('main h1, main h2, main');
    if(el){if(!el.hasAttribute('tabindex')&&!/INPUT|BUTTON|A/.test(el.tagName))
      el.setAttribute('tabindex','-1');el.focus({preventScroll:true});}}
  if(reduced.matches){intro.remove();return;}
  intro.classList.add('i8-on');
  var fond=document.querySelector('main');
  if(fond&&'inert' in fond)fond.inert=true;
  var skip=document.getElementById('i8-skip');
  var soundBtn=document.getElementById('i8-sound');
  if(skip)skip.focus({preventScroll:true});
  var done=false,timer=null,raf=null;
  function finish(){
    if(done)return;done=true;
    if(timer)clearTimeout(timer);
    if(raf)cancelAnimationFrame(raf);
    if(fond&&'inert' in fond)fond.inert=false;
    if(intro._i8Resize)window.removeEventListener('resize',intro._i8Resize);
    intro.classList.add('i8-done');
    setTimeout(function(){intro.remove();},620);
    focusTarget();}
  timer=setTimeout(finish,3600);
  if(skip)skip.addEventListener('click',finish);
  intro.addEventListener('click',function(e){
    if(e.target===intro||e.target.classList.contains('i8-stage')
       ||e.target.classList.contains('i8-dust'))finish();});
  document.addEventListener('keydown',function(e){
    if(done)return;
    if(e.key==='Tab'){var btns=[soundBtn,skip].filter(Boolean);
      if(btns.length){var i=btns.indexOf(document.activeElement);
        e.preventDefault();
        btns[(i+(e.shiftKey?-1:1)+btns.length)%btns.length].focus();}
      return;}
    if(e.key==='Escape')finish();});
  /* Poussière d'or : canvas 2D plafonné, DPR 1, pause si masqué. */
  var canvas=intro.querySelector('.i8-dust');
  if(canvas&&canvas.getContext){
    var ctx=canvas.getContext('2d');
    var accent=getComputedStyle(intro).getPropertyValue('--i8-accent2')
      .trim()||'#fff0b3';
    var w=0,h=0,parts=[];
    function resize(){
      w=canvas.width=window.innerWidth;h=canvas.height=window.innerHeight;
      var n=Math.min(90,Math.max(28,Math.round(w*h/26000)));
      parts=[];
      for(var i=0;i<n;i++)parts.push({
        x:Math.random()*w,y:Math.random()*h,
        r:.6+Math.random()*1.9,s:.12+Math.random()*.45,
        drift:(Math.random()-.5)*.22,phase:Math.random()*6.283});}
    resize();window.addEventListener('resize',resize);
    intro._i8Resize=resize;
    var t0=performance.now();
    function frame(now){
      if(done)return;
      raf=requestAnimationFrame(frame);
      if(document.hidden)return;
      var t=(now-t0)/1000;
      ctx.clearRect(0,0,w,h);ctx.fillStyle=accent;
      for(var i=0;i<parts.length;i++){var p=parts[i];
        p.y-=p.s;p.x+=p.drift+Math.sin(t+p.phase)*.08;
        if(p.y<-4){p.y=h+4;p.x=Math.random()*w;}
        if(p.x<-4)p.x=w+4;if(p.x>w+4)p.x=-4;
        ctx.globalAlpha=.25+.55*Math.abs(Math.sin(t*1.4+p.phase));
        ctx.beginPath();ctx.arc(p.x,p.y,p.r,0,6.283);ctx.fill();}
      ctx.globalAlpha=1;}
    raf=requestAnimationFrame(frame);}
  /* Parallaxe douce du blason (transform uniquement, rAF). */
  var stage=intro.querySelector('.i8-halo-wrap');
  if(stage&&window.matchMedia('(pointer: fine)').matches){
    var px=0,py=0,pending=false;
    intro.addEventListener('mousemove',function(e){
      px=(e.clientX/window.innerWidth-.5)*10;
      py=(e.clientY/window.innerHeight-.5)*8;
      if(!pending){pending=true;requestAnimationFrame(function(){
        pending=false;
        stage.style.transform='translate('+px.toFixed(1)+'px,'
          +py.toFixed(1)+'px)';});}});}
  /* Son d'allumage optionnel : créé uniquement sur clic explicite. */
  if(soundBtn)soundBtn.addEventListener('click',function(){
    var AC=window.AudioContext||window.webkitAudioContext;
    if(!AC){soundBtn.disabled=true;
      soundBtn.textContent='Son non disponible';return;}
    var ac=new AC(),now=ac.currentTime;
    var master=ac.createGain();master.gain.value=0;
    master.connect(ac.destination);
    master.gain.linearRampToValueAtTime(.16,now+.35);
    master.gain.exponentialRampToValueAtTime(.0001,now+2.6);
    [110,164.81,220,329.63,440].forEach(function(freq,i){
      var osc=ac.createOscillator(),g=ac.createGain();
      osc.type=i<2?'sine':'triangle';osc.frequency.value=freq;
      g.gain.value=i<2?.5:.16;
      osc.connect(g);g.connect(master);
      osc.start(now+i*.14);osc.stop(now+2.7);});
    soundBtn.setAttribute('aria-pressed','true');
    soundBtn.textContent='Son d\\u2019allumage joué';
    setTimeout(function(){ac.close();},2900);});
})();
"""

# Bascule d'affichage du mot de passe + avertissement verrouillage maj.
AUTH_JS_V8 = """
(function(){
  document.querySelectorAll('[data-i8-toggle]').forEach(function(btn){
    var input=document.getElementById(btn.getAttribute('data-i8-toggle'));
    if(!input)return;
    btn.addEventListener('click',function(){
      var show=input.type==='password';
      input.type=show?'text':'password';
      btn.setAttribute('aria-pressed',show?'true':'false');
      btn.textContent=show?'Masquer':'Afficher';
      btn.setAttribute('aria-label',(show?'Masquer':'Afficher')
        +' le mot de passe');input.focus();});});
  document.querySelectorAll('input[type=password]').forEach(function(input){
    var hint=document.getElementById(input.id+'-caps');
    if(!hint)return;
    input.addEventListener('keyup',function(e){
      hint.hidden=!(e.getModifierState&&e.getModifierState('CapsLock'));});
    input.addEventListener('blur',function(){hint.hidden=true;});});
})();
"""

# WebAuthn : mêmes identifiants, mêmes routes que l'écran actuel.
WEBAUTHN_JS_V8 = """
(function(){
  var btn=document.getElementById('webauthn-login-btn');
  var status=document.getElementById('webauthn-login-status');
  if(!btn||!status)return;
  if(!window.PublicKeyCredential||!navigator.credentials){
    btn.disabled=true;
    status.textContent='Biométrie non disponible sur cette configuration '
      +'(navigateur ou contexte non sécurisé). Mot de passe et double '
      +'authentification restent actifs.';return;}
  function b64u(buf){var bin='';new Uint8Array(buf).forEach(function(b){
      bin+=String.fromCharCode(b);});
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
      status.textContent='Biométrie refusée ou clé non enregistrée ('
        +err.message+'). Enregistrez-la d\\u2019abord dans Sécurité '
        +'d\\u2019État, connecté par mot de passe.';});});
})();
"""


def intro_overlay_v8(setup: bool = False, theme: str = DEFAULT_THEME,
                     enabled: bool = True,
                     focus_selector: str = "#username") -> str:
    """Séquence d'allumage V8. ``enabled=False`` (préférence compte
    existante / cookie ``imperium_intro=off``) : rien n'est émis."""
    if not enabled:
        return ""
    finale = ("En attente de fondation de l'Empire." if setup
              else "Autorité impériale reconnue.")
    lines = [
        "Ordinateur Impérial 7874 — démarrage des systèmes…",
        'IMPERIAL IDENTITY ............ <span class="i8-ok">EN LIGNE</span>',
        'NOVA CORE .................... <span class="i8-ok">EN LIGNE</span>',
        'Archives impériales .......... <span class="i8-ok">VÉRIFIÉES</span>',
        f'<span class="i8-final">{esc(finale)}</span>',
    ]
    lines_html = "".join(
        f'<li class="i8-final-line">{line}</li>' if i == len(lines) - 1
        else f"<li>{line}</li>"
        for i, line in enumerate(lines))
    return f"""
<section class="i8 i8-intro" id="i8-intro" data-i8-theme="{_theme(theme)}"
         data-i8-focus="{esc(focus_selector)}"
         aria-label="Séquence d'ouverture d'IMPERIUM OS">
  <canvas class="i8-dust" aria-hidden="true"></canvas>
  <div class="i8-vignette" aria-hidden="true"></div>
  <p class="i8-sr">IMPERIUM OS démarre. Séquence d'ouverture de quelques
  secondes ; bouton Passer disponible, ou touche Échap.</p>
  <div class="i8-stage" aria-hidden="true">
    <div class="i8-halo-wrap"><div class="i8-halo"></div>
      <div class="i8-halo-core"></div>{crest_svg_v8(uid="intro", decorative=True)}</div>
    <div class="i8-kicker">Ordinateur Impérial 7874</div>
    <div class="i8-title">IMPERIUM OS</div>
    <div class="i8-devise">« Vie, peuple ensemble »</div>
    <div class="i8-rule"><i></i></div>
    <ul class="i8-lines">{lines_html}</ul>
    <div class="i8-progress"><i></i></div>
  </div>
  <div class="i8-intro-actions">
    <button class="i8-ghost-btn" id="i8-sound" type="button"
            aria-pressed="false">Son d'allumage</button>
    <button class="i8-ghost-btn" id="i8-skip" type="button"
            aria-label="Passer la séquence d'ouverture">Passer ▸</button>
  </div>
</section>
<script nonce="__IMPERIUM_CSP_NONCE__">{INTRO_JS_V8}</script>"""


def _head_v8(title: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="IMPERIUM OS — environnement informatique impérial, Ordinateur Impérial 7874.">
<title>{esc(title)} — IMPERIUM OS</title>
<link rel="icon" href="{FAVICON}">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#030308">
<style nonce="__IMPERIUM_CSP_NONCE__">{CSS_INTRO_V8}</style></head>"""


def _alert_v8(error: str, conseil: str = "") -> str:
    if not error:
        return ""
    conseil_html = (f'<span class="i8-conseil">{esc(conseil)}</span>'
                    if conseil else "")
    return f"""
    <div class="i8-alert" role="alert" id="i8-error">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
           stroke-width="1.9" stroke-linecap="round" aria-hidden="true"
           focusable="false"><circle cx="12" cy="12" r="9"/>
        <path d="M12 7v6M12 16.5h.01"/></svg>
      <span>{esc(error)}{conseil_html}</span>
    </div>"""


def _password_field(field_id: str, label: str, autocomplete: str,
                    hint: str = "", describedby_extra: str = "",
                    invalid: bool = False) -> str:
    hint_html = (f'<p class="i8-hint" id="{field_id}-hint">{esc(hint)}</p>'
                 if hint else "")
    # Un seul aria-describedby, fusionné : deux attributs du même
    # nom sont invalides et le navigateur ignore le second (l'erreur
    # n'était alors jamais annoncée quand une aide existait).
    described = " ".join(x for x in
                         (f"{field_id}-hint" if hint else "",
                          describedby_extra,
                          "i8-error" if invalid else "") if x)
    described_attr = (f' aria-describedby="{esc(described)}"'
                      if described else "")
    return f"""
    <div class="i8-field">
      <label for="{field_id}">{esc(label)}</label>
      <div class="i8-pass-row">
        <input id="{field_id}" name="{field_id}" type="password"
               autocomplete="{autocomplete}" required{described_attr}
               {'aria-invalid="true"' if invalid else ''}>
        <button class="i8-toggle" type="button" data-i8-toggle="{field_id}"
                aria-pressed="false"
                aria-label="Afficher le mot de passe">Afficher</button>
      </div>
      {hint_html}
      <p class="i8-hint" id="{field_id}-caps" role="status" hidden>
        Verrouillage majuscules activé.</p>
    </div>"""


def login_page_v8(csrf: str, error: str = "", theme: str = DEFAULT_THEME,
                  intro_enabled: bool = True, username: str = "",
                  title: str = "Connexion",
                  heading: str = "Connexion impériale",
                  intro: str = "Identifiez-vous pour entrer dans l'Empire.",
                  action: str = "/login", webauthn: bool = True) -> str:
    """Écran de connexion V8, autonome. Champs identiques à l'actuel :
    ``csrf`` (caché), ``username``, ``password`` ; POST ``/login``."""
    theme = _theme(theme)
    overlay = intro_overlay_v8(theme=theme, enabled=intro_enabled)
    invalid = ' aria-invalid="true" aria-describedby="i8-error"' if error else ""
    # Intro active : pas d'autofocus (le champ serait focalisé
    # invisible sous l'overlay) ; le JS rend le focus à la fin.
    autofocus = "" if intro_enabled else " autofocus"
    webauthn_html = f"""
        <button class="i8-ghost-btn i8-webauthn" type="button"
                id="webauthn-login-btn">Connexion biométrique (WebAuthn)</button>
        <p class="i8-status" id="webauthn-login-status" role="status"
           aria-live="polite"></p>
        <script nonce="__IMPERIUM_CSP_NONCE__">{WEBAUTHN_JS_V8}</script>""" if webauthn else ""
    return f"""{_head_v8(title)}
<body class="i8-body">
{overlay}
<a class="i8-skip-link" href="#contenu">Aller au formulaire de connexion</a>
<main class="i8 i8-auth" id="contenu" tabindex="-1" data-i8-theme="{theme}">
  <section class="i8-hero" aria-label="Présentation d'IMPERIUM OS">
    <div class="i8-halo-wrap" aria-hidden="true"><div class="i8-halo"></div>
      <div class="i8-halo-core"></div>{crest_svg_v8(uid="hero", decorative=True)}</div>
    <div class="i8-kicker">Ordinateur Impérial 7874 · Accès restreint</div>
    <h1>IMPERIUM OS</h1>
    <p>L'environnement informatique de l'Empire : identité, départements,
    décisions, archives, personnel — et 7874 à votre écoute. Chaque accès
    est journalisé. Chaque décision laisse une trace.</p>
    <p class="i8-devise">« Vie, peuple ensemble »</p>
    <div class="i8-stats" aria-hidden="true">
      <div><b>150<sup>e</sup></b><span>Règne</span></div>
      <div><b>12</b><span>Catégories d'archives</span></div>
      <div><b>7874</b><span>Ordinateur central</span></div>
    </div>
  </section>
  <div class="i8-card-wrap"><section class="i8-card"
       aria-labelledby="i8-login-title">
    <h2 id="i8-login-title">{esc(heading)}</h2>
    <p class="i8-sub">{esc(intro)}</p>
    {_alert_v8(error, "Vérifiez votre identifiant et votre mot de passe, "
               "puis réessayez. Mot de passe oublié : demandez une "
               "réinitialisation à l'EMPEREUR.")}
    <form method="post" action="{esc(_safe_action(action, '/login'))}">
      <input type="hidden" name="csrf" value="{esc(csrf)}">
      <div class="i8-field">
        <label for="username">Identifiant impérial</label>
        <input id="username" name="username" autocomplete="username"
               value="{esc(username)}" required{autofocus}{invalid}>
      </div>
      {_password_field("password", "Mot de passe", "current-password", invalid=bool(error))}
      <button class="i8-submit" type="submit">Entrer dans l'Empire</button>
    </form>
    {webauthn_html}
  </section></div>
  <p class="i8-foot">IMPERIUM OS · « Vie, peuple ensemble » ·
  Comprendre. Analyser. Organiser. Exécuter. Vérifier. Archiver.</p>
</main>
<script nonce="__IMPERIUM_CSP_NONCE__">{AUTH_JS_V8}</script>
</body></html>"""


def setup_page_v8(csrf: str, error: str = "", theme: str = DEFAULT_THEME,
                  intro_enabled: bool = True, username: str = "",
                  display_name: str = "",
                  title: str = "Initialisation",
                  heading: str = "Fonder l'Empire",
                  intro: str = ("Premier lancement : créez le compte "
                                "EMPEREUR. Aucun mot de passe par défaut "
                                "n'existe."),
                  action: str = "/setup") -> str:
    """Écran cérémoniel de premier lancement. Champs identiques à
    l'actuel : ``csrf``, ``username``, ``display_name``, ``password``,
    ``password2`` ; POST ``/setup``."""
    theme = _theme(theme)
    overlay = intro_overlay_v8(setup=True, theme=theme,
                               enabled=intro_enabled)
    invalid = ' aria-invalid="true" aria-describedby="i8-error"' if error else ""
    autofocus = "" if intro_enabled else " autofocus"
    return f"""{_head_v8(title)}
<body class="i8-body">
{overlay}
<a class="i8-skip-link" href="#contenu">Aller au formulaire de fondation</a>
<main class="i8 i8-auth i8-fondation" id="contenu" tabindex="-1" data-i8-theme="{theme}">
  <section class="i8-card" aria-labelledby="i8-setup-title">
    <div class="i8-fondation-head">
      <div class="i8-halo-wrap" aria-hidden="true"><div class="i8-halo"></div>
        <div class="i8-halo-core"></div>{crest_svg_v8(uid="fondation", decorative=True)}</div>
      <div class="i8-kicker">Premier lancement · Ordinateur Impérial 7874</div>
      <h1 id="i8-setup-title">{esc(heading)}</h1>
      <p class="i8-serment">« Vie, peuple ensemble » — par cet acte, le
      premier compte impérial est créé et l'Empire s'éveille. Aucun mot de
      passe par défaut n'existe : celui que vous scellez ici est la seule
      clé du trône.</p>
    </div>
    <ol class="i8-steps" aria-label="Étapes de la fondation">
      <li><b>1</b> Identité de l'Empereur</li>
      <li><b>2</b> Sceau du mot de passe</li>
      <li><b>3</b> Entrée dans l'Empire</li>
    </ol>
    <p class="i8-sub">{esc(intro)}</p>
    {_alert_v8(error, "Vérifiez les informations saisies, corrigez-les "
               "puis réessayez.")}
    <form method="post" action="{esc(_safe_action(action, '/setup'))}">
      <input type="hidden" name="csrf" value="{esc(csrf)}">
      <div class="i8-field">
        <label for="username">Identifiant impérial</label>
        <input id="username" name="username" autocomplete="username"
               value="{esc(username)}" required{autofocus}{invalid}>
      </div>
      <div class="i8-field">
        <label for="display_name">Nom affiché</label>
        <input id="display_name" name="display_name" autocomplete="name"
               placeholder="Sa Majesté Impériale"
               value="{esc(display_name)}">
      </div>
      {_password_field(
          "password", "Mot de passe de l'Empereur", "new-password",
          hint="12 caractères minimum ; une phrase de passe de 18 "
               "caractères et plus est recommandée.")}
      {_password_field("password2", "Confirmez le mot de passe",
                       "new-password")}
      <button class="i8-submit" type="submit">Fonder l'Empire</button>
    </form>
  </section>
  <p class="i8-foot">IMPERIUM OS · « Vie, peuple ensemble » ·
  Comprendre. Analyser. Organiser. Exécuter. Vérifier. Archiver.</p>
</main>
<script nonce="__IMPERIUM_CSP_NONCE__">{AUTH_JS_V8}</script>
</body></html>"""


def auth_page_v8(title: str, heading: str, intro: str, action: str,
                 csrf: str, error: str = "", setup: bool = False,
                 intro_enabled: bool = True,
                 theme: str = DEFAULT_THEME) -> str:
    """Signature compatible avec ``views.auth_page`` (remplacement en
    une ligne dans ``web.py``), plus le thème optionnel."""
    if setup:
        return setup_page_v8(csrf, error=error, theme=theme,
                             intro_enabled=intro_enabled, title=title,
                             heading=heading, intro=intro, action=action)
    return login_page_v8(csrf, error=error, theme=theme,
                         intro_enabled=intro_enabled, title=title,
                         heading=heading, intro=intro, action=action)


def totp_page_v8(csrf: str, error: str = "",
                 theme: str = DEFAULT_THEME) -> str:
    """Double authentification V8 (8.0.1) : continuité visuelle avec
    l'écran de connexion. Champs identiques à l'ancien écran :
    ``csrf`` (caché), ``code`` ; POST ``/login/totp``. Aucune intro :
    l'allumage a déjà eu lieu, l'autofocus est donc sûr ici."""
    theme = _theme(theme)
    invalid = (' aria-invalid="true" aria-describedby="i8-error"'
               if error else "")
    return f"""{_head_v8("Vérification")}
<body class="i8-body">
<a class="i8-skip-link" href="#contenu">Aller au formulaire de vérification</a>
<main class="i8 i8-auth" id="contenu" tabindex="-1" data-i8-theme="{theme}">
  <section class="i8-hero" aria-label="Présentation d'IMPERIUM OS">
    <div class="i8-halo-wrap" aria-hidden="true"><div class="i8-halo"></div>
      <div class="i8-halo-core"></div>{crest_svg_v8(uid="totp", decorative=True)}</div>
    <div class="i8-kicker">Ordinateur Impérial 7874 · Vérification</div>
    <h1>IMPERIUM OS</h1>
    <p>Mot de passe accepté, Votre Majesté. Saisissez le code à
    6 chiffres de votre application d'authentification, ou l'un de
    vos codes de secours.</p>
    <p class="i8-devise">« Vie, peuple ensemble »</p>
  </section>
  <div class="i8-card-wrap"><section class="i8-card"
       aria-labelledby="i8-totp-title">
    <h2 id="i8-totp-title">Double authentification</h2>
    <p class="i8-sub">Cette étape expire dans cinq minutes.</p>
    {_alert_v8(error, "Vérifiez le code saisi, puis réessayez.")}
    <form method="post" action="/login/totp">
      <input type="hidden" name="csrf" value="{esc(csrf)}">
      <div class="i8-field">
        <label for="code">Code de vérification</label>
        <input id="code" name="code" autocomplete="one-time-code"
               inputmode="numeric" required autofocus{invalid}>
        <p class="i8-hint">Code à 6 chiffres, ou code de secours.</p>
      </div>
      <button class="i8-submit" type="submit">Entrer dans l'Empire</button>
    </form>
  </section></div>
  <p class="i8-foot">IMPERIUM OS · « Vie, peuple ensemble » ·
  Comprendre. Analyser. Organiser. Exécuter. Vérifier. Archiver.</p>
</main>
</body></html>"""
