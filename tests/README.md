# tests — IMPERIUM OS

Suite `unittest`, bibliothèque standard uniquement. Chaque test crée sa
base temporaire (jamais `data/`) ; les serveurs web de test écoutent sur
un port éphémère (port 0). Le hachage testé est le vrai PBKDF2
(600 000 itérations) : c'est voulu, et c'est ce qui rend la suite lente.

## Lancer

Depuis la racine du projet :

```bash
# Référence série (ce que la CI et un audit doivent croire)
python3 -m unittest discover -s tests -v

# Même suite, en parallèle sur plusieurs processus + rapport des lents
python3 tests/test_perf_suite.py
python3 tests/test_perf_suite.py --jobs 4
python3 tests/test_perf_suite.py --serial     # même rapport, 1 processus
python3 tests/test_perf_suite.py --list       # groupes/poids, sans lancer
python3 tests/test_perf_suite.py --filter web # sous-ensemble par nom
python3 tests/test_perf_suite.py --slowest 25
```

Un seul fichier / une seule classe, en série :

```bash
python3 -m unittest tests.test_guide -v
python3 tests/test_perf_suite.py --filter test_guide
```

## Lanceur parallèle (`test_perf_suite.py`)

- **Aucun test supprimé, sauté ou affaibli** : même découverte que
  `unittest discover -s tests`, échecs/erreurs/skips rapportés avec
  tracebacks, code de sortie non nul dès qu'un test échoue.
- **Granularité = classe de test** : une classe entière reste dans un
  processus, dans l'ordre de découverte, pour que
  `setUpClass`/`tearDownClass` (serveur éphémère, base temporaire)
  gardent leur sémantique série.
- **Équilibrage** : classes soumises par poids décroissant aux processus
  libres (`multiprocessing.Pool`, ordonnancement dynamique). Poids
  initial heuristique (parcours web et identité = PBKDF2 réel), puis
  durées mesurées mises en cache JSON dans le dossier temporaire du
  système (`--timings-cache`, `--no-cache` pour désactiver) — jamais
  dans `data/` ni dans le dépôt.
- **Rapport** : temps mural, somme des durées, parallélisme effectif
  estimé, top des tests lents et des modules lents. C'est l'outil
  d'identification des tests lents.
- Le fichier est aussi un module de tests rapides (logique de
  répartition, aucun PBKDF2) découverts par `unittest discover` ; le
  lanceur ne tourne que via `__main__`, donc aucune récursion.

### Mesures (nuit du 2026-12-13, machine de développement)

| Passage | Tests | Temps mural |
|---|---|---|
| Série, `unittest discover` (avant, suite V5.5) | 317 | 181,4 s |
| Parallèle `--jobs 4`, suite complète pendant le chantier V6 | 371 | 229,8 s (somme des durées 896,5 s, parallélisme effectif ≈ ×3,90) |
| Contrôlé, `test_identity` seul, `--serial` | 19 | 28,2 s |
| Contrôlé, `test_identity` seul, `--jobs 4` | 19 | 14,5 s (×1,94) |
| Contrôlé, `test_identity` seul, `--jobs 2` | 19 | 14,9 s (×1,89) |

Lecture honnête : pendant ces mesures, plusieurs boucles de nuit
tournaient en même temps sur une machine partagée (charge > 5) et la
suite grossissait en direct (317 → 371 → 420 tests) ; les durées
individuelles sont donc gonflées par la contention et le temps mural
complet n'est **pas** comparable tel quel à la référence série. La
comparaison contrôlée à effectif égal (`test_identity`, dos à dos)
montre ≈ ×1,9 malgré la contention. Sur le PC de Sa Majesté, dédié et
multi-cœurs, le gain attendu est supérieur ; il reste à y mesurer.
Le gain dépend des cœurs réellement disponibles et de la classe la plus
lourde (un parcours web monolithique ne se découpe pas sans modifier
les tests, ce que le lanceur refuse). Sur 1 cœur, `--serial` reste la
référence. Sous Windows (spawn), le démarrage des processus coûte plus
cher.

Tests les plus lents identifiés au passage complet (durées gonflées par
la contention, classement fiable) : parcours web monolithiques
(`test_web_v1`, `test_web_v25`), coffre et TOTP (`test_security_v5`,
`test_v1`), révocation/rate-limit (`test_identity`) — tous PBKDF2 réel
enchaîné. Module le plus lourd en somme : `test_v55_features`.

### Pourquoi pas « juste baisser PBKDF2 en test » ?

Parce que la suite doit prouver le comportement réel : temps de
connexion, blocages, coffre, parcours web complets. Baisser les
itérations en test affaiblirait exactement ce qu'on veut garantir en
production. On parallélise donc, on ne triche pas. Les tests qui
n'ont pas besoin d'authentification réelle construisent déjà leur acteur
directement (voir `test_core_v55.py`) : c'est la bonne façon d'aller
vite, au cas par cas, sans toucher au hachage.

## Conventions

- Un fichier par génération/domaine : `test_v1`…`test_v55_features`,
  `test_web*` (parcours HTTP réels), `test_security_v5`,
  `test_hardening_v55`, `test_robustness_v5`, `test_quality_v55`,
  `test_core_v55`, `test_qr_webauthn`, `test_loop2_update`,
  `test_guide` (aide `/aide`), `test_perf_suite` (lanceur), `*v6*`
  (chantier V6).
- Bases toujours temporaires et hors `data/` ; aucun test ne doit
  dépendre de l'ordre d'exécution entre classes (la parallélisation le
  suppose et le vérifie à chaque passage).
- Un nouveau module livré = ses tests dans la même boucle. Une route
  citée dans le guide doit exister dans le routage
  (`test_guide.test_chaque_route_citee_existe_dans_le_routage`).
