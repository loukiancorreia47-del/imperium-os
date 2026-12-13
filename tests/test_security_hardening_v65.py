"""Durcissement V6.5 : politique mots de passe, en-têtes, audit intégré,
détection d'anomalies, verrouillages persistés, scellement au repos,
sauvegarde chiffrée par défaut. Bases temporaires hors data/."""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from imperium_os import security_audit as sa
from imperium_os import views30
from imperium_os.control import ControlError, ControlService
from imperium_os.db import Database, iso, utcnow
from imperium_os.empire30 import V3Service
from imperium_os.empire50 import V5Service
from imperium_os.identity import IdentityError, IdentityService
from imperium_os.modules import EmpireService
from imperium_os.security import (is_sealed, security_headers,
                                  validate_password_strength, vault_setup)
from imperium_os.views_security import (encrypted_backup_card,
                                        security_audit_page)

EMP_PASSWORD = "motdepasse-tres-long-1"


class HardeningBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "t.db")
        self.db = Database(self.db_path)
        self.identity = IdentityService(self.db)
        self.emperor = self.identity.create_emperor(
            "empereur", "Sa Majesté", EMP_PASSWORD)
        self.empire = EmpireService(self.db)
        self.control = ControlService(self.db, self.empire)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestPasswordPolicy(unittest.TestCase):
    def test_refus_triviaux(self):
        for weak in ("court", "Mot-de-Passe-123", "password123456",
                     "azertyuiop123!", "Abcdef123456!", "aaaaaaaaaaaaaa",
                     "soleil-soleil-1", "imperium-7874", "123456789012",
                     "motdepasse1234"):
            with self.assertRaises(ValueError, msg=weak):
                validate_password_strength(weak)

    def test_identifiant_interdit(self):
        for weak in ("empereur-7874!", "Empereur12345"):
            with self.assertRaises(ValueError, msg=weak):
                validate_password_strength(weak, "empereur")

    def test_acceptes(self):
        for strong in ("motdepasse-tres-long-1", "mot-de-passe-tres-solide",
                       "phrase de passe impériale 7874 !",
                       "Tr0ub4dor&3-correct", "motdepasse-agent-123"):
            validate_password_strength(strong, "empereur")  # ne lève pas

    def test_coffre_meme_politique(self):
        with self.assertRaises(ValueError):
            vault_setup("Mot-de-Passe-123")
        meta = vault_setup("phrase de passe du coffre 7874")
        self.assertEqual(meta["iterations"], 600_000)


class TestPasswordPolicyApplied(HardeningBase):
    def test_creation_changement_reinitialisation(self):
        with self.assertRaises(IdentityError):
            self.identity.create_account(
                self.emperor, "agent1", "Agent", "Mot-de-Passe-123",
                "AGENT")
        agent = self.identity.create_account(
            self.emperor, "agent1", "Agent", "motdepasse-agent-123",
            "AGENT")
        with self.assertRaises(IdentityError):
            self.identity.change_password(
                agent, "motdepasse-agent-123", "azertyuiop123!")
        with self.assertRaises(IdentityError):
            self.identity.reset_password(
                self.emperor, agent.id, "agent1-temporaire!")
        updated = self.identity.change_password(
            agent, "motdepasse-agent-123",
            "nouvelle phrase de passe 7874")
        self.assertEqual(updated.username, "agent1")


class TestHeaders(unittest.TestCase):
    def test_http_local_sans_hsts(self):
        headers = security_headers(is_tls=False)
        self.assertNotIn("Strict-Transport-Security", headers)
        self.assertNotIn("upgrade-insecure-requests",
                         headers["Content-Security-Policy"])
        self.assertEqual(headers["Cross-Origin-Embedder-Policy"],
                         "require-corp")
        self.assertIn("microphone=(self)", headers["Permissions-Policy"])
        self.assertIn("camera=()", headers["Permissions-Policy"])

    def test_https_hsts_et_upgrade(self):
        headers = security_headers(is_tls=True)
        self.assertIn("max-age=31536000",
                      headers["Strict-Transport-Security"])
        self.assertIn("upgrade-insecure-requests",
                      headers["Content-Security-Policy"])


