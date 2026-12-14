"""Guide intégré d'IMPERIUM OS — page ``/aide`` cherchable.

Contenu embarqué (aucune ressource externe, aucun appel réseau) décrivant
uniquement les modules et routes réellement présents dans le code
(routes de web.py et des générations web30…web80/web3d, sujets V7.5/V8
repris de web75/web80). Chaque sujet donne la route du module, un résumé en français
simple, un pas à pas et, quand c'est utile, la limite honnête.

Deux aides coexistent, sans doublon de rôle :

- ``/v55/help`` : centre d'aide V5.5 (sujets courts, favoris par compte) ;
- ``/aide`` (ce module) : guide complet pas à pas de tous les modules,
  recherche par mot-clé insensible aux accents, et assistant de première
  configuration en liste de contrôle interactive.

L'assistant de première configuration est le « truc de fou » utile de ce
module : il guide Sa Majesté de l'installation à la première sauvegarde,
étape par étape, avec le résultat attendu à chaque étape et le lien vers
le module concerné. Limite honnête : les coches vivent dans la page
(JavaScript local), elles ne sont **pas enregistrées** côté serveur ;
recharger la page les efface. Aucune étape n'est exécutée à la place de
Sa Majesté : le guide montre, il ne fait pas.

Branchement (patch minimal dans ``web.py``, signalé) : import de ce
module et, dans ``_do_GET`` après l'authentification, la route ``/aide``
qui rend ``render_help(query.get("q", ""), query.get("sujet", ""))``
dans le layout habituel. Permission : ``help.view`` (déjà accordée aux
trois rôles), comme le centre d'aide V5.5.
"""
from __future__ import annotations

import html
import unicodedata
from urllib.parse import quote

from .web75 import HELP_TOPICS as _HELP_TOPICS_V75
from .web80 import HELP_TOPICS as _HELP_TOPICS_V80
from .web100 import HELP_TOPICS as _HELP_TOPICS_V100
from .web101 import HELP_TOPICS as _HELP_TOPICS_V101

MAX_QUERY = 120


def _topic(topic_id, category, title, route, keywords, summary, steps,
           limits=""):
    return {"id": topic_id, "category": category, "title": title,
            "route": route, "keywords": keywords, "summary": summary,
            "steps": tuple(steps), "limits": limits}


