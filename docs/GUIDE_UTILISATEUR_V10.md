# IMPERIUM OS V10 — Guide utilisateur complet

Bienvenue, Votre Majesté. Ce guide explique tout, simplement :
installer le logiciel, créer votre compte, vous en servir tous les
jours pour votre vie courante comme pour l'Empire, sauvegarder,
mettre à jour et dépanner. Aucune connaissance technique requise.

## 1. Ce qu'est IMPERIUM OS

Un logiciel personnel qui tourne **sur votre PC**, dans votre
navigateur, à l'adresse `http://127.0.0.1:8787`. Vos données
restent chez vous, dans le dossier `data` du logiciel. Il réunit :

- votre **vie courante** : habitudes, routines, courses, frigo,
  factures, voiture, congés, rendez-vous, pièces détachées… ;
- votre **Empire** : décisions, archives, départements, trésor,
  cérémonies, chronologie des 150 règnes, 3D ;
- des **outils** : calculateurs de maintenance, flashcards pour le
  BTS, graphiques, horloge mondiale, mots de passe ;
- **7874**, votre Ordinateur Impérial, qui peut vous répondre via
  votre IA locale (Ollama) quand elle est lancée.

## 2. Installation (Windows)

1. Décompressez le fichier `IMPERIUM_OS_V10.0.0.zip` dans un
   dossier neuf, par exemple `C:\IMPERIUM_OS`.
2. Double-cliquez **`INSTALLER.bat`** : il vérifie Python et le
   logiciel, et affiche le nombre de nouveautés. Si Python est
   absent, installez-le depuis python.org en cochant
   « Add Python to PATH », puis relancez l'installateur.
3. Double-cliquez **`DEMARRER_IMPERIUM_OS.bat`** : une fenêtre
   noire s'ouvre (c'est le logiciel qui tourne, laissez-la
   ouverte), puis votre navigateur sur la page d'accueil.
4. Pour arrêter : fermez la fenêtre noire. Pour relancer :
   `DEMARRER_IMPERIUM_OS.bat` à nouveau.

Astuce : créez un raccourci du lanceur sur le Bureau, et mettez
`http://127.0.0.1:8787` en favori.

## 3. Créer votre compte (premier lancement)

Au tout premier lancement, le logiciel affiche l'écran de
**fondation** : c'est la création du compte **EMPEREUR**, le vôtre,
unique et souverain.

1. Choisissez un **nom d'utilisateur** (ex. `empereur`) et un
   **nom affiché** (ex. `Sa Majesté`).
2. Choisissez un **mot de passe long** (phrase de passe
   recommandée, au moins 12 caractères). Notez-le en lieu sûr :
   sans lui, personne ne peut rouvrir le compte.
3. Validez : vous êtes connecté, bienvenue dans la salle de
   contrôle.

Il n'y a **aucun mot de passe par défaut** : tant que la fondation
n'est pas faite, personne ne peut entrer.

### Sécuriser votre compte (fortement recommandé)

- **Double authentification (2FA)** : page **Mon compte** →
  activer TOTP, scannez le QR code avec votre application
  d'authentification (Google Authenticator, Microsoft
  Authenticator…), puis **conservez les codes de secours**
  affichés : ils servent si vous perdez votre téléphone.
- **Passkey / WebAuthn** : si votre appareil le propose, dans
  Mon compte également.
- Ne partagez jamais votre mot de passe ; créez plutôt des comptes
  séparés (voir ci-dessous).

### Créer d'autres comptes

Page **Comptes** (EMPEREUR et ADMINISTRATEUR) → créer un compte :

- **ADMINISTRATEUR** : gère presque tout, mais ne peut ni sceller
  la version ni exporter le manifeste final.
- **AGENT** : accès de travail et modules de vie courante, sans
  les actes de souveraineté.

Chaque compte a **ses propres données de vie courante** : vos
habitudes, frigo et factures ne sont visibles que par vous.
Un compte peut être **révoqué** à tout moment : ses sessions sont
coupées immédiatement.

### Se connecter / se déconnecter

