"""IMPERIUM OS v3.0 — mémoire unifiée, Pont Impérial et modules maximaux.

Principe directeur (exigence de Sa Majesté, 2026-12-13) : une seule base
de connaissance impériale, deux accès. Le chat du site et l'Ordinateur
Impérial externe cherchent dans les mêmes informations, citent les mêmes
sources, et le Pont Impérial synchronise les deux côtés par fichiers JSON
hachés, conflits présentés pour arbitrage — jamais tranchés en silence.

Honnêteté : ce qui dépend d'Ollama, d'un modèle vision/image ou du
navigateur le dit et retombe proprement ; les simulations sont étiquetées
SIMULATION ; rien n'est inventé (départements, règnes, capitale).
Bibliothèque standard uniquement.
Guide de lecture (pour découvrir le fichier) : la classe
``V3Service`` regroupe tout, par grandes sections repérées par des
bandeaux de commentaires — A mémoire unifiée, A2 Pont Impérial,
A3 journal, B Gardiens et Conseil, C actions préparées, D quotidien
(tâches, notes, réception), E Empire gouverné, F machine et
sauvegardes, F2 télécommande, G atelier, G2 sécurité d'État.
Chaque méthode publique vérifie d'abord la permission de l'acteur
(``_require``), puis lit ou écrit en base, puis journalise dans
l'audit. Les erreurs affichables sont des ``V3Error`` en français.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import math
import os
import platform
import re
import shutil
import unicodedata
import urllib.request
import zipfile
import zlib
from datetime import date, datetime, timezone
from pathlib import Path

from . import __version__
from .db import Database, iso, normalize_text, utcnow, validate_pagination
from .hardening55 import (HardeningError, generate_update_key,
                          inspect_zip_package, key_id_of, load_update_key,
                          verify_update_package)
from .hardening60 import Hardening60Error, loads_json_bounded
from .identity import IdentityError, User
from .modules import ARCHIVE_CATEGORIES, CONFIDENTIAL_CATEGORY, EmpireService
from .security import (is_sealed, seal_field, unseal_field,
                       vault_encrypt, vault_setup, vault_unlock_keys)

GUARDIANS = (
    ("G-001", "Gardien des Archives", "Service Mémoire Impériale",
     "Archives, registres, statuts, chronologie, mémoire de l'Empire."),
    ("G-002", "Gardien des Systèmes", "Service Informatique et Ingénierie",
     "IMPERIUM OS, NOVA OS, IA locale, ingénierie logicielle."),
    ("G-003", "Gardien du Quotidien", "Service Assistance et Agenda",
     "Courriels, agenda, rappels, assistance quotidienne."),
    ("G-004", "Gardien des Mondes", "Service Création",
     "ENTRE LES CENDRES, univers impérial, narration."),
    ("G-005", "Gardien des Machines", "Service Maintenance",
     "BTS MSP, GMAO, pièces détachées, maintenance industrielle."),
    ("G-006", "Gardien de la Vigilance", "Service Contrôle et Sécurité",
     "Cohérence documentaire, risques, limites, sécurité."),
)
TASK_CATEGORIES = ("Empire", "BTS MSP", "Maintenance", "NOVA OS",
                   "IMPERIUM OS", "ENTRE LES CENDRES", "Personnel", "Autre")
PROPOSED_MODELS = ("qwen2.5:7b", "qwen2.5:14b", "qwen2.5:3b",
                   "llama3.1:8b", "mistral:7b", "llava:7b", "moondream")
BRIDGE_FORMAT = "imperium-pont/1"
# Bornes du Pont (V6.5) : un payload légitime fait au plus
# payload > section (liste) > élément (dict) > scalaire, soit 3 niveaux ;
# 8 laisse de la marge sans ouvrir la porte aux bombes d'imbrication.
# Chaîne maximale alignée sur le contenu documentaire (100 000 car.),
# volume total aligné sur le corps HTTP maximal (10 Mio).
BRIDGE_MAX_JSON_CHARS = 10_000_000
BRIDGE_MAX_DEPTH = 8
BRIDGE_MAX_KEYS_PER_DICT = 64
BRIDGE_MAX_ITEMS_PER_LIST = 1000
BRIDGE_MAX_KEY_CHARS = 128
BRIDGE_MAX_STRING_CHARS = 100_000
BRIDGE_MAX_TOTAL_NODES = 100_000
BRIDGE_MAX_TOTAL_STRING_CHARS = 10_000_000


def _validate_bridge_bounds(payload) -> None:
    """Refuse proprement (V3Error) tout payload du Pont hors bornes,
    AVANT hachage canonique, signature et toute écriture.

    Parcours itératif (aucune récursion : pas de RecursionError), cycles
    et références partagées comptés à chaque visite (budget global de
    nœuds : une structure DAG ne peut pas exploser à la sérialisation).
    """
    def refuse(reason):
        """Aide locale : voir le contexte de la fonction englobante."""
        raise V3Error(f"Import refusé : payload du Pont {reason}.")
    nodes = 0
    string_chars = 0
    # Pile d'événements : (valeur, profondeur, est_sortie_de_conteneur).
    stack = [(payload, 1, False)]
    active_containers = set()
    while stack:
        value, depth, is_exit = stack.pop()
        if is_exit:
            active_containers.discard(id(value))
            continue
        nodes += 1
        if nodes > BRIDGE_MAX_TOTAL_NODES:
            refuse("trop volumineux (nombre d'éléments)")
        if depth > BRIDGE_MAX_DEPTH:
            refuse("trop profondément imbriqué")
        if isinstance(value, dict):
            if id(value) in active_containers:
                refuse("cyclique")
            if len(value) > BRIDGE_MAX_KEYS_PER_DICT:
                refuse("avec trop de clés dans un objet")
            active_containers.add(id(value))
            stack.append((value, depth, True))
            for key, item in value.items():
                if not isinstance(key, str):
                    refuse("avec une clé non textuelle")
                if len(key) > BRIDGE_MAX_KEY_CHARS:
                    refuse("avec une clé trop longue")
                string_chars += len(key)
                if string_chars > BRIDGE_MAX_TOTAL_STRING_CHARS:
                    refuse("trop volumineux (texte total)")
                stack.append((item, depth + 1, False))
        elif isinstance(value, list):
            if id(value) in active_containers:
                refuse("cyclique")
            if len(value) > BRIDGE_MAX_ITEMS_PER_LIST:
                refuse("avec une liste trop longue")
            active_containers.add(id(value))
            stack.append((value, depth, True))
            for item in value:
                stack.append((item, depth + 1, False))
        elif isinstance(value, str):
            if len(value) > BRIDGE_MAX_STRING_CHARS:
                refuse("avec une chaîne trop longue")
            string_chars += len(value)
            if string_chars > BRIDGE_MAX_TOTAL_STRING_CHARS:
                refuse("trop volumineux (texte total)")
        elif isinstance(value, bool) or value is None:
            pass
        elif isinstance(value, int):
            if not -(2 ** 63) <= value < 2 ** 63:
                refuse("avec un nombre hors bornes")
        elif isinstance(value, float):
            if not math.isfinite(value):
                refuse("avec un nombre non fini")
        else:
            refuse("avec une valeur d'un type non JSON")
_STOP = set("le la les de des du un une et en au aux est sont pour par sur "
            "avec dans que qui quoi quel quelle comment quand ou est-ce "
            "je tu il elle nous vous ils ce cet cette ces mon ma mes ton "
            "ta tes son sa ses notre votre leur plus pas".split())


class V3Error(IdentityError):
    """Erreur métier affichable des modules v3.0."""


def _clean(value, limit=500):
    """Texte nettoyé : converti en chaîne, espaces de bord retirés,
    longueur bornée."""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return value.strip()[:limit]


def _norm(text: str) -> str:
    """Texte en minuscules sans accents, pour comparer sans tenir compte
    des accents."""
    text = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def _tokens(text: str) -> set:
    """Mots significatifs d'un texte (3 lettres et plus, sans mots vides)."""
    return {t for t in re.findall(r"[a-z0-9]{3,}", _norm(text))
            if t not in _STOP}


def _search_tokens(text: str) -> list:
    """Jetons de recherche ordonnés (>= 2 car., sans mots vides, dédupliqués)."""
    seen, tokens = set(), []
    for token in re.findall(r"[a-z0-9]{2,40}", normalize_text(text)):
        if token not in _STOP and token not in seen:
            seen.add(token)
            tokens.append(token)
    return tokens[:12]


def _nocase_key(title: str) -> str:
    """Clé miroir de COLLATE NOCASE SQLite (ASCII seulement)."""
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c
                   for c in (title or ""))


def extractive_summary(text: str, sentences: int = 3) -> str:
    """Résumé extractif honnête (sans IA) : phrases les plus informatives."""
    clean = re.sub(r"\s+", " ", text or "").strip()
    if len(clean) <= 400:
        return clean
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", clean) if len(p) > 30]
    if not parts:
        return clean[:400] + "…"
    # Fréquences réelles : chaque occurrence d'un mot compte, pas
    # seulement sa présence (sinon toutes les phrases se valent).
    freq = {}
    for tok in re.findall(r"[a-z0-9]{3,}", _norm(clean)):
        if tok not in _STOP:
            freq[tok] = freq.get(tok, 0) + 1
    # Phrases identiques dédoublonnées avant le choix : une phrase
    # répétée dans le texte ne doit pas remplir tout le résumé.
    uniques = list(dict.fromkeys(parts))
    scored = sorted(range(len(uniques)),
                    key=lambda i: sum(freq.get(t, 0)
                                      for t in _tokens(uniques[i])),
                    reverse=True)
    # Ordre de lecture d'origine conservé dans le résumé final.
    chosen = [uniques[i] for i in sorted(scored[:max(1, sentences)])]
    return " ".join(chosen)[:900]


