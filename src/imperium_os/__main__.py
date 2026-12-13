"""Point d'entrée : python -m imperium_os [--host H] [--port P] [--db CHEMIN]
[--cert CERT.pem --key CLE.pem pour HTTPS local]."""
from __future__ import annotations

import argparse
import ipaddress
import os
import ssl
import sys

from . import __version__
from .web import serve


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="imperium_os",
        description=f"IMPERIUM OS v{__version__} — serveur local")
    parser.add_argument("--host", default=os.environ.get("IMPERIUM_HOST", "127.0.0.1"),
                        help="Adresse d'écoute (défaut : 127.0.0.1, local uniquement)")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("IMPERIUM_PORT", "8787")),
                        help="Port d'écoute (défaut : 8787)")
    parser.add_argument("--db", default=os.environ.get("IMPERIUM_DB", "data/imperium.db"),
                        help="Chemin de la base SQLite (défaut : data/imperium.db)")
    parser.add_argument("--cert", default=os.environ.get("IMPERIUM_CERT", ""),
                        help="Certificat TLS (PEM) pour HTTPS local, avec --key")
    parser.add_argument("--key", default=os.environ.get("IMPERIUM_KEY", ""),
                        help="Clé privée TLS (PEM), avec --cert")
    args = parser.parse_args()

    if bool(args.cert) != bool(args.key):
        parser.error("--cert et --key doivent être fournis ensemble.")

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

    server = serve(args.host, args.port, args.db)
    scheme = "http"
    if args.cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert, args.key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        scheme = "https"

    # Auto-vérification d'intégrité au démarrage (V5).
    report = None
    try:
        from .empire50 import V5Service
        report = V5Service(server.app.db).integrity_report()
    except Exception:
        report = None
    print(f"IMPERIUM OS v{__version__} — Ordinateur Impérial 7874 en ligne.")
    if report is not None:
        print("Intégrité de la base : "
              + ("saine." if report["ok"] else
                 "POINTS À VÉRIFIER — ouvrez Qualité et intégrité."))
    print(f"Interface : {scheme}://{args.host}:{args.port}/  (base : {args.db})")
    print("Ctrl+C pour arrêter.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt d'IMPERIUM OS. Les archives sont en sécurité.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
