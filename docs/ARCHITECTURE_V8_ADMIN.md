# IMPERIUM OS V8.0 — domaine B : administration / maturité

Python bibliothèque standard uniquement, SQLite locale, aucune ressource
externe. Module **livré et testé, en attente de branchement applicatif**
par le coordinateur : aucun fichier existant n'a été modifié par ce
domaine, aucune route n'est encore exposée dans le site. Statuts
honnêtes : ce qui est « livré » n'est pas dit « branché ».

Fichiers du domaine (nouveaux uniquement) :

- `src/imperium_os/empire80_admin.py` — service + fonctions pures.
- `src/imperium_os/views80_admin.py` — pages (corps HTML, layout par
  `web.py`), échappement systématique, aucun `style=` inline (CSP V7.5),
  jauges `u-w-*`, sparklines SVG sans animation
  (`prefers-reduced-motion` respecté par construction), libellés
  textuels systématiques (jamais la couleur seule).
- `tests/test_v8_admin.py` — 27 tests.
- `docs/ARCHITECTURE_V8_ADMIN.md` — ce document.

Conception (même contrat que V7.5) : fonctions pures prenant une
connexion `sqlite3` (`conn` en premier argument), qui ne commitent pas ;
`V80AdminService` est l'adaptateur `Database` (une transaction par
opération, audit compris). `ensure_schema(conn)` crée les tables `v80_*`
de façon additive et idempotente, sans toucher `PRAGMA user_version` :
le passage en **schéma v12** appartient au coordinateur
(`migrate_v12_admin = ensure_schema`).

## Fonctionnalités livrées

1. **Centre d'administration** (`admin_overview`) : version (paramètre
   ou `__version__` du paquet), schéma, comptes par rôle/actifs,
   sessions actives/expirées, taille et nombre de tables, sauvegardes
   (total, dernière, âge), intégrité (`quick_check` + clés étrangères),
   maintenance, rétention, onboarding, nombre d'alertes. **Aucun
   secret** : aucune valeur de `settings`, aucun hash, aucun jeton
   (testé avec un secret canari).
