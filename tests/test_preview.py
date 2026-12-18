"""Contract for the toolkit-free preview."""

import pytest

from sortiton import preview
from sortiton.output import FilePlanEvent, TagPlanEvent


@pytest.mark.parametrize(("page", "values", "expected"), [
    ("tags", {"source": " a ", "target": " b ", "mode": "copy", "track_format": "02"},
     ("tags", ("mode", "copy"), ("source", "a"), ("target", "b"),
      ("track_format", "02"), ("rules",))),
    ("rename", {"source": " a ", "target": " b ", "pattern": " %title% "},
     ("rename", ("pattern", "%title%"), ("source", "a"), ("target", "b"),
      ("rules",))),
    ("sort", {"source": " a ", "target": " b ", "mode": "copy"},
     ("sort", ("mode", "copy"), ("source", "a"), ("target", "b"))),
    ("all", {"source": " a ", "target": " b ", "pattern": " %title% ",
             "mode": "copy", "track_format": "02"},
     ("all", ("mode", "copy"), ("pattern", "%title%"), ("source", "a"),
      ("target", "b"), ("track_format", "02"), ("rules",))),
    ("tools", {"form": ("fixes", (("path", " x "),))},
     ("tools", "fixes", (("path", " x "),), ("rules",))),
    ("tools", {"form": ()}, ("tools", ("rules",))),
    ("restore", {"journal": " x "}, ("restore", "x")),
])
def test_signature(page, values, expected):
    assert preview.signature(page, values, ("rules",)) == expected


def test_signature_ignores_the_order_of_the_values():
    """Named values make the signature independent of the caller's order."""
    first = preview.signature("tags", {"source": "a", "target": "b"})
    second = preview.signature("tags", {"target": "b", "source": "a"})
    assert first == second


def test_signature_survives_a_page_without_an_option():
    """A page that loses an option must not shift the meaning of the others.

    The rename page has no mode field; the old positional protocol read a
    fourth value that the window never supplied and raised ``IndexError``.
    """
    assert preview.signature("rename", {"source": "a", "target": "b",
                                        "pattern": "%title%"})


def test_plan_aggregation_and_rows():
    plan = preview.begin_plan("all", "/source", "/target")
    first = {"title": ("alt", "neu")}
    second = {"title": ("alt", "neu"), "artist": ("a", "b")}
    preview.absorb_plan(plan, TagPlanEvent("tags", {"path": "a", "changes": first}, "a", first))
    preview.absorb_plan(plan, TagPlanEvent("tags", {"path": "b", "changes": second}, "b", second))
    for index in range(4):
        source, target = f"/source/{index}.mp3", f"/target/album/{index}.mp3"
        preview.absorb_plan(plan, FilePlanEvent("sort", {"source": source, "target": target},
                                               source, target))
    assert plan["files"] == 6
    assert plan["changes_total"] == 3
    assert len(plan["examples"]) == 3
    assert plan["examples"][0] == ("0.mp3", "album/0.mp3")
    assert plan["fields"]["title"]["examples"] == [("alt", "neu")]
    assert plan["fields"]["artist"]["examples"] == [("a", "b")]
    result = preview.view(plan, False, False, False,
                          lambda key, **_kwargs: key, str)
    assert result.state == "stale"
    assert result.has_rows is True


def test_in_place_target_is_shown_relative_to_the_source():
    """A plan without a target folder keeps the target's directory."""
    plan = preview.begin_plan("dedupe", "/music")
    preview.absorb_plan(plan, FilePlanEvent(
        "dedupe", {}, "/music/a.mp3", "/music/.duplicates/a.mp3"))
    assert plan["examples"] == [("a.mp3", ".duplicates/a.mp3")]


@pytest.mark.parametrize("rc", [0, 1, 130, 99])
@pytest.mark.parametrize("applied", [False, True])
def test_finish_preserves_preview_invalidation(rc, applied):
    plans = {"tags": preview.begin_plan("tags"), "sort": preview.begin_plan("sort")}
    plans["sort"]["signature"] = ("old",)
    preview.finish(plans, "tags", ("start",), applied, rc)
    assert plans["tags"]["signature"] == (("start",) if rc == 0 and not applied else None)
    assert plans["sort"]["signature"] == (None if applied else ("old",))
    assert preview.ready(plans["tags"], ("changed",)) is False
