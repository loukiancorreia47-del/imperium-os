# IMPERIUM OS V6.0 — Architecture

Nuit du 2026-12-13, mission « sans arrêt avant 8 h, boucles en boucle ».
Python bibliothèque standard uniquement, SQLite locale, aucune ressource
externe. Migration V5.5 → V6.0 automatique sans perte (schéma v8 additif :
`v60_favorites`, `v60_comments`, `v60_saved_views`, `v60_import_sessions` ;
`db.SCHEMA_VERSION` aligné sur 8).

## Boucle 1 — Profondeur produit (`empire60` / `views60` / `web60`)

- Favoris et épingles par utilisateur (décisions, documents, objectifs,
  tâches, pages en liste blanche), ordre personnel, titres résolus en
  direct : un élément devenu inaccessible ne ressert jamais son ancien
  titre. `GET /v60/favoris`.
- Commentaires imbriqués sur décisions et documents, suppression douce,
  notifications ciblées, confidentialité catégorie 11 respectée.
- Fiches objet `/v60/objets/<type>/<id>` : détails, favori, discussion,
  historique fusionné (dates + audit + commentaires ; l'audit ancien est
  rattaché par titre, limite affichée).
- Vues enregistrées et filtres persistants par utilisateur.
- Import guidé CSV/JSON (décisions, tâches, personnel, équipements) :
  aperçu, correspondance de colonnes FR/EN ajustable, validation ligne à
  ligne, aucune écriture avant confirmation, double confirmation refusée.
- Notifications temps réel SSE `GET /events/stream` (authentifié, curseur,
  battement 15 s, fermeture ~55 s + reconnexion, repli polling JSON).
- Corbeille globale unifiée (entrées corbeille + suppressions douces
  orphelines), restauration transactionnelle, permission inchangée.
- Six listes triables/filtrables côté serveur, tri en liste blanche,
  `aria-sort`, pagination, confidentialité filtrée en SQL.
- Permissions V6 fusionnées dans `identity.PERMISSIONS` (tous rôles :
  `v60.view`, `favorites.use`, `comments.use`, `savedviews.use`,
  `events.stream`) ; navigation V6.0 + Guide impérial branchés.

## Boucle 2 — Qualité visuelle (`views.py`, couche CSS60)

Jetons d'espacement/typographie/rayons/ombres, boutons
primaire/secondaire/ghost/danger + tailles + états disabled/aria-busy,
champs avec états complets, badges pleins, tableaux à en-têtes collants,
alertes warn/info, modale de confirmation accessible (le `confirm()`
natif a disparu du JS partagé), toasts `window.imperiumToast`, squelettes
de chargement, responsive tactile, `forced-colors`, impression propre.
Contrastes WCAG AA mesurés par calcul sur les 4 thèmes (pire texte
5,00:1 en clair) ; deux défauts du thème clair corrigés.

## Boucle 3 — Sécurité adversariale (`hardening60` + correctifs)

Défauts réels prouvés par test puis corrigés, par gravité :

- Élevée : fuite FTS confidentiel/corbeille vers les AGENT ; audit global
  livré aux AGENT dans les rapports ; secret webhook prévisible (256 bits
  aléatoires désormais) + URL anti-SSRF ; chat en flux cassé (GET/POST)
  et désynchronisation HTTP (Content-Length strict, méthodes exotiques
  405, Host IPv6) ; rejeu TOTP/code de secours en parallèle sérialisé.
- Moyenne : injections tableur CSV et calendrier ICS neutralisées ;
  export de messages supprimés filtré ; import V5.5 borné (JSON profond,
  CSV géant) ; SSRF via URL Ollama fermée ; courses quota/file/règles/
  versions rendues atomiques ; limite anti-spraying par IP, portes de
  concurrence PBKDF2 et génération ; challenges TOTP révoqués avec les
  comptes ; action d'automatisation « tâche » réparée.
- Faible : noms de fichier bidi, déduplication fichier, purges, bornes.

Matrice automatisée de permissions sur toutes les routes web50/web55,
inventaire CSRF complet, fuzzing HTTP sans crash ni connexion pendante,
concurrence 8 fils × 25 écritures sans perte.

## Boucle 4 — Tests et documentation

- Lanceur de tests parallèle stdlib (`tests/test_perf_suite.py`),
  granularité par classe, aucun test affaibli, PBKDF2 réel inchangé ;
  gain contrôlé mesuré ×1,94 sur `test_identity` (re-mesurer suite
  stabilisée, la nuit était partagée entre boucles).
- `docs/GUIDE_UTILISATEUR.md`, `docs/DEPANNAGE.md`, index `docs/README.md`.
- Aide intégrée `/aide` cherchable (30 sujets, accents facultatifs) +
  assistant de première configuration ; route gardée par test contre le
  routage réel.

## Limites honnêtes

- Non testé sur le PC Windows de Sa Majesté ni avec son Ollama réel.
- SSE : une connexion par onglet, session non revérifiée pendant le flux
  (borné 60 s) ; les notifications restent en base, rien n'est perdu.
- Historique ancien rattaché par titre (homonyme possible, signalé).
- Import : aperçu stocké côté serveur 24 h ; pas d'import documents/
  objectifs ; suppressions dures non récupérables dans la corbeille.
- Toasts/squelettes disponibles mais pas encore appelés par les pages.
- TOTP d'activation rejouable une fois en connexion immédiate (compat
  test existant) ; enrôlement de facteur sans re-saisie du mot de passe ;
  webhook DNS rebinding non éliminable en stdlib sans épinglage d'IP.
- `bridge_import` JSON très imbriqué : 500 propre, à borner (boucle
  suivante) ; origine WebAuthn `http://` à corriger sous HTTPS.
