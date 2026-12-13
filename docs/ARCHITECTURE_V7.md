# IMPERIUM OS V7.0 — autonomie et finition produit

Nuit du 2026-12-13, boucles en boucle sur ordre impérial (ne pas
s'arrêter avant 8 h). Python bibliothèque standard uniquement,
SQLite locale, aucune ressource externe. Migration V6.5 → V7.0
(schéma v10 additif, tables `v70_*`) automatique sans perte.

## Autonomie `/v70` (`empire70.py`, `views70.py`, `web70.py`, `scheduler.py`)

- **Ordonnanceur de fond** : fil daemon propre, arrêt propre,
  idempotence par créneau en base (UNIQUE job+créneau, jamais
  rejoué après redémarrage), un seul propriétaire actif par base,
  jobs réels : récurrences et rappels V6.5, rapports programmés,
  règles avancées, quotas. Démarré/arrêté avec le serveur.
- **Règles avancées** : ET/OU, groupes imbriqués, négation,
  14 métriques réelles, 6 actions du site, anti-boucle
  (refroidissement, plafond/jour, marqueur transactionnel), journal.
- **Rapports programmés** : 4 types × quotidien/hebdo/mensuel ×
  texte/PDF, archivés avec SHA-256, idempotents par période,
  rattrapage sans rafale, rétention.
- **Centre des automatisations** : état unifié règles V7/V5.5,
  automatisations V5, récurrences, webhooks (ni URL ni secret
  exposés), file des Gardiens, ordonnanceur, programmes.
- **Historique par utilisateur** : audit filtré, pagination,
  export CSV/JSON borné ; autrui réservé à `audit.view`.
- **Quotas et disque** : mesures réelles, seuils, alertes
  anti-doublon ; **archivage froid** EMPEREUR seul (ZIP +
  manifeste SHA-256, jamais secrets/sessions/coffre, restauration
  dans une base séparée vérifiée par `integrity_check`).
- **Recherche fédérée à facettes** : 9 sources selon permissions,
  accent-insensible, facettes type/statut/mois, confidentiel
  exclu sans permission.

Limites : recherche fédérée bornée aux 500 lignes récentes par
source ; archivage froid plafonné (20 000 lignes/table, 64 Mio,
troncature signalée) et contenant documents/audit — à stocker en
lieu sûr ; restauration froide = base de consultation séparée.

## 3D étendue (`empire3d.py`, `views3d.py`, `web3d.py`)

- Relief : **indicateur d'activité étiqueté** (pas une géographie) —
  prismes par département depuis le personnel réellement rattaché,
  compteurs globaux non ventilés, formule et valeurs brutes affichées.
- Transitions caméra interpolées (650 ms, annulables,
  `prefers-reduced-motion` respecté).
- **Visite guidée** `/3d/visite` : 7 étapes fondées sur les données
  réelles (capitale « à définir », départements « à retrouver »,
  seuls règnes VALIDÉS cités), avancement manuel.
- **Données en 3D** `/3d/donnees` : économie (soldes réels),
  maintenance (criticité réelle), activité (audit 30 jours),
  états vides honnêtes, permissions par section.
- Performance : budget 8 192 sommets, génération mesurée
  (4–30 ms par scène en base semée), repli texte si WebGL absent
  ou contexte perdu. JS non exécuté en navigateur réel.

## Sécurité (`security.py`, `web.py`, `identity.py`, `empire65.py`)

- **Nonce CSP** : `'unsafe-inline'` éliminé pour scripts et
  `<style>` (`script-src 'nonce-…' 'strict-dynamic'`,
  `script-src-attr 'none'`) ; reste `style-src-attr` (attributs
  `style="…"` ~300, risque limité au style, refonte en classes
  nécessaire pour le retirer).
- En-têtes de sécurité réémis à chaque réponse keep-alive
  (défaut réel corrigé), DoS récurrences plafonné, concurrence
  recherche sémantique bornée avec repli étiqueté.
- **Secrets TOTP scellés** (clé machine, séparation par compte,
  migration douce des hérités) ; limite : restaurer sans la clé
  machine impose codes de secours ou réinitialisation.
- Fichiers gérés en clair : évalué, chantier dédié documenté dans
  l'audit, pas de demi-chiffrement.

## Accessibilité et design (`views.py`, `guide.py`, docs)

- Contrastes **AAA 7:1 mesurés** sur les 6 thèmes (pire ratio
  7,03–7,71 après, contre 4,86–5,15 avant), cibles ≥ 44 px,
  focus renforcé, liens soulignés, mouvement réduit et couleurs
  forcées renforcés. Limites : thème personnalisé AA seulement,
  canvas/dégradés non mesurables par variables.
- Thèmes saisonniers **Solstice** et **Anniversaire du règne**,
  sélection manuelle uniquement, AAA mesuré.
- Écran mural : rotation visuelle douce des panneaux (CSS),
  chiffres tabulaires ; rotation de pages/alertes proposée non livrée.
- Guide utilisateur et dépannage V6.5/3D/sécurité, aide intégrée
  portée à 37 sujets cherchables.
