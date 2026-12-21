"""The ``tags`` operation: clean artist, album, title, genre and numbers."""

from __future__ import annotations

import csv
import io
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import i18n, journal
from ..cancel import NO_CANCEL, Cancelled
from ..config import WRITE_WORKERS
from ..fileops import atomic_write_new_text
from ..files import iter_audio
from ..output import (banner, bounded_submit, colorize, message, progress,
                      report_plan, report_stats, require_run_context)
from ..rules import clean_artist, clean_genre, clean_text_field
from ..rules import snapshot as rules_snapshot
from ..settings import resolve_track_format
from ..tags import TAG_FIELDS, probe_many, write_tags
from ..backup import backup_files
from .common import (CmdArgs, _check_task_paths, _copy_tree, _existing_copies,
                     _finish, _report_partial_copies)

#: ``1``, ``01`` or ``3/12`` - only these forms are normalised.
_NUMBER_RE = re.compile(r"^(\d+)(?:/\d+)?$")


def _normalise_number(value: str, mode: str) -> str:
    """Normalise a track/disc value without touching anything unexpected.

    ``keep`` returns the value unchanged.  ``number`` turns ``1/11`` into
    ``1``; ``padded`` additionally writes ``01``.  Values that are not a
    plain number (``A1``, ``1a``, empty, ``1; 2``) stay as they are.
    """
    text = (value or "").strip()
    if not text or mode not in ("number", "padded"):
        return value
    match = _NUMBER_RE.match(text)
    if match is None:
        return value
    number = int(match.group(1))
    return f"{number:02d}" if mode == "padded" else str(number)


def _relative_name(root: Path, path: Path) -> str:
    """Path for a diff line: relative to ``root`` when possible."""
    try:
        return str(path.relative_to(root))
    except (ValueError, OSError):
        return str(path)


def _print_tag_diff(groups: dict[str, dict[tuple[str, str], list[Path]]],
                    root: Path) -> None:
    """Print the planned tag changes grouped by field and old/new value."""
    message()
    message(i18n.t("task.diff.title"))
    if not groups:
        message(i18n.t("task.diff.none"))
        return
    for field in TAG_FIELDS:
        entries = groups.get(field)
        if not entries:
            continue
        message(f"  {field}")
        for (old, new), paths in sorted(
                entries.items(), key=lambda item: (item[0][0].casefold(),
                                                   item[0][1].casefold())):
            old_text = colorize(old or "∅", "red")
            new_text = colorize(new or "∅", "green")
            message(f"    {old_text}  ->  {new_text}  ({len(paths)})")
            for path in sorted(paths, key=lambda item: str(item).casefold()):
                message(f"      {colorize(_relative_name(root, path), 'dim')}")


def _write_diff_csv(groups: dict[str, dict[tuple[str, str], list[Path]]],
                    target: Path) -> int:
    """Write the planned tag changes in the ``fixes`` CSV format; return the rows."""
    def absolute(path: Path) -> str:
        try:
            return str(path.resolve())
        except OSError:
            return str(path)

    rows: list[tuple[str, str, str, str]] = []
    for field in TAG_FIELDS:
        for (old, new), paths in groups.get(field, {}).items():
            for path in paths:
                rows.append((absolute(path), field, old, new))
    rows.sort(key=lambda row: (row[0].casefold(), TAG_FIELDS.index(row[1])))

    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter=";", lineterminator="\n")
    writer.writerow(("path", "field", "old", "new"))
    writer.writerows(rows)
    atomic_write_new_text(target, stream.getvalue())
    return len(rows)


