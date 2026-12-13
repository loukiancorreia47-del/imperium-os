"""Données et logique pure des scènes 3D d'IMPERIUM OS (module 3D).

En résumé, pour un lecteur non technique : ce fichier
prépare les chiffres et les formes des scènes 3D (globe,
hiérarchie, règnes, relief) à partir des tables réelles.
Il ne dessine rien lui-même et n'invente aucun lieu ni fait.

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
Chaque scène porte un bloc ``perf`` mesuré côté serveur (temps de
génération, estimation de sommets, budget ``MAX_VERTICES``).

Indicateur territorial (relief) : les territoires n'ont aucun lien en
base vers le personnel, les décisions ou l'audit ; rien ne leur est donc
attribué. Le relief juxtapose, étiquetés comme *indicateur d'activité*
et non comme géographie : les prismes territoires (hauteur neutre,
couleur = alerte réelle), un prisme par département (hauteur dérivée du
personnel actif réellement rattaché et du directeur nommé) et les
compteurs globaux du site (décisions, activité d'audit si la permission
``audit.view`` est détenue), valeurs brutes toujours affichées.

Visualisation des données : économie (soldes réels des comptes, trésor
inclus), maintenance (criticité ordinale réelle des équipements,
interventions ouvertes), activité (événements d'audit par jour, 30
jours, jours sans événement à zéro). Sections sans permission ou sans
donnée : état vide honnête, aucun chiffre inventé.
"""
from __future__ import annotations

import math
import time
from datetime import datetime, timedelta, timezone

from .empire30 import GUARDIANS

# -- bornes -----------------------------------------------------------------
MAX_MARKERS = 64          # marqueurs du globe (capitale + départements + …)
MAX_TERRITORIES = 96      # prismes de la carte en relief
MAX_REIGNS = 150          # la chronologie impériale compte 150 règnes
MAX_LABEL_CHARS = 160
MAX_DETAIL_CHARS = 600
MAX_FACTS_CHARS = 1200
MAX_BARS = 96             # prismes d'une scène en barres (relief/données)
MAX_ECONOMY_BARS = 24     # comptes économie affichés
MAX_EQUIPMENT_BARS = 32   # équipements affichés (criticité d'abord)
ACTIVITY_DAYS = 30        # fenêtre audit par jour
MAX_TOUR_STEPS = 12
# Budget de sommets par scène, appliqué côté serveur (troncature des
# barres/points) et côté navigateur (views3d tronque les tampons).
# Un prisme = 30 sommets de triangles + 16 de lignes = 46.
MAX_VERTICES = 8192
VERTICES_PER_BAR = 46
# Seuil de génération côté serveur visé par les tests (ms, base locale).
GENERATION_BUDGET_MS = 1000.0

CRITICALITY_LEVELS = {"Basse": 1, "Normale": 2, "Haute": 3, "Critique": 4}

STATUSES = ("VALIDÉ", "EN COURS", "PROPOSÉ", "À VÉRIFIER", "ARCHIVÉ")

SYMBOLIC_NOTE = ("Positions symboliques : aucun lieu réel n'est affirmé. "
                 "La capitale reste à définir par Sa Majesté.")


class Empire3DError(ValueError):
    """Erreur métier affichable sans fuite d'information sensible."""


def _clean(value, limit=MAX_LABEL_CHARS):
    return str(value or "").strip()[:limit]


def _safe_int(value, default=0, low=None, high=None):
    """Entier borné sans lever : texte/None/booléen/NaN -> défaut.

    Les tables peuvent contenir du texte dans une colonne INTEGER
    (affinité SQLite, import) : la génération 3D ne doit jamais
    planter (500) sur une donnée sale, elle retombe sur un défaut
    honnête et borné.
    """
    if isinstance(value, bool):
        return default
    try:
        number = int(float(value)) if isinstance(value, str) \
            and value.strip() else int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if low is not None:
        number = max(low, number)
    if high is not None:
        number = min(high, number)
    return number


def _finite_float(value, default=0.0, low=-1e15, high=1e15):
    """Flottant fini borné : inf/NaN/texte -> défaut (JSON sûr)."""
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number):
        return default
    return max(low, min(high, number))


def _position_key(row):
    """Clé de tri tolérante aux positions texte/NULL (pas de TypeError)."""
    return (_safe_int(_row_get(row, "position", 99), 99),
            _clean(_row_get(row, "name")))


def _unique_ids(items):
    """Suffixe les id dupliqués (positions/id répétés en base) pour
    que sélection clavier/clic et liste texte restent sans ambiguïté.
    Les id déjà uniques sont inchangés."""
    # POURQUOI réserver tous les id d'origine d'abord : avec
    # [« a », « a », « a-2 »], suffixer le deuxième « a » en
    # « a-2 » recréait un doublon avec le troisième. Un suffixe
    # n'est donc choisi que s'il ne collisionne ni avec un id
    # d'origine ni avec un id déjà attribué ; les id uniques
    # d'origine restent inchangés.
    bases = [str(item.get("id", "element"))[:120] or "element"
             for item in items]
    taken = set(bases)
    seen = set()
    for item, base in zip(items, bases):
        if base not in seen:
            seen.add(base)
            item["id"] = base
            continue
        suffix = 2
        while f"{base}-{suffix}" in taken:
            suffix += 1
        item["id"] = f"{base}-{suffix}"
        taken.add(item["id"])
        seen.add(item["id"])
    return items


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
    count = _safe_int(count, 0, 0, MAX_MARKERS)
    radius = _finite_float(radius, 1.0, 0.0, 10.0)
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
    total = _safe_int(total, MAX_REIGNS, 1, MAX_REIGNS)
    number = _safe_int(number, 1, 1, total)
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
    count = _safe_int(count, 1, 1, MAX_TERRITORIES)
    index = _safe_int(index, 0, 0, count - 1)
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
            "href": "/territories",
        })
    else:
        markers.append({
            "id": "capitale", "kind": "capitale",
            "label": "Capitale — à définir",
            "detail": "Aucune capitale enregistrée dans les territoires : "
                      "nom et emplacement à décider par Sa Majesté.",
            "status": "À définir", "defined": False,
            "href": "/territories",
        })
    for dept in sorted(departments, key=_position_key):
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
            "href": "/departments",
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
            "href": "/territories",
        })
    truncated = max(0, len(markers) - MAX_MARKERS)
    markers = _unique_ids(markers[:MAX_MARKERS])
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
    departments = sorted(list(departments or []), key=_position_key)
    nodes = [{
        "id": "empereur", "kind": "empereur",
        "label": _clean(emperor_label)
                 or "Sa Majesté Impériale, le 150e Empereur",
        "detail": "Autorité suprême : trois pouvoirs réunis, "
                  "soumis à rien ni personne (arbitrage du 2026-12-12).",
        "x": 0.0, "y": 2.6, "z": 0.0, "size": 3.2, "href": "/throne",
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
        "x": -1.9, "y": 1.35, "z": 0.0, "size": 2.4, "href": "/personnel",
    })
    nodes.append({
        "id": "7874", "kind": "ordinateur",
        "label": "Ordinateur Impérial 7874",
        "detail": "Intelligence centrale de l'Empire : coordonne les "
                  "Unités et les six Gardiens, tient les archives et "
                  "rend compte à Sa Majesté. Peut refuser un ordre du "
                  "Chancelier contraire aux décisions impériales.",
        "x": 1.9, "y": 1.35, "z": 0.0, "size": 2.4, "href": "/guardians",
    })
    edges = [
        {"from": "empereur", "to": "chancelier", "kind": "autorite"},
        {"from": "empereur", "to": "7874", "kind": "autorite"},
        {"from": "chancelier", "to": "7874", "kind": "cooperation"},
    ]
    # Six départements sous le Chancelier (arc avant, z positif).
    by_position = {}
    for dept in departments:
        position = _safe_int(_row_get(dept, "position", 0), 0)
        if position:
            by_position[position] = dept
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
            "href": "/departments",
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
            "href": "/guardians",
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
        number = _safe_int(_row_get(row, "number", 0), 0)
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
            "href": "/chronology",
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
            "alerting": bool(alert), "href": "/territories",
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


# ------------------------------------------------- indicateur d'activité
ACTIVITY_LABEL = ("Indicateur d'activité — pas une géographie : les "
                  "hauteurs mesurent l'activité réelle enregistrée sur "
                  "le site, jamais un relief, une superficie ou une "
                  "population.")
ACTIVITY_FORMULA = ("Hauteur d'activité ∝ log(1 + valeur), normalisée "
                    "sur le maximum affiché ; la valeur brute réelle est "
                    "dans le détail de chaque prisme. Département : "
                    "personnel actif rattaché + 1 si un directeur est "
                    "nommé. Décisions et audit : compteurs globaux du "
                    "site, non ventilés (aucun lien en base vers un "
                    "département ou un territoire). Territoires : hauteur "
                    "neutre, couleur = alerte réelle enregistrée.")


def _activity_height(value, maximum):
    """Hauteur log-normalisée bornée [0.3, 3.2] ; 0 reste visible."""
    value = max(0.0, _finite_float(value, 0.0, 0.0, 1e12))
    maximum = _finite_float(maximum, 0.0, 0.0, 1e12)
    if maximum <= 0:
        return 0.3
    return round(0.3 + 2.9 * math.log1p(value) / math.log1p(maximum), 4)


def relief_with_activity(territories, departments, personnel_by_department,
                         decisions=None, audit_recent=None,
                         personnel_total=None):
    """Relief = territoires (neutres) + activité réelle étiquetée.

    ``personnel_by_department`` : {department_id: personnel actif}.
    ``decisions`` : dict {total, validees, a_verifier} ou None si la
    permission manque (compteur alors absent, jamais estimé).
    ``audit_recent`` : nombre d'événements d'audit sur 30 jours, ou
    None sans ``audit.view``.
    """
    base = relief_bars(territories)
    bars = list(base["bars"])
    for bar in bars:
        bar["group"] = "territoire"
        bar["value"] = None
        bar["color_key"] = ("alert" if bar["alerting"] else
                            "capital" if bar["label"].lower().startswith(
                                "capitale") else "territory")
    personnel_by_department = personnel_by_department or {}
    activity = []
    for dept in sorted(list(departments or []), key=_position_key):
        dept_id = _row_get(dept, "id", None)
        staff = _safe_int(personnel_by_department.get(dept_id, 0), 0,
                          0, 10 ** 9)
        director = _clean(_row_get(dept, "director"))
        value = staff + (1 if director else 0)
        name = _clean(_row_get(dept, "name")) \
            or "Département — nom à retrouver"
        status = _clean(_row_get(dept, "status"), 60) or "À retrouver"
        activity.append({
            "id": f"activite-departement-{_row_get(dept, 'position', dept_id)}",
            "label": name, "kind": "Activité du département",
            "group": "departement", "status": status,
            "value": value, "staff": staff,
            "detail": (f"{staff} personnel actif rattaché en base ; "
                       + (f"directeur nommé : {director}."
                          if director else
                          "aucun directeur nommé enregistré.")
                       + f" Statut : {status}."),
            "color_key": ("unknown" if status == "À retrouver"
                          or "à retrouver" in name.lower()
                          else "active" if staff else "idle"),
            "alert": "", "alerting": False,
            "governor": director or "Directeur à nommer / à retrouver",
            "href": "/departments",
        })
    if decisions is not None:
        activity.append({
            "id": "activite-decisions-validees",
            "label": "Décisions VALIDÉES (site entier)",
            "kind": "Compteur global", "group": "global",
            "status": "VALIDÉ", "value": _safe_int(decisions.get("validees", 0), 0, 0, 10 ** 9),
            "detail": (f"{_safe_int(decisions.get('validees', 0), 0, 0, 10 ** 9)} décision(s) "
                       f"VALIDÉE(s) sur {_safe_int(decisions.get('total', 0), 0, 0, 10 ** 9)} "
                       "au registre (table decisions, hors corbeille). "
                       "Compteur global, non ventilé par territoire."),
            "color_key": "active", "alert": "", "alerting": False,
            "governor": "", "href": "/decisions",
        })
        activity.append({
            "id": "activite-decisions-a-verifier",
            "label": "Décisions À VÉRIFIER (site entier)",
            "kind": "Compteur global", "group": "global",
            "status": "À VÉRIFIER",
            "value": _safe_int(decisions.get("a_verifier", 0), 0, 0, 10 ** 9),
            "detail": (f"{_safe_int(decisions.get('a_verifier', 0), 0, 0, 10 ** 9)} décision(s) "
                       "en attente de vérification au registre. "
                       "Compteur global, non ventilé par territoire."),
            "color_key": "unknown", "alert": "", "alerting": False,
            "governor": "", "href": "/decisions",
        })
    if audit_recent is not None:
        activity.append({
            "id": "activite-audit-30j",
            "label": f"Activité d'audit ({ACTIVITY_DAYS} jours)",
            "kind": "Compteur global", "group": "global",
            "status": "Audit", "value": _safe_int(audit_recent, 0, 0, 10 ** 9),
            "detail": (f"{_safe_int(audit_recent, 0, 0, 10 ** 9)} événement(s) au journal "
                       f"d'audit sur les {ACTIVITY_DAYS} derniers jours "
                       "(table audit_log). Compteur global du site."),
            "color_key": "territory", "alert": "", "alerting": False,
            "governor": "", "href": "/audit",
        })
    maximum = max((bar["value"] for bar in activity), default=0)
    for bar in activity:
        bar["height"] = _activity_height(bar["value"], maximum)
    bars.extend(activity)
    truncated = base["truncated"] + max(0, len(bars) - MAX_BARS)
    bars = _unique_ids(bars[:MAX_BARS])
    for index, bar in enumerate(bars):
        bar.update(grid_position(index, len(bars)))
        bar.setdefault("y", 0.0)
    return {
        "bars": bars, "truncated": truncated,
        "sufficient": base["sufficient"],
        "height_note": ("Hauteur neutre pour les territoires (aucun "
                        "indicateur ne leur est rattaché en base) ; "
                        "hauteur d'activité réelle pour les départements "
                        "et les compteurs globaux. " + ACTIVITY_FORMULA),
        "note": SYMBOLIC_NOTE,
        "activity_label": ACTIVITY_LABEL,
        "activity": {
            "departments": len(departments or []),
            "personnel_actif": (None if personnel_total is None else
                                _safe_int(personnel_total, 0, 0)),
            "decisions": (None if decisions is None else {
                key: _safe_int(decisions.get(key, 0), 0, 0, 10 ** 9)
                for key in ("total", "validees", "a_verifier")}),
            "audit_30j": (None if audit_recent is None else
                          _safe_int(audit_recent, 0, 0, 10 ** 9)),
            "maximum": _safe_int(maximum, 0, 0, 10 ** 9),
        },
    }


# --------------------------------------------------- visualisation données
def _bar_height(value, maximum, floor=0.18, ceiling=3.2):
    value = abs(_finite_float(value, 0.0))
    maximum = _finite_float(maximum, 0.0, 0.0)
    if maximum <= 0:
        return floor
    return round(floor + (ceiling - floor) * value / maximum, 4)


def economy_bars(accounts):
    """Soldes réels des comptes (trésor inclus), négatifs sous le plan.

    ``accounts`` : lignes {id, name, kind, balance, entries}. Hauteur ∝
    |solde| normalisée ; un solde nul donne un prisme minimal étiqueté,
    jamais une valeur inventée.
    """
    rows = list(accounts or [])
    truncated = max(0, len(rows) - MAX_ECONOMY_BARS)
    rows = rows[:MAX_ECONOMY_BARS]
    maximum = max((abs(_finite_float(_row_get(r, "balance", 0), 0.0))
                   for r in rows), default=0.0)
    bars = []
    for row in rows:
        raw_balance = _row_get(row, "balance", 0)
        balance = round(_finite_float(raw_balance, 0.0), 2)
        non_finite = isinstance(raw_balance, float) \
            and not math.isfinite(raw_balance)
        entries = _safe_int(_row_get(row, "entries", 0), 0, 0, 10 ** 9)
        height = _bar_height(balance, maximum)
        bars.append({
            "id": f"economie-{_row_get(row, 'id', len(bars) + 1)}",
            "label": _clean(_row_get(row, "name")) or "Compte sans nom",
            "kind": _clean(_row_get(row, "kind"), 60) or "Budget",
            "group": "economie", "value": balance,
            "status": _clean(_row_get(row, "kind"), 60) or "Budget",
            "detail": (("Solde non fini en base (inf/NaN) : affiché à "
                        "zéro, à corriger dans l'économie. "
                        if non_finite else
                        f"Solde réel : {balance:+.2f} ")
                       + f"({entries} écriture(s) en base, table "
                       "economy_entries)."),
            "height": height,
            "y": round(-height, 4) if balance < 0 else 0.0,
            "color_key": ("negative" if balance < 0 else
                          "capital" if _clean(_row_get(row, "kind"), 60)
                          == "Trésor" else "active" if balance else "idle"),
            "alert": "", "alerting": balance < 0, "governor": "",
            "href": "/economy",
        })
    total = round(_finite_float(sum(bar["value"] for bar in bars), 0.0), 2)
    return {"bars": _unique_ids(bars), "truncated": truncated, "total": total,
            "empty": not bars}


def maintenance_bars(equipment, open_interventions=None):
    """Équipements : hauteur = criticité ordinale réelle (1 à 4).

    ``open_interventions`` : {equipment_id: interventions ouvertes}.
    Couleur = statut réel (panne, maintenance, service, à vérifier).
    """
    rows = list(equipment or [])
    truncated = max(0, len(rows) - MAX_EQUIPMENT_BARS)
    rows = rows[:MAX_EQUIPMENT_BARS]
    open_interventions = open_interventions or {}
    colors = {"En panne": "alert", "En maintenance": "capital",
              "En service": "active", "Arrêté": "unknown"}
    bars = []
    for row in rows:
        criticality = _clean(_row_get(row, "criticality"), 60) or "Normale"
        level = CRITICALITY_LEVELS.get(criticality, 2)
        status = _clean(_row_get(row, "status"), 60) or "À vérifier"
        opened = _safe_int(
            open_interventions.get(_row_get(row, "id"), 0), 0, 0, 10 ** 9)
        code = _clean(_row_get(row, "code"), 80)
        location = _clean(_row_get(row, "location"))
        next_service = _clean(_row_get(row, "next_service"), 20)
        bars.append({
            "id": f"equipement-{_row_get(row, 'id', len(bars) + 1)}",
            "label": _clean(_row_get(row, "name")) or "Équipement sans nom",
            "kind": "Équipement", "group": "maintenance", "value": level,
            "status": status,
            "detail": (f"Criticité {criticality} (niveau {level}/4), "
                       f"statut {status}"
                       + (f", code {code}" if code else "")
                       + (f", lieu {location}" if location else "")
                       + (f", prochaine maintenance {next_service}"
                          if next_service else
                          ", aucune échéance de maintenance enregistrée")
                       + f" ; {opened} intervention(s) ouverte(s)."),
            "height": round(0.3 + 0.725 * level, 4), "y": 0.0,
            "color_key": colors.get(status, "idle"),
            "alert": "En panne" if status == "En panne" else "",
            "alerting": status == "En panne", "governor": "",
            "href": "/maintenance",
        })
    return {"bars": _unique_ids(bars), "truncated": truncated,
            "empty": not bars,
            "en_panne": sum(1 for b in bars if b["alerting"])}


def audit_day_bars(days):
    """Événements d'audit par jour ; ``days`` : [(date_iso, compte), …].

    Les jours à zéro fournis par l'appelant sont de vraies absences
    d'événement, affichées en prismes minimaux étiquetés.
    """
    rows = list(days or [])[-ACTIVITY_DAYS:]
    maximum = max((_safe_int(count, 0, 0, 10 ** 9)
                   for _, count in rows), default=0)
    bars = []
    for day, count in rows:
        count = _safe_int(count, 0, 0, 10 ** 9)
        bars.append({
            "id": f"audit-{_clean(day, 20)}",
            "label": f"Audit du {_clean(day, 20)}",
            "kind": "Activité d'audit", "group": "activite",
            "value": count, "status": "Audit",
            "detail": (f"{count} événement(s) au journal d'audit ce "
                       "jour-là (table audit_log, jour UTC)."),
            "height": _bar_height(count, maximum), "y": 0.0,
            "color_key": "territory" if count else "idle",
            "alert": "", "alerting": False, "governor": "",
            "href": "/audit",
        })
    return {"bars": _unique_ids(bars), "truncated": 0, "empty": not bars,
            "total": sum(bar["value"] for bar in bars),
            "maximum": maximum}


def data_visualization(economy, maintenance, activity):
    """Assemble les trois groupes en rangées 3D bornées.

    Chaque groupe peut être None (permission absente) : la section est
    alors ``available: False`` sans aucune barre ni chiffre.
    """
    groups = (("economie", economy, -2.6), ("maintenance", maintenance, 0.0),
              ("activite", activity, 2.6))
    bars, sections = [], {}
    for name, group, z in groups:
        if group is None:
            sections[name] = {"available": False, "empty": True,
                              "count": 0, "truncated": 0}
            continue
        group_bars = list(group.get("bars", []))
        spacing = 0.46 if name == "activite" else 0.72
        for index, bar in enumerate(group_bars):
            bar = dict(bar)
            bar["x"] = round((index - (len(group_bars) - 1) / 2.0)
                             * spacing, 4)
            bar["z"] = z
            bars.append(bar)
        sections[name] = {
            "available": True, "empty": bool(group.get("empty")),
            "count": len(group_bars),
            "truncated": _safe_int(group.get("truncated", 0), 0, 0),
            "total": group.get("total"), "en_panne": group.get("en_panne"),
        }
    truncated = max(0, len(bars) - MAX_BARS)
    bars = _unique_ids(bars[:MAX_BARS])
    return {"bars": bars, "sections": sections, "truncated": truncated,
            "note": ("Barres WebGL maison depuis les tables réelles : "
                     "soldes économie, criticité des équipements, "
                     "événements d'audit par jour. Hauteurs normalisées "
                     "par groupe ; valeurs brutes dans chaque détail.")}


# ---------------------------------------------------------- visite guidée
def guided_tour(summary, validated_reigns, departments, capital_label,
                chancellor_name=None):
    """Parcours scénarisé fondé uniquement sur les données fournies.

    Aucun nom, lieu ou fait n'est ajouté : capitale « à définir » et
    départements « à retrouver » sont dits tels quels, seuls les règnes
    au statut VALIDÉ transmis par l'appelant sont cités.
    """
    summary = summary or {}
    validated = list(validated_reigns or [])[:12]
    departments = list(departments or [])
    to_find = [d for d in departments
               if _clean(_row_get(d, "status"), 60) == "À retrouver"
               or "à retrouver" in _clean(_row_get(d, "name")).lower()]
    capital = _clean(capital_label) or "Capitale — à définir"
    capital_defined = not capital.lower().startswith("capitale — à définir")
    reigns_text = (
        f"{summary.get('reigns_validated', 0)} règne(s) au statut VALIDÉ "
        f"sur {summary.get('reigns_documented', 0)} fiche(s) ; le reste "
        "est À VÉRIFIER et n'est pas raconté comme un fait.")
    if validated:
        reigns_text += " Règnes validés cités : " + ", ".join(
            f"{_row_get(r, 'number')}e — {_clean(_row_get(r, 'name'))}"
            for r in validated) + "."
    steps = [
        {"id": "etape-capitale", "title": "La capitale",
         "scene": "globe", "href": "/3d/globe", "status": "À définir"
         if not capital_defined else "Enregistrée",
         "body": (f"Capitale enregistrée : {capital}."
                  if capital_defined else
                  "La capitale reste « à définir » : aucun nom ni "
                  "emplacement n'est inventé, la décision appartient à "
                  "Sa Majesté. Le marqueur du globe est symbolique.")},
        {"id": "etape-departements", "title": "Les six départements",
         "scene": "hierarchie", "href": "/3d/hierarchie",
         "status": "À retrouver" if to_find else "Enregistrés",
         "body": (f"{len(departments)} département(s) enregistré(s), "
                  f"dont {len(to_find)} au nom ou aux attributions "
                  "« à retrouver » dans les archives. Aucun nom de "
                  "remplacement n'est proposé comme un fait.")},
        {"id": "etape-hierarchie", "title": "La chaîne de commandement",
         "scene": "hierarchie", "href": "/3d/hierarchie",
         "status": "Vacant" if not chancellor_name else "Occupé",
         "body": ("Sa Majesté au sommet ; le Grand Chancelier coordonne "
                  "les départements, l'Ordinateur Impérial 7874 dirige "
                  "les six Gardiens. "
                  + (f"Grand Chancelier en fonction : {chancellor_name}."
                     if chancellor_name else
                     "Le poste de Grand Chancelier est vacant : aucun "
                     "titulaire actif au personnel."))},
        {"id": "etape-regnes", "title": "Les 150 règnes",
         "scene": "regnes", "href": "/3d/regnes", "status": "Chronologie",
         "body": reigns_text},
        {"id": "etape-territoires", "title": "Territoires et activité",
         "scene": "relief", "href": "/3d/relief", "status": "Indicateur",
         "body": (f"{summary.get('territories', 0)} territoire(s) "
                  "enregistré(s). Le relief est un indicateur d'activité "
                  "réelle du site — personnel, décisions, audit — pas "
                  "une géographie : aucune frontière n'est affirmée.")},
        {"id": "etape-donnees", "title": "Économie, maintenance, activité",
         "scene": "donnees", "href": "/3d/donnees", "status": "Données",
         "body": ("Soldes des comptes et du trésor, criticité des "
                  "équipements, événements d'audit par jour : des "
                  "barres issues des tables réelles, avec états vides "
                  "honnêtes quand rien n'est enregistré.")},
        {"id": "etape-trone", "title": "La salle du trône",
         "scene": "trone", "href": "/3d/trone", "status": "Spectacle",
         "body": ("Décor symbolique étiqueté spectacle ; seuls les "
                  "écrans affichent des compteurs réels. Fin de la "
                  "visite, Votre Majesté : capitale à définir et "
                  "départements à retrouver restent vos décisions "
                  "ouvertes.")},
    ]
    steps = steps[:MAX_TOUR_STEPS]
    for index, step in enumerate(steps):
        angle = (index - (len(steps) - 1) / 2.0) * 0.42
        step["x"] = round(math.sin(angle) * 3.4, 4)
        step["y"] = round(-1.2 + index * 0.42, 4)
        step["z"] = round(math.cos(angle) * 1.6 - 1.6, 4)
        step["order"] = index + 1
    return {"steps": steps,
            "note": ("Visite guidée fondée sur les données réelles : "
                     "règnes validés cités, départements « à retrouver », "
                     "capitale « à définir » — rien n'est inventé. "
                     "Avancement manuel uniquement, aucune lecture "
                     "automatique.")}


# ------------------------------------------------------------- performance
def estimate_vertices(data):
    """Estimation bornée des sommets d'une scène (documentée, pas un
    compteur GPU) : prisme 46, point/marqueur 1, arête 2, écrans du
    trône assimilés à des prismes, décor fixe plafonné à 2048."""
    data = data if isinstance(data, dict) else {}
    def _len(key):
        value = data.get(key, [])
        return len(value) if isinstance(value, (list, tuple)) else 0
    vertices = 0
    vertices += _len("bars") * VERTICES_PER_BAR
    vertices += _len("markers")
    vertices += _len("points")
    vertices += _len("nodes")
    vertices += _len("edges") * 2
    vertices += _len("steps")
    vertices += _len("screens") * VERTICES_PER_BAR
    if data.get("markers"):
        vertices += 36 * 11 * 2 + 18 * 24 * 2  # grille du globe
    if data.get("screens"):
        vertices += 2048  # piliers, sol, trône (constantes views3d)
    return min(vertices, MAX_VERTICES)


# ---------------------------------------------------------------- service
class Empire3DService:
    """Lecture seule, permissions vérifiées comme les autres services.

    Permissions réutilisées (aucune nouvelle à créer) :
    globe/relief ``territories.view``, hiérarchie ``guardians.view``,
    règnes ``chronology.view``, salle du trône ``throne.view``,
    visite ``territories.view`` + ``chronology.view`` +
    ``guardians.view``, données ``economy.view`` à l'entrée puis
    ``maintenance.view`` / ``audit.view`` par section (section absente
    sans la permission, jamais de chiffre divulgué). Les compteurs
    personnel/décisions/audit du relief suivent la même règle.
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

    def _column_exists(self, table, column):
        if not self._table_exists(table):
            return False
        try:
            rows = self.db.query(f"PRAGMA table_info({table})")
        except Exception:
            return False
        return any(_row_get(r, "name") == column for r in rows)

    @staticmethod
    def _with_perf(data, started):
        data["perf"] = {
            "generation_ms": round((time.perf_counter() - started) * 1000, 2),
            "estimated_vertices": estimate_vertices(data),
            "vertex_budget": MAX_VERTICES,
            "generation_budget_ms": GENERATION_BUDGET_MS,
        }
        return data

    def _departments(self):
        return self._rows(
            "departments",
            "SELECT * FROM departments ORDER BY position LIMIT 32")

    def _territories(self):
        return self._rows(
            "territories",
            "SELECT * FROM territories ORDER BY kind, name LIMIT ?",
            (MAX_TERRITORIES + MAX_MARKERS,))

    def _count_rows(self, table, where="", params=()):
        # POURQUOI interpolation : un nom de table ne peut pas être
        # un paramètre SQL « ? ». Appelants internes uniquement,
        # avec des noms de tables écrits en dur dans ce fichier ;
        # les valeurs, elles, passent toujours par ``params``.
        rows = self._rows(
            table, f"SELECT COUNT(*) AS n FROM {table}{where}", params)
        return _safe_int(_row_get(rows[0], "n", 0), 0, 0) if rows else 0

    def hub_summary(self, user):
        """Compteurs réels du centre 3D, sans aucune écriture."""
        self._require(user, "territories.view")
        return {
            "departments": self._count_rows("departments"),
            "territories": self._count_rows("territories"),
            "reigns_documented": self._count_rows("reigns"),
            "reigns_validated": self._count_rows(
                "reigns", " WHERE status = ?", ("VALIDÉ",)),
            "chancellor_vacant": self._chancellor() is None,
        }

    def globe_data(self, user):
        """Marqueurs symboliques du globe, depuis départements et territoires."""
        self._require(user, "territories.view")
        started = time.perf_counter()
        return self._with_perf(
            globe_markers(self._departments(), self._territories()), started)

    def _chancellor(self):
        rows = self._rows(
            "personnel",
            "SELECT * FROM personnel WHERE rank = 'Grand Chancelier' "
            "AND status = 'Actif' ORDER BY id LIMIT 1")
        return rows[0] if rows else None

    def hierarchy_data(self, user):
        """Graphe de la hiérarchie impériale, depuis les tables réelles."""
        self._require(user, "guardians.view")
        started = time.perf_counter()
        emperor_label = ""
        rows = self._rows(
            "users",
            "SELECT display_name FROM users WHERE role = 'EMPEREUR' "
            "AND is_active = 1 ORDER BY id LIMIT 1")
        if rows and _clean(_row_get(rows[0], "display_name")):
            emperor_label = ("Sa Majesté Impériale, le 150e Empereur — "
                             + _clean(_row_get(rows[0], "display_name")))
        return self._with_perf(
            hierarchy_graph(self._departments(), self._chancellor(),
                            emperor_label), started)

    def reigns_data(self, user):
        """Hélice des règnes documentés, statuts réels seulement."""
        self._require(user, "chronology.view")
        started = time.perf_counter()
        rows = self._rows(
            "reigns",
            "SELECT * FROM reigns ORDER BY number LIMIT ?", (MAX_REIGNS,))
        return self._with_perf(reign_helix(rows), started)

    def _personnel_by_department(self):
        rows = self._rows(
            "personnel",
            "SELECT department_id, COUNT(*) AS n FROM personnel "
            "WHERE status = 'Actif' AND department_id IS NOT NULL "
            "GROUP BY department_id")
        return {_row_get(r, "department_id"):
                _safe_int(_row_get(r, "n", 0), 0, 0) for r in rows}

    def _decision_counts(self):
        where = (" WHERE deleted_at IS NULL"
                 if self._column_exists("decisions", "deleted_at") else "")
        rows = self._rows(
            "decisions",
            f"SELECT status, COUNT(*) AS n FROM decisions{where} "
            "GROUP BY status")
        counts = {_row_get(r, "status"):
                  _safe_int(_row_get(r, "n", 0), 0, 0) for r in rows}
        return {"total": sum(counts.values()),
                "validees": counts.get("VALIDÉ", 0),
                "a_verifier": counts.get("À VÉRIFIER", 0)}

    def _audit_recent_count(self):
        cutoff = (datetime.now(timezone.utc)
                  - timedelta(days=ACTIVITY_DAYS)).isoformat()
        rows = self._rows(
            "audit_log",
            "SELECT COUNT(*) AS n FROM audit_log WHERE created_at >= ?",
            (cutoff,))
        return _safe_int(_row_get(rows[0], "n", 0), 0, 0) if rows else 0

    def relief_data(self, user):
        """Territoires neutres + indicateur d'activité réel étiqueté.

        Personnel/décisions/audit ne sont comptés que si l'utilisateur
        détient la permission de lecture correspondante.
        """
        self._require(user, "territories.view")
        started = time.perf_counter()
        personnel = (self._personnel_by_department()
                     if user.can("personnel.view") else {})
        personnel_total = None
        if user.can("personnel.view"):
            rows = self._rows(
                "personnel",
                "SELECT COUNT(*) AS n FROM personnel "
                "WHERE status = 'Actif'")
            personnel_total = (_safe_int(_row_get(rows[0], "n", 0), 0, 0)
                               if rows else 0)
        decisions = (self._decision_counts()
                     if user.can("decisions.view") else None)
        audit_recent = (self._audit_recent_count()
                        if user.can("audit.view") else None)
        data = relief_with_activity(
            self._territories(), self._departments(), personnel,
            decisions, audit_recent, personnel_total)
        return self._with_perf(data, started)

    def tour_data(self, user):
        """Visite guidée 3D, composée des seules données réelles visibles."""
        self._require(user, "territories.view")
        self._require(user, "chronology.view")
        self._require(user, "guardians.view")
        started = time.perf_counter()
        summary = self.hub_summary(user)
        validated = self._rows(
            "reigns",
            "SELECT number, name FROM reigns WHERE status = 'VALIDÉ' "
            "ORDER BY number LIMIT 12")
        capital = next((t for t in self._territories()
                        if _clean(_row_get(t, "kind"), 60) == "Capitale"),
                       None)
        chancellor = self._chancellor()
        data = guided_tour(
            summary, validated, self._departments(),
            _clean(_row_get(capital, "name")) if capital else "",
            _clean(_row_get(chancellor, "name")) if chancellor else None)
        return self._with_perf(data, started)

    def data_data(self, user):
        """Économie / maintenance / activité, section par permission."""
        self._require(user, "economy.view")
        started = time.perf_counter()
        accounts = self._rows(
            "economy_accounts",
            "SELECT a.id, a.name, a.kind, "
            "COALESCE(SUM(e.amount), 0) AS balance, COUNT(e.id) AS entries "
            "FROM economy_accounts a "
            "LEFT JOIN economy_entries e ON e.account_id = a.id "
            "GROUP BY a.id ORDER BY a.id LIMIT ?",
            (MAX_ECONOMY_BARS + 1,))
        economy = economy_bars(accounts)
        total_rows = self._rows(
            "economy_accounts", "SELECT COUNT(*) AS n FROM economy_accounts")
        if total_rows:
            economy["truncated"] = max(
                0, _safe_int(_row_get(total_rows[0], "n", 0), 0, 0)
                - MAX_ECONOMY_BARS)
        maintenance = None
        if user.can("maintenance.view"):
            equipment = self._rows(
                "equipment",
                "SELECT * FROM equipment ORDER BY CASE criticality "
                "WHEN 'Critique' THEN 0 WHEN 'Haute' THEN 1 "
                "WHEN 'Normale' THEN 2 ELSE 3 END, name LIMIT ?",
                (MAX_EQUIPMENT_BARS + 1,))
            open_rows = self._rows(
                "interventions",
                "SELECT equipment_id, COUNT(*) AS n FROM interventions "
                "WHERE status IN ('Planifiée', 'En cours') "
                "GROUP BY equipment_id")
            maintenance = maintenance_bars(
                equipment,
                {_row_get(r, "equipment_id"):
                 _safe_int(_row_get(r, "n", 0), 0, 0)
                 for r in open_rows})
            total_rows = self._rows(
                "equipment", "SELECT COUNT(*) AS n FROM equipment")
            if total_rows:
                maintenance["truncated"] = max(
                    0, _safe_int(_row_get(total_rows[0], "n", 0), 0, 0)
                    - MAX_EQUIPMENT_BARS)
        activity = None
        if user.can("audit.view"):
            today = datetime.now(timezone.utc).date()
            first = today - timedelta(days=ACTIVITY_DAYS - 1)
            rows = self._rows(
                "audit_log",
                "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS n "
                "FROM audit_log WHERE substr(created_at, 1, 10) >= ? "
                "GROUP BY day ORDER BY day",
                (first.isoformat(),))
            by_day = {_row_get(r, "day"):
                      _safe_int(_row_get(r, "n", 0), 0, 0) for r in rows}
            activity = audit_day_bars([
                ((first + timedelta(days=offset)).isoformat(),
                 by_day.get((first + timedelta(days=offset)).isoformat(), 0))
                for offset in range(ACTIVITY_DAYS)])
        return self._with_perf(
            data_visualization(economy, maintenance, activity), started)

    def throne_data(self, user):
        """Compteurs réels pour les écrans symboliques de la salle."""
        self._require(user, "throne.view")
        started = time.perf_counter()
        reigns_total = self._count_rows("reigns")
        reigns_validated = self._count_rows(
            "reigns", " WHERE status = ?", ("VALIDÉ",))
        territories = self._territories()
        territories_total = self._count_rows("territories")
        capital = next((t for t in territories
                        if _clean(_row_get(t, "kind"), 60) == "Capitale"),
                       None)
        screens = [
            {"id": "ecran-regnes", "label": "Chronologie des règnes",
             "href": "/chronology",
             "detail": (f"{reigns_total} fiche(s) de règne sur 150, dont "
                        f"{reigns_validated} "
                        "au statut VALIDÉ (table reigns).")},
            {"id": "ecran-departements", "label": "Départements impériaux",
             "href": "/departments",
             "detail": (f"{self._count_rows('departments')} département(s) "
                        "enregistré(s) (table departments).")},
            {"id": "ecran-territoires", "label": "Territoires",
             "href": "/territories",
             "detail": (f"{territories_total} territoire(s) enregistré(s) ; "
                        "capitale : "
                        + (_clean(_row_get(capital, 'name'))
                           if capital else "à définir")
                        + " (table territories).")},
            {"id": "ecran-chancelier", "label": "Grand Chancelier",
             "href": "/personnel",
             "detail": ("Poste vacant : aucun titulaire actif au "
                        "personnel." if self._chancellor() is None else
                        "Poste occupé par "
                        + _clean(_row_get(self._chancellor(), "name"))
                        + " (table personnel).")},
            {"id": "ecran-7874", "label": "Ordinateur Impérial 7874",
             "href": "/guardians",
             "detail": ("En ligne. Six Gardiens coordonnés : "
                        + ", ".join(name for _, name, _, _ in GUARDIANS)
                        + ".")},
        ]
        return self._with_perf({"screens": screens,
                "note": ("Salle symbolique : décor de spectacle, aucune "
                         "donnée fictive — seuls les compteurs des "
                         "écrans viennent des tables réelles.")}, started)
