#!/usr/bin/env python3
"""
phone_photo_sync.py - Download photos/videos from an Android phone (SFTP server),
sort them by date into <destination>/YYYY/MM/ and, only if requested, delete
them from the phone after verifying their integrity.

Installation:
    pip install paramiko pillow

Examples:
    # Browse the phone to find the right paths
    python phone_photo_sync.py --host 192.168.1.50 --port 2222 --user phone --ls /

    # Dry run: download and sort, NOTHING is deleted
    python phone_photo_sync.py --host 192.168.1.50 --port 2222 --user phone \
        --dest ~/Foto --remote-dir /DCIM --remote-dir "/Android/media/com.whatsapp/WhatsApp/Media"

    # Download, verify and delete from the phone
    python phone_photo_sync.py ... --delete

Checks performed before every deletion:
    1. local file size == remote file size
    2. the remote file did not change during the download (size and mtime)
    3. (optional, --paranoid) SHA-256 of the re-read remote file == local SHA-256
    4. the final file in the destination folder exists and has the same SHA-256
"""

import argparse
import getpass
import hashlib
import logging
import posixpath
import re
import shutil
import sqlite3
import stat
import sys
from datetime import datetime
from pathlib import Path

import paramiko
from PIL import Image

MEDIA_EXT = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".dng",
    ".mp4", ".mov", ".3gp", ".mkv", ".avi", ".m4v",
}
EXIF_IFD = 0x8769
TAG_DATETIME_ORIGINAL = 36867
TAG_DATETIME = 306  # stored in the main IFD

# Matches IMG_20231215_101530.jpg, PXL_20231215_..., VID-20231215-WA0001.mp4, 2023-12-15 ...
FILENAME_DATE = re.compile(r"(?<!\d)(20\d{2}|19\d{2})[-_]?([01]\d)[-_]?([0-3]\d)(?!\d)")

log = logging.getLogger("sync")


# ----------------------------------------------------------------- utilities
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_remote(sftp, remote_path: str) -> str:
    h = hashlib.sha256()
    with sftp.open(remote_path, "rb") as f:
        f.prefetch()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def date_from_exif(path: Path):
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            raw = exif.get_ifd(EXIF_IFD).get(TAG_DATETIME_ORIGINAL) or exif.get(TAG_DATETIME)
        if raw:
            return datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass  # unsupported format (video, HEIC without plugin) or missing EXIF
    return None


def date_from_filename(name: str):
    m = FILENAME_DATE.search(name)
    if m:
        try:
            return datetime(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            pass
    return None


def pick_date(local_file: Path, original_name: str, remote_mtime: int):
    """Sources in order of reliability: EXIF -> date in file name -> remote mtime."""
    for source, d in (
        ("exif", date_from_exif(local_file)),
        ("nome", date_from_filename(original_name)),
    ):
        if d and 1990 <= d.year <= datetime.now().year + 1:
            return d, source
    return datetime.fromtimestamp(remote_mtime), "mtime"


# ----------------------------------------------------------------- database
def open_db(dest: Path) -> sqlite3.Connection:
    db = sqlite3.connect(dest / "transfer_log.sqlite")
    db.execute(
        """CREATE TABLE IF NOT EXISTS transferred (
            remote_path TEXT, size INTEGER, mtime INTEGER,
            sha256 TEXT, dest_path TEXT, deleted INTEGER DEFAULT 0,
            PRIMARY KEY (remote_path, size, mtime))"""
    )
    return db


# ----------------------------------------------------------------- SFTP
def connect(args):
    password = args.password or getpass.getpass(f"Password per {args.user}@{args.host}: ")
    client = paramiko.SSHClient()
    # Acceptable on a home LAN; in production, store and verify the host key.
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        args.host, port=args.port, username=args.user, password=password,
        timeout=15, allow_agent=False, look_for_keys=False,
    )
    return client, client.open_sftp()


def walk(sftp, path):
    try:
        entries = sftp.listdir_attr(path)
    except IOError as e:
        log.warning("Impossibile leggere %s: %s", path, e)
        return
    for e in entries:
        if e.filename.startswith("."):  # skip .thumbnails, .Statuses, .trashed-...
            continue
        full = posixpath.join(path, e.filename)
        if stat.S_ISDIR(e.st_mode):
            yield from walk(sftp, full)
        elif stat.S_ISREG(e.st_mode) and Path(e.filename).suffix.lower() in MEDIA_EXT:
            yield full, e


# ----------------------------------------------------------------- core
def unique_target(folder: Path, name: str, sha: str):
    """Return (path, is_duplicate). If a file with the same content exists, it is a duplicate."""
    target = folder / name
    n = 1
    while target.exists():
        if target.stat().st_size and sha256_file(target) == sha:
            return target, True
        target = folder / f"{Path(name).stem}_{n}{Path(name).suffix}"
        n += 1
    return target, False


