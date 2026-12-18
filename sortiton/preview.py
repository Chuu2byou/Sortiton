"""Toolkit-free signatures, aggregation and rendering of preview plans."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .output import FilePlanEvent, PlanEvent, TagPlanEvent

PLAN_FIELDS = ("artist", "album_artist", "title", "album", "genre",
               "track", "disc", "year")

#: Pages whose preview depends on the active rules.
RULES_PAGES = frozenset({"tags", "rename", "all", "tools"})


def _display_path(path: object, root: str = "") -> str:
    """Path relative to ``root`` when possible, otherwise just the name."""
    text = str(path or "")
    if not text:
        return ""
    if root:
        try:
            return str(Path(text).relative_to(root))
        except (ValueError, OSError):
            pass
    return Path(text).name


#: Public alias of :func:`_display_path` for the full preview rows.
display_path = _display_path


def _text(value: object) -> str:
    """Comparison form of one form value."""
    return str(value if value is not None else "").strip()


def signature(page: str, values: Mapping[str, object], rules_id: tuple = ()) -> tuple:
    """Build a preview signature from *named* form values.

    ``values`` maps field names to their current values: ``source``,
    ``target``, ``pattern``, ``mode`` and ``track_format`` for the core pages,
    ``form`` for the tools page and ``journal`` for restore.  Names instead of
    positions: a page that gains or loses an option cannot shift the meaning of
    the other entries.  That shift is exactly what broke the rename preview,
    where the GUI supplied three values and this function read a fourth.
    """
    if page == "tools":
        form = tuple(values.get("form") or ())
        return ("tools", *form, rules_id)
    if page == "restore":
        return ("restore", _text(values.get("journal")))
    parts = tuple((name, _text(value)) for name, value in sorted(values.items()))
    if page in RULES_PAGES:
        return (page, *parts, rules_id)
    return (page, *parts)


def begin_plan(page: str, source: str = "", target_root: str = "") -> dict:
    return {"kind": page, "files": 0, "changes_total": 0, "fields": {},
            "examples": [], "source": source, "target": target_root, "signature": None}


def absorb_plan(plan: dict | None, event: PlanEvent) -> None:
    if plan is None:
        return
    if event.kind == "tags":
        plan["kind"] = "tags"
        changes = (event.changes if isinstance(event, TagPlanEvent)
                   else event.data.get("changes")) or {}
        plan["files"] += 1
        plan["changes_total"] += len(changes)
        for field, pair in changes.items():
            entry = plan["fields"].setdefault(field, {"count": 0, "examples": []})
            entry["count"] += 1
            example = (pair[0], pair[1])
            if example not in entry["examples"]:
                entry["examples"].append(example)
        return
    if isinstance(event, FilePlanEvent):
        source, target = event.source, event.target
    else:
        source, target = event.data.get("source"), event.data.get("target")
    if source is None or target is None:
        return
    plan["files"] += 1
    # Tools without an output folder (dedupe) still write inside the source
    # tree; showing their target relative to that root beats a bare file name.
    target_root = plan.get("target") or plan.get("source") or ""
    new = _display_path(target, target_root)
    if len(plan["examples"]) < 3:
        plan["examples"].append((Path(source).name, new))


def ready(plan: dict | None, current_signature: tuple) -> bool:
    return bool(plan and plan.get("signature") == current_signature)


def finish(plans: dict, page: str, job_signature: tuple | None,
           applied: bool, rc: int) -> None:
    plan = plans.get(page)
    if plan is not None:
        plan["signature"] = job_signature if rc == 0 and not applied else None
    if applied:
        for other_page, other in plans.items():
            if other_page != page:
                other["signature"] = None


@dataclass(frozen=True)
class PreviewView:
    """What the window shows above the plan table.

    The rows themselves live in :class:`sortiton.plan_rows.PlanRows`; this
    object only carries the state, the summary line and whether there is
    anything to show.
    """

    state: str
    enabled: bool
    summary: str = ""
    has_rows: bool = False


def view(plan: dict | None, is_ready: bool, running: bool, active: bool,
         translate: Callable, format_number: Callable) -> PreviewView:
    enabled = is_ready and not running
    if plan is None:
        return PreviewView("none", enabled)
    if plan.get("signature") is None and running and active:
        return PreviewView("running", enabled)
    files = format_number(plan.get("files", 0))
    if plan.get("kind") == "tags":
        summary = translate("gui.preview.summary_tags",
                            changes=format_number(plan.get("changes_total", 0)), files=files)
        has_rows = any((plan.get("fields") or {}).get(field, {}).get("examples")
                       for field in PLAN_FIELDS)
    else:
        summary = translate("gui.preview.summary_files", files=files)
        has_rows = bool(plan.get("examples"))
    if plan.get("target"):
        has_rows = True
    return PreviewView("ready" if is_ready else "stale", enabled, summary, has_rows)
