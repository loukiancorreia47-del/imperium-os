"""Lisibilité et défauts corrigés du domaine web (web*.py, assistant,
control, modules, guide).

Chaque test de comportement correspond à un défaut réel corrigé sans
changer les routes ni les chaînes d'interface : écritures partielles
avant validation, corps multipart non consommé, sémaphore partagé
entre serveurs, limites SQLite contournées, replis d'erreur qui
plantent ou bouclent. Le reste verrouille la lisibilité : docstring
française simple sur chaque module, classe et fonction publique, et
CSP toujours sans unsafe-inline dans le domaine.
"""
import ast
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imperium_os import (guide, web30, web50, web60, web65, web70, web75,
                         web80)
from imperium_os.control import ControlError, ControlService
from imperium_os.db import Database
from imperium_os.empire60 import V60Error
from imperium_os.empire65 import V65Error
from imperium_os.empire80_admin import V80AdminError
from imperium_os.identity import IdentityService
from imperium_os.modules import EmpireService, ModuleError
from imperium_os.web import _Server

SRC = Path(__file__).resolve().parents[1] / "src" / "imperium_os"
DOMAINE = ("web", "web30", "web50", "web55", "web60", "web65", "web70",
           "web75", "web80", "web3d", "assistant", "control", "modules",
           "guide")
PASSWORD = "mot-de-passe-tres-long-7874"


class FauxUtilisateur:
    """Compte actif qui a toutes les permissions demandées."""

    id = 1
    username = "empereur"
    display_name = "Sa Majesté"
    role = "EMPEREUR"
    is_active = True

    def can(self, permission):
        return True


class FauxHandler:
    """Handler minimal : enregistre pages, redirections et en-têtes."""

    ip = "127.0.0.1"

    def __init__(self, headers=None, body=b""):
        self.headers = headers or {}
        self.rfile = io.BytesIO(body)
        self.close_connection = False
        self.pages = []
        self.redirections = []
        self.entetes = []
        self.reponse = None
        self.ecrit = b""

    def page(self, user, csrf, title, body, status=None, cookies=()):
        self.pages.append((title, body))

    def forbidden(self, user=None):
        self.pages.append(("interdit", ""))

    def not_found(self, user, csrf, cookies=()):
        self.pages.append(("introuvable", ""))

    def redirect(self, location, extra_cookies=()):
        self.redirections.append(location)

    def send_response(self, status):
        self.reponse = status

    def send_header(self, name, value):
        self.entetes.append((name, value))

    def _security_headers(self):
        pass

    def end_headers(self):
        pass

    def _write(self, data):
        self.ecrit += data


class TestLisibilite(unittest.TestCase):
    def test_docstring_module_classe_et_fonction_publique(self):
        for nom in DOMAINE:
            arbre = ast.parse((SRC / f"{nom}.py").read_text(
                encoding="utf-8"))
            self.assertTrue(ast.get_docstring(arbre),
                            f"{nom} : docstring de module absente")
            for noeud in ast.walk(arbre):
                if isinstance(noeud, (ast.FunctionDef, ast.ClassDef)) \
                        and not noeud.name.startswith("_"):
                    self.assertTrue(
                        ast.get_docstring(noeud),
                        f"{nom}.{noeud.name} : docstring absente")

    def test_csp_sans_unsafe_inline_dans_le_domaine(self):
        for nom in DOMAINE:
            texte = (SRC / f"{nom}.py").read_text(encoding="utf-8")
            if nom == "web":
                # Mention dans la docstring qui énonce l'interdiction.
                texte = texte.replace("sans\nunsafe-inline", "")
            self.assertNotIn("unsafe-inline", texte, nom)


class TestServeur(unittest.TestCase):
    def test_semaphore_par_serveur_pas_partage(self):
        # Avant : attribut de classe, deux serveurs se partageaient
        # les 64 emplacements de connexion.
        un = _Server(("127.0.0.1", 0), object)
        deux = _Server(("127.0.0.1", 0), object)
        try:
            self.assertIsNot(un._slots, deux._slots)
        finally:
            un.server_close()
            deux.server_close()


