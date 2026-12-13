"""Fuzzing HTTP + matrice de permissions V6 (serveur réel, socket brut).

- Inventaire automatisé des routes V5/V5.5 (web50/web55) : chaque GET
  et POST testé sans session, AGENT, ADMINISTRATEUR, EMPEREUR.
- CSRF : chaque POST sans jeton (session valide) doit être refusé 403.
- Requêtes malformées : en-têtes géants, méthodes exotiques, corps
  tronqués, Content-Length négatif/doublé/underscore, Transfer-Encoding,
  encodages cassés, Host hostile/IPv6 — aucun crash, aucune connexion
  pendante, le serveur répond toujours /health ensuite.
Base de test temporaire, jamais data/.
"""
import http.client
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import web50, web55
from imperium_os.web import serve

CSRF = "jeton-csrf-v6-test"


class ServerBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.server = serve("127.0.0.1", 0, os.path.join(cls.tmp, "t.db"))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()
        app = cls.server.app
        cls.emp = app.identity.create_emperor(
            "empereur", "Sa Majesté", "motdepasse-tres-long-1")
        cls.admin = app.identity.create_account(
            cls.emp, "admin1", "Admin", "motdepasse-admin-123",
            "ADMINISTRATEUR")
        cls.agent = app.identity.create_account(
            cls.emp, "agent1", "Agent", "motdepasse-agent-123", "AGENT")
        cls.tokens = {}
        for name, username, password in (
                ("empereur", "empereur", "motdepasse-tres-long-1"),
                ("admin", "admin1", "motdepasse-admin-123"),
                ("agent", "agent1", "motdepasse-agent-123")):
            _, token = app.identity.authenticate(username, password,
                                                 ip="127.0.0.1")
            cls.tokens[name] = token

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def request(self, method, path, role=None, form=None, csrf=True,
                headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port,
                                          timeout=15)
        body = None
        hdrs = dict(headers or {})
        cookies = []
        if role:
            cookies.append(f"imperium_session={self.tokens[role]}")
        if csrf:
            cookies.append(f"imperium_csrf={CSRF}")
        if cookies:
            hdrs["Cookie"] = "; ".join(cookies)
        if form is not None:
            data = dict(form)
            if csrf:
                data.setdefault("csrf", CSRF)
            body = urllib.parse.urlencode(data)
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        conn.request(method, path, body=body, headers=hdrs)
        response = conn.getresponse()
        payload = response.read()
        conn.close()
        return response.status, payload

    def raw(self, payload: bytes, read_timeout=5) -> bytes:
        sock = socket.create_connection(("127.0.0.1", self.port),
                                        timeout=read_timeout)
        try:
            sock.sendall(payload)
            sock.settimeout(read_timeout)
            chunks = []
            try:
                while True:
                    chunk = sock.recv(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    if sum(len(c) for c in chunks) > 2_000_000:
                        break
            except (socket.timeout, ConnectionResetError):
                pass
            return b"".join(chunks)
        finally:
            sock.close()

    def assert_alive(self):
        status, _ = self.request("GET", "/health", csrf=False)
        self.assertEqual(status, 200)


class TestMatricePermissions(ServerBase):
    # Routes GET réservées (AGENT refusé) parmi V5/V5.5.
    AGENT_FORBIDDEN_GET = {"/automations", "/quality", "/webhooks",
                           "/export/objectifs.csv"}
    ADMIN_FORBIDDEN_GET = {"/automations", "/quality", "/webhooks",
                           "/export/objectifs.csv"}
    AGENT_FORBIDDEN_POST = {
        "/goals", "/goals/step", "/goals/step/toggle", "/goals/status",
        "/maintenance/equipment", "/maintenance/intervention",
        "/maintenance/complete", "/calendar", "/automations",
        "/automations/run", "/automations/toggle", "/quality/repair",
        "/fulltext/reindex", "/webhooks", "/webhooks/test",
        "/webhooks/toggle", "/webhooks/delete",
        "/v55/guardians-queue", "/v55/guardians-queue/cancel",
        "/v55/guardians-queue/retry", "/v55/guardians-queue/process",
    }

    def test_matrice_get_v5_v55(self):
        routes = sorted(web50.GET_ROUTES | web55.GET_ROUTES
                        | {"/export/objectifs.csv",
                           "/v55/files/1/download",
                           "/v55/messages/1", "/v55/documents/1"})
        for path in routes:
            status, _ = self.request("GET", path, role=None)
            self.assertIn(status, (303, 403), f"sans session {path}")
            status, _ = self.request("GET", path, role="agent")
            self.assertNotEqual(status, 500, f"agent {path}")
            if path in self.AGENT_FORBIDDEN_GET:
                self.assertEqual(status, 403, f"agent {path}")
            status, _ = self.request("GET", path, role="admin")
            self.assertNotEqual(status, 500, f"admin {path}")
            if path in self.ADMIN_FORBIDDEN_GET:
                self.assertEqual(status, 403, f"admin {path}")
            status, _ = self.request("GET", path, role="empereur")
            self.assertNotEqual(status, 500, f"empereur {path}")
            self.assertNotEqual(status, 403, f"empereur {path}")

    def test_matrice_post_v5_v55_et_csrf(self):
        routes = sorted(web50.POST_ROUTES | web55.POST_ROUTES)
        for path in routes:
            # Sans session, avec CSRF cohérent : redirection login.
            status, _ = self.request("POST", path, role=None, form={})
            self.assertIn(status, (303, 403), f"sans session {path}")
            # Session EMPEREUR sans jeton CSRF : toujours 403.
            status, _ = self.request("POST", path, role="empereur",
                                     form={}, csrf=False)
            self.assertEqual(status, 403, f"CSRF absent {path}")
            # Mauvais jeton : 403 aussi.
            status, _ = self.request(
                "POST", path, role="empereur",
                form={"csrf": "mauvais-jeton"})
            self.assertEqual(status, 403, f"CSRF faux {path}")
            # AGENT : refusé sur les routes de gestion, jamais 500.
            status, _ = self.request("POST", path, role="agent", form={})
            self.assertNotEqual(status, 500, f"agent {path}")
            if path in self.AGENT_FORBIDDEN_POST:
                self.assertEqual(status, 403, f"agent {path}")
            # EMPEREUR avec jeton : traité (200/303/400 métier), pas 500.
            status, _ = self.request("POST", path, role="empereur",
                                     form={})
            self.assertNotEqual(status, 500, f"empereur {path}")
            self.assertNotEqual(status, 403, f"empereur {path}")
        self.assert_alive()

    def test_chat_stream_post_reel(self):
        # Régression V6 : le flux vivait en GET avec un form inexistant
        # (500) et le POST navigateur tombait en 404.
        status, payload = self.request(
            "POST", "/chat/stream", role="empereur",
            form={"message": "etat du systeme"})
        self.assertEqual(status, 200)
        self.assertIn(b'"done"', payload)
        status, _ = self.request("GET", "/chat/stream", role="empereur")
        self.assertEqual(status, 405)
        status, _ = self.request("POST", "/chat/stream", role=None,
                                 form={"message": "x"})
        self.assertIn(status, (303, 403))


class TestFuzzHttp(ServerBase):
    def test_methodes_exotiques(self):
        for method in (b"PUT", b"DELETE", b"PATCH", b"OPTIONS",
                       b"TRACE", b"CONNECT", b"HEAD", b"BREW"):
            response = self.raw(
                method + b" /dashboard HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                b"Content-Length: 0\r\nConnection: close\r\n\r\n")
            self.assertIn(b"405", response.split(b"\r\n")[0], method)
            self.assertIn(b"X-Content-Type-Options", response, method)
        self.assert_alive()

    def test_host_hostile_et_ipv6(self):
        response = self.raw(
            b"GET /health HTTP/1.1\r\nHost: evil.example.com\r\n"
            b"Connection: close\r\n\r\n")
        self.assertIn(b"403", response.split(b"\r\n")[0])
        response = self.raw(
            b"GET /health HTTP/1.1\r\nHost: [::1]:8787\r\n"
            b"Connection: close\r\n\r\n")
        self.assertIn(b"200", response.split(b"\r\n")[0])
        response = self.raw(
            b"GET /health HTTP/1.1\r\nHost: 0.0.0.0\r\n"
            b"Connection: close\r\n\r\n")
        self.assertIn(b"403", response.split(b"\r\n")[0])
        self.assert_alive()

    def test_content_length_malforme_pas_de_desync(self):
        cookie = (f"imperium_session={self.tokens['empereur']}; "
                  f"imperium_csrf={CSRF}").encode()
        for cl in (b"-5", b"5_0", b"+5", b"abc", b"99999999999"):
            response = self.raw(
                b"POST /logout HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                b"Content-Type: application/x-www-form-urlencoded\r\n"
                b"Cookie: " + cookie + b"\r\n"
                b"Content-Length: " + cl + b"\r\n\r\n"
                b"csrf=" + CSRF.encode() + b"\r\n"
                b"GET /dashboard HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            # Refus CSRF (corps non lu) et pas de seconde réponse servie
            # sur la même connexion désynchronisée.
            self.assertIn(b"403", response.split(b"\r\n")[0], cl)
            self.assertNotIn("Salle de contrôle".encode(), response, cl)
        # Doublons divergents + Transfer-Encoding.
        for extra in (b"Content-Length: 5\r\nContent-Length: 9\r\n",
                      b"Transfer-Encoding: chunked\r\n"):
            response = self.raw(
                b"POST /logout HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                b"Cookie: " + cookie + b"\r\n" + extra + b"\r\n"
                b"0\r\n\r\n")
            self.assertIn(b"403", response.split(b"\r\n")[0], extra)
        self.assert_alive()
        # La session n'a pas été fermée par les tentatives ci-dessus.
        status, _ = self.request("GET", "/dashboard", role="empereur")
        self.assertEqual(status, 200)

    def test_requetes_malformees(self):
        cases = [
            b"GET\r\n\r\n",
            b"\x00\x01\x02\x03\r\n\r\n",
            b"GET / HTTP/9.9\r\nHost: 127.0.0.1\r\n\r\n",
            b"GET /" + b"a" * 70000 + b" HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\nConnection: close\r\n\r\n",
            b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            b"X-Giant: " + b"b" * 70000 + b"\r\nConnection: close\r\n\r\n",
            b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            + b"".join(b"X-H%d: v\r\n" % i for i in range(300))
            + b"Connection: close\r\n\r\n",
            b"POST /login HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            b"Content-Length: 4\r\nConnection: close\r\n\r\n\xff\xfe\x00\x01",
            b"GET /%ff%fe HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            b"Cookie: imperium_session=" + b"x" * 5000 + b"\r\n"
            b"Connection: close\r\n\r\n",
        ]
        for payload in cases:
            response = self.raw(payload)
            # Réponse propre ou fermeture propre, jamais de traceback.
            self.assertNotIn(b"Traceback", response)
        self.assert_alive()

    def test_corps_tronque_et_multipart_casse(self):
        # Corps annoncé plus long que le réel, puis fermeture.
        sock = socket.create_connection(("127.0.0.1", self.port),
                                        timeout=5)
        sock.sendall(
            b"POST /login HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            b"Content-Type: application/x-www-form-urlencoded\r\n"
            b"Content-Length: 5000\r\n\r\ncsrf=x")
        sock.close()
        self.assert_alive()
        # Multipart avec en-tête de partie non-UTF8 : refus propre.
        cookie = (f"imperium_session={self.tokens['empereur']}; "
                  f"imperium_csrf={CSRF}").encode()
        body = (b"--B\r\nContent-Disposition: form-data; "
                b"name=\"\xff\xfe\"\r\n\r\nvaleur\r\n--B--\r\n")
        response = self.raw(
            b"POST /v55/files HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            b"Cookie: " + cookie + b"\r\n"
            b"Content-Type: multipart/form-data; boundary=B\r\n"
            b"Content-Length: " + str(len(body)).encode() + b"\r\n"
            b"Connection: close\r\n\r\n" + body)
        self.assertNotIn(b"500", response.split(b"\r\n")[0])
        self.assert_alive()

    def test_xss_reflete_notice_et_recherche(self):
        payload = "<script>alert(1)</script>"
        status, body = self.request(
            "GET", "/v55?notice=" + urllib.parse.quote(payload),
            role="agent")
        self.assertEqual(status, 200)
        self.assertNotIn(payload.encode(), body)
        status, body = self.request(
            "GET", "/fulltext?q=" + urllib.parse.quote(payload),
            role="agent")
        self.assertEqual(status, 200)
        self.assertNotIn(payload.encode(), body)


if __name__ == "__main__":
    unittest.main()
