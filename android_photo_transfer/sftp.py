import getpass
import posixpath
import stat

import paramiko
from pathlib import Path

from .constants import MEDIA_EXT


def connect(args):
    password = args.password or getpass.getpass(f"Password per {args.user}@{args.host}: ")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        args.host, port=args.port, username=args.user, password=password,
        timeout=15, allow_agent=False, look_for_keys=False,
    )
    return client, client.open_sftp()


def walk(sftp, path):
    try:
        entries = sftp.listdir_attr(path)
    except IOError as error:
        import logging

        logging.getLogger("sync").warning("Impossibile leggere %s: %s", path, error)
        return
    for entry in entries:
        if entry.filename.startswith("."):
            continue
        full_path = posixpath.join(path, entry.filename)
        if stat.S_ISDIR(entry.st_mode):
            yield from walk(sftp, full_path)
        elif stat.S_ISREG(entry.st_mode) and Path(entry.filename).suffix.lower() in MEDIA_EXT:
            yield full_path, entry