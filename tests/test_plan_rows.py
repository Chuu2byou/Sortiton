"""Row model for the full preview: one row per planned change."""

from __future__ import annotations

import pytest

from sortiton import plan_rows
from sortiton.output import FilePlanEvent, PlanEvent, TagPlanEvent
from sortiton.plan_rows import PlanRows


def _tag_event(path: str, changes: dict) -> TagPlanEvent:
    return TagPlanEvent("tags", {"path": path, "changes": changes}, path, changes)


def test_tag_event_creates_one_row_per_field():
    rows = PlanRows(source_root="/music")
    rows.absorb(_tag_event("/music/album/a.mp3",
                           {"artist": ("Old Artist", "New Artist"),
                            "title": ("Old Title", "New Title")}))
    assert [(row.field, row.old, row.new) for row in rows.rows] == [
        ("artist", "Old Artist", "New Artist"),
        ("title", "Old Title", "New Title")]
    assert all(row.step == "tags" and row.keep == "" for row in rows.rows)
    assert rows.rows[0].path == "album/a.mp3"
    assert rows.count() == 2 and rows.dropped == 0


def test_file_events_one_row_each():
    rows = PlanRows(source_root="/src", target_root="/lib")
    rows.absorb(FilePlanEvent("rename", {}, "/src/old name.mp3", "/lib/X/New.mp3"))
    rows.absorb(FilePlanEvent("sort", {}, "/src/deep/sub.mp3", "/lib/A/B/sub.mp3"))
    assert [(row.step, row.field, row.path, row.old, row.new, row.keep)
            for row in rows.rows] == [
        ("rename", "file", "old name.mp3", "old name.mp3", "X/New.mp3", ""),
        ("sort", "file", "deep/sub.mp3", "deep/sub.mp3", "A/B/sub.mp3", "")]
    assert rows.steps() == ("rename", "sort")
    assert rows.count("rename") == 1 and rows.count("sort") == 1


def test_dedupe_row_carries_the_kept_file():
    # The GUI starts dedupe without a target folder; the target and the kept
    # file still belong to the source tree and must stay readable there.
    rows = PlanRows(source_root="/src")
    rows.absorb(FilePlanEvent("dedupe", {}, "/src/dup.mp3", "/src/.duplicates/dup.mp3",
                              keep="/src/keeper.mp3"))
    rows.absorb(FilePlanEvent("dedupe", {}, "/src/none.mp3", "/src/.duplicates/none.mp3"))
    kept, missing = rows.rows
    assert (kept.step, kept.field, kept.old, kept.new) == (
        "dedupe", "file", "dup.mp3", ".duplicates/dup.mp3")
    assert kept.keep == "keeper.mp3"
    assert missing.keep == ""


def test_target_falls_back_to_the_source_root():
    """In-place tools keep the target path instead of a bare file name."""
    rows = PlanRows(source_root="/src")
    rows.absorb(FilePlanEvent("rename", {}, "/src/old.mp3", "/src/Artist/New.mp3"))
    assert rows.rows[0].new == "Artist/New.mp3"


def test_plain_events_with_data_dict():
    rows = PlanRows(source_root="/music", target_root="/lib")
    changes = {"genre": ("a", "b")}
    rows.absorb(PlanEvent("tags", {"path": "/music/x.mp3", "changes": changes}))
    rows.absorb(PlanEvent("sort", {"source": "/music/x.mp3", "target": "/lib/Y/x.mp3"}))
    assert rows.steps() == ("tags", "sort")
    assert rows.rows[0].field == "genre" and rows.rows[0].path == "x.mp3"
    assert (rows.rows[1].old, rows.rows[1].new) == ("x.mp3", "Y/x.mp3")


def test_events_without_source_and_target_are_ignored():
    rows = PlanRows()
    rows.absorb(PlanEvent("scan", {"files": 3}))
    rows.absorb(PlanEvent("sort", {"source": "/a.mp3"}))
    rows.absorb(PlanEvent("sort", {"target": "/b.mp3"}))
    assert rows.rows == [] and rows.steps() == () and rows.count() == 0


def test_unknown_fields_are_kept_and_paths_fall_back_to_the_name():
    rows = PlanRows(source_root="/music")
    rows.absorb(_tag_event("/elsewhere/a.mp3", {"custom_field": ("1", "2")}))
    row = rows.rows[0]
    assert row.field == "custom_field"
    assert row.path == "a.mp3"  # outside the source root: just the name
    assert rows.count("tags") == 1 and rows.count("other") == 0


def test_steps_follow_first_occurrence():
    rows = PlanRows(source_root="/src", target_root="/lib")
    rows.absorb(PlanEvent("dedupe", {"source": "/src/a.mp3", "target": "/src/.d/a.mp3"}))
    rows.absorb(_tag_event("/src/a.mp3", {"artist": ("a", "b")}))
    rows.absorb(PlanEvent("rename", {"source": "/src/a.mp3", "target": "/lib/a.mp3"}))
    rows.absorb(PlanEvent("dedupe", {"source": "/src/c.mp3", "target": "/src/.d/c.mp3"}))
    assert rows.steps() == ("dedupe", "tags", "rename")


def test_step_and_field_values_are_interned():
    rows = PlanRows(source_root="/src")
    for index in range(3):
        rows.absorb(_tag_event(f"/src/{index}.mp3", {"artist": ("a", "b")}))
    assert rows.rows[0].step is rows.rows[1].step
    assert rows.rows[0].field is rows.rows[1].field


def test_row_limit_drops_and_counts(monkeypatch):
    monkeypatch.setattr(plan_rows, "ROW_LIMIT", 3)
    rows = PlanRows(source_root="/music")
    changes = {f"field{index}": ("a", "b") for index in range(5)}
    rows.absorb(_tag_event("/music/a.mp3", changes))
    assert len(rows.rows) == 3
    assert rows.dropped == 2
    assert rows.count() == 5 and rows.count("tags") == 5


def test_row_limit_counts_dropped_per_step(monkeypatch):
    monkeypatch.setattr(plan_rows, "ROW_LIMIT", 2)
    rows = PlanRows(source_root="/src", target_root="/lib")
    for index in range(3):
        rows.absorb(PlanEvent("rename", {"source": f"/src/{index}.mp3",
                                         "target": f"/lib/{index}.mp3"}))
    for index in range(2):
        rows.absorb(PlanEvent("sort", {"source": f"/src/{index}.mp3",
                                       "target": f"/lib/{index}.mp3"}))
    assert len(rows.rows) == 2 and rows.dropped == 3
    assert rows.count() == 5
    assert rows.count("rename") == 3
    assert rows.count("sort") == 2
    assert rows.steps() == ("rename",)  # only stored rows order the steps


@pytest.mark.parametrize("limit", [100_000, 1_000])
def test_hundred_thousand_events_are_accepted(monkeypatch, limit):
    monkeypatch.setattr(plan_rows, "ROW_LIMIT", limit)
    rows = PlanRows(source_root="/src", target_root="/lib")
    for index in range(100_000):
        rows.absorb(PlanEvent("sort", {"source": f"/src/{index}.mp3",
                                       "target": f"/lib/A/{index}.mp3"}))
    assert len(rows.rows) == limit
    assert rows.dropped == 100_000 - limit
    assert rows.count() == 100_000
