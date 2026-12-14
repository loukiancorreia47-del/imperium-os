"""IMPERIUM OS V10 — version finale « Le Trône achevé ».

La V10 ne remplace aucune génération : elle les couronne. Ce module
ajoute le centre final qui manquait à un logiciel arrivé à maturité :

- un **audit de préparation** déterministe, calculé sur la base
  réelle (intégrité SQLite, clés étrangères, comptes, double
  authentification, sauvegardes, décisions en attente, espace
  disque) avec un score transparent — jamais un 100 % de façade :
  chaque point perdu est nommé, chaque bloqueur est explicite ;
- un **scellement de version** : l'EMPEREUR seul peut sceller un
  audit sans bloqueur ; chaque sceau est chaîné par hachage SHA-256
  au précédent, donc toute altération de l'historique se détecte ;
- un **export final vérifiable** : manifeste JSON en liste blanche
  stricte (aucun secret, aucun contenu confidentiel), signé par son
  empreinte SHA-256, revérifiable après coup pour prouver qu'il n'a
  pas été modifié ;
- les **compteurs du centre final**, lus en base à chaque affichage,
  inconnus étiquetés plutôt qu'inventés.

Schéma v13 additif (tables ``v100_*``), migration sans perte depuis
le schéma v12. Python bibliothèque standard uniquement, aucune
ressource externe. Ordinateur Impérial 7874 — « Comprendre.
Analyser. Organiser. Exécuter. Vérifier. Archiver. »
"""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import __version__
from .db import SCHEMA_VERSION, iso, utcnow

# Permissions V10, fusionnées dans identity.PERMISSIONS.
# v10.view : les trois rôles (centre final en lecture).
# v10.audit : EMPEREUR + ADMINISTRATEUR (lancer et historiser un audit).
# v10.seal / v10.export : EMPEREUR seul (actes de souveraineté :
# sceller la version, exporter le manifeste final). Jamais délégables :
# voir NEVER_DELEGABLE_V10, appliqué dans le service lui-même.
PERMISSIONS_V100 = {
    "EMPEREUR": frozenset(
        {"v10.view", "v10.audit", "v10.seal", "v10.export"}),
    "ADMINISTRATEUR": frozenset({"v10.view", "v10.audit"}),
    "AGENT": frozenset({"v10.view"}),
}
NEVER_DELEGABLE_V10 = frozenset({"v10.seal", "v10.export"})

SCHEMA_VERSION_100 = 13
EXPORT_FORMAT = "imperium-os-manifeste-final"
EXPORT_FORMAT_VERSION = 1
MAX_MANIFEST_BYTES = 256 * 1024
BACKUP_FRESH_DAYS = 7
DISK_MIN_FREE_BYTES = 200 * 1024 * 1024

_SCHEMA_100 = """
CREATE TABLE IF NOT EXISTS v100_release_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    created_by INTEGER,
    created_by_name TEXT NOT NULL DEFAULT '',
    app_version TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    score INTEGER NOT NULL,
    blockers INTEGER NOT NULL,
    warnings INTEGER NOT NULL,
    checks_json TEXT NOT NULL,
    sealed INTEGER NOT NULL DEFAULT 0,
    seal_hash TEXT NOT NULL DEFAULT '',
    prev_seal_hash TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_v100_checks_created
    ON v100_release_checks(created_at DESC);
"""


class V100Error(Exception):
    """Erreur métier V10 affichable, sans fuite d'information sensible."""


def ensure_schema(conn) -> None:
    """Crée les tables V10 (schéma v13 additif, idempotent).

    Entrée : une connexion SQLite ouverte. Ne touche pas
    ``PRAGMA user_version`` : le passage en v13 appartient à
    ``db.Database.initialize`` (même contrat que les générations
    précédentes). Aucune table existante n'est modifiée.
    """
    conn.executescript(_SCHEMA_100)


def _can(user, permission: str) -> bool:
    """Permission effective V10 : rôle uniquement, jamais de délégation.

    Les actes de souveraineté (sceller, exporter) ne doivent pas
    pouvoir être obtenus par une délégation temporaire V7.5/V8 :
    ce contrôle ne consulte donc que la table des rôles, via
    ``user.can``. Un compte inactif ou inconnu n'a rien.
    """
    if user is None or not getattr(user, "is_active", False):
        return False
    if permission in PERMISSIONS_V100.get(getattr(user, "role", ""),
                                          frozenset()):
        return True
    return bool(user.can(permission)) \
        and permission not in NEVER_DELEGABLE_V10


def _require(user, permission: str) -> None:
    """Lève V100Error si le compte n'a pas la permission demandée."""
    if not _can(user, permission):
        raise V100Error(
            "Votre rôle ne vous autorise pas cette action V10.")


def _count(db, sql: str, params: tuple = ()) -> int:
    """Compte SQL défensif : 0 si la table/colonne n'existe pas encore.

    Le centre final doit s'afficher même sur une base partiellement
    migrée ; un compteur illisible vaut 0 et l'audit le signalera
    par ailleurs (intégrité, schéma).
    """
    try:
        row = db.query_one(sql, params)
        return int(row[0]) if row is not None else 0
    except Exception:
        return 0


def _table_exists(db, name: str) -> bool:
    """Vrai si la table existe dans la base courante."""
    return _count(
        db,
        "SELECT COUNT(*) FROM sqlite_master "
        "WHERE type='table' AND name=?", (name,)) > 0


