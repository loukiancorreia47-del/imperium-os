"""IMPERIUM OS V5.5 « Sans relâche » — capacités du Gardien des Systèmes.

Modules livrés ici (bibliothèque standard uniquement, données locales,
rien d'inventé dans les données impériales) :
- Messagerie interne entre comptes (envoi, boîte, lu/non lu, suppression
  par côté, permissions strictes expéditeur/destinataire).
- Fichiers gérés : métadonnées + contenu borné en base, quotas, types
  autorisés vérifiés (extension + signature), empreinte SHA-256,
  téléchargement contrôlé.
- Documents riches : Markdown sûr rendu sans HTML brut, versions,
  restauration.
- Tableau de bord personnalisable par utilisateur (widgets connus,
  ordre et visibilité validés) et thèmes personnalisés (couleurs hex
  validées, contraste WCAG calculé, minimum imposé).
- Automatisations visuelles : conditions/actions structurées validées,
  évaluation sûre sans eval, anti-doublon journalier.
- Rapports PDF générés en stdlib pure (PDF valide multi-pages, texte
  échappé) et graphiques SVG interactifs sur données réelles.
- Import/export universel JSON/CSV validé et borné.
- Journal d'activité filtrable (requêtes bornées, périmètre par rôle).
- Centre d'aide cherchable (contenu réel sur les modules), favoris.
- Planification des Gardiens en arrière-plan : file de missions, états
  honnêtes — runner Ollama réel optionnel via AssistantService
  (``build_ollama_runner`` : sonde + modèle configuré et présent),
  prompt borné par Gardien, résultat/échec consignés ; sans modèle
  local joignable, aucune exécution n'est prétendue : les missions
  passent « Prête » en attente du modèle.
- Thème personnalisé global : ``V55Service.theme_css_global(user)``
  produit les variables CSS validées du layout (``--bg``, ``--panel``,
  ``--text``, ``--gold``…) ; chaîne vide sans thème personnalisé, pour
  laisser les thèmes prédéfinis du compte décider.

Schéma v7 : ``ensure_schema(db)`` crée les tables ``v55_*`` de façon
idempotente (appelée par le constructeur du service, donc le module
fonctionne avant même l'intégration) ; ``migrate_v7(db)`` fait la même
chose et porte ``PRAGMA user_version`` à 7. Le coordinateur branche la
migration dans db.py (SCHEMA_VERSION = 7) — voir le rapport de mission.
Guide de lecture : d'abord des fonctions pures sans base de données
(Markdown sûr, couleurs et contraste, PDF, graphiques SVG, aide,
runner Ollama des Gardiens), puis ``V55Service`` par sections
(messagerie, fichiers, documents riches, disposition et thème,
règles visuelles, rapports, import/export, journal d'activité,
centre d'aide, file des Gardiens). Chaque écriture est auditée sans
contenu sensible. Erreurs affichables : ``V55Error`` en français.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import html
import io
import json
import math
import re
import sqlite3
import textwrap
import unicodedata
from datetime import datetime, timezone

from .db import iso, utcnow
from .empire30 import GUARDIANS
from .files_crypto75 import (FileCryptoError, decrypt_bytes,
                             encrypt_bytes, rotate_stream)
from .security import validate_password_strength
from .hardening60 import (Hardening60Error, csv_cell_safe,
                          loads_json_bounded, strip_bidi_controls)

SCHEMA_VERSION_55 = 7

SCHEMA_V7 = """
CREATE TABLE IF NOT EXISTS v55_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reply_to_id INTEGER REFERENCES v55_messages(id) ON DELETE SET NULL,
    subject TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, read_at TEXT,
    sender_deleted INTEGER NOT NULL DEFAULT 0,
    recipient_deleted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS v55_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL, content_type TEXT NOT NULL,
    size INTEGER NOT NULL, sha256 TEXT NOT NULL,
    visibility TEXT NOT NULL DEFAULT 'privé'
        CHECK (visibility IN ('privé','partagé')),
    data BLOB NOT NULL, downloads INTEGER NOT NULL DEFAULT 0,
    encrypted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v55_rich_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL, body_md TEXT NOT NULL DEFAULT '',
    visibility TEXT NOT NULL DEFAULT 'privé'
        CHECK (visibility IN ('privé','partagé')),
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v55_rich_document_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL
        REFERENCES v55_rich_documents(id) ON DELETE CASCADE,
    version INTEGER NOT NULL, title TEXT NOT NULL,
    body_md TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS v55_dashboard_layouts (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    layout_json TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v55_user_themes (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL DEFAULT 'Personnalisé',
    background TEXT NOT NULL, surface TEXT NOT NULL,
    text_color TEXT NOT NULL, accent TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v55_visual_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL, conditions_json TEXT NOT NULL,
    actions_json TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
    last_run TEXT, run_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v55_visual_rule_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id INTEGER NOT NULL REFERENCES v55_visual_rules(id) ON DELETE CASCADE,
    marker TEXT NOT NULL UNIQUE, summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v55_help_state (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic_id TEXT NOT NULL, favorite INTEGER NOT NULL DEFAULT 0,
    views INTEGER NOT NULL DEFAULT 0, last_viewed_at TEXT,
    PRIMARY KEY (user_id, topic_id)
);
CREATE TABLE IF NOT EXISTS v55_guardian_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guardian TEXT NOT NULL, title TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'Normale'
        CHECK (priority IN ('Basse','Normale','Haute','Impériale')),
    status TEXT NOT NULL DEFAULT 'En file'
        CHECK (status IN ('En file','Prête','En cours','Terminée',
                          'Échouée','Annulée')),
    scheduled_for TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    result TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_v55_messages_recipient
    ON v55_messages(recipient_id, recipient_deleted, read_at, id DESC);
CREATE INDEX IF NOT EXISTS idx_v55_messages_sender
    ON v55_messages(sender_id, sender_deleted, id DESC);
CREATE INDEX IF NOT EXISTS idx_v55_files_owner
    ON v55_files(owner_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_v55_files_hash ON v55_files(owner_id, sha256);
CREATE INDEX IF NOT EXISTS idx_v55_rich_docs_owner
    ON v55_rich_documents(owner_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_v55_rich_versions_doc
    ON v55_rich_document_versions(document_id, version DESC);
CREATE INDEX IF NOT EXISTS idx_v55_rules_owner
    ON v55_visual_rules(owner_id, enabled);
CREATE INDEX IF NOT EXISTS idx_v55_queue_status
    ON v55_guardian_queue(status, scheduled_for, id)
"""

# Bornes dures (anti-DoS, cohérentes avec l'audit V5).
MAX_MESSAGE_SUBJECT = 200
MAX_MESSAGE_BODY = 10000
MAX_FILE_BYTES = 5 * 1024 * 1024
QUOTA_BYTES_PER_USER = 25 * 1024 * 1024
MAX_FILES_PER_USER = 200
MAX_DOC_TITLE = 200
MAX_DOC_BODY = 50000
MAX_IMPORT_CHARS = 2 * 1024 * 1024
MAX_IMPORT_ITEMS = 200
PAGE_SIZE_DEFAULT = 20
PAGE_SIZE_MAX = 100
# Plafonds V6 anti-gonflement (par compte sauf mention contraire).
MAX_MESSAGES_PER_USER = 5000
MAX_DOCS_PER_USER = 1000
MAX_DOC_VERSIONS = 50
MAX_RULES_PER_USER = 100
MAX_QUEUE_PENDING = 500

VISIBILITIES = ("privé", "partagé")
PRIORITIES = ("Basse", "Normale", "Haute", "Impériale")

# Types de fichiers autorisés : extension -> type MIME servi au
# téléchargement (toujours en pièce jointe). Aucun exécutable, aucun
# HTML/JS : un fichier déposé ne doit jamais devenir une page.
FILE_TYPES = {
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "json": "application/json",
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "svg": "image/svg+xml",
    "zip": "application/zip",
}
_TEXT_EXTS = {"txt", "md", "csv", "json", "svg"}
_SIGNATURES = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "gif": (b"GIF87a", b"GIF89a"),
    "zip": (b"PK\x03\x04", b"PK\x05\x06"),
}

# Widgets connus du tableau de bord personnalisable.
WIDGETS = {
    "messages": "Messagerie interne (non lus)",
    "fichiers": "Mes fichiers et quota",
    "documents": "Documents riches récents",
    "objectifs": "Objectifs impériaux",
    "maintenance": "Maintenance et échéances",
    "calendrier": "Calendrier impérial",
    "statistiques": "Statistiques de l'Empire",
    "activite": "Journal d'activité récent",
    "gardiens": "File des Gardiens",
    "aide": "Centre d'aide et favoris",
}

DEFAULT_THEME = {
    "name": "Noir et or (défaut)",
    "background": "#0b0c14", "surface": "#151726",
    "text_color": "#ece7d9", "accent": "#d4af37",
}

# Champs mesurables des automatisations visuelles (données réelles).
RULE_FIELDS = {
    "taches_ouvertes": "Tâches ouvertes",
    "taches_echues": "Tâches échues",
    "messages_non_lus": "Mes messages non lus",
    "fichiers_total": "Mes fichiers déposés",
    "documents_total": "Mes documents riches",
    "objectifs_en_cours": "Objectifs en cours",
    "maintenances_en_retard": "Maintenances en retard",
    "missions_en_file": "Missions Gardiens en file",
    "heure": "Heure actuelle (UTC, 0-23)",
}
RULE_OPS = (">", ">=", "<", "<=", "==", "!=")
RULE_ACTIONS = {
    "notification": "Créer une notification pour moi",
    "tache": "Créer une tâche de suivi",
    "note": "Créer une note",
    "journal": "Écrire au journal de qualité",
}

EXPORT_MODULES = ("documents", "regles", "fichiers", "messages",
                  "disposition", "theme", "favoris")


class V55Error(ValueError):
    """Erreur métier V5.5, message affichable en français."""


def _clean(value, limit=500):
    """Texte nettoyé : chaîne, espaces de bord retirés, longueur bornée."""
    return str(value or "").strip()[:limit]


def _bounded_int(value, default, low, high):
    """Entier borné entre low et high ; valeur illisible = défaut, jamais
    de plantage."""
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def _page_params(page, per_page):
    """Page et taille de page validées et bornées."""
    page = _bounded_int(page, 1, 1, 100000)
    per_page = _bounded_int(per_page, PAGE_SIZE_DEFAULT, 1, PAGE_SIZE_MAX)
    return page, per_page


def _paginate(total, page, per_page):
    """Métadonnées de pagination : total, pages, page ramenée dans les
    bornes, offset."""
    pages = max(1, math.ceil(total / per_page)) if total else 1
    page = min(page, pages)
    return {"total": total, "page": page, "pages": pages,
            "per_page": per_page, "offset": (page - 1) * per_page}


def ensure_schema(db):
    """Crée les tables v7 (v55_*) si absentes. Idempotent, sans perte,
    ne touche pas à PRAGMA user_version (voir migrate_v7).

    V7.5 : ajoute ``v55_files.encrypted`` aux bases existantes
    (additif, idempotent, défaut 0 = clair historique)."""
    for statement in SCHEMA_V7.split(";"):
        statement = statement.strip()
        if statement:
            db.execute(statement)
    columns = {row[1] for row in
               db.query("PRAGMA table_info(v55_files)")}
    if columns and "encrypted" not in columns:
        db.execute("ALTER TABLE v55_files ADD COLUMN encrypted"
                   " INTEGER NOT NULL DEFAULT 0")


def migrate_v7(db):
    """Migration schéma v6 -> v7 : tables v55_* + user_version = 7.
    Idempotente : rejouable sans effet de bord."""
    ensure_schema(db)
    if db.schema_version() < SCHEMA_VERSION_55:
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION_55}")
    return db.schema_version()


# --------------------------------------------------------------- Markdown sûr
_CODE_SPAN = re.compile(r"`([^`\n]{1,500})`")
_LINK = re.compile(r"\[([^\]\n]{1,200})\]\((https?://[^\s)]{1,500})\)")
_BOLD = re.compile(r"\*\*([^*\n]{1,500})\*\*")
_ITALIC = re.compile(r"(?<![*\w])\*([^*\n]{1,500})\*(?!\*)")


def _inline_md(text):
    """Formatage en ligne sur texte DÉJÀ échappé : aucun HTML brut ne
    survit, seuls http/https sont acceptés comme liens."""
    escaped = html.escape(text, quote=True)
    stash = []

    def keep(fragment):
        """Aide locale : voir le contexte de la fonction englobante."""
        stash.append(fragment)
        return f"\x00{len(stash) - 1}\x00"

    escaped = _CODE_SPAN.sub(
        lambda m: keep(f"<code>{m.group(1)}</code>"), escaped)
    escaped = _LINK.sub(
        lambda m: keep(f'<a href="{m.group(2)}" rel="noopener noreferrer">'
                       f"{m.group(1)}</a>"), escaped)
    escaped = _BOLD.sub(r"<strong>\1</strong>", escaped)
    escaped = _ITALIC.sub(r"<em>\1</em>", escaped)
    for index, fragment in enumerate(stash):
        escaped = escaped.replace(f"\x00{index}\x00", fragment)
    return escaped


def render_markdown_safe(source):
    """Rend un sous-ensemble Markdown sûr : titres, paragraphes, listes,
    citations, code, gras/italique, liens http(s). Le HTML brut est
    échappé, jamais interprété."""
    source = str(source or "").replace("\x00", "")[:MAX_DOC_BODY]
    out, paragraph, list_items, list_tag = [], [], [], None
    in_code, code_lines = False, []

    def flush_paragraph():
        """Aide locale : voir le contexte de la fonction englobante."""
        if paragraph:
            out.append("<p>" + "<br>".join(
                _inline_md(line) for line in paragraph) + "</p>")
            paragraph.clear()

    def flush_list():
        """Aide locale : voir le contexte de la fonction englobante."""
        nonlocal list_tag
        if list_items:
            out.append(f"<{list_tag}>" + "".join(
                f"<li>{_inline_md(item)}</li>" for item in list_items)
                + f"</{list_tag}>")
            list_items.clear()
            list_tag = None

    for raw in source.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            if in_code:
                out.append("<pre><code>" + html.escape(
                    "\n".join(code_lines)) + "</code></pre>")
                code_lines, in_code = [], False
            else:
                flush_paragraph(); flush_list(); in_code = True
            continue
        if in_code:
            code_lines.append(line)
            continue
        stripped = line.strip()
        if not stripped:
            flush_paragraph(); flush_list(); continue
        heading = re.match(r"^(#{1,3})\s+(.+)$", stripped)
        if heading:
            flush_paragraph(); flush_list()
            level = len(heading.group(1)) + 1  # h2..h4 dans la page
            out.append(f"<h{level}>{_inline_md(heading.group(2))}</h{level}>")
            continue
        if re.match(r"^-{3,}$", stripped):
            flush_paragraph(); flush_list(); out.append("<hr>"); continue
        bullet = re.match(r"^[-*]\s+(.+)$", stripped)
        numbered = re.match(r"^\d{1,3}[.)]\s+(.+)$", stripped)
        if bullet or numbered:
            flush_paragraph()
            tag = "ul" if bullet else "ol"
            if list_tag not in (None, tag):
                flush_list()
            list_tag = tag
            list_items.append((bullet or numbered).group(1))
            continue
        if stripped.startswith("> "):
            flush_paragraph(); flush_list()
            out.append(f"<blockquote>{_inline_md(stripped[2:])}</blockquote>")
            continue
        flush_list()
        paragraph.append(stripped)
    if in_code:
        out.append("<pre><code>" + html.escape(
            "\n".join(code_lines)) + "</code></pre>")
    flush_paragraph(); flush_list()
    return "\n".join(out)


# ------------------------------------------------------------------- couleurs
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def validate_hex_color(value, label="Couleur"):
    """Couleur #rrggbb validée et rendue en minuscules ; sinon V55Error."""
    value = _clean(value, 7)
    if not _HEX_COLOR.match(value):
        raise V55Error(f"{label} invalide : format attendu #rrggbb.")
    return value.lower()


def _luminance(hex_color):
    """Luminance relative WCAG d'une couleur #rrggbb (0 noir, 1 blanc)."""
    channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
              for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(color_a, color_b):
    """Ratio de contraste WCAG entre deux couleurs #rrggbb (1 à 21)."""
    lum_a = _luminance(validate_hex_color(color_a))
    lum_b = _luminance(validate_hex_color(color_b))
    lighter, darker = max(lum_a, lum_b), min(lum_a, lum_b)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def _mix_hex(color_a, color_b, weight_b):
    """Mélange deux couleurs #rrggbb validées ; sortie #rrggbb."""
    a = validate_hex_color(color_a)
    b = validate_hex_color(color_b)
    weight_b = max(0.0, min(1.0, float(weight_b)))
    channels = []
    for i in (1, 3, 5):
        va, vb = int(a[i:i + 2], 16), int(b[i:i + 2], 16)
        channels.append(round(va + (vb - va) * weight_b))
    return "#%02x%02x%02x" % tuple(channels)


def theme_css_global(theme):
    """Variables CSS du layout global pour un thème personnalisé.

    Fonction pure : ``theme`` est le dict de ``get_theme`` (ou None).
    Retourne "" si le thème n'est pas personnalisé (``custom`` faux) —
    les thèmes prédéfinis du compte (noir-or, clair…) gardent alors la
    main — ou si une couleur stockée est invalide : le layout ne doit
    jamais casser pour un thème corrompu. Sinon, produit les variables
    réellement consommées par views.py (``--bg/--bg2``, ``--panel*``,
    ``--text/--muted/--faint``, ``--gold*``, ``--line-soft``) plus les
    ``--v55-*`` du Centre V5.5. Toutes les valeurs sont des #rrggbb
    validés ou dérivés par mélange de couleurs validées : aucune
    injection CSS possible.

    Branchement layout (coordinateur, views.py + web.py) : passer le
    résultat en attribut style du <body> — il écrase alors :root et
    body.theme-* — ou dans un <style> après le style principal avec un
    sélecteur au moins aussi spécifique (``:root body{...}``).
    """
    if not theme or not theme.get("custom"):
        return ""
    try:
        background = validate_hex_color(theme["background"])
        surface = validate_hex_color(theme["surface"])
        text = validate_hex_color(theme["text_color"])
        accent = validate_hex_color(theme["accent"])
    except (KeyError, TypeError, V55Error):
        return ""
    muted = _mix_hex(text, background, 0.35)
    if contrast_ratio(muted, background) < 4.5:
        muted = text  # lisibilité d'abord, hiérarchie ensuite
    faint = _mix_hex(text, background, 0.5)
    if contrast_ratio(faint, background) < 3.0:
        faint = muted
    accent_rgb = ",".join(str(int(accent[i:i + 2], 16)) for i in (1, 3, 5))
    variables = [
        ("--bg", background),
        ("--bg2", _mix_hex(background, surface, 0.45)),
        ("--panel", surface),
        ("--panel2", _mix_hex(surface, text, 0.06)),
        ("--panel3", _mix_hex(surface, text, 0.12)),
        ("--line", _mix_hex(surface, text, 0.28)),
        ("--line-soft", f"rgba({accent_rgb},.25)"),
        ("--gold", accent),
        ("--gold2", _mix_hex(accent, "#ffffff", 0.25)),
        ("--gold3", _mix_hex(accent, "#000000", 0.3)),
        ("--text", text),
        ("--muted", muted),
        ("--faint", faint),
        ("--v55-bg", background),
        ("--v55-background", background),
        ("--v55-surface", surface),
        ("--v55-text", text),
        ("--v55-accent", accent),
    ]
    # V8.0.1 : le thème personnalisé pilote aussi les composants
    # « Obsidienne & or liquide » (--v80-*), sinon les cartes V8
    # restaient noir/or sur un fond personnalisé. L'accent ne sert
    # de couleur de texte V8 que s'il tient AA sur la surface ;
    # sinon repli sur la couleur de texte (lisibilité d'abord).
    accent_texte = accent if contrast_ratio(accent, surface) >= 4.5 else text
    on_accent = (background if contrast_ratio(background, accent) >= 4.5
                 else text if contrast_ratio(text, accent) >= 4.5
                 else "#000000" if contrast_ratio("#000000", accent)
                 >= contrast_ratio("#ffffff", accent) else "#ffffff")
    panel2 = _mix_hex(surface, text, 0.06)
    variables += [
        ("--v80-bg", background),
        ("--v80-bg2", _mix_hex(background, surface, 0.45)),
        ("--v80-panel", surface),
        ("--v80-panel2", panel2),
        ("--v80-text", text),
        ("--v80-muted", muted),
        ("--v80-faint", faint),
        ("--v80-gold", accent_texte),
        ("--v80-gold2", accent_texte),
        ("--v80-gold3", _mix_hex(accent, background, 0.3)),
        ("--v80-on-gold", on_accent),
        ("--v80-lien", accent_texte),
        ("--v80-focus", accent_texte),
        ("--v80-line", _mix_hex(surface, text, 0.28)),
        ("--v80-champ-fond", background),
        ("--v80-champ-bord", _mix_hex(surface, text, 0.45)),
        ("--v80-badge-or-fond", panel2),
        ("--v80-badge-or-texte", accent_texte),
        ("--v80-badge-neutre-fond", panel2),
        ("--v80-badge-neutre-texte", text),
        ("--v80-scene-fond", background),
        ("--v80-scene-texte", accent_texte),
    ]
    return ";".join(f"{name}:{value}" for name, value in variables)


# ------------------------------------------------------------------------ PDF
def _pdf_escape(text):
    """Texte échappé pour une chaîne PDF (parenthèses, antislash, latin-1)."""
    raw = str(text).encode("latin-1", "replace").decode("latin-1")
    return raw.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def generate_pdf(title, sections):
    """PDF valide en stdlib pure, multi-pages.

    ``sections`` : liste de (titre_de_section, [lignes]). Texte échappé,
    accents latins conservés (WinAnsi/latin-1), pagination automatique.
    """
    title = _clean(title, 200) or "Rapport impérial"
    flow = [(title, 18, 26), ("IMPERIUM OS — Ordinateur Impérial 7874",
                               10, 16),
            (datetime.now(timezone.utc).strftime("Généré le %Y-%m-%d %H:%M UTC"),
             10, 22)]
    for section in list(sections or [])[:50]:
        try:
            heading, lines = section
        except (TypeError, ValueError):
            continue  # section mal formée : ignorée, PDF quand même
        flow.append((_clean(heading, 200), 13, 22))
        if isinstance(lines, str):
            lines = [lines]  # un texte simple = une ligne, pas des lettres
        for line in list(lines or [])[:2000]:
            for wrapped in textwrap.wrap(str(line), width=88) or [""]:
                flow.append((wrapped, 11, 15))
        flow.append(("", 11, 8))
    pages, current, y = [], [], 800
    for text, size, leading in flow:
        if y - leading < 56:
            pages.append(current)
            current, y = [], 800
        current.append((text, size, y))
        y -= leading
    pages.append(current)

    objects = []  # (numéro, octets)
    font_id = 3
    page_ids = [4 + 2 * i for i in range(len(pages))]
    objects.append((1, b"<< /Type /Catalog /Pages 2 0 R >>"))
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append((2, f"<< /Type /Pages /Kids [{kids}] "
                       f"/Count {len(pages)} >>".encode()))
    objects.append((font_id, b"<< /Type /Font /Subtype /Type1 "
                             b"/BaseFont /Helvetica "
                             b"/Encoding /WinAnsiEncoding >>"))
    for index, page in enumerate(pages):
        content_id = page_ids[index] + 1
        stream_lines = []
        for text, size, pos_y in page:
            if not text:
                continue
            stream_lines.append(
                f"BT /F1 {size} Tf 50 {pos_y} Td "
                f"({_pdf_escape(text)}) Tj ET")
        stream_lines.append(
            f"BT /F1 9 Tf 50 36 Td (Page {index + 1} / {len(pages)}"
            " - IMPERIUM OS V5.5) Tj ET")
        stream = "\n".join(stream_lines).encode("latin-1", "replace")
        objects.append((page_ids[index],
                        "<< /Type /Page /Parent 2 0 R "
                        "/MediaBox [0 0 595 842] "
                        f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
                        f"/Contents {content_id} 0 R >>".encode()))
        objects.append((content_id,
                        b"<< /Length " + str(len(stream)).encode()
                        + b" >>\nstream\n" + stream + b"\nendstream"))
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number, body in sorted(objects):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_at = len(out)
    count = max(offsets) + 1
    out += f"xref\n0 {count}\n".encode()
    out += b"0000000000 65535 f \n"
    for number in range(1, count):
        out += f"{offsets[number]:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {count} /Root 1 0 R >>\n"
            f"startxref\n{xref_at}\n%%EOF\n").encode()
    return bytes(out)


# ------------------------------------------------------------------ SVG charts
def _chart_points(data):
    """Points de graphique propres : nombres finis positifs, étiquettes
    bornées, 60 max."""
    points = []
    for label, value in list(data or [])[:60]:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(number):
            continue
        points.append((_clean(label, 60), max(0.0, number)))
    return points


def svg_bar_chart(data, title="Graphique"):
    """Barres SVG interactives (infobulles <title>, focus clavier),
    étiquettes échappées, données fournies par l'appelant (réelles)."""
    points = _chart_points(data)
    title = _clean(title, 120)
    if not points:
        return ('<p class="empty">Aucune donnée à représenter pour '
                f'« {html.escape(title)} » pour le moment.</p>')
    width, height, base, top = 640, 320, 272, 36
    peak = max(value for _, value in points) or 1
    slot = (width - 70) / len(points)
    bar_w = max(6, slot * 0.62)
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" '
             f'aria-label="{html.escape(title, quote=True)}" '
             'class="u-maxw-100pct u-h-auto">',
             '<text x="10" y="22" fill="currentColor" '
             f'font-size="15" font-weight="bold">{html.escape(title)}</text>',
             f'<line x1="50" y1="{base}" x2="{width - 10}" y2="{base}" '
             'stroke="currentColor" stroke-opacity=".35"/>']
    for index, (label, value) in enumerate(points):
        bar_h = (base - top) * value / peak
        x = 55 + index * slot
        y = base - bar_h
        shown = int(value) if value == int(value) else round(value, 2)
        parts.append(
            f'<g tabindex="0"><title>{html.escape(label)} : {shown}</title>'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" '
            f'height="{max(bar_h, 1):.1f}" rx="3" fill="#d4af37"/>'
            f'<text x="{x + bar_w / 2:.1f}" y="{y - 5:.1f}" '
            'text-anchor="middle" fill="currentColor" '
            f'font-size="11">{shown}</text>'
            f'<text x="{x + bar_w / 2:.1f}" y="{base + 16}" '
            'text-anchor="middle" fill="currentColor" font-size="10">'
            f'{html.escape(label[:14])}</text></g>')
    parts.append("</svg>")
    return "".join(parts)


def svg_line_chart(data, title="Courbe"):
    """Courbe SVG interactive, mêmes garanties que les barres."""
    points = _chart_points(data)
    title = _clean(title, 120)
    if len(points) < 2:
        return svg_bar_chart(data, title)
    width, height, base, top = 640, 320, 272, 36
    peak = max(value for _, value in points) or 1
    step = (width - 90) / (len(points) - 1)
    coords = [(55 + i * step, base - (base - top) * v / peak)
              for i, (_, v) in enumerate(points)]
    polyline = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" '
             f'aria-label="{html.escape(title, quote=True)}" '
             'class="u-maxw-100pct u-h-auto">',
             '<text x="10" y="22" fill="currentColor" font-size="15" '
             f'font-weight="bold">{html.escape(title)}</text>',
             f'<line x1="50" y1="{base}" x2="{width - 10}" y2="{base}" '
             'stroke="currentColor" stroke-opacity=".35"/>',
             f'<polyline points="{polyline}" fill="none" stroke="#d4af37" '
             'stroke-width="2.5"/>']
    for (label, value), (x, y) in zip(points, coords):
        shown = int(value) if value == int(value) else round(value, 2)
        parts.append(
            f'<g tabindex="0"><title>{html.escape(label)} : {shown}</title>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#d4af37"/>'
            f'<text x="{x:.1f}" y="{base + 16}" text-anchor="middle" '
            'fill="currentColor" font-size="10">'
            f'{html.escape(label[:12])}</text></g>')
    parts.append("</svg>")
    return "".join(parts)


# ------------------------------------------------------------- centre d'aide
# Contenu réel sur les modules existants ; aucun fait impérial inventé.
HELP_TOPICS = (
    {"id": "messagerie", "category": "V5.5", "title": "Messagerie interne",
     "keywords": "message envoyer boîte réception lu non lu compte",
     "body": "Vous écrivez aux autres comptes d'IMPERIUM OS depuis "
             "/v55/messages. Seuls l'expéditeur et le destinataire voient "
             "un message ; la suppression ne retire le message que de "
             "votre côté. Le journal d'audit note l'envoi, jamais le "
             "contenu. Répondre pré-remplit l'objet avec « Re : »."},
    {"id": "fichiers", "category": "V5.5", "title": "Fichiers gérés et quotas",
     "keywords": "fichier déposer upload télécharger quota taille type",
     "body": "Chaque compte dispose de 25 Mio, 5 Mio par fichier, "
             "200 fichiers au maximum. Types acceptés : txt, md, csv, "
             "json, pdf, png, jpg, gif, svg, zip — vérifiés par extension "
             "et signature. Un fichier « partagé » est téléchargeable par "
             "les autres comptes ; « privé » reste à vous seul. Le "
             "téléchargement se fait toujours en pièce jointe."},
    {"id": "documents-riches", "category": "V5.5",
     "title": "Documents riches (Markdown sûr)",
     "keywords": "document markdown éditeur version restaurer titre",
     "body": "Écrivez en Markdown simple : # titres, - listes, **gras**, "
             "*italique*, `code`, > citations, liens https. Le HTML brut "
             "n'est jamais interprété : il s'affiche tel quel, échappé. "
             "Chaque modification crée une version ; vous pouvez "
             "restaurer une ancienne version, ce qui crée une nouvelle "
             "version sans rien perdre."},
    {"id": "tableau-de-bord", "category": "V5.5",
     "title": "Tableau de bord personnalisable",
     "keywords": "dashboard widgets ordre visibilité disposition accueil "
                 "glisser déposer drag monter descendre",
     "body": "Depuis /v55/dashboard, vous choisissez l'ordre et la "
             "visibilité des widgets de votre page V5.5. Glissez-déposez "
             "la poignée d'un widget, ou utilisez les boutons Monter / "
             "Descendre (accessibles au clavier) : l'ordre est enregistré "
             "aussitôt, et le formulaire reste utilisable sans JavaScript "
             "avec les champs d'ordre numérotés. Seuls les widgets connus "
             "sont acceptés, sans doublon ; la disposition est propre à "
             "votre compte."},
    {"id": "themes", "category": "V5.5", "title": "Thèmes personnalisés",
     "keywords": "thème couleur contraste fond accent lisibilité",
     "body": "Vous définissez fond, surface, texte et accent en "
             "#rrggbb. Le contraste texte/fond est calculé (norme WCAG) "
             "et doit atteindre 4,5 pour rester lisible ; sinon le thème "
             "est refusé avec le ratio obtenu. Un thème personnalisé "
             "s'applique à tout le site (variables du layout : fond, "
             "panneaux, texte, accent), pas seulement au Centre V5.5. "
             "Réinitialisation possible à tout moment vers le noir et "
             "or, qui rend la main aux thèmes prédéfinis du compte."},
    {"id": "regles-visuelles", "category": "V5.5",
     "title": "Automatisations visuelles",
     "keywords": "règle condition action si alors alerte doublon",
     "body": "Une règle combine des conditions mesurées sur vos données "
             "réelles (tâches échues, messages non lus, maintenances en "
             "retard…) et des actions (notification, tâche, note, "
             "journal). L'évaluation est structurée, sans code libre. "
             "Anti-doublon : la même alerte ne se répète pas le même jour "
             "à données égales."},
    {"id": "rapports", "category": "V5.5",
     "title": "Rapports PDF et graphiques",
     "keywords": "pdf rapport graphique svg statistiques imprimer",
     "body": "/v55/reports génère un rapport PDF réel (compteurs de "
             "votre base, activité récente) en bibliothèque standard, et "
             "affiche des graphiques SVG interactifs : survolez ou "
             "tabulez sur les barres pour lire les valeurs."},
    {"id": "import-export", "category": "V5.5",
     "title": "Import et export universels",
     "keywords": "export import json csv sauvegarde transfert données",
     "body": "Exportez vos documents, règles, fichiers (métadonnées), "
             "messages, disposition, thème et favoris en JSON ou CSV. "
             "L'import est validé et borné (200 éléments) : seuls les "
             "modules connus sont acceptés, les éléments invalides sont "
             "ignorés et comptés, jamais appliqués en silence."},
    {"id": "journal-activite", "category": "V5.5",
     "title": "Journal d'activité filtrable",
     "keywords": "audit journal activité historique filtre événement",
     "body": "/v55/activity filtre le journal d'audit par événement, "
             "acteur et dates, avec pagination. Un AGENT ne voit que sa "
             "propre activité ; EMPEREUR et ADMINISTRATEUR voient tout, "
             "comme pour le journal d'audit existant."},
    {"id": "file-gardiens", "category": "V5.5",
     "title": "File des Gardiens (arrière-plan)",
     "keywords": "gardien mission file planification ollama attente",
     "body": "Vous planifiez des missions pour les six Gardiens "
             "(G-001 à G-006) avec priorité et échéance. Au traitement, "
             "7874 sonde le modèle local Ollama configuré dans "
             "Paramètres : s'il est joignable et que le modèle est bien "
             "installé sous ce nom exact, chaque mission due est envoyée "
             "au modèle avec le rôle du Gardien concerné, et son rapport "
             "est consigné comme résultat, étiqueté du nom du modèle. "
             "Si le modèle échoue ou répond vide, la mission passe "
             "« Échouée » avec la cause. Sans Ollama joignable, les "
             "missions passent « Prête » en attente : aucune exécution "
             "n'est prétendue, aucun résultat n'est inventé. Le Gardien "
             "produit un rapport textuel, il ne modifie rien dans "
             "IMPERIUM OS."},
    {"id": "https-local", "category": "V5.5", "title": "HTTPS local",
     "keywords": "https tls certificat auto-signé chiffrement réseau local cert",
     "body": "Par défaut, IMPERIUM OS écoute en HTTP sur 127.0.0.1 : "
             "rien ne circule sur le réseau. Pour chiffrer, générez un "
             "certificat auto-signé avec « python -m imperium_os "
             "--make-cert data », vérifiez la paire avec « --check-tls "
             "--cert data/imperium-cert.pem --key data/imperium-key.pem "
             "», puis démarrez avec « --cert » et « --key » et ouvrez "
             "https://localhost:8787/. Le navigateur affichera « "
             "connexion non privée » la première fois : c'est normal, le "
             "certificat est auto-signé, le trafic est chiffré dès que "
             "vous acceptez. Pour supprimer l'avertissement, importez le "
             "certificat (jamais la clé) dans le magasin de confiance "
             "de Windows ou du navigateur. La clé privée ne quitte "
             "jamais cette machine : ni Git, ni Pont Impérial. "
             "Indispensable dès que vous écoutez hors de 127.0.0.1, "
             "sinon mot de passe et sessions circulent en clair sur le "
             "réseau local."},
    {"id": "signature-mise-a-jour", "category": "V5.5",
     "title": "Signature des mises à jour",
     "keywords": "mise à jour signature hmac manifeste paquet zip intégrité clé",
     "body": "Un paquet de mise à jour (ZIP) est accompagné d'un "
             "manifeste JSON signé en HMAC-SHA256 avec la clé locale de "
             "signature : version, taille et empreinte SHA-256 du ZIP y "
             "sont scellées. Avant installation, IMPERIUM OS vérifie "
             "l'empreinte, la taille, la signature et la version "
             "(rétrogradation refusée). En politique permissive (défaut, "
             "car le ZIP GitHub de Sa Majesté n'est pas signé), un "
             "paquet non signé est accepté avec avertissement ; en "
             "politique stricte, "
             "un paquet non signé est refusé ; une signature présente "
             "mais invalide est toujours refusée, quelle que soit la "
             "politique. Limite honnête : HMAC est symétrique, la clé "
             "qui signe est aussi celle qui vérifie — gardez-la sur "
             "cette machine, hors de Git et du Pont, comme la clé "
             "HTTPS."},
    {"id": "raccourcis-clavier", "category": "V5.5",
     "title": "Raccourcis clavier",
     "keywords": "raccourci clavier palette ctrl+k navigation touche accessibilité",
     "body": "Ctrl+K ouvre la palette de commande (flèches haut/bas "
             "puis Entrée pour ouvrir, Échap pour fermer). « ? » affiche "
             "l'aide des raccourcis, « / » va au champ de recherche de "
             "la page (sinon à la palette). Séquences « g » puis une "
             "touche : g d salle de contrôle, g c parler à 7874, g a "
             "archives, g t bureau de l'Empereur, g n notifications. "
             "Les raccourcis à une touche sont inactifs pendant la "
             "saisie dans un champ. Dans le tableau de bord V5.5, les "
             "boutons Monter / Descendre de chaque widget sont "
             "atteignables à la tabulation : le glisser-déposer n'est "
             "jamais obligatoire."},
    {"id": "securite", "category": "Système", "title": "Sécurité et permissions",
     "keywords": "csrf permission rôle empereur administrateur agent session",
     "body": "Chaque formulaire exige le jeton CSRF de session ; chaque "
             "route vérifie la permission du rôle côté serveur. Les "
             "mots de passe sont hachés (PBKDF2), les sessions révocables, "
             "la double authentification TOTP est disponible dans "
             "Mon compte. La V5.5 ajoute des contrôles de propriété : "
             "vos messages, fichiers privés et documents privés ne sont "
             "visibles que de vous."},
    {"id": "objectifs-maintenance", "category": "V5",
     "title": "Objectifs et maintenance (V5)",
     "keywords": "objectif étape maintenance équipement intervention préventif",
     "body": "Les objectifs impériaux calculent leur progression depuis "
             "les étapes cochées. Le registre de maintenance part vide : "
             "vous y inscrivez vos équipements réels (par exemple vos "
             "machines de BTS MSP), les interventions recalculent la "
             "prochaine échéance préventive selon l'intervalle défini."},
    {"id": "chat-7874", "category": "Quotidien", "title": "Parler à 7874",
     "keywords": "chat ollama modèle local conversation assistant",
     "body": "Le chat utilise le modèle local Ollama configuré dans "
             "Paramètres (défaut 127.0.0.1:11434). Si Ollama ne répond "
             "pas, le repli système le dit clairement et répond avec les "
             "compteurs réels — jamais en se faisant passer pour une IA. "
             "Les actions proposées attendent votre validation."},
    {"id": "pont-imperial", "category": "Mémoire",
     "title": "Pont Impérial et mémoire unifiée",
     "keywords": "pont export import mémoire synchronisation conflit",
     "body": "Le Pont Impérial échange la mémoire unifiée en JSON haché "
             "et signé entre ce site et l'Ordinateur Impérial externe. "
             "Les conflits vous sont présentés pour arbitrage, jamais "
             "tranchés en silence ; le confidentiel est exclu de "
             "l'export."},
    {"id": "sauvegarde", "category": "Système", "title": "Sauvegarde et restauration",
     "keywords": "sauvegarde backup restauration base sqlite copie",
     "body": "La base SQLite locale contient tout. L'EMPEREUR peut "
             "exporter une sauvegarde cohérente depuis NOVA CORE ; une "
             "restauration préparée est validée avant bascule au "
             "démarrage, l'ancienne base étant conservée à côté. "
             "L'auto-réparation V5 ne supprime jamais de données métier."},
)
HELP_BY_ID = {topic["id"]: topic for topic in HELP_TOPICS}


def _normalize(text):
    """Texte minuscule sans accents, pour chercher sans tenir compte des
    accents."""
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in decomposed
                   if not unicodedata.combining(c)).lower()


# ------------------------------------------------- runner Ollama des Gardiens
# Bornes du prompt de mission : titre et détail sont déjà bornés à
# l'enregistrement (200 / 4000), on resserre encore avant l'envoi au
# modèle, et le rapport consigné est borné comme avant (5000).
MAX_GUARDIAN_TITLE_CHARS = 200
MAX_GUARDIAN_DETAIL_CHARS = 3000
MAX_GUARDIAN_RESULT_CHARS = 5000


def guardian_prompt(mission):
    """(system, prompt) bornés pour une mission de Gardien.

    Le rôle du Gardien (code, nom, service, domaine — GUARDIANS) cadre
    la réponse ; le modèle produit un rapport textuel, il n'exécute
    rien et ne doit rien inventer de l'histoire impériale."""
    mission = mission or {}
    code = _clean(mission.get("guardian"), 10)
    known = {g[0]: g for g in GUARDIANS}.get(code)
    if known:
        _code, name, service, domain = known
    else:
        name, service, domain = "Gardien", "Service impérial", ""
    title = _clean(mission.get("title"), MAX_GUARDIAN_TITLE_CHARS)
    detail = str(mission.get("detail") or "")[:MAX_GUARDIAN_DETAIL_CHARS]
    priority = _clean(mission.get("priority"), 20) or "Normale"
    system = (
        f"Vous êtes le {name} ({code or 'G-???'}), {service}, sous la "
        "coordination de l'Ordinateur Impérial 7874, dans IMPERIUM OS. "
        f"Domaine : {domain} "
        "Vous traitez une mission planifiée et vous rendez un rapport "
        "en français, structuré et concret : constat, analyse, "
        "recommandations, points à vérifier. Distinguez VALIDÉ, EN "
        "COURS, PROPOSÉ et À VÉRIFIER ; n'inventez jamais l'histoire "
        "impériale, les noms des six départements ni aucun fait non "
        "fourni dans la mission — signalez ce qui manque au lieu de le "
        "combler. Vous êtes en lecture seule : vous ne modifiez aucune "
        "donnée et n'exécutez aucune commande, votre rapport attend la "
        "validation de Sa Majesté Impériale, le 150e Empereur, à qui "
        "vous vous adressez avec vouvoiement.")
    prompt = f"Mission (priorité {priority}) : {title}"
    if detail.strip():
        prompt += f"\n\nDétail fourni :\n{detail}"
    prompt += ("\n\nRendez votre rapport de Gardien sur cette mission, "
               "sans prétendre avoir exécuté d'action dans le système.")
    return system, prompt[:MAX_GUARDIAN_DETAIL_CHARS + 1000]


def ollama_runner_status(assistant):
    """État honnête de la liaison pour la file des Gardiens.

    ``available`` n'est vrai que si l'assistant est branché, qu'un
    modèle est configuré, qu'Ollama répond à la sonde et que le modèle
    configuré est présent sous ce nom exact (``model_present``). Dans
    tous les autres cas, ``reason`` dit pourquoi on attend — jamais de
    faux départ."""
    status = {"available": False, "model": "", "url": "", "reason": ""}
    if assistant is None:
        status["reason"] = "Aucun assistant 7874 branché sur cette page."
        return status
    try:
        settings = assistant.settings() or {}
    except Exception as exc:  # réglages illisibles : attente honnête
        status["reason"] = ("Réglages Ollama illisibles "
                            f"({type(exc).__name__}).")
        return status
    model = _clean(settings.get("ollama_model"), 120)
    status["model"] = model
    status["url"] = _clean(settings.get("ollama_url"), 200)
    if not model:
        status["reason"] = ("Aucun modèle Ollama configuré "
                            "(Paramètres, EMPEREUR).")
        return status
    try:
        probe = assistant.probe() or {}
    except Exception as exc:
        status["reason"] = ("Sonde Ollama en échec "
                            f"({type(exc).__name__}) : en attente.")
        return status
    status["url"] = _clean(probe.get("url"), 200) or status["url"]
    if not probe.get("reachable"):
        status["reason"] = (f"Ollama injoignable à {status['url']} : "
                            "missions en attente, rien n'est exécuté.")
        return status
    if probe.get("model_present") is False:
        status["reason"] = (
            f"Ollama répond, mais le modèle « {model} » n'est pas "
            "installé sous ce nom exact (comparez « ollama list » et "
            "Paramètres) : missions en attente.")
        return status
    status["available"] = True
    status["reason"] = (f"Modèle local « {model} » joignable à "
                        f"{status['url']} : les missions dues seront "
                        "réellement traitées.")
    return status


def build_ollama_runner(assistant, user=None, status=None):
    """Runner réel de la file, ou None si Ollama n'est pas prêt.

    Le runner appelle ``AssistantService.complete`` (appel ponctuel qui
    lève AssistantError en cas d'échec — jamais le repli système de
    ``ask``, qui serait un faux résultat). À défaut de ``complete``,
    ``ask`` n'est accepté que si sa source est bien « ollama ». Toute
    réponse vide ou non textuelle lève V55Error : la mission passera
    « Échouée » avec la cause, jamais « Terminée » sans rapport."""
    status = status if status is not None else ollama_runner_status(assistant)
    if not status.get("available"):
        return None
    model = status.get("model") or "?"

    def runner(mission):
        """Aide locale : voir le contexte de la fonction englobante."""
        system, prompt = guardian_prompt(mission)
        complete = getattr(assistant, "complete", None)
        if callable(complete):
            reply = complete(prompt, system=system, kind="redaction")
        elif user is not None and callable(getattr(assistant, "ask", None)):
            result = assistant.ask(user, prompt[:2000]) or {}
            if result.get("source") != "ollama":
                raise V55Error(
                    "Le modèle local n'a pas répondu (repli système) : "
                    "aucun résultat de Gardien prétendu.")
            reply = result.get("reply")
        else:
            raise V55Error("Assistant sans appel modèle utilisable.")
        if not isinstance(reply, str) or not reply.strip():
            raise V55Error("Réponse vide du modèle local : aucun rapport "
                           "de Gardien à consigner.")
        code = _clean((mission or {}).get("guardian"), 10)
        header = (f"[Rapport {code} — modèle local {model} via Ollama, "
                  "à valider par Sa Majesté]\n")
        return (header + reply.strip())[:MAX_GUARDIAN_RESULT_CHARS]

    return runner


class V55Service:
    """Logique métier V5.5. Chaque écriture est auditée (sans contenu
    sensible : ni corps de message, ni données de fichier)."""

    def __init__(self, db):
        self.db = db
        ensure_schema(db)

    # ------------------------------------------------------------- utilitaires
    def _count(self, sql, params=()):
        try:
            row = self.db.query_one(sql, params)
            return int(row[0]) if row else 0
        except sqlite3.Error:
            return 0

    def hub_summary(self, user):
        """Compteurs du centre V5.5 pour ce compte : messages, fichiers,
        documents, règles…"""
        return {
            "unread": self.unread_count(user),
            "files": self._count(
                "SELECT COUNT(*) FROM v55_files WHERE owner_id = ?",
                (user.id,)),
            "files_bytes": self._count(
                "SELECT COALESCE(SUM(size), 0) FROM v55_files"
                " WHERE owner_id = ?", (user.id,)),
            "documents": self._count(
                "SELECT COUNT(*) FROM v55_rich_documents WHERE owner_id = ?",
                (user.id,)),
            "rules_active": self._count(
                "SELECT COUNT(*) FROM v55_visual_rules"
                " WHERE owner_id = ? AND enabled = 1", (user.id,)),
            "queue_pending": self._count(
                "SELECT COUNT(*) FROM v55_guardian_queue"
                " WHERE status IN ('En file','Prête')"),
            "favorites": self._count(
                "SELECT COUNT(*) FROM v55_help_state"
                " WHERE user_id = ? AND favorite = 1", (user.id,)),
        }

    # ------------------------------------------------------------ messagerie
    def list_recipients(self, user):
        """Comptes actifs à qui l'on peut écrire (soi-même exclu)."""
        return [dict(r) for r in self.db.query(
            "SELECT id, username, display_name, role FROM users"
            " WHERE is_active = 1 AND id != ? ORDER BY display_name",
            (user.id,))]

    def send_message(self, user, recipient_id, subject, body="",
                     reply_to_id=None, ip=""):
        """Envoie un message interne ; destinataire actif exigé, audit sans le
        contenu."""
        subject = _clean(subject, MAX_MESSAGE_SUBJECT)
        body = str(body or "")[:MAX_MESSAGE_BODY]
        if not subject:
            raise V55Error("L'objet du message est obligatoire.")
        recipient_id = _bounded_int(recipient_id, 0, 0, 10 ** 9)
        if recipient_id == user.id:
            raise V55Error("Vous ne pouvez pas vous écrire à vous-même ; "
                           "utilisez plutôt une note.")
        recipient = self.db.query_one(
            "SELECT id, username FROM users WHERE id = ? AND is_active = 1",
            (recipient_id,))
        if not recipient:
            raise V55Error("Destinataire introuvable ou compte inactif.")
        reply_to = None
        if reply_to_id:
            original = self.db.query_one(
                "SELECT id FROM v55_messages WHERE id = ?"
                " AND (sender_id = ? OR recipient_id = ?)",
                (_bounded_int(reply_to_id, 0, 0, 10 ** 9), user.id, user.id))
            if not original:
                raise V55Error("Message d'origine introuvable.")
            reply_to = original["id"]
        if self._count(
                "SELECT COUNT(*) FROM v55_messages WHERE sender_id = ?",
                (user.id,)) >= MAX_MESSAGES_PER_USER:
            raise V55Error("Boîte d'envoi pleine : supprimez d'anciens "
                           "messages avant d'en envoyer d'autres.")
        message_id = self.db.execute(
            "INSERT INTO v55_messages(sender_id, recipient_id, reply_to_id,"
            " subject, body, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user.id, recipient_id, reply_to, subject, body, iso(utcnow())))
        self.db.audit("v55.messagerie.envoi", user.id, user.username,
                      f"message #{message_id} à {recipient['username']}", ip)
        return message_id

    def unread_count(self, user):
        """Nombre de messages non lus du compte."""
        return self._count(
            "SELECT COUNT(*) FROM v55_messages WHERE recipient_id = ?"
            " AND recipient_deleted = 0 AND read_at IS NULL", (user.id,))

    def inbox(self, user, box="recu", page=1, per_page=PAGE_SIZE_DEFAULT):
        """Boîte reçue ou envoyée, paginée, avec noms d'expéditeur et de
        destinataire."""
        if box not in ("recu", "envoye"):
            raise V55Error("Boîte inconnue (recu ou envoye).")
        page, per_page = _page_params(page, per_page)
        if box == "recu":
            where = "m.recipient_id = ? AND m.recipient_deleted = 0"
        else:
            where = "m.sender_id = ? AND m.sender_deleted = 0"
        total = self._count(
            f"SELECT COUNT(*) FROM v55_messages m WHERE {where}", (user.id,))
        paging = _paginate(total, page, per_page)
        rows = [dict(r) for r in self.db.query(
            "SELECT m.*, s.display_name AS sender_name,"
            " s.username AS sender_username,"
            " r.display_name AS recipient_name,"
            " r.username AS recipient_username"
            " FROM v55_messages m"
            " JOIN users s ON s.id = m.sender_id"
            " JOIN users r ON r.id = m.recipient_id"
            f" WHERE {where} ORDER BY m.id DESC LIMIT ? OFFSET ?",
            (user.id, paging["per_page"], paging["offset"]))]
        return {"items": rows, **paging, "box": box,
                "unread": self.unread_count(user)}

    def get_message(self, user, message_id, mark_read=True):
        """Lit un message du compte (expéditeur ou destinataire) et le marque
        lu si reçu."""
        row = self.db.query_one(
            "SELECT m.*, s.display_name AS sender_name,"
            " s.username AS sender_username,"
            " r.display_name AS recipient_name,"
            " r.username AS recipient_username"
            " FROM v55_messages m"
            " JOIN users s ON s.id = m.sender_id"
            " JOIN users r ON r.id = m.recipient_id"
            " WHERE m.id = ? AND (m.sender_id = ? OR m.recipient_id = ?)",
            (_bounded_int(message_id, 0, 0, 10 ** 9), user.id, user.id))
        if not row:
            raise V55Error("Message introuvable.")
        message = dict(row)
        if (mark_read and message["recipient_id"] == user.id
                and not message["read_at"]):
            read_at = iso(utcnow())
            self.db.execute(
                "UPDATE v55_messages SET read_at = ? WHERE id = ?",
                (read_at, message["id"]))
            message["read_at"] = read_at
        return message

    def mark_message_read(self, user, message_id, ip=""):
        """Marque un message reçu comme lu ; seul le destinataire le peut."""
        message = self.get_message(user, message_id, mark_read=True)
        if message["recipient_id"] != user.id:
            raise V55Error("Seul le destinataire peut marquer ce message lu.")
        return message

    def delete_message(self, user, message_id, ip=""):
        """Supprime un message de son propre côté seulement ; l'autre côté le
        garde."""
        message = self.get_message(user, message_id, mark_read=False)
        column = ("recipient_deleted" if message["recipient_id"] == user.id
                  else "sender_deleted")
        self.db.execute(
            f"UPDATE v55_messages SET {column} = 1 WHERE id = ?",
            (message["id"],))
        self.db.audit("v55.messagerie.suppression", user.id, user.username,
                      f"message #{message['id']} ({column})", ip)

    # --------------------------------------------------------------- fichiers
    @staticmethod
    def sanitize_filename(name):
        """Nom de fichier sûr : chemin retiré, contrôles et caractères bidi
        neutralisés."""
        name = strip_bidi_controls(name).replace("\\", "/").split("/")[-1]
        name = re.sub(r"[\x00-\x1f\x7f\"']", "", name).strip(" .")
        return name[:180]

    def quota_usage(self, user):
        """Quota fichiers du compte : octets utilisés, nombre, pourcentage."""
        used = self._count(
            "SELECT COALESCE(SUM(size), 0) FROM v55_files WHERE owner_id = ?",
            (user.id,))
        count = self._count(
            "SELECT COUNT(*) FROM v55_files WHERE owner_id = ?", (user.id,))
        return {"used_bytes": used, "quota_bytes": QUOTA_BYTES_PER_USER,
                "files": count, "max_files": MAX_FILES_PER_USER,
                "percent": round(100 * used / QUOTA_BYTES_PER_USER, 1)}

    # -- chiffrement V7.5 (files_crypto75) ---------------------------
    # Contexte authentifié lié à l'emplacement : déplacer le chiffré
    # vers une autre ligne/compte fait échouer le MAC. La phrase
    # secrète n'est jamais stockée ni journalisée.
    @staticmethod
    def _file_context(owner_id, file_id):
        return f"v55_file:{owner_id}:{file_id}"

    @staticmethod
    def _validate_passphrase(user, passphrase):
        try:
            validate_password_strength(passphrase, user.username)
        except ValueError as exc:
            raise V55Error(str(exc)) from None

    def _decrypt_row(self, row, passphrase):
        try:
            plain = decrypt_bytes(
                bytes(row["data"]), passphrase or "",
                context=self._file_context(row["owner_id"], row["id"]),
                max_bytes=MAX_FILE_BYTES)
        except FileCryptoError:
            # Erreur générique unique : aucun oracle (phrase fausse,
            # contexte faux, chiffré altéré sont indiscernables).
            raise V55Error(
                "Fichier chiffré illisible ou clé incorrecte.") from None
        if hashlib.sha256(plain).hexdigest() != row["sha256"]:
            raise V55Error("Fichier chiffré illisible ou clé incorrecte.")
        return plain

    def upload_file(self, user, filename, data, visibility="privé", ip="",
                    passphrase=None):
        # V6 : quota vérifié et insertion sérialisés — des dépôts
        # parallèles ne dépassent plus le quota ni le nombre de fichiers.
        """Dépose un fichier sous verrou : quota et doublons vérifiés sans
        course parallèle."""
        with self.db.serialized():
            return self._upload_file(user, filename, data, visibility, ip,
                                     passphrase=passphrase or None)

    def _upload_file(self, user, filename, data, visibility="privé", ip="",
                     passphrase=None):
        """Dépôt réel : type et signature vérifiés, quota, doublon rapproché,
        chiffrement optionnel."""
        name = self.sanitize_filename(filename)
        if not name or "." not in name:
            raise V55Error("Nom de fichier invalide (extension requise).")
        extension = name.rsplit(".", 1)[1].lower()
        if extension not in FILE_TYPES:
            raise V55Error(
                "Type de fichier refusé. Types acceptés : "
                + ", ".join(sorted(FILE_TYPES)) + ".")
        if visibility not in VISIBILITIES:
            raise V55Error("Visibilité inconnue (privé ou partagé).")
        if passphrase is not None:
            if not isinstance(passphrase, str):
                raise V55Error("Phrase secrète invalide.")
            if visibility == "partagé":
                raise V55Error(
                    "Un fichier chiffré ne peut pas être partagé : "
                    "déposez-le en privé, ou sans chiffrement.")
            self._validate_passphrase(user, passphrase)
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise V55Error("Fichier vide : rien à déposer.")
        data = bytes(data)
        if len(data) > MAX_FILE_BYTES:
            raise V55Error(
                f"Fichier trop volumineux : {len(data)} octets, "
                f"maximum {MAX_FILE_BYTES // (1024 * 1024)} Mio.")
        signatures = _SIGNATURES.get(extension)
        if signatures and not any(data.startswith(sig)
                                  for sig in signatures):
            raise V55Error(
                f"Le contenu ne correspond pas à un fichier .{extension} "
                "(signature vérifiée).")
        if extension in _TEXT_EXTS:
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                raise V55Error("Fichier texte non UTF-8 : dépôt refusé.")
        digest = hashlib.sha256(data).hexdigest()
        # Surcoût d'en-tête + MAC files_crypto75 (68 + 32 octets).
        stored_size = len(data) + (100 if passphrase else 0)
        existing = self.db.query_one(
            "SELECT * FROM v55_files WHERE owner_id = ? AND sha256 = ?",
            (user.id, digest))
        if existing:
            # Anti-doublon : même contenu, même compte.
            if existing["encrypted"] and not passphrase:
                raise V55Error(
                    "Ce contenu existe déjà sous forme chiffrée : "
                    "fournissez sa phrase secrète, ou déposez un "
                    "contenu différent.")
            if existing["encrypted"]:
                self._decrypt_row(existing, passphrase)  # vérifie
                self.db.execute(
                    "UPDATE v55_files SET name = ?, content_type = ?,"
                    " visibility = 'privé' WHERE id = ?",
                    (name, FILE_TYPES[extension], existing["id"]))
                return existing["id"]
            if passphrase:
                if self.quota_usage(user)["used_bytes"] + 100 \
                        > QUOTA_BYTES_PER_USER:
                    raise V55Error("Quota dépassé : chiffrement refusé.")
                # Migration en place du clair existant (même ligne,
                # contexte lié à son id).
                cipher = encrypt_bytes(
                    data, passphrase,
                    context=self._file_context(user.id, existing["id"]),
                    max_bytes=MAX_FILE_BYTES)
                self.db.execute(
                    "UPDATE v55_files SET name = ?, content_type = ?,"
                    " visibility = 'privé', data = ?, size = ?,"
                    " encrypted = 1 WHERE id = ?",
                    (name, FILE_TYPES[extension],
                     sqlite3.Binary(cipher), len(cipher),
                     existing["id"]))
                self.db.audit("v55.fichier.chiffre", user.id,
                              user.username,
                              f"{name} (#{existing['id']}, migration)",
                              ip)
                return existing["id"]
            # Le nom et la visibilité demandés sont appliqués (V6 :
            # avant, un dépôt « partagé » d'un contenu déjà privé
            # restait privé en silence), sans quota supplémentaire.
            # content_type suit l'extension du nouveau nom, sinon un
            # « note.md » restait servi en text/plain.
            self.db.execute(
                "UPDATE v55_files SET name = ?, content_type = ?,"
                " visibility = ? WHERE id = ?",
                (name, FILE_TYPES[extension], visibility,
                 existing["id"]))
            return existing["id"]
        usage = self.quota_usage(user)
        if usage["files"] >= MAX_FILES_PER_USER:
            raise V55Error("Nombre maximal de fichiers atteint "
                           f"({MAX_FILES_PER_USER}).")
        if usage["used_bytes"] + stored_size > QUOTA_BYTES_PER_USER:
            raise V55Error(
                "Quota dépassé : "
                f"{usage['used_bytes']} / {QUOTA_BYTES_PER_USER} octets "
                "déjà utilisés.")
        if passphrase:
            # Insertion en deux temps dans une transaction : l'id
            # (lié au contexte authentifié) est réservé, puis le
            # chiffré remplace le placeholder ; un échec ne laisse
            # aucune ligne partielle visible.
            with self.db.transaction():
                file_id = self.db.execute(
                    "INSERT INTO v55_files(owner_id, name, content_type,"
                    " size, sha256, visibility, data, encrypted,"
                    " created_at) VALUES (?, ?, ?, 0, ?, 'privé', ?, 1, ?)",
                    (user.id, name, FILE_TYPES[extension], digest,
                     sqlite3.Binary(b""), iso(utcnow())))
                cipher = encrypt_bytes(
                    data, passphrase,
                    context=self._file_context(user.id, file_id),
                    max_bytes=MAX_FILE_BYTES)
                self.db.execute(
                    "UPDATE v55_files SET data = ?, size = ? WHERE id = ?",
                    (sqlite3.Binary(cipher), len(cipher), file_id))
        else:
            file_id = self.db.execute(
                "INSERT INTO v55_files(owner_id, name, content_type, size,"
                " sha256, visibility, data, encrypted, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)",
                (user.id, name, FILE_TYPES[extension], len(data), digest,
                 visibility, sqlite3.Binary(data), iso(utcnow())))
        self.db.audit("v55.fichier.depose", user.id, user.username,
                      f"{name} ({len(data)} octets, {visibility}"
                      f"{', chiffré' if passphrase else ''})", ip)
        return file_id

    def list_files(self, user, page=1, per_page=PAGE_SIZE_DEFAULT,
                   scope="tous"):
        """Fichiers visibles (miens, partagés ou tous), paginés, avec le quota."""
        page, per_page = _page_params(page, per_page)
        if scope == "miens":
            where, params = "f.owner_id = ?", (user.id,)
        elif scope == "partages":
            where = "f.visibility = 'partagé' AND f.owner_id != ?"
            params = (user.id,)
        else:
            where = "(f.owner_id = ? OR f.visibility = 'partagé')"
            params = (user.id,)
        total = self._count(
            f"SELECT COUNT(*) FROM v55_files f WHERE {where}", params)
        paging = _paginate(total, page, per_page)
        rows = [dict(r) for r in self.db.query(
            "SELECT f.id, f.owner_id, f.name, f.content_type, f.size,"
            " f.sha256, f.visibility, f.downloads, f.encrypted,"
            " f.created_at,"
            " u.display_name AS owner_name"
            " FROM v55_files f JOIN users u ON u.id = f.owner_id"
            f" WHERE {where} ORDER BY f.id DESC LIMIT ? OFFSET ?",
            (*params, paging["per_page"], paging["offset"]))]
        return {"items": rows, **paging, "quota": self.quota_usage(user)}

    def download_file(self, user, file_id, ip="", passphrase=None):
        """Télécharge un fichier visible ; un chiffré exige son propriétaire et
        sa phrase."""
        row = self.db.query_one(
            "SELECT * FROM v55_files WHERE id = ?"
            " AND (owner_id = ? OR visibility = 'partagé')",
            (_bounded_int(file_id, 0, 0, 10 ** 9), user.id))
        if not row:
            raise V55Error("Fichier introuvable ou privé.")
        if row["encrypted"]:
            # Chiffré = propriétaire seul, même si une ligne ancienne
            # ou altérée le dit « partagé ».
            if row["owner_id"] != user.id:
                raise V55Error("Fichier introuvable ou privé.")
            if not passphrase:
                raise V55Error(
                    "Ce fichier est chiffré : fournissez sa phrase "
                    "secrète pour le télécharger.")
            data = self._decrypt_row(row, passphrase)
        else:
            data = bytes(row["data"])
        self.db.execute(
            "UPDATE v55_files SET downloads = downloads + 1 WHERE id = ?",
            (row["id"],))
        self.db.audit("v55.fichier.telecharge", user.id, user.username,
                      f"{row['name']} (#{row['id']}"
                      f"{', chiffré' if row['encrypted'] else ''})", ip)
        return {"name": row["name"], "content_type": row["content_type"],
                "data": data, "sha256": row["sha256"],
                "size": len(data), "encrypted": bool(row["encrypted"])}

    def _owned_file_row(self, user, file_id):
        row = self.db.query_one(
            "SELECT * FROM v55_files WHERE id = ? AND owner_id = ?",
            (_bounded_int(file_id, 0, 0, 10 ** 9), user.id))
        if not row:
            raise V55Error("Fichier introuvable ou ne vous appartenant pas.")
        return row

    def encrypt_existing_file(self, user, file_id, passphrase, ip=""):
        """Migration : chiffre en place un fichier clair privé."""
        with self.db.serialized():
            row = self._owned_file_row(user, file_id)
            if row["encrypted"]:
                raise V55Error("Ce fichier est déjà chiffré.")
            if row["visibility"] == "partagé":
                raise V55Error(
                    "Un fichier partagé ne peut pas être chiffré : "
                    "re-déposez-le en privé avec une phrase secrète.")
            if not passphrase or not isinstance(passphrase, str):
                raise V55Error("Phrase secrète requise.")
            self._validate_passphrase(user, passphrase)
            if self.quota_usage(user)["used_bytes"] + 100 \
                    > QUOTA_BYTES_PER_USER:
                raise V55Error("Quota dépassé : chiffrement refusé.")
            plain = bytes(row["data"])
            cipher = encrypt_bytes(
                plain, passphrase,
                context=self._file_context(user.id, row["id"]),
                max_bytes=MAX_FILE_BYTES)
            self.db.execute(
                "UPDATE v55_files SET data = ?, size = ?, encrypted = 1"
                " WHERE id = ?",
                (sqlite3.Binary(cipher), len(cipher), row["id"]))
            self.db.audit("v55.fichier.chiffre", user.id, user.username,
                          f"{row['name']} (#{row['id']}, migration)", ip)
            return row["id"]

    def rotate_file_passphrase(self, user, file_id, old_passphrase,
                               new_passphrase, ip=""):
        """Rotation : re-chiffre sous une nouvelle phrase (sel et
        nonce frais, ancien MAC vérifié avant toute écriture)."""
        with self.db.serialized():
            row = self._owned_file_row(user, file_id)
            if not row["encrypted"]:
                raise V55Error("Ce fichier n'est pas chiffré.")
            if not new_passphrase or not isinstance(new_passphrase, str):
                raise V55Error("Nouvelle phrase secrète requise.")
            self._validate_passphrase(user, new_passphrase)
            out = io.BytesIO()
            try:
                rotate_stream(
                    io.BytesIO(bytes(row["data"])), out,
                    old_passphrase or "", new_passphrase,
                    context=self._file_context(user.id, row["id"]),
                    max_bytes=MAX_FILE_BYTES)
            except FileCryptoError:
                raise V55Error(
                    "Fichier chiffré illisible ou clé incorrecte."
                ) from None
            cipher = out.getvalue()
            self.db.execute(
                "UPDATE v55_files SET data = ?, size = ? WHERE id = ?",
                (sqlite3.Binary(cipher), len(cipher), row["id"]))
            self.db.audit("v55.fichier.rotation", user.id, user.username,
                          f"{row['name']} (#{row['id']})", ip)
            return row["id"]

    def delete_file(self, user, file_id, ip=""):
        """Supprime un fichier du compte ; journalisé."""
        row = self.db.query_one(
            "SELECT id, name FROM v55_files WHERE id = ? AND owner_id = ?",
            (_bounded_int(file_id, 0, 0, 10 ** 9), user.id))
        if not row:
            raise V55Error("Fichier introuvable ou ne vous appartenant pas.")
        self.db.execute("DELETE FROM v55_files WHERE id = ?", (row["id"],))
        self.db.audit("v55.fichier.supprime", user.id, user.username,
                      row["name"], ip)

    # -------------------------------------------------------- documents riches
    def create_rich_document(self, user, title, body_md="",
                             visibility="privé", ip=""):
        """Crée un document riche Markdown et sa première version."""
        title = _clean(title, MAX_DOC_TITLE)
        if not title:
            raise V55Error("Le titre du document est obligatoire.")
        if visibility not in VISIBILITIES:
            raise V55Error("Visibilité inconnue (privé ou partagé).")
        body_md = str(body_md or "")[:MAX_DOC_BODY]
        if self._count(
                "SELECT COUNT(*) FROM v55_rich_documents WHERE owner_id = ?",
                (user.id,)) >= MAX_DOCS_PER_USER:
            raise V55Error("Nombre maximal de documents atteint.")
        now = iso(utcnow())
        doc_id = self.db.execute(
            "INSERT INTO v55_rich_documents(owner_id, title, body_md,"
            " visibility, version, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 1, ?, ?)",
            (user.id, title, body_md, visibility, now, now))
        self.db.execute(
            "INSERT INTO v55_rich_document_versions(document_id, version,"
            " title, body_md, created_at, created_by) VALUES (?, 1, ?, ?, ?, ?)",
            (doc_id, title, body_md, now, user.username))
        self.db.audit("v55.document.cree", user.id, user.username, title, ip)
        return doc_id

    def list_rich_documents(self, user, page=1, per_page=PAGE_SIZE_DEFAULT):
        """Documents riches visibles, récemment modifiés d'abord, paginés."""
        page, per_page = _page_params(page, per_page)
        where = "(d.owner_id = ? OR d.visibility = 'partagé')"
        total = self._count(
            f"SELECT COUNT(*) FROM v55_rich_documents d WHERE {where}",
            (user.id,))
        paging = _paginate(total, page, per_page)
        rows = [dict(r) for r in self.db.query(
            "SELECT d.id, d.owner_id, d.title, d.visibility, d.version,"
            " d.created_at, d.updated_at, u.display_name AS owner_name,"
            " length(d.body_md) AS body_chars"
            " FROM v55_rich_documents d JOIN users u ON u.id = d.owner_id"
            f" WHERE {where} ORDER BY d.updated_at DESC, d.id DESC"
            " LIMIT ? OFFSET ?",
            (user.id, paging["per_page"], paging["offset"]))]
        return {"items": rows, **paging}

    def get_rich_document(self, user, document_id):
        """Lit un document visible et rend son Markdown en HTML sûr."""
        row = self.db.query_one(
            "SELECT d.*, u.display_name AS owner_name"
            " FROM v55_rich_documents d JOIN users u ON u.id = d.owner_id"
            " WHERE d.id = ? AND (d.owner_id = ? OR d.visibility = 'partagé')",
            (_bounded_int(document_id, 0, 0, 10 ** 9), user.id))
        if not row:
            raise V55Error("Document introuvable ou privé.")
        document = dict(row)
        document["html"] = render_markdown_safe(document["body_md"])
        document["is_owner"] = document["owner_id"] == user.id
        return document

    def _owned_document(self, user, document_id):
        row = self.db.query_one(
            "SELECT * FROM v55_rich_documents WHERE id = ? AND owner_id = ?",
            (_bounded_int(document_id, 0, 0, 10 ** 9), user.id))
        if not row:
            raise V55Error("Document introuvable ou ne vous appartenant pas.")
        return dict(row)

    def update_rich_document(self, user, document_id, title, body_md,
                             visibility=None, ip=""):
        """Modifie un document du compte, version incrémentée atomiquement,
        historique borné."""
        document = self._owned_document(user, document_id)
        title = _clean(title, MAX_DOC_TITLE)
        if not title:
            raise V55Error("Le titre du document est obligatoire.")
        visibility = visibility or document["visibility"]
        if visibility not in VISIBILITIES:
            raise V55Error("Visibilité inconnue (privé ou partagé).")
        body_md = str(body_md or "")[:MAX_DOC_BODY]
        now = iso(utcnow())
        # V6 : version incrémentée atomiquement (UPDATE conditionnel sur
        # l'ancienne version) et historique borné aux 50 dernières.
        with self.db.serialized():
            current = self._owned_document(user, document["id"])
            new_version = current["version"] + 1
            changed = self.db.execute_rowcount(
                "UPDATE v55_rich_documents SET title = ?, body_md = ?,"
                " visibility = ?, version = ?, updated_at = ?"
                " WHERE id = ? AND version = ?",
                (title, body_md, visibility, new_version, now,
                 document["id"], current["version"]))
            if changed != 1:
                raise V55Error("Document modifié entre-temps : rechargez.")
            self.db.execute(
                "INSERT INTO v55_rich_document_versions(document_id,"
                " version, title, body_md, created_at, created_by)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (document["id"], new_version, title, body_md, now,
                 user.username))
            self.db.execute(
                "DELETE FROM v55_rich_document_versions"
                " WHERE document_id = ? AND version <= ?",
                (document["id"], new_version - MAX_DOC_VERSIONS))
        self.db.audit("v55.document.maj", user.id, user.username,
                      f"{title} (v{new_version})", ip)
        return new_version

    def list_document_versions(self, user, document_id):
        """Versions conservées d'un document visible, récentes d'abord."""
        document = self.get_rich_document(user, document_id)
        return [dict(r) for r in self.db.query(
            "SELECT id, version, title, created_at, created_by,"
            " length(body_md) AS body_chars"
            " FROM v55_rich_document_versions WHERE document_id = ?"
            " ORDER BY version DESC LIMIT 100", (document["id"],))]

    def restore_document_version(self, user, document_id, version, ip=""):
        """Restaure une ancienne version comme nouvelle version (rien n'est
        perdu)."""
        document = self._owned_document(user, document_id)
        row = self.db.query_one(
            "SELECT * FROM v55_rich_document_versions"
            " WHERE document_id = ? AND version = ?",
            (document["id"], _bounded_int(version, 0, 0, 10 ** 9)))
        if not row:
            raise V55Error("Version introuvable.")
        return self.update_rich_document(
            user, document["id"], row["title"], row["body_md"],
            document["visibility"], ip)

    def delete_rich_document(self, user, document_id, ip=""):
        """Supprime un document du compte et ses versions."""
        document = self._owned_document(user, document_id)
        self.db.execute("DELETE FROM v55_rich_documents WHERE id = ?",
                        (document["id"],))
        self.db.audit("v55.document.supprime", user.id, user.username,
                      document["title"], ip)

    # ---------------------------------------------- disposition et thème perso
    @staticmethod
    def default_layout():
        """Disposition par défaut du tableau de bord : tous les widgets
        visibles."""
        return [{"id": widget_id, "label": label, "visible": True}
                for widget_id, label in WIDGETS.items()]

    @classmethod
    def validate_layout(cls, items):
        """Valide une disposition : widgets connus, sans doublon, absents
        ajoutés masqués."""
        if not isinstance(items, list) or not items:
            raise V55Error("Disposition invalide : liste de widgets attendue.")
        seen, layout = set(), []
        for item in items[:len(WIDGETS)]:
            if not isinstance(item, dict):
                raise V55Error("Disposition invalide : widget mal formé.")
            widget_id = _clean(item.get("id"), 40)
            if widget_id not in WIDGETS:
                raise V55Error(f"Widget inconnu : {widget_id or '(vide)'}.")
            if widget_id in seen:
                raise V55Error(f"Widget en double : {widget_id}.")
            seen.add(widget_id)
            layout.append({"id": widget_id, "label": WIDGETS[widget_id],
                           "visible": bool(item.get("visible", True))})
        for widget_id, label in WIDGETS.items():
            if widget_id not in seen:  # nouveau widget : ajouté masqué
                layout.append({"id": widget_id, "label": label,
                               "visible": False})
        return layout

    def get_layout(self, user):
        """Disposition du compte, ou celle par défaut si absente ou corrompue."""
        row = self.db.query_one(
            "SELECT layout_json FROM v55_dashboard_layouts WHERE user_id = ?",
            (user.id,))
        if not row:
            return self.default_layout()
        try:
            return self.validate_layout(json.loads(row["layout_json"]))
        except (ValueError, V55Error):
            return self.default_layout()

    def save_layout(self, user, items, ip=""):
        """Enregistre la disposition validée du compte ; journalisé."""
        layout = self.validate_layout(items)
        self.db.execute(
            "INSERT INTO v55_dashboard_layouts(user_id, layout_json, updated_at)"
            " VALUES (?, ?, ?)"
            " ON CONFLICT(user_id) DO UPDATE SET layout_json = excluded.layout_json,"
            " updated_at = excluded.updated_at",
            (user.id, json.dumps(layout, ensure_ascii=False), iso(utcnow())))
        self.db.audit("v55.disposition.maj", user.id, user.username,
                      f"{sum(1 for w in layout if w['visible'])} widget(s)"
                      " visible(s)", ip)
        return layout

    @staticmethod
    def parse_layout_form(form):
        """Formulaire : champs order_<widget> (position) et
        visible_<widget> (case cochée). Retourne la liste validée."""
        items = []
        for widget_id in WIDGETS:
            position = _bounded_int(form.get(f"order_{widget_id}"), 99, 1, 99)
            items.append((position, widget_id,
                          form.get(f"visible_{widget_id}") in ("1", "on", "true")))
        items.sort(key=lambda entry: (entry[0], entry[1]))
        return [{"id": widget_id, "visible": visible}
                for _, widget_id, visible in items]

    def get_theme(self, user):
        """Thème du compte ; thème stocké corrompu = repli sur le thème par
        défaut."""
        row = self.db.query_one(
            "SELECT * FROM v55_user_themes WHERE user_id = ?", (user.id,))
        if not row:
            return {**DEFAULT_THEME, "custom": False,
                    "contrast": contrast_ratio(DEFAULT_THEME["text_color"],
                                               DEFAULT_THEME["background"])}
        theme = {"name": row["name"], "background": row["background"],
                 "surface": row["surface"], "text_color": row["text_color"],
                 "accent": row["accent"], "custom": True}
        try:
            theme["contrast"] = contrast_ratio(theme["text_color"],
                                               theme["background"])
            for key in ("background", "surface", "accent"):
                validate_hex_color(theme[key])
        except V55Error:
            # Couleur stockée illisible : thème par défaut, la page
            # ne doit pas casser pour une ligne corrompue.
            return {**DEFAULT_THEME, "custom": False,
                    "contrast": contrast_ratio(
                        DEFAULT_THEME["text_color"],
                        DEFAULT_THEME["background"])}
        return theme

    def save_theme(self, user, name, background, surface, text_color,
                   accent, ip=""):
        """Enregistre un thème personnalisé si le contraste texte/fond atteint
        4,5 (WCAG AA)."""
        theme = {
            "name": _clean(name, 80) or "Personnalisé",
            "background": validate_hex_color(background, "Fond"),
            "surface": validate_hex_color(surface, "Surface"),
            "text_color": validate_hex_color(text_color, "Texte"),
            "accent": validate_hex_color(accent, "Accent"),
        }
        ratio = contrast_ratio(theme["text_color"], theme["background"])
        if ratio < 4.5:
            raise V55Error(
                f"Contraste texte/fond insuffisant : {ratio} "
                "(minimum 4,5 pour rester lisible). "
                "Choisissez un texte plus clair ou un fond plus sombre.")
        self.db.execute(
            "INSERT INTO v55_user_themes(user_id, name, background, surface,"
            " text_color, accent, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(user_id) DO UPDATE SET name = excluded.name,"
            " background = excluded.background, surface = excluded.surface,"
            " text_color = excluded.text_color, accent = excluded.accent,"
            " updated_at = excluded.updated_at",
            (user.id, theme["name"], theme["background"], theme["surface"],
             theme["text_color"], theme["accent"], iso(utcnow())))
        self.db.audit("v55.theme.maj", user.id, user.username,
                      f"{theme['name']} (contraste {ratio})", ip)
        return {**theme, "custom": True, "contrast": ratio}

    def reset_theme(self, user, ip=""):
        """Retire le thème personnalisé du compte ; journalisé."""
        self.db.execute("DELETE FROM v55_user_themes WHERE user_id = ?",
                        (user.id,))
        self.db.audit("v55.theme.reinitialise", user.id, user.username,
                      "", ip)

    @staticmethod
    def theme_css(theme):
        """Variables CSS du thème : seules des couleurs #rrggbb validées
        peuvent y entrer (aucune injection CSS possible)."""
        return ("--v55-bg:{background};--v55-background:{background};"
                "--v55-surface:{surface};"
                "--v55-text:{text_color};--v55-accent:{accent}").format(
            background=validate_hex_color(theme["background"]),
            surface=validate_hex_color(theme["surface"]),
            text_color=validate_hex_color(theme["text_color"]),
            accent=validate_hex_color(theme["accent"]))

    def theme_css_global(self, user):
        """Variables CSS globales du layout pour ce compte.

        "" si l'utilisateur est absent, sans thème personnalisé, ou si
        le thème stocké est corrompu (le layout ne casse jamais) ;
        sinon les variables views.py validées (voir la fonction module
        ``theme_css_global``). C'est le point d'appel du coordinateur
        dans web.py : ``app.v55.theme_css_global(user)``."""
        if user is None:
            return ""
        try:
            theme = self.get_theme(user)
        except Exception:
            return ""
        return theme_css_global(theme)

    def reorder_layout(self, user, ordered_ids, ip=""):
        """Réordonne les widgets (glisser-déposer / boutons monter-
        descendre) en préservant la visibilité actuelle.

        ``ordered_ids`` : liste d'identifiants connus, sans doublon.
        Les widgets absents de la liste sont conservés à la suite, dans
        leur ordre actuel et avec leur visibilité : un réordonnancement
        partiel ne perd ni ne masque jamais un widget."""
        if not isinstance(ordered_ids, (list, tuple)) or not ordered_ids:
            raise V55Error("Ordre invalide : liste de widgets attendue.")
        current = self.get_layout(user)
        visibility = {w["id"]: w["visible"] for w in current}
        seen, items = set(), []
        for raw in list(ordered_ids)[:len(WIDGETS)]:
            widget_id = _clean(raw, 40)
            if widget_id not in WIDGETS:
                raise V55Error(f"Widget inconnu : {widget_id or '(vide)'}.")
            if widget_id in seen:
                raise V55Error(f"Widget en double : {widget_id}.")
            seen.add(widget_id)
            items.append({"id": widget_id,
                          "visible": visibility.get(widget_id, True)})
        for widget in current:
            if widget["id"] not in seen:
                items.append({"id": widget["id"],
                              "visible": widget["visible"]})
        return self.save_layout(user, items, ip)

    # ------------------------------------------------- automatisations visuelles
    @staticmethod
    def validate_rule(conditions, actions, logic="all"):
        """Valide la structure d'une règle. Aucun code libre, aucun eval :
        champs, opérateurs et actions sont des listes fermées."""
        if logic not in ("all", "any"):
            raise V55Error("Logique inconnue (all = toutes, any = au moins une).")
        if not isinstance(conditions, list) or not 1 <= len(conditions) <= 5:
            raise V55Error("Une règle exige 1 à 5 conditions.")
        clean_conditions = []
        for condition in conditions:
            if not isinstance(condition, dict):
                raise V55Error("Condition mal formée.")
            field = _clean(condition.get("field"), 40)
            op = _clean(condition.get("op"), 2)
            if field not in RULE_FIELDS:
                raise V55Error(f"Champ de condition inconnu : {field}.")
            if op not in RULE_OPS:
                raise V55Error(f"Opérateur inconnu : {op}.")
            raw_value = condition.get("value")
            # bool est un int en Python et 1.9 se tronquerait en 1 :
            # les deux sont refusés, seul un vrai entier passe.
            if isinstance(raw_value, bool) or \
                    isinstance(raw_value, float):
                raise V55Error("Valeur de condition : nombre entier attendu.")
            try:
                value = int(raw_value)
            except (TypeError, ValueError, OverflowError):
                raise V55Error("Valeur de condition : nombre entier attendu.")
            if not -1000000 <= value <= 1000000:
                raise V55Error("Valeur de condition hors bornes.")
            if field == "heure" and not 0 <= value <= 23:
                raise V55Error("Heure de condition : 0 à 23.")
            clean_conditions.append({"field": field, "op": op, "value": value})
        if not isinstance(actions, list) or not 1 <= len(actions) <= 3:
            raise V55Error("Une règle exige 1 à 3 actions.")
        clean_actions = []
        for action in actions:
            if not isinstance(action, dict):
                raise V55Error("Action mal formée.")
            kind = _clean(action.get("kind"), 20)
            if kind not in RULE_ACTIONS:
                raise V55Error(f"Action inconnue : {kind}.")
            text = _clean(action.get("text"), 300)
            clean_actions.append({"kind": kind, "text": text})
        return {"logic": logic, "conditions": clean_conditions}, clean_actions

    @staticmethod
    def evaluate_conditions(spec, metrics):
        """Évaluation pure et sûre (comparaisons entières uniquement)."""
        if not isinstance(spec, dict) or \
                not isinstance(spec.get("conditions"), list):
            raise V55Error("Règle illisible : conditions mal formées.")
        results = []
        for condition in spec["conditions"]:
            if not isinstance(condition, dict) or \
                    condition.get("field") not in RULE_FIELDS or \
                    condition.get("op") not in RULE_OPS:
                raise V55Error("Règle illisible : condition mal formée.")
            try:
                actual = int(metrics.get(condition["field"], 0))
                value = int(condition["value"])
            except (TypeError, ValueError, OverflowError):
                raise V55Error("Règle illisible : valeur non entière.")
            op = condition["op"]
            results.append({
                ">": actual > value, ">=": actual >= value,
                "<": actual < value, "<=": actual <= value,
                "==": actual == value, "!=": actual != value,
            }[op])
        return all(results) if spec.get("logic") == "all" \
            else any(results)

    def rule_metrics(self, user):
        """Mesures réelles évaluées par les règles visuelles (tâches, messages,
        heure…)."""
        today = datetime.now(timezone.utc).date().isoformat()
        return {
            "taches_ouvertes": self._count(
                "SELECT COUNT(*) FROM tasks WHERE status != 'Terminée'"),
            "taches_echues": self._count(
                "SELECT COUNT(*) FROM tasks WHERE due_at IS NOT NULL"
                " AND due_at != '' AND substr(due_at,1,10) < ?"
                " AND status != 'Terminée'", (today,)),
            "messages_non_lus": self.unread_count(user),
            "fichiers_total": self._count(
                "SELECT COUNT(*) FROM v55_files WHERE owner_id = ?",
                (user.id,)),
            "documents_total": self._count(
                "SELECT COUNT(*) FROM v55_rich_documents WHERE owner_id = ?",
                (user.id,)),
            "objectifs_en_cours": self._count(
                "SELECT COUNT(*) FROM goals WHERE status = 'EN COURS'"),
            "maintenances_en_retard": self._count(
                "SELECT COUNT(*) FROM equipment WHERE next_service != ''"
                " AND next_service < ?", (today,)),
            "missions_en_file": self._count(
                "SELECT COUNT(*) FROM v55_guardian_queue"
                " WHERE status IN ('En file','Prête')"),
            "heure": datetime.now(timezone.utc).hour,
        }

    def create_visual_rule(self, user, name, conditions, actions,
                           logic="all", ip=""):
        """Crée une règle visuelle validée (conditions et actions en listes
        fermées)."""
        name = _clean(name, 200)
        if not name:
            raise V55Error("Le nom de la règle est obligatoire.")
        spec, clean_actions = self.validate_rule(conditions, actions, logic)
        if self._count(
                "SELECT COUNT(*) FROM v55_visual_rules WHERE owner_id = ?",
                (user.id,)) >= MAX_RULES_PER_USER:
            raise V55Error("Nombre maximal de règles atteint (100).")
        rule_id = self.db.execute(
            "INSERT INTO v55_visual_rules(owner_id, name, conditions_json,"
            " actions_json, enabled, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (user.id, name, json.dumps(spec, ensure_ascii=False),
             json.dumps(clean_actions, ensure_ascii=False), iso(utcnow())))
        self.db.audit("v55.regle.creee", user.id, user.username, name, ip)
        return rule_id

    def _rule_dict(self, row):
        rule = dict(row)
        try:
            spec = json.loads(rule["conditions_json"])
            actions = json.loads(rule["actions_json"])
            # Revalidation complète : un JSON valide mais mal
            # structuré (édition manuelle, ancienne version) ne doit
            # ni planter l'exécution ni déclencher d'action inconnue.
            rule["spec"], rule["actions"] = self.validate_rule(
                spec.get("conditions") if isinstance(spec, dict) else None,
                actions,
                spec.get("logic", "all") if isinstance(spec, dict)
                else "all")
        except (ValueError, V55Error):
            rule["spec"] = {"logic": "all", "conditions": []}
            rule["actions"] = []
        return rule

    def list_visual_rules(self, user):
        """Règles visuelles du compte, relues et revalidées depuis la base."""
        return [self._rule_dict(r) for r in self.db.query(
            "SELECT * FROM v55_visual_rules WHERE owner_id = ?"
            " ORDER BY id DESC LIMIT 100", (user.id,))]

    def _owned_rule(self, user, rule_id):
        row = self.db.query_one(
            "SELECT * FROM v55_visual_rules WHERE id = ? AND owner_id = ?",
            (_bounded_int(rule_id, 0, 0, 10 ** 9), user.id))
        if not row:
            raise V55Error("Règle introuvable ou ne vous appartenant pas.")
        return self._rule_dict(row)

    def toggle_visual_rule(self, user, rule_id, ip=""):
        """Active ou désactive une règle du compte ; renvoie le nouvel état."""
        rule = self._owned_rule(user, rule_id)
        self.db.execute(
            "UPDATE v55_visual_rules SET enabled = ? WHERE id = ?",
            (0 if rule["enabled"] else 1, rule["id"]))
        self.db.audit("v55.regle.bascule", user.id, user.username,
                      rule["name"], ip)
        return not rule["enabled"]

    def delete_visual_rule(self, user, rule_id, ip=""):
        """Supprime une règle du compte ; journalisé."""
        rule = self._owned_rule(user, rule_id)
        self.db.execute("DELETE FROM v55_visual_rules WHERE id = ?",
                        (rule["id"],))
        self.db.audit("v55.regle.supprimee", user.id, user.username,
                      rule["name"], ip)

    def _apply_rule_action(self, user, action, rule_name):
        """Applique une action de règle (notification, tâche, note, journal)."""
        text = action["text"] or f"Règle « {rule_name} » déclenchée."
        now = iso(utcnow())
        try:
            if action["kind"] == "notification":
                self.db.execute(
                    "INSERT INTO notifications(user_id, title, body, created_at)"
                    " VALUES (?, 'Automatisation visuelle', ?, ?)",
                    (user.id, text, now))
            elif action["kind"] == "tache":
                self.db.execute(
                    "INSERT INTO tasks(title, category, priority, status,"
                    " notes, created_at, created_by, updated_at)"
                    " VALUES (?, 'Empire', 'Normale', 'À faire', ?, ?, ?, ?)",
                    (text[:200], f"Règle visuelle : {rule_name}", now,
                     user.username, now))
            elif action["kind"] == "note":
                self.db.execute(
                    "INSERT INTO notes(title, body, category, created_at,"
                    " created_by, updated_at) VALUES (?, ?, 'Automatisation',"
                    " ?, ?, ?)",
                    (text[:200], f"Règle visuelle : {rule_name}", now,
                     user.username, now))
            else:
                self.db.execute(
                    "INSERT INTO quality_log(created_at, kind, summary,"
                    " details) VALUES (?, 'regle-visuelle', ?, ?)",
                    (now, text[:500], rule_name))
        except sqlite3.Error:
            raise V55Error(
                f"Action {action['kind']} impossible pour le moment.")

    def run_visual_rules(self, user, ip=""):
        """Exécute vos règles actives. Anti-doublon : un même
        déclenchement (règle + jour + valeurs mesurées) ne produit ses
        actions qu'une fois."""
        metrics = self.rule_metrics(user)
        today = datetime.now(timezone.utc).date().isoformat()
        produced = []
        for rule in self.list_visual_rules(user):
            if not rule["enabled"]:
                continue
            self.db.execute(
                "UPDATE v55_visual_rules SET last_run = ?,"
                " run_count = run_count + 1 WHERE id = ?",
                (iso(utcnow()), rule["id"]))
            spec = rule["spec"]
            if not spec["conditions"] or not self.evaluate_conditions(
                    spec, metrics):
                continue
            relevant = {c["field"]: metrics.get(c["field"], 0)
                        for c in spec["conditions"]}
            marker = hashlib.sha256(json.dumps(
                [rule["id"], today, relevant], sort_keys=True).encode()
            ).hexdigest()
            summary = "; ".join(
                f"{RULE_FIELDS[c['field']]} = {relevant[c['field']]}"
                f" {c['op']} {c['value']}" for c in spec["conditions"])
            # V6 : marqueur réservé AVANT les actions, le tout sérialisé —
            # ni doublon parallèle, ni actions rejouées après un échec
            # partiel (le marqueur UNIQUE tranche).
            with self.db.serialized():
                if self.db.query_one(
                        "SELECT id FROM v55_visual_rule_runs"
                        " WHERE marker = ?", (marker,)):
                    continue
                try:
                    self.db.execute(
                        "INSERT INTO v55_visual_rule_runs(rule_id, marker,"
                        " summary, created_at) VALUES (?, ?, ?, ?)",
                        (rule["id"], marker, summary[:500], iso(utcnow())))
                except sqlite3.IntegrityError:
                    continue
                for action in rule["actions"]:
                    self._apply_rule_action(user, action, rule["name"])
            produced.append(f"{rule['name']} : {summary}")
        if produced:
            self.db.audit("v55.regles.executees", user.id, user.username,
                          f"{len(produced)} déclenchement(s)", ip)
        return produced

    # ------------------------------------------------ rapports et graphiques
    def activity_by_day(self, days=14, user=None):
        """Événements d'audit par jour ; sans audit.view, seuls les siens
        comptent."""
        days = _bounded_int(days, 14, 1, 90)
        # V6 : sans audit.view, seuls vos propres événements comptent.
        scope, params = "", (f"-{days - 1} days",)
        if user is not None and not user.can("audit.view"):
            scope, params = " AND actor_id = ?", (f"-{days - 1} days",
                                                  user.id)
        rows = self.db.query(
            "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS n"
            f" FROM audit_log WHERE created_at >= date('now', ?){scope}"
            " GROUP BY day ORDER BY day", params)
        return [(row["day"][5:], row["n"]) for row in rows]

    def chart_series(self, user):
        """Séries des graphiques du centre : activité par jour et compteurs par
        module."""
        summary = self.hub_summary(user)
        return {
            "activite": self.activity_by_day(14, user=user),
            "modules": [
                ("Messages non lus", summary["unread"]),
                ("Fichiers", summary["files"]),
                ("Documents", summary["documents"]),
                ("Règles actives", summary["rules_active"]),
                ("Missions en file", summary["queue_pending"]),
                ("Favoris aide", summary["favorites"]),
            ],
        }

    def report_sections(self, user):
        """Sections du rapport V5.5 ; audit global réservé au droit audit.view."""
        summary = self.hub_summary(user)
        quota = self.quota_usage(user)
        # V6 : l'audit global est réservé à audit.view (fuite corrigée :
        # tout AGENT lisait les 30 derniers événements de l'Empire dans
        # son rapport). Sans ce droit : vos événements uniquement.
        if user.can("audit.view"):
            recent = [dict(r) for r in self.db.query(
                "SELECT created_at, actor_username, event, details"
                " FROM audit_log ORDER BY id DESC LIMIT 30")]
        else:
            recent = [dict(r) for r in self.db.query(
                "SELECT created_at, actor_username, event, details"
                " FROM audit_log WHERE actor_id = ?"
                " ORDER BY id DESC LIMIT 30", (user.id,))]
        return [
            ("État de vos modules V5.5", [
                f"Messages non lus : {summary['unread']}",
                f"Fichiers déposés : {summary['files']} "
                f"({quota['used_bytes']} / {quota['quota_bytes']} octets)",
                f"Documents riches : {summary['documents']}",
                f"Règles visuelles actives : {summary['rules_active']}",
                f"Missions Gardiens en file : {summary['queue_pending']}",
            ]),
            ("Compteurs réels de la base", [
                "Décisions au registre : "
                f"{self._count('SELECT COUNT(*) FROM decisions')}",
                f"Archives : {self._count('SELECT COUNT(*) FROM documents')}",
                "Tâches ouvertes : " + str(self._count(
                    "SELECT COUNT(*) FROM tasks WHERE status != ?",
                    ("Terminée",))),
                f"Objectifs : {self._count('SELECT COUNT(*) FROM goals')}",
                "Équipements de maintenance : "
                f"{self._count('SELECT COUNT(*) FROM equipment')}",
                "Événements d'audit au total : "
                f"{self._count('SELECT COUNT(*) FROM audit_log')}",
            ]),
            ("Activité récente (30 derniers événements)", [
                f"{row['created_at'][:19]} — {row['actor_username'] or 'système'}"
                f" — {row['event']} — {row['details'][:120]}"
                for row in recent] or ["Aucun événement pour le moment."]),
        ]

    def report_pdf(self, user, ip=""):
        """Génère le rapport impérial V5.5 en PDF et journalise sa taille."""
        data = generate_pdf("Rapport impérial V5.5",
                            self.report_sections(user))
        self.db.audit("v55.rapport.pdf", user.id, user.username,
                      f"{len(data)} octets", ip)
        return data

    # ------------------------------------------------------ import / export
    def _export_items(self, user, module, include_data=False):
        if module == "documents":
            return [dict(r) for r in self.db.query(
                "SELECT title, body_md, visibility, version, created_at,"
                " updated_at FROM v55_rich_documents WHERE owner_id = ?"
                " ORDER BY id LIMIT ?", (user.id, MAX_IMPORT_ITEMS))]
        if module == "regles":
            return [{"name": rule["name"], "logic": rule["spec"]["logic"],
                     "conditions": rule["spec"]["conditions"],
                     "actions": rule["actions"],
                     "enabled": bool(rule["enabled"])}
                    for rule in self.list_visual_rules(user)]
        if module == "fichiers":
            items = []
            for row in self.db.query(
                    "SELECT name, content_type, size, sha256, visibility,"
                    " created_at, data, encrypted FROM v55_files"
                    " WHERE owner_id = ?"
                    " ORDER BY id LIMIT ?", (user.id, MAX_IMPORT_ITEMS)):
                item = {key: row[key] for key in
                        ("name", "content_type", "size", "sha256",
                         "visibility", "created_at")}
                item["encrypted"] = bool(row["encrypted"])
                # Un chiffré n'est jamais exporté en données : sans la
                # phrase il serait inutilisable, et l'export ne doit
                # pas devenir un canal de contournement. Téléchargez
                # déchiffré puis re-déposez si besoin.
                if include_data and not row["encrypted"]:
                    item["data_b64"] = base64.b64encode(
                        bytes(row["data"])).decode("ascii")
                items.append(item)
            return items
        if module == "messages":
            return [dict(r) for r in self.db.query(
                "SELECT m.subject, m.body, m.created_at, m.read_at,"
                " s.username AS sender, r.username AS recipient"
                " FROM v55_messages m JOIN users s ON s.id = m.sender_id"
                " JOIN users r ON r.id = m.recipient_id"
                " WHERE (m.sender_id = ? AND m.sender_deleted = 0)"
                " OR (m.recipient_id = ? AND m.recipient_deleted = 0)"
                " ORDER BY m.id LIMIT ?", (user.id, user.id, MAX_IMPORT_ITEMS))]
        if module == "favoris":
            return [{"topic_id": row["topic_id"]} for row in self.db.query(
                "SELECT topic_id FROM v55_help_state WHERE user_id = ?"
                " AND favorite = 1 ORDER BY topic_id", (user.id,))]
        raise V55Error(f"Module non exportable en liste : {module}.")

    def export_json(self, user, module, include_data=False, ip=""):
        """Exporte un module du compte en JSON au format imperium-v55/1."""
        if module not in EXPORT_MODULES:
            raise V55Error("Module d'export inconnu.")
        payload = {"format": "imperium-v55/1", "module": module,
                   "exported_at": iso(utcnow()),
                   "exported_by": user.username}
        if module == "disposition":
            payload["data"] = self.get_layout(user)
        elif module == "theme":
            theme = self.get_theme(user)
            payload["data"] = {key: theme[key] for key in
                               ("name", "background", "surface",
                                "text_color", "accent")}
        else:
            payload["items"] = self._export_items(user, module, include_data)
        self.db.audit("v55.transfert.export", user.id, user.username,
                      f"{module} (json)", ip)
        return json.dumps(payload, ensure_ascii=False, indent=2)

    @staticmethod
    def _csv_cell(value):
        # Délégation à hardening60 : la copie locale laissait passer
        # «   =formule » (les tableurs ignorent les espaces de tête).
        return csv_cell_safe(value)

    def export_csv(self, user, module, ip=""):
        """Exporte un module du compte en CSV, cellules anti-formule."""
        if module not in EXPORT_MODULES:
            raise V55Error("Module d'export inconnu.")
        if module in ("disposition", "theme"):
            data = (self.get_layout(user) if module == "disposition"
                    else [self.get_theme(user)])
            items = data if isinstance(data, list) else [data]
        else:
            items = self._export_items(user, module)
        buffer = io.StringIO()
        if items:
            columns = [key for key in items[0] if key != "data_b64"]
            writer = csv.writer(buffer, delimiter=";")
            writer.writerow(columns)
            for item in items:
                writer.writerow([
                    self._csv_cell(
                        json.dumps(item.get(col), ensure_ascii=False)
                        if isinstance(item.get(col), (list, dict))
                        else item.get(col))
                    for col in columns])
        else:
            buffer.write("aucun_element\n")
        self.db.audit("v55.transfert.export", user.id, user.username,
                      f"{module} (csv)", ip)
        return buffer.getvalue()

    def import_json(self, user, module, payload, ip=""):
        """Importe un export imperium-v55/1 du même module ; éléments fautifs
        comptés, pas bloquants."""
        if module not in EXPORT_MODULES:
            raise V55Error("Module d'import inconnu.")
        if not isinstance(payload, str) or len(payload) > MAX_IMPORT_CHARS:
            raise V55Error("Charge d'import trop volumineuse (2 Mio max).")
        try:
            parsed = loads_json_bounded(payload,
                                        max_chars=MAX_IMPORT_CHARS)
        except (ValueError, Hardening60Error):
            raise V55Error("JSON invalide ou trop imbriqué.")
        if not isinstance(parsed, dict) \
                or parsed.get("format") != "imperium-v55/1":
            raise V55Error("Format attendu : imperium-v55/1 "
                           "(export V5.5).")
        if parsed.get("module") != module:
            raise V55Error("Le module du fichier ne correspond pas "
                           "au module choisi.")
        imported = ignored = 0
        if module == "disposition":
            self.save_layout(user, parsed.get("data"), ip)
            imported = 1
        elif module == "theme":
            data = parsed.get("data") or {}
            self.save_theme(user, data.get("name"), data.get("background"),
                            data.get("surface"), data.get("text_color"),
                            data.get("accent"), ip)
            imported = 1
        else:
            items = parsed.get("items")
            if not isinstance(items, list) or len(items) > MAX_IMPORT_ITEMS:
                raise V55Error("Liste d'éléments invalide "
                               f"(max {MAX_IMPORT_ITEMS}).")
            for item in items:
                try:
                    self._import_item(user, module, item, ip)
                    imported += 1
                except (V55Error, TypeError, ValueError, KeyError):
                    ignored += 1
        self.db.audit("v55.transfert.import", user.id, user.username,
                      f"{module} : {imported} importé(s), {ignored} ignoré(s)",
                      ip)
        return {"imported": imported, "ignored": ignored}

    def _import_item(self, user, module, item, ip):
        """Importe un élément selon son module ; lève V55Error s'il doit être
        ignoré."""
        if not isinstance(item, dict):
            raise V55Error("Élément mal formé.")
        if module == "documents":
            self.create_rich_document(
                user, item.get("title"), item.get("body_md", ""),
                item.get("visibility", "privé"), ip)
        elif module == "regles":
            rule_id = self.create_visual_rule(
                user, item.get("name"), item.get("conditions"),
                item.get("actions"), item.get("logic", "all"), ip)
            if item.get("enabled") is False:
                self.toggle_visual_rule(user, rule_id, ip)
        elif module == "fichiers":
            if item.get("encrypted"):
                raise V55Error(
                    "Fichier chiffré non importable : déposez-le "
                    "depuis la page Fichiers avec sa phrase secrète.")
            encoded = item.get("data_b64")
            if not encoded:
                raise V55Error("Fichier sans contenu (data_b64 absent).")
            try:
                data = base64.b64decode(encoded, validate=True)
            except ValueError:
                raise V55Error("Contenu base64 invalide.")
            self.upload_file(user, item.get("name"), data,
                             item.get("visibility", "privé"), ip)
        elif module == "favoris":
            topic_id = _clean(item.get("topic_id"), 60)
            if topic_id not in HELP_BY_ID:
                raise V55Error("Sujet d'aide inconnu.")
            self.set_help_favorite(user, topic_id, True)
        else:
            raise V55Error(f"Import non pris en charge pour {module} "
                           "(export de consultation uniquement).")

    def import_csv_documents(self, user, payload, ip=""):
        """Importe des documents riches depuis un CSV title;body_md;visibility,
        lecture bornée."""
        if not isinstance(payload, str) or len(payload) > MAX_IMPORT_CHARS:
            raise V55Error("Charge d'import trop volumineuse (2 Mio max).")
        if "\x00" in payload:
            raise V55Error("CSV illisible (octet NUL interdit) : "
                           "import refusé.")
        first_line = payload.splitlines()[0] if payload.splitlines() else ""
        delimiter = ";" if ";" in first_line else ","
        reader = csv.DictReader(io.StringIO(payload), delimiter=delimiter)
        if not reader.fieldnames or "title" not in reader.fieldnames:
            raise V55Error("CSV attendu avec en-tête title;body_md;visibility.")
        imported = ignored = 0
        try:
            # V6 : lecture bornée ligne à ligne (pas de matérialisation
            # complète), erreurs CSV (champ géant, NUL) = refus propre.
            for index, row in enumerate(reader):
                if index >= MAX_IMPORT_ITEMS:
                    break
                try:
                    self.create_rich_document(
                        user, row.get("title"), row.get("body_md", ""),
                        row.get("visibility") or "privé", ip)
                    imported += 1
                except V55Error:
                    ignored += 1
        except csv.Error:
            raise V55Error("CSV illisible (champ trop grand ou octet "
                           "interdit) : import refusé.")
        self.db.audit("v55.transfert.import", user.id, user.username,
                      f"documents (csv) : {imported} importé(s),"
                      f" {ignored} ignoré(s)", ip)
        return {"imported": imported, "ignored": ignored}

    # ------------------------------------------------------ journal d'activité
    def activity_log(self, user, event="", actor="", since="", until="",
                     page=1, per_page=PAGE_SIZE_DEFAULT):
        """Journal d'activité filtrable et paginé ; périmètre selon le droit
        audit.view."""
        page, per_page = _page_params(page, per_page)
        clauses, params = [], []
        if not user.can("audit.view"):
            clauses.append("actor_id = ?")
            params.append(user.id)
        for value, column in ((event, "event"), (actor, "actor_username")):
            value = _clean(value, 120)
            if value:
                escaped = (value.replace("\\", "\\\\").replace("%", "\\%")
                           .replace("_", "\\_"))
                clauses.append(f"{column} LIKE ? ESCAPE '\\'")
                params.append(f"%{escaped}%")
        for value, operator in ((since, ">="), (until, "<=")):
            value = _clean(value, 10)
            if value:
                try:
                    datetime.strptime(value, "%Y-%m-%d")
                except ValueError:
                    raise V55Error("Date de filtre invalide (AAAA-MM-JJ).")
                bound = value if operator == ">=" else value + "T23:59:59"
                clauses.append(f"created_at {operator} ?")
                params.append(bound)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        total = self._count(f"SELECT COUNT(*) FROM audit_log{where}",
                            tuple(params))
        paging = _paginate(total, page, per_page)
        rows = [dict(r) for r in self.db.query(
            "SELECT id, created_at, actor_username, event, details, ip"
            f" FROM audit_log{where} ORDER BY id DESC LIMIT ? OFFSET ?",
            (*params, paging["per_page"], paging["offset"]))]
        return {"items": rows, **paging,
                "scope": "tout" if user.can("audit.view") else "personnel"}

    # ------------------------------------------------------------ centre d'aide
    def search_help(self, user, query=""):
        """Cherche dans le centre d'aide (sans accents), favoris et vues du
        compte inclus."""
        needle = _normalize(_clean(query, 120))
        states = {row["topic_id"]: dict(row) for row in self.db.query(
            "SELECT * FROM v55_help_state WHERE user_id = ?", (user.id,))}
        results = []
        for topic in HELP_TOPICS:
            score = 0
            if needle:
                if needle in _normalize(topic["title"]):
                    score += 3
                if needle in _normalize(topic["keywords"]):
                    score += 2
                if needle in _normalize(topic["body"]):
                    score += 1
                if not score:
                    continue
            state = states.get(topic["id"], {})
            results.append({**topic, "score": score,
                            "favorite": bool(state.get("favorite")),
                            "views": state.get("views", 0)})
        results.sort(key=lambda t: (-t["score"], not t["favorite"],
                                    t["category"], t["title"]))
        return results

    def get_help_topic(self, user, topic_id, record_view=True):
        """Lit un sujet d'aide et compte la vue, sauf demande contraire."""
        topic = HELP_BY_ID.get(_clean(topic_id, 60))
        if not topic:
            raise V55Error("Sujet d'aide introuvable.")
        if record_view:
            self.db.execute(
                "INSERT INTO v55_help_state(user_id, topic_id, views,"
                " last_viewed_at) VALUES (?, ?, 1, ?)"
                " ON CONFLICT(user_id, topic_id) DO UPDATE SET"
                " views = views + 1, last_viewed_at = excluded.last_viewed_at",
                (user.id, topic["id"], iso(utcnow())))
        state = self.db.query_one(
            "SELECT * FROM v55_help_state WHERE user_id = ? AND topic_id = ?",
            (user.id, topic["id"]))
        return {**topic,
                "favorite": bool(state and state["favorite"]),
                "views": state["views"] if state else 0}

    def set_help_favorite(self, user, topic_id, favorite, ip=""):
        """Marque ou retire un sujet d'aide des favoris du compte."""
        topic = HELP_BY_ID.get(_clean(topic_id, 60))
        if not topic:
            raise V55Error("Sujet d'aide introuvable.")
        self.db.execute(
            "INSERT INTO v55_help_state(user_id, topic_id, favorite)"
            " VALUES (?, ?, ?)"
            " ON CONFLICT(user_id, topic_id) DO UPDATE SET"
            " favorite = excluded.favorite",
            (user.id, topic["id"], 1 if favorite else 0))
        self.db.audit("v55.aide.favori", user.id, user.username,
                      f"{topic['id']} : {'ajouté' if favorite else 'retiré'}",
                      ip)
        return bool(favorite)

    def toggle_help_favorite(self, user, topic_id, ip=""):
        """Bascule le favori d'un sujet d'aide ; renvoie le nouvel état."""
        current = self.get_help_topic(user, topic_id, record_view=False)
        return self.set_help_favorite(user, topic_id,
                                      not current["favorite"], ip)

    # ------------------------------------------------------- file des Gardiens
    @staticmethod
    def _require_queue_manager(user):
        """File des Gardiens réservée à l'EMPEREUR et aux ADMINISTRATEUR."""
        if user.role not in ("EMPEREUR", "ADMINISTRATEUR"):
            raise V55Error("La file des Gardiens est réservée à l'EMPEREUR "
                           "et aux ADMINISTRATEUR.")

    def enqueue_guardian_mission(self, user, guardian, title, detail="",
                                 priority="Normale", scheduled_for="",
                                 ip=""):
        """Met une mission de Gardien en file, échéance et priorité validées."""
        self._require_queue_manager(user)
        guardian = _clean(guardian, 10)
        if guardian not in {g[0] for g in GUARDIANS}:
            raise V55Error("Gardien inconnu (G-001 à G-006).")
        title = _clean(title, 200)
        if not title:
            raise V55Error("Le titre de la mission est obligatoire.")
        if priority not in PRIORITIES:
            raise V55Error("Priorité inconnue.")
        scheduled_for = _clean(scheduled_for, 32).replace("T", " ")
        if scheduled_for:
            parsed = None
            for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
                try:
                    parsed = datetime.strptime(scheduled_for, fmt)
                    break
                except ValueError:
                    continue
            if parsed is None:
                raise V55Error("Échéance invalide (AAAA-MM-JJ HH:MM).")
            scheduled_for = parsed.strftime("%Y-%m-%d %H:%M")
        if self._count(
                "SELECT COUNT(*) FROM v55_guardian_queue"
                " WHERE status IN ('En file','Prête','En cours')"
                ) >= MAX_QUEUE_PENDING:
            raise V55Error("File des Gardiens pleine : traitez ou annulez "
                           "des missions avant d'en ajouter.")
        now = iso(utcnow())
        mission_id = self.db.execute(
            "INSERT INTO v55_guardian_queue(guardian, title, detail,"
            " priority, status, scheduled_for, created_by, created_at,"
            " updated_at) VALUES (?, ?, ?, ?, 'En file', ?, ?, ?, ?)",
            (guardian, title, _clean(detail, 4000), priority, scheduled_for,
             user.username, now, now))
        self.db.audit("v55.gardiens.file.ajout", user.id, user.username,
                      f"{guardian} : {title}", ip)
        return mission_id

    def list_guardian_queue(self, user, status="", page=1,
                            per_page=PAGE_SIZE_DEFAULT):
        """File des missions des Gardiens, filtrable par statut, paginée."""
        page, per_page = _page_params(page, per_page)
        clauses, params = [], []
        if status:
            if status not in ("En file", "Prête", "En cours", "Terminée",
                              "Échouée", "Annulée"):
                raise V55Error("Statut de mission inconnu.")
            clauses.append("status = ?")
            params.append(status)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        total = self._count(
            f"SELECT COUNT(*) FROM v55_guardian_queue{where}", tuple(params))
        paging = _paginate(total, page, per_page)
        names = {g[0]: g[1] for g in GUARDIANS}
        rows = []
        for row in self.db.query(
                f"SELECT * FROM v55_guardian_queue{where}"
                " ORDER BY CASE status WHEN 'En file' THEN 0"
                " WHEN 'Prête' THEN 1 WHEN 'En cours' THEN 2 ELSE 3 END,"
                " CASE priority WHEN 'Impériale' THEN 0 WHEN 'Haute' THEN 1"
                " WHEN 'Normale' THEN 2 ELSE 3 END,"
                " scheduled_for = '', scheduled_for, id"
                " LIMIT ? OFFSET ?",
                (*params, paging["per_page"], paging["offset"])):
            mission = dict(row)
            mission["guardian_name"] = names.get(mission["guardian"],
                                                 mission["guardian"])
            rows.append(mission)
        return {"items": rows, **paging}

    def _queue_mission(self, mission_id):
        row = self.db.query_one(
            "SELECT * FROM v55_guardian_queue WHERE id = ?",
            (_bounded_int(mission_id, 0, 0, 10 ** 9),))
        if not row:
            raise V55Error("Mission introuvable.")
        return dict(row)

    def cancel_guardian_mission(self, user, mission_id, ip=""):
        """Annule une mission en file ou prête ; déjà prise en charge = refus."""
        self._require_queue_manager(user)
        mission = self._queue_mission(mission_id)
        if mission["status"] not in ("En file", "Prête"):
            raise V55Error("Seule une mission en file ou prête peut être "
                           "annulée.")
        if self.db.execute_rowcount(
                "UPDATE v55_guardian_queue SET status = 'Annulée',"
                " updated_at = ? WHERE id = ?"
                " AND status IN ('En file','Prête')",
                (iso(utcnow()), mission["id"])) != 1:
            raise V55Error("Mission déjà prise en charge : annulation "
                           "impossible.")
        self.db.audit("v55.gardiens.file.annulation", user.id, user.username,
                      mission["title"], ip)

    def retry_guardian_mission(self, user, mission_id, ip=""):
        """Remet une mission échouée ou annulée en file."""
        self._require_queue_manager(user)
        mission = self._queue_mission(mission_id)
        if mission["status"] not in ("Échouée", "Annulée"):
            raise V55Error("Seule une mission échouée ou annulée peut être "
                           "remise en file.")
        if self.db.execute_rowcount(
                "UPDATE v55_guardian_queue SET status = 'En file',"
                " result = '', updated_at = ? WHERE id = ?"
                " AND status IN ('Échouée','Annulée')",
                (iso(utcnow()), mission["id"])) != 1:
            raise V55Error("Mission déjà reprise entre-temps.")
        self.db.audit("v55.gardiens.file.reprise", user.id, user.username,
                      mission["title"], ip)

    def process_guardian_queue(self, user, runner=None, limit=5, ip=""):
        """Traite les missions dues, par priorité.

        Sans ``runner`` (Ollama injoignable ou modèle absent — voir
        ``build_ollama_runner``), les missions dues passent « Prête »
        avec une note honnête : rien n'est exécuté ni prétendu. Avec un
        runner (callable mission -> texte), le rapport est consigné
        « Terminée » ; une exception OU un rapport vide/non textuel
        passe « Échouée » avec la cause — jamais de faux résultat.
        """
        self._require_queue_manager(user)
        limit = _bounded_int(limit, 5, 1, 20)
        now_text = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
        due = [dict(r) for r in self.db.query(
            "SELECT * FROM v55_guardian_queue WHERE status IN ('En file',"
            " 'Prête') AND (scheduled_for = '' OR scheduled_for <= ?)"
            " ORDER BY CASE priority WHEN 'Impériale' THEN 0"
            " WHEN 'Haute' THEN 1 WHEN 'Normale' THEN 2 ELSE 3 END, id"
            " LIMIT ?", (now_text, limit))]
        outcomes = []
        for mission in due:
            # V6 : réclamation atomique — deux traitements parallèles ne
            # traitent plus la même mission, une annulation concurrente
            # n'est plus écrasée.
            claimed = self.db.execute_rowcount(
                "UPDATE v55_guardian_queue SET status = 'En cours',"
                " attempts = attempts + 1, updated_at = ? WHERE id = ?"
                " AND status IN ('En file','Prête')",
                (iso(utcnow()), mission["id"]))
            if claimed != 1:
                continue
            if runner is None:
                note = ("Prête : en attente du modèle local (Ollama). "
                        "Aucune exécution prétendue.")
                self.db.execute(
                    "UPDATE v55_guardian_queue SET status = 'Prête',"
                    " result = ?, updated_at = ? WHERE id = ?",
                    (note, iso(utcnow()), mission["id"]))
                outcomes.append({"id": mission["id"],
                                 "title": mission["title"],
                                 "status": "Prête", "executed": False,
                                 "result": note})
                continue
            try:
                raw = runner(mission)
                if not isinstance(raw, str) or not raw.strip():
                    raise V55Error("Rapport vide du modèle local.")
                result = raw.strip()[:MAX_GUARDIAN_RESULT_CHARS]
                status = "Terminée"
            except Exception as exc:  # échec honnête, jamais masqué
                result = f"Échec : {type(exc).__name__} : {exc}"[:500]
                status = "Échouée"
            self.db.execute(
                "UPDATE v55_guardian_queue SET status = ?, result = ?,"
                " updated_at = ? WHERE id = ?",
                (status, result, iso(utcnow()), mission["id"]))
            outcomes.append({"id": mission["id"], "title": mission["title"],
                             "status": status, "executed": True,
                             "result": result})
        if outcomes:
            counts = {state: sum(1 for o in outcomes
                                  if o["status"] == state)
                      for state in ("Terminée", "Échouée", "Prête")}
            self.db.audit(
                "v55.gardiens.file.traitement", user.id, user.username,
                f"{len(outcomes)} mission(s) : {counts['Terminée']} "
                f"terminée(s), {counts['Échouée']} échouée(s), "
                f"{counts['Prête']} prête(s) en attente ; exécuteur : "
                f"{'modèle local Ollama' if runner else 'aucun (attente)'}",
                ip)
        return outcomes


# Alias explicite pour le coordinateur.
Empire55Service = V55Service
