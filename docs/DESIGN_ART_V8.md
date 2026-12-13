# Identité visuelle V8 — blason, icônes, illustrations, graphiques

Module : `src/imperium_os/views80_art.py` (nouveau fichier, aucun existant
modifié). Tests : `tests/test_v8_art.py` (28 tests). Python bibliothèque
standard uniquement, SVG inline 100 % original, **aucune ressource
externe** (ni police web, ni image, ni CDN), aucun JavaScript.

## Direction artistique

Noir d'encre (`#06070c`) et or impérial (`#d4af37` → `#f3d97b`), dans la
continuité des thèmes existants (`views.py` : noir-or, pourpre, OVERDRIVE,
clair, solstice, anniversaire). Signature graphique unique : le **losange
d'or** — présent dans le blason, en accent de chaque icône, aux coins des
cadres et au centre des séparateurs. Trait fin (1,6 sur grille 24),
géométrie impériale (anneaux gradués, étoile à huit branches, couronne à
cinq pointes), halos doux, jamais d'effet gratuit.

Couleurs paramétrables par variables CSS, avec repli sur les variables de
thème existantes : `--art-or` (← `--gold`), `--art-or-clair` (← `--gold2`),
`--art-or-sombre` (← `--gold3`), `--art-encre` (← `--bg`),
`--art-texte` (← `--text`). Changer de thème recolorie donc toute
l'identité sans toucher au code.

## 1. Blason impérial — `crest(variant, size, title, devise, initials, color)`

| Variante | Usage | Poids mesuré |
|---|---|---|
| `complet` | marque, connexion, en-têtes | ≈ 4,4 Ko |
| `monochrome` | impression, gravure, `currentColor` | ≈ 3,8 Ko |
| `favicon` | 16–64 px, couleurs concrètes, `xmlns` | ≈ 1,2 Ko |
| `ceremoniel` | grand format : rayons, lauriers, ruban à la devise | ≈ 8,2 Ko |

Composition originale : anneau à 60 graduations (les règnes), double
filet, losange, couronne à cinq pointes avec orbes et bandeau gemmé de
trois losanges, étoile à huit branches, halo radial, dégradé d'or
diagonal. `crest_favicon_data_uri()` fournit le favicon en data URI
(zéro requête). `color="#rrggbb"` surcharge l'or (validé, anti-injection).

## 2. Icônes — `icon()`, `icon_sprite()`, `icon_use()`

**75 icônes originales** couvrant la navigation réelle relevée dans
`views.layout` et les `NAV_ITEMS` V5.5→V7.5 : tableau de bord, salle de
contrôle, chat 7874, messagerie, archives, décisions, personnel,
départements, chronologie, coffre, vote, maintenance, objectifs,
calendrier, statistiques, automatisations, fichiers, documents, aide,
paramètres, sécurité, pont, gardiens, renseignement, économie, unités,
carte, globe, recherche, notifications, compte(s), audit, système,
NOVA CORE, OVERDRIVE, déconnexion, tâches, notes, corbeille, favoris,
signatures, délégations, versions, modèles, journal, conseil,
constitution, simulation, ciel, trône, atelier, qualité, concentration,
mural, webhooks, ordonnanceur, quotas, historique, clés API, nominations,
officiel, mémoire, actions, boîte de réception, import, rapports,
suggestions, rappels, présentation, installation, télécommande, cadenas,
étoile, couronne.

- Alias des clés historiques de `views._ICONS` (`dashboard`, `chat`,
  `vault`, `polls`, `settings`, `logout`, `control`, `users`…) : la
  navigation existante se branche sans réécriture.
- Performance : `icon_sprite()` une fois par page (≈ 17 Ko pour les 75,
  `<symbol>`), puis `icon_use(nom)` ≈ 0,35 Ko par occurrence ; ou
  `icon(nom)` autonome (< 1,2 Ko).
- Décorative par défaut (`aria-hidden`) ; `label=` la rend informative
  (`role="img"` + `<title>`). Nom inconnu → `KeyError` explicite.

## 3. États vides — `empty_state(kind, title, text, action)`

Scènes originales 320×200, trait doré sur halo : `archives` (rayonnages
aux emplacements vides), `taches` (soleil levant, cases cochées),
`messages` (enveloppe et étoile), `recherche` (loupe parmi les étoiles),
`erreur-404` (arche impériale brisée), `maintenance` (deux engrenages),
`generique` (losange-étoile). Illustration décorative, titre et texte
échappés, action optionnelle `(href interne, libellé)` validée
(`/…` ou `#…` uniquement — `javascript:` et URL externes refusées).

## 4. Graphiques SVG — données réelles en entrée

| Fonction | Rendu |
|---|---|
| `area_chart(data, title, unit)` | courbe lissée Catmull-Rom, aire dégradée or, grille, points titrés |
| `bar_chart(data, title, unit)` | barres dégradées, valeur au sommet |
| `ring_progress(value, max, label)` | anneau doré, pourcentage serif au centre |
| `gauge(value, min, max, label)` | jauge semi-circulaire, aiguille losange |
| `sparkline(values, label)` | mini-courbe pour cartes et listes |
| `calendar_heatmap(days, title)` | colonnes de 7 jours, intensité dorée, légende |

Entrées : `dict` ou liste de paires `(libellé, valeur)` ; valeurs non
finies neutralisées, séries bornées (120 points, 24 barres, 371 jours),
identifiants de dégradés uniques par appel. Chaque graphique porte
`role="img"`, `<title>`, `<desc>` résumée (min/max/tendance) **et un
tableau `.art-sr-only`** avec les valeurs exactes — l'information n'est
jamais portée par la seule couleur ni le seul dessin.

## 5. Motifs et fonds — `CSS_ART`, `pattern_defs()`, `ornamental_divider()`

Classes prêtes à poser : `.art-halo` (halo doré), `.art-grille` (grille
impériale 44 px), `.art-grain` (grain fin en dégradés CSS, aucun fichier),
`.art-fond-imperial` (fond complet), `.art-cadre` (double filet or, coins
en losange), `.art-divider` (filets + losange + libellé espacé).
`pattern_defs()` expose trois motifs SVG réutilisables
(`art-motif-grille`, `art-motif-losanges`, `art-motif-points`).

## Accessibilité

- Décoratif : `aria-hidden="true"` + `focusable="false"` ; informatif :
  `role="img"` + `<title>`/`<desc>` (+ tableau sr-only pour les données).
- Contrastes déclarés dans `CONTRAST_PAIRS` et **calculés par les tests** :
  texte/fond 17,1:1, or clair/fond 14,4:1, or/fond 9,2:1, texte sur or
  8,9:1 (AAA) ; or thème clair 6,3:1 (AA).
- Animations (rotation lente des anneaux, tracé des courbes, montée des
  barres, flottement des états vides) **uniquement** sous
  `prefers-reduced-motion: no-preference`, coupées en `reduce`.
- `forced-colors: active` et impression gérés dans `CSS_ART`.

## Intégration (par le coordinateur, aucun fichier existant touché ici)

1. `views.layout` : ajouter `views80_art.CSS_ART` au `<style>` et
   `views80_art.icon_sprite()` + `pattern_defs()` en tête de `<body>`.
2. Remplacer `CREST_SVG` par `crest("complet", 46)` (marque) /
   `crest("ceremoniel", 320, title="Blason impérial")` (intro, trône) ;
   favicon : `crest_favicon_data_uri()` à la place de `FAVICON`.
3. Navigation : `_icon(name)` → `icon_use(name)` (alias compatibles).
4. États vides existants (`.empty`) → `empty_state(kind, action=…)`.
5. Statistiques/rapports : `area_chart`, `bar_chart`, `ring_progress`,
   `gauge`, `sparkline`, `calendar_heatmap` avec les agrégats réels.
6. Page 404 : `empty_state("erreur-404", action=("/dashboard", …))`.

Vérification : `python3 -m unittest tests.test_v8_art` — 28 tests
(XML strict sur chaque SVG, échappement XSS, contrastes, tailles
bornées, zéro ressource externe).