def process_file(sftp, db, remote_path, attr, args, dest: Path, tmp_dir: Path):
    size, mtime = attr.st_size, int(attr.st_mtime)
    name = posixpath.basename(remote_path)

    row = db.execute(
        "SELECT sha256, dest_path, deleted FROM transferred WHERE remote_path=? AND size=? AND mtime=?",
        (remote_path, size, mtime),
    ).fetchone()
    if row and row[2]:
        return "gia_cancellato"

    # --- 1. download (or reuse a copy that was already verified) -------------
    if row and Path(row[1]).exists():
        sha, final = row[0], Path(row[1])
        status = "gia_scaricato"
    else:
        tmp = tmp_dir / (hashlib.md5(remote_path.encode()).hexdigest() + ".part")
        sftp.get(remote_path, str(tmp))

        # --- 2. integrity checks ---------------------------------------------
        if tmp.stat().st_size != size:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"dimensione locale diversa da quella remota ({name})")
        now = sftp.stat(remote_path)
        if now.st_size != size or int(now.st_mtime) != mtime:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"il file remoto e' cambiato durante il download ({name})")
        sha = sha256_file(tmp)
        if args.paranoid and sha256_remote(sftp, remote_path) != sha:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"hash remoto diverso da quello locale ({name})")

        # --- 3. classification by date ---------------------------------------
        when, source = pick_date(tmp, name, mtime)
        folder = dest / f"{when:%Y}" / f"{when:%m}"
        folder.mkdir(parents=True, exist_ok=True)
        final, duplicate = unique_target(folder, name, sha)
        if duplicate:
            tmp.unlink(missing_ok=True)
            status = "duplicato"
        else:
            shutil.move(str(tmp), str(final))
            status = f"scaricato (data da {source})"

        if not final.exists() or final.stat().st_size != size:
            raise RuntimeError(f"copia finale non valida ({final})")
        db.execute(
            "INSERT OR REPLACE INTO transferred VALUES (?,?,?,?,?,0)",
            (remote_path, size, mtime, sha, str(final)),
        )
        db.commit()

    # --- 4. deletion (only with --delete) ------------------------------------
    if args.delete:
        # Re-verify everything right before deleting: the local copy may have
        # been moved/altered since the download, or the remote file may have changed.
        if not final.exists() or sha256_file(final) != sha:
            raise RuntimeError(f"copia locale non verificabile, NON cancello ({name})")
        now = sftp.stat(remote_path)
        if now.st_size != size or int(now.st_mtime) != mtime:
            raise RuntimeError(f"file remoto modificato, NON cancello ({name})")
        sftp.remove(remote_path)
        db.execute(
            "UPDATE transferred SET deleted=1 WHERE remote_path=? AND size=? AND mtime=?",
            (remote_path, size, mtime),
        )
        db.commit()
        status += " + cancellato"
    return status


def main():
    p = argparse.ArgumentParser(description="Scarica, ordina per data e (opz.) cancella foto da un telefono via SFTP.")
    p.add_argument("--host", required=True)
    p.add_argument("--port", type=int, default=22)
    p.add_argument("--user", required=True)
    p.add_argument("--password", help="se omessa, viene chiesta in modo interattivo")
    p.add_argument("--dest", type=Path, default=Path.home() / "FotoTelefono")
    p.add_argument("--remote-dir", action="append", default=[],
                   help="cartella remota da scansionare (ripetibile)")
    p.add_argument("--ls", metavar="PATH", help="elenca una cartella remota ed esce")
    p.add_argument("--delete", action="store_true",
                   help="elimina dal telefono i file verificati (senza questa opzione non cancella mai)")
    p.add_argument("--paranoid", action="store_true",
                   help="rilegge il file remoto per confrontare lo SHA-256 (raddoppia il traffico)")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("paramiko").setLevel(logging.WARNING)

    client, sftp = connect(args)
    try:
        if args.ls:
            for e in sorted(sftp.listdir_attr(args.ls), key=lambda x: x.filename):
                kind = "DIR " if stat.S_ISDIR(e.st_mode) else "FILE"
                print(f"{kind} {e.filename}")
            return 0

        if not args.remote_dir:
            p.error("indica almeno una --remote-dir (usa --ls / per esplorare)")

        dest = args.dest.expanduser()
        tmp_dir = dest / ".incoming"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        db = open_db(dest)

        counts = {"ok": 0, "errori": 0}
        for root in args.remote_dir:
            log.info("Scansione %s", root)
            for remote_path, attr in walk(sftp, root):
                try:
                    status = process_file(sftp, db, remote_path, attr, args, dest, tmp_dir)
                    counts["ok"] += 1
                    log.info("%-45s %s", posixpath.basename(remote_path)[:45], status)
                except (paramiko.SSHException, EOFError, ConnectionError) as e:
                    # Connection lost: stop here; a re-run resumes thanks to the database.
                    log.error("Connessione persa (%s). Interrompo: rilancia lo script per riprendere.", e)
                    return 2
                except Exception as e:
                    # A single bad file must not stop the whole run.
                    counts["errori"] += 1
                    log.error("%s: %s", remote_path, e)

        log.info("Fine: %d elaborati, %d errori.", counts["ok"], counts["errori"])
        if not args.delete:
            log.info("Modalita' prova: nessun file e' stato cancellato dal telefono.")
        return 1 if counts["errori"] else 0
    finally:
        sftp.close()
        client.close()


if __name__ == "__main__":
    sys.exit(main())