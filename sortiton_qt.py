#!/usr/bin/env python3
"""Sortiton for Linux - Qt entry point (PySide6).

Same logic as sortiton.py; this script only starts the graphical window.
PySide6 is installed with the package, ffmpeg is a system requirement.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Makes the folder importable when the script runs from somewhere else.
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sortiton.gui_qt.launch import main  # noqa: E402  (after the sys.path entry)


if __name__ == "__main__":
    raise SystemExit(main())
