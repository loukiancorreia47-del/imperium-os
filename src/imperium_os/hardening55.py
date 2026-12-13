"""Durcissement V5.5 « Sans relâche » — primitives de robustesse/sécurité.

Bibliothèque standard uniquement. Ce module regroupe, sans dépendre de la
base ni de l'interface web (branchements documentés en fin de docstring) :

1. **Signature du paquet de mise à jour** (HMAC-SHA256 + manifeste JSON :
   version, empreinte SHA-256 du ZIP, taille, date, identifiant de clé).
   Politique par défaut ``strict`` : paquet non signé ou signature
   invalide = refus avant toute extraction. Politique ``permissive`` :
   l'absence de signature est tolérée avec avertissement explicite, mais
   une signature présente et invalide (ou une empreinte qui ne correspond
   pas) reste un refus — jamais d'installation silencieuse d'un paquet
   altéré. Limite honnête : HMAC est symétrique, la clé de signature et
   la clé de vérification sont la même ; elle doit rester sur la machine
   de Sa Majesté (générée localement, fichier 0600) et ne jamais voyager
   avec le ZIP. Cela protège contre un ZIP substitué/altéré par un tiers
   (dépôt compromis, transfert), pas contre qui détient déjà la clé.
   Anti-rétrogradation optionnelle via ``current_version``.

2. **Inspection ZIP bornée** (traversée, chemins absolus/Windows,
   symlinks/périphériques, doublons, chiffrement, bombes de
   décompression par taille et par ratio) et **validation de forme du
   payload du Pont Impérial** avant import.

3. **HTTPS local guidé** : génération d'un certificat auto-signé ECDSA
   P-256 en bibliothèque standard pure (aucun openssl requis), diagnostic
   TLS testable (paire cert/clé, dates, SAN, poignée de main réelle en
   mémoire), détection d'openssl et instructions exactes. Limite honnête :
   auto-signé = avertissement navigateur tant que le certificat n'est pas
   importé dans le magasin de confiance de la machine ; le chiffrement,
   lui, est réel dès la première connexion acceptée.

4. **Récupération après crash** : écritures atomiques (temporaire +
   fsync + remplacement), nettoyage borné des temporaires orphelins de
   notre convention de nommage, JSON avec sauvegarde de repli et
   quarantaine du corrompu, diagnostic SQLite en lecture seule et
   réessais bornés sur base verrouillée (jamais de suppression des
   fichiers -wal/-shm : ils font partie de la base).

5. **Limiteur de débit** à fenêtre glissante, sûr en concurrence et à
   mémoire bornée (branchement connexion/chat laissé au coordinateur).

Branchements attendus du coordinateur (fichiers hors domaine V5.5) :
- ``empire30.V3Service.update_apply`` : avant extraction, appeler
  ``verify_update_package(zip_bytes, manifeste_ou_None, cle)`` puis
  ``inspect_zip_package(zip_bytes)`` ; exposer dans l'UI le manifeste
  (fichier ``.manifest.json`` à côté du ZIP) et la génération de clé.
- Routes/UI HTTPS : ``tls_diagnostic`` pour la page diagnostic,
  ``generate_self_signed_cert`` + ``https_setup_instructions`` pour un
  assistant « Activer HTTPS » ; le démarrage CLI est déjà branché
  (``--make-cert``, ``--check-tls`` dans ``__main__``).
- ``RateLimiter`` : connexion (par IP+identifiant) et chat (par compte).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import secrets
import shutil
import sqlite3
import ssl
import struct
import subprocess
import threading
import time
import zipfile
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

UPDATE_FORMAT = "imperium-mise-a-jour/1"
BRIDGE_FORMAT = "imperium-pont/1"
_TEMP_MARKER = ".imperium-tmp-"
_MAX_MANIFEST_BYTES = 64 * 1024
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?(?:[-+.].*)?$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


class HardeningError(ValueError):
    """Refus/erreur affichable du durcissement (jamais un crash)."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Écritures atomiques et récupération après crash
# ---------------------------------------------------------------------------

def _fsync_dir(directory: Path) -> None:
    if os.name != "posix":
        return
    try:
        fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write_bytes(path, data: bytes, mode: int = 0o600) -> Path:
    """Écrit ``data`` de façon atomique : temporaire dans le même dossier,
    fsync, puis remplacement. Un crash laisse l'ancien fichier intact ou
    un temporaire orphelin reconnaissable (``recover_orphan_temps``),
    jamais un fichier tronqué à la place définitive."""
    if not isinstance(data, (bytes, bytearray)):
        raise HardeningError("atomic_write_bytes attend des octets.")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / (target.name + _TEMP_MARKER + secrets.token_hex(8))
    try:
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        try:
            view = memoryview(bytes(data))
            while view:
                written = os.write(fd, view)
                view = view[written:]
            os.fsync(fd)
        finally:
            os.close(fd)
        if os.name == "posix":
            os.chmod(tmp, mode)
        os.replace(tmp, target)
        _fsync_dir(target.parent)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    return target


def atomic_write_text(path, text: str, mode: int = 0o600) -> Path:
    """Écrit un texte UTF-8 de façon atomique (voir ``atomic_write_bytes``)."""
    if not isinstance(text, str):
        raise HardeningError("atomic_write_text attend du texte.")
    return atomic_write_bytes(path, text.encode("utf-8"), mode=mode)


def recover_orphan_temps(directory, max_age_seconds: float = 3600,
                         dry_run: bool = False, now: float | None = None) -> dict:
    """Nettoie les temporaires orphelins de *notre* convention de nommage.

    Bornes strictes : dossier non récursif, fichiers réguliers uniquement
    (jamais de symlink suivi ni supprimé), nom contenant le marqueur
    ``.imperium-tmp-``, âge minimal respecté (un temporaire récent peut
    appartenir à une écriture en cours). Tout le reste est ignoré."""
    root = Path(directory)
    report = {"directory": str(root), "removed": [], "kept": [],
              "errors": [], "dry_run": bool(dry_run)}
    if not root.is_dir() or root.is_symlink():
        report["errors"].append("Dossier absent ou lien symbolique : rien fait.")
        return report
    moment = time.time() if now is None else now
    for entry in sorted(root.iterdir()):
        if _TEMP_MARKER not in entry.name:
            continue
        try:
            if entry.is_symlink() or not entry.is_file():
                report["kept"].append(entry.name)
                continue
            age = moment - entry.stat().st_mtime
            if age < max(0.0, float(max_age_seconds)):
                report["kept"].append(entry.name)
                continue
            if not dry_run:
                entry.unlink()
            report["removed"].append(entry.name)
        except OSError as exc:
            report["errors"].append(f"{entry.name} : {exc}")
    return report


