"""Durcissement V7.5 — Gardien des Systèmes, domaine sécurité + 3D.

Bibliothèque standard uniquement, aucune écriture en base, aucun
réseau. Ce module regroupe les correctifs *prêts à brancher* issus du
pentest V7.5 sur les nouveautés V7 (ordonnanceur, règles avancées,
rapports programmés, recherche fédérée, nonce CSP, archivage froid,
quotas). Les fichiers ``empire70.py`` / ``web70.py`` / ``scheduler.py``
/ ``security.py`` sont hors du périmètre de la mission V7.5 (le
coordinateur intègre) : chaque fonction ci-dessous est donc conçue
comme un remplacement direct, testé, du morceau vulnérable, avec le
défaut d'origine documenté.

Défauts prouvés par ``tests/test_pentest_v75.py`` (base temporaire) :

1. Règles avancées : actions dupliquées acceptées (5× la même action
   = 5 missions/tâches/rapports par déclenchement), marqueur
   anti-doublon contournable via une métrique que l'action modifie
   elle-même (``rapports_archives`` + action ``rapport`` : chaque
   déclenchement change la métrique, donc le marqueur, donc
   redéclenche — jusqu'au plafond de 96/jour × 100 règles × 5
   actions). ``validate_rule_spec_strict`` + ``rule_marker75``
   ferment les deux.
2. Archivage froid : décompression non bornée (un ZIP de ~20 Kio
   expandant 20 Mio est accepté ; la borne de 64 Mio ne porte que
   sur le compressé), entrées dupliquées acceptées, ``entry`` du
   manifeste non contraint au chemin attendu, payloads malformés =
   exceptions non rattrapées (500) et fichier de restauration
   partiel laissé en 0640. ``read_cold_archive_safe`` +
   ``write_restored_db_safe`` bornent tout, nettoient en cas
   d'échec et écrivent en 0600.
3. Recherche fédérée : corps entiers chargés et normalisés en Python
   (50 documents de 240 Kio ≈ 1,3 s par requête, répétable par un
   AGENT). ``SEARCH_BODY_SCAN_CHARS`` + ``normalize_capped`` +
   ``excerpt_around`` donnent la borne à appliquer en SQL
   (``substr(body, 1, N)``) et l'extrait centré sur le terme.
4. État de l'ordonnanceur : ``owner_token`` exposé à tout rôle
   ``scheduler.view`` (AGENT inclus). ``scheduler_status_public``
   le retire.
5. Divers : href ``javascript:`` non filtré par le seul échappement
   HTML (``safe_internal_href``), injection de formule CSV avec
   espaces de tête (``csv_cell_safe75``), rafales d'appels coûteux
   sans limite (``RateLimiter`` borné en mémoire).

Rien ici ne prétend être branché tant que le coordinateur ne l'a pas
intégré : voir le rapport V7.5 pour la liste exacte des branchements.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import os
import re
import sqlite3
import threading
import time
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path

# ------------------------------------------------------------------ bornes
MAX_COLD_COMPRESSED_BYTES = 64 * 1024 * 1024
MAX_COLD_ENTRIES = 64
MAX_COLD_ENTRY_BYTES = 32 * 1024 * 1024        # décompressé, par entrée
MAX_COLD_TOTAL_BYTES = 96 * 1024 * 1024        # décompressé, total
MAX_COLD_MANIFEST_BYTES = 1024 * 1024
MAX_COLD_RATIO = 200                           # décompressé / compressé
MAX_COLD_ROWS_PER_TABLE = 20000
MAX_COLD_COLUMNS = 128
MAX_COLD_CELL_CHARS = 1_000_000
MAX_COLD_BLOB_BYTES = 8 * 1024 * 1024
SEARCH_BODY_SCAN_CHARS = 20000                 # substr() côté SQL
MAX_RULE_CONDITIONS = 10
MAX_RULE_ACTIONS = 5
MAX_RULE_GROUPS = 4
MAX_RULE_TEXT_CHARS = 300
MAX_RULE_NAME_CHARS = 200

# Métriques qu'une action de règle modifie elle-même : les inclure
# dans le marqueur anti-doublon rend le marqueur auto-contournable.
VOLATILE_RULE_FIELDS = frozenset({
    "rapports_archives",       # action « rapport »
    "notifications_non_lues",  # action « notification »
    "taches_ouvertes",         # action « tache »
    "taches_en_cours",         # action « tache » (statut initial)
    "missions_en_file",        # action « mission_gardien »
    "fichiers_total",
    "espace_base_mo",          # toute écriture fait grossir la base
})

_COLUMN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_HREF_RE = re.compile(
    r"^/[A-Za-z0-9][A-Za-z0-9/_.\-]*"
    r"(\?[A-Za-z0-9_=&%.\-+~]*)?(#[A-Za-z0-9_\-]*)?$")


class Hardening75Error(ValueError):
    """Refus propre, message affichable en français."""


# ------------------------------------------------------------- href sûr
def safe_internal_href(value) -> str | None:
    """Chemin interne sûr ou ``None``.

    L'échappement HTML ne neutralise pas ``javascript:`` / ``data:``
    / ``//evil`` dans un attribut ``href`` : seule une liste blanche
    de forme le fait. Refuse aussi antislash, espaces, contrôles,
    guillemets et tout schéma.
    """
    if not isinstance(value, str):
        return None
    href = value.strip()
    if not href or len(href) > 500 or href != value:
        return None
    if href.startswith("//") or "\\" in href or ":" in href.split("?")[0]:
        return None
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in href):
        return None
    return href if _HREF_RE.match(href) else None


# ------------------------------------------------------------- CSV sûr
def csv_cell_safe75(value) -> str:
    """Neutralise l'injection de formule, espaces de tête compris.

    Excel/LibreOffice ignorent les espaces et tabulations avant un
    ``=`` : ``" =cmd"`` doit être préfixé comme ``"=cmd"``.
    """
    cell = "" if value is None else str(value)
    stripped = cell.lstrip(" \t\r\n")
    if stripped[:1] in ("=", "+", "-", "@", "|", "%"):
        return "'" + cell
    return cell


# ------------------------------------------------- règles avancées strictes
def validate_rule_spec_strict(spec, actions, rule_fields, rule_ops,
                              rule_actions):
    """Validation stricte d'une règle avancée (remplace la V7).

    Différences avec ``empire70.V70Service.validate_rule_spec`` :
    - aucun tronquage silencieux (``op=">=garbage"`` refusé, pas
      ramené à ``">="`` ; champ/action trop longs refusés) ;
    - ``value`` booléen refusé (``True`` n'est pas l'entier 1) ;
    - ``negate`` doit être un vrai booléen (``"false"`` refusé,
      pas interprété comme vrai) ;
    - actions dupliquées refusées (une action par type) ;
    - longueurs de listes bornées *avant* itération (anti-DoS).
    Retourne ``(spec_propre, actions_propres)`` comme la V7.
    """
    if not isinstance(spec, dict):
        raise Hardening75Error("Spécification de règle mal formée.")
    total = [0]

    def clean_conditions(raw):
        """Aide locale : voir le contexte de la fonction englobante."""
        if not isinstance(raw, list) or not raw \
                or len(raw) > MAX_RULE_CONDITIONS:
            raise Hardening75Error(
                f"Conditions : 1 à {MAX_RULE_CONDITIONS} requises.")
        cleaned = []
        for condition in raw:
            if not isinstance(condition, dict):
                raise Hardening75Error("Condition mal formée.")
            field, op = condition.get("field"), condition.get("op")
            if not isinstance(field, str) or field not in rule_fields:
                raise Hardening75Error(
                    f"Champ de condition inconnu : {field!r}.")
            if not isinstance(op, str) or op not in rule_ops:
                raise Hardening75Error(f"Opérateur inconnu : {op!r}.")
            value = condition.get("value")
            if isinstance(value, bool) or not isinstance(value, int):
                # Le formulaire web envoie des chaînes : accepter une
                # chaîne d'entier strict, rien d'autre.
                if isinstance(value, str) and re.fullmatch(
                        r"-?\d{1,7}", value.strip()):
                    value = int(value)
                else:
                    raise Hardening75Error(
                        "Valeur de condition : entier attendu.")
            if not -1_000_000 <= value <= 1_000_000:
                raise Hardening75Error("Valeur de condition hors bornes.")
            if field == "heure" and not 0 <= value <= 23:
                raise Hardening75Error("Heure de condition : 0 à 23.")
            if field == "jour_semaine" and not 0 <= value <= 6:
                raise Hardening75Error("Jour de semaine : 0 à 6.")
            negate = condition.get("negate", False)
            if not isinstance(negate, bool):
                raise Hardening75Error("Négation : booléen attendu.")
            total[0] += 1
            if total[0] > MAX_RULE_CONDITIONS:
                raise Hardening75Error(
                    f"Trop de conditions (maximum {MAX_RULE_CONDITIONS}).")
            cleaned.append({"field": field, "op": op, "value": value,
                            "negate": negate})
        return cleaned

    def clean_group(raw, depth):
        """Aide locale : voir le contexte de la fonction englobante."""
        if depth > 1:
            raise Hardening75Error("Groupes de conditions trop imbriqués.")
        if not isinstance(raw, dict):
            raise Hardening75Error("Groupe de conditions mal formé.")
        logic = raw.get("logic", "all")
        if logic not in ("all", "any"):
            raise Hardening75Error("Logique inconnue (all = ET, any = OU).")
        group = {"logic": logic,
                 "conditions": clean_conditions(raw.get("conditions"))}
        subgroups = raw.get("groups") or []
        if subgroups:
            if not isinstance(subgroups, list) \
                    or len(subgroups) > MAX_RULE_GROUPS:
                raise Hardening75Error("Groupes de conditions hors bornes.")
            group["groups"] = [clean_group(g, depth + 1) for g in subgroups]
        return group

    clean_spec = clean_group(spec, 0)
    if not isinstance(actions, list) \
            or not 1 <= len(actions) <= MAX_RULE_ACTIONS:
        raise Hardening75Error(
            f"Une règle exige 1 à {MAX_RULE_ACTIONS} actions.")
    clean_actions, seen_kinds = [], set()
    for action in actions:
        if not isinstance(action, dict):
            raise Hardening75Error("Action mal formée.")
        kind = action.get("kind")
        if not isinstance(kind, str) or kind not in rule_actions:
            raise Hardening75Error(f"Action inconnue : {kind!r}.")
        if kind in seen_kinds:
            raise Hardening75Error(
                f"Action dupliquée refusée : {kind} (une par type).")
        seen_kinds.add(kind)
        text = action.get("text", "")
        if not isinstance(text, str):
            raise Hardening75Error("Texte d'action : chaîne attendue.")
        clean_actions.append(
            {"kind": kind, "text": text.strip()[:MAX_RULE_TEXT_CHARS]})
    return clean_spec, clean_actions


def rule_marker75(rule_id, day, relevant_metrics) -> str:
    """Marqueur anti-doublon non auto-contournable.

    Les métriques volatiles (modifiées par les actions elles-mêmes)
    sont exclues : si la condition ne porte que sur elles, le
    marqueur est ``règle + jour`` (un déclenchement par jour et par
    règle, le plafond quotidien et le refroidissement gardent leur
    rôle pour les autres cas).
    """
    stable = {k: v for k, v in (relevant_metrics or {}).items()
              if k not in VOLATILE_RULE_FIELDS}
    return hashlib.sha256(json.dumps(
        [int(rule_id), str(day), stable], sort_keys=True).encode()
    ).hexdigest()


def rule_spec_is_sound(spec, actions, rule_fields, rule_ops,
                       rule_actions) -> bool:
    """True si un spec déjà en base passe la validation stricte.

    À utiliser dans ``run_rules`` : une règle corrompue (spec importé,
    base altérée) doit être journalisée et sautée, pas lever un
    ``KeyError`` qui bloque les règles de tous les propriétaires.
    """
    try:
        validate_rule_spec_strict(spec, actions, rule_fields, rule_ops,
                                  rule_actions)
        return True
    except (Hardening75Error, TypeError, ValueError):
        return False


# ------------------------------------------- état ordonnanceur public
def scheduler_status_public(status) -> dict:
    """État d'ordonnanceur sans jeton propriétaire ni erreur brute.

    ``Scheduler.status()`` expose ``owner_token`` (et sa copie
    persistée) à tout rôle ``scheduler.view`` ; ce jeton sert à
    réclamer/finaliser les créneaux, il n'a rien à faire dans une
    page. L'erreur est tronquée (elle peut contenir un chemin).
    """
    status = dict(status or {})
    public = {k: v for k, v in status.items()
              if k not in ("owner_token", "persisted")}
    if public.get("last_error"):
        public["last_error"] = str(public["last_error"])[:200]
    jobs = []
    for job in public.get("jobs") or []:
        job = dict(job)
        result = dict(job.get("last_result") or {})
        if result.get("detail"):
            result["detail"] = str(result["detail"])[:200]
        job["last_result"] = result
        jobs.append(job)
    public["jobs"] = jobs
    recent = []
    for run in public.get("recent_runs") or []:
        run = {k: v for k, v in dict(run).items()
               if k != "owner_token"}
        for key in ("detail", "error"):
            if run.get(key):
                run[key] = str(run[key])[:200]
        recent.append(run)
    if "recent_runs" in public:
        public["recent_runs"] = recent
    return public


# ------------------------------------------------- recherche fédérée bornée
def normalize_capped(text, max_chars=SEARCH_BODY_SCAN_CHARS) -> str:
    """Normalisation accent-insensible bornée en longueur d'entrée."""
    text = ("" if text is None else str(text))[:max_chars].lower()
    text = (text.replace("œ", "oe").replace("æ", "ae")
            .replace("ß", "ss").replace("’", "'"))
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


