"""The shared feature form description - no toolkit involved.

The Qt tools page and the settings window build their forms from
:mod:`sortiton.feature_form`.  These checks keep that contract stable; the
window itself is covered by ``test_gui_qt.py``.
"""

from __future__ import annotations

import pytest

from sortiton import feature_form
from sortiton.features import FEATURES, get
from sortiton.features.base import Option


def _run_options(feature) -> list[Option]:
    """Every option that belongs to a run, not to the settings."""
    return [option for _section, options in feature_form.form_sections(feature)
            for option in options]


def _fine_options(feature) -> list[Option]:
    return [option for _section, options in feature_form.fine_tuning_sections(feature)
            for option in options]


@pytest.mark.parametrize("feature", FEATURES, ids=lambda feature: feature.key)
def test_form_and_settings_split_the_options(feature) -> None:
    """Each option appears exactly once - in the form or in the fine-tuning."""
    run = _run_options(feature)
    fine = _fine_options(feature)
    assert not set(run) & set(fine)
    declared = {option for option in feature.options
                if option.name not in ("apply", "backup", "confirm")}
    assert set(run) | set(fine) == declared


def test_fixes_file_form_lists_music_folder_before_correction_file() -> None:
    """The fixes card keeps the music root above the CSV file."""
    files = dict(feature_form.form_sections(get("fixes"))).get("files", [])
    assert [option.name for option in files] == ["root", "file"]


def test_export_keeps_its_fine_tuning_options() -> None:
    """Report length, fingerprint and reader count stay in the settings."""
    names = {option.name for option in _fine_options(get("export"))}
    assert {"chunk_chars", "fp_threshold", "threads", "report_lang"} <= names
    assert "chunk_chars" not in {option.name for option in _run_options(get("export"))}


def test_section_titles_are_translated() -> None:
    """A known section uses its own title, everything else falls back."""
    assert feature_form.section_title("files") == feature_form.i18n.t(
        "gui.tools.section.files")
    assert feature_form.section_title("unknown") == feature_form.i18n.t(
        "gui.section.options")


@pytest.mark.parametrize(("kind", "raw", "expected"), [
    ("bool", "true", True),
    ("bool", "nein", False),
    ("int", " 12 ", "12"),
    ("int", "abc", None),
    ("float", "0.7", "0.7"),
    ("float", "x", None),
    ("choice", "content", "content"),
    ("choice", "nonsense", None),
])
def test_stored_values_survive_a_round_trip(kind, raw, expected) -> None:
    """Settings values are parsed into the type the option declares."""
    option = Option("probe", kind, default=None, choices=("content", "tags"))
    assert feature_form.stored_value(option, raw) == expected


def test_stored_text_writes_booleans_as_words() -> None:
    option = Option("probe", "bool")
    assert feature_form.stored_text(option, True) == "true"
    assert feature_form.stored_text(option, False) == "false"


def test_layout_puts_wide_fields_and_switches_on_their_own_row() -> None:
    """Folders and switches take a full row, short fields share two columns."""
    options = [Option("folder", "folder"), Option("a", "int"),
               Option("b", "int"), Option("flag", "bool"), Option("c", "int")]
    cells = feature_form.layout_options(options)
    assert [(option.name, column, span) for option, _row, column, span in cells] == [
        ("folder", 0, 2), ("a", 0, 1), ("b", 1, 1), ("flag", 0, 2), ("c", 0, 1),
    ]
    rows = [row for _option, row, _column, _span in cells]
    assert rows == sorted(rows)


def test_option_label_prefers_settings_then_tools_then_help() -> None:
    """The concise label of the settings wins over the help text."""
    export = get("export")
    jsonl = next(option for option in export.options if option.name == "jsonl")
    assert feature_form.option_label(export, jsonl, concise=True) == feature_form.i18n.t(
        "gui.settings.option.export.jsonl")
    assert feature_form.option_label(export, jsonl) == feature_form.i18n.t(
        "cli.export.jsonl")


@pytest.mark.parametrize("raw", ["nan", "NaN", "inf", "-inf", "Infinity", "2.0", "-0.1"])
def test_stored_float_rejects_nonfinite_and_out_of_range(raw) -> None:
    """Stored floats must be finite and inside the option's declared bounds."""
    option = Option("probe", "float", minimum=0.0, maximum=1.0)
    assert feature_form.stored_value(option, raw) is None


def test_stored_values_enforce_numeric_bounds() -> None:
    ratio = Option("probe", "float", minimum=0.0, maximum=1.0)
    count = Option("probe", "int", minimum=1, maximum=64)
    assert feature_form.stored_value(ratio, "0.5") == "0.5"
    assert feature_form.stored_value(count, "64") == "64"
    assert feature_form.stored_value(count, "0") is None
    assert feature_form.stored_value(count, "65") is None
