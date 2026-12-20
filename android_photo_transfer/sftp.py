import getpass
import posixpath
import stat

import paramiko
from pathlib import Path

from .constants import MEDIA_EXT
from .errors import describe_remote_error
from .i18n import _


def connect(args):
    password = args.password or getpass.getpass(
        _("Password for {user}@{host}: ").format(user=args.user, host=args.host)
    )
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        args.host, port=args.port, username=args.user, password=password,
        timeout=15, allow_agent=False, look_for_keys=False,
    )
    return client, client.open_sftp()


def walk(sftp, path, on_warning=None):
    try:
        entries = sftp.listdir_attr(path)
    except IOError as error:
        message = describe_remote_error(error, path)
        if on_warning:
            on_warning(message)
        else:
            import logging

            logging.getLogger("sync").warning(message)
        return
    for entry in entries:
        if entry.filename.startswith("."):
            continue
        full_path = posixpath.join(path, entry.filename)
        mode = entry.st_mode or 0
        if not stat.S_ISDIR(mode) and not stat.S_ISREG(mode):
            try:
                mode = sftp.stat(full_path).st_mode or mode
            except IOError as error:
                if Path(entry.filename).suffix.lower() not in MEDIA_EXT:
                    message = describe_remote_error(error, full_path)
                    if on_warning:
                        on_warning(message)
                    else:
                        import logging

                        logging.getLogger("sync").warning(message)
        if stat.S_ISDIR(mode):
            yield from walk(sftp, full_path, on_warning)
        elif (
            Path(entry.filename).suffix.lower() in MEDIA_EXT
            and (stat.S_ISREG(mode) or not stat.S_IFMT(mode))
        ):
            yield full_path, entry