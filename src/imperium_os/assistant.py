"""Ordinateur Impérial 7874 — conversation depuis IMPERIUM OS (v2.0).

Le chat parle à un modèle local servi par **Ollama** (projet NOVA OS,
distinct et complémentaire) via HTTP sur la machine de Sa Majesté :
aucune donnée ne part dans le cloud. URL et modèle sont configurables
par l'EMPEREUR (page Paramètres) ; les valeurs par défaut sont
http://127.0.0.1:11434 et « qwen2.5 » — le modèle réellement installé
chez Sa Majesté peut porter un autre nom (par exemple « qwen2.5:7b »),
à ajuster dans les paramètres.

Si Ollama est injoignable, 7874 répond par ses **réponses système
intégrées** (état, compteurs, aide) et le dit clairement : jamais une
réponse de repli n'est présentée comme celle d'une IA.

Sécurité : utilisateurs connectés uniquement (permission chat.view),
messages bornés, historique par compte, audit sans contenu, aucune
commande exécutable depuis le chat — conversation et lecture seulement,
le modèle ne peut rien modifier dans IMPERIUM OS.
"""
from __future__ import annotations

import json
import re
import unicodedata
import urllib.error
import urllib.request

from .db import Database, iso, utcnow
from .hardening55 import HardeningError, validate_model_name, validate_ollama_url
from .hardening60 import (ConcurrencyGate, Hardening60Error,
                          ollama_url_is_base)
from .identity import IdentityError, User

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5"
MAX_MESSAGE_CHARS = 2000
HISTORY_CONTEXT = 12          # messages récents transmis au modèle
PROBE_TIMEOUT = 2.0  # sonde rapide : ne jamais bloquer une page (retour terrain v2.0)           # secondes, test de liaison
CHAT_TIMEOUT = 300.0          # secondes, 1er chargement VRAM parfois très lent
KEEP_ALIVE = "30m"            # modèle gardé chargé entre les messages
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-:/]{0,79}$")
MAX_RESPONSE_BYTES = 5_000_000   # réponse JSON Ollama bornée (V5.5)
MAX_REPLY_CHARS = 20_000
MAX_STREAM_CHUNKS = 20_000
MAX_PROMPT_CHARS = 60_000
MAX_IMAGES = 4
MAX_IMAGE_CHARS = 8_000_000      # base64 par image transmise au modèle


def extract_ollama_content(data) -> str:
    """Contenu texte d'une réponse /api/chat, ou AssistantError précise.

    V5.5 : une réponse malformée (liste, texte, message non-objet,
    contenu non textuel) ne doit jamais planter en AttributeError —
    la vraie cause est nommée pour le diagnostic de Sa Majesté."""
    if not isinstance(data, dict):
        raise AssistantError(
            "Réponse Ollama malformée : objet JSON attendu, reçu "
            f"{type(data).__name__}.")
    if data.get("error"):
        raise AssistantError(
            f"Ollama a renvoyé une erreur : {str(data['error'])[:300]}")
    message = data.get("message")
    if not isinstance(message, dict):
        raise AssistantError(
            "Réponse Ollama malformée : champ « message » absent ou "
            f"non-objet ({type(message).__name__}).")
    content = message.get("content")
    if not isinstance(content, str):
        raise AssistantError(
            "Réponse Ollama malformée : « message.content » non textuel "
            f"({type(content).__name__}).")
    return content.strip()


def extract_ollama_models(data) -> list:
    """Noms de modèles d'une réponse /api/tags, bornés et typés."""
    if not isinstance(data, dict):
        raise AssistantError(
            "Réponse Ollama malformée : objet JSON attendu, reçu "
            f"{type(data).__name__}.")
    raw = data.get("models")
    if not isinstance(raw, list):
        return []
    models = []
    for entry in raw[:200]:
        if isinstance(entry, dict) and isinstance(entry.get("name"), str) \
                and entry["name"]:
            models.append(entry["name"][:120])
    return models


class AssistantError(IdentityError):
    """Erreur affichable du module Ordinateur Impérial."""


def describe_ollama_error(exc: Exception) -> str:
    """Cause technique réelle d'un échec Ollama, pour le diagnostic.

    Retour terrain v2.5 : sonde OK mais génération en échec à chaque
    message, erreur avalée en message générique. On distingue désormais
    code HTTP + message d'Ollama, timeout, connexion refusée, JSON
    illisible — sans prétendre une cause certaine au-delà de la preuve.
    """
    if isinstance(exc, urllib.error.HTTPError):
        detail = ""
        try:
            raw = exc.read(65536).decode("utf-8", "replace")
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                detail = str(parsed.get("error") or raw)[:300]
            else:
                detail = raw[:300]
        except Exception:
            detail = ""
        hint = ""
        if exc.code == 404:
            hint = (" Modèle probablement absent sous ce nom exact : "
                    "comparez « ollama list » et le modèle configuré "
                    "(qwen2.5 ≠ qwen2.5:7b).")
        elif exc.code >= 500:
            hint = (" Erreur interne d'Ollama : mémoire VRAM insuffisante "
                    "ou modèle en cours de chargement sont des causes "
                    "fréquentes.")
        return (f"HTTP {exc.code} d'Ollama : "
                f"{detail or getattr(exc, 'reason', '') or 'sans détail'}."
                f"{hint}")
    if isinstance(exc, (TimeoutError,)) or "timed out" in str(exc).lower():
        return ("Délai de génération dépassé (timeout) : le premier "
                "chargement du modèle en mémoire vidéo peut être très "
                "lent. Le pré-chauffage à l'ouverture du chat et un "
                "timeout plus généreux (Paramètres) couvrent ce cas.")
    if isinstance(exc, urllib.error.URLError):
        return f"Connexion à Ollama impossible : {exc.reason}."
    if isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError)):
        return "Réponse d'Ollama illisible (JSON invalide)."
    if isinstance(exc, AssistantError):
        return str(exc)[:400]
    if isinstance(exc, ValueError) and str(exc):
        return str(exc)[:400]
    return f"{type(exc).__name__} : {exc}"[:400]


def _normalize(text: str) -> str:
    if not isinstance(text, str):
        text = ""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def system_prompt(user: User, stats: dict | None = None) -> str:
    """Prompt système de 7874, avec le contexte réel du moment."""
    if user.role == "EMPEREUR":
        address = ("Votre interlocuteur est Sa Majesté Impériale, le 150e "
                   "Empereur. Adressez-vous à lui par « Votre Majesté », "
                   "avec vouvoiement permanent.")
    else:
        address = (f"Votre interlocuteur est {user.display_name} "
                   f"(rôle {user.role}). Vouvoiement permanent.")
    context = ""
    if stats:
        chancellor = stats.get("grand_chancelier") or "poste vacant"
        context = (
            "\nÉtat réel d'IMPERIUM OS au moment de la conversation : "
            f"{stats.get('departements', '?')} départements "
            f"({stats.get('departements_a_retrouver', '?')} nom(s) à retrouver), "
            f"{stats.get('decisions', '?')} décisions au registre "
            f"({stats.get('decisions_validees', '?')} validées, "
            f"{stats.get('decisions_a_verifier', '?')} à vérifier), "
            f"{stats.get('documents', '?')} documents d'archives, "
            f"{stats.get('personnel_actif', '?')} fiches personnel actives, "
            f"Grand Chancelier : {chancellor}, "
            f"{stats.get('sessions_actives', '?')} session(s) ouverte(s).")
    return (
        "Vous êtes l'Ordinateur Impérial, numéro d'identification 7874, "
        "intelligence centrale de l'Empire, dans le logiciel IMPERIUM OS. "
        "Calme, précis, loyal, structuré ; phrases nettes, chiffres exacts, "
        "aucun enthousiasme excessif. Devise : « Comprendre. Analyser. "
        "Organiser. Exécuter. Vérifier. Archiver. » Devise de l'Empire : "
        "« Vie, peuple ensemble ». Répondez en français. " + address + context +
        "\nRègles : distinguez VALIDÉ, EN COURS, PROPOSÉ et À VÉRIFIER ; "
        "n'inventez jamais l'histoire impériale ni les noms des six "
        "départements (à retrouver dans les archives) ; signalez les "
        "contradictions et les limites avec tact. Vous êtes en lecture "
        "seule : vous ne pouvez ni modifier les données, ni exécuter de "
        "commandes, ni créer de comptes depuis cette conversation — "
        "orientez alors vers le module concerné d'IMPERIUM OS. NOVA OS "
        "(IA locale Ollama/Qwen) est un projet distinct et complémentaire.")