def apply_tag_plan(plan: list[tuple[Path, dict, dict]], cancel,
                   failed: list[Path] | None = None) -> tuple[int, int]:
    """Write planned tag changes to ``plan``; returns (written, errors).

    ``plan`` holds ``(path, before, diff)`` entries. Raises :class:`Cancelled`
    after stopping the workers when the run is cancelled. Failed paths are
    appended to ``failed`` when the caller needs to know which stayed old.
    """
    if not plan:
        return 0, 0
    changed = len(plan)
    errors = 0
    done_count = 0
    message()
    message(i18n.t("task.writing", count=changed))
    lock = threading.Lock()

    def store(path: Path, before: dict, diff: dict) -> None:
        nonlocal done_count, errors
        old = {key: before[key] for key in diff} if before else {}
        operation = ""
        try:
            cancel.check()
            # The intent has to be durable before the file changes: without it
            # a later restore could not know that this file was touched.
            operation = journal.begin("tags", path=str(path), before=old,
                                      after=dict(diff))
            write_tags(path, diff)
            journal.complete("tags", operation, path=str(path), before=old,
                             after=dict(diff), state=journal.file_state(path))
            with lock:
                done_count += 1
                message(i18n.t("task.ok", name=path.name))
        except Cancelled:
            raise
        except journal.JournalCompletionError as error:
            # The file is changed but the completion is missing: stop the run
            # and report it instead of counting the file as done.
            journal.fail("tags", operation, error, path=str(path), before=old)
            with lock:
                errors += 1
                if failed is not None:
                    failed.append(path)
                message(i18n.t("journal.error.stopped"))
                message(i18n.t("task.error.file", name=path.name, error=error))
        except Exception as error:
            journal.fail("tags", operation, error, path=str(path), before=old)
            with lock:
                errors += 1
                if failed is not None:
                    failed.append(path)
                message(i18n.t("task.error.file", name=path.name, error=error))

    def store_entry(entry: tuple[Path, dict, dict]) -> None:
        store(*entry)

    pool = ThreadPoolExecutor(max_workers=WRITE_WORKERS)
    futures = bounded_submit(pool, store_entry, plan)
    try:
        for done, (_entry, future) in enumerate(futures, start=1):
            cancel.check()
            future.result()
            progress(done, changed, i18n.t("task.progress.writing"))
    except Cancelled:
        futures.cancel()
        raise
    finally:
        pool.shutdown(wait=True)
    return done_count, errors


