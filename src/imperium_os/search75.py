"""Recherche fédérée étendue — IMPERIUM OS V7.5 (domaine D).

Remplace, une fois branchée par le coordinateur, la recherche V7
(``empire70.V70Service.federated_search``) dont chaque source était
plafonnée à 500 lignes lues en Python (``MAX_SEARCH_PER_SOURCE``) :
au-delà, des résultats réels disparaissaient en silence et les
facettes ne portaient que sur l'échantillon lu.

Principes
---------
1. **Visibilité et confidentialité filtrées en SQL, avant tout
   classement** : chaque source embarque sa clause de visibilité
   (propriétaire/partagé, catégorie confidentielle exclue sans
   ``archives.confidential``, lignes supprimées exclues) dans le
   ``WHERE`` de la sous-requête source. Une ligne non visible n'est ni
   normalisée, ni comptée, ni classée, ni présente dans les facettes :
   aucun titre confidentiel ne peut fuiter, y compris par les compteurs.
2. **Accents facultatifs en SQL** : fonction ``imp_norm75`` enregistrée
   sur la connexion (``db.normalize_text`` : minuscules, accents et
   ligatures repliés), appliquée au titre (1 000 car. max) et au corps
   (4 000 car. max — borne anti-DoS documentée : un terme situé au-delà
   de 4 000 caractères dans un corps n'est pas trouvé).
3. **Pagination par curseur (keyset) par source, fusion classée
   stable** : ordre total ``score DESC, stamp DESC, source ASC,
   id DESC``. Chaque page lit au plus ``limit + 1`` lignes par source
   après le curseur de cette source, fusionne, puis n'avance le
   curseur que pour les lignes effectivement livrées : aucune ligne
   n'est sautée ni répétée entre pages, quelle que soit la taille des
   sources. Le curseur est opaque, borné, et lié par empreinte à
   l'utilisateur, à la requête, aux filtres et aux sources autorisées
   (réutilisation dans un autre contexte = erreur, pas de fuite).
4. **Facettes exactes** (type, statut, mois) calculées par agrégat SQL
   ``GROUP BY`` sur l'ensemble correspondant à la requête, avant
   filtres de facette (sémantique V7 conservée), sans transférer les
   lignes. Groupes plafonnés à 1 000 par source (drapeau
   ``facets_truncated``) ; les totaux restent exacts (fenêtre SQL).
5. **Bornes anti-DoS** : requête ≤ 300 car. et ≤ 8 termes, page
   ≤ 100, titre/extrait tronqués en SQL (300/180 car.), corps scanné
   ≤ 4 000 car., délai dur (défaut 5 s, 0,05 à 15 s) appliqué par le
   *progress handler* SQLite — une requête qui dépasse est interrompue
   (``Search75Timeout``), pas seulement « vérifiée entre sources ».
   Connexion lecture seule dédiée (``mode=ro``, ``query_only``) quand
   la base est un fichier ; instantané de lecture unique par appel.

Classement : bonus phrase (titre exact 100, préfixe 60, titre 40,
corps 15) + par terme (titre 10, corps 3). Tous les termes doivent
être présents (titre ou corps) ; requête vide = navigation par
récence. Ce n'est pas un moteur de pertinence type BM25 : c'est un
classement lexical simple, stable et explicable.

Limites honnêtes : sans index normalisé ni FTS sur ces tables, chaque
recherche scanne les sources autorisées (mesures V7.5 dans le rapport
de mission : ~50 000 lignes synthétiques). La suite logique, hors
périmètre « nouveaux fichiers », serait des colonnes normalisées
indexées ou une table FTS5 par source entretenue par déclencheurs.
Les curseurs ne figent pas les données entre pages : une ligne créée
ou modifiée entre deux pages peut apparaître/disparaître (ordre
keyset stable, pas d'instantané inter-pages).
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .db import normalize_text
from .empire70 import PERMISSIONS_V7
from .modules import CONFIDENTIAL_CATEGORY

MAX_QUERY_CHARS = 300
MAX_TOKENS = 8
MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 50
MAX_TITLE_CHARS = 300
MAX_EXCERPT_CHARS = 180
MAX_TITLE_SCAN_CHARS = 1000
MAX_BODY_SCAN_CHARS = 4000
MAX_FACET_GROUPS_PER_SOURCE = 1000
MAX_CURSOR_CHARS = 8192
DEFAULT_DEADLINE_SECONDS = 5.0
MIN_DEADLINE_SECONDS = 0.05
MAX_DEADLINE_SECONDS = 15.0

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class Search75Error(ValueError):
    """Erreur de recherche affichable en français."""


class Search75Timeout(Search75Error):
    """Délai de recherche dépassé : resserrer la requête."""


@dataclass(frozen=True)
class _Source:
    kind: str
    label: str
    link: str
    permission: str
    table: str
    # SELECT produisant id, title, status, day, stamp, body, avec la
    # clause de visibilité déjà dans le WHERE. ``{deleted}`` est
    # remplacé par le filtre de suppression douce si la colonne existe.
    select_sql: str
    params: tuple = ()


def _sources_for(user, can) -> list[_Source]:
    sources = []
    if can(user, "tasks.view"):
        sources.append(_Source(
            "tache", "Tâche", "/tasks", "tasks.view", "tasks",
            "SELECT id, title, status, substr(due_at,1,10) AS day,"
            " updated_at AS stamp, notes AS body FROM tasks"
            " WHERE 1=1{deleted}"))
    if can(user, "goals.view"):
        sources.append(_Source(
            "objectif", "Objectif", "/goals", "goals.view", "goals",
            "SELECT id, title, status, substr(target_date,1,10) AS day,"
            " updated_at AS stamp, description AS body FROM goals"))
    if can(user, "decisions.view"):
        sources.append(_Source(
            "decision", "Décision", "/decisions", "decisions.view",
            "decisions",
            "SELECT id, title, status,"
            " substr(decision_date,1,10) AS day,"
            " updated_at AS stamp, body FROM decisions"
            " WHERE 1=1{deleted}"))
    if can(user, "archives.view"):
        clause, params = "", ()
        if not can(user, "archives.confidential"):
            clause, params = " AND category != ?", (CONFIDENTIAL_CATEGORY,)
        sources.append(_Source(
            "document", "Archive", "/archives", "archives.view",
            "documents",
            "SELECT id, title, status, substr(updated_at,1,10) AS day,"
            " updated_at AS stamp, content AS body FROM documents"
            " WHERE 1=1{deleted}" + clause, params))
    if can(user, "notes.view"):
        sources.append(_Source(
            "note", "Note", "/notes", "notes.view", "notes",
            "SELECT id, title, category AS status,"
            " substr(updated_at,1,10) AS day, updated_at AS stamp,"
            " body FROM notes WHERE 1=1{deleted}"))
    if can(user, "calendar.view"):
        sources.append(_Source(
            "evenement", "Événement", "/calendar", "calendar.view",
            "calendar_events",
            "SELECT id, title, kind AS status,"
            " substr(starts_at,1,10) AS day, starts_at AS stamp,"
            " notes AS body FROM calendar_events"))
    if can(user, "maintenance.view"):
        sources.append(_Source(
            "equipement", "Équipement", "/maintenance",
            "maintenance.view", "equipment",
            "SELECT id, name AS title, status,"
            " substr(next_service,1,10) AS day,"
            " updated_at AS stamp, notes AS body FROM equipment"))
    if can(user, "richdocs.use"):
        sources.append(_Source(
            "document_riche", "Document riche", "/v55/documents",
            "richdocs.use", "v55_rich_documents",
            "SELECT id, title, visibility AS status,"
            " substr(updated_at,1,10) AS day, updated_at AS stamp,"
            " body_md AS body FROM v55_rich_documents"
            " WHERE (owner_id = ? OR visibility = 'partagé')",
            (user.id,)))
    if can(user, "files.use"):
        # Nouveau par rapport à V7 : les fichiers gérés, par nom et
        # type uniquement — jamais le BLOB (chiffré ou non).
        sources.append(_Source(
            "fichier", "Fichier géré", "/v55/files", "files.use",
            "v55_files",
            "SELECT id, name AS title, visibility AS status,"
            " substr(created_at,1,10) AS day, created_at AS stamp,"
            " content_type AS body FROM v55_files"
            " WHERE (owner_id = ? OR visibility = 'partagé')",
            (user.id,)))
    if can(user, "reports.scheduled.use"):
        sources.append(_Source(
            "rapport", "Rapport archivé", "/v70/rapports",
            "reports.scheduled.use", "v70_report_archives",
            "SELECT id, title, format AS status,"
            " substr(created_at,1,10) AS day, created_at AS stamp,"
            " filename AS body FROM v70_report_archives"
            " WHERE owner_id = ?", (user.id,)))
    return sources


SOURCE_KINDS = ("tache", "objectif", "decision", "document", "note",
                "evenement", "equipement", "document_riche", "fichier",
                "rapport")


def _can(user, permission) -> bool:
    return bool(user is not None and getattr(user, "is_active", False)
                and (user.can(permission)
                     or permission in PERMISSIONS_V7.get(
                         getattr(user, "role", ""), frozenset())))


def _norm_sql(value) -> str:
    if value is None:
        return ""
    try:
        return normalize_text(str(value))
    except Exception:
        return ""


def _clean(value, limit):
    if value is None:
        return ""
    return str(value).strip()[:limit]


def _bounded_page(limit) -> int:
    try:
        if isinstance(limit, bool):
            raise ValueError
        limit = int(limit)
    except (TypeError, ValueError):
        return DEFAULT_PAGE_SIZE
    return max(1, min(MAX_PAGE_SIZE, limit))


class FederatedSearch75:
    """Recherche fédérée V7.5.

    ``db`` accepté : objet ``Database`` (chemin fichier -> connexion
    lecture seule dédiée ; ``:memory:`` -> sa connexion interne),
    chemin ``str``/``Path``, ou connexion ``sqlite3`` déjà ouverte
    (non fermée par nous ; son progress handler est remplacé pendant
    l'appel puis effacé — limite de l'API sqlite3, sans getter)."""

    def __init__(self, db):
        self._db = db

    # ---------------------------------------------------------- connexion
    def _connect(self):
        """Retourne (connexion, à_fermer, transaction_à_nous)."""
        db = self._db
        if isinstance(db, sqlite3.Connection):
            conn, close = db, False
        elif hasattr(db, "path"):
            memory = getattr(db, "_memory", None)
            if memory is not None:
                conn, close = memory, False
            else:
                conn, close = self._open_readonly(Path(db.path)), True
        elif isinstance(db, (str, Path)):
            if str(db) == ":memory:":
                raise Search75Error(
                    "Base en mémoire : fournir la connexion sqlite3.")
            conn, close = self._open_readonly(Path(db)), True
        else:
            raise Search75Error("Source de données de recherche invalide.")
        conn.create_function("imp_norm75", 1, _norm_sql,
                             deterministic=True)
        old_factory = conn.row_factory
        conn.row_factory = sqlite3.Row
        own_tx = False
        if not conn.in_transaction:
            conn.execute("BEGIN")     # instantané de lecture unique
            own_tx = True
        return conn, close, own_tx, old_factory

    @staticmethod
    def _open_readonly(path: Path):
        uri = path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2.0,
                               check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")
        conn.execute("PRAGMA busy_timeout = 2000")
        conn.execute("PRAGMA temp_store = FILE")
        return conn

    # ------------------------------------------------------------- curseur
    @staticmethod
    def _fingerprint(user, needle, types, status, date_from, date_to,
                     kinds, confidential):
        payload = json.dumps(
            [getattr(user, "id", None), needle, sorted(types or []),
             status, date_from, date_to, sorted(kinds), bool(confidential)],
            ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]

    @staticmethod
    def _encode_cursor(fingerprint, positions, done):
        payload = json.dumps(
            {"v": 1, "h": fingerprint, "src": positions,
             "done": sorted(done)},
            ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(payload).decode("ascii") \
            .rstrip("=")

    @staticmethod
    def _decode_cursor(cursor, fingerprint, kinds):
        if cursor is None or cursor == "":
            return {}, set()
        if not isinstance(cursor, str) \
                or len(cursor) > MAX_CURSOR_CHARS:
            raise Search75Error("Curseur de recherche invalide.")
        try:
            padded = cursor + "=" * (-len(cursor) % 4)
            data = json.loads(base64.urlsafe_b64decode(
                padded.encode("ascii")).decode("utf-8"))
        except Exception:
            raise Search75Error(
                "Curseur de recherche invalide.") from None
        if not isinstance(data, dict) or data.get("v") != 1 \
                or data.get("h") != fingerprint \
                or not isinstance(data.get("src"), dict) \
                or not isinstance(data.get("done"), list):
            raise Search75Error(
                "Curseur de recherche expiré ou d'un autre contexte : "
                "relancer la recherche.")
        positions = {}
        for kind, key in data["src"].items():
            if kind not in kinds or not isinstance(key, list) \
                    or len(key) != 3 \
                    or isinstance(key[0], bool) \
                    or not isinstance(key[0], int) \
                    or not 0 <= key[0] <= 10000 \
                    or not isinstance(key[1], str) or len(key[1]) > 64 \
                    or isinstance(key[2], bool) \
                    or not isinstance(key[2], int) or key[2] < 0:
                raise Search75Error("Curseur de recherche invalide.")
            positions[kind] = (key[0], key[1], key[2])
        done = set()
        for kind in data["done"]:
            if kind not in kinds:
                raise Search75Error("Curseur de recherche invalide.")
            done.add(kind)
        return positions, done

    # ----------------------------------------------------------------- SQL
    @staticmethod
    def _base_cte(source: _Source, has_deleted: bool, tokens,
                  materialize: bool):
        """CTE de normalisation partagée par les branches d'une source.

        Corps paresseux : ``bn`` n'est normalisé que si un terme est
        absent du titre (si tous y sont, ni la condition ni le score
        n'ont besoin du corps — mesuré ×17 sur titres correspondants).
        ``MATERIALIZED`` (SQLite ≥ 3.35) quand plusieurs branches
        (facettes/compte/page) partagent la normalisation : un seul
        scan normalisé par source au lieu d'un par branche.
        Retourne (sql, params) ; params = source + termes paresseux,
        dans l'ordre textuel."""
        select = source.select_sql.replace(
            "{deleted}",
            " AND deleted_at IS NULL" if has_deleted else "")
        if tokens:
            lazy = ("CASE WHEN " + " AND ".join(
                        "instr(tn,?) > 0" for _ in tokens)
                    + " THEN '' ELSE imp_norm75(body_scan) END")
            lazy_params = tuple(tokens)
        else:
            lazy, lazy_params = "''", ()
        sql = (
            "WITH base AS ("
            " SELECT id,"
            f" substr(coalesce(title,''),1,{MAX_TITLE_CHARS}) AS title,"
            " coalesce(status,'') AS status,"
            " coalesce(day,'') AS day,"
            " coalesce(stamp,'') AS stamp,"
            f" substr(coalesce(body,''),1,{MAX_EXCERPT_CHARS})"
            "  AS excerpt,"
            " imp_norm75(substr(coalesce(title,''),1,"
            f"{MAX_TITLE_SCAN_CHARS})) AS tn,"
            f" substr(coalesce(body,''),1,{MAX_BODY_SCAN_CHARS})"
            "  AS body_scan"
            f" FROM ({select})"
            "), normed AS " + ("MATERIALIZED " if materialize else "")
            + "(SELECT id, title, status, day, stamp, excerpt, tn, "
            + lazy + " AS bn FROM base)")
        return sql, source.params + lazy_params

    @staticmethod
    def _match_and_score(needle, tokens):
        """(condition WHERE, expression score, params condition,
        params score). Termes en paramètres liés, jamais interpolés."""
        if not tokens:
            return "1=1", "0", (), ()
        match_parts, match_params = [], []
        for token in tokens:
            match_parts.append("(instr(tn,?) > 0 OR instr(bn,?) > 0)")
            match_params += [token, token]
        score = (
            "(CASE WHEN tn = ? THEN 100"
            " WHEN instr(tn,?) = 1 THEN 60"
            " WHEN instr(tn,?) > 0 THEN 40"
            " WHEN instr(bn,?) > 0 THEN 15 ELSE 0 END)")
        score_params = [needle, needle, needle, needle]
        for token in tokens:
            score += (" + (CASE WHEN instr(tn,?) > 0 THEN 10"
                      " WHEN instr(bn,?) > 0 THEN 3 ELSE 0 END)")
            score_params += [token, token]
        return " AND ".join(match_parts), score, tuple(match_params), \
            tuple(score_params)

    # ------------------------------------------------------------ recherche
    def search(self, user, query="", types=None, status="",
               date_from="", date_to="", limit=DEFAULT_PAGE_SIZE,
               cursor=None, deadline_seconds=DEFAULT_DEADLINE_SECONDS,
               include_facets=True, include_total=True) -> dict:
        """Recherche fédérée paginée par curseur, facettes exactes.

        Entrées : utilisateur (droits filtrés en SQL), requête texte
        (≤ 300 car., ≤ 8 termes), filtres types/statut/dates, taille de
        page, curseur de la page précédente, délai maximal.
        Sortie : dict avec résultats classés, total, facettes,
        ``next_cursor`` (None si dernière page) et sources cherchées.
        Lève ``Search75Error`` (message affichable) ou
        ``Search75Timeout`` si le délai est dépassé. Lecture seule.
        """
        started = time.monotonic()
        if user is None or not getattr(user, "is_active", False):
            raise Search75Error(
                "Session inactive : reconnectez-vous, s'il vous plaît.")
        if not _can(user, "search.faceted.view"):
            raise Search75Error(
                "Votre rôle ne vous autorise pas cette action.")
        raw_query = "" if query is None else str(query)
        if len(raw_query) > MAX_QUERY_CHARS:
            raise Search75Error(
                f"Requête trop longue : {MAX_QUERY_CHARS} caractères "
                "maximum.")
        tokens = _TOKEN_RE.findall(normalize_text(raw_query))
        if raw_query.strip() and not tokens:
            raise Search75Error(
                "Requête sans terme cherchable (lettres ou chiffres).")
        if len(tokens) > MAX_TOKENS:
            raise Search75Error(
                f"Trop de termes : {MAX_TOKENS} maximum.")
        needle = " ".join(tokens)
        wanted_types = []
        for kind in (types or []):
            kind = _clean(kind, 40)
            if kind and kind not in SOURCE_KINDS:
                raise Search75Error(f"Type de source inconnu : {kind}.")
            if kind and kind not in wanted_types:
                wanted_types.append(kind)
        status = _clean(status, 80)
        date_from, date_to = _clean(date_from, 10), _clean(date_to, 10)
        for value in (date_from, date_to):
            if value:
                try:
                    date.fromisoformat(value)
                except ValueError:
                    raise Search75Error(
                        "Date de filtre invalide (AAAA-MM-JJ).") from None
        if date_from and date_to and date_from > date_to:
            raise Search75Error("Période de filtre incohérente.")
        page_size = _bounded_page(limit)
        try:
            deadline = float(deadline_seconds)
        except (TypeError, ValueError):
            deadline = DEFAULT_DEADLINE_SECONDS
        deadline = max(MIN_DEADLINE_SECONDS,
                       min(MAX_DEADLINE_SECONDS, deadline))
        deadline_at = started + deadline

        sources = _sources_for(user, _can)
        kinds = [s.kind for s in sources]
        fingerprint = self._fingerprint(
            user, needle, wanted_types, status, date_from, date_to,
            kinds, _can(user, "archives.confidential"))
        positions, done = self._decode_cursor(cursor, fingerprint, kinds)
        match_sql, score_sql, match_params, score_params = \
            self._match_and_score(needle, tokens)

        conn, close_conn, own_tx, old_factory = self._connect()

        def progress():
            """Aide locale : voir le contexte de la fonction englobante."""
            return 1 if time.monotonic() > deadline_at else 0

        conn.set_progress_handler(progress, 5000)
        try:
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            sources = [s for s in sources if s.table in tables]
            columns = {}
            for source in sources:
                if source.table not in columns:
                    columns[source.table] = {r[1] for r in conn.execute(
                        f"PRAGMA table_info({source.table})")}
            facets = {"types": {}, "statuses": {}, "months": {}}
            facets_truncated = False
            total_matched = 0 if include_facets else None
            total = 0 if include_total else None
            fetched = {}          # kind -> [lignes classées]
            searched = []
            for source in sources:
                if time.monotonic() > deadline_at:
                    raise Search75Timeout(
                        "Recherche interrompue : délai dépassé, "
                        "resserrer la requête.")
                searched.append(source.kind)
                in_types = not wanted_types \
                    or source.kind in wanted_types
                filter_sql, filter_params = "", ()
                if status:
                    filter_sql += " AND status = ?"
                    filter_params += (status,)
                if date_from:
                    filter_sql += " AND day >= ?"
                    filter_params += (date_from,)
                if date_to:
                    filter_sql += " AND day <= ?"
                    filter_params += (date_to,)
                # Branches d'UNE requête par source, normalisation
                # partagée (CTE matérialisée si plusieurs branches) :
                # facettes (avant filtres), compte filtré, page keyset.
                need_facet = bool(include_facets)
                # include_total=False (pages suivantes) : pas de
                # branche compte, total=None plutôt qu'un chiffre faux.
                need_count = in_types and include_total and bool(
                    filter_sql or not include_facets)
                need_page = in_types and source.kind not in done
                if not (need_facet or need_count or need_page):
                    if in_types:
                        fetched[source.kind] = []
                    continue
                branches, params = [], []
                if need_facet:
                    branches.append(
                        "SELECT 'facet' AS branch, NULL AS id,"
                        " NULL AS title, status, month AS day,"
                        " NULL AS stamp, NULL AS excerpt,"
                        " NULL AS score, n, total_matched FROM ("
                        " SELECT status, substr(day,1,7) AS month,"
                        " COUNT(*) AS n,"
                        " SUM(COUNT(*)) OVER () AS total_matched"
                        " FROM normed WHERE " + match_sql +
                        " GROUP BY status, month"
                        " ORDER BY n DESC LIMIT ?)")
                    params += list(match_params) + [
                        MAX_FACET_GROUPS_PER_SOURCE + 1]
                if need_count:
                    branches.append(
                        "SELECT 'count' AS branch, NULL AS id,"
                        " NULL AS title, NULL AS status, NULL AS day,"
                        " NULL AS stamp, NULL AS excerpt,"
                        " NULL AS score, COUNT(*) AS n,"
                        " NULL AS total_matched FROM normed"
                        " WHERE " + match_sql + filter_sql)
                    params += list(match_params) + list(filter_params)
                if need_page:
                    keyset_sql, keyset_params = "", ()
                    if source.kind in positions:
                        last_score, last_stamp, last_id = \
                            positions[source.kind]
                        keyset_sql = (
                            " AND (score < ?"
                            " OR (score = ? AND stamp < ?)"
                            " OR (score = ? AND stamp = ? AND id < ?))")
                        keyset_params = (last_score, last_score,
                                         last_stamp, last_score,
                                         last_stamp, last_id)
                    branches.append(
                        "SELECT 'page' AS branch, id, title, status,"
                        " day, stamp, excerpt, score, NULL AS n,"
                        " NULL AS total_matched FROM ("
                        " SELECT * FROM (SELECT id, title, status, day,"
                        " stamp, excerpt, " + score_sql + " AS score"
                        " FROM normed WHERE " + match_sql + ")"
                        " WHERE 1=1" + filter_sql + keyset_sql +
                        " ORDER BY score DESC, stamp DESC, id DESC"
                        " LIMIT ?)")
                    params += list(score_params) + list(match_params) \
                        + list(filter_params) + list(keyset_params) \
                        + [page_size + 1]
                cte, cte_params = self._base_cte(
                    source, "deleted_at" in columns[source.table],
                    tokens, materialize=len(branches) > 1)
                rows = conn.execute(
                    cte + " " + " UNION ALL ".join(branches),
                    cte_params + tuple(params)).fetchall()
                facet_rows = [r for r in rows
                              if r["branch"] == "facet"]
                if len(facet_rows) > MAX_FACET_GROUPS_PER_SOURCE:
                    facets_truncated = True
                    facet_rows = facet_rows[:MAX_FACET_GROUPS_PER_SOURCE]
                source_matched = None
                if need_facet:
                    source_matched = int(
                        facet_rows[0]["total_matched"]) \
                        if facet_rows else 0
                    total_matched += source_matched
                    if source_matched:
                        facets["types"][source.kind] = source_matched
                    for row in facet_rows:
                        if row["status"]:
                            facets["statuses"][row["status"]] = \
                                facets["statuses"].get(row["status"], 0) \
                                + int(row["n"])
                        month = row["day"] or ""
                        if len(month) == 7:
                            facets["months"][month] = \
                                facets["months"].get(month, 0) \
                                + int(row["n"])
                if in_types:
                    count_rows = [r for r in rows
                                  if r["branch"] == "count"]
                    if include_total:
                        if count_rows:
                            total += int(count_rows[0]["n"])
                        elif source_matched is not None:
                            total += source_matched
                    fetched[source.kind] = [{
                        "type": source.kind,
                        "type_label": source.label,
                        "id": int(r["id"]), "title": r["title"],
                        "status": r["status"] or "",
                        "date": r["day"] or "",
                        "stamp": r["stamp"] or "",
                        "excerpt": r["excerpt"] or "",
                        "link": source.link,
                        "score": int(r["score"]),
                    } for r in rows if r["branch"] == "page"]
        except Search75Timeout:
            raise
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc).lower():
                raise Search75Timeout(
                    "Recherche interrompue : délai dépassé, "
                    "resserrer la requête.") from None
            raise Search75Error(
                "Recherche momentanément indisponible.") from None
        except sqlite3.Error:
            raise Search75Error(
                "Recherche momentanément indisponible.") from None
        finally:
            try:
                conn.set_progress_handler(None, 0)
            except Exception:
                pass
            if own_tx:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
            conn.row_factory = old_factory
            if close_conn:
                conn.close()

        # Fusion classée stable : tris stables successifs, du critère
        # le moins significatif au plus significatif.
        merged = [item for items in fetched.values() for item in items]
        merged.sort(key=lambda m: m["id"], reverse=True)
        merged.sort(key=lambda m: m["type"])
        merged.sort(key=lambda m: m["stamp"], reverse=True)
        merged.sort(key=lambda m: m["score"], reverse=True)
        page = merged[:page_size]
        has_next = len(merged) > page_size
        next_cursor = None
        if has_next:
            new_positions = dict(positions)
            new_done = set(done)
            consumed = {}
            for item in page:
                consumed[item["type"]] = item
            for kind, items in fetched.items():
                if kind in consumed:
                    last = consumed[kind]
                    new_positions[kind] = [last["score"], last["stamp"],
                                           last["id"]]
                # Épuisée : tout ce qui a été lu a été livré et la
                # source n'avait pas de ligne supplémentaire.
                delivered = sum(1 for i in page if i["type"] == kind)
                if len(items) < page_size + 1 and delivered == len(items):
                    new_done.add(kind)
            next_cursor = self._encode_cursor(
                fingerprint, new_positions, new_done)
        # Facettes présentées triées (compte décroissant, nom croissant).
        for key in facets:
            facets[key] = dict(sorted(
                facets[key].items(), key=lambda kv: (-kv[1], kv[0])))
        return {
            "query": _clean(raw_query, MAX_QUERY_CHARS),
            "total_matched": total_matched,
            "total": total,
            "facets": facets,
            "facets_included": bool(include_facets),
            "facets_truncated": facets_truncated,
            "results": page,
            "page_size": page_size,
            "has_next": has_next,
            "next_cursor": next_cursor,
            "sources_searched": searched,
            "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
        }


def federated_search75(db, user, query="", **kwargs) -> dict:
    """Point d'entrée coordinateur, même forme d'appel que V7.

    Exemple de branchement dans ``empire70.V70Service`` ou ``web70`` :
    ``search75.federated_search75(self.db, user, q, types=..., 
    cursor=query.get("curseur"))`` en remplaçant l'appel V7, et
    transmettre ``next_cursor`` au lien « page suivante »."""
    return FederatedSearch75(db).search(user, query, **kwargs)
