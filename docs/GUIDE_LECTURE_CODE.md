# Guide de lecture du code — IMPERIUM OS

> Objectif : un développeur qui découvre le projet comprend
> l'architecture en **30 minutes**, puis sait où chercher chaque
> chose. Ce guide est la porte d'entrée ; les documents
> `ARCHITECTURE_V*.md` racontent ensuite l'histoire version par
> version.

## 1. Ce qu'est le logiciel, en une phrase

Un site web local (Python, **bibliothèque standard uniquement**,
SQLite locale, aucune ressource externe) qui sert d'environnement
informatique impérial : identité et permissions, archives,
décisions, départements, personnel, maintenance, documents,
messagerie, 3D, administration — le tout en français, noir et or,
avec une sécurité stricte (CSP sans `unsafe-inline`, CSRF,
permissions vérifiées côté serveur).

Lancement : `PYTHONPATH=src python3 -m imperium_os`, puis
http://127.0.0.1:8787/ (Windows : `INSTALLER.bat` puis
`DEMARRER_IMPERIUM_OS.bat`, voir `INSTALLATION_WINDOWS.md`).

## 2. Le chemin d'une requête (à lire en premier)

```
navigateur
  → web.py            serveur HTTP, routage, gardes (session, CSRF,
                      permissions, en-têtes de sécurité)
  → web30/50/…/80.py  routes ajoutées par chaque grande version
  → empire*.py        logique métier + accès SQLite (requêtes
                      paramétrées, jamais de SQL concaténé)
  → views*.py         fabrication du HTML (échappement systématique)
  → réponse           HTML + CSS/JS inline signés par nonce CSP
```

Règle d'or : **les vues ne touchent jamais la base, le métier ne
fabrique jamais de HTML, les routes ne contiennent pas de logique
métier lourde.** Si vous cherchez « où est calculée cette valeur »,
c'est dans un `empire*.py` ; « où est affichée cette page », dans
un `views*.py` ; « qui a le droit d'y accéder », dans un `web*.py`.

## 3. Carte des modules (`src/imperium_os/`)

### Fondations — lire dans cet ordre

| Module | Rôle en une phrase |
|---|---|
| `__init__.py` | Version du logiciel (`__version__`) et résumé des versions. |
| `__main__.py` | Point d'entrée : arguments `--host/--port/--db/--cert/--key`, démarrage du serveur. |
| `db.py` | Base SQLite : création, migrations versionnées (schéma v14), helpers de requêtes. |
| `identity.py` | IMPERIAL IDENTITY : comptes, rôles (EMPEREUR/ADMINISTRATEUR/AGENT), permissions, sessions. |
| `security.py` | Mots de passe (PBKDF2), TOTP, CSRF, en-têtes, échappement HTML. |
| `security_audit.py` | Audit de sécurité intégré scoré (page `/securite`, EMPEREUR seul). |
| `hardening55/60/75/80.py` | Durcissements adversariaux de chaque version (défauts trouvés en pentest interne, corrigés et testés). |
| `qr_webauthn.py` | QR codes et WebAuthn en bibliothèque standard. |
| `files_crypto75.py` | Chiffrement des fichiers gérés (construction maison documentée, limites affichées). |
| `scheduler.py` | Ordonnanceur de fond idempotent (tâches jamais rejouées après redémarrage). |
| `search75.py` | Recherche fédérée étendue à curseur. |

### Métier — un fichier par grande version, additif

| Module | Contenu |
|---|---|
| `empire30.py` | Cœur V3 : mémoire unifiée sourcée, Pont Impérial, Gardiens, utile quotidien, Empire gouverné. |
| `empire50.py` | V5 : objectifs, maintenance, calendrier, automatisations, qualité. |
| `empire55.py` | V5.5 : messagerie, fichiers gérés, documents riches versionnés, rapports PDF. |
| `empire60.py` | V6 : favoris, commentaires, vues enregistrées, import guidé, corbeille. |
| `empire65.py` | V6.5 : suggestions 7874, résumés, recherche sémantique locale, récurrences. |
| `empire70.py` | V7 : règles avancées, rapports programmés, quotas, archivage froid. |
| `empire75.py` | V7.5 : notifications unifiées, versions/diff, signatures multiples, délégations. |
| `empire80_core.py` | V8 cœur : graphiques d'activité, journal instrumenté chaîné, délégations multi-permissions, archive froide chiffrée. |
| `empire80_admin.py` | V8 admin : statut, alertes, métriques, rétention, maintenance planifiée, confidentialité. |
| `empire100.py` | V10 finale : centre final, audit de préparation mesuré, sceaux chaînés SHA-256, manifeste vérifiable. |
| `empire101.py` | V10 Édition souveraine : 44 modules vie courante/Empire bornés au compte, Aujourd'hui, flashcards, calculateurs, graphiques data. |
| `design100.py` | Refonte graphique V10 : CSS100, effets spéciaux, thèmes, graphiques SVG serveur. |
| `empire3d.py` | Données des scènes 3D (globe, hiérarchie, 150 règnes, trône) — données réelles ou étiquetées. |
| `assistant.py` | « Parler à 7874 » : liaison Ollama locale, repli honnête sans IA, flux. |
| `control.py` | Salle de contrôle : état système, briefing, palette. |
| `modules.py` | Registre des modules/pages du logiciel. |
| `guide.py` | Contenu de l'aide intégrée `/aide`. |

### Routes — un fichier par grande version

`web.py` (serveur + routes de base), puis `web30.py`, `web50.py`,
`web55.py`, `web60.py`, `web65.py`, `web70.py`, `web75.py`,
`web80.py`, `web100.py` (V10 finale), `web101.py` (V10 Édition souveraine), `web3d.py`. Chaque fichier expose une fonction
d'enregistrement des routes de sa version ; les gardes
(authentification, permission, CSRF) sont appliquées avant le
handler, jamais dedans par oubli.

### Vues — fabrication du HTML

`views.py` (pages de base et layout), `views25/30/50/55/60/65/70/75.py`
(pages de chaque version), `views_security.py`, `views3d.py`, et la
V8 graphique : `views80_design.py` (direction artistique
« Obsidienne & or liquide », jetons, CSS), `views80_intro.py`
(allumage cinématique), `views80_art.py` (blason, icônes, motifs),
`views80_core.py`, `views80_admin.py`.
V10 finale : `views100.py` (centre final, audit, sceaux, manifeste) et `views101.py` (vie courante, modules, outils, graphiques).

## 4. Conventions du code

- **Français partout** : noms, docstrings, commentaires, interface
  (vouvoiement). Les suffixes de version (`empire75`, `web80`)
  indiquent la version qui a introduit le module ; le code nouveau
  s'ajoute, l'ancien ne se réécrit pas sans raison — c'est ce qui
  rend les migrations et les audits traçables.
- **Docstring sur chaque module et fonction publique** : à quoi ça
  sert, entrées, sorties, effets de bord. Les commentaires
  expliquent le **pourquoi**, pas le quoi.
- **Sécurité non négociable** : requêtes SQL paramétrées,
  échappement HTML de toute donnée affichée, CSRF sur les POST,
  permissions vérifiées côté serveur, aucun `style=` inline,
  aucun script sans nonce CSP, href en liste blanche.
- **Honnêteté des données** : rien d'inventé. Les six départements
  restent « nom à retrouver », les règnes inconnus sont
  À VÉRIFIER, les simulations sont étiquetées SIMULATION, les
  dépendances (Ollama, navigateur) sont dites telles quelles.
- **Bibliothèque standard uniquement** : si un import n'est pas
  dans la stdlib Python, il n'entre pas. Aucune ressource externe
  (CSS/JS/SVG inline) : le logiciel tourne hors ligne sur le PC.
- **Tests** : `tests/test_*.py`, un fichier par domaine/version.
  Lancer : `PYTHONPATH=src python3 -m unittest discover -s tests`.
  Les tests utilisent des bases temporaires ; `data/` ne doit
  jamais contenir de base de test.

## 5. Parcours de lecture en 30 minutes

1. `__main__.py` (5 min) — comment le logiciel démarre.
2. `web.py`, fonction de routage et gardes (10 min) — comment une
   requête est reçue, authentifiée, autorisée.
3. Un couple métier+vue au choix, par exemple `empire80_core.py`
   puis `views80_core.py` (10 min) — le motif qui se répète
   partout : route → métier → vue.
4. `db.py`, section migrations (5 min) — comment le schéma a
   grandi de v1 à v12 sans perte.

Ensuite, `docs/ARCHITECTURE_V8.md` pour l'état actuel, et les
`ARCHITECTURE_V*.md` antérieurs pour l'histoire.

## 6. Glossaire

- **7874** : l'Ordinateur Impérial, l'assistant central. Dans le
  logiciel, « Parler à 7874 » est le module `assistant.py`.
- **Pont Impérial** : export/import JSON signé HMAC entre le site
  local et l'assistant, pour une mémoire unifiée (`docs/PONT_IMPERIAL.md`).
- **Gardiens** : six chefs de service internes (Archives, Systèmes,
  Quotidien, Mondes, Machines, Vigilance) — structure informatique
  de 7874, distincte des six départements impériaux historiques.
- **OVERDRIVE** : protocole d'administration informatique de 7874
  dans l'univers impérial ; dans le logiciel, un mode d'affichage
  et des garde-fous, jamais un contournement de sécurité réel.
- **Statuts documentaires** : VALIDÉ / EN COURS / PROPOSÉ /
  ARCHIVÉ / À VÉRIFIER — affichés tels quels, jamais embellis.
- **Nonce CSP** : jeton aléatoire par réponse qui autorise les
  scripts/styles inline légitimes ; la V8 utilise un marqueur
  serveur remplacé à l'envoi (voir `docs/SECURITE_V8.md`).
