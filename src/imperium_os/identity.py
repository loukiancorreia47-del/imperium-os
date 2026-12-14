"""IMPERIAL IDENTITY — moteur d'identité, rôles, permissions et sessions.

Trois rôles (EMPEREUR, ADMINISTRATEUR, AGENT) et une table de
permissions par rôle, toujours vérifiée côté serveur. Le service
gère les comptes, la connexion (avec verrouillage anti-force-brute
et double authentification TOTP optionnelle), les sessions
(jetons hachés en base, 12 h) et l'audit de chaque événement.

Les permissions des versions récentes vivent dans leurs modules
(empire75, empire80_*) et sont fusionnées ici : ce fichier reste
le point unique où ``User.can`` répond.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from .db import Database, iso, utcnow
from .empire75 import PERMISSIONS_V75
from .empire80_admin import PERMISSIONS_V80_ADMIN
from .empire80_core import PERMISSIONS_V80
from .empire100 import PERMISSIONS_V100
from .empire101 import PERMISSIONS_V101
from .hardening60 import ConcurrencyGate, Hardening60Error
from .security_audit import maybe_detect_anomalies
from .security import (hash_password, hash_recovery_code, hash_token,
                       is_sealed, new_recovery_codes, new_token,
                       new_totp_secret, seal_totp_secret, totp_counter_for,
                       totp_uri, unseal_totp_secret, validate_username,
                       verify_password)

ROLES = ("EMPEREUR", "ADMINISTRATEUR", "AGENT")

# Permissions minimales par rôle, toujours vérifiées côté serveur.
_READ_MODULES = {"departments.view", "decisions.view", "archives.view",
                 "personnel.view", "search.view", "account.view", "chat.view",
                 "control.view", "chronology.view", "polls.view",
                 "polls.vote", "notifications.view", "official.view",
                 "memory.view", "journal.view", "guardians.view",
                 "council.view", "tasks.view", "notes.view", "inbox.view",
                 "territories.view", "economy.view", "units.view",
                 "constitution.view", "simulation.view", "weather.view",
                 "throne.view", "atelier.view", "nova.view",
                 "goals.view", "maintenance.view", "calendar.view",
                 "stats.view", "focus.view", "wall.view", "v5.view",
                 "v55.view", "messages.use", "files.use", "richdocs.use",
                 "dashboard.customize", "theme.customize", "rules.use",
                 "reports.view", "transfer.use", "activity.view",
                 "help.view", "guardians.queue.view", "v60.view",
                 "favorites.use", "comments.use", "savedviews.use",
                 "events.stream", "v65.view", "suggestions.view",
                 "semantic.view", "recurrence.use", "reminders.use",
                 "presentation.view", "v70.view", "scheduler.view",
                 "rules.advanced.use", "reports.scheduled.use",
                 "automation.center.view", "history.view", "quotas.view",
                 "search.faceted.view", "rules.advanced.manage",
                 "reports.scheduled.manage", "history.export"}
PERMISSIONS: dict[str, frozenset[str]] = {
    "EMPEREUR": frozenset(_READ_MODULES | {
        "dashboard.view", "users.view", "users.create", "users.revoke",
        "users.reset", "audit.view", "system.view", "backup.export",
        "departments.manage", "decisions.manage", "archives.manage",
        "archives.confidential", "personnel.manage", "settings.manage",
        "chronology.manage", "nominations.manage", "official.manage",
        "polls.manage", "vault.manage", "api.manage", "overdrive.view",
        "overdrive.manage", "bridge.manage", "guardians.manage",
        "council.manage", "actions.manage", "tasks.manage", "notes.manage",
        "inbox.manage", "import.manage", "trash.manage",
        "territories.manage", "economy.manage", "units.manage",
        "intel.view", "intel.manage", "constitution.manage",
        "simulation.manage", "weather.manage", "system30.manage",
        "security30.manage", "remote.manage", "goals.manage",
        "maintenance.manage", "calendar.manage", "automations.manage",
        "quality.manage", "webhooks.manage", "export.manage",
        "journal.manage", "remote.view", "guardians.queue.manage",
        "recurrence.manage", "scheduler.manage", "quotas.manage",
        "coldarchive.manage",
    }),
    "ADMINISTRATEUR": frozenset(_READ_MODULES | {
        "dashboard.view", "users.view", "audit.view", "system.view",
        "decisions.manage", "archives.manage", "archives.confidential",
        "personnel.manage", "tasks.manage", "notes.manage", "inbox.manage",
        "guardians.manage", "council.manage", "intel.view",
        "goals.manage", "maintenance.manage", "calendar.manage",
        "journal.manage", "remote.view", "guardians.queue.manage",
        "recurrence.manage", "scheduler.manage", "quotas.manage",
    }),
    "AGENT": frozenset(_READ_MODULES | {"dashboard.view"}),
}

# V7.5 (domaine B) : fusion de empire75.PERMISSIONS_V75, source unique
# de vérité pour les permissions /v75/*. Répartition : permissions
# d'usage (v75.view, notifications.center.use, docversions.*,
# templates.use, signatures.view/sign, delegations.view,
# changelog.view, usage.view) pour les trois rôles ; gestion
# (templates.manage, signatures.create/manage,
# changelog.global.view, usage.global.view, delegations.create)
# pour EMPEREUR + ADMINISTRATEUR ; delegations.manage pour
# l'EMPEREUR seul. La délégation temporaire effective reste
# vérifiée en base par empire75.can_effective (web75.can75) : elle
# n'élargit pas cette table statique.
PERMISSIONS = {
    role: frozenset(permissions | PERMISSIONS_V75.get(role, frozenset()))
    for role, permissions in PERMISSIONS.items()
}

# V8.0 : fusion PERMISSIONS_V80 (cœur : v80.view, archive froide
# chiffrée EMPEREUR seul, délégations80, journal instrumenté, mural
# persisté, recherche profonde) + PERMISSIONS_V80_ADMIN (centre
# d'administration, rétention/purge, maintenance, confidentialité,
# onboarding, mentions). Répartition dans les modules domaines ;
# les permissions sensibles V8 sont dans empire75.NEVER_DELEGABLE
# (purge, export d'autrui, maintenance, archive froide chiffrée).
PERMISSIONS = {
    role: frozenset(permissions
                    | PERMISSIONS_V80.get(role, frozenset())
                    | PERMISSIONS_V80_ADMIN.get(role, frozenset())
                    | {"v80.view"})
    for role, permissions in PERMISSIONS.items()
}

# V10.0 (version finale) : fusion PERMISSIONS_V100 (centre final en
# lecture pour les trois rôles, audit historisable EMPEREUR +
# ADMINISTRATEUR, sceau et manifeste EMPEREUR seul). Les actes de
# souveraineté sont en outre revérifiés par rôle dans empire100 :
# aucune délégation temporaire ne peut les ouvrir.
PERMISSIONS = {
    role: frozenset(permissions | PERMISSIONS_V100.get(role, frozenset()))
    for role, permissions in PERMISSIONS.items()
}

# V10 Édition souveraine : modules de vie courante et outils pour les
# trois rôles, données bornées au compte dans empire101 (owner_id).
PERMISSIONS = {
    role: frozenset(permissions | PERMISSIONS_V101.get(role, frozenset()))
    for role, permissions in PERMISSIONS.items()
}

SESSION_LIFETIME = timedelta(hours=12)
# Hash factice au format valide, pour égaliser les temps de réponse.
_DUMMY_HASH = ("pbkdf2_sha256$600000$AAAAAAAAAAAAAAAAAAAAAA==$"
               "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
MAX_TOTP_ATTEMPTS = 5
MAX_FAILURES = 5
MAX_FAILURES_PER_IP = 30  # V6 : anti password-spraying multi-comptes
FAILURE_WINDOW = timedelta(minutes=15)


class IdentityError(Exception):
    """Erreur métier affichable sans fuite d'information sensible."""


