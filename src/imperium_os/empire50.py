"""IMPERIUM OS V5 — qualité produit et nouvelles capacités réelles.

Modules V5 (tous fonctionnels en bibliothèque standard, données locales) :
- Objectifs impériaux avec étapes et progression calculée.
- Maintenance : équipements, interventions, préventif par échéance
  (pensé pour le travail réel de Sa Majesté : BTS MSP, DM12-1, DA700 —
  aucun équipement inventé, le registre part vide).
- Calendrier impérial : événements + export iCalendar (.ics) standard.
- Automatisations : règles si → alors exécutées localement, journalisées.
- Statistiques : agrégats réels de la base, export CSV des modules.
- Recherche plein texte FTS5 (repli LIKE si FTS5 absent du SQLite local).
- Intégrité et auto-réparation sûre : PRAGMA integrity_check, clés
  étrangères, optimisation, journal de qualité.
- Sessions de concentration (focus) enregistrées.
- Webhooks sortants signés HMAC, EMPEREUR uniquement, sans redirection.

Rien n'est simulé ici : chaque chiffre vient de la base locale.
Guide de lecture : ``V5Service`` est découpé en sections commentées
(objectifs, maintenance, calendrier, automatisations, statistiques,
recherche plein texte, intégrité, focus, webhooks). Les lectures
n'exigent pas de permission ici — c'est la couche web qui décide qui
voit la page — mais chaque écriture est journalisée dans l'audit.
Les erreurs affichables sont des ``V5Error`` en français.
"""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import re
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from .db import iso, utcnow
from .security import is_sealed, seal_field, unseal_field
from .hardening60 import (Hardening60Error, csv_cell_safe, ics_escape,
                          ics_fold, validate_webhook_url)

CONFIDENTIAL_CATEGORY = "11 — Documents confidentiels"

GOAL_STATUSES = ("EN COURS", "EN PAUSE", "TERMINÉ", "ABANDONNÉ")
PROJECTS = ("IMPERIUM OS", "NOVA OS", "ENTRE LES CENDRES", "BTS MSP",
            "Univers Impérial", "Personnel", "Autre")
EQUIPMENT_STATUSES = ("En service", "En panne", "En maintenance", "Arrêté",
                      "À vérifier")
CRITICALITIES = ("Basse", "Normale", "Haute", "Critique")
INTERVENTION_KINDS = ("Préventive", "Corrective", "Inspection", "Amélioration",
                      "Autre")
INTERVENTION_STATUSES = ("Planifiée", "En cours", "Terminée", "Annulée")
EVENT_KINDS = ("Rendez-vous", "Échéance", "Cérémonie", "Maintenance",
               "Personnel", "Autre")
# Déclencheurs d'automatisation : conditions vérifiées sur les données réelles.
TRIGGERS = {
    "tache_echue": "Une tâche dépasse son échéance",
    "tache_aujourdhui": "Une tâche arrive à échéance aujourd'hui",
    "maintenance_due": "Un équipement arrive à échéance de maintenance",
    "objectif_termine": "Un objectif passe à 100 %",
    "decision_validee": "Une décision VALIDÉE existe sans archive liée",
}
ACTIONS = {
    "notification": "Créer une notification impériale",
    "tache": "Créer une tâche de suivi",
    "note": "Créer une note",
    "journal": "Écrire au journal de qualité",
}


class V5Error(ValueError):
    """Erreur métier V5, message affichable en français."""


def _clean(value, limit=500):
    """Texte nettoyé : chaîne, espaces de bord retirés, longueur bornée."""
    return str(value or "").strip()[:limit]


def _bounded_limit(value, default, high):
    """Limite de liste toujours utilisable : une valeur illisible
    retombe sur le défaut au lieu de planter la page (500)."""
    try:
        return max(1, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def _date_ok(value):
    """Date AAAA-MM-JJ réelle ou chaîne vide ; sinon V5Error explicite."""
    value = _clean(value, 10)
    if not value:
        return ""
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise V5Error("Date invalide : format attendu AAAA-MM-JJ.")
    return value


class V5Service:
    """Objectifs, maintenance, calendrier, automatisations, recherche et
    webhooks V5."""
    def __init__(self, db):
        self.db = db

    # ------------------------------------------------------------- objectifs
    def list_goals(self):
        """Objectifs avec leurs étapes ; progression recalculée depuis les
        étapes quand il y en a."""
        goals = [dict(r) for r in self.db.query(
            "SELECT * FROM goals ORDER BY CASE status WHEN 'EN COURS' THEN 0"
            " WHEN 'EN PAUSE' THEN 1 WHEN 'TERMINÉ' THEN 2 ELSE 3 END,"
            " target_date = '', target_date, id DESC")]
        steps = {}
        for row in self.db.query(
                "SELECT * FROM goal_steps ORDER BY goal_id, position, id"):
            steps.setdefault(row["goal_id"], []).append(dict(row))
        for goal in goals:
            goal["steps"] = steps.get(goal["id"], [])
            done = sum(1 for s in goal["steps"] if s["done"])
            if goal["steps"]:
                goal["progress"] = round(100 * done / len(goal["steps"]))
            goal["steps_done"] = done
        return goals

    def create_goal(self, user, title, description="", project="Autre",
                    target_date="", ip=""):
        """Crée un objectif impérial (projet et échéance validés) et le
        journalise."""
        title = _clean(title, 200)
        if not title:
            raise V5Error("Le titre de l'objectif est obligatoire.")
        if project not in PROJECTS:
            project = "Autre"
        gid = self.db.execute(
            "INSERT INTO goals(title, description, project, status, progress,"
            " target_date, created_at, created_by, updated_at)"
            " VALUES (?, ?, ?, 'EN COURS', 0, ?, ?, ?, ?)",
            (title, _clean(description, 2000), project, _date_ok(target_date),
             iso(utcnow()), user.username, iso(utcnow())))
        self.db.audit("objectif.cree", user.id, user.username, title, ip)
        return gid

    def update_goal(self, user, goal_id, status=None, progress=None, ip=""):
        """Met à jour statut et/ou progression ; tout est validé avant la
        moindre écriture."""
        goal = self.db.query_one("SELECT * FROM goals WHERE id = ?", (goal_id,))
        if not goal:
            raise V5Error("Objectif introuvable.")
        # Validation complète avant la moindre écriture : sinon un
        # statut valide + une progression invalide = état à moitié
        # modifié malgré l'erreur affichée.
        value = None
        if status is not None and status not in GOAL_STATUSES:
            raise V5Error("Statut d'objectif inconnu.")
        if progress is not None:
            try:
                value = max(0, min(100, int(progress)))
            except (TypeError, ValueError, OverflowError):
                raise V5Error("Progression invalide (0 à 100).")
        if status is not None:
            self.db.execute("UPDATE goals SET status = ?, updated_at = ?"
                            " WHERE id = ?", (status, iso(utcnow()), goal_id))
        if value is not None:
            self.db.execute("UPDATE goals SET progress = ?, updated_at = ?"
                            " WHERE id = ?", (value, iso(utcnow()), goal_id))
        self.db.audit("objectif.maj", user.id, user.username,
                      f"#{goal_id} {status or ''} {progress if progress is not None else ''}", ip)

    def add_goal_step(self, user, goal_id, title, ip=""):
        """Ajoute une étape à la fin d'un objectif."""
        title = _clean(title, 200)
        if not title:
            raise V5Error("Le titre de l'étape est obligatoire.")
        if not self.db.query_one("SELECT id FROM goals WHERE id = ?", (goal_id,)):
            raise V5Error("Objectif introuvable.")
        pos = self.db.query_one(
            "SELECT COALESCE(MAX(position), 0) + 1 AS p FROM goal_steps"
            " WHERE goal_id = ?", (goal_id,))["p"]
        sid = self.db.execute(
            "INSERT INTO goal_steps(goal_id, title, done, position, created_at)"
            " VALUES (?, ?, 0, ?, ?)", (goal_id, title, pos, iso(utcnow())))
        self.db.audit("objectif.etape", user.id, user.username, title, ip)
        return sid

    def toggle_goal_step(self, user, step_id, ip=""):
        """Bascule une étape entre faite et à faire."""
        row = self.db.query_one("SELECT * FROM goal_steps WHERE id = ?", (step_id,))
        if not row:
            raise V5Error("Étape introuvable.")
        self.db.execute("UPDATE goal_steps SET done = ? WHERE id = ?",
                        (0 if row["done"] else 1, step_id))
        self.db.audit("objectif.etape_bascule", user.id, user.username,
                      row["title"], ip)

    # ------------------------------------------------------------ maintenance
    def list_equipment(self):
        """Équipements de maintenance, criticité d'abord, avec échéance en
        langage clair."""
        rows = [dict(r) for r in self.db.query(
            "SELECT * FROM equipment ORDER BY CASE criticality"
            " WHEN 'Critique' THEN 0 WHEN 'Haute' THEN 1 WHEN 'Normale' THEN 2"
            " ELSE 3 END, name")]
        today = datetime.now(timezone.utc).date()
        for eq in rows:
            eq["due"] = ""
            if eq["next_service"]:
                try:
                    delta = (datetime.strptime(eq["next_service"], "%Y-%m-%d").date()
                             - today).days
                    eq["due_days"] = delta
                    eq["due"] = ("en retard de %d j" % -delta if delta < 0
                                 else "aujourd'hui" if delta == 0
                                 else "dans %d j" % delta)
                except ValueError:
                    eq["due_days"] = None
            else:
                eq["due_days"] = None
        return rows

    def create_equipment(self, user, name, code="", location="",
                         criticality="Normale", status="À vérifier", notes="",
                         interval_days=0, next_service="", ip=""):
        """Enregistre un équipement réel (aucun n'est inventé : le registre
        part vide)."""
        name = _clean(name, 200)
        if not name:
            raise V5Error("Le nom de l'équipement est obligatoire.")
        if criticality not in CRITICALITIES:
            criticality = "Normale"
        if status not in EQUIPMENT_STATUSES:
            status = "À vérifier"
        try:
            interval = max(0, min(3650, int(interval_days or 0)))
        except (TypeError, ValueError):
            raise V5Error("Intervalle de maintenance invalide (jours).")
        eid = self.db.execute(
            "INSERT INTO equipment(name, code, location, criticality, status,"
            " notes, interval_days, next_service, created_at, created_by,"
            " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (name, _clean(code, 80), _clean(location, 200), criticality, status,
             _clean(notes, 2000), interval, _date_ok(next_service),
             iso(utcnow()), user.username, iso(utcnow())))
        self.db.audit("maintenance.equipement", user.id, user.username,
                      name, ip)
        return eid

    def list_interventions(self, limit=100):
        """Interventions récentes avec le nom de l'équipement (limite bornée)."""
        return [dict(r) for r in self.db.query(
            "SELECT i.*, e.name AS equipment_name FROM interventions i"
            " JOIN equipment e ON e.id = i.equipment_id"
            " ORDER BY CASE i.status WHEN 'En cours' THEN 0"
            " WHEN 'Planifiée' THEN 1 ELSE 2 END,"
            " i.planned_date = '', i.planned_date, i.id DESC LIMIT ?",
            (_bounded_limit(limit, 100, 500),))]

    def create_intervention(self, user, equipment_id, title, kind="Préventive",
                            planned_date="", notes="", ip=""):
        """Planifie une intervention sur un équipement existant."""
        title = _clean(title, 200)
        if not title:
            raise V5Error("Le titre de l'intervention est obligatoire.")
        if not self.db.query_one("SELECT id FROM equipment WHERE id = ?",
                                 (equipment_id,)):
            raise V5Error("Équipement introuvable.")
        if kind not in INTERVENTION_KINDS:
            kind = "Autre"
        iid = self.db.execute(
            "INSERT INTO interventions(equipment_id, title, kind, status,"
            " planned_date, notes, created_at, created_by)"
            " VALUES (?, ?, ?, 'Planifiée', ?, ?, ?, ?)",
            (equipment_id, title, kind, _date_ok(planned_date),
             _clean(notes, 2000), iso(utcnow()), user.username))
        self.db.audit("maintenance.intervention", user.id, user.username,
                      title, ip)
        return iid

    def complete_intervention(self, user, intervention_id, duration_min=0,
                              notes="", ip=""):
        """Clôture une intervention et recalcule le prochain préventif ; double
        clôture refusée."""
        row = self.db.query_one("SELECT * FROM interventions WHERE id = ?",
                                (intervention_id,))
        if not row:
            raise V5Error("Intervention introuvable.")
        if row["status"] in ("Terminée", "Annulée"):
            raise V5Error(
                "Intervention déjà clôturée : clôture répétée refusée "
                "(elle décalerait la maintenance préventive).")
        try:
            duration = max(0, min(100000, int(duration_min or 0)))
        except (TypeError, ValueError):
            raise V5Error("Durée invalide (minutes).")
        today = datetime.now(timezone.utc).date()
        self.db.execute(
            "UPDATE interventions SET status = 'Terminée', done_date = ?,"
            " duration_min = ?, notes = CASE WHEN ? != '' THEN ? ELSE notes END"
            " WHERE id = ?",
            (today.isoformat(), duration, _clean(notes, 2000),
             _clean(notes, 2000), intervention_id))
        eq = self.db.query_one("SELECT * FROM equipment WHERE id = ?",
                               (row["equipment_id"],))
        if eq:
            nxt = ""
            if eq["interval_days"]:
                nxt = (today + timedelta(days=eq["interval_days"])).isoformat()
            self.db.execute(
                "UPDATE equipment SET last_service = ?,"
                " next_service = CASE WHEN ? != '' THEN ? ELSE next_service END,"
                " status = CASE WHEN status = 'En maintenance'"
                " THEN 'En service' ELSE status END, updated_at = ?"
                " WHERE id = ?",
                (today.isoformat(), nxt, nxt, iso(utcnow()), eq["id"]))
        self.db.audit("maintenance.terminee", user.id, user.username,
                      row["title"], ip)

    def maintenance_kpis(self):
        """Indicateurs de maintenance réels : pannes, retards, échéances à 30
        jours, minutes."""
        eq = self.list_equipment()
        interventions = self.list_interventions(500)
        done = [i for i in interventions if i["status"] == "Terminée"]
        return {
            "equipment": len(eq),
            "en_panne": sum(1 for e in eq if e["status"] == "En panne"),
            "en_retard": sum(1 for e in eq
                             if e["due_days"] is not None and e["due_days"] < 0),
            "dues_30j": sum(1 for e in eq if e["due_days"] is not None
                            and 0 <= e["due_days"] <= 30),
            "planifiees": sum(1 for i in interventions
                              if i["status"] in ("Planifiée", "En cours")),
            "terminees": len(done),
            "minutes_total": sum(i["duration_min"] or 0 for i in done),
        }

    # ------------------------------------------------------------- calendrier
    def list_events(self, start="", end=""):
        """Événements du calendrier, éventuellement bornés à une période."""
        sql = "SELECT * FROM calendar_events"
        params = []
        if start and end:
            sql += " WHERE starts_at < ? AND ends_at >= ?"
            params = [end, start]
        sql += " ORDER BY starts_at, id LIMIT 500"
        return [dict(r) for r in self.db.query(sql, tuple(params))]

    def create_event(self, user, title, starts_at, ends_at="", kind="Autre",
                     notes="", ip=""):
        """Crée un événement ; fin avant début refusée, dates normalisées."""
        title = _clean(title, 200)
        if not title:
            raise V5Error("Le titre de l'événement est obligatoire.")
        start = self._datetime_ok(starts_at)
        end = self._datetime_ok(ends_at) if ends_at else start
        if end < start:
            raise V5Error("La fin précède le début.")
        if kind not in EVENT_KINDS:
            kind = "Autre"
        eid = self.db.execute(
            "INSERT INTO calendar_events(title, starts_at, ends_at, kind,"
            " notes, created_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (title, start, end, kind, _clean(notes, 2000), iso(utcnow()),
             user.username))
        self.db.audit("calendrier.evenement", user.id, user.username,
                      title, ip)
        return eid

    @staticmethod
    def _datetime_ok(value):
        """Date/heure acceptée en plusieurs formats, rendue en « AAAA-MM-JJ
        HH:MM »."""
        value = _clean(value, 32).replace("T", " ")
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(value, fmt)
                return parsed.strftime("%Y-%m-%d %H:%M")
            except ValueError:
                continue
        raise V5Error("Date/heure invalide : format attendu AAAA-MM-JJ HH:MM.")

    def calendar_month(self, year, month):
        """Grille mensuelle : événements, tâches échues, maintenances dues."""
        import calendar as _cal
        try:
            first = datetime(int(year), int(month), 1)
            year, month = first.year, first.month
        except (TypeError, ValueError, OverflowError):
            raise V5Error("Mois invalide : année et mois attendus.")
        nxt = (datetime(year + 1, 1, 1) if month == 12
               else datetime(year, month + 1, 1))
        by_day = {}
        for ev in self.list_events(first.strftime("%Y-%m-%d"),
                                   nxt.strftime("%Y-%m-%d")):
            by_day.setdefault(ev["starts_at"][:10], []).append(
                {"kind": ev["kind"], "title": ev["title"]})
        try:
            for task in self.db.query(
                    "SELECT title, due_at FROM tasks WHERE due_at >= ?"
                    " AND due_at < ? AND status != 'Terminée'",
                    (first.strftime("%Y-%m-%d"), nxt.strftime("%Y-%m-%d"))):
                by_day.setdefault(task["due_at"][:10], []).append(
                    {"kind": "Tâche", "title": task["title"]})
        except sqlite3.Error:
            pass
        for eq in self.list_equipment():
            debut = first.strftime("%Y-%m-%d")
            fin = nxt.strftime("%Y-%m-%d")
            if eq["next_service"] and debut <= eq["next_service"] < fin:
                by_day.setdefault(eq["next_service"], []).append(
                    {"kind": "Maintenance", "title": eq["name"]})
        weeks = []
        for week in _cal.Calendar(firstweekday=0).monthdatescalendar(year, month):
            weeks.append([{"date": d.isoformat(), "day": d.day,
                           "in_month": d.month == month,
                           "items": by_day.get(d.isoformat(), [])}
                          for d in week])
        return weeks

    def export_ics(self):
        """Exporte le calendrier en iCalendar (.ics) standard, texte échappé et
        lignes pliées."""
        esc = ics_escape  # V6 : CR/LF neutralisés (injection de lignes)
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0",
                 "PRODID:-//IMPERIUM OS//7874//FR", "CALSCALE:GREGORIAN"]
        for ev in self.list_events():
            start = ev["starts_at"].replace("-", "").replace(":", "").replace(" ", "T") + "00"
            end = ev["ends_at"].replace("-", "").replace(":", "").replace(" ", "T") + "00"
            lines += ["BEGIN:VEVENT", f"UID:imperium-event-{ev['id']}@local",
                      f"DTSTAMP:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}",
                      f"DTSTART:{start}", f"DTEND:{end}",
                      f"SUMMARY:{esc(ev['title'])}",
                      f"DESCRIPTION:{esc(ev['notes'])}",
                      f"CATEGORIES:{esc(ev['kind'])}", "END:VEVENT"]
        lines.append("END:VCALENDAR")
        folded = [part for line in lines for part in ics_fold(line)]
        return "\r\n".join(folded) + "\r\n"

    # ----------------------------------------------------------- automatisations
    def list_automations(self):
        """Règles d'automatisation V5, récentes d'abord."""
        return [dict(r) for r in self.db.query(
            "SELECT * FROM automations ORDER BY id DESC")]

    def create_automation(self, user, name, trigger_kind, action_kind,
                          action_value="", ip=""):
        """Crée une règle si → alors (déclencheur et action en listes fermées)."""
        name = _clean(name, 200)
        if not name:
            raise V5Error("Le nom de la règle est obligatoire.")
        if trigger_kind not in TRIGGERS:
            raise V5Error("Déclencheur inconnu.")
        if action_kind not in ACTIONS:
            raise V5Error("Action inconnue.")
        aid = self.db.execute(
            "INSERT INTO automations(name, trigger_kind, action_kind,"
            " action_value, enabled, created_at, created_by)"
            " VALUES (?, ?, ?, ?, 1, ?, ?)",
            (name, trigger_kind, action_kind, _clean(action_value, 500),
             iso(utcnow()), user.username))
        self.db.audit("automatisation.creee", user.id, user.username,
                      name, ip)
        return aid

    def toggle_automation(self, user, automation_id, ip=""):
        """Active ou désactive une règle d'automatisation."""
        row = self.db.query_one("SELECT * FROM automations WHERE id = ?",
                                (automation_id,))
        if not row:
            raise V5Error("Règle introuvable.")
        self.db.execute("UPDATE automations SET enabled = ? WHERE id = ?",
                        (0 if row["enabled"] else 1, automation_id))
        self.db.audit("automatisation.bascule", user.id, user.username,
                      row["name"], ip)

    def _trigger_hits(self, trigger_kind):
        """Alertes réelles d'un déclencheur, lues dans les données du moment."""
        today = datetime.now(timezone.utc).date().isoformat()
        hits = []
        try:
            if trigger_kind == "tache_echue":
                hits = [f"Tâche échue : {r['title']} (échéance {r['due_at'][:10]})"
                        for r in self.db.query(
                            "SELECT title, due_at FROM tasks"
                            " WHERE due_at IS NOT NULL AND due_at != ''"
                            " AND substr(due_at,1,10) < ? AND status != 'Terminée'"
                            " ORDER BY due_at LIMIT 20", (today,))]
            elif trigger_kind == "tache_aujourdhui":
                hits = [f"Tâche du jour : {r['title']}" for r in self.db.query(
                    "SELECT title FROM tasks WHERE substr(due_at,1,10) = ?"
                    " AND status != 'Terminée' LIMIT 20", (today,))]
        except sqlite3.Error:
            pass
        if trigger_kind == "maintenance_due":
            hits = [f"Maintenance due : {e['name']} ({e['due']})"
                    for e in self.list_equipment()
                    if e["due_days"] is not None and e["due_days"] <= 7]
        elif trigger_kind == "objectif_termine":
            hits = [f"Objectif atteint : {g['title']}"
                    for g in self.list_goals() if g["progress"] >= 100
                    and g["status"] == "EN COURS"]
        elif trigger_kind == "decision_validee":
            hits = [f"Décision validée à archiver : {r['title']}"
                    for r in self.db.query(
                        "SELECT title FROM decisions WHERE status = 'VALIDÉ'"
                        " ORDER BY decision_date DESC LIMIT 20")]
        return hits

    def run_automations(self, user, ip=""):
        """Exécute les règles actives. Anti-doublon : une même alerte n'est
        produite qu'une fois par jour et par règle (journal de qualité)."""
        today = datetime.now(timezone.utc).date().isoformat()
        produced = []
        for rule in self.list_automations():
            if not rule["enabled"]:
                continue
            for hit in self._trigger_hits(rule["trigger_kind"]):
                empreinte = hashlib.sha256(hit.encode()).hexdigest()[:12]
                marker = f"auto:{rule['id']}:{today}:{empreinte}"
                # V6 : marqueur + action atomiques (deux exécutions
                # parallèles ne produisent plus l'alerte en double).
                with self.db.serialized():
                    seen = self.db.query_one(
                        "SELECT id FROM quality_log"
                        " WHERE kind = 'automatisation' AND summary = ?",
                        (marker,))
                    if seen:
                        continue
                    text = rule["action_value"] or hit
                    self._apply_action(user, rule["action_kind"], text, hit)
                    self.db.execute(
                        "INSERT INTO quality_log(created_at, kind, summary,"
                        " details) VALUES (?, 'automatisation', ?, ?)",
                        (iso(utcnow()), marker, f"{rule['name']} → {hit}"))
                produced.append(f"{rule['name']} : {hit}")
            self.db.execute(
                "UPDATE automations SET last_run = ?, run_count = run_count + 1"
                " WHERE id = ?", (iso(utcnow()), rule["id"]))
        if produced:
            self.db.audit("automatisations.executees", user.id,
                          user.username, f"{len(produced)} alerte(s)", ip)
        return produced

    def _apply_action(self, user, action_kind, text, hit):
        """Applique l'action d'une règle (notification, tâche, note, journal) ;
        échec journalisé."""
        now = iso(utcnow())
        try:
            if action_kind == "notification":
                self.db.execute(
                    "INSERT INTO notifications(user_id, title, body, created_at)"
                    " VALUES (?, ?, ?, ?)",
                    (user.id, "Automatisation impériale", hit, now))
            elif action_kind == "tache":
                # V6 : l'ancien SQL avait 5 paramètres pour 4 « ? » —
                # l'action échouait toujours en silence (quality_log).
                self.db.execute(
                    "INSERT INTO tasks(title, notes, status, priority,"
                    " created_at, created_by, updated_at)"
                    " VALUES (?, ?, 'À faire', 'Normale', ?, ?, ?)",
                    (_clean(text, 200), hit, now, user.username, now))
            elif action_kind == "note":
                # updated_at est NOT NULL sans défaut : sans lui (et
                # avec un paramètre de trop), l'insertion échouait
                # toujours et la note n'existait jamais.
                self.db.execute(
                    "INSERT INTO notes(title, body, created_at, created_by,"
                    " updated_at) VALUES (?, ?, ?, ?, ?)",
                    (_clean(text, 200), hit, now, user.username, now))
            else:
                self.db.execute(
                    "INSERT INTO quality_log(created_at, kind, summary, details)"
                    " VALUES (?, 'note', ?, ?)", (now, _clean(text, 200), hit))
        except sqlite3.Error:
            # Schéma d'une table v3 légèrement différent : on journalise
            # plutôt que de casser l'exécution des autres règles.
            self.db.execute(
                "INSERT INTO quality_log(created_at, kind, summary, details)"
                " VALUES (?, 'erreur', ?, ?)",
                (now, f"Action {action_kind} impossible", hit))

    # -------------------------------------------------------------- statistiques
    def statistics(self):
        """Statistiques réelles de la base : compteurs par module et activité
        sur 30 jours."""
        def count(sql, params=()):
            """Aide locale : voir le contexte de la fonction englobante."""
            try:
                row = self.db.query_one(sql, params)
                return int(row[0]) if row else 0
            except sqlite3.Error:
                return 0
        by_status = {}
        try:
            by_status = {r["status"]: r["n"] for r in self.db.query(
                "SELECT status, COUNT(*) AS n FROM decisions GROUP BY status")}
        except sqlite3.Error:
            pass
        audit_30 = []
        try:
            audit_30 = [{"day": r["d"], "n": r["n"]} for r in self.db.query(
                "SELECT substr(created_at, 1, 10) AS d, COUNT(*) AS n"
                " FROM audit_log WHERE created_at >= date('now', '-30 days')"
                " GROUP BY d ORDER BY d")]
        except sqlite3.Error:
            pass
        return {
            "decisions": count("SELECT COUNT(*) FROM decisions"),
            "decisions_by_status": by_status,
            "documents": count("SELECT COUNT(*) FROM documents"),
            "personnel": count("SELECT COUNT(*) FROM personnel"),
            "tasks_open": count("SELECT COUNT(*) FROM tasks WHERE status != 'Terminée'"),
            "tasks_done": count("SELECT COUNT(*) FROM tasks WHERE status = 'Terminée'"),
            "notes": count("SELECT COUNT(*) FROM notes"),
            "goals": count("SELECT COUNT(*) FROM goals"),
            "goals_done": count("SELECT COUNT(*) FROM goals WHERE status = 'TERMINÉ'"),
            "equipment": count("SELECT COUNT(*) FROM equipment"),
            "interventions_done": count(
                "SELECT COUNT(*) FROM interventions WHERE status = 'Terminée'"),
            "events": count("SELECT COUNT(*) FROM calendar_events"),
            "audit_total": count("SELECT COUNT(*) FROM audit_log"),
            "audit_30d": audit_30,
            "chat_messages": count("SELECT COUNT(*) FROM chat_messages"),
            "focus_minutes": count("SELECT COALESCE(SUM(minutes), 0) FROM focus_sessions"),
            "db_bytes": self.db.size_bytes(),
        }

    EXPORTABLE = {
        "decisions": ("decisions", "id, title, decision_date, status, author, created_at"),
        "personnel": ("personnel", "id, name, function, rank, status, created_at"),
        "objectifs": ("goals", "id, title, project, status, progress, target_date"),
        "equipements": ("equipment", "id, name, code, location,"
                        " criticality, status, last_service,"
                        " next_service"),
        "interventions": ("interventions", "id, equipment_id, title,"
                          " kind, status, planned_date, done_date,"
                          " duration_min"),
        "evenements": ("calendar_events", "id, title, starts_at, ends_at, kind"),
        "audit": ("audit_log", "id, created_at, actor_username, event, details, ip"),
    }

    def export_csv(self, module):
        """Exporte un module en CSV point-virgule, cellules anti-formule ;
        colonnes en liste blanche."""
        if module not in self.EXPORTABLE:
            raise V5Error("Module non exportable.")
        table, columns = self.EXPORTABLE[module]
        rows = self.db.query(f"SELECT {columns} FROM {table} ORDER BY id")
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";")
        writer.writerow([c.strip() for c in columns.split(",")])
        for row in rows:
            # V6 : anti-injection de formule (un titre « =cmd… » créé par
            # un gestionnaire ne doit pas s'exécuter chez l'EMPEREUR).
            writer.writerow([csv_cell_safe(row[c.strip()])
                             for c in columns.split(",")])
        return buffer.getvalue()

    # ------------------------------------------------- recherche plein texte FTS5
    def fts_available(self):
        """L'index de recherche plein texte FTS5 existe-t-il dans cette base ?"""
        try:
            row = self.db.query_one(
                "SELECT sql FROM sqlite_master WHERE type = 'table'"
                " AND name = 'search_fts'")
            return bool(row)
        except sqlite3.Error:
            return False

    def rebuild_search_index(self, user=None, ip=""):
        """Reconstruit l'index FTS5 depuis documents/décisions/notes/tâches."""
        sources = []
        for kind, sql in (
                ("Archive", "SELECT id, title, content AS body, status"
                            " FROM documents WHERE deleted_at IS NULL"),
                ("Décision", "SELECT id, title, body, status FROM decisions"
                             " WHERE deleted_at IS NULL")):
            try:
                for r in self.db.query(sql):
                    sources.append((kind, r["id"], r["title"], r["body"] or "",
                                    r["status"]))
            except sqlite3.Error:
                pass
        for kind, sql in (
                ("Note", "SELECT id, title, body FROM notes"
                         " WHERE deleted_at IS NULL"),
                ("Tâche", "SELECT id, title, notes AS body FROM tasks"
                          " WHERE deleted_at IS NULL")):
            try:
                for r in self.db.query(sql):
                    sources.append((kind, r["id"], r["title"], r["body"] or "", ""))
            except sqlite3.Error:
                pass
        try:
            # V6 : reconstruction atomique — une recherche concurrente ne
            # voit jamais un index vide ou doublé.
            with self.db.transaction():
                self.db.execute("DELETE FROM search_fts")
                for kind, ref, title, body, status in sources:
                    self.db.execute(
                        "INSERT INTO search_fts(kind, ref, title, body, status)"
                        " VALUES (?, ?, ?, ?, ?)",
                        (kind, str(ref), title, body[:20000], status))
        except sqlite3.Error as exc:
            raise V5Error(f"Index plein texte indisponible sur ce SQLite : {exc}")
        if user:
            self.db.audit("recherche.index", user.id, user.username,
                          f"{len(sources)} entrées", ip)
        return len(sources)

    def search_fulltext(self, query, limit=30, user=None):
        """Recherche plein texte filtrée par visibilité (V6).

        Sans ``user`` ou sans archives.confidential, les documents
        confidentiels et tout élément en corbeille sont exclus — y
        compris leurs extraits FTS (fuite corrigée : l'index contient
        le confidentiel pour l'EMPEREUR, le filtrage se fait à la
        lecture contre la source)."""
        query = _clean(query, 200)
        try:
            limit = max(1, min(100, int(limit)))
        except (TypeError, ValueError):
            limit = 30
        if not query:
            return []
        can_confidential = bool(user is not None
                                and user.can("archives.confidential"))

        def visible(kind, ref):
            """Aide locale : voir le contexte de la fonction englobante."""
            try:
                ref_id = int(ref)
            except (TypeError, ValueError):
                return False
            if kind == "Archive":
                row = self.db.query_one(
                    "SELECT category FROM documents WHERE id = ?"
                    " AND deleted_at IS NULL", (ref_id,))
                return bool(row) and (can_confidential
                                      or row["category"]
                                      != CONFIDENTIAL_CATEGORY)
            table = {"Décision": "decisions", "Note": "notes",
                     "Tâche": "tasks"}.get(kind)
            if table is None:
                return False
            return self.db.query_one(
                f"SELECT id FROM {table} WHERE id = ?"
                " AND deleted_at IS NULL", (ref_id,)) is not None

        terms = [t for t in re.findall(r"[\wÀ-ÿ]+", query, re.UNICODE)
                 if len(t) > 1]
        if terms and self.fts_available():
            match = " OR ".join(f'"{t}"*' for t in terms[:8])
            try:
                rows = self.db.query(
                    "SELECT kind, ref, title, status,"
                    " snippet(search_fts, 3, '«', '»', '…', 18) AS extract,"
                    " bm25(search_fts) AS score FROM search_fts"
                    " WHERE search_fts MATCH ? ORDER BY score LIMIT ?",
                    (match, 500))
                results = [dict(r) for r in rows
                           if visible(r["kind"], r["ref"])]
                return results[:limit]
            except sqlite3.Error:
                pass
        # Repli LIKE honnête, même filtrage de visibilité.
        like = "%" + query.replace("\\", "\\\\").replace(
            "%", "\\%").replace("_", "\\_") + "%"
        results = []
        archive_sql = (
            "SELECT id, title, status FROM documents"
            " WHERE deleted_at IS NULL"
            + ("" if can_confidential else " AND category != ?")
            + " AND (title LIKE ? ESCAPE '\\'"
              " OR content LIKE ? ESCAPE '\\') LIMIT ?")
        archive_params = (() if can_confidential
                          else (CONFIDENTIAL_CATEGORY,)) + (like, like, limit)
        for kind, sql, params in (
                ("Archive", archive_sql, archive_params),
                ("Décision", "SELECT id, title, status FROM decisions"
                             " WHERE deleted_at IS NULL AND"
                             " (title LIKE ? ESCAPE '\\'"
                             " OR body LIKE ? ESCAPE '\\') LIMIT ?",
                 (like, like, limit))):
            try:
                for r in self.db.query(sql, params):
                    results.append({"kind": kind, "ref": str(r["id"]),
                                    "title": r["title"],
                                    "status": r["status"],
                                    "extract": "", "score": 0})
            except sqlite3.Error:
                pass
        return results[:limit]

    # ---------------------------------------------- intégrité / auto-réparation
    def integrity_report(self):
        """Rapport d'intégrité : SQLite, clés étrangères, schéma, journal WAL,
        taille."""
        report = {"checks": [], "ok": True}
        try:
            rows = self.db.query("PRAGMA integrity_check")
            messages = [r[0] for r in rows]
            ok = messages == ["ok"]
            report["checks"].append({
                "name": "Intégrité SQLite", "ok": ok,
                "detail": "Base saine." if ok else "; ".join(messages[:5])})
            report["ok"] = report["ok"] and ok
        except sqlite3.Error as exc:
            report["checks"].append({"name": "Intégrité SQLite", "ok": False,
                                     "detail": str(exc)})
            report["ok"] = False
        try:
            fk = self.db.query("PRAGMA foreign_key_check")
            report["checks"].append({
                "name": "Clés étrangères", "ok": not fk,
                "detail": "Aucune référence cassée." if not fk
                else f"{len(fk)} référence(s) cassée(s)."})
            report["ok"] = report["ok"] and not fk
        except sqlite3.Error as exc:
            report["checks"].append({"name": "Clés étrangères", "ok": False,
                                     "detail": str(exc)})
            report["ok"] = False
        version = self.db.schema_version()
        report["checks"].append({
            "name": "Version du schéma", "ok": version >= 6,
            "detail": f"Schéma v{version} (V5 = v6)."})
        try:
            wal = self.db.query_one("PRAGMA journal_mode")[0]
            report["checks"].append({
                "name": "Journal WAL", "ok": str(wal).lower() == "wal",
                "detail": f"Mode actuel : {wal}."})
        except sqlite3.Error:
            pass
        report["db_bytes"] = self.db.size_bytes()
        return report

    def auto_repair(self, user, ip=""):
        """Réparations sûres uniquement : optimisation, analyse, index de
        recherche, purge des sessions expirées. Jamais de suppression de
        données métier."""
        actions = []
        before = self.integrity_report()
        for sql, label in (
                ("PRAGMA optimize", "Optimisation des requêtes (PRAGMA optimize)"),
                ("ANALYZE", "Statistiques de l'optimiseur recalculées")):
            try:
                self.db.execute(sql)
                actions.append(label)
            except sqlite3.Error as exc:
                actions.append(f"{label} : échec ({exc})")
        try:
            expired = self.db.query_one(
                "SELECT COUNT(*) AS n FROM sessions WHERE expires_at < ?",
                (iso(utcnow()),))["n"]
            if expired:
                self.db.execute("DELETE FROM sessions WHERE expires_at < ?",
                                (iso(utcnow()),))
                actions.append(f"{expired} session(s) expirée(s) purgée(s)")
            else:
                actions.append("Aucune session expirée")
        except sqlite3.Error:
            pass
        try:
            indexed = self.rebuild_search_index()
            actions.append(f"Index de recherche reconstruit ({indexed} entrées)")
        except V5Error as exc:
            actions.append(str(exc))
        after = self.integrity_report()
        summary = "Auto-réparation : " + " ; ".join(actions)
        self.db.execute(
            "INSERT INTO quality_log(created_at, kind, summary, details)"
            " VALUES (?, 'reparation', ?, ?)",
            (iso(utcnow()), summary[:500],
             json.dumps({"avant_ok": before["ok"], "apres_ok": after["ok"]},
                        ensure_ascii=False)))
        self.db.audit("systeme.auto_reparation", user.id, user.username,
                      summary[:300], ip)
        return {"actions": actions, "before": before, "after": after}

    def quality_log(self, limit=50):
        """Journal de qualité récent (automatisations, réparations), limite
        bornée."""
        return [dict(r) for r in self.db.query(
            "SELECT * FROM quality_log ORDER BY id DESC LIMIT ?",
            (_bounded_limit(limit, 50, 200),))]

    # ------------------------------------------------------------------- focus
    def record_focus(self, user, minutes, task="", ip=""):
        """Enregistre une session de concentration (1 à 600 minutes)."""
        try:
            minutes = int(minutes)
        except (TypeError, ValueError):
            raise V5Error("Durée invalide.")
        if not 1 <= minutes <= 600:
            raise V5Error("Durée de concentration : 1 à 600 minutes.")
        self.db.execute(
            "INSERT INTO focus_sessions(user_id, minutes, task, completed_at)"
            " VALUES (?, ?, ?, ?)",
            (user.id, minutes, _clean(task, 200), iso(utcnow())))
        self.db.audit("focus.session", user.id, user.username,
                      f"{minutes} min", ip)

    def focus_stats(self, user):
        """Sessions de concentration du compte : total et 7 derniers jours."""
        row = self.db.query_one(
            "SELECT COUNT(*) AS n, COALESCE(SUM(minutes), 0) AS total"
            " FROM focus_sessions WHERE user_id = ?", (user.id,))
        week = self.db.query_one(
            "SELECT COALESCE(SUM(minutes), 0) AS total FROM focus_sessions"
            " WHERE user_id = ? AND completed_at >= date('now', '-7 days')",
            (user.id,))
        return {"sessions": row["n"], "minutes_total": row["total"],
                "minutes_7j": week["total"]}

    # ---------------------------------------------------------------- webhooks
    def list_webhooks(self):
        """Webhooks sortants, sans jamais exposer leur secret."""
        return [dict(r) for r in self.db.query(
            "SELECT id, name, url, event, enabled, created_at, last_status"
            " FROM webhooks ORDER BY id DESC")]

    def create_webhook(self, user, name, url, event="test", ip=""):
        """Crée un webhook signé HMAC ; secret aléatoire scellé, rendu une
        seule fois."""
        name, url = _clean(name, 120), _clean(url, 500)
        if not name:
            raise V5Error("Nom et URL http(s) valide obligatoires.")
        try:
            url = validate_webhook_url(url)
        except Hardening60Error as exc:
            raise V5Error(str(exc))
        # V6 : secret aléatoire 256 bits — l'ancien était un SHA-256
        # déterministe de nom+URL+seconde+id, donc devinable.
        import secrets as _secrets
        secret = _secrets.token_hex(32)
        # V6.5 : secret scellé au repos (clé machine hors base) ;
        # la valeur brute n'est retournée qu'une fois, à la création.
        wid = self.db.execute(
            "INSERT INTO webhooks(name, url, event, secret, enabled, created_at,"
            " created_by) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (name, url, _clean(event, 60) or "test",
             seal_field(self.db.path, "webhook_secret", secret),
             iso(utcnow()), user.username))
        self.db.audit("webhook.cree", user.id, user.username, name, ip)
        return wid, secret

    def toggle_webhook(self, user, webhook_id, ip=""):
        """Active ou désactive un webhook ; renvoie le nouvel état."""
        row = self.db.query_one("SELECT * FROM webhooks WHERE id = ?",
                                (webhook_id,))
        if not row:
            raise V5Error("Webhook introuvable.")
        self.db.execute("UPDATE webhooks SET enabled = ? WHERE id = ?",
                        (0 if row["enabled"] else 1, webhook_id))
        self.db.audit("webhook.bascule", user.id, user.username,
                      row["name"], ip)
        return not row["enabled"]

    def delete_webhook(self, user, webhook_id, ip=""):
        """Supprime un webhook ; journalisé."""
        row = self.db.query_one("SELECT * FROM webhooks WHERE id = ?",
                                (webhook_id,))
        if not row:
            raise V5Error("Webhook introuvable.")
        self.db.execute("DELETE FROM webhooks WHERE id = ?", (webhook_id,))
        self.db.audit("webhook.supprime", user.id, user.username,
                      row["name"], ip)

    def send_webhook_test(self, user, webhook_id, ip=""):
        """Envoie un signal de test signé, sans suivre les redirections ;
        statut consigné."""
        row = self.db.query_one("SELECT * FROM webhooks WHERE id = ?",
                                (webhook_id,))
        if not row:
            raise V5Error("Webhook introuvable.")
        if not row["enabled"]:
            raise V5Error("Webhook désactivé : réactivez-le avant le test.")
        payload = json.dumps({
            "evenement": "test", "source": "IMPERIUM OS V5",
            "message": "Signal de l'Ordinateur Impérial 7874.",
            "horodatage": iso(utcnow())}, ensure_ascii=False).encode()
        secret = unseal_field(self.db.path, "webhook_secret",
                              row["secret"])
        if secret is None:
            raise V5Error(
                "Secret webhook illisible : clé machine absente ou"
                " altérée (.imperium-machine-key). Recréez le webhook"
                " ou restaurez le dossier data/ complet.")
        if not is_sealed(row["secret"]):
            # Migration douce : secret hérité en clair scellé en place.
            self.db.execute(
                "UPDATE webhooks SET secret = ? WHERE id = ?",
                (seal_field(self.db.path, "webhook_secret", secret),
                 webhook_id))
        signature = hmac.new(secret.encode(), payload,
                             hashlib.sha256).hexdigest()
        request = urllib.request.Request(
            row["url"], data=payload, method="POST",
            headers={"Content-Type": "application/json",
                     "X-Imperium-Signature": f"sha256={signature}",
                     "User-Agent": "IMPERIUM-OS/5.0"})
        status = ""
        try:
            opener = urllib.request.build_opener(_NoRedirect())
            with opener.open(request, timeout=5) as response:
                status = f"HTTP {response.status}"
        except urllib.error.HTTPError as exc:
            status = f"HTTP {exc.code}"
        except Exception as exc:  # réseau local : message honnête, pas de crash
            status = f"Échec : {type(exc).__name__}"
        self.db.execute("UPDATE webhooks SET last_status = ? WHERE id = ?",
                        (status, webhook_id))
        self.db.audit("webhook.test", user.id, user.username,
                      f"{row['name']} → {status}", ip)
        return status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        """Refuse toute redirection HTTP du webhook (retourner None
        l'interrompt)."""
        return None