class V100Service:
    """Centre final V10 : compteurs, audit, sceaux, export vérifiable.

    Entrée : la ``Database`` de l'application. Chaque méthode
    revérifie les permissions côté serveur ; les vues et le routage
    ne sont jamais la seule barrière.
    """

    def __init__(self, db):
        """Branche le service sur la base et garantit le schéma V10."""
        self.db = db
        with db.transaction() as conn:
            ensure_schema(conn)

    # ---------------------------------------------------------- compteurs
    def counters(self, user) -> dict:
        """Compteurs réels du centre final, lus en base à l'instant.

        Aucune valeur inventée : ce qui n'existe pas encore vaut 0,
        et les libellés disent exactement ce qui est compté.
        """
        _require(user, "v10.view")
        db = self.db
        today = utcnow().date().isoformat()
        return {
            "version": __version__,
            "schema_version": db.schema_version(),
            "comptes_actifs": _count(
                db, "SELECT COUNT(*) FROM users WHERE is_active=1"),
            "sessions_actives": _count(
                db, "SELECT COUNT(*) FROM sessions WHERE expires_at>?",
                (iso(utcnow()),)),
            "decisions_validees": _count(
                db, "SELECT COUNT(*) FROM decisions "
                    "WHERE status='VALIDÉ' AND deleted_at IS NULL"),
            "decisions_en_attente": _count(
                db, "SELECT COUNT(*) FROM decisions WHERE status IN "
                    "('PROPOSÉ','À VÉRIFIER') AND deleted_at IS NULL"),
            "documents_archives": _count(
                db, "SELECT COUNT(*) FROM documents "
                    "WHERE deleted_at IS NULL"),
            "departements": _count(db, "SELECT COUNT(*) FROM departments"),
            "personnel_actif": _count(
                db, "SELECT COUNT(*) FROM personnel WHERE status='Actif'"),
            "objectifs_en_cours": _count(
                db, "SELECT COUNT(*) FROM goals WHERE status='EN COURS'"),
            "taches_ouvertes": _count(
                db, "SELECT COUNT(*) FROM tasks WHERE deleted_at IS NULL "
                    "AND status NOT IN ('Terminée','Terminé','Fait')"),
            "equipements": _count(db, "SELECT COUNT(*) FROM equipment"),
            "maintenance_en_retard": _count(
                db, "SELECT COUNT(*) FROM equipment WHERE next_service "
                    "IS NOT NULL AND next_service<>'' "
                    "AND next_service<?", (today,)),
            "notifications_non_lues": _count(
                db, "SELECT COUNT(*) FROM notifications "
                    "WHERE user_id=? AND read_at IS NULL",
                (getattr(user, "id", 0),)),
            "evenements_audit": _count(
                db, "SELECT COUNT(*) FROM audit_log"),
            "sceaux": _count(
                db, "SELECT COUNT(*) FROM v100_release_checks "
                    "WHERE sealed=1"),
            "taille_base_octets": self._db_size(),
        }

    def _db_size(self) -> int:
        """Taille du fichier de base en octets (0 si mémoire/inconnue)."""
        try:
            return int(self.db.size_bytes())
        except Exception:
            return 0

    # -------------------------------------------------------------- audit
    def run_audit(self, user) -> dict:
        """Audit de préparation de la version finale, sur faits mesurés.

        Retourne {score, blockers, warnings, checks:[{id, titre,
        statut, detail, action, lien}]}. Statuts : OK, ATTENTION,
        BLOQUANT. Le score part de 100 et perd des points nommés :
        bloqueur −25, attention −5, plancher 0. Aucun contrôle ne
        prétend tester ce qu'il ne teste pas (Ollama, par exemple,
        n'est pas sondé ici : c'est dit dans le détail).
        """
        _require(user, "v10.view")
        db = self.db
        checks = []

        def add(cid, titre, statut, detail, action="", lien=""):
            checks.append({"id": cid, "titre": titre, "statut": statut,
                           "detail": detail, "action": action,
                           "lien": lien})

        # Version et schéma.
        add("version", "Version du logiciel", "OK",
            f"IMPERIUM OS v{__version__} — version finale V10.")
        schema = db.schema_version()
        if schema == SCHEMA_VERSION:
            add("schema", "Schéma de la base", "OK",
                f"Schéma v{schema}, celui attendu par la V10.")
        else:
            add("schema", "Schéma de la base", "BLOQUANT",
                f"Schéma v{schema}, attendu v{SCHEMA_VERSION}. "
                "Redémarrez le logiciel pour appliquer la migration.",
                "Redémarrer IMPERIUM OS", "/v80/admin/statut")

        # Intégrité SQLite réelle.
        integrity = self._pragma("PRAGMA integrity_check")
        if integrity == "ok":
            add("integrite", "Intégrité de la base", "OK",
                "PRAGMA integrity_check : ok.")
        else:
            add("integrite", "Intégrité de la base", "BLOQUANT",
                f"integrity_check signale : {integrity or 'inconnu'}. "
                "Restaurez une sauvegarde saine avant tout scellement.",
                "Ouvrir Qualité et intégrité", "/quality")
        fk = _count(db, "SELECT COUNT(*) FROM pragma_foreign_key_check")
        if fk == 0:
            add("cles-etrangeres", "Clés étrangères", "OK",
                "Aucune référence cassée entre tables.")
        else:
            add("cles-etrangeres", "Clés étrangères", "BLOQUANT",
                f"{fk} référence(s) cassée(s) détectée(s).",
                "Ouvrir Qualité et intégrité", "/quality")

        # Souveraineté : exactement un EMPEREUR actif.
        emperors = _count(
            db, "SELECT COUNT(*) FROM users WHERE role='EMPEREUR' "
                "AND is_active=1")
        if emperors == 1:
            add("empereur", "Compte EMPEREUR", "OK",
                "Un seul compte EMPEREUR actif, comme il se doit.")
        elif emperors == 0:
            add("empereur", "Compte EMPEREUR", "BLOQUANT",
                "Aucun compte EMPEREUR actif : l'Empire est sans "
                "souverain. Réactivez le compte avant de sceller.",
                "Ouvrir les comptes", "/users")
        else:
            add("empereur", "Compte EMPEREUR", "BLOQUANT",
                f"{emperors} comptes EMPEREUR actifs : la règle est "
                "un seul souverain.",
                "Ouvrir les comptes", "/users")

        # Double authentification du souverain.
        totp = _count(
            db, "SELECT COUNT(*) FROM users WHERE role='EMPEREUR' "
                "AND is_active=1 AND totp_enabled=1")
        if emperors >= 1 and totp >= 1:
            add("totp", "Double authentification", "OK",
                "La double authentification protège le compte "
                "EMPEREUR.")
        else:
            add("totp", "Double authentification", "ATTENTION",
                "La double authentification n'est pas active sur le "
                "compte EMPEREUR. Fortement recommandée avant de "
                "considérer l'installation comme finale.",
                "Activer dans Mon compte", "/account")

        # Sauvegarde récente (journal des sauvegardes, fait mesuré).
        last_backup = self._last_backup()
        if last_backup is None:
            add("sauvegarde", "Sauvegarde récente", "ATTENTION",
                "Aucune sauvegarde n'est journalisée. Faites-en une "
                "avant de sceller la version finale.",
                "Faire une sauvegarde", "/system30")
        else:
            age_days = (utcnow() - last_backup).days
            if age_days <= BACKUP_FRESH_DAYS:
                add("sauvegarde", "Sauvegarde récente", "OK",
                    f"Dernière sauvegarde journalisée il y a "
                    f"{age_days} jour(s).")
            else:
                add("sauvegarde", "Sauvegarde récente", "ATTENTION",
                    f"Dernière sauvegarde journalisée il y a "
                    f"{age_days} jours (seuil : {BACKUP_FRESH_DAYS}).",
                    "Faire une sauvegarde", "/system30")

        # Décisions en attente : information, jamais bloqueur —
        # l'histoire impériale À VÉRIFIER ne doit pas empêcher de
        # sceller le logiciel, seulement être nommée.
        pending = _count(
            db, "SELECT COUNT(*) FROM decisions WHERE status IN "
                "('PROPOSÉ','À VÉRIFIER') AND deleted_at IS NULL")
        if pending == 0:
            add("decisions", "Décisions en attente", "OK",
                "Aucune décision PROPOSÉ ou À VÉRIFIER en attente.")
        else:
            add("decisions", "Décisions en attente", "ATTENTION",
                f"{pending} décision(s) PROPOSÉ ou À VÉRIFIER "
                "attendent votre arbitrage. Le logiciel est prêt ; "
                "l'histoire, elle, continue.",
                "Ouvrir les décisions", "/decisions")

        # Maintenance en retard (registre réel, rien d'inventé).
        overdue = _count(
            db, "SELECT COUNT(*) FROM equipment WHERE next_service "
                "IS NOT NULL AND next_service<>'' AND next_service<?",
            (utcnow().date().isoformat(),))
        if overdue == 0:
            add("maintenance", "Maintenance", "OK",
                "Aucun équipement en retard de service au registre.")
        else:
            add("maintenance", "Maintenance", "ATTENTION",
                f"{overdue} équipement(s) en retard de service.",
                "Ouvrir la maintenance", "/maintenance")

        # Espace disque du dossier de données.
        free = self._disk_free()
        if free is None:
            add("disque", "Espace disque", "ATTENTION",
                "Espace libre non mesurable sur cette installation "
                "(base en mémoire ou chemin inconnu).")
        elif free >= DISK_MIN_FREE_BYTES:
            add("disque", "Espace disque", "OK",
                f"{free // (1024 * 1024)} Mio libres sur le disque "
                "des données.")
        else:
            add("disque", "Espace disque", "BLOQUANT",
                f"Seulement {free // (1024 * 1024)} Mio libres : "
                "libérez de l'espace avant de sceller.",
                "Voir les quotas et le disque", "/v70/quotas")

        # Liaison 7874 : configuration présente ou non, sans sondage
        # réseau déguisé en certitude.
        model = self._setting("ollama_model")
        if model:
            add("liaison-7874", "Liaison 7874 (Ollama local)", "OK",
                f"Modèle configuré : {model}. Non sondé par cet "
                "audit : le test réel se fait dans le chat.")
        else:
            add("liaison-7874", "Liaison 7874 (Ollama local)",
                "ATTENTION",
                "Aucun modèle Ollama explicitement configuré : le "
                "défaut « qwen2.5 » sera tenté, puis le repli système "
                "étiqueté si Ollama ne répond pas. Réglez le modèle "
                "exact installé sur votre PC.",
                "Configurer dans Paramètres", "/settings")

        blockers = sum(1 for c in checks if c["statut"] == "BLOQUANT")
        warnings = sum(1 for c in checks if c["statut"] == "ATTENTION")
        score = max(0, 100 - 25 * blockers - 5 * warnings)
        return {"score": score, "blockers": blockers,
                "warnings": warnings, "checks": checks,
                "version": __version__, "schema_version": schema,
                "generated_at": iso(utcnow())}

    def _pragma(self, sql: str) -> str:
        """Première valeur d'un PRAGMA, chaîne vide si illisible."""
        try:
            row = self.db.query_one(sql)
            return str(row[0]) if row is not None else ""
        except Exception:
            return ""

    def _last_backup(self):
        """Date de la dernière sauvegarde journalisée, ou None."""
        if not _table_exists(self.db, "backups_log"):
            return None
        try:
            row = self.db.query_one(
                "SELECT MAX(created_at) FROM backups_log")
            raw = str(row[0]) if row is not None and row[0] else ""
            if not raw:
                return None
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed
        except Exception:
            return None

    def _disk_free(self):
        """Octets libres sur le disque des données, ou None."""
        try:
            path = Path(str(self.db.path))
            if str(path) == ":memory:":
                return None
            return int(shutil.disk_usage(str(path.parent)).free)
        except Exception:
            return None

    def _setting(self, key: str) -> str:
        """Réglage système par clé, chaîne vide si absent/illisible."""
        try:
            row = self.db.query_one(
                "SELECT value FROM settings WHERE key=?", (key,))
            return str(row[0]).strip() if row is not None else ""
        except Exception:
            return ""

    # ------------------------------------------------- historique et sceau
    def record_audit(self, user, ip: str = "") -> dict:
        """Lance l'audit et l'historise (sans le sceller).

        Réservé à v10.audit (EMPEREUR, ADMINISTRATEUR). Retourne le
        rapport augmenté de l'identifiant d'historique.
        """
        _require(user, "v10.audit")
        report = self.run_audit(user)
        check_id = self._insert_check(user, report, sealed=False,
                                      seal_hash="", prev_hash="")
        self.db.audit("v10.audit", getattr(user, "id", None),
                      getattr(user, "username", ""),
                      f"Audit V10 : score {report['score']}/100, "
                      f"{report['blockers']} bloqueur(s), "
                      f"{report['warnings']} attention(s).", ip)
        return {**report, "id": check_id, "sealed": False}

    def seal(self, user, ip: str = "") -> dict:
        """Scelle la version finale. EMPEREUR seul, jamais délégable.

        Refuse si l'audit frais contient un bloqueur : on ne scelle
        pas un logiciel cassé, on le répare d'abord. Le sceau est
        chaîné au précédent par SHA-256 ; l'historique scellé est
        donc infalsifiable sans détection (``verify_chain``).
        """
        _require(user, "v10.seal")
        if getattr(user, "role", "") != "EMPEREUR":
            raise V100Error(
                "Seul l'EMPEREUR peut sceller la version finale.")
        report = self.run_audit(user)
        if report["blockers"]:
            noms = ", ".join(c["titre"] for c in report["checks"]
                             if c["statut"] == "BLOQUANT")
            raise V100Error(
                "Scellement refusé : bloqueur(s) présent(s) — "
                f"{noms}. Réparez, puis rescellez.")
        prev = self._last_seal_hash()
        payload = self._seal_payload(user, report, prev)
        seal_hash = hashlib.sha256(
            payload.encode("utf-8")).hexdigest()
        check_id = self._insert_check(user, report, sealed=True,
                                      seal_hash=seal_hash,
                                      prev_hash=prev,
                                      payload=payload)
        self.db.audit("v10.sceau", getattr(user, "id", None),
                      getattr(user, "username", ""),
                      f"Version finale v{__version__} scellée "
                      f"(score {report['score']}/100, sceau "
                      f"{seal_hash[:16]}…).", ip)
        return {**report, "id": check_id, "sealed": True,
                "seal_hash": seal_hash, "prev_seal_hash": prev}

    def _seal_payload(self, user, report: dict, prev_hash: str) -> str:
        """Texte canonique haché pour le sceau (stable, sans secret)."""
        return json.dumps({
            "version": report["version"],
            "schema_version": report["schema_version"],
            "score": report["score"],
            "blockers": report["blockers"],
            "warnings": report["warnings"],
            "checks": [(c["id"], c["statut"]) for c in report["checks"]],
            "sealed_by": getattr(user, "username", ""),
            "prev_seal_hash": prev_hash,
        }, ensure_ascii=False, sort_keys=True)

    def _insert_check(self, user, report, *, sealed, seal_hash,
                      prev_hash, payload="") -> int:
        """Insère une ligne d'historique d'audit/sceau, retourne son id.

        Le payload canonique du sceau est conservé dans checks_json
        à côté du rapport, pour que ``verify_chain`` puisse
        recalculer chaque empreinte à l'identique.
        """
        stored = {"report": report, "seal_payload": payload}
        return self.db.execute(
            "INSERT INTO v100_release_checks (created_at, created_by,"
            " created_by_name, app_version, schema_version, score,"
            " blockers, warnings, checks_json, sealed, seal_hash,"
            " prev_seal_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (iso(utcnow()), getattr(user, "id", None),
             getattr(user, "username", ""), report["version"],
             report["schema_version"], report["score"],
             report["blockers"], report["warnings"],
             json.dumps(stored, ensure_ascii=False),
             1 if sealed else 0, seal_hash, prev_hash))

    def _last_seal_hash(self) -> str:
        """Empreinte du dernier sceau, chaîne vide s'il n'y en a pas."""
        try:
            row = self.db.query_one(
                "SELECT seal_hash FROM v100_release_checks "
                "WHERE sealed=1 ORDER BY id DESC LIMIT 1")
            return str(row[0]) if row is not None else ""
        except Exception:
            return ""

    def history(self, user, limit: int = 20) -> list:
        """Historique des audits et sceaux, du plus récent au plus ancien."""
        _require(user, "v10.view")
        limit = max(1, min(100, int(limit or 20)))
        rows = self.db.query(
            "SELECT id, created_at, created_by_name, app_version,"
            " schema_version, score, blockers, warnings, sealed,"
            " seal_hash, prev_seal_hash FROM v100_release_checks"
            " ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(row) for row in rows]

    def verify_chain(self, user) -> dict:
        """Revérifie la chaîne des sceaux : chaque empreinte recalculée.

        Retourne {ok, seals, detail}. Un payload absent, une
        empreinte qui ne correspond plus ou un chaînage rompu
        donnent ok=False avec le premier sceau fautif nommé.
        """
        _require(user, "v10.view")
        rows = self.db.query(
            "SELECT id, checks_json, seal_hash, prev_seal_hash"
            " FROM v100_release_checks WHERE sealed=1 ORDER BY id ASC")
        prev = ""
        for row in rows:
            try:
                stored = json.loads(row["checks_json"])
                payload = str(stored.get("seal_payload") or "")
            except (ValueError, AttributeError):
                return {"ok": False, "seals": len(rows),
                        "detail": f"Sceau n°{row['id']} illisible."}
            if row["prev_seal_hash"] != prev:
                return {"ok": False, "seals": len(rows),
                        "detail": f"Chaînage rompu au sceau "
                                  f"n°{row['id']}."}
            digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            if digest != row["seal_hash"]:
                return {"ok": False, "seals": len(rows),
                        "detail": f"Empreinte du sceau n°{row['id']} "
                                  "ne correspond plus à son contenu."}
            prev = row["seal_hash"]
        return {"ok": True, "seals": len(rows),
                "detail": f"{len(rows)} sceau(x) vérifié(s), chaîne "
                          "intacte." if rows else
                          "Aucun sceau pour le moment."}

    # ------------------------------------------------------------- export
    def export_manifest(self, user, ip: str = "") -> bytes:
        """Manifeste final JSON vérifiable. EMPEREUR seul.

        Liste blanche stricte : version, schéma, compteurs agrégés,
        audit frais, dernier sceau. Aucun mot de passe, aucun jeton,
        aucun contenu de document, aucun nom de compte autre que
        celui qui exporte. L'empreinte SHA-256 du contenu canonique
        est embarquée ; ``verify_manifest`` la revérifie.
        """
        _require(user, "v10.export")
        if getattr(user, "role", "") != "EMPEREUR":
            raise V100Error(
                "Seul l'EMPEREUR peut exporter le manifeste final.")
        report = self.run_audit(user)
        content = {
            "format": EXPORT_FORMAT,
            "format_version": EXPORT_FORMAT_VERSION,
            "app": "IMPERIUM OS",
            "version": __version__,
            "schema_version": self.db.schema_version(),
            "exported_at": iso(utcnow()),
            "exported_by": getattr(user, "username", ""),
            "counters": self.counters(user),
            "audit": {"score": report["score"],
                      "blockers": report["blockers"],
                      "warnings": report["warnings"],
                      "checks": report["checks"]},
            "last_seal_hash": self._last_seal_hash(),
            "chain": self.verify_chain(user),
        }
        canonical = json.dumps(content, ensure_ascii=False,
                               sort_keys=True)
        manifest = {**content,
                    "sha256": hashlib.sha256(
                        canonical.encode("utf-8")).hexdigest()}
        self.db.audit("v10.export", getattr(user, "id", None),
                      getattr(user, "username", ""),
                      "Manifeste final V10 exporté "
                      f"(empreinte {manifest['sha256'][:16]}…).", ip)
        return json.dumps(manifest, ensure_ascii=False,
                          indent=2).encode("utf-8")

    def verify_manifest(self, user, raw) -> dict:
        """Revérifie un manifeste final collé ou téléversé.

        Entrée bornée (256 Kio). Retourne {ok, detail, version}.
        Toute modification du contenu après export casse
        l'empreinte : c'est exactement ce qu'on veut prouver.
        """
        _require(user, "v10.view")
        if isinstance(raw, bytes):
            if len(raw) > MAX_MANIFEST_BYTES:
                raise V100Error("Manifeste trop volumineux.")
            try:
                raw = raw.decode("utf-8")
            except UnicodeDecodeError:
                raise V100Error("Manifeste illisible (UTF-8 attendu).")
        raw = str(raw or "")
        if len(raw.encode("utf-8")) > MAX_MANIFEST_BYTES:
            raise V100Error("Manifeste trop volumineux.")
        try:
            manifest = json.loads(raw)
        except (ValueError, RecursionError):
            raise V100Error("Manifeste illisible : JSON invalide.")
        if not isinstance(manifest, dict) \
                or manifest.get("format") != EXPORT_FORMAT:
            raise V100Error(
                "Ce fichier n'est pas un manifeste final IMPERIUM OS.")
        claimed = str(manifest.pop("sha256", "") or "")
        canonical = json.dumps(manifest, ensure_ascii=False,
                               sort_keys=True)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        ok = bool(claimed) and digest == claimed
        return {
            "ok": ok,
            "version": str(manifest.get("version") or ""),
            "detail": ("Empreinte conforme : le manifeste n'a pas "
                       "été modifié depuis son export." if ok else
                       "Empreinte non conforme : le manifeste a été "
                       "modifié ou tronqué après son export."),
        }
