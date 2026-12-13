"""Accès SQLite d'IMPERIUM OS : schéma, migrations, audit, sauvegarde.

Schéma versionné via PRAGMA user_version :
- v1 (IMPERIUM OS 0.1) : users, sessions, audit_log, login_attempts.
- v2 (IMPERIUM OS 1.0) : comptes renforcés (mot de passe temporaire, TOTP,
  codes de secours), départements, décisions, archives, personnel.
- v3 (IMPERIUM OS 2.0) : préférence d'intro par compte, réglages système
  (liaison Ollama locale), historique du chat avec l'Ordinateur Impérial.
- v4 (IMPERIUM OS 2.5) : salle de contrôle, chronologie des 150 règnes,
  documents officiels et nominations, vote mondial, coffre-fort chiffré,
  notifications, clés API, thèmes et blason par compte.
- v5 (IMPERIUM OS 3.0) : mémoire unifiée et Pont Impérial, Gardiens et
  Conseil, actions préparées, tâches/notes/boîte de réception, corbeille et
  versions, territoires, économie, unités, renseignement, Constitution
  vivante, simulation étiquetée, presse-papier/fichiers partagés, sauvegardes
  planifiées, WebAuthn, mode siège.
- v6 (IMPERIUM OS V5) : objectifs, maintenance (équipements/interventions),
  calendrier, automatisations, journal de qualité, focus, webhooks,
  recherche plein texte FTS5, index de performance.
Une base existante est migrée en place, sans perte.
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 6

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('EMPEREUR','ADMINISTRATEUR','AGENT')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    created_by INTEGER REFERENCES users(id),
    last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    ip TEXT NOT NULL DEFAULT '',
    user_agent TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    actor_id INTEGER,
    actor_username TEXT NOT NULL DEFAULT '',
    event TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS login_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL COLLATE NOCASE,
    ip TEXT NOT NULL DEFAULT '',
    success INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_attempts_lookup
    ON login_attempts(username, ip, created_at DESC);
"""

_USER_COLUMNS_V2 = {
    "must_change_password": "INTEGER NOT NULL DEFAULT 0",
    "totp_secret": "TEXT NOT NULL DEFAULT ''",
    "totp_enabled": "INTEGER NOT NULL DEFAULT 0",
}

SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS recovery_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS login_challenges (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    ip TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    position INTEGER NOT NULL UNIQUE,
    name TEXT NOT NULL,
    director TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'À retrouver',
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    decision_date TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PROPOSÉ'
        CHECK (status IN ('VALIDÉ','EN COURS','PROPOSÉ','À VÉRIFIER','ARCHIVÉ')),
    author TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PROPOSÉ'
        CHECK (status IN ('VALIDÉ','EN COURS','PROPOSÉ','À VÉRIFIER','ARCHIVÉ')),
    content TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS personnel (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    function TEXT NOT NULL DEFAULT '',
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    rank TEXT NOT NULL DEFAULT 'Agent impérial',
    status TEXT NOT NULL DEFAULT 'Actif'
        CHECK (status IN ('Actif','Suspendu','Archivé')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_recovery_user ON recovery_codes(user_id);
CREATE INDEX IF NOT EXISTS idx_decisions_status ON decisions(status, decision_date DESC);
CREATE INDEX IF NOT EXISTS idx_documents_category ON documents(category, status);
CREATE INDEX IF NOT EXISTS idx_personnel_rank ON personnel(rank, status);
"""

_USER_COLUMNS_V3 = {
    "intro_enabled": "INTEGER NOT NULL DEFAULT 1",
}

SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user','assistant')),
    source TEXT NOT NULL DEFAULT 'utilisateur'
        CHECK (source IN ('utilisateur','ollama','systeme')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_user ON chat_messages(user_id, id);
"""


_USER_COLUMNS_V4 = {
    "theme": "TEXT NOT NULL DEFAULT 'noir-or'",
    "briefing_enabled": "INTEGER NOT NULL DEFAULT 1",
    "crest_initials": "TEXT NOT NULL DEFAULT ''",
    "crest_emblem": "TEXT NOT NULL DEFAULT 'couronne'",
    "crest_color": "TEXT NOT NULL DEFAULT '#d4af37'",
    "previous_login_at": "TEXT",
}

SCHEMA_V4 = """
CREATE TABLE IF NOT EXISTS reigns (
    number INTEGER PRIMARY KEY CHECK (number BETWEEN 1 AND 150),
    name TEXT NOT NULL,
    facts TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'À VÉRIFIER'
        CHECK (status IN ('VALIDÉ','EN COURS','PROPOSÉ','À VÉRIFIER','ARCHIVÉ')),
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS official_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('decret','ordre','nomination')),
    number TEXT NOT NULL UNIQUE,
    year INTEGER NOT NULL,
    seq INTEGER NOT NULL,
    title TEXT NOT NULL,
    recipient TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    personnel_id INTEGER REFERENCES personnel(id) ON DELETE SET NULL,
    archive_document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    UNIQUE(kind, year, seq)
);
CREATE TABLE IF NOT EXISTS polls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ouvert' CHECK (status IN ('ouvert','clos')),
    allow_change INTEGER NOT NULL DEFAULT 0,
    closes_at TEXT,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    closed_at TEXT,
    result_decision_id INTEGER REFERENCES decisions(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS poll_options (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    poll_id INTEGER NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    position INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS poll_votes (
    poll_id INTEGER NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    option_id INTEGER NOT NULL REFERENCES poll_options(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (poll_id, user_id)
);
CREATE TABLE IF NOT EXISTS vault_meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    salt TEXT NOT NULL,
    verifier TEXT NOT NULL,
    iterations INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS vault_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    nonce TEXT NOT NULL,
    ciphertext TEXT NOT NULL,
    mac TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'info',
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    read_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    prefix TEXT NOT NULL,
    scopes TEXT NOT NULL DEFAULT 'read',
    created_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, read_at, id DESC);
CREATE INDEX IF NOT EXISTS idx_poll_votes_poll ON poll_votes(poll_id);
CREATE INDEX IF NOT EXISTS idx_official_kind ON official_documents(kind, year, seq);
"""

# Chronologie connue : seuls les faits validés/actés sont affirmés ; le reste
# est marqué À VÉRIFIER / nom à retrouver. Rien n'est inventé.
_KNOWN_REIGNS = {
    1: ("Fondateur de l'Empire — nom à retrouver",
        "Rébellion contre l'Empire du Sang, assassinat de l'Empereur du Sang, "
        "élection mondiale contraignante du fondateur, première Constitution "
        "« Vie, peuple ensemble », gouvernements nationaux conservés. "
        "Éléments actés comme vrais par le 150e Empereur le 2026-12-12.", "VALIDÉ"),
    16: ("16e Empereur — nom à retrouver",
         "Guerre contre les Orgon, victoire totale ; centralisation approuvée "
         "par vote mondial devenue permanente ; Constitution révisée ; "
         "autonomies locales maintenues.", "VALIDÉ"),
    17: ("Hugo Vargas",
         "Froid mais attentionné ; Empire plus verdoyant ; critique et débat "
         "acceptés ; mort de vieillesse à 103 ans ; générateur à trou noir "
         "(caractéristiques techniques à retrouver).", "VALIDÉ"),
    18: ("Nom à valider",
         "Hologrammes mentionnés dans une ancienne synthèse. Un nom et une "
         "abdication ont été transmis par un rapport non intégré aux archives "
         "officielles : à valider par Sa Majesté avant toute inscription.", "À VÉRIFIER"),
    19: ("Nom à valider",
         "Un nom a été transmis par un rapport non intégré aux archives "
         "officielles : à valider par Sa Majesté avant toute inscription. "
         "Règne à documenter.", "À VÉRIFIER"),
    21: ("21e Empereur — nom à retrouver",
         "Tradition de dissimulation de l'Empire associée à ce règne ; "
         "circonstances, durée et règles de confidentialité à retrouver.", "À VÉRIFIER"),
    22: ("22e Empereur — nom à retrouver",
         "Dictature (actée comme vraie par le 150e Empereur le 2026-12-12) ; "
         "mesures, durée et fin non précisées.", "VALIDÉ"),
    24: ("24e Empereur — nom à retrouver",
         "Créateur de la Constitution moderne ; rétablissement de la "
         "Constitution, des droits fondamentaux, du Code du travail et du "
         "Code pénal ; créateur du protocole OVERDRIVE.", "VALIDÉ"),
    57: ("57e Empereur — nom à retrouver",
         "Détenteur historique du protocole OVERDRIVE (avec les 24e, 127e et "
         "150e Empereurs). Règne à documenter.", "À VÉRIFIER"),
    127: ("127e Empereur — nom à retrouver",
          "Détenteur historique du protocole OVERDRIVE (avec les 24e, 57e et "
          "150e Empereurs). Règne à documenter.", "À VÉRIFIER"),
    150: ("Sa Majesté Impériale, le 150e Empereur",
          "Souverain actuel, point de continuité. Arbitrage du 2026-12-12 : "
          "autorité suprême, trois pouvoirs réunis, soumis à rien ni personne. "
          "Détenteur du protocole OVERDRIVE.", "VALIDÉ"),
}

_DOC_COLUMNS_V5 = {
    "content_hash": "TEXT NOT NULL DEFAULT ''",
    "summary": "TEXT NOT NULL DEFAULT ''",
    "deleted_at": "TEXT",
}
_DECISION_COLUMNS_V5 = {"deleted_at": "TEXT"}

SCHEMA_V5 = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'Empire',
    due_at TEXT, priority TEXT NOT NULL DEFAULT 'Normale'
        CHECK (priority IN ('Basse','Normale','Haute','Impériale')),
    status TEXT NOT NULL DEFAULT 'À faire'
        CHECK (status IN ('À faire','En cours','Terminée','Archivée')),
    notes TEXT NOT NULL DEFAULT '', reminded_at TEXT,
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL, deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'Note',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL, deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS inbox_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL DEFAULT 'texte', title TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '',
    extract_note TEXT NOT NULL DEFAULT '', deadline TEXT,
    status TEXT NOT NULL DEFAULT 'À traiter'
        CHECK (status IN ('À traiter','Classé','Archivé')),
    document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS bridge_exchanges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    direction TEXT NOT NULL CHECK (direction IN ('export','import')),
    summary TEXT NOT NULL DEFAULT '', payload_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS bridge_conflicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL, local_text TEXT NOT NULL DEFAULT '',
    remote_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'En attente'
        CHECK (status IN ('En attente','Local conservé','Distant appliqué')),
    created_at TEXT NOT NULL, resolved_at TEXT, resolved_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS journal_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL UNIQUE, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS guardian_missions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guardian TEXT NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'En attente'
        CHECK (status IN ('En attente','Terminée','Échouée')),
    result TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS council_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL, opinions TEXT NOT NULL DEFAULT '[]',
    synthesis TEXT NOT NULL DEFAULT '', decision TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    decided_at TEXT
);
CREATE TABLE IF NOT EXISTS pending_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL, title TEXT NOT NULL, payload TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'En attente'
        CHECK (status IN ('En attente','Approuvée','Rejetée','Exécutée','Échouée')),
    result TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    decided_at TEXT, decided_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS trash_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL, ref_id INTEGER, title TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    deleted_at TEXT NOT NULL, deleted_by TEXT NOT NULL DEFAULT '',
    restored_at TEXT
);
CREATE TABLE IF NOT EXISTS document_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL, title TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS action_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL, title TEXT NOT NULL, inverse TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    undone_at TEXT
);
CREATE TABLE IF NOT EXISTS territories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'Gouvernement national',
    governor TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'À définir',
    alert TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS economy_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE, kind TEXT NOT NULL DEFAULT 'Budget',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS economy_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES economy_accounts(id) ON DELETE CASCADE,
    label TEXT NOT NULL, amount REAL NOT NULL,
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS units (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, commander TEXT NOT NULL DEFAULT '',
    effectif INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'En organisation',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS unit_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
    title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'En cours'
        CHECK (status IN ('En cours','Terminée','Annulée')),
    created_at TEXT NOT NULL, completed_at TEXT
);
CREATE TABLE IF NOT EXISTS intel_dossiers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL, threat TEXT NOT NULL DEFAULT 'À évaluer',
    status TEXT NOT NULL DEFAULT 'À VÉRIFIER',
    summary TEXT NOT NULL DEFAULT '', evidence TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS constitution_articles (
    number INTEGER PRIMARY KEY, title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'À VÉRIFIER',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS amendments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article INTEGER NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PROPOSÉ'
        CHECK (status IN ('PROPOSÉ','VALIDÉ','Rejeté')),
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    decided_at TEXT
);
CREATE TABLE IF NOT EXISTS sim_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'En attente'
        CHECK (status IN ('En attente','Tranché')),
    decision TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sim_citizens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE, role TEXT NOT NULL DEFAULT '',
    mood TEXT NOT NULL DEFAULT 'Neutre', reaction TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS shared_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, content_type TEXT NOT NULL DEFAULT 'application/octet-stream',
    data BLOB NOT NULL, size INTEGER NOT NULL,
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS backups_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, size INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'manuelle', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS webauthn_credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    credential_id TEXT NOT NULL UNIQUE, public_key_x TEXT NOT NULL,
    public_key_y TEXT NOT NULL, sign_count INTEGER NOT NULL DEFAULT 0,
    label TEXT NOT NULL DEFAULT 'Clé biométrique',
    created_at TEXT NOT NULL, last_used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, due_at);
