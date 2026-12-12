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
Une base existante est migrée en place, sans perte.
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 4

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
        conn = sqlite3.connect(str(self.path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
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
                if version < SCHEMA_VERSION:
                    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                conn.commit()
            finally:
                if self._memory is None:
                    conn.close()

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
