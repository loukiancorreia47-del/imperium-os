"""Tests QR Code (SVG, niveau M, versions 1-10) et WebAuthn (attestation
"none", assertion ES256) en bibliothèque standard uniquement."""
import hashlib
import json
import re
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os.qr_webauthn import (
    _qr_matrix,
    b64url_decode,
    b64url_encode,
    cbor_decode,
    cbor_encode,
    ecdsa_public_from_private,
    ecdsa_sign_for_test,
    ecdsa_verify,
    qr_svg,
    verify_assertion,
    verify_registration,
)

RP_ID = "localhost"
ORIGIN = "http://localhost:8787"
CHALLENGE = bytes(range(32))
PRIVATE = 0x1234567890ABCDEF1234567890ABCDEF1234567890ABCDEF1234567890ABCD


def client_data(type_, challenge=CHALLENGE, origin=ORIGIN):
    return json.dumps(
        {
            "type": type_,
            "challenge": b64url_encode(challenge),
            "origin": origin,
            "crossOrigin": False,
        },
        separators=(",", ":"),
    ).encode("utf-8")


def build_registration(flags=0x01 | 0x04 | 0x40, sign_count=5, fmt="none",
                       rp_id=RP_ID, credential_id=b"credential-123"):
    public_x, public_y = ecdsa_public_from_private(PRIVATE)
    cose_key = {
        1: 2,
        3: -7,
        -1: 1,
        -2: public_x.to_bytes(32, "big"),
        -3: public_y.to_bytes(32, "big"),
    }
    auth_data = (
        hashlib.sha256(rp_id.encode("utf-8")).digest()
        + bytes([flags])
        + struct.pack(">I", sign_count)
        + b"\x00" * 16  # AAGUID
        + struct.pack(">H", len(credential_id))
        + credential_id
        + cbor_encode(cose_key)
    )
    attestation = cbor_encode(
        {"fmt": fmt, "attStmt": {}, "authData": auth_data}
    )
    return attestation, credential_id, public_x, public_y


def build_assertion(sign_count=6, flags=0x01 | 0x04, rp_id=RP_ID,
                    challenge=CHALLENGE, origin=ORIGIN):
    auth_data = (
        hashlib.sha256(rp_id.encode("utf-8")).digest()
        + bytes([flags])
        + struct.pack(">I", sign_count)
    )
    data = client_data("webauthn.get", challenge, origin)
    signature = ecdsa_sign_for_test(
        PRIVATE, auth_data + hashlib.sha256(data).digest()
    )
    return auth_data, data, signature


class TestQrSvg(unittest.TestCase):
    def test_url_courte(self):
        svg = qr_svg("https://example.com")
        self.assertTrue(svg.startswith("<svg "))
        self.assertIn('width="220"', svg)
        self.assertIn('fill="#ffffff"', svg)  # fond + zone de silence
        self.assertIn("<path ", svg)
        version, modules = _qr_matrix("https://example.com")
        self.assertEqual(version, 2)
        total = len(modules) + 8
        self.assertIn(f'viewBox="0 0 {total} {total}"', svg)

    def test_texte_long_version_superieure(self):
        version, modules = _qr_matrix("x" * 100)
        self.assertGreater(version, 1)
        self.assertEqual(len(modules), version * 4 + 17)
        svg = qr_svg("otpauth://totp/IMPERIUM:empereur"
                     "?secret=JBSWY3DPEHPK3PXP&issuer=IMPERIUM")
        self.assertIn("<path ", svg)

    def test_frontieres_versions(self):
        self.assertEqual(_qr_matrix("A" * 14)[0], 1)
        self.assertEqual(_qr_matrix("A" * 15)[0], 2)
        self.assertEqual(_qr_matrix("A" * 213)[0], 10)
        # UTF-8 : 107 caractères accentués = 214 octets, trop long.
        with self.assertRaises(ValueError):
            qr_svg("é" * 107)

    def test_trop_long(self):
        with self.assertRaises(ValueError):
            qr_svg("A" * 214)

    def test_vide_et_taille_invalide(self):
        with self.assertRaises(ValueError):
            qr_svg("")
        with self.assertRaises(ValueError):
            qr_svg("test", size=0)

    def test_determinisme(self):
        self.assertEqual(qr_svg("IMPERIUM OS"), qr_svg("IMPERIUM OS"))
        self.assertNotEqual(qr_svg("IMPERIUM OS"), qr_svg("IMPERIUM OS!"))

    def test_zone_de_silence(self):
        # Aucun module sombre du path ne touche le bord : coordonnées des
        # déplacements M toutes >= 4 (zone de silence) et < total - 4.
        svg = qr_svg("https://example.com")
        total = int(re.search(r'viewBox="0 0 (\d+) \d+"', svg).group(1))
        coords = [
            (int(x), int(y))
            for x, y in re.findall(r"M(\d+) (\d+)h", svg)
        ]
        self.assertTrue(coords)
        for x, y in coords:
            self.assertGreaterEqual(x, 4)
            self.assertGreaterEqual(y, 4)
            self.assertLess(x, total - 4)
            self.assertLess(y, total - 4)

    def test_motifs_structurels(self):
        _version, m = _qr_matrix("https://example.com")
        size = len(m)
        # Motifs de recherche : coins sombres, anneau blanc, centre 3x3.
        for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
            self.assertTrue(m[cy - 3][cx - 3])
            self.assertFalse(m[cy - 2][cx - 2])
            self.assertTrue(m[cy][cx])
            self.assertTrue(m[cy + 1][cx + 1])
        # Séparateurs blancs autour du motif haut-gauche.
        self.assertFalse(any(m[7][x] for x in range(8)))
        self.assertFalse(any(m[y][7] for y in range(8)))
        # Synchronisation alternée entre les motifs.
        for i in range(8, size - 8):
            self.assertEqual(m[6][i], i % 2 == 0)
            self.assertEqual(m[i][6], i % 2 == 0)
        # Module sombre toujours présent.
        self.assertTrue(m[size - 8][8])

    def test_bits_de_format_niveau_m(self):
        _version, m = _qr_matrix("IMPERIUM OS")
        positions = (
            [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)]
            + [(14 - i, 8) for i in range(9, 15)]
        )
        bits = 0
        for i, (x, y) in enumerate(positions):
            if m[y][x]:
                bits |= 1 << i
        data = (bits ^ 0x5412) >> 10
        self.assertEqual(data >> 3, 0b00)  # niveau M
        # Contrôle BCH : le reste de la division par 0x537 doit être nul.
        rem = bits ^ 0x5412
        for i in reversed(range(10, 15)):
            if (rem >> i) & 1:
                rem ^= 0x537 << (i - 10)
        self.assertEqual(rem, 0)