CREATE INDEX IF NOT EXISTS idx_notes_created ON notes(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_inbox_status ON inbox_items(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_missions_guardian ON guardian_missions(guardian, status);
CREATE INDEX IF NOT EXISTS idx_pending_status ON pending_actions(status, created_at DESC);
"""

SCHEMA_V6 = """
CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    project TEXT NOT NULL DEFAULT 'Autre',
    status TEXT NOT NULL DEFAULT 'EN COURS'
        CHECK (status IN ('EN COURS','EN PAUSE','TERMINÉ','ABANDONNÉ')),
    progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    target_date TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS goal_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS equipment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, code TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    criticality TEXT NOT NULL DEFAULT 'Normale',
    status TEXT NOT NULL DEFAULT 'À vérifier',
    notes TEXT NOT NULL DEFAULT '',
    interval_days INTEGER NOT NULL DEFAULT 0,
    last_service TEXT NOT NULL DEFAULT '',
    next_service TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS interventions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    equipment_id INTEGER NOT NULL REFERENCES equipment(id) ON DELETE CASCADE,
    title TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'Préventive',
    status TEXT NOT NULL DEFAULT 'Planifiée',
    planned_date TEXT NOT NULL DEFAULT '', done_date TEXT NOT NULL DEFAULT '',
    duration_min INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS calendar_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'Autre', notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS automations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, trigger_kind TEXT NOT NULL, action_kind TEXT NOT NULL,
    action_value TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1,
    last_run TEXT, run_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS quality_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL, kind TEXT NOT NULL,
    summary TEXT NOT NULL, details TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS focus_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    minutes INTEGER NOT NULL, task TEXT NOT NULL DEFAULT '',
    completed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS webhooks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, url TEXT NOT NULL, event TEXT NOT NULL DEFAULT 'test',
    secret TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
    last_status TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_goals_status ON goals(status, target_date);
CREATE INDEX IF NOT EXISTS idx_goal_steps_goal ON goal_steps(goal_id, position);
CREATE INDEX IF NOT EXISTS idx_equipment_next ON equipment(next_service);
CREATE INDEX IF NOT EXISTS idx_interventions_eq ON interventions(equipment_id, status);
CREATE INDEX IF NOT EXISTS idx_events_start ON calendar_events(starts_at);
CREATE INDEX IF NOT EXISTS idx_quality_created ON quality_log(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_focus_user ON focus_sessions(user_id, completed_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_event ON audit_log(event, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_chat_user ON chat_messages(user_id, id);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, read_at, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_documents_updated ON documents(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_decisions_date ON decisions(decision_date DESC);
"""

# Index plein texte : créé séparément car FTS5 peut être absent de certains
# SQLite (Windows anciens) ; l'absence est gérée, jamais fatale.
SCHEMA_FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
    kind, ref, title, body, status, tokenize='unicode61 remove_diacritics 2')
"""

_ROMAN = ("I", "II", "III", "IV", "V", "VI")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Petite façade SQLite thread-safe (une connexion par opération)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._memory = None
        if str(path) == ":memory:":
            self._memory = self._connect()
        self.initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), check_same_thread=False,
                               timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        # V5 robustesse : attendre un verrou plutôt qu'échouer, durabilité
        # équilibrée (WAL + NORMAL = sûr et rapide), cache 8 Mio.
        conn.execute("PRAGMA busy_timeout = 10000")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA cache_size = -8000")
        conn.execute("PRAGMA temp_store = MEMORY")
        return conn

    def initialize(self) -> None:
        with self._lock:
            conn = self._memory or self._connect()
            try:
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                conn.executescript(SCHEMA_V1)
                if version < 2:
                    self._migrate_v2(conn)
                if version < 3:
                    self._migrate_v3(conn)
                if version < 4:
                    self._migrate_v4(conn)
                if version < 5:
                    self._migrate_v5(conn)
                if version < 6:
                    self._migrate_v6(conn)
                if version < SCHEMA_VERSION:
                    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                # Hygiène V5 : purges bornées, jamais de données métier.
                try:
                    conn.execute(
                        "DELETE FROM login_attempts WHERE created_at <"
                        " datetime('now', '-30 days')")
                    conn.execute(
                        "DELETE FROM sessions WHERE expires_at <"
                        " datetime('now')")
                    conn.execute(
                        "DELETE FROM login_challenges WHERE expires_at <"
                        " datetime('now')")
                    conn.commit()
                except Exception:
                    conn.rollback()
            finally:
                if self._memory is None:
                    conn.close()
            try:
                conn2 = self._memory or self._connect()
                try:
                    conn2.executescript("""
CREATE INDEX IF NOT EXISTS idx_documents_hash ON documents(content_hash);
CREATE INDEX IF NOT EXISTS idx_personnel_dept ON personnel(department_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_decisions_title ON decisions(title COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_documents_title ON documents(title COLLATE NOCASE);
""")
                    conn2.commit()
                finally:
                    if self._memory is None:
                        conn2.close()
            except Exception:
                pass
            self._harden_permissions()

    def _harden_permissions(self) -> None:
        """Base et journaux WAL en 0600 quand l'OS le permet (V5).

        Windows ignore l'essentiel des bits POSIX : échec silencieux,
        la protection y repose sur le profil utilisateur."""
        if str(self.path) == ":memory:":
            return
        for suffix in ("", "-wal", "-shm"):
            try:
                os.chmod(str(self.path) + suffix, 0o600)
            except OSError:
                pass

    def _migrate_v2(self, conn: sqlite3.Connection) -> None:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
        for column, definition in _USER_COLUMNS_V2.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
        conn.executescript(SCHEMA_V2)
        now = iso(utcnow())
        for position in range(1, 7):
            conn.execute(
                "INSERT OR IGNORE INTO departments"
                "(position, name, director, description, status, updated_at)"
                " VALUES (?, ?, '', ?, 'À retrouver', ?)",
                (position,
                 f"Département {_ROMAN[position - 1]} — nom à retrouver",
                 "Nom et attributions à retrouver dans les archives impériales.",
                 now))

    def _migrate_v3(self, conn: sqlite3.Connection) -> None:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
        for column, definition in _USER_COLUMNS_V3.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
        conn.executescript(SCHEMA_V3)

    def _migrate_v4(self, conn: sqlite3.Connection) -> None:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
        for column, definition in _USER_COLUMNS_V4.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
        conn.executescript(SCHEMA_V4)
        now = iso(utcnow())
        for number in range(1, 151):
            name, facts, status = _KNOWN_REIGNS.get(
                number,
                (f"{number}e Empereur — nom à retrouver",
                 "Règne non documenté dans les archives retrouvées. "
                 "Ne rien inventer : à compléter après validation impériale.",
                 "À VÉRIFIER"))
            conn.execute(
                "INSERT OR IGNORE INTO reigns(number, name, facts, status,"
                " updated_at) VALUES (?, ?, ?, ?, ?)",
                (number, name, facts, status, now))

    def _migrate_v5(self, conn: sqlite3.Connection) -> None:
        # Robustesse : une base partielle (tests, restauration) peut ne pas
        # avoir toutes les tables v2-v4 ; les CREATE IF NOT EXISTS sont
        # idempotents et ne touchent pas aux données existantes.
        conn.executescript(SCHEMA_V2)
        conn.executescript(SCHEMA_V3)
        conn.executescript(SCHEMA_V4)
        for table, columns in (("documents", _DOC_COLUMNS_V5),
                               ("decisions", _DECISION_COLUMNS_V5)):
            existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            for column, definition in columns.items():
                if column not in existing:
                    conn.execute(
                        f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        conn.executescript(SCHEMA_V5)
        now = iso(utcnow())
        # Constitution reconstituée : synthèse fidèle, article 2 révisé.
        articles = [
            (1, "Souveraineté", "L'Empereur, souverain et première autorité ; 150e règne actuel.", "VALIDÉ"),
            (2, "Autorité suprême (révision du 2026-12-12)", "Révision constitutionnelle décidée par le 150e Empereur le 2026-12-12 : autorité suprême, trois pouvoirs réunis, soumis à rien ni personne, nul ne peut le contredire. L'ancienne disposition (« L'Empereur est soumis à la Constitution sans exception ») est révisée.", "VALIDÉ"),
            (3, "Responsabilités suprêmes", "Grandes décisions, création des départements avec le Grand Chancelier.", "VALIDÉ"),
        ]
        groups = [
            (4, 6, "Grand Chancelier", "Coordination et continuité ; dirige les six départements (noms/attributions à retrouver) ; régence après un an d'absence ou en cas de capture."),
            (7, 9, "Conseils", "Conseil impérial et Conseil populaire ; succession si la lignée disparaît ; composition et pouvoirs à retrouver/valider."),
            (10, 12, "Centralisation et gouvernements nationaux", "Centralisation du 16e règne après la guerre contre les Orgon, approuvée par vote mondial ; gouvernements nationaux conservés et autonomes ; gouverneurs supérieurs aux présidents pour les affaires impériales."),
            (13, 14, "Vote mondial et citoyens", "Vote mondial contraignant ; droits, contrôle administratif et contestation abordés, rédaction à retrouver."),
            (15, 17, "Succession", "Continuité dynastique, succession par le fils mentionnée ; élection conjointe par les deux Conseils si la lignée disparaît ; retour d'un ancien Empereur après cent ans soumis à acceptation."),
            (18, 18, "Suspension temporaire", "Un commandant humain habilité peut suspendre temporairement un ordre pendant 72 heures ; conditions à retrouver."),
            (19, 19, "Restauration du 24e Empereur", "Rétablissement de la Constitution, des droits fondamentaux, du Code du travail et du Code pénal."),
            (20, 22, "Continuité et conservation", "Continuité des règnes ; dissimulation associée au 21e Empereur ; conservation des textes, aucune réécriture sans source."),
        ]
        for start, end, title, body in groups:
            for number in range(start, end + 1):
                articles.append((number, title, body + " (Synthèse reconstituée, texte intégral à retrouver.)", "À VÉRIFIER"))
        for number, title, body, status in articles:
            conn.execute(
                "INSERT OR IGNORE INTO constitution_articles"
                "(number, title, body, status, updated_at) VALUES (?, ?, ?, ?, ?)",
                (number, title, body, status, now))
        for name, role in (("Alexandre", "Noble"), ("Thomas", "Ouvrier"),
                           ("Elias", "Personne pauvre"),
                           ("Victoria", "Famille dirigeante"),
                           ("Gabriel", "Territoire contesté")):
            conn.execute(
                "INSERT OR IGNORE INTO sim_citizens(name, role, mood, reaction)"
                " VALUES (?, ?, 'Neutre', 'En attente des décisions impériales (SIMULATION).')",
                (name, role))
        conn.execute(
            "INSERT OR IGNORE INTO territories(name, kind, governor, status, alert, notes, created_at, updated_at)"
            " SELECT 'Capitale — à définir', 'Capitale', '', 'À définir', '',"
            " 'Nom et emplacement de la capitale à décider par Sa Majesté : rien n''est inventé.', ?, ?"
            " WHERE NOT EXISTS (SELECT 1 FROM territories WHERE kind = 'Capitale')",
            (now, now))
        conn.execute(
            "INSERT OR IGNORE INTO economy_accounts(name, kind, created_at)"
            " VALUES ('Trésor impérial', 'Trésor', ?)", (now,))
        conn.execute(
            "INSERT OR IGNORE INTO intel_dossiers(subject, threat, status, summary, evidence, created_at, updated_at)"
            " SELECT 'Alejandro Salazar — Mouvement de la Renaissance Impériale (MRI)',"
            " 'À évaluer', 'À VÉRIFIER',"
            " 'Allégations transmises par le Chandelier les 2026-12-12 (CH-150-007, CH-150-008) : mouvement dirigé depuis onze ans, objectif allégué de fin du pouvoir absolu. Aucune trace dans les archives antérieures ni preuve indépendante : dossier À VÉRIFIER, rien n''est établi.',"
            " 'Source unique : correspondance du Chandelier. Aucun nom d''infiltré livré.', ?, ?"
            " WHERE NOT EXISTS (SELECT 1 FROM intel_dossiers WHERE subject LIKE 'Alejandro Salazar%')",
            (now, now))

    def _migrate_v6(self, conn: sqlite3.Connection) -> None:
        # Colonnes de durcissement V5 (idempotent).
        for table, column, definition in (
                ("login_challenges", "attempts", "INTEGER NOT NULL DEFAULT 0"),
                ("users", "last_totp_counter", "INTEGER NOT NULL DEFAULT -1")):
            existing = {row[1] for row in conn.execute(
                f"PRAGMA table_info({table})")}
            if existing and column not in existing:
                conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        try:
            # Un seul EMPEREUR, garanti par la base (anti-course /setup).
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_one_emperor"
                " ON users(role) WHERE role = 'EMPEREUR'")
        except sqlite3.Error:
            pass
        # Idempotent : tables nouvelles + index, aucune donnée touchée.
        conn.executescript(SCHEMA_V2)
        conn.executescript(SCHEMA_V3)
        conn.executescript(SCHEMA_V4)
        conn.executescript(SCHEMA_V5)
        conn.executescript(SCHEMA_V6)
        try:
            conn.executescript(SCHEMA_FTS)
        except sqlite3.Error:
            pass  # FTS5 absent : la recherche retombe sur LIKE (honnête).

    def schema_version(self) -> int:
        row = self.query_one("PRAGMA user_version")
        return int(row[0]) if row else 0

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            conn = self._memory or self._connect()
            try:
                return conn.execute(sql, params).fetchall()
            finally:
                if self._memory is None:
                    conn.close()

    def query_one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: tuple = ()) -> int:
        with self._lock:
            conn = self._memory or self._connect()
            try:
                cur = conn.execute(sql, params)
                conn.commit()
                return cur.lastrowid
            finally:
                if self._memory is None:
                    conn.close()

    def audit(self, event: str, actor_id=None, actor_username: str = "",
              details: str = "", ip: str = "") -> None:
        self.execute(
            "INSERT INTO audit_log(created_at, actor_id, actor_username, event, details, ip)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (iso(utcnow()), actor_id, actor_username, event, details, ip),
        )

    def size_bytes(self) -> int:
        if str(self.path) == ":memory:":
            row = self.query_one(
                "SELECT page_count * page_size AS n FROM pragma_page_count(),"
                " pragma_page_size()")
            return int(row["n"]) if row else 0
        try:
            return os.path.getsize(self.path)
        except OSError:
            return 0

    def export_bytes(self) -> bytes:
        """Copie cohérente de la base (API backup SQLite), pour sauvegarde."""
        with self._lock:
            source = self._memory or self._connect()
            fd, tmp_name = tempfile.mkstemp(suffix=".db")
            os.close(fd)
            try:
                dest = sqlite3.connect(tmp_name)
                try:
                    source.backup(dest)
                finally:
                    dest.close()
                with open(tmp_name, "rb") as handle:
                    return handle.read()
            finally:
                os.unlink(tmp_name)
                if self._memory is None:
                    source.close()