Page de connexion : nom d'utilisateur, mot de passe, et code 2FA
si activé. La session dure 12 heures. Déconnexion dans le menu.
Mot de passe oublié : un ADMINISTRATEUR ou l'EMPEREUR peut le
réinitialiser depuis la page Comptes ; pour le compte EMPEREUR,
les codes de secours 2FA et la sauvegarde de la base sont vos
filets — d'où l'importance du §10.

## 4. Se repérer dans le logiciel

- **Menu de gauche** : toutes les sections, dont **V10 — Version
  finale** en tête.
- **Ctrl+K** : palette de recherche pour ouvrir n'importe quelle
  page en tapant son nom.
- **Raccourcis V10** (hors champs de saisie) : `a` Aujourd'hui,
  `m` Modules, `o` Outils, `g` Graphiques, `f` Flashcards,
  `c` Calendrier, `/` Recherche globale.
- **Aide intégrée** : page `/aide`, cherchable, sans quitter le
  logiciel.
- **Thèmes et effets** : page **Thèmes & préférences V10** —
  Obsidienne & or, Ivoire clair, Émeraude, Saphir, ou automatique
  jour/nuit ; taille du texte, contraste renforcé, et
  **mouvement réduit** si vous préférez couper les animations.

## 5. Votre vie courante (le cœur du quotidien)

### Page « Aujourd'hui » — votre point de départ chaque matin

Menu V10 → **Aujourd'hui**. 7874 y assemble votre journée réelle :
en retard, échéances du jour, plan de journée, habitudes et
routines à cocher, repas et rendez-vous, aliments qui périment,
factures de la semaine, demain. Le **résumé du matin** et les
**suggestions de 7874** sont générés depuis vos vraies données.
L'**ajout rapide** en haut de page permet d'ajouter un élément à
n'importe quel module sans changer de page.

### Les 44 modules

Menu V10 → **Modules vie & Empire**. Chacun fonctionne pareil :
ajouter (titre, détail, catégorie, statut, priorité, valeur,
échéance, notes), rechercher, filtrer, trier, changer de statut,
modifier, dupliquer, supprimer, exporter/importer en CSV, et voir
ses statistiques et son graphique.

Vie courante : Habitudes, Routines matin & soir, Plan de journée,
Journal, Courses, Frigo & anti-gaspi, Recettes, Planning des
repas, Maison, Plantes, Animaux, Inventaire, Outils & prêts,
Contacts, Liens web, Médiathèque, Sport, Sommeil, Hydratation,
Anniversaires & cadeaux, Voyages, Projets (kanban), Idées,
Décisions personnelles, Apprentissages, Règles de vie, Véhicule &
entretien, Rendez-vous, Administratif & échéances, Abonnements
(total mensuel calculé), Factures, Horaires de travail, Congés &
RTT, Trajets & frais kilométriques, Objectifs d'épargne,
Médicaments & ordonnances, Colis & livraisons, Événements &
comptes à rebours, Concentration, Stock de pièces détachées.

Empire : Ambassades, Trésor impérial, Distinctions & titres,
Cérémonies.

Conseils d'usage :

- Mettez une **échéance** sur tout ce qui a une date : c'est elle
  qui alimente Aujourd'hui, la semaine et le calendrier unifié.
- La **priorité** (1 à 5) trie vos listes et alimente la matrice
  d'Eisenhower (urgent/important).
- Cochez vos **habitudes** chaque jour : la série (streak) se
  calcule toute seule.
- **Frigo** : notez les dates de péremption, l'anti-gaspi vous
  prévient 3 jours avant.
- **Véhicule** : kilométrage, révisions, pneus, contrôle
  technique — tout l'historique au même endroit.

### Démarrer en cinq minutes

Page **Mise en route V10** : étapes cochées automatiquement quand
elles sont faites, et bouton **pack de démarrage** qui installe
des modèles de routines, habitudes, maison et courses dans vos
modules vides (modifiables et supprimables, aucun doublon).

### Vues d'ensemble

- **Semaine en un coup d'œil** : 7 jours, tout ce qui y tombe.
- **Calendrier unifié** : le mois entier, toutes échéances.
- **Graphiques V10** : activité 30 jours, par module, par statut,
  en courbes, barres et anneaux sur vos données réelles.
  Widgets personnalisables dans les préférences.
- **Kanban** : vos projets en colonnes À faire / En cours /
  En pause / Terminé.
