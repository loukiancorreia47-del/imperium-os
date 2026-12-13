"""IMPERIUM OS V8 (domaine A) — restes V7.5 / cœur de données.

En résumé, pour un lecteur non technique : ce fichier protège
et organise les données sensibles (archives chiffrées,
métadonnées de fichiers chiffrées, recherche, journal des
changements, délégations, configuration du mur, graphiques).

Module autonome et testable, bibliothèque standard uniquement. Le
coordinateur branche (routes, menus, fusion des permissions) ; aucun
fichier existant n'est modifié par ce module. Conventions reprises :
``ensure_schema(conn)`` additif/idempotent acceptant une connexion
``sqlite3`` brute ou l'objet ``db.Database``, erreurs métier en
français affichables, bornes anti-DoS partout, audit sans contenu
sensible (identifiants et compteurs uniquement), ``now`` injectable.

Contenu
-------
1. Archive froide **chiffrée**, EMPEREUR seul : le ZIP V7 (manifeste +
   ``tables/<table>.json``, format ``imperium-os-archive-froide-v1``)
   est chiffré en entier par ``files_crypto75.encrypt_bytes``
   (PBKDF2-HMAC-SHA256, flux HMAC-SHA256, Encrypt-then-MAC, contexte
   authentifié distinct). Aucune métadonnée de contenu ne sort en
   clair : nom de fichier générique daté, taille et empreinte du
   *chiffré* seulement. Import vérifié : déchiffrement (erreur
   générique unique), puis ``hardening75.read_cold_archive_safe``
   (bornes anti-bombe ZIP, empreintes du manifeste), restauration
   optionnelle en base séparée via ``write_restored_db_safe``.
2. Métadonnées de fichiers chiffrées : enveloppe authentifiée
   (nom/type/taille/empreinte) rembourrée par paliers de 256 octets
   pour ne pas révéler la longueur exacte, liée par contexte à
   ``owner_id:file_id`` ; lisible seulement après déverrouillage
   (mot de passe ou clé brute), jamais en clair dans la base.
3. Index normalisé de recherche profonde : index inversé persistant
   SQLite (``v80_search_docs`` / ``v80_search_terms``), normalisation
   accents/casse/ligatures (``db.normalize_text``), recherche classée
   (titre pondéré, fréquence plafonnée, bonus phrase exacte, préfixes),
   bornée, filtrée par visibilité, avec repli honnête étiqueté quand
   l'index est absent.
4. Journal des changements instrumenté : avant/après **expurgés des
   secrets** (clés sensibles, formats de hachage, jetons), champs
   modifiés calculés, chaîne de hachage SHA-256 vérifiable
   (``verify_change_chain``), helper réutilisable par les anciens
   services (``ChangeRecorder`` + décorateur).
5. Délégation effective multi-permissions : sous-ensemble strict des
   permissions de **rôle** du délégant (aucune chaîne), jamais les
   permissions sensibles (``empire75.NEVER_DELEGABLE`` + V8), jamais
   vers l'EMPEREUR ni soi-même, expiration bornée (1 h – 30 j),
   révocation, audit, revérification au moment de l'usage (délégant
   encore actif et détenteur par son rôle *actuel*).
6. Configuration murale persistée par utilisateur (SQLite), validée
   et bornée, compatible avec les paramètres d'URL V7.5
   (``views50.parse_wall_params`` / ``wall_page``).
7. Données pour graphiques (priorité design) : séries journalières
   complétées à zéro, agrégats du tableau de bord, structures
   JSON-sérialisables ``{labels, datasets, max, total}`` prêtes pour
   les visualisations (voir ``views80_core.bar_chart_svg``).

Limites honnêtes : construction cryptographique maison héritée de
``files_crypto75`` (documentée là-bas, non standardisée, pas d'audit
externe) ; mot de passe d'archive perdu = archive perdue ; la taille
du chiffré révèle un ordre de grandeur ; l'index de recherche contient
titres et texte normalisé (à protéger comme la base elle-même, il est
exclu de l'archive froide car reconstructible) ; la chaîne de hachage
du journal détecte une altération, elle ne l'empêche pas si
l'attaquant réécrit toute la chaîne.
"""
from __future__ import annotations

import base64
import binascii
import functools
import hashlib
import io
import json
import math
import re
import sqlite3
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from .db import iso, normalize_text, utcnow
from .empire75 import NEVER_DELEGABLE as _NEVER_DELEGABLE_V75
from .files_crypto75 import (FileCryptoError, decrypt_bytes,
                             encrypt_bytes, looks_encrypted)
from .hardening75 import (Hardening75Error, read_cold_archive_safe,
                          write_restored_db_safe)

# ------------------------------------------------------------ permissions
_OWN_80 = {"v80.view", "wall.config.use", "search.deep.view",
           "changelog80.view", "files.metadata.use"}
PERMISSIONS_V80 = {
    "EMPEREUR": frozenset(_OWN_80 | {
        "coldarchive.encrypted.manage", "delegations80.create",
        "delegations80.manage", "changelog80.global.view",
        "search.deep.manage", "wall.config.manage"}),
    "ADMINISTRATEUR": frozenset(_OWN_80 | {
        "delegations80.create", "changelog80.global.view",
        "search.deep.manage"}),
    "AGENT": frozenset(_OWN_80),
}

# Jamais délégables : liste V7.5 + tout ce qui touche à l'archive
# chiffrée, à la délégation elle-même et à la gestion murale d'autrui.
NEVER_DELEGABLE80 = frozenset(_NEVER_DELEGABLE_V75 | {
    "coldarchive.encrypted.manage", "delegations80.create",
    "delegations80.manage", "wall.config.manage", "search.deep.manage",
})

