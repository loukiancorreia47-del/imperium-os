"""IMPERIUM OS V10 — Édition souveraine : les 50 nouveautés.

Sur ordre de Sa Majesté du 2026-12-14 au soir (« je veux que tu
rajoutes 50 nouveautés et des vraies fonctionnalités utiles et
fonctionnelles »), ce module ajoute la couche produit complète qui
manquait à la V10 initiale :

- **32 modules de vie réelle et d'Empire** (habitudes, journal,
  stock de pièces détachées, véhicule, abonnements, médiathèque,
  ambassades, trésor, distinctions…), chacun avec création,
  recherche, filtres, statuts, priorités, échéances, statistiques
  et export CSV — données **par compte**, jamais partagées sans
  le vouloir ;
- **outils spécialisés** : flashcards à révision espacée (Leitner),
  calculateurs industriels (MTBF/MTTR, TRS/OEE, électricité),
  convertisseur d'unités, générateur de mots de passe, QR code,
  horloge mondiale, minuteur de concentration, moniteur système
  réel, empreinte SHA-256 ;
- **vues d'ensemble** : tableau de bord graphique sur données
  réelles, calendrier unifié des échéances, matrice d'Eisenhower,
  kanban des projets, recherche globale V10, rapport hebdomadaire
  imprimable, statistiques par module ;
- **personnalisation** : 4 thèmes V10, taille de texte, mouvement
  réduit, contraste renforcé, widgets de la page d'accueil.

Schéma v14 additif (tables ``v101_*``), migration sans perte.
Python bibliothèque standard uniquement, aucune ressource externe,
aucune donnée inventée : les compteurs vides disent 0, les mesures
indisponibles disent « inconnu ».
"""
from __future__ import annotations

import csv
import hashlib
import io
import math
import os
import platform
import secrets
import shutil
import string
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .db import iso, utcnow

PERMISSIONS_V101 = {
    "EMPEREUR": frozenset({"v10.modules.use"}),
    "ADMINISTRATEUR": frozenset({"v10.modules.use"}),
    "AGENT": frozenset({"v10.modules.use"}),
}

SCHEMA_VERSION_101 = 14
MAX_TITLE = 200
MAX_NOTES = 4000
MAX_ITEMS_PAGE = 200

_SCHEMA_101 = """
CREATE TABLE IF NOT EXISTS v101_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    module TEXT NOT NULL,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    priority INTEGER NOT NULL DEFAULT 3,
    value_num REAL,
    due_date TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    done_at TEXT,
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_v101_owner_module
    ON v101_items(owner_id, module, deleted_at);
CREATE INDEX IF NOT EXISTS idx_v101_due
    ON v101_items(owner_id, due_date) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS v101_flashcards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    deck TEXT NOT NULL DEFAULT 'Général',
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    box INTEGER NOT NULL DEFAULT 1,
    reviews INTEGER NOT NULL DEFAULT 0,
    correct INTEGER NOT NULL DEFAULT 0,
    next_review TEXT NOT NULL,
    created_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_v101_cards_due
    ON v101_flashcards(owner_id, next_review) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS v101_prefs (
    owner_id INTEGER NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (owner_id, key)
);
CREATE TABLE IF NOT EXISTS v101_calculations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


class V101Error(Exception):
    """Erreur métier V10 Édition souveraine, affichable sans fuite."""


def ensure_schema(conn) -> None:
    """Crée les tables V10 Édition souveraine (schéma v14 additif).

    Idempotent, ne touche pas ``PRAGMA user_version`` (contrat des
    générations précédentes : db.py possède le numéro de schéma).
    """
    conn.executescript(_SCHEMA_101)


# ------------------------------------------------------------ modules
# Chaque module : titre, icône (sprite V8), description, libellé de
# la valeur numérique, statuts, catégories suggérées, unité.
def _mod(title, icon, desc, value_label, statuses, categories,
         unit=""):
    """Déclaration compacte d'un module V10 (voir MODULES)."""
    return {"title": title, "icon": icon, "desc": desc,
            "value_label": value_label, "statuses": tuple(statuses),
            "categories": tuple(categories), "unit": unit}


