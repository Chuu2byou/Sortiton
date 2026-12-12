"""Shared helpers for the core operations: paths, output, copying."""

from __future__ import annotations

import argparse
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from types import SimpleNamespace

from .. import i18n, journal
from ..backup import backup_files, prune_backups
from ..cancel import Cancelled
from ..config import BACKUP_KEEP, COPY_WORKERS
from ..core_features import core_feature
from ..fileops import copy_new, move_no_clobber
from ..files import free_target
from ..output import message, progress, submit_with_context
from ..paths import PathProblem, check_core_paths

CmdArgs = argparse.Namespace | SimpleNamespace

_SUMMARY_LINE = "=" * 62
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


def _backup_files(root: Path, paths: list[Path]) -> Path | None:
    """Backwards-compatible name for the shared backup helper."""
    return backup_files(root, paths)


def _prune_backups(keep: int = BACKUP_KEEP) -> None:
    """Backwards-compatible name for the shared retention helper."""
    prune_backups(keep)


def _target_name(target: Path, path: Path) -> str:
    """Path relative to the library root, for log lines."""
    try:
        return str(path.relative_to(target))
    except (ValueError, OSError):
        return path.name


def _finish(key: str, fields: dict, *, changed: int, errors: int, applied: bool,
            hint: str = "task.hint.apply_run") -> None:
    """Close a run: the summary block every command ends with."""
    message()
    message(_SUMMARY_LINE)
    message(i18n.t(key, **fields))
    if errors:
        message(i18n.t("task.error.count", count=errors))
    if not applied and changed:
        message(i18n.t(hint))
    message(_SUMMARY_LINE)


def _copy_tree(files: list[Path], root: Path, target: Path, apply: bool,
               cancel) -> tuple[dict[Path, Path], int]:
    """Copy every file into ``target`` keeping the structure; returns (map, errors).

    The source is never touched. Existing files in ``target`` are kept and the
    new copy gets a free name, so a second run never overwrites the first.
    """
    mapping: dict[Path, Path] = {}
    if not files:
        return mapping, 0
    if not apply:
        for path in files:
            try:
                relative = path.relative_to(root)
            except ValueError:
                relative = Path(path.name)
            message(f"  {path.name}  ->  {_target_name(target, target / relative)}")
        return mapping, 0

    errors = 0
    lock = threading.Lock()

    def copy(path: Path) -> None:
        nonlocal errors
        cancel.check()
        try:
            relative = path.relative_to(root)
        except ValueError:
            relative = Path(path.name)
        destination = free_target(target / relative, set())
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            cancel.check()
            _no_clobber_copy(path, destination)
            journal.record_move("copy", path, destination, mode="copy")
            with lock:
                mapping[path] = destination
                message(f"  {path.name}  ->  {_target_name(target, destination)}")
        except Cancelled:
            raise
        except Exception as error:
            journal.record_failure("copy", error, source=str(path),
                                   target=str(destination))
            with lock:
                errors += 1
                message(i18n.t("task.error.file", name=path.name, error=error))

    pool = ThreadPoolExecutor(max_workers=COPY_WORKERS)
    futures = [submit_with_context(pool, copy, path) for path in files]
    try:
        for done, future in enumerate(as_completed(futures), start=1):
            cancel.check()
            future.result()
            progress(done, len(files), i18n.t("task.progress.copying"))
    except Cancelled:
        for future in futures:
            future.cancel()
        raise
    finally:
        pool.shutdown(wait=True)
    return mapping, errors
