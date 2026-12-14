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

V5.5 (additif, schéma toujours v6 pour compatibilité) : helper
transactionnel réutilisable (BEGIN IMMEDIATE + savepoints), pagination
bornée validée, index de performance supplémentaires idempotents, index
de mémoire unifiée (table memory_index pré-normalisée + FTS5 externe
memory_fts, repli LIKE borné), vérification d'intégrité structurée avec
réparations sûres guidées. Aucune table ni colonne existante modifiée.

Schéma v11 (IMPERIUM OS V7.5) : tables ``v75_*`` additives
(notifications unifiées et préférences, modèles, circuits de
signature, délégations temporaires, journal des changements),
créées par ``empire75.ensure_schema`` dans ``initialize`` quand
``user_version < 11``, sans perte ni modification des tables
existantes. Les schémas v7..v10 restent additifs (empire55/60/65/70).

Schéma v12 (IMPERIUM OS V8.0) : tables ``v80_*`` additives (cœur :
index de recherche profonde, journal instrumenté chaîné,
délégations multi-permissions, configurations murales ; admin :
politiques/runs de rétention, fenêtres de maintenance, métriques
de santé, onboarding, demandes de confidentialité), créées par
``empire80_core.ensure_schema`` + ``empire80_admin.ensure_schema``
dans ``initialize`` quand ``user_version < 12``, sans perte ni
modification des tables existantes. Migration V7.5 → V8.0 testée.

Schéma v13 (IMPERIUM OS V10.0, version finale) : tables ``v100_*``
additives (historique des audits de préparation et sceaux de version
chaînés), créées par ``empire100.ensure_schema`` dans ``initialize``
quand ``user_version < 13``, sans perte ni modification des tables
existantes. Migration V8.0.2 → V10.0 testée.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import threading
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 14  # v7..v14 additifs, voir empire55/60/65/70/75/80/100/101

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

# --- V5.5 : index de mémoire unifiée -------------------------------------
# Table régulière (métadonnées sourcées/datées/statutées + texte
# pré-normalisé sans accents) et index FTS5 à contenu externe. La colonne
# visibility ('public' | 'confidential' | 'intel') est filtrée à CHAQUE
# lecture selon les permissions de l'acteur : l'index vit dans la même
# base protégée (0600) que les sources, il ne crée pas de nouveau canal.
SCHEMA_MEMORY_INDEX = """
CREATE TABLE IF NOT EXISTS memory_index (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    ref_id TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    entry_date TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    visibility TEXT NOT NULL DEFAULT 'public'
        CHECK (visibility IN ('public','confidential','intel')),
    title_norm TEXT NOT NULL DEFAULT '',
    body_norm TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL DEFAULT '',
    UNIQUE(kind, ref_id)
);
CREATE INDEX IF NOT EXISTS idx_memory_visibility
    ON memory_index(visibility, kind);
CREATE INDEX IF NOT EXISTS idx_memory_title_norm
    ON memory_index(title_norm);
CREATE TABLE IF NOT EXISTS memory_index_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    dirty INTEGER NOT NULL DEFAULT 1,
    entries INTEGER NOT NULL DEFAULT 0,
    built_at TEXT NOT NULL DEFAULT ''
);
INSERT OR IGNORE INTO memory_index_state(id, dirty) VALUES (1, 1);
"""

SCHEMA_MEMORY_FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    title_norm, body_norm, content='memory_index', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS memory_fts_ai AFTER INSERT ON memory_index BEGIN
    INSERT INTO memory_fts(rowid, title_norm, body_norm)
    VALUES (new.id, new.title_norm, new.body_norm);
END;
CREATE TRIGGER IF NOT EXISTS memory_fts_ad AFTER DELETE ON memory_index BEGIN
    INSERT INTO memory_fts(memory_fts, rowid, title_norm, body_norm)
    VALUES ('delete', old.id, old.title_norm, old.body_norm);
END;
CREATE TRIGGER IF NOT EXISTS memory_fts_au AFTER UPDATE ON memory_index BEGIN
    INSERT INTO memory_fts(memory_fts, rowid, title_norm, body_norm)
    VALUES ('delete', old.id, old.title_norm, old.body_norm);
    INSERT INTO memory_fts(rowid, title_norm, body_norm)
    VALUES (new.id, new.title_norm, new.body_norm);
