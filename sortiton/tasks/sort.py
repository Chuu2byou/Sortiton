"""The ``sort`` operation: copy or move files into artist/album folders."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import i18n, journal
from ..backup import backup_files
from ..cancel import NO_CANCEL, Cancelled
from ..config import COPY_WORKERS, FALLBACK_ARTIST
from ..files import build_name, free_target, iter_audio, safe_name, same_content
from ..output import (banner, bounded_submit, current_run_context, message,
                      progress, report_plan, report_stats, require_run_context)
from ..tags import probe_many
from .common import (CmdArgs, _check_task_paths, _finish, _no_clobber_copy,
                     _no_clobber_move, _report_partial_copies, _target_name)
from .tags import apply_tag_plan


def _place_files(plan: list[tuple[Path, Path]], target: Path, move: bool,
                 apply: bool, cancel,
                 placed_files: dict[Path, Path] | None = None) -> tuple[int, int]:
    """Copy/move planned files into the library; returns (placed, errors).

    The single implementation of the placement step: ``cmd_sort`` and the
    ``all`` pipeline both go through it, so a fix here reaches every caller.
    Without ``apply`` nothing is touched and ``(0, 0)`` is returned.
    """
    if not plan or not apply:
        return 0, 0

    placed = 0
    errors = 0
    lock = threading.Lock()

    def place(source: Path, destination: Path) -> None:
        nonlocal placed, errors
        cancel.check()
        operation = ""
        kind = "sort" if move else "copy"
        mode = "move" if move else "copy"
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            cancel.check()
            operation = journal.begin(kind, source=str(source),
                                      target=str(destination), mode=mode)
            if move:
                _no_clobber_move(source, destination)
            else:
                _no_clobber_copy(source, destination)
            journal.complete(kind, operation, source=str(source),
                             target=str(destination), mode=mode,
                             state=journal.file_state(destination))
            with lock:
                placed += 1
                if placed_files is not None:
                    placed_files[source] = destination
                message(f"  {source.name}  ->  {_target_name(target, destination)}")
        except Cancelled:
            raise
        except journal.JournalCompletionError as error:
            journal.fail(kind, operation, error, source=str(source),
                         target=str(destination))
            with lock:
                errors += 1
                message(i18n.t("journal.error.stopped"))
                message(i18n.t("task.error.file", name=source.name, error=error))
        except Exception as error:
            journal.fail(kind, operation, error, source=str(source),
                         target=str(destination))
            with lock:
                errors += 1
                message(i18n.t("task.error.file", name=source.name, error=error))

    def place_pair(pair: tuple[Path, Path]) -> None:
        place(*pair)

    pool = ThreadPoolExecutor(max_workers=COPY_WORKERS)
    futures = bounded_submit(pool, place_pair, plan)
    try:
        for done, (_item, future) in enumerate(futures, start=1):
            cancel.check()
            future.result()
            progress(done, len(plan), i18n.t("task.progress.sorting"))
    except Cancelled:
        futures.cancel()
        raise
    finally:
        pool.shutdown(wait=True)
    return placed, errors


def cmd_sort(args: CmdArgs) -> int:
    """Sort the files below ``args.source`` into ``args.target``."""
    require_run_context()
    cancel = getattr(args, "cancel", NO_CANCEL)
    if not _check_task_paths("sort", args.source, args.target):
        return 2
    source = Path(args.source).expanduser()
    target = Path(args.target).expanduser()

    action = i18n.t("task.action.move") if args.move else i18n.t("task.action.copy")
    banner(i18n.t("task.title.sort", action=action), not args.apply)
    message(i18n.t("task.label.source", value=source))
    message(i18n.t("task.label.target", value=target))
    message(i18n.t("task.label.pattern", value=args.pattern))
    message()

    pipeline_state = getattr(args, "pipeline_state", None)
    reuse = (pipeline_state is not None
             and pipeline_state.get("files") is not None)
    if reuse:
        files = list(pipeline_state["files"])
        total = len(files)
        unreadable: list[Path] = list(pipeline_state.get("unreadable", []))
        tags_list: list[dict] | None = None
        message()
    else:
        skipped_links: list[Path] = []
        files = list(iter_audio(source, skipped=skipped_links))
        total = len(files)
        message()
        for path in skipped_links:
            message(i18n.t("task.skip.symlink", name=path.name))
        try:
            unreadable = []
            tags_list = probe_many(files, report=lambda i, name: progress(i, total, name),
                                   cancel=cancel, unreadable=unreadable)
        except Cancelled:
            message(i18n.t("task.cancelled"))
            return 130

    used: set[str] = set()
    plan: list[tuple[Path, Path]] = []
    skipped = len(unreadable)
    errors = 0
    for path in unreadable:
        message(i18n.t("task.error.unreadable", name=path.name))
    bad = set(unreadable)

    try:
        pairs = ((path, None) for path in files) if reuse else zip(files, tags_list)
        for path, tags in pairs:
            cancel.check()
            if path in bad:
                continue
            current_path = path
            planned_source = path
            tags_changed = False
            if reuse:
                planned_tags = pipeline_state["tags"].get(path)
                if planned_tags is None:
                    continue
                original_tags = pipeline_state.get("original_tags", {}).get(path, tags)
                tags_changed = planned_tags != original_tags
                tags = planned_tags
                current_path = pipeline_state.get("current", {}).get(path, path)
                planned_source = pipeline_state.get("paths", {}).get(
                    path, current_path)
            elif pipeline_state is not None:
                planned_tags = pipeline_state["tags"].get(path, tags)
                tags_changed = planned_tags != tags
                tags = planned_tags
                planned_source = pipeline_state["paths"].get(path, path)
            artist = tags["album_artist"] or tags["artist"] or FALLBACK_ARTIST
            album = tags["album"]
            base = build_name(tags, path.stem, args.pattern)

            relative = Path(safe_name(artist))
            if album:
                relative = relative / safe_name(album)
            target_path = target / relative / f"{base}{path.suffix}"

            if target_path.exists() or target_path.is_symlink():
                if (target_path.resolve() == planned_source.resolve()
                        or (not tags_changed
                            and same_content(current_path, target_path))):
                    skipped += 1
                    continue

            target_path = free_target(target_path, used)
            plan.append((current_path, target_path))
            report_plan("sort", source=planned_source, target=target_path)
            if not args.apply:
                message(f"  {planned_source.name}  ->  {target_path.relative_to(target)}")
    except Cancelled:
        message(i18n.t("task.cancelled"))
        return 130

    processed = len(plan)
    placed_files: dict[Path, Path] = {}
    try:
        placed, place_errors = _place_files(
            plan, target, args.move, args.apply, cancel,
            placed_files=placed_files if pipeline_state is not None else None)
    except Cancelled:
        message(i18n.t("task.cancelled"))
        return 130
    errors += place_errors
    tag_errors = 0
    if args.apply and not args.move and pipeline_state is not None:
        tag_diffs = pipeline_state.get("tag_diffs") or {}
        tag_plan = []
        for source_path, destination in placed_files.items():
            entry = tag_diffs.get(source_path)
            if entry is not None:
                before, diff = entry
                tag_plan.append((destination, before, diff))
        written = 0
        backup_folder = None
        if tag_plan:
            if getattr(args, "backup", False):
                try:
                    backup_folder = backup_files(
                        target, [path for path, _, _ in tag_plan], cancel)
                except Cancelled:
                    message(i18n.t("task.cancelled"))
                    return 130
                if backup_folder is None:
                    message(i18n.t("task.backup.aborted"))
                    # The copies are already in the library; the run must not
                    # look like a refusal that changed nothing.
                    _report_partial_copies(target, list(placed_files.values()))
                    report_stats("sort", files=total, changed=placed,
                                 skipped=skipped, unreadable=len(unreadable),
                                 errors=errors + 1, applied=True)
                    return 2
            try:
                written, tag_errors = apply_tag_plan(tag_plan, cancel)
            except Cancelled:
                message(i18n.t("task.cancelled"))
                return 130
        context = current_run_context()
        assert context is not None
        tag_stats = context.last_stats("tags")
        tag_stats.update(changed=written, errors=tag_errors, applied=True,
                         backup=str(backup_folder) if backup_folder else "")
        report_stats("tags", **tag_stats)
    if args.apply:
        processed = placed

    total_errors = errors + tag_errors
    _finish("task.sort.done",
            {"done": processed, "total": total, "skipped": skipped},
            changed=processed, errors=total_errors, applied=args.apply)
    report_stats("sort", files=total, changed=processed, skipped=skipped,
                 unreadable=len(unreadable), errors=total_errors,
                 applied=bool(args.apply))
    return 1 if total_errors else 0