# ----------------------------------------------------------------- schéma
SCHEMA_V80_CORE = """
CREATE TABLE IF NOT EXISTS v80_search_docs (
    doc_key TEXT PRIMARY KEY,
    source_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    owner_id INTEGER,
    visibility TEXT NOT NULL DEFAULT 'prive'
        CHECK (visibility IN ('prive','partage','public')),
    title TEXT NOT NULL DEFAULT '',
    title_norm TEXT NOT NULL DEFAULT '',
    body_norm TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT '',
    indexed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v80_search_terms (
    term TEXT NOT NULL,
    doc_key TEXT NOT NULL REFERENCES v80_search_docs(doc_key)
        ON DELETE CASCADE,
    field TEXT NOT NULL CHECK (field IN ('title','body')),
    tf INTEGER NOT NULL DEFAULT 1 CHECK (tf >= 1),
    PRIMARY KEY (term, doc_key, field)
);
CREATE INDEX IF NOT EXISTS idx_v80_terms_doc
    ON v80_search_terms(doc_key);
CREATE TABLE IF NOT EXISTS v80_change_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    object_type TEXT NOT NULL,
    object_id TEXT NOT NULL,
    actor_id INTEGER,
    actor_username TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    fields_json TEXT NOT NULL DEFAULT '[]',
    before_json TEXT NOT NULL DEFAULT 'null',
    after_json TEXT NOT NULL DEFAULT 'null',
    ip TEXT NOT NULL DEFAULT '',
    prev_hash TEXT NOT NULL DEFAULT '',
    entry_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_v80_change_object
    ON v80_change_log(object_type, object_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_v80_change_actor
    ON v80_change_log(actor_id, id DESC);
CREATE TABLE IF NOT EXISTS v80_delegations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grantor_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    grantee_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    permissions_json TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    starts_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT NOT NULL DEFAULT '',
    revoked_by INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_v80_deleg_grantee
    ON v80_delegations(grantee_id, expires_at);
CREATE INDEX IF NOT EXISTS idx_v80_deleg_grantor
    ON v80_delegations(grantor_id, expires_at);
CREATE TABLE IF NOT EXISTS v80_wall_configs (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    config_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def ensure_schema(conn) -> None:
    """Crée les tables ``v80_*`` (additif, idempotent, sans perte).

    Même contrat que V7.5 : connexion brute ou ``Database``, ne touche
    pas ``PRAGMA user_version`` (schéma v12 = coordinateur)."""
    statements = [s.strip() for s in SCHEMA_V80_CORE.split(";")
                  if s.strip()]
    if hasattr(conn, "query") and hasattr(conn, "path"):
        with conn.transaction():
            for statement in statements:
                conn.execute(statement)
        return
    for statement in statements:
        conn.execute(statement)


migrate_v12_core = ensure_schema

# ----------------------------------------------------------------- bornes
MAX_COLD_ROWS_PER_TABLE = 20_000
MAX_COLD_PLAIN_BYTES = 64 * 1024 * 1024
MAX_COLD_CIPHER_BYTES = MAX_COLD_PLAIN_BYTES + 1024 * 1024
MIN_ARCHIVE_PASSWORD = 12
COLD_CONTEXT = b"imperium80-cold-archive-v1"
# Miroir de empire70.COLD_TABLES + tables V8 reconstructibles exclues
# (index de recherche) ; jamais users/sessions/coffre/secrets/webhooks.
COLD_TABLES80 = ("decisions", "documents", "tasks", "goals", "notes",
                 "calendar_events", "equipment", "interventions",
                 "departments", "personnel", "audit_log",
                 "v70_rules", "v70_report_schedules",
                 "v80_delegations", "v80_wall_configs",
                 "v80_change_log")

MAX_META_NAME = 255
META_PAD_BUCKET = 256
META_PREFIX = "imp80meta1."

MAX_QUERY_CHARS = 200
MAX_QUERY_TOKENS = 8
MAX_SEARCH_LIMIT = 100
MAX_CANDIDATE_ROWS = 20_000
MAX_DOC_BODY_CHARS = 200_000
MAX_DOC_TERMS = 2_000
MAX_BODY_NORM_STORED = 20_000
SEARCH_VISIBILITIES = ("prive", "partage", "public")
_STOPWORDS = frozenset(
    "le la les de des du un une et en au aux a est dans que qui sur "
    "par pour pas plus ce cette ces il elle nous vous ils elles son "
    "sa ses leur leurs avec sans sous entre chez vers mais ou donc "
    "car ne se y d l j n s t c qu".split())

MAX_SNAPSHOT_CHARS = 4_000
MAX_SNAPSHOT_ITEMS = 50
MAX_SNAPSHOT_DEPTH = 4
MAX_LIST80 = 200

MAX_DELEGATION_HOURS80 = 720          # 30 jours, aligné V7.5
MAX_DELEGATED_PERMISSIONS = 20
_PERMISSION_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
_ACTION_RE = re.compile(r"^[a-z][a-z0-9_.]{0,79}$")
_OBJECT_TYPE_RE = re.compile(r"^[a-z][a-z0-9_]{0,60}$")

WALL_PANELS80 = ("horloge", "indicateurs", "objectifs")
WALL_DENSITIES = ("compacte", "normale", "grande")
WALL_DEFAULTS = {
    "rotation": True, "interval": 15, "panels": list(WALL_PANELS80),
    "alerte_visuelle": False, "alerte_sonore": False, "refresh": 300,
    "density": "normale", "show_clock_seconds": False,
}


class V80Error(ValueError):
    """Erreur métier V8 domaine A, message affichable en français."""


# ---------------------------------------------------------------- helpers
def _prepare(conn):
    if isinstance(conn, sqlite3.Connection) and conn.row_factory is None:
        conn.row_factory = sqlite3.Row
    return conn


def _rows(conn, sql, params=()):
    _prepare(conn)
    if hasattr(conn, "query"):
        return [dict(r) for r in conn.query(sql, tuple(params))]
    return [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]


def _row(conn, sql, params=()):
    rows = _rows(conn, sql, params)
    return rows[0] if rows else None


def _exec(conn, sql, params=()):
    """INSERT/UPDATE ; retourne lastrowid (Database comme sqlite3)."""
    _prepare(conn)
    if hasattr(conn, "execute") and hasattr(conn, "query"):
        return conn.execute(sql, tuple(params))
    return conn.execute(sql, tuple(params)).lastrowid


def _exec_rowcount(conn, sql, params=()):
    _prepare(conn)
    if hasattr(conn, "execute_rowcount"):
        return conn.execute_rowcount(sql, tuple(params))
    return conn.execute(sql, tuple(params)).rowcount


def _table_exists(conn, name):
    return _row(conn, "SELECT name FROM sqlite_master WHERE type='table'"
                      " AND name = ?", (name,)) is not None


def _clean(value, limit=500):
    if value is None:
        return ""
    return str(value).strip()[:limit]


def _bounded_int(value, default, low, high):
    """Entier borné sans lever : valeur illisible -> ``default``.

    POURQUOI booléen et infini rejetés : ``True`` vaudrait 1 et
    ``int(float("inf"))`` lève OverflowError ; ni l'un ni l'autre
    n'est un nombre saisi par l'utilisateur.
    """
    if isinstance(value, bool):
        return default
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def _moment(now=None):
    if isinstance(now, datetime):
        return now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    text = _clean(now, 40)
    if text:
        try:
            parsed = datetime.fromisoformat(text)
            return parsed if parsed.tzinfo else parsed.replace(
                tzinfo=timezone.utc)
        except ValueError:
            pass
    return utcnow()


def _audit(conn, actor, event, details="", ip=""):
    """Audit sans contenu : identifiants et compteurs uniquement."""
    if not _table_exists(conn, "audit_log"):
        return
    _exec(conn, "INSERT INTO audit_log(created_at, actor_id,"
                " actor_username, event, details, ip)"
                " VALUES (?, ?, ?, ?, ?, ?)",
          (iso(utcnow()), getattr(actor, "id", None),
           _clean(getattr(actor, "username", ""), 128),
           _clean(event, 128), _clean(details, 500), _clean(ip, 64)))


def role_permissions80(role):
    """Permissions de rôle : identity (si importable) + V8 domaine A."""
    perms = set(PERMISSIONS_V80.get(role, frozenset()))
    try:
        from .identity import PERMISSIONS
        perms |= set(PERMISSIONS.get(role, frozenset()))
    except Exception:  # pragma: no cover - identity toujours présent
        pass
    return frozenset(perms)


def _require_active(user):
    if user is None or not getattr(user, "is_active", False):
        raise V80Error("Session inactive : reconnectez-vous, "
                       "s'il vous plaît.")


def _require_emperor(user):
    """Archive froide chiffrée : EMPEREUR seul, pas une permission
    délégable ni un rôle administrateur."""
    _require_active(user)
    if getattr(user, "role", "") != "EMPEREUR":
        raise V80Error("Réservé à Sa Majesté Impériale, l'EMPEREUR.")


# =====================================================================
# 1. Archive froide chiffrée (EMPEREUR seul)
# =====================================================================
def _cold_plain_zip(conn, user, tables, now=None):
    """ZIP V7 en mémoire (manifeste + tables) ; jamais écrit en clair."""
    manifest = {"format": "imperium-os-archive-froide-v1",
                "created_at": iso(_moment(now)),
                "created_by": _clean(getattr(user, "username", ""), 128),
                "tables": {}}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for table in tables:
            # POURQUOI liste fermée : un nom de table ne peut pas
            # être un paramètre SQL « ? » ; seuls les noms connus
            # de COLD_TABLES80 sont donc interpolés ci-dessous.
            if table not in COLD_TABLES80 or not _table_exists(conn,
                                                               table):
                continue
            columns = [r["name"] for r in _rows(
                conn, f'PRAGMA table_info("{table}")')]
            if not columns:
                continue
            rows = _rows(conn, f'SELECT * FROM "{table}" ORDER BY 1'
                               " LIMIT ?",
                         (MAX_COLD_ROWS_PER_TABLE + 1,))
            truncated = len(rows) > MAX_COLD_ROWS_PER_TABLE
            rows = rows[:MAX_COLD_ROWS_PER_TABLE]
            payload = {"table": table, "columns": columns,
                       "truncated": truncated, "rows": [
                           {key: ({"__blob_b64__": base64.b64encode(
                               bytes(value)).decode("ascii")}
                               if isinstance(value, (bytes, bytearray))
                               else value)
                            for key, value in row.items()}
                           for row in rows]}
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            name = f"tables/{table}.json"
            archive.writestr(name, raw)
            manifest["tables"][table] = {
                "entry": name, "rows": len(rows),
                "truncated": truncated,
                "sha256": hashlib.sha256(raw).hexdigest()}
        archive.writestr("manifest.json", json.dumps(
            manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    plain = buffer.getvalue()
    if len(plain) > MAX_COLD_PLAIN_BYTES:
        raise V80Error("Archive froide trop volumineuse.")
    return plain, manifest


def export_encrypted_cold_archive(conn, user, password, ip="",
                                  now=None, iterations=None,
                                  tables=COLD_TABLES80):
    """Export chiffré authentifié, EMPEREUR seul.

    Retourne ``{filename, content, sha256, size, tables, rows}`` où
    ``sha256``/``size`` décrivent le **chiffré** ; ``tables``/``rows``
    sont des compteurs pour l'écran de l'EMPEREUR, jamais inscrits en
    clair dans le fichier. Le mot de passe n'est ni stocké ni journalisé.
    """
    _require_emperor(user)
    if not isinstance(password, str) or \
            len(password) < MIN_ARCHIVE_PASSWORD:
        raise V80Error("Mot de passe d'archive : au moins "
                       f"{MIN_ARCHIVE_PASSWORD} caractères.")
    plain, manifest = _cold_plain_zip(conn, user, tables, now)
    kwargs = {"context": COLD_CONTEXT}
    if iterations is not None:
        kwargs["iterations"] = iterations
    try:
        content = encrypt_bytes(plain, password, **kwargs)
    except FileCryptoError as exc:
        raise V80Error(str(exc)) from None
    stamp = _moment(now).strftime("%Y%m%d-%H%M%S")
    result = {
        "filename": f"imperium-archive-froide-chiffree-{stamp}.imp80",
        "content": content,
        "sha256": hashlib.sha256(content).hexdigest(),
        "size": len(content),
        "tables": len(manifest["tables"]),
        "rows": sum(t["rows"] for t in manifest["tables"].values()),
        "encrypted": True,
    }
    _audit(conn, user, "v80.archive_froide_chiffree.creee",
           f"tables={result['tables']} lignes={result['rows']} "
           f"taille_chiffree={result['size']}", ip)
    return result


def inspect_encrypted_cold_archive(data):
    """Métadonnées publiques d'une archive chiffrée : aucun contenu,
    aucun nom de table, aucun auteur — format, taille, empreinte du
    chiffré seulement."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise V80Error("Archive chiffrée vide ou illisible.")
    return {"format": "imperium80-archive-froide-chiffree-v1",
            "encrypted": looks_encrypted(bytes(data[:64])),
            "size": len(data),
            "sha256": hashlib.sha256(bytes(data)).hexdigest()}


