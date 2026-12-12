"""Serveur web IMPERIUM OS — http.server de la bibliothèque standard."""
from __future__ import annotations

import json
import re
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import __version__
from .db import Database
from .identity import IdentityError, IdentityService
from .security import new_token, tokens_match
from . import views

SESSION_COOKIE = "imperium_session"
CSRF_COOKIE = "imperium_csrf"
MAX_BODY = 64 * 1024


class Application:
    def __init__(self, db_path: str):
        self.db = Database(db_path)
        self.identity = IdentityService(self.db)
        self.db_path = db_path


def make_handler(app: Application):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"IMPERIUM-OS/{__version__}"
        protocol_version = "HTTP/1.1"

        # -- utilitaires ------------------------------------------------------
        def log_message(self, fmt, *args):  # silence : l'audit fait foi
            pass

        @property
        def ip(self) -> str:
            return self.client_address[0] if self.client_address else ""

        def cookies(self) -> dict:
            jar = SimpleCookie()
            try:
                jar.load(self.headers.get("Cookie", ""))
            except Exception:
                return {}
            return {k: morsel.value for k, morsel in jar.items()}

        def current_user(self):
            return app.identity.user_for_token(self.cookies().get(SESSION_COOKIE, ""))

        def csrf_token(self) -> tuple[str, bool]:
            token = self.cookies().get(CSRF_COOKIE, "")
            return (token, False) if token else (new_token(), True)

        def send_html(self, body: str, status=HTTPStatus.OK, extra_cookies=()):
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self._security_headers()
            for cookie in extra_cookies:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(data)

        def _security_headers(self):
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; "
                "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")

        def redirect(self, location: str, extra_cookies=()):
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self._security_headers()
            for cookie in extra_cookies:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()

        @staticmethod
        def cookie(name: str, value: str, max_age: int) -> str:
            return (f"{name}={value}; Path=/; Max-Age={max_age}; "
                    f"HttpOnly; SameSite=Lax")

        def form(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY:
                return {}
            raw = self.rfile.read(length).decode("utf-8", "replace")
            return {k: v[0] for k, v in parse_qs(raw).items()}

        def check_csrf(self, form: dict) -> bool:
            return tokens_match(form.get("csrf", ""),
                                self.cookies().get(CSRF_COOKIE, ""))

        def forbidden(self, user=None):
            csrf, _ = self.csrf_token()
            self.send_html(views.layout(
                "Accès refusé",
                "<h1>Accès <span class='gold'>refusé</span></h1>"
                "<p class='sub'>Votre rôle ne vous autorise pas cette action, "
                "Votre Majesté veille.</p>", user, csrf), HTTPStatus.FORBIDDEN)

        # -- GET ---------------------------------------------------------------
        def do_GET(self):
            path = urlparse(self.path).path
            csrf, is_new = self.csrf_token()
            cookies = (self.cookie(CSRF_COOKIE, csrf, 12 * 3600),) if is_new else ()
            user = self.current_user()

            if path == "/health":
                payload = json.dumps({"status": "ok", "service": "IMPERIUM OS",
                                      "version": __version__}).encode()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self._security_headers()
                self.end_headers()
                self.wfile.write(payload)
                return
            if path == "/":
                if not app.identity.is_initialized():
                    return self.redirect("/setup", cookies)
                return self.redirect("/dashboard" if user else "/login", cookies)
            if path == "/setup":
                if app.identity.is_initialized():
                    return self.redirect("/login", cookies)
                return self.send_html(views.auth_page(
                    "Initialisation", "Fonder l'Empire",
                    "Premier lancement : créez le compte EMPEREUR. "
                    "Aucun mot de passe par défaut n'existe.",
                    "/setup", csrf, setup=True), extra_cookies=cookies)
            if path == "/login":
                if not app.identity.is_initialized():
                    return self.redirect("/setup", cookies)
                if user:
                    return self.redirect("/dashboard", cookies)
                return self.send_html(views.auth_page(
                    "Connexion", "Connexion impériale",
                    "Identifiez-vous pour entrer dans l'Empire.",
                    "/login", csrf), extra_cookies=cookies)

            if user is None:
                return self.redirect("/login", cookies)
            if path == "/dashboard":
                if not user.can("dashboard.view"):
                    return self.forbidden(user)
                return self.send_html(views.layout(
                    "Tableau de bord",
                    views.dashboard(user, app.identity.stats(),
                                    app.identity.audit_events(8)), user, csrf),
                    extra_cookies=cookies)
            if path == "/users":
                if not user.can("users.view"):
                    return self.forbidden(user)
                return self.send_html(views.layout(
                    "Comptes",
                    views.users_page(user, app.identity.list_users(), csrf),
                    user, csrf), extra_cookies=cookies)
            if path == "/audit":
                if not user.can("audit.view"):
                    return self.forbidden(user)
                return self.send_html(views.layout(
                    "Journal d'audit",
                    views.audit_page(app.identity.audit_events(100)), user, csrf),
                    extra_cookies=cookies)
            if path == "/system":
                if not user.can("system.view"):
                    return self.forbidden(user)
                return self.send_html(views.layout(
                    "NOVA CORE",
                    views.system_page(app.identity.stats(),
                                      app.identity.audit_events(8),
                                      __version__, app.db_path), user, csrf),
                    extra_cookies=cookies)
            return self.send_html(views.layout(
                "Introuvable",
                "<h1>404 — <span class='gold'>territoire inconnu</span></h1>"
                "<p class='sub'>Cette page n'existe pas dans l'Empire.</p>",
                user, csrf), HTTPStatus.NOT_FOUND, cookies)

        # -- POST --------------------------------------------------------------
        def do_POST(self):
            path = urlparse(self.path).path
            form = self.form()
            if not self.check_csrf(form):
                return self.send_html(
                    views.layout("Requête refusée",
                                 "<h1>Requête <span class='gold'>refusée</span></h1>"
                                 "<p class='sub'>Jeton de sécurité invalide, "
                                 "veuillez réessayer.</p>"),
                    HTTPStatus.FORBIDDEN)
            csrf = self.cookies().get(CSRF_COOKIE, "")

            if path == "/setup":
                if app.identity.is_initialized():
                    return self.redirect("/login")
                if form.get("password") != form.get("password2"):
                    return self.send_html(views.auth_page(
                        "Initialisation", "Fonder l'Empire",
                        "Premier lancement : créez le compte EMPEREUR.",
                        "/setup", csrf,
                        error="Les deux mots de passe ne correspondent pas.",
                        setup=True), HTTPStatus.BAD_REQUEST)
                try:
                    app.identity.create_emperor(
                        form.get("username", ""), form.get("display_name", ""),
                        form.get("password", ""), ip=self.ip)
                except IdentityError as exc:
                    return self.send_html(views.auth_page(
                        "Initialisation", "Fonder l'Empire",
                        "Premier lancement : créez le compte EMPEREUR.",
                        "/setup", csrf, error=str(exc), setup=True),
                        HTTPStatus.BAD_REQUEST)
                return self._login(form.get("username", ""),
                                   form.get("password", ""))

            if path == "/login":
                return self._login(form.get("username", ""),
                                   form.get("password", ""), csrf)

            user = self.current_user()
            if user is None:
                return self.redirect("/login")

            if path == "/logout":
                app.identity.logout(self.cookies().get(SESSION_COOKIE, ""), ip=self.ip)
                return self.redirect("/login", (
                    self.cookie(SESSION_COOKIE, "", 0),
                    self.cookie(CSRF_COOKIE, new_token(), 12 * 3600)))

            if path == "/users":
                if not user.can("users.create"):
                    return self.forbidden(user)
                try:
                    created = app.identity.create_account(
                        user, form.get("username", ""), form.get("display_name", ""),
                        form.get("password", ""), form.get("role", "AGENT"),
                        ip=self.ip)
                    notice = f"Compte {created.username} créé ({created.role})."
                    error = ""
                except IdentityError as exc:
                    notice, error = "", str(exc)
                return self.send_html(views.layout(
                    "Comptes",
                    views.users_page(user, app.identity.list_users(), csrf,
                                     error=error, notice=notice), user, csrf),
                    HTTPStatus.BAD_REQUEST if error else HTTPStatus.OK)

            match = re.fullmatch(r"/users/(\d+)/(revoke|reactivate)", path)
            if match:
                if not user.can("users.revoke"):
                    return self.forbidden(user)
                try:
                    app.identity.set_active(
                        user, int(match.group(1)),
                        active=(match.group(2) == "reactivate"), ip=self.ip)
                except IdentityError as exc:
                    return self.send_html(views.layout(
                        "Comptes",
                        views.users_page(user, app.identity.list_users(), csrf,
                                         error=str(exc)), user, csrf),
                        HTTPStatus.BAD_REQUEST)
                return self.redirect("/users")

            return self.send_html(views.layout(
                "Introuvable", "<h1>404</h1>", user, csrf),
                HTTPStatus.NOT_FOUND)

        def _login(self, username: str, password: str, csrf: str = ""):
            csrf = csrf or self.cookies().get(CSRF_COOKIE, "")
            try:
                _user, token = app.identity.authenticate(
                    username, password, ip=self.ip,
                    user_agent=self.headers.get("User-Agent", ""))
            except IdentityError as exc:
                return self.send_html(views.auth_page(
                    "Connexion", "Connexion impériale",
                    "Identifiez-vous pour entrer dans l'Empire.",
                    "/login", csrf, error=str(exc)),
                    HTTPStatus.UNAUTHORIZED)
            return self.redirect("/dashboard", (
                self.cookie(SESSION_COOKIE, token, 12 * 3600),
                self.cookie(CSRF_COOKIE, new_token(), 12 * 3600)))

    return Handler


def serve(host: str, port: int, db_path: str) -> ThreadingHTTPServer:
    app = Application(db_path)
    return ThreadingHTTPServer((host, port), make_handler(app))
