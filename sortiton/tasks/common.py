"""Shared helpers for the core operations: paths, output, copying."""

from __future__ import annotations

import argparse
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from .. import i18n, journal
from ..cancel import Cancelled
from ..config import COPY_WORKERS
from ..core_features import core_feature
from ..fileops import copy_new, move_no_clobber
from ..files import free_target
from ..output import (SUMMARY_LINE as _SUMMARY_LINE, bounded_submit, message,
                      progress, summary_box)
from ..paths import PathProblem, check_core_paths

CmdArgs = argparse.Namespace | SimpleNamespace

_STEP_LINE = "#" * 62


def _check_task_paths(page: str, source, target, move: bool = False) -> bool:
    """Check path rules before both preview and execution."""
    required = core_feature(page).target_required or move
    result = check_core_paths(source, target, target_required=required)
    if result.problem is None:
        return True
    if result.problem in (PathProblem.SOURCE_MISSING, PathProblem.SOURCE_INVALID):
        key = "task.error.folder" if page in ("tags", "rename") else "task.error.source"
        message(i18n.t(key, path=result.source or source or ""))
    elif result.problem == PathProblem.TARGET_MISSING:
        message(i18n.t("task.error.target_missing"))
    elif result.problem == PathProblem.TARGET_IN_SOURCE:
        message(i18n.t("task.error.target_in_source", target=result.target))
    else:
        message(i18n.t("task.error.target_invalid", path=result.target or target or ""))
    return False


def _no_clobber_copy(source: Path, target: Path) -> None:
    """Copy ``source`` to a *new* ``target``; never overwrite one."""
    copy_new(source, target)


def _no_clobber_move(source: Path, target: Path) -> None:
    """Move ``source`` to ``target`` only when the name is still free."""
    move_no_clobber(source, target)


def _existing_copies(mapping: dict[Path, Path]) -> list[Path]:
    """The copies of a mapping that really exist on disk."""
    return [destination for destination in mapping.values() if destination.is_file()]


def _report_partial_copies(target: Path, copies: list[Path]) -> None:
    """Name the copies a stopped run already left behind.

    A backup that fails after the copies exist is not a harmless refusal: the
    target folder already holds files.  Saying so (with the folder and the
    count) keeps the user from assuming nothing happened.
    """
    if not copies:
        return
    message(i18n.t("task.copy.partial", count=len(copies), path=target))


def _target_name(target: Path, path: Path) -> str:
    """Path relative to the library root, for log lines."""
    try:
        return str(path.relative_to(target))
    except (ValueError, OSError):
        return path.name


def _finish(key: str, fields: dict, *, changed: int, errors: int, applied: bool,
            hint: str = "task.hint.apply_run") -> None:
    """Close a run: the summary block every command ends with."""
    summary_box(i18n.t(key, **fields), errors=errors,
                hint=i18n.t(hint) if not applied and changed else "")


def _copy_tree(files: list[Path], root: Path, target: Path, apply: bool,
               cancel) -> tuple[dict[Path, Path], int]:
    """Copy every file into ``target`` keeping the structure; returns (map, errors).

    The source is never touched. Existing files in ``target`` are kept and the
    new copy gets a free name, so a second run never overwrites the first.
    """
    mapping: dict[Path, Path] = {}
    if not files:
        return mapping, 0
    used: set[str] = set()
    for path in files:
        try:
            relative = path.relative_to(root)
        except ValueError:
            relative = Path(path.name)
        destination = free_target(target / relative, used)
        mapping[path] = destination
        if not apply:
            message(f"  {path.name}  ->  {_target_name(target, destination)}")
    if not apply:
        return mapping, 0

    errors = 0
    lock = threading.Lock()

    def copy(path: Path) -> None:
        nonlocal errors
        cancel.check()
        destination = mapping[path]
        operation = ""
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            cancel.check()
            operation = journal.begin("copy", source=str(path),
                                      target=str(destination), mode="copy")
            _no_clobber_copy(path, destination)
            journal.complete("copy", operation, source=str(path),
                             target=str(destination), mode="copy",
                             state=journal.file_state(destination))
            with lock:
                mapping[path] = destination
                message(f"  {path.name}  ->  {_target_name(target, destination)}")
        except Cancelled:
            raise
        except journal.JournalCompletionError as error:
            journal.fail("copy", operation, error, source=str(path),
                         target=str(destination))
            with lock:
                errors += 1
                message(i18n.t("journal.error.stopped"))
                message(i18n.t("task.error.file", name=path.name, error=error))
        except Exception as error:
            journal.fail("copy", operation, error, source=str(path),
                         target=str(destination))
            with lock:
                errors += 1
                message(i18n.t("task.error.file", name=path.name, error=error))

    pool = ThreadPoolExecutor(max_workers=COPY_WORKERS)
    futures = bounded_submit(pool, copy, files)
    try:
        for done, (_path, future) in enumerate(futures, start=1):
            cancel.check()
            future.result()
            progress(done, len(files), i18n.t("task.progress.copying"))
    except Cancelled:
        futures.cancel()
        raise
    finally:
        pool.shutdown(wait=True)
    return mapping, errors
