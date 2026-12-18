"""The Qt "Tools" page: one form per registered feature.

The sections, labels and grid placement come from :mod:`sortiton.feature_form`.
The widgets are native Qt controls (check boxes, spin boxes, combo boxes, file
dialogs).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDoubleSpinBox, QFileDialog, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from .. import feature_form, i18n, settings
from ..features import FEATURES
from ..features.base import Feature, Option
from . import theme
from .fields import PathEdit
from .widgets import Combo, Pill, SegmentedControl

_INT_MAX = 1_000_000
_FLOAT_STEP = 0.05
#: Every path role that names a directory; the rest are file inputs.
_FOLDER_ROLES = frozenset({"source_folder", "target_folder",
                           "optional_target_folder", "output_folder"})


@dataclass
class OptionField:
    """One feature option plus the widgets that hold its value.

    ``container`` is what goes into the form grid, ``input`` is the widget that
    carries the value - they differ for path options, where a field and a
    picker button share one row.
    """

    option: Option
    input: QWidget
    container: QWidget
    label: QLabel | None = None
    concise: bool = False
    picker: QPushButton | None = None

    def read(self) -> object:
        """The current value in the type the feature expects."""
        option = self.option
        if option.kind == "bool":
            return bool(self.input.isChecked())
        if option.kind == "int":
            return int(self.input.value())
        if option.kind == "float":
            return float(self.input.value())
        if option.kind == "choice":
            return self.input.currentData()
        return self.input.text().strip()

    def write(self, value: object) -> None:
        """Set the value (used when restoring saved settings)."""
        option = self.option
        if option.kind == "bool":
            self.input.setChecked(bool(value))
        elif option.kind == "int":
            raw = value if value is not None else option.default
            self.input.setValue(int(float(raw if raw is not None else 0)))
        elif option.kind == "float":
            raw = value if value is not None else option.default
            self.input.setValue(float(raw if raw is not None else 0.0))
        elif option.kind == "choice":
            self.input.setCurrentIndex(max(0, self.input.findData(value)))
        else:
            self.input.setText("" if value is None else str(value))

    def retranslate(self, feature: Feature) -> None:
        """Refresh the label and the choice labels after a language switch."""
        if self.label is not None:
            self.label.setText(feature_form.option_label(feature, self.option,
                                                         concise=self.concise))
        if self.option.kind == "choice":
            for index, value in enumerate(self.option.choices):
                self.input.setItemText(
                    index, feature_form.choice_label(self.option, value))
        if self.picker is not None:
            key = ("gui.button.choose_folder"
                   if self.option.path_role in _FOLDER_ROLES
                   else "gui.button.choose_file")
            self.picker.setText(i18n.t(key))


def make_field(feature: Feature, option: Option,
               on_change: Callable[[], None], *,
               concise: bool = False,
               decorate: Callable[[QWidget, str], None] | None = None) -> OptionField:
    """The native Qt input for one option (tools page and settings share it).

    ``decorate`` adds an icon to the picker button of a path option.
    """
    if option.kind == "bool":
        box = QCheckBox(feature_form.option_label(feature, option, concise=concise))
        box.setChecked(bool(option.default))
        box.toggled.connect(lambda _state: on_change())
        return OptionField(option, box, box, concise=concise)
    if option.kind == "int":
        spin = QSpinBox()
        minimum = int(option.minimum) if option.minimum is not None else 0
        maximum = int(option.maximum) if option.maximum is not None else _INT_MAX
        default = int(option.default) if option.default is not None else 0
        spin.setRange(minimum, maximum)
        spin.setValue(default)
        spin.setFixedHeight(theme.control_height())
        # No arrow buttons: they take too much room next to the value.  The
        # number stays editable with the keyboard and the scroll wheel, like a
        # VS Code field.
        spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        spin.valueChanged.connect(lambda _value: on_change())
        return OptionField(option, spin, spin)
    if option.kind == "float":
        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        spin.setSingleStep(_FLOAT_STEP)
        minimum = float(option.minimum) if option.minimum is not None else 0.0
        maximum = float(option.maximum) if option.maximum is not None else 1.0
        default = float(option.default) if option.default is not None else 0.0
        spin.setRange(minimum, maximum)
        spin.setValue(default)
        spin.setFixedHeight(theme.control_height())
        spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        spin.valueChanged.connect(lambda _value: on_change())
        return OptionField(option, spin, spin)
    if option.kind == "choice":
        box = Combo()
        for value in option.choices:
            box.addItem(feature_form.choice_label(option, value), value)
        box.setCurrentIndex(max(0, box.findData(option.default)))
        box.setFixedHeight(theme.control_height())
        box.currentIndexChanged.connect(lambda _index: on_change())
        return OptionField(option, box, box)
    if option.path_role is not None:
        return _path_field(option, on_change, decorate)
    entry = QLineEdit("" if option.default is None else str(option.default))
    entry.setFixedHeight(theme.control_height())
    entry.textChanged.connect(lambda _text: on_change())
    return OptionField(option, entry, entry)


def _path_field(option: Option, on_change: Callable[[], None],
                decorate: Callable[[QWidget, str], None] | None = None) -> OptionField:
    """Path field plus the matching picker button."""
    holder = QWidget()
    holder.setObjectName("Card")
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(theme.px(8))
    is_folder = option.path_role in _FOLDER_ROLES
    entry = PathEdit("folder" if is_folder else "file")
    entry.setFixedHeight(theme.control_height())
    entry.textChanged.connect(lambda _text: on_change())
    row.addWidget(entry, 1)
    if is_folder:
        button = QPushButton(i18n.t("gui.button.choose_folder"))
        button.clicked.connect(lambda: _pick_folder(entry))
        if decorate is not None:
            decorate(button, "folder")
    else:
        button = QPushButton(i18n.t("gui.button.choose_file"))
        button.clicked.connect(lambda: _pick_file(entry))
        if decorate is not None:
            decorate(button, "file")
    button.setFixedHeight(theme.control_height())
    row.addWidget(button)
    return OptionField(option, entry, holder, picker=button)


def _pick_folder(entry: QLineEdit) -> None:
    folder = QFileDialog.getExistingDirectory(
        entry, i18n.t("gui.dialog.pick_folder"), entry.text() or str(Path.home()))
    if folder:
        entry.setText(folder)


def _pick_file(entry: QLineEdit) -> None:
    start = entry.text().strip()
    folder = str(Path(start).expanduser().parent) if start else str(Path.home())
    chosen, _filter = QFileDialog.getOpenFileName(
        entry, i18n.t("gui.button.choose_file"), folder, "CSV (*.csv);;*")
    if chosen:
        entry.setText(chosen)


class ToolsPage(QWidget):
    """Feature picker, description line and the form of the selected feature."""

    changed = Signal()
    featureChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._fields: dict[str, dict[str, OptionField]] = {}
        self._holders: dict[str, QWidget] = {}
        self._section_headings: list[tuple[QLabel, str]] = []
        self._more_headings: list[QLabel] = []
        self._settings_buttons: list[QPushButton] = []
        self._icon_requests: list[tuple[QWidget, str]] = []
        self._feature_key = FEATURES[0].key if FEATURES else ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._title = QLabel(i18n.t("gui.tab.tools"))
        self._title.setObjectName("Title")
        self._title.setFont(theme.app_fonts(QApplication.instance())["title"])
        layout.addWidget(self._title)
        layout.addSpacing(theme.px(20))

        self._picker = self._build_picker()
        layout.addWidget(self._picker)
        layout.addSpacing(theme.px(10))

        self._description = QLabel("")
        self._description.setObjectName("Muted")
        self._description.setWordWrap(True)
        self._badge = Pill("", "muted")
        description_row = QHBoxLayout()
        description_row.setSpacing(theme.px(10))
        description_row.addWidget(self._description, 1)
        description_row.addWidget(self._badge, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(description_row)
        layout.addSpacing(theme.px(20))

        for feature in FEATURES:
            holder = self._build_feature(feature)
            self._holders[feature.key] = holder
            layout.addWidget(holder)
        layout.addStretch(1)

        self._show(self._feature_key)

    # --- construction -----------------------------------------------------
    def _build_picker(self) -> QWidget:
        """Segments for a few features, a dropdown for many."""
        titles = [(feature.key, feature_form.feature_label(feature))
                  for feature in FEATURES]
        if len(titles) <= feature_form.SEGMENT_LIMIT:
            picker = SegmentedControl(variant="segment")
            for key, text in titles:
                picker.addItem(text, key)
            picker.currentIndexChanged.connect(
                lambda index: self._show(picker.currentData()))
            self._picker_kind = "segments"
            return picker
        picker = Combo()
        for key, text in titles:
            picker.addItem(text, key)
        picker.setFixedHeight(theme.control_height())
        picker.currentIndexChanged.connect(
            lambda index: self._show(picker.itemData(index)))
        self._picker_kind = "combo"
        return picker

    def _build_feature(self, feature: Feature) -> QWidget:
        """One holder per feature: its section cards plus the settings link."""
        holder = QWidget()
        holder.setObjectName("Card")
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._fields[feature.key] = {}

        for section, options in feature_form.form_sections(feature):
            heading = self._section_heading(feature_form.section_title(section))
            self._section_headings.append((heading, section))
            layout.addWidget(heading)
            layout.addSpacing(theme.px(10))
            layout.addLayout(self._build_grid(feature, options))
            layout.addSpacing(theme.px(20))

        if feature_form.fine_tuning_sections(feature):
            heading = self._section_heading(
                i18n.t("gui.tools.section.more_options"))
            self._more_headings.append(heading)
            layout.addWidget(heading)
            layout.addSpacing(theme.px(10))
            row = QHBoxLayout()
            row.setSpacing(theme.px(8))
            settings = QPushButton(i18n.t("gui.button.open_settings"))
            settings.setFixedHeight(theme.control_height())
            settings.clicked.connect(self._open_settings)
            self._settings_buttons.append(settings)
            row.addWidget(settings)
            row.addStretch(1)
            layout.addLayout(row)
            layout.addSpacing(theme.px(20))
        return holder

    def _section_heading(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Section")
        return label

    def _build_grid(self, feature: Feature, options: list[Option]) -> QGridLayout:
        """Label above the field, two columns for short options."""
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(theme.px(14))
        grid.setVerticalSpacing(theme.px(4))
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        for option, row, column, span in feature_form.layout_options(options):
            if option.kind == "bool":
                grid.addWidget(self._switch_row(feature, option), row, 0, 1, 2)
                continue
            label = QLabel(feature_form.option_label(feature, option))
            label.setObjectName("Muted")
            grid.addWidget(label, row, column, 1, span)
            field = self._field(feature, option)
            field.label = label
            grid.addWidget(field.container, row + 1, column, 1, span)
            self._fields[feature.key][option.name] = field
        return grid

    def _switch_row(self, feature: Feature, option: Option) -> QWidget:
        """A check box with its label - the native Qt idiom for a switch."""
        field = make_field(feature, option, self.changed.emit,
                           decorate=self._decorate)
        self._fields[feature.key][option.name] = field
        return field.container

    def _field(self, feature: Feature, option: Option) -> OptionField:
        """The native Qt input for one non-boolean option."""
        return make_field(feature, option, self.changed.emit,
                          decorate=self._decorate)

    def _decorate(self, button: QWidget, name: str) -> None:
        """Let the window put a themed icon on a picker button.

        The page is built before it belongs to a window, so the request is
        kept until :meth:`register_icons` hands it over.
        """
        self._icon_requests.append((button, name))
        decorate = getattr(self.window(), "_decorate", None)
        if decorate is not None:
            decorate(button, name)

    def register_icons(self, decorate: Callable[[QWidget, str], None]) -> None:
        """Hand the picker buttons to the window so icons follow the theme."""
        for button, name in self._icon_requests:
            decorate(button, name)
        self._icon_requests.clear()

    def _open_settings(self) -> None:
        opener = getattr(self.window(), "_open_settings", None)
        if opener is not None:
            opener()

    def _show(self, key: str, *, emit: bool = True) -> None:
        """Show the form of ``key`` and hide the others."""
        if not key:
            return
        self._feature_key = key
        for feature_key, holder in self._holders.items():
            holder.setVisible(feature_key == key)
        feature = self.feature()
        self._description.setText(feature_form.feature_hint(feature))
        if feature is not None:
            self._badge.set_text(
                i18n.t("gui.tools.badge.writes" if feature.writes
                       else "gui.tools.badge.readonly"),
                "warn" if feature.writes else "ok")
        if emit:
            self.featureChanged.emit(key)

    # --- public API -------------------------------------------------------
    def feature(self) -> Feature | None:
        """The feature whose form is visible."""
        return next((item for item in FEATURES if item.key == self._feature_key), None)

    def set_feature(self, key: str) -> None:
        """Select a feature from outside (keeps the picker in sync)."""
        if key == self._feature_key:
            return
        index = next((position for position, feature in enumerate(FEATURES)
                      if feature.key == key), -1)
        if index < 0:
            return
        self._picker.blockSignals(True)
        self._picker.setCurrentIndex(index)
        self._picker.blockSignals(False)
        self._show(key)

    def values(self) -> dict[str, object]:
        """Every option of the active feature as the type the feature expects."""
        feature = self.feature()
        if feature is None:
            return {}
        return {name: field.read() for name, field in self._fields[feature.key].items()}

    def signature_values(self) -> tuple:
        """The form state as a hashable tuple for the preview signature."""
        feature = self.feature()
        if feature is None:
            return ()
        return (feature.key, tuple(sorted(self.values().items())))

    def folder_values(self) -> dict[str, str]:
        """The folder options of every feature, keyed for settings.ini."""
        values: dict[str, str] = {}
        for feature in FEATURES:
            for option in feature.options:
                if option.kind != "folder":
                    continue
                field = self._fields[feature.key].get(option.name)
                if field is not None:
                    values[f"tool_{feature.key}_{option.name}"] = str(field.read())
        return values

    def load_folders(self, stored: dict[str, str]) -> None:
        """Restore the saved tool folders, keeping only usable paths."""
        for feature in FEATURES:
            for option in feature.options:
                if option.path_role != "source_folder":
                    continue
                field = self._fields[feature.key].get(option.name)
                if field is None:
                    continue
                value = stored.get(f"tool_{feature.key}_{option.name}", "").strip()
                if not value:
                    continue
                try:
                    usable = Path(value).expanduser().is_dir()
                except (OSError, RuntimeError, ValueError):
                    usable = False
                if usable:
                    field.write(value)
            for option in feature.options:
                if option.path_role != "output_folder":
                    continue
                field = self._fields[feature.key].get(option.name)
                if field is not None:
                    field.write(stored.get(f"tool_{feature.key}_{option.name}", ""))

    def seed_folders(self, music_folder: str) -> None:
        """Prefill empty source folders with the music folder - the usual case."""
        for feature in FEATURES:
            for option in feature.options:
                if option.path_role != "source_folder" or not option.positional:
                    continue
                field = self._fields[feature.key].get(option.name)
                if field is not None and not str(field.read()).strip():
                    field.write(music_folder)

    def retranslate(self) -> None:
        """Refresh picker, description, labels and choices after a language switch."""
        self._title.setText(i18n.t("gui.tab.tools"))
        for index, feature in enumerate(FEATURES):
            self._picker.setItemText(index, feature_form.feature_label(feature))
        for label, section in self._section_headings:
            label.setText(feature_form.section_title(section))
        for label in self._more_headings:
            label.setText(i18n.t("gui.tools.section.more_options"))
        for button in self._settings_buttons:
            button.setText(i18n.t("gui.button.open_settings"))
        for feature in FEATURES:
            for field in self._fields[feature.key].values():
                field.retranslate(feature)
        self._show(self._feature_key, emit=False)


class FineTuningForm(QWidget):
    """Report length, duplicate check and reader count - the settings options.

    They use the same native controls as the tools page and are persisted to
    the ``[tools]`` section of ``settings.ini``.
    """

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._fields: dict[tuple[str, str], OptionField] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        cards = feature_form.fine_tuning_cards()
        if not cards:
            return
        owners = {feature.key for feature, _section, _options in cards}
        for feature, section, options in cards:
            title = feature_form.section_title(section)
            if len(owners) > 1:
                title = feature_form.feature_label(feature) + " · " + title
            heading = QLabel(title)
            heading.setObjectName("Section")
            layout.addWidget(heading)
            layout.addSpacing(theme.px(8))
            layout.addLayout(self._build_grid(feature, options))
            layout.addSpacing(theme.px(18))
        self.load()

    def _build_grid(self, feature: Feature, options: list[Option]) -> QGridLayout:
        """Short options pair up, switches take a full row."""
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(theme.px(14))
        grid.setVerticalSpacing(theme.px(4))
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        for option, row, column, span in feature_form.layout_options(options):
            field = make_field(feature, option, self.changed.emit, concise=True)
            self._fields[(feature.key, option.name)] = field
            if option.kind == "bool":
                grid.addWidget(field.container, row, 0, 1, 2)
                continue
            label = QLabel(feature_form.option_label(feature, option, concise=True))
            label.setObjectName("Muted")
            grid.addWidget(label, row, column, 1, span)
            field.label = label
            grid.addWidget(field.container, row + 1, column, 1, span)
        return grid

    def load(self) -> None:
        """Seed every field from the ``[tools]`` section of settings.ini."""
        stored = settings.read_tool_values()
        for (feature_key, name), field in self._fields.items():
            raw = stored.get(f"{feature_key}.{name}")
            if raw is None:
                continue
            parsed = feature_form.stored_value(field.option, raw)
            if parsed is not None:
                field.write(parsed)

    def values(self) -> dict[str, str]:
        """The current values as the text ``settings.save_tool_values`` expects."""
        return {f"{feature_key}.{name}":
                feature_form.stored_text(field.option, field.read())
                for (feature_key, name), field in self._fields.items()}

    def retranslate(self) -> None:
        """Refresh labels and choice texts after a language switch."""
        for feature in FEATURES:
            for (feature_key, _name), field in self._fields.items():
                if feature_key == feature.key:
                    field.retranslate(feature)


__all__ = ["FineTuningForm", "OptionField", "ToolsPage", "make_field"]
