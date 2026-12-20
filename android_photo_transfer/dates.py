import re
from datetime import datetime
from pathlib import Path

from PIL import Image

from .i18n import _

EXIF_IFD = 0x8769
TAG_DATETIME_ORIGINAL = 36867
TAG_DATETIME = 306

FILENAME_DATE = re.compile(r"(?<!\d)(20\d{2}|19\d{2})[-_]?([01]\d)[-_]?([0-3]\d)(?!\d)")


def date_from_exif(path: Path):
    try:
        with Image.open(path) as image:
            exif = image.getexif()
            raw = exif.get_ifd(EXIF_IFD).get(TAG_DATETIME_ORIGINAL) or exif.get(TAG_DATETIME)
        if raw:
            return datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass
    return None


def date_from_filename(name: str):
    match = FILENAME_DATE.search(name)
    if match:
        try:
            return datetime(int(match[1]), int(match[2]), int(match[3]))
        except ValueError:
            pass
    return None


def pick_date(local_file: Path, original_name: str, remote_mtime: int):
    """Use EXIF, then the filename, then the remote modification time."""
    for source, date in (
        ("exif", date_from_exif(local_file)),
        (_("filename"), date_from_filename(original_name)),
    ):
        if date and 1990 <= date.year <= datetime.now().year + 1:
            return date, source
    return datetime.fromtimestamp(remote_mtime), "mtime"