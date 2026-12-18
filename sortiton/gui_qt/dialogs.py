"""Settings and restore dialogs for the Qt main window."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from .. import external, i18n, journal, settings
from . import theme
from .tools import FineTuningForm
from .widgets import Combo, Pill


class _ToolVersionBridge(QObject):
    """Carries version strings from the lookup thread to the GUI thread."""

    ready = Signal(str, str)


class SettingsDialog(QDialog):
    """Language, appearance, backup, track numbers and the tool fine-tuning."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(i18n.t("gui.settings.title"))
        self._resize_for_screen()
        self.setSizeGripEnabled(True)

        self.language = Combo()
        self.language.addItem(i18n.t("gui.language.en"), "en")
        self.language.addItem(i18n.t("gui.language.de"), "de")
        self.language.setCurrentIndex(max(0, self.language.findData(i18n.get_language())))

        self.theme = Combo()
        for mode in settings.THEME_MODES:
            self.theme.addItem(i18n.t("gui.theme." + mode), mode)
        self.theme.setCurrentIndex(max(0, self.theme.findData(settings.resolve_theme())))

        self.backup = QCheckBox(i18n.t("gui.confirm.backup"))
        self.backup.setChecked(settings.resolve_backup())

        self.track_format = Combo()
        for value in settings.TRACK_FORMATS:
            self.track_format.addItem(i18n.t("gui.number." + value), value)
        self.track_format.setCurrentIndex(
            max(0, self.track_format.findData(settings.resolve_track_format())))

        self._tool_pill_widgets: dict[str, Pill] = {}
        self._tool_versions = _ToolVersionBridge(self)
        self._tool_versions.ready.connect(self._apply_tool_version)

        body = QWidget()
        body.setObjectName("Card")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(theme.px(4), theme.px(4), theme.px(12), theme.px(4))
        body_layout.setSpacing(0)
        body_layout.addWidget(self._heading(i18n.t("gui.settings.language")))
        body_layout.addWidget(self.language)
        body_layout.addSpacing(theme.px(16))
        body_layout.addWidget(self._heading(i18n.t("gui.settings.theme")))
        body_layout.addWidget(self.theme)
        body_layout.addSpacing(theme.px(16))
        body_layout.addWidget(self._heading(i18n.t("gui.settings.numbers")))
        body_layout.addWidget(self.track_format)
        body_layout.addSpacing(theme.px(10))
        body_layout.addWidget(self.backup)
        body_layout.addSpacing(theme.px(20))
        body_layout.addWidget(self._heading(i18n.t("gui.settings.tools")))
        body_layout.addSpacing(theme.px(6))
        body_layout.addLayout(self._tool_pills())
        body_layout.addSpacing(theme.px(20))
        self.fine_tuning = FineTuningForm()
        body_layout.addWidget(self.fine_tuning)
        body_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(body)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText(
            i18n.t("gui.button.save"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(
            i18n.t("gui.button.cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px(16), theme.px(16), theme.px(16), theme.px(12))
        layout.addWidget(scroll, 1)
        layout.addWidget(buttons)

    def _resize_for_screen(self) -> None:
        """Open comfortably large, with the same desktop-relative room as the window."""
        parent = self.parentWidget()
        screen = parent.screen() if parent is not None else None
        area = screen.availableGeometry() if screen is not None else None
        width, height = theme.px(760), theme.px(880)
        if area is not None:
            width = min(width, max(area.width() - theme.px(80), theme.px(540)))
            height = min(height, max(area.height() - theme.px(80), theme.px(600)))
        self.resize(width, height)
        self.setMinimumSize(min(theme.px(540), width), min(theme.px(600), height))

    def _heading(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Section")
        return label

    def _tool_pills(self) -> QHBoxLayout:
        """Show which external programs the features can use right now.

        The version probes run in the background so opening the settings never
        waits for slow or hanging programs.
        """
        row = QHBoxLayout()
        row.setSpacing(theme.px(8))
        pending = []
        for tool in external.TOOLS:
            if external.available(tool):
                pill = Pill(i18n.t("gui.chip.tool_ok_noversion", tool=tool.key), "ok")
                self._tool_pill_widgets[tool.key] = pill
                row.addWidget(pill)
                pending.append(tool)
            else:
                row.addWidget(Pill(i18n.t("gui.chip.tool_missing", tool=tool.key),
                                   "warn"))
        row.addStretch(1)
        if pending:
            threading.Thread(target=self._load_tool_versions, args=(pending,),
                             name="sortiton-tool-versions", daemon=True).start()
        return row

    def _load_tool_versions(self, tools) -> None:
        """Probe tool versions off the GUI thread and publish them via signal."""
        for tool in tools:
            version = external.version(tool)
            try:
                self._tool_versions.ready.emit(tool.key, version)
            except RuntimeError:
                return

    def _apply_tool_version(self, key: str, version: str) -> None:
        """Update one tool pill once its version arrives."""
        pill = self._tool_pill_widgets.get(key)
        if pill is None:
            return
        text = (i18n.t("gui.chip.tool_ok", tool=key, version=version)
                if version else
                i18n.t("gui.chip.tool_ok_noversion", tool=key))
        pill.set_text(text, "ok")

    def tool_values(self) -> dict[str, str]:
        """The fine-tuning values for the ``[tools]`` section."""
        return self.fine_tuning.values()


class RestoreDialog(QDialog):
    """Pick a journal, show its plan and undo the run."""

    def __init__(self, parent: "MainWindow") -> None:
        super().__init__(parent)
        self._window = parent
        self.setWindowTitle(i18n.t("gui.restore.title"))
        self.resize(theme.px(880), theme.px(560))

        layout = QVBoxLayout(self)
        heading = QLabel(i18n.t("gui.restore.heading"))
        heading.setObjectName("Title")
        heading.setFont(theme.app_fonts(parent._app())["title"])
        layout.addWidget(heading)
        note = QLabel(i18n.t("gui.restore.note"))
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)

        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(self._section(i18n.t("gui.restore.journals")))
        self.journals = QListWidget()
        self.journals.setMinimumWidth(theme.px(260))
        self.journals.currentRowChanged.connect(self._show_plan)
        left.addWidget(self.journals, 1)
        body.addLayout(left, 1)

        right = QVBoxLayout()
        right.addWidget(self._section(i18n.t("gui.section.preview")))
        self.summary = QLabel(i18n.t("gui.restore.pick"))
        self.summary.setObjectName("Muted")
        self.summary.setWordWrap(True)
        right.addWidget(self.summary)
        self.plan = QPlainTextEdit()
        self.plan.setObjectName("Editor")
        self.plan.setReadOnly(True)
        self.plan.setFont(theme.app_fonts(parent._app())["mono"])
        right.addWidget(self.plan, 1)
        body.addLayout(right, 2)
        layout.addLayout(body, 1)

        buttons = QHBoxLayout()
        self.keep_copies = QCheckBox(i18n.t("gui.confirm.keep_copies"))
        buttons.addWidget(self.keep_copies)
        buttons.addStretch(1)
        close = QPushButton(i18n.t("gui.button.close"))
        close.setObjectName("Quiet")
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        self.undo_button = QPushButton(i18n.t("gui.restore.run"))
        self.undo_button.setObjectName("Apply")
        self.undo_button.setEnabled(False)
        self.undo_button.clicked.connect(self._undo)
        buttons.addWidget(self.undo_button)
        layout.addLayout(buttons)

        self._paths: list[Path] = []
        self._load()

    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Section")
        return label

    def _load(self) -> None:
        self._paths = journal.find_journals()
        if not self._paths:
            self.summary.setText(i18n.t("gui.restore.none"))
            return
        for path in self._paths:
            header = journal.read_header(path)
            version = journal.schema_version(path)
            if version > journal.SCHEMA:
                summary = i18n.t("restore.error.schema", version=version,
                                 known=journal.SCHEMA).strip()
            else:
                counts = journal.summarize(journal.plan_restore(path))
                summary = ", ".join(f"{op} {count}" for op, count in counts.items())
            item = QListWidgetItem(f"{path.name}\n{str(header.get('ts', ''))[:16]}"
                                   f"  {summary}")
            item.setSizeHint(QSize(0, theme.px(44)))
            self.journals.addItem(item)
        default_row = next((row for row, path in enumerate(self._paths)
                            if journal.has_undoable_events(path)), 0)
        self.journals.setCurrentRow(default_row)

    def _show_plan(self, row: int) -> None:
        if not 0 <= row < len(self._paths):
            self.undo_button.setEnabled(False)
            return
        path = self._paths[row]
        version = journal.schema_version(path)
        if version > journal.SCHEMA:
            self.summary.setText(
                i18n.t("restore.error.schema", version=version,
                       known=journal.SCHEMA).strip())
            self.plan.setPlainText("")
            self.undo_button.setEnabled(False)
            return
        events = journal.plan_restore(path)
        if not events:
            self.summary.setText(i18n.t("gui.restore.empty"))
            self.plan.setPlainText("")
            self.undo_button.setEnabled(False)
            return
        counts = journal.summarize(events)
        parts = ", ".join(f"{op} {count}" for op, count in counts.items())
        self.summary.setText(i18n.t("gui.restore.summary", total=len(events), parts=parts))
        lines = []
        for event in events[:200]:
            location = event.get("path")
            if not location:
                source = str(event.get("source") or "")
                target = str(event.get("target") or "")
                if source and target:
                    location = f"{source}  ->  {target}"
                else:
                    location = source or target
            lines.append(f"{event.get('op', '')}  {location or ''}")
        if len(events) > 200:
            lines.append(i18n.t("gui.restore.more", count=len(events) - 200))
        self.plan.setPlainText("\n".join(lines))
        self.undo_button.setEnabled(True)

    def _undo(self) -> None:
        row = self.journals.currentRow()
        if not 0 <= row < len(self._paths):
            return
        path = self._paths[row]
        version = journal.schema_version(path)
        if version > journal.SCHEMA:
            self.summary.setText(
                i18n.t("restore.error.schema", version=version,
                       known=journal.SCHEMA).strip())
            self.undo_button.setEnabled(False)
            return
        events = journal.plan_restore(path)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(i18n.t("gui.confirm.restore.title"))
        box.setText(i18n.t("gui.confirm.restore.text", changes=len(events)))
        box.setInformativeText(i18n.t("gui.restore.note"))
        box.setStandardButtons(QMessageBox.StandardButton.Ok
                               | QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Ok).setText(i18n.t("gui.confirm.ok"))
        box.button(QMessageBox.StandardButton.Cancel).setText(i18n.t("gui.button.cancel"))
        if box.exec() != QMessageBox.StandardButton.Ok:
            return
        self.accept()
        self._window._run_restore(path, self.keep_copies.isChecked())