class TestCborEtBase64url(unittest.TestCase):
    def test_vecteurs_rfc8949(self):
        self.assertEqual(cbor_decode(bytes.fromhex("00")), 0)
        self.assertEqual(cbor_decode(bytes.fromhex("1864")), 100)
        self.assertEqual(cbor_decode(bytes.fromhex("20")), -1)
        self.assertEqual(cbor_decode(bytes.fromhex("3863")), -100)
        self.assertEqual(cbor_decode(bytes.fromhex("6161")), "a")
        self.assertEqual(cbor_decode(bytes.fromhex("83010203")), [1, 2, 3])
        self.assertEqual(cbor_decode(bytes.fromhex("a1616101")), {"a": 1})
        self.assertEqual(cbor_decode(bytes.fromhex("420102")), b"\x01\x02")

    def test_roundtrip(self):
        values = [
            0, 23, 24, 255, 256, 65535, 65536, 2 ** 32, -1, -24, -25,
            -1000, "", "IMPERIUM", "été", b"", b"\x00\xff" * 40,
            [], [1, "deux", [3]], {}, {1: 2, 3: -7, -1: 1, "fmt": "none"},
            {"authData": b"\x01" * 37, "attStmt": {}},
            True, False, None,
        ]
        for value in values:
            self.assertEqual(cbor_decode(cbor_encode(value)), value)

    def test_cbor_invalide(self):
        for raw in (b"", b"\x18", b"\x5f\xff", b"\x83\x01\x02",
                    b"\x01\x02", b"\x62\xc3\x28"):
            with self.assertRaises(ValueError):
                cbor_decode(raw)

    def test_base64url(self):
        for raw in (b"", b"\xfb\xff\xfe", bytes(range(256))):
            encoded = b64url_encode(raw)
            self.assertNotIn("=", encoded)
            self.assertEqual(b64url_decode(encoded), raw)
            self.assertEqual(b64url_decode(encoded + "=="), raw)
        with self.assertRaises(ValueError):
            b64url_decode("pas du base64url !")
        with self.assertRaises(ValueError):
            b64url_decode("A")  # longueur impossible


class TestEcdsa(unittest.TestCase):
    def test_cle_publique_generateur(self):
        # Clé privée 1 -> point générateur P-256 connu.
        x, y = ecdsa_public_from_private(1)
        self.assertEqual(
            x,
            0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
        )
        self.assertEqual(
            y,
            0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5,
        )

    def test_sign_verify(self):
        public_x, public_y = ecdsa_public_from_private(PRIVATE)
        message = b"authData fictif" + hashlib.sha256(b"client").digest()
        signature = ecdsa_sign_for_test(PRIVATE, message)
        self.assertEqual(signature[0], 0x30)  # séquence DER
        self.assertTrue(ecdsa_verify(public_x, public_y, message, signature))
        # Déterministe (RFC 6979).
        self.assertEqual(signature, ecdsa_sign_for_test(PRIVATE, message))

    def test_message_altere_refuse(self):
        public_x, public_y = ecdsa_public_from_private(PRIVATE)
        signature = ecdsa_sign_for_test(PRIVATE, b"message original")
        self.assertFalse(
            ecdsa_verify(public_x, public_y, b"message altere", signature)
        )
        altered = signature[:-1] + bytes([signature[-1] ^ 0x01])
        self.assertFalse(
            ecdsa_verify(public_x, public_y, b"message original", altered)
        )
        other_x, other_y = ecdsa_public_from_private(PRIVATE + 1)
        self.assertFalse(
            ecdsa_verify(other_x, other_y, b"message original", signature)
        )
        self.assertFalse(
            ecdsa_verify(public_x, public_y, b"message original", b"\x30\x00")
        )


