"""The Qt "Audit Review" page: review queue, resume, filters and calibration.

The page is a thin view over :class:`sortiton.audit.review.ReviewSession`.
That class owns all parsing, filtering, feedback appends and the allowlist
proposal, so the CLI and the GUI show the same numbers and nobody writes to
audio files or the active allowlist.
"""

from __future__ import annotations

import difflib
import unicodedata
from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSplitter,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .. import i18n
from ..audit.config import load_rules
from ..audit.review import (
    ReviewSession,
    format_calibration,
    item_codepoints,
)
from . import theme
from .fields import PathEdit
from .widgets import Combo, Pill, SegmentedControl

_SCOPE_KEYS = (
    ("artist", "gui.audit.scope.artist"),
    ("value", "gui.audit.scope.value"),
    ("codepoint", "gui.audit.scope.codepoint"),
    ("pair", "gui.audit.scope.pair"),
)

_JUROR_FILTERS = (
    ("all", "gui.audit.filter.all"),
    ("fix", "gui.audit.juror.fix"),
    ("keep", "gui.audit.juror.keep"),
    ("uncertain", "gui.audit.juror.uncertain"),
    ("review", "gui.audit.juror.review"),
    ("none", "gui.audit.juror.none"),
)


def visible_text(value: object) -> str:
    """Show spaces/control characters visibly without changing normal text."""
    out: list[str] = []
    for char in str(value or ""):
        if char == " ":
            out.append("␣")
        elif char == "\t":
            out.append("⇥")
        elif char == "\n":
            out.append("⏎")
        elif char == "\r":
            out.append("␍")
        elif char == "\u00a0":
            out.append("⍽")
        elif char.isprintable():
            out.append(char)
        else:
            out.append(f"<U+{ord(char):04X}>")
    return "".join(out)


def _codepoint_name(char: str) -> str:
    if char == "\n":
        return "LINE FEED"
    if char == "\r":
        return "CARRIAGE RETURN"
    if char == "\t":
        return "CHARACTER TABULATION"
    return unicodedata.name(char, "UNNAMED")


def codepoint_lines(item: dict) -> list[str]:
    """Unicode codepoints worth showing for a card: flagged + special chars."""
    alt = str(item.get("alt", ""))
    ref = str(item.get("ref", ""))
    detail = item.get("reason_detail") or {}
    flagged = {str(char).upper() for char in item_codepoints(item)}
    chars: list[str] = []
    for char in alt + ref:
        code = f"U+{ord(char):04X}"
        special = (code in flagged or not char.isprintable()
                   or char in {" ", "\t", "\n", "\r", "\u00a0"})
        if special and char not in chars:
            chars.append(char)
    if not chars:
        for char in alt + ref:
            if ord(char) > 0x7F and char not in chars:
                chars.append(char)
    chars.sort(key=ord)
    lines = []
    for char in chars[:16]:
        lines.append(f"U+{ord(char):04X} {_codepoint_name(char)}  [{visible_text(char)}]")
    if len(chars) > 16:
        lines.append(f"… +{len(chars) - 16} weitere")
    return lines


def fuzzy_ratio(item: dict) -> float | None:
    detail = item.get("reason_detail") or {}
    ratio = detail.get("ratio")
    if isinstance(ratio, (int, float)):
        return float(ratio)
    alt = str(item.get("alt", ""))
    ref = str(item.get("ref", ""))
    if not alt and not ref:
        return None
    return round(difflib.SequenceMatcher(None, alt, ref).ratio(), 4)


def _short(value: object, limit: int = 64) -> str:
    text = str(value if value is not None else "")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _status_text(session: ReviewSession, candidate_id: str) -> tuple[str, str]:
    """Human status label and pill signal for one card."""
    decision = session.decision_for(candidate_id)
    state = session.status(candidate_id)
    if state == "open":
        return i18n.t("gui.audit.status.open"), "muted"
    if state == "deferred":
        return i18n.t("gui.audit.status.deferred") + f" ({decision})", "warn"
    return i18n.t("gui.audit.status.decided") + f" ({decision})", "ok"


