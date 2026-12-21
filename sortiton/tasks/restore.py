"""The ``restore`` command: undo the changes recorded in a journal."""

from __future__ import annotations

import os
from pathlib import Path

from .. import config, external, i18n, journal
from ..cancel import NO_CANCEL, Cancelled
from ..files import audio_digest, content_digest, same_content
from ..output import (banner, message, progress, report_plan, report_stats,
                      require_run_context)
from ..tags import TAG_FIELDS, read_info, write_tags
from ..backup import backup_files
from .common import CmdArgs, _SUMMARY_LINE, _finish, _no_clobber_move


def _tag_writer_available() -> bool:
    """True when a tag step can be written at all.

    A pure move undo needs neither mutagen nor ffmpeg; the dependency is
    checked per planned step, not for the whole command.
    """
    return any(external.available(tool) for tool in (external.MUTAGEN,
                                                     external.FFMPEG))


def _shown_name(entry: dict) -> str:
    """File name of a journal event or an undo step, for messages only."""
    for key in ("path", "source", "target"):
        value = entry.get(key)
        if value:
            return Path(str(value)).name
    return "?"


def _step_files(steps: list[dict]) -> list[Path]:
    """The files that would change, for the optional backup before an undo."""
    files: list[Path] = []
    seen: set[str] = set()
    for step in steps:
        path = step.get("backup") or step.get("path") or step.get("source")
        if path is None:
            path = step.get("target")
        if path is None:
            continue
        path = Path(path)
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        files.append(path)
    return files


def _common_root(paths: list[Path]) -> Path:
    """Folder the backup keeps its relative structure from."""
    try:
        return Path(os.path.commonpath([str(path.parent) for path in paths]))
    except (ValueError, OSError):
        return paths[0].parent


def _copy_unchanged(original: Path, copy: Path) -> bool:
    """True when ``copy`` still holds the original file's content and tags.

    Undoing tags rewrites the metadata container (for example FLAC padding),
    so the bytes can differ even though the copy is semantically unchanged.
    A same-size copy with identical parsed metadata is *not* enough: two
    different recordings can share size and tags.  The audio stream itself has
    to match, otherwise the copy is kept.
    """
    if same_content(original, copy):
        return True
    try:
        if original.stat().st_size != copy.stat().st_size:
            return False
    except OSError:
        return False
    first, second = read_info(original), read_info(copy)
    if first.error or second.error or first != second:
        return False
    digest = audio_digest(original)
    return bool(digest) and digest == audio_digest(copy)


def _same_file_state(step: dict, path: Path) -> bool:
    """True when ``path`` is still the file the journal recorded.

    The journal stores size, mtime and inode of the moved file.  A file that
    was replaced (or edited) since then must not be moved back: the undo would
    carry a foreign file to the old name.  Journals without that data (written
    by an older version) cannot be checked and are accepted.
    """
    recorded = step.get("state")
    if not isinstance(recorded, dict):
        return True
    try:
        stat = path.stat()
    except OSError:
        return False
    for key, value in (("size", stat.st_size), ("mtime_ns", stat.st_mtime_ns)):
        if key in recorded and recorded[key] != value:
            return False
    if "sha256" in recorded:
        try:
            if content_digest(path) != recorded["sha256"]:
                return False
        except OSError:
            return False
    return True


