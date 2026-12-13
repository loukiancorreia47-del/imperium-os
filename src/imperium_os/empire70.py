"""IMPERIUM OS V7 « automatisation et mémoire » — Gardien des Systèmes.

En résumé, pour un lecteur non technique : ce fichier fait
travailler le site tout seul, de façon réglée et journalisée
(règles automatiques, rapports programmés, quotas d'espace,
archives de sauvegarde). Rien ne démarre sans le serveur.

Bibliothèque standard uniquement, SQLite locale, aucune ressource
externe, aucun fait inventé : chaque compteur vient d'une ligne
réelle, chaque action est journalisée.

Fonctionnalités :
1. Ordonnanceur de fond (voir ``scheduler.py``) branché ici sur les
   services existants : récurrences et rappels V6.5 (``empire65``),
   rapports programmés, règles avancées, contrôle des quotas.
   ``build_scheduler(db)`` retourne l'ordonnanceur prêt ; le
   coordinateur décide de ``start()``/``stop()`` (cycle de vie du
   serveur) — rien ne démarre tout seul à l'import.
2. Moteur de règles avancé : conditions multiples ET/OU (groupes
   imbriqués d'un niveau), actions du site (notification, tâche,
   note, journal de qualité, rapport archivé, mission Gardien),
   anti-boucle (profondeur, refroidissement, plafond quotidien,
   marqueur anti-doublon), journal ``v70_rule_runs``.
3. Rapports programmés générés et archivés (texte ou PDF via
   ``empire55.generate_pdf``), idempotents par période, rétention.
4. Centre de contrôle unifié des automatisations (lecture/état :
   règles V7 et V5.5, automatisations V5, récurrences, webhooks sans
   secret, file des Gardiens, ordonnanceur, rapports programmés).
5. Historique complet par utilisateur (audit filtré, pagination,
   export CSV/JSON ; autrui réservé à ``audit.view``).
6. Quotas et espace disque réels (base + WAL, fichiers, rapports,
   disque hôte), seuils et alertes anti-doublon ; archivage froid
   (ZIP compressé + manifeste SHA-256 + restauration vérifiée dans
   une base séparée, jamais par-dessus la base vivante).
7. Recherche fédérée à facettes (type, statut, date) sur les sources
   existantes, filtrée par permissions, confidentiel exclu sans
   ``archives.confidential``.

V7.5 branchée ici : validation stricte des règles et marqueur
anti-doublon hardening75, isolation par propriétaire, débits bornés
(rapports manuels, recherche, règles manuelles), archive froide
bornée, état d'ordonnanceur sans jeton, quotas/centre/disque alignés
administrateurs, recherche déléguée à ``search75`` (curseur).

Schéma : ``migrate_v10(conn)`` ci-dessous, additif et idempotent,
tables ``v70_*`` uniquement. ATTENTION coordinateur : le schéma
actuel est DÉJÀ en v9 (``db.SCHEMA_VERSION = 9``, V6.5) ; le nom
``migrate_v9`` est celui imposé par la mission. La fonction ne
touche pas ``PRAGMA user_version`` : au coordinateur de brancher
l'appel dans ``Database.initialize`` et de passer le schéma en v10
(renommer ou aliaser cette fonction à cette occasion).

Permissions : ``PERMISSIONS_V7`` à fusionner dans
``identity.PERMISSIONS`` ; sans fusion, le service retombe sur cette
table (même contrat que V6.0/V6.5).

Routes à câbler par le coordinateur : voir ``web70.py``.
"""
from __future__ import annotations

import base64
import calendar as _calendar
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .db import iso, utcnow
from .hardening75 import (Hardening75Error, RateLimiter, csv_cell_safe75,
                          read_cold_archive_safe, rule_marker75,
                          rule_spec_is_sound, scheduler_status_public,
                          validate_rule_spec_strict,
                          write_restored_db_safe)
from .scheduler import Scheduler, SchedulerError  # noqa: F401 (ré-export)

# ------------------------------------------------------------ permissions
_READ_V7 = {"v70.view", "scheduler.view", "rules.advanced.use",
            "reports.scheduled.use", "automation.center.view",
            "history.view", "quotas.view", "search.faceted.view"}
# Gestion de SES propres règles/rapports et export de SON historique :
# tous les rôles (la propriété est revérifiée dans le service).
_OWN_V7 = {"rules.advanced.manage", "reports.scheduled.manage",
           "history.export"}
_MANAGE_V7 = {"scheduler.manage", "quotas.manage"}
PERMISSIONS_V7 = {
    "EMPEREUR": frozenset(_READ_V7 | _OWN_V7 | _MANAGE_V7
                          | {"coldarchive.manage"}),
    "ADMINISTRATEUR": frozenset(_READ_V7 | _OWN_V7 | _MANAGE_V7),
    "AGENT": frozenset(_READ_V7 | _OWN_V7),
}

# ----------------------------------------------------------------- schéma
SCHEMA_V70 = """
CREATE TABLE IF NOT EXISTS v70_scheduler_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    owner_token TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL DEFAULT '',
    stopped_at TEXT NOT NULL DEFAULT '',
    heartbeat_at TEXT NOT NULL DEFAULT '',
    last_tick_at TEXT NOT NULL DEFAULT '',
    tick_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS v70_job_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_key TEXT NOT NULL,
    slot_key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'en_cours'
        CHECK (status IN ('en_cours','termine','echoue')),
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    owner_token TEXT NOT NULL DEFAULT '',
    UNIQUE(job_key, slot_key)
);
CREATE TABLE IF NOT EXISTS v70_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    logic TEXT NOT NULL DEFAULT 'all' CHECK (logic IN ('all','any')),
    spec_json TEXT NOT NULL,
    actions_json TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    cooldown_minutes INTEGER NOT NULL DEFAULT 60
        CHECK (cooldown_minutes BETWEEN 0 AND 10080),
    max_runs_per_day INTEGER NOT NULL DEFAULT 4
        CHECK (max_runs_per_day BETWEEN 1 AND 96),
    last_run_at TEXT NOT NULL DEFAULT '',
    last_fired_at TEXT NOT NULL DEFAULT '',
    run_count INTEGER NOT NULL DEFAULT 0,
    fire_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v70_rule_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id INTEGER NOT NULL REFERENCES v70_rules(id) ON DELETE CASCADE,
    marker TEXT NOT NULL UNIQUE,
    matched INTEGER NOT NULL DEFAULT 0,
    depth INTEGER NOT NULL DEFAULT 0,
    metrics_json TEXT NOT NULL DEFAULT '{}',
    result TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v70_report_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'synthese'
        CHECK (kind IN ('synthese','activite','automatisations','quotas')),
    frequency TEXT NOT NULL DEFAULT 'quotidienne'
        CHECK (frequency IN ('quotidienne','hebdomadaire','mensuelle')),
    format TEXT NOT NULL DEFAULT 'texte'
        CHECK (format IN ('texte','pdf')),
    enabled INTEGER NOT NULL DEFAULT 1,
    next_run_on TEXT NOT NULL,
    last_run_on TEXT NOT NULL DEFAULT '',
    retention INTEGER NOT NULL DEFAULT 30
        CHECK (retention BETWEEN 1 AND 365),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v70_report_archives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    schedule_id INTEGER REFERENCES v70_report_schedules(id)
        ON DELETE SET NULL,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'synthese',
    format TEXT NOT NULL DEFAULT 'texte',
    filename TEXT NOT NULL,
    content BLOB NOT NULL,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    period_key TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_v70_report_period
    ON v70_report_archives(schedule_id, period_key)
    WHERE schedule_id IS NOT NULL AND period_key != '';
CREATE TABLE IF NOT EXISTS v70_quotas (
    scope TEXT PRIMARY KEY,
    limit_bytes INTEGER NOT NULL CHECK (limit_bytes > 0),
    warn_percent INTEGER NOT NULL DEFAULT 80
        CHECK (warn_percent BETWEEN 1 AND 99),
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS v70_quota_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope TEXT NOT NULL,
    day TEXT NOT NULL,
    level TEXT NOT NULL CHECK (level IN ('alerte','critique')),
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(scope, day, level)
);
CREATE TABLE IF NOT EXISTS v70_cold_archives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    manifest_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'creee'
        CHECK (status IN ('creee','verifiee','restauree')),
    created_at TEXT NOT NULL,
    verified_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_v70_job_runs_job
    ON v70_job_runs(job_key, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_v70_rules_owner
    ON v70_rules(owner_id, enabled);
CREATE INDEX IF NOT EXISTS idx_v70_rule_runs_rule
    ON v70_rule_runs(rule_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_v70_schedules_due
    ON v70_report_schedules(enabled, next_run_on);
CREATE INDEX IF NOT EXISTS idx_v70_archives_owner
    ON v70_report_archives(owner_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_v70_cold_owner
    ON v70_cold_archives(owner_id, created_at DESC);
"""


def migrate_v10(conn) -> None:
    """Migration additive V7, idempotente.

    Accepte une connexion ``sqlite3`` brute (branchement dans
    ``Database.initialize``) ou l'objet ``Database``. Ne crée que des
    tables/index ``v70_*`` (``IF NOT EXISTS``), ne modifie ni ne
    supprime rien, ne touche pas ``PRAGMA user_version`` (déjà 9 :
    le passage en v10 appartient au coordinateur, voir docstring du
    module). Sûre à rejouer, y compris dans une transaction ouverte.
    """
    statements = [s.strip() for s in SCHEMA_V70.split(";") if s.strip()]
    if hasattr(conn, "query") and hasattr(conn, "path"):
        # Objet Database : transaction unique, tout ou rien.
        with conn.transaction():
            for statement in statements:
                conn.execute(statement)
        return
    for statement in statements:
        conn.execute(statement)


