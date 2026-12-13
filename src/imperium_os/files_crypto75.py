"""Chiffrement des fichiers gérés — IMPERIUM OS V7.5 (domaine D).

Bibliothèque standard uniquement, aucune dépendance au reste du projet :
API pure et testable, le coordinateur branche (``empire55`` / vues).

Construction (honnête, documentée, NON standardisée)
----------------------------------------------------
Même famille que le coffre existant (``security.vault_*``), avec des
étiquettes de domaine distinctes pour éviter toute réutilisation
croisée de clés entre coffre, sauvegarde chiffrée et fichiers :

1. Dérivation : ``material = PBKDF2-HMAC-SHA256(secret, sel, itérations,
   dklen=64)`` ; sel aléatoire 32 octets (``secrets.token_bytes``),
   itérations par défaut 600 000 (aligné coffre), bornées à la lecture
   entre 100 000 et 2 000 000 — un en-tête forgé ne peut ni imposer un
   coût astronomique (DoS) ni rétrograder silencieusement la dérivation.
2. Séparation de clés : ``enc_key = HMAC-SHA256(material,
   "imperium-file75-enc")``, ``mac_key = HMAC-SHA256(material,
   "imperium-file75-mac-key")``.
3. Chiffrement : flux pseudo-aléatoire HMAC-SHA256 en mode compteur,
   ``bloc_i = HMAC-SHA256(enc_key, "imperium-file75-stream" || nonce ||
   compteur_64bits_big_endian)``, XORé au clair. Nonce aléatoire
   128 bits, jamais réutilisé avec le même secret (sel + nonce frais à
   chaque chiffrement, y compris lors d'une rotation). Le compteur est
   un entier 64 bits : aucun débordement avant 2**64 blocs de 32 octets.
4. Intégrité : Encrypt-then-MAC sur tout le fichier,
   ``mac = HMAC-SHA256(mac_key, "imperium-file75-mac" || contexte_len ||
   contexte || en_tête || chiffré)``, comparé en temps constant
   (``hmac.compare_digest``) AVANT la libération du moindre octet de
   clair : le déchiffrement fait une première passe de vérification
   complète, puis seulement une seconde passe de déchiffrement. Sur un
   flux non repositionnable, le chiffré est d'abord spoolé dans un
   fichier temporaire anonyme (mémoire bornée, disque temporaire).
5. Contexte optionnel authentifié (non stocké) : le coordinateur peut
   lier un chiffré à son emplacement, p. ex.
   ``context=f"v55_file:{owner_id}:{file_id}"`` — déplacer le chiffré
   vers une autre ligne / un autre compte fait échouer le MAC.

Format versionné (en-tête authentifié par le MAC)
-------------------------------------------------
``MAGIC(8) || version(1) || kdf_id(1) || itérations(uint32 BE) ||
sel_len(1) || sel || nonce_len(1) || nonce || chunk_size(uint32 BE) ||
chiffré (même longueur que le clair) || MAC(32)``

``chunk_size`` ne décrit que le tampon de traitement en flux ; il est
authentifié mais n'influence pas le chiffré (le flux est continu, par
position absolue). Aucune longueur de clair n'est stockée : la
troncature ou l'allongement déplace le MAC et fait échouer la
vérification.

Limites assumées (à afficher telles quelles côté produit)
---------------------------------------------------------
- Construction maison prudente, pas un algorithme standardisé type
  AES-GCM / ChaCha20-Poly1305 (absents de la bibliothèque standard) :
  pas d'audit externe, pas de compatibilité avec un autre outil.
- Secret perdu = données perdues. Aucune clé de secours, aucun
  contournement : c'est le but, et c'est irréversible.
- Aucune protection si le serveur déverrouillé est compromis : pendant
  qu'un secret/clé est en mémoire, un attaquant qui exécute du code sur
  la machine lit le clair. Le chiffrement protège le repos (base volée,
  sauvegarde égarée), pas l'exécution.
- La taille du clair est visible (chiffré de même longueur + 100 octets
  d'en-tête/MAC) ; le nom, le type et les métadonnées restent en clair
  dans ``v55_files`` tant que le coordinateur ne les chiffre pas.
- Python ne garantit pas l'effacement mémoire des secrets (copies
  immuables) : on limite la durée de vie, on ne promet pas un zéroïsage.
- Débit borné par HMAC-SHA256 par bloc de 32 octets (mesuré dans le
  rapport V7.5) : adapté aux fichiers gérés (5 Mio max aujourd'hui),
  pas à de la vidéo de plusieurs Gio.

Erreurs : tout échec de déchiffrement (secret faux, contexte faux,
en-tête altéré, chiffré altéré, troncature, format inconnu, borne de
taille dépassée) lève la même ``FileCryptoError`` au même message
générique — aucun oracle distinguant la cause. Les erreurs d'appel du
chiffrement (secret trop court, paramètres hors bornes) sont
spécifiques : ce sont des erreurs de programmation, pas des oracles.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import os
import secrets
import struct
import tempfile
from dataclasses import dataclass
from pathlib import Path

MAGIC = b"IMPFCR75"
FORMAT_VERSION = 1
KDF_PBKDF2_SHA256 = 1

DEFAULT_ITERATIONS = 600_000
MIN_ITERATIONS = 100_000
MAX_ITERATIONS = 2_000_000
SALT_BYTES = 32
NONCE_BYTES = 16
MAC_BYTES = 32
DEFAULT_CHUNK_SIZE = 64 * 1024
MIN_CHUNK_SIZE = 4 * 1024
MAX_CHUNK_SIZE = 4 * 1024 * 1024
# Borne anti-DoS par défaut ; le coordinateur doit la resserrer au
# quota réel (v55 : 5 Mio/fichier, 25 Mio/compte).
DEFAULT_MAX_BYTES = 512 * 1024 * 1024
MAX_CONTEXT_BYTES = 1024
MIN_SECRET_CHARS = 12       # aligné sur la politique de mots de passe
MIN_SECRET_BYTES = 16       # clé brute fournie en bytes

_GENERIC = "Fichier chiffré illisible ou clé incorrecte."
_HEADER_FIXED = struct.Struct(">8sBBI")   # magic, version, kdf, itérations
_U32 = struct.Struct(">I")
_U64 = struct.Struct(">Q")


class FileCryptoError(ValueError):
    """Erreur de chiffrement/déchiffrement, message affichable.

    En déchiffrement le message est toujours générique (voir module)."""


@dataclass(frozen=True)
class FileHeader:
    """En-tête parsé (NON vérifié tant que le MAC n'est pas contrôlé)."""
    version: int
    kdf_id: int
    iterations: int
    salt: bytes
    nonce: bytes
    chunk_size: int
    header_size: int

    def to_bytes(self) -> bytes:
        """Sérialise l'en-tête au format du fichier (authentifié par le MAC)."""
        return (_HEADER_FIXED.pack(MAGIC, self.version, self.kdf_id,
                                   self.iterations)
                + bytes([len(self.salt)]) + self.salt
                + bytes([len(self.nonce)]) + self.nonce
                + _U32.pack(self.chunk_size))


# ------------------------------------------------------------------ secret
def _secret_bytes(secret) -> bytes:
    if isinstance(secret, str):
        if len(secret) < MIN_SECRET_CHARS:
            raise FileCryptoError(
                f"Secret trop court : {MIN_SECRET_CHARS} caractères "
                "minimum (la politique complète s'applique côté produit).")
        return secret.encode("utf-8")
    if isinstance(secret, (bytes, bytearray)):
        if len(secret) < MIN_SECRET_BYTES:
            raise FileCryptoError(
                f"Clé brute trop courte : {MIN_SECRET_BYTES} octets "
                "minimum.")
        return bytes(secret)
    raise FileCryptoError("Secret invalide : texte ou octets attendus.")


def _context_bytes(context) -> bytes:
    if context is None:
        return b""
    if isinstance(context, str):
        context = context.encode("utf-8")
    if not isinstance(context, (bytes, bytearray)):
        raise FileCryptoError("Contexte invalide : texte ou octets.")
    context = bytes(context)
    if len(context) > MAX_CONTEXT_BYTES:
        raise FileCryptoError("Contexte trop long.")
    return context


def _derive_keys(secret: bytes, salt: bytes,
                 iterations: int) -> tuple[bytes, bytes]:
    material = hashlib.pbkdf2_hmac("sha256", secret, salt, iterations,
                                   dklen=64)
    enc_key = hmac.digest(material, b"imperium-file75-enc", "sha256")
    mac_key = hmac.digest(material, b"imperium-file75-mac-key", "sha256")
    return enc_key, mac_key


def _mac_start(mac_key: bytes, context: bytes, header: bytes):
    mac = hmac.new(mac_key, b"imperium-file75-mac", hashlib.sha256)
    mac.update(_U32.pack(len(context)))
    mac.update(context)
    mac.update(header)
    return mac


# ------------------------------------------------------------------- flux
def _xor(data: bytes, stream: bytes) -> bytes:
    if len(data) != len(stream):
        stream = stream[:len(data)]
    if not data:
        return b""
    # XOR par grands entiers : implémentation C, très supérieure à la
    # boucle Python octet par octet du coffre sur de gros volumes.
    return (int.from_bytes(data, "big")
            ^ int.from_bytes(stream, "big")).to_bytes(len(data), "big")


class _Keystream:
    """Flux HMAC-compteur continu, indépendant du découpage en chunks."""

    def __init__(self, enc_key: bytes, nonce: bytes):
        self._key = enc_key
        self._prefix = b"imperium-file75-stream" + nonce
        self._counter = 0
        self._buffer = b""

    def take(self, length: int) -> bytes:
        """Retourne les ``length`` prochains octets du flux de chiffrement."""
        while len(self._buffer) < length:
            self._buffer += hmac.digest(
                self._key, self._prefix + _U64.pack(self._counter),
                "sha256")
            self._counter += 1
        out, self._buffer = self._buffer[:length], self._buffer[length:]
        return out

    def apply(self, data: bytes) -> bytes:
        """Chiffre/déchiffre ``data`` par XOR avec le flux (symétrique)."""
        return _xor(data, self.take(len(data)))


def _read_chunk(src, size: int) -> bytes:
    """Lit jusqu'à ``size`` octets (les flux courts sont recollés)."""
    parts = []
    remaining = size
    while remaining > 0:
        part = src.read(remaining)
        if not part:
            break
        if not isinstance(part, (bytes, bytearray)):
            raise FileCryptoError(_GENERIC)
        parts.append(bytes(part))
        remaining -= len(part)
    return b"".join(parts)


def _read_exactly(src, size: int) -> bytes:
    data = _read_chunk(src, size)
    if len(data) != size:
        raise FileCryptoError(_GENERIC)
    return data


def _write_all(dst, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = dst.write(view)
        if written is None:        # flux non bloquant « tout accepté »
            return
        if written <= 0:
            raise FileCryptoError("Écriture impossible (flux fermé ?).")
        view = view[written:]


def _bounded(value, default, low, high, label):
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise FileCryptoError(f"{label} invalide : entier attendu.")
    if not low <= value <= high:
        raise FileCryptoError(
            f"{label} hors bornes ({low} à {high}).")
    return value


# ------------------------------------------------------------------ en-tête
def _parse_header_bytes(prefix: bytes, read_more) -> FileHeader:
    """Parse un en-tête ; ``read_more(n)`` fournit la suite exacte.

    Toute anomalie -> erreur générique (pas d'oracle de format)."""
    try:
        if len(prefix) < _HEADER_FIXED.size:
            prefix += read_more(_HEADER_FIXED.size - len(prefix))
        magic, version, kdf_id, iterations = _HEADER_FIXED.unpack(
            prefix[:_HEADER_FIXED.size])
        rest = prefix[_HEADER_FIXED.size:]
        if magic != MAGIC or version != FORMAT_VERSION \
                or kdf_id != KDF_PBKDF2_SHA256:
            raise FileCryptoError(_GENERIC)
        if not MIN_ITERATIONS <= iterations <= MAX_ITERATIONS:
            raise FileCryptoError(_GENERIC)

        def take(n):
            """Aide locale : voir le contexte de la fonction englobante."""
            nonlocal rest
            if len(rest) < n:
                rest += read_more(n - len(rest))
            out, rest = rest[:n], rest[n:]
            return out

        salt_len = take(1)[0]
        if not 16 <= salt_len <= 64:
            raise FileCryptoError(_GENERIC)
        salt = take(salt_len)
        nonce_len = take(1)[0]
        if not 12 <= nonce_len <= 32:
            raise FileCryptoError(_GENERIC)
        nonce = take(nonce_len)
        chunk_size = _U32.unpack(take(4))[0]
        if not MIN_CHUNK_SIZE <= chunk_size <= MAX_CHUNK_SIZE:
            raise FileCryptoError(_GENERIC)
    except FileCryptoError:
        raise
    except Exception:
        raise FileCryptoError(_GENERIC) from None
    header = FileHeader(version, kdf_id, iterations, salt, nonce,
                        chunk_size, 0)
    return FileHeader(version, kdf_id, iterations, salt, nonce,
                      chunk_size, len(header.to_bytes()))


def looks_encrypted(prefix) -> bool:
    """Vrai si le préfixe porte le magic V7.5 (détection de migration).

    Ne prouve rien sur l'intégrité : seul le MAC le fait."""
    return isinstance(prefix, (bytes, bytearray)) \
        and bytes(prefix[:len(MAGIC)]) == MAGIC


def inspect_header(src) -> FileHeader:
    """Lit l'en-tête SANS vérifier le MAC (métadonnées non fiables).

    Utile pour décider d'une rotation ; ne jamais faire confiance aux
    valeurs avant un déchiffrement vérifié. Consomme l'en-tête du flux
    (repositionner ensuite si besoin)."""
    prefix = _read_chunk(src, _HEADER_FIXED.size)
    return _parse_header_bytes(
        prefix, lambda n: _read_exactly(src, n))


# --------------------------------------------------------------- chiffrement
def encrypt_stream(src, dst, secret, *, context=b"",
                   iterations=DEFAULT_ITERATIONS,
                   chunk_size=DEFAULT_CHUNK_SIZE,
                   max_bytes=DEFAULT_MAX_BYTES,
                   salt=None, nonce=None) -> dict:
    """Chiffre ``src`` vers ``dst`` en flux (mémoire bornée au chunk).

    ``salt``/``nonce`` injectables UNIQUEMENT pour les tests (vecteurs
    déterministes) : en production laisser ``None`` (aléatoire frais),
    sinon la réutilisation d'un couple (secret, nonce) casse le flux.
    Retourne tailles + SHA-256 du clair et du chiffré complet, calculés
    au fil de l'eau (branchement ``v55_files.sha256`` sans relecture).
    En cas de dépassement de ``max_bytes``, ``dst`` contient un début de
    chiffré inutilisable : à l'appelant de l'écarter (les helpers
    fichier écrivent en temporaire puis remplacent atomiquement)."""
    secret_b = _secret_bytes(secret)
    context_b = _context_bytes(context)
    iterations = _bounded(iterations, DEFAULT_ITERATIONS,
                          MIN_ITERATIONS, MAX_ITERATIONS, "Itérations")
    chunk_size = _bounded(chunk_size, DEFAULT_CHUNK_SIZE,
                          MIN_CHUNK_SIZE, MAX_CHUNK_SIZE, "Chunk")
    max_bytes = _bounded(max_bytes, DEFAULT_MAX_BYTES, 0,
                         2 ** 63 - 1, "Taille maximale")
    salt = secrets.token_bytes(SALT_BYTES) if salt is None else bytes(salt)
    nonce = secrets.token_bytes(NONCE_BYTES) if nonce is None \
        else bytes(nonce)
    if not 16 <= len(salt) <= 64 or not 12 <= len(nonce) <= 32:
        raise FileCryptoError("Sel ou nonce de longueur invalide.")
    header = FileHeader(FORMAT_VERSION, KDF_PBKDF2_SHA256, iterations,
                        salt, nonce, chunk_size, 0)
    header_bytes = header.to_bytes()
    enc_key, mac_key = _derive_keys(secret_b, salt, iterations)
    stream = _Keystream(enc_key, nonce)
    mac = _mac_start(mac_key, context_b, header_bytes)
    plain_hash = hashlib.sha256()
    cipher_hash = hashlib.sha256(header_bytes)
    _write_all(dst, header_bytes)
    total = 0
    while True:
        chunk = _read_chunk(src, chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise FileCryptoError(
                f"Fichier trop volumineux : maximum {max_bytes} octets.")
        plain_hash.update(chunk)
        ciphertext = stream.apply(chunk)
        mac.update(ciphertext)
        cipher_hash.update(ciphertext)
        _write_all(dst, ciphertext)
    tag = mac.digest()
    cipher_hash.update(tag)
    _write_all(dst, tag)
    return {"version": FORMAT_VERSION, "iterations": iterations,
            "plaintext_bytes": total,
            "ciphertext_bytes": len(header_bytes) + total + MAC_BYTES,
            "plaintext_sha256": plain_hash.hexdigest(),
            "ciphertext_sha256": cipher_hash.hexdigest()}


# ------------------------------------------------------------- déchiffrement
class _PreparedSource:
    """Source chiffrée repositionnable + longueur totale connue.

    Flux déjà repositionnable : utilisé tel quel (aucune copie).
    Sinon : spool dans un fichier temporaire anonyme, borné."""

    def __init__(self, src, max_ciphertext: int):
        self._spool = None
        self._start = 0
        try:
            self._start = src.tell()
            src.seek(0, os.SEEK_END)
            end = src.tell()
            src.seek(self._start, os.SEEK_SET)
            if end < self._start:
                raise OSError("position incohérente")
            self.length = end - self._start
            self.file = src
        except Exception:
            self._spool = tempfile.TemporaryFile(prefix="imperium75-")
            self.file = self._spool
            total = 0
            while True:
                chunk = _read_chunk(src, DEFAULT_CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_ciphertext:
                    self.close()
                    raise FileCryptoError(_GENERIC)
                _write_all(self._spool, chunk)
            self.length = total
        if self.length > max_ciphertext:
            self.close()
            raise FileCryptoError(_GENERIC)

    def rewind(self):
        """Repositionne la source au début du chiffré (seconde passe)."""
        self.file.seek(self._start, os.SEEK_SET)

    def close(self):
        """Ferme le fichier temporaire de spool s'il y en a un."""
        if self._spool is not None:
            self._spool.close()
            self._spool = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _verify_and_header(prepared: _PreparedSource, secret_b: bytes,
                       context_b: bytes):
    """Passe 1 : parse + MAC complet. Aucun clair n'est produit ici."""
    if prepared.length < _HEADER_FIXED.size + 1 + 16 + 1 + 12 + 4 \
            + MAC_BYTES:
        raise FileCryptoError(_GENERIC)
    prepared.rewind()
    header = _parse_header_bytes(
        _read_chunk(prepared.file, _HEADER_FIXED.size),
        lambda n: _read_exactly(prepared.file, n))
    if prepared.length < header.header_size + MAC_BYTES:
        raise FileCryptoError(_GENERIC)
    enc_key, mac_key = _derive_keys(secret_b, header.salt,
                                    header.iterations)
    mac = _mac_start(mac_key, context_b, header.to_bytes())
    ciphertext_len = prepared.length - header.header_size - MAC_BYTES
    remaining = ciphertext_len
    while remaining > 0:
        chunk = _read_chunk(prepared.file,
                            min(header.chunk_size, remaining))
        if not chunk:
            raise FileCryptoError(_GENERIC)
        mac.update(chunk)
        remaining -= len(chunk)
    tag = _read_exactly(prepared.file, MAC_BYTES)
    if not hmac.compare_digest(mac.digest(), tag):
        raise FileCryptoError(_GENERIC)
    return header, enc_key, ciphertext_len


def decrypt_stream(src, dst, secret, *, context=b"",
                   max_bytes=DEFAULT_MAX_BYTES) -> dict:
    """Déchiffre après vérification MAC complète (deux passes).

    Garantie centrale : si le MAC échoue, ``dst`` n'a reçu aucun octet.
    Si l'écriture de ``dst`` échoue en cours de passe 2, un clair
    partiel peut subsister dans ``dst`` (les helpers fichier passent
    par un temporaire atomique pour éviter cet état)."""
    try:
        secret_b = _secret_bytes(secret)
        context_b = _context_bytes(context)
        max_bytes = _bounded(max_bytes, DEFAULT_MAX_BYTES, 0,
                             2 ** 63 - 1, "Taille maximale")
    except FileCryptoError:
        # Même en déchiffrement, un secret manifestement invalide ne
        # doit pas se distinguer d'un secret faux.
        raise FileCryptoError(_GENERIC) from None
    overhead = _HEADER_FIXED.size + 1 + 64 + 1 + 32 + 4 + MAC_BYTES
    with _PreparedSource(src, max_bytes + overhead) as prepared:
        header, enc_key, ciphertext_len = _verify_and_header(
            prepared, secret_b, context_b)
        if ciphertext_len > max_bytes:
            raise FileCryptoError(_GENERIC)
        # Passe 2 seulement maintenant : intégrité établie.
        prepared.rewind()
        _read_exactly(prepared.file, header.header_size)
        stream = _Keystream(enc_key, header.nonce)
        plain_hash = hashlib.sha256()
        remaining = ciphertext_len
        while remaining > 0:
            chunk = _read_chunk(prepared.file,
                                min(header.chunk_size, remaining))
            if not chunk:      # fichier muté entre les deux passes
                raise FileCryptoError(_GENERIC)
            plain = stream.apply(chunk)
            plain_hash.update(plain)
            _write_all(dst, plain)
            remaining -= len(chunk)
    return {"version": header.version, "iterations": header.iterations,
            "plaintext_bytes": ciphertext_len,
            "ciphertext_bytes": header.header_size + ciphertext_len
            + MAC_BYTES,
            "plaintext_sha256": plain_hash.hexdigest()}


def rotate_stream(src, dst, old_secret, new_secret, *, context=b"",
                  new_context=None, iterations=DEFAULT_ITERATIONS,
                  chunk_size=DEFAULT_CHUNK_SIZE,
                  max_bytes=DEFAULT_MAX_BYTES) -> dict:
    """Re-chiffre sous un nouveau secret, sans clair sur disque.

    Vérifie d'abord l'ancien MAC en entier (aucun octet écrit dans
    ``dst`` si l'ancien secret/contexte est faux), puis déchiffre et
    re-chiffre en flux avec sel + nonce frais. ``new_context`` permet
    de changer le lien d'emplacement pendant la rotation."""
    try:
        old_b = _secret_bytes(old_secret)
        context_b = _context_bytes(context)
        max_bytes = _bounded(max_bytes, DEFAULT_MAX_BYTES, 0,
                             2 ** 63 - 1, "Taille maximale")
    except FileCryptoError:
        raise FileCryptoError(_GENERIC) from None
    # Valider le nouveau secret AVANT de toucher à dst.
    _secret_bytes(new_secret)
    overhead = _HEADER_FIXED.size + 1 + 64 + 1 + 32 + 4 + MAC_BYTES
    with _PreparedSource(src, max_bytes + overhead) as prepared:
        header, enc_key, ciphertext_len = _verify_and_header(
            prepared, old_b, context_b)
        if ciphertext_len > max_bytes:
            raise FileCryptoError(_GENERIC)

        class _PlainReader:
            """Présente le clair déchiffré comme un flux lisible."""
            def __init__(self):
                prepared.rewind()
                _read_exactly(prepared.file, header.header_size)
                self._stream = _Keystream(enc_key, header.nonce)
                self._remaining = ciphertext_len

            def read(self, size=-1):
                """Aide locale : voir le contexte de la fonction englobante."""
                if self._remaining <= 0:
                    return b""
                want = self._remaining if size is None or size < 0 \
                    else min(size, self._remaining)
                chunk = _read_chunk(prepared.file, want)
                if not chunk:
                    raise FileCryptoError(_GENERIC)
                self._remaining -= len(chunk)
                return self._stream.apply(chunk)

        result = encrypt_stream(
            _PlainReader(), dst, new_secret,
            context=context if new_context is None else new_context,
            iterations=iterations, chunk_size=chunk_size,
            max_bytes=max_bytes)
    result["rotated_from_iterations"] = header.iterations
    return result


# --------------------------------------------------------- helpers mémoire
def encrypt_bytes(data, secret, **kwargs) -> bytes:
    """Chiffre un ``bytes`` (branchement BLOB ``v55_files.data``)."""
    if not isinstance(data, (bytes, bytearray)):
        raise FileCryptoError("Données invalides : octets attendus.")
    out = io.BytesIO()
    encrypt_stream(io.BytesIO(bytes(data)), out, secret, **kwargs)
    return out.getvalue()


def decrypt_bytes(data, secret, **kwargs) -> bytes:
    """Déchiffre un ``bytes`` après vérification complète du MAC.

    Même garantie que ``decrypt_stream`` : en cas d'échec,
    ``FileCryptoError`` au message générique, aucun clair produit.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise FileCryptoError(_GENERIC)
    out = io.BytesIO()
    decrypt_stream(io.BytesIO(bytes(data)), out, secret, **kwargs)
    return out.getvalue()


# ---------------------------------------------------------- helpers fichier
def _atomic_transform(src_path, dst_path, transform, overwrite):
    src_path, dst_path = Path(src_path), Path(dst_path)
    if src_path.resolve() == dst_path.resolve() and not overwrite:
        raise FileCryptoError(
            "Source et destination identiques : rotation en place "
            "explicite requise (rotate_file).")
    if dst_path.exists() and not overwrite:
        raise FileCryptoError(
            "Destination existante : refus d'écraser sans accord.")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".imperium75-",
                                    dir=str(dst_path.parent))
    try:
        with os.fdopen(fd, "wb") as tmp:
            with open(src_path, "rb") as src:
                result = transform(src, tmp)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_name, dst_path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return result


def encrypt_file(src_path, dst_path, secret, *, overwrite=False,
                 **kwargs) -> dict:
    """Chiffre un fichier vers un autre, atomiquement (temporaire +
    ``os.replace`` dans le même dossier, fsync avant remplacement)."""
    return _atomic_transform(
        src_path, dst_path,
        lambda src, dst: encrypt_stream(src, dst, secret, **kwargs),
        overwrite)


def decrypt_file(src_path, dst_path, secret, *, overwrite=False,
                 **kwargs) -> dict:
    """Déchiffre atomiquement : en cas d'échec, aucune destination
    partielle ne subsiste et une destination existante est intacte."""
    return _atomic_transform(
        src_path, dst_path,
        lambda src, dst: decrypt_stream(src, dst, secret, **kwargs),
        overwrite)


def rotate_file(path, old_secret, new_secret, **kwargs) -> dict:
    """Rotation en place atomique : l'original n'est remplacé qu'après
    vérification de l'ancien MAC et re-chiffrement complet réussi."""
    path = Path(path)
    return _atomic_transform(
        path, path,
        lambda src, dst: rotate_stream(src, dst, old_secret,
                                       new_secret, **kwargs),
        overwrite=True)