def _undo_step(step: dict) -> str:
    """Run one planned undo step.

    Returns ``done``, ``skipped`` (a conflict, nothing changed), ``kept`` (an
    explicit ``--keep-copies``) or ``error``.  Every change is announced in the journal
    before it happens, so a restore that stops halfway is itself traceable.
    """
    operation = ""
    try:
        op = step["op"]
        if op == "tags":
            path = step["path"]
            if not path.is_file():
                message(i18n.t("restore.skip.missing", name=path.name))
                return "skipped"
            info = read_info(path)
            actual = {field: info.joined(field, "; ")
                      for field in step["values"] if field in TAG_FIELDS}
            changed = [key for key, value in step["values"].items()
                       if actual.get(key, "") != step["current"].get(key, "")]
            if changed:
                message(i18n.t("restore.skip.changed", name=path.name,
                               fields=", ".join(sorted(changed))))
                return "skipped"
            if not _same_file_state(step, path):
                # Same tags, different file: another recording took the path.
                message(i18n.t("restore.skip.replaced", name=path.name))
                return "skipped"
            operation = journal.begin("tags", path=str(path),
                                      before=dict(step["current"]),
                                      after=dict(step["values"]))
            write_tags(path, step["values"])
            journal.complete("tags", operation, path=str(path),
                             before=dict(step["current"]),
                             after=dict(step["values"]),
                             state=journal.file_state(path))
            message(i18n.t("restore.ok.tags", name=path.name))
            return "done"

        if op == "copy":
            copy = step["target"]
            if not copy.is_file():
                message(i18n.t("restore.skip.missing", name=copy.name))
                return "skipped"
            if not step["original"].is_file():
                message(i18n.t("restore.skip.only_copy", name=copy.name))
                return "skipped"
            if not _copy_unchanged(step["original"], copy):
                message(i18n.t("restore.skip.modified", name=copy.name))
                return "skipped"
            operation = journal.begin("rmfile", path=str(copy))
            copy.unlink()
            journal.complete("rmfile", operation, path=str(copy))
            message(i18n.t("restore.ok.copy", name=copy.name))
            return "done"

        if op == "move":
            source = step["source"]
            target = step["target"]
            if not source.is_file():
                message(i18n.t("restore.skip.missing", name=source.name))
                return "skipped"
            if not _same_file_state(step, source):
                message(i18n.t("restore.skip.replaced", name=source.name))
                return "skipped"
            if target.exists():
                message(i18n.t("restore.skip.exists", name=target.name))
                return "skipped"
            target.parent.mkdir(parents=True, exist_ok=True)
            operation = journal.begin(step["kind"], source=str(source),
                                      target=str(target), mode="move")
            _no_clobber_move(source, target)
            journal.complete(step["kind"], operation, source=str(source),
                             target=str(target), mode="move",
                             state=journal.file_state(target))
            message(i18n.t("restore.ok.move", name=source.name))
            return "done"
    except journal.JournalCompletionError as error:
        journal.fail("restore", operation, error,
                     source=str(step.get("source") or step.get("path") or ""))
        message(i18n.t("journal.error.stopped"))
        message(i18n.t("task.error.file", name=_shown_name(step), error=error))
        return "error"
    except Exception as error:
        journal.fail("restore", operation, error,
                     source=str(step.get("source") or step.get("path") or ""))
        message(i18n.t("task.error.file", name=_shown_name(step), error=error))
        return "error"

    return "skipped"


def _list_journals() -> int:
    """Print the available journals (``restore --list``)."""
    files = journal.find_journals()
    if not files:
        message(i18n.t("restore.list.none", path=config.current_paths().log_dir))
        return 0

    message(i18n.t("restore.list.title", count=len(files)))
    for path in files:
        counts = journal.summarize(journal.plan_restore(path))
        summary = ", ".join(f"{op} {count}" for op, count in counts.items())
        header = journal.read_header(path)
        message(i18n.t("restore.list.entry", name=path.name,
                       start=str(header.get("ts", ""))[:16],
                       summary=summary or i18n.t("restore.list.empty")))
    return 0


