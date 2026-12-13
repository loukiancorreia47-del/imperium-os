"""Primitives de sécurité d'IMPERIUM OS (bibliothèque standard uniquement)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets

PBKDF2_ITERATIONS = 600_000
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,40}$")
_COMMON_PASSWORDS = frozenset({
    "motdepasse", "motdepasse123", "password123", "1234567890", "azertyuiop",
    "qwertyuiop", "administrateur", "imperium123", "empereur123", "changeme123",
})


def hash_password(password: str) -> str:
    """Hache un mot de passe avec PBKDF2-HMAC-SHA256 et un sel aléatoire."""
    if not isinstance(password, str) or len(password) < 10:
        raise ValueError("Le mot de passe doit contenir au moins 10 caractères.")
    if len(password) > 256:
        raise ValueError("Le mot de passe est trop long (256 caractères maximum).")
    if password.lower() in _COMMON_PASSWORDS:
        raise ValueError("Ce mot de passe est trop courant : choisissez-en un unique.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        PBKDF2_ITERATIONS,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, encoded: str) -> bool:
    """Vérifie un mot de passe en temps constant ; False si format invalide.

    Bornes V5.5 : types vérifiés, mot de passe borné (anti-DoS par
    hachage d'une entrée géante), sel/empreinte de tailles plausibles,
    itérations bornées si la base a été altérée."""
    if not isinstance(password, str) or not isinstance(encoded, str):
        return False
    if len(password) > 1024 or len(encoded) > 512:
        return False
    try:
        algorithm, iterations, salt_b64, digest_b64 = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"), validate=True)
        expected = base64.b64decode(digest_b64.encode("ascii"), validate=True)
        if not 8 <= len(salt) <= 64 or len(expected) != 32:
            return False
        rounds = int(iterations)
        if not 100_000 <= rounds <= 2_000_000:
            return False  # borne anti-DoS si la base a été altérée
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, rounds
        )
    except (ValueError, TypeError, AttributeError):
        return False
    return hmac.compare_digest(candidate, expected)


def validate_username(username: str) -> str:
    if not isinstance(username, str):
        raise ValueError(
            "Identifiant invalide : 3 à 40 caractères (lettres, chiffres, . _ -)."
        )
    username = username.strip()
    if not _USERNAME_RE.match(username):
        raise ValueError(
            "Identifiant invalide : 3 à 40 caractères (lettres, chiffres, . _ -)."
        )
    return username


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Les jetons de session ne sont jamais stockés en clair."""
    if not isinstance(token, str) or len(token) > 512:
        token = ""  # V6 : un jeton géant ne correspond à rien, sans coût
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(a: str, b: str) -> bool:
    if not isinstance(a, str) or not isinstance(b, str) \
            or len(a) > 512 or len(b) > 512:
        return False
    # compare_digest refuse les str non-ASCII (fuzz V5.5) : comparer
    # les octets UTF-8, toujours en temps constant.
    return bool(a) and bool(b) and hmac.compare_digest(
        a.encode("utf-8"), b.encode("utf-8"))


# -- Double authentification TOTP (RFC 6238, bibliothèque standard) ----------

import struct
import time as _time
from urllib.parse import quote as _quote


def new_totp_secret() -> str:
    """Secret TOTP base32 (160 bits), compatible applications d'authentification."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _totp_at(secret: str, counter: int) -> str:
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{code:06d}"


def totp_code(secret: str, timestamp: float | None = None) -> str:
    """Code TOTP courant ; ValueError claire si le secret est malformé."""
    if not isinstance(secret, str) or not secret or len(secret) > 128:
        raise ValueError("Secret TOTP invalide.")
    try:
        ts = _time.time() if timestamp is None else float(timestamp)
        counter = int(ts) // 30
        if counter < 0:
            raise ValueError("Horodatage TOTP invalide.")
        return _totp_at(secret, counter)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Secret TOTP invalide.") from exc


def verify_totp(secret: str, code: str, timestamp: float | None = None,
                window: int = 1) -> bool:
    """Vérifie un code TOTP à 6 chiffres, tolérance d'une période (30 s)."""
    if not isinstance(code, str) or not isinstance(secret, str):
        return False
    code = code.strip().replace(" ", "")
    if not secret or len(secret) > 128 or not code.isascii() or not code.isdigit() or len(code) != 6:
        return False
    return totp_counter_for(secret, code, timestamp, window) is not None


def totp_counter_for(secret: str, code: str, timestamp: float | None = None,
                     window: int = 1) -> int | None:
    """Compteur TOTP correspondant au code, ou None. Permet l'anti-rejeu :
    un compteur déjà consommé ne doit plus jamais être accepté."""
    if not isinstance(code, str) or not isinstance(secret, str):
        return None
    code = code.strip().replace(" ", "")
    if not secret or len(secret) > 128 or not code.isascii() or not code.isdigit() or len(code) != 6:
        return None
    try:
        ts = _time.time() if timestamp is None else float(timestamp)
        window = max(0, min(5, int(window)))  # borne anti-abus V5.5
    except (TypeError, ValueError):
        return None
    counter = int(ts) // 30
    if counter < 0:
        return None
    try:
        for d in range(-window, window + 1):
            if hmac.compare_digest(_totp_at(secret, counter + d), code):
                return counter + d
    except Exception:
        return None
    return None


def totp_uri(secret: str, username: str, issuer: str = "IMPERIUM OS") -> str:
    """URI otpauth:// à saisir ou scanner dans une application d'authentification."""
    label = _quote(f"{issuer}:{username}")
    return (f"otpauth://totp/{label}?secret={secret}"
            f"&issuer={_quote(issuer)}&algorithm=SHA1&digits=6&period=30")


def new_recovery_codes(count: int = 8) -> list[str]:
    """Codes de secours à usage unique, affichés une seule fois en clair."""
    count = max(1, min(64, int(count)))
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return ["-".join("".join(secrets.choice(alphabet) for _ in range(4))
                      for _ in range(3)) for _ in range(count)]


def hash_recovery_code(code: str) -> str:
    if not isinstance(code, str) or len(code) > 128:
        code = ""
    normalized = code.strip().upper().replace("-", "").replace(" ", "")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


# -- Coffre-fort impérial : chiffrement authentifié en bibliothèque standard --
#
# Construction documentée honnêtement (voir docs/ARCHITECTURE_V2_5.md) :
# clé dérivée du mot de passe du coffre par PBKDF2-HMAC-SHA256 (sel aléatoire,
# 600 000 itérations), séparée en clé de chiffrement et clé MAC par HMAC.
# Chiffrement : flux pseudo-aléatoire HMAC-SHA256(clé, nonce || compteur)
# XORé au clair (nonce aléatoire 128 bits, jamais réutilisé avec la même clé).
# Intégrité : Encrypt-then-MAC, HMAC-SHA256(clé_mac, nonce || chiffré),
# vérifié en temps constant avant tout déchiffrement. Ce n'est pas un
# algorithme standardisé type AES-GCM/ChaCha20-Poly1305 (absents de la
# bibliothèque standard) : c'est une construction classique et prudente,
# dont les limites sont assumées et documentées. Mot de passe perdu =
# contenu perdu : aucune clé de secours n'existe.

VAULT_ITERATIONS = 600_000


def _vault_keys(password: str, salt: bytes, iterations: int) -> tuple[bytes, bytes]:
    material = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations, dklen=64)
    enc_key = hmac.new(material, b"imperium-vault-enc", hashlib.sha256).digest()
    mac_key = hmac.new(material, b"imperium-vault-mac", hashlib.sha256).digest()
    return enc_key, mac_key


def vault_setup(password: str) -> dict:
    """Prépare sel + vérificateur du coffre (aucune clé stockée)."""
    if not isinstance(password, str) or len(password) < 12 \
            or len(password) > 256:
        raise ValueError(
            "Le mot de passe du coffre doit contenir de 12 à 256 caractères.")
    salt = secrets.token_bytes(16)
    _enc, mac_key = _vault_keys(password, salt, VAULT_ITERATIONS)
    verifier = hmac.new(mac_key, b"imperium-vault-verifier",
                        hashlib.sha256).hexdigest()
    return {"salt": base64.b64encode(salt).decode("ascii"),
            "verifier": verifier, "iterations": VAULT_ITERATIONS}


def vault_unlock_keys(password: str, salt_b64: str, verifier: str,
                      iterations: int) -> tuple[bytes, bytes] | None:
    """Retourne (clé_chiffrement, clé_mac) si le mot de passe est correct."""
    if not isinstance(password, str) or len(password) > 1024:
        return None
    try:
        salt = base64.b64decode(salt_b64.encode("ascii"), validate=True)
        rounds = int(iterations)
    except (ValueError, TypeError, AttributeError):
        return None
    # Bornes V5.5 : une base altérée ne doit ni planter (itérations
    # négatives) ni geler le serveur (itérations astronomiques).
    if not 8 <= len(salt) <= 64 or not 100_000 <= rounds <= 2_000_000:
        return None
    enc_key, mac_key = _vault_keys(password, salt, rounds)
    candidate = hmac.new(mac_key, b"imperium-vault-verifier",
                         hashlib.sha256).hexdigest()
    if not hmac.compare_digest(candidate, verifier or ""):
        return None
    return enc_key, mac_key


def _vault_keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = []
    counter = 0
    produced = 0
    while produced < length:
        block = hmac.new(enc_key, nonce + struct.pack(">Q", counter),
                         hashlib.sha256).digest()
        blocks.append(block)
        produced += len(block)
        counter += 1
    return b"".join(blocks)[:length]


VAULT_MAX_CHARS = 64 * 1024 * 1024


def vault_encrypt(keys: tuple[bytes, bytes], plaintext: str) -> dict:
    if not isinstance(plaintext, str) or len(plaintext) > VAULT_MAX_CHARS:
        raise ValueError("Contenu du coffre invalide ou trop volumineux.")
    enc_key, mac_key = keys
    nonce = secrets.token_bytes(16)
    data = plaintext.encode("utf-8")
    stream = _vault_keystream(enc_key, nonce, len(data))
    ciphertext = bytes(a ^ b for a, b in zip(data, stream))
    mac = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).hexdigest()
    return {"nonce": base64.b64encode(nonce).decode("ascii"),
            "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
            "mac": mac}


def vault_decrypt(keys: tuple[bytes, bytes], nonce_b64: str,
                  ciphertext_b64: str, mac: str) -> str | None:
    """Déchiffre après vérification du MAC ; None si intégrité rompue."""
    enc_key, mac_key = keys
    if not isinstance(nonce_b64, str) or not isinstance(ciphertext_b64, str) \
            or len(ciphertext_b64) > VAULT_MAX_CHARS * 2:
        return None
    try:
        nonce = base64.b64decode(nonce_b64.encode("ascii"), validate=True)
        ciphertext = base64.b64decode(ciphertext_b64.encode("ascii"),
                                       validate=True)
    except (ValueError, TypeError):
        return None
    if len(nonce) != 16:
        return None
    if not isinstance(mac, str):
        return None
    expected = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode("ascii"),
                               mac.encode("utf-8", "replace")):
        return None
    stream = _vault_keystream(enc_key, nonce, len(ciphertext))
    try:
        return bytes(a ^ b for a, b in zip(ciphertext, stream)).decode("utf-8")
    except UnicodeDecodeError:
        return None
