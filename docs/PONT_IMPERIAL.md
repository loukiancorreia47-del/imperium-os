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

## Format JSON

```json
{
  "format": "imperium-pont/1",
  "version": "3.0.0",
  "exported_at": "2026-12-13T00:30:00+00:00",
  "source": "IMPERIUM OS (site local)",
  "decisions":  [{"title": "...", "body": "...", "status": "VALIDÉ",
                  "decided_at": "...", "updated_at": "..."}],
  "documents":  [{"title": "...", "category": "10-rapports",
                  "content": "...", "status": "ARCHIVÉ",
                  "created_at": "..."}],
  "personnel":  [{"display_name": "...", "title": "...", "status": "..."}],
  "departments":[{"name": "...", "status": "..."}],
  "tasks":      [{"title": "...", "category": "...", "due_at": "...",
                  "priority": "...", "status": "...", "notes": "..."}],
  "notes":      [{"title": "...", "body": "...", "category": "..."}],
  "journal":    [{"day": "2026-12-13", "title": "...", "body": "..."}],
  "reigns":     [{"number": 150, "name": "...", "status": "VALIDÉ"}],
  "audit_recent":[{"created_at": "...", "action": "...", "summary": "..."}],
  "sha256": "<empreinte hexadécimale>"
}
```

Toutes les sections sont optionnelles à l'import sauf `format`.
Les documents de la catégorie confidentielle (11) ne sont **jamais**
exportés.

## Empreinte (intégrité)

`sha256` = SHA-256 du JSON canonique du payload **sans** le champ `sha256`
lui-même : clés triées, séparateurs compacts `(",", ":")`, encodage UTF-8,
`ensure_ascii=false`. À l'import, si l'empreinte est présente et ne
correspond pas, le fichier est **refusé** (altéré ou tronqué).

## Règles d'import

- **Ajouts** : décisions, documents, tâches, notes et journal absents sont
  ajoutés (documents dédoublonnés par empreinte de contenu).
- **Doublons** : même titre et même contenu = ignoré, compté.
- **Conflits** : même titre, contenu différent = conflit créé, **aucun
  écrasement**. Sa Majesté arbitre dans la page Pont (garder la version du
  site ou celle du Pont) ; l'arbitrage est consigné en note sourcée, les
  registres d'origine ne sont pas réécrits en silence.
- Personnel, départements, règnes et audit sont exportés à titre
  d'information (lecture externe) et ne sont pas réimportés : le site reste
  la source de vérité pour ces registres.

## Procédure côté Ordinateur Impérial externe (Muse)

1. Lire le dernier `imperium-export-*.json` du dossier d'échange.
2. Répondre à Sa Majesté en citant ces entrées (source, date, statut).
3. Pour transmettre un rapport ou une décision préparée à l'extérieur,
   déposer un JSON au même format (sections voulues + empreinte) dans le
   dossier ; Sa Majesté l'importe depuis la page Pont en un clic.
4. Ne jamais inventer un statut VALIDÉ : une proposition externe arrive en
   PROPOSÉ ou À VÉRIFIER, l'arbitrage appartient à Sa Majesté.

## Limites honnêtes

- Le Pont ne synchronise rien tout seul : pas de démon, pas de cloud.
  L'import/export est un geste explicite, journalisé.
- L'empreinte garantit l'intégrité, pas l'authenticité (pas de signature
  cryptographique d'identité en v3.0).
