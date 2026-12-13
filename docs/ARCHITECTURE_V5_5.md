# IMPERIUM OS V5.5 « Sans relâche » — architecture

Version 5.5.0, schéma base v7, Python bibliothèque standard uniquement,
SQLite locale, aucune ressource externe. Migration V5 (schéma v6) → V5.5
(schéma v7) automatique, idempotente, sans perte : les tables `v55_*`
sont additives, aucune table existante n'est altérée.

Contexte : la V5.0.0 livrée vers 04 h 04 le 2026-12-13 a été jugée
insuffisante par Sa Majesté (« C'est pas assez et tu ne suis pas mon
ordre là ») au regard de l'ordre de nuit (boucles jusqu'au matin,
100 % puis 200 %). La V5.5 reprend immédiatement en boucles
audit → correction → nouvelles fonctionnalités → vérification.

## Boucle 1 — quatre domaines en parallèle

### Nouvelles fonctionnalités (`empire55.py`, `views55.py`, `web55.py`)

Routes sous `/v55`, permissions serveur à chaque route, CSRF vérifié
en amont par `web.py`, Post/Redirect/Get sur les POST réussis.

- **Messagerie interne** entre comptes actifs : boîtes paginées,
  lu/non lu, réponse, suppression par côté, tiers exclu, audit sans
  contenu.
- **Fichiers gérés** : contenu borné en base (5 Mio/fichier, quota
  25 Mio et 200 fichiers/compte), types fermés vérifiés par extension
  et signature, SHA-256, anti-doublon, privé/partagé, téléchargement
  en pièce jointe.
- **Documents riches** : Markdown sûr sans HTML brut (liens
  http/https uniquement), versions à chaque modification,
  restauration non destructive.
- **Tableau de bord personnalisable** : 10 widgets, ordre et
  visibilité par compte, glisser-déposer HTML5 **et** boutons
  monter/descendre accessibles au clavier, persistance immédiate.
- **Thèmes personnalisés** : couleurs validées, contraste WCAG ≥ 4,5
  imposé, appliqués au layout global via variables CSS validées.
- **Automatisations visuelles** : conditions structurées sur mesures
  réelles, actions fermées, évaluation sans `eval`, anti-doublon
  journalier.
- **Rapports PDF** générés en stdlib pure (PDF 1.4 multi-pages,
  xref vérifié) et **graphiques SVG interactifs** sur données
  réelles.
- **Import/export universel** JSON/CSV validé et borné,
  anti-injection de formule tableur.
- **Journal d'activité filtrable** paginé, **centre d'aide
  cherchable** (sujets réels, favoris), **file des Gardiens**
  planifiable.

### Cœur de données (`db.py`, `empire30.py`, `modules.py`)

- **Recherche mémoire unifiée indexée** : table `memory_index`
  pré-normalisée sans accents + FTS5 (bm25 pondéré, phrase boostée),
  repli LIKE borné, visibilité filtrée en SQL, resynchronisation
  incrémentale par hachage. Mesuré sur 2 000 entrées : 217 ms →
  3,8 ms (×57) sur terme rare, 298 ms → 17 ms (×17) sur terme
  fréquent.
- **Transactions multi-étapes** : `Database.transaction()` BEGIN
  IMMEDIATE, rollback complet, imbrication par savepoints, appliquée
  au Pont (import tout-ou-rien), Conseil, actions préparées,
  corbeille, économie, écritures modules. Rollbacks prouvés par
  tests.
- **Pagination côté données** bornée et validée, 29 index
  idempotents, N+1 corrigés (économie 84 → 3,8 ms, stats 8 requêtes
  → 1).
- **Intégrité au démarrage** : `verify_integrity` structurée,
  réparations sûres guidées, aucune donnée métier supprimée.

### Qualité et interface (`views.py`, `views25/30/50.py`)