2. **Rétention des données** : 8 catégories réelles (sessions expirées,
   tentatives de connexion ≥ 30 j, notifications lues, tâches terminées
   ≥ 90 j archivables, notes en corbeille, messages supprimés des deux
   côtés, documents archivés ≥ 365 j, journal d'audit ≥ 365 j).
   Politique par catégorie (durée bornée 1–3650 j selon minimums,
   action `archiver`/`purger`, activation). Simulation par défaut,
   application bornée à 500 lignes par lot, journalisée
   (`v80_retention_runs` + audit en compteurs). **Jamais de purge sans
   confirmation explicite** (`confirm_purge=True`, EMPEREUR seul) ;
   documents de la catégorie « 11 — Documents confidentiels » exclus
   par construction, coffre-fort et comptes hors de portée.
3. **Conformité** : export JSON des données personnelles d'un compte
   (profil sans hash/TOTP/codes, tâches, notes, messages internes le
   concernant, notifications, historique 7874), borné à 1000 éléments
   par rubrique avec troncature signalée, expurgé des secrets et des
   données d'autrui. Soi-même pour tous les rôles, autrui pour
   l'EMPEREUR seul. **Effacement préparé** : rapport d'impact
   (compteurs, éléments protégés, bloqueurs — compte EMPEREUR —,
   étapes requises), `suppression_effectuee: False` toujours : aucune
   suppression aveugle, l'acte reste séparé et validé par Sa Majesté.
   Demandes journalisées dans `v80_privacy_requests` (compteurs seuls).
4. **Maintenance planifiée** : fenêtre bornée à 72 h, anti-chevauchement,
   message aux utilisateurs (jamais journalisé dans l'audit),
   `maintenance_gate(conn, user)` à brancher dans le dispatch — pendant
   la fenêtre seuls les EMPEREUR passent —, levée automatique à la fin
   de fenêtre, annulation manuelle, audit `v80.maintenance.*`.
5. **Statut interne** (`internal_status`) : base, intégrité, Ollama
   **étiqueté**, Pont Impérial, sauvegardes, maintenance. Aucun appel
   réseau dans le module : sondes Ollama/Pont injectables par le
   coordinateur (`True`/`False`/`None`) ; sans sonde, l'état dit
   « configuré, non testé » ou « non configuré » — jamais « en ligne »
   sans preuve. La clé du Pont n'est jamais lue en valeur, seule sa
   présence compte.
6. **Métriques de santé historisées** : échantillons (taille base,
   comptes actifs, sessions actives, erreurs 24 h depuis l'audit, âge
   de sauvegarde, intégrité), rétention propre 180 jours / 2000 lignes,
   historique borné prêt pour les mini-graphiques SVG des vues
   (ligne or + aire, valeurs exactes en libellé accessible).
   `record_health_sample(conn, user=None)` : appel interne de
   l'ordonnanceur ; avec utilisateur, permission métriques exigée.
7. **Alertes proactives 7874** sur données réelles uniquement :
   sauvegarde absente/ancienne (> 48 h attention, > 7 j critique),
   intégrité dégradée (critique), échéances dépassées / sous 24 h,
   maintenance en cours ou proche (< 24 h), erreurs répétées
   (≥ 20 événements erreur/échec/blocage sur 24 h). Niveaux
   `info`/`attention`/`critique`, triées par gravité. Aucune donnée
   source saine = aucune alerte (testé).
8. **Onboarding guidé + tour interactif** : 8 étapes (bienvenue,
   tableau de bord, tâches/notes, documents, 7874, sécurité, données
   personnelles, fin), progression persistée par utilisateur
   (`v80_onboarding`), reprise après pause, navigation libre entre
   étapes, fin journalisée, recommencement. Routes des modules
   concernés indiquées à chaque étape.
9. **Licences/mentions** : Python stdlib uniquement (licence PSF de
   l'interpréteur), SQLite domaine public, Ollama optionnel local non
   embarqué, aucune ressource externe, données locales.
   **Licence du projet : à définir par Sa Majesté** — affichée comme
   telle, rien n'est inventé.

## Permissions (`PERMISSIONS_V80_ADMIN`, à fusionner)

| Permission | EMPEREUR | ADMINISTRATEUR | AGENT |
|---|---|---|---|
| `admin.center.view`, `admin.metrics.view`, `admin.alerts.view`, `admin.retention.view` | oui | oui | non |
| `admin.retention.manage`, `admin.retention.purge`, `admin.maintenance.manage`, `privacy.export.manage` | oui | non | non |
| `admin.status.view`, `admin.maintenance.view`, `privacy.export.own`, `privacy.erasure.prepare`, `onboarding.use`, `legal.view` | oui | oui | oui |

Sans fusion dans `identity.PERMISSIONS`, le service retombe sur cette
table (rôle + permissions identity si importables) et vérifie chaque
opération côté service.

## Points d'intégration (coordinateur)

1. **Schéma v12** : dans `Database.initialize`, si `version < 12` :
   `empire80_admin.ensure_schema(conn)` puis `SCHEMA_VERSION = 12`
   (coordonner avec les autres domaines V8 : un seul incrément).
2. **Permissions** : fusionner `PERMISSIONS_V80_ADMIN` dans
   `identity.PERMISSIONS` (même patron que `PERMISSIONS_V75`) ; ajouter
   les permissions sensibles (`admin.retention.purge`,
   `privacy.export.manage`, `admin.maintenance.manage`) à
   `empire75.NEVER_DELEGABLE` si la délégation ne doit pas les couvrir
   (recommandé).
3. **Routes proposées** (nouveau `web80_admin.py` ou dispatch existant,
   CSRF vérifié par `web.py`, Post/Redirect/Get) :
   - GET `/v80/admin` (`admin.center.view`) → `overview_page`
   - GET `/v80/admin/statut` (`admin.status.view`) → `status_page`
     (injecter les sondes Ollama/Pont réelles si disponibles)
   - GET `/v80/admin/alertes` (`admin.alerts.view`) → `alerts_page`
   - GET `/v80/admin/metriques` (`admin.metrics.view`) →
     `metrics_page` ; POST `/v80/admin/metriques/relever`
   - GET `/v80/admin/retention` (`admin.retention.view`) →
     `retention_page` (fournir `previews` par catégorie) ;
     POST `/v80/admin/retention` (politique),
     POST `/v80/admin/retention/appliquer` (`mode=simulation|appliquer`,
     `confirm_purge=1` exigé pour purger)
   - GET/POST `/v80/confidentialite` ; POST
     `/v80/confidentialite/export` (répondre le JSON de
     `export_personal_json` en pièce jointe
     `imperium-os-mes-donnees.json`, `Cache-Control: no-store`) ;
     POST `/v80/confidentialite/effacement` → `privacy_page(report=…)`
   - GET `/v80/admin/maintenance` (`admin.maintenance.view`) →
     `maintenance_page` ; POST `/v80/admin/maintenance`,
     POST `/v80/admin/maintenance/annuler`
   - GET `/v80/onboarding` (`onboarding.use`) → `onboarding_page` ;
     POST `/v80/onboarding/demarrer|avancer|etape|pause`
   - GET `/v80/mentions` (`legal.view`) → `legal_page`
4. **Gate maintenance** : dans le dispatch authentifié de `web.py`,
   avant les routes métier : `autorise, message =
   service.maintenance_gate(user)` ; si refus, servir
   `views80_admin.maintenance_blocked_page(message)` (HTTP 503).
   Liste blanche à décider par le coordinateur : connexion, statut
   interne, mentions. L'EMPEREUR n'est jamais bloqué.
5. **Navigation** : entrées `NAV_ITEMS` depuis `views80_admin.NAV80`
   avec les permissions ci-dessus ; aide : ajouter les sujets
   correspondants à `guide.TOPICS`.
6. **Ordonnanceur** : relevé de métriques périodique
   (`service.record_sample()` sans utilisateur, ex. horaire) et, si
   Sa Majesté le valide, simulation de rétention périodique (jamais
   d'application automatique de purge).
7. **Version** : passer `app_version="8.0.0"` à `V80AdminService`
   quand le paquet passera en V8.0.

## Limites honnêtes

- Module livré non branché : aucune route, navigation ni gate n'est
  actif tant que le coordinateur n'a pas fait l'intégration ci-dessus.
- Statut Ollama/Pont sans sonde injectée : « inconnu — non testé »,
  volontairement ; ce module ne fait aucun appel réseau.
- Export borné à 1000 éléments par rubrique (troncature signalée) ;
  tâches/notes rattachées par `created_by` (nom d'utilisateur), faute
  de clé étrangère compte dans ces tables historiques.
- Effacement : préparation seulement ; la suppression/anonymisation
  effective, rubrique par rubrique, reste à implémenter comme acte
  séparé validé par Sa Majesté.
- Rétention : application manuelle bornée par lots de 500 ; pas
  d'automatisation de purge (choix de sécurité).
- Alertes calculées à la demande, non poussées en notification
  (branchement possible sur le centre V7.5 par le coordinateur).
- Licence du projet non définie : affichée « à définir par Sa Majesté ».

## Tests

`tests/test_v8_admin.py` : 27 tests (schéma idempotent/rollback,
permissions, centre sans secret canari, rétention
validation/simulation/archivage/purge confirmée/confidentiels
protégés, export expurgé et droits, effacement préparé sans
suppression, maintenance blocage/levée automatique/validation, statut
honnête avec et sans sondes, métriques et leur rétention, alertes
réelles sans fausse alerte, onboarding reprise/fin, mentions, vues
sans `style=` ni ressource externe, échappement, SVG accessible).
Base temporaire hors `data/`, nettoyée après chaque test.
