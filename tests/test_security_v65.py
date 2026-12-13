"""Tests sécurité V6.5 — fermeture des restes V6 (Gardien des Systèmes).

1. bridge_import : JSON imbriqué borné (profondeur, clés/éléments,
   taille des chaînes, volume total), refus propre avant écriture.
2. Origine WebAuthn correcte sous HTTPS et HTTP loopback, origine
   incohérente rejetée (en-tête Origin, clientDataJSON, RP ID).
3. Enrôlement de facteur (TOTP et WebAuthn) exigeant la re-saisie du
   mot de passe, aux deux étapes.
4. Code TOTP d'activation consommé : non rejouable à la connexion.
"""
import hashlib
import hmac
import json
import os
import struct
import sys
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import empire30, views, views30, web30
from imperium_os.db import Database
from imperium_os.empire30 import V3Error, V3Service
from imperium_os.identity import IdentityError, IdentityService
from imperium_os.modules import EmpireService
from imperium_os.qr_webauthn import (b64url_encode, cbor_encode,
                                     ecdsa_public_from_private,
                                     ecdsa_sign_for_test,
                                     validate_expected_origin,
                                     verify_registration)
from imperium_os.security import totp_code

PASSWORD = "motdepasse-empereur-123"
AGENT_PASSWORD = "motdepasse-agent-123"
PRIVATE = 0x1234567890ABCDEF1234567890ABCDEF1234567890ABCDEF1234567890ABCD


class Base(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.identity = IdentityService(self.db)
        self.empire = EmpireService(self.db)
        self.v3 = V3Service(self.db, self.empire)
        self.emperor = self.identity.create_emperor(
            "empereur", "Sa Majesté", PASSWORD)
        self.app = SimpleNamespace(db=self.db, identity=self.identity,
                                   v3=self.v3)

    def count(self, table):
        return self.db.query_one(
            f"SELECT COUNT(*) AS n FROM {table}")["n"]


# --------------------------------------------------------------------------
# 1. Pont Impérial : JSON borné
# --------------------------------------------------------------------------
class TestBridgeBounds(Base):
    def signed(self, payload):
        payload = dict(payload)
        payload.setdefault("format", "imperium-pont/1")
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        payload["hash"] = hashlib.sha256(canonical.encode()).hexdigest()
        payload["signature"] = hmac.new(
            self.v3.bridge_key(self.emperor).encode(), canonical.encode(),
            hashlib.sha256).hexdigest()
        return payload

    def assert_refused_no_write(self, payload):
        before = (self.count("notes"), self.count("decisions"),
                  self.count("bridge_exchanges"))
        with self.assertRaises(V3Error):
            self.v3.bridge_import(self.emperor, payload)
        self.assertEqual(
            before, (self.count("notes"), self.count("decisions"),
                     self.count("bridge_exchanges")))

    def test_import_legitime_accepte(self):
        payload = self.signed({"notes": [
            {"title": "Note pont", "body": "Bonjour",
             "category": "Pont"}]})
        result = self.v3.bridge_import(self.emperor, json.dumps(payload))
        self.assertEqual(result["added"], 1)

    def test_profondeur_json_string_refusee_sans_recursion(self):
        deep = ('{"format":"imperium-pont/1","x":'
                + "[" * 200 + "]" * 200 + "}")
        self.assert_refused_no_write(deep)

    def test_profondeur_dict_signe_refusee(self):
        nested = current = {}
        for _ in range(30):
            current["x"] = {}
            current = current["x"]
        self.assert_refused_no_write(self.signed({"extra": nested}))

    def test_trop_de_cles_refuse(self):
        extra = {f"cle{i}": i for i in range(100)}
        self.assert_refused_no_write(self.signed({"extra": extra}))

    def test_liste_trop_longue_refusee(self):
        self.assert_refused_no_write(
            self.signed({"extra": list(range(1001))}))

    def test_chaine_trop_longue_refusee(self):
        payload = self.signed({"notes": [
            {"title": "Grosse", "body": "x" * 100_001,
             "category": "Pont"}]})
        self.assert_refused_no_write(payload)

    def test_cle_trop_longue_refusee(self):
        payload = self.signed({"notes": [{"title": "T", "k" * 129: "v"}]})
        self.assert_refused_no_write(payload)

    def test_volume_total_noeuds_refuse(self):
        payload = self.signed({"extra": [[0] * 1000 for _ in range(101)]})
        self.assert_refused_no_write(payload)

    def test_volume_total_texte_refuse(self):
        payload = self.signed({"notes": [
            {"title": "A", "body": "x" * 5000, "category": "Pont"},
            {"title": "B", "body": "y" * 5000, "category": "Pont"}]})
        with mock.patch.object(empire30, "BRIDGE_MAX_TOTAL_STRING_CHARS",
                               6000):
            self.assert_refused_no_write(payload)

    def test_cycle_et_types_non_json_refuses(self):
        payload = {"format": "imperium-pont/1", "notes": []}
        payload["extra"] = payload  # cycle : pas de RecursionError
        self.assert_refused_no_write(payload)
        self.assert_refused_no_write(
            self.signed({"extra": float("inf")}))
        self.assert_refused_no_write(self.signed({"extra": 2 ** 70}))

    def test_hash_non_textuel_refuse_proprement(self):
        payload = self.signed({"notes": []})
        payload["hash"] = 12345
        self.assert_refused_no_write(payload)

    def test_refus_avant_toute_ecriture_meme_la_cle(self):
        # Base fraîche : un payload hors bornes ne doit même pas faire
        # générer/écrire la clé du Pont (bridge_key écrit en base).
        db = Database(":memory:")
        identity = IdentityService(db)
        emperor = identity.create_emperor("empereur", "Sa Majesté",
                                          PASSWORD)
        v3 = V3Service(db, EmpireService(db))
        nested = "x"
        for _ in range(12):
            nested = [nested]
        deep = {"format": "imperium-pont/1", "x": nested}
        with self.assertRaises(V3Error):
            v3.bridge_import(emperor, deep)
        self.assertEqual(v3.setting("bridge_key"), "")


# --------------------------------------------------------------------------
# 2. Origine WebAuthn
# --------------------------------------------------------------------------
class SSLSocket:  # nom identique au socket TLS réel (détection web30)
    pass


class FakeHandler:
    def __init__(self, host="localhost:8787", tls=False, origin=None,
                 extra_headers=None, cookies=None):
        self.headers = {"Host": host}
        if origin is not None:
            self.headers["Origin"] = origin
        self.headers.update(extra_headers or {})
        self.connection = SSLSocket() if tls else object()
        self.ip = "127.0.0.1"
        self._cookies = cookies or {}
        self.status = None
        self.json_payload = None
        self.body = b""
        self.sent_headers = []

    def cookies(self):
        return dict(self._cookies)

    def send_json(self, payload, status=200):
        self.json_payload = payload
        self.status = int(status)

    def send_response(self, status):
        self.status = int(status)

    def send_header(self, name, value):
        self.sent_headers.append((name, value))

    def end_headers(self):
        pass

    def _security_headers(self):
        pass

    def _write(self, data):
        self.body += data

    def _session_cookies(self, token, user=None):
        return (f"imperium_session={token}; Path=/",)


def client_data(type_, challenge_b64, origin, cross=False):
    return json.dumps(
        {"type": type_, "challenge": challenge_b64, "origin": origin,
         "crossOrigin": cross}, separators=(",", ":")).encode()


def registration_payload(challenge_b64, origin, rp_id,
                         credential_id=b"credential-v65"):
    public_x, public_y = ecdsa_public_from_private(PRIVATE)
    cose_key = {1: 2, 3: -7, -1: 1,
                -2: public_x.to_bytes(32, "big"),
                -3: public_y.to_bytes(32, "big")}
    auth_data = (hashlib.sha256(rp_id.encode()).digest()
                 + bytes([0x01 | 0x04 | 0x40]) + struct.pack(">I", 5)
                 + b"\x00" * 16 + struct.pack(">H", len(credential_id))
                 + credential_id + cbor_encode(cose_key))
    attestation = cbor_encode(
        {"fmt": "none", "attStmt": {}, "authData": auth_data})
    return {
        "id": b64url_encode(credential_id), "type": "public-key",
        "label": "Clé de test",
        "response": {
            "attestationObject": b64url_encode(attestation),
            "clientDataJSON": b64url_encode(client_data(
                "webauthn.create", challenge_b64, origin))}}


def assertion_payload(challenge_b64, origin, rp_id, sign_count=6,
                      credential_id=b"credential-v65"):
    auth_data = (hashlib.sha256(rp_id.encode()).digest()
                 + bytes([0x01 | 0x04]) + struct.pack(">I", sign_count))
    data = client_data("webauthn.get", challenge_b64, origin)
    signature = ecdsa_sign_for_test(
        PRIVATE, auth_data + hashlib.sha256(data).digest())
    return {
        "id": b64url_encode(credential_id), "type": "public-key",
        "response": {
            "authenticatorData": b64url_encode(auth_data),
            "clientDataJSON": b64url_encode(data),
            "signature": b64url_encode(signature)}}


class TestOriginRp(unittest.TestCase):
    def origin(self, host, tls=False, origin=None, extra=None):
        return web30._origin_rp(FakeHandler(host, tls, origin, extra))

    def test_https_origine_correcte(self):
        self.assertEqual(self.origin("localhost:8787", tls=True),
                         ("https://localhost:8787", "localhost"))
        self.assertEqual(self.origin("machine.local", tls=True),
                         ("https://machine.local", "machine.local"))
        self.assertEqual(self.origin("192.168.1.20:8787", tls=True),
                         ("https://192.168.1.20:8787", "192.168.1.20"))
        # Port par défaut omis, comme le navigateur.
        self.assertEqual(self.origin("localhost:443", tls=True),
                         ("https://localhost", "localhost"))

    def test_http_loopback_accepte(self):
        self.assertEqual(self.origin("localhost:8787"),
                         ("http://localhost:8787", "localhost"))
        self.assertEqual(self.origin("127.0.0.1:8787"),
                         ("http://127.0.0.1:8787", "127.0.0.1"))
        self.assertEqual(self.origin("[::1]:8787"),
                         ("http://[::1]:8787", "::1"))
        self.assertEqual(self.origin("localhost:80"),
                         ("http://localhost", "localhost"))

    def test_http_non_loopback_refuse(self):
        for host in ("192.168.1.20:8787", "machine.local:8787",
                     "10.0.0.5:8787"):
            with self.assertRaises(ValueError, msg=host):
                self.origin(host)
        # X-Forwarded-Proto falsifié ne crée pas du HTTPS.
        with self.assertRaises(ValueError):
            self.origin("192.168.1.20:8787",
                        extra={"X-Forwarded-Proto": "https"})

    def test_origine_incoherente_refusee(self):
        with self.assertRaises(ValueError):
            self.origin("localhost:8787", tls=True,
                        origin="http://localhost:8787")
        with self.assertRaises(ValueError):
            self.origin("localhost:8787",
                        origin="http://attaquant.example:8787")
        # Cohérente : acceptée.
        self.assertEqual(
            self.origin("localhost:8787", tls=True,
                        origin="https://localhost:8787"),
            ("https://localhost:8787", "localhost"))
        # X-Forwarded-Host ignoré (aucun proxy de confiance).
        self.assertEqual(
            self.origin("localhost:8787",
                        extra={"X-Forwarded-Host": "attaquant.example"}),
            ("http://localhost:8787", "localhost"))

    def test_validate_expected_origin(self):
        self.assertEqual(
            validate_expected_origin("https://exemple.fr", "exemple.fr"),
            "https://exemple.fr")
        self.assertEqual(
            validate_expected_origin("http://localhost:8787", "localhost"),
            "http://localhost:8787")
        for bad, rp in (("http://192.168.1.20:8787", "192.168.1.20"),
                        ("https://exemple.fr:443", "exemple.fr"),
                        ("https://exemple.fr/chemin", "exemple.fr"),
                        ("https://exemple.fr", "autre.fr"),
                        ("ftp://localhost", "localhost")):
            with self.assertRaises(ValueError, msg=bad):
                validate_expected_origin(bad, rp)

    def test_client_data_origine_http_publique_refusee(self):
        # Même cohérente avec l'attendu, une origine HTTP non loopback
        # ne doit jamais être acceptée par le vérificateur.
        challenge = b64url_encode(bytes(range(32)))
        payload = registration_payload(
            challenge, "http://192.168.1.20:8787", "192.168.1.20")
        with self.assertRaises(ValueError):
            verify_registration(
                payload["response"]["attestationObject"],
                payload["response"]["clientDataJSON"], challenge,
                "http://192.168.1.20:8787", "192.168.1.20")
        # La même attestation en HTTPS est acceptée.
        payload = registration_payload(
            challenge, "https://192.168.1.20:8787", "192.168.1.20")
        result = verify_registration(
            payload["response"]["attestationObject"],
            payload["response"]["clientDataJSON"], challenge,
            "https://192.168.1.20:8787", "192.168.1.20")
        self.assertEqual(result["sign_count"], 5)


# --------------------------------------------------------------------------
# 3 + 4. Enrôlement TOTP : mot de passe + code d'activation non rejouable
# --------------------------------------------------------------------------
class TestTotpEnrollment(Base):
    def test_begin_exige_mot_de_passe(self):
        for bad in ("", "mauvais-mot-de-passe"):
            with self.assertRaises(IdentityError):
                self.identity.begin_totp_enrollment(self.emperor, bad)
        row = self.db.query_one(
            "SELECT totp_secret FROM users WHERE id = ?",
            (self.emperor.id,))
        self.assertEqual(row["totp_secret"], "")  # aucun secret révélé/créé
        setup = self.identity.begin_totp_enrollment(self.emperor, PASSWORD)
        self.assertTrue(setup["secret"])

    def test_confirm_exige_mot_de_passe_et_consomme_le_code(self):
        setup = self.identity.begin_totp_enrollment(self.emperor, PASSWORD)
        code = totp_code(setup["secret"])
        with self.assertRaises(IdentityError):
            self.identity.confirm_totp_enrollment(
                self.emperor, code, "mauvais-mot-de-passe")
        self.assertFalse(
            self.identity.get_user(self.emperor.id).totp_enabled)
        codes = self.identity.confirm_totp_enrollment(
            self.emperor, code, PASSWORD)
        self.assertEqual(len(codes), 8)
        # Rejeu du code d'activation à la connexion : refusé.
        result = self.identity.begin_login("empereur", PASSWORD,
                                           ip="10.0.0.1")
        with self.assertRaises(IdentityError):
            self.identity.complete_totp_login(
                result["challenge"], code, ip="10.0.0.1")
        # Le code de la période suivante fonctionne, une seule fois.
        next_code = totp_code(setup["secret"], time.time() + 30)
        user, _token = self.identity.complete_totp_login(
            result["challenge"], next_code, ip="10.0.0.1")
        self.assertEqual(user.username, "empereur")
        result = self.identity.begin_login("empereur", PASSWORD,
                                           ip="10.0.0.1")
        with self.assertRaises(IdentityError):
            self.identity.complete_totp_login(
                result["challenge"], next_code, ip="10.0.0.1")


# --------------------------------------------------------------------------
# 3. Enrôlement WebAuthn : mot de passe aux deux étapes, HTTPS de bout en bout
# --------------------------------------------------------------------------
class TestWebauthnEnrollment(Base):
    def options(self, user, password, tls=True, host="localhost:8787"):
        handler = FakeHandler(
            host, tls=tls,
            origin=("https://" if tls else "http://") + host)
        handled = web30.handle_webauthn(
            self.app, handler, user, "/webauthn/register/options",
            {"password": password})
        self.assertTrue(handled)
        return handler

    def test_options_exige_mot_de_passe(self):
        for bad in ("", "mauvais-mot-de-passe"):
            handler = self.options(self.emperor, bad)
            self.assertEqual(handler.status, 400)
            self.assertFalse(getattr(handler, "_webauthn_cookie", ""))
        handler = self.options(self.emperor, PASSWORD)
        self.assertEqual(handler.status, 200)
        options = json.loads(handler.body)
        self.assertEqual(options["rp"]["id"], "localhost")
        self.assertTrue(options["challenge"])
        # Cookie de défi Secure sous TLS.
        cookies = [v for k, v in handler.sent_headers
                   if k == "Set-Cookie"]
        self.assertTrue(any("Secure" in c for c in cookies))

    def test_register_https_mot_de_passe_et_connexion(self):
        handler = self.options(self.emperor, PASSWORD)
        challenge = json.loads(handler.body)["challenge"]
        cookie = handler._webauthn_cookie
        payload = registration_payload(
            challenge, "https://localhost:8787", "localhost")
        # Mauvais mot de passe : refus, rien stocké, défi non consommé.
        bad = FakeHandler("localhost:8787", tls=True,
                          origin="https://localhost:8787",
                          cookies={"imperium_webauthn": cookie})
        web30.handle_webauthn(self.app, bad, self.emperor,
                              "/webauthn/register",
                              {**payload, "password": "mauvais-mot-de-passe"})
        self.assertEqual(bad.status, 400)
        self.assertEqual(self.count("webauthn_credentials"), 0)
        # Bon mot de passe, même défi : enregistrement accepté.
        good = FakeHandler("localhost:8787", tls=True,
                           origin="https://localhost:8787",
                           cookies={"imperium_webauthn": cookie})
        web30.handle_webauthn(self.app, good, self.emperor,
                              "/webauthn/register",
                              {**payload, "password": PASSWORD})
        self.assertEqual(good.status, 200)
        self.assertEqual(self.count("webauthn_credentials"), 1)
        # Connexion par assertion HTTPS : acceptée.
        login_opts = FakeHandler("localhost:8787", tls=True,
                                 origin="https://localhost:8787")
        web30.handle_webauthn(self.app, login_opts, None,
                              "/webauthn/login/options", {})
        self.assertEqual(login_opts.status, 200)
        challenge = json.loads(login_opts.body)["challenge"]
        login = FakeHandler(
            "localhost:8787", tls=True, origin="https://localhost:8787",
            cookies={"imperium_webauthn": login_opts._webauthn_cookie})
        web30.handle_webauthn(
            self.app, login, None, "/webauthn/login",
            assertion_payload(challenge, "https://localhost:8787",
                              "localhost"))
        self.assertEqual(login.status, 200)
        self.assertIn(b'"redirect"', login.body)
        # Assertion signée pour une origine HTTP incohérente : refusée.
        login_opts = FakeHandler("localhost:8787", tls=True,
                                 origin="https://localhost:8787")
        web30.handle_webauthn(self.app, login_opts, None,
                              "/webauthn/login/options", {})
        challenge = json.loads(login_opts.body)["challenge"]
        login = FakeHandler(
            "localhost:8787", tls=True, origin="https://localhost:8787",
            cookies={"imperium_webauthn": login_opts._webauthn_cookie})
        web30.handle_webauthn(
            self.app, login, None, "/webauthn/login",
            assertion_payload(challenge, "http://localhost:8787",
                              "localhost", sign_count=7))
        self.assertEqual(login.status, 400)

    def test_defi_lie_au_compte(self):
        agent = self.identity.create_account(
            self.emperor, "agent1", "Agent", AGENT_PASSWORD, "AGENT")
        handler = self.options(self.emperor, PASSWORD)
        challenge = json.loads(handler.body)["challenge"]
        payload = registration_payload(
            challenge, "https://localhost:8787", "localhost",
            credential_id=b"credential-agent")
        # Défi émis pour l'EMPEREUR, présenté par l'agent (avec SON mot
        # de passe correct) : refusé, aucune clé stockée.
        other = FakeHandler(
            "localhost:8787", tls=True, origin="https://localhost:8787",
            cookies={"imperium_webauthn": handler._webauthn_cookie})
        web30.handle_webauthn(self.app, other, agent, "/webauthn/register",
                              {**payload, "password": AGENT_PASSWORD})
        self.assertEqual(other.status, 400)
        self.assertEqual(self.count("webauthn_credentials"), 0)

    def test_http_lan_refuse_proprement(self):
        handler = FakeHandler("192.168.1.20:8787", tls=False,
                              origin="http://192.168.1.20:8787")
        web30.handle_webauthn(self.app, handler, self.emperor,
                              "/webauthn/register/options",
                              {"password": PASSWORD})
        self.assertEqual(handler.status, 400)
        self.assertIn("HTTPS", handler.json_payload["error"])


class TestViewsPasswordFields(Base):
    def test_champs_mot_de_passe_enrolement(self):
        account = views.account_page(self.emperor, "csrf-test")
        self.assertIn('action="/account/totp/begin"', account)
        self.assertIn('name="password"', account)
        security = views30.security30_page(
            self.emperor, "csrf-test",
            self.v3.security30_state(self.emperor))
        self.assertIn('id="webauthn-password"', security)


if __name__ == "__main__":
    unittest.main()
