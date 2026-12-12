# IMPERIUM OS v2.5 — Salle de Contrôle Impériale

Sur ordre de Sa Majesté Impériale le 2026-12-12 (« Oui, lancez cette v2.5
poussée au maximum »), après une première proposition jugée trop timide.
Python bibliothèque standard uniquement, SQLite local, zéro ressource
externe. Schéma base v4, migration automatique v2.0 → v2.5 sans perte.

## Modules livrés

1. **Salle de contrôle** (`/dashboard`, alias `/control`) : état temps réel
   via `GET /control/state` (JSON authentifié, rafraîchi toutes les 15 s),
   compteurs animés, flux d'événements, alertes (poste vacant, décisions
   À VÉRIFIER, départements à retrouver, votes ouverts), horloge impériale,
   sessions actives (EMPEREUR).
2. **Globe impérial** (`/globe`) : canvas JS inline, sphère filaire
   rotative, marqueurs cliquables (capitale « à définir », six départements
   aux noms à retrouver), glisser/zoom molette, pause au survol,
   `prefers-reduced-motion`, repli liste sans JS. Marqueurs symboliques :
   aucun lieu réel n'est affirmé.
3. **Chronologie des 150 règnes** (`/chronology`) : frise interactive,
   faits validés pour les règnes documentés (1er, 16e, 17e Hugo Vargas,
   22e, 24e, 150e), 18e/19e marqués « nom à valider » (noms transmis non
   intégrés), inconnus À VÉRIFIER. Édition/validation EMPEREUR, auditée.
4. **Voix de 7874** (chat) : micro via Web Speech API du navigateur si
   disponible (repli propre sinon), réponse lue par `speechSynthesis`
   (voix française si présente), boutons activer/couper. Honnêteté : la
   reconnaissance vocale dépend du navigateur et peut, selon lui, transiter
   par ses propres services ; la lecture reste locale. Rien ne transite par
   un serveur de notre fait.
5. **Palette de commande Ctrl+K** : recherche instantanée pages + données
   (`GET /palette`), navigation clavier complète (flèches, Entrée, Échap),
   filtrée par permissions.
6. **Briefing à la connexion** : panneau 7874 sur la salle de contrôle
   (événements depuis la dernière connexion du compte, décisions en
   attente, alertes), lecture vocale optionnelle, désactivable dans
   Mon compte.
7. **Mode OVERDRIVE** (`/overdrive`, EMPEREUR uniquement, thème rouge/noir
   disponible) : sessions actives et révocation d'urgence (unitaire et
   générale sauf la sienne), journal en direct, état base/schéma. Rappel
   affiché : OVERDRIVE est une administration *informatique*, sans
   légitimité politique.
8. **Cérémonie de nomination** (`/nominations`, EMPEREUR) : acte numéroté,
   contrat de fonction du Grand Chancelier issu du modèle archivé
   (PROPOSÉ du 2026-12-12), sceau, inscription automatique au personnel,
   au registre des décisions et aux archives, notifications, audit.
   Un seul Grand Chancelier actif (règle v1.0 conservée).
9. **Documents officiels** (`/official`) : décrets, ordres, nominations ;
   numérotation séquentielle par type/année (`DEC-2026-001`…), archivage
   automatique, version imprimable scellée (HTML autonome) et téléchargement
   texte.
10. **Vote mondial** (`/polls`) : création EMPEREUR, un vote par compte,
    changement avant clôture seulement si autorisé, dépouillement en direct
    en barres animées, clôture archivant le résultat au registre.
    L'audit ne révèle jamais le choix individuel.
11. **Coffre-fort impérial** (`/vault`, EMPEREUR uniquement) : voir
    « Chiffrement » ci-dessous. Session de déverrouillage de 10 minutes
    (jeton cookie HttpOnly, clés en mémoire serveur uniquement), audit des
    accès sans contenu, avertissement : mot de passe perdu = contenu perdu.
12. **PWA installable** : `manifest.webmanifest`, icônes PNG 192/512
    générées en bibliothèque standard + SVG, service worker minimal
    (réseau d'abord ; cache limité à `/offline`, icônes et manifest —
    **aucune donnée authentifiée en cache**), plein écran standalone.
    L'installation dépend du navigateur (contexte sécurisé : localhost ou
    HTTPS).
