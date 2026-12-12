# IMPERIUM OS v0.1 — Architecture et choix réels

> Livrée localement le 2026-12-12 sur ordre de Sa Majesté Impériale :
> « coder, comme tu penses le site, faut juste que ça soit badass à la fin,
> c'est un site Web pour le moment, Python ».

## Choix technique réel

La proposition initiale (`CHOIX_TECHNIQUE_PROPOSE.md` : FastAPI + Argon2) n'a pas été
retenue pour la v0.1. Choix fait : **Python, bibliothèque standard uniquement**,
pour que le site tourne partout sans aucune installation (y compris sur le PC
Windows 11 Pro de Sa Majesté, avec un simple Python).

| Besoin | Réalisation v0.1 |
|---|---|
| Serveur web | `http.server.ThreadingHTTPServer` |
| Base de données | SQLite via `sqlite3`, fichier local `data/imperium.db` |
| Hachage mots de passe | PBKDF2-HMAC-SHA256, sel aléatoire 16 octets, 600 000 itérations (`hashlib`) |
| Sessions | Jeton aléatoire 32 octets (`secrets`), seul son SHA-256 est stocké ; cookie `HttpOnly; SameSite=Lax`, expiration 12 h |
| CSRF | Double soumission : cookie + champ caché, comparaison en temps constant, rotation à la connexion |
| Interface | HTML/CSS intégré au code, aucune ressource externe, responsive, français |
| Tests | `unittest`, 20 tests (unitaires + intégration HTTP) |

## Structure

```
src/imperium_os/
  __init__.py    version
  __main__.py    point d'entrée CLI (--host/--port/--db)
  security.py    hachage, jetons, validation
  db.py          schéma SQLite, audit
  identity.py    IMPERIAL IDENTITY : comptes, rôles, permissions, sessions
  views.py       pages HTML + CSS impérial
  web.py         routes HTTP, cookies, CSRF, en-têtes de sécurité
tests/
  test_identity.py
  test_web.py
```

Séparation des responsabilités : `identity.py` ne connaît pas HTTP ;
`web.py` ne connaît pas SQL ; `views.py` échappe systématiquement le HTML.

## Rôles et permissions minimales

| Permission | EMPEREUR | ADMINISTRATEUR | AGENT |
|---|:-:|:-:|:-:|
| `dashboard.view` | ✔ | ✔ | ✔ |
| `users.view` | ✔ | ✔ | — |
| `users.create` | ✔ | — | — |
| `users.revoke` | ✔ | — | — |
| `audit.view` | ✔ | ✔ | — |
| `system.view` (NOVA CORE) | ✔ | ✔ | — |

Règles : un seul compte EMPEREUR (créé à l'initialisation, jamais par la suite) ;
l'EMPEREUR ne peut ni se révoquer ni être révoqué ; la révocation supprime
immédiatement toutes les sessions du compte.

## Sécurité

- Aucun mot de passe par défaut : premier lancement = création guidée de l'EMPEREUR.
- Messages d'erreur de connexion génériques (ne révèlent ni existence ni désactivation).
- Limitation : 5 échecs par identifiant + IP en 15 minutes → blocage temporaire, audité.
- Requêtes SQL paramétrées partout ; échappement HTML systématique (`html.escape`).
- En-têtes : CSP restrictive (`default-src 'none'`), `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`.
- Écoute par défaut sur `127.0.0.1` uniquement (local prioritaire).

## Journal d'audit

Événements : `empereur.cree`, `compte.cree`, `compte.revoque`, `compte.reactive`,
`connexion.reussie`, `connexion.echec`, `connexion.bloquee`, `deconnexion`.
Chaque événement : date UTC, acteur, détail, IP.

## Limites connues v0.1

- Pas de HTTPS intégré : prévu pour un usage local ; exposer au-delà de la machine
  exigera un reverse-proxy TLS ou un certificat.
- Pas de réinitialisation de mot de passe ni de double authentification (à venir).
- NOVA CORE embryonnaire : état et événements seulement, pas encore de configuration
  ni de gestion de modules.
- Interface rendue côté serveur, sans JavaScript : volontaire (robustesse, CSP stricte).
- Sauvegardes : copier `data/imperium.db` ; automatisation à venir.