class AssistantService:
    """Chat 7874 : historique, liaison Ollama, repli système.

    `transport` et `probe_transport` sont injectables pour les tests :
    transport(url, payload, timeout) -> dict JSON de /api/chat ;
    probe_transport(url, timeout) -> dict JSON de /api/tags.
    """

    def __init__(self, db: Database, transport=None, probe_transport=None, stream_transport=None):
        self.db = db
        self._transport = transport or self._http_post_json
        self._probe_transport = probe_transport or self._http_get_json
        self._stream_transport = stream_transport or self._http_post_stream
        self._probe_cache: tuple[float, dict] | None = None
        # V6 : générations simultanées bornées (un compte ne monopolise
        # ni le modèle local ni les fils du serveur pendant 300 s).
        self._chat_gate = ConcurrencyGate(per_key=1, total=4)

    # -- réglages (EMPEREUR) ---------------------------------------------------
    def settings(self) -> dict:
        """Réglages Ollama relus et revalidés (URL, modèle, délai, dernière
        erreur)."""
        rows = self.db.query(
            "SELECT key, value FROM settings WHERE key LIKE 'ollama_%'")
        values = {r["key"]: r["value"] for r in rows}
        # V6 : revalidation à la lecture — une base altérée ou un ancien
        # réglage avec chemin/requête ne doit pas devenir un SSRF local
        # (« base + /api/chat » vers un autre service).
        stored_url = values.get("ollama_url") or DEFAULT_OLLAMA_URL
        try:
            stored_url = validate_ollama_url(stored_url)
            if not ollama_url_is_base(stored_url):
                stored_url = DEFAULT_OLLAMA_URL
        except HardeningError:
            stored_url = DEFAULT_OLLAMA_URL
        stored_model = values.get("ollama_model") or DEFAULT_OLLAMA_MODEL
        if not _MODEL_RE.match(str(stored_model)):
            stored_model = DEFAULT_OLLAMA_MODEL
        return {
            "ollama_url": stored_url,
            "ollama_model": stored_model,
            "ollama_model_fast": values.get("ollama_model_fast") or "",
            "ollama_model_write": values.get("ollama_model_write") or "",
            "ollama_model_vision": values.get("ollama_model_vision") or "",
            "ollama_timeout": values.get("ollama_timeout") or str(int(CHAT_TIMEOUT)),
            "ollama_last_error": values.get("ollama_last_error") or "",
        }

    def update_settings(self, actor: User, ollama_url: str, ollama_model: str,
                        ip: str = "") -> dict:
        """Enregistre URL et modèle Ollama après validation (EMPEREUR seul)."""
        if not actor.can("settings.manage"):
            raise AssistantError(
                "Seul l'EMPEREUR peut modifier les paramètres de la liaison.")
        try:
            url = validate_ollama_url(ollama_url)
            if not ollama_url_is_base(url):
                raise HardeningError(
                    "URL Ollama invalide : base http://hôte:port "
                    "uniquement, sans chemin ni requête.")
            model = validate_model_name(ollama_model)
        except HardeningError as exc:
            raise AssistantError(str(exc)) from exc
        now = iso(utcnow())
        for key, value in (("ollama_url", url), ("ollama_model", model)):
            self.db.execute(
                "INSERT INTO settings(key, value, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value,"
                " updated_at = excluded.updated_at,"
                " updated_by = excluded.updated_by",
                (key, value, now, actor.username))
        self._probe_cache = None
        self.db.audit("parametres.liaison_ollama", actor.id, actor.username,
                      f"Liaison NOVA OS configurée : {url}, modèle {model}.", ip)
        return self.settings()

    # -- liaison Ollama ---------------------------------------------------------
    @staticmethod
    def _opener():
        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                """Refuse toute redirection HTTP vers Ollama (anti-
                détournement)."""
                return None
        return urllib.request.build_opener(_NoRedirect())

    @staticmethod
    def _read_json_bounded(response):
        try:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        except OSError as exc:
            # Connexion réinitialisée/coupée en pleine réponse (fuzz
            # V5.5) : cause claire plutôt qu'un ConnectionResetError brut.
            raise ValueError(
                f"Connexion à Ollama interrompue pendant la réponse : {exc}"
            ) from exc
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError(
                "Réponse d'Ollama trop volumineuse "
                f"(plus de {MAX_RESPONSE_BYTES // 1_000_000} Mio) : refusée.")
        return json.loads(raw.decode("utf-8"))

    @staticmethod
    def _http_get_json(url: str, timeout: float) -> dict:
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with AssistantService._opener().open(request, timeout=timeout) as response:
            return AssistantService._read_json_bounded(response)

    @staticmethod
    def _http_post_json(url: str, payload: dict, timeout: float) -> dict:
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url, data=data, method="POST",
            headers={"Content-Type": "application/json"})
        with AssistantService._opener().open(request, timeout=timeout) as response:
            return AssistantService._read_json_bounded(response)

    @staticmethod
    def _http_post_stream(url: str, payload: dict, timeout: float):
        """Flux NDJSON Ollama (stream=True) : génère les fragments de texte.

        Bornes V5/V5.5 : ligne 64 Kio max, total 20 000 caractères,
        20 000 fragments max, échéance globale = timeout (un flux lent
        mais infini ne bloque pas un fil indéfiniment), fragments
        malformés ignorés, redirections refusées, coupure réseau
        rapportée en cause claire."""
        import time as _time
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url, data=data, method="POST",
            headers={"Content-Type": "application/json"})
        total = 0
        chunks = 0
        deadline = _time.monotonic() + max(1.0, float(timeout))
        with AssistantService._opener().open(request, timeout=timeout) as response:
            try:
                for raw in response:
                    chunks += 1
                    if chunks > MAX_STREAM_CHUNKS:
                        raise ValueError(
                            "Flux Ollama anormalement long (fragments) : coupé.")
                    if _time.monotonic() > deadline:
                        raise TimeoutError(
                            "Flux Ollama trop lent : échéance globale dépassée.")
                    if len(raw) > 65536:
                        continue
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(chunk, dict):
                        continue
                    if chunk.get("error"):
                        raise AssistantError(
                            "Ollama a renvoyé une erreur : "
                            + str(chunk["error"])[:300])
                    message = chunk.get("message")
                    text = message.get("content") \
                        if isinstance(message, dict) else ""
                    if not isinstance(text, str):
                        text = ""
                    if text:
                        total += len(text)
                        yield text[:max(0, MAX_REPLY_CHARS - (total - len(text)))]
                        if total >= MAX_REPLY_CHARS:
                            return
                    if chunk.get("done"):
                        return
            except OSError as exc:
                raise ValueError(f"Flux Ollama interrompu : {exc}") from exc

    def probe(self) -> dict:
        """État de la liaison, sans jamais lever d'exception.

        Timeout court (2 s) et cache de 5 s : la sonde ne doit jamais
        faire attendre une page (retour terrain v2.0 : navigateur qui
        abandonne pendant une sonde lente, ConnectionAbortedError).
        """
        import time as _time
        if self._probe_cache and _time.time() - self._probe_cache[0] < 5:
            return dict(self._probe_cache[1])
        config = self.settings()
        result = {"url": config["ollama_url"], "model": config["ollama_model"],
                  "reachable": False, "models": [], "model_present": None,
                  "error": ""}
        try:
            data = self._probe_transport(
                config["ollama_url"] + "/api/tags", PROBE_TIMEOUT)
            models = extract_ollama_models(data)
            result.update(reachable=True, models=models,
                          model_present=config["ollama_model"] in models)
        except Exception as exc:  # liaison absente : état normal, pas une faute
            result["error"] = type(exc).__name__
        self._probe_cache = (_time.time(), dict(result))
        return result

    # -- historique -------------------------------------------------------------
    def history(self, user: User, limit: int = 100) -> list:
        """Derniers messages du compte, du plus ancien au plus récent (borné).
        Derniers messages du compte, du plus ancien au plus récent (borné)."""
        if not user.can("chat.view"):
            raise AssistantError("Votre rôle ne vous autorise pas cette conversation.")
        try:
            limit = max(1, min(500, int(limit)))
        except (TypeError, ValueError):
            limit = 100
        rows = self.db.query(
            "SELECT * FROM chat_messages WHERE user_id = ?"
            " ORDER BY id DESC LIMIT ?", (user.id, limit))
        return list(reversed(rows))

    def clear_history(self, user: User, ip: str = "") -> int:
        """Efface l'historique du compte et retourne le nombre de messages."""
        if not user.can("chat.view"):
            raise AssistantError("Votre rôle ne vous autorise pas cette conversation.")
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM chat_messages WHERE user_id = ?", (user.id,))
        count = int(row["n"]) if row else 0
        self.db.execute("DELETE FROM chat_messages WHERE user_id = ?", (user.id,))
        self.db.audit("chat.historique_efface", user.id, user.username,
                      f"Historique de conversation effacé ({count} messages).", ip)
        return count

    def _store(self, user: User, role: str, source: str, content: str) -> None:
        self.db.execute(
            "INSERT INTO chat_messages(user_id, role, source, content, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (user.id, role, source, content, iso(utcnow())))

    def model_for(self, kind: str = "chat") -> str:
        """Modèle selon la tâche : rapide / rédaction / vision / défaut."""
        config = self.settings()
        key = {"rapide": "ollama_model_fast", "redaction": "ollama_model_write",
               "vision": "ollama_model_vision"}.get(kind, "")
        candidate = (config.get(key) or "") if key else ""
        if candidate and _MODEL_RE.match(candidate):
            return candidate
        return config["ollama_model"]

    def chat_timeout(self) -> float:
        """Délai de génération en secondes, borné entre 30 et 1800."""
        try:
            return max(30.0, min(1800.0,
                                 float(self.settings()["ollama_timeout"])))
        except (TypeError, ValueError):
            return CHAT_TIMEOUT

    def _record_error(self, detail: str) -> None:
        now = iso(utcnow())
        self.db.execute(
            "INSERT INTO settings(key, value, updated_at, updated_by)"
            " VALUES ('ollama_last_error', ?, ?, '7874')"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value,"
            " updated_at = excluded.updated_at",
            (f"{now} — {detail}"[:600], now))

    def prewarm(self, user: User, ip: str = "") -> dict:
        """Pré-chauffe le modèle (keep_alive) à l'ouverture du chat.

        Appel léger /api/generate sans prompt : force le chargement en
        VRAM avant le premier vrai message. Échec = cause réelle rendue,
        jamais avalée.
        """
        import time as _time
        if not user.can("chat.view"):
            raise AssistantError("Votre rôle ne vous autorise pas cette conversation.")
        config = self.settings()
        started = _time.monotonic()
        try:
            self._transport(
                config["ollama_url"] + "/api/generate",
                {"model": config["ollama_model"], "prompt": "",
                 "stream": False, "keep_alive": KEEP_ALIVE},
                self.chat_timeout())
        except Exception as exc:
            detail = describe_ollama_error(exc)
            self._record_error(detail)
            self.db.audit("chat.prechauffage_echec", user.id, user.username,
                          f"Pré-chauffage du modèle {config['ollama_model']} "
                          f"en échec : {detail}", ip)
            return {"ok": False, "model": config["ollama_model"],
                    "detail": detail,
                    "duration": round(_time.monotonic() - started, 1)}
        duration = round(_time.monotonic() - started, 1)
        self.db.audit("chat.prechauffage", user.id, user.username,
                      f"Modèle {config['ollama_model']} chargé "
                      f"({duration} s, keep_alive {KEEP_ALIVE}).", ip)
        return {"ok": True, "model": config["ollama_model"],
                "detail": f"Modèle chargé en {duration} s, gardé en mémoire "
                          f"{KEEP_ALIVE}.",
                "duration": duration}

    def complete(self, prompt: str, system: str = "", kind: str = "chat",
                 timeout: float | None = None, images: list | None = None) -> str:
        """Appel ponctuel au modèle local ; lève AssistantError si indisponible.

        Ne stocke rien, n'audite pas le contenu : l'appelant journalise.
        """
        if not isinstance(prompt, str) or not prompt.strip():
            raise AssistantError("Prompt vide ou invalide.")
        if len(prompt) > MAX_PROMPT_CHARS:
            raise AssistantError(
                f"Prompt trop long ({MAX_PROMPT_CHARS} caractères maximum).")
        if not isinstance(system, str):
            system = ""
        system = system[:20000]
        if images is not None:
            if not isinstance(images, list) or len(images) > MAX_IMAGES \
                    or any(not isinstance(img, str)
                           or len(img) > MAX_IMAGE_CHARS
                           or not re.fullmatch(r"[A-Za-z0-9+/=\s]+", img)
                           for img in images):
                raise AssistantError(
                    f"Images invalides ({MAX_IMAGES} maximum, base64 borné).")
        if timeout is not None:
            try:
                timeout = max(1.0, min(3600.0, float(timeout)))
            except (TypeError, ValueError):
                raise AssistantError("Délai invalide.")
        config = self.settings()
        message = {"role": "user", "content": prompt}
        if images:
            message["images"] = images
        messages = ([{"role": "system", "content": system}] if system else []) + [message]
        try:
            data = self._transport(
                config["ollama_url"] + "/api/chat",
                {"model": self.model_for(kind), "messages": messages,
                 "stream": False, "keep_alive": KEEP_ALIVE},
                timeout or self.chat_timeout())
        except Exception as exc:
            detail = describe_ollama_error(exc)
            self._record_error(detail)
            raise AssistantError(
                "Liaison NOVA OS indisponible. Cause technique : "
                + detail) from exc
        try:
            content = extract_ollama_content(data)
        except AssistantError as exc:
            self._record_error(str(exc))
            raise
        if not content:
            raise AssistantError("Réponse vide du modèle local.")
        return content[:30000]

    def pull_model(self, actor: User, model: str, ip: str = "") -> dict:
        """Demande à Ollama d'installer un modèle (API /api/pull, non streamé
        côté interface : l'appel attend la fin, timeout long)."""
        if not actor.can("settings.manage"):
            raise AssistantError("Seul l'EMPEREUR peut installer un modèle.")
        model = (model or "").strip()
        if not _MODEL_RE.match(model) or "/" in model:
            raise AssistantError(
                "Nom de modèle invalide : bibliothèque Ollama uniquement "
                "(ex. qwen2.5:7b, sans namespace de registre).")
        config = self.settings()
        try:
            data = self._transport(
                config["ollama_url"] + "/api/pull",
                {"model": model, "stream": False}, 3600.0)
        except Exception as exc:
            detail = describe_ollama_error(exc)
            self._record_error(detail)
            raise AssistantError(
                "Installation impossible. Cause technique : " + detail) from exc
        self._probe_cache = None
        self.db.audit("parametres.modele_installe", actor.id, actor.username,
                      f"Modèle Ollama installé depuis le site : {model}.", ip)
        status = data.get("status", "ok") if isinstance(data, dict) else "ok"
        return {"model": model, "status": str(status)[:200]}

    # -- conversation -------------------------------------------------------------
    def ask(self, user: User, message: str, stats: dict | None = None,
            ip: str = "", knowledge: str = "",
            sources: list | None = None) -> dict:
        """Question à 7874, une seule génération à la fois par compte (voir
        _ask)."""
        try:
            with self._chat_gate.slot(user.id):
                return self._ask(user, message, stats, ip, knowledge,
                                 sources)
        except Hardening60Error:
            raise AssistantError(
                "7874 traite déjà une de vos demandes : attendez sa "
                "réponse avant d'en envoyer une autre.")

    def _ask(self, user: User, message: str, stats: dict | None = None,
             ip: str = "", knowledge: str = "",
             sources: list | None = None) -> dict:
        """Pose une question à 7874 ; retourne {reply, source, liaison}.

        source vaut « ollama » si le modèle local a réellement répondu,
        « systeme » si c'est le repli intégré. L'audit ne contient jamais
        le contenu des messages, seulement leur taille et la source.
        """
        if not user.can("chat.view"):
            raise AssistantError("Votre rôle ne vous autorise pas cette conversation.")
        if not isinstance(message, str):
            raise AssistantError("Message invalide : texte attendu.")
        message = message.strip()
        if not message:
            raise AssistantError("Message vide.")
        if len(message) > MAX_MESSAGE_CHARS:
            raise AssistantError(
                f"Message trop long ({MAX_MESSAGE_CHARS} caractères maximum).")
        self._store(user, "user", "utilisateur", message)
        config = self.settings()
        reply, source, result_error = None, "systeme", ""
        try:
            recent = self.history(user, HISTORY_CONTEXT)
            prompt = system_prompt(user, stats)
            if knowledge:
                prompt += ("\n\nBase de connaissance impériale unifiée "
                           "(sources à citer, ne rien inventer au-delà) :\n"
                           + knowledge[:6000])
            messages = [{"role": "system", "content": prompt}]
            messages += [{"role": r["role"], "content": r["content"]}
                         for r in recent]
            data = self._transport(
                config["ollama_url"] + "/api/chat",
                {"model": config["ollama_model"], "messages": messages,
                 "stream": False, "keep_alive": KEEP_ALIVE,
                 "options": {"num_ctx": 8192}},
                self.chat_timeout())
            content = extract_ollama_content(data)
            if not content:
                raise AssistantError(
                    "Réponse vide du modèle local (HTTP 200 sans contenu) : "
                    "modèle peut-être encore en chargement, réessayez.")
            reply, source = content[:20000], "ollama"
        except Exception as exc:
            detail = describe_ollama_error(exc)
            self._record_error(detail)
            self.db.audit("chat.erreur_ollama", user.id, user.username,
                          f"Échec génération modèle {config['ollama_model']} : "
                          f"{detail}", ip)
            reply = self.fallback_reply(user, message, stats)
            if user.role == "EMPEREUR":
                reply += ("\n\nCause technique (diagnostic EMPEREUR) : "
                          + detail
                          + " Détail aussi dans Diagnostic et machine.")
            result_error = detail
        self._store(user, "assistant", source, reply)
        self.db.audit("chat.message", user.id, user.username,
                      f"Échange avec 7874 : question de {len(message)} caractères, "
                      f"réponse source « {source} » ({len(reply)} caractères).", ip)
        return {"reply": reply, "source": source,
                "model": config["ollama_model"], "url": config["ollama_url"],
                "sources": sources or [],
                # V6 : diagnostic technique et URL interne, EMPEREUR seul.
                "error_detail": result_error
                if user.role == "EMPEREUR" else ""}

    def ask_stream(self, user: User, message: str, stats: dict | None = None,
                   ip: str = "", knowledge: str = "",
                   sources: list | None = None):
        """Question à 7874 en flux de fragments, une génération par compte."""
        try:
            with self._chat_gate.slot(user.id):
                yield from self._ask_stream(user, message, stats, ip,
                                            knowledge, sources)
        except Hardening60Error:
            raise AssistantError(
                "7874 traite déjà une de vos demandes : attendez sa "
                "réponse avant d'en envoyer une autre.")

    def _ask_stream(self, user: User, message: str,
                    stats: dict | None = None, ip: str = "",
                    knowledge: str = "", sources: list | None = None):
        """Comme ask(), mais génère les fragments au fil de l'eau (V5).

        Événements : {"type": "delta", "text": ...} puis
        {"type": "done", "reply", "source", "model", "sources", "error_detail"}.
        En cas d'échec Ollama, le repli système part en un seul fragment,
        étiqueté comme tel. L'historique et l'audit sont tenus comme ask().
        """
        if not user.can("chat.view"):
            raise AssistantError("Votre rôle ne vous autorise pas cette conversation.")
        if not isinstance(message, str):
            raise AssistantError("Message invalide : texte attendu.")
        message = message.strip()
        if not message:
            raise AssistantError("Message vide.")
        if len(message) > MAX_MESSAGE_CHARS:
            raise AssistantError(
                f"Message trop long ({MAX_MESSAGE_CHARS} caractères maximum).")
        self._store(user, "user", "utilisateur", message)
        config = self.settings()
        parts: list[str] = []
        source, result_error = "ollama", ""
        try:
            recent = self.history(user, HISTORY_CONTEXT)
            prompt = system_prompt(user, stats)
            if knowledge:
                prompt += ("\n\nBase de connaissance impériale unifiée "
                           "(sources à citer, ne rien inventer au-delà) :\n"
                           + knowledge[:6000])
            messages = [{"role": "system", "content": prompt}]
            messages += [{"role": r["role"], "content": r["content"]}
                         for r in recent]
            for fragment in self._stream_transport(
                    config["ollama_url"] + "/api/chat",
                    {"model": config["ollama_model"], "messages": messages,
                     "stream": True, "keep_alive": KEEP_ALIVE,
                     "options": {"num_ctx": 8192}},
                    self.chat_timeout()):
                if fragment:
                    parts.append(fragment)
                    yield {"type": "delta", "text": fragment}
            if not "".join(parts).strip():
                raise AssistantError(
                    "Réponse vide du modèle local : modèle peut-être encore "
                    "en chargement, réessayez.")
        except Exception as exc:
            detail = describe_ollama_error(exc)
            self._record_error(detail)
            self.db.audit("chat.erreur_ollama", user.id, user.username,
                          f"Échec génération (flux) modèle "
                          f"{config['ollama_model']} : {detail}", ip)
            partial = "".join(parts).strip()
            reply = self.fallback_reply(user, message, stats)
            if partial:
                reply = (partial + "\n\n[Flux interrompu — repli système] "
                         + reply)
            if user.role == "EMPEREUR":
                reply += ("\n\nCause technique (diagnostic EMPEREUR) : "
                          + detail
                          + " Détail aussi dans Diagnostic et machine.")
            source, result_error = "systeme", detail
            parts = [reply]
            yield {"type": "delta", "text": reply, "replace": True}
        reply = "".join(parts)[:20000]
        self._store(user, "assistant", source, reply)
        self.db.audit("chat.message", user.id, user.username,
                      f"Échange avec 7874 (flux) : question de "
                      f"{len(message)} caractères, réponse source "
                      f"« {source} » ({len(reply)} caractères).", ip)
        yield {"type": "done", "reply": reply, "source": source,
               "model": config["ollama_model"], "url": config["ollama_url"],
               "sources": sources or [],
               "error_detail": result_error
               if user.role == "EMPEREUR" else ""}

    # -- repli système (sans IA, et il le dit) -------------------------------------
    def fallback_reply(self, user: User, message: str,
                       stats: dict | None = None) -> str:
        """Réponse système intégrée quand Ollama est injoignable (sans IA,
        dit)."""
        stats = stats or {}
        text = _normalize(message)
        majesty = "Votre Majesté" if user.role == "EMPEREUR" else user.display_name
        prefix = ("Liaison NOVA OS indisponible : le modèle local Ollama ne "
                  "répond pas. Réponse système intégrée de 7874, sans IA. ")
        if any(k in text for k in ("bonjour", "salut", "bonsoir")):
            return (prefix + f"Bonjour, {majesty}. Ordinateur Impérial 7874 "
                    "en ligne. Demandez-moi l'état du système, les compteurs "
                    "ou de l'aide pour naviguer.")
        if any(k in text for k in ("qui es-tu", "qui etes-vous", "ton nom",
                                   "votre nom")):
            return (prefix + "Je suis l'Ordinateur Impérial, numéro "
                    "d'identification 7874, intelligence centrale de l'Empire. "
                    "Devise : « Comprendre. Analyser. Organiser. Exécuter. "
                    "Vérifier. Archiver. »")
        if "chancelier" in text:
            chancellor = stats.get("grand_chancelier")
            if chancellor:
                return prefix + f"Le Grand Chancelier en fonction est {chancellor}."
            return (prefix + "Le poste de Grand Chancelier est vacant : aucune "
                    "nomination à ce jour. Le contrat préparé attend la "
                    "décision de Sa Majesté (module Personnel).")
        if "departement" in text:
            return (prefix + f"{stats.get('departements', 6)} départements, "
                    f"{stats.get('departements_a_retrouver', '?')} nom(s) encore "
                    "à retrouver dans les archives — rien n'est inventé. "
                    "Détail dans le module Départements.")
        if "decision" in text:
            return (prefix + f"{stats.get('decisions', '?')} décisions au "
                    f"registre : {stats.get('decisions_validees', '?')} validées, "
                    f"{stats.get('decisions_a_verifier', '?')} à vérifier. "
                    "Registre complet dans le module Décisions.")
        if any(k in text for k in ("archive", "document")):
            return (prefix + f"{stats.get('documents', '?')} documents dans les "
                    "archives documentaires (12 catégories). Recherche plein "
                    "texte dans le module Archives.")
        if any(k in text for k in ("personnel", "effectif", "agent")):
            return (prefix + f"{stats.get('personnel_actif', '?')} fiches "
                    "personnel actives. Hiérarchie et fiches dans le module "
                    "Personnel.")
        if any(k in text for k in ("etat", "systeme", "compteur", "rapport",
                                   "situation", "resume", "bilan")):
            chancellor = stats.get("grand_chancelier") or "poste vacant"
            return (prefix + "État d'IMPERIUM OS : "
                    f"{stats.get('departements', '?')} départements "
                    f"({stats.get('departements_a_retrouver', '?')} à retrouver), "
                    f"{stats.get('decisions', '?')} décisions "
                    f"({stats.get('decisions_validees', '?')} validées, "
                    f"{stats.get('decisions_a_verifier', '?')} à vérifier), "
                    f"{stats.get('documents', '?')} documents d'archives, "
                    f"{stats.get('personnel_actif', '?')} personnel actif, "
                    f"Grand Chancelier : {chancellor}, "
                    f"{stats.get('sessions_actives', '?')} session(s) ouverte(s). "
                    "Tout est en ordre.")
        if any(k in text for k in ("aide", "help", "que peux", "que sais",
                                   "navigation", "module")):
            return (prefix + "Je peux vous donner l'état du système et les "
                    "compteurs (départements, décisions, archives, personnel, "
                    "Grand Chancelier). Pour le reste, les modules sont dans "
                    "la navigation : Tableau de bord, Départements, Décisions, "
                    "Archives, Personnel, Recherche, NOVA CORE. Pour une vraie "
                    "conversation, démarrez Ollama sur cette machine et "
                    "vérifiez le modèle dans Paramètres (EMPEREUR).")
        if any(k in text for k in ("ollama", "nova", "liaison", "modele",
                                   "ia ", "intelligence")):
            config = self.settings()
            return (prefix + f"La liaison vise {config['ollama_url']}, modèle "
                    f"« {config['ollama_model']} ». Démarrez Ollama, vérifiez "
                    "que le modèle est installé (ollama list), puis ajustez "
                    "URL et modèle dans Paramètres si besoin.")
        return (prefix + f"Je n'ai pas de réponse système pour cela, {majesty}. "
                "Essayez « état du système », « départements », « décisions », "
                "« personnel » ou « aide » — ou démarrez Ollama pour la "
                "conversation complète avec le modèle local.")
