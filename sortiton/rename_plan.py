"""Plan renames as an ordered list of steps, separate from execution.

The preview and the run must agree on the *same* paths in the *same* order.
Planning therefore simulates which names are free after each step: a file that
moves away frees its old name for a later step, so ``A -> C`` followed by
``B -> A`` needs no ``" (2)"`` suffix.  Nothing here touches the disk.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .files import NameAllocator, _key, build_name


@dataclass(frozen=True)
class RenameStep:
    """One planned rename: the path it moves from and the path it moves to.

    ``shown_source``/``shown_target`` are what the preview and the log show;
    with a copy target they name the copy destination instead of the source.
    ``expected`` holds the file state recorded while planning, so execution
    can refuse a file that changed in between.
    """

    source: Path
    target: Path
    shown_source: Path
    shown_target: Path
    expected: dict = field(default_factory=dict)
    key: Path | None = None


def plan_state(path: Path) -> dict:
    """Cheap identity of a planned file: size, mtime and inode.

    A digest of every file would make planning a large library slow; size,
    mtime and inode are enough to notice a replaced or edited file, and the
    move itself still refuses to overwrite an existing name.
    """
    try:
        stat = Path(path).stat()
    except OSError:
        return {}
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "ino": stat.st_ino}


def state_matches(expected: dict, path: Path) -> bool:
    """True when ``path`` is still the file that was planned."""
    if not expected:
        return True
    actual = plan_state(path)
    if not actual:
        return False
    return all(expected[key] == actual.get(key)
               for key in ("size", "mtime_ns", "ino") if key in expected)


def _moves_away(entry: dict) -> bool:
    """True when this entry will leave its current name."""
    return _key(entry["candidate"]) != _key(entry["current"])


def _blocked(candidate: Path, pending: list[dict], entry: dict) -> bool:
    """True when another pending file still occupies ``candidate``.

    That file has to move first, so the step is deferred instead of getting an
    unnecessary number suffix.
    """
    key = _key(candidate)
    for other in pending:
        if other is entry or not _moves_away(other):
            continue
        if _key(other["current"]) == key:
            return True
    return False


def plan_renames(entries: list[dict], pattern: str) -> tuple[list[RenameStep], list[dict]]:
    """Order the rename steps; returns ``(steps, unchanged)``.

    ``entries`` are dicts with ``current`` (the path that moves), ``tags``,
    ``target_root`` (folder of the new name), ``shown_source`` (path for the
    preview) and optionally ``expected`` (recorded file state).
    """
    pending: list[dict] = []
    for entry in entries:
        current = Path(entry["current"])
        base = build_name(entry["tags"], current.stem, pattern)
        candidate = Path(entry["target_root"]) / f"{base}{current.suffix}"
        pending.append({**entry, "current": current, "candidate": candidate})

    allocator = NameAllocator()
    steps: list[RenameStep] = []
    unchanged: list[dict] = []
    remaining = list(pending)

    def add_step(entry: dict, final: Path) -> None:
        steps.append(RenameStep(
            source=entry["current"],
            target=final,
            shown_source=Path(entry["shown_source"]),
            shown_target=final,
            expected=dict(entry.get("expected") or {}),
            key=entry.get("key"),
        ))
        allocator.release(entry["current"])

    while remaining:
        progressed = False
        deferred: list[dict] = []
        for entry in remaining:
            current, candidate = entry["current"], entry["candidate"]
            if _key(candidate) == _key(current):
                unchanged.append(entry)
                progressed = True
                continue
            if _blocked(candidate, remaining, entry):
                deferred.append(entry)
                continue
            add_step(entry, allocator.free(candidate, ignore=current))
            progressed = True

        if not progressed and deferred:
            # A cycle (A -> B, B -> A) cannot be ordered; break it with a
            # numbered name instead of looping forever.
            entry = deferred.pop(0)
            add_step(entry, allocator.free(entry["candidate"],
                                           ignore=entry["current"],
                                           force_number=True))
        remaining = deferred

    return steps, unchanged