MODULES = {
    "habitudes": _mod(
        "Habitudes", "etoile",
        "Vos habitudes quotidiennes, cochées jour après jour, "
        "avec série en cours calculée sur vos vraies coches.",
        "Objectif par jour", ("À faire", "Fait", "Manqué"),
        ("Santé", "Sport", "Travail", "Esprit", "Maison")),
    "journal": _mod(
        "Journal quotidien", "journal",
        "Une entrée par jour : humeur, énergie, ce qui compte. "
        "Votre chronique personnelle, cherchable.",
        "Humeur /10", ("Écrit", "À relire"),
        ("Personnel", "Travail", "Empire", "Idées")),
    "inventaire": _mod(
        "Inventaire maison", "archives",
        "Ce que vous possédez, où c'est rangé, en quelle quantité.",
        "Quantité", ("En stock", "À racheter", "Prêté", "Jeté"),
        ("Cuisine", "Atelier", "Bureau", "Garage", "Autre")),
    "pieces-detachees": _mod(
        "Stock de pièces détachées", "maintenance",
        "Pièces, références, quantités et seuil d'alerte : le "
        "registre du maintenancier, prêt pour le BTS comme pour "
        "l'atelier.", "Quantité en stock",
        ("En stock", "Stock bas", "Commandé", "Épuisé"),
        ("Mécanique", "Électrique", "Pneumatique", "Hydraulique",
         "Consommable", "Outillage")),
    "outils": _mod(
        "Outils & prêts", "maintenance",
        "Vos outils, leur état, et à qui vous les avez prêtés.",
        "Valeur estimée (€)", ("Disponible", "Prêté", "En réparation",
                                "Perdu"),
        ("Main", "Électroportatif", "Mesure", "Jardin", "Auto")),
    "contacts": _mod(
        "Contacts personnels", "personnel",
        "Les personnes qui comptent, leurs coordonnées et vos notes.",
        "", ("Actif", "À rappeler", "Archivé"),
        ("Famille", "Amis", "Travail", "Services", "Empire")),
    "liens": _mod(
        "Liens & favoris web", "globe",
        "Vos liens utiles classés et cherchables, hors navigateur.",
        "", ("À lire", "Lu", "Favori", "Archivé"),
        ("Travail", "Technique", "Empire", "Loisirs", "Admin")),
    "mediatheque": _mod(
        "Médiathèque", "presentation",
        "Films, séries, livres et jeux : à découvrir, en cours, "
        "terminés, notés par vous.", "Note /10",
        ("À découvrir", "En cours", "Terminé", "Abandonné"),
        ("Film", "Série", "Livre", "Jeu", "Musique", "Podcast")),
    "sport": _mod(
        "Séances de sport", "concentration",
        "Chaque séance journalisée : durée, intensité, ressenti.",
        "Durée (min)", ("Fait", "Planifié", "Manqué"),
        ("Musculation", "Cardio", "Course", "Vélo", "Natation",
         "Autre"), unit="min"),
    "sommeil": _mod(
        "Sommeil", "ciel",
        "Heures dormies et qualité, nuit après nuit, avec moyenne "
        "réelle sur vos saisies.", "Heures dormies",
        ("Enregistré",), ("Nuit", "Sieste"), unit="h"),
    "hydratation": _mod(
        "Hydratation", "ciel",
        "Verres et litres du jour, sans harcèlement : vous saisissez, "
        "7874 compte.", "Litres", ("Enregistré",),
        ("Eau", "Autre"), unit="L"),
    "recettes": _mod(
        "Recettes", "notes",
        "Vos recettes, temps de préparation et notes de réussite.",
        "Temps (min)", ("À essayer", "Validée", "Favorite"),
        ("Plat", "Dessert", "Entrée", "Boisson", "Rapide"),
        unit="min"),
    "repas": _mod(
        "Planning des repas", "calendrier",
        "La semaine de repas planifiée, jour par jour.",
        "Personnes", ("Planifié", "Fait", "Reporté"),
        ("Déjeuner", "Dîner", "Petit-déjeuner")),
    "anniversaires": _mod(
        "Anniversaires & cadeaux", "etoile",
        "Dates à ne pas manquer et idées de cadeaux, avec échéance.",
        "Budget (€)", ("À préparer", "Prêt", "Offert"),
        ("Famille", "Amis", "Travail")),
    "voyages": _mod(
        "Voyages & checklists", "globe",
        "Destinations, préparatifs et listes à cocher avant départ.",
        "Budget (€)", ("Idée", "En préparation", "Réservé",
                        "Terminé"),
        ("Vacances", "Week-end", "Travail", "Famille")),
    "projets": _mod(
        "Projets personnels", "objectifs",
        "Vos projets en kanban : à faire, en cours, terminé. "
        "La vue tableau les déplace d'un clic.",
        "Avancement %", ("À faire", "En cours", "En pause",
                          "Terminé"),
        ("Perso", "Technique", "Empire", "Maison", "Études"),
        unit="%"),
    "idees": _mod(
        "Idées & brainstorm", "suggestions",
        "Toutes les idées, notées et triées avant qu'elles "
        "s'évaporent.", "Potentiel /10",
        ("Brute", "À creuser", "Validée", "Écartée"),
        ("Logiciel", "Empire", "Vie", "Travail", "Créatif")),
    "decisions-perso": _mod(
        "Décisions personnelles", "decisions",
        "Pour, contre, score de confiance, puis le verdict daté.",
        "Confiance /10", ("En réflexion", "Tranchée", "À revoir"),
        ("Vie", "Travail", "Argent", "Projets")),
    "apprentissages": _mod(
        "Apprentissages", "aide",
        "Cours, tutoriels et compétences en cours d'acquisition.",
        "Avancement %", ("À commencer", "En cours", "Terminé",
                          "En pause"),
        ("BTS", "Informatique", "Maintenance", "Langues", "Autre"),
        unit="%"),
    "ambassades": _mod(
        "Ambassades impériales", "globe",
        "Les représentations de l'Empire et l'état des relations.",
        "Relation /10", ("Ouverte", "En négociation", "Fermée"),
        ("Allié", "Neutre", "À surveiller")),
    "tresor": _mod(
        "Trésor impérial", "coffre",
        "Objets précieux de la Couronne, estimés et localisés.",
        "Valeur estimée", ("Au trésor", "Exposé", "Prêté",
                            "Restauration"),
        ("Joyaux", "Art", "Archives", "Reliques", "Monnaies")),
    "distinctions": _mod(
        "Distinctions & titres", "couronne",
        "Titres honorifiques décernés par Sa Majesté, datés et "
        "motivés.", "", ("Décernée", "Proposée", "Retirée"),
        ("Ordre impérial", "Médaille", "Titre", "Mention")),
    "ceremonies": _mod(
        "Cérémonies impériales", "couronne",
        "Cérémonies de la Cour : dates, lieux, préparatifs.",
        "Invités", ("Planifiée", "Confirmée", "Terminée",
                     "Annulée"),
        ("Cour", "Militaire", "Religieuse", "Populaire")),
    "regles-de-vie": _mod(
        "Règles de vie", "constitution",
        "Vos principes personnels, écrits et relus régulièrement.",
        "Importance /10", ("Active", "À revoir", "Abandonnée"),
        ("Santé", "Travail", "Relations", "Esprit", "Argent")),
    "vehicule": _mod(
        "Véhicule & entretien", "maintenance",
        "Kilométrage, révisions, pneus, contrôle technique : "
        "l'historique complet de votre voiture.",
        "Kilométrage", ("À faire", "Planifié", "Fait"),
        ("Révision", "Pneus", "Freins", "Contrôle technique",
         "Assurance", "Carburant"), unit="km"),
    "rendez-vous": _mod(
        "Rendez-vous", "calendrier",
        "Tous vos rendez-vous importants, avec rappel d'échéance "
        "dans le calendrier unifié.", "",
        ("Confirmé", "À confirmer", "Terminé", "Annulé"),
        ("Santé", "Travail", "Admin", "Perso", "Garage")),
    "administratif": _mod(
        "Administratif & échéances", "documents",
        "Contrats, assurances, papiers : ce qui expire et quand.",
        "Montant (€)", ("En cours", "À renouveler", "Terminé",
                         "Résilié"),
        ("Assurance", "Logement", "Banque", "Impôts", "Travail",
         "Santé")),
    "abonnements": _mod(
        "Abonnements", "automatisation",
        "Chaque abonnement, son coût et sa date de renouvellement. "
        "Le total mensuel est calculé, pas deviné.",
        "Coût mensuel (€)", ("Actif", "À résilier", "Résilié",
                              "Essai"),
        ("Streaming", "Logiciel", "Télécom", "Presse", "Sport",
         "Autre"), unit="€/mois"),
    "courses": _mod(
        "Liste de courses", "taches",
        "La liste du moment, cochée au fur et à mesure.",
        "Quantité", ("À acheter", "Acheté", "Reporté"),
        ("Alimentaire", "Maison", "Hygiène", "Bricolage")),
    "maison": _mod(
        "Tâches de la maison", "taches",
        "Ménage, réparations et bricolage, avec échéances.",
        "Durée estimée (min)", ("À faire", "En cours", "Fait",
                                 "Reporté"),
        ("Ménage", "Réparation", "Bricolage", "Extérieur",
         "Rangement"), unit="min"),
    "evenements": _mod(
        "Événements & comptes à rebours", "calendrier",
        "Les grandes dates à venir, avec jours restants calculés.",
        "", ("À venir", "Aujourd'hui", "Passé"),
        ("Perso", "Travail", "Empire", "Famille")),
    "concentration": _mod(
        "Sessions de concentration", "concentration",
        "Vos sessions de travail profond, minutées et journalisées.",
        "Durée (min)", ("Terminée", "Interrompue"),
        ("Code", "Études", "Écriture", "Admin", "Autre"),
        unit="min"),
    "routines": _mod(
        "Routines matin & soir", "etoile",
        "Vos rituels du matin et du soir, à cocher chaque jour "
        "pour démarrer et fermer la journée proprement.",
        "Durée (min)", ("À faire", "Fait", "Sauté"),
        ("Matin", "Soir", "Travail", "Sport"), unit="min"),
    "plan-journee": _mod(
        "Plan de journée", "calendrier",
        "Votre journée découpée en blocs : heure dans le détail, "
        "priorité, et coche quand c'est fait.",
        "Durée (min)", ("Planifié", "En cours", "Fait", "Reporté"),
        ("Travail", "Perso", "Maison", "Sport", "Repos"),
        unit="min"),
    "frigo": _mod(
        "Frigo & anti-gaspi", "inventaire",
        "Ce qu'il y a au frigo et au placard, avec dates de "
        "péremption : fini les aliments oubliés au fond.",
        "Quantité", ("En stock", "À consommer vite", "Consommé",
                      "Jeté"),
        ("Frigo", "Congélateur", "Placard", "Frais")),
    "plantes": _mod(
        "Plantes", "etoile",
        "Arrosage, rempotage et soins de vos plantes, avec "
        "prochaine échéance pour chacune.",
        "Arrosage tous les (jours)", ("En forme", "À arroser",
                                       "À rempoter", "Malade"),
        ("Intérieur", "Extérieur", "Potager", "Herbes")),
    "animaux": _mod(
        "Animaux", "etoile",
        "Soins, vétérinaire, vaccins et nourriture de vos animaux.",
        "Poids (kg)", ("En forme", "À surveiller", "Vétérinaire",
                        "Traitement"),
        ("Chien", "Chat", "Oiseau", "Poisson", "Autre"),
        unit="kg"),
    "colis": _mod(
        "Colis & livraisons", "boite-reception",
        "Commandes en cours, numéros de suivi et dates prévues.",
        "Montant (€)", ("Commandé", "Expédié", "En livraison",
                         "Reçu", "Retourné"),
        ("Achat", "Cadeau", "Travail", "Retour")),
    "factures": _mod(
        "Factures à payer", "documents",
        "Factures et prélèvements à venir, avec échéance pour ne "
        "jamais payer en retard.", "Montant (€)",
        ("À payer", "Payée", "En retard", "Contestée"),
        ("Logement", "Énergie", "Télécom", "Assurance", "Impôts",
         "Autre")),
    "horaires-travail": _mod(
        "Horaires de travail", "calendrier",
        "Vos journées de travail, équipes et heures, semaine par "
        "semaine.", "Heures", ("Planifié", "Fait", "Congé",
                               "Récupération"),
        ("Journée", "Équipe matin", "Équipe après-midi", "Nuit",
         "Astreinte"), unit="h"),
    "conges": _mod(
        "Congés & RTT", "calendrier",
        "Jours posés, jours restants que vous saisissez, et "
        "prochaines vacances en vue.", "Jours",
        ("Posé", "Validé", "Pris", "Refusé"),
        ("Congés payés", "RTT", "Récupération", "Sans solde"),
        unit="j"),
    "trajets": _mod(
        "Trajets & frais kilométriques", "globe",
        "Déplacements, kilomètres et frais, prêts à ressortir "
        "pour les notes de frais ou les impôts.",
        "Kilomètres", ("Fait", "Planifié", "Remboursé"),
        ("Travail", "Perso", "Famille", "Vacances"), unit="km"),
    "epargne": _mod(
        "Objectifs d'épargne", "objectifs",
        "Un objectif, un montant cible, votre avancement saisi "
        "par vous : la progression se calcule toute seule.",
        "Montant actuel (€)", ("En cours", "Atteint", "En pause"),
        ("Voiture", "Voyage", "Maison", "Projet", "Sécurité")),
    "medicaments": _mod(
        "Médicaments & ordonnances", "securite",
        "Traitements en cours, renouvellements d'ordonnance et "
        "dates à ne pas manquer. Données locales, par compte.",
        "Boîtes restantes", ("En cours", "À renouveler", "Terminé"),
        ("Quotidien", "Ponctuel", "Ordonnance")),
}

# Les 50+ nouveautés, nommées une à une (page /v10/nouveautes).
FEATURES = (
    [f"Module « {m['title']} »" for m in MODULES.values()]
    + ["Flashcards à révision espacée (Leitner)",
       "Calculateur MTBF / MTTR / disponibilité",
       "Calculateur TRS / OEE",
       "Calculateur électrique (Ohm, mono/triphasé)",
       "Convertisseur d'unités industrielles",
       "Générateur de mots de passe et phrases secrètes",
       "Générateur de QR code",
       "Horloge mondiale",
       "Minuteur de concentration",
       "Moniteur système réel",
       "Tableau de bord graphique V10 (données réelles)",
       "Calendrier unifié des échéances",
       "Matrice d'Eisenhower",
       "Kanban visuel des projets",
       "Recherche globale V10",
       "Export CSV de chaque module",
       "Rapport hebdomadaire imprimable",
       "Statistiques graphiques par module",
       "4 thèmes V10 (Obsidienne, Ivoire, Émeraude, Saphir)",
       "Préférences d'accessibilité persistées",
       "Widgets de page d'accueil personnalisables",
       "Vérificateur d'empreinte SHA-256",
       "Série d'habitudes calculée (streak)",
       "Refonte graphique totale V10",
       "Historique des calculs",
       "Comptes à rebours d'événements",
       "Total mensuel des abonnements calculé",
       "Moyennes santé réelles (sommeil, sport, hydratation)",
       "Page Aujourd'hui : votre journée en un coup d'œil",
       "Revue du soir et bilan de journée",
       "Semaine en un coup d'œil",
       "Alertes anti-gaspi (péremptions proches)",
       "Compteur de congés et heures de travail",
       "Progression d'épargne calculée",
       "Import CSV dans chaque module",
       "Duplication d'éléments",
       "Édition complète des éléments",
       "Ajout rapide depuis Aujourd'hui",
       "Pack de démarrage vie courante",
       "Mise en route guidée V10",
       "Résumé du matin de 7874 (règles, données réelles)",
       "Suggestions intelligentes vie courante",
       "Raccourcis clavier V10",
       "Thème automatique jour/nuit",
       "Courbe d'évolution dans chaque module chiffré",
       "Barre de progression des objectifs d'épargne",
       "Recherche instantanée dans le hub des modules",
       "Mode mural plein écran de la journée",
       "Moyennes santé 7/30 jours (sommeil, sport, hydratation)",
       "Comptes à rebours d'événements dans Aujourd'hui",
       "Filtre des flashcards par paquet",
       "Modèles prêts à l'emploi par module",
       "Export CSV du rapport hebdomadaire",
       "Focus du jour : vos 3 priorités",
       "Archivage des terminés en un clic",
       "Densité compacte réglable",
       ]
)

THEMES_V10 = {
    "obsidienne": "Obsidienne & or liquide (défaut)",
    "auto": "Automatique (ivoire le jour, obsidienne la nuit)",
    "ivoire": "Ivoire impérial (clair)",
    "emeraude": "Émeraude de cour",
    "saphir": "Saphir de nuit",
}
PREF_KEYS = ("theme_v10", "text_size", "motion", "contrast",
             "widgets", "density")


def _require(user) -> None:
    """Exige un compte actif autorisé aux modules V10."""
    if user is None or not getattr(user, "is_active", False) \
            or not user.can("v10.modules.use"):
        raise V101Error(
            "Votre rôle ne vous autorise pas les modules V10.")


def _clean_text(value, limit) -> str:
    """Texte borné et débarrassé des caractères de contrôle."""
    text = str(value or "")[:limit]
    return "".join(ch for ch in text
                   if ch in "\n\t" or ord(ch) >= 32).strip()


def _clean_date(value) -> str:
    """Date ISO AAAA-MM-JJ validée, chaîne vide sinon."""
    raw = str(value or "").strip()[:10]
    if not raw:
        return ""
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        raise V101Error("Date invalide (format AAAA-MM-JJ attendu).")


def _clean_number(value):
    """Nombre fini borné, None si absent, erreur si illisible."""
    raw = str(value if value is not None else "").strip() \
        .replace(",", ".")
    if not raw:
        return None
    try:
        number = float(raw)
    except ValueError:
        raise V101Error("Valeur numérique illisible.")
    if not math.isfinite(number) or abs(number) > 1e12:
        raise V101Error("Valeur numérique hors bornes.")
    return number


