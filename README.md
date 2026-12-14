# IMPERIUM OS

Environnement informatique impérial modulaire de Sa Majesté Impériale Loukian, 150e Empereur.
Responsable : Gardien des Systèmes (G-002), sous l'Ordinateur Impérial 7874.
Devises : « Vie, peuple ensemble » · « Comprendre. Analyser. Organiser. Exécuter. Vérifier. Archiver. »

## V10.0 — version finale « Le Trône achevé », Édition souveraine (2026-12-14)

Ordres de Sa Majesté du 14 décembre au soir : « la version finale,
le boss de fin, le vrai logiciel, le truc fini », puis « 50
nouveautés et des vraies fonctionnalités utiles », « des systèmes
qui m'aideraient dans ma vie courante », « une refonte graphique
totale comme un vrai logiciel » et « des effets spéciaux, des
animations, des transitions, des vrais trucs chouettes et classe ».

Livré : **100 nouveautés** listées une à une dans `/v10/nouveautes` —
**44 modules de vie courante et d'Empire** (habitudes, routines,
plan de journée, frigo anti-gaspi, factures, véhicule, congés,
horaires de travail, pièces détachées, abonnements, trésor,
ambassades…), page **Aujourd'hui** qui assemble la journée réelle,
semaine et calendrier unifiés, **flashcards Leitner**, calculateurs
industriels (MTBF/MTTR, TRS, électricité), convertisseur d'unités,
mots de passe, QR code, horloge mondiale, moniteur système réel,
**graphiques SVG sur données réelles**, kanban, matrice
d'Eisenhower, recherche globale, rapport hebdomadaire, import/export
CSV, pack de démarrage, **4 thèmes**, accessibilité persistée,
**refonte graphique totale** (verre, or liquide, cartes modernes)
et **effets spéciaux** (entrées décalées, particules dorées,
reflets, compteurs animés — coupables par « mouvement réduit »).
Le tout couronne les générations précédentes : centre final
`/v10`, audit de préparation à score transparent, sceaux chaînés
SHA-256 (EMPEREUR seul), manifeste final vérifiable. Schéma v14
additif, migration V8.0.2 → V10.0 sans perte, données de modules
bornées à chaque compte. Détail : `docs/ARCHITECTURE_V10.md`.

## V8.0.2 — code contrôlé, beau et compréhensible (2026-12-13)

Ordre de Sa Majesté : « Contrôle tout ton code, regarde les
erreurs et fais un code plus beau, plus esthétique, et fais en
sorte que n'importe qui peut comprendre le code. » Audit complet
des 51 modules en six domaines, défauts réels corrigés chacun
avec test (dont un contournement SSRF webhook par formes
d'IP numériques, une action d'automatisation qui échouait
toujours en silence, des liens `javascript:` encore possibles
dans d'anciennes vues), docstrings françaises simples sur
**toutes** les fonctions publiques, commentaires « pourquoi »,
et `docs/GUIDE_LECTURE_CODE.md` pour comprendre l'architecture
en 30 minutes. Comportement inchangé hors corrections
documentées ; schéma v12 inchangé. Détail :
`docs/LISIBILITE_V8_0_2.md`.

## V8.0.1 — boucle graphique du garde-fou 07 h 10 (2026-12-13)

Audit adversarial (graphisme, accessibilité, sécurité) puis
corrections prouvées par `tests/test_v801_graphique.py` : intro non
clippée sur écrans bas, focus confiné et contenu `inert` pendant
l'allumage, écran TOTP en design V8, scènes 3D tactiles (pincement
réel, molette = scroll de page, canvas non réalloué à chaque
frame), CSS V8 servi une seule fois, thèmes solstice/anniversaire
et thème personnalisé branchés sur les composants V8 (AAA calculé),
tableaux et sous-navigation accessibles, compteurs honnêtes (règne
150 non forcé, délégations comptées en SQL complet), durcissement
(href protocole-relatif, expurgation de secrets, identifiants
bornés). Schéma v12 inchangé, installation inchangée.

## V8.0 — graphique total « Obsidienne & or liquide » (2026-12-13)

