# V8.0.2 — code contrôlé, beau et compréhensible (2026-12-13)

Ordre de Sa Majesté Impériale, 2026-12-13 14 h 45 : « Contrôle
tout ton code, regarde les erreurs et fais un code plus beau,
plus esthétique, et fais en sorte que n'importe qui peut
comprendre le code. »

## Méthode

Audit complet des 51 modules de `src/imperium_os/` en six
domaines exclusifs (fondations/sécurité, métier V3–V6, métier
V6.5–V8 + 3D, routes web, vues anciennes, vues V6.5–V8), puis
intégration par le Gardien des Systèmes. Comportement inchangé
hors corrections de défauts réels, chacune verrouillée par un
test dans `tests/test_lisibilite_*.py` (6 fichiers, 118 tests).

## Chiffres

- Lignes de code : 55 722 → 57 775 (+2 053, presque uniquement
  documentation et gardes de correction).
- Docstrings : 509/1 176 définitions publiques (43 %) →
  **1 178/1 178 (100 %)**, en français simple (rôle, entrées,
  sorties, effets), plus un résumé « en clair » en tête de
  chaque module et des commentaires « pourquoi » aux passages
  non évidents.
- Tests : 1 018 → **1 133, suite complète verte** (545 s),
  `data/` vide, schéma v12 inchangé, version 8.0.2.
- Guide nouveau : `docs/GUIDE_LECTURE_CODE.md` (chemin d'une
  requête, carte des modules, conventions, parcours 30 minutes,
  glossaire).

## Défauts réels corrigés (sélection, par gravité)

### Sécurité
- **Contournement SSRF webhook** (`hardening60`) : les formes
  numériques d'IP (`0xA9FEA9FE`, décimal, octal) de
  `169.254.169.254` étaient acceptées ; décodées avant contrôle.
- **Liens dangereux encore possibles** dans d'anciennes vues
  (alertes du tableau de bord, favoris V6, résultats de
  recherche V7, télécommande/NOVA OS V3, panneau 3D côté JS) :
  listes blanches partout, URL validée = URL servie.
- Injection CR/LF par `content_type` de fichier partagé et par
  nom de fichier en `Content-Disposition` ; traversée de chemin
  par `kind` de sauvegarde ; formule CSV avec espaces de tête ;
  challenge WebAuthn vide accepté ; objet de message cassant
  l'URL « Répondre ».

### Fonctionnel silencieux
- **Action « note » des automatisations V5 : échouait toujours**
  (5 paramètres pour 4 « ? »), note jamais créée.
- Décision du Conseil et archivage d'inbox rejouables créaient
  des doublons à chaque appel ; écritures partielles
  (`update_goal`, `/settings/models`, `/economy/account`) ;
  résumé extractif aux fréquences toujours égales à 1 ;
  badge de sévérité toujours gris ; condition niée affichée
  sans « NON » ; écran mural perdant ses messages ; cosinus
  faux (1.0 au lieu de −1.0) sur très grands vecteurs ;
  `id` de dégradés du blason dupliqués quand une page l'affiche
  deux fois (nouvelle `crest_svg()` fraîche par appel).

### Robustesse
- Des dizaines de plantages sur valeurs sales (infini, NaN,
  booléens, texte là où un nombre est attendu, dates
  impossibles, JSON corrompu en base, multipart désynchronisant
  le keep-alive, sémaphore de connexions partagé entre
  serveurs, boucle de redirection sur `/v80`, DELETE traitée
  comme POST, `LIMIT -1` = tout, compteurs de mémoire faux
  pour certaines visibilités…) : refus propres ou replis
  documentés, jamais de 500 opaque.

## Beauté et compréhensibilité

- Chaque module s'ouvre sur un résumé en français simple et une
  carte de ses sections ; chaque fonction publique dit à quoi
  elle sert, ce qu'elle reçoit, ce qu'elle rend.
- Commentaires « pourquoi » aux endroits piégeux (CSP à
  marqueur, fragments HTML bruts assumés, listes blanches,
  idempotence, contrats entre générations).
- Code mort retiré (définitions masquées, imports inutilisés,
  paramètres morts), lignes > 100 caractères reformulées dans
  les modules métier, documentation périmée corrigée.
- Duplications entre générations (`_clean`, `_bounded_int`,
  `_notice_error`, aides de vues) **conservées volontairement** :
  chaque génération reste autonome et testable seule ; la règle
  est désormais identique partout et documentée. Factoriser
  couplerait les versions pour un gain cosmétique.

## Limites honnêtes

- Fonctions longues mais linéaires et commentées conservées
  (`Handler` ~1 900 lignes, audit de sécurité, recherche
  fédérée) : découpage trop risqué sans changer le comportement.
- `bridge_export_payload` peut inclure des titres d'événements
  sensibles dans les détails d'audit récents (destinataire
  signé) : à arbitrer par Sa Majesté.
- Rendu navigateur réel toujours non exécuté ici ; vérifié en
  HTML/JS statique et par les tests, comme avant.
