"""Modules métier d'IMPERIUM OS v1.0.

Départements, registre des décisions impériales, archives documentaires et
personnel impérial. CRUD complet, permissions vérifiées côté serveur,
chaque écriture journalisée dans l'audit. Les noms des six départements
historiques restent « à retrouver » : rien n'est inventé ici.
"""
from __future__ import annotations

from datetime import date

from .db import Database, iso, utcnow
from .identity import IdentityError, User

STATUSES = ("VALIDÉ", "EN COURS", "PROPOSÉ", "À VÉRIFIER", "ARCHIVÉ")
DEPARTMENT_STATUSES = ("À retrouver", "En organisation", "Actif", "Archivé")
PERSONNEL_STATUSES = ("Actif", "Suspendu", "Archivé")
RANKS = ("Grand Chancelier", "Directeur impérial", "Vice-directeur",
         "Préfet de service", "Commandant d'unité", "Agent impérial")
# Les 12 catégories des archives impériales (~/workspace/empire/archives/).
ARCHIVE_CATEGORIES = (
    "01 — Histoire impériale",
    "02 — Constitution",
    "03 — Institutions",
    "04 — Administration",
    "05 — Personnalités",
    "06 — Dynasties et succession",
    "07 — Décisions impériales",
    "08 — Projets informatiques",
    "09 — Archives",
    "10 — Rapports",
    "11 — Documents confidentiels",
    "12 — Éléments à valider",
)
CONFIDENTIAL_CATEGORY = "11 — Documents confidentiels"



def _like(query: str) -> str:
    """Motif LIKE littéral : %, _ et antislash de la requête ne sont pas des jokers."""
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"

def _clean(value, limit: int) -> str:
    """Texte borné ; un type inattendu (JSON API) est converti, pas planté."""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return value.strip()[:limit]


class ModuleError(IdentityError):
    """Erreur métier affichable des modules."""


class EmpireService:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _require(actor: User, permission: str) -> None:
        if not actor.can(permission):
            raise ModuleError("Votre rôle ne vous autorise pas cette action.")

    # -- départements ----------------------------------------------------------
    def list_departments(self, actor: User):
        self._require(actor, "departments.view")
        return self.db.query(
            "SELECT d.*, (SELECT COUNT(*) FROM personnel p"
            " WHERE p.department_id = d.id AND p.status = 'Actif') AS effectif"
            " FROM departments d ORDER BY d.position")

    def get_department(self, actor: User, department_id: int):
        self._require(actor, "departments.view")
        return self.db.query_one("SELECT * FROM departments WHERE id = ?",
                                 (department_id,))

    def update_department(self, actor: User, department_id: int, name: str,
                          director: str, description: str, status: str,
                          ip: str = ""):
        """Renommage réservé à l'EMPEREUR (les noms historiques sont à retrouver)."""
        self._require(actor, "departments.manage")
        current = self.get_department(actor, department_id)
        if current is None:
            raise ModuleError("Département introuvable.")
        name = _clean(name, 120)
        if not name:
            raise ModuleError("Le nom du département est requis.")
        if status not in DEPARTMENT_STATUSES:
            raise ModuleError("Statut de département inconnu.")
        self.db.execute(
            "UPDATE departments SET name = ?, director = ?, description = ?,"
            " status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (name, _clean(director, 120), _clean(description, 4000), status,
             iso(utcnow()), actor.username, department_id))
        self.db.audit("departement.modifie", actor.id, actor.username,
                      f"Département {current['position']} mis à jour : {name} "
                      f"(statut {status}).", ip)
        return self.get_department(actor, department_id)

    # -- décisions impériales --------------------------------------------------
    def list_decisions(self, actor: User, status: str = ""):
        self._require(actor, "decisions.view")
        if status in STATUSES:
            return self.db.query(
                "SELECT * FROM decisions WHERE deleted_at IS NULL AND status = ?"
                " ORDER BY decision_date DESC, id DESC", (status,))
        return self.db.query(
            "SELECT * FROM decisions WHERE deleted_at IS NULL ORDER BY decision_date DESC, id DESC")

    def get_decision(self, actor: User, decision_id: int):
        self._require(actor, "decisions.view")
        return self.db.query_one(
            "SELECT * FROM decisions WHERE id = ? AND deleted_at IS NULL",
            (decision_id,))

    def _decision_fields(self, title, decision_date, body, status, author):
        title = _clean(title, 200)
        if not title:
            raise ModuleError("Le titre de la décision est requis.")
        if status not in STATUSES:
            raise ModuleError("Statut inconnu (VALIDÉ, EN COURS, PROPOSÉ, "
                              "À VÉRIFIER, ARCHIVÉ).")
        decision_date = _clean(decision_date, 10) or date.today().isoformat()
        try:
            date.fromisoformat(decision_date)
        except ValueError as exc:
            raise ModuleError("Date invalide (format AAAA-MM-JJ).") from exc
        return title, decision_date, _clean(body, 20000), status, _clean(author, 120)

    def create_decision(self, actor: User, title: str, decision_date: str,
                        body: str, status: str, author: str, ip: str = ""):
        self._require(actor, "decisions.manage")
        fields = self._decision_fields(title, decision_date, body, status, author)
        now = iso(utcnow())
        decision_id = self.db.execute(
            "INSERT INTO decisions(title, decision_date, body, status, author,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*fields, now, actor.username, now, actor.username))
        self.db.audit("decision.creee", actor.id, actor.username,
                      f"Décision « {fields[0]} » créée (statut {fields[3]}).", ip)
        return self.get_decision(actor, decision_id)

    def update_decision(self, actor: User, decision_id: int, title: str,
                        decision_date: str, body: str, status: str,
                        author: str, ip: str = ""):
        self._require(actor, "decisions.manage")
        if self.get_decision(actor, decision_id) is None:
            raise ModuleError("Décision introuvable.")
        fields = self._decision_fields(title, decision_date, body, status, author)
        self.db.execute(
            "UPDATE decisions SET title = ?, decision_date = ?, body = ?,"
            " status = ?, author = ?, updated_at = ?, updated_by = ?"
            " WHERE id = ?",
            (*fields, iso(utcnow()), actor.username, decision_id))
        self.db.audit("decision.modifiee", actor.id, actor.username,
                      f"Décision « {fields[0]} » modifiée (statut {fields[3]}).", ip)
        return self.get_decision(actor, decision_id)

    def delete_decision(self, actor: User, decision_id: int, ip: str = ""):
        self._require(actor, "decisions.manage")
        current = self.get_decision(actor, decision_id)
        if current is None:
            raise ModuleError("Décision introuvable.")
        self.db.execute("DELETE FROM decisions WHERE id = ?", (decision_id,))
        self.db.audit("decision.supprimee", actor.id, actor.username,
                      f"Décision « {current['title']} » supprimée du registre.", ip)

    # -- archives documentaires --------------------------------------------------
    def _visible_category_clause(self, actor: User) -> tuple[str, tuple]:
        if actor.can("archives.confidential"):
            return "", ()
        return " AND category != ?", (CONFIDENTIAL_CATEGORY,)

    def list_documents(self, actor: User, category: str = "", query: str = ""):
        self._require(actor, "archives.view")
        clause, params = self._visible_category_clause(actor)
        sql = "SELECT * FROM documents WHERE deleted_at IS NULL" + clause
        args = list(params)
        if category in ARCHIVE_CATEGORIES:
            sql += " AND category = ?"
            args.append(category)
        if query.strip():
            sql += " AND (title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\')"
            like = _like(query.strip())
            args.extend([like, like])
        return self.db.query(sql + " ORDER BY updated_at DESC, id DESC",
                             tuple(args))

    def get_document(self, actor: User, document_id: int):
        self._require(actor, "archives.view")
        clause, params = self._visible_category_clause(actor)
        return self.db.query_one(
            "SELECT * FROM documents WHERE id = ? AND deleted_at IS NULL"
            + clause, (document_id, *params))

    def _document_fields(self, actor, title, category, status, content):
        title = _clean(title, 200)
        if not title:
            raise ModuleError("Le titre du document est requis.")
        if category not in ARCHIVE_CATEGORIES:
            raise ModuleError("Catégorie d'archive inconnue.")
        if category == CONFIDENTIAL_CATEGORY and not actor.can("archives.confidential"):
            raise ModuleError("Les documents confidentiels sont réservés.")
        if status not in STATUSES:
            raise ModuleError("Statut inconnu.")
        return title, category, status, _clean(content, 100000)

    def create_document(self, actor: User, title: str, category: str,
                        status: str, content: str, ip: str = ""):
        self._require(actor, "archives.manage")
        fields = self._document_fields(actor, title, category, status, content)
        now = iso(utcnow())
        document_id = self.db.execute(
            "INSERT INTO documents(title, category, status, content, created_at,"
            " created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (*fields, now, actor.username, now, actor.username))
        self.db.audit("archive.creee", actor.id, actor.username,
                      f"Document « {fields[0]} » archivé ({fields[1]}, {fields[2]}).", ip)
        return self.get_document(actor, document_id)

    def update_document(self, actor: User, document_id: int, title: str,
                        category: str, status: str, content: str, ip: str = ""):
        self._require(actor, "archives.manage")
        if self.get_document(actor, document_id) is None:
            raise ModuleError("Document introuvable.")
        fields = self._document_fields(actor, title, category, status, content)
        self.db.execute(
            "UPDATE documents SET title = ?, category = ?, status = ?,"
            " content = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (*fields, iso(utcnow()), actor.username, document_id))
        self.db.audit("archive.modifiee", actor.id, actor.username,
                      f"Document « {fields[0]} » modifié ({fields[1]}, {fields[2]}).", ip)
        return self.get_document(actor, document_id)

    def delete_document(self, actor: User, document_id: int, ip: str = ""):
        self._require(actor, "archives.manage")
        current = self.get_document(actor, document_id)
        if current is None:
            raise ModuleError("Document introuvable.")
        self.db.execute("DELETE FROM documents WHERE id = ?", (document_id,))
        self.db.audit("archive.supprimee", actor.id, actor.username,
                      f"Document « {current['title']} » supprimé des archives.", ip)

    # -- personnel impérial ------------------------------------------------------
    def list_personnel(self, actor: User):
        self._require(actor, "personnel.view")
        return self.db.query(
            "SELECT p.*, d.name AS department_name FROM personnel p"
            " LEFT JOIN departments d ON d.id = p.department_id"
            " ORDER BY CASE p.rank"
            "  WHEN 'Grand Chancelier' THEN 0 WHEN 'Directeur impérial' THEN 1"
            "  WHEN 'Vice-directeur' THEN 2 WHEN 'Préfet de service' THEN 3"
            "  WHEN 'Commandant d''unité' THEN 4 ELSE 5 END, p.name")

    def get_person(self, actor: User, person_id: int):
        self._require(actor, "personnel.view")
        return self.db.query_one(
            "SELECT p.*, d.name AS department_name FROM personnel p"
            " LEFT JOIN departments d ON d.id = p.department_id WHERE p.id = ?",
            (person_id,))

    def grand_chancellor(self, actor: User):
        """Titulaire actif du poste de Grand Chancelier, ou None si vacant."""
        self._require(actor, "personnel.view")
        return self.db.query_one(
            "SELECT * FROM personnel WHERE rank = 'Grand Chancelier'"
            " AND status = 'Actif' ORDER BY id LIMIT 1")

    def _personnel_fields(self, actor, person_id, name, function,
                          department_id, rank, status, notes):
        name = _clean(name, 160)
        if not name:
            raise ModuleError("Le nom est requis.")
        if rank not in RANKS:
            raise ModuleError("Rang inconnu dans la hiérarchie impériale.")
        if status not in PERSONNEL_STATUSES:
            raise ModuleError("Statut de personnel inconnu.")
        dept_id = None
        if department_id not in (None, "", 0, "0"):
            try:
                dept_id = int(department_id)
            except (TypeError, ValueError) as exc:
                raise ModuleError("Département invalide.") from exc
            if self.get_department(actor, dept_id) is None:
                raise ModuleError("Département introuvable.")
        if rank == "Grand Chancelier" and status == "Actif":
            occupant = self.grand_chancellor(actor)
            if occupant is not None and occupant["id"] != person_id:
                raise ModuleError(
                    "Le poste de Grand Chancelier est déjà occupé par "
                    f"{occupant['name']}. Archivez ou suspendez cette fiche d'abord.")
        return (name, _clean(function, 160), dept_id, rank, status,
                _clean(notes, 4000))

    def create_person(self, actor: User, name: str, function: str,
                      department_id, rank: str, status: str, notes: str,
                      ip: str = ""):
        self._require(actor, "personnel.manage")
        fields = self._personnel_fields(actor, None, name, function,
                                        department_id, rank, status, notes)
        now = iso(utcnow())
        person_id = self.db.execute(
            "INSERT INTO personnel(name, function, department_id, rank, status,"
            " notes, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*fields, now, actor.username, now, actor.username))
        self.db.audit("personnel.cree", actor.id, actor.username,
                      f"Fiche personnel créée : {fields[0]} ({fields[3]}, {fields[4]}).", ip)
        return self.get_person(actor, person_id)

    def update_person(self, actor: User, person_id: int, name: str,
                      function: str, department_id, rank: str, status: str,
                      notes: str, ip: str = ""):
        self._require(actor, "personnel.manage")
        if self.get_person(actor, person_id) is None:
            raise ModuleError("Fiche personnel introuvable.")
        fields = self._personnel_fields(actor, person_id, name, function,
                                        department_id, rank, status, notes)
        self.db.execute(
            "UPDATE personnel SET name = ?, function = ?, department_id = ?,"
            " rank = ?, status = ?, notes = ?, updated_at = ?, updated_by = ?"
            " WHERE id = ?",
            (*fields, iso(utcnow()), actor.username, person_id))
        self.db.audit("personnel.modifie", actor.id, actor.username,
                      f"Fiche personnel modifiée : {fields[0]} ({fields[3]}, {fields[4]}).", ip)
        return self.get_person(actor, person_id)

    def delete_person(self, actor: User, person_id: int, ip: str = ""):
        self._require(actor, "personnel.manage")
        current = self.get_person(actor, person_id)
        if current is None:
            raise ModuleError("Fiche personnel introuvable.")
        self.db.execute("DELETE FROM personnel WHERE id = ?", (person_id,))
        self.db.audit("personnel.supprime", actor.id, actor.username,
                      f"Fiche personnel supprimée : {current['name']} "
                      f"({current['rank']}).", ip)

    # -- recherche globale ---------------------------------------------------------
    def search(self, actor: User, query: str) -> dict:
        self._require(actor, "search.view")
        query = (query or "").strip()
        empty = {"decisions": [], "documents": [], "personnel": [],
                 "departments": []}
        if len(query) < 2:
            return empty
        like = _like(query)
        clause, params = self._visible_category_clause(actor)
        return {
            "decisions": self.db.query(
                "SELECT * FROM decisions WHERE deleted_at IS NULL AND (title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\'"
                " OR author LIKE ? ESCAPE '\\') ORDER BY decision_date DESC LIMIT 25",
                (like, like, like)),
            "documents": self.db.query(
                "SELECT * FROM documents WHERE deleted_at IS NULL AND (title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\')"
                + clause + " ORDER BY updated_at DESC LIMIT 25",
                (like, like, *params)),
            "personnel": self.db.query(
                "SELECT p.*, d.name AS department_name FROM personnel p"
                " LEFT JOIN departments d ON d.id = p.department_id"
                " WHERE p.name LIKE ? ESCAPE '\\' OR p.function LIKE ? ESCAPE '\\' OR p.rank LIKE ? ESCAPE '\\'"
                " ORDER BY p.name LIMIT 25", (like, like, like)),
            "departments": self.db.query(
                "SELECT * FROM departments WHERE name LIKE ? ESCAPE '\\' OR director LIKE ? ESCAPE '\\'"
                " OR description LIKE ? ESCAPE '\\' ORDER BY position LIMIT 25",
                (like, like, like)),
        }

    # -- compteurs (tableau de bord / NOVA CORE) -----------------------------------
    def stats(self, actor: User) -> dict:
        def count(sql, params=()):
            row = self.db.query_one(sql, params)
            return int(row["n"]) if row else 0

        clause, params = self._visible_category_clause(actor)
        chancellor = self.grand_chancellor(actor) if actor.can("personnel.view") else None
        return {
            "departements": count("SELECT COUNT(*) AS n FROM departments"),
            "departements_a_retrouver": count(
                "SELECT COUNT(*) AS n FROM departments WHERE status = 'À retrouver'"),
            "decisions": count("SELECT COUNT(*) AS n FROM decisions WHERE deleted_at IS NULL"),
            "decisions_validees": count(
                "SELECT COUNT(*) AS n FROM decisions WHERE deleted_at IS NULL AND status = 'VALIDÉ'"),
            "decisions_a_verifier": count(
                "SELECT COUNT(*) AS n FROM decisions WHERE deleted_at IS NULL AND status = 'À VÉRIFIER'"),
            "documents": count(
                "SELECT COUNT(*) AS n FROM documents WHERE deleted_at IS NULL" + clause, params),
            "personnel_actif": count(
                "SELECT COUNT(*) AS n FROM personnel WHERE status = 'Actif'"),
            "grand_chancelier": chancellor["name"] if chancellor else None,
        }
