"""IMPERIUM OS V6.0 « profondeur produit » — Gardien des Systèmes (G-002).

Bibliothèque standard uniquement, SQLite locale, aucune ressource
externe, rien d'inventé dans les données impériales. Chaque écriture
est auditée (sans corps de commentaire ni contenu importé), chaque
lecture revérifie la visibilité de l'objet côté serveur.

Fonctionnalités :
- Favoris et épingles par utilisateur (décisions, documents d'archives,
  objectifs, tâches, personnel, départements, pages internes connues),
  ordre personnel. Boutons branchés aussi sur les anciennes fiches.
- Commentaires et fils de discussion sur décisions, documents
  d'archives, objectifs, tâches, personnel et départements :
  réponse, suppression par l'auteur ou l'EMPEREUR
  (suppression douce : le fil reste lisible), notification ciblée.
- Historique d'activité par objet : audit existant + commentaires +
  dates de l'objet, fusionnés chronologiquement. L'audit historique ne
  porte pas d'identifiant d'objet : le rattachement ancien se fait par
  le titre cité dans le détail (limite honnête, homonymes possibles) ;
  les événements V6.0 portent un marqueur ``[type#id]`` exact.
- Vues enregistrées et filtres persistants par utilisateur sur les
  listes V6.0 (recherche, statut, tri, sens), réapplicables en un clic.
- Import CSV/JSON avec aperçu et correspondance de colonnes
  (décisions, documents d'archives, objectifs, tâches, personnel,
  équipements de maintenance) :
  validation ligne par ligne, rapport d'erreurs et d'avertissements,
  aucune écriture dans les registres cibles avant confirmation
  explicite. L'aperçu est stocké temporairement côté serveur
  (``v60_import_sessions``, purgé après 24 h) pour permettre la
  correspondance de colonnes sans réémettre le fichier.
- Notifications temps réel SSE : le service expose les notifications
  postérieures à un curseur ; le flux HTTP vit dans web60.py, le
  polling existant (salle de contrôle) est inchangé.
- Corbeille globale unifiée : éléments ``trash_items`` existants plus
  les suppressions douces orphelines (décisions, documents, tâches,
  notes), restauration transactionnelle, purge définitive à double
  validation serveur (mot « PURGER » + case + effectif attendu).
- Listes triables/filtrables côté serveur (tri sur liste blanche,
  jamais d'identifiant SQL venu de l'utilisateur).

Schéma : la V5.5 a déjà porté la base au schéma v7 (tables ``v55_*``,
voir empire55.migrate_v7 branché dans web.py). La V6.0 ajoute donc un
schéma v8 strictement additif (tables ``v60_*``) : ``ensure_schema``
idempotent, ``migrate_v8`` porte ``PRAGMA user_version`` à 8 sans
toucher à aucune table ni donnée existante.
Guide de lecture : les définitions d'abord (schéma v8, listes
triables ``LIST_MODULES``, cibles d'import ``IMPORT_TARGETS``), puis
``V60Service`` par sections (objets et accès, favoris, commentaires,
historique, listes, vues enregistrées, import guidé, notifications,
corbeille unifiée). Règle d'or du fichier : la visibilité d'un objet
est toujours revérifiée côté serveur avant lecture ou écriture.
Erreurs affichables : ``V60Error`` en français.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import sqlite3
import unicodedata
from datetime import date, datetime, timedelta, timezone

from .db import iso, utcnow
from .modules import (ARCHIVE_CATEGORIES, CONFIDENTIAL_CATEGORY,
                      PERSONNEL_STATUSES, RANKS, STATUSES)

SCHEMA_VERSION_60 = 8

SCHEMA_V8 = """
CREATE TABLE IF NOT EXISTS v60_favorites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN
        ('decision','document','objectif','tache','personnel',
         'departement','page')),
    ref_id TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(user_id, kind, ref_id)
);
CREATE TABLE IF NOT EXISTS v60_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN
        ('decision','document','objectif','tache','personnel',
         'departement')),
    ref_id INTEGER NOT NULL,
    parent_id INTEGER REFERENCES v60_comments(id) ON DELETE SET NULL,
    author_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    author_name TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    deleted_at TEXT,
    deleted_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS v60_saved_views (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    module TEXT NOT NULL,
    name TEXT NOT NULL,
    params_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, module, name COLLATE NOCASE)
);
CREATE TABLE IF NOT EXISTS v60_import_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target TEXT NOT NULL,
    format TEXT NOT NULL CHECK (format IN ('csv','json')),
    columns_json TEXT NOT NULL DEFAULT '[]',
    mapping_json TEXT NOT NULL DEFAULT '{}',
    rows_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'apercu'
        CHECK (status IN ('apercu','confirme','annule')),
    created_at TEXT NOT NULL,
    confirmed_at TEXT,
    result_json TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_v60_favorites_user
    ON v60_favorites(user_id, pinned DESC, position, id);
CREATE INDEX IF NOT EXISTS idx_v60_comments_object
    ON v60_comments(kind, ref_id, id);
CREATE INDEX IF NOT EXISTS idx_v60_comments_parent
    ON v60_comments(parent_id);
CREATE INDEX IF NOT EXISTS idx_v60_views_user
    ON v60_saved_views(user_id, module, name);
CREATE INDEX IF NOT EXISTS idx_v60_import_user
    ON v60_import_sessions(user_id, status, created_at DESC)
"""

# Bornes dures (anti-DoS, cohérentes avec l'audit V5/V5.5).
MAX_COMMENT_BODY = 4000
MAX_FAVORITES_PER_USER = 500
MAX_SAVED_VIEWS_PER_USER = 100
MAX_VIEW_NAME = 80
MAX_IMPORT_CHARS = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 500
MAX_IMPORT_COLUMNS = 40
MAX_CELL_CHARS = 20000
PAGE_SIZE_DEFAULT = 25
PAGE_SIZE_MAX = 100
IMPORT_SESSION_TTL_HOURS = 24

FAVORITE_KINDS = ("decision", "document", "objectif", "tache",
                  "personnel", "departement", "page")
COMMENT_KINDS = ("decision", "document", "objectif", "tache",
                 "personnel", "departement")
# Projets d'objectifs (miroir empire50.PROJECTS, sans import croisé).
GOAL_PROJECTS = ("IMPERIUM OS", "NOVA OS", "ENTRE LES CENDRES",
                 "BTS MSP", "Univers Impérial", "Personnel", "Autre")

KIND_LABELS = {
    "decision": "Décision", "document": "Document d'archives",
    "objectif": "Objectif", "tache": "Tâche", "page": "Page",
    "note": "Note", "personnel": "Personnel",
    "departement": "Département", "equipement": "Équipement",
}

# Pages internes épinglables : liste blanche fermée (chemin -> libellé,
# permission requise pour voir/épingler). Aucune URL libre : un favori
# ne doit jamais devenir un lien externe ou un vecteur d'injection.
PINNABLE_PAGES = {
    "/dashboard": ("Salle de contrôle", "control.view"),
    "/chat": ("Parler à 7874", "chat.view"),
    "/decisions": ("Registre des décisions", "decisions.view"),
    "/archives": ("Archives documentaires", "archives.view"),
    "/personnel": ("Personnel impérial", "personnel.view"),
    "/departments": ("Départements", "departments.view"),
    "/goals": ("Objectifs impériaux", "goals.view"),
    "/maintenance": ("Maintenance", "maintenance.view"),
    "/calendar": ("Calendrier impérial", "calendar.view"),
    "/v55": ("Centre V5.5", "v55.view"),
    "/v55/messages": ("Messagerie interne", "messages.use"),
    "/v55/documents": ("Documents riches", "richdocs.use"),
    "/v55/help": ("Centre d'aide", "help.view"),
    "/v60": ("Centre V6.0", "v60.view"),
    "/v60/favoris": ("Vos favoris", "v60.view"),
    "/v60/import": ("Import guidé", "v60.view"),
    "/notifications": ("Notifications", "notifications.view"),
}

# Permissions V6.0 par rôle — à fusionner telles quelles dans
# identity.PERMISSIONS par le coordinateur. Sans fusion, web60.can60()
# retombe sur cette table : rien n'est ouvert au-delà de ce qui est
# déclaré ici. L'import et la corbeille réutilisent les permissions
# existantes (decisions.manage, tasks.manage, personnel.manage,
# maintenance.manage, trash.manage) : aucun élargissement silencieux.
_READ_60 = {"v60.view", "favorites.use", "comments.use",
            "savedviews.use", "events.stream"}
PERMISSIONS_60 = {
    "EMPEREUR": frozenset(_READ_60),
    "ADMINISTRATEUR": frozenset(_READ_60),
    "AGENT": frozenset(_READ_60),
}

TASK_STATUSES = ("À faire", "En cours", "Terminée", "Archivée")
TASK_PRIORITIES = ("Basse", "Normale", "Haute", "Impériale")
GOAL_STATUSES = ("EN COURS", "EN PAUSE", "TERMINÉ", "ABANDONNÉ")
EQUIPMENT_STATUSES = ("En service", "En panne", "En maintenance",
                      "Arrêté", "À vérifier")
CRITICALITIES = ("Basse", "Normale", "Haute", "Critique")


class V60Error(ValueError):
    """Erreur métier V6.0, message affichable en français."""


# Tables v60 dont le CHECK « kind » a été élargi après la V6.0
# (personnel/département/objectif/tâche commentables et favorisables).
# Une base V6.0 existante garde l'ancien CHECK : on reconstruit la
# table à l'identique (colonnes, données, index) avec le nouveau.
_KIND_TABLES = {
    "v60_favorites": (
        "CREATE TABLE v60_favorites_new ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " user_id INTEGER NOT NULL REFERENCES users(id)"
        " ON DELETE CASCADE,"
        " kind TEXT NOT NULL CHECK (kind IN ('decision','document',"
        "'objectif','tache','personnel','departement','page')),"
        " ref_id TEXT NOT NULL,"
        " pinned INTEGER NOT NULL DEFAULT 0,"
        " position INTEGER NOT NULL DEFAULT 0,"
        " created_at TEXT NOT NULL,"
        " UNIQUE(user_id, kind, ref_id))",
        "id, user_id, kind, ref_id, pinned, position, created_at"),
    "v60_comments": (
        "CREATE TABLE v60_comments_new ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " kind TEXT NOT NULL CHECK (kind IN ('decision','document',"
        "'objectif','tache','personnel','departement')),"
        " ref_id INTEGER NOT NULL,"
        " parent_id INTEGER REFERENCES v60_comments_new(id)"
        " ON DELETE SET NULL,"
        " author_id INTEGER NOT NULL REFERENCES users(id)"
        " ON DELETE CASCADE,"
        " author_name TEXT NOT NULL DEFAULT '',"
        " body TEXT NOT NULL,"
        " created_at TEXT NOT NULL,"
        " deleted_at TEXT,"
        " deleted_by TEXT NOT NULL DEFAULT '')",
        "id, kind, ref_id, parent_id, author_id, author_name, body,"
        " created_at, deleted_at, deleted_by"),
}


def _widen_kind_checks(db):
    """Reconstruit v60_favorites/v60_comments si leur CHECK est
    l'ancien (base V6.0). Sans perte, idempotent : une table déjà
    élargie (ou absente, créée ensuite par SCHEMA_V8) est laissée."""
    for table, (ddl, columns) in _KIND_TABLES.items():
        row = db.query_one(
            "SELECT sql FROM sqlite_master WHERE type = 'table'"
            " AND name = ?", (table,))
        if row is None or "'personnel'" in (row[0] or ""):
            continue
        with db.transaction():
            db.execute(ddl)
            db.execute(
                f"INSERT INTO {table}_new({columns})"
                f" SELECT {columns} FROM {table}")
            db.execute(f"DROP TABLE {table}")
            db.execute(f"ALTER TABLE {table}_new RENAME TO {table}")


def ensure_schema(db):
    """Crée les tables v8 (v60_*) si absentes, élargit les CHECK
    « kind » d'une base V6.0 existante. Idempotent, sans perte, ne
    touche pas à PRAGMA user_version (voir migrate_v8)."""
    _widen_kind_checks(db)
    for statement in SCHEMA_V8.split(";"):
        statement = statement.strip()
        if statement:
            db.execute(statement)


def migrate_v8(db):
    """Migration schéma v7 -> v8 : tables v60_* + user_version = 8.
    Idempotente : rejouable sans effet de bord, aucune donnée touchée."""
    ensure_schema(db)
    if db.schema_version() < SCHEMA_VERSION_60:
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION_60}")
    return db.schema_version()


def _clean(value, limit=500):
    """Texte nettoyé : chaîne, espaces de bord retirés, longueur bornée."""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return value.strip()[:limit]


def _bounded_int(value, default, low, high):
    """Entier borné entre low et high ; valeur illisible = défaut, jamais
    de plantage."""
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def _page_params(page, per_page):
    """Page et taille de page validées et bornées."""
    return (_bounded_int(page, 1, 1, 100000),
            _bounded_int(per_page, PAGE_SIZE_DEFAULT, 1, PAGE_SIZE_MAX))


def _paginate(total, page, per_page):
    """Métadonnées de pagination : total, pages, page ramenée dans les
    bornes, offset."""
    pages = max(1, math.ceil(total / per_page)) if total else 1
    page = min(page, pages)
    return {"total": total, "page": page, "pages": pages,
            "per_page": per_page, "offset": (page - 1) * per_page}


def _like(query):
    """Motif LIKE sûr : %, _ et antislash échappés pour chercher le texte
    tel quel."""
    escaped = query.replace("\\", "\\\\").replace("%", "\\%") \
        .replace("_", "\\_")
    return f"%{escaped}%"


def _norm_key(value):
    """Clé de rapprochement de colonnes : minuscules, sans accents,
    alphanumérique seulement (« Échéance » -> « echeance »)."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _valid_date(value):
    """Date ISO AAAA-MM-JJ stricte et réelle, sinon None."""
    value = _clean(value, 10)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Définitions des listes triables/filtrables (tri sur liste blanche).
# --------------------------------------------------------------------------
LIST_MODULES = {
    "decisions": {
        "label": "Décisions", "permission": "decisions.view",
        "table": "decisions", "title_col": "title",
        "columns": (("title", "Titre"), ("status", "Statut"),
                    ("decision_date", "Date"), ("author", "Auteur"),
                    ("updated_at", "Modifiée le")),
        "statuses": STATUSES, "status_col": "status",
        "search_cols": ("title", "body", "author"),
        "extra_where": "deleted_at IS NULL",
        "link": "/v60/objets/decision/{id}",
    },
    "documents": {
        "label": "Documents d'archives", "permission": "archives.view",
        "table": "documents", "title_col": "title",
        "columns": (("title", "Titre"), ("category", "Catégorie"),
                    ("status", "Statut"), ("updated_at", "Modifié le")),
        "statuses": STATUSES, "status_col": "status",
        "search_cols": ("title", "content"),
        "extra_where": "deleted_at IS NULL",
        "link": "/v60/objets/document/{id}",
        "confidential": True,
    },
    "taches": {
        "label": "Tâches", "permission": "tasks.view",
        "table": "tasks", "title_col": "title",
        "columns": (("title", "Titre"), ("status", "Statut"),
                    ("priority", "Priorité"), ("due_at", "Échéance"),
                    ("category", "Catégorie")),
        "statuses": TASK_STATUSES, "status_col": "status",
        "search_cols": ("title", "notes", "category"),
        "extra_where": "deleted_at IS NULL",
        "link": "/v60/objets/tache/{id}",
    },
    "objectifs": {
        "label": "Objectifs", "permission": "goals.view",
        "table": "goals", "title_col": "title",
        "columns": (("title", "Titre"), ("status", "Statut"),
                    ("progress", "Progression"),
                    ("target_date", "Échéance"), ("project", "Projet")),
        "statuses": GOAL_STATUSES, "status_col": "status",
        "search_cols": ("title", "description", "project"),
        "extra_where": "1 = 1",
        "link": "/v60/objets/objectif/{id}",
    },
    "personnel": {
        "label": "Personnel", "permission": "personnel.view",
        "table": "personnel", "title_col": "name",
        "columns": (("name", "Nom"), ("function", "Fonction"),
                    ("rank", "Grade"), ("status", "Statut"),
                    ("updated_at", "Modifié le")),
        "statuses": PERSONNEL_STATUSES, "status_col": "status",
        "search_cols": ("name", "function", "rank"),
        "extra_where": "1 = 1",
        "link": "/v60/objets/personnel/{id}",
    },
    "equipements": {
        "label": "Équipements (maintenance)",
        "permission": "maintenance.view",
        "table": "equipment", "title_col": "name",
        "columns": (("name", "Nom"), ("code", "Code"),
                    ("location", "Emplacement"),
                    ("criticality", "Criticité"), ("status", "Statut"),
                    ("next_service", "Prochain entretien")),
        "statuses": EQUIPMENT_STATUSES, "status_col": "status",
        "search_cols": ("name", "code", "location", "notes"),
        "extra_where": "1 = 1",
        "link": "",
    },
}

# --------------------------------------------------------------------------
# Cibles d'import : champs, alias de colonnes, permission d'écriture.
# --------------------------------------------------------------------------
IMPORT_TARGETS = {
    "decisions": {
        "label": "Décisions impériales", "permission": "decisions.manage",
        "fields": (
            ("titre", "Titre", True, ("titre", "title", "decision",
                                      "intitule", "nom")),
            ("date", "Date (AAAA-MM-JJ)", False,
             ("date", "decisiondate", "datedecision", "jour")),
            ("statut", "Statut", False, ("statut", "status", "etat")),
            ("corps", "Corps / détail", False,
             ("corps", "body", "detail", "description", "texte",
              "contenu")),
            ("auteur", "Auteur", False, ("auteur", "author", "par")),
        ),
    },
    "documents": {
        "label": "Documents d'archives",
        "permission": "archives.manage",
        "fields": (
            ("titre", "Titre", True, ("titre", "title", "document",
                                      "intitule", "nom")),
            ("categorie", "Catégorie d'archive (nom ou n° 01-12)",
             False, ("categorie", "category", "classement", "dossier")),
            ("statut", "Statut", False, ("statut", "status", "etat")),
            ("contenu", "Contenu", False,
             ("contenu", "content", "texte", "corps", "detail")),
        ),
    },
    "objectifs": {
        "label": "Objectifs impériaux", "permission": "goals.manage",
        "fields": (
            ("titre", "Titre", True, ("titre", "title", "objectif",
                                      "intitule", "nom")),
            ("projet", "Projet", False,
             ("projet", "project", "domaine", "programme")),
            ("statut", "Statut", False, ("statut", "status", "etat")),
            ("progression", "Progression (0-100)", False,
             ("progression", "progress", "avancement", "pourcentage")),
            ("echeance", "Échéance (AAAA-MM-JJ)", False,
             ("echeance", "due", "targetdate", "datecible", "date")),
            ("description", "Description", False,
             ("description", "detail", "notes", "texte")),
        ),
    },
    "taches": {
        "label": "Tâches", "permission": "tasks.manage",
        "fields": (
            ("titre", "Titre", True, ("titre", "title", "tache",
                                      "intitule", "nom")),
            ("categorie", "Catégorie", False,
             ("categorie", "category", "projet", "domaine")),
            ("echeance", "Échéance (AAAA-MM-JJ)", False,
             ("echeance", "due", "dueat", "date", "pourle")),
            ("priorite", "Priorité", False,
             ("priorite", "priority", "urgence")),
            ("statut", "Statut", False, ("statut", "status", "etat")),
            ("notes", "Notes", False, ("notes", "note", "detail",
                                       "description")),
        ),
    },
    "personnel": {
        "label": "Personnel impérial", "permission": "personnel.manage",
        "fields": (
            ("nom", "Nom", True, ("nom", "name", "personne",
                                  "identite")),
            ("fonction", "Fonction", False,
             ("fonction", "function", "poste", "role", "emploi")),
            ("grade", "Grade", False, ("grade", "rank", "rang")),
            ("statut", "Statut", False, ("statut", "status", "etat")),
            ("departement", "Département (nom exact)", False,
             ("departement", "department", "service")),
            ("notes", "Notes", False, ("notes", "note", "detail")),
        ),
    },
    "equipements": {
        "label": "Équipements de maintenance",
        "permission": "maintenance.manage",
        "fields": (
            ("nom", "Nom", True, ("nom", "name", "equipement",
                                  "machine")),
            ("code", "Code", False, ("code", "reference", "ref",
                                     "inventaire")),
            ("emplacement", "Emplacement", False,
             ("emplacement", "location", "lieu", "zone", "atelier")),
            ("criticite", "Criticité", False,
             ("criticite", "criticality", "importance")),
            ("statut", "Statut", False, ("statut", "status", "etat")),
            ("intervalle_jours", "Intervalle préventif (jours)", False,
             ("intervallejours", "intervalle", "periodicite",
              "intervaldays")),
            ("prochain_entretien", "Prochain entretien (AAAA-MM-JJ)",
             False, ("prochainentretien", "nextservice",
                     "prochainservice", "echeance")),
            ("notes", "Notes", False, ("notes", "note", "detail")),
        ),
    },
}


class V60Service:
    """Logique métier V6.0. Chaque écriture est auditée sans contenu
    sensible (ni corps de commentaire, ni lignes importées)."""

    def __init__(self, db):
        self.db = db
        ensure_schema(db)

    # ------------------------------------------------------------- utilitaires
    @staticmethod
    def _require(user, permission):
        """Vérifie une permission (matrice du compte ou table V6.0) ; sinon
        V60Error."""
        if user is None or not getattr(user, "is_active", False):
            raise V60Error("Session inactive : reconnectez-vous, "
                           "s'il vous plaît.")
        if user.can(permission):
            return
        if permission in PERMISSIONS_60.get(user.role, frozenset()):
            return
        raise V60Error("Votre rôle ne vous autorise pas cette action.")

    def _count(self, sql, params=()):
        """Compte SQL qui retombe à 0 si la table est absente (base partielle)."""
        try:
            row = self.db.query_one(sql, params)
            return int(row[0]) if row else 0
        except sqlite3.Error:
            return 0

    def hub_summary(self, user):
        """Compteurs du centre V6.0 pour ce compte : favoris, épingles, vues,
        corbeille…"""
        self._require(user, "v60.view")
        summary = {
            "favoris": self._count(
                "SELECT COUNT(*) FROM v60_favorites WHERE user_id = ?",
                (user.id,)),
            "epingles": self._count(
                "SELECT COUNT(*) FROM v60_favorites"
                " WHERE user_id = ? AND pinned = 1", (user.id,)),
            "vues": self._count(
                "SELECT COUNT(*) FROM v60_saved_views WHERE user_id = ?",
                (user.id,)),
            "commentaires": self._count(
                "SELECT COUNT(*) FROM v60_comments"
                " WHERE author_id = ? AND deleted_at IS NULL",
                (user.id,)),
            "non_lues": self._count(
                "SELECT COUNT(*) FROM notifications"
                " WHERE user_id = ? AND read_at IS NULL", (user.id,)),
            "corbeille": None,
        }
        if user.can("trash.manage"):
            summary["corbeille"] = len(self._trash_rows(user))
        return summary

    # ------------------------------------------------------- objets et accès
    def _object_row(self, user, kind, ref_id):
        """Ligne brute si l'objet existe ET est visible par l'utilisateur,
        sinon None (aucune fuite : introuvable et interdit se confondent)."""
        ref_id = _bounded_int(ref_id, 0, 0, 10 ** 9)
        if kind == "decision":
            if not user.can("decisions.view"):
                return None
            return self.db.query_one(
                "SELECT * FROM decisions WHERE id = ?"
                " AND deleted_at IS NULL", (ref_id,))
        if kind == "document":
            if not user.can("archives.view"):
                return None
            clause, params = "", ()
            if not user.can("archives.confidential"):
                clause, params = " AND category != ?", \
                    (CONFIDENTIAL_CATEGORY,)
            return self.db.query_one(
                "SELECT * FROM documents WHERE id = ?"
                " AND deleted_at IS NULL" + clause, (ref_id, *params))
        if kind == "objectif":
            if not user.can("goals.view"):
                return None
            return self.db.query_one(
                "SELECT * FROM goals WHERE id = ?", (ref_id,))
        if kind == "tache":
            if not user.can("tasks.view"):
                return None
            return self.db.query_one(
                "SELECT * FROM tasks WHERE id = ? AND deleted_at IS NULL",
                (ref_id,))
        if kind == "personnel":
            if not user.can("personnel.view"):
                return None
            return self.db.query_one(
                "SELECT * FROM personnel WHERE id = ?", (ref_id,))
        if kind == "departement":
            if not user.can("departments.view"):
                return None
            return self.db.query_one(
                "SELECT * FROM departments WHERE id = ?", (ref_id,))
        return None

    # Table et permission de lecture par type d'objet : même règle
    # que _object_row, mais pour un lot d'identifiants en une requête.
    _OBJECT_TABLES = {
        "decision": ("decisions", "decisions.view",
                     "deleted_at IS NULL"),
        "document": ("documents", "archives.view",
                     "deleted_at IS NULL"),
        "objectif": ("goals", "goals.view", "1 = 1"),
        "tache": ("tasks", "tasks.view", "deleted_at IS NULL"),
        "personnel": ("personnel", "personnel.view", "1 = 1"),
        "departement": ("departments", "departments.view", "1 = 1"),
    }

    def _visible_object_ids(self, user, kind, ids):
        """Identifiants visibles parmi ``ids``, en une seule requête.

        Même filtrage que ``_object_row`` (permission + suppression
        douce + confidentiel) : un objet invisible est simplement
        absent du résultat, sans fuite d'existence."""
        spec = self._OBJECT_TABLES.get(kind)
        if spec is None or not ids:
            return []
        table, permission, clause = spec
        if not user.can(permission):
            return []
        params = list(ids)
        if kind == "document" and not user.can("archives.confidential"):
            clause += " AND category != ?"
            params.append(CONFIDENTIAL_CATEGORY)
        marks = ",".join("?" * len(ids))
        # L'ordre demandé est conservé pour un affichage stable.
        found = {row[0] for row in self.db.query(
            f"SELECT id FROM {table} WHERE id IN ({marks})"
            f" AND {clause}", tuple(params))}
        return [ref for ref in ids if ref in found]

    @staticmethod
    def _object_title(kind, row):
        """Titre affichable d'un objet selon son type (nom ou titre)."""
        if row is None:
            return ""
        return row["name"] if kind in ("personnel", "departement") \
            else row["title"]

    def fiche_states(self, user, kind, ref_ids):
        """État favori/commentaires pour brancher les boutons V6 sur
        les anciennes fiches : {id: {favorite, comments}} en deux
        requêtes (pas de N+1), objets invisibles simplement absents
        (aucune fuite : ni titre, ni existence)."""
        self._require(user, "favorites.use")
        if kind not in FAVORITE_KINDS or kind == "page":
            raise V60Error("Type d'objet inconnu.")
        ids = []
        for ref in ref_ids or ():
            value = _bounded_int(ref, 0, 0, 10 ** 9)
            if value and value not in ids:
                ids.append(value)
        states = {ref: {"favorite": False, "comments": 0}
                  for ref in self._visible_object_ids(
                      user, kind, ids[:500])}
        if not states:
            return states
        marks = ",".join("?" * len(states))
        for row in self.db.query(
                "SELECT ref_id FROM v60_favorites WHERE user_id = ?"
                f" AND kind = ? AND ref_id IN ({marks})",
                (user.id, kind, *(str(i) for i in states))):
            states[int(row[0])]["favorite"] = True
        if kind in COMMENT_KINDS:
            for row in self.db.query(
                    "SELECT ref_id, COUNT(*) FROM v60_comments"
                    " WHERE kind = ? AND deleted_at IS NULL"
                    f" AND ref_id IN ({marks}) GROUP BY ref_id",
                    (kind, *states)):
                states[row[0]]["comments"] = int(row[1])
        return states

    def object_detail(self, user, kind, ref_id):
        """Fiche V6.0 d'un objet : champs, favori, commentaires (si le
        type les accepte), historique fusionné."""
        self._require(user, "v60.view")
        if kind not in FAVORITE_KINDS or kind == "page":
            raise V60Error("Type d'objet inconnu.")
        row = self._object_row(user, kind, ref_id)
        if row is None:
            raise V60Error("Objet introuvable ou accès non autorisé.")
        detail = dict(row)
        detail.pop("content_hash", None)
        if kind == "personnel" and not user.can("personnel.manage"):
            # Les notes de fiche ne sont visibles que dans le
            # formulaire de gestion : la fiche V6 ne les élargit pas.
            detail.pop("notes", None)
        favorite = self.db.query_one(
            "SELECT * FROM v60_favorites WHERE user_id = ? AND kind = ?"
            " AND ref_id = ?", (user.id, kind, str(row["id"])))
        return {
            "kind": kind, "kind_label": KIND_LABELS[kind],
            "id": row["id"], "title": self._object_title(kind, row),
            "fields": detail,
            "favorite": dict(favorite) if favorite else None,
            "comments": (self.list_comments(user, kind, row["id"])
                         if kind in COMMENT_KINDS else []),
            "history": self.object_history(user, kind, row["id"]),
        }

    # ---------------------------------------------------------------- favoris
    def _validate_favorite_target(self, user, kind, ref_id):
        """Retourne (ref_id normalisé, titre, lien) ou lève V60Error."""
        if kind not in FAVORITE_KINDS:
            raise V60Error("Type de favori inconnu.")
        if kind == "page":
            path = _clean(ref_id, 200)
            entry = PINNABLE_PAGES.get(path)
            if entry is None:
                raise V60Error("Cette page ne peut pas être épinglée "
                               "(liste des pages internes connues).")
            label, permission = entry
            self._require(user, permission)
            return path, label, path
        row = self._object_row(user, kind, ref_id)
        if row is None:
            raise V60Error("Objet introuvable ou accès non autorisé : "
                           "impossible de l'ajouter à vos favoris.")
        return str(row["id"]), self._object_title(kind, row), \
            f"/v60/objets/{kind}/{row['id']}"

    def toggle_favorite(self, user, kind, ref_id, pinned=False, ip=""):
        """Ajoute/retire un favori ; ``pinned=True`` force l'épingle
        (ajout épinglé, ou épingle/désépingle si déjà favori)."""
        self._require(user, "favorites.use")
        ref, title, _link = self._validate_favorite_target(
            user, kind, ref_id)
        existing = self.db.query_one(
            "SELECT * FROM v60_favorites WHERE user_id = ? AND kind = ?"
            " AND ref_id = ?", (user.id, kind, ref))
        with self.db.transaction():
            if existing is None:
                total = self._count(
                    "SELECT COUNT(*) FROM v60_favorites"
                    " WHERE user_id = ?", (user.id,))
                if total >= MAX_FAVORITES_PER_USER:
                    raise V60Error(
                        f"Limite de {MAX_FAVORITES_PER_USER} favoris "
                        "atteinte : retirez-en avant d'en ajouter.")
                position = self._count(
                    "SELECT COALESCE(MAX(position), 0) + 1"
                    " FROM v60_favorites WHERE user_id = ?", (user.id,))
                self.db.execute(
                    "INSERT INTO v60_favorites(user_id, kind, ref_id,"
                    " pinned, position, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (user.id, kind, ref, 1 if pinned else 0, position,
                     iso(utcnow())))
                state = "epingle" if pinned else "ajoute"
            elif pinned:
                new_pinned = 0 if existing["pinned"] else 1
                self.db.execute(
                    "UPDATE v60_favorites SET pinned = ? WHERE id = ?",
                    (new_pinned, existing["id"]))
                state = "epingle" if new_pinned else "desepingle"
            else:
                self.db.execute(
                    "DELETE FROM v60_favorites WHERE id = ?",
                    (existing["id"],))
                state = "retire"
            self.db.audit(
                "v60.favori." + state, user.id, user.username,
                f"Favori {state} [{kind}#{ref}] « {title[:120]} ».", ip)
        return state

    def set_pinned(self, user, favorite_id, pinned, ip=""):
        """Épingle ou désépingle un favori du compte ; renvoie le nouvel état."""
        self._require(user, "favorites.use")
        row = self.db.query_one(
            "SELECT * FROM v60_favorites WHERE id = ? AND user_id = ?",
            (_bounded_int(favorite_id, 0, 0, 10 ** 9), user.id))
        if row is None:
            raise V60Error("Favori introuvable.")
        with self.db.transaction():
            self.db.execute(
                "UPDATE v60_favorites SET pinned = ? WHERE id = ?",
                (1 if pinned else 0, row["id"]))
            self.db.audit(
                "v60.favori." + ("epingle" if pinned else "desepingle"),
                user.id, user.username,
                f"Favori [{row['kind']}#{row['ref_id']}] "
                f"{'épinglé' if pinned else 'désépinglé'}.", ip)
        return bool(pinned)

    def move_favorite(self, user, favorite_id, direction, ip=""):
        """Monter/descendre dans l'ordre personnel (même groupe épinglé
        ou non), échange de positions transactionnel."""
        self._require(user, "favorites.use")
        if direction not in ("haut", "bas"):
            raise V60Error("Direction inconnue (haut ou bas).")
        row = self.db.query_one(
            "SELECT * FROM v60_favorites WHERE id = ? AND user_id = ?",
            (_bounded_int(favorite_id, 0, 0, 10 ** 9), user.id))
        if row is None:
            raise V60Error("Favori introuvable.")
        op = "<" if direction == "haut" else ">"
        order = "DESC" if direction == "haut" else "ASC"
        neighbor = self.db.query_one(
            "SELECT * FROM v60_favorites WHERE user_id = ?"
            f" AND pinned = ? AND (position {op} ?"
            f" OR (position = ? AND id {op} ?))"
            f" ORDER BY position {order}, id {order} LIMIT 1",
            (user.id, row["pinned"], row["position"], row["position"],
             row["id"]))
        if neighbor is None:
            return False
        with self.db.transaction():
            # Position temporaire négative : évite toute collision si un
            # index unique est ajouté un jour.
            self.db.execute(
                "UPDATE v60_favorites SET position = -1 WHERE id = ?",
                (row["id"],))
            self.db.execute(
                "UPDATE v60_favorites SET position = ? WHERE id = ?",
                (row["position"], neighbor["id"]))
            self.db.execute(
                "UPDATE v60_favorites SET position = ? WHERE id = ?",
                (neighbor["position"], row["id"]))
            self.db.audit(
                "v60.favori.deplace", user.id, user.username,
                f"Favori [{row['kind']}#{row['ref_id']}] déplacé "
                f"vers le {direction}.", ip)
        return True

    def list_favorites(self, user, kind="", q=""):
        """Favoris résolus en direct : titre et lien actuels, ou mention
        neutre si l'objet a disparu ou n'est plus accessible (le titre
        n'est jamais resservi depuis un instantané)."""
        self._require(user, "favorites.use")
        if kind and kind not in FAVORITE_KINDS:
            raise V60Error("Type de favori inconnu.")
        sql = ("SELECT * FROM v60_favorites WHERE user_id = ?")
        params = [user.id]
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        sql += " ORDER BY pinned DESC, position, id"
        items = []
        needle = _clean(q, 120).lower()
        for row in self.db.query(sql, tuple(params)):
            entry = {"id": row["id"], "kind": row["kind"],
                     "kind_label": KIND_LABELS[row["kind"]],
                     "ref_id": row["ref_id"],
                     "pinned": bool(row["pinned"]),
                     "created_at": row["created_at"],
                     "available": False, "title": "", "link": "",
                     "subtitle": ""}
            if row["kind"] == "page":
                page = PINNABLE_PAGES.get(row["ref_id"])
                if page and (user.can(page[1]) or page[1] in
                             PERMISSIONS_60.get(user.role, frozenset())):
                    entry.update(available=True, title=page[0],
                                 link=row["ref_id"],
                                 subtitle="Page interne")
            else:
                obj = self._object_row(user, row["kind"], row["ref_id"])
                if obj is not None:
                    entry.update(
                        available=True,
                        title=self._object_title(row["kind"], obj),
                        link=f"/v60/objets/{row['kind']}/{obj['id']}",
                        subtitle=_clean(
                            obj["status"] if "status" in obj.keys()
                            else "", 60))
            if not entry["available"]:
                entry["title"] = ("Élément introuvable ou accès retiré")
                entry["subtitle"] = ("Il a peut-être été supprimé ; "
                                     "vous pouvez retirer ce favori.")
            if needle and needle not in entry["title"].lower():
                continue
            items.append(entry)
        return items

    def pinnable_pages(self, user):
        """Pages internes épinglables par ce compte, avec leur état de favori."""
        self._require(user, "favorites.use")
        mine = {(r["kind"], r["ref_id"]) for r in self.db.query(
            "SELECT kind, ref_id FROM v60_favorites WHERE user_id = ?",
            (user.id,))}
        pages = []
        for path, (label, permission) in PINNABLE_PAGES.items():
            if user.can(permission) or permission in \
                    PERMISSIONS_60.get(user.role, frozenset()):
                pages.append({"path": path, "label": label,
                              "favorite": ("page", path) in mine})
        return pages

    # ------------------------------------------------------------- commentaires
    def list_comments(self, user, kind, ref_id):
        """Fil complet (racines puis réponses, ordre chronologique dans
        chaque niveau). Les commentaires supprimés restent en place,
        corps masqué, pour ne pas casser les réponses."""
        self._require(user, "comments.use")
        if kind not in COMMENT_KINDS:
            raise V60Error("Ce type d'élément n'accepte pas de "
                           "commentaires.")
        if self._object_row(user, kind, ref_id) is None:
            raise V60Error("Objet introuvable ou accès non autorisé.")
        rows = self.db.query(
            "SELECT * FROM v60_comments WHERE kind = ? AND ref_id = ?"
            " ORDER BY id", (kind, _bounded_int(ref_id, 0, 0, 10 ** 9)))
        by_parent = {}
        for row in rows:
            by_parent.setdefault(row["parent_id"], []).append(row)

        def build(parent_id, depth):
            """Aide locale : voir le contexte de la fonction englobante."""
            out = []
            for row in by_parent.get(parent_id, []):
                deleted = row["deleted_at"] is not None
                out.append({
                    "id": row["id"], "parent_id": row["parent_id"],
                    "depth": min(depth, 6),
                    "author_id": row["author_id"],
                    "author_name": row["author_name"],
                    "body": "" if deleted else row["body"],
                    "deleted": deleted,
                    "deleted_by": row["deleted_by"],
                    "created_at": row["created_at"],
                    "can_delete": (not deleted and
                                   (row["author_id"] == user.id or
                                    user.role == "EMPEREUR")),
                    "replies": build(row["id"], depth + 1),
                })
            return out

        return build(None, 0)

    def add_comment(self, user, kind, ref_id, body, parent_id=None,
                    ip=""):
        """Ajoute un commentaire ou une réponse sur un objet visible ;
        notification ciblée sans le corps."""
        self._require(user, "comments.use")
        if kind not in COMMENT_KINDS:
            raise V60Error("Ce type d'élément n'accepte pas de "
                           "commentaires.")
        row = self._object_row(user, kind, ref_id)
        if row is None:
            raise V60Error("Objet introuvable ou accès non autorisé.")
        body = str(body or "").strip()
        if not body:
            raise V60Error("Votre commentaire est vide : écrivez "
                           "quelque chose avant de l'envoyer.")
        if len(body) > MAX_COMMENT_BODY:
            raise V60Error(
                f"Commentaire trop long ({len(body)} caractères, "
                f"maximum {MAX_COMMENT_BODY}).")
        parent = None
        if parent_id:
            parent = self.db.query_one(
                "SELECT * FROM v60_comments WHERE id = ? AND kind = ?"
                " AND ref_id = ?",
                (_bounded_int(parent_id, 0, 0, 10 ** 9), kind, row["id"]))
            if parent is None:
                raise V60Error("Commentaire parent introuvable sur "
                               "cet objet.")
        title = self._object_title(kind, row)
        with self.db.transaction():
            comment_id = self.db.execute(
                "INSERT INTO v60_comments(kind, ref_id, parent_id,"
                " author_id, author_name, body, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (kind, row["id"], parent["id"] if parent else None,
                 user.id, user.display_name or user.username, body,
                 iso(utcnow())))
            self.db.audit(
                "v60.commentaire.cree", user.id, user.username,
                f"Commentaire #{comment_id} sur [{kind}#{row['id']}]"
                f" « {title[:120]} »"
                + (f" (réponse à #{parent['id']})" if parent else "")
                + ".", ip)
            self._notify_comment(user, kind, row, title, parent)
        return comment_id

    def _notify_comment(self, user, kind, row, title, parent):
        """Notification ciblée : auteur du commentaire parent, et
        l'EMPEREUR si ce n'est pas lui qui commente. Jamais le corps."""
        recipients = set()
        if parent is not None and parent["author_id"] != user.id:
            recipients.add(parent["author_id"])
        if user.role != "EMPEREUR":
            emperor = self.db.query_one(
                "SELECT id FROM users WHERE role = 'EMPEREUR'"
                " AND is_active = 1")
            if emperor and emperor["id"] != user.id:
                recipients.add(emperor["id"])
        now = iso(utcnow())
        for user_id in recipients:
            self.db.execute(
                "INSERT INTO notifications(user_id, kind, title, body,"
                " link, created_at) VALUES (?, 'commentaire', ?, ?, ?, ?)",
                (user_id,
                 f"Nouveau commentaire : {title[:140]}",
                 f"{user.display_name or user.username} a commenté "
                 f"{KIND_LABELS[kind].lower()} « {title[:140]} ».",
                 f"/v60/objets/{kind}/{row['id']}", now))

    def delete_comment(self, user, comment_id, ip=""):
        """Suppression douce, par l'auteur ou l'EMPEREUR uniquement."""
        self._require(user, "comments.use")
        row = self.db.query_one(
            "SELECT * FROM v60_comments WHERE id = ?",
            (_bounded_int(comment_id, 0, 0, 10 ** 9),))
        if row is None or row["deleted_at"] is not None:
            raise V60Error("Commentaire introuvable ou déjà supprimé.")
        if self._object_row(user, row["kind"], row["ref_id"]) is None:
            raise V60Error("Objet introuvable ou accès non autorisé.")
        if row["author_id"] != user.id and user.role != "EMPEREUR":
            raise V60Error("Vous ne pouvez supprimer que vos propres "
                           "commentaires ; l'EMPEREUR peut supprimer "
                           "les autres.")
        with self.db.transaction():
            self.db.execute(
                "UPDATE v60_comments SET deleted_at = ?, deleted_by = ?"
                " WHERE id = ?",
                (iso(utcnow()), user.username, row["id"]))
            self.db.audit(
                "v60.commentaire.supprime", user.id, user.username,
                f"Commentaire #{row['id']} supprimé sur "
                f"[{row['kind']}#{row['ref_id']}]"
                + (" (par l'EMPEREUR)" if row["author_id"] != user.id
                   else "") + ".", ip)
        return True

    def comment_count(self, user, kind, ref_id):
        """Nombre de commentaires visibles d'un objet accessible."""
        self._require(user, "comments.use")
        if self._object_row(user, kind, ref_id) is None:
            raise V60Error("Objet introuvable ou accès non autorisé.")
        return self._count(
            "SELECT COUNT(*) FROM v60_comments WHERE kind = ?"
            " AND ref_id = ? AND deleted_at IS NULL",
            (kind, _bounded_int(ref_id, 0, 0, 10 ** 9)))

    # ------------------------------------------------------ historique d'objet
    # Préfixes d'événements d'audit historiques par type d'objet.
    _AUDIT_PREFIXES = {
        "decision": ("decision.", "v60.commentaire.", "v60.favori.",
                     "corbeille."),
        "document": ("archive.", "v60.commentaire.", "v60.favori.",
                     "corbeille."),
        "objectif": ("objectif.", "v60.commentaire.", "v60.favori."),
        "tache": ("tache.", "v60.commentaire.", "v60.favori.",
                  "corbeille."),
        "personnel": ("personnel.", "v60.commentaire.", "v60.favori."),
        "departement": ("departement.", "v60.commentaire.",
                        "v60.favori."),
    }

    def object_history(self, user, kind, ref_id, limit=100):
        """Historique fusionné : création/modification de l'objet,
        audit rattaché (marqueur exact V6.0 ou titre cité pour
        l'historique), commentaires. Tri chronologique croissant."""
        self._require(user, "v60.view")
        row = self._object_row(user, kind, ref_id)
        if row is None:
            raise V60Error("Objet introuvable ou accès non autorisé.")
        title = self._object_title(kind, row)
        limit = _bounded_int(limit, 100, 1, 500)
        entries = []
        keys = row.keys()
        if "created_at" in keys and row["created_at"]:
            entries.append({
                "at": row["created_at"], "source": "objet",
                "actor": row["created_by"] if "created_by" in keys
                else "",
                "label": f"{KIND_LABELS[kind]} créé(e).",
                "detail": ""})
        if "updated_at" in keys and row["updated_at"] and \
                row["updated_at"] != row["created_at"]:
            entries.append({
                "at": row["updated_at"], "source": "objet",
                "actor": row["updated_by"] if "updated_by" in keys
                else "",
                "label": "Dernière modification enregistrée.",
                "detail": ""})
        marker = f"[{kind}#{row['id']}]"
        prefixes = self._AUDIT_PREFIXES.get(kind, ())
        clauses, params = ["details LIKE ? ESCAPE '\\'"], [_like(marker)]
        if title and prefixes:
            prefix_clause = " OR ".join(
                "event LIKE ? ESCAPE '\\'" for _ in prefixes)
            clauses.append(
                f"(({prefix_clause}) AND details LIKE ? ESCAPE '\\')")
            params.extend(p + "%" for p in prefixes)
            params.append(_like(f"« {title} »"))
        audit_rows = self.db.query(
            "SELECT * FROM audit_log WHERE " + " OR ".join(clauses) +
            " ORDER BY id DESC LIMIT ?", (*params, limit))
        for audit in audit_rows:
            entries.append({
                "at": audit["created_at"], "source": "audit",
                "actor": audit["actor_username"],
                "label": audit["event"], "detail": audit["details"]})
        if kind in COMMENT_KINDS:
            for comment in self.db.query(
                    "SELECT * FROM v60_comments WHERE kind = ?"
                    " AND ref_id = ? ORDER BY id",
                    (kind, row["id"])):
                entries.append({
                    "at": comment["created_at"], "source": "commentaire",
                    "actor": comment["author_name"],
                    "label": ("Commentaire supprimé."
                              if comment["deleted_at"] else
                              "Commentaire"
                              + (" (réponse)" if comment["parent_id"]
                                 else "") + "."),
                    "detail": "" if comment["deleted_at"]
                    else comment["body"][:280]})
        order = {"objet": 0, "audit": 1, "commentaire": 2}
        entries.sort(key=lambda e: (e["at"] or "",
                                    order.get(e["source"], 3)))
        return entries[-limit:]

    # ------------------------------------------- listes triables / filtrables
    @staticmethod
    def _list_params(module, params):
        """Normalise (q, statut, tri, sens, page) contre les listes
        blanches du module. Toute valeur inconnue retombe sur le
        défaut : jamais d'erreur 500, jamais de SQL libre."""
        spec = LIST_MODULES[module]
        params = params or {}
        q = _clean(params.get("q", ""), 120)
        statut = _clean(params.get("statut", ""), 60)
        if statut not in spec["statuses"]:
            statut = ""
        sort_keys = {key for key, _label in spec["columns"]}
        tri = _clean(params.get("tri", ""), 40)
        if tri not in sort_keys:
            tri = spec["columns"][0][0]
        sens = "asc" if _clean(params.get("sens", ""), 4) == "asc" \
            else "desc" if _clean(params.get("sens", ""), 4) == "desc" \
            else "asc"
        page, per_page = _page_params(params.get("page", 1),
                                      params.get("par_page",
                                                 PAGE_SIZE_DEFAULT))
        return {"q": q, "statut": statut, "tri": tri, "sens": sens,
                "page": page, "par_page": per_page}

    def list_module(self, user, module, params=None):
        """Liste serveur triée/filtrée/paginée d'un module V6.0."""
        if module not in LIST_MODULES:
            raise V60Error("Liste inconnue.")
        spec = LIST_MODULES[module]
        self._require(user, spec["permission"])
        clean = self._list_params(module, params)
        where = [spec["extra_where"]]
        args = []
        if spec.get("confidential") and \
                not user.can("archives.confidential"):
            where.append("category != ?")
            args.append(CONFIDENTIAL_CATEGORY)
        if clean["statut"]:
            where.append(f"{spec['status_col']} = ?")
            args.append(clean["statut"])
        if clean["q"]:
            likes = " OR ".join(
                f"{col} LIKE ? ESCAPE '\\'" for col in spec["search_cols"])
            where.append(f"({likes})")
            args.extend([_like(clean["q"])] * len(spec["search_cols"]))
        direction = "ASC" if clean["sens"] == "asc" else "DESC"
        # tri/sens viennent des listes blanches ci-dessus.
        sql = (f"SELECT * FROM {spec['table']} WHERE "
               + " AND ".join(where)
               + f" ORDER BY {clean['tri']} COLLATE NOCASE {direction},"
                 f" id {direction}")
        total = self._count(
            f"SELECT COUNT(*) FROM ({sql})", tuple(args))
        paging = _paginate(total, clean["page"], clean["par_page"])
        rows = self.db.query(
            sql + " LIMIT ? OFFSET ?",
            (*args, paging["per_page"], paging["offset"]))
        favorites = {(r["kind"], r["ref_id"]) for r in self.db.query(
            "SELECT kind, ref_id FROM v60_favorites WHERE user_id = ?",
            (user.id,))}
        kind_by_module = {"decisions": "decision",
                          "documents": "document",
                          "taches": "tache", "objectifs": "objectif",
                          "personnel": "personnel"}
        items = []
        for row in rows:
            item = dict(row)
            item.pop("content", None)
            item.pop("body", None)
            item.pop("notes", None)
            item.pop("description", None)
            item.pop("content_hash", None)
            kind = kind_by_module.get(module)
            item["link"] = spec["link"].format(id=row["id"]) \
                if spec["link"] else ""
            item["favorite_kind"] = kind or ""
            item["is_favorite"] = bool(
                kind and (kind, str(row["id"])) in favorites)
            items.append(item)
        return {"module": module, "label": spec["label"],
                "columns": spec["columns"], "statuses": spec["statuses"],
                "params": clean, "items": items, **paging}

    # --------------------------------------------------------- vues enregistrées
    def save_view(self, user, module, name, params, ip=""):
        """Enregistre (ou remplace) un filtre nommé pour ce module.
        Seuls q/statut/tri/sens sont conservés, normalisés."""
        self._require(user, "savedviews.use")
        if module not in LIST_MODULES:
            raise V60Error("Liste inconnue.")
        self._require(user, LIST_MODULES[module]["permission"])
        name = _clean(name, MAX_VIEW_NAME)
        if not name:
            raise V60Error("Donnez un nom à cette vue, s'il vous plaît.")
        clean = self._list_params(module, params)
        stored = {key: clean[key] for key in ("q", "statut", "tri",
                                              "sens")}
        existing = self.db.query_one(
            "SELECT id FROM v60_saved_views WHERE user_id = ?"
            " AND module = ? AND name = ? COLLATE NOCASE",
            (user.id, module, name))
        now = iso(utcnow())
        with self.db.transaction():
            if existing is None:
                total = self._count(
                    "SELECT COUNT(*) FROM v60_saved_views"
                    " WHERE user_id = ?", (user.id,))
                if total >= MAX_SAVED_VIEWS_PER_USER:
                    raise V60Error(
                        f"Limite de {MAX_SAVED_VIEWS_PER_USER} vues "
                        "enregistrées atteinte.")
                view_id = self.db.execute(
                    "INSERT INTO v60_saved_views(user_id, module, name,"
                    " params_json, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (user.id, module, name,
                     json.dumps(stored, ensure_ascii=False), now, now))
            else:
                view_id = existing["id"]
                self.db.execute(
                    "UPDATE v60_saved_views SET name = ?,"
                    " params_json = ?, updated_at = ? WHERE id = ?",
                    (name, json.dumps(stored, ensure_ascii=False), now,
                     view_id))
            self.db.audit(
                "v60.vue.enregistree", user.id, user.username,
                f"Vue « {name} » enregistrée pour la liste "
                f"{LIST_MODULES[module]['label']}.", ip)
        return view_id

    def list_saved_views(self, user, module=""):
        """Vues enregistrées du compte ; celles d'un module disparu sont
        ignorées."""
        self._require(user, "savedviews.use")
        sql = "SELECT * FROM v60_saved_views WHERE user_id = ?"
        params = [user.id]
        if module:
            if module not in LIST_MODULES:
                raise V60Error("Liste inconnue.")
            sql += " AND module = ?"
            params.append(module)
        sql += " ORDER BY module, name COLLATE NOCASE"
        views = []
        for row in self.db.query(sql, tuple(params)):
            if row["module"] not in LIST_MODULES:
                continue  # vue d'un module disparu : ignorée
            try:
                stored = json.loads(row["params_json"] or "{}")
            except ValueError:
                stored = {}
            if not isinstance(stored, dict):
                stored = {}
            clean = self._list_params(row["module"], stored)
            views.append({
                "id": row["id"], "module": row["module"],
                "module_label": LIST_MODULES[row["module"]]["label"],
                "name": row["name"],
                "params": {k: clean[k] for k in
                           ("q", "statut", "tri", "sens")},
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            })
        return views

    def get_saved_view(self, user, view_id):
        """Relit une vue enregistrée du compte, paramètres renormalisés."""
        self._require(user, "savedviews.use")
        row = self.db.query_one(
            "SELECT * FROM v60_saved_views WHERE id = ? AND user_id = ?",
            (_bounded_int(view_id, 0, 0, 10 ** 9), user.id))
        if row is None:
            raise V60Error("Vue enregistrée introuvable.")
        return next(v for v in self.list_saved_views(user, row["module"])
                    if v["id"] == row["id"])

    def delete_saved_view(self, user, view_id, ip=""):
        """Supprime une vue enregistrée du compte ; journalisé."""
        self._require(user, "savedviews.use")
        row = self.db.query_one(
            "SELECT * FROM v60_saved_views WHERE id = ? AND user_id = ?",
            (_bounded_int(view_id, 0, 0, 10 ** 9), user.id))
        if row is None:
            raise V60Error("Vue enregistrée introuvable.")
        with self.db.transaction():
            self.db.execute(
                "DELETE FROM v60_saved_views WHERE id = ?", (row["id"],))
            self.db.audit(
                "v60.vue.supprimee", user.id, user.username,
                f"Vue « {row['name']} » supprimée (liste "
                f"{LIST_MODULES[row['module']]['label']}).", ip)
        return True

    # ------------------------------------------------------------------- import
    def import_targets(self, user):
        """Cibles d'import ouvertes à ce rôle (permission d'écriture)."""
        self._require(user, "v60.view")
        return [{"key": key, "label": spec["label"],
                 "fields": [(f[0], f[1], f[2]) for f in spec["fields"]]}
                for key, spec in IMPORT_TARGETS.items()
                if user.can(spec["permission"])]

    @staticmethod
    def _parse_import_payload(fmt, payload):
        """(colonnes, lignes dict) bornés. Erreurs françaises claires."""
        payload = str(payload or "")
        if len(payload) > MAX_IMPORT_CHARS:
            raise V60Error(
                f"Fichier trop volumineux ({len(payload)} caractères, "
                f"maximum {MAX_IMPORT_CHARS}).")
        if not payload.strip():
            raise V60Error("Aucune donnée reçue : collez ou déposez "
                           "votre fichier CSV/JSON.")
        if fmt == "json":
            try:
                data = json.loads(payload)
            except ValueError as exc:
                raise V60Error(f"JSON illisible : {exc}.") from exc
            if isinstance(data, dict):
                for key in ("rows", "lignes", "items", "data"):
                    if isinstance(data.get(key), list):
                        data = data[key]
                        break
                else:
                    data = [data]
            if not isinstance(data, list) or not data:
                raise V60Error("Le JSON doit contenir une liste "
                               "d'objets non vide.")
            rows = []
            columns = []
            for entry in data[:MAX_IMPORT_ROWS + 1]:
                if not isinstance(entry, dict):
                    raise V60Error("Chaque élément JSON doit être un "
                                   "objet {colonne: valeur}.")
                row = {}
                for key, value in list(entry.items())[:MAX_IMPORT_COLUMNS]:
                    name = _clean(key, 80)
                    if not name:
                        continue
                    if name not in columns:
                        columns.append(name)
                    row[name] = "" if value is None else \
                        str(value)[:MAX_CELL_CHARS]
                rows.append(row)
        elif fmt == "csv":
            text = payload.lstrip("\ufeff")
            first = text.splitlines()[0] if text.splitlines() else ""
            delimiter = ";" if first.count(";") >= first.count(",") \
                and ";" in first else ","
            try:
                reader = csv.DictReader(io.StringIO(text),
                                        delimiter=delimiter)
                raw_columns = reader.fieldnames or []
                columns = [_clean(c, 80) for c in
                           raw_columns[:MAX_IMPORT_COLUMNS]]
                if not any(columns):
                    raise V60Error("Le CSV n'a pas de ligne d'en-tête "
                                   "lisible.")
                rows = []
                for raw in reader:
                    if raw is None:
                        continue
                    row = {}
                    for raw_name, name in zip(raw_columns, columns):
                        if name:
                            row[name] = str(raw.get(raw_name) or "") \
                                [:MAX_CELL_CHARS]
                    if any(v.strip() for v in row.values()):
                        rows.append(row)
                    if len(rows) > MAX_IMPORT_ROWS:
                        break
            except csv.Error as exc:
                raise V60Error(f"CSV illisible : {exc}.") from exc
            if not rows:
                raise V60Error("Le CSV ne contient aucune ligne de "
                               "données sous l'en-tête.")
        else:
            raise V60Error("Format inconnu : choisissez CSV ou JSON.")
        if len(rows) > MAX_IMPORT_ROWS:
            raise V60Error(
                f"Trop de lignes ({len(rows)}), maximum "
                f"{MAX_IMPORT_ROWS} par import : divisez le fichier.")
        if len(columns) > MAX_IMPORT_COLUMNS:
            raise V60Error("Trop de colonnes, maximum "
                           f"{MAX_IMPORT_COLUMNS}.")
        return columns, rows

    @staticmethod
    def _suggest_mapping(target, columns):
        """Correspondance proposée par alias normalisés (sans accents)."""
        by_norm = {}
        for column in columns:
            by_norm.setdefault(_norm_key(column), column)
        mapping = {}
        used = set()
        for field, _label, _required, aliases in \
                IMPORT_TARGETS[target]["fields"]:
            for alias in aliases:
                column = by_norm.get(_norm_key(alias))
                if column and column not in used:
                    mapping[field] = column
                    used.add(column)
                    break
            else:
                mapping[field] = ""
        return mapping

    def _clean_mapping(self, target, columns, mapping):
        """Correspondance de colonnes validée, dans l'ordre déclaré des champs."""
        clean = {}
        seen = {}
        # Ordre déclaré des champs : messages d'erreur stables.
        for field in (f[0] for f in IMPORT_TARGETS[target]["fields"]):
            column = _clean((mapping or {}).get(field, ""), 80)
            if column and column not in columns:
                raise V60Error(
                    f"La colonne « {column} » n'existe pas dans le "
                    "fichier déposé.")
            if column and column in seen:
                raise V60Error(
                    f"La colonne « {column} » est affectée à deux "
                    "champs : choisissez une colonne par champ.")
            if column:
                seen[column] = field
            clean[field] = column
        return clean

    def start_import(self, user, target, fmt, payload, ip=""):
        """Étape 1 : analyse + aperçu. Aucune écriture dans les
        registres cibles ; seule la session d'aperçu est stockée."""
        self._require(user, "v60.view")
        if target not in IMPORT_TARGETS:
            raise V60Error("Cible d'import inconnue.")
        self._require(user, IMPORT_TARGETS[target]["permission"])
        columns, rows = self._parse_import_payload(fmt, payload)
        mapping = self._suggest_mapping(target, columns)
        cutoff = iso(utcnow() - timedelta(
            hours=IMPORT_SESSION_TTL_HOURS))
        with self.db.transaction():
            self.db.execute(
                "DELETE FROM v60_import_sessions WHERE created_at < ?"
                " AND status = 'apercu'", (cutoff,))
            session_id = self.db.execute(
                "INSERT INTO v60_import_sessions(user_id, target,"
                " format, columns_json, mapping_json, rows_json,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user.id, target, fmt,
                 json.dumps(columns, ensure_ascii=False),
                 json.dumps(mapping, ensure_ascii=False),
                 json.dumps(rows, ensure_ascii=False), iso(utcnow())))
            self.db.audit(
                "v60.import.apercu", user.id, user.username,
                f"Aperçu d'import {fmt.upper()} vers "
                f"{IMPORT_TARGETS[target]['label']} : {len(rows)} "
                "ligne(s), aucune écriture avant confirmation.", ip)
        return self.import_preview(user, session_id)

    def _import_session(self, user, session_id):
        """Session d'import du compte, ou V60Error si introuvable/expirée."""
        row = self.db.query_one(
            "SELECT * FROM v60_import_sessions WHERE id = ?"
            " AND user_id = ?",
            (_bounded_int(session_id, 0, 0, 10 ** 9), user.id))
        if row is None:
            raise V60Error("Session d'import introuvable ou expirée : "
                           "redéposez votre fichier.")
        return row

    def import_preview(self, user, session_id, mapping=None):
        """Aperçu validé ligne par ligne (recalculé à chaque affichage,
        correspondance éventuellement mise à jour)."""
        self._require(user, "v60.view")
        row = self._import_session(user, session_id)
        self._require(user, IMPORT_TARGETS[row["target"]]["permission"])
        columns = json.loads(row["columns_json"] or "[]")
        rows = json.loads(row["rows_json"] or "[]")
        if mapping is not None:
            if row["status"] != "apercu":
                raise V60Error("Cet import est déjà confirmé ou annulé.")
            clean = self._clean_mapping(row["target"], columns, mapping)
            self.db.execute(
                "UPDATE v60_import_sessions SET mapping_json = ?"
                " WHERE id = ?",
                (json.dumps(clean, ensure_ascii=False), row["id"]))
            row = self._import_session(user, session_id)
        mapping = json.loads(row["mapping_json"] or "{}")
        report = self._validate_import_rows(user, row["target"], rows,
                                            mapping)
        return {
            "id": row["id"], "target": row["target"],
            "target_label": IMPORT_TARGETS[row["target"]]["label"],
            "format": row["format"], "status": row["status"],
            "columns": columns, "mapping": mapping,
            "fields": [(f[0], f[1], f[2])
                       for f in IMPORT_TARGETS[row["target"]]["fields"]],
            "rows": rows, "report": report,
            "created_at": row["created_at"],
            "result": json.loads(row["result_json"] or "null"),
        }

    def _validate_import_rows(self, user, target, rows, mapping):
        """Rapport ligne par ligne : erreurs bloquantes, avertissements
        (doublons), valeurs normalisées prêtes à insérer."""
        seen_keys = {}
        existing = self._existing_import_keys(target)
        lines = []
        valid = 0
        for index, raw in enumerate(rows, start=1):
            values = {}
            for field, _label, _req, _aliases in \
                    IMPORT_TARGETS[target]["fields"]:
                column = mapping.get(field, "")
                values[field] = _clean(raw.get(column, ""),
                                       MAX_CELL_CHARS) if column else ""
            errors, warnings, normalized = self._validate_import_line(
                user, target, values)
            key = normalized.get("_key", "")
            if key:
                if key in seen_keys:
                    warnings.append(
                        "Doublon dans le fichier (déjà ligne "
                        f"{seen_keys[key]}).")
                else:
                    seen_keys[key] = index
                if key in existing:
                    warnings.append("Un élément du même nom existe déjà "
                                    "dans le registre.")
            normalized.pop("_key", None)
            ok = not errors
            valid += 1 if ok else 0
            lines.append({"line": index, "ok": ok, "errors": errors,
                          "warnings": warnings, "values": values,
                          "normalized": normalized})
        return {"total": len(rows), "valid": valid,
                "invalid": len(rows) - valid,
                "warnings": sum(len(l["warnings"]) for l in lines),
                "lines": lines}

    def _existing_import_keys(self, target):
        # Clé de doublon : titre seul, sauf documents (titre+catégorie)
        # et objectifs (titre+projet) où l'homonyme d'un autre
        # classement n'est pas un doublon.
        """Clés des éléments déjà au registre, pour signaler les doublons à
        l'aperçu."""
        queries = {
            "decisions": "SELECT title, '' FROM decisions"
                         " WHERE deleted_at IS NULL",
            "documents": "SELECT title, category FROM documents"
                         " WHERE deleted_at IS NULL",
            "objectifs": "SELECT title, project FROM goals",
            "taches": "SELECT title, '' FROM tasks"
                      " WHERE deleted_at IS NULL",
            "personnel": "SELECT name, '' FROM personnel",
            "equipements": "SELECT name, '' FROM equipment",
        }
        if target == "equipements":
            # Code prioritaire s'il existe (même règle que la ligne).
            queries[target] = ("SELECT CASE WHEN code != '' THEN code"
                               " ELSE name END, '' FROM equipment")
        try:
            return {_norm_key(r[0]) + ("|" + _norm_key(r[1])
                                       if r[1] else "")
                    for r in self.db.query(queries[target])}
        except sqlite3.Error:
            return set()

    def _validate_import_line(self, user, target, v):
        """Valide et normalise une ligne d'import selon la cible ; erreurs et
        avertissements en français."""
        errors, warnings, out = [], [], {}
        today = datetime.now(timezone.utc).date().isoformat()
        if target == "decisions":
            if not v["titre"]:
                errors.append("Titre manquant.")
            out["titre"] = v["titre"][:200]
            if v["date"]:
                parsed = _valid_date(v["date"])
                if not parsed:
                    errors.append(f"Date invalide « {v['date']} » "
                                  "(AAAA-MM-JJ attendu).")
                out["date"] = parsed or today
            else:
                out["date"] = today
                warnings.append("Date absente : aujourd'hui sera "
                                "utilisé.")
            statut = v["statut"].upper() or "PROPOSÉ"
            if statut not in STATUSES:
                errors.append(f"Statut inconnu « {v['statut']} » "
                              f"({', '.join(STATUSES)}).")
            out["statut"] = statut if statut in STATUSES else "PROPOSÉ"
            out["corps"] = v["corps"][:20000]
            out["auteur"] = (v["auteur"] or user.username)[:120]
            out["_key"] = _norm_key(out["titre"])
        elif target == "documents":
            if not v["titre"]:
                errors.append("Titre manquant.")
            out["titre"] = v["titre"][:200]
            categorie = v["categorie"]
            if not categorie:
                categorie = ARCHIVE_CATEGORIES[-1]
                warnings.append(
                    "Catégorie absente : classé en "
                    f"« {categorie} » à valider.")
            else:
                match = next(
                    (c for c in ARCHIVE_CATEGORIES
                     if _norm_key(c) == _norm_key(categorie)), None)
                if match is None and categorie.strip().isascii() \
                        and categorie.strip().isdigit():
                    numero = int(categorie.strip())
                    if 1 <= numero <= len(ARCHIVE_CATEGORIES):
                        match = ARCHIVE_CATEGORIES[numero - 1]
                if match is None:
                    errors.append(
                        f"Catégorie inconnue « {v['categorie']} » "
                        "(nom exact des 12 catégories, ou n° 01-12).")
                    match = ARCHIVE_CATEGORIES[-1]
                categorie = match
            if categorie == CONFIDENTIAL_CATEGORY and \
                    not user.can("archives.confidential"):
                # Jamais de reclassement silencieux : ligne refusée.
                errors.append(
                    "Catégorie 11 confidentielle : votre rôle ne "
                    "peut pas y importer de document.")
            out["categorie"] = categorie
            statut = v["statut"].upper() or "PROPOSÉ"
            if statut not in STATUSES:
                errors.append(f"Statut inconnu « {v['statut']} » "
                              f"({', '.join(STATUSES)}).")
            out["statut"] = statut if statut in STATUSES else "PROPOSÉ"
            out["contenu"] = v["contenu"][:100000]
            if not out["contenu"]:
                warnings.append("Contenu vide : document créé sans "
                                "texte.")
            out["_key"] = (_norm_key(out["titre"]) + "|"
                           + _norm_key(out["categorie"]))
        elif target == "objectifs":
            if not v["titre"]:
                errors.append("Titre manquant.")
            out["titre"] = v["titre"][:200]
            projet = v["projet"] or "Autre"
            match = next((pr for pr in GOAL_PROJECTS
                          if _norm_key(pr) == _norm_key(projet)), None)
            if match is None:
                errors.append(
                    f"Projet inconnu « {v['projet']} » "
                    f"({', '.join(GOAL_PROJECTS)}).")
                match = "Autre"
            out["projet"] = match
            statut = v["statut"].upper() or "EN COURS"
            match_s = next((st for st in GOAL_STATUSES
                            if _norm_key(st) == _norm_key(statut)), None)
            if match_s is None:
                errors.append(f"Statut inconnu « {v['statut']} » "
                              f"({', '.join(GOAL_STATUSES)}).")
                match_s = "EN COURS"
            out["statut"] = match_s
            progression = 0
            if v["progression"]:
                brut = v["progression"].strip().rstrip("%").strip()
                try:
                    progression = int(float(brut.replace(",", ".")))
                    if not 0 <= progression <= 100:
                        raise ValueError
                except (ValueError, OverflowError):
                    errors.append(
                        f"Progression invalide « {v['progression']} » "
                        "(nombre de 0 à 100).")
                    progression = 0
            out["progression"] = progression
            if match_s == "TERMINÉ" and progression < 100:
                warnings.append(
                    "Statut TERMINÉ avec progression < 100 % : "
                    "conservé tel quel, à harmoniser.")
            if v["echeance"]:
                parsed = _valid_date(v["echeance"])
                if not parsed:
                    errors.append("Échéance invalide "
                                  f"« {v['echeance']} » (AAAA-MM-JJ).")
                out["echeance"] = parsed or ""
            else:
                out["echeance"] = ""
            out["description"] = v["description"][:2000]
            out["_key"] = (_norm_key(out["titre"]) + "|"
                           + _norm_key(out["projet"]))
        elif target == "taches":
            if not v["titre"]:
                errors.append("Titre manquant.")
            out["titre"] = v["titre"][:200]
            out["categorie"] = (v["categorie"] or "Empire")[:80]
            if v["echeance"]:
                parsed = _valid_date(v["echeance"])
                if not parsed:
                    errors.append("Échéance invalide "
                                  f"« {v['echeance']} » (AAAA-MM-JJ).")
                out["echeance"] = parsed or ""
            else:
                out["echeance"] = ""
            priorite = v["priorite"].capitalize() or "Normale"
            if priorite not in TASK_PRIORITIES:
                errors.append(f"Priorité inconnue « {v['priorite']} » "
                              f"({', '.join(TASK_PRIORITIES)}).")
                priorite = "Normale"
            out["priorite"] = priorite
            statut = v["statut"] or "À faire"
            match = next((s for s in TASK_STATUSES
                          if _norm_key(s) == _norm_key(statut)), None)
            if match is None:
                errors.append(f"Statut inconnu « {v['statut']} » "
                              f"({', '.join(TASK_STATUSES)}).")
                match = "À faire"
            out["statut"] = match
            out["notes"] = v["notes"][:5000]
            out["_key"] = _norm_key(out["titre"])
        elif target == "personnel":
            if not v["nom"]:
                errors.append("Nom manquant.")
            out["nom"] = v["nom"][:160]
            out["fonction"] = v["fonction"][:160]
            grade = v["grade"] or "Agent impérial"
            match = next((r for r in RANKS
                          if _norm_key(r) == _norm_key(grade)), None)
            if match is None:
                errors.append(f"Grade inconnu « {v['grade']} » "
                              f"({', '.join(RANKS)}).")
                match = "Agent impérial"
            out["grade"] = match
            statut = v["statut"] or "Actif"
            match_s = next((s for s in PERSONNEL_STATUSES
                            if _norm_key(s) == _norm_key(statut)), None)
            if match_s is None:
                errors.append(f"Statut inconnu « {v['statut']} » "
                              f"({', '.join(PERSONNEL_STATUSES)}).")
                match_s = "Actif"
            out["statut"] = match_s
            out["departement_id"] = None
            out["departement"] = v["departement"][:160]
            if v["departement"]:
                dept = self.db.query_one(
                    "SELECT id FROM departments WHERE name = ?"
                    " COLLATE NOCASE", (v["departement"],))
                if dept is None:
                    errors.append(
                        f"Département introuvable « {v['departement']} »"
                        " (nom exact attendu, ou laissez vide).")
                else:
                    out["departement_id"] = dept["id"]
            out["notes"] = v["notes"][:5000]
            out["_key"] = _norm_key(out["nom"])
        elif target == "equipements":
            if not v["nom"]:
                errors.append("Nom manquant.")
            out["nom"] = v["nom"][:200]
            out["code"] = v["code"][:80]
            out["emplacement"] = v["emplacement"][:160]
            criticite = v["criticite"].capitalize() or "Normale"
            if criticite not in CRITICALITIES:
                errors.append(f"Criticité inconnue « {v['criticite']} »"
                              f" ({', '.join(CRITICALITIES)}).")
                criticite = "Normale"
            out["criticite"] = criticite
            statut = v["statut"] or "À vérifier"
            match = next((s for s in EQUIPMENT_STATUSES
                          if _norm_key(s) == _norm_key(statut)), None)
            if match is None:
                errors.append(f"Statut inconnu « {v['statut']} » "
                              f"({', '.join(EQUIPMENT_STATUSES)}).")
                match = "À vérifier"
            out["statut"] = match
            interval = 0
            if v["intervalle_jours"]:
                try:
                    interval = int(float(
                        v["intervalle_jours"].replace(",", ".")))
                    if not 0 <= interval <= 3650:
                        raise ValueError
                except (ValueError, OverflowError):
                    errors.append(
                        "Intervalle invalide "
                        f"« {v['intervalle_jours']} » (jours, 0 à 3650).")
                    interval = 0
            out["intervalle_jours"] = interval
            if v["prochain_entretien"]:
                parsed = _valid_date(v["prochain_entretien"])
                if not parsed:
                    errors.append(
                        "Prochain entretien invalide "
                        f"« {v['prochain_entretien']} » (AAAA-MM-JJ).")
                out["prochain_entretien"] = parsed or ""
            else:
                out["prochain_entretien"] = ""
            out["notes"] = v["notes"][:5000]
            out["_key"] = _norm_key(out["code"] or out["nom"])
        return errors, warnings, out

    def confirm_import(self, user, session_id, mode="valides", ip=""):
        """Étape finale : insertion transactionnelle des lignes valides
        (mode « valides ») ou refus si une ligne est invalide (mode
        « tout »). Revalidation complète au moment de confirmer."""
        self._require(user, "v60.view")
        if mode not in ("valides", "tout"):
            raise V60Error("Mode d'import inconnu.")
        row = self._import_session(user, session_id)
        self._require(user, IMPORT_TARGETS[row["target"]]["permission"])
        if row["status"] != "apercu":
            raise V60Error("Cet import est déjà confirmé ou annulé : "
                           "rien n'a été réimporté.")
        rows = json.loads(row["rows_json"] or "[]")
        mapping = json.loads(row["mapping_json"] or "{}")
        report = self._validate_import_rows(user, row["target"], rows,
                                            mapping)
        if report["valid"] == 0:
            raise V60Error("Aucune ligne valide à importer : corrigez "
                           "la correspondance ou le fichier.")
        if mode == "tout" and report["invalid"]:
            raise V60Error(
                f"Mode tout-ou-rien : {report['invalid']} ligne(s) "
                "invalide(s), rien n'a été importé.")
        now = iso(utcnow())
        inserted = []
        with self.db.transaction():
            # Garde anti-double-confirmation dans la transaction.
            fresh = self.db.query_one(
                "SELECT status FROM v60_import_sessions WHERE id = ?",
                (row["id"],))
            if fresh is None or fresh["status"] != "apercu":
                raise V60Error("Cet import vient d'être traité : "
                               "rien n'a été réimporté.")
            for line in report["lines"]:
                if not line["ok"]:
                    continue
                inserted.append(self._insert_import_line(
                    user, row["target"], line["normalized"], now))
            result = {"imported": len(inserted),
                      "ignored": report["invalid"],
                      "warnings": report["warnings"],
                      "ids": inserted}
            self.db.execute(
                "UPDATE v60_import_sessions SET status = 'confirme',"
                " confirmed_at = ?, result_json = ? WHERE id = ?",
                (now, json.dumps(result), row["id"]))
            self.db.audit(
                "v60.import.confirme", user.id, user.username,
                f"Import {row['format'].upper()} confirmé vers "
                f"{IMPORT_TARGETS[row['target']]['label']} : "
                f"{len(inserted)} ligne(s) importée(s), "
                f"{report['invalid']} ignorée(s).", ip)
        return result

    def _insert_import_line(self, user, target, v, now):
        """Insère une ligne d'import déjà validée dans son registre ; renvoie
        son identifiant."""
        if target == "decisions":
            return self.db.execute(
                "INSERT INTO decisions(title, decision_date, body,"
                " status, author, created_at, created_by, updated_at,"
                " updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (v["titre"], v["date"], v["corps"], v["statut"],
                 v["auteur"], now, user.username, now, user.username))
        if target == "documents":
            return self.db.execute(
                "INSERT INTO documents(title, category, status,"
                " content, created_at, created_by, updated_at,"
                " updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (v["titre"], v["categorie"], v["statut"], v["contenu"],
                 now, user.username, now, user.username))
        if target == "objectifs":
            return self.db.execute(
                "INSERT INTO goals(title, description, project, status,"
                " progress, target_date, created_at, created_by,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (v["titre"], v["description"], v["projet"], v["statut"],
                 v["progression"], v["echeance"], now, user.username,
                 now))
        if target == "taches":
            return self.db.execute(
                "INSERT INTO tasks(title, category, due_at, priority,"
                " status, notes, created_at, created_by, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (v["titre"], v["categorie"], v["echeance"] or None,
                 v["priorite"], v["statut"], v["notes"], now,
                 user.username, now))
        if target == "personnel":
            return self.db.execute(
                "INSERT INTO personnel(name, function, department_id,"
                " rank, status, notes, created_at, created_by,"
                " updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (v["nom"], v["fonction"], v["departement_id"],
                 v["grade"], v["statut"], v["notes"], now,
                 user.username, now, user.username))
        return self.db.execute(
            "INSERT INTO equipment(name, code, location, criticality,"
            " status, notes, interval_days, next_service, created_at,"
            " created_by, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?,"
            " ?, ?, ?)",
            (v["nom"], v["code"], v["emplacement"], v["criticite"],
             v["statut"], v["notes"], v["intervalle_jours"],
             v["prochain_entretien"], now, user.username, now))

    def cancel_import(self, user, session_id, ip=""):
        """Annule un aperçu d'import sans aucune écriture dans les registres."""
        self._require(user, "v60.view")
        row = self._import_session(user, session_id)
        if row["status"] != "apercu":
            raise V60Error("Cet import est déjà confirmé ou annulé.")
        with self.db.transaction():
            self.db.execute(
                "UPDATE v60_import_sessions SET status = 'annule'"
                " WHERE id = ?", (row["id"],))
            self.db.audit(
                "v60.import.annule", user.id, user.username,
                "Aperçu d'import vers "
                f"{IMPORT_TARGETS[row['target']]['label']} annulé, "
                "aucune écriture.", ip)
        return True

    def list_import_sessions(self, user, limit=20):
        """Sessions d'import récentes du compte, résultat décodé."""
        self._require(user, "v60.view")
        rows = self.db.query(
            "SELECT id, target, format, status, created_at,"
            " confirmed_at, result_json FROM v60_import_sessions"
            " WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user.id, _bounded_int(limit, 20, 1, 100)))
        out = []
        for row in rows:
            entry = dict(row)
            entry["target_label"] = IMPORT_TARGETS.get(
                row["target"], {}).get("label", row["target"])
            entry["result"] = json.loads(row["result_json"] or "null")
            out.append(entry)
        return out

    # ------------------------------------------------------------- notifications
    def notifications_since(self, user, since_id=0, limit=50):
        """Notifications postérieures au curseur (base du flux SSE et
        du repli polling JSON). Curseur 0 = état initial (compteur)."""
        self._require(user, "notifications.view")
        since_id = _bounded_int(since_id, 0, 0, 10 ** 12)
        if since_id == 0:
            # Curseur initial : on part de maintenant, sans rejouer
            # tout l'historique dans le flux.
            row = self.db.query_one(
                "SELECT COALESCE(MAX(id), 0) AS n FROM notifications"
                " WHERE user_id = ?", (user.id,))
            items, last = [], int(row["n"]) if row else 0
        else:
            rows = self.db.query(
                "SELECT * FROM notifications WHERE user_id = ?"
                " AND id > ? ORDER BY id LIMIT ?",
                (user.id, since_id, _bounded_int(limit, 50, 1, 200)))
            items = [dict(r) for r in rows]
            last = items[-1]["id"] if items else since_id
        return {"items": items, "last_id": last,
                "unread": self._count(
                    "SELECT COUNT(*) FROM notifications"
                    " WHERE user_id = ? AND read_at IS NULL",
                    (user.id,))}

    # ------------------------------------------------------ corbeille unifiée
    _TRASH_TABLES = {"tache": "tasks", "note": "notes",
                     "decision": "decisions", "document": "documents"}

    def _trash_rows(self, user):
        """Vue transversale : trash_items actifs + suppressions douces
        orphelines (sans entrée trash_items active)."""
        items = []
        covered = set()
        for row in self.db.query(
                "SELECT * FROM trash_items WHERE restored_at IS NULL"
                " ORDER BY deleted_at DESC, id DESC"):
            covered.add((row["kind"], row["ref_id"]))
            items.append({
                "source": "corbeille", "trash_id": row["id"],
                "kind": row["kind"],
                "kind_label": KIND_LABELS.get(row["kind"], row["kind"]),
                "ref_id": row["ref_id"], "title": row["title"],
                "deleted_at": row["deleted_at"],
                "deleted_by": row["deleted_by"]})
        for kind, table in self._TRASH_TABLES.items():
            try:
                rows = self.db.query(
                    f"SELECT id, title, deleted_at FROM {table}"
                    " WHERE deleted_at IS NOT NULL"
                    " ORDER BY deleted_at DESC")
            except sqlite3.Error:
                continue
            for row in rows:
                if (kind, row["id"]) in covered:
                    continue
                items.append({
                    "source": "orphelin", "trash_id": None,
                    "kind": kind,
                    "kind_label": KIND_LABELS.get(kind, kind),
                    "ref_id": row["id"], "title": row["title"],
                    "deleted_at": row["deleted_at"],
                    "deleted_by": ""})
        items.sort(key=lambda i: (i["deleted_at"] or "", i["ref_id"] or 0),
                   reverse=True)
        return items

    def unified_trash(self, user, kind="", q="", sort="date",
                      direction="desc", page=1, per_page=PAGE_SIZE_DEFAULT):
        """Corbeille globale triable/filtrable (trash.manage, comme la
        corbeille existante : aucun élargissement)."""
        self._require(user, "trash.manage")
        if kind and kind not in self._TRASH_TABLES:
            raise V60Error("Type d'élément inconnu.")
        if sort not in ("date", "titre", "type"):
            sort = "date"
        all_items = self._trash_rows(user)
        items = all_items
        if kind:
            items = [i for i in items if i["kind"] == kind]
        needle = _clean(q, 120).lower()
        if needle:
            items = [i for i in items
                     if needle in (i["title"] or "").lower()]
        keys = {"date": lambda i: i["deleted_at"] or "",
                "titre": lambda i: (i["title"] or "").lower(),
                "type": lambda i: i["kind_label"]}
        items.sort(key=keys[sort], reverse=(direction != "asc"))
        page, per_page = _page_params(page, per_page)
        paging = _paginate(len(items), page, per_page)
        start = paging["offset"]
        return {"items": items[start:start + per_page],
                "total_all": len(all_items),
                "kind": kind, "q": _clean(q, 120), "sort": sort,
                "direction": "asc" if direction == "asc" else "desc",
                "kinds": [(k, KIND_LABELS[k])
                          for k in self._TRASH_TABLES],
                **paging}

    def restore_trash_item(self, user, source, trash_id=None, kind="",
                           ref_id=None, ip=""):
        """Restauration transactionnelle, quelle que soit la source."""
        self._require(user, "trash.manage")
        with self.db.transaction():
            if source == "corbeille":
                row = self.db.query_one(
                    "SELECT * FROM trash_items WHERE id = ?"
                    " AND restored_at IS NULL",
                    (_bounded_int(trash_id, 0, 0, 10 ** 9),))
                if row is None:
                    raise V60Error("Élément de corbeille introuvable "
                                   "ou déjà restauré.")
                table = self._TRASH_TABLES.get(row["kind"])
                if table is None:
                    raise V60Error("Type d'élément inconnu pour la "
                                   "restauration.")
                target = self.db.query_one(
                    f"SELECT id, deleted_at FROM {table} WHERE id = ?",
                    (row["ref_id"],))
                if target is None:
                    raise V60Error("L'élément d'origine n'existe plus :"
                                   " restauration impossible.")
                self.db.execute(
                    f"UPDATE {table} SET deleted_at = NULL WHERE id = ?",
                    (row["ref_id"],))
                self.db.execute(
                    "UPDATE trash_items SET restored_at = ? WHERE id = ?",
                    (iso(utcnow()), row["id"]))
                title, kind_out, ref_out = row["title"], row["kind"], \
                    row["ref_id"]
            elif source == "orphelin":
                table = self._TRASH_TABLES.get(kind)
                if table is None:
                    raise V60Error("Type d'élément inconnu.")
                target = self.db.query_one(
                    f"SELECT id, title, deleted_at FROM {table}"
                    " WHERE id = ? AND deleted_at IS NOT NULL",
                    (_bounded_int(ref_id, 0, 0, 10 ** 9),))
                if target is None:
                    raise V60Error("Élément supprimé introuvable ou "
                                   "déjà restauré.")
                self.db.execute(
                    f"UPDATE {table} SET deleted_at = NULL WHERE id = ?",
                    (target["id"],))
                title, kind_out, ref_out = target["title"], kind, \
                    target["id"]
            else:
                raise V60Error("Source de corbeille inconnue.")
            self.db.audit(
                "v60.corbeille.restaure", user.id, user.username,
                "Restauré depuis la corbeille unifiée "
                f"[{kind_out}#{ref_out}] : {title}", ip)
        return {"kind": kind_out, "ref_id": ref_out, "title": title}

    PURGE_WORD = "PURGER"

    def purge_trash(self, user, confirmation="", acknowledged=False,
                    expected_count=None, ip=""):
        """Purge DÉFINITIVE de toute la corbeille unifiée.

        Double validation renforcée côté serveur (le navigateur ne
        suffit jamais) : permission trash.manage (EMPEREUR seul dans
        la matrice existante) + mot « PURGER » saisi + case de
        reconnaissance cochée + effectif attendu égal à l'effectif
        réel au moment de l'exécution (page périmée = refus, rien
        n'est supprimé). Transactionnel : lignes supprimées
        doucement, entrées trash_items, versions des documents
        purgés, commentaires et favoris pointant dessus. Audit par
        compteurs uniquement — aucun titre (confidentiel compris)
        n'est recopié dans le journal."""
        self._require(user, "trash.manage")
        if _clean(confirmation, 20).upper() != self.PURGE_WORD:
            raise V60Error(
                "Purge refusée : tapez exactement PURGER pour "
                "confirmer la suppression définitive.")
        if not acknowledged:
            raise V60Error(
                "Purge refusée : cochez la case reconnaissant que "
                "la suppression est définitive et irréversible.")
        try:
            expected = int(expected_count)
        except (TypeError, ValueError):
            raise V60Error(
                "Purge refusée : effectif attendu illisible, "
                "rechargez la corbeille.")
        items = self._trash_rows(user)
        if expected != len(items):
            raise V60Error(
                "Purge refusée : la corbeille contient "
                f"{len(items)} élément(s), pas {expected} — elle a "
                "changé depuis l'affichage, rechargez la page et "
                "revérifiez avant de purger.")
        if not items:
            raise V60Error("La corbeille est déjà vide : rien à "
                           "purger.")
        counts = {}
        with self.db.transaction():
            # Recompte dans la transaction : aucun élément arrivé
            # entre le contrôle et la suppression n'est purgé en
            # silence (et inversement).
            fresh = self._trash_rows(user)
            if len(fresh) != expected:
                raise V60Error(
                    "Purge refusée : la corbeille vient de changer, "
                    "rien n'a été supprimé.")
            # Copies dérivées : index mémoire (FTS suit par trigger)
            # et payloads de corbeille, y compris restaurés — sinon
            # le contenu « purgé » survivrait dans une copie.
            memory_kinds = {"decision": "Décision",
                            "document": "Archive", "tache": "Tâche",
                            "note": "Note"}
            for kind, table in self._TRASH_TABLES.items():
                ids = [r[0] for r in self.db.query(
                    f"SELECT id FROM {table}"
                    " WHERE deleted_at IS NOT NULL")]
                if not ids:
                    continue
                marks = ",".join("?" * len(ids))
                if kind == "document":
                    self.db.execute(
                        "DELETE FROM document_versions"
                        f" WHERE document_id IN ({marks})", tuple(ids))
                if kind in COMMENT_KINDS:
                    self.db.execute(
                        "DELETE FROM v60_comments WHERE kind = ?"
                        f" AND ref_id IN ({marks})", (kind, *ids))
                    self.db.execute(
                        "DELETE FROM v60_favorites WHERE kind = ?"
                        " AND ref_id IN ("
                        + ",".join("?" * len(ids)) + ")",
                        (kind, *(str(i) for i in ids)))
                try:
                    self.db.execute(
                        "DELETE FROM memory_index WHERE kind = ?"
                        f" AND ref_id IN ({marks})",
                        (memory_kinds[kind], *ids))
                except sqlite3.Error:
                    pass  # base partielle sans index mémoire
                self.db.execute(
                    f"DELETE FROM {table}"
                    " WHERE deleted_at IS NOT NULL")
                counts[kind] = len(ids)
            removed_entries = self._count(
                "SELECT COUNT(*) FROM trash_items")
            self.db.execute("DELETE FROM trash_items")
            detail = ", ".join(
                f"{KIND_LABELS.get(k, k)} : {n}"
                for k, n in sorted(counts.items())) or "aucune ligne"
            self.db.audit(
                "v60.corbeille.purge", user.id, user.username,
                f"Purge définitive de la corbeille : {expected} "
                f"élément(s) ({detail} ; {removed_entries} "
                "entrée(s) de corbeille). Double validation "
                "serveur vérifiée.", ip)
        return {"purged": expected, "counts": counts,
                "entries": removed_entries}