def write_json_atomic(path, payload, backup: bool = True) -> Path:
    """JSON atomique ; l'ancien contenu valide est conservé en ``.bak``."""
    target = Path(path)
    if backup and target.is_file() and not target.is_symlink():
        try:
            previous = target.read_bytes()
            json.loads(previous.decode("utf-8"))
            atomic_write_bytes(str(target) + ".bak", previous)
        except (OSError, ValueError, UnicodeDecodeError):
            pass  # ancien contenu illisible : pas de sauvegarde trompeuse
    text = json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True)
    return atomic_write_text(target, text + "\n")


def read_json_recover(path, quarantine: bool = False) -> tuple:
    """Lit un JSON ; si le principal est corrompu (crash), replie sur le
    ``.bak``. Retourne ``(valeur_ou_None, rapport)`` sans jamais lever
    pour un contenu malformé. ``quarantine=True`` renomme le fichier
    corrompu en ``.corrupt-<horodatage>`` au lieu de le laisser en place."""
    target = Path(path)
    report = {"path": str(target), "source": None, "errors": [],
              "quarantined": None}
    for candidate, label in ((target, "principal"),
                             (Path(str(target) + ".bak"), "sauvegarde")):
        try:
            raw = candidate.read_bytes()
        except OSError as exc:
            report["errors"].append(f"{label} illisible : {exc}")
            continue
        if len(raw) > 64 * 1024 * 1024:
            report["errors"].append(f"{label} trop volumineux, ignoré.")
            continue
        try:
            value = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            report["errors"].append(f"{label} corrompu : {exc}")
            if label == "principal" and quarantine and target.is_file() \
                    and not target.is_symlink():
                stamp = _utcnow().strftime("%Y%m%d%H%M%S")
                dest = Path(f"{target}.corrupt-{stamp}")
                counter = 1
                while dest.exists():
                    counter += 1
                    dest = Path(f"{target}.corrupt-{stamp}-{counter}")
                try:
                    os.replace(target, dest)
                    report["quarantined"] = str(dest)
                except OSError as exc2:
                    report["errors"].append(f"quarantaine impossible : {exc2}")
            continue
        report["source"] = label
        return value, report
    return None, report


def sqlite_diagnostic(path) -> dict:
    """Diagnostic SQLite en lecture seule, sans jamais modifier la base.

    Signale l'existence, la taille, ``quick_check``, le mode journal et
    la présence des fichiers -wal/-shm (à ne jamais supprimer à la main).
    Une base verrouillée est rapportée comme telle, pas « réparée »."""
    target = Path(path)
    report = {"path": str(target), "exists": target.is_file(),
              "size": 0, "quick_check": None, "journal_mode": None,
              "wal_present": Path(str(target) + "-wal").exists(),
              "shm_present": Path(str(target) + "-shm").exists(),
              "locked": False, "errors": []}
    if not report["exists"]:
        report["errors"].append("Base absente.")
        return report
    try:
        report["size"] = target.stat().st_size
    except OSError as exc:
        report["errors"].append(str(exc))
    try:
        # URI construite par as_uri() : un chemin contenant « ? » ou
        # « # » ne doit pas être relu comme des paramètres d'URI
        # (mode d'accès forgé ou diagnostic sur le mauvais fichier).
        uri = target.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=0.5)
        try:
            row = conn.execute("PRAGMA quick_check(10)").fetchone()
            report["quick_check"] = row[0] if row else None
            row = conn.execute("PRAGMA journal_mode").fetchone()
            report["journal_mode"] = row[0] if row else None
        finally:
            conn.close()
    except sqlite3.OperationalError as exc:
        report["locked"] = "locked" in str(exc).lower() \
            or "busy" in str(exc).lower()
        report["errors"].append(f"SQLite : {exc}")
    except sqlite3.Error as exc:
        report["errors"].append(f"SQLite : {exc}")
    return report


def run_with_sqlite_lock_retry(fn, attempts: int = 5,
                               base_delay: float = 0.05, sleep=time.sleep):
    """Exécute ``fn`` en réessayant (borné, backoff exponentiel plafonné)
    uniquement sur « database is locked » ; toute autre erreur remonte."""
    attempts = max(1, min(20, int(attempts)))
    delay = max(0.0, min(2.0, float(base_delay)))
    last = None
    for index in range(attempts):
        try:
            return fn()
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() \
                    and "busy" not in str(exc).lower():
                raise
            last = exc
            if index + 1 < attempts:
                sleep(min(2.0, delay * (2 ** index)))
    raise last


# ---------------------------------------------------------------------------
# Limiteur de débit (fenêtre glissante, concurrence, mémoire bornée)
# ---------------------------------------------------------------------------

class RateLimiter:
    """Au plus ``limit`` événements par clé et par fenêtre glissante.

    Sûr en concurrence (verrou unique), mémoire bornée par ``max_keys``
    (éviction de la clé la moins récemment active). ``allow`` retourne
    ``(autorisé, secondes_avant_nouvel_essai)``."""

    def __init__(self, limit: int = 10, window_seconds: float = 60.0,
                 max_keys: int = 10000):
        if int(limit) < 1 or float(window_seconds) <= 0 or int(max_keys) < 1:
            raise HardeningError("Paramètres de limite invalides.")
        self.limit = int(limit)
        self.window = float(window_seconds)
        self.max_keys = int(max_keys)
        self._hits: OrderedDict[str, deque] = OrderedDict()
        self._lock = threading.Lock()

    def allow(self, key, now: float | None = None) -> tuple:
        """Enregistre une tentative pour ``key`` si la fenêtre le permet.

        Sortie : ``(autorisé, secondes avant nouvel essai)``. ``now``
        est injectable pour les tests (horloge monotone par défaut).
        """
        moment = time.monotonic() if now is None else float(now)
        name = str(key)[:200]
        with self._lock:
            bucket = self._hits.get(name)
            if bucket is None:
                bucket = deque()
                self._hits[name] = bucket
                while len(self._hits) > self.max_keys:
                    self._hits.popitem(last=False)
            else:
                self._hits.move_to_end(name)
            cutoff = moment - self.window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                retry = max(0.0, bucket[0] + self.window - moment)
                return False, retry
            bucket.append(moment)
            return True, 0.0

    def reset(self, key=None) -> None:
        """Oublie les tentatives d'une clé, ou de toutes si ``key`` est None."""
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(str(key)[:200], None)

    def __len__(self) -> int:
        with self._lock:
            return len(self._hits)


# ---------------------------------------------------------------------------
# Signature du paquet de mise à jour (HMAC-SHA256 + manifeste)
# ---------------------------------------------------------------------------

