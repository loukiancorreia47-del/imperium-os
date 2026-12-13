# IMPERIUM OS V6.5 — Architecture

Nuit du 2026-12-13, mission « sans arrêt avant 8 h, boucles en
boucle », axes ajoutés par Sa Majesté : **de la 3D, et beaucoup de
sécurité**. Python bibliothèque standard uniquement, SQLite locale,
aucune ressource externe. Migration V6.0 → V6.5 automatique sans
perte (schéma v9 additif : `v65_recurrence_rules`,
`v65_recurrence_runs`, `v65_reminder_keys`, `v65_embeddings`,
`security_events` ; reconstruction CHECK `v60_favorites`/
`v60_comments` sans perte).

## Boucle 1 — Intelligence et expérience (`/v65`)

- Suggestions de 7874 déterministes et scorées, sourcées
  (table + identifiant + dates réelles), filtrées par permissions.
- Résumés extractifs étiquetés « sans IA », phrases mot pour mot.
- Recherche sémantique par embeddings Ollama **loopback uniquement**,
  bornée, cache par empreinte, confidentiel exclu avant envoi ;
  repli lexical étiqueté si Ollama/modèle absent
  (`ollama pull nomic-embed-text` requis, non testé contre un vrai
  Ollama).
- Planification récurrente idempotente (tâches/maintenance/rapports,
  génération manuelle, aucun ordonnanceur de fond), rappels
  intelligents anti-doublon transactionnels, tableaux de bord par
  rôle, bureau de l'Empereur strict, présentation plein écran
  autonome au clavier, raccourcis documentés, dictée/lecture vocale
  Web Speech avec repli navigateur honnête.

## Boucle 2 — Restes V6 fermés

- Pont `bridge_import` borné (profondeur/nœuds/chaînes, validation
  avant hachage et écriture, zéro écriture sur refus).
- Origine WebAuthn dérivée du socket TLS réel ; HTTP loopback
  uniquement ; en-têtes forwardés ignorés.
- Enrôlement de facteur avec re-saisie du mot de passe à chaque
  étape ; TOTP d'activation non rejouable.
- Toasts/squelettes branchés sur les pages ; favori/commentaire sur
  les anciennes fiches ; import documents/objectifs (catégorie 11
  refusée sans permission) ; purge corbeille double validation
  (payloads et copies FTS inclus) ; bases temporaires des tests
  nettoyées ; lanceur sondé (~0,4–0,6 s perçues au lieu de 2 s) ;
  intégrité en thread parallèle.

## Boucle 3 — Empire en 3D (`/3d`, lecture seule)

Globe WebGL maison (marqueurs symboliques étiquetés, capitale
« à définir », aucun lieu réel inventé), hiérarchie 3D navigable,
150 règnes en hélice depuis la table réelle, carte en relief
(hauteur neutre étiquetée faute d'indicateur), salle du trône
navigable aux compteurs réels. Repli 2D honnête sans WebGL,
alternative texte complète, `prefers-reduced-motion`, géométrie
bornée, pause hors écran. Rendu visuel exact à valider dans un
vrai navigateur (JS vérifié par assertions + `node --check`).

## Boucle 4 — Sécurité maximale

Détail : `docs/SECURITE_V65.md`. Audit de sécurité intégré
`/securite` (EMPEREUR seul, 19 contrôles réels, score sans faux
vert : 58/100 base fraîche, 97/100 base bien tenue HTTPS),
en-têtes et CSP resserrées, politique de mots de passe renforcée,
verrouillages cohérents persistés, détection d'anomalies →
notifications EMPEREUR, scellement machine des secrets
(Pont/webhooks/presse-papier), sauvegarde chiffrée proposée par
défaut, pentests automatisés dans la suite.

## Limites honnêtes

- Non testé sur le PC Windows de Sa Majesté ni avec son Ollama réel.
- CSP `'unsafe-inline'` (nonce = chantier vues complet) ; secrets
  TOTP et contenus métier en clair dans SQLite (expliqué dans
  l'audit) ; liste de mots de passe triviaux locale.
- Récurrences à génération manuelle ; relief 3D sans indicateur
  réel ; page règnes 3D ≈ 111 Ko.
