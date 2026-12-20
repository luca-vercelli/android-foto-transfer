import argparse
import logging

from pathlib import Path

from .runner import run


def main():
    parser = argparse.ArgumentParser(
        description="Scarica, ordina per data e (opz.) cancella foto da un telefono via SFTP."
    )
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=22)
    parser.add_argument("--user", required=True)
    parser.add_argument("--password", help="se omessa, viene chiesta in modo interattivo")
    parser.add_argument("--dest", type=Path, default=Path.home() / "FotoTelefono")
    parser.add_argument("--remote-dir", action="append", default=[],
                        help="cartella remota da scansionare (ripetibile)")
    parser.add_argument("--ls", metavar="PATH", help="elenca una cartella remota ed esce")
    parser.add_argument("--delete", action="store_true",
                        help="elimina dal telefono i file verificati (senza questa opzione non cancella mai)")
    parser.add_argument("--paranoid", action="store_true",
                        help="rilegge il file remoto per confrontare lo SHA-256 (raddoppia il traffico)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("paramiko").setLevel(logging.WARNING)

    if not args.ls and not args.remote_dir:
        parser.error("indica almeno una --remote-dir (usa --ls / per esplorare)")
    return run(args, on_message=print if args.ls else None)