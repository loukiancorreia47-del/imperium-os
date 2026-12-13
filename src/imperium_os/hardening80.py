"""Durcissement V8 — graphique, CSP stricte et hygiène essentielle.

Bibliothèque standard uniquement, aucune écriture, aucun réseau.
Mission domaine C (revue adversariale V7.5, recentrée graphique) :
helpers *prêts à brancher* par le coordinateur, aucun fichier
existant modifié ici. Défauts prouvés par ``tests/test_hardening_v8.py``
(voir ``docs/SECURITE_V8.md`` pour le détail et les gravités) :

1. **Nonce CSP aveugle** (``security.apply_csp_nonce``) : le nonce est
   injecté dans *toute* balise ``<script>``/``<style>`` du corps, y
   compris une balise issue d'un contenu utilisateur insuffisamment
   échappé. La CSP ne rattrape donc aucun oubli d'``esc()`` sur un
   sink HTML brut : un seul oubli = XSS complet malgré la CSP.
   ``apply_csp_nonce_strict`` ne remplace qu'un marqueur explicite
   (``nonce="__IMPERIUM_CSP_NONCE__"``) posé par les vues serveur ;
   tout script injecté reste sans nonce et est bloqué par la CSP.
2. **href non filtrés** : ``views75.notifications_page`` (et les
   pages notifications/alertes historiques) émettent ``href`` avec le
   seul échappement HTML — ``javascript:``, ``data:`` et ``/\\evil``
   (antislash = protocole-relatif pour le navigateur) survivent.
   ``empire75.dispatch_notification`` et les ``_safe_link`` de
   views30/views65 acceptent aussi ``/\\evil``. ``safe_href80`` est
   la liste blanche unique à brancher partout.
3. **Thème CSS** : ``views.theme_style_element`` accepte
   ``rgba(999,999,999,1)`` (canaux hors plage, inoffensif mais
   signe d'une validation de forme, pas de valeur).
   ``css_theme_declarations80`` valide les valeurs numériques.
4. Essentiel V7.5 : journal des changements forgeable par un AGENT
   (``empire75.record_change`` n'exige que ``changelog.view``),
   délégation survivant à la rétrogradation du délégant,
   notifications différées visibles avant l'heure de livraison.
   ``strict_int80`` / ``redact_secrets80`` couvrent les bornes et
   l'expurgation de secrets dans journaux et exports.

Rien ici ne prétend être branché tant que le coordinateur ne l'a
pas intégré : voir ``docs/SECURITE_V8.md`` § Branchements.
"""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

# ------------------------------------------------------------------ bornes
MAX_JSON_SCRIPT_BYTES = 262144          # bloc JSON de scène 3D
MAX_HREF_CHARS = 500
MAX_CSS_DECLARATIONS = 64
MAX_REDACT_CHARS = 20000

CSP_NONCE_PLACEHOLDER = "__IMPERIUM_CSP_NONCE__"
_NONCE_RE = re.compile(r"[A-Za-z0-9+/=_-]{16,128}\Z")
_PLACEHOLDER_RE = re.compile(
    r"""nonce\s*=\s*(["'])""" + re.escape(CSP_NONCE_PLACEHOLDER) + r"""\1""")

# Chemin interne : /segment[/segment][?query][#frag], aucun antislash,
# aucun contrôle, aucun espace, aucun schéma. Le premier segment ne
# peut pas être vide (donc ni // ni /\ : protocole-relatif refusé).
_HREF_INTERNE_RE = re.compile(
    r"^/[A-Za-z0-9][A-Za-z0-9/_.~-]*"
    r"(\?[A-Za-z0-9_=&%.+~-]*)?(#[A-Za-z0-9_-]*)?$")


class Hardening80Error(ValueError):
    """Refus propre, message affichable en français."""


