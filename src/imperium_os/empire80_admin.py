"""IMPERIUM OS V8.0 « maturité » — domaine B : administration.

En résumé, pour un lecteur non technique : ce fichier sert
à administrer le site au quotidien (état du système,
nettoyage programmé des vieilles données, export personnel,
maintenance planifiée, alertes, démarrage guidé).

Bibliothèque standard uniquement, SQLite locale, aucune ressource
externe, aucun fait inventé. Nouveaux fichiers uniquement : le
coordinateur branche routes, navigation et fusion des permissions
(voir ``docs/ARCHITECTURE_V8_ADMIN.md``).

Fonctionnalités :
1. Centre d'administration : état système agrégé (version, schéma,
   comptes, sessions, base, sauvegardes, intégrité), sans secret —
   aucune valeur de ``settings``, aucun hash, aucun jeton ne sort.
2. Politiques de rétention par catégorie (durée + archiver/purger),
   application bornée et journalisée ; jamais de purge sans
   confirmation explicite (``confirm_purge=True``) ; les documents
   confidentiels et le coffre-fort sont hors de portée par construction.
3. Conformité : export JSON des données personnelles d'un compte
   (profil, tâches, notes, messages internes le concernant), expurgé
   des secrets et des données d'autrui ; droit à l'effacement préparé
   par un rapport d'impact, jamais de suppression aveugle.
4. Maintenance planifiée : fenêtre, message, blocage des
   non-EMPEREUR pendant la fenêtre (``maintenance_gate`` à brancher
   dans le dispatch), levée automatique à la fin de fenêtre, audit.
5. Page de statut interne : base, Ollama (étiqueté, sonde injectable,
   aucun appel réseau ici), Pont Impérial, sauvegardes, intégrité —
   états honnêtes, « inconnu » quand on ne sait pas.
6. Métriques de santé historisées : échantillons bornés (taille de
   base, comptes actifs, sessions, erreurs 24 h), rétention propre,
   données prêtes pour mini-graphiques SVG (``views80_admin``).
7. Alertes proactives 7874 sur données réelles (sauvegarde ancienne
   ou absente, intégrité, échéances dépassées, maintenance proche ou
   en cours, erreurs répétées) avec niveaux, sans fausse alerte :
   aucune alerte si la donnée source est absente ou saine.
8. Onboarding guidé + tour interactif : étapes, progression persistée
   par utilisateur, reprise, fin, recommencement.
9. Mentions : données de la page licences/mentions (stdlib Python,
   aucune ressource externe ; licence du projet à définir par
   Sa Majesté — rien n'est inventé).

Conception (même contrat que V7.5) : fonctions pures prenant une
connexion ``sqlite3`` (``conn`` en premier argument), testables
isolément, qui ne commitent pas ; ``V80AdminService`` est
l'adaptateur pour l'objet ``Database`` (une transaction par
opération, audit compris). ``ensure_schema`` crée les tables
``v80_*`` de façon additive et idempotente, sans toucher
``PRAGMA user_version`` : le passage en schéma v12 appartient au
coordinateur.

Permissions : ``PERMISSIONS_V80_ADMIN`` à fusionner dans
``identity.PERMISSIONS`` ; sans fusion, le service retombe sur cette
table (rôle + permissions identity si importables), vérifiées côté
service à chaque opération. L'export des données d'autrui et la purge
sont réservés à l'EMPEREUR.

Audit : événements ``v80.*``, détails limités à des identifiants,
compteurs et noms de catégorie — jamais de contenu personnel, jamais
de message de maintenance, jamais de secret.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from .db import iso, utcnow

# ------------------------------------------------------------ permissions
_OWN_80 = {"admin.status.view", "admin.maintenance.view",
           "privacy.export.own", "privacy.erasure.prepare",
           "onboarding.use", "legal.view"}
_MANAGE_80 = {"admin.center.view", "admin.metrics.view",
              "admin.alerts.view", "admin.retention.view"}
PERMISSIONS_V80_ADMIN = {
    "EMPEREUR": frozenset(_OWN_80 | _MANAGE_80 | {
        "admin.retention.manage", "admin.retention.purge",
        "admin.maintenance.manage", "privacy.export.manage"}),
    "ADMINISTRATEUR": frozenset(_OWN_80 | _MANAGE_80),
    "AGENT": frozenset(_OWN_80),
}

# ----------------------------------------------------------------- schéma
SCHEMA_V80_ADMIN = """
CREATE TABLE IF NOT EXISTS v80_retention_policies (
    category TEXT PRIMARY KEY,
    retention_days INTEGER NOT NULL CHECK (retention_days BETWEEN 1 AND 3650),
    action TEXT NOT NULL CHECK (action IN ('archiver','purger')),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS v80_retention_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    action TEXT NOT NULL,
    affected INTEGER NOT NULL DEFAULT 0,
    dry_run INTEGER NOT NULL DEFAULT 1 CHECK (dry_run IN (0,1)),
    confirmed INTEGER NOT NULL DEFAULT 0 CHECK (confirmed IN (0,1)),
    actor_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v80_maintenance_windows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    created_by INTEGER,
    created_at TEXT NOT NULL,
    cancelled_at TEXT NOT NULL DEFAULT '',
    cancelled_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS v80_health_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sampled_at TEXT NOT NULL,
    db_bytes INTEGER NOT NULL DEFAULT 0,
    active_users INTEGER NOT NULL DEFAULT 0,
    active_sessions INTEGER NOT NULL DEFAULT 0,
    errors_24h INTEGER NOT NULL DEFAULT 0,
    backup_age_hours REAL,
    integrity_ok INTEGER CHECK (integrity_ok IN (0,1))
);
CREATE TABLE IF NOT EXISTS v80_onboarding (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    current_step INTEGER NOT NULL DEFAULT 0,
    completed_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'en_cours'
        CHECK (status IN ('en_cours','termine','abandonne')),
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS v80_privacy_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('export','effacement')),
    status TEXT NOT NULL DEFAULT 'prepare'
        CHECK (status IN ('prepare','transmis','clos')),
    report_json TEXT NOT NULL DEFAULT '{}',
    created_by INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_v80_maintenance_window
    ON v80_maintenance_windows(starts_at, ends_at);
CREATE INDEX IF NOT EXISTS idx_v80_health_sampled
    ON v80_health_samples(sampled_at DESC);
CREATE INDEX IF NOT EXISTS idx_v80_privacy_user
    ON v80_privacy_requests(user_id, created_at DESC);
"""


def ensure_schema(conn) -> None:
    """Crée les tables ``v80_*`` (additif, idempotent, sans perte).

    Accepte une connexion ``sqlite3`` brute ou l'objet ``Database``.
    Ne touche pas ``PRAGMA user_version`` : le passage en schéma v12
    appartient au coordinateur. Sûre à rejouer, y compris dans une
    transaction ouverte (rollback = rien ne reste).
    """
    statements = [s.strip() for s in SCHEMA_V80_ADMIN.split(";") if s.strip()]
    if hasattr(conn, "query") and hasattr(conn, "path"):
        with conn.transaction():
            for statement in statements:
                conn.execute(statement)
        return
    for statement in statements:
        conn.execute(statement)


# Alias migration : schéma v12 proposé (v11 = V7.5 déjà pris).
migrate_v12_admin = ensure_schema

# ----------------------------------------------------------------- bornes
MAX_RETENTION_DAYS = 3650
MAX_RETENTION_BATCH = 500          # lignes touchées par application
MAX_EXPORT_ITEMS = 1000            # par rubrique d'export
MAX_HEALTH_SAMPLES = 2000          # rétention des échantillons
HEALTH_SAMPLE_RETENTION_DAYS = 180
MAX_MAINTENANCE_HOURS = 72
MAX_MESSAGE = 500
BACKUP_WARN_HOURS = 48
BACKUP_CRITICAL_HOURS = 24 * 7
ERRORS_WARN_24H = 20
CONFIDENTIAL_CATEGORY = "11 — Documents confidentiels"


class V80AdminError(ValueError):
    """Erreur métier V8 administration, message affichable en français."""


# ---------------------------------------------------------------- helpers
def _prepare(conn):
    if isinstance(conn, sqlite3.Connection) and conn.row_factory is None:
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


def _columns(conn, table):
    if not _table_exists(conn, table):
        return set()
    return {r["name"] for r in _rows(conn, f"PRAGMA table_info({table})")}


def _count(conn, sql, params=()):
    row = _row(conn, sql, params)
    return int(row["n"]) if row and row["n"] is not None else 0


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


def _parse_moment(value):
    """Datetime aware ou None (jamais d'exception sur donnée stockée)."""
    text = _clean(value, 40)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace(" ", "T", 1)
                                        if "T" not in text else text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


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
    """Permissions du rôle : V8 admin + identity (si importable)."""
    perms = set(PERMISSIONS_V80_ADMIN.get(role, frozenset()))
    try:
        from .identity import PERMISSIONS
        perms |= set(PERMISSIONS.get(role, frozenset()))
    except Exception:  # pragma: no cover - identity toujours présent
        pass
    return frozenset(perms)


def can_admin(user, permission):
    """Vrai si le rôle de l'utilisateur actif donne la permission d'administration."""
    if user is None or not getattr(user, "is_active", False):
        return False
    return permission in role_permissions(getattr(user, "role", ""))


def _require(user, permission):
    if user is None or not getattr(user, "is_active", False):
        raise V80AdminError("Session inactive : reconnectez-vous, "
                            "s'il vous plaît.")
    if not can_admin(user, permission):
        raise V80AdminError("Votre rôle ne vous autorise pas cette action.")


def _setting_present(conn, key):
    """Présence d'un réglage, jamais sa valeur (secret ou non)."""
    if not _table_exists(conn, "settings"):
        return False
    row = _row(conn, "SELECT value FROM settings WHERE key = ?", (key,))
    return bool(row and _clean(row["value"]))


def _db_bytes(conn):
    try:
        row = _row(conn, "SELECT page_count * page_size AS n"
                         " FROM pragma_page_count(), pragma_page_size()")
        return int(row["n"]) if row else 0
    except sqlite3.Error:
        return 0


def _integrity(conn):
    """Intégrité honnête : quick_check + clés étrangères bornées."""
    try:
        messages = [str(r[0]) for r in
                    conn.execute("PRAGMA quick_check").fetchall()]
        quick_ok = messages == ["ok"]
        detail = "Base saine." if quick_ok else "; ".join(messages[:3])
    except sqlite3.Error as exc:
        quick_ok, detail = False, f"Vérification impossible : {exc}"
    fk_broken = 0
    try:
        fk_broken = len(conn.execute(
            "PRAGMA foreign_key_check").fetchmany(100))
    except sqlite3.Error:
        fk_broken = -1  # inconnu, dit comme tel
    return {"ok": bool(quick_ok and fk_broken == 0),
            "quick_check_ok": quick_ok, "detail": detail,
            "foreign_keys_broken": fk_broken}


def _last_backup(conn):
    if not _table_exists(conn, "backups_log"):
        return None
    return _row(conn, "SELECT name, size, kind, created_at FROM backups_log"
                      " ORDER BY created_at DESC, id DESC LIMIT 1")


def _backup_age_hours(conn, now):
    last = _last_backup(conn)
    if not last:
        return None, None
    moment = _parse_moment(last["created_at"])
    if moment is None:
        return None, last
    return max(0.0, (now - moment).total_seconds() / 3600.0), last


def _errors_24h(conn, now):
    if not _table_exists(conn, "audit_log"):
        return 0
    since = iso(now - timedelta(hours=24))
    return _count(conn,
                  "SELECT COUNT(*) AS n FROM audit_log"
                  " WHERE created_at >= ? AND (event LIKE '%.erreur%'"
                  " OR event LIKE '%.echec%' OR event LIKE '%.bloque%')",
                  (since,))


# ------------------------------------------- 1. centre d'administration
def admin_overview(conn, user, app_version="", now=None):
    """État système agrégé, sans secret. EMPEREUR/ADMINISTRATEUR."""
    _require(user, "admin.center.view")
    moment = _moment(now)
    stamp = iso(moment)
    schema_row = _row(conn, "PRAGMA user_version")
    schema = int(next(iter(schema_row.values()))) if schema_row else 0
    users = {"total": 0, "actifs": 0, "par_role": {}}
    if _table_exists(conn, "users"):
        users["total"] = _count(conn, "SELECT COUNT(*) AS n FROM users")
        users["actifs"] = _count(
            conn, "SELECT COUNT(*) AS n FROM users WHERE is_active = 1")
        users["par_role"] = {
            r["role"]: int(r["n"]) for r in _rows(
                conn, "SELECT role, COUNT(*) AS n FROM users GROUP BY role")}
    sessions = {"actives": 0, "expirees": 0}
    if _table_exists(conn, "sessions"):
        sessions["actives"] = _count(
            conn, "SELECT COUNT(*) AS n FROM sessions WHERE expires_at > ?",
            (stamp,))
        sessions["expirees"] = _count(
            conn, "SELECT COUNT(*) AS n FROM sessions WHERE expires_at <= ?",
            (stamp,))
    age, last = _backup_age_hours(conn, moment)
    backups = {
        "total": _count(conn, "SELECT COUNT(*) AS n FROM backups_log")
        if _table_exists(conn, "backups_log") else 0,
        "derniere_at": last["created_at"] if last else "",
        "derniere_taille": int(last["size"]) if last else 0,
        "age_heures": round(age, 1) if age is not None else None,
    }
    tables = _count(conn, "SELECT COUNT(*) AS n FROM sqlite_master"
                          " WHERE type = 'table'")
    version = _clean(app_version, 40)
    if not version:
        try:
            from . import __version__ as package_version
            version = package_version
        except Exception:  # pragma: no cover
            version = "inconnue"
    return {
        "version": version,
        "schema_version": schema,
        "genere_at": stamp,
        "comptes": users,
        "sessions": sessions,
        "base": {"octets": _db_bytes(conn), "tables": tables},
        "sauvegardes": backups,
        "integrite": _integrity(conn),
        "maintenance": maintenance_state(conn, moment),
        "retention": {
            "politiques": _count(
                conn, "SELECT COUNT(*) AS n FROM v80_retention_policies")
            if _table_exists(conn, "v80_retention_policies") else 0,
            "actives": _count(
                conn, "SELECT COUNT(*) AS n FROM v80_retention_policies"
                      " WHERE enabled = 1")
            if _table_exists(conn, "v80_retention_policies") else 0,
        },
        "onboarding": {
            "termines": _count(
                conn, "SELECT COUNT(*) AS n FROM v80_onboarding"
                      " WHERE status = 'termine'")
            if _table_exists(conn, "v80_onboarding") else 0,
            "en_cours": _count(
                conn, "SELECT COUNT(*) AS n FROM v80_onboarding"
                      " WHERE status = 'en_cours'")
            if _table_exists(conn, "v80_onboarding") else 0,
        },
        "alertes": len(proactive_alerts(conn, user, now=moment)),
    }


# ------------------------------------------- 2. politiques de rétention
# Catégories réelles, bornées. ``where`` sélectionne les lignes
# éligibles avant le seuil de date ; ``archive_sql``/``purge_sql``
# touchent au plus MAX_RETENTION_BATCH lignes (sous-requête LIMIT).
# Données confidentielles protégées : les documents de la catégorie
# confidentielle sont exclus par construction, le coffre-fort
# (vault_*) n'est aucune catégorie, les comptes ne sont jamais purgés.
RETENTION_CATEGORIES = {
    "sessions_expirees": {
        "label": "Sessions expirées",
        "table": "sessions", "date_column": "expires_at",
        "where": "1 = 1", "actions": ("purger",), "min_days": 1,
        "note": "Jetons de session déjà expirés ; aucun contenu.",
    },
    "tentatives_connexion": {
        "label": "Tentatives de connexion anciennes",
        "table": "login_attempts", "date_column": "created_at",
        "where": "1 = 1", "actions": ("purger",), "min_days": 30,
        "note": "Historique anti-force-brute ; 30 jours minimum.",
    },
    "notifications_lues": {
        "label": "Notifications lues anciennes",
        "table": "notifications", "date_column": "read_at",
        "where": "read_at IS NOT NULL", "actions": ("purger",),
        "min_days": 30,
        "note": "Seules les notifications déjà lues sont éligibles.",
    },
    "taches_terminees": {
        "label": "Tâches terminées anciennes",
        "table": "tasks", "date_column": "updated_at",
        "where": "status = 'Terminée' AND deleted_at IS NULL",
        "actions": ("archiver", "purger"), "min_days": 90,
        "archive_set": "status = 'Archivée'",
        "note": "Archiver passe le statut à « Archivée », sans perte.",
    },
    "notes_en_corbeille": {
        "label": "Notes en corbeille anciennes",
        "table": "notes", "date_column": "deleted_at",
        "where": "deleted_at IS NOT NULL", "actions": ("purger",),
        "min_days": 30,
        "note": "Notes déjà supprimées par leur auteur (corbeille).",
    },
    "messages_supprimes": {
        "label": "Messages internes supprimés des deux côtés",
        "table": "v55_messages", "date_column": "created_at",
        "where": "sender_deleted = 1 AND recipient_deleted = 1",
        "actions": ("purger",), "min_days": 90,
        "note": "Uniquement si expéditeur ET destinataire ont supprimé.",
    },
    "documents_archives": {
        "label": "Documents archivés anciens (hors confidentiels)",
        "table": "documents", "date_column": "updated_at",
        "where": "status = 'ARCHIVÉ' AND deleted_at IS NULL"
                 f" AND category != '{CONFIDENTIAL_CATEGORY}'",
        "actions": ("purger",), "min_days": 365,
        "note": "La catégorie confidentielle est exclue par construction.",
    },
    "journal_audit": {
        "label": "Journal d'audit très ancien",
        "table": "audit_log", "date_column": "created_at",
        "where": "1 = 1", "actions": ("purger",), "min_days": 365,
        "note": "Trace de sécurité : un an minimum, EMPEREUR seul.",
    },
}


def _retention_spec(category):
    spec = RETENTION_CATEGORIES.get(_clean(category, 60))
    if spec is None:
        raise V80AdminError("Catégorie de rétention inconnue.")
    return spec


def list_retention_policies(conn, user):
    """Politiques + catalogue des catégories (vue gestion)."""
    _require(user, "admin.retention.view")
    policies = {}
    if _table_exists(conn, "v80_retention_policies"):
        for row in _rows(conn, "SELECT * FROM v80_retention_policies"):
            policies[row["category"]] = row
    catalogue = []
    for key, spec in RETENTION_CATEGORIES.items():
        policy = policies.get(key)
        catalogue.append({
            "category": key, "label": spec["label"], "note": spec["note"],
            "actions": list(spec["actions"]), "min_days": spec["min_days"],
            "table_presente": _table_exists(conn, spec["table"]),
            "policy": policy,
        })
    runs = _rows(conn, "SELECT * FROM v80_retention_runs"
                       " ORDER BY id DESC LIMIT 20") \
        if _table_exists(conn, "v80_retention_runs") else []
    return {"categories": catalogue, "dernieres_applications": runs}


def set_retention_policy(conn, user, category, retention_days, action,
                         enabled=True, ip="", now=None):
    """Crée/met à jour une règle. EMPEREUR seul (manage)."""
    _require(user, "admin.retention.manage")
    spec = _retention_spec(category)
    action = _clean(action, 20)
    if action not in spec["actions"]:
        raise V80AdminError(
            "Action non autorisée pour cette catégorie : "
            + ", ".join(spec["actions"]) + ".")
    # POURQUOI booléen/infini refusés : True vaudrait 1 jour et
    # int(infini) lève OverflowError, pas l'erreur métier.
    if isinstance(retention_days, bool):
        raise V80AdminError("Durée de rétention invalide (jours).")
    try:
        days = int(retention_days)
    except (TypeError, ValueError, OverflowError) as exc:
        raise V80AdminError("Durée de rétention invalide (jours).") from exc
    if days < spec["min_days"] or days > MAX_RETENTION_DAYS:
        raise V80AdminError(
            f"Durée hors bornes : {spec['min_days']} à "
            f"{MAX_RETENTION_DAYS} jours pour cette catégorie.")
    ensure_schema(conn)
    conn.execute(
        "INSERT INTO v80_retention_policies(category, retention_days,"
        " action, enabled, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(category) DO UPDATE SET retention_days = excluded.retention_days,"
        " action = excluded.action, enabled = excluded.enabled,"
        " updated_at = excluded.updated_at, updated_by = excluded.updated_by",
        (category, days, action, 1 if enabled else 0,
         iso(_moment(now)), _clean(getattr(user, "username", ""), 128)))
    _audit(conn, user, "v80.retention.politique",
           f"categorie={category} jours={days} action={action}"
           f" active={1 if enabled else 0}", ip)
    return _row(conn, "SELECT * FROM v80_retention_policies"
                      " WHERE category = ?", (category,))


def _retention_eligible(conn, spec, cutoff):
    # POURQUOI interpolation plus bas : table/colonne/condition
    # viennent du catalogue interne des catégories (jamais de
    # l'utilisateur) et un identifiant SQL ne peut pas être un
    # paramètre « ? » ; la date, elle, reste paramétrée.
    if not _table_exists(conn, spec["table"]):
        return 0
    if spec["date_column"] not in _columns(conn, spec["table"]):
        return 0
    return _count(
        conn,
        f"SELECT COUNT(*) AS n FROM {spec['table']}"
        f" WHERE {spec['where']} AND {spec['date_column']} IS NOT NULL"
        f" AND {spec['date_column']} < ?", (cutoff,))


def preview_retention(conn, user, category, now=None):
    """Compte éligible selon la politique, sans rien toucher."""
    _require(user, "admin.retention.view")
    spec = _retention_spec(category)
    policy = _row(conn, "SELECT * FROM v80_retention_policies"
                        " WHERE category = ?", (category,)) \
        if _table_exists(conn, "v80_retention_policies") else None
    if policy is None:
        return {"category": category, "policy": None, "eligibles": 0,
                "seuil": ""}
    cutoff = iso(_moment(now) - timedelta(days=int(policy["retention_days"])))
    return {"category": category, "policy": policy,
            "eligibles": _retention_eligible(conn, spec, cutoff),
            "seuil": cutoff, "lot_max": MAX_RETENTION_BATCH}


def apply_retention(conn, user, category, dry_run=True,
                    confirm_purge=False, ip="", now=None):
    """Applique une politique, bornée et journalisée.

    ``dry_run=True`` (défaut) ne touche rien. Une purge réelle exige
    ``admin.retention.purge`` (EMPEREUR) ET ``confirm_purge=True``
    explicite ; sinon refus net, rien n'est supprimé. Chaque
    application (simulation comprise) est journalisée dans
    ``v80_retention_runs`` et l'audit, en compteurs seulement.
    """
    _require(user, "admin.retention.view")
    spec = _retention_spec(category)
    ensure_schema(conn)
    policy = _row(conn, "SELECT * FROM v80_retention_policies"
                        " WHERE category = ?", (category,))
    if policy is None:
        raise V80AdminError("Aucune politique définie pour cette "
                            "catégorie : définissez-la d'abord.")
    if not policy["enabled"]:
        raise V80AdminError("Politique désactivée : application refusée.")
    action = policy["action"]
    if not dry_run:
        if action == "purger":
            _require(user, "admin.retention.purge")
            if confirm_purge is not True:
                raise V80AdminError(
                    "Purge refusée : confirmation explicite requise. "
                    "Lancez d'abord une simulation, puis confirmez.")
        else:
            _require(user, "admin.retention.manage")
    moment = _moment(now)
    cutoff = iso(moment - timedelta(days=int(policy["retention_days"])))
    eligible = _retention_eligible(conn, spec, cutoff)
    affected = 0
    if not dry_run and eligible and _table_exists(conn, spec["table"]):
        # Borné : sous-requête LIMIT sur rowid, jamais de balayage total.
        selector = (f"SELECT rowid FROM {spec['table']}"
                    f" WHERE {spec['where']}"
                    f" AND {spec['date_column']} IS NOT NULL"
                    f" AND {spec['date_column']} < ? LIMIT ?")
        if action == "archiver":
            cursor = conn.execute(
                f"UPDATE {spec['table']} SET {spec['archive_set']},"
                f" updated_at = ? WHERE rowid IN ({selector})",
                (iso(moment), cutoff, MAX_RETENTION_BATCH))
        else:
            cursor = conn.execute(
                f"DELETE FROM {spec['table']} WHERE rowid IN ({selector})",
                (cutoff, MAX_RETENTION_BATCH))
        affected = cursor.rowcount if cursor.rowcount and \
            cursor.rowcount > 0 else 0
    conn.execute(
        "INSERT INTO v80_retention_runs(category, action, affected,"
        " dry_run, confirmed, actor_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (category, action, affected if not dry_run else eligible,
         1 if dry_run else 0,
         1 if (confirm_purge is True and not dry_run) else 0,
         getattr(user, "id", None), iso(moment)))
    _audit(conn, user,
           "v80.retention.simulation" if dry_run else "v80.retention.application",
           f"categorie={category} action={action}"
           f" eligibles={eligible} touchees={affected}", ip)
    return {"category": category, "action": action, "dry_run": bool(dry_run),
            "eligibles": eligible, "touchees": affected, "seuil": cutoff,
            "reste_estime": max(0, eligible - affected)}


# ------------------------------------------- 3. conformité / données perso
def _target_user(conn, user, target_id, manage_permission):
    """Soi-même avec la permission « own », autrui avec « manage »."""
    target_id = _bounded_int(target_id, 0, 0, 10 ** 9)
    if target_id == getattr(user, "id", None):
        _require(user, "privacy.export.own")
    else:
        _require(user, manage_permission)
    if not _table_exists(conn, "users"):
        raise V80AdminError("Table des comptes absente.")
    target = _row(conn, "SELECT id, username, display_name, role,"
                        " is_active, created_at, last_login_at"
                        " FROM users WHERE id = ?", (target_id,))
    if target is None:
        raise V80AdminError("Compte introuvable.")
    return target


def export_personal_data(conn, user, target_id=None, ip="", now=None):
    """Export JSON des données personnelles d'un compte.

    Profil (sans hash, sans secret TOTP, sans codes), tâches et notes
    créées par le compte, messages internes le concernant (l'autre
    partie est réduite à son identifiant de compte, sans son contenu
    au-delà du message partagé lui-même), notifications, historique
    de chat avec 7874. Borné par rubrique, troncature signalée.
    """
    if target_id is None:
        target_id = getattr(user, "id", 0)
    target = _target_user(conn, user, target_id, "privacy.export.manage")
    username, uid = target["username"], target["id"]
    export = {
        "format": "imperium-os-export-personnel-v1",
        "genere_at": iso(_moment(now)),
        "compte": {
            "id": uid, "identifiant": username,
            "nom_affiche": target["display_name"], "role": target["role"],
            "actif": bool(target["is_active"]),
            "cree_at": target["created_at"],
            "derniere_connexion_at": target["last_login_at"],
        },
        "exclusions": [
            "mot de passe et son empreinte", "secret TOTP",
            "codes de secours", "jetons de session",
            "clés API et clés du Pont", "contenu du coffre-fort",
            "données des autres comptes",
        ],
        "troncatures": {},
    }

    def rubrique(name, sql, params):
        """Ajoute une rubrique bornée à l'export, si sa table existe."""
        if not _table_exists(conn, sql_table(sql)):
            export[name] = []
            return
        rows = _rows(conn, sql + " LIMIT ?", (*params, MAX_EXPORT_ITEMS + 1))
        if len(rows) > MAX_EXPORT_ITEMS:
            export["troncatures"][name] = (
                f"plus de {MAX_EXPORT_ITEMS} éléments : export borné, "
                "demandez un export complet à Sa Majesté.")
            rows = rows[:MAX_EXPORT_ITEMS]
        export[name] = rows

    def sql_table(sql):
        """Nom de la table visée par une requête d'export interne."""
        return sql.split(" FROM ", 1)[1].split()[0]

    rubrique("taches",
             "SELECT id, title, category, due_at, priority, status,"
             " notes, created_at, updated_at FROM tasks"
             " WHERE created_by = ? AND deleted_at IS NULL ORDER BY id",
             (username,))
    rubrique("notes",
             "SELECT id, title, body, category, created_at, updated_at"
             " FROM notes WHERE created_by = ? AND deleted_at IS NULL"
             " ORDER BY id", (username,))
    rubrique("messages_envoyes",
             "SELECT id, recipient_id, subject, body, created_at, read_at"
             " FROM v55_messages WHERE sender_id = ?"
             " AND sender_deleted = 0 ORDER BY id", (uid,))
    rubrique("messages_recus",
             "SELECT id, sender_id, subject, body, created_at, read_at"
             " FROM v55_messages WHERE recipient_id = ?"
             " AND recipient_deleted = 0 ORDER BY id", (uid,))
    rubrique("notifications",
             "SELECT id, kind, title, body, link, read_at, created_at"
             " FROM notifications WHERE user_id = ? ORDER BY id", (uid,))
    rubrique("historique_7874",
             "SELECT id, role, source, content, created_at"
             " FROM chat_messages WHERE user_id = ? ORDER BY id", (uid,))
    ensure_schema(conn)
    counts = {k: len(v) for k, v in export.items() if isinstance(v, list)
              and k != "exclusions"}
    conn.execute(
        "INSERT INTO v80_privacy_requests(user_id, kind, status,"
        " report_json, created_by, created_at) VALUES (?, 'export',"
        " 'transmis', ?, ?, ?)",
        (uid, json.dumps({"compteurs": counts}, ensure_ascii=False),
         getattr(user, "id", None), iso(_moment(now))))
    _audit(conn, user, "v80.confidentialite.export",
           f"compte={uid} elements={sum(counts.values())}", ip)
    return export


def export_personal_json(conn, user, target_id=None, ip="", now=None):
    """Même export, sérialisé JSON (téléchargement par le coordinateur)."""
    return json.dumps(
        export_personal_data(conn, user, target_id, ip=ip, now=now),
        ensure_ascii=False, indent=2)


def erasure_impact_report(conn, user, target_id=None, ip="", now=None):
    """Rapport d'impact avant effacement — aucune suppression ici.

    Compte ce qui serait touché, ce qui est protégé (compte EMPEREUR,
    actes officiels, journal d'audit) et les étapes requises. La
    suppression effective reste un acte séparé, validé par Sa Majesté.
    """
    if target_id is None:
        target_id = getattr(user, "id", 0)
    target = _target_user(conn, user, target_id, "privacy.export.manage")
    _require(user, "privacy.erasure.prepare")
    username, uid = target["username"], target["id"]

    def compte(table, sql, params):
        """Compte les lignes visées, ou zéro si la table est absente."""
        return _count(conn, sql, params) if _table_exists(conn, table) else 0

    impact = {
        "taches_creees": compte(
            "tasks", "SELECT COUNT(*) AS n FROM tasks WHERE created_by = ?",
            (username,)),
        "notes_creees": compte(
            "notes", "SELECT COUNT(*) AS n FROM notes WHERE created_by = ?",
            (username,)),
        "messages_envoyes": compte(
            "v55_messages",
            "SELECT COUNT(*) AS n FROM v55_messages WHERE sender_id = ?",
            (uid,)),
        "messages_recus": compte(
            "v55_messages",
            "SELECT COUNT(*) AS n FROM v55_messages WHERE recipient_id = ?",
            (uid,)),
        "notifications": compte(
            "notifications",
            "SELECT COUNT(*) AS n FROM notifications WHERE user_id = ?",
            (uid,)),
        "historique_7874": compte(
            "chat_messages",
            "SELECT COUNT(*) AS n FROM chat_messages WHERE user_id = ?",
            (uid,)),
        "sessions_actives": compte(
            "sessions",
            "SELECT COUNT(*) AS n FROM sessions WHERE user_id = ?"
            " AND expires_at > ?", (uid, iso(_moment(now)))),
        "entrees_audit": compte(
            "audit_log",
            "SELECT COUNT(*) AS n FROM audit_log WHERE actor_id = ?", (uid,)),
    }
    bloqueurs = []
    if target["role"] == "EMPEREUR":
        bloqueurs.append(
            "Compte EMPEREUR : effacement impossible sans décision "
            "impériale de succession ; le rapport est informatif.")
    report = {
        "compte": {"id": uid, "identifiant": username,
                   "role": target["role"]},
        "genere_at": iso(_moment(now)),
        "impact": impact,
        "protege": [
            "journal d'audit (trace de sécurité, rétention longue)",
            "actes officiels et décisions signées du compte",
            "messages déjà reçus par d'autres comptes (leur copie)",
            "contenu du coffre-fort (jamais lié à un compte)",
        ],
        "bloqueurs": bloqueurs,
        "etapes_requises": [
            "export personnel remis au titulaire",
            "confirmation écrite du titulaire ou décision impériale",
            "révocation des sessions et désactivation du compte",
            "suppression/anonymisation rubrique par rubrique, journalisée",
            "vérification d'intégrité et sauvegarde après opération",
        ],
        "suppression_effectuee": False,
    }
    ensure_schema(conn)
    conn.execute(
        "INSERT INTO v80_privacy_requests(user_id, kind, status,"
        " report_json, created_by, created_at) VALUES (?, 'effacement',"
        " 'prepare', ?, ?, ?)",
        (uid, json.dumps({"impact": impact, "bloqueurs": len(bloqueurs)},
                         ensure_ascii=False),
         getattr(user, "id", None), iso(_moment(now))))
    _audit(conn, user, "v80.confidentialite.effacement_prepare",
           f"compte={uid} bloqueurs={len(bloqueurs)}", ip)
    return report


# ------------------------------------------- 4. maintenance planifiée
def schedule_maintenance(conn, user, starts_at, ends_at, message="",
                         ip="", now=None):
    """Planifie une fenêtre. EMPEREUR seul ; bornée à 72 h."""
    _require(user, "admin.maintenance.manage")
    start, end = _parse_moment(starts_at), _parse_moment(ends_at)
    if start is None or end is None:
        raise V80AdminError("Fenêtre invalide : dates ISO attendues "
                            "(AAAA-MM-JJTHH:MM, UTC).")
    if end <= start:
        raise V80AdminError("La fin de fenêtre doit suivre son début.")
    if end - start > timedelta(hours=MAX_MAINTENANCE_HOURS):
        raise V80AdminError(
            f"Fenêtre trop longue : {MAX_MAINTENANCE_HOURS} h maximum.")
    ensure_schema(conn)
    overlap = _row(
        conn, "SELECT id FROM v80_maintenance_windows"
              " WHERE cancelled_at = '' AND starts_at < ? AND ends_at > ?"
              " LIMIT 1", (iso(end), iso(start)))
    if overlap:
        raise V80AdminError("Une fenêtre de maintenance chevauche déjà "
                            "cette période.")
    cursor = conn.execute(
        "INSERT INTO v80_maintenance_windows(starts_at, ends_at, message,"
        " created_by, created_at) VALUES (?, ?, ?, ?, ?)",
        (iso(start), iso(end), _clean(message, MAX_MESSAGE),
         getattr(user, "id", None), iso(_moment(now))))
    _audit(conn, user, "v80.maintenance.planifiee",
           f"fenetre={cursor.lastrowid} debut={iso(start)} fin={iso(end)}",
           ip)
    return _row(conn, "SELECT * FROM v80_maintenance_windows WHERE id = ?",
                (cursor.lastrowid,))


def cancel_maintenance(conn, user, window_id, ip="", now=None):
    """Annule une fenêtre à venir ou en cours (levée manuelle)."""
    _require(user, "admin.maintenance.manage")
    ensure_schema(conn)
    window = _row(conn, "SELECT * FROM v80_maintenance_windows"
                        " WHERE id = ?",
                  (_bounded_int(window_id, 0, 0, 10 ** 9),))
    if window is None:
        raise V80AdminError("Fenêtre de maintenance introuvable.")
    if window["cancelled_at"]:
        raise V80AdminError("Cette fenêtre est déjà annulée.")
    conn.execute(
        "UPDATE v80_maintenance_windows SET cancelled_at = ?,"
        " cancelled_by = ? WHERE id = ?",
        (iso(_moment(now)), _clean(getattr(user, "username", ""), 128),
         window["id"]))
    _audit(conn, user, "v80.maintenance.annulee",
           f"fenetre={window['id']}", ip)
    return _row(conn, "SELECT * FROM v80_maintenance_windows WHERE id = ?",
                (window["id"],))


def maintenance_state(conn, now=None):
    """État courant : en cours / prochaine / aucune. Levée automatique :
    une fenêtre passée n'est plus active, sans action requise."""
    moment = _moment(now)
    stamp = iso(moment)
    if not _table_exists(conn, "v80_maintenance_windows"):
        return {"en_cours": None, "prochaine": None}
    current = _row(
        conn, "SELECT * FROM v80_maintenance_windows"
              " WHERE cancelled_at = '' AND starts_at <= ? AND ends_at > ?"
              " ORDER BY starts_at LIMIT 1", (stamp, stamp))
    upcoming = _row(
        conn, "SELECT * FROM v80_maintenance_windows"
              " WHERE cancelled_at = '' AND starts_at > ?"
              " ORDER BY starts_at LIMIT 1", (stamp,))
    return {"en_cours": current, "prochaine": upcoming}


def list_maintenance(conn, user, now=None):
    """Fenêtres de maintenance récentes, avec leur statut calculé."""
    _require(user, "admin.maintenance.view")
    ensure_schema(conn)
    moment = _moment(now)
    windows = []
    for row in _rows(conn, "SELECT * FROM v80_maintenance_windows"
                           " ORDER BY starts_at DESC LIMIT 50"):
        start, end = _parse_moment(row["starts_at"]), \
            _parse_moment(row["ends_at"])
        if row["cancelled_at"]:
            statut = "annulee"
        elif start and end and start <= moment < end:
            statut = "en_cours"
        elif end and moment >= end:
            statut = "terminee"
        else:
            statut = "planifiee"
        windows.append({**row, "statut": statut})
    return windows


def maintenance_gate(conn, user, now=None):
    """À brancher dans le dispatch (coordinateur) avant chaque route
    authentifiée : pendant une fenêtre, seuls les EMPEREUR passent.

    Retourne ``(autorise, message)``. Les routes de connexion et la
    page de statut restent à la charge du coordinateur (liste blanche).
    """
    state = maintenance_state(conn, now)
    current = state["en_cours"]
    if current is None:
        return True, ""
    if user is not None and getattr(user, "role", "") == "EMPEREUR" \
            and getattr(user, "is_active", False):
        return True, ""
    message = current["message"] or (
        "Maintenance planifiée en cours : IMPERIUM OS rouvrira à "
        f"{current['ends_at'][:16].replace('T', ' ')} (UTC). "
        "Veuillez patienter, s'il vous plaît.")
    return False, message


# ------------------------------------------- 5. page de statut interne
def internal_status(conn, user, ollama_probe=None, bridge_probe=None,
                    now=None):
    """Services et états honnêtes. Aucun appel réseau ici : les sondes
    Ollama/Pont sont injectées par le coordinateur (True/False/None).
    Sans sonde, l'état dit « configuré, non testé » — jamais « en ligne »
    sans preuve."""
    _require(user, "admin.status.view")
    moment = _moment(now)
    integrity = _integrity(conn)
    age, last = _backup_age_hours(conn, moment)

    def probe_state(probe, configured, label):
        """État honnête d'un service sondé : jamais « en ligne » sans preuve."""
        if probe is not None:
            try:
                result = probe()
            except Exception:
                return ("degrade",
                        f"{label} : sonde en échec, état à vérifier.")
            if result is True:
                return "operationnel", f"{label} : sonde positive."
            if result is False:
                return "degrade", f"{label} : sonde négative."
            return "inconnu", f"{label} : sonde sans verdict."
        if configured:
            return ("inconnu",
                    f"{label} : configuré, non testé en direct par "
                    "ce module (sonde à brancher).")
        return "non_configure", f"{label} : non configuré."

    ollama_state, ollama_detail = probe_state(
        ollama_probe,
        _setting_present(conn, "ollama_url")
        or _setting_present(conn, "ollama_model"),
        "Ollama local (étiqueté)")
    conflicts = _count(conn, "SELECT COUNT(*) AS n FROM bridge_conflicts") \
        if _table_exists(conn, "bridge_conflicts") else 0
    exchanges = _count(conn, "SELECT COUNT(*) AS n FROM bridge_exchanges") \
        if _table_exists(conn, "bridge_exchanges") else 0
    bridge_state, bridge_detail = probe_state(
        bridge_probe, _setting_present(conn, "bridge_key"),
        "Pont Impérial")
    if bridge_state == "operationnel" and conflicts:
        bridge_state = "degrade"
    bridge_detail += (f" Échanges journalisés : {exchanges} ; "
                      f"conflits ouverts : {conflicts}.")
    if age is None:
        backup_state, backup_detail = (
            "degrade", "Aucune sauvegarde journalisée à ce jour.")
    elif age > BACKUP_CRITICAL_HOURS:
        backup_state = "degrade"
        backup_detail = f"Dernière sauvegarde il y a {age:.0f} h."
    elif age > BACKUP_WARN_HOURS:
        backup_state = "degrade"
        backup_detail = f"Dernière sauvegarde il y a {age:.0f} h."
    else:
        backup_state = "operationnel"
        backup_detail = f"Dernière sauvegarde il y a {age:.1f} h."
    state = maintenance_state(conn, moment)
    services = [
        {"id": "base", "label": "Base de données SQLite",
         "etat": "operationnel" if integrity["quick_check_ok"]
                 else "degrade",
         "detail": integrity["detail"]},
        {"id": "integrite", "label": "Intégrité et clés étrangères",
         "etat": "operationnel" if integrity["ok"] else "degrade",
         "detail": ("Aucune référence cassée."
                    if integrity["foreign_keys_broken"] == 0 else
                    f"{integrity['foreign_keys_broken']} référence(s) "
                    "cassée(s)." if integrity["foreign_keys_broken"] > 0
                    else "Contrôle des clés étrangères impossible.")},
        {"id": "ollama", "label": "Ollama local (étiqueté)",
         "etat": ollama_state, "detail": ollama_detail},
        {"id": "pont", "label": "Pont Impérial",
         "etat": bridge_state, "detail": bridge_detail},
        {"id": "sauvegardes", "label": "Sauvegardes",
         "etat": backup_state, "detail": backup_detail},
        {"id": "maintenance", "label": "Maintenance planifiée",
         "etat": "maintenance" if state["en_cours"] else "operationnel",
         "detail": ("Fenêtre en cours jusqu'à "
                    + state["en_cours"]["ends_at"][:16].replace("T", " ")
                    + " (UTC)." if state["en_cours"] else
                    "Aucune fenêtre en cours."
                    + (" Prochaine : "
                       + state["prochaine"]["starts_at"][:16]
                       .replace("T", " ") + " (UTC)."
                       if state["prochaine"] else ""))},
    ]
    return {"genere_at": iso(moment), "services": services,
            "maintenance": state}


# ------------------------------------------- 6. métriques de santé
def record_health_sample(conn, user=None, now=None):
    """Échantillon borné ; rétention propre (180 j / 2000 lignes).

    ``user=None`` = appel interne de l'ordonnanceur (coordinateur) ;
    avec un utilisateur, la permission métriques est exigée.
    """
    if user is not None:
        _require(user, "admin.metrics.view")
    ensure_schema(conn)
    moment = _moment(now)
    stamp = iso(moment)
    age, _last = _backup_age_hours(conn, moment)
    integrity = _integrity(conn)
    sample = {
        "sampled_at": stamp,
        "db_bytes": _db_bytes(conn),
        "active_users": _count(
            conn, "SELECT COUNT(*) AS n FROM users WHERE is_active = 1")
        if _table_exists(conn, "users") else 0,
        "active_sessions": _count(
            conn, "SELECT COUNT(*) AS n FROM sessions WHERE expires_at > ?",
            (stamp,)) if _table_exists(conn, "sessions") else 0,
        "errors_24h": _errors_24h(conn, moment),
        "backup_age_hours": round(age, 2) if age is not None else None,
        "integrity_ok": 1 if integrity["ok"] else 0,
    }
    cursor = conn.execute(
        "INSERT INTO v80_health_samples(sampled_at, db_bytes,"
        " active_users, active_sessions, errors_24h, backup_age_hours,"
        " integrity_ok) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sample["sampled_at"], sample["db_bytes"], sample["active_users"],
         sample["active_sessions"], sample["errors_24h"],
         sample["backup_age_hours"], sample["integrity_ok"]))
    # Rétention bornée : âge puis plafond de lignes.
    conn.execute(
        "DELETE FROM v80_health_samples WHERE sampled_at < ?",
        (iso(moment - timedelta(days=HEALTH_SAMPLE_RETENTION_DAYS)),))
    conn.execute(
        "DELETE FROM v80_health_samples WHERE id NOT IN"
        " (SELECT id FROM v80_health_samples ORDER BY id DESC LIMIT ?)",
        (MAX_HEALTH_SAMPLES,))
    sample["id"] = cursor.lastrowid
    return sample


def health_history(conn, user, limit=90):
    """Historique chronologique borné, prêt pour graphiques SVG."""
    _require(user, "admin.metrics.view")
    ensure_schema(conn)
    limit = _bounded_int(limit, 90, 1, 500)
    rows = _rows(conn, "SELECT * FROM v80_health_samples"
                       " ORDER BY id DESC LIMIT ?", (limit,))
    rows.reverse()
    return {"echantillons": rows, "total": len(rows),
            "retention_jours": HEALTH_SAMPLE_RETENTION_DAYS,
            "plafond": MAX_HEALTH_SAMPLES}


# ------------------------------------------- 7. alertes proactives 7874
def proactive_alerts(conn, user, now=None):
    """Alertes sur données réelles uniquement, niveaux info/attention/
    critique. Aucune donnée source = aucune alerte inventée (sauf
    l'absence totale de sauvegarde, qui est un fait)."""
    _require(user, "admin.alerts.view")
    moment = _moment(now)
    alerts = []

    def add(level, code, title, detail):
        """Ajoute une alerte fondée sur une donnée réelle déjà lue."""
        alerts.append({"niveau": level, "code": code, "titre": title,
                       "detail": detail})

    age, last = _backup_age_hours(conn, moment)
    if _table_exists(conn, "backups_log"):
        if last is None:
            add("attention", "sauvegarde.absente",
                "Aucune sauvegarde journalisée",
                "7874 ne trouve aucune sauvegarde : veuillez en lancer "
                "une, s'il vous plaît.")
        elif age is not None and age > BACKUP_CRITICAL_HOURS:
            add("critique", "sauvegarde.ancienne",
                "Sauvegarde très ancienne",
                f"Dernière sauvegarde il y a {age:.0f} h "
                f"(seuil critique {BACKUP_CRITICAL_HOURS} h).")
        elif age is not None and age > BACKUP_WARN_HOURS:
            add("attention", "sauvegarde.ancienne",
                "Sauvegarde ancienne",
                f"Dernière sauvegarde il y a {age:.0f} h "
                f"(seuil {BACKUP_WARN_HOURS} h).")
    integrity = _integrity(conn)
    if not integrity["ok"]:
        add("critique", "integrite",
            "Intégrité de la base à vérifier",
            integrity["detail"]
            + (f" Références cassées : {integrity['foreign_keys_broken']}."
               if integrity["foreign_keys_broken"] > 0 else ""))
    if _table_exists(conn, "tasks"):
        overdue = _count(
            conn, "SELECT COUNT(*) AS n FROM tasks"
                  " WHERE deleted_at IS NULL"
                  " AND status IN ('À faire','En cours')"
                  " AND due_at IS NOT NULL AND due_at < ?",
            (iso(moment),))
        if overdue:
            add("attention", "echeances.depassees",
                "Échéances de tâches dépassées",
                f"{overdue} tâche(s) ouverte(s) ont dépassé leur "
                "échéance.")
        soon = _count(
            conn, "SELECT COUNT(*) AS n FROM tasks"
                  " WHERE deleted_at IS NULL"
                  " AND status IN ('À faire','En cours')"
                  " AND due_at IS NOT NULL AND due_at >= ? AND due_at < ?",
            (iso(moment), iso(moment + timedelta(hours=24))))
        if soon:
            add("info", "echeances.proches",
                "Échéances dans les 24 h",
                f"{soon} tâche(s) arrivent à échéance sous 24 h.")
    state = maintenance_state(conn, moment)
    if state["en_cours"]:
        add("info", "maintenance.en_cours", "Maintenance en cours",
            "Fenêtre active jusqu'à "
            + state["en_cours"]["ends_at"][:16].replace("T", " ")
            + " (UTC) ; seuls les EMPEREUR sont admis.")
    elif state["prochaine"]:
        start = _parse_moment(state["prochaine"]["starts_at"])
        if start and start - moment <= timedelta(hours=24):
            add("info", "maintenance.proche", "Maintenance proche",
                "Fenêtre prévue le "
                + state["prochaine"]["starts_at"][:16].replace("T", " ")
                + " (UTC).")
    errors = _errors_24h(conn, moment)
    if errors >= ERRORS_WARN_24H:
        add("attention", "erreurs.repetees",
            "Erreurs répétées (24 h)",
            f"{errors} événement(s) d'erreur/échec/blocage journalisés "
            "sur 24 h.")
    order = {"critique": 0, "attention": 1, "info": 2}
    alerts.sort(key=lambda a: (order.get(a["niveau"], 3), a["code"]))
    return alerts


# ------------------------------------------- 8. onboarding guidé / tour
ONBOARDING_STEPS = (
    {"id": "bienvenue", "titre": "Bienvenue dans IMPERIUM OS",
     "route": "/v80/onboarding",
     "texte": "Vous êtes dans l'environnement informatique impérial, "
              "sous la supervision de l'Ordinateur Impérial 7874. "
              "Ce tour guidé vous présente l'essentiel, étape par "
              "étape ; vous pouvez le reprendre à tout moment."},
    {"id": "tableau_de_bord", "titre": "Votre tableau de bord",
     "route": "/dashboard",
     "texte": "Le tableau de bord rassemble vos modules, vos "
              "notifications et l'état de l'Empire. Personnalisez-le "
              "selon vos habitudes."},
    {"id": "taches_notes", "titre": "Tâches et notes",
     "route": "/tasks",
     "texte": "Créez vos tâches avec échéances et priorités, et vos "
              "notes de travail. 7874 vous signalera les échéances "
              "proches ou dépassées."},
    {"id": "documents", "titre": "Documents et archives",
     "route": "/archives",
     "texte": "Les archives impériales sont classées en douze "
              "catégories ; les documents confidentiels restent "
              "protégés et hors des purges automatiques."},
    {"id": "assistant_7874", "titre": "Parler à 7874",
     "route": "/chat",
     "texte": "L'Ordinateur Impérial répond en local via Ollama, "
              "étiqueté comme tel. Sans Ollama, il vous le dira "
              "honnêtement plutôt que d'inventer."},
    {"id": "securite", "titre": "Sécurité de votre compte",
     "route": "/account",
     "texte": "Activez la double authentification (TOTP ou clé "
              "WebAuthn) et conservez vos codes de secours hors ligne."},
    {"id": "donnees_personnelles", "titre": "Vos données personnelles",
     "route": "/v80/confidentialite",
     "texte": "Vous pouvez exporter vos données personnelles en JSON "
              "et demander la préparation d'un effacement, avec "
              "rapport d'impact avant toute suppression."},
    {"id": "fin", "titre": "Tour terminé",
     "route": "/v80/onboarding",
     "texte": "Vous connaissez l'essentiel. Le centre d'aide reste "
              "disponible à tout moment ; 7874 veille."},
)
_STEP_IDS = [s["id"] for s in ONBOARDING_STEPS]


def _onboarding_row(conn, user_id):
    return _row(conn, "SELECT * FROM v80_onboarding WHERE user_id = ?",
                (user_id,)) \
        if _table_exists(conn, "v80_onboarding") else None


def _onboarding_view(row):
    if row is None:
        return {"status": "non_commence", "current_step": 0,
                "completed": [], "total": len(ONBOARDING_STEPS),
                "etape": ONBOARDING_STEPS[0], "progression_pct": 0}
    try:
        completed = [s for s in json.loads(row["completed_json"] or "[]")
                     if s in _STEP_IDS]
    except (ValueError, TypeError):
        completed = []
    current = _bounded_int(row["current_step"], 0, 0,
                           len(ONBOARDING_STEPS) - 1)
    return {"status": row["status"], "current_step": current,
            "completed": completed, "total": len(ONBOARDING_STEPS),
            "etape": ONBOARDING_STEPS[current],
            "progression_pct": round(100 * len(completed)
                                     / len(ONBOARDING_STEPS)),
            "started_at": row["started_at"], "updated_at": row["updated_at"],
            "completed_at": row["completed_at"]}


def onboarding_state(conn, user):
    """Progression persistée de l'utilisateur (reprise possible)."""
    _require(user, "onboarding.use")
    ensure_schema(conn)
    return _onboarding_view(_onboarding_row(conn, user.id))


def onboarding_start(conn, user, restart=False, ip="", now=None):
    """Démarre ou reprend ; ``restart=True`` repart de zéro."""
    _require(user, "onboarding.use")
    ensure_schema(conn)
    moment = iso(_moment(now))
    row = _onboarding_row(conn, user.id)
    if row is None or restart:
        conn.execute(
            "INSERT INTO v80_onboarding(user_id, current_step,"
            " completed_json, status, started_at, updated_at,"
            " completed_at) VALUES (?, 0, '[]', 'en_cours', ?, ?, '')"
            " ON CONFLICT(user_id) DO UPDATE SET current_step = 0,"
            " completed_json = '[]', status = 'en_cours',"
            " started_at = excluded.started_at,"
            " updated_at = excluded.updated_at, completed_at = ''",
            (user.id, moment, moment))
        _audit(conn, user, "v80.onboarding.demarrage",
               f"recommencement={1 if restart and row else 0}", ip)
    elif row["status"] == "abandonne":
        conn.execute(
            "UPDATE v80_onboarding SET status = 'en_cours',"
            " updated_at = ? WHERE user_id = ?", (moment, user.id))
    return onboarding_state(conn, user)


def onboarding_advance(conn, user, ip="", now=None):
    """Valide l'étape courante et avance ; dernière étape = terminé."""
    _require(user, "onboarding.use")
    ensure_schema(conn)
    if _onboarding_row(conn, user.id) is None:
        onboarding_start(conn, user, ip=ip, now=now)
    view = onboarding_state(conn, user)
    if view["status"] == "termine":
        return view
    completed = list(view["completed"])
    step_id = ONBOARDING_STEPS[view["current_step"]]["id"]
    if step_id not in completed:
        completed.append(step_id)
    moment = iso(_moment(now))
    if view["current_step"] >= len(ONBOARDING_STEPS) - 1:
        conn.execute(
            "UPDATE v80_onboarding SET completed_json = ?,"
            " status = 'termine', completed_at = ?, updated_at = ?"
            " WHERE user_id = ?",
            (json.dumps(completed), moment, moment, user.id))
        _audit(conn, user, "v80.onboarding.termine",
               f"etapes={len(completed)}", ip)
    else:
        conn.execute(
            "UPDATE v80_onboarding SET current_step = ?,"
            " completed_json = ?, status = 'en_cours', updated_at = ?"
            " WHERE user_id = ?",
            (view["current_step"] + 1, json.dumps(completed), moment,
             user.id))
    return onboarding_state(conn, user)


def onboarding_goto(conn, user, step_index, ip="", now=None):
    """Tour interactif : aller à une étape (bornée), sans la valider."""
    _require(user, "onboarding.use")
    ensure_schema(conn)
    if _onboarding_row(conn, user.id) is None:
        onboarding_start(conn, user, ip=ip, now=now)
    index = _bounded_int(step_index, 0, 0, len(ONBOARDING_STEPS) - 1)
    conn.execute(
        "UPDATE v80_onboarding SET current_step = ?,"
        " status = CASE WHEN status = 'termine' THEN status"
        " ELSE 'en_cours' END, updated_at = ? WHERE user_id = ?",
        (index, iso(_moment(now)), user.id))
    return onboarding_state(conn, user)


def onboarding_abandon(conn, user, ip="", now=None):
    """Met le tour en pause (reprenable), progression conservée."""
    _require(user, "onboarding.use")
    ensure_schema(conn)
    if _onboarding_row(conn, user.id) is None:
        return onboarding_state(conn, user)
    conn.execute(
        "UPDATE v80_onboarding SET status = 'abandonne', updated_at = ?"
        " WHERE user_id = ? AND status != 'termine'",
        (iso(_moment(now)), user.id))
    _audit(conn, user, "v80.onboarding.pause", "", ip)
    return onboarding_state(conn, user)


# ------------------------------------------- 9. licences / mentions
def legal_mentions(user=None):
    """Données de la page mentions. Licence du projet : à définir par
    Sa Majesté — affichée comme telle, jamais inventée."""
    if user is not None:
        _require(user, "legal.view")
    return {
        "produit": "IMPERIUM OS",
        "responsable": "Ordinateur Impérial 7874 — Gardien des Systèmes "
                       "(G-002)",
        "souverain": "Sa Majesté Impériale, le 150e Empereur",
        "licence_projet": "À définir par Sa Majesté Impériale "
                          "(aucune licence n'est revendiquée à ce jour).",
        "composants": [
            {"nom": "Python (bibliothèque standard uniquement)",
             "detail": "Aucune dépendance tierce ; licence PSF de "
                       "l'interpréteur Python."},
            {"nom": "SQLite (via le module sqlite3 de Python)",
             "detail": "Base locale ; SQLite est dans le domaine public."},
            {"nom": "Ollama (optionnel, local)",
             "detail": "Modèles locaux étiquetés ; non embarqué, "
                       "installé séparément par l'utilisateur."},
        ],
        "ressources_externes": "Aucune : ni police, ni script, ni image "
                               "chargés depuis l'extérieur.",
        "donnees": "Données hébergées localement dans la base SQLite "
                   "de l'installation ; export personnel disponible "
                   "depuis la page confidentialité.",
    }


# ------------------------------------------------------- service adaptateur
class V80AdminService:
    """Adaptateur site : une transaction ``Database`` par opération
    (écritures et audit atomiques). Les fonctions pures ci-dessus
    restent l'API testable sur connexion sqlite."""

    def __init__(self, db, app_version=""):
        self.db = db
        self.app_version = app_version
        ensure_schema(db)

    def _write(self, function, *args, **kwargs):
        with self.db.transaction() as conn:
            return function(conn, *args, **kwargs)

    def _read(self, function, *args, **kwargs):
        with self.db.transaction(immediate=False) as conn:
            return function(conn, *args, **kwargs)

    # centre / statut / alertes / métriques
    def overview(self, user, now=None):
        """Adaptateur : état système agrégé, sans aucun secret."""
        return self._read(admin_overview, user,
                          app_version=self.app_version, now=now)

    def status(self, user, ollama_probe=None, bridge_probe=None, now=None):
        """Adaptateur : page de statut interne, sondes injectables."""
        return self._read(internal_status, user,
                          ollama_probe=ollama_probe,
                          bridge_probe=bridge_probe, now=now)

    def alerts(self, user, now=None):
        """Adaptateur : alertes proactives sur données réelles."""
        return self._read(proactive_alerts, user, now=now)

    def record_sample(self, user=None, now=None):
        """Adaptateur : enregistre un échantillon de santé borné."""
        return self._write(record_health_sample, user, now=now)

    def health(self, user, limit=90):
        """Adaptateur : historique des échantillons de santé."""
        return self._read(health_history, user, limit=limit)

    # rétention
    def retention_policies(self, user):
        """Adaptateur : politiques de rétention par catégorie."""
        return self._read(list_retention_policies, user)

    def set_retention(self, user, category, days, action, enabled=True,
                      ip="", now=None):
        """Adaptateur : crée ou met à jour une politique de rétention."""
        return self._write(set_retention_policy, user, category, days,
                           action, enabled=enabled, ip=ip, now=now)

    def preview_retention(self, user, category, now=None):
        """Adaptateur : aperçu d'une rétention, sans rien appliquer."""
        return self._read(preview_retention, user, category, now=now)

    def apply_retention(self, user, category, dry_run=True,
                        confirm_purge=False, ip="", now=None):
        """Adaptateur : applique une rétention (purge seulement confirmée)."""
        return self._write(apply_retention, user, category,
                           dry_run=dry_run, confirm_purge=confirm_purge,
                           ip=ip, now=now)

    # conformité
    def export_personal(self, user, target_id=None, ip="", now=None):
        """Adaptateur : export des données personnelles d'un compte."""
        return self._write(export_personal_data, user, target_id,
                           ip=ip, now=now)

    def export_personal_json(self, user, target_id=None, ip="", now=None):
        """Adaptateur : même export, sérialisé en JSON."""
        return self._write(export_personal_json, user, target_id,
                           ip=ip, now=now)

    def erasure_report(self, user, target_id=None, ip="", now=None):
        """Adaptateur : rapport d'impact avant effacement, sans suppression."""
        return self._write(erasure_impact_report, user, target_id,
                           ip=ip, now=now)

    # maintenance
    def schedule_maintenance(self, user, starts_at, ends_at, message="",
                             ip="", now=None):
        """Adaptateur : planifie une fenêtre de maintenance."""
        return self._write(schedule_maintenance, user, starts_at, ends_at,
                           message=message, ip=ip, now=now)

    def cancel_maintenance(self, user, window_id, ip="", now=None):
        """Adaptateur : annule une fenêtre de maintenance."""
        return self._write(cancel_maintenance, user, window_id,
                           ip=ip, now=now)

    def maintenance_windows(self, user, now=None):
        """Adaptateur : fenêtres de maintenance et leurs statuts."""
        return self._read(list_maintenance, user, now=now)

    def maintenance_gate(self, user, now=None):
        """Adaptateur : dit si l'accès est bloqué par une maintenance en cours."""
        return self._read(maintenance_gate, user, now=now)

    # onboarding / mentions
    def onboarding(self, user):
        """Adaptateur : état du parcours de démarrage de l'utilisateur."""
        return self._read(onboarding_state, user)

    def onboarding_start(self, user, restart=False, ip="", now=None):
        """Adaptateur : démarre ou recommence le parcours de démarrage."""
        return self._write(onboarding_start, user, restart=restart,
                           ip=ip, now=now)

    def onboarding_advance(self, user, ip="", now=None):
        """Adaptateur : passe à l'étape suivante du parcours."""
        return self._write(onboarding_advance, user, ip=ip, now=now)

    def onboarding_goto(self, user, step_index, ip="", now=None):
        """Adaptateur : va à une étape précise du parcours."""
        return self._write(onboarding_goto, user, step_index,
                           ip=ip, now=now)

    def onboarding_abandon(self, user, ip="", now=None):
        """Adaptateur : abandonne le parcours de démarrage."""
        return self._write(onboarding_abandon, user, ip=ip, now=now)

    def legal(self, user):
        """Adaptateur : données de la page licences et mentions."""
        return legal_mentions(user)