def cmd_restore(args: CmdArgs) -> int:
    """Undo the changes of an earlier run (recorded in its journal)."""
    require_run_context()
    if getattr(args, "list_journals", False):
        return _list_journals()

    path = journal.resolve_journal(getattr(args, "journal", None))
    if path is None or not Path(path).is_file():
        message(i18n.t("restore.error.no_journal", path=str(path or "-")))
        return 2

    version = journal.schema_version(path)
    if version > journal.SCHEMA:
        message(i18n.t("restore.error.schema", version=version,
                       known=journal.SCHEMA))
        return 2

    # The restore writes its own journal; marking it keeps a second restore
    # from picking it up as the next normal undo candidate.
    journal.mark_restore(path)

    events = journal.plan_restore(path)
    banner(i18n.t("task.title.restore"), not args.apply)
    message(i18n.t("task.label.journal", value=path))
    message(i18n.t("task.label.events", value=len(events)))
    message()

    # A damaged journal is reported, never silently shortened: a plan built
    # from the readable remainder could undo the wrong half of a run.
    broken = journal.damage(path)
    if broken:
        message(i18n.t("journal.damaged", count=len(broken)))
    pending = journal.unresolved(path)
    if pending:
        message(i18n.t("journal.unresolved", count=len(pending)))
    gaps = journal.identity_gaps(path)
    if gaps:
        message(i18n.t("journal.legacy", count=gaps))

    keep_copies = bool(getattr(args, "keep_copies", False))
    cancel = getattr(args, "cancel", NO_CANCEL)
    steps: list[dict] = []
    skipped = 0
    kept = 0

    if not events:
        message(i18n.t("restore.nothing"))
        message(_SUMMARY_LINE)
        report_stats("restore", files=0, changed=0, skipped=0, errors=0,
                     applied=bool(args.apply))
        return 0

    state: dict[Path, bool] = {}
    origin: dict[Path, Path] = {}

    def exists(path: Path) -> bool:
        return state.get(path, path.is_file())

    def now(path: Path) -> Path:
        """Where ``path`` lies right now, before the first undo step runs."""
        return origin.get(path, path)

    def plan_move(source: Path, target: Path) -> None:
        """Remember that undoing moves ``target`` back to ``source``."""
        state[target] = False
        state[source] = True
        origin[source] = now(target)
        origin.pop(target, None)

    for event in events:
        op = str(event.get("op"))

        if str(event.get("status") or "ok") == "error":
            message(i18n.t("restore.skip.failed", name=_shown_name(event)))
            skipped += 1
            continue

        if op == "tags":
            target = Path(str(event.get("path", "")))
            values = {str(key): str(value)
                      for key, value in (event.get("before") or {}).items()}
            if not values:
                skipped += 1
                continue
            if not exists(target):
                message(i18n.t("restore.skip.missing", name=target.name))
                skipped += 1
                continue
            current = {str(key): str(value)
                       for key, value in (event.get("after") or {}).items()}
            if not _tag_writer_available():
                message(i18n.t("restore.error.tag_writer"))
                return 2
            steps.append({"op": "tags", "path": target, "values": values,
                          "current": current, "backup": now(target),
                          "state": event.get("state")})
            report_plan("tags", path=target,
                        changes={key: (current.get(key, ""), value)
                                 for key, value in values.items()})
            message(f"  {target.name}")
            for key, value in values.items():
                message(f"      {key:<13} '{current.get(key, '')}'  ->  '{value}'")
            continue

        if op == "copy":
            original = Path(str(event.get("source", "")))
            copy = Path(str(event.get("target", "")))
            if keep_copies:
                message(i18n.t("restore.skip.keep_copy", name=copy.name))
                kept += 1
                continue
            if not exists(copy):
                message(i18n.t("restore.skip.missing", name=copy.name))
                skipped += 1
                continue
            if not exists(original):
                message(i18n.t("restore.skip.only_copy", name=copy.name))
                skipped += 1
                continue
            steps.append({"op": "copy", "target": copy, "original": original,
                          "backup": now(copy)})
            state[copy] = False
            report_plan("sort", source=copy, target=original)
            message(i18n.t("restore.remove_copy", name=copy.name))
            continue

        if op in ("rename", "sort", "dedupe"):
            source = Path(str(event.get("source", "")))
            target = Path(str(event.get("target", "")))
            if not exists(target):
                message(i18n.t("restore.skip.missing", name=target.name))
                skipped += 1
                continue
            # Check the *simulated* origin: in a chain A -> B -> C the file
            # that has to go back to A lies at C right now, not at B.  The
            # step itself still moves from ``target``, because the earlier
            # undo steps put the file back there before it runs.
            current = now(target)
            if (current.is_file()
                    and not _same_file_state({"state": event.get("state")}, current)):
                message(i18n.t("restore.skip.replaced", name=current.name))
                skipped += 1
                continue
            if exists(source):
                message(i18n.t("restore.skip.exists", name=source.name))
                skipped += 1
                continue
            steps.append({"op": "move", "kind": op, "source": target,
                          "target": source, "backup": now(target),
                          "state": event.get("state")})
            plan_move(source, target)
            report_plan(op, source=target, target=source)
            message(f"  {target.name}  ->  {source}")
            continue

        message(i18n.t("restore.skip.unknown", op=op))
        skipped += 1

    planned = len(steps)
    changed = planned
    errors = 0
    backup_folder: Path | None = None

    if args.apply and steps:
        if getattr(args, "backup", False):
            changed_files = _step_files(steps)
            try:
                backup_folder = backup_files(
                    _common_root(changed_files), changed_files, cancel)
            except Cancelled:
                message(i18n.t("task.cancelled"))
                return 130
            if backup_folder is None:
                message(i18n.t("task.backup.aborted"))
                return 2

        message()
        message(i18n.t("restore.undoing", count=planned))
        done_count = 0
        late_skipped = 0
        kept = 0

        for index, step in enumerate(steps, start=1):
            try:
                cancel.check()
            except Cancelled:
                message(i18n.t("task.cancelled"))
                return 130
            outcome = _undo_step(step)
            if outcome == "done":
                done_count += 1
            elif outcome == "kept":
                kept += 1
            elif outcome == "skipped":
                late_skipped += 1
            else:
                errors += 1
            progress(index, planned, i18n.t("task.progress.restore"))

        changed = done_count
        skipped += late_skipped

    _finish("restore.done",
            {"changed": changed, "skipped": skipped, "total": len(events)},
            changed=changed, errors=errors, applied=args.apply)
    report_stats("restore", files=len(events), changed=changed, skipped=skipped,
                 errors=errors, applied=bool(args.apply), kept=kept,
                 backup=str(backup_folder) if backup_folder else "")
    return 1 if errors else 0
