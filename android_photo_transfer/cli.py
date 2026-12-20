import argparse
import logging
import posixpath
import stat

import paramiko
from pathlib import Path

from .database import open_db
from .sftp import connect, walk
from .transfer import process_file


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

    client, sftp = connect(args)
    try:
        if args.ls:
            for entry in sorted(sftp.listdir_attr(args.ls), key=lambda item: item.filename):
                kind = "DIR " if stat.S_ISDIR(entry.st_mode) else "FILE"
                print(f"{kind} {entry.filename}")
            return 0

        if not args.remote_dir:
            parser.error("indica almeno una --remote-dir (usa --ls / per esplorare)")

        dest = args.dest.expanduser()
        tmp_dir = dest / ".incoming"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        db = open_db(dest)

        counts = {"ok": 0, "errori": 0}
        for root in args.remote_dir:
            logging.getLogger("sync").info("Scansione %s", root)
            for remote_path, attr in walk(sftp, root):
                try:
                    status = process_file(sftp, db, remote_path, attr, args, dest, tmp_dir)
                    counts["ok"] += 1
                    logging.getLogger("sync").info(
                        "%-45s %s", posixpath.basename(remote_path)[:45], status
                    )
                except (paramiko.SSHException, EOFError, ConnectionError) as error:
                    logging.getLogger("sync").error(
                        "Connessione persa (%s). Interrompo: rilancia lo script per riprendere.",
                        error,
                    )
                    return 2
                except Exception as error:
                    counts["errori"] += 1
                    logging.getLogger("sync").error("%s: %s", remote_path, error)

        logging.getLogger("sync").info(
            "Fine: %d elaborati, %d errori.", counts["ok"], counts["errori"]
        )
        if not args.delete:
            logging.getLogger("sync").info(
                "Modalita' prova: nessun file e' stato cancellato dal telefono."
            )
        return 1 if counts["errori"] else 0
    finally:
        sftp.close()
        client.close()