"""Ordonnanceur de fond d'IMPERIUM OS (V7) — Gardien des Systèmes.

Bibliothèque standard uniquement. Un fil propre, arrêt propre
(``threading.Event`` + ``join`` borné), idempotence par créneau
(« slot ») :

- avec une ``Database`` : réclamation atomique dans ``v70_job_runs``
  (contrainte UNIQUE job+créneau, créée par ``empire70.migrate_v9``).
  Un créneau terminé n'est jamais rejoué, même après redémarrage ou
  depuis un second processus ; un créneau échoué peut être retenté ;
  un créneau « en cours » abandonné (crash) est récupérable après
  ``stale_seconds``.
- sans base : ensemble en mémoire (tests, usage éphémère).

Un seul ordonnanceur actif par base : ``v70_scheduler_state`` porte
un jeton propriétaire et un battement de cœur ; ``start()`` refuse
de démarrer si un autre propriétaire a un battement frais.

Les jobs sont des callables enregistrés par l'appelant
(``register_job``) : ce module n'importe aucun service métier, donc
aucun cycle d'import. ``empire70.build_scheduler`` branche les jobs
réels (récurrences, rappels, rapports, règles, quotas).
"""
from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .db import iso, utcnow
from .hardening75 import scheduler_status_public

MAX_JOBS = 64
DEFAULT_STALE_SECONDS = 900


def _parse_stamp(value: str) -> datetime:
    """Analyse un horodatage stocké, toujours conscient du fuseau.

    Nos écritures sont en UTC avec fuseau (``db.iso``), mais une
    valeur héritée ou altérée sans fuseau ne doit pas planter la
    soustraction avec un instant conscient : on l'interprète en UTC,
    comme le reste des dates de la base.
    """
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


class SchedulerError(ValueError):
    """Erreur d'ordonnanceur, message affichable en français."""


@dataclass
class Job:
    """Un job récurrent. ``slot_fn(now)`` donne la clé d'idempotence
    du créneau courant (ex. la date du jour) ; par défaut, le créneau
    est dérivé de l'intervalle (fenêtre alignée sur l'époque)."""
    name: str
    interval_seconds: float
    func: object  # callable() -> détail (str/dict/None)
    slot_fn: object = None
    last_run_monotonic: float = field(default=0.0, repr=False)
    last_result: dict = field(default_factory=dict, repr=False)

    def slot_for(self, now: datetime) -> str:
        """Clé d'idempotence du créneau courant pour l'instant ``now``.

        Par défaut une fenêtre alignée sur l'intervalle ; ``slot_fn``
        permet par exemple « un rapport par jour » (clé = la date).
        """
        if self.slot_fn is not None:
            return str(self.slot_fn(now))[:120]
        window = int(now.timestamp() // max(1.0, self.interval_seconds))
        return f"fenetre-{window}"


class Scheduler:
    """Ordonnanceur à fil unique, idempotent par créneau."""

    def __init__(self, db=None, tick_seconds: float = 30.0,
                 stale_seconds: float = DEFAULT_STALE_SECONDS,
                 clock=None):
        self.db = db
        self.tick_seconds = max(0.05, min(float(tick_seconds), 3600.0))
        self.stale_seconds = max(1.0, float(stale_seconds))
        self._clock = clock or utcnow
        self._jobs: dict[str, Job] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._memory_slots: set[tuple[str, str]] = set()
        self.owner_token = uuid.uuid4().hex
        self.started_at: str = ""
        self.last_tick_at: str = ""
        self.tick_count = 0
        self.last_error = ""

    # ------------------------------------------------------------ jobs
    def register_job(self, name, interval_seconds, func, slot_fn=None):
        """Enregistre (ou remplace) un job. Retourne le Job."""
        name = str(name or "").strip()[:80]
        if not name or not callable(func):
            raise SchedulerError("Job invalide : nom et fonction requis.")
        if slot_fn is not None and not callable(slot_fn):
            # Refusé ici plutôt qu'au premier tick, où l'erreur
            # interromprait run_once pour tous les jobs.
            raise SchedulerError("Job invalide : slot_fn doit être appelable.")
        try:
            interval = float(interval_seconds)
        except (TypeError, ValueError):
            raise SchedulerError("Intervalle de job invalide.")
        if not 1.0 <= interval <= 7 * 86400:
            raise SchedulerError(
                "Intervalle de job hors bornes (1 s à 7 jours).")
        with self._lock:
            if name not in self._jobs and len(self._jobs) >= MAX_JOBS:
                raise SchedulerError("Nombre maximal de jobs atteint.")
            job = Job(name, interval, func, slot_fn)
            self._jobs[name] = job
            return job

    def unregister_job(self, name) -> bool:
        """Retire un job enregistré ; vrai s'il existait."""
        with self._lock:
            return self._jobs.pop(str(name), None) is not None

    def jobs(self) -> list[dict]:
        """Liste publique des jobs : nom, intervalle, dernier résultat."""
        with self._lock:
            return [{"name": j.name,
                     "interval_seconds": j.interval_seconds,
                     "last_result": dict(j.last_result)}
                    for j in self._jobs.values()]

    # ------------------------------------------------- idempotence (DB)
    def _claim(self, job: Job, slot: str, now: datetime) -> bool:
        """Réclame le créneau. False = déjà fait ou en cours ailleurs."""
        if self.db is None:
            key = (job.name, slot)
            with self._lock:
                if key in self._memory_slots:
                    return False
                self._memory_slots.add(key)
                return True
        stamp = iso(now)
        try:
            self.db.execute(
                "INSERT INTO v70_job_runs(job_key, slot_key, status,"
                " started_at, owner_token) VALUES (?, ?, 'en_cours', ?, ?)",
                (job.name, slot, stamp, self.owner_token))
            return True
        except sqlite3.IntegrityError:
            pass
        # Créneau existant : retentable si échoué, récupérable si
        # « en cours » abandonné (battement plus vieux que stale).
        row = self.db.query_one(
            "SELECT status, started_at FROM v70_job_runs"
            " WHERE job_key = ? AND slot_key = ?", (job.name, slot))
        if row is None:
            return False
        status, started = row["status"], row["started_at"] or ""
        retentable = status == "echoue"
        if status == "en_cours" and started:
            try:
                age = (now - _parse_stamp(started)).total_seconds()
                retentable = age >= self.stale_seconds
            except ValueError:
                retentable = True
        if not retentable:
            return False
        changed = self.db.execute_rowcount(
            "UPDATE v70_job_runs SET status = 'en_cours', started_at = ?,"
            " finished_at = '', error = '', owner_token = ?"
            " WHERE job_key = ? AND slot_key = ? AND status = ?"
            " AND started_at = ?",
            (stamp, self.owner_token, job.name, slot, status, started))
        return changed == 1

    def _finish(self, job: Job, slot: str, ok: bool, detail: str,
                error: str = "") -> None:
        if self.db is None:
            if not ok:  # un échec mémoire reste retentable
                with self._lock:
                    self._memory_slots.discard((job.name, slot))
            return
        try:
            self.db.execute(
                "UPDATE v70_job_runs SET status = ?, finished_at = ?,"
                " detail = ?, error = ? WHERE job_key = ? AND slot_key = ?"
                " AND owner_token = ?",
                ("termine" if ok else "echoue", iso(self._clock()),
                 str(detail or "")[:1000], str(error or "")[:1000],
                 job.name, slot, self.owner_token))
        except sqlite3.Error:
            pass  # le journal ne doit jamais faire tomber le fil

    # ------------------------------------------------------------ état
    def _write_state(self, **fields) -> None:
        if self.db is None:
            return
        allowed = {"owner_token", "started_at", "stopped_at",
                   "heartbeat_at", "last_tick_at", "tick_count",
                   "last_error"}
        items = [(k, v) for k, v in fields.items() if k in allowed]
        if not items:
            return
        try:
            self.db.execute(
                "INSERT OR IGNORE INTO v70_scheduler_state(id) VALUES (1)")
            assignments = ", ".join(f"{k} = ?" for k, _ in items)
            self.db.execute(
                f"UPDATE v70_scheduler_state SET {assignments} WHERE id = 1",
                tuple(v for _, v in items))
        except sqlite3.Error:
            pass

    def persisted_state(self) -> dict:
        """État persisté de l'ordonnanceur en base (dict vide sans base).

        Contient le jeton propriétaire : à ne jamais afficher tel quel,
        utiliser ``status()`` pour l'affichage.
        """
        if self.db is None:
            return {}
        try:
            row = self.db.query_one(
                "SELECT * FROM v70_scheduler_state WHERE id = 1")
        except sqlite3.Error:
            return {}
        return dict(row) if row else {}

    def status(self) -> dict:
        """État public (V7.5) : ni owner_token ni état persisté brut
        — le jeton propriétaire réclame/finalise les créneaux, il ne
        doit apparaître dans aucune page ni réponse."""
        state = self.persisted_state()
        return scheduler_status_public({
            "running": bool(self._thread and self._thread.is_alive()),
            "started_at": self.started_at or state.get("started_at", ""),
            "last_tick_at": self.last_tick_at
            or state.get("last_tick_at", ""),
            "tick_count": self.tick_count or state.get("tick_count", 0),
            "last_error": self.last_error or state.get("last_error", ""),
            "jobs": self.jobs(),
        })

    # -------------------------------------------------------- exécution
    def run_once(self, now: datetime | None = None,
                 only: str | None = None) -> list[dict]:
        """Exécute les jobs dus (ou un seul si ``only``), une fois.

        Idempotent : relancer avec le même créneau ne réexécute rien.
        Retourne un résultat par job tenté ou ignoré.
        """
        moment = now or self._clock()
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        with self._lock:
            selected = [j for j in self._jobs.values()
                        if only is None or j.name == only]
        results = []
        for job in selected:
            slot = job.slot_for(moment)
            if not self._claim(job, slot, moment):
                result = {"job": job.name, "slot": slot,
                          "status": "ignore",
                          "detail": "Créneau déjà traité (idempotence)."}
                job.last_result = result
                results.append(result)
                continue
            try:
                detail = job.func()
                text = detail if isinstance(detail, str) else (
                    "" if detail is None else str(detail))
                self._finish(job, slot, True, text)
                result = {"job": job.name, "slot": slot,
                          "status": "termine", "detail": text[:1000]}
            except Exception as exc:  # un job ne tue jamais les autres
                self._finish(job, slot, False, "", str(exc))
                self.last_error = f"{job.name} : {exc}"[:500]
                result = {"job": job.name, "slot": slot,
                          "status": "echoue", "detail": str(exc)[:1000]}
            job.last_result = result
            results.append(result)
        return results

    def _due_jobs(self) -> list[Job]:
        now = time.monotonic()
        with self._lock:
            return [j for j in self._jobs.values()
                    if now - j.last_run_monotonic >= j.interval_seconds
                    or j.last_run_monotonic == 0.0]

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                due = self._due_jobs()
                if due:
                    stamp = time.monotonic()
                    for job in due:
                        job.last_run_monotonic = stamp
                        self.run_once(only=job.name)
                self.tick_count += 1
                self.last_tick_at = iso(self._clock())
                self._write_state(heartbeat_at=self.last_tick_at,
                                  last_tick_at=self.last_tick_at,
                                  tick_count=self.tick_count,
                                  last_error=self.last_error)
            except Exception as exc:  # le fil survit à tout
                self.last_error = str(exc)[:500]
            self._stop.wait(self.tick_seconds)

    def start(self) -> bool:
        """Démarre le fil. False si déjà démarré ici, ou si un autre
        propriétaire a un battement de cœur frais sur la même base."""
        with self._lock:
            if self._thread and self._thread.is_alive():
                return False
            state = self.persisted_state()
            heartbeat = state.get("heartbeat_at") or ""
            owner = state.get("owner_token") or ""
            stopped = state.get("stopped_at") or ""
            if owner and owner != self.owner_token and heartbeat \
                    and (not stopped or stopped < heartbeat):
                try:
                    age = (self._clock()
                           - _parse_stamp(heartbeat)).total_seconds()
                except ValueError:
                    age = self.stale_seconds + 1
                if age < self.stale_seconds:
                    raise SchedulerError(
                        "Un autre ordonnanceur est déjà actif sur cette "
                        "base (battement de cœur frais) : démarrage refusé "
                        "pour éviter les doubles exécutions.")
            self._stop.clear()
            self.started_at = iso(self._clock())
            self._write_state(owner_token=self.owner_token,
                              started_at=self.started_at, stopped_at="",
                              heartbeat_at=self.started_at)
            self._thread = threading.Thread(
                target=self._loop, name="imperium-ordonnanceur",
                daemon=True)
            self._thread.start()
            return True

    def stop(self, timeout: float = 10.0) -> bool:
        """Arrêt propre : signal + join borné. True si le fil est mort."""
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(max(0.1, float(timeout)))
            alive = thread.is_alive()
        else:
            alive = False
        if not alive:
            self._thread = None
            self._write_state(stopped_at=iso(self._clock()))
        return not alive

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()
        return False