13. **Notifications internes** (`/notifications`) : centre, badge compteur
    dans la navigation, marquer lu / tout marquer lu, générées par les
    nominations, documents officiels, votes et clés API ; Notification API
    du navigateur en option si permission accordée.
14. **API impériale** (`/api/v1/…`, page `/api-keys`) : clés créées/révoquées
    par l'EMPEREUR, hachées en base (affichées une fois), scopes `read`,
    `write:decisions`, `write:personnel`, limite 60 requêtes/minute/clé,
    audit nommant la clé. Voir `docs/API.md`.
15. **Thèmes et blason** : noir/or (défaut), cérémoniel pourpre, OVERDRIVE
    rouge, clair impérial ; préférence par compte ; blason personnalisable
    (emblème parmi couronne/losange/étoile/aigle/tour, initiales, couleur),
    repris sur les documents officiels imprimables.

## Correctif retour terrain v2.0

`ConnectionAbortedError: [WinError 10053]` observé sur le PC de Sa Majesté
lors d'un POST Paramètres : le navigateur avait abandonné pendant l'envoi
de la réponse (sonde Ollama lente, modèle en installation). Corrections :

- toutes les écritures de réponse passent par un helper qui intercepte
  `ConnectionAbortedError` / `BrokenPipeError` / `ConnectionResetError` /
  `TimeoutError` silencieusement ; `handle_error` du serveur ignore aussi
  ces abandons (plus de traceback) ;
- sonde Ollama : timeout ramené à **2 s** et cache de 5 s, invalidé quand
  les paramètres changent — la page Paramètres ne peut plus attendre ;
- test d'abandon brutal de connexion (RST) ajouté
  (`tests/test_web_v25.py::test_c_client_abort_no_traceback`).

## Chiffrement du coffre-fort (honnête)

Bibliothèque standard uniquement, donc pas d'AES-GCM ni de
ChaCha20-Poly1305 (absents de la stdlib). Construction utilisée :

- clé dérivée du mot de passe du coffre par **PBKDF2-HMAC-SHA256**
  (sel aléatoire 128 bits, 600 000 itérations), séparée en clé de
  chiffrement et clé MAC par HMAC ;
- chiffrement : flux pseudo-aléatoire `HMAC-SHA256(clé, nonce ‖ compteur)`
  XORé au clair, nonce aléatoire 128 bits par document ;
- intégrité : **Encrypt-then-MAC** `HMAC-SHA256(clé_mac, nonce ‖ chiffré)`,
  vérifié en temps constant avant tout déchiffrement ; toute altération
  fait refuser la lecture ;
- aucune clé stockée : seul un vérificateur HMAC est en base. Les clés
  dérivées ne vivent qu'en mémoire pendant la session de déverrouillage.

Limites assumées : construction classique mais non standardisée ; la
sécurité repose sur la force du mot de passe du coffre (12 caractères
minimum imposés, davantage recommandé) ; pas de protection contre un
attaquant ayant déjà accès à la mémoire du processus déverrouillé.

## Sécurité

Niveau v2.0 maintenu : échappement systématique (le JS n'insère que du
`textContent` ou des valeurs échappées), CSRF sur tous les POST de session
(l'API utilise un Bearer, sans cookie, donc hors CSRF), permissions
vérifiées côté serveur pour chaque module, audit de chaque écriture,
erreurs génériques. CSP inchangé dans son principe, étendu au minimum pour
la PWA (`manifest-src 'self'`, `worker-src 'self'`, `img-src data: 'self'`) ;
toujours aucune source externe, aucun `eval`.

## Limites honnêtes

- Voix : dépend du navigateur (micro surtout Chrome/Edge ; lecture plus
  largement disponible). La reconnaissance vocale peut dépendre des
  services du navigateur.
- PWA : installation selon le navigateur ; service worker actif sur
  localhost/HTTPS uniquement ; hors-ligne limité à l'écran dédié.
- Chat IA réel : dépend toujours de l'Ollama local de Sa Majesté.
- Pas de HTTPS intégré (usage local ; reverse-proxy TLS si exposition).
- Recherche plein texte simple (LIKE) ; documents en texte brut ;
  sauvegarde manuelle ; noms des départements et règnes inconnus toujours
  à retrouver/valider ; mécanismes OVERDRIVE toujours À VÉRIFIER.
- API : écriture limitée aux décisions et au personnel ; pas de pagination.