_GENERIC_ARCHIVE = "Archive chiffrée illisible ou mot de passe incorrect."


def _decrypt_cold_archive(user, data, password):
    _require_emperor(user)
    if not isinstance(data, (bytes, bytearray)) or not data or \
            len(data) > MAX_COLD_CIPHER_BYTES:
        raise V80Error(_GENERIC_ARCHIVE)
    if not isinstance(password, str) or not password:
        raise V80Error(_GENERIC_ARCHIVE)
    try:
        plain = decrypt_bytes(bytes(data), password,
                              context=COLD_CONTEXT)
    except FileCryptoError:
        raise V80Error(_GENERIC_ARCHIVE) from None
    try:
        return read_cold_archive_safe(plain, COLD_TABLES80)
    except Hardening75Error as exc:
        # L'EMPEREUR a déverrouillé : le détail structurel est affichable.
        raise V80Error(str(exc)) from None


def verify_encrypted_cold_archive(conn, user, data, password, ip=""):
    """Import vérifié sans écriture : MAC, mot de passe, manifeste et
    empreintes contrôlés avant tout retour de contenu."""
    manifest, payloads = _decrypt_cold_archive(user, data, password)
    result = {"manifest": manifest,
              "tables": {t: len(p["rows"]) for t, p in payloads.items()},
              "rows": sum(len(p["rows"]) for p in payloads.values()),
              "sha256": hashlib.sha256(bytes(data)).hexdigest()}
    _audit(conn, user, "v80.archive_froide_chiffree.verifiee",
           f"tables={len(payloads)} lignes={result['rows']}", ip)
    return result


def restore_encrypted_cold_archive(conn, user, data, password,
                                   target_dir, ip=""):
    """Restaure en base SQLite **séparée** (jamais la base vivante),
    après vérification complète ; échec = aucun fichier partiel
    (garantie ``hardening75.write_restored_db_safe``)."""
    manifest, payloads = _decrypt_cold_archive(user, data, password)
    try:
        path, counts = write_restored_db_safe(payloads, target_dir)
    except Hardening75Error as exc:
        raise V80Error(str(exc)) from None
    _audit(conn, user, "v80.archive_froide_chiffree.restauree",
           f"tables={len(counts)} lignes={sum(counts.values())}", ip)
    return {"path": path, "counts": counts, "integrity": "ok",
            "manifest": manifest}


# =====================================================================
# 2. Métadonnées de fichiers chiffrées
# =====================================================================
_META_KEYS = ("name", "content_type", "size", "sha256", "visibility",
              "created_at")
_CONTENT_TYPE_RE = re.compile(
    r"^[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*"
    r"(;\s*charset=[a-z0-9_-]+)?$")


def metadata_context(owner_id, file_id):
    """Contexte authentifié liant l'enveloppe à son fichier : déplacer
    l'enveloppe vers une autre ligne/compte fait échouer le MAC."""
    return f"v80-filemeta:{int(owner_id)}:{int(file_id)}".encode()


def _validate_metadata(metadata):
    if not isinstance(metadata, dict):
        raise V80Error("Métadonnées invalides : objet attendu.")
    unknown = set(metadata) - set(_META_KEYS)
    if unknown:
        raise V80Error("Métadonnées : champs non autorisés "
                       f"({', '.join(sorted(unknown)[:5])}).")
    name = _clean(metadata.get("name"), MAX_META_NAME)
    if not name or "/" in name or "\\" in name or "\x00" in name:
        raise V80Error("Nom de fichier invalide.")
    content_type = _clean(metadata.get("content_type"),
                          128).lower() or "application/octet-stream"
    if not _CONTENT_TYPE_RE.match(content_type):
        raise V80Error("Type de contenu invalide.")
    size = metadata.get("size", 0)
    if isinstance(size, bool) or not isinstance(size, int) or \
            not 0 <= size <= 2 ** 63 - 1:
        raise V80Error("Taille de fichier invalide.")
    sha = _clean(metadata.get("sha256"), 64).lower()
    if sha and not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise V80Error("Empreinte SHA-256 invalide.")
    visibility = _clean(metadata.get("visibility"), 20) or "prive"
    if visibility not in SEARCH_VISIBILITIES:
        raise V80Error("Visibilité invalide.")
    return {"name": name, "content_type": content_type, "size": size,
            "sha256": sha, "visibility": visibility,
            "created_at": _clean(metadata.get("created_at"), 40)}


def seal_file_metadata(secret, metadata, owner_id, file_id,
                       iterations=None):
    """Enveloppe chiffrée authentifiée des métadonnées (texte stockable
    en base à la place de name/content_type/size en clair).

    ``secret`` : mot de passe du coffre/fichier (str ≥ 12) ou clé brute
    (bytes ≥ 16) — mêmes règles que ``files_crypto75``. Rembourrage par
    paliers de 256 octets : la longueur stockée ne révèle ni le nom ni
    sa longueur exacte."""
    meta = _validate_metadata(metadata)
    raw = json.dumps({"v": 1, "meta": meta}, ensure_ascii=False,
                     separators=(",", ":")).encode("utf-8")
    pad_len = (-len(raw)) % META_PAD_BUCKET
    if pad_len:
        raw = json.dumps(
            {"v": 1, "meta": meta, "pad": "x" * max(0, pad_len - 12)},
            ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        # Ajustement exact au palier (le champ pad coûte ~10 octets).
        while len(raw) % META_PAD_BUCKET:
            raw += b" "
    kwargs = {"context": metadata_context(owner_id, file_id)}
    if iterations is not None:
        kwargs["iterations"] = iterations
    try:
        sealed = encrypt_bytes(raw, secret, **kwargs)
    except FileCryptoError as exc:
        raise V80Error(str(exc)) from None
    return META_PREFIX + base64.urlsafe_b64encode(sealed).decode("ascii")


def public_file_metadata(token):
    """Ce qu'on peut montrer sans déverrouiller : rien du contenu."""
    text = token if isinstance(token, str) else ""
    return {"encrypted": text.startswith(META_PREFIX),
            "envelope_chars": len(text)}


_GENERIC_META = "Métadonnées chiffrées illisibles ou clé incorrecte."


def open_file_metadata(secret, token, owner_id, file_id):
    """Lecture après déverrouillage uniquement ; erreur générique
    unique (secret faux, contexte faux, altération indiscernables)."""
    if not isinstance(token, str) or not token.startswith(META_PREFIX):
        raise V80Error(_GENERIC_META)
    try:
        sealed = base64.urlsafe_b64decode(
            token[len(META_PREFIX):].encode("ascii"))
    except (ValueError, binascii.Error, UnicodeEncodeError):
        raise V80Error(_GENERIC_META) from None
    try:
        raw = decrypt_bytes(sealed, secret,
                            context=metadata_context(owner_id, file_id))
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict) or payload.get("v") != 1:
            raise ValueError
        return _validate_metadata(payload["meta"])
    except (FileCryptoError, ValueError, KeyError, UnicodeDecodeError):
        raise V80Error(_GENERIC_META) from None


