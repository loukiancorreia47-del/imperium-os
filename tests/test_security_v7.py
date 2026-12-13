"""Tests de régression sécurité V7 (Gardien des Systèmes, domaine sécurité).

1. Nonce CSP par réponse : plus d'unsafe-inline pour les scripts ni
   les <style>, gestionnaires inline interdits, en-têtes présents sur
   CHAQUE réponse d'une connexion keep-alive (défaut corrigé), JS des
   pages réelles syntaxiquement valide (node --check si disponible).
2. Secrets TOTP scellés au repos (clé machine, par compte) +
   migration douce des valeurs héritées en clair.
3. Bornes anti-DoS V6.5 : porte de concurrence recherche sémantique,
   plafond global de génération de récurrences.
4. Audit intégré : constat CSP à nonce, évaluation au repos TOTP.
"""
import http.client
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import security_audit
from imperium_os.db import Database
from imperium_os.empire65 import (MAX_CONCURRENT_SEMANTIC,
                                  MAX_GENERATED_PER_CALL, V65Service)
from imperium_os.identity import IdentityService
from imperium_os.security import (apply_csp_nonce, content_security_policy,
                                  is_sealed, new_csp_nonce, new_totp_secret,
                                  security_headers, totp_code,
                                  unseal_totp_secret)
from imperium_os.web import serve

PASSWORD = "phrase de passe impériale 7874 !"
_TAG_RE = re.compile(r"<(script|style)\b([^>]*)>", re.IGNORECASE)
_NONCE_RE = re.compile(r"script-src 'nonce-([^']+)' 'strict-dynamic'")


class TestCspNonceUnit(unittest.TestCase):
    def test_politique_avec_nonce(self):
        csp = content_security_policy(False, nonce="abc123")
        self.assertIn("script-src 'nonce-abc123' 'strict-dynamic'", csp)
        self.assertIn("script-src-elem 'nonce-abc123' 'strict-dynamic'",
                      csp)
        self.assertIn("script-src-attr 'none'", csp)
        self.assertIn("style-src-elem 'nonce-abc123'", csp)
        directives = {p.strip().split(" ", 1)[0]: p.strip()
                      for p in csp.split(";") if p.strip()}
        for name in ("script-src", "script-src-elem", "script-src-attr",
                     "style-src", "style-src-elem", "style-src-attr"):
            self.assertNotIn("unsafe-inline", directives[name], name)
        # V7.5 : les vues n'émettent plus d'attribut style="…"
        # (classes CSS utilitaires, test_v75_csp_mural) : le dernier
        # 'unsafe-inline' a disparu de toute la CSP.
        self.assertEqual(directives["style-src-attr"],
                         "style-src-attr 'none'")
        self.assertNotIn("unsafe-inline", csp)

    def test_politique_sans_nonce_reponses_non_html(self):
        csp = content_security_policy(False)
        self.assertIn("script-src 'none'", csp)
        self.assertIn("style-src-elem 'none'", csp)
        self.assertNotIn("unsafe-inline", csp)
        headers = security_headers(True, nonce="xyz")
        self.assertIn("'nonce-xyz'", headers["Content-Security-Policy"])
        self.assertIn("Strict-Transport-Security", headers)

    def test_injection_nonce(self):
        # V8 (D1) : seul le marqueur serveur reçoit le nonce ; les
        # balises nues (contenu injecté) restent bloquées par la CSP.
        html = ('<style nonce="__IMPERIUM_CSP_NONCE__">body{}</style>'
                '<script nonce="__IMPERIUM_CSP_NONCE__">var a=1;</script>'
                '<script nonce="__IMPERIUM_CSP_NONCE__" '
                'type="application/json">{"x":1}</script>'
                "<script>alert(1)</script><style>x{}</style>"
                '<script nonce="deja-la">var b=2;</script>'
                "<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>")
        out = apply_csp_nonce(html, "NONCE")
        self.assertIn('<style nonce="NONCE">', out)
        self.assertIn('<script nonce="NONCE">var a=1;</script>', out)
        self.assertIn('<script nonce="NONCE" type="application/json">',
                      out)
        self.assertIn("<script>alert(1)</script>", out)  # sans nonce
        self.assertIn("<style>x{}</style>", out)
        self.assertIn('<script nonce="deja-la">', out)  # inchangé
        self.assertIn("&lt;script&gt;", out)  # échappé : jamais touché
        self.assertEqual(out.count('nonce="NONCE"'), 3)

    def test_nonces_uniques(self):
        nonces = {new_csp_nonce() for _ in range(200)}
        self.assertEqual(len(nonces), 200)
        for nonce in nonces:
            self.assertRegex(nonce, r"^[A-Za-z0-9_-]+$")

    def test_aucun_gestionnaire_inline_dans_les_vues(self):
        # script-src-attr 'none' : un on*= réintroduit casserait la
        # fonctionnalité en silence. Garde-fou sur toutes les vues.
        src = Path(__file__).parent.parent / "src" / "imperium_os"
        offenders = []
        for path in sorted(src.glob("views*.py")) + [src / "guide.py"]:
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(
                    r"\son(click|change|input|submit|load|keydown|keyup|"
                    r"mouseover|focus|blur)\s*=", text):
                offenders.append(f"{path.name}:{match.group(0).strip()}")
        self.assertEqual(offenders, [])


class TestCspHttpKeepAlive(unittest.TestCase):
    """Serveur réel : une seule connexion, plusieurs pages — chacune
    doit porter sa CSP à nonce assortie à ses balises."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        cls.server = serve("127.0.0.1", 0,
                           str(Path(cls.tmp.name) / "v7.db"))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()
        cls.conn = http.client.HTTPConnection("127.0.0.1", cls.port,
                                              timeout=20)
        cls.cookies = {}
        status, _h, body = cls._request("GET", "/setup")
        assert status == 200, status
        csrf = re.search(r'name="csrf" value="([^"]+)"', body).group(1)
        status, _h, _b = cls._request("POST", "/setup", {
            "csrf": csrf, "username": "empereur",
            "display_name": "Sa Majesté Impériale",
            "password": PASSWORD, "password2": PASSWORD})
        assert status == 303, status

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    @classmethod
    def _request(cls, method, path, data=None):
        headers = {}
        if cls.cookies:
            headers["Cookie"] = "; ".join(
                f"{k}={v}" for k, v in cls.cookies.items())
        body = None
        if data is not None:
            body = urlencode(data)
            headers["Content-Type"] = \
                "application/x-www-form-urlencoded"
        cls.conn.request(method, path, body=body, headers=headers)
        resp = cls.conn.getresponse()
        text = resp.read().decode("utf-8", "replace")
        response_headers = {}
        for name, value in resp.getheaders():
            response_headers.setdefault(name.lower(), value)
            if name.lower() == "set-cookie":
                pair = value.split(";", 1)[0]
                if "=" in pair:
                    key, val = pair.split("=", 1)
                    if val:
                        cls.cookies[key] = val
                    else:
                        cls.cookies.pop(key, None)
        return resp.status, response_headers, text

    def _assert_page_nonce(self, path):
        status, headers, body = self._request("GET", path)
        self.assertEqual(status, 200, path)
        csp = headers.get("content-security-policy", "")
        match = _NONCE_RE.search(csp)
        self.assertIsNotNone(match, f"{path} : CSP sans nonce : {csp}")
        nonce = match.group(1)
        self.assertIn("script-src-attr 'none'", csp)
        directives = {p.strip().split(" ", 1)[0]: p.strip()
                      for p in csp.split(";") if p.strip()}
        for name in ("script-src", "script-src-elem", "script-src-attr"):
            self.assertNotIn("unsafe-inline", directives[name],
                             f"{path} {name}")
        tags = _TAG_RE.findall(body)
        self.assertTrue(tags, f"{path} : aucun script/style trouvé")
        for tag, attrs in tags:
            self.assertIn(f'nonce="{nonce}"', attrs,
                          f"{path} : <{tag}{attrs}> sans le nonce CSP")
        self.assertNotIn(" onclick=", body, path)
        return nonce, body

    def test_pages_reelles_noncees_sur_meme_connexion(self):
        nonces = set()
        bodies = {}
        for path in ("/dashboard", "/v65", "/v65/suggestions",
                     "/v65/presentation", "/3d", "/3d/globe",
                     "/securite", "/dashboard"):
            nonce, body = self._assert_page_nonce(path)
            nonces.add(nonce)
            bodies[path] = body
        # Un nonce différent par réponse, y compris la 2e visite du
        # tableau de bord sur la même connexion keep-alive.
        self.assertEqual(len(nonces), 8)
        self._bodies = bodies

    def test_js_des_pages_syntaxiquement_valide(self):
        node = shutil.which("node") or shutil.which("nodejs")
        if not node:
            self.skipTest("node absent : syntaxe JS non vérifiée ici")
        scripts = []
        for path in ("/dashboard", "/v65/presentation", "/3d/globe"):
            _nonce, body = self._assert_page_nonce(path)
            for match in re.finditer(
                    r"<script\b([^>]*)>(.*?)</script>", body,
                    re.IGNORECASE | re.DOTALL):
                attrs, code = match.groups()
                if "application/json" in attrs or not code.strip():
                    continue
                scripts.append((path, code))
        self.assertGreaterEqual(len(scripts), 5)
        with tempfile.TemporaryDirectory() as tmp:
            for index, (path, code) in enumerate(scripts):
                file = Path(tmp) / f"s{index}.js"
                file.write_text(code, encoding="utf-8")
                result = subprocess.run(
                    [node, "--check", str(file)],
                    capture_output=True, text=True, timeout=30)
                self.assertEqual(
                    result.returncode, 0,
                    f"{path} script n°{index} : {result.stderr[:400]}")


class TotpBase(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True)
        self.addCleanup(self._tmpdir.cleanup)
        self.db = Database(os.path.join(self._tmpdir.name, "t.db"))
        self.identity = IdentityService(self.db)
        self.emperor = self.identity.create_emperor(
            "empereur", "Sa Majesté", PASSWORD)

    def _stored(self, user_id=None):
        row = self.db.query_one(
            "SELECT totp_secret FROM users WHERE id = ?",
            (user_id or self.emperor.id,))
        return row["totp_secret"]


class TestTotpScelle(TotpBase):
    def test_enrolement_scelle_des_lecriture(self):
        info = self.identity.begin_totp_enrollment(self.emperor,
                                                   PASSWORD)
        stored = self._stored()
        self.assertTrue(is_sealed(stored), stored)
        self.assertNotIn(info["secret"], stored)
        self.identity.confirm_totp_enrollment(
            self.emperor, totp_code(info["secret"]), PASSWORD)
        self.assertTrue(is_sealed(self._stored()))
        # Connexion complète avec le code suivant (anti-rejeu).
        result = self.identity.begin_login("empereur", PASSWORD,
                                           ip="10.0.0.1")
        self.assertEqual(result["status"], "totp")
        user, _token = self.identity.complete_totp_login(
            result["challenge"],
            totp_code(info["secret"], time.time() + 30), ip="10.0.0.1")
        self.assertEqual(user.username, "empereur")

    def test_migration_douce_secret_herite_en_clair(self):
        secret = new_totp_secret()
        self.db.execute(
            "UPDATE users SET totp_enabled = 1, totp_secret = ?,"
            " last_totp_counter = -1 WHERE id = ?",
            (secret, self.emperor.id))
        result = self.identity.begin_login("empereur", PASSWORD,
                                           ip="10.0.0.1")
        user, _token = self.identity.complete_totp_login(
            result["challenge"], totp_code(secret), ip="10.0.0.1")
        self.assertEqual(user.username, "empereur")
        stored = self._stored()
        self.assertTrue(is_sealed(stored),
                        "le secret hérité doit être scellé en place")
        self.assertEqual(
            unseal_totp_secret(self.db.path, self.emperor.id, stored),
            secret)

    def test_secret_copie_dun_autre_compte_illisible(self):
        # Séparation de domaine par compte : un secret scellé pour
        # l'Empereur, copié sur un autre compte, ne se déchiffre pas.
        info = self.identity.begin_totp_enrollment(self.emperor,
                                                   PASSWORD)
        agent = self.identity.create_account(
            self.emperor, "agent1", "Agent Un",
            "motdepasse-agent-123", "AGENT")
        self.assertIsNone(unseal_totp_secret(
            self.db.path, agent.id, self._stored()))


class TestBornesV65(TotpBase):
    def test_porte_concurrence_recherche_semantique(self):
        service = V65Service(self.db)
        acquired = [service._semantic_gate.acquire(blocking=False)
                    for _ in range(MAX_CONCURRENT_SEMANTIC)]
        self.assertTrue(all(acquired))
        try:
            result = service.semantic_search(self.emperor, "convoyeur")
        finally:
            for _ in acquired:
                service._semantic_gate.release()
        self.assertEqual(result["mode"], "lexical-repli")
        self.assertIn("en cours", result["reason"])
        # Porte bien relâchée après usage normal.
        self.assertTrue(service._semantic_gate.acquire(blocking=False))
        service._semantic_gate.release()

    def test_plafond_global_generation_recurrences(self):
        service = V65Service(self.db)
        for index in range(20):
            self.db.execute(
                "INSERT INTO v65_recurrence_rules(title, target_kind,"
                " frequency, interval_n, start_date, priority, notes,"
                " enabled, created_at, created_by) VALUES (?, 'tache',"
                " 'quotidienne', 1, '2026-01-01', 'Normale', '', 1,"
                " '2026-01-01T00:00:00+00:00', 'empereur')",
                (f"Règle {index}",))
        result = service.generate_due(
            self.emperor, today=date(2026, 6, 1), horizon_days=366,
            catchup_days=366)
        self.assertEqual(len(result["created"]),
                         MAX_GENERATED_PER_CALL)
        self.assertGreater(result["skipped"], 0)


class TestAuditV7(TotpBase):
    def test_constat_csp_et_evaluation_repos(self):
        self.identity.begin_totp_enrollment(self.emperor, PASSWORD)
        report = security_audit.run_security_audit(
            self.db, bind_host="127.0.0.1", is_tls=False)
        by_id = {c["id"]: c for c in report["checks"]}
        self.assertEqual(by_id["en_tetes"]["statut"], "ok")
        self.assertIn("nonce", by_id["en_tetes"]["detail"])
        at_rest = {item["element"]: item for item in report["at_rest"]}
        self.assertIn("scellés", at_rest["Secrets TOTP"]["etat"])
        self.assertIn("Fichiers gérés (dépôts v55_files)", at_rest)
        limites = " ".join(report["limites"])
        # V7.5 : style-src-attr 'none', plus d'unsafe-inline assumé.
        self.assertIn("style-src-attr 'none'", limites)
        self.assertIn("style-src-attr 'none'",
                      by_id["en_tetes"]["detail"])
        self.assertNotIn("secrets TOTP en clair", limites)


if __name__ == "__main__":
    unittest.main()
