"""Code QR (SVG) et WebAuthn, en bibliothèque standard uniquement.

Deux briques indépendantes, sans aucune dépendance ni ressource externe :

1. ``qr_svg`` : générateur QR Code réel, mode octet, niveau de correction
   d'erreur M, versions 1 à 10 (la plus petite version contenant le texte
   UTF-8 est choisie). Reed-Solomon sur GF(256), entrelacement des blocs,
   masque choisi par évaluation des pénalités, bits de format et, à partir
   de la version 7, bits de version. Le résultat est un SVG inline
   scannable par un téléphone (zone de silence de 4 modules incluse).

2. WebAuthn « best-effort » réel, toujours en bibliothèque standard :
   parseur/encodeur CBOR minimal (types majeurs 0 à 5, longueurs définies,
   plus false/true/null), vérification d'une attestation au format
   ``"none"`` et vérification d'une assertion signée en ECDSA P-256
   (ES256) implémentée en Python pur.

Limites honnêtes de la partie WebAuthn :

- attestation ``"none"`` uniquement : aucune chaîne d'attestation n'est
  vérifiée (pas de x5c, pas de MDS FIDO, pas d'attestation packed/tpm/…).
  Cela convient à des clés d'accès (passkeys) personnelles, pas à une
  politique d'entreprise exigeant un modèle d'authenticator certifié ;
- algorithme ES256 uniquement (clé COSE EC2, courbe P-256, alg -7) :
  EdDSA (-8) et RS256 (-257) sont refusés ;
- le RP ID doit être le nom d'hôte du site (``localhost`` en développement
  ou le domaine réel) ; l'origine attendue doit être fournie exactement
  (par exemple ``http://localhost:8787`` ou ``https://exemple.fr``) ;
- les drapeaux UP (présence utilisateur) et UV (vérification utilisateur)
  sont tous deux exigés : un authenticator qui ne fait que le toucher
  sans PIN/biométrie sera refusé ;
- le compteur de signatures est contrôlé (strictement croissant, sauf le
  cas 0/0 des authenticators qui ne le gèrent pas) : c'est à l'appelant de
  stocker le nouveau compteur retourné.

Toutes les erreurs de validation lèvent ``ValueError`` avec un message
français générique, sans valeur sensible (ni challenge, ni clé, ni
signature) dans le message.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import struct
from urllib.parse import urlparse

__all__ = [
    "qr_svg",
    "b64url_encode",
    "b64url_decode",
    "cbor_decode",
    "cbor_encode",
    "verify_registration",
    "verify_assertion",
    "ecdsa_public_from_private",
    "ecdsa_sign_for_test",
    "ecdsa_verify",
]


# ===========================================================================
# 1. QR Code — mode octet, niveau M, versions 1 à 10
# ===========================================================================

# Correction d'erreur niveau M, versions 1..10 (index 0 inutilisé).
_QR_ECC_PER_BLOCK_M = (0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26)
_QR_NUM_BLOCKS_M = (0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5)
# Centres des motifs d'alignement, versions 1..10.
_QR_ALIGNMENT_POSITIONS = (
    (),
    (),
    (6, 18),
    (6, 22),
    (6, 26),
    (6, 30),
    (6, 34),
    (6, 22, 38),
    (6, 24, 42),
    (6, 26, 46),
    (6, 28, 50),
)
_QR_MAX_VERSION = 10
_QR_QUIET_ZONE = 4


def _qr_total_codewords(version: int) -> int:
    """Nombre total de codewords (données + correction) d'une version."""
    result = (16 * version + 128) * version + 64
    if version >= 2:
        num_align = version // 7 + 2
        result -= (25 * num_align - 10) * num_align - 55
        if version >= 7:
            result -= 36
    return result // 8


def _qr_data_codewords(version: int) -> int:
    return (
        _qr_total_codewords(version)
        - _QR_ECC_PER_BLOCK_M[version] * _QR_NUM_BLOCKS_M[version]
    )


def _qr_length_bits(version: int) -> int:
    """Bits du champ longueur en mode octet : 8 (v1-9) ou 16 (v10+)."""
    return 8 if version <= 9 else 16


def _qr_choose_version(num_bytes: int) -> int:
    for version in range(1, _QR_MAX_VERSION + 1):
        needed_bits = 4 + _qr_length_bits(version) + 8 * num_bytes
        if needed_bits <= _qr_data_codewords(version) * 8:
            return version
    raise ValueError(
        "Texte trop long pour un code QR de version 10 au niveau M "
        f"({num_bytes} octets UTF-8, maximum 213)."
    )


# --- Reed-Solomon sur GF(256), polynôme primitif 0x11D ---------------------

def _gf_multiply(x: int, y: int) -> int:
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        if (y >> i) & 1:
            z ^= x
    return z


