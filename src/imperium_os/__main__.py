"""Point d'entrée : python -m imperium_os [--host H] [--port P] [--db CHEMIN]
[--cert CERT.pem --key CLE.pem pour HTTPS local]
[--make-cert DOSSIER : génère un certificat auto-signé puis s'arrête]
[--check-tls : diagnostique la paire --cert/--key puis s'arrête]."""
from __future__ import annotations

import argparse
import ipaddress
import os
import ssl
import sys
from pathlib import Path

from . import __version__

# hardening55 (TLS/certificats) n'est importé que sur les chemins
# --make-cert/--check-tls/--cert : le démarrage ordinaire ne paie
# pas son import (mesuré : démarrage complet ~0,29 s, voir rapport
# V6.5 interface).


def _env_port() -> int:
    raw = os.environ.get("IMPERIUM_PORT", "8787")
    try:
        return int(raw)
    except ValueError:
        print(f"IMPERIUM_PORT invalide : {raw!r} (nombre attendu).",
              file=sys.stderr)
        raise SystemExit(2)


def _make_cert(directory: str, force: bool) -> int:
    from .hardening55 import (HardeningError,
                              generate_self_signed_cert,
                              https_setup_instructions)
    folder = Path(directory)
    cert = folder / "imperium-cert.pem"
    key = folder / "imperium-key.pem"
    try:
        result = generate_self_signed_cert(cert, key, force=force)
    except (HardeningError, OSError) as exc:
        print(f"Génération du certificat impossible : {exc}", file=sys.stderr)
        return 2
    print(f"Certificat auto-signé généré ({result['algorithm']}, "
          f"valable jusqu'au {result['not_after']}) :")
    print(f"  certificat : {result['cert']}")
    print(f"  clé privée : {result['key']} (ne la partagez jamais)")
    print()
    print(https_setup_instructions(str(cert), str(key)))
    return 0


def _check_tls(cert: str, key: str, host: str) -> int:
    from .hardening55 import tls_diagnostic
    if not cert or not key:
        print("--check-tls exige --cert et --key.", file=sys.stderr)
        return 2
    names = ["localhost", "127.0.0.1"]
    if host and host not in names:
        names.append(host)
    report = tls_diagnostic(cert, key, hostnames=names)
    print(f"Certificat : {report['cert']}")
    print(f"Clé privée : {report['key']}")
    if report["subject"]:
        print(f"Sujet : {report['subject']}  Émetteur : {report['issuer']}")
    if report["san"]:
        print(f"Noms couverts (SAN) : {', '.join(report['san'])}")
    if report["not_after"]:
        print(f"Validité : {report['not_before']} → {report['not_after']} "
              f"({report['days_left']} jours restants)")
    print("Paire certificat/clé : "
          + ("chargée." if report["pair_loads"] else "NON chargée."))
    print("Poignée de main TLS de test : "
          + (f"réussie ({report['tls_version']})."
             if report["handshake_ok"] else "ÉCHEC."))
    for warning in report["warnings"]:
        print(f"Avertissement : {warning}")
    for error in report["errors"]:
        print(f"Erreur : {error}", file=sys.stderr)
    print("Diagnostic TLS : " + ("sain." if report["ok"] else "À CORRIGER."))
    return 0 if report["ok"] else 2


def main() -> None:
    """Lit les arguments de la ligne de commande et démarre le serveur.

    Entrées : arguments du processus (``--host``, ``--port``, ``--db``,
    ``--cert``/``--key``, ``--make-cert``, ``--check-tls``) et variables
    d'environnement ``IMPERIUM_*`` associées.
    Sortie : aucune ; le processus sert jusqu'à Ctrl+C, ou se termine
    avec un code d'erreur (2) si la configuration est invalide.
    Effets : peut générer un certificat, ouvrir la base SQLite, démarrer
    l'ordonnanceur et écouter sur le réseau local.
    """
    parser = argparse.ArgumentParser(
        prog="imperium_os",
        description=f"IMPERIUM OS v{__version__} — serveur local")
    parser.add_argument("--host", default=os.environ.get("IMPERIUM_HOST", "127.0.0.1"),
                        help="Adresse d'écoute (défaut : 127.0.0.1, local uniquement)")
    # default=None : IMPERIUM_PORT n'est lu qu'au démarrage réel.
    # Sinon une variable invalide casserait aussi --help, --make-cert
    # et --check-tls, qui n'ont pas besoin du port ; et un --port
    # explicite doit pouvoir corriger une variable invalide.
    parser.add_argument("--port", type=int, default=None,
                        help="Port d'écoute (défaut : 8787)")
    parser.add_argument("--db", default=os.environ.get("IMPERIUM_DB", "data/imperium.db"),
                        help="Chemin de la base SQLite (défaut : data/imperium.db)")
    parser.add_argument("--cert", default=os.environ.get("IMPERIUM_CERT", ""),
                        help="Certificat TLS (PEM) pour HTTPS local, avec --key")
    parser.add_argument("--key", default=os.environ.get("IMPERIUM_KEY", ""),
                        help="Clé privée TLS (PEM), avec --cert")
    parser.add_argument("--make-cert", metavar="DOSSIER", default="",
                        help="Génère un certificat auto-signé ECDSA dans "
                             "DOSSIER (imperium-cert.pem / imperium-key.pem) "
                             "puis s'arrête")
    parser.add_argument("--force", action="store_true",
                        help="Avec --make-cert : écrase un certificat existant")
    parser.add_argument("--check-tls", action="store_true",
                        help="Diagnostique la paire --cert/--key puis s'arrête")
    args = parser.parse_args()

    if args.make_cert:
        raise SystemExit(_make_cert(args.make_cert, args.force))
    if args.check_tls:
        raise SystemExit(_check_tls(args.cert, args.key, args.host))

    if args.port is None:
        args.port = _env_port()
    if bool(args.cert) != bool(args.key):
        parser.error("--cert et --key doivent être fournis ensemble.")
    if not 1 <= args.port <= 65535:
        parser.error(f"Port invalide : {args.port} (1 à 65535).")
    if not args.host or any(ord(c) < 33 for c in args.host):
        parser.error("Adresse d'écoute invalide.")

    # Valider la paire TLS AVANT d'ouvrir le port : erreur claire plutôt
    # qu'un traceback après liaison du socket.
    if args.cert:
        from .hardening55 import tls_diagnostic
        report = tls_diagnostic(args.cert, args.key,
                                hostnames=["localhost", "127.0.0.1", args.host])
        for warning in report["warnings"]:
            print(f"HTTPS : {warning}", file=sys.stderr)
        if not report["ok"]:
            for error in report["errors"]:
                print(f"HTTPS : {error}", file=sys.stderr)
            print("Démarrage refusé : corrigez le certificat ou générez-en "
                  "un avec « python -m imperium_os --make-cert data ».",
                  file=sys.stderr)
            raise SystemExit(2)

    # Avertissement honnête hors loopback : HTTP clair sur le réseau local.
    try:
        loopback = ipaddress.ip_address(args.host).is_loopback
    except ValueError:
        loopback = args.host in ("localhost",)
    if not loopback and not args.cert:
        print("ATTENTION : écoute hors de cette machine en HTTP clair. "
              "Votre mot de passe et vos sessions circuleront sans "
              "chiffrement sur le réseau local. N'utilisez ce mode que "
              "chez vous, ou activez HTTPS avec --cert/--key.",
              file=sys.stderr)

    from .web import serve
    try:
        server = serve(args.host, args.port, args.db)
    except OSError as exc:
        print(f"Démarrage impossible sur {args.host}:{args.port} : {exc}. "
              "Le port est peut-être déjà utilisé par une autre instance "
              "d'IMPERIUM OS.", file=sys.stderr)
        raise SystemExit(2)
    scheme = "http"
    if args.cert:
        try:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(args.cert, args.key)
            server.socket = context.wrap_socket(server.socket, server_side=True)
        except (ssl.SSLError, OSError) as exc:
            server.server_close()
            print(f"HTTPS impossible : {exc}", file=sys.stderr)
            raise SystemExit(2)
        scheme = "https"

    print(f"IMPERIUM OS v{__version__} — Ordinateur Impérial 7874 en ligne.")
    print(f"Interface : {scheme}://{args.host}:{args.port}/  (base : {args.db})")
    print(f"Centre final V10 : {scheme}://{args.host}:{args.port}/v10")
    print("Ctrl+C pour arrêter.")
    # Auto-vérification d'intégrité (V5) en parallèle du service :
    # lecture seule, Database est thread-safe (connexion par
    # opération) ; elle ne retarde plus la première réponse, ce qui
    # compte sur une grosse base (integrity_check linéaire). Le
    # résultat s'affiche dès qu'il est prêt, sans rien masquer.
    def _integrity_in_background():
        try:
            from .empire50 import V5Service
            report = V5Service(server.app.db).integrity_report()
        except Exception:
            return
        print("Intégrité de la base : "
              + ("saine." if report["ok"] else
                 "POINTS À VÉRIFIER — ouvrez Qualité et intégrité."),
              flush=True)

    import threading
    threading.Thread(target=_integrity_in_background,
                     name="imperium-integrite", daemon=True).start()
    scheduler = getattr(server.app, "scheduler", None)
    if scheduler is not None:
        try:
            scheduler.start()
            print("Ordonnanceur V7 actif (récurrences, rappels, rapports).")
        except Exception as exc:  # jamais bloquant pour le service web
            print(f"Ordonnanceur non démarré : {exc}", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt d'IMPERIUM OS. Les archives sont en sécurité.")
    finally:
        if scheduler is not None:
            try:
                scheduler.stop()
            except Exception:
                pass
        server.server_close()


if __name__ == "__main__":
    main()
