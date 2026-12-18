"""The ``all`` operation: clean tags, rename, then sort."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Callable

from .. import i18n
from ..cancel import NO_CANCEL
from ..output import (banner, clear_stats, current_run_context, message,
                      report_stats, require_run_context, summary_box)
from .common import CmdArgs, _STEP_LINE, _check_task_paths
from .rename import cmd_rename
from .sort import cmd_sort
from .tags import cmd_tags


@dataclass(frozen=True)
class Step:
    """One stage of the all-in-one pipeline: an i18n title key and its action."""

    title_key: str
    run: Callable[[], int]


def _pipeline_steps(args: CmdArgs) -> list[Step]:
    """The stages ``cmd_all`` runs, in order."""
    cancel = getattr(args, "cancel", NO_CANCEL)
    copy_mode = not getattr(args, "move", False)
    # Preview always needs the planned state. In copy mode the copies only
    # exist after sort, so writes are deferred to the copies in the target.
    # Every mode shares one scan/probe result across the three stages.
    defer_writes = bool(args.apply and copy_mode)
    pipeline_state = {
        "tags": {}, "paths": {}, "tag_diffs": {}, "original_tags": {},
        "current": {}, "files": [], "unreadable": [],
    }

    def stage(**values) -> SimpleNamespace:
        """Arguments for a stage: shared values plus stage-specific ones."""
        return SimpleNamespace(cancel=cancel, pipeline_state=pipeline_state,
                               defer_writes=defer_writes, **values)

    steps: list[Step] = [
        Step("task.step.tags", lambda: cmd_tags(stage(
            folder=args.source, apply=args.apply,
            backup=getattr(args, "backup", False),
            track_format=getattr(args, "track_format", None),
            diff=getattr(args, "diff", False),
            diff_csv=getattr(args, "diff_csv", None)))),
        Step("task.step.rename", lambda: cmd_rename(stage(
            folder=args.source, pattern=args.pattern, apply=args.apply))),
        Step("task.step.sort", lambda: cmd_sort(stage(
            source=args.source, target=args.target, pattern=args.pattern,
            move=args.move, apply=args.apply,
            backup=getattr(args, "backup", False)))),
    ]
    return steps


def cmd_all(args: CmdArgs) -> int:
    """All-in-one: clean tags -> rename -> sort."""
    require_run_context()
    if not _check_task_paths("all", args.source, args.target):
        return 2
    banner(i18n.t("task.title.all"), not args.apply)
    message(i18n.t("task.label.source", value=args.source))
    message(i18n.t("task.label.target", value=args.target))
    message(i18n.t("task.label.pattern", value=args.pattern))
    mode = i18n.t("task.action.move") if args.move else i18n.t("task.action.copy")
    message(i18n.t("task.label.mode", value=mode))

    steps = _pipeline_steps(args)
    total = len(steps)
    step_rc = 0
    clear_stats("tags", "rename", "sort")
    for index, step in enumerate(steps, start=1):
        title = i18n.t("task.step.label", index=index, total=total,
                       title=i18n.t(step.title_key))
        message()
        message(_STEP_LINE)
        message(i18n.t("task.step", title=title))
        message(_STEP_LINE)
        rc = step.run()
        if rc not in (0, 1):
            message(i18n.t("task.aborted", title=title, rc=rc))
            return rc
        step_rc = max(step_rc, rc)

    mode = i18n.t("task.mode.applied") if args.apply else i18n.t("task.mode.preview")
    summary_box(i18n.t("task.all.done", mode=mode),
                hint="" if args.apply else i18n.t("task.hint.apply_run"))

    context = current_run_context()
    assert context is not None
    tags_stats = context.last_stats("tags")
    rename_stats = context.last_stats("rename")
    sort_stats = context.last_stats("sort")
    errors = (tags_stats.get("errors", 0) + rename_stats.get("errors", 0)
              + sort_stats.get("errors", 0))
    report_stats("all", files=sort_stats.get("files", 0), steps=len(steps),
                 tags_changed=tags_stats.get("changed", 0),
                 renamed=rename_stats.get("changed", 0),
                 sorted_files=sort_stats.get("changed", 0),
                 skipped=sort_stats.get("skipped", 0),
                 errors=errors,
                 applied=bool(args.apply))
    return 1 if errors or step_rc else 0