Détail : `docs/ARCHITECTURE_V8.md`, sécurité : `docs/SECURITE_V8.md`.
Version 8.0.0 à la livraison, schéma v12 additif (tables `v80_*`),
migration V7.5 → V8.0 sans perte, testée.

- **La claque à l'allumage** : intro cinématique et écrans
  d'entrée refondus, direction artistique « Obsidienne & or
  liquide » sur toutes les pages (blason décliné, 75 icônes,
  motifs, jetons par thème, contrastes AAA prouvés), atelier
  `/v80` aux compteurs réels, scènes 3D trône/réseau/règnes
  (données réelles, inconnus À VÉRIFIER, repli 2D + texte).
- **Administration et cœur** : centre d'administration, statut,
  alertes 7874, métriques historisées, rétention simulée avant
  application, maintenance planifiée avec gate 503, export
  personnel et effacement préparé, onboarding, mentions ;
  archive froide chiffrée EMPEREUR seul, délégations
  multi-permissions, journal instrumenté chaîné, mural persisté,
  graphiques d'activité.
- **Sécurité** : défauts D1–D5 corrigés et tests inversés (nonce
  CSP à marqueur serveur, href en liste blanche, journal non
  forgeable, délégation éteinte à la rétrogradation, différées
  invisibles avant livraison) ; CSP toujours sans
  `unsafe-inline`. Limites honnêtes dans le document
  d'architecture (rendu navigateur non exécuté ici, index de
  recherche profonde non alimenté automatiquement).

## V7.5 — nuit du 2026-12-13 (profondeur produit)

Détail : `docs/ARCHITECTURE_V7_5.md`. Version 7.5.0, schéma v11
additif (tables `v75_*`), migration V7.0 → V7.5 sans perte.

