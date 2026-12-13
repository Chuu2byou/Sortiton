"""How a feature's options become a form.

The Qt tools page (:mod:`sortiton.gui_qt.tools`) and the settings window read
their sections, labels and grid placement from here.
"""

from __future__ import annotations

from . import i18n
from .features.base import Feature, Option

#: Up to this many features the picker uses segments instead of a dropdown.
SEGMENT_LIMIT = 3

#: Options that belong to the run itself, not to the form.
_ACTION_FLAGS = {"apply", "backup", "confirm"}

_SECTION_TITLES = {
    "files": "gui.tools.section.files",
    "report": "gui.tools.section.report",
    "advanced": "gui.tools.section.advanced",
}

_DEFAULT_SECTION = "options"
_DEFAULT_SECTION_TITLE = "gui.section.options"

#: Export already offers the global settings button, so its card has no actions.
NO_SETTINGS_BUTTON = {"export"}

FINE_TUNING_SECTIONS = ("report", "advanced")

_SECTION_OF = {
    "chunk_chars": "report", "examples": "report", "jsonl": "report",
    "check_case": "report", "report_lang": "report",
    "fingerprint": "advanced", "fp_seconds": "advanced", "fp_threshold": "advanced",
    "threads": "advanced",
}

_SECTION_ORDER = ("files", "report", "advanced", _DEFAULT_SECTION)


def section_title(section: str) -> str:
    """Translated card title of a section (generic "Options" as fallback)."""
    return i18n.t(_SECTION_TITLES.get(section, _DEFAULT_SECTION_TITLE))


def feature_label(feature: Feature) -> str:
    """Short name for the picker; fall back to the text before the dash."""
    key = f"gui.tool.{feature.key}"
    text = i18n.t(key)
    if text != key:
        return text
    title = i18n.t(feature.title_key)
    for separator in (" – ", " - ", " — "):
        if separator in title:
            return title.split(separator, 1)[0].strip()
    return title


def feature_run_label(feature: Feature | None) -> str:
    """Label of the single run button ("Start export" instead of "Run")."""
    if feature is None:
        return i18n.t("gui.button.run_tool")
    key = f"gui.tool.{feature.key}.run"
    text = i18n.t(key)
    return text if text != key else i18n.t("gui.button.run_tool")


def feature_hint(feature: Feature | None) -> str:
    """The one-sentence explanation shown under the picker."""
    if feature is None:
        return ""
    key = f"gui.hint.{feature.key}"
    text = i18n.t(key)
    return "" if text == key else text


def _sections(feature: Feature, wanted: tuple[str, ...]) -> list[tuple[str, list[Option]]]:
    """Group the visible options of ``feature`` into the cards named in ``wanted``."""
    table: dict[str, list[Option]] = {}
    for option in feature.options:
        if option.kind == "bool" and option.name in _ACTION_FLAGS:
            continue
        section = "files" if option.path_role else _SECTION_OF.get(option.name, _DEFAULT_SECTION)
        if section not in wanted:
            continue
        table.setdefault(section, []).append(option)
    return [(section, table[section]) for section in _SECTION_ORDER if table.get(section)]


def form_sections(feature: Feature) -> list[tuple[str, list[Option]]]:
    """The cards of the tools tab (everything that belongs to one run)."""
    return _sections(feature, tuple(name for name in _SECTION_ORDER
                                    if name not in FINE_TUNING_SECTIONS))


def fine_tuning_sections(feature: Feature) -> list[tuple[str, list[Option]]]:
    """The cards of the settings window (report length, duplicates, speed)."""
    return _sections(feature, FINE_TUNING_SECTIONS)


def fine_tuning_cards() -> list[tuple[Feature, str, list[Option]]]:
    """Fine-tuning cards of every feature: (feature, section, options)."""
    return [(feature, section, options)
            for feature in _features()
            for section, options in fine_tuning_sections(feature)]


def fine_tuning_items() -> list[tuple[Feature, Option]]:
    """Every option that lives in the settings instead of the tools form."""
    return [(feature, option)
            for feature, _section, options in fine_tuning_cards()
            for option in options]


def _features() -> tuple[Feature, ...]:
    """The registry, imported lazily so this module stays import-light."""
    from .features import FEATURES
    return FEATURES


def stored_key(feature: Feature, option: Option) -> str:
    """Key of one fine-tuning value in the [tools] section of settings.ini."""
    return f"{feature.key}.{option.name}"


def stored_text(option: Option, value: object) -> str:
    """A typed option value as the text that goes into settings.ini."""
    if option.kind == "bool":
        return "true" if value else "false"
    return str(value)


def stored_value(option: Option, raw: str) -> str | bool | None:
    """Parse one stored value; ``None`` when it does not fit the option."""
    text = raw.strip()
    if option.kind == "bool":
        return text.lower() in ("1", "true", "yes", "on")
    if option.kind == "int":
        try:
            return str(int(text))
        except ValueError:
            return None
    if option.kind == "float":
        try:
            return str(float(text))
        except ValueError:
            return None
    if option.kind == "choice":
        return text if text in option.choices else None
    return text


def choice_label(option: Option, value: str) -> str:
    """Human label of a choice value (translated when a key exists)."""
    key = f"gui.choice.{option.name}.{value or 'ui'}"
    text = i18n.t(key)
    return text if text != key else value


def layout_options(options: list[Option], *,
                   wide_choices: bool = False) -> list[tuple[Option, int, int, int]]:
    """Place the options on a two-column grid: (option, row, column, span).

    A boolean takes one row, every other option two (label above the field).
    """
    cells: list[tuple[Option, int, int, int]] = []
    row = 0
    column = 0
    for option in options:
        if option.kind == "bool":
            if column:
                row += 2
                column = 0
            cells.append((option, row, 0, 2))
            row += 1
            continue
        full_width = option.kind in ("folder", "text") or (
            wide_choices and option.kind == "choice")
        if full_width:
            if column:
                row += 2
                column = 0
            cells.append((option, row, 0, 2))
            row += 2
            continue
        cells.append((option, row, column, 1))
        if column == 0:
            column = 1
        else:
            column = 0
            row += 2
    return cells


def option_label(feature: Feature, option: Option, *, concise: bool = False) -> str:
    """Label of one field: the short settings label, the tools label, the help text."""
    if concise:
        key = f"gui.settings.option.{feature.key}.{option.name}"
        label = i18n.t(key)
        if label != key:
            return label
    key = f"gui.tools.label.{feature.key}.{option.name}"
    label = i18n.t(key)
    if label != key:
        return label
    return i18n.t(option.help_key) if option.help_key else option.name


__all__ = [
    "FINE_TUNING_SECTIONS", "NO_SETTINGS_BUTTON", "SEGMENT_LIMIT", "choice_label",
    "feature_hint", "feature_label", "feature_run_label", "fine_tuning_cards",
    "fine_tuning_items", "fine_tuning_sections", "form_sections", "layout_options",
    "option_label", "section_title", "stored_key", "stored_text", "stored_value",
]
