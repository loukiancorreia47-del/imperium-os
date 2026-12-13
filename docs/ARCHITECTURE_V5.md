# IMPERIUM OS V5 — architecture et journal de qualité

Version 5.0.0, schéma de base v6. Python bibliothèque standard uniquement,
SQLite locale, aucune ressource externe. Migration v3.0 → V5 automatique,
sans perte, testée.

## Nouvelles capacités (toutes réelles, locales)

| Module | Route | Ce que ça fait |
|---|---|---|
| Centre V5 | `/v5` | Vue d'ensemble des modules V5 avec chiffres réels |
| Objectifs impériaux | `/goals` | Objectifs par projet, étapes cochables, progression calculée |
| Maintenance | `/maintenance` | Équipements, interventions, préventif par échéance, KPI (registre vide au départ : rien d'inventé) |
| Calendrier impérial | `/calendar` | Mois complet (événements + tâches + maintenances), export `.ics` |
| Statistiques | `/stats` | Agrégats réels, activité 30 jours, exports CSV par module |
| Automatisations | `/automations` | Règles si → alors (échéances, maintenance, objectifs), alertes anti-doublon |
| Qualité et intégrité | `/quality` | `integrity_check`, clés étrangères, auto-réparation sûre, journal de qualité |
| Concentration | `/focus` | Minuteur, sessions enregistrées, statistiques |
| Écran mural | `/wall` | Horloge plein écran, indicateurs, objectifs en cours |
| Recherche plein texte | `/fulltext` | FTS5 (accents facultatifs, pertinence BM25, extraits), repli LIKE honnête si FTS5 absent |

Code : `empire50.py` (service), `views50.py` (pages), `web50.py` (routage).
Permissions : lecture pour tous les rôles authentifiés ; gestion
EMPEREUR/ADMINISTRATEUR ; qualité, automatisations et exports EMPEREUR seul.

## Boucles d'audit de la nuit du 2026-12-13

### Boucle 1 — Fonctionnalités V5
Socle ci-dessus + 19 tests (service + web), migration testée.

### Boucle 2 — Sécurité (audit complet, défauts corrigés)
- **H1** Force brute TOTP : 5 échecs maximum par session de connexion,
  liaison à l'adresse IP, anti-rejeu des codes (compteur consommé).
- **H2** Renseignement : la mémoire unifiée et le chat ne livrent plus les
  dossiers de renseignement aux comptes sans `intel.view`.
- **H3** Mise à jour ZIP : bornes anti zip-bomb (50 Mio / 200 Mio / 20 Mio
  par fichier), rejet des chemins `..`, périmètre de fichiers restreint,
  extraction en zone tampon vérifiée puis bascule, `data/` jamais touché.
- **H4** Gardes `must_change_password`/siège appliquées aux uploads
  multipart et à WebAuthn ; les clés biométriques sont révoquées lors des
  réinitialisations de mot de passe et de 2FA.
- **H5** Un seul EMPEREUR garanti par index unique partiel en base
  (anti-course sur `/setup`).
- **M1** Mode siège : API suspendue, sessions de coffre purgées.
- **M2** Permissions : suppression de tâche et génération de chronique
  réservées aux gestionnaires.
- **M3** Audit détaillé réservé à `audit.view` (salle de contrôle, briefing).
- **M4** Télécommande (presse-papier/fichiers) réservée
  EMPEREUR/ADMINISTRATEUR.
- **M5** API expurgée (ni audit, ni sessions, ni notes du personnel),
  auteur des écritures API forcé et non usurpable.
- **M6** Coffre : blocage 15 minutes après 5 échecs, expiration absolue
  plafonnée à 30 minutes.
- **M7** Pont Impérial signé HMAC-SHA256 avec clé partagée locale ;
  import refusé si empreinte ou signature invalide ; documents
  confidentiels exclus de l'export (y compris leurs traces d'audit).
- **M8** En-tête Host validé (loopback, IP privées, localhost, .local) :
  anti DNS-rebinding. Avertissement explicite au démarrage hors loopback
  en HTTP clair ; HTTPS local disponible (`--cert/--key`).
- **M9** Bornes partout : Content-Length protégé, timeout socket,
  lectures Ollama/GitHub bornées, décompression PDF bornée, profondeur
  CBOR limitée, défis WebAuthn expirés purgés, multipart sans corruption
  binaire.
- **M10** Liaison Ollama locale uniquement (loopback/LAN privé/.local,
  link-local refusé), redirections non suivies, modèles validés partout,
  installation de modèle limitée à la bibliothèque Ollama.
