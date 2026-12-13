# IMPERIUM OS V5.5 — installation Windows et dépannage

Guide complet : `GUIDE_UTILISATEUR.md` · Dépannage détaillé :
`DEPANNAGE.md` · Aide intégrée au site : page `/aide` (cherchable,
assistant de première configuration) et `/v55/help` (favoris).

## Installation (5 minutes)

1. Sur GitHub, bouton vert **Code → Download ZIP**.
2. Extrayez le ZIP dans un dossier propre, par exemple
   `C:\Imperium\imperium-os`. Ne lancez rien depuis l'intérieur du ZIP.
3. **Mise à jour depuis une version précédente** : copiez votre ancien
   dossier `data\` dans le nouveau dossier, à côté de `src\`. La base est
   migrée automatiquement, sans perte (jusqu'à V5.5, schéma v7, testé).
   Gardez une copie
   de l'ancien dossier tant que tout n'est pas vérifié.
4. Double-cliquez **`INSTALLER.bat`** : il vérifie Python (3.10 minimum),
   les fichiers, crée `data\`, teste les modules et pose un raccourci sur
   le bureau. Aucune dépendance à installer : Python suffit.
5. Double-cliquez **`DEMARRER_IMPERIUM_OS.bat`** (ou le raccourci bureau).
   Le navigateur s'ouvre sur `http://127.0.0.1:8787/`.
6. Premier lancement : écran **« Fonder l'Empire »**, créez votre compte
   EMPEREUR. Il n'existe aucun mot de passe par défaut.
7. Laissez la fenêtre noire ouverte pendant l'utilisation ; fermez-la
   (ou Ctrl+C) pour arrêter. Au démarrage, l'intégrité de la base est
   vérifiée et affichée dans la fenêtre.

## Chat 7874 (Ollama / NOVA OS)

1. Installez Ollama, puis dans un terminal : `ollama pull qwen2.5:7b`.
2. Lancez Ollama (il écoute sur `http://127.0.0.1:11434`).
3. Dans IMPERIUM OS → **Paramètres** : URL `http://127.0.0.1:11434`,
   modèle **`qwen2.5:7b`** exactement (avec `:7b`), délai 300 s.
4. Ouvrez **Parler à 7874** : le modèle se pré-chauffe, puis la réponse
   s'écrit **en direct** (flux V5). Sans Ollama, 7874 répond par son
   système intégré et le dit clairement (« sans IA »).

## Dépannage

| Symptôme | Cause probable | Remède |
|---|---|---|
| « Python introuvable » | Python absent ou PATH non coché | Réinstaller Python depuis python.org en cochant **Add python.exe to PATH**, relancer `INSTALLER.bat` |
| La page ne s'ouvre pas | Fenêtre noire fermée, ou port occupé | Relancer le lanceur ; si le port 8787 est pris, fermer l'autre IMPERIUM OS |
| Chat : « liaison indisponible » | Ollama arrêté, mauvais nom de modèle, ou délai trop court | Vérifier `ollama list` (nom exact, ex. `qwen2.5:7b`), Ollama lancé, délai 300 s dans Paramètres. La cause technique exacte s'affiche dans le chat (EMPEREUR) et dans **Diagnostic** |
| Première réponse très lente | Chargement du modèle en mémoire vidéo | Normal au premier message ; le pré-chauffage et `keep_alive` 30 min couvrent la suite |
| « Trop de tentatives » (2FA) | 5 codes faux d'affilée | Recommencer la connexion ; protection anti-force-brute V5 |
| Import Pont refusé | Signature absente/invalide | Le fichier doit être signé avec la clé partagée affichée sur la page **Pont Impérial** (voir `PONT_IMPERIAL.md`) |
| Téléphone : QR injoignable | Écoute locale uniquement | Lancer avec `--host 0.0.0.0` sur votre réseau domestique seulement ; un avertissement HTTP clair s'affiche. Jamais sur Wi-Fi public |
| HTTPS souhaité | Certificat à générer | `python -m imperium_os --make-cert data`, vérifier avec `--check-tls --cert data/imperium-cert.pem --key data/imperium-key.pem`, démarrer avec `--cert`/`--key`, ouvrir https://localhost:8787/ (avertissement navigateur normal tant que le certificat auto-signé n'est pas importé) |

## Sauvegardes

- **Sauvegarde quotidienne automatique** : à activer dans le site
  (rétention 30). Restauration guidée dans le même module.
- Export manuel de la base : module Système (EMPEREUR).
- Sauvegarde chiffrée exportable : disponible dans le site.
- Votre base vit dans `data\imperium.db` : copier ce dossier = tout
  sauvegarder. Ne le partagez jamais : il contient vos comptes hachés,
  vos archives et vos secrets de coffre chiffrés.

## Limites honnêtes

- HTTP local par défaut ; HTTPS seulement avec votre certificat.
- Le chat IA dépend de votre Ollama local ; la voix du navigateur.
- Aucune synchronisation cloud automatique : le Pont Impérial est un
  geste explicite, signé, journalisé.
