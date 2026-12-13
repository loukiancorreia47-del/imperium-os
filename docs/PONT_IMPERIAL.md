# Pont Impérial — format d'échange `imperium-pont/1`

Le Pont Impérial synchronise IMPERIUM OS (le site, sur le PC de Sa Majesté)
et l'Ordinateur Impérial externe (7874, Muse) pour qu'**une même question
posée des deux côtés repose sur les mêmes informations** — la formulation
peut différer, les faits non.

## Principe

- Un **dossier d'échange** configurable (page Pont Impérial, par défaut un
  dossier `pont/` à côté de la base de données).
- Le site y écrit des exports `imperium-export-AAAAMMJJ-HHMMSS.json` et y
  lit les fichiers `*.json` déposés par l'extérieur.
- Aucun envoi réseau automatique : le dossier peut être synchronisé par
  l'outil de votre choix (clé USB, dossier partagé, Drive…) — le Pont ne
  fait que lire et écrire des fichiers locaux.
- Chaque échange est journalisé (page Pont + audit). Les conflits sont
  **présentés pour arbitrage impérial**, jamais tranchés en silence.

## Format JSON (tel qu'implémenté)

```json
{
  "format": "imperium-pont/1",
  "version": "5.0.0",
  "exported_at": "2026-12-13T00:30:00+00:00",
  "exported_by": "empereur",
  "decisions":  [{"title": "...", "decision_date": "2026-12-12",
                  "body": "...", "status": "VALIDÉ", "author": "..."}],
  "documents":  [{"title": "...", "category": "10 — Rapports",
                  "status": "ARCHIVÉ", "content": "..."}],
  "personnel":  [{"name": "...", "function": "...", "rank": "...",
                  "status": "Actif", "notes": "..."}],
  "departments":[{"position": 1, "name": "...", "director": "...",
                  "description": "...", "status": "..."}],
  "tasks":      [{"title": "...", "category": "...", "due_at": "...",
                  "priority": "...", "status": "...", "notes": "..."}],
  "notes":      [{"title": "...", "body": "...", "category": "..."}],
  "journal":    [{"day": "2026-12-13", "title": "...", "body": "..."}],
  "reigns":     [{"number": 150, "name": "...", "facts": "...",
                  "status": "VALIDÉ"}],
  "audit_recent":[{"created_at": "...", "actor_username": "...",
                   "event": "...", "details": "..."}],
  "hash": "<sha256 hexadécimal>",
  "signature": "<hmac-sha256 hexadécimal>"
}
```

Toutes les sections sont optionnelles à l'import sauf `format`, `hash`
et `signature`. Les documents de la catégorie confidentielle (11) ne sont
**jamais** exportés, et leurs traces sont retirées de `audit_recent`.

## Empreinte et signature (V5)

- JSON canonique : le payload **sans** les champs `hash` et `signature`,
  clés triées, `ensure_ascii=false`, encodage UTF-8.
- `hash` = SHA-256 du JSON canonique (intégrité).
- `signature` = HMAC-SHA256 du même JSON canonique, avec la **clé
  partagée du Pont** : générée localement par le site, visible sur la page
  Pont Impérial, à transmettre **une fois** à l'Ordinateur Impérial
  externe par Sa Majesté.
- À l'import, empreinte ou signature absente ou invalide = **refus**
  explicite. Un tiers écrivant dans le dossier synchronisé ne peut donc
  pas injecter de contenu sans la clé.

Exemple de signature côté externe (Python) :

```python
import hashlib, hmac, json
check = {k: v for k, v in payload.items() if k not in ("hash", "signature")}
canonical = json.dumps(check, ensure_ascii=False, sort_keys=True)
payload["hash"] = hashlib.sha256(canonical.encode()).hexdigest()
payload["signature"] = hmac.new(CLE_DU_PONT.encode(), canonical.encode(),
                                hashlib.sha256).hexdigest()
```

## Règles d'import

- **Ajouts** : décisions, documents, tâches, notes et journal absents sont
  ajoutés (500 entrées maximum par section et par fichier).
- **Doublons** : même titre et même contenu = ignoré, compté.
- **Conflits** : même titre, contenu différent = conflit créé, **aucun
  écrasement**. Sa Majesté arbitre dans la page Pont.
- Personnel, départements, règnes et audit sont exportés à titre
  d'information et ne sont pas réimportés : le site reste la source de
  vérité pour ces registres.
- Statuts importés limités à VALIDÉ / EN COURS / PROPOSÉ / À VÉRIFIER /
  ARCHIVÉ ; toute autre valeur devient PROPOSÉ.

## Procédure côté Ordinateur Impérial externe (Muse)

1. Lire le dernier `imperium-export-*.json` du dossier d'échange.
2. Répondre à Sa Majesté en citant ces entrées (source, date, statut).
3. Pour transmettre un rapport ou une décision préparée à l'extérieur,
   déposer un JSON au même format, signé avec la clé du Pont, dans le
   dossier ; Sa Majesté l'importe depuis la page Pont en un clic.
4. Ne jamais inventer un statut VALIDÉ : une proposition externe arrive en
   PROPOSÉ ou À VÉRIFIER, l'arbitrage appartient à Sa Majesté.

## Limites honnêtes

- Le Pont ne synchronise rien tout seul : pas de démon, pas de cloud.
  L'import/export est un geste explicite, journalisé.
- La signature garantit l'authenticité de l'émetteur possédant la clé,
  pas le chiffrement du contenu : le dossier d'échange doit rester un
  espace de confiance.
