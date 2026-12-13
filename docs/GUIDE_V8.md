# IMPERIUM OS V8 — Guide graphique « Obsidienne & or liquide »

> Ordre de Sa Majesté (2026-12-13, 06 h 08) : *« Je veux qu'à huit
> heures ça soit le logiciel le plus beau qui existe au monde, le
> plus original, le plus démarqué des autres mais toujours aussi
> magnifique et que tu prends une claque quand il s'allume. »*
>
> Réponse du domaine D : un système de design complet et autonome
> dans `src/imperium_os/views80_design.py`, prouvé par
> `tests/test_v8_design.py` (21 tests). Aucun fichier existant n'a
> été modifié : le coordinateur branche, ce guide dit exactement où.

## 1. Direction artistique

**Obsidienne & or liquide.** Noir profond bleuté (`#05060a`), or en
dégradé à trois tons (jamais un aplat jaune), lumière d'aurore lente
derrière le verre dépoli, grain fin en pointillés dorés, filets d'or
d'un pixel en tête des cartes, profondeur par ombres longues et
reflets internes. C'est l'identité d'un palais la nuit, pas celle
d'un tableau de bord générique.

**Typographie 100 % système** (aucune police externe — CSP et
hors-ligne obligent), exploitée au maximum :

- serif display Georgia / Palatino pour les titres et les grands
  chiffres, en `text-wrap: balance` ;
- capitales espacées (`letter-spacing: .42em`) pour les kickers,
  `.14em` pour les boutons ;
- chiffres tabulaires (`tabular-nums`) sur compteurs, tableaux,
  jauges et graphiques : rien ne « saute » quand un chiffre change ;
- titre héros en or liquide (`background-clip: text`) avec repli
  couleur pleine AAA si le dégradé n'est pas rendu.

**La claque à l'allumage** (`hero()`) : aurore animée lente, blason
V8 original qui se trace (anneau orbital en rotation 40 s, losange
en `stroke-dashoffset`), titre serif géant en or liquide, entrée en
cascade des éléments (délais quantifiés `v80-d1`…`v80-d12`),
compteurs réels en cartes de verre. Tout s'arrête net sous
`prefers-reduced-motion`.

## 2. Thèmes — magnifiques et AAA prouvés

Quatre thèmes, greffés sur les classes existantes
`body.theme-noir-or / theme-pourpre / theme-clair / theme-overdrive`
(aucun nouveau réglage à créer ; solstice/anniversaire héritent des
jetons noir/or). Les jetons `--v80-*` sont définis en Python
(`THEME_TOKENS`) et **génèrent** le CSS servi : la preuve porte sur
le CSS réel, pas sur une copie.

| Thème | Pire texte (11 couleurs × 4 fonds) | Pire badge | Bouton or | Bordure champ | Texte principal |
|---|---|---|---|---|---|
| noir-or (défaut) | **8,96:1** (faint sur panel2) | 8,85:1 | 11,43:1 | 6,57:1 | 17,75:1 |
| pourpre impérial | **8,98:1** (faint sur panel2) | 8,85:1 | 11,24:1 | 6,12:1 | 17,82:1 |
| clair ivoire/or | **7,86:1** (ok sur bg2) | 7,94:1 | 9,74:1 | 5,95:1 | 15,46:1 |
| OVERDRIVE rouge | **9,31:1** (faint sur panel2) | 8,85:1 | 10,99:1 | 6,98:1 | 18,30:1 |

AAA texte normal = 7:1 ; non-texte (bordures de champs, focus) =
3:1, mesuré entre 5,95:1 et 15,38:1. Le filet décoratif
`--v80-line` (< 3:1) ne porte aucune information ; les bordures
fonctionnelles sont, elles, largement au-dessus du seuil.
Limite honnête : verre dépoli et dégradés ne sont pas mesurables
par calcul — les ratios prouvés portent sur les couleurs pleines
des jetons, et le texte ne repose jamais sur le seul dégradé.

## 3. Composants (tous dans `views80_design.py`)

| Composant | Fonction | Points forts |
|---|---|---|
| Héros « claque » | `hero()`, `crest80()` | aurore, blason tracé, or liquide, cascade |
| Boutons | `link_button()` | or liquide à reflet traversant, verre, danger ; 44 px ; href liste blanche |
| Cartes | `card80()`, `stat_card()` | verre dépoli, filet d'or, soulèvement + halo au survol |
| Badges | `badge80()` | 7 tons AAA, pastille (couleur jamais seule), variante pulsée |
| Jauges | `gauge80()`, `radial_gauge()` | `progressbar` ARIA, largeur quantifiée en classe (CSP) |
| Champs | CSS `.v80-champ` | verre sombre, bordure ≥ 3:1, focus or double anneau |
| Tableaux | `table80()` | en-tête collant, zébrures dorées, chiffres tabulaires, défilement mobile |
| Graphiques SVG | `chart_bars/line/donut/heatmap`, `sparkline()` | serveur, valeurs réelles étiquetées, négatifs sous l'axe, `<title>/<desc>` + équivalent texte |
| États vides | `empty_state()` | 5 illustrations SVG originales (trône, globe, archives, constellation, parchemin), honnêtes |
| Erreur / chargement | `error_state()`, `loading_state()` | `role=alert`, squelettes à reflet, `aria-busy` |
| Alertes / toasts | `alert80()`, `toast80()` | 4 tons AAA, icône + texte |
| Accordéon, étapes, chip, onglets, ornement | `accordion80()`, `steps80()`, `chip80()`, `tabs80()`, `ornament()` | natifs (`details`), `aria-current`, initiales en médaillon d'or |
| Icônes | `icon()`, `ICONS80` | 20 icônes originales, grille 24, trait 1,7, bouts ronds |
| Citation, code, kbd | CSS `.v80-citation/.v80-code/kbd` | serif or, mono système |

Micro-animations : entrée en cascade, reflet qui traverse l'or au
survol, aurore lente (26 s), pulsation des badges « en cours »,
soulèvement des cartes, jauges qui se remplissent. **Tout** est
coupé par `prefers-reduced-motion: reduce` (animations *et*
transitions, testé), couleurs forcées Windows respectées
(`forced-colors`), impression nettoyée, responsive en 3 paliers
(1100 / 820 / 560 px), cibles tactiles ≥ 44 px.

## 4. Scènes 3D spectaculaires mais fluides

WebGL1 maison, inline, aucune ressource externe ; moteur statique
partagé, plusieurs scènes par page possibles.

| Scène | Page | Données |
|---|---|---|
| Salle du trône stylisée | `throne_scene_page(counters)` | décor symbolique étiqueté (estrade, trône, piliers, sol) ; écrans aux **compteurs réels** transmis, aucun chiffre inventé |
| Réseau des départements | `network_scene_page(departments, guardians, chancellor_label)` | Empereur au sommet, Chancelier, 7874 au centre, Gardiens en anneau, départements en orbite ; inconnu = « à retrouver » À VÉRIFIER |
| Chronologie des règnes | `timeline_scene_page(reigns)` | hélice des 150 règnes ; or = VALIDÉ transmis, gris-bleu = À VÉRIFIER ; comptes exacts |

Garanties (testées) : données en bloc `application/json` échappé
(`safe_json80` : `<`, `>`, `&`, U+2028/U+2029 neutralisés,
`allow_nan=False`), JS statique sans aucune donnée interpolée,
panneau et étiquettes en `textContent` uniquement (aucun
`innerHTML`, aucun `eval`), repli 2D canvas si WebGL absent ou
contexte perdu, équivalent texte complet toujours présent (JS ou
non, `<noscript>` inclus), pause hors écran
(`IntersectionObserver`) et onglet caché (`visibilitychange`),
`prefers-reduced-motion` = aucune rotation automatique (écouté en
direct), DPR ≤ 2, étiquettes ≤ 24, sélection clic/clavier
(flèches, `+`/`−`, `0`, `[`/`]`), panneau `aria-live`, boutons
Pause/Recentrer. Syntaxe JS vérifiée par `node --check` dans les
tests quand node est présent.

