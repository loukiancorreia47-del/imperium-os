# IMPERIUM OS V8 — Domaine A : restes V7.5 / cœur de données

Module autonome `src/imperium_os/empire80_core.py` (+ fragments
`views80_core.py`), bibliothèque standard uniquement, aucun fichier
existant modifié. Le coordinateur branche routes, menus et fusion de
permissions. Priorité du 2026-12-13 (06 h 08) : graphique d'abord —
le §7 fournit les données propres pour les visualisations.

## 1. Archive froide chiffrée — EMPEREUR seul

- `export_encrypted_cold_archive(conn, user, password, ip="", now=None)`
  → `{filename, content, sha256, size, tables, rows, encrypted}`.
  ZIP V7 (manifeste `imperium-os-archive-froide-v1` + `tables/*.json`,
  mêmes tables que `empire70.COLD_TABLES` + `v80_delegations`,
  `v80_wall_configs`, `v80_change_log` ; jamais users/sessions/coffre/
  secrets/webhooks, index de recherche exclu car reconstructible)
  chiffré en entier par `files_crypto75.encrypt_bytes`
  (PBKDF2-HMAC-SHA256 600 000 itérations par défaut, flux HMAC-SHA256,
  Encrypt-then-MAC, contexte authentifié `imperium80-cold-archive-v1`).
- Aucune fuite de métadonnées : nom générique daté `.imp80`, manifeste,
  noms de tables et auteur uniquement dans le chiffré.
  `inspect_encrypted_cold_archive(data)` ne rend que format/taille/
  empreinte du chiffré.
- `verify_encrypted_cold_archive(...)` : rôle EMPEREUR revérifié,
  déchiffrement (erreur générique unique : mauvais mot de passe et
  altération indiscernables), puis `hardening75.read_cold_archive_safe`
  (bornes anti-bombe ZIP, empreintes du manifeste).
- `restore_encrypted_cold_archive(..., target_dir)` : base séparée via
  `hardening75.write_restored_db_safe`, jamais la base vivante.
- Mot de passe ≥ 12 caractères, jamais stocké ni journalisé ; audit
  `v80.archive_froide_chiffree.*` en compteurs seulement.
