# IMPERIUM OS v3.0.0 — Architecture et limites honnêtes

Ordre de Sa Majesté Impériale, 2026-12-13 après minuit : la V3 maximale,
tout, sans exception, y compris des fonctionnalités non demandées.
Python bibliothèque standard uniquement, SQLite local, aucune ressource
externe, migration automatique v2.5 → v3.0 (schéma base v5) sans perte.

## Cœur : mémoire unifiée et Pont Impérial

- **Base de connaissance impériale unique** (`empire30.knowledge_*`) :
  index cherchable sur décisions, archives (hors confidentiel selon
  permission), personnel, départements, chronologie documentée, tâches,
  notes, chronique, Constitution, renseignement. Chaque entrée : source,
  date, statut, lien.
- **Chat 7874 sourcé** : les entrées pertinentes sont injectées dans le
  prompt du modèle local avec consigne de citer et de ne rien inventer ;
  les sources utilisées sont affichées sous la réponse. Même question ici
  et sur le site = mêmes informations (formulation libre).
- **Contradictions** : même sujet, statuts divergents → signalées dans la
  recherche et le contexte, jamais tranchées en silence.
- **Pont Impérial** : export/import JSON haché bidirectionnel, conflits
  arbitrés par Sa Majesté. Format : `docs/PONT_IMPERIAL.md`.
- **Chronique du règne** : journal quotidien généré depuis l'audit.

## Gardiens, Conseil, actions préparées

- Six bureaux G-001..G-006, missions assignables ; exécution par le modèle
  local Ollama si disponible, sinon mission **en attente étiquetée**
  (aucun résultat simulé). Salle du Conseil : avis des six domaines,
  synthèse 7874, décision impériale au registre.
- **7874 agit, après validation** : le chat détecte les demandes d'action
  (décision, tâche, rappel, note, vote, décret, archive) et prépare une
  action ; rien n'est exécuté avant validation impériale en un clic.
  Audit complet, rejet possible.

## Utile au quotidien

- Mise à jour en un clic depuis GitHub (vérification, ZIP, sauvegarde
  préalable, jamais d'écrasement de `data/`, redémarrage manuel annoncé).
  Dépôt privé sans accès = échec clair, installation intacte.
- Sauvegarde quotidienne automatique (rétention 30), restauration guidée
  appliquée au redémarrage, sauvegarde chiffrée exportable (aucun envoi
  cloud automatique).
- Diagnostic intégré (Ollama, modèle, base, Pont, machine) avec remèdes
  et **dernière erreur Ollama réelle**.
- Installation de modèle Ollama depuis le site (liste proposée dont
  `qwen2.5:7b`), import en masse classé/dédoublonné, corbeille, versions
  de documents, annulation des dernières actions.
- Bureau de l'Empereur (tâches, échéances, relances), notes + dictée
  vocale navigateur, boîte de réception (photo/PDF/texte/lien, extraction
  PDF texte stdlib quand le PDF contient du texte, résumé modèle local ou
  extractif étiqueté, échéances détectées), presse-papier et fichiers
  partagés PC ↔ téléphone avec QR code SVG généré localement, résumés,
  modèle par tâche (rapide/rédaction/vision), lanceur Windows
  `DEMARRER_IMPERIUM_OS.bat`.

## Empire gouverné

Carte territoriale (capitale « à définir », rien d'inventé), économie
impériale (comptes, écritures, graphique SVG), unités et ordres,
renseignement (dossier Salazar/MRI pré-rempli **À VÉRIFIER**, source
unique : le Chandelier), Constitution vivante 22 articles (article 2
révisé par l'arbitrage du 2026-12-12, affiché comme révision ;
amendements proposés/adoptés/rejetés versionnés), simulateur de crise,
événements et citoyens (Alexandre, Thomas, Elias, Victoria, Gabriel) —
**SIMULATION étiquetée**, météo de la capitale en saisie manuelle honnête
(aucune fausse donnée), anniversaires depuis la chronologie documentée.

## Machine, accès, présence

- NOVA OS intégré (modèles Ollama, état, files des Gardiens),
  surveillance PC stdlib (plateforme, CPU, charge si exposée, RAM si
  exposée, disque ; GPU non exposé par la stdlib, dit comme tel),
  télécommande téléphone + QR, WebAuthn réel best-effort (attestation
  `none`, ES256 ; enregistrement dans Sécurité d'État, bouton biométrique
  sur la page de connexion ; navigateur/contexte incompatible = état
  honnête et repli mot de passe/2FA — aucune biométrie simulée).
- Vision par modèle Ollama vision si installé, sinon indisponible
  étiqueté ; affiches/blasons SVG procéduraux réels (pas de fausse IA),
  génération d'images par API locale optionnelle détectée seulement ;
  mode trône plein écran, réveil vocal « 7874 » (Web Speech, limites
  navigateur affichées), ambiance WebAudio locale, thèmes dynamiques,
  signature impériale canvas apposable, traducteur par modèle local.
- Sécurité d'État : tentatives d'intrusion journalisées/cartographiées
  par IP, mode siège (verrouillage EMPEREUR, sessions non-EMPEREUR
  coupées), double validation des actes graves (phrase renforcée + code
  2FA si activé).

## Correctif retour terrain chat v2.5 (prioritaire)

Symptôme : sonde `/api/tags` OK, modèle présent, `ollama run qwen2.5:7b`
répond en terminal, mais chaque envoi sur le site finissait en
« indisponible » après une longue attente. Signature compatible avec un
timeout de génération (premier chargement VRAM + génération lente sur
RTX 2060, contexte injecté lourd, `keep_alive` absent donc rechargement).
Cause non prouvée sans les journaux du PC ; la v3.0 couvre les cas :

- timeout de génération **300 s par défaut, configurable** (30–1800 s,
  Paramètres) ; aucun timeout côté serveur HTTP ni dans le `fetch` du
  navigateur (vérifié : `ThreadingHTTPServer` sans timeout de socket) ;
- `keep_alive: 30m` sur chaque appel : le modèle reste en VRAM ;
- **pré-chauffage à l'ouverture du chat** (appel léger `/api/generate`)
  avec indicateur « chargement du modèle », puis « modèle chargé (X s) » ;
- indicateur d'attente avec **temps écoulé** pendant la génération ;
- contexte injecté allégé (base de connaissance bornée, `num_ctx` 8192) ;
- **vraie cause affichée** : code HTTP + message d'Ollama (404 = nom de
  modèle, 500 = mémoire/interne, timeout = chargement) dans la réponse
  EMPEREUR, l'audit et le Diagnostic. Tests avec faux Ollama 404/500/
  lenteur : `tests/test_v3.py::TestOllamaFieldFailure`.

## Limites assumées

- QR codes : versions 1 à 10, niveau M (213 octets max) — suffisant pour
  les URL locales ; au-delà, erreur explicite.
- PDF scannés (images) : pas d'OCR en stdlib, étiqueté comme tel.
- Météo, images IA, vision, traduction : dépendent de services/modèles
  locaux optionnels ; replis honnêtes, jamais de faux.
- WebAuthn : attestation `none` et ES256 uniquement ; selon le
  navigateur, un contexte sécurisé (HTTPS ou localhost) peut être exigé.
- Mise à jour GitHub : dépôt public ou accès déjà accordé ; redémarrage
  manuel après application.
