#!/usr/bin/env python3
"""Take the README screenshot on a throw-away demo library.

    tools/screenshot.sh
    SORTITON_SHOT_DIR=/tmp/… python3 tools/make_screenshots.py

Starts the real window on a synthetic folder, runs a preview and stores it as
``assets/screenshot.png``. Everything is synthetic - the image is committed, so
it must never show a real collection or a home directory. Qt grabs the window
itself, so only Sortiton can end up in the picture and no display or external
screenshot tool is needed. Needs ffmpeg.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 6 albums x 20 tracks = 120 files. Placeholder names, deliberately messy tags
# so the preview has something to show.
ALBUMS: tuple[tuple[str, str], ...] = (
    ("Greatest  Demo", "Sample Band"),
    ("First Album", "DEMO ORCHESTRA"),
    ("Second Album", "Example Crew"),
    ("Third Album", "Sample Band"),
    ("Fourth Album", "DEMO ORCHESTRA"),
    ("Fifth Album", "Example Crew"),
)
TRACKS_PER_ALBUM = 20
DOUBLE_SPACED_TRACKS = (3, 11, 17)     # titles that need whitespace cleanup
GENRES = ("jpop", "rock; pop", "kpop", "vtuber", "J Pop", "j-rock", "jrock",
          "k-pop", "cpop", "vocaloid")

DEMO_RULES = """\
# Demo rules for the screenshot (synthetic names only).
[Artist]
DEMO ORCHESTRA = Demo Orchestra

[Artist Regex]
(?i)\\bexample\\s+crew\\b = Example Crew

[Genre]
rock = Rock
pop = Pop

[Protected]
Example & Co
"""


def build_library(music: Path) -> int:
    """Create the demo files (kept when the folder is already filled)."""
    if music.is_dir() and any(music.glob("*.mp3")):
        return len(list(music.glob("*.mp3")))

    music.mkdir(parents=True, exist_ok=True)
    number = 0
    for album, artist in ALBUMS:
        for index in range(1, TRACKS_PER_ALBUM + 1):
            number += 1
            title = f"Track {index:02d}"
            if index in DOUBLE_SPACED_TRACKS:
                title = f"Track  {index:02d}"
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                 "-i", "anullsrc=r=44100:cl=mono", "-t", "0.3",
                 "-metadata", f"artist={artist}",
                 "-metadata", f"title={title}",
                 "-metadata", f"album={album}",
                 "-metadata", f"genre={GENRES[number % len(GENRES)]}",
                 str(music / f"{number:03d} {title}.mp3")],
                check=True)
    return number


def shoot(work: Path) -> bool:
    """Build the window on the demo library, run a preview and store it.

    Qt grabs the window directly: the picture cannot contain another program
    and the tool works on a headless machine.
    """
    music = work / "Music"
    library = work / "Library"
    os.environ.update({
        # A throw-away HOME makes the folder fields read as ~/Music and
        # ~/Library; the temporary directory stays out of the picture.
        "HOME": str(work),
        "SORTITON_FOLDER": str(music),
        "SORTITON_TARGET": str(library),
        "SORTITON_RULES": str(work / "my_rules.ini"),
        "SORTITON_LOG_DIR": str(work / "logs"),
        "SORTITON_BACKUP_DIR": str(work / "backups"),
        "SORTITON_SETTINGS": str(work / "settings.ini"),
        # The screenshot is English; a SORTITON_LANG of the caller must not
        # leak into the picture.
        "SORTITON_LANG": "en",
        "SORTITON_THEME": "dark",
        "SORTITON_NO_WINDOW_STATE": "1",
        # A direct grab needs no compositor; this also works over SSH.
        "QT_QPA_PLATFORM": "offscreen",
    })
    library.mkdir(parents=True, exist_ok=True)
    (work / "my_rules.ini").write_text(DEMO_RULES, encoding="utf-8")
    (work / "settings.ini").write_text("[general]\nbackup = true\n",
                                       encoding="utf-8")

    sys.path.insert(0, str(ROOT))
    from PySide6.QtWidgets import QApplication  # noqa: PLC0415 (env is set now)
    from sortiton import palette, settings     # noqa: PLC0415
    from sortiton.gui_qt import theme          # noqa: PLC0415
    from sortiton.gui_qt.window import MainWindow  # noqa: PLC0415

    settings.apply_language()
    app = QApplication([])
    app.setApplicationName("Sortiton")
    theme.apply(app, palette.resolve_theme())

    window = MainWindow()
    window.resize(1456, 1008)
    window.show()
    app.processEvents()

    def wait_for(worker, deadline: float) -> None:
        while worker.running and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.05)
        app.processEvents()

    deadline = time.monotonic() + 120
    # The startup scan still runs on the first page; let it finish, then build
    # the all-in-one preview with both folders and readable home paths.
    wait_for(window.scanner, deadline)
    window._show_page("all")                 # noqa: SLF001
    widgets = window._pages["all"]
    widgets["source"].setText("~/Music")
    widgets["target"].setText("~/Library")
    window._refresh_folder_stats("all")      # noqa: SLF001
    wait_for(window.scanner, deadline)
    window._run_core("all", False)           # noqa: SLF001
    wait_for(window.runner, deadline)
    time.sleep(0.5)

    target = ROOT / "assets" / "screenshot.png"
    window.repaint()
    app.processEvents()
    pixmap = window.grab()
    taken = not pixmap.isNull() and pixmap.save(str(target), "PNG")
    print(f"  window {pixmap.width()}x{pixmap.height()}")
    print(f"  {'ok ' if taken else 'FAIL'} {target.relative_to(ROOT)}")
    window.close()
    return taken


def main() -> int:
    work = Path(os.environ.get("SORTITON_SHOT_DIR", "")
                or tempfile.mkdtemp(prefix="sortiton-shot-"))
    work.mkdir(parents=True, exist_ok=True)
    count = build_library(work / "Music")
    print(f"demo library: {work / 'Music'} ({count} files)")
    if not shoot(work):
        print("  no screenshot written; ffmpeg and PySide6 are required", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
