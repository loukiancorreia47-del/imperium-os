# IMPERIUM OS — Document de cadrage initial

> Gardien des Systèmes (G-002), sous l'Ordinateur Impérial 7874 — pour Sa Majesté Impériale Loukian, 150e Empereur.
> Statuts utilisés : VALIDÉ / EN COURS / PROPOSÉ / ARCHIVÉ / À VÉRIFIER. Aucune histoire impériale non documentée n'est inventée ici.

## 1. Présentation (VALIDÉ)

IMPERIUM OS est l'environnement informatique impérial modulaire : connexion, identité, utilisateurs, rôles, permissions, tableau de bord, modules, gestion documentaire et supervision.

## 2. Composants

### IMPERIAL IDENTITY (VALIDÉ — périmètre)
Moteur d'identité et d'accès : identités, comptes, mots de passe hachés, rôles, permissions minimales, révocation, journaux. Le compte principal porte le rôle **EMPEREUR**. Inspiré d'Active Directory, sans prétendre le reproduire.

### NOVA CORE (VALIDÉ — périmètre)
Noyau de supervision et de coordination : modules, permissions, événements, traçabilité, état du système, configurations.

> NOVA OS est un projet distinct et complémentaire (IA locale sous Windows 11 Pro, Ollama/Qwen) ; il n'est pas confondu avec IMPERIUM OS.

## 3. Ordre de construction (VALIDÉ)

1. Interface de connexion impériale.
2. Moteur d'identité (IMPERIAL IDENTITY).

Chaque composant doit être fonctionnel et testé avant l'étape suivante. Pas de dizaines de modules incomplets.

## 4. Principes (VALIDÉ)

Modulaire, maintenable, séparation des responsabilités, documentation, sauvegardes, tests, sécurité, stockage local prioritaire, versions.

## 5. Philosophie (VALIDÉ)

IA locale, maîtrise, autonomie, confidentialité, indépendance du cloud.
Technologies explorées : Windows 11 Pro, Ollama, Qwen, VS Code, Continue.

## 6. Décisions en attente

- **PROPOSÉ — en attente de validation impériale** : choix technique du premier module (langage, framework, base de données locale).
- **À VÉRIFIER** : détail des trois mécanismes du protocole OVERDRIVE (code administrateur informatique de 7874, sans légitimité politique ni effet sur la succession ou la Constitution ; ordres contradictoires suspendus, fonctions vitales maintenues ; ne contourne jamais les protections réelles).

## 7. Suivi

- Notion : page projet et tableau « Suivi — IMPERIUM OS » (tâches : stack technique en attente de validation, interface de connexion, IMPERIAL IDENTITY, tableau de bord/modules, NOVA CORE, mécanismes OVERDRIVE à vérifier).
- Local : `~/workspace/projets/imperium-os/` (docs/, notes/, architecture/, src/, tests/).