# ------------------------------------------------------------- href sûr V8
def safe_href80(value, allow_external_https=False):
    """href sûr ou ``None`` (liste blanche de forme *et* de schéma).

    Refuse : ``javascript:``/``data:``/``vbscript:`` (même obfusqués
    par espaces/contrôles/majuscules), protocole-relatif sous toutes
    ses formes (``//``, ``/\\``, ``\\\\``), antislash partout,
    contrôles, espaces, guillemets, chevrons. Par défaut seuls les
    chemins internes passent ; ``allow_external_https=True`` ajoute
    ``https://hôte[/chemin]`` sans identifiants dans l'URL.
    """
    if not isinstance(value, str):
        return None
    href = value.strip()
    if not href or href != value or len(href) > MAX_HREF_CHARS:
        return None
    if "\\" in href or any(ord(c) <= 0x20 or ord(c) == 0x7F
                           for c in href):
        return None
    if any(c in href for c in "\"'<>`"):
        return None
    if _HREF_INTERNE_RE.match(href):
        return href
    if allow_external_https:
        parts = urlsplit(href)
        try:
            # Lire .port lève ValueError hors bornes (ex. :99999) :
            # un href que le navigateur refusera n'a pas à passer.
            port = parts.port
        except ValueError:
            return None
        if (parts.scheme == "https" and parts.hostname
                and not parts.username and not parts.password
                and (port is None or 1 <= port <= 65535)
                and re.fullmatch(r"[A-Za-z0-9.-]+", parts.hostname)):
            return href
    return None