def _rs_divisor(degree: int) -> list[int]:
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(len(result)):
            result[j] = _gf_multiply(result[j], root)
            if j + 1 < len(result):
                result[j] ^= result[j + 1]
        root = _gf_multiply(root, 0x02)
    return result


def _rs_remainder(data: bytes, divisor: list[int]) -> bytes:
    result = [0] * len(divisor)
    for byte in data:
        factor = byte ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= _gf_multiply(coef, factor)
    return bytes(result)


# --- Construction du flux de codewords --------------------------------------

class _BitBuffer:
    def __init__(self) -> None:
        self.bits: list[int] = []

    def append(self, value: int, length: int) -> None:
        """Ajoute ``length`` bits de ``value`` à la fin du tampon."""
        for i in reversed(range(length)):
            self.bits.append((value >> i) & 1)

    def __len__(self) -> int:
        return len(self.bits)

    def to_bytes(self) -> bytes:
        """Convertit le tampon en octets (dernier octet complété à droite)."""
        out = bytearray(len(self.bits) // 8)
        for i, bit in enumerate(self.bits):
            out[i // 8] |= bit << (7 - i % 8)
        return bytes(out)


def _qr_data_codewords_bytes(data: bytes, version: int) -> bytes:
    capacity_bits = _qr_data_codewords(version) * 8
    buffer = _BitBuffer()
    buffer.append(0b0100, 4)  # mode octet
    buffer.append(len(data), _qr_length_bits(version))
    for byte in data:
        buffer.append(byte, 8)
    # Terminateur, alignement à l'octet, octets de bourrage EC/11.
    buffer.append(0, min(4, capacity_bits - len(buffer)))
    buffer.append(0, (-len(buffer)) % 8)
    pad = 0xEC
    while len(buffer) < capacity_bits:
        buffer.append(pad, 8)
        pad ^= 0xEC ^ 0x11
    return buffer.to_bytes()


def _qr_interleaved_codewords(data: bytes, version: int) -> bytes:
    """Données + correction Reed-Solomon, blocs entrelacés."""
    data_cw = _qr_data_codewords_bytes(data, version)
    num_blocks = _QR_NUM_BLOCKS_M[version]
    ecc_len = _QR_ECC_PER_BLOCK_M[version]
    total_cw = _qr_total_codewords(version)
    num_short = num_blocks - total_cw % num_blocks
    short_block_len = total_cw // num_blocks
    divisor = _rs_divisor(ecc_len)

    blocks: list[bytes] = []
    offset = 0
    for i in range(num_blocks):
        data_len = short_block_len - ecc_len + (0 if i < num_short else 1)
        block_data = data_cw[offset:offset + data_len]
        offset += data_len
        blocks.append(block_data + _rs_remainder(block_data, divisor))

    # Entrelacement standard : codewords de données bloc par bloc en
    # colonne (les blocs longs ont un codeword de données de plus, placé
    # après la partie commune), puis codewords de correction de même.
    out = bytearray()
    data_lens = [len(b) - ecc_len for b in blocks]
    for i in range(max(data_lens)):
        for block, data_len in zip(blocks, data_lens):
            if i < data_len:
                out.append(block[i])
    for i in range(ecc_len):
        for block, data_len in zip(blocks, data_lens):
            out.append(block[data_len + i])
    return bytes(out)


# --- Matrice : motifs fonctionnels, données, masques ------------------------

def _qr_mask_bit(mask: int, x: int, y: int) -> bool:
    if mask == 0:
        return (x + y) % 2 == 0
    if mask == 1:
        return y % 2 == 0
    if mask == 2:
        return x % 3 == 0
    if mask == 3:
        return (x + y) % 3 == 0
    if mask == 4:
        return (x // 3 + y // 2) % 2 == 0
    if mask == 5:
        return (x * y) % 2 + (x * y) % 3 == 0
    if mask == 6:
        return ((x * y) % 2 + (x * y) % 3) % 2 == 0
    if mask == 7:
        return ((x + y) % 2 + (x * y) % 3) % 2 == 0
    raise ValueError("Masque QR invalide.")


def _get_bit(value: int, index: int) -> bool:
    return (value >> index) & 1 != 0


class _QrMatrix:
    """Matrice de modules ; coordonnées (x = colonne, y = ligne)."""

    def __init__(self, version: int) -> None:
        self.version = version
        self.size = version * 4 + 17
        self.modules: list[list[bool]] = [
            [False] * self.size for _ in range(self.size)
        ]
        self.is_function: list[list[bool]] = [
            [False] * self.size for _ in range(self.size)
        ]
        self._draw_function_patterns()

    def _set_function(self, x: int, y: int, dark: bool) -> None:
        if 0 <= x < self.size and 0 <= y < self.size:
            self.modules[y][x] = dark
            self.is_function[y][x] = True

    def _draw_function_patterns(self) -> None:
        size = self.size
        # Motifs de synchronisation (timing).
        for i in range(size):
            self._set_function(6, i, i % 2 == 0)
            self._set_function(i, 6, i % 2 == 0)
        # Motifs de recherche (finder) + séparateurs.
        for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    dist = max(abs(dx), abs(dy))
                    self._set_function(cx + dx, cy + dy, dist not in (2, 4))
        # Motifs d'alignement.
        positions = _QR_ALIGNMENT_POSITIONS[self.version]
        for i, cy in enumerate(positions):
            for j, cx in enumerate(positions):
                if (i, j) in ((0, 0), (0, len(positions) - 1),
                              (len(positions) - 1, 0)):
                    continue  # chevauche un motif de recherche
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self._set_function(
                            cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1
                        )
        # Réserve des bits de format (valeur provisoire, masque 0).
        self.draw_format_bits(0)
        if self.version >= 7:
            self._draw_version_bits()

    def draw_format_bits(self, mask: int) -> None:
        # Niveau M = bits d'EC 00 ; BCH(15,5), générateur 0x537, masque
        # de format 0x5412.
        """Dessine les bits de format (niveau M + masque) autour des repères."""
        data = (0b00 << 3) | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = ((data << 10) | rem) ^ 0x5412
        size = self.size
        for i in range(6):
            self._set_function(8, i, _get_bit(bits, i))
        self._set_function(8, 7, _get_bit(bits, 6))
        self._set_function(8, 8, _get_bit(bits, 7))
        self._set_function(7, 8, _get_bit(bits, 8))
        for i in range(9, 15):
            self._set_function(14 - i, 8, _get_bit(bits, i))
        for i in range(8):
            self._set_function(size - 1 - i, 8, _get_bit(bits, i))
        for i in range(8, 15):
            self._set_function(8, size - 15 + i, _get_bit(bits, i))
        self._set_function(8, size - 8, True)  # module sombre

    def _draw_version_bits(self) -> None:
        rem = self.version
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = (self.version << 12) | rem
        for i in range(18):
            dark = _get_bit(bits, i)
            self._set_function(
                self.size - 11 + i % 3, i // 3, dark
            )
            self._set_function(i // 3, self.size - 11 + i % 3, dark)

    def place_data(self, codewords: bytes) -> None:
        """Placement en zigzag, de bas en haut, par paires de colonnes."""
        total_bits = len(codewords) * 8
        bit_index = 0
        size = self.size
        right = size - 1
        while right >= 1:
            if right == 6:
                right = 5  # on saute la colonne de synchronisation
            for vertical in range(size):
                for j in range(2):
                    x = right - j
                    upward = ((right + 1) & 2) == 0
                    y = size - 1 - vertical if upward else vertical
                    if not self.is_function[y][x]:
                        dark = False
                        if bit_index < total_bits:
                            dark = _get_bit(
                                codewords[bit_index >> 3],
                                7 - (bit_index & 7),
                            )
                        # Au-delà des codewords : bits de reste à 0.
                        self.modules[y][x] = dark
                        bit_index += 1
            right -= 2

    def apply_mask(self, mask: int) -> None:
        """Applique (ou retire, XOR) un masque aux modules de données."""
        for y in range(self.size):
            for x in range(self.size):
                if not self.is_function[y][x] and _qr_mask_bit(mask, x, y):
                    self.modules[y][x] = not self.modules[y][x]

    def penalty(self) -> int:
        """Pénalités ISO 18004 (approximation fidèle des 4 règles)."""
        size = self.size
        modules = self.modules
        score = 0
        lines = list(modules) + [
            [modules[y][x] for y in range(size)] for x in range(size)
        ]
        # Règle 1 : suites de 5 modules identiques ou plus.
        for line in lines:
            run_color = line[0]
            run_len = 1
            for cell in line[1:]:
                if cell == run_color:
                    run_len += 1
                else:
                    if run_len >= 5:
                        score += 3 + (run_len - 5)
                    run_color, run_len = cell, 1
            if run_len >= 5:
                score += 3 + (run_len - 5)
        # Règle 2 : blocs 2x2 de même couleur.
        for y in range(size - 1):
            for x in range(size - 1):
                if (
                    modules[y][x] == modules[y][x + 1]
                    == modules[y + 1][x] == modules[y + 1][x + 1]
                ):
                    score += 3
        # Règle 3 : motif proche d'un motif de recherche.
        patterns = (
            (True, False, True, True, True, False, True,
             False, False, False, False),
            (False, False, False, False, True, False, True,
             True, True, False, True),
        )
        for line in lines:
            for i in range(size - 10):
                if tuple(line[i:i + 11]) in patterns:
                    score += 40
        # Règle 4 : proportion de modules sombres.
        dark = sum(sum(1 for cell in row if cell) for row in modules)
        total = size * size
        k = (abs(dark * 20 - total * 10) + total - 1) // total - 1
        score += max(k, 0) * 10
        return score


def _qr_matrix(text: str) -> tuple[int, list[list[bool]]]:
    """Retourne (version, matrice de modules sans zone de silence)."""
    if not isinstance(text, str) or not text:
        raise ValueError("Le texte du code QR doit être une chaîne non vide.")
    data = text.encode("utf-8")
    version = _qr_choose_version(len(data))
    matrix = _QrMatrix(version)
    matrix.place_data(_qr_interleaved_codewords(data, version))
    best_mask, best_penalty = 0, None
    for mask in range(8):
        matrix.apply_mask(mask)
        matrix.draw_format_bits(mask)
        penalty = matrix.penalty()
        if best_penalty is None or penalty < best_penalty:
            best_mask, best_penalty = mask, penalty
        matrix.apply_mask(mask)  # annule le masque (XOR)
    matrix.apply_mask(best_mask)
    matrix.draw_format_bits(best_mask)
    return version, matrix.modules


def qr_svg(text: str, size: int = 220) -> str:
    """SVG inline d'un code QR (mode octet, niveau M, versions 1 à 10).

    ``size`` est la taille totale en pixels, zone de silence de 4 modules
    incluse. Lève ``ValueError`` si le texte dépasse la capacité de la
    version 10-M (213 octets UTF-8).
    """
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise ValueError("La taille du code QR doit être un entier positif.")
    _version, modules = _qr_matrix(text)
    count = len(modules)
    total = count + 2 * _QR_QUIET_ZONE
    # Un seul path, suites horizontales fusionnées.
    parts: list[str] = []
    for y, row in enumerate(modules):
        x = 0
        while x < count:
            if row[x]:
                start = x
                while x < count and row[x]:
                    x += 1
                parts.append(
                    f"M{start + _QR_QUIET_ZONE} {y + _QR_QUIET_ZONE}"
                    f"h{x - start}v1h{start - x}z"
                )
            else:
                x += 1
    path = "".join(parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" '
        f'height="{size}" viewBox="0 0 {total} {total}" role="img" '
        f'aria-label="Code QR" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{total}" fill="#ffffff"/>'
        f'<path d="{path}" fill="#000000"/></svg>'
    )


# ===========================================================================
# 2. Base64url et CBOR minimal
# ===========================================================================

def b64url_encode(data: bytes) -> str:
    """Encode en base64url sans bourrage (format WebAuthn JSON)."""
    return base64.urlsafe_b64encode(bytes(data)).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    """Décode du base64url, avec ou sans bourrage ; refuse le reste."""
    if not isinstance(text, str):
        raise ValueError("Valeur base64url invalide.")
    cleaned = text.strip()
    if any(c not in
           "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_="
           for c in cleaned):
        raise ValueError("Valeur base64url invalide.")
    stripped = cleaned.rstrip("=")
    padding = len(cleaned) - len(stripped)
    # Bourrage surnuméraire toléré (contrat existant : « == » décode
    # en octets vides), mais borné : « ==== » et plus est refusé.
    # La protection contre un challenge vide est dans
    # _parse_client_data (longueur minimale exigée), pas ici.
    if len(stripped) % 4 == 1 or padding > 2:
        raise ValueError("Valeur base64url invalide.")
    padded = stripped + "=" * (-len(stripped) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except Exception:
        raise ValueError("Valeur base64url invalide.") from None


def _cbor_decode_at(data: bytes, offset: int, depth: int = 0) -> tuple[object, int]:
    if depth > 32:
        raise ValueError("CBOR trop profondément imbriqué.")
    if offset >= len(data):
        raise ValueError("Données CBOR tronquées.")
    initial = data[offset]
    offset += 1
    major, info = initial >> 5, initial & 0x1F
    if info < 24:
        argument = info
    elif info == 24:
        if offset + 1 > len(data):
            raise ValueError("Données CBOR tronquées.")
        argument = data[offset]
        offset += 1
    elif info == 25:
        if major == 7:
            raise ValueError("Type CBOR non pris en charge.")
        if offset + 2 > len(data):
            raise ValueError("Données CBOR tronquées.")
        argument = struct.unpack_from(">H", data, offset)[0]
        offset += 2
    elif info == 26:
        if major == 7:
            raise ValueError("Type CBOR non pris en charge.")
        if offset + 4 > len(data):
            raise ValueError("Données CBOR tronquées.")
        argument = struct.unpack_from(">I", data, offset)[0]
        offset += 4
    elif info == 27:
        if major == 7:
            raise ValueError("Type CBOR non pris en charge.")
        if offset + 8 > len(data):
            raise ValueError("Données CBOR tronquées.")
        argument = struct.unpack_from(">Q", data, offset)[0]
        offset += 8
    else:
        # 28-30 réservés, 31 longueur indéfinie : refusés.
        raise ValueError("Type CBOR non pris en charge.")

    if major == 0:
        return argument, offset
    if major == 1:
        return -1 - argument, offset
    if major in (2, 3):
        end = offset + argument
        if end > len(data):
            raise ValueError("Données CBOR tronquées.")
        raw = data[offset:end]
        if major == 2:
            return raw, end
        try:
            return raw.decode("utf-8"), end
        except UnicodeDecodeError:
            raise ValueError("Chaîne CBOR invalide.") from None
    if major == 4:
        items = []
        for _ in range(argument):
            item, offset = _cbor_decode_at(data, offset, depth + 1)
            items.append(item)
        return items, offset
    if major == 5:
        mapping: dict = {}
        for _ in range(argument):
            key, offset = _cbor_decode_at(data, offset, depth + 1)
            value, offset = _cbor_decode_at(data, offset, depth + 1)
            try:
                mapping[key] = value
            except TypeError:
                raise ValueError("Clé CBOR invalide.") from None
        return mapping, offset
    if major == 7:
        if info == 20:
            return False, offset
        if info == 21:
            return True, offset
        if info == 22:
            return None, offset
        raise ValueError("Type CBOR non pris en charge.")
    raise ValueError("Type CBOR non pris en charge.")


def cbor_decode(data: bytes) -> object:
    """Décode une valeur CBOR complète (types majeurs 0 à 5, longueurs
    définies, plus false/true/null). Octets surnuméraires refusés."""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("Données CBOR invalides.")
    value, offset = _cbor_decode_at(bytes(data), 0)
    if offset != len(data):
        raise ValueError("Données CBOR surnuméraires.")
    return value


def _cbor_head(major: int, argument: int) -> bytes:
    if argument < 24:
        return bytes([(major << 5) | argument])
    if argument < 256:
        return bytes([(major << 5) | 24, argument])
    if argument < 65536:
        return bytes([(major << 5) | 25]) + struct.pack(">H", argument)
    if argument < 2 ** 32:
        return bytes([(major << 5) | 26]) + struct.pack(">I", argument)
    return bytes([(major << 5) | 27]) + struct.pack(">Q", argument)


def cbor_encode(value: object) -> bytes:
    """Encode en CBOR : int, bytes, str, list/tuple, dict, bool, None."""
    if value is None:
        return b"\xf6"
    if value is True:
        return b"\xf5"
    if value is False:
        return b"\xf4"
    if isinstance(value, int):
        if value >= 0:
            return _cbor_head(0, value)
        return _cbor_head(1, -1 - value)
    if isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
        return _cbor_head(2, len(raw)) + raw
    if isinstance(value, str):
        raw = value.encode("utf-8")
        return _cbor_head(3, len(raw)) + raw
    if isinstance(value, (list, tuple)):
        return _cbor_head(4, len(value)) + b"".join(
            cbor_encode(item) for item in value
        )
    if isinstance(value, dict):
        out = bytearray(_cbor_head(5, len(value)))
        for key, item in value.items():
            out += cbor_encode(key)
            out += cbor_encode(item)
        return bytes(out)
    raise ValueError("Valeur non encodable en CBOR.")


# ===========================================================================
# 3. ECDSA P-256 en Python pur
# ===========================================================================

_P256_P = (
    0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
)
_P256_A = _P256_P - 3
_P256_B = (
    0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
)
_P256_G = (
    0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
    0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5,
)
_P256_N = (
    0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
)

_Point = tuple[int, int] | None  # None = point à l'infini


def _point_add(p1: _Point, p2: _Point) -> _Point:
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


def _point_mul(scalar: int, point: _Point) -> _Point:
    result: _Point = None
    addend = point
    k = scalar
    while k:
        if k & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return result


def _point_on_curve(x: int, y: int) -> bool:
    return (
        0 <= x < _P256_P
        and 0 <= y < _P256_P
        and (y * y - (x * x * x + _P256_A * x + _P256_B)) % _P256_P == 0
    )


def ecdsa_public_from_private(private_int: int) -> tuple[int, int]:
    """Clé publique P-256 (x, y) associée à un entier privé (tests)."""
    if not isinstance(private_int, int) or not 1 <= private_int < _P256_N:
        raise ValueError("Clé privée P-256 invalide.")
    point = _point_mul(private_int, _P256_G)
    assert point is not None
    return point


def _der_encode_int(value: int) -> bytes:
    raw = value.to_bytes(max(1, (value.bit_length() + 7) // 8), "big")
    if raw[0] & 0x80:
        raw = b"\x00" + raw
    return b"\x02" + bytes([len(raw)]) + raw


def _der_encode_signature(r: int, s: int) -> bytes:
    body = _der_encode_int(r) + _der_encode_int(s)
    return b"\x30" + bytes([len(body)]) + body


def _der_decode_signature(signature: bytes) -> tuple[int, int]:
    def read_int(data: bytes, offset: int) -> tuple[int, int]:
        """Aide locale : voir le contexte de la fonction englobante."""
        if offset + 2 > len(data) or data[offset] != 0x02:
            raise ValueError("Signature ECDSA invalide.")
        length = data[offset + 1]
        start, end = offset + 2, offset + 2 + length
        if length == 0 or length & 0x80 or end > len(data):
            raise ValueError("Signature ECDSA invalide.")
        raw = data[start:end]
        if raw[0] & 0x80:  # entier négatif interdit
            raise ValueError("Signature ECDSA invalide.")
        if len(raw) > 1 and raw[0] == 0 and not raw[1] & 0x80:
            raise ValueError("Signature ECDSA invalide.")  # non minimal
        return int.from_bytes(raw, "big"), end

    if len(signature) < 2 or signature[0] != 0x30:
        raise ValueError("Signature ECDSA invalide.")
    if signature[1] & 0x80 or signature[1] != len(signature) - 2:
        raise ValueError("Signature ECDSA invalide.")
    r, offset = read_int(signature, 2)
    s, offset = read_int(signature, offset)
    if offset != len(signature):
        raise ValueError("Signature ECDSA invalide.")
    return r, s


def ecdsa_sign_for_test(private_int: int, message_bytes: bytes) -> bytes:
    """Signe ``SHA256(message_bytes)`` en ECDSA P-256, retourne du DER.

    Réservé aux tests et à la simulation d'un authenticator : nonce
    déterministe RFC 6979, ``s`` normalisé en forme basse. Ne pas utiliser
    comme mécanisme de signature de production.
    """
    if not isinstance(private_int, int) or not 1 <= private_int < _P256_N:
        raise ValueError("Clé privée P-256 invalide.")
    digest = hashlib.sha256(bytes(message_bytes)).digest()
    z = int.from_bytes(digest, "big")
    # RFC 6979 avec HMAC-SHA256.
    key_octets = private_int.to_bytes(32, "big")
    hash_octets = (z % _P256_N).to_bytes(32, "big")
    v = b"\x01" * 32
    k = b"\x00" * 32
    k = hmac.new(k, v + b"\x00" + key_octets + hash_octets,
                 hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    k = hmac.new(k, v + b"\x01" + key_octets + hash_octets,
                 hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac.new(k, v, hashlib.sha256).digest()
        nonce = int.from_bytes(v, "big")
        if 1 <= nonce < _P256_N:
            point = _point_mul(nonce, _P256_G)
            assert point is not None
            r = point[0] % _P256_N
            if r:
                s = pow(nonce, -1, _P256_N) * (z + r * private_int) % _P256_N
                if s:
                    if s > _P256_N // 2:
                        s = _P256_N - s
                    return _der_encode_signature(r, s)
        k = hmac.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()


def ecdsa_verify(public_key_x: int, public_key_y: int,
                 message_bytes: bytes, signature_der: bytes) -> bool:
    """Vérifie une signature ECDSA P-256 DER sur ``SHA256(message)``."""
    if not _point_on_curve(public_key_x, public_key_y):
        return False
    try:
        r, s = _der_decode_signature(bytes(signature_der))
    except ValueError:
        return False
    if not (1 <= r < _P256_N and 1 <= s < _P256_N):
        return False
    z = int.from_bytes(hashlib.sha256(bytes(message_bytes)).digest(), "big")
    w = pow(s, -1, _P256_N)
    point = _point_add(
        _point_mul(z * w % _P256_N, _P256_G),
        _point_mul(r * w % _P256_N, (public_key_x, public_key_y)),
    )
    return point is not None and point[0] % _P256_N == r


# ===========================================================================
# 4. WebAuthn — attestation "none" et assertion ES256
# ===========================================================================

def _webauthn_error(reason: str) -> ValueError:
    return ValueError(f"Vérification WebAuthn échouée : {reason}")


def _is_loopback_hostname(hostname: str) -> bool:
    """Hôtes pour lesquels HTTP reste un contexte sécurisé (WebAuthn)."""
    host = (hostname or "").strip().lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_expected_origin(expected_origin: str, rp_id: str = "") -> str:
    """Valide l'origine attendue et sa cohérence avec le RP ID.

    Seules sont acceptées : ``https://hôte[:port]`` (tout hôte) et
    ``http://hôte-loopback[:port]`` (contexte sécurisé navigateur).
    Ni chemin, ni requête, ni fragment, ni identifiants, ni port par
    défaut explicite (la sérialisation d'origine du navigateur l'omet :
    ``https://hôte:443`` ne correspondrait jamais au clientDataJSON).
    Si ``rp_id`` est fourni, il doit être l'hôte de l'origine ou un
    domaine parent de celui-ci. Retourne l'origine normalisée.
    """
    if not isinstance(expected_origin, str) or not expected_origin \
            or len(expected_origin) > 512 \
            or any(ord(c) < 33 or ord(c) == 127 for c in expected_origin):
        raise _webauthn_error("origine attendue invalide")
    parsed = urlparse(expected_origin)
    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if scheme not in ("http", "https") or not hostname \
            or parsed.username or parsed.password \
            or parsed.path not in ("",) or parsed.query or parsed.fragment:
        raise _webauthn_error("origine attendue invalide")
    try:
        port = parsed.port
    except ValueError:
        raise _webauthn_error("origine attendue invalide") from None
    if port is not None and not 1 <= port <= 65535:
        raise _webauthn_error("origine attendue invalide")
    if (scheme == "https" and port == 443) \
            or (scheme == "http" and port == 80):
        raise _webauthn_error(
            "origine attendue incohérente (port par défaut explicite)")
    if scheme == "http" and not _is_loopback_hostname(hostname):
        raise _webauthn_error(
            "origine HTTP non loopback refusée (HTTPS requis)")
    if rp_id:
        rp = str(rp_id).strip().lower().rstrip(".")
        if not rp or (hostname != rp and not hostname.endswith("." + rp)):
            raise _webauthn_error("origine incohérente avec le RP ID")
    host_part = f"[{hostname}]" if ":" in hostname else hostname
    return f"{scheme}://{host_part}" + (f":{port}" if port else "")


def _parse_client_data(client_data_json: bytes, expected_type: str,
                       expected_challenge_b64url: str,
                       expected_origin: str, rp_id: str = "") -> None:
    # L'origine attendue elle-même est validée : un appelant ne peut pas
    # faire accepter http://hôte-public ou une origine incohérente.
    expected_origin = validate_expected_origin(expected_origin, rp_id)
    try:
        client_data = json.loads(client_data_json.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise _webauthn_error("données client illisibles") from None
    if not isinstance(client_data, dict):
        raise _webauthn_error("données client illisibles")
    if client_data.get("type") != expected_type:
        raise _webauthn_error("type d'opération inattendu")
    if client_data.get("crossOrigin") not in (False, None):
        raise _webauthn_error("origine croisée refusée")
    challenge = client_data.get("challenge")
    if not isinstance(challenge, str):
        raise _webauthn_error("challenge absent")
    try:
        received = b64url_decode(challenge)
        expected = b64url_decode(expected_challenge_b64url)
    except ValueError:
        raise _webauthn_error("challenge invalide") from None
    # Un challenge attendu vide ou minuscule rendrait la comparaison
    # triviale (deux chaînes vides « correspondent ») : WebAuthn
    # recommande au moins 16 octets aléatoires, on l'exige ici pour
    # qu'un appelant défaillant échoue fermé, pas ouvert.
    if len(expected) < 16:
        raise _webauthn_error("challenge attendu trop court")
    if not hmac.compare_digest(received, expected):
        raise _webauthn_error("challenge incorrect")
    if client_data.get("origin") != expected_origin:
        raise _webauthn_error("origine incorrecte")


def _parse_auth_data(auth_data: bytes, rp_id: str) -> tuple[int, int, int]:
    """Retourne (drapeaux, compteur, offset après l'en-tête de 37 octets)."""
    if len(auth_data) < 37:
        raise _webauthn_error("données d'authenticator tronquées")
    rp_id_hash = auth_data[:32]
    if not hmac.compare_digest(
        rp_id_hash, hashlib.sha256(rp_id.encode("utf-8")).digest()
    ):
        raise _webauthn_error("RP ID incorrect")
    flags = auth_data[32]
    if not flags & 0x01:  # UP
        raise _webauthn_error("présence utilisateur non confirmée")
    if not flags & 0x04:  # UV
        raise _webauthn_error("vérification utilisateur non confirmée")
    sign_count = struct.unpack_from(">I", auth_data, 33)[0]
    return flags, sign_count, 37


def verify_registration(attestation_object_b64url: str,
                        client_data_json_b64url: str,
                        expected_challenge_b64url: str,
                        expected_origin: str,
                        rp_id: str) -> dict:
    """Vérifie une attestation WebAuthn au format ``"none"`` (ES256).

    Retourne ``{"credential_id": str base64url, "public_key_x": int,
    "public_key_y": int, "sign_count": int}``. Lève ``ValueError`` en cas
    d'échec. Voir les limites documentées en tête du module.
    """
    try:
        attestation_object = b64url_decode(attestation_object_b64url)
        client_data_json = b64url_decode(client_data_json_b64url)
    except ValueError:
        raise _webauthn_error("encodage base64url invalide") from None
    _parse_client_data(
        client_data_json, "webauthn.create",
        expected_challenge_b64url, expected_origin, rp_id,
    )
    try:
        attestation = cbor_decode(attestation_object)
    except ValueError:
        raise _webauthn_error("objet d'attestation illisible") from None
    if not isinstance(attestation, dict):
        raise _webauthn_error("objet d'attestation illisible")
    if attestation.get("fmt") != "none":
        raise _webauthn_error("format d'attestation non pris en charge")
    if attestation.get("attStmt") not in ({}, None):
        raise _webauthn_error("format d'attestation non pris en charge")
    auth_data = attestation.get("authData")
    if not isinstance(auth_data, bytes):
        raise _webauthn_error("données d'authenticator absentes")

    flags, sign_count, offset = _parse_auth_data(auth_data, rp_id)
    if not flags & 0x40:  # AT : données d'identifiant attestées
        raise _webauthn_error("identifiant attesté absent")
    # AAGUID (16) + longueur d'identifiant (2) + identifiant + clé COSE.
    if len(auth_data) < offset + 18:
        raise _webauthn_error("données d'authenticator tronquées")
    cred_id_len = struct.unpack_from(">H", auth_data, offset + 16)[0]
    cred_start = offset + 18
    cred_end = cred_start + cred_id_len
    if cred_id_len == 0 or cred_end > len(auth_data):
        raise _webauthn_error("identifiant d'authenticator invalide")
    credential_id = auth_data[cred_start:cred_end]
    try:
        cose_key, key_end = _cbor_decode_at(auth_data, cred_end)
    except ValueError:
        raise _webauthn_error("clé publique illisible") from None
    if key_end < len(auth_data) and not flags & 0x80:  # ED
        raise _webauthn_error("données d'authenticator surnuméraires")
    if not isinstance(cose_key, dict):
        raise _webauthn_error("clé publique illisible")
    if cose_key.get(1) != 2 or cose_key.get(3) != -7 or cose_key.get(-1) != 1:
        raise _webauthn_error("algorithme de clé non pris en charge")
    x_bytes, y_bytes = cose_key.get(-2), cose_key.get(-3)
    if not (isinstance(x_bytes, bytes) and len(x_bytes) == 32
            and isinstance(y_bytes, bytes) and len(y_bytes) == 32):
        raise _webauthn_error("clé publique illisible")
    public_x = int.from_bytes(x_bytes, "big")
    public_y = int.from_bytes(y_bytes, "big")
    if not _point_on_curve(public_x, public_y):
        raise _webauthn_error("clé publique hors courbe")
    return {
        "credential_id": b64url_encode(credential_id),
        "public_key_x": public_x,
        "public_key_y": public_y,
        "sign_count": sign_count,
    }


def verify_assertion(public_key_x: int, public_key_y: int,
                     authenticator_data_b64url: str,
                     client_data_json_b64url: str,
                     signature_b64url: str,
                     expected_challenge_b64url: str,
                     expected_origin: str,
                     rp_id: str,
                     stored_sign_count: int) -> int:
    """Vérifie une assertion WebAuthn ES256 ; retourne le nouveau compteur.

    La signature ECDSA (DER) porte sur
    ``authenticatorData || SHA256(clientDataJSON)``. Le compteur doit être
    strictement croissant, sauf si les deux compteurs valent 0
    (authenticators qui ne gèrent pas de compteur). Lève ``ValueError`` en
    cas d'échec.
    """
    try:
        auth_data = b64url_decode(authenticator_data_b64url)
        client_data_json = b64url_decode(client_data_json_b64url)
        signature = b64url_decode(signature_b64url)
    except ValueError:
        raise _webauthn_error("encodage base64url invalide") from None
    _parse_client_data(
        client_data_json, "webauthn.get",
        expected_challenge_b64url, expected_origin, rp_id,
    )
    _flags, sign_count, _offset = _parse_auth_data(auth_data, rp_id)
    if not (sign_count == 0 and stored_sign_count == 0):
        if sign_count <= stored_sign_count:
            raise _webauthn_error("compteur de signatures non croissant")
    signed = auth_data + hashlib.sha256(client_data_json).digest()
    if not ecdsa_verify(public_key_x, public_key_y, signed, signature):
        raise _webauthn_error("signature invalide")
    return sign_count