- Divers : énumération par timing neutralisée (PBKDF2 factice), codes de
  secours renforcés (~60 bits), mots de passe courants refusés et longueur
  bornée, itérations PBKDF2 bornées à la vérification, documents/décisions
  en corbeille illisibles par ID, liens protocol-relative refusés.

### Filet de sécurité global
Toute exception inattendue produit désormais une page d'erreur propre en
français (500 journalisée dans l'audit), jamais une connexion coupée en
silence.

### Boucle 3 — Flux, webhooks, robustesse, interface
- **Chat 7874 en flux** (`/chat/stream`, NDJSON chunked) : fragments du
  modèle local affichés en direct, sources de la mémoire unifiée en fin
  de réponse, repli système étiqueté si le flux échoue, historique et
  audit identiques au chat classique.
- **Page Webhooks signés** (`/webhooks`, EMPEREUR) : création avec secret
  affiché une seule fois, test réel, activation/désactivation,
  suppression ; test refusé sur webhook désactivé.
- **Robustesse testée** (`tests/test_robustness_v5.py`) :
  sauvegarde → restauration de bout en bout, base en `0600`, purge des
  tentatives anciennes, 6 fils × 10 écritures concurrentes sans erreur,
  entrées géantes bornées, `LIKE` littéral (`%`/`_` ne sont plus des
  jokers), clôture de scrutin normalisée en UTC, import de dossier sans
  suivre les liens symboliques ni les fichiers > 2 Mio.
- **Hygiène base** : purge bornée au démarrage (tentatives > 30 jours,
  sessions et défis expirés), permissions `0600` sur base/WAL/SHM.
- **Interface** : tableaux défilants sur mobile, cibles tactiles 40 px,
  `prefers-reduced-motion`, feuille d'impression, zéro débordement
  horizontal visé.
- **Fuzzing** : 3 600 entrées aléatoires sur objectifs, maintenance,
  calendrier, recherche, automatisations — 0 crash, intégrité saine.
- **Performance mesurée** (200 décisions, 100 objectifs, 50 équipements) :
  initialisation base neuve 22 ms, statistiques 17 ms médiane, recherche
  plein texte 4 ms, intégrité 7 ms, export CSV 2 ms.

### Boucle 4 — Intégration des audits robustesse / interface / tests
- **Restauration validée** : intégrité + version + table `users` vérifiées
  avant bascule ; sauvegarde corrompue rejetée et conservée
  (`restauration-refusee-*.db`), base actuelle intacte, WAL/SHM purgés,
  écriture du pending atomique avec `fsync`.
- **Pont** : validation typée du payload avant toute écriture (refus en
  bloc, jamais d'import à moitié) ; import dossier borné (50 fichiers,
  5 Mio, sans symlink, un fichier fautif n'avorte plus le lot).
- **Performance** : icônes PWA en cache mémoire, gzip HTML/JSON,
  réglages Ollama filtrés en SQL, index supplémentaires idempotents,
  recherche mémoire unifiée bornée et pré-normalisée.
- **Interface** : barre latérale défilante (46 liens, déconnexion
  accessible), navigation mobile horizontale, thème clair re-contrasté
  (alertes, badges, chat, trône), `--faint` renforcé, `<nav>` +
  `aria-current`, alertes `role=alert/status`, chat `role=log`,
  association label↔champ, anti-double-soumission, confirmation des
  actions destructrices.
- **Hygiène** : `.gitignore` complet (bases, WAL, exports Pont,
  sauvegardes, secrets), `_clean` tolérant aux types JSON inattendus.

## Robustesse base de données
`busy_timeout` 10 s, WAL + `synchronous=NORMAL`, cache 8 Mio, index de
performance V5, auto-vérification d'intégrité affichée au démarrage et sur
`/quality`, auto-réparation sûre (optimisation, statistiques, purge des
sessions expirées, reconstruction de l'index de recherche — jamais de
suppression de données métier).

## Installation
`INSTALLER.bat` vérifie Python (≥ 3.10), les fichiers, crée `data/`,
teste les modules et pose un raccourci bureau. `DEMARRER_IMPERIUM_OS.bat`
lance le serveur et ouvre le navigateur. Aucune dépendance à installer.

## Limites honnêtes
- HTTPS : disponible avec un certificat fourni par l'utilisateur
  (auto-signé accepté par le navigateur après avertissement) ; pas de
  certificat automatique.
- La signature du Pont exige de transmettre la clé partagée une fois à
  l'Ordinateur Impérial externe (page Pont Impérial).
- FTS5 dépend du SQLite de la machine ; repli LIKE sinon, affiché.
- WebAuthn : attestation `none`, ES256 ; contexte sécurisé parfois exigé
  par le navigateur.
