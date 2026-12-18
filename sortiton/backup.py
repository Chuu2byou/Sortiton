"""Backup folders shared by the tasks and the features."""

from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None

from . import config, i18n
from .cancel import NO_CANCEL, Cancelled
from .fileops import copy_new
from .output import message, progress

_COMPLETE = ".complete"
_INCOMPLETE = ".incomplete"
_LOCK = ".lock"
_FAILED_DIR = "failed"


def _try_lock(folder: Path):
    """Exclusive non-blocking lock for a backup folder; ``None`` when active.

    The lock is held through an open file descriptor, so the operating system
    releases it automatically when the process dies.  A folder whose lock can
    be taken is therefore provably orphaned and may be cleaned up.
    """
    if fcntl is None:
        return True
    try:
        descriptor = os.open(folder / _LOCK, os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        return None
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(descriptor)
        return None
    return descriptor


def _unlock(handle) -> None:
    if handle is None or handle is True:
        return
    try:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        os.close(handle)
    except OSError:
        pass


def _backup_root() -> Path:
    return Path(config.current_paths().backup_dir)


def _mtime(path: Path) -> tuple[int, str]:
    try:
        return path.stat().st_mtime_ns, path.name
    except OSError:
        return 0, path.name


def _failed_dir() -> Path | None:
    try:
        path = _backup_root() / _FAILED_DIR
        path.mkdir(parents=True, exist_ok=True)
        return path
    except OSError:
        return None


def _retire_incomplete(folder: Path) -> Path:
    """Move an incomplete folder out of the regular ``backup_*`` namespace."""
    failed = _failed_dir()
    if failed is None:
        return folder
    for number in range(1, 1000):
        name = folder.name if number == 1 else f"{folder.name} ({number})"
        target = failed / name
        if target.exists():
            continue
        try:
            folder.rename(target)
        except OSError:
            return folder
        return target
    return folder


def _remove(path: Path) -> None:
    try:
        shutil.rmtree(path)
    except OSError as error:
        message(i18n.t("task.backup.prune_failed", path=path, error=error))


def prune_backups(keep: int = config.BACKUP_KEEP) -> None:
    """Keep the most recent complete backups and a few failed ones as evidence."""
    root = _backup_root()
    try:
        folders = [folder for folder in root.glob("backup_*") if folder.is_dir()]
    except OSError:
        return

    complete: list[Path] = []
    for folder in folders:
        if (folder / _COMPLETE).is_file():
            (folder / _INCOMPLETE).unlink(missing_ok=True)
            complete.append(folder)
        elif (folder / _INCOMPLETE).is_file():
            # Only a folder outside any active backup may be retired; a
            # running backup holds the lock for its whole copy phase.
            lock = _try_lock(folder)
            if lock is None:
                continue
            try:
                _retire_incomplete(folder)
            finally:
                _unlock(lock)
        else:
            lock = _try_lock(folder)
            if lock is None:
                continue
            _unlock(lock)
            complete.append(folder)

    complete.sort(key=_mtime, reverse=True)
    for old in complete[keep:]:
        _remove(old)

    failed = root / _FAILED_DIR
    if failed.is_dir():
        evidence = sorted((folder for folder in failed.glob("backup_*")
                           if folder.is_dir()), key=_mtime, reverse=True)
        for old in evidence[keep:]:
            _remove(old)


def _relative_target(root: Path, path: Path, used: set[str]) -> Path:
    """Backup path for ``path``: relative to ``root``, never colliding.

    Files outside ``root`` fall back to their bare name.  Two files with the
    same name (``a/track.mp3`` and ``b/track.mp3`` below a different root)
    would then overwrite each other, so a taken name gets a numbered suffix.
    """
    try:
        relative = path.relative_to(root)
    except ValueError:
        relative = Path(path.name)
    candidate = relative
    number = 2
    while str(candidate).casefold() in used:
        candidate = relative.with_name(f"{relative.stem} ({number}){relative.suffix}")
        number += 1
    used.add(str(candidate).casefold())
    return candidate


def backup_files(root: Path, paths: list[Path], cancel=None) -> Path | None:
    """Copy the files that are about to change into a fresh backup folder.

    Raises :class:`Cancelled` when ``cancel`` was set; the incomplete backup
    is retired then so restore never mistakes it for a complete one.
    """
    cancel = cancel or NO_CANCEL
    cancel.check()
    unique_paths = []
    seen_paths = set()
    for path in paths:
        key = path.resolve()
        if key not in seen_paths:
            unique_paths.append(path)
            seen_paths.add(key)
    paths = unique_paths
    stamp = f"{datetime.now():%Y-%m-%d_%H-%M-%S}"
    folder: Path | None = None
    backup_root = _backup_root()
    for number in range(1, 1000):
        name = f"backup_{stamp}" if number == 1 else f"backup_{stamp} ({number})"
        candidate = backup_root / name
        try:
            candidate.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            continue
        except OSError as error:
            message(i18n.t("task.backup.failed", path=candidate, error=error))
            return None
        folder = candidate
        break
    if folder is None:
        message(i18n.t("task.backup.failed", path=backup_root,
                       error=i18n.t("file.error.no_free_name", path=backup_root)))
        return None

    lock = _try_lock(folder)
    if lock is None:
        message(i18n.t("task.backup.failed", path=folder, error="locked"))
        return None
    try:
        try:
            (folder / _INCOMPLETE).write_text("incomplete\n", encoding="utf-8")
        except OSError as error:
            message(i18n.t("task.backup.failed", path=folder, error=error))
            _retire_incomplete(folder)
            return None

        copied = 0
        failed = False
        used: set[str] = set()
        for index, path in enumerate(paths, start=1):
            try:
                cancel.check()
                target = folder / _relative_target(root, path, used)
                target.parent.mkdir(parents=True, exist_ok=True)
                copy_new(path, target)
                copied += 1
            except Cancelled:
                retired = _retire_incomplete(folder)
                message(i18n.t("task.backup.incomplete", path=retired))
                prune_backups()
                raise
            except OSError as error:
                failed = True
                message(i18n.t("task.backup.file_error", name=path.name, error=error))
            progress(index, len(paths), i18n.t("task.progress.backup"))

        if failed:
            retired = _retire_incomplete(folder)
            message(i18n.t("task.backup.incomplete", path=retired))
            prune_backups()
            return None

        try:
            cancel.check()
            (folder / _COMPLETE).write_text("complete\n", encoding="utf-8")
        except Cancelled:
            retired = _retire_incomplete(folder)
            message(i18n.t("task.backup.incomplete", path=retired))
            prune_backups()
            raise
        except OSError as error:
            message(i18n.t("task.backup.failed", path=folder, error=error))
            retired = _retire_incomplete(folder)
            message(i18n.t("task.backup.incomplete", path=retired))
            prune_backups()
            return None
        try:
            (folder / _INCOMPLETE).unlink()
        except OSError:
            pass

        message(i18n.t("task.backup.done", count=copied, path=folder))
        prune_backups()
        return folder
    finally:
        _unlock(lock)
