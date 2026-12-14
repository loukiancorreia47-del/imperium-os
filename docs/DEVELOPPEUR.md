# IMPERIUM OS — Documentation développeur et reprise du projet

> Pour le développeur qui reprend IMPERIUM OS là où l'Ordinateur
> Impérial 7874 l'a laissé, sans rien casser. Version concernée :
> **10.0.0 « Le Trône achevé », Édition souveraine** (2026-12-14).
> Guide de lecture rapide : `docs/GUIDE_LECTURE_CODE.md` (30 min).
> Ce document-ci est la référence complète.

## 1. Ce qu'est le logiciel

IMPERIUM OS est un environnement personnel local, mono-poste,
servi en HTTP sur `127.0.0.1:8787` par défaut. Il réunit :

- un **univers impérial fictif** (150 règnes, départements,
  décisions, archives, personnel, cérémonies…) ;
- des **outils réels de vie courante** (44 modules V10 : habitudes,
  frigo, factures, véhicule, congés, pièces détachées…) ;
- une **identité et une sécurité sérieuses** (IMPERIAL IDENTITY :
  comptes, rôles, permissions, TOTP, WebAuthn, audit chaîné) ;
- une **liaison IA locale optionnelle** (Ollama, modèle Qwen) avec
  repli honnête sans IA ;
- de la **3D** (globe, trône, hiérarchie) en WebGL maison ;
- un **centre final V10** : audit de préparation mesuré, sceaux de
  version chaînés SHA-256, manifeste vérifiable.

Principes non négociables, à préserver dans toute évolution :

1. **Bibliothèque standard Python uniquement.** Aucun `pip install`,
   aucune ressource externe (CSS/JS/SVG inline), fonctionnement
   hors ligne. Si un import n'est pas dans la stdlib, il n'entre pas.
2. **Local d'abord.** SQLite dans `data/`, écoute locale, aucune
   télémétrie, aucun cloud obligatoire.
3. **Honnêteté des données.** Rien d'inventé : un compteur vide dit
   0, une mesure indisponible dit « inconnu », une simulation est
   étiquetée SIMULATION, l'histoire impériale non documentée reste
   À VÉRIFIER.
4. **Additif par génération.** Chaque version ajoute ses modules
   (`empireXX.py`, `viewsXX.py`, `webXX.py`) sans réécrire les
   anciennes. C'est ce qui rend migrations et audits traçables.
5. **Sécurité vérifiée côté serveur**, jamais par l'affichage :
   permissions, CSRF, échappement, CSP stricte (voir §8).
6. **Français partout** : interface, docstrings, commentaires,
   noms de domaine. Vouvoiement de l'utilisateur.

## 2. Démarrage développeur (5 minutes)

Prérequis : Python 3.11+ (développé et testé en 3.12), rien d'autre.

```bash
cd imperium-os
PYTHONPATH=src python3 -m imperium_os            # http://127.0.0.1:8787
PYTHONPATH=src python3 -m imperium_os --port 9000 --db /tmp/test.db
PYTHONPATH=src python3 -m unittest discover -s tests   # suite complète
PYTHONPATH=src python3 -m unittest tests.test_v10_souveraine  # ciblé
```

Sous Windows, les lanceurs fournis font la même chose :
`INSTALLER.bat` (vérification) puis `DEMARRER_IMPERIUM_OS.bat`.

Au premier lancement sur base vide, l'écran de **fondation** crée le
compte EMPEREUR (aucun mot de passe par défaut). La base vit dans
`data/imperium.db` (permissions 0600 sous Unix). Supprimer `data/`
= repartir de zéro ; ne jamais le faire sur la base de production
de Sa Majesté sans sauvegarde.

## 3. Architecture en une page

```
Navigateur ──HTTP local──> web.py (serveur, gardes, dispatch)
                              │
        ┌─────────────────────┼──────────────────────────┐
        ▼                     ▼                          ▼
   webXX.py (routes)     viewsXX.py (HTML)        empireXX.py (métier)
        │                     │                          │
        └─────────────> identity.py (comptes, rôles, permissions)
                              │
                           db.py (SQLite, migrations, audit)
                              │
                     data/imperium.db
```

- **`web.py`** : serveur `http.server` threadé, en-têtes de
  sécurité, CSP à nonce, CSRF, sessions, dispatch vers les
  routeurs de génération (`web30`…`web101`, `web3d`).
- **Routeurs `webXX.py`** : contrat uniforme
  `register(app)`, `handle_get(app, handler, user, csrf, path,
  query, cookies) -> bool`, `handle_post(...) -> bool`. `True` =
  route traitée. Le CSRF est vérifié par `web.py` **avant** le
  dispatch ; la permission est revérifiée dans le routeur, puis
  dans le service métier (défense en profondeur).
- **Services `empireXX.py`** : logique métier pure, testable sans
  HTTP. Ils reçoivent `db` (et parfois `app`), lèvent des erreurs
  métier typées (`V100Error`, `V101Error`…) affichables sans fuite.
- **Vues `viewsXX.py`** : fabrication du HTML par chaînes f-string
  échappées (`esc()`), aucun moteur de templates, aucun `style=`
  inline, scripts uniquement avec nonce CSP.
- **`identity.py`** : comptes, rôles `EMPEREUR` /
  `ADMINISTRATEUR` / `AGENT`, permissions fusionnées par génération,
  sessions, TOTP, codes de secours, révocation immédiate.
- **`db.py`** : SQLite, schéma versionné par `PRAGMA user_version`,
  migrations additives, journal d'audit, sauvegarde/restauration.

## 4. Générations et schéma

Le logiciel a grandi par générations additives. Chacune possède
ses tables préfixées et son numéro de schéma :

| Génération | Modules | Schéma | Apport principal |
|---|---|---|---|
| v0.1–v1.0 | `modules.py` | v1–v4 | Fondation, identité, départements, décisions, archives |
| v2.5 | `control.py`, `views25.py` | v5 | Salle de contrôle, palette Ctrl+K |
| v3.0 | `empire30.py` | v6 | Pont Impérial, mémoire unifiée, Gardiens |
| 3D | `empire3d.py`, `views3d.py` | — | Globe, trône, 150 règnes |
| V5 / V5.5 | `empire50/55.py` | v7–v8 | Objectifs, maintenance, messagerie, documents |
| V6 / V6.5 | `empire60/65.py` | v9 | Favoris, suggestions 7874, recherche sémantique locale |
| V7 / V7.5 | `empire70/75.py` | v10–v11 | Ordonnanceur, notifications, signatures, délégations |
| V8.0 | `empire80_core/admin.py` | v12 | Graphique « Obsidienne & or liquide », admin |
| V10 finale | `empire100.py` | v13 | Centre final, audit, sceaux, manifeste |
| V10 Édition souveraine | `empire101.py`, `design100.py` | v14 | 44 modules vie courante, outils, refonte graphique, effets |

**Migration** : `Database.initialize()` exécute les
`ensure_schema(conn)` manquants selon `user_version`, puis pose le
numéro courant (`SCHEMA_VERSION` dans `db.py`, 14 en V10). Règles :

- une migration ne supprime ni ne modifie jamais une table
  existante ; elle crée (`CREATE TABLE IF NOT EXISTS`) ;
- elle est **idempotente** (relancer ne change rien) et testée avec
  données préexistantes (voir `tests/test_v10_final.py`) ;
- un service peut aussi garantir son schéma à l'enregistrement
  (`register(app)`), ce qui rend les tests unitaires autonomes.

## 5. Inventaire des modules (61 fichiers, ~62 500 lignes)

Généré le 2026-12-14 depuis les docstrings de tête. Lignes =
taille physique, F = fonctions, C = classes.

| Module | Lignes | F | C | Rôle |
|---|---|---|---|---|
| `__init__.py` | 39 | 0 | 0 | Version et résumé des versions |
| `__main__.py` | 230 | 5 | 0 | Point d'entrée CLI |
| `assistant.py` | 817 | 29 | 3 | Conversation 7874 (Ollama local, repli) |
| `control.py` | 856 | 39 | 2 | Salle de contrôle, palette, briefing |
| `db.py` | 1939 | 49 | 1 | SQLite, migrations, audit, sauvegarde |
| `design100.py` | 397 | 6 | 0 | Design system V10, effets, graphiques SVG |
| `empire100.py` | 654 | 23 | 2 | Centre final, audit, sceaux, manifeste |
| `empire101.py` | 1535 | 51 | 2 | 44 modules vie courante, outils, flashcards |
| `empire30.py` | 3111 | 126 | 2 | Pont Impérial, mémoire unifiée, Gardiens |
| `empire3d.py` | 1239 | 44 | 2 | Données des scènes 3D |
| `empire50.py` | 1025 | 44 | 3 | Objectifs, maintenance, calendrier |
| `empire55.py` | 2747 | 102 | 2 | Messagerie, fichiers, documents riches |
| `empire60.py` | 2235 | 57 | 2 | Favoris, commentaires, corbeille |
| `empire65.py` | 1788 | 52 | 4 | Suggestions, résumés, récurrences |
| `empire70.py` | 1844 | 68 | 2 | Ordonnanceur, règles, quotas |
| `empire75.py` | 2161 | 115 | 2 | Notifications, versions, signatures |
| `empire80_admin.py` | 1561 | 79 | 2 | Administration V8 |
| `empire80_core.py` | 1601 | 65 | 2 | Cœur de données V8, journal chaîné |
| `files_crypto75.py` | 662 | 34 | 5 | Chiffrement des fichiers gérés |
| `guide.py` | 930 | 9 | 0 | Aide intégrée `/aide` |
| `hardening55/60/75/80.py` | 2702 | 98 | 8 | Durcissements adversariaux par version |
| `identity.py` | 868 | 36 | 3 | Comptes, rôles, permissions, sessions |
| `modules.py` | 506 | 37 | 2 | Métier v1.0 |
| `qr_webauthn.py` | 1035 | 48 | 2 | QR SVG et WebAuthn stdlib |
| `scheduler.py` | 372 | 18 | 3 | Ordonnanceur de fond idempotent |
| `search75.py` | 714 | 16 | 4 | Recherche fédérée |
| `security.py` | 814 | 36 | 0 | PBKDF2, TOTP, CSRF, en-têtes |
| `security_audit.py` | 1062 | 18 | 0 | Audit de sécurité scoré, anomalies |
| `views.py` | 3835 | 51 | 0 | Layout, navigation, pages de base |
| `views100.py` / `views101.py` | 1344 | 37 | 0 | Pages V10 et Édition souveraine |
| `views25/30/50/55/60/65/70/75.py` | 7973 | 153 | 0 | Pages de chaque génération |
| `views3d.py` | 1466 | 14 | 0 | Pages 3D |
| `views80_*.py` | 5451 | 138 | 0 | Direction artistique et pages V8 |
| `views_security.py` | 171 | 3 | 0 | Page Sécurité |
| `web.py` | 2170 | 56 | 3 | Serveur, gardes, dispatch |
| `web100.py` / `web101.py` | 675 | 15 | 0 | Routage V10 |
| `web30/50/55/60/65/70/75/80.py`, `web3d.py` | 4017 | 73 | 1 | Routage des générations |

Documentation d'architecture par version : `docs/ARCHITECTURE_*.md`.

## 6. Modèle de données (repères)

- **Tables historiques** sans préfixe (`users`, `decisions`,
  `documents`, `audit_log`…) : socle v0.1–v1.0.
- **Tables préfixées par génération** : `v70_*`, `v75_*`, `v80_*`,
  `v100_release_checks` (audits/sceaux V10), `v101_items`,
  `v101_flashcards`, `v101_prefs`, `v101_calculations`.
- **`v101_items`** est le moteur générique des 44 modules :
  `owner_id, module, title, subtitle, category, status, priority,
  value_num, due_date, notes, created_at, updated_at, done_at,
  deleted_at` (suppression douce). Les modules sont déclarés dans
  `empire101.MODULES` (titre, icône, description, libellé de
  valeur, statuts, catégories, unité) : **ajouter un module =
  ajouter une entrée au dictionnaire**, aucune table nouvelle.
- **Isolation par compte** : toute requête `v101_*` filtre
  `owner_id = user.id`. Un compte ne voit jamais les données
  personnelles d'un autre, pas même l'EMPEREUR. C'est testé
  (anti-IDOR dans `tests/test_v10_souveraine.py`).
- **Dates** : ISO 8601 UTC en base (`db.iso(utcnow())`), dates
  métier `AAAA-MM-JJ` validées par `date.fromisoformat`.
- **Audit** : `db.audit(action, user_id, username, details, ip)`
  pour tout acte significatif ; certains journaux sont chaînés par
  hachage (V8, sceaux V10) pour détecter les altérations.

## 7. Permissions et rôles

Trois rôles : `EMPEREUR` (unique, souverain), `ADMINISTRATEUR`,
`AGENT`. Les permissions sont des chaînes pointées
(`v10.view`, `v10.seal`, `v10.modules.use`…) déclarées par
génération (`PERMISSIONS_V100`, `PERMISSIONS_V101`…) et fusionnées
dans `identity.PERMISSIONS`. Vérification en trois endroits :
routeur, service, et — pour les actes de souveraineté (sceller,
exporter le manifeste) — **rôle EMPEREUR revérifié dans le
service**, de sorte qu'aucune délégation temporaire ne les ouvre.

Pour ajouter une permission : la déclarer dans le module métier,
la fusionner dans `identity.py`, la tester par rôle.