class AuditReviewPage(QWidget):
    """Review queue, auto-suggestion view and calibration, read-only on media."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._theme = "light"
        self.session: ReviewSession | None = None
        self._filtered: list[dict] = []
        self._current_id = ""
        self._chosen_prefill = ""
        self._auto_items: list[dict] = []
        self._translations: list[tuple[QWidget, str, str]] = []
        self._build()
        self._update_connection_label()

    # --- construction -----------------------------------------------------
    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.px(8))

        self._title = self._tlabel("gui.tab.audit", "Title")
        self._title.setFont(theme.app_fonts(QApplication.instance())["title"])
        layout.addWidget(self._title)
        layout.addSpacing(theme.px(12))

        self._view_switch = SegmentedControl(variant="segment")
        self._view_switch.addItem(i18n.t("gui.audit.view.review"), "review")
        self._view_switch.addItem(i18n.t("gui.audit.view.auto"), "auto")
        self._view_switch.currentIndexChanged.connect(self._on_view_changed)
        switch_row = QHBoxLayout()
        switch_row.addWidget(self._view_switch)
        switch_row.addStretch(1)
        layout.addLayout(switch_row)

        self._error_label = QLabel("")
        self._error_label.setObjectName("Muted")
        self._error_label.setWordWrap(True)
        layout.addWidget(self._error_label)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_review_view())
        self._stack.addWidget(self._build_auto_view())
        self._stack.setMinimumHeight(theme.px(520))
        layout.addWidget(self._stack, 1)

        self._connection_label = QLabel("")
        self._connection_label.setObjectName("Faint")
        self._connection_label.setWordWrap(True)
        self._connection_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self._connection_label)

    def _build_review_view(self) -> QWidget:
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.px(6))

        queue_row = QHBoxLayout()
        queue_row.setSpacing(theme.px(8))
        self._queue_edit = PathEdit("file")
        self._queue_edit.setPlaceholderText(i18n.t("gui.audit.queue.placeholder"))
        self._queue_edit.returnPressed.connect(self._reload_from_fields)
        self._open_button = self._tbutton("gui.audit.queue.open")
        self._open_button.clicked.connect(self._choose_queue)
        self._reload_button = self._tbutton("gui.button.refresh")
        self._reload_button.clicked.connect(self._reload_from_fields)
        queue_row.addWidget(self._queue_edit, 1)
        queue_row.addWidget(self._open_button)
        queue_row.addWidget(self._reload_button)
        layout.addLayout(queue_row)

        paths = QGridLayout()
        paths.setContentsMargins(0, 0, 0, 0)
        paths.setHorizontalSpacing(theme.px(10))
        paths.setVerticalSpacing(theme.px(2))
        self._feedback_edit = PathEdit("file")
        self._proposal_edit = PathEdit("file")
        self._feedback_edit.editingFinished.connect(self._apply_output_paths)
        self._proposal_edit.editingFinished.connect(self._apply_output_paths)
        paths.addWidget(self._tlabel("gui.audit.feedback", "Faint"), 0, 0)
        paths.addWidget(self._tlabel("gui.audit.proposal", "Faint"), 0, 1)
        paths.addWidget(self._feedback_edit, 1, 0)
        paths.addWidget(self._proposal_edit, 1, 1)
        layout.addLayout(paths)

        progress_row = QHBoxLayout()
        progress_row.setSpacing(theme.px(10))
        self._progress_bar = QProgressBar()
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setRange(0, 1)
        self._progress_bar.setValue(0)
        self._progress_bar.setFixedHeight(theme.px(8))
        self._progress_label = QLabel("")
        self._progress_label.setObjectName("Muted")
        progress_row.addWidget(self._progress_bar, 1)
        progress_row.addWidget(self._progress_label)
        layout.addLayout(progress_row)
        self._counts_label = QLabel("")
        self._counts_label.setObjectName("Faint")
        self._counts_label.setWordWrap(True)
        layout.addWidget(self._counts_label)

        filters = QGridLayout()
        filters.setContentsMargins(0, 0, 0, 0)
        filters.setHorizontalSpacing(theme.px(8))
        filters.setVerticalSpacing(theme.px(2))
        self._status_filter = Combo()
        self._rule_filter = Combo()
        self._field_filter = Combo()
        self._juror_filter = Combo()
        self._codepoint_filter = Combo()
        self._sort_filter = Combo()
        self._search = QLineEdit()
        self._search.setClearButtonEnabled(True)
        self._search.setPlaceholderText(i18n.t("gui.audit.search.placeholder"))
        self._reset_button = self._tbutton("gui.audit.filter.reset", "Quiet")
        self._reset_button.clicked.connect(self._reset_filters)
        for widget in (self._status_filter, self._rule_filter, self._field_filter,
                       self._juror_filter, self._codepoint_filter, self._sort_filter):
            widget.currentIndexChanged.connect(self._refresh_list)
        self._search.textChanged.connect(self._refresh_list)
        cells = [
            ("gui.audit.filter.status", self._status_filter, 0, 0),
            ("gui.audit.filter.rule", self._rule_filter, 0, 1),
            ("gui.audit.filter.field", self._field_filter, 0, 2),
            ("gui.audit.filter.juror", self._juror_filter, 0, 3),
            ("gui.audit.filter.codepoint", self._codepoint_filter, 2, 0),
            ("gui.audit.filter.sort", self._sort_filter, 2, 1),
        ]
        for key, widget, row, column in cells:
            filters.addWidget(self._tlabel(key, "Faint"), row, column)
            filters.addWidget(widget, row + 1, column)
        filters.addWidget(self._tlabel("gui.audit.filter.search", "Faint"), 2, 2)
        filters.addWidget(self._search, 3, 2)
        filters.addWidget(self._reset_button, 3, 3, Qt.AlignmentFlag.AlignLeft)
        for column in range(4):
            filters.setColumnStretch(column, 1)
        layout.addLayout(filters)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        left = QWidget()
        left.setObjectName("Card")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(theme.px(4))
        self._list_count = QLabel("")
        self._list_count.setObjectName("Faint")
        self._card_list = QListWidget()
        self._card_list.setAlternatingRowColors(False)
        self._card_list.currentItemChanged.connect(self._on_current_changed)
        self._card_list.installEventFilter(self)
        left_layout.addWidget(self._list_count)
        left_layout.addWidget(self._card_list, 1)
        splitter.addWidget(left)

        self._detail_scroll = QScrollArea()
        self._detail_scroll.setWidgetResizable(True)
        self._detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        detail = QWidget()
        detail.setObjectName("Card")
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(theme.px(8), theme.px(4), theme.px(8), theme.px(4))
        detail_layout.setSpacing(theme.px(6))

        head_row = QHBoxLayout()
        self._detail_title = QLabel("")
        self._detail_title.setObjectName("Section")
        self._detail_title.setWordWrap(True)
        self._detail_pill = Pill("", "muted")
        head_row.addWidget(self._detail_title, 1)
        head_row.addWidget(self._detail_pill, 0, Qt.AlignmentFlag.AlignTop)
        detail_layout.addLayout(head_row)
        self._detail_meta = QLabel("")
        self._detail_meta.setObjectName("Muted")
        self._detail_meta.setWordWrap(True)
        self._detail_meta.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self._detail_meta)

        detail_layout.addWidget(self._tlabel("gui.audit.detail.diff", "Section"))
        self._detail_diff = QLabel("")
        self._detail_diff.setWordWrap(True)
        self._detail_diff.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self._detail_diff)

        detail_layout.addWidget(self._tlabel("gui.audit.detail.evidence", "Section"))
        self._detail_evidence = QLabel("")
        self._detail_evidence.setObjectName("Muted")
        self._detail_evidence.setWordWrap(True)
        self._detail_evidence.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self._detail_evidence)

        detail_layout.addWidget(self._tlabel("gui.audit.detail.juror", "Section"))
        self._detail_juror = QLabel("")
        self._detail_juror.setObjectName("Muted")
        self._detail_juror.setWordWrap(True)
        self._detail_juror.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self._detail_juror)

        chosen_row = QHBoxLayout()
        chosen_row.setSpacing(theme.px(8))
        chosen_row.addWidget(self._tlabel("gui.audit.detail.chosen", "Faint"))
        self.chosen_edit = QLineEdit()
        self.chosen_edit.setPlaceholderText(i18n.t("gui.audit.detail.chosen.placeholder"))
        chosen_row.addWidget(self.chosen_edit, 1)
        detail_layout.addLayout(chosen_row)
        note_row = QHBoxLayout()
        note_row.setSpacing(theme.px(8))
        note_row.addWidget(self._tlabel("gui.audit.detail.note", "Faint"))
        self.note_edit = QLineEdit()
        self.note_edit.setPlaceholderText(i18n.t("gui.audit.detail.note.placeholder"))
        note_row.addWidget(self.note_edit, 1)
        detail_layout.addLayout(note_row)

        actions = QHBoxLayout()
        actions.setSpacing(theme.px(6))
        self.accept_button = self._tbutton("gui.audit.action.accept", "Primary")
        self.accept_button.clicked.connect(
            lambda: self.decide_current("accept_fix"))
        self.keep_button = self._tbutton("gui.audit.action.keep")
        self.keep_button.clicked.connect(
            lambda: self.decide_current("reject_keep"))
        self.allowlist_button = self._tbutton("gui.audit.action.allowlist")
        self.allowlist_button.clicked.connect(self._prompt_allowlist_scope)
        self.defer_button = self._tbutton("gui.audit.action.defer")
        self.defer_button.clicked.connect(
            lambda: self.decide_current("defer_review"))
        self.undo_button = self._tbutton("gui.audit.action.undo")
        self.undo_button.clicked.connect(self.undo_last)
        for button in (self.accept_button, self.keep_button,
                       self.allowlist_button, self.defer_button, self.undo_button):
            actions.addWidget(button)
        actions.addStretch(1)
        detail_layout.addLayout(actions)

        navigation = QHBoxLayout()
        navigation.setSpacing(theme.px(6))
        self.prev_button = self._tbutton("gui.audit.action.previous", "Quiet")
        self.prev_button.clicked.connect(lambda: self.step(-1))
        self.next_button = self._tbutton("gui.audit.action.next", "Quiet")
        self.next_button.clicked.connect(lambda: self.step(1))
        self.next_open_button = self._tbutton("gui.audit.action.next_open", "Quiet")
        self.next_open_button.clicked.connect(self.jump_to_next_open)
        self.calibration_button = self._tbutton("gui.audit.calibration.show", "Quiet")
        self.calibration_button.clicked.connect(self.show_calibration_dialog)
        navigation.addWidget(self.prev_button)
        navigation.addWidget(self.next_button)
        navigation.addWidget(self.next_open_button)
        navigation.addStretch(1)
        navigation.addWidget(self.calibration_button)
        detail_layout.addLayout(navigation)
        detail_layout.addStretch(1)

        self._detail_scroll.setWidget(detail)
        splitter.addWidget(self._detail_scroll)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([theme.px(420), theme.px(640)])
        layout.addWidget(splitter, 1)
        return view

    def _build_auto_view(self) -> QWidget:
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.px(6))
        row = QHBoxLayout()
        self._auto_path_label = QLabel("")
        self._auto_path_label.setObjectName("Muted")
        self._auto_path_label.setWordWrap(True)
        self._auto_reload_button = self._tbutton("gui.button.refresh")
        self._auto_reload_button.clicked.connect(self.load_auto_suggest)
        row.addWidget(self._auto_path_label, 1)
        row.addWidget(self._auto_reload_button)
        layout.addLayout(row)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._auto_list = QListWidget()
        self._auto_list.currentRowChanged.connect(self._show_auto_detail)
        self._auto_detail = QPlainTextEdit()
        self._auto_detail.setReadOnly(True)
        splitter.addWidget(self._auto_list)
        splitter.addWidget(self._auto_detail)
        splitter.setSizes([theme.px(420), theme.px(640)])
        layout.addWidget(splitter, 1)
        return view

    # --- helpers ----------------------------------------------------------
    def _tlabel(self, key: str, object_name: str = "") -> QLabel:
        label = QLabel(i18n.t(key))
        if object_name:
            label.setObjectName(object_name)
        self._translations.append((label, key, "label"))
        return label

    def _tbutton(self, key: str, object_name: str = "") -> QPushButton:
        button = QPushButton(i18n.t(key))
        if object_name:
            button.setObjectName(object_name)
        self._translations.append((button, key, "button"))
        return button

    def _set_error(self, message: str) -> None:
        self._error_label.setText(message)

    def _clear_error(self) -> None:
        self._error_label.setText("")

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        mono = theme.app_fonts(QApplication.instance())["mono"]
        for label in (self._detail_diff,):
            label.setFont(mono)
        self._show_current_detail()

    # --- loading ----------------------------------------------------------
    def load_queue(self, path: str | Path) -> bool:
        """Open one review queue and resume from the sibling feedback file."""
        candidate = Path(str(path)).expanduser()
        try:
            session = ReviewSession(candidate)
        except (OSError, ValueError) as exc:
            self._set_error(str(exc))
            return False
        self.session = session
        self._queue_edit.setText(str(candidate))
        self._feedback_edit.setText(str(session.feedback_path))
        self._proposal_edit.setText(str(session.proposal_path))
        self._auto_path_label.setText(i18n.t("gui.audit.auto.path",
                                             path=str(session.auto_suggest_path)))
        self._clear_error()
        self._current_id = ""
        self._populate_filter_options()
        self._refresh_list()
        self._update_progress()
        self._update_connection_label()
        self._auto_items = []
        self._auto_list.clear()
        self._auto_detail.clear()
        if self._view_switch.currentData() == "auto":
            self.load_auto_suggest()
        return True

    def _choose_queue(self) -> None:
        start = self._queue_edit.text().strip()
        directory = str(Path(start).expanduser().parent) if start else str(Path.home())
        chosen, _filter = QFileDialog.getOpenFileName(
            self, i18n.t("gui.audit.queue.open"), directory,
            "JSONL (*.jsonl);;*")
        if chosen:
            self.load_queue(chosen)

    def _reload_from_fields(self) -> None:
        path = self._queue_edit.text().strip()
        if path:
            self.load_queue(path)

    def _apply_output_paths(self) -> bool:
        if self.session is None:
            return True
        feedback = self._feedback_edit.text().strip()
        proposal = self._proposal_edit.text().strip()
        changed = False
        try:
            new_feedback = Path(feedback) if feedback else None
            new_proposal = Path(proposal) if proposal else None
            if (new_feedback is not None
                    and new_feedback != self.session.feedback_path):
                self.session.set_paths(feedback_path=new_feedback)
                changed = True
            if (new_proposal is not None
                    and new_proposal != self.session.proposal_path):
                self.session.set_paths(proposal_path=new_proposal)
                changed = True
        except (OSError, ValueError) as exc:
            self._set_error(str(exc))
            return False
        self._clear_error()
        if changed:
            self._refresh_list()
            self._update_progress()
        return True

    def load_auto_suggest(self) -> None:
        if self.session is None:
            return
        try:
            self._auto_items = self.session.auto_suggest_items()
        except (OSError, ValueError) as exc:
            self._set_error(str(exc))
            return
        self._auto_path_label.setText(i18n.t("gui.audit.auto.path",
                                             path=str(self.session.auto_suggest_path)))
        self._auto_list.blockSignals(True)
        self._auto_list.clear()
        for index, item in enumerate(self._auto_items):
            label = (f"{item.get('rule', '')} · {item.get('field', '')} · "
                     f"{_short(item.get('alt', ''), 36)} → "
                     f"{_short(item.get('ref', ''), 36)}")
            entry = QListWidgetItem(label)
            entry.setData(Qt.ItemDataRole.UserRole, index)
            self._auto_list.addItem(entry)
        self._auto_list.blockSignals(False)
        if self._auto_items:
            self._auto_list.setCurrentRow(0)
            self._show_auto_detail(0)
        else:
            self._auto_detail.setPlainText(i18n.t("gui.audit.auto.empty"))

    def _show_auto_detail(self, row: int) -> None:
        if row < 0 or row >= len(self._auto_items):
            self._auto_detail.clear()
            return
        item = self._auto_items[row]
        paths = "\n".join(f"  - {path}" for path in item.get("paths", [])[:5])
        self._auto_detail.setPlainText(
            f"{item.get('card_text', '')}\n\n"
            f"rule: {item.get('rule', '')} · field: {item.get('field', '')}\n"
            f"alt: {item.get('alt', '')!r}\nref: {item.get('ref', '')!r}\n"
            f"p_fix: {item.get('p_fix', '')}\n"
            f"Pfade:\n{paths}")

    # --- filters / list ---------------------------------------------------
    def _fill_combo(self, combo: Combo, entries: list[tuple[str, str]]) -> None:
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for text, data in entries:
            combo.addItem(text, data)
        index = combo.findData(current) if current is not None else 0
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def _populate_filter_options(self) -> None:
        status_entries = [
            (i18n.t("gui.audit.filter.all"), "all"),
            (i18n.t("gui.audit.status.open"), "open"),
            (i18n.t("gui.audit.status.decided"), "decided"),
            (i18n.t("gui.audit.status.deferred"), "deferred"),
        ]
        sort_entries = [
            (i18n.t("gui.audit.sort.queue"), "queue"),
            (i18n.t("gui.audit.sort.p_fix_desc"), "p_fix_desc"),
            (i18n.t("gui.audit.sort.p_fix_asc"), "p_fix_asc"),
            (i18n.t("gui.audit.sort.uncertain"), "uncertain_first"),
        ]
        self._fill_combo(self._status_filter, status_entries)
        self._fill_combo(self._sort_filter, sort_entries)
        options = self.session.options() if self.session else {}
        rule_entries = [(i18n.t("gui.audit.filter.all"), "")]
        rule_entries += [(f"{rule} ({count})", rule)
                         for rule, count in options.get("rules", [])]
        self._fill_combo(self._rule_filter, rule_entries)
        field_entries = [(i18n.t("gui.audit.filter.all"), "")]
        field_entries += [(f"{field} ({count})", field)
                          for field, count in options.get("fields", [])]
        self._fill_combo(self._field_filter, field_entries)
        juror_entries = [(i18n.t(key), value) for value, key in _JUROR_FILTERS]
        counts = options.get("juror", {})
        juror_entries = [
            (f"{text} ({counts.get(value, 0)})" if value not in ("all",) else text,
             value)
            for text, value in juror_entries
        ]
        self._fill_combo(self._juror_filter, juror_entries)
        codepoint_entries = [(i18n.t("gui.audit.filter.all"), "")]
        codepoint_entries += [(f"{code} ({count})", code)
                              for code, count in options.get("codepoints", [])]
        self._fill_combo(self._codepoint_filter, codepoint_entries)

    def _filter_values(self) -> dict:
        return {
            "status": self._status_filter.currentData() or "all",
            "rule": self._rule_filter.currentData() or "",
            "field": self._field_filter.currentData() or "",
            "juror": self._juror_filter.currentData() or "all",
            "codepoint": self._codepoint_filter.currentData() or "",
            "search": self._search.text().strip(),
            "sort": self._sort_filter.currentData() or "queue",
        }

    def _reset_filters(self) -> None:
        for combo in (self._status_filter, self._rule_filter, self._field_filter,
                      self._juror_filter, self._codepoint_filter, self._sort_filter):
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self._search.blockSignals(True)
        self._search.clear()
        self._search.blockSignals(False)
        self._refresh_list()

    def _refresh_list(self) -> None:
        if self.session is None:
            self._filtered = []
            self._card_list.clear()
            return
        self._filtered = self.session.filtered(**self._filter_values())
        previous = self._current_id
        self._card_list.blockSignals(True)
        self._card_list.clear()
        for item in self._filtered:
            cid = item.get("candidate_id", "")
            state = self.session.status(cid)
            glyph = {"open": "○", "decided": "●", "deferred": "⏸"}.get(state, "•")
            p_fix = item.get("p_fix")
            p_text = f"{float(p_fix):.2f}" if isinstance(p_fix, (int, float)) else "–"
            label = (f"{glyph} {item.get('rule', '')} · {item.get('field', '')} · "
                     f"{_short(item.get('alt', ''), 34)} → "
                     f"{_short(item.get('ref', ''), 34)} · p={p_text}")
            entry = QListWidgetItem(label)
            entry.setData(Qt.ItemDataRole.UserRole, cid)
            if state != "open":
                entry.setToolTip(self.session.decision_for(cid))
            self._card_list.addItem(entry)
        self._card_list.blockSignals(False)
        self._list_count.setText(i18n.t("gui.audit.cards.count",
                                       shown=len(self._filtered),
                                       total=len(self.session.items)))
        ids = [item.get("candidate_id", "") for item in self._filtered]
        target = previous if previous in ids else ""
        if not target:
            target = next((cid for cid in ids
                           if self.session.status(cid) == "open"), "")
        if not target and ids:
            target = ids[0]
        if target:
            row = ids.index(target)
            self._card_list.setCurrentRow(row)
            self._current_id = target
        else:
            self._current_id = ""
        self._show_current_detail()

    def _on_current_changed(self, current: QListWidgetItem | None,
                            _previous: QListWidgetItem | None) -> None:
        if current is None:
            return
        self._current_id = str(current.data(Qt.ItemDataRole.UserRole) or "")
        self._show_current_detail()

    def _select_id(self, candidate_id: str) -> None:
        ids = [item.get("candidate_id", "") for item in self._filtered]
        if candidate_id not in ids:
            return
        self._card_list.blockSignals(True)
        self._card_list.setCurrentRow(ids.index(candidate_id))
        self._card_list.blockSignals(False)
        self._current_id = candidate_id
        self._show_current_detail()

    # --- detail -----------------------------------------------------------
    def current_item(self) -> dict | None:
        if self.session is None or not self._current_id:
            return None
        return self.session.by_id.get(self._current_id)

    def _show_current_detail(self) -> None:
        item = self.current_item()
        if self.session is None or item is None:
            self._detail_title.setText("")
            self._detail_pill.set_text("", "muted")
            self._detail_meta.setText(i18n.t("gui.audit.detail.empty"))
            self._detail_diff.setText("")
            self._detail_evidence.setText("")
            self._detail_juror.setText("")
            self.chosen_edit.clear()
            self.note_edit.clear()
            for button in (self.accept_button, self.keep_button,
                           self.allowlist_button, self.defer_button):
                button.setEnabled(False)
            return
        for button in (self.accept_button, self.keep_button,
                       self.allowlist_button, self.defer_button):
            button.setEnabled(True)
        cid = item.get("candidate_id", "")
        status_text, signal = _status_text(self.session, cid)
        self._detail_title.setText(
            f"{item.get('rule', '')} · {item.get('field', '')}")
        self._detail_pill.set_text(status_text, signal)
        self._detail_meta.setText(
            f"zone: {item.get('zone', '')} · candidate_id: {cid}\n"
            f"zone_reason: {item.get('reason', '')}")
        alt = str(item.get("alt", ""))
        ref = str(item.get("ref", ""))
        ratio = fuzzy_ratio(item)
        ratio_text = f"{ratio:.3f}" if ratio is not None else "–"
        diff_lines = [
            f"ALT: {alt}",
            f"REF: {ref}",
            f"ALT sichtbar: {visible_text(alt)}",
            f"REF sichtbar: {visible_text(ref)}",
            f"fuzzy_ratio: {ratio_text}",
        ]
        diff_lines.extend(codepoint_lines(item))
        self._detail_diff.setText("\n".join(diff_lines))

        context = item.get("context") or {}
        context_text = ", ".join(f"{key}={value}"
                                 for key, value in sorted(context.items())) or "–"
        paths = item.get("example_paths") or item.get("paths") or []
        path_lines = "\n".join(f"  - {path}" for path in paths[:3])
        affected = item.get("affected_count", len(item.get("paths") or []))
        self._detail_evidence.setText(
            f"alt_count: {item.get('alt_count', 0)} · "
            f"ref_count: {item.get('ref_count', 0)} · "
            f"affected_count: {affected}\n"
            f"path_supports: {item.get('path_supports', 'n/a')}\n"
            f"context: {context_text}\n"
            f"Beispielpfade:\n{path_lines}")

        juror = item.get("juror")
        if isinstance(juror, dict) and juror:
            p_fix = juror.get("p_fix")
            p_keep = juror.get("p_keep")
            if p_keep is None and isinstance(p_fix, (int, float)):
                p_keep = round(1.0 - float(p_fix), 4)
            raw = juror.get("raw") if isinstance(juror.get("raw"), dict) else {}
            model = juror.get("model") or raw.get("model") or "–"
            usage = juror.get("usage") if isinstance(juror.get("usage"), dict) else None
            lines = [
                f"decision: {juror.get('decision', '–')}",
                f"preferred: {juror.get('preferred', raw.get('preferred', '–'))}",
                f"p_fix: {p_fix} · p_keep: {p_keep} · "
                f"log_margin: {juror.get('log_margin', '–')}",
                f"probability_source: {juror.get('probability_source', '–')}",
                f"reason: {juror.get('reason', '–')}",
                f"model: {model}",
                f"error: {juror.get('error', '–')}",
            ]
            if usage:
                lines.append(
                    f"usage: prompt={usage.get('prompt_tokens', '–')}, "
                    f"completion={usage.get('completion_tokens', '–')}, "
                    f"total={usage.get('total_tokens', '–')}")
            self._detail_juror.setText("\n".join(lines))
        else:
            self._detail_juror.setText("–")

        record = self.session.record_for(cid)
        if record is not None:
            chosen = str(record.get("chosen_value", "") or "")
            note = str(record.get("note", "") or "")
        else:
            chosen = ref
            note = ""
        self._chosen_prefill = chosen
        self.chosen_edit.setText(chosen)
        self.note_edit.setText(note)
        self._detail_diff.setFont(theme.app_fonts(QApplication.instance())["mono"])

    # --- progress / connection -------------------------------------------
    def _update_progress(self) -> None:
        if self.session is None:
            self._progress_bar.setRange(0, 1)
            self._progress_bar.setValue(0)
            self._progress_label.setText("")
            self._counts_label.setText("")
            return
        counts = self.session.counts()
        total = max(1, counts["total"])
        self._progress_bar.setRange(0, total)
        self._progress_bar.setValue(counts["decided"])
        self._progress_label.setText(i18n.t(
            "gui.audit.progress", decided=counts["decided"], total=counts["total"]))
        self._counts_label.setText(i18n.t(
            "gui.audit.counts", accept_fix=counts["accept_fix"],
            reject_keep=counts["reject_keep"],
            allowlist_add=counts["allowlist_add"],
            defer_review=counts["defer_review"], open=counts["open"]))

    def _update_connection_label(self) -> None:
        try:
            rules = load_rules()
        except (OSError, ValueError):
            self._connection_label.setText("")
            return
        cfg = rules.get("juror", {})
        endpoint = cfg.get("endpoint") or cfg.get("base_url") or "–"
        self._connection_label.setText(i18n.t(
            "gui.audit.connection",
            endpoint=endpoint, model=cfg.get("model", "–"),
            key_env=cfg.get("api_key_env", "–")))

    # --- actions ----------------------------------------------------------
    @staticmethod
    def _chosen_value_for(decision: str, item: dict, text: str, prefill: str) -> str:
        if text != prefill:
            return text
        if decision in ("allowlist_add", "reject_keep"):
            return str(item.get("alt", ""))
        return str(item.get("ref", ""))

    def decide_current(self, decision: str, scope: str = "once") -> dict | None:
        """Record one decision for the selected card and move on to open cards."""
        if self.session is None or not self._current_id:
            return None
        chosen_text = self.chosen_edit.text()
        prefill = self._chosen_prefill
        note = self.note_edit.text().strip()
        if not self._apply_output_paths():
            return None
        item = self.session.by_id.get(self._current_id)
        if item is None:
            return None
        chosen = self._chosen_value_for(decision, item, chosen_text, prefill)
        try:
            row = self.session.record(self._current_id, decision,
                                      chosen_value=chosen, note=note, scope=scope)
        except (OSError, ValueError, KeyError) as exc:
            self._set_error(str(exc))
            return None
        self._clear_error()
        previous = self._current_id
        self._refresh_list()
        self._update_progress()
        self._select_next_open(previous)
        return row

    def _select_next_open(self, previous_id: str) -> None:
        if self.session is None or not self._filtered:
            return
        ids = [item.get("candidate_id", "") for item in self._filtered]
        start = ids.index(previous_id) if previous_id in ids else -1
        if start >= 0:
            ordered = ids[start + 1:] + ids[:start]
        else:
            ordered = ids
        target = next((cid for cid in ordered
                       if self.session.status(cid) == "open"), None)
        if target:
            self._select_id(target)

    def jump_to_next_open(self) -> None:
        """Select the next open card after the current position (wraps)."""
        if self.session is None or not self._filtered:
            return
        ids = [item.get("candidate_id", "") for item in self._filtered]
        start = ids.index(self._current_id) if self._current_id in ids else -1
        ordered = ids[start + 1:] + ids[:start + 1]
        target = next((cid for cid in ordered
                       if self.session.status(cid) == "open"), None)
        if target:
            self._select_id(target)

    def _prompt_allowlist_scope(self) -> None:
        labels = [i18n.t(key) for _value, key in _SCOPE_KEYS]
        chosen, ok = QInputDialog.getItem(
            self, i18n.t("gui.audit.scope.title"),
            i18n.t("gui.audit.scope.prompt"), labels, 0, False)
        if not ok:
            return
        values = dict(zip(labels, (value for value, _key in _SCOPE_KEYS)))
        scope = values.get(chosen)
        if scope:
            self.decide_current("allowlist_add", scope=scope)

    def undo_last(self) -> dict | None:
        if self.session is None:
            return None
        row = self.session.undo()
        if row is None:
            return None
        self._refresh_list()
        self._update_progress()
        self._select_id(str(row.get("candidate_id", "")))
        return row

    def step(self, delta: int) -> None:
        count = self._card_list.count()
        if count == 0:
            return
        row = self._card_list.currentRow()
        self._card_list.setCurrentRow(max(0, min(count - 1, row + delta)))

    def calibration_text(self) -> str:
        if self.session is None:
            return ""
        return format_calibration(self.session.calibration())

    def show_calibration_dialog(self) -> None:
        if self.session is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(i18n.t("gui.audit.calibration.title"))
        layout = QVBoxLayout(dialog)
        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setPlainText(self.calibration_text())
        layout.addWidget(box, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(
            i18n.t("gui.button.close"))
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()

    # --- view / keyboard --------------------------------------------------
    def signature(self) -> tuple:
        return (self._queue_edit.text().strip(),
                self._feedback_edit.text().strip(),
                self._proposal_edit.text().strip(),
                self._current_id)

    def _on_view_changed(self, _index: int) -> None:
        mode = self._view_switch.currentData()
        self._stack.setCurrentIndex(1 if mode == "auto" else 0)
        if mode == "auto":
            self.load_auto_suggest()

    def _handle_shortcut_key(self, event) -> bool:
        if self._view_switch.currentData() != "review":
            return False
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier
                                | Qt.KeyboardModifier.AltModifier
                                | Qt.KeyboardModifier.MetaModifier):
            return False
        key = event.key()
        if key == Qt.Key.Key_A:
            self.decide_current("accept_fix")
        elif key == Qt.Key.Key_K:
            self.decide_current("reject_keep")
        elif key == Qt.Key.Key_W:
            self._prompt_allowlist_scope()
        elif key == Qt.Key.Key_S:
            self.decide_current("defer_review")
        elif key == Qt.Key.Key_Z:
            self.undo_last()
        elif key == Qt.Key.Key_Up:
            self.step(-1)
        elif key == Qt.Key.Key_Down:
            self.step(1)
        else:
            return False
        return True

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if not self._handle_shortcut_key(event):
            super().keyPressEvent(event)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if (watched is self._card_list
                and event.type() == QEvent.Type.KeyPress
                and self._handle_shortcut_key(event)):
            return True
        return super().eventFilter(watched, event)

    # --- language ---------------------------------------------------------
    def retranslate(self) -> None:
        self._title.setText(i18n.t("gui.tab.audit"))
        self._title.setFont(theme.app_fonts(QApplication.instance())["title"])
        self._view_switch.setItemText(0, i18n.t("gui.audit.view.review"))
        self._view_switch.setItemText(1, i18n.t("gui.audit.view.auto"))
        for widget, key, kind in self._translations:
            text = i18n.t(key)
            if kind == "label":
                widget.setText(text)
            else:
                widget.setText(text)
        self._queue_edit.setPlaceholderText(i18n.t("gui.audit.queue.placeholder"))
        self._search.setPlaceholderText(i18n.t("gui.audit.search.placeholder"))
        self.chosen_edit.setPlaceholderText(i18n.t("gui.audit.detail.chosen.placeholder"))
        self.note_edit.setPlaceholderText(i18n.t("gui.audit.detail.note.placeholder"))
        self._populate_filter_options()
        self._refresh_list()
        self._update_progress()
        self._update_connection_label()
        if self.session is not None:
            self._auto_path_label.setText(i18n.t(
                "gui.audit.auto.path", path=str(self.session.auto_suggest_path)))


__all__ = ["AuditReviewPage", "codepoint_lines", "fuzzy_ratio", "visible_text"]
