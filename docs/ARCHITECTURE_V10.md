# IMPERIUM OS V10.0 — version finale « Le Trône achevé » (2026-12-14)

Ordre de Sa Majesté : « Fais la V10, la version finale, le boss de
fin, le vrai logiciel, le truc fini. »

La V10 ne rajoute pas une génération de plus par-dessus les autres :
elle les **couronne**. Tout ce qui existait (V0.1 → V8.0.2) continue
de fonctionner à l'identique ; la V10 ajoute le centre qui relie
l'ensemble, la preuve mesurée qu'il tient, et l'acte qui le scelle.

## Ce qui est nouveau

### Centre final `/v10`
Héros « Obsidienne & or liquide », compteurs réels lus en base à
chaque affichage (décisions validées, archives, comptes, sessions,
sceaux), état de préparation résumé, et accès direct à chaque
génération couronnée (salle de contrôle, chat 7874, V5, V5.5, V6,
V6.5, V7, V7.5, V8, 3D, audit de sécurité, guide). Navigation
latérale : section « V10 — Version finale » en tête. Palette Ctrl+K
et guide `/aide` connaissent les quatre pages V10.

### Audit de préparation `/v10/audit`
Audit déterministe sur faits mesurés, jamais sur impressions :

| Contrôle | Preuve | Bloquant si |
|---|---|---|
| Version / schéma | `__version__`, `PRAGMA user_version` | schéma ≠ v13 |
| Intégrité base | `PRAGMA integrity_check` | résultat ≠ ok |
| Clés étrangères | `pragma_foreign_key_check` | référence cassée |
| Compte EMPEREUR | comptage SQL des actifs | 0 ou plus d'un |
| Double authentification | `totp_enabled` du souverain | — (attention) |
| Sauvegarde récente | journal `backups_log`, seuil 7 jours | — (attention) |
| Décisions en attente | PROPOSÉ / À VÉRIFIER comptées | — (attention) |
| Maintenance | équipements `next_service` dépassée | — (attention) |
| Espace disque | `shutil.disk_usage`, seuil 200 Mio | sous le seuil |
| Liaison 7874 | modèle Ollama configuré (non sondé, dit tel quel) | — (attention) |

Score transparent : 100 − 25 par bloqueur − 5 par attention,
plancher 0. Sur une base neuve, le score est donc inférieur à 100
(TOTP, sauvegarde, modèle à régler) : c'est voulu, un faux 100 %
aurait été un mensonge. Chaque contrôle affiche sa preuve et
l'action qui le répare, avec le lien du module concerné.
L'historisation (`v10.audit`) est ouverte à EMPEREUR et
ADMINISTRATEUR ; la lecture à tous les rôles.

