"""Serveur web IMPERIUM OS — http.server de la bibliothèque standard."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import __version__, views
from .assistant import AssistantError, AssistantService
from .db import Database
from .identity import IdentityError, IdentityService
from .modules import (ARCHIVE_CATEGORIES, DEPARTMENT_STATUSES,
                      PERSONNEL_STATUSES, RANKS, STATUSES, EmpireService)
from .security import new_token, tokens_match

SESSION_COOKIE = "imperium_session"
CSRF_COOKIE = "imperium_csrf"
CHALLENGE_COOKIE = "imperium_challenge"
INTRO_COOKIE = "imperium_intro"  # "off" = intro désactivée (préférence compte)
MAX_BODY = 512 * 1024


class Application:
    def __init__(self, db_path: str):
        self.db = Database(db_path)
        self.identity = IdentityService(self.db)
        self.empire = EmpireService(self.db)
        self.assistant = AssistantService(self.db)
        self.db_path = db_path


def make_handler(app: Application):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"IMPERIUM-OS/{__version__}"
        protocol_version = "HTTP/1.1"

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

        def _security_headers(self):
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            # v2.0 : JS/CSS inline pour l'intro et le chat, favicon data URI,
            # fetch même origine. Aucune source externe, aucun eval.
            # Voir docs/ARCHITECTURE_V2_0.md (compromis documenté).
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; img-src data:; "
                "connect-src 'self'; form-action 'self'; "
                "base-uri 'none'; frame-ancestors 'none'")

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

        def page(self, user, csrf, title, body, status=HTTPStatus.OK, cookies=()):
            active = getattr(self, "_active", "")
            for prefix in ("/dashboard", "/chat", "/departments", "/decisions",
                           "/archives", "/personnel", "/search", "/users",
                           "/audit", "/system", "/settings", "/account"):
                if active == prefix or active.startswith(prefix + "/"):
                    active = prefix
                    break
            return self.send_html(
                views.layout(title, body, user, csrf, active=active),
                status, cookies)

        def send_json(self, payload: dict, status=HTTPStatus.OK):
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self._security_headers()
            self.end_headers()
            self.wfile.write(data)

        def intro_enabled(self) -> bool:
            return self.cookies().get(INTRO_COOKIE, "") != "off"

        def chat_stats(self, user) -> dict:
            return {**app.identity.stats(), **app.empire.stats(user)}

        def forbidden(self, user=None):
            csrf, _ = self.csrf_token()
            return self.page(
                user, csrf, "Accès refusé",
                views.error_page(
                    "Accès <span class='gold'>refusé</span>",
                    "Votre rôle ne vous autorise pas cette action. "
                    "Sa Majesté veille, et l'audit aussi."),
                HTTPStatus.FORBIDDEN)

        def not_found(self, user, csrf, cookies=()):
            return self.page(
                user, csrf, "Introuvable",
                views.error_page(
                    "404 — <span class='gold'>territoire inconnu</span>",
                    "Cette page n'existe pas dans l'Empire. Les archives "
                    "n'en gardent aucune trace."),
                HTTPStatus.NOT_FOUND, cookies)

        # -- GET ---------------------------------------------------------------
        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            csrf, is_new = self.csrf_token()
            cookies = (self.cookie(CSRF_COOKIE, csrf, 12 * 3600),) if is_new else ()
            user = self.current_user()
            self._active = path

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
                    "/setup", csrf, setup=True,
                    intro_enabled=self.intro_enabled()),
                    extra_cookies=cookies)
            if path == "/login":
                if not app.identity.is_initialized():
                    return self.redirect("/setup", cookies)
                if user:
                    return self.redirect("/dashboard", cookies)
                return self.send_html(views.auth_page(
                    "Connexion", "Connexion impériale",
                    "Identifiez-vous pour entrer dans l'Empire.",
                    "/login", csrf, intro_enabled=self.intro_enabled()),
                    extra_cookies=cookies)
            if path == "/login/totp":
                if not self.cookies().get(CHALLENGE_COOKIE):
                    return self.redirect("/login", cookies)
                return self.send_html(views.totp_login_page(csrf),
                                      extra_cookies=cookies)

            if user is None:
                return self.redirect("/login", cookies)
            if user.must_change_password and path != "/account":
                return self.redirect("/account", cookies)

            emp = app.empire
            if path == "/dashboard":
                if not user.can("dashboard.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Tableau de bord", views.dashboard(
                    user, app.identity.stats(), emp.stats(user),
                    emp.list_departments(user), app.identity.audit_events(8)),
                    cookies=cookies)
            if path == "/account":
                return self.page(user, csrf, "Mon compte", views.account_page(
                    user, csrf,
                    recovery_remaining=app.identity.recovery_codes_remaining(user.id)),
                    cookies=cookies)
            if path == "/departments":
                if not user.can("departments.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Départements", views.departments_page(
                    user, emp.list_departments(user), csrf,
                    statuses=DEPARTMENT_STATUSES), cookies=cookies)
            if path == "/decisions":
                if not user.can("decisions.view"):
                    return self.forbidden(user)
                status_filter = query.get("status", "")
                return self.page(user, csrf, "Décisions", views.decisions_page(
                    user, emp.list_decisions(user, status_filter), csrf,
                    status_filter=status_filter, statuses=STATUSES), cookies=cookies)
            if path == "/decisions/new":
                if not user.can("decisions.manage"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Nouvelle décision",
                                 views.decision_form(user, csrf, statuses=STATUSES),
                                 cookies=cookies)
            match = re.fullmatch(r"/decisions/(\d+)(/edit)?", path)
            if match:
                if not user.can("decisions.view"):
                    return self.forbidden(user)
                decision = emp.get_decision(user, int(match.group(1)))
                if decision is None:
                    return self.not_found(user, csrf, cookies)
                if match.group(2):
                    if not user.can("decisions.manage"):
                        return self.forbidden(user)
                    return self.page(user, csrf, "Modifier la décision",
                                     views.decision_form(user, csrf, decision,
                                                         statuses=STATUSES),
                                     cookies=cookies)
                return self.page(user, csrf, decision["title"],
                                 views.decision_detail(user, decision, csrf),
                                 cookies=cookies)
            if path == "/archives":
                if not user.can("archives.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Archives", views.archives_page(
                    user, emp.list_documents(user, query.get("category", ""),
                                             query.get("q", "")), csrf,
                    category=query.get("category", ""), query=query.get("q", ""),
                    categories=ARCHIVE_CATEGORIES), cookies=cookies)
            if path == "/archives/new":
                if not user.can("archives.manage"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Nouveau document",
                                 views.document_form(user, csrf,
                                                     categories=ARCHIVE_CATEGORIES,
                                                     statuses=STATUSES),
                                 cookies=cookies)
            match = re.fullmatch(r"/archives/(\d+)(/edit)?", path)
            if match:
                if not user.can("archives.view"):
                    return self.forbidden(user)
                document = emp.get_document(user, int(match.group(1)))
                if document is None:
                    return self.not_found(user, csrf, cookies)
                if match.group(2):
                    if not user.can("archives.manage"):
                        return self.forbidden(user)
                    return self.page(user, csrf, "Modifier le document",
                                     views.document_form(user, csrf, document,
                                                         categories=ARCHIVE_CATEGORIES,
                                                         statuses=STATUSES),
                                     cookies=cookies)
                return self.page(user, csrf, document["title"],
                                 views.document_detail(user, document, csrf),
                                 cookies=cookies)
            if path == "/personnel":
                if not user.can("personnel.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Personnel", views.personnel_page(
                    user, emp.list_personnel(user), emp.grand_chancellor(user),
                    csrf), cookies=cookies)
            if path == "/personnel/new":
                if not user.can("personnel.manage"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Nouvelle fiche", views.person_form(
                    user, csrf, emp.list_departments(user), ranks=RANKS,
                    statuses=PERSONNEL_STATUSES), cookies=cookies)
            match = re.fullmatch(r"/personnel/(\d+)/edit", path)
            if match:
                if not user.can("personnel.manage"):
                    return self.forbidden(user)
                person = emp.get_person(user, int(match.group(1)))
                if person is None:
                    return self.not_found(user, csrf, cookies)
                return self.page(user, csrf, "Modifier la fiche", views.person_form(
                    user, csrf, emp.list_departments(user), person, ranks=RANKS,
                    statuses=PERSONNEL_STATUSES), cookies=cookies)
            if path == "/search":
                if not user.can("search.view"):
                    return self.forbidden(user)
                q = query.get("q", "")
                return self.page(user, csrf, "Recherche",
                                 views.search_page(q, emp.search(user, q)),
                                 cookies=cookies)
            if path == "/users":
                if not user.can("users.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Comptes", views.users_page(
                    user, app.identity.list_users(), csrf), cookies=cookies)
            if path == "/audit":
                if not user.can("audit.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Journal d'audit",
                                 views.audit_page(app.identity.audit_events(200)),
                                 cookies=cookies)
            if path == "/system":
                if not user.can("system.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "NOVA CORE", views.system_page(
                    app.identity.stats(), emp.stats(user),
                    app.identity.audit_events(8), __version__, app.db_path,
                    app.db.size_bytes(), app.db.schema_version(), csrf,
                    user.can("backup.export"),
                    liaison=app.assistant.probe()), cookies=cookies)
            if path == "/chat":
                if not user.can("chat.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Parler à 7874", views.chat_page(
                    user, csrf, app.assistant.history(user),
                    app.assistant.probe()), cookies=cookies)
            if path == "/settings":
                if not user.can("settings.manage"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Paramètres", views.settings_page(
                    user, csrf, app.assistant.settings(),
                    app.assistant.probe()), cookies=cookies)
            return self.not_found(user, csrf, cookies)

        # -- POST --------------------------------------------------------------
        def do_POST(self):
            path = urlparse(self.path).path
            self._active = path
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
                        setup=True, intro_enabled=False), HTTPStatus.BAD_REQUEST)
                try:
                    app.identity.create_emperor(
                        form.get("username", ""), form.get("display_name", ""),
                        form.get("password", ""), ip=self.ip)
                except IdentityError as exc:
                    return self.send_html(views.auth_page(
                        "Initialisation", "Fonder l'Empire",
                        "Premier lancement : créez le compte EMPEREUR.",
                        "/setup", csrf, error=str(exc), setup=True,
                        intro_enabled=False),
                        HTTPStatus.BAD_REQUEST)
                return self._login(form.get("username", ""),
                                   form.get("password", ""), csrf)
            if path == "/login":
                return self._login(form.get("username", ""),
                                   form.get("password", ""), csrf)
            if path == "/login/totp":
                return self._login_totp(form.get("code", ""), csrf)

            user = self.current_user()
            if user is None:
                return self.redirect("/login")
            if path == "/logout":
                app.identity.logout(self.cookies().get(SESSION_COOKIE, ""), ip=self.ip)
                return self.redirect("/login", (
                    self.cookie(SESSION_COOKIE, "", 0),
                    self.cookie(CSRF_COOKIE, new_token(), 12 * 3600)))
            if user.must_change_password and path != "/account/password":
                return self.redirect("/account")

            emp = app.empire
            try:
                return self._dispatch_post(user, csrf, path, form, emp)
            except IdentityError as exc:
                return self.page(user, csrf, "Erreur",
                                 f"<h1>Action <span class='gold'>refusée</span></h1>"
                                 f"<p class='sub'>{views.esc(str(exc))}</p>"
                                 f"<p><a href='/dashboard'>Retour au tableau de bord</a></p>",
                                 HTTPStatus.BAD_REQUEST)

        def _dispatch_post(self, user, csrf, path, form, emp):
            # -- compte personnel
            if path == "/account/password":
                if form.get("new_password") != form.get("new_password2"):
                    return self._account(user, csrf,
                                         error="Les deux nouveaux mots de passe ne correspondent pas.")
                try:
                    updated = app.identity.change_password(
                        user, form.get("current_password", ""),
                        form.get("new_password", ""),
                        keep_token=self.cookies().get(SESSION_COOKIE, ""),
                        ip=self.ip)
                except IdentityError as exc:
                    return self._account(user, csrf, error=str(exc))
                return self._account(updated, csrf,
                                     notice="Mot de passe modifié. Vos autres sessions ont été fermées.")
            if path == "/account/totp/begin":
                try:
                    setup = app.identity.begin_totp_enrollment(user)
                except IdentityError as exc:
                    return self._account(user, csrf, error=str(exc))
                return self._account(user, csrf, totp_setup=setup)
            if path == "/account/totp/confirm":
                try:
                    codes = app.identity.confirm_totp_enrollment(
                        user, form.get("code", ""), ip=self.ip)
                except IdentityError as exc:
                    return self._account(user, csrf, error=str(exc))
                return self._account(app.identity.get_user(user.id), csrf,
                                     notice="Double authentification activée.",
                                     recovery_codes=codes)
            if path == "/account/totp/disable":
                try:
                    updated = app.identity.disable_totp(
                        user, form.get("password", ""), ip=self.ip)
                except IdentityError as exc:
                    return self._account(user, csrf, error=str(exc))
                return self._account(updated, csrf,
                                     notice="Double authentification désactivée.")

            # -- comptes (EMPEREUR)
            if path == "/users":
                if not user.can("users.create"):
                    return self.forbidden(user)
                try:
                    created = app.identity.create_account(
                        user, form.get("username", ""), form.get("display_name", ""),
                        form.get("password", ""), form.get("role", "AGENT"),
                        ip=self.ip)
                    notice, error = f"Compte {created.username} créé ({created.role}).", ""
                except IdentityError as exc:
                    notice, error = "", str(exc)
                return self.page(user, csrf, "Comptes", views.users_page(
                    user, app.identity.list_users(), csrf, error=error,
                    notice=notice),
                    HTTPStatus.BAD_REQUEST if error else HTTPStatus.OK)
            match = re.fullmatch(r"/users/(\d+)/(revoke|reactivate|reset-password|reset-totp)", path)
            if match:
                target_id, action = int(match.group(1)), match.group(2)
                try:
                    if action in ("revoke", "reactivate"):
                        if not user.can("users.revoke"):
                            return self.forbidden(user)
                        app.identity.set_active(user, target_id,
                                                active=(action == "reactivate"),
                                                ip=self.ip)
                        notice = "Compte mis à jour."
                    elif action == "reset-password":
                        target = app.identity.reset_password(
                            user, target_id, form.get("temporary_password", ""),
                            ip=self.ip)
                        notice = (f"Mot de passe de {target.username} réinitialisé : "
                                  "changement obligatoire à sa prochaine connexion.")
                    else:
                        target = app.identity.reset_totp(user, target_id, ip=self.ip)
                        notice = f"Double authentification de {target.username} réinitialisée."
                except IdentityError as exc:
                    return self.page(user, csrf, "Comptes", views.users_page(
                        user, app.identity.list_users(), csrf, error=str(exc)),
                        HTTPStatus.BAD_REQUEST)
                return self.page(user, csrf, "Comptes", views.users_page(
                    user, app.identity.list_users(), csrf, notice=notice))

            # -- départements
            match = re.fullmatch(r"/departments/(\d+)/edit", path)
            if match:
                if not user.can("departments.manage"):
                    return self.forbidden(user)
                try:
                    emp.update_department(
                        user, int(match.group(1)), form.get("name", ""),
                        form.get("director", ""), form.get("description", ""),
                        form.get("status", ""), ip=self.ip)
                    notice, error = "Département mis à jour.", ""
                except IdentityError as exc:
                    notice, error = "", str(exc)
                return self.page(user, csrf, "Départements", views.departments_page(
                    user, emp.list_departments(user), csrf, error=error,
                    notice=notice, statuses=DEPARTMENT_STATUSES),
                    HTTPStatus.BAD_REQUEST if error else HTTPStatus.OK)

            # -- décisions
            if path == "/decisions/new":
                if not user.can("decisions.manage"):
                    return self.forbidden(user)
                try:
                    decision = emp.create_decision(
                        user, form.get("title", ""), form.get("decision_date", ""),
                        form.get("body", ""), form.get("status", "PROPOSÉ"),
                        form.get("author", ""), ip=self.ip)
                except IdentityError as exc:
                    return self.page(user, csrf, "Nouvelle décision",
                                     views.decision_form(user, csrf, error=str(exc),
                                                         statuses=STATUSES),
                                     HTTPStatus.BAD_REQUEST)
                return self.redirect(f"/decisions/{decision['id']}")
            match = re.fullmatch(r"/decisions/(\d+)/(edit|delete)", path)
            if match:
                if not user.can("decisions.manage"):
                    return self.forbidden(user)
                decision_id = int(match.group(1))
                if match.group(2) == "delete":
                    emp.delete_decision(user, decision_id, ip=self.ip)
                    return self.redirect("/decisions")
                try:
                    emp.update_decision(
                        user, decision_id, form.get("title", ""),
                        form.get("decision_date", ""), form.get("body", ""),
                        form.get("status", "PROPOSÉ"), form.get("author", ""),
                        ip=self.ip)
                except IdentityError as exc:
                    decision = emp.get_decision(user, decision_id)
                    return self.page(user, csrf, "Modifier la décision",
                                     views.decision_form(user, csrf, decision,
                                                         error=str(exc),
                                                         statuses=STATUSES),
                                     HTTPStatus.BAD_REQUEST)
                return self.redirect(f"/decisions/{decision_id}")

            # -- archives
            if path == "/archives/new":
                if not user.can("archives.manage"):
                    return self.forbidden(user)
                try:
                    document = emp.create_document(
                        user, form.get("title", ""), form.get("category", ""),
                        form.get("status", "PROPOSÉ"), form.get("content", ""),
                        ip=self.ip)
                except IdentityError as exc:
                    return self.page(user, csrf, "Nouveau document",
                                     views.document_form(user, csrf, error=str(exc),
                                                         categories=ARCHIVE_CATEGORIES,
                                                         statuses=STATUSES),
                                     HTTPStatus.BAD_REQUEST)
                return self.redirect(f"/archives/{document['id']}")
            match = re.fullmatch(r"/archives/(\d+)/(edit|delete)", path)
            if match:
                if not user.can("archives.manage"):
                    return self.forbidden(user)
                document_id = int(match.group(1))
                if match.group(2) == "delete":
                    emp.delete_document(user, document_id, ip=self.ip)
                    return self.redirect("/archives")
                try:
                    emp.update_document(
                        user, document_id, form.get("title", ""),
                        form.get("category", ""), form.get("status", "PROPOSÉ"),
                        form.get("content", ""), ip=self.ip)
                except IdentityError as exc:
                    document = emp.get_document(user, document_id)
                    return self.page(user, csrf, "Modifier le document",
                                     views.document_form(user, csrf, document,
                                                         error=str(exc),
                                                         categories=ARCHIVE_CATEGORIES,
                                                         statuses=STATUSES),
                                     HTTPStatus.BAD_REQUEST)
                return self.redirect(f"/archives/{document_id}")

            # -- personnel
            if path == "/personnel/new":
                if not user.can("personnel.manage"):
                    return self.forbidden(user)
                try:
                    emp.create_person(
                        user, form.get("name", ""), form.get("function", ""),
                        form.get("department_id", ""), form.get("rank", "Agent impérial"),
                        form.get("status", "Actif"), form.get("notes", ""), ip=self.ip)
                except IdentityError as exc:
                    return self.page(user, csrf, "Nouvelle fiche", views.person_form(
                        user, csrf, emp.list_departments(user), error=str(exc),
                        ranks=RANKS, statuses=PERSONNEL_STATUSES),
                        HTTPStatus.BAD_REQUEST)
                return self.redirect("/personnel")
            match = re.fullmatch(r"/personnel/(\d+)/(edit|delete)", path)
            if match:
                if not user.can("personnel.manage"):
                    return self.forbidden(user)
                person_id = int(match.group(1))
                if match.group(2) == "delete":
                    emp.delete_person(user, person_id, ip=self.ip)
                    return self.redirect("/personnel")
                try:
                    emp.update_person(
                        user, person_id, form.get("name", ""),
                        form.get("function", ""), form.get("department_id", ""),
                        form.get("rank", "Agent impérial"),
                        form.get("status", "Actif"), form.get("notes", ""), ip=self.ip)
                except IdentityError as exc:
                    person = emp.get_person(user, person_id)
                    return self.page(user, csrf, "Modifier la fiche", views.person_form(
                        user, csrf, emp.list_departments(user), person,
                        error=str(exc), ranks=RANKS, statuses=PERSONNEL_STATUSES),
                        HTTPStatus.BAD_REQUEST)
                return self.redirect("/personnel")

            # -- préférence d'intro
            if path == "/account/intro":
                enabled = form.get("intro_enabled") == "1"
                updated = app.identity.set_intro_preference(user, enabled,
                                                            ip=self.ip)
                return self.page(
                    updated, csrf, "Mon compte",
                    views.account_page(
                        updated, csrf,
                        notice="Intro cinématique "
                               + ("activée." if enabled else "désactivée."),
                        recovery_remaining=app.identity.recovery_codes_remaining(user.id)),
                    cookies=(self.cookie(INTRO_COOKIE,
                                         "on" if enabled else "off",
                                         365 * 24 * 3600),))

            # -- Ordinateur Impérial 7874 (chat)
            if path == "/chat/message":
                if not user.can("chat.view"):
                    return self.send_json(
                        {"error": "Votre rôle ne vous autorise pas cette "
                                  "conversation."}, HTTPStatus.FORBIDDEN)
                try:
                    result = app.assistant.ask(
                        user, form.get("message", ""),
                        stats=self.chat_stats(user), ip=self.ip)
                except AssistantError as exc:
                    return self.send_json({"error": str(exc)},
                                          HTTPStatus.BAD_REQUEST)
                return self.send_json(result)
            if path == "/chat":
                if not user.can("chat.view"):
                    return self.forbidden(user)
                try:
                    app.assistant.ask(user, form.get("message", ""),
                                      stats=self.chat_stats(user), ip=self.ip)
                except AssistantError as exc:
                    return self.page(user, csrf, "Parler à 7874",
                                     views.chat_page(
                                         user, csrf,
                                         app.assistant.history(user),
                                         app.assistant.probe(),
                                         error=str(exc)),
                                     HTTPStatus.BAD_REQUEST)
                return self.redirect("/chat")
            if path == "/chat/clear":
                if not user.can("chat.view"):
                    return self.forbidden(user)
                app.assistant.clear_history(user, ip=self.ip)
                return self.redirect("/chat")

            # -- paramètres de la liaison (EMPEREUR)
            if path == "/settings":
                if not user.can("settings.manage"):
                    return self.forbidden(user)
                try:
                    settings = app.assistant.update_settings(
                        user, form.get("ollama_url", ""),
                        form.get("ollama_model", ""), ip=self.ip)
                    notice, error = "Paramètres enregistrés.", ""
                except AssistantError as exc:
                    settings = app.assistant.settings()
                    notice, error = "", str(exc)
                return self.page(user, csrf, "Paramètres", views.settings_page(
                    user, csrf, settings, app.assistant.probe(),
                    error=error, notice=notice),
                    HTTPStatus.BAD_REQUEST if error else HTTPStatus.OK)

            # -- sauvegarde (EMPEREUR)
            if path == "/system/backup":
                if not user.can("backup.export"):
                    return self.forbidden(user)
                data = app.db.export_bytes()
                app.db.audit("systeme.sauvegarde_exportee", user.id, user.username,
                             f"Sauvegarde de la base exportée ({len(data)} octets).",
                             self.ip)
                stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header(
                    "Content-Disposition",
                    f'attachment; filename="imperium-os-sauvegarde-{stamp}.db"')
                self.send_header("Content-Length", str(len(data)))
                self._security_headers()
                self.end_headers()
                self.wfile.write(data)
                return

            return self.not_found(user, csrf)

        def _account(self, user, csrf, error="", notice="", totp_setup=None,
                     recovery_codes=None):
            status = HTTPStatus.BAD_REQUEST if error else HTTPStatus.OK
            return self.page(user, csrf, "Mon compte", views.account_page(
                user, csrf, error=error, notice=notice,
                recovery_remaining=app.identity.recovery_codes_remaining(user.id),
                totp_setup=totp_setup, recovery_codes=recovery_codes), status)

        def _session_cookies(self, token: str, user=None):
            intro = "on" if (user is None or user.intro_enabled) else "off"
            return (self.cookie(SESSION_COOKIE, token, 12 * 3600),
                    self.cookie(CSRF_COOKIE, new_token(), 12 * 3600),
                    self.cookie(CHALLENGE_COOKIE, "", 0),
                    self.cookie(INTRO_COOKIE, intro, 365 * 24 * 3600))

        def _login(self, username: str, password: str, csrf: str = ""):
            csrf = csrf or self.cookies().get(CSRF_COOKIE, "")
            try:
                result = app.identity.begin_login(
                    username, password, ip=self.ip,
                    user_agent=self.headers.get("User-Agent", ""))
            except IdentityError as exc:
                return self.send_html(views.auth_page(
                    "Connexion", "Connexion impériale",
                    "Identifiez-vous pour entrer dans l'Empire.",
                    "/login", csrf, error=str(exc), intro_enabled=False),
                    HTTPStatus.UNAUTHORIZED)
            if result["status"] == "totp":
                return self.redirect("/login/totp", (
                    self.cookie(CHALLENGE_COOKIE, result["challenge"], 300),
                    self.cookie(CSRF_COOKIE, new_token(), 12 * 3600)))
            destination = "/account" if result["user"].must_change_password else "/dashboard"
            return self.redirect(destination,
                                 self._session_cookies(result["token"],
                                                       result["user"]))

        def _login_totp(self, code: str, csrf: str):
            challenge = self.cookies().get(CHALLENGE_COOKIE, "")
            try:
                user, token = app.identity.complete_totp_login(
                    challenge, code, ip=self.ip,
                    user_agent=self.headers.get("User-Agent", ""))
            except IdentityError as exc:
                return self.send_html(views.totp_login_page(csrf, error=str(exc)),
                                      HTTPStatus.UNAUTHORIZED)
            destination = "/account" if user.must_change_password else "/dashboard"
            return self.redirect(destination, self._session_cookies(token, user))

    return Handler


def serve(host: str, port: int, db_path: str) -> ThreadingHTTPServer:
    app = Application(db_path)
    return ThreadingHTTPServer((host, port), make_handler(app))
