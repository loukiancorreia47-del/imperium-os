# API impériale — IMPERIUM OS v2.5

API REST JSON locale, pensée pour NOVA OS et les outils de Sa Majesté.
Les clés sont créées et révoquées par l'EMPEREUR dans la page **Clés API**
du site ; seule leur empreinte (SHA-256) est conservée, la clé en clair
n'est affichée qu'une fois, à la création.

## Authentification

```http
Authorization: Bearer imp_xxxxxxxxxxxxxxxxxxxxxxxx
```

- Scopes par clé : `read`, `write:decisions`, `write:personnel`.
- Limite de débit : **60 requêtes/minute/clé** (réponse `429` au-delà).
- Clé invalide, révoquée ou scope insuffisant : `403` avec `{"error": "…"}`.
- Chaque appel est audité (nom de la clé, endpoint, scope — jamais la clé).

## Endpoints

### Lecture (scope `read`)

| Méthode | Chemin | Réponse |
|---------|--------|---------|
| GET | `/api/v1/etat` | Version, compteurs, alertes, événements récents |
| GET | `/api/v1/departements` | Les six départements et leur effectif |
| GET | `/api/v1/decisions` | Registre des décisions |
| GET | `/api/v1/personnel` | Fiches du personnel impérial |

```bash
curl -H "Authorization: Bearer imp_..." http://127.0.0.1:8787/api/v1/etat
```

### Écriture limitée

| Méthode | Chemin | Scope | Corps JSON |
|---------|--------|-------|------------|
| POST | `/api/v1/decisions` | `write:decisions` | `title` (requis), `body`, `status` (`VALIDÉ`/`EN COURS`/`PROPOSÉ`/`À VÉRIFIER`/`ARCHIVÉ`), `author`, `decision_date` |
| POST | `/api/v1/personnel` | `write:personnel` | `name` (requis), `rank`, `function`, `department_id`, `status`, `notes` |

```bash
curl -X POST -H "Authorization: Bearer imp_..." \
     -H "Content-Type: application/json" \
     -d '{"title":"Décision via NOVA OS","body":"Texte","status":"PROPOSÉ"}' \
     http://127.0.0.1:8787/api/v1/decisions
```

Réponse `201` avec l'objet créé ; `400` si les données sont invalides
(mêmes règles métier que l'interface : un seul Grand Chancelier actif,
statuts contrôlés, etc.).

## Limites

- Écriture limitée aux décisions et au personnel ; ni suppression, ni
  comptes, ni coffre-fort, ni paramètres via l'API.
- Pas de pagination (registres locaux, volumes modestes).
- L'API écoute sur la même adresse que le site (locale par défaut) :
  ne pas exposer IMPERIUM OS sur Internet sans reverse-proxy TLS.
