# android photo transfer
Transfer and organize photo from device to PC

Download photos and videos from an Android phone over SFTP, sort them by date
into `YYYY/MM/` folders on your computer, and (optionally) delete them from the
phone once the copy has been verified.

Works on Windows and Linux (and macOS). Requires Python 3.9+.

## How it works

1. The phone runs an SFTP server app (for example Primitive FTPd, with SFTP
   enabled) and is on the same Wi-Fi network as the computer.
2. The script connects, scans the remote folders you choose, and downloads
   every photo/video it finds.
3. Each file is verified, then placed in `<dest>/YYYY/MM/` using the best date
   available:
   - EXIF `DateTimeOriginal` (or `DateTime`) for photos
   - the date in the file name (e.g. `IMG_20231215_101530.jpg`,
     `VID-20231215-WA0001.mp4`), useful for WhatsApp media and videos
   - the remote modification time as a last resort
4. Only with `--delete`, files that passed every check are removed from the phone.

## Installation

```bash
python3 -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows:     .venv\Scripts\activate
python -m pip install -e .
```

Start the graphical interface with:

```bash
android-photo-transfer-gui
```

GUI preferences are saved in a SQLite database under the operating system's
user configuration directory. The SFTP password is kept only for the current
session and is never written to that database.

## Translations

English is the source language. The application uses gettext catalogs stored at
`android_photo_transfer/locales/<locale>/LC_MESSAGES/android_photo_transfer.mo`.
Create or update a locale catalog from the template, then compile it before
packaging. The Italian catalog is available in `po/it.po`. To add another
locale, for example French:

```bash
xgettext --language=Python --keyword=_ --from-code=UTF-8 \
  --package-name=android-photo-transfer --output=po/android_photo_transfer.pot \
  android_photo_transfer/*.py
msginit --input=po/android_photo_transfer.pot --locale=fr --output=po/fr.po
mkdir -p android_photo_transfer/locales/fr/LC_MESSAGES
msgfmt --check --output-file=android_photo_transfer/locales/fr/LC_MESSAGES/android_photo_transfer.mo po/fr.po
```

## Phone setup

1. Install an SFTP server app on the phone (make sure it supports **SFTP**,
   not only plain FTP). We suggest **Primitive FTPd**.
2. Grant it the **"All files access"** permission in Android settings, so it
   can see DCIM and WhatsApp folders.
3. Disable battery optimization for the app, otherwise the server may be
   suspended mid-transfer (common on Xiaomi, Samsung, Huawei).
4. Start the server and note the IP address, port, username and password it shows.

## Usage

Explore the phone to find the right folders (paths depend on the app):

```bash
android-photo-transfer --host 192.168.1.50 --port 2222 --user phone --ls /
```

Dry run (download and sort, **nothing is deleted**):

```bash
android-photo-transfer --host 192.168.1.50 --port 2222 --user phone \
    --dest ~/Photos \
    --remote-dir /DCIM \
    --remote-dir "/Android/media/com.whatsapp/WhatsApp/Media"
```

Download, verify and delete from the phone:

```bash
android-photo-transfer ... --delete
```

If `--password` is omitted, it is asked interactively (recommended, so it does
not end up in your shell history).

### Options

| Option | Description |
|---|---|
| `--host`, `--port`, `--user` | SFTP connection details (`--port` defaults to 22) |
| `--password` | Password; prompted if omitted |
| `--dest` | Destination folder (default: `~/AndroidPhotos`) |
| `--remote-dir` | Remote folder to scan; can be repeated |
| `--ls PATH` | List a remote folder and exit |
| `--delete` | Delete verified files from the phone. Without it, nothing is ever deleted |
| `--paranoid` | Also re-read the remote file and compare SHA-256 (doubles the traffic) |
| `-v` | Verbose logging |

## Safety checks before deleting

A file is deleted from the phone only if **all** of these pass:

1. Local size equals remote size.
2. The remote file did not change during the download (size and mtime).
3. With `--paranoid`: the SHA-256 of the re-read remote file equals the local one.
4. The final file in the destination exists and has the same SHA-256 as the download.

The checks are repeated right before the deletion. If any of them fails, the
file is kept on the phone and the error is logged.

## Resuming and duplicates

A SQLite log (`<dest>/transfer_log.sqlite`) records every transferred file, so
you can interrupt the script and run it again: finished files are skipped. If an
identical file already exists in the destination, it is detected as a duplicate
and not copied again. Same name but different content gets a `_1`, `_2` suffix.
Partial downloads live in `<dest>/.incoming/` until verified.

Exit codes: `0` success, `1` some files failed, `2` connection lost.

## Limitations

- **HEIC/HEIF**: EXIF dates are not read unless you install `pillow-heif` and
  register it in the script (`from pillow_heif import register_heif_opener;
  register_heif_opener()`). Otherwise the file name or modification time is used.
- **Host key**: unknown SSH host keys are accepted automatically. This is fine
  on a home LAN; for anything else, store and verify the host key.
- **Remote hash**: plain SFTP has no hash command, so without `--paranoid` the
  remote check relies on size and modification time plus the local SHA-256.
- **Gallery**: after deleting via SFTP, the phone gallery may show ghost
  thumbnails until Android rescans its media index (e.g. after a reboot).
- **WhatsApp**: deleting local media does not delete the chat messages; WhatsApp
  will show the media as unavailable.
- **Connection loss**: the script stops and must be re-run; it does not
  reconnect automatically.
- **Security**: use SFTP (not FTP), set a strong password, and stop the server
  on the phone when you are done.
