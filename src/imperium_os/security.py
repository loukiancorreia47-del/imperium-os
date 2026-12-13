"""Primitives de sécurité d'IMPERIUM OS (bibliothèque standard uniquement).

Ce module regroupe, sans dépendre de la base ni du web :
- politique et hachage des mots de passe (PBKDF2-HMAC-SHA256) ;
- jetons de session, double authentification TOTP, codes de secours ;
- coffre-fort chiffré (Encrypt-then-MAC, construction documentée
  plus bas, honnêtement non standardisée) ;
- en-têtes HTTP de sécurité et CSP stricte sans ``unsafe-inline`` ;
- scellement des secrets techniques au repos (clé machine séparée).

Chaque section explique ses choix et ses limites en commentaire :
en sécurité, le POURQUOI compte autant que le code.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import unicodedata
from pathlib import Path

PBKDF2_ITERATIONS = 600_000
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,40}$")

# --- Politique de mots de passe (V6.5, durcissement) -------------------------
# Règles effectives, appliquées à la création, au changement, à la
# réinitialisation, au coffre et à la sauvegarde chiffrée :
#   * 12 à 256 caractères ;
#   * variété : au moins 3 classes (minuscules, majuscules, chiffres,
#     symboles), OU phrase de passe d'au moins 18 caractères avec au
#     moins 2 classes, OU au moins 24 caractères très variés ;
#   * liste locale de mots de passe triviaux (français + anglais),
#     comparée après normalisation (accents, séparateurs, leet-speak
#     simple, suffixe numérique) : « Mot-de-Passe-123 » est refusé ;
#   * pas de réutilisation de l'identifiant (égal, ou identifiant plus
#     un petit suffixe trivial) ;
#   * pas de répétition massive ni de suite clavier/alphabet évidente.
# Limite honnête : une liste locale ne remplace pas un corpus de fuites
# (type Have I Been Pwned) ; elle bloque les choix triviaux évidents.
PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 256
PASSWORD_PASSPHRASE_LENGTH = 18
_COMMON_PASSWORDS = frozenset({
    "motdepasse", "password", "passwd", "passw0rd", "azerty", "qwerty",
    "azertyuiop", "qwertyuiop", "administrateur", "administrator", "admin",
    "imperium", "empereur", "emperor", "changeme", "changezmoi", "bienvenue",
    "welcome", "bonjour", "soleil", "lune", "etoile", "secret", "secrete",
    "connexion", "identifiant", "utilisateur", "user", "root", "superadmin",
    "letmein", "login", "master", "dragon", "football", "baseball", "monkey",
    "shadow", "sunshine", "princess", "superman", "batman", "starwars",
    "pokemon", "naruto", "lolilol", "doudou", "chouchou", "amour", "jetaime",
    "marseille", "paris", "france", "liberte", "republique", "ordinateur",
    "clavier", "souris", "ecran", "windows", "linux", "android", "iphone",
    "samsung", "google", "facebook", "instagram", "youtube", "netflix",
    "123456", "1234567", "12345678", "123456789", "1234567890", "0123456789",
    "111111", "000000", "654321", "123123", "112233", "121212", "123321",
    "abc123", "abcd1234", "1q2w3e4r", "q1w2e3r4", "azerty123", "qwerty123",
    "motdepasse123", "password123", "imperium123", "empereur123",
    "changeme123", "admin123", "root123", "test1234", "demo1234",
    "password1", "motdepasse1", "p@ssw0rd", "passphrase", "phrasepasse",
})
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s",
                       "7": "t", "@": "a", "$": "s", "!": "i"})
_SEQUENCES = ("abcdefghijklmnopqrstuvwxyz", "0123456789",
              "azertyuiopqsdfghjklmwxcvbn", "qwertyuiopasdfghjklzxcvbnm")


def _normalize_password(value: str) -> str:
    """Forme de comparaison : sans accents/séparateurs, leet simple."""
    text = unicodedata.normalize("NFKD", (value or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.translate(_LEET)
    return re.sub(r"[^a-z0-9]", "", text)


def password_policy() -> dict:
    """Politique effective, exposée à l'audit de sécurité intégré."""
    return {
        "min_length": PASSWORD_MIN_LENGTH,
        "max_length": PASSWORD_MAX_LENGTH,
        "passphrase_length": PASSWORD_PASSPHRASE_LENGTH,
        "classes_required": 3,
        "common_passwords_blocked": len(_COMMON_PASSWORDS),
        "username_reuse_blocked": True,
        "pbkdf2_iterations": PBKDF2_ITERATIONS,
        "description": (
            f"{PASSWORD_MIN_LENGTH} caractères minimum, 3 classes de "
            f"caractères ou phrase de passe de "
            f"{PASSWORD_PASSPHRASE_LENGTH} caractères et plus, liste "
            "locale de mots de passe triviaux, identifiant interdit."),
    }