- **Palette Ctrl+K en vrai dialogue modal** accessible : piège de
  focus, Échap rend le focus, `aria-activedescendant`, annonce
  lecteur d'écran. Dialogue raccourcis clavier (`?`), raccourcis
  globaux inactifs pendant la saisie.
- **Labels associés côté serveur** sur toutes les pages (ids uniques
  même en formulaires répétés), pagination UI réutilisable branchée
  sur audit/décisions/archives/personnel/notifications (`?page=`).
- Contrastes AA calculés et corrigés sur les 4 thèmes (pire ratio
  4,73), états vides illustrés SVG, erreurs avec action corrective,
  impression propre, `prefers-reduced-motion` respecté.
- Bug préexistant corrigé : `CHAT_JS` syntaxiquement invalide, le
  chat JS ne pouvait pas démarrer ; tout le JS des vues vérifié par
  `node --check`.

### Durcissement (`hardening55.py`, `security.py`, `assistant.py`,
`__main__.py`)

- **Signature de mise à jour** HMAC-SHA256 + manifeste JSON,
  politiques `strict`/`permissive`, inspection ZIP bornée
  (traversée, symlinks, bombes, doublons), clé locale 0600.
- **HTTPS local guidé** : certificat auto-signé ECDSA P-256 généré
  en stdlib pure (validé par openssl), `--make-cert` / `--check-tls`,
  diagnostic TLS avec poignée de main réelle. Avertissement
  navigateur honnête tant que le certificat n'est pas importé.
- Fuzzing déterministe ≈ 4 700 cas, 0 crash non géré ; défauts réels
  corrigés (réponses Ollama malformées, coffre itérations bornées,
  TOTP malformé, `tokens_match` non-ASCII, connexion réinitialisée
  normalisée, CLI refus propre avant écoute).
- Récupération après crash : écritures atomiques, orphelins bornés,
  JSON avec repli `.bak`, diagnostic SQLite lecture seule.

## Boucle 2 — branchements profonds

- **Signature branchée dans `update_apply`** : manifeste fourni =
  signature et empreinte toujours vérifiées, invalide = refus
  toujours ; non signé accepté en permissif avec avertissement
  journalisé (ZIP GitHub), refusé en strict. UI : état de clé
  (key_id seulement, jamais la clé), génération, politique,
  manifeste optionnel. Audit sans secret.
- **Assistant d'installation guidé** `/install-guide` : 7 étapes
  Windows (ZIP, `data/`, installeur, Ollama `qwen2.5:7b`, HTTPS
  guidé, Pont, vérifications), permission `system30.manage`.
- **File des Gardiens, runner Ollama réel** : disponible seulement si
  modèle configuré, joignable et présent sous son nom exact ; sinon
  attente honnête « Prête ». Jamais le repli système présenté comme
  un rapport de Gardien ; résultat étiqueté modèle local, à valider.
- **Thème personnalisé global** injecté dans le layout.
- **PWA** : cache `imperium-os-v5.5`, icônes complètes, page
  hors-ligne avec réessai ; aucune donnée authentifiée en cache.

## Limites honnêtes

- Signature HMAC symétrique : protège contre substitution par un
  tiers, pas contre le détenteur de la clé ; le ZIP GitHub n'est pas
  signé (permissif par défaut, strict disponible).
- Certificat auto-signé : avertissement navigateur jusqu'à import
  dans le magasin de confiance.
- FTS5 dépend du SQLite local (repli borné affiché) ; PDF
  Helvetica/latin-1 ; Markdown = sous-ensemble sûr ; fichiers en
  base SQLite bornés par quota.
- Non testé sur le PC Windows de Sa Majesté ni avec son Ollama réel :
  installation V5.5, chat en flux, runner Gardiens, premier export
  du Pont restent à confirmer par lui.
- La maturation par l'usage réel ne se simule pas : ni 100 % ni
  200 % prétendus sans preuve. Estimation et reste à faire dans le
  rapport de nuit.
