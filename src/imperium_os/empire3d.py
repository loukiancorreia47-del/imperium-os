"""Données et logique pure des scènes 3D d'IMPERIUM OS (module 3D).

Aucun rendu ici : ce module lit les tables réelles (``departments``,
``territories``, ``reigns``, ``personnel``, ``users``) et produit des
structures JSON-sérialisables, bornées, que ``views3d`` injecte dans le
WebGL/canvas écrit à la main. Python bibliothèque standard uniquement,
aucune ressource externe, aucune écriture en base.

Honnêteté des données (règle impériale permanente) :
- aucun lieu réel n'est inventé : les positions sur le globe et sur la
  carte en relief sont *symboliques* (répartition déterministe) et
  étiquetées comme telles dans chaque structure produite ;
- la capitale reste « à définir » tant que la table ``territories``
  ne contient pas autre chose que l'emplacement semé par défaut ;
- les règnes absents ou non documentés sont ``À VÉRIFIER``, jamais
  complétés par invention ; seuls les statuts réels de la table
  ``reigns`` distinguent les faits validés ;
- le poste de Grand Chancelier est vacant ou occupé selon la table
  ``personnel`` (rang ``Grand Chancelier``, statut ``Actif``) ;
- la salle du trône est un spectacle étiqueté : seuls les compteurs
  affichés sur ses écrans symboliques viennent des tables réelles.

Bornes (performance) : marqueurs, territoires et textes sont plafonnés
ci-dessous ; la géométrie fine (sphère, piliers…) est construite côté
navigateur avec des constantes bornées documentées dans ``views3d``.
"""
from __future__ import annotations

import math

from .empire30 import GUARDIANS

# -- bornes -----------------------------------------------------------------
MAX_MARKERS = 64          # marqueurs du globe (capitale + départements + …)
MAX_TERRITORIES = 96      # prismes de la carte en relief
MAX_REIGNS = 150          # la chronologie impériale compte 150 règnes
MAX_LABEL_CHARS = 160
MAX_DETAIL_CHARS = 600
MAX_FACTS_CHARS = 1200

STATUSES = ("VALIDÉ", "EN COURS", "PROPOSÉ", "À VÉRIFIER", "ARCHIVÉ")

SYMBOLIC_NOTE = ("Positions symboliques : aucun lieu réel n'est affirmé. "
                 "La capitale reste à définir par Sa Majesté.")


class Empire3DError(ValueError):
    """Erreur métier affichable sans fuite d'information sensible."""


def _clean(value, limit=MAX_LABEL_CHARS):
    return str(value or "").strip()[:limit]


def _row_get(row, key, default=""):
    """Lit une clé d'un dict ou d'une sqlite3.Row, sans lever."""
    if row is None:
        return default
    try:
        value = row[key]
    except (KeyError, IndexError, TypeError):
        return default
    return default if value is None else value


# --------------------------------------------------------------- géométrie
def symbolic_sphere_positions(count, radius=1.0):
    """``count`` positions déterministes sur une sphère (spirale de
    Fibonacci). Purement symboliques : elles ne désignent aucun lieu.

    Retourne une liste de dicts {x, y, z, lat, lon} bornée à
    ``MAX_MARKERS`` entrées ; ``count`` <= 0 donne une liste vide.
    """
    count = max(0, min(int(count or 0), MAX_MARKERS))
    positions = []
    golden = math.pi * (3.0 - math.sqrt(5.0))
    for index in range(count):
        # y réparti uniformément de +1 (pôle) à -1, sans toucher les pôles.
        y = 1.0 - (index + 0.5) * 2.0 / count
        ring = math.sqrt(max(0.0, 1.0 - y * y))
        theta = golden * index
        x = math.cos(theta) * ring
        z = math.sin(theta) * ring
        positions.append({
            "x": round(x * radius, 4), "y": round(y * radius, 4),
            "z": round(z * radius, 4),
            "lat": round(math.degrees(math.asin(max(-1.0, min(1.0, y)))), 1),
            "lon": round(math.degrees(math.atan2(z, x)), 1),
        })
    return positions


def helix_position(number, total=MAX_REIGNS):
    """Position d'un règne sur l'hélice chronologique (1..150).

    Trois tours complets, montée régulière : le 1er règne est en bas,
    le 150e (actuel) au sommet. Déterministe et borné.
    """
    total = max(1, min(int(total or MAX_REIGNS), MAX_REIGNS))
    number = max(1, min(int(number or 1), total))
    fraction = (number - 1) / max(1, total - 1)
    angle = fraction * math.pi * 6.0  # trois tours
    radius = 1.35
    return {
        "x": round(math.cos(angle) * radius, 4),
        "y": round(-1.9 + fraction * 3.8, 4),
        "z": round(math.sin(angle) * radius, 4),
    }


def grid_position(index, count):
    """Position (x, z) d'un prisme territorial sur une grille symbolique."""
    count = max(1, min(int(count or 1), MAX_TERRITORIES))
    index = max(0, min(int(index or 0), count - 1))
    columns = max(1, math.ceil(math.sqrt(count)))
    rows = max(1, math.ceil(count / columns))
    column, row = index % columns, index // columns
    spacing = 1.15
    return {
        "x": round((column - (columns - 1) / 2.0) * spacing, 4),
        "z": round((row - (rows - 1) / 2.0) * spacing, 4),
    }


# ------------------------------------------------------------------ globe
def globe_markers(departments, territories):
    """Marqueurs du globe depuis les lignes réelles des deux tables.

    Ordre : capitale (territoire de kind « Capitale », sinon marqueur
    honnête « à définir »), départements par position, autres
    territoires. Plafonné à ``MAX_MARKERS`` ; le surplus est compté
    dans ``truncated`` plutôt que silencieusement perdu.
    """
    departments = list(departments or [])
    territories = list(territories or [])
    capital = next((t for t in territories
                    if _clean(_row_get(t, "kind"), 60) == "Capitale"), None)
    markers = []
    if capital is not None:
        name = _clean(_row_get(capital, "name")) or "Capitale — à définir"
        markers.append({
            "id": "capitale", "kind": "capitale", "label": name,
            "detail": _clean(_row_get(capital, "notes"), MAX_DETAIL_CHARS)
                      or "Nom et emplacement à décider par Sa Majesté : "
                         "rien n'est inventé.",
            "status": _clean(_row_get(capital, "status"), 60) or "À définir",
            "defined": not name.lower().startswith("capitale — à définir"),
        })
    else:
        markers.append({
            "id": "capitale", "kind": "capitale",
            "label": "Capitale — à définir",
            "detail": "Aucune capitale enregistrée dans les territoires : "
                      "nom et emplacement à décider par Sa Majesté.",
            "status": "À définir", "defined": False,
        })
    for dept in sorted(departments,
                       key=lambda d: (_row_get(d, "position", 99) or 99)):
        director = _clean(_row_get(dept, "director"))
        markers.append({
            "id": f"departement-{_row_get(dept, 'position', len(markers))}",
            "kind": "departement",
            "label": _clean(_row_get(dept, "name"))
                     or "Département — nom à retrouver",
            "detail": _clean(_row_get(dept, "description"),
                             MAX_DETAIL_CHARS)
                      or "Attributions à retrouver dans les archives.",
            "status": _clean(_row_get(dept, "status"), 60) or "À retrouver",
            "director": director or "Directeur à nommer / à retrouver",
        })
    for territory in territories:
        if territory is capital:
            continue
        governor = _clean(_row_get(territory, "governor"))
        markers.append({
            "id": f"territoire-{_row_get(territory, 'id', len(markers))}",
            "kind": "territoire",
            "label": _clean(_row_get(territory, "name"))
                     or "Territoire sans nom enregistré",
            "detail": _clean(_row_get(territory, "notes"), MAX_DETAIL_CHARS)
                      or _clean(_row_get(territory, "kind"), 60),
            "status": _clean(_row_get(territory, "status"), 60) or "À définir",
            "governor": governor or "Gouverneur non enregistré",
            "alert": _clean(_row_get(territory, "alert"), MAX_DETAIL_CHARS),
        })
    truncated = max(0, len(markers) - MAX_MARKERS)
    markers = markers[:MAX_MARKERS]
    for marker, position in zip(markers,
                                symbolic_sphere_positions(len(markers),
                                                          radius=1.04)):
        marker.update(position)
        marker["symbolic"] = True
    return {"markers": markers, "truncated": truncated,
            "note": SYMBOLIC_NOTE}


# ------------------------------------------------------------- hiérarchie
def hierarchy_graph(departments, chancellor=None, emperor_label=""):
    """Graphe 3D de la hiérarchie impériale validée.

    Chaîne : Empereur → Grand Chancelier (coordonne les six
    départements) et Empereur → Ordinateur Impérial 7874 (dirige les
    six Gardiens) ; coopération Chancelier ↔ 7874 en arête distincte.
    ``chancellor`` : ligne personnel du titulaire actif, ou None si le
    poste est vacant (état honnête, jamais un nom inventé).
    """
    departments = sorted(list(departments or []),
                         key=lambda d: (_row_get(d, "position", 99) or 99))
    nodes = [{
        "id": "empereur", "kind": "empereur",
        "label": _clean(emperor_label)
                 or "Sa Majesté Impériale, le 150e Empereur",
        "detail": "Autorité suprême : trois pouvoirs réunis, "
                  "soumis à rien ni personne (arbitrage du 2026-12-12).",
        "x": 0.0, "y": 2.6, "z": 0.0, "size": 3.2,
    }]
    if chancellor is not None and _clean(_row_get(chancellor, "name")):
        chancellor_label = "Grand Chancelier — " + _clean(
            _row_get(chancellor, "name"))
        chancellor_detail = (
            "Titulaire actif enregistré au personnel. Coordonne le "
            "gouvernement et les six départements ; régence après un an "
            "d'absence ou en cas de capture.")
        vacant = False
    else:
        chancellor_label = "Grand Chancelier — poste vacant"
        chancellor_detail = (
            "Aucun titulaire actif enregistré au personnel : poste "
            "vacant, en attente de nomination par Sa Majesté. Coordonne "
            "le gouvernement et les six départements ; régence après un "
            "an d'absence ou en cas de capture.")
        vacant = True
    nodes.append({
        "id": "chancelier", "kind": "chancelier", "label": chancellor_label,
        "detail": chancellor_detail, "vacant": vacant,
        "x": -1.9, "y": 1.35, "z": 0.0, "size": 2.4,
    })
    nodes.append({
        "id": "7874", "kind": "ordinateur",
        "label": "Ordinateur Impérial 7874",
        "detail": "Intelligence centrale de l'Empire : coordonne les "
                  "Unités et les six Gardiens, tient les archives et "
                  "rend compte à Sa Majesté. Peut refuser un ordre du "
                  "Chancelier contraire aux décisions impériales.",
        "x": 1.9, "y": 1.35, "z": 0.0, "size": 2.4,
    })
    edges = [
        {"from": "empereur", "to": "chancelier", "kind": "autorite"},
        {"from": "empereur", "to": "7874", "kind": "autorite"},
        {"from": "chancelier", "to": "7874", "kind": "cooperation"},
    ]
    # Six départements sous le Chancelier (arc avant, z positif).
    by_position = {}
    for dept in departments:
        try:
            by_position[int(_row_get(dept, "position", 0))] = dept
        except (TypeError, ValueError):
            continue
    for position in range(1, 7):
        dept = by_position.get(position)
        angle = math.radians(-62.5 + (position - 1) * 25.0)
        node_id = f"departement-{position}"
        if dept is not None:
            label = _clean(_row_get(dept, "name")) \
                or f"Département {position} — nom à retrouver"
            director = _clean(_row_get(dept, "director"))
            detail = (_clean(_row_get(dept, "description"),
                             MAX_DETAIL_CHARS)
                      or "Attributions à retrouver dans les archives.")
            detail += (" Directeur : " + director + "." if director
                       else " Directeur à nommer / à retrouver.")
            status = _clean(_row_get(dept, "status"), 60) or "À retrouver"
        else:
            label = f"Département {position} — nom à retrouver"
            detail = ("Aucune fiche enregistrée pour ce département : "
                      "nom et attributions à retrouver dans les archives.")
            status = "À retrouver"
        nodes.append({
            "id": node_id, "kind": "departement", "label": label,
            "detail": detail, "status": status,
            "x": round(-1.9 + math.sin(angle) * 1.9, 4), "y": -0.15,
            "z": round(math.cos(angle) * 1.15, 4), "size": 1.7,
        })
        edges.append({"from": "chancelier", "to": node_id,
                      "kind": "coordination"})
    # Six Gardiens sous 7874 (arc arrière, z négatif, symétrique).
    for index, (code, name, service, domain) in enumerate(GUARDIANS):
        angle = math.radians(-62.5 + index * 25.0)
        node_id = f"gardien-{code}"
        nodes.append({
            "id": node_id, "kind": "gardien",
            "label": f"{name} ({code})",
            "detail": f"{service}. {domain}",
            "x": round(1.9 + math.sin(angle) * 1.9, 4), "y": -0.15,
            "z": round(-math.cos(angle) * 1.15, 4), "size": 1.7,
        })
        edges.append({"from": "7874", "to": node_id,
                      "kind": "coordination"})
    return {"nodes": nodes, "edges": edges, "chancellor_vacant": vacant}


# ----------------------------------------------------------------- règnes
def reign_helix(reigns):
    """Les 150 règnes en hélice, depuis les lignes réelles de ``reigns``.

    Chaque numéro de 1 à 150 produit un point ; un numéro absent de la
    table devient un point « À VÉRIFIER » explicite (absent des
    archives), jamais un nom inventé. ``validated`` distingue les
    faits au statut VALIDÉ, mis en avant au rendu.
    """
    by_number = {}
    for row in reigns or []:
        try:
            number = int(_row_get(row, "number", 0))
        except (TypeError, ValueError):
            continue
        if 1 <= number <= MAX_REIGNS:
            by_number[number] = row
    points = []
    counts = {status: 0 for status in STATUSES}
    for number in range(1, MAX_REIGNS + 1):
        row = by_number.get(number)
        if row is None:
            name = f"{number}e Empereur — absent des archives"
            facts = ("Aucune fiche pour ce règne dans la table des "
                     "règnes : à compléter après validation impériale, "
                     "rien n'est inventé.")
            status = "À VÉRIFIER"
        else:
            name = _clean(_row_get(row, "name")) \
                or f"{number}e Empereur — nom à retrouver"
            facts = _clean(_row_get(row, "facts"), MAX_FACTS_CHARS) \
                or "Règne non documenté dans les archives retrouvées."
            status = _clean(_row_get(row, "status"), 60) or "À VÉRIFIER"
            if status not in STATUSES:
                status = "À VÉRIFIER"
        counts[status] += 1
        point = {
            "id": f"regne-{number}", "number": number, "label": name,
            "detail": facts, "status": status,
            "validated": status == "VALIDÉ",
            "current": number == MAX_REIGNS,
            "size": 2.6 if status == "VALIDÉ" else 1.4,
        }
        point.update(helix_position(number))
        points.append(point)
    return {"points": points, "counts": counts,
            "documented": len(by_number)}


# ----------------------------------------------------------------- relief
def relief_bars(territories):
    """Prismes symboliques des territoires réels.

    Aucun indicateur numérique fiable n'est relié aux territoires dans
    le schéma actuel : la hauteur est donc *neutre et étiquetée*
    (uniforme), et seule la couleur encode un fait réel — la présence
    d'une alerte enregistrée. ``sufficient`` dit honnêtement si la
    carte dépasse le seul emplacement « Capitale — à définir ».
    """
    rows = list(territories or [])
    truncated = max(0, len(rows) - MAX_TERRITORIES)
    rows = rows[:MAX_TERRITORIES]
    bars = []
    for index, row in enumerate(rows):
        alert = _clean(_row_get(row, "alert"), MAX_DETAIL_CHARS)
        bar = {
            "id": f"territoire-{_row_get(row, 'id', index + 1)}",
            "label": _clean(_row_get(row, "name"))
                     or "Territoire sans nom enregistré",
            "kind": _clean(_row_get(row, "kind"), 60)
                    or "Gouvernement national",
            "status": _clean(_row_get(row, "status"), 60) or "À définir",
            "governor": _clean(_row_get(row, "governor"))
                        or "Gouverneur non enregistré",
            "alert": alert,
            "detail": _clean(_row_get(row, "notes"), MAX_DETAIL_CHARS),
            "height": 1.0,  # neutre, étiquetée — voir "height_note"
            "alerting": bool(alert),
        }
        bar.update(grid_position(index, len(rows)))
        bars.append(bar)
    real = [b for b in bars
            if not b["label"].lower().startswith("capitale — à définir")]
    return {
        "bars": bars, "truncated": truncated,
        "sufficient": len(real) > 0,
        "height_note": ("Hauteur neutre et uniforme : aucun indicateur "
                        "numérique n'est relié aux territoires dans les "
                        "données actuelles, rien n'est inventé. La "
                        "couleur signale seulement une alerte réelle "
                        "enregistrée."),
        "note": SYMBOLIC_NOTE,
    }


# ---------------------------------------------------------------- service
class Empire3DService:
    """Lecture seule, permissions vérifiées comme les autres services.

    Permissions réutilisées (aucune nouvelle à créer) :
    globe/relief ``territories.view``, hiérarchie ``guardians.view``,
    règnes ``chronology.view``, salle du trône ``throne.view``.
    """

    def __init__(self, db):
        self.db = db

    def _require(self, user, permission):
        if user is None or not user.can(permission):
            raise Empire3DError(
                "Vous n'avez pas la permission requise pour cette vue 3D, "
                "Votre Majesté.")

    def _table_exists(self, name):
        try:
            row = self.db.query_one(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name = ?", (name,))
        except Exception:
            return False
        return row is not None

    def _rows(self, table, sql, params=()):
        if not self._table_exists(table):
            return []
        return self.db.query(sql, params)

    def _departments(self):
        return self._rows(
            "departments",
            "SELECT * FROM departments ORDER BY position LIMIT 32")

    def _territories(self):
        return self._rows(
            "territories",
            "SELECT * FROM territories ORDER BY kind, name LIMIT ?",
            (MAX_TERRITORIES + MAX_MARKERS,))

    def hub_summary(self, user):
        self._require(user, "territories.view")
        reigns = self._rows("reigns", "SELECT status FROM reigns")
        return {
            "departments": len(self._departments()),
            "territories": len(self._territories()),
            "reigns_documented": len(reigns),
            "reigns_validated": sum(
                1 for r in reigns if _row_get(r, "status") == "VALIDÉ"),
            "chancellor_vacant": self._chancellor() is None,
        }

    def globe_data(self, user):
        self._require(user, "territories.view")
        return globe_markers(self._departments(), self._territories())

    def _chancellor(self):
        rows = self._rows(
            "personnel",
            "SELECT * FROM personnel WHERE rank = 'Grand Chancelier' "
            "AND status = 'Actif' ORDER BY id LIMIT 1")
        return rows[0] if rows else None

    def hierarchy_data(self, user):
        self._require(user, "guardians.view")
        emperor_label = ""
        rows = self._rows(
            "users",
            "SELECT display_name FROM users WHERE role = 'EMPEREUR' "
            "AND is_active = 1 ORDER BY id LIMIT 1")
        if rows and _clean(_row_get(rows[0], "display_name")):
            emperor_label = ("Sa Majesté Impériale, le 150e Empereur — "
                             + _clean(_row_get(rows[0], "display_name")))
        return hierarchy_graph(self._departments(), self._chancellor(),
                               emperor_label)

    def reigns_data(self, user):
        self._require(user, "chronology.view")
        rows = self._rows(
            "reigns",
            "SELECT * FROM reigns ORDER BY number LIMIT ?", (MAX_REIGNS,))
        return reign_helix(rows)

    def relief_data(self, user):
        self._require(user, "territories.view")
        return relief_bars(self._territories())

    def throne_data(self, user):
        """Compteurs réels pour les écrans symboliques de la salle."""
        self._require(user, "throne.view")
        reigns = self._rows("reigns", "SELECT status FROM reigns")
        territories = self._territories()
        capital = next((t for t in territories
                        if _clean(_row_get(t, "kind"), 60) == "Capitale"),
                       None)
        screens = [
            {"id": "ecran-regnes", "label": "Chronologie des règnes",
             "detail": (f"{len(reigns)} fiche(s) de règne sur 150, dont "
                        f"{sum(1 for r in reigns if _row_get(r, 'status') == 'VALIDÉ')} "
                        "au statut VALIDÉ (table reigns).")},
            {"id": "ecran-departements", "label": "Départements impériaux",
             "detail": (f"{len(self._departments())} département(s) "
                        "enregistré(s) (table departments).")},
            {"id": "ecran-territoires", "label": "Territoires",
             "detail": (f"{len(territories)} territoire(s) enregistré(s) ; "
                        "capitale : "
                        + (_clean(_row_get(capital, 'name'))
                           if capital else "à définir")
                        + " (table territories).")},
            {"id": "ecran-chancelier", "label": "Grand Chancelier",
             "detail": ("Poste vacant : aucun titulaire actif au "
                        "personnel." if self._chancellor() is None else
                        "Poste occupé par "
                        + _clean(_row_get(self._chancellor(), "name"))
                        + " (table personnel).")},
            {"id": "ecran-7874", "label": "Ordinateur Impérial 7874",
             "detail": ("En ligne. Six Gardiens coordonnés : "
                        + ", ".join(name for _, name, _, _ in GUARDIANS)
                        + ".")},
        ]
        return {"screens": screens,
                "note": ("Salle symbolique : décor de spectacle, aucune "
                         "donnée fictive — seuls les compteurs des "
                         "écrans viennent des tables réelles.")}
