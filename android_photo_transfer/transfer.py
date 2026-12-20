import hashlib
import posixpath
import shutil
from pathlib import Path

from .dates import pick_date
from .hashing import sha256_file, sha256_remote


def unique_target(folder: Path, name: str, sha: str):
    """Return (path, is_duplicate), checking existing files by content."""
    target = folder / name
    suffix = 1
    while target.exists():
        if target.stat().st_size and sha256_file(target) == sha:
            return target, True
        target = folder / f"{Path(name).stem}_{suffix}{Path(name).suffix}"
        suffix += 1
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

    if row and Path(row[1]).exists():
        sha, final = row[0], Path(row[1])
        status = "gia_scaricato"
    else:
        tmp = tmp_dir / (hashlib.md5(remote_path.encode()).hexdigest() + ".part")
        sftp.get(remote_path, str(tmp))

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

    if args.delete:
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