# =====================================================================
# 3. Index normalisé de recherche profonde
# =====================================================================
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize80(text, limit=MAX_DOC_TERMS):
    """Jetons normalisés (accents/casse/ligatures), mots vides retirés,
    nombres et codes (DM12, DA700) conservés."""
    tokens = [t for t in _TOKEN_RE.findall(normalize_text(text or ""))
              if len(t) >= 2 and t not in _STOPWORDS]
    return tokens[:limit * 4]


def _doc_key(source_type, source_id):
    source_type = _clean(source_type, 60).lower()
    source_id = _clean(source_id, 80)
    if not _OBJECT_TYPE_RE.match(source_type) or not source_id:
        raise V80Error("Document à indexer : type/identifiant invalides.")
    return f"{source_type}:{source_id}", source_type, source_id


def index_document(conn, source_type, source_id, title, body="",
                   owner_id=None, visibility="prive", updated_at="",
                   now=None):
    """(Ré)indexe un document ; idempotent par ``source_type:source_id``."""
    ensure_schema(conn)
    doc_key, source_type, source_id = _doc_key(source_type, source_id)
    if visibility not in SEARCH_VISIBILITIES:
        raise V80Error("Visibilité invalide.")
    title = _clean(title, 500)
    body = str(body or "")[:MAX_DOC_BODY_CHARS]
    title_norm = normalize_text(title)
    body_norm = normalize_text(body)[:MAX_BODY_NORM_STORED]
    _exec(conn, "INSERT INTO v80_search_docs(doc_key, source_type,"
                " source_id, owner_id, visibility, title, title_norm,"
                " body_norm, updated_at, indexed_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(doc_key) DO UPDATE SET"
                " owner_id=excluded.owner_id,"
                " visibility=excluded.visibility, title=excluded.title,"
                " title_norm=excluded.title_norm,"
                " body_norm=excluded.body_norm,"
                " updated_at=excluded.updated_at,"
                " indexed_at=excluded.indexed_at",
          (doc_key, source_type, source_id,
           int(owner_id) if owner_id is not None else None, visibility,
           title, title_norm, body_norm, _clean(updated_at, 40),
           iso(_moment(now))))
    _exec(conn, "DELETE FROM v80_search_terms WHERE doc_key = ?",
          (doc_key,))
    counts = {}
    for field, text in (("title", title), ("body", body)):
        for term, tf in Counter(tokenize80(text)).items():
            counts[(term, field)] = min(tf, 999)
    items = sorted(counts.items())[:MAX_DOC_TERMS]
    for (term, field), tf in items:
        _exec(conn, "INSERT OR REPLACE INTO v80_search_terms"
                    "(term, doc_key, field, tf) VALUES (?, ?, ?, ?)",
              (term, doc_key, field, tf))
    return {"doc_key": doc_key, "terms": len(items)}


def remove_document(conn, source_type, source_id):
    """Retire un document de l'index de recherche ; retourne les lignes ôtées."""
    ensure_schema(conn)
    doc_key, _, _ = _doc_key(source_type, source_id)
    _exec(conn, "DELETE FROM v80_search_terms WHERE doc_key = ?",
          (doc_key,))
    return _exec_rowcount(
        conn, "DELETE FROM v80_search_docs WHERE doc_key = ?",
        (doc_key,))


def rebuild_index(conn, documents, now=None):
    """Reconstruit l'index depuis un itérable de dicts
    ``{source_type, source_id, title, body, owner_id, visibility,
    updated_at}`` fourni par le coordinateur (sources réelles)."""
    ensure_schema(conn)
    _exec(conn, "DELETE FROM v80_search_terms")
    _exec(conn, "DELETE FROM v80_search_docs")
    indexed = terms = 0
    for doc in documents or ():
        result = index_document(
            conn, doc.get("source_type"), doc.get("source_id"),
            doc.get("title", ""), doc.get("body", ""),
            owner_id=doc.get("owner_id"),
            visibility=doc.get("visibility", "prive"),
            updated_at=doc.get("updated_at", ""), now=now)
        indexed += 1
        terms += result["terms"]
    return {"documents": indexed, "terms": terms}


def index_stats(conn):
    """État de l'index de recherche : documents et termes, par source."""
    if not _table_exists(conn, "v80_search_docs"):
        return {"index_ready": False, "documents": 0, "terms": 0,
                "by_source": {}}
    docs = _row(conn, "SELECT COUNT(*) AS n FROM v80_search_docs")["n"]
    terms = _row(conn, "SELECT COUNT(*) AS n FROM v80_search_terms")["n"]
    by_source = {r["source_type"]: r["n"] for r in _rows(
        conn, "SELECT source_type, COUNT(*) AS n FROM v80_search_docs"
              " GROUP BY source_type ORDER BY source_type")}
    return {"index_ready": True, "documents": docs, "terms": terms,
            "by_source": by_source}


def _visible_sql(user):
    """Filtre de visibilité en SQL, avant classement (aucune fuite,
    compteurs compris). EMPEREUR/ADMINISTRATEUR voient tout."""
    if user is not None and getattr(user, "role", "") in (
            "EMPEREUR", "ADMINISTRATEUR") and \
            getattr(user, "is_active", False):
        return "1 = 1", ()
    user_id = getattr(user, "id", None) \
        if user is not None and getattr(user, "is_active", False) \
        else None
    return ("(d.visibility IN ('partage','public')"
            " OR (d.owner_id IS NOT NULL AND d.owner_id = ?))",
            (user_id,))


def search_deep(conn, user, query, limit=20, offset=0, source_types=None,
                fallback=None):
    """Recherche classée sur l'index inversé.

    Sémantique ET entre jetons, préfixe accepté (``convoy`` trouve
    « convoyeur »), titre pondéré ×6, fréquence plafonnée, bonus de
    phrase exacte. Bornée (jetons, lignes candidates, page). Repli
    honnête : index absent + ``fallback`` fourni → résultat du repli
    étiqueté ``source='repli'`` ; sans repli, liste vide étiquetée
    ``source='index_absent'`` — jamais de faux résultat."""
    limit = _bounded_int(limit, 20, 1, MAX_SEARCH_LIMIT)
    offset = _bounded_int(offset, 0, 0, 100_000)
    query = _clean(query, MAX_QUERY_CHARS)
    tokens = list(dict.fromkeys(tokenize80(query)))[:MAX_QUERY_TOKENS]
    if not _table_exists(conn, "v80_search_docs"):
        if callable(fallback):
            result = fallback(query, limit, offset)
            if isinstance(result, dict):
                result = dict(result)
                result.setdefault("results", [])
                result["source"] = "repli"
                result["index_ready"] = False
                return result
            return {"results": list(result), "total": len(result),
                    "source": "repli", "index_ready": False}
        return {"results": [], "total": 0, "source": "index_absent",
                "index_ready": False, "truncated": False}
    if not tokens:
        return {"results": [], "total": 0, "source": "index",
                "index_ready": True, "truncated": False}
    visible_sql, visible_params = _visible_sql(user)
    type_sql, type_params = "", ()
    if source_types:
        types = [t for t in (_clean(s, 60).lower()
                             for s in source_types)
                 if _OBJECT_TYPE_RE.match(t)][:20]
        if types:
            type_sql = " AND d.source_type IN (%s)" % ",".join(
                "?" * len(types))
            type_params = tuple(types)
    scores, matched, docs = {}, {}, {}
    truncated = False
    for token in tokens:
        like = token.replace("\\", "\\\\").replace("%", "\\%") \
            .replace("_", "\\_") + "%"
        rows = _rows(
            conn,
            "SELECT t.term, t.field, t.tf, d.doc_key, d.source_type,"
            " d.source_id, d.title, d.title_norm, d.body_norm,"
            " d.updated_at, d.visibility, d.owner_id"
            " FROM v80_search_terms t"
            " JOIN v80_search_docs d ON d.doc_key = t.doc_key"
            f" WHERE {visible_sql}{type_sql}"
            " AND (t.term = ? OR t.term LIKE ? ESCAPE '\\')"
            " LIMIT ?",
            (*visible_params, *type_params, token, like,
             MAX_CANDIDATE_ROWS + 1))
        if len(rows) > MAX_CANDIDATE_ROWS:
            truncated = True
            rows = rows[:MAX_CANDIDATE_ROWS]
        for row in rows:
            key = row["doc_key"]
            docs[key] = row
            matched.setdefault(key, set()).add(token)
            weight = 6.0 if row["field"] == "title" else 1.0
            exact = 1.5 if row["term"] == token else 1.0
            scores[key] = scores.get(key, 0.0) + weight * exact * (
                1.0 + min(row["tf"], 20) ** 0.5 / 4.0)
    phrase = normalize_text(query).strip()
    results = []
    for key, seen in matched.items():
        if len(seen) != len(tokens):
            continue
        row = docs[key]
        score = scores[key]
        if len(phrase) >= 3:
            if phrase in row["title_norm"]:
                score += 10.0
            elif phrase in row["body_norm"]:
                score += 3.0
        results.append({
            "doc_key": key, "source_type": row["source_type"],
            "source_id": row["source_id"], "title": row["title"],
            "visibility": row["visibility"],
            "updated_at": row["updated_at"],
            "score": round(score, 3)})
    results.sort(key=lambda r: (-r["score"], r["doc_key"]))
    return {"results": results[offset:offset + limit],
            "total": len(results), "source": "index",
            "index_ready": True, "truncated": truncated,
            "limit": limit, "offset": offset}