class V101Service:
    """Modules et outils V10 Édition souveraine, par compte.

    Entrée : la ``Database`` de l'application. Chaque lecture et
    écriture est bornée au compte connecté (``owner_id``) : les
    données personnelles d'un compte ne fuient jamais vers un autre,
    pas même vers l'EMPEREUR.
    """

    def __init__(self, db):
        """Branche le service et garantit le schéma v14."""
        self.db = db
        with db.transaction() as conn:
            ensure_schema(conn)

    # ------------------------------------------------------------- items
    def _module(self, module: str) -> dict:
        """Définition d'un module, erreur propre si inconnu."""
        definition = MODULES.get(str(module or ""))
        if definition is None:
            raise V101Error("Module V10 inconnu.")
        return definition

    def list_items(self, user, module, query="", status="",
                   category="", sort="echeance") -> list:
        """Éléments d'un module pour ce compte, filtrés et triés."""
        _require(user)
        self._module(module)
        sql = ("SELECT * FROM v101_items WHERE owner_id=? AND module=?"
               " AND deleted_at IS NULL")
        params = [user.id, module]
        if status:
            sql += " AND status=?"
            params.append(str(status)[:60])
        if category:
            sql += " AND category=?"
            params.append(str(category)[:60])
        if query:
            sql += (" AND (title LIKE ? ESCAPE '\\' OR subtitle LIKE ?"
                    " ESCAPE '\\' OR notes LIKE ? ESCAPE '\\')")
            like = "%" + str(query)[:80].replace("\\", "\\\\") \
                .replace("%", "\\%").replace("_", "\\_") + "%"
            params += [like, like, like]
        order = {
            "echeance": "CASE WHEN due_date='' THEN 1 ELSE 0 END,"
                        " due_date ASC, priority DESC, id DESC",
            "priorite": "priority DESC, due_date ASC, id DESC",
            "recent": "id DESC",
            "titre": "title COLLATE NOCASE ASC",
            "valeur": "value_num IS NULL, value_num DESC, id DESC",
        }.get(sort, "id DESC")
        rows = self.db.query(
            sql + f" ORDER BY {order} LIMIT {MAX_ITEMS_PAGE}",
            tuple(params))
        return [dict(row) for row in rows]

    def create_item(self, user, module, form, ip="") -> int:
        """Crée un élément dans un module. Retourne son identifiant."""
        _require(user)
        definition = self._module(module)
        title = _clean_text(form.get("title"), MAX_TITLE)
        if not title:
            raise V101Error("Le titre est obligatoire.")
        status = _clean_text(form.get("status"), 60) \
            or definition["statuses"][0]
        if status not in definition["statuses"]:
            raise V101Error("Statut inconnu pour ce module.")
        try:
            priority = max(1, min(5, int(form.get("priority") or 3)))
        except (TypeError, ValueError):
            priority = 3
        now = iso(utcnow())
        done = status in ("Fait", "Terminé", "Terminée", "Acheté",
                          "Offert", "Lu", "Enregistré")
        item_id = self.db.execute(
            "INSERT INTO v101_items (owner_id, module, title,"
            " subtitle, category, status, priority, value_num,"
            " due_date, notes, created_at, updated_at, done_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user.id, module, title,
             _clean_text(form.get("subtitle"), 300),
             _clean_text(form.get("category"), 60), status, priority,
             _clean_number(form.get("value_num")),
             _clean_date(form.get("due_date")),
             _clean_text(form.get("notes"), MAX_NOTES),
             now, now, now if done else None))
        self.db.audit("v10.module.creer", user.id, user.username,
                      f"{definition['title']} : « {title[:80]} ».", ip)
        return item_id

    def set_status(self, user, item_id, status, ip="") -> dict:
        """Change le statut d'un élément du compte (kanban, coches)."""
        _require(user)
        row = self._own_item(user, item_id)
        definition = self._module(row["module"])
        status = _clean_text(status, 60)
        if status not in definition["statuses"]:
            raise V101Error("Statut inconnu pour ce module.")
        done = status in ("Fait", "Terminé", "Terminée", "Acheté",
                          "Offert", "Lu", "Enregistré", "Passé")
        now = iso(utcnow())
        self.db.execute(
            "UPDATE v101_items SET status=?, updated_at=?, done_at=?"
            " WHERE id=? AND owner_id=?",
            (status, now, now if done else None, row["id"], user.id))
        return {**row, "status": status}

    def update_item(self, user, item_id, form, ip="") -> dict:
        """Modifie un élément du compte (titre, échéance, notes…)."""
        _require(user)
        row = self._own_item(user, item_id)
        definition = self._module(row["module"])
        title = _clean_text(form.get("title"), MAX_TITLE) \
            or row["title"]
        status = _clean_text(form.get("status"), 60) or row["status"]
        if status not in definition["statuses"]:
            raise V101Error("Statut inconnu pour ce module.")
        try:
            priority = max(1, min(5, int(
                form.get("priority") or row["priority"])))
        except (TypeError, ValueError):
            priority = row["priority"]
        done = status in ("Fait", "Terminé", "Terminée", "Acheté",
                          "Offert", "Lu", "Enregistré", "Passé",
                          "Consommé", "Payée", "Reçu")
        now = iso(utcnow())
        self.db.execute(
            "UPDATE v101_items SET title=?, subtitle=?, category=?,"
            " status=?, priority=?, value_num=?, due_date=?,"
            " notes=?, updated_at=?, done_at=? WHERE id=?"
            " AND owner_id=?",
            (title, _clean_text(form.get("subtitle"), 300),
             _clean_text(form.get("category"), 60), status, priority,
             _clean_number(form.get("value_num")),
             _clean_date(form.get("due_date")),
             _clean_text(form.get("notes"), MAX_NOTES), now,
             row["done_at"] or (now if done else None),
             row["id"], user.id))
        return self._own_item(user, item_id)

    def delete_item(self, user, item_id, ip="") -> None:
        """Supprime (doux) un élément du compte."""
        _require(user)
        row = self._own_item(user, item_id)
        self.db.execute(
            "UPDATE v101_items SET deleted_at=?, updated_at=?"
            " WHERE id=? AND owner_id=?",
            (iso(utcnow()), iso(utcnow()), row["id"], user.id))
        self.db.audit("v10.module.supprimer", user.id, user.username,
                      f"{row['module']} : « {row['title'][:80]} ».", ip)

    def _own_item(self, user, item_id) -> dict:
        """Élément appartenant au compte, erreur sinon (anti-IDOR)."""
        try:
            ident = int(item_id)
        except (TypeError, ValueError):
            raise V101Error("Élément introuvable.")
        row = self.db.query_one(
            "SELECT * FROM v101_items WHERE id=? AND owner_id=?"
            " AND deleted_at IS NULL", (ident, user.id))
        if row is None:
            raise V101Error("Élément introuvable.")
        return dict(row)

    def module_stats(self, user, module) -> dict:
        """Statistiques réelles d'un module : comptes, somme, retards."""
        _require(user)
        self._module(module)
        today = date.today().isoformat()
        soon = (date.today() + timedelta(days=7)).isoformat()
        rows = self.db.query(
            "SELECT status, category, COUNT(*) AS n,"
            " COALESCE(SUM(value_num),0) AS total,"
            " COALESCE(AVG(value_num),0) AS moyenne,"
            " SUM(CASE WHEN due_date<>'' AND due_date<?"
            "     AND done_at IS NULL THEN 1 ELSE 0 END) AS retards,"
            " SUM(CASE WHEN due_date>=? AND due_date<=?"
            "     AND done_at IS NULL THEN 1 ELSE 0 END) AS bientot"
            " FROM v101_items WHERE owner_id=? AND module=?"
            " AND deleted_at IS NULL GROUP BY status, category",
            (today, today, soon, user.id, module))
        total = sum(r["n"] for r in rows)
        return {
            "total": total,
            "par_statut": _aggregate(rows, "status"),
            "par_categorie": _aggregate(rows, "category"),
            "somme": sum(r["total"] for r in rows),
            "retards": sum(r["retards"] or 0 for r in rows),
            "bientot": sum(r["bientot"] or 0 for r in rows),
            "serie_habitudes": self._streak(user)
            if module == "habitudes" else None,
        }

    def _streak(self, user) -> int:
        """Série de jours consécutifs avec une habitude cochée."""
        rows = self.db.query(
            "SELECT DISTINCT substr(COALESCE(done_at, created_at),1,10)"
            " AS jour FROM v101_items WHERE owner_id=?"
            " AND module='habitudes' AND status='Fait'"
            " AND deleted_at IS NULL", (user.id,))
        jours = {r["jour"] for r in rows}
        streak, cursor = 0, date.today()
        if cursor.isoformat() not in jours:
            cursor -= timedelta(days=1)
        while cursor.isoformat() in jours:
            streak += 1
            cursor -= timedelta(days=1)
        return streak

    def export_csv(self, user, module) -> bytes:
        """Export CSV d'un module (point-virgule, Excel FR)."""
        _require(user)
        definition = self._module(module)
        items = self.list_items(user, module, sort="recent")
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";")
        writer.writerow(["Titre", "Détail", "Catégorie", "Statut",
                         "Priorité", definition["value_label"] or "Valeur",
                         "Échéance", "Notes", "Créé le"])
        for item in items:
            writer.writerow([
                _csv_safe(item["title"]), _csv_safe(item["subtitle"]),
                _csv_safe(item["category"]), item["status"],
                item["priority"],
                "" if item["value_num"] is None else item["value_num"],
                item["due_date"], _csv_safe(item["notes"]),
                item["created_at"][:10]])
        return ("﻿" + buffer.getvalue()).encode("utf-8")

    def duplicate_item(self, user, item_id, ip="") -> int:
        """Duplique un élément du compte (copie datée d'aujourd'hui)."""
        _require(user)
        row = self._own_item(user, item_id)
        return self.create_item(user, row["module"], {
            "title": (row["title"] + " (copie)")[:MAX_TITLE],
            "subtitle": row["subtitle"], "category": row["category"],
            "status": row["status"], "priority": row["priority"],
            "value_num": row["value_num"],
            "due_date": row["due_date"], "notes": row["notes"]},
            ip=ip)

    def import_csv(self, user, module, text, ip="") -> dict:
        """Importe un CSV (format d'export V10) dans un module.

        Borné à 500 lignes, lignes invalides comptées et ignorées,
        jamais d'écrasement : tout est ajouté au compte connecté.
        """
        _require(user)
        definition = self._module(module)
        raw = str(text or "")
        if len(raw) > 512000:
            raise V101Error("CSV trop volumineux (512 Kio max).")
        if not raw.strip():
            raise V101Error("Collez le contenu CSV à importer.")
        reader = csv.DictReader(io.StringIO(raw.lstrip("﻿")),
                                delimiter=";")
        if not reader.fieldnames or "Titre" not in reader.fieldnames:
            raise V101Error(
                "En-tête CSV introuvable : utilisez le format "
                "d'export V10 (Titre;Détail;Catégorie;Statut;…).")
        importes = ignores = 0
        for ligne in list(reader)[:500]:
            titre = _clean_text(ligne.get("Titre"), MAX_TITLE)
            if not titre:
                ignores += 1
                continue
            statut = _clean_text(ligne.get("Statut"), 60)
            if statut not in definition["statuses"]:
                statut = definition["statuses"][0]
            try:
                self.create_item(user, module, {
                    "title": titre,
                    "subtitle": ligne.get("Détail", ""),
                    "category": ligne.get("Catégorie", ""),
                    "status": statut,
                    "priority": ligne.get("Priorité", 3),
                    "value_num": ligne.get(
                        definition["value_label"], "")
                    or ligne.get("Valeur", ""),
                    "due_date": ligne.get("Échéance", ""),
                    "notes": ligne.get("Notes", "")}, ip=ip)
                importes += 1
            except V101Error:
                ignores += 1
        return {"importes": importes, "ignores": ignores}

    def starter_pack(self, user, ip="") -> dict:
        """Pack de démarrage vie courante, sur demande explicite.

        Crée des modèles génériques (routines, habitudes, maison)
        uniquement dans les modules encore vides : jamais de
        doublon, jamais de donnée personnelle inventée.
        """
        _require(user)
        modeles = {
            "routines": [
                ("Se lever et ouvrir les volets", "Matin", 5),
                ("Petit-déjeuner et café", "Matin", 15),
                ("Préparer les affaires du lendemain", "Soir", 10),
                ("Éteindre les écrans 30 min avant de dormir",
                 "Soir", 30)],
            "habitudes": [
                ("Boire 1,5 L d'eau", "Santé", None),
                ("30 minutes de sport ou marche", "Sport", None),
                ("Lire 10 pages", "Esprit", None)],
            "maison": [
                ("Sortir les poubelles", "Ménage", 5),
                ("Aspirateur pièces de vie", "Ménage", 20),
                ("Nettoyer la salle de bain", "Ménage", 25)],
            "courses": [
                ("Lait", "Alimentaire", 1),
                ("Pain", "Alimentaire", 1),
                ("Produits d'entretien", "Maison", 1)],
        }
        crees = 0
        for module, lignes in modeles.items():
            if self.list_items(user, module):
                continue
            for titre, categorie, valeur in lignes:
                self.create_item(user, module, {
                    "title": titre, "category": categorie,
                    "value_num": valeur,
                    "notes": "Modèle de démarrage V10 : "
                             "modifiez ou supprimez librement."},
                    ip=ip)
                crees += 1
        return {"crees": crees}

    # Modèles génériques par module, installés sur demande.
    TEMPLATES = {
        "vehicule": [
            ("Vidange + filtre à huile", "Révision"),
            ("Contrôle technique", "Contrôle technique"),
            ("Pneus avant", "Pneus"), ("Pneus arrière", "Pneus"),
            ("Plaquettes de frein", "Freins"),
            ("Renouvellement assurance", "Assurance")],
        "pieces-detachees": [
            ("Courroie (référence à compléter)", "Mécanique"),
            ("Roulement (référence à compléter)", "Mécanique"),
            ("Capteur inductif", "Électrique"),
            ("Vérin pneumatique", "Pneumatique"),
            ("Graisse / lubrifiant", "Consommable")],
        "administratif": [
            ("Assurance habitation", "Assurance"),
            ("Assurance auto", "Assurance"),
            ("Déclaration d'impôts", "Impôts"),
            ("Carte d'identité / passeport", "Admin")],
        "maison": [
            ("Détartrer la bouilloire", "Ménage"),
            ("Nettoyer les vitres", "Ménage"),
            ("Vérifier les détecteurs de fumée", "Réparation"),
            ("Ranger le garage / atelier", "Rangement")],
        "apprentissages": [
            ("Révision BTS MSP — DM12-1", "BTS"),
            ("Révision BTS MSP — DA700", "BTS"),
            ("Python / NOVA OS", "Informatique")],
        "regles-de-vie": [
            ("Dormir au moins 7 heures", "Santé"),
            ("Un projet à la fois, fini proprement", "Travail"),
            ("Dire non sans se justifier pendant 10 minutes",
             "Relations")],
    }

    def install_templates(self, user, module, ip="") -> dict:
        """Installe les modèles d'un module, sans jamais doubler."""
        _require(user)
        self._module(module)
        modeles = self.TEMPLATES.get(module)
        if not modeles:
            raise V101Error(
                "Aucun modèle prédéfini pour ce module.")
        existants = {i["title"].lower()
                     for i in self.list_items(user, module)}
        crees = 0
        for titre, categorie in modeles:
            if titre.lower() in existants:
                continue
            self.create_item(user, module, {
                "title": titre, "category": categorie,
                "notes": "Modèle V10 : complétez l'échéance et "
                         "les détails, ou supprimez."}, ip=ip)
            crees += 1
        return {"crees": crees}

    def onboarding(self, user) -> dict:
        """Mise en route guidée : étapes réelles, cochées par les faits."""
        _require(user)
        total = self.dashboard(user)["total"]
        habitudes = len(self.list_items(user, "habitudes"))
        cartes = len(self.flashcards(user))
        prefs = self.prefs(user)
        return {
            "premier_element": total > 0,
            "habitudes": habitudes > 0,
            "flashcards": cartes > 0,
            "theme": prefs.get("theme_v10") != "obsidienne",
            "total": total, "nb_habitudes": habitudes,
            "nb_cartes": cartes,
        }

    # -------------------------------------------------------- vues globales
    def dashboard(self, user) -> dict:
        """Données du tableau de bord graphique V10, 100 % réelles."""
        _require(user)
        today = date.today()
        days = [(today - timedelta(days=29 - i)) for i in range(30)]
        rows = self.db.query(
            "SELECT substr(created_at,1,10) AS jour, COUNT(*) AS n"
            " FROM v101_items WHERE owner_id=? AND deleted_at IS NULL"
            " AND created_at>=? GROUP BY jour",
            (user.id, days[0].isoformat()))
        par_jour = {r["jour"]: r["n"] for r in rows}
        activite = [(d.strftime("%d/%m"), par_jour.get(d.isoformat(), 0))
                    for d in days]
        modules = self.db.query(
            "SELECT module, COUNT(*) AS n FROM v101_items"
            " WHERE owner_id=? AND deleted_at IS NULL"
            " GROUP BY module ORDER BY n DESC LIMIT 10", (user.id,))
        statuts = self.db.query(
            "SELECT status, COUNT(*) AS n FROM v101_items"
            " WHERE owner_id=? AND deleted_at IS NULL"
            " GROUP BY status ORDER BY n DESC LIMIT 8", (user.id,))
        echeances = self.db.query(
            "SELECT * FROM v101_items WHERE owner_id=?"
            " AND deleted_at IS NULL AND done_at IS NULL"
            " AND due_date<>'' AND due_date<=?"
            " ORDER BY due_date ASC LIMIT 12",
            (user.id, (today + timedelta(days=14)).isoformat()))
        totaux = self.db.query_one(
            "SELECT COUNT(*) AS total,"
            " SUM(CASE WHEN done_at IS NOT NULL THEN 1 ELSE 0 END)"
            "   AS faits,"
            " SUM(CASE WHEN due_date<>'' AND due_date<?"
            "     AND done_at IS NULL THEN 1 ELSE 0 END) AS retards"
            " FROM v101_items WHERE owner_id=? AND deleted_at IS NULL",
            (today.isoformat(), user.id))
        return {
            "activite_30j": activite,
            "par_module": [(MODULES.get(r["module"], {})
                            .get("title", r["module"]), r["n"])
                           for r in modules],
            "par_statut": [(r["status"], r["n"]) for r in statuts],
            "echeances": [dict(r) for r in echeances],
            "total": totaux["total"] or 0,
            "faits": totaux["faits"] or 0,
            "retards": totaux["retards"] or 0,
            "serie_habitudes": self._streak(user),
            "cartes_dues": self.flashcards_due_count(user),
        }

    def calendar_month(self, user, year=None, month=None) -> dict:
        """Calendrier unifié : échéances de tous les modules du mois."""
        _require(user)
        today = date.today()
        try:
            year = int(year or today.year)
            month = int(month or today.month)
            first = date(year, month, 1)
        except (TypeError, ValueError):
            first = today.replace(day=1)
        nxt = (first.replace(day=28) + timedelta(days=4)) \
            .replace(day=1)
        rows = self.db.query(
            "SELECT * FROM v101_items WHERE owner_id=?"
            " AND deleted_at IS NULL AND due_date>=? AND due_date<?"
            " ORDER BY due_date, priority DESC",
            (user.id, first.isoformat(), nxt.isoformat()))
        par_jour = {}
        for row in rows:
            par_jour.setdefault(row["due_date"], []).append(dict(row))
        return {"premier": first, "par_jour": par_jour,
                "aujourdhui": today}

    def eisenhower(self, user) -> dict:
        """Matrice d'Eisenhower sur les éléments ouverts à échéance."""
        _require(user)
        today = date.today()
        rows = self.db.query(
            "SELECT * FROM v101_items WHERE owner_id=?"
            " AND deleted_at IS NULL AND done_at IS NULL"
            " ORDER BY priority DESC, due_date ASC LIMIT 200",
            (user.id,))
        quadrants = {"faire": [], "planifier": [], "deleguer": [],
                     "eliminer": []}
        for row in rows:
            urgent = bool(row["due_date"]) and \
                row["due_date"] <= (today + timedelta(days=2)) \
                .isoformat()
            important = row["priority"] >= 4
            key = ("faire" if urgent and important else
                   "planifier" if important else
                   "deleguer" if urgent else "eliminer")
            quadrants[key].append(dict(row))
        return quadrants

    def search_all(self, user, query) -> list:
        """Recherche globale dans tous les modules V10 du compte."""
        _require(user)
        q = _clean_text(query, 80)
        if len(q) < 2:
            return []
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%") \
            .replace("_", "\\_") + "%"
        rows = self.db.query(
            "SELECT * FROM v101_items WHERE owner_id=?"
            " AND deleted_at IS NULL AND (title LIKE ? ESCAPE '\\'"
            " OR subtitle LIKE ? ESCAPE '\\'"
            " OR notes LIKE ? ESCAPE '\\' OR category LIKE ?"
            " ESCAPE '\\') ORDER BY updated_at DESC LIMIT 100",
            (user.id, like, like, like, like))
        return [dict(r) for r in rows]

    def weekly_report(self, user) -> dict:
        """Rapport hebdomadaire : fait, en retard, à venir (7 jours)."""
        _require(user)
        today = date.today()
        debut = (today - timedelta(days=6)).isoformat()
        faits = self.db.query(
            "SELECT * FROM v101_items WHERE owner_id=?"
            " AND deleted_at IS NULL AND done_at>=?"
            " ORDER BY done_at DESC LIMIT 100", (user.id, debut))
        retards = self.db.query(
            "SELECT * FROM v101_items WHERE owner_id=?"
            " AND deleted_at IS NULL AND done_at IS NULL"
            " AND due_date<>'' AND due_date<? ORDER BY due_date",
            (user.id, today.isoformat()))
        avenir = self.db.query(
            "SELECT * FROM v101_items WHERE owner_id=?"
            " AND deleted_at IS NULL AND done_at IS NULL"
            " AND due_date>=? AND due_date<=? ORDER BY due_date",
            (user.id, today.isoformat(),
             (today + timedelta(days=7)).isoformat()))
        return {"faits": [dict(r) for r in faits],
                "retards": [dict(r) for r in retards],
                "avenir": [dict(r) for r in avenir],
                "serie_habitudes": self._streak(user)}

    def today(self, user) -> dict:
        """Page Aujourd'hui : la journée réelle du compte, en un coup.

        Agrège échéances du jour et en retard, habitudes et routines
        à cocher, repas et rendez-vous du jour, plan de journée,
        péremptions proches, cartes à réviser et série d'habitudes.
        Rien n'est inventé : une journée vide dit qu'elle est vide.
        """
        _require(user)
        jour = date.today().isoformat()
        demain = (date.today() + timedelta(days=1)).isoformat()
        dans3 = (date.today() + timedelta(days=3)).isoformat()

        def rows(sql, params):
            return [dict(r) for r in self.db.query(sql, params)]

        base = ("SELECT * FROM v101_items WHERE owner_id=?"
                " AND deleted_at IS NULL")
        return {
            "date": jour,
            "echeances_jour": rows(
                base + " AND done_at IS NULL AND due_date=?"
                " ORDER BY priority DESC", (user.id, jour)),
            "en_retard": rows(
                base + " AND done_at IS NULL AND due_date<>''"
                " AND due_date<? ORDER BY due_date LIMIT 20",
                (user.id, jour)),
            "demain": rows(
                base + " AND done_at IS NULL AND due_date=?"
                " ORDER BY priority DESC", (user.id, demain)),
            "habitudes": rows(
                base + " AND module IN ('habitudes','routines')"
                " ORDER BY module, priority DESC LIMIT 30",
                (user.id,)),
            "plan": rows(
                base + " AND module='plan-journee'"
                " AND (due_date=? OR due_date='')"
                " ORDER BY subtitle, priority DESC LIMIT 30",
                (user.id, jour)),
            "repas_rdv": rows(
                base + " AND module IN ('repas','rendez-vous',"
                "'horaires-travail') AND due_date=?"
                " ORDER BY module", (user.id, jour)),
            "peremptions": rows(
                base + " AND module='frigo' AND done_at IS NULL"
                " AND due_date<>'' AND due_date<=?"
                " ORDER BY due_date LIMIT 20", (user.id, dans3)),
            "factures": rows(
                base + " AND module IN ('factures','abonnements',"
                "'administratif') AND done_at IS NULL"
                " AND due_date<>'' AND due_date<=?"
                " ORDER BY due_date LIMIT 20",
                (user.id, (date.today() + timedelta(days=7))
                 .isoformat())),
            "serie_habitudes": self._streak(user),
            "cartes_dues": self.flashcards_due_count(user),
            "faits_aujourdhui": len(rows(
                base + " AND substr(done_at,1,10)=?",
                (user.id, jour))),
        }

    def morning_brief(self, user) -> dict:
        """Résumé du matin de 7874, généré par règles sur vos faits.

        Aucune IA requise, aucune invention : chaque phrase vient
        d'un compteur réel de la page Aujourd'hui.
        """
        data = self.today(user)
        phrases = []
        if data["en_retard"]:
            phrases.append(
                f"{len(data['en_retard'])} élément(s) en retard, "
                f"à commencer par « {data['en_retard'][0]['title']} ».")
        if data["echeances_jour"]:
            phrases.append(
                f"{len(data['echeances_jour'])} échéance(s) "
                "aujourd'hui.")
        if data["repas_rdv"]:
            phrases.append(
                f"{len(data['repas_rdv'])} repas, rendez-vous ou "
                "horaire de travail planifié(s).")
        if data["peremptions"]:
            phrases.append(
                f"{len(data['peremptions'])} aliment(s) à consommer "
                "vite avant péremption.")
        if data["factures"]:
            phrases.append(
                f"{len(data['factures'])} facture(s) ou "
                "renouvellement(s) dans les 7 jours.")
        if data["cartes_dues"]:
            phrases.append(
                f"{data['cartes_dues']} flashcard(s) à réviser.")
        if data["serie_habitudes"]:
            phrases.append(
                f"Série d'habitudes en cours : "
                f"{data['serie_habitudes']} jour(s).")
        if not phrases:
            phrases.append(
                "Journée libre côté échéances. C'est le moment de "
                "planifier, d'apprendre, ou de ne rien faire — "
                "avec panache.")
        suggestions = []
        if data["en_retard"]:
            suggestions.append(
                "Traitez le plus ancien retard en premier : "
                "la matrice d'Eisenhower les trie pour vous.")
        if data["peremptions"]:
            suggestions.append(
                "Composez le repas du soir autour des aliments "
                "qui périment, puis cochez-les dans le module Frigo.")
        if data["cartes_dues"]:
            suggestions.append(
                "Cinq minutes de flashcards maintenant valent "
                "mieux qu'une heure la veille de l'examen.")
        if not data["habitudes"]:
            suggestions.append(
                "Installez le pack de démarrage pour vos routines "
                "et habitudes, dans la mise en route V10.")
        abo = self.module_stats(user, "abonnements")
        if abo["total"]:
            suggestions.append(
                f"Vos abonnements actifs totalisent "
                f"{abo['somme']:g} €/mois selon vos saisies : "
                "un coup d'œil annuel vaut le détour.")
        if not suggestions:
            suggestions.append(
                "Rien à signaler. 7874 veille, vous pouvez "
                "travailler tranquille.")
        return {"phrases": phrases, "suggestions": suggestions}

    def health_averages(self, user) -> dict:
        """Moyennes santé réelles 7/30 jours (sommeil, sport, eau).

        Calculées uniquement sur vos saisies datées ; un module
        sans données dit None, jamais un chiffre inventé.
        """
        _require(user)
        result = {}
        for module in ("sommeil", "sport", "hydratation",
                       "concentration"):
            result[module] = {}
            for jours in (7, 30):
                debut = (date.today()
                         - timedelta(days=jours - 1)).isoformat()
                row = self.db.query_one(
                    "SELECT AVG(value_num) AS moyenne,"
                    " SUM(value_num) AS total, COUNT(*) AS n"
                    " FROM v101_items WHERE owner_id=? AND module=?"
                    " AND deleted_at IS NULL"
                    " AND value_num IS NOT NULL"
                    " AND substr(COALESCE(NULLIF(due_date,''), created_at),1,10)"
                    " >= ?", (user.id, module, debut))
                result[module][jours] = {
                    "moyenne": (round(row["moyenne"], 2)
                                if row and row["moyenne"] is not None
                                else None),
                    "total": (round(row["total"], 2)
                              if row and row["total"] is not None
                              else 0),
                    "saisies": row["n"] if row else 0}
        return result

    def countdowns(self, user, limit=6) -> list:
        """Comptes à rebours des prochains événements du compte."""
        _require(user)
        rows = self.db.query(
            "SELECT * FROM v101_items WHERE owner_id=?"
            " AND module='evenements' AND deleted_at IS NULL"
            " AND due_date>=? ORDER BY due_date LIMIT ?",
            (user.id, date.today().isoformat(),
             max(1, min(20, int(limit or 6)))))
        result = []
        for row in rows:
            item = dict(row)
            item["jours_restants"] = (
                date.fromisoformat(item["due_date"])
                - date.today()).days
            result.append(item)
        return result

    def week_overview(self, user) -> dict:
        """Semaine en un coup d'œil : échéances des 7 prochains jours."""
        _require(user)
        debut = date.today()
        fin = debut + timedelta(days=6)
        rows = self.db.query(
            "SELECT * FROM v101_items WHERE owner_id=?"
            " AND deleted_at IS NULL AND due_date>=? AND due_date<=?"
            " ORDER BY due_date, priority DESC",
            (user.id, debut.isoformat(), fin.isoformat()))
        par_jour = {}
        for i in range(7):
            jour = debut + timedelta(days=i)
            par_jour[jour.isoformat()] = []
        for row in rows:
            par_jour.setdefault(row["due_date"], []).append(dict(row))
        return {"debut": debut, "par_jour": par_jour}

    def focus_today(self, user, limit=3) -> list:
        """Focus du jour : les priorités qui comptent vraiment.

        Retards d'abord, puis échéances du jour, triés par
        priorité décroissante — trois maximum, pour rester lisible.
        """
        _require(user)
        jour = date.today().isoformat()
        rows = self.db.query(
            "SELECT * FROM v101_items WHERE owner_id=?"
            " AND deleted_at IS NULL AND done_at IS NULL"
            " AND due_date<>'' AND due_date<=?"
            " ORDER BY priority DESC, due_date ASC LIMIT ?",
            (user.id, jour, max(1, min(10, int(limit or 3)))))
        return [dict(r) for r in rows]

    def archive_done(self, user, module, ip="") -> dict:
        """Archive (suppression douce) les éléments terminés."""
        _require(user)
        self._module(module)
        changed = self.db.execute_rowcount(
            "UPDATE v101_items SET deleted_at=?, updated_at=?"
            " WHERE owner_id=? AND module=? AND deleted_at IS NULL"
            " AND done_at IS NOT NULL",
            (iso(utcnow()), iso(utcnow()), user.id, module))
        self.db.audit("v10.module.archiver", user.id, user.username,
                      f"{module} : {changed} élément(s) terminé(s) "
                      "archivé(s).", ip)
        return {"archives": changed}

    def weekly_csv(self, user) -> bytes:
        """Rapport hebdomadaire en CSV (fait, retards, à venir)."""
        _require(user)
        data = self.weekly_report(user)
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";")
        writer.writerow(["Section", "Module", "Titre", "Statut",
                         "Priorité", "Échéance"])
        for section, items in (("Fait", data["faits"]),
                               ("En retard", data["retards"]),
                               ("À venir", data["avenir"])):
            for item in items:
                writer.writerow([
                    section,
                    MODULES.get(item["module"], {}).get(
                        "title", item["module"]),
                    _csv_safe(item["title"]), item["status"],
                    item["priority"], item["due_date"]])
        return ("﻿" + buffer.getvalue()).encode("utf-8")

    # --------------------------------------------------------- flashcards
    def flashcards(self, user, deck="") -> list:
        """Cartes du compte, éventuellement d'un paquet."""
        _require(user)
        sql = ("SELECT * FROM v101_flashcards WHERE owner_id=?"
               " AND deleted_at IS NULL")
        params = [user.id]
        if deck:
            sql += " AND deck=?"
            params.append(str(deck)[:80])
        rows = self.db.query(sql + " ORDER BY next_review, id",
                             tuple(params))
        return [dict(r) for r in rows]

    def flashcards_due_count(self, user) -> int:
        """Nombre de cartes à réviser aujourd'hui ou avant."""
        try:
            row = self.db.query_one(
                "SELECT COUNT(*) FROM v101_flashcards WHERE owner_id=?"
                " AND deleted_at IS NULL AND next_review<=?",
                (user.id, date.today().isoformat()))
            return int(row[0]) if row else 0
        except Exception:
            return 0

    def create_flashcard(self, user, form, ip="") -> int:
        """Crée une flashcard, due immédiatement (boîte 1)."""
        _require(user)
        question = _clean_text(form.get("question"), 500)
        answer = _clean_text(form.get("answer"), 1000)
        if not question or not answer:
            raise V101Error("Question et réponse sont obligatoires.")
        return self.db.execute(
            "INSERT INTO v101_flashcards (owner_id, deck, question,"
            " answer, box, next_review, created_at)"
            " VALUES (?,?,?,?,1,?,?)",
            (user.id, _clean_text(form.get("deck"), 80) or "Général",
             question, answer, date.today().isoformat(),
             iso(utcnow())))

    def review_flashcard(self, user, card_id, correct: bool) -> dict:
        """Révision Leitner : bonne réponse = boîte suivante."""
        _require(user)
        try:
            ident = int(card_id)
        except (TypeError, ValueError):
            raise V101Error("Carte introuvable.")
        row = self.db.query_one(
            "SELECT * FROM v101_flashcards WHERE id=? AND owner_id=?"
            " AND deleted_at IS NULL", (ident, user.id))
        if row is None:
            raise V101Error("Carte introuvable.")
        box = min(5, row["box"] + 1) if correct else 1
        interval = (1, 2, 4, 7, 15)[box - 1]
        nxt = (date.today() + timedelta(days=interval)).isoformat()
        self.db.execute(
            "UPDATE v101_flashcards SET box=?, reviews=reviews+1,"
            " correct=correct+?, next_review=? WHERE id=?",
            (box, 1 if correct else 0, nxt, ident))
        return {"box": box, "next_review": nxt}

    def delete_flashcard(self, user, card_id) -> None:
        """Supprime (doux) une flashcard du compte."""
        _require(user)
        try:
            ident = int(card_id)
        except (TypeError, ValueError):
            raise V101Error("Carte introuvable.")
        changed = self.db.execute_rowcount(
            "UPDATE v101_flashcards SET deleted_at=?"
            " WHERE id=? AND owner_id=? AND deleted_at IS NULL",
            (iso(utcnow()), ident, user.id))
        if not changed:
            raise V101Error("Carte introuvable.")

    # ------------------------------------------------------------- prefs
    def prefs(self, user) -> dict:
        """Préférences V10 du compte, avec valeurs par défaut."""
        defaults = {"theme_v10": "obsidienne", "text_size": "normal",
                    "motion": "auto", "contrast": "normal",
                    "density": "normale",
                    "widgets": "activite,echeances,modules,habitudes"}
        try:
            rows = self.db.query(
                "SELECT key, value FROM v101_prefs WHERE owner_id=?",
                (user.id,))
            for row in rows:
                if row["key"] in defaults:
                    defaults[row["key"]] = row["value"]
        except Exception:
            pass
        return defaults

    def save_prefs(self, user, form, ip="") -> dict:
        """Enregistre les préférences V10 validées du compte."""
        _require(user)
        values = {
            "theme_v10": form.get("theme_v10")
            if form.get("theme_v10") in THEMES_V10 else "obsidienne",
            "text_size": form.get("text_size")
            if form.get("text_size") in ("normal", "grand",
                                         "tres-grand") else "normal",
            "motion": form.get("motion")
            if form.get("motion") in ("auto", "reduire") else "auto",
            "contrast": form.get("contrast")
            if form.get("contrast") in ("normal", "renforce")
            else "normal",
            "density": form.get("density")
            if form.get("density") in ("normale", "compacte")
            else "normale",
            "widgets": ",".join(
                w for w in str(form.get("widgets") or "").split(",")
                if w.strip() in ("activite", "echeances", "modules",
                                 "habitudes", "statuts"))
            or "activite,echeances,modules,habitudes",
        }
        now = iso(utcnow())
        for key, value in values.items():
            self.db.execute(
                "INSERT INTO v101_prefs (owner_id, key, value,"
                " updated_at) VALUES (?,?,?,?)"
                " ON CONFLICT(owner_id, key) DO UPDATE SET"
                " value=excluded.value, updated_at=excluded.updated_at",
                (user.id, key, value, now))
        return values

    # ------------------------------------------------------ outils purs
    def record_calculation(self, user, kind, label, result) -> None:
        """Historise un calcul (borné aux 200 derniers par compte)."""
        _require(user)
        self.db.execute(
            "INSERT INTO v101_calculations (owner_id, kind, label,"
            " result, created_at) VALUES (?,?,?,?,?)",
            (user.id, str(kind)[:40], _clean_text(label, 200),
             _clean_text(result, 500), iso(utcnow())))
        self.db.execute(
            "DELETE FROM v101_calculations WHERE owner_id=? AND id"
            " NOT IN (SELECT id FROM v101_calculations"
            " WHERE owner_id=? ORDER BY id DESC LIMIT 200)",
            (user.id, user.id))

    def calculations(self, user, limit=20) -> list:
        """Derniers calculs historisés du compte."""
        _require(user)
        rows = self.db.query(
            "SELECT * FROM v101_calculations WHERE owner_id=?"
            " ORDER BY id DESC LIMIT ?",
            (user.id, max(1, min(100, int(limit or 20)))))
        return [dict(r) for r in rows]


