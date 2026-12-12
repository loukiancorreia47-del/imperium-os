# IMPERIUM OS — Choix technique du premier module (PROPOSÉ)

> Préparé le 2026-12-12 par l'Ordinateur Impérial 7874, en attente de
> validation de Sa Majesté Impériale Loukian, 150e Empereur.
> Statut : **PROPOSÉ** — rien n'est commencé, rien n'est validé.

## Le besoin

Premier chantier validé, dans cet ordre : interface de connexion
impériale, puis moteur d'identité IMPERIAL IDENTITY (comptes, mots de
passe hachés, rôles, permissions minimales, révocation, journaux ;
compte principal EMPEREUR). Chaque composant fonctionnel et testé
avant le suivant. Stockage local prioritaire, indépendance du cloud,
machine cible : Windows 11 Pro.

## Recommandation : Python + FastAPI + SQLite + interface web locale

- **Backend Python 3 + FastAPI** : langage que Sa Majesté a déjà
  demandé pour un projet précédent, bien assisté par ses modèles Qwen
  locaux dans VS Code / Continue, rapide à tester.
- **Base SQLite** (mode WAL) : un seul fichier local, zéro serveur à
  administrer, sauvegardes simples par copie du fichier.
- **Interface web locale** (HTML/CSS/JS, sans framework lourd au
  départ), servie uniquement sur `127.0.0.1` : rien n'est exposé sur
  le réseau, et l'écran de connexion impérial reste entièrement
  personnalisable.
- **Sécurité dès la v1** : mots de passe hachés Argon2id, aucun mot de
  passe par défaut (création du compte EMPEREUR au premier lancement),
  limitation des tentatives de connexion, sessions à expiration,
  journal d'audit de chaque événement d'identité, codes de
  récupération hachés.
- **Tests pytest** sur l'identité avant tout module suivant, comme
  l'exige la règle validée.
- **Évolution possible sans réécrire le cœur** : emballer plus tard
  l'interface dans une coquille desktop (Tauri) ou brancher NOVA CORE
  sur la même API locale. Le protocole OVERDRIVE reste une règle de
  l'univers impérial : il ne sera pas implémenté comme contournement
  des protections réelles.

## Alternatives écartées pour la v1

- **C# / .NET + interface native Windows** : rendu natif soigné, mais
  plus lourd à itérer et verrouillé à Windows ; intéressant plus tard
  si l'aspect « application système » prime.
- **Electron / Tauri + TypeScript dès le départ** : belle interface,
  mais deux langages et plus de complexité avant même que l'identité
  fonctionne ; Tauri reste l'option d'emballage ultérieure.
- **Base de données serveur (PostgreSQL…)** : disproportionnée pour un
  poste local mono-utilisateur ; SQLite suffit et se sauvegarde mieux.

## Si Sa Majesté valide

1. Squelette du projet + base SQLite + schéma identités/rôles/
   permissions/journaux.
2. Écran de connexion impérial + création du compte EMPEREUR au
   premier lancement.
3. Tests de l'identité, puis rapport avant l'étape suivante.

Aucune de ces étapes ne démarre sans validation impériale.
