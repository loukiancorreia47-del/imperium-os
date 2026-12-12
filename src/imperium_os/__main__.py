"""Point d'entrée : python -m imperium_os [--host H] [--port P] [--db CHEMIN]."""
from __future__ import annotations

import argparse
import os

from .web import serve


def main() -> None:
    parser = argparse.ArgumentParser(prog="imperium_os",
                                     description="IMPERIUM OS v2.0 — serveur local")
    parser.add_argument("--host", default=os.environ.get("IMPERIUM_HOST", "127.0.0.1"),
                        help="Adresse d'écoute (défaut : 127.0.0.1, local uniquement)")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("IMPERIUM_PORT", "8787")),
                        help="Port d'écoute (défaut : 8787)")
    parser.add_argument("--db", default=os.environ.get("IMPERIUM_DB", "data/imperium.db"),
                        help="Chemin de la base SQLite (défaut : data/imperium.db)")
    args = parser.parse_args()

    server = serve(args.host, args.port, args.db)
    print("IMPERIUM OS v2.0 — Ordinateur Impérial 7874 en ligne.")
    print(f"Interface : http://{args.host}:{args.port}/  (base : {args.db})")
    print("Ctrl+C pour arrêter.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt d'IMPERIUM OS. Les archives sont en sécurité.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