@dataclass(frozen=True)
class User:
    """Compte utilisateur tel que lu en base (objet immuable).

    Ne contient jamais le mot de passe ni son empreinte : c'est
    l'objet qui circule dans le reste du code pour décider des
    droits (voir ``can``).
    """
    id: int
    username: str
    display_name: str
    role: str
    is_active: bool
    created_at: str
    last_login_at: str | None
    must_change_password: bool = False
    totp_enabled: bool = False
    intro_enabled: bool = True
    theme: str = "noir-or"
    briefing_enabled: bool = True
    crest_initials: str = ""
    crest_emblem: str = "couronne"
    crest_color: str = "#d4af37"
    previous_login_at: str | None = None

    def can(self, permission: str) -> bool:
        """Vrai si le compte est actif et si son rôle a la permission.

        Entrée : nom de permission (ex. ``users.create``).
        C'est le contrôle de base ; les délégations temporaires sont
        vérifiées ailleurs, en base, sans élargir cette table.
        """
        return self.is_active and permission in PERMISSIONS.get(self.role, frozenset())


def _to_user(row) -> User:
    return User(
        id=row["id"], username=row["username"], display_name=row["display_name"],
        role=row["role"], is_active=bool(row["is_active"]),
        created_at=row["created_at"], last_login_at=row["last_login_at"],
        must_change_password=bool(row["must_change_password"]),
        totp_enabled=bool(row["totp_enabled"]),
        intro_enabled=bool(row["intro_enabled"])
        if "intro_enabled" in row.keys() else True,
        theme=row["theme"] if "theme" in row.keys() else "noir-or",
        briefing_enabled=bool(row["briefing_enabled"])
        if "briefing_enabled" in row.keys() else True,
        crest_initials=row["crest_initials"]
        if "crest_initials" in row.keys() else "",
        crest_emblem=row["crest_emblem"]
        if "crest_emblem" in row.keys() else "couronne",
        crest_color=row["crest_color"]
        if "crest_color" in row.keys() else "#d4af37",
        previous_login_at=row["previous_login_at"]
        if "previous_login_at" in row.keys() else None,
    )


