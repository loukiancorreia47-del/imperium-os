# IMPERIUM OS — Dépannage (V6.5)

Pour Sa Majesté. Symptôme → cause probable → remède, dans l'ordre où les
problèmes arrivent vraiment. Règle d'or : **avant toute réparation,
copiez le dossier `data\`** (votre base entière) en lieu sûr. Ne
supprimez jamais `data\imperium.db` pour « repartir propre » sans copie :
c'est tout l'Empire.

Premier réflexe dans le site : **Diagnostic et machine** (`/system30`)
affiche l'état réel et les remèdes, y compris la vraie erreur Ollama.
**Qualité et intégrité** (`/quality`) contrôle la base et répare sans
supprimer de données métier. L'aide intégrée `/aide` cherche par mot-clé.

## 1. Installation et démarrage (Windows)

| Symptôme | Cause probable | Remède |
|---|---|---|
| « Python introuvable » | Python absent ou PATH non coché | Réinstallez Python depuis python.org en cochant **Add python.exe to PATH**, relancez `INSTALLER.bat` |
| Python trop vieux | Version < 3.10 | Installez Python 3.10+ (3.12 recommandé), relancez l'installeur |
| Rien ne se passe au double-clic | Lancement depuis l'intérieur du ZIP | Extrayez le ZIP dans un dossier propre, lancez depuis là |
| La page ne s'ouvre pas | Fenêtre noire fermée, ou serveur arrêté | Relancez `DEMARRER_IMPERIUM_OS.bat` et laissez la fenêtre ouverte |
| « Démarrage impossible … port déjà utilisé » | Une autre instance tourne sur 8787 | Fermez l'autre fenêtre IMPERIUM OS, ou démarrez sur un autre port : `python -m imperium_os --port 9000` puis <http://127.0.0.1:9000/> |
| Écran « Fonder l'Empire » alors que vous aviez un compte | Nouveau dossier sans votre `data\` | Arrêtez, copiez votre ancien dossier `data\` dans le nouveau, relancez. La migration est automatique |
| Antivirus / pare-feu Windows bloque | Python inconnu du pare-feu | Autorisez Python sur le **réseau privé** uniquement si vous utilisez le téléphone ; en local seul (127.0.0.1), aucune autorisation réseau n'est nécessaire |
| Raccourci bureau cassé | Dossier déplacé après installation | Relancez `INSTALLER.bat` depuis le nouveau dossier |

Démarrage manuel, pour voir les erreurs en clair (PowerShell, dans le
dossier du projet) :

```powershell
$env:PYTHONPATH = "src"; python -m imperium_os
```

La fenêtre affiche la version, l'intégrité de la base et l'adresse.
« POINTS À VÉRIFIER » → ouvrez Qualité et intégrité avant tout le reste.

## 2. Connexion, compte, 2FA

| Symptôme | Cause | Remède |
|---|---|---|
| « Trop de tentatives » | 5 échecs / 15 min (mot de passe ou TOTP) | Patientez, puis réessayez calmement ; c'est l'anti-force-brute |
| Code TOTP toujours refusé | Horloge du téléphone décalée, ou mauvais compte dans l'application | Réglez l'heure automatique du téléphone ; vérifiez l'entrée IMPERIUM OS |
| Téléphone perdu, 2FA active | — | Utilisez un **code de secours** (usage unique), puis réactivez la 2FA dans Mon compte |
| Mot de passe EMPEREUR oublié, pas de codes de secours | — | Aucune porte dérobée n'existe, par conception. Restaurer une ancienne sauvegarde de `data\` où vous connaissiez le mot de passe est la seule voie |
| Redirection forcée vers Mon compte | Mot de passe temporaire à changer | Changez-le : c'est voulu après création/réinitialisation |
| « Accès refusé » sur un module | Permission du rôle | Normal pour un AGENT sur renseignement, comptes, paramètres… L'EMPEREUR ajuste les rôles dans Comptes |
| Mode siège affiché | Siège activé par l'EMPEREUR | Seul l'EMPEREUR entre ; il lève le siège dans Sécurité d'État |

## 3. Chat 7874 et Ollama

| Symptôme | Cause probable | Remède |
|---|---|---|
| « Liaison indisponible » / réponse « sans IA » | Ollama arrêté | Lancez Ollama ; vérifiez `ollama list` dans un terminal |
| Modèle introuvable | Nom inexact : `qwen2.5` au lieu de `qwen2.5:7b` | Paramètres : modèle **exactement** comme dans `ollama list`, suffixe compris |
| Délai dépassé sur longue réponse | Délai trop court ou modèle lent | Paramètres : délai **300 s** ; modèle plus petit si la machine peine |
| Première réponse très lente, suite normale | Chargement du modèle en mémoire | Normal ; pré-chauffage à l'ouverture du chat + maintien 30 min |
| Réponse coupée / erreur en plein flux | Ollama relancé ou saturé pendant la génération | Reposez la question ; la cause exacte s'affiche dans le chat (EMPEREUR) et le Diagnostic |
| Adresse refusée dans Paramètres | URL non locale | La liaison Ollama est **locale uniquement** : `http://127.0.0.1:11434`. C'est une protection, pas un bug |
| File des Gardiens bloquée « Prête » | Ollama injoignable ou modèle absent | Même remède que le chat ; en attendant, aucune exécution n'est prétendue |
| Vision/traduction indisponible (Atelier) | Aucun modèle adapté installé | Installez le modèle dans Ollama ; l'atelier le dit au lieu d'inventer |

Vérification express hors site : `ollama list` doit montrer le modèle
configuré, et Ollama doit écouter sur `127.0.0.1:11434`.

## 4. Pont Impérial

| Symptôme | Cause | Remède |
|---|---|---|
| Import refusé, signature invalide | Fichier modifié, ou signé avec une autre clé | Re-exportez depuis la source ; la clé partagée se consulte sur la page Pont Impérial |
| Aucun fichier importé | Mauvais dossier d'échange | Vérifiez le dossier configuré sur la page Pont (défaut `pont/` à côté de la base) et que les `*.json` y sont bien déposés |
| Conflits présentés | Même élément modifié des deux côtés | Arbitrez un par un sur la page Pont ; rien n'est tranché en silence |
| Élément confidentiel absent de l'export | Exclusion voulue | Le confidentiel ne part jamais dans le Pont |
| Dossier synchronisé par Drive/USB en retard | Synchronisation externe lente | Attendez la fin de synchro avant d'importer ; le Pont ne fait que lire/écrire des fichiers locaux |

## 5. Mise à jour

| Symptôme | Cause | Remède |
|---|---|---|
| Paquet refusé, signature/empreinte invalide | ZIP altéré ou manifeste ne correspondant pas | Ne forcez jamais : re-téléchargez le paquet. Une signature présente mais invalide est **toujours** refusée |
| Paquet non signé refusé | Politique **stricte** active | Le ZIP GitHub n'est pas signé : basculez en politique permissive (accepté avec avertissement journalisé) ou fournissez un paquet signé |
| Rétrogradation refusée | Version du paquet ≤ version installée | Voulu ; installez une version plus récente |
| Après mise à jour, écran de fondation | `data\` non recopié dans le nouveau dossier | Arrêtez, copiez l'ancien `data\`, relancez (migration automatique, sans perte) |
| Doute après mise à jour | — | Gardez l'ancien dossier intact tant que tout n'est pas vérifié ; votre copie de `data\` permet de revenir en arrière |

## 6. Sauvegarde et restauration

| Situation | Remède |
|---|---|
| Sauvegarde manuelle immédiate | Copiez le dossier `data\` (serveur arrêté de préférence), ou export depuis Système / Diagnostic |
| Sauvegarde quotidienne | À activer dans Diagnostic et machine (rétention 30) |
| Restaurer | Restauration guidée dans Diagnostic ; le fichier est validé **avant** bascule au démarrage, l'ancienne base est conservée à côté (`imperium-avant-restauration-….db`) |
| Restauration refusée au démarrage | Sauvegarde corrompue ou d'une version future : le démarrage n'est pas bloqué, l'ancienne base reste en place ; choisissez une autre sauvegarde |
| Base « POINTS À VÉRIFIER » | Qualité et intégrité : contrôle détaillé, réparations sûres journalisées, aucune donnée métier supprimée |
| Disque plein | Les sauvegardes (rétention 30) et les fichiers V5.5 (quota par compte) vivent dans/à côté de `data\` ; archivez les vieilles sauvegardes ailleurs |

Ne partagez jamais `data\` : comptes hachés, archives et secrets de
coffre chiffrés y vivent. La sauvegarde **chiffrée exportable** est faite
pour sortir du PC.

## 7. Ports, réseau, téléphone, HTTPS

| Symptôme | Cause | Remède |
|---|---|---|
| QR téléphone injoignable | Écoute locale uniquement (défaut) | `--host 0.0.0.0` **chez vous uniquement**, puis l'adresse du PC sur le réseau domestique. Jamais sur Wi-Fi public |
| Avertissement HTTP clair au démarrage | Écoute hors loopback sans certificat | Activez HTTPS local (ci-dessous) ou restez en local |
| « Connexion non privée » (HTTPS) | Certificat auto-signé non importé | Normal : acceptez, ou importez le **certificat** (jamais la clé) dans le magasin de confiance Windows/navigateur |
| HTTPS refusé au démarrage | Paire certificat/clé invalide ou expirée | `python -m imperium_os --check-tls --cert data/imperium-cert.pem --key data/imperium-key.pem`, puis régénérez si besoin : `--make-cert data` (`--force` pour écraser) |
| `--cert` sans `--key` (ou l'inverse) | Paire incomplète | Fournissez les deux ensemble |
| Port invalide | Hors 1–65535, ou `IMPERIUM_PORT` non numérique | Corrigez `--port` / la variable d'environnement |
| Page blanche / 500 | Erreur serveur consignée | Rechargez ; si ça persiste, notez la page et l'heure, vérifiez Diagnostic et le journal d'audit. La page d'erreur 500 est propre, sans fuite technique |

HTTPS local, pas à pas :

```powershell
$env:PYTHONPATH = "src"
python -m imperium_os --make-cert data
python -m imperium_os --check-tls --cert data/imperium-cert.pem --key data/imperium-key.pem
python -m imperium_os --cert data/imperium-cert.pem --key data/imperium-key.pem
```

Puis <https://localhost:8787/>. La clé privée ne quitte jamais cette
machine : ni Git, ni Pont, ni sauvegarde partagée.

## 8. Modules V5 / V5.5

| Symptôme | Cause | Remède |
|---|---|---|
| Fichier refusé (V5.5) | Type non accepté, signature incohérente, > 5 Mio, quota 25 Mio / 200 fichiers atteint | Types : txt, md, csv, json, pdf, png, jpg, gif, svg, zip. Libérez du quota ou réduisez le fichier |
| Thème refusé | Contraste texte/fond < 4,5 (WCAG AA) | Le message donne le ratio obtenu ; éclaircissez le texte ou foncez le fond |
| Document Markdown « bizarre » | HTML brut affiché tel quel | Voulu : sous-ensemble sûr (`#`, `-`, `**gras**`, liens https). Le HTML n'est jamais interprété |
| Import universel partiel | Éléments invalides ignorés et comptés | Lisez le compte rendu d'import ; corrigez les éléments rejetés, réimportez |
| PDF sans accents parfaits | Helvetica/latin-1 | Limite connue du générateur stdlib ; le contenu reste lisible |
| Recherche plein texte en « repli » | FTS5 absent du SQLite local | Repli borné affiché, résultats corrects mais plus lents ; rien à faire |
| Webhook sans effet | Adresse injoignable ou signature rejetée côté receveur | Bouton de test du module ; vérifiez l'adresse (que vous contrôlez) et le secret HMAC |
| Règle/automatisation muette | Anti-doublon journalier, ou condition non remplie | Même alerte = une fois par jour à données égales ; vérifiez les mesures réelles (tâches échues, non-lus…) |

## 8 bis. V6.5, 3D et audit de sécurité

| Symptôme | Cause | Remède |
|---|---|---|
| Recherche sémantique en « repli lexical » | Ollama arrêté ou modèle d'embeddings absent | `ollama pull nomic-embed-text`, vérifiez Ollama, relancez la recherche ; le repli reste utilisable en attendant |
| Récurrence non créée à la date prévue | Génération manuelle (aucun ordonnanceur de fond) | `/v65/recurrences` → « Générer les occurrences dues » ; idempotent, aucun doublon |
| Suggestion 7874 surprenante | Donnée source ancienne ou en retard | Lisez la source et la date sur la carte ; corrigez l'élément dans son module |
| 3D noire ou figée | WebGL absent/désactivé dans le navigateur | Le repli 2D et l'alternative texte donnent les mêmes informations ; essayez un navigateur à jour, accélération matérielle activée |
| Score d'audit bas / « non vérifié » | Constats réels, ou contexte non mesurable (bind/TLS) | `/securite` : suivez le remède de chaque constat ; « non vérifié » n'est pas un échec mais une absence de mesure |
| Thème saisonnier absent du menu | Ancienne version du site | Mettez à jour ; Solstice et Anniversaire du règne se choisissent dans Mon compte, jamais automatiquement |

## 9. Coffre-fort

| Symptôme | Remède |
|---|---|
| Coffre bloqué | 5 mauvais mots de passe : patientez, puis réessayez avec le bon |
| Mot de passe du coffre oublié | Contenu perdu, aucune récupération — par conception. Le reste du site n'est pas affecté |

## 10. Quand rien ne marche

1. Copiez `data\` en lieu sûr (toujours, d'abord).
2. Démarrez en manuel (section 1) et lisez le message exact.
3. Dans le site : Diagnostic et machine, puis Qualité et intégrité.
4. Notez : version affichée, page concernée, message exact, heure.
   C'est ce qu'il faut à 7874 pour trancher sans deviner.
5. En dernier recours : nouveau dossier propre + votre copie de `data\`
   + `INSTALLER.bat`. Vos données suivent, le code repart neuf.
