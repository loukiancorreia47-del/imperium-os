# IMPERIUM OS V7.5 — profondeur produit

Nuit du 2026-12-13, palier V7.5 sur la V7.0. Python bibliothèque
standard uniquement, SQLite locale, aucune ressource externe.
Version produit **7.5.0**, schéma **v11 additif** (tables `v75_*`,
migration automatique sans perte depuis la V7.0 / schéma v10).

Le palier a été construit en quatre domaines (A–D), livrés en
nouveaux fichiers, puis branchés par l'intégration décrite en fin
de document. Statuts honnêtes : ce qui est branché dans le site
est dit « branché » ; ce qui est livré comme module testé en
attente de branchement applicatif est dit « module livré », jamais
présenté comme exposé dans l'interface.

## Domaine A — CSP sans style inline, mural, thème AAA

- **Vues sans attribut `style=`** : les ~300 attributs de style
  des vues (largeurs de barres, hauteurs, indentations, délais)
  sont remplacés par des classes CSS utilitaires quantifiées et
  bornées (`u-w-N`, `u-h-N`, `u-indent-N`, délais d'animation),
  valeurs dynamiques arrondies et plafonnées côté serveur.
  Garde-fou : `tests/test_v75_csp_mural.py` scanne les sources des
  vues et analyse le HTML rendu des pages principales (le contenu
  utilisateur échappé ne fausse pas le verdict).
- **CSP resserrée** (intégration, `security.py`) :
  `style-src-attr 'none'` — le dernier `'unsafe-inline'`
  disparaît de la politique (scripts et `<style>` étaient déjà à
  nonce par réponse en V7, gestionnaires inline déjà interdits).
  L'audit de sécurité intégré (`security_audit.py`) exige
  désormais cette forme et ne mentionne plus de reste assumé.
  Limite : toute réintroduction d'un `style=` dans une vue serait
  bloquée en silence par le navigateur ; les mutations CSSOM du
  JS de page (`el.style.width = …`) ne sont pas concernées par CSP.
- **Écran mural configurable** (`views50.py`, branché par
  `web50.py` : `config=views50.parse_wall_params(query)`) :
  rotation, intervalle (5–120 s), panneaux affichés, alertes
  visuelle/sonore **opt-in désactivées par défaut**, refresh
  (0 ou 60–3600 s), paramètres d'URL validés et bornés, pause au
  survol et au clavier, `prefers-reduced-motion` respecté.
- **Thème personnalisé AAA strict** (`views55.py`) : option
  `strict_aaa` exigeant un contraste texte/fond (et texte/surface)
  ≥ 7:1 (WCAG AAA), refus avec ratio mesuré dans le message ; le
  minimum AA historique (4,5:1) reste le défaut. Limite : le
  branchement du contrôle strict avant enregistrement du thème
  relève de `empire55.py`/`web55.py` (intégrateur parallèle) ;
  la validation et le formulaire sont livrés et testés.

## Domaine B — profondeur produit `/v75` (`empire75.py`, `views75.py`, `web75.py`)

Branché dans le site (voir Intégration). Routes sous `/v75/*`,
permissions revérifiées côté serveur à chaque route (rôle +
délégation effective), Post/Redirect/Get, CSRF vérifié par
`web.py` avant dispatch comme les générations précédentes.

- **Centre de notifications unifié** `/v75/notifications` :
  anciennes notifications + `v75_notifications`, préférences
  fines par catégorie et par canal (interne immédiat, résumé
  quotidien), heures calmes avec décalage UTC réglable (report
  puis libération), résumé quotidien idempotent (un par jour et
  par compte). Les notifications de sécurité internes ne peuvent
  pas être désactivées. Maintenance horaire branchée sur
  l'ordonnanceur V7 (job `notifications-v75`, voir Intégration).
- **Versions de documents** `/v75/versions` : comparaison ligne à
  ligne bornée (ajouts/suppressions/contexte) des documents
  riches V5.5, restauration par le propriétaire créant une
  nouvelle version sans effacer l'historique.
- **Modèles** `/v75/modeles` : documents et décrets à variables
  `{{nom}}` validées, aperçu sans écriture (valeurs jamais dans
  l'URL), génération en document riche ou, pour un décret avec
  `official.manage`, en document officiel numéroté `DEC-AAAA-NNN`.
- **Signatures multiples** `/v75/signatures` : circuit ordonné
  sur un document officiel, empreinte SHA-256 du document à
  l'ouverture (toute modification ultérieure bloque la
  signature), refus motivé, annulation, notification au tour de
  chaque signataire.
- **Délégations temporaires** `/v75/delegations` : délégation
  d'une permission détenue par le rôle du délégant, 1 h à 30 j,
  révocable, auditée ; jamais vers l'EMPEREUR, jamais au-delà de
  ses droits, jamais les permissions sensibles
  (`NEVER_DELEGABLE` : identité, coffre, OVERDRIVE, secrets,
  actes officiels, délégation elle-même — aucune chaîne).
  Limite honnête : la délégation effective est honorée dans le
  domaine `/v75/*` (`web75.can75` / `empire75.can_effective`) ;
  elle n'élargit pas encore les contrôles de permission du reste
  du site, qui restent fondés sur le rôle.
- **Journal des changements** `/v75/journal` : historique par
  objet (qui, quoi, quand, noms des champs modifiés, jamais leurs
  valeurs). Limite : seules les mutations V7.5 l'alimentent pour
  l'instant ; les autres modules peuvent appeler
  `empire75.record_change` (branchement ultérieur).
- **Statistiques d'usage** `/v75/statistiques` : agrégats réels
  depuis `audit_log` (événements, jours, acteurs), sans jamais
  lire `details` ni `ip` ; portée globale réservée à la gestion,
  sinon ses propres actions seulement.
- **Permissions** (`empire75.PERMISSIONS_V75`, fusionnées dans
  `identity.PERMISSIONS` par l'intégration) : usage pour les
  trois rôles (`v75.view`, `notifications.center.use`,
  `docversions.view/restore`, `templates.use`,
  `signatures.view/sign`, `delegations.view`, `changelog.view`,
  `usage.view`) ; gestion pour EMPEREUR + ADMINISTRATEUR
  (`templates.manage`, `signatures.create/manage`,
  `changelog.global.view`, `usage.global.view`,
  `delegations.create`) ; `delegations.manage` pour l'EMPEREUR
  seul.
- **Audit** : événements `v75.*`, détails limités à des
  identifiants, compteurs et noms de permission — jamais titre,
  corps, motif de refus, raison de délégation ni valeur de
  variable.

## Domaine C — durcissement V7.5 (`hardening75.py`, pentest)

- Pentest des nouveautés V7 (`tests/test_pentest_v75.py`) :
  injection, IDOR/permissions, CSRF en HTTP réel, XSS stocké,
  traversée de chemin, SSRF (absence), DoS borné, contournement
  de quotas. Défauts prouvés sur les fichiers alors hors
  périmètre (règles avancées : actions dupliquées et marqueur
  anti-doublon contournable ; archivage froid : décompression non
  bornée, entrées dupliquées, payloads malformés ; recherche
  fédérée : corps entiers normalisés en Python ; état de
  l'ordonnanceur : `owner_token` exposé).
- `hardening75.py` : remplacements directs, testés, des morceaux
  vulnérables (validation stricte des règles, marqueur
  anti-doublon non volatile, lecture d'archive froide bornée et
  écriture de restauration en 0600 avec nettoyage, bornes de
  recherche, statut d'ordonnanceur public sans jeton, href
  interne sûr, cellule CSV sûre, limiteur de débit borné).
  Limite honnête : le branchement de ces correctifs dans
  `empire70.py`/`web70.py`/`scheduler.py` relève de
  l'intégrateur parallèle ; les tests « preuve de défaut »
  devront être inversés quand le branchement sera vérifié.
- **3D V7.5** (`tests/test_3d_v75.py`) : génération robuste aux
  valeurs sales (aucun JSON non fini), allocations par frame
  supprimées du chemin chaud, culling des étiquettes, qualité
  adaptative selon FPS mesuré, pause onglet caché, sélection
  clavier, infobulles `textContent`. Limite : JS vérifié par
  syntaxe et assertions, pas exécuté en navigateur réel.

## Domaine D — fichiers chiffrés et recherche étendue (modules livrés)

- **`files_crypto75.py`** : chiffrement des fichiers gérés,
  bibliothèque standard uniquement. PBKDF2-HMAC-SHA256 (600 000
  itérations par défaut, bornées à la lecture), séparation de
  clés par étiquettes de domaine, flux HMAC-SHA256 en compteur
  XORé, Encrypt-then-MAC vérifié en temps constant avant
  libération du moindre octet de clair, contexte authentifié
  optionnel liant le chiffré à son emplacement, format versionné,
  erreurs de déchiffrement génériques sans oracle. Limites
  assumées, à afficher telles quelles : construction maison
  prudente, **pas un algorithme standardisé** (ni AES-GCM ni
  ChaCha20-Poly1305, absents de la bibliothèque standard), pas
  d'audit externe ; secret perdu = données perdues ; aucune
  protection si le serveur déverrouillé est compromis ; taille du
  clair et métadonnées visibles tant qu'elles ne sont pas
  chiffrées ; pas de zéroïsage mémoire garanti en Python.
- **`search75.py`** : recherche fédérée étendue au-delà du
  plafond V7 de 500 lignes/source. Visibilité et confidentialité
  filtrées en SQL avant classement (aucune fuite, compteurs
  compris), accents facultatifs en SQL, pagination par curseur
  keyset sans perte ni doublon, facettes exactes par agrégat SQL,
  bornes anti-DoS et délai dur par progress handler SQLite.
  Limites : sans index normalisé ni FTS, chaque recherche scanne
  les sources autorisées ; un terme au-delà de 4 000 caractères
  dans un corps n'est pas trouvé ; les curseurs ne figent pas les
  données entre pages.
- Statut : modules livrés et testés
  (`tests/test_files_crypto_v75.py`, `tests/test_search_v75.py`) ;
  leur branchement applicatif (fichiers gérés `empire55.py`,
  recherche `empire70.py`/`web70.py`) relève de l'intégrateur
  parallèle et n'est pas revendiqué ici comme exposé dans
  l'interface.

## Intégration (cette passe)

- **Routage** (`web.py`) : import `web75`, `web75.register(self)`
  après `web70.register(self)` dans `Application.__init__`,
  dispatch GET après `web70`, dispatch POST après `web70` dans
  les deux branches (multipart et urlencoded).
- **Schéma v11** (`db.py`) : `SCHEMA_VERSION = 11`, migration
  additive `empire75.ensure_schema(conn)` dans
  `Database.initialize` si `user_version < 11` ; tables
  `v75_notifications`, `v75_notif_prefs`, `v75_notif_settings`,
  `v75_digests`, `v75_templates`, `v75_signature_circuits`,
  `v75_signature_steps`, `v75_delegations`, `v75_change_log`.
  La validation de restauration préparée accepte le schéma
  courant (`version <= SCHEMA_VERSION`) et refuse toujours un
  schéma futur.
- **Permissions** (`identity.py`) : fusion de
  `empire75.PERMISSIONS_V75` dans `identity.PERMISSIONS`
  (répartition domaine B ci-dessus).
- **Navigation** (`views.layout`) : section « V7.5 Profondeur
  produit » après les liens Centre V7, entrées de
  `web75.NAV_ITEMS` (mêmes chemins, icônes, libellés,
  permissions ; répliquées en appels `link()` car `views` ne
  peut pas importer `web75` sans cycle
  `views → web75 → views75 → views`).
- **Aide** (`guide.py`) : `web75.HELP_TOPICS` ajouté à
  `guide.TOPICS` (4 sujets `/v75/*`, cherchables sur `/aide`).
- **CSP** (`security.py`, `security_audit.py`,
  `tests/test_security_v7.py`) : `style-src-attr 'none'`,
  commentaires et constat d'audit alignés, plus aucun
  `'unsafe-inline'` dans la politique émise.
- **Mural** (`web50.py`) :
  `wall_page(..., config=views50.parse_wall_params(query))`.
- **Ordonnanceur** (`web.py`) : le mécanisme de jobs existant est
  propre (`Scheduler.register_job`, idempotence par créneau en
  base, démarrage/arrêt par le serveur) ; job horaire
  `notifications-v75` enregistré après `build_scheduler`, créneau
  horaire UTC, appelant `app.v75.notification_maintenance()`
  (libération des différées + résumés quotidiens dus, idempotent).
  Enregistré dans `web.py` plutôt que dans
  `empire70.build_scheduler` pour ne pas coupler le domaine V7 au
  domaine V7.5.
- **Version** : `7.5.0` (`__init__.py`, docstring V7.5),
  assertions de version/schéma des tests existants alignées sur
  `7.5.0` / schéma `11`.

## Limites honnêtes du palier

- Délégation effective honorée dans `/v75/*` seulement ; le reste
  du site reste fondé sur les permissions de rôle.
- Journal des changements alimenté par les mutations V7.5
  seulement.
- Chiffrement de fichiers et recherche étendue : modules livrés
  et testés, branchement applicatif par l'intégrateur parallèle
  (fichiers `empire55.py`/`web55.py`/`empire70.py`/`web70.py`/
  `scheduler.py`), non revendiqué comme exposé ici.
- Correctifs `hardening75` : branchement par l'intégrateur
  parallèle ; tant qu'il n'est pas vérifié, les défauts prouvés
  du pentest V7.5 restent la référence.
- Thème AAA strict : validation et formulaire livrés ;
  branchement avant enregistrement par l'intégrateur parallèle.
- Aucune ressource externe, aucun fait inventé : statistiques et
  journal ne lisent que les données réelles de la base locale.
