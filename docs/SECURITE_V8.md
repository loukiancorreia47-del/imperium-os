# Sécurité V8 — graphique, CSP stricte, essentiel V7.5

Revue adversariale du domaine C (Gardien des Systèmes), recentrée
graphique sur ordre de Sa Majesté du 2026-12-13 (06 h 08) :
concentration totale sur le graphique jusqu'à 8 h, sécurité sans
rien casser. Périmètre livré, nouveaux fichiers uniquement :

- `src/imperium_os/hardening80.py` — helpers défensifs prêts à brancher ;
- `tests/test_hardening_v8.py` — 23 pentests (base temporaire hors
  `data/`, aucun réseau) ;
- ce document.

Aucun fichier existant n'a été modifié par le domaine. Les défauts
ci-dessous ont été **corrigés à l'intégration V8.0.0** (Gardien des
Systèmes) : tests `test_defaut_*` inversés, détail dans
`docs/ARCHITECTURE_V8.md` § Sécurité. Le texte ci-dessous décrit
l'état V7.5 audité et le correctif appliqué pour chacun.

## 1. Comment CSS/JS sont servis — le design passe sans unsafe-inline

Constat vérifié par les tests, pas seulement lu :

- **Aucun fichier statique CSS/JS.** Tout est inline dans le layout
  (`views.layout`) : un bloc `<style>` (CSS + CSS25/50/55/60), les
  scripts de palette/raccourcis/accessibilité/service-worker en fin
  de page, plus les scripts propres à chaque page (chat, globe,
  chronologie, 3D, présentation…). Favicon en data URI, manifest et
  `/sw.js` same-origin, icônes générées côté serveur.
- **Aucune ressource externe** : pas de CDN, pas de police web, pas
  d'`@import`/`@font-face`/`url(http…)` dans les vues (scan des 11
  fichiers `views*.py`, y compris `views75`/`views3d` absents du
  scan V7.5). Le seul `http://` du layout est le namespace SVG.
- **CSP déjà stricte en V7.5** (`security.content_security_policy`,
  émise par `web.Handler._security_headers` sur HTML, JSON,
  redirections, erreurs, téléchargements et flux) :

  ```
  default-src 'none'; script-src 'nonce-…' 'strict-dynamic';
  script-src-elem 'nonce-…'; script-src-attr 'none';
  style-src 'nonce-…'; style-src-elem 'nonce-…';
  style-src-attr 'none'; img-src 'self' data:; font-src 'self' data:;
  media-src 'self' data:; connect-src 'self'; manifest-src 'self';
  worker-src 'self'; object-src 'none'; frame-src 'none';
  base-uri 'none'; form-action 'self'; frame-ancestors 'none'
  ```

  Aucun `unsafe-inline`, aucun `unsafe-eval`. Le nonce (192 bits,
  `secrets`) est par réponse ; sans nonce (JSON, téléchargements)
  script/style tombent à `'none'`. HSTS + `upgrade-insecure-requests`
  uniquement sous TLS réel.
- **Aucun attribut `style=` ni handler `on*=`** dans les sources des
  vues ni dans les pages rendues testées (layout avec thème,
  hub V7.5, hub 3D, présentation plein écran). Les valeurs
  dynamiques sont quantifiées en classes utilitaires `u-*`
  (pourcentages bornés 0–100) ; le thème personnalisé passe par un
  élément `<style>` à déclarations validées.
- Les mutations CSSOM (`el.style.transform/width/display` dans le
  moteur 3D et la présentation) ne sont pas concernées par CSP :
  valeurs numériques calculées, jamais de donnée utilisateur.

**Conclusion graphique : le nouveau design n'a besoin d'aucun
`unsafe-inline`.** Toute réintroduction d'attribut `style=` ou de
handler inline serait bloquée par la CSP actuelle — c'est le garde-
fou voulu. Deux limites honnêtes :

- `require-trusted-types-for 'script'` n'est **pas** activable en
  l'état : deux `innerHTML` subsistent dans `views.py` (palette,
  salle de contrôle ; contenus construits via `textContent`/
  `outerHTML` de nœuds créés, donc sains, mais Trusted Types les
  bloquerait). À activer après remplacement par
  `textContent`/`replaceChildren`.
- `img-src/font-src/media-src 'self' data:` reste permissif pour
  `data:` (favicon). Resserrer `font-src`/`media-src` à `'self'`
  est possible sans casse connue (aucune police/média data: émis).

## 2. JSON des scènes 3D et puits DOM — sains

