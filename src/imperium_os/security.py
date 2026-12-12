"""Primitives de sécurité d'IMPERIUM OS (bibliothèque standard uniquement)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets

PBKDF2_ITERATIONS = 600_000
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,40}$")


def hash_password(password: str) -> str:
    """Hache un mot de passe avec PBKDF2-HMAC-SHA256 et un sel aléatoire."""
    if not isinstance(password, str) or len(password) < 10:
        raise ValueError("Le mot de passe doit contenir au moins 10 caractères.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        PBKDF2_ITERATIONS,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, encoded: str) -> bool:
    """Vérifie un mot de passe en temps constant ; False si format invalide."""
    try:
        algorithm, iterations, salt_b64, digest_b64 = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"), validate=True)
        expected = base64.b64decode(digest_b64.encode("ascii"), validate=True)
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(iterations)
        )
    except (ValueError, TypeError, AttributeError):
        return False
    return hmac.compare_digest(candidate, expected)


def validate_username(username: str) -> str:
    username = (username or "").strip()
    if not _USERNAME_RE.match(username):
        raise ValueError(
            "Identifiant invalide : 3 à 40 caractères (lettres, chiffres, . _ -)."
        )
    return username


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Les jetons de session ne sont jamais stockés en clair."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(a: str, b: str) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a, b)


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
    ts = _time.time() if timestamp is None else timestamp
    return _totp_at(secret, int(ts) // 30)


def verify_totp(secret: str, code: str, timestamp: float | None = None,
                window: int = 1) -> bool:
    """Vérifie un code TOTP à 6 chiffres, tolérance d'une période (30 s)."""
    code = (code or "").strip().replace(" ", "")
    if not secret or not code.isdigit() or len(code) != 6:
        return False
    ts = _time.time() if timestamp is None else timestamp
    counter = int(ts) // 30
    try:
        return any(hmac.compare_digest(_totp_at(secret, counter + d), code)
                   for d in range(-window, window + 1))
    except Exception:
        return False


def totp_uri(secret: str, username: str, issuer: str = "IMPERIUM OS") -> str:
    """URI otpauth:// à saisir ou scanner dans une application d'authentification."""
    label = _quote(f"{issuer}:{username}")
    return (f"otpauth://totp/{label}?secret={secret}"
            f"&issuer={_quote(issuer)}&algorithm=SHA1&digits=6&period=30")


def new_recovery_codes(count: int = 8) -> list[str]:
    """Codes de secours à usage unique, affichés une seule fois en clair."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return ["-".join("".join(secrets.choice(alphabet) for _ in range(4))
                      for _ in range(2)) for _ in range(count)]


def hash_recovery_code(code: str) -> str:
    normalized = (code or "").strip().upper().replace("-", "").replace(" ", "")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
