"""Serveur web IMPERIUM OS — http.server de la bibliothèque standard.

Point d'entrée unique : contrôle de l'hôte, session, mode siège,
maintenance, puis routage. Les générations (web30…web80, web3d)
reçoivent la requête déjà authentifiée et, pour les POST, le CSRF
déjà vérifié ; chacune revérifie ses permissions et retourne False
si la route n'est pas la sienne. CSP à nonce par réponse, sans
unsafe-inline, appliquée à toutes les réponses par Handler.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import struct
import sys
import threading
import zlib
from datetime import datetime, timezone
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import (__version__, guide, views, views25, views80_intro,
               views_security, web3d, web30, web50, web55, web60,
               web65, web70, web75, web80, web100, web101)
from .security_audit import run_security_audit
from .empire30 import V3Service
from .empire50 import V5Service
from .assistant import AssistantError, AssistantService
from .control import ControlError, ControlService
from .db import SCHEMA_VERSION, Database
from .identity import IdentityError, IdentityService
from .modules import (ARCHIVE_CATEGORIES, DEPARTMENT_STATUSES,
                      PERSONNEL_STATUSES, RANKS, STATUSES, EmpireService)
from .hardening60 import (host_allowed, parse_content_length,
                          safe_disposition_filename)
from .security import (apply_csp_nonce, new_csp_nonce, new_token,
                       security_headers, tokens_match)

SESSION_COOKIE = "imperium_session"
VAULT_COOKIE = "imperium_vault"
CSRF_COOKIE = "imperium_csrf"
CHALLENGE_COOKIE = "imperium_challenge"
INTRO_COOKIE = "imperium_intro"  # "off" = intro désactivée (préférence compte)
MAX_BODY = 10 * 1024 * 1024


def _page_param(query) -> int:
    """Paramètre ?page= borné pour les listes paginées (V5.5)."""
    try:
        return min(100000, max(1, int((query or {}).get("page") or 1)))
    except (TypeError, ValueError):
        return 1


def _fiche_actions(app, user, csrf, kind, ids):
    """Boutons favori/commentaire V6 pour une ancienne fiche :
    {id: html}, vide si le service V6 est indisponible (jamais
    d'erreur 500 pour un bouton)."""
    try:
        service = web60.get_service(app)
        states = service.fiche_states(user, kind, ids)
    except Exception:
        return {}
    return {ref: web60.views60.fiche_actions_html(csrf, kind, ref,
                                                  state)
            for ref, state in states.items()}


_ICON_CACHE: dict[int, bytes] = {}


def _png_icon(size: int) -> bytes:
    """Icône PWA PNG générée en bibliothèque standard (losange doré),
    mise en cache : le calcul pixel par pixel ne se fait qu'une fois."""
    if size in _ICON_CACHE:
        return _ICON_CACHE[size]
    data = _png_icon_compute(size)
    _ICON_CACHE[size] = data
    return data


def _png_icon_compute(size: int) -> bytes:
    bg = (11, 12, 20)
    gold = (212, 175, 55)
    rows = []
    center = size / 2
    radius = size * 0.34
    thickness = max(3, size // 42)
    for y in range(size):
        row = bytearray(b"\x00")
        for x in range(size):
            dist = abs(x - center) + abs(y - center)
            crown = (center - radius * 0.45 < x < center + radius * 0.45
                     and center - radius * 0.1 < y < center + radius * 0.35
                     and abs(x - center) < radius * 0.45 - abs(y - center) * 0.4)
            pixel = gold if abs(dist - radius) <= thickness or crown else bg
            row.extend(pixel)
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        """Un bloc PNG : longueur, type, données, somme de contrôle."""
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class Application:
    """Application complète : base, services de toutes les générations,
    ordonnanceur."""
    def __init__(self, db_path: str):
        # Restauration préparée (v3.0) : appliquée au démarrage, copie de
        # sécurité de l'ancienne base conservée à côté.
        if db_path != ":memory:":
            from pathlib import Path as _Path
            pending = _Path(db_path).parent / "imperium.db.restore-pending"
            if pending.is_file():
                # Validation AVANT bascule (audit robustesse V5) : une
                # sauvegarde corrompue ne doit jamais bricker le démarrage.
                valid = False
                try:
                    import sqlite3 as _sq
                    probe = _sq.connect(f"file:{pending}?mode=ro", uri=True)
                    try:
                        integrity = probe.execute(
                            "PRAGMA integrity_check").fetchone()[0]
                        version = probe.execute(
                            "PRAGMA user_version").fetchone()[0]
                        tables = probe.execute(
                            "SELECT COUNT(*) FROM sqlite_master"
                            " WHERE type='table' AND name='users'"
                        ).fetchone()[0]
                        # Schéma courant accepté (v11 en V7.5) ; une
                        # base d'un schéma futur reste refusée.
                        valid = (integrity == "ok" and tables == 1
                                 and version <= SCHEMA_VERSION)
                    finally:
                        probe.close()
                except Exception:
                    valid = False
                stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
                current = _Path(db_path)
                if valid:
                    if current.is_file():
                        current.replace(current.with_name(
                            f"imperium-avant-restauration-{stamp}.db"))
                    # WAL/SHM de l'ancienne base : jamais rejoués sur la
                    # base restaurée.
                    for suffix in ("-wal", "-shm"):
                        try:
                            _Path(str(current) + suffix).unlink()
                        except OSError:
                            pass
                    pending.replace(current)
                else:
                    # Rejetée et conservée pour examen, base actuelle intacte.
                    pending.replace(pending.with_name(
                        f"restauration-refusee-{stamp}.db"))
        self.db = Database(db_path)
        self.identity = IdentityService(self.db)
        self.empire = EmpireService(self.db)
        self.assistant = AssistantService(self.db)
        self.control = ControlService(self.db, self.empire)
        self.v3 = V3Service(self.db, self.empire, self.control, self.assistant)
        self.v5 = V5Service(self.db)
        web55.register(self)
        from .empire55 import migrate_v7 as _migrate_v7
        _migrate_v7(self.db)  # schéma v7 (tables v55_*), sans perte
        web60.register(self)
        from .empire60 import migrate_v8 as _migrate_v8
        _migrate_v8(self.db)  # schéma v8 (tables v60_*), sans perte
        web65.register(self)  # schéma v9 additif (tables v65_*), sans perte
        web3d.register(self)
        web70.register(self)  # schéma v10 additif (tables v70_*)
        web75.register(self)  # schéma v11 additif (tables v75_*)
        web80.register(self)  # V8.0 : schéma v12, admin, graphique
        web100.register(self)  # V10.0 finale : schéma v13, centre final
        web101.register(self)  # V10 Édition souveraine : schéma v14, vie courante
        from .empire70 import build_scheduler as _build_scheduler
        self.scheduler = _build_scheduler(self.db)
        # V7.5 : maintenance notifications horaire sur l'ordonnanceur
        # V7 (mécanisme register_job existant, idempotence par
        # créneau horaire en base) : libère les notifications
        # différées échues et génère les résumés quotidiens dus.
        # Enregistré ici plutôt que dans empire70.build_scheduler
        # pour ne pas coupler le domaine V7 au domaine V7.5 ; le
        # démarrage/arrêt reste celui du serveur (__main__).
        def _notifications_v75_job():
            result = self.v75.notification_maintenance()
            return (f"{result['released']} notification(s) différée(s) "
                    f"libérée(s), {result['digests']} résumé(s) "
                    "quotidien(s) généré(s).")
        self.scheduler.register_job(
            "notifications-v75", 3600, _notifications_v75_job,
            lambda now: now.strftime("%Y-%m-%dT%H"))
        # V8 : relevé horaire des métriques de santé (échantillon
        # interne sans utilisateur, rétention propre bornée).
        def _metriques_v80_job():
            self.v80_admin.record_sample()
            return "Échantillon de métriques de santé V8 relevé."
        self.scheduler.register_job(
            "metriques-v80", 3600, _metriques_v80_job,
            lambda now: now.strftime("%Y-%m-%dT%H"))
        self.db_path = db_path


def make_handler(app: Application):
    """Fabrique la classe Handler liée à cette application (une par serveur).
    Fabrique la classe Handler liée à cette application (une par serveur)."""
    class Handler(BaseHTTPRequestHandler):
        """Traitement HTTP d'une connexion : gardes, routage, réponses."""
        server_version = f"IMPERIUM-OS/{__version__}"
        protocol_version = "HTTP/1.1"
        timeout = 120  # anti-slowloris : une requête ne pend pas éternellement

        def log_message(self, fmt, *args):  # silence : l'audit fait foi
            """Silence les journaux HTTP : le journal d'audit fait foi."""
            pass

        @property
        def ip(self) -> str:
            """Adresse IP du client, ou chaîne vide si elle est inconnue."""
            return self.client_address[0] if self.client_address else ""

        def cookies(self) -> dict:
            """Cookies de la requête sous forme de dictionnaire (vide si
            illisibles)."""
            jar = SimpleCookie()
            try:
                jar.load(self.headers.get("Cookie", ""))
            except Exception:
                return {}
            return {k: morsel.value for k, morsel in jar.items()}

        def current_user(self):
            """Utilisateur de la session en cours, ou None si non connecté."""
            return app.identity.user_for_token(self.cookies().get(SESSION_COOKIE, ""))

        def csrf_token(self) -> tuple[str, bool]:
            """Jeton CSRF du cookie, ou un nouveau jeton à poser (second
            élément True)."""
            token = self.cookies().get(CSRF_COOKIE, "")
            return (token, False) if token else (new_token(), True)

        def handle_one_request(self):
            """Traite une requête en réinitialisant l'état propre à chaque
            réponse."""
            # V7 (défaut corrigé) : l'instance Handler vit le temps de
            # la connexion keep-alive, pas d'une requête. Sans cette
            # réinitialisation, _security_headers_sent survivait d'une
            # requête à l'autre et seule la première réponse de la
            # connexion portait CSP et en-têtes de sécurité.
            self._security_headers_sent = set()
            self._csp_nonce = None
            super().handle_one_request()

        def _security_headers(self):
            # V6.5/V7 : en-têtes resserrés (voir
            # security.security_headers : CSP à nonce par réponse
            # pour le HTML, script/style à 'none' sinon, aucune
            # source externe, object/frame/base/form verrouillés,
            # COOP/COEP/CORP, Permissions-Policy fermée, no-store ;
            # HSTS uniquement sous TLS réel). Émis sur HTML, JSON,
            # redirections, erreurs, santé, téléchargements et
            # flux — tous les chemins passent par ici.
            is_tls = type(getattr(self, "connection", None)).__name__ \
                == "SSLSocket"
            sent = getattr(self, "_security_headers_sent", None)
            if sent is None:
                sent = self._security_headers_sent = set()
            nonce = getattr(self, "_csp_nonce", None)
            for name, value in security_headers(is_tls, nonce).items():
                if name in sent:
                    continue  # jamais de doublon (ex. Cache-Control flux)
                sent.add(name)
                self.send_header(name, value)

        def _write(self, data: bytes) -> None:
            """Écrit la réponse ; un navigateur qui abandonne (rafraîchissement,
            fermeture, WinError 10053) ne doit jamais produire de traceback."""
            try:
                self.wfile.write(data)
            except (ConnectionAbortedError, BrokenPipeError,
                    ConnectionResetError, TimeoutError):
                self.close_connection = True

        def _maybe_gzip(self, data: bytes) -> tuple[bytes, bool]:
            if len(data) > 2048 and "gzip" in (
                    self.headers.get("Accept-Encoding") or ""):
                return gzip.compress(data, compresslevel=6), True
            return data, False

        def send_html(self, body: str, status=HTTPStatus.OK, extra_cookies=()):
            """Envoie une page HTML avec nonce CSP neuf et en-têtes de
            sécurité."""
            # V7/V8 : nonce CSP par réponse. Depuis V8 (D1), seul le
            # marqueur serveur nonce="__IMPERIUM_CSP_NONCE__" est
            # remplacé ; une balise injectée reste sans nonce et
            # bloquée par la CSP (voir security.apply_csp_nonce).
            self._csp_nonce = new_csp_nonce()
            body = apply_csp_nonce(body, self._csp_nonce)
            data, gzipped = self._maybe_gzip(body.encode("utf-8"))
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            if gzipped:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(data)))
            self._security_headers()
            for cookie in extra_cookies:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self._write(data)

        def redirect(self, location: str, extra_cookies=()):
            """Redirige (303) vers une adresse interne, sans corps de réponse.
            Redirige (303) vers une adresse interne, sans corps de réponse."""
            self.send_response(HTTPStatus.SEE_OTHER)
            # V6 : jamais de CR/LF dans un en-tête (injection d'en-têtes).
            self.send_header("Location", str(location).replace(
                "\r", "").replace("\n", ""))
            self.send_header("Content-Length", "0")
            self._security_headers()
            for cookie in extra_cookies:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()

        def cookie(self, name: str, value: str, max_age: int) -> str:
            """Fabrique un cookie HttpOnly SameSite=Lax (Secure sous TLS)."""
            # V6 : Secure dès que la connexion est TLS (la session ne
            # doit jamais repartir en HTTP clair après un passage HTTPS).
            secure = "; Secure" if type(
                getattr(self, "connection", None)).__name__ == "SSLSocket" \
                else ""
            return (f"{name}={value}; Path=/; Max-Age={max_age}; "
                    f"HttpOnly; SameSite=Lax{secure}")

        def _content_length(self) -> int:
            # V6 : strict — doublons divergents, signe, underscore ou
            # Transfer-Encoding (non géré) = -1, connexion fermée par
            # l'appelant plutôt que désynchronisée en keep-alive.
            if self.headers.get("Transfer-Encoding"):
                return -1
            return parse_content_length(
                self.headers.get_all("Content-Length") or [])

        def _host_ok(self) -> bool:
            """Anti DNS-rebinding : loopback, IP privées, localhost,
            .local (IPv6 [::1]:port compris, V6)."""
            return host_allowed(self.headers.get("Host") or "")

        def form(self) -> dict:
            """Lit le corps urlencoded en dictionnaire (vide si trop gros ou
            invalide)."""
            length = self._content_length()
            if length < 0 or length > MAX_BODY:
                # Corps non consommé : fermer pour ne pas désynchroniser
                # le keep-alive HTTP/1.1 (audit robustesse V5).
                self.close_connection = True
                return {}
            if length == 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8", "replace")
            return {k: v[0] for k, v in parse_qs(raw, max_num_fields=1000).items()}

        def check_csrf(self, form: dict) -> bool:
            """Vrai si le jeton CSRF du formulaire correspond au cookie."""
            return tokens_match(form.get("csrf", ""),
                                self.cookies().get(CSRF_COOKIE, ""))

        def page(self, user, csrf, title, body, status=HTTPStatus.OK, cookies=()):
            """Envoie une page complète dans le layout impérial (navigation,
            thème)."""
            active = getattr(self, "_active", "")
            for prefix in ("/dashboard", "/chat", "/globe", "/chronology",
                           "/departments", "/decisions", "/archives",
                           "/personnel", "/nominations", "/official",
                           "/polls", "/search", "/notifications", "/vault",
                           "/users", "/audit", "/system", "/api-keys",
                           "/overdrive", "/settings", "/account", "/v5", "/goals",
                           "/maintenance", "/calendar", "/stats",
                           "/automations", "/quality", "/focus", "/wall",
                           "/fulltext", "/v55", "/v60", "/install-guide",
                           "/v80"):
                if active == prefix or active.startswith(prefix + "/"):
                    active = prefix
                    break
            unread = app.control.unread_count(user) if user else 0
            return self.send_html(
                views.layout(title, body, user, csrf, active=active,
                             unread=unread,
                             theme_css=(app.v55.theme_css_global(user)
                                        if user else "")),
                status, cookies)

        def send_json(self, payload: dict, status=HTTPStatus.OK):
            """Envoie un objet JSON avec les en-têtes de sécurité."""
            data, gzipped = self._maybe_gzip(
                json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if gzipped:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(data)))
            self._security_headers()
            self.end_headers()
            self._write(data)

        def intro_enabled(self) -> bool:
            """Vrai sauf si le cookie dit que l'intro cinématique est
            désactivée."""
            return self.cookies().get(INTRO_COOKIE, "") != "off"

        def chat_stats(self, user) -> dict:
            """Compteurs transmis à 7874 pour situer la conversation."""
            return {**app.identity.stats(), **app.empire.stats(user)}

        def _ask7874(self, user, message: str) -> dict:
            """Chat v3.0 : mémoire unifiée sourcée + action préparée éventuelle.

            Même base de connaissance que le Pont Impérial : mêmes
            informations ici et côté Ordinateur Impérial externe, sources
            citées. Une demande d'action est préparée, jamais exécutée
            sans validation impériale (/actions).
            """
            context, sources = app.v3.knowledge_context(user, message)
            result = app.assistant.ask(
                user, message, stats=self.chat_stats(user), ip=self.ip,
                knowledge=context, sources=sources)
            if sources:
                result["reply"] += "\n\nSources (mémoire unifiée) : " + "; ".join(
                    f"{s['kind']} « {s['title']} » [{s['status']}, {s['date']}]"
                    for s in sources)
            proposed = app.v3.propose_from_chat(user, message, ip=self.ip)
            if proposed:
                result["reply"] += (
                    f"\n\nAction préparée n° {proposed['id']} "
                    f"({proposed['kind']} : {proposed['title']}) : elle attend "
                    "votre validation dans Actions préparées — rien n'est "
                    "exécuté sans votre feu vert, Votre Majesté.")
                result["action_prepared"] = proposed
            return result

        def forbidden(self, user=None):
            """Page « Accès refusé » (403) pour un rôle sans la permission."""
            csrf, _ = self.csrf_token()
            return self.page(
                user, csrf, "Accès refusé",
                views.error_page(
                    "Accès <span class='gold'>refusé</span>",
                    "Votre rôle ne vous autorise pas cette action. "
                    "Sa Majesté veille, et l'audit aussi."),
                HTTPStatus.FORBIDDEN)

        def not_found(self, user, csrf, cookies=()):
            """Page « Introuvable » (404) pour une route inconnue."""
            return self.page(
                user, csrf, "Introuvable",
                views.error_page(
                    "404 — <span class='gold'>territoire inconnu</span>",
                    "Cette page n'existe pas dans l'Empire. Les archives "
                    "n'en gardent aucune trace."),
                HTTPStatus.NOT_FOUND, cookies)

        # -- PWA / fichiers publics v2.5 ---------------------------------------
        def send_bytes(self, data: bytes, content_type: str,
                       status=HTTPStatus.OK, disposition: str = ""):
            """Envoie des octets (téléchargement, icône…) avec nom de fichier
            assaini."""
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            if disposition:
                safe = disposition.replace("\r", "").replace("\n", "")
                # V6 : nom de fichier assaini (guillemets/; retirés).
                safe = re.sub(
                    r'filename="[^"]*"',
                    'filename="%s"' % safe_disposition_filename(
                        (re.search(r'filename="([^"]*)"', safe)
                         or [None, "fichier"])[1]
                        if re.search(r'filename="([^"]*)"', safe)
                        else "fichier"), safe)
                self.send_header("Content-Disposition", safe)
            self.send_header("Content-Length", str(len(data)))
            self._security_headers()
            self.end_headers()
            self._write(data)

        def _public_file(self, path: str) -> bool:
            if path == "/manifest.webmanifest":
                manifest = {
                    "name": "IMPERIUM OS — Salle de Contrôle Impériale",
                    "short_name": "IMPERIUM OS",
                    "description": "Environnement informatique impérial, "
                                   "Ordinateur Impérial 7874.",
                    "lang": "fr", "start_url": "/dashboard",
                    "scope": "/", "display": "standalone",
                    "background_color": "#06070c",
                    "theme_color": "#0b0c14",
                    "icons": [
                        {"src": "/icon-192.png", "sizes": "192x192",
                         "type": "image/png", "purpose": "any"},
                        {"src": "/icon-512.png", "sizes": "512x512",
                         "type": "image/png", "purpose": "any"},
                        {"src": "/icon.svg", "sizes": "any",
                         "type": "image/svg+xml", "purpose": "any"},
                    ],
                }
                self.send_bytes(
                    json.dumps(manifest, ensure_ascii=False).encode(),
                    "application/manifest+json; charset=utf-8")
                return True
            if path == "/sw.js":
                # Hors-ligne impérial uniquement : aucune donnée authentifiée
                # n'est mise en cache (réseau d'abord, repli /offline).
                sw = (
                    "const CACHE='imperium-os-v10';"
                    "const SHELL=['/offline','/icon.svg','/icon-192.png',"
                    "'/icon-512.png','/manifest.webmanifest'];"
                    "self.addEventListener('install',e=>{"
                    "e.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL))"
                    ".then(()=>self.skipWaiting()));});"
                    "self.addEventListener('activate',e=>{"
                    "e.waitUntil(caches.keys().then(keys=>Promise.all("
                    "keys.filter(k=>k!==CACHE).map(k=>caches.delete(k))))"
                    ".then(()=>self.clients.claim()));});"
                    "self.addEventListener('fetch',e=>{"
                    "if(e.request.method!=='GET')return;"
                    "e.respondWith(fetch(e.request).catch(()=>"
                    "caches.match(e.request).then(r=>r||"
                    "(e.request.mode==='navigate'"
                    "?caches.match('/offline'):Response.error()))));});"
                )
                self.send_bytes(sw.encode(),
                                "text/javascript; charset=utf-8")
                return True
            if path == "/icon.svg":
                svg = ("<svg xmlns='http://www.w3.org/2000/svg' "
                       "viewBox='0 0 120 120'>"
                       "<rect width='120' height='120' rx='24' fill='#0b0c14'/>"
                       "<rect x='30' y='30' width='60' height='60' fill='none' "
                       "stroke='#d4af37' stroke-width='5' "
                       "transform='rotate(45 60 60)'/>"
                       "<path d='M42 68 L46 50 L55 60 L60 46 L65 60 L74 50 "
                       "L78 68 Z' fill='#d4af37'/></svg>")
                self.send_bytes(svg.encode(), "image/svg+xml")
                return True
            match = re.fullmatch(r"/icon-(192|512)\.png", path)
            if match:
                self.send_bytes(_png_icon(int(match.group(1))), "image/png")
                return True
            return False

        # -- API impériale -------------------------------------------------------
        def _api_actor(self):
            """Pseudo-acteur API : permissions de lecture/écriture limitées.

            Les écritures API passent par un compte système EMPEREUR pour
            l'audit métier, mais seuls les scopes de la clé ouvrent les
            endpoints ; l'audit API nomme la clé utilisée.
            """
            emperor = next((u for u in app.identity.list_users()
                            if u.role == "EMPEREUR"), None)
            return emperor

        def _api(self, method: str, path: str) -> bool:
            if not path.startswith("/api/v1/"):
                return False
            auth = self.headers.get("Authorization", "")
            raw_key = auth[7:].strip() if auth.startswith("Bearer ") else ""
            routes = {
                ("GET", "/api/v1/etat"): "read",
                ("GET", "/api/v1/departements"): "read",
                ("GET", "/api/v1/decisions"): "read",
                ("GET", "/api/v1/personnel"): "read",
                ("POST", "/api/v1/decisions"): "write:decisions",
                ("POST", "/api/v1/personnel"): "write:personnel",
            }
            scope = routes.get((method, path))
            if scope is None:
                self.send_json({"error": "Endpoint API inconnu."},
                               HTTPStatus.NOT_FOUND)
                return True
            try:
                key = app.control.authenticate_api_key(raw_key, scope,
                                                       ip=self.ip)
            except ControlError as exc:
                status = (HTTPStatus.TOO_MANY_REQUESTS
                          if "Limite" in str(exc) else HTTPStatus.FORBIDDEN)
                self.send_json({"error": str(exc)}, status)
                return True
            if app.v3.siege_active():
                self.send_json({"error": "Mode siège : API suspendue."},
                               HTTPStatus.FORBIDDEN)
                return True
            actor = self._api_actor()
            if actor is None:
                self.send_json({"error": "Empire non initialisé."},
                               HTTPStatus.SERVICE_UNAVAILABLE)
                return True
            app.db.audit("api.appel", actor.id, f"api:{key['name']}",
                         f"{method} {path} (scope {scope}).", self.ip)
            try:
                if path == "/api/v1/etat":
                    state = app.control.control_state(actor)
                    # Vue API expurgée : ni audit détaillé, ni sessions.
                    state.pop("evenements", None)
                    state.pop("sessions", None)
                    self.send_json({"version": __version__, **state})
                elif path == "/api/v1/departements":
                    self.send_json({"departements": [
                        dict(d) for d in app.empire.list_departments(actor)]})
                elif path == "/api/v1/decisions" and method == "GET":
                    self.send_json({"decisions": [
                        dict(d) for d in app.empire.list_decisions(actor)]})
                elif path == "/api/v1/personnel" and method == "GET":
                    people = []
                    for person in app.empire.list_personnel(actor):
                        entry = dict(person)
                        entry.pop("notes", None)  # notes internes hors API
                        people.append(entry)
                    self.send_json({"personnel": people})
                elif path == "/api/v1/decisions":
                    payload = self._json_body()
                    decision = app.empire.create_decision(
                        actor, payload.get("title", ""),
                        payload.get("decision_date", ""),
                        payload.get("body", ""),
                        payload.get("status", "PROPOSÉ"),
                        f"API {key['name']}",  # auteur forcé, jamais usurpable
                        ip=self.ip)
                    self.send_json({"decision": dict(decision)},
                                   HTTPStatus.CREATED)
                elif path == "/api/v1/personnel":
                    payload = self._json_body()
                    person = app.empire.create_person(
                        actor, payload.get("name", ""),
                        payload.get("function", ""),
                        payload.get("department_id", ""),
                        payload.get("rank", "Agent impérial"),
                        payload.get("status", "Actif"),
                        payload.get("notes", ""), ip=self.ip)
                    self.send_json({"personnel": dict(person)},
                                   HTTPStatus.CREATED)
            except IdentityError as exc:
                self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return True

        def _json_body(self) -> dict:
            length = self._content_length()
            if length < 0 or length > MAX_BODY:
                self.close_connection = True  # corps non consommé (V6)
                return {}
            if length == 0:
                return {}
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError, RecursionError):
                return {}
            return data if isinstance(data, dict) else {}

        # -- GET ---------------------------------------------------------------

        def _server_error(self, exc):
            """V5 : une exception ne coupe plus la connexion en silence.
            Page d'erreur propre, détail journalisé dans l'audit (sans
            données sensibles), code 500 honnête."""
            try:
                app.db.audit("systeme.erreur_500", None, "",
                             f"{type(exc).__name__}: {str(exc)[:300]}", self.ip)
            except Exception:
                pass
            try:
                self.send_html(
                    views.layout(
                        "Erreur interne",
                        "<h1>Incident <span class='gold'>interne</span></h1>"
                        "<p class='sub'>7874 a rencontré une erreur inattendue. "
                        "Elle est journalisée ; vos données sont intactes. "
                        "Rechargez la page, ou consultez Qualité et intégrité "
                        "si le problème persiste.</p>"
                        "<p><a href='/dashboard'>Retour à la salle de contrôle</a></p>"),
                    HTTPStatus.INTERNAL_SERVER_ERROR)
            except Exception:
                self.close_connection = True

        def _chat_stream(self, user, form):
            """Flux NDJSON du chat (POST uniquement, V6).

            Avant : le bloc vivait dans le GET en référençant un ``form``
            inexistant (500) et le POST du navigateur tombait en 404 —
            le chat en flux ne pouvait pas fonctionner."""
            if not user.can("chat.view"):
                return self.send_json(
                    {"error": "Votre rôle ne vous autorise pas cette "
                              "conversation."}, HTTPStatus.FORBIDDEN)
            # Flux NDJSON en chunked : la réponse de 7874 s'écrit en
            # direct dans le navigateur (V5).
            context, sources = app.v3.knowledge_context(
                user, form.get("message", ""))
            try:
                events = app.assistant.ask_stream(
                    user, form.get("message", ""),
                    stats=self.chat_stats(user), ip=self.ip,
                    knowledge=context, sources=sources)
                first = next(events, None)
            except AssistantError as exc:
                return self.send_json({"error": str(exc)},
                                      HTTPStatus.BAD_REQUEST)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type",
                             "application/x-ndjson; charset=utf-8")
            self.send_header("Transfer-Encoding", "chunked")
            self._security_headers()  # inclut Cache-Control: no-store
            self.end_headers()

            def emit(event):
                """Écrit un événement NDJSON en chunked et le pousse."""
                line = (json.dumps(event, ensure_ascii=False)
                        + "\n").encode("utf-8")
                self.wfile.write(b"%x\r\n" % len(line) + line + b"\r\n")
                self.wfile.flush()

            try:
                pending = first
                while pending is not None:
                    event = pending
                    if event.get("type") == "done" and sources:
                        suffix = ("\n\nSources (mémoire unifiée) : "
                                  + "; ".join(
                                      f"{x['kind']} « {x['title']} » "
                                      f"[{x['status']}, {x['date']}]"
                                      for x in sources))
                        emit({"type": "delta", "text": suffix})
                        event = dict(event)
                        event["reply"] = event.get("reply", "") + suffix
                    emit(event)
                    pending = next(events, None)
            except (BrokenPipeError, ConnectionResetError,
                    ConnectionAbortedError):
                return
            finally:
                # Navigateur parti ou flux fini : fermer le générateur
                # libère le créneau de génération de 7874 sans attendre
                # le ramasse-miettes.
                events.close()
            try:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError,
                    ConnectionAbortedError):
                pass
            return

        def send_error(self, code, message=None, explain=None):
            """Erreur HTTP propre avec en-têtes de sécurité (405 si méthode
            inconnue)."""
            # V6 : méthode inconnue (BREW…) = 405 propre, pas le 501
            # par défaut sans en-têtes de sécurité ni contrôle Host.
            if code == HTTPStatus.NOT_IMPLEMENTED:
                return self._method_not_allowed()
            self.close_connection = True
            try:
                body = (f"<!DOCTYPE html><html lang='fr'><head>"
                        f"<meta charset='utf-8'>"
                        f"<meta name='viewport' content='width=device-width, initial-scale=1'>"
                        f"<title>{int(code)} — IMPERIUM OS</title>"
                        f"</head><body><h1>{int(code)} — requête "
                        f"refusée</h1></body></html>").encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type",
                                 "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self._security_headers()
                self.end_headers()
                if getattr(self, "command", "") != "HEAD":
                    self._write(body)
            except Exception:
                self.close_connection = True

        def _method_not_allowed(self):
            self.close_connection = True
            if not self._host_ok():
                return self.send_html(
                    views.layout("Hôte refusé", "<h1>Hôte refusé</h1>"),
                    HTTPStatus.FORBIDDEN)
            self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
            self.send_header("Allow", "GET, POST")
            self.send_header("Content-Length", "0")
            self._security_headers()
            self.end_headers()

        # V6 : méthodes exotiques = 405 propre avec en-têtes de sécurité
        # (avant : 501 par défaut, sans contrôle Host ni en-têtes).
        do_HEAD = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = \
            do_TRACE = do_CONNECT = _method_not_allowed

        def do_GET(self):
            """Point d'entrée GET : contrôle de l'hôte, puis routage, erreurs
            contenues."""
            if not self._host_ok():
                return self.send_html(
                    views.layout("Hôte refusé",
                                 "<h1>Hôte <span class='gold'>refusé</span></h1>"
                                 "<p class='sub'>IMPERIUM OS ne répond qu'en "
                                 "local (127.0.0.1, réseau privé, .local).</p>"),
                    HTTPStatus.FORBIDDEN)
            if self._content_length() != 0:
                # Corps sur GET jamais consommé : fermer après réponse
                # plutôt que désynchroniser le keep-alive (V6).
                self.close_connection = True
            try:
                self._do_GET()
            except (ConnectionAbortedError, BrokenPipeError,
                    ConnectionResetError):
                self.close_connection = True
            except Exception as exc:  # filet de sécurité V5
                self._server_error(exc)

        def do_POST(self):
            """Point d'entrée POST : contrôle de l'hôte, puis routage, erreurs
            contenues."""
            if not self._host_ok():
                return self.send_html(
                    views.layout("Hôte refusé",
                                 "<h1>Hôte <span class='gold'>refusé</span></h1>"
                                 "<p class='sub'>IMPERIUM OS ne répond qu'en "
                                 "local (127.0.0.1, réseau privé, .local).</p>"),
                    HTTPStatus.FORBIDDEN)
            try:
                self._do_POST()
            except (ConnectionAbortedError, BrokenPipeError,
                    ConnectionResetError):
                self.close_connection = True
            except Exception as exc:  # filet de sécurité V5
                self._server_error(exc)

        def _do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            csrf, is_new = self.csrf_token()
            cookies = (self.cookie(CSRF_COOKIE, csrf, 12 * 3600),) if is_new else ()
            user = self.current_user()
            self._active = path

            if self._public_file(path):
                return
            if self._api("GET", path):
                return
            if path == "/offline":
                return self.page(user, csrf, "Hors ligne",
                                 views25.offline_page(), cookies=cookies)
            if path == "/health":
                payload = json.dumps({"status": "ok", "service": "IMPERIUM OS",
                                      "version": __version__}).encode()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self._security_headers()
                self.end_headers()
                self._write(payload)
                return
            if path == "/":
                if not app.identity.is_initialized():
                    return self.redirect("/setup", cookies)
                return self.redirect("/dashboard" if user else "/login", cookies)
            if path == "/setup":
                if app.identity.is_initialized():
                    return self.redirect("/login", cookies)
                return self.send_html(views80_intro.auth_page_v8(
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
                return self.send_html(views80_intro.auth_page_v8(
                    "Connexion", "Connexion impériale",
                    "Identifiez-vous pour entrer dans l'Empire.",
                    "/login", csrf, intro_enabled=self.intro_enabled()),
                    extra_cookies=cookies)
            if path == "/login/totp":
                if not self.cookies().get(CHALLENGE_COOKIE):
                    return self.redirect("/login", cookies)
                return self.send_html(views80_intro.totp_page_v8(csrf),
                                      extra_cookies=cookies)

            if user is None:
                return self.redirect("/login", cookies)
            if user.must_change_password and path != "/account":
                return self.redirect("/account", cookies)
            if app.v3.siege_active() and user.role != "EMPEREUR":
                return self.page(user, csrf, "Mode siège",
                                 views.error_page(
                                     "Mode <span class='gold'>siège</span>",
                                     "L'Empire est verrouillé par Sa Majesté : "
                                     "accès EMPEREUR seul jusqu'à la levée du siège."),
                                 HTTPStatus.FORBIDDEN, cookies)
            # V8 : gate maintenance planifiée (503 non-EMPEREUR ;
            # liste blanche statut/mentions, login/setup en amont).
            if path not in web80.MAINTENANCE_WHITELIST:
                autorise, message = web80.maintenance_gate(app, user)
                if not autorise:
                    return self.page(
                        user, csrf, "Maintenance en cours",
                        web80.maintenance_blocked_body(message),
                        HTTPStatus.SERVICE_UNAVAILABLE, cookies)

            emp = app.empire
            if path in ("/dashboard", "/control"):
                try:
                    app.v3.maybe_daily_backup(user)
                except Exception:
                    pass
                if not user.can("control.view"):
                    return self.forbidden(user)
                state = app.control.control_state(user)
                return self.page(user, csrf, "Salle de contrôle",
                                 views.dashboard(
                                     user, app.identity.stats(),
                                     emp.stats(user),
                                     emp.list_departments(user),
                                     app.identity.audit_events(8),
                                     briefing=app.control.briefing(user),
                                     alerts=state["alertes"]),
                                 cookies=cookies)
            if path == "/control/state":
                if not user.can("control.view"):
                    return self.send_json(
                        {"error": "Accès refusé."}, HTTPStatus.FORBIDDEN)
                return self.send_json(app.control.control_state(user))
            if path == "/palette":
                if not user.can("search.view"):
                    return self.send_json(
                        {"error": "Accès refusé."}, HTTPStatus.FORBIDDEN)
                return self.send_json(
                    {"resultats": app.control.palette_search(
                        user, query.get("q", ""))})
            if path == "/globe":
                if not user.can("control.view"):
                    return self.forbidden(user)
                chancellor = emp.grand_chancellor(user)
                return self.page(user, csrf, "Globe impérial",
                                 views25.globe_page(
                                     user, emp.list_departments(user),
                                     chancellor["name"] if chancellor else None),
                                 cookies=cookies)
            if path == "/chronology":
                if not user.can("chronology.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Chronologie",
                                 views25.chronology_page(
                                     user, app.control.list_reigns(user), csrf),
                                 cookies=cookies)
            match = re.fullmatch(r"/chronology/(\d+)/edit", path)
            if match:
                if not user.can("chronology.manage"):
                    return self.forbidden(user)
                reign = app.control.get_reign(user, int(match.group(1)))
                if reign is None:
                    return self.not_found(user, csrf, cookies)
                return self.page(user, csrf, "Modifier le règne",
                                 views25.reign_form(user, csrf, reign,
                                                    statuses=STATUSES),
                                 cookies=cookies)
            if path == "/nominations":
                if not user.can("nominations.manage"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Nominations",
                                 views25.nominations_page(
                                     user, csrf, emp.list_departments(user),
                                     emp.grand_chancellor(user), ranks=RANKS),
                                 cookies=cookies)
            if path == "/official":
                if not user.can("official.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Documents officiels",
                                 views25.official_page(
                                     user, csrf,
                                     app.control.list_official(user)),
                                 cookies=cookies)
            match = re.fullmatch(r"/official/(\d+)(/print|/download)?", path)
            if match:
                if not user.can("official.view"):
                    return self.forbidden(user)
                doc = app.control.get_official(user, int(match.group(1)))
                if doc is None:
                    return self.not_found(user, csrf, cookies)
                if match.group(2) == "/print":
                    crest = views.crest_custom(
                        user.crest_initials, user.crest_emblem,
                        user.crest_color, css_class="crest-svg seal")
                    return self.send_html(
                        views25.official_print(doc, crest),
                        extra_cookies=cookies)
                if match.group(2) == "/download":
                    text = (f"{doc['number']} — {doc['title']}\n"
                            f"{doc['created_at']}\n\n{doc['body']}\n")
                    return self.send_bytes(
                        text.encode("utf-8"),
                        "text/plain; charset=utf-8",
                        disposition=f'attachment; filename="{doc["number"]}.txt"')
                return self.page(user, csrf, doc["title"],
                                 views25.official_detail(user, doc, csrf),
                                 cookies=cookies)
            if path == "/polls":
                if not user.can("polls.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Vote mondial",
                                 views25.polls_page(
                                     user, csrf, app.control.list_polls(user)),
                                 cookies=cookies)
            match = re.fullmatch(r"/polls/(\d+)", path)
            if match:
                if not user.can("polls.view"):
                    return self.forbidden(user)
                data = app.control.get_poll(user, int(match.group(1)))
                if data is None:
                    return self.not_found(user, csrf, cookies)
                return self.page(user, csrf, data["poll"]["question"],
                                 views25.poll_detail(user, csrf, data),
                                 cookies=cookies)
            if path == "/notifications":
                if not user.can("notifications.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Notifications",
                                 views25.notifications_page(
                                     user, csrf,
                                     app.control.notifications(user),
                                     page=_page_param(query)),
                                 cookies=cookies)
            if path == "/vault":
                if not user.can("vault.manage"):
                    return self.forbidden(user)
                token = self.cookies().get(VAULT_COOKIE, "")
                unlocked = app.control.vault_is_unlocked(user, token)
                documents = (app.control.vault_list(user, token)
                             if unlocked else ())
                return self.page(user, csrf, "Coffre-fort",
                                 views25.vault_page(
                                     user, csrf,
                                     app.control.vault_is_setup(), unlocked,
                                     documents),
                                 cookies=cookies)
            match = re.fullmatch(r"/vault/(\d+)", path)
            if match:
                if not user.can("vault.manage"):
                    return self.forbidden(user)
                try:
                    document = app.control.vault_read(
                        user, self.cookies().get(VAULT_COOKIE, ""),
                        int(match.group(1)), ip=self.ip)
                except ControlError as exc:
                    return self.page(user, csrf, "Coffre-fort",
                                     views25.vault_page(
                                         user, csrf,
                                         app.control.vault_is_setup(), False,
                                         error=str(exc)),
                                     HTTPStatus.BAD_REQUEST, cookies)
                return self.page(user, csrf, document["title"],
                                 views25.vault_document_page(document),
                                 cookies=cookies)
            if path == "/api-keys":
                if not user.can("api.manage"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Clés API",
                                 views25.api_keys_page(
                                     user, csrf,
                                     app.control.list_api_keys(user)),
                                 cookies=cookies)
            if path == "/overdrive":
                if not user.can("overdrive.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "OVERDRIVE",
                                 views25.overdrive_page(
                                     user, csrf,
                                     app.identity.active_sessions(),
                                     app.identity.audit_events(30),
                                     app.identity.stats(),
                                     app.db.schema_version(),
                                     app.db.size_bytes()),
                                 cookies=cookies)
            if path == "/account":
                return self.page(user, csrf, "Mon compte", views.account_page(
                    user, csrf,
                    recovery_remaining=app.identity.recovery_codes_remaining(user.id)),
                    cookies=cookies)
            if path == "/departments":
                if not user.can("departments.view"):
                    return self.forbidden(user)
                departments = emp.list_departments(user)
                return self.page(user, csrf, "Départements", views.departments_page(
                    user, departments, csrf,
                    statuses=DEPARTMENT_STATUSES,
                    actions_by_id=_fiche_actions(
                        app, user, csrf, "departement",
                        [d["id"] for d in departments])),
                    cookies=cookies)
            if path == "/decisions":
                if not user.can("decisions.view"):
                    return self.forbidden(user)
                status_filter = query.get("status", "")
                return self.page(user, csrf, "Décisions", views.decisions_page(
                    user, emp.list_decisions(user, status_filter), csrf,
                    status_filter=status_filter, statuses=STATUSES,
                    page=_page_param(query)), cookies=cookies)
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
                                 views.decision_detail(
                                     user, decision, csrf,
                                     _fiche_actions(
                                         app, user, csrf, "decision",
                                         [decision["id"]]).get(
                                             decision["id"], "")),
                                 cookies=cookies)
            if path == "/archives":
                if not user.can("archives.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Archives", views.archives_page(
                    user, emp.list_documents(user, query.get("category", ""),
                                             query.get("q", "")), csrf,
                    category=query.get("category", ""), query=query.get("q", ""),
                    categories=ARCHIVE_CATEGORIES,
                    page=_page_param(query)), cookies=cookies)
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
                                 views.document_detail(
                                     user, document, csrf,
                                     _fiche_actions(
                                         app, user, csrf, "document",
                                         [document["id"]]).get(
                                             document["id"], "")),
                                 cookies=cookies)
            if path == "/personnel":
                if not user.can("personnel.view"):
                    return self.forbidden(user)
                people = emp.list_personnel(user)
                page = _page_param(query)
                visible = people[(page - 1) * 50:page * 50]
                return self.page(user, csrf, "Personnel", views.personnel_page(
                    user, people, emp.grand_chancellor(user),
                    csrf, page=page,
                    actions_by_id=_fiche_actions(
                        app, user, csrf, "personnel",
                        [p["id"] for p in visible])), cookies=cookies)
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
                                 views.audit_page(app.identity.audit_events(1000),
                                              page=_page_param(query)),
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
            if path == "/chat/stream":
                return self.send_json(
                    {"error": "Méthode POST requise."},
                    HTTPStatus.METHOD_NOT_ALLOWED)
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
            # Guide intégré cherchable (guide.py) : GET seul, aucun état.
            if path == "/aide":
                if not user.can("help.view"):
                    return self.forbidden(user)
                return self.page(user, csrf, "Guide impérial",
                                 guide.render_help(query.get("q", ""),
                                                   query.get("sujet", "")),
                                 cookies=cookies)
            if path == "/securite":
                if user.role != "EMPEREUR":
                    return self.forbidden(user)
                is_tls = type(getattr(self, "connection", None)).__name__ \
                    == "SSLSocket"
                bind_host = ""
                try:
                    bind_host = str(self.server.server_address[0])
                except Exception:
                    bind_host = ""
                report = run_security_audit(app.db, bind_host=bind_host,
                                            is_tls=is_tls)
                return self.page(
                    user, csrf, "Audit de sécurité",
                    views_security.security_audit_page(user, csrf, report),
                    cookies=cookies)
            # Délégation aux générations : routes disjointes, chacune
            # retourne False si ce n'est pas la sienne et revérifie ses
            # permissions. L'ordre ne sert qu'à trancher un éventuel
            # recouvrement, jamais à ouvrir un accès.
            if web65.handle_get(app, self, user, csrf, path, query, cookies):
                return
            if web70.handle_get(app, self, user, csrf, path, query, cookies):
                return
            if web75.handle_get(app, self, user, csrf, path, query, cookies):
                return
            if web101.handle_get(app, self, user, csrf, path, query, cookies):
                return
            if web100.handle_get(app, self, user, csrf, path, query, cookies):
                return
            if web80.handle_get(app, self, user, csrf, path, query, cookies):
                return
            if web3d.handle_get(app, self, user, csrf, path, query, cookies):
                return
            if web30.handle_get(app, self, user, csrf, path, query, cookies):
                return
            if web50.handle_get(app, self, user, csrf, path, query, cookies):
                return
            if web55.handle_get(app, self, user, csrf, path, query, cookies):
                return
            if web60.handle_get(app, self, user, csrf, path, query, cookies):
                return
            return self.not_found(user, csrf, cookies)

        # -- POST --------------------------------------------------------------
        def _do_POST(self):
            path = urlparse(self.path).path
            self._active = path
            if self._api("POST", path):
                return
            content_type = self.headers.get("Content-Type", "")
            if path.startswith("/webauthn/"):
                length = self._content_length()
                if length < 0 or length > MAX_BODY:
                    self.close_connection = True
                raw = self.rfile.read(length) if 0 < length <= MAX_BODY else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8", "replace") or "{}")
                except (json.JSONDecodeError, RecursionError):
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                user = self.current_user()
                # CSRF exigé dès qu'une session existe ; la connexion par clé
                # sans session repose sur le défi éphémère + signature.
                if user is not None and not tokens_match(
                        str(payload.get("csrf", "")),
                        self.cookies().get(CSRF_COOKIE, "")):
                    return self.send_json(
                        {"error": "Jeton de sécurité invalide."},
                        HTTPStatus.FORBIDDEN)
                if user is not None and user.must_change_password:
                    return self.send_json(
                        {"error": "Changez d'abord votre mot de passe temporaire."},
                        HTTPStatus.FORBIDDEN)
                if user is not None and app.v3.siege_active() \
                        and user.role != "EMPEREUR":
                    return self.send_json(
                        {"error": "Mode siège : accès EMPEREUR seul."},
                        HTTPStatus.FORBIDDEN)
                try:
                    handled = web30.handle_webauthn(
                        app, self, user, path, payload)
                except RecursionError:
                    return self.send_json(
                        {"error": "Données WebAuthn illisibles."},
                        HTTPStatus.BAD_REQUEST)
                if handled:
                    return
                return self.send_json({"error": "Route inconnue."},
                                      HTTPStatus.NOT_FOUND)
            if content_type.startswith("multipart/form-data"):
                try:
                    form, files = web30.parse_multipart(self)
                except Exception:
                    # V6 : en-têtes de partie non-UTF8 etc. = refus propre,
                    # jamais 500 ; corps possiblement non consommé.
                    self.close_connection = True
                    form, files = {}, {}
                if not self.check_csrf(form):
                    return self.send_html(
                        views.layout("Requête refusée",
                                     "<h1>Requête <span class='gold'>refusée</span></h1>"
                                     "<p class='sub'>Jeton de sécurité invalide.</p>"),
                        HTTPStatus.FORBIDDEN)
                csrf = self.cookies().get(CSRF_COOKIE, "")
                user = self.current_user()
                if user is None:
                    return self.redirect("/login")
                if user.must_change_password:
                    return self.redirect("/account")
                if app.v3.siege_active() and user.role != "EMPEREUR":
                    return self.forbidden(user)
                autorise, message = web80.maintenance_gate(app, user)
                if not autorise:
                    return self.page(
                        user, csrf, "Maintenance en cours",
                        web80.maintenance_blocked_body(message),
                        HTTPStatus.SERVICE_UNAVAILABLE)
                if web101.handle_post(app, self, user, csrf, path, form, files):
                    return
                if web100.handle_post(app, self, user, csrf, path, form, files):
                    return
                if web80.handle_post(app, self, user, csrf, path, form, files):
                    return
                if web30.handle_post(app, self, user, csrf, path, form, files):
                    return
                if web55.handle_post(app, self, user, csrf, path, form, files):
                    return
                if web60.handle_post(app, self, user, csrf, path, form, files):
                    return
                if web65.handle_post(app, self, user, csrf, path, form, files):
                    return
                if web70.handle_post(app, self, user, csrf, path, form, files):
                    return
                if web75.handle_post(app, self, user, csrf, path, form, files):
                    return
                return self.not_found(user, csrf)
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
                    return self.send_html(views80_intro.auth_page_v8(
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
                    return self.send_html(views80_intro.auth_page_v8(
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
            if app.v3.siege_active() and user.role != "EMPEREUR" \
                    and path != "/logout":
                return self.forbidden(user)
            autorise, message = web80.maintenance_gate(app, user)
            if not autorise:
                return self.page(
                    user, csrf, "Maintenance en cours",
                    web80.maintenance_blocked_body(message),
                    HTTPStatus.SERVICE_UNAVAILABLE)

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
                    setup = app.identity.begin_totp_enrollment(
                        user, form.get("password", ""), ip=self.ip)
                except IdentityError as exc:
                    return self._account(user, csrf, error=str(exc))
                return self._account(user, csrf, totp_setup=setup)
            if path == "/account/totp/confirm":
                try:
                    codes = app.identity.confirm_totp_enrollment(
                        user, form.get("code", ""),
                        form.get("password", ""), ip=self.ip)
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
                departments = emp.list_departments(user)
                return self.page(user, csrf, "Départements", views.departments_page(
                    user, departments, csrf, error=error,
                    notice=notice, statuses=DEPARTMENT_STATUSES,
                    actions_by_id=_fiche_actions(
                        app, user, csrf, "departement",
                        [d["id"] for d in departments])),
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
            if path == "/chat/stream":
                return self._chat_stream(user, form)
            if path == "/chat/prewarm":
                if not user.can("chat.view"):
                    return self.send_json(
                        {"error": "Accès refusé."}, HTTPStatus.FORBIDDEN)
                return self.send_json(app.assistant.prewarm(user, ip=self.ip))
            if path == "/chat/message":
                if not user.can("chat.view"):
                    return self.send_json(
                        {"error": "Votre rôle ne vous autorise pas cette "
                                  "conversation."}, HTTPStatus.FORBIDDEN)
                try:
                    result = self._ask7874(user, form.get("message", ""))
                except AssistantError as exc:
                    return self.send_json({"error": str(exc)},
                                          HTTPStatus.BAD_REQUEST)
                return self.send_json(result)
            if path == "/chat":
                if not user.can("chat.view"):
                    return self.forbidden(user)
                try:
                    self._ask7874(user, form.get("message", ""))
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

            # -- préférences v2.5 (thème, briefing, blason)
            if path == "/account/preferences":
                try:
                    updated = app.identity.set_preferences(
                        user, form.get("theme", "noir-or"),
                        form.get("briefing_enabled") == "1",
                        form.get("crest_initials", ""),
                        form.get("crest_emblem", "couronne"),
                        form.get("crest_color", "#d4af37"), ip=self.ip)
                except IdentityError as exc:
                    return self._account(user, csrf, error=str(exc))
                return self._account(updated, csrf,
                                     notice="Préférences enregistrées.")

            # -- chronologie
            match = re.fullmatch(r"/chronology/(\d+)/edit", path)
            if match:
                if not user.can("chronology.manage"):
                    return self.forbidden(user)
                try:
                    app.control.update_reign(
                        user, int(match.group(1)), form.get("name", ""),
                        form.get("facts", ""), form.get("status", "À VÉRIFIER"),
                        ip=self.ip)
                except ControlError as exc:
                    reign = app.control.get_reign(user, int(match.group(1)))
                    return self.page(user, csrf, "Modifier le règne",
                                     views25.reign_form(user, csrf, reign,
                                                        error=str(exc),
                                                        statuses=STATUSES),
                                     HTTPStatus.BAD_REQUEST)
                return self.redirect("/chronology")

            # -- cérémonie de nomination
            if path == "/nominations":
                if not user.can("nominations.manage"):
                    return self.forbidden(user)
                if form.get("confirm") != "1":
                    return self.page(user, csrf, "Nominations",
                                     views25.nominations_page(
                                         user, csrf,
                                         emp.list_departments(user),
                                         emp.grand_chancellor(user),
                                         ranks=RANKS,
                                         error="Confirmation solennelle requise."),
                                     HTTPStatus.BAD_REQUEST)
                try:
                    result = app.control.nominate(
                        user, form.get("name", ""),
                        form.get("rank", "Agent impérial"),
                        form.get("function", ""),
                        form.get("department_id", ""),
                        form.get("remuneration", ""), ip=self.ip)
                except IdentityError as exc:
                    return self.page(user, csrf, "Nominations",
                                     views25.nominations_page(
                                         user, csrf,
                                         emp.list_departments(user),
                                         emp.grand_chancellor(user),
                                         ranks=RANKS, error=str(exc)),
                                     HTTPStatus.BAD_REQUEST)
                return self.redirect(
                    f"/official/{result['official']['id']}")

            # -- documents officiels
            if path == "/official":
                if not user.can("official.manage"):
                    return self.forbidden(user)
                try:
                    doc = app.control.create_official(
                        user, form.get("kind", "decret"),
                        form.get("title", ""), form.get("recipient", ""),
                        form.get("body", ""), ip=self.ip)
                except ControlError as exc:
                    return self.page(user, csrf, "Documents officiels",
                                     views25.official_page(
                                         user, csrf,
                                         app.control.list_official(user),
                                         error=str(exc)),
                                     HTTPStatus.BAD_REQUEST)
                return self.redirect(f"/official/{doc['id']}")

            # -- vote mondial
            if path == "/polls":
                if not user.can("polls.manage"):
                    return self.forbidden(user)
                closes = form.get("closes_at", "").strip()
                if closes and "T" in closes and len(closes) == 16:
                    closes += ":00+00:00"
                try:
                    data = app.control.create_poll(
                        user, form.get("question", ""),
                        form.get("description", ""),
                        form.get("options", "").splitlines(),
                        allow_change=form.get("allow_change") == "1",
                        closes_at=closes, ip=self.ip)
                except ControlError as exc:
                    return self.page(user, csrf, "Vote mondial",
                                     views25.polls_page(
                                         user, csrf,
                                         app.control.list_polls(user),
                                         error=str(exc)),
                                     HTTPStatus.BAD_REQUEST)
                return self.redirect(f"/polls/{data['poll']['id']}")
            match = re.fullmatch(r"/polls/(\d+)/(vote|close)", path)
            if match:
                poll_id, action = int(match.group(1)), match.group(2)
                try:
                    if action == "vote":
                        if not user.can("polls.vote"):
                            return self.forbidden(user)
                        app.control.vote(user, poll_id,
                                         int(form.get("option_id") or 0),
                                         ip=self.ip)
                    else:
                        if not user.can("polls.manage"):
                            return self.forbidden(user)
                        if form.get("confirm") != "1":
                            raise ControlError("Confirmation requise.")
                        app.control.close_poll(user, poll_id, ip=self.ip)
                except (ControlError, ValueError) as exc:
                    data = app.control.get_poll(user, poll_id)
                    if data is None:
                        return self.not_found(user, csrf)
                    return self.page(user, csrf, data["poll"]["question"],
                                     views25.poll_detail(user, csrf, data,
                                                         error=str(exc)),
                                     HTTPStatus.BAD_REQUEST)
                return self.redirect(f"/polls/{poll_id}")

            # -- notifications
            if path == "/notifications/read-all":
                app.control.mark_all_notifications_read(user)
                return self.redirect("/notifications")
            match = re.fullmatch(r"/notifications/(\d+)/read", path)
            if match:
                app.control.mark_notification_read(user, int(match.group(1)))
                return self.redirect("/notifications")

            # -- coffre-fort
            if path.startswith("/vault"):
                if not user.can("vault.manage"):
                    return self.forbidden(user)
                token = self.cookies().get(VAULT_COOKIE, "")
                try:
                    if path == "/vault/setup":
                        if form.get("vault_password") != form.get("vault_password2"):
                            raise ControlError(
                                "Les deux mots de passe du coffre ne "
                                "correspondent pas.")
                        app.control.vault_setup(
                            user, form.get("vault_password", ""), ip=self.ip)
                        return self.redirect("/vault")
                    if path == "/vault/unlock":
                        new_token_vault = app.control.vault_unlock(
                            user, form.get("vault_password", ""), ip=self.ip)
                        return self.redirect("/vault", (
                            self.cookie(VAULT_COOKIE, new_token_vault, 600),))
                    if path == "/vault/lock":
                        app.control.vault_lock(user, token, ip=self.ip)
                        return self.redirect("/vault", (
                            self.cookie(VAULT_COOKIE, "", 0),))
                    if path == "/vault/add":
                        app.control.vault_add(
                            user, token, form.get("title", ""),
                            form.get("content", ""), ip=self.ip)
                        return self.redirect("/vault")
                    match = re.fullmatch(r"/vault/(\d+)/delete", path)
                    if match:
                        app.control.vault_delete(
                            user, token, int(match.group(1)), ip=self.ip)
                        return self.redirect("/vault")
                except ControlError as exc:
                    unlocked = app.control.vault_is_unlocked(user, token)
                    documents = (app.control.vault_list(user, token)
                                 if unlocked else ())
                    return self.page(user, csrf, "Coffre-fort",
                                     views25.vault_page(
                                         user, csrf,
                                         app.control.vault_is_setup(),
                                         unlocked, documents,
                                         error=str(exc)),
                                     HTTPStatus.BAD_REQUEST)

            # -- clés API
            if path == "/api-keys":
                if not user.can("api.manage"):
                    return self.forbidden(user)
                scopes = []
                if form.get("scope_read") == "1":
                    scopes.append("read")
                if form.get("scope_write_decisions") == "1":
                    scopes.append("write:decisions")
                if form.get("scope_write_personnel") == "1":
                    scopes.append("write:personnel")
                try:
                    new_key = app.control.create_api_key(
                        user, form.get("name", ""), scopes, ip=self.ip)
                except ControlError as exc:
                    return self.page(user, csrf, "Clés API",
                                     views25.api_keys_page(
                                         user, csrf,
                                         app.control.list_api_keys(user),
                                         error=str(exc)),
                                     HTTPStatus.BAD_REQUEST)
                return self.page(user, csrf, "Clés API",
                                 views25.api_keys_page(
                                     user, csrf,
                                     app.control.list_api_keys(user),
                                     notice="Clé émise : copiez-la maintenant.",
                                     new_key=new_key))
            match = re.fullmatch(r"/api-keys/(\d+)/revoke", path)
            if match:
                if not user.can("api.manage"):
                    return self.forbidden(user)
                app.control.revoke_api_key(user, int(match.group(1)),
                                           ip=self.ip)
                return self.redirect("/api-keys")

            # -- mode OVERDRIVE
            if path == "/overdrive/revoke-session":
                if not user.can("overdrive.manage"):
                    return self.forbidden(user)
                app.identity.revoke_session(
                    user, form.get("token_hash", ""), ip=self.ip)
                return self.redirect("/overdrive")
            if path == "/overdrive/revoke-all-sessions":
                if not user.can("overdrive.manage"):
                    return self.forbidden(user)
                if form.get("confirm") != "1":
                    return self.page(user, csrf, "OVERDRIVE",
                                     views25.overdrive_page(
                                         user, csrf,
                                         app.identity.active_sessions(),
                                         app.identity.audit_events(30),
                                         app.identity.stats(),
                                         app.db.schema_version(),
                                         app.db.size_bytes(),
                                         error="Confirmation requise."),
                                     HTTPStatus.BAD_REQUEST)
                current_hash = hashlib.sha256(
                    self.cookies().get(SESSION_COOKIE, "").encode()
                ).hexdigest()
                revoked = 0
                for session in app.identity.active_sessions():
                    if session["token_hash"] != current_hash:
                        if app.identity.revoke_session(
                                user, session["token_hash"], ip=self.ip):
                            revoked += 1
                app.db.audit("overdrive.revocation_generale", user.id,
                             user.username,
                             f"{revoked} session(s) révoquée(s) en mode "
                             "OVERDRIVE.", self.ip)
                return self.redirect("/overdrive")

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
                self._write(data)
                return

            # Même délégation qu'en GET (CSRF déjà vérifié plus haut,
            # avant tout dispatch, urlencoded comme multipart).
            if web30.handle_post(app, self, user, csrf, path, form):
                return
            if web50.handle_post(app, self, user, csrf, path, form):
                return
            if web55.handle_post(app, self, user, csrf, path, form):
                return
            if web60.handle_post(app, self, user, csrf, path, form):
                return
            if web65.handle_post(app, self, user, csrf, path, form):
                return
            if web70.handle_post(app, self, user, csrf, path, form):
                return
            if web75.handle_post(app, self, user, csrf, path, form):
                return
            if web80.handle_post(app, self, user, csrf, path, form):
                return
            if web101.handle_post(app, self, user, csrf, path, form):
                return
            if web100.handle_post(app, self, user, csrf, path, form):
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
                return self.send_html(views80_intro.auth_page_v8(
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
                return self.send_html(views80_intro.totp_page_v8(csrf, error=str(exc)),
                                      HTTPStatus.UNAUTHORIZED)
            destination = "/account" if user.must_change_password else "/dashboard"
            return self.redirect(destination, self._session_cookies(token, user))

    return Handler


class _Server(ThreadingHTTPServer):
    """Serveur HTTP threadé borné à 64 connexions simultanées."""
    daemon_threads = True

    def __init__(self, *args, **kwargs):
        # V6 : plafond de fils PAR serveur — un flood de connexions
        # lentes ne crée plus des milliers de threads (slowloris borné
        # à 64 connexions). Par instance, jamais partagé entre serveurs.
        self._slots = threading.BoundedSemaphore(64)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        """Accepte une connexion si un emplacement libre existe, sinon 503."""
        if not self._slots.acquire(blocking=False):
            try:
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Content-Length: 0\r\nConnection: close\r\n\r\n")
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        """Traite la connexion dans son fil, puis libère l'emplacement."""
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def handle_error(self, request, client_address):
        """Ignore les abandons de connexion du navigateur, signale le reste."""
        # Abandon de connexion côté navigateur (WinError 10053, etc.) :
        # silencieux. Toute autre erreur garde le traceback standard.
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, BrokenPipeError,
                            ConnectionResetError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def serve(host: str, port: int, db_path: str) -> ThreadingHTTPServer:
    """Crée l'application et le serveur HTTP prêt à démarrer (non lancé)."""
    app = Application(db_path)
    server = _Server((host, port), make_handler(app))
    server.app = app  # accès pour l'auto-vérification au démarrage
    return server
