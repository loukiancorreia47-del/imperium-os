# Sécurité V6.5 — durcissement maximal (Gardien des Systèmes)

Ordre de Sa Majesté : « beaucoup de sécurité ». Chaque mesure est
prouvée par un test ; les limites sont écrites, pas maquillées.

## Mesures livrées

1. **Audit de sécurité intégré** (`security_audit.py` +
   `views_security.py`, route à câbler : `GET /securite`, EMPEREUR
   uniquement). 19 contrôles réels : en-têtes/CSP, politique de mots
   de passe (sondes), hachage, 2FA des privilégiés, mots de passe
   temporaires, sessions, verrouillages, sauvegardes récentes et
   chiffrées, exposition loopback/LAN, HTTPS, clés API, coffre, Pont
   signé, chiffrement au repos, permissions du fichier de base,
   permissions par rôle, codes de secours, anomalies. Score calculé
   (100 − pénalités par gravité), gravité + remède en français par
   constat. Contrôle non vérifiable (contexte serveur non transmis,
   Windows) = « non vérifié », jamais vert.
2. **En-têtes + CSP resserrée** (`security.security_headers`, émis par
   `web.py` sur HTML/JSON/redirections/erreurs/santé/téléchargements/
   flux) : `default-src 'none'`, `object-src 'none'`,
   `frame-src 'none'`, `base-uri 'none'`, `form-action 'self'`,
   `frame-ancestors 'none'`, aucune source externe, COOP/COEP/CORP
   same-origin, `Permissions-Policy` fermée (microphone/plein
   écran/WebAuthn en `self` seulement), `Cache-Control: no-store`,
   HSTS + `upgrade-insecure-requests` uniquement sous TLS réel.
   Limite : `'unsafe-inline'` script/style reste nécessaire (JS/CSS
   inline partout, 2 `onclick`) ; un nonce par requête exige de
   toucher toutes les vues — chantier documenté, pas un faux vert.
3. **Politique de mots de passe renforcée** (`validate_password_strength`,
   appliquée dans `hash_password` et `vault_setup` donc création,
   changement, réinitialisation, coffre, sauvegarde chiffrée) :
   12–256 caractères, 3 classes ou phrase de passe ≥ 18 caractères,
   liste locale de ~90 mots de passe triviaux comparée après
   normalisation (accents/séparateurs/leet/suffixe numérique),
   identifiant interdit (égal, préfixe, ou noyé dans un petit
   suffixe), répétitions et suites clavier refusées. Messages en
   français. Limite : pas de corpus de fuites externe (aucun appel
   réseau, par conception locale).
4. **Verrouillages cohérents + détection d'anomalies** : connexion
   5/15 min compte+IP et 30/15 min IP, TOTP 5/défi, coffre 5/15 min
   **persisté via le journal d'audit** (un redémarrage ne réarme plus
   le compteur), API 30 clés invalides/15 min/IP (avant : ni compté
   ni journalisé) + 60 req/min/clé, reconfirmations de mot de passe
   (changement, désactivation TOTP) comptées comme la connexion.
   Détection throttlée depuis connexion/coffre/API : rafales
   d'échecs, IP nouvelle pour compte privilégié, verrouillages
   répétés, actions sensibles hors horaires habituels (UTC, seulement
   si ≥ 10 actions historiques établissent une habitude). Événements
   structurés sans secrets (`security_events`, table additive),
   notification EMPEREUR, anti-doublon par clé unique.