def excerpt_around(body, needle, width=180) -> str:
    """Extrait centré sur la première occurrence (normalisée)."""
    body = "" if body is None else str(body)
    if not needle:
        return body.strip()[:width]
    haystack = normalize_capped(body, max(len(body), 1))
    index = haystack.find(needle)
    if index < 0:
        return body.strip()[:width]
    start = max(0, index - width // 3)
    excerpt = body[start:start + width].strip()
    return ("…" if start else "") + excerpt + \
        ("…" if start + width < len(body) else "")


# ------------------------------------------------------------- rate limit
class RateLimiter:
    """Fenêtre glissante en mémoire, bornée en nombre de clés.

    Pour les appels coûteux répétables par un compte authentifié
    (recherche fédérée, génération manuelle de rapport, exécution
    manuelle des règles). ``allow(key)`` retourne False au-delà de
    ``limit`` appels par ``window_seconds``. Les clés excédentaires
    les plus anciennes sont évincées : la mémoire reste bornée même
    sous des clés forgées.
    """

    def __init__(self, limit=30, window_seconds=60.0, max_keys=4096,
                 clock=time.monotonic):
        self.limit = max(1, int(limit))
        self.window = max(1.0, float(window_seconds))
        self.max_keys = max(16, int(max_keys))
        self._clock = clock
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key) -> bool:
        """Vrai si l'appel pour ``key`` est dans la limite de la fenêtre.

        Chaque appel accepté est compté ; les clés les plus anciennes
        sont évincées au-delà de ``max_keys`` (mémoire bornée).
        """
        key = str(key)[:200]
        now = self._clock()
        with self._lock:
            hits = [t for t in self._hits.get(key, [])
                    if now - t < self.window]
            if len(hits) >= self.limit:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            if len(self._hits) > self.max_keys:
                oldest = sorted(
                    self._hits,
                    key=lambda k: self._hits[k][-1] if self._hits[k]
                    else 0.0)
                for stale in oldest[:len(self._hits) - self.max_keys]:
                    self._hits.pop(stale, None)
            return True