## 8. Sécurité — le contrat à ne jamais rompre

- **Mots de passe** : PBKDF2-HMAC-SHA256, 600 000 itérations, sel
  aléatoire, comparaison à temps constant, hash factice pour
  égaliser les temps de réponse des comptes inconnus.
- **Sessions** : jetons aléatoires, cookie HttpOnly + SameSite,
  expiration 12 h, révocation immédiate (compte révoqué = sessions
  tuées).
- **2FA** : TOTP (RFC 6238) + codes de secours à usage unique ;
  WebAuthn/passkeys en stdlib (`qr_webauthn.py`).
- **CSRF** : jeton par session, vérifié par `web.py` avant tout
  POST dispatché. Tout formulaire doit inclure le champ `csrf`.
- **CSP stricte** : aucun `unsafe-inline`, scripts et styles avec
  nonce par réponse (`__IMPERIUM_CSP_NONCE__` remplacé à l'envoi),
  aucun attribut `style=` dans le HTML généré (tests le vérifient).
- **Échappement** : toute donnée affichée passe par `esc()` ;
  les href sont en liste blanche (interne ou https), les
  `javascript:`/`data:` ne survivent jamais.
- **SQL** : requêtes paramétrées uniquement ; les `LIKE` échappent
  `%`, `_`, `\` avec `ESCAPE '\'`.
- **CSV** : export anti-injection de formule (préfixe `'` si la
  cellule commence par `= + - @`), import borné (500 lignes,
  512 Kio), jamais d'écrasement.
- **Secrets** : jamais journalisés, jamais exportés. Le manifeste
  V10 est en liste blanche stricte ; les mots de passe générés par
  l'outil V10 ne sont ni stockés ni historisés.
- **SSRF / webhooks** : durcissements `hardening*.py` (formes d'IP
  numériques, métadonnées cloud, redirections) — ne pas les
  contourner pour « simplifier ».
- **Bornes partout** : titres, notes, requêtes, imports, uploads
  ont des limites explicites et des erreurs propres.

## 9. Conventions de code (la « façon de coder » du projet)

1. **Docstring française sur chaque module et fonction publique** :
   à quoi ça sert, entrées, sorties, effets de bord. Des tests
   vérifient la couverture documentaire des nouveaux modules.
2. **Commentaires = pourquoi**, pas quoi. Expliquer le piège, la
   décision, la limite honnête.
3. **Nommage** : domaine en français (`echeances`, `serie_habitudes`),
   suffixes de génération pour les fichiers (`empire101`), constantes
   en majuscules, fonctions privées préfixées `_`.
4. **Erreurs métier typées** par génération, messages affichables
   tels quels à l'utilisateur, jamais de stack trace en page.
5. **Post/Redirect/Get** sur les actions ; réponses directes
   réservées aux exports (`no-store`, pièce jointe) et aux outils
   dont le résultat ne doit pas transiter par une URL.
6. **Pas de framework, pas de magie** : f-strings échappées pour le
   HTML, SQL explicite, SVG serveur pour les graphiques
   (attributs de présentation, pas de `style=`).
7. **Tests avec le code** : chaque fonctionnalité arrive avec ses
   tests ; un défaut corrigé reçoit un test de non-régression.
8. **Honnêteté dans l'interface** : les limites sont affichées
   (« inconnu », « aucune donnée », « simulation »), jamais
   maquillées.

## 10. Recettes d'extension

### Ajouter un module de vie courante (2 minutes)

1. Ajouter une entrée `_mod(...)` dans `empire101.MODULES`
   (slug, titre, icône du sprite V8, description, libellé de
   valeur, statuts, catégories).
2. C'est tout : page, CRUD, recherche, filtres, stats, graphique,
   export/import CSV, calendrier, Aujourd'hui et recherche globale
   le prennent en charge. Ajouter son nom à `FEATURES` si c'est une
   nouveauté annoncée, et un test si le comportement est spécifique.

### Ajouter une page / une route

1. Service métier dans `empireXX.py` (validation, permissions,
   bornes, erreur typée).
2. Vue dans `viewsXX.py` (échappement, formulaires avec CSRF,
   aucun `style=`).
3. Route dans `webXX.py` (permission revérifiée, PRG), dispatch
   déjà branché dans `web.py` pour les routeurs existants.
4. Navigation dans `views.py`, palette dans `control.py`, aide
   dans `HELP_TOPICS` du routeur (repris par `guide.py`).
5. Tests : service + parcours HTTP (statut, marqueur, CSP,
   absence de `style=`).

### Ajouter une table / migrer le schéma

1. `ensure_schema(conn)` additif dans le module métier
   (`CREATE TABLE IF NOT EXISTS`, index).
2. Brancher dans `db.initialize()` sous `if version < N+1`,
   incrémenter `SCHEMA_VERSION`.
3. Test de migration : base ancienne avec données → nouvelle
   version, données intactes, idempotence.
4. Mettre à jour les assertions de schéma figées dans les tests
   historiques (rechercher `schema_version(), <ancien>`).

### Ajouter un graphique

Utiliser `design100.chart_bars / chart_line / chart_donut` :
SVG serveur, données réelles, `<title>`/`<desc>` pour les lecteurs
d'écran, aucun `style=`. Une série vide doit dire « Aucune donnée ».

## 11. Tests

- **65 fichiers** dans `tests/`, `unittest` stdlib, aucune
  dépendance. Suite complète : plusieurs minutes (serveurs HTTP
  éphémères, PBKDF2 réel). Lancer ciblé pendant le développement,
  complet avant livraison.
- Familles : métier par génération, parcours HTTP réels
  (`http.client` sur port éphémère), sécurité/adversarial,
  accessibilité (contrastes calculés), documentation (docstrings,
  routes citées par l'aide), robustesse (sauvegarde/restauration).
- Comptes de test : créer via `app.identity.create_emperor /
  create_account`, sessions via `begin_login`, CSRF via
  `security.new_token()` — voir `tests/test_v10_souveraine.py`
  comme modèle récent.
- **Ne jamais affaiblir un garde-fou pour faire passer un test** :
  corriger le code ou mettre à jour l'attente en la justifiant
  (ex. numéro de schéma après migration).

## 12. Livraison / release

1. Suite complète verte, nombre de tests noté.
2. ZIP propre : exclure `.tools/`, `__pycache__/`, contenu de
   `data/` (garder `data/.gitkeep`), bases et journaux.
   Nom : `IMPERIUM_OS_V<version>.zip` + fichier `.sha256`.
3. Tester l'extraction propre : dézipper ailleurs, lancer,
   `/health` annonce la version, fondation EMPEREUR, pages clés
   en 200.
4. Migration testée depuis la version précédente avec un vrai
   dossier `data/` copié.
5. Documentation à jour : README, ROADMAP, `docs/ARCHITECTURE_*.md`,
   guide de lecture, ce document si l'architecture bouge.
6. **GitHub** : dépôt `loukiancorreia47-del/imperium-os`, poussée
   uniquement après validation explicite de Sa Majesté.

Installation utilisateur : extraire dans un dossier neuf, copier
l'ancien `data\` **avant** le premier lancement, `INSTALLER.bat`,
puis `DEMARRER_IMPERIUM_OS.bat`. Migration automatique.

## 13. Limites connues et honnêtes

- HTTP local par défaut ; HTTPS possible via `--cert/--key` mais
  pensé pour le poste de Sa Majesté, pas pour une exposition
  internet publique sans reverse-proxy et durcissement réseau.
- Mono-processus threadé, SQLite : parfait en local, pas un
  service multi-utilisateurs à grande échelle.
- L'audit V10 mesure l'installation, pas l'histoire impériale ;
  il ne sonde pas Ollama en direct (configuration seulement).
- Le manifeste prouve un état agrégé, il ne remplace pas une
  sauvegarde. Les sceaux détectent l'altération, ils ne
  l'empêchent pas physiquement.
- Le chiffrement de fichiers (`files_crypto75.py`) est une
  construction maison documentée avec ses limites affichées ;
  pour un besoin critique, préférer un outil audité externe.
- Pages lourdes (~200 Kio) car CSS de toutes les générations
  inline : acceptable en local, à optimiser si un jour hébergé.

## 14. Reprise sans problème — check-list du successeur

1. Lire ce document + `docs/GUIDE_LECTURE_CODE.md` + README.
2. Lancer la suite complète et noter le compte de tests.
3. Créer une base de test, fonder un EMPEREUR de test, parcourir
   `/v10/aujourdhui`, `/v10/modules`, `/v10/outils`, `/v10`,
   `/v10/audit`.
4. Ne jamais travailler sur la base réelle de Sa Majesté ;
   toujours une copie.
5. Toute évolution : additive, testée, documentée, honnête sur
   ses limites. En cas de doute sur l'univers impérial : ne rien
   inventer, marquer À VÉRIFIER et demander l'arbitrage impérial.
6. Devise du projet, à garder en tête :
   « Comprendre. Analyser. Organiser. Exécuter. Vérifier. Archiver. »
