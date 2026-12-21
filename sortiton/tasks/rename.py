"""The ``rename`` operation: name files from their tags."""

from __future__ import annotations

from pathlib import Path

from .. import i18n, journal
from ..cancel import NO_CANCEL, Cancelled
from ..files import iter_audio
from ..output import (banner, message, progress, report_plan, report_stats,
                      require_run_context)
from ..rename_plan import RenameStep, plan_renames, plan_state, state_matches
from ..tags import probe_many
from .common import (CmdArgs, _check_task_paths, _copy_tree, _existing_copies,
                     _finish, _no_clobber_move, _report_partial_copies)


def _stale_step(steps: list[RenameStep]) -> RenameStep | None:
    """The first step whose source is gone or no longer the planned file."""
    for step in steps:
        if not step.source.is_file():
            return step
        if not state_matches(step.expected, step.source):
            return step
    return None


def _collect_entries(files: list[Path], bad: set[Path], reuse: bool,
                     pipeline_state, tags_list, copy_mapping: dict[Path, Path],
                     reverse_mapping: dict[Path, Path],
                     record_state: bool) -> list[dict]:
    """One planning entry per file: where it lies now and where it should go."""
    entries: list[dict] = []
    pairs = ((path, None) for path in files) if reuse else zip(files, tags_list)
    for path, tags in pairs:
        if path in bad:
            continue
        current_path = path
        if reuse:
            tags = pipeline_state["tags"].get(path)
            if tags is None:
                continue
            current_path = pipeline_state.get("current", {}).get(path, path)
        elif pipeline_state is not None:
            tags = pipeline_state["tags"].get(path, tags)
        source_path = reverse_mapping.get(path, path)
        copy_base = copy_mapping.get(source_path)
        # With a copy target the rename happens on the copy, so the plan has
        # to start from the copy destination - not from the untouched source.
        planned_path = copy_base if copy_base is not None else current_path
        entries.append({
            "key": path,
            "current": planned_path,
            "tags": tags,
            "target_root": planned_path.parent,
            "shown_source": planned_path,
            "expected": plan_state(planned_path) if record_state else {},
        })
    return entries


def _run_confirmed_plan(steps: list[RenameStep], cancel) -> int:
    """Execute a plan the GUI confirmed; never plan it again."""
    for step in steps:
        report_plan("rename", source=step.shown_source, target=step.shown_target)
    done, errors = _execute_steps(steps, None, cancel)
    if done is None:
        message(i18n.t("task.cancelled"))
        return 130
    _finish("task.rename.done", {"renamed": done, "skipped": 0},
            changed=done, errors=errors, applied=True)
    report_stats("rename", files=len(steps), changed=done, copied=0,
                 skipped=0, errors=errors, applied=True)
    return 1 if errors else 0


def _execute_steps(steps: list[RenameStep], pipeline_state,
                   cancel) -> tuple[int | None, int]:
    """Run the planned steps in order; returns ``(done, errors)``.

    ``done`` is ``None`` when the run was cancelled.  A stale plan is refused
    before the first change; a target that became occupied during the run is
    reported as a conflict instead of silently choosing another name.
    """
    if not steps:
        return 0, 0
    stale = _stale_step(steps)
    if stale is not None:
        message(i18n.t("task.rename.stale", name=stale.shown_source.name))
        return 0, 1

    done = 0
    errors = 0
    for step in steps:
        try:
            cancel.check()
        except Cancelled:
            return None, errors
        operation = ""
        try:
            if not step.source.is_file():
                raise FileNotFoundError(f"{step.source.name} is gone")
            if not state_matches(step.expected, step.source):
                raise RuntimeError(i18n.t("task.rename.changed", name=step.source.name))
            if step.target.exists() or step.target.is_symlink():
                raise FileExistsError(
                    i18n.t("task.rename.conflict", name=step.target.name))
            # The intent is stored before the move; without it the file stays.
            operation = journal.begin("rename", source=str(step.source),
                                      target=str(step.target))
            _no_clobber_move(step.source, step.target)
            journal.complete("rename", operation, source=str(step.source),
                             target=str(step.target),
                             state=journal.file_state(step.target))
            done += 1
            message(f"  OK: '{step.source.name}'  ->  '{step.target.name}'")
            if pipeline_state is not None:
                pipeline_state["paths"][step.key] = step.target
                pipeline_state["current"][step.key] = step.target
        except Cancelled:
            return None, errors
        except journal.JournalCompletionError as error:
            journal.fail("rename", operation, error, source=str(step.source),
                         target=str(step.target))
            errors += 1
            message(i18n.t("journal.error.stopped"))
            message(i18n.t("task.error.file", name=step.source.name, error=error))
            if pipeline_state is not None:
                pipeline_state["paths"][step.key] = step.target
                pipeline_state["current"][step.key] = step.target
        except journal.JournalWriteError as error:
            # The intent could not be stored: the file was not touched.
            errors += 1
            message(i18n.t("task.error.file", name=step.source.name, error=error))
            if pipeline_state is not None:
                pipeline_state["paths"][step.key] = step.source
                pipeline_state["current"][step.key] = step.source
        except Exception as error:
            journal.fail("rename", operation, error, source=str(step.source),
                         target=str(step.target))
            errors += 1
            message(i18n.t("task.error.file", name=step.source.name, error=error))
            if pipeline_state is not None:
                pipeline_state["paths"][step.key] = step.source
                pipeline_state["current"][step.key] = step.source

    if errors and done:
        message(i18n.t("task.rename.partial", done=done, total=len(steps)))
    return done, errors