- `views3d.safe_json` échappe `<`, `>`, `&`, U+2028/U+2029 en
  `\uXXXX`, `allow_nan=False`, bloc `application/json` jamais
  exécuté, relu par `textContent` + `JSON.parse`. Testé avec un
  libellé `</script><script>alert(1)</script>` : aucune rupture,
  aller-retour JSON exact. `hardening80.safe_json_script` ajoute
  une borne de taille (256 Kio) et un refus propre.
- Moteur JS 3D : aucun `innerHTML`/`insertAdjacentHTML`/
  `document.write`/`eval` ; libellés, panneau et tooltip en
  `textContent` ; lien du panneau filtré par `safeHref` côté JS et
  `safe_internal_href` (hardening75) côté serveur pour la liste
  texte. Un `href="javascript:…"` dans les données n'atteint jamais
  un attribut.
- Globe historique (`views25`) : marqueurs JSON en attribut
  `data-markers` échappé `quote=True` ; noms de départements
  tronqués et échappés. Chronologie : `textContent` partout.
- Thème personnalisé : seules des variables CSS à valeurs
  `#rrggbb`/`rgba()`/`var(--…)` survivent ; `expression()`,
  `url(javascript:…)`, rupture `</style>` abandonnées. Blason SVG :
  couleur validée `#rrggbb` (repli or), initiales alphanumériques,
  emblème en liste blanche.

## 3. Défauts confirmés (à corriger par le coordinateur)

### D1 — Moyen — Nonce CSP injecté dans toute balise script/style

`security.apply_csp_nonce` (regex `<(script|style)\b([^>]*)>`)
injecte le nonce de la réponse dans **chaque** balise du corps,
y compris une balise issue d'un contenu utilisateur insuffisamment
échappé. La CSP ne rattrape donc aucun oubli d'`esc()` sur un sink
HTML brut : un seul oubli = XSS complet malgré une CSP par ailleurs
exemplaire. Preuve : `test_defaut_d1_nonce_injecte_dans_tout_script`.

Correctif prêt : `hardening80.apply_csp_nonce_strict` ne remplace
que le marqueur explicite `nonce="__IMPERIUM_CSP_NONCE__"` posé par
les vues serveur ; tout script injecté reste sans nonce et bloqué.
Branchement : émettre le marqueur dans les vues (ou l'ajouter par
un passage serveur sur les seuls gabarits connus), remplacer
l'appel dans `web.Handler.send_html`, inverser le test D1.

### D2 — Moyen — href non filtrés (javascript:/data:/antislash)

L'échappement HTML ne neutralise pas un schéma d'URL. Émettent un
`href` avec le seul `esc()` : `views75.notifications_page`
(notifications V7.5 **et** historiques), et la même famille
historique (notifications/alertes `views25`/`views.py`).
En amont, `empire75.dispatch_notification` stocke tel quel un lien
`/\evil.example/x` (le navigateur résout l'antislash en
protocole-relatif → site externe), et les `_safe_link` de
`views30`/`views65` l'acceptent aussi. Aujourd'hui les liens sont
produits par le serveur (constantes internes), donc l'exploitation
suppose une donnée altérée/importée — mais c'est exactement le cas
que `safe_internal_href` (hardening75) et le 3D traitent déjà.
Preuves : `test_defaut_d2_href_notifications_non_filtres`,
`test_dispatch_lien_antislash_stocke`.

Correctif prêt : `hardening80.safe_href80` (liste blanche unique,
refuse `//`, `/\`, `\\`, contrôles, schémas obfusqués ; option
`https://` sans identifiants). Brancher dans `views75` (rendu),
`empire75.dispatch_notification` (stockage) et les `_safe_link`
historiques.

### D3 — Moyen — Journal des changements forgeable par un AGENT

`empire75.record_change` n'exige que `changelog.view`, détenue par
tous les rôles : un AGENT peut inscrire une fausse « suppression »
sur n'importe quel type/identifiant d'objet, visible ensuite dans
la vue globale (`changelog.global.view`) de l'Empereur. L'acteur
reste lui-même (pas d'usurpation), mais l'intégrité du journal —
sa raison d'être — est atteinte. Aucune route web n'expose
`record_change` aujourd'hui ; le risque naît au branchement
annoncé « les autres modules pourront appeler `record_change` ».
Preuve : `test_defaut_d3_journal_forgeable_par_agent`.

Correctif : réserver l'écriture publique à une permission
d'écriture dédiée (ou ne garder que `_record_change` interne,
appelé par les mutations elles-mêmes après leur propre contrôle).

### D4 — Moyen (latent) — Délégation survivant à la rétrogradation

`empire75.active_delegations_for` vérifie que le délégant est
actif, pas qu'il détient encore la permission déléguée. Après
rétrogradation du délégant (ADMINISTRATEUR → AGENT), le
bénéficiaire garde `templates.manage` jusqu'à expiration (30 j
max). Latent : aucune route de changement de rôle n'existe
aujourd'hui (révocation = `is_active=0`, elle, est bien honorée).
Preuve : `test_defaut_d4_delegation_survit_retrogradation`.

