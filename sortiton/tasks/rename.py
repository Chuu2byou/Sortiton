"""The ``rename`` operation: name files from their tags."""

from __future__ import annotations

from pathlib import Path

from .. import i18n, journal
from ..cancel import NO_CANCEL, Cancelled
from ..files import build_name, free_target, iter_audio
from ..output import (banner, message, progress, report_plan, report_stats,
                      require_run_context)
from ..tags import probe_many
from .common import (CmdArgs, _check_task_paths, _copy_tree, _finish,
                     _no_clobber_move)


def cmd_rename(args: CmdArgs) -> int:
    """Rename the files below ``args.folder`` from their tags.

    Without a target the files are renamed in place. With a target the whole
    folder is copied there first and only the copies are renamed, so the
    source keeps its original names.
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

    used: set[str] = set()
    renamed = 0
    skipped = len(unreadable)
    errors = 0
    for path in unreadable:
        message(i18n.t("task.error.unreadable", name=path.name))
    done = 0
    bad = set(unreadable)
    reverse_mapping = {copy: source for source, copy in copy_mapping.items()}

    try:
        pairs = ((path, None) for path in files) if reuse else zip(files, tags_list)
        for index, (path, tags) in enumerate(pairs, start=1):
            cancel.check()
            progress(index, total, path.name)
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
            base = build_name(tags, path.stem, args.pattern)
            source_path = reverse_mapping.get(path, path)
            copy_base = copy_mapping.get(source_path)
            name_parent = (copy_base.parent if copy_base is not None
                           else current_path.parent)
            candidate = name_parent / f"{base}{path.suffix}"

            final = candidate
            if str(candidate) != str(current_path):
                ignore = copy_base if copy_base is not None else current_path
                final = free_target(candidate, used, ignore=ignore)
            comparison_path = copy_base if copy_base is not None else current_path
            needs_rename = str(final) != str(comparison_path)
            if needs_rename:
                renamed += 1
            else:
                skipped += 1

            if needs_rename:
                report_plan("rename", source=current_path, target=final)

            if not needs_rename:
                if pipeline_state is not None:
                    pipeline_state["paths"][path] = current_path
                continue
            if args.apply and not deferred:
                try:
                    _no_clobber_move(current_path, final)
                    journal.record_move("rename", current_path, final)
                    done += 1
                    message(f"  OK: '{current_path.name}'  ->  '{final.name}'")
                    if pipeline_state is not None:
                        pipeline_state["paths"][path] = final
                        pipeline_state["current"][path] = final
                except Exception as error:
                    journal.record_failure("rename", error, source=str(current_path),
                                           target=str(final))
                    errors += 1
                    message(i18n.t("task.error.file", name=current_path.name,
                                   error=error))
                    if pipeline_state is not None:
                        pipeline_state["paths"][path] = current_path
                        pipeline_state["current"][path] = current_path
            else:
                if pipeline_state is not None:
                    pipeline_state["paths"][path] = final
                message(f"  '{current_path.name}'  ->  '{final.name}'")
    except Cancelled:
        message(i18n.t("task.cancelled"))
        return 130

    if args.apply and not deferred:
        renamed = done

    if copied:
        message(i18n.t("task.copied", count=copied))

    _finish("task.rename.done", {"renamed": renamed, "skipped": skipped},
            changed=renamed, errors=errors, applied=args.apply)
    report_stats("rename", files=total, changed=renamed, copied=copied,
                 skipped=skipped, errors=errors, applied=bool(args.apply))
    return 1 if errors else 0
