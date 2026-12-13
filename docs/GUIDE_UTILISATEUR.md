# IMPERIUM OS — Guide utilisateur (V6.5)

Pour Sa Majesté Impériale Loukian, 150e Empereur. Français simple, pas à
pas, module par module. Ce guide ne décrit que ce qui existe réellement
dans le site (routes vérifiées dans `web.py`, `web30.py`, `web50.py`,
`web55.py`, `web60.py`, `web65.py`, `web3d.py`). La même aide, cherchable par mot-clé, est intégrée au site :
page **`/aide`** (guide complet + assistant de première configuration).
Le centre d'aide V5.5 avec favoris reste sur **`/v55/help`**.

En cas de panne : `docs/DEPANNAGE.md`. Installation Windows détaillée :
`docs/INSTALLATION_WINDOWS.md`. Pont Impérial : `docs/PONT_IMPERIAL.md`.
API : `docs/API.md`.

## 1. Démarrer et première configuration

1. Extrayez le ZIP GitHub dans un dossier propre (par exemple
   `C:\Imperium\imperium-os`). Ne lancez rien depuis l'intérieur du ZIP.
   **Mise à jour** : copiez votre ancien dossier `data\` dans le nouveau
   avant tout lancement ; la base est migrée automatiquement, sans perte.
   Gardez une copie de l'ancien dossier tant que tout n'est pas vérifié.
2. Double-cliquez **`INSTALLER.bat`** : il vérifie Python 3.10 minimum,
   les fichiers, crée `data\`, teste les modules et pose un raccourci sur
   le bureau. Aucune dépendance à installer : Python suffit (bibliothèque
   standard uniquement).
3. Double-cliquez **`DEMARRER_IMPERIUM_OS.bat`** (ou le raccourci). Le
   navigateur s'ouvre sur <http://127.0.0.1:8787/>. Laissez la fenêtre
   noire ouverte pendant l'utilisation ; fermez-la (ou Ctrl+C) pour
   arrêter. Au démarrage, l'intégrité de la base est vérifiée et affichée.
4. Premier lancement : écran **« Fonder l'Empire »**, créez le compte
   **EMPEREUR**. Il n'existe aucun mot de passe par défaut.
5. **Mon compte** (`/account`) : activez la double authentification TOTP
   et conservez les codes de secours hors du PC.
6. **Chat 7874** : installez Ollama, `ollama pull qwen2.5:7b`, puis
   **Paramètres** (`/settings`) : URL `http://127.0.0.1:11434`, modèle
   **`qwen2.5:7b`** exactement, délai 300 s.