- **Matrice d'Eisenhower** : urgent et important, triés pour vous.
- **Recherche globale V10** : un mot, retrouvé dans les 44 modules.
- **Rapport hebdomadaire** : fait, en retard, à venir —
  imprimable proprement avec Ctrl+P (revue du soir ou du dimanche)
  et exportable en CSV.
- **Moyennes santé** dans Aujourd'hui : sommeil, sport,
  hydratation et concentration sur 7 et 30 jours, depuis vos
  saisies.
- **Comptes à rebours** de vos prochains événements, affichés
  dans Aujourd'hui.
- **Modèles par module** : bouton « Installer les modèles » dans
  Véhicule, Pièces détachées, Administratif, Maison,
  Apprentissages et Règles de vie — sans jamais créer de doublon.
- **Mode mural** : votre journée en très grand pour un écran
  secondaire, rafraîchie toutes les 5 minutes.

## 6. Outils et calculateurs

Menu V10 → **Outils & calculateurs** :

- **MTBF / MTTR / disponibilité** : temps de fonctionnement,
  nombre de pannes, temps de réparation → fiabilité de
  l'équipement (parfait pour le BTS et l'atelier).
- **TRS / OEE** : disponibilité × performance × qualité.
- **Électricité** : loi d'Ohm, puissances monophasée et triphasée.
- **Convertisseur d'unités industrielles** : longueur, masse,
  pression (bar, psi…), énergie, puissance (ch, hp), couple,
  débit, vitesse, température.
- **Générateur de mots de passe / phrases secrètes** : générés
  sur votre PC, jamais stockés ni affichés dans un journal.
- **QR code** : encodez un texte ou une URL, scannez avec le
  téléphone.
- **Horloge mondiale**, **moniteur système réel** (mémoire,
  disque, taille de la base), **empreinte SHA-256** d'un texte.
- **Minuteur de concentration** : journalisez vos sessions de
  travail profond, elles alimentent vos graphiques.
- Chaque calcul (sauf mots de passe) rejoint l'**historique**.

## 7. Flashcards (révision espacée)

Menu V10 → **Flashcards**. Créez vos cartes par paquet
(ex. « BTS MSP » : question au recto, réponse au verso). Chaque
jour, révisez les cartes dues : « Je savais » éloigne la carte
(1, 2, 4, 7, puis 15 jours), « À revoir » la ramène au lendemain.
C'est la méthode Leitner, redoutable avant un examen.

## 8. L'Empire

- **Salle de contrôle** : état général, briefing de 7874,
  départements, flux d'événements.
- **Décisions, archives (12 catégories), personnel, départements,
  chronologie des 150 règnes, globe et scènes 3D, cérémonies,
  trésor, ambassades** : votre monde, tenu à jour par vous.
  Ce qui n'est pas documenté reste marqué À VÉRIFIER — le logiciel
  n'invente pas votre histoire.
- **Parler à 7874** : conversation avec l'Ordinateur Impérial via
  votre modèle local Ollama (réglages dans Paramètres, adresse
  habituelle `127.0.0.1:11434`). Sans Ollama lancé, 7874 le dit
  honnêtement au lieu de simuler.
- **Pont Impérial** : échange de mémoire avec votre assistant
  externe, par fichiers, sous votre contrôle.

## 9. Centre final V10 : audit, sceau, manifeste

Menu V10 → **Centre final — Le Trône achevé** :

1. **Audit de préparation** : le logiciel se contrôle lui-même
   (intégrité de la base, compte souverain unique, 2FA,
   sauvegarde récente, décisions en attente, maintenance en
   retard, disque, liaison 7874) et donne un **score sur 100**
   où chaque point perdu est nommé, avec l'action qui le répare.
2. **Sceller la version** (EMPEREUR seul, quand il ne reste aucun
   bloqueur) : un sceau daté, chaîné par empreinte au précédent.
   Toute retouche de l'historique devient détectable.
3. **Manifeste final** : fichier de preuve portable (version,
   compteurs, audit, dernier sceau — aucun secret), à ranger hors
   du PC et revérifiable plus tard dans la même page.

La liste complète des nouveautés est dans **Nouveautés V10**.

## 10. Sauvegardes (à faire vraiment)