def cmd_tags(args: CmdArgs) -> int:
    """Clean the tags of every audio file below ``args.folder``.

    Without a target the files are cleaned in place. With a target the whole
    folder is copied there first and only the copies are cleaned, so the
    source keeps its original tags.
    """
    require_run_context()
    cancel = getattr(args, "cancel", NO_CANCEL)
    deferred = bool(getattr(args, "defer_writes", False))
    if not _check_task_paths("tags", args.folder, getattr(args, "target", None)):
        return 2
    root = Path(args.folder).expanduser()
    target = Path(args.target).expanduser() if getattr(args, "target", None) else None

    banner(i18n.t("task.title.tags"), not args.apply)
    skipped_links: list[Path] = []
    files = list(iter_audio(root, skipped=skipped_links))
    total = len(files)
    message(i18n.t("task.label.folder", value=root))
    if target is not None:
        message(i18n.t("task.label.copy_target", value=target))
    message(i18n.t("task.label.files", value=total))
    for path in skipped_links:
        message(i18n.t("task.skip.symlink", name=path.name))
    message()

    copied = 0
    copy_mapping: dict[Path, Path] = {}
    if target is not None:
        try:
            mapping, copy_errors = _copy_tree(files, root, target, bool(args.apply), cancel)
        except Cancelled:
            message(i18n.t("task.cancelled"))
            return 130
        if copy_errors:
            message(i18n.t("task.copy.aborted"))
            _report_partial_copies(target, _existing_copies(mapping))
            return 2
        copied = len(mapping)
        copy_mapping = mapping
        if args.apply:
            files = [mapping[path] for path in files if path in mapping]
            total = len(files)
            message()

    try:
        unreadable: list[Path] = []
        tags_list = probe_many(files, report=lambda i, name: progress(i, total, name),
                               cancel=cancel, unreadable=unreadable)
    except Cancelled:
        message(i18n.t("task.cancelled"))
        return 130

    pipeline_state = getattr(args, "pipeline_state", None)
    if pipeline_state is not None:
        pipeline_state["files"] = list(files)
        pipeline_state["unreadable"] = list(unreadable)
        for key in ("tags", "paths", "tag_diffs", "original_tags", "current"):
            pipeline_state.setdefault(key, {})

    plan: list[tuple[Path, dict, dict]] = []
    bad = set(unreadable)
    custom = rules_snapshot()
    track_format = (getattr(args, "track_format", None)
                    or resolve_track_format())
    diff_mode = bool(getattr(args, "diff", False))
    diff_csv_path = (Path(str(getattr(args, "diff_csv", "") or "")).expanduser()
                     if getattr(args, "diff_csv", None) else None)
    diff_groups: dict[str, dict[tuple[str, str], list[Path]]] = {}
    reverse_mapping = {copy: source for source, copy in copy_mapping.items()}
    try:
        for path, tags in zip(files, tags_list):
            cancel.check()
            if path in bad:
                continue
            source_path = reverse_mapping.get(path, path)
            display_path = copy_mapping.get(source_path, source_path)
            new = {
                "artist":       clean_artist(tags["artist"], custom),
                "album_artist": clean_artist(tags["album_artist"], custom),
                "title":        clean_text_field(tags["title"]),
                "album":        clean_text_field(tags["album"]),
                "genre":        clean_genre(tags["genre"], custom),
                "track":        _normalise_number(tags.get("track", ""), track_format),
                "disc":         _normalise_number(tags.get("disc", ""), track_format),
            }
            diff = {k: v for k, v in new.items() if v != tags.get(k, "")}
            if pipeline_state is not None:
                pipeline_state["tags"][path] = {**tags, **new}
                pipeline_state["original_tags"][path] = dict(tags)
                pipeline_state["paths"].setdefault(path, path)
                pipeline_state["current"].setdefault(path, path)
                if deferred and diff:
                    pipeline_state["tag_diffs"][path] = (
                        {key: tags.get(key, "") for key in diff}, diff)
            if diff:
                report_plan("tags", path=display_path,
                            changes={key: (tags.get(key, ""), value)
                                     for key, value in diff.items()},
                            source=str(source_path), target=str(display_path))
            if not diff:
                continue

            if diff_mode or diff_csv_path is not None:
                for key, value in diff.items():
                    group = diff_groups.setdefault(key, {})
                    group.setdefault((tags.get(key, ""), value), []).append(display_path)

            plan.append((path, tags, diff))
            if not diff_mode:
                message(f"  {path.name}")
                for key, value in diff.items():
                    message(f"      {key:<13} '{tags.get(key, '')}'  ->  '{value}'")
    except Cancelled:
        message(i18n.t("task.cancelled"))
        return 130

    if diff_mode:
        _print_tag_diff(diff_groups, root)
    if diff_csv_path is not None:
        try:
            rows = _write_diff_csv(diff_groups, diff_csv_path)
        except FileExistsError:
            message(i18n.t("task.diff.csv_exists", path=diff_csv_path))
            return 2
        except OSError as error:
            message(i18n.t("task.diff.csv_error", path=diff_csv_path, error=error))
            return 2
        message(i18n.t("task.diff.csv", path=diff_csv_path, count=rows))

    changed = len(plan)
    errors = 0
    unreadable_count = len(unreadable)
    for path in unreadable:
        message(i18n.t("task.error.unreadable", name=path.name))
    if unreadable_count:
        # "Nothing to change" and "nothing could be read" are different
        # results: the second one is a failure, not a clean run.
        message(i18n.t("task.unreadable.count", count=unreadable_count,
                       total=total))
    backup_folder: Path | None = None
    done_count = 0

    if args.apply and plan and not deferred:
        if getattr(args, "backup", False):
            # With a target the plan holds the copies, so the backup keeps its
            # structure relative to the target - not to the untouched source.
            backup_root = target if target is not None else root
            try:
                backup_folder = backup_files(
                    backup_root, [path for path, _, _ in plan], cancel)
            except Cancelled:
                message(i18n.t("task.cancelled"))
                return 130
            if backup_folder is None:
                message(i18n.t("task.backup.aborted"))
                # The copies exist already; a bare "aborted" would read as if
                # the target folder were still untouched.
                _report_partial_copies(target, _existing_copies(copy_mapping))
                return 2
        failed_paths: list[Path] = []
        try:
            done_count, errors = apply_tag_plan(plan, cancel, failed_paths)
        except Cancelled:
            message(i18n.t("task.cancelled"))
            return 130
        if pipeline_state is not None and failed_paths:
            originals = pipeline_state.get("original_tags", {})
            for path in failed_paths:
                if path in originals:
                    pipeline_state["tags"][path] = dict(originals[path])

    if args.apply and not deferred:
        changed = done_count

    if copied:
        message(i18n.t("task.copied", count=copied))

    if total and unreadable_count == total:
        # No file could be read: reporting "0 changes" would look like a
        # library that is already clean.
        message(i18n.t("task.tags.none_readable", total=total))
        errors += 1
    elif not changed and not unreadable_count:
        message(i18n.t("task.tags.nothing"))

    _finish("task.tags.done", {"changed": changed, "total": total},
            changed=changed, errors=errors, applied=args.apply,
            hint="task.hint.apply")
    report_stats("tags", files=total, changed=changed, copied=copied,
                 skipped=max(total - changed - unreadable_count, 0),
                 unreadable=unreadable_count, errors=errors,
                 applied=bool(args.apply),
                 backup=str(backup_folder) if backup_folder else "")
    return 1 if errors else 0