class TestSecurityAudit(HardeningBase):
    def test_audit_reel_et_score(self):
        report = sa.run_security_audit(
            self.db, bind_host="127.0.0.1", is_tls=False)
        self.assertGreaterEqual(len(report["checks"]), 18)
        ids = {c["id"] for c in report["checks"]}
        for expected in ("en_tetes", "politique_mots_de_passe",
                         "2fa_privilegies", "sessions", "verrouillages",
                         "sauvegardes", "exposition_reseau", "https",
                         "cles_api", "coffre", "pont_signe",
                         "permissions_roles", "chiffrement_repos"):
            self.assertIn(expected, ids)
        for check in report["checks"]:
            self.assertTrue(check["detail"], check["id"])
            self.assertTrue(check["remede"], check["id"])
        # Base fraîche sans 2FA ni sauvegarde : pas de faux vert.
        by_id = {c["id"]: c for c in report["checks"]}
        self.assertEqual(by_id["2fa_privilegies"]["statut"], "alerte")
        self.assertEqual(by_id["sauvegardes"]["statut"], "alerte")
        self.assertLess(report["score"], 90)
        self.assertEqual(report["counts"]["non_verifie"], 0)
        html = security_audit_page(self.emperor, "csrf", report)
        self.assertIn("Score de sécurité", html)
        self.assertIn("Mot de passe perdu = sauvegarde perdue", html)

    def test_non_verifie_jamais_vert(self):
        report = sa.run_security_audit(self.db)  # contexte inconnu
        by_id = {c["id"]: c for c in report["checks"]}
        self.assertEqual(by_id["exposition_reseau"]["statut"],
                         "non_verifie")
        self.assertEqual(by_id["https"]["statut"], "non_verifie")
        self.assertGreaterEqual(report["counts"]["non_verifie"], 2)

    def test_lan_http_clair_critique(self):
        report = sa.run_security_audit(
            self.db, bind_host="192.168.1.20", is_tls=False)
        by_id = {c["id"]: c for c in report["checks"]}
        self.assertEqual(by_id["exposition_reseau"]["gravite"],
                         "critique")
        self.assertIn("Critique", report["grade"])


class TestAnomalyDetection(HardeningBase):
    def test_rafale_echecs_notification_anti_doublon(self):
        now = utcnow()
        for _ in range(12):
            self.db.execute(
                "INSERT INTO login_attempts(username, ip, success,"
                " created_at) VALUES ('empereur', '10.0.0.9', 0, ?)",
                (iso(now),))
        created = sa.detect_anomalies(self.db, now=now)
        self.assertIn("rafale_echecs_connexion", created)
        # Anti-doublon : second passage, aucun nouvel incident.
        self.assertEqual(sa.detect_anomalies(self.db, now=now), [])
        notifs = self.db.query(
            "SELECT * FROM notifications WHERE user_id = ?"
            " AND kind = 'securite'", (self.emperor.id,))
        self.assertEqual(len(notifs), 1)
        self.assertIn("rafale_echecs_connexion", notifs[0]["title"])

    def test_ip_nouvelle_privilegie(self):
        now = utcnow()
        self.db.execute(
            "INSERT INTO audit_log(created_at, actor_id, actor_username,"
            " event, details, ip) VALUES (?, ?, 'empereur',"
            " 'connexion.reussie', '', '192.168.1.10')",
            (iso(now - timedelta(days=3)), self.emperor.id))
        self.db.execute(
            "INSERT INTO audit_log(created_at, actor_id, actor_username,"
            " event, details, ip) VALUES (?, ?, 'empereur',"
            " 'connexion.reussie', '', '203.0.113.7')",
            (iso(now - timedelta(hours=1)), self.emperor.id))
        created = sa.detect_anomalies(self.db, now=now)
        self.assertIn("ip_nouvelle_privilegie", created)

    def test_action_hors_horaires_si_habitude_etablie(self):
        now = utcnow()
        old = (now - timedelta(days=3)).replace(hour=10, minute=0)
        for i in range(10):
            self.db.execute(
                "INSERT INTO audit_log(created_at, actor_id,"
                " actor_username, event, details, ip) VALUES (?, ?,"
                " 'empereur', 'coffre.deverrouille', '', '127.0.0.1')",
                (iso(old + timedelta(minutes=i)), self.emperor.id))
        night = now.replace(hour=2, minute=0)
        if night > now:
            night -= timedelta(days=1)
        self.db.execute(
            "INSERT INTO audit_log(created_at, actor_id, actor_username,"
            " event, details, ip) VALUES (?, ?, 'empereur',"
            " 'api.cle_creee', '', '127.0.0.1')",
            (iso(night), self.emperor.id))
        created = sa.detect_anomalies(self.db, now=now)
        self.assertIn("action_sensible_hors_horaires", created)

    def test_journal_sans_secrets(self):
        sa.record_security_event(
            self.db, "test_sanitaire", "basse", "empereur", "127.0.0.1",
            {"password": "ne-doit-pas-apparaitre", "compte": "empereur"},
            dedupe_key="test-sanitaire-1", notify_emperor=False)
        events = sa.recent_security_events(self.db)
        self.assertNotIn("ne-doit-pas-apparaitre", events[0]["details"])