# =====================================================================
# 4. Journal des changements instrumenté (avant/après expurgés)
# =====================================================================
_SENSITIVE_KEY_PARTS = (
    "password", "passwd", "secret", "token", "totp", "api_key",
    "apikey", "session", "recovery", "vault", "overdrive", "private",
    "credential", "auth", "cookie", "salt", "hash", "mot_de_passe")
_FINGERPRINT_KEYS = frozenset({"sha256", "fingerprint", "empreinte"})
_SECRET_VALUE_RES = (
    re.compile(r"pbkdf2_sha256\$\S+"),
    re.compile(r"(?i)\bbearer\s+\S+"),
    re.compile(r"(?i)\b(password|mot de passe|secret|token)\s*[:=]\s*\S+"),
)
REDACTED = "[expurgé]"


def redact_snapshot(value, _depth=0):
    """Expurge récursivement un avant/après : clés sensibles, formats
    de hachage/jetons dans les chaînes, bornes de taille/profondeur.
    Les empreintes SHA-256 sont tronquées (identifiant, pas secret)."""
    if _depth > MAX_SNAPSHOT_DEPTH:
        return "[tronqué]"
    if isinstance(value, dict):
        out = {}
        for key in list(value)[:MAX_SNAPSHOT_ITEMS]:
            name = _clean(key, 80)
            lowered = name.lower()
            if lowered in _FINGERPRINT_KEYS:
                text = _clean(value[key], 128)
                out[name] = text[:12] + "…" if len(text) > 12 else text
            elif any(part in lowered for part in _SENSITIVE_KEY_PARTS):
                out[name] = REDACTED
            else:
                out[name] = redact_snapshot(value[key], _depth + 1)
        if len(value) > MAX_SNAPSHOT_ITEMS:
            out["…"] = f"{len(value) - MAX_SNAPSHOT_ITEMS} champs omis"
        return out
    if isinstance(value, (list, tuple)):
        items = [redact_snapshot(v, _depth + 1)
                 for v in list(value)[:MAX_SNAPSHOT_ITEMS]]
        if len(value) > MAX_SNAPSHOT_ITEMS:
            items.append(f"… {len(value) - MAX_SNAPSHOT_ITEMS} omis")
        return items
    if isinstance(value, (bytes, bytearray)):
        return f"<{len(value)} octets>"
    if isinstance(value, str):
        text = value[:MAX_SNAPSHOT_CHARS]
        for pattern in _SECRET_VALUE_RES:
            text = pattern.sub(REDACTED, text)
        return text
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return _clean(value, 500)


def diff_fields(before, after):
    """Noms des champs modifiés (avant/après dicts), triés, bornés."""
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    return sorted(k for k in set(before) | set(after)
                  if before.get(k) != after.get(k))[:MAX_SNAPSHOT_ITEMS]


def _entry_digest(prev_hash, payload):
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"))
    return hashlib.sha256(
        (prev_hash + canonical).encode("utf-8")).hexdigest()


def record_change80(conn, actor, action, object_type, object_id,
                    before=None, after=None, ip="", now=None):
    """Point d'entrée réutilisable par les anciens services : journalise
    qui/quoi/quand + avant/après expurgés + chaîne de hachage, et
    miroir ``audit_log`` (identifiants seulement). À appeler dans la
    transaction de l'action pour une atomicité complète."""
    ensure_schema(conn)
    action = _clean(action, 80).lower()
    object_type = _clean(object_type, 60).lower()
    if not _ACTION_RE.match(action):
        raise V80Error("Action de journal invalide.")
    if not _OBJECT_TYPE_RE.match(object_type):
        raise V80Error("Type d'objet invalide pour le journal.")
    object_id = _clean(object_id, 80)
    if not object_id:
        raise V80Error("Identifiant d'objet manquant pour le journal.")
    before_r = redact_snapshot(before) if before is not None else None
    after_r = redact_snapshot(after) if after is not None else None
    fields = diff_fields(before if isinstance(before, dict) else {},
                         after if isinstance(after, dict) else {})
    stamp = iso(_moment(now))
    prev = _row(conn, "SELECT entry_hash FROM v80_change_log"
                      " ORDER BY id DESC LIMIT 1")
    prev_hash = prev["entry_hash"] if prev else ""
    payload = {"object_type": object_type, "object_id": object_id,
               "actor_id": getattr(actor, "id", None),
               "actor_username": _clean(
                   getattr(actor, "username", ""), 128),
               "action": action, "fields": fields,
               "before": before_r, "after": after_r, "created_at": stamp}
    entry_hash = _entry_digest(prev_hash, payload)
    entry_id = _exec(
        conn, "INSERT INTO v80_change_log(object_type, object_id,"
              " actor_id, actor_username, action, fields_json,"
              " before_json, after_json, ip, prev_hash, entry_hash,"
              " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (object_type, object_id, payload["actor_id"],
         payload["actor_username"], action, json.dumps(fields),
         json.dumps(before_r, ensure_ascii=False),
         json.dumps(after_r, ensure_ascii=False), _clean(ip, 64),
         prev_hash, entry_hash, stamp))
    _audit(conn, actor, "v80.changement",
           f"objet={object_type}:{object_id} action={action} "
           f"champs={','.join(fields[:10])}", ip)
    return entry_id


def verify_change_chain(conn, limit=100_000):
    """Revérifie la chaîne de hachage ; détecte altération/suppression
    d'une entrée intermédiaire (pas une réécriture totale)."""
    if not _table_exists(conn, "v80_change_log"):
        return {"ok": True, "entries": 0, "broken_at": None}
    rows = _rows(conn, "SELECT * FROM v80_change_log ORDER BY id"
                       " LIMIT ?", (_bounded_int(limit, 100_000, 1,
                                                  1_000_000),))
    prev_hash = ""
    for row in rows:
        try:
            payload = {"object_type": row["object_type"],
                       "object_id": row["object_id"],
                       "actor_id": row["actor_id"],
                       "actor_username": row["actor_username"],
                       "action": row["action"],
                       "fields": json.loads(row["fields_json"]),
                       "before": json.loads(row["before_json"]),
                       "after": json.loads(row["after_json"]),
                       "created_at": row["created_at"]}
        except (ValueError, TypeError):
            return {"ok": False, "entries": len(rows),
                    "broken_at": row["id"]}
        if row["prev_hash"] != prev_hash or \
                row["entry_hash"] != _entry_digest(prev_hash, payload):
            return {"ok": False, "entries": len(rows),
                    "broken_at": row["id"]}
        prev_hash = row["entry_hash"]
    return {"ok": True, "entries": len(rows), "broken_at": None}


def list_changes80(conn, user, object_type="", object_id="",
                   limit=100):
    """Historique ; sans vue globale (EMPEREUR/ADMINISTRATEUR), seules
    les propres actions de l'acteur sont visibles."""
    _require_active(user)
    ensure_schema(conn)
    where, params = ["1 = 1"], []
    if object_type:
        where.append("object_type = ?")
        params.append(_clean(object_type, 60).lower())
    if object_id:
        where.append("object_id = ?")
        params.append(_clean(object_id, 80))
    if getattr(user, "role", "") not in ("EMPEREUR", "ADMINISTRATEUR"):
        where.append("actor_id = ?")
        params.append(user.id)
    rows = _rows(conn, "SELECT * FROM v80_change_log WHERE "
                 + " AND ".join(where) + " ORDER BY id DESC LIMIT ?",
                 (*params, _bounded_int(limit, 100, 1, MAX_LIST80)))
    for row in rows:
        for src, dst in (("fields_json", "fields"),
                         ("before_json", "before"),
                         ("after_json", "after")):
            try:
                row[dst] = json.loads(row.pop(src) or "null")
            except (ValueError, TypeError):
                row[dst] = None
    return rows


