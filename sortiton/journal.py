"""The run journal: machine-readable record of what a run changed."""

from __future__ import annotations

import json
import os
import sys
import threading
import uuid
from datetime import datetime
from pathlib import Path

from . import config, i18n, output, redact
from .config import (JOURNAL_KEEP, JOURNAL_SUFFIX, LATEST_JOURNAL_NAME,
                     LOG_PREFIX, OFF_VALUES)
from .files import content_digest, open_new

SCHEMA = 2
"""Journal format written by this version.

Version 2 adds the intent/completion pair: an operation is announced before
the file changes and confirmed afterwards.  Version 1 journals stay readable;
a newer version is refused instead of being interpreted as current.
"""

UNDOABLE = ("tags", "rename", "sort", "copy", "dedupe")

#: Status of an event: announced, completed, failed.
INTENT = "intent"
DONE = "ok"
FAILED = "error"

_file = None
_path: Path | None = None
_lock = threading.Lock()
_write_error_reported = False
_run_id = ""
_op_counter = 0
_stop_requested = False


class JournalWriteError(RuntimeError):
    """The journal could not be written; the caller must not change the file."""


class JournalCompletionError(JournalWriteError):
    """The change happened, but its completion could not be recorded."""


def enabled() -> bool:
    """Whether a journal is written (SORTITON_JOURNAL overrides, default yes)."""
    from_env = os.environ.get("SORTITON_JOURNAL", "").strip().lower()
    if from_env:
        return from_env not in OFF_VALUES
    return True


def journal_path_for(log_path: Path) -> Path:
    """Journal that belongs to ``log_path`` (same name, other suffix)."""
    return Path(log_path).with_suffix(JOURNAL_SUFFIX)


def is_open() -> bool:
    """True while a journal is being written."""
    with _lock:
        return _file is not None


def latest_path() -> Path | None:
    """The journal that is open right now, or None."""
    with _lock:
        return _path


def open_for(log_path: Path) -> Path | None:
    """Start the journal for a run."""
    global _file, _path, _write_error_reported, _run_id, _op_counter

    global _stop_requested

    with _lock:
        if _file is not None:
            return _path
    if not enabled():
        return None

    path = journal_path_for(log_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path, handle = open_new(path)
    except (OSError, RuntimeError):
        return None

    with _lock:
        if _file is not None:
            handle.close()
            try:
                path.unlink()
            except OSError:
                pass
            return _path
        _file = handle
        _path = path
        _write_error_reported = False
        _run_id = uuid.uuid4().hex
        _op_counter = 0
        _stop_requested = False

    _link_latest(path)
    _prune_journals()
    try:
        cwd = os.getcwd()
    except OSError:
        cwd = "?"
    record("run", status="start", run=_run_id,
           argv=redact.command(sys.argv), cwd=cwd)
    return path


def run_id() -> str:
    """Identifier of the open run; empty while no journal is written."""
    with _lock:
        return _run_id


def next_operation_id() -> str:
    """A new operation id, unique within the run."""
    global _op_counter
    with _lock:
        _op_counter += 1
        return f"{_run_id or 'run'}-{_op_counter}"


def close() -> None:
    """Close the journal of this run."""
    global _file, _path, _run_id

    with _lock:
        handle, _file, _path = _file, None, None
        _run_id = ""
    if handle is None:
        return
    try:
        handle.close()
    except OSError:
        pass


def _report_write_error(error: object) -> None:
    """Warn once when the journal can no longer be written."""
    global _write_error_reported
    with _lock:
        if _write_error_reported:
            return
        _write_error_reported = True
    output.message(i18n.t("journal.error.write", error=error))


def _absolute(data: dict) -> dict:
    """Store paths absolutely, so a later restore does not depend on the CWD."""
    for key in ("path", "source", "target"):
        value = data.get(key)
        if isinstance(value, (str, Path)) and value:
            data[key] = str(Path(value).absolute())
    return data


def _write_event(event: dict) -> bool:
    """Append one event and flush it; ``False`` when it could not be written."""
    try:
        line = json.dumps(event, ensure_ascii=False)
    except (TypeError, ValueError):
        return False
    try:
        with _lock:
            handle = _file
            if handle is None:
                return False
            handle.write(line + "\n")
            handle.flush()
            # flush() alone does not survive a process or system crash; the
            # intent of a change has to be durable before the file is touched.
            os.fsync(handle.fileno())
    except (OSError, ValueError) as error:
        _report_write_error(error)
        return False
    return True


def record(op: str, **data: object) -> None:
    """Append one event. Never raises, never interrupts the run."""
    event = {"v": SCHEMA, "ts": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "op": op}
    event.update(_absolute(dict(data)))
    _write_event(event)


def record_strict(op: str, **data: object) -> None:
    """Append one event and raise when it cannot be stored.

    Used for the intent of a change: without a stored intent the file must not
    be touched, because a later restore could not know about it.
    """
    event = {"v": SCHEMA, "ts": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "op": op}
    event.update(_absolute(dict(data)))
    if not _write_event(event):
        raise JournalWriteError(i18n.t("journal.error.intent", op=op))


def record_tags(path: Path, before: dict, after: dict) -> None:
    """Remember a tag change: the old values are what undo writes back."""
    record("tags", path=str(path), before=dict(before), after=dict(after))


def record_move(op: str, source: Path, target: Path, mode: str = "") -> None:
    """Remember a move (``op`` is "rename"/"sort"/"copy"/"dedupe").

    The state of the file at ``target`` is stored as well: an undo may only
    move it back while it is still the very file this run placed there.
    """
    data: dict[str, object] = {"source": str(source), "target": str(target)}
    if mode:
        data["mode"] = mode
    state = file_state(target)
    if state:
        data["state"] = state
    record(op, **data)


def request_stop() -> None:
    """Stop starting further changes: a completion could not be stored."""
    global _stop_requested
    with _lock:
        _stop_requested = True


def stop_requested() -> bool:
    """True when the run must not start another change."""
    with _lock:
        return _stop_requested


def begin(op: str, **data: object) -> str:
    """Announce a change and return its operation id.

    Raises :class:`JournalWriteError` when the intent cannot be stored; the
    caller must then leave the file untouched.  Without an open journal the
    call is a no-op and returns an empty id.
    """
    with _lock:
        open_journal = _file is not None
        stopped = _stop_requested
    if not open_journal:
        return ""
    if stopped:
        raise JournalWriteError(i18n.t("journal.error.stopped"))
    operation = next_operation_id()
    record_strict(op, status=INTENT, op_id=operation, run=_run_id, **data)
    return operation


def complete(op: str, operation: str, **data: object) -> None:
    """Confirm a change with the resulting file state.

    Raises :class:`JournalCompletionError` when the completion cannot be
    stored: the change already happened, so the run must stop and report it
    instead of pretending success.
    """
    if not operation:
        return
    event = {"v": SCHEMA, "ts": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "op": op,
             "status": DONE, "op_id": operation, "run": _run_id}
    event.update(_absolute(dict(data)))
    if not _write_event(event):
        request_stop()
        raise JournalCompletionError(
            i18n.t("journal.error.complete", op=op))


def fail(op: str, operation: str, error: object, **data: object) -> None:
    """Record a failed change; a failure to store it is only reported."""
    if not operation:
        return
    record(op, status=FAILED, op_id=operation, run=_run_id,
           error=str(error), **data)


def file_state(path: Path) -> dict[str, object]:
    """Size, mtime and content digest of ``path``; empty when unreadable.

    The digest is what makes the check sound: a replaced file with the same
    size and a preserved timestamp is still detected.
    """
    try:
        stat = Path(path).stat()
    except OSError:
        return {}
    state: dict[str, object] = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    try:
        state["sha256"] = content_digest(Path(path))
    except OSError:
        pass
    return state


def record_failure(op: str, error: object, **data: object) -> None:
    """Remember a change that failed, so a restore can report it."""
    record(op, status="error", error=str(error), **data)


def read_journal(path: Path):
    """Yield every readable event of ``path``; broken lines are skipped."""
    for event, _broken in _read_events(path):
        if event is not None:
            yield event


def _read_events(path: Path):
    """Yield ``(event, broken_line)`` pairs; a broken line is reported once."""
    try:
        with Path(path).open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    yield None, line
                    continue
                if isinstance(event, dict) and event.get("op"):
                    yield event, ""
    except OSError:
        return


def damage(path: Path) -> list[str]:
    """Unreadable lines of ``path``; an empty list means the journal is intact."""
    return [line for event, line in _read_events(path) if event is None]


def read_header(path: Path) -> dict:
    """Header event (``op=run``) of a journal, or an empty dict."""
    for event in read_journal(path):
        if event.get("op") == "run":
            return event
    return {}


def schema_version(path: Path) -> int:
    """Schema version of ``path`` (0 when it has no readable header)."""
    header = read_header(path)
    try:
        return int(header.get("v", 0))
    except (TypeError, ValueError):
        return 0


def _resolve(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split events into completed changes and unresolved intents.

    An intent is resolved by the completion or failure event that carries the
    same ``op_id``.  An intent without either is *not* a completed change: the
    run may have stopped between the two writes, so the file state decides -
    and that decision belongs to the restore, not to this parser.
    """
    completed: list[dict] = []
    pending: dict[str, dict] = {}
    for event in events:
        op = str(event.get("op") or "")
        if op == "run":
            continue
        status = str(event.get("status") or DONE)
        operation = str(event.get("op_id") or "")
        if status == INTENT:
            pending[operation] = event
            continue
        if operation and operation in pending:
            pending.pop(operation, None)
        if status == FAILED:
            completed.append(event)
            continue
        completed.append(event)
    return completed, list(pending.values())


def plan_restore(path: Path) -> list[dict]:
    """Events of ``path`` in the order they have to be undone.

    Only completed changes are planned.  An intent without a completion is
    reported by :func:`unresolved` and never undone automatically.
    """
    events = list(read_journal(path))
    cwd = read_header(path).get("cwd")
    base = Path(str(cwd)) if cwd else Path.cwd()
    completed, _pending = _resolve(events)
    planned = []
    for event in completed:
        if event.get("op") == "runmode":
            continue
        event = dict(event)
        for key in ("path", "source", "target"):
            value = event.get(key)
            if isinstance(value, str) and value and not Path(value).is_absolute():
                event[key] = str(base / value)
        planned.append(event)
    return list(reversed(planned))


def unresolved(path: Path) -> list[dict]:
    """Intents of ``path`` that have neither a completion nor a failure."""
    events = list(read_journal(path))
    _completed, pending = _resolve(events)
    return pending


def identity_gaps(path: Path) -> int:
    """Number of undoable events without a recorded file identity.

    Journals written before the state was stored cannot prove that the file
    at a path is still the one the run changed.  The count is reported so the
    limitation is visible instead of being silently assumed away.
    """
    gaps = 0
    for event in plan_restore(path):
        op = str(event.get("op") or "")
        if op not in UNDOABLE:
            continue
        if str(event.get("status") or DONE) == FAILED:
            continue
        if not isinstance(event.get("state"), dict):
            gaps += 1
    return gaps


def is_restore_journal(path: Path) -> bool:
    """True when ``path`` records a restore run, not a normal change run."""
    for event in read_journal(path):
        if event.get("op") == "runmode":
            return str(event.get("mode") or "") == "restore"
    return False


def mark_restore(source: Path | str | None = None) -> None:
    """Mark the open journal as a restore run.

    A restore writes its own journal; that journal must never be offered as
    the next normal undo candidate, otherwise a second restore would undo the
    first one.  The undone journal is recorded as well, so the run stays
    traceable.
    """
    data: dict[str, object] = {"mode": "restore"}
    if source:
        data["journal"] = str(source)
    record("runmode", **data)


def summarize(events) -> dict[str, int]:
    """Count the events per operation, in the order of :data:`UNDOABLE`."""
    counts: dict[str, int] = {}
    for event in events:
        op = str(event.get("op"))
        counts[op] = counts.get(op, 0) + 1
    return {op: counts[op] for op in sorted(counts, key=_op_order)}


def _op_order(op: str) -> tuple[int, str]:
    return (UNDOABLE.index(op) if op in UNDOABLE else len(UNDOABLE), op)


def find_journals(limit: int | None = JOURNAL_KEEP) -> list[Path]:
    """Available journals, newest first."""
    def key(path: Path) -> tuple[int, str]:
        try:
            return path.stat().st_mtime_ns, path.name
        except OSError:
            return 0, path.name

    try:
        files = sorted(config.current_paths().log_dir.glob(f"{LOG_PREFIX}_*{JOURNAL_SUFFIX}"),
                       key=key, reverse=True)
    except OSError:
        return []
    return files if limit is None else files[:limit]


def has_undoable_events(path: Path) -> bool:
    """True when the journal records at least one step an undo can perform."""
    if is_restore_journal(path):
        return False
    completed, _pending = _resolve(list(read_journal(path)))
    for event in completed:
        op = str(event.get("op") or "")
        if op not in UNDOABLE:
            continue
        if str(event.get("status") or DONE) == FAILED:
            continue
        if op == "tags" and not event.get("before"):
            continue
        return True
    return False


def latest_journal() -> Path | None:
    """The newest journal of an **earlier** run with undoable operations.

    A run that changed nothing (for example a sort that only skipped identical
    files) still writes a journal; it must not hide the last run that really
    did something.
    """
    current = latest_path()
    for path in find_journals(limit=None):
        if current is not None and path == current:
            continue
        if has_undoable_events(path):
            return path
    return None


def resolve_journal(path: Path | str | None = None) -> Path | None:
    """The journal to undo: the given one, else the most recent."""
    if path:
        return Path(path).expanduser()
    return latest_journal()


def _link_latest(path: Path) -> None:
    """Point ``latest_journal.jsonl`` at the newest journal (like latest.log)."""
    link = config.current_paths().log_dir / LATEST_JOURNAL_NAME
    try:
        link.unlink(missing_ok=True)
        link.symlink_to(path.name)
    except OSError:
        pass


def _prune_journals(keep: int = JOURNAL_KEEP) -> None:
    """Throw away everything past the newest JOURNAL_KEEP."""
    for old in find_journals(limit=None)[keep:]:
        try:
            old.unlink()
        except OSError:
            pass
