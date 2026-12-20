import argparse
import logging

from pathlib import Path

from .i18n import _
from .runner import run


def main():
    parser = argparse.ArgumentParser(
        description=_("Download and sort photos from a phone over SFTP, optionally deleting them afterward.")
    )
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=22)
    parser.add_argument("--user", required=True)
    parser.add_argument("--password", help=_("Prompt interactively if omitted"))
    parser.add_argument("--dest", type=Path, default=Path.home() / "AndroidPhotos")
    parser.add_argument("--remote-dir", action="append", default=[],
                        help=_("Remote folder to scan (can be repeated)"))
    parser.add_argument("--ls", metavar="PATH", help=_("List a remote folder and exit"))
    parser.add_argument("--delete", action="store_true",
                        help=_("Delete verified files from the phone (otherwise, files are never deleted)"))
    parser.add_argument("--paranoid", action="store_true",
                        help=_("Re-read remote files and compare SHA-256 (doubles traffic)"))
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("paramiko").setLevel(logging.WARNING)

    if not args.ls and not args.remote_dir:
        parser.error(_("Specify at least one --remote-dir (use --ls / to explore)"))
    return run(args, on_message=print if args.ls else None)