"""Shared imports and helpers for the test suite."""

# pylint: disable=unused-import

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest  # noqa: F401  (some tests skip explicitly)

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

import sortiton as ms  # noqa: E402
from sortiton import config, files, i18n, journal, output, rules, settings  # noqa: E402
from sortiton.tags import probe_tags, write_tags  # noqa: E402
from sortiton.tasks import cmd_restore  # noqa: E402


def check(name: str, ok: bool, detail: str = "") -> None:
    """Assert one named condition; the name is what a failure reports."""
    if not ok:
        raise AssertionError(f"{name}: {detail}" if detail else name)


def current_stats(kind: str) -> dict:
    """Return counters from the run context installed by conftest."""
    context = output.current_run_context()
    assert context is not None, "conftest must install a RunContext"
    return context.last_stats(kind)


def skip(name: str, detail: str = "") -> None:
    """Report an optional check that cannot run in this test session.

    Unlike ``pytest.skip``, this does not stop the enclosing test: remaining
    checks continue, and the omission is recorded in the log.
    """
    print(f"  [skip] {name}{(' - ' + detail) if detail else ''}")


KEY_RE = re.compile(r"""i18n\.t(?:_count)?\(\s*["']([A-Za-z0-9_.-]+)["']""")

_INFO_TO_RECORD = {"artist": "artist", "album_artist": "albumartist", "album": "album",
                   "title": "title", "genre": "genre", "track": "track",
                   "disc": "disc", "year": "year"}

class _FakeTTY:
    """A stream that claims to be a terminal and records what was written."""

    def __init__(self) -> None:
        self.text = ""

    def write(self, data: str) -> int:
        self.text += data
        return len(data)

    def flush(self) -> None:
        """No-op: nothing is buffered."""

    def isatty(self) -> bool:
        return True

class _FrozenClock(datetime):
    """A clock that stands still, so two runs start in the same second."""

    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 1, 12, 0, 0)

def _load_export_helper():
    """Load ``tests/export_golden.py`` by path (it is not an installed module)."""
    target = BASE / "tests" / "export_golden.py"
    spec = importlib.util.spec_from_file_location("export_golden", target)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def _export_texts(directory: Path, helper,
                  keep: tuple[str, ...] = ()) -> dict[str, str]:
    """Normalized text of every stored file, optionally limited to a prefix.

    The ownership manifest (``.sortiton-export.json``) belongs to the run, not
    the report, so it is excluded from golden comparisons.
    """
    texts: dict[str, str] = {}
    for path in sorted(directory.iterdir()):
        if path.name.startswith("."):
            continue
        if path.is_file() and (not keep or path.name.startswith(keep)):
            texts[path.name] = helper.normalize_export_text(
                path.read_text(encoding="utf-8"))
    return texts

def _first_difference(left: dict[str, str], right: dict[str, str]) -> str:
    """Name the first differing file, so a failure stays readable."""
    if sorted(left) != sorted(right):
        return f"files: {sorted(left)} != {sorted(right)}"
    for name in sorted(left):
        if left[name] != right[name]:
            return f"first difference in {name}"
    return ""

def _export_args(fixture: Path, outdir: Path, **overrides) -> SimpleNamespace:
    """Arguments for ``cmd_export`` the way the CLI would deliver them.

    ``cmd_export`` fills every field it does not find with the option default
    (:func:`sortiton.features.base.resolve_args`), so a test only sets what it
    means to change.
    """
    values = {"folder": str(fixture), "output": str(outdir)}
    values.update(overrides)
    return SimpleNamespace(**values)

def _export_columns(directory: Path, columns: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    """The given TSV columns of every row, keyed by path (chunking independent)."""
    rows: dict[str, tuple[str, ...]] = {}
    for path in sorted(directory.glob("tracks_part*.tsv")):
        lines = path.read_text(encoding="utf-8").splitlines()
        head = lines[0].split("\t")
        index = [head.index(name) for name in columns]
        for line in lines[1:]:
            if line:
                cells = line.split("\t")
                rows[cells[index[0]]] = tuple(cells[i] for i in index)
    return rows

def _genre_values(value: str) -> frozenset[str]:
    """Genre as a set: mutagen joins with ``" | "``, ffprobe with ``";"``."""
    return frozenset(part.strip() for part in re.split(r"[;|]", value) if part.strip())

def _tree_digest(root: Path) -> list[tuple[str, int, int, str]]:
    """Path, size, mtime (ns) and SHA-256 of every file under ``root``."""
    import hashlib

    digest: list[tuple[str, int, int, str]] = []
    for path in sorted(root.rglob("*")):
        if path.is_file():
            stat = path.stat()
            digest.append((path.relative_to(root).as_posix(), stat.st_size,
                           stat.st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest()))
    return digest

def _restore_args(path, *, apply: bool = False, keep_copies: bool = False,
                  list_journals: bool = False, backup: bool = False, cancel=None):
    """The argument set cmd_restore expects (CLI: argparse, here a namespace)."""
    args = SimpleNamespace(journal=path, apply=apply, backup=backup,
                           keep_copies=keep_copies, list_journals=list_journals)
    if cancel is not None:
        args.cancel = cancel
    return args

def _open_journal(work: Path, day: int):
    """Open a journal for a synthetic run under ``work``; the caller closes it.

    ``day`` only keeps the file names of the runs apart.
    """
    log = work / f"sortiton_2026-01-{day:02d}_00-00-00.log"
    log.write_text("", encoding="utf-8")
    return journal.open_for(log)

def _write_wav(path: Path) -> None:
    """Write a short silent WAV with the standard library (no ffmpeg needed)."""
    import wave

    # pylint: disable=no-member  # wave.open() is typed as the reader
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * 800)


def _make_flac(path: Path) -> bool:
    """Build a short, silent FLAC with ffmpeg (False when ffmpeg is missing)."""
    try:
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
             "anullsrc=r=8000:cl=mono", "-t", "0.2", str(path)],
            capture_output=True, check=False)
    except OSError:
        return False
    return result.returncode == 0 and path.is_file()

def _png_header(width: int, height: int) -> bytes:
    """A PNG header of the given size - the guard reads nothing else."""
    return (b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR"
            + width.to_bytes(4, "big") + height.to_bytes(4, "big")
            + b"\x08\x06\x00\x00\x00")