def validate_password_strength(password: str, username: str = "") -> None:
    """Lève ValueError (message français affichable) si trop faible."""
    if not isinstance(password, str) or len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(
            f"Le mot de passe doit contenir au moins "
            f"{PASSWORD_MIN_LENGTH} caractères. Astuce : une phrase de "
            "passe de plusieurs mots est plus sûre et plus facile à retenir.")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(
            f"Le mot de passe est trop long "
            f"({PASSWORD_MAX_LENGTH} caractères maximum).")
    normalized = _normalize_password(password)
    # Forme sans leet : « Mot-de-Passe-123 » -> base « motdepasse ».
    plain = re.sub(r"[^a-z0-9]", "", unicodedata.normalize(
        "NFKD", password.lower()).encode("ascii", "ignore").decode())
    base = plain.rstrip("0123456789")
    repeated = any(
        len(base) >= 2 * size and base == base[:size] * (len(base) // size)
        and len(base) % size == 0
        for size in range(3, len(base) // 2 + 1))
    if normalized in _COMMON_PASSWORDS or plain in _COMMON_PASSWORDS \
            or base in _COMMON_PASSWORDS or repeated:
        raise ValueError(
            "Ce mot de passe est trop courant ou trop prévisible : "
            "choisissez-en un unique, sans rapport avec l'Empire.")
    user_norm = re.sub(r"[^a-z0-9]", "", unicodedata.normalize(
        "NFKD", (username or "").lower()).encode(
            "ascii", "ignore").decode())
    if user_norm and len(user_norm) >= 3 and (
            plain == user_norm or base == user_norm
            or plain.startswith(user_norm)
            or (user_norm in plain
                and len(plain) <= len(user_norm) + 6)):
        raise ValueError(
            "Le mot de passe ne doit pas réutiliser votre identifiant, "
            "même avec quelques chiffres ou symboles ajoutés.")
    distinct = len(set(password))
    if distinct < 6:
        raise ValueError(
            "Le mot de passe répète trop les mêmes caractères : "
            "variez-le davantage.")
    most_common = max(password.count(c) for c in set(password))
    if most_common > max(4, len(password) * 2 // 5):
        raise ValueError(
            "Le mot de passe répète trop un même caractère : "
            "variez-le davantage.")
    lowered = normalized
    for sequence in _SEQUENCES:
        for start in range(len(sequence) - 5):
            if sequence[start:start + 6] in lowered:
                raise ValueError(
                    "Le mot de passe contient une suite trop évidente "
                    "(clavier ou alphabet) : choisissez autre chose.")
    classes = sum((
        any(c.islower() for c in password),
        any(c.isupper() for c in password),
        any(c.isdigit() for c in password),
        any(not c.isalnum() for c in password),
    ))
    if classes >= 3:
        return
    if len(password) >= PASSWORD_PASSPHRASE_LENGTH and classes >= 2 \
            and distinct >= 8:
        return
    if len(password) >= 24 and distinct >= 10:
        return
    raise ValueError(
        "Le mot de passe manque de variété : mélangez minuscules, "
        "majuscules, chiffres et symboles, ou choisissez une phrase "
        f"de passe d'au moins {PASSWORD_PASSPHRASE_LENGTH} caractères.")


def hash_password(password: str, username: str = "") -> str:
    """Hache un mot de passe avec PBKDF2-HMAC-SHA256 et un sel aléatoire.

    La politique renforcée est vérifiée ici même : aucun chemin de
    création/changement/réinitialisation ne peut la contourner."""
    validate_password_strength(password, username)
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
    """Valide et normalise un identifiant de connexion.

    Entrée : texte libre. Sortie : identifiant sans espaces de bord
    (3 à 40 caractères : lettres, chiffres, ``. _ -``).
    Lève ``ValueError`` (message affichable) sinon.
    """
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
    """Jeton aléatoire URL-safe de 256 bits (sessions, défis, CSRF…).

    À ne stocker que haché (``hash_token``) quand il sert de secret.
    """
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Les jetons de session ne sont jamais stockés en clair."""
    if not isinstance(token, str) or len(token) > 512:
        token = ""  # V6 : un jeton géant ne correspond à rien, sans coût
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(a: str, b: str) -> bool:
    """Compare deux jetons en temps constant (anti-fuite par timing).

    Faux si l'un est vide, trop long ou pas du texte. La comparaison
    passe par les octets UTF-8 : ``compare_digest`` refuse les
    chaînes non-ASCII, ce qui planterait sur une entrée forgée.
    """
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
            # Compteur négatif (horodatage < 30 s) : struct.pack le
            # refuse, et l'exception masquerait le code valide du
            # compteur 0. On saute simplement ces périodes.
            if counter + d < 0:
                continue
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
    """Empreinte SHA-256 d'un code de secours normalisé.

    La normalisation (majuscules, tirets/espaces retirés) fait que
    la saisie tolère les séparateurs ; seul le haché est stocké.
    """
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
    """Prépare sel + vérificateur du coffre (aucune clé stockée).

    Même politique renforcée que les comptes (V6.5) : le coffre et la
    sauvegarde chiffrée ne doivent pas être le maillon faible."""
    try:
        validate_password_strength(password)
    except ValueError as exc:
        raise ValueError(
            "Mot de passe du coffre / de la sauvegarde refusé. "
            + str(exc)) from exc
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
    # Comparaison en octets : un vérificateur altéré en base (non-ASCII
    # ou non-texte) doit donner « mot de passe incorrect », pas un
    # TypeError de compare_digest qui planterait le déverrouillage.
    expected = verifier.encode("utf-8", "replace") \
        if isinstance(verifier, str) else b""
    if not hmac.compare_digest(candidate.encode("ascii"), expected):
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
    """Chiffre un texte avec les clés du coffre (voir en-tête du module).

    Entrées : ``(clé_chiffrement, clé_mac)`` de ``vault_unlock_keys``
    et le texte clair (borné). Sortie : dict nonce/chiffré/mac en
    base64, stockable tel quel. Nonce aléatoire à chaque appel.
    """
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


# -- En-têtes de sécurité HTTP (V6.5, nonce CSP V7) --------------------------
#
# V7 : 'unsafe-inline' est éliminé pour les scripts et les éléments
# <style>. Toutes les pages HTML passent par Handler.send_html
# (web.py), qui génère un nonce aléatoire par réponse
# (new_csp_nonce) et émet la CSP assortie : script-src 'nonce-…'
# 'strict-dynamic', script-src-attr 'none', style-src-elem
# 'nonce-…'.
#
# V8 (défaut D1 corrigé) : le nonce n'est plus injecté aveuglément
# dans toute balise <script>/<style> du corps. Les gabarits serveur
# émettent le marqueur explicite nonce="__IMPERIUM_CSP_NONCE__" et
# apply_csp_nonce ne remplace que ce marqueur exact
# (hardening80.apply_csp_nonce_strict, même contrat). Une balise
# issue d'un contenu insuffisamment échappé ne porte pas le
# marqueur : elle reste sans nonce et la CSP la bloque. Limite
# honnête : le marqueur n'est pas un secret (il est dans le code
# source) ; la défense première reste l'échappement systématique
# (esc() partout, Markdown sûr, JSON en \u003c). Le marqueur ferme
# le blanchiment aveugle, il ne remplace pas esc(). Toute nouvelle
# vue émettant un <script>/<style> DOIT poser le marqueur, sinon
# le navigateur bloquera son script/style (échec fermé, visible).
#
# V7.5 : style-src-attr 'none'. Les vues n'émettent plus aucun
# attribut style="…" (refonte en classes CSS utilitaires quantifiées,
# garde-fou tests/test_v75_csp_mural.py : scan des sources des vues
# et rendu des pages principales analysé en HTML réel) ; le dernier
# 'unsafe-inline' disparaît donc aussi pour les attributs de style.
# Toute réintroduction d'un style= dans une vue serait bloquée par
# le navigateur, en silence côté fonctionnalité : ne pas en remettre,
# utiliser les classes utilitaires. Les mutations CSSOM par le JS de
# la page (el.style.width = …) ne sont pas concernées par CSP.
#
# Réponses non-HTML (JSON, flux, téléchargements, redirections,
# erreurs sans script) : aucun nonce, script/style à 'none'.
# Tout le reste est resserré : aucune source externe,
# object/frame/base/form verrouillés, COOP/COEP/CORP same-origin,
# politique de permissions fermée sauf microphone/plein écran/
# WebAuthn (self), HSTS + upgrade-insecure-requests uniquement sous
# TLS réel (en HTTP loopback, HSTS serait ignoré et upgrade
# casserait l'accès local).

def new_csp_nonce() -> str:
    """Nonce CSP par réponse : 192 bits aléatoires (secrets)."""
    return secrets.token_urlsafe(24)


CSP_NONCE_PLACEHOLDER = "__IMPERIUM_CSP_NONCE__"
_CSP_PLACEHOLDER_RE = re.compile(
    r"""nonce\s*=\s*(["'])""" + re.escape(CSP_NONCE_PLACEHOLDER)
    + r"""\1""")


def apply_csp_nonce(html_text: str, nonce: str) -> str:
    """Remplace le marqueur serveur par le nonce de la réponse (V8).

    Seul ``nonce="__IMPERIUM_CSP_NONCE__"`` posé par les gabarits
    serveur est remplacé ; toute autre balise <script>/<style>
    (contenu injecté, oubli d'esc()) reste sans nonce et bloquée
    par la CSP. Le contenu échappé (&lt;script&gt;) n'est jamais
    touché. Voir le commentaire d'en-tête pour la limite honnête.
    """
    return _CSP_PLACEHOLDER_RE.sub(f'nonce="{nonce}"', html_text)


def content_security_policy(is_tls: bool = False,
                            nonce: str | None = None) -> str:
    """En-tête Content-Security-Policy strict, sans ``unsafe-inline``.

    Entrées : ``is_tls`` (ajoute upgrade-insecure-requests) et
    ``nonce`` de la réponse HTML (None = scripts/styles interdits,
    pour JSON et téléchargements). Sortie : valeur de l'en-tête.
    """
    if nonce:
        script = f"'nonce-{nonce}' 'strict-dynamic'"
        style_elem = f"'nonce-{nonce}'"
    else:
        script = style_elem = "'none'"
    # V7.5 : aucun attribut style= émis par les vues (voir ci-dessus).
    style_attr = "'none'"
    directives = [
        "default-src 'none'",
        f"script-src {script}",
        f"script-src-elem {script}",
        "script-src-attr 'none'",
        f"style-src {style_elem}",
        f"style-src-elem {style_elem}",
        f"style-src-attr {style_attr}",
        "img-src 'self' data:",
        "font-src 'self' data:",
        "media-src 'self' data:",
        "connect-src 'self'",
        "manifest-src 'self'",
        "worker-src 'self'",
        "object-src 'none'",
        "frame-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
    if is_tls:
        directives.append("upgrade-insecure-requests")
    return "; ".join(directives)


def security_headers(is_tls: bool = False,
                     nonce: str | None = None) -> dict:
    """En-têtes émis sur les réponses HTML/JSON/redirections/erreurs.

    ``nonce`` : nonce CSP de la réponse HTML (voir send_html) ;
    None pour les réponses sans script/style inline."""
    headers = {
        "Content-Security-Policy": content_security_policy(is_tls, nonce),
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Embedder-Policy": "require-corp",
        "Cross-Origin-Resource-Policy": "same-origin",
        "X-Permitted-Cross-Domain-Policies": "none",
        "Permissions-Policy": (
            "camera=(), microphone=(self), geolocation=(), payment=(), "
            "usb=(), bluetooth=(), serial=(), hid=(), midi=(), "
            "display-capture=(), fullscreen=(self), autoplay=(), "
            "publickey-credentials-get=(self), "
            "publickey-credentials-create=(self)"),
        "Cache-Control": "no-store",
    }
    if is_tls:
        headers["Strict-Transport-Security"] = \
            "max-age=31536000; includeSubDomains"
    return headers


# -- Scellement de champs secrets au repos (V6.5) ----------------------------
#
# Évaluation honnête (voir security_audit.at_rest_evaluation) : notes,
# boîte de réception, documents et chat vivent en clair dans SQLite
# parce que le serveur doit les chercher (FTS5/mémoire unifiée) et
# qu'aucune clé utilisateur n'est disponible hors session ; les
# chiffrer avec une clé stockée à côté de la base serait de
# l'obfuscation présentée comme du chiffrement. En revanche les
# SECRETS techniques (clé HMAC du Pont, secrets webhook) n'ont pas à
# voyager en clair dans une copie de la base : ils sont scellés avec
# une clé machine aléatoire 256 bits stockée dans un fichier séparé
# (0600, à côté de la base, jamais dedans, donc absente des
# sauvegardes de base). Une base volée/copiée seule ne livre plus ces
# secrets. Limite : qui lit tout le dossier data/ lit aussi la clé —
# la protection du dossier reste le profil Windows / les droits POSIX.
# Construction : même Encrypt-then-MAC que le coffre (flux HMAC-SHA256
# + MAC vérifié en temps constant), séparation de domaine par étiquette.
# Migration : une valeur en clair héritée est scellée en place à la
# première lecture authentifiée ; aucune perte, format préfixé.

SEALED_PREFIX = "enc:v1:"
_MACHINE_KEY_NAME = ".imperium-machine-key"
_ephemeral_machine_keys: dict[str, bytes] = {}


def _machine_key_path(db_path) -> Path | None:
    if db_path is None or str(db_path) == ":memory:":
        return None
    return Path(db_path).parent / _MACHINE_KEY_NAME


def _read_machine_key_file(path: Path) -> bytes | None:
    """Lit la clé machine si le fichier est valide, sinon ``None``.

    Réessai bref si le fichier existe mais est encore vide/illisible :
    un autre processus peut être en train de le créer (création
    exclusive puis écriture), et conclure trop vite à une clé absente
    ferait échouer le scellement alors que la clé arrive. Un fichier
    durablement corrompu retourne ``None`` : on ne l'écrase jamais,
    les champs scellés avec l'ancienne clé resteraient illisibles.
    """
    for attempt in range(10):
        try:
            raw = path.read_bytes()
        except OSError:
            return None  # absent : rien à attendre
        try:
            key = base64.b64decode(raw.strip(), validate=True)
        except ValueError:
            key = b""
        if len(key) == 32:
            return key
        if attempt < 9:
            _time.sleep(0.005)
    return None


def machine_key(db_path, create: bool = True) -> bytes | None:
    """Clé machine 256 bits ; None si absente et create=False.

    Base :memory: (tests) : clé éphémère en mémoire du processus,
    jamais écrite sur disque. Fichier présent mais corrompu :
    ``None`` aussi avec create=True (jamais d'écrasement silencieux).
    """
    path = _machine_key_path(db_path)
    if path is None:
        cache_key = str(db_path)
        if cache_key not in _ephemeral_machine_keys:
            if not create:
                return None
            _ephemeral_machine_keys[cache_key] = secrets.token_bytes(32)
        return _ephemeral_machine_keys[cache_key]
    existing = _read_machine_key_file(path)
    if existing is not None:
        return existing
    if not create:
        return None
    key = secrets.token_bytes(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Création atomique exclusive : deux processus ne doivent pas
    # générer deux clés différentes (la seconde écraserait la première
    # et rendrait les champs scellés illisibles).
    try:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return machine_key(db_path, create=False)
    with os.fdopen(fd, "wb") as handle:
        handle.write(base64.b64encode(key) + b"\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass  # Windows : les bits POSIX sont largement ignorés.
    return key


def _seal_keys(key: bytes, label: str) -> tuple[bytes, bytes]:
    enc = hmac.new(key, f"imperium-field-enc:{label}".encode(),
                   hashlib.sha256).digest()
    mac = hmac.new(key, f"imperium-field-mac:{label}".encode(),
                   hashlib.sha256).digest()
    return enc, mac


def seal_field(db_path, label: str, plaintext: str) -> str:
    """Scelle un secret technique ; retourne la valeur stockable."""
    if not isinstance(plaintext, str) or not plaintext:
        return plaintext or ""
    if plaintext.startswith(SEALED_PREFIX):
        return plaintext
    key = machine_key(db_path, create=True)
    if key is None:
        # Fichier de clé présent mais illisible : erreur claire et
        # actionnable plutôt qu'un TypeError opaque dans hmac.
        raise ValueError(
            "Clé machine illisible (.imperium-machine-key) : "
            "scellement impossible. Restaurez le fichier d'origine "
            "ou supprimez-le en sachant que les secrets déjà scellés "
            "deviendront illisibles.")
    sealed = vault_encrypt(_seal_keys(key, label), plaintext)
    return (SEALED_PREFIX + sealed["nonce"] + ":"
            + sealed["ciphertext"] + ":" + sealed["mac"])


def unseal_field(db_path, label: str, stored: str) -> str | None:
    """Déchiffre un champ scellé ; valeur héritée en clair retournée
    telle quelle (migration douce) ; None si intégrité/clé invalide."""
    if not isinstance(stored, str) or not stored:
        return stored or ""
    if not stored.startswith(SEALED_PREFIX):
        return stored
    parts = stored[len(SEALED_PREFIX):].split(":")
    if len(parts) != 3:
        return None
    key = machine_key(db_path, create=False)
    if key is None:
        return None
    return vault_decrypt(_seal_keys(key, label), parts[0], parts[1],
                         parts[2])


def is_sealed(value) -> bool:
    """Vrai si la valeur est un champ scellé au repos (préfixe ``enc:v1:``)."""
    return isinstance(value, str) and value.startswith(SEALED_PREFIX)


# -- Secrets TOTP scellés au repos (V7) --------------------------------------
#
# Le chantier annoncé par l'audit V6.5 : les secrets TOTP ne vivent
# plus en clair dans la base. Même scellement par clé machine que le
# Pont et les webhooks, avec séparation de domaine par compte
# (étiquette « totp-secret:<id> » : un secret copié d'un compte à
# l'autre dans une base altérée ne se déchiffre pas). Une copie de la
# base seule (sauvegarde locale en clair, export) ne livre donc plus
# de quoi générer les codes 2FA. Migration douce : une valeur
# héritée en clair est lue telle quelle puis scellée en place après
# la première vérification réussie (connexion, confirmation
# d'enrôlement, double validation) ; les nouveaux enrôlements sont
# scellés dès l'écriture. Limite, identique au Pont : restaurer la
# base sur une autre machine sans le fichier .imperium-machine-key
# rend les secrets TOTP illisibles — les codes de secours et la
# réinitialisation par l'EMPEREUR restent les voies de reprise, et
# l'audit de sécurité signale l'état.

def seal_totp_secret(db_path, user_id, secret: str) -> str:
    """Valeur stockable pour users.totp_secret (scellée, par compte)."""
    if not secret:
        return ""
    return seal_field(db_path, f"totp-secret:{int(user_id)}", secret)


def unseal_totp_secret(db_path, user_id, stored: str) -> str | None:
    """Secret TOTP en clair, ou None si scellement illisible/clé
    absente. Une valeur héritée en clair est retournée telle quelle
    (migration à la première vérification réussie)."""
    if not stored:
        return ""
    return unseal_field(db_path, f"totp-secret:{int(user_id)}", stored)
