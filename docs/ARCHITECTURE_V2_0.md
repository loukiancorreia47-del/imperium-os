# IMPERIUM OS v2.0 — Architecture et choix réels

> Livrée localement le 2026-12-12 sur ordre de Sa Majesté Impériale :
> « une V2 plus propre, graphiquement surtout », « une intro comme si
> c'était un vrai truc de ouf », « Pousse-le au max », « j'aimerais
> pouvoir te parler mais depuis le site ». Python, bibliothèque standard
> uniquement, SQLite local — aucune installation, aucune ressource
> externe. Voir `ARCHITECTURE_V1_0.md` et `ARCHITECTURE_V0_1.md`.

## Nouveautés v2.0

### Refonte graphique complète (`views.py`)
- Thème impérial noir/or haut de gamme : dégradés, ombres profondes,
  bordures dorées fines, typographie système (serif Georgia pour les
  titres, sans système pour le texte — aucune police web).
- **Navigation latérale** avec icônes SVG inline, section Empire /
  Système, état actif, carte utilisateur ; responsive mobile (barre
  supérieure repliée).
- Blason impérial SVG (losange, couronne, anneau) réutilisé partout,
  favicon SVG en data URI, badges de statut colorés par statut
  (VALIDÉ vert, EN COURS bleu, PROPOSÉ violet, À VÉRIFIER orange,
  ARCHIVÉ gris), tableaux propres avec survol, cartes statistiques
  avec jauges CSS, états vides travaillés, page **404 impériale** et
  page d'accès refusé assorties, micro-interactions (survols,
  transitions, élévation des cartes).

### Intro cinématique
- À l'arrivée sur la connexion et la fondation : séquence plein écran
  façon démarrage de système impérial — blason animé, lignes de statut
  qui défilent (« Ordinateur Impérial 7874 — démarrage des systèmes… »,
  « IMPERIAL IDENTITY … EN LIGNE », « Autorité impériale reconnue. »),
  barre de progression dorée, fondu vers le formulaire (~3,9 s).
- Bouton **« Passer »**, clic pour passer, `prefers-reduced-motion`
  respecté (intro masquée), **désactivable dans Mon compte**
  (préférence en base par compte + cookie pour l'écran de connexion).
- Ne bloque jamais l'accès : sans JavaScript, l'overlay s'efface en
  CSS pur après la séquence et le formulaire reste utilisable ; en cas
  d'erreur de connexion, l'intro n'est pas rejouée.

### Parler à 7874 depuis le site (`assistant.py`, page `/chat`)
- Interface de chat intégrée (accès rapide dans la navigation et le
  tableau de bord), historique conservé **en base par utilisateur**,
  effaçable, audit des échanges **sans le contenu** (taille + source).
- **Liaison Ollama locale** (NOVA OS, projet distinct) : appel HTTP
  `urllib` vers `POST /api/chat` (réponse complète, indicateur
  d'attente côté client), sonde `GET /api/tags` pour l'état de liaison
  affiché honnêtement dans l'UI. URL et modèle configurables par
  l'EMPEREUR dans **Paramètres** (`/settings`, permission
  `settings.manage`) ; défauts `http://127.0.0.1:11434` et `qwen2.5`.
  Le modèle réellement installé chez Sa Majesté peut porter un autre
  nom (ex. `qwen2.5:7b`) : la page Paramètres liste les modèles
  présents dans Ollama et signale si le modèle configuré est absent.
- Prompt système 7874 : Ordinateur Impérial, vouvoiement, « Votre
  Majesté » pour l'EMPEREUR, devise, statuts VALIDÉ / EN COURS /
  PROPOSÉ / À VÉRIFIER, noms des départements jamais inventés, et
  **compteurs réels injectés** dans le contexte (départements,
  décisions, archives, personnel, Grand Chancelier, sessions).
- **Repli gracieux** : Ollama injoignable, modèle absent ou réponse
  vide → réponses système intégrées (état, compteurs, départements,
  décisions, archives, personnel, Grand Chancelier, aide, liaison),
  préfixées « Liaison NOVA OS indisponible… Réponse système intégrée
  de 7874, sans IA. » Chaque bulle indique sa source réelle
  (`ollama` ou `systeme`). Jamais un repli n'est présenté comme une IA.
- Sécurité du chat : connecté uniquement (`chat.view`, tous rôles),
  CSRF (formulaire et endpoint JSON `/chat/message`), message ≤ 2 000
  caractères, historique borné transmis au modèle (12 messages),
  aucune commande exécutable, **lecture/conversation uniquement** —
  le modèle ne peut rien modifier. Contenu inséré en `textContent`
  côté client et échappé côté serveur (anti-XSS testé).

### CSP assoupli — compromis documenté
La v1.0 servait `default-src 'none'; style-src 'unsafe-inline'` sans
aucun JavaScript. L'intro et le chat exigent du JS inline ; le CSP v2.0
est, de façon minimale :

```
default-src 'none'; script-src 'unsafe-inline';
style-src 'unsafe-inline'; img-src data:; connect-src 'self';
form-action 'self'; base-uri 'none'; frame-ancestors 'none'
```

Compromis assumé : `'unsafe-inline'` autorise le JS/CSS **de la page**,
donc la protection anti-XSS repose entièrement sur l'échappement
systématique côté serveur et `textContent` côté client (tous deux
testés). En contrepartie : toujours **aucune source externe** (pas de
CDN, pas de police, pas d'image distante), pas d'`eval`, `connect-src`
limité à la même origine, écoute locale par défaut. Alternative future
si besoin : nonces CSP par requête pour retirer `'unsafe-inline'`.

## Migration v1.0 → v2.0
Schéma versionné `PRAGMA user_version` (v2 → v3) : colonne
`users.intro_enabled` (défaut activé), tables `settings` (liaison
Ollama) et `chat_messages` (historique par compte). Une base v0.1 ou
v1.0 existante est migrée en place, sans perte ; réouverture
idempotente. Testé sur une base v1.0 reconstituée.

## Permissions v2.0 (ajouts)
| Permission | EMPEREUR | ADMINISTRATEUR | AGENT |
|---|:-:|:-:|:-:|
| `chat.view` (parler à 7874, historique) | ✔ | ✔ | ✔ |
| `settings.manage` (liaison Ollama) | ✔ | — | — |

## Tests
50 tests `unittest`, tous verts : les 36 précédents + 14 v2.0
(préférence intro, repli sans Ollama simulé, réponse Ollama simulée et
prompt système, sonde de liaison, paramètres et permissions, historique
et effacement, migration v1.0 → v2.0, parcours web v2.0 : intro + CSP,
chat JSON et formulaire, anti-XSS, paramètres EMPEREUR/agent, 404,
désactivation de l'intro). Le vrai modèle local n'est pas testé ici :
il dépend de l'Ollama de Sa Majesté.

## Limites honnêtes v2.0
- **Le chat IA réel dépend d'Ollama** tournant sur la machine de Sa
  Majesté avec un modèle installé ; sans lui, seules les réponses
  système intégrées répondent (et elles le disent).
- Pas de streaming token par token : réponse complète avec indicateur
  d'attente (une génération locale lente peut prendre du temps,
  timeout 120 s).
- CSP avec `'unsafe-inline'` pour script/style (voir compromis
  ci-dessus) ; pas de HTTPS intégré (usage local, reverse-proxy TLS
  si exposition) ; pas de QR code TOTP ; recherche LIKE simple ;
  sauvegarde manuelle ; mécanismes OVERDRIVE toujours À VÉRIFIER ;
  noms des six départements toujours à retrouver.