- Limite honnête : construction maison héritée de `files_crypto75`
  (non standardisée, pas d'audit externe) ; mot de passe perdu =
  archive perdue ; la taille du chiffré révèle un ordre de grandeur.

## 2. Métadonnées de fichiers chiffrées

- `seal_file_metadata(secret, {name, content_type, size, sha256,
  visibility, created_at}, owner_id, file_id)` → texte `imp80meta1.…`
  stockable à la place des colonnes en clair de `v55_files`.
  Enveloppe authentifiée liée par contexte à `owner_id:file_id`
  (déplacement = MAC invalide), rembourrée par paliers de 256 octets
  (la longueur stockée ne révèle ni le nom ni sa longueur exacte).
- `open_file_metadata(secret, token, owner_id, file_id)` : lecture
  après déverrouillage uniquement, erreur générique unique.
  `public_file_metadata(token)` : `{encrypted, envelope_chars}` seulement.
- Secret : mot de passe du coffre/fichier ou clé brute ≥ 16 octets.
  Branchement : à l'upload, sceller ; en liste, n'afficher le nom
  qu'après déverrouillage, sinon « Fichier chiffré ».

## 3. Index normalisé de recherche profonde

- Tables `v80_search_docs` / `v80_search_terms` (index inversé
  persistant). `index_document`, `remove_document`, `rebuild_index`
  (itérable de dicts fourni par le coordinateur depuis les sources
  réelles), `index_stats`.
- Normalisation `db.normalize_text` (accents/casse/ligatures), mots
  vides français retirés, codes type DM12/DA700 conservés.
- `search_deep(conn, user, query, limit, offset, source_types,
  fallback)` : sémantique ET, préfixes, titre ×6, fréquence plafonnée,
  bonus phrase exacte, visibilité filtrée en SQL avant classement
  (`prive` = propriétaire, `partage`/`public` = tous les actifs,
  EMPEREUR/ADMINISTRATEUR = tout), bornes jetons/candidats/page.
- Repli honnête : index absent → `source="index_absent"` (vide) ou
  résultat du `fallback` étiqueté `source="repli"`, jamais de faux
  résultat. L'index contient titres et texte normalisé : à protéger
  comme la base ; reconstructible, exclu de l'archive froide.

## 4. Journal des changements instrumenté

- `record_change80(conn, actor, action, object_type, object_id,
  before, after, ip, now)` : avant/après **expurgés**
  (`redact_snapshot` : clés sensibles, formats `pbkdf2_sha256$…`,
  `Bearer …`, bornes ; empreintes SHA-256 tronquées), champs modifiés
  calculés (`diff_fields`), chaîne de hachage SHA-256
  (`verify_change_chain` détecte altération/suppression intermédiaire,
  pas une réécriture totale), miroir `audit_log` en identifiants.
- `ChangeRecorder(conn, actor)` : `.record(...)` en une ligne pour les
  anciens services, `.instrument(action, type, id_of)` décorateur
  (fonction → `(résultat, avant, après)`, journal après succès).
- `list_changes80` : vue globale EMPEREUR/ADMINISTRATEUR, sinon ses
  propres actions. À appeler dans la transaction de l'action.

## 5. Délégation effective multi-permissions

- `create_delegation80(conn, user, grantee_id, permissions, hours,
  reason, ip, now, starts_in_hours)` : sous-ensemble strict des
  permissions de **rôle** du délégant (aucune chaîne, aucune
  escalade), jamais `NEVER_DELEGABLE80` (= V7.5 + V8 : archive
  chiffrée, délégation elle-même, gestion murale d'autrui…), jamais
  vers l'EMPEREUR ni soi-même, rôle EMPEREUR non délégable, durée
  1 h – 30 j, début différé ≤ 30 j, pas de doublon actif, audit +
  journal. Droit requis : `delegations80.create` (EMPEREUR + ADMIN).
- `can80` / `effective_permissions80` / `active_delegations80` :
  revérification à l'usage (délégant encore actif, permission encore
  détenue par son rôle **actuel**, bénéficiaire actif non EMPEREUR).
- `revoke_delegation80` (délégant ou EMPEREUR),
  `list_delegations80`, `delegable_permissions80` (formulaire).
- Intégration : `can_effective` V7.5 doit unionner V7.5 + V8
  (`can80`) dans le dispatch pour honorer la délégation site-wide.

## 6. Configuration murale persistée

- `v80_wall_configs(user_id, config_json, updated_at)`.
  `get_wall_config` / `set_wall_config` (validation stricte POST) /
  `reset_wall_config` ; lecture d'autrui EMPEREUR seul.
- Champs compatibles V7.5 (`rotation`, `interval` 5–120, `panels`
  ⊆ horloge/indicateurs/objectifs, `alerte_visuelle/sonore`,
  `refresh` 0 ou 60–3600) + V8 (`density`, `show_clock_seconds`).
- `wall_config_query(config)` → paramètres `/wall?...` ;
  `merge_wall_config(stored, url_params)` : URL explicite
  (`configured=1`) prioritaire, sinon config persistée.
  Branchement `web50` : `config=merge_wall_config(get_wall_config(...),
  query)` puis `views50.wall_page(..., config=...)`.

## 7. Données pour graphiques (design)

- `daily_series(counts, days, end)` : série journalière complète
  (zéros remplis), `labels` JJ/MM + `dates` ISO, `total`, `max`.
- `chart_payload(labels, datasets)` : structure homogène
  JSON-sérialisable `{labels, datasets:[{label,data,total,max}], max,
  total}`, séries alignées/bornées.
- `dashboard_chart_data(conn, user, days=30)` : activité par jour
  (changements/audit/délégations créées — vue globale privilégiée,
  sinon ses propres compteurs), délégations par état, index de
  recherche par source, configs murales persistées, état de la chaîne
  du journal. Compteurs uniquement, aucun contenu.
- `views80_core.bar_chart_svg(payload, title)` : histogramme SVG
  serveur CSP-safe (aucun `style=`, `currentColor`, `role="img"`,
  `<title>/<desc>`, infobulles par barre) + `chart_table` équivalent
  accessible. `charts_page` assemble les trois graphiques.

## Schéma et permissions (coordinateur)

- `ensure_schema(conn)` additif/idempotent (alias `migrate_v12_core`),
  ne touche pas `PRAGMA user_version` : passage v12 au coordinateur.
- `PERMISSIONS_V80` à fusionner dans `identity.PERMISSIONS` :
  usage (`v80.view`, `wall.config.use`, `search.deep.view`,
  `changelog80.view`, `files.metadata.use`) pour les trois rôles ;
  `delegations80.create`, `changelog80.global.view`,
  `search.deep.manage` EMPEREUR+ADMIN ; `coldarchive.encrypted.manage`,
  `delegations80.manage`, `wall.config.manage` EMPEREUR seul
  (l'archive revérifie le rôle, pas seulement la permission).

## Routes suggérées

| Route | Méthode | Fonction |
|---|---|---|
| `/v80/archives-froides` | GET | `views80_core.cold_archive_page` |
| `/v80/archives-froides/export` | POST | `export_encrypted_cold_archive` (téléchargement `.imp80`) |
| `/v80/archives-froides/import` | POST | `verify_…` / `restore_…` |
| `/v80/delegations` | GET/POST | `delegations80_page` / `create_delegation80` |
| `/v80/delegations/<id>/revoquer` | POST | `revoke_delegation80` |
| `/v80/journal` | GET | `list_changes80` + `changelog80_page` |
| `/v80/mural` | GET/POST | `wall_config_page` / `set_wall_config` |
| `/v80/mural/reinitialiser` | POST | `reset_wall_config` |
| `/v80/graphiques` | GET | `dashboard_chart_data` + `charts_page` |
| `/wall` | GET | `merge_wall_config` avant `views50.wall_page` |

Toutes POST : CSRF + PRG comme V7.5, revérification serveur des rôles
(ne jamais faire confiance au formulaire), mot de passe d'archive
jamais journalisé ni réaffiché.

## Tests

`tests/test_v8_core.py` — bases temporaires hors `data/`, PBKDF2 au
minimum autorisé. Couvre : non-fuite et refus générique de l'archive,
EMPEREUR seul, restauration séparée, enveloppe métadonnées
(rembourrage/contexte), index (accents/préfixe/classement/visibilité/
repli), journal (expurgation/chaîne/altération), délégation
(escalade/chaîne/expiration/révocation/délégant désactivé), mural
(persistance/strict/souple/fusion), graphiques (séries/payload/SVG
CSP-safe/échappement).
