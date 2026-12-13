"""IMPERIUM OS V6.5 « expérience et intelligence » — Gardien des Systèmes.

En résumé, pour un lecteur non technique : ce fichier aide
7874 à proposer des actions utiles (suggestions, rappels),
à résumer des textes, à chercher dans les archives et à
répéter des tâches à dates régulières. Il ne fait qu'utiliser
les données réelles déjà enregistrées dans la base locale.

Bibliothèque standard uniquement, SQLite locale, aucune ressource
externe, aucun fait inventé : chaque suggestion, rappel et widget cite
sa source réelle (table + identifiant + dates lues en base).

Fonctionnalités :
1. Suggestions déterministes de 7874 (échéances, maintenance due,
   objectifs stagnants, décisions en attente, actions en attente,
   boîte de réception, événements proches, notifications non lues).
2. Résumés extractifs (fréquences de mots + position), sans IA,
   explicitement étiquetés « extractif ».
3. Recherche sémantique locale par embeddings Ollama (URL loopback
   uniquement, timeout court, transport injectable pour les tests)
   avec repli lexical honnête et étiqueté si Ollama est indisponible.
   Similarité cosinus en Python pur ; cache d'embeddings en base
   (``v65_embeddings``, clé = modèle + empreinte du contenu).
4. Planification récurrente quotidienne / hebdomadaire / mensuelle
   (calcul pur des occurrences + génération idempotente de tâches,
   interventions de maintenance ou tâches de rapport).
5. Rappels intelligents regroupés, priorisés, anti-doublon
   (une notification par groupe et par jour, clé de déduplication).
6. Tableaux de bord par rôle (filtrage par permissions réelles) et
   bureau de l'Empereur enrichi.
7. Données de présentation plein écran (le rendu vit dans views65).

Schéma : tables additives ``v65_*`` créées par ``ensure_schema``
(idempotent, ne touche pas à ``PRAGMA user_version`` : le coordinateur
décidera du passage en schéma v9 et du câblage routes/navigation).

Routes à câbler par le coordinateur (méthode, chemin, permission) :
- GET  /v65                     v65.view        -> views65.hub_page
- GET  /v65/suggestions         suggestions.view-> views65.suggestions_page
- GET  /v65/resume              v65.view        -> views65.summary_page
- POST /v65/resume              v65.view        (texte ou kind+ref_id)
- GET  /v65/recherche           semantic.view   -> views65.semantic_page (?q=)
- GET  /v65/recurrences         recurrence.use  -> views65.recurrence_page
- POST /v65/recurrences         recurrence.manage (création de règle)
- POST /v65/recurrences/basculer recurrence.manage (activer/désactiver)
- POST /v65/recurrences/generer recurrence.manage (génération idempotente)
- GET  /v65/rappels             reminders.use   -> views65.reminders_page
- POST /v65/rappels/envoyer     reminders.use   (notifications groupées)
- GET  /v65/tableau             v65.view        -> views65.dashboard_page
- GET  /v65/bureau              v65.view + rôle EMPEREUR (service)
- GET  /v65/presentation        presentation.view (HTML autonome views65)
"""
from __future__ import annotations

import calendar as _calendar
import hashlib
import ipaddress
import json
import math
import re
import sqlite3
import threading
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

from .db import iso, normalize_text, utcnow
from .hardening55 import HardeningError, validate_model_name, validate_ollama_url
from .hardening60 import ollama_url_is_base
from .modules import CONFIDENTIAL_CATEGORY

# Permissions V6.5 par rôle — à fusionner telles quelles dans
# identity.PERMISSIONS par le coordinateur. Sans fusion, le service
# retombe sur cette table (même contrat que la V6.0) : rien n'est
# ouvert au-delà de ce qui est déclaré ici. La gestion des récurrences
# (création/génération d'objets réels) reste EMPEREUR/ADMINISTRATEUR.
_READ_65 = {"v65.view", "suggestions.view", "semantic.view",
            "recurrence.use", "reminders.use", "presentation.view"}
_MANAGE_65 = {"recurrence.manage"}
PERMISSIONS_65 = {
    "EMPEREUR": frozenset(_READ_65 | _MANAGE_65),
    "ADMINISTRATEUR": frozenset(_READ_65 | _MANAGE_65),
    "AGENT": frozenset(_READ_65),
}

SCHEMA_V65 = """
CREATE TABLE IF NOT EXISTS v65_recurrence_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    target_kind TEXT NOT NULL DEFAULT 'tache'
        CHECK (target_kind IN ('tache','maintenance','rapport')),
    equipment_id INTEGER REFERENCES equipment(id) ON DELETE SET NULL,
    frequency TEXT NOT NULL
        CHECK (frequency IN ('quotidienne','hebdomadaire','mensuelle')),
    interval_n INTEGER NOT NULL DEFAULT 1 CHECK (interval_n BETWEEN 1 AND 52),
    weekday INTEGER CHECK (weekday IS NULL OR weekday BETWEEN 0 AND 6),
    month_day INTEGER CHECK (month_day IS NULL OR month_day BETWEEN 1 AND 31),
    start_date TEXT NOT NULL,
    until_date TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'Normale'
        CHECK (priority IN ('Basse','Normale','Haute','Impériale')),
    notes TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    last_generated TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS v65_recurrence_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id INTEGER NOT NULL REFERENCES v65_recurrence_rules(id)
        ON DELETE CASCADE,
    occurrence_date TEXT NOT NULL,
    created_kind TEXT NOT NULL DEFAULT '',
    created_ref INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE(rule_id, occurrence_date)
);
CREATE TABLE IF NOT EXISTS v65_reminder_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dedup_key TEXT NOT NULL,
    notification_id INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE(user_id, dedup_key)
);
CREATE TABLE IF NOT EXISTS v65_embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    ref_id TEXT NOT NULL,
    model TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    vector_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(kind, ref_id, model, content_hash)
);
CREATE INDEX IF NOT EXISTS idx_v65_rules_enabled
    ON v65_recurrence_rules(enabled, frequency);
CREATE INDEX IF NOT EXISTS idx_v65_runs_rule
    ON v65_recurrence_runs(rule_id, occurrence_date);
CREATE INDEX IF NOT EXISTS idx_v65_reminder_user
    ON v65_reminder_keys(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_v65_embeddings_lookup
    ON v65_embeddings(kind, ref_id, model);
"""

# Bornes dures (anti-DoS, cohérentes avec les versions précédentes).
MAX_SUGGESTIONS = 100
MAX_SUMMARY_CHARS = 200_000
MAX_SUMMARY_SENTENCES = 12
MAX_QUERY_CHARS = 500
MAX_CORPUS = 200          # documents candidats à l'embedding par recherche
MAX_EMBED_BATCH = 32
MAX_EMBED_TEXT_CHARS = 4_000
MAX_EMBED_DIM = 4_096
MAX_EMBED_RESPONSE_BYTES = 8 * 1024 * 1024
EMBED_TIMEOUT_DEFAULT = 3.0
EMBED_TIMEOUT_MAX = 10.0
MAX_OCCURRENCES_PER_RUN = 62
# V7 : plafonds globaux d'un appel generate_due. Sans eux, 500 règles
# × 62 occurrences = 31 000 transactions en une requête (DoS, même
# par un compte privilégié ou par accident avec un horizon de 366 j).
# Au-delà, le reste est compté « skipped » et un nouvel appel
# (idempotent) continue le travail.
MAX_GENERATED_PER_CALL = 500
MAX_GENERATION_ATTEMPTS_PER_CALL = 5000
# V7 : recherches sémantiques simultanées bornées. Chaque recherche
# peut enchaîner ~7 lots d'embeddings à timeout de plusieurs
# secondes ; sans porte, des requêtes répétées (AGENT compris)
# satureraient les 64 fils du serveur. Au-delà : repli lexical
# étiqueté, jamais d'attente ni d'erreur opaque.
MAX_CONCURRENT_SEMANTIC = 2
MAX_RULES = 500
DEFAULT_EMBED_MODEL = "nomic-embed-text"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"

FREQUENCIES = ("quotidienne", "hebdomadaire", "mensuelle")
TARGET_KINDS = ("tache", "maintenance", "rapport")
PRIORITIES = ("Basse", "Normale", "Haute", "Impériale")
WEEKDAYS_FR = ("lundi", "mardi", "mercredi", "jeudi", "vendredi",
               "samedi", "dimanche")

# Liens internes connus (liste blanche : jamais d'URL venue des données).
LINKS = {
    "tache": "/tasks", "objectif": "/goals", "maintenance": "/maintenance",
    "decision": "/decisions", "document": "/archives",
    "notification": "/notifications", "evenement": "/calendar",
    "action": "/actions", "inbox": "/inbox", "note": "/notes",
}


class V65Error(ValueError):
    """Erreur métier V6.5, message affichable en français."""


def ensure_schema(db):
    """Crée les tables v65_* si absentes. Idempotent, sans perte,
    ne touche pas à PRAGMA user_version (coordination schéma v9)."""
    for statement in SCHEMA_V65.split(";"):
        statement = statement.strip()
        if statement:
            db.execute(statement)