class TestMultipart(unittest.TestCase):
    def test_corps_trop_gros_ferme_la_connexion(self):
        # Corps non consommé + keep-alive = désynchronisation : la
        # connexion doit être fermée après la réponse d'erreur.
        handler = FauxHandler(
            {"Content-Type": "multipart/form-data; boundary=abc",
             "Content-Length": str(11 * 1024 * 1024)})
        self.assertEqual(web30.parse_multipart(handler), ({}, {}))
        self.assertTrue(handler.close_connection)

    def test_boundary_avec_parametres_et_nom_non_utf8(self):
        corps = (b"--abc\r\nContent-Disposition: form-data; "
                 b"name=\"champ\xff\"\r\n\r\nvaleur\r\n--abc--\r\n")
        handler = FauxHandler(
            {"Content-Type":
             "multipart/form-data; boundary=abc; charset=utf-8",
             "Content-Length": str(len(corps))}, corps)
        form, files = web30.parse_multipart(handler)
        self.assertEqual(list(form.values()), ["valeur"])
        self.assertEqual(files, {})


class TestWeb30ValidationAvantEcriture(unittest.TestCase):
    def setUp(self):
        self.ecritures = []
        self.rendus = []
        self.ancien_render = web30._render
        web30._render = lambda *a, **k: self.rendus.append((a, k))
        self.addCleanup(setattr, web30, "_render", self.ancien_render)
        self.handler = FauxHandler()
        self.user = FauxUtilisateur()

    def test_modeles_invalides_rien_n_est_enregistre(self):
        app = SimpleNamespace(v3=SimpleNamespace(
            set_setting=lambda u, k, v: self.ecritures.append((k, v))))
        form = {"ollama_model_fast": "qwen2.5:7b",
                "ollama_model_write": "nom invalide !"}
        traite = web30.handle_post(app, self.handler, self.user, "csrf",
                                   "/settings/models", form)
        self.assertTrue(traite)
        self.assertEqual(self.ecritures, [])

    def test_solde_illisible_compte_non_cree(self):
        app = SimpleNamespace(v3=SimpleNamespace(
            economy_account=lambda *a: self.ecritures.append(a) or 1))
        traite = web30.handle_post(
            app, self.handler, self.user, "csrf", "/economy/account",
            {"name": "Budget", "balance": "abc"})
        self.assertTrue(traite)
        self.assertEqual(self.ecritures, [])


class TestWeb50Gardes(unittest.TestCase):
    def test_compte_absent_refus_propre(self):
        handler = FauxHandler()
        app = SimpleNamespace(v5=SimpleNamespace())
        self.assertTrue(web50.handle_get(
            app, handler, None, "csrf", "/goals", None, ()))
        self.assertEqual(handler.pages[0][0], "interdit")
        self.assertTrue(web50.handle_post(
            app, handler, None, "csrf", "/goals", None))
        self.assertFalse(web50.handle_get(
            app, handler, None, "csrf", "/inconnue", None, ()))


class TestNoticeErreur(unittest.TestCase):
    def test_none_ne_s_affiche_pas(self):
        for module in (web60, web65, web70, web75, web80):
            self.assertEqual(
                module._notice_error({"notice": None, "erreur": None}),
                ("", ""), module.__name__)


class TestEntiersBornes(unittest.TestCase):
    def test_web60_entier_geant_refuse(self):
        with self.assertRaises(V60Error):
            web60._int({"n": "9" * 100}, "n")

    def test_web80_entier_geant_defaut(self):
        self.assertEqual(web80._int({"n": "9" * 100}, "n", 7), 7)


