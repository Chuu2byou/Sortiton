"""The Qt main window.

Structure:

* header: underlined navigation tabs on the left, preview/apply on the right
* workspace: configuration column (flat card) and preview column
* result row: counters of the last run plus the newest log lines
* footer: settings, status dot, progress, cancel, undo and logs

All domain work (paths, rules, previews, tasks) comes from the shared modules;
the window only wires it to Qt widgets.
"""

from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor, QIcon, QKeySequence, QShortcut, QTextCharFormat, QTextCursor,
)
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QSplitter, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import config, feature_form, i18n, palette, preview, rules, settings
from ..core_features import PATTERN_DEFAULT
from ..core_pages import CORE_PAGES, core_page
from ..formatting import fmt_number, pretty_path
from ..log_history import LogHistory, line_marker
from ..paths import PathProblem, check_core_paths
from ..plan_rows import PlanRows
from ..rename_plan import plan_state as _plan_state
from ..tasks import cmd_all, cmd_rename, cmd_restore, cmd_sort, cmd_tags
from . import icons, theme
from .audit_review import AuditReviewPage
from .dialogs import RestoreDialog, SettingsDialog
from .fields import PathEdit, link_label
from .preview_table import PreviewTable
from .rules_dialog import RulesDialog
from .runner import FingerprintRunner, ScanRunner, TaskRunner
from .tools import ToolsPage
from .widgets import SegmentedControl, StatusDot

_COMMANDS = {"tags": cmd_tags, "rename": cmd_rename, "sort": cmd_sort, "all": cmd_all}

#: Every navigation tab, in the order the header shows them.
TAB_KEYS = tuple(page.key for page in CORE_PAGES) + ("audit", "tools")

#: Set to keep the window from reading or writing its own state (tests).
STATE_VARIABLE = "SORTITON_NO_WINDOW_STATE"

_LOG_MAX_LINES = 5000
_LOG_TRIM_LINES = 1000
_RECENT_LINES = 3

#: Smallest free space between the footer buttons and the status cluster.
_FOOTER_MIN_GAP = 20

#: Seconds a folder/file fingerprint stays valid while the user types.
FINGERPRINT_TTL = 2.0

#: Seconds the write permission waits for a pending background fingerprint.
FINGERPRINT_WAIT = 2.0

#: Fingerprints kept in memory; the oldest entry is dropped beyond this.
FINGERPRINT_CACHE_MAX = 64


