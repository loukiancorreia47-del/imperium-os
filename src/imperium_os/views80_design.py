"""IMPERIUM OS V8 — direction artistique impériale (domaine D, graphique).

Ordre de Sa Majesté (2026-12-13, 06 h 08) : « le logiciel le plus
beau qui existe au monde, le plus original, le plus démarqué des
autres mais toujours aussi magnifique, et que tu prends une claque
quand il s'allume ». Ce module autonome est la réponse graphique :

**Direction artistique — « Obsidienne & or liquide ».** Noir profond
bleuté, or en dégradé (jamais un aplat jaune), lumière d'aurore
lente derrière le verre dépoli, grain fin, filets d'or d'un pixel,
profondeur par ombres longues et reflets internes. Typographie
100 % système (aucune police externe, CSP oblige) exploitée au
maximum : serif display (Georgia / Palatino) pour les titres,
capitales espacées (``letter-spacing``) pour les kickers et les
boutons, chiffres tabulaires partout où un compteur vit.

**Contenu**
1. Jetons ``--v80-*`` pour les thèmes magnifiques — noir/or (défaut),
   pourpre impérial, clair ivoire/or, OVERDRIVE rouge — définis en
   Python (``THEME_TOKENS``) et **générés** en CSS : la preuve de
   contraste AAA des tests porte donc sur le CSS réellement servi,
   pas sur une copie. Pire ratio texte mesuré à la conception :
   ≥ 8,07:1 sur les quatre thèmes (AAA = 7:1).
2. Composants : boutons (or liquide à reflet, verre, danger),
   cartes verre/or, champs, badges à pastille, tableaux, jauges,
   graphiques SVG serveur (barres, courbe/aire, anneau, étincelle,
   jauge radiale), états vide illustrés SVG originaux, erreur,
   chargement (squelettes), alertes, héros « claque », icônes SVG
   originales cohérentes (trait 1,7, bouts ronds, grille 24).
3. Trois scènes 3D spectaculaires mais fluides, WebGL1 maison
   inline : salle du trône stylisée, réseau des départements,
   chronologie hélicoïdale des 150 règnes. Données réelles passées
   par l'appelant, injectées en JSON sûr (bloc ``application/json``
   jamais exécuté, lu par ``textContent`` + ``JSON.parse``) ;
   aucune donnée interpolée dans le code JS, qui est statique.
   Repli 2D canvas si WebGL absent, équivalent texte complet
   toujours présent (JS ou non), ``prefers-reduced-motion`` strict
   (aucune rotation automatique, transitions instantanées), pause
   hors écran (IntersectionObserver) et onglet caché, DPR ≤ 2,
   étiquettes ≤ 24, sélection clavier et au clic, panneau
   ``aria-live`` alimenté en ``textContent`` uniquement.
   Aucune donnée inventée : département inconnu = « à retrouver »,
   règne inconnu = « À VÉRIFIER », décor étiqueté symbolique.
4. Micro-animations soignées (entrée en cascade, reflet qui
   traverse l'or, aurore lente, soulèvement des cartes) — toutes
   coupées par ``prefers-reduced-motion``, couleurs forcées et
   impression respectées, responsive mobile/desktop, cibles ≥ 44 px.

**CSP stricte, sans ``unsafe-inline``** (mécanisme existant vérifié
dans ``security.py`` / ``web.py``) : ``web.py`` injecte un nonce par
réponse dans chaque ``<style nonce="__IMPERIUM_CSP_NONCE__">``/``<script nonce="__IMPERIUM_CSP_NONCE__">`` servi
(``apply_csp_nonce``) ; ``style-src-attr 'none'`` et
``script-src-attr 'none'`` interdisent attributs ``style=`` et
gestionnaires ``on*=``. Ce module n'en émet donc **aucun** : le CSS
est un bloc ``<style nonce="__IMPERIUM_CSP_NONCE__">`` (``CSS80`` / ``style_element()``), le JS un
bloc ``<script nonce="__IMPERIUM_CSP_NONCE__">`` statique, et toute valeur dynamique bornée est
quantifiée en classes (``v80-w-0`` … ``v80-w-100``) ou en géométrie
SVG numérique validée. Aucune ressource externe (ni CDN, ni police,
ni image) : tout est inline, comme le reste du projet.

**Intégration par le coordinateur** (aucun fichier existant touché) :
``from . import views80_design`` puis, dans le layout ou la page,
injecter ``views80_design.style_element()`` après la feuille
principale (le nonce est ajouté par ``web.py`` comme pour les
autres blocs) ; brancher les pages ``design_hub_page`` /
``throne_scene_page`` / ``network_scene_page`` /
``timeline_scene_page`` sur des routes GET authentifiées (permission
``v80.view`` à créer, ou réutiliser ``throne.view``/``control.view``)
en leur passant les compteurs/départements/règnes réels déjà
produits par les services existants (``empire3d`` notamment).
Les thèmes V8 se greffent sur les classes existantes
``body.theme-noir-or`` / ``theme-pourpre`` / ``theme-clair`` /
``theme-overdrive`` : aucun réglage nouveau à créer. Solstice et
Anniversaire ont leurs jetons V8 propres depuis 8.0.1.

Limites honnêtes : le verre dépoli (``backdrop-filter``) et les
dégradés ne sont pas mesurables par le calcul de contraste — les
ratios prouvés portent sur les couleurs pleines des jetons, et le
texte ne repose jamais sur le seul dégradé (repli couleur pleine).
Le rendu WebGL réel n'est pas testable ici sans navigateur : la
syntaxe JS est vérifiée par ``node --check`` quand il est présent,
le repli 2D et l'équivalent texte couvrent l'absence de WebGL.

En clair : la boîte à outils visuelle V8 — thèmes, composants et scènes — dont tout le reste se sert.
"""
from __future__ import annotations

import html
import itertools
import json
import math
import re
import unicodedata

from .hardening75 import safe_internal_href
from .views import esc

__all__ = [
    "CSS80", "THEME_TOKENS", "THEMES80", "ICONS80", "ROUTES80",
    "style_element", "safe_json80", "icon", "crest80", "hero",
    "section_head", "stat_card", "card80", "badge80", "gauge80",
    "radial_gauge", "chart_bars", "chart_line", "chart_donut",
    "sparkline", "empty_state", "error_state", "loading_state",
    "alert80", "table80", "link_button", "design_hub_page",
    "throne_data", "network_data", "timeline_data",
    "throne_scene_page", "network_scene_page", "timeline_scene_page",
    "contrast_ratio", "relative_luminance", "toast80",
    "accordion80", "steps80", "chip80", "ornament", "tabs80",
    "chart_heatmap",
]

ROUTES80 = (
    ("/v80", "Atelier graphique V8",
     "La direction artistique impériale, composants et scènes."),
    ("/v80/trone", "Salle du trône V8",
     "Scène 3D stylisée ; écrans aux compteurs réels."),
    ("/v80/reseau", "Réseau des départements 3D",
     "Empereur, Chancelier, 7874 et les départements en orbite."),
    ("/v80/regnes", "Chronologie 3D des règnes",
     "Hélice des 150 règnes ; inconnus À VÉRIFIER."),
)

# ------------------------------------------------------------------ jetons
# Source unique de vérité : ces dicts GÉNÈRENT les blocs CSS de thème
# (voir _theme_css) et sont mesurés par les tests de contraste.
# Ordre = ordre d'émission. Toute couleur de texte doit tenir AAA
# (≥ 7:1) sur bg/panel/panel2 ; badges ≥ 7:1 aussi ; bordures de
# champs et focus ≥ 3:1 (non-texte WCAG).
THEME_TOKENS = {
    "noir-or": {
        "bg": "#05060a", "bg2": "#0a0c18", "panel": "#0d1020",
        "panel2": "#12162b", "text": "#f4f0e2", "muted": "#bcc2d8",
        "faint": "#b0b7d0", "gold": "#e8c766", "gold2": "#f6dc8f",
        "gold3": "#a8873a", "on-gold": "#171106", "lien": "#f6dc8f",
        "danger": "#ffb3ba", "ok": "#7ce8b8", "warn": "#ffcf87",
        "info": "#8fd0ff", "violet": "#d0bfff",
        "champ-fond": "#070912", "champ-bord": "#8a93b8",
        "focus": "#f6dc8f", "line": "#3d4468",
        "badge-ok-fond": "#0c2b1e", "badge-ok-texte": "#7ce8b8",
        "badge-err-fond": "#33101a", "badge-err-texte": "#ffb3ba",
        "badge-warn-fond": "#33230c", "badge-warn-texte": "#ffcf87",
        "badge-info-fond": "#0d2a42", "badge-info-texte": "#8fd0ff",
        "badge-violet-fond": "#241a45", "badge-violet-texte": "#d0bfff",
        "badge-or-fond": "#38300f", "badge-or-texte": "#f6dc8f",
        "badge-neutre-fond": "#232842", "badge-neutre-texte": "#c9d0e6",
        "scene-fond": "#04050c", "scene-texte": "#f6dc8f",
    },
    "pourpre": {
        "bg": "#0d0618", "bg2": "#150a26", "panel": "#170b2a",
        "panel2": "#1f1038", "text": "#f6f0ff", "muted": "#c9c2e0",
        "faint": "#bdb4d8", "gold": "#e8c766", "gold2": "#f6dc8f",
        "gold3": "#a8873a", "on-gold": "#1c1206", "lien": "#e6d5ff",
        "danger": "#ffb3ba", "ok": "#7ce8b8", "warn": "#ffcf87",
        "info": "#8fd0ff", "violet": "#dcc6ff",
        "champ-fond": "#100722", "champ-bord": "#9a86c4",
        "focus": "#f6dc8f", "line": "#4c3673",
        "badge-ok-fond": "#0c2b1e", "badge-ok-texte": "#7ce8b8",
        "badge-err-fond": "#33101a", "badge-err-texte": "#ffb3ba",
        "badge-warn-fond": "#33230c", "badge-warn-texte": "#ffcf87",
        "badge-info-fond": "#0d2a42", "badge-info-texte": "#8fd0ff",
        "badge-violet-fond": "#2c1c52", "badge-violet-texte": "#dcc6ff",
        "badge-or-fond": "#38300f", "badge-or-texte": "#f6dc8f",
        "badge-neutre-fond": "#2a1e47", "badge-neutre-texte": "#d5cbee",
        "scene-fond": "#0a0414", "scene-texte": "#f6dc8f",
    },
    "clair": {
        "bg": "#faf6ea", "bg2": "#f3ecd9", "panel": "#fffdf4",
        "panel2": "#f6efdb", "text": "#241d0e", "muted": "#4a4230",
        "faint": "#4f4630", "gold": "#54400c", "gold2": "#4d3a0a",
        "gold3": "#8a6d1f", "on-gold": "#fffdf4", "lien": "#4d3a0a",
        "danger": "#7f1822", "ok": "#085234", "warn": "#5f3d00",
        "info": "#08457f", "violet": "#4f3494",
        "champ-fond": "#fffef8", "champ-bord": "#6d6248",
        "focus": "#4d3a0a", "line": "#b3a67f",
        "badge-ok-fond": "#e6f5ec", "badge-ok-texte": "#085234",
        "badge-err-fond": "#fdeef0", "badge-err-texte": "#7f1822",
        "badge-warn-fond": "#faf0dc", "badge-warn-texte": "#5f3d00",
        "badge-info-fond": "#e8f2fb", "badge-info-texte": "#08457f",
        "badge-violet-fond": "#f0eafc", "badge-violet-texte": "#4f3494",
        "badge-or-fond": "#f7ecc9", "badge-or-texte": "#4d3a0a",
        "badge-neutre-fond": "#ece7d8", "badge-neutre-texte": "#4a4230",
        "scene-fond": "#14101f", "scene-texte": "#f6dc8f",
    },
    "overdrive": {
        "bg": "#0d0306", "bg2": "#17050b", "panel": "#1a060d",
        "panel2": "#240a12", "text": "#fdf0f0", "muted": "#d8bcc2",
        "faint": "#cdb0b7", "gold": "#ffb3ba", "gold2": "#ffd6da",
        "gold3": "#c05a6a", "on-gold": "#2b050a", "lien": "#ffd6da",
        "danger": "#ffb3ba", "ok": "#7ce8b8", "warn": "#ffcf87",
        "info": "#8fd0ff", "violet": "#d0bfff",
        "champ-fond": "#120409", "champ-bord": "#c08a94",
        "focus": "#ffd6da", "line": "#5e2432",
        "badge-ok-fond": "#0c2b1e", "badge-ok-texte": "#7ce8b8",
        "badge-err-fond": "#451019", "badge-err-texte": "#ffb3ba",
        "badge-warn-fond": "#33230c", "badge-warn-texte": "#ffcf87",
        "badge-info-fond": "#0d2a42", "badge-info-texte": "#8fd0ff",
        "badge-violet-fond": "#241a45", "badge-violet-texte": "#d0bfff",
        "badge-or-fond": "#451019", "badge-or-texte": "#ffd6da",
        "badge-neutre-fond": "#33161e", "badge-neutre-texte": "#e8ccd1",
        "scene-fond": "#0c0205", "scene-texte": "#ffd6da",
    },
    # Saisonniers (V7) : jetons V8 propres depuis 8.0.1 — avant, ils
    # héritaient noir/or et les cartes V8 juraient avec le fond.
    "solstice": {
        "bg": "#04141c", "bg2": "#071e29", "panel": "#0a2733",
        "panel2": "#0e3140", "text": "#f2f7f5", "muted": "#c9dde6",
        "faint": "#bcd2dd", "gold": "#e8c766", "gold2": "#f6dc8f",
        "gold3": "#a8873a", "on-gold": "#171106", "lien": "#f6dc8f",
        "danger": "#ffb3ba", "ok": "#7ce8b8", "warn": "#ffcf87",
        "info": "#8fd0ff", "violet": "#d0bfff",
        "champ-fond": "#03101a", "champ-bord": "#7fb0c4",
        "focus": "#f6dc8f", "line": "#2e627a",
        "badge-ok-fond": "#0c2b1e", "badge-ok-texte": "#7ce8b8",
        "badge-err-fond": "#33101a", "badge-err-texte": "#ffb3ba",
        "badge-warn-fond": "#33230c", "badge-warn-texte": "#ffcf87",
        "badge-info-fond": "#0d2a42", "badge-info-texte": "#8fd0ff",
        "badge-violet-fond": "#241a45", "badge-violet-texte": "#d0bfff",
        "badge-or-fond": "#38300f", "badge-or-texte": "#f6dc8f",
        "badge-neutre-fond": "#12384a", "badge-neutre-texte": "#d3e6ee",
        "scene-fond": "#02101a", "scene-texte": "#f6dc8f",
    },
    "anniversaire": {
        "bg": "#170a0e", "bg2": "#200e13", "panel": "#2a1218",
        "panel2": "#35171f", "text": "#faf0e6", "muted": "#ecd8c8",
        "faint": "#e0c6b2", "gold": "#eec27a", "gold2": "#f8dd9f",
        "gold3": "#b08a45", "on-gold": "#171106", "lien": "#f8dd9f",
        "danger": "#ffb3ba", "ok": "#7ce8b8", "warn": "#ffcf87",
        "info": "#8fd0ff", "violet": "#d0bfff",
        "champ-fond": "#12060a", "champ-bord": "#c08a94",
        "focus": "#f8dd9f", "line": "#7a4350",
        "badge-ok-fond": "#0c2b1e", "badge-ok-texte": "#7ce8b8",
        "badge-err-fond": "#451019", "badge-err-texte": "#ffb3ba",
        "badge-warn-fond": "#33230c", "badge-warn-texte": "#ffcf87",
        "badge-info-fond": "#0d2a42", "badge-info-texte": "#8fd0ff",
        "badge-violet-fond": "#241a45", "badge-violet-texte": "#d0bfff",
        "badge-or-fond": "#451019", "badge-or-texte": "#f8dd9f",
        "badge-neutre-fond": "#3d1c26", "badge-neutre-texte": "#f0dcd2",
        "scene-fond": "#0f0509", "scene-texte": "#f8dd9f",
    },
}
THEMES80 = tuple(THEME_TOKENS)


def relative_luminance(hex_color: str) -> float:
    """Luminance relative WCAG 2.x d'une couleur #rrggbb."""
    text = str(hex_color).strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", text):
        raise ValueError(f"Couleur invalide : {hex_color!r}")
    channels = [int(text[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
              for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(foreground: str, background: str) -> float:
    """Ratio de contraste WCAG entre deux couleurs #rrggbb."""
    lum1, lum2 = sorted((relative_luminance(foreground),
                         relative_luminance(background)), reverse=True)
    return (lum1 + 0.05) / (lum2 + 0.05)


def _theme_css() -> str:
    """Blocs de jetons générés depuis THEME_TOKENS (source unique).

    Le thème par défaut (noir/or) est posé sur ``body`` pour couvrir
    aussi solstice/anniversaire et l'absence de classe ; chaque
    thème nommé surcharge via ``body.theme-<nom>``, la convention
    déjà servie par views.layout / identity.THEMES.
    """
    blocks = []
    for name, tokens in THEME_TOKENS.items():
        selector = "body" if name == "noir-or" else f"body.theme-{name}"
        decls = ";".join(f"--v80-{key}:{value}"
                         for key, value in tokens.items())
        blocks.append(f"{selector}{{{decls}}}")
    # Noir/or explicite = mêmes jetons que le défaut.
    decls = ";".join(f"--v80-{key}:{value}"
                     for key, value in THEME_TOKENS["noir-or"].items())
    blocks.append(f"body.theme-noir-or{{{decls}}}")
    return "\n".join(blocks)


def _width_classes() -> str:
    """Largeurs quantifiées 0–100 % (CSP : aucun attribut style)."""
    return "".join(f".v80-w-{n}{{width:{n}%}}"
                   f".v80-sx-{n}{{transform:scaleX({n / 100:.2f})}}"
                   for n in range(101))


def _delay_classes() -> str:
    """Délais d'entrée en cascade, quantifiés (CSP)."""
    return "".join(f".v80-d{n}{{animation-delay:{n * 70}ms}}"
                   for n in range(1, 13))


_CSS80_BASE = r"""
/* ===== IMPERIUM OS V8 — Obsidienne & or liquide (domaine D) =====
   Aucune ressource externe. Jetons --v80-* générés depuis
   THEME_TOKENS (contrastes AAA prouvés par tests/test_v8_design.py).
   CSP : bloc <style nonce="__IMPERIUM_CSP_NONCE__"> à nonce, aucun attribut style, aucun on*=. */
:root{
--v80-serif:Georgia,"Palatino Linotype","Book Antiqua",serif;
--v80-sans:"Segoe UI",system-ui,-apple-system,Roboto,Helvetica,Arial,sans-serif;
--v80-mono:"Cascadia Mono",Consolas,"SF Mono",monospace;
--v80-r-sm:10px;--v80-r-md:16px;--v80-r-lg:22px;--v80-r-xl:30px;
--v80-ombre:0 30px 80px rgba(0,0,0,.55),0 4px 18px rgba(0,0,0,.4);
--v80-ombre-or:0 18px 50px rgba(0,0,0,.5),0 0 0 1px rgba(232,199,102,.22),
 0 0 42px rgba(232,199,102,.14);
--v80-duree:.22s;--v80-duree-lente:.6s;
--v80-ease:cubic-bezier(.22,.9,.28,1)}
.v80{color:var(--v80-text);font-family:var(--v80-sans)}
.v80 ::selection{background:var(--v80-gold);color:var(--v80-on-gold)}
/* -- fond vivant : aurore lente + grain fin, derrière tout -- */
.v80-aurora{position:relative;isolation:isolate;overflow:hidden;
 border-radius:var(--v80-r-xl)}
.v80-aurora::before,.v80-aurora::after{content:"";position:absolute;
 inset:-40%;z-index:-2;pointer-events:none;
 background:
  radial-gradient(38% 30% at 78% 12%,rgba(232,199,102,.34),transparent 70%),
  radial-gradient(42% 36% at 12% 88%,rgba(90,80,220,.30),transparent 72%),
  radial-gradient(30% 26% at 55% 55%,rgba(232,199,102,.13),transparent 70%);
 animation:v80-aurora 26s ease-in-out infinite alternate}
.v80-aurora::after{z-index:-1;inset:0;opacity:.5;
 background-image:radial-gradient(rgba(246,220,143,.16) .6px,transparent .7px);
 background-size:4px 4px;animation:none}
@keyframes v80-aurora{from{transform:translate3d(-2%,-1%,0) scale(1)}
 to{transform:translate3d(2%,2%,0) scale(1.08)}}
/* -- typographie display -- */
.v80-kicker{overflow-wrap:anywhere;letter-spacing:.42em;text-transform:uppercase;font-size:.72rem;
 font-weight:700;color:var(--v80-gold)}
.v80-display{overflow-wrap:break-word;font-family:var(--v80-serif);font-weight:600;line-height:1.04;
 letter-spacing:.01em;text-wrap:balance;color:var(--v80-text)}
.v80-display .v80-or{color:var(--v80-gold2);
 background:linear-gradient(100deg,var(--v80-gold3),var(--v80-gold) 38%,
 var(--v80-gold2) 55%,var(--v80-gold) 72%,var(--v80-gold3));
 -webkit-background-clip:text;background-clip:text;
 -webkit-text-fill-color:transparent}
.v80-lead{color:var(--v80-muted);line-height:1.7;max-width:68ch}
.v80-num{font-variant-numeric:tabular-nums lining-nums}
.v80-filet{height:1px;border:0;margin:1.4rem 0;
 background:linear-gradient(90deg,transparent,var(--v80-gold),transparent);
 opacity:.65}
/* -- héros : la claque à l'allumage -- */
.v80-hero{position:relative;padding:clamp(2rem,6vw,4.5rem);
 background:linear-gradient(160deg,var(--v80-panel2),var(--v80-panel) 55%,
 var(--v80-bg2));border:1px solid var(--v80-line);
 box-shadow:var(--v80-ombre-or);text-align:center}
.v80-hero .v80-display{font-size:clamp(2.4rem,7vw,4.6rem);margin:.6rem 0}
.v80-hero .v80-lead{margin:0 auto}
.v80-hero-cta{display:flex;flex-wrap:wrap;gap:.8rem;justify-content:center;
 margin-top:1.8rem}
.v80-crest{width:clamp(84px,14vw,128px);height:auto;color:var(--v80-gold);
 filter:drop-shadow(0 0 18px rgba(232,199,102,.45))}
.v80-crest .v80-trace{stroke-dasharray:340;stroke-dashoffset:340;
 animation:v80-trace 2.2s var(--v80-ease) forwards}
.v80-crest .v80-anneau{transform-origin:60px 60px;
 animation:v80-rotation 40s linear infinite}
@keyframes v80-trace{to{stroke-dashoffset:0}}
@keyframes v80-rotation{to{transform:rotate(360deg)}}
.v80-hero-stats{display:grid;gap:1rem;margin-top:2.2rem;
 grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
/* -- boutons : or liquide à reflet, verre, danger -- */
.v80-btn{position:relative;display:inline-flex;align-items:center;
 justify-content:center;gap:.55rem;min-height:44px;padding:.7rem 1.5rem;
 border-radius:999px;border:1px solid transparent;cursor:pointer;
 font:700 .82rem/1 var(--v80-sans);letter-spacing:.14em;
 text-transform:uppercase;text-decoration:none;overflow:hidden;
 transition:transform var(--v80-duree) var(--v80-ease),
  box-shadow var(--v80-duree),border-color var(--v80-duree)}
.v80-btn-or{color:var(--v80-on-gold);
 background:linear-gradient(115deg,var(--v80-gold3),var(--v80-gold) 45%,
 var(--v80-gold2) 60%,var(--v80-gold));
 box-shadow:0 10px 28px rgba(0,0,0,.45),inset 0 1px 0 rgba(255,255,255,.55)}
.v80-btn-or::after{content:"";position:absolute;inset:0;
 background:linear-gradient(105deg,transparent 35%,
 rgba(255,255,255,.55) 50%,transparent 65%);
 transform:translateX(-120%);transition:transform .7s var(--v80-ease)}
.v80-btn-or:hover::after{transform:translateX(120%)}
.v80-btn-verre{color:var(--v80-gold2);background:rgba(246,220,143,.06);
 border-color:var(--v80-gold3);backdrop-filter:blur(8px)}
.v80-btn-danger{color:var(--v80-badge-err-texte);
 background:var(--v80-badge-err-fond);border-color:var(--v80-danger)}
.v80-btn:hover{transform:translateY(-2px);text-decoration:none}
.v80-btn:active{transform:translateY(0) scale(.985)}
.v80-btn:focus-visible,.v80 a:focus-visible,.v80 button:focus-visible,
.v80 input:focus-visible,.v80 select:focus-visible,
.v80 textarea:focus-visible,.v80 [tabindex]:focus-visible{
 outline:3px solid var(--v80-focus);outline-offset:3px;
 box-shadow:0 0 0 6px var(--v80-bg)}
.v80-btn[disabled],.v80-btn[aria-disabled="true"]{opacity:.78;
 cursor:not-allowed;transform:none}
/* -- cartes verre/or -- */
.v80-grid{display:grid;gap:1.15rem;
 grid-template-columns:repeat(auto-fit,minmax(min(270px,100%),1fr))}
.v80-card{position:relative;padding:1.5rem;border-radius:var(--v80-r-lg);
 color:var(--v80-text);
 background:linear-gradient(165deg,var(--v80-panel2),var(--v80-panel));
 border:1px solid var(--v80-line);box-shadow:var(--v80-ombre);
 overflow:hidden}
.v80-card::before{content:"";position:absolute;inset:0 0 auto 0;height:1px;
 background:linear-gradient(90deg,transparent,var(--v80-gold),transparent)}
.v80-card-verre{background:linear-gradient(165deg,
 rgba(246,220,143,.09),rgba(246,220,143,.02) 55%,transparent),
 linear-gradient(165deg,var(--v80-panel2),var(--v80-panel));
 backdrop-filter:blur(10px)}
.v80-card-hover{transition:transform var(--v80-duree-lente) var(--v80-ease),
 box-shadow var(--v80-duree-lente),border-color var(--v80-duree)}
.v80-card-hover:hover{transform:translateY(-5px);
 border-color:var(--v80-gold3);box-shadow:var(--v80-ombre-or)}
.v80-card h2,.v80-card h3{font-family:var(--v80-serif);line-height:1.25}
.v80-stat-label{letter-spacing:.3em;text-transform:uppercase;
 font-size:.7rem;font-weight:700;color:var(--v80-faint)}
.v80-stat-valeur{font-family:var(--v80-serif);
 font-size:clamp(1.9rem,4vw,2.7rem);line-height:1.1;color:var(--v80-gold2);overflow-wrap:anywhere;
 font-variant-numeric:tabular-nums}
.v80-stat-note{color:var(--v80-muted);font-size:.9rem;line-height:1.55}
/* -- badges à pastille -- */
.v80-badge{display:inline-flex;align-items:center;gap:.45rem;
 padding:.28rem .8rem;border-radius:999px;border:1px solid currentColor;
 font-size:.74rem;font-weight:700;letter-spacing:.08em;
 text-transform:uppercase;max-width:100%;overflow-wrap:anywhere;text-align:center}
.v80-badge::before{content:"";width:.5rem;height:.5rem;border-radius:50%;
 background:currentColor;flex:none}
.v80-badge-ok{background:var(--v80-badge-ok-fond);color:var(--v80-badge-ok-texte)}
.v80-badge-err{background:var(--v80-badge-err-fond);color:var(--v80-badge-err-texte)}
.v80-badge-warn{background:var(--v80-badge-warn-fond);color:var(--v80-badge-warn-texte)}
.v80-badge-info{background:var(--v80-badge-info-fond);color:var(--v80-badge-info-texte)}
.v80-badge-violet{background:var(--v80-badge-violet-fond);color:var(--v80-badge-violet-texte)}
.v80-badge-or{background:var(--v80-badge-or-fond);color:var(--v80-badge-or-texte)}
.v80-badge-neutre{background:var(--v80-badge-neutre-fond);color:var(--v80-badge-neutre-texte)}
.v80-badge-pulse::before{animation:v80-pulse 1.8s ease-in-out infinite}
@keyframes v80-pulse{0%,100%{opacity:1;transform:scale(1)}
 50%{opacity:.45;transform:scale(.72)}}
/* -- jauges -- */
.v80-jauge{height:12px;border-radius:999px;overflow:hidden;
 background:var(--v80-panel2);border:1px solid var(--v80-line);
 box-shadow:inset 0 2px 6px rgba(0,0,0,.5)}
.v80-jauge>i{display:block;height:100%;width:100%;border-radius:999px;
 transform-origin:left center;
 background:linear-gradient(90deg,var(--v80-gold3),var(--v80-gold),
 var(--v80-gold2));box-shadow:0 0 14px rgba(232,199,102,.55);
 transition:transform 1s var(--v80-ease)}
.v80-jauge-ok>i{background:linear-gradient(90deg,#0c6b45,var(--v80-ok))}
.v80-jauge-warn>i{background:linear-gradient(90deg,#8a5a00,var(--v80-warn))}
.v80-jauge-err>i{background:linear-gradient(90deg,#8f1d27,var(--v80-danger))}
.v80-jauge-legende{display:flex;justify-content:space-between;gap:1rem;
 color:var(--v80-muted);font-size:.88rem;margin-top:.45rem;
 font-variant-numeric:tabular-nums}
/* -- champs -- */
.v80-champ{display:block;margin:1rem 0}
.v80-champ>span{display:block;margin-bottom:.4rem;font-weight:700;
 letter-spacing:.06em;color:var(--v80-muted);font-size:.88rem}
.v80-champ input,.v80-champ select,.v80-champ textarea{width:100%;
 min-height:44px;padding:.7rem 1rem;border-radius:var(--v80-r-sm);
 color:var(--v80-text);background:var(--v80-champ-fond);
 border:1px solid var(--v80-champ-bord);
 box-shadow:inset 0 2px 8px rgba(0,0,0,.35);
 font:400 1rem/1.45 var(--v80-sans);
 transition:border-color var(--v80-duree),box-shadow var(--v80-duree)}
.v80-champ input:focus,.v80-champ select:focus,.v80-champ textarea:focus{
 border-color:var(--v80-gold);outline:3px solid var(--v80-focus);
 outline-offset:2px}
.v80-aide{color:var(--v80-faint);font-size:.85rem;margin-top:.35rem}
/* -- tableaux -- */
.v80-table-wrap{overflow-x:auto;scrollbar-gutter:stable;border-radius:var(--v80-r-md);
 border:1px solid var(--v80-line);box-shadow:var(--v80-ombre)}
.v80-table{width:100%;border-collapse:collapse;background:var(--v80-panel);
 color:var(--v80-text);font-variant-numeric:tabular-nums}
.v80-table caption{text-align:left;padding:1rem 1.2rem .4rem;
 font-family:var(--v80-serif);font-size:1.1rem;color:var(--v80-gold2)}
.v80-table th{position:sticky;top:0;text-align:left;padding:.85rem 1.2rem;
 letter-spacing:.18em;text-transform:uppercase;font-size:.7rem;
 color:var(--v80-faint);background:var(--v80-panel2);
 border-bottom:1px solid var(--v80-gold3)}
.v80-table td{padding:.8rem 1.2rem;border-bottom:1px solid var(--v80-line);
 line-height:1.5}
.v80-table tbody tr{transition:background var(--v80-duree)}
.v80-table tbody tr:nth-child(even){background:rgba(246,220,143,.035)}
.v80-table tbody tr:hover{background:rgba(246,220,143,.09)}
/* -- alertes, états vide / erreur / chargement -- */
.v80-alerte{display:flex;gap:.9rem;align-items:flex-start;
 padding:1.05rem 1.25rem;border-radius:var(--v80-r-md);
 border:1px solid;line-height:1.6;margin:1rem 0}
.v80-alerte-ok{background:var(--v80-badge-ok-fond);color:var(--v80-badge-ok-texte)}
.v80-alerte-err{background:var(--v80-badge-err-fond);color:var(--v80-badge-err-texte)}
.v80-alerte-warn{background:var(--v80-badge-warn-fond);color:var(--v80-badge-warn-texte)}
.v80-alerte-info{background:var(--v80-badge-info-fond);color:var(--v80-badge-info-texte)}
.v80-vide{text-align:center;padding:clamp(1.8rem,5vw,3.2rem) 1.5rem;
 border:1px dashed var(--v80-gold3);border-radius:var(--v80-r-lg);
 background:radial-gradient(60% 90% at 50% 0%,rgba(232,199,102,.12),
 transparent 70%),var(--v80-panel);color:var(--v80-muted)}
.v80-vide svg{width:112px;height:auto;color:var(--v80-gold);margin:0 auto .8rem;
 display:block;filter:drop-shadow(0 0 14px rgba(232,199,102,.35))}
.v80-vide h2,.v80-vide h3{font-family:var(--v80-serif);color:var(--v80-text);
 margin-bottom:.5rem}
.v80-vide p{max-width:52ch;margin:0 auto 1.2rem;line-height:1.65}
.v80-squelette{position:relative;overflow:hidden;border-radius:var(--v80-r-sm);
 background:var(--v80-panel2);min-height:1rem}
.v80-squelette::after{content:"";position:absolute;inset:0;
 background:linear-gradient(100deg,transparent 30%,
 rgba(246,220,143,.18) 50%,transparent 70%);
 animation:v80-reflet 1.6s ease-in-out infinite}
@keyframes v80-reflet{from{transform:translateX(-100%)}
 to{transform:translateX(100%)}}
.v80-squelette-titre{height:1.7rem;width:55%;margin-bottom:.9rem}
.v80-squelette-ligne{height:.95rem;margin-bottom:.65rem}
.v80-squelette-courte{width:68%}
/* -- graphiques SVG -- */
.v80-graph{width:100%;min-width:540px;height:auto;display:block}
.v80-graph-wrap{overflow-x:auto;scrollbar-gutter:stable;margin:0}
.v80-graph-wrap:focus-visible{outline:3px solid var(--v80-focus);outline-offset:2px}
.v80-graph text{fill:var(--v80-muted);font:600 11px var(--v80-sans);
 font-variant-numeric:tabular-nums}
.v80-graph .v80-graph-valeur{fill:var(--v80-gold2);font-weight:700}
.v80-graph .v80-graph-axe{stroke:var(--v80-line);stroke-width:1}
.v80-graph .v80-graph-barre{transition:opacity var(--v80-duree)}
.v80-graph .v80-graph-barre:hover{opacity:.82}
.v80-sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;
 overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
/* -- icônes -- */
.v80-ico{width:1.25rem;height:1.25rem;flex:none;vertical-align:-.28em}
/* -- entrée en cascade -- */
.v80-entre{animation:v80-entre .8s var(--v80-ease) both}
@keyframes v80-entre{from{opacity:0;transform:translateY(18px)}
 to{opacity:1;transform:none}}
/* -- scènes 3D V8 -- */
.v80-scene{margin:1.4rem 0}
.v80-scene-cadre{position:relative;border:1px solid var(--v80-gold3);
 border-radius:var(--v80-r-lg);overflow:hidden;
 background:radial-gradient(90% 120% at 50% 0%,#141a36,var(--v80-scene-fond) 70%);
 box-shadow:var(--v80-ombre-or)}
.v80-scene-cadre canvas{display:block;width:100%;aspect-ratio:16/10;
 max-height:72vh;touch-action:pan-y;cursor:grab}
.v80-scene-cadre canvas:active{cursor:grabbing}
.v80-table-wrap:focus-visible,.v80-code:focus-visible{outline:3px solid var(--v80-focus);outline-offset:2px}
.v80-scene-cadre canvas:focus-visible{outline:3px solid var(--v80-focus);
 outline-offset:-3px}
.v80-etiquettes{position:absolute;inset:0;pointer-events:none;overflow:hidden}
.v80-etiquette{position:absolute;left:0;top:0;will-change:transform;
 white-space:nowrap;font-size:.72rem;font-weight:700;letter-spacing:.04em;
 color:var(--v80-scene-texte);background:rgba(4,5,12,.78);
 padding:.14rem .55rem;border-radius:999px;
 border:1px solid rgba(232,199,102,.55)}
.v80-scene-controles{display:flex;flex-wrap:wrap;gap:.6rem;margin:.8rem 0}
.v80-scene-controles button{min-height:44px}
.v80-scene-panneau{border-left:4px solid var(--v80-gold)}
.v80-scene-liste{list-style:none;padding:0;display:grid;gap:.55rem;
 grid-template-columns:repeat(auto-fit,minmax(min(250px,100%),1fr))}
.v80-scene-liste li{border:1px solid var(--v80-line);
 border-radius:var(--v80-r-md);padding:.75rem .95rem;
 background:var(--v80-panel);line-height:1.55}
.v80-scene-liste button{font-weight:700;text-align:left;background:none;
 border:0;color:var(--v80-lien);cursor:pointer;padding:.2rem 0;
 font:inherit;min-height:44px}
.v80-scene-liste button:hover{text-decoration:underline}
.v80-repli{padding:.9rem 1.1rem;color:var(--v80-scene-texte);
 background:rgba(56,44,8,.72);line-height:1.6}
.v80-scene-note{color:var(--v80-muted);line-height:1.65}
/* -- responsive -- */
@media(max-width:1100px){.v80-hero{padding:2.2rem 1.4rem}}
@media(max-width:820px){
 .v80-scene-cadre canvas{aspect-ratio:4/3}
 .v80-table td,.v80-table th{padding:.7rem .8rem}}
@media(max-width:560px){
 .v80-hero .v80-display{font-size:2.15rem}
 .v80-btn{width:100%}
 .v80-hero-cta{flex-direction:column}
 .v80-scene-liste{grid-template-columns:1fr}
 .v80-card{padding:1.15rem}}
/* -- mouvement réduit : strict, tout s'arrête -- */
@media(prefers-reduced-motion:reduce){
 .v80-aurora::before,.v80-crest .v80-trace,.v80-crest .v80-anneau,
 .v80-badge-pulse::before,.v80-squelette::after,.v80-entre{
  animation:none!important}
 .v80-crest .v80-trace{stroke-dashoffset:0}
 .v80 *,.v80 *::before,.v80 *::after{
  transition:none!important;scroll-behavior:auto!important}
 .v80-card-hover:hover,.v80-btn:hover{transform:none}}
/* -- couleurs forcées (Windows HC) : le système décide -- */
@media(forced-colors:active){
 .v80-card,.v80-btn,.v80-badge,.v80-alerte,.v80-vide,.v80-table-wrap,
 .v80-scene-cadre{border:1px solid ButtonText}
 .v80-display .v80-or{-webkit-text-fill-color:CanvasText;color:CanvasText}
 .v80-jauge>i{background:Highlight}
 .v80-aurora::before,.v80-aurora::after{display:none}
 :focus-visible{outline:3px solid Highlight;box-shadow:none}}
@media print{
 .v80-aurora::before,.v80-aurora::after,.v80-scene-controles{display:none}
 .v80-card,.v80-hero{box-shadow:none;border:1px solid #999}}
"""

_CSS80_CHARTS = """
.v80-stop-or1{stop-color:var(--v80-gold3)}
.v80-stop-or2{stop-color:var(--v80-gold)}
.v80-stop-or3{stop-color:var(--v80-gold2)}
.v80-stop-ok{stop-color:var(--v80-ok)}
.v80-stop-info{stop-color:var(--v80-info)}
.v80-stop-violet{stop-color:var(--v80-violet)}
.v80-stop-danger{stop-color:var(--v80-danger)}
.v80-graph .v80-ligne{fill:none;stroke:var(--v80-gold);stroke-width:2.5;
 stroke-linecap:round;stroke-linejoin:round}
.v80-graph .v80-point{fill:var(--v80-gold2);stroke:var(--v80-bg);
 stroke-width:1.5}
.v80-graph .v80-anneau-fond{fill:none;stroke:var(--v80-panel2)}
.v80-trait-or{stroke:var(--v80-gold)}.v80-trait-info{stroke:var(--v80-info)}
.v80-trait-violet{stroke:var(--v80-violet)}.v80-trait-ok{stroke:var(--v80-ok)}
.v80-trait-danger{stroke:var(--v80-danger)}.v80-trait-or3{stroke:var(--v80-gold3)}
.v80-graph .v80-anneau-or{fill:none;stroke:var(--v80-gold);
 stroke-linecap:round}
"""

_CSS80_EXTRA = r"""
/* -- composants V8 complémentaires -- */
.v80-toast{display:flex;gap:.8rem;align-items:flex-start;max-width:26rem;
 padding:1rem 1.2rem;border-radius:var(--v80-r-md);color:var(--v80-text);
 background:linear-gradient(165deg,var(--v80-panel2),var(--v80-panel));
 border:1px solid var(--v80-gold3);box-shadow:var(--v80-ombre-or);
 animation:v80-entre .5s var(--v80-ease) both}
.v80-accordeon{border:1px solid var(--v80-line);border-radius:var(--v80-r-md);
 background:var(--v80-panel);overflow:hidden}
.v80-accordeon summary{min-height:44px;display:flex;align-items:center;
 gap:.7rem;padding:.9rem 1.2rem;cursor:pointer;font-weight:700;
 color:var(--v80-gold2);list-style:none}
.v80-accordeon summary::-webkit-details-marker{display:none}
.v80-accordeon summary::after{content:"◆";margin-left:auto;
 color:var(--v80-gold);transition:transform var(--v80-duree)}
.v80-accordeon[open ] summary::after{transform:rotate(180deg)}
.v80-accordeon>div{padding:0 1.2rem 1.1rem;color:var(--v80-muted);
 line-height:1.65}
.v80-etapes{display:flex;flex-wrap:wrap;gap:.6rem;list-style:none;padding:0}
.v80-etapes li{display:flex;align-items:center;gap:.6rem;color:var(--v80-muted)}
.v80-etapes .v80-etape-num{width:2rem;height:2rem;border-radius:50%;
 display:grid;place-items:center;font-weight:800;flex:none;
 border:1px solid var(--v80-gold3);color:var(--v80-gold2);
 background:var(--v80-panel2);font-variant-numeric:tabular-nums}
.v80-etapes .v80-etape-faite .v80-etape-num{color:var(--v80-on-gold);
 background:linear-gradient(135deg,var(--v80-gold),var(--v80-gold2))}
.v80-etapes .v80-etape-courante{color:var(--v80-text);font-weight:700}
.v80-chip{display:inline-flex;align-items:center;gap:.6rem;padding:.3rem .9rem
 .3rem .3rem;border-radius:999px;border:1px solid var(--v80-line);
 background:var(--v80-panel2);color:var(--v80-text);font-weight:600}
.v80-chip .v80-avatar{width:2rem;height:2rem;border-radius:50%;flex:none;
 display:grid;place-items:center;font-family:var(--v80-serif);
 font-weight:700;color:var(--v80-on-gold);
 background:linear-gradient(135deg,var(--v80-gold3),var(--v80-gold2))}
.v80 kbd{padding:.12rem .5rem;border-radius:6px;border:1px solid var(--v80-line);
 border-bottom-width:3px;background:var(--v80-panel2);color:var(--v80-gold2);
 font:600 .82rem var(--v80-mono)}
.v80-code{padding:1.1rem 1.3rem;border-radius:var(--v80-r-md);overflow-x:auto;scrollbar-gutter:stable;
 background:var(--v80-champ-fond);border:1px solid var(--v80-line);
 color:var(--v80-text);font:400 .9rem/1.65 var(--v80-mono)}
.v80-citation{border-left:3px solid var(--v80-gold);padding:.4rem 0 .4rem 1.3rem;
 font-family:var(--v80-serif);font-size:1.2rem;line-height:1.55;
 color:var(--v80-gold2)}
.v80-ornement{display:flex;align-items:center;gap:1rem;color:var(--v80-gold);
 margin:1.8rem 0}
.v80-ornement::before,.v80-ornement::after{content:"";flex:1;height:1px;
 background:linear-gradient(90deg,transparent,var(--v80-gold),transparent)}
.v80-onglets{display:flex;flex-wrap:wrap;gap:.4rem;border-bottom:1px solid
 var(--v80-line);padding-bottom:.6rem}
.v80-onglets a{min-height:44px;display:inline-flex;align-items:center;
 padding:.55rem 1.1rem;border-radius:999px;color:var(--v80-muted);
 text-decoration:none;font-weight:700;letter-spacing:.05em;
 transition:color var(--v80-duree),background var(--v80-duree)}
.v80-onglets a:hover{color:var(--v80-gold2)}
.v80-onglets a[aria-current="page"]{color:var(--v80-on-gold);
 background:linear-gradient(115deg,var(--v80-gold),var(--v80-gold2))}
.v80-heat-0{fill:var(--v80-panel2)}.v80-heat-1{fill:var(--v80-gold3)}
.v80-heat-2{fill:var(--v80-gold)}.v80-heat-3{fill:var(--v80-gold2)}
@media(prefers-reduced-motion:reduce){
 .v80-toast{animation:none!important}
 .v80-accordeon summary::after{transition:none!important}}
/* -- 8.0.1 accessibilité globale -- */
body{color-scheme:dark}
body.theme-clair{color-scheme:light}
.v80-sousnav{display:flex;flex-wrap:wrap;gap:.4rem;margin:1rem 0}
.v80-sousnav-lien{min-height:44px;display:inline-flex;align-items:center;
 padding:.55rem 1rem;border-radius:999px;border:1px solid var(--v80-line);
 color:var(--v80-muted);text-decoration:none;font-weight:700}
.v80-sousnav-lien:hover{color:var(--v80-gold2)}
.v80-sousnav-lien[aria-current="page"]{color:var(--v80-on-gold);
 background:linear-gradient(115deg,var(--v80-gold),var(--v80-gold2))}
@media(max-width:920px){
 main{scroll-margin-top:88px}
 .sidebar{scroll-padding-inline:1rem}
 .sidebar-foot{position:sticky;right:0;flex:none;
  background:var(--panel,#0d1020);padding-left:.6rem;
  box-shadow:-18px 0 24px rgba(0,0,0,.45)}}
@media(prefers-contrast:more){
 .v80-card,.v80-table-wrap,.v80-accordeon,.v80-sousnav-lien{
  border-color:var(--v80-gold2)}
 .v80-stat-note,.v80-lead,.v80-aide,.v80-scene-note{color:var(--v80-text)}
 .v80-kicker,.v80-stat-label{color:var(--v80-gold2)}}
"""

CSS80 = _CSS80_BASE + _CSS80_CHARTS + _CSS80_EXTRA + "\n" + _theme_css() + "\n" + _width_classes() \
    + "\n" + _delay_classes()


def style_element() -> str:
    """Bloc ``<style nonce="__IMPERIUM_CSP_NONCE__">`` V8, prêt pour le nonce CSP de web.py.

    ``apply_csp_nonce`` injecte ``nonce="…"`` dans chaque
    ``<style nonce="__IMPERIUM_CSP_NONCE__">``/``<script nonce="__IMPERIUM_CSP_NONCE__">`` servi : aucun ``unsafe-inline`` requis,
    aucun attribut ``style=`` émis par ce module.
    """
    return f"<style nonce='__IMPERIUM_CSP_NONCE__'>{CSS80}</style>"


# ------------------------------------------------------------------ icônes
# Originales, cohérentes : grille 24, trait 1,7, bouts et jointures
# ronds, aucun remplissage sauf pastilles. currentColor uniquement.
ICONS80 = {
    "couronne": '<path d="M4 18h16M5 18l-1.2-9L9 13l3-7 3 7 5.2-4L19 18"/><circle cx="12" cy="4" r="1"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.7 2.6 4 5.7 4 9s-1.3 6.4-4 9c-2.7-2.6-4-5.7-4-9s1.3-6.4 4-9z"/>',
    "bouclier": '<path d="M12 3l7 2.6V11c0 4.8-3 8.4-7 10-4-1.6-7-5.2-7-10V5.6z"/><path d="M9 11.5l2 2 4-4.5"/>',
    "eclair": '<path d="M13 2L4.5 13.5H11L9.5 22 19 10h-6.5z"/>',
    "archive": '<path d="M4 5h16M5 5v14h14V5M3 5l1.5-2h15L21 5M9.5 12h5"/>',
    "colonne": '<path d="M4 21h16M6 21V9M10 21V9M14 21V9M18 21V9M3 9l9-6 9 6z"/>',
    "balance": '<path d="M12 4v16M6 20h12M12 6L6 8l6-2 6 2M6 8l-2.5 5a3.5 3.5 0 0 0 5 0L6 8zM18 8l-2.5 5a3.5 3.5 0 0 0 5 0L18 8z"/>',
    "horloge": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "etoile": '<path d="M12 3l2.7 5.6 6.1.8-4.5 4.2 1.1 6.1L12 16.9l-5.4 2.8 1.1-6.1L3.2 9.4l6.1-.8z"/>',
    "cle": '<circle cx="8" cy="15" r="4.5"/><path d="M11.5 11.5L20 3M16.5 6.5l3 3M13.8 9.2l2.2 2.2"/>',
    "oeil": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3.2"/>',
    "flamme": '<path d="M12 3s5.5 4.6 5.5 9.5a5.5 5.5 0 0 1-11 0C6.5 9 9 7 9.5 4.5c1.2 1.4 2 2.4 2.5 4C12.8 6.4 12.4 4.6 12 3z"/>',
    "lune": '<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z"/>',
    "diamant": '<path d="M7 4h10l3.5 5L12 20 3.5 9zM3.5 9h17M12 20L8.5 9 12 4l3.5 5z"/>',
    "reseau": '<circle cx="12" cy="5" r="2.4"/><circle cx="5" cy="19" r="2.4"/><circle cx="19" cy="19" r="2.4"/><path d="M10.8 7L6.4 16.8M13.2 7l4.4 9.8M7.4 19h9.2"/>',
    "trone": '<path d="M7 21v-8M17 21v-8M7 13h10M8 13V5l4 3 4-3v8M5 21h14"/>',
    "parchemin": '<path d="M7 4h11a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H7M7 4a2 2 0 1 0 0 4h11M10 11h7M10 15h5"/>',
    "alerte": '<path d="M12 4L2.8 20h18.4zM12 10v4.5"/><circle cx="12" cy="17.2" r=".6"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="M8.2 12.4l2.6 2.6 5-5.6"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><circle cx="12" cy="8" r=".6"/>',
}


def icon(name: str, label: str = "") -> str:
    """Icône SVG originale ; décorative sauf si ``label`` est fourni."""
    path = ICONS80.get(str(name), ICONS80["etoile"])
    aria = (f'role="img" aria-label="{esc(label)}"' if label
            else 'aria-hidden="true"')
    return (f'<svg class="v80-ico" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-linejoin="round" '
            f'{aria}>{path}</svg>')


def crest80() -> str:
    """Blason V8 : anneau orbital, losange tracé, couronne — original."""
    return (
        '<svg class="v80-crest" viewBox="0 0 120 120" role="img" '
        'aria-label="Blason impérial V8">'
        '<g class="v80-anneau"><circle cx="60" cy="60" r="54" fill="none" '
        'stroke="currentColor" stroke-width="1.2" stroke-dasharray="3 7"/>'
        '<circle cx="114" cy="60" r="3" fill="currentColor"/></g>'
        '<path class="v80-trace" d="M60 14 L100 60 L60 106 L20 60 Z" '
        'fill="none" stroke="currentColor" stroke-width="2"/>'
        '<path d="M40 72 L45 50 L55 62 L60 46 L65 62 L75 50 L80 72 Z" '
        'fill="currentColor"/>'
        '<rect x="40" y="76" width="40" height="4" fill="currentColor"/>'
        '<circle cx="60" cy="90" r="3" fill="currentColor"/></svg>')


# -------------------------------------------------------------- composants
_BADGE_KINDS = ("ok", "err", "warn", "info", "violet", "or", "neutre")


def badge80(text, kind: str = "neutre", pulse: bool = False) -> str:
    """Petit badge d'état coloré ; le texte porte l'information, pas la couleur seule."""
    kind = kind if kind in _BADGE_KINDS else "neutre"
    extra = " v80-badge-pulse" if pulse else ""
    return f'<span class="v80-badge v80-badge-{kind}{extra}">{esc(text)}</span>'


def link_button(label, href, kind: str = "or", icon_name: str = "") -> str:
    """Bouton-lien ; href filtré par liste blanche interne (anti-XSS)."""
    safe = safe_internal_href(href) or "#"
    kind = kind if kind in ("or", "verre", "danger") else "or"
    ico = icon(icon_name) if icon_name else ""
    return (f'<a class="v80-btn v80-btn-{kind}" href="{esc(safe)}">'
            f'{ico}{esc(label)}</a>')


def _bounded_pct(value) -> int:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(number):
        return 0
    return max(0, min(100, round(number)))


def gauge80(label, percent, detail: str = "", kind: str = "") -> str:
    """Jauge accessible : progressbar, largeur quantifiée en classe."""
    pct = _bounded_pct(percent)
    cls = f" v80-jauge-{kind}" if kind in ("ok", "warn", "err") else ""
    return (
        f'<div><div class="v80-jauge{cls}" role="progressbar" '
        f'aria-label="{esc(label)}" aria-valuemin="0" aria-valuemax="100" '
        f'aria-valuenow="{pct}"><i class="v80-sx-{pct}"></i></div>'
        f'<div class="v80-jauge-legende"><span>{esc(label)}</span>'
        f'<span>{esc(detail) if detail else str(pct) + " %"}</span>'
        f'</div></div>')


def _delay_cls(delay) -> str:
    try:
        step = int(delay)
    except (TypeError, ValueError, OverflowError):
        return ""
    return f" v80-entre v80-d{max(1, min(12, step))}" if step else ""


def stat_card(label, value, note: str = "", icon_name: str = "",
              delay: int = 0) -> str:
    """Carte compteur : libellé, grande valeur, note et icône optionnels."""
    delay_cls = _delay_cls(delay)
    ico = icon(icon_name) + " " if icon_name else ""
    return (
        f'<article class="v80-card v80-card-verre v80-card-hover{delay_cls}">'
        f'<p class="v80-stat-label">{ico}{esc(label)}</p>'
        f'<p class="v80-stat-valeur">{esc(value)}</p>'
        + (f'<p class="v80-stat-note">{esc(note)}</p>' if note else "")
        + '</article>')


def card80(title, body_html: str, kicker: str = "", delay: int = 0) -> str:
    """Carte verre/or. ``body_html`` est du HTML déjà échappé par
    l'appelant (composants de ce module) ; le titre est échappé ici."""
    delay_cls = _delay_cls(delay)
    kick = f'<p class="v80-kicker">{esc(kicker)}</p>' if kicker else ""
    return (f'<article class="v80-card v80-card-verre{delay_cls}">{kick}'
            f'<h2>{esc(title)}</h2>{body_html}</article>')


def section_head(kicker, title, lead: str = "", level: int = 2) -> str:
    """En-tête de section : kicker espacé, titre display, texte d'introduction."""
    tag = "h1" if level == 1 else "h2"
    return (f'<p class="v80-kicker">{esc(kicker)}</p>'
            f'<{tag} class="v80-display">{esc(title)}</{tag}>'
            + (f'<p class="v80-lead">{esc(lead)}</p>' if lead else ""))


def hero(kicker, title_before, title_gold, lead, actions_html: str = "",
         stats_html: str = "") -> str:
    """Héros « claque » : aurore, blason tracé, or liquide, compteurs."""
    return (
        '<section class="v80 v80-hero v80-aurora">'
        + crest80()
        + f'<p class="v80-kicker v80-entre">{esc(kicker)}</p>'
        + f'<h1 class="v80-display v80-entre v80-d2">{esc(title_before)} '
          f'<span class="v80-or">{esc(title_gold)}</span></h1>'
        + f'<p class="v80-lead v80-entre v80-d3">{esc(lead)}</p>'
        + (f'<div class="v80-hero-cta v80-entre v80-d4">{actions_html}</div>'
           if actions_html else "")
        + (f'<div class="v80-hero-stats">{stats_html}</div>'
           if stats_html else "")
        + '</section>')


_ALERT_ICONS = {"ok": "check", "err": "alerte", "warn": "alerte",
                "info": "info"}


def alert80(text, kind: str = "info") -> str:
    """Alerte V8 avec icône ; rôle alert pour les erreurs, status sinon."""
    kind = kind if kind in _ALERT_ICONS else "info"
    role = "alert" if kind == "err" else "status"
    return (f'<div class="v80-alerte v80-alerte-{kind}" role="{role}">'
            f'{icon(_ALERT_ICONS[kind])}<p>{esc(text)}</p></div>')


# Illustrations d'états vides : trait d'or original, une par famille.
_EMPTY_ART = {
    "trone": ('<path d="M28 96V58M84 96V58M28 58h56M34 58V26l22 16 22-16v32'
              'M18 96h76M14 104h84"/><circle cx="56" cy="18" r="4"/>'),
    "globe": ('<circle cx="56" cy="52" r="36"/><path d="M20 52h72'
              'M56 16c11 10 16 22 16 36S67 78 56 88c-11-10-16-22-16-36'
              'S45 26 56 16zM8 96h96"/>'),
    "archive": ('<path d="M24 96V38M44 96V38M68 96V38M88 96V38'
                'M14 38l42-24 42 24zM12 96h88M12 104h88"/>'),
    "constellation": ('<circle cx="26" cy="30" r="3"/><circle cx="56" cy="18" r="4"/>'
                      '<circle cx="86" cy="38" r="3"/><circle cx="66" cy="72" r="4"/>'
                      '<circle cx="34" cy="84" r="3"/>'
                      '<path d="M26 30L56 18l30 20-20 34-32 12 22-54z"/>'),
    "parchemin": ('<path d="M34 14h44a6 6 0 0 1 6 6v68a6 6 0 0 1-6 6H34'
                  'M34 14a6 6 0 1 0 0 12h44M46 42h32M46 58h32M46 74h20"/>'),
}


def empty_state(title, text, art: str = "constellation",
                action_html: str = "") -> str:
    """État vide illustré, honnête : jamais de fausse donnée."""
    paths = _EMPTY_ART.get(str(art), _EMPTY_ART["constellation"])
    return (
        '<section class="v80-vide">'
        f'<svg viewBox="0 0 112 112" fill="none" stroke="currentColor" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true">{paths}</svg>'
        f'<h2>{esc(title)}</h2><p>{esc(text)}</p>{action_html}</section>')


def error_state(title, text, action_html: str = "") -> str:
    """État d'erreur illustré, annoncé aux lecteurs d'écran (role=alert)."""
    return ('<section class="v80-vide" role="alert">'
            f'<svg viewBox="0 0 112 112" fill="none" stroke="currentColor" '
            f'stroke-width="2" stroke-linecap="round" aria-hidden="true">'
            f'{_EMPTY_ART["trone"]}</svg>'
            f'<h2>{esc(title)}</h2><p>{esc(text)}</p>{action_html}</section>')


def loading_state(label: str = "Chargement en cours, Votre Majesté…",
                  demo: bool = False) -> str:
    """Squelette de chargement ; en démo, aucun rôle d'annonce n'est émis."""
    role = "" if demo else ' role="status" aria-busy="true"'
    return (
        f'<div class="v80-card"{role} '
        f'aria-label="{esc(label)}">'
        '<div class="v80-squelette v80-squelette-titre" aria-hidden="true"></div>'
        '<div class="v80-squelette v80-squelette-ligne" aria-hidden="true"></div>'
        '<div class="v80-squelette v80-squelette-ligne" aria-hidden="true"></div>'
        '<div class="v80-squelette v80-squelette-ligne v80-squelette-courte" '
        'aria-hidden="true"></div>'
        f'<span class="v80-sr-only">{esc(label)}</span></div>')


def table80(caption, headers, rows, empty_text: str = "Aucune donnée.") -> str:
    """Tableau V8 ; cellules = texte échappé ici (jamais de HTML brut)."""
    # Type d'abord : une chaîne non vide n'est pas des lignes,
    # elle doit donner l'état vide, pas un tableau vide trompeur.
    if not isinstance(rows, (list, tuple)) or not rows:
        return empty_state(caption, empty_text, art="archive")
    if not isinstance(headers, (list, tuple)):
        headers = []
    head = "".join(f'<th scope="col">{esc(h)}</th>'
                   for h in list(headers)[:12])
    body = "".join(
        "<tr>" + "".join(f"<td>{esc(cell)}</td>"
                         for cell in list(row)[:12]) + "</tr>"
        for row in list(rows)[:200] if isinstance(row, (list, tuple)))
    return (f'<div class="v80-table-wrap" tabindex="0" role="region" '
            f'aria-label="{esc(caption)}"><table class="v80-table">'
            f'<caption>{esc(caption)}</caption><thead><tr>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


# ------------------------------------------------------- graphiques SVG
# Géométrie numérique validée côté serveur ; étiquettes échappées ;
# chaque graphique porte <title>/<desc> et un équivalent texte
# (liste sr-only) — la couleur n'est jamais le seul canal.
_UID_RE = re.compile(r"[^a-z0-9-]")


# itertools.count : next() est atomique sous CPython, deux fils
# du serveur ne peuvent pas recevoir le même identifiant ARIA.
_UID_COUNTER = itertools.count(1)


def _uid(value, default="g") -> str:
    cleaned = _UID_RE.sub("", str(value or "").lower())[:32].strip("-")
    if cleaned:
        return cleaned
    # 8.0.1 : uid absent = unique par appel (deux graphiques sans
    # uid sur une page ne partagent plus les mêmes IDs ARIA).
    return f"{default}-{next(_UID_COUNTER)}"


def _finite(value, default=0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number):
        return default
    return max(-1e15, min(1e15, number))


def _clean_series(series, limit=31):
    """[(label, valeur finie)] bornée ; valeurs sales -> 0 étiqueté."""
    out = []
    if isinstance(series, (str, bytes, dict)) or series is None:
        return out
    try:
        items = iter(series)
    except TypeError:
        return out
    # Sentinelle dédiée : un None légitime dans la série est une
    # valeur sale (-> 0 étiqueté), pas la fin de la série.
    sentinel = object()
    for item in [next(items, sentinel) for _ in range(limit)]:
        if item is sentinel:
            break
        if isinstance(item, dict):
            label, value = item.get("label", ""), item.get("value", 0)
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            label, value = item[0], item[1]
        else:
            label, value = ("" if item is None else item), 0
        out.append((str(label)[:40], _finite(value)))
    return out


def _fmt(value: float) -> str:
    if value == int(value) and abs(value) < 1e15:
        return f"{int(value):,}".replace(",", " ")
    return f"{value:,.1f}".replace(",", " ").replace(".", ",")


def _chart_frame(uid, title, desc, inner, width=640, height=300,
                 series=()):
    items = "".join(f"<li>{esc(label)} : {esc(_fmt(value))}</li>"
                    for label, value in series)
    equiv = (f'<ul class="v80-sr-only">{items}</ul>' if items else "")
    return (f'<figure class="v80-graph-wrap" tabindex="0" role="region" '
            f'aria-label="{esc(title)}"><svg class="v80-graph" viewBox="0 0 {width} {height}" '
            f'role="img" aria-labelledby="{uid}-t {uid}-d">'
            f'<title id="{uid}-t">{esc(title)}</title>'
            f'<desc id="{uid}-d">{esc(desc)}</desc>{inner}</svg>{equiv}'
            f'</figure>')


def chart_bars(title, series, uid="", unit="") -> str:
    """Barres d'or liquide, valeurs réelles étiquetées, négatifs sous l'axe."""
    uid = _uid(uid, "barres")
    data = _clean_series(series, limit=24)
    if not data:
        return empty_state(title, "Aucune valeur réelle à tracer, "
                           "Votre Majesté.", art="constellation")
    width, height, pad, top = 640, 300, 44, 34
    plot_h = height - top - 44
    vmax = max([v for _, v in data] + [0.0])
    vmin = min([v for _, v in data] + [0.0])
    span = (vmax - vmin) or 1.0
    zero_y = top + plot_h * (vmax / span)
    slot = (width - 2 * pad) / len(data)
    bar_w = max(6.0, min(46.0, slot * 0.62))
    parts = [
        f'<defs><linearGradient id="{uid}-or" x1="0" y1="1" x2="0" y2="0">'
        f'<stop offset="0" class="v80-stop-or1"/>'
        f'<stop offset=".55" class="v80-stop-or2"/>'
        f'<stop offset="1" class="v80-stop-or3"/></linearGradient></defs>',
        f'<line class="v80-graph-axe" x1="{pad}" y1="{zero_y:.1f}" '
        f'x2="{width - pad}" y2="{zero_y:.1f}"/>',
    ]
    for index, (label, value) in enumerate(data):
        x = pad + slot * index + (slot - bar_w) / 2
        h = abs(value) / span * plot_h
        y = zero_y - h if value >= 0 else zero_y
        parts.append(
            f'<rect class="v80-graph-barre" x="{x:.1f}" y="{y:.1f}" '
            f'width="{bar_w:.1f}" height="{max(h, 1.5):.1f}" rx="5" '
            f'fill="url(#{uid}-or)"><title>{esc(label)} : '
            f'{esc(_fmt(value))}{esc(unit)}</title></rect>')
        label_y = (y - 7) if value >= 0 else (y + h + 16)
        parts.append(
            f'<text class="v80-graph-valeur" x="{x + bar_w / 2:.1f}" '
            f'y="{label_y:.1f}" text-anchor="middle">'
            f'{esc(_fmt(value))}</text>')
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{height - 14}" '
            f'text-anchor="middle">{esc(label[:14])}</text>')
    return _chart_frame(uid, title,
                        "Barres aux valeurs réelles étiquetées.",
                        "".join(parts), width, height, data)


def chart_line(title, series, uid="", unit="") -> str:
    """Courbe d'or sur aire lumineuse ; points et extrêmes étiquetés."""
    uid = _uid(uid, "courbe")
    data = _clean_series(series, limit=62)
    if len(data) < 2:
        return empty_state(title, "Il faut au moins deux valeurs réelles "
                           "pour tracer une courbe, Votre Majesté.",
                           art="constellation")
    width, height, pad, top = 640, 300, 46, 36
    plot_w, plot_h = width - 2 * pad, height - top - 46
    values = [v for _, v in data]
    vmax, vmin = max(values), min(values)
    span = (vmax - vmin) or 1.0
    points = []
    for index, (_, value) in enumerate(data):
        x = pad + plot_w * index / (len(data) - 1)
        y = top + plot_h * (1 - (value - vmin) / span)
        points.append((x, y))
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    area = (f"{pad},{top + plot_h} " + line
            + f" {pad + plot_w},{top + plot_h}")
    dots = "".join(
        f'<circle class="v80-point" cx="{x:.1f}" cy="{y:.1f}" r="3.4">'
        f'<title>{esc(label)} : {esc(_fmt(value))}{esc(unit)}</title>'
        f'</circle>'
        for (x, y), (label, value) in zip(points, data))
    inner = (
        f'<defs><linearGradient id="{uid}-aire" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" class="v80-stop-or2" stop-opacity=".42"/>'
        f'<stop offset="1" class="v80-stop-or2" stop-opacity="0"/>'
        f'</linearGradient></defs>'
        f'<polygon points="{area}" fill="url(#{uid}-aire)"/>'
        f'<polyline class="v80-ligne" points="{line}"/>'
        + dots
        + f'<text class="v80-graph-valeur" x="{pad}" y="{top - 14}">'
          f'max {esc(_fmt(vmax))}{esc(unit)}</text>'
        + f'<text x="{pad}" y="{height - 14}">{esc(data[0][0][:18])}</text>'
        + f'<text x="{width - pad}" y="{height - 14}" text-anchor="end">'
          f'{esc(data[-1][0][:18])}</text>')
    return _chart_frame(uid, title, "Courbe des valeurs réelles, "
                        "point par point.", inner, width, height, data)


_DONUT_STOPS = ("v80-trait-or", "v80-trait-info", "v80-trait-violet",
                "v80-trait-ok", "v80-trait-danger", "v80-trait-or3")


def chart_donut(title, series, uid="", unit="") -> str:
    """Anneau de répartition ; légende texte avec valeurs et parts."""
    uid = _uid(uid, "anneau")
    data = [(label, max(0.0, value))
            for label, value in _clean_series(series, limit=8)]
    total = sum(v for _, v in data)
    if not data or total <= 0:
        return empty_state(title, "Aucune répartition réelle à tracer, "
                           "Votre Majesté.", art="globe")
    radius, circ = 84.0, 2 * math.pi * 84.0
    offset, arcs, legend = 0.0, [], []
    for index, (label, value) in enumerate(data):
        share = value / total
        dash = max(0.0, share * circ - 3)
        arcs.append(
            f'<circle cx="120" cy="120" r="{radius}" fill="none" '
            f'class="{_DONUT_STOPS[index % len(_DONUT_STOPS)]}" '
            f'stroke-width="30" stroke-dasharray="{dash:.1f} '
            f'{circ - dash:.1f}" stroke-dashoffset="{-offset:.1f}" '
            f'transform="rotate(-90 120 120)">'
            f'<title>{esc(label)} : {esc(_fmt(value))}{esc(unit)} '
            f'({share * 100:.1f} %)</title></circle>')
        legend.append((label, value, share))
        offset += share * circ
    legend_html = "".join(
        f'<li>{esc(label)} — <strong>{esc(_fmt(value))}{esc(unit)}</strong> '
        f'({share * 100:.1f} %)</li>' for label, value, share in legend)
    inner = (f'<circle class="v80-anneau-fond" cx="120" cy="120" '
             f'r="{radius}" stroke-width="30"/>'
             + "".join(arcs)
             + f'<text class="v80-graph-valeur" x="120" y="116" '
               f'text-anchor="middle">{esc(_fmt(total))}{esc(unit)}</text>'
             + f'<text x="120" y="138" text-anchor="middle">total réel</text>')
    frame = _chart_frame(uid, title, "Anneau de répartition des "
                         "valeurs réelles.", inner, 240, 240, data)
    return frame + f'<ul class="v80-lead">{legend_html}</ul>'


def radial_gauge(label, percent, detail: str = "", uid="") -> str:
    """Jauge radiale d'or, pourcentage au centre, rôle progressbar."""
    uid = _uid(uid, "radiale")
    pct = _bounded_pct(percent)
    radius, circ = 62.0, 2 * math.pi * 62.0
    dash = circ * pct / 100
    return (
        f'<div role="progressbar" aria-label="{esc(label)}" '
        f'aria-valuemin="0" aria-valuemax="100" aria-valuenow="{pct}">'
        f'<svg class="v80-graph" viewBox="0 0 160 160" aria-hidden="true">'
        f'<circle class="v80-anneau-fond" cx="80" cy="80" r="{radius}" '
        f'stroke-width="13"/>'
        f'<circle class="v80-anneau-or" cx="80" cy="80" r="{radius}" '
        f'stroke-width="13" stroke-dasharray="{dash:.1f} '
        f'{circ - dash:.1f}" transform="rotate(-90 80 80)"/>'
        f'<text class="v80-graph-valeur" x="80" y="78" '
        f'text-anchor="middle">{pct} %</text>'
        f'<text x="80" y="98" text-anchor="middle">'
        f'{esc(detail or label)[:24]}</text></svg></div>')


def sparkline(series, label: str = "Tendance") -> str:
    """Mini-courbe inline ; équivalent texte en aria-label."""
    data = _clean_series(series, limit=62)
    if len(data) < 2:
        return f'<span class="v80-stat-note">{esc(label)} : données ' \
               f'insuffisantes.</span>'
    values = [v for _, v in data]
    vmax, vmin = max(values), min(values)
    span = (vmax - vmin) or 1.0
    points = " ".join(
        f"{4 + 112 * i / (len(data) - 1):.1f},"
        f"{34 - 28 * (v - vmin) / span:.1f}"
        for i, v in enumerate(values))
    summary = (f"{label} : de {_fmt(values[0])} à {_fmt(values[-1])}, "
               f"min {_fmt(vmin)}, max {_fmt(vmax)}.")
    return (f'<svg class="v80-graph" viewBox="0 0 120 40" role="img" '
            f'aria-label="{esc(summary)}">'
            f'<polyline class="v80-ligne" points="{points}"/></svg>')


# ------------------------------------------------------------ scènes 3D
# Données réelles fournies par l'appelant, nettoyées et bornées ici ;
# positions calculées côté serveur ; JS statique, données en JSON sûr.
def safe_json80(data) -> str:
    """JSON injectable dans un bloc application/json sans risque XSS.

    Échappe <, >, & (donc ``</script>`` et commentaires) et les
    séparateurs U+2028/U+2029 ; ``allow_nan=False`` interdit tout
    nombre non fini. Le bloc n'est jamais exécuté : le JS le lit par
    ``textContent`` puis ``JSON.parse``.
    """
    text = json.dumps(data, ensure_ascii=True, separators=(",", ":"),
                      allow_nan=False)
    return (text.replace("&", "\\u0026").replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


_OR = [0.91, 0.78, 0.40]
_OR_PALE = [0.96, 0.86, 0.56]
_BLEU = [0.35, 0.65, 0.95]
_GRIS = [0.52, 0.58, 0.70]
_VERT = [0.30, 0.90, 0.60]
_ROUGE = [1.0, 0.45, 0.50]
_VIOLET = [0.72, 0.60, 1.0]


def _clean_text(value, limit=180) -> str:
    text = "".join(ch for ch in str(value or "")
                   if unicodedata.category(ch)[0] != "C" or ch == " ")
    return " ".join(text.split())[:limit]


def _node(node_id, label, status, detail, x, y, z, size, color,
          href="", etiquette=False):
    return {"id": _uid(node_id, "noeud"), "label": _clean_text(label, 90),
            "status": _clean_text(status, 60),
            "detail": _clean_text(detail, 320),
            "href": safe_internal_href(href) or "",
            "x": round(_finite(x), 4), "y": round(_finite(y), 4),
            "z": round(_finite(z), 4),
            "size": max(4.0, min(30.0, _finite(size, 10.0))),
            "color": color, "etiquette": bool(etiquette)}


def _unique_nodes(nodes):
    seen, out = set(), []
    for node in nodes:
        base, suffix = node["id"], 2
        while node["id"] in seen:
            node["id"] = f"{base}-{suffix}"
            suffix += 1
        seen.add(node["id"])
        out.append(node)
    return out


def _segment(a, b, color):
    return [round(_finite(a[0]), 4), round(_finite(a[1]), 4),
            round(_finite(a[2]), 4), round(_finite(b[0]), 4),
            round(_finite(b[1]), 4), round(_finite(b[2]), 4)] + list(color)


def _box_lines(cx, cy, cz, w, h, d, color):
    """Arêtes d'un parallélépipède (décor filaire étiqueté symbolique)."""
    x0, x1 = cx - w / 2, cx + w / 2
    y0, y1 = cy - h / 2, cy + h / 2
    z0, z1 = cz - d / 2, cz + d / 2
    corners = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
               (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    edges = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7),
             (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
    return [_segment(corners[a], corners[b], color) for a, b in edges]


def throne_data(counters=None) -> dict:
    """Salle du trône stylisée : décor symbolique, écrans réels.

    ``counters`` : dict libellé -> valeur réelle (ou liste de dicts
    {label, value, href}). Aucun compteur n'est inventé : sans
    compteur, la scène le dit et ne montre que le décor étiqueté.
    """
    screens = []
    if isinstance(counters, dict):
        screens = [{"label": k, "value": v} for k, v in counters.items()]
    elif isinstance(counters, (list, tuple)):
        screens = [c for c in counters if isinstance(c, dict)]
    screens = screens[:8]
    nodes, lines = [], []
    # Décor symbolique : estrade, trône, piliers, sol en grille.
    lines += _box_lines(0, -1.25, 0, 3.4, 0.28, 2.2, _OR)
    lines += _box_lines(0, -0.55, -0.35, 1.15, 1.15, 0.9, _OR_PALE)
    lines += _box_lines(0, 0.55, -0.72, 1.3, 1.5, 0.22, _OR)
    for px in (-2.6, -1.75, 1.75, 2.6):
        lines += _box_lines(px, 0.1, -0.9, 0.34, 3.1, 0.34, _GRIS)
        lines += _box_lines(px, 1.78, -0.9, 0.55, 0.24, 0.55, _OR)
    for i in range(-4, 5):
        lines.append(_segment((i * 0.8, -1.42, -1.6),
                              (i * 0.8, -1.42, 2.4), _GRIS))
        lines.append(_segment((-3.2, -1.42, i * 0.5),
                              (3.2, -1.42, i * 0.5), _GRIS))
    nodes.append(_node(
        "trone", "Trône impérial (symbolique)", "Spectacle",
        "Le trône, les piliers et le sol sont un décor symbolique : "
        "aucune donnée fictive. Seuls les écrans affichent des "
        "compteurs réels.", 0, 0.75, -0.55, 24, _OR_PALE,
        etiquette=True))
    count = len(screens)
    for index, screen in enumerate(screens):
        angle = math.radians(-62 + (124 * index / max(1, count - 1))
                             if count > 1 else 0)
        x, z = 3.1 * math.sin(angle), 1.15 - 1.5 * math.cos(angle)
        label = _clean_text(screen.get("label", "Compteur"), 60)
        value = screen.get("value", "")
        nodes.append(_node(
            f"ecran-{index + 1}", f"{label} : {_clean_text(value, 40)}",
            "Écran réel",
            f"Compteur réel transmis par le service : {label} = "
            f"{_clean_text(value, 60)}.",
            x, 0.55, z, 17, _BLEU, href=screen.get("href", ""),
            etiquette=True))
        lines.append(_segment((x, 0.55, z), (0, 0.4, -0.4), _BLEU))
    note = ("Décor symbolique étiqueté ; écrans aux compteurs réels."
            if screens else
            "Aucun compteur transmis : décor symbolique seul, "
            "aucun chiffre inventé.")
    return {"scene": "trone", "nodes": _unique_nodes(nodes),
            "lines": lines[:400], "note": note}


def network_data(departments=None, guardians=None,
                 chancellor_label: str = "") -> dict:
    """Réseau 3D des départements : orbite autour de 7874.

    Départements réels fournis par l'appelant ; nom manquant =
    « Département — à retrouver » (À VÉRIFIER), jamais inventé.
    Gardiens : libellés fournis, sinon les six services génériques
    sont omis plutôt qu'inventés (seul 7874 est au centre).
    """
    if not isinstance(departments, (list, tuple)):
        departments = []
    if not isinstance(guardians, (list, tuple)):
        guardians = []
    departments = [d for d in departments if isinstance(d, dict)][:24]
    guardians = [_clean_text(g, 60) for g in guardians if str(g).strip()][:6]
    nodes = [
        _node("empereur", "Sa Majesté Impériale, le 150e Empereur",
              "Autorité suprême",
              "Au sommet de la chaîne : l'Empereur décide, 7874 "
              "coordonne et rend compte.", 0, 2.35, 0, 26, _OR_PALE,
              etiquette=True),
        _node("chancelier",
              _clean_text(chancellor_label, 70)
              or "Grand Chancelier — poste à pourvoir",
              "Coordination" if chancellor_label else "À VÉRIFIER",
              "Coordonne le gouvernement et les six départements ; "
              "coopère avec 7874 sans contrôle administrateur total.",
              -1.7, 1.35, 0, 19, _VIOLET, etiquette=True),
        _node("7874", "Ordinateur Impérial 7874", "Intelligence centrale",
              "Comprendre. Analyser. Organiser. Exécuter. Vérifier. "
              "Archiver.", 0.4, 0.75, 0, 23, _OR, etiquette=True),
    ]
    lines = [_segment((0, 2.35, 0), (-1.7, 1.35, 0), _OR),
             _segment((0, 2.35, 0), (0.4, 0.75, 0), _OR),
             _segment((-1.7, 1.35, 0), (0.4, 0.75, 0), _VIOLET)]
    for index, name in enumerate(guardians):
        angle = 2 * math.pi * index / max(1, len(guardians))
        x, z = 0.4 + 1.55 * math.cos(angle), 1.55 * math.sin(angle)
        nodes.append(_node(f"gardien-{index + 1}", name, "Gardien",
                           "Chef de service coordonné par 7874.",
                           x, -0.15, z, 15, _VERT, etiquette=True))
        lines.append(_segment((0.4, 0.75, 0), (x, -0.15, z), _VERT))
    for index, dept in enumerate(departments):
        angle = 2 * math.pi * index / max(1, len(departments))
        x, z = 3.3 * math.cos(angle), 3.3 * math.sin(angle)
        y = -1.05 + 0.35 * math.sin(2 * angle)
        name = _clean_text(dept.get("name", ""), 70)
        status = _clean_text(dept.get("status", ""), 40) or (
            "Enregistré" if name else "À VÉRIFIER")
        director = _clean_text(dept.get("director", ""), 60)
        detail = _clean_text(dept.get("description", ""), 240) or (
            "Département réel enregistré." if name else
            "Nom et attributions à retrouver dans les archives : "
            "rien n'est inventé ici.")
        if director:
            detail += f" Directeur : {director}."
        nodes.append(_node(
            f"dept-{dept.get('id', index + 1)}",
            name or "Département — à retrouver", status, detail,
            x, y, z, 16, _BLEU if name else _GRIS,
            href=dept.get("href", ""), etiquette=True))
        lines.append(_segment((-1.7, 1.35, 0), (x, y, z), _BLEU))
        lines.append(_segment((0.4, 0.75, 0), (x, y, z), _GRIS))
    if not departments:
        nodes.append(_node(
            "departements-absents", "Départements — à retrouver",
            "À VÉRIFIER",
            "Aucun département transmis à cette scène : les six "
            "départements historiques restent à retrouver, aucun "
            "nom inventé.", 0, -1.3, 0, 16, _GRIS, etiquette=True))
    return {"scene": "reseau", "nodes": _unique_nodes(nodes),
            "lines": lines[:400],
            "note": "Positions orbitales symboliques ; noms et statuts "
                    "réels ou À VÉRIFIER."}


def timeline_data(reigns=None, total: int = 150) -> dict:
    """Chronologie hélicoïdale des règnes, du fondateur à Sa Majesté.

    ``reigns`` : dicts {number, label, status, detail, href}. Tout
    numéro absent ou non validé est « À VÉRIFIER » en gris-bleu ;
    seuls les faits transmis comme VALIDÉ brillent en or.
    """
    try:
        total = max(1, min(150, int(total)))
    except (TypeError, ValueError, OverflowError):
        total = 150
    by_number = {}
    for reign in reigns or []:
        if not isinstance(reign, dict):
            continue
        try:
            number = int(reign.get("number"))
        except (TypeError, ValueError, OverflowError):
            continue
        if 1 <= number <= total and number not in by_number:
            by_number[number] = reign
    nodes, lines, previous = [], [], None
    validated = 0
    for number in range(1, total + 1):
        reign = by_number.get(number, {})
        status = _clean_text(reign.get("status", ""), 30).upper()
        is_valid = status in ("VALIDÉ", "VALIDE")
        is_current = number == total
        angle = (number - 1) * 0.42
        radius = 2.15
        x, z = radius * math.cos(angle), radius * math.sin(angle)
        y = -2.1 + 4.2 * (number - 1) / max(1, total - 1)
        label = _clean_text(reign.get("label", ""), 70)
        if is_current and not label:
            # Libellé de courtoisie seulement : le statut reste celui
            # transmis (jamais forcé VALIDÉ, 8.0.1).
            label = "Sa Majesté Impériale, le 150e Empereur"
        if is_valid:
            validated += 1
        detail = _clean_text(reign.get("detail", ""), 280) or (
            "Fait transmis comme validé." if is_valid else
            "Règne à vérifier dans les archives : aucun nom, aucune "
            "date inventés.")
        nodes.append(_node(
            f"regne-{number}",
            f"{number}e règne" + (f" — {label}" if label else ""),
            "VALIDÉ" if is_valid else "À VÉRIFIER", detail,
            x, y, z, 20 if is_current else (15 if is_valid else 8),
            _OR_PALE if is_current else (_OR if is_valid else _GRIS),
            href=reign.get("href", ""),
            etiquette=is_valid or is_current or number == 1))
        if previous is not None:
            lines.append(_segment(previous, (x, y, z),
                                  _OR if is_valid else _GRIS))
        previous = (x, y, z)
    return {"scene": "regnes", "nodes": _unique_nodes(nodes),
            "lines": lines[:400],
            "counts": {"VALIDÉ": validated,
                       "À VÉRIFIER": total - validated, "total": total},
            "note": "Hélice chronologique : or = VALIDÉ transmis, "
                    "gris-bleu = À VÉRIFIER."}


def _scene_html(scene_id, title, lead, data, aria_label):
    """Section scène complète : canvas, repli, panneau, liste texte.

    L'équivalent texte est complet sans JS ni WebGL ; les données
    voyagent en bloc application/json échappé (safe_json80) ; le JS
    statique est émis une fois par section (idempotent côté client :
    chaque section s'initialise seule, plusieurs scènes par page).
    """
    scene_id = _uid(scene_id, "scene")
    nodes = data.get("nodes", [])
    items = []
    for node in nodes:
        link = ""
        if node.get("href"):
            link = (f'<p><a href="{esc(node["href"])}">'
                    f'Ouvrir la fiche correspondante</a></p>')
        items.append(
            f'<li><button type="button" data-v80-select="{esc(node["id"])}">'
            f'{esc(node["label"])}</button> '
            + badge80(node["status"],
                      "or" if node["status"] in ("VALIDÉ", "Écran réel",
                                                 "Autorité suprême")
                      else "neutre")
            + f'<p>{esc(node["detail"])}</p>{link}</li>')
    return (
        f'<section class="v80 v80-scene" data-v80-scene="{esc(scene_id)}">'
        + section_head("Scène 3D impériale", title, lead, level=1)
        + f'<p class="v80-scene-note">{esc(data.get("note", ""))} '
          'Faites glisser pour orbiter, pincement ou Ctrl+molette '
          'pour zoomer, cliquez un point pour son détail. Clavier, canvas '
          'focalisé : flèches pour orbiter, + et − pour zoomer, 0 '
          'pour recentrer, [ et ] pour passer d\'un élément à '
          'l\'autre. Rotation automatique coupée si votre système '
          'demande moins d\'animations ; pause automatique hors '
          'écran et onglet caché.</p>'
        + '<div class="v80-scene-controles" role="group" '
          'aria-label="Commandes de la scène 3D">'
          '<button type="button" class="v80-btn v80-btn-verre" '
          'data-v80-pause aria-pressed="false">Mettre en pause</button>'
          '<button type="button" class="v80-btn v80-btn-verre" '
          'data-v80-reset>Recentrer la vue</button></div>'
        + '<div class="v80-scene-cadre">'
        + f'<canvas data-v80-canvas tabindex="0" role="application" '
          f'aria-roledescription="scène 3D interactive" '
          f'aria-label="{esc(aria_label)}"></canvas>'
        + '<div class="v80-etiquettes" data-v80-etiquettes '
          'aria-hidden="true"></div>'
        + '<div class="v80-repli" data-v80-repli role="status" hidden>'
          'WebGL n\'est pas disponible dans votre navigateur, Votre '
          'Majesté : vous voyez un repli 2D simplifié, et la liste '
          'texte complète ci-dessous contient exactement les mêmes '
          'informations.</div></div>'
        + '<article class="v80-card v80-card-verre v80-scene-panneau" '
          'data-v80-panneau aria-live="polite">'
          '<h3 data-v80-panneau-titre>Sélectionnez un élément</h3>'
          '<p data-v80-panneau-statut></p>'
          '<p data-v80-panneau-detail>Cliquez un point lumineux dans '
          'la scène, ou choisissez dans la liste texte ci-dessous : '
          'le détail s\'affichera ici, Votre Majesté.</p>'
          '<p><a data-v80-panneau-lien href="/v80" hidden>'
          'Ouvrir la fiche correspondante</a></p></article>'
        + '<h3>Équivalent texte de la scène</h3>'
        + f'<ul class="v80-scene-liste">{"".join(items)}</ul>'
        + '<noscript><div class="v80-alerte v80-alerte-warn" '
          'role="note"><p>JavaScript est désactivé : la scène 3D ne '
          'peut pas s\'afficher, mais la liste texte ci-dessus '
          'contient toutes les informations.</p></div></noscript>'
        + f'<script nonce="__IMPERIUM_CSP_NONCE__" type="application/json" data-v80-data>'
          f'{safe_json80(data)}</script>'
        + _JS80
        + '</section>')


# Moteur 3D V8, statique : aucune donnée interpolée (bloc JSON voisin).
# WebGL1 points+segments, shaders minimaux ; repli 2D même projection ;
# étiquettes HTML ≤ 24 en textContent ; pause hors écran/onglet caché ;
# prefers-reduced-motion = aucune rotation automatique ; DPR ≤ 2.
_JS80 = r"""
<script nonce="__IMPERIUM_CSP_NONCE__">
(function () {
  "use strict";
  function init(section) {
    if (section.getAttribute("data-v80-pret")) { return; }
    section.setAttribute("data-v80-pret", "1");
    var canvas = section.querySelector("[data-v80-canvas]");
    var labelsBox = section.querySelector("[data-v80-etiquettes]");
    var repli = section.querySelector("[data-v80-repli]");
    var pTitre = section.querySelector("[data-v80-panneau-titre]");
    var pStatut = section.querySelector("[data-v80-panneau-statut]");
    var pDetail = section.querySelector("[data-v80-panneau-detail]");
    var pLien = section.querySelector("[data-v80-panneau-lien]");
    var data = { nodes: [], lines: [] };
    try {
      data = JSON.parse(
        section.querySelector("[data-v80-data]").textContent);
    } catch (e) { data = { nodes: [], lines: [] }; }
    var nodes = data.nodes || [], lines = data.lines || [];
    var mq = window.matchMedia ?
      window.matchMedia("(prefers-reduced-motion: reduce)") : null;
    var reduced = !!(mq && mq.matches);
    if (mq && mq.addEventListener) {
      mq.addEventListener("change", function (ev) {
        reduced = !!ev.matches; demander();
      });
    }
    var rotY = 0.55, rotX = -0.32, zoom = 1, paused = false;
    var visible = true, frame = 0, selected = -1;
    var gl = null, prog = null, bufPoints = null, bufLines = null;
    var nPoints = 0, nLines = 0, ctx2d = null;
    function projeter(x, y, z, w, h) {
      var cy = Math.cos(rotY), sy = Math.sin(rotY);
      var cx = Math.cos(rotX), sx = Math.sin(rotX);
      var x1 = x * cy + z * sy, z1 = -x * sy + z * cy;
      var y2 = y * cx - z1 * sx, z2 = y * sx + z1 * cx;
      var f = 4.6 / Math.max(1.2, 4.6 + z2);
      var echelle = Math.min(w, h) * 0.30 * zoom;
      return { x: w / 2 + x1 * echelle * f, y: h / 2 - y2 * echelle * f,
               z: z2, f: f };
    }
    function matrice() {
      var cy = Math.cos(rotY), sy = Math.sin(rotY);
      var cx = Math.cos(rotX), sx = Math.sin(rotX);
      var s = 0.30 * zoom, aspect = canvas.width / Math.max(1, canvas.height);
      var sxm = s / Math.max(0.6, aspect), sym = s;
      // colonne-major : rotation Y puis X, échelle, profondeur douce
      return new Float32Array([
        cy * sxm, sx * sy * sym, -cx * sy * 0.12, 0,
        0, cx * sym, sx * 0.12, 0,
        sy * sxm, -sx * cy * sym, cx * cy * 0.12, 0,
        0, 0, 0, 1]);
    }
    function initGL() {
      try {
        gl = canvas.getContext("webgl", { antialias: true, alpha: true }) ||
             canvas.getContext("experimental-webgl");
      } catch (e) { gl = null; }
      if (!gl) { return false; }
      var vs = "attribute vec3 p;attribute vec3 c;attribute float s;" +
        "uniform mat4 m;uniform float px;varying vec3 vc;" +
        "void main(){vc=c;vec4 v=m*vec4(p,1.0);" +
        "gl_Position=vec4(v.xy,v.z,v.w);" +
        "gl_PointSize=clamp(s*px*(1.0-v.z),2.0,64.0);}";
      var fs = "precision mediump float;varying vec3 vc;" +
        "uniform float point;" +
        "void main(){if(point>0.5){vec2 d=gl_PointCoord-vec2(0.5);" +
        "float r=length(d);if(r>0.5)discard;" +
        "float a=smoothstep(0.5,0.12,r);" +
        "gl_FragColor=vec4(vc*(0.75+0.6*a),a);}" +
        "else{gl_FragColor=vec4(vc,0.75);}}";
      function shader(type, src) {
        var sh = gl.createShader(type);
        gl.shaderSource(sh, src); gl.compileShader(sh);
        return gl.getShaderParameter(sh, gl.COMPILE_STATUS) ? sh : null;
      }
      var vsh = shader(gl.VERTEX_SHADER, vs);
      var fsh = shader(gl.FRAGMENT_SHADER, fs);
      if (!vsh || !fsh) { gl = null; return false; }
      prog = gl.createProgram();
      gl.attachShader(prog, vsh); gl.attachShader(prog, fsh);
      gl.linkProgram(prog);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
        gl = null; return false;
      }
      gl.useProgram(prog);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      function tampon(vals) {
        var b = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, b);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(vals),
                      gl.STATIC_DRAW);
        return b;
      }
      var pv = [];
      nodes.forEach(function (n) {
        pv.push(n.x, n.y, n.z, n.color[0], n.color[1], n.color[2], n.size);
      });
      bufPoints = tampon(pv); nPoints = nodes.length;
      var lv = [];
      lines.forEach(function (l) {
        lv.push(l[0], l[1], l[2], l[6], l[7], l[8], 1);
        lv.push(l[3], l[4], l[5], l[6], l[7], l[8], 1);
      });
      bufLines = tampon(lv); nLines = lines.length * 2;
      canvas.addEventListener("webglcontextlost", function (ev) {
        ev.preventDefault(); gl = null; basculer2D(); demander();
      });
      return true;
    }
    function dessinerGL() {
      var dpr = Math.min(2, window.devicePixelRatio || 1);
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniformMatrix4fv(gl.getUniformLocation(prog, "m"), false, matrice());
      gl.uniform1f(gl.getUniformLocation(prog, "px"), dpr * 1.15);
      var ap = gl.getAttribLocation(prog, "p");
      var ac = gl.getAttribLocation(prog, "c");
      var as = gl.getAttribLocation(prog, "s");
      function brancher(buf) {
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.enableVertexAttribArray(ap);
        gl.vertexAttribPointer(ap, 3, gl.FLOAT, false, 28, 0);
        gl.enableVertexAttribArray(ac);
        gl.vertexAttribPointer(ac, 3, gl.FLOAT, false, 28, 12);
        gl.enableVertexAttribArray(as);
        gl.vertexAttribPointer(as, 1, gl.FLOAT, false, 28, 24);
      }
      gl.uniform1f(gl.getUniformLocation(prog, "point"), 0);
      brancher(bufLines);
      gl.drawArrays(gl.LINES, 0, nLines);
      gl.uniform1f(gl.getUniformLocation(prog, "point"), 1);
      brancher(bufPoints);
      gl.drawArrays(gl.POINTS, 0, nPoints);
    }
    function dessiner2D() {
      var w = canvas.width, h = canvas.height;
      ctx2d.clearRect(0, 0, w, h);
      lines.forEach(function (l) {
        var a = projeter(l[0], l[1], l[2], w, h);
        var b = projeter(l[3], l[4], l[5], w, h);
        ctx2d.strokeStyle = "rgba(" + Math.round(l[6] * 255) + "," +
          Math.round(l[7] * 255) + "," + Math.round(l[8] * 255) + ",.55)";
        ctx2d.beginPath(); ctx2d.moveTo(a.x, a.y);
        ctx2d.lineTo(b.x, b.y); ctx2d.stroke();
      });
      nodes.forEach(function (n, i) {
        var p = projeter(n.x, n.y, n.z, w, h);
        var r = Math.max(2, n.size * 0.32 * p.f);
        ctx2d.fillStyle = "rgb(" + Math.round(n.color[0] * 255) + "," +
          Math.round(n.color[1] * 255) + "," +
          Math.round(n.color[2] * 255) + ")";
        ctx2d.beginPath(); ctx2d.arc(p.x, p.y, r, 0, 6.2832); ctx2d.fill();
        if (i === selected) {
          ctx2d.strokeStyle = "#f6dc8f"; ctx2d.lineWidth = 2;
          ctx2d.beginPath(); ctx2d.arc(p.x, p.y, r + 5, 0, 6.2832);
          ctx2d.stroke();
        }
      });
    }
    var labelEls = [], labelCount = 0;
    nodes.forEach(function (n) {
      if (!n.etiquette || labelCount >= 24) { labelEls.push(null); return; }
      labelCount += 1;
      var el = document.createElement("span");
      el.className = "v80-etiquette";
      el.textContent = n.label;
      labelsBox.appendChild(el);
      labelEls.push(el);
    });
    function etiquettes() {
      var rect = canvas.getBoundingClientRect();
      nodes.forEach(function (n, i) {
        var el = labelEls[i];
        if (!el) { return; }
        var p = projeter(n.x, n.y, n.z, rect.width, rect.height);
        if (p.z > 3.4 || p.x < 0 || p.y < 0 ||
            p.x > rect.width || p.y > rect.height) {
          el.style.display = "none"; return;
        }
        el.style.display = "";
        var lx = Math.max(0, Math.min(p.x + 10,
          rect.width - el.offsetWidth - 4));
        var ly = Math.max(0, Math.min(p.y - 10,
          rect.height - el.offsetHeight - 4));
        el.style.transform = "translate(" + Math.round(lx) + "px," +
          Math.round(ly) + "px)";
      });
    }
    function redimensionner() {
      var rect = canvas.getBoundingClientRect();
      var dpr = Math.min(2, window.devicePixelRatio || 1);
      var w = Math.max(50, Math.round(rect.width * dpr));
      var h = Math.max(50, Math.round(rect.height * dpr));
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w; canvas.height = h;
      }
    }
    function dessiner() {
      frame = 0;
      if (!visible || document.hidden) { return; }
      redimensionner();
      if (gl) { dessinerGL(); } else if (ctx2d) { dessiner2D(); }
      etiquettes();
      if (!reduced && !paused) {
        rotY += 0.0035;
        frame = window.requestAnimationFrame(dessiner);
      }
    }
    function demander() {
      if (!frame && visible && !document.hidden) {
        frame = window.requestAnimationFrame(dessiner);
      }
    }
    function basculer2D() {
      ctx2d = canvas.getContext("2d");
      if (repli) { repli.hidden = false; }
    }
    if (!initGL()) { basculer2D(); }
    function selectionner(i) {
      if (i < 0 || i >= nodes.length) { return; }
      selected = i;
      var n = nodes[i];
      section.querySelectorAll("[data-v80-select]").forEach(
        function (b, j) {
          if (j === i) { b.setAttribute("aria-current", "true"); }
          else { b.removeAttribute("aria-current"); }
        });
      pTitre.textContent = n.label;
      pStatut.textContent = n.status;
      pDetail.textContent = n.detail;
      if (n.href && n.href.charAt(0) === "/" &&
          n.href.charAt(1) !== "/" && n.href.charAt(1) !== "\\") {
        pLien.href = n.href; pLien.hidden = false;
      } else { pLien.hidden = true; }
      demander();
    }
    section.querySelectorAll("[data-v80-select]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var id = btn.getAttribute("data-v80-select");
        for (var i = 0; i < nodes.length; i++) {
          if (nodes[i].id === id) { selectionner(i); break; }
        }
      });
    });
    var pauseBtn = section.querySelector("[data-v80-pause]");
    if (pauseBtn) {
      pauseBtn.addEventListener("click", function () {
        paused = !paused;
        pauseBtn.setAttribute("aria-pressed", paused ? "true" : "false");
        pauseBtn.textContent = paused ? "Reprendre la rotation"
                                      : "Mettre en pause";
        demander();
      });
    }
    var resetBtn = section.querySelector("[data-v80-reset]");
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        rotY = 0.55; rotX = -0.32; zoom = 1; demander();
      });
    }
    var drag = null, pointers = {}, pinch = 0;
    canvas.addEventListener("pointerdown", function (ev) {
      pointers[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
      drag = { x: ev.clientX, y: ev.clientY, moved: false };
      canvas.setPointerCapture(ev.pointerId);
      var pts = Object.values(pointers);
      if (pts.length === 2) {
        pinch = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
        drag.moved = true;
      }
    });
    canvas.addEventListener("pointermove", function (ev) {
      if (!pointers[ev.pointerId]) { return; }
      pointers[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
      var pts = Object.values(pointers);
      if (pts.length === 2 && pinch > 0) {
        var d = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
        zoom = Math.max(0.45, Math.min(2.6, zoom * d / pinch));
        pinch = d; demander(); return;
      }
      if (!drag || pts.length !== 1) { return; }
      var dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) { drag.moved = true; }
      rotY += dx * 0.008;
      rotX = Math.max(-1.2, Math.min(1.2, rotX + dy * 0.006));
      drag.x = ev.clientX; drag.y = ev.clientY;
      demander();
    });
    function pointerFin(ev) {
      delete pointers[ev.pointerId];
      if (Object.keys(pointers).length < 2) { pinch = 0; }
    }
    canvas.addEventListener("pointercancel", pointerFin);
    canvas.addEventListener("pointerup", function (ev) {
      pointerFin(ev);
      var wasDrag = drag && drag.moved;
      drag = null;
      if (wasDrag) { return; }
      var rect = canvas.getBoundingClientRect();
      var mx = ev.clientX - rect.left, my = ev.clientY - rect.top;
      var best = -1, bestD = 30;
      nodes.forEach(function (n, i) {
        var p = projeter(n.x, n.y, n.z, rect.width, rect.height);
        var d = Math.hypot(p.x - mx, p.y - my);
        if (d < bestD) { bestD = d; best = i; }
      });
      if (best >= 0) { selectionner(best); }
    });
    canvas.addEventListener("wheel", function (ev) {
      if (!ev.ctrlKey) { return; }  /* molette simple = scroll page */
      ev.preventDefault();
      zoom = Math.max(0.45, Math.min(2.6, zoom * (ev.deltaY < 0 ? 1.1 : 0.9)));
      demander();
    }, { passive: false });
    canvas.addEventListener("keydown", function (ev) {
      var k = ev.key;
      if (k === "ArrowLeft") { rotY -= 0.14; }
      else if (k === "ArrowRight") { rotY += 0.14; }
      else if (k === "ArrowUp") { rotX = Math.max(-1.2, rotX - 0.1); }
      else if (k === "ArrowDown") { rotX = Math.min(1.2, rotX + 0.1); }
      else if (k === "+" || k === "=") { zoom = Math.min(2.6, zoom * 1.12); }
      else if (k === "-") { zoom = Math.max(0.45, zoom * 0.9); }
      else if (k === "0") { rotY = 0.55; rotX = -0.32; zoom = 1; }
      else if (k === "[" || k === "]") {
        var step = k === "]" ? 1 : -1;
        selectionner(((selected + step) % nodes.length + nodes.length) %
                     nodes.length);
      } else { return; }
      ev.preventDefault();
      demander();
    });
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        visible = entries[0].isIntersecting;
        if (visible) { demander(); }
        else if (frame) { cancelAnimationFrame(frame); frame = 0; }
      }, { threshold: 0.05 }).observe(canvas);
    }
    document.addEventListener("visibilitychange", function () {
      if (document.hidden && frame) {
        cancelAnimationFrame(frame); frame = 0;
      } else { demander(); }
    });
    window.addEventListener("resize", demander);
    demander();
  }
  document.querySelectorAll("[data-v80-scene]").forEach(init);
})();
</script>
"""


# ------------------------------------------------------------------ pages
def _alerts80(notice="", error=""):
    html = ""
    if error:
        html += alert80(error, "err")
    if notice:
        html += alert80(notice, "ok")
    return html


def throne_scene_page(user, csrf, counters=None, notice="", error=""):
    """Page scène 3D de la salle du trône, écrans aux compteurs réels."""
    data = throne_data(counters)
    return (_alerts80(notice, error)
            + _scene_html(
                "trone-v8", "La salle du trône",
                "Piliers d'obsidienne, estrade d'or, écrans lumineux "
                "aux compteurs réels de l'Empire. Le décor est "
                "symbolique et étiqueté comme tel ; seuls les écrans "
                "disent la vérité des chiffres, Votre Majesté.",
                data,
                "Salle du trône 3D stylisée : trône et piliers "
                "symboliques, écrans aux compteurs réels cliquables. "
                "Équivalent texte complet ci-dessous."))


def network_scene_page(user, csrf, departments=None, guardians=None,
                       chancellor_label="", notice="", error=""):
    """Page scène 3D du réseau : Empereur, Chancelier, 7874, départements."""
    data = network_data(departments, guardians, chancellor_label)
    return (_alerts80(notice, error)
            + _scene_html(
                "reseau-v8", "Le réseau des départements",
                "Votre Majesté au sommet, le Grand Chancelier en "
                "coordination, 7874 au centre lumineux, les Gardiens "
                "en anneau intérieur et les départements en orbite. "
                "Positions symboliques, noms réels ou À VÉRIFIER.",
                data,
                "Réseau 3D de la hiérarchie impériale : Empereur, "
                "Grand Chancelier, Ordinateur Impérial 7874, "
                "Gardiens et départements. Équivalent texte complet "
                "ci-dessous."))


def timeline_scene_page(user, csrf, reigns=None, notice="", error=""):
    """Page scène 3D de l'hélice des 150 règnes, inconnus À VÉRIFIER."""
    data = timeline_data(reigns)
    counts = data["counts"]
    return (_alerts80(notice, error)
            + _scene_html(
                "regnes-v8", "L'hélice des 150 règnes",
                "Du fondateur, en bas, à Votre Majesté au sommet. "
                f"{counts['VALIDÉ']} règne(s) validé(s) en or, "
                f"{counts['À VÉRIFIER']} à vérifier en gris-bleu, sur "
                f"{counts['total']}. Aucun nom, aucune date inventés : "
                "l'inconnu reste étiqueté À VÉRIFIER.",
                data,
                "Hélice 3D des 150 règnes impériaux : or pour les "
                "faits validés, gris-bleu pour les règnes à "
                "vérifier. Équivalent texte complet ci-dessous."))


def design_hub_page(user, csrf, summary=None, series=None,
                    notice="", error=""):
    """Atelier graphique V8 : héros, compteurs réels, galerie.

    ``summary`` : dict libellé -> valeur réelle (cartes + écrans du
    trône). ``series`` : dict nom -> [(label, valeur)] réelles pour
    les graphiques. Sans données : états vides honnêtes, jamais de
    chiffres de démonstration présentés comme impériaux. La galerie
    de composants est étiquetée démonstration.
    """
    summary = summary if isinstance(summary, dict) else {}
    series = series if isinstance(series, dict) else {}
    stats = "".join(
        stat_card(label, value, delay=index + 1)
        for index, (label, value) in enumerate(list(summary.items())[:4]))
    actions = (link_button("Entrer dans la salle du trône", "/v80/trone",
                           "or", "trone")
               + link_button("Voir le réseau 3D", "/v80/reseau",
                             "verre", "reseau")
               + link_button("L'hélice des règnes", "/v80/regnes",
                             "verre", "couronne"))
    parts = [_alerts80(notice, error),
             hero("IMPERIUM OS V8 — Obsidienne & or liquide",
                  "L'Empire,",
                  "en pleine lumière",
                  "Noir profond, or liquide, verre dépoli et aurore "
                  "lente : la direction artistique impériale, "
                  "conçue pour que l'allumage fasse son effet, "
                  "Votre Majesté. Contrastes AAA prouvés par "
                  "calcul, aucune ressource externe, mouvement "
                  "réduit strictement respecté.",
                  actions, stats)]
    # Graphiques : uniquement des séries réelles transmises.
    charts = []
    for index, (name, values) in enumerate(list(series.items())[:3]):
        maker = (chart_bars, chart_line, chart_donut)[index % 3]
        charts.append(card80(str(name), maker(str(name), values,
                                              uid=f"hub-{index}"),
                             kicker="Données réelles", delay=index + 1))
    if charts:
        parts.append('<hr class="v80-filet"><div class="v80 v80-grid">'
                     + "".join(charts) + "</div>")
    else:
        parts.append('<hr class="v80-filet"><div class="v80">'
                     + empty_state(
                         "Aucune série transmise",
                         "Les graphiques V8 ne traceront que des "
                         "valeurs réelles fournies par les services "
                         "de l'Empire : rien n'est inventé pour "
                         "remplir l'écran, Votre Majesté.",
                         art="constellation")
                     + "</div>")
    # Galerie de composants, étiquetée démonstration.
    gallery = (
        '<div class="v80 v80-grid">'
        + card80("Badges d'état",
                 "<p>" + " ".join((
                     badge80("Validé", "or"), badge80("En cours", "info", True),
                     badge80("Terminé", "ok"), badge80("Alerte", "warn"),
                     badge80("Échec", "err"), badge80("À vérifier", "neutre"),
                     badge80("OVERDRIVE", "violet"))) + "</p>"
                 '<p class="v80-stat-note">Pastille + texte : la '
                 'couleur n\'est jamais le seul canal.</p>',
                 kicker="Démonstration", delay=1)
        + card80("Jauges",
                 gauge80("Exemple de jauge", 72, "72 % — démonstration")
                 + gauge80("Seuil d'alerte", 88, "88 % — démonstration",
                           "warn"),
                 kicker="Démonstration", delay=2)
        + card80("Jauge radiale",
                 radial_gauge("Exemple radial", 64,
                              "démonstration", uid="hub-radiale"),
                 kicker="Démonstration", delay=3)
        + card80("Boutons",
                 "<p>" + link_button("Action impériale", "/v80", "or",
                                      "eclair") + " "
                 + link_button("Action secondaire", "/v80", "verre",
                               "oeil") + " "
                 + link_button("Action danger", "/v80", "danger",
                               "alerte") + "</p>"
                 '<p class="v80-stat-note">Or liquide à reflet, '
                 'verre dépoli, danger contenu. Cibles de 44 px, '
                 'focus double anneau.</p>',
                 kicker="Démonstration", delay=4)
        + card80("Champ de saisie",
                 '<form method="get" action="/v80">'
                 '<label class="v80-champ"><span>Recherche '
                 '(démonstration)</span>'
                 '<input name="q" type="search" '
                 'placeholder="ex. archives, règnes, départements…">'
                 '<span class="v80-aide">Verre sombre, bordure '
                 'contrastée 3:1 minimum, focus or.</span></label>'
                 '<button class="v80-btn v80-btn-or" type="submit">'
                 'Rechercher</button></form>',
                 kicker="Démonstration", delay=5)
        + card80("Icônes originales",
                 "<p>" + " ".join(
                     f'<span class="v80-chip">{icon(name)}{esc(name)}</span>'
                     for name in ICONS80)
                 + '</p><p class="v80-stat-note">Vingt icônes '
                 'dessinées pour l\'Empire : grille 24, trait 1,7, '
                 'bouts ronds.</p>',
                 kicker="Démonstration", delay=6)
        + card80("Étapes, identité, accordéon",
                 steps80(("Fonder", "Configurer", "Sauvegarder"), 2)
                 + "<p>" + chip80("Ordinateur Impérial", "7874") + "</p>"
                 + accordion80("Comment lire cette galerie ?",
                               "Chaque composant est étiqueté "
                               "démonstration : aucun chiffre fictif "
                               "n'est présenté comme impérial.")
                 + toast80("7874 en ligne",
                           "Notification de démonstration.", "ok",
                           demo=True),
                 kicker="Démonstration", delay=7)
        + "</div>")
    parts.append('<hr class="v80-filet"><div class="v80">'
                 + section_head("Atelier graphique",
                                "Le système de design V8",
                                "Jetons, composants et états, dans les "
                                "six thèmes : noir/or, pourpre "
                                "impérial, clair ivoire/or, OVERDRIVE "
                                "rouge, solstice, anniversaire. "
                                "Tous en contraste AAA prouvé "
                                "par calcul.")
                 + "</div>" + gallery)
    parts.append('<div class="v80 v80-grid">'
                 + empty_state("État vide illustré",
                               "Quand il n'y a rien, l'écran le dit "
                               "avec élégance — et propose la "
                               "prochaine action.",
                               art="archive",
                               action_html=link_button(
                                   "Ouvrir l'atelier", "/v80", "verre"))
                 + loading_state(demo=True)
                 + "</div>")
    parts.append('<div class="v80">' + ornament()
                 + table80("Thèmes V8 et contraste",
                           ("Thème", "Fond", "Texte", "Contraste"),
                           [(name, tokens["bg"], tokens["text"],
                             f"{contrast_ratio(tokens['text'], tokens['bg']):.2f}:1")
                            for name, tokens in THEME_TOKENS.items()])
                 + "</div>")
    return "".join(parts)


def toast80(title, text, kind: str = "info", demo: bool = False) -> str:
    """Notification éphémère V8 ; en démo, elle n'est pas annoncée."""
    kind = kind if kind in _ALERT_ICONS else "info"
    role = "" if demo else (' role="alert"' if kind == "err"
                             else ' role="status"')
    return (f'<div class="v80-toast"{role}>'
            f'{icon(_ALERT_ICONS[kind])}<div><strong>{esc(title)}</strong>'
            f'<p class="v80-stat-note">{esc(text)}</p></div></div>')


def accordion80(title, body_text, open_: bool = False) -> str:
    """Accordéon natif <details> : aucun JavaScript nécessaire."""
    opened = " open" if open_ else ""
    return (f'<details class="v80-accordeon"{opened}>'
            f'<summary>{esc(title)}</summary>'
            f'<div><p>{esc(body_text)}</p></div></details>')


def steps80(steps, current: int = 1) -> str:
    """Fil d'étapes ; ``current`` 1-indexé, précédentes marquées faites."""
    try:
        current = int(current)
    except (TypeError, ValueError, OverflowError):
        current = 1
    if not isinstance(steps, (list, tuple)):
        steps = []
    items = []
    for index, label in enumerate(list(steps)[:8], 1):
        cls = ("v80-etape-faite" if index < current else
               "v80-etape-courante" if index == current else "")
        aria = ' aria-current="step"' if index == current else ""
        items.append(f'<li class="{cls}"{aria}>'
                     f'<span class="v80-etape-num">{index}</span>'
                     f'{esc(label)}</li>')
    return f'<ol class="v80-etapes">{"".join(items)}</ol>'


def chip80(name, detail: str = "") -> str:
    """Pastille identité : initiales en avatar et libellé échappé."""
    initials = "".join(part[0] for part in
                       _clean_text(name, 40).split()[:2]).upper() or "◆"
    suffix = f' <span class="v80-stat-note">{esc(detail)}</span>' if detail else ""
    return (f'<span class="v80-chip"><span class="v80-avatar" '
            f'aria-hidden="true">{esc(initials)}</span>{esc(name)}'
            f'{suffix}</span>')


def ornament() -> str:
    """Séparateur ornemental décoratif, masqué aux lecteurs d'écran."""
    return '<div class="v80-ornement" aria-hidden="true">◆</div>'


def tabs80(tabs, active_href: str = "") -> str:
    """Onglets de navigation ; href filtrés, page courante marquée."""
    links = []
    if not isinstance(tabs, (list, tuple)):
        tabs = []
    for entry in list(tabs)[:10]:
        if not isinstance(entry, (list, tuple)) or len(entry) < 2:
            continue
        label, href = entry[0], entry[1]
        safe = safe_internal_href(href) or "#"
        current = ' aria-current="page"' if safe == active_href else ""
        links.append(f'<a href="{esc(safe)}"{current}>{esc(label)}</a>')
    return (f'<nav class="v80-onglets" aria-label="Sections">'
            f'{"".join(links)}</nav>')


def chart_heatmap(title, series, uid="", unit="") -> str:
    """Carte de chaleur d'activité (valeurs réelles, 4 paliers d'or)."""
    uid = _uid(uid, "chaleur")
    data = _clean_series(series, limit=91)
    if not data:
        return empty_state(title, "Aucune activité réelle à tracer, "
                           "Votre Majesté.", art="constellation")
    vmax = max([v for _, v in data] + [0.0]) or 1.0
    cols = 13
    rows = (len(data) + cols - 1) // cols
    cells = []
    for index, (label, value) in enumerate(data):
        level = 0 if value <= 0 else min(
            3, 1 + int(3 * max(0.0, value) / vmax) if value < vmax else 3)
        x, y = 8 + (index % cols) * 34, 8 + (index // cols) * 34
        cells.append(
            f'<rect class="v80-heat-{level}" x="{x}" y="{y}" width="28" '
            f'height="28" rx="7"><title>{esc(label)} : '
            f'{esc(_fmt(value))}{esc(unit)}</title></rect>')
    return _chart_frame(uid, title, "Carte de chaleur des valeurs "
                        "réelles, paliers d'or croissants.",
                        "".join(cells), 8 + cols * 34, 16 + rows * 34,
                        data)