def detect_deadline(text: str) -> str | None:
    """Détecte une échéance explicite (JJ/MM/AAAA ou AAAA-MM-JJ)."""
    for pattern, order in ((r"\b(\d{4})-(\d{2})-(\d{2})\b", (0, 1, 2)),
                           (r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", (2, 1, 0))):
        for m in re.finditer(pattern, text or ""):
            parts = [int(m.group(i + 1)) for i in order]
            try:
                return date(parts[0], parts[1], parts[2]).isoformat()
            except ValueError:
                continue  # date impossible : on cherche la suivante
    return None


def extract_pdf_text(data: bytes) -> tuple[str, str]:
    """Extraction texte PDF best-effort en stdlib (flux FlateDecode, Tj/TJ).

    Retourne (texte, note honnête). Un PDF scanné image ne donne rien :
    c'est dit, pas simulé.
    """
    texts = []
    if not isinstance(data, (bytes, bytearray)):
        return "", ("Aucun texte extractible : PDF probablement scanné "
                    "en image. OCR non disponible en bibliothèque "
                    "standard.")
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", bytes(data), re.S):
        raw = m.group(1)[:2_000_000]
        try:
            # Décompression bornée : une bombe zlib ne sature pas la mémoire.
            raw = zlib.decompressobj().decompress(raw, 5_000_000)
        except zlib.error:
            pass
        for s in re.findall(rb"\((?:[^()\\]|\\.)*\)\s*Tj", raw):
            inner = s[1:s.rfind(b")")]
            inner = inner.replace(b"\\(", b"(").replace(b"\\)", b")") \
                         .replace(b"\\\\", b"\\")
            texts.append(inner.decode("latin-1", "replace"))
        for arr in re.findall(rb"\[(.*?)\]\s*TJ", raw, re.S):
            for s in re.findall(rb"\((?:[^()\\]|\\.)*\)", arr):
                texts.append(s[1:-1].decode("latin-1", "replace"))
    text = re.sub(r"\s+", " ", " ".join(texts)).strip()
    if text:
        return text, "Texte extrait du PDF (bibliothèque standard)."
    return "", ("Aucun texte extractible : PDF probablement scanné en image. "
                "OCR non disponible en bibliothèque standard.")


def classify_document(title: str, content: str) -> str:
    """Classement automatique par règles transparentes (12 catégories)."""
    text = _norm(str(title or "") + " " + str(content or "")[:2000])
    rules = [
        ("02 — Constitution", ("constitution", "article ", "amendement")),
        ("07 — Décisions impériales", ("decision", "decret", "ordre imperial", "arbitrage")),
        ("03 — Institutions", ("chancelier", "conseil imperial",
                               "conseil populaire", "departement",
                               "institution")),
        ("01 — Histoire impériale", ("empereur", "regne", "orgon", "histoire", "dynastie")),
        ("06 — Dynasties et succession", ("succession", "dynastie", "heritier")),
        ("05 — Personnalités", ("salazar", "chandelier", "personnalite", "biographie")),
        ("08 — Projets informatiques", ("imperium os", "nova os",
                                        "ollama", "python", "code",
                                        "logiciel")),
        ("10 — Rapports", ("rapport", "compte rendu", "bilan")),
        ("11 — Documents confidentiels", ("confidentiel", "secret", "attestation", "tiers payant")),
        ("12 — Éléments à valider", ("a verifier", "a valider", "a retrouver")),
        ("04 — Administration", ("administration", "budget", "personnel", "nomination")),
    ]
    for category, keys in rules:
        if any(k in text for k in keys):
            return category
    return "09 — Archives"


class V3Service:
    """Tous les modules v3.0, regroupés par sections (voir le guide en tête
    de fichier)."""
    def __init__(self, db: Database, empire: EmpireService, control=None,
                 assistant=None, project_root: str | Path | None = None):
        self.db = db
        self.empire = empire
        self.control = control
        self.assistant = assistant
        self.project_root = Path(project_root) if project_root else \
            Path(__file__).resolve().parents[2]

    # -- utilitaires -----------------------------------------------------------
    @staticmethod
    def _require(actor: User, permission: str) -> None:
        """Vérifie une permission ; lève V3Error si le rôle ne l'a pas."""
        if not actor.can(permission):
            raise V3Error("Votre rôle ne vous autorise pas cette action.")

    @staticmethod
    def _page(limit, offset=0, *, default_limit=100, max_limit=500):
        """Pagination V5.5 validée ; erreur affichable, jamais un plantage."""
        try:
            return validate_pagination(limit, offset,
                                       default_limit=default_limit,
                                       max_limit=max_limit)
        except ValueError as exc:
            raise V3Error(f"Pagination invalide : {exc}") from exc

    def _paged_rows(self, sql, params, limit, offset, *,
                    default_limit=100, max_limit=500):
        """Page bornée (liste de dicts) + total, en 2 requêtes indexées."""
        limit, offset = self._page(limit, offset,
                                   default_limit=default_limit,
                                   max_limit=max_limit)
        result = self.db.paginated_query(sql, params, limit, offset,
                                         default_limit=default_limit,
                                         max_limit=max_limit)
        return [dict(r) for r in result["items"]], result["total"]

    def setting(self, key: str, default: str = "") -> str:
        """Lit un réglage en base ; renvoie le défaut si absent ou vide."""
        row = self.db.query_one("SELECT value FROM settings WHERE key = ?", (key,))
        return row["value"] if row and row["value"] else default

    def set_setting(self, actor: User, key: str, value: str) -> None:
        """Écrit un réglage en base (création ou remplacement)."""
        now = iso(utcnow())
        self.db.execute(
            "INSERT INTO settings(key, value, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET"
            " value = excluded.value, updated_at = excluded.updated_at,"
            " updated_by = excluded.updated_by",
            (key, value, now, actor.username))

    def _notify(self, title, body="", kind="info", link=""):
        """Envoie une notification si le module de contrôle est branché ;
        jamais bloquant."""
        if self.control is not None:
            try:
                self.control.notify(title, body, kind, link)
            except Exception:
                pass

    def _log_action(self, actor, kind, title, inverse: dict):
        """Consigne une action annulable (son inverse servira à undo_last)."""
        self.db.execute(
            "INSERT INTO action_log(kind, title, inverse, created_at, created_by)"
            " VALUES (?, ?, ?, ?, ?)",
            (kind, title, json.dumps(inverse, ensure_ascii=False),
             iso(utcnow()), actor.username))

    # =====================================================================
    # A. MÉMOIRE UNIFIÉE
    # =====================================================================
    @staticmethod
    def _visibilities(actor: User) -> tuple:
        """Visibilités de l'index selon les permissions (filtrage SQL)."""
        visibilities = ["public"]
        if actor.can("archives.confidential"):
            visibilities.append("confidential")
        if actor.can("intel.view"):
            visibilities.append("intel")
        return tuple(visibilities)

    def _memory_source_entries(self) -> list[dict]:
        """Entrées sources de l'index, TOUTES visibilités confondues.

        Le filtrage confidentiel/renseignement se fait à la lecture, en
        SQL, selon l'acteur — jamais en chargeant puis en triant en
        Python. Appelée uniquement quand l'index est marqué dirty.
        """
        entries = []
        for r in self.db.query(
                "SELECT id, title, body, status, decision_date, author,"
                " created_by FROM decisions WHERE deleted_at IS NULL"):
            entries.append(dict(
                kind="Décision", ref=r["id"], title=r["title"],
                body=r["body"], status=r["status"], date=r["decision_date"],
                link="/decisions", visibility="public",
                source=f"Registre des décisions, par {r['author'] or r['created_by']}"))
        for r in self.db.query(
                "SELECT id, title, content, status, category, created_by,"
                " updated_at FROM documents WHERE deleted_at IS NULL"):
            entries.append(dict(
                kind="Archive", ref=r["id"], title=r["title"],
                body=r["content"], status=r["status"],
                date=(r["updated_at"] or "")[:10], link="/archives",
                visibility=("confidential"
                            if r["category"] == CONFIDENTIAL_CATEGORY
                            else "public"),
                source=f"Archives {r['category']}, par {r['created_by']}"))
        for r in self.db.query(
                "SELECT id, name, rank, function, notes, updated_at"
                " FROM personnel WHERE status != 'Archivé'"):
            entries.append(dict(
                kind="Personnel", ref=r["id"], title=r["name"],
                body=f"{r['rank']} — {r['function']}. {r['notes']}",
                status="VALIDÉ", date=(r["updated_at"] or "")[:10],
                link="/personnel", visibility="public",
                source="Fiches du personnel impérial"))
        for r in self.db.query(
                "SELECT id, name, director, description, status, updated_at"
                " FROM departments ORDER BY position"):
            entries.append(dict(
                kind="Département", ref=r["id"], title=r["name"],
                body=f"Directeur : {r['director'] or 'non nommé'}. {r['description']}",
                status=r["status"], date=(r["updated_at"] or "")[:10],
                link="/departments", visibility="public",
                source="Départements impériaux"))
        for r in self.db.query(
                "SELECT number, name, facts, status, updated_at FROM reigns"
                " WHERE status != 'À VÉRIFIER'"
                " OR facts NOT LIKE 'Règne non documenté%'"):
            entries.append(dict(
                kind="Chronologie", ref=r["number"],
                title=f"{r['number']}e règne — {r['name']}",
                body=r["facts"], status=r["status"],
                date=(r["updated_at"] or "")[:10], link="/chronology",
                visibility="public",
                source="Chronologie des 150 règnes"))
        for table, kind, link, body_col, status_expr in (
                ("tasks", "Tâche", "/tasks", "notes", "status"),
                ("notes", "Note", "/notes", "body", "'EN COURS'"),
                ("journal_entries", "Chronique", "/journal", "body",
                 "'EN COURS'")):
            deleted = "" if table == "journal_entries" \
                else " WHERE deleted_at IS NULL"
            for r in self.db.query(
                    f"SELECT id, title, {body_col} AS body,"
                    f" {status_expr} AS status, created_at"
                    f" FROM {table}{deleted}"):
                entries.append(dict(
                    kind=kind, ref=r["id"], title=r["title"],
                    body=r["body"], status=r["status"],
                    date=(r["created_at"] or "")[:10], link=link,
                    visibility="public", source=f"{kind} impériale"))
        for r in self.db.query(
                "SELECT number, title, body, status, updated_at"
                " FROM constitution_articles"):
            entries.append(dict(
                kind="Constitution", ref=r["number"],
                title=f"Article {r['number']} — {r['title']}",
                body=r["body"], status=r["status"],
                date=(r["updated_at"] or "")[:10], link="/constitution",
                visibility="public", source="Constitution reconstituée"))
        for r in self.db.query(
                "SELECT id, subject, summary, evidence, status, updated_at"
                " FROM intel_dossiers"):
            entries.append(dict(
                kind="Renseignement", ref=r["id"], title=r["subject"],
                body=r["summary"] + " " + r["evidence"],
                status=r["status"], date=(r["updated_at"] or "")[:10],
                link="/intel", visibility="intel",
                source="Dossiers de renseignement"))
        return entries

    def _ensure_memory_index(self) -> dict:
        """Resynchronise l'index si une écriture source l'a marqué dirty.

        Construction + synchronisation dans une transaction : pas de
        fenêtre où une écriture concurrente serait perdue. Quand l'index
        est à jour, coût = une lecture d'état (1 ligne).
        """
        state = self.db.memory_index_state()
        if state["available"] and not state["dirty"]:
            return state
        with self.db.transaction():
            state = self.db.memory_index_state()
            if state["available"] and not state["dirty"]:
                return state
            if not state["available"]:
                self.db.ensure_v55_schema()
            result = self.db.sync_memory_index(
                self._memory_source_entries())
        # Checkpoint passif : les connexions suivantes ne relisent pas un
        # gros WAL. Best effort, jamais bloquant.
        try:
            self.db.query("PRAGMA wal_checkpoint(PASSIVE)")
        except Exception:
            pass
        return {**self.db.memory_index_state(), **result}

    def rebuild_memory_index(self, actor: User, ip: str = "") -> dict:
        """Reconstruction forcée de l'index mémoire (réparation guidée)."""
        self._require(actor, "system30.manage")
        with self.db.transaction():
            result = self.db.sync_memory_index(
                self._memory_source_entries())
            self.db.audit("memoire.index_reconstruit", actor.id,
                          actor.username,
                          f"Index mémoire reconstruit : {result['total']}"
                          f" entrée(s), {result['added_or_updated']}"
                          " modifiée(s).", ip)
        return {**result, "fts": self.db.memory_fts_available()}

    def knowledge_entries(self, actor: User, limit=None,
                          offset=0) -> list[dict]:
        """Entrées unifiées sourcées/datées/statutées, depuis l'index.

        limit=None : tout ce que l'acteur peut voir (compatibilité) ;
        sinon page bornée validée. Confidentiel et renseignement sont
        filtrés en SQL selon les permissions.
        """
        self._require(actor, "memory.view")
        self._ensure_memory_index()
        if limit is not None:
            limit, offset = self._page(limit, offset, default_limit=100,
                                       max_limit=1000)
        page = self.db.memory_entries_page(
            self._visibilities(actor), limit=limit, offset=offset)
        return [dict(r) for r in page["items"]]

    def knowledge_search(self, actor: User, query: str, limit: int = 8,
                         offset: int = 0) -> dict:
        """Recherche sourcée INDEXÉE (FTS5, repli LIKE borné) + contradictions.

        Plus aucun balayage linéaire Python : MATCH FTS5 sur texte
        pré-normalisé (accents ignorés), classement bm25 pondéré titre,
        bornes strictes (limit <= 50), total et moteur rapportés.
        """
        self._require(actor, "memory.view")
        query = _clean(query, 300)
        limit, offset = self._page(limit, offset, default_limit=8,
                                   max_limit=50)
        self._ensure_memory_index()
        visibilities = self._visibilities(actor)
        results, total, engine = [], 0, "aucun"
        tokens = _search_tokens(query) if query else []
        # Lectures regroupées sur une connexion (instantané cohérent).
        with self.db.transaction(immediate=False):
            if tokens:
                found = self.db.search_memory_index(
                    tokens, phrase=query, visibilities=visibilities,
                    limit=limit, offset=offset)
                total, engine = found["total"], found["engine"]
                for row in found["rows"]:
                    entry = dict(row)
                    entry.pop("_total", None)
                    entry["excerpt"] = re.sub(
                        r"\s+", " ", entry.get("body") or "")[:280]
                    entry["score"] = round(
                        float(entry.get("score") or 0), 3)
                    results.append(entry)
            counts = self.db.memory_counts(visibilities)
            contradictions = self.db.memory_contradictions(visibilities)
        return {"query": query, "results": results, "total": total,
                "limit": limit, "offset": offset, "engine": engine,
                "counts": counts, "contradictions": contradictions}

    def contradictions(self, actor: User, entries=None) -> list[dict]:
        """Même sujet, statuts divergents : signalé, jamais tranché en silence.

        Sans argument : calcul SQL indexé (GROUP BY titre normalisé).
        Avec `entries` (compatibilité) : calcul sur la liste fournie.
        """
        if entries is None:
            self._require(actor, "memory.view")
            self._ensure_memory_index()
            return self.db.memory_contradictions(
                self._visibilities(actor))
        by_title = {}
        for e in entries:
            by_title.setdefault(_norm(e["title"]), []).append(e)
        found = []
        for group in by_title.values():
            statuses = {e["status"] for e in group}
            if len(group) > 1 and len(statuses) > 1:
                found.append({
                    "subject": group[0]["title"],
                    "detail": "Statuts divergents dans la base unifiée : " +
                              ", ".join(sorted(statuses)) +
                              ". Arbitrage impérial requis, rien n'est tranché en silence."})
        return found

    def knowledge_context(self, actor: User, query: str) -> tuple[str, list]:
        """Contexte sourcé injecté au chat : mêmes infos des deux côtés."""
        found = self.knowledge_search(actor, query, limit=6)
        lines, sources = [], []
        for r in found["results"]:
            lines.append(f"[{r['kind']} · {r['status']} · {r['date']}] "
                         f"{r['title']} — {r['excerpt']} (source : {r['source']})")
            sources.append({"kind": r["kind"], "title": r["title"],
                            "status": r["status"], "date": r["date"],
                            "source": r["source"], "link": r["link"]})
        for c in found["contradictions"]:
            lines.append(f"[CONTRADICTION SIGNALÉE] {c['subject']} : {c['detail']}")
        return "\n".join(lines), sources

    # =====================================================================
    # A2. PONT IMPÉRIAL (export / import synchronisé, conflits arbitrés)
    # =====================================================================
    def bridge_folder(self) -> str:
        """Dossier d'échange du Pont (réglage, ou dossier « pont » à côté de la
        base)."""
        default = str(Path(self.db.path).parent / "pont") \
            if str(self.db.path) != ":memory:" else ""
        return self.setting("bridge_folder", default)

    def bridge_key(self, actor: User) -> str:
        """Clé HMAC partagée du Pont : générée localement, à transmettre
        une fois à l'Ordinateur Impérial externe par Sa Majesté. Sans elle,
        un tiers écrivant dans le dossier synchronisé ne peut pas signer."""
        self._require(actor, "bridge.manage")
        stored = self.setting("bridge_key")
        if not stored:
            import secrets as _secrets
            key = _secrets.token_hex(32)
            # V6.5 : scellée au repos (clé machine hors base) — une
            # copie de la base seule ne livre plus la clé du Pont.
            self.set_setting(actor, "bridge_key",
                             seal_field(self.db.path, "bridge_key", key))
            return key
        key = unseal_field(self.db.path, "bridge_key", stored)
        if key is None:
            raise V3Error(
                "Clé du Pont illisible : la clé machine"
                " (.imperium-machine-key, à côté de la base) est absente"
                " ou altérée. Restaurez-la avec le dossier data/ —"
                " aucune régénération silencieuse n'a été faite.")
        if not is_sealed(stored):
            # Migration douce sans perte : valeur héritée en clair
            # scellée en place à la première lecture authentifiée.
            self.set_setting(actor, "bridge_key",
                             seal_field(self.db.path, "bridge_key", key))
        return key

    def bridge_export_payload(self, actor: User) -> dict:
        """Construit le paquet d'export du Pont, haché et signé ; le
        confidentiel en est exclu."""
        self._require(actor, "bridge.manage")
        def rows(sql):
            """Aide locale : voir le contexte de la fonction englobante."""
            return [dict(r) for r in self.db.query(sql)]
        payload = {
            "format": BRIDGE_FORMAT, "version": __version__,
            "exported_at": iso(utcnow()), "exported_by": actor.username,
            "decisions": rows(
                "SELECT title, decision_date, body, status, author"
                " FROM decisions WHERE deleted_at IS NULL"),
            # Documents confidentiels exclus de l'export (V5) : ils ne
            # quittent jamais la machine via le dossier synchronisé.
            "documents": rows(
                "SELECT title, category, status, content FROM documents"
                " WHERE deleted_at IS NULL AND category != '"
                + CONFIDENTIAL_CATEGORY + "'"),
            "personnel": rows("SELECT name, function, rank, status, notes FROM personnel"),
            "departments": rows(
                "SELECT position, name, director, description, status"
                " FROM departments ORDER BY position"),
            "tasks": rows(
                "SELECT title, category, due_at, priority, status, notes"
                " FROM tasks WHERE deleted_at IS NULL"),
            "notes": rows("SELECT title, body, category FROM notes WHERE deleted_at IS NULL"),
            "journal": rows("SELECT day, title, body FROM journal_entries ORDER BY day"),
            "reigns": rows("SELECT number, name, facts, status FROM reigns"),
            "audit_recent": rows(
                "SELECT created_at, actor_username, event, details"
                " FROM audit_log WHERE details NOT LIKE '%Documents confidentiels%'"
                " ORDER BY id DESC LIMIT 200"),
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        payload["hash"] = hashlib.sha256(canonical.encode()).hexdigest()
        payload["signature"] = hmac.new(
            self.bridge_key(actor).encode(), canonical.encode(),
            hashlib.sha256).hexdigest()
        return payload

    def bridge_export(self, actor: User, ip: str = "") -> dict:
        """Exporte le Pont : paquet signé, fichier JSON dans le dossier si
        configuré, audit."""
        payload = self.bridge_export_payload(actor)
        folder = self.bridge_folder()
        path = ""
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            target = Path(folder) / f"imperium-export-{stamp}.json"
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                              encoding="utf-8")
            path = str(target)
        summary = (f"{len(payload['decisions'])} décisions, "
                   f"{len(payload['documents'])} documents, "
                   f"{len(payload['tasks'])} tâches, "
                   f"{len(payload['notes'])} notes, "
                   f"{len(payload['journal'])} jours de chronique.")
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO bridge_exchanges(direction, summary, payload_hash,"
                " created_at, created_by) VALUES ('export', ?, ?, ?, ?)",
                (summary, payload["hash"], iso(utcnow()), actor.username))
            self.db.audit("pont.export", actor.id, actor.username,
                          f"Export Pont Impérial : {summary} {path}", ip)
        return {"payload": payload, "path": path, "summary": summary,
                "json": json.dumps(payload, ensure_ascii=False, indent=1)}

    def bridge_import(self, actor: User, payload, ip: str = "") -> dict:
        """Importe un payload du Pont : ajouts, doublons ignorés, conflits
        présentés pour arbitrage (jamais d'écrasement silencieux)."""
        self._require(actor, "bridge.manage")
        if isinstance(payload, str):
            try:
                payload = loads_json_bounded(
                    payload, max_chars=BRIDGE_MAX_JSON_CHARS,
                    max_depth=BRIDGE_MAX_DEPTH)
            except (json.JSONDecodeError, Hardening60Error, ValueError) as exc:
                raise V3Error(
                    "Payload du Pont illisible ou hors bornes : JSON "
                    "invalide, trop volumineux ou trop imbriqué.") from exc
        if not isinstance(payload, dict) or payload.get("format") != BRIDGE_FORMAT:
            raise V3Error(f"Format inconnu : « {BRIDGE_FORMAT} » attendu "
                          "(voir docs/PONT_IMPERIAL.md).")
        # Bornes structurelles AVANT le hachage canonique (récursif), la
        # vérification de signature (bridge_key peut écrire la clé) et
        # toute écriture métier : refus en bloc, rien n'est importé.
        _validate_bridge_bounds(payload)
        claimed = payload.get("hash", "")
        if not isinstance(claimed, str) or len(claimed) > 128:
            raise V3Error("Import refusé : empreinte du Pont invalide.")
        check = {k: v for k, v in payload.items()
                 if k not in ("hash", "signature")}
        canonical = json.dumps(check, ensure_ascii=False, sort_keys=True)
        actual = hashlib.sha256(canonical.encode()).hexdigest()
        hash_ok = bool(claimed) and hmac.compare_digest(claimed, actual)
        if not hash_ok:
            raise V3Error(
                "Import refusé : empreinte du Pont absente ou invalide. "
                "Le fichier a été modifié ou ne vient pas du Pont Impérial.")
        signature = payload.get("signature", "")
        if not isinstance(signature, str) or len(signature) > 128:
            raise V3Error("Import refusé : signature du Pont invalide.")
        expected_sig = hmac.new(self.bridge_key(actor).encode(),
                                canonical.encode(), hashlib.sha256).hexdigest()
        if not signature or not hmac.compare_digest(signature, expected_sig):
            raise V3Error(
                "Import refusé : signature du Pont absente ou invalide. "
                "L'émetteur doit signer avec la clé partagée du Pont "
                "(visible sur la page Pont Impérial).")
        # Validation typée AVANT toute écriture (audit V5) : un payload
        # malformé est refusé en bloc, jamais importé à moitié.
        for section in ("decisions", "documents", "tasks", "notes",
                        "journal", "personnel", "departments", "reigns",
                        "audit_recent"):
            value = payload.get(section)
            if value is None:
                continue
            if not isinstance(value, list) or len(value) > 500:
                raise V3Error(
                    f"Import refusé : section « {section} » invalide.")
            for item in value:
                if not isinstance(item, dict):
                    raise V3Error(
                        "Import refusé : élément invalide dans "
                        f"« {section} ».")
                for field_value in item.values():
                    if field_value is not None and not isinstance(
                            field_value, (str, int, float, bool)):
                        raise V3Error(
                            "Import refusé : valeur invalide dans "
                            f"« {section} ».")
        added = duplicates = conflicts = 0
        now = iso(utcnow())
        # Transaction unique (V5.5) : un import qui échoue en cours de
        # route (date invalide, contrainte…) ne laisse RIEN derrière lui,
        # audit compris. Préchargement des titres existants : 5 requêtes
        # au lieu d'un SELECT par élément importé.
        with self.db.transaction():
            local_decisions = {}
            for row in self.db.query(
                    "SELECT title, body, status FROM decisions"
                    " WHERE deleted_at IS NULL ORDER BY id"):
                local_decisions.setdefault(_nocase_key(row["title"]),
                                           dict(row))
            local_documents = {}
            for row in self.db.query(
                    "SELECT title, content FROM documents"
                    " WHERE deleted_at IS NULL ORDER BY id"):
                local_documents.setdefault(_nocase_key(row["title"]),
                                           dict(row))
            local_tasks = {_nocase_key(r["title"]) for r in self.db.query(
                "SELECT title FROM tasks WHERE deleted_at IS NULL")}
            local_notes = {_nocase_key(r["title"]) for r in self.db.query(
                "SELECT title FROM notes WHERE deleted_at IS NULL")}
            local_journal = {r["day"]: r["body"] for r in self.db.query(
                "SELECT day, body FROM journal_entries")}

            def conflict(subject, local, remote):
                """Aide locale : voir le contexte de la fonction englobante."""
                nonlocal conflicts
                # str() : un payload signé peut contenir des nombres,
                # le découpage ne doit pas planter l'import entier.
                self.db.execute(
                    "INSERT INTO bridge_conflicts(subject, local_text,"
                    " remote_text, created_at) VALUES (?, ?, ?, ?)",
                    (str(subject)[:300], str(local or "")[:2000],
                     str(remote or "")[:2000], now))
                conflicts += 1

            for item in payload.get("decisions", [])[:500]:
                title = _clean(item.get("title", ""), 200)
                if not title:
                    continue
                local = local_decisions.get(_nocase_key(title))
                if local is None:
                    status = item.get("status") if item.get("status") in (
                        "VALIDÉ", "EN COURS", "PROPOSÉ", "À VÉRIFIER",
                        "ARCHIVÉ") else "PROPOSÉ"
                    self.empire.create_decision(
                        actor, title, item.get("decision_date") or now[:10],
                        item.get("body", ""), status,
                        item.get("author", "Pont Impérial"), ip)
                    local_decisions[_nocase_key(title)] = {
                        "title": title, "body": item.get("body", ""),
                        "status": status}
                    added += 1
                elif (local["body"] or "") == (item.get("body") or "") and \
                        local["status"] == item.get("status"):
                    duplicates += 1
                else:
                    conflict(f"Décision « {title} »",
                             f"[{local['status']}] {local['body']}",
                             f"[{item.get('status')}] {item.get('body', '')}")
            for item in payload.get("documents", [])[:500]:
                title = _clean(item.get("title", ""), 200)
                if not title:
                    continue
                local = local_documents.get(_nocase_key(title))
                if local is None:
                    category = item.get("category") \
                        if item.get("category") in ARCHIVE_CATEGORIES \
                        else classify_document(title, item.get("content", ""))
                    status = item.get("status") if item.get("status") in (
                        "VALIDÉ", "EN COURS", "PROPOSÉ", "À VÉRIFIER",
                        "ARCHIVÉ") else "PROPOSÉ"
                    self.empire.create_document(
                        actor, title, category, status,
                        item.get("content", ""), ip)
                    local_documents[_nocase_key(title)] = {
                        "title": title, "content": item.get("content", "")}
                    added += 1
                elif (local["content"] or "") == (item.get("content") or ""):
                    duplicates += 1
                else:
                    conflict(f"Document « {title} »", local["content"],
                             item.get("content", ""))
            for item in payload.get("tasks", [])[:500]:
                title = _clean(item.get("title", ""), 200)
                if not title:
                    continue
                if _nocase_key(title) in local_tasks:
                    duplicates += 1
                else:
                    self.create_task(
                        actor, title, item.get("category", "Empire"),
                        item.get("due_at") or "",
                        item.get("priority", "Normale"),
                        item.get("notes", ""), ip)
                    local_tasks.add(_nocase_key(title))
                    added += 1
            for item in payload.get("notes", [])[:500]:
                title = _clean(item.get("title", ""), 200)
                if not title:
                    continue
                if _nocase_key(title) in local_notes:
                    duplicates += 1
                else:
                    self.create_note(actor, title, item.get("body", ""),
                                     item.get("category", "Pont Impérial"),
                                     ip)
                    local_notes.add(_nocase_key(title))
                    added += 1
            for item in payload.get("journal", [])[:400]:
                day = _clean(item.get("day", ""), 10)
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day or ""):
                    continue
                if day not in local_journal:
                    self.db.execute(
                        "INSERT INTO journal_entries(day, title, body,"
                        " created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                        (day, _clean(item.get("title", ""), 200)
                         or f"Chronique du {day}",
                         str(item.get("body") or "")[:20000], now, now))
                    local_journal[day] = str(item.get("body") or "")
                    added += 1
                elif local_journal[day] == item.get("body", ""):
                    duplicates += 1
                else:
                    conflict(f"Chronique du {day}", local_journal[day],
                             item.get("body", ""))
            summary = (f"Import Pont : {added} ajout(s), {duplicates}"
                       f" doublon(s) ignoré(s), {conflicts} conflit(s) à"
                       " arbitrer. Empreinte et signature vérifiées.")
            self.db.execute(
                "INSERT INTO bridge_exchanges(direction, summary,"
                " payload_hash, created_at, created_by)"
                " VALUES ('import', ?, ?, ?, ?)",
                (summary, claimed, now, actor.username))
            self.db.audit("pont.import", actor.id, actor.username, summary,
                          ip)
        if conflicts:
            self._notify("Conflits du Pont Impérial à arbitrer",
                         summary, "alerte", "/bridge")
        return {"added": added, "duplicates": duplicates,
                "conflicts": conflicts, "hash_ok": hash_ok,
                "summary": summary}

    def bridge_import_folder(self, actor: User, ip: str = "") -> dict:
        """Importe tous les JSON du dossier du Pont ; un fichier fautif est
        refusé sans avorter le lot."""
        folder = self.bridge_folder()
        if not folder or not Path(folder).is_dir():
            raise V3Error("Dossier du Pont introuvable : configurez-le d'abord.")
        files = sorted(Path(folder).glob("*.json"))[:50]
        if not files:
            raise V3Error("Aucun fichier JSON dans le dossier du Pont.")
        total = {"added": 0, "duplicates": 0, "conflicts": 0, "files": 0,
                 "refused": 0}
        for file in files:
            try:
                if file.is_symlink() or file.stat().st_size > 5_000_000:
                    total["refused"] += 1
                    continue
                result = self.bridge_import(
                    actor, file.read_text(encoding="utf-8",
                                          errors="replace"), ip)
            except (OSError, V3Error):
                # Un fichier fautif n'avorte plus tout le lot.
                total["refused"] += 1
                continue
            for key in ("added", "duplicates", "conflicts"):
                total[key] += result[key]
            total["files"] += 1
        total["summary"] = (f"{total['files']} fichier(s) du Pont importé(s) : "
                            f"{total['added']} ajout(s), {total['duplicates']} "
                            f"doublon(s), {total['conflicts']} conflit(s).")
        return total

    def bridge_state(self, actor: User, limit: int = 20, offset: int = 0,
                     conflicts_limit: int = 200) -> dict:
        """État du Pont pour la page : dossier, clé, échanges et conflits en
        attente."""
        self._require(actor, "bridge.manage")
        exchanges, exchanges_total = self._paged_rows(
            "SELECT * FROM bridge_exchanges ORDER BY id DESC",
            (), limit, offset, default_limit=20)
        conflicts, conflicts_total = self._paged_rows(
            "SELECT * FROM bridge_conflicts WHERE status = 'En attente'"
            " ORDER BY id DESC", (), conflicts_limit, 0,
            default_limit=200)
        last = {row["direction"]: row["created_at"] for row in self.db.query(
            "SELECT direction, MAX(created_at) AS created_at"
            " FROM bridge_exchanges GROUP BY direction")}
        return {"folder": self.bridge_folder(),
                "bridge_key": self.bridge_key(actor),
                "exchanges": exchanges, "exchanges_total": exchanges_total,
                "conflicts": conflicts, "conflicts_total": conflicts_total,
                "last_export": last.get("export"),
                "last_import": last.get("import"), "export_json": ""}

    def resolve_conflict(self, actor: User, conflict_id: int, choice: str,
                         ip: str = "") -> None:
        """Arbitre un conflit du Pont (local conservé ou distant retenu en note
        tracée)."""
        self._require(actor, "bridge.manage")
        row = self.db.query_one(
            "SELECT * FROM bridge_conflicts WHERE id = ? AND status = 'En attente'",
            (conflict_id,))
        if row is None:
            raise V3Error("Conflit introuvable ou déjà arbitré.")
        if choice not in ("local", "remote"):
            raise V3Error("Choix d'arbitrage invalide (local ou distant).")
        # L'arbitrage est consigné ; l'application du texte distant aux
        # registres se fait par les modules concernés, tracée ici.
        status = "Local conservé" if choice == "local" else "Distant appliqué"
        with self.db.transaction():
            self.db.execute(
                "UPDATE bridge_conflicts SET status = ?, resolved_at = ?,"
                " resolved_by = ? WHERE id = ?",
                (status, iso(utcnow()), actor.username, conflict_id))
            if choice == "remote":
                self.create_note(actor, f"Arbitrage Pont — {row['subject']}",
                                 "Version distante retenue par arbitrage impérial :\n"
                                 + row["remote_text"], "Pont Impérial", ip)
            self.db.audit("pont.conflit_arbitre", actor.id, actor.username,
                          f"Conflit « {row['subject']} » : {status}.", ip)

    # =====================================================================
    # A3. JOURNAL DE BORD / CHRONIQUE DU RÈGNE
    # =====================================================================
    def generate_journal(self, actor: User, day: str = "", ip: str = "") -> dict:
        # Écriture depuis l'audit complet : réservée aux gestionnaires (V5).
        """Génère la chronique d'un jour depuis le journal d'audit et
        l'enregistre."""
        self._require(actor, "journal.manage")
        day = _clean(day, 10) or date.today().isoformat()
        try:
            day = date.fromisoformat(day).isoformat()
        except ValueError:
            raise V3Error("Jour invalide : format attendu AAAA-MM-JJ.")
        events = self.db.query(
            "SELECT created_at, actor_username, event, details FROM audit_log"
            " WHERE substr(created_at, 1, 10) = ? ORDER BY id", (day,))
        lines = [f"Chronique du {day} — générée depuis le journal d'audit "
                 f"({len(events)} événement(s))."]
        for e in events:
            lines.append(f"- {e['created_at'][11:19]} · {e['event']} · "
                         f"{e['details']}")
        if not events:
            lines.append("- Journée calme : aucun événement journalisé.")
        body = "\n".join(lines)
        now = iso(utcnow())
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO journal_entries(day, title, body, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT(day) DO UPDATE SET"
                " body = excluded.body, updated_at = excluded.updated_at",
                (day, f"Chronique du règne — {day}", body, now, now))
            self.db.audit("journal.genere", actor.id, actor.username,
                          f"Chronique du {day} générée ({len(events)} événements).", ip)
        return {"day": day, "body": body, "events": len(events)}

    def list_journal(self, actor: User, limit: int = 60, offset: int = 0):
        """Chroniques du règne, de la plus récente à la plus ancienne (page
        bornée)."""
        self._require(actor, "journal.view")
        limit, offset = self._page(limit, offset, default_limit=60)
        return [dict(r) for r in self.db.query(
            "SELECT * FROM journal_entries ORDER BY day DESC"
            " LIMIT ? OFFSET ?", (limit, offset))]

    # =====================================================================
    # B. LES SIX GARDIENS + SALLE DU CONSEIL
    # =====================================================================
    def guardians_state(self, actor: User, limit: int = 40,
                        offset: int = 0) -> dict:
        """Les six Gardiens et leurs missions, avec le nombre de missions en
        attente."""
        self._require(actor, "guardians.view")
        # Une requête GROUP BY au lieu d'un COUNT par Gardien (N+1).
        open_counts = {row["guardian"]: row["n"] for row in self.db.query(
            "SELECT guardian, COUNT(*) AS n FROM guardian_missions"
            " WHERE status = 'En attente' GROUP BY guardian")}
        guardians = [{"code": code, "name": name, "service": service,
                      "domain": domain,
                      "missions_open": open_counts.get(code, 0)}
                     for code, name, service, domain in GUARDIANS]
        missions, missions_total = self._paged_rows(
            "SELECT * FROM guardian_missions ORDER BY id DESC",
            (), limit, offset, default_limit=40)
        return {"guardians": guardians, "missions": missions,
                "missions_total": missions_total}

    def create_mission(self, actor: User, guardian: str, title: str,
                       detail: str = "", ip: str = "") -> int:
        """Crée une mission pour un Gardien (G-001 à G-006) et la journalise."""
        self._require(actor, "guardians.manage")
        if guardian not in {g[0] for g in GUARDIANS}:
            raise V3Error("Gardien inconnu (G-001 à G-006).")
        title = _clean(title, 200)
        if not title:
            raise V3Error("Titre de mission requis.")
        with self.db.transaction():
            mid = self.db.execute(
                "INSERT INTO guardian_missions(guardian, title, detail, created_at,"
                " created_by) VALUES (?, ?, ?, ?, ?)",
                (guardian, title, _clean(detail, 4000), iso(utcnow()),
                 actor.username))
            self.db.audit("gardien.mission", actor.id, actor.username,
                          f"Mission {guardian} : {title}", ip)
            return mid

    def run_mission(self, actor: User, mission_id: int, ip: str = "") -> dict:
        """Exécute via Ollama local ; sans liaison, mission en attente étiquetée."""
        self._require(actor, "guardians.manage")
        row = self.db.query_one(
            "SELECT * FROM guardian_missions WHERE id = ?", (mission_id,))
        if row is None:
            raise V3Error("Mission introuvable.")
        guardian = next(g for g in GUARDIANS if g[0] == row["guardian"])
        context, _sources = self.knowledge_context(actor, row["title"])
        prompt = (f"Mission : {row['title']}\nDétail : {row['detail']}\n"
                  f"Base de connaissance (citer les sources) :\n{context}")
        system = (f"Tu es {guardian[1]} ({guardian[0]}), {guardian[2]}, sous "
                  f"l'Ordinateur Impérial 7874. Domaine : {guardian[3]} "
                  "Réponds en français, vouvoiement, précis, statuts "
                  "VALIDÉ/PROPOSÉ/À VÉRIFIER, ne rien inventer.")
        try:
            if self.assistant is None:
                raise V3Error("Liaison Ollama non configurée.")
            result = self.assistant.complete(prompt, system, kind="redaction")
            status, source = "Terminée", "ollama"
        except Exception:
            result = ("En attente de liaison NOVA OS : le modèle local Ollama "
                      "ne répond pas. Mission conservée, non exécutée — "
                      "relancez-la quand Ollama tourne. Aucun résultat simulé.")
            status, source = "En attente", "systeme"
        with self.db.transaction():
            self.db.execute(
                "UPDATE guardian_missions SET status = ?, result = ?,"
                " source = ?, completed_at = ? WHERE id = ?",
                (status, result[:20000], source,
                 iso(utcnow()) if status == "Terminée" else None, mission_id))
            self.db.audit("gardien.mission_executee", actor.id,
                          actor.username,
                          f"Mission {row['guardian']} « {row['title']} » :"
                          f" {status} (source {source}).", ip)
        return {"status": status, "result": result, "source": source}

    def council_ask(self, actor: User, question: str, ip: str = "") -> int:
        """Pose une question au Conseil : un avis par Gardien via Ollama, ou
        attente honnête."""
        self._require(actor, "council.manage")
        question = _clean(question, 1000)
        if not question:
            raise V3Error("Question au Conseil requise.")
        context, _ = self.knowledge_context(actor, question)
        opinions = []
        for code, name, service, domain in GUARDIANS:
            try:
                if self.assistant is None:
                    raise V3Error("sans liaison")
                opinion = self.assistant.complete(
                    f"Question impériale : {question}\nBase de connaissance :\n{context}",
                    f"Tu es {name} ({code}), {service}. Domaine : {domain} "
                    "Avis bref en français, vouvoiement, ne rien inventer.",
                    kind="rapide", timeout=60)
                source = "ollama"
            except Exception:
                opinion = ("Avis en attente de liaison NOVA OS (modèle local "
                           "indisponible) — aucun avis simulé.")
                source = "systeme"
            opinions.append({"guardian": code, "name": name,
                             "opinion": opinion[:4000], "source": source})
        real = [o for o in opinions if o["source"] == "ollama"]
        synthesis = ("Synthèse de 7874 : " + (
            f"{len(real)} avis de Gardiens recueillis via le modèle local ; "
            "à Sa Majesté de trancher." if real else
            "aucun avis recueilli, liaison NOVA OS indisponible ; "
            "question conservée pour le prochain Conseil."))
        with self.db.transaction():
            sid = self.db.execute(
                "INSERT INTO council_sessions(question, opinions, synthesis,"
                " created_at, created_by) VALUES (?, ?, ?, ?, ?)",
                (question, json.dumps(opinions, ensure_ascii=False),
                 synthesis, iso(utcnow()), actor.username))
            self.db.audit("conseil.question", actor.id, actor.username,
                          f"Conseil consulté : {question[:120]}", ip)
            return sid

    def council_state(self, actor: User, limit: int = 20,
                      offset: int = 0) -> dict:
        """Sessions du Conseil récentes, avis décodés (page bornée)."""
        self._require(actor, "council.view")
        limit, offset = self._page(limit, offset, default_limit=20)
        sessions = []
        for r in self.db.query(
                "SELECT * FROM council_sessions ORDER BY id DESC"
                " LIMIT ? OFFSET ?", (limit, offset)):
            item = dict(r)
            try:
                item["opinions"] = json.loads(item["opinions"] or "[]")
            except json.JSONDecodeError:
                item["opinions"] = []
            sessions.append(item)
        return {"sessions": sessions}

    def council_decide(self, actor: User, session_id: int, decision: str,
                       ip: str = "") -> None:
        """Enregistre la décision impériale d'une session et l'inscrit au
        registre (une seule fois)."""
        self._require(actor, "council.manage")
        decision = _clean(decision, 2000)
        if not decision:
            raise V3Error("Décision impériale requise.")
        row = self.db.query_one(
            "SELECT * FROM council_sessions WHERE id = ?", (session_id,))
        if row is None:
            raise V3Error("Session du Conseil introuvable.")
        if row["decided_at"]:
            # Sans ce garde, chaque nouvel appel inscrivait une
            # décision VALIDÉE supplémentaire au registre.
            raise V3Error("Session du Conseil déjà tranchée.")
        with self.db.transaction():
            self.db.execute(
                "UPDATE council_sessions SET decision = ?, decided_at = ?"
                " WHERE id = ?",
                (decision, iso(utcnow()), session_id))
            self.empire.create_decision(
                actor, f"Conseil — {row['question'][:120]}",
                date.today().isoformat(),
                f"Question : {row['question']}\nDécision impériale : {decision}",
                "VALIDÉ", "Salle du Conseil", ip)
            self.db.audit("conseil.decision", actor.id, actor.username,
                          f"Décision du Conseil enregistrée (session {session_id}).",
                          ip)

    # =====================================================================
    # C. 7874 AGIT — actions préparées, validation impériale obligatoire
    # =====================================================================
    ACTION_KINDS = ("decision", "archive", "decret", "nomination", "tache",
                    "rappel", "vote", "note")

    def propose_action(self, actor: User, kind: str, title: str,
                       payload: dict, ip: str = "") -> int:
        """Prépare une action de 7874 en attente de validation impériale ; rien
        n'est exécuté."""
        self._require(actor, "actions.manage")
        if kind not in self.ACTION_KINDS:
            raise V3Error("Type d'action préparée inconnu.")
        title = _clean(title, 200)
        if not title:
            raise V3Error("Titre d'action requis.")
        with self.db.transaction():
            aid = self.db.execute(
                "INSERT INTO pending_actions(kind, title, payload, created_at,"
                " created_by) VALUES (?, ?, ?, ?, ?)",
                (kind, title, json.dumps(payload, ensure_ascii=False),
                 iso(utcnow()), actor.username))
            self.db.audit("action.preparee", actor.id, actor.username,
                          f"Action préparée ({kind}) : {title}", ip)
        self._notify("Action préparée par 7874 en attente de validation",
                     title, "action", "/actions")
        return aid

    def propose_from_chat(self, actor: User, message: str,
                          ip: str = "") -> dict | None:
        """Détecte une demande d'action dans le chat et la prépare.

        Rien n'est exécuté : l'action attend la validation impériale.
        """
        if not actor.can("actions.manage"):
            return None
        patterns = [
            ("decision",
             r"(?:cr[eé]e|enregistre|ajoute)(?:-moi)?"
             r" (?:une )?d[eé]cision\s*[:\-]?\s*(.+)"),
            ("tache", r"(?:cr[eé]e|ajoute)(?:-moi)? (?:une )?t[aâ]che\s*[:\-]?\s*(.+)"),
            ("rappel", r"rappelle-moi (?:de |d')?(.+)"),
            ("note", r"(?:note|m[eé]morise)\s*[:\-]?\s*(.+)"),
            ("vote", r"(?:lance|cr[eé]e|ouvre)(?:-moi)? (?:un )?vote\s*[:\-]?\s*(.+)"),
            ("decret", r"(?:pr[eé]pare|r[eé]dige)(?:-moi)? (?:un )?d[eé]cret\s*[:\-]?\s*(.+)"),
            ("archive", r"archive\s*[:\-]?\s*(.+)"),
        ]
        for kind, pattern in patterns:
            m = re.search(pattern, message, re.I)
            if m:
                title = m.group(1).strip(" .")[:200]
                if len(title) < 3:
                    continue
                deadline = detect_deadline(message)
                payload = {"title": title, "body": message,
                           "due_at": deadline or ""}
                aid = self.propose_action(
                    actor, kind, f"{kind.capitalize()} : {title}", payload, ip)
                return {"id": aid, "kind": kind, "title": title}
        return None

    def list_actions(self, actor: User, limit: int = 40,
                     offset: int = 0) -> dict:
        """Actions préparées et leur état (page bornée)."""
        self._require(actor, "actions.manage")
        rows, total = self._paged_rows(
            "SELECT * FROM pending_actions ORDER BY id DESC",
            (), limit, offset, default_limit=40)
        for item in rows:
            item["payload_text"] = item["payload"]
        return {"actions": rows, "total": total}

    def decide_action(self, actor: User, action_id: int, approve: bool,
                      ip: str = "") -> dict:
        """Valide (exécute sous savepoint) ou rejette une action préparée ;
        échec consigné, jamais masqué."""
        self._require(actor, "actions.manage")
        row = self.db.query_one(
            "SELECT * FROM pending_actions WHERE id = ? AND status = 'En attente'",
            (action_id,))
        if row is None:
            raise V3Error("Action introuvable ou déjà tranchée.")
        if not approve:
            with self.db.transaction():
                self.db.execute(
                    "UPDATE pending_actions SET status = 'Rejetée',"
                    " decided_at = ?, decided_by = ? WHERE id = ?",
                    (iso(utcnow()), actor.username, action_id))
                self.db.audit("action.rejetee", actor.id, actor.username,
                              f"Action rejetée : {row['title']}", ip)
            return {"status": "Rejetée"}
        try:
            payload = json.loads(row["payload"] or "{}")
        except json.JSONDecodeError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        title = payload.get("title") or row["title"]
        body = payload.get("body", "")
        result = ""
        status = "Exécutée"
        # Exécution sous savepoint (V5.5) : un échec annule toute écriture
        # partielle de l'exécution ; statut + audit restent atomiques.
        with self.db.transaction():
            try:
                with self.db.transaction():
                    if row["kind"] == "decision":
                        self.empire.create_decision(
                            actor, title, date.today().isoformat(), body,
                            "VALIDÉ", "7874 (validé par Sa Majesté)", ip)
                        result = "Décision inscrite au registre (VALIDÉ)."
                    elif row["kind"] in ("tache", "rappel"):
                        self.create_task(actor, title, "Empire",
                                         payload.get("due_at", ""),
                                         "Normale", body, ip)
                        result = "Tâche créée au Bureau de l'Empereur."
                    elif row["kind"] == "note":
                        self.create_note(actor, title, body, "7874", ip)
                        result = "Note enregistrée."
                    elif row["kind"] == "archive":
                        category = classify_document(title, body)
                        self.empire.create_document(
                            actor, title, category, "PROPOSÉ", body, ip)
                        result = f"Document archivé en {category} (PROPOSÉ)."
                    elif row["kind"] == "decret":
                        if self.control is None:
                            raise V3Error(
                                "Module documents officiels indisponible.")
                        doc = self.control.create_official(
                            actor, "decret", title, "", body, ip)
                        result = f"Décret {doc['number']} émis et scellé."
                    elif row["kind"] == "nomination":
                        if self.control is None:
                            raise V3Error("Module nominations indisponible.")
                        doc = self.control.nominate(
                            actor, payload.get("name", title),
                            payload.get("rank", "Agent impérial"),
                            payload.get("function", ""), None, "", ip)
                        result = ("Nomination scellée : "
                                  f"{doc['official']['number']}.")
                    elif row["kind"] == "vote":
                        if self.control is None:
                            raise V3Error("Module vote mondial indisponible.")
                        options = payload.get("options") or ["Pour", "Contre"]
                        self.control.create_poll(
                            actor, title, body, options, False, "", ip)
                        result = "Vote mondial ouvert."
            except Exception as exc:
                status, result = "Échouée", str(exc)
            self.db.execute(
                "UPDATE pending_actions SET status = ?, result = ?,"
                " decided_at = ?, decided_by = ? WHERE id = ?",
                (status, result, iso(utcnow()), actor.username, action_id))
            self.db.audit("action.validee", actor.id, actor.username,
                          f"Action {status.lower()} : {row['title']}"
                          f" — {result}", ip)
        return {"status": status, "result": result}

    # =====================================================================
    # D. UTILE AU QUOTIDIEN — tâches, notes, boîte de réception, import
    # =====================================================================
    def create_task(self, actor, title, category="Empire", due_at="",
                    priority="Normale", notes="", ip="") -> int:
        """Crée une tâche du Bureau de l'Empereur, échéance réelle vérifiée,
        action annulable."""
        self._require(actor, "tasks.manage")
        title = _clean(title, 200)
        if not title:
            raise V3Error("Titre de tâche requis.")
        if priority not in ("Basse", "Normale", "Haute", "Impériale"):
            priority = "Normale"
        due = _clean(due_at, 20) or None
        if due:
            try:
                due = date.fromisoformat(due).isoformat()
            except ValueError:
                raise V3Error("Échéance invalide (AAAA-MM-JJ).")
        now = iso(utcnow())
        with self.db.transaction():
            tid = self.db.execute(
                "INSERT INTO tasks(title, category, due_at, priority, notes,"
                " created_at, created_by, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (title, _clean(category, 60) or "Empire", due, priority,
                 _clean(notes, 4000), now, actor.username, now))
            self._log_action(actor, "tache.creee", title,
                             {"undo": "delete_task", "id": tid})
            self.db.audit("tache.creee", actor.id, actor.username,
                          f"Tâche : {title}"
                          + (f" (échéance {due})" if due else ""), ip)
            return tid

    def tasks_state(self, actor, limit: int = 500, offset: int = 0) -> dict:
        """Tâches visibles (page bornée), catégories et nombre de retards
        calculé en SQL."""
        self._require(actor, "tasks.view")
        self._remind_due_tasks(actor)
        tasks, total = self._paged_rows(
            "SELECT * FROM tasks WHERE deleted_at IS NULL"
            " ORDER BY CASE status WHEN 'Terminée' THEN 1 ELSE 0 END,"
            " due_at IS NULL, due_at, id DESC",
            (), limit, offset, default_limit=500)
        # Retard calculé en SQL sur tout l'ensemble, pas sur la page.
        overdue = self.db.count(
            "SELECT COUNT(*) FROM tasks WHERE deleted_at IS NULL"
            " AND due_at IS NOT NULL AND due_at < ?"
            " AND status != 'Terminée'", (date.today().isoformat(),))
        return {"tasks": tasks, "total": total,
                "categories": list(TASK_CATEGORIES), "overdue": overdue}

    def _remind_due_tasks(self, actor) -> None:
        """Relances : notification unique par tâche échue ou du jour."""
        today = date.today().isoformat()
        rows = self.db.query(
            "SELECT * FROM tasks WHERE deleted_at IS NULL AND status != 'Terminée'"
            " AND due_at IS NOT NULL AND due_at <= ? AND reminded_at IS NULL",
            (today,))
        for r in rows:
            self._notify("Échéance impériale", f"{r['title']} — {r['due_at']}",
                         "rappel", "/tasks")
        if rows:
            # Un seul UPDATE borné au lieu d'un par tâche (N+1).
            now = iso(utcnow())
            ids = [r["id"] for r in rows]
            with self.db.transaction():
                for start in range(0, len(ids), 500):
                    chunk = ids[start:start + 500]
                    marks = ",".join("?" * len(chunk))
                    self.db.execute(
                        "UPDATE tasks SET reminded_at = ?"
                        f" WHERE id IN ({marks})", (now, *chunk))

    def complete_task(self, actor, task_id, ip="") -> None:
        """Marque une tâche terminée ; annulable via undo_last."""
        self._require(actor, "tasks.manage")
        row = self.db.query_one("SELECT * FROM tasks WHERE id = ?", (task_id,))
        if row is None:
            raise V3Error("Tâche introuvable.")
        with self.db.transaction():
            self.db.execute(
                "UPDATE tasks SET status = 'Terminée', updated_at = ?"
                " WHERE id = ?", (iso(utcnow()), task_id))
            self._log_action(actor, "tache.terminee", row["title"],
                             {"undo": "reopen_task", "id": task_id})
            self.db.audit("tache.terminee", actor.id, actor.username,
                          f"Tâche terminée : {row['title']}", ip)

    def delete_task(self, actor, task_id, ip="") -> None:
        """Met une tâche à la corbeille (suppression douce, restaurable)."""
        self._require(actor, "tasks.manage")
        self._trash(actor, "tache", task_id, ip)

    def create_note(self, actor, title, body="", category="Note", ip="") -> int:
        """Crée une note ; titre déduit du début du texte s'il est absent."""
        self._require(actor, "notes.manage")
        title = _clean(title, 200) or _clean(body, 60) or "Note sans titre"
        now = iso(utcnow())
        with self.db.transaction():
            nid = self.db.execute(
                "INSERT INTO notes(title, body, category, created_at,"
                " created_by, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (title, _clean(body, 20000), _clean(category, 60) or "Note",
                 now, actor.username, now))
            self._log_action(actor, "note.creee", title,
                             {"undo": "delete_note", "id": nid})
            self.db.audit("note.creee", actor.id, actor.username,
                          f"Note : {title}", ip)
            return nid

    def notes_state(self, actor, limit: int = 500, offset: int = 0) -> dict:
        """Notes visibles, plus récentes d'abord (page bornée)."""
        self._require(actor, "notes.view")
        notes, total = self._paged_rows(
            "SELECT * FROM notes WHERE deleted_at IS NULL ORDER BY id DESC",
            (), limit, offset, default_limit=500)
        return {"notes": notes, "total": total}

    def summarize(self, actor, text: str) -> dict:
        """Résumé automatique : modèle local si dispo, sinon extractif étiqueté."""
        text = (text or "")[:30000]
        if self.assistant is not None and len(text) > 600:
            try:
                reply = self.assistant.complete(
                    "Résume ce document en trois lignes en français, "
                    "fidèlement, sans rien ajouter :\n\n" + text,
                    "Tu es l'Ordinateur Impérial 7874.", kind="rapide",
                    timeout=60)
                return {"summary": reply[:1200], "source": "ollama"}
            except Exception:
                pass
        return {"summary": extractive_summary(text), "source": "extractif"}

    def inbox_add(self, actor, kind, title, content="", filename="",
                  data: bytes | None = None, ip="") -> int:
        """Dépose un élément en boîte de réception : texte extrait, résumé et
        échéance détectés."""
        self._require(actor, "inbox.manage")
        title = _clean(title, 200) or _clean(filename, 200) or "Dépôt sans titre"
        extract_note = ""
        if data is not None:
            lower = (filename or "").lower()
            if lower.endswith(".pdf"):
                content, extract_note = extract_pdf_text(data)
                kind = "pdf"
            elif lower.endswith((".txt", ".md", ".csv", ".json")):
                content = data.decode("utf-8", "replace")[:60000]
                extract_note = "Texte lu directement du fichier."
                kind = "fichier"
            elif lower.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
                content = ""
                extract_note = ("Image déposée : analyse via l'Atelier 7874 "
                                "(modèle vision local si installé).")
                kind = "image"
            else:
                content = ""
                extract_note = ("Format non lisible en bibliothèque standard : "
                                "déposé tel quel, non analysé.")
                kind = "fichier"
        content = (content or "")[:60000]
        summary = self.summarize(actor, content)["summary"] if content else ""
        deadline = detect_deadline(content) or detect_deadline(title)
        with self.db.transaction():
            iid = self.db.execute(
                "INSERT INTO inbox_items(kind, title, content, summary,"
                " extract_note, deadline, created_at, created_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (kind, title, content, summary, extract_note, deadline,
                 iso(utcnow()), actor.username))
            self.db.audit("reception.depot", actor.id, actor.username,
                          f"Dépôt boîte de réception ({kind}) : {title}"
                          + (f", échéance détectée {deadline}"
                             if deadline else ""), ip)
        if deadline:
            self._notify("Échéance détectée dans un dépôt",
                         f"{title} — {deadline}", "rappel", "/inbox")
        return iid

    def inbox_state(self, actor, limit: int = 500, offset: int = 0) -> dict:
        """Dépôts de la boîte de réception (page bornée, sans le contenu
        complet)."""
        self._require(actor, "inbox.view")
        items, total = self._paged_rows(
            "SELECT id, kind, title, summary, extract_note, deadline, status,"
            " document_id, created_at FROM inbox_items ORDER BY id DESC",
            (), limit, offset, default_limit=500)
        return {"items": items, "total": total}

    def inbox_archive(self, actor, item_id, ip="") -> dict:
        """Classe un dépôt dans les archives (catégorie déduite) ; une seule
        fois par dépôt."""
        self._require(actor, "inbox.manage")
        row = self.db.query_one(
            "SELECT * FROM inbox_items WHERE id = ?", (item_id,))
        if row is None:
            raise V3Error("Dépôt introuvable.")
        if row["status"] == "Classé" or row["document_id"]:
            raise V3Error("Dépôt déjà classé dans les archives.")
        category = classify_document(row["title"], row["content"])
        with self.db.transaction():
            doc = self.empire.create_document(
                actor, row["title"], category, "PROPOSÉ",
                row["content"] or row["summary"], ip)
            self.db.execute(
                "UPDATE inbox_items SET status = 'Classé', document_id = ?"
                " WHERE id = ?", (doc["id"], item_id))
            self.db.audit("reception.classe", actor.id, actor.username,
                          f"Dépôt classé en {category} : {row['title']}", ip)
            return {"category": category, "document_id": doc["id"]}

    def inbox_reminder(self, actor, item_id, ip="") -> int:
        """Crée une tâche de rappel à partir de l'échéance détectée d'un dépôt."""
        self._require(actor, "inbox.manage")
        row = self.db.query_one(
            "SELECT * FROM inbox_items WHERE id = ?", (item_id,))
        if row is None:
            raise V3Error("Dépôt introuvable.")
        return self.create_task(
            actor, f"Échéance : {row['title']}", "Empire",
            row["deadline"] or "", "Haute", row["summary"], ip)

    def import_documents(self, actor, documents: list, ip="") -> dict:
        """Import en masse : classement auto, dédoublonnage par hachage.

        V5.5 : hachages existants préchargés (1 requête, plus de SELECT
        par document), chaque document sous savepoint — un document en
        échec est compté et annulé seul, le lot continue ; audit final
        dans la même transaction que le lot.
        """
        self._require(actor, "import.manage")
        imported = duplicates = errors = 0
        categories = {}
        with self.db.transaction():
            known_hashes = {r["content_hash"] for r in self.db.query(
                "SELECT content_hash FROM documents"
                " WHERE deleted_at IS NULL AND content_hash != ''")}
            for item in documents[:500]:
                if not isinstance(item, dict):
                    errors += 1
                    continue
                title = _clean(item.get("title", ""), 200)
                # Texte d'abord, découpage ensuite : un contenu
                # numérique plantait tout le lot sur le [:60000].
                content = str(item.get("content") or "")[:60000]
                if not title and not content:
                    continue
                title = title or _clean(content, 60) or "Document importé"
                digest = hashlib.sha256(
                    (title + "\n" + content).encode()).hexdigest()
                if digest in known_hashes:
                    duplicates += 1
                    continue
                category = classify_document(title, content)
                try:
                    with self.db.transaction():
                        doc = self.empire.create_document(
                            actor, title, category, "PROPOSÉ", content, ip)
                        self.db.execute(
                            "UPDATE documents SET content_hash = ?,"
                            " summary = ? WHERE id = ?",
                            (digest, extractive_summary(content), doc["id"]))
                except Exception:
                    errors += 1
                    continue
                known_hashes.add(digest)
                categories[category] = categories.get(category, 0) + 1
                imported += 1
            report = {"imported": imported, "duplicates": duplicates,
                      "errors": errors, "categories": categories}
            self.db.audit("import.masse", actor.id, actor.username,
                          f"Import en masse : {imported} importé(s), "
                          f"{duplicates} doublon(s), {errors} échec(s).", ip)
        return report

    def import_folder(self, actor, folder: str, ip="") -> dict:
        """Importe les fichiers .md/.txt d'un dossier local (liens symboliques
        jamais suivis)."""
        self._require(actor, "import.manage")
        path = Path(folder or "")
        if not path.is_dir():
            raise V3Error("Dossier d'import introuvable sur cette machine.")
        documents = []
        for file in sorted(path.rglob("*")):
            if file.is_symlink():
                continue  # jamais suivre un lien hors du dossier (V5)
            if file.is_file() and file.suffix.lower() in (".md", ".txt") \
                    and file.stat().st_size <= 2_000_000:
                try:
                    documents.append({
                        "title": file.stem.replace("_", " ").replace("-", " "),
                        "content": file.read_text(encoding="utf-8",
                                                   errors="replace")})
                except OSError:
                    continue
            if len(documents) >= 500:
                break
        if not documents:
            raise V3Error("Aucun fichier .md/.txt dans ce dossier.")
        return self.import_documents(actor, documents, ip)

    # -- corbeille, versions, annulation --------------------------------------
    _TRASH_TABLES = {"tache": "tasks", "note": "notes",
                     "decision": "decisions", "document": "documents"}

    def _trash(self, actor, kind, ref_id, ip="") -> None:
        """Suppression douce commune : entrée de corbeille + deleted_at, dans
        une transaction."""
        table = self._TRASH_TABLES.get(kind)
        if table is None:
            raise V3Error("Type d'élément inconnu pour la corbeille.")
        row = self.db.query_one(f"SELECT * FROM {table} WHERE id = ?", (ref_id,))
        if row is None:
            raise V3Error("Élément introuvable.")
        title = row["title"]
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO trash_items(kind, ref_id, title, payload,"
                " deleted_at, deleted_by) VALUES (?, ?, ?, ?, ?, ?)",
                (kind, ref_id, title,
                 json.dumps(dict(row), ensure_ascii=False, default=str),
                 iso(utcnow()), actor.username))
            self.db.execute(
                f"UPDATE {table} SET deleted_at = ? WHERE id = ?",
                (iso(utcnow()), ref_id))
            self._log_action(actor, f"{kind}.corbeille", title,
                             {"undo": "restore_trash", "kind": kind,
                              "id": ref_id})
            self.db.audit("corbeille.depot", actor.id, actor.username,
                          f"À la corbeille ({kind}) : {title}", ip)

    def trash_document(self, actor, document_id, ip=""):
        """Met un document d'archives à la corbeille (restaurable)."""
        self._require(actor, "trash.manage")
        self._trash(actor, "document", document_id, ip)

    def trash_state(self, actor, limit: int = 200, offset: int = 0) -> dict:
        """Contenu de la corbeille et versions de documents récentes (pages
        bornées)."""
        self._require(actor, "trash.manage")
        items, total = self._paged_rows(
            "SELECT * FROM trash_items WHERE restored_at IS NULL"
            " ORDER BY id DESC", (), limit, offset, default_limit=200)
        versions, versions_total = self._paged_rows(
            "SELECT id, document_id, title, created_at, created_by"
            " FROM document_versions ORDER BY id DESC",
            (), 40, 0, default_limit=40)
        return {"items": items, "total": total, "versions": versions,
                "versions_total": versions_total}

    def restore_trash(self, actor, trash_id, ip="") -> None:
        """Restaure un élément de la corbeille dans son registre d'origine."""
        self._require(actor, "trash.manage")
        row = self.db.query_one(
            "SELECT * FROM trash_items WHERE id = ? AND restored_at IS NULL",
            (trash_id,))
        if row is None:
            raise V3Error("Élément de corbeille introuvable.")
        table = self._TRASH_TABLES.get(row["kind"])
        if table is None:
            raise V3Error("Type d'élément inconnu pour la restauration.")
        with self.db.transaction():
            self.db.execute(
                f"UPDATE {table} SET deleted_at = NULL WHERE id = ?",
                (row["ref_id"],))
            self.db.execute(
                "UPDATE trash_items SET restored_at = ? WHERE id = ?",
                (iso(utcnow()), trash_id))
            self.db.audit("corbeille.restaure", actor.id, actor.username,
                          f"Restauré depuis la corbeille : {row['title']}", ip)

    def update_document_versioned(self, actor, document_id, title, category,
                                  status, content, ip=""):
        """Modifie un document en conservant la version précédente."""
        self._require(actor, "archives.manage")
        with self.db.transaction():
            current = self.empire.get_document(actor, document_id)
            if current is None:
                raise V3Error("Document introuvable.")
            self.db.execute(
                "INSERT INTO document_versions(document_id, title, content,"
                " created_at, created_by) VALUES (?, ?, ?, ?, ?)",
                (document_id, current["title"], current["content"],
                 iso(utcnow()), actor.username))
            doc = self.empire.update_document(
                actor, document_id, title, category, status, content, ip)
            self.db.execute(
                "UPDATE documents SET summary = ?, content_hash = ?"
                " WHERE id = ?",
                (extractive_summary(content),
                 hashlib.sha256(
                     (title + "\n" + content).encode()).hexdigest(),
                 document_id))
            return doc

    def undo_last(self, actor, ip="") -> dict:
        """Annule la dernière action annulable consignée (tâche, note,
        corbeille…)."""
        self._require(actor, "trash.manage")
        with self.db.transaction():
            row = self.db.query_one(
                "SELECT * FROM action_log WHERE undone_at IS NULL"
                " ORDER BY id DESC LIMIT 1")
            if row is None:
                raise V3Error("Aucune action à annuler.")
            try:
                inverse = json.loads(row["inverse"] or "{}")
            except json.JSONDecodeError:
                inverse = {}
            if not isinstance(inverse, dict):
                inverse = {}
            kind = inverse.get("undo", "")
            if kind == "delete_task":
                self.db.execute(
                    "UPDATE tasks SET deleted_at = ? WHERE id = ?",
                    (iso(utcnow()), inverse["id"]))
            elif kind == "delete_note":
                self.db.execute(
                    "UPDATE notes SET deleted_at = ? WHERE id = ?",
                    (iso(utcnow()), inverse["id"]))
            elif kind == "reopen_task":
                self.db.execute(
                    "UPDATE tasks SET status = 'À faire' WHERE id = ?",
                    (inverse["id"],))
            elif kind == "restore_trash":
                table = self._TRASH_TABLES.get(inverse.get("kind"))
                if table is None:
                    raise V3Error(
                        "Cette action ne peut pas être annulée "
                        "automatiquement.")
                self.db.execute(
                    f"UPDATE {table} SET deleted_at = NULL WHERE id = ?",
                    (inverse["id"],))
            else:
                raise V3Error(
                    "Cette action ne peut pas être annulée automatiquement.")
            self.db.execute(
                "UPDATE action_log SET undone_at = ? WHERE id = ?",
                (iso(utcnow()), row["id"]))
            self.db.audit("action.annulee", actor.id, actor.username,
                          f"Action annulée : {row['title']}", ip)
            return {"undone": row["title"]}

    # =====================================================================
    # E. EMPIRE GOUVERNÉ
    # =====================================================================
    def territories_state(self, actor, limit: int = 500,
                          offset: int = 0) -> dict:
        """Territoires de l'Empire et capitale déclarée, ou mention honnête si
        non définie."""
        self._require(actor, "territories.view")
        territories, total = self._paged_rows(
            "SELECT * FROM territories ORDER BY kind, name",
            (), limit, offset, default_limit=500)
        row = self.db.query_one(
            "SELECT name FROM territories WHERE kind = 'Capitale'"
            " ORDER BY id LIMIT 1")
        return {"territories": territories, "total": total,
                "capital": row["name"] if row else "Capitale — à définir"}

    def create_territory(self, actor, name, kind, governor="", status="À définir",
                         alert="", notes="", ip="") -> int:
        """Ajoute un territoire (gouvernement national, capitale…) au registre."""
        self._require(actor, "territories.manage")
        name = _clean(name, 160)
        if not name:
            raise V3Error("Nom du territoire requis.")
        now = iso(utcnow())
        with self.db.transaction():
            tid = self.db.execute(
                "INSERT INTO territories(name, kind, governor, status, alert,"
                " notes, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (name, _clean(kind, 60) or "Gouvernement national",
                 _clean(governor, 160), _clean(status, 60) or "À définir",
                 _clean(alert, 200), _clean(notes, 2000), now, now))
            self.db.audit("territoire.cree", actor.id, actor.username,
                          f"Territoire : {name} ({kind})", ip)
            return tid

    def delete_territory(self, actor, territory_id, ip="") -> None:
        """Retire un territoire du registre ; journalisé."""
        self._require(actor, "territories.manage")
        with self.db.transaction():
            self.db.execute("DELETE FROM territories WHERE id = ?",
                            (territory_id,))
            self.db.audit("territoire.supprime", actor.id, actor.username,
                          f"Territoire {territory_id} retiré.", ip)

    def economy_state(self, actor, limit: int = 40, offset: int = 0) -> dict:
        """Comptes d'économie, soldes calculés en SQL, écritures récentes et
        total."""
        self._require(actor, "economy.view")
        # Soldes en une requête LEFT JOIN/GROUP BY (avant : 1 SUM par
        # compte, N+1 avec connexion par requête).
        accounts = [{**dict(r),
                     "balance": round(float(r["balance"] or 0), 2)}
                    for r in self.db.query(
                        "SELECT a.*, COALESCE(SUM(e.amount), 0) AS balance"
                        " FROM economy_accounts a"
                        " LEFT JOIN economy_entries e ON e.account_id = a.id"
                        " GROUP BY a.id ORDER BY a.id")]
        entries, entries_total = self._paged_rows(
            "SELECT e.*, a.name AS account FROM economy_entries e"
            " JOIN economy_accounts a ON a.id = e.account_id"
            " ORDER BY e.id DESC", (), limit, offset, default_limit=40)
        return {"accounts": accounts, "entries": entries,
                "entries_total": entries_total,
                "total": round(sum(a["balance"] for a in accounts), 2),
                "chart": [{"label": a["name"], "value": a["balance"]}
                          for a in accounts]}

    def economy_account(self, actor, name, kind="Budget", ip="") -> int:
        """Crée un compte d'économie ; un nom déjà pris est refusé proprement."""
        self._require(actor, "economy.manage")
        name = _clean(name, 120)
        if not name:
            raise V3Error("Nom de compte requis.")
        try:
            with self.db.transaction():
                aid = self.db.execute(
                    "INSERT INTO economy_accounts(name, kind, created_at)"
                    " VALUES (?, ?, ?)",
                    (name, _clean(kind, 60), iso(utcnow())))
                self.db.audit("economie.compte", actor.id, actor.username,
                              f"Compte économie : {name}", ip)
                return aid
        except V3Error:
            raise
        except Exception as exc:
            raise V3Error("Un compte de ce nom existe déjà.") from exc

    def economy_entry(self, actor, account_id, label, amount, ip="") -> int:
        """Ajoute une écriture (montant signé) à un compte ; montant fini
        exigé."""
        self._require(actor, "economy.manage")
        try:
            value = round(float(str(amount).replace(",", ".")), 2)
            account_id = int(account_id)
        except (TypeError, ValueError, OverflowError) as exc:
            raise V3Error("Montant invalide.") from exc
        if not math.isfinite(value):
            raise V3Error("Montant invalide.")
        label = _clean(label, 200)
        if not label:
            raise V3Error("Libellé d'écriture requis.")
        with self.db.transaction():
            eid = self.db.execute(
                "INSERT INTO economy_entries(account_id, label, amount,"
                " created_at, created_by) VALUES (?, ?, ?, ?, ?)",
                (account_id, label, value, iso(utcnow()),
                 actor.username))
            self.db.audit("economie.ecriture", actor.id, actor.username,
                          f"Écriture économie : {label} ({value:+.2f})", ip)
            return eid

    def units_state(self, actor, limit: int = 200, offset: int = 0) -> dict:
        """Unités impériales et leurs ordres de mission récents."""
        self._require(actor, "units.view")
        units, units_total = self._paged_rows(
            "SELECT * FROM units ORDER BY id", (), 500, 0,
            default_limit=500)
        orders, orders_total = self._paged_rows(
            "SELECT o.*, u.name AS unit FROM unit_orders o"
            " JOIN units u ON u.id = o.unit_id ORDER BY o.id DESC",
            (), limit, offset, default_limit=200)
        return {"units": units, "units_total": units_total,
                "orders": orders, "orders_total": orders_total}

    def create_unit(self, actor, name, commander="", effectif=0, ip="") -> int:
        """Crée une unité impériale (nom, commandant, effectif)."""
        self._require(actor, "units.manage")
        name = _clean(name, 160)
        if not name:
            raise V3Error("Nom d'unité requis.")
        try:
            effectif = max(0, int(effectif or 0))
        except (TypeError, ValueError, OverflowError):
            raise V3Error("Effectif invalide (nombre entier attendu).")
        now = iso(utcnow())
        with self.db.transaction():
            uid = self.db.execute(
                "INSERT INTO units(name, commander, effectif, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?)",
                (name, _clean(commander, 160), effectif,
                 now, now))
            self.db.audit("unite.creee", actor.id, actor.username,
                          f"Unité impériale : {name}", ip)
            return uid

    def unit_order(self, actor, unit_id, title, ip="") -> int:
        """Donne un ordre de mission à une unité."""
        self._require(actor, "units.manage")
        title = _clean(title, 300)
        if not title:
            raise V3Error("Ordre de mission requis.")
        try:
            unit_id = int(unit_id)
        except (TypeError, ValueError, OverflowError):
            raise V3Error("Unité introuvable.")
        with self.db.transaction():
            oid = self.db.execute(
                "INSERT INTO unit_orders(unit_id, title, created_at)"
                " VALUES (?, ?, ?)", (unit_id, title, iso(utcnow())))
            self.db.audit("unite.ordre", actor.id, actor.username,
                          f"Ordre de mission (unité {unit_id}) : {title}", ip)
            return oid

    def complete_order(self, actor, order_id, ip="") -> None:
        """Marque un ordre de mission terminé."""
        self._require(actor, "units.manage")
        with self.db.transaction():
            self.db.execute(
                "UPDATE unit_orders SET status = 'Terminée',"
                " completed_at = ? WHERE id = ?",
                (iso(utcnow()), order_id))
            self.db.audit("unite.ordre_termine", actor.id, actor.username,
                          f"Ordre {order_id} terminé.", ip)

    def intel_state(self, actor, limit: int = 200, offset: int = 0) -> dict:
        """Dossiers de renseignement, récemment modifiés d'abord (permission
        dédiée)."""
        self._require(actor, "intel.view")
        dossiers, total = self._paged_rows(
            "SELECT * FROM intel_dossiers ORDER BY updated_at DESC",
            (), limit, offset, default_limit=200)
        return {"dossiers": dossiers, "total": total}

    def intel_upsert(self, actor, subject, threat="À évaluer", summary="",
                     evidence="", status="À VÉRIFIER", ip="") -> int:
        """Crée ou met à jour le dossier de renseignement d'un sujet (rapproché
        sans casse)."""
        self._require(actor, "intel.manage")
        subject = _clean(subject, 200)
        if not subject:
            raise V3Error("Sujet du dossier requis.")
        now = iso(utcnow())
        with self.db.transaction():
            existing = self.db.query_one(
                "SELECT id FROM intel_dossiers"
                " WHERE subject = ? COLLATE NOCASE", (subject,))
            if existing:
                self.db.execute(
                    "UPDATE intel_dossiers SET threat = ?, status = ?,"
                    " summary = ?, evidence = ?, updated_at = ? WHERE id = ?",
                    (_clean(threat, 60), _clean(status, 40),
                     _clean(summary, 6000), _clean(evidence, 6000), now,
                     existing["id"]))
                did = existing["id"]
            else:
                did = self.db.execute(
                    "INSERT INTO intel_dossiers(subject, threat, status,"
                    " summary, evidence, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (subject, _clean(threat, 60), _clean(status, 40),
                     _clean(summary, 6000), _clean(evidence, 6000), now, now))
            self.db.audit("renseignement.dossier", actor.id, actor.username,
                          f"Dossier de renseignement : {subject} [{status}]",
                          ip)
            return did

    def constitution_state(self, actor, limit: int = 100,
                           offset: int = 0) -> dict:
        """Articles de la Constitution reconstituée et amendements proposés."""
        self._require(actor, "constitution.view")
        amendments, amendments_total = self._paged_rows(
            "SELECT * FROM amendments ORDER BY id DESC",
            (), limit, offset, default_limit=100)
        return {"articles": [dict(r) for r in self.db.query(
                    "SELECT * FROM constitution_articles ORDER BY number")],
                "amendments": amendments,
                "amendments_total": amendments_total}

    def propose_amendment(self, actor, article, title, body, ip="") -> int:
        """Propose un amendement à un article (1 à 22), en attente de décision."""
        self._require(actor, "constitution.manage")
        title = _clean(title, 200)
        try:
            article = int(article)
        except (TypeError, ValueError, OverflowError):
            article = 0
        if not title or not (1 <= article <= 22):
            raise V3Error("Amendement : article 1-22 et titre requis.")
        with self.db.transaction():
            aid = self.db.execute(
                "INSERT INTO amendments(article, title, body, created_at,"
                " created_by) VALUES (?, ?, ?, ?, ?)",
                (article, title, _clean(body, 8000), iso(utcnow()),
                 actor.username))
            self.db.audit("constitution.amendement_propose", actor.id,
                          actor.username,
                          f"Amendement art. {article} : {title}", ip)
            return aid

    def decide_amendment(self, actor, amendment_id, adopt: bool, ip="") -> None:
        """Adopte (article complété + décision au registre) ou rejette un
        amendement proposé."""
        self._require(actor, "constitution.manage")
        row = self.db.query_one(
            "SELECT * FROM amendments WHERE id = ? AND status = 'PROPOSÉ'",
            (amendment_id,))
        if row is None:
            raise V3Error("Amendement introuvable ou déjà tranché.")
        status = "VALIDÉ" if adopt else "Rejeté"
        with self.db.transaction():
            self.db.execute(
                "UPDATE amendments SET status = ?, decided_at = ?"
                " WHERE id = ?",
                (status, iso(utcnow()), amendment_id))
            if adopt:
                self.db.execute(
                    "UPDATE constitution_articles SET body = body || ?,"
                    " status = 'VALIDÉ', updated_at = ? WHERE number = ?",
                    (f"\n\nAmendement validé ({row['title']}) : {row['body']}",
                     iso(utcnow()), row["article"]))
                self.empire.create_decision(
                    actor,
                    f"Amendement constitutionnel — art. {row['article']}",
                    date.today().isoformat(), row["body"], "VALIDÉ",
                    "Constitution vivante", ip)
            self.db.audit("constitution.amendement", actor.id, actor.username,
                          f"Amendement art. {row['article']} : {status}.", ip)

    # -- simulation étiquetée ---------------------------------------------------
    _SIM_EVENTS = (
        ("Pétition des gouvernements nationaux",
         "SIMULATION — Plusieurs gouvernements nationaux demandent une "
         "clarification sur l'autonomie locale."),
        ("Rapport d'un département",
         "SIMULATION — Un département signale un retard d'organisation et "
         "demande des effectifs."),
        ("Fête de la fondation",
         "SIMULATION — La capitale prépare la commémoration de la fondation "
         "de l'Empire."),
        ("Incident territorial",
         "SIMULATION — Un territoire signale une tension locale à arbitrer."),
        ("Demande du Conseil populaire",
         "SIMULATION — Le Conseil populaire souhaite être entendu sur les "
         "droits des citoyens."),
    )

    def simulation_state(self, actor, crisis=None, limit: int = 20,
                         offset: int = 0) -> dict:
        """État de la simulation étiquetée : événements et citoyens simulés."""
        self._require(actor, "simulation.view")
        events, events_total = self._paged_rows(
            "SELECT * FROM sim_events ORDER BY id DESC",
            (), limit, offset, default_limit=20)
        return {"events": events, "events_total": events_total,
                "citizens": [dict(r) for r in self.db.query(
                    "SELECT * FROM sim_citizens ORDER BY id")],
                "crisis": crisis}

    def simulation_event(self, actor, ip="") -> int:
        """Ajoute le prochain événement de simulation (rotation, toujours
        étiqueté SIMULATION)."""
        self._require(actor, "simulation.manage")
        count = self.db.query_one("SELECT COUNT(*) AS n FROM sim_events")["n"]
        title, body = self._SIM_EVENTS[count % len(self._SIM_EVENTS)]
        with self.db.transaction():
            eid = self.db.execute(
                "INSERT INTO sim_events(title, body, created_at)"
                " VALUES (?, ?, ?)", (title, body, iso(utcnow())))
            self.db.audit("simulation.evenement", actor.id, actor.username,
                          f"SIMULATION — événement : {title}", ip)
            return eid

    def simulation_decide(self, actor, event_id, decision, ip="") -> None:
        """Tranche un événement de simulation ; les citoyens simulés prennent
        acte."""
        self._require(actor, "simulation.manage")
        decision = _clean(decision, 1000)
        if not decision:
            raise V3Error("Décision de simulation requise.")
        row = self.db.query_one(
            "SELECT * FROM sim_events WHERE id = ?", (event_id,))
        if row is None:
            raise V3Error("Événement de simulation introuvable.")
        with self.db.transaction():
            self.db.execute(
                "UPDATE sim_events SET status = 'Tranché', decision = ?"
                " WHERE id = ?", (decision, event_id))
            # Réactions en un seul UPDATE (avant : un par citoyen).
            self.db.execute(
                "UPDATE sim_citizens SET reaction ="
                " 'SIMULATION — ' || name || ' prend acte : « ' || ? || ' »'",
                (decision[:140],))
            self.db.audit("simulation.decision", actor.id, actor.username,
                          f"SIMULATION — « {row['title']} » tranché.", ip)

    def crisis_simulation(self, actor, scenario: str) -> dict:
        """Conséquences calculées sur les données réelles, étiquetées SIMULATION."""
        self._require(actor, "simulation.view")
        stats = self.empire.stats(actor)
        chancellor = stats.get("grand_chancelier")
        scenarios = {
            "chancelier": (
                "Démission du Grand Chancelier",
                ("Le poste est déjà vacant : la coordination revient à Sa "
                 "Majesté assistée de 7874, conformément au contrat préparé. "
                 "Aucun département ne s'arrête, les directeurs restent en "
                 "fonction." if not chancellor else
                 f"{chancellor} démissionne : vacance immédiate, coordination "
                 "à Sa Majesté et 7874, nomination d'un successeur par "
                 "cérémonie. La régence ne s'applique pas (elle exige un an "
                 "d'absence de l'Empereur).")),
            "departement": (
                "Chute d'un département",
                f"Sur {stats.get('departments', 6)} départements, un hors "
                "service laisse les cinq autres fonctionnels ; ses fiches "
                "personnel restent, son budget est gelé dans l'économie "
                "impériale, le Grand Chancelier (ou Sa Majesté si vacant) "
                "redistribue les missions."),
            "absence": (
                "Absence de l'Empereur",
                "Avant un an : aucune régence, les décisions attendent ou "
                "suivent les ordres déjà donnés. Après un an d'absence ou de "
                "capture : le Grand Chancelier assure la régence (articles "
                "4-6), sans accession au trône. Si la lignée disparaît : "
                "élection conjointe par les deux Conseils."),
            "suspension": (
                "Suspension d'un ordre",
                "Un commandant humain habilité peut suspendre un ordre 72 "
                "heures (article 18) : vérification, puis exécution ou "
                "arbitrage impérial. Ce n'est ni une destitution ni une "
                "annulation définitive."),
        }
        title, result = scenarios.get(scenario, scenarios["chancelier"])
        return {"scenario": title,
                "result": "SIMULATION — " + result}

    # -- météo / ciel / anniversaires -------------------------------------------
    def weather_state(self, actor) -> dict:
        """Ciel de la capitale saisi manuellement et commémorations des règnes
        validés."""
        self._require(actor, "weather.view")
        raw = self.setting("weather_manual", "")
        current = None
        if raw:
            try:
                current = json.loads(raw)
            except json.JSONDecodeError:
                current = None
        anniversaries = []
        for r in self.db.query(
                "SELECT number, name FROM reigns WHERE status = 'VALIDÉ'"
                " ORDER BY number"):
            anniversaries.append({
                "label": f"{r['number']}e règne — {r['name']}",
                "detail": "Commémoration du règne (dates exactes à retrouver "
                          "dans les archives : aucune date inventée)."})
        return {"current": current, "anniversaries": anniversaries}

    def weather_set(self, actor, condition, temperature, ip="") -> None:
        """Enregistre le ciel saisi manuellement (aucune source météo externe
        inventée)."""
        self._require(actor, "weather.manage")
        payload = {"condition": _clean(condition, 120),
                   "temperature": _clean(str(temperature), 20),
                   "updated_at": iso(utcnow()),
                   "source": "Saisie manuelle impériale (aucune source "
                             "météo externe branchée : rien n'est inventé)."}
        with self.db.transaction():
            self.set_setting(actor, "weather_manual", json.dumps(payload))
            self.db.audit("meteo.saisie", actor.id, actor.username,
                          f"Ciel de la capitale saisi manuellement : {condition}",
                          ip)

    # =====================================================================
    # F. MACHINE ET ACCÈS — diagnostic, sauvegardes, mise à jour, NOVA
    # =====================================================================
    def pc_stats(self) -> dict:
        """Surveillance PC en stdlib, limites honnêtes par plateforme."""
        stats = {"platform": f"{platform.system()} {platform.release()}",
                 "cpu": f"{os.cpu_count() or '?'} cœurs logiques",
                 "load": "", "ram": "", "disk": "", "gpu": ""}
        try:
            load = os.getloadavg()
            stats["load"] = f"charge {load[0]:.2f} / {load[1]:.2f} / {load[2]:.2f}"
        except (OSError, AttributeError):
            stats["load"] = "charge non exposée par cette plateforme (Windows)"
        try:
            if hasattr(os, "sysconf"):
                total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
                stats["ram"] = f"{total / 2**30:.1f} Gio au total"
        except (ValueError, OSError):
            pass
        if not stats["ram"]:
            stats["ram"] = "RAM non exposée en bibliothèque standard ici"
        try:
            usage = shutil.disk_usage(str(self.project_root))
            stats["disk"] = (f"{usage.free / 2**30:.1f} Gio libres sur "
                             f"{usage.total / 2**30:.1f} Gio")
        except OSError:
            stats["disk"] = "disque illisible"
        stats["gpu"] = ("GPU non exposé en bibliothèque standard ; l'état "
                        "d'Ollama fait foi pour l'IA locale.")
        return stats

    def diagnostics(self, actor) -> list[dict]:
        """Diagnostic machine honnête : Ollama, base, Pont, machine, version,
        avec remèdes."""
        self._require(actor, "system30.manage")
        items = []
        probe = self.assistant.probe() if self.assistant else {"reachable": False}
        items.append({
            "name": "Liaison Ollama (NOVA OS)",
            "status": "OK" if probe.get("reachable") else "Indisponible",
            "detail": (f"{probe.get('url')} — modèles : "
                       f"{', '.join(probe.get('models') or []) or 'aucun'}"
                       if probe.get("reachable") else
                       "Ollama ne répond pas sur cette machine."),
            "remedy": ("Rien à faire." if probe.get("reachable") else
                       "Démarrez Ollama, puis vérifiez URL et modèle dans "
                       "Paramètres. Le repli système de 7874 reste actif.")})
        last_error = ""
        if self.assistant is not None:
            last_error = self.assistant.settings().get("ollama_last_error", "")
        if last_error:
            items.append({
                "name": "Dernière erreur Ollama (génération)",
                "status": "À vérifier", "detail": last_error,
                "remedy": "Cause réelle ci-dessus : 404 = nom de modèle, "
                          "timeout = chargement VRAM (pré-chauffage actif, "
                          "timeout configurable dans Paramètres), 500 = "
                          "mémoire ou erreur interne Ollama."})
        items.append({
            "name": "Modèle configuré",
            "status": "OK" if probe.get("model_present") else "À vérifier",
            "detail": f"Modèle : {probe.get('model', '?')}",
            "remedy": ("Rien à faire." if probe.get("model_present") else
                       "Installez-le depuis cette page (ex. qwen2.5:7b) ou "
                       "corrigez le nom dans Paramètres.")})
        integrity = self.db.verify_integrity(quick=True)
        failed = [c["name"] for c in integrity["checks"] if not c["ok"]]
        items.append({
            "name": "Base de données",
            "status": "OK" if integrity["ok"] else "À vérifier",
            "detail": f"Schéma v{integrity['schema_version']}, "
                      f"{integrity['db_bytes'] // 1024} Kio, {self.db.path} ; "
                      f"tables {integrity['tables']['present']}/"
                      f"{integrity['tables']['expected']}, mémoire "
                      f"{integrity['memory_index']['entries']} entrée(s) "
                      f"({'FTS5' if integrity['memory_index']['fts'] else 'LIKE borné'})"
                      + (f" ; contrôles en échec : {', '.join(failed)}."
                         if failed else " ; intégrité vérifiée."),
            "remedy": ("Sauvegarde automatique quotidienne active"
                       " (rétention 30)." if integrity["ok"] else
                       "Réparation sûre guidée disponible"
                       " (verify_integrity repair=True) ; en cas de"
                       " corruption, restaurez une sauvegarde vérifiée.")})
        folder = self.bridge_folder()
        items.append({
            "name": "Pont Impérial",
            "status": "OK" if folder and Path(folder).is_dir() else "À configurer",
            "detail": f"Dossier d'échange : {folder or 'non défini'}",
            "remedy": ("Rien à faire." if folder and Path(folder).is_dir() else
                       "Définissez le dossier du Pont dans le module Pont "
                       "Impérial (dossier partagé Drive/GitHub local).")})
        pc = self.pc_stats()
        items.append({"name": "Machine", "status": "OK",
                      "detail": f"{pc['platform']} · {pc['cpu']} · {pc['disk']}",
                      "remedy": pc["gpu"]})
        items.append({
            "name": "Version",
            "status": "OK", "detail": f"IMPERIUM OS v{__version__}",
            "remedy": "Vérification de mise à jour ci-dessous (GitHub)."})
        return items

    def _backup_dir(self) -> Path:
        """Dossier des sauvegardes, créé au besoin, à côté de la base."""
        base = Path(self.db.path).parent if str(self.db.path) != ":memory:" \
            else self.project_root / "data"
        folder = base / "sauvegardes"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def backup_now(self, actor, kind="manuelle", ip="") -> dict:
        """Sauvegarde immédiate de la base ; le type est assaini car il entre
        dans le nom de fichier."""
        self._require(actor, "system30.manage")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        kind = re.sub(r"[^a-z0-9-]+", "-", _clean(kind, 40).lower())
        kind = kind.strip("-") or "manuelle"
        name = f"imperium-{kind}-{stamp}.db"
        target = self._backup_dir() / name
        target.write_bytes(self.db.export_bytes())
        self._prune_backups()
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO backups_log(name, size, kind, created_at)"
                " VALUES (?, ?, ?, ?)",
                (name, target.stat().st_size, kind, iso(utcnow())))
            self.db.audit("sauvegarde.creee", actor.id, actor.username,
                          f"Sauvegarde {kind} : {name}", ip)
        return {"name": name, "size": target.stat().st_size}

    def _prune_backups(self, keep=30) -> None:
        """Ne garde que les sauvegardes les plus récentes (rétention)."""
        files = sorted(self._backup_dir().glob("imperium-*.db"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[keep:]:
            try:
                old.unlink()
            except OSError:
                pass

    def maybe_daily_backup(self, actor) -> dict | None:
        """Sauvegarde automatique quotidienne (appelée au tableau de bord)."""
        if not actor.can("system30.manage"):
            return None
        today = date.today().isoformat()
        if self.setting("last_auto_backup") == today:
            return None
        result = self.backup_now(actor, kind="automatique")
        self.set_setting(actor, "last_auto_backup", today)
        return result

    def backups_state(self, actor, limit: int = 30,
                      offset: int = 0) -> list[dict]:
        """Sauvegardes connues du journal des sauvegardes (page bornée)."""
        self._require(actor, "system30.manage")
        limit, offset = self._page(limit, offset, default_limit=30)
        return [dict(r) for r in self.db.query(
            "SELECT * FROM backups_log ORDER BY id DESC LIMIT ? OFFSET ?",
            (limit, offset))]

    def restore_backup(self, actor, name, confirm, ip="") -> dict:
        """Restauration guidée : copie de sécurité d'abord, jamais à chaud
        sans confirmation renforcée. Le remplacement effectif se fait au
        redémarrage via un fichier .restore-pending documenté."""
        self._require(actor, "system30.manage")
        if confirm not in ("RESTAURER", "CONFIRMER"):
            raise V3Error("Confirmation renforcée requise : tapez CONFIRMER.")
        source = self._backup_dir() / Path(name).name
        if not source.is_file():
            raise V3Error("Sauvegarde introuvable.")
        # Validation de la sauvegarde avant préparation (audit V5).
        try:
            import sqlite3 as _sq
            probe = _sq.connect(f"file:{source}?mode=ro", uri=True)
            try:
                ok = probe.execute(
                    "PRAGMA integrity_check").fetchone()[0] == "ok"
            finally:
                probe.close()
        except Exception:
            ok = False
        if not ok:
            raise V3Error(
                "Sauvegarde corrompue ou illisible : restauration refusée, "
                "votre base actuelle est intacte.")
        safety = self.backup_now(actor, kind="avant-restauration", ip=ip)
        pending = Path(self.db.path).parent / "imperium.db.restore-pending"
        tmp_pending = pending.with_name(pending.name + ".tmp")
        tmp_pending.write_bytes(source.read_bytes())
        with open(tmp_pending, "rb+") as handle:
            handle.flush()
            os.fsync(handle.fileno())
        tmp_pending.replace(pending)
        self.db.audit("sauvegarde.restauration_preparee", actor.id,
                      actor.username,
                      f"Restauration préparée depuis {source.name} ; copie de "
                      f"sécurité {safety['name']}. Redémarrez IMPERIUM OS "
                      "pour l'appliquer.", ip)
        return {"pending": str(pending), "safety": safety["name"],
                "note": "Redémarrez IMPERIUM OS : la base restaurée sera "
                        "appliquée au démarrage (copie de sécurité conservée)."}

    def encrypted_backup(self, actor, password, ip="") -> bytes:
        """Sauvegarde chiffrée exportable (même construction que le coffre)."""
        self._require(actor, "system30.manage")
        meta = vault_setup(password)
        keys = vault_unlock_keys(password, meta["salt"], meta["verifier"],
                                 meta["iterations"])
        plain = base64.b64encode(self.db.export_bytes()).decode()
        sealed = vault_encrypt(keys, plain)
        payload = {"format": "imperium-sauvegarde-chiffree/1",
                   "version": __version__, "created_at": iso(utcnow()),
                   **meta, **sealed}
        self.db.audit("sauvegarde.chiffree", actor.id, actor.username,
                      "Sauvegarde chiffrée exportée (prête à déposer dans "
                      "Drive ; aucun envoi cloud automatique).", ip)
        return json.dumps(payload).encode()

    # -- mise à jour depuis GitHub ---------------------------------------------
    UPDATE_REPO = "loukiancorreia47-del/imperium-os"

    def update_check(self, actor, fetcher=None) -> dict:
        """Interroge GitHub pour le dernier commit ; échec réseau = message
        honnête, rien modifié."""
        self._require(actor, "system30.manage")
        url = f"https://api.github.com/repos/{self.UPDATE_REPO}/commits/main"
        try:
            if fetcher is not None:
                data = fetcher(url)
            else:
                request = urllib.request.Request(
                    url, headers={"Accept": "application/vnd.github+json",
                                  "User-Agent": "IMPERIUM-OS"})
                with urllib.request.urlopen(request, timeout=10) as response:
                    data = json.loads(response.read(1_000_000).decode())
            latest = str(data.get("sha", ""))[:12]
            message = ((data.get("commit") or {}).get("message") or "")[:200]
            status = (f"Dernier commit GitHub : {latest} — {message}. "
                      f"Version locale : v{__version__}. Si le commit diffère "
                      "de votre installation, appliquez la mise à jour "
                      "(sauvegarde préalable automatique).")
            return {"current": __version__, "latest": latest, "status": status}
        except Exception:
            return {"current": __version__, "latest": "",
                    "status": "Vérification impossible : GitHub injoignable "
                              "ou dépôt privé sans accès depuis cette "
                              "machine. Aucune modification effectuée."}

    # -- clé locale de signature des mises à jour (V5.5) ----------------------
    UPDATE_KEY_FILENAME = "cle-signature-mise-a-jour.key"

    def update_key_path(self) -> Path:
        """Clé locale dans data/ (jamais copiée par une mise à jour,
        jamais affichée : seul son key_id public circule)."""
        return self.project_root / "data" / self.UPDATE_KEY_FILENAME

    def update_signing_state(self, actor) -> dict:
        """État public de la signature : présence + key_id, aucun secret."""
        self._require(actor, "system30.manage")
        path = self.update_key_path()
        state = {"key_present": path.is_file(), "key_id": "",
                 "key_location": f"data/{self.UPDATE_KEY_FILENAME}",
                 "policy_default": "permissive", "warning": ""}
        if state["key_present"]:
            try:
                state["key_id"] = key_id_of(load_update_key(path))
            except HardeningError:
                state["warning"] = (
                    "Clé locale présente mais illisible ou trop courte : "
                    "les manifestes signés seront refusés tant qu'elle "
                    "n'est pas réparée (ne la remplacez pas à la légère : "
                    "les anciens paquets deviendraient invérifiables).")
        return state

    def generate_update_signing_key(self, actor, ip="",
                                    force: bool = False) -> dict:
        """Génère la clé locale (0600) ; ne retourne que le key_id public.

        Refuse d'écraser une clé existante sans force explicite."""
        self._require(actor, "system30.manage")
        path = self.update_key_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            result = generate_update_key(path, force=force)
        except HardeningError as exc:
            raise V3Error(str(exc)) from exc
        self.db.audit("systeme.cle_signature_generee", actor.id,
                      actor.username,
                      "Clé locale de signature de mise à jour générée "
                      f"(key_id {result['key_id']}). Clé non journalisée.",
                      ip)
        return {"key_id": result["key_id"],
                "key_location": f"data/{self.UPDATE_KEY_FILENAME}",
                "note": "Clé générée localement et jamais affichée : seul "
                        "cet identifiant public (key_id) est visible. "
                        "Conservez le fichier dans data/, ne le partagez "
                        "pas et ne l'envoyez jamais avec un ZIP."}

    def install_guide_state(self, actor) -> dict:
        """Données de l'assistant d'installation guidé (lecture seule)."""
        self._require(actor, "system30.manage")
        return {"version": __version__,
                "signing": self.update_signing_state(actor),
                "model_recommended": "qwen2.5:7b",
                "ollama_url": "http://127.0.0.1:11434",
                "local_url": "http://127.0.0.1:8787",
                "https_url": "https://127.0.0.1:8787"}

    def update_apply(self, actor, confirm, zip_bytes=None, ip="",
                     manifest=None, signing_key=None,
                     policy: str = "permissive") -> dict:
        """Mise à jour en un clic, prudente : inspection ZIP bornée et
        vérification de signature AVANT extraction, sauvegarde, extraction
        en zone tampon, copie du code (jamais data/), redémarrage manuel
        documenté. Tout échec laisse l'installation intacte.

        Signature (V5.5, compatibilité ascendante totale) :
        - ``policy='permissive'`` (défaut) : un ZIP non signé — le cas du
          ZIP GitHub — est accepté avec avertissement explicite journalisé.
        - ``policy='strict'`` : paquet non signé = refus.
        - Manifeste fourni (dict ou JSON) : signature HMAC et empreinte
          SHA-256 toujours vérifiées, quelle que soit la politique ;
          signature invalide ou empreinte divergente = refus toujours.
          La clé vient de ``signing_key`` ou, à défaut, de la clé locale
          data/ ; manifeste sans clé disponible = refus (jamais de repli
          permissif silencieux).
        """
        self._require(actor, "system30.manage")
        if confirm not in ("METTRE À JOUR", "CONFIRMER"):
            raise V3Error("Confirmation renforcée requise : tapez CONFIRMER.")
        if policy not in ("permissive", "strict"):
            raise V3Error("Politique de signature inconnue "
                          "(permissive ou strict) : installation inchangée.")
        if isinstance(manifest, str) and not manifest.strip():
            manifest = None
        if isinstance(manifest, (bytes, bytearray)) \
                and not bytes(manifest).strip():
            manifest = None
        if isinstance(signing_key, str) and not signing_key.strip():
            signing_key = None
        if zip_bytes is None:
            url = (f"https://github.com/{self.UPDATE_REPO}/archive/refs/"
                   "heads/main.zip")
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": "IMPERIUM-OS"})
                with urllib.request.urlopen(request, timeout=60) as response:
                    zip_bytes = response.read(50 * 1024 * 1024 + 1)
            except Exception as exc:
                raise V3Error(
                    "Téléchargement impossible (GitHub injoignable ou dépôt "
                    "privé) : installation inchangée. Téléchargez le ZIP "
                    "manuellement depuis GitHub si besoin.") from exc
        if not isinstance(zip_bytes, (bytes, bytearray)) or not zip_bytes:
            raise V3Error("Archive de mise à jour vide ou illisible : "
                          "installation inchangée.")
        zip_bytes = bytes(zip_bytes)
        if len(zip_bytes) > 50 * 1024 * 1024:
            raise V3Error("Archive trop volumineuse : installation inchangée.")
        # Inspection bornée + signature, AVANT toute extraction (V5.5).
        # Aucun secret n'est journalisé : ni clé, ni contenu du manifeste.
        effective_key = signing_key
        try:
            inspection = inspect_zip_package(
                zip_bytes, max_entries=10000,
                max_total_bytes=200 * 1024 * 1024,
                max_file_bytes=20 * 1024 * 1024)
            if manifest is not None and effective_key is None:
                key_path = self.update_key_path()
                if not key_path.is_file():
                    raise HardeningError(
                        "Manifeste fourni mais aucune clé locale de "
                        "signature : vérification impossible, installation "
                        "refusée. Générez la clé locale depuis Diagnostic "
                        "et machine, ou retirez le manifeste (politique "
                        "permissive, paquet alors non signé).")
                effective_key = load_update_key(key_path)
            verification = verify_update_package(
                zip_bytes, manifest, effective_key, policy=policy)
        except HardeningError as exc:
            self.db.audit(
                "systeme.mise_a_jour_refusee", actor.id, actor.username,
                "Mise à jour refusée avant extraction (politique "
                f"{policy}, manifeste {'fourni' if manifest is not None else 'absent'})"
                f" : {exc}", ip)
            raise V3Error(f"{exc} Installation inchangée.") from exc
        signed = bool(verification.get("signed"))
        warnings = list(verification.get("warnings") or [])
        signature_status = ("signé, signature et empreinte vérifiées"
                            if signed else
                            "NON SIGNÉ, accepté en politique permissive "
                            "avec avertissement (origine non prouvée)")
        try:
            archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
            names = archive.namelist()
        except zipfile.BadZipFile as exc:
            raise V3Error("Archive de mise à jour illisible : "
                          "installation inchangée.") from exc
        roots = {n.split("/")[0] for n in names if "/" in n}
        root = next((r for r in roots
                     if f"{r}/src/imperium_os/__init__.py" in names), None)
        if root is None:
            raise V3Error("Archive inattendue (src/imperium_os absent) : "
                          "installation inchangée.")
        allowed_prefixes = ("src/", "docs/", "tests/", "architecture/",
                            "notes/")
        allowed_files = {"README.md", "ROADMAP.md", "CADRAGE.md",
                         "DEMARRER_IMPERIUM_OS.bat", ".gitignore",
                         "INSTALLER.bat", "install.ps1"}
        planned = []
        for name in names:
            if not name.startswith(root + "/"):
                continue
            rel = name[len(root) + 1:]
            if not rel or name.endswith("/"):
                continue
            parts = rel.replace("\\", "/").split("/")
            if ".." in parts or "" in parts or rel.startswith("/"):
                raise V3Error("Archive suspecte (chemin anormal) : "
                              "installation inchangée.")
            if parts[0] == "data" or "__pycache__" in parts:
                continue
            if not (rel.startswith(allowed_prefixes) or rel in allowed_files):
                continue
            planned.append((name, rel))
        if not planned:
            raise V3Error("Aucun fichier de mise à jour reconnu : "
                          "installation inchangée.")
        safety = self.backup_now(actor, kind="avant-mise-a-jour", ip=ip)
        staging = self.project_root / "data" / "mise-a-jour"
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True)
        root_resolved = self.project_root.resolve()
        # 1) Extraction complète en zone tampon, vérifiée.
        try:
            for name, rel in planned:
                staged = (staging / rel).resolve()
                if not staged.is_relative_to(staging.resolve()):
                    raise V3Error("Archive suspecte : installation inchangée.")
                staged.parent.mkdir(parents=True, exist_ok=True)
                staged.write_bytes(archive.read(name))
        except V3Error:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(staging, ignore_errors=True)
            raise V3Error(
                "Archive illisible à l'extraction (CRC ou compression) : "
                "installation inchangée.") from exc
        # 2) Bascule vers l'installation (data/ jamais touché).
        copied = 0
        for name, rel in planned:
            target = (self.project_root / rel).resolve()
            if not target.is_relative_to(root_resolved):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(staging / rel, target)
            copied += 1
        shutil.rmtree(staging, ignore_errors=True)
        key_id = ""
        if signed and effective_key is not None:
            try:
                key_id = key_id_of(effective_key)
            except HardeningError:
                key_id = ""
        self.db.audit(
            "systeme.mise_a_jour", actor.id, actor.username,
            f"Mise à jour appliquée : {copied} fichier(s), sauvegarde "
            f"{safety['name']}. Paquet {signature_status} "
            f"(politique {policy}"
            + (f", version du manifeste {verification.get('version')}"
               if verification.get("version") else "")
            + (f", key_id {key_id}" if key_id else "")
            + f", empreinte SHA-256 {verification.get('sha256', '')[:16]}…, "
            f"inspection {inspection.get('entries')} entrée(s)/"
            f"{inspection.get('total_bytes')} octets décompressés). "
            + (" ".join(warnings) + " " if warnings else "")
            + "Redémarrage requis.", ip)
        note = ("Redémarrez IMPERIUM OS (fermez la fenêtre noire, "
                "relancez le lanceur) pour charger la nouvelle version. "
                "Votre base et vos données sont intactes.")
        if signed:
            note = ("Paquet signé : signature et empreinte vérifiées. "
                    + note)
        else:
            note = ("AVERTISSEMENT : paquet NON SIGNÉ accepté en politique "
                    "permissive, origine non prouvée (cas du ZIP GitHub). "
                    + note)
        return {"files": copied, "backup": safety["name"], "note": note,
                "signed": signed, "signature_status": signature_status,
                "warnings": warnings, "policy": policy,
                "version": verification.get("version"),
                "sha256": verification.get("sha256", ""),
                "key_id": key_id,
                "inspection": {"entries": inspection.get("entries"),
                               "total_bytes": inspection.get("total_bytes")}}

    def system30_state(self, actor) -> dict:
        """Tout l'état de la page Diagnostic et machine en un appel."""
        self._require(actor, "system30.manage")
        probe = self.assistant.probe() if self.assistant else {}
        return {"diagnostics": self.diagnostics(actor), "pc": self.pc_stats(),
                "nova": probe,
                "updates": {"current": __version__, "latest": "",
                            "status": "Cliquez « Vérifier » pour interroger GitHub."},
                "backups": self.backups_state(actor),
                "signing": self.update_signing_state(actor),
                "models_available": list(PROPOSED_MODELS)}

    def nova_state(self, actor, limit: int = 100, offset: int = 0) -> dict:
        """État de la liaison NOVA OS/Ollama et file des missions en attente."""
        self._require(actor, "nova.view")
        probe = self.assistant.probe() if self.assistant else {}
        queue, queue_total = self._paged_rows(
            "SELECT * FROM guardian_missions WHERE status = 'En attente'"
            " ORDER BY id", (), limit, offset, default_limit=100)
        return {"reachable": bool(probe.get("reachable")),
                "url": probe.get("url", ""), "model": probe.get("model", ""),
                "models": probe.get("models", []), "queue": queue,
                "queue_total": queue_total, "pc": self.pc_stats()}

    # =====================================================================
    # F2. TÉLÉCOMMANDE + PRESSE-PAPIER / FICHIERS PARTAGÉS
    # =====================================================================
    def clipboard_set(self, actor, text, ip="") -> None:
        """Presse-papier partagé, scellé au repos car il contient souvent des
        secrets."""
        self._require(actor, "remote.manage")
        with self.db.transaction():
            # V6.5 : presse-papier scellé au repos (il contient
            # souvent des secrets copiés-collés).
            text = str(text or "")[:20000]
            self.set_setting(actor, "shared_clipboard",
                             seal_field(self.db.path, "shared_clipboard",
                                        text))
            self.db.audit("remote.presse_papier", actor.id, actor.username,
                          "Presse-papier partagé mis à jour"
                          f" ({len(text)} car.).", ip)

    def shared_file_add(self, actor, name, data: bytes,
                        content_type="application/octet-stream", ip="") -> int:
        """Dépose un fichier partagé (8 Mio max) ; type MIME assaini avant
        stockage."""
        self._require(actor, "remote.manage")
        if not isinstance(data, (bytes, bytearray)):
            raise V3Error("Fichier illisible : contenu absent.")
        data = bytes(data)
        if len(data) > 8 * 1024 * 1024:
            raise V3Error("Fichier trop volumineux (8 Mio maximum).")
        # Le type est resservi en en-tête HTTP au téléchargement :
        # aucun CR/LF ne doit pouvoir y injecter un en-tête.
        content_type = re.sub(r"[^A-Za-z0-9!#$&^_.+\-/;= ]", "",
                              str(content_type or ""))[:120] \
            or "application/octet-stream"
        with self.db.transaction():
            fid = self.db.execute(
                "INSERT INTO shared_files(name, content_type, data, size,"
                " created_at, created_by) VALUES (?, ?, ?, ?, ?, ?)",
                (_clean(name, 200) or "fichier", content_type, data,
                 len(data), iso(utcnow()), actor.username))
            self.db.audit("remote.fichier", actor.id, actor.username,
                          f"Fichier partagé déposé : {name}"
                          f" ({len(data)} octets).", ip)
            return fid

    def shared_file_get(self, actor, file_id):
        """Relit un fichier partagé par son identifiant."""
        self._require(actor, "remote.view")
        row = self.db.query_one(
            "SELECT * FROM shared_files WHERE id = ?", (file_id,))
        if row is None:
            raise V3Error("Fichier partagé introuvable.")
        return row

    def remote_state(self, actor, url="", qr_svg="",
                     limit: int = 100, offset: int = 0) -> dict:
        """État de la télécommande : actions en attente, notifications,
        presse-papier, fichiers."""
        self._require(actor, "remote.view")
        pending = []
        if actor.can("actions.manage"):
            pending = self.list_actions(actor)["actions"]
            pending = [a for a in pending if a["status"] == "En attente"]
        notifications = []
        if self.control is not None:
            notifications = [dict(r) for r in
                             self.control.notifications(actor, 10)]
        return {"url": url, "qr_svg": qr_svg, "pending": pending,
                "notifications": notifications,
                "clipboard": unseal_field(
                    self.db.path, "shared_clipboard",
                    self.setting("shared_clipboard")) or "",
                "files": self._paged_rows(
                    "SELECT id, name, size, created_at FROM shared_files"
                    " ORDER BY id DESC", (), limit, offset,
                    default_limit=100)[0]}

    # =====================================================================
    # G. ATELIER 7874 — vision, affiches SVG, traduction, signature
    # =====================================================================
    def vision_analyze(self, actor, filename, data: bytes, ip="") -> dict:
        """Analyse d'image par modèle vision local si présent, sinon
        indisponibilité étiquetée."""
        self._require(actor, "atelier.view")
        data = bytes(data) if isinstance(data, (bytes, bytearray)) else b""
        width = height = None
        if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 24:
            width = int.from_bytes(data[16:20], "big")
            height = int.from_bytes(data[20:24], "big")
        meta = (f"Image {filename} ({len(data)} octets"
                + (f", {width}×{height}" if width else "") + ").")
        probe = self.assistant.probe() if self.assistant else {}
        vision_models = [m for m in probe.get("models", [])
                         if any(k in m.lower() for k in
                                ("llava", "moondream", "vision", "-vl", "bakllava"))]
        configured = self.assistant.model_for("vision") if self.assistant else ""
        if self.assistant is not None and (vision_models or
                                           configured != probe.get("model")):
            try:
                reply = self.assistant.complete(
                    "Décris cette image en français, précisément, sans rien "
                    "inventer au-delà de ce qui est visible.",
                    "Tu es l'Ordinateur Impérial 7874.", kind="vision",
                    timeout=120,
                    images=[base64.b64encode(data).decode()])
                self.db.audit("atelier.vision", actor.id, actor.username,
                              f"Image analysée par modèle vision local : {filename}", ip)
                return {"result": meta + "\n" + reply, "source": "ollama-vision"}
            except Exception:
                pass
        return {"result": meta + " Aucun modèle vision local détecté dans "
                          "Ollama : analyse indisponible, rien n'est simulé. "
                          "Installez par exemple llava:7b ou moondream "
                          "depuis Diagnostic et machine, puis réessayez.",
                "source": "indisponible"}

    def poster_svg(self, actor, title, subtitle="") -> str:
        """Affiche/blason SVG procédural réel (pas de fausse IA)."""
        self._require(actor, "atelier.view")
        import html as _html
        title = _html.escape(_clean(title, 80) or "IMPERIUM")
        subtitle = _html.escape(_clean(subtitle, 120))
        initials = _html.escape(actor.crest_initials or "150")
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 1000" '
            'role="img" aria-label="Affiche impériale">'
            '<rect width="800" height="1000" fill="#0b0c14"/>'
            '<rect x="30" y="30" width="740" height="940" fill="none" '
            'stroke="#d4af37" stroke-width="3"/>'
            '<polygon points="400,120 520,300 400,480 280,300" fill="none" '
            'stroke="#d4af37" stroke-width="4"/>'
            '<text x="400" y="330" text-anchor="middle" fill="#d4af37" '
            f'font-family="Georgia,serif" font-size="72">{initials}</text>'
            '<text x="400" y="600" text-anchor="middle" fill="#f5ead0" '
            f'font-family="Georgia,serif" font-size="54">{title}</text>'
            '<text x="400" y="670" text-anchor="middle" fill="#c9b98a" '
            f'font-family="Georgia,serif" font-size="28">{subtitle}</text>'
            '<text x="400" y="880" text-anchor="middle" fill="#d4af37" '
            'font-family="Georgia,serif" font-size="30">'
            '« Vie, peuple ensemble »</text></svg>')

    def translate(self, actor, text, target="anglais", ip="") -> dict:
        """Traduction par modèle local si présent, sinon indisponibilité
        étiquetée (jamais simulée)."""
        self._require(actor, "atelier.view")
        text = (text or "")[:8000]
        if not text.strip():
            raise V3Error("Texte à traduire requis.")
        if self.assistant is not None:
            try:
                reply = self.assistant.complete(
                    f"Traduis fidèlement ce texte en {target}, sans commentaire :"
                    f"\n\n{text}", "Tu es le traducteur impérial de 7874.",
                    kind="redaction", timeout=120)
                self.db.audit("atelier.traduction", actor.id, actor.username,
                              f"Traduction vers {target} ({len(text)} car.).", ip)
                return {"result": reply, "source": "ollama"}
            except Exception:
                pass
        return {"result": "Traduction indisponible : le modèle local Ollama "
                          "ne répond pas. Aucune traduction simulée.",
                "source": "indisponible"}

    def signature_save(self, actor, data_url, ip="") -> None:
        """Enregistre la signature dessinée (PNG borné et vérifié par
        signature)."""
        self._require(actor, "atelier.view")
        if not isinstance(data_url, str) or not data_url.startswith(
                "data:image/png;base64,"):
            raise V3Error("Signature invalide : dessin PNG attendu.")
        raw = data_url.split(",", 1)[1]
        try:
            decoded = base64.b64decode(raw, validate=True)
        except Exception as exc:
            raise V3Error("Signature illisible.") from exc
        if len(decoded) > 512 * 1024 or decoded[:8] != b"\x89PNG\r\n\x1a\n":
            raise V3Error("Signature trop volumineuse ou non PNG.")
        with self.db.transaction():
            self.set_setting(actor, f"signature_{actor.id}", data_url)
            self.db.audit("atelier.signature", actor.id, actor.username,
                          "Signature impériale enregistrée.", ip)

    def atelier_state(self, actor, result="", poster_svg="") -> dict:
        """État de l'Atelier 7874 : vision, images, signature enregistrée ou
        non."""
        self._require(actor, "atelier.view")
        probe = self.assistant.probe() if self.assistant else {}
        vision = [m for m in probe.get("models", [])
                  if any(k in m.lower() for k in ("llava", "moondream", "vision"))]
        return {
            "vision_note": ("Modèle vision détecté : " + ", ".join(vision)
                            if vision else
                            "Aucun modèle vision détecté dans Ollama "
                            "(llava:7b, moondream…) : analyse étiquetée "
                            "indisponible, jamais simulée."),
            "image_note": ("Affiches et blasons générés en SVG procédural "
                           "réel. Génération d'images par IA : uniquement si "
                           "un service local est branché (aucun détecté "
                           "automatiquement)."),
            "signature_saved": bool(self.setting(f"signature_{actor.id}")),
            "result": result, "poster_svg": poster_svg}

    # =====================================================================
    # G2. SÉCURITÉ D'ÉTAT — intrusion, mode siège, double validation, WebAuthn
    # =====================================================================
    def intrusions(self, actor, limit: int = 30, offset: int = 0) -> list[dict]:
        """Tentatives de connexion échouées regroupées par adresse IP (page
        bornée)."""
        self._require(actor, "security30.manage")
        limit, offset = self._page(limit, offset, default_limit=30)
        return [dict(r) for r in self.db.query(
            "SELECT ip, COUNT(*) AS attempts, MAX(created_at) AS last_at,"
            " GROUP_CONCAT(DISTINCT username) AS usernames"
            " FROM login_attempts WHERE success = 0"
            " GROUP BY ip ORDER BY attempts DESC LIMIT ? OFFSET ?",
            (limit, offset))]

    def siege_active(self) -> bool:
        """Le mode siège est-il actif ? (réglage en base)."""
        return self.setting("siege_mode") == "1"

    def _double_validation(self, actor, confirm, phrase, totp_code=""):
        """Confirmation renforcée : phrase exacte, plus code 2FA si activé sur
        le compte."""
        if confirm not in (phrase, "CONFIRMER"):
            raise V3Error(f"Double validation : tapez {phrase} pour confirmer.")
        if actor.totp_enabled:
            from .security import (is_sealed, seal_totp_secret,
                                   unseal_totp_secret, verify_totp)
            row = self.db.query_one(
                "SELECT totp_secret FROM users WHERE id = ?", (actor.id,))
            plain_secret = unseal_totp_secret(
                self.db.path, actor.id,
                row["totp_secret"] if row else "") or ""
            if not row or not verify_totp(plain_secret, totp_code or ""):
                raise V3Error("Double validation : code 2FA invalide.")
            if row["totp_secret"] and not is_sealed(row["totp_secret"]):
                # V7 : migration douce d'un secret hérité en clair.
                self.db.execute(
                    "UPDATE users SET totp_secret = ? WHERE id = ?"
                    " AND totp_secret = ?",
                    (seal_totp_secret(self.db.path, actor.id,
                                      plain_secret),
                     actor.id, row["totp_secret"]))

    def siege_on(self, actor, confirm, totp_code="", ip="") -> None:
        """Active le mode siège : sessions des autres coupées, coffre scellé,
        audit."""
        self._require(actor, "security30.manage")
        self._double_validation(actor, confirm, "MODE SIÈGE", totp_code)
        with self.db.transaction():
            self.set_setting(actor, "siege_mode", "1")
            self.db.execute("DELETE FROM sessions WHERE user_id != ?",
                            (actor.id,))
            self.db.audit("securite.mode_siege", actor.id, actor.username,
                          "Mode siège activé : sessions coupées, accès"
                          " EMPEREUR seul.", ip)
        if self.control is not None:
            self.control.seal_vault()
        self._notify("MODE SIÈGE ACTIVÉ",
                     "Sessions non-EMPEREUR coupées, coffre scellé.", "alerte",
                     "/security30")

    def siege_off(self, actor, confirm, totp_code="", ip="") -> None:
        """Lève le mode siège après double validation."""
        self._require(actor, "security30.manage")
        self._double_validation(actor, confirm, "LEVER LE SIÈGE", totp_code)
        with self.db.transaction():
            self.set_setting(actor, "siege_mode", "0")
            self.db.audit("securite.mode_siege_leve", actor.id,
                          actor.username,
                          "Mode siège levé par Sa Majesté.", ip)

    def security30_state(self, actor) -> dict:
        """État sécurité : intrusions, mode siège, clés WebAuthn du compte."""
        self._require(actor, "security30.manage")
        credentials = [dict(r) for r in self.db.query(
            "SELECT id, label, created_at, last_used_at"
            " FROM webauthn_credentials WHERE user_id = ?", (actor.id,))]
        return {"intrusions": self.intrusions(actor),
                "siege": self.siege_active(),
                "webauthn": {
                    "available_note": (
                        "WebAuthn (empreinte/visage via le navigateur et "
                        "Windows Hello) : attestation « none », ES256, "
                        "domaine localhost ou nom d'hôte. Si le navigateur "
                        "ne le propose pas, l'état est dit honnêtement et "
                        "le mot de passe + 2FA restent la voie d'accès."),
                    "credentials": credentials}}

    def webauthn_store(self, actor, credential_id, x, y, sign_count,
                       label="Clé biométrique", ip="") -> None:
        # Une clé déjà enregistrée pour un autre compte ne doit jamais
        # être « ré-enregistrée » en silence (l'ancien ON CONFLICT ne
        # mettait à jour que le compteur et auditait un succès trompeur),
        # et le nombre de clés par compte est borné.
        """Enregistre une clé WebAuthn du compte (jamais celle d'un autre, 10
        maximum)."""
        existing = self.webauthn_credential(credential_id)
        if existing is not None and existing["user_id"] != actor.id:
            raise V3Error(
                "Clé WebAuthn déjà enregistrée pour un autre compte.")
        if existing is None:
            count = self.db.query_one(
                "SELECT COUNT(*) AS n FROM webauthn_credentials"
                " WHERE user_id = ?", (actor.id,))
            if count is not None and int(count["n"]) >= 10:
                raise V3Error(
                    "Nombre maximal de clés WebAuthn atteint (10) : "
                    "révoquez-en une avant d'en enregistrer une autre.")
        try:
            sign_count = int(sign_count)
        except (TypeError, ValueError, OverflowError):
            raise V3Error("Compteur WebAuthn invalide.")
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO webauthn_credentials(user_id, credential_id,"
                " public_key_x, public_key_y, sign_count, label, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(credential_id) DO UPDATE SET"
                " sign_count = excluded.sign_count",
                (actor.id, credential_id, str(x), str(y), sign_count,
                 _clean(label, 80), iso(utcnow())))
            self.db.audit("securite.webauthn_enregistre", actor.id,
                          actor.username, "Clé WebAuthn enregistrée.", ip)

    def webauthn_credential(self, credential_id):
        """Relit une clé WebAuthn par son identifiant de credential."""
        return self.db.query_one(
            "SELECT * FROM webauthn_credentials WHERE credential_id = ?",
            (credential_id,))

    def webauthn_touch(self, credential_id, sign_count) -> None:
        """Met à jour compteur et dernière utilisation d'une clé WebAuthn."""
        self.db.execute(
            "UPDATE webauthn_credentials SET sign_count = ?, last_used_at = ?"
            " WHERE credential_id = ?",
            (int(sign_count), iso(utcnow()), credential_id))

    def throne_state(self, actor) -> dict:
        """Résumé du trône : alertes, actions en attente, statistiques de
        l'Empire."""
        self._require(actor, "throne.view")
        pending = self.db.query_one(
            "SELECT COUNT(*) AS n FROM pending_actions WHERE status = 'En attente'")
        unread = self.control.unread_count(actor) if self.control else 0
        return {"alerts": unread, "pending": pending["n"],
                "stats": self.empire.stats(actor)}
