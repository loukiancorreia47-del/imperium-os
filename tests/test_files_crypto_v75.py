"""Tests V7.5 domaine D : chiffrement des fichiers gérés.

Construction vérifiée de façon indépendante (vecteur connu recalculé
dans le test), intégrité avant libération du clair, erreurs génériques
sans oracle, flux par blocs, rotation, helpers fichier atomiques.
Itérations PBKDF2 au minimum autorisé (100 000) pour la vitesse ;
le défaut produit reste 600 000.
"""
import hashlib
import hmac
import io
import os
import shutil
import struct
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import files_crypto75 as fc  # noqa: E402

SECRET = "phrase-de-passe-tres-longue-75"
SECRET2 = "autre-phrase-de-passe-tres-longue"
IT = fc.MIN_ITERATIONS
GENERIC = "Fichier chiffré illisible ou clé incorrecte."


def pattern(n):
    """Données déterministes non triviales (pas de répétition simple)."""
    out = bytearray()
    counter = 0
    while len(out) < n:
        out += hashlib.sha256(b"imperium75-%d" % counter).digest()
        counter += 1
    return bytes(out[:n])


class ShortRead:
    """Flux qui ne rend que quelques octets par read() (pipe lent)."""
    def __init__(self, data, step=7):
        self._buf = io.BytesIO(data)
        self._step = step

    def read(self, size=-1):
        if size is None or size < 0:
            size = self._step
        return self._buf.read(min(size, self._step))


class NonSeekable(ShortRead):
    def seek(self, *a):
        raise OSError("non repositionnable")

    def tell(self):
        raise OSError("non repositionnable")


class PartialWrite:
    """Destination qui n'accepte que quelques octets par write()."""
    def __init__(self, step=5):
        self.data = bytearray()
        self._step = step

    def write(self, chunk):
        chunk = bytes(chunk)[:self._step]
        self.data += chunk
        return len(chunk)