class TestWeb80(unittest.TestCase):
    def test_handle_autre_methode_non_traitee(self):
        # Avant : tout ce qui n'était pas GET devenait un POST.
        handler = FauxHandler()
        app = SimpleNamespace()
        self.assertFalse(web80.handle(
            app, handler, FauxUtilisateur(), "csrf", "DELETE",
            "/v80/delegations", {}))
        self.assertFalse(web80.handle(
            app, handler, FauxUtilisateur(), "csrf", "get",
            "/route-inconnue", {}))

    def test_telechargement_nom_assaini(self):
        handler = FauxHandler()
        web80._download(handler, b"x", "text/plain",
                        'a"\r\nInjecte: 1.txt')
        disposition = dict(handler.entetes)["Content-Disposition"]
        self.assertNotIn("\r", disposition)
        self.assertNotIn("\n", disposition)
        self.assertEqual(disposition.count('"'), 2)

    def test_erreur_sur_le_hub_sans_boucle_de_redirection(self):
        def stats():
            raise V80AdminError("panne <script>alert(1)</script>")

        app = SimpleNamespace(
            v80_admin=SimpleNamespace(),
            identity=SimpleNamespace(stats=stats))
        handler = FauxHandler()
        traite = web80.handle_get(app, handler, FauxUtilisateur(),
                                  "csrf", "/v80", {}, ())
        self.assertTrue(traite)
        self.assertEqual(handler.redirections, [])
        self.assertIn("&lt;script&gt;", handler.pages[0][1])


class TestWeb65Repli(unittest.TestCase):
    def test_hub_en_echec_alerte_echappee_pas_500(self):
        def leve(user):
            raise V65Error("cause <b>unique</b>")

        service = SimpleNamespace(suggestions=leve, hub_summary=leve)
        app = SimpleNamespace(v65=service)
        handler = FauxHandler()
        traite = web65.handle_get(app, handler, FauxUtilisateur(),
                                  "csrf", "/v65/suggestions", {}, ())
        self.assertTrue(traite)
        self.assertIn("&lt;b&gt;", handler.pages[0][1])


class BaseMemoire(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.empire = EmpireService(self.db)
        self.control = ControlService(self.db, self.empire)
        self.emperor = IdentityService(self.db).create_emperor(
            "empereur", "Sa Majesté", PASSWORD)


class TestControl(BaseMemoire):
    def test_notifications_limite_bornee(self):
        for index in range(3):
            self.control.notify(f"Info {index}",
                                user_ids=[self.emperor.id])
        # LIMIT -1 vaudrait « tout » en SQLite : borné à 1 minimum.
        self.assertEqual(
            len(self.control.notifications(self.emperor, limit=-1)), 1)
        self.assertEqual(
            len(self.control.notifications(self.emperor, limit="abc")), 3)

    def test_clean_type_inattendu_converti(self):
        self.assertEqual(self.control.create_poll(
            self.emperor, 12345, "", ["Oui", "Non"])["poll"]["question"],
            "12345")

    def test_options_chaine_refusees(self):
        with self.assertRaises(ControlError):
            self.control.create_poll(self.emperor, "Question ?", "",
                                     "ab")

    def test_coffre_suppression_introuvable(self):
        self.control.vault_setup(self.emperor, "coffre-mot-de-passe")
        token = self.control.vault_unlock(self.emperor,
                                          "coffre-mot-de-passe")
        with self.assertRaises(ControlError):
            self.control.vault_delete(self.emperor, token, 999)


class TestModules(BaseMemoire):
    def test_recherche_type_inattendu(self):
        vide = {"decisions": [], "documents": [], "personnel": [],
                "departments": []}
        self.assertEqual(self.empire.search(self.emperor, 123), vide)
        self.assertEqual(
            self.empire.list_documents(self.emperor, query=123), [])

    def test_departement_non_entier_refuse(self):
        for valeur in (True, 1.9, "9" * 100):
            with self.assertRaises(ModuleError, msg=repr(valeur)):
                self.empire.create_person(
                    self.emperor, "Nom", "Fonction", valeur,
                    "Agent impérial", "Actif", "")


class TestGuide(unittest.TestCase):
    def test_get_topic_et_echappement(self):
        self.assertIsNone(guide.get_topic("sujet-inexistant"))
        self.assertEqual(guide.esc('<a href="x">'),
                         "&lt;a href=&quot;x&quot;&gt;")


if __name__ == "__main__":
    unittest.main()