- **Profondeur produit `/v75`** : centre de notifications unifié
  (préférences par catégorie/canal, heures calmes, résumé
  quotidien idempotent, maintenance horaire sur l'ordonnanceur),
  versions de documents avec diff et restauration, modèles de
  documents/décrets à variables, signatures multiples ordonnées
  (empreinte SHA-256, refus motivé), délégations temporaires de
  permissions bornées/révocables/auditées, journal des
  changements par objet, statistiques d'usage agrégées sans
  contenu.
- **CSP sans style inline** : vues sans attribut `style=`
  (classes CSS utilitaires), `style-src-attr 'none'` — plus aucun
  `'unsafe-inline'` dans la politique ; mural configurable
  (rotation, panneaux, alertes opt-in) et thème personnalisé avec
  option stricte AAA 7:1.
- **Durcissement** : pentest des nouveautés V7 et correctifs
  `hardening75` testés ; 3D V7.5 (robustesse, qualité adaptative).
- **Modules livrés** : chiffrement des fichiers gérés
  (`files_crypto75`, construction maison documentée, pas un
  algorithme standardisé) et recherche fédérée étendue à curseur
  (`search75`, au-delà du plafond V7) — branchement applicatif
  par l'intégrateur parallèle, limites honnêtes dans le document
  d'architecture.

## V7.0 — nuit du 2026-12-13 (autonomie et finition produit)

Détail : `docs/ARCHITECTURE_V7.md`.

- **Autonomie `/v70`** : ordonnanceur de fond idempotent
  (récurrences, rappels, rapports, règles, quotas), règles
  avancées ET/OU anti-boucle, rapports programmés archivés
  SHA-256, centre des automatisations, historique par
  utilisateur exportable, quotas/disque réels, archivage froid
  vérifié, recherche fédérée à facettes.
- **3D étendue** : relief en indicateur d'activité étiqueté sur
  données réelles, transitions caméra, visite guidée `/3d/visite`,
  données économie/maintenance/activité en 3D `/3d/donnees`,
  budget de sommets et génération mesurée.
- **Sécurité** : nonce CSP (`'unsafe-inline'` éliminé pour
  scripts et styles, reste les attributs `style=`), en-têtes
  keep-alive corrigés, secrets TOTP scellés, DoS bornés.
- **Accessibilité AAA mesurée** (7:1 sur 6 thèmes), thèmes
  saisonniers Solstice et Anniversaire du règne (manuels),
  mural amélioré, guide V6.5/3D/sécurité.
- Migration V6.5 → V7.0 (schéma v10 additif) sans perte, testée.

## V5.5 « Sans relâche » — nuit du 2026-12-13

Reprise immédiate après sanction impériale sur la V5 jugée
insuffisante : boucles audit → correction → fonctionnalités →
vérification. Détail : `docs/ARCHITECTURE_V5_5.md`.

- **Nouveaux modules /v55** : messagerie interne, fichiers gérés
  (quotas, signatures, SHA-256), documents riches Markdown sûr
  versionnés, tableau de bord personnalisable (glisser-déposer +
  clavier), thèmes personnalisés globaux (contraste AA imposé),
  automatisations visuelles sans `eval`, rapports PDF stdlib,
  graphiques SVG, import/export universel, journal filtrable,
  centre d'aide cherchable, file des Gardiens avec runner Ollama
  réel ou attente honnête.
- **Restes V5 fermés** : pagination données + UI branchée,
  transactions multi-étapes avec savepoints, palette Ctrl+K modale
  accessible, Post/Redirect/Get, labels serveur, recherche mémoire
  indexée FTS5 (×57 mesuré), HTTPS local guidé (certificat ECDSA
  stdlib, `--make-cert`/`--check-tls`), signature de mise à jour
  HMAC branchée, assistant d'installation `/install-guide`.
- **Robustesse** : fuzzing ≈ 4 700 cas sans crash, intégrité au
  démarrage, récupération après crash, contrastes AA vérifiés.
- Migration automatique V5 → V5.5 (schéma v7) sans perte, testée.
- **Guide intégré `/aide`** : aide cherchable par mot-clé (accents
  facultatifs) couvrant chaque module en pas à pas, assistant de
  première configuration en liste de contrôle interactive (coches non
  enregistrées, limite affichée), contenu embarqué sans ressource
  externe (`src/imperium_os/guide.py`). Complète le centre d'aide V5.5
  `/v55/help` (sujets courts, favoris) sans le remplacer.
- **Documentation utilisateur** : `docs/GUIDE_UTILISATEUR.md` (chaque
  module, pas à pas), `docs/DEPANNAGE.md` (chat Ollama, Pont, mise à
  jour, sauvegarde, ports, Windows), en plus de
  `docs/INSTALLATION_WINDOWS.md`, `docs/PONT_IMPERIAL.md`, `docs/API.md`.

## V6.5 — nuit du 2026-12-13 (intelligence, 3D, sécurité maximale)

Détail : `docs/ARCHITECTURE_V65.md`, sécurité : `docs/SECURITE_V65.md`.

- **Intelligence `/v65`** : suggestions de 7874 sourcées, résumés
  extractifs étiquetés, recherche sémantique Ollama locale (repli
  lexical étiqueté), récurrences idempotentes, rappels intelligents,
  tableaux par rôle, bureau de l'Empereur, présentation plein écran.
- **Empire en 3D `/3d`** : globe WebGL maison, hiérarchie 3D,
  150 règnes en hélice, carte en relief, salle du trône navigable ;
  repli 2D et alternative texte, aucun lieu réel inventé.
- **Sécurité maximale** : audit intégré `/securite` scoré sans faux
  vert, CSP/en-têtes resserrés, politique de mots de passe,
  anomalies, scellement des secrets, sauvegarde chiffrée par défaut
  proposée, pentests automatisés.
- **Restes V6 fermés** : Pont borné, WebAuthn HTTPS réel,
  enrôlement avec mot de passe, TOTP non rejouable, toasts/
  squelettes branchés, import documents/objectifs, purge corbeille
  double validation, lanceur sondé.
- Migration V6.0 → V6.5 (schéma v9 additif) sans perte, testée.

## V6.0 — nuit du 2026-12-13 (boucles en boucle)

Quatre boucles intégrées, détail : `docs/ARCHITECTURE_V6.md`.

- **Profondeur produit `/v60`** : favoris et épingles, commentaires sur
  décisions/documents, historique par objet, vues enregistrées, import
  guidé CSV/JSON avec aperçu (4 cibles, aucune écriture avant
  confirmation), notifications temps réel SSE + repli polling,
  corbeille globale unifiée, six listes triables/filtrables.
- **Design system CSS60** : composants et états complets, modale de
  confirmation accessible (plus de `confirm()` natif), toasts,
  squelettes, contrastes WCAG AA mesurés sur les 4 thèmes.
- **Sécurité adversariale** : fuites FTS/audit vers les AGENT fermées,
  secret webhook aléatoire 256 bits, chat en flux réparé, rejeu TOTP
  parallèle sérialisé, injections CSV/ICS neutralisées, matrice de
  permissions et inventaire CSRF automatisés, fuzzing HTTP.
- **Tests/docs** : lanceur parallèle stdlib (PBKDF2 réel inchangé),
  guide utilisateur et dépannage complets, aide intégrée `/aide`.
- Migration V5.5 → V6.0 (schéma v8 additif) sans perte, testée.

## V5 — livrée localement (nuit du 2026-12-13)

Sur ordre de Sa Majesté : nouvelles fonctionnalités, stabilisation et
boucles d'audit → correction → vérification jusqu'au matin, objectif
dépasser un logiciel d'entreprise. Détail : `docs/ARCHITECTURE_V5.md`,
installation : `docs/INSTALLATION_WINDOWS.md`.

- **Nouveaux modules** : Centre V5, **objectifs impériaux** (étapes,
  progression calculée), **maintenance** réelle (équipements,
  interventions, préventif par échéance, KPI — registre vide au départ,
  rien d'inventé), **calendrier impérial** + export `.ics`,
  **statistiques** et exports CSV, **automatisations** si → alors
  anti-doublon, **qualité et intégrité** (auto-réparation sûre, journal
  de qualité), **concentration**, **écran mural**, **recherche plein
  texte FTS5**, **webhooks signés HMAC**.
- **Chat 7874 en flux** : la réponse du modèle local s'écrit en direct
  dans le navigateur (NDJSON), repli système étiqueté en cas d'échec.
- **Sécurité durcie** (audit complet) : anti-force-brute TOTP + anti-rejeu,
  renseignement fermé aux AGENT, mise à jour ZIP bornée et confinée,
  Pont Impérial **signé HMAC** (clé partagée, confidentiel exclu),
  en-tête Host validé anti DNS-rebinding, liaison Ollama locale
  uniquement, coffre bloqué après 5 échecs, mode siège étendu, API
  expurgée, bornes anti-DoS partout, page d'erreur 500 propre.
- **Robustesse** : `busy_timeout`, index de performance, auto-vérification
  d'intégrité au démarrage, base en `0600`, purges bornées,
  sauvegarde/restauration et concurrence testées, fuzzing 3 600 entrées
  sans crash.
- **Installation** : `INSTALLER.bat` (vérifications + raccourci bureau),
  lanceur renforcé, HTTPS local optionnel (`--cert/--key`),
  avertissement explicite hors loopback en HTTP clair.
- Migration automatique v3.0 → V5 (schéma v6) sans perte, testée.

## v3.0 — MAXIMALE, livrée localement (2026-12-13)

Sur ordre de Sa Majesté (« je veux tout vraiment dans la V3, et même des
choses que je n'ai pas demandé, je les veux dedans, je veux un truc
maximal »). Détail et limites honnêtes : `docs/ARCHITECTURE_V3_0.md`.

- **Mémoire unifiée + Pont Impérial** : base de connaissance unique
  sourcée (décisions, archives, personnel, départements, chronologie,
  tâches, notes, chronique, Constitution), chat 7874 fondé sur cette base
  avec citations, contradictions signalées, export/import JSON haché
  bidirectionnel avec conflits arbitrés par Sa Majesté
  (`docs/PONT_IMPERIAL.md`), chronique quotidienne automatique.
- **Six Gardiens dans le site** (missions via Ollama ou attente étiquetée),
  **salle du Conseil**, **actions préparées depuis le chat** validées en
  un clic, jamais exécutées sans validation.
- **Utile au quotidien** : mise à jour GitHub en un clic prudente,
  sauvegarde quotidienne (rétention 30) + restauration guidée, diagnostic
  avec remèdes et vraie erreur Ollama, installation de modèle depuis le
  site, import en masse classé/dédoublonné, corbeille/versions/annulation,
  Bureau de l'Empereur, notes dictées, boîte de réception
  photo/PDF/texte/lien, presse-papier et fichiers PC ↔ téléphone + QR,
  résumés, modèle par tâche, lanceur `DEMARRER_IMPERIUM_OS.bat`.
- **Empire gouverné** : carte territoriale, économie, unités, renseignement
  (Salazar/MRI À VÉRIFIER), Constitution vivante 22 articles (article 2
  révisé), simulateur de crise et citoyens **SIMULATION étiquetée**, météo
  manuelle honnête.
- **Machine et présence** : NOVA OS intégré, surveillance PC, télécommande
  téléphone, WebAuthn best-effort réel, sauvegarde chiffrée exportable,
  vision/traduction par modèle local si installé, affiches SVG
  procédurales, mode trône, réveil vocal « 7874 », signature canvas,
  sécurité d'État (intrusions, mode siège, double validation).
- **Correctif chat (retour terrain v2.5)** : timeout de génération 300 s
  configurable, `keep_alive` 30 min, pré-chauffage à l'ouverture du chat,
  attente avec temps écoulé, contexte allégé, vraie cause d'erreur
  affichée à l'EMPEREUR et dans le Diagnostic.
- Migration automatique v2.5 → v3.0 sans perte.

## v2.5 — Salle de Contrôle Impériale, livrée localement (2026-12-12)

Sur ordre de Sa Majesté (« Oui, lancez cette v2.5 poussée au maximum ») :

- **Salle de contrôle** temps réel (état JSON authentifié, compteurs animés,
  flux d'événements, alertes, horloge), **briefing de 7874** à la connexion,
  **globe impérial** interactif en canvas (capitale à définir, marqueurs
  symboliques), **chronologie des 150 règnes** (faits validés seulement,
  18e/19e à valider, inconnus À VÉRIFIER, édition EMPEREUR).
- **Voix de 7874** dans le chat (micro et lecture via le navigateur, repli
  propre), **palette de commande Ctrl+K**, **mode OVERDRIVE** (sessions,
  révocation d'urgence, journal en direct — administration informatique,
  aucune légitimité politique).
- **Cérémonie de nomination** (contrat du Grand Chancelier issu du modèle
  archivé, acte numéroté et scellé, personnel + registre + archives),
  **documents officiels** (décrets/ordres numérotés, imprimable scellé,
  téléchargement), **vote mondial** (un vote par compte, dépouillement en
  direct, résultat archivé, choix jamais journalisé).
- **Coffre-fort impérial** chiffré au repos (PBKDF2 + flux HMAC-SHA256 +
  MAC, construction documentée ; mot de passe perdu = contenu perdu),
  **PWA installable** (manifest, icônes générées, hors-ligne sans données
  authentifiées en cache), **notifications internes** avec badge,
  **API impériale** à clés et scopes (`docs/API.md`), **thèmes** (noir/or,
  pourpre, OVERDRIVE rouge, clair) et **blason personnalisable**.
- Correctif retour terrain v2.0 : abandon de connexion du navigateur
  (WinError 10053) silencieux, sonde Ollama rapide (2 s, cache 5 s).
- Migration automatique v2.0 → v2.5. Détail : `docs/ARCHITECTURE_V2_5.md`.

## v2.0 — livrée localement (2026-12-12)

Sur ordre de Sa Majesté (« une V2 plus propre, graphiquement surtout »,
« une intro comme si c'était un vrai truc de ouf », « Pousse-le au max »,
« j'aimerais pouvoir te parler mais depuis le site ») :

- **Refonte graphique complète** : thème impérial noir/or, navigation
  latérale avec icônes SVG, blason impérial, badges de statut colorés,
  jauges, états vides, 404 impériale, responsive — zéro ressource externe.
- **Intro cinématique** à la connexion : blason animé, lignes de statut
  (« Ordinateur Impérial 7874 — démarrage des systèmes… », « Autorité
  impériale reconnue. »), barre de progression, bouton « Passer »,
  `prefers-reduced-motion` respecté, désactivable dans Mon compte.
- **Parler à 7874 depuis le site** (page « Parler à 7874 ») : historique
  par compte, **liaison Ollama locale** configurable par l'EMPEREUR dans
  Paramètres (défauts http://127.0.0.1:11434, modèle qwen2.5 — à ajuster
  au modèle réellement installé), prompt système 7874 avec compteurs
  réels, et **repli système honnête** si Ollama ne répond pas (état,
  compteurs, aide — jamais présenté comme une IA). Lecture seule : le
  modèle ne peut rien modifier.
- Migration automatique v1.0 → v2.0, CSP ajusté au minimum pour le
  JS/CSS inline (compromis documenté). Détail : `docs/ARCHITECTURE_V2_0.md`.

## v1.0 — livrée localement (2026-12-12)

Sur ordre de Sa Majesté (« Et fait la v1.0 »), le système complet :
comptes renforcés (changement de mot de passe, réinitialisation par
l'EMPEREUR avec changement forcé, **double authentification TOTP** +
codes de secours à usage unique, page « Mon compte ») ; **modules métier**
avec CRUD complet, permissions par rôle et audit de chaque écriture —
les **six départements** (noms « à retrouver », renommables par
l'EMPEREUR), le **registre des décisions impériales**
(VALIDÉ / EN COURS / PROPOSÉ / À VÉRIFIER / ARCHIVÉ), les **archives
documentaires** (12 catégories, recherche plein texte, catégorie 11
confidentielle réservée), le **personnel impérial** (hiérarchie complète,
poste de Grand Chancelier affiché vacant tant qu'il n'est pas pourvu) ;
tableau de bord enrichi, **NOVA CORE** étendu, **recherche globale**,
**sauvegarde** de la base par l'EMPEREUR, migration automatique d'une
base v0.1. Détail : `docs/ARCHITECTURE_V1_0.md`.

## v0.1 — livrée localement (2026-12-12)

Site web **Python, bibliothèque standard uniquement** (aucune installation requise),
stockage local **SQLite**. Fonctionnalités :

- **Initialisation guidée** : au premier lancement, création du compte **EMPEREUR**
  (aucun mot de passe par défaut).
- **Interface de connexion impériale** : connexion / déconnexion, sessions par jetons
  aléatoires hachés en base, cookies `HttpOnly` + `SameSite=Lax`.
- **IMPERIAL IDENTITY** : comptes, mots de passe hachés PBKDF2-HMAC-SHA256 (sel aléatoire,
  600 000 itérations), rôles **EMPEREUR / ADMINISTRATEUR / AGENT**, permissions minimales
  vérifiées côté serveur, création et révocation/réactivation de comptes par l'EMPEREUR
  (la révocation tue immédiatement les sessions).
- **Tableau de bord impérial** après connexion (statistiques, activité récente).
- **Journal d'audit** : initialisation, connexions réussies/échouées/bloquées,
  créations, révocations, déconnexions.
- **NOVA CORE embryonnaire** : page d'état du système (modules, sessions, événements).
- **Sécurité** : requêtes paramétrées, échappement HTML systématique, CSRF sur tous les
  POST, limitation des tentatives (5 échecs / 15 min), messages d'erreur génériques,
  en-têtes de sécurité (CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy`).

## Lancer

Depuis ce dossier, avec Python 3.10+ :

```bash
PYTHONPATH=src python3 -m imperium_os
```

Puis ouvrir <http://127.0.0.1:8787/> — le premier lancement affiche l'écran
« Fonder l'Empire » pour créer le compte EMPEREUR.

Options : `--host`, `--port`, `--db`, `--cert`/`--key` (HTTPS local),
`--make-cert DOSSIER`, `--check-tls` (ou variables `IMPERIUM_HOST`,
`IMPERIUM_PORT`, `IMPERIUM_DB`, `IMPERIUM_CERT`, `IMPERIUM_KEY`). Par
défaut : écoute locale uniquement (`127.0.0.1:8787`), base dans
`data/imperium.db`. Sous Windows : `INSTALLER.bat` puis
`DEMARRER_IMPERIUM_OS.bat` (voir `docs/INSTALLATION_WINDOWS.md`).
Une fois connecté, l'aide complète est sur **`/aide`**.

Sous Windows (PowerShell) :

```powershell
$env:PYTHONPATH = "src"; python -m imperium_os
```

## Tests

Suite complète, en série (référence) :

```bash
python3 -m unittest discover -s tests -v
```

La même suite, en parallèle sur plusieurs processus (stdlib
`multiprocessing`, granularité par classe de test, aucun test supprimé
ni affaibli, hachage PBKDF2 réel inchangé) :

```bash
python3 tests/test_perf_suite.py            # parallèle, rapport des lents
python3 tests/test_perf_suite.py --serial   # même rapport, un processus
python3 tests/test_perf_suite.py --list     # groupes et poids, sans lancer
```

Détail, mesures et limites : `tests/README.md`. Ordre de grandeur mesuré
la nuit du 2026-12-13 : 317 tests en 181,4 s en série (machine de
développement, 4 cœurs) ; le lanceur parallèle rapporte à chaque passage
temps mural, somme des durées et tests les plus lents. Le nombre exact
de tests évolue avec les boucles de nuit (V5.5, puis chantier V6) : le
lanceur l'affiche, ne pas figer un chiffre ici.

## Composants

- **IMPERIAL IDENTITY** : identités/accès, comptes, mots de passe hachés, rôles,
  permissions minimales, révocation, journaux ; compte principal rôle EMPEREUR ;
  inspiré d'Active Directory sans prétendre le reproduire.
- **NOVA CORE** : noyau de supervision/coordination (modules, permissions, événements,
  traçabilité, état du système, configurations) — embryonnaire en v0.1.
- **Ordinateur Impérial 7874 (chat)** : conversation intégrée, modèle
  local via Ollama quand la liaison est établie, repli système sinon.
- NOVA OS reste un projet distinct et complémentaire (IA locale Ollama/Qwen),
  relié à IMPERIUM OS par la liaison locale configurable (v2.0).

## État

- Ordre de construction VALIDÉ : interface de connexion, puis moteur d'identité ;
  chaque composant fonctionnel et testé avant le suivant.
- **V5.5 « Sans relâche » livrée localement** la nuit du 2026-12-13
  (version 5.5.0, schéma v7 ; voir `docs/ARCHITECTURE_V5_5.md`), après
  V5, v3.0, v2.5, v2.0, v1.0, v0.1 (voir `ROADMAP.md`).
- **V6 EN COURS** : chantier de nuit non livré, version toujours 5.5.0.
- Choix technique réel : Python stdlib + SQLite (voir `docs/ARCHITECTURE_V0_1.md`).
- Trois mécanismes du protocole OVERDRIVE : À VÉRIFIER.
- Non testé sur le PC Windows de Sa Majesté ni avec son Ollama réel :
  installation, chat en flux, runner Gardiens, premier export du Pont
  restent à confirmer par lui.

## Structure

- `src/imperium_os/` — package : cœur (`security`, `db`, `identity`,
  `modules`, `assistant`, `control`), vues et routage par génération
  (`views`/`web`, `views25`, `empire30`/`views30`/`web30`,
  `empire50`/`views50`/`web50`, `empire55`/`views55`/`web55`,
  chantier `empire60`/`views60`/`web60`/`hardening60`), `guide`
  (aide intégrée `/aide`), `qr_webauthn`, `hardening55`
- `tests/` — tests unitaires et d'intégration (`unittest`), lanceur
  parallèle `tests/test_perf_suite.py` (voir `tests/README.md`)
- `docs/` — guide utilisateur, dépannage, installation Windows, Pont,
  API, architectures par version (index : `docs/README.md`)
- `data/` — base SQLite locale (non versionnée)
- `CADRAGE.md`, `ROADMAP.md`, `notes/`, `architecture/`
- `INSTALLER.bat`, `DEMARRER_IMPERIUM_OS.bat` — installation et lanceur Windows

## Liens

- GitHub : https://github.com/loukiancorreia47-del/imperium-os
- Notion (page projet) : https://app.notion.com/p/434fcd9531078125b17de5f0de52ee4b
- Google Drive (dossier « IMPERIUM OS ») : https://drive.google.com/drive/folders/1f7mQY-UOgdeAICJQfnOmHT7LuiDjdlq4