Vos données vivent dans le dossier **`data`** du logiciel.

- **Sauvegarde simple** : logiciel arrêté, copiez le dossier
  `data` entier vers un disque externe ou un dossier daté
  (`data-2026-12-14`). C'est tout, et ça suffit.
- **Sauvegarde intégrée** : page Sécurité / Administration selon
  les versions, téléchargement de la base.
- **Rythme conseillé** : chaque semaine, et avant toute mise à
  jour. L'audit V10 vous signale si la dernière sauvegarde
  journalisée date de plus de 7 jours.
- **Restauration** : logiciel arrêté, remplacez le dossier `data`
  par votre copie, relancez. Testez-la une fois pour être serein.

## 11. Mettre à jour sans perdre vos données

1. Sauvegardez `data` (voir §10).
2. Décompressez la nouvelle version dans un **dossier neuf**.
3. Copiez votre ancien dossier `data` dans le nouveau dossier,
   **avant** le premier lancement.
4. `INSTALLER.bat`, puis `DEMARRER_IMPERIUM_OS.bat` : la migration
   de la base est automatique et sans perte.
5. Vérifiez : connexion, page Aujourd'hui, audit V10.

Ne décompressez jamais une nouvelle version par-dessus l'ancienne
en écrasant `data` : c'est le seul vrai risque de perte.

## 12. Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| La page ne s'ouvre pas | Le logiciel n'est pas lancé | Lancez `DEMARRER_IMPERIUM_OS.bat`, laissez la fenêtre ouverte, puis `http://127.0.0.1:8787` |
| « Python introuvable » | Python absent ou hors PATH | Installez Python depuis python.org en cochant « Add Python to PATH », relancez `INSTALLER.bat` |
| Port déjà utilisé | Ancienne fenêtre encore ouverte | Fermez l'ancienne fenêtre noire, ou lancez avec un autre port |
| Mot de passe refusé | Faute de frappe, casse, clavier | Réessayez lentement ; sinon réinitialisation par un compte supérieur, ou codes de secours |
| Code 2FA refusé | Heure du téléphone décalée | Activez l'heure automatique sur le téléphone |
| Interface d'une autre couleur | Ancien thème personnalisé repris de `data` | Page Thèmes & préférences V10, choisissez Obsidienne |
| Animations trop présentes | Effets spéciaux activés | Préférences V10 → Mouvement réduit |
| 7874 ne répond pas | Ollama arrêté ou modèle absent | Lancez Ollama, vérifiez le modèle dans Paramètres (`qwen2.5:7b`, `127.0.0.1:11434`) |
| Données « disparues » | Nouveau dossier sans l'ancien `data` | Arrêtez, copiez l'ancien `data` dans le nouveau dossier, relancez |
| Page blanche après mise à jour | Cache du navigateur | Ctrl+F5 pour forcer le rechargement |

## 13. Questions fréquentes

**Mes données partent-elles sur internet ?**
Non. Le logiciel écoute sur votre PC (`127.0.0.1`), sans compte
cloud ni télémétrie. L'IA, si vous l'utilisez, est votre Ollama
local.

**Puis-je l'utiliser sur mon téléphone ?**
Le logiciel tourne sur le PC ; l'interface s'adapte aux petits
écrans, mais l'accès depuis le téléphone demande une configuration
réseau avancée et prudente — demandez conseil avant d'exposer le
port.

**Que se passe-t-il si je supprime un élément d'un module ?**
Il disparaît de vos listes (suppression douce en base). Pour un
retour arrière complet, restaurez une sauvegarde de `data`.

**Comment exporter mes données ?**
Chaque module V10 exporte en CSV (Excel), et le réimporte.
La base complète se sauvegarde par copie du dossier `data`.

**Qui peut voir ma vie courante ?**
Uniquement votre compte. Même l'EMPEREUR ne voit pas les modules
personnels d'un autre compte.

**La V10 est-elle vraiment la version finale ?**
Oui : plus de génération planifiée. Des correctifs V10.0.x restent
possibles si un défaut réel apparaît, avec audit et tests.

---

*IMPERIUM OS V10.0.0 « Le Trône achevé », Édition souveraine.
Comprendre. Analyser. Organiser. Exécuter. Vérifier. Archiver.*
