"""Output: console/GUI text, progress, structured results and the log file."""

from __future__ import annotations

import os
import re
import shutil
import sys
import threading
from concurrent.futures import FIRST_COMPLETED, wait
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator

from . import config, i18n
from .config import (JOURNAL_SUFFIX, LATEST_LOG_NAME, LOG_KEEP,
                     LOG_PREFIX, MUTAGEN_AVAILABLE, READ_WORKERS, WRITE_WORKERS)
from .files import open_new

#: Horizontal rule around headers and summaries.
SUMMARY_LINE = "=" * 62

_log_file = None
_log_path: Path | None = None
_log_lock = threading.Lock()


@dataclass(frozen=True)
class PlanEvent:
    """A plan event and its operation-specific data."""

    kind: str
    data: dict


@dataclass(frozen=True)
class TagPlanEvent(PlanEvent):
    """A planned change to a file's tag fields."""

    path: str | Path
    changes: dict[str, tuple[str, str]]


@dataclass(frozen=True)
class FilePlanEvent(PlanEvent):
    """A planned file operation with an optional reference file."""

    source: str | Path
    target: str | Path
    keep: str | Path | None = None


@dataclass(frozen=True)
class RunReport:
    """Completion status and counters for one run."""

    returncode: int
    stats: dict[str, dict]


@dataclass
class RunContext:
    """Run output and counters; callbacks are invoked immediately."""

    logger: Callable | None = None
    progress_sink: Callable | None = None
    plan_sink: Callable | None = None
    stats_sink: Callable | None = None
    log_to_file: bool = True
    paths: config.AppPaths | None = None
    stats: dict[str, dict] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def execute(self, action: Callable[[], int]) -> RunReport:
        """Run an action in this context and return its final report."""
        with use_run_context(self):
            returncode = action()
        with self.lock:
            stats = {kind: dict(values) for kind, values in self.stats.items()}
        return RunReport(returncode, stats)

    def last_stats(self, kind: str) -> dict:
        """Return the most recently reported counters of this kind for this run."""
        with self.lock:
            return dict(self.stats.get(kind, {}))

    def clear_stats(self, *kinds: str) -> None:
        """Clear this run's counters before evaluating it again."""
        with self.lock:
            for kind in kinds:
                self.stats.pop(kind, None)


_run_context: ContextVar[RunContext | None] = ContextVar("sortiton_run_context", default=None)


@contextmanager
def use_run_context(context: RunContext) -> Iterator[None]:
    """Activate the context only for the current execution path."""
    token = _run_context.set(context)
    try:
        if context.paths is None:
            yield
        else:
            with config.use_paths(context.paths):
                yield
    finally:
        _run_context.reset(token)


def current_run_context() -> RunContext | None:
    """Return the active context, or ``None`` outside a run."""
    return _run_context.get()


def require_run_context() -> RunContext:
    """Require the active run context; without it, structured output has no sink."""
    context = current_run_context()
    if context is None:
        raise RuntimeError(
            "structured output requires an active RunContext; "
            "wrap the call in RunContext(...).execute(...)")
    return context


def submit_with_context(pool, function, *args):
    """Copy the execution context into each pool task."""
    context = copy_context()
    return pool.submit(context.run, function, *args)


#: Jobs that may wait in a pool at the same time.
MAX_PENDING_JOBS = 256


class BoundedFutures:
    """Futures of one pool run, submitted in bounded batches.

    Iterating yields ``(item, future)`` as the futures finish.  At most
    ``limit`` jobs are submitted at any time, so a library with 20 000 files
    does not queue 20 000 tasks that a cancellation would have to drain first.
    """

    def __init__(self, pool, function, items, limit: int = MAX_PENDING_JOBS) -> None:
        self._pool = pool
        self._function = function
        self._items = iter(items)
        self._limit = max(1, int(limit))
        self._pending: dict = {}
        self._exhausted = False
        self._fill()

    def _fill(self) -> None:
        """Submit further jobs while the queue is below the limit."""
        while not self._exhausted and len(self._pending) < self._limit:
            try:
                item = next(self._items)
            except StopIteration:
                self._exhausted = True
                return
            future = submit_with_context(self._pool, self._function, item)
            self._pending[future] = item

    def __iter__(self):
        while self._pending:
            done, _pending = wait(set(self._pending), return_when=FIRST_COMPLETED)
            for future in done:
                item = self._pending.pop(future)
                yield item, future
                self._fill()

    def cancel(self) -> None:
        """Drop every job that has not started yet."""
        for future in self._pending:
            future.cancel()
        self._pending.clear()
        self._exhausted = True


def bounded_submit(pool, function, items, limit: int = MAX_PENDING_JOBS) -> BoundedFutures:
    """Submit ``items`` to ``pool`` with at most ``limit`` jobs in flight."""
    return BoundedFutures(pool, function, items, limit)


def _emit(sink, *args) -> None:
    """Hand a message to a GUI sink - a broken sink must not kill the run."""
    if sink is None:
        return
    try:
        sink(*args)
    except Exception:
        pass


def message(text: str = "") -> None:
    """Write a line to the console/GUI and, unless disabled, into the log file."""
    line = str(text)
    context = current_run_context()
    if context is None or context.log_to_file:
        _log_line(line)
    sink = context.logger if context is not None else None
    if sink is None:
        print(line, flush=True)
    else:
        _emit(sink, line)


def progress(current: int, total: int, text: str = "") -> None:
    """Report progress to the current sink: ``sink(current, total, text)``."""
    context = current_run_context()
    if context is None:
        return
    _emit(context.progress_sink, current, total, str(text))


def _plan_event(kind: str, data: dict) -> PlanEvent:
    """Build the matching typed event from the supplied fields."""
    if kind == "tags" and "path" in data and "changes" in data:
        return TagPlanEvent(kind, data, data["path"], data["changes"])
    if "source" in data and "target" in data:
        return FilePlanEvent(kind, data, data["source"], data["target"],
                             data.get("keep"))
    return PlanEvent(kind, data)


def report_plan(kind: str, **data) -> None:
    """Publish one planned change; requires an active :class:`RunContext`."""
    _emit(require_run_context().plan_sink, _plan_event(kind, data))


_COLORS = {"red": "31", "green": "32", "yellow": "33", "dim": "2"}
_ANSI_SGR = re.compile(r"\x1b\[[0-9;]*m")


def colorize(text: str, color: str) -> str:
    """Colour ``text`` on a real terminal, but never in the GUI or a pipe."""
    context = current_run_context()
    sink = context.logger if context is not None else None
    if sink is not None or sys.stdout is None or not sys.stdout.isatty():
        return text
    if "NO_COLOR" in os.environ:
        return text
    code = _COLORS.get(color)
    return f"\033[{code}m{text}\033[0m" if code else text


def report_stats(kind: str, **values) -> None:
    """Publish the counters of a run; requires an active :class:`RunContext`."""
    context = require_run_context()
    snapshot = dict(values)
    with context.lock:
        context.stats[kind] = snapshot
    _emit(context.stats_sink, kind, dict(snapshot))


def clear_stats(*kinds: str) -> None:
    """Forget old counters before a combined run reads them again."""
    require_run_context().clear_stats(*kinds)


def latest_log_file() -> Path | None:
    """Newest log file, or None."""
    return _log_path


def _log_dir() -> Path:
    """Directory for the log files of the current run."""
    return config.current_paths().log_dir


def open_log_file(title: str = "") -> Path | None:
    """Open a new log file; every message() is also stored there."""
    global _log_file, _log_path
    close_log_file()

    log_dir = _log_dir()
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path, handle = open_new(log_dir / f"{LOG_PREFIX}_{stamp}.log")
    except (OSError, RuntimeError):
        with _log_lock:
            _log_file = None
            _log_path = None
        return None

    with _log_lock:
        _log_file = handle
        _log_path = path
    ok = i18n.t("log.available")
    missing = i18n.t("log.missing")
    _log_line(i18n.t("log.title"))
    _log_line(i18n.t("log.start", time=f"{datetime.now():%Y-%m-%d %H:%M:%S}"))
    _log_line(i18n.t("log.command", command=title))
    _log_line(i18n.t("log.system",
                     ffprobe=ok if shutil.which("ffprobe") else missing,
                     mutagen=ok if MUTAGEN_AVAILABLE else missing,
                     read=READ_WORKERS, write=WRITE_WORKERS))
    _log_line("#" + "-" * 62)

    try:
        link = log_dir / LATEST_LOG_NAME
        link.unlink(missing_ok=True)
        link.symlink_to(path.name)
    except OSError:
        pass

    _prune_old_logs()
    return path


def close_log_file(rc: int | None = None) -> None:
    """Write the footer and close the log file."""
    global _log_file
    with _log_lock:
        handle, _log_file = _log_file, None
        if handle is None:
            return
        try:
            stamp = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
            if rc is None:
                footer = i18n.t("log.end", time=stamp)
            else:
                footer = i18n.t("log.end_rc", time=stamp, rc=rc)
            handle.write("#" + "-" * 62 + "\n")
            handle.write(footer + "\n")
            handle.close()
        except (OSError, ValueError):
            pass


def _log_line(text: str) -> None:
    with _log_lock:
        if _log_file is None:
            return
        try:
            _log_file.write(_ANSI_SGR.sub("", text) + "\n")
            _log_file.flush()
        except (OSError, ValueError):
            pass


def _prune_old_logs(keep: int = LOG_KEEP) -> None:
    """Keep only the most recent logs, and drop their journal with them."""
    def recent(path: Path) -> tuple[int, str]:
        try:
            return path.stat().st_mtime_ns, path.name
        except OSError:
            return 0, path.name

    try:
        logs = sorted(_log_dir().glob(f"{LOG_PREFIX}_*.log"),
                      key=recent, reverse=True)
        for old in logs[keep:]:
            old.unlink(missing_ok=True)
            old.with_suffix(JOURNAL_SUFFIX).unlink(missing_ok=True)
    except OSError:
        pass


def banner(title: str, preview: bool) -> None:
    """Print the boxed header of a run."""
    mode = i18n.t("log.mode.preview") if preview else i18n.t("log.mode.live")
    message()
    message(SUMMARY_LINE)
    message(f"  {title}")
    message(i18n.t("log.mode_line", mode=mode))
    message(SUMMARY_LINE)


def summary_box(summary: str, *, errors: int = 0, hint: str = "") -> None:
    """Close a run with the boxed summary every command ends with."""
    message()
    message(SUMMARY_LINE)
    message(summary)
    if errors:
        message(i18n.t("task.error.count", count=errors))
    if hint:
        message(hint)
    message(SUMMARY_LINE)