Limite honnête : le rendu WebGL réel n'a pas été exécuté faute de
navigateur dans ce chantier ; le repli 2D et le texte couvrent son
absence, et la géométrie/projection est la même dans les deux voies.

## 5. CSP stricte, sans `unsafe-inline`

Mécanisme existant vérifié dans `security.py` / `web.py` : nonce par
réponse injecté dans chaque `<style>`/`<script>` servi
(`apply_csp_nonce`), `style-src-attr 'none'`,
`script-src-attr 'none'`. Ce module s'y conforme strictement :

- CSS = un bloc `<style>` (`style_element()` / `CSS80`, ~28 Ko) ;
- JS = un bloc `<script>` statique par scène (~13 Ko) ;
- **aucun** attribut `style=`, **aucun** gestionnaire `on*=`
  (testé par expression régulière sur toutes les pages) ;
- valeurs dynamiques quantifiées en classes (`v80-w-0`…`v80-w-100`,
  `v80-d1`…`v80-d12`) ou en géométrie SVG numérique validée ;
- aucune URL externe (ni CDN, ni police, ni image) : tout inline.
  Pas besoin de route `/assets/*.css` : le mécanisme nonce existant
  suffit et garde la CSP actuelle intacte.

## 6. Intégration par le coordinateur

Aucun fichier existant touché. Branchement minimal :

1. `from . import views80_design` dans le module de routage choisi
   (ou un futur `web80.py` sur le modèle de `web75.py`).
2. Routes GET authentifiées proposées (`ROUTES80`) : `/v80`
   (atelier), `/v80/trone`, `/v80/reseau`, `/v80/regnes`.
   Permission : créer `v80.view` ou réutiliser `throne.view` /
   `control.view`. Le CSRF est sans objet (GET de lecture).
3. Données réelles à passer (déjà produites par les services) :
   compteurs du tableau de bord → `throne_scene_page(counters)` ;
   départements/Gardiens → `network_scene_page(...)` ; fiches de
   règnes → `timeline_scene_page(reigns)` ; séries d'activité →
   `design_hub_page(summary, series)`. Sans données, les pages
   affichent des états vides honnêtes.
4. Le corps de page retourné inclut déjà `style_element()` ; le
   layout existant et le nonce CSP de `web.py` font le reste.
   Pour appliquer la direction artistique au-delà de ces pages,
   injecter `style_element()` après la feuille principale dans
   `views.layout` et poser la classe `v80` sur le conteneur
   principal : les composants cohabitent avec l'existant (préfixe
   `v80-` partout, aucune collision).
5. Thèmes : rien à faire, les classes `body.theme-*` existantes
   pilotent les jetons V8.

## 7. Preuves

```
python3 -m unittest tests.test_v8_design -v
→ 21 tests, OK (~0,5 s, aucune base, aucun PBKDF2)
```

Couverture : contrastes AAA des 4 thèmes (texte, badges, boutons,
scène, champs, focus), jetons générant le CSS servi, CSP (aucun
`style=`/`on*=`/URL externe), XSS (HTML, JSON, href), présence des
jetons/composants/icônes, reduced-motion/forced-colors/responsive/
print, graphiques accessibles et robustes (valeurs sales, NaN,
négatifs), scènes (données réelles ou À VÉRIFIER, comptes des
règnes, repli + texte + contrôles), garanties du moteur JS et
`node --check`.

## 8. Ce qui a été abandonné (ordre du 06 h 08)

Concentration totale sur le graphique : l'aide V8
administration/rétention et l'accélération de la suite de tests,
prévues par la mission initiale du domaine D, n'ont **pas** été
faites. Elles pourront reprendre sur ordre ultérieur ; le présent
guide est le guide graphique V8.