def _aggregate(rows, key) -> list:
    """[(valeur, nombre)] agrégés depuis des lignes groupées."""
    counts = {}
    for row in rows:
        counts[row[key] or "Sans catégorie"] = \
            counts.get(row[key] or "Sans catégorie", 0) + row["n"]
    return sorted(counts.items(), key=lambda kv: -kv[1])


def _csv_safe(value) -> str:
    """Neutralise l'injection de formule CSV (=, +, -, @ en tête)."""
    text = str(value or "")
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


# ------------------------------------------------------- calculateurs
def _positive(form, name, label) -> float:
    """Nombre strictement positif requis d'un formulaire."""
    value = _clean_number(form.get(name))
    if value is None or value <= 0:
        raise V101Error(f"{label} : nombre positif requis.")
    return value


def calc_mtbf(form) -> dict:
    """MTBF, MTTR et disponibilité intrinsèque d'un équipement."""
    heures = _positive(form, "heures", "Temps de fonctionnement (h)")
    pannes = _positive(form, "pannes", "Nombre de pannes")
    reparation = _clean_number(form.get("reparation")) or 0.0
    if reparation < 0:
        raise V101Error("Temps de réparation négatif impossible.")
    mtbf = heures / pannes
    mttr = reparation / pannes if reparation else 0.0
    dispo = mtbf / (mtbf + mttr) * 100 if (mtbf + mttr) else 100.0
    return {"MTBF (h)": round(mtbf, 2), "MTTR (h)": round(mttr, 2),
            "Disponibilité (%)": round(dispo, 2),
            "Taux de défaillance λ (/h)": round(1 / mtbf, 6)}