5. **Chiffrement au repos** : évaluation honnête dans l'audit
   (`at_rest_evaluation`). Chiffrés : coffre, sauvegarde exportable.
   **Scellés depuis V6.5** par clé machine 256 bits (fichier séparé
   `.imperium-machine-key`, 0600, absent des sauvegardes de base) :
   clé HMAC du Pont, secrets webhook, presse-papier partagé —
   migration douce sans perte des valeurs héritées en clair, aucune
   régénération silencieuse si la clé machine disparaît. En clair
   assumé : secrets TOTP, notes/inbox/documents/chat (recherche
   FTS5/mémoire unifiée, aucune clé utilisateur hors session ;
   chiffrer avec une clé rangée à côté de la base serait de
   l'obfuscation). Protection réelle : fichier 0600, profil Windows,
   coffre pour le sensible, sauvegarde chiffrée pour l'export.
   Limite du scellement : qui lit tout `data/` lit aussi la clé
   machine ; le gain est contre la copie/vol de la seule base.
6. **Sauvegarde chiffrée par défaut** : carte « Sauvegarde chiffrée
   (recommandée) » en premier dans Diagnostic et machine (route
   existante `/system30/encrypted-backup`, jusqu'ici sans formulaire)
   et dans la page Sécurité, avec avertissement « mot de passe perdu
   = sauvegarde perdue ». La copie locale en clair reste disponible,
   reléguée en secondaire avec avertissement.
7. **Tests d'intrusion automatisés** (`tests/test_pentest_v65.py`,
   serveur local borné) : injections SQL, XSS stocké/réfléchi, CSRF
   absent/forgé, IDOR AGENT (document confidentiel, suppression
   croisée, pages privilégiées), traversée de chemin, en-têtes sur
   plusieurs types de réponses, fixation de session, énumération de
   comptes (message générique), méthodes exotiques, Host hostile,
   API sans clé. Plus `tests/test_security_hardening_v65.py`
   (politique, audit, détection, verrouillages, scellement).

## À câbler par le coordinateur

- Route `GET /securite` (EMPEREUR uniquement) :
  `security_audit.run_security_audit(app.db, bind_host=host, is_tls=is_tls)`
  puis `views_security.security_audit_page(user, csrf, report)` dans
  `handler.page(...)`. Passer l'adresse d'écoute et l'état TLS réels,
  sinon ces deux contrôles restent honnêtement « non vérifié ».
- Lien de navigation « Sécurité » (sidebar/palette) si souhaité.

## Limites restantes (honnêtes)

- CSP `'unsafe-inline'` (nonce = chantier vues complet).
- Secrets TOTP et contenus métier en clair dans SQLite (voir §5).
- Liste de mots de passe triviaux locale, sans corpus de fuites.
- Détection hors horaires en UTC, sans fuseau utilisateur connu.
- Audit de posture interne, pas un pentest externe indépendant.

## V7 — nonce CSP, scellement TOTP, revue adversariale

- **CSP à nonce par réponse** : `send_html` (web.py) génère un nonce
  aléatoire 192 bits par réponse, l'injecte dans chaque
  `<script>`/`<style>` émis par le serveur
  (`security.apply_csp_nonce`) et émet
  `script-src 'nonce-…' 'strict-dynamic'`, `script-src-attr 'none'`
  (les 2 derniers `onclick` remplacés par `addEventListener`),
  `style-src-elem 'nonce-…'`. Réponses non-HTML : script/style à
  `'none'`. Le mécanisme couvre globalement toutes les vues servies
  via `send_html`/`page`, présentes et futures. Invariant : le
  contenu utilisateur est toujours échappé en amont (`esc()`,
  Markdown sûr, JSON 3D `\u003c`) — une balise littérale est donc
  toujours émise par le serveur. Reste assumé :
  `style-src-attr 'unsafe-inline'` (attributs `style="…"` des vues ;
  ni nonce ni hash ne s'y appliquent, refonte en classes CSS
  nécessaire ; risque limité au style). Navigateurs pré-CSP3 sans
  `style-src-attr` : les attributs de style sont bloqués
  (dégradation visuelle, pas fonctionnelle).
- **Défaut corrigé (keep-alive)** : l'instance Handler vit le temps
  de la connexion ; sans réinitialisation par requête, seule la
  première réponse d'une connexion persistante portait CSP et
  en-têtes de sécurité. Corrigé par `handle_one_request`.
- **Secrets TOTP scellés** par la clé machine, séparation de domaine
  par compte ; migration douce des valeurs héritées en clair à la
  première vérification réussie (connexion, confirmation,
  double validation mode siège). Restaurer la base sans
  `.imperium-machine-key` rend les secrets illisibles : codes de
  secours ou réinitialisation par l'EMPEREUR.
- **Bornes anti-DoS V6.5** : recherches sémantiques simultanées
  plafonnées (2, repli lexical étiqueté au-delà) ; génération de
  récurrences plafonnée par appel (500 créations / 5 000 tentatives,
  idempotente, relancer pour continuer).
- **Non fait, documenté** : fichiers gérés `v55_files` toujours en
  clair dans SQLite (scellement faisable mais touche
  dépôt/téléchargement/export/import et quota/taille/empreinte :
  chantier dédié). Notes/inbox/documents/chat inchangés (voir §5).
- Tests : `tests/test_security_v7.py` (nonce unitaire + HTTP réel
  multi-pages sur une même connexion, syntaxe JS vérifiée par
  `node --check` si disponible, scellement/migration TOTP, bornes).
