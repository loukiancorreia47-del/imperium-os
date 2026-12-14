"""Tests du guide intégré /aide (guide.py + branchement web.py).

Garde-fous : chaque route citée par le guide doit exister dans le code
de routage (aucune fonctionnalité inventée), la recherche est
insensible aux accents, le contenu est échappé, aucune ressource
externe, et le parcours HTTP réel (serveur éphémère, base temporaire
hors data/) exige l'authentification.
"""
import http.cookiejar
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import guide
from imperium_os.web import serve

SRC = os.path.join(os.path.dirname(__file__), "..", "src", "imperium_os")


def _routing_source():
    text = ""
    for name in ("web.py", "web30.py", "web50.py", "web55.py",
                 "web60.py", "web65.py", "web70.py", "web75.py",
                 "web80.py", "web100.py", "web101.py", "web3d.py", "views30.py"):
        with open(os.path.join(SRC, name), encoding="utf-8") as handle:
            text += handle.read()
    return text


class TestContenuGuide(unittest.TestCase):
    def test_chaque_route_citee_existe_dans_le_routage(self):
        source = _routing_source()
        for topic in guide.TOPICS:
            self.assertIn(f'"{topic["route"]}"', source,
                          f"route inventée ? {topic['id']} -> "
                          f"{topic['route']}")
        for _title, _detail, _expected, route in guide.FIRST_SETUP:
            if route:
                self.assertIn(f'"{route}"', source, route)

    def test_sujets_uniques_et_complets(self):
        ids = [topic["id"] for topic in guide.TOPICS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 25)
        for topic in guide.TOPICS:
            self.assertTrue(topic["title"] and topic["summary"])
            self.assertGreaterEqual(len(topic["steps"]), 2, topic["id"])
            self.assertTrue(topic["route"].startswith("/"))

    def test_recherche_insensible_aux_accents(self):
        self.assertTrue(guide.search("securite"))
        self.assertTrue(guide.search("SÉCURITÉ"))
        self.assertEqual([t["id"] for t in guide.search("securite")],
                         [t["id"] for t in guide.search("sécurité")])

    def test_recherche_mots_cles_et_logique_et(self):
        ids = [t["id"] for t in guide.search("ollama")]
        self.assertIn("chat-7874", ids)
        ids = [t["id"] for t in guide.search("pont signature")]
        self.assertIn("pont-imperial", ids)
        self.assertEqual(guide.search("motinexistantxyz"), [])

    def test_recherche_vide_tout_le_guide(self):
        self.assertEqual(len(guide.search("")), len(guide.TOPICS))
        self.assertEqual(len(guide.search("   ")), len(guide.TOPICS))

    def test_premiere_configuration_complete(self):
        self.assertGreaterEqual(len(guide.FIRST_SETUP), 6)
        for title, detail, expected, _route in guide.FIRST_SETUP:
            self.assertTrue(title and detail and expected)

    def test_rendu_sans_ressource_externe(self):
        page = guide.render_help()
        self.assertNotIn('src="http', page)
        self.assertNotIn("href=\"http", page)
        self.assertNotIn("@import", page)
        self.assertIn("Assistant de première configuration", page)
        self.assertIn("pas enregistrées", page)  # limite honnête

    def test_rendu_echappe_la_requete(self):
        page = guide.render_help('<script>alert(1)</script>')
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_rendu_detail_et_sujet_inconnu(self):
        page = guide.render_help(topic_id="chat-7874")
        self.assertIn("Pas à pas", page)
        self.assertIn("/chat", page)
        page = guide.render_help(topic_id="sujet-inexistant")
        self.assertIn("n'existe pas", page)

    def test_requete_bornee(self):
        page = guide.render_help("x" * 5000)
        self.assertLess(len(page), 200_000)


class TestParcoursWebAide(unittest.TestCase):
    """Parcours réel : serveur sur port éphémère, base temporaire."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.server = serve("127.0.0.1", 0,
                           os.path.join(cls.tmp.name, "test.db"))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()
        cls.cj = http.cookiejar.CookieJar()
        cls.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cls.cj))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def _get(self, path, opener=None):
        with (opener or self.opener).open(
                f"http://127.0.0.1:{self.port}{path}", timeout=15) as resp:
            return resp.status, resp.geturl(), resp.read().decode(
                "utf-8", "replace")

    def _post(self, path, data):
        body = urllib.parse.urlencode(data).encode()
        with self.opener.open(f"http://127.0.0.1:{self.port}{path}",
                              data=body, timeout=15) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")

    @staticmethod
    def _csrf(html):
        return re.search(r'name="csrf" value="([^"]+)"', html).group(1)

    def test_aide_exige_connexion_puis_repond(self):
        # Sans session : redirection vers la connexion (ou fondation).
        anon = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        _status, url, _body = self._get("/aide", opener=anon)
        self.assertTrue(url.endswith(("/login", "/setup")), url)

        # Fondation puis connexion EMPEREUR.
        _s, _u, html = self._get("/setup")
        self._post("/setup", {
            "csrf": self._csrf(html), "username": "empereur",
            "display_name": "Sa Majesté",
            "password": "motdepasse-tres-long-1",
            "password2": "motdepasse-tres-long-1"})

        status, _url, html = self._get("/aide")
        self.assertEqual(status, 200)
        self.assertIn("Guide", html)
        self.assertIn("Assistant de première configuration", html)
        self.assertIn("Parler à 7874", html)

        status, _url, html = self._get("/aide?q=coffre")
        self.assertEqual(status, 200)
        self.assertIn("Coffre-fort", html)

        status, _url, html = self._get("/aide?sujet=pont-imperial")
        self.assertEqual(status, 200)
        self.assertIn("Pont Impérial", html)
        self.assertIn("Pas à pas", html)


if __name__ == "__main__":
    unittest.main()