# ---------------------------------------------------------------- sujets
# Routes vérifiées dans web.py (/aide, /securite) / web30.py
# (views30.PAGES) / web50.py / web55.py / web65.py / web3d.py /
# web75.py (HELP_TOPICS, branché dans web.py). Ne rien ajouter ici
# qui ne soit pas branché dans un de ces fichiers.
TOPICS = (
    _topic(
        "premiere-configuration", "Démarrage",
        "Première configuration, pas à pas", "/install-guide",
        "installer installation début commencer premier lancement configurer "
        "windows zip python ollama sauvegarde",
        "De l'extraction du ZIP à la première sauvegarde, dans l'ordre. "
        "La liste de contrôle interactive est en haut de cette page "
        "d'aide ; l'assistant d'installation intégré détaille les "
        "étapes Windows.",
        ("Extrayez le ZIP dans un dossier propre (jamais lancer depuis "
         "l'intérieur du ZIP). En mise à jour, copiez votre ancien "
         "dossier data\\ dans le nouveau avant tout lancement.",
         "Double-cliquez INSTALLER.bat : il vérifie Python 3.10+, les "
         "fichiers, crée data\\ et pose un raccourci bureau.",
         "Double-cliquez DEMARRER_IMPERIUM_OS.bat ; le navigateur "
         "s'ouvre sur http://127.0.0.1:8787/. Laissez la fenêtre noire "
         "ouverte pendant l'utilisation.",
         "Premier lancement : écran « Fonder l'Empire », créez le "
         "compte EMPEREUR. Aucun mot de passe par défaut n'existe.",
         "Dans Mon compte, activez la double authentification TOTP et "
         "conservez les codes de secours hors du PC.",
         "Chat 7874 : installez Ollama, lancez « ollama pull "
         "qwen2.5:7b », puis dans Paramètres réglez "
         "http://127.0.0.1:11434, modèle qwen2.5:7b exactement, "
         "délai 300 s.",
         "Faites une première sauvegarde (Diagnostic et machine) et "
         "copiez le dossier data\\ en lieu sûr : c'est tout votre "
         "Empire."),
        "Le guide ne coche rien à votre place et n'enregistre pas vos "
        "coches ; il sert de fil conducteur, chaque module reste maître "
        "de ses réglages."),
    _topic(
        "connexion-compte", "Démarrage", "Connexion, compte et 2FA",
        "/account",
        "connexion mot de passe compte totp double authentification "
        "codes secours session déconnexion",
        "Votre compte, votre mot de passe, la double authentification "
        "et vos préférences (thème, intro).",
        ("Connectez-vous avec votre identifiant et votre mot de passe ; "
         "si la 2FA est active, saisissez le code TOTP ou un code de "
         "secours (usage unique).",
         "Mon compte : changez votre mot de passe, activez ou "
         "désactivez la 2FA, réglez thème et intro cinématique.",
         "Après 5 échecs, la connexion est temporairement bloquée : "
         "c'est la protection anti-force-brute, patientez puis "
         "réessayez."),
        "Mot de passe EMPEREUR perdu sans codes de secours : aucune "
        "porte dérobée n'existe, par conception. Gardez vos codes de "
        "secours hors du PC."),
    _topic(
        "comptes-roles", "Démarrage", "Comptes et rôles (EMPEREUR)",
        "/users",
        "utilisateur compte rôle empereur administrateur agent créer "
        "révoquer permission",
        "L'EMPEREUR crée, révoque et réactive les comptes ; trois "
        "rôles : EMPEREUR, ADMINISTRATEUR, AGENT, permissions "
        "vérifiées côté serveur à chaque page.",
        ("Créez un compte avec un mot de passe temporaire : le "
         "changement sera forcé à la première connexion.",
         "Révoquer un compte tue immédiatement ses sessions.",
         "Réinitialiser un mot de passe force aussi son changement à "
         "la reconnexion."),
        "Un AGENT ne voit pas le renseignement ni l'activité des "
        "autres ; ce n'est pas un bug, c'est le cloisonnement."),
    _topic(
        "salle-de-controle", "Quotidien", "Salle de contrôle et briefing",
        "/dashboard",
        "tableau bord accueil briefing alertes compteurs état système "
        "globe",
        "La page d'accueil après connexion : compteurs réels, "
        "briefing de 7874, alertes, activité récente. Le globe "
        "impérial est sur sa propre page.",
        ("Lisez le briefing : il signale ce qui mérite attention "
         "(échéances, alertes, compteurs).",
         "Cliquez une carte pour aller au module concerné.",
         "Ctrl+K ouvre la palette de commande pour aller partout au "
         "clavier.")),
    _topic(
        "chat-7874", "Quotidien", "Parler à 7874 (chat Ollama local)",
        "/chat",
        "chat ollama modèle local conversation assistant parler voix "
        "micro lenteur liaison indisponible",
        "Conversation avec l'Ordinateur Impérial : modèle local "
        "Ollama si la liaison est établie (réponse en flux, écrite en "
        "direct), repli système honnête sinon — jamais présenté comme "
        "une IA. Les réponses s'appuient sur la mémoire unifiée, avec "
        "sources citées.",
        ("Vérifiez Paramètres : URL http://127.0.0.1:11434, modèle "
         "exactement celui de « ollama list » (ex. qwen2.5:7b), "
         "délai 300 s.",
         "Posez votre question ; la première réponse peut être lente "
         "(chargement du modèle), le pré-chauffage et le maintien en "
         "mémoire couvrent la suite.",
         "Si 7874 prépare une action, elle attend votre validation "
         "dans Actions préparées : rien n'est exécuté sans votre feu "
         "vert.",
         "« Liaison indisponible » : la cause exacte s'affiche dans "
         "le chat et dans Diagnostic ; vérifiez qu'Ollama tourne et "
         "le nom du modèle."),
        "Le modèle ne peut rien modifier directement ; il lit la "
        "mémoire unifiée et propose. Sans Ollama, seul le repli "
        "système répond (compteurs et aide)."),
    _topic(
        "parametres-ollama", "Quotidien", "Paramètres et liaison Ollama",
        "/settings",
        "paramètres réglages ollama url modèle délai timeout liaison "
        "nova",
        "Réglages de la liaison au modèle local (EMPEREUR) : adresse, "
        "modèle par tâche, délai de génération.",
        ("Adresse par défaut http://127.0.0.1:11434 : locale "
         "uniquement, toute autre adresse est refusée.",
         "Modèle : le nom exact installé, suffixe compris "
         "(qwen2.5:7b, pas qwen2.5).",
         "Délai : 300 s par défaut ; un modèle lent sur une longue "
         "réponse a besoin de ce temps."),
        "IMPERIUM OS ne télécharge aucun modèle tout seul : "
        "l'installation d'un modèle se demande explicitement dans "
        "Diagnostic et machine."),
    _topic(
        "memoire-unifiee", "Mémoire", "Mémoire unifiée",
        "/memory",
        "mémoire connaissance recherche source décision archive "
        "chronique contradiction",
        "La base de connaissance unique (décisions, archives, "
        "personnel, départements, chronologie, tâches, notes, "
        "chronique, Constitution) qui alimente le chat et le Pont, "
        "avec statuts VALIDÉ / EN COURS / PROPOSÉ / À VÉRIFIER / "
        "ARCHIVÉ et contradictions signalées.",
        ("Cherchez un mot : les résultats sont sourcés et datés.",
         "Un élément À VÉRIFIER n'est pas un fait : tranchez-le dans "
         "son module d'origine (décisions, archives…).",
         "La chronique quotidienne se génère dans Chronique du "
         "règne.")),
    _topic(
        "pont-imperial", "Mémoire", "Pont Impérial (export / import)",
        "/bridge",
        "pont export import synchronisation json signé hmac conflit "
        "dossier échange",
        "Échange signé de la mémoire unifiée entre ce site et "
        "l'Ordinateur Impérial externe, par fichiers JSON dans un "
        "dossier d'échange. Aucun envoi réseau automatique.",
        ("Choisissez le dossier d'échange (par défaut pont/ à côté de "
         "la base) ; synchronisez-le par l'outil de votre choix.",
         "Exporter écrit un fichier signé ; importer lit les fichiers "
         "déposés et présente les conflits pour votre arbitrage, "
         "jamais tranchés en silence.",
         "Le confidentiel est exclu de l'export ; un import à "
         "signature invalide est refusé."),
        "La clé partagée du Pont se garde comme un mot de passe : "
        "qui la détient peut signer un export."),
    _topic(
        "gardiens-conseil-actions", "Mémoire",
        "Gardiens, Conseil et actions préparées", "/guardians",
        "gardien mission conseil action préparée valider approuver "
        "file planification",
        "Les six Gardiens reçoivent des missions (modèle local ou "
        "attente étiquetée), la salle du Conseil délibère, et les "
        "actions préparées depuis le chat attendent votre validation "
        "en un clic.",
        ("Confiez une mission à un Gardien ; sans Ollama joignable, "
         "elle reste en attente honnête, aucun résultat inventé.",
         "La file des Gardiens V5.5 planifie les missions avec "
         "priorité et échéance (/v55/guardians-queue).",
         "Validez ou refusez chaque action préparée : 7874 "
         "n'exécute rien sans vous."),
        "Un rapport de Gardien est un texte du modèle local, étiqueté "
        "comme tel, à valider ; il ne modifie rien dans IMPERIUM OS."),
    _topic(
        "registres", "Empire",
        "Départements, décisions, archives, personnel", "/decisions",
        "département décision archive document personnel registre "
        "catégorie statut chancelier",
        "Les registres fondateurs : six départements, décisions "
        "impériales par statut, archives documentaires en 12 "
        "catégories (la 11, confidentielle, est réservée), personnel "
        "et hiérarchie.",
        ("Créez une décision avec son statut ; PROPOSÉ ne vaut pas "
         "VALIDÉ.",
         "Archivez un document dans sa catégorie ; la recherche "
         "plein texte le retrouve.",
         "Le poste de Grand Chancelier s'affiche vacant tant qu'il "
         "n'est pas pourvu ; la nomination a sa cérémonie dédiée.")),
    _topic(
        "chronologie-officiel-vote", "Empire",
        "Chronologie, documents officiels et vote mondial",
        "/chronology",
        "chronologie règne empereur nomination chancelier décret "
        "document officiel vote mondial scrutin",
        "Les 150 règnes (faits validés seulement, inconnus À "
        "VÉRIFIER), la cérémonie de nomination, les décrets et "
        "ordres numérotés imprimables, et le vote mondial (un vote "
        "par compte, choix jamais journalisé).",
        ("Éditez un règne (EMPEREUR) sans inventer : ce qui n'est pas "
         "documenté reste À VÉRIFIER.",
         "Émettez un document officiel : il est numéroté, scellé, "
         "téléchargeable et imprimable.",
         "Votez une fois par scrutin ; vous pouvez changer votre "
         "vote avant clôture.")),
    _topic(
        "empire-gouverne", "Empire",
        "Territoires, économie, unités, renseignement, Constitution",
        "/territories",
        "carte territoire économie compte unité renseignement intel "
        "constitution article simulation météo capitale",
        "L'Empire gouverné : carte territoriale, économie, unités et "
        "ordres, renseignement (fermé aux AGENT), Constitution "
        "vivante en 22 articles, simulateur de crise étiqueté "
        "SIMULATION, météo saisie manuellement.",
        ("Chaque module part de vos données réelles ; rien n'est "
         "pré-rempli d'inventé.",
         "Le renseignement marque ses allégations À VÉRIFIER tant "
         "qu'elles ne sont pas confirmées.",
         "La simulation est étiquetée SIMULATION partout : elle ne "
         "touche pas aux registres réels."),
        "La météo est manuelle et le dit : aucune source externe "
        "n'est interrogée."),
    _topic(
        "bureau-quotidien", "Quotidien",
        "Bureau : tâches, notes, réception, import, corbeille",
        "/tasks",
        "tâche note boîte réception import masse corbeille version "
        "annuler restaurer dictée",
        "Le quotidien : Bureau de l'Empereur (tâches), notes "
        "rapides, boîte de réception photo/PDF/texte/lien, import en "
        "masse classé et dédoublonné, corbeille avec versions et "
        "annulation.",
        ("Créez une tâche avec échéance et priorité ; cochez-la "
         "quand elle est faite.",
         "Déposez un élément en réception : il est analysé et "
         "classé, à vous d'archiver.",
         "Supprimé par erreur ? Corbeille et versions restaurent "
         "sans perte.")),
    _topic(
        "coffre-fort", "Sécurité", "Coffre-fort impérial",
        "/vault",
        "coffre secret mot de passe chiffré clé verrouiller déverrouiller",
        "Secrets chiffrés au repos (PBKDF2 + flux HMAC-SHA256 + "
        "MAC), déverrouillage par mot de passe propre au coffre, "
        "blocage après 5 échecs.",
        ("Créez le coffre avec un mot de passe distinct de votre "
         "compte.",
         "Déverrouillez pour consulter ou ajouter un secret ; "
         "verrouillez en partant.",
         "5 mauvais mots de passe bloquent le coffre "
         "temporairement."),
        "Mot de passe du coffre perdu = contenu perdu. Aucune "
        "récupération n'existe, par conception."),
    _topic(
        "notifications-recherche", "Quotidien",
        "Notifications, recherche et palette Ctrl+K", "/notifications",
        "notification badge recherche globale plein texte palette "
        "ctrl+k raccourci clavier",
        "Notifications internes avec badge, recherche globale et "
        "plein texte, palette de commande Ctrl+K accessible au "
        "clavier, raccourcis (« ? » pour la liste).",
        ("Ctrl+K, tapez quelques lettres, flèches puis Entrée.",
         "« / » va au champ de recherche de la page ; les "
         "raccourcis à une touche sont inactifs pendant la saisie.",
         "Marquez les notifications lues une à une ou toutes à la "
         "fois.")),
    _topic(
        "securite-etat", "Sécurité",
        "Sécurité d'État, mode siège et OVERDRIVE", "/security30",
        "sécurité siège verrouiller intrusion overdrive session "
        "révoquer urgence",
        "Intrusions et verrouillage d'urgence : le mode siège "
        "réserve l'accès à l'EMPEREUR ; OVERDRIVE administre les "
        "sessions (révocation d'urgence, journal en direct).",
        ("Activez le mode siège en cas de doute : seul l'EMPEREUR "
         "entre, jusqu'à levée par lui.",
         "OVERDRIVE révoque une session ou toutes les sessions "
         "d'un coup."),
        "OVERDRIVE est un code d'administration informatique : "
        "aucune légitimité politique, aucun effet sur la succession "
        "ni la Constitution."),
    _topic(
        "cles-api", "Sécurité", "Clés API",
        "/api-keys",
        "api clé jeton scope read write limite débit nova outil",
        "API REST JSON locale pour vos outils (NOVA OS…) : clés "
        "créées par l'EMPEREUR, empreinte seule conservée, scopes "
        "read / write:decisions / write:personnel, 60 requêtes par "
        "minute et par clé.",
        ("Créez une clé : elle ne s'affiche qu'une fois, copiez-la "
         "dans votre outil.",
         "Chaque appel est audité (nom de la clé, jamais la clé).",
         "Révoquez une clé dès qu'un outil ne sert plus."),
        "Écriture limitée aux décisions et au personnel ; pas de "
        "suppression, ni comptes, ni coffre via l'API. Ne pas exposer "
        "sur Internet."),
    _topic(
        "diagnostic-machine", "Système",
        "Diagnostic, sauvegarde, mise à jour, modèles", "/system30",
        "diagnostic sauvegarde backup restaurer mise à jour update "
        "modèle installer erreur ollama santé",
        "Le poste de contrôle machine : diagnostic avec remèdes et "
        "vraie erreur Ollama, sauvegarde quotidienne et restauration "
        "guidée, mise à jour prudente signée, installation de "
        "modèle depuis le site, sauvegarde chiffrée exportable.",
        ("En cas de souci, commencez par le diagnostic : il dit ce "
         "qui va, ce qui ne va pas, et le remède.",
         "Activez la sauvegarde quotidienne (rétention 30) ; une "
         "restauration est validée avant bascule, l'ancienne base "
         "est conservée à côté.",
         "Mise à jour : le paquet est inspecté et sa signature "
         "vérifiée avant installation ; un paquet invalide est "
         "toujours refusé."),
        "La signature de mise à jour est symétrique (HMAC) : elle "
        "protège d'une substitution par un tiers, pas du détenteur "
        "de la clé. Gardez la clé sur cette machine."),
    _topic(
        "telephone-remote", "Système",
        "Téléphone : télécommande, QR et presse-papier", "/remote",
        "téléphone qr télécommande presse-papier fichier partager "
        "réseau local pwa installer",
        "Page télécommande avec QR code, presse-papier et fichiers "
        "PC ↔ téléphone sur votre réseau domestique ; le site est "
        "installable en PWA.",
        ("Par défaut le site n'écoute que sur ce PC (127.0.0.1) : le "
         "QR ne répondra pas depuis le téléphone, c'est normal.",
         "Pour le téléphone, lancez avec --host 0.0.0.0 chez vous "
         "uniquement, idéalement avec HTTPS local ; jamais sur un "
         "Wi-Fi public.",
         "Scannez le QR, connectez-vous avec votre compte."),
        "Hors loopback en HTTP clair, mot de passe et sessions "
        "circulent sans chiffrement sur le réseau local : le "
        "lancement vous en avertit explicitement."),
    _topic(
        "https-local", "Système", "HTTPS local (certificat auto-signé)",
        "/install-guide",
        "https tls certificat auto-signé chiffrement make-cert "
        "check-tls connexion non privée",
        "Chiffrement local guidé : certificat ECDSA généré par "
        "IMPERIUM OS lui-même, sans outil externe.",
        ("python -m imperium_os --make-cert data génère la paire "
         "certificat/clé.",
         "python -m imperium_os --check-tls --cert "
         "data/imperium-cert.pem --key data/imperium-key.pem "
         "diagnostique la paire.",
         "Démarrez avec --cert et --key, ouvrez "
         "https://localhost:8787/."),
        "Le navigateur affichera « connexion non privée » tant que "
        "le certificat n'est pas importé dans son magasin de "
        "confiance : normal pour un auto-signé, le trafic est "
        "chiffré dès l'acceptation. La clé privée ne se partage "
        "jamais."),
    _topic(
        "nova-atelier-trone", "Système",
        "NOVA OS intégré, atelier 7874 et mode trône", "/nova",
        "nova atelier vision traduction affiche signature trône "
        "surveillance pc réveil vocal",
        "NOVA OS relié en local, atelier (vision et traduction par "
        "modèle local si installé, affiches SVG, signature), mode "
        "trône plein écran.",
        ("Vision/traduction exigent un modèle local adapté installé "
         "dans Ollama ; sans lui, l'atelier le dit au lieu "
         "d'inventer.",
         "Le mode trône est un affichage : il ne change aucun "
         "réglage."),
        "NOVA OS reste un projet distinct et complémentaire ; "
        "IMPERIUM OS s'y relie par la liaison locale configurable."),
    _topic(
        "v5-objectifs-maintenance", "V5",
        "Objectifs impériaux et maintenance", "/goals",
        "objectif étape progression maintenance équipement "
        "intervention préventif échéance kpi bts",
        "Objectifs avec étapes et progression calculée ; registre "
        "de maintenance réel (équipements, interventions, préventif "
        "par échéance, KPI) qui part vide : rien d'inventé.",
        ("Créez un objectif, ajoutez ses étapes, cochez-les : la "
         "progression se calcule seule.",
         "Inscrivez vos équipements réels (par exemple vos machines "
         "de BTS MSP) et l'intervalle préventif ; chaque "
         "intervention recalcule la prochaine échéance.",
         "Export CSV depuis Statistiques.")),
    _topic(
        "v5-calendrier-stats", "V5",
        "Calendrier, statistiques et exports", "/calendar",
        "calendrier événement ics statistique graphique export csv "
        "chiffres",
        "Calendrier impérial avec export .ics (agenda du téléphone), "
        "statistiques sur vos données réelles et exports CSV par "
        "module.",
        ("Créez un événement, exportez le .ics, importez-le dans "
         "votre agenda.",
         "Les CSV s'ouvrent dans un tableur ; les formules "
         "dangereuses y sont neutralisées.")),
    _topic(
        "v5-automatisations-qualite", "V5",
        "Automatisations, qualité et intégrité", "/automations",
        "automatisation si alors règle qualité intégrité réparation "
        "contrôle base",
        "Automatisations si → alors anti-doublon, et module qualité "
        "qui vérifie l'intégrité de la base et propose des "
        "réparations sûres, journalisées.",
        ("Créez une règle, lancez-la ou laissez-la se déclencher ; "
         "la même alerte ne se répète pas le même jour à données "
         "égales.",
         "Qualité : lancez le contrôle ; l'auto-réparation ne "
         "supprime jamais de données métier.")),
    _topic(
        "v5-focus-mural-webhooks", "V5",
        "Concentration, écran mural, plein texte et webhooks",
        "/focus",
        "concentration focus pomodoro écran mural wall plein texte "
        "fts5 webhook signé",
        "Mode concentration, écran mural d'affichage, recherche "
        "plein texte indexée (FTS5) et webhooks sortants signés "
        "HMAC.",
        ("L'écran mural affiche l'état en grand, en lecture seule.",
         "La recherche plein texte retrouve un mot dans la mémoire "
         "unifiée, accents ignorés.",
         "Un webhook envoie un événement signé à l'adresse que vous "
         "configurez ; testez-le avant de compter dessus."),
        "Un webhook part vers l'extérieur : n'y mettez que des "
        "adresses que vous contrôlez."),
    _topic(
        "v55-messagerie-fichiers", "V5.5",
        "Messagerie interne et fichiers gérés", "/v55/messages",
        "message messagerie interne fichier déposer quota partager "
        "télécharger",
        "Messages entre comptes (tiers exclu, audit sans contenu) et "
        "fichiers gérés : 5 Mio par fichier, 25 Mio et 200 fichiers "
        "par compte, types vérifiés par signature, SHA-256, "
        "privé/partagé.",
        ("Écrivez à un autre compte ; « Répondre » pré-remplit "
         "l'objet.",
         "Déposez un fichier ; « partagé » le rend téléchargeable "
         "par les autres comptes, « privé » le garde pour vous.",
         "Le téléchargement se fait toujours en pièce jointe.")),
    _topic(
        "v55-documents-tableau-theme", "V5.5",
        "Documents riches, tableau de bord et thèmes", "/v55/documents",
        "document markdown version restaurer tableau bord widget "
        "thème couleur contraste",
        "Documents Markdown sûr versionnés (HTML brut jamais "
        "interprété), tableau de bord personnalisable au "
        "glisser-déposer et au clavier, thèmes personnalisés à "
        "contraste AA imposé.",
        ("Écrivez en Markdown simple ; chaque modification crée une "
         "version, restaurer ne détruit rien.",
         "Réordonnez les widgets par glisser-déposer ou boutons "
         "Monter/Descendre.",
         "Un thème illisible (contraste < 4,5) est refusé avec le "
         "ratio obtenu.")),
    _topic(
        "v55-regles-rapports-transfert", "V5.5",
        "Règles visuelles, rapports PDF et import/export", "/v55/rules",
        "règle visuelle condition rapport pdf graphique svg import "
        "export json csv journal activité",
        "Automatisations visuelles sans code libre, rapports PDF et "
        "graphiques SVG sur données réelles, import/export universel "
        "validé et borné, journal d'activité filtrable.",
        ("Une règle combine conditions mesurées et actions fermées "
         "(notification, tâche, note, journal).",
         "Le rapport PDF se génère en bibliothèque standard ; le "
         "texte hors latin-1 y est simplifié.",
         "L'import compte et signale les éléments invalides, jamais "
         "appliqués en silence.")),
    _topic(
        "aide-v55", "V5.5", "Centre d'aide V5.5 et favoris", "/v55/help",
        "aide centre favori sujet chercher question",
        "L'autre aide : sujets courts par module V5.5, recherche et "
        "favoris par compte. Cette page-ci (/aide) est le guide "
        "complet pas à pas.",
        ("Marquez un sujet en favori pour le retrouver vite.",
         "Pour un pas à pas complet, restez sur /aide et cherchez "
         "par mot-clé.")),
    _topic(
        "v65-suggestions-resume", "V6.5",
        "Suggestions de 7874 et résumés extractifs", "/v65/suggestions",
        "suggestion 7874 recommandation résumé extractif sans ia "
        "priorité échéance retard",
        "7874 propose des actions à partir de vos données réelles "
        "(échéances, retards, éléments en attente), chaque suggestion "
        "sourcée et filtrée par vos permissions. Le résumé extractif "
        "(/v65/resume) reprend des phrases mot pour mot, étiqueté "
        "« sans IA » : ce n'est pas un texte inventé par un modèle.",
        ("Ouvrez Suggestions de 7874 : chaque carte dit pourquoi elle "
         "est proposée et d'où vient l'information (source et date).",
         "Cliquez la carte pour aller traiter l'élément dans son "
         "module ; la suggestion ne modifie rien toute seule.",
         "Résumé extractif : choisissez un élément, lisez les "
         "phrases extraites telles quelles.",
         "Centre V6.5 (/v65) : porte d'entrée, tableau par rôle "
         "(/v65/tableau), bureau de l'Empereur (/v65/bureau) et "
         "présentation plein écran (/v65/presentation, flèches et "
         "Espace pour naviguer, Échap pour sortir)."),
        "Une suggestion est un conseil calculé, pas un ordre ni un "
        "fait nouveau : vérifiez la source avant d'agir."),
    _topic(
        "v65-recherche-semantique", "V6.5",
        "Recherche sémantique locale et son repli", "/v65/recherche",
        "recherche sémantique sens signification embedding ollama "
        "nomic repli lexical mot clé",
        "Chercher par le sens plutôt que par les mots exacts : les "
        "textes sont transformés en vecteurs par un modèle "
        "d'embeddings Ollama local (loopback uniquement), le "
        "confidentiel est exclu avant tout envoi au modèle.",
        ("Installez le modèle d'embeddings une fois : "
         "« ollama pull nomic-embed-text » (dans un terminal, ou via "
         "Diagnostic et machine).",
         "Cherchez une idée en phrase simple, par exemple "
         "« machine en panne » : les résultats proches par le sens "
         "remontent, même sans les mêmes mots.",
         "Lisez l'étiquette du mode : « sémantique » si le modèle a "
         "répondu, « repli lexical » sinon."),
        "Sans Ollama ou sans le modèle nomic-embed-text, la "
        "recherche retombe en repli lexical (mots-clés) et le dit "
        "clairement : résultats corrects mais moins fins, jamais "
        "présentés comme sémantiques."),
    _topic(
        "v65-recurrences-rappels", "V6.5",
        "Récurrences et rappels intelligents", "/v65/recurrences",
        "récurrence répéter chaque semaine mensuel rappel alerte "
        "échéance génération automatique",
        "Des règles qui créent vos tâches, maintenances ou rapports "
        "répétitifs à la bonne date, sans doublon ; et des rappels "
        "regroupés sur ce qui arrive à échéance.",
        ("Créez une règle : quoi créer (tâche, intervention de "
         "maintenance, rapport), à quelle fréquence, à partir de "
         "quand.",
         "Cliquez « Générer les occurrences dues » : seules les "
         "occurrences manquantes sont créées, relancer ne duplique "
         "rien (idempotence).",
         "Rappels intelligents (/v65/rappels) : lisez les groupes "
         "(en retard, aujourd'hui, bientôt), envoyez les rappels "
         "en notifications si vous le souhaitez ; un même rappel "
         "n'est pas renvoyé en double."),
        "Génération manuelle assumée : aucun ordonnanceur de fond "
        "ne tourne quand le site est fermé. Pensez à générer après "
        "une absence."),
    _topic(
        "empire-3d", "Empire 3D",
        "Empire en 3D : globe, hiérarchie, règnes, trône", "/3d",
        "3d globe hiérarchie règne hélice relief carte trône webgl "
        "visualisation",
        "L'Empire en trois dimensions, en lecture seule : globe "
        "(/3d/globe), hiérarchie navigable (/3d/hierarchie), les "
        "150 règnes en hélice (/3d/regnes), carte en relief "
        "(/3d/relief) et salle du trône (/3d/trone), depuis vos "
        "données réelles.",
        ("Ouvrez /3d et choisissez une scène ; glissez pour "
         "tourner, molette ou pincement pour zoomer, clavier "
         "accepté sur le canevas.",
         "Les marqueurs du globe sont symboliques et étiquetés : "
         "la capitale reste « à définir », aucun lieu réel n'est "
         "inventé.",
         "Sans WebGL (vieux navigateur, accélération coupée), un "
         "repli 2D et une alternative texte complète affichent les "
         "mêmes informations.",
         "Si votre système demande un mouvement réduit "
         "(prefers-reduced-motion), les animations 3D sont calmées "
         "automatiquement."),
        "La carte en relief affiche une hauteur neutre étiquetée "
        "tant qu'aucun indicateur réel ne l'alimente. La 3D ne "
        "modifie rien : c'est une vitrine, pas un registre."),
    _topic(
        "audit-securite", "Sécurité",
        "Audit de sécurité intégré (score honnête)", "/securite",
        "audit sécurité score posture contrôle vérification "
        "sauvegarde chiffrée anomalie mot de passe politique",
        "Le bilan de sécurité de votre installation, réservé à "
        "l'EMPEREUR : 19 contrôles réels (2FA, sauvegardes, HTTPS, "
        "exposition réseau, clés API, coffre, anomalies…), un score "
        "calculé et, pour chaque constat, sa gravité et son remède "
        "en français.",
        ("Ouvrez Sécurité (/securite) et lisez d'abord les "
         "constats graves : chacun donne le remède concret et le "
         "module où l'appliquer.",
         "« Non vérifié » veut dire que le contrôle n'a pas pu "
         "être mesuré dans ce contexte : ce n'est jamais affiché "
         "en vert.",
         "La sauvegarde chiffrée y est proposée en premier : "
         "c'est la copie à emporter hors de la machine (mot de "
         "passe perdu = sauvegarde perdue).",
         "Revenez après vos corrections : le score remonte "
         "seulement si les contrôles passent réellement."),
        "Audit de posture interne, pas un pentest externe "
        "indépendant. Un score de 100 ne rend pas une machine "
        "compromise sûre : il dit que les réglages connus sont bons."),
    _topic(
        "themes-accessibilite", "Quotidien",
        "Thèmes saisonniers et accessibilité", "/account",
        "thème saisonnier solstice anniversaire règne contraste "
        "accessibilité aaa focus clavier tactile mouvement réduit "
        "couleurs forcées",
        "Six thèmes au choix dans Mon compte : noir et or, "
        "pourpre, OVERDRIVE, clair, et deux saisonniers — Solstice "
        "(bleu nuit et glace) et Anniversaire du règne (bordeaux "
        "et champagne). Sélection toujours manuelle : aucun thème "
        "ne s'active tout seul à une date.",
        ("Mon compte, section Thème : choisissez, enregistrez. "
         "Revenez à votre thème habituel quand vous voulez, rien "
         "n'est imposé par le calendrier.",
         "Le texte normal des six thèmes vise le contraste AAA "
         "(7:1), mesuré par calcul ; les cibles tactiles font au "
         "moins 44 px et le focus clavier est renforcé.",
         "Mouvement réduit et couleurs forcées de Windows sont "
         "respectés automatiquement ; l'ordre de tabulation suit "
         "l'ordre de lecture, sans piège."),
        "Le thème personnalisé V5.5 (/v55/theme) reste imposé en "
        "AA seulement (4,5:1) : il peut donc être moins contrasté "
        "que les thèmes intégrés. Les dégradés et la 3D ne sont "
        "pas mesurables au même niveau."),
    _topic(
        "ecran-mural-kiosque", "V5",
        "Écran mural et mode kiosque", "/wall",
        "écran mural kiosque wall plein écran horloge affichage "
        "rotation panneaux alerte",
        "L'affichage grand format en lecture seule : horloge, date, "
        "indicateurs (tâches ouvertes, maintenances en retard, "
        "décisions, objectifs) et objectifs en cours. Idéal sur un "
        "écran secondaire ou une télévision du bureau.",
        ("Ouvrez Écran mural (/wall), puis « Plein écran » : la "
         "barre latérale disparaît, l'horloge et les panneaux "
         "restent, mis en avant à tour de rôle.",
         "La page se recharge seule toutes les 5 minutes pour "
         "rester à jour ; Échap sort du plein écran.",
         "L'accès suit la permission wall.view de chaque compte : "
         "un compte sans cette permission ne voit pas l'écran."),
        "Rotation visuelle des panneaux seulement : il n'y a pas "
        "encore de rotation de pages ni d'alerte sonore sur seuil "
        "(proposé, non livré). Ne laissez pas un écran mural "
        "connecté sans surveillance dans un lieu public."),
    _topic(
        "depannage-express", "Dépannage", "Dépannage express",
        "/system30",
        "problème erreur panne dépannage python port occupé page "
        "blanche chat pont sauvegarde windows",
        "Les pannes connues et leur remède, en résumé. Le détail "
        "complet est dans docs/DEPANNAGE.md du dossier du projet.",
        ("« Python introuvable » : réinstallez Python en cochant "
         "« Add python.exe to PATH », relancez INSTALLER.bat.",
         "Page qui ne s'ouvre pas : fenêtre noire fermée ou port "
         "8787 déjà pris par une autre instance ; fermez-la ou "
         "changez de port (--port).",
         "Chat « liaison indisponible » : Ollama arrêté, nom de "
         "modèle inexact (qwen2.5:7b) ou délai trop court ; la cause "
         "exacte est dans le chat et le Diagnostic.",
         "Import Pont refusé : signature absente ou invalide ; le "
         "fichier doit être signé avec la clé partagée de la page "
         "Pont Impérial.",
         "Mise à jour refusée : signature ou empreinte invalide, ou "
         "politique stricte avec paquet non signé ; ne forcez "
         "jamais, re-téléchargez le paquet.",
         "Base suspecte : Qualité et intégrité contrôle et répare "
         "sans supprimer de données métier ; votre sauvegarde "
         "data\\ reste le filet ultime.")),
) + _HELP_TOPICS_V75 + _HELP_TOPICS_V80 + _HELP_TOPICS_V100 + _HELP_TOPICS_V101  # V7.5/V8/V10

TOPICS_BY_ID = {topic["id"]: topic for topic in TOPICS}
CATEGORIES = tuple(dict.fromkeys(topic["category"] for topic in TOPICS))

# Assistant de première configuration : (titre, détail, résultat attendu,
# route ou ""). Aucune étape n'est exécutée par le guide.
FIRST_SETUP = (
    ("Extraire le ZIP dans un dossier propre",
     "Par exemple C:\\Imperium\\imperium-os. Ne lancez rien depuis "
     "l'intérieur du ZIP. En mise à jour, copiez d'abord votre ancien "
     "dossier data\\ dans le nouveau.",
     "Vous voyez src\\, INSTALLER.bat et DEMARRER_IMPERIUM_OS.bat.",
     ""),
    ("Lancer INSTALLER.bat",
     "Il vérifie Python 3.10+, les fichiers, crée data\\, teste les "
     "modules et pose un raccourci bureau. Aucune dépendance à "
     "installer.",
     "Le raccourci IMPERIUM OS est sur le bureau, sans message "
     "d'erreur.",
     ""),
    ("Démarrer et fonder l'Empire",
     "DEMARRER_IMPERIUM_OS.bat ouvre http://127.0.0.1:8787/. Premier "
     "lancement : créez le compte EMPEREUR. Laissez la fenêtre noire "
     "ouverte pendant l'utilisation.",
     "La salle de contrôle s'affiche, avec votre briefing.",
     "/dashboard"),
    ("Activer la double authentification",
     "Dans Mon compte : TOTP avec votre application "
     "d'authentification, puis conservez les codes de secours hors "
     "du PC.",
     "La connexion demande un code à 6 chiffres en plus du mot de "
     "passe.",
     "/account"),
    ("Relier 7874 à Ollama",
     "Installez Ollama, « ollama pull qwen2.5:7b », puis Paramètres : "
     "http://127.0.0.1:11434, modèle qwen2.5:7b exactement, délai "
     "300 s.",
     "Parler à 7874 répond en flux, sans mention « sans IA ».",
     "/settings"),
    ("Première sauvegarde",
     "Diagnostic et machine : activez la sauvegarde quotidienne "
     "(rétention 30), lancez-en une, et copiez le dossier data\\ en "
     "lieu sûr.",
     "Une sauvegarde datée existe, et data\\ est copié hors du "
     "dossier du projet.",
     "/system30"),
    ("Premier export du Pont Impérial",
     "Page Pont Impérial : choisissez le dossier d'échange, exportez. "
     "Le fichier est signé ; le confidentiel en est exclu.",
     "Un fichier imperium-export-….json signé est dans le dossier "
     "d'échange.",
     "/bridge"),
    ("Vérifications finales",
     "Qualité et intégrité : contrôle sain. Essayez Ctrl+K, la "
     "recherche, et cette aide (/aide).",
     "Aucun point à vérifier, navigation au clavier fonctionnelle.",
     "/quality"),
)


def normalize(text) -> str:
    """Minuscules sans accents, pour une recherche tolérante."""
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(char for char in decomposed
                   if not unicodedata.combining(char)).lower()


def search(query: str):
    """Sujets correspondant à la requête, meilleurs d'abord.

    Tous les mots comptent (ET logique) ; le titre et les mots-clés
    pèsent plus que le corps. Requête vide = tout le guide, dans
    l'ordre des catégories. Insensible aux accents et à la casse.
    """
    words = [word for word in normalize(str(query or "")[:MAX_QUERY])
             .replace("-", " ").split() if len(word) >= 2]
    if not words:
        return list(TOPICS)
    scored = []
    for topic in TOPICS:
        title = normalize(topic["title"])
        keywords = normalize(topic["keywords"])
        body = normalize(topic["summary"] + " " + " ".join(topic["steps"])
                         + " " + topic["limits"] + " " + topic["category"])
        score = 0
        for word in words:
            if word in title:
                score += 5
            elif word in keywords:
                score += 3
            elif word in body:
                score += 1
            else:
                score = -1
                break
        if score > 0:
            scored.append((score, topic))
    scored.sort(key=lambda item: -item[0])  # stable : ordre du guide
    return [topic for _score, topic in scored]


def get_topic(topic_id: str):
    """Sujet du guide par identifiant, ou None s'il n'existe pas."""
    return TOPICS_BY_ID.get(str(topic_id or "")[:80])


def esc(value) -> str:
    """Échappe un texte pour l'afficher sans risque dans le HTML."""
    return html.escape("" if value is None else str(value), quote=True)


def _first_setup_html() -> str:
    items = []
    for index, (title, detail, expected, route) in enumerate(FIRST_SETUP, 1):
        link = (f' <a href="{esc(route)}">Ouvrir le module</a>'
                if route else "")
        items.append(
            f'<li><label><input type="checkbox" class="aide-etape"> '
            f"<strong>Étape {index} — {esc(title)}</strong></label>"
            f"<p>{esc(detail)}{link}</p>"
            f'<p class="muted">Résultat attendu : {esc(expected)}</p></li>')
    return (
        '<section class="card" id="premiere-configuration">'
        "<h2>Assistant de première configuration</h2>"
        '<p class="sub">Cochez chaque étape quand son résultat attendu '
        "est visible. Les coches restent dans cette page : elles ne "
        "sont pas enregistrées et un rechargement les efface. Le guide "
        "montre, il n'exécute rien à votre place.</p>"
        '<p><progress id="aide-progression" max="100" value="0"></progress> '
        '<span id="aide-progression-texte">0 / '
        f"{len(FIRST_SETUP)} étapes</span></p>"
        f"<ol>{''.join(items)}</ol>"
        '<p class="actions"><button class="btn ghost small" type="button" '
        'id="aide-reinitialiser">Tout décocher</button></p>'
        "<script nonce='__IMPERIUM_CSP_NONCE__'>(function(){var cases=document.querySelectorAll("
        "'.aide-etape'),bar=document.getElementById('aide-progression'),"
        "texte=document.getElementById('aide-progression-texte');"
        "function maj(){var n=0;cases.forEach(function(c){if(c.checked)"
        "n++;});bar.value=cases.length?Math.round(100*n/cases.length):0;"
        "texte.textContent=n+' / '+cases.length+' étapes'"
        "+(n===cases.length?' — configuration terminée, Votre Majesté.':'');}"
        "cases.forEach(function(c){c.addEventListener('change',maj);});"
        "document.getElementById('aide-reinitialiser')"
        ".addEventListener('click',function(){cases.forEach(function(c)"
        "{c.checked=false;});maj();});maj();})();</script></section>")


def _topic_card(topic) -> str:
    return (
        '<section class="card">'
        f'<p class="muted">{esc(topic["category"])}</p>'
        f'<h2><a href="/aide?sujet={quote(topic["id"])}">'
        f'{esc(topic["title"])}</a></h2>'
        f"<p>{esc(topic['summary'])}</p>"
        f'<p class="actions"><a class="btn ghost small" '
        f'href="/aide?sujet={quote(topic["id"])}">Pas à pas</a> '
        f'<a class="btn ghost small" href="{esc(topic["route"])}">'
        "Ouvrir le module</a></p></section>")


def _topic_detail(topic) -> str:
    steps = "".join(f"<li>{esc(step)}</li>" for step in topic["steps"])
    limits = (f'<p><strong>Limite honnête :</strong> {esc(topic["limits"])}'
              "</p>" if topic["limits"] else "")
    return (
        '<section class="card">'
        f'<p class="muted">{esc(topic["category"])} · module : '
        f'<a href="{esc(topic["route"])}">{esc(topic["route"])}</a></p>'
        f"<h2>{esc(topic['title'])}</h2><p>{esc(topic['summary'])}</p>"
        f"<h3>Pas à pas</h3><ol>{steps}</ol>{limits}"
        '<p class="actions"><a class="btn ghost small" href="/aide">'
        "Retour au guide</a> "
        f'<a class="btn small" href="{esc(topic["route"])}">'
        "Ouvrir le module</a></p></section>")


def render_help(query: str = "", topic_id: str = "") -> str:
    """Corps HTML de /aide (le layout est ajouté par web.py).

    Aucune ressource externe ; tout le contenu vient de ce module et
    est échappé. La recherche est un simple GET : aucun état serveur,
    aucun POST, donc aucun CSRF à gérer ici.
    """
    query = str(query or "")[:MAX_QUERY]
    head = (
        "<h1>Guide <span class='gold'>impérial</span></h1>"
        '<p class="sub">Chaque module, pas à pas, en français simple. '
        "Cherchez par mot-clé (accents facultatifs) ou parcourez les "
        "catégories. Le centre d'aide V5.5 avec favoris reste sur "
        '<a href="/v55/help">/v55/help</a>.</p>'
        '<form method="get" action="/aide" class="searchbar" '
        'role="search">'
        '<label class="sr-only" for="aide-q">Rechercher dans le guide'
        "</label>"
        f'<input id="aide-q" name="q" value="{esc(query)}" '
        'placeholder="ex. ollama, sauvegarde, coffre, maintenance…">'
        '<button class="btn" type="submit">Rechercher</button></form>')

    topic = get_topic(topic_id)
    if topic is not None:
        return head + _topic_detail(topic)
    if topic_id:
        head += ('<section class="card"><p>Ce sujet n\'existe pas dans '
                 "le guide. Voici tout le guide :</p></section>")

    results = search(query)
    if query.strip():
        if not results:
            return head + (
                '<section class="card"><h2>Aucun sujet trouvé</h2>'
                "<p>Essayez un mot plus simple, par exemple « chat », "
                "« sauvegarde » ou « fichier ». "
                '<a href="/aide">Voir tout le guide</a>.</p></section>')
        cards = "".join(_topic_card(topic) for topic in results)
        return head + (f'<p class="muted">{len(results)} sujet(s) pour '
                       f"« {esc(query)} ».</p>{cards}")

    parts = [head, _first_setup_html()]
    for category in CATEGORIES:
        parts.append(f"<h2>{esc(category)}</h2>")
        parts.extend(_topic_card(topic) for topic in TOPICS
                     if topic["category"] == category)
    return "".join(parts)