class IdentityService:
    """Comptes, sessions, double authentification et permissions.

    Entrée : une ``Database`` déjà initialisée. Toutes les erreurs
    métier sont des ``IdentityError`` au message affichable, sans
    fuite d'information (connexion : message générique volontaire).
    """
    def __init__(self, db: Database):
        self.db = db
        # V6 : borne les vérifications PBKDF2 simultanées (flood CPU et
        # devinettes parallèles contournant la fenêtre d'échecs).
        self._login_gate = ConcurrencyGate(per_key=2, total=8)

    # -- état / initialisation -------------------------------------------------
    def is_initialized(self) -> bool:
        """Vrai si au moins un compte existe (première installation faite)."""
        row = self.db.query_one("SELECT COUNT(*) AS n FROM users")
        return bool(row and row["n"] > 0)

    def create_emperor(self, username: str, display_name: str, password: str,
                       ip: str = "") -> User:
        """Crée le compte EMPEREUR, uniquement lors de la première initialisation."""
        if self.is_initialized():
            raise IdentityError("L'Empire est déjà initialisé.")
        try:
            user = self._create_user(username, display_name, password, "EMPEREUR", None)
        except Exception as exc:
            # Index unique partiel : une requête concurrente a gagné la course.
            if self.is_initialized():
                raise IdentityError("L'Empire est déjà initialisé.") from exc
            raise
        self.db.audit("empereur.cree", user.id, user.username,
                      "Initialisation d'IMPERIUM OS : compte EMPEREUR créé.", ip)
        return user

    # -- comptes ---------------------------------------------------------------
    def _create_user(self, username, display_name, password, role, created_by) -> User:
        username = validate_username(username)
        display_name = str(display_name or "").strip()[:80] or username
        if role not in ROLES:
            raise IdentityError("Rôle inconnu.")
        try:
            password_hash = hash_password(password, username)
        except ValueError as exc:
            raise IdentityError(str(exc)) from exc
        try:
            user_id = self.db.execute(
                "INSERT INTO users(username, display_name, password_hash, role,"
                " is_active, created_at, created_by) VALUES (?, ?, ?, ?, 1, ?, ?)",
                (username, display_name, password_hash, role, iso(utcnow()), created_by),
            )
        except Exception as exc:  # contrainte UNIQUE
            raise IdentityError("Cet identifiant est déjà utilisé.") from exc
        return self.get_user(user_id)

    def create_account(self, actor: User, username: str, display_name: str,
                       password: str, role: str, ip: str = "") -> User:
        """Crée un compte (ADMINISTRATEUR ou AGENT) pour un acteur autorisé.

        Exige la permission ``users.create`` ; un second EMPEREUR est
        toujours refusé. Effet : compte créé + entrée d'audit.
        """
        if not actor.can("users.create"):
            raise IdentityError("Vous n'avez pas la permission de créer des comptes.")
        if role == "EMPEREUR":
            raise IdentityError("Il ne peut exister qu'un seul compte EMPEREUR.")
        user = self._create_user(username, display_name, password, role, actor.id)
        self.db.audit("compte.cree", actor.id, actor.username,
                      f"Compte {user.username} créé avec le rôle {user.role}.", ip)
        return user

    def get_user(self, user_id: int) -> User | None:
        """Retourne le compte d'id donné, ou ``None`` s'il n'existe pas."""
        row = self.db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))
        return _to_user(row) if row else None

    def list_users(self) -> list[User]:
        """Tous les comptes, EMPEREUR d'abord puis par identifiant."""
        return [_to_user(r) for r in self.db.query(
            "SELECT * FROM users ORDER BY CASE role WHEN 'EMPEREUR' THEN 0"
            " WHEN 'ADMINISTRATEUR' THEN 1 ELSE 2 END, username")]

    def set_active(self, actor: User, user_id: int, active: bool, ip: str = "") -> User:
        """Active ou révoque un compte (permission ``users.revoke``).

        Révoquer ferme aussi les sessions et défis de connexion du
        compte. Ni soi-même ni l'EMPEREUR ne peuvent être révoqués.
        """
        if not actor.can("users.revoke"):
            raise IdentityError("Vous n'avez pas la permission de révoquer des comptes.")
        target = self.get_user(user_id)
        if target is None:
            raise IdentityError("Compte introuvable.")
        if target.id == actor.id:
            raise IdentityError("Vous ne pouvez pas révoquer votre propre compte.")
        if target.role == "EMPEREUR":
            raise IdentityError("Le compte EMPEREUR ne peut pas être révoqué.")
        self.db.execute("UPDATE users SET is_active = ? WHERE id = ?",
                        (1 if active else 0, user_id))
        if not active:
            self.db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            self.db.execute(
                "DELETE FROM login_challenges WHERE user_id = ?", (user_id,))
        event = "compte.reactive" if active else "compte.revoque"
        verb = "réactivé" if active else "révoqué"
        self.db.audit(event, actor.id, actor.username,
                      f"Compte {target.username} {verb}.", ip)
        return self.get_user(user_id)

    # -- authentification ------------------------------------------------------
    def _recent_failures(self, username: str, ip: str) -> int:
        since = iso(utcnow() - FAILURE_WINDOW)
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM login_attempts"
            " WHERE username = ? AND ip = ? AND success = 0 AND created_at >= ?",
            (username, ip, since))
        return int(row["n"]) if row else 0

    def _recent_ip_failures(self, ip: str) -> int:
        if not ip:
            return 0
        since = iso(utcnow() - FAILURE_WINDOW)
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM login_attempts"
            " WHERE ip = ? AND success = 0 AND created_at >= ?",
            (ip, since))
        return int(row["n"]) if row else 0

    def _verify_credentials(self, username: str, password: str, ip: str = ""):
        """Vérifie identifiant + mot de passe ; retourne la ligne utilisateur."""
        # V6 : identifiant borné avant stockage/audit (un champ de 10 Mio
        # ne doit pas gonfler login_attempts ni le journal).
        username = (username or "").strip()[:128]
        generic = "Identifiant ou mot de passe incorrect."
        if self._recent_failures(username, ip) >= MAX_FAILURES \
                or self._recent_ip_failures(ip) >= MAX_FAILURES_PER_IP:
            self.db.audit("connexion.bloquee", None, username,
                          "Trop de tentatives échouées.", ip)
            raise IdentityError(
                "Trop de tentatives. Veuillez réessayer dans quelques minutes.")
        row = self.db.query_one("SELECT * FROM users WHERE username = ?", (username,))
        try:
            with self._login_gate.slot((username, ip)):
                if row is None or not row["is_active"]:
                    # PBKDF2 factice : le temps de réponse ne révèle pas si
                    # le compte existe (anti-énumération par timing).
                    verify_password(password or "", _DUMMY_HASH)
                    ok = False
                else:
                    ok = verify_password(password or "", row["password_hash"])
        except Hardening60Error:
            raise IdentityError(
                "Trop de tentatives simultanées. Veuillez réessayer "
                "dans un instant.")
        self.db.execute(
            "INSERT INTO login_attempts(username, ip, success, created_at)"
            " VALUES (?, ?, ?, ?)",
            (username, ip, 1 if ok else 0, iso(utcnow())))
        if not ok:
            self.db.audit("connexion.echec", row["id"] if row else None, username,
                          "Échec de connexion.", ip)
            maybe_detect_anomalies(self.db)
            raise IdentityError(generic)
        return row

    def authenticate(self, username: str, password: str, ip: str = "",
                     user_agent: str = "") -> tuple[User, str]:
        """Connexion directe (comptes sans double authentification).

        Message d'erreur volontairement générique : il ne révèle ni si le
        compte existe, ni s'il est désactivé.
        """
        row = self._verify_credentials(username, password, ip)
        user = _to_user(row)
        if user.totp_enabled:
            raise IdentityError("Double authentification requise.")
        token = self._open_session(user, ip, user_agent)
        return self.get_user(user.id), token

    def begin_login(self, username: str, password: str, ip: str = "",
                    user_agent: str = "") -> dict:
        """Première étape de connexion.

        Retourne {"status": "ok", "user", "token"} ou, si la double
        authentification est active, {"status": "totp", "user", "challenge"}
        où challenge est un jeton éphémère (5 minutes, haché en base).
        """
        row = self._verify_credentials(username, password, ip)
        user = _to_user(row)
        if not user.totp_enabled:
            token = self._open_session(user, ip, user_agent)
            return {"status": "ok", "user": self.get_user(user.id), "token": token}
        challenge = new_token()
        now = utcnow()
        self.db.execute(
            "INSERT INTO login_challenges(token_hash, user_id, created_at,"
            " expires_at, ip) VALUES (?, ?, ?, ?, ?)",
            (hash_token(challenge), user.id, iso(now),
             iso(now + timedelta(minutes=5)), ip))
        self.db.audit("connexion.totp_requis", user.id, user.username,
                      "Mot de passe accepté, code de double authentification requis.", ip)
        return {"status": "totp", "user": user, "challenge": challenge}

    def complete_totp_login(self, challenge: str, code: str, ip: str = "",
                            user_agent: str = "") -> tuple[User, str]:
        """Seconde étape : code TOTP ou code de secours à usage unique.

        V6 : section sérialisée — deux requêtes parallèles avec le
        même code TOTP ou le même code de secours ne peuvent plus
        réussir toutes les deux (anti-rejeu sous concurrence)."""
        with self.db.serialized():
            return self._complete_totp_login(challenge, code, ip, user_agent)

    def _complete_totp_login(self, challenge: str, code: str, ip: str = "",
                             user_agent: str = "") -> tuple[User, str]:
        row = self.db.query_one(
            "SELECT c.*, u.username, u.totp_secret, u.totp_enabled, u.is_active"
            " FROM login_challenges c JOIN users u ON u.id = c.user_id"
            " WHERE c.token_hash = ? AND c.expires_at > ?",
            (hash_token(challenge or ""), iso(utcnow())))
        if row is None or not row["is_active"] or not row["totp_enabled"]:
            raise IdentityError("Session de connexion expirée, veuillez recommencer.")
        user = self.get_user(row["user_id"])
        attempts = row["attempts"] if "attempts" in row.keys() else 0
        ip_mismatch = bool(row["ip"]) and bool(ip) and row["ip"] != ip
        if attempts >= MAX_TOTP_ATTEMPTS or ip_mismatch:
            self.db.execute(
                "DELETE FROM login_challenges WHERE token_hash = ?",
                (hash_token(challenge),))
            self.db.audit("connexion.totp_bloquee", user.id, user.username,
                          "Trop de codes incorrects ou adresse différente : "
                          "session de connexion annulée.", ip)
            raise IdentityError(
                "Trop de tentatives. Veuillez recommencer la connexion.")
        # V7 : secret scellé au repos (clé machine, par compte) ;
        # une valeur héritée en clair est lue puis scellée en place
        # après la première vérification réussie ci-dessous.
        stored_secret = row["totp_secret"]
        plain_secret = unseal_totp_secret(
            self.db.path, row["user_id"], stored_secret)
        counter = totp_counter_for(plain_secret or "", code or "")
        last_counter = -1
        full = self.db.query_one(
            "SELECT last_totp_counter FROM users WHERE id = ?", (user.id,))
        if full is not None and "last_totp_counter" in full.keys():
            last_counter = full["last_totp_counter"]
        if counter is not None and counter > last_counter:
            self.db.execute(
                "UPDATE users SET last_totp_counter = ? WHERE id = ?",
                (counter, user.id))
            if stored_secret and not is_sealed(stored_secret):
                self.db.execute(
                    "UPDATE users SET totp_secret = ? WHERE id = ?"
                    " AND totp_secret = ?",
                    (seal_totp_secret(self.db.path, user.id,
                                      plain_secret),
                     user.id, stored_secret))
            method = "code TOTP"
        elif self._consume_recovery_code(user.id, code or ""):
            method = "code de secours"
            self.db.audit("compte.code_secours_utilise", user.id, user.username,
                          "Un code de secours a été utilisé (usage unique).", ip)
        else:
            self.db.execute(
                "UPDATE login_challenges SET attempts = attempts + 1"
                " WHERE token_hash = ?", (hash_token(challenge),))
            self.db.audit("connexion.totp_echec", user.id, user.username,
                          "Code de double authentification incorrect.", ip)
            raise IdentityError("Code incorrect.")
        self.db.execute("DELETE FROM login_challenges WHERE token_hash = ?",
                        (hash_token(challenge),))
        token = self._open_session(user, ip, user_agent)
        self.db.audit("connexion.totp_reussie", user.id, user.username,
                      f"Double authentification réussie ({method}).", ip)
        return self.get_user(user.id), token

    def _consume_recovery_code(self, user_id: int, code: str) -> bool:
        row = self.db.query_one(
            "SELECT id FROM recovery_codes WHERE user_id = ? AND code_hash = ?"
            " AND used_at IS NULL", (user_id, hash_recovery_code(code)))
        if row is None:
            return False
        return self.db.execute_rowcount(
            "UPDATE recovery_codes SET used_at = ? WHERE id = ?"
            " AND used_at IS NULL", (iso(utcnow()), row["id"])) == 1

    def _open_session(self, user: User, ip: str = "", user_agent: str = "") -> str:
        token = new_token()
        now = utcnow()
        self.db.execute(
            "INSERT INTO sessions(token_hash, user_id, created_at, expires_at, ip, user_agent)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (hash_token(token), user.id, iso(now), iso(now + SESSION_LIFETIME),
             ip, str(user_agent or "")[:200]))
        self.db.execute(
            "UPDATE users SET previous_login_at = last_login_at,"
            " last_login_at = ? WHERE id = ?", (iso(now), user.id))
        self.db.audit("connexion.reussie", user.id, user.username,
                      "Connexion réussie.", ip)
        maybe_detect_anomalies(self.db)
        return token

    def user_for_token(self, token: str) -> User | None:
        """Retourne le compte d'un jeton de session valide, sinon ``None``.

        Le jeton n'est jamais stocké en clair : seule son empreinte
        SHA-256 est comparée, avec expiration et compte actif exigés.
        """
        if not token:
            return None
        row = self.db.query_one(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.token_hash = ? AND s.expires_at > ? AND u.is_active = 1",
            (hash_token(token), iso(utcnow())))
        return _to_user(row) if row else None

    def logout(self, token: str, ip: str = "") -> None:
        """Ferme la session du jeton donné (sans effet s'il est inconnu)."""
        user = self.user_for_token(token)
        if token:
            self.db.execute("DELETE FROM sessions WHERE token_hash = ?",
                            (hash_token(token),))
        if user:
            self.db.audit("deconnexion", user.id, user.username, "Déconnexion.", ip)

    # -- compte personnel : mot de passe, TOTP --------------------------------
    def change_password(self, user: User, current_password: str,
                        new_password: str, keep_token: str = "",
                        ip: str = "") -> User:
        """Change le mot de passe du titulaire après re-saisie de l'actuel.

        Effets : nouveau mot de passe haché, autres sessions fermées
        (sauf ``keep_token`` si fourni), défis de connexion annulés,
        audit. Le nouveau mot de passe doit différer de l'ancien.
        """
        row = self.db.query_one("SELECT * FROM users WHERE id = ?", (user.id,))
        if row is None:
            raise IdentityError("Mot de passe actuel incorrect.")
        # V6.5 : échecs comptés/verrouillés comme la connexion.
        try:
            self.verify_current_password(user, current_password or "", ip)
        except IdentityError:
            raise IdentityError("Mot de passe actuel incorrect.")
        try:
            password_hash = hash_password(new_password, user.username)
        except ValueError as exc:
            raise IdentityError(str(exc)) from exc
        if verify_password(new_password, row["password_hash"]):
            raise IdentityError("Le nouveau mot de passe doit différer de l'ancien.")
        self.db.execute(
            "UPDATE users SET password_hash = ?, must_change_password = 0"
            " WHERE id = ?", (password_hash, user.id))
        if keep_token:
            self.db.execute(
                "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                (user.id, hash_token(keep_token)))
        else:
            self.db.execute("DELETE FROM sessions WHERE user_id = ?", (user.id,))
        self.db.execute(
            "DELETE FROM login_challenges WHERE user_id = ?", (user.id,))
        self.db.audit("compte.mot_de_passe_change", user.id, user.username,
                      "Mot de passe modifié par le titulaire ; autres sessions fermées.", ip)
        return self.get_user(user.id)

    def reset_password(self, actor: User, user_id: int, temporary_password: str,
                       ip: str = "") -> User:
        """Réinitialisation par l'EMPEREUR : mot de passe temporaire à changer."""
        if not actor.can("users.reset"):
            raise IdentityError("Vous n'avez pas la permission de réinitialiser un mot de passe.")
        target = self.get_user(user_id)
        if target is None:
            raise IdentityError("Compte introuvable.")
        if target.id == actor.id:
            raise IdentityError("Utilisez « Mon compte » pour changer votre propre mot de passe.")
        try:
            password_hash = hash_password(temporary_password,
                                          target.username)
        except ValueError as exc:
            raise IdentityError(str(exc)) from exc
        self.db.execute(
            "UPDATE users SET password_hash = ?, must_change_password = 1"
            " WHERE id = ?", (password_hash, user_id))
        self.db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        self.db.execute(
            "DELETE FROM login_challenges WHERE user_id = ?", (user_id,))
        self._revoke_webauthn(user_id)
        self.db.audit("compte.mot_de_passe_reinitialise", actor.id, actor.username,
                      f"Mot de passe de {target.username} réinitialisé "
                      "(temporaire, changement obligatoire à la connexion).", ip)
        return self.get_user(user_id)

    def verify_current_password(self, user: User, password: str,
                                ip: str = "") -> None:
        """Reconfirmation du mot de passe avant enrôlement d'un facteur.

        Une session volée ne suffit plus à enregistrer un TOTP ou une clé
        WebAuthn (persistance). Mêmes bornes que la connexion : porte de
        concurrence PBKDF2, échecs comptés dans login_attempts (blocage
        après MAX_FAILURES sur la fenêtre) et audit sans le mot de passe.
        """
        username = (user.username or "")[:128] if user else ""
        if user is None or not user.is_active:
            raise IdentityError("Mot de passe incorrect.")
        if self._recent_failures(username, ip) >= MAX_FAILURES \
                or self._recent_ip_failures(ip) >= MAX_FAILURES_PER_IP:
            self.db.audit("compte.reconfirmation_bloquee", user.id, username,
                          "Trop de reconfirmations de mot de passe échouées.",
                          ip)
            raise IdentityError(
                "Trop de tentatives. Veuillez réessayer dans quelques minutes.")
        row = self.db.query_one("SELECT * FROM users WHERE id = ?", (user.id,))
        try:
            with self._login_gate.slot((username, ip)):
                if row is None or not row["is_active"]:
                    verify_password(password or "", _DUMMY_HASH)
                    ok = False
                else:
                    ok = verify_password(password or "", row["password_hash"])
        except Hardening60Error:
            raise IdentityError(
                "Trop de tentatives simultanées. Veuillez réessayer "
                "dans un instant.")
        self.db.execute(
            "INSERT INTO login_attempts(username, ip, success, created_at)"
            " VALUES (?, ?, ?, ?)",
            (username, ip, 1 if ok else 0, iso(utcnow())))
        if not ok:
            self.db.audit("compte.reconfirmation_echec", user.id, username,
                          "Reconfirmation du mot de passe refusée avant "
                          "enrôlement d'un facteur d'authentification.", ip)
            raise IdentityError(
                "Mot de passe incorrect : la re-saisie du mot de passe "
                "est exigée pour enregistrer un facteur d'authentification.")

    def begin_totp_enrollment(self, user: User, password: str = "",
                              ip: str = "") -> dict:
        """Prépare un secret TOTP (non actif tant qu'il n'est pas confirmé).

        Exige la re-saisie du mot de passe : le secret ne doit jamais être
        révélé à une simple session (éventuellement volée)."""
        self.verify_current_password(user, password, ip)
        if user.totp_enabled:
            raise IdentityError("La double authentification est déjà active.")
        secret = new_totp_secret()
        # Nouveau secret : l'ancien compteur anti-rejeu ne s'applique plus
        # (le TOTP n'est pas actif ; confirm consommera son compteur).
        updated = self.db.execute_rowcount(
            "UPDATE users SET totp_secret = ?, last_totp_counter = -1"
            " WHERE id = ? AND totp_enabled = 0",
            (seal_totp_secret(self.db.path, user.id, secret),
             user.id))  # V7 : jamais en clair au repos
        if updated != 1:
            raise IdentityError("La double authentification est déjà active.")
        self.db.audit("compte.totp_enrolement_prepare", user.id, user.username,
                      "Enrôlement TOTP préparé après reconfirmation du "
                      "mot de passe (secret non actif).", ip)
        return {"secret": secret, "uri": totp_uri(secret, user.username)}

    def confirm_totp_enrollment(self, user: User, code: str,
                                password: str = "", ip: str = "") -> list[str]:
        """Active la double authentification ; retourne les codes de secours.

        Exige aussi la re-saisie du mot de passe, et consomme le compteur
        du code d'activation (last_totp_counter) : ce même code ne pourra
        pas être rejoué immédiatement à la connexion."""
        self.verify_current_password(user, password, ip)
        row = self.db.query_one("SELECT * FROM users WHERE id = ?", (user.id,))
        if row is None or row["totp_enabled"] or not row["totp_secret"]:
            raise IdentityError("Aucune activation de double authentification en cours.")
        plain_secret = unseal_totp_secret(
            self.db.path, user.id, row["totp_secret"])
        counter = totp_counter_for(plain_secret or "", code or "")
        if counter is None:
            raise IdentityError("Code incorrect : vérifiez l'heure de votre appareil.")
        last_counter = row["last_totp_counter"] \
            if "last_totp_counter" in row.keys() else -1
        if counter <= (last_counter if last_counter is not None else -1):
            raise IdentityError(
                "Code déjà utilisé : attendez le code suivant de votre "
                "application d'authentification.")
        codes = new_recovery_codes(8)
        now = iso(utcnow())
        with self.db.transaction():
            # Garde atomique : activation unique, secret inchangé depuis la
            # lecture, compteur strictement nouveau (anti-rejeu en course).
            updated = self.db.execute_rowcount(
                "UPDATE users SET totp_enabled = 1, last_totp_counter = ?"
                " WHERE id = ? AND totp_enabled = 0 AND totp_secret = ?"
                " AND last_totp_counter < ?",
                (counter, user.id, row["totp_secret"], counter))
            if updated != 1:
                raise IdentityError(
                    "Code déjà utilisé ou activation déjà effectuée : "
                    "recommencez l'enrôlement.")
            if not is_sealed(row["totp_secret"]):
                # Enrôlement hérité en clair : scellé à l'activation.
                self.db.execute(
                    "UPDATE users SET totp_secret = ? WHERE id = ?",
                    (seal_totp_secret(self.db.path, user.id,
                                      plain_secret), user.id))
            self.db.execute("DELETE FROM recovery_codes WHERE user_id = ?",
                            (user.id,))
            for code_value in codes:
                self.db.execute(
                    "INSERT INTO recovery_codes(user_id, code_hash, created_at)"
                    " VALUES (?, ?, ?)",
                    (user.id, hash_recovery_code(code_value), now))
            self.db.audit("compte.totp_active", user.id, user.username,
                          "Double authentification TOTP activée après "
                          "reconfirmation du mot de passe ; code d'activation "
                          "consommé (non rejouable) ; 8 codes de secours émis.",
                          ip)
        return codes

    def disable_totp(self, user: User, password: str, ip: str = "") -> User:
        # V6.5 : reconfirmation comptée/verrouillée comme la connexion.
        """Désactive la double authentification du titulaire.

        Exige la re-saisie du mot de passe ; efface le secret TOTP et
        les codes de secours. Effet audité.
        """
        self.verify_current_password(user, password or "", ip)
        self.db.execute(
            "UPDATE users SET totp_enabled = 0, totp_secret = '',"
            " last_totp_counter = -1 WHERE id = ?",
            (user.id,))
        self.db.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user.id,))
        self.db.audit("compte.totp_desactive", user.id, user.username,
                      "Double authentification désactivée par le titulaire.", ip)
        return self.get_user(user.id)

    def reset_totp(self, actor: User, user_id: int, ip: str = "") -> User:
        """L'EMPEREUR réinitialise la double authentification d'un compte."""
        if not actor.can("users.reset"):
            raise IdentityError("Vous n'avez pas la permission de réinitialiser la double authentification.")
        target = self.get_user(user_id)
        if target is None:
            raise IdentityError("Compte introuvable.")
        if target.id == actor.id:
            raise IdentityError("Utilisez « Mon compte » pour gérer votre double authentification.")
        self.db.execute(
            "UPDATE users SET totp_enabled = 0, totp_secret = '',"
            " last_totp_counter = -1 WHERE id = ?",
            (user_id,))
        self.db.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))
        self.db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        self.db.execute(
            "DELETE FROM login_challenges WHERE user_id = ?", (user_id,))
        self._revoke_webauthn(user_id)
        self.db.audit("compte.totp_reinitialise", actor.id, actor.username,
                      f"Double authentification de {target.username} réinitialisée.", ip)
        return self.get_user(user_id)

    def _revoke_webauthn(self, user_id: int) -> None:
        """Les clés biométriques ne survivent pas à une réinitialisation :
        sinon une clé enregistrée par un attaquant resterait valable."""
        try:
            self.db.execute(
                "DELETE FROM webauthn_credentials WHERE user_id = ?", (user_id,))
        except Exception:
            pass

    def set_intro_preference(self, user: User, enabled: bool,
                             ip: str = "") -> User:
        """Préférence d'intro cinématique (v2.0), propre à chaque compte."""
        self.db.execute("UPDATE users SET intro_enabled = ? WHERE id = ?",
                        (1 if enabled else 0, user.id))
        self.db.audit("compte.preference_intro", user.id, user.username,
                      "Intro cinématique " + ("activée" if enabled else "désactivée")
                      + " par le titulaire.", ip)
        return self.get_user(user.id)

    THEMES = ("noir-or", "pourpre", "overdrive", "clair",
              "solstice", "anniversaire")  # saisonniers, choix manuel
    EMBLEMS = ("couronne", "losange", "etoile", "aigle", "tour")

    def set_preferences(self, user: User, theme: str, briefing_enabled: bool,
                        crest_initials: str, crest_emblem: str,
                        crest_color: str, ip: str = "") -> User:
        """Thème, briefing et blason personnalisé (v2.5), par compte."""
        if theme not in self.THEMES:
            raise IdentityError("Thème inconnu.")
        if crest_emblem not in self.EMBLEMS:
            raise IdentityError("Emblème inconnu.")
        initials = "".join(ch for ch in (crest_initials or "").upper()
                           if ch.isalnum())[:3]
        color = (crest_color or "").strip().lower()
        if len(color) != 7 or not color.startswith("#") or any(
                ch not in "0123456789abcdef" for ch in color[1:]):
            raise IdentityError("Couleur du blason invalide (format #rrggbb).")
        self.db.execute(
            "UPDATE users SET theme = ?, briefing_enabled = ?,"
            " crest_initials = ?, crest_emblem = ?, crest_color = ?"
            " WHERE id = ?",
            (theme, 1 if briefing_enabled else 0, initials, crest_emblem,
             color, user.id))
        self.db.audit("compte.preferences", user.id, user.username,
                      f"Préférences mises à jour (thème {theme}).", ip)
        return self.get_user(user.id)

    def active_sessions(self) -> list:
        """Sessions actives (mode OVERDRIVE, EMPEREUR uniquement côté web)."""
        return self.db.query(
            "SELECT s.token_hash, s.created_at, s.expires_at, s.ip,"
            " s.user_agent, u.username, u.role FROM sessions s"
            " JOIN users u ON u.id = s.user_id WHERE s.expires_at > ?"
            " ORDER BY s.created_at DESC", (iso(utcnow()),))

    def revoke_session(self, actor: User, token_hash: str,
                       ip: str = "") -> bool:
        """Révocation d'urgence d'une session (OVERDRIVE)."""
        if not actor.can("overdrive.manage"):
            raise IdentityError("Réservé au mode OVERDRIVE de l'EMPEREUR.")
        row = self.db.query_one(
            "SELECT u.username FROM sessions s JOIN users u"
            " ON u.id = s.user_id WHERE s.token_hash = ?", (token_hash,))
        if row is None:
            return False
        self.db.execute("DELETE FROM sessions WHERE token_hash = ?",
                        (token_hash,))
        self.db.audit("overdrive.session_revoquee", actor.id, actor.username,
                      f"Session de {row['username']} révoquée d'urgence.", ip)
        return True

    def recovery_codes_remaining(self, user_id: int) -> int:
        """Nombre de codes de secours encore utilisables pour un compte."""
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM recovery_codes"
            " WHERE user_id = ? AND used_at IS NULL", (user_id,))
        return int(row["n"]) if row else 0

    # -- audit / état ----------------------------------------------------------
    def audit_events(self, limit: int = 100) -> list:
        """Dernières entrées du journal d'audit (limite bornée 1 à 1000)."""
        try:
            bounded = max(1, min(1000, int(limit)))
        except (TypeError, ValueError):
            bounded = 100
        return self.db.query(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (bounded,))

    def stats(self) -> dict:
        """Compteurs simples : comptes, comptes actifs, sessions actives,
        entrées d'audit. Lecture seule.
        """
        users = self.db.query_one(
            "SELECT COUNT(*) AS total,"
            " SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END) AS actifs FROM users")
        sessions = self.db.query_one(
            "SELECT COUNT(*) AS n FROM sessions WHERE expires_at > ?", (iso(utcnow()),))
        events = self.db.query_one("SELECT COUNT(*) AS n FROM audit_log")
        return {
            "utilisateurs": int(users["total"] or 0),
            "utilisateurs_actifs": int(users["actifs"] or 0),
            "sessions_actives": int(sessions["n"] or 0),
            "evenements_audit": int(events["n"] or 0),
        }