class TestWebAuthnRegistration(unittest.TestCase):
    def verify(self, attestation, data=None, challenge=CHALLENGE,
               origin=ORIGIN, rp_id=RP_ID):
        if data is None:
            data = client_data("webauthn.create")
        return verify_registration(
            b64url_encode(attestation),
            b64url_encode(data),
            b64url_encode(challenge),
            origin,
            rp_id,
        )

    def test_attestation_none_synthetique(self):
        attestation, credential_id, public_x, public_y = build_registration()
        result = self.verify(attestation)
        self.assertEqual(result["credential_id"], b64url_encode(credential_id))
        self.assertEqual(result["public_key_x"], public_x)
        self.assertEqual(result["public_key_y"], public_y)
        self.assertEqual(result["sign_count"], 5)

    def test_challenge_faux_refuse(self):
        attestation, *_ = build_registration()
        with self.assertRaises(ValueError):
            self.verify(attestation, challenge=b"\xff" * 32)
        data = client_data("webauthn.create", challenge=b"\xff" * 32)
        with self.assertRaises(ValueError):
            self.verify(attestation, data=data)

    def test_origine_et_rp_refuses(self):
        attestation, *_ = build_registration()
        with self.assertRaises(ValueError):
            self.verify(attestation, origin="https://attaquant.example")
        with self.assertRaises(ValueError):
            self.verify(attestation, rp_id="attaquant.example")
        data = client_data("webauthn.create",
                           origin="https://attaquant.example")
        with self.assertRaises(ValueError):
            self.verify(attestation, data=data)

    def test_format_et_drapeaux_refuses(self):
        attestation, *_ = build_registration(fmt="packed")
        with self.assertRaises(ValueError):
            self.verify(attestation)
        # Sans UV (0x04), sans UP (0x01), sans AT (0x40).
        for flags in (0x01 | 0x40, 0x04 | 0x40, 0x01 | 0x04):
            attestation, *_ = build_registration(flags=flags)
            with self.assertRaises(ValueError):
                self.verify(attestation)

    def test_type_incorrect_refuse(self):
        attestation, *_ = build_registration()
        with self.assertRaises(ValueError):
            self.verify(attestation, data=client_data("webauthn.get"))


class TestWebAuthnAssertion(unittest.TestCase):
    def setUp(self):
        self.public_x, self.public_y = ecdsa_public_from_private(PRIVATE)

    def verify(self, auth_data, data, signature, stored=5,
               challenge=CHALLENGE, origin=ORIGIN, rp_id=RP_ID):
        return verify_assertion(
            self.public_x,
            self.public_y,
            b64url_encode(auth_data),
            b64url_encode(data),
            b64url_encode(signature),
            b64url_encode(challenge),
            origin,
            rp_id,
            stored,
        )

    def test_assertion_synthetique(self):
        auth_data, data, signature = build_assertion(sign_count=6)
        self.assertEqual(self.verify(auth_data, data, signature), 6)

    def test_signature_alteree_refusee(self):
        auth_data, data, signature = build_assertion()
        altered = signature[:-1] + bytes([signature[-1] ^ 0x01])
        with self.assertRaises(ValueError):
            self.verify(auth_data, data, altered)

    def test_challenge_faux_refuse(self):
        auth_data, data, signature = build_assertion()
        with self.assertRaises(ValueError):
            self.verify(auth_data, data, signature, challenge=b"\x00" * 32)

    def test_compteur(self):
        # Rejeu : compteur égal ou inférieur au compteur stocké refusé.
        for count in (5, 4):
            auth_data, data, signature = build_assertion(sign_count=count)
            with self.assertRaises(ValueError):
                self.verify(auth_data, data, signature, stored=5)
        # Authenticator sans compteur : 0/0 accepté.
        auth_data, data, signature = build_assertion(sign_count=0)
        self.assertEqual(
            self.verify(auth_data, data, signature, stored=0), 0
        )

    def test_rp_et_drapeaux_refuses(self):
        auth_data, data, signature = build_assertion(rp_id="autre.example")
        with self.assertRaises(ValueError):
            self.verify(auth_data, data, signature)
        auth_data, data, signature = build_assertion(flags=0x01)  # sans UV
        with self.assertRaises(ValueError):
            self.verify(auth_data, data, signature)


if __name__ == "__main__":
    unittest.main()
