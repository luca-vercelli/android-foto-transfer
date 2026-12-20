import logging
import posixpath
import stat
from pathlib import Path

import paramiko

from .database import open_db
from .errors import describe_remote_error
from .i18n import _
from .sftp import connect, walk
from .transfer import process_file

log = logging.getLogger("sync")


def run(args, on_progress=None, on_message=None):
    def report(message):
        if on_message:
            on_message(message)
        else:
            log.info(message)

    if on_progress:
        on_progress(0, 0, _("Connecting to device..."))
    client, sftp = connect(args)
    db = None
    try:
        if args.ls:
            try:
                entries = sorted(sftp.listdir_attr(args.ls), key=lambda item: item.filename)
            except OSError as error:
                report(describe_remote_error(error, args.ls))
                return 1
            for entry in entries:
                kind = "DIR " if stat.S_ISDIR(entry.st_mode) else "FILE"
                report(f"{kind} {entry.filename}")
            if on_progress:
                on_progress(1, 1, _("Listed {count} items").format(count=len(entries)))
            return 0

        dest = args.dest.expanduser()
        tmp_dir = dest / ".incoming"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        db = open_db(dest)

        files = []
        scan_errors = 0

        def scan_warning(message):
            nonlocal scan_errors
            scan_errors += 1
            report(message)

        for root in args.remote_dir:
            report(_("Scanning {path}").format(path=root))
            files.extend(walk(sftp, root, scan_warning) or [])

        total = len(files)
        report(_("Found {count} media files").format(count=total))
        if on_progress:
            on_progress(0, total, _("0 of {total} files").format(total=total))

        ok = 0
        errors = scan_errors
        for index, (remote_path, attr) in enumerate(files, start=1):
            try:
                status = process_file(sftp, db, remote_path, attr, args, dest, tmp_dir)
                ok += 1
                report(_("{name}: {status}").format(name=posixpath.basename(remote_path), status=status))
            except (paramiko.SSHException, EOFError, ConnectionError) as error:
                report(_("Connection lost ({error}). Stopping; run again to resume.").format(error=error))
                return 2
            except Exception as error:
                errors += 1
                if isinstance(error, OSError):
                    report(describe_remote_error(error, remote_path))
                else:
                    report(_("{path}: {error}").format(path=remote_path, error=error))
            finally:
                if on_progress:
                    on_progress(index, total, _("{current} of {total} files").format(current=index, total=total))

        report(_("Finished: {processed} processed, {errors} errors.").format(processed=ok, errors=errors))
        if not args.delete:
            report(_("Dry run: no files were deleted from the phone."))
        return 1 if errors else 0
    finally:
        if db is not None:
            db.close()
        sftp.close()
        client.close()