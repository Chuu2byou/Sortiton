"""Toolkit-free row model: every planned change of one preview as one row."""

from __future__ import annotations

import sys
from dataclasses import dataclass

from .output import FilePlanEvent
from .preview import display_path

#: Rows are kept up to this limit; above it the events are only counted.
ROW_LIMIT = 100_000


@dataclass(frozen=True, slots=True)
class PlanRow:
    """One planned change: a tag edit or one file move/copy/duplicate."""

    step: str      # kind of the plan event: "tags" | "rename" | "sort" | "dedupe"
    path: str      # file as shown (relative to the source folder, else just the name)
    field: str     # tag field ("artist", ...); "file" for rename/sort/dedupe
    old: str       # previous value or path
    new: str       # new value or path
    keep: str      # only "dedupe": file that is kept; otherwise ""


class PlanRows:
    """Every planned change of one preview as one row."""

    def __init__(self, source_root: str = "", target_root: str = "") -> None:
        self.rows: list[PlanRow] = []
        self.dropped = 0
        self._source_root = source_root
        self._target_root = target_root
        self._steps: list[str] = []
        self._dropped_steps: dict[str, int] = {}

    def absorb(self, event) -> None:
        """Take one plan event from :mod:`sortiton.output`."""
        data = getattr(event, "data", {}) or {}
        if event.kind == "tags" and ("changes" in data or hasattr(event, "changes")):
            changes = (event.changes if hasattr(event, "changes")
                       else data.get("changes")) or {}
            path = event.path if hasattr(event, "path") else data.get("path")
            shown = display_path(path, self._source_root)
            for field, pair in changes.items():
                self._add("tags", shown, field, str(pair[0]), str(pair[1]), "")
            return
        if isinstance(event, FilePlanEvent):
            source, target, keep = event.source, event.target, event.keep
        else:
            source, target, keep = (data.get("source"), data.get("target"),
                                    data.get("keep"))
        if source is None or target is None:
            return
        shown = display_path(source, self._source_root)
        # Dedupe and other in-place tools have no output folder: their target
        # still belongs to the source tree, so show it relative to that root
        # instead of reducing it to a bare file name.
        target_root = self._target_root or self._source_root
        self._add(event.kind, shown, "file", shown,
                  display_path(target, target_root),
                  "" if keep is None else display_path(keep, self._source_root))

    def count(self, step: str | None = None) -> int:
        """Number of changes, including the rows dropped above ``ROW_LIMIT``."""
        if step is None:
            return len(self.rows) + self.dropped
        stored = sum(1 for row in self.rows if row.step == step)
        return stored + self._dropped_steps.get(step, 0)

    def steps(self) -> tuple[str, ...]:
        """The steps in the order of their first occurrence."""
        return tuple(self._steps)

    def _add(self, step: str, path: str, field: str, old: str, new: str,
             keep: str) -> None:
        step, field = sys.intern(step), sys.intern(field)
        if len(self.rows) >= ROW_LIMIT:
            self.dropped += 1
            self._dropped_steps[step] = self._dropped_steps.get(step, 0) + 1
            return
        if step not in self._steps:
            self._steps.append(step)
        self.rows.append(PlanRow(step, path, field, old, new, keep))