7. **Première sauvegarde** : Diagnostic et machine (`/system30`), activez
   la sauvegarde quotidienne (rétention 30), lancez-en une, copiez le
   dossier `data\` en lieu sûr. C'est tout votre Empire.
8. **Premier export du Pont** (`/bridge`) : choisissez le dossier
   d'échange, exportez ; le fichier est signé, le confidentiel exclu.

La page `/aide` reprend ces étapes en liste de contrôle interactive avec
le résultat attendu à chaque étape. Limite honnête : les coches restent
dans la page, elles ne sont pas enregistrées.

Lancement manuel (tout système) :

```bash
PYTHONPATH=src python3 -m imperium_os            # http://127.0.0.1:8787/
PYTHONPATH=src python3 -m imperium_os --port 9000 --db data/imperium.db
```

Options : `--host`, `--port`, `--db`, `--cert`/`--key` (HTTPS local),
`--make-cert DOSSIER`, `--check-tls` ; variables `IMPERIUM_HOST`,
`IMPERIUM_PORT`, `IMPERIUM_DB`, `IMPERIUM_CERT`, `IMPERIUM_KEY`. Par
défaut : écoute locale uniquement (`127.0.0.1:8787`), base
`data/imperium.db`.

## 2. Compte, rôles et sécurité du quotidien

- **Connexion** : identifiant + mot de passe, plus code TOTP ou code de
  secours (usage unique) si la 2FA est active. Après 5 échecs, blocage
  temporaire anti-force-brute (connexion et 2FA).
- **Mon compte** (`/account`) : mot de passe, 2FA, thème (dont les
  saisonniers Solstice et Anniversaire du règne, choix manuel), intro
  cinématique activable/désactivable.
- **Comptes** (`/users`, EMPEREUR) : création avec mot de passe temporaire
  (changement forcé), réinitialisation, révocation/réactivation. Révoquer
  tue immédiatement les sessions. Trois rôles : **EMPEREUR**,
  **ADMINISTRATEUR**, **AGENT** ; permissions vérifiées côté serveur à
  chaque page. Un AGENT ne voit ni le renseignement ni l'activité des
  autres : cloisonnement voulu.
- Mots de passe hachés PBKDF2-HMAC-SHA256 (600 000 itérations, sel
  aléatoire), sessions par jetons hachés, CSRF sur tous les formulaires.
- **Limite honnête** : mot de passe EMPEREUR perdu sans codes de secours
  = aucune porte dérobée, par conception.

## 3. Quotidien

| Module | Route | À quoi ça sert |
|---|---|---|
| Salle de contrôle | `/dashboard` | Accueil : compteurs réels, briefing de 7874, alertes, activité récente |
| Globe impérial | `/globe` | Globe interactif, marqueurs symboliques (capitale à définir) |
| Parler à 7874 | `/chat` | Chat modèle local Ollama en flux, mémoire unifiée sourcée, repli système honnête |
| Paramètres | `/settings` | Liaison Ollama (adresse locale, modèle, délai), modèle par tâche |
| Bureau de l'Empereur | `/tasks` | Tâches avec échéance et priorité |
| Notes rapides | `/notes` | Notes, dictée navigateur si disponible |
| Boîte de réception | `/inbox` | Dépôt photo/PDF/texte/lien, analysé et classé |
| Import en masse | `/import` | Import classé et dédoublonné |
| Corbeille et versions | `/trash` | Restauration et annulation sans perte |
| Notifications | `/notifications` | Notifications internes, badge, tout marquer lu |
| Recherche | `/search`, `/fulltext` | Recherche globale et plein texte indexée (FTS5, accents ignorés) |

**Chat 7874, en détail.** La réponse du modèle local s'écrit en direct
(flux). Le chat s'appuie sur la mémoire unifiée et cite ses sources. Si
7874 prépare une action, elle attend votre validation dans **Actions
préparées** (`/actions`) : rien n'est exécuté sans votre feu vert. Sans
Ollama, le repli système répond avec les compteurs réels et le dit
clairement (« sans IA ») — jamais présenté comme une IA. Première réponse
lente = chargement du modèle ; pré-chauffage et maintien 30 min couvrent
la suite. « Liaison indisponible » : voir `DEPANNAGE.md`.

**Clavier.** Ctrl+K : palette de commande (flèches + Entrée, Échap rend
le focus). `?` : aide des raccourcis. `/` : champ de recherche de la
page. Séquences `g` + touche (d, c, a, t, n). Inactifs pendant la saisie.

## 4. Mémoire et Pont Impérial

- **Mémoire unifiée** (`/memory`) : base de connaissance unique
  (décisions, archives, personnel, départements, chronologie, tâches,
  notes, chronique, Constitution), statuts VALIDÉ / EN COURS / PROPOSÉ /
  À VÉRIFIER / ARCHIVÉ, contradictions signalées. C'est elle qui alimente
  le chat et le Pont : mêmes informations des deux côtés.
- **Pont Impérial** (`/bridge`) : échange signé (HMAC) de la mémoire en
  JSON par un dossier d'échange local. Aucun envoi réseau automatique :
  synchronisez le dossier par l'outil de votre choix. Conflits présentés
  pour votre arbitrage, jamais tranchés en silence ; confidentiel exclu ;
  signature invalide = import refusé. Détail : `PONT_IMPERIAL.md`.
- **Chronique du règne** (`/journal`) : chronique quotidienne.
- **Les six Gardiens** (`/guardians`) et **file des Gardiens**
  (`/v55/guardians-queue`) : missions au modèle local ou attente
  étiquetée « Prête » ; rapport textuel étiqueté du modèle, à valider,
  aucune modification directe. **Salle du Conseil** (`/council`) :
  délibérations consignées.

## 5. Empire gouverné

| Module | Route | Note honnête |
|---|---|---|
| Départements | `/departments` | Six départements, noms renommables par l'EMPEREUR |
| Décisions | `/decisions` | Registre par statut ; PROPOSÉ ≠ VALIDÉ |
| Archives | `/archives` | 12 catégories, recherche plein texte, catégorie 11 confidentielle réservée |
| Personnel | `/personnel` | Hiérarchie ; Grand Chancelier affiché vacant tant que non pourvu |
| Chronologie | `/chronology` | 150 règnes, faits validés seulement, inconnus À VÉRIFIER |
| Nominations | `/nominations` | Cérémonie, acte numéroté et scellé |
| Documents officiels | `/official` | Décrets/ordres numérotés, imprimable, téléchargeable |
| Vote mondial | `/polls` | Un vote par compte, choix jamais journalisé |
| Carte territoriale | `/territories` | Vos données, rien d'inventé |
| Économie | `/economy` | Comptes et écritures de l'Empire |
| Unités | `/units` | Unités et ordres |
| Renseignement | `/intel` | Fermé aux AGENT ; allégations À VÉRIFIER |
| Constitution | `/constitution` | 22 articles, article 2 révisé par le 150e Empereur |
| Simulation | `/simulation` | Crises et citoyens, étiqueté SIMULATION partout |
| Ciel de la capitale | `/weather` | Météo saisie manuellement, aucune source externe |

## 6. V5 — utile au quotidien

| Module | Route | Pas à pas |
|---|---|---|
| Centre V5 | `/v5` | Porte d'entrée des modules V5 |
| Objectifs impériaux | `/goals` | Objectif → étapes → progression calculée |
| Maintenance | `/maintenance` | Équipements réels (ex. machines BTS MSP), interventions, préventif recalculé, KPI ; registre vide au départ |
| Calendrier | `/calendar` (+ `.ics`) | Événements, export agenda téléphone |
| Statistiques | `/stats` (+ CSV) | Chiffres sur vos données, exports tableur |
| Automatisations | `/automations` | Si → alors, anti-doublon journalier |
| Qualité et intégrité | `/quality` | Contrôle de la base, réparations sûres journalisées, jamais de suppression métier |
| Concentration | `/focus` | Mode focus |
| Écran mural | `/wall` | Affichage grand format lecture seule |
| Recherche plein texte | `/fulltext` | FTS5 indexée, repli borné affiché si indisponible |
| Webhooks signés | `/webhooks` | Événements sortants signés HMAC, à tester avant usage |

## 7. V5.5 — nouveaux modules

| Module | Route | Pas à pas / limites |
|---|---|---|
| Centre V5.5 | `/v55` | Porte d'entrée |
| Messagerie interne | `/v55/messages` | Entre comptes, tiers exclu, audit sans contenu, suppression par côté |
| Fichiers gérés | `/v55/files` | 5 Mio/fichier, 25 Mio et 200 fichiers/compte, types vérifiés par signature, SHA-256, privé/partagé, pièce jointe |
| Documents riches | `/v55/documents` | Markdown sûr (HTML brut jamais interprété), versions, restauration non destructive |
| Tableau de bord | `/v55/dashboard` | Widgets, glisser-déposer **et** boutons clavier, persistance immédiate |
| Thème personnalisé | `/v55/theme` | Couleurs validées, contraste WCAG ≥ 4,5 imposé, appliqué à tout le site |
| Règles visuelles | `/v55/rules` | Conditions mesurées, actions fermées, sans code libre, anti-doublon |
| Rapports | `/v55/reports` (+ `.pdf`) | PDF stdlib (Helvetica/latin-1), graphiques SVG sur données réelles |
| Import/export | `/v55/transfer` | JSON/CSV validé et borné, invalides comptés et signalés |
| Journal d'activité | `/v55/activity` | Audit filtrable paginé ; AGENT = sa seule activité |
| Centre d'aide V5.5 | `/v55/help` | Sujets courts, favoris par compte |
| Guide complet | `/aide` | Ce guide, cherchable, + première configuration |
| File des Gardiens | `/v55/guardians-queue` | Missions planifiées, runner Ollama réel ou attente honnête |

## 8. V6.5 — intelligence locale

| Module | Route | Pas à pas / limites |
|---|---|---|
| Centre V6.5 | `/v65` | Porte d'entrée ; tableau par rôle `/v65/tableau`, bureau de l'Empereur `/v65/bureau`, présentation plein écran `/v65/presentation` (flèches/Espace, Échap pour sortir) |
| Suggestions de 7874 | `/v65/suggestions` | Conseils calculés depuis vos données réelles, sourcés (origine + date), filtrés par permissions ; rien n'est modifié sans vous |
| Résumé extractif | `/v65/resume` | Phrases reprises mot pour mot, étiqueté « sans IA » |
| Recherche sémantique | `/v65/recherche` | Par le sens, via embeddings Ollama local (`ollama pull nomic-embed-text`), confidentiel exclu avant envoi |
| Récurrences | `/v65/recurrences` | Règles tâches/maintenance/rapports ; « Générer les occurrences dues » est idempotent (relancer ne duplique rien) |
| Rappels intelligents | `/v65/rappels` | Échéances regroupées, envoi en notifications anti-doublon |

**Recherche sémantique et son repli.** Si Ollama est arrêté ou si le
modèle `nomic-embed-text` n'est pas installé, la recherche retombe en
**repli lexical** (mots-clés) et l'affiche clairement : résultats
corrects mais moins fins, jamais présentés comme sémantiques. Le modèle
d'embeddings n'est interrogé qu'en local (loopback).

**Récurrences : génération manuelle assumée.** Aucun ordonnanceur de
fond ne tourne site fermé ; après une absence, ouvrez
`/v65/recurrences` et générez les occurrences dues.

## 9. Empire en 3D et audit de sécurité

- **Empire en 3D** (`/3d`, lecture seule) : globe symbolique
  (`/3d/globe`, capitale « à définir », aucun lieu réel inventé),
  hiérarchie navigable (`/3d/hierarchie`), 150 règnes en hélice
  (`/3d/regnes`, depuis la table réelle), carte en relief
  (`/3d/relief`, hauteur neutre étiquetée faute d'indicateur réel),
  salle du trône (`/3d/trone`, compteurs réels). Sans WebGL : repli 2D
  et alternative texte complète ; `prefers-reduced-motion` calme les
  animations. La 3D est une vitrine, elle ne modifie aucun registre.
- **Audit de sécurité** (`/securite`, EMPEREUR uniquement) : 19
  contrôles réels (2FA des privilégiés, sauvegardes récentes et
  chiffrées, HTTPS, exposition loopback/LAN, clés API, coffre, Pont
  signé, anomalies…), score calculé **sans faux vert** : un contrôle
  non mesurable s'affiche « non vérifié », jamais vert. Chaque constat
  donne gravité et remède en français. La sauvegarde chiffrée y est
  proposée en premier (mot de passe perdu = sauvegarde perdue). Limite
  honnête : audit de posture interne, pas un pentest externe
  indépendant ; détail dans `docs/SECURITE_V65.md`.
- **Thèmes et accessibilité** (`/account`) : six thèmes, dont deux
  saisonniers — **Solstice** (bleu nuit et glace) et **Anniversaire du
  règne** (bordeaux et champagne) — à sélection **manuelle uniquement**,
  jamais d'activation automatique à une date. Texte normal visé AAA
  (contraste 7:1 mesuré par calcul sur les six thèmes), cibles
  tactiles ≥ 44 px, focus clavier renforcé, mouvement réduit et
  couleurs forcées Windows respectés. Limite : le thème personnalisé
  V5.5 reste imposé en AA seulement (4,5:1).
- **Écran mural / kiosque** (`/wall`, permission `wall.view`) :
  horloge et date en grand, indicateurs, objectifs en cours, bouton
  plein écran (la barre latérale disparaît), panneaux mis en avant à
  tour de rôle, rechargement automatique toutes les 5 minutes, lecture
  seule. Proposé non livré : rotation de pages, alertes sur seuil.

## 10. Système, machine et sécurité d'État

- **Diagnostic et machine** (`/system30`) : diagnostic avec remèdes et
  vraie erreur Ollama, sauvegarde quotidienne/restauration guidée, mise à
  jour prudente (paquet inspecté, signature HMAC vérifiée, invalide
  toujours refusé), installation de modèle, sauvegarde chiffrée
  exportable, état de la clé de signature (jamais la clé elle-même).
- **Assistant d'installation** (`/install-guide`, permission système) :
  7 étapes Windows guidées.
- **NOVA CORE / Système** (`/system`) : état du système, export de
  sauvegarde (EMPEREUR).
- **Coffre-fort** (`/vault`) : secrets chiffrés au repos, mot de passe
  propre, blocage après 5 échecs. **Perdu = perdu**, aucune récupération.
- **Sécurité d'État** (`/security30`) : intrusions, mode siège (accès
  EMPEREUR seul jusqu'à levée). **OVERDRIVE** (`/overdrive`) : sessions et
  révocation d'urgence — administration informatique, aucune légitimité
  politique.
- **Clés API** (`/api-keys`) : voir `API.md`. Clé affichée une seule fois,
  empreinte seule conservée, 60 requêtes/min/clé, écriture limitée.
- **Télécommande** (`/remote`) : QR, presse-papier et fichiers
  PC ↔ téléphone. Par défaut le site n'écoute que sur ce PC : pour le
  téléphone, `--host 0.0.0.0` chez vous uniquement, HTTPS de préférence,
  jamais sur Wi-Fi public. Site installable en PWA (aucune donnée
  authentifiée en cache hors-ligne).
- **HTTPS local** : `python -m imperium_os --make-cert data`, puis
  `--check-tls --cert data/imperium-cert.pem --key data/imperium-key.pem`,
  puis démarrage avec `--cert`/`--key` et <https://localhost:8787/>.
  Avertissement navigateur normal tant que le certificat auto-signé n'est
  pas importé dans le magasin de confiance ; la clé privée ne se partage
  jamais (ni Git, ni Pont).
- **NOVA OS intégré** (`/nova`), **Atelier 7874** (`/atelier` : vision et
  traduction par modèle local si installé, affiches SVG, signature),
  **mode trône** (`/throne` : affichage plein écran, aucun réglage).

## 11. Sauvegardes — le réflexe qui sauve

Votre base vit dans `data/imperium.db` : **copier le dossier `data\`,
c'est tout sauvegarder** (comptes hachés, archives, secrets de coffre
chiffrés). Ne le partagez jamais. En plus : sauvegarde quotidienne
automatique (rétention 30) et restauration guidée dans Diagnostic,
export manuel dans Système, sauvegarde chiffrée exportable. Une
restauration préparée est validée avant bascule au démarrage, l'ancienne
base conservée à côté. Détail et cas tordus : `DEPANNAGE.md`.

## 12. Limites honnêtes (résumé)

- HTTP local par défaut ; HTTPS seulement avec le certificat généré ou le
  vôtre. Hors loopback en HTTP clair = avertissement explicite.
- Le chat IA dépend de votre Ollama local ; la voix, du navigateur.
- Aucune synchronisation cloud automatique : le Pont est un geste
  explicite, signé, journalisé.
- Signature de mise à jour symétrique (HMAC) ; ZIP GitHub non signé
  (politique permissive par défaut avec avertissement, stricte
  disponible).
- Fichiers V5.5 en base SQLite bornés par quota ; PDF Helvetica/latin-1 ;
  Markdown = sous-ensemble sûr.
- Non testé sur votre PC Windows ni avec votre Ollama réel tant que vous
  ne l'avez pas confirmé : installation, chat en flux, runner Gardiens,
  premier export du Pont, embeddings sémantiques, rendu 3D exact.
- Accessibilité : AAA mesuré sur les variables de texte des six thèmes
  intégrés ; thème personnalisé AA seulement, dégradés/canvas 3D et
  états désactivés hors de cette mesure.
