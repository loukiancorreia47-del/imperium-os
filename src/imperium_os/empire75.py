"""IMPERIUM OS V7.5 « profondeur produit » — Gardien des Systèmes.

En résumé, pour un lecteur non technique : ce fichier gère
les notifications, les versions de documents, les modèles de
textes, les signatures à plusieurs et les délégations
temporaires de permissions entre comptes.

Bibliothèque standard uniquement, SQLite locale, aucune ressource
externe, aucun fait inventé. Domaine B de la mission de nuit V7.5 :
nouveaux fichiers uniquement, aucun fichier existant modifié.

Fonctionnalités :
1. Centre de notifications unifié (anciennes ``notifications`` +
   ``v75_notifications``) avec préférences fines par catégorie et par
   canal (interne immédiat, résumé quotidien), heures calmes avec
   décalage UTC réglable, report puis libération des notifications
   différées, résumé quotidien idempotent par jour.
2. Versions de documents riches (V5.5) : comparaison ligne à ligne
   (ajouts/suppressions/contexte, bornée), restauration qui crée une
   nouvelle version sans effacer l'historique.
3. Modèles de documents et de décrets : variables ``{{nom}}``
   validées, aperçu sans écriture, génération en document riche ou,
   pour un décret et avec ``official.manage``, en document officiel
   numéroté ``DEC-AAAA-NNN`` (même format que ``control.py``).
4. Signatures multiples : circuit ordonné sur un document officiel,
   empreinte SHA-256 du document à l'ouverture (toute modification
   ultérieure bloque la signature), refus motivé, état complet.
5. Délégation temporaire de permissions : durée bornée (1 h à 30 j),
   révocation, audit ; jamais vers le compte EMPEREUR, jamais une
   permission que le délégant ne détient pas par son rôle (aucune
   chaîne de délégation), jamais les permissions sensibles listées
   dans ``NEVER_DELEGABLE``.
6. Journal des changements par objet : qui/quoi/quand et noms des
   champs modifiés, jamais leurs valeurs. Toutes les mutations V7.5
   l'alimentent ; les autres modules pourront appeler
   ``record_change`` (branchement coordinateur, voir rapport).
7. Statistiques d'usage : agrégats réels depuis ``audit_log``
   (événements, jours, acteurs), sans jamais lire ``details`` ni
   ``ip``.

Conception : fonctions pures prenant une connexion ``sqlite3``
(``conn`` en premier argument), testables isolément ; elles ne
commitent pas — l'appelant décide de la transaction. ``V75Service``
est l'adaptateur pour l'objet ``Database`` du site (une transaction
par opération, audit compris). ``ensure_schema(conn)`` crée les
tables ``v75_*`` de façon additive et idempotente, sans toucher
``PRAGMA user_version``.

Schéma : la mission parlait d'un « schéma v9 », mais v9 est déjà
pris (V6.5) et v10 aussi (V7.0, ``db.SCHEMA_VERSION = 10``) ; ce
domaine est donc le schéma **v11** additif (``migrate_v11`` =
``ensure_schema``), à brancher par le coordinateur.

Permissions : ``PERMISSIONS_V75`` à fusionner dans
``identity.PERMISSIONS`` ; sans fusion, le service retombe sur cette
table (même contrat que V6.0/V6.5/V7.0). La délégation est honorée
dans tout le domaine V7.5 via ``can_effective`` ; pour l'honorer
dans le reste du site, le coordinateur doit brancher
``can_effective`` dans ``identity.User.can`` ou dans le dispatch de
``web.py`` (point exact dans le rapport).

Audit : événements ``v75.*``, détails limités à des identifiants,
compteurs et noms de permission — jamais titre, corps, motif de
refus, raison de délégation ni valeur de variable.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import sqlite3
from datetime import datetime, time, timedelta, timezone

from .db import iso, utcnow
from .hardening80 import safe_href80

# ------------------------------------------------------------ permissions
_OWN_75 = {"v75.view", "notifications.center.use", "docversions.view",
           "docversions.restore", "templates.use", "signatures.view",
           "signatures.sign", "delegations.view", "changelog.view",
           "usage.view"}
_MANAGE_75 = {"templates.manage", "signatures.create",
              "signatures.manage", "changelog.global.view",
              "usage.global.view",
              # V8 (D3) : écriture publique du journal réservée.
              "changelog.write"}
PERMISSIONS_V75 = {
    "EMPEREUR": frozenset(_OWN_75 | _MANAGE_75
                          | {"delegations.create",
                             "delegations.manage"}),
    "ADMINISTRATEUR": frozenset(_OWN_75 | _MANAGE_75
                                | {"delegations.create"}),
    "AGENT": frozenset(_OWN_75),
}

# Permissions jamais délégables, même par l'EMPEREUR : identité,
# coffre, OVERDRIVE, secrets, confidentialité, délégation elle-même
# (aucune chaîne), actes officiels et administration système.
NEVER_DELEGABLE = frozenset({
    "users.create", "users.revoke", "users.reset", "vault.manage",
    "overdrive.view", "overdrive.manage", "api.manage",
    "backup.export", "archives.confidential", "intel.view",
    "intel.manage", "security30.manage", "system30.manage",
    "coldarchive.manage", "delegations.create", "delegations.manage",
    "settings.manage", "bridge.manage", "webhooks.manage",
    "import.manage", "export.manage", "trash.manage",
    "nominations.manage", "official.manage", "constitution.manage",
    "scheduler.manage", "quotas.manage", "audit.view",
    # V8 : purge/export personnel/maintenance/archive froide chiffrée
    # et délégations V8 ne se délèguent jamais.
    "admin.retention.purge", "admin.retention.manage",
    "admin.maintenance.manage", "privacy.export.manage",
    "coldarchive.encrypted.manage", "delegations80.create",
    "delegations80.manage", "wall.config.manage",
    "search.deep.manage", "changelog.write",
})

# ----------------------------------------------------------------- schéma
SCHEMA_V75 = """
CREATE TABLE IF NOT EXISTS v75_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT NOT NULL DEFAULT 'general'
        CHECK (category IN ('general','systeme','documents',
            'signatures','delegations','taches','securite')),
    channel TEXT NOT NULL DEFAULT 'interne'
        CHECK (channel IN ('interne','resume')),
    status TEXT NOT NULL DEFAULT 'envoyee'
        CHECK (status IN ('envoyee','differee','lue',
            'en_attente_resume','resumee')),
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    deliver_at TEXT NOT NULL DEFAULT '',
    read_at TEXT NOT NULL DEFAULT '',
    digest_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v75_notif_prefs (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    channel TEXT NOT NULL CHECK (channel IN ('interne','resume')),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, category, channel)
);
CREATE TABLE IF NOT EXISTS v75_notif_settings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    quiet_start TEXT NOT NULL DEFAULT '',
    quiet_end TEXT NOT NULL DEFAULT '',
    utc_offset_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (utc_offset_minutes BETWEEN -720 AND 840),
    digest_hour INTEGER NOT NULL DEFAULT 8
        CHECK (digest_hour BETWEEN 0 AND 23),
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v75_digests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    notification_id INTEGER,
    item_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, day)
);
CREATE TABLE IF NOT EXISTS v75_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'document'
        CHECK (kind IN ('document','decret')),
    name TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    variables_json TEXT NOT NULL DEFAULT '[]',
    visibility TEXT NOT NULL DEFAULT 'privé'
        CHECK (visibility IN ('privé','partagé')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (owner_id, kind, name)
);
CREATE TABLE IF NOT EXISTS v75_signature_circuits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    official_document_id INTEGER NOT NULL
        REFERENCES official_documents(id) ON DELETE CASCADE,
    document_number TEXT NOT NULL DEFAULT '',
    document_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'en_cours'
        CHECK (status IN ('en_cours','termine','refuse','annule')),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    completed_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS v75_signature_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    circuit_id INTEGER NOT NULL
        REFERENCES v75_signature_circuits(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position >= 1),
    signer_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'en_attente'
        CHECK (status IN ('en_attente','en_cours','signe','refuse',
            'ignore')),
    signed_at TEXT NOT NULL DEFAULT '',
    refusal_reason TEXT NOT NULL DEFAULT '',
    UNIQUE (circuit_id, position),
    UNIQUE (circuit_id, signer_id)
);
CREATE TABLE IF NOT EXISTS v75_delegations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grantor_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    grantee_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    permission TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    starts_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT NOT NULL DEFAULT '',
    revoked_by INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v75_change_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    object_type TEXT NOT NULL,
    object_id TEXT NOT NULL,
    actor_id INTEGER,
    actor_username TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    fields_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_v75_notif_user
    ON v75_notifications(user_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_v75_notif_deferred
    ON v75_notifications(status, deliver_at);
CREATE INDEX IF NOT EXISTS idx_v75_templates_owner
    ON v75_templates(owner_id, kind, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_v75_circuits_doc
    ON v75_signature_circuits(official_document_id, status);
CREATE INDEX IF NOT EXISTS idx_v75_steps_signer
    ON v75_signature_steps(signer_id, status);
CREATE INDEX IF NOT EXISTS idx_v75_delegations_grantee
    ON v75_delegations(grantee_id, expires_at);
CREATE INDEX IF NOT EXISTS idx_v75_delegations_grantor
    ON v75_delegations(grantor_id, expires_at);
CREATE INDEX IF NOT EXISTS idx_v75_changelog_object
    ON v75_change_log(object_type, object_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_v75_changelog_actor
    ON v75_change_log(actor_id, created_at DESC);
"""


def ensure_schema(conn) -> None:
    """Crée les tables ``v75_*`` (additif, idempotent, sans perte).

    Accepte une connexion ``sqlite3`` brute (branchement migration)
    ou l'objet ``Database``. Ne touche pas ``PRAGMA user_version`` :
    le passage en schéma v11 appartient au coordinateur. Sûre à
    rejouer, y compris dans une transaction ouverte (rollback =
    rien ne reste, comme V7.0).
    """
    statements = [s.strip() for s in SCHEMA_V75.split(";") if s.strip()]
    if hasattr(conn, "query") and hasattr(conn, "path"):
        with conn.transaction():
            for statement in statements:
                conn.execute(statement)
        return
    for statement in statements:
        conn.execute(statement)


# Alias migration : schéma v11 (v9 = V6.5, v10 = V7.0 déjà pris).
migrate_v11 = ensure_schema

# ----------------------------------------------------------------- bornes
NOTIF_CATEGORIES = {
    "general": "Général",
    "systeme": "Système et automatisations",
    "documents": "Documents et décrets",
    "signatures": "Signatures",
    "delegations": "Délégations",
    "taches": "Tâches et rappels",
    "securite": "Sécurité",
}
NOTIF_CHANNELS = {"interne": "Interne (immédiat)",
                  "resume": "Résumé quotidien"}
TEMPLATE_KINDS = {"document": "Document", "decret": "Décret"}
MAX_TITLE = 200
MAX_BODY = 1000
MAX_TEMPLATE_BODY = 60000
MAX_TEMPLATE_VARS = 30
MAX_VAR_VALUE = 2000
MAX_TEMPLATES_PER_USER = 200
MAX_SIGNERS = 10
MAX_DELEGATION_HOURS = 720  # 30 jours
MAX_DIFF_LINES = 2000
MAX_LIST = 200
OBJECT_TYPES = frozenset({
    "document", "modele", "decret", "circuit_signature", "delegation",
    "preferences_notifications", "utilisateur", "decision", "tache",
    "archive", "personnel", "departement", "objectif", "equipement",
    "intervention", "notification", "regle", "rapport",
})
_SENSITIVE_FIELDS = frozenset({
    "password", "password_hash", "secret", "token", "totp_secret",
    "ciphertext", "mac", "key_hash", "body", "body_md", "content",
    "details", "reason", "refusal_reason", "value", "values",
})
_FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,60}$")
_PERMISSION_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
_VAR_RE = re.compile(r"\{\{\s*([a-z][a-z0-9_]{0,40})\s*\}\}")
_KIND_CATEGORY = {
    "officiel": "documents", "document": "documents",
    "decret": "documents", "signature": "signatures",
    "delegation": "delegations", "rappel": "taches",
    "tache": "taches", "securite": "securite", "alerte": "securite",
    "regle-v70": "systeme", "systeme": "systeme",
    "automatisation": "systeme", "quota": "systeme",
}


class V75Error(ValueError):
    """Erreur métier V7.5, message affichable en français."""


# ---------------------------------------------------------------- helpers
def _prepare(conn):
    if isinstance(conn, sqlite3.Connection) \
            and conn.row_factory is None:
        conn.row_factory = sqlite3.Row
    return conn


def _rows(conn, sql, params=()):
    _prepare(conn)
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _row(conn, sql, params=()):
    rows = _rows(conn, sql, params)
    return rows[0] if rows else None


def _table_exists(conn, name):
    return _row(conn, "SELECT name FROM sqlite_master"
                      " WHERE type = 'table' AND name = ?",
                (name,)) is not None


def _clean(value, limit=500):
    if value is None:
        return ""
    return str(value).strip()[:limit]


def _bounded_int(value, default, low, high):
    """Entier borné sans lever : valeur illisible -> ``default``.

    POURQUOI booléen et infini rejetés : ``True`` vaudrait 1 et
    ``int(float("inf"))`` lève OverflowError ; ni l'un ni l'autre
    n'est un nombre saisi par l'utilisateur (même règle que
    empire80_core et empire3d._safe_int).
    """
    if isinstance(value, bool):
        return default
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def _moment(now=None):
    """Datetime aware UTC ; ``now`` injectable (tests, ordonnanceur)."""
    if isinstance(now, datetime):
        return now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    text = _clean(now, 40)
    if text:
        try:
            parsed = datetime.fromisoformat(text)
            return parsed if parsed.tzinfo else \
                parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return utcnow()


def _audit(conn, actor, event, details="", ip=""):
    """Audit sans contenu sensible : identifiants et compteurs only."""
    if not _table_exists(conn, "audit_log"):
        return
    conn.execute(
        "INSERT INTO audit_log(created_at, actor_id, actor_username,"
        " event, details, ip) VALUES (?, ?, ?, ?, ?, ?)",
        (iso(utcnow()), getattr(actor, "id", None),
         _clean(getattr(actor, "username", ""), 128),
         _clean(event, 128), _clean(details, 500), _clean(ip, 64)))


def role_permissions(role):
    """Permissions du rôle : identity (si importable) + V7.5."""
    perms = set(PERMISSIONS_V75.get(role, frozenset()))
    try:
        from .identity import PERMISSIONS
        perms |= set(PERMISSIONS.get(role, frozenset()))
    except Exception:  # pragma: no cover - identity toujours présent
        pass
    return frozenset(perms)


def active_delegations_for(conn, user_id, now=None):
    """Délégations actives reçues (non révoquées, dans la fenêtre,
    délégant encore actif, permission jamais sensible)."""
    if not _table_exists(conn, "v75_delegations"):
        return []
    stamp = iso(_moment(now))
    join = " JOIN users g ON g.id = d.grantor_id AND g.is_active = 1" \
        if _table_exists(conn, "users") else ""
    grantor_role = ", g.role AS grantor_role" if join else ""
    rows = _rows(
        conn,
        "SELECT d.*" + grantor_role + " FROM v75_delegations d" + join +
        " WHERE d.grantee_id = ? AND d.revoked_at = ''"
        " AND d.starts_at <= ? AND d.expires_at > ?"
        " ORDER BY d.expires_at",
        (_bounded_int(user_id, 0, 0, 10 ** 9), stamp, stamp))
    # V8 (D4) : le délégant doit ENCORE détenir la permission par
    # son rôle actuel ; une rétrogradation éteint la délégation.
    return [r for r in rows
            if r["permission"] not in NEVER_DELEGABLE
            and (not join or r["permission"] in role_permissions(
                r.get("grantor_role") or ""))]


def effective_permissions(conn, user, now=None):
    """Rôle + délégations temporaires actives (jamais EMPEREUR)."""
    if user is None or not getattr(user, "is_active", False):
        return frozenset()
    perms = set(role_permissions(user.role))
    perms |= {d["permission"]
              for d in active_delegations_for(conn, user.id, now)}
    return frozenset(perms)


def can_effective(conn, user, permission, now=None):
    """Vrai si le rôle ou une délégation active donne la permission."""
    if user is None or not getattr(user, "is_active", False):
        return False
    if permission in role_permissions(user.role):
        return True
    if permission in NEVER_DELEGABLE:
        return False
    return permission in effective_permissions(conn, user, now)


def _require(conn, user, permission, now=None):
    if user is None or not getattr(user, "is_active", False):
        raise V75Error("Session inactive : reconnectez-vous, "
                       "s'il vous plaît.")
    if not can_effective(conn, user, permission, now):
        raise V75Error("Votre rôle ne vous autorise pas cette action.")


# ------------------------------------------------- 6. journal des changements
def _sanitize_fields(fields):
    clean = []
    for field in fields or ():
        name = _clean(field, 61).lower()
        if _FIELD_RE.match(name) and name not in _SENSITIVE_FIELDS \
                and name not in clean:
            clean.append(name)
    return clean[:30]


def _record_change(conn, actor, object_type, object_id, action,
                   fields=(), now=None):
    """Écriture interne du journal (aucune valeur, noms de champs)."""
    if object_type not in OBJECT_TYPES:
        raise V75Error("Type d'objet inconnu pour le journal.")
    action = _clean(action, 60)
    if not _FIELD_RE.match(action.replace(".", "_")):
        raise V75Error("Action de journal invalide.")
    cursor = conn.execute(
        "INSERT INTO v75_change_log(object_type, object_id, actor_id,"
        " actor_username, action, fields_json, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (object_type, _clean(object_id, 80),
         getattr(actor, "id", None),
         _clean(getattr(actor, "username", ""), 128), action,
         json.dumps(_sanitize_fields(fields)),
         iso(_moment(now))))
    return cursor.lastrowid


def record_change(conn, user, object_type, object_id, action,
                  fields=(), ip="", now=None):
    """Point d'entrée pour les autres modules (coordinateur) :
    journalise qui/quoi/quand + champs modifiés, sans valeurs.

    V8 (D3) : écriture réservée à ``changelog.write``
    (EMPEREUR/ADMINISTRATEUR) ; un AGENT ne peut plus forger une
    entrée. Les mutations internes continuent d'utiliser
    ``_record_change`` après leur propre contrôle de permission.
    """
    _require(conn, user, "changelog.write", now)
    entry_id = _record_change(conn, user, object_type, object_id,
                              action, fields, now)
    _audit(conn, user, "v75.journal.ecriture",
           f"objet={object_type}:{_clean(object_id, 80)}", ip)
    return entry_id


def _change_rows(conn, user, where, params, limit, now=None):
    limit = _bounded_int(limit, 100, 1, MAX_LIST)
    if not can_effective(conn, user, "changelog.global.view", now):
        where += " AND actor_id = ?"
        params = (*params, user.id)
    rows = _rows(conn,
                 "SELECT * FROM v75_change_log WHERE " + where +
                 " ORDER BY id DESC LIMIT ?", (*params, limit))
    for row in rows:
        try:
            row["fields"] = json.loads(row.pop("fields_json") or "[]")
        except (ValueError, TypeError):
            row["fields"] = []
    return rows


def object_history(conn, user, object_type, object_id, limit=100,
                   now=None):
    """Historique complet d'un objet. Sans
    ``changelog.global.view``, seules ses propres actions sont
    visibles (aucune fuite d'existence vers les AGENT)."""
    _require(conn, user, "changelog.view", now)
    if object_type not in OBJECT_TYPES:
        raise V75Error("Type d'objet inconnu pour le journal.")
    return _change_rows(
        conn, user, "object_type = ? AND object_id = ?",
        (object_type, _clean(object_id, 80)), limit, now)


def recent_changes(conn, user, object_type="", limit=100, now=None):
    """Changements récents visibles, éventuellement d'un seul type d'objet."""
    _require(conn, user, "changelog.view", now)
    if object_type:
        if object_type not in OBJECT_TYPES:
            raise V75Error("Type d'objet inconnu pour le journal.")
        return _change_rows(conn, user, "object_type = ?",
                            (object_type,), limit, now)
    return _change_rows(conn, user, "1 = 1", (), limit, now)


# ------------------------------------------- 1. notifications unifiées
def category_for_kind(kind):
    """Catégorie de notification d'un type d'événement (défaut : general)."""
    return _KIND_CATEGORY.get(_clean(kind, 60).lower(), "general")


def _notif_settings(conn, user_id):
    row = _row(conn, "SELECT * FROM v75_notif_settings"
                     " WHERE user_id = ?", (user_id,))
    if row:
        return row
    return {"user_id": user_id, "quiet_start": "", "quiet_end": "",
            "utc_offset_minutes": 0, "digest_hour": 8,
            "updated_at": ""}


def get_notification_preferences(conn, user, now=None):
    """Matrice complète catégorie × canal (défauts explicites) +
    heures calmes. Défaut : interne actif, résumé inactif."""
    _require(conn, user, "notifications.center.use", now)
    stored = {(r["category"], r["channel"]): bool(r["enabled"])
              for r in _rows(conn,
                             "SELECT * FROM v75_notif_prefs"
                             " WHERE user_id = ?", (user.id,))}
    matrix = {}
    for category in NOTIF_CATEGORIES:
        matrix[category] = {
            channel: stored.get((category, channel),
                                channel == "interne")
            for channel in NOTIF_CHANNELS}
    return {"matrix": matrix, "settings": _notif_settings(conn,
                                                           user.id),
            "categories": NOTIF_CATEGORIES,
            "channels": NOTIF_CHANNELS}


def set_notification_preference(conn, user, category, channel,
                                enabled, ip="", now=None):
    """Règle une préférence catégorie × canal, puis retourne la matrice."""
    _require(conn, user, "notifications.center.use", now)
    if category not in NOTIF_CATEGORIES:
        raise V75Error("Catégorie de notification inconnue.")
    if channel not in NOTIF_CHANNELS:
        raise V75Error("Canal de notification inconnu.")
    if category == "securite" and channel == "interne" \
            and not enabled:
        raise V75Error("Les notifications de sécurité internes ne "
                       "peuvent pas être désactivées.")
    conn.execute(
        "INSERT INTO v75_notif_prefs(user_id, category, channel,"
        " enabled, updated_at) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT(user_id, category, channel) DO UPDATE SET"
        " enabled = excluded.enabled,"
        " updated_at = excluded.updated_at",
        (user.id, category, channel, 1 if enabled else 0,
         iso(_moment(now))))
    _record_change(conn, user, "preferences_notifications", user.id,
                   "preference", ["categorie", "canal", "active"],
                   now)
    _audit(conn, user, "v75.notifications.preference",
           f"categorie={category} canal={channel} "
           f"actif={1 if enabled else 0}", ip)
    return get_notification_preferences(conn, user, now)


def set_notification_preferences(conn, user, matrix, ip="",
                                 now=None):
    """Matrice complète en une écriture (un seul audit, un seul
    journal) — utilisée par le formulaire du centre."""
    _require(conn, user, "notifications.center.use", now)
    matrix = matrix or {}
    for category, channels in matrix.items():
        if category not in NOTIF_CATEGORIES:
            raise V75Error("Catégorie de notification inconnue.")
        for channel, enabled in (channels or {}).items():
            if channel not in NOTIF_CHANNELS:
                raise V75Error("Canal de notification inconnu.")
            if category == "securite" and channel == "interne" \
                    and not enabled:
                raise V75Error("Les notifications de sécurité "
                               "internes ne peuvent pas être "
                               "désactivées.")
            conn.execute(
                "INSERT INTO v75_notif_prefs(user_id, category,"
                " channel, enabled, updated_at) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(user_id, category, channel) DO UPDATE"
                " SET enabled = excluded.enabled,"
                " updated_at = excluded.updated_at",
                (user.id, category, channel, 1 if enabled else 0,
                 iso(_moment(now))))
    _record_change(conn, user, "preferences_notifications", user.id,
                   "preferences", ["categorie", "canal", "active"],
                   now)
    _audit(conn, user, "v75.notifications.preferences",
           f"categories={len(matrix)}", ip)
    return get_notification_preferences(conn, user, now)


def _parse_hhmm(value, label):
    text = _clean(value, 5)
    if not text:
        return ""
    match = re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", text)
    if not match:
        raise V75Error(f"Heure {label} invalide (format HH:MM).")
    return text


def set_quiet_hours(conn, user, quiet_start="", quiet_end="",
                    utc_offset_minutes=0, digest_hour=8, ip="",
                    now=None):
    """Heures calmes locales (décalage UTC réglable, pas de fuseau
    inventé) et heure du résumé quotidien."""
    _require(conn, user, "notifications.center.use", now)
    start = _parse_hhmm(quiet_start, "de début")
    end = _parse_hhmm(quiet_end, "de fin")
    if bool(start) != bool(end):
        raise V75Error("Indiquez le début et la fin des heures "
                       "calmes, ou aucun des deux.")
    if start and start == end:
        raise V75Error("Le début et la fin des heures calmes doivent "
                       "différer.")
    offset = _bounded_int(utc_offset_minutes, 0, -720, 840)
    hour = _bounded_int(digest_hour, 8, 0, 23)
    conn.execute(
        "INSERT INTO v75_notif_settings(user_id, quiet_start,"
        " quiet_end, utc_offset_minutes, digest_hour, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(user_id) DO UPDATE SET"
        " quiet_start = excluded.quiet_start,"
        " quiet_end = excluded.quiet_end,"
        " utc_offset_minutes = excluded.utc_offset_minutes,"
        " digest_hour = excluded.digest_hour,"
        " updated_at = excluded.updated_at",
        (user.id, start, end, offset, hour, iso(_moment(now))))
    _record_change(conn, user, "preferences_notifications", user.id,
                   "heures_calmes",
                   ["quiet_start", "quiet_end", "utc_offset_minutes",
                    "digest_hour"], now)
    _audit(conn, user, "v75.notifications.heures_calmes",
           f"actives={1 if start else 0}", ip)
    return _notif_settings(conn, user.id)


def _quiet_state(settings, moment):
    """(en_heures_calmes, instant_de_livraison_utc ou None)."""
    start, end = settings["quiet_start"], settings["quiet_end"]
    if not start or not end or start == end:
        return False, None
    offset = timedelta(minutes=int(settings["utc_offset_minutes"]))
    local = moment + offset
    start_t = time(int(start[:2]), int(start[3:]))
    end_t = time(int(end[:2]), int(end[3:]))
    current = local.timetz().replace(tzinfo=None)
    if start_t < end_t:
        quiet = start_t <= current < end_t
        end_day = local.date()
    else:  # fenêtre à cheval sur minuit (ex. 22:00 -> 07:00)
        quiet = current >= start_t or current < end_t
        end_day = local.date() + timedelta(days=1) \
            if current >= start_t else local.date()
    if not quiet:
        return False, None
    deliver_local = datetime.combine(end_day, end_t,
                                     tzinfo=timezone.utc)
    return True, deliver_local - offset


def _pref_enabled(conn, user_id, category, channel):
    row = _row(conn, "SELECT enabled FROM v75_notif_prefs"
                     " WHERE user_id = ? AND category = ?"
                     " AND channel = ?",
               (user_id, category, channel))
    if row is None:
        return channel == "interne"
    return bool(row["enabled"])


def dispatch_notification(conn, recipient_id, category, title,
                          body="", link="", urgent=False, now=None):
    """Émission système (pas de route web : aucun spam possible).

    Respecte les préférences du destinataire : canal interne
    immédiat ou différé pendant les heures calmes (la sécurité et
    ``urgent`` traversent les heures calmes, jamais un canal
    désactivé), canal résumé mis en file pour le digest quotidien.
    Retourne les décisions par canal, sans contenu dans l'audit.
    """
    if category not in NOTIF_CATEGORIES:
        raise V75Error("Catégorie de notification inconnue.")
    recipient_id = _bounded_int(recipient_id, 0, 0, 10 ** 9)
    if _table_exists(conn, "users"):
        target = _row(conn, "SELECT id, is_active FROM users"
                            " WHERE id = ?", (recipient_id,))
        if target is None or not target["is_active"]:
            raise V75Error("Destinataire introuvable ou inactif.")
    title = _clean(title, MAX_TITLE)
    if not title:
        raise V75Error("Le titre de la notification est obligatoire.")
    body = _clean(body, MAX_BODY)
    # V8 (D2) : liste blanche unique safe_href80 (refuse
    # javascript:/data:/antislash/protocole-relatif au stockage).
    link = safe_href80(_clean(link, 300)) or ""
    moment = _moment(now)
    stamp = iso(moment)
    result = {"interne": "desactive", "resume": "desactive",
              "notification_id": None}
    if _pref_enabled(conn, recipient_id, category, "interne"):
        settings = _notif_settings(conn, recipient_id)
        quiet, deliver_at = _quiet_state(settings, moment)
        deferred = quiet and not urgent and category != "securite"
        cursor = conn.execute(
            "INSERT INTO v75_notifications(user_id, category,"
            " channel, status, title, body, link, deliver_at,"
            " created_at) VALUES (?, ?, 'interne', ?, ?, ?, ?, ?, ?)",
            (recipient_id, category,
             "differee" if deferred else "envoyee", title, body,
             link, iso(deliver_at) if deferred else "", stamp))
        result["interne"] = "differee" if deferred else "envoyee"
        result["notification_id"] = cursor.lastrowid
    if _pref_enabled(conn, recipient_id, category, "resume"):
        conn.execute(
            "INSERT INTO v75_notifications(user_id, category,"
            " channel, status, title, body, link, created_at)"
            " VALUES (?, ?, 'resume', 'en_attente_resume', ?, ?, ?, ?)",
            (recipient_id, category, title, body, link, stamp))
        result["resume"] = "en_attente"
    result["suppressed"] = result["interne"] == "desactive" \
        and result["resume"] == "desactive"
    return result


def release_deferred_notifications(conn, user_id=None, now=None):
    """Libère les notifications différées dont l'heure est venue."""
    stamp = iso(_moment(now))
    if user_id is None:
        cursor = conn.execute(
            "UPDATE v75_notifications SET status = 'envoyee'"
            " WHERE status = 'differee' AND deliver_at <= ?",
            (stamp,))
    else:
        cursor = conn.execute(
            "UPDATE v75_notifications SET status = 'envoyee'"
            " WHERE status = 'differee' AND deliver_at <= ?"
            " AND user_id = ?",
            (stamp, _bounded_int(user_id, 0, 0, 10 ** 9)))
    return cursor.rowcount


def list_notifications(conn, user, category="", unread_only=False,
                       limit=100, now=None):
    """Centre unifié : anciennes notifications + V7.5 internes,
    triées par date décroissante, catégorie déduite pour l'ancien."""
    _require(conn, user, "notifications.center.use", now)
    if category and category not in NOTIF_CATEGORIES:
        raise V75Error("Catégorie de notification inconnue.")
    release_deferred_notifications(conn, user.id, now)
    limit = _bounded_int(limit, 100, 1, MAX_LIST)
    items = []
    # V8 (D5) : les notifications différées (heures calmes) ne sont
    # ni listées ni comptées avant leur livraison ; seul le nombre
    # en attente est exposé, sans titre ni corps.
    deferred_pending = int(_row(
        conn, "SELECT COUNT(*) AS n FROM v75_notifications"
              " WHERE user_id = ? AND channel = 'interne'"
              " AND status = 'differee'", (user.id,))["n"])
    for row in _rows(conn,
                     "SELECT * FROM v75_notifications"
                     " WHERE user_id = ? AND channel = 'interne'"
                     " ORDER BY id DESC LIMIT ?",
                     (user.id, limit)):
        if row["status"] == "differee":
            continue
        items.append({
            "source": "v75", "id": row["id"],
            "category": row["category"], "title": row["title"],
            "body": row["body"], "link": row["link"],
            "status": row["status"],
            "unread": row["status"] in ("envoyee", "differee"),
            "deliver_at": row["deliver_at"],
            "created_at": row["created_at"]})
    if _table_exists(conn, "notifications"):
        for row in _rows(conn,
                         "SELECT * FROM notifications"
                         " WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                         (user.id, limit)):
            items.append({
                "source": "historique", "id": row["id"],
                "category": category_for_kind(row.get("kind", "")),
                "title": row["title"], "body": row.get("body", ""),
                "link": row.get("link", ""),
                "status": "lue" if row.get("read_at") else "envoyee",
                "unread": not row.get("read_at"),
                "deliver_at": "",
                "created_at": row["created_at"]})
    unread_total = sum(1 for i in items
                       if i["unread"] and i["status"] == "envoyee")
    if category:
        items = [i for i in items if i["category"] == category]
    if unread_only:
        items = [i for i in items if i["unread"]]
    items.sort(key=lambda i: (i["created_at"], i["id"]), reverse=True)
    pending_digest = _row(
        conn, "SELECT COUNT(*) AS n FROM v75_notifications"
              " WHERE user_id = ? AND status = 'en_attente_resume'",
        (user.id,))["n"]
    return {"items": items[:limit], "unread": unread_total,
            "pending_digest": int(pending_digest),
            "deferred_pending": deferred_pending}


def mark_notification_read(conn, user, source, notification_id,
                           now=None):
    """Marque une notification de l'utilisateur comme lue."""
    _require(conn, user, "notifications.center.use", now)
    notification_id = _bounded_int(notification_id, 0, 0, 10 ** 9)
    stamp = iso(_moment(now))
    if source == "v75":
        cursor = conn.execute(
            "UPDATE v75_notifications SET status = 'lue',"
            " read_at = ? WHERE id = ? AND user_id = ?"
            " AND status IN ('envoyee', 'differee')",
            (stamp, notification_id, user.id))
    elif source == "historique" \
            and _table_exists(conn, "notifications"):
        cursor = conn.execute(
            "UPDATE notifications SET read_at = ?"
            " WHERE id = ? AND user_id = ? AND read_at IS NULL",
            (stamp, notification_id, user.id))
    else:
        raise V75Error("Source de notification inconnue.")
    if cursor.rowcount != 1:
        raise V75Error("Notification introuvable ou déjà lue.")
    return True


def mark_all_notifications_read(conn, user, ip="", now=None):
    """Marque toutes les notifications de l'utilisateur comme lues."""
    _require(conn, user, "notifications.center.use", now)
    stamp = iso(_moment(now))
    count = conn.execute(
        "UPDATE v75_notifications SET status = 'lue', read_at = ?"
        " WHERE user_id = ? AND status IN ('envoyee', 'differee')",
        (stamp, user.id)).rowcount
    if _table_exists(conn, "notifications"):
        count += conn.execute(
            "UPDATE notifications SET read_at = ?"
            " WHERE user_id = ? AND read_at IS NULL",
            (stamp, user.id)).rowcount
    _audit(conn, user, "v75.notifications.tout_lu",
           f"nombre={count}", ip)
    return count


def generate_daily_digest(conn, user, day="", ip="", now=None):
    """Résumé quotidien idempotent : un seul par jour et par compte,
    agrège la file « résumé » (compteurs par catégorie + titres du
    destinataire, bornés), marque les sources comme résumées."""
    _require(conn, user, "notifications.center.use", now)
    moment = _moment(now)
    day = _clean(day, 10) or moment.date().isoformat()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", day):
        raise V75Error("Jour du résumé invalide (AAAA-MM-JJ).")
    existing = _row(conn, "SELECT * FROM v75_digests"
                          " WHERE user_id = ? AND day = ?",
                    (user.id, day))
    if existing:
        return {**existing, "created": False}
    pending = _rows(conn,
                    "SELECT * FROM v75_notifications"
                    " WHERE user_id = ?"
                    " AND status = 'en_attente_resume'"
                    " AND substr(created_at, 1, 10) <= ?"
                    " ORDER BY id LIMIT 200", (user.id, day))
    if not pending:
        return None
    counts = {}
    for item in pending:
        counts[item["category"]] = counts.get(item["category"], 0) + 1
    lines = [f"{NOTIF_CATEGORIES[c]} : {n}"
             for c, n in sorted(counts.items())]
    lines += [f"- {item['title']}" for item in pending[:50]]
    cursor = conn.execute(
        "INSERT INTO v75_notifications(user_id, category, channel,"
        " status, title, body, link, created_at)"
        " VALUES (?, 'general', 'interne', 'envoyee', ?, ?,"
        " '/v75/notifications', ?)",
        (user.id,
         f"Résumé quotidien du {day} — {len(pending)} "
         "notification(s)",
         "\n".join(lines)[:MAX_BODY], iso(moment)))
    notification_id = cursor.lastrowid
    cursor = conn.execute(
        "INSERT INTO v75_digests(user_id, day, notification_id,"
        " item_count, created_at) VALUES (?, ?, ?, ?, ?)",
        (user.id, day, notification_id, len(pending), iso(moment)))
    digest_id = cursor.lastrowid
    conn.executemany(
        "UPDATE v75_notifications SET status = 'resumee',"
        " digest_id = ? WHERE id = ?",
        [(digest_id, item["id"]) for item in pending])
    _audit(conn, user, "v75.notifications.resume",
           f"jour={day} nombre={len(pending)}", ip)
    return {"id": digest_id, "user_id": user.id, "day": day,
            "notification_id": notification_id,
            "item_count": len(pending), "created": True}



def run_notification_maintenance(conn, now=None):
    """À brancher sur l'ordonnanceur V7.0 par le coordinateur
    (job horaire) : libère les notifications différées échues et
    génère le résumé quotidien des comptes dont l'heure locale
    choisie (``digest_hour`` + décalage) est atteinte et qui ont
    une file « résumé » non vide. Idempotent (un résumé par jour).
    Aucun acteur : fonction système, audit par compte concerné."""
    moment = _moment(now)
    released = release_deferred_notifications(conn, None, moment)
    digests = 0
    if _table_exists(conn, "users"):
        candidates = _rows(
            conn,
            "SELECT DISTINCT n.user_id FROM v75_notifications n"
            " JOIN users u ON u.id = n.user_id AND u.is_active = 1"
            " WHERE n.status = 'en_attente_resume' LIMIT 200")
        for candidate in candidates:
            user_id = candidate["user_id"]
            settings = _notif_settings(conn, user_id)
            local = moment + timedelta(
                minutes=int(settings["utc_offset_minutes"]))
            if local.hour < int(settings["digest_hour"]):
                continue
            row = _row(conn, "SELECT username, role FROM users"
                             " WHERE id = ?", (user_id,))
            actor = type("Actor", (), {
                "id": user_id, "username": row["username"],
                "role": row["role"], "is_active": True,
                "can": lambda self, perm: perm in
                role_permissions(self.role)})()
            digest = generate_daily_digest(
                conn, actor, day=local.date().isoformat(),
                ip="ordonnanceur", now=moment)
            if digest and digest["created"]:
                digests += 1
    return {"released": released, "digests": digests}

# --------------------------------------------- 2. versions de documents
def _rich_tables(conn):
    if not (_table_exists(conn, "v55_rich_documents")
            and _table_exists(conn, "v55_rich_document_versions")):
        raise V75Error("Documents riches V5.5 indisponibles : "
                       "schéma v55_* absent.")


def _accessible_document(conn, user, document_id):
    _rich_tables(conn)
    row = _row(conn,
               "SELECT d.*, u.display_name AS owner_name"
               " FROM v55_rich_documents d"
               " JOIN users u ON u.id = d.owner_id"
               " WHERE d.id = ? AND (d.owner_id = ?"
               " OR d.visibility = 'partagé')",
               (_bounded_int(document_id, 0, 0, 10 ** 9), user.id))
    if row is None:
        raise V75Error("Document introuvable ou privé.")
    row["is_owner"] = row["owner_id"] == user.id
    return row


def list_versionable_documents(conn, user, limit=100, now=None):
    """Documents versionnés visibles : les siens et les partagés."""
    _require(conn, user, "docversions.view", now)
    _rich_tables(conn)
    return _rows(conn,
                 "SELECT d.id, d.owner_id, d.title, d.visibility,"
                 " d.version, d.updated_at,"
                 " u.display_name AS owner_name,"
                 " (SELECT COUNT(*) FROM v55_rich_document_versions v"
                 "  WHERE v.document_id = d.id) AS versions"
                 " FROM v55_rich_documents d"
                 " JOIN users u ON u.id = d.owner_id"
                 " WHERE d.owner_id = ? OR d.visibility = 'partagé'"
                 " ORDER BY d.updated_at DESC, d.id DESC LIMIT ?",
                 (user.id, _bounded_int(limit, 100, 1, MAX_LIST)))


def list_document_versions(conn, user, document_id, now=None):
    """Versions d'un document visible, récentes d'abord, sans le corps."""
    _require(conn, user, "docversions.view", now)
    document = _accessible_document(conn, user, document_id)
    versions = _rows(conn,
                     "SELECT id, version, title, created_at,"
                     " created_by, length(body_md) AS body_chars"
                     " FROM v55_rich_document_versions"
                     " WHERE document_id = ?"
                     " ORDER BY version DESC LIMIT 100",
                     (document["id"],))
    return {"document": {k: document[k] for k in
                         ("id", "title", "visibility", "version",
                          "owner_name", "is_owner", "updated_at")},
            "versions": versions}


def diff_lines(old_text, new_text, max_lines=MAX_DIFF_LINES):
    """Comparaison ligne à ligne pure et bornée (difflib).

    Retourne lignes typées egal/ajout/suppression avec numéros des
    deux côtés ; l'échappement HTML appartient à la vue.
    """
    old_lines = str(old_text or "").splitlines()
    new_lines = str(new_text or "").splitlines()
    truncated = len(old_lines) > max_lines \
        or len(new_lines) > max_lines
    old_lines, new_lines = old_lines[:max_lines], new_lines[:max_lines]
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines,
                                      autojunk=False)
    lines, additions, deletions, unchanged = [], 0, 0, 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                lines.append({"type": "egal",
                              "old_no": i1 + offset + 1,
                              "new_no": j1 + offset + 1,
                              "text": old_lines[i1 + offset]})
                unchanged += 1
        if tag in ("delete", "replace"):
            for index in range(i1, i2):
                lines.append({"type": "suppression",
                              "old_no": index + 1, "new_no": None,
                              "text": old_lines[index]})
                deletions += 1
        if tag in ("insert", "replace"):
            for index in range(j1, j2):
                lines.append({"type": "ajout", "old_no": None,
                              "new_no": index + 1,
                              "text": new_lines[index]})
                additions += 1
    return {"lines": lines[:2 * max_lines],
            "additions": additions, "deletions": deletions,
            "unchanged": unchanged, "truncated": truncated}


def _version_row(conn, document_id, version):
    row = _row(conn,
               "SELECT * FROM v55_rich_document_versions"
               " WHERE document_id = ? AND version = ?",
               (document_id,
                _bounded_int(version, 0, 0, 10 ** 9)))
    if row is None:
        raise V75Error("Version introuvable pour ce document.")
    return row


def diff_document_versions(conn, user, document_id, old_version,
                           new_version, now=None):
    """Compare deux versions d'un document visible, ligne à ligne."""
    _require(conn, user, "docversions.view", now)
    document = _accessible_document(conn, user, document_id)
    old = _version_row(conn, document["id"], old_version)
    new = _version_row(conn, document["id"], new_version)
    result = diff_lines(old["body_md"], new["body_md"])
    result.update({
        "document_id": document["id"],
        "document_title": document["title"],
        "is_owner": document["is_owner"],
        "old_version": old["version"], "new_version": new["version"],
        "old_title": old["title"], "new_title": new["title"],
        "title_changed": old["title"] != new["title"]})
    return result


def restore_document_version(conn, user, document_id, version,
                             ip="", now=None):
    """Restauration propriétaire : crée une NOUVELLE version au
    contenu restauré, l'historique n'est jamais effacé."""
    _require(conn, user, "docversions.restore", now)
    document = _accessible_document(conn, user, document_id)
    if not document["is_owner"]:
        raise V75Error("Seul le propriétaire peut restaurer une "
                       "version.")
    source = _version_row(conn, document["id"], version)
    if source["version"] == document["version"]:
        raise V75Error("Cette version est déjà la version actuelle.")
    new_version = int(document["version"]) + 1
    stamp = iso(_moment(now))
    cursor = conn.execute(
        "UPDATE v55_rich_documents SET title = ?, body_md = ?,"
        " version = ?, updated_at = ? WHERE id = ? AND version = ?",
        (source["title"], source["body_md"], new_version, stamp,
         document["id"], document["version"]))
    if cursor.rowcount != 1:
        raise V75Error("Document modifié entre-temps : rechargez, "
                       "s'il vous plaît.")
    conn.execute(
        "INSERT INTO v55_rich_document_versions(document_id,"
        " version, title, body_md, created_at, created_by)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (document["id"], new_version, source["title"],
         source["body_md"], stamp, user.username))
    fields = []
    if source["title"] != document["title"]:
        fields.append("titre")
    if source["body_md"] != document["body_md"]:
        fields.append("texte")
    _record_change(conn, user, "document", document["id"],
                   "restauration_version", fields or ["version"],
                   now)
    _audit(conn, user, "v75.document.version_restauree",
           f"document={document['id']} de_v{source['version']} "
           f"vers_v{new_version}", ip)
    return {"document_id": document["id"],
            "restored_version": source["version"],
            "new_version": new_version}


# ------------------------------------------------------ 3. modèles
def extract_variables(body):
    """Variables ``{{nom}}`` validées, dans l'ordre d'apparition.

    Toute accolade mal formée (``{{Nom}}``, ``{{ }}``, ``{{a-b}}``,
    accolade orpheline) est refusée plutôt qu'ignorée.
    """
    text = str(body or "")
    variables = []
    for match in _VAR_RE.finditer(text):
        if match.group(1) not in variables:
            variables.append(match.group(1))
    residue = _VAR_RE.sub("", text)
    if "{{" in residue or "}}" in residue:
        raise V75Error("Variable mal formée : utilisez {{nom}} en "
                       "minuscules, lettres, chiffres et _.")
    if len(variables) > MAX_TEMPLATE_VARS:
        raise V75Error(f"Trop de variables (maximum "
                       f"{MAX_TEMPLATE_VARS}).")
    return variables


def render_template_text(body, values):
    """Rendu pur : toutes les variables requises, valeurs bornées,
    aucune variable imbriquée dans une valeur."""
    variables = extract_variables(body)
    values = values or {}
    missing = [v for v in variables
               if not _clean(values.get(v), MAX_VAR_VALUE)]
    if missing:
        raise V75Error("Variables manquantes : "
                       + ", ".join(missing) + ".")
    rendered = str(body or "")
    for variable in variables:
        value = _clean(values.get(variable), MAX_VAR_VALUE)
        if "{{" in value or "}}" in value:
            raise V75Error("Une valeur ne peut pas contenir de "
                           "variable {{...}}.")
        rendered = re.sub(
            r"\{\{\s*" + re.escape(variable) + r"\s*\}\}",
            lambda _m, v=value: v, rendered)
    return rendered[:MAX_TEMPLATE_BODY]


def _validate_template(kind, name, body, visibility):
    if kind not in TEMPLATE_KINDS:
        raise V75Error("Type de modèle inconnu (document ou décret).")
    name = _clean(name, 160)
    if not name:
        raise V75Error("Le nom du modèle est obligatoire.")
    body = str(body or "")[:MAX_TEMPLATE_BODY]
    if not body.strip():
        raise V75Error("Le corps du modèle est obligatoire.")
    if visibility not in ("privé", "partagé"):
        raise V75Error("Visibilité inconnue (privé ou partagé).")
    return name, body, extract_variables(body)


def create_template(conn, user, kind, name, body,
                    visibility="privé", ip="", now=None):
    """Crée un modèle validé pour l'utilisateur, puis le relit."""
    _require(conn, user, "templates.use", now)
    name, body, variables = _validate_template(kind, name, body,
                                               visibility)
    count = _row(conn, "SELECT COUNT(*) AS n FROM v75_templates"
                       " WHERE owner_id = ?", (user.id,))["n"]
    if count >= MAX_TEMPLATES_PER_USER:
        raise V75Error("Nombre maximal de modèles atteint.")
    stamp = iso(_moment(now))
    try:
        cursor = conn.execute(
            "INSERT INTO v75_templates(owner_id, kind, name, body,"
            " variables_json, visibility, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user.id, kind, name, body, json.dumps(variables),
             visibility, stamp, stamp))
    except sqlite3.IntegrityError:
        raise V75Error("Un modèle du même nom et du même type "
                       "existe déjà.") from None
    template_id = cursor.lastrowid
    _record_change(conn, user, "modele", template_id, "creation",
                   ["kind", "name", "visibility", "texte"], now)
    _audit(conn, user, "v75.modele.cree",
           f"modele={template_id} type={kind} "
           f"variables={len(variables)}", ip)
    return get_template(conn, user, template_id, now)


def _template_dict(row, user):
    template = dict(row)
    try:
        template["variables"] = json.loads(
            template.pop("variables_json") or "[]")
    except (ValueError, TypeError):
        template["variables"] = extract_variables(template["body"])
    template["is_owner"] = template["owner_id"] == user.id
    return template


def list_templates(conn, user, kind="", limit=100, now=None):
    """Modèles visibles : les siens et les partagés, filtrables par type."""
    _require(conn, user, "templates.use", now)
    if kind and kind not in TEMPLATE_KINDS:
        raise V75Error("Type de modèle inconnu.")
    where = "(t.owner_id = ? OR t.visibility = 'partagé')"
    params = [user.id]
    if kind:
        where += " AND t.kind = ?"
        params.append(kind)
    rows = _rows(conn,
                 "SELECT t.*, u.display_name AS owner_name"
                 " FROM v75_templates t"
                 " JOIN users u ON u.id = t.owner_id WHERE " + where +
                 " ORDER BY t.updated_at DESC, t.id DESC LIMIT ?",
                 (*params, _bounded_int(limit, 100, 1, MAX_LIST)))
    return [_template_dict(r, user) for r in rows]


def get_template(conn, user, template_id, now=None):
    """Relit un modèle visible ; introuvable et privé se confondent."""
    _require(conn, user, "templates.use", now)
    row = _row(conn,
               "SELECT t.*, u.display_name AS owner_name"
               " FROM v75_templates t"
               " JOIN users u ON u.id = t.owner_id"
               " WHERE t.id = ? AND (t.owner_id = ?"
               " OR t.visibility = 'partagé')",
               (_bounded_int(template_id, 0, 0, 10 ** 9), user.id))
    if row is None:
        raise V75Error("Modèle introuvable ou privé.")
    return _template_dict(row, user)


def update_template(conn, user, template_id, kind, name, body,
                    visibility="privé", ip="", now=None):
    """Modifie un modèle (propriétaire ou gestion), puis le relit."""
    _require(conn, user, "templates.use", now)
    current = get_template(conn, user, template_id, now)
    if not current["is_owner"] and not can_effective(
            conn, user, "templates.manage", now):
        raise V75Error("Seul le propriétaire peut modifier ce modèle.")
    name, body, variables = _validate_template(kind, name, body,
                                               visibility)
    try:
        conn.execute(
            "UPDATE v75_templates SET kind = ?, name = ?, body = ?,"
            " variables_json = ?, visibility = ?, updated_at = ?"
            " WHERE id = ?",
            (kind, name, body, json.dumps(variables), visibility,
             iso(_moment(now)), current["id"]))
    except sqlite3.IntegrityError:
        raise V75Error("Un modèle du même nom et du même type "
                       "existe déjà.") from None
    fields = [f for f, changed in (
        ("kind", kind != current["kind"]),
        ("name", name != current["name"]),
        ("visibility", visibility != current["visibility"]),
        ("texte", body != current["body"])) if changed]
    _record_change(conn, user, "modele", current["id"],
                   "modification", fields, now)
    _audit(conn, user, "v75.modele.modifie",
           f"modele={current['id']} type={kind}", ip)
    return get_template(conn, user, current["id"], now)


def delete_template(conn, user, template_id, ip="", now=None):
    """Supprime un modèle (propriétaire ou gestion), journalisé."""
    _require(conn, user, "templates.use", now)
    current = get_template(conn, user, template_id, now)
    if not current["is_owner"] and not can_effective(
            conn, user, "templates.manage", now):
        raise V75Error("Seul le propriétaire peut supprimer ce "
                       "modèle.")
    conn.execute("DELETE FROM v75_templates WHERE id = ?",
                 (current["id"],))
    _record_change(conn, user, "modele", current["id"],
                   "suppression", [], now)
    _audit(conn, user, "v75.modele.supprime",
           f"modele={current['id']}", ip)
    return True


def preview_template(conn, user, template_id, values, now=None):
    """Aperçu sans aucune écriture."""
    template = get_template(conn, user, template_id, now)
    return {"template_id": template["id"], "kind": template["kind"],
            "name": template["name"],
            "rendered": render_template_text(template["body"],
                                             values)}


def generate_from_template(conn, user, template_id, values,
                           title="", recipient="", ip="", now=None):
    """Génération réelle : document riche versionné, ou décret
    officiel numéroté si le modèle est un décret et que l'acteur
    détient ``official.manage`` (jamais délégable)."""
    template = get_template(conn, user, template_id, now)
    rendered = render_template_text(template["body"], values)
    title = _clean(title, MAX_TITLE) or template["name"]
    moment = _moment(now)
    stamp = iso(moment)
    if template["kind"] == "decret":
        _require(conn, user, "official.manage", now)
        if not _table_exists(conn, "official_documents"):
            raise V75Error("Documents officiels indisponibles.")
        year = moment.year
        seq = int(_row(conn,
                       "SELECT COALESCE(MAX(seq), 0) AS n"
                       " FROM official_documents"
                       " WHERE kind = 'decret' AND year = ?",
                       (year,))["n"]) + 1
        number = f"DEC-{year}-{seq:03d}"
        cursor = conn.execute(
            "INSERT INTO official_documents(kind, number, year, seq,"
            " title, recipient, body, created_at, created_by)"
            " VALUES ('decret', ?, ?, ?, ?, ?, ?, ?, ?)",
            (number, year, seq, title, _clean(recipient, 200),
             rendered, stamp, user.username))
        generated = {"kind": "decret", "id": cursor.lastrowid,
                     "number": number, "title": title}
        _record_change(conn, user, "decret", generated["id"],
                       "generation_modele",
                       ["number", "title", "recipient", "texte"],
                       now)
    else:
        _rich_tables(conn)
        cursor = conn.execute(
            "INSERT INTO v55_rich_documents(owner_id, title,"
            " body_md, visibility, version, created_at, updated_at)"
            " VALUES (?, ?, ?, 'privé', 1, ?, ?)",
            (user.id, title, rendered, stamp, stamp))
        document_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO v55_rich_document_versions(document_id,"
            " version, title, body_md, created_at, created_by)"
            " VALUES (?, 1, ?, ?, ?, ?)",
            (document_id, title, rendered, stamp, user.username))
        generated = {"kind": "document", "id": document_id,
                     "number": "", "title": title}
        _record_change(conn, user, "document", document_id,
                       "generation_modele", ["title", "texte"], now)
    _audit(conn, user, "v75.modele.genere",
           f"modele={template['id']} type={template['kind']} "
           f"genere={generated['id']}", ip)
    dispatch_notification(
        conn, user.id, "documents",
        "Document généré depuis un modèle",
        f"Type : {template['kind']}.", "/v75/modeles", now=now)
    return generated


# ------------------------------------------------ 4. signatures multiples
def _official_hash(row):
    material = "\x1f".join((row.get("number", ""), row.get("title", ""),
                            row.get("recipient", ""),
                            row.get("body", "")))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def list_official_documents(conn, user, limit=100, now=None):
    """Documents officiels récents, pour ouvrir un circuit de signature."""
    _require(conn, user, "signatures.view", now)
    if not _table_exists(conn, "official_documents"):
        return []
    return _rows(conn,
                 "SELECT id, kind, number, title, created_at,"
                 " created_by FROM official_documents"
                 " ORDER BY id DESC LIMIT ?",
                 (_bounded_int(limit, 100, 1, MAX_LIST),))


def list_active_users(conn, user, now=None):
    """Annuaire minimal pour formulaires (aucune donnée sensible)."""
    if user is None or not getattr(user, "is_active", False):
        raise V75Error("Session inactive.")
    if not (can_effective(conn, user, "signatures.view", now)
            or can_effective(conn, user, "delegations.view", now)):
        raise V75Error("Votre rôle ne vous autorise pas cette action.")
    return _rows(conn,
                 "SELECT id, username, display_name, role FROM users"
                 " WHERE is_active = 1 ORDER BY role, username"
                 " LIMIT 200")


def create_signature_circuit(conn, user, official_document_id,
                             signer_ids, ip="", now=None):
    """Circuit ordonné : le premier signataire passe « en_cours »,
    les suivants attendent leur tour. Un seul circuit actif par
    document officiel."""
    _require(conn, user, "signatures.create", now)
    if not _table_exists(conn, "official_documents"):
        raise V75Error("Documents officiels indisponibles.")
    document = _row(conn, "SELECT * FROM official_documents"
                          " WHERE id = ?",
                    (_bounded_int(official_document_id, 0, 0,
                                  10 ** 9),))
    if document is None:
        raise V75Error("Document officiel introuvable.")
    # POURQUOI refuser chaîne et booléens : « 12 » itéré donnerait
    # les signataires 1 et 2, True vaudrait le compte 1, et
    # int(infini) lèverait OverflowError au lieu de l'erreur métier.
    if isinstance(signer_ids, (str, bytes)):
        raise V75Error("Liste de signataires invalide.")
    raw_signers = list(signer_ids or ())
    if any(isinstance(s, bool) for s in raw_signers):
        raise V75Error("Liste de signataires invalide.")
    try:
        signers = [int(s) for s in raw_signers]
    except (TypeError, ValueError, OverflowError):
        raise V75Error("Liste de signataires invalide.") from None
    signers = list(dict.fromkeys(signers))
    if not signers or len(signers) > MAX_SIGNERS:
        raise V75Error(f"Indiquez de 1 à {MAX_SIGNERS} signataires.")
    for signer_id in signers:
        signer = _row(conn, "SELECT id, is_active FROM users"
                            " WHERE id = ?", (signer_id,))
        if signer is None or not signer["is_active"]:
            raise V75Error("Un signataire est introuvable ou inactif.")
    active = _row(conn,
                  "SELECT id FROM v75_signature_circuits"
                  " WHERE official_document_id = ?"
                  " AND status = 'en_cours'", (document["id"],))
    if active:
        raise V75Error("Un circuit de signature est déjà en cours "
                       "pour ce document.")
    stamp = iso(_moment(now))
    cursor = conn.execute(
        "INSERT INTO v75_signature_circuits(official_document_id,"
        " document_number, document_hash, status, created_by,"
        " created_at) VALUES (?, ?, ?, 'en_cours', ?, ?)",
        (document["id"], document["number"],
         _official_hash(document), user.id, stamp))
    circuit_id = cursor.lastrowid
    for position, signer_id in enumerate(signers, start=1):
        conn.execute(
            "INSERT INTO v75_signature_steps(circuit_id, position,"
            " signer_id, status) VALUES (?, ?, ?, ?)",
            (circuit_id, position, signer_id,
             "en_cours" if position == 1 else "en_attente"))
    _record_change(conn, user, "circuit_signature", circuit_id,
                   "creation", ["document", "signataires"], now)
    _audit(conn, user, "v75.signature.circuit_cree",
           f"circuit={circuit_id} document={document['id']} "
           f"signataires={len(signers)}", ip)
    dispatch_notification(
        conn, signers[0], "signatures",
        "Votre signature est attendue",
        f"Document officiel {document['number']}, étape 1 sur "
        f"{len(signers)}.", f"/v75/signatures/{circuit_id}", now=now)
    return get_signature_circuit(conn, user, circuit_id, now)


def _circuit_visible(conn, user, circuit, now=None):
    if circuit["created_by"] == user.id or can_effective(
            conn, user, "signatures.manage", now):
        return True
    return _row(conn,
                "SELECT id FROM v75_signature_steps"
                " WHERE circuit_id = ? AND signer_id = ?",
                (circuit["id"], user.id)) is not None


def get_signature_circuit(conn, user, circuit_id, now=None):
    """Relit un circuit visible, avec ses étapes dans l'ordre."""
    _require(conn, user, "signatures.view", now)
    circuit = _row(conn,
                   "SELECT c.*, d.title AS document_title,"
                   " u.display_name AS creator_name"
                   " FROM v75_signature_circuits c"
                   " LEFT JOIN official_documents d"
                   "  ON d.id = c.official_document_id"
                   " JOIN users u ON u.id = c.created_by"
                   " WHERE c.id = ?",
                   (_bounded_int(circuit_id, 0, 0, 10 ** 9),))
    if circuit is None or not _circuit_visible(conn, user, circuit,
                                               now):
        raise V75Error("Circuit de signature introuvable.")
    circuit["steps"] = _rows(
        conn,
        "SELECT s.*, u.username, u.display_name, u.role"
        " FROM v75_signature_steps s JOIN users u"
        "  ON u.id = s.signer_id WHERE s.circuit_id = ?"
        " ORDER BY s.position", (circuit["id"],))
    circuit["current_step"] = next(
        (s for s in circuit["steps"] if s["status"] == "en_cours"),
        None)
    circuit["can_act"] = bool(
        circuit["status"] == "en_cours" and circuit["current_step"]
        and circuit["current_step"]["signer_id"] == user.id)
    circuit["can_cancel"] = circuit["status"] == "en_cours" and (
        circuit["created_by"] == user.id or can_effective(
            conn, user, "signatures.manage", now))
    return circuit


def list_signature_circuits(conn, user, limit=100, now=None):
    """Circuits créés par moi, où je signe, ou tous si gestion."""
    _require(conn, user, "signatures.view", now)
    if can_effective(conn, user, "signatures.manage", now):
        where, params = "1 = 1", ()
    else:
        where = ("(c.created_by = ? OR EXISTS (SELECT 1 FROM"
                 " v75_signature_steps s WHERE s.circuit_id = c.id"
                 " AND s.signer_id = ?))")
        params = (user.id, user.id)
    rows = _rows(conn,
                 "SELECT c.*, d.title AS document_title,"
                 " (SELECT COUNT(*) FROM v75_signature_steps s"
                 "  WHERE s.circuit_id = c.id) AS steps_total,"
                 " (SELECT COUNT(*) FROM v75_signature_steps s"
                 "  WHERE s.circuit_id = c.id"
                 "  AND s.status = 'signe') AS steps_signed"
                 " FROM v75_signature_circuits c"
                 " LEFT JOIN official_documents d"
                 "  ON d.id = c.official_document_id WHERE " + where +
                 " ORDER BY c.id DESC LIMIT ?",
                 (*params, _bounded_int(limit, 100, 1, MAX_LIST)))
    return rows


def _current_step_for(conn, user, circuit_id, now=None):
    circuit = get_signature_circuit(conn, user, circuit_id, now)
    if circuit["status"] != "en_cours":
        raise V75Error("Ce circuit n'est plus en cours.")
    step = circuit["current_step"]
    if step is None or step["signer_id"] != user.id:
        raise V75Error("Ce n'est pas votre tour de signer : les "
                       "signataires agissent dans l'ordre.")
    return circuit, step


def sign_circuit_step(conn, user, circuit_id, ip="", now=None):
    """Signe l'étape en cours si le document n'a pas changé."""
    _require(conn, user, "signatures.sign", now)
    circuit, step = _current_step_for(conn, user, circuit_id, now)
    document = _row(conn, "SELECT * FROM official_documents"
                          " WHERE id = ?",
                    (circuit["official_document_id"],))
    if document is None or _official_hash(document) \
            != circuit["document_hash"]:
        raise V75Error("Le document officiel a été modifié depuis "
                       "l'ouverture du circuit : signature bloquée, "
                       "ouvrez un nouveau circuit.")
    stamp = iso(_moment(now))
    cursor = conn.execute(
        "UPDATE v75_signature_steps SET status = 'signe',"
        " signed_at = ? WHERE id = ? AND status = 'en_cours'",
        (stamp, step["id"]))
    if cursor.rowcount != 1:
        raise V75Error("Étape déjà traitée : rechargez.")
    following = _row(conn,
                     "SELECT * FROM v75_signature_steps"
                     " WHERE circuit_id = ? AND status = 'en_attente'"
                     " ORDER BY position LIMIT 1", (circuit["id"],))
    if following:
        conn.execute(
            "UPDATE v75_signature_steps SET status = 'en_cours'"
            " WHERE id = ?", (following["id"],))
        dispatch_notification(
            conn, following["signer_id"], "signatures",
            "Votre signature est attendue",
            f"Document officiel {circuit['document_number']}, "
            f"étape {following['position']}.",
            f"/v75/signatures/{circuit['id']}", now=now)
        completed = False
    else:
        conn.execute(
            "UPDATE v75_signature_circuits SET status = 'termine',"
            " completed_at = ? WHERE id = ?",
            (stamp, circuit["id"]))
        dispatch_notification(
            conn, circuit["created_by"], "signatures",
            "Circuit de signature terminé",
            f"Document officiel {circuit['document_number']} : "
            "toutes les signatures sont recueillies.",
            f"/v75/signatures/{circuit['id']}", now=now)
        completed = True
    _record_change(conn, user, "circuit_signature", circuit["id"],
                   "signature", ["etape", "statut"], now)
    _audit(conn, user, "v75.signature.signe",
           f"circuit={circuit['id']} etape={step['position']} "
           f"termine={1 if completed else 0}", ip)
    return get_signature_circuit(conn, user, circuit["id"], now)


def refuse_circuit_step(conn, user, circuit_id, reason, ip="",
                        now=None):
    """Refus motivé : motif obligatoire, visible des participants,
    jamais journalisé dans l'audit."""
    _require(conn, user, "signatures.sign", now)
    reason = _clean(reason, 1000)
    if len(reason) < 3:
        raise V75Error("Le refus doit être motivé (3 caractères "
                       "minimum).")
    circuit, step = _current_step_for(conn, user, circuit_id, now)
    stamp = iso(_moment(now))
    conn.execute(
        "UPDATE v75_signature_steps SET status = 'refuse',"
        " signed_at = ?, refusal_reason = ? WHERE id = ?"
        " AND status = 'en_cours'", (stamp, reason, step["id"]))
    conn.execute(
        "UPDATE v75_signature_steps SET status = 'ignore'"
        " WHERE circuit_id = ? AND status IN ('en_attente',"
        " 'en_cours')", (circuit["id"],))
    conn.execute(
        "UPDATE v75_signature_circuits SET status = 'refuse',"
        " completed_at = ? WHERE id = ?", (stamp, circuit["id"]))
    _record_change(conn, user, "circuit_signature", circuit["id"],
                   "refus", ["etape", "statut"], now)
    _audit(conn, user, "v75.signature.refuse",
           f"circuit={circuit['id']} etape={step['position']}", ip)
    dispatch_notification(
        conn, circuit["created_by"], "signatures",
        "Circuit de signature refusé",
        f"Document officiel {circuit['document_number']} : refus à "
        f"l'étape {step['position']} (motif dans le circuit).",
        f"/v75/signatures/{circuit['id']}", now=now)
    return get_signature_circuit(conn, user, circuit["id"], now)


def cancel_signature_circuit(conn, user, circuit_id, ip="", now=None):
    """Annule un circuit (créateur ou gestion des signatures)."""
    _require(conn, user, "signatures.view", now)
    circuit = get_signature_circuit(conn, user, circuit_id, now)
    if not circuit["can_cancel"]:
        raise V75Error("Seul le créateur du circuit (ou la gestion "
                       "des signatures) peut l'annuler.")
    stamp = iso(_moment(now))
    conn.execute(
        "UPDATE v75_signature_steps SET status = 'ignore'"
        " WHERE circuit_id = ? AND status IN ('en_attente',"
        " 'en_cours')", (circuit["id"],))
    conn.execute(
        "UPDATE v75_signature_circuits SET status = 'annule',"
        " completed_at = ? WHERE id = ?", (stamp, circuit["id"]))
    _record_change(conn, user, "circuit_signature", circuit["id"],
                   "annulation", ["statut"], now)
    _audit(conn, user, "v75.signature.annule",
           f"circuit={circuit['id']}", ip)
    return get_signature_circuit(conn, user, circuit["id"], now)


# ------------------------------------------------ 5. délégations
def create_delegation(conn, user, grantee_id, permission, hours,
                      reason="", ip="", now=None):
    """Délégation temporaire bornée. Garde-fous cumulatifs :
    permission détenue par le rôle du délégant (aucune chaîne),
    jamais sensible, jamais vers l'EMPEREUR ni soi-même,
    1 h à 30 jours, pas de doublon actif."""
    _require(conn, user, "delegations.create", now)
    permission = _clean(permission, 80)
    if not _PERMISSION_RE.match(permission):
        raise V75Error("Permission invalide.")
    if permission in NEVER_DELEGABLE:
        raise V75Error("Cette permission ne peut jamais être "
                       "déléguée.")
    if permission not in role_permissions(user.role):
        raise V75Error("Vous ne pouvez déléguer qu'une permission "
                       "que votre rôle détient déjà (aucune "
                       "élévation, aucune chaîne).")
    # POURQUOI booléen/infini refusés : True vaudrait 1 heure et
    # int(infini) lève OverflowError, pas l'erreur métier (même
    # règle que create_delegation80).
    if isinstance(hours, bool):
        raise V75Error("Durée invalide (en heures).")
    try:
        hours = int(hours)
    except (TypeError, ValueError, OverflowError):
        raise V75Error("Durée invalide (en heures).") from None
    if not 1 <= hours <= MAX_DELEGATION_HOURS:
        raise V75Error(f"Durée bornée : de 1 heure à "
                       f"{MAX_DELEGATION_HOURS} heures (30 jours).")
    grantee_id = _bounded_int(grantee_id, 0, 0, 10 ** 9)
    if grantee_id == user.id:
        raise V75Error("Vous ne pouvez pas vous déléguer une "
                       "permission à vous-même.")
    grantee = _row(conn, "SELECT id, role, is_active FROM users"
                         " WHERE id = ?", (grantee_id,))
    if grantee is None or not grantee["is_active"]:
        raise V75Error("Bénéficiaire introuvable ou inactif.")
    if grantee["role"] == "EMPEREUR":
        raise V75Error("Aucune délégation vers le compte EMPEREUR.")
    if permission in role_permissions(grantee["role"]):
        raise V75Error("Le bénéficiaire détient déjà cette "
                       "permission par son rôle.")
    moment = _moment(now)
    stamp, expires = iso(moment), iso(moment + timedelta(hours=hours))
    duplicate = _row(conn,
                     "SELECT id FROM v75_delegations"
                     " WHERE grantor_id = ? AND grantee_id = ?"
                     " AND permission = ? AND revoked_at = ''"
                     " AND expires_at > ?",
                     (user.id, grantee_id, permission, stamp))
    if duplicate:
        raise V75Error("Une délégation active identique existe déjà :"
                       " révoquez-la avant d'en créer une autre.")
    cursor = conn.execute(
        "INSERT INTO v75_delegations(grantor_id, grantee_id,"
        " permission, reason, starts_at, expires_at, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user.id, grantee_id, permission, _clean(reason, 300),
         stamp, expires, stamp))
    delegation_id = cursor.lastrowid
    _record_change(conn, user, "delegation", delegation_id,
                   "creation",
                   ["beneficiaire", "permission", "expires_at"], now)
    _audit(conn, user, "v75.delegation.creee",
           f"delegation={delegation_id} beneficiaire={grantee_id} "
           f"permission={permission} heures={hours}", ip)
    dispatch_notification(
        conn, grantee_id, "delegations",
        "Permission temporaire reçue",
        f"« {permission} » jusqu'au {expires[:16].replace('T', ' ')}"
        " (UTC).", "/v75/delegations", now=now)
    return _delegation_row(conn, delegation_id, moment)


def _delegation_row(conn, delegation_id, moment=None):
    row = _row(conn,
               "SELECT d.*, g.username AS grantor_name,"
               " b.username AS grantee_name, b.role AS grantee_role"
               " FROM v75_delegations d"
               " JOIN users g ON g.id = d.grantor_id"
               " JOIN users b ON b.id = d.grantee_id WHERE d.id = ?",
               (delegation_id,))
    if row:
        stamp = iso(_moment(moment))
        row["state"] = "revoquee" if row["revoked_at"] else (
            "expiree" if row["expires_at"] <= stamp else "active")
    return row


def list_delegations(conn, user, limit=100, now=None):
    """Délégations données et reçues ; toutes si
    ``delegations.manage`` (EMPEREUR)."""
    _require(conn, user, "delegations.view", now)
    if can_effective(conn, user, "delegations.manage", now):
        where, params = "1 = 1", ()
    else:
        where = "(d.grantor_id = ? OR d.grantee_id = ?)"
        params = (user.id, user.id)
    rows = _rows(conn,
                 "SELECT d.id FROM v75_delegations d WHERE " + where +
                 " ORDER BY d.id DESC LIMIT ?",
                 (*params, _bounded_int(limit, 100, 1, MAX_LIST)))
    moment = _moment(now)
    return [_delegation_row(conn, r["id"], moment) for r in rows]


def revoke_delegation(conn, user, delegation_id, ip="", now=None):
    """Révoque une délégation active (délégant ou EMPEREUR)."""
    _require(conn, user, "delegations.view", now)
    row = _delegation_row(
        conn, _bounded_int(delegation_id, 0, 0, 10 ** 9), now)
    if row is None:
        raise V75Error("Délégation introuvable.")
    if row["grantor_id"] != user.id and not can_effective(
            conn, user, "delegations.manage", now):
        raise V75Error("Seul le délégant (ou l'EMPEREUR) peut "
                       "révoquer cette délégation.")
    if row["state"] != "active":
        raise V75Error("Cette délégation n'est plus active.")
    stamp = iso(_moment(now))
    cursor = conn.execute(
        "UPDATE v75_delegations SET revoked_at = ?, revoked_by = ?"
        " WHERE id = ? AND revoked_at = '' AND expires_at > ?",
        (stamp, user.id, row["id"], stamp))
    if cursor.rowcount != 1:
        raise V75Error("Délégation déjà révoquée ou expirée.")
    _record_change(conn, user, "delegation", row["id"],
                   "revocation", ["revoked_at"], now)
    _audit(conn, user, "v75.delegation.revoquee",
           f"delegation={row['id']} permission={row['permission']}",
           ip)
    if row["grantee_id"] != user.id:
        dispatch_notification(
            conn, row["grantee_id"], "delegations",
            "Permission temporaire révoquée",
            f"« {row['permission']} » a été révoquée.",
            "/v75/delegations", now=now)
    return _delegation_row(conn, row["id"], now)


def delegable_permissions(conn, user, now=None):
    """Permissions que l'acteur peut déléguer (pour le formulaire)."""
    _require(conn, user, "delegations.view", now)
    return sorted(p for p in role_permissions(user.role)
                  if p not in NEVER_DELEGABLE)


# --------------------------------------------- 7. statistiques d'usage
def usage_statistics(conn, user, days=30, scope="own", now=None):
    """Agrégats réels depuis ``audit_log`` — ``details`` et ``ip``
    ne sont jamais lus. Portée globale réservée à
    ``usage.global.view``."""
    _require(conn, user, "usage.view", now)
    if scope not in ("own", "global"):
        raise V75Error("Portée inconnue (own ou global).")
    if scope == "global" and not can_effective(
            conn, user, "usage.global.view", now):
        raise V75Error("Les statistiques globales sont réservées à "
                       "la gestion.")
    days = _bounded_int(days, 30, 1, 365)
    moment = _moment(now)
    since = (moment - timedelta(days=days - 1)).date().isoformat()
    where = "substr(created_at, 1, 10) >= ?"
    params = [since]
    if scope == "own":
        where += " AND actor_id = ?"
        params.append(user.id)
    if not _table_exists(conn, "audit_log"):
        return {"days": days, "scope": scope, "since": since,
                "total": 0, "distinct_actors": 0, "by_event": [],
                "by_day": [], "by_actor": [], "by_category": []}
    total = _row(conn, "SELECT COUNT(*) AS n,"
                       " COUNT(DISTINCT actor_id) AS actors"
                       " FROM audit_log WHERE " + where, params)
    by_event = _rows(conn,
                     "SELECT event, COUNT(*) AS n FROM audit_log"
                     " WHERE " + where +
                     " GROUP BY event ORDER BY n DESC, event"
                     " LIMIT 20", params)
    by_day = _rows(conn,
                   "SELECT substr(created_at, 1, 10) AS day,"
                   " COUNT(*) AS n FROM audit_log WHERE " + where +
                   " GROUP BY day ORDER BY day", params)
    by_actor = []
    if scope == "global":
        by_actor = _rows(conn,
                         "SELECT actor_username, COUNT(*) AS n"
                         " FROM audit_log WHERE " + where +
                         " AND actor_username != ''"
                         " GROUP BY actor_username"
                         " ORDER BY n DESC LIMIT 20", params)
    categories = {}
    for row in _rows(conn,
                     "SELECT event, COUNT(*) AS n FROM audit_log"
                     " WHERE " + where + " GROUP BY event", params):
        category = row["event"].split(".", 1)[0]
        categories[category] = categories.get(category, 0) + row["n"]
    return {"days": days, "scope": scope, "since": since,
            "total": int(total["n"]),
            "distinct_actors": int(total["actors"] or 0),
            "by_event": by_event, "by_day": by_day,
            "by_actor": by_actor,
            "by_category": [{"category": c, "n": n} for c, n in
                            sorted(categories.items(),
                                   key=lambda kv: -kv[1])]}


def hub_summary(conn, user, now=None):
    """Compteurs du centre V7.5 : non lues, résumés, signatures, journal."""
    _require(conn, user, "v75.view", now)
    release_deferred_notifications(conn, user.id, now)
    stamp = iso(_moment(now))

    def count(sql, params):
        """Compte les lignes d'une requête de comptage bornée."""
        row = _row(conn, sql, params)
        return int(row["n"]) if row else 0

    return {
        "unread": count(
            "SELECT COUNT(*) AS n FROM v75_notifications"
            " WHERE user_id = ? AND status = 'envoyee'", (user.id,)),
        "pending_digest": count(
            "SELECT COUNT(*) AS n FROM v75_notifications"
            " WHERE user_id = ? AND status = 'en_attente_resume'",
            (user.id,)),
        "signatures_waiting": count(
            "SELECT COUNT(*) AS n FROM v75_signature_steps"
            " WHERE signer_id = ? AND status = 'en_cours'",
            (user.id,)),
        "circuits_open": count(
            "SELECT COUNT(*) AS n FROM v75_signature_circuits"
            " WHERE created_by = ? AND status = 'en_cours'",
            (user.id,)),
        "delegations_received": count(
            "SELECT COUNT(*) AS n FROM v75_delegations"
            " WHERE grantee_id = ? AND revoked_at = ''"
            " AND expires_at > ?", (user.id, stamp)),
        "delegations_given": count(
            "SELECT COUNT(*) AS n FROM v75_delegations"
            " WHERE grantor_id = ? AND revoked_at = ''"
            " AND expires_at > ?", (user.id, stamp)),
        "templates_mine": count(
            "SELECT COUNT(*) AS n FROM v75_templates"
            " WHERE owner_id = ?", (user.id,)),
        "changes_today": count(
            "SELECT COUNT(*) AS n FROM v75_change_log"
            " WHERE actor_id = ?"
            " AND substr(created_at, 1, 10) = ?",
            (user.id, stamp[:10])),
    }


# --------------------------------------------------- adaptateur Database
class V75Service:
    """Adaptateur site : une transaction ``Database`` par opération
    (écritures, audit et journal atomiques). Les fonctions pures
    ci-dessus restent l'API testable sur connexion sqlite."""

    def __init__(self, db):
        self.db = db
        ensure_schema(db)

    def _write(self, function, *args, **kwargs):
        with self.db.transaction() as conn:
            return function(conn, *args, **kwargs)

    def _read(self, function, *args, **kwargs):
        with self.db.transaction(immediate=False) as conn:
            return function(conn, *args, **kwargs)

    # notifications
    def preferences(self, user):
        """Adaptateur : préférences de notification de l'utilisateur."""
        return self._read(get_notification_preferences, user)

    def set_preference(self, user, category, channel, enabled,
                       ip=""):
        """Adaptateur : règle une préférence de notification."""
        return self._write(set_notification_preference, user,
                           category, channel, enabled, ip=ip)

    def set_preferences(self, user, matrix, ip=""):
        """Adaptateur : enregistre la matrice complète des préférences."""
        return self._write(set_notification_preferences, user,
                           matrix, ip=ip)

    def set_quiet_hours(self, user, start, end, offset, hour, ip=""):
        """Adaptateur : règle heures calmes, décalage UTC et heure du résumé."""
        return self._write(set_quiet_hours, user, start, end, offset,
                           hour, ip=ip)

    def notifications(self, user, category="", unread_only=False):
        """Adaptateur : notifications de l'utilisateur, filtrables."""
        return self._write(list_notifications, user, category,
                           unread_only)

    def mark_read(self, user, source, notification_id):
        """Adaptateur : marque une notification comme lue."""
        return self._write(mark_notification_read, user, source,
                           notification_id)

    def mark_all_read(self, user, ip=""):
        """Adaptateur : marque toutes les notifications comme lues."""
        return self._write(mark_all_notifications_read, user, ip=ip)

    def generate_digest(self, user, ip=""):
        """Adaptateur : génère le résumé quotidien (idempotent par jour)."""
        return self._write(generate_daily_digest, user, ip=ip)

    def notification_maintenance(self):
        """Adaptateur : libère les notifications différées échues."""
        return self._write(run_notification_maintenance)

    def dispatch(self, recipient_id, category, title, body="",
                 link="", urgent=False):
        """Adaptateur : envoie une notification selon les préférences du destinataire."""
        return self._write(dispatch_notification, recipient_id,
                           category, title, body, link,
                           urgent=urgent)

    # versions
    def documents(self, user):
        """Adaptateur : documents versionnés visibles par l'utilisateur."""
        return self._read(list_versionable_documents, user)

    def versions(self, user, document_id):
        """Adaptateur : versions d'un document visible."""
        return self._read(list_document_versions, user, document_id)

    def diff(self, user, document_id, old_version, new_version):
        """Adaptateur : compare deux versions d'un document visible."""
        return self._read(diff_document_versions, user, document_id,
                          old_version, new_version)

    def restore(self, user, document_id, version, ip=""):
        """Adaptateur : restaure une version en créant une nouvelle version."""
        return self._write(restore_document_version, user,
                           document_id, version, ip=ip)

    # modèles
    def templates(self, user, kind=""):
        """Adaptateur : modèles visibles, filtrables par type."""
        return self._read(list_templates, user, kind)

    def template(self, user, template_id):
        """Adaptateur : relit un modèle visible."""
        return self._read(get_template, user, template_id)

    def create_template(self, user, kind, name, body,
                        visibility="privé", ip=""):
        """Adaptateur : crée un modèle pour l'utilisateur."""
        return self._write(create_template, user, kind, name, body,
                           visibility, ip=ip)

    def update_template(self, user, template_id, kind, name, body,
                        visibility="privé", ip=""):
        """Adaptateur : modifie un modèle autorisé."""
        return self._write(update_template, user, template_id, kind,
                           name, body, visibility, ip=ip)

    def delete_template(self, user, template_id, ip=""):
        """Adaptateur : supprime un modèle autorisé."""
        return self._write(delete_template, user, template_id, ip=ip)

    def preview_template(self, user, template_id, values):
        """Adaptateur : aperçu d'un modèle rempli, sans écriture."""
        return self._read(preview_template, user, template_id, values)

    def generate(self, user, template_id, values, title="",
                 recipient="", ip=""):
        """Adaptateur : génère un document depuis un modèle rempli."""
        return self._write(generate_from_template, user, template_id,
                           values, title=title, recipient=recipient,
                           ip=ip)

    # signatures
    def officials(self, user):
        """Adaptateur : documents officiels récents."""
        return self._read(list_official_documents, user)

    def users(self, user):
        """Adaptateur : annuaire minimal des comptes actifs."""
        return self._read(list_active_users, user)

    def circuits(self, user):
        """Adaptateur : circuits de signature visibles."""
        return self._read(list_signature_circuits, user)

    def circuit(self, user, circuit_id):
        """Adaptateur : relit un circuit de signature visible."""
        return self._read(get_signature_circuit, user, circuit_id)

    def create_circuit(self, user, document_id, signer_ids, ip=""):
        """Adaptateur : ouvre un circuit de signature ordonné."""
        return self._write(create_signature_circuit, user,
                           document_id, signer_ids, ip=ip)

    def sign(self, user, circuit_id, ip=""):
        """Adaptateur : signe l'étape en cours du circuit."""
        return self._write(sign_circuit_step, user, circuit_id,
                           ip=ip)

    def refuse(self, user, circuit_id, reason, ip=""):
        """Adaptateur : refuse l'étape en cours, avec motif."""
        return self._write(refuse_circuit_step, user, circuit_id,
                           reason, ip=ip)

    def cancel_circuit(self, user, circuit_id, ip=""):
        """Adaptateur : annule un circuit de signature."""
        return self._write(cancel_signature_circuit, user,
                           circuit_id, ip=ip)

    # délégations
    def delegations(self, user):
        """Adaptateur : délégations concernant l'utilisateur."""
        return self._read(list_delegations, user)

    def delegable(self, user):
        """Adaptateur : permissions que l'utilisateur peut déléguer."""
        return self._read(delegable_permissions, user)

    def create_delegation(self, user, grantee_id, permission, hours,
                          reason="", ip=""):
        """Adaptateur : crée une délégation temporaire bornée."""
        return self._write(create_delegation, user, grantee_id,
                           permission, hours, reason=reason, ip=ip)

    def revoke_delegation(self, user, delegation_id, ip=""):
        """Adaptateur : révoque une délégation active."""
        return self._write(revoke_delegation, user, delegation_id,
                           ip=ip)

    def can(self, user, permission):
        """Adaptateur : permission effective (rôle ou délégation active)."""
        return self._read(can_effective, user, permission)

    # journal / statistiques / centre
    def object_history(self, user, object_type, object_id):
        """Adaptateur : historique des changements d'un objet."""
        return self._read(object_history, user, object_type,
                          object_id)

    def recent_changes(self, user, object_type=""):
        """Adaptateur : changements récents visibles."""
        return self._read(recent_changes, user, object_type)

    def usage(self, user, days=30, scope="own"):
        """Adaptateur : statistiques d'usage agrégées, sans contenu."""
        return self._read(usage_statistics, user, days, scope)

    def hub(self, user):
        """Adaptateur : compteurs du centre V7.5."""
        return self._write(hub_summary, user)