class ChangeRecorder:
    """Helper d'instrumentation pour les services anciens : lie une
    connexion et un acteur, journalise en une ligne, ou décore une
    fonction ``avant -> (résultat, avant, après)``."""

    def __init__(self, conn, actor, ip=""):
        self.conn, self.actor, self.ip = conn, actor, ip

    def record(self, action, object_type, object_id, before=None,
               after=None, now=None):
        """Journalise un changement avant/après via record_change80."""
        return record_change80(self.conn, self.actor, action,
                               object_type, object_id, before, after,
                               ip=self.ip, now=now)

    def instrument(self, action, object_type, object_id_of):
        """Décorateur : la fonction décorée retourne
        ``(résultat, avant, après)`` ; le journal est écrit après
        succès seulement, le résultat seul est rendu à l'appelant."""
        def decorator(func):
            """Enveloppe la fonction pour journaliser après son succès."""
            @functools.wraps(func)
            def wrapper(*args, **kwargs):
                """Exécute, journalise le changement, puis rend le seul résultat."""
                result, before, after = func(*args, **kwargs)
                self.record(action, object_type, object_id_of(result),
                            before, after)
                return result
            return wrapper
        return decorator


# =====================================================================
# 5. Délégation effective multi-permissions
# =====================================================================
def _delegation_row80(conn, delegation_id, now=None):
    row = _row(conn, "SELECT d.*, g.username AS grantor_name,"
                     " g.role AS grantor_role, b.username AS grantee_name,"
                     " b.role AS grantee_role FROM v80_delegations d"
                     " JOIN users g ON g.id = d.grantor_id"
                     " JOIN users b ON b.id = d.grantee_id"
                     " WHERE d.id = ?", (delegation_id,))
    if row is None:
        return None
    try:
        row["permissions"] = json.loads(row.pop("permissions_json"))
    except (ValueError, TypeError):
        row["permissions"] = []
    stamp = iso(_moment(now))
    row["state"] = "revoquee" if row["revoked_at"] else (
        "expiree" if row["expires_at"] <= stamp else (
            "future" if row["starts_at"] > stamp else "active"))
    return row


def create_delegation80(conn, user, grantee_id, permissions, hours,
                        reason="", ip="", now=None, starts_in_hours=0):
    """Délégation temporaire bornée, sous-ensemble de permissions.

    Garde-fous cumulatifs : délégant actif détenant
    ``delegations80.create`` par son rôle ; permissions toutes détenues
    par le **rôle** du délégant (aucune chaîne, aucune escalade),
    aucune sensible, le rôle EMPEREUR n'est jamais délégable ;
    bénéficiaire actif, ni soi-même ni l'EMPEREUR, ne détenant pas
    déjà tout par son rôle ; durée 1 h – 30 jours, début différé
    borné à 30 jours ; pas de doublon actif identique."""
    _require_active(user)
    ensure_schema(conn)
    if "delegations80.create" not in role_permissions80(user.role):
        raise V80Error("Votre rôle ne vous autorise pas à déléguer.")
    if isinstance(permissions, str):
        permissions = [p.strip() for p in permissions.split(",")]
    perms = sorted({_clean(p, 80).lower() for p in (permissions or ())})
    if not perms or len(perms) > MAX_DELEGATED_PERMISSIONS:
        raise V80Error("Délégation : de 1 à "
                       f"{MAX_DELEGATED_PERMISSIONS} permissions.")
    for perm in perms:
        if not _PERMISSION_RE.match(perm):
            raise V80Error(f"Permission invalide : {perm}")
        if perm in NEVER_DELEGABLE80 or perm.startswith("empereur"):
            raise V80Error(f"Permission jamais délégable : {perm}")
    grantor_perms = role_permissions80(user.role)
    excess = [p for p in perms if p not in grantor_perms]
    if excess:
        raise V80Error("Vous ne pouvez déléguer que des permissions "
                       "que votre rôle détient déjà (aucune élévation, "
                       f"aucune chaîne) : {', '.join(excess)}")
    if isinstance(hours, bool) or isinstance(starts_in_hours, bool):
        raise V80Error("Durée invalide (en heures).")
    try:
        hours = int(hours)
        starts_in_hours = int(starts_in_hours or 0)
    except (TypeError, ValueError, OverflowError):
        # POURQUOI OverflowError : int(infini) ne doit pas fuir en
        # erreur 500, la durée invalide est une erreur métier.
        raise V80Error("Durée invalide (en heures).") from None
    if not 1 <= hours <= MAX_DELEGATION_HOURS80:
        raise V80Error("Durée bornée : de 1 heure à "
                       f"{MAX_DELEGATION_HOURS80} heures (30 jours).")
    if not 0 <= starts_in_hours <= MAX_DELEGATION_HOURS80:
        raise V80Error("Début différé borné à 30 jours.")
    grantee_id = _bounded_int(grantee_id, 0, 0, 10 ** 9)
    if grantee_id == user.id:
        raise V80Error("Vous ne pouvez pas vous déléguer de "
                       "permissions à vous-même.")
    if not _table_exists(conn, "users"):
        raise V80Error("Annuaire des comptes indisponible.")
    grantee = _row(conn, "SELECT id, role, is_active FROM users"
                         " WHERE id = ?", (grantee_id,))
    if grantee is None or not grantee["is_active"]:
        raise V80Error("Bénéficiaire introuvable ou inactif.")
    if grantee["role"] == "EMPEREUR":
        raise V80Error("Aucune délégation vers le compte EMPEREUR : "
                       "le rôle impérial n'est pas délégable.")
    if all(p in role_permissions80(grantee["role"]) for p in perms):
        raise V80Error("Le bénéficiaire détient déjà ces permissions "
                       "par son rôle.")
    moment = _moment(now)
    starts = moment + timedelta(hours=starts_in_hours)
    expires = starts + timedelta(hours=hours)
    duplicate = _row(conn, "SELECT id FROM v80_delegations"
                           " WHERE grantor_id = ? AND grantee_id = ?"
                           " AND permissions_json = ?"
                           " AND revoked_at = '' AND expires_at > ?",
                     (user.id, grantee_id, json.dumps(perms),
                      iso(moment)))
    if duplicate:
        raise V80Error("Une délégation active identique existe déjà : "
                       "révoquez-la avant d'en créer une autre.")
    delegation_id = _exec(
        conn, "INSERT INTO v80_delegations(grantor_id, grantee_id,"
              " permissions_json, reason, starts_at, expires_at,"
              " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user.id, grantee_id, json.dumps(perms), _clean(reason, 300),
         iso(starts), iso(expires), iso(moment)))
    record_change80(conn, user, "delegation.creation", "delegation",
                    delegation_id, None,
                    {"beneficiaire": grantee_id, "permissions": perms,
                     "expires_at": iso(expires)}, ip=ip, now=moment)
    _audit(conn, user, "v80.delegation.creee",
           f"delegation={delegation_id} beneficiaire={grantee_id} "
           f"permissions={','.join(perms)} heures={hours}", ip)
    return _delegation_row80(conn, delegation_id, moment)


def active_delegations80(conn, user_id, now=None):
    """Délégations actives reçues, revérifiées : délégant encore actif,
    bénéficiaire actif et non EMPEREUR, chaque permission encore
    détenue par le rôle *actuel* du délégant et jamais sensible."""
    if not _table_exists(conn, "v80_delegations") or \
            not _table_exists(conn, "users"):
        return []
    stamp = iso(_moment(now))
    rows = _rows(conn, "SELECT d.*, g.role AS grantor_role"
                       " FROM v80_delegations d"
                       " JOIN users g ON g.id = d.grantor_id"
                       " AND g.is_active = 1"
                       " JOIN users b ON b.id = d.grantee_id"
                       " AND b.is_active = 1 AND b.role != 'EMPEREUR'"
                       " WHERE d.grantee_id = ? AND d.revoked_at = ''"
                       " AND d.starts_at <= ? AND d.expires_at > ?"
                       " ORDER BY d.expires_at",
                 (_bounded_int(user_id, 0, 0, 10 ** 9), stamp, stamp))
    active = []
    for row in rows:
        try:
            perms = json.loads(row.pop("permissions_json"))
        except (ValueError, TypeError):
            continue
        grantor_perms = role_permissions80(row["grantor_role"])
        row["permissions"] = [p for p in perms
                              if p in grantor_perms
                              and p not in NEVER_DELEGABLE80]
        if row["permissions"]:
            active.append(row)
    return active


def effective_permissions80(conn, user, now=None):
    """Rôle + délégations V8 actives (jamais le rôle EMPEREUR)."""
    if user is None or not getattr(user, "is_active", False):
        return frozenset()
    perms = set(role_permissions80(user.role))
    for delegation in active_delegations80(conn, user.id, now):
        perms |= set(delegation["permissions"])
    return frozenset(perms)


def can80(conn, user, permission, now=None):
    """Vérification serveur : rôle, sinon délégation V8 active ;
    une permission sensible n'est jamais accordée par délégation."""
    if user is None or not getattr(user, "is_active", False):
        return False
    if permission in role_permissions80(user.role):
        return True
    if permission in NEVER_DELEGABLE80:
        return False
    return permission in effective_permissions80(conn, user, now)


def list_delegations80(conn, user, limit=100, now=None):
    """Délégations V8 visibles : toutes pour l'EMPEREUR, sinon les siennes."""
    _require_active(user)
    ensure_schema(conn)
    if getattr(user, "role", "") == "EMPEREUR":
        where, params = "1 = 1", ()
    else:
        where = "(d.grantor_id = ? OR d.grantee_id = ?)"
        params = (user.id, user.id)
    rows = _rows(conn, "SELECT d.id FROM v80_delegations d WHERE "
                 + where + " ORDER BY d.id DESC LIMIT ?",
                 (*params, _bounded_int(limit, 100, 1, MAX_LIST80)))
    return [_delegation_row80(conn, r["id"], now) for r in rows]


def revoke_delegation80(conn, user, delegation_id, ip="", now=None):
    """Révoque une délégation V8 (délégant ou EMPEREUR), journalisé."""
    _require_active(user)
    ensure_schema(conn)
    row = _delegation_row80(
        conn, _bounded_int(delegation_id, 0, 0, 10 ** 9), now)
    if row is None:
        raise V80Error("Délégation introuvable.")
    if row["grantor_id"] != user.id and \
            getattr(user, "role", "") != "EMPEREUR":
        raise V80Error("Seul le délégant (ou l'EMPEREUR) peut "
                       "révoquer cette délégation.")
    if row["state"] not in ("active", "future"):
        raise V80Error("Cette délégation n'est plus active.")
    stamp = iso(_moment(now))
    changed = _exec_rowcount(
        conn, "UPDATE v80_delegations SET revoked_at = ?,"
              " revoked_by = ? WHERE id = ? AND revoked_at = ''",
        (stamp, user.id, row["id"]))
    if changed != 1:
        raise V80Error("Délégation déjà révoquée.")
    record_change80(conn, user, "delegation.revocation", "delegation",
                    row["id"], {"state": row["state"]},
                    {"state": "revoquee", "revoked_at": stamp},
                    ip=ip, now=now)
    _audit(conn, user, "v80.delegation.revoquee",
           f"delegation={row['id']} "
           f"permissions={','.join(row['permissions'])}", ip)
    return _delegation_row80(conn, row["id"], now)


def delegable_permissions80(user):
    """Permissions que l'acteur peut déléguer (pour le formulaire)."""
    _require_active(user)
    return sorted(p for p in role_permissions80(user.role)
                  if p not in NEVER_DELEGABLE80)


# =====================================================================
# 6. Configuration murale persistée
# =====================================================================
_WALL_TRUE = {"1", "true", "oui", "on", "yes"}
_WALL_FALSE = {"0", "false", "non", "off", "no", ""}


def _wall_bool(value, default, strict, name):
    if isinstance(value, bool):
        return value
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    text = str(value).strip().lower()
    if text in _WALL_TRUE:
        return True
    if text in _WALL_FALSE:
        return False
    if strict:
        raise V80Error(f"Configuration murale : {name} doit être "
                       "un booléen.")
    return default


def _wall_int(value, default, low, high, strict, name):
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    if isinstance(value, bool):
        if strict:
            raise V80Error(f"Configuration murale : {name} invalide.")
        return default
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        if strict:
            raise V80Error(f"Configuration murale : {name} doit être "
                           "un entier.") from None
        return default
    if strict and not low <= number <= high:
        raise V80Error(f"Configuration murale : {name} borné entre "
                       f"{low} et {high}.")
    return max(low, min(high, number))


def validate_wall_config(raw=None, strict=False):
    """Valide/borne une configuration murale. ``strict=True`` (POST)
    lève sur valeur invalide ou clé inconnue ; sinon (URL/lecture)
    retombe sur les défauts, comme ``views50.parse_wall_params``.
    Compatible V7.5 : rotation, interval (5-120), panels, alertes,
    refresh (0 ou 60-3600) ; ajouts V8 : density, show_clock_seconds."""
    raw = raw if isinstance(raw, dict) else {}
    if strict:
        unknown = set(raw) - set(WALL_DEFAULTS)
        if unknown:
            raise V80Error("Configuration murale : clés inconnues "
                           f"({', '.join(sorted(unknown)[:5])}).")
    configured = str(raw.get("configured", "")).strip() == "1" \
        if not isinstance(raw.get("configured"), (list, tuple)) \
        else str(raw["configured"][0]).strip() == "1"
    config = dict(WALL_DEFAULTS)
    config["panels"] = list(WALL_PANELS80)
    for name in ("rotation", "alerte_visuelle", "alerte_sonore",
                 "show_clock_seconds"):
        if name in raw:
            config[name] = _wall_bool(raw[name], WALL_DEFAULTS[name],
                                      strict, name)
        elif configured and name in ("rotation", "alerte_visuelle",
                                     "alerte_sonore"):
            config[name] = False      # case décochée du formulaire
    if "interval" in raw:
        config["interval"] = _wall_int(raw["interval"], 15, 5, 120,
                                       strict, "interval")
    if "refresh" in raw:
        refresh = _wall_int(raw["refresh"], 300, 0, 3600, strict,
                            "refresh")
        if 0 < refresh < 60:
            if strict:
                raise V80Error("Configuration murale : refresh vaut 0 "
                               "ou au moins 60 secondes.")
            refresh = 60
        config["refresh"] = refresh
    if "panels" in raw:
        value = raw["panels"]
        if isinstance(value, (list, tuple)):
            wanted = [str(p).strip().lower() for p in value]
        else:
            wanted = [p.strip().lower()
                      for p in str(value).split(",")]
        panels = [p for p in WALL_PANELS80 if p in wanted]
        if strict and (not panels or len(panels) != len(set(wanted))):
            raise V80Error("Configuration murale : panneaux invalides "
                           f"(choix : {', '.join(WALL_PANELS80)}).")
        config["panels"] = panels or list(WALL_PANELS80)
    if "density" in raw:
        density = _clean(raw["density"], 20).lower()
        if density in WALL_DENSITIES:
            config["density"] = density
        elif strict:
            raise V80Error("Configuration murale : densité invalide "
                           f"(choix : {', '.join(WALL_DENSITIES)}).")
    return config


def get_wall_config(conn, user, user_id=None):
    """Config persistée de l'utilisateur (défauts explicites si aucune).
    Lire celle d'autrui : EMPEREUR seul (``wall.config.manage``)."""
    _require_active(user)
    ensure_schema(conn)
    target = user.id if user_id is None else int(user_id)
    if target != user.id and getattr(user, "role", "") != "EMPEREUR":
        raise V80Error("Configuration murale d'autrui : réservé à "
                       "l'EMPEREUR.")
    row = _row(conn, "SELECT config_json, updated_at"
                     " FROM v80_wall_configs WHERE user_id = ?",
               (target,))
    if row is None:
        return {**validate_wall_config(), "persisted": False,
                "updated_at": ""}
    try:
        stored = json.loads(row["config_json"])
    except (ValueError, TypeError):
        stored = {}
    return {**validate_wall_config(stored), "persisted": True,
            "updated_at": row["updated_at"]}


def set_wall_config(conn, user, raw, ip="", now=None):
    """Persiste la config de l'utilisateur (validation stricte POST),
    journalisée avant/après."""
    _require_active(user)
    ensure_schema(conn)
    before = get_wall_config(conn, user)
    config = validate_wall_config(raw, strict=True)
    stamp = iso(_moment(now))
    _exec(conn, "INSERT INTO v80_wall_configs(user_id, config_json,"
                " updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(user_id) DO UPDATE SET"
                " config_json=excluded.config_json,"
                " updated_at=excluded.updated_at",
          (user.id, json.dumps(config), stamp))
    record_change80(conn, user, "mural.configuration", "mural", user.id,
                    {k: before[k] for k in WALL_DEFAULTS}, config,
                    ip=ip, now=now)
    return {**config, "persisted": True, "updated_at": stamp}


def reset_wall_config(conn, user, ip="", now=None):
    """Efface la configuration murale personnelle (retour aux défauts)."""
    _require_active(user)
    ensure_schema(conn)
    before = get_wall_config(conn, user)
    _exec(conn, "DELETE FROM v80_wall_configs WHERE user_id = ?",
          (user.id,))
    record_change80(conn, user, "mural.reinitialisation", "mural",
                    user.id, {k: before[k] for k in WALL_DEFAULTS},
                    validate_wall_config(), ip=ip, now=now)
    return get_wall_config(conn, user)


def wall_config_query(config):
    """Chaîne de requête compatible ``/wall?...`` V7.5 (panneaux et
    cases décochées explicites via ``configured=1``)."""
    cfg = validate_wall_config(config)
    parts = ["configured=1",
             f"rotation={1 if cfg['rotation'] else 0}",
             f"interval={cfg['interval']}",
             "panels=" + ",".join(cfg["panels"]),
             f"alerte_visuelle={1 if cfg['alerte_visuelle'] else 0}",
             f"alerte_sonore={1 if cfg['alerte_sonore'] else 0}",
             f"refresh={cfg['refresh']}"]
    return "&".join(parts)


def merge_wall_config(stored, url_params):
    """URL explicite (``configured=1``) prioritaire sur la config
    persistée ; sinon la config persistée gagne."""
    params = url_params if isinstance(url_params, dict) else {}
    marker = params.get("configured")
    if isinstance(marker, (list, tuple)):
        marker = marker[0] if marker else ""
    if str(marker).strip() == "1":
        merged = validate_wall_config(stored)
        merged.update(validate_wall_config(params))
        return merged
    return validate_wall_config(stored)


# =====================================================================
# 7. Données pour graphiques (séries / agrégats tableau de bord)
# =====================================================================
def daily_series(counts_by_day, days=30, end=None):
    """Série journalière complète (jours sans donnée = 0), labels ISO
    courts ``JJ/MM`` + dates complètes, prête à tracer."""
    days = _bounded_int(days, 30, 1, 365)
    end_day = end if isinstance(end, date) and \
        not isinstance(end, datetime) else _moment(end).date()
    dates = [end_day - timedelta(days=days - 1 - i) for i in range(days)]
    counts = counts_by_day if isinstance(counts_by_day, dict) else {}
    # POURQUOI _bounded_int : un compteur sale (texte, infini,
    # booléen) vaut 0 plutôt que de planter le graphique ; les
    # compteurs réels viennent de COUNT(*) et restent inchangés.
    data = [_bounded_int(counts.get(d.isoformat(), 0), 0,
                         -10 ** 12, 10 ** 12) for d in dates]
    return {"dates": [d.isoformat() for d in dates],
            "labels": [d.strftime("%d/%m") for d in dates],
            "data": data, "total": sum(data),
            "max": max(data) if data else 0}


def chart_payload(labels, datasets):
    """Structure graphique homogène JSON-sérialisable :
    ``{labels, datasets:[{label, data, total, max}], max, total}``.
    Les séries sont alignées sur ``labels`` (tronquées/complétées)."""
    labels = [str(label)[:40] for label in (labels or ())][:366]
    def chart_value(value):
        """Nombre fini pour graphique, sinon 0 (voir ci-dessous)."""
        # POURQUOI fini exigé : infini/NaN produiraient un JSON
        # invalide (Infinity/NaN) alors que le contrat annonce une
        # structure JSON-sérialisable ; ils valent 0, comme les
        # valeurs non numériques, les booléens et les entiers trop
        # grands pour un flottant.
        if not isinstance(value, (int, float)) \
                or isinstance(value, bool):
            return 0
        try:
            number = float(value)
        except OverflowError:
            return 0
        return number if math.isfinite(number) else 0

    clean = []
    for dataset in datasets or ():
        data = [chart_value(v) for v in (dataset.get("data") or ())]
        data = (data + [0] * len(labels))[:len(labels)]
        data = [int(v) if float(v).is_integer() else v for v in data]
        clean.append({"label": _clean(dataset.get("label"), 80),
                      "data": data, "total": sum(data),
                      "max": max(data) if data else 0})
    return {"labels": labels, "datasets": clean,
            "max": max((d["max"] for d in clean), default=0),
            "total": sum(d["total"] for d in clean)}


def _counts_by_day(conn, table, date_column, days, where="", params=(),
                   now=None):
    # POURQUOI interpolation : table/colonne/condition sont des
    # constantes internes des trois appels ci-dessous (un
    # identifiant SQL ne peut pas être un paramètre « ? ») ; les
    # valeurs passent toujours par ``params``.
    if not _table_exists(conn, table):
        return {}
    since = (_moment(now).date() - timedelta(days=days - 1)).isoformat()
    rows = _rows(conn, f"SELECT substr({date_column}, 1, 10) AS day,"
                       f" COUNT(*) AS n FROM {table}"
                       f" WHERE substr({date_column}, 1, 10) >= ?"
                       + (f" AND {where}" if where else "")
                       + " GROUP BY day", (since, *params))
    return {r["day"]: r["n"] for r in rows if r["day"]}


def dashboard_chart_data(conn, user, days=30, now=None):
    """Agrégats propres pour les visualisations du tableau de bord.

    Séries journalières : changements journalisés, audit (vue globale
    EMPEREUR/ADMINISTRATEUR, sinon ses propres événements), délégations
    créées. Instantanés : délégations par état, index de recherche par
    source, configurations murales persistées. Aucun libellé sensible,
    aucun contenu : compteurs uniquement."""
    _require_active(user)
    days = _bounded_int(days, 30, 1, 365)
    privileged = getattr(user, "role", "") in ("EMPEREUR",
                                               "ADMINISTRATEUR")
    changes = daily_series(
        _counts_by_day(conn, "v80_change_log", "created_at", days,
                       "" if privileged else "actor_id = ?",
                       () if privileged else (user.id,), now),
        days, _moment(now))
    audit = daily_series(
        _counts_by_day(conn, "audit_log", "created_at", days,
                       "" if privileged else "actor_id = ?",
                       () if privileged else (user.id,), now),
        days, _moment(now))
    delegations_created = daily_series(
        _counts_by_day(conn, "v80_delegations", "created_at", days,
                       "" if privileged else
                       "(grantor_id = ? OR grantee_id = ?)",
                       () if privileged else (user.id, user.id), now),
        days, _moment(now))
    activity = chart_payload(changes["labels"], [
        {"label": "Changements", "data": changes["data"]},
        {"label": "Audit", "data": audit["data"]},
        {"label": "Délégations créées",
         "data": delegations_created["data"]}])
    activity["dates"] = changes["dates"]
    states = {"active": 0, "future": 0, "expiree": 0, "revoquee": 0}
    if _table_exists(conn, "v80_delegations"):
        # 8.0.1 : comptage SQL complet (avant : 200 plus récentes
        # seulement, total silencieusement faux au-delà).
        stamp = iso(_moment(now))
        if getattr(user, "role", "") == "EMPEREUR":
            where, params = "1 = 1", ()
        else:
            where = "(grantor_id = ? OR grantee_id = ?)"
            params = (user.id, user.id)
        for row in _rows(
                conn,
                "SELECT CASE WHEN revoked_at <> '' THEN 'revoquee' "
                "WHEN expires_at <= ? THEN 'expiree' "
                "WHEN starts_at > ? THEN 'future' ELSE 'active' END "
                "AS state, COUNT(*) AS n FROM v80_delegations WHERE "
                + where + " GROUP BY state",
                (stamp, stamp, *params)):
            states[row["state"]] = int(row["n"])
    stats = index_stats(conn)
    wall_users = _row(conn, "SELECT COUNT(*) AS n FROM v80_wall_configs")[
        "n"] if _table_exists(conn, "v80_wall_configs") else 0
    return {
        "days": days, "privileged": privileged,
        "activity": activity,
        "delegations_by_state": chart_payload(
            ["Actives", "Futures", "Expirées", "Révoquées"],
            [{"label": "Délégations",
              "data": [states["active"], states["future"],
                       states["expiree"], states["revoquee"]]}]),
        "search_index_by_source": chart_payload(
            sorted(stats["by_source"]),
            [{"label": "Documents indexés",
              "data": [stats["by_source"][k]
                       for k in sorted(stats["by_source"])]}]),
        "search_index": stats,
        "wall_configs_persisted": wall_users,
        "change_chain": verify_change_chain(conn),
    }
