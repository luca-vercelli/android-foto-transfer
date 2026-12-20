import gettext
from pathlib import Path


DOMAIN = "android_photo_transfer"
LOCALE_DIR = Path(__file__).parent / "locales"

gettext.bindtextdomain(DOMAIN, str(LOCALE_DIR))
gettext.textdomain(DOMAIN)

_translation = gettext.translation(DOMAIN, localedir=LOCALE_DIR, fallback=True)
_ = _translation.gettext