def calc_trs(form) -> dict:
    """TRS / OEE = disponibilité × performance × qualité."""
    dispo = _positive(form, "disponibilite", "Disponibilité (%)")
    perf = _positive(form, "performance", "Performance (%)")
    qualite = _positive(form, "qualite", "Qualité (%)")
    for nom, val in (("Disponibilité", dispo), ("Performance", perf),
                     ("Qualité", qualite)):
        if val > 100:
            raise V101Error(f"{nom} ne peut pas dépasser 100 %.")
    trs = dispo * perf * qualite / 10000
    return {"TRS / OEE (%)": round(trs, 2),
            "Perte totale (%)": round(100 - trs, 2),
            "Lecture": ("Excellent (≥ 85 %)" if trs >= 85 else
                        "Bon (≥ 65 %)" if trs >= 65 else
                        "À améliorer (< 65 %)")}


def calc_electrique(form) -> dict:
    """Loi d'Ohm et puissances monophasée / triphasée."""
    tension = _positive(form, "tension", "Tension (V)")
    courant = _clean_number(form.get("courant"))
    resistance = _clean_number(form.get("resistance"))
    cosphi = _clean_number(form.get("cosphi")) or 1.0
    if not 0 < cosphi <= 1:
        raise V101Error("cos φ doit être entre 0 et 1.")
    if courant is None and resistance:
        courant = tension / resistance
    if courant is None or courant <= 0:
        raise V101Error("Courant (A) ou résistance (Ω) requis.")
    if not resistance:
        resistance = tension / courant
    return {
        "Résistance (Ω)": round(resistance, 3),
        "Courant (A)": round(courant, 3),
        "Puissance monophasée (W)": round(tension * courant * cosphi, 1),
        "Puissance triphasée (W)": round(
            math.sqrt(3) * tension * courant * cosphi, 1),
        "Puissance apparente mono (VA)": round(tension * courant, 1),
    }


CONVERSIONS = {
    "longueur": {"mm": 0.001, "cm": 0.01, "m": 1.0, "km": 1000.0,
                 "pouce": 0.0254, "pied": 0.3048},
    "masse": {"g": 0.001, "kg": 1.0, "t": 1000.0, "livre": 0.453592},
    "pression": {"Pa": 1.0, "kPa": 1000.0, "bar": 100000.0,
                 "MPa": 1000000.0, "psi": 6894.76},
    "energie": {"J": 1.0, "kJ": 1000.0, "Wh": 3600.0,
                "kWh": 3600000.0, "kcal": 4184.0},
    "puissance": {"W": 1.0, "kW": 1000.0, "ch": 735.499,
                  "hp": 745.7},
    "couple": {"N·m": 1.0, "daN·m": 10.0, "kgf·m": 9.80665},
    "debit": {"L/min": 1.0, "L/s": 60.0, "m³/h": 16.6667,
              "m³/s": 60000.0},
    "vitesse": {"km/h": 1.0, "m/s": 3.6, "mph": 1.60934,
                "nœud": 1.852},
}


def convert_units(form) -> dict:
    """Conversion d'unités industrielles, température comprise."""
    famille = str(form.get("famille") or "")
    valeur = _clean_number(form.get("valeur"))
    if valeur is None:
        raise V101Error("Valeur à convertir requise.")
    if famille == "temperature":
        de, vers = form.get("de"), form.get("vers")
        celsius = {"°C": valeur, "°F": (valeur - 32) * 5 / 9,
                   "K": valeur - 273.15}.get(de)
        if celsius is None or vers not in ("°C", "°F", "K"):
            raise V101Error("Unités de température inconnues.")
        result = {"°C": celsius, "°F": celsius * 9 / 5 + 32,
                  "K": celsius + 273.15}[vers]
        return {f"{valeur} {de}": f"{round(result, 4)} {vers}"}
    table = CONVERSIONS.get(famille)
    if not table or form.get("de") not in table \
            or form.get("vers") not in table:
        raise V101Error("Famille ou unités inconnues.")
    result = valeur * table[form["de"]] / table[form["vers"]]
    return {f"{valeur} {form['de']}": f"{round(result, 6)} {form['vers']}"}