END;
"""

# Tables sources de la mémoire unifiée : toute écriture marque l'index
# « à resynchroniser » (drapeau dirty), la recherche resynchronise alors
# de façon incrémentale (hachages) avant de répondre. Quand rien n'a
# changé, la recherche est un pur MATCH FTS5 indexé, sans balayage.
MEMORY_SOURCE_TABLES = (
    "decisions", "documents", "personnel", "departments", "reigns",
    "tasks", "notes", "journal_entries", "constitution_articles",
    "intel_dossiers",
)

# Index de performance V5.5 (idempotents, créés un par un : une table ou
# colonne absente d'une base partielle n'empêche pas les autres).
PERFORMANCE_INDEXES_V55 = (
    "CREATE INDEX IF NOT EXISTS idx_decisions_live_date"
    " ON decisions(deleted_at, decision_date DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_documents_live_updated"
    " ON documents(deleted_at, updated_at DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_documents_live_category"
    " ON documents(category, deleted_at, updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_personnel_status_rank"
    " ON personnel(status, rank, name)",
    "CREATE INDEX IF NOT EXISTS idx_tasks_live_status_due"
    " ON tasks(deleted_at, status, due_at)",
    "CREATE INDEX IF NOT EXISTS idx_notes_live_id"
    " ON notes(deleted_at, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_inbox_id ON inbox_items(id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_missions_status_id"
    " ON guardian_missions(status, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_pending_status_id"
    " ON pending_actions(status, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_trash_open_id"
    " ON trash_items(restored_at, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_doc_versions_doc"
    " ON document_versions(document_id, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_territories_kind_name"
    " ON territories(kind, name)",
    "CREATE INDEX IF NOT EXISTS idx_economy_entries_account"
    " ON economy_entries(account_id, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_unit_orders_unit_id"
    " ON unit_orders(unit_id, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_intel_updated"
    " ON intel_dossiers(updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_amendments_status_id"
    " ON amendments(status, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_bridge_conflicts_status"
    " ON bridge_conflicts(status, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_bridge_exchanges_dir"
    " ON bridge_exchanges(direction, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_attempts_fail_ip"
    " ON login_attempts(success, ip, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_audit_actor"
    " ON audit_log(actor_username, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_official_personnel"
    " ON official_documents(personnel_id)",
    "CREATE INDEX IF NOT EXISTS idx_poll_options_poll"
    " ON poll_options(poll_id, position)",
    "CREATE INDEX IF NOT EXISTS idx_reigns_status ON reigns(status, number)",
    "CREATE INDEX IF NOT EXISTS idx_webauthn_user"
    " ON webauthn_credentials(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_interventions_status_date"
    " ON interventions(status, planned_date)",
    "CREATE INDEX IF NOT EXISTS idx_equipment_status"
    " ON equipment(status, next_service)",
    "CREATE INDEX IF NOT EXISTS idx_goals_project_status"
    " ON goals(project, status)",
    "CREATE INDEX IF NOT EXISTS idx_events_kind_start"
    " ON calendar_events(kind, starts_at)",
    "CREATE INDEX IF NOT EXISTS idx_action_log_open"
    " ON action_log(undone_at, id DESC)",
)

# Tables attendues par la vérification d'intégrité (schéma v6 + V5.5).
EXPECTED_TABLES = (
    "users", "sessions", "audit_log", "login_attempts", "recovery_codes",
    "login_challenges", "departments", "decisions", "documents", "personnel",
    "settings", "chat_messages", "reigns", "official_documents", "polls",
    "poll_options", "poll_votes", "vault_meta", "vault_documents",
    "notifications", "api_keys", "tasks", "notes", "inbox_items",
    "bridge_exchanges", "bridge_conflicts", "journal_entries",
    "guardian_missions", "council_sessions", "pending_actions",
    "trash_items", "document_versions", "action_log", "territories",
    "economy_accounts", "economy_entries", "units", "unit_orders",
    "intel_dossiers", "constitution_articles", "amendments", "sim_events",
    "sim_citizens", "shared_files", "backups_log", "webauthn_credentials",
    "goals", "goal_steps", "equipment", "interventions", "calendar_events",
    "automations", "quality_log", "focus_sessions", "webhooks",
    "memory_index", "memory_index_state",
)

_ROMAN = ("I", "II", "III", "IV", "V", "VI")


def normalize_text(text: str) -> str:
    """Pré-normalisation recherche : minuscules, accents retirés.

    « Zéphyrine », « zephyrine » et « ZEPHYRINE » deviennent identiques.
    Les ligatures que NFKD ne décompose pas sont traitées explicitement.
    """
    text = (text or "").lower()
    text = (text.replace("œ", "oe").replace("æ", "ae")
            .replace("ß", "ss").replace("’", "'"))
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


def _coerce_page_int(value, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} invalide : entier attendu.")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        return int(value.strip())
    raise ValueError(f"{name} invalide : entier attendu.")


def validate_pagination(limit=None, offset=0, *, default_limit: int = 50,
                        max_limit: int = 500) -> tuple[int, int]:
    """Valide/borne limit+offset (V5.5).

    - limit None -> default_limit ; limit > max_limit -> borné à max_limit
      (borne stricte, jamais de liste illimitée par ce chemin) ;
    - limit < 1, offset < 0 ou offset démesuré, types non entiers
      (booléens, flottants, texte non numérique) -> ValueError.
    Les chaînes d'entiers (« 25 », paramètres d'URL) sont acceptées.
    """
    if limit is None:
        limit = default_limit
    limit = _coerce_page_int(limit, "limit")
    offset = 0 if offset is None else _coerce_page_int(offset, "offset")
    if limit < 1:
        raise ValueError("limit invalide : au moins 1.")
    if offset < 0 or offset > 10_000_000:
        raise ValueError("offset invalide : entre 0 et 10 000 000.")
    return min(limit, max_limit), offset


def page_dict(items: list, total: int, limit: int, offset: int) -> dict:
    """Enveloppe de pagination homogène (total + navigation)."""
    return {
        "items": items, "total": int(total), "limit": limit,
        "offset": offset, "has_next": offset + len(items) < int(total),
        "has_previous": offset > 0,
    }


def utcnow() -> datetime:
    """Retourne l'instant actuel en UTC (datetime conscient du fuseau)."""
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    """Formate un datetime en texte ISO 8601 UTC, à la seconde.

    Entrée : datetime (conscient du fuseau de préférence).
    Sortie : chaîne triable lexicographiquement, format unique de
    toutes les dates stockées en base — les comparaisons de chaînes
    en SQL restent donc des comparaisons chronologiques.
    """
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Petite façade SQLite thread-safe (une connexion par opération).

    V5.5 : `transaction()` ouvre une connexion dédiée BEGIN IMMEDIATE
    réutilisée par query/execute du même fil (imbrication par savepoints) ;
    hors transaction, le comportement historique est inchangé. Le verrou
    est réentrant et tenu pendant toute la transaction : les autres fils
    attendent, ce qui sérialise les écritures multi-étapes. Ne pas faire
    d'appel réseau/fichier lent ni lancer de fil utilisant la base à
    l'intérieur d'une transaction.
    """

    def __init__(self, path: str | Path, *, startup_check: bool = True):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._local = threading.local()
        self._memory = None
        self._fts_cache: bool | None = None
        # Rapport d'intégrité rapide au démarrage (jamais bloquant).
        self.startup_integrity: dict | None = None
        if str(path) == ":memory:":
            self._memory = self._connect()
        self.initialize()
        if startup_check:
            try:
                self.startup_integrity = self.verify_integrity(quick=True)
            except Exception as exc:  # constaté, jamais fatal au démarrage
                self.startup_integrity = {
                    "ok": False, "checks": [{
                        "name": "Vérification au démarrage", "ok": False,
                        "detail": f"Vérification impossible : {exc}"}],
                    "repairs": []}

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
        """Crée ou migre le schéma SQLite jusqu'à la version courante.

        Effets : exécute les migrations additives manquantes (sans perte),
        purge bornée des sessions/défis expirés et anciens échecs de
        connexion, index de performance, permissions du fichier (0600).
        Idempotent : relancer sur une base à jour ne change rien.
        """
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
                if version < 10:
                    from .empire70 import migrate_v10 as _migrate_v10
                    _migrate_v10(conn)  # schéma v10 (tables v70_*), sans perte
                if version < 11:
                    from .empire75 import ensure_schema as _ensure_v75
                    _ensure_v75(conn)  # schéma v11 (tables v75_*), sans perte
                if version < 12:
                    from .empire80_admin import ensure_schema as _ensure_v80_admin
                    from .empire80_core import ensure_schema as _ensure_v80_core
                    _ensure_v80_core(conn)   # schéma v12 (v80_* cœur)
                    _ensure_v80_admin(conn)  # schéma v12 (v80_* admin)
                if version < 13:
                    from .empire100 import ensure_schema as _ensure_v100
                    _ensure_v100(conn)  # schéma v13 (v100_*), sans perte
                if version < 14:
                    from .empire101 import ensure_schema as _ensure_v101
                    _ensure_v101(conn)  # schéma v14 (v101_*), sans perte
                if version < SCHEMA_VERSION:
                    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                # Hygiène V5 : purges bornées, jamais de données métier.
                try:
                    # Comparaisons au format iso() de l'application
                    # (V6 : datetime('now') produit un espace là où iso()
                    # produit un « T », ce qui faussait la purge du jour).
                    from datetime import timedelta as _td
                    conn.execute(
                        "DELETE FROM login_attempts WHERE created_at < ?",
                        (iso(utcnow() - _td(days=30)),))
                    conn.execute(
                        "DELETE FROM sessions WHERE expires_at < ?",
                        (iso(utcnow()),))
                    conn.execute(
                        "DELETE FROM login_challenges WHERE expires_at < ?",
                        (iso(utcnow()),))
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
            # V5.5 additif : index de performance, mémoire unifiée indexée.
            try:
                self._ensure_v55_schema()
            except Exception:
                pass  # jamais fatal : la recherche a un repli, l'intégrité le signale
            self._harden_permissions()

    def ensure_v55_schema(self) -> dict:
        """Alias public de _ensure_v55_schema (réparation guidée)."""
        return self._ensure_v55_schema()

    def _ensure_v55_schema(self) -> dict:
        """Crée (idempotent) index V5.5 + mémoire unifiée + déclencheurs.

        Retourne un petit rapport {indexes, memory_index, fts, triggers}.
        Chaque objet est tenté séparément : une base partielle ou un
        SQLite sans FTS5 dégrade proprement, sans perte.
        """
        report = {"indexes": 0, "memory_index": False, "fts": False,
                  "triggers": 0}
        with self._lock:
            conn = self._memory or self._connect()
            try:
                for sql in PERFORMANCE_INDEXES_V55:
                    try:
                        conn.execute(sql)
                        report["indexes"] += 1
                    except sqlite3.Error:
                        pass
                try:
                    conn.executescript(SCHEMA_MEMORY_INDEX)
                    existing = {row[1] for row in conn.execute(
                        "PRAGMA table_info(memory_index_state)")}
                    for column in ("counts_json", "contradictions_json"):
                        if column not in existing:
                            conn.execute(
                                f"ALTER TABLE memory_index_state"
                                f" ADD COLUMN {column}"
                                " TEXT NOT NULL DEFAULT ''")
                    report["memory_index"] = True
                except sqlite3.Error:
                    pass
                if report["memory_index"]:
                    try:
                        conn.executescript(SCHEMA_MEMORY_FTS)
                        report["fts"] = True
                    except sqlite3.Error:
                        report["fts"] = False
                    # Drapeau dirty : toute écriture source resynchronise
                    # l'index à la prochaine recherche (incrémental).
                    for table in MEMORY_SOURCE_TABLES:
                        for event in ("INSERT", "UPDATE", "DELETE"):
                            name = f"memory_dirty_{table}_{event.lower()}"
                            try:
                                conn.execute(
                                    f"CREATE TRIGGER IF NOT EXISTS {name}"
                                    f" AFTER {event} ON {table} BEGIN"
                                    " UPDATE memory_index_state SET dirty = 1"
                                    " WHERE id = 1; END")
                                report["triggers"] += 1
                            except sqlite3.Error:
                                pass
                conn.commit()
            finally:
                if self._memory is None:
                    conn.close()
        self._fts_cache = None
        return report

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
        """Retourne la version de schéma lue en base (PRAGMA user_version)."""
        row = self.query_one("PRAGMA user_version")
        return int(row[0]) if row else 0

    # -- transactions (V5.5) ---------------------------------------------------
    def _tx_conn(self):
        return getattr(self._local, "conn", None)

    @contextlib.contextmanager
    def transaction(self, *, immediate: bool = True):
        """Transaction multi-étapes atomique, imbricable en sécurité.

        Niveau externe : BEGIN IMMEDIATE, COMMIT à la sortie normale,
        ROLLBACK complet sur toute exception (audit compris : une action
        annulée ne laisse ni donnée ni trace d'audit mensongère).
        Niveau imbriqué : SAVEPOINT — un échec interne rattrapé par
        l'appelant annule seulement le bloc interne, le reste peut
        continuer (ex. exécution d'action préparée qui échoue proprement).
        query/execute/audit du même fil participent automatiquement.
        immediate=False : BEGIN différé, pour regrouper des lectures sur
        une seule connexion (instantané cohérent, pas de verrou d'écriture
        pris d'avance).
        """
        with self._lock:
            depth = getattr(self._local, "depth", 0)
            if depth:
                conn = self._local.conn
                savepoint = f"imperium_sp_{depth}"
                conn.execute(f"SAVEPOINT {savepoint}")
                self._local.depth = depth + 1
                try:
                    yield conn
                except BaseException:
                    conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                    conn.execute(f"RELEASE SAVEPOINT {savepoint}")
                    raise
                else:
                    conn.execute(f"RELEASE SAVEPOINT {savepoint}")
                finally:
                    self._local.depth = depth
                return
            conn = self._memory or self._connect()
            previous_isolation = conn.isolation_level
            conn.isolation_level = None  # contrôle explicite BEGIN/COMMIT
            self._local.conn = conn
            self._local.depth = 1
            try:
                conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
                yield conn
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            else:
                if conn.in_transaction:
                    conn.execute("COMMIT")
            finally:
                self._local.conn = None
                self._local.depth = 0
                conn.isolation_level = previous_isolation
                if self._memory is None:
                    conn.close()

    @contextlib.contextmanager
    def serialized(self):
        """Sérialise une section critique multi-requêtes sans transaction.

        Contrairement à transaction(), les écritures déjà faites (compteur
        d'échecs TOTP, audit) survivent à une exception métier : c'est le
        comportement voulu pour l'anti-force-brute sous concurrence."""
        with self._lock:
            yield

    def in_transaction(self) -> bool:
        """Vrai si le fil courant est dans une transaction ``transaction()``."""
        return bool(getattr(self._local, "depth", 0))

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        """Exécute un SELECT et retourne toutes les lignes (sqlite3.Row).

        Entrées : SQL avec paramètres liés (``?``), jamais de valeurs
        interpolées dans le texte SQL. Participe à la transaction du fil
        courant si elle existe, sinon connexion éphémère fermée ensuite.
        """
        with self._lock:
            active = self._tx_conn()
            if active is not None:
                return active.execute(sql, params).fetchall()
            conn = self._memory or self._connect()
            try:
                return conn.execute(sql, params).fetchall()
            finally:
                if self._memory is None:
                    conn.close()

    def query_one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        """Comme ``query``, mais retourne la première ligne ou ``None``."""
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: tuple = ()) -> int:
        """Exécute une écriture et retourne l'id de la ligne insérée.

        Hors transaction : commit immédiat, rollback sur erreur.
        Dans une transaction : aucun commit, c'est le bloc englobant
        qui décide (tout ou rien).
        """
        with self._lock:
            active = self._tx_conn()
            if active is not None:
                # Pas de commit : la transaction englobante décide.
                return active.execute(sql, params).lastrowid
            conn = self._memory or self._connect()
            try:
                cur = conn.execute(sql, params)
                conn.commit()
                return cur.lastrowid
            except BaseException:
                conn.rollback()
                raise
            finally:
                if self._memory is None:
                    conn.close()

    def execute_rowcount(self, sql: str, params: tuple = ()) -> int:
        """Comme execute(), mais retourne le nombre de lignes touchées.

        Indispensable aux mises à jour conditionnelles atomiques
        (réclamation de mission, compteur TOTP…) : 0 = course perdue."""
        with self._lock:
            active = self._tx_conn()
            if active is not None:
                return active.execute(sql, params).rowcount
            conn = self._memory or self._connect()
            try:
                cur = conn.execute(sql, params)
                conn.commit()
                return cur.rowcount
            except BaseException:
                conn.rollback()
                raise
            finally:
                if self._memory is None:
                    conn.close()

    def executemany(self, sql: str, rows) -> int:
        """Écritures en lot sur une seule connexion (transaction si active,
        sinon transaction implicite unique : tout ou rien)."""
        rows = list(rows)
        if not rows:
            return 0
        with self._lock:
            active = self._tx_conn()
            if active is not None:
                return active.executemany(sql, rows).rowcount
            with self.transaction() as conn:
                return conn.executemany(sql, rows).rowcount

    # -- pagination bornée (V5.5) ----------------------------------------------
    def paginated_query(self, sql: str, params: tuple = (), limit=None,
                        offset=0, *, default_limit: int = 50,
                        max_limit: int = 500) -> dict:
        """Page bornée + total, pour un SELECT sans LIMIT.

        Le total vient d'un COUNT(*) sur la même requête (sous-requête) :
        mêmes filtres, aucun écart possible entre page et total.
        """
        limit, offset = validate_pagination(
            limit, offset, default_limit=default_limit, max_limit=max_limit)
        if self.in_transaction():
            total_row = self.query_one(
                f"SELECT COUNT(*) AS n FROM ({sql})", params)
            items = self.query(sql + " LIMIT ? OFFSET ?",
                               (*params, limit, offset))
        else:
            # Total + page sur une seule connexion, instantané cohérent.
            with self.transaction(immediate=False):
                total_row = self.query_one(
                    f"SELECT COUNT(*) AS n FROM ({sql})", params)
                items = self.query(sql + " LIMIT ? OFFSET ?",
                                   (*params, limit, offset))
        total = int(total_row["n"]) if total_row else 0
        return page_dict(items, total, limit, offset)

    def count(self, sql: str, params: tuple = ()) -> int:
        """Exécute un SELECT de comptage et retourne le premier nombre (0 si aucune ligne)."""
        row = self.query_one(sql, params)
        return int(row[0]) if row else 0

    def audit(self, event: str, actor_id=None, actor_username: str = "",
              details: str = "", ip: str = "") -> None:
        # Bornes V6 : une entrée d'audit ne doit jamais gonfler la base
        # (identifiant de connexion géant, titre, erreur réseau…).
        """Ajoute une entrée au journal d'audit (table ``audit_log``).

        Entrées : événement, acteur (id + nom), détail, IP. Tous les
        champs texte sont tronqués : une entrée d'audit ne doit jamais
        gonfler la base, même avec une entrée utilisateur géante.
        """
        self.execute(
            "INSERT INTO audit_log(created_at, actor_id, actor_username, event, details, ip)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (iso(utcnow()), actor_id, str(actor_username or "")[:128],
             str(event or "")[:128], str(details or "")[:2000],
             str(ip or "")[:64]),
        )

    # -- mémoire unifiée indexée (V5.5) -----------------------------------------
    def memory_fts_available(self) -> bool:
        """Vrai si l'index plein texte FTS5 de la mémoire unifiée existe.

        Le résultat est mis en cache ; l'absence de FTS5 n'est pas une
        erreur, la recherche retombe alors sur un LIKE borné.
        """
        if self._fts_cache is None:
            try:
                row = self.query_one(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                    " AND name = 'memory_fts'")
                self._fts_cache = bool(row)
            except sqlite3.Error:
                self._fts_cache = False
        return self._fts_cache

    def memory_index_state(self) -> dict:
        """État de l'index mémoire : à resynchroniser ou non, nombre
        d'entrées, date de construction, moteur (FTS5 ou LIKE).
        """
        try:
            row = self.query_one(
                "SELECT dirty, entries, built_at FROM memory_index_state"
                " WHERE id = 1")
        except sqlite3.Error:
            return {"dirty": True, "entries": 0, "built_at": "",
                    "fts": False, "available": False}
        if row is None:
            return {"dirty": True, "entries": 0, "built_at": "",
                    "fts": self.memory_fts_available(), "available": True}
        return {"dirty": bool(row["dirty"]), "entries": int(row["entries"]),
                "built_at": row["built_at"],
                "fts": self.memory_fts_available(), "available": True}

    def sync_memory_index(self, entries: list[dict]) -> dict:
        """Resynchronisation incrémentale par hachage, en une transaction.

        `entries` : dicts kind/ref/title/body/status/date/link/source/
        visibility construits par le domaine (empire30). Seules les
        entrées nouvelles/modifiées sont réécrites (pré-normalisation
        accents ici), les disparues sont retirées. Retourne les compteurs.
        """
        prepared = {}
        for entry in entries:
            kind = str(entry.get("kind", ""))[:60]
            ref = str(entry.get("ref", ""))[:60]
            if not kind or not ref:
                continue
            title = str(entry.get("title", ""))[:500]
            body = str(entry.get("body", "") or "")[:20000]
            status = str(entry.get("status", ""))[:60]
            date_ = str(entry.get("date", ""))[:10]
            link = str(entry.get("link", ""))[:200]
            source = str(entry.get("source", ""))[:300]
            visibility = entry.get("visibility", "public")
            if visibility not in ("public", "confidential", "intel"):
                visibility = "public"
            digest = hashlib.sha256("\x1f".join(
                (kind, ref, title, body, status, date_, link, source,
                 visibility)).encode("utf-8")).hexdigest()
            prepared[(kind, ref)] = (
                kind, ref, title, body, status, date_, link, source,
                visibility, normalize_text(title), normalize_text(body),
                digest)
        with self.transaction():
            existing = {
                (row["kind"], row["ref_id"]): (row["id"], row["content_hash"])
                for row in self.query(
                    "SELECT id, kind, ref_id, content_hash FROM memory_index")}
            upserts = [values for key, values in prepared.items()
                       if existing.get(key, (None, None))[1] != values[-1]]
            stale_ids = [row_id for key, (row_id, _h) in existing.items()
                         if key not in prepared]
            if upserts:
                self.executemany(
                    "INSERT INTO memory_index(kind, ref_id, title, body,"
                    " status, entry_date, link, source, visibility,"
                    " title_norm, body_norm, content_hash)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT(kind, ref_id) DO UPDATE SET"
                    " title = excluded.title, body = excluded.body,"
                    " status = excluded.status,"
                    " entry_date = excluded.entry_date,"
                    " link = excluded.link, source = excluded.source,"
                    " visibility = excluded.visibility,"
                    " title_norm = excluded.title_norm,"
                    " body_norm = excluded.body_norm,"
                    " content_hash = excluded.content_hash",
                    upserts)
            for start in range(0, len(stale_ids), 500):
                chunk = stale_ids[start:start + 500]
                marks = ",".join("?" * len(chunk))
                self.execute(
                    f"DELETE FROM memory_index WHERE id IN ({marks})",
                    tuple(chunk))
            counts, contradictions = self._memory_aggregates()
            now = iso(utcnow())
            self.execute(
                "INSERT INTO memory_index_state(id, dirty, entries, built_at,"
                " counts_json, contradictions_json)"
                " VALUES (1, 0, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET"
                " dirty = 0, entries = excluded.entries,"
                " built_at = excluded.built_at,"
                " counts_json = excluded.counts_json,"
                " contradictions_json = excluded.contradictions_json",
                (len(prepared), now,
                 json.dumps(counts, ensure_ascii=False),
                 json.dumps(contradictions, ensure_ascii=False)))
        return {"added_or_updated": len(upserts), "removed": len(stale_ids),
                "total": len(prepared), "built_at": now}

    @staticmethod
    def _visibility_clause(visibilities) -> tuple[str, tuple]:
        allowed = [v for v in ("public", "confidential", "intel")
                   if v in set(visibilities or ("public",))]
        if not allowed:
            allowed = ["public"]
        return ("m.visibility IN (%s)" % ",".join("?" * len(allowed)),
                tuple(allowed))

    def search_memory_index(self, tokens, phrase: str = "",
                            visibilities=("public",), limit=8,
                            offset=0) -> dict:
        """Recherche indexée : FTS5 MATCH si disponible, sinon LIKE borné
        sur le texte pré-normalisé. Résultats sourcés/datés/statutés,
        visibilité filtrée, bornes strictes. Aucun balayage Python."""
        limit, offset = validate_pagination(
            limit, offset, default_limit=8, max_limit=50)
        clean_tokens = []
        for token in tokens or ():
            token = normalize_text(str(token))
            if re.fullmatch(r"[a-z0-9]{2,40}", token) \
                    and token not in clean_tokens:
                clean_tokens.append(token)
        clean_tokens = clean_tokens[:12]
        if not clean_tokens:
            return {"rows": [], "total": 0, "engine": "aucun",
                    "limit": limit, "offset": offset}
        clause, clause_params = self._visibility_clause(visibilities)
        phrase_norm = normalize_text(phrase or "")
        if self.memory_fts_available():
            terms = " OR ".join(f'"{t}"*' for t in clean_tokens)
            if len(clean_tokens) > 1 and phrase_norm:
                safe_phrase = re.sub(r"[^a-z0-9 ]+", " ", phrase_norm).strip()
                safe_phrase = re.sub(r"\s+", " ", safe_phrase)
                match = f'("{safe_phrase}") OR ({terms})' \
                    if safe_phrase else f"({terms})"
            else:
                match = f"({terms})"
            try:
                # bm25() est incompatible avec COUNT(*) OVER () : total et
                # page en 2 requêtes, regroupées sur une connexion.
                def _run():
                    total = self.count(
                        "SELECT COUNT(*) FROM memory_fts"
                        " JOIN memory_index m ON m.id = memory_fts.rowid"
                        f" WHERE memory_fts MATCH ? AND {clause}",
                        (match, *clause_params))
                    rows = self.query(
                        "SELECT m.kind, m.ref_id AS ref, m.title, m.body,"
                        " m.status, m.entry_date AS date, m.link, m.source,"
                        " -bm25(memory_fts, 10.0, 1.0) AS score"
                        " FROM memory_fts"
                        " JOIN memory_index m ON m.id = memory_fts.rowid"
                        f" WHERE memory_fts MATCH ? AND {clause}"
                        " ORDER BY bm25(memory_fts, 10.0, 1.0) ASC,"
                        " m.entry_date DESC, m.id DESC LIMIT ? OFFSET ?",
                        (match, *clause_params, limit, offset))
                    return rows, total
                if self.in_transaction():
                    rows, total = _run()
                else:
                    with self.transaction(immediate=False):
                        rows, total = _run()
                return {"rows": rows, "total": total, "engine": "fts5",
                        "limit": limit, "offset": offset}
            except sqlite3.Error:
                pass  # repli LIKE borné ci-dessous, jamais d'échec sec
        conditions, params = [], []
        title_score, score_params = [], []
        for token in clean_tokens:
            like = "%" + token.replace("\\", "\\\\").replace(
                "%", "\\%").replace("_", "\\_") + "%"
            conditions.append(
                "(m.title_norm LIKE ? ESCAPE '\\'"
                " OR m.body_norm LIKE ? ESCAPE '\\')")
            params.extend((like, like))
            title_score.append(
                "CASE WHEN m.title_norm LIKE ? ESCAPE '\\' THEN 3 ELSE 0 END"
                " + CASE WHEN m.body_norm LIKE ? ESCAPE '\\' THEN 1 ELSE 0 END")
            score_params.extend((like, like))
        where = f"{clause} AND ({' OR '.join(conditions)})"
        rows = self.query(
            "SELECT m.kind, m.ref_id AS ref, m.title, m.body, m.status,"
            " m.entry_date AS date, m.link, m.source,"
            f" ({' + '.join(title_score)}) AS score,"
            " COUNT(*) OVER () AS _total"
            f" FROM memory_index m WHERE {where}"
            " ORDER BY score DESC, m.entry_date DESC, m.id DESC"
            " LIMIT ? OFFSET ?",
            (*score_params, *clause_params, *params, limit, offset))
        if rows:
            total = int(rows[0]["_total"])
        else:
            total = self.count(
                f"SELECT COUNT(*) FROM memory_index m WHERE {where}",
                (*clause_params, *params))
        return {"rows": rows, "total": total, "engine": "like-borne",
                "limit": limit, "offset": offset}

    def memory_counts(self, visibilities=("public",)) -> dict:
        """Nombre d'entrées de l'index mémoire par type, filtré par
        visibilité (``public``/``confidential``/``intel`` selon les
        droits de l'acteur — le filtrage est fait en SQL).
        """
        cached = self._cached_aggregates()
        # Le cache ne précalcule que les combinaisons contenant
        # « public » (celles des rôles réels). Toute autre combinaison
        # (ex. intel seul) doit retomber sur le calcul SQL, sinon elle
        # répondrait {} à tort alors que des entrées existent.
        key = self._visibility_key(visibilities)
        if cached is not None and key in cached[0]:
            return dict(cached[0][key])
        clause, params = self._visibility_clause(visibilities)
        return {row["kind"]: int(row["n"]) for row in self.query(
            f"SELECT m.kind, COUNT(*) AS n FROM memory_index m"
            f" WHERE {clause} GROUP BY m.kind", params)}

    def memory_entries_page(self, visibilities=("public",), limit=None,
                            offset=0) -> dict:
        """Entrées de l'index (visibilité filtrée), paginées si demandé.
        limit=None : tout (compatibilité historique de knowledge_entries)."""
        clause, params = self._visibility_clause(visibilities)
        sql = ("SELECT m.kind, m.ref_id AS ref, m.title, m.body, m.status,"
               " m.entry_date AS date, m.link, m.source"
               f" FROM memory_index m WHERE {clause} ORDER BY m.kind, m.id")
        if limit is None:
            rows = self.query(sql, params)
            return page_dict(rows, len(rows), len(rows), 0)
        return self.paginated_query(sql, params, limit, offset,
                                    default_limit=100, max_limit=1000)

    @staticmethod
    def _visibility_key(visibilities) -> str:
        return "+".join(v for v in ("public", "confidential", "intel")
                        if v in set(visibilities or ("public",)))

    _VISIBILITY_COMBOS = (
        ("public",), ("public", "confidential"), ("public", "intel"),
        ("public", "confidential", "intel"))

    def _memory_aggregates(self) -> tuple[dict, dict]:
        """Compteurs + contradictions par combinaison de visibilité,
        précalculés à la synchronisation (lus ensuite en O(1))."""
        counts, contradictions = {}, {}
        for combo in self._VISIBILITY_COMBOS:
            key = self._visibility_key(combo)
            clause, params = self._visibility_clause(combo)
            counts[key] = {row["kind"]: int(row["n"])
                           for row in self.query(
                               "SELECT m.kind, COUNT(*) AS n"
                               f" FROM memory_index m WHERE {clause}"
                               " GROUP BY m.kind", params)}
            contradictions[key] = self._contradictions_sql(combo, 20)
        return counts, contradictions

    def _cached_aggregates(self) -> tuple[dict, dict] | None:
        try:
            row = self.query_one(
                "SELECT dirty, counts_json, contradictions_json"
                " FROM memory_index_state WHERE id = 1")
        except sqlite3.Error:
            return None
        if not row or row["dirty"] or not row["counts_json"]:
            return None
        try:
            return (json.loads(row["counts_json"]),
                    json.loads(row["contradictions_json"] or "{}"))
        except (ValueError, TypeError):
            return None

    def memory_contradictions(self, visibilities=("public",),
                              limit: int = 20) -> list[dict]:
        """Même titre normalisé, statuts divergents : calculé en SQL
        (GROUP BY indexé), borné, visibilité filtrée.

        Deux temps : les titres candidats d'abord (HAVING), puis les
        statuts de ces seuls titres — pas de sous-requête corrélée
        évaluée pour chaque titre de la base.
        """
        limit, _ = validate_pagination(limit, 0, default_limit=20,
                                       max_limit=100)
        if limit <= 20:
            cached = self._cached_aggregates()
            key = self._visibility_key(visibilities)
            if cached is not None and key in cached[1]:
                return cached[1][key][:limit]
        return self._contradictions_sql(visibilities, limit)

    def _contradictions_sql(self, visibilities, limit: int) -> list[dict]:
        clause, params = self._visibility_clause(visibilities)
        candidates = self.query(
            f"SELECT m.title_norm, COUNT(*) AS n FROM memory_index m"
            f" WHERE {clause} GROUP BY m.title_norm"
            " HAVING COUNT(*) > 1 AND COUNT(DISTINCT m.status) > 1"
            " ORDER BY n DESC LIMIT ?", (*params, limit))
        if not candidates:
            return []
        norms = [row["title_norm"] for row in candidates]
        marks = ",".join("?" * len(norms))
        details = self.query(
            "SELECT m.title_norm, MIN(m.title) AS subject, m.status"
            f" FROM memory_index m WHERE {clause}"
            f" AND m.title_norm IN ({marks})"
            " GROUP BY m.title_norm, m.status",
            (*params, *norms))
        by_norm: dict[str, dict] = {}
        for row in details:
            entry = by_norm.setdefault(
                row["title_norm"],
                {"subject": row["subject"], "statuses": set()})
            entry["statuses"].add(row["status"])
        return [{
            "subject": by_norm[norm]["subject"],
            "detail": "Statuts divergents dans la base unifiée : " +
                      ", ".join(sorted(by_norm[norm]["statuses"])) +
                      ". Arbitrage impérial requis, rien n'est tranché"
                      " en silence.",
        } for norm in norms if norm in by_norm]

    # -- intégrité au démarrage + réparations sûres (V5.5) ----------------------
    def verify_integrity(self, *, repair: bool = False,
                         vacuum: bool = False, quick: bool = False) -> dict:
        """Vérification structurée, réparations sûres guidées sans perte.

        Contrôles : integrity_check (ou quick_check), clés étrangères,
        tables attendues, version de schéma, journal WAL, index mémoire.
        repair=True : recrée les objets additifs manquants (index/tables
        V5.5), REINDEX + ANALYZE, reconstruit l'index FTS mémoire et
        marque la mémoire à resynchroniser. vacuum=True (et repair) :
        VACUUM seulement si l'intégrité est saine et l'espace libre
        significatif (> 20 % des pages). Aucune donnée métier supprimée,
        jamais.
        """
        def run_checks() -> tuple[list[dict], dict]:
            """Aide locale : voir le contexte de la fonction englobante."""
            checks: list[dict] = []
            info: dict = {}
            pragma = "quick_check" if quick else "integrity_check"
            try:
                messages = [row[0] for row in
                            self.query(f"PRAGMA {pragma}")]
                ok = messages == ["ok"]
                checks.append({
                    "name": f"Intégrité SQLite ({pragma})", "ok": ok,
                    "detail": "Base saine." if ok
                    else "; ".join(str(m) for m in messages[:5])})
                info["integrity_ok"] = ok
            except sqlite3.Error as exc:
                checks.append({"name": f"Intégrité SQLite ({pragma})",
                               "ok": False, "detail": str(exc)})
                info["integrity_ok"] = False
            try:
                fk = self.query("PRAGMA foreign_key_check")
                checks.append({
                    "name": "Clés étrangères", "ok": not fk,
                    "detail": "Aucune référence cassée." if not fk
                    else f"{len(fk)} référence(s) cassée(s) : "
                         + ", ".join(sorted({str(r[0]) for r in fk[:5]}))})
            except sqlite3.Error as exc:
                checks.append({"name": "Clés étrangères", "ok": False,
                               "detail": str(exc)})
            present = {row[0] for row in self.query(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            missing = [t for t in EXPECTED_TABLES if t not in present]
            info["tables_present"] = len(present & set(EXPECTED_TABLES))
            info["tables_missing"] = missing
            checks.append({
                "name": "Tables attendues", "ok": not missing,
                "detail": f"{info['tables_present']}/{len(EXPECTED_TABLES)}"
                          " tables présentes."
                          + (f" Manquantes : {', '.join(missing)}."
                             if missing else "")})
            version = self.schema_version()
            info["schema_version"] = version
            checks.append({
                "name": "Version du schéma", "ok": version == SCHEMA_VERSION,
                "detail": f"Schéma v{version} (attendu v{SCHEMA_VERSION})."})
            try:
                mode = str(self.query_one("PRAGMA journal_mode")[0]).lower()
            except (sqlite3.Error, TypeError, IndexError):
                mode = "inconnu"
            info["journal_mode"] = mode
            checks.append({
                "name": "Journal WAL",
                "ok": mode == "wal" or str(self.path) == ":memory:",
                "detail": f"Mode actuel : {mode}."})
            state = self.memory_index_state()
            info["memory_index"] = state
            checks.append({
                "name": "Index mémoire unifiée",
                "ok": state["available"],
                "detail": (f"{state['entries']} entrée(s), moteur "
                           f"{'FTS5' if state['fts'] else 'LIKE borné'}"
                           + (", resynchronisation en attente."
                              if state["dirty"] else ", à jour."))
                if state["available"] else
                "Table memory_index absente (réparation possible)."})
            try:
                pages = self.count("SELECT page_count FROM pragma_page_count()")
                free = self.count(
                    "SELECT freelist_count FROM pragma_freelist_count()")
            except sqlite3.Error:
                pages, free = 0, 0
            info["page_count"], info["freelist_count"] = pages, free
            return checks, info

        checks, info = run_checks()
        repairs: list[dict] = []
        if repair:
            def attempt(action: str, fn) -> None:
                """Aide locale : voir le contexte de la fonction englobante."""
                try:
                    detail = fn() or "Fait."
                    repairs.append({"action": action, "ok": True,
                                    "detail": str(detail)})
                except Exception as exc:
                    repairs.append({"action": action, "ok": False,
                                    "detail": str(exc)})

            attempt("Objets additifs V5.5 (index, mémoire unifiée)",
                    lambda: f"{self._ensure_v55_schema()['indexes']} index"
                            " vérifiés/créés.")
            if info.get("integrity_ok"):
                attempt("REINDEX", lambda: (self.execute("REINDEX"), "Index reconstruits.")[1])
                attempt("ANALYZE (statistiques optimiseur)",
                        lambda: (self.execute("ANALYZE"), "Statistiques recalculées.")[1])
                attempt("PRAGMA optimize",
                        lambda: (self.execute("PRAGMA optimize"), "Optimisation appliquée.")[1])
                if self.memory_fts_available():
                    attempt(
                        "Reconstruction index FTS mémoire",
                        lambda: (self.execute(
                            "INSERT INTO memory_fts(memory_fts)"
                            " VALUES ('rebuild')"),
                            "Index FTS reconstruit.")[1])
                attempt(
                    "Mémoire marquée à resynchroniser",
                    lambda: (self.execute(
                        "UPDATE memory_index_state SET dirty = 1 WHERE id = 1"),
                        "Resynchronisation à la prochaine recherche.")[1])
                pages, free = info.get("page_count", 0), \
                    info.get("freelist_count", 0)
                if vacuum and pages and free / pages > 0.20 \
                        and str(self.path) != ":memory:":
                    def _vacuum():
                        with self._lock:
                            conn = self._connect()
                            try:
                                conn.isolation_level = None
                                conn.execute("VACUUM")
                            finally:
                                conn.close()
                        return (f"VACUUM effectué ({free}/{pages} pages"
                                " libres récupérées).")
                    attempt("VACUUM conditionnel", _vacuum)
                elif vacuum:
                    repairs.append({
                        "action": "VACUUM conditionnel", "ok": True,
                        "detail": "Non nécessaire : espace libre faible"
                                  " (seuil 20 % des pages)."})
            else:
                repairs.append({
                    "action": "Réparations structurelles", "ok": False,
                    "detail": "Refusées : intégrité SQLite non saine."
                              " Restaurez une sauvegarde vérifiée ; aucune"
                              " écriture de réparation tentée."})
            checks, info = run_checks()
        return {
            "ok": all(check["ok"] for check in checks),
            "schema_version": info.get("schema_version"),
            "expected_schema_version": SCHEMA_VERSION,
            "journal_mode": info.get("journal_mode"),
            "tables": {"present": info.get("tables_present"),
                       "expected": len(EXPECTED_TABLES),
                       "missing": info.get("tables_missing", [])},
            "memory_index": info.get("memory_index"),
            "page_count": info.get("page_count"),
            "freelist_count": info.get("freelist_count"),
            "db_bytes": self.size_bytes(),
            "checks": checks,
            "repairs": repairs,
        }

    def size_bytes(self) -> int:
        """Taille de la base en octets (0 si le fichier est illisible)."""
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
            active = self._tx_conn()
            source = active or self._memory or self._connect()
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
                if self._memory is None and active is None:
                    source.close()