def _confirmed_steps(plan) -> list[RenameStep]:
    """Turn a plan confirmed by the GUI back into executable steps."""
    steps: list[RenameStep] = []
    for item in plan:
        source = Path(str(item["source"]))
        target = Path(str(item["target"]))
        steps.append(RenameStep(source=source, target=target,
                                shown_source=source, shown_target=target,
                                expected=dict(item.get("expected") or {})))
    return steps


def cmd_rename(args: CmdArgs) -> int:
    """Rename the files below ``args.folder`` from their tags.

    Without a target the files are renamed in place. With a target the whole
    folder is copied there first and only the copies are renamed, so the
    source keeps its original names.

    Planning and execution share one ordered plan: the preview shows exactly
    the paths the run will use, including names that earlier steps free.
    ``args.plan`` carries a plan the GUI already confirmed; it is executed as
    it is instead of being planned again from the form values.
    """
    require_run_context()
    cancel = getattr(args, "cancel", NO_CANCEL)
    deferred = bool(getattr(args, "defer_writes", False))
    if not _check_task_paths("rename", args.folder, getattr(args, "target", None)):
        return 2
    root = Path(args.folder).expanduser()
    target = Path(args.target).expanduser() if getattr(args, "target", None) else None

    banner(i18n.t("task.title.rename"), not args.apply)
    message(i18n.t("task.label.folder", value=root))
    message(i18n.t("task.label.pattern", value=args.pattern))
    if target is not None:
        message(i18n.t("task.label.copy_target", value=target))
    message()

    confirmed = getattr(args, "plan", None)
    if confirmed is not None and args.apply and not deferred:
        return _run_confirmed_plan(_confirmed_steps(confirmed), cancel)

    pipeline_state = getattr(args, "pipeline_state", None)
    reuse = (pipeline_state is not None
             and pipeline_state.get("files") is not None and target is None)
    if reuse:
        files = list(pipeline_state["files"])
        total = len(files)
        unreadable: list[Path] = list(pipeline_state.get("unreadable", []))
        tags_list: list[dict] | None = None
    else:
        skipped_links: list[Path] = []
        files = list(iter_audio(root, skipped=skipped_links))
        total = len(files)
        for path in skipped_links:
            message(i18n.t("task.skip.symlink", name=path.name))
        unreadable = []
        tags_list = None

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

    if not reuse:
        try:
            tags_list = probe_many(files, report=lambda i, name: progress(i, total, name),
                                   cancel=cancel, unreadable=unreadable)
        except Cancelled:
            message(i18n.t("task.cancelled"))
            return 130

    skipped = len(unreadable)
    errors = 0
    for path in unreadable:
        message(i18n.t("task.error.unreadable", name=path.name))

    reverse_mapping = {copy: source for source, copy in copy_mapping.items()}
    try:
        entries = _collect_entries(files, set(unreadable), reuse, pipeline_state,
                                   tags_list, copy_mapping, reverse_mapping,
                                   record_state=bool(args.apply and not deferred))
        steps, unchanged = plan_renames(entries, args.pattern)
    except Cancelled:
        message(i18n.t("task.cancelled"))
        return 130

    skipped += len(unchanged)
    for entry in unchanged:
        if pipeline_state is not None:
            pipeline_state["paths"][entry["key"]] = entry["current"]

    for step in steps:
        report_plan("rename", source=step.shown_source, target=step.shown_target)

    if not args.apply or deferred:
        for step in steps:
            message(f"  '{step.shown_source.name}'  ->  '{step.shown_target.name}'")
        if pipeline_state is not None:
            for step in steps:
                pipeline_state["paths"][step.key] = step.target
        renamed = len(steps)
    else:
        done, errors = _execute_steps(steps, pipeline_state, cancel)
        if done is None:
            message(i18n.t("task.cancelled"))
            return 130
        renamed = done

    if copied:
        message(i18n.t("task.copied", count=copied))

    _finish("task.rename.done", {"renamed": renamed, "skipped": skipped},
            changed=renamed, errors=errors, applied=args.apply)
    report_stats("rename", files=total, changed=renamed, copied=copied,
                 skipped=skipped, unreadable=len(unreadable), errors=errors,
                 applied=bool(args.apply))
    return 1 if errors else 0