class MainWindow(QMainWindow):
    """The Sortiton window in Qt."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(i18n.t("gui.window.title"))
        self.resize(self._initial_size())

        self.runner = TaskRunner(self)
        self.runner.log.connect(self._log_line)
        self.runner.progress.connect(self._set_progress)
        self.runner.plan.connect(self._absorb_plan)
        self.runner.stats.connect(self._absorb_stats)
        self.runner.finished.connect(self._finish)

        self.scanner = ScanRunner(self)
        self.scanner.stats.connect(self._absorb_scan_stats)
        self.scanner.finished.connect(self._scan_finished)
        self.scanner.error.connect(self._absorb_scan_error)

        self._plans: dict[str, dict] = {}
        self._plan_rows: dict[str, PlanRows] = {}
        #: Confirmed rename steps per page: the plan the run executes.
        self._plan_steps: dict[str, list[dict]] = {}
        self._shown_plan: tuple[str, PlanRows] | None = None
        self._pages: dict[str, dict[str, QWidget]] = {}
        self._holders: dict[str, QWidget] = {}
        self._tools_buttons: dict[str, QWidget] = {}
        self._iconed: list[tuple[QPushButton, str]] = []
        self._job_page = ""
        self._job_signature: tuple | None = None
        self._job_applied = False
        self._job_source = ""
        self._status_state = "ready"
        self._status_rc = 0
        self._log_lines = 0
        self._history = LogHistory()
        self._backup = settings.resolve_backup()
        self._track_format = settings.resolve_track_format()
        self._theme = palette.resolve_theme()
        self._last_result_kind = ""
        self._last_result_values: dict = {}
        self._last_export: Path | None = None
        self._scan_page = ""
        self._active_scan_id = 0
        self._folder_counts: dict[str, dict] = {}
        self._switching = False
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._save_folders)
        self._fingerprint_cache: dict[tuple[str, str], tuple[tuple, float, str]] = {}
        #: Bumped when a background walk finds a change the cheap stat missed.
        self._fingerprint_revision: dict[tuple[str, str], int] = {}
        self._fingerprints = FingerprintRunner(self)
        self._fingerprints.done.connect(self._fingerprint_done)

        self._load_window_icon()
        self._build()
        self._build_pages()
        self._install_shortcuts()
        self._restore_geometry()
        self._load_folders()
        self._log_rules(i18n.t("gui.rules.prefix"))
        self._refresh_preview_states()
        self._refresh_folder_stats("tags", manual=False)

    # --- construction -----------------------------------------------------
    def _build(self) -> None:
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(theme.px(24), theme.px(16), theme.px(24), theme.px(12))
        outer.setSpacing(0)

        outer.addLayout(self._build_header())
        outer.addSpacing(8)
        outer.addWidget(self._rule_line())
        outer.addWidget(self._build_workspace(), 1)
        self._bottom = QWidget()
        bottom_layout = QVBoxLayout(self._bottom)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.setSpacing(0)
        bottom_layout.addWidget(self._build_result_area())
        bottom_layout.addWidget(self._build_log_view())
        outer.addWidget(self._bottom)
        outer.addWidget(self._rule_line())
        outer.addLayout(self._build_footer())
        self.setCentralWidget(central)

    def _rule_line(self) -> QFrame:
        line = QFrame()
        line.setFixedHeight(max(1, theme.px(1)))
        line.setStyleSheet(f"background: {palette.colours(self._theme)['BORDER']};")
        return line

    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        self.tabs = SegmentedControl(variant="tab")
        for key in TAB_KEYS:
            self.tabs.addItem(i18n.t("gui.tab." + key), key)
        self.tabs.currentIndexChanged.connect(self._on_tab_changed)
        row.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignLeft)

        row.addStretch(1)

        self._actions = QHBoxLayout()
        self._actions.setSpacing(theme.px(8))
        row.addLayout(self._actions)
        return row

    def _build_workspace(self) -> QWidget:
        self._workspace = QStackedWidget()
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(max(1, theme.px(1)))
        splitter.setChildrenCollapsible(False)

        self._config_card = QWidget()
        self._config_card.setObjectName("Card")
        config_layout = QVBoxLayout(self._config_card)
        config_layout.setContentsMargins(0, 0, 0, 0)
        config_layout.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_body = QWidget()
        self._scroll_body.setObjectName("Card")
        self._scroll_layout = QVBoxLayout(self._scroll_body)
        self._scroll_layout.setContentsMargins(theme.px(16), theme.px(16), theme.px(16), theme.px(16))
        self._scroll_layout.setSpacing(0)
        self._scroll.setWidget(self._scroll_body)
        config_layout.addWidget(self._scroll)
        splitter.addWidget(self._config_card)

        self._preview_card = QWidget()
        self._preview_card.setObjectName("Card")
        preview_layout = QVBoxLayout(self._preview_card)
        preview_layout.setContentsMargins(theme.px(16), theme.px(16), theme.px(16), theme.px(16))
        preview_layout.setSpacing(theme.px(6))
        preview_layout.addWidget(self._build_preview())
        splitter.addWidget(self._preview_card)

        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([theme.px(560), theme.px(620)])
        self._splitter = splitter
        self._workspace.addWidget(splitter)
        return self._workspace

    def _build_preview(self) -> QWidget:
        holder = QWidget()
        holder.setObjectName("Card")
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.px(6))

        self._preview_heading = QLabel(i18n.t("gui.section.preview"))
        self._preview_heading.setObjectName("Section")
        layout.addWidget(self._preview_heading)

        self._preview_summary = QLabel("")
        self._preview_summary.setObjectName("Muted")
        self._preview_summary.setWordWrap(True)
        layout.addWidget(self._preview_summary)

        self._preview_table = PreviewTable(self._theme)
        self._preview_table.setVisible(False)
        layout.addWidget(self._preview_table, 1)

        self._preview_hint = QLabel("")
        self._preview_hint.setObjectName("Faint")
        self._preview_hint.setWordWrap(True)
        layout.addWidget(self._preview_hint)
        return holder

    def _build_result_area(self) -> QWidget:
        self._result_area = QWidget()
        self._result_area.setObjectName("Card")
        outer = QVBoxLayout(self._result_area)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._rule_line())
        layout = QHBoxLayout()
        layout.setContentsMargins(theme.px(16), theme.px(12), theme.px(16), theme.px(12))
        layout.setSpacing(theme.px(24))
        outer.addLayout(layout, 1)

        left = QVBoxLayout()
        left.setSpacing(theme.px(4))
        self._result_title = QLabel(i18n.t("gui.section.result"))
        self._result_title.setObjectName("Section")
        left.addWidget(self._result_title)

        self._counters = QVBoxLayout()
        self._counters.setSpacing(theme.px(2))
        left.addLayout(self._counters)
        left.addStretch(1)
        layout.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(theme.px(4))
        self._recent_title = QLabel(i18n.t("gui.label.last_entries"))
        self._recent_title.setObjectName("Faint")
        right.addWidget(self._recent_title)
        self._recent = QLabel("")
        self._recent.setObjectName("Muted")
        self._recent.setFont(theme.app_fonts(self._app())["mono"])
        self._recent.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        right.addWidget(self._recent, 1)
        layout.addLayout(right, 1)

        self._details_button = QPushButton(i18n.t("gui.button.details"))
        self._details_button.setObjectName("Quiet")
        self._details_button.clicked.connect(self._show_log_view)
        self._decorate(self._details_button, "list")
        layout.addWidget(self._details_button, 0, Qt.AlignmentFlag.AlignTop)

        self._result_area.setVisible(False)
        return self._result_area

    def _build_log_view(self) -> QWidget:
        view = QWidget()
        view.setObjectName("Card")
        layout = QVBoxLayout(view)
        layout.setContentsMargins(theme.px(16), theme.px(10), theme.px(16), theme.px(10))
        layout.setSpacing(theme.px(6))

        head = QHBoxLayout()
        self._log_title = QLabel(i18n.t("gui.label.log").upper())
        self._log_title.setObjectName("Faint")
        head.addWidget(self._log_title)
        head.addStretch(1)
        self._log_back = QPushButton(i18n.t("gui.button.back"))
        self._log_back.setObjectName("Quiet")
        self._log_back.clicked.connect(self._show_result_view)
        head.addWidget(self._log_back)
        self._log_clear = QPushButton(i18n.t("gui.button.clear"))
        self._log_clear.setObjectName("Quiet")
        self._log_clear.clicked.connect(self._clear_log)
        head.addWidget(self._log_clear)
        layout.addLayout(head)

        self.logbox = QPlainTextEdit()
        self.logbox.setObjectName("Log")
        self.logbox.setReadOnly(True)
        self.logbox.setFont(theme.app_fonts(self._app())["mono"])
        self.logbox.setMaximumBlockCount(_LOG_MAX_LINES)
        layout.addWidget(self.logbox, 1)
        view.setMinimumHeight(theme.px(320))
        view.setVisible(False)
        self._log_view = view
        return view

    def _build_footer(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, theme.px(8), 0, theme.px(4))
        row.setSpacing(theme.px(icons.GAP))

        self._settings_button = QPushButton(i18n.t("gui.button.settings"))
        self._settings_button.clicked.connect(self._open_settings)
        row.addWidget(self._settings_button)
        self._decorate(self._settings_button, "gear")

        self._rules_button = QPushButton(i18n.t("gui.button.custom_rules"))
        self._rules_button.clicked.connect(self._open_rules)
        row.addWidget(self._rules_button)
        self._decorate(self._rules_button, "edit")

        # Keep the status cluster clearly apart even when the window is narrow.
        row.addSpacing(theme.px(_FOOTER_MIN_GAP))
        row.addStretch(1)

        status_text = i18n.t("gui.status.ready")
        self.status_label = QLabel(status_text)
        self.status_label.setObjectName("Status")
        self.status_label.setToolTip(status_text)
        status_width = self.status_label.fontMetrics().horizontalAdvance(status_text)
        self.status_label.setFixedWidth(status_width)
        self.status_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        status_row = QWidget()
        status_layout = QHBoxLayout(status_row)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(theme.px(icons.GAP))
        self._state_dot = StatusDot()
        self._state_dot.set_colour(palette.colours(self._theme)["GREEN"])
        status_layout.addWidget(self._state_dot)
        status_layout.addWidget(self.status_label)
        row.addWidget(status_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(theme.px(220))
        self.progress.hide()
        row.addWidget(self.progress)

        self.progress_label = QLabel("")
        self.progress_label.setObjectName("Faint")
        self.progress_label.setFixedWidth(theme.px(320))
        self.progress_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.progress_label.hide()
        row.addWidget(self.progress_label)

        self.cancel_button = QPushButton(i18n.t("gui.button.cancel"))
        self.cancel_button.clicked.connect(self.runner.cancel)
        self.cancel_button.hide()
        row.addWidget(self.cancel_button)

        row.addSpacing(theme.px(16))
        self._undo_button = QPushButton(i18n.t("gui.button.undo"))
        self._undo_button.clicked.connect(self._open_restore)
        row.addWidget(self._undo_button)
        self._decorate(self._undo_button, "undo")

        self._logs_button = QPushButton(i18n.t("gui.button.open_logs"))
        self._logs_button.setObjectName("Quiet")
        self._logs_button.clicked.connect(self._open_logs)
        row.addWidget(self._logs_button)
        self._decorate(self._logs_button, "folder")
        return row

    # --- window chrome ----------------------------------------------------
    def _decorate(self, button: QPushButton, name: str) -> None:
        """Give ``button`` a drawn icon that follows the active theme."""
        self._iconed.append((button, name))
        self._apply_icon(button, name)

    def _apply_icon(self, button: QPushButton, name: str) -> None:
        colours = palette.colours(self._theme)
        edge = theme.px(icons.SIZE)
        gap = theme.px(icons.GAP)
        button.setIcon(icons.icon(name, colours["TEXT_MUTED"], edge, gap))
        button.setIconSize(QSize(edge + gap, edge))

    def _apply_button_icons(self) -> None:
        """Re-colour every decorated button after a theme switch."""
        for button, name in self._iconed:
            self._apply_icon(button, name)

    def _load_window_icon(self) -> None:
        """Use the application icon of the project for the window."""
        path = config.current_paths().assets_dir / "icon.png"
        if path.is_file():
            self.setWindowIcon(QIcon(str(path)))

    def _install_shortcuts(self) -> None:
        """Ctrl+1…5 jump to a tab."""
        for position, key in enumerate(TAB_KEYS, start=1):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{position}"), self)
            shortcut.activated.connect(lambda page=key: self._show_page(page))

    def _settings_store(self) -> QSettings:
        """Where the window remembers its own state."""
        return QSettings("Sortiton", "SortitonQt")

    def _restore_geometry(self) -> None:
        """Reopen at the size and place of the last session."""
        if os.environ.get(STATE_VARIABLE):
            self._limit_window_to_screen()
            return
        geometry = self._settings_store().value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        self._limit_window_to_screen()

    def _limit_window_to_screen(self) -> None:
        """Never let preview contents enlarge the window beyond the desktop."""
        app = self._app()
        screen = self.screen()
        if screen is None and app is not None:
            screen = app.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        frame_width = max(0, self.frameGeometry().width() - self.geometry().width())
        frame_height = max(0, self.frameGeometry().height() - self.geometry().height())
        content_width = max(1, area.width() - frame_width)
        content_height = max(1, area.height() - frame_height)
        self.setMinimumSize(1, 1)
        self.setMaximumSize(content_width, content_height)
        if self.width() > content_width or self.height() > content_height:
            self.resize(min(self.width(), content_width),
                        min(self.height(), content_height))
        self._update_footer_widths()
        if getattr(self, "_limiting_window_position", False):
            return
        self._limiting_window_position = True
        try:
            frame = self.frameGeometry()
            frame_left = max(area.left(),
                             min(frame.left(),
                                 area.right() - frame.width() + 1))
            frame_top = max(area.top(),
                            min(frame.top(),
                                area.bottom() - frame.height() + 1))
            if frame.left() != frame_left or frame.top() != frame_top:
                self.move(self.pos().x() + frame_left - frame.left(),
                          self.pos().y() + frame_top - frame.top())
        finally:
            self._limiting_window_position = False

    def _save_geometry(self) -> None:
        """Remember the window frame for the next start."""
        if os.environ.get(STATE_VARIABLE):
            return
        self._settings_store().setValue("window/geometry", self.saveGeometry())

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._save_geometry()
        self._fingerprints.stop()
        self._close_with_running_task(event)

    def moveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().moveEvent(event)
        self._limit_window_to_screen()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        if hasattr(self, "status_label"):
            self._update_footer_widths()

    # --- pages ------------------------------------------------------------
    def _build_pages(self) -> None:
        """Create the core pages and the tools page inside the scroll body."""
        for page in CORE_PAGES:
            widget = QWidget()
            widget.setObjectName("Card")
            layout = QVBoxLayout(widget)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            self._pages[page.key] = self._build_page(page, layout)
            layout.addStretch(1)
            self._scroll_layout.addWidget(widget)
            widget.setVisible(False)
            self._holders[page.key] = widget
        audit_holder = QWidget()
        audit_holder.setObjectName("Card")
        audit_layout = QVBoxLayout(audit_holder)
        audit_layout.setContentsMargins(0, theme.px(10), 0, theme.px(6))
        audit_layout.setSpacing(0)
        self._audit_page = AuditReviewPage(audit_holder)
        self._audit_page.set_theme(self._theme)
        audit_layout.addWidget(self._audit_page)
        audit_holder.setVisible(False)
        self._workspace.addWidget(audit_holder)
        self._holders["audit"] = audit_holder
        self._holders["tools"] = self._build_tools_page()
        self._show_page(self._current_page())

    def _build_tools_page(self) -> QWidget:
        """The tools form; its sections come from the shared feature description."""
        holder = QWidget()
        holder.setObjectName("Card")
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._tools_page = ToolsPage(holder)
        self._tools_page.register_icons(self._decorate)
        self._tools_page.changed.connect(self._inputs_changed)
        self._tools_page.featureChanged.connect(self._tools_feature_changed)
        layout.addWidget(self._tools_page)
        layout.addStretch(1)
        holder.setVisible(False)
        self._scroll_layout.addWidget(holder)
        return holder

    def _build_page(self, page, layout: QVBoxLayout) -> dict[str, QWidget]:
        widgets: dict[str, QWidget] = {}

        title = QLabel(i18n.t("gui.tab." + page.key))
        title.setObjectName("Title")
        title.setFont(theme.app_fonts(self._app())["title"])
        layout.addWidget(title)
        layout.addSpacing(24)

        folders_heading = self._section(i18n.t("gui.section.folders"))
        layout.addWidget(folders_heading)
        layout.addSpacing(theme.px(10))

        # Same grid rhythm and picker spacing as the tools form, so both
        # folder sections read as one design.
        folders = QGridLayout()
        folders.setContentsMargins(0, 0, 0, 0)
        folders.setHorizontalSpacing(theme.px(14))
        folders.setVerticalSpacing(theme.px(4))
        folders.setColumnStretch(0, 1)
        folders.setColumnStretch(1, 1)

        source_label = QLabel(i18n.t("gui.label.source_folder"))
        source_label.setObjectName("Muted")
        folders.addWidget(source_label, 0, 0, 1, 2)
        source_row = QHBoxLayout()
        source_row.setSpacing(theme.px(8))
        source = PathEdit("folder")
        source.setPlaceholderText(i18n.t("gui.label.source_folder"))
        source.setFixedHeight(theme.control_height())
        link_label(source_label, source, i18n.t("gui.label.source_folder"))
        change = QPushButton(i18n.t("gui.button.choose_folder"))
        change.setFixedHeight(theme.control_height())
        change.clicked.connect(lambda: self._pick_folder(source))
        self._decorate(change, "folder")
        source_row.addWidget(source, 1)
        source_row.addWidget(change)
        folders.addLayout(source_row, 1, 0, 1, 2)

        target_key = ("gui.label.target_folder." + page.key
                      if page.key in ("tags", "rename") else "gui.label.target_folder")
        target_label = QLabel(i18n.t(target_key))
        target_label.setObjectName("Muted")
        folders.addWidget(target_label, 2, 0, 1, 2)
        target_row = QHBoxLayout()
        target_row.setSpacing(theme.px(8))
        target = PathEdit("folder")
        target.setPlaceholderText(i18n.t(target_key))
        target.setFixedHeight(theme.control_height())
        link_label(target_label, target, i18n.t(target_key))
        target_change = QPushButton(i18n.t("gui.button.choose_folder"))
        target_change.setFixedHeight(theme.control_height())
        target_change.clicked.connect(lambda: self._pick_folder(target))
        self._decorate(target_change, "folder")
        target_row.addWidget(target, 1)
        target_row.addWidget(target_change)
        folders.addLayout(target_row, 3, 0, 1, 2)
        layout.addLayout(folders)
        layout.addSpacing(theme.px(20))

        stats_row = QHBoxLayout()
        stats = QLabel(i18n.t("gui.stats.unknown"))
        stats.setObjectName("Muted")
        stats_row.addWidget(stats)
        stats_row.addStretch(1)
        refresh = QPushButton(i18n.t("gui.button.refresh"))
        refresh.setObjectName("Quiet")
        self._decorate(refresh, "refresh")
        refresh.clicked.connect(lambda: self._refresh_folder_stats(page.key))
        stats_row.addWidget(refresh)
        layout.addLayout(stats_row)
        layout.addSpacing(24)

        options_heading = None
        if page.show_pattern or page.show_mode:
            options_heading = self._section(i18n.t("gui.section.options"))
            layout.addWidget(options_heading)
            layout.addSpacing(12)
        if page.show_pattern:
            pattern_label = QLabel(i18n.t("gui.label.pattern"))
            pattern_label.setObjectName("Muted")
            layout.addWidget(pattern_label)
            pattern = QLineEdit(PATTERN_DEFAULT)
            layout.addWidget(pattern)
            widgets.update(pattern=pattern, pattern_label=pattern_label)
            layout.addSpacing(12)
        if page.show_mode:
            mode_label = QLabel(i18n.t("gui.label.mode"))
            mode_label.setObjectName("Muted")
            layout.addWidget(mode_label)
            mode = SegmentedControl()
            mode.addItem(i18n.t("gui.mode.copy"), "copy")
            mode.addItem(i18n.t("gui.mode.move"), "move")
            mode_row = QHBoxLayout()
            mode_row.addWidget(mode)
            mode_row.addStretch(1)
            layout.addLayout(mode_row)
            widgets.update(mode=mode, mode_label=mode_label)
            layout.addSpacing(12)
        if page.show_pattern_hint:
            hint = QLabel(i18n.t("gui.hint.rename_placeholders"))
            hint.setObjectName("Faint")
            hint.setWordWrap(True)
            layout.addWidget(hint)
            widgets["pattern_hint"] = hint

        widgets.update(source=source, target=target, source_label=source_label,
                       target_label=target_label, target_key=target_key,
                       source_change=change, target_change=target_change,
                       stats=stats, refresh=refresh, title=title,
                       folders_heading=folders_heading)
        if options_heading is not None:
            widgets["options_heading"] = options_heading
        for field in ("source", "target", "pattern"):
            if field in widgets:
                widgets[field].textChanged.connect(self._inputs_changed)
        if "mode" in widgets:
            widgets["mode"].currentIndexChanged.connect(self._inputs_changed)
        return widgets

    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Section")
        return label

    def _build_actions(self) -> None:
        """Preview/apply buttons of the active page, in the header."""
        while self._actions.count():
            item = self._actions.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # Detach at once: deleteLater() would keep the old buttons
                # visible until the event loop runs and they would overlap.
                widget.setParent(None)
                widget.deleteLater()
        # The header holds the buttons of one page only.  Drop the references
        # of the page that was visible before; its widgets are deleted above,
        # and touching them later from _set_buttons would crash.
        for widgets in self._pages.values():
            widgets.pop("preview", None)
            widgets.pop("execute", None)
        page_key = self._current_page()
        if not page_key:
            return
        if page_key == "audit":
            return
        if page_key == "tools":
            self._build_tools_actions()
            return
        page = core_page(page_key)
        widgets = self._pages[page_key]
        preview_button = QPushButton(i18n.t("gui.button.preview_create"))
        preview_button.setObjectName("Primary")
        preview_button.clicked.connect(lambda: self._run_core(page_key, False))
        execute_button = QPushButton(i18n.t(page.execute_key))
        execute_button.setObjectName("Apply")
        execute_button.setEnabled(False)
        execute_button.clicked.connect(lambda: self._run_core(page_key, True))
        self._actions.addWidget(preview_button)
        self._actions.addWidget(execute_button)
        widgets.update(preview=preview_button, execute=execute_button)

    def _build_tools_actions(self) -> None:
        """Action row of the tools page: preview + run, or a single run button."""
        feature = self._tools_page.feature()
        self._tools_buttons = {}
        if feature is None:
            return
        label = feature_form.feature_run_label(feature)
        if feature.writes:
            preview_button = QPushButton(i18n.t("gui.button.preview_create"))
            preview_button.setObjectName("Primary")
            preview_button.clicked.connect(lambda: self._run_tools(False))
            execute_button = QPushButton(label)
            execute_button.setObjectName("Apply")
            execute_button.setEnabled(False)
            execute_button.clicked.connect(lambda: self._run_tools(True))
            self._actions.addWidget(preview_button)
            self._actions.addWidget(execute_button)
            self._tools_buttons = {"preview": preview_button, "execute": execute_button}
            return
        run_button = QPushButton(label)
        run_button.setObjectName("Primary")
        run_button.clicked.connect(lambda: self._run_tools(False))
        self._actions.addWidget(run_button)
        self._tools_buttons = {"preview": run_button}

    def _tools_feature_changed(self, _key: str) -> None:
        """Another tool was picked: swap its buttons and clear the old preview."""
        # The plan of the previous tool does not describe the new one, so it
        # must not keep the summary or rows of the preview table alive.
        self._plans.pop("tools", None)
        self._plan_rows.pop("tools", None)
        if self._current_page() == "tools":
            self._build_actions()
        self._refresh_preview_states()

    def _on_tab_changed(self, index: int) -> None:
        if self._switching:
            return
        self._show_page(TAB_KEYS[index] if 0 <= index < len(TAB_KEYS) else "")

    def _show_page(self, page_key: str) -> None:
        """Show one page and its action row."""
        if not page_key:
            return
        index = TAB_KEYS.index(page_key) if page_key in TAB_KEYS else -1
        self._switching = True
        try:
            if index >= 0:
                self.tabs.setCurrentIndex(index)
        finally:
            self._switching = False
        for key, holder in self._holders.items():
            holder.setVisible(key == page_key)
        if page_key == "audit":
            self._workspace.setCurrentWidget(self._holders["audit"])
        else:
            self._workspace.setCurrentWidget(self._splitter)
        self._preview_card.setVisible(page_key != "audit")
        self._build_actions()
        self._scroll.verticalScrollBar().setValue(0)
        self._render_preview(page_key)

    def _current_page(self) -> str:
        index = self.tabs.currentIndex()
        return TAB_KEYS[index] if 0 <= index < len(TAB_KEYS) else ""

    # --- helpers ----------------------------------------------------------
    def _app(self):
        from PySide6.QtWidgets import QApplication
        return QApplication.instance()

    def _initial_size(self) -> QSize:
        """A comfortable window size for the current desktop.

        The base size grows with the UI scale and with very large screens, but
        never beyond the usable screen area.  Qt's own desktop scale is already
        included, so this only reacts to the logical desktop that is left.
        """
        app = self._app()
        scale = theme.ui_scale(app)
        screen = app.primaryScreen() if app is not None else None
        if screen is None:
            return QSize(theme.px(1180, scale), theme.px(820, scale))
        area = screen.availableGeometry()
        width = min(max(round(1180 * scale), round(area.width() * 0.72)),
                    max(1, round(area.width() * 0.92)))
        height = min(max(round(820 * scale), round(area.height() * 0.80)),
                     max(1, round(area.height() * 0.92)))
        return QSize(width, height)

    def _pick_folder(self, field: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, i18n.t("gui.dialog.pick_folder"), field.text() or str(Path.home()))
        if folder:
            field.setText(folder)

    def _load_folders(self) -> None:
        folders = settings.restore_folder_values(config.current_paths())
        for page in CORE_PAGES:
            widgets = self._pages[page.key]
            widgets["source"].setText(folders.get(f"{page.key}_source", ""))
            widgets["target"].setText(folders.get(f"{page.key}_target", ""))
        self._tools_page.load_folders(settings.read_folder_values())
        self._tools_page.seed_folders(str(config.current_paths().music_source_dir))

    def _inputs_changed(self, *_args) -> None:
        self._save_timer.start()
        self._refresh_preview_states()

    def _save_folders(self) -> None:
        values = {}
        for page in CORE_PAGES:
            widgets = self._pages[page.key]
            for kind in ("source", "target"):
                text = widgets[kind].text().strip()
                try:
                    values[f"{page.key}_{kind}"] = (
                        str(Path(text).expanduser().absolute()) if text else "")
                except (OSError, RuntimeError, ValueError):
                    values[f"{page.key}_{kind}"] = text
        for key, text in self._tools_page.folder_values().items():
            try:
                values[key] = str(Path(text).expanduser().absolute()) if text else ""
            except (OSError, RuntimeError, ValueError):
                values[key] = text
        settings.save_folder_values(values)

    def _rules_fingerprint(self) -> str:
        try:
            stat = config.current_paths().rules_file.stat()
            return f"{stat.st_mtime_ns}:{stat.st_size}"
        except OSError:
            return "-"

    def _fingerprint_token(self, kind: str, path: str,
                           fresh: bool = False) -> tuple:
        """Cheap, stable signature entry for one external input.

        ``_signature`` runs on every keystroke; walking a 20k-file library or
        hashing a large CSV there made typing lag by hundreds of milliseconds.
        The signature therefore carries only the cheap guard (the stat of the
        folder or file itself) plus a revision counter, and the expensive walk
        runs in :class:`FingerprintRunner` off the GUI thread.  A change the
        guard cannot see - a file rewritten inside a subfolder - bumps the
        revision when the walk finds it, which invalidates the preview just as
        a changed guard does.

        ``fresh`` is used for the write permission: it waits for a pending
        walk, recomputes the fingerprint synchronously and bumps the revision
        if the value differs from the last known one.  A write must never rest
        on a value that is up to :data:`FINGERPRINT_TTL` seconds old.
        """
        if not path:
            return "-"
        key = (kind, path)
        guard = self._fingerprint_guard(kind, path)
        now = time.monotonic()
        cached = self._fingerprint_cache.get(key)
        if fresh:
            # The write permission must not rest on a value that is up to
            # FINGERPRINT_TTL seconds old, but the walk still belongs in the
            # background thread: queue it, wait for it, read its result.
            self._fingerprints.request(
                kind, path, lambda target, kind=kind: self._compute_fingerprint(
                    kind, target))
            self._fingerprints.wait_idle(FINGERPRINT_WAIT)
            value = self._fingerprints.result(kind, path)
            if value is None:
                # The walk did not finish in time; a click may pay for it.
                value = self._compute_fingerprint(kind, path)
            self._store_fingerprint(key, guard, value, now)
        elif (cached is None or cached[0] != guard
                or now - cached[1] >= FINGERPRINT_TTL):
            self._fingerprints.request(
                kind, path, lambda target, kind=kind: self._compute_fingerprint(
                    kind, target))
        return f"{guard}|{self._fingerprint_revision.get(key, 0)}"

    def _remember_fingerprint(self, key: tuple[str, str], guard: tuple,
                              value: str, now: float) -> None:
        """Store one fingerprint and keep the cache from growing without bound."""
        self._fingerprint_cache[key] = (guard, now, value)
        if len(self._fingerprint_cache) > FINGERPRINT_CACHE_MAX:
            oldest = min(self._fingerprint_cache,
                         key=lambda entry: self._fingerprint_cache[entry][1])
            self._fingerprint_cache.pop(oldest, None)
            self._fingerprint_revision.pop(oldest, None)

    def _compute_fingerprint(self, kind: str, path: str) -> str:
        return self._hash_file(path) if kind == "file" else self._hash_folder(path)

    def _store_fingerprint(self, key: tuple[str, str], guard: tuple,
                           value: str, now: float) -> bool:
        """Remember a fingerprint; True when it differs from the known one."""
        previous = self._fingerprint_cache.get(key)
        self._remember_fingerprint(key, guard, value, now)
        if previous is not None and previous[2] != value:
            self._fingerprint_revision[key] = self._fingerprint_revision.get(key, 0) + 1
            return True
        return False

    def _fingerprint_done(self, kind: str, path: str, value: str) -> None:
        """A background walk finished; invalidate the preview if it found news."""
        key = (kind, path)
        guard = self._fingerprint_guard(kind, path)
        cached = self._fingerprint_cache.get(key)
        if cached is not None and cached[0] != guard:
            # The folder changed while the walk ran, so the value describes a
            # state that is already gone. Leaving the cache stale makes the
            # next signature queue a new walk instead of trusting it.
            return
        if self._store_fingerprint(key, guard, value, time.monotonic()):
            self._refresh_preview_states()

    @staticmethod
    def _fingerprint_guard(kind: str, path: str) -> tuple:
        """Cheap stat that changes whenever the fingerprint would change."""
        try:
            stat = Path(path).expanduser().stat()
        except OSError:
            return ()
        if kind == "file":
            return (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        return (stat.st_mtime_ns, stat.st_ino)

    def _file_fingerprint(self, path: str, fresh: bool = False) -> str:
        """Signature entry of an external input file."""
        return self._fingerprint_token("file", path, fresh)

    def _hash_file(self, path: str) -> str:
        candidate = Path(path).expanduser()
        try:
            digest = hashlib.sha256()
            with candidate.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            stat = candidate.stat()
            return f"{stat.st_mtime_ns}:{stat.st_size}:{digest.hexdigest()}"
        except OSError:
            return "-"

    def _folder_fingerprint(self, folder: str, fresh: bool = False) -> str:
        """Signature entry of a folder; the walk itself runs in the background."""
        return self._fingerprint_token("folder", folder, fresh)

    def _hash_folder(self, folder: str) -> str:
        root = Path(folder).expanduser()
        if not root.is_dir():
            return "-"
        digest = hashlib.sha256()
        try:
            for current, subfolders, names in os.walk(root):
                subfolders[:] = sorted(
                    (name for name in subfolders if not name.startswith(".")),
                    key=str.casefold)
                for name in sorted(names, key=str.casefold):
                    if name.startswith("."):
                        continue
                    path = Path(current) / name
                    if path.suffix.lower() not in config.AUDIO_EXTENSIONS:
                        continue
                    try:
                        stat = path.stat()
                        digest.update(str(path.relative_to(root)).encode("utf-8"))
                        digest.update(str(stat.st_mtime_ns).encode("ascii"))
                        digest.update(str(stat.st_size).encode("ascii"))
                        digest.update(str(stat.st_ctime_ns).encode("ascii"))
                        digest.update(str(stat.st_ino).encode("ascii"))
                    except OSError:
                        continue
            return digest.hexdigest()
        except OSError:
            return "-"

    def _signature(self, page_key: str, fresh: bool = False) -> tuple:
        """The current form state of one page as a comparable tuple.

        The values are passed by name, so a page that gains or loses an option
        cannot shift the meaning of the others.  Pages without a form of their
        own (restore) get a signature of their own kind instead of raising.

        ``fresh`` recomputes the file fingerprints instead of reusing a cached
        one.  The write permission of a page is checked with ``fresh=True``:
        a change deep in the tree must not stay unnoticed just because the
        cached value is still young.
        """
        rules_id = (self._rules_fingerprint(), rules.rules_status()["custom_total"])
        if page_key == "tools":
            feature = self._tools_page.feature()
            external_ids: list[str] = []
            if feature is not None:
                values = self._tools_page.values()
                for option in feature.options:
                    if option.path_role == "input_file":
                        external_ids.append(self._file_fingerprint(
                            str(values.get(option.name) or ""), fresh))
                    elif option.path_role == "source_folder":
                        external_ids.append(self._folder_fingerprint(
                            str(values.get(option.name) or ""), fresh))
            form = self._tools_page.signature_values() + (tuple(external_ids),)
            return preview.signature("tools", {"form": form}, rules_id)
        if page_key == "restore":
            return preview.signature("restore", {"journal": self._job_source})
        if page_key == "audit":
            return preview.signature(
                "audit", {"queue": self._audit_page.signature()}, rules_id)
        page = core_page(page_key)
        if page is None:
            return (page_key,)
        widgets = self._pages[page_key]
        values: dict[str, object] = {
            "source": widgets["source"].text(),
            "target": widgets["target"].text(),
            "external": (self._folder_fingerprint(widgets["source"].text(), fresh),
                         self._folder_fingerprint(widgets["target"].text(), fresh)),
        }
        if page.show_mode:
            values["mode"] = widgets["mode"].currentData()
        if page.show_pattern:
            values["pattern"] = widgets["pattern"].text()
        if any(option.name == "track_format" for option in page.options):
            values["track_format"] = self._track_format
        return preview.signature(page_key, values, rules_id)

    def _preview_ready(self, page_key: str, fresh: bool = False) -> bool:
        plan = self._plans.get(page_key)
        return bool(plan and preview.ready(plan, self._signature(page_key, fresh)))

    def _refresh_preview_states(self) -> None:
        page_key = self._current_page()
        if page_key:
            self._render_preview(page_key)

    # --- preview ----------------------------------------------------------
    def _page_buttons(self, page_key: str) -> dict[str, QWidget]:
        """The action buttons that belong to one page."""
        if page_key == "tools":
            return self._tools_buttons
        return self._pages.get(page_key) or {}

    def _render_preview(self, page_key: str) -> None:
        if page_key == "audit":
            return
        if page_key == "tools" and not self._tools_writes():
            # A read-only tool has no plan: explain that instead of a table.
            self._preview_summary.setText(i18n.t("gui.job." + self._tools_key()))
            self._preview_hint.setText(i18n.t("gui.tools.readonly_note"))
            self._show_plan_rows("")
            return
        state = preview.view(self._plans.get(page_key), self._preview_ready(page_key),
                             self.runner.running, page_key == self._job_page,
                             i18n.t, fmt_number)
        button = self._page_buttons(page_key).get("execute")
        if button is not None:
            button.setEnabled(state.enabled)
        if state.state == "none":
            self._preview_summary.setText("")
            self._preview_hint.setText(i18n.t("gui.preview.none"))
        elif state.state == "running":
            self._preview_summary.setText(i18n.t("gui.preview.running"))
            self._preview_hint.setText("")
        else:
            self._preview_summary.setText(state.summary)
            self._preview_hint.setText(
                "" if state.state == "ready" else i18n.t("gui.preview.stale"))
        self._show_plan_rows("" if state.state == "running" else page_key)
        if state.state == "ready" and not state.has_rows:
            self._preview_hint.setText(i18n.t("gui.preview.unchanged"))

    def _show_plan_rows(self, page_key: str) -> None:
        """Show every recorded change of one page; no page clears the table."""
        plan_rows = self._plan_rows.get(page_key) if page_key else None
        if plan_rows is None or not plan_rows.rows:
            if self._shown_plan is not None:
                self._preview_table.clear()
                self._preview_table.setVisible(False)
                self._shown_plan = None
            return
        if (self._shown_plan is not None and self._shown_plan[0] == page_key
                and self._shown_plan[1] is plan_rows):
            return  # Same plan: keep the user's search, filter and selection.
        if self._shown_plan is None or self._shown_plan[0] != page_key:
            self._preview_table.clear()  # A new page starts without an old filter.
        # A new PlanRows object starts with every run, so identity marks new data.
        self._preview_table.set_rows(plan_rows.rows, plan_rows.count())
        self._preview_table.setVisible(True)
        self._shown_plan = (page_key, plan_rows)

    def _absorb_plan(self, event) -> None:
        preview.absorb_plan(self._plans.get(self._job_page), event)
        plan_rows = self._plan_rows.get(self._job_page)
        if plan_rows is not None:
            plan_rows.absorb(event)
        if event.kind == "rename":
            self._record_rename_step(event)

    def _record_rename_step(self, event) -> None:
        """Keep the ordered rename steps, so the run executes the preview.

        The file state is recorded now: the preview is what the user
        confirmed, and a file that changes afterwards must stop the run.
        """
        data = getattr(event, "data", {}) or {}
        source = data.get("source")
        target = data.get("target")
        if source is None or target is None:
            return
        steps = self._plan_steps.setdefault(self._job_page, [])
        steps.append({"source": str(source), "target": str(target),
                      "expected": _plan_state(Path(str(source)))})

    def _absorb_stats(self, kind: str, values: dict) -> None:
        if kind == "scan":
            return
        if kind == "export" and values.get("outdir"):
            self._last_export = Path(str(values["outdir"]))
        self._render_stats(kind, values)

    def _render_stats(self, kind: str, values: dict) -> None:
        self._last_result_kind = kind
        self._last_result_values = dict(values)
        if kind == "all":
            rows = [
                (palette.colours(self._theme)["GREEN"], "✓",
                 values.get("tags_changed", 0), i18n.t("gui.result.tags_changed")),
                (palette.colours(self._theme)["GREEN"], "✓",
                 values.get("renamed", 0), i18n.t("gui.result.renamed")),
                (palette.colours(self._theme)["GREEN"], "✓",
                 values.get("sorted_files", 0), i18n.t("gui.result.sorted")),
                (palette.colours(self._theme)["RED"], "✕",
                 values.get("errors", 0), i18n.t("gui.result.errors")),
            ]
        elif kind == "export":
            colours = palette.colours(self._theme)
            rows = [
                (colours["GREEN"], "✓", values.get("files", 0),
                 i18n.t("gui.result.analysed")),
                (colours["RED"], "✕", values.get("errors", 0),
                 i18n.t("gui.result.errors")),
                (colours["TEXT_MUTED"], "•", values.get("parts", 0),
                 i18n.t("gui.result.parts")),
            ]
            if values.get("duplicate_groups"):
                rows.append((colours["YELLOW"], "⚠", values.get("duplicate_groups", 0),
                             i18n.t("gui.result.duplicates")))
        elif kind == "analyze":
            colours = palette.colours(self._theme)
            rows = [
                (colours["GREEN"], "✓", values.get("rules", 0),
                 i18n.t("gui.result.analyze.rules")),
                (colours["GREEN"], "✓", values.get("fixes", 0),
                 i18n.t("gui.result.analyze.fixes")),
                (colours["TEXT_MUTED"], "•", values.get("findings", 0),
                 i18n.t("gui.result.analyze.findings")),
                (colours["YELLOW"], "⚠", values.get("rejected", 0),
                 i18n.t("gui.result.analyze.rejected")),
            ]
            if values.get("failed"):
                rows.append((colours["RED"], "✕", values.get("failed", 0),
                             i18n.t("gui.result.analyze.failed")))
            if values.get("cache_hits"):
                rows.append((colours["TEXT_MUTED"], "•", values.get("cache_hits", 0),
                             i18n.t("gui.result.analyze.cache")))
            rows.append((colours["TEXT_MUTED"], "•", values.get("chunks", 0),
                         i18n.t("gui.result.analyze.chunks")))
        else:
            colours = palette.colours(self._theme)
            changed_key = ("gui.result.changed" if values.get("applied")
                           else "gui.result.planned")
            rows = [
                (colours["GREEN"], "✓", values.get("changed", 0), i18n.t(changed_key)),
                (colours["TEXT_MUTED"], "•", values.get("files", 0),
                 i18n.t("gui.result.analysed")),
                (colours["YELLOW"], "⚠", values.get("skipped", 0),
                 i18n.t("gui.result.skipped")),
                (colours["RED"], "✕", values.get("errors", 0), i18n.t("gui.result.errors")),
            ]
            if kind in ("tags", "rename") and values.get("copied"):
                rows.insert(1, (colours["TEXT_MUTED"], "•", values.get("copied", 0),
                                i18n.t("gui.result.copied")))
            if values.get("unreadable"):
                # A file nobody could read is not "skipped because clean".
                rows.insert(2, (colours["YELLOW"], "⚠", values.get("unreadable", 0),
                                i18n.t("gui.result.unreadable")))
            if kind == "restore" and values.get("kept"):
                # An explicitly chosen "keep copies" is not a conflict.
                rows.insert(2, (colours["TEXT_MUTED"], "•", values.get("kept", 0),
                                i18n.t("gui.result.kept")))
        self._set_counters(rows)
        self._result_area.setVisible(True)
        self._refresh_recent()

    def _set_counters(self, rows: list[tuple[str, str, int, str]]) -> None:
        while self._counters.count():
            item = self._counters.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        if not rows:
            label = QLabel(i18n.t("gui.result.none"))
            label.setObjectName("Faint")
            self._counters.addWidget(label)
            return
        for colour, glyph, value, text in rows:
            line = QWidget()
            line.setObjectName("Card")
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(theme.px(8))
            mark = QLabel(glyph)
            mark.setStyleSheet(f"color: {colour};")
            mark.setFixedWidth(theme.px(14))
            row.addWidget(mark)
            number = QLabel(fmt_number(value))
            number.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            number.setFixedWidth(theme.px(64))
            row.addWidget(number)
            label = QLabel(text)
            label.setObjectName("Muted")
            row.addWidget(label)
            row.addStretch(1)
            self._counters.addWidget(line)

    def _refresh_recent(self) -> None:
        self._recent.setText("\n".join(self._history.recent(_RECENT_LINES)))

    # --- running ----------------------------------------------------------
    def _core_paths_ok(self, page_key: str, source: str, target: str,
                       move: bool) -> bool:
        required = core_page(page_key).target_required or move
        result = check_core_paths(source, target, target_required=required)
        return self._show_path_problem(result, source, target)

    def _show_path_problem(self, result, source: str, target: str) -> bool:
        if result.problem is None:
            return True
        if result.problem == PathProblem.SOURCE_MISSING:
            self._warn(i18n.t("gui.dialog.folder_missing.title"),
                       i18n.t("gui.dialog.folder_missing.text"))
        elif result.problem == PathProblem.SOURCE_INVALID:
            self._error(i18n.t("gui.dialog.folder_not_found.title"),
                        i18n.t("gui.dialog.folder_not_found.text",
                               path=result.source or source))
        elif result.problem == PathProblem.TARGET_MISSING:
            self._warn(i18n.t("gui.dialog.target_missing.title"),
                       i18n.t("gui.dialog.target_missing.text"))
        elif result.problem == PathProblem.TARGET_IN_SOURCE:
            self._warn(i18n.t("gui.dialog.target_in_source.title"),
                       i18n.t("gui.dialog.target_in_source.text",
                              source=pretty_path(source), target=pretty_path(target)))
        else:
            self._error(i18n.t("gui.dialog.target_invalid.title"),
                        i18n.t("gui.dialog.target_invalid.text",
                               path=result.target or target))
        return False

    def _warn(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    def _error(self, title: str, text: str) -> None:
        QMessageBox.critical(self, title, text)

    def _preview_allowed(self, page_key: str) -> bool:
        # The cache signature only drives the display; the write permission is
        # decided on freshly detected state, so a stale preview cannot start a
        # run just because its cached fingerprint is still young.
        if self._preview_ready(page_key, fresh=True):
            return True
        self._warn(i18n.t("gui.dialog.preview_stale.title"),
                   i18n.t("gui.dialog.preview_stale.text"))
        return False

    def _confirm_write(self, page_key: str, target: str, pattern: str) -> bool:
        plan = self._plans.get(page_key) or {}
        files = fmt_number(plan.get("files", 0))
        changes = fmt_number(plan.get("changes_total", 0))
        if page_key == "tags":
            text = i18n.t("gui.confirm.tags.text", changes=changes, files=files)
        elif page_key == "rename":
            text = i18n.t("gui.confirm.rename.text", files=files, pattern=pattern)
        elif page_key == "sort":
            text = i18n.t("gui.confirm.sort.text", files=files,
                          mode=self._mode_text(page_key),
                          target=pretty_path(target))
        else:
            text = i18n.t("gui.confirm.all.text", files=files,
                          mode=self._mode_text(page_key),
                          target=pretty_path(target))

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(i18n.t("gui.confirm." + page_key + ".title"))
        box.setText(text)
        box.setInformativeText(i18n.t("gui.confirm.note"))
        box.setStandardButtons(QMessageBox.StandardButton.Ok
                               | QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Ok).setText(i18n.t("gui.confirm.ok"))
        box.button(QMessageBox.StandardButton.Cancel).setText(i18n.t("gui.button.cancel"))
        checkbox = None
        if page_key in ("tags", "all"):
            checkbox = QCheckBox(i18n.t("gui.confirm.backup"))
            checkbox.setChecked(self._backup)
            box.setCheckBox(checkbox)
        confirmed = box.exec() == QMessageBox.StandardButton.Ok
        if confirmed and checkbox is not None:
            self._backup = checkbox.isChecked()
            settings.save_backup(self._backup)
        return confirmed

    def _mode_text(self, page_key: str) -> str:
        mode = self._pages[page_key].get("mode")
        if mode is None:
            return i18n.t("gui.mode.copy")
        return (i18n.t("gui.mode.move") if mode.currentData() == "move"
                else i18n.t("gui.mode.copy"))

    def _run_core(self, page_key: str, execute: bool) -> None:
        if self.runner.running:
            return
        page = core_page(page_key)
        widgets = self._pages[page_key]
        source = widgets["source"].text()
        target = widgets["target"].text()
        if not target.strip():
            target = ""
        move = bool(page.show_mode and widgets["mode"].currentData() == "move")
        if not self._core_paths_ok(page_key, source, target, move):
            return
        pattern = (widgets["pattern"].text().strip() or PATTERN_DEFAULT
                   if page.show_pattern else "")
        if execute and not self._preview_allowed(page_key):
            return
        if execute and not self._confirm_write(page_key, target, pattern):
            return
        if execute and not self._preview_allowed(page_key):
            # The dialog blocked the event loop; the inputs or the files on
            # disk may have changed since the preview was shown.
            self._render_preview(page_key)
            return

        source_option = next(option.name for option in page.options
                             if option.path_role == "source_folder")
        values = {source_option: source, "target": target or None, "apply": execute}
        if page.show_mode:
            values["move"] = move
        if page.show_pattern:
            values["pattern"] = pattern
        if page_key in ("tags", "all"):
            values.update(backup=self._backup, track_format=self._track_format)
        if page_key == "rename" and execute:
            # Execute the confirmed plan, not a fresh plan from the form.
            values["plan"] = list(self._plan_steps.get("rename") or [])

        description = self._job_name(page_key, execute)
        location = target if page_key == "sort" else source
        self._start(page_key, description, _COMMANDS[page_key],
                    SimpleNamespace(**values), location, source, target)

    # --- tools ------------------------------------------------------------
    def _tools_key(self) -> str:
        feature = self._tools_page.feature()
        return feature.key if feature is not None else "export"

    def _tools_writes(self) -> bool:
        feature = self._tools_page.feature()
        return bool(feature is not None and feature.writes)

    def _run_tools(self, execute: bool) -> None:
        """Start the selected tool; read-only runs go directly, writes ask first."""
        if self.runner.running:
            return
        feature = self._tools_page.feature()
        if feature is None:
            return
        values = self._tools_page.values()
        if any(option.name == "apply" for option in feature.options):
            values["apply"] = execute
        if any(option.name == "backup" for option in feature.options):
            values["backup"] = self._backup
        if any(option.name == "confirm" for option in feature.options):
            values["confirm"] = execute

        location = ""
        source = ""
        target = ""
        for option in feature.options:
            if not option.path_role:
                continue
            value = str(values.get(option.name) or "").strip()
            if option.path_role == "source_folder":
                if (value or option.positional) and not self._folder_ok(value):
                    return
                if value:
                    source = location = value
            elif option.path_role == "input_file":
                if not value or not Path(value).expanduser().is_file():
                    self._error(i18n.t("gui.dialog.file_not_found.title"),
                                i18n.t("gui.dialog.file_not_found.text", path=value))
                    return
                if not location:
                    location = str(Path(value).expanduser().parent)
            elif option.path_role == "output_folder":
                target = value
        if feature.output_outside_source and target:
            result = check_core_paths(source, target, target_required=True)
            if not self._show_path_problem(result, source, target):
                return
        if not location:
            self._warn(i18n.t("gui.dialog.folder_missing.title"),
                       i18n.t("gui.dialog.folder_missing.text"))
            return

        if feature.writes and execute:
            if not self._preview_allowed("tools"):
                return
            if not self._confirm_tool_write(feature):
                return
            if any(option.name == "backup" for option in feature.options):
                # The confirmation dialog may have changed the backup switch.
                values["backup"] = self._backup
            if not self._preview_allowed("tools"):
                self._render_preview("tools")
                return

        args = SimpleNamespace(**values)
        last = config.current_paths().export_dir if feature.key == "export" else location
        name = i18n.t("gui.job." + feature.key)
        description = (i18n.t("gui.job.run" if execute else "gui.job.preview", name=name)
                       if feature.writes else i18n.t("gui.job.run", name=name))
        self._start("tools", description, feature.run, args, last, source, target)

    def _folder_ok(self, folder: str) -> bool:
        """A tool's source folder must exist; the dialog names the problem."""
        if not folder:
            return True
        try:
            if Path(folder).expanduser().is_dir():
                return True
        except (OSError, RuntimeError, ValueError):
            pass
        self._error(i18n.t("gui.dialog.folder_not_found.title"),
                    i18n.t("gui.dialog.folder_not_found.text", path=folder))
        return False

    def _confirm_tool_write(self, feature) -> bool:
        """Confirmation before a writing tool runs (duplicates never need a backup)."""
        plan = self._plans.get("tools") or {}
        files = fmt_number(plan.get("files", 0))
        changes = fmt_number(plan.get("changes_total", 0))
        if feature.key == "dedupe":
            title = i18n.t("gui.confirm.dedupe.title")
            text = i18n.t("gui.confirm.dedupe.text", files=files,
                          folder=pretty_path(plan.get("source", "")))
            backup = False
        else:
            title = i18n.t("gui.confirm.tools.title")
            text = i18n.t("gui.confirm.tools.text", changes=changes, files=files)
            backup = any(option.name == "backup" for option in feature.options)

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(title)
        box.setText(text)
        box.setInformativeText(i18n.t("gui.confirm.note"))
        box.setStandardButtons(QMessageBox.StandardButton.Ok
                               | QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Ok).setText(i18n.t("gui.confirm.ok"))
        box.button(QMessageBox.StandardButton.Cancel).setText(i18n.t("gui.button.cancel"))
        checkbox = None
        if backup:
            checkbox = QCheckBox(i18n.t("gui.confirm.backup"))
            checkbox.setChecked(self._backup)
            box.setCheckBox(checkbox)
        confirmed = box.exec() == QMessageBox.StandardButton.Ok
        if confirmed and checkbox is not None:
            self._backup = checkbox.isChecked()
            settings.save_backup(self._backup)
        return confirmed

    def _run_restore(self, path: Path, keep_copies: bool) -> None:
        """Undo the given journal - the dialog has confirmed everything."""
        if self.runner.running:
            return
        settings.save_backup(self._backup)
        self._start("restore", self._job_name("restore", True), cmd_restore,
                    SimpleNamespace(journal=str(path), apply=True,
                                    backup=self._backup, keep_copies=keep_copies),
                    Path(path).parent, str(path), "")

    def _job_name(self, page_key: str, execute: bool) -> str:
        name = i18n.t("gui.job." + page_key)
        return i18n.t("gui.job.run" if execute else "gui.job.preview", name=name)

    def _start(self, page_key: str, description: str, function, args,
               last_path: str, source: str, target: str) -> None:
        self._job_page = page_key
        self._job_source = source
        self._plans[page_key] = preview.begin_plan(page_key, source, target)
        self._plan_rows[page_key] = PlanRows(source, target)
        self._plan_steps[page_key] = []
        # The signature recorded here is the baseline the write permission is
        # compared against, so the pending walks must have delivered first.
        self._fingerprints.wait_idle(FINGERPRINT_WAIT)
        self._job_signature = self._signature(page_key)
        self._job_applied = bool(getattr(args, "apply", False))
        self._set_buttons(False)
        self.cancel_button.show()
        self.progress.show()
        self.progress_label.show()
        self.progress.setRange(0, 0)
        self._update_footer_widths()
        self._set_status(i18n.t("gui.status.running"), "running")
        self._state_dot.set_colour(palette.colours(self._theme)["YELLOW"])
        self._log_line("")
        self._log_line(i18n.t("gui.log.job", description=description))
        self._log_rules(i18n.t("gui.rules.prefix"))
        self.runner.start(description, function, args, last_path)
        self._render_preview(page_key)

    def _set_buttons(self, enabled: bool) -> None:
        pages = dict(self._pages)
        pages["tools"] = self._tools_buttons
        for page_key, widgets in pages.items():
            preview_button = widgets.get("preview")
            execute_button = widgets.get("execute")
            if preview_button is not None:
                preview_button.setEnabled(enabled)
            if execute_button is not None:
                execute_button.setEnabled(enabled and self._preview_ready(page_key))

    def _update_footer_widths(self) -> None:
        """Keep footer controls stable and usable at every window width."""
        if not self.progress.isVisible():
            status_full = self.status_label.toolTip()
            if status_full:
                natural = self.status_label.fontMetrics().horizontalAdvance(status_full)
                self.status_label.setFixedWidth(natural)
                self.status_label.setText(status_full)
            return
        width = self.width()
        if width >= theme.px(1500):
            status_width, progress_width, label_width = 70, 220, 320
        elif width >= theme.px(1150):
            status_width, progress_width, label_width = 60, 170, 260
        elif width >= theme.px(800):
            status_width, progress_width, label_width = 55, 130, 150
        elif width >= theme.px(600):
            status_width, progress_width, label_width = 50, 110, 100
        else:
            status_width, progress_width, label_width = 48, 90, 60
        self.status_label.setFixedWidth(theme.px(status_width))
        self.progress.setFixedWidth(theme.px(progress_width))
        self.progress_label.setFixedWidth(theme.px(label_width))

        status_full = self.status_label.toolTip()
        if status_full:
            available = max(1, self.status_label.width() - theme.px(8))
            self.status_label.setText(self.status_label.fontMetrics().elidedText(
                status_full, Qt.TextElideMode.ElideRight, available))

        progress_full = self.progress_label.toolTip()
        if progress_full:
            available = max(1, self.progress_label.width() - theme.px(8))
            self.progress_label.setText(
                self.progress_label.fontMetrics().elidedText(
                    progress_full, Qt.TextElideMode.ElideMiddle, available))

    def _set_status(self, text: str, state: str | None = None) -> None:
        """Show a full status in a tooltip while eliding the visible value."""
        if state is not None:
            self._status_state = state
        if self.progress.isVisible():
            self.status_label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        else:
            self.status_label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.status_label.setToolTip(text)
        if not self.progress.isVisible():
            natural = self.status_label.fontMetrics().horizontalAdvance(text)
            self.status_label.setFixedWidth(natural)
            self.status_label.setText(text)
            return
        available = max(1, self.status_label.width() - theme.px(8))
        elided = self.status_label.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideRight, available)
        self.status_label.setText(elided)

    def _set_progress(self, current: int, total: int, text: str) -> None:
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(current)
        full_text = (
            i18n.t("gui.status.progress", current=current, total=total, text=text)
            if text else "")
        self.progress_label.setToolTip(full_text)
        available = max(1, self.progress_label.width() - theme.px(8))
        elided = self.progress_label.fontMetrics().elidedText(
            full_text, Qt.TextElideMode.ElideMiddle, available)
        self.progress_label.setText(elided)

    def _finish(self, rc: int) -> None:
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.hide()
        self.progress_label.setText("")
        self.progress_label.setToolTip("")
        self.progress_label.hide()
        self.cancel_button.hide()
        preview.finish(self._plans, self._job_page, self._job_signature,
                       self._job_applied, rc)
        self._set_buttons(True)
        self._refresh_preview_states()
        colours = palette.colours(self._theme)
        if rc == 0:
            self._state_dot.set_colour(colours["GREEN"])
            if self.scanner.running:
                self._state_dot.set_colour(colours["YELLOW"])
                self._set_status(i18n.t("gui.status.scanning"), "scanning")
            else:
                self._set_status(i18n.t("gui.status.ready"), "ready")
        elif rc == 130:
            self._state_dot.set_colour(colours["YELLOW"])
            self._set_status(i18n.t("gui.status.cancelled"), "cancelled")
        else:
            self._state_dot.set_colour(colours["RED"])
            self._status_rc = rc
            self._set_status(i18n.t("gui.status.failed", rc=rc), "failed")

    # --- folder scan ------------------------------------------------------
    def _refresh_folder_stats(self, page_key: str, manual: bool = True) -> None:
        """Count files/albums/artists in the background and show the result."""
        widgets = self._pages.get(page_key)
        if widgets is None or self.runner.running or self.scanner.running:
            return
        folder = widgets["source"].text().strip()
        if not folder or not Path(folder).expanduser().is_dir():
            self._folder_counts.pop(page_key, None)
            widgets["stats"].setText(i18n.t("gui.stats.unknown"))
            return
        if not manual and not config.MUTAGEN_AVAILABLE:
            self._folder_counts.pop(page_key, None)
            widgets["stats"].setText(i18n.t("gui.stats.press_refresh"))
            return
        self._folder_counts.pop(page_key, None)
        self._scan_page = page_key
        widgets["stats"].setText(i18n.t("gui.stats.scanning"))
        self.progress.hide()
        self.progress_label.hide()
        self._set_status(i18n.t("gui.status.scanning"), "scanning")
        self._state_dot.set_colour(palette.colours(self._theme)["YELLOW"])
        if self.scanner.start(folder):
            self._active_scan_id = self.scanner.scan_id

    def _absorb_scan_stats(self, kind: str, values: dict) -> None:
        if kind != "scan":
            return
        widgets = self._pages.get(self._scan_page)
        if widgets is None:
            return
        self._folder_counts[self._scan_page] = dict(values)
        widgets["stats"].setText(i18n.t("gui.stats.summary",
                                        files=fmt_number(values.get("files", 0)),
                                        albums=fmt_number(values.get("albums", 0)),
                                        artists=fmt_number(values.get("artists", 0))))

    def _absorb_scan_error(self, text: str) -> None:
        self._log_line(i18n.t("gui.log.error", text=text))

    def _scan_finished(self, scan_id: int, rc: int) -> None:
        if scan_id != self._active_scan_id:
            return
        self._active_scan_id = 0
        self._scan_page = ""
        if not self.runner.running:
            self.progress.hide()
            self.progress_label.hide()
            if self._status_state in ("cancelled", "failed"):
                return
            if rc == 130:
                self._set_status(i18n.t("gui.status.cancelled"), "cancelled")
                self._state_dot.set_colour(palette.colours(self._theme)["YELLOW"])
            elif rc not in (0,):
                self._status_rc = rc
                self._set_status(i18n.t("gui.status.failed", rc=rc), "failed")
                self._state_dot.set_colour(palette.colours(self._theme)["RED"])
            else:
                self._set_status(i18n.t("gui.status.ready"), "ready")
                self._state_dot.set_colour(palette.colours(self._theme)["GREEN"])

    # --- log --------------------------------------------------------------
    def _log_line(self, line: str = "") -> None:
        self._history.append(line)
        if not hasattr(self, "logbox"):
            return
        marker = line_marker(line)
        cursor = self.logbox.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        colours = palette.colours(self._theme)
        if marker == "err":
            fmt.setForeground(QColor(colours["RED"]))
        elif marker == "ok":
            fmt.setForeground(QColor(colours["GREEN"]))
        elif marker == "info":
            fmt.setForeground(QColor(colours["ACCENT"]))
        cursor.insertText(line + "\n", fmt)
        self._log_lines += 1
        if self._log_lines > _LOG_MAX_LINES:
            self._log_lines -= _LOG_TRIM_LINES
        self.logbox.verticalScrollBar().setValue(
            self.logbox.verticalScrollBar().maximum())
        self._refresh_recent()

    def _clear_log(self) -> None:
        self.logbox.clear()
        self._history.clear()
        self._log_lines = 0
        self._refresh_recent()

    def _show_log_view(self) -> None:
        """Swap the result row for the full log."""
        self._result_area.setVisible(False)
        self._log_view.setVisible(True)
        self.logbox.verticalScrollBar().setValue(
            self.logbox.verticalScrollBar().maximum())

    def _show_result_view(self) -> None:
        """Swap the log back to the counters."""
        self._log_view.setVisible(False)
        self._result_area.setVisible(bool(self._last_result_kind))

    def _log_rules(self, prefix: str) -> None:
        warnings = rules.load_custom_rules()
        for warning in warnings:
            self._log_line(i18n.t("gui.log.rule_warning", text=warning))
        summary = rules.rules_summary()
        if summary or warnings:
            self._log_line(i18n.t("gui.log.rules", prefix=prefix,
                                  summary=summary or i18n.t("gui.log.no_rules"),
                                  file=config.current_paths().rules_file.name))

    # --- dialogs ----------------------------------------------------------
    def _open_rules(self) -> None:
        RulesDialog(self).exec()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        language = dialog.language.currentData()
        if language != i18n.get_language():
            settings.save_language(language)
            i18n.set_language(language)
            self._retranslate()
        mode = dialog.theme.currentData()
        settings.save_theme(mode)
        self._apply_theme()
        self._backup = dialog.backup.isChecked()
        settings.save_backup(self._backup)
        self._track_format = dialog.track_format.currentData()
        settings.save_track_format(self._track_format)
        settings.save_tool_values(dialog.tool_values())
        self._refresh_preview_states()

    def _open_restore(self) -> None:
        if self.runner.running:
            return
        RestoreDialog(self).exec()

    def _open_logs(self) -> None:
        log_dir = config.current_paths().log_dir
        if log_dir.is_dir():
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir)))

    def _apply_theme(self, scheme: str | None = None) -> None:
        self._theme = scheme if scheme is not None else palette.resolve_theme()
        theme.apply(self._app(), self._theme)
        self._preview_table.set_theme(self._theme)
        self._audit_page.set_theme(self._theme)
        self._apply_button_icons()
        self._refresh_preview_states()
        if self._last_result_kind:
            self._render_stats(self._last_result_kind, self._last_result_values)

    def system_scheme_changed(self, scheme: str) -> None:
        """The desktop switched its colour scheme while the window is open."""
        if settings.resolve_theme() != "auto":
            return  # The user picked a fixed theme; leave it alone.
        if scheme == self._theme:
            return
        self._apply_theme(scheme)

    def _retranslate_stats(self, page_key: str, widgets: dict[str, QWidget]) -> None:
        """Refresh a page's folder statistics line after a language switch."""
        folder = widgets["source"].text().strip()
        stats = widgets["stats"]
        if not folder or not Path(folder).expanduser().is_dir():
            stats.setText(i18n.t("gui.stats.unknown"))
        elif self._scan_page == page_key and self.scanner.running:
            stats.setText(i18n.t("gui.stats.scanning"))
        elif page_key in self._folder_counts:
            values = self._folder_counts[page_key]
            stats.setText(i18n.t("gui.stats.summary",
                                 files=fmt_number(values.get("files", 0)),
                                 albums=fmt_number(values.get("albums", 0)),
                                 artists=fmt_number(values.get("artists", 0))))
        elif not config.MUTAGEN_AVAILABLE:
            stats.setText(i18n.t("gui.stats.press_refresh"))
        else:
            stats.setText(i18n.t("gui.stats.unknown"))

    def _retranslate(self) -> None:
        self.setWindowTitle(i18n.t("gui.window.title"))
        for index, key in enumerate(TAB_KEYS):
            self.tabs.setItemText(index, i18n.t("gui.tab." + key))
        self._tools_page.retranslate()
        self._audit_page.retranslate()
        self._preview_heading.setText(i18n.t("gui.section.preview"))
        self._result_title.setText(i18n.t("gui.section.result"))
        self._recent_title.setText(i18n.t("gui.label.last_entries"))
        self._log_title.setText(i18n.t("gui.label.log").upper())
        self._log_back.setText(i18n.t("gui.button.back"))
        self._log_clear.setText(i18n.t("gui.button.clear"))
        for page in CORE_PAGES:
            widgets = self._pages[page.key]
            widgets["title"].setText(i18n.t("gui.tab." + page.key))
            widgets["folders_heading"].setText(i18n.t("gui.section.folders"))
            if "options_heading" in widgets:
                widgets["options_heading"].setText(i18n.t("gui.section.options"))
            self._retranslate_stats(page.key, widgets)
            widgets["source_label"].setText(i18n.t("gui.label.source_folder"))
            widgets["source"].setPlaceholderText(i18n.t("gui.label.source_folder"))
            widgets["source"].setAccessibleName(i18n.t("gui.label.source_folder"))
            widgets["target_label"].setText(i18n.t(widgets["target_key"]))
            widgets["target"].setPlaceholderText(i18n.t(widgets["target_key"]))
            widgets["target"].setAccessibleName(i18n.t(widgets["target_key"]))
            widgets["source_change"].setText(i18n.t("gui.button.choose_folder"))
            widgets["target_change"].setText(i18n.t("gui.button.choose_folder"))
            widgets["refresh"].setText(i18n.t("gui.button.refresh"))
            if "pattern_label" in widgets:
                widgets["pattern_label"].setText(i18n.t("gui.label.pattern"))
            if "mode_label" in widgets:
                widgets["mode_label"].setText(i18n.t("gui.label.mode"))
                widgets["mode"].setItemText(0, i18n.t("gui.mode.copy"))
                widgets["mode"].setItemText(1, i18n.t("gui.mode.move"))
            if "pattern_hint" in widgets:
                widgets["pattern_hint"].setText(i18n.t("gui.hint.rename_placeholders"))
        self._preview_table.retranslate()
        self._settings_button.setText(i18n.t("gui.button.settings"))
        self._rules_button.setText(i18n.t("gui.button.custom_rules"))
        self.cancel_button.setText(i18n.t("gui.button.cancel"))
        self._undo_button.setText(i18n.t("gui.button.undo"))
        self._logs_button.setText(i18n.t("gui.button.open_logs"))
        self._details_button.setText(i18n.t("gui.button.details"))
        if self.runner.running or self._status_state == "running":
            self._set_status(i18n.t("gui.status.running"), "running")
            self._state_dot.set_colour(palette.colours(self._theme)["YELLOW"])
        elif self.scanner.running or self._status_state == "scanning":
            self._set_status(i18n.t("gui.status.scanning"), "scanning")
            self._state_dot.set_colour(palette.colours(self._theme)["YELLOW"])
        elif self._status_state == "cancelled":
            self._set_status(i18n.t("gui.status.cancelled"), "cancelled")
            self._state_dot.set_colour(palette.colours(self._theme)["YELLOW"])
        elif self._status_state == "failed":
            self._set_status(i18n.t("gui.status.failed", rc=self._status_rc), "failed")
            self._state_dot.set_colour(palette.colours(self._theme)["RED"])
        else:
            self._set_status(i18n.t("gui.status.ready"), "ready")
            self._state_dot.set_colour(palette.colours(self._theme)["GREEN"])
        self._build_actions()
        self._refresh_preview_states()

    def _close_with_running_task(self, event) -> None:
        """Save the folders and let a running task stop before closing."""
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_folders()
        if self.runner.running:
            answer = QMessageBox.question(
                self, i18n.t("gui.dialog.close.title"),
                i18n.t("gui.dialog.close.text"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.runner.cancel()
            if not self.runner.wait(5.0):
                event.ignore()
                return
        if self.scanner.running:
            self.scanner.cancel()
            if not self.scanner.wait(5.0):
                event.ignore()
                return
        event.accept()


__all__ = ["MainWindow", "RestoreDialog", "SettingsDialog"]