# ------------------------------------------------- JSON injecté en <script>
def safe_json_script(data, max_bytes=MAX_JSON_SCRIPT_BYTES):
    """JSON sûr pour bloc ``application/json`` ou littéral JS.

    Même contrat que ``views3d.safe_json`` (<, >, & et U+2028/U+2029
    échappés en \\uXXXX, ``allow_nan=False``), plus une borne de
    taille : une scène démesurée est refusée proprement plutôt que
    servie. Le résultat reste du JSON valide (``JSON.parse``).
    """
    try:
        text = json.dumps(data, ensure_ascii=True,
                          separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise Hardening80Error(
            "Données de scène non sérialisables en JSON sûr.") from exc
    text = (text.replace("&", "\\u0026").replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
    if len(text.encode("utf-8")) > max_bytes:
        raise Hardening80Error(
            "Données de scène trop volumineuses pour la page.")
    return text


# ------------------------------------------------------------ nonce strict
def apply_csp_nonce_strict(html_text, nonce):
    """Remplace le marqueur de nonce des vues serveur, rien d'autre.

    Les vues émettent ``<script nonce="__IMPERIUM_CSP_NONCE__">`` /
    ``<style nonce="__IMPERIUM_CSP_NONCE__">`` ; seul ce marqueur
    exact reçoit le nonce de la réponse. Une balise ``<script>``
    issue d'un contenu utilisateur (oubli d'échappement) ne reçoit
    *pas* de nonce et reste bloquée par ``script-src 'nonce-…'`` —
    contrairement à ``security.apply_csp_nonce`` qui la blanchit.
    Retourne ``(html, nombre_de_remplacements)``.
    """
    if not isinstance(nonce, str) or not _NONCE_RE.match(nonce):
        raise Hardening80Error("Nonce CSP invalide.")
    html_out, count = _PLACEHOLDER_RE.subn(
        f'nonce="{nonce}"', str(html_text))
    return html_out, count


def csp_header80(nonce=None, is_tls=False):
    """CSP stricte V8 : aucun ``unsafe-inline``/``unsafe-eval``.

    Identique en esprit à ``security.content_security_policy``
    (déjà sans unsafe-inline en V7.5 : le design passe, voir
    docs/SECURITE_V8.md), avec validation du nonce. Sans nonce,
    script/style à ``'none'`` (réponses JSON/téléchargements).
    ``require-trusted-types-for`` n'est volontairement *pas* ajouté :
    deux ``innerHTML`` subsistent (views.py, palette/salle de
    contrôle) et le navigateur les bloquerait — à activer après
    leur remplacement par ``textContent``/``replaceChildren``.
    """
    if nonce is not None and not _NONCE_RE.match(str(nonce)):
        raise Hardening80Error("Nonce CSP invalide.")
    script = f"'nonce-{nonce}' 'strict-dynamic'" if nonce else "'none'"
    style = f"'nonce-{nonce}'" if nonce else "'none'"
    directives = [
        "default-src 'none'",
        f"script-src {script}",
        f"script-src-elem {script}",
        "script-src-attr 'none'",
        f"style-src {style}",
        f"style-src-elem {style}",
        "style-src-attr 'none'",
        "img-src 'self' data:",
        "font-src 'self' data:",
        "media-src 'self' data:",
        "connect-src 'self'",
        "manifest-src 'self'",
        "worker-src 'self'",
        "object-src 'none'",
        "frame-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
    if is_tls:
        directives.append("upgrade-insecure-requests")
    return "; ".join(directives)


# --------------------------------------------------------- audit HTML / CSP
class _AuditParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.inline_style_attrs = []
        self.event_handler_attrs = []
        self.unsafe_hrefs = []
        self.external_resources = []
        self.unnonced_script_style = []
        self.data_blocks = 0

    def handle_starttag(self, tag, attrs):
        """Examine une balise ouvrante et note ce que la CSP bloquerait :
        attributs style, gestionnaires ``on*``, href dangereux ou
        externes, script/style sans nonce. Ne modifie rien.
        """
        attr = {k.lower(): (v or "") for k, v in attrs}
        if "style" in attr:
            self.inline_style_attrs.append((tag, attr["style"][:80]))
        for name in attr:
            if name.startswith("on") and len(name) > 2:
                self.event_handler_attrs.append((tag, name))
        if tag == "meta" and attr.get("http-equiv", "").lower() == "refresh":
            self.external_resources.append((tag, "refresh",
                                            attr.get("content", "")[:120]))
        if "srcdoc" in attr:
            self.unsafe_hrefs.append((tag, "srcdoc", attr["srcdoc"][:120]))
        for key in ("href", "src", "action", "formaction", "xlink:href",
                    "srcset", "poster", "ping", "data", "background",
                    "cite", "longdesc", "usemap", "manifest"):
            value = attr.get(key, "")
            if not value:
                continue
            low = re.sub(r"[\s\x00-\x1f\x7f]+", "", value).lower()
            if low.startswith(("javascript:", "data:text/html",
                               "vbscript:")) or "\\" in value \
                    or value.startswith("//"):
                self.unsafe_hrefs.append((tag, key, value[:120]))
            elif low.startswith(("http://", "https://")):
                self.external_resources.append((tag, key, value[:120]))
        if tag in ("script", "style"):
            if attr.get("type", "").lower() == "application/json":
                self.data_blocks += 1
            elif "nonce" not in attr:
                self.unnonced_script_style.append(tag)

    handle_startendtag = handle_starttag


def audit_html_csp(html_text):
    """Audit d'un HTML rendu : ce que la CSP stricte bloquerait.

    Analyse réelle (HTMLParser), donc le contenu utilisateur échappé
    (&lt;script&gt;, style=&quot;…) ne fausse pas le verdict.
    Retourne un dict de listes ; tout vide = page compatible CSP
    sans ``unsafe-inline`` (hors blocs JSON, jamais exécutés).
    """
    parser = _AuditParser()
    parser.feed(str(html_text))
    parser.close()
    return {
        "inline_style_attrs": parser.inline_style_attrs,
        "event_handler_attrs": parser.event_handler_attrs,
        "unsafe_hrefs": parser.unsafe_hrefs,
        "external_resources": parser.external_resources,
        "unnonced_script_style": parser.unnonced_script_style,
        "data_blocks": parser.data_blocks,
    }


def html_is_csp_clean(html_text):
    """True si aucun attribut style/handler/href dangereux/externe."""
    report = audit_html_csp(html_text)
    return not (report["inline_style_attrs"]
                or report["event_handler_attrs"]
                or report["unsafe_hrefs"]
                or report["external_resources"])


# ------------------------------------------------------------ thème CSS V8
_CSS_VAR_RE = re.compile(r"^--[a-z][a-z0-9-]{0,40}$")
_CSS_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_CSS_RGBA_RE = re.compile(
    r"^rgba\((\d{1,3}),(\d{1,3}),(\d{1,3}),"
    r"(0(?:\.\d+)?|1(?:\.0+)?|\.\d+)\)$")
_CSS_VARREF_RE = re.compile(r"^var\((--[a-z][a-z0-9-]{0,40})\)$")


def css_color80(value):
    """Couleur CSS sûre (#rrggbb ou rgba bornée) ou ``None``."""
    text = str(value or "").strip()
    if _CSS_HEX_RE.match(text):
        return text.lower()
    match = _CSS_RGBA_RE.match(text.replace(" ", ""))
    if match and all(int(match.group(i)) <= 255 for i in (1, 2, 3)):
        return text.replace(" ", "")
    return None


def css_theme_declarations80(css_text, allowed_vars=None):
    """Déclarations ``--var:valeur`` validées en forme *et* en valeur.

    Remplace le filtre de ``views.theme_style_element`` : canaux
    rgba ≤ 255, alpha ∈ [0,1], aucune ``url()``/``expression()``,
    variables éventuellement restreintes à ``allowed_vars``.
    Toute déclaration non conforme est abandonnée, jamais servie.
    """
    decls = []
    for part in str(css_text or "").split(";"):
        part = part.strip()
        if not part or ":" not in part:
            continue
        name, _, value = part.partition(":")
        name, value = name.strip(), value.strip()
        if not _CSS_VAR_RE.match(name):
            continue
        if allowed_vars is not None and name not in allowed_vars:
            continue
        color = css_color80(value)
        if color is not None:
            decls.append(f"{name}:{color}")
        elif _CSS_VARREF_RE.match(value):
            decls.append(f"{name}:{value}")
        if len(decls) >= MAX_CSS_DECLARATIONS:
            break
    return decls


# ------------------------------------------- bornes et expurgation (V7.5)
def strict_int80(value, low, high, label="Valeur"):
    """Entier strict : booléen, flottant et chaîne sale refusés.

    ``int(True) == 1`` et ``int(1.9) == 1`` sont des pièges classiques
    des validations V7.5 (durée de délégation, identifiants) : ici
    seuls ``int`` natif et chaîne d'entier canonique passent.
    """
    if isinstance(value, bool):
        raise Hardening80Error(f"{label} invalide.")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and re.fullmatch(r"-?\d{1,10}",
                                                 value.strip()):
        number = int(value.strip())
    else:
        raise Hardening80Error(f"{label} invalide.")
    if not low <= number <= high:
        raise Hardening80Error(
            f"{label} hors bornes ({low} à {high}).")
    return number


_SECRET_PATTERNS = (
    # clé=valeur / clé: valeur pour les noms sensibles usuels
    # Authorization: Basic/Bearer <credential> entier d'abord.
    (re.compile(r"(?i)\bAuthorization(\s*:\s*)(?:Basic|Bearer)\s+\S+"),
     r"Authorization\1[expurgé]"),
    (re.compile(
        r"(?i)([\"']?)(password|passwd|mot_de_passe|secret|token|"
        r"api[_-]?key|totp[_-]?secret|recovery[_-]?code|authorization|"
        r"cookie|session|csrf|private[_-]?key)\1(\s*[:=]\s*)"
        r"(?:\"[^\"]*\"|'[^']*'"
        r"|[^\n,;]+?(?=\s+[A-Za-z_][\w.-]*\s*=|[,;\n]|$))"),
     r"\1\2\1\3[expurgé]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
     "Bearer [expurgé]"),
    (re.compile(r"\benc:v1:[A-Za-z0-9+/=:_-]{8,}"), "enc:v1:[expurgé]"),
    # jetons longs type secrets.token_urlsafe / clés API préfixées
    (re.compile(r"\b(?:sk|imp|api)[-_][A-Za-z0-9_-]{16,}\b"),
     "[expurgé]"),
)


def redact_secrets80(text, max_chars=MAX_REDACT_CHARS):
    """Expurge les secrets d'un texte destiné à un journal/export.

    Défense en profondeur pour le journal des changements, l'audit
    et les exports : même si un appelant y glisse une valeur
    sensible, elle ne ressort pas. Borné en longueur, idempotent.
    """
    out = str(text or "")[:max_chars]
    for pattern, replacement in _SECRET_PATTERNS:
        out = pattern.sub(replacement, out)
    return out
