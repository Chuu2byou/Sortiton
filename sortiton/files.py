"""File names, target paths, content comparison and collecting audio files."""

from __future__ import annotations

import filecmp
import hashlib
import os
import re
import subprocess
from pathlib import Path

from . import i18n
from .config import (AUDIO_EXTENSIONS, FALLBACK_ARTIST, INVALID_CHARS, INVISIBLE,
                     MAX_NAME_BYTES)


def _truncate_bytes(name: str, limit: int) -> str:
    """Cut ``name`` to at most ``limit`` UTF-8 bytes without splitting a character."""
    encoded = name.encode("utf-8")
    if len(encoded) <= limit:
        return name
    return encoded[:limit].decode("utf-8", "ignore").rstrip(" .")


def safe_name(name: str) -> str:
    """Make a file/folder name safe (sync friendly, length limited).

    The limit counts UTF-8 bytes, because that is what the file system
    enforces: 120 CJK characters are 360 bytes and would be rejected with
    ``ENAMETOOLONG`` even though the character count looks harmless.
    """
    if not name:
        return "_"
    name = INVISIBLE.sub("", name)
    name = INVALID_CHARS.sub("_", name)
    name = name.strip().rstrip(".").strip()
    if not name:
        return "_"
    name = _truncate_bytes(name, MAX_NAME_BYTES)
    return name or "_"


def build_name(tags: dict, file_base: str, pattern: str) -> str:
    """Build the base name from a naming pattern (e.g. '%artist% - %title%')."""
    artist = tags.get("artist") or FALLBACK_ARTIST
    album_artist = tags.get("album_artist") or artist
    album = tags.get("album") or ""
    title = tags.get("title") or file_base
    track = tags.get("track") or ""
    disc = tags.get("disc") or ""
    year = tags.get("year") or ""

    values = {
        "%artist%": artist,
        "%albumartist%": album_artist,
        "%album%": album,
        "%title%": title,
        "%track%": track,
        "%disc%": disc,
        "%year%": year,
    }
    name = re.sub(r"%(artist|albumartist|album|title|track|disc|year)%",
                  lambda match: safe_name(values[match.group(0)]), pattern)

    name = re.sub(r"(\s*-\s*){2,}", " - ", name)
    name = name.strip(" -")

    if not name:
        name = file_base
    return safe_name(name)


#: Highest " (n)" suffix both ``free_path`` and ``open_new`` try.
_FREE_NAME_LIMIT = 9999


def _numbered(path: Path, number: int) -> Path:
    """Return the ``"name (number).ext"`` variant of ``path``."""
    return path.with_name(f"{path.stem} ({number}){path.suffix}")


def _present(path: Path) -> bool:
    """True for every directory entry, including a broken symlink."""
    return path.exists() or path.is_symlink()


def free_path(path: Path) -> Path:
    """Return a free path, never overwriting it (" (2)", " (3)", ...)."""
    path = Path(path)
    if not _present(path):
        return path
    for number in range(2, _FREE_NAME_LIMIT + 1):
        candidate = _numbered(path, number)
        if not _present(candidate):
            return candidate
    raise RuntimeError(i18n.t("file.error.no_free_name", path=path))


def open_new(path: Path):
    """Create a new text file and return ``(path, handle)``."""
    path = Path(path)
    for number in range(1, _FREE_NAME_LIMIT + 1):
        candidate = path if number == 1 else _numbered(path, number)
        try:
            return candidate, candidate.open("x", encoding="utf-8")
        except FileExistsError:
            continue
    raise RuntimeError(i18n.t("file.error.no_free_name", path=path))


def _key(path: Path) -> str:
    """Comparison key for path names."""
    return str(path).casefold()


def _same_file(first: Path, second: Path | None) -> bool:
    """True when both names point at the same file (case-only names included)."""
    if second is None:
        return False
    try:
        return first.samefile(second)
    except OSError:
        return (_key(first) == _key(second)
                and _present(first) and _present(second))


def free_target(dst: Path, used: set[str], ignore: Path | None = None) -> Path:
    """Return a free target path, never overwriting it (" (2)", " (3)", ...)."""
    key = _key(dst)

    if _same_file(dst, ignore):
        used.add(key)
        return dst

    if key not in used and not _present(dst):
        used.add(key)
        return dst

    base = re.sub(r" \(\d+\)$", "", dst.stem)
    for number in range(2, _FREE_NAME_LIMIT + 1):
        candidate = dst.with_name(f"{base} ({number}){dst.suffix}")
        k = _key(candidate)
        taken = k in used or (_present(candidate) and not _same_file(candidate, ignore))
        if not taken:
            used.add(k)
            return candidate

    raise RuntimeError(i18n.t("file.error.no_free_name", path=dst))


