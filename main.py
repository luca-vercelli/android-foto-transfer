#!/usr/bin/env python3
"""Compatibility entrypoint for running the transfer tool from the repository."""

from android_photo_transfer.cli import main


if __name__ == "__main__":
    raise SystemExit(main())