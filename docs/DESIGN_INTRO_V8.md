# DESIGN — Intro d'allumage V8 et écrans d'entrée

Domaine : intro cinématique + connexion + « Fonder l'Empire ».
Livrable autonome, **aucun fichier existant modifié** : le
coordinateur intègre. Ordre impérial : « le logiciel le plus beau
qui existe au monde… que tu prends une claque quand il s'allume ».

## Fichiers livrés

| Fichier | Rôle |
|---|---|
| `src/imperium_os/views80_intro.py` (859 lignes) | Blason SVG original, CSS, JS, intro, connexion, fondation, 4 thèmes |
| `tests/test_v8_intro.py` (22 tests) | Échappement, CSP, reduced-motion, skip, contrastes AAA calculés, animations |
| `docs/DESIGN_INTRO_V8.md` | Ce document |

API publique : `intro_overlay_v8(setup, theme, enabled,
focus_selector)`, `login_page_v8(csrf, error, theme, intro_enabled,
username, …)`, `setup_page_v8(csrf, error, theme, intro_enabled, …)`,
`auth_page_v8(...)` (signature compatible `views.auth_page` + thème
optionnel), `crest_svg_v8()`, `CSS_INTRO_V8`, `INTRO_JS_V8`,
`THEME_VARS`, `THEMES`.

## La séquence d'allumage (3,6 s + fondu 0,6 s)