# ------------------------------------------------------- archivage froid sûr
def _read_entry_capped(archive, info, cap):
    """Lit une entrée ZIP en flux, refus au-delà de ``cap`` octets."""
    chunks, total = [], 0
    with archive.open(info) as stream:
        while True:
            chunk = stream.read(min(1024 * 1024, cap + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > cap:
                raise Hardening75Error(
                    f"Entrée d'archive trop volumineuse décompressée : "
                    f"{info.filename}")
            chunks.append(chunk)
    return b"".join(chunks)


def _validate_payload(table, payload, expected_rows):
    if not isinstance(payload, dict):
        raise Hardening75Error(f"Contenu illisible pour {table}.")
    if payload.get("table") not in (None, table):
        raise Hardening75Error(f"Table incohérente dans l'archive : {table}")
    columns = payload.get("columns")
    if not isinstance(columns, list) or not columns \
            or len(columns) > MAX_COLD_COLUMNS:
        raise Hardening75Error(f"Colonnes invalides pour {table}.")
    if len(set(columns)) != len(columns) or any(
            not isinstance(c, str) or not _COLUMN_RE.match(c)
            for c in columns):
        raise Hardening75Error(f"Nom de colonne invalide pour {table}.")
    rows = payload.get("rows")
    if not isinstance(rows, list) or len(rows) > MAX_COLD_ROWS_PER_TABLE:
        raise Hardening75Error(f"Lignes invalides pour {table}.")
    if expected_rows is not None and len(rows) != expected_rows:
        raise Hardening75Error(f"Nombre de lignes incohérent : {table}")
    if not isinstance(payload.get("truncated", False), bool):
        raise Hardening75Error(f"Manifeste incohérent pour {table}.")
    for row in rows:
        if not isinstance(row, dict):
            raise Hardening75Error(f"Ligne mal formée pour {table}.")
        for value in row.values():
            if value is None or isinstance(value, (int, float)) \
                    and not isinstance(value, bool):
                if isinstance(value, float) and (
                        value != value or value in (float("inf"),
                                                    float("-inf"))):
                    raise Hardening75Error(
                        f"Valeur non finie pour {table}.")
                continue
            if isinstance(value, str):
                if len(value) > MAX_COLD_CELL_CHARS:
                    raise Hardening75Error(
                        f"Cellule trop volumineuse pour {table}.")
                continue
            if isinstance(value, dict) and set(value) == {"__blob_b64__"}:
                encoded = value["__blob_b64__"]
                if not isinstance(encoded, str) or len(encoded) > \
                        (MAX_COLD_BLOB_BYTES * 4 // 3 + 4):
                    raise Hardening75Error(f"BLOB invalide pour {table}.")
                try:
                    decoded = base64.b64decode(
                        encoded.encode("ascii"), validate=True)
                except (ValueError, binascii.Error, UnicodeEncodeError):
                    raise Hardening75Error(
                        f"BLOB base64 invalide pour {table}.")
                if len(decoded) > MAX_COLD_BLOB_BYTES:
                    raise Hardening75Error(f"BLOB trop volumineux : {table}")
                continue
            raise Hardening75Error(f"Valeur non restaurable pour {table}.")
    return payload


def read_cold_archive_safe(data, allowed_tables):
    """Vérifie une archive froide sans jamais décompresser sans borne.

    Remplace ``empire70.V70Service._read_cold_archive`` : bornes sur
    le décompressé (par entrée, total, ratio), entrées dupliquées /
    liens symboliques / entrées chiffrées refusés, ``entry`` contraint
    à ``tables/<table>.json``, structure des payloads validée avant
    toute écriture. Retourne ``(manifeste, {table: payload})``.
    """
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise Hardening75Error("Archive froide vide ou illisible.")
    if len(data) > MAX_COLD_COMPRESSED_BYTES:
        raise Hardening75Error("Archive froide trop volumineuse.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(bytes(data)))
    except zipfile.BadZipFile:
        raise Hardening75Error("Archive froide illisible (ZIP invalide).")
    infos = archive.infolist()
    if len(infos) > MAX_COLD_ENTRIES:
        raise Hardening75Error("Archive froide : trop d'entrées.")
    names = [info.filename for info in infos]
    if len(set(names)) != len(names):
        raise Hardening75Error("Archive froide : entrées dupliquées.")
    total_declared = 0
    for info in infos:
        name = info.filename
        parts = Path(name).parts
        if name.startswith(("/", "\\")) or ".." in parts \
                or "\\" in name or "\x00" in name:
            raise Hardening75Error(f"Chemin dangereux dans l'archive : {name}")
        if info.flag_bits & 0x1:
            raise Hardening75Error("Archive froide chiffrée refusée.")
        # Lien symbolique Unix stocké dans les attributs externes.
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise Hardening75Error(f"Lien symbolique refusé : {name}")
        if info.file_size > MAX_COLD_ENTRY_BYTES:
            raise Hardening75Error(
                f"Entrée trop volumineuse décompressée : {name}")
        total_declared += info.file_size
        if total_declared > MAX_COLD_TOTAL_BYTES:
            raise Hardening75Error(
                "Archive froide trop volumineuse décompressée (total).")
        if info.compress_size and info.file_size > \
                max(1024 * 1024, info.compress_size * MAX_COLD_RATIO):
            raise Hardening75Error(
                f"Ratio de compression suspect (bombe ZIP ?) : {name}")
    if "manifest.json" not in names:
        raise Hardening75Error("Manifeste absent de l'archive froide.")
    manifest_info = archive.getinfo("manifest.json")
    if manifest_info.file_size > MAX_COLD_MANIFEST_BYTES:
        raise Hardening75Error("Manifeste d'archive froide trop volumineux.")
    try:
        manifest = json.loads(_read_entry_capped(
            archive, manifest_info, MAX_COLD_MANIFEST_BYTES))
    except (ValueError, KeyError, zipfile.BadZipFile, RuntimeError):
        raise Hardening75Error("Manifeste illisible.")
    if not isinstance(manifest, dict) or \
            manifest.get("format") != "imperium-os-archive-froide-v1":
        raise Hardening75Error("Format d'archive froide inconnu.")
    tables = manifest.get("tables")
    if not isinstance(tables, dict) or len(tables) > len(allowed_tables):
        raise Hardening75Error("Manifeste d'archive froide incohérent.")
    payloads, total_read = {}, 0
    for table, info in tables.items():
        if table not in allowed_tables:
            raise Hardening75Error(f"Table non autorisée : {table}")
        if not isinstance(info, dict):
            raise Hardening75Error(f"Manifeste incohérent pour {table}.")
        entry = info.get("entry", "")
        if entry != f"tables/{table}.json" or entry not in names:
            raise Hardening75Error(f"Entrée inattendue pour {table} : {entry}")
        digest = info.get("sha256", "")
        if not isinstance(digest, str) or not _SHA256_RE.match(digest):
            raise Hardening75Error(f"Empreinte absente pour {table}.")
        raw = _read_entry_capped(
            archive, archive.getinfo(entry), MAX_COLD_ENTRY_BYTES)
        total_read += len(raw)
        if total_read > MAX_COLD_TOTAL_BYTES:
            raise Hardening75Error(
                "Archive froide trop volumineuse décompressée (total).")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise Hardening75Error(
                f"Empreinte SHA-256 invalide pour {table} : archive "
                "altérée, restauration refusée.")
        try:
            payload = json.loads(raw)
        except ValueError:
            raise Hardening75Error(f"Contenu illisible pour {table}.")
        rows_expected = info.get("rows")
        if not isinstance(rows_expected, int) \
                or isinstance(rows_expected, bool) or rows_expected < 0:
            raise Hardening75Error(f"Manifeste incohérent pour {table}.")
        payloads[table] = _validate_payload(table, payload, rows_expected)
    return manifest, payloads


def write_restored_db_safe(payloads, target_dir, stamp=None):
    """Écrit la base restaurée séparée : 0600, nettoyage si échec.

    Remplace le corps d'écriture de
    ``empire70.V70Service.restore_cold_archive`` : payloads supposés
    validés par ``read_cold_archive_safe`` (revalidés ici par
    prudence), aucun écrasement, fichier partiel supprimé en cas
    d'erreur, intégrité et comptes vérifiés avant retour.
    Retourne ``(chemin, {table: lignes})``.
    """
    for table, payload in payloads.items():
        _validate_payload(table, payload, len(payload.get("rows", [])))
    target = Path(target_dir)
    target.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    if not re.fullmatch(r"[A-Za-z0-9\-]{1,40}", str(stamp)):
        raise Hardening75Error("Horodatage de restauration invalide.")
    restored = target / f"imperium-restaure-{stamp}.db"
    if restored.exists() or restored.is_symlink():
        raise Hardening75Error(
            "Le fichier de restauration existe déjà : refus d'écraser.")
    # Création atomique en 0600 avant que SQLite n'écrive dedans.
    fd = os.open(str(restored), os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                 0o600)
    os.close(fd)
    try:
        conn = sqlite3.connect(str(restored))
        try:
            for table, payload in payloads.items():
                columns = payload["columns"]
                definitions = ", ".join(f'"{c}"' for c in columns)
                conn.execute(f'CREATE TABLE "{table}" ({definitions})')
                placeholders = ", ".join("?" for _ in columns)
                rows = []
                for row in payload["rows"]:
                    values = []
                    for column in columns:
                        value = row.get(column)
                        if isinstance(value, dict):
                            value = base64.b64decode(
                                value["__blob_b64__"].encode("ascii"),
                                validate=True)
                        values.append(value)
                    rows.append(tuple(values))
                conn.executemany(
                    f'INSERT INTO "{table}" VALUES ({placeholders})', rows)
            conn.commit()
            integrity = conn.execute(
                "PRAGMA integrity_check").fetchone()[0]
            counts = {table: conn.execute(
                f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                for table in payloads}
        finally:
            conn.close()
        expected = {t: len(p["rows"]) for t, p in payloads.items()}
        if integrity != "ok" or counts != expected:
            raise Hardening75Error(
                "Restauration non conforme au manifeste : fichier "
                "supprimé, base vivante intacte.")
    except BaseException:
        restored.unlink(missing_ok=True)
        raise
    try:
        os.chmod(str(restored), 0o600)
    except OSError:
        pass
    return str(restored), counts


# ------------------------------------------------- sondes HTML (audit/tests)
_INLINE_HANDLER_RE = re.compile(
    r"\son(click|change|input|submit|load|error|keydown|keyup|"
    r"mouseover|focus|blur)\s*=", re.IGNORECASE)
_HREF_ATTR_RE = re.compile(r"""\bhref\s*=\s*(?:"([^"]*)"|'([^']*)')""",
                           re.IGNORECASE)


def find_inline_handlers(html_text) -> list[str]:
    """Gestionnaires inline (interdits par ``script-src-attr 'none'``).

    Le contenu échappé (``&lt;img onerror=…&gt;``) est du texte, pas
    un gestionnaire : il est retiré avant analyse.
    """
    cleaned = re.sub(r"&lt;.*?&gt;", "", html_text or "",
                     flags=re.IGNORECASE | re.DOTALL)
    # JSON sûr 3D : < > échappés en \u003c/\u003e, jamais exécutés.
    cleaned = re.sub(r"\\u003c.*?\\u003e", "", cleaned,
                     flags=re.IGNORECASE | re.DOTALL)
    return [m.group(0).strip()
            for m in _INLINE_HANDLER_RE.finditer(cleaned)]


def find_unsafe_hrefs(html_text) -> list[str]:
    """href non internes (schéma, protocole-relatif, antislash)."""
    unsafe = []
    for match in _HREF_ATTR_RE.finditer(html_text or ""):
        href = match.group(1) if match.group(1) is not None \
            else match.group(2)
        if href.startswith(("#", "mailto:")):
            continue
        if safe_internal_href(href) is None:
            unsafe.append(href[:120])
    return unsafe
