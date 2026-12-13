# IMPERIUM OS V8.0 — graphique total « Obsidienne & or liquide »

Version 8.0.0 à la livraison, **8.0.1** après la boucle graphique
du garde-fou 07 h 10 (2026-12-13) : audit adversarial
graphisme/accessibilité/sécurité, corrections verrouillées par
`tests/test_v801_graphique.py` (intro écrans bas + focus confiné +
`inert`, TOTP V8, 3D pincement/scroll/performance, CSS dédupliqué,
thèmes solstice/anniversaire et personnalisé sur V8, compteurs
honnêtes, durcissement href/expurgation/identifiants). Schéma v12
additif (tables `v80_*`), migration V7.5 → V8.0 sans perte
(testée), aucun changement de schéma en 8.0.1. Python bibliothèque
standard uniquement, SQLite locale, aucune ressource externe.
Limite honnête inchangée : rendu navigateur réel non exécuté ici.

Ordre de Sa Majesté (2026-12-13, 06 h 08) : *« le logiciel le plus
beau qui existe au monde… une claque quand il s'allume »*. Six
domaines livrés non branchés ont été intégrés par le Gardien des
Systèmes (G-002) : design, intro, art, cœur de données,
administration, durcissement adversarial.

## Graphique, page par page

- **Allumage** (`/login`, `/setup`) : intro cinématique V8
  (poussière d'or, blason qui se trace, lignes de statut,
  « Autorité impériale reconnue. »), écrans d'entrée refondus
  (`views80_intro.auth_page_v8`, mêmes champs/routes/CSRF/WebAuthn
  que l'ancien `views.auth_page`). Jamais bloquante : sans JS ou
  en `prefers-reduced-motion`, le formulaire est immédiat ;
  désactivable par la préférence existante.
- **Toutes les pages** (layout) : direction artistique
  « Obsidienne & or liquide » (`views80_design.CSS80`, jetons
  `--v80-*` par thème `body.theme-*`, contrastes AAA prouvés par
  calcul dans les tests du domaine), identité `views80_art`
  (`CSS_ART`, blason décliné `crest("complet")` en marque et
  partout où vivait l'ancien `CREST_SVG`, favicon blason en data
  URI, sprite d'icônes + motifs SVG en tête de `<body>`,
  `_icon()` → `icon_use()` avec repli historique), conteneur
  `<main class="v80">`, navigation V8, séparateur ornemental au
  pied. Sélecteurs `.v80-*`/`.art-*` scopés : les anciennes pages
  gardent leur mise en page, avec la nouvelle identité.
- **Atelier `/v80`** : héros aurore/or liquide, compteurs réels
  (comptes, sessions, décisions, documents…), graphiques SVG sur
  séries d'activité réelles (14 jours), galerie de composants
  étiquetée démonstration.
- **Scènes 3D** `/v80/trone` (décor symbolique étiqueté, écrans aux
  compteurs réels), `/v80/reseau` (Empereur, Grand Chancelier réel
  ou « poste à pourvoir », 7874, six Gardiens, départements réels
  ou À VÉRIFIER), `/v80/regnes` (hélice des 150 règnes, or =
  VALIDÉ transmis, gris-bleu = À VÉRIFIER). WebGL maison, repli 2D,
  équivalent texte complet, pause hors écran, mouvement réduit
  respecté. Limite honnête : le rendu WebGL réel n'a pas été
  exécuté faute de navigateur dans ce chantier ; la vérification
  porte sur le HTML servi, la syntaxe JS (`node --check`) et les
  garanties testées des domaines.
- **Graphiques `/v80/graphiques`**, **journal instrumenté
  `/v80/journal`**, **délégations `/v80/delegations`**, **mural
  persisté `/v80/mural`** (réappliqué sur `/wall`, URL explicite
  prioritaire), **archive froide chiffrée
  `/v80/archives-froides`** (EMPEREUR seul, aucune métadonnée en
  clair, restauration en base séparée).
- **Administration** `/v80/admin` (+ statut, alertes 7874,
  métriques historisées avec relevé horaire sur l'ordonnanceur,
  rétention simulée avant application, maintenance planifiée),
  **confidentialité** `/v80/confidentialite` (export personnel
  JSON `no-store`, effacement préparé sans suppression aveugle),
  **tour guidé** `/v80/onboarding`, **mentions** `/v80/mentions`
  (licence du projet : à définir par Sa Majesté, affichée telle
  quelle).
- **Gate maintenance** : pendant une fenêtre planifiée, les
  non-EMPEREUR reçoivent 503 (GET et POST) ; liste blanche
  login/setup, `/v80/admin/statut`, `/v80/mentions`, déconnexion.
  L'EMPEREUR n'est jamais bloqué. L'API à clé (acteur EMPEREUR)
  n'est pas concernée.

## Sécurité — défauts D1–D5 corrigés

Détail et preuves : `docs/SECURITE_V8.md`, tests inversés dans
`tests/test_hardening_v8.py`.

- **D1 nonce CSP aveugle** : `security.apply_csp_nonce` ne remplace
  plus que le marqueur serveur `nonce="__IMPERIUM_CSP_NONCE__"`,
  posé par tous les gabarits émettant `<script>`/`<style>`
  (layout, vues V2.5→V8, guide, thème personnalisé, blocs JSON de
  scènes). Une balise injectée reste sans nonce et bloquée.
  Limite honnête : le marqueur n'est pas un secret ; la défense
  première reste l'échappement systématique. Toute nouvelle vue
  émettant un script/style doit poser le marqueur (échec fermé).
- **D2 href non filtrés** : `hardening80.safe_href80` branché au
  rendu (`views75`, `views25`, `_safe_link` `views30`/`views65`)
  et au stockage (`empire75.dispatch_notification`).
  `javascript:`/`data:`/antislash/protocole-relatif refusés ; les
  liens `http://` externes de views30 ne sont plus cliquables
  (https externe conservé), choix assumé.
- **D3 journal forgeable** : `empire75.record_change` exige la
  nouvelle permission `changelog.write` (EMPEREUR/ADMINISTRATEUR) ;
  les mutations internes gardent `_record_change` après leur
  propre contrôle. `record_change80` reste une API interne sans
  route (acteur actif journalisé, chaîne de hachage).
- **D4 délégation après rétrogradation** :
  `active_delegations_for` revérifie que le délégant détient
  encore la permission par son rôle actuel.
- **D5 différées visibles** : `list_notifications` exclut les
  notifications différées avant livraison ; seul
  `deferred_pending` (nombre, sans contenu) est exposé.
- Mineur : thème personnalisé validé en valeur (`rgba(999,…)`
  refusé) ; `views80_art` ne contient plus aucun attribut `style=`
  (sprite/motifs/couleur du blason en classes et attributs SVG).
- `NEVER_DELEGABLE` étendu : purge/rétention, maintenance, export
  personnel d'autrui, archive froide chiffrée, délégations V8,
  gestion murale d'autrui, recherche profonde (gestion),
  `changelog.write`.

CSP inchangée et toujours sans `unsafe-inline` :
`script-src 'nonce-…' 'strict-dynamic'`, `style-src-attr 'none'`,
`script-src-attr 'none'`, aucune source externe. Vérifié sur le
HTML servi (chaque balise script/style porte le nonce de la
réponse, aucun placeholder restant, aucun `style=`).

## Permissions et schéma

- `identity.PERMISSIONS` fusionne `PERMISSIONS_V80` (cœur) et
  `PERMISSIONS_V80_ADMIN` (admin) ; `v80.view` pour les trois
  rôles, archive froide chiffrée et purge/maintenance/export
  d'autrui pour l'EMPEREUR seul. Permissions revérifiées dans
  `web80` (délégations V7.5+V8 effectives via `web80.can80`) et
  dans les services.
- Schéma v12 : `empire80_core.ensure_schema` +
  `empire80_admin.ensure_schema` dans `Database.initialize` quand
  `user_version < 12`, additif, sans perte (migration testée avec
  données V7.5 conservées et réouverture idempotente).

## Limites honnêtes

- Rendu navigateur réel non exécuté dans ce chantier (pas de
  navigateur) : verdicts sur HTML servi, en-têtes et tests.
- Chiffrement d'archive/métadonnées : construction maison héritée
  de `files_crypto75`, documentée, non standardisée, sans audit
  externe. Mot de passe d'archive perdu = archive perdue.
- Index de recherche profonde livré et créé (v12) mais non alimenté
  automatiquement depuis les sources réelles : aucune route de
  recherche V8 n'est exposée tant que le coordinateur n'a pas
  branché `rebuild_index` sur les sources (le repli honnête
  étiqueté reste le comportement). Métadonnées de fichiers
  chiffrées : API livrée, branchement upload/liste à faire.
- Effacement personnel : préparation seulement (rapport
  d'impact), acte effectif séparé validé par Sa Majesté.
- Alertes 7874 calculées à la demande, non poussées en
  notification. Statut Ollama sondé en direct (cache existant),
  Pont « non testé » sans sonde.
- Poids de page : layout ≈ 178 Ko HTML (≈ 39 Ko gzip) avec CSS
  design+art et sprite ; acceptable en local, à surveiller si
  l'accès distant se développe.
- `require-trusted-types-for` toujours non activable (deux
  `innerHTML` sains subsistent dans views.py).

## Preuves

- Domaines : design 21, intro 22, art 28, cœur 42, admin 27,
  durcissement 23 tests (défauts inversés après correction).
- Intégration : `tests/test_web_v8.py` (HTTP réel : intro, pages
  200, CSP, permissions, gate maintenance, POST PRG,
  téléchargements, migration v11→v12).
- Suite complète : voir le rapport de palier (lanceur parallèle
  `tests/test_perf_suite.py`, bases temporaires hors `data/`).
