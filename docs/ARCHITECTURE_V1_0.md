# IMPERIUM OS v1.0 — Architecture et choix réels

> Livrée localement le 2026-12-12 sur ordre de Sa Majesté Impériale :
> « Et fait la v1.0 ». Python, bibliothèque standard uniquement, SQLite
> local — aucune installation requise, y compris sur le PC Windows de
> Sa Majesté. Voir `ARCHITECTURE_V0_1.md` pour les choix fondateurs.

## Nouveautés v1.0

### Comptes renforcés (IMPERIAL IDENTITY)
- **Changement de mot de passe** par le titulaire (page « Mon compte ») ;
  les autres sessions sont fermées.
- **Réinitialisation par l'EMPEREUR** : mot de passe temporaire, sessions
  du compte tuées, changement **obligatoire** à la prochaine connexion
  (toute navigation redirige vers « Mon compte » tant qu'il n'est pas fait).
- **Double authentification TOTP** (RFC 6238 : HMAC-SHA1, 6 chiffres,
  période 30 s, tolérance ±1 période) activable par compte depuis
  « Mon compte » (secret + URI `otpauth://` pour l'application
  d'authentification). Connexion en deux étapes : mot de passe, puis code
  (défi éphémère de 5 minutes, haché en base).
- **Codes de secours** : 8 codes à usage unique émis à l'activation,
  affichés une seule fois, stockés hachés (SHA-256). Désactivation par le
  titulaire (mot de passe requis) ; réinitialisation par l'EMPEREUR.

### Modules métier (`modules.py`, CRUD + permissions + audit)
- **Départements** : les six emplacements officiels, noms « à retrouver »
  (jamais inventés), directeur, description, statut ; renommage réservé à
  l'EMPEREUR ; effectif actif calculé depuis le personnel.
- **Registre des décisions impériales** : titre, date, texte, statut
  (VALIDÉ / EN COURS / PROPOSÉ / À VÉRIFIER / ARCHIVÉ), auteur ; filtre
  par statut. Écriture EMPEREUR + ADMINISTRATEUR, lecture tous rôles.
- **Archives documentaires** : les 12 catégories des archives impériales,
  statut, contenu texte, recherche plein texte simple (LIKE). La catégorie
  11 « Documents confidentiels » est invisible pour les AGENT (liste,
  détail et recherche).
- **Personnel impérial** : nom, fonction, département, rang (Grand
  Chancelier, directeur, vice-directeur, préfet de service, commandant
  d'unité, agent), statut. Un seul Grand Chancelier actif possible ; le
  poste s'affiche **vacant** tant qu'aucune fiche active ne l'occupe.
- Chaque création / modification / suppression est journalisée dans
  l'audit (`decision.creee`, `archive.modifiee`, `personnel.supprime`…).

### Tableau de bord, NOVA CORE, recherche, sauvegarde
- Tableau de bord : compteurs réels des modules, état des départements,
  vacance du Grand Chancelier, activité récente.
- NOVA CORE : version, version de schéma, taille et chemin de la base,
  sessions actives, état de chaque module, NOVA OS toujours « Non relié ».
- **Recherche globale** : décisions, archives, personnel, départements,
  permissions respectées (confidentiel exclu pour les AGENT).
- **Sauvegarde** : export cohérent de la base SQLite par l'EMPEREUR
  (API backup SQLite, téléchargement, audit `systeme.sauvegarde_exportee`).
  **Restauration** : arrêter IMPERIUM OS, remplacer `data/imperium.db`
  par le fichier de sauvegarde, relancer.

## Migration v0.1 → v1.0
Schéma versionné par `PRAGMA user_version` (v1 → v2). Au premier
lancement v1.0 sur une base v0.1 : colonnes ajoutées à `users`
(`must_change_password`, `totp_secret`, `totp_enabled`), nouvelles tables
(`recovery_codes`, `login_challenges`, `departments`, `decisions`,
`documents`, `personnel`), six départements semés. Aucune perte ;
réouverture idempotente. Testé sur une base v0.1 reconstituée.

## Permissions v1.0

| Permission | EMPEREUR | ADMINISTRATEUR | AGENT |
|---|:-:|:-:|:-:|
| `dashboard.view`, `account.view`, `search.view` | ✔ | ✔ | ✔ |
| `departments.view`, `decisions.view`, `archives.view`, `personnel.view` | ✔ | ✔ | ✔ |
| `decisions.manage`, `archives.manage`, `personnel.manage` | ✔ | ✔ | — |
| `archives.confidential` | ✔ | ✔ | — |
| `departments.manage` (renommage) | ✔ | — | — |
| `users.view`, `audit.view`, `system.view` | ✔ | ✔ | — |
| `users.create`, `users.revoke`, `users.reset`, `backup.export` | ✔ | — | — |

## Sécurité (inchangée et étendue)
Requêtes paramétrées, échappement HTML systématique, CSRF sur tous les
POST, en-têtes stricts (CSP `default-src 'none'`…), erreurs génériques,
limitation des tentatives, sessions et défis hachés en base, codes de
secours hachés, écoute locale par défaut. TOTP vérifié en temps constant.

## Tests
36 tests `unittest`, tous verts : les 20 de la v0.1 (inchangés) + 16 v1.0
(vecteur RFC 6238, cycle TOTP complet, codes de secours à usage unique,
changement/réinitialisation, CRUD + permissions des modules,
confidentialité, vacance du Grand Chancelier, recherche, migration,
sauvegarde/restauration, parcours web v1.0 complet).

## Limites honnêtes v1.0
- Pas de HTTPS intégré : usage local ; exposition = reverse-proxy TLS.
- Pas de QR code pour le TOTP (secret + URI à saisir ; aucune ressource
  externe, aucun JavaScript — choix de robustesse).
- Recherche plein texte simple (LIKE), pas de moteur FTS ni de classement.
- Documents en texte brut, pas de pièces jointes ni de versionnage.
- Sauvegarde manuelle (pas de planification automatique).
- NOVA OS non relié ; mécanismes OVERDRIVE toujours À VÉRIFIER ;
  noms des six départements toujours à retrouver dans les archives.
