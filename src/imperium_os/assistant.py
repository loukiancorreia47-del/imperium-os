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
from urllib.parse import urlparse

from .db import Database, iso, utcnow
from .identity import IdentityError, User

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5"
MAX_MESSAGE_CHARS = 2000
HISTORY_CONTEXT = 12          # messages récents transmis au modèle
PROBE_TIMEOUT = 2.0  # sonde rapide : ne jamais bloquer une page (retour terrain v2.0)           # secondes, test de liaison
CHAT_TIMEOUT = 120.0          # secondes, génération locale parfois lente
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-:/]{0,79}$")


class AssistantError(IdentityError):
    """Erreur affichable du module Ordinateur Impérial."""


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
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

    def __init__(self, db: Database, transport=None, probe_transport=None):
        self.db = db
        self._transport = transport or self._http_post_json
        self._probe_transport = probe_transport or self._http_get_json
        self._probe_cache: tuple[float, dict] | None = None

    # -- réglages (EMPEREUR) ---------------------------------------------------
    def settings(self) -> dict:
        rows = self.db.query("SELECT key, value FROM settings")
        values = {r["key"]: r["value"] for r in rows}
        return {
            "ollama_url": values.get("ollama_url") or DEFAULT_OLLAMA_URL,
            "ollama_model": values.get("ollama_model") or DEFAULT_OLLAMA_MODEL,
        }

    def update_settings(self, actor: User, ollama_url: str, ollama_model: str,
                        ip: str = "") -> dict:
        if not actor.can("settings.manage"):
            raise AssistantError(
                "Seul l'EMPEREUR peut modifier les paramètres de la liaison.")
        url = (ollama_url or "").strip().rstrip("/")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc \
                or parsed.username or parsed.password:
            raise AssistantError(
                "URL Ollama invalide : http(s)://hôte:port attendu, "
                "sans identifiants (ex. http://127.0.0.1:11434).")
        model = (ollama_model or "").strip()
        if not _MODEL_RE.match(model):
            raise AssistantError(
                "Nom de modèle invalide (ex. qwen2.5 ou qwen2.5:7b).")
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
    def _http_get_json(url: str, timeout: float) -> dict:
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    @staticmethod
    def _http_post_json(url: str, payload: dict, timeout: float) -> dict:
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url, data=data, method="POST",
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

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
            models = [m.get("name", "") for m in data.get("models", [])
                      if isinstance(m, dict) and m.get("name")]
            result.update(reachable=True, models=models,
                          model_present=config["ollama_model"] in models)
        except Exception as exc:  # liaison absente : état normal, pas une faute
            result["error"] = type(exc).__name__
        self._probe_cache = (_time.time(), dict(result))
        return result

    # -- historique -------------------------------------------------------------
    def history(self, user: User, limit: int = 100) -> list:
        if not user.can("chat.view"):
            raise AssistantError("Votre rôle ne vous autorise pas cette conversation.")
        rows = self.db.query(
            "SELECT * FROM chat_messages WHERE user_id = ?"
            " ORDER BY id DESC LIMIT ?", (user.id, int(limit)))
        return list(reversed(rows))

    def clear_history(self, user: User, ip: str = "") -> int:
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

    # -- conversation -------------------------------------------------------------
    def ask(self, user: User, message: str, stats: dict | None = None,
            ip: str = "") -> dict:
        """Pose une question à 7874 ; retourne {reply, source, liaison}.

        source vaut « ollama » si le modèle local a réellement répondu,
        « systeme » si c'est le repli intégré. L'audit ne contient jamais
        le contenu des messages, seulement leur taille et la source.
        """
        if not user.can("chat.view"):
            raise AssistantError("Votre rôle ne vous autorise pas cette conversation.")
        message = (message or "").strip()
        if not message:
            raise AssistantError("Message vide.")
        if len(message) > MAX_MESSAGE_CHARS:
            raise AssistantError(
                f"Message trop long ({MAX_MESSAGE_CHARS} caractères maximum).")
        self._store(user, "user", "utilisateur", message)
        config = self.settings()
        reply, source = None, "systeme"
        try:
            recent = self.history(user, HISTORY_CONTEXT)
            messages = [{"role": "system", "content": system_prompt(user, stats)}]
            messages += [{"role": r["role"], "content": r["content"]}
                         for r in recent]
            data = self._transport(
                config["ollama_url"] + "/api/chat",
                {"model": config["ollama_model"], "messages": messages,
                 "stream": False},
                CHAT_TIMEOUT)
            content = ((data.get("message") or {}).get("content") or "").strip()
            if not content:
                raise AssistantError("Réponse vide du modèle local.")
            reply, source = content[:20000], "ollama"
        except Exception:
            reply = self.fallback_reply(user, message, stats)
        self._store(user, "assistant", source, reply)
        self.db.audit("chat.message", user.id, user.username,
                      f"Échange avec 7874 : question de {len(message)} caractères, "
                      f"réponse source « {source} » ({len(reply)} caractères).", ip)
        return {"reply": reply, "source": source,
                "model": config["ollama_model"], "url": config["ollama_url"]}

    # -- repli système (sans IA, et il le dit) -------------------------------------
    def fallback_reply(self, user: User, message: str,
                       stats: dict | None = None) -> str:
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