class TestLockouts(HardeningBase):
    def test_coffre_verrouillage_persiste(self):
        self.control.vault_setup(
            self.emperor, "phrase de passe du coffre 7874")
        for _ in range(5):
            with self.assertRaises(ControlError):
                self.control.vault_unlock(
                    self.emperor, "mauvaise phrase de passe 000")
        # « Redémarrage » : nouveau service, mémoire vierge — le
        # journal d'audit maintient le verrouillage.
        restarted = ControlService(self.db, self.empire)
        with self.assertRaises(ControlError) as ctx:
            restarted.vault_unlock(
                self.emperor, "phrase de passe du coffre 7874")
        self.assertIn("verrouillé", str(ctx.exception))

    def test_api_verrouillage_ip(self):
        created = self.control.create_api_key(
            self.emperor, "cle-test-v65", ["read"])
        for _ in range(30):
            with self.assertRaises(ControlError):
                self.control.authenticate_api_key(
                    "imp_cle-forgee", "read", ip="10.0.0.77")
        # Même la clé valide est refusée depuis l'IP verrouillée…
        with self.assertRaises(ControlError) as ctx:
            self.control.authenticate_api_key(
                created["key"], "read", ip="10.0.0.77")
        self.assertIn("verrouillée", str(ctx.exception))
        # …mais fonctionne depuis une autre adresse.
        ok = self.control.authenticate_api_key(
            created["key"], "read", ip="127.0.0.1")
        self.assertEqual(ok["name"], "cle-test-v65")
        # Les échecs sont journalisés sans la clé présentée.
        rows = self.db.query(
            "SELECT details FROM audit_log WHERE event = 'api.echec'")
        self.assertTrue(rows)
        self.assertNotIn("imp_cle-forgee", rows[0]["details"])


class TestAtRestSealing(HardeningBase):
    def test_cle_pont_scellee_et_migration(self):
        v3 = V3Service(self.db, self.empire, self.control, None)
        key = v3.bridge_key(self.emperor)
        stored = v3.setting("bridge_key")
        self.assertTrue(is_sealed(stored))
        self.assertNotIn(key, stored)
        self.assertEqual(v3.bridge_key(self.emperor), key)
        # Migration : valeur héritée en clair scellée à la lecture.
        v3.set_setting(self.emperor, "bridge_key", "cle-heritee-en-clair")
        self.assertEqual(v3.bridge_key(self.emperor),
                         "cle-heritee-en-clair")
        self.assertTrue(is_sealed(v3.setting("bridge_key")))
        # Clé machine séparée, 0600 sous POSIX, absente de la base.
        key_file = os.path.join(self.tmp, ".imperium-machine-key")
        self.assertTrue(os.path.isfile(key_file))
        if os.name == "posix":
            self.assertEqual(os.stat(key_file).st_mode & 0o777, 0o600)

    def test_webhook_secret_scelle(self):
        v5 = V5Service(self.db)
        wid, secret = v5.create_webhook(
            self.emperor, "hook-v65", "http://127.0.0.1:9/hook")
        row = self.db.query_one(
            "SELECT secret FROM webhooks WHERE id = ?", (wid,))
        self.assertTrue(is_sealed(row["secret"]))
        self.assertNotIn(secret, row["secret"])
        # L'envoi déchiffre (échec réseau local honnête, pas de crash).
        status = v5.send_webhook_test(self.emperor, wid)
        self.assertTrue(status)

    def test_evaluation_honnete(self):
        evaluation = {i["element"]: i
                      for i in sa.at_rest_evaluation(self.db)}
        self.assertEqual(
            evaluation["Documents du coffre-fort"]["etat"], "chiffré")
        self.assertIn("EN CLAIR",
                      evaluation["Notes, boîte de réception, documents,"
                                 " chat"]["etat"])
        # V7 : secrets TOTP scellés (ici aucun enrôlé dans ce test).
        self.assertNotIn("EN CLAIR",
                         evaluation["Secrets TOTP"]["etat"])
        self.assertIn("EN CLAIR",
                      evaluation["Fichiers gérés (dépôts v55_files)"]
                      ["etat"])


class TestEncryptedBackupDefault(HardeningBase):
    def test_carte_et_page_diagnostic(self):
        card = encrypted_backup_card("csrf-test")
        self.assertIn("/system30/encrypted-backup", card)
        self.assertIn("Mot de passe perdu = sauvegarde perdue", card)
        self.assertIn('name="csrf" value="csrf-test"', card)
        html = views30.system30_page(
            self.emperor, "csrf-test",
            {"diagnostics": [], "backups": [], "nova": {}, "pc": {},
             "updates": {}, "signing": {}})
        # Chiffrée proposée avant la copie locale en clair.
        self.assertLess(html.index("Sauvegarde chiffrée"),
                        html.index("Sauvegarde locale immédiate"))
        self.assertIn("en clair", html)


if __name__ == "__main__":
    unittest.main()