def generate_password(form) -> dict:
    """Mot de passe ou phrase secrète, générés par `secrets`."""
    mode = str(form.get("mode") or "motdepasse")
    if mode == "phrase":
        mots = ("empire trone or obsidienne garde archive conseil "
                "lumiere riviere montagne faucon couronne sceau "
                "jardin pierre vent nuit aube forge marbre lion "
                "epee bouclier tour phare comete velours").split()
        try:
            nombre = max(3, min(10, int(form.get("longueur") or 5)))
        except (TypeError, ValueError):
            nombre = 5
        phrase = "-".join(secrets.choice(mots) for _ in range(nombre))
        phrase += "-" + str(secrets.randbelow(90) + 10)
        entropie = round(nombre * math.log2(len(mots)) + math.log2(90))
        return {"Phrase secrète": phrase,
                "Entropie estimée (bits)": entropie}
    try:
        longueur = max(8, min(128, int(form.get("longueur") or 20)))
    except (TypeError, ValueError):
        longueur = 20
    alphabet = string.ascii_letters + string.digits
    if form.get("symboles"):
        alphabet += "!@#$%^&*()-_=+[]{}<>?"
    mot = "".join(secrets.choice(alphabet) for _ in range(longueur))
    return {"Mot de passe": mot,
            "Entropie estimée (bits)":
                round(longueur * math.log2(len(alphabet)))}


def world_clock() -> list:
    """Heures actuelles des grandes capitales (zoneinfo stdlib)."""
    from zoneinfo import ZoneInfo
    villes = (("Paris", "Europe/Paris"), ("Londres", "Europe/London"),
              ("New York", "America/New_York"),
              ("Los Angeles", "America/Los_Angeles"),
              ("Montréal", "America/Toronto"),
              ("Dakar", "Africa/Dakar"), ("Dubaï", "Asia/Dubai"),
              ("Tokyo", "Asia/Tokyo"), ("Sydney", "Australia/Sydney"),
              ("UTC", "UTC"))
    result = []
    for nom, zone in villes:
        try:
            now = datetime.now(ZoneInfo(zone))
            result.append({"ville": nom,
                           "heure": now.strftime("%H:%M"),
                           "date": now.strftime("%d/%m/%Y"),
                           "decalage": now.strftime("UTC%z")})
        except Exception:
            result.append({"ville": nom, "heure": "inconnu",
                           "date": "", "decalage": ""})
    return result


def system_monitor(db) -> dict:
    """Moniteur système réel : ce qui est mesurable, sinon inconnu."""
    info = {
        "Plateforme": f"{platform.system()} {platform.release()}",
        "Python": sys.version.split()[0],
        "Processeurs logiques": os.cpu_count() or "inconnu",
        "Charge moyenne (1 min)": "inconnu",
        "Mémoire totale": "inconnu",
        "Mémoire disponible": "inconnu",
        "Disque libre (données)": "inconnu",
        "Taille de la base": "inconnu",
        "Uptime machine": "inconnu",
    }
    try:
        info["Charge moyenne (1 min)"] = round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        pass
    try:
        meminfo = Path("/proc/meminfo").read_text(encoding="utf-8")
        values = {}
        for line in meminfo.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] in ("MemTotal:",
                                                "MemAvailable:"):
                values[parts[0]] = int(parts[1]) * 1024
        if "MemTotal:" in values:
            info["Mémoire totale"] = _human_bytes(values["MemTotal:"])
        if "MemAvailable:" in values:
            info["Mémoire disponible"] = \
                _human_bytes(values["MemAvailable:"])
    except (OSError, ValueError):
        pass
    try:
        path = Path(str(db.path))
        if str(path) != ":memory:":
            info["Disque libre (données)"] = _human_bytes(
                shutil.disk_usage(str(path.parent)).free)
            info["Taille de la base"] = _human_bytes(db.size_bytes())
    except Exception:
        pass
    try:
        secondes = float(Path("/proc/uptime").read_text()
                         .split()[0])
        jours, reste = divmod(int(secondes), 86400)
        heures, reste = divmod(reste, 3600)
        info["Uptime machine"] = f"{jours} j {heures} h {reste // 60} min"
    except (OSError, ValueError, IndexError):
        pass
    return info


def _human_bytes(nombre) -> str:
    """Octets en unité lisible (Kio/Mio/Gio/Tio)."""
    valeur = float(nombre)
    for unite in ("o", "Kio", "Mio", "Gio", "Tio"):
        if valeur < 1024 or unite == "Tio":
            return f"{valeur:.1f} {unite}" if unite != "o" \
                else f"{int(valeur)} o"
        valeur /= 1024
    return f"{valeur:.1f} Tio"


def sha256_text(text) -> dict:
    """Empreinte SHA-256 d'un texte collé (borné à 100 000 caractères)."""
    raw = str(text or "")
    if len(raw) > 100000:
        raise V101Error("Texte trop long (100 000 caractères max).")
    if not raw:
        raise V101Error("Collez un texte à hacher.")
    return {"SHA-256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            "Caractères": len(raw),
            "Octets UTF-8": len(raw.encode("utf-8"))}