### Sceaux de version `/v10/sceaux`
Sceller est un acte de souveraineté : **EMPEREUR seul**, jamais
délégable (revérifié par rôle dans le service, les délégations
temporaires V7.5/V8 ne peuvent pas l'ouvrir). Un audit frais précède
toujours le sceau ; un seul bloqueur le refuse net, en nommant les
bloqueurs. Chaque sceau est chaîné au précédent par SHA-256
(payload canonique conservé, empreinte recalculable) :
`verify_chain` détecte toute altération de l'historique scellé et
nomme le premier sceau fautif.

### Manifeste final `/v10/manifeste`
Export JSON **EMPEREUR seul**, liste blanche stricte : format,
version, schéma, compteurs agrégés, audit frais, dernier sceau,
état de la chaîne. Aucun mot de passe, aucun jeton, aucun contenu
de document, aucun nom de compte autre que l'exportateur.
Empreinte SHA-256 du contenu canonique embarquée ; le formulaire de
revérification (ouvert à tous les rôles, entrée bornée à 256 Kio)
prouve qu'un manifeste n'a pas été modifié depuis son export.

## Technique

- Trois modules additifs, même contrat que les générations
  précédentes : `empire100.py` (métier), `views100.py` (HTML,
  zéro `style=`, CSP stricte), `web100.py` (routage `/v10/*`,
  CSRF vérifié par `web.py` avant dispatch, Post/Redirect/Get,
  téléchargement `no-store`).
- Permissions fusionnées dans `identity.PERMISSIONS` :
  `v10.view` (3 rôles), `v10.audit` (EMPEREUR + ADMINISTRATEUR),
  `v10.seal` / `v10.export` (EMPEREUR seul).
- **Schéma v13 additif** : table `v100_release_checks` (historique
  audits/sceaux), créée par `empire100.ensure_schema` dans
  `db.Database.initialize` quand `user_version < 13`. Migration
  V8.0.2 → V10.0 sans perte, testée ; idempotente.
- Version `10.0.0` (`__version__`, `/health`, pied de page,
  manifeste). Cache du service worker passé à `imperium-os-v10`
  pour que les navigateurs récupèrent le nouveau shell.
- Tests : `tests/test_v10_final.py` (17 tests : version/schéma,
  migration, permissions, audit, bloqueur, chaîne, altération
  détectée, manifeste et falsification, docstrings, parcours HTTP
  réel complet, refus agent, guide et palette). Les assertions
  figées sur l'ancienne version/schéma dans les suites historiques
  ont été alignées sur 10.0.0 / v13.

## Installation / mise à jour

Comme les versions précédentes : ZIP propre, extraction dans un
dossier neuf, copie de l'ancien dossier `data\` dans le nouveau
**avant** le premier lancement, `INSTALLER.bat` puis
`DEMARRER_IMPERIUM_OS.bat`. La migration v12 → v13 s'applique seule
au premier démarrage, sans perte. Ensuite : `/v10/audit`, réparer
ce qui est nommé, sauvegarder, puis sceller.

## Limites honnêtes

- Le score mesure l'installation, pas l'histoire impériale : les
  décisions À VÉRIFIER baissent le score sans bloquer le sceau,
  parce que le logiciel peut être fini pendant que l'histoire
  continue.
- L'audit ne sonde pas Ollama en direct (pas d'appel réseau déguisé
  en certitude) : il vérifie la configuration et le dit.
- Le manifeste prouve un état agrégé, il ne restaure rien : la
  sauvegarde de la base reste indispensable.
- Le rendu navigateur réel (WebGL, intro) reste à valider sur le PC
  de Sa Majesté, comme pour la V8.
- « Version finale » veut dire : plus de génération planifiée,
  l'ensemble est cohérent, prouvé et scellable. Les correctifs
  restent possibles en V10.0.x si un défaut réel apparaît ; ils
  devront passer l'audit et les tests comme le reste.


## Édition souveraine (même soir, 2026-12-14)

Sur ordre renforcé de Sa Majesté (« 50 nouveautés », vie courante,
refonte graphique totale, effets spéciaux), la V10 reçoit sa couche
produit complète, schéma **v14** additif (tables `v101_*`) :

- `empire101.py` — 44 modules déclaratifs (vie courante + Empire)
  sur un moteur CRUD unique borné au compte (`owner_id`), stats,
  série d'habitudes, export/import CSV anti-injection, page
  Aujourd'hui, semaine, calendrier unifié, Eisenhower, recherche
  globale, rapport hebdomadaire, flashcards Leitner, préférences,
  calculateurs industriels, conversions, mots de passe, horloge
  mondiale, moniteur système réel, pack de démarrage, mise en
  route guidée. 100 nouveautés nommées dans `FEATURES`.
- `design100.py` — refonte graphique totale (CSS100 surchargeant
  toutes les générations : verre dépoli, or liquide animé,
  particules, reflets sur cartes, entrées décalées, révélations au
  défilement, compteurs animés, 4 thèmes V10, mouvement réduit
  respecté) et graphiques SVG serveur (courbes, barres, anneaux)
  sans aucun `style=` (CSP stricte).
- `views101.py` / `web101.py` — pages et routage `/v10/*` :
  aujourd'hui, semaine, modules, graphiques, outils, flashcards,
  calendrier, kanban, eisenhower, recherche, rapport, préférences,
  nouveautés, démarrage. Permission `v10.modules.use` (trois
  rôles), données personnelles jamais partagées entre comptes.
- Tests : `tests/test_v10_souveraine.py` (compte des nouveautés,
  isolation par compte, calculateurs, Leitner, parcours HTTP).