def _coerce_key(key) -> bytes:
    """Clé de signature : octets bruts (≥ 32) ou hexadécimal (≥ 64 car.)."""
    if isinstance(key, (bytes, bytearray)):
        raw = bytes(key)
    elif isinstance(key, str):
        text = key.strip()
        if re.fullmatch(r"[0-9a-fA-F]{64,}", text):
            raw = bytes.fromhex(text)
        else:
            raw = text.encode("utf-8")
    else:
        raise HardeningError("Clé de signature absente ou de type invalide.")
    if len(raw) < 32:
        raise HardeningError(
            "Clé de signature trop courte (32 octets minimum) : générez-en "
            "une avec generate_update_key().")
    return raw


def key_id_of(key) -> str:
    """Identifiant public de la clé (ne révèle pas la clé)."""
    return hashlib.sha256(_coerce_key(key)).hexdigest()[:16]


def generate_update_key(path, force: bool = False) -> dict:
    """Génère la clé locale de signature (fichier hex, 0600, atomique).

    Refuse d'écraser une clé existante sans ``force=True`` : écraser la
    clé rend tous les paquets déjà signés invérifiables."""
    target = Path(path)
    if target.exists() and not force:
        raise HardeningError(
            f"Une clé existe déjà ({target}) : refus d'écraser sans force. "
            "La perdre ou la remplacer rend les anciens paquets "
            "invérifiables.")
    raw = secrets.token_bytes(32)
    atomic_write_text(target, raw.hex() + "\n", mode=0o600)
    return {"path": str(target), "key_id": key_id_of(raw)}


def load_update_key(path) -> bytes:
    """Charge la clé de signature des mises à jour depuis un fichier.

    Sortie : octets de clé. Lève ``HardeningError`` si le fichier
    est illisible ou la clé trop courte.
    """
    target = Path(path)
    try:
        text = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise HardeningError(f"Clé de signature illisible ({target}) : {exc}")
    return _coerce_key(text)


def _parse_version(version) -> tuple | None:
    if not isinstance(version, str):
        return None
    match = _VERSION_RE.match(version.strip())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)),
            int(match.group(3) or 0))


