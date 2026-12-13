"""Identité visuelle V8 d'IMPERIUM OS — blason, icônes, illustrations,
graphiques et motifs, en SVG inline 100 % original.

Aucune ressource externe (ni police, ni image, ni CDN), Python
bibliothèque standard uniquement. Chaque fonction retourne une chaîne
HTML/SVG prête à insérer ; tout libellé dynamique est échappé.

Accessibilité :
- décoratif  -> ``aria-hidden="true"`` + ``focusable="false"`` ;
- informatif -> ``role="img"`` + ``<title>``/``<desc>`` et, pour les
  graphiques, un tableau ``.art-sr-only`` portant les valeurs exactes ;
- animations uniquement sous ``prefers-reduced-motion: no-preference``
  (voir ``CSS_ART``) ; ``forced-colors`` respecté ;
- contrastes des paires déclarées dans ``CONTRAST_PAIRS`` vérifiés par
  les tests (AA minimum, AAA pour le texte courant).

Performance : icônes réutilisables via ``icon_sprite()`` (<symbol>) +
``icon_use()`` (<use>) ; SVG bornés en taille ; aucun JS.

Couleurs paramétrables par variables CSS : ``--art-or``, ``--art-or-clair``,
``--art-or-sombre``, ``--art-encre``, ``--art-texte`` (repli sur les
variables de thème existantes ``--gold``/``--gold2``/``--gold3``/``--bg``).

En clair : les dessins de l'Empire en SVG — blason, icônes, états vides et graphiques dorés.
"""
from __future__ import annotations

import html
import itertools
import math
import re
from urllib.parse import quote

__all__ = [
    "PALETTE", "CONTRAST_PAIRS", "contrast_ratio", "CSS_ART",
    "crest", "crest_favicon_data_uri", "ICONS", "ICON_ALIASES",
    "icon", "icon_sprite", "icon_use", "empty_state", "EMPTY_KINDS",
    "area_chart", "bar_chart", "ring_progress", "gauge", "sparkline",
    "calendar_heatmap", "pattern_defs", "ornamental_divider",
]

# ---------------------------------------------------------------- palette
PALETTE = {
    "encre": "#06070c",        # fond le plus profond (thème noir-or)
    "encre2": "#0b0d17",
    "panneau": "#101322",
    "or": "#d4af37",
    "or_clair": "#f3d97b",
    "or_sombre": "#8a6d1f",
    "texte": "#f0eddf",
    "texte_doux": "#a7adc4",
    "sur_or": "#171106",       # texte posé sur fond or
    "clair_fond": "#fffdf4",   # thème clair
    "clair_or": "#755c17",
    "clair_texte": "#4a4230",
}

# (premier plan, fond, usage, niveau visé) — vérifié par les tests.
CONTRAST_PAIRS = (
    (PALETTE["texte"], PALETTE["encre"], "texte courant / fond", "AAA"),
    (PALETTE["texte_doux"], PALETTE["encre2"], "texte secondaire", "AAA"),
    (PALETTE["or_clair"], PALETTE["encre"], "titres dorés", "AAA"),
    (PALETTE["or"], PALETTE["encre2"], "or graphique / fond", "AAA"),
    (PALETTE["sur_or"], PALETTE["or"], "texte sur or", "AAA"),
    (PALETTE["clair_or"], PALETTE["clair_fond"], "or thème clair", "AA"),
    (PALETTE["clair_texte"], PALETTE["clair_fond"], "texte thème clair", "AAA"),
)


def _luminance(hex_color: str) -> float:
    # Valider avant de découper : une couleur invalide doit lever
    # une erreur claire, pas un int() cryptique sur un fragment.
    text = str(hex_color).strip()
    if not re.fullmatch(r"#?[0-9a-fA-F]{6}", text):
        raise ValueError(f"Couleur invalide : {hex_color!r}")
    h = text.lstrip("#")
    channels = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
              for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(foreground: str, background: str) -> float:
    """Ratio de contraste WCAG entre deux couleurs ``#rrggbb``."""
    la, lb = _luminance(foreground), _luminance(background)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# ---------------------------------------------------------------- utilitaires
def _esc(value) -> str:
    # None = absence, pas le texte « None » affiché à l'écran.
    return html.escape("" if value is None else str(value), quote=True)


_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_ID_OK = re.compile(r"[^a-zA-Z0-9_-]+")
_uid = itertools.count(1)


def _next_id(prefix: str) -> str:
    clean = _ID_OK.sub("-", str(prefix))[:24].strip("-") or "art"
    return f"{clean}-{next(_uid)}"


def _color(value, fallback: str) -> str:
    """Couleur hexadécimale validée, sinon repli (jamais d'injection CSS)."""
    v = str(value or "").strip()
    return v.lower() if _HEX.match(v) else fallback


def _num(value, default: float = 0.0) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(-1e15, min(1e15, v)) if math.isfinite(v) else default


def _fmt(value: float) -> str:
    """Nombre au format français, sans décimales superflues."""
    v = _num(value)
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v)):,}".replace(",", " ")
    return f"{v:,.2f}".replace(",", " ").replace(".", ",")


def _clean_series(data, limit: int = 120):
    """[(libellé, valeur finie)] borné ; accepte dict ou paires."""
    if isinstance(data, dict):
        items = list(data.items())[:limit]
    elif isinstance(data, (list, tuple)):
        items = list(data)[:limit]
    elif data is None or isinstance(data, (str, bytes)):
        items = []
    else:
        try:
            it = iter(data)
        except TypeError:
            items = []
        else:
            items = []
            for _ in range(limit):
                try:
                    items.append(next(it))
                except StopIteration:
                    break
    out = []
    for item in items:
        if isinstance(item, (tuple, list)) and len(item) >= 2:
            label, value = item[0], item[1]
        else:
            label, value = "", item
        out.append((str(label)[:48], _num(value)))
    return out


def _sr_table(title: str, rows, unit: str = "") -> str:
    body = "".join(
        f"<tr><th scope=\"row\">{_esc(label) or '—'}</th>"
        f"<td>{_esc(_fmt(value))}{_esc(unit)}</td></tr>"
        for label, value in rows)
    return (f'<table class="art-sr-only"><caption>{_esc(title)}</caption>'
            f"<thead><tr><th scope=\"col\">Libellé</th>"
            f"<th scope=\"col\">Valeur</th></tr></thead>"
            f"<tbody>{body}</tbody></table>")


# Variables de couleur (paramétrables par le thème hôte).
_OR = "var(--art-or,var(--gold,#d4af37))"
_OR_CLAIR = "var(--art-or-clair,var(--gold2,#f3d97b))"
_OR_SOMBRE = "var(--art-or-sombre,var(--gold3,#8a6d1f))"
_ENCRE = "var(--art-encre,var(--bg,#06070c))"
_TEXTE = "var(--art-texte,var(--text,#f0eddf))"


# ---------------------------------------------------------------- blason
def _ticks(cx, cy, r1, r2, count, color, width, every_major=6):
    """Graduations fusionnées en deux <path> (léger, un seul nœud par niveau)."""
    minor, major = [], []
    for i in range(count):
        a = 2 * math.pi * i / count - math.pi / 2
        is_major = (i % every_major == 0)
        rr1 = r1 - (7 if is_major else 0)
        seg = (f"M{cx + rr1 * math.cos(a):.1f} {cy + rr1 * math.sin(a):.1f}"
               f"L{cx + r2 * math.cos(a):.1f} {cy + r2 * math.sin(a):.1f}")
        (major if is_major else minor).append(seg)
    return (f'<path d="{"".join(minor)}" stroke="{color}" stroke-width="{width}" '
            f'stroke-linecap="round" opacity="0.45" fill="none"/>'
            f'<path d="{"".join(major)}" stroke="{color}" '
            f'stroke-width="{width * 1.8:.2f}" stroke-linecap="round" '
            f'opacity="0.95" fill="none"/>')


def _laurel(cx, cy, radius, color, side):
    """Branche de laurier originale : feuilles en amande le long d'un arc."""
    leaves = []
    for i in range(9):
        t = i / 8
        angle = math.radians(128 - 96 * t) if side < 0 else math.radians(52 + 96 * t)
        x = cx + side * radius * math.cos(math.radians(38 - 66 * t)) * 0.98
        y = cy + radius * math.sin(math.radians(58 - 96 * t)) * 0.92
        rot = math.degrees(angle) + (18 if side < 0 else -18)
        size = 15 - 5.5 * abs(t - 0.45)
        leaves.append(
            f'<path d="M0 0 Q{size:.1f} {-size * 0.42:.1f} {size * 1.9:.1f} 0 '
            f'Q{size:.1f} {size * 0.42:.1f} 0 0Z" fill="{color}" opacity="{0.55 + 0.45 * t:.2f}" '
            f'transform="translate({x:.1f} {y:.1f}) rotate({rot:.0f})"/>')
    return "".join(leaves)


def _star8(cx, cy, r_out, r_in, color):
    pts = []
    for i in range(16):
        r = r_out if i % 2 == 0 else r_in
        a = math.pi * i / 8 - math.pi / 2
        pts.append(f"{cx + r * math.cos(a):.1f},{cy + r * math.sin(a):.1f}")
    return f'<polygon points="{" ".join(pts)}" fill="{color}"/>'


def _crown(cx, cy, w, or_c, clair, sombre):
    """Couronne impériale à cinq pointes, orbes et bandeau gemmé."""
    h = w * 0.62
    x0, x1 = cx - w / 2, cx + w / 2
    peaks = [(x0, cy), (x0 + w * 0.06, cy - h * 0.72), (cx - w * 0.24, cy - h * 0.30),
             (cx, cy - h), (cx + w * 0.24, cy - h * 0.30),
             (x1 - w * 0.06, cy - h * 0.72), (x1, cy)]
    path = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in peaks) + " Z"
    orbs = "".join(
        f'<circle cx="{x:.1f}" cy="{y - w * 0.055:.1f}" r="{w * 0.045:.1f}" fill="{clair}"/>'
        for x, y in (peaks[1], peaks[3], peaks[5]))
    gems = "".join(
        f'<rect x="{cx + dx * w - w * 0.028:.1f}" y="{cy + h * 0.10:.1f}" '
        f'width="{w * 0.056:.1f}" height="{w * 0.056:.1f}" fill="{clair}" '
        f'transform="rotate(45 {cx + dx * w:.1f} {cy + h * 0.10 + w * 0.028:.1f})"/>'
        for dx in (-0.30, 0.0, 0.30))
    return (
        f'<path d="{path}" fill="{or_c}"/>'
        f'<path d="M{x0:.1f} {cy:.1f} L{cx:.1f} {cy - h:.1f} L{x1:.1f} {cy:.1f} '
        f'L{cx:.1f} {cy - h * 0.38:.1f} Z" fill="{clair}" opacity="0.35"/>'
        f"{orbs}"
        f'<rect x="{x0:.1f}" y="{cy + h * 0.02:.1f}" width="{w:.1f}" '
        f'height="{h * 0.24:.1f}" rx="{h * 0.07:.1f}" fill="{sombre}"/>'
        f"{gems}")


def crest(variant: str = "complet", size: int = 120, title: str | None = None,
          devise: str = "VIE · PEUPLE ENSEMBLE", initials: str = "",
          color: str | None = None, css_class: str = "art-crest") -> str:
    """Blason impérial original, décliné.

    Variantes : ``complet`` (anneau gradué des 150 règnes suggérés par
    60 graduations, losange, couronne, étoile à huit branches),
    ``monochrome`` (une seule couleur, currentColor), ``favicon``
    (silhouette lisible à 16 px, couleurs concrètes, xmlns),
    ``ceremoniel`` (grand format : rayons, lauriers, ruban à la devise).
    ``title=None`` -> décoratif ; sinon informatif avec <title>.
    ``color`` (#rrggbb validé) surcharge l'or (attributs SVG, aucun style inline : CSP V8).
    """
    variant = variant if variant in ("complet", "monochrome", "favicon",
                                      "ceremoniel") else "complet"
    size = max(12, min(int(_num(size, 120)) or 120, 1024))
    mono = variant == "monochrome"
    fav = variant == "favicon"
    or_c = "currentColor" if mono else (PALETTE["or"] if fav else _OR)
    clair = "currentColor" if mono else (PALETTE["or_clair"] if fav else _OR_CLAIR)
    sombre = "currentColor" if mono else (PALETTE["or_sombre"] if fav else _OR_SOMBRE)
    encre = PALETTE["encre"] if fav else _ENCRE
    if color and not mono and not fav:
        or_c = _color(color, PALETTE["or"])
    a11y = ('aria-hidden="true" focusable="false"' if title is None
            else f'role="img" aria-label="{_esc(title)}"')
    title_el = f"<title>{_esc(title)}</title>" if title else ""
    cls = _esc(css_class)

    if fav:
        return (
            f'<svg class="{cls}" xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="0 0 64 64" width="{size}" height="{size}" {a11y}>{title_el}'
            f'<rect width="64" height="64" rx="14" fill="{encre}"/>'
            f'<rect x="15" y="15" width="34" height="34" fill="none" stroke="{or_c}" '
            f'stroke-width="3.4" transform="rotate(45 32 32)"/>'
            f'{_crown(32, 33, 26, or_c, clair, sombre)}'
            f'{_star8(32, 46, 4.6, 1.9, clair)}</svg>')

    ceremonial = variant == "ceremoniel"
    vb = 320 if ceremonial else 240
    c = vb / 2
    uid = _next_id("crest")
    defs = (
        f'<defs><linearGradient id="{uid}-or" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{sombre}"/><stop offset="0.45" stop-color="{or_c}"/>'
        f'<stop offset="0.72" stop-color="{clair}"/><stop offset="1" stop-color="{or_c}"/>'
        f'</linearGradient>'
        f'<radialGradient id="{uid}-halo"><stop offset="0" stop-color="{or_c}" stop-opacity="0.28"/>'
        f'<stop offset="0.65" stop-color="{or_c}" stop-opacity="0.08"/>'
        f'<stop offset="1" stop-color="{or_c}" stop-opacity="0"/></radialGradient></defs>')
    grad = "currentColor" if mono else f"url(#{uid}-or)"
    parts = [defs, f'<circle cx="{c}" cy="{c}" r="{c - 4}" fill="url(#{uid}-halo)"/>']
    if ceremonial:
        minor, major = [], []
        for i in range(36):
            a = 2 * math.pi * i / 36
            long = i % 3 == 0
            r1, r2 = c - 58, c - (18 if long else 34)
            seg = (f"M{c + r1 * math.cos(a):.1f} {c + r1 * math.sin(a):.1f}"
                   f"L{c + r2 * math.cos(a):.1f} {c + r2 * math.sin(a):.1f}")
            (major if long else minor).append(seg)
        parts.append(
            f'<g class="art-rays" fill="none" stroke="{or_c}" stroke-linecap="round">'
            f'<path d="{"".join(minor)}" stroke-width="1.1" opacity="0.35"/>'
            f'<path d="{"".join(major)}" stroke-width="2.2" opacity="0.75"/></g>')
        parts.append(_laurel(c, c + 6, c - 34, grad, -1))
        parts.append(_laurel(c, c + 6, c - 34, grad, 1))
    r_ring = c - (52 if ceremonial else 14)
    parts.append(
        f'<g class="art-ring">{_ticks(c, c, r_ring - 9, r_ring, 60, or_c, 1.4)}</g>'
        f'<circle cx="{c}" cy="{c}" r="{r_ring - 15}" fill="none" stroke="{or_c}" '
        f'stroke-width="1.2" opacity="0.65"/>'
        f'<circle cx="{c}" cy="{c}" r="{r_ring - 21}" fill="none" stroke="{or_c}" '
        f'stroke-width="2.6"/>')
    d = r_ring - 40  # demi-diagonale du losange
    parts.append(
        f'<polygon points="{c},{c - d} {c + d},{c} {c},{c + d} {c - d},{c}" '
        f'fill="{encre}" fill-opacity="0.55" stroke="{grad}" stroke-width="3.2" '
        f'stroke-linejoin="round"/>'
        f'<polygon points="{c},{c - d + 11} {c + d - 11},{c} {c},{c + d - 11} {c - d + 11},{c}" '
        f'fill="none" stroke="{or_c}" stroke-width="1" opacity="0.55"/>')
    parts.append(_crown(c, c + d * 0.16, d * 1.08, grad, clair, sombre))
    parts.append(_star8(c, c + d * 0.52, d * 0.17, d * 0.07, clair))
    clean_initials = re.sub(r"[^A-Za-z0-9]", "", str(initials or ""))[:4].upper()
    if clean_initials:
        parts.append(
            f'<text x="{c}" y="{c - d * 0.52}" text-anchor="middle" '
            f'font-family="Georgia,serif" font-size="{d * 0.30:.0f}" '
            f'letter-spacing="3" fill="{clair}">{_esc(clean_initials)}</text>')
    if ceremonial and devise:
        text = _esc(str(devise)[:42].upper())
        parts.append(
            f'<path d="M{c - 118} {vb - 34} Q{c} {vb - 12} {c + 118} {vb - 34} '
            f'L{c + 104} {vb - 8} Q{c} {vb + 8} {c - 104} {vb - 8} Z" '
            f'fill="{encre}" stroke="{or_c}" stroke-width="1.4"/>'
            f'<text x="{c}" y="{vb - 16}" text-anchor="middle" '
            f'font-family="Georgia,serif" font-size="12.5" letter-spacing="3.5" '
            f'fill="{clair}">{text}</text>')
    return (f'<svg class="{cls} art-crest-{variant}" viewBox="0 0 {vb} {vb}" '
            f'width="{size}" height="{size}" {a11y}>{title_el}'
            f'{"".join(parts)}</svg>')


def crest_favicon_data_uri() -> str:
    """Favicon du blason en data URI (aucune requête réseau)."""
    svg = crest("favicon", 64)
    return "data:image/svg+xml," + quote(svg, safe="")


# ---------------------------------------------------------------- icônes
# Géométrie impériale : grille 24, trait fin 1.6, angles adoucis, et un
# unique losange d'or en accent (signature du jeu). Dessins originaux.
def _acc(x, y, r=1.7):
    return (f'<path d="M{x} {y - r} L{x + r} {y} L{x} {y + r} L{x - r} {y} Z" '
            f'fill="{_OR}" stroke="none"/>')


ICONS = {
    "tableau-de-bord": '<rect x="3.5" y="3.5" width="7" height="9" rx="1.6"/><rect x="13.5" y="3.5" width="7" height="5.5" rx="1.6"/><rect x="13.5" y="11.5" width="7" height="9" rx="1.6"/><rect x="3.5" y="15" width="7" height="5.5" rx="1.6"/>' + _acc(17, 6.2, 1.4),
    "salle-de-controle": '<circle cx="12" cy="12" r="8.6"/><circle cx="12" cy="12" r="3.1"/><path d="M12 3.4v3M12 17.6v3M3.4 12h3M17.6 12h3"/>' + _acc(12, 12, 1.3),
    "chat-7874": '<path d="M20.5 11.8a8.3 8.3 0 0 1-11.9 7.4L3.5 20.5l1.4-4.9A8.3 8.3 0 1 1 20.5 11.8Z"/><path d="M8 10.2h.01M12 10.2h.01M16 10.2h.01"/>' + _acc(12, 14.2, 1.4),
    "messagerie": '<rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="M3.8 7.2 12 13l8.2-5.8"/>' + _acc(12, 16.4, 1.3),
    "archives": '<rect x="3" y="4" width="18" height="4.6" rx="1"/><path d="M5 8.6V19a1.4 1.4 0 0 0 1.4 1.4h11.2A1.4 1.4 0 0 0 19 19V8.6M9.5 13h5"/>' + _acc(12, 16.8, 1.3),
    "decisions": '<path d="M12 3.2v2.6M4.5 20.8h15M12 5.8v15"/><path d="M12 5.8H5.6m12.8 0H12"/><path d="M5.6 5.8 3 11.4a3.2 3.2 0 0 0 5.2 0L5.6 5.8ZM18.4 5.8 15.8 11.4a3.2 3.2 0 0 0 5.2 0L18.4 5.8Z"/>' + _acc(12, 3.4, 1.4),
    "personnel": '<circle cx="9" cy="8" r="3.4"/><path d="M2.8 20c.7-3.3 3.2-5 6.2-5s5.5 1.7 6.2 5"/><path d="M15.8 5a3.4 3.4 0 0 1 0 6M18.2 15.2c1.6.7 2.6 2.2 3 4.8"/>',
    "departements": '<path d="M3 20.8h18M5 20.8V9.2L12 4l7 5.2v11.6"/><path d="M9.4 20.8v-5.6h5.2v5.6"/>' + _acc(12, 10.4, 1.5),
    "chronologie": '<path d="M3 12h18"/><circle cx="6" cy="12" r="2"/><circle cx="18" cy="12" r="2"/><path d="M6 10V5.4M18 14v4.6"/>' + _acc(12, 12, 2),
    "coffre": '<rect x="3.2" y="4.8" width="17.6" height="15" rx="2.2"/><circle cx="12" cy="12.3" r="3.6"/><path d="M12 8.7V7.4M12 17.2v-1.3M8.4 12.3H7.1M16.9 12.3h-1.3"/>' + _acc(12, 12.3, 1.3),
    "vote": '<path d="M4 20.6h16M5.4 20.6V11h13.2v9.6"/><path d="M9 11l2.2-6.4L14.6 8 12 11"/><path d="M8.6 15.4h6.8"/>' + _acc(12, 18.2, 1.3),
    "maintenance": '<path d="M14.8 4.2a4.6 4.6 0 0 0-6 6L3.6 15.4a2.3 2.3 0 1 0 3.3 3.3l5.2-5.2a4.6 4.6 0 0 0 6-6l-3.1 3.1-2.5-.7-.7-2.5 3-3.2Z"/>',
    "objectifs": '<circle cx="12" cy="12" r="8.6"/><circle cx="12" cy="12" r="5"/><path d="M12 12 18.4 5.6M15.6 5.4h3v3"/>' + _acc(12, 12, 1.4),
    "calendrier": '<rect x="3.4" y="5" width="17.2" height="15.6" rx="2"/><path d="M3.4 9.8h17.2M8 3v4M16 3v4"/>' + _acc(8.4, 14.4, 1.4) + _acc(15.6, 14.4, 1.4),
    "statistiques": '<path d="M4 20.6h16.4"/><path d="M7 20.6v-6M11.4 20.6V8.4M15.8 20.6v-9.4"/><path d="M5.4 10.4 10 6.6l3.6 2.6 4.8-4.4"/>' + _acc(18.4, 4.8, 1.4),
    "automatisations": '<circle cx="6" cy="6" r="2.6"/><circle cx="18" cy="18" r="2.6"/><path d="M6 8.6v4a3 3 0 0 0 3 3h6.4M18 15.4v-4a3 3 0 0 0-3-3H8.6"/><path d="M15.8 4.4 18.6 7l-3.2.6"/>' ,
    "fichiers": '<path d="M3.4 7.2A1.8 1.8 0 0 1 5.2 5.4h4l2.2 2.6h7.4a1.8 1.8 0 0 1 1.8 1.8v8.6a1.8 1.8 0 0 1-1.8 1.8H5.2a1.8 1.8 0 0 1-1.8-1.8V7.2Z"/><path d="M3.4 10.4h17.2"/>',
    "documents": '<path d="M6 2.8h8.4L19.6 8v13.2H6Z"/><path d="M14.2 2.8v5.4h5.4M9 12.4h6.4M9 16h6.4"/>' + _acc(12.2, 19.2, 1.2),
    "aide": '<circle cx="12" cy="12" r="8.8"/><path d="M9.6 9.4A2.7 2.7 0 1 1 12 12.6v1.2"/><path d="M12 17.2h.01"/>',
    "parametres": '<circle cx="12" cy="12" r="3.1"/><path d="M12 3v2.8M12 18.2V21M3 12h2.8M18.2 12H21M5.6 5.6l2 2M16.4 16.4l2 2M18.4 5.6l-2 2M7.6 16.4l-2 2"/>',
    "securite": '<path d="M12 3 19 5.8v5.4c0 4.5-2.9 8.1-7 9.8-4.1-1.7-7-5.3-7-9.8V5.8L12 3Z"/><path d="m9.2 11.8 2 2 3.6-4"/>' ,
    "pont": '<path d="M2.8 18.6h18.4M4.6 18.6v-4.2a7.4 7.4 0 0 1 14.8 0v4.2"/><path d="M4.6 14.4h14.8M8.4 18.6v-5.8M12 18.6v-6.8M15.6 18.6v-5.8"/>' + _acc(12, 8.2, 1.5),
    "gardiens": '<path d="M12 3.2 18.6 6v5.2c0 4.2-2.7 7.6-6.6 9.2-3.9-1.6-6.6-5-6.6-9.2V6L12 3.2Z"/><circle cx="12" cy="10.6" r="2.2"/><path d="M8.8 16.4c.7-1.7 1.8-2.5 3.2-2.5s2.5.8 3.2 2.5"/>',
    "renseignement": '<circle cx="10.6" cy="10.6" r="6.6"/><path d="m20.4 20.4-4.9-4.9"/><path d="M7.6 10.6h6M10.6 7.6v6"/>' + _acc(10.6, 10.6, 1.2),
    "economie": '<circle cx="9" cy="9" r="5.6"/><path d="M14.8 14.8a5.6 5.6 0 1 0 4-4"/><path d="M9 6.2v5.6M7.2 7.6c.5-.7 3.1-.7 3.6 0 .5.8-.4 1.4-1.8 1.7-1.4.3-2.3.9-1.8 1.7.5.7 3.1.7 3.6 0"/>',
    "unites": '<path d="M12 3.4 20 7.6v8.8L12 20.6 4 16.4V7.6L12 3.4Z"/><path d="M4 7.6l8 4.2 8-4.2M12 11.8v8.8"/>' + _acc(12, 11.8, 1.3),
    "carte": '<path d="M9 4.2 3.6 6v13.8L9 18l6 1.8 5.4-1.8V4.2L15 6 9 4.2Z"/><path d="M9 4.2V18M15 6v13.8"/>' + _acc(12, 11.4, 1.5),
    "globe": '<circle cx="12" cy="12" r="8.8"/><path d="M3.2 12h17.6M12 3.2c2.6 2.5 3.9 5.5 3.9 8.8s-1.3 6.3-3.9 8.8c-2.6-2.5-3.9-5.5-3.9-8.8s1.3-6.3 3.9-8.8Z"/>',
    "recherche": '<circle cx="10.8" cy="10.8" r="6.8"/><path d="m20.6 20.6-5-5"/>',
    "notifications": '<path d="M17.8 9.2a5.8 5.8 0 1 0-11.6 0c0 5.6-1.9 6.6-1.9 6.6h15.4s-1.9-1-1.9-6.6"/><path d="M10.2 19.6a2 2 0 0 0 3.6 0"/>' + _acc(18.2, 4.6, 1.6),
    "compte": '<circle cx="12" cy="8.2" r="3.8"/><path d="M4.4 20.4c.9-3.7 3.9-5.6 7.6-5.6s6.7 1.9 7.6 5.6"/>',
    "audit": '<path d="M6 2.8h8.4L19.6 8v13.2H6Z"/><path d="M14.2 2.8v5.4h5.4"/><path d="m9.2 14.6 1.9 1.9 3.7-4.2"/>',
    "systeme": '<rect x="6.2" y="6.2" width="11.6" height="11.6" rx="2"/><rect x="10" y="10" width="4" height="4"/><path d="M9.4 2.8v3.4M14.6 2.8v3.4M9.4 17.8v3.4M14.6 17.8v3.4M2.8 9.4h3.4M2.8 14.6h3.4M17.8 9.4h3.4M17.8 14.6h3.4"/>',
    "overdrive": '<path d="M13.2 2.6 4.4 13.8h5.8l-1 7.6 8.8-11.2h-5.8l1-7.6Z"/>',
    "deconnexion": '<path d="M9.4 20.6H5.6A2.2 2.2 0 0 1 3.4 18.4V5.6A2.2 2.2 0 0 1 5.6 3.4h3.8"/><path d="m15.6 16.6 4.6-4.6-4.6-4.6M20.2 12H9.8"/>',
    "taches": '<rect x="4.6" y="3.4" width="14.8" height="17.2" rx="2"/><path d="m8.2 9 1.4 1.4L12.4 7.6M14.6 9.2h2.2M8.2 15l1.4 1.4 2.8-2.8M14.6 15.2h2.2"/>',
    "notes": '<path d="M5 3.6h14v13.2L14.8 21H5Z"/><path d="M19 16.8h-4.2V21M8.4 8.4h7.2M8.4 12h4.6"/>',
    "corbeille": '<path d="M4 6.4h16M9.4 6.4V4h5.2v2.4M6 6.4l.9 13a1.6 1.6 0 0 0 1.6 1.5h7a1.6 1.6 0 0 0 1.6-1.5l.9-13"/><path d="M10 10.6v6M14 10.6v6"/>',
    "favoris": '<path d="M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.6-5.1-2.7-5.1 2.7 1-5.6-4.1-4 5.7-.8L12 3.8Z"/>',
    "signatures": '<path d="M4 19.6c4.6-8.6 6.8-12 8.4-12 1.9 0 .4 5.4 2 5.4 1.2 0 2.4-2.4 3.8-2.4.9 0 1.4.9 1.8 2.2"/><path d="M3.4 21h17.2"/>',
    "delegations": '<circle cx="7" cy="8" r="3"/><circle cx="17" cy="16" r="3"/><path d="M9.4 10.2 14.6 13.8M14.8 5.4h4.6v4.6M19.4 5.4l-4.2 4.2"/>',
    "versions": '<path d="M5.4 4.6h11l3.2 3.2v11.6H5.4Z"/><path d="M8.6 8h8.2M8.6 11.4h8.2M8.6 14.8h5"/>' + _acc(18.8, 5.2, 1.5),
    "modeles": '<rect x="3.6" y="3.6" width="16.8" height="16.8" rx="2"/><path d="M3.6 9.2h16.8M9.2 9.2v11.2"/>',
    "journal": '<path d="M5 3.4h13.4A1.6 1.6 0 0 1 20 5v14a1.6 1.6 0 0 1-1.6 1.6H5Z"/><path d="M5 3.4v17.2M8.6 8h7.6M8.6 11.6h7.6M8.6 15.2h4.4"/>',
    "conseil": '<path d="M3.4 20.4h17.2M5.4 20.4V10M9.7 20.4V10M14.3 20.4V10M18.6 20.4V10"/><path d="m3 10 9-5.8L21 10Z"/>' + _acc(12, 8.6, 1.3),
    "constitution": '<path d="M12 4.4C10 3 7 2.6 4 3.2v15.4c3-.6 6-.2 8 1.2 2-1.4 5-1.8 8-1.2V3.2c-3-.6-6-.2-8 1.2Z"/><path d="M12 4.4v15.4"/>' + _acc(12, 10.6, 1.4),
    "simulation": '<circle cx="12" cy="12" r="2.4"/><ellipse cx="12" cy="12" rx="9" ry="3.8"/><ellipse cx="12" cy="12" rx="9" ry="3.8" transform="rotate(62 12 12)"/>' + _acc(19.6, 6.4, 1.5),
    "ciel": '<circle cx="8" cy="8" r="3.2"/><path d="M8 2.6v1.8M2.6 8h1.8M4.2 4.2l1.3 1.3M11.8 4.2l-1.3 1.3"/><path d="M10.4 20.4h7.2a3.6 3.6 0 0 0 .6-7.1 5 5 0 0 0-9.6 1.4A3.4 3.4 0 0 0 10.4 20.4Z"/>',
    "trone": '<path d="M6 20.6V9.4M18 20.6V9.4M6 14.6h12"/><path d="M5 9.4 3.8 4.4l4.6 3.2L12 3.8l3.6 3.8 4.6-3.2L19 9.4Z"/><path d="M4.4 20.6h15.2"/>' + _acc(12, 17.4, 1.4),
    "atelier": '<path d="m14.6 5.8 3.6 3.6L8.4 19.2l-4.2 1.2 1.2-4.2 9.2-10.4Z"/><path d="m12.8 7.6 3.6 3.6"/>',
    "qualite": '<circle cx="12" cy="10" r="6.2"/><path d="m9.4 10 1.9 1.9 3.5-3.9"/><path d="m8.6 15.2-1.8 5.4 5.2-2.6 5.2 2.6-1.8-5.4"/>',
    "concentration": '<circle cx="12" cy="12" r="8.8"/><path d="M12 7.2V12l3.4 2.2"/>',
    "mural": '<rect x="3" y="4.4" width="18" height="12.4" rx="1.8"/><path d="M9.4 20.6h5.2M12 16.8v3.8"/><path d="M6.6 13.4 10 9.8l2.6 2.2 4.4-4"/>',
    "webhooks": '<path d="M9.6 8.6a3.4 3.4 0 1 0 0 6.8h3.2M14.4 15.4a3.4 3.4 0 1 0 0-6.8H11.2"/>' + _acc(12, 12, 1.3),
    "ordonnanceur": '<circle cx="12" cy="13" r="7.6"/><path d="M12 9.4V13l2.8 1.8M9.4 2.8h5.2M12 2.8v2.6"/>',
    "quotas": '<path d="M4 19.6a8.8 8.8 0 1 1 16 0"/><path d="M12 15.4 15.8 9.8"/>' + _acc(12, 15.4, 1.4),
    "historique": '<path d="M4.2 12a7.8 7.8 0 1 1 2.3 5.5"/><path d="M4 20.6v-4.4h4.4M12 8.4V12l2.8 1.8"/>',
    "cles-api": '<circle cx="8" cy="14.6" r="4.6"/><path d="m11.4 11.2 8-8M16.6 6.2l3 3M13.8 9l2.4 2.4"/>',
    "nominations": '<path d="M4.4 18.6h15.2M5.6 18.6 4.2 8.8l5 3.8L12 5.4l2.8 7.2 5-3.8-1.4 9.8"/>' + _acc(12, 15.8, 1.3),
    "officiel": '<path d="M6 2.8h8.4L19.6 8v13.2H6Z"/><path d="M14.2 2.8v5.4h5.4"/><circle cx="12.2" cy="14.4" r="2.8"/><path d="m10.6 16.6-1.2 3.6 2.8-1.4 2.8 1.4-1.2-3.6"/>',
    "memoire": '<path d="M12 4.2a3.4 3.4 0 0 1 3.4 3.4c1.9.5 3.2 2.2 3.2 4.2 0 1-.3 1.9-.9 2.6.4.7.6 1.5.6 2.3a4.2 4.2 0 0 1-4.2 4.1H12"/><path d="M12 4.2a3.4 3.4 0 0 0-3.4 3.4C6.7 8.1 5.4 9.8 5.4 11.8c0 1 .3 1.9.9 2.6-.4.7-.6 1.5-.6 2.3a4.2 4.2 0 0 0 4.2 4.1H12"/><path d="M12 4.2v16.6"/>',
    "actions": '<path d="M5 5.4h14M5 12h14M5 18.6h8.4"/>' + _acc(18.6, 18.6, 1.8),
    "boite-reception": '<path d="M3.4 13.4 5.8 5.6A1.8 1.8 0 0 1 7.5 4.4h9a1.8 1.8 0 0 1 1.7 1.2l2.4 7.8v5A1.8 1.8 0 0 1 18.8 20.2H5.2a1.8 1.8 0 0 1-1.8-1.8v-5Z"/><path d="M3.4 13.4h5.2l1.4 2.2h4l1.4-2.2h5.2"/>',
    "import": '<path d="M12 3.4v10.8M7.6 10 12 14.4 16.4 10"/><path d="M4.4 16.6v2.2A1.8 1.8 0 0 0 6.2 20.6h11.6a1.8 1.8 0 0 0 1.8-1.8v-2.2"/>',
    "rapports": '<path d="M5.4 20.6V10M10.4 20.6V5.4M15.4 20.6v-8M20.2 20.6H3.8"/><path d="M4.6 8.2 9.6 4.6l3.8 3 5-4"/>',
    "suggestions": '<path d="M9.6 18.6h4.8M10.4 21h3.2"/><path d="M12 3.4a6.2 6.2 0 0 1 3.6 11.2c-.7.6-1.1 1.3-1.3 2.2H9.7c-.2-.9-.6-1.6-1.3-2.2A6.2 6.2 0 0 1 12 3.4Z"/>',
    "rappels": '<rect x="3.4" y="5" width="17.2" height="15.6" rx="2"/><path d="M3.4 9.8h17.2M8 3v4M16 3v4"/><path d="M12 12.2v3l2 1.3"/>',
    "presentation": '<rect x="3" y="3.8" width="18" height="12.6" rx="1.8"/><path d="M12 16.4v2.4M8.4 21l3.6-2.2L15.6 21"/><path d="m10.2 7.4 4.6 2.7-4.6 2.7Z"/>',
    "installation": '<path d="M12 3.4v9.8M8 9.4l4 3.8 4-3.8"/><rect x="4" y="16.4" width="16" height="4.4" rx="1.4"/>',
    "comptes": '<circle cx="9" cy="8.4" r="3.4"/><path d="M3 20c.7-3.3 3-5 6-5s5.3 1.7 6 5"/><path d="M16.4 5.4a3.4 3.4 0 0 1 0 6M17.8 15.4c1.7.6 2.8 2.1 3.2 4.6"/>',
    "nova-core": '<path d="M12 3 20.4 7.8v8.4L12 21l-8.4-4.8V7.8L12 3Z"/><circle cx="12" cy="12" r="3"/><path d="M12 3v6M20.4 7.8 14.6 10.6M20.4 16.2l-5.8-2.8M12 21v-6M3.6 16.2l5.8-2.8M3.6 7.8l5.8 2.8"/>',
    "telecommande": '<rect x="7.4" y="2.8" width="9.2" height="18.4" rx="2.4"/><path d="M10.8 18.4h2.4"/>' + _acc(12, 7.6, 1.7),
    "cadenas": '<rect x="5" y="10.4" width="14" height="9.8" rx="2"/><path d="M8.2 10.4V8a3.8 3.8 0 0 1 7.6 0v2.4"/>' + _acc(12, 15.3, 1.5),
    "etoile": '<path d="M12 3.2l2.7 5.6 6.1.8-4.4 4.2 1.1 6-5.5-2.9-5.5 2.9 1.1-6-4.4-4.2 6.1-.8L12 3.2Z"/>',
    "couronne": '<path d="M4.2 18.8h15.6M5.4 18.8 4 8.6l5.2 4L12 5l2.8 7.6 5.2-4-1.4 10.2"/>' + _acc(12, 15.6, 1.4),
}

# Alias vers les clés historiques de views._ICONS et libellés FR usuels,
# pour brancher la navigation existante sans la réécrire.
ICON_ALIASES = {
    "dashboard": "tableau-de-bord", "control": "salle-de-controle",
    "chat": "chat-7874", "departments": "departements",
    "decisions": "decisions", "archives": "archives",
    "personnel": "personnel", "search": "recherche", "users": "comptes",
    "audit": "audit", "system": "systeme", "settings": "parametres",
    "account": "compte", "globe": "globe", "chronology": "chronologie",
    "nomination": "nominations", "official": "officiel", "polls": "vote",
    "vault": "coffre", "notifications": "notifications", "api": "cles-api",
    "overdrive": "overdrive", "logout": "deconnexion",
    "tableau de bord": "tableau-de-bord", "coffre-fort": "coffre",
    "vote mondial": "vote", "pont impérial": "pont",
    "chat 7874": "chat-7874", "parler à 7874": "chat-7874",
}


def _icon_key(name: str) -> str:
    key = str(name or "").strip().lower()
    key = ICON_ALIASES.get(key, key)
    if key not in ICONS:
        raise KeyError(f"Icône inconnue : {name!r} "
                       f"(disponibles : {', '.join(sorted(ICONS))})")
    return key


def icon(name: str, size: int = 20, label: str | None = None,
         css_class: str = "art-ico") -> str:
    """Icône inline. Décorative par défaut (le libellé voisin parle) ;
    avec ``label``, informative (role=img + <title>)."""
    key = _icon_key(name)
    size = max(10, min(int(_num(size, 20)) or 20, 96))
    a11y = ('aria-hidden="true" focusable="false"' if label is None
            else f'role="img" aria-label="{_esc(label)}"')
    title_el = f"<title>{_esc(label)}</title>" if label else ""
    return (f'<svg class="{_esc(css_class)}" viewBox="0 0 24 24" width="{size}" '
            f'height="{size}" fill="none" stroke="currentColor" stroke-width="1.6" '
            f'stroke-linecap="round" stroke-linejoin="round" {a11y}>'
            f"{title_el}{ICONS[key]}</svg>")


def icon_sprite(names=None) -> str:
    """Sprite <symbol> à inclure une fois par page (masqué, décoratif)."""
    keys = sorted(ICONS) if names is None else [_icon_key(n) for n in names]
    symbols = "".join(
        f'<symbol id="art-ico-{k}" viewBox="0 0 24 24">{ICONS[k]}</symbol>'
        for k in dict.fromkeys(keys))
    return (f'<svg class="art-sprite" aria-hidden="true" focusable="false" '
            f'width="0" height="0">{symbols}</svg>')


def icon_use(name: str, size: int = 20, label: str | None = None,
             css_class: str = "art-ico") -> str:
    """Icône via <use> (exige icon_sprite() dans la page)."""
    key = _icon_key(name)
    size = max(10, min(int(_num(size, 20)) or 20, 96))
    a11y = ('aria-hidden="true" focusable="false"' if label is None
            else f'role="img" aria-label="{_esc(label)}"')
    title_el = f"<title>{_esc(label)}</title>" if label else ""
    return (f'<svg class="{_esc(css_class)}" viewBox="0 0 24 24" width="{size}" '
            f'height="{size}" fill="none" stroke="currentColor" stroke-width="1.6" '
            f'stroke-linecap="round" stroke-linejoin="round" {a11y}>{title_el}'
            f'<use href="#art-ico-{key}"/></svg>')


# ---------------------------------------------------------------- états vides
# Scènes originales 320x200, trait fin doré sur encre, halo doux.
def _scene(inner: str) -> str:
    uid = _next_id("vide")
    return (
        f'<svg class="art-empty-svg" viewBox="0 0 320 200" aria-hidden="true" '
        f'focusable="false"><defs>'
        f'<radialGradient id="{uid}-h"><stop offset="0" stop-color="{_OR}" '
        f'stop-opacity="0.22"/><stop offset="1" stop-color="{_OR}" stop-opacity="0"/>'
        f'</radialGradient></defs>'
        f'<ellipse cx="160" cy="104" rx="132" ry="82" fill="url(#{uid}-h)"/>'
        f'<g fill="none" stroke="{_OR}" stroke-width="2" stroke-linecap="round" '
        f'stroke-linejoin="round">{inner}</g></svg>')


def _empty_archives():
    shelves = ""
    for row, y in enumerate((58, 102, 146)):
        shelves += f'<path d="M62 {y + 30}h196" stroke-width="2.6"/>'
        for i in range(6):
            if (row, i) in ((0, 4), (1, 1), (1, 2), (2, 5)):
                continue  # emplacements vides : le sujet même de la scène
            x = 76 + i * 30
            shelves += (f'<rect x="{x}" y="{y}" width="17" height="30" rx="2" '
                        f'opacity="{0.45 + 0.11 * ((i + row) % 4):.2f}"/>'
                        f'<path d="M{x + 4} {y + 7}h9" opacity="0.7"/>')
    return _scene(shelves + _star8(160, 34, 9, 3.8, _OR_CLAIR))


def _empty_taches():
    rows = ""
    for i, y in enumerate((74, 106, 138)):
        rows += (f'<rect x="104" y="{y - 10}" width="20" height="20" rx="5"/>'
                 f'<path d="m109 {y} 4 4 7-8" stroke="{_OR_CLAIR}"/>'
                 f'<path d="M140 {y}h74" opacity="{0.85 - 0.2 * i:.2f}"/>')
    return _scene(
        '<circle cx="160" cy="42" r="17"/><path d="M160 14v8M160 62v8M132 42h8M180 42h8'
        'M140 22l6 6M180 22l-6 6M140 62l6-6M180 62l-6-6"/>'
        + rows + '<path d="M84 176h152" opacity="0.5"/>')


def _empty_messages():
    return _scene(
        '<rect x="76" y="62" width="168" height="104" rx="12"/>'
        '<path d="M84 74 160 128 236 74"/>'
        '<circle cx="238" cy="58" r="21" stroke-dasharray="3 6"/>'
        + _star8(238, 58, 8, 3.4, _OR_CLAIR)
        + '<path d="M104 184h112" opacity="0.5"/>')


def _empty_recherche():
    stars = "".join(_star8(x, y, r, r * 0.42, _OR_CLAIR)
                    for x, y, r in ((66, 48, 7), (252, 40, 9), (276, 120, 6),
                                    (48, 132, 5), (214, 166, 6)))
    return _scene(
        stars
        + '<circle cx="146" cy="96" r="52"/><circle cx="146" cy="96" r="40" '
          'stroke-dasharray="2 7" opacity="0.7"/>'
        + '<path d="m184 134 44 44" stroke-width="5"/>'
        + _acc(146, 96, 7))


def _empty_404():
    return _scene(
        '<path d="M84 178V96a76 62 0 0 1 152 0v82" stroke-width="3"/>'
        '<path d="M106 178V104a54 44 0 0 1 108 0v74" opacity="0.6"/>'
        '<path d="M62 178h196" stroke-width="3"/>'
        '<path d="M160 34v22M138 44l10 16M182 44l-10 16" opacity="0.75"/>'
        '<text x="160" y="142" text-anchor="middle" stroke="none" '
        f'fill="{_OR_CLAIR}" font-family="Georgia,serif" font-size="44" '
        'letter-spacing="6">404</text>'
        + _star8(160, 162, 7, 3, _OR))


def _empty_maintenance():
    def gear(cx, cy, r, teeth):
        """Aide locale : voir le contexte de la fonction englobante."""
        parts = [f'<circle cx="{cx}" cy="{cy}" r="{r}"/>',
                 f'<circle cx="{cx}" cy="{cy}" r="{r * 0.38:.0f}"/>']
        for i in range(teeth):
            a = 2 * math.pi * i / teeth
            parts.append(
                f'<path d="M{cx + r * math.cos(a):.0f} {cy + r * math.sin(a):.0f} '
                f'L{cx + (r + 11) * math.cos(a):.0f} {cy + (r + 11) * math.sin(a):.0f}" '
                f'stroke-width="6"/>')
        return "".join(parts)
    return _scene(gear(126, 100, 40, 8) + gear(206, 76, 26, 7)
                  + '<path d="M84 178h152" opacity="0.5"/>'
                  + _acc(126, 100, 6))


def _empty_generique():
    return _scene(
        '<polygon points="160,42 226,108 160,174 94,108"/>'
        '<polygon points="160,64 204,108 160,152 116,108" opacity="0.55"/>'
        + _star8(160, 108, 13, 5.5, _OR_CLAIR))


_EMPTY_SCENES = {
    "archives": _empty_archives, "taches": _empty_taches,
    "messages": _empty_messages, "recherche": _empty_recherche,
    "erreur-404": _empty_404, "maintenance": _empty_maintenance,
    "generique": _empty_generique,
}
EMPTY_KINDS = tuple(_EMPTY_SCENES)

_EMPTY_TEXTS = {
    "archives": ("Les archives sont silencieuses",
                 "Aucun document n'a encore pris place sur ces rayonnages."),
    "taches": ("Tout est accompli",
               "Aucune tâche en attente. L'Empire peut respirer."),
    "messages": ("Aucun message",
                 "La messagerie impériale est au repos pour le moment."),
    "recherche": ("Aucun résultat",
                  "Rien ne répond à cette recherche dans les archives."),
    "erreur-404": ("Page introuvable",
                   "Cette porte de l'Empire ne mène nulle part — ou pas encore."),
    "maintenance": ("Maintenance en cours",
                    "Les rouages impériaux sont entre de bonnes mains."),
    "generique": ("Rien à afficher pour le moment",
                  "Ce dossier attend ses premières pièces."),
}


def empty_state(kind: str = "generique", title: str | None = None,
                text: str | None = None, action=None) -> str:
    """État vide illustré. ``action`` = (href interne, libellé) optionnel ;
    href validé (commence par / ou #, sans guillemets ni schéma)."""
    kind = kind if kind in _EMPTY_SCENES else "generique"
    default_title, default_text = _EMPTY_TEXTS[kind]
    title = default_title if title is None else title
    text = default_text if text is None else text
    action_html = ""
    if action and isinstance(action, (list, tuple)) and len(action) >= 2:
        href, label = str(action[0]), str(action[1])
        # Interne strict : jamais //hôte ni /\hôte (protocole-relatif).
        if re.match(r"^/(?![/\\])[^\s\"'<>\\]*$|^#[A-Za-z0-9_-]+$", href):
            action_html = (f'<p class="art-empty-action"><a class="btn" '
                           f'href="{_esc(href)}">{_esc(label)}</a></p>')
    return (f'<div class="art-empty art-empty-{kind}">{_EMPTY_SCENES[kind]()}'
            f'<h3 class="art-empty-title">{_esc(title)}</h3>'
            f'<p class="art-empty-text">{_esc(text)}</p>{action_html}</div>')


# ---------------------------------------------------------------- graphiques
def _chart_frame(title, desc, width, height, inner, table, css="art-chart"):
    return (f'<figure class="{css}"><svg viewBox="0 0 {width} {height}" '
            f'role="img" aria-label="{_esc(title)}. {_esc(desc)}" '
            f'preserveAspectRatio="xMidYMid meet"><title>{_esc(title)}</title>'
            f'<desc>{_esc(desc)}</desc>{inner}</svg>{table}</figure>')


def _smooth_path(points):
    """Courbe lissée Catmull-Rom -> Bézier cubique (originale, bornée)."""
    if len(points) < 3:
        return "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in points)
    d = f"M{points[0][0]:.1f} {points[0][1]:.1f}"
    for i in range(len(points) - 1):
        p0 = points[max(0, i - 1)]
        p1, p2 = points[i], points[i + 1]
        p3 = points[min(len(points) - 1, i + 2)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += (f" C{c1[0]:.1f} {c1[1]:.1f} {c2[0]:.1f} {c2[1]:.1f} "
              f"{p2[0]:.1f} {p2[1]:.1f}")
    return d


def area_chart(data, title: str = "Évolution", unit: str = "",
               width: int = 640, height: int = 260) -> str:
    """Courbe à aire dégradée or, grille fine, points et valeurs extrêmes."""
    rows = _clean_series(data)
    if not rows:
        rows = [("", 0.0)]
    width = max(280, min(int(_num(width, 640)) or 640, 1200))
    height = max(160, min(int(_num(height, 260)) or 260, 600))
    pad_l, pad_r, pad_t, pad_b = 52, 16, 22, 34
    values = [v for _, v in rows]
    vmin, vmax = min(0.0, min(values)), max(values)
    if vmax == vmin:
        vmax = vmin + 1
    span_x = width - pad_l - pad_r
    span_y = height - pad_t - pad_b
    pts = []
    for i, (_, v) in enumerate(rows):
        x = pad_l + (span_x * i / (len(rows) - 1) if len(rows) > 1 else span_x / 2)
        y = pad_t + span_y * (1 - (v - vmin) / (vmax - vmin))
        pts.append((x, y))
    uid = _next_id("aire")
    grid = ""
    for step in range(5):
        gy = pad_t + span_y * step / 4
        gv = vmax - (vmax - vmin) * step / 4
        grid += (f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{width - pad_r}" y2="{gy:.1f}" '
                 f'stroke="{_OR}" stroke-opacity="0.14"/>'
                 f'<text x="{pad_l - 8}" y="{gy + 4:.1f}" text-anchor="end" '
                 f'class="art-axis">{_esc(_fmt(gv))}</text>')
    line = _smooth_path(pts)
    base = pad_t + span_y
    area = f"{line} L{pts[-1][0]:.1f} {base} L{pts[0][0]:.1f} {base} Z"
    dots = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.4" fill="{_ENCRE}" '
        f'stroke="{_OR_CLAIR}" stroke-width="2"><title>{_esc(label)} : '
        f'{_esc(_fmt(v))}{_esc(unit)}</title></circle>'
        for (x, y), (label, v) in zip(pts, rows)) if len(rows) <= 40 else ""
    labels = ""
    step = max(1, math.ceil(len(rows) / 8))
    for i, ((x, _), (label, _v)) in enumerate(zip(pts, rows)):
        if label and i % step == 0:
            labels += (f'<text x="{x:.1f}" y="{height - 10}" text-anchor="middle" '
                       f'class="art-axis">{_esc(label[:14])}</text>')
    inner = (
        f'<defs><linearGradient id="{uid}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{_OR}" stop-opacity="0.55"/>'
        f'<stop offset="0.6" stop-color="{_OR}" stop-opacity="0.18"/>'
        f'<stop offset="1" stop-color="{_OR}" stop-opacity="0.02"/></linearGradient></defs>'
        f"{grid}<path class=\"art-area\" d=\"{area}\" fill=\"url(#{uid})\"/>"
        f'<path class="art-line" d="{line}" fill="none" stroke="{_OR_CLAIR}" '
        f'stroke-width="2.6" stroke-linecap="round"/>{dots}{labels}')
    desc = (f"{len(rows)} valeurs, de {_fmt(values[0])}{unit} à "
            f"{_fmt(values[-1])}{unit}, minimum {_fmt(min(values))}{unit}, "
            f"maximum {_fmt(max(values))}{unit}.")
    return _chart_frame(title, desc, width, height, inner,
                        _sr_table(title, rows, unit))


def bar_chart(data, title: str = "Comparaison", unit: str = "",
              width: int = 640, height: int = 280) -> str:
    """Barres dorées dégradées, valeur au sommet, libellé en pied."""
    rows = _clean_series(data, limit=24)
    if not rows:
        rows = [("", 0.0)]
    width = max(280, min(int(_num(width, 640)) or 640, 1200))
    height = max(170, min(int(_num(height, 280)) or 280, 600))
    pad_t, pad_b, pad_x = 30, 40, 18
    vmax = max([abs(v) for _, v in rows] + [1.0])
    has_neg = any(v < 0 for _, v in rows)
    zero_y = (pad_t + (height - pad_t - pad_b) / 2 if has_neg
              else height - pad_b)
    slot = (width - 2 * pad_x) / len(rows)
    bar_w = min(54.0, slot * 0.62)
    uid = _next_id("barres")
    bars = ""
    for i, (label, v) in enumerate(rows):
        plot_h = height - pad_t - pad_b
        h = (plot_h / 2 if has_neg else plot_h) * abs(v) / vmax
        x = pad_x + slot * i + (slot - bar_w) / 2
        y = zero_y - h if v >= 0 else zero_y
        bars += (
            f'<rect class="art-bar" x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" '
            f'height="{max(h, 2):.1f}" rx="5" fill="url(#{uid})">'
            f'<title>{_esc(label)} : {_esc(_fmt(v))}{_esc(unit)}</title></rect>'
            f'<text x="{x + bar_w / 2:.1f}" y="{y - 8:.1f}" text-anchor="middle" '
            f'class="art-value">{_esc(_fmt(v))}</text>'
            f'<text x="{x + bar_w / 2:.1f}" y="{height - pad_b + 20}" '
            f'text-anchor="middle" class="art-axis">{_esc(label[:12])}</text>')
    inner = (
        f'<defs><linearGradient id="{uid}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{_OR_CLAIR}"/><stop offset="0.55" '
        f'stop-color="{_OR}"/><stop offset="1" stop-color="{_OR_SOMBRE}"/>'
        f'</linearGradient></defs>{bars}'
        f'<line x1="{pad_x}" y1="{zero_y:.1f}" x2="{width - pad_x}" '
        f'y2="{zero_y:.1f}" stroke="{_OR}" stroke-opacity="0.4"/>')
    best = max(rows, key=lambda r: r[1])
    desc = (f"{len(rows)} barres ; la plus haute : {best[0]} "
            f"({_fmt(best[1])}{unit}).")
    return _chart_frame(title, desc, width, height, inner,
                        _sr_table(title, rows, unit))


def ring_progress(value, maximum=100, label: str = "Progression",
                  size: int = 150, unit: str = "%") -> str:
    """Anneau de progression doré, pourcentage au centre."""
    maximum = _num(maximum, 100)
    if maximum <= 0:  # un plafond nul/négatif n'a pas de sens ici
        maximum = 100.0
    value = max(0.0, min(_num(value), maximum))
    pct = value / maximum * 100
    size = max(80, min(int(_num(size, 150)) or 150, 420))
    c, r, sw = size / 2, size / 2 - 14, max(8.0, size * 0.075)
    circ = 2 * math.pi * r
    uid = _next_id("anneau")
    inner = (
        f'<defs><linearGradient id="{uid}" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{_OR_SOMBRE}"/><stop offset="0.6" '
        f'stop-color="{_OR}"/><stop offset="1" stop-color="{_OR_CLAIR}"/>'
        f'</linearGradient></defs>'
        f'<circle cx="{c}" cy="{c}" r="{r}" fill="none" stroke="{_OR}" '
        f'stroke-opacity="0.16" stroke-width="{sw:.1f}"/>'
        f'<circle class="art-ring-fill" cx="{c}" cy="{c}" r="{r}" fill="none" '
        f'stroke="url(#{uid})" stroke-width="{sw:.1f}" stroke-linecap="round" '
        f'stroke-dasharray="{circ * pct / 100:.1f} {circ:.1f}" '
        f'transform="rotate(-90 {c} {c})"/>'
        f'<text x="{c}" y="{c + 2}" text-anchor="middle" class="art-ring-pct">'
        f'{_esc(_fmt(pct))}{_esc(unit)}</text>'
        f'<text x="{c}" y="{c + size * 0.16:.0f}" text-anchor="middle" '
        f'class="art-axis">{_esc(str(label)[:26])}</text>')
    desc = f"{label} : {_fmt(value)} sur {_fmt(maximum)} ({_fmt(pct)} %)."
    return _chart_frame(label, desc, size, size, inner,
                        _sr_table(label, [(label, value)], unit),
                        css="art-chart art-chart-ring")


def gauge(value, minimum=0, maximum=100, label: str = "Jauge",
          unit: str = "", width: int = 320) -> str:
    """Jauge semi-circulaire impériale, aiguille losange."""
    lo, hi = _num(minimum), _num(maximum, 100)
    if hi <= lo:
        hi = lo + 1
    value = max(lo, min(_num(value, lo), hi))
    frac = (value - lo) / (hi - lo)
    width = max(200, min(int(_num(width, 320)) or 320, 640))
    height = int(width * 0.62)
    cx, cy, r = width / 2, height - 26, width / 2 - 26
    angle = math.pi * (1 - frac)
    nx, ny = cx + (r - 16) * math.cos(angle), cy - (r - 16) * math.sin(angle)
    uid = _next_id("jauge")
    ticks = ""
    for i in range(11):
        a = math.pi * (1 - i / 10)
        major = i % 5 == 0
        r1 = r - (15 if major else 9)
        ticks += (f'<line x1="{cx + r1 * math.cos(a):.1f}" y1="{cy - r1 * math.sin(a):.1f}" '
                  f'x2="{cx + r * math.cos(a):.1f}" y2="{cy - r * math.sin(a):.1f}" '
                  f'stroke="{_OR}" stroke-width="{2 if major else 1.1}" opacity="0.8"/>')
    arc_len = math.pi * r
    inner = (
        f'<defs><linearGradient id="{uid}" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{_OR_SOMBRE}"/><stop offset="0.55" '
        f'stop-color="{_OR}"/><stop offset="1" stop-color="{_OR_CLAIR}"/>'
        f'</linearGradient></defs>'
        f'<path d="M{cx - r} {cy} A{r} {r} 0 0 1 {cx + r} {cy}" fill="none" '
        f'stroke="{_OR}" stroke-opacity="0.16" stroke-width="13" stroke-linecap="round"/>'
        f'<path class="art-gauge-fill" d="M{cx - r} {cy} A{r} {r} 0 0 1 {cx + r} {cy}" '
        f'fill="none" stroke="url(#{uid})" stroke-width="13" stroke-linecap="round" '
        f'stroke-dasharray="{arc_len * frac:.1f} {arc_len:.1f}"/>'
        f'{ticks}<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" '
        f'stroke="{_OR_CLAIR}" stroke-width="3" stroke-linecap="round"/>'
        + _acc(cx, cy, 6)
        + f'<text x="{cx}" y="{cy - r * 0.34:.0f}" text-anchor="middle" '
          f'class="art-ring-pct">{_esc(_fmt(value))}{_esc(unit)}</text>'
          f'<text x="{cx - r}" y="{cy + 20}" text-anchor="middle" class="art-axis">'
          f'{_esc(_fmt(lo))}</text>'
          f'<text x="{cx + r}" y="{cy + 20}" text-anchor="middle" class="art-axis">'
          f'{_esc(_fmt(hi))}</text>')
    desc = f"{label} : {_fmt(value)}{unit}, entre {_fmt(lo)} et {_fmt(hi)}."
    return _chart_frame(label, desc, width, height, inner,
                        _sr_table(label, [(label, value)], unit),
                        css="art-chart art-chart-gauge")


def sparkline(values, label: str = "Tendance", width: int = 160,
              height: int = 44, unit: str = "") -> str:
    """Mini-courbe dorée avec aire, pour cartes et listes."""
    rows = _clean_series([(str(i + 1), v) for i, v in enumerate(values or [])],
                         limit=90)
    if not rows:
        rows = [("1", 0.0)]
    width = max(60, min(int(_num(width, 240)) or 240, 480))
    height = max(24, min(int(_num(height, 64)) or 64, 160))
    vals = [v for _, v in rows]
    vmin, vmax = min(vals), max(vals)
    if vmax == vmin:
        vmax = vmin + 1
    pts = [(4 + (width - 8) * i / max(1, len(rows) - 1),
            4 + (height - 10) * (1 - (v - vmin) / (vmax - vmin)))
           for i, v in enumerate(vals)]
    uid = _next_id("spark")
    line = _smooth_path(pts)
    inner = (
        f'<defs><linearGradient id="{uid}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{_OR}" stop-opacity="0.45"/>'
        f'<stop offset="1" stop-color="{_OR}" stop-opacity="0"/></linearGradient></defs>'
        f'<path d="{line} L{pts[-1][0]:.1f} {height - 2} L{pts[0][0]:.1f} {height - 2} Z" '
        f'fill="url(#{uid})"/>'
        f'<path d="{line}" fill="none" stroke="{_OR_CLAIR}" stroke-width="2.2" '
        f'stroke-linecap="round"/>'
        f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.2" '
        f'fill="{_OR_CLAIR}"/>')
    trend = "en hausse" if vals[-1] > vals[0] else (
        "en baisse" if vals[-1] < vals[0] else "stable")
    desc = (f"Tendance {trend} : de {_fmt(vals[0])}{unit} à "
            f"{_fmt(vals[-1])}{unit}.")
    return _chart_frame(label, desc, width, height, inner,
                        _sr_table(label, rows, unit),
                        css="art-chart art-chart-spark")


def calendar_heatmap(days, title: str = "Activité", unit: str = "") -> str:
    """Heatmap calendrier : colonnes de 7 jours, intensité dorée.

    ``days`` : [(libellé date, valeur)] (max 371 = 53 semaines)."""
    rows = _clean_series(days, limit=371)
    if not rows:
        rows = [("", 0.0)]
    # Maximum réel affiché dans la description : ne pas inventer
    # « 1 » quand tout est à zéro ou négatif. Le dénominateur
    # d'opacité, lui, reste borné à 1 pour éviter la division par 0.
    vmax = max(v for _, v in rows)
    scale = max(vmax, 1.0)
    cell, gap = 13, 3.5
    cols = math.ceil(len(rows) / 7)
    width = int(cols * (cell + gap) + 8)
    height = int(7 * (cell + gap) + 30)
    cells = ""
    for i, (label, v) in enumerate(rows):
        col, row = divmod(i, 7)
        x, y = 4 + col * (cell + gap), 4 + row * (cell + gap)
        opacity = 0.07 + 0.93 * max(0.0, v) / scale
        cells += (f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" '
                  f'rx="3" fill="{_OR}" fill-opacity="{opacity:.2f}">'
                  f'<title>{_esc(label)} : {_esc(_fmt(v))}{_esc(unit)}</title></rect>')
    legend = ""
    for i in range(5):
        legend += (f'<rect x="{4 + i * (cell + gap):.1f}" y="{height - 18}" '
                   f'width="{cell}" height="{cell}" rx="3" fill="{_OR}" '
                   f'fill-opacity="{0.07 + 0.93 * i / 4:.2f}"/>')
    inner = (cells + legend
             + f'<text x="{4 + 5 * (cell + gap) + 6:.0f}" y="{height - 6}" '
               f'class="art-axis">moins → plus</text>')
    total = sum(v for _, v in rows)
    desc = (f"{len(rows)} jours, total {_fmt(total)}{unit}, "
            f"maximum {_fmt(vmax)}{unit} en un jour.")
    return _chart_frame(title, desc, width, height, inner,
                        _sr_table(title, rows, unit),
                        css="art-chart art-chart-heatmap")


# ---------------------------------------------------------------- motifs
def pattern_defs() -> str:
    """Motifs SVG réutilisables (<pattern>) : grille impériale, losanges,
    rayons. À inclure une fois ; référencer via fill="url(#art-motif-…)"."""
    return (
        '<svg class="art-sprite" aria-hidden="true" focusable="false" width="0" '
        'height="0"><defs>'
        f'<pattern id="art-motif-grille" width="44" height="44" '
        f'patternUnits="userSpaceOnUse"><path d="M44 0H0v44" fill="none" '
        f'stroke="{_OR}" stroke-opacity="0.13"/></pattern>'
        f'<pattern id="art-motif-losanges" width="36" height="36" '
        f'patternUnits="userSpaceOnUse"><path d="M18 3 33 18 18 33 3 18Z" '
        f'fill="none" stroke="{_OR}" stroke-opacity="0.16"/>'
        f'<circle cx="18" cy="18" r="1.6" fill="{_OR}" fill-opacity="0.35"/></pattern>'
        f'<pattern id="art-motif-points" width="22" height="22" '
        f'patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.3" '
        f'fill="{_OR}" fill-opacity="0.22"/></pattern>'
        '</defs></svg>')


def ornamental_divider(label: str = "") -> str:
    """Séparateur ornemental : filets, losange central, libellé optionnel."""
    text = (f'<span class="art-divider-label">{_esc(label)}</span>'
            if label else "")
    return (f'<div class="art-divider" aria-hidden="{"false" if label else "true"}">'
            f'<span class="art-divider-line"></span>'
            f'<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" '
            f'focusable="false">{_acc(12, 12, 7)}'
            f'<path d="M12 2v4M12 18v4" stroke="{_OR}" stroke-width="1.6"/></svg>'
            f"{text}<span class=\"art-divider-line\"></span></div>")


# ---------------------------------------------------------------- CSS art
CSS_ART = """
/* ===== Identité visuelle V8 (views80_art) — aucune ressource externe ===== */
:root{--art-or:var(--gold,#d4af37);--art-or-clair:var(--gold2,#f3d97b);
--art-or-sombre:var(--gold3,#8a6d1f);--art-encre:var(--bg,#06070c);
--art-texte:var(--text,#f0eddf)}
.art-sr-only{position:absolute!important;width:1px;height:1px;padding:0;
margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
.art-crest{color:var(--art-or);flex:none}
.art-ico{flex:none;vertical-align:-.18em}
.art-sprite{position:absolute;width:0;height:0;overflow:hidden}
/* fonds : halo doré, grille impériale, grain fin (dégradés CSS seuls) */
.art-halo{position:relative}
.art-halo::before{content:"";position:absolute;inset:-12% -6%;pointer-events:none;
background:radial-gradient(58% 52% at 50% 38%,rgba(212,175,55,.20),transparent 70%)}
.art-grille{background-image:linear-gradient(rgba(212,175,55,.07) 1px,transparent 1px),
linear-gradient(90deg,rgba(212,175,55,.07) 1px,transparent 1px);
background-size:44px 44px}
.art-grain{position:relative}
.art-grain::after{content:"";position:absolute;inset:0;pointer-events:none;opacity:.5;
background-image:radial-gradient(rgba(243,217,123,.10) 1px,transparent 1.4px),
radial-gradient(rgba(0,0,0,.28) 1px,transparent 1.4px);
background-size:5px 5px,7px 7px;background-position:0 0,3px 4px}
.art-fond-imperial{background:
radial-gradient(900px 520px at 82% -8%,rgba(212,175,55,.14),transparent 60%),
radial-gradient(760px 480px at -8% 108%,rgba(58,64,140,.30),transparent 58%),
linear-gradient(180deg,var(--bg2,#0b0d17),var(--bg,#06070c))}
/* bordure ornementale : double filet or + coins en losange */
.art-cadre{position:relative;border:1px solid rgba(212,175,55,.45);border-radius:18px;
box-shadow:inset 0 0 0 5px rgba(6,7,12,.65),inset 0 0 0 6px rgba(212,175,55,.28),
0 24px 60px rgba(0,0,0,.5)}
.art-cadre::before,.art-cadre::after{content:"";position:absolute;width:11px;height:11px;
background:var(--art-or);transform:rotate(45deg);z-index:1}
.art-cadre::before{top:-6px;left:-6px}
.art-cadre::after{bottom:-6px;right:-6px}
.art-divider{display:flex;align-items:center;gap:.9rem;margin:1.4rem 0;color:var(--art-or)}
.art-divider-line{flex:1;height:1px;
background:linear-gradient(90deg,transparent,rgba(212,175,55,.65),transparent)}
.art-divider-label{font-family:var(--serif,Georgia,serif);letter-spacing:.32em;
font-size:.72rem;text-transform:uppercase;color:var(--art-or-clair)}
/* états vides */
.art-empty{text-align:center;padding:2.2rem 1.4rem;border:1px dashed rgba(212,175,55,.35);
border-radius:18px;background:radial-gradient(420px 220px at 50% 0,rgba(212,175,55,.08),transparent 70%)}
.art-empty-svg{width:min(320px,86%);height:auto;margin:0 auto .6rem;display:block}
.art-empty-title{font-family:var(--serif,Georgia,serif);color:var(--art-or-clair);
font-size:1.22rem;margin:.2rem 0 .35rem}
.art-empty-text{color:var(--muted,#a7adc4);max-width:44ch;margin:0 auto}
.art-empty-action{margin-top:1.1rem}
/* graphiques */
.art-chart{margin:0}
.art-chart svg{width:100%;height:auto;display:block}
.art-chart-ring svg,.art-chart-gauge svg{max-width:340px;margin:0 auto}
.art-chart-spark svg{max-width:220px}
.art-chart-heatmap{overflow-x:auto}
.art-axis{fill:var(--muted,#a7adc4);font-size:11.5px;font-family:var(--sans,system-ui,sans-serif)}
.art-value{fill:var(--art-or-clair);font-size:12.5px;font-weight:700;
font-family:var(--sans,system-ui,sans-serif)}
.art-ring-pct{fill:var(--art-or-clair);font-size:30px;font-weight:700;
font-family:var(--serif,Georgia,serif)}
.art-chart-gauge .art-ring-pct{font-size:26px}
/* mouvement : uniquement si l'utilisateur l'accepte */
@media (prefers-reduced-motion:no-preference){
.art-crest .art-ring{transform-origin:50% 50%;animation:art-rotation 90s linear infinite}
.art-crest-ceremoniel .art-rays{transform-origin:50% 50%;animation:art-rotation 140s linear infinite}
.art-chart .art-line{stroke-dasharray:2400;stroke-dashoffset:2400;animation:art-trace 1.5s ease forwards}
.art-chart .art-bar{transform-origin:50% 100%;animation:art-monte .8s cubic-bezier(.2,.8,.3,1) both}
.art-empty-svg{animation:art-flotte 7s ease-in-out infinite}
@keyframes art-rotation{to{transform:rotate(360deg)}}
@keyframes art-trace{to{stroke-dashoffset:0}}
@keyframes art-monte{from{transform:scaleY(0)}to{transform:scaleY(1)}}
@keyframes art-flotte{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}}
@media (prefers-reduced-motion:reduce){
.art-crest .art-ring,.art-crest-ceremoniel .art-rays,.art-chart .art-line,
.art-chart .art-bar,.art-empty-svg{animation:none!important;transition:none!important}}
@media (forced-colors:active){
.art-crest,.art-ico,.art-divider{color:CanvasText}
.art-empty,.art-cadre{border-color:CanvasText;box-shadow:none}
.art-axis,.art-value,.art-ring-pct{fill:CanvasText}}
@media print{.art-halo::before,.art-grain::after{display:none}
.art-empty{border-color:#999}.art-axis{fill:#333}.art-value,.art-ring-pct{fill:#54400c}}
"""