def ensure_schema(db) -> None:
    """Alias conventionnel (V6.5) : ``migrate_v9`` sur la Database."""
    migrate_v9(db)


# ------------------------------------------------------------------ bornes
MAX_RULES_PER_USER = 100
MAX_CONDITIONS = 10
MAX_ACTIONS = 5
MAX_SCHEDULES_PER_USER = 50
MAX_REPORT_BYTES = 5 * 1024 * 1024
MAX_HISTORY_LIMIT = 500
MAX_SEARCH_PER_SOURCE = 500
MAX_SEARCH_RESULTS = 200
MAX_COLD_ROWS_PER_TABLE = 20000
MAX_COLD_ZIP_BYTES = 64 * 1024 * 1024
DEFAULT_GLOBAL_QUOTA = 2 * 1024 * 1024 * 1024
DEFAULT_USER_QUOTA = 100 * 1024 * 1024
# V7.5 : bornes des appels coûteux répétables (par compte, fenêtre
# glissante en mémoire partagée par base) et rétention des rapports
# manuels (les programmes ont leur propre rétention).
MANUAL_REPORT_LIMIT = 10
MANUAL_REPORT_WINDOW = 3600.0
MANUAL_REPORT_RETENTION = 50
SEARCH_LIMIT = 60
SEARCH_WINDOW = 60.0
MANUAL_RULES_LIMIT = 20
MANUAL_RULES_WINDOW = 60.0
# Actions de règle exigeant la permission métier correspondante :
# un AGENT (lecture seule) ne crée ni tâche ni mission Gardien.
RULE_ACTION_PERMISSIONS = {"tache": "tasks.manage",
                           "mission_gardien": "guardians.queue.manage"}

RULE_FIELDS = {
    "taches_ouvertes": "Tâches ouvertes",
    "taches_echues": "Tâches échues",
    "taches_en_cours": "Tâches en cours",
    "decisions_en_attente": "Décisions en attente",
    "objectifs_en_cours": "Objectifs en cours",
    "maintenances_en_retard": "Maintenances en retard",
    "missions_en_file": "Missions Gardiens en file",
    "notifications_non_lues": "Mes notifications non lues",
    "messages_non_lus": "Mes messages non lus",
    "fichiers_total": "Mes fichiers déposés",
    "rapports_archives": "Mes rapports archivés",
    "espace_base_mo": "Taille de la base (Mio)",
    "heure": "Heure actuelle (UTC, 0-23)",
    "jour_semaine": "Jour de semaine (0=lundi, 6=dimanche)",
}
RULE_OPS = (">", ">=", "<", "<=", "==", "!=")
RULE_ACTIONS = {
    "notification": "Créer une notification pour moi",
    "tache": "Créer une tâche de suivi",
    "note": "Créer une note",
    "journal": "Écrire au journal de qualité",
    "rapport": "Générer et archiver un rapport de synthèse",
    "mission_gardien": "Mettre une mission en file des Gardiens",
}
REPORT_KINDS = {
    "synthese": "Synthèse de l'Empire",
    "activite": "Activité récente",
    "automatisations": "Automatisations",
    "quotas": "Quotas et espace disque",
}
REPORT_FREQUENCIES = ("quotidienne", "hebdomadaire", "mensuelle")
# Tables exportées en archivage froid : jamais users/sessions/coffre/
# secrets/webhooks (leurs secrets ne quittent pas la base vivante).
COLD_TABLES = ("decisions", "documents", "tasks", "goals", "notes",
               "calendar_events", "equipment", "interventions",
               "departments", "personnel", "audit_log",
               "v70_rules", "v70_report_schedules")


class V70Error(ValueError):
    """Erreur métier V7, message affichable en français."""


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


def _today(today=None):
    if isinstance(today, datetime):
        return today.date()
    if isinstance(today, date):
        return today
    text = _clean(today, 10)
    try:
        return date.fromisoformat(text) if text else \
            datetime.now(timezone.utc).date()
    except ValueError:
        return datetime.now(timezone.utc).date()


def _human_bytes(size):
    size = float(size or 0)
    for unit in ("o", "Kio", "Mio", "Gio", "Tio"):
        if abs(size) < 1024 or unit == "Tio":
            return f"{size:.1f} {unit}".replace(".0 ", " ")
        size /= 1024
    return f"{size:.1f} Tio"


def next_report_date(frequency, from_day):
    """Prochaine échéance après ``from_day`` (jour calendaire)."""
    day = _today(from_day)
    if frequency == "quotidienne":
        return day + timedelta(days=1)
    if frequency == "hebdomadaire":
        return day + timedelta(days=7)
    if frequency == "mensuelle":
        year = day.year + (1 if day.month == 12 else 0)
        month = 1 if day.month == 12 else day.month + 1
        last = _calendar.monthrange(year, month)[1]
        return date(year, month, min(day.day, last))
    raise V70Error("Fréquence de rapport inconnue.")


class V70Service:
    """Logique métier V7. Lectures filtrées par permissions réelles,
    écritures auditées, aucune donnée inventée."""

    def __init__(self, db, scheduler=None):
        self.db = db
        ensure_schema(db)
        self._scheduler = scheduler

    # -------------------------------------------------------- permissions
    @staticmethod
    def _can(user, permission):
        return bool(user is not None
                    and getattr(user, "is_active", False)
                    and (user.can(permission)
                         or permission in PERMISSIONS_V7.get(
                             user.role, frozenset())))

    @classmethod
    def _require(cls, user, permission):
        if user is None or not getattr(user, "is_active", False):
            raise V70Error("Session inactive : reconnectez-vous, "
                           "s'il vous plaît.")
        if not cls._can(user, permission):
            raise V70Error("Votre rôle ne vous autorise pas cette action.")

    def _limiter(self, name, limit, window):
        # Partagé par base : recréer un V70Service ne remet pas les
        # compteurs à zéro (même principe que l'ordonnanceur partagé).
        store = getattr(self.db, "_v75_rate_limiters", None)
        if store is None:
            store = {}
            try:
                self.db._v75_rate_limiters = store
            except Exception:
                store = self.__dict__.setdefault("_limiters", {})
        if name not in store:
            store[name] = RateLimiter(limit=limit, window_seconds=window)
        return store[name]

    def _rate_check(self, name, limit, window, user, message):
        if not self._limiter(name, limit, window).allow(
                f"{name}:{user.id}"):
            raise V70Error(message)

    def _rows(self, sql, params=()):
        try:
            return [dict(r) for r in self.db.query(sql, params)]
        except sqlite3.Error:
            return []

    def _count(self, sql, params=()):
        try:
            row = self.db.query_one(sql, params)
            return int(row[0]) if row else 0
        except sqlite3.Error:
            return 0

    def _table_exists(self, name):
        return bool(self._rows(
            "SELECT name FROM sqlite_master WHERE type='table'"
            " AND name = ?", (name,)))

    def hub_summary(self, user):
        """Compteurs du centre V7 : règles, rapports, disque, ordonnanceur."""
        self._require(user, "v70.view")
        return {
            "rules_active": self._count(
                "SELECT COUNT(*) FROM v70_rules WHERE owner_id = ?"
                " AND enabled = 1", (user.id,)),
            "schedules_active": self._count(
                "SELECT COUNT(*) FROM v70_report_schedules"
                " WHERE owner_id = ? AND enabled = 1", (user.id,)),
            "reports_archived": self._count(
                "SELECT COUNT(*) FROM v70_report_archives"
                " WHERE owner_id = ?", (user.id,)),
            "jobs_done_today": self._count(
                "SELECT COUNT(*) FROM v70_job_runs WHERE status = 'termine'"
                " AND substr(finished_at, 1, 10) = ?",
                (_today().isoformat(),)),
            "disk": self.disk_usage(user),
            "scheduler": self.scheduler_status(user),
        }

    # ------------------------------------------- 1. ordonnanceur branché
    def system_actor(self):
        """L'EMPEREUR actif, acteur des jobs de fond (ou None)."""
        rows = self._rows(
            "SELECT * FROM users WHERE role = 'EMPEREUR'"
            " AND is_active = 1 ORDER BY id LIMIT 1")
        if not rows:
            return None
        from .identity import _to_user  # même package, contrat stable
        row = self.db.query_one(
            "SELECT * FROM users WHERE id = ?", (rows[0]["id"],))
        return _to_user(row)

    def build_scheduler(self, tick_seconds=30.0):
        """Ordonnanceur prêt à démarrer, jobs réels enregistrés.

        Le coordinateur appelle ``start()`` au démarrage du serveur
        et ``stop()`` à l'arrêt. Créneaux : jour calendaire UTC pour
        récurrences/rappels/rapports/quotas, heure pour les règles —
        l'idempotence par créneau empêche tout doublon, y compris si
        deux processus se relaient.
        """
        if self._scheduler is not None:
            return self._scheduler
        # Instance partagée par base : le coordinateur
        # (build_scheduler) et le service web voient le même
        # ordonnanceur, donc le même état « en marche ».
        shared = getattr(self.db, "_v70_scheduler", None)
        if shared is not None:
            self._scheduler = shared
            return shared
        scheduler = Scheduler(self.db, tick_seconds=tick_seconds)
        day_slot = lambda now: now.date().isoformat()  # noqa: E731
        hour_slot = lambda now: now.strftime("%Y-%m-%dT%H")  # noqa: E731
        scheduler.register_job("recurrences-v65", 3600,
                               self._job_recurrences, day_slot)
        scheduler.register_job("rappels-v65", 3600,
                               self._job_reminders, day_slot)
        scheduler.register_job("rapports-programmes", 3600,
                               self._job_reports, day_slot)
        scheduler.register_job("regles-avancees", 3600,
                               self._job_rules, hour_slot)
        scheduler.register_job("quotas-disque", 86400,
                               self._job_quotas, day_slot)
        self._scheduler = scheduler
        try:
            self.db._v70_scheduler = scheduler
        except Exception:
            pass
        return scheduler

    def _job_recurrences(self):
        actor = self.system_actor()
        if actor is None:
            return "Aucun EMPEREUR actif : génération ignorée."
        from .empire65 import V65Service
        result = V65Service(self.db).generate_due(
            actor, horizon_days=0, catchup_days=7, ip="ordonnanceur")
        return (f"{len(result['created'])} occurrence(s) créée(s), "
                f"{result['skipped']} déjà présente(s).")

    def _job_reminders(self):
        from .empire65 import V65Service
        from .identity import _to_user
        service = V65Service(self.db)
        sent = 0
        for row in self.db.query(
                "SELECT * FROM users WHERE is_active = 1"
                " ORDER BY id LIMIT 50"):
            result = service.dispatch_reminders(
                _to_user(row), ip="ordonnanceur")
            sent += len(result.get("created", []))
        return f"{sent} groupe(s) de rappels envoyé(s) (anti-doublon V6.5)."

    def _job_reports(self):
        actor = self.system_actor()
        if actor is None:
            return "Aucun EMPEREUR actif : rapports ignorés."
        result = self.run_due_reports(actor, ip="ordonnanceur")
        return (f"{len(result['created'])} rapport(s) généré(s), "
                f"{result['skipped']} déjà archivé(s).")

    def _job_rules(self):
        actor = self.system_actor()
        if actor is None:
            return "Aucun EMPEREUR actif : règles ignorées."
        fired = self.run_rules_for_all_owners(ip="ordonnanceur")
        return f"{fired} déclenchement(s) de règles avancées."

    def _job_quotas(self):
        actor = self.system_actor()
        if actor is None:
            return "Aucun EMPEREUR actif : quotas ignorés."
        alerts = self.check_quotas(actor, ip="ordonnanceur")
        return f"{len(alerts)} alerte(s) de quota émise(s)."

    def scheduler_status(self, user=None):
        """État public de l'ordonnanceur, sans jeton de propriété."""
        if user is not None:
            self._require(user, "scheduler.view")
        scheduler = self._scheduler \
            or getattr(self.db, "_v70_scheduler", None) \
            or Scheduler(self.db)
        status = scheduler.status()
        status["recent_runs"] = self._rows(
            "SELECT job_key, slot_key, status, started_at, finished_at,"
            " detail, error FROM v70_job_runs ORDER BY id DESC LIMIT 20")
        # V7.5 : owner_token/persisted ne quittent jamais le service,
        # quel que soit le rôle (le jeton réclame les créneaux).
        return scheduler_status_public(status)

    def run_scheduler_once(self, user, ip=""):
        """Exécution manuelle immédiate (mêmes créneaux idempotents)."""
        self._require(user, "scheduler.manage")
        results = self.build_scheduler().run_once()
        self.db.audit("v70.ordonnanceur.execution", user.id, user.username,
                      "; ".join(f"{r['job']}={r['status']}"
                                for r in results)[:500], ip)
        return results

    # ------------------------------------------ 2. règles avancées (ET/OU)
    @staticmethod
    def validate_rule_spec(spec, actions):
        """Valide conditions (groupes ET/OU) et actions. Aucun eval :
        champs, opérateurs et actions sont des listes fermées.

        V7.5 : validation stricte hardening75 (aucun tronquage
        silencieux, booléens stricts, actions dupliquées refusées,
        listes bornées avant itération)."""
        try:
            return validate_rule_spec_strict(
                spec, actions, RULE_FIELDS, RULE_OPS, RULE_ACTIONS)
        except Hardening75Error as exc:
            raise V70Error(str(exc)) from None

    @classmethod
    def _check_rule_action_permissions(cls, user, actions):
        for action in actions:
            permission = RULE_ACTION_PERMISSIONS.get(action.get("kind"))
            if permission and not user.can(permission):
                raise V70Error(
                    "Votre rôle ne vous autorise pas l'action de règle "
                    f"« {RULE_ACTIONS[action['kind']]} » "
                    f"(permission {permission} requise).")

    @staticmethod
    def evaluate_spec(spec, metrics):
        """Évaluation pure ET/OU, négations comprises."""
        if not isinstance(metrics, dict):
            metrics = {}

        def one(condition):
            """Évalue une condition unique contre les métriques réelles."""
            # POURQUOI _bounded_int : une métrique sale (texte,
            # None, infini) vaut 0 plutôt que de planter toute
            # l'évaluation ; le spec, lui, est déjà validé en amont.
            actual = _bounded_int(metrics.get(condition["field"], 0),
                                  0, -10 ** 18, 10 ** 18)
            value, op = condition["value"], condition["op"]
            result = {">": actual > value, ">=": actual >= value,
                      "<": actual < value, "<=": actual <= value,
                      "==": actual == value, "!=": actual != value}[op]
            return not result if condition.get("negate") else result

        def group(raw):
            """Évalue un groupe de conditions en ET (all) ou en OU (any)."""
            results = [one(c) for c in raw.get("conditions", [])]
            results += [group(g) for g in raw.get("groups", [])]
            if not results:
                return False
            return all(results) if raw.get("logic") == "all" \
                else any(results)

        return group(spec)

    def rule_metrics(self, user, now=None):
        """Métriques réelles servant aux conditions des règles avancées."""
        moment = now or utcnow()
        today = moment.date().isoformat()
        return {
            "taches_ouvertes": self._count(
                "SELECT COUNT(*) FROM tasks WHERE deleted_at IS NULL"
                " AND status != 'Terminée'"),
            "taches_echues": self._count(
                "SELECT COUNT(*) FROM tasks WHERE deleted_at IS NULL"
                " AND due_at IS NOT NULL AND due_at != ''"
                " AND substr(due_at,1,10) < ? AND status != 'Terminée'",
                (today,)),
            "taches_en_cours": self._count(
                "SELECT COUNT(*) FROM tasks WHERE deleted_at IS NULL"
                " AND status = 'En cours'"),
            "decisions_en_attente": self._count(
                "SELECT COUNT(*) FROM decisions WHERE deleted_at IS NULL"
                " AND status IN ('PROPOSÉ','À VÉRIFIER','EN COURS')"),
            "objectifs_en_cours": self._count(
                "SELECT COUNT(*) FROM goals WHERE status = 'EN COURS'"),
            "maintenances_en_retard": self._count(
                "SELECT COUNT(*) FROM equipment WHERE next_service != ''"
                " AND next_service < ?", (today,)),
            "missions_en_file": self._count(
                "SELECT COUNT(*) FROM v55_guardian_queue"
                " WHERE status IN ('En file','Prête')"),
            "notifications_non_lues": self._count(
                "SELECT COUNT(*) FROM notifications WHERE user_id = ?"
                " AND read_at IS NULL", (user.id,)),
            "messages_non_lus": self._count(
                "SELECT COUNT(*) FROM v55_messages"
                " WHERE recipient_id = ? AND read_at IS NULL"
                " AND recipient_deleted = 0", (user.id,)),
            "fichiers_total": self._count(
                "SELECT COUNT(*) FROM v55_files WHERE owner_id = ?",
                (user.id,)),
            "rapports_archives": self._count(
                "SELECT COUNT(*) FROM v70_report_archives"
                " WHERE owner_id = ?", (user.id,)),
            "espace_base_mo": int(self.db.size_bytes() // (1024 * 1024)),
            "heure": moment.hour,
            "jour_semaine": moment.weekday(),
        }

    def create_rule(self, user, name, spec, actions,
                    cooldown_minutes=60, max_runs_per_day=4, ip=""):
        """Crée une règle avancée validée pour l'utilisateur, puis la relit."""
        self._require(user, "rules.advanced.manage")
        name = _clean(name, 200)
        if not name:
            raise V70Error("Le nom de la règle est obligatoire.")
        clean_spec, clean_actions = self.validate_rule_spec(spec, actions)
        self._check_rule_action_permissions(user, clean_actions)
        if self._count("SELECT COUNT(*) FROM v70_rules WHERE owner_id = ?",
                       (user.id,)) >= MAX_RULES_PER_USER:
            raise V70Error("Nombre maximal de règles atteint "
                           f"({MAX_RULES_PER_USER}).")
        rule_id = self.db.execute(
            "INSERT INTO v70_rules(owner_id, name, logic, spec_json,"
            " actions_json, enabled, cooldown_minutes, max_runs_per_day,"
            " created_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)",
            (user.id, name, clean_spec["logic"],
             json.dumps(clean_spec, ensure_ascii=False),
             json.dumps(clean_actions, ensure_ascii=False),
             _bounded_int(cooldown_minutes, 60, 0, 10080),
             _bounded_int(max_runs_per_day, 4, 1, 96), iso(utcnow())))
        self.db.audit("v70.regle.creee", user.id, user.username, name, ip)
        return self.get_rule(user, rule_id)

    @staticmethod
    def _rule_view(row):
        view = dict(row)
        view["enabled"] = bool(row["enabled"])
        try:
            view["spec"] = json.loads(row["spec_json"])
            view["actions"] = json.loads(row["actions_json"])
        except ValueError:
            view["spec"] = {"logic": "all", "conditions": []}
            view["actions"] = []
        return view

    def get_rule(self, user, rule_id):
        """Relit une règle avancée appartenant à l'utilisateur."""
        self._require(user, "rules.advanced.use")
        rows = self._rows(
            "SELECT * FROM v70_rules WHERE id = ? AND owner_id = ?",
            (_bounded_int(rule_id, 0, 0, 10 ** 9), user.id))
        if not rows:
            raise V70Error("Règle introuvable ou ne vous appartenant pas.")
        return self._rule_view(rows[0])

    def list_rules(self, user):
        """Liste les règles avancées de l'utilisateur, récentes d'abord."""
        self._require(user, "rules.advanced.use")
        return [self._rule_view(r) for r in self._rows(
            "SELECT * FROM v70_rules WHERE owner_id = ?"
            " ORDER BY id DESC LIMIT 100", (user.id,))]

    def toggle_rule(self, user, rule_id, ip=""):
        """Active ou désactive une règle avancée (journalisé)."""
        self._require(user, "rules.advanced.manage")
        rule = self.get_rule(user, rule_id)
        self.db.execute("UPDATE v70_rules SET enabled = ? WHERE id = ?",
                        (0 if rule["enabled"] else 1, rule["id"]))
        self.db.audit("v70.regle.bascule", user.id, user.username,
                      rule["name"], ip)
        return not rule["enabled"]

    def delete_rule(self, user, rule_id, ip=""):
        """Supprime une règle avancée de l'utilisateur (journalisé)."""
        self._require(user, "rules.advanced.manage")
        rule = self.get_rule(user, rule_id)
        self.db.execute("DELETE FROM v70_rules WHERE id = ?",
                        (rule["id"],))
        self.db.audit("v70.regle.supprimee", user.id, user.username,
                      rule["name"], ip)

    def _apply_rule_action(self, user, action, rule_name, ip=""):
        # Revérifié à l'exécution : une règle créée avant un
        # changement de rôle (ou insérée en base) ne contourne rien.
        self._check_rule_action_permissions(user, [action])
        text = action["text"] or f"Règle « {rule_name} » déclenchée."
        now = iso(utcnow())
        kind = action["kind"]
        if kind == "notification":
            self.db.execute(
                "INSERT INTO notifications(user_id, kind, title, body,"
                " link, created_at) VALUES (?, 'regle-v70', ?, ?,"
                " '/v70/regles', ?)",
                (user.id, f"Règle avancée : {rule_name}"[:200],
                 text[:2000], now))
        elif kind == "tache":
            self.db.execute(
                "INSERT INTO tasks(title, category, priority, status,"
                " notes, created_at, created_by, updated_at) VALUES"
                " (?, 'Empire', 'Normale', 'À faire', ?, ?, ?, ?)",
                (text[:200], f"Règle avancée V7 : {rule_name}", now,
                 user.username, now))
        elif kind == "note":
            self.db.execute(
                "INSERT INTO notes(title, body, category, created_at,"
                " created_by, updated_at) VALUES (?, ?, 'Automatisation',"
                " ?, ?, ?)",
                (text[:200], f"Règle avancée V7 : {rule_name}", now,
                 user.username, now))
        elif kind == "journal":
            self.db.execute(
                "INSERT INTO quality_log(created_at, kind, summary,"
                " details) VALUES (?, 'regle-v70', ?, ?)",
                (now, text[:500], rule_name))
        elif kind == "rapport":
            self.generate_report(user, "synthese", "texte", ip=ip,
                                 manual=False)
        elif kind == "mission_gardien":
            if not self._table_exists("v55_guardian_queue"):
                raise V70Error("File des Gardiens indisponible.")
            self.db.execute(
                "INSERT INTO v55_guardian_queue(guardian, title, detail,"
                " priority, status, created_by, created_at, updated_at)"
                " VALUES ('Gardien des Systèmes', ?, ?, 'Normale',"
                " 'En file', ?, ?, ?)",
                (text[:200], f"Règle avancée V7 : {rule_name}",
                 user.username, now, now))
        return kind

    def run_rules(self, user, ip="", now=None, depth=0, manual=True):
        """Évalue vos règles actives. Anti-boucle : profondeur > 0
        refusée (une action ne redéclenche jamais les règles),
        refroidissement et plafond quotidien par règle, marqueur
        anti-doublon V7.5 (métriques volatiles exclues : une action
        ne peut plus changer son propre marqueur). Une règle au spec
        corrompu est journalisée et sautée, sans bloquer les autres
        règles ni les autres propriétaires. Chaque évaluation est
        journalisée dans ``v70_rule_runs``. ``manual=False`` est
        réservé au job d'ordonnanceur (pas de limite de débit)."""
        self._require(user, "rules.advanced.use")
        if depth > 0:
            raise V70Error(
                "Anti-boucle : les règles ne se redéclenchent pas "
                "depuis leurs propres actions.")
        if manual:
            self._rate_check(
                "regles-manuelles", MANUAL_RULES_LIMIT,
                MANUAL_RULES_WINDOW, user,
                "Évaluations manuelles trop fréquentes : patientez "
                "une minute, s'il vous plaît.")
        moment = now or utcnow()
        metrics = self.rule_metrics(user, moment)
        today = moment.date().isoformat()
        produced = []
        for rule in self.list_rules(user):
            if not rule["enabled"]:
                continue
            sound = rule_spec_is_sound(
                rule["spec"], rule["actions"], RULE_FIELDS, RULE_OPS,
                RULE_ACTIONS)
            matched = sound and self.evaluate_spec(
                rule["spec"], metrics)
            result_text = "" if sound else "spec-invalide"
            if matched:
                fired_today = self._count(
                    "SELECT COUNT(*) FROM v70_rule_runs WHERE rule_id = ?"
                    " AND matched = 1 AND substr(created_at,1,10) = ?"
                    " AND result LIKE 'actions:%'",
                    (rule["id"], today))
                cooling = False
                if rule["last_fired_at"]:
                    try:
                        elapsed = (moment - datetime.fromisoformat(
                            rule["last_fired_at"])).total_seconds() / 60
                        cooling = elapsed < rule["cooldown_minutes"]
                    except ValueError:
                        cooling = False
                if cooling:
                    result_text = "refroidissement"
                elif fired_today >= rule["max_runs_per_day"]:
                    result_text = "plafond-quotidien"
                else:
                    relevant = {}
                    stack = [rule["spec"]]
                    while stack:
                        group = stack.pop()
                        for cond in group.get("conditions", []):
                            relevant[cond["field"]] = metrics.get(
                                cond["field"], 0)
                        stack += group.get("groups", [])
                    marker = rule_marker75(rule["id"], today, relevant)
                    try:
                        with self.db.transaction():
                            self.db.execute(
                                "INSERT INTO v70_rule_runs(rule_id,"
                                " marker, matched, depth, metrics_json,"
                                " result, created_at) VALUES"
                                " (?, ?, 1, 0, ?, ?, ?)",
                                (rule["id"], marker,
                                 json.dumps(relevant, sort_keys=True),
                                 "actions:" + ",".join(
                                     a["kind"] for a in rule["actions"]),
                                 iso(moment)))
                            for action in rule["actions"]:
                                self._apply_rule_action(
                                    user, action, rule["name"], ip)
                            self.db.execute(
                                "UPDATE v70_rules SET last_run_at = ?,"
                                " last_fired_at = ?,"
                                " run_count = run_count + 1,"
                                " fire_count = fire_count + 1"
                                " WHERE id = ?",
                                (iso(moment), iso(moment), rule["id"]))
                        produced.append(
                            f"{rule['name']} : conditions remplies, "
                            f"{len(rule['actions'])} action(s).")
                        continue
                    except sqlite3.IntegrityError:
                        result_text = "deja-declenche"
                    except V70Error:
                        # Action refusée (permission, file absente…) :
                        # transaction annulée, autres règles intactes.
                        result_text = "action-refusee"
            # Journalisation des évaluations sans action (bornée par
            # un marqueur unique règle+minute+résultat).
            marker = hashlib.sha256(json.dumps(
                [rule["id"], moment.strftime("%Y-%m-%dT%H:%M"),
                 matched, result_text]).encode()).hexdigest()
            try:
                self.db.execute(
                    "INSERT INTO v70_rule_runs(rule_id, marker, matched,"
                    " depth, metrics_json, result, created_at) VALUES"
                    " (?, ?, ?, 0, ?, ?, ?)",
                    (rule["id"], marker, 1 if matched else 0,
                     json.dumps(metrics, sort_keys=True)[:2000],
                     result_text or ("conditions-remplies" if matched
                                     else "conditions-non-remplies"),
                     iso(moment)))
            except sqlite3.IntegrityError:
                pass
            self.db.execute(
                "UPDATE v70_rules SET last_run_at = ?,"
                " run_count = run_count + 1 WHERE id = ?",
                (iso(moment), rule["id"]))
        if produced:
            self.db.audit("v70.regles.executees", user.id, user.username,
                          f"{len(produced)} déclenchement(s)", ip)
        return produced

    def run_rules_for_all_owners(self, ip="", actor=None):
        """Job de fond : règles de chaque propriétaire actif (borné).

        Isolation par propriétaire : l'échec d'un compte (spec
        corrompu, action refusée) est journalisé et n'empêche pas
        les autres. Si un acteur humain est fourni, il doit avoir
        ``scheduler.manage`` (défense en profondeur)."""
        if actor is not None:
            self._require(actor, "scheduler.manage")
        from .identity import _to_user
        fired, errors = 0, []
        owner_ids = [r["owner_id"] for r in self._rows(
            "SELECT DISTINCT owner_id FROM v70_rules WHERE enabled = 1"
            " LIMIT 50")]
        for owner_id in owner_ids:
            row = self.db.query_one(
                "SELECT * FROM users WHERE id = ? AND is_active = 1",
                (owner_id,))
            if row is None:
                continue
            owner = _to_user(row)
            try:
                fired += len(self.run_rules(owner, ip=ip, manual=False))
            except Exception as exc:  # isolation par propriétaire
                errors.append(f"{owner.username}: {exc}")
        if errors:
            self.db.audit("v70.regles.erreurs", None, "ordonnanceur",
                          "; ".join(errors)[:500], ip)
        return fired

    def rule_runs(self, user, limit=30):
        """Historique d'exécution des règles de l'utilisateur, borné."""
        self._require(user, "rules.advanced.use")
        return self._rows(
            "SELECT r.*, ru.name AS rule_name FROM v70_rule_runs r"
            " JOIN v70_rules ru ON ru.id = r.rule_id"
            " WHERE ru.owner_id = ? ORDER BY r.id DESC LIMIT ?",
            (user.id, _bounded_int(limit, 30, 1, 200)))

    # ------------------------------------- 3. rapports programmés archivés
    def report_sections(self, user, kind="synthese"):
        """Sections d'un rapport, depuis les seules données visibles."""
        if kind not in REPORT_KINDS:
            raise V70Error("Type de rapport inconnu.")
        today = _today().isoformat()
        if kind == "activite":
            if self._can(user, "audit.view"):
                rows = self._rows(
                    "SELECT created_at, actor_username, event, details"
                    " FROM audit_log ORDER BY id DESC LIMIT 50")
            else:
                rows = self._rows(
                    "SELECT created_at, actor_username, event, details"
                    " FROM audit_log WHERE actor_id = ?"
                    " ORDER BY id DESC LIMIT 50", (user.id,))
            return [("Activité récente (50 derniers événements)", [
                f"{r['created_at'][:19]} — {r['actor_username'] or 'système'}"
                f" — {r['event']} — {r['details'][:120]}" for r in rows]
                or ["Aucun événement pour le moment."])]
        if kind == "automatisations":
            center = self.automation_center(user)
            lines = [
                f"Règles avancées actives (vous) : "
                f"{center['rules70']['active']}",
                f"Règles visuelles V5.5 actives (vous) : "
                f"{center['visual_rules']['active']}",
                f"Automatisations V5 actives : "
                f"{center['automations_v5']['active']}",
                f"Récurrences V6.5 actives : "
                f"{center['recurrences']['active']}",
                f"Webhooks actifs : {center['webhooks']['active']}",
                f"Missions Gardiens en file : "
                f"{center['guardian_queue']['pending']}",
                f"Rapports programmés actifs (vous) : "
                f"{center['report_schedules']['active']}",
                f"Ordonnanceur en marche : "
                f"{'oui' if center['scheduler']['running'] else 'non'}",
            ]
            return [("Centre de contrôle des automatisations", lines)]
        if kind == "quotas":
            usage = self.disk_usage(user)
            lines = [f"{entry['label']} : {_human_bytes(entry['bytes'])}"
                     for entry in usage["entries"]]
            if usage.get("host_total"):
                lines.append(
                    f"Disque hôte libre : "
                    f"{_human_bytes(usage['host_free'])}"
                    f" / {_human_bytes(usage['host_total'])}")
            for quota in usage["quotas"]:
                lines.append(
                    f"Quota {quota['scope']} : "
                    f"{_human_bytes(quota['used_bytes'])} / "
                    f"{_human_bytes(quota['limit_bytes'])} "
                    f"({quota['percent']} %, niveau {quota['level']})")
            return [("Quotas et espace disque (mesures réelles)", lines)]
        # POURQUOI compter avant d'écrire : chaque requête reste
        # lisible sur ses propres lignes, et le texte du rapport
        # ci-dessous se relit comme le rapport lui-même.
        counts = {
            "decisions": self._count(
                "SELECT COUNT(*) FROM decisions"
                " WHERE deleted_at IS NULL"),
            "archives": self._count(
                "SELECT COUNT(*) FROM documents"
                " WHERE deleted_at IS NULL"),
            "taches_ouvertes": self._count(
                "SELECT COUNT(*) FROM tasks"
                " WHERE deleted_at IS NULL AND status != ?",
                ("Terminée",)),
            "taches_echues": self._count(
                "SELECT COUNT(*) FROM tasks"
                " WHERE deleted_at IS NULL AND due_at != ?"
                " AND substr(due_at,1,10) < ? AND status != ?",
                ("", today, "Terminée")),
            "objectifs": self._count(
                "SELECT COUNT(*) FROM goals WHERE status = ?",
                ("EN COURS",)),
            "equipements": self._count(
                "SELECT COUNT(*) FROM equipment"),
            "audit": self._count("SELECT COUNT(*) FROM audit_log"),
            "regles": self._count(
                "SELECT COUNT(*) FROM v70_rules"
                " WHERE owner_id = ? AND enabled = 1", (user.id,)),
            "rapports": self._count(
                "SELECT COUNT(*) FROM v70_report_archives"
                " WHERE owner_id = ?", (user.id,)),
            "notifications": self._count(
                "SELECT COUNT(*) FROM notifications"
                " WHERE user_id = ? AND read_at IS NULL", (user.id,)),
        }
        return [
            ("État de l'Empire", [
                f"Décisions au registre : {counts['decisions']}",
                f"Archives : {counts['archives']}",
                f"Tâches ouvertes : {counts['taches_ouvertes']}",
                f"Tâches échues : {counts['taches_echues']}",
                f"Objectifs en cours : {counts['objectifs']}",
                f"Équipements de maintenance : {counts['equipements']}",
                f"Événements d'audit au total : {counts['audit']}",
            ]),
            ("Vos modules V7", [
                f"Règles avancées actives : {counts['regles']}",
                f"Rapports archivés : {counts['rapports']}",
                f"Notifications non lues : {counts['notifications']}",
            ]),
        ]

    def _render_report(self, user, kind, fmt):
        if kind not in REPORT_KINDS:
            raise V70Error("Type de rapport inconnu.")
        title = f"Rapport impérial — {REPORT_KINDS[kind]}"
        sections = self.report_sections(user, kind)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        if fmt == "pdf":
            from .empire55 import generate_pdf
            content = generate_pdf(title, sections)
            filename = f"rapport-{kind}-{stamp}.pdf"
        elif fmt == "texte":
            lines = [title, "IMPERIUM OS — Ordinateur Impérial 7874",
                     f"Généré le {iso(utcnow())}", ""]
            for heading, body in sections:
                lines.append(f"## {heading}")
                lines.extend(f"- {line}" for line in body)
                lines.append("")
            content = ("\n".join(lines)).encode("utf-8")
            filename = f"rapport-{kind}-{stamp}.txt"
        else:
            raise V70Error("Format de rapport inconnu (texte ou pdf).")
        if len(content) > MAX_REPORT_BYTES:
            raise V70Error("Rapport trop volumineux pour l'archivage.")
        return title, filename, content

    def _archive_report(self, user, kind, fmt, schedule_id=None,
                        period_key=""):
        title, filename, content = self._render_report(user, kind, fmt)
        archive_id = self.db.execute(
            "INSERT INTO v70_report_archives(schedule_id, owner_id, title,"
            " kind, format, filename, content, sha256, size, period_key,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (schedule_id, user.id, title, kind, fmt, filename, content,
             hashlib.sha256(content).hexdigest(), len(content),
             period_key, iso(utcnow())))
        return archive_id

    def generate_report(self, user, kind="synthese", fmt="texte", ip="",
                        manual=True):
        """Génère et archive immédiatement un rapport.

        Manuel : débit borné par compte (V7.5) ; rétention des
        archives manuelles bornée dans tous les cas (une règle
        « rapport » ne gonfle pas la base sans limite)."""
        self._require(user, "reports.scheduled.use")
        if kind not in REPORT_KINDS:
            raise V70Error("Type de rapport inconnu.")
        if fmt not in ("texte", "pdf"):
            raise V70Error("Format de rapport inconnu (texte ou pdf).")
        if manual:
            self._rate_check(
                "rapports-manuels", MANUAL_REPORT_LIMIT,
                MANUAL_REPORT_WINDOW, user,
                "Générations manuelles trop fréquentes : patientez "
                "avant de générer un nouveau rapport, s'il vous plaît.")
        archive_id = self._archive_report(user, kind, fmt)
        self.db.execute(
            "DELETE FROM v70_report_archives WHERE owner_id = ?"
            " AND schedule_id IS NULL AND id NOT IN"
            " (SELECT id FROM v70_report_archives WHERE owner_id = ?"
            "  AND schedule_id IS NULL ORDER BY id DESC LIMIT ?)",
            (user.id, user.id, MANUAL_REPORT_RETENTION))
        self.db.audit("v70.rapport.genere", user.id, user.username,
                      f"{kind}/{fmt} archive #{archive_id}", ip)
        return self.get_report_archive(user, archive_id, with_content=False)

    def create_report_schedule(self, user, name, kind="synthese",
                               frequency="quotidienne", fmt="texte",
                               next_run_on="", retention=30, ip=""):
        """Programme un rapport récurrent validé, puis le relit."""
        self._require(user, "reports.scheduled.manage")
        name = _clean(name, 200)
        if not name:
            raise V70Error("Le nom du rapport programmé est obligatoire.")
        if kind not in REPORT_KINDS:
            raise V70Error("Type de rapport inconnu.")
        if frequency not in REPORT_FREQUENCIES:
            raise V70Error("Fréquence inconnue.")
        if fmt not in ("texte", "pdf"):
            raise V70Error("Format inconnu (texte ou pdf).")
        first = _today(next_run_on) if _clean(next_run_on, 10) \
            else _today()
        if self._count(
                "SELECT COUNT(*) FROM v70_report_schedules"
                " WHERE owner_id = ?", (user.id,)) \
                >= MAX_SCHEDULES_PER_USER:
            raise V70Error("Nombre maximal de rapports programmés atteint.")
        schedule_id = self.db.execute(
            "INSERT INTO v70_report_schedules(owner_id, name, kind,"
            " frequency, format, enabled, next_run_on, retention,"
            " created_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)",
            (user.id, name, kind, frequency, fmt, first.isoformat(),
             _bounded_int(retention, 30, 1, 365), iso(utcnow())))
        self.db.audit("v70.rapport.programme", user.id, user.username,
                      f"{name} ({kind}, {frequency}, {fmt})", ip)
        return self.get_report_schedule(user, schedule_id)

    def get_report_schedule(self, user, schedule_id):
        """Relit un rapport programmé de l'utilisateur et son archivage."""
        self._require(user, "reports.scheduled.use")
        rows = self._rows(
            "SELECT * FROM v70_report_schedules WHERE id = ?"
            " AND owner_id = ?",
            (_bounded_int(schedule_id, 0, 0, 10 ** 9), user.id))
        if not rows:
            raise V70Error("Rapport programmé introuvable.")
        view = dict(rows[0])
        view["enabled"] = bool(view["enabled"])
        view["archived"] = self._count(
            "SELECT COUNT(*) FROM v70_report_archives"
            " WHERE schedule_id = ?", (view["id"],))
        return view

    def list_report_schedules(self, user):
        """Liste les rapports programmés de l'utilisateur."""
        self._require(user, "reports.scheduled.use")
        return [dict(r, enabled=bool(r["enabled"])) for r in self._rows(
            "SELECT s.*, (SELECT COUNT(*) FROM v70_report_archives a"
            " WHERE a.schedule_id = s.id) AS archived"
            " FROM v70_report_schedules s WHERE s.owner_id = ?"
            " ORDER BY s.next_run_on, s.id LIMIT 100", (user.id,))]

    def toggle_report_schedule(self, user, schedule_id, ip=""):
        """Active ou désactive un rapport programmé (journalisé)."""
        self._require(user, "reports.scheduled.manage")
        schedule = self.get_report_schedule(user, schedule_id)
        self.db.execute(
            "UPDATE v70_report_schedules SET enabled = ? WHERE id = ?",
            (0 if schedule["enabled"] else 1, schedule["id"]))
        self.db.audit("v70.rapport.bascule", user.id, user.username,
                      schedule["name"], ip)
        return not schedule["enabled"]

    def delete_report_schedule(self, user, schedule_id, ip=""):
        """Supprime un rapport programmé de l'utilisateur (journalisé)."""
        self._require(user, "reports.scheduled.manage")
        schedule = self.get_report_schedule(user, schedule_id)
        self.db.execute("DELETE FROM v70_report_schedules WHERE id = ?",
                        (schedule["id"],))
        self.db.audit("v70.rapport.deprogramme", user.id, user.username,
                      schedule["name"], ip)

    def list_report_archives(self, user, limit=50):
        """Liste les rapports archivés de l'utilisateur, sans leur contenu."""
        self._require(user, "reports.scheduled.use")
        return self._rows(
            "SELECT id, schedule_id, owner_id, title, kind, format,"
            " filename, sha256, size, period_key, created_at"
            " FROM v70_report_archives WHERE owner_id = ?"
            " ORDER BY id DESC LIMIT ?",
            (user.id, _bounded_int(limit, 50, 1, 200)))

    def get_report_archive(self, user, archive_id, with_content=True):
        """Relit un rapport archivé ; contenu seulement si demandé."""
        self._require(user, "reports.scheduled.use")
        rows = self._rows(
            "SELECT * FROM v70_report_archives WHERE id = ?",
            (_bounded_int(archive_id, 0, 0, 10 ** 9),))
        if not rows:
            raise V70Error("Rapport archivé introuvable.")
        archive = dict(rows[0])
        if archive["owner_id"] != user.id \
                and user.role not in ("EMPEREUR", "ADMINISTRATEUR"):
            raise V70Error("Ce rapport ne vous appartient pas.")
        if with_content:
            archive["content"] = bytes(archive["content"])
            if hashlib.sha256(archive["content"]).hexdigest() \
                    != archive["sha256"]:
                raise V70Error(
                    "Intégrité du rapport archivé compromise (SHA-256).")
        else:
            archive.pop("content", None)
        return archive

    def run_due_reports(self, actor, today=None, ip=""):
        """Génère les rapports programmés dus, tous propriétaires.

        Idempotent : l'index unique (programme, période) empêche tout
        doublon ; l'échéance avance toujours à la période suivante,
        même en cas de rattrapage (une seule génération par appel et
        par programme, jamais une rafale). Rétention appliquée.
        V7.5 : l'acteur est contrôlé ici aussi (``scheduler.manage``),
        pas seulement par la route — un AGENT ne génère pas les
        rapports des autres propriétaires.
        """
        self._require(actor, "scheduler.manage")
        from .identity import _to_user
        day = _today(today)
        created, skipped = [], 0
        due = self._rows(
            "SELECT * FROM v70_report_schedules WHERE enabled = 1"
            " AND next_run_on <= ? ORDER BY next_run_on, id LIMIT 200",
            (day.isoformat(),))
        for schedule in due:
            owner_row = self.db.query_one(
                "SELECT * FROM users WHERE id = ? AND is_active = 1",
                (schedule["owner_id"],))
            period = schedule["next_run_on"]
            following = next_report_date(
                schedule["frequency"], _today(period))
            while following <= day:  # rattrapage sans rafale
                following = next_report_date(
                    schedule["frequency"], following)
            if owner_row is None:
                skipped += 1
            else:
                owner = _to_user(owner_row)
                try:
                    with self.db.transaction():
                        archive_id = self._archive_report(
                            owner, schedule["kind"], schedule["format"],
                            schedule_id=schedule["id"],
                            period_key=period)
                        self.db.execute(
                            "UPDATE v70_report_schedules"
                            " SET last_run_on = ?, next_run_on = ?"
                            " WHERE id = ?",
                            (period, following.isoformat(),
                             schedule["id"]))
                    created.append({"schedule_id": schedule["id"],
                                    "archive_id": archive_id,
                                    "period": period})
                except sqlite3.IntegrityError:
                    skipped += 1
                    self.db.execute(
                        "UPDATE v70_report_schedules SET next_run_on = ?"
                        " WHERE id = ? AND next_run_on = ?",
                        (following.isoformat(), schedule["id"], period))
                    continue
            # Rétention : ne garder que les N archives du programme.
            self.db.execute(
                "DELETE FROM v70_report_archives WHERE schedule_id = ?"
                " AND id NOT IN (SELECT id FROM v70_report_archives"
                "  WHERE schedule_id = ? ORDER BY id DESC LIMIT ?)",
                (schedule["id"], schedule["id"],
                 int(schedule["retention"])))
        if created and actor is not None:
            self.db.audit("v70.rapports.programmes", actor.id,
                          actor.username,
                          f"{len(created)} rapport(s) généré(s), "
                          f"{skipped} déjà archivé(s)", ip)
        return {"created": created, "skipped": skipped}

    # --------------------------- 4. centre de contrôle des automatisations
    def automation_center(self, user):
        """État unifié, lecture seule. Secrets webhook jamais exposés ;
        portées personnelles sauf compteurs globaux non sensibles."""
        self._require(user, "automation.center.view")
        admin = user.role in ("EMPEREUR", "ADMINISTRATEUR")
        rules = self.list_rules(user) \
            if self._can(user, "rules.advanced.use") else []
        schedules = self.list_report_schedules(user) \
            if self._can(user, "reports.scheduled.use") else []
        return {
            "scheduler": self.scheduler_status(user)
            if self._can(user, "scheduler.view") else {"running": False},
            "rules70": {
                "total": len(rules),
                "active": sum(1 for r in rules if r["enabled"]),
                "items": rules[:20],
                "recent_runs": self.rule_runs(user, 10)
                if rules else [],
            },
            "visual_rules": {
                "active": self._count(
                    "SELECT COUNT(*) FROM v55_visual_rules"
                    " WHERE owner_id = ? AND enabled = 1", (user.id,)),
                "total": self._count(
                    "SELECT COUNT(*) FROM v55_visual_rules"
                    " WHERE owner_id = ?", (user.id,)),
            },
            "automations_v5": {
                "active": self._count(
                    "SELECT COUNT(*) FROM automations WHERE enabled = 1"),
                "total": self._count("SELECT COUNT(*) FROM automations"),
                "items": self._rows(
                    "SELECT id, name, trigger_kind, action_kind, enabled,"
                    " last_run, run_count FROM automations"
                    " ORDER BY id DESC LIMIT 20") if admin else [],
            },
            "recurrences": {
                "active": self._count(
                    "SELECT COUNT(*) FROM v65_recurrence_rules"
                    " WHERE enabled = 1"),
                "total": self._count(
                    "SELECT COUNT(*) FROM v65_recurrence_rules"),
                # Titres d'autrui : réservés aux administrateurs,
                # comme automatisations V5 et webhooks ci-dessus.
                "items": self._rows(
                    "SELECT id, title, target_kind, frequency, enabled,"
                    " last_generated FROM v65_recurrence_rules"
                    " ORDER BY id DESC LIMIT 20") if admin else [],
            },
            "webhooks": {
                "active": self._count(
                    "SELECT COUNT(*) FROM webhooks WHERE enabled = 1"),
                "total": self._count("SELECT COUNT(*) FROM webhooks"),
                # Ni URL ni secret : nom, événement, état seulement.
                "items": self._rows(
                    "SELECT id, name, event, enabled, last_status"
                    " FROM webhooks ORDER BY id DESC LIMIT 20")
                if admin else [],
            },
            "guardian_queue": {
                "pending": self._count(
                    "SELECT COUNT(*) FROM v55_guardian_queue"
                    " WHERE status IN ('En file','Prête')"),
                "running": self._count(
                    "SELECT COUNT(*) FROM v55_guardian_queue"
                    " WHERE status = 'En cours'"),
                "failed": self._count(
                    "SELECT COUNT(*) FROM v55_guardian_queue"
                    " WHERE status = 'Échouée'"),
                "items": self._rows(
                    "SELECT id, guardian, title, priority, status,"
                    " scheduled_for, attempts, created_at"
                    " FROM v55_guardian_queue ORDER BY id DESC LIMIT 20")
                if admin else [],
            },
            "report_schedules": {
                "total": len(schedules),
                "active": sum(1 for s in schedules if s["enabled"]),
                "items": schedules[:20],
            },
        }

    # --------------------------------------- 5. historique par utilisateur
    def user_history(self, actor, target_user_id=None, event="",
                     date_from="", date_to="", limit=100, offset=0):
        """Historique d'audit complet et filtré, paginé avec total.

        Le sien toujours ; celui d'autrui exige ``audit.view``.
        """
        self._require(actor, "history.view")
        target = _bounded_int(target_user_id, actor.id, 1, 10 ** 9) \
            if target_user_id not in (None, "") else actor.id
        if target != actor.id and not actor.can("audit.view"):
            raise V70Error(
                "L'historique d'un autre utilisateur exige la "
                "permission d'audit.")
        clauses = ["actor_id = ?"]
        params = [target]
        event = _clean(event, 128)
        if event:
            clauses.append("event LIKE ? ESCAPE '\\'")
            params.append("%" + event.replace("\\", "\\\\")
                          .replace("%", "\\%").replace("_", "\\_") + "%")
        start, end = _clean(date_from, 10), _clean(date_to, 10)
        if start:
            clauses.append("substr(created_at,1,10) >= ?")
            params.append(start)
        if end:
            clauses.append("substr(created_at,1,10) <= ?")
            params.append(end)
        where = " AND ".join(clauses)
        total = self._count(
            f"SELECT COUNT(*) FROM audit_log WHERE {where}", tuple(params))
        limit = _bounded_int(limit, 100, 1, MAX_HISTORY_LIMIT)
        offset = _bounded_int(offset, 0, 0, 10 ** 7)
        items = self._rows(
            "SELECT id, created_at, actor_id, actor_username, event,"
            f" details, ip FROM audit_log WHERE {where}"
            " ORDER BY id DESC LIMIT ? OFFSET ?",
            tuple(params) + (limit, offset))
        target_rows = self._rows(
            "SELECT id, username, display_name, role FROM users"
            " WHERE id = ?", (target,))
        return {"target": target_rows[0] if target_rows else
                {"id": target, "username": "", "display_name": "",
                 "role": ""},
                "total": total, "limit": limit, "offset": offset,
                "items": items}

    def export_history(self, actor, target_user_id=None, fmt="csv",
                       event="", date_from="", date_to="", ip=""):
        """Export complet (borné à 10 000 lignes, dit dans l'audit)."""
        self._require(actor, "history.export")
        history = self.user_history(actor, target_user_id, event,
                                    date_from, date_to, limit=1)
        rows, offset = [], 0
        while len(rows) < min(history["total"], 10000):
            page = self.user_history(actor, target_user_id, event,
                                     date_from, date_to,
                                     limit=MAX_HISTORY_LIMIT,
                                     offset=offset)
            if not page["items"]:
                break
            rows.extend(page["items"])
            offset += len(page["items"])
        username = history["target"]["username"] or str(
            history["target"]["id"])
        if fmt == "json":
            content = json.dumps(
                {"utilisateur": history["target"], "total": history["total"],
                 "exporte": len(rows), "evenements": rows},
                ensure_ascii=False, indent=2).encode("utf-8")
            filename = f"historique-{username}.json"
            content_type = "application/json"
        elif fmt == "csv":
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(["id", "created_at", "actor_username",
                             "event", "details", "ip"])
            for row in rows:
                cells = []
                for key in ("id", "created_at", "actor_username",
                            "event", "details", "ip"):
                    # Anti-injection de formule, espaces de tête
                    # compris (V7.5).
                    cells.append(csv_cell_safe75(row.get(key, "")))
                writer.writerow(cells)
            content = buffer.getvalue().encode("utf-8-sig")
            filename = f"historique-{username}.csv"
            content_type = "text/csv; charset=utf-8"
        else:
            raise V70Error("Format d'export inconnu (csv ou json).")
        self.db.audit("v70.historique.export", actor.id, actor.username,
                      f"{username} : {len(rows)}/{history['total']} "
                      f"événement(s), format {fmt}", ip)
        return {"filename": filename, "content_type": content_type,
                "content": content, "exported": len(rows),
                "total": history["total"]}

    # ------------------------------- 6. quotas, disque, archivage froid
    def _quota_config(self, scope):
        rows = self._rows("SELECT * FROM v70_quotas WHERE scope = ?",
                          (scope,))
        if rows:
            return rows[0]
        default = DEFAULT_GLOBAL_QUOTA if scope == "global" \
            else DEFAULT_USER_QUOTA
        return {"scope": scope, "limit_bytes": default,
                "warn_percent": 80, "updated_at": "", "updated_by": ""}

    def set_quota(self, user, scope, limit_bytes, warn_percent=80, ip=""):
        """Définit le quota d'espace d'une portée validée (journalisé)."""
        self._require(user, "quotas.manage")
        # Portée ASCII stricte, sans tronquage ni normalisation :
        # « user:١٢٣ » (chiffres non ASCII, isdigit() vrai) ou un
        # scope espacé sont refusés, et le compte doit exister.
        if not isinstance(scope, str) or not re.fullmatch(
                r"global|user:[0-9]{1,10}", scope):
            raise V70Error("Portée de quota inconnue "
                           "(global ou user:<id>).")
        if scope.startswith("user:"):
            target_id = int(scope[5:])
            if target_id < 1 or not self._rows(
                    "SELECT id FROM users WHERE id = ?", (target_id,)):
                raise V70Error("Portée de quota : compte introuvable.")
        # POURQUOI booléen/infini refusés : True vaudrait 1 octet
        # et int(infini) lève OverflowError, pas l'erreur métier.
        if isinstance(limit_bytes, bool):
            raise V70Error("Limite de quota : nombre d'octets attendu.")
        try:
            limit = int(limit_bytes)
        except (TypeError, ValueError, OverflowError):
            raise V70Error("Limite de quota : nombre d'octets attendu.")
        if not 1024 <= limit <= 10 * 1024 ** 4:
            raise V70Error("Limite de quota hors bornes (1 Kio à 10 Tio).")
        warn = _bounded_int(warn_percent, 80, 1, 99)
        self.db.execute(
            "INSERT INTO v70_quotas(scope, limit_bytes, warn_percent,"
            " updated_at, updated_by) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(scope) DO UPDATE SET limit_bytes = excluded.limit_bytes,"
            " warn_percent = excluded.warn_percent,"
            " updated_at = excluded.updated_at,"
            " updated_by = excluded.updated_by",
            (scope, limit, warn, iso(utcnow()), user.username))
        self.db.audit("v70.quota.defini", user.id, user.username,
                      f"{scope} : {_human_bytes(limit)}, alerte à {warn} %",
                      ip)
        return self._quota_config(scope)

    def disk_usage(self, user):
        """Mesures réelles : fichiers de la base, contenus stockés,
        disque hôte. Aucune estimation présentée comme mesure."""
        self._require(user, "quotas.view")
        db_bytes = int(self.db.size_bytes())
        wal_bytes = 0
        if str(self.db.path) != ":memory:":
            for suffix in ("-wal", "-shm"):
                try:
                    wal_bytes += os.path.getsize(str(self.db.path) + suffix)
                except OSError:
                    pass
        files_mine = self._count(
            "SELECT COALESCE(SUM(size),0) FROM v55_files"
            " WHERE owner_id = ?", (user.id,))
        files_all = self._count(
            "SELECT COALESCE(SUM(size),0) FROM v55_files")
        reports_mine = self._count(
            "SELECT COALESCE(SUM(size),0) FROM v70_report_archives"
            " WHERE owner_id = ?", (user.id,))
        reports_all = self._count(
            "SELECT COALESCE(SUM(size),0) FROM v70_report_archives")
        # V7.5 : mesures globales (tous comptes, disque hôte, quota
        # global) réservées aux administrateurs ; un AGENT ne voit
        # que ses propres postes et son quota.
        admin = user.role in ("EMPEREUR", "ADMINISTRATEUR") \
            or self._can(user, "quotas.manage")
        host_total = host_free = None
        if admin:
            try:
                host = shutil.disk_usage(
                    str(Path(self.db.path).parent)
                    if str(self.db.path) != ":memory:" else ".")
                host_total, host_free = host.total, host.free
            except OSError:
                host_total = host_free = 0

        def quota_view(scope, used):
            """Vue d'un quota : usage, limite, pourcentage et niveau d'alerte."""
            config = self._quota_config(scope)
            limit = int(config["limit_bytes"])
            percent = round(100 * used / limit, 1) if limit else 0.0
            level = ("critique" if percent >= 95 else
                     "alerte" if percent >= config["warn_percent"]
                     else "ok")
            return {"scope": scope, "used_bytes": int(used),
                    "limit_bytes": limit, "percent": percent,
                    "warn_percent": int(config["warn_percent"]),
                    "level": level}

        entries = [
            {"key": "fichiers", "label": "Vos fichiers déposés",
             "bytes": files_mine},
            {"key": "rapports", "label": "Vos rapports archivés",
             "bytes": reports_mine},
        ]
        quotas = [quota_view(f"user:{user.id}",
                             files_mine + reports_mine)]
        if admin:
            entries = [
                {"key": "base", "label": "Base SQLite",
                 "bytes": db_bytes},
                {"key": "wal", "label": "Journaux WAL/SHM",
                 "bytes": wal_bytes},
            ] + entries + [
                {"key": "fichiers_tous",
                 "label": "Fichiers déposés (tous comptes)",
                 "bytes": files_all},
                {"key": "rapports_tous",
                 "label": "Rapports archivés (tous comptes)",
                 "bytes": reports_all},
            ]
            quotas.insert(0, quota_view(
                "global", db_bytes + wal_bytes + reports_all))
        return {
            "entries": entries,
            "admin": admin,
            "host_total": host_total, "host_free": host_free,
            "host_used_percent": round(
                100 * (host_total - host_free) / host_total, 1)
            if host_total else None,
            "quotas": quotas,
        }

    def check_quotas(self, actor, ip=""):
        """Émet au plus une alerte par portée, niveau et jour.

        V7.5 : exige ``quotas.manage`` (un AGENT ne consomme plus
        l'alerte du jour) et notifie tous les EMPEREUR /
        ADMINISTRATEUR actifs, pas seulement l'acteur."""
        self._require(actor, "quotas.manage")
        usage = self.disk_usage(actor)
        today = _today().isoformat()
        emitted = []
        for quota in usage["quotas"]:
            if quota["level"] == "ok":
                continue
            detail = (f"Quota {quota['scope']} à {quota['percent']} % "
                      f"({_human_bytes(quota['used_bytes'])} / "
                      f"{_human_bytes(quota['limit_bytes'])}).")
            try:
                with self.db.transaction():
                    self.db.execute(
                        "INSERT INTO v70_quota_alerts(scope, day, level,"
                        " detail, created_at) VALUES (?, ?, ?, ?, ?)",
                        (quota["scope"], today, quota["level"], detail,
                         iso(utcnow())))
                    recipients = [r["id"] for r in self._rows(
                        "SELECT id FROM users WHERE is_active = 1"
                        " AND role IN ('EMPEREUR', 'ADMINISTRATEUR')"
                        " ORDER BY id LIMIT 50")] or [actor.id]
                    for recipient_id in recipients:
                        self.db.execute(
                            "INSERT INTO notifications(user_id, kind,"
                            " title, body, link, created_at) VALUES"
                            " (?, 'quota-v70', ?, ?, '/v70/quotas', ?)",
                            (recipient_id,
                             f"Quota disque : niveau {quota['level']}",
                             detail, iso(utcnow())))
            except sqlite3.IntegrityError:
                continue  # déjà alerté aujourd'hui à ce niveau
            emitted.append({"scope": quota["scope"],
                            "level": quota["level"], "detail": detail})
        if emitted:
            self.db.audit("v70.quota.alerte", actor.id, actor.username,
                          "; ".join(e["detail"] for e in emitted)[:500], ip)
        return emitted

    # -- archivage froid : ZIP + manifeste + restauration vérifiée ------
    def export_cold_archive(self, user, ip=""):
        """ZIP compressé des tables métier (jamais comptes, sessions,
        coffre ni secrets) + manifeste SHA-256 par entrée.

        EMPEREUR uniquement (``coldarchive.manage``). Le ZIP n'est pas
        stocké en base (ce serait l'inverse du froid) : seuls ses
        métadonnées et son empreinte le sont.
        """
        self._require(user, "coldarchive.manage")
        manifest = {"format": "imperium-os-archive-froide-v1",
                    "created_at": iso(utcnow()),
                    "created_by": user.username, "tables": {}}
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w",
                             zipfile.ZIP_DEFLATED) as archive:
            for table in COLD_TABLES:
                if not self._table_exists(table):
                    continue
                columns = [r["name"] for r in self._rows(
                    f"PRAGMA table_info({table})")]
                rows = self._rows(
                    f"SELECT * FROM {table} ORDER BY 1 LIMIT ?",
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
                raw = json.dumps(payload, ensure_ascii=False).encode(
                    "utf-8")
                name = f"tables/{table}.json"
                archive.writestr(name, raw)
                manifest["tables"][table] = {
                    "entry": name, "rows": len(rows),
                    "truncated": truncated,
                    "sha256": hashlib.sha256(raw).hexdigest()}
            manifest_raw = json.dumps(manifest, ensure_ascii=False,
                                      indent=2).encode("utf-8")
            archive.writestr("manifest.json", manifest_raw)
        content = buffer.getvalue()
        if len(content) > MAX_COLD_ZIP_BYTES:
            raise V70Error("Archive froide trop volumineuse.")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        filename = f"imperium-archive-froide-{stamp}.zip"
        digest = hashlib.sha256(content).hexdigest()
        archive_id = self.db.execute(
            "INSERT INTO v70_cold_archives(owner_id, filename, sha256,"
            " size, manifest_json, status, created_at) VALUES"
            " (?, ?, ?, ?, ?, 'creee', ?)",
            (user.id, filename, digest, len(content),
             json.dumps(manifest, ensure_ascii=False), iso(utcnow())))
        self.db.audit("v70.archive_froide.creee", user.id, user.username,
                      f"{filename} ({_human_bytes(len(content))}, "
                      f"{len(manifest['tables'])} tables)", ip)
        return {"id": archive_id, "filename": filename,
                "content": content, "sha256": digest,
                "size": len(content), "manifest": manifest}

    @staticmethod
    def _read_cold_archive(data):
        """Vérifie structure, chemins et empreintes. Retourne
        (manifeste, {table: payload}). Aucune écriture.

        V7.5 : lecteur borné hardening75 (décompressé par entrée /
        total / ratio, doublons et liens refusés, payloads validés
        avant toute écriture)."""
        try:
            return read_cold_archive_safe(data, COLD_TABLES)
        except Hardening75Error as exc:
            raise V70Error(str(exc)) from None

    def verify_cold_archive(self, user, data, ip=""):
        """Vérifie une archive froide (empreintes) sans rien restaurer."""
        self._require(user, "coldarchive.manage")
        manifest, payloads = self._read_cold_archive(data)
        digest = hashlib.sha256(bytes(data)).hexdigest()
        self.db.execute(
            "UPDATE v70_cold_archives SET status = 'verifiee',"
            " verified_at = ? WHERE sha256 = ?",
            (iso(utcnow()), digest))
        self.db.audit("v70.archive_froide.verifiee", user.id,
                      user.username,
                      f"{len(payloads)} tables, empreintes valides", ip)
        return {"manifest": manifest,
                "tables": {t: len(p["rows"])
                           for t, p in payloads.items()},
                "sha256": digest}

    def restore_cold_archive(self, user, data, target_dir, ip=""):
        """Restaure dans une base SQLite SÉPARÉE sous ``target_dir``
        (jamais par-dessus la base vivante), puis vérifie intégrité
        et comptes ligne à ligne contre le manifeste.

        V7.5 : écriture hardening75 — 0600, aucun écrasement,
        fichier partiel supprimé en cas d'échec, erreurs propres."""
        self._require(user, "coldarchive.manage")
        manifest, payloads = self._read_cold_archive(data)
        try:
            path, counts = write_restored_db_safe(payloads, target_dir)
        except Hardening75Error as exc:
            raise V70Error(str(exc)) from None
        digest = hashlib.sha256(bytes(data)).hexdigest()
        self.db.execute(
            "UPDATE v70_cold_archives SET status = 'restauree',"
            " verified_at = ? WHERE sha256 = ?",
            (iso(utcnow()), digest))
        self.db.audit("v70.archive_froide.restauree", user.id,
                      user.username,
                      f"{Path(path).name} : {sum(counts.values())} lignes "
                      "vérifiées", ip)
        return {"path": path, "counts": counts,
                "integrity": "ok", "manifest": manifest}

    def list_cold_archives(self, user, limit=20):
        """Liste les archives froides de l'utilisateur, bornée."""
        self._require(user, "coldarchive.manage")
        return self._rows(
            "SELECT id, filename, sha256, size, status, created_at,"
            " verified_at FROM v70_cold_archives WHERE owner_id = ?"
            " ORDER BY id DESC LIMIT ?",
            (user.id, _bounded_int(limit, 20, 1, 100)))

    # --------------------------- 7. recherche fédérée à facettes
    def federated_search(self, user, query="", types=None, status="",
                         date_from="", date_to="", limit=50,
                         cursor=None):
        """Recherche fédérée V7.5 (délégation à ``search75``).

        Visibilité/confidentialité filtrées en SQL, facettes exactes,
        pagination par curseur stable (``next_cursor``), corps scanné
        borné, délai dur. ``Search75Error`` (affichable) remonte telle
        quelle ; débit borné par compte avant tout scan."""
        self._require(user, "search.faceted.view")
        self._rate_check(
            "recherche-federee", SEARCH_LIMIT, SEARCH_WINDOW, user,
            "Recherches trop fréquentes : patientez une minute, "
            "s'il vous plaît.")
        # Import paresseux : search75 importe PERMISSIONS_V7 d'ici.
        from .search75 import federated_search75
        return federated_search75(
            self.db, user, query, types=types, status=status,
            date_from=date_from, date_to=date_to, limit=limit,
            cursor=cursor)


def build_scheduler(db, tick_seconds=30.0):
    """Point d'entrée coordinateur : ordonnanceur V7 prêt (non démarré).

    Exemple d'intégration dans ``Application.__init__`` / arrêt :
    ``app.scheduler = empire70.build_scheduler(app.db)`` puis
    ``app.scheduler.start()`` / ``app.scheduler.stop()``.
    """
    return V70Service(db).build_scheduler(tick_seconds=tick_seconds)


# Alias historique (le schéma V6.5 était déjà v9 ; V7 = v10).
migrate_v9 = migrate_v10