def _manifest_canonical(manifest: dict) -> bytes:
    body = {k: v for k, v in manifest.items() if k != "signature"}
    return json.dumps(body, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _manifest_signature(manifest: dict, raw_key: bytes) -> str:
    return hmac.new(raw_key, b"imperium-mise-a-jour/1\n"
                    + _manifest_canonical(manifest),
                    hashlib.sha256).hexdigest()


def sign_update_package(zip_bytes: bytes, version: str, key,
                        created_at: datetime | None = None,
                        signer: str = "") -> dict:
    """Manifeste signé d'un paquet de mise à jour (à livrer à côté du ZIP,
    par exemple ``imperium-os-5.5.0.zip.manifest.json``)."""
    if not isinstance(zip_bytes, (bytes, bytearray)) or not zip_bytes:
        raise HardeningError("Paquet vide ou illisible : signature refusée.")
    if _parse_version(version) is None:
        raise HardeningError(f"Version invalide : {version!r} (x.y.z attendu).")
    raw_key = _coerce_key(key)
    manifest = {
        "format": UPDATE_FORMAT,
        "version": version.strip(),
        "sha256": hashlib.sha256(bytes(zip_bytes)).hexdigest(),
        "size": len(zip_bytes),
        "created_at": _iso(created_at or _utcnow()),
        "key_id": key_id_of(raw_key),
    }
    if signer:
        manifest["signer"] = str(signer)[:100]
    manifest["signature"] = _manifest_signature(manifest, raw_key)
    return manifest


def _coerce_manifest(manifest) -> dict | None:
    if manifest is None:
        return None
    if isinstance(manifest, dict):
        return manifest
    if isinstance(manifest, (bytes, bytearray)):
        if len(manifest) > _MAX_MANIFEST_BYTES:
            raise HardeningError("Manifeste trop volumineux : refus.")
        try:
            manifest = bytes(manifest).decode("utf-8")
        except UnicodeDecodeError:
            raise HardeningError("Manifeste illisible (UTF-8) : refus.")
    if isinstance(manifest, str):
        if len(manifest.encode("utf-8")) > _MAX_MANIFEST_BYTES:
            raise HardeningError("Manifeste trop volumineux : refus.")
        try:
            parsed = json.loads(manifest)
        except ValueError:
            raise HardeningError("Manifeste illisible (JSON) : refus.")
        if not isinstance(parsed, dict):
            raise HardeningError("Manifeste invalide (objet attendu) : refus.")
        return parsed
    raise HardeningError("Manifeste de type invalide : refus.")


def verify_update_package(zip_bytes, manifest, key, policy: str = "strict",
                          current_version: str | None = None,
                          allow_downgrade: bool = False,
                          max_age_days: float | None = None,
                          now: datetime | None = None) -> dict:
    """Vérifie un paquet AVANT installation. Lève ``HardeningError`` en cas
    de refus ; retourne sinon un rapport {ok, signed, version, sha256,
    warnings}. Politiques : ``strict`` (défaut, signature obligatoire),
    ``permissive`` (absence tolérée avec avertissement, invalidité
    toujours refusée)."""
    if policy not in ("strict", "permissive"):
        raise HardeningError(f"Politique inconnue : {policy!r}.")
    if not isinstance(zip_bytes, (bytes, bytearray)) or not zip_bytes:
        raise HardeningError("Paquet vide ou illisible : installation refusée.")
    digest = hashlib.sha256(bytes(zip_bytes)).hexdigest()
    parsed = _coerce_manifest(manifest)
    if parsed is None:
        if policy == "strict":
            raise HardeningError(
                "Paquet non signé : installation refusée (politique "
                "stricte). Signez le ZIP avec la clé locale ou basculez "
                "explicitement en politique permissive.")
        return {"ok": True, "signed": False, "version": None,
                "sha256": digest,
                "warnings": ["Paquet NON SIGNÉ accepté par politique "
                             "permissive : origine non prouvée."]}
    warnings = []
    if parsed.get("format") != UPDATE_FORMAT:
        raise HardeningError("Manifeste d'un format inconnu : refus.")
    version = parsed.get("version")
    if _parse_version(version) is None:
        raise HardeningError("Version du manifeste invalide : refus.")
    claimed = parsed.get("sha256")
    if not isinstance(claimed, str) or not _HEX64_RE.match(claimed) \
            or not hmac.compare_digest(claimed, digest):
        raise HardeningError(
            "Empreinte du paquet différente du manifeste : le ZIP a été "
            "modifié ou substitué, installation refusée.")
    if parsed.get("size") != len(zip_bytes):
        raise HardeningError("Taille du paquet incohérente : refus.")
    raw_key = _coerce_key(key)
    if parsed.get("key_id") not in (None, key_id_of(raw_key)):
        raise HardeningError(
            "Manifeste signé par une autre clé (key_id différent) : refus.")
    signature = parsed.get("signature")
    if not isinstance(signature, str) or not _HEX64_RE.match(signature) \
            or not hmac.compare_digest(
                signature, _manifest_signature(parsed, raw_key)):
        raise HardeningError(
            "Signature du paquet absente ou invalide : installation "
            "refusée. Le paquet ne vient pas du détenteur de la clé locale.")
    created_raw = parsed.get("created_at")
    try:
        created = datetime.fromisoformat(str(created_raw).replace("Z", "+00:00"))
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        raise HardeningError("Date du manifeste illisible : refus.")
    moment = now or _utcnow()
    if created > moment + timedelta(days=1):
        warnings.append("Manifeste daté dans le futur : horloge à vérifier.")
    if max_age_days is not None and \
            (moment - created).total_seconds() > float(max_age_days) * 86400:
        raise HardeningError(
            f"Paquet trop ancien (plus de {max_age_days} jours) : refus.")
    if current_version is not None and not allow_downgrade:
        current = _parse_version(current_version)
        if current is not None and _parse_version(version) < current:
            raise HardeningError(
                f"Rétrogradation refusée : paquet v{version} plus ancien "
                f"que l'installation v{current_version}.")
    return {"ok": True, "signed": True, "version": version,
            "sha256": digest, "warnings": warnings}


def sign_update_file(zip_path, manifest_path, version: str, key,
                     signer: str = "") -> dict:
    """Signe un ZIP de mise à jour et écrit son manifeste à côté.

    Sortie : le manifeste (dict). Le manifeste est public (0644) :
    c'est la signature HMAC qui prouve l'origine, pas le secret.
    """
    data = Path(zip_path).read_bytes()
    manifest = sign_update_package(data, version, key, signer=signer)
    atomic_write_text(manifest_path,
                      json.dumps(manifest, ensure_ascii=False, indent=1,
                                 sort_keys=True) + "\n", mode=0o644)
    return manifest


def verify_update_file(zip_path, manifest_path, key, **kwargs) -> dict:
    """Vérifie un ZIP et son manifeste avant installation.

    Mêmes règles que ``verify_update_package`` ; manifeste absent
    = paquet non signé (refusé en politique stricte).
    """
    data = Path(zip_path).read_bytes()
    manifest = None
    if manifest_path and Path(manifest_path).is_file():
        manifest = Path(manifest_path).read_bytes()
    return verify_update_package(data, manifest, key, **kwargs)


# ---------------------------------------------------------------------------
# Inspection ZIP bornée (avant toute extraction)
# ---------------------------------------------------------------------------

def inspect_zip_package(zip_bytes, max_entries: int = 10000,
                        max_total_bytes: int = 200 * 1024 * 1024,
                        max_file_bytes: int = 50 * 1024 * 1024,
                        max_ratio: float = 100.0,
                        verify_crc: bool = False) -> dict:
    """Refuse les archives dangereuses avant extraction : traversée,
    chemins absolus ou Windows (``C:``, antislash), symlinks et
    périphériques Unix, doublons (insensibles à la casse, pour Windows),
    entrées chiffrées, bombes (taille totale/par fichier/ratio)."""
    if not isinstance(zip_bytes, (bytes, bytearray)) or not zip_bytes:
        raise HardeningError("Archive vide ou illisible.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(bytes(zip_bytes)))
        infos = archive.infolist()
    except (zipfile.BadZipFile, OSError, EOFError, struct.error,
            NotImplementedError, RuntimeError, ValueError) as exc:
        # NotImplementedError : version ZIP mutée (fuzz V5.5).
        raise HardeningError(f"Archive ZIP illisible : {exc}")
    if len(infos) > max_entries:
        raise HardeningError(
            f"Trop d'entrées dans l'archive ({len(infos)} > {max_entries}).")
    seen: dict[str, str] = {}
    total = 0
    compressed = 0
    for info in infos:
        name = info.filename
        if not name or len(name) > 1024 or any(ord(c) < 32 for c in name):
            raise HardeningError(f"Nom d'entrée anormal : {name!r}.")
        if "\\" in name or name.startswith("/") \
                or re.match(r"^[A-Za-z]:", name):
            raise HardeningError(
                f"Chemin d'entrée refusé (absolu/Windows) : {name!r}.")
        parts = name.rstrip("/").split("/")
        if any(part in ("..", "") for part in parts):
            raise HardeningError(f"Traversée de chemin refusée : {name!r}.")
        folded = name.rstrip("/").casefold()
        if folded in seen:
            raise HardeningError(
                f"Entrée en double (risque d'écrasement) : {name!r}.")
        seen[folded] = name
        if info.flag_bits & 0x1:
            raise HardeningError(f"Entrée chiffrée refusée : {name!r}.")
        if info.compress_type not in (zipfile.ZIP_STORED,
                                      zipfile.ZIP_DEFLATED,
                                      zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            raise HardeningError(
                f"Méthode de compression refusée : {name!r}.")
        if info.create_system == 3:  # Unix : type dans les bits hauts
            mode = (info.external_attr >> 16) & 0o170000
            if mode and mode not in (0o100000, 0o040000):
                raise HardeningError(
                    f"Entrée spéciale refusée (symlink/périphérique) : "
                    f"{name!r}.")
        if info.file_size > max_file_bytes:
            raise HardeningError(
                f"Fichier trop volumineux dans l'archive : {name!r} "
                f"({info.file_size} octets).")
        total += info.file_size
        compressed += max(1, info.compress_size)
        if total > max_total_bytes:
            raise HardeningError(
                "Archive décompressée trop volumineuse (bombe possible).")
        if info.file_size > 1024 * 1024 and info.compress_size > 0 and \
                info.file_size / info.compress_size > max_ratio:
            raise HardeningError(
                f"Ratio de compression suspect (bombe possible) : {name!r}.")
    if total > 10 * 1024 * 1024 and compressed > 0 \
            and total / compressed > max_ratio:
        raise HardeningError("Ratio global suspect (bombe possible).")
    if verify_crc:
        try:
            bad = archive.testzip()
        except Exception as exc:
            raise HardeningError(f"Archive illisible à la décompression : {exc}")
        if bad is not None:
            raise HardeningError(f"CRC invalide dans l'archive : {bad!r}.")
    roots = sorted({i.filename.split("/")[0] for i in infos
                    if "/" in i.filename})
    return {"entries": len(infos), "total_bytes": total,
            "compressed_bytes": compressed,
            "ratio": round(total / max(1, compressed), 2), "roots": roots}


# ---------------------------------------------------------------------------
# Pont Impérial : validation de forme + signature (avant import)
# ---------------------------------------------------------------------------

_BRIDGE_SECTIONS = ("decisions", "documents", "personnel", "departments",
                    "tasks", "notes", "journal", "reigns", "audit_recent")


def validate_bridge_payload(payload, max_bytes: int = 32 * 1024 * 1024,
                            max_items: int = 10000,
                            max_string: int = 200000) -> dict:
    """Valide la *forme* d'un payload du Pont sans l'importer : types,
    bornes, sections connues. Retourne {ok, errors, warnings, items} —
    l'appelant refuse en bloc si ``ok`` est faux (rien à moitié importé)."""
    errors: list[str] = []
    warnings: list[str] = []
    if isinstance(payload, (bytes, bytearray)):
        if len(payload) > max_bytes:
            return {"ok": False, "errors": ["Payload trop volumineux."],
                    "warnings": [], "items": 0}
        try:
            payload = bytes(payload).decode("utf-8")
        except UnicodeDecodeError:
            return {"ok": False, "errors": ["Payload non UTF-8."],
                    "warnings": [], "items": 0}
    if isinstance(payload, str):
        if len(payload.encode("utf-8")) > max_bytes:
            return {"ok": False, "errors": ["Payload trop volumineux."],
                    "warnings": [], "items": 0}
        try:
            payload = json.loads(payload)
        except ValueError:
            return {"ok": False, "errors": ["JSON illisible."],
                    "warnings": [], "items": 0}
    if not isinstance(payload, dict):
        return {"ok": False, "errors": ["Objet JSON attendu."],
                "warnings": [], "items": 0}
    if payload.get("format") != BRIDGE_FORMAT:
        errors.append(f"Format inattendu : {payload.get('format')!r}.")
    for field in ("hash", "signature"):
        value = payload.get(field)
        if value is not None and not (isinstance(value, str)
                                      and _HEX64_RE.match(value)):
            errors.append(f"Champ {field} malformé.")
    items = 0
    for section in _BRIDGE_SECTIONS:
        value = payload.get(section)
        if value is None:
            continue
        if not isinstance(value, list):
            errors.append(f"Section {section} : liste attendue.")
            continue
        items += len(value)
        if len(value) > max_items:
            errors.append(f"Section {section} trop volumineuse.")
            continue
        for index, entry in enumerate(value):
            if not isinstance(entry, dict):
                errors.append(f"{section}[{index}] : objet attendu.")
                break
            bad = [k for k, v in entry.items()
                   if not isinstance(k, str) or len(k) > 100
                   or (isinstance(v, str) and len(v) > max_string)
                   or isinstance(v, (dict, list))]
            if bad:
                errors.append(f"{section}[{index}] : champs malformés "
                              f"{bad[:3]}.")
                break
    if items > max_items:
        errors.append("Payload trop volumineux (nombre d'éléments).")
    known = set(_BRIDGE_SECTIONS) | {"format", "version", "exported_at",
                                     "exported_by", "hash", "signature"}
    unknown = sorted(set(payload) - known)
    if unknown:
        warnings.append(f"Champs inconnus ignorés : {unknown[:5]}.")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "items": items}


def verify_bridge_signature(payload, key) -> bool:
    """Vérifie hash + signature HMAC d'un payload du Pont (même
    canonicalisation que l'export existant), sans lever d'exception."""
    try:
        if isinstance(payload, (bytes, bytearray)):
            payload = json.loads(bytes(payload).decode("utf-8"))
        elif isinstance(payload, str):
            payload = json.loads(payload)
        if not isinstance(payload, dict):
            return False
        body = {k: v for k, v in payload.items()
                if k not in ("hash", "signature")}
        canonical = json.dumps(body, ensure_ascii=False, sort_keys=True)
        claimed_hash = payload.get("hash") or ""
        actual_hash = hashlib.sha256(canonical.encode()).hexdigest()
        if not hmac.compare_digest(str(claimed_hash), actual_hash):
            return False
        raw = key.encode() if isinstance(key, str) else bytes(key)
        expected = hmac.new(raw, canonical.encode(),
                            hashlib.sha256).hexdigest()
        return hmac.compare_digest(str(payload.get("signature") or ""),
                                   expected)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Validateurs partagés (liaison Ollama locale)
# ---------------------------------------------------------------------------

_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-:/]{0,79}$")


def validate_model_name(model) -> str:
    """Valide un nom de modèle Ollama (ex. ``qwen2.5:7b``).

    Sortie : nom nettoyé. Lève ``HardeningError`` sinon — le nom
    part dans une requête HTTP, il ne doit contenir ni espace ni
    caractère de contrôle.
    """
    name = model.strip() if isinstance(model, str) else ""
    if not _MODEL_RE.match(name):
        raise HardeningError(
            "Nom de modèle invalide (ex. qwen2.5 ou qwen2.5:7b).")
    return name


def validate_ollama_url(url) -> str:
    """URL Ollama locale uniquement (anti-SSRF) : loopback, réseau privé
    ou nom .local ; ni identifiants, ni fragment, port valide."""
    if not isinstance(url, str):
        raise HardeningError("URL Ollama invalide : texte attendu.")
    cleaned = url.strip().rstrip("/")
    if not cleaned or len(cleaned) > 500 \
            or any(ord(c) < 33 or ord(c) == 127 for c in cleaned):
        raise HardeningError("URL Ollama invalide (caractères interdits).")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc \
            or parsed.username or parsed.password or parsed.fragment:
        raise HardeningError(
            "URL Ollama invalide : http(s)://hôte:port attendu, sans "
            "identifiants (ex. http://127.0.0.1:11434).")
    try:
        port = parsed.port
    except ValueError:
        raise HardeningError("URL Ollama invalide : port illisible.")
    if port is not None and not 1 <= port <= 65535:
        raise HardeningError("URL Ollama invalide : port hors bornes.")
    host = (parsed.hostname or "").lower()
    local_ok = host in ("localhost",) or host.endswith(".local")
    if not local_ok:
        try:
            addr = ipaddress.ip_address(host)
            local_ok = (addr.is_loopback or addr.is_private) and not (
                addr.is_link_local or addr.is_reserved
                or addr.is_multicast or addr.is_unspecified)
        except ValueError:
            local_ok = False
    if not local_ok:
        raise HardeningError(
            "URL Ollama refusée : la liaison NOVA OS reste locale "
            "(127.0.0.1, réseau privé ou nom .local).")
    return cleaned


# ---------------------------------------------------------------------------
# HTTPS local : certificat auto-signé ECDSA P-256 (stdlib pure) + diagnostic
# ---------------------------------------------------------------------------
# Construction documentée honnêtement : courbe NIST P-256, signature
# ECDSA-SHA256 avec k déterministe RFC 6979 (HMAC-SHA256), encodage DER
# X.509 v3 écrit à la main. Aucune dépendance openssl. Ce n'est pas une
# autorité de certification : le navigateur avertira tant que le
# certificat n'est pas importé dans le magasin de confiance local.

_P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_P256_A = _P256_P - 3
_P256_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_P256_G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
           0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)
