"""IMPERIAL IDENTITY — moteur d'identité, rôles, permissions et sessions."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from .db import Database, iso, utcnow
from .security import hash_password, hash_token, new_token, validate_username, verify_password

ROLES = ("EMPEREUR", "ADMINISTRATEUR", "AGENT")

# Permissions minimales par rôle, toujours vérifiées côté serveur.
PERMISSIONS: dict[str, frozenset[str]] = {
    "EMPEREUR": frozenset({
        "dashboard.view", "users.view", "users.create", "users.revoke",
        "audit.view", "system.view",
    }),
    "ADMINISTRATEUR": frozenset({
        "dashboard.view", "users.view", "audit.view", "system.view",
    }),
    "AGENT": frozenset({"dashboard.view"}),
}

SESSION_LIFETIME = timedelta(hours=12)
MAX_FAILURES = 5
FAILURE_WINDOW = timedelta(minutes=15)


class IdentityError(Exception):
    """Erreur métier affichable sans fuite d'information sensible."""


@dataclass(frozen=True)
class User:
    id: int
    username: str
    display_name: str
    role: str
    is_active: bool
    created_at: str
    last_login_at: str | None

    def can(self, permission: str) -> bool:
        return self.is_active and permission in PERMISSIONS.get(self.role, frozenset())


def _to_user(row) -> User:
    return User(
        id=row["id"], username=row["username"], display_name=row["display_name"],
        role=row["role"], is_active=bool(row["is_active"]),
        created_at=row["created_at"], last_login_at=row["last_login_at"],
    )


class IdentityService:
    def __init__(self, db: Database):
        self.db = db

    # -- état / initialisation -------------------------------------------------
    def is_initialized(self) -> bool:
        row = self.db.query_one("SELECT COUNT(*) AS n FROM users")
        return bool(row and row["n"] > 0)

    def create_emperor(self, username: str, display_name: str, password: str,
                       ip: str = "") -> User:
        """Crée le compte EMPEREUR, uniquement lors de la première initialisation."""
        if self.is_initialized():
            raise IdentityError("L'Empire est déjà initialisé.")
        user = self._create_user(username, display_name, password, "EMPEREUR", None)
        self.db.audit("empereur.cree", user.id, user.username,
                      "Initialisation d'IMPERIUM OS : compte EMPEREUR créé.", ip)
        return user

    # -- comptes ---------------------------------------------------------------
    def _create_user(self, username, display_name, password, role, created_by) -> User:
        username = validate_username(username)
        display_name = (display_name or "").strip()[:80] or username
        if role not in ROLES:
            raise IdentityError("Rôle inconnu.")
        try:
            password_hash = hash_password(password)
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
        if not actor.can("users.create"):
            raise IdentityError("Vous n'avez pas la permission de créer des comptes.")
        if role == "EMPEREUR":
            raise IdentityError("Il ne peut exister qu'un seul compte EMPEREUR.")
        user = self._create_user(username, display_name, password, role, actor.id)
        self.db.audit("compte.cree", actor.id, actor.username,
                      f"Compte {user.username} créé avec le rôle {user.role}.", ip)
        return user

    def get_user(self, user_id: int) -> User | None:
        row = self.db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))
        return _to_user(row) if row else None

    def list_users(self) -> list[User]:
        return [_to_user(r) for r in self.db.query(
            "SELECT * FROM users ORDER BY CASE role WHEN 'EMPEREUR' THEN 0"
            " WHEN 'ADMINISTRATEUR' THEN 1 ELSE 2 END, username")]

    def set_active(self, actor: User, user_id: int, active: bool, ip: str = "") -> User:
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

    def authenticate(self, username: str, password: str, ip: str = "",
                     user_agent: str = "") -> tuple[User, str]:
        """Retourne (utilisateur, jeton de session en clair) ou lève IdentityError.

        Le message est volontairement générique : il ne révèle ni si le compte
        existe, ni s'il est désactivé.
        """
        username = (username or "").strip()
        generic = "Identifiant ou mot de passe incorrect."
        if self._recent_failures(username, ip) >= MAX_FAILURES:
            self.db.audit("connexion.bloquee", None, username,
                          "Trop de tentatives échouées.", ip)
            raise IdentityError(
                "Trop de tentatives. Veuillez réessayer dans quelques minutes.")
        row = self.db.query_one("SELECT * FROM users WHERE username = ?", (username,))
        ok = bool(row) and bool(row["is_active"]) and verify_password(
            password or "", row["password_hash"])
        self.db.execute(
            "INSERT INTO login_attempts(username, ip, success, created_at)"
            " VALUES (?, ?, ?, ?)",
            (username, ip, 1 if ok else 0, iso(utcnow())))
        if not ok:
            self.db.audit("connexion.echec", row["id"] if row else None, username,
                          "Échec de connexion.", ip)
            raise IdentityError(generic)
        user = _to_user(row)
        token = new_token()
        now = utcnow()
        self.db.execute(
            "INSERT INTO sessions(token_hash, user_id, created_at, expires_at, ip, user_agent)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (hash_token(token), user.id, iso(now), iso(now + SESSION_LIFETIME),
             ip, user_agent[:200]))
        self.db.execute("UPDATE users SET last_login_at = ? WHERE id = ?",
                        (iso(now), user.id))
        self.db.audit("connexion.reussie", user.id, user.username,
                      "Connexion réussie.", ip)
        return self.get_user(user.id), token

    def user_for_token(self, token: str) -> User | None:
        if not token:
            return None
        row = self.db.query_one(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.token_hash = ? AND s.expires_at > ? AND u.is_active = 1",
            (hash_token(token), iso(utcnow())))
        return _to_user(row) if row else None

    def logout(self, token: str, ip: str = "") -> None:
        user = self.user_for_token(token)
        if token:
            self.db.execute("DELETE FROM sessions WHERE token_hash = ?",
                            (hash_token(token),))
        if user:
            self.db.audit("deconnexion", user.id, user.username, "Déconnexion.", ip)

    # -- audit / état ----------------------------------------------------------
    def audit_events(self, limit: int = 100) -> list:
        return self.db.query(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (int(limit),))

    def stats(self) -> dict:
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