# --------------------------------------------------------------------- dates
def parse_day(value):
    """Date AAAA-MM-JJ depuis une date ISO ou un horodatage ISO, sinon None."""
    text = str(value or "").strip()[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _today(today=None):
    if isinstance(today, datetime):
        return today.date()
    if isinstance(today, date):
        return today
    parsed = parse_day(today)
    return parsed or datetime.now(timezone.utc).date()


def _clean(value, limit=500):
    if value is None:
        return ""
    return str(value).strip()[:limit]


def _bounded_int(value, default, low, high):
    """Entier borné sans lever : valeur illisible -> ``default``.

    POURQUOI booléen et infini rejetés : ``True`` vaudrait 1 et
    ``int(float("inf"))`` lève OverflowError ; ni l'un ni l'autre
    n'est un nombre saisi par l'utilisateur (même règle que
    empire80_core et empire3d._safe_int).
    """
    if isinstance(value, bool):
        return default
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def _days_label(delta):
    """« en retard de 3 j », « aujourd'hui », « dans 2 j » (delta signé)."""
    if delta < 0:
        return f"en retard de {-delta} j"
    if delta == 0:
        return "aujourd'hui"
    if delta == 1:
        return "demain"
    return f"dans {delta} j"


# ------------------------------------------------------- 2. résumé extractif
_STOPWORDS = frozenset(normalize_text(w) for w in (
    "le la les un une des de du au aux et ou mais donc car ni que qui quoi "
    "dont où ce cet cette ces il elle ils elles nous vous je tu on ne pas "
    "plus pour par avec sans sur sous dans en à est sont être avoir été "
    "fait faire comme aussi très peu tout toute tous toutes même alors "
    "ainsi entre chez vers depuis pendant avant après lors lorsque quand "
    "si se sa son ses leur leurs mon ma mes ton ta tes notre nos votre vos "
    "y d l s n c qu auxquel auquel laquelle lesquels lesquelles ceci cela "
    "celui celle ceux celles autre autres chaque aucun aucune certains"
).split())

_SENTENCE_RE = re.compile(r"[^.!?…\n]+[.!?…]+|[^.!?…\n]+$", re.UNICODE)
_WORD_RE = re.compile(r"[a-z0-9à-ÿœæ']+", re.UNICODE)


def split_sentences(text):
    """Découpe en phrases (ponctuation finale ou saut de ligne)."""
    text = str(text or "")
    sentences = []
    for chunk in text.split("\n"):
        chunk = chunk.strip(" \t\r-*•#")
        if not chunk:
            continue
        for match in _SENTENCE_RE.findall(chunk):
            sentence = " ".join(match.split()).strip()
            if len(sentence) >= 3:
                sentences.append(sentence)
    return sentences


def extractive_summary(text, max_sentences=3, max_chars=1200):
    """Résumé extractif déterministe, sans IA.

    Score d'une phrase = somme des fréquences normalisées de ses mots
    significatifs (hors mots-outils), pondérée par la racine de sa
    longueur, plus un bonus de position décroissant. À score égal,
    l'ordre d'origine tranche ; les phrases retenues sont restituées
    dans l'ordre du texte, mot pour mot (aucune reformulation).
    """
    raw = str(text or "")[:MAX_SUMMARY_CHARS]
    max_sentences = _bounded_int(max_sentences, 3, 1, MAX_SUMMARY_SENTENCES)
    max_chars = _bounded_int(max_chars, 1200, 80, 20_000)
    sentences = split_sentences(raw)
    words_total = len(_WORD_RE.findall(normalize_text(raw)))
    base = {"method": "extractif", "label": "Résumé extractif (sans IA)",
            "sentence_count": len(sentences), "word_count": words_total,
            "sentences": [], "summary": "", "truncated": False}
    if not sentences:
        return base
    tokenised = []
    frequencies = Counter()
    for sentence in sentences:
        tokens = [t for t in _WORD_RE.findall(normalize_text(sentence))
                  if len(t) > 2 and t not in _STOPWORDS]
        tokenised.append(tokens)
        frequencies.update(set(tokens))
    top = max(frequencies.values()) if frequencies else 1
    scored = []
    for index, (sentence, tokens) in enumerate(zip(sentences, tokenised)):
        if tokens:
            score = sum(frequencies[t] / top for t in tokens) \
                / math.sqrt(len(tokens))
        else:
            score = 0.0
        score += 0.35 / (1 + index)          # bonus de position
        if index == 0:
            score += 0.15                    # phrase d'ouverture
        scored.append((score, index, sentence))
    ranked = sorted(scored, key=lambda item: (-item[0], item[1]))
    chosen = []
    length = 0
    for _score, index, sentence in ranked:
        if len(chosen) >= max_sentences:
            break
        extra = len(sentence) + (1 if chosen else 0)
        if length + extra > max_chars:
            if not chosen:
                # Phrase unique plus longue que la borne : tronquée
                # proprement à un mot, et signalée comme telle.
                cut = sentence[:max_chars].rsplit(" ", 1)[0].rstrip()
                chosen.append((index, cut or sentence[:max_chars]))
                base["truncated"] = True
            continue
        chosen.append((index, sentence))
        length += extra
    chosen.sort()
    base["sentences"] = [s for _i, s in chosen]
    base["summary"] = " ".join(base["sentences"])
    base["truncated"] = base["truncated"] or len(chosen) < len(sentences)
    return base


# ------------------------------------------------- 3. cosinus + Ollama local
def cosine_similarity(a, b):
    """Similarité cosinus en Python pur. Vecteurs invalides -> 0.0."""
    try:
        va = [float(x) for x in a]
        vb = [float(x) for x in b]
    except (TypeError, ValueError):
        return 0.0
    if not va or len(va) != len(vb):
        return 0.0
    if not all(math.isfinite(x) for x in va + vb):
        return 0.0
    # POURQUOI mettre à l'échelle : avec des composantes proches de
    # 1e308, les carrés débordent en infini et inf/inf donne NaN,
    # que le bornage final transformait en 1.0 même pour des
    # vecteurs opposés. Diviser par le maximum ne change pas
    # l'angle, donc pas la similarité.
    scale = max(max(abs(x) for x in va), max(abs(y) for y in vb))
    if scale == 0.0:
        return 0.0
    va = [x / scale for x in va]
    vb = [y / scale for y in vb]
    dot = sum(x * y for x, y in zip(va, vb))
    norm_a = math.sqrt(sum(x * x for x in va))
    norm_b = math.sqrt(sum(y * y for y in vb))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def _is_loopback_url(url):
    """URL locale stricte : loopback uniquement (127.0.0.0/8, ::1,
    localhost). Le réseau privé LAN est refusé pour les embeddings :
    le contenu des archives ne quitte pas la machine."""
    host = (urlparse(url).hostname or "").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _is_base_url(url):
    """Base http(s)://hôte:port sans chemin/requête/fragment ni
    identifiants (même exigence que hardening60, qui rejette ::1)."""
    parsed = urlparse(str(url or ""))
    try:
        port = parsed.port
    except ValueError:
        return False
    return bool(parsed.scheme in ("http", "https") and parsed.netloc
                and not parsed.username and not parsed.password
                and parsed.path in ("", "/") and not parsed.query
                and not parsed.fragment
                and (port is None or 1 <= port <= 65535))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse toute redirection HTTP (anti-SSRF, voir redirect_request)."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Bloque la redirection : retourner None fait échouer l'appel."""
        return None  # une redirection locale ne doit pas devenir un SSRF


def _default_transport(url, payload, timeout):
    """POST JSON borné, sans redirection. Retourne le dict JSON décodé."""
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(request, timeout=timeout) as response:
        raw = response.read(MAX_EMBED_RESPONSE_BYTES + 1)
    if len(raw) > MAX_EMBED_RESPONSE_BYTES:
        raise V65Error("Réponse Ollama trop volumineuse : coupée.")
    decoded = json.loads(raw.decode("utf-8", "replace"))
    if not isinstance(decoded, dict):
        raise V65Error("Réponse Ollama malformée : objet JSON attendu.")
    return decoded


class OllamaEmbedder:
    """Client d'embeddings Ollama local, transport injectable.

    ``transport(url, payload, timeout) -> dict`` : les tests injectent
    un faux transport, aucun appel réseau réel n'a lieu en test.
    L'URL est validée deux fois (validate_ollama_url existant, puis
    loopback strict) et doit être une base sans chemin.
    """

    def __init__(self, base_url=DEFAULT_OLLAMA_URL,
                 model=DEFAULT_EMBED_MODEL, timeout=EMBED_TIMEOUT_DEFAULT,
                 transport=None):
        raw_url = str(base_url or DEFAULT_OLLAMA_URL).strip().rstrip("/")
        try:
            url = validate_ollama_url(raw_url)
        except HardeningError as exc:
            # Le validateur historique rejette ::1 (classé réservé) :
            # un loopback IPv6 explicite reste local, on l'accepte
            # après les mêmes contrôles de forme ci-dessous.
            if not (_is_loopback_url(raw_url) and _is_base_url(raw_url)):
                raise V65Error(str(exc)) from exc
            url = raw_url
        try:
            model = validate_model_name(model or DEFAULT_EMBED_MODEL)
        except HardeningError as exc:
            raise V65Error(str(exc)) from exc
        if not (ollama_url_is_base(url)
                or (_is_loopback_url(url) and _is_base_url(url))):
            raise V65Error(
                "URL Ollama invalide : base http(s)://hôte:port attendue, "
                "sans chemin (ex. http://127.0.0.1:11434).")
        if not _is_loopback_url(url):
            raise V65Error(
                "URL Ollama refusée pour les embeddings : loopback "
                "uniquement (127.0.0.1, ::1 ou localhost), le contenu "
                "des archives ne quitte pas cette machine.")
        self.base_url = url.rstrip("/")
        self.model = model
        # POURQUOI fini exigé : NaN/infini/booléen ne sont pas un
        # délai ; sans ce garde, NaN aboutissait au plafond par
        # accident des comparaisons, pas par décision.
        if isinstance(timeout, bool):
            timeout = EMBED_TIMEOUT_DEFAULT
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            timeout = EMBED_TIMEOUT_DEFAULT
        if not math.isfinite(timeout):
            timeout = EMBED_TIMEOUT_DEFAULT
        self.timeout = max(0.5, min(EMBED_TIMEOUT_MAX, timeout))
        self.transport = transport or _default_transport

    def embed(self, texts):
        """Vecteurs pour une liste de textes (bornée, lots de 32).

        Lève V65Error avec une cause lisible si Ollama est injoignable
        ou répond mal : l'appelant décide du repli, rien n'est inventé.
        """
        # POURQUOI refuser une chaîne : itérer « texte » donnerait
        # un vecteur par caractère, silencieusement faux.
        if isinstance(texts, (str, bytes)):
            raise V65Error("Embeddings : liste de textes attendue.")
        texts = [_clean(t, MAX_EMBED_TEXT_CHARS) or " " for t in texts]
        if not texts:
            return []
        vectors = []
        for start in range(0, len(texts), MAX_EMBED_BATCH):
            batch = texts[start:start + MAX_EMBED_BATCH]
            payload = {"model": self.model, "input": batch}
            try:
                data = self.transport(
                    self.base_url + "/api/embed", payload, self.timeout)
            except V65Error:
                raise
            except Exception as exc:  # réseau, HTTP, JSON, timeout…
                raise V65Error(
                    f"Ollama injoignable ou en erreur ({type(exc).__name__}"
                    f" : {str(exc)[:200]}).") from exc
            vectors.extend(self._parse(data, len(batch)))
        return vectors

    @staticmethod
    def _parse(data, expected):
        if not isinstance(data, dict):
            raise V65Error("Réponse Ollama malformée : objet JSON attendu.")
        if data.get("error"):
            raise V65Error("Ollama a renvoyé une erreur : "
                           + str(data["error"])[:300])
        raw = data.get("embeddings")
        if raw is None and isinstance(data.get("embedding"), list):
            raw = [data["embedding"]]  # ancien format /api/embeddings
        if not isinstance(raw, list) or len(raw) != expected:
            raise V65Error(
                "Réponse Ollama malformée : liste d'embeddings de la "
                "bonne longueur attendue.")
        vectors = []
        dimension = None
        for vector in raw:
            if (not isinstance(vector, list) or not vector
                    or len(vector) > MAX_EMBED_DIM):
                raise V65Error("Vecteur d'embedding invalide ou trop grand.")
            try:
                numbers = [float(x) for x in vector]
            except (TypeError, ValueError) as exc:
                raise V65Error("Vecteur d'embedding non numérique.") from exc
            if not all(math.isfinite(x) for x in numbers):
                raise V65Error("Vecteur d'embedding non fini (NaN/infini).")
            if dimension is None:
                dimension = len(numbers)
            elif len(numbers) != dimension:
                raise V65Error("Dimensions d'embeddings incohérentes.")
            vectors.append(numbers)
        return vectors


# ------------------------------------------------ 4. récurrence (logique pure)
def validate_rule(rule):
    """Normalise/valide une règle de récurrence (dict). Lève V65Error.

    Champs : title, target_kind, frequency, interval_n, weekday
    (hebdomadaire, 0=lundi), month_day (mensuelle, borné au dernier
    jour du mois), start_date, until_date (optionnelle), priority.
    """
    if not isinstance(rule, dict):
        raise V65Error("Règle de récurrence illisible.")
    title = _clean(rule.get("title"), 200)
    if not title:
        raise V65Error("Le titre de la règle est obligatoire.")
    frequency = _clean(rule.get("frequency"), 30).lower()
    if frequency not in FREQUENCIES:
        raise V65Error("Fréquence inconnue : quotidienne, hebdomadaire "
                       "ou mensuelle.")
    target = _clean(rule.get("target_kind") or "tache", 30).lower()
    if target not in TARGET_KINDS:
        raise V65Error("Type de cible inconnu : tache, maintenance "
                       "ou rapport.")
    start = parse_day(rule.get("start_date"))
    if start is None:
        raise V65Error("Date de début invalide (AAAA-MM-JJ attendu).")
    until = None
    if _clean(rule.get("until_date"), 10):
        until = parse_day(rule.get("until_date"))
        if until is None or until < start:
            raise V65Error("Date de fin invalide ou antérieure au début.")
    interval = _bounded_int(rule.get("interval_n"), 1, 1, 52)
    weekday = rule.get("weekday")
    if frequency == "hebdomadaire":
        weekday = start.weekday() if weekday in (None, "") \
            else _bounded_int(weekday, start.weekday(), 0, 6)
    else:
        weekday = None
    month_day = rule.get("month_day")
    if frequency == "mensuelle":
        month_day = start.day if month_day in (None, "") \
            else _bounded_int(month_day, start.day, 1, 31)
    else:
        month_day = None
    priority = _clean(rule.get("priority") or "Normale", 20)
    if priority not in PRIORITIES:
        priority = "Normale"
    equipment_id = rule.get("equipment_id")
    equipment_id = _bounded_int(equipment_id, 0, 0, 10 ** 9) or None
    if target == "maintenance" and not equipment_id:
        raise V65Error("Une récurrence de maintenance exige un équipement.")
    return {"title": title, "target_kind": target,
            "equipment_id": equipment_id, "frequency": frequency,
            "interval_n": interval, "weekday": weekday,
            "month_day": month_day, "start_date": start.isoformat(),
            "until_date": until.isoformat() if until else "",
            "priority": priority, "notes": _clean(rule.get("notes"), 1000)}


def _occurrence_on_or_after(rule, day):
    """Première occurrence >= day (et >= début), ou None si terminée."""
    start = parse_day(rule["start_date"])
    until = parse_day(rule.get("until_date"))
    floor = max(day, start)
    frequency = rule["frequency"]
    interval = max(1, int(rule.get("interval_n") or 1))
    if frequency == "quotidienne":
        offset = (floor - start).days
        steps = -(-offset // interval)  # plafond
        candidate = start + timedelta(days=steps * interval)
    elif frequency == "hebdomadaire":
        weekday = rule.get("weekday")
        weekday = start.weekday() if weekday is None else int(weekday)
        # Ancre : le lundi de la semaine de la première occurrence
        # (>= début), pour que l'intervalle compte depuis elle.
        first = start + timedelta(days=(weekday - start.weekday()) % 7)
        anchor = first - timedelta(days=weekday)
        target = floor + timedelta(days=(weekday - floor.weekday()) % 7)
        weeks = (target - anchor).days // 7
        if weeks % interval:
            target += timedelta(days=7 * (interval - weeks % interval))
        candidate = target
        if candidate < start:  # 1re semaine, jour déjà passé avant début
            candidate += timedelta(days=7 * interval)
    else:  # mensuelle, jour borné au dernier jour du mois
        month_day = rule.get("month_day") or start.day
        year, month = floor.year, floor.month
        for _ in range(2400):  # borne dure : 200 ans de balayage max
            months = (year - start.year) * 12 + (month - start.month)
            if months >= 0 and months % interval == 0:
                last = _calendar.monthrange(year, month)[1]
                candidate = date(year, month, min(int(month_day), last))
                if candidate >= floor:
                    break
            month += 1
            if month > 12:
                month, year = 1, year + 1
        else:
            return None
    if until and candidate > until:
        return None
    return candidate


def next_occurrences(rule, after=None, count=5):
    """Prochaines occurrences strictement après ``after`` (défaut :
    avant le début, donc dès la première). Liste de dates ISO."""
    rule = validate_rule(rule)
    count = _bounded_int(count, 5, 1, 366)
    cursor = parse_day(after)
    cursor = (cursor + timedelta(days=1)) if cursor \
        else parse_day(rule["start_date"])
    result = []
    while len(result) < count:
        occurrence = _occurrence_on_or_after(rule, cursor)
        if occurrence is None:
            break
        result.append(occurrence.isoformat())
        cursor = occurrence + timedelta(days=1)
    return result


def occurrences_between(rule, first, last):
    """Occurrences dans [first, last] inclus, bornées à 366."""
    rule = validate_rule(rule)
    first, last = parse_day(first), parse_day(last)
    if first is None or last is None or last < first:
        return []
    result = []
    cursor = first
    while len(result) < 366:
        occurrence = _occurrence_on_or_after(rule, cursor)
        if occurrence is None or occurrence > last:
            break
        result.append(occurrence.isoformat())
        cursor = occurrence + timedelta(days=1)
    return result


def describe_rule(rule):
    """Description française lisible d'une règle validée."""
    rule = validate_rule(rule)
    interval = rule["interval_n"]
    if rule["frequency"] == "quotidienne":
        when = "chaque jour" if interval == 1 else f"tous les {interval} jours"
    elif rule["frequency"] == "hebdomadaire":
        day = WEEKDAYS_FR[rule["weekday"]]
        when = f"chaque {day}" if interval == 1 \
            else f"un {day} sur {interval}"
    else:
        when = f"le {rule['month_day']} de chaque mois" if interval == 1 \
            else f"le {rule['month_day']} tous les {interval} mois"
    text = f"{rule['title']} — {when}, à partir du {rule['start_date']}"
    if rule["until_date"]:
        text += f", jusqu'au {rule['until_date']}"
    return text + "."


# ------------------------------------------------------- 5. rappels (pur)
def group_reminders(items):
    """Regroupe/priorise/anti-doublonne une liste de rappels bruts.

    Chaque item : {kind, ref, title, urgency (0-100), due, link}.
    Doublons (kind, ref) fusionnés en gardant l'urgence maximale ;
    groupes triés par urgence décroissante puis échéance.
    """
    unique = {}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        key = (str(item.get("kind") or ""), str(item.get("ref") or ""))
        urgency = _bounded_int(item.get("urgency"), 0, 0, 100)
        current = unique.get(key)
        if current is None or urgency > current["urgency"]:
            unique[key] = {**item, "urgency": urgency}
    groups = {}
    for item in unique.values():
        groups.setdefault(item["kind"], []).append(item)
    result = []
    for kind, members in groups.items():
        members.sort(key=lambda m: (-m["urgency"], str(m.get("due") or ""),
                                    str(m.get("title") or "")))
        result.append({
            "kind": kind, "items": members, "count": len(members),
            "urgency": max(m["urgency"] for m in members),
            "due": min((str(m.get("due")) for m in members
                        if m.get("due")), default=""),
            "link": members[0].get("link") or LINKS.get(kind, "/v65"),
        })
    result.sort(key=lambda g: (-g["urgency"], g["due"] or "9999", g["kind"]))
    return result


# ------------------------------------------------------------------ service
class V65Service:
    """Logique métier V6.5. Lectures filtrées par permissions réelles,
    écritures auditées sans contenu sensible."""

    def __init__(self, db, embedder=None):
        self.db = db
        ensure_schema(db)
        # Embedder injectable (tests) ; sinon construit à la demande
        # depuis les réglages Ollama existants (settings ollama_url).
        self._embedder = embedder
        self._semantic_gate = threading.BoundedSemaphore(
            MAX_CONCURRENT_SEMANTIC)

    @staticmethod
    def _require(user, permission):
        if user is None or not getattr(user, "is_active", False):
            raise V65Error("Session inactive : reconnectez-vous, "
                           "s'il vous plaît.")
        if user.can(permission):
            return
        if permission in PERMISSIONS_65.get(user.role, frozenset()):
            return
        raise V65Error("Votre rôle ne vous autorise pas cette action.")

    @staticmethod
    def _can(user, permission):
        return bool(user is not None and getattr(user, "is_active", False)
                    and (user.can(permission)
                         or permission in PERMISSIONS_65.get(
                             user.role, frozenset())))

    def _rows(self, sql, params=()):
        try:
            return [dict(r) for r in self.db.query(sql, params)]
        except sqlite3.Error:
            return []

    def _count(self, sql, params=()):
        try:
            row = self.db.query_one(sql, params)
            return int(row[0]) if row else 0
        except sqlite3.Error:
            return 0

    # ------------------------------------------------ 1. suggestions 7874
    def suggestions(self, user, today=None, limit=30):
        """Suggestions déterministes et sourcées, triées par score.

        Chaque suggestion : {kind, score, severity, title, detail,
        source_table, source_id, due, link, action}. Aucun fait n'est
        affirmé sans ligne réelle correspondante ; les domaines sont
        filtrés par les permissions de l'utilisateur.
        """
        self._require(user, "suggestions.view")
        day = _today(today)
        limit = _bounded_int(limit, 30, 1, MAX_SUGGESTIONS)
        found = []

        def add(kind, score, title, detail, table, ref, due, action):
            """Ajoute une suggestion sourcée, avec sa gravité déduite du score."""
            found.append({
                "kind": kind, "score": int(score),
                "severity": ("critique" if score >= 85 else
                             "haute" if score >= 65 else
                             "normale" if score >= 40 else "basse"),
                "title": title, "detail": detail, "source_table": table,
                "source_id": ref, "due": due or "",
                "link": LINKS.get(kind, "/v65"), "action": action})

        priority_bonus = {"Impériale": 20, "Haute": 12, "Normale": 5,
                          "Basse": 0}
        if self._can(user, "tasks.view"):
            for row in self._rows(
                    "SELECT id, title, due_at, priority, status FROM tasks"
                    " WHERE deleted_at IS NULL"
                    " AND status IN ('À faire','En cours')"
                    " AND due_at IS NOT NULL AND due_at != ''"
                    " ORDER BY due_at LIMIT 200"):
                due = parse_day(row["due_at"])
                if due is None:
                    continue
                delta = (due - day).days
                if delta > 7:
                    continue
                score = (95 if delta < 0 else 80 if delta == 0 else
                         65 if delta <= 2 else 45)
                score += priority_bonus.get(row["priority"], 0)
                add("tache", min(100, score),
                    f"Tâche « {row['title']} » {_days_label(delta)}",
                    f"Échéance {due.isoformat()}, priorité "
                    f"{row['priority']}, statut {row['status']} "
                    f"(tâche #{row['id']}).",
                    "tasks", row["id"], due.isoformat(),
                    "Ouvrir vos tâches")
        if self._can(user, "maintenance.view"):
            criticality_bonus = {"Critique": 15, "Haute": 10,
                                 "Normale": 4, "Basse": 0}
            for row in self._rows(
                    "SELECT id, name, criticality, status, next_service"
                    " FROM equipment WHERE next_service != ''"
                    " ORDER BY next_service LIMIT 200"):
                due = parse_day(row["next_service"])
                if due is None or (due - day).days > 14:
                    continue
                delta = (due - day).days
                score = 90 if delta < 0 else 75 if delta <= 2 else 50
                if row["status"] == "En panne":
                    score += 10
                add("maintenance",
                    min(100, score + criticality_bonus.get(
                        row["criticality"], 0)),
                    f"Maintenance « {row['name']} » {_days_label(delta)}",
                    f"Prochain entretien {due.isoformat()}, criticité "
                    f"{row['criticality']}, statut {row['status']} "
                    f"(équipement #{row['id']}).",
                    "equipment", row["id"], due.isoformat(),
                    "Ouvrir la maintenance")
            for row in self._rows(
                    "SELECT i.id, i.title, i.planned_date, e.name AS eq"
                    " FROM interventions i JOIN equipment e"
                    " ON e.id = i.equipment_id"
                    " WHERE i.status IN ('Planifiée','En cours')"
                    " AND i.planned_date != ''"
                    " ORDER BY i.planned_date LIMIT 100"):
                due = parse_day(row["planned_date"])
                if due is None or (due - day).days > 3:
                    continue
                delta = (due - day).days
                add("maintenance", 88 if delta < 0 else 70,
                    f"Intervention « {row['title']} » {_days_label(delta)}",
                    f"Planifiée le {due.isoformat()} sur « {row['eq']} » "
                    f"(intervention #{row['id']}).",
                    "interventions", row["id"], due.isoformat(),
                    "Ouvrir la maintenance")
        if self._can(user, "goals.view"):
            for row in self._rows(
                    "SELECT id, title, project, progress, target_date,"
                    " updated_at FROM goals WHERE status = 'EN COURS'"
                    " ORDER BY updated_at LIMIT 200"):
                updated = parse_day(row["updated_at"])
                target = parse_day(row["target_date"])
                stagnant = updated and (day - updated).days >= 30 \
                    and int(row["progress"] or 0) < 100
                if target and (target - day).days <= 14:
                    delta = (target - day).days
                    add("objectif", 85 if delta < 0 else 60,
                        f"Objectif « {row['title']} » : cible "
                        f"{_days_label(delta)}",
                        f"Progression {row['progress']} %, projet "
                        f"{row['project']}, cible {target.isoformat()} "
                        f"(objectif #{row['id']}).",
                        "goals", row["id"], target.isoformat(),
                        "Ouvrir vos objectifs")
                elif stagnant:
                    add("objectif", 55,
                        f"Objectif « {row['title']} » sans mise à jour "
                        f"depuis {(day - updated).days} j",
                        f"Progression {row['progress']} %, projet "
                        f"{row['project']}, dernière mise à jour "
                        f"{updated.isoformat()} (objectif #{row['id']}).",
                        "goals", row["id"], "",
                        "Ouvrir vos objectifs")
        if self._can(user, "decisions.view"):
            for row in self._rows(
                    "SELECT id, title, status, decision_date, updated_at"
                    " FROM decisions WHERE deleted_at IS NULL"
                    " AND status IN ('PROPOSÉ','À VÉRIFIER')"
                    " ORDER BY updated_at LIMIT 100"):
                updated = parse_day(row["updated_at"]) \
                    or parse_day(row["decision_date"])
                age = (day - updated).days if updated else 0
                if age < 7:
                    continue
                add("decision", 78 if age >= 30 else 58,
                    f"Décision « {row['title']} » en attente depuis "
                    f"{age} j",
                    f"Statut {row['status']}, datée du "
                    f"{row['decision_date']} (décision #{row['id']}).",
                    "decisions", row["id"], "", "Ouvrir les décisions")
        if self._can(user, "archives.view"):
            clause, params = "", ()
            if not user.can("archives.confidential"):
                clause, params = " AND category != ?", \
                    (CONFIDENTIAL_CATEGORY,)
            for row in self._rows(
                    "SELECT id, title, status, updated_at FROM documents"
                    " WHERE deleted_at IS NULL AND status = 'À VÉRIFIER'"
                    + clause + " ORDER BY updated_at LIMIT 50", params):
                updated = parse_day(row["updated_at"])
                age = (day - updated).days if updated else 0
                if age < 14:
                    continue
                add("document", 52,
                    f"Document « {row['title']} » à vérifier depuis "
                    f"{age} j",
                    f"Statut {row['status']}, mis à jour le "
                    f"{str(row['updated_at'])[:10]} "
                    f"(document #{row['id']}).",
                    "documents", row["id"], "", "Ouvrir les archives")
        if self._can(user, "actions.manage"):
            for row in self._rows(
                    "SELECT id, title, kind, created_at FROM pending_actions"
                    " WHERE status = 'En attente'"
                    " ORDER BY created_at LIMIT 50"):
                created = parse_day(row["created_at"])
                age = (day - created).days if created else 0
                add("action", 82,
                    f"Action en attente de validation : « {row['title']} »",
                    f"Type {row['kind']}, créée le "
                    f"{str(row['created_at'])[:10]} "
                    f"(action #{row['id']}, en attente depuis {age} j).",
                    "pending_actions", row["id"], "",
                    "Ouvrir les actions en attente")
        if self._can(user, "inbox.view"):
            for row in self._rows(
                    "SELECT id, title, deadline, created_at FROM inbox_items"
                    " WHERE status = 'À traiter'"
                    " ORDER BY created_at LIMIT 50"):
                deadline = parse_day(row["deadline"])
                created = parse_day(row["created_at"])
                age = (day - created).days if created else 0
                if deadline and (deadline - day).days <= 3:
                    delta = (deadline - day).days
                    add("inbox", 80 if delta < 0 else 62,
                        f"Élément à traiter « {row['title']} » : échéance "
                        f"{_days_label(delta)}",
                        f"Échéance {deadline.isoformat()}, reçu le "
                        f"{str(row['created_at'])[:10]} "
                        f"(élément #{row['id']}).",
                        "inbox_items", row["id"], deadline.isoformat(),
                        "Ouvrir la boîte de réception")
                elif age >= 14:
                    add("inbox", 48,
                        f"Élément à traiter « {row['title']} » depuis "
                        f"{age} j",
                        f"Reçu le {str(row['created_at'])[:10]}, statut "
                        f"À traiter (élément #{row['id']}).",
                        "inbox_items", row["id"], "",
                        "Ouvrir la boîte de réception")
        if self._can(user, "calendar.view"):
            horizon = (day + timedelta(days=2)).isoformat()
            for row in self._rows(
                    "SELECT id, title, starts_at, kind FROM calendar_events"
                    " WHERE substr(starts_at,1,10) BETWEEN ? AND ?"
                    " ORDER BY starts_at LIMIT 50",
                    (day.isoformat(), horizon)):
                add("evenement", 64,
                    f"Événement proche : « {row['title']} »",
                    f"Début {str(row['starts_at'])[:16].replace('T', ' ')},"
                    f" type {row['kind']} (événement #{row['id']}).",
                    "calendar_events", row["id"],
                    str(row["starts_at"])[:10], "Ouvrir le calendrier")
        unread = self._count(
            "SELECT COUNT(*) FROM notifications"
            " WHERE user_id = ? AND read_at IS NULL", (user.id,))
        if unread:
            add("notification", 66 if unread >= 10 else 44,
                f"{unread} notification(s) non lue(s) vous attendent",
                "Comptage réel de vos notifications non lues "
                f"(utilisateur #{user.id}).",
                "notifications", user.id, "", "Ouvrir vos notifications")
        found.sort(key=lambda s: (-s["score"], s["due"] or "9999-12-31",
                                  s["kind"], str(s["source_id"])))
        return found[:limit]

    # ------------------------------------------------ 2. résumés de fiches
    def summarize_text(self, user, text, max_sentences=3):
        """Résumé extractif d'un texte libre (permission v65.view)."""
        self._require(user, "v65.view")
        return extractive_summary(text, max_sentences=max_sentences)

    def summarize_object(self, user, kind, ref_id, max_sentences=3):
        """Résumé extractif d'une fiche réelle visible par l'utilisateur
        (document, décision, note, objectif). Introuvable et interdit
        se confondent : aucune fuite, y compris confidentielle."""
        self._require(user, "v65.view")
        ref_id = _bounded_int(ref_id, 0, 0, 10 ** 9)
        specs = {
            "document": ("archives.view",
                         "SELECT title, content AS body, status"
                         " FROM documents WHERE id = ?"
                         " AND deleted_at IS NULL", True),
            "decision": ("decisions.view",
                         "SELECT title, body, status FROM decisions"
                         " WHERE id = ? AND deleted_at IS NULL", False),
            "note": ("notes.view",
                     "SELECT title, body, category AS status FROM notes"
                     " WHERE id = ? AND deleted_at IS NULL", False),
            "objectif": ("goals.view",
                         "SELECT title, description AS body, status"
                         " FROM goals WHERE id = ?", False),
        }
        spec = specs.get(str(kind or ""))
        if spec is None:
            raise V65Error("Type de fiche inconnu : document, decision, "
                           "note ou objectif.")
        permission, sql, confidential = spec
        if not self._can(user, permission):
            raise V65Error("Objet introuvable ou accès non autorisé.")
        params = (ref_id,)
        if confidential and not user.can("archives.confidential"):
            sql += " AND category != ?"
            params = (ref_id, CONFIDENTIAL_CATEGORY)
        rows = self._rows(sql, params)
        if not rows:
            raise V65Error("Objet introuvable ou accès non autorisé.")
        row = rows[0]
        result = extractive_summary(row["body"] or "",
                                    max_sentences=max_sentences)
        result.update({"kind": kind, "ref_id": ref_id,
                       "title": row["title"], "status": row["status"],
                       "source": f"{kind} #{ref_id}"})
        return result

    # ------------------------------------------- 3. recherche sémantique
    def _embedder_from_settings(self):
        if self._embedder is not None:
            return self._embedder
        values = {r["key"]: r["value"] for r in self._rows(
            "SELECT key, value FROM settings"
            " WHERE key IN ('ollama_url','ollama_embed_model')")}
        return OllamaEmbedder(
            values.get("ollama_url") or DEFAULT_OLLAMA_URL,
            values.get("ollama_embed_model") or DEFAULT_EMBED_MODEL)

    def _corpus(self, user):
        """Corpus visible par l'utilisateur, borné, le plus récent
        d'abord. Le confidentiel est exclu sans la permission dédiée,
        avant tout envoi vers Ollama comme avant tout affichage."""
        corpus = []
        if self._can(user, "archives.view"):
            clause, params = "", ()
            if not user.can("archives.confidential"):
                clause, params = " AND category != ?", \
                    (CONFIDENTIAL_CATEGORY,)
            for row in self._rows(
                    "SELECT id, title, content AS body, status"
                    " FROM documents WHERE deleted_at IS NULL" + clause
                    + " ORDER BY updated_at DESC LIMIT 80", params):
                corpus.append(("document", row))
        if self._can(user, "decisions.view"):
            for row in self._rows(
                    "SELECT id, title, body, status FROM decisions"
                    " WHERE deleted_at IS NULL"
                    " ORDER BY updated_at DESC LIMIT 60"):
                corpus.append(("decision", row))
        if self._can(user, "notes.view"):
            for row in self._rows(
                    "SELECT id, title, body, category AS status FROM notes"
                    " WHERE deleted_at IS NULL"
                    " ORDER BY updated_at DESC LIMIT 40"):
                corpus.append(("note", row))
        if self._can(user, "tasks.view"):
            for row in self._rows(
                    "SELECT id, title, notes AS body, status FROM tasks"
                    " WHERE deleted_at IS NULL"
                    " ORDER BY updated_at DESC LIMIT 40"):
                corpus.append(("tache", row))
        if self._can(user, "goals.view"):
            for row in self._rows(
                    "SELECT id, title, description AS body, status"
                    " FROM goals ORDER BY updated_at DESC LIMIT 40"):
                corpus.append(("objectif", row))
        items = []
        for kind, row in corpus[:MAX_CORPUS]:
            text = f"{row['title']}\n{row['body'] or ''}".strip()
            items.append({
                "kind": kind, "ref_id": row["id"], "title": row["title"],
                "status": row["status"] or "",
                "extract": " ".join((row["body"] or "").split())[:240],
                "text": text[:MAX_EMBED_TEXT_CHARS],
                "link": LINKS.get(kind, "/v65"),
            })
        return items

    @staticmethod
    def _lexical_score(query_tokens, text):
        tokens = [t for t in _WORD_RE.findall(normalize_text(text))
                  if len(t) > 2]
        if not query_tokens or not tokens:
            return 0.0
        counts = Counter(tokens)
        hits = sum(1 for t in query_tokens if counts.get(t))
        density = sum(counts.get(t, 0) for t in query_tokens) \
            / math.sqrt(len(tokens))
        return round(hits / len(query_tokens) * 0.7
                     + min(1.0, density) * 0.3, 6)

    def semantic_search(self, user, query, limit=20):
        """Recherche sémantique locale, repli lexical honnête.

        Retourne {mode, reason, model, query, results}. ``mode`` vaut
        « semantique-ollama » seulement si les embeddings ont réellement
        été calculés par Ollama local ; sinon « lexical-repli » avec la
        cause. Les vecteurs de documents sont mis en cache par
        empreinte de contenu : seuls les textes nouveaux partent vers
        Ollama (toujours en loopback).
        """
        self._require(user, "semantic.view")
        query = _clean(query, MAX_QUERY_CHARS)
        limit = _bounded_int(limit, 20, 1, 100)
        if len(query) < 2:
            return {"mode": "lexical-repli",
                    "reason": "Requête trop courte (2 caractères minimum).",
                    "model": "", "query": query, "results": []}
        corpus = self._corpus(user)

        def lexical_fallback(reason):
            """Repli lexical étiqueté quand la recherche sémantique est indisponible."""
            tokens = [t for t in _WORD_RE.findall(normalize_text(query))
                      if len(t) > 2]
            scored = []
            for item in corpus:
                score = self._lexical_score(tokens, item["text"])
                if score > 0:
                    scored.append({k: item[k] for k in
                                   ("kind", "ref_id", "title", "status",
                                    "extract", "link")} | {"score": score})
            scored.sort(key=lambda r: (-r["score"], r["kind"],
                                       str(r["ref_id"])))
            return {"mode": "lexical-repli", "reason": reason,
                    "model": "", "query": query,
                    "results": scored[:limit]}

        if not self._semantic_gate.acquire(blocking=False):
            return lexical_fallback(
                "Recherches sémantiques déjà en cours "
                f"({MAX_CONCURRENT_SEMANTIC} simultanées maximum) : "
                "repli lexical immédiat plutôt qu'une attente.")
        try:
            embedder = self._embedder_from_settings()
            vectors = self._vectors_for(embedder, corpus)
            query_vector = embedder.embed([query])[0]
        except V65Error as exc:
            return lexical_fallback(str(exc))
        finally:
            self._semantic_gate.release()
        scored = []
        for item, vector in zip(corpus, vectors):
            score = cosine_similarity(query_vector, vector)
            scored.append({k: item[k] for k in
                           ("kind", "ref_id", "title", "status",
                            "extract", "link")}
                          | {"score": round(score, 6)})
        scored.sort(key=lambda r: (-r["score"], r["kind"],
                                   str(r["ref_id"])))
        return {"mode": "semantique-ollama", "reason": "",
                "model": embedder.model, "query": query,
                "results": scored[:limit]}

    def _vectors_for(self, embedder, corpus):
        """Vecteurs du corpus : cache v65_embeddings d'abord, Ollama
        pour les seuls textes absents ou modifiés."""
        vectors = [None] * len(corpus)
        missing = []
        for index, item in enumerate(corpus):
            digest = hashlib.sha256(
                item["text"].encode("utf-8")).hexdigest()
            item["_hash"] = digest
            rows = self._rows(
                "SELECT vector_json FROM v65_embeddings"
                " WHERE kind = ? AND ref_id = ? AND model = ?"
                " AND content_hash = ?",
                (item["kind"], str(item["ref_id"]), embedder.model,
                 digest))
            if rows:
                try:
                    cached = json.loads(rows[0]["vector_json"])
                    if (isinstance(cached, list) and cached
                            and len(cached) <= MAX_EMBED_DIM
                            and all(isinstance(x, (int, float))
                                    and math.isfinite(x) for x in cached)):
                        vectors[index] = [float(x) for x in cached]
                        continue
                except (ValueError, TypeError):
                    pass  # cache illisible : recalculé, jamais fatal
            missing.append(index)
        if missing:
            fresh = embedder.embed([corpus[i]["text"] for i in missing])
            now = iso(utcnow())
            for index, vector in zip(missing, fresh):
                vectors[index] = vector
                item = corpus[index]
                try:
                    self.db.execute(
                        "INSERT OR REPLACE INTO v65_embeddings"
                        "(kind, ref_id, model, content_hash, vector_json,"
                        " created_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (item["kind"], str(item["ref_id"]), embedder.model,
                         item["_hash"], json.dumps(vector), now))
                except sqlite3.Error:
                    pass  # le cache est un confort, pas une condition
        return vectors

    # ------------------------------------------------ 4. récurrences (DB)
    def create_rule(self, user, rule, ip=""):
        """Crée une règle de récurrence validée, puis la retourne relue."""
        self._require(user, "recurrence.manage")
        clean = validate_rule(rule)
        if clean["target_kind"] == "maintenance":
            if not self._rows("SELECT id FROM equipment WHERE id = ?",
                              (clean["equipment_id"],)):
                raise V65Error("Équipement introuvable pour cette "
                               "récurrence de maintenance.")
        if self._count("SELECT COUNT(*) FROM v65_recurrence_rules") \
                >= MAX_RULES:
            raise V65Error("Nombre maximal de règles atteint "
                           f"({MAX_RULES}).")
        rule_id = self.db.execute(
            "INSERT INTO v65_recurrence_rules(title, target_kind,"
            " equipment_id, frequency, interval_n, weekday, month_day,"
            " start_date, until_date, priority, notes, enabled,"
            " created_at, created_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
            (clean["title"], clean["target_kind"], clean["equipment_id"],
             clean["frequency"], clean["interval_n"], clean["weekday"],
             clean["month_day"], clean["start_date"], clean["until_date"],
             clean["priority"], clean["notes"], iso(utcnow()),
             user.username))
        self.db.audit("recurrence.creee", user.id, user.username,
                      f"Règle #{rule_id} : {describe_rule(clean)}", ip)
        return self.get_rule(user, rule_id)

    def get_rule(self, user, rule_id, today=None):
        """Relit une règle de récurrence avec ses prochaines occurrences."""
        self._require(user, "recurrence.use")
        rows = self._rows(
            "SELECT * FROM v65_recurrence_rules WHERE id = ?",
            (_bounded_int(rule_id, 0, 0, 10 ** 9),))
        if not rows:
            raise V65Error("Règle de récurrence introuvable.")
        return self._rule_view(rows[0], today)

    def _rule_view(self, row, today=None):
        view = dict(row)
        view["enabled"] = bool(row["enabled"])
        view["description"] = describe_rule(row)
        after = (_today(today) - timedelta(days=1)).isoformat()
        view["next"] = next_occurrences(row, after=after, count=3) \
            if view["enabled"] else []
        view["generated"] = self._count(
            "SELECT COUNT(*) FROM v65_recurrence_runs WHERE rule_id = ?",
            (row["id"],))
        return view

    def list_rules(self, user, today=None):
        """Liste les règles de récurrence, actives d'abord."""
        self._require(user, "recurrence.use")
        return [self._rule_view(row, today) for row in self._rows(
            "SELECT * FROM v65_recurrence_rules"
            " ORDER BY enabled DESC, title, id")]

    def toggle_rule(self, user, rule_id, ip=""):
        """Active ou désactive une règle de récurrence (journalisé)."""
        self._require(user, "recurrence.manage")
        rule = self.get_rule(user, rule_id)
        enabled = 0 if rule["enabled"] else 1
        self.db.execute(
            "UPDATE v65_recurrence_rules SET enabled = ? WHERE id = ?",
            (enabled, rule["id"]))
        self.db.audit("recurrence.bascule", user.id, user.username,
                      f"Règle #{rule['id']} "
                      f"{'activée' if enabled else 'désactivée'}", ip)
        return self.get_rule(user, rule["id"])

    def generate_due(self, user, today=None, horizon_days=0,
                     catchup_days=0, ip=""):
        """Génère les occurrences dues, de façon idempotente.

        Fenêtre [aujourd'hui - catchup, aujourd'hui + horizon].
        L'unicité (règle, occurrence) dans v65_recurrence_runs, posée
        dans la même transaction que l'objet créé, garantit qu'un
        double appel (ou deux appels concurrents sérialisés) ne crée
        jamais de doublon. Plafond par règle et par appel.
        """
        self._require(user, "recurrence.manage")
        day = _today(today)
        horizon = _bounded_int(horizon_days, 0, 0, 366)
        catchup = _bounded_int(catchup_days, 0, 0, 366)
        first = (day - timedelta(days=catchup)).isoformat()
        last = (day + timedelta(days=horizon)).isoformat()
        created, skipped, attempts = [], 0, 0
        for row in self._rows(
                "SELECT * FROM v65_recurrence_rules WHERE enabled = 1"
                " ORDER BY id"):
            occurrences = occurrences_between(row, first, last)
            for occurrence in occurrences[:MAX_OCCURRENCES_PER_RUN]:
                if len(created) >= MAX_GENERATED_PER_CALL \
                        or attempts >= MAX_GENERATION_ATTEMPTS_PER_CALL:
                    skipped += 1  # plafond V7 : relancer pour continuer
                    continue
                attempts += 1
                outcome = self._generate_one(user, row, occurrence, ip)
                if outcome is None:
                    skipped += 1
                else:
                    created.append(outcome)
            skipped += max(0, len(occurrences) - MAX_OCCURRENCES_PER_RUN)
        if created:
            self.db.audit("recurrence.generation", user.id, user.username,
                          f"{len(created)} occurrence(s) générée(s), "
                          f"{skipped} déjà présente(s)", ip)
        return {"created": created, "skipped": skipped,
                "window": {"first": first, "last": last}}

    def _generate_one(self, user, rule, occurrence, ip):
        marker = (f"[récurrence v65 règle #{rule['id']} "
                  f"occurrence {occurrence}]")
        now = iso(utcnow())
        try:
            with self.db.transaction():
                # Réservation idempotente d'abord : conflit = déjà fait.
                run_id = self.db.execute(
                    "INSERT INTO v65_recurrence_runs(rule_id,"
                    " occurrence_date, created_at) VALUES (?, ?, ?)",
                    (rule["id"], occurrence, now))
                if rule["target_kind"] == "maintenance" \
                        and rule["equipment_id"]:
                    ref = self.db.execute(
                        "INSERT INTO interventions(equipment_id, title,"
                        " kind, status, planned_date, notes, created_at,"
                        " created_by) VALUES (?, ?, 'Préventive',"
                        " 'Planifiée', ?, ?, ?, ?)",
                        (rule["equipment_id"], rule["title"], occurrence,
                         (rule["notes"] + " " + marker).strip(), now,
                         user.username))
                    kind = "intervention"
                else:
                    category = "Rapport" if rule["target_kind"] == "rapport" \
                        else "Récurrence"
                    title = rule["title"] if category == "Récurrence" \
                        else f"Rapport : {rule['title']}"
                    ref = self.db.execute(
                        "INSERT INTO tasks(title, category, due_at,"
                        " priority, status, notes, created_at, created_by,"
                        " updated_at) VALUES (?, ?, ?, ?, 'À faire', ?,"
                        " ?, ?, ?)",
                        (title[:200], category, occurrence,
                         rule["priority"],
                         (rule["notes"] + " " + marker).strip(), now,
                         user.username, now))
                    kind = "tache"
                self.db.execute(
                    "UPDATE v65_recurrence_runs SET created_kind = ?,"
                    " created_ref = ? WHERE id = ?", (kind, ref, run_id))
                self.db.execute(
                    "UPDATE v65_recurrence_rules SET last_generated = ?"
                    " WHERE id = ? AND last_generated < ?",
                    (occurrence, rule["id"], occurrence))
        except sqlite3.IntegrityError:
            return None  # déjà générée : idempotence, pas une erreur
        return {"rule_id": rule["id"], "title": rule["title"],
                "occurrence": occurrence, "created_kind": kind,
                "created_ref": ref}

    # ------------------------------------------------------ 5. rappels
    def reminders(self, user, today=None):
        """Rappels regroupés/priorisés depuis les données réelles."""
        self._require(user, "reminders.use")
        day = _today(today)
        items = []
        if self._can(user, "tasks.view"):
            for row in self._rows(
                    "SELECT id, title, due_at, priority FROM tasks"
                    " WHERE deleted_at IS NULL"
                    " AND status IN ('À faire','En cours')"
                    " AND due_at IS NOT NULL AND due_at != ''"
                    " ORDER BY due_at LIMIT 200"):
                due = parse_day(row["due_at"])
                if due is None or (due - day).days > 1:
                    continue
                delta = (due - day).days
                urgency = 95 if delta < 0 else 85 if delta == 0 else 65
                if row["priority"] == "Impériale":
                    urgency = min(100, urgency + 5)
                items.append({
                    "kind": "tache", "ref": row["id"],
                    "title": f"{row['title']} ({_days_label(delta)})",
                    "urgency": urgency, "due": due.isoformat(),
                    "link": LINKS["tache"]})
        if self._can(user, "maintenance.view"):
            for row in self._rows(
                    "SELECT id, name, next_service, criticality"
                    " FROM equipment WHERE next_service != ''"
                    " ORDER BY next_service LIMIT 200"):
                due = parse_day(row["next_service"])
                if due is None or (due - day).days > 7:
                    continue
                delta = (due - day).days
                items.append({
                    "kind": "maintenance", "ref": row["id"],
                    "title": f"{row['name']} ({_days_label(delta)}, "
                             f"criticité {row['criticality']})",
                    "urgency": 92 if delta < 0 else 78 if delta <= 2
                    else 58,
                    "due": due.isoformat(), "link": LINKS["maintenance"]})
        if self._can(user, "decisions.view"):
            for row in self._rows(
                    "SELECT id, title, status, updated_at FROM decisions"
                    " WHERE deleted_at IS NULL"
                    " AND status IN ('PROPOSÉ','À VÉRIFIER')"
                    " ORDER BY updated_at LIMIT 100"):
                updated = parse_day(row["updated_at"])
                age = (day - updated).days if updated else 0
                if age < 7:
                    continue
                items.append({
                    "kind": "decision", "ref": row["id"],
                    "title": f"{row['title']} ({row['status']}, "
                             f"{age} j d'attente)",
                    "urgency": 75 if age >= 30 else 55, "due": "",
                    "link": LINKS["decision"]})
        if self._can(user, "goals.view"):
            for row in self._rows(
                    "SELECT id, title, progress, target_date FROM goals"
                    " WHERE status = 'EN COURS' AND target_date != ''"
                    " ORDER BY target_date LIMIT 100"):
                target = parse_day(row["target_date"])
                if target is None or (target - day).days > 7:
                    continue
                delta = (target - day).days
                items.append({
                    "kind": "objectif", "ref": row["id"],
                    "title": f"{row['title']} ({row['progress']} %, cible "
                             f"{_days_label(delta)})",
                    "urgency": 84 if delta < 0 else 62,
                    "due": target.isoformat(), "link": LINKS["objectif"]})
        # Les rappels V6.5 eux-mêmes sont exclus : sinon chaque envoi
        # créerait un nouveau groupe « notifications » (auto-alimentation).
        unread = self._count(
            "SELECT COUNT(*) FROM notifications"
            " WHERE user_id = ? AND read_at IS NULL"
            " AND kind != 'rappel-v65'", (user.id,))
        if unread:
            items.append({
                "kind": "notification", "ref": user.id,
                "title": f"{unread} notification(s) non lue(s)",
                "urgency": 60 if unread >= 10 else 40, "due": "",
                "link": LINKS["notification"]})
        labels = {"tache": "Tâches à échéance", "maintenance":
                  "Maintenance due", "decision": "Décisions en attente",
                  "objectif": "Objectifs à cible proche",
                  "notification": "Notifications"}
        groups = group_reminders(items)
        for group in groups:
            group["label"] = labels.get(group["kind"], group["kind"])
        return groups

    def dispatch_reminders(self, user, today=None, ip=""):
        """Une notification par groupe et par jour, anti-doublon.

        La clé (utilisateur, groupe, jour, empreinte des références)
        est réservée dans la même transaction que la notification :
        relancer l'envoi le même jour ne crée rien de nouveau.
        """
        self._require(user, "reminders.use")
        day = _today(today)
        created, skipped = [], 0
        for group in self.reminders(user, day):
            refs = ",".join(str(i["ref"]) for i in group["items"])
            digest = hashlib.sha256(refs.encode()).hexdigest()[:16]
            key = f"{group['kind']}:{day.isoformat()}:{digest}"
            title = f"Rappel 7874 — {group['label']} ({group['count']})"
            body = " ; ".join(i["title"] for i in group["items"][:10])
            if group["count"] > 10:
                body += f" ; … et {group['count'] - 10} autre(s)."
            try:
                with self.db.transaction():
                    key_id = self.db.execute(
                        "INSERT INTO v65_reminder_keys(user_id, dedup_key,"
                        " created_at) VALUES (?, ?, ?)",
                        (user.id, key, iso(utcnow())))
                    notif_id = self.db.execute(
                        "INSERT INTO notifications(user_id, kind, title,"
                        " body, link, created_at)"
                        " VALUES (?, 'rappel-v65', ?, ?, ?, ?)",
                        (user.id, title[:200], body[:2000],
                         group["link"], iso(utcnow())))
                    self.db.execute(
                        "UPDATE v65_reminder_keys"
                        " SET notification_id = ? WHERE id = ?",
                        (notif_id, key_id))
            except sqlite3.IntegrityError:
                skipped += 1
                continue
            created.append({"kind": group["kind"],
                            "label": group["label"],
                            "count": group["count"],
                            "notification_id": notif_id})
        if created:
            self.db.audit("rappels.envoyes", user.id, user.username,
                          f"{len(created)} groupe(s), {skipped} doublon(s)"
                          " évité(s)", ip)
        return {"created": created, "skipped": skipped,
                "day": day.isoformat()}

    # -------------------------------------- 6. tableaux de bord par rôle
    def role_dashboard(self, user, today=None):
        """Widgets filtrés par les permissions réelles du rôle.

        EMPEREUR : tout, y compris actions en attente, utilisateurs et
        documents confidentiels comptés. ADMINISTRATEUR : opérations
        sans les leviers réservés (actions, utilisateurs). AGENT :
        son quotidien (tâches, objectifs, calendrier, notifications).
        Le filtrage suit user.can(), pas seulement l'étiquette du rôle.
        """
        self._require(user, "v65.view")
        day = _today(today)
        widgets = []

        def widget(key, label, value, detail, link):
            """Ajoute un widget au tableau de bord en cours de construction."""
            widgets.append({"key": key, "label": label, "value": value,
                            "detail": detail, "link": link})

        suggestions = self.suggestions(user, day, limit=MAX_SUGGESTIONS)
        priority_count = sum(1 for s in suggestions
                             if s["severity"] in ("critique", "haute"))
        widget("suggestions", "Suggestions de 7874", len(suggestions),
               f"{priority_count} prioritaire(s) sur vos données "
               "réelles.", "/v65/suggestions")
        if self._can(user, "tasks.view"):
            late = self._count(
                "SELECT COUNT(*) FROM tasks WHERE deleted_at IS NULL"
                " AND status IN ('À faire','En cours')"
                " AND due_at IS NOT NULL AND due_at != ''"
                " AND substr(due_at,1,10) < ?", (day.isoformat(),))
            widget("taches", "Tâches ouvertes", self._count(
                "SELECT COUNT(*) FROM tasks WHERE deleted_at IS NULL"
                " AND status IN ('À faire','En cours')"),
                f"{late} en retard.", "/tasks")
        if self._can(user, "goals.view"):
            rows = self._rows(
                "SELECT progress FROM goals WHERE status = 'EN COURS'")
            average = round(sum(int(r["progress"] or 0) for r in rows)
                            / len(rows)) if rows else 0
            widget("objectifs", "Objectifs en cours", len(rows),
                   f"Progression moyenne {average} %.", "/goals")
        if self._can(user, "maintenance.view"):
            horizon = (day + timedelta(days=14)).isoformat()
            widget("maintenance", "Maintenances sous 14 jours",
                   self._count(
                       "SELECT COUNT(*) FROM equipment"
                       " WHERE next_service != '' AND next_service <= ?",
                       (horizon,)),
                   str(self._count(
                       "SELECT COUNT(*) FROM equipment"
                       " WHERE status = 'En panne'"))
                   + " équipement(s) en panne.",
                   "/maintenance")
        if self._can(user, "decisions.view"):
            widget("decisions", "Décisions en attente", self._count(
                "SELECT COUNT(*) FROM decisions WHERE deleted_at IS NULL"
                " AND status IN ('PROPOSÉ','À VÉRIFIER')"),
                "Statuts PROPOSÉ ou À VÉRIFIER.", "/decisions")
        if self._can(user, "calendar.view"):
            horizon = (day + timedelta(days=7)).isoformat()
            widget("calendrier", "Événements sous 7 jours", self._count(
                "SELECT COUNT(*) FROM calendar_events"
                " WHERE substr(starts_at,1,10) BETWEEN ? AND ?",
                (day.isoformat(), horizon)),
                "À partir d'aujourd'hui.", "/calendar")
        widget("notifications", "Notifications non lues", self._count(
            "SELECT COUNT(*) FROM notifications"
            " WHERE user_id = ? AND read_at IS NULL", (user.id,)),
            "Vos notifications personnelles.", "/notifications")
        if self._can(user, "recurrence.use"):
            widget("recurrences", "Récurrences actives", self._count(
                "SELECT COUNT(*) FROM v65_recurrence_rules"
                " WHERE enabled = 1"),
                "Règles quotidiennes, hebdomadaires ou mensuelles.",
                "/v65/recurrences")
        # Leviers réservés : uniquement si la permission réelle existe.
        if self._can(user, "actions.manage"):
            widget("actions", "Actions en attente de validation",
                   self._count(
                       "SELECT COUNT(*) FROM pending_actions"
                       " WHERE status = 'En attente'"),
                   "Validation impériale requise.", "/actions")
        if self._can(user, "users.view"):
            widget("utilisateurs", "Comptes actifs", self._count(
                "SELECT COUNT(*) FROM users WHERE is_active = 1"),
                "Comptes IMPERIAL IDENTITY actifs.", "/users")
        if user.can("archives.confidential"):
            widget("confidentiel", "Documents confidentiels",
                   self._count(
                       "SELECT COUNT(*) FROM documents"
                       " WHERE deleted_at IS NULL AND category = ?",
                       (CONFIDENTIAL_CATEGORY,)),
                   "Catégorie confidentielle, comptage seul.",
                   "/archives")
        if self._can(user, "audit.view"):
            widget("audit", "Événements d'audit (7 jours)", self._count(
                "SELECT COUNT(*) FROM audit_log"
                " WHERE substr(created_at,1,10) >= ?",
                ((day - timedelta(days=7)).isoformat(),)),
                "Journal d'audit récent.", "/audit")
        return {"role": user.role, "display_name": user.display_name,
                "day": day.isoformat(), "widgets": widgets,
                "top_suggestions": suggestions[:5]}

    def emperor_desk(self, user, today=None):
        """Bureau de l'Empereur enrichi (rôle EMPEREUR uniquement)."""
        self._require(user, "v65.view")
        if user.role != "EMPEREUR":
            raise V65Error("Le bureau de l'Empereur est réservé à "
                           "Sa Majesté Impériale.")
        day = _today(today)
        dashboard = self.role_dashboard(user, day)
        goals = self._rows(
            "SELECT id, title, project, progress, target_date FROM goals"
            " WHERE status = 'EN COURS'"
            " ORDER BY target_date = '', target_date, progress LIMIT 8")
        events = self._rows(
            "SELECT id, title, starts_at, kind FROM calendar_events"
            " WHERE substr(starts_at,1,10) >= ?"
            " ORDER BY starts_at LIMIT 8", (day.isoformat(),))
        maintenance = []
        for row in self._rows(
                "SELECT id, name, criticality, status, next_service"
                " FROM equipment WHERE next_service != ''"
                " ORDER BY next_service LIMIT 8"):
            due = parse_day(row["next_service"])
            if due:
                row = {**row, "due_label": _days_label((due - day).days)}
                maintenance.append(row)
        rules = self.list_rules(user, day) if self._can(
            user, "recurrence.use") else []
        return {
            "day": day.isoformat(), "widgets": dashboard["widgets"],
            "suggestions": self.suggestions(user, day, limit=8),
            "reminders": self.reminders(user, day),
            "goals": goals, "events": events,
            "maintenance": maintenance,
            "recurrences": [r for r in rules if r["enabled"]][:8],
            "pending_decisions": self._rows(
                "SELECT id, title, status, decision_date FROM decisions"
                " WHERE deleted_at IS NULL"
                " AND status IN ('PROPOSÉ','À VÉRIFIER')"
                " ORDER BY updated_at LIMIT 8"),
        }

    def hub_summary(self, user, today=None):
        """Compteurs du centre V6.5 : suggestions, rappels, récurrences."""
        self._require(user, "v65.view")
        day = _today(today)
        return {
            "suggestions": len(self.suggestions(user, day,
                                                limit=MAX_SUGGESTIONS)),
            "rappels": sum(g["count"] for g in self.reminders(user, day)),
            "recurrences": self._count(
                "SELECT COUNT(*) FROM v65_recurrence_rules"
                " WHERE enabled = 1"),
            "role": user.role,
        }

    # ------------------------------------------- 7. présentation (données)
    def presentation_report(self, user, today=None):
        """Sections d'un rapport présentable, depuis les données
        réelles visibles par l'utilisateur. Le rendu plein écran et
        la navigation clavier vivent dans views65."""
        self._require(user, "presentation.view")
        day = _today(today)
        dashboard = self.role_dashboard(user, day)
        sections = [{
            "title": "État général",
            "lines": [f"{w['label']} : {w['value']} — {w['detail']}"
                      for w in dashboard["widgets"]],
        }]
        suggestions = self.suggestions(user, day, limit=10)
        sections.append({
            "title": "Suggestions de 7874",
            "lines": [f"[{s['severity']}] {s['title']} — {s['detail']}"
                      for s in suggestions]
            or ["Aucune suggestion : rien d'urgent dans vos données."],
        })
        if self._can(user, "goals.view"):
            goals = self._rows(
                "SELECT title, project, progress, target_date FROM goals"
                " WHERE status = 'EN COURS' ORDER BY progress LIMIT 10")
            sections.append({
                "title": "Objectifs en cours",
                "lines": [f"{g['title']} ({g['project']}) : "
                          f"{g['progress']} %"
                          + (f", cible {g['target_date']}"
                             if g["target_date"] else "")
                          for g in goals]
                or ["Aucun objectif en cours."],
            })
        if self._can(user, "maintenance.view"):
            lines = []
            for row in self._rows(
                    "SELECT name, criticality, status, next_service"
                    " FROM equipment WHERE next_service != ''"
                    " ORDER BY next_service LIMIT 10"):
                due = parse_day(row["next_service"])
                if due:
                    lines.append(
                        f"{row['name']} : entretien "
                        f"{_days_label((due - day).days)} "
                        f"({row['next_service']}), criticité "
                        f"{row['criticality']}, statut {row['status']}.")
            sections.append({"title": "Maintenance à venir",
                             "lines": lines or
                             ["Aucun entretien planifié."]})
        if self._can(user, "decisions.view"):
            decisions = self._rows(
                "SELECT title, status, decision_date FROM decisions"
                " WHERE deleted_at IS NULL"
                " AND status IN ('PROPOSÉ','À VÉRIFIER')"
                " ORDER BY updated_at LIMIT 10")
            sections.append({
                "title": "Décisions en attente",
                "lines": [f"{d['title']} — {d['status']}, datée du "
                          f"{d['decision_date']}." for d in decisions]
                or ["Aucune décision en attente."],
            })
        return {"title": "Rapport impérial du " + day.isoformat(),
                "subtitle": "Préparé par l'Ordinateur Impérial 7874 "
                            "depuis vos données réelles.",
                "day": day.isoformat(), "sections": sections}


def presentation_from_text(title, text):
    """Sections de présentation depuis un texte libre : les lignes
    commençant par « # » ouvrent une section, le reste devient des
    lignes. Borné, aucun HTML interprété (échappé au rendu)."""
    sections = []
    current = {"title": "Introduction", "lines": []}
    for raw_line in str(text or "")[:MAX_SUMMARY_CHARS].split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if current["lines"] or sections:
                sections.append(current)
            current = {"title": line.lstrip("#").strip()[:120]
                       or "Section", "lines": []}
        elif len(current["lines"]) < 100:
            current["lines"].append(line[:500])
        if len(sections) >= 50:
            break
    if current["lines"] or not sections:
        sections.append(current)
    return {"title": _clean(title, 160) or "Présentation impériale",
            "subtitle": "", "day": "", "sections": sections[:50]}
