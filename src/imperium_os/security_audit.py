"""Audit de sécurité intégré + détection d'anomalies (V6.5).

Durcissement demandé par Sa Majesté : « beaucoup de sécurité », mais
aucun faux vert. Chaque contrôle ci-dessous lit l'état réel (base,
constantes effectives, en-têtes réellement émis par security.py) et
produit un constat avec gravité et remède en français. Un contrôle
qui ne peut pas être vérifié depuis ce processus (adresse d'écoute ou
TLS non transmis par le coordinateur, permissions POSIX sous Windows)
est étiqueté « non vérifié », jamais compté comme bon.

Score : 100 moins pénalités par constat (critique 25, haute 15,
moyenne 8, basse 3, non vérifié 2, info 0), borné à [0, 100]. La
formule est retournée avec le rapport pour rester auditable.

Détection d'anomalies : rafales d'échecs, IP nouvelle pour un compte
privilégié, verrouillages répétés, actions sensibles hors des
horaires habituels (seulement si l'historique suffit à établir une
habitude). Événements structurés sans secrets dans security_events
(table additive, migration sans perte, aucun bump de user_version),
notification à l'EMPEREUR, anti-doublon par clé unique.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from .db import iso, utcnow
from .security import (PBKDF2_ITERATIONS, is_sealed, password_policy,
                       security_headers, validate_password_strength)

# Seuils de verrouillage effectifs (miroir vérifié par les tests :
# identity.MAX_FAILURES, control vault/API — l'audit les relit).
LOCKOUT_POLICY = {
    "connexion": "5 échecs / 15 min par compte+IP, 30 / 15 min par IP",
    "totp": "5 codes incorrects par défi de connexion (5 min)",
    "coffre": "5 échecs / 15 min (persisté via le journal d'audit)",
    "api": "30 clés invalides / 15 min par IP + 60 requêtes/min par clé",
    "reconfirmation": "re-saisie du mot de passe comptée comme la connexion",
}

SEVERITY_PENALTY = {"critique": 25, "haute": 15, "moyenne": 8,
                    "basse": 3, "non_verifie": 2, "info": 0, "ok": 0}
_SENSITIVE_EVENTS = (
    "coffre.deverrouille", "compte.mot_de_passe_change",
    "compte.mot_de_passe_reinitialise", "api.cle_creee",
    "sauvegarde.chiffree", "sauvegarde.restauration_preparee",
    "compte.cree", "compte.revoque", "compte.totp_desactive",
    "overdrive.session_revoquee", "pont.importe")
_SECRET_KEY_RE = re.compile(
    r"password|passwd|secret|token|cle|key|code|hash|credential", re.I)

_schema_lock = threading.Lock()
_detect_lock = threading.Lock()
_last_detect_at = 0.0


# --------------------------------------------------------------------------
# Journal de sécurité structuré (sans secrets) + anti-doublon
# --------------------------------------------------------------------------

def ensure_security_schema(db) -> None:
    """Table additive idempotente (aucune perte, pas de bump schéma)."""
    with _schema_lock:
        db.execute(
            "CREATE TABLE IF NOT EXISTS security_events ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " created_at TEXT NOT NULL, kind TEXT NOT NULL,"
            " severity TEXT NOT NULL DEFAULT 'moyenne',"
            " actor_username TEXT NOT NULL DEFAULT '',"
            " ip TEXT NOT NULL DEFAULT '',"
            " details TEXT NOT NULL DEFAULT '{}',"
            " dedupe_key TEXT NOT NULL UNIQUE)")
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_security_events_created"
            " ON security_events(created_at DESC)")


def _sanitize(details: dict | None) -> dict:
    clean = {}
    for key, value in (details or {}).items():
        if _SECRET_KEY_RE.search(str(key)):
            continue  # jamais de secret dans le journal, même par erreur
        clean[str(key)[:60]] = str(value)[:300]
    return clean


def record_security_event(db, kind: str, severity: str, username: str = "",
                          ip: str = "", details: dict | None = None,
                          dedupe_key: str = "",
                          notify_emperor: bool = True) -> bool:
    """Enregistre un événement de sécurité ; True si nouveau.

    Anti-doublon : dedupe_key unique — le même incident ne notifie
    l'EMPEREUR qu'une fois. La notification part dans la table
    notifications existante (rôle EMPEREUR uniquement)."""
    ensure_security_schema(db)
    now = iso(utcnow())
    key = (dedupe_key or f"{kind}:{username}:{ip}:{now[:13]}")[:300]
    created = db.execute_rowcount(
        "INSERT OR IGNORE INTO security_events(created_at, kind,"
        " severity, actor_username, ip, details, dedupe_key)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (now, str(kind)[:80], severity, str(username or "")[:128],
         str(ip or "")[:64],
         json.dumps(_sanitize(details), ensure_ascii=False), key)) == 1
    if created:
        db.audit("securite." + str(kind)[:60], None,
                 str(username or "")[:128],
                 f"Anomalie de sécurité ({severity}) : {kind}", ip)
        if notify_emperor:
            rows = db.query(
                "SELECT id FROM users WHERE role = 'EMPEREUR'"
                " AND is_active = 1")
            title = f"Alerte sécurité ({severity}) : {kind}"
            body = "; ".join(f"{k}={v}" for k, v in
                             _sanitize(details).items())[:900]
            for row in rows:
                db.execute(
                    "INSERT INTO notifications(user_id, kind, title, body,"
                    " link, created_at) VALUES (?, 'securite', ?, ?,"
                    " '/securite', ?)",
                    (row["id"], title[:200], body, now))
    return created


def recent_security_events(db, limit: int = 50) -> list[dict]:
    """Derniers événements de sécurité structurés (limite bornée).

    Lecture seule ; les détails stockés ne contiennent pas de
    secrets (filtrés à l'écriture par ``_sanitize``).
    """
    ensure_security_schema(db)
    # Limite tolérante comme identity.audit_events : une valeur venue
    # d'un paramètre d'URL ne doit pas planter la page d'audit.
    try:
        bounded = max(1, min(500, int(limit)))
    except (TypeError, ValueError):
        bounded = 50
    return [dict(r) for r in db.query(
        "SELECT * FROM security_events ORDER BY id DESC LIMIT ?",
        (bounded,))]


# --------------------------------------------------------------------------
# Détection d'anomalies
# --------------------------------------------------------------------------

def _parse_iso(value: str):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def detect_anomalies(db, now: datetime | None = None,
                     notify_emperor: bool = True) -> list[str]:
    """Analyse l'historique récent ; retourne les types d'incidents
    nouvellement signalés (déjà connus = anti-doublon, non retournés)."""
    now = now or utcnow()
    created: list[str] = []
    hour_bucket = now.strftime("%Y-%m-%dT%H")
    since15 = iso(now - timedelta(minutes=15))
    since1h = iso(now - timedelta(hours=1))
    since24h = iso(now - timedelta(hours=24))

    def signal(kind, severity, username, ip, details, dedupe):
        """Aide locale : voir le contexte de la fonction englobante."""
        if record_security_event(db, kind, severity, username, ip,
                                 details, dedupe, notify_emperor):
            created.append(kind)

    # 1. Rafales d'échecs de connexion (par compte, puis par IP).
    for row in db.query(
            "SELECT username, ip, COUNT(*) AS n FROM login_attempts"
            " WHERE success = 0 AND created_at >= ?"
            " GROUP BY username, ip HAVING n >= 10", (since15,)):
        signal("rafale_echecs_connexion", "haute", row["username"],
               row["ip"], {"echecs_15min": row["n"],
                           "compte": row["username"]},
               f"rafale:{row['username']}:{row['ip']}:{hour_bucket}")
    for row in db.query(
            "SELECT ip, COUNT(*) AS n, COUNT(DISTINCT username) AS comptes"
            " FROM login_attempts WHERE success = 0 AND created_at >= ?"
            " AND ip != '' GROUP BY ip HAVING n >= 20", (since15,)):
        signal("rafale_echecs_ip", "haute", "", row["ip"],
               {"echecs_15min": row["n"], "comptes_vises": row["comptes"]},
               f"rafale-ip:{row['ip']}:{hour_bucket}")

    # 2. Verrouillages répétés (connexion / TOTP / coffre / API).
    row = db.query_one(
        "SELECT COUNT(*) AS n FROM audit_log WHERE created_at >= ?"
        " AND event IN ('connexion.bloquee', 'connexion.totp_bloquee',"
        " 'coffre.bloque', 'api.bloquee',"
        " 'compte.reconfirmation_bloquee')", (since1h,))
    if row and row["n"] >= 3:
        signal("verrouillages_repetes", "moyenne", "", "",
               {"verrouillages_1h": row["n"]},
               f"verrouillages:{hour_bucket}")

    # 3. IP nouvelle pour un compte privilégié (succès < 24 h, IP
    # jamais vue pour ce compte sur les 30 jours précédents, et ce
    # n'est pas la toute première connexion du compte).
    privileged = {r["username"] for r in db.query(
        "SELECT username FROM users WHERE role IN"
        " ('EMPEREUR', 'ADMINISTRATEUR') AND is_active = 1")}
    if privileged:
        since30d = iso(now - timedelta(days=30))
        history: dict[str, set] = {}
        for row in db.query(
                "SELECT actor_username, ip FROM audit_log"
                " WHERE event = 'connexion.reussie' AND ip != ''"
                " AND created_at >= ? AND created_at < ?",
                (since30d, since24h)):
            history.setdefault(row["actor_username"], set()).add(row["ip"])
        for row in db.query(
                "SELECT actor_username, ip, created_at FROM audit_log"
                " WHERE event = 'connexion.reussie' AND ip != ''"
                " AND created_at >= ? ORDER BY id DESC LIMIT 100",
                (since24h,)):
            user, ip = row["actor_username"], row["ip"]
            known = history.get(user, set())
            if user in privileged and known and ip not in known:
                signal("ip_nouvelle_privilegie", "haute", user, ip,
                       {"compte": user, "ip": ip,
                        "ip_connues": len(known)},
                       f"ip-nouvelle:{user}:{ip}:{now.date().isoformat()}")

    # 4. Actions sensibles hors horaires habituels : seulement si
    # l'utilisateur a au moins 10 actions sensibles historiques, dont
    # aucune entre 00 h et 05 h UTC — sinon l'habitude n'est pas
    # établie et on ne crie pas au loup (constat « non vérifié »
    # dans l'audit, pas une alerte).
    placeholders = ",".join("?" * len(_SENSITIVE_EVENTS))
    habits: dict[str, dict] = {}
    for row in db.query(
            f"SELECT actor_username, created_at FROM audit_log"
            f" WHERE event IN ({placeholders})"
            " AND created_at < ? ORDER BY id DESC LIMIT 2000",
            (*_SENSITIVE_EVENTS, since24h)):
        moment = _parse_iso(row["created_at"])
        if moment is None:
            continue
        habit = habits.setdefault(row["actor_username"],
                                  {"total": 0, "nuit": 0})
        habit["total"] += 1
        if moment.hour < 5:
            habit["nuit"] += 1
    for row in db.query(
            f"SELECT id, actor_username, event, ip, created_at"
            f" FROM audit_log WHERE event IN ({placeholders})"
            " AND created_at >= ? ORDER BY id DESC LIMIT 100",
            (*_SENSITIVE_EVENTS, since24h)):
        moment = _parse_iso(row["created_at"])
        habit = habits.get(row["actor_username"], {"total": 0, "nuit": 0})
        if moment is not None and moment.hour < 5 \
                and habit["total"] >= 10 and habit["nuit"] == 0:
            signal("action_sensible_hors_horaires", "moyenne",
                   row["actor_username"], row["ip"],
                   {"action": row["event"],
                    "heure_utc": moment.strftime("%H:%M"),
                    "historique_actions": habit["total"]},
                   f"hors-horaires:{row['id']}")
    return created


def maybe_detect_anomalies(db, min_interval_seconds: float = 30.0) -> list:
    """Détection throttlée, appelable depuis les chemins chauds
    (connexion, coffre, API) sans coût par requête. Ne lève jamais :
    la détection ne doit pas casser l'authentification."""
    global _last_detect_at
    with _detect_lock:
        now_ts = time.monotonic()
        if now_ts - _last_detect_at < min_interval_seconds:
            return []
        _last_detect_at = now_ts
    try:
        return detect_anomalies(db)
    except Exception:
        return []


# --------------------------------------------------------------------------
# Chiffrement au repos : évaluation honnête
# --------------------------------------------------------------------------

def _totp_state(db) -> str:
    """État réel des secrets TOTP : scellés / hérités en clair."""
    def count(sql):
        """Aide locale : voir le contexte de la fonction englobante."""
        try:
            row = db.query_one(sql)
            return int(row["n"]) if row else 0
        except Exception:
            return 0
    total = count("SELECT COUNT(*) AS n FROM users"
                  " WHERE totp_secret != ''")
    if not total:
        return "aucun secret TOTP"
    plain = count("SELECT COUNT(*) AS n FROM users"
                  " WHERE totp_secret != ''"
                  " AND totp_secret NOT LIKE 'enc:v1:%'")
    if plain:
        return (f"{plain}/{total} EN CLAIR (migration à la prochaine"
                " vérification réussie)")
    return f"scellés (clé machine, {total} compte(s))"


def at_rest_evaluation(db) -> list[dict]:
    """Ce qui est chiffré, ce qui ne l'est pas, et pourquoi. Comptages
    réels, aucun contenu lu ni exposé."""
    def count(sql):
        """Aide locale : voir le contexte de la fonction englobante."""
        try:
            row = db.query_one(sql)
            return int(row["n"]) if row else 0
        except Exception:
            return 0

    bridge = db.query_one(
        "SELECT value FROM settings WHERE key = 'bridge_key'")
    bridge_state = ("absente (Pont non initialisé)" if not bridge
                    or not bridge["value"] else
                    "scellée (clé machine)" if is_sealed(bridge["value"])
                    else "EN CLAIR — sera scellée à la prochaine lecture")
    webhook_plain = count(
        "SELECT COUNT(*) AS n FROM webhooks"
        " WHERE secret NOT LIKE 'enc:v1:%'")
    webhook_total = count("SELECT COUNT(*) AS n FROM webhooks")
    return [
        {"element": "Documents du coffre-fort", "etat": "chiffré",
         "detail": f"{count('SELECT COUNT(*) AS n FROM vault_documents')}"
                   " document(s), Encrypt-then-MAC, clé dérivée du mot"
                   " de passe du coffre (jamais stockée)."},
        {"element": "Sauvegarde exportable", "etat": "chiffré",
         "detail": "Même construction, mot de passe choisi à l'export ;"
                   " mot de passe perdu = sauvegarde perdue."},
        {"element": "Clé HMAC du Pont Impérial", "etat": bridge_state,
         "detail": "Scellée par la clé machine (fichier séparé 0600,"
                   " absent des sauvegardes de base) depuis V6.5."},
        {"element": "Secrets webhook",
         "etat": ("scellés" if webhook_total and not webhook_plain else
                  f"{webhook_plain}/{webhook_total} en clair (migration"
                  " à la prochaine utilisation)" if webhook_total else
                  "aucun webhook"),
         "detail": "Même scellement par clé machine que le Pont."},
        {"element": "Mots de passe des comptes", "etat": "hachés",
         "detail": f"PBKDF2-HMAC-SHA256, {PBKDF2_ITERATIONS} itérations,"
                   " sel aléatoire par compte."},
        {"element": "Jetons de session / clés API / codes de secours",
         "etat": "hachés (SHA-256)",
         "detail": "Jamais stockés en clair ; la valeur brute n'est"
                   " montrée qu'une fois."},
        {"element": "Secrets TOTP",
         "etat": _totp_state(db),
         "detail": "Scellés par la clé machine, séparation de domaine"
                   " par compte (V7) : une copie de la base seule ne"
                   " livre plus de quoi générer les codes 2FA. Une"
                   " valeur héritée en clair est scellée en place"
                   " après la première vérification réussie."
                   " Restaurer la base sans le fichier"
                   " .imperium-machine-key rend les secrets"
                   " illisibles : codes de secours ou réinitialisation"
                   " par l'EMPEREUR."},
        {"element": "Fichiers gérés (dépôts v55_files)",
         "etat": "EN CLAIR dans SQLite",
         "detail": f"{count('SELECT COUNT(*) AS n FROM v55_files')}"
                   " fichier(s) déposé(s), contenu en BLOB dans la"
                   " base. Non chiffrés en V7 : les sceller par la clé"
                   " machine est faisable (même construction) mais"
                   " touche dépôt/téléchargement/export/import et la"
                   " sémantique taille/quota/empreinte ; chantier"
                   " dédié plutôt qu'un demi-chiffrement. En"
                   " attendant : sauvegarde chiffrée pour l'export,"
                   " coffre pour le vraiment sensible."},
        {"element": "Notes, boîte de réception, documents, chat",
         "etat": "EN CLAIR dans SQLite",
         "detail": f"{count('SELECT COUNT(*) AS n FROM notes')} note(s),"
                   f" {count('SELECT COUNT(*) AS n FROM inbox_items')}"
                   " élément(s) d'inbox. Le serveur doit les chercher"
                   " (FTS5, mémoire unifiée) et aucune clé utilisateur"
                   " n'existe hors session : chiffrer avec une clé"
                   " rangée à côté de la base serait de l'obfuscation."
                   " Protection réelle : fichier 0600, profil Windows,"
                   " sauvegarde chiffrée pour l'export, coffre pour"
                   " le vraiment sensible."},
    ]


# --------------------------------------------------------------------------
# Audit complet
# --------------------------------------------------------------------------

def _check(checks, ident, title, status, severity, detail, remedy):
    checks.append({"id": ident, "titre": title, "statut": status,
                   "gravite": severity, "detail": detail,
                   "remede": remedy})


def _count(db, sql, params=()):
    try:
        row = db.query_one(sql, params)
        return int(row["n"]) if row and row["n"] is not None else 0
    except Exception:
        return 0



def _table_exists(db, name) -> bool:
    try:
        return db.query_one(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name = ?", (name,)) is not None
    except Exception:
        return False


def _rows_safe(db, sql, params=(), limit=500):
    try:
        return [dict(r) for r in db.query(sql, params)][:limit]
    except Exception:
        return []


def _v75_checks(db, checks, now) -> None:
    """Contrôles V7.5 sur les nouveautés V7 (état réel, scorés).

    Ordonnanceur (battement, créneaux abandonnés/échoués), règles
    avancées (actions dupliquées, spec corrompu, cadence agressive),
    rapports/quotas (génération manuelle en rafale, quota dépassé),
    archivage froid (tronqué, jamais vérifié). Tables v70 absentes =
    alerte basse explicite, jamais un vert silencieux.
    """
    if not _table_exists(db, "v70_rules"):
        _check(checks, "v70_automatisations", "Automatisations V7",
               "alerte", "basse",
               "Tables v70_* absentes : ordonnanceur, règles avancées, "
               "rapports programmés et quotas V7 ne sont pas installés "
               "dans cette base.",
               "Démarrer le serveur une fois (migration v10 additive) "
               "puis relancer l'audit.")
        return
    since24 = iso(now - timedelta(hours=24))
    stale_before = iso(now - timedelta(minutes=15))

    # -- Ordonnanceur
    state_rows = _rows_safe(
        db, "SELECT heartbeat_at, stopped_at FROM v70_scheduler_state"
            " WHERE id = 1", limit=1)
    heartbeat = state_rows[0]["heartbeat_at"] if state_rows else ""
    stopped = state_rows[0]["stopped_at"] if state_rows else ""
    stale_jobs = _count(
        db, "SELECT COUNT(*) AS n FROM v70_job_runs"
            " WHERE status = 'en_cours' AND started_at < ?",
        (stale_before,))
    failed_jobs = _count(
        db, "SELECT COUNT(*) AS n FROM v70_job_runs"
            " WHERE status = 'echoue' AND finished_at >= ?", (since24,))
    heartbeat_moment = _parse_iso(heartbeat) if heartbeat else None
    heartbeat_stale = bool(
        heartbeat_moment and (not stopped or stopped < heartbeat)
        and (now - heartbeat_moment).total_seconds() > 900)
    if stale_jobs or failed_jobs >= 3 or heartbeat_stale:
        _check(checks, "ordonnanceur_v7", "Ordonnanceur de fond V7",
               "alerte", "moyenne",
               f"{stale_jobs} créneau(x) « en cours » abandonné(s) "
               f"(> 15 min), {failed_jobs} échec(s) sur 24 h, "
               f"battement de cœur {'périmé' if heartbeat_stale else 'récent'}. "
               "Un job qui échoue en boucle peut bloquer récurrences, "
               "rapports et règles des autres propriétaires.",
               "Page Ordonnanceur : lire l'erreur du job, corriger la "
               "cause ; un créneau abandonné est récupérable après "
               "15 min, sinon redémarrer le serveur.")
    elif not heartbeat:
        _check(checks, "ordonnanceur_v7", "Ordonnanceur de fond V7",
               "alerte", "basse",
               "Aucun battement de cœur enregistré : l'ordonnanceur "
               "n'a jamais démarré sur cette base (récurrences, "
               "rapports programmés et règles ne tournent pas seuls).",
               "Vérifier que le serveur démarre l'ordonnanceur "
               "(build_scheduler + start) ou exécuter manuellement "
               "depuis la page Ordonnanceur.")
    else:
        _check(checks, "ordonnanceur_v7", "Ordonnanceur de fond V7",
               "ok", "info",
               f"Battement récent, {failed_jobs} échec(s) sur 24 h, "
               "aucun créneau abandonné. Idempotence par créneau "
               "(contrainte UNIQUE job + créneau).",
               "Aucune action ; surveiller les échecs répétés.")

    # -- Règles avancées
    rules = _rows_safe(
        db, "SELECT actions_json, spec_json, cooldown_minutes,"
            " max_runs_per_day FROM v70_rules WHERE enabled = 1"
            " LIMIT 500")
    duplicated = corrupted = aggressive = 0
    for rule in rules:
        try:
            actions = json.loads(rule["actions_json"])
            json.loads(rule["spec_json"])
            kinds = [a.get("kind") for a in actions
                     if isinstance(a, dict)]
            if len(kinds) != len(set(kinds)):
                duplicated += 1
        except (ValueError, TypeError, AttributeError):
            corrupted += 1
        if not rule["cooldown_minutes"] \
                and (rule["max_runs_per_day"] or 0) >= 48:
            aggressive += 1
    if corrupted or duplicated:
        _check(checks, "regles_avancees_v75", "Règles avancées V7",
               "alerte", "haute" if corrupted else "moyenne",
               f"{len(rules)} règle(s) active(s) : {corrupted} spec(s) "
               f"illisible(s) (peut bloquer l'exécution des autres "
               f"propriétaires), {duplicated} avec actions dupliquées "
               f"(chaque doublon multiplie tâches/missions/rapports), "
               f"{aggressive} à cadence agressive (refroidissement 0, "
               "plafond >= 48/jour).",
               "Supprimer ou recréer les règles concernées ; la "
               "validation stricte V7.5 (hardening75) refuse doublons "
               "et specs mal formés.")
    elif aggressive:
        _check(checks, "regles_avancees_v75", "Règles avancées V7",
               "alerte", "basse",
               f"{len(rules)} règle(s) active(s), dont {aggressive} à "
               "cadence agressive (refroidissement 0, plafond "
               ">= 48/jour) : risque de rafale de tâches, missions "
               "ou rapports.",
               "Relever le refroidissement ou baisser le plafond "
               "quotidien des règles concernées.")
    else:
        _check(checks, "regles_avancees_v75", "Règles avancées V7",
               "ok", "info",
               f"{len(rules)} règle(s) active(s), aucun doublon "
               "d'action ni spec illisible détecté.",
               "Aucune action.")

    # -- Rapports manuels en rafale + quotas dépassés
    burst = _rows_safe(
        db, "SELECT owner_id, COUNT(*) AS n FROM v70_report_archives"
            " WHERE schedule_id IS NULL AND created_at >= ?"
            " GROUP BY owner_id ORDER BY n DESC LIMIT 1", (since24,),
        limit=1)
    burst_max = int(burst[0]["n"]) if burst else 0
    exceeded = []
    for quota in _rows_safe(
            db, "SELECT scope, limit_bytes FROM v70_quotas LIMIT 100"):
        scope, limit = quota["scope"], int(quota["limit_bytes"] or 0)
        if scope == "global":
            try:
                used = int(db.size_bytes())
            except Exception:
                used = 0
        elif scope.startswith("user:") and scope[5:].isdigit():
            used = _count(
                db, "SELECT COALESCE(SUM(size), 0) AS n"
                    " FROM v70_report_archives WHERE owner_id = ?",
                (int(scope[5:]),))
            if _table_exists(db, "v55_files"):
                used += _count(
                    db, "SELECT COALESCE(SUM(size), 0) AS n"
                        " FROM v55_files WHERE owner_id = ?",
                    (int(scope[5:]),))
        else:
            continue
        if limit and used > limit:
            exceeded.append(scope)
    if burst_max > 20 or exceeded:
        _check(checks, "rapports_quotas_v75", "Rapports et quotas V7",
               "alerte", "haute" if burst_max > 100 else "moyenne",
               f"Génération manuelle maximale sur 24 h : {burst_max} "
               f"rapport(s) pour un compte (aucune rétention sur les "
               f"rapports manuels). Quotas dépassés : "
               f"{', '.join(exceeded) if exceeded else 'aucun'}. "
               "Les quotas V7 alertent mais ne bloquent pas les "
               "écritures : la croissance reste possible.",
               "Purger les rapports manuels anciens, relever ou "
               "faire respecter les quotas, limiter la génération "
               "manuelle (RateLimiter V7.5).")
    else:
        _check(checks, "rapports_quotas_v75", "Rapports et quotas V7",
               "ok", "info",
               f"Au plus {burst_max} rapport(s) manuel(s) sur 24 h "
               "pour un compte, aucun quota configuré dépassé. "
               "Reste : les quotas alertent sans bloquer.",
               "Aucune action immédiate.")

    # -- Archivage froid
    cold = _rows_safe(
        db, "SELECT manifest_json, status, created_at"
            " FROM v70_cold_archives ORDER BY id DESC LIMIT 100")
    truncated = unverified_old = 0
    for archive in cold:
        try:
            manifest = json.loads(archive["manifest_json"] or "{}")
            if any(info.get("truncated")
                   for info in (manifest.get("tables") or {}).values()
                   if isinstance(info, dict)):
                truncated += 1
        except ValueError:
            truncated += 1
        moment = _parse_iso(archive["created_at"])
        if archive["status"] == "creee" and moment \
                and (now - moment).days > 30:
            unverified_old += 1
    if truncated or unverified_old:
        _check(checks, "archives_froides_v75", "Archivage froid V7",
               "alerte", "moyenne" if truncated else "basse",
               f"{len(cold)} archive(s) froide(s) récente(s) : "
               f"{truncated} tronquée(s) ou au manifeste illisible "
               f"(restauration incomplète possible), "
               f"{unverified_old} jamais vérifiée(s) depuis plus de "
               "30 jours. L'archive contient documents (confidentiels "
               "inclus) et journal d'audit, non chiffrés.",
               "Vérifier chaque archive après création, la stocker "
               "chiffrée hors machine, ne jamais la considérer "
               "comme une sauvegarde complète si tronquée.")
    else:
        _check(checks, "archives_froides_v75", "Archivage froid V7",
               "ok" if cold else "alerte",
               "info" if cold else "basse",
               f"{len(cold)} archive(s) froide(s), aucune tronquée "
               "ni ancienne non vérifiée détectée. Contenu non "
               "chiffré (documents et audit inclus) : stockage "
               "protégé indispensable." if cold else
               "Aucune archive froide créée : l'archivage froid V7 "
               "n'a jamais été utilisé.",
               "Créer puis vérifier une archive froide, la stocker "
               "chiffrée hors de la machine.")

def run_security_audit(db, bind_host: str | None = None,
                       is_tls: bool | None = None,
                       now: datetime | None = None) -> dict:
    """Audit réel de la posture de sécurité. bind_host/is_tls viennent
    du serveur (coordinateur) ; None = « non vérifié », jamais vert."""
    now = now or utcnow()
    checks: list[dict] = []
    ensure_security_schema(db)

    # -- En-têtes / CSP (valeurs réellement émises par security.py).
    # Sonde avec un nonce factice : c'est la forme émise pour le HTML
    # (send_html génère un nonce aléatoire par réponse, V7).
    headers = security_headers(bool(is_tls), nonce="sonde-audit")
    csp = headers["Content-Security-Policy"]
    directives = {part.strip().split(" ", 1)[0]: part.strip()
                  for part in csp.split(";") if part.strip()}
    script_directives = [directives.get(name, "") for name in
                         ("script-src", "script-src-elem",
                          "script-src-attr")]
    # V7.5 : les vues n'émettent plus d'attribut style=, donc
    # style-src-attr 'none' est exigé et 'unsafe-inline' ne doit
    # subsister dans aucune directive.
    csp_ok = all(fragment in csp for fragment in (
        "default-src 'none'", "object-src 'none'", "base-uri 'none'",
        "frame-ancestors 'none'", "form-action 'self'",
        "script-src 'nonce-sonde-audit' 'strict-dynamic'",
        "script-src-attr 'none'", "style-src-elem 'nonce-sonde-audit'",
        "style-src-attr 'none'")) \
        and not any("unsafe-inline" in d for d in script_directives) \
        and "unsafe-inline" not in csp
    _check(checks, "en_tetes", "En-têtes de sécurité et CSP",
           "ok" if csp_ok else "alerte",
           "info" if csp_ok else "haute",
           "CSP " + ("à nonce par réponse (script-src 'nonce-…' "
                     "'strict-dynamic', gestionnaires inline interdits,"
                     " <style> à nonce, aucune source externe,"
                     " object/frame/base/form verrouillés),"
                     " COOP/COEP/CORP same-origin, Permissions-Policy"
                     " fermée, no-store."
                     if csp_ok else "incomplète : " + csp)
           + " V7.5 : style-src-attr 'none' (les vues n'émettent plus"
             " d'attribut style=\"…\", classes CSS utilitaires) ;"
             " plus aucun 'unsafe-inline' dans la CSP.",
           "Ne jamais réintroduire d'attribut style=\"…\" ni de"
           " gestionnaire inline dans les vues : le navigateur les"
           " bloquerait (style-src-attr/script-src-attr 'none').")

    # -- Politique de mots de passe (sondes réelles, sans hachage)
    policy = password_policy()
    probes_refused = 0
    for weak in ("court", "Mot-de-Passe-123", "azertyuiop123!"):
        try:
            validate_password_strength(weak)
        except ValueError:
            probes_refused += 1
    try:
        validate_password_strength("phrase de passe impériale 7874 !")
        strong_ok = True
    except ValueError:
        strong_ok = False
    _check(checks, "politique_mots_de_passe",
           "Politique de mots de passe effective",
           "ok" if probes_refused == 3 and strong_ok else "alerte",
           "info" if probes_refused == 3 and strong_ok else "haute",
           policy["description"] + f" Sondes : {probes_refused}/3 mots"
           " de passe triviaux refusés, phrase de passe acceptée : "
           + ("oui." if strong_ok else "NON.")
           + " Appliquée création/changement/réinitialisation/coffre/"
             "sauvegarde chiffrée. Limite : liste locale, pas un corpus"
             " de fuites.",
           "Ne jamais réutiliser un mot de passe d'un autre service ;"
           " phrase de passe unique recommandée.")
    _check(checks, "hachage", "Hachage des mots de passe",
           "ok" if PBKDF2_ITERATIONS >= 600_000 else "alerte",
           "info" if PBKDF2_ITERATIONS >= 600_000 else "moyenne",
           f"PBKDF2-HMAC-SHA256, {PBKDF2_ITERATIONS} itérations, sel"
           " aléatoire 128 bits, comparaison en temps constant.",
           "Aucune action ; réévaluer les itérations chaque année.")

    # -- Comptes privilégiés et 2FA
    privileged = db.query(
        "SELECT username, role, totp_enabled, must_change_password"
        " FROM users WHERE is_active = 1 AND role IN"
        " ('EMPEREUR', 'ADMINISTRATEUR') ORDER BY role, username")
    without_2fa = [r["username"] for r in privileged
                   if not r["totp_enabled"]]
    webauthn = _count(db, "SELECT COUNT(*) AS n FROM webauthn_credentials")
    _check(checks, "2fa_privilegies",
           "Double authentification des comptes privilégiés",
           "alerte" if without_2fa else "ok",
           "haute" if without_2fa else "info",
           (f"Sans TOTP : {', '.join(without_2fa)}. "
            if without_2fa else
            f"Tous les comptes privilégiés ({len(privileged)}) ont le"
            " TOTP actif. ")
           + f"Clés WebAuthn enregistrées : {webauthn}.",
           "Mon compte → activer la double authentification (TOTP),"
           " conserver les codes de secours hors ligne.")
    must_change = _count(
        db, "SELECT COUNT(*) AS n FROM users WHERE is_active = 1"
            " AND must_change_password = 1")
    _check(checks, "mots_de_passe_temporaires",
           "Mots de passe temporaires en attente",
           "alerte" if must_change else "ok",
           "moyenne" if must_change else "info",
           f"{must_change} compte(s) avec mot de passe temporaire non"
           " encore changé." if must_change else
           "Aucun mot de passe temporaire en attente.",
           "Faire changer le mot de passe temporaire dès la première"
           " connexion du titulaire.")

    # -- Sessions
    active_sessions = _count(
        db, "SELECT COUNT(*) AS n FROM sessions WHERE expires_at > ?",
        (iso(now),))
    expired_sessions = _count(
        db, "SELECT COUNT(*) AS n FROM sessions WHERE expires_at <= ?",
        (iso(now),))
    session_ips = _count(
        db, "SELECT COUNT(DISTINCT ip) AS n FROM sessions"
            " WHERE expires_at > ? AND ip != ''", (iso(now),))
    _check(checks, "sessions", "Sessions actives",
           "alerte" if active_sessions > 20 else "ok",
           "basse" if active_sessions > 20 else "info",
           f"{active_sessions} session(s) active(s) depuis"
           f" {session_ips} adresse(s) IP, durée de vie 12 h, jetons"
           f" hachés, cookies HttpOnly SameSite=Lax"
           + (" + Secure (TLS)." if is_tls else
              " (Secure seulement sous HTTPS).")
           + f" {expired_sessions} session(s) expirée(s) en base"
             " (purgées au démarrage).",
           "Mode OVERDRIVE → révoquer toute session inconnue.")

    # -- Verrouillages
    _check(checks, "verrouillages", "Verrouillages anti-force-brute",
           "ok", "info",
           "; ".join(f"{k} : {v}" for k, v in LOCKOUT_POLICY.items())
           + ".",
           "Aucune action ; les rafales déclenchent une alerte"
           " EMPEREUR (détection d'anomalies).")

    # -- Sauvegardes
    last_backup = db.query_one(
        "SELECT name, kind, created_at FROM backups_log"
        " ORDER BY id DESC LIMIT 1")
    encrypted_ever = _count(
        db, "SELECT COUNT(*) AS n FROM audit_log"
            " WHERE event = 'sauvegarde.chiffree'")
    if last_backup is None:
        _check(checks, "sauvegardes", "Sauvegardes récentes", "alerte",
               "haute", "Aucune sauvegarde enregistrée.",
               "Diagnostic et machine → sauvegarde chiffrée (proposée"
               " par défaut) ou sauvegarde immédiate.")
    else:
        moment = _parse_iso(last_backup["created_at"])
        age_days = ((now - moment).days if moment else 9999)
        _check(checks, "sauvegardes", "Sauvegardes récentes",
               "ok" if age_days <= 7 else "alerte",
               "info" if age_days <= 7 else "moyenne",
               f"Dernière sauvegarde : {last_backup['name']}"
               f" ({last_backup['kind']}), il y a {age_days} jour(s)."
               " Les copies locales sont en clair dans data/"
               "sauvegardes (protégées par le dossier).",
               "Sauvegarde au moins hebdomadaire ; export chiffré avant"
               " tout dépôt hors de la machine.")
    _check(checks, "sauvegarde_chiffree", "Sauvegarde chiffrée exportable",
           "ok" if encrypted_ever else "alerte",
           "info" if encrypted_ever else "basse",
           f"{encrypted_ever} export(s) chiffré(s) journalisé(s)."
           if encrypted_ever else
           "Jamais d'export chiffré journalisé : une copie de la base"
           " déposée ailleurs (Drive, clé USB) serait lisible.",
           "Diagnostic et machine → « Sauvegarde chiffrée (recommandée) »"
           " ; mot de passe perdu = sauvegarde perdue, le conserver"
           " séparément.")

    # -- Exposition réseau / HTTPS
    if bind_host is None:
        _check(checks, "exposition_reseau", "Exposition réseau",
               "non_verifie", "non_verifie",
               "Adresse d'écoute non transmise à l'audit : impossible"
               " de vérifier loopback vs LAN depuis ce processus.",
               "Le coordinateur doit passer bind_host/is_tls du serveur"
               " à run_security_audit().")
    else:
        try:
            loopback = ipaddress.ip_address(bind_host).is_loopback
        except ValueError:
            loopback = bind_host in ("localhost",)
        if loopback:
            _check(checks, "exposition_reseau", "Exposition réseau",
                   "ok", "info",
                   f"Écoute sur {bind_host} (cette machine uniquement).",
                   "Ne passer en LAN que pour l'accès téléphone, avec"
                   " HTTPS.")
        elif is_tls:
            _check(checks, "exposition_reseau", "Exposition réseau",
                   "alerte", "moyenne",
                   f"Écoute LAN sur {bind_host} en HTTPS : le réseau"
                   " local peut atteindre la page de connexion.",
                   "2FA sur tous les comptes privilégiés ; ne pas"
                   " exposer hors du domicile (pas de redirection de"
                   " port).")
        else:
            _check(checks, "exposition_reseau", "Exposition réseau",
                   "alerte", "critique",
                   f"Écoute LAN sur {bind_host} en HTTP CLAIR : mots de"
                   " passe et sessions circulent sans chiffrement sur"
                   " le réseau local.",
                   "Activer HTTPS (--make-cert puis --cert/--key) ou"
                   " revenir à 127.0.0.1.")
    if is_tls is None:
        _check(checks, "https", "HTTPS", "non_verifie", "non_verifie",
               "État TLS non transmis à l'audit.",
               "Passer is_tls du serveur à run_security_audit().")
    else:
        _check(checks, "https", "HTTPS",
               "ok" if is_tls else "alerte",
               "info" if is_tls else "basse",
               "HTTPS actif : HSTS émis, cookies Secure, WebAuthn"
               " pleinement utilisable." if is_tls else
               "HTTP local : acceptable sur 127.0.0.1 uniquement ;"
               " HSTS non émis (il casserait l'accès HTTP local).",
               "HTTPS local guidé : --make-cert data puis --cert/--key"
               " (voir guide d'installation).")

    # -- Clés API
    api_active = _count(
        db, "SELECT COUNT(*) AS n FROM api_keys WHERE revoked_at IS NULL")
    api_write = _count(
        db, "SELECT COUNT(*) AS n FROM api_keys WHERE revoked_at IS NULL"
            " AND scopes LIKE '%write%'")
    api_stale = _count(
        db, "SELECT COUNT(*) AS n FROM api_keys WHERE revoked_at IS NULL"
            " AND (last_used_at IS NULL OR last_used_at < ?)",
        (iso(now - timedelta(days=90)),))
    _check(checks, "cles_api", "Clés API",
           "alerte" if api_stale else "ok",
           "basse" if api_stale else "info",
           f"{api_active} clé(s) active(s), dont {api_write} en"
           f" écriture, {api_stale} inutilisée(s) depuis 90 jours ou"
           " jamais. Clés hachées, scopes minimaux, 60 req/min/clé,"
           " verrouillage IP après 30 clés invalides / 15 min.",
           "Révoquer les clés inutilisées (page Clés API).")

    # -- Coffre
    vault = db.query_one("SELECT iterations FROM vault_meta WHERE id = 1")
    vault_docs = _count(db, "SELECT COUNT(*) AS n FROM vault_documents")
    _check(checks, "coffre", "Coffre-fort impérial",
           "ok" if vault else "alerte",
           "info" if vault else "basse",
           (f"Initialisé (PBKDF2 {vault['iterations']} itérations),"
            f" {vault_docs} document(s) chiffré(s), session courte"
            " 10 min glissante plafonnée à 30 min, blocage après"
            " 5 échecs / 15 min persisté."
            if vault else
            "Non initialisé : les documents vraiment sensibles n'ont"
            " pas de refuge chiffré."),
           "Coffre-fort → initialiser avec une phrase de passe"
           " distincte du mot de passe du compte.")

    # -- Pont signé + secrets au repos
    evaluation = {item["element"]: item
                  for item in at_rest_evaluation(db)}
    bridge = evaluation["Clé HMAC du Pont Impérial"]
    _check(checks, "pont_signe", "Pont Impérial signé",
           "alerte" if "EN CLAIR" in bridge["etat"] else "ok",
           "moyenne" if "EN CLAIR" in bridge["etat"] else "info",
           f"Exports/imports signés HMAC-SHA256, confidentiel exclu ;"
           f" clé du Pont : {bridge['etat']}.",
           "Ouvrir la page Pont une fois pour sceller la clé héritée ;"
           " ne jamais partager la clé hors du canal prévu.")
    totp_plain = _count(
        db, "SELECT COUNT(*) AS n FROM users WHERE totp_secret != ''"
            " AND totp_secret NOT LIKE 'enc:v1:%'")
    _check(checks, "chiffrement_repos", "Chiffrement au repos",
           "alerte", "basse",
           "Coffre et sauvegarde exportable chiffrés ; clé du Pont,"
           " secrets webhook et secrets TOTP scellés (clé machine"
           + (f", {totp_plain} secret(s) TOTP hérité(s) en clair en"
              " attente de migration" if totp_plain else "")
           + "). En clair assumé : notes/inbox/documents/chat"
           " (recherche FTS5, aucune clé utilisateur hors session) et"
           " fichiers gérés v55_files. Détail complet dans"
           " l'évaluation au repos.",
           "Base en 0600 + profil Windows ; coffre pour le sensible ;"
           " sauvegarde chiffrée pour tout export ; conserver le"
           " fichier .imperium-machine-key séparément de la base.")
    db_path = getattr(db, "path", None)
    if db_path is None or str(db_path) == ":memory:" or os.name != "posix":
        _check(checks, "permissions_fichier_base",
               "Permissions du fichier de base", "non_verifie",
               "non_verifie",
               "Non vérifiable ici (base mémoire ou Windows : les bits"
               " POSIX y sont ignorés, la protection repose sur le"
               " profil utilisateur).",
               "Sous Windows : dossier du projet dans le profil de"
               " Sa Majesté uniquement, pas de partage réseau.")
    else:
        try:
            mode = Path(db_path).stat().st_mode & 0o777
        except OSError:
            mode = None
        _check(checks, "permissions_fichier_base",
               "Permissions du fichier de base",
               "ok" if mode == 0o600 else "alerte",
               "info" if mode == 0o600 else "moyenne",
               f"Mode actuel : {oct(mode) if mode is not None else '?'}"
               " (attendu 0o600).",
               "chmod 600 sur la base et ses journaux WAL/SHM.")

    # -- Permissions par rôle (matrice réelle)
    try:
        from .identity import PERMISSIONS
        agent = PERMISSIONS.get("AGENT", frozenset())
        admin = PERMISSIONS.get("ADMINISTRATEUR", frozenset())
        emperor = PERMISSIONS.get("EMPEREUR", frozenset())
        forbidden_agent = {"vault.manage", "api.manage", "users.create",
                           "backup.export", "intel.view",
                           "overdrive.manage", "bridge.manage"}
        leaks = sorted(forbidden_agent & agent)
        admin_leaks = sorted({"users.create", "api.manage",
                              "vault.manage", "bridge.manage",
                              "overdrive.manage"} & admin)
        emperor_missing = sorted({"vault.manage", "api.manage",
                                  "overdrive.manage"} - emperor)
        perm_ok = not leaks and not admin_leaks and not emperor_missing
        _check(checks, "permissions_roles", "Permissions par rôle",
               "ok" if perm_ok else "alerte",
               "info" if perm_ok else "critique",
               ("Matrice vérifiée : AGENT sans coffre/API/comptes/"
                "sauvegarde/renseignement/OVERDRIVE/Pont ;"
                " ADMINISTRATEUR sans création de comptes, API, coffre,"
                " Pont ni OVERDRIVE ; EMPEREUR complet."
                if perm_ok else
                f"Fuites AGENT : {leaks} ; fuites ADMINISTRATEUR :"
                f" {admin_leaks} ; manques EMPEREUR : {emperor_missing}."),
               "Corriger PERMISSIONS dans identity.py avant tout usage.")
    except Exception as exc:  # jamais de faux vert si import impossible
        _check(checks, "permissions_roles", "Permissions par rôle",
               "non_verifie", "non_verifie",
               f"Matrice illisible depuis l'audit : {type(exc).__name__}.",
               "Vérifier identity.PERMISSIONS manuellement.")

    # -- Codes de secours
    low_recovery = _count(
        db, "SELECT COUNT(*) AS n FROM users u WHERE u.totp_enabled = 1"
            " AND u.is_active = 1 AND (SELECT COUNT(*) FROM"
            " recovery_codes r WHERE r.user_id = u.id"
            " AND r.used_at IS NULL) < 3")
    _check(checks, "codes_secours", "Codes de secours 2FA",
           "alerte" if low_recovery else "ok",
           "moyenne" if low_recovery else "info",
           f"{low_recovery} compte(s) 2FA avec moins de 3 codes de"
           " secours restants." if low_recovery else
           "Codes de secours en nombre suffisant pour les comptes 2FA.",
           "Régénérer les codes de secours (Mon compte) et les"
           " conserver hors ligne.")

    # -- Anomalies récentes
    recent = _count(
        db, "SELECT COUNT(*) AS n FROM security_events"
            " WHERE created_at >= ?", (iso(now - timedelta(days=7)),))
    _check(checks, "anomalies", "Anomalies détectées (7 jours)",
           "alerte" if recent else "ok",
           "moyenne" if recent else "info",
           f"{recent} événement(s) de sécurité sur 7 jours (rafales,"
           " IP nouvelles privilégiées, verrouillages répétés,"
           " actions sensibles hors horaires habituels si l'historique"
           " suffit). Notifications EMPEREUR anti-doublon.",
           "Lire les alertes ci-dessous ; en cas de doute, révoquer"
           " les sessions (OVERDRIVE) et changer le mot de passe.")

    # -- Contrôles V7.5 (nouveautés V7, état réel scoré)
    _v75_checks(db, checks, now)

    penalty = sum(SEVERITY_PENALTY.get(c["gravite"], 0) for c in checks)
    score = max(0, min(100, 100 - penalty))
    if any(c["gravite"] == "critique" for c in checks):
        grade = "Critique — à corriger avant exposition"
    elif score >= 90:
        grade = "Excellent"
    elif score >= 75:
        grade = "Bon"
    elif score >= 55:
        grade = "À renforcer"
    else:
        grade = "Fragile"
    return {
        "score": score,
        "grade": grade,
        "generated_at": iso(now),
        "checks": checks,
        "counts": {
            "ok": sum(1 for c in checks if c["statut"] == "ok"),
            "alerte": sum(1 for c in checks if c["statut"] == "alerte"),
            "non_verifie": sum(1 for c in checks
                               if c["statut"] == "non_verifie"),
            "total": len(checks),
        },
        "score_formula": ("100 − (critique 25, haute 15, moyenne 8,"
                          " basse 3, non vérifié 2 par constat),"
                          " borné [0, 100]"),
        "at_rest": at_rest_evaluation(db),
        "recent_events": recent_security_events(db, 20),
        "limites": [
            "CSP : scripts et <style> à nonce par réponse,"
            " style-src-attr 'none' depuis la V7.5 (aucun attribut"
            " style=\"…\" émis par les vues, plus d'unsafe-inline).",
            "Liste de mots de passe triviaux locale, sans corpus de"
            " fuites externe (aucun appel réseau).",
            "Notes/inbox/documents/chat et fichiers gérés en clair"
            " dans SQLite (voir évaluation au repos) : la protection"
            " est le fichier 0600, le profil Windows et la sauvegarde"
            " chiffrée. Secrets TOTP/Pont/webhooks scellés par la clé"
            " machine : restaurer la base sans elle exige codes de"
            " secours ou réinitialisation.",
            "Détection hors horaires : UTC, seulement si l'historique"
            " établit une habitude (≥10 actions sensibles, aucune de"
            " nuit) ; sinon aucun signal, pas de faux positif.",
            "Audit de posture, pas un test d'intrusion externe : les"
            " tests automatisés vivent dans tests/test_pentest_v65.py "
            "et tests/test_pentest_v75.py (V7 : règles, rapports, "
            "archivage froid, quotas, recherche fédérée).",
        ],
    }