class TestRoundtrip(unittest.TestCase):
    def roundtrip(self, data, **kwargs):
        kwargs.setdefault("iterations", IT)
        enc = fc.encrypt_bytes(data, SECRET, **kwargs)
        self.assertEqual(len(enc), len(data) + 100)  # en-tête 68 + MAC 32
        self.assertTrue(fc.looks_encrypted(enc))
        self.assertEqual(fc.decrypt_bytes(enc, SECRET), data)
        return enc

    def test_vide_et_petits(self):
        self.roundtrip(b"")
        self.roundtrip(b"a")
        self.roundtrip("Convoyeur DM12-1 — décision validée.".encode())

    def test_toutes_valeurs_octets(self):
        self.roundtrip(bytes(range(256)) * 40)

    def test_frontieres_chunk(self):
        for n in (4095, 4096, 4097, 8192, 65536, 65537):
            self.roundtrip(pattern(n), chunk_size=4096)

    def test_gros_fichier_flux(self):
        data = pattern(2 * 1024 * 1024 + 123)
        out = io.BytesIO()
        info = fc.encrypt_stream(io.BytesIO(data), out, SECRET,
                                 iterations=IT, chunk_size=16384)
        self.assertEqual(info["plaintext_bytes"], len(data))
        self.assertEqual(info["plaintext_sha256"],
                         hashlib.sha256(data).hexdigest())
        self.assertEqual(
            info["ciphertext_sha256"],
            hashlib.sha256(out.getvalue()).hexdigest())
        back = io.BytesIO()
        info2 = fc.decrypt_stream(io.BytesIO(out.getvalue()), back, SECRET)
        self.assertEqual(back.getvalue(), data)
        self.assertEqual(info2["plaintext_sha256"],
                         info["plaintext_sha256"])

    def test_chunk_ne_change_pas_le_chiffre(self):
        # Même sel/nonce : seul l'en-tête (et donc le MAC) diffère.
        data = pattern(10000)
        a = fc.encrypt_bytes(data, SECRET, iterations=IT, chunk_size=4096,
                             salt=b"s" * 32, nonce=b"n" * 16)
        b = fc.encrypt_bytes(data, SECRET, iterations=IT,
                             chunk_size=65536, salt=b"s" * 32,
                             nonce=b"n" * 16)
        self.assertEqual(a[68:-32], b[68:-32])
        self.assertNotEqual(a, b)

    def test_aleatoire_a_chaque_chiffrement(self):
        data = pattern(5000)
        a = fc.encrypt_bytes(data, SECRET, iterations=IT)
        b = fc.encrypt_bytes(data, SECRET, iterations=IT)
        self.assertNotEqual(a, b)
        self.assertNotEqual(a[15:47], b[15:47])    # sels différents
        self.assertNotEqual(a[48:64], b[48:64])    # nonces différents
        self.assertEqual(fc.decrypt_bytes(a, SECRET), data)
        self.assertEqual(fc.decrypt_bytes(b, SECRET), data)

    def test_cle_brute_bytes(self):
        key = bytes(range(32))
        enc = fc.encrypt_bytes(b"secret industriel", key, iterations=IT)
        self.assertEqual(fc.decrypt_bytes(enc, key),
                         b"secret industriel")

    def test_flux_courts_et_ecritures_partielles(self):
        data = pattern(30000)
        dst = PartialWrite()
        fc.encrypt_stream(ShortRead(data), dst, SECRET, iterations=IT,
                          chunk_size=4096)
        back = PartialWrite()
        fc.decrypt_stream(NonSeekable(bytes(dst.data)), back, SECRET)
        self.assertEqual(bytes(back.data), data)

    def test_source_repositionnable_avec_prefixe(self):
        data = pattern(9000)
        enc = fc.encrypt_bytes(data, SECRET, iterations=IT)
        src = io.BytesIO(b"PREFIXE-IGNORE" + enc)
        src.seek(14)
        out = io.BytesIO()
        fc.decrypt_stream(src, out, SECRET)
        self.assertEqual(out.getvalue(), data)

    def test_inspect_header(self):
        enc = fc.encrypt_bytes(b"x" * 10, SECRET, iterations=IT,
                               chunk_size=8192, salt=b"s" * 32,
                               nonce=b"n" * 16)
        header = fc.inspect_header(io.BytesIO(enc))
        self.assertEqual(header.version, 1)
        self.assertEqual(header.iterations, IT)
        self.assertEqual(header.salt, b"s" * 32)
        self.assertEqual(header.nonce, b"n" * 16)
        self.assertEqual(header.chunk_size, 8192)
        self.assertEqual(header.header_size, 68)
        self.assertFalse(fc.looks_encrypted(b"%PDF-1.7"))
        self.assertFalse(fc.looks_encrypted(b""))
        self.assertFalse(fc.looks_encrypted("IMPFCR75"))


class TestKnownAnswer(unittest.TestCase):
    def test_vecteur_recalcule_independamment(self):
        # Recalcul complet depuis la spécification du module : si la
        # construction dérive (domaine, compteur, ordre MAC), ce test
        # casse — c'est voulu.
        data = pattern(1000)
        salt, nonce = bytes(range(32)), bytes(range(16))
        enc = fc.encrypt_bytes(data, SECRET, iterations=IT,
                               chunk_size=4096, salt=salt, nonce=nonce,
                               context="v55_file:7:42")
        material = hashlib.pbkdf2_hmac(
            "sha256", SECRET.encode(), salt, IT, dklen=64)
        enc_key = hmac.digest(material, b"imperium-file75-enc", "sha256")
        mac_key = hmac.digest(material, b"imperium-file75-mac-key",
                              "sha256")
        stream = b""
        counter = 0
        while len(stream) < len(data):
            stream += hmac.digest(
                enc_key,
                b"imperium-file75-stream" + nonce
                + struct.pack(">Q", counter), "sha256")
            counter += 1
        ciphertext = bytes(a ^ b for a, b in zip(data, stream))
        header = (b"IMPFCR75" + bytes([1, 1]) + struct.pack(">I", IT)
                  + bytes([32]) + salt + bytes([16]) + nonce
                  + struct.pack(">I", 4096))
        context = b"v55_file:7:42"
        mac = hmac.new(mac_key, b"imperium-file75-mac", hashlib.sha256)
        mac.update(struct.pack(">I", len(context)))
        mac.update(context)
        mac.update(header)
        mac.update(ciphertext)
        self.assertEqual(enc, header + ciphertext + mac.digest())


class TestIntegrityGenericErrors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = pattern(20000)
        cls.enc = fc.encrypt_bytes(cls.data, SECRET, iterations=IT,
                                   chunk_size=4096,
                                   context="v55_file:1:42")

    def assert_generic(self, blob, secret=SECRET,
                       context="v55_file:1:42", **kwargs):
        out = io.BytesIO()
        with self.assertRaises(fc.FileCryptoError) as ctx:
            fc.decrypt_stream(io.BytesIO(blob), out, secret,
                              context=context, **kwargs)
        # Même type, même message, aucun clair libéré.
        self.assertEqual(str(ctx.exception), GENERIC)
        self.assertEqual(out.getvalue(), b"")

    def flip(self, blob, pos):
        blob = bytearray(blob)
        blob[pos] ^= 0x01
        return bytes(blob)

    def test_mauvais_secret_et_contexte(self):
        self.assert_generic(self.enc, secret=SECRET2)
        self.assert_generic(self.enc, context="v55_file:1:43")
        self.assert_generic(self.enc, context="")
        self.assert_generic(self.enc, secret="court")

    def test_alteration_chaque_region(self):
        positions = {
            "magic": 0, "version": 8, "kdf": 9, "iterations": 13,
            "salt_len": 14, "salt": 20, "nonce_len": 47, "nonce": 55,
            "chunk_size": 67, "ciphertext_debut": 68,
            "ciphertext_milieu": 10000,
            "ciphertext_fin": len(self.enc) - 33,
            "mac": len(self.enc) - 1,
        }
        for label, pos in positions.items():
            with self.subTest(region=label):
                self.assert_generic(self.flip(self.enc, pos))

    def test_troncatures_et_allongement(self):
        for n in (0, 5, 13, 14, 40, 67, 68, 69, 100,
                  len(self.enc) - 32, len(self.enc) - 1):
            with self.subTest(longueur=n):
                self.assert_generic(self.enc[:n])
        self.assert_generic(self.enc + b"\x00")
        self.assert_generic(self.enc + self.enc[:100])
        self.assert_generic(b"pas un fichier chiffre du tout" * 10)
        self.assert_generic(b"")

    def test_echange_de_chiffres_entre_lignes(self):
        # Anti-swap : le chiffré d'une ligne ne se déchiffre pas sous
        # le contexte d'une autre (propriétaire/fichier).
        other = fc.encrypt_bytes(self.data, SECRET, iterations=IT,
                                 context="v55_file:2:42")
        self.assert_generic(other)  # contexte par défaut du test : 1:42
        self.assertEqual(
            fc.decrypt_bytes(other, SECRET, context="v55_file:2:42"),
            self.data)

    def test_entete_forge_anti_dos(self):
        # Itérations astronomiques ou rétrogradées, chunk démesuré :
        # rejet immédiat, sans dérivation coûteuse.
        for offset, value in ((10, 2_000_000_000), (10, 1),
                              (10, fc.MIN_ITERATIONS - 1),
                              (64, 2_000_000_000)):
            blob = bytearray(self.enc)
            blob[offset:offset + 4] = struct.pack(">I", value)
            started = time.monotonic()
            self.assert_generic(bytes(blob))
            self.assertLess(time.monotonic() - started, 2.0)

    def test_max_bytes(self):
        self.assert_generic(self.enc, max_bytes=len(self.data) - 1)
        out = io.BytesIO()
        info = fc.decrypt_stream(io.BytesIO(self.enc), out, SECRET,
                                 context="v55_file:1:42",
                                 max_bytes=len(self.data))
        self.assertEqual(info["plaintext_bytes"], len(self.data))
        with self.assertRaises(fc.FileCryptoError):
            fc.encrypt_bytes(pattern(1000), SECRET, iterations=IT,
                             max_bytes=999)


class TestEncryptValidation(unittest.TestCase):
    def test_secret_trop_court(self):
        with self.assertRaises(fc.FileCryptoError):
            fc.encrypt_bytes(b"x", "court", iterations=IT)
        with self.assertRaises(fc.FileCryptoError):
            fc.encrypt_bytes(b"x", b"12345678", iterations=IT)
        with self.assertRaises(fc.FileCryptoError):
            fc.encrypt_bytes(b"x", 12345, iterations=IT)

    def test_parametres_hors_bornes(self):
        for kwargs in ({"iterations": fc.MIN_ITERATIONS - 1},
                       {"iterations": fc.MAX_ITERATIONS + 1},
                       {"iterations": "beaucoup"},
                       {"chunk_size": 1024},
                       {"chunk_size": fc.MAX_CHUNK_SIZE + 1},
                       {"max_bytes": -1},
                       {"context": "x" * (fc.MAX_CONTEXT_BYTES + 1)},
                       {"salt": b"trop-court"},
                       {"nonce": b"court"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(fc.FileCryptoError):
                    fc.encrypt_bytes(b"x", SECRET, **kwargs)

    def test_types_invalides(self):
        with self.assertRaises(fc.FileCryptoError):
            fc.encrypt_bytes("texte", SECRET, iterations=IT)
        with self.assertRaises(fc.FileCryptoError) as ctx:
            fc.decrypt_bytes("texte", SECRET)
        self.assertEqual(str(ctx.exception), GENERIC)

    def test_defauts_produit(self):
        self.assertEqual(fc.DEFAULT_ITERATIONS, 600_000)
        self.assertEqual(fc.SALT_BYTES, 32)
        self.assertEqual(fc.NONCE_BYTES, 16)
        self.assertEqual(fc.MAC_BYTES, 32)


class TestRotation(unittest.TestCase):
    def test_rotation_flux(self):
        data = pattern(50000)
        enc = fc.encrypt_bytes(data, SECRET, iterations=IT,
                               context="v55_file:1:42")
        out = io.BytesIO()
        info = fc.rotate_stream(io.BytesIO(enc), out, SECRET, SECRET2,
                                context="v55_file:1:42", iterations=IT)
        self.assertEqual(info["plaintext_sha256"],
                         hashlib.sha256(data).hexdigest())
        self.assertEqual(info["rotated_from_iterations"], IT)
        rotated = out.getvalue()
        self.assertNotEqual(rotated, enc)
        self.assertEqual(
            fc.decrypt_bytes(rotated, SECRET2, context="v55_file:1:42"),
            data)
        with self.assertRaises(fc.FileCryptoError):
            fc.decrypt_bytes(rotated, SECRET, context="v55_file:1:42")

    def test_rotation_mauvais_ancien_secret_rien_ecrit(self):
        enc = fc.encrypt_bytes(pattern(5000), SECRET, iterations=IT)
        out = io.BytesIO()
        with self.assertRaises(fc.FileCryptoError) as ctx:
            fc.rotate_stream(io.BytesIO(enc), out, SECRET2, SECRET,
                             iterations=IT)
        self.assertEqual(str(ctx.exception), GENERIC)
        self.assertEqual(out.getvalue(), b"")

    def test_rotation_changement_contexte(self):
        data = pattern(3000)
        enc = fc.encrypt_bytes(data, SECRET, iterations=IT,
                               context="ancien")
        out = io.BytesIO()
        fc.rotate_stream(io.BytesIO(enc), out, SECRET, SECRET2,
                         context="ancien", new_context="nouveau",
                         iterations=IT)
        self.assertEqual(
            fc.decrypt_bytes(out.getvalue(), SECRET2, context="nouveau"),
            data)
        with self.assertRaises(fc.FileCryptoError):
            fc.decrypt_bytes(out.getvalue(), SECRET2, context="ancien")


class TestFileHelpers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="imperium75-crypto-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def path(self, name):
        return os.path.join(self.tmp, name)

    def leftovers(self):
        return [n for n in os.listdir(self.tmp)
                if n.startswith(".imperium75-")]

    def test_aller_retour_fichier(self):
        data = pattern(300000)
        with open(self.path("clair.bin"), "wb") as fh:
            fh.write(data)
        fc.encrypt_file(self.path("clair.bin"), self.path("chiffre.bin"),
                        SECRET, iterations=IT)
        fc.decrypt_file(self.path("chiffre.bin"), self.path("retour.bin"),
                        SECRET)
        with open(self.path("retour.bin"), "rb") as fh:
            self.assertEqual(fh.read(), data)
        self.assertEqual(self.leftovers(), [])

    def test_refus_ecrasement_et_meme_chemin(self):
        with open(self.path("a.bin"), "wb") as fh:
            fh.write(b"donnees")
        with open(self.path("b.bin"), "wb") as fh:
            fh.write(b"existant")
        with self.assertRaises(fc.FileCryptoError):
            fc.encrypt_file(self.path("a.bin"), self.path("b.bin"),
                            SECRET, iterations=IT)
        with self.assertRaises(fc.FileCryptoError):
            fc.encrypt_file(self.path("a.bin"), self.path("a.bin"),
                            SECRET, iterations=IT)
        with open(self.path("b.bin"), "rb") as fh:
            self.assertEqual(fh.read(), b"existant")

    def test_dechiffrement_echoue_destination_intacte(self):
        enc = bytearray(fc.encrypt_bytes(pattern(5000), SECRET,
                                         iterations=IT))
        enc[-1] ^= 1
        with open(self.path("chiffre.bin"), "wb") as fh:
            fh.write(bytes(enc))
        with open(self.path("sortie.bin"), "wb") as fh:
            fh.write(b"ancien contenu a preserver")
        with self.assertRaises(fc.FileCryptoError):
            fc.decrypt_file(self.path("chiffre.bin"),
                            self.path("sortie.bin"), SECRET,
                            overwrite=True)
        with open(self.path("sortie.bin"), "rb") as fh:
            self.assertEqual(fh.read(), b"ancien contenu a preserver")
        self.assertEqual(self.leftovers(), [])

    def test_rotation_en_place_atomique(self):
        data = pattern(80000)
        with open(self.path("f.bin"), "wb") as fh:
            fh.write(data)
        fc.encrypt_file(self.path("f.bin"), self.path("f.enc"), SECRET,
                        iterations=IT)
        with open(self.path("f.enc"), "rb") as fh:
            before = fh.read()
        # Mauvais ancien secret : fichier inchangé, octet pour octet.
        with self.assertRaises(fc.FileCryptoError):
            fc.rotate_file(self.path("f.enc"), SECRET2, SECRET,
                           iterations=IT)
        with open(self.path("f.enc"), "rb") as fh:
            self.assertEqual(fh.read(), before)
        fc.rotate_file(self.path("f.enc"), SECRET, SECRET2,
                       iterations=IT)
        fc.decrypt_file(self.path("f.enc"), self.path("retour.bin"),
                        SECRET2)
        with open(self.path("retour.bin"), "rb") as fh:
            self.assertEqual(fh.read(), data)
        self.assertEqual(self.leftovers(), [])


if __name__ == "__main__":
    unittest.main()