Correctif : joindre le rôle actuel du délégant et exiger
`permission ∈ role_permissions(rôle_délégant)` à chaque usage.

### D5 — Bas — Notifications différées visibles avant livraison

`empire75.list_notifications` inclut les notifications `differee`
(heures calmes) avec titre et corps dans le centre, avant l'heure
de livraison : les heures calmes ne diffèrent que le compteur de
non-lues. Preuve : `test_defaut_d5_notif_differee_visible_avant_heure`.

Correctif : exclure `differee` de la liste (ou n'afficher que
« 1 notification différée » sans contenu) jusqu'à libération.

### Mineur — rgba hors plage dans le thème

`views.theme_style_element` accepte `rgba(999,999,999,1)`
(validation de forme, pas de valeur ; inoffensif, le navigateur
clamp/ignore). `hardening80.css_theme_declarations80` valide les
canaux ≤ 255 et l'alpha ∈ [0,1], avec liste blanche de variables
optionnelle.

## 4. Garde-fous V7.5 vérifiés sains (échantillon essentiel)

- Délégations : jamais les permissions sensibles
  (`NEVER_DELEGABLE` : coffre, OVERDRIVE, confidentiel, délégation
  elle-même…), aucune chaîne (permission du rôle du délégant
  exigée), jamais vers l'EMPEREUR, durée 1 h–30 j, doublon actif
  refusé. Testé.
- Modèles privés : un AGENT ne lit ni ne prévisualise le modèle
  privé d'un autre compte (IDOR fermé). Testé.
- Journal des changements : noms de champs seulement, champs
  sensibles expurgés à l'écriture (`_SENSITIVE_FIELDS`), vue non
  globale limitée à ses propres actions. (Reste D3 pour l'écriture.)
- Statistiques d'usage : agrégats sans `details` ni `ip`, portée
  globale réservée. Signatures : ordre imposé, empreinte SHA-256
  du document, rejeu bloqué par `rowcount`. Versions : restauration
  propriétaire uniquement, historique jamais effacé.
- Téléchargements : `attachment` + `nosniff` + CSP `'none'` ;
  un fichier HTML déposé ne s'exécute pas sur l'origine.

## 5. Helpers livrés (hardening80)

| Helper | Rôle | Branchement |
|---|---|---|
| `apply_csp_nonce_strict` | nonce sur marqueur serveur uniquement (D1) | `web.send_html` + vues |
| `csp_header80` | CSP stricte validée, sans unsafe-* | `security` (optionnel) |
| `audit_html_csp` / `html_is_csp_clean` | audit d'un HTML rendu (style/handler/href/externe) | CI / audit sécurité |
| `safe_href80` | href liste blanche anti-antislash/schéma (D2) | views75, empire75, views30/65 |
| `safe_json_script` | JSON de scène borné (256 Kio) | views3d |
| `css_theme_declarations80` / `css_color80` | thème CSS validé en valeur | views.theme_style_element |
| `strict_int80` | entier sans bool/flottant/chaîne sale | durées, identifiants V7.5 |
| `redact_secrets80` | expurgation secrets journaux/exports | audit, journal, exports |

## 6. Modèle de menace et limites honnêtes

- **Acteurs** : EMPEREUR (confiance totale), ADMINISTRATEUR, AGENT
  (compte interne potentiellement hostile ou compromis), visiteur
  réseau local (DNS-rebinding, CSRF), contenu importé/altéré
  (Pont, archives, base restaurée).
- **Surface graphique** : tout contenu stocké rendu en HTML/JS/CSS/
  SVG/JSON. Défenses : échappement systématique, CSP à nonce sans
  unsafe-inline, classes quantifiées, JSON échappé, puits DOM en
  `textContent`, aucune ressource externe. Faiblesses restantes :
  D1 (nonce aveugle), D2 (href), Trusted Types non activable.
- **Hors périmètre de cette passe** (recentrage graphique) : revue
  exhaustive auth/sessions/WebAuthn/coffre/Pont/API/archive froide
  — couverts par les pentests V6.5/V7.5 existants, non rejoués ici
  au-delà de l'échantillon §4. Aucun test navigateur réel : les
  verdicts CSP/DOM reposent sur l'analyse HTML et les en-têtes,
  pas sur un moteur de rendu. Le fuzzing est borné et déterministe
  (corpus combinatoire href/CSS), pas un fuzzer de couverture.
- Helpers branchés à l'intégration V8.0.0 ; les défauts D1–D5
  décrivent le code V7.5 audité, corrigés depuis (tests inversés).