_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def _ec_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % _P256_P == 0:
        return None
    if p1 == p2:
        slope = (3 * x1 * x1 + _P256_A) * pow(2 * y1, -1, _P256_P) % _P256_P
    else:
        slope = (y2 - y1) * pow(x2 - x1, -1, _P256_P) % _P256_P
    x3 = (slope * slope - x1 - x2) % _P256_P
    y3 = (slope * (x1 - x3) - y1) % _P256_P
    return x3, y3


def _ec_mul(scalar: int, point=_P256_G):
    result = None
    addend = point
    while scalar:
        if scalar & 1:
            result = _ec_add(result, addend)
        addend = _ec_add(addend, addend)
        scalar >>= 1
    return result


def _rfc6979_k(private: int, digest: bytes) -> int:
    """k déterministe RFC 6979 (HMAC-SHA256) pour P-256."""
    bx = private.to_bytes(32, "big")
    bh = (int.from_bytes(digest, "big") % _P256_N).to_bytes(32, "big")
    v = b"\x01" * 32
    k = b"\x00" * 32
    k = hmac.new(k, v + b"\x00" + bx + bh, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    k = hmac.new(k, v + b"\x01" + bx + bh, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac.new(k, v, hashlib.sha256).digest()
        candidate = int.from_bytes(v, "big")
        if 1 <= candidate < _P256_N:
            return candidate
        k = hmac.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()


def _ecdsa_sign(private: int, message: bytes) -> tuple:
    digest = hashlib.sha256(message).digest()
    z = int.from_bytes(digest, "big")
    while True:
        k = _rfc6979_k(private, digest)
        r = _ec_mul(k)[0] % _P256_N
        if r == 0:
            digest = hashlib.sha256(digest).digest()
            continue
        s = (pow(k, -1, _P256_N) * (z + r * private)) % _P256_N
        if s == 0:
            digest = hashlib.sha256(digest).digest()
            continue
        if s > _P256_N // 2:  # forme basse canonique
            s = _P256_N - s
        return r, s


def _der_length(length: int) -> bytes:
    if length < 128:
        return bytes([length])
    raw = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _der(tag: int, content: bytes) -> bytes:
    return bytes([tag]) + _der_length(len(content)) + content


def _der_seq(*parts: bytes) -> bytes:
    return _der(0x30, b"".join(parts))


def _der_int(value: int) -> bytes:
    raw = value.to_bytes(max(1, (value.bit_length() + 7) // 8), "big")
    if raw[0] & 0x80:
        raw = b"\x00" + raw
    return _der(0x02, raw)


def _der_oid(dotted: str) -> bytes:
    numbers = [int(n) for n in dotted.split(".")]
    body = bytes([40 * numbers[0] + numbers[1]])
    for number in numbers[2:]:
        chunk = [number & 0x7F]
        number >>= 7
        while number:
            chunk.append(0x80 | (number & 0x7F))
            number >>= 7
        body += bytes(reversed(chunk))
    return _der(0x06, body)


def _der_utf8(text: str) -> bytes:
    return _der(0x0C, text.encode("utf-8"))


def _der_ia5(text: str) -> bytes:
    return _der(0x16, text.encode("ascii"))


def _der_time(moment: datetime) -> bytes:
    moment = moment.astimezone(timezone.utc)
    if 1950 <= moment.year < 2050:
        return _der(0x17, moment.strftime("%y%m%d%H%M%SZ").encode("ascii"))
    return _der(0x18, moment.strftime("%Y%m%d%H%M%SZ").encode("ascii"))


def _der_name(common_name: str) -> bytes:
    return _der_seq(
        _der(0x31, _der_seq(_der_oid("2.5.4.3"), _der_utf8(common_name))),
        _der(0x31, _der_seq(_der_oid("2.5.4.10"),
                            _der_utf8("IMPERIUM OS"))))


def _pem(label: str, der: bytes) -> str:
    encoded = base64.b64encode(der).decode("ascii")
    lines = [encoded[i:i + 64] for i in range(0, len(encoded), 64)]
    return f"-----BEGIN {label}-----\n" + "\n".join(lines) \
        + f"\n-----END {label}-----\n"


_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?)*$")


def generate_self_signed_cert(cert_path, key_path,
                              hostnames=("localhost", "127.0.0.1", "::1"),
                              days: int = 825, force: bool = False,
                              common_name: str = "localhost") -> dict:
    """Génère certificat + clé ECDSA P-256 auto-signés (stdlib pure).

    Clé écrite en 0600, écritures atomiques, refus d'écraser sans
    ``force``. Le certificat couvre les noms/IP en SAN (c'est le SAN que
    le navigateur vérifie, pas le CN)."""
    if not 1 <= int(days) <= 3650:
        raise HardeningError("Durée du certificat : 1 à 3650 jours.")
    names = []
    for host in hostnames or ():
        host = str(host).strip()
        try:
            ipaddress.ip_address(host)
            names.append(host)
            continue
        except ValueError:
            pass
        if not _HOSTNAME_RE.match(host):
            raise HardeningError(f"Nom d'hôte invalide pour le SAN : {host!r}.")
        names.append(host.lower())
    if not names:
        raise HardeningError("Au moins un nom d'hôte (SAN) est requis.")
    if not _HOSTNAME_RE.match(str(common_name)):
        raise HardeningError("Nom commun (CN) invalide.")
    cert_target, key_target = Path(cert_path), Path(key_path)
    for target in (cert_target, key_target):
        if target.exists() and not force:
            raise HardeningError(
                f"{target} existe déjà : refus d'écraser sans force.")
    private = secrets.randbelow(_P256_N - 1) + 1
    public = _ec_mul(private)
    public_bytes = b"\x04" + public[0].to_bytes(32, "big") \
        + public[1].to_bytes(32, "big")
    now = _utcnow()
    not_before = now - timedelta(days=1)  # tolérance d'horloge
    not_after = now + timedelta(days=int(days))
    sig_alg = _der_seq(_der_oid("1.2.840.10045.4.3.2"))  # ecdsa-with-SHA256
    san_entries = []
    for host in names:
        try:
            san_entries.append(_der(0x87, ipaddress.ip_address(host).packed))
        except ValueError:
            san_entries.append(_der(0x82, host.encode("ascii")))
    extensions = _der(0xA3, _der_seq(
        _der_seq(_der_oid("2.5.29.19"), _der(0x01, b"\xff"),
                 _der(0x04, _der_seq())),                      # CA:FALSE
        _der_seq(_der_oid("2.5.29.15"), _der(0x01, b"\xff"),
                 _der(0x04, _der(0x03, b"\x07\x80"))),          # digitalSignature
        _der_seq(_der_oid("2.5.29.37"),
                 _der(0x04, _der_seq(_der_oid("1.3.6.1.5.5.7.3.1")))),  # serverAuth
        _der_seq(_der_oid("2.5.29.17"),
                 _der(0x04, _der_seq(*san_entries))),
    ))
    tbs = _der_seq(
        _der(0xA0, _der_int(2)),                                # v3
        _der_int(int.from_bytes(secrets.token_bytes(16), "big") | (1 << 120)),
        sig_alg,
        _der_name(common_name),                                 # émetteur
        _der_seq(_der_time(not_before), _der_time(not_after)),
        _der_name(common_name),                                 # sujet
        _der_seq(_der_seq(_der_oid("1.2.840.10045.2.1"),
                          _der_oid("1.2.840.10045.3.1.7")),
                 _der(0x03, b"\x00" + public_bytes)),
        extensions,
    )
    r, s = _ecdsa_sign(private, tbs)
    certificate = _der_seq(tbs, sig_alg,
                           _der(0x03, b"\x00" + _der_seq(_der_int(r),
                                                         _der_int(s))))
    private_der = _der_seq(
        _der_int(1),
        _der(0x04, private.to_bytes(32, "big")),
        _der(0xA0, _der_oid("1.2.840.10045.3.1.7")),
        _der(0xA1, _der(0x03, b"\x00" + public_bytes)),
    )
    atomic_write_text(key_target, _pem("EC PRIVATE KEY", private_der),
                      mode=0o600)
    atomic_write_text(cert_target, _pem("CERTIFICATE", certificate),
                      mode=0o644)
    return {"cert": str(cert_target), "key": str(key_target),
            "hostnames": names, "not_before": _iso(not_before),
            "not_after": _iso(not_after), "algorithm": "ECDSA P-256"}


# -- lecture DER minimale (diagnostic, ne lève jamais) -----------------------

def _read_tlv(data: bytes, offset: int):
    if offset + 2 > len(data):
        raise ValueError("TLV tronqué")
    tag = data[offset]
    first = data[offset + 1]
    pos = offset + 2
    if first & 0x80:
        count = first & 0x7F
        if count == 0 or count > 4 or pos + count > len(data):
            raise ValueError("longueur DER invalide")
        length = int.from_bytes(data[pos:pos + count], "big")
        pos += count
    else:
        length = first
    if pos + length > len(data):
        raise ValueError("TLV dépasse le tampon")
    return tag, pos, length, pos + length


def _tlv_children(data: bytes, start: int, end: int):
    children = []
    pos = start
    while pos < end and len(children) < 64:
        tag, content, length, nxt = _read_tlv(data, pos)
        children.append((tag, content, length))
        pos = nxt
    return children


def _parse_der_time(tag: int, raw: bytes):
    text = raw.decode("ascii")
    if tag == 0x17:  # UTCTime
        year = int(text[0:2])
        year += 2000 if year < 50 else 1900
        rest = text[2:]
    else:
        year = int(text[0:4])
        rest = text[4:]
    return datetime(year, int(rest[0:2]), int(rest[2:4]), int(rest[4:6]),
                    int(rest[6:8]), int(rest[8:10]), tzinfo=timezone.utc)


def _parse_der_name(data: bytes, start: int, length: int) -> dict:
    found = {}
    for _tag, rdn_start, rdn_len in _tlv_children(data, start, start + length):
        for _t, pair_start, pair_len in _tlv_children(
                data, rdn_start, rdn_start + rdn_len):
            fields = _tlv_children(data, pair_start, pair_start + pair_len)
            if len(fields) != 2:
                continue
            oid_raw = data[fields[0][1]:fields[0][1] + fields[0][2]]
            value = data[fields[1][1]:fields[1][1] + fields[1][2]]
            try:
                text = value.decode("utf-8", "replace")
            except Exception:
                continue
            if oid_raw == bytes([0x55, 0x04, 0x03]):
                found["cn"] = text
            elif oid_raw == bytes([0x55, 0x04, 0x0A]):
                found["o"] = text
    return found


def _parse_certificate_pem(text: str) -> dict:
    match = re.search(r"-----BEGIN CERTIFICATE-----(.+?)-----END CERTIFICATE-----",
                      text, re.S)
    if not match:
        raise ValueError("bloc CERTIFICATE absent")
    der = base64.b64decode(re.sub(r"\s+", "", match.group(1)), validate=True)
    tag, content, length, _ = _read_tlv(der, 0)
    if tag != 0x30:
        raise ValueError("certificat non-SEQUENCE")
    parts = _tlv_children(der, content, content + length)
    if len(parts) < 3 or parts[0][0] != 0x30:
        raise ValueError("structure de certificat inattendue")
    tbs_start, tbs_len = parts[0][1], parts[0][2]
    fields = _tlv_children(der, tbs_start, tbs_start + tbs_len)
    index = 1 if fields and fields[0][0] == 0xA0 else 0
    # série, algorithme, émetteur, validité, sujet, clé publique, [extensions]
    issuer = _parse_der_name(der, fields[index + 2][1], fields[index + 2][2])
    validity = _tlv_children(der, fields[index + 3][1],
                             fields[index + 3][1] + fields[index + 3][2])
    not_before = _parse_der_time(validity[0][0],
                                 der[validity[0][1]:validity[0][1] + validity[0][2]])
    not_after = _parse_der_time(validity[1][0],
                                der[validity[1][1]:validity[1][1] + validity[1][2]])
    subject = _parse_der_name(der, fields[index + 4][1], fields[index + 4][2])
    san = []
    for field in fields[index + 6:]:
        if field[0] != 0xA3:
            continue
        outer = _tlv_children(der, field[1], field[1] + field[2])
        if not outer:
            continue
        for _t, ext_start, ext_len in _tlv_children(
                der, outer[0][1], outer[0][1] + outer[0][2]):
            ext = _tlv_children(der, ext_start, ext_start + ext_len)
            if len(ext) < 2:
                continue
            oid_raw = der[ext[0][1]:ext[0][1] + ext[0][2]]
            if oid_raw != bytes([0x55, 0x1D, 0x11]):  # subjectAltName
                continue
            value_field = ext[-1]
            inner = der[value_field[1]:value_field[1] + value_field[2]]
            itag, icontent, ilen, _ = _read_tlv(inner, 0)
            for gtag, gstart, glen in _tlv_children(
                    inner, icontent, icontent + ilen):
                raw = inner[gstart:gstart + glen]
                if gtag == 0x82:
                    san.append(raw.decode("ascii", "replace"))
                elif gtag == 0x87:
                    try:
                        san.append(str(ipaddress.ip_address(raw)))
                    except ValueError:
                        pass
    return {"subject": subject, "issuer": issuer, "san": san,
            "not_before": not_before, "not_after": not_after,
            "self_signed": subject == issuer and bool(subject)}


def tls_diagnostic(cert_path, key_path=None, hostnames=()) -> dict:
    """Diagnostic TLS complet et testable, sans jamais lever pour des
    fichiers malformés : existence, permissions de la clé, dates, SAN,
    couverture des noms demandés, paire cert/clé et poignée de main TLS
    réelle en mémoire (client faisant confiance au certificat)."""
    cert_target = Path(cert_path) if cert_path else None
    key_target = Path(key_path) if key_path else None
    report = {"cert": str(cert_target or ""), "key": str(key_target or ""),
              "ok": False, "errors": [], "warnings": [],
              "subject": {}, "issuer": {}, "san": [], "self_signed": None,
              "not_before": None, "not_after": None, "days_left": None,
              "pair_loads": False, "handshake_ok": False,
              "tls_version": None, "openssl": openssl_available()}
    if cert_target is None or not cert_target.is_file():
        report["errors"].append("Certificat introuvable.")
        return report
    if key_target is not None and not key_target.is_file():
        report["errors"].append("Clé privée introuvable.")
    if key_target is not None and key_target.is_file() and os.name == "posix":
        mode = key_target.stat().st_mode & 0o777
        if mode & 0o077:
            report["warnings"].append(
                f"Clé privée lisible par d'autres comptes (mode "
                f"{oct(mode)}) : chmod 600 recommandé.")
    try:
        info = _parse_certificate_pem(
            cert_target.read_text(encoding="utf-8", errors="strict"))
        report.update(subject=info["subject"], issuer=info["issuer"],
                      san=info["san"], self_signed=info["self_signed"],
                      not_before=_iso(info["not_before"]),
                      not_after=_iso(info["not_after"]))
        now = _utcnow()
        report["days_left"] = (info["not_after"] - now).days
        if now < info["not_before"]:
            report["errors"].append("Certificat pas encore valide.")
        if now > info["not_after"]:
            report["errors"].append("Certificat expiré : régénérez-le.")
        elif report["days_left"] < 30:
            report["warnings"].append(
                f"Certificat expire dans {report['days_left']} jours.")
        if info["self_signed"]:
            report["warnings"].append(
                "Certificat auto-signé : le navigateur affichera un "
                "avertissement tant qu'il n'est pas importé dans le "
                "magasin de confiance de la machine (le chiffrement, "
                "lui, est réel).")
        covered = {name.lower() for name in info["san"]}
        for host in hostnames or ():
            if str(host).lower() not in covered:
                report["warnings"].append(
                    f"« {host} » absent des SAN du certificat : le "
                    "navigateur refusera ce nom.")
    except Exception as exc:
        report["errors"].append(f"Certificat illisible : {exc}")
    if key_target is not None and key_target.is_file() \
            and not report["errors"]:
        try:
            server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            server_ctx.load_cert_chain(str(cert_target), str(key_target))
            report["pair_loads"] = True
            client_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            client_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            client_ctx.load_verify_locations(cafile=str(cert_target))
            client_ctx.check_hostname = False
            incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
            server = server_ctx.wrap_bio(outgoing, incoming, server_side=True)
            client = client_ctx.wrap_bio(incoming, outgoing,
                                         server_hostname="localhost")
            done = False
            for _ in range(50):
                done = True
                for endpoint in (client, server):
                    try:
                        endpoint.do_handshake()
                    except ssl.SSLWantReadError:
                        done = False
                if done:
                    break
            # Ne pas annoncer une poignée de main réussie si la boucle
            # s'est épuisée sans que les deux côtés aient terminé.
            if not done:
                raise ssl.SSLError("poignée de main incomplète")
            report["handshake_ok"] = True
            report["tls_version"] = client.version()
        except Exception as exc:
            report["errors"].append(
                f"Paire certificat/clé ou poignée de main en échec : {exc}")
    report["ok"] = not report["errors"] and (
        key_target is None or report["handshake_ok"])
    return report


def openssl_available() -> dict:
    """Détection d'openssl (jamais requise : génération stdlib intégrée)."""
    path = shutil.which("openssl")
    if not path:
        return {"available": False, "path": "", "version": ""}
    try:
        result = subprocess.run([path, "version"], capture_output=True,
                                text=True, timeout=2)
        version = (result.stdout or result.stderr).strip()[:120]
    except Exception:
        version = ""
    return {"available": True, "path": path, "version": version}


def https_setup_instructions(cert_path="data/imperium-cert.pem",
                             key_path="data/imperium-key.pem",
                             host="127.0.0.1", port=8787) -> str:
    """Instructions exactes HTTPS local (Windows d'abord, machine de
    Sa Majesté), avec l'avertissement navigateur honnête."""
    return (
        "HTTPS LOCAL — marche à suivre\n"
        "1. Générer le certificat (aucun outil externe requis) :\n"
        "   python -m imperium_os --make-cert data\n"
        "   (alternative openssl, si installé :\n"
        "   openssl req -x509 -newkey rsa:2048 -nodes -days 825 "
        f"-keyout {key_path} -out {cert_path} "
        "-subj \"/CN=localhost\" "
        "-addext \"subjectAltName=DNS:localhost,IP:127.0.0.1\")\n"
        "2. Vérifier la paire avant de démarrer :\n"
        f"   python -m imperium_os --check-tls --cert {cert_path} "
        f"--key {key_path}\n"
        "3. Démarrer en HTTPS :\n"
        f"   python -m imperium_os --host {host} --port {port} "
        f"--cert {cert_path} --key {key_path}\n"
        f"   puis ouvrir https://localhost:{port}/\n"
        "4. Avertissement navigateur — honnête : le certificat est "
        "auto-signé, le navigateur ne peut pas vérifier qui l'a émis et "
        "affichera « connexion non privée » la première fois. Le trafic "
        "est chiffré dès que vous acceptez. Pour supprimer "
        "l'avertissement, importez le certificat (jamais la clé) dans "
        "le magasin « Autorités de certification racines de confiance » "
        "de Windows (certmgr.msc) ou de votre navigateur.\n"
        "5. La clé privée ne quitte jamais cette machine : ne la "
        "partagez pas, ne la mettez ni dans Git ni dans le Pont."
    )