class NameAllocator:
    """Simulate which names are free while a plan runs, without touching disk.

    A step that moves a file away frees its old name for a later step, so a
    plan ``A -> C`` then ``B -> A`` needs no ``" (2)"`` suffix.  The allocator
    is the single place that decides this, so a preview and the run that
    follows it produce the same paths in the same order.
    """

    def __init__(self) -> None:
        self._taken: set[str] = set()
        self._freed: set[str] = set()

    def free(self, candidate: Path, ignore: Path | None = None,
             force_number: bool = False) -> Path:
        """Return the name ``candidate`` will get, honouring earlier steps."""
        key = _key(candidate)
        if not force_number:
            if _same_file(candidate, ignore):
                self._taken.add(key)
                return candidate
            if key not in self._taken and (key in self._freed or not _present(candidate)):
                self._taken.add(key)
                return candidate

        base = re.sub(r" \(\d+\)$", "", candidate.stem)
        for number in range(2, _FREE_NAME_LIMIT + 1):
            numbered = candidate.with_name(f"{base} ({number}){candidate.suffix}")
            numbered_key = _key(numbered)
            if numbered_key in self._taken:
                continue
            if numbered_key in self._freed:
                self._taken.add(numbered_key)
                return numbered
            if not _present(numbered) or _same_file(numbered, ignore):
                self._taken.add(numbered_key)
                return numbered
        raise RuntimeError(i18n.t("file.error.no_free_name", path=candidate))

    def release(self, path: Path) -> None:
        """Mark ``path`` as free again: an earlier step moves it away."""
        self._freed.add(_key(path))

    def occupies(self, path: Path) -> bool:
        """True when a planned step still holds ``path``."""
        return _key(path) in self._taken


def content_digest(path: Path) -> str:
    """SHA-256 des Dateiinhalts."""
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def same_content(a: Path, b: Path) -> bool:
    """True if both files are identical (same size + byte-for-byte compare)."""
    try:
        if a.stat().st_size != b.stat().st_size:
            return False
        return filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


#: Upper bound for one stream hash.  A stuck ffmpeg must not block an undo.
STREAM_HASH_TIMEOUT = 300.0


def audio_digest(path: Path) -> str:
    """SHA-256 of the *audio stream* of ``path``; "" when it cannot be told.

    Tags live in a separate container, so two files with the same audio but
    different metadata share this digest.  That is exactly the question an undo
    has to answer: is this still the same recording?  A byte comparison cannot
    answer it, because rewriting tags changes the container.
    """
    try:
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0",
             "-c", "copy", "-f", "streamhash", "-hash", "sha256", "-"],
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
            timeout=STREAM_HASH_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    if result.returncode != 0:
        return ""
    for line in reversed((result.stdout or "").splitlines()):
        parts = [part.strip() for part in line.split(",")]
        if len(parts) == 3 and parts[0].isdigit() and parts[2]:
            return parts[2]
    return ""


def canonical_path(path: Path | str) -> Path:
    """Resolve paths physically for comparison; relative paths use the CWD."""
    return Path(path).expanduser().resolve()


def target_inside_source(source: Path | str, target: Path | str) -> bool:
    """True when ``target`` is the source folder or lies below it.

    A run that writes into the folder being scanned would feed its own result
    into the next run, so the GUI and the CLI refuse such a target for every
    operation that has one.
    """
    source_path = canonical_path(source)
    target_path = canonical_path(target)
    if target_path == source_path or source_path in target_path.parents:
        return True
    try:
        return target_path.exists() and source_path.samefile(target_path)
    except OSError:
        return False


def iter_audio(root: Path, extensions: set[str] = AUDIO_EXTENSIONS,
               skipped: list[Path] | None = None):
    """Yield every audio file below ``root`` (hidden entries are ignored).

    Symbolic links are not followed: moving or copying a link would either
    break its relative target or silently duplicate the target file.  Such
    links are left untouched and, when ``skipped`` is given, collected there.
    """
    for folder, subfolders, files in os.walk(root):
        # Sort traversal for reproducible collision suffixes.
        subfolders[:] = sorted((d for d in subfolders if not d.startswith(".")),
                               key=str.casefold)
        for name in sorted(files):
            if name.startswith("."):
                continue
            path = Path(folder) / name
            if path.suffix.lower() not in extensions:
                continue
            if path.is_symlink():
                if skipped is not None:
                    skipped.append(path)
                continue
            yield path
