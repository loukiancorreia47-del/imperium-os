"""Durcissement V6 (boucle adversariale) — bibliothèque standard uniquement.

Primitives pures et testables utilisées par les correctifs ciblés V5/V5.5 :
- neutralisation des injections tableur (CSV) et calendrier (ICS) ;
- JSON borné en profondeur (anti RecursionError / pile) ;
- validation stricte Content-Length / Host (anti désynchronisation
  keep-alive et DNS-rebinding, IPv6 compris) ;
- URL webhook : refus des cibles link-local/métadonnées/réservées ;
- porte de concurrence (limite les vérifications PBKDF2 et les appels
  modèle simultanés : un flood ne monopolise ni CPU ni fils) ;
- nettoyage des caractères bidi/contrôle dans les noms de fichiers.
"""
from __future__ import annotations

import ipaddress
import json
import re
import threading
import unicodedata
from contextlib import contextmanager
from urllib.parse import urlparse


class Hardening60Error(ValueError):
    """Refus de durcissement, message affichable en français."""


# --------------------------------------------------------------------- CSV/ICS
def csv_cell_safe(value) -> str:
    """Cellule CSV sans injection de formule tableur.

    Un titre commençant par =, +, -, @ (ou tab/CR, ou espaces puis ces
    signes — Excel/LibreOffice les ignorent) est préfixé d'une apostrophe.
    """
    text = "" if value is None else str(value)
    stripped = text.lstrip(" \t\r\n")
    if stripped[:1] in ("=", "+", "-", "@", "|", "%"):
        return "'" + text
    if text[:1] in ("\t", "\r"):
        return "'" + text
    return text


def ics_escape(text) -> str:
    """Échappement iCalendar complet : CR et LF ne peuvent plus injecter
    de fausses lignes (BEGIN:VEVENT…) dans le fichier .ics."""
    value = "" if text is None else str(text)
    value = value.replace("\\", "\\\\")
    value = value.replace("\r\n", "\\n").replace("\r", "\\n") \
        .replace("\n", "\\n")
    return value.replace(";", "\\;").replace(",", "\\,")


def ics_fold(line: str, limit: int = 73) -> list[str]:
    """Plie une ligne ICS à ~75 octets (RFC 5545), sans couper un UTF-8."""
    if len(line.encode("utf-8")) <= limit:
        return [line]
    out, current, size = [], "", 0
    for char in line:
        char_size = len(char.encode("utf-8"))
        if size + char_size > limit and current:
            out.append(current)
            current, size = " " + char, 1 + char_size
        else:
            current += char
            size += char_size
    if current:
        out.append(current)
    return out


# ------------------------------------------------------------------------ JSON
def json_depth_exceeded(text: str, max_depth: int = 64) -> bool:
    """Profondeur d'imbrication JSON, mesurée sans récursion ni parsing."""
    depth = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > max_depth:
                return True
        elif char in "]}":
            depth = max(0, depth - 1)
    return False


def loads_json_bounded(text, *, max_chars: int, max_depth: int = 64):
    """json.loads qui refuse proprement (ValueError) les charges trop
    grandes ou trop imbriquées au lieu de lever RecursionError (500)."""
    if not isinstance(text, str) or len(text) > max_chars:
        raise Hardening60Error("Charge JSON trop volumineuse.")
    if json_depth_exceeded(text, max_depth):
        raise Hardening60Error("JSON trop profondément imbriqué : refusé.")
    try:
        return json.loads(text)
    except RecursionError as exc:  # ceinture et bretelles
        raise Hardening60Error(
            "JSON trop profondément imbriqué : refusé.") from exc


# ------------------------------------------------------------------ HTTP brut
_CONTENT_LENGTH_RE = re.compile(r"^[0-9]{1,12}$")


def parse_content_length(values) -> int:
    """Content-Length strict : -1 si absent/invalide/ambigu.

    ``values`` : liste des en-têtes Content-Length reçus. Refuse les
    doublons divergents, les signes, les underscores (int('5_0') == 50 !),
    les espaces internes — tout ce qui désynchronise le keep-alive.
    """
    cleaned = [str(v).strip() for v in (values or [])]
    if not cleaned:
        return 0
    if len(set(cleaned)) != 1:
        return -1
    if not _CONTENT_LENGTH_RE.match(cleaned[0]):
        return -1
    return int(cleaned[0])


def host_allowed(host_header: str) -> bool:
    """Host local uniquement : loopback, IP privées réelles, localhost,
    .local. IPv6 [::1]:port accepté ; 0.0.0.0, documentation TEST-NET,
    réservé, multicast, identifiants @ et ports illisibles refusés."""
    host = (host_header or "").strip().lower()
    if not host or len(host) > 255 or "@" in host \
            or any(ord(c) < 33 or ord(c) == 127 for c in host):
        return False
    if host.startswith("["):
        end = host.find("]")
        if end < 0:
            return False
        hostname, rest = host[1:end], host[end + 1:]
        if rest and not re.fullmatch(r":[0-9]{1,5}", rest):
            return False
        if rest and not 1 <= int(rest[1:]) <= 65535:
            return False
    elif host.count(":") == 1:
        hostname, _, port = host.partition(":")
        if not re.fullmatch(r"[0-9]{1,5}", port) \
                or not 1 <= int(port) <= 65535:
            return False
    elif ":" in host:  # IPv6 sans crochets : invalide en en-tête Host
        return False
    else:
        hostname = host
    if hostname == "localhost" or hostname.endswith(".local"):
        return bool(re.fullmatch(r"[a-z0-9.\-]+", hostname)) \
            and ".." not in hostname
    try:
        addr = ipaddress.ip_address(hostname)
    except ValueError:
        return False
    if addr.is_loopback:
        return True
    # Plages privées explicites : is_private inclut aussi TEST-NET et
    # d'autres plages spéciales selon la version de Python.
    private_networks = (
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("172.16.0.0/12"),
        ipaddress.ip_network("192.168.0.0/16"),
        ipaddress.ip_network("fc00::/7"),
    )
    return any(addr.version == net.version and addr in net
               for net in private_networks)


def safe_disposition_filename(name: str, fallback: str = "fichier") -> str:
    """Nom sûr pour Content-Disposition : ni guillemet, ni CR/LF, ni ;."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", str(name or ""))
    cleaned = cleaned.strip("._") or fallback
    return cleaned[:180]


def strip_bidi_controls(name: str) -> str:
    """Retire contrôles et caractères bidi (usurpation d'extension par
    U+202E « rapport‮exe.txt ») d'un nom de fichier affiché."""
    return "".join(
        char for char in str(name or "")
        if unicodedata.category(char) not in ("Cc", "Cf", "Cs"))


# --------------------------------------------------------------------- webhook
# Formes numériques d'IPv4 acceptées par le résolveur système
# (inet_aton) mais refusées par ipaddress : 0xA9FEA9FE, 2852039166,
# 169.254.43518, parties en octal/hexadécimal… Sans ce décodage, ces
# écritures de 169.254.169.254 contournaient le refus link-local
# ci-dessous alors que la connexion, elle, aboutit bien aux
# métadonnées cloud. Un nom d'hôte purement numérique n'est de toute
# façon pas un nom DNS valide.
_NUMERIC_HOST_RE = re.compile(
    r"^(0x[0-9a-f]+|[0-9]+)(\.(0x[0-9a-f]+|[0-9]+)){0,3}$")


def _numeric_ipv4(host: str):
    """Décode une IPv4 en forme inet_aton, ou ``None`` si ce n'en est pas une."""
    import socket  # import local : seul ce contrôle en a besoin
    if not _NUMERIC_HOST_RE.match(host):
        return None
    try:
        return ipaddress.IPv4Address(socket.inet_aton(host))
    except (OSError, ValueError):
        return None


def validate_webhook_url(url: str) -> str:
    """URL webhook http(s) sans identifiants/fragment, cible non sensible.

    Les webhooks vers le LAN/loopback restent possibles (choix EMPEREUR),
    mais link-local (métadonnées cloud 169.254.169.254), réservé,
    multicast et 0.0.0.0 sont refusés : jamais un usage légitime ici.
    La résolution DNS d'un nom public reste un risque résiduel documenté
    (rebinding entre validation et envoi, non éliminable en stdlib sans
    épingler l'IP résolue)."""
    cleaned = str(url or "").strip()
    if not cleaned or len(cleaned) > 500 \
            or any(ord(c) < 33 or ord(c) == 127 for c in cleaned):
        raise Hardening60Error("URL webhook invalide.")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc \
            or parsed.username or parsed.password or parsed.fragment:
        raise Hardening60Error(
            "URL webhook invalide : http(s)://hôte attendu, sans "
            "identifiants ni fragment.")
    try:
        port = parsed.port
    except ValueError:
        raise Hardening60Error("URL webhook invalide : port illisible.")
    if port is not None and not 1 <= port <= 65535:
        raise Hardening60Error("URL webhook invalide : port hors bornes.")
    # Point final retiré avant analyse : « 169.254.169.254. » est la
    # même cible pour le résolveur, mais ipaddress le refuse.
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise Hardening60Error("URL webhook invalide : hôte absent.")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = _numeric_ipv4(host)
    if addr is not None and (addr.is_link_local or addr.is_reserved
                             or addr.is_multicast or addr.is_unspecified):
        raise Hardening60Error(
            "URL webhook refusée : cible link-local/réservée interdite "
            "(protection anti-SSRF métadonnées).")
    return cleaned


def ollama_url_is_base(url: str) -> bool:
    """L'URL Ollama configurée doit être une base http(s)://hôte:port,
    sans chemin/requête : sinon « base + /api/chat » devient un SSRF
    vers un autre service local (chemin arbitraire)."""
    try:
        parsed = urlparse(str(url or "").strip())
    except ValueError:
        return False
    if not (parsed.scheme in ("http", "https") and parsed.netloc
            and not parsed.username and not parsed.password
            and parsed.path in ("", "/") and not parsed.query
            and not parsed.fragment):
        return False
    # Hôte IP : loopback ou privé réel uniquement (pas TEST-NET/réservé).
    host = (parsed.hostname or "").lower()
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return host == "localhost" or host.endswith(".local")
    return host_allowed(host)


# ------------------------------------------------------------- porte concurrence
class ConcurrencyGate:
    """Limite les opérations coûteuses simultanées, par clé et au total.

    Non bloquant : au-delà de la limite, refus immédiat et propre plutôt
    qu'une file de fils qui s'accumule (flood PBKDF2 / génération)."""

    def __init__(self, *, per_key: int = 2, total: int = 8):
        self._per_key = max(1, per_key)
        self._total_limit = max(1, total)
        self._lock = threading.Lock()
        self._counts: dict = {}
        self._total = 0

    @contextmanager
    def slot(self, key):
        """Réserve un créneau d'opération coûteuse pour ``key``.

        À utiliser en ``with`` : lève ``Hardening60Error`` immédiatement
        si la limite (par clé ou totale) est atteinte, au lieu de faire
        attendre des fils. Le créneau est toujours libéré à la sortie.
        """
        with self._lock:
            if self._total >= self._total_limit \
                    or self._counts.get(key, 0) >= self._per_key:
                raise Hardening60Error(
                    "Trop d'opérations simultanées : réessayez dans un "
                    "instant.")
            self._counts[key] = self._counts.get(key, 0) + 1
            self._total += 1
        try:
            yield
        finally:
            with self._lock:
                self._total -= 1
                remaining = self._counts.get(key, 1) - 1
                if remaining:
                    self._counts[key] = remaining
                else:
                    self._counts.pop(key, None)
