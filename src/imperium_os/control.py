"""Modules v2.5 « Salle de Contrôle Impériale ».

Chronologie des 150 règnes, cérémonie de nomination, documents officiels,
vote mondial, coffre-fort chiffré, notifications internes, clés API et
données temps réel de la salle de contrôle. Permissions vérifiées côté
serveur, chaque écriture auditée. Rien n'est inventé : les règnes inconnus
restent À VÉRIFIER, les noms des départements à retrouver.
"""
from __future__ import annotations

import secrets
import threading
import time
from datetime import date, datetime, timedelta, timezone

from .db import Database, iso, utcnow
from .identity import IdentityError, User
from .modules import STATUSES, EmpireService
from .security_audit import maybe_detect_anomalies
from .security import (hash_token, new_token, vault_decrypt, vault_encrypt,
                       vault_setup, vault_unlock_keys)

OFFICIAL_KINDS = {
    "decret": ("Décret impérial", "DEC"),
    "ordre": ("Ordre impérial", "ORD"),
    "nomination": ("Acte de nomination", "NOM"),
}
API_SCOPES = ("read", "write:decisions", "write:personnel")
VAULT_UNLOCK_MINUTES = 10
API_RATE_LIMIT = 60          # requêtes par minute et par clé
API_RATE_WINDOW = 60.0

# Contrat du Grand Chancelier : clauses issues du modèle archivé
# (~/workspace/empire/archives/03-institutions/, statut PROPOSÉ préparé le
# 2026-12-12). Le texte généré reprend ses fonctions et ses limites.
CHANCELLOR_CONTRACT = """CONTRAT DE FONCTION DU GRAND CHANCELIER DE L'EMPIRE

Devise de l'Empire : « Vie, peuple ensemble ».

Article 1 — Parties et nomination
Le présent contrat lie Sa Majesté Impériale, le 150e Empereur, autorité
suprême de l'Empire, et le Grand Chancelier nommé par l'acte ci-joint :
{nom}. Date de nomination : {date}. La nomination relève de la seule
décision de Sa Majesté ; nul ne peut prétendre à la fonction sans acte de
nomination impérial.

Article 2 — Nature de la fonction
Le Grand Chancelier est le principal responsable de la coordination
gouvernementale et administrative de l'Empire, immédiatement sous
l'autorité de Sa Majesté. Il ne se confond ni avec l'Empereur, dont il ne
partage ni la souveraineté ni les trois pouvoirs, ni avec l'Ordinateur
Impérial 7874. Sa Majesté est l'autorité suprême : elle détient les
pouvoirs exécutif, législatif et judiciaire, n'est soumise à rien ni à
personne, et nul ne peut la contredire.

Article 3 — Fonctions
Le Grand Chancelier coordonne le gouvernement impérial, assure la
continuité administrative, dirige directement les six départements
impériaux (dont les noms et attributions historiques restent à retrouver
dans les archives), supervise directeurs, vice-directeurs, préfets de
service, commandants d'unité et agents impériaux, suit l'exécution des
décisions impériales et en rend compte à Sa Majesté, organise les
départements et services, propose les créations de départements avec Sa
Majesté, veille au respect de la Constitution, des droits fondamentaux et
du vote mondial contraignant, et respecte l'autonomie locale des
gouvernements nationaux (gouverneurs supérieurs aux présidents).

Article 4 — Relations avec l'Ordinateur Impérial 7874
Le Grand Chancelier coopère avec 7874, qui coordonne les Unités impériales
et les six Gardiens. Il ne dispose pas du contrôle administrateur total de
7874 ; le protocole OVERDRIVE, code d'administration informatique, n'est
pas transmis par le présent contrat et ne confère aucune légitimité
politique. 7874 peut refuser un ordre du Grand Chancelier contraire aux
décisions de Sa Majesté.

Article 5 — Régence
En cas de capture ou d'absence de Sa Majesté pendant un an, le Grand
Chancelier assure la régence, sans accession au trône. Si Sa Majesté et sa
descendance disparaissent, l'élection d'un nouvel Empereur appartient
conjointement au Conseil impérial et au Conseil populaire.

Article 6 — Devoirs et interdictions
Loyauté absolue, exécution des ordres impériaux sans les tempérer, secret
de l'Empire, signalement de toute tentative d'influence. Interdits :
contredire Sa Majesté, prétendre au trône ou à OVERDRIVE, modifier la
Constitution sans décision impériale, divulguer les archives.

Article 7 — Durée et révocation
Fonction sans durée fixée. Sa Majesté peut révoquer le Grand Chancelier à
tout moment, sans préavis ni justification. À la fin de la fonction,
restitution des documents et accès ; le secret demeure.

Article 8 — Rémunération et moyens
Rémunération : {remuneration}. Moyens : archives nécessaires, personnel
des six départements, concours de 7874 dans les limites de l'article 4.

Fait en deux exemplaires. Sa Majesté Impériale, le 150e Empereur — le
Grand Chancelier nommé : {nom}. Acte {numero}."""


class ControlError(IdentityError):
    """Erreur métier affichable des modules v2.5."""


def _clean(value, limit):
    """Texte borné ; un type inattendu est converti, pas planté
    (même contrat que modules._clean)."""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return value.strip()[:limit]


class ControlService:
    """Salle de contrôle V2.5 : règnes, officiels, votes, coffre, clés API."""
    def __init__(self, db: Database, empire: EmpireService):
        self.db = db
        self.empire = empire
        self._vault_sessions: dict[str, dict] = {}
        self._vault_failures: dict[int, list[float]] = {}
        self._api_hits: dict[int, list[float]] = {}
        self._api_failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _require(actor: User, permission: str) -> None:
        if not actor.can(permission):
            raise ControlError("Votre rôle ne vous autorise pas cette action.")

    # -- notifications internes -------------------------------------------------
    def notify(self, title: str, body: str = "", kind: str = "info",
               link: str = "", user_ids=None, roles=None) -> int:
        """Crée une notification interne pour les comptes ou rôles visés."""
        if user_ids is None:
            rows = self.db.query(
                "SELECT id, role FROM users WHERE is_active = 1")
            user_ids = [r["id"] for r in rows
                        if roles is None or r["role"] in roles]
        now = iso(utcnow())
        for user_id in user_ids:
            self.db.execute(
                "INSERT INTO notifications(user_id, kind, title, body, link,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, kind, _clean(title, 200), _clean(body, 1000),
                 _clean(link, 300), now))
        return len(user_ids)

    def notifications(self, actor: User, limit: int = 50):
        """Notifications du compte, récentes d'abord (nombre borné)."""
        self._require(actor, "notifications.view")
        try:
            # Borné : en SQLite, LIMIT -1 signifie « tout » — jamais
            # ce qu'un appelant veut dire par une limite négative.
            limit = max(1, min(500, int(limit)))
        except (TypeError, ValueError):
            limit = 50
        return self.db.query(
            "SELECT * FROM notifications WHERE user_id = ?"
            " ORDER BY id DESC LIMIT ?", (actor.id, limit))

    def unread_count(self, actor: User) -> int:
        """Nombre de notifications non lues du compte."""
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM notifications"
            " WHERE user_id = ? AND read_at IS NULL", (actor.id,))
        return int(row["n"]) if row else 0

    def mark_notification_read(self, actor: User, notification_id: int) -> None:
        """Marque une notification du compte comme lue."""
        self._require(actor, "notifications.view")
        self.db.execute(
            "UPDATE notifications SET read_at = ? WHERE id = ? AND user_id = ?",
            (iso(utcnow()), notification_id, actor.id))

    def mark_all_notifications_read(self, actor: User) -> int:
        """Marque tout comme lu et retourne combien ne l'étaient pas."""
        self._require(actor, "notifications.view")
        before = self.unread_count(actor)
        self.db.execute(
            "UPDATE notifications SET read_at = ?"
            " WHERE user_id = ? AND read_at IS NULL",
            (iso(utcnow()), actor.id))
        return before

    # -- salle de contrôle / briefing -------------------------------------------
    def control_state(self, actor: User) -> dict:
        """État temps réel de l'Empire (endpoint JSON authentifié)."""
        self._require(actor, "control.view")
        stats = self.empire.stats(actor)
        identity_stats_row = self.db.query_one(
            "SELECT COUNT(*) AS users,"
            " (SELECT COUNT(*) FROM sessions WHERE expires_at > ?) AS sessions,"
            " (SELECT COUNT(*) FROM audit_log) AS events FROM users",
            (iso(utcnow()),))
        alerts = []
        if not stats["grand_chancelier"]:
            alerts.append({"niveau": "warn",
                           "texte": "Poste de Grand Chancelier vacant — "
                                    "aucune nomination à ce jour.",
                           "lien": "/nominations"})
        if stats["decisions_a_verifier"]:
            alerts.append({"niveau": "warn",
                           "texte": f"{stats['decisions_a_verifier']} "
                                    "décision(s) À VÉRIFIER au registre.",
                           "lien": "/decisions?status=À VÉRIFIER"})
        if stats["departements_a_retrouver"]:
            alerts.append({"niveau": "info",
                           "texte": f"{stats['departements_a_retrouver']} "
                                    "nom(s) de département à retrouver.",
                           "lien": "/departments"})
        open_polls = self.db.query_one(
            "SELECT COUNT(*) AS n FROM polls WHERE status = 'ouvert'")
        if open_polls and open_polls["n"]:
            alerts.append({"niveau": "info",
                           "texte": f"{open_polls['n']} vote(s) mondial(aux) "
                                    "en cours.",
                           "lien": "/polls"})
        # Audit détaillé : réservé à audit.view (V5, M3).
        events = (self.db.query(
            "SELECT created_at, actor_username, event, details FROM audit_log"
            " ORDER BY id DESC LIMIT 15") if actor.can("audit.view") else [])
        sessions = []
        if actor.can("overdrive.view"):
            sessions = [dict(r) for r in self.db.query(
                "SELECT u.username, u.role, s.ip, s.created_at, s.expires_at"
                " FROM sessions s JOIN users u ON u.id = s.user_id"
                " WHERE s.expires_at > ? ORDER BY s.created_at DESC",
                (iso(utcnow()),))]
        return {
            "heure_utc": iso(utcnow()),
            "compteurs": {
                **stats,
                "utilisateurs": int(identity_stats_row["users"] or 0),
                "sessions_actives": int(identity_stats_row["sessions"] or 0),
                "evenements_audit": int(identity_stats_row["events"] or 0),
                "notifications_non_lues": self.unread_count(actor),
                "votes_ouverts": int(open_polls["n"] or 0) if open_polls else 0,
            },
            "alertes": alerts,
            "evenements": [dict(e) for e in events],
            "sessions": sessions,
        }

    def briefing(self, actor: User) -> dict:
        """Briefing 7874 : depuis la dernière connexion de ce compte."""
        self._require(actor, "control.view")
        since = actor.previous_login_at or actor.created_at
        events = (self.db.query(
            "SELECT created_at, actor_username, event, details FROM audit_log"
            " WHERE created_at > ? ORDER BY id DESC LIMIT 20", (since,))
            if actor.can("audit.view") else [])
        pending = self.db.query(
            "SELECT id, title, status, decision_date FROM decisions"
            " WHERE status IN ('À VÉRIFIER', 'PROPOSÉ')"
            " ORDER BY decision_date DESC LIMIT 10")
        state = self.control_state(actor)
        return {"depuis": since, "evenements": [dict(e) for e in events],
                "decisions_en_attente": [dict(d) for d in pending],
                "alertes": state["alertes"],
                "compteurs": state["compteurs"]}

    # -- chronologie des 150 règnes ----------------------------------------------
    def list_reigns(self, actor: User):
        """Les 150 règnes dans l'ordre (inconnus À VÉRIFIER, rien d'inventé).
        Les 150 règnes dans l'ordre (inconnus À VÉRIFIER, rien d'inventé)."""
        self._require(actor, "chronology.view")
        return self.db.query("SELECT * FROM reigns ORDER BY number")

    def get_reign(self, actor: User, number: int):
        """Un règne par son numéro, ou None s'il n'existe pas."""
        self._require(actor, "chronology.view")
        return self.db.query_one(
            "SELECT * FROM reigns WHERE number = ?", (number,))

    def update_reign(self, actor: User, number: int, name: str, facts: str,
                     status: str, ip: str = ""):
        """Correction/validation d'un règne, EMPEREUR uniquement."""
        self._require(actor, "chronology.manage")
        if self.get_reign(actor, number) is None:
            raise ControlError("Règne introuvable (1 à 150).")
        name = _clean(name, 160)
        if not name:
            raise ControlError("Le nom du règne est requis.")
        if status not in STATUSES:
            raise ControlError("Statut inconnu.")
        self.db.execute(
            "UPDATE reigns SET name = ?, facts = ?, status = ?,"
            " updated_at = ?, updated_by = ? WHERE number = ?",
            (name, _clean(facts, 8000), status, iso(utcnow()),
             actor.username, number))
        self.db.audit("chronologie.regne_modifie", actor.id, actor.username,
                      f"Règne {number} mis à jour : {name} ({status}).", ip)
        return self.get_reign(actor, number)

    # -- documents officiels et nominations ---------------------------------------
    def _next_number(self, kind: str, year: int) -> tuple[int, str]:
        row = self.db.query_one(
            "SELECT COALESCE(MAX(seq), 0) AS n FROM official_documents"
            " WHERE kind = ? AND year = ?", (kind, year))
        seq = int(row["n"] or 0) + 1
        return seq, f"{OFFICIAL_KINDS[kind][1]}-{year}-{seq:03d}"

    def list_official(self, actor: User):
        """Documents officiels, récents d'abord."""
        self._require(actor, "official.view")
        return self.db.query(
            "SELECT * FROM official_documents ORDER BY id DESC")

    def get_official(self, actor: User, doc_id: int):
        """Un document officiel par identifiant, ou None."""
        self._require(actor, "official.view")
        return self.db.query_one(
            "SELECT * FROM official_documents WHERE id = ?", (doc_id,))

    def create_official(self, actor: User, kind: str, title: str,
                        recipient: str, body: str, ip: str = "",
                        personnel_id=None, archive: bool = True):
        """Décret/ordre/nomination numéroté, archivé automatiquement."""
        self._require(actor, "official.manage")
        if kind not in OFFICIAL_KINDS:
            raise ControlError("Type de document officiel inconnu.")
        title = _clean(title, 200)
        if not title:
            raise ControlError("Le titre est requis.")
        year = date.today().year
        seq, number = self._next_number(kind, year)
        body = _clean(body, 60000)
        archive_id = None
        if archive:
            category = ("03 — Institutions" if kind == "nomination"
                        else "07 — Décisions impériales")
            doc = self.empire.create_document(
                actor, f"{number} — {title}", category, "VALIDÉ",
                body, ip=ip)
            archive_id = doc["id"]
        doc_id = self.db.execute(
            "INSERT INTO official_documents(kind, number, year, seq, title,"
            " recipient, body, personnel_id, archive_document_id, created_at,"
            " created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, number, year, seq, title, _clean(recipient, 200), body,
             personnel_id, archive_id, iso(utcnow()), actor.username))
        self.db.audit("document_officiel.cree", actor.id, actor.username,
                      f"{OFFICIAL_KINDS[kind][0]} {number} : {title}.", ip)
        self.notify(f"{OFFICIAL_KINDS[kind][0]} {number}",
                    title, kind="officiel", link=f"/official/{doc_id}")
        return self.get_official(actor, doc_id)

    def nominate(self, actor: User, name: str, rank: str, function: str,
                 department_id, remuneration: str = "", ip: str = "") -> dict:
        """Cérémonie de nomination : acte + contrat + personnel + registre.

        Le Grand Chancelier reçoit le contrat de fonction issu du modèle
        archivé ; les autres postes, un acte de nomination officiel.
        """
        self._require(actor, "nominations.manage")
        name = _clean(name, 160)
        if not name:
            raise ControlError("Le nom du titulaire est requis.")
        today = date.today().isoformat()
        # La fiche personnel d'abord : elle refuse un second Grand Chancelier.
        person = self.empire.create_person(
            actor, name, function or rank, department_id, rank, "Actif",
            "Nommé par cérémonie de nomination IMPERIUM OS.", ip=ip)
        year = date.today().year
        _seq, number = self._next_number("nomination", year)
        if rank == "Grand Chancelier":
            body = CHANCELLOR_CONTRACT.format(
                nom=name, date=today, numero=number,
                remuneration=_clean(remuneration, 200)
                or "à fixer par Sa Majesté")
            title = f"Nomination du Grand Chancelier — {name}"
        else:
            body = (f"ACTE DE NOMINATION\n\nSa Majesté Impériale, le 150e "
                    f"Empereur, nomme {name} au rang de {rank}"
                    + (f" ({_clean(function, 160)})" if function else "")
                    + f", à compter du {today}.\n\nLe titulaire est placé "
                      f"sous l'autorité de Sa Majesté, dans la hiérarchie "
                      f"impériale établie. Révocation à tout moment par Sa "
                      f"Majesté.\n\nActe {number}. "
                      f"Devise : « Vie, peuple ensemble ».")
            title = f"Nomination — {name} ({rank})"
        official = self.create_official(
            actor, "nomination", title, name, body, ip=ip,
            personnel_id=person["id"])
        decision = self.empire.create_decision(
            actor, title, today,
            f"Acte {official['number']}. {name} nommé {rank} par Sa Majesté "
            f"Impériale le {today}. Contrat/acte archivé aux institutions.",
            "VALIDÉ", "Sa Majesté Impériale", ip=ip)
        self.db.audit("nomination.ceremonie", actor.id, actor.username,
                      f"{name} nommé {rank} (acte {official['number']}).", ip)
        self.notify(f"Nomination : {name}",
                    f"{name} est nommé {rank} (acte {official['number']}).",
                    kind="nomination", link=f"/official/{official['id']}")
        return {"person": person, "official": official, "decision": decision}

    # -- vote mondial ---------------------------------------------------------------
    def list_polls(self, actor: User):
        """Votes mondiaux, récents d'abord."""
        self._require(actor, "polls.view")
        return self.db.query("SELECT * FROM polls ORDER BY id DESC")

    def get_poll(self, actor: User, poll_id: int) -> dict | None:
        """Scrutin, options, totaux et mon vote ; None si introuvable."""
        self._require(actor, "polls.view")
        poll = self.db.query_one(
            "SELECT * FROM polls WHERE id = ?", (poll_id,))
        if poll is None:
            return None
        options = self.db.query(
            "SELECT o.*, (SELECT COUNT(*) FROM poll_votes v"
            " WHERE v.option_id = o.id) AS votes FROM poll_options o"
            " WHERE o.poll_id = ? ORDER BY o.position", (poll_id,))
        mine = self.db.query_one(
            "SELECT option_id FROM poll_votes WHERE poll_id = ? AND user_id = ?",
            (poll_id, actor.id))
        total = sum(int(o["votes"]) for o in options)
        return {"poll": poll, "options": options, "total": total,
                "my_option_id": mine["option_id"] if mine else None}

    def create_poll(self, actor: User, question: str, description: str,
                    options: list, allow_change: bool = False,
                    closes_at: str = "", ip: str = "") -> dict:
        """Ouvre un vote mondial (question, options, clôture optionnelle)."""
        self._require(actor, "polls.manage")
        question = _clean(question, 300)
        if not isinstance(options, (list, tuple)):
            # Une chaîne serait découpée en lettres : refus explicite.
            raise ControlError("Au moins deux options sont requises.")
        labels = [_clean(o, 160) for o in options if _clean(o, 160)]
        if not question:
            raise ControlError("La question du scrutin est requise.")
        if len(labels) < 2:
            raise ControlError("Au moins deux options sont requises.")
        closes = _clean(closes_at, 40) or None
        if closes:
            try:
                parsed = datetime.fromisoformat(
                    closes.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ControlError("Date de clôture invalide.") from exc
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            closes = iso(parsed.astimezone(timezone.utc))
        poll_id = self.db.execute(
            "INSERT INTO polls(question, description, allow_change, closes_at,"
            " created_at, created_by) VALUES (?, ?, ?, ?, ?, ?)",
            (question, _clean(description, 4000),
             1 if allow_change else 0, closes, iso(utcnow()), actor.username))
        for position, label in enumerate(labels, start=1):
            self.db.execute(
                "INSERT INTO poll_options(poll_id, label, position)"
                " VALUES (?, ?, ?)", (poll_id, label, position))
        self.db.audit("vote.cree", actor.id, actor.username,
                      f"Vote mondial créé : {question}", ip)
        self.notify("Vote mondial ouvert", question, kind="vote",
                    link=f"/polls/{poll_id}")
        return self.get_poll(actor, poll_id)

    def vote(self, actor: User, poll_id: int, option_id: int,
             ip: str = "") -> dict:
        """Vote ou change de vote si le scrutin l'autorise (choix non
        journalisé)."""
        self._require(actor, "polls.vote")
        data = self.get_poll(actor, poll_id)
        if data is None:
            raise ControlError("Scrutin introuvable.")
        poll = data["poll"]
        if poll["status"] != "ouvert":
            raise ControlError("Ce scrutin est clos.")
        if poll["closes_at"] and poll["closes_at"] < iso(utcnow()):
            raise ControlError("La date de clôture de ce scrutin est passée.")
        if option_id not in [o["id"] for o in data["options"]]:
            raise ControlError("Option de vote inconnue.")
        existing = data["my_option_id"]
        if existing is not None and not poll["allow_change"]:
            raise ControlError(
                "Vous avez déjà voté ; ce scrutin n'autorise pas le "
                "changement de vote.")
        now = iso(utcnow())
        if existing is None:
            self.db.execute(
                "INSERT INTO poll_votes(poll_id, user_id, option_id,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (poll_id, actor.id, option_id, now, now))
            action = "vote.exprime"
        else:
            self.db.execute(
                "UPDATE poll_votes SET option_id = ?, updated_at = ?"
                " WHERE poll_id = ? AND user_id = ?",
                (option_id, now, poll_id, actor.id))
            action = "vote.modifie"
        # L'audit ne révèle jamais le choix individuel.
        self.db.audit(action, actor.id, actor.username,
                      f"Vote {'exprimé' if existing is None else 'modifié'} "
                      f"au scrutin {poll_id} (choix non journalisé).", ip)
        return self.get_poll(actor, poll_id)

    def close_poll(self, actor: User, poll_id: int, ip: str = "") -> dict:
        """Clôt le scrutin et archive le résultat au registre des décisions."""
        self._require(actor, "polls.manage")
        data = self.get_poll(actor, poll_id)
        if data is None:
            raise ControlError("Scrutin introuvable.")
        if data["poll"]["status"] != "ouvert":
            raise ControlError("Ce scrutin est déjà clos.")
        lines = [f"Vote mondial : {data['poll']['question']}",
                 f"Total des voix : {data['total']}"]
        for option in data["options"]:
            pct = (round(100 * option["votes"] / data["total"])
                   if data["total"] else 0)
            lines.append(f"- {option['label']} : {option['votes']} voix ({pct} %)")
        decision = self.empire.create_decision(
            actor, f"Résultat du vote mondial — {data['poll']['question']}",
            date.today().isoformat(), "\n".join(lines), "VALIDÉ",
            "Vote mondial", ip=ip)
        self.db.execute(
            "UPDATE polls SET status = 'clos', closed_at = ?,"
            " result_decision_id = ? WHERE id = ?",
            (iso(utcnow()), decision["id"], poll_id))
        self.db.audit("vote.clos", actor.id, actor.username,
                      f"Vote mondial {poll_id} clos ; résultat archivé au "
                      "registre des décisions.", ip)
        self.notify("Vote mondial clos", data["poll"]["question"],
                    kind="vote", link=f"/polls/{poll_id}")
        return self.get_poll(actor, poll_id)

    # -- coffre-fort impérial ---------------------------------------------------------
    def vault_is_setup(self) -> bool:
        """Vrai si le coffre-fort a déjà été initialisé."""
        return self.db.query_one(
            "SELECT id FROM vault_meta WHERE id = 1") is not None

    def vault_setup(self, actor: User, password: str, ip: str = "") -> None:
        """Initialise le coffre-fort avec son mot de passe (une seule fois)."""
        self._require(actor, "vault.manage")
        if self.vault_is_setup():
            raise ControlError("Le coffre-fort est déjà initialisé.")
        try:
            meta = vault_setup(password)
        except ValueError as exc:
            raise ControlError(str(exc)) from exc
        self.db.execute(
            "INSERT INTO vault_meta(id, salt, verifier, iterations,"
            " created_at, created_by) VALUES (1, ?, ?, ?, ?, ?)",
            (meta["salt"], meta["verifier"], meta["iterations"],
             iso(utcnow()), actor.username))
        self.db.audit("coffre.initialise", actor.id, actor.username,
                      "Coffre-fort impérial initialisé.", ip)

    def vault_unlock(self, actor: User, password: str,
                     ip: str = "") -> str:
        """Déverrouille pour une session courte ; retourne le jeton de coffre.
        Déverrouille pour une session courte ; retourne le jeton de coffre."""
        self._require(actor, "vault.manage")
        meta = self.db.query_one("SELECT * FROM vault_meta WHERE id = 1")
        if meta is None:
            raise ControlError("Le coffre-fort n'est pas encore initialisé.")
        now_ts = time.time()
        with self._lock:
            failures = [t for t in self._vault_failures.get(actor.id, [])
                        if now_ts - t < 900]
            self._vault_failures[actor.id] = failures
        # V6.5 : compteur persisté via le journal d'audit (échecs
        # depuis le dernier déverrouillage réussi, 15 min) — un
        # redémarrage du serveur ne remet plus le compteur à zéro.
        persisted = self.db.query_one(
            "SELECT COUNT(*) AS n FROM audit_log"
            " WHERE event = 'coffre.echec' AND actor_id = ?"
            " AND created_at >= ? AND id > COALESCE((SELECT MAX(id)"
            " FROM audit_log WHERE event = 'coffre.deverrouille'"
            " AND actor_id = ?), 0)",
            (actor.id, iso(utcnow() - timedelta(minutes=15)), actor.id))
        if max(len(failures), int(persisted["n"]) if persisted else 0) >= 5:
            self.db.audit("coffre.bloque", actor.id, actor.username,
                          "Déverrouillage du coffre temporairement bloqué "
                          "(trop d'échecs).", ip)
            raise ControlError(
                "Trop d'échecs : coffre verrouillé 15 minutes.")
        keys = vault_unlock_keys(password, meta["salt"], meta["verifier"],
                                 meta["iterations"])
        if keys is None:
            with self._lock:
                self._vault_failures.setdefault(actor.id, []).append(now_ts)
            self.db.audit("coffre.echec", actor.id, actor.username,
                          "Échec de déverrouillage du coffre-fort.", ip)
            maybe_detect_anomalies(self.db)
            raise ControlError("Mot de passe du coffre incorrect.")
        with self._lock:
            self._vault_failures.pop(actor.id, None)
        token = new_token()
        with self._lock:
            self._vault_sessions[hash_token(token)] = {
                "user_id": actor.id, "keys": keys,
                "created": time.time(),
                "expires": time.time() + VAULT_UNLOCK_MINUTES * 60}
        self.db.audit("coffre.deverrouille", actor.id, actor.username,
                      "Coffre-fort déverrouillé (session courte).", ip)
        return token

    def _vault_keys(self, actor: User, token: str):
        self._require(actor, "vault.manage")
        with self._lock:
            session = self._vault_sessions.get(hash_token(token or ""))
            if session is None or session["expires"] < time.time() \
                    or session["user_id"] != actor.id:
                self._vault_sessions.pop(hash_token(token or ""), None)
                raise ControlError(
                    "Coffre verrouillé ou session expirée : déverrouillez-le.")
            # Glissant mais plafonné : 30 minutes absolues maximum.
            session["expires"] = min(
                time.time() + VAULT_UNLOCK_MINUTES * 60,
                session.get("created", time.time()) + 1800)
            return session["keys"]

    def vault_is_unlocked(self, actor: User, token: str) -> bool:
        """Vrai si la session de coffre du compte est encore valable."""
        try:
            self._vault_keys(actor, token)
            return True
        except ControlError:
            return False

    def seal_vault(self) -> None:
        """Mode siège : toutes les sessions de coffre sont purgées."""
        with self._lock:
            self._vault_sessions.clear()

    def vault_lock(self, actor: User, token: str, ip: str = "") -> None:
        """Verrouille le coffre : la session courte est détruite."""
        self._require(actor, "vault.manage")
        with self._lock:
            self._vault_sessions.pop(hash_token(token or ""), None)
        self.db.audit("coffre.verrouille", actor.id, actor.username,
                      "Coffre-fort verrouillé.", ip)

    def vault_list(self, actor: User, token: str):
        """Titres des documents du coffre (coffre déverrouillé requis)."""
        self._vault_keys(actor, token)
        return self.db.query(
            "SELECT id, title, created_at, updated_at FROM vault_documents"
            " ORDER BY updated_at DESC")

    def vault_add(self, actor: User, token: str, title: str, content: str,
                  ip: str = "") -> int:
        """Chiffre et range un document dans le coffre, retourne son
        identifiant."""
        keys = self._vault_keys(actor, token)
        title = _clean(title, 200)
        if not title:
            raise ControlError("Le titre est requis.")
        encrypted = vault_encrypt(keys, _clean(content, 200000))
        now = iso(utcnow())
        doc_id = self.db.execute(
            "INSERT INTO vault_documents(title, nonce, ciphertext, mac,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (title, encrypted["nonce"], encrypted["ciphertext"],
             encrypted["mac"], now, now))
        self.db.audit("coffre.document_ajoute", actor.id, actor.username,
                      "Document chiffré ajouté au coffre (contenu non "
                      "journalisé).", ip)
        return doc_id

    def vault_read(self, actor: User, token: str, doc_id: int,
                   ip: str = "") -> dict:
        """Déchiffre un document du coffre (intégrité vérifiée, lecture
        auditée)."""
        keys = self._vault_keys(actor, token)
        row = self.db.query_one(
            "SELECT * FROM vault_documents WHERE id = ?", (doc_id,))
        if row is None:
            raise ControlError("Document du coffre introuvable.")
        content = vault_decrypt(keys, row["nonce"], row["ciphertext"],
                                row["mac"])
        if content is None:
            self.db.audit("coffre.integrite", actor.id, actor.username,
                          "Intégrité d'un document du coffre rompue.", ip)
            raise ControlError(
                "Intégrité du document compromise : déchiffrement refusé.")
        self.db.audit("coffre.document_lu", actor.id, actor.username,
                      "Document du coffre consulté (contenu non journalisé).",
                      ip)
        return {"id": row["id"], "title": row["title"], "content": content,
                "created_at": row["created_at"],
                "updated_at": row["updated_at"]}

    def vault_delete(self, actor: User, token: str, doc_id: int,
                     ip: str = "") -> None:
        """Supprime un document du coffre (introuvable = erreur affichable)."""
        self._vault_keys(actor, token)
        if self.db.query_one(
                "SELECT id FROM vault_documents WHERE id = ?",
                (doc_id,)) is None:
            # Sans ce contrôle, l'audit affirmait une suppression
            # qui n'avait pas eu lieu.
            raise ControlError("Document du coffre introuvable.")
        self.db.execute("DELETE FROM vault_documents WHERE id = ?", (doc_id,))
        self.db.audit("coffre.document_supprime", actor.id, actor.username,
                      "Document du coffre supprimé.", ip)

    # -- clés API ------------------------------------------------------------------------
    def list_api_keys(self, actor: User):
        """Clés API émises, sans jamais réafficher leur secret."""
        self._require(actor, "api.manage")
        return self.db.query(
            "SELECT id, name, prefix, scopes, created_by, created_at,"
            " last_used_at, revoked_at FROM api_keys ORDER BY id DESC")

    def create_api_key(self, actor: User, name: str, scopes: list,
                       ip: str = "") -> dict:
        """Émet une clé API ; le secret n'est retourné qu'à cet instant."""
        self._require(actor, "api.manage")
        name = _clean(name, 120)
        if not name:
            raise ControlError("Le nom de la clé est requis.")
        chosen = [s for s in scopes if s in API_SCOPES]
        if not chosen:
            raise ControlError("Choisissez au moins un périmètre (scope).")
        raw = "imp_" + secrets.token_urlsafe(32)
        key_id = self.db.execute(
            "INSERT INTO api_keys(name, key_hash, prefix, scopes, created_by,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (name, hash_token(raw), raw[:12], ",".join(chosen),
             actor.username, iso(utcnow())))
        self.db.audit("api.cle_creee", actor.id, actor.username,
                      f"Clé API « {name} » créée (scopes : "
                      f"{', '.join(chosen)}).", ip)
        self.notify("Clé API créée", name, kind="securite", link="/api-keys",
                    roles=("EMPEREUR",))
        return {"id": key_id, "name": name, "key": raw, "scopes": chosen}

    def revoke_api_key(self, actor: User, key_id: int, ip: str = "") -> None:
        """Révoque une clé API (introuvable = erreur affichable)."""
        self._require(actor, "api.manage")
        row = self.db.query_one(
            "SELECT name FROM api_keys WHERE id = ?", (key_id,))
        if row is None:
            raise ControlError("Clé API introuvable.")
        self.db.execute(
            "UPDATE api_keys SET revoked_at = ? WHERE id = ?",
            (iso(utcnow()), key_id))
        self.db.audit("api.cle_revoquee", actor.id, actor.username,
                      f"Clé API « {row['name']} » révoquée.", ip)

    def authenticate_api_key(self, raw_key: str, required_scope: str,
                             ip: str = "") -> dict:
        """Authentifie une clé API ; lève ControlError si refus/rate-limit."""
        if not raw_key:
            raise ControlError("Clé API manquante.")
        # V6.5 : 30 clés invalides / 15 min par IP = verrouillage
        # (avant : seul le débit des clés valides était borné, la
        # devinette de clés n'était ni comptée ni journalisée).
        now_ts = time.time()
        with self._lock:
            api_failures = [x for x in self._api_failures.get(ip, [])
                            if now_ts - x < 900]
            self._api_failures[ip] = api_failures
        if ip and len(api_failures) >= 30:
            self.db.audit("api.bloquee", None, "",
                          "Trop de clés API invalides depuis cette IP.", ip)
            raise ControlError(
                "Trop de clés invalides : API verrouillée 15 minutes"
                " pour cette adresse.")
        row = self.db.query_one(
            "SELECT * FROM api_keys WHERE key_hash = ? AND revoked_at IS NULL",
            (hash_token(raw_key),))
        if row is None:
            if ip:
                with self._lock:
                    self._api_failures.setdefault(ip, []).append(now_ts)
            self.db.audit("api.echec", None, "",
                          "Clé API invalide ou révoquée présentée.", ip)
            maybe_detect_anomalies(self.db)
            raise ControlError("Clé API invalide ou révoquée.")
        scopes = row["scopes"].split(",")
        if required_scope not in scopes:
            self.db.audit("api.scope_refuse", None, row["name"],
                          f"Scope « {required_scope} » refusé à la clé"
                          f" « {row['name']} ».", ip)
            raise ControlError(
                f"Périmètre insuffisant : « {required_scope} » requis.")
        now = time.time()
        with self._lock:
            hits = [t for t in self._api_hits.get(row["id"], [])
                    if now - t < API_RATE_WINDOW]
            if len(hits) >= API_RATE_LIMIT:
                self._api_hits[row["id"]] = hits
                raise ControlError("Limite de débit API atteinte (60/min).")
            hits.append(now)
            self._api_hits[row["id"]] = hits
        self.db.execute(
            "UPDATE api_keys SET last_used_at = ? WHERE id = ?",
            (iso(utcnow()), row["id"]))
        return {"id": row["id"], "name": row["name"], "scopes": scopes}

    # -- palette de commande ---------------------------------------------------------------
    def palette_search(self, actor: User, query: str) -> list:
        """Recherche de la palette de commande : pages permises + résultats."""
        self._require(actor, "search.view")
        pages = [
            ("Centre final V10 — Le Trône achevé", "/v10", "v10.view"),
            ("Audit de préparation V10", "/v10/audit", "v10.view"),
            ("Sceaux de version", "/v10/sceaux", "v10.view"),
            ("Manifeste final", "/v10/manifeste", "v10.view"),
            ("Aujourd'hui — vie courante", "/v10/aujourdhui", "v10.view"),
            ("Modules vie & Empire V10", "/v10/modules", "v10.view"),
            ("Graphiques V10", "/v10/graphiques", "v10.view"),
            ("Outils & calculateurs V10", "/v10/outils", "v10.view"),
            ("Flashcards V10", "/v10/flashcards", "v10.view"),
            ("Calendrier unifié V10", "/v10/calendrier", "v10.view"),
            ("Kanban projets V10", "/v10/kanban", "v10.view"),
            ("Matrice d'Eisenhower", "/v10/eisenhower", "v10.view"),
            ("Recherche globale V10", "/v10/recherche", "v10.view"),
            ("Rapport hebdomadaire V10", "/v10/rapport", "v10.view"),
            ("Thèmes & préférences V10", "/v10/preferences", "v10.view"),
            ("Nouveautés V10", "/v10/nouveautes", "v10.view"),
            ("Mise en route V10", "/v10/demarrage", "v10.view"),
            ("Salle de contrôle", "/dashboard", "control.view"),
            ("Parler à 7874", "/chat", "chat.view"),
            ("Globe impérial", "/globe", "control.view"),
            ("Chronologie des 150 règnes", "/chronology", "chronology.view"),
            ("Départements", "/departments", "departments.view"),
            ("Décisions", "/decisions", "decisions.view"),
            ("Archives", "/archives", "archives.view"),
            ("Personnel", "/personnel", "personnel.view"),
            ("Cérémonie de nomination", "/nominations", "nominations.manage"),
            ("Documents officiels", "/official", "official.view"),
            ("Vote mondial", "/polls", "polls.view"),
            ("Coffre-fort", "/vault", "vault.manage"),
            ("Notifications", "/notifications", "notifications.view"),
            ("Clés API", "/api-keys", "api.manage"),
            ("Mode OVERDRIVE", "/overdrive", "overdrive.view"),
            ("NOVA CORE", "/system", "system.view"),
            ("Mon compte", "/account", "account.view"),
        ]
        q = (query or "").strip().lower()
        results = [{"titre": label, "type": "Page", "lien": path}
                   for label, path, permission in pages
                   if actor.can(permission) and (not q or q in label.lower())]
        if len(q) >= 2:
            found = self.empire.search(actor, query)
            for d in found["decisions"][:6]:
                results.append({"titre": d["title"], "type": "Décision",
                                "lien": f"/decisions/{d['id']}"})
            for d in found["documents"][:6]:
                results.append({"titre": d["title"], "type": "Archive",
                                "lien": f"/archives/{d['id']}"})
            for p in found["personnel"][:6]:
                results.append({"titre": f"{p['name']} — {p['rank']}",
                                "type": "Personnel", "lien": "/personnel"})
            for d in found["departments"][:6]:
                results.append({"titre": d["name"], "type": "Département",
                                "lien": "/departments"})
        return results[:30]