1. **Noir profond** (ou fond du thème), vignette, **poussière d'or**
   en canvas 2D (28–90 particules selon la surface, DPR 1, pause si
   l'onglet est masqué, arrêt net à la fin).
2. **Blason impérial original** en SVG inline : anneaux concentriques
   contrarotatifs, 12 rayons qui se déploient, double losange doré,
   couronne à trois pointes gemmées qui s'élève, étoile à quatre
   branches, arcs de laurier. **Halo d'or** conique en rotation lente
   + cœur lumineux qui « respire ». Parallaxe douce à la souris
   (pointeur fin uniquement, `transform` via rAF).
3. **Typographie majestueuse** : kicker « Ordinateur Impérial 7874 »
   très espacé, « IMPERIUM OS » en serif dégradé or, devise
   « Vie, peuple ensemble », filet doré à losange central.
4. **Lignes de statut** monospace qui défilent (IMPERIAL IDENTITY,
   NOVA CORE, Archives impériales), barre de progression en
   `scaleX`, puis la phrase finale en serif doré :
   **« Autorité impériale reconnue. »** (ou « En attente de
   fondation de l'Empire. » au premier lancement).
5. **Fondu** vers l'écran d'entrée, focus rendu au champ identifiant.

Contrôles : bouton **Passer ▸** (focus initial), clic sur le fond,
touche quelconque (sauf Tab et modificateurs ; Entrée/Espace sur un
bouton reste l'activation du bouton). Bouton **Son d'allumage**
optionnel : accord WebAudio synthétisé localement (110–440 Hz,
enveloppe douce), **désactivé par défaut, aucun autoplay** — le
contexte audio n'est créé que dans le gestionnaire de clic.

### Jamais bloquante

- **Sans JavaScript** : l'intro est `display:none` par défaut, seul
  le JS l'allume (classe `i8-on`) ; le formulaire est donc
  immédiatement utilisable, sans attendre un fondu CSS.
- **`prefers-reduced-motion`** : le JS supprime l'intro avant tout
  allumage (instantané) et le CSS la masque en ceinture-bretelles,
  coupe les animations et affiche les lignes de statut statiques.
- **Désactivable** : `enabled=False` n'émet rien ; à brancher sur la
  préférence existante (`users.intro_enabled`, cookie
  `imperium_intro=off`, route `/account/intro` — inchangés).
- Lecteurs d'écran : scène décorative `aria-hidden`, annonce
  `sr-only`, boutons réels et étiquetés, `forced-colors` pris en
  charge.

## Écrans d'entrée

**Connexion** : héros cérémoniel (blason halo, titre or, devise,
statistiques du règne 150ᵉ/6/12/7874) + carte verre à coins
ornementaux. Formulaire **strictement compatible** avec l'actuel,
lu dans `views.auth_page` / `web.py` : POST `/login`, champs
`csrf` (caché), `username` (`autocomplete=username`, autofocus),
`password` (`current-password`), bouton « Entrer dans l'Empire »,
bouton WebAuthn `webauthn-login-btn` + statut
`webauthn-login-status` (`role=status`) vers
`/webauthn/login/options` puis `/webauthn/login`, redirection
`/dashboard`. Ajouts : labels `for`/`id`, erreur `role=alert` avec
conseil correctif et `aria-invalid`, bascule Afficher/Masquer
(`aria-pressed`, libellé synchronisé), avertissement verrouillage
majuscules, focus visible 3 px, cibles ≥ 44 px, lien d'évitement.

**Fonder l'Empire** : colonne cérémonielle centrée, serment,
étapes 1-2-3, POST `/setup`, champs `csrf`, `username`,
`display_name`, `password`, `password2` (`new-password`), aide
« 12 caractères minimum ; phrase de passe de 18+ recommandée »
(politique lue dans `security.py` : `PASSWORD_MIN_LENGTH = 12`,
`PASSWORD_PASSPHRASE_LENGTH = 18`).

## Thèmes (variables CSS `--i8-*`)

`noir-or` (défaut), `pourpre`, `clair` (ivoire), `overdrive` —
mêmes noms que `identity.THEMES`. Le thème est porté par
`data-i8-theme` sur la racine `.i8` et validé contre la liste
blanche (repli `noir-or`, jamais interpolé brut). Les blocs CSS
sont **générés depuis `THEME_VARS`** : les tests mesurent
exactement ce qui est servi.

Contrastes **AAA calculés** (formule WCAG 2.x, pire couple parmi
texte/muet/accent/accent2/danger/ok sur bg/bg2/surface/surface2 et
texte-sur-accent sur les deux dégradés) :

| Thème | Pire couple | Ratio |
|---|---|---|
| noir-or | danger sur surface2 | 9,21:1 |
| pourpre | danger sur surface2 | 8,55:1 |
| clair (ivoire) | accent sur bg2 | 7,85:1 |
| overdrive | accent sur surface2 | 8,99:1 |

Tous ≥ 7:1 (exigé par test sur les 26 couples × 4 thèmes). Limites
honnêtes : les dégradés sont bornés par leurs extrémités, toutes
deux AAA ; le halo et la poussière sont décoratifs (`aria-hidden`).

## CSP et assets — mécanisme du projet, respecté

Lu dans `security.py` / `web.py` : pas de route `/assets`, tout est
inline ; `send_html` génère un nonce par réponse
(`new_csp_nonce`), l'injecte dans chaque `<script>`/`<style>`
(`apply_csp_nonce`) et sert une CSP **sans aucun
`'unsafe-inline'`** (`script-src 'nonce-…' 'strict-dynamic'`,
`script-src-attr 'none'`, `style-src-elem 'nonce-…'`,
`style-src-attr 'none'`, `default-src 'none'`, `form-action
'self'`, `connect-src 'self'`).

Ce module s'y conforme sans rien demander de plus : `<style>` et
`<script>` nus (nonce injecté automatiquement — vérifié par test),
**aucun attribut `style`**, aucun gestionnaire inline, aucune
ressource externe (polices système serif/sans/mono, favicon data
URI, SVG inline, canvas et WebAudio locaux). Aucun relâchement de
CSP requis. Les mutations CSSOM du JS (parallaxe) ne relèvent pas
de `style-src-attr`, comme noté dans `security.py`.

## Performance

Animations CSS **transform/opacity uniquement** (vérifié par test
sur chaque `@keyframes`), transitions idem. Page de connexion
complète ≈ 33 Ko non compressée (CSS ≈ 16 Ko, gzip par `send_html`
au-delà de 2 Ko). Aucune requête réseau ajoutée hors WebAuthn
existant.

## Intégration exacte pour le coordinateur

Dans `web.py`, remplacer les appels `views.auth_page(...)` des
routes `/setup` et `/login` (GET et réaffichages d'erreur POST) par
`views80_intro.auth_page_v8(...)` avec les mêmes arguments, plus
optionnellement `theme=<thème utilisateur ou "noir-or">` (avant
connexion, le thème du compte n'est pas connu : défaut noir-or, ou
cookie de thème si le coordinateur en ajoute un).
`intro_enabled=self.intro_enabled()` reste tel quel. Aucune autre
modification : CSRF, routes POST, WebAuthn et préférence d'intro
sont inchangés. Pour rejouer l'intro après connexion (fondu vers le
tableau de bord), insérer `intro_overlay_v8(theme=…, focus_selector=
"main h1")` en tête du corps du dashboard **avec** `CSS_INTRO_V8`
dans le `<style>` de la page (les pages d'entrée l'embarquent déjà).

Vérification : `python3 -m unittest tests.test_v8_intro` → 22/22.
Non vérifié dans cet environnement : le rendu visuel navigateur
(aucun binaire Chromium/Firefox disponible ici) — à contrôler à
l'intégration, notamment le dégradé de titre
(`background-clip:text`, repli `forced-colors` prévu) et la
parallaxe.
