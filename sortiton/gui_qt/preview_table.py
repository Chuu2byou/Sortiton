"""The full preview table: every planned change as a searchable, sortable row.

The main window embeds :class:`PreviewTable`; the three building blocks stay
usable on their own: :class:`PlanTableModel` holds the rows,
:class:`PlanFilterModel` searches and filters them, :class:`PreviewTable`
bundles search field, step filter, counter, table and the detail view of the
selected row.
"""

from __future__ import annotations

import html

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QTableView, QTextEdit, QVBoxLayout, QWidget,
)

from .. import i18n, palette
from ..plan_rows import PlanRow
from .theme import control_height, px
from .widgets import Combo

_SEARCH_DELAY_MS = 150


class PlanTableModel(QAbstractTableModel):
    """All plan rows of one preview as the columns step, file, field, old, new."""

    COLUMNS = ("step", "file", "field", "old", "new")

    def __init__(self, theme: str = "light", parent=None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._rows: list[PlanRow] = []
        self._step_order: dict[str, int] = {}

    def set_rows(self, rows: list[PlanRow]) -> None:
        """Replace every row and rebuild the step order used for sorting."""
        self.beginResetModel()
        self._rows = list(rows)
        self._step_order = {}
        for row in self._rows:
            self._step_order.setdefault(row.step, len(self._step_order))
        self.endResetModel()

    def row_at(self, row: int) -> PlanRow:
        """The :class:`PlanRow` behind one table row."""
        return self._rows[row]

    def set_theme(self, theme: str) -> None:
        """Re-deliver the coloured cells after the palette changed."""
        self._theme = theme
        self._refresh_cells()

    def retranslate(self) -> None:
        """Refresh the translated titles and cells after a language switch."""
        self._refresh_cells()
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0,
                                    len(self.COLUMNS) - 1)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 (Qt naming)
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 (Qt naming)
        return len(self.COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation,  # noqa: N802 (Qt naming)
                   role: int = Qt.ItemDataRole.DisplayRole) -> object | None:
        if orientation != Qt.Orientation.Horizontal or role != Qt.ItemDataRole.DisplayRole:
            return None
        return i18n.t("gui.preview.column." + self.COLUMNS[section])

    def data(self, index: QModelIndex,  # noqa: N802 (Qt naming)
             role: int = Qt.ItemDataRole.DisplayRole) -> object | None:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        row = self._rows[index.row()]
        column = self.COLUMNS[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return self._text(row, column)
        if role == Qt.ItemDataRole.UserRole:
            return self._sort_key(row, column)
        if role == Qt.ItemDataRole.ToolTipRole:
            return self._tooltip(row, column)
        if role == Qt.ItemDataRole.ForegroundRole and column == "new":
            return QColor(palette.colours(self._theme)["GREEN"])
        return None

    def _text(self, row: PlanRow, column: str) -> str:
        if column == "step":
            return i18n.t("gui.step." + row.step)
        if column == "field":
            return i18n.t("gui.field." + row.field)
        if column == "file":
            return row.path
        if column == "old":
            return row.old
        return row.new

    def _sort_key(self, row: PlanRow, column: str) -> int | str:
        """Steps sort in the order of their first appearance, the rest as text."""
        if column == "step":
            return self._step_order.get(row.step, len(self._step_order))
        return self._text(row, column)

    def _tooltip(self, row: PlanRow, column: str) -> str:
        lines = [self._text(row, column)]
        if row.keep:
            lines.append(i18n.t("gui.preview.keep", path=row.keep))
        return "\n".join(lines)

    def _refresh_cells(self) -> None:
        """Re-deliver every cell after colours or translations changed."""
        if self._rows:
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(len(self._rows) - 1, len(self.COLUMNS) - 1))


class PlanFilterModel(QSortFilterProxyModel):
    """Case-insensitive search and step filter above :class:`PlanTableModel`."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSortRole(Qt.ItemDataRole.UserRole)
        self._search = ""
        self._step: str | None = None

    @property
    def active(self) -> bool:
        """Whether the search or the step filter restricts the rows."""
        return bool(self._search) or self._step is not None

    def _begin_filter_change(self) -> None:
        """Start a batched filter change (Qt 6.10+); older Qt invalidates at once."""
        begin = getattr(self, "beginFilterChange", None)
        if callable(begin):
            begin()

    def _end_filter_change(self) -> None:
        """Finish a filter change, falling back to ``invalidateFilter`` on Qt 6.8."""
        end = getattr(self, "endFilterChange", None)
        if callable(end):
            end()
        else:
            self.invalidateFilter()

    def set_search(self, text: str) -> None:
        """Filter for a case-insensitive substring in path, old or new."""
        text = text.casefold()
        if text == self._search:
            return
        self._begin_filter_change()
        self._search = text
        self._end_filter_change()

    def set_step(self, step: str | None) -> None:
        """Show only one step (``None`` shows every step)."""
        if step == self._step:
            return
        self._begin_filter_change()
        self._step = step
        self._end_filter_change()

    def filterAcceptsRow(self, source_row: int,  # noqa: N802 (Qt naming)
                         source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        if not isinstance(model, PlanTableModel) or not 0 <= source_row < model.rowCount():
            return True
        row = model.row_at(source_row)
        if self._step is not None and row.step != self._step:
            return False
        if self._search:
            haystack = f"{row.path}\n{row.old}\n{row.new}".casefold()
            if self._search not in haystack:
                return False
        return True


class PreviewTable(QWidget):
    """Search, step filter, counter, table and detail view of all planned changes."""

    def __init__(self, theme: str = "light", parent=None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._rows: list[PlanRow] = []
        self._total = 0

        self._table_model = PlanTableModel(theme, self)
        self._filter_model = PlanFilterModel(self)
        self._filter_model.setSourceModel(self._table_model)
        for signal in (self._filter_model.modelReset, self._filter_model.layoutChanged,
                       self._filter_model.rowsInserted, self._filter_model.rowsRemoved):
            signal.connect(self._update_counter)

        self._search = QLineEdit()
        self._search.setPlaceholderText(i18n.t("gui.preview.search"))
        self._search.setFixedHeight(control_height())
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(_SEARCH_DELAY_MS)
        self._search_timer.timeout.connect(self._apply_search)
        self._search.textChanged.connect(self._start_search)

        self._filter = Combo()
        self._filter.setFixedHeight(control_height())
        self._filter.currentIndexChanged.connect(self._apply_step_filter)

        self._counter = QLabel("")
        self._counter.setObjectName("Muted")

        self._table = QTableView()
        self._table.setModel(self._filter_model)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        self._table.setSortingEnabled(True)
        # The header stays clickable, but a fresh preview keeps the order of
        # the plan events instead of the header's default sort indicator.
        self._table.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self._table.setWordWrap(False)
        self._table.verticalHeader().setVisible(False)
        self._table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        header = self._table.horizontalHeader()
        for column, mode in enumerate((QHeaderView.ResizeMode.Fixed,
                                       QHeaderView.ResizeMode.Stretch,
                                       QHeaderView.ResizeMode.Fixed,
                                       QHeaderView.ResizeMode.Stretch,
                                       QHeaderView.ResizeMode.Stretch)):
            header.setSectionResizeMode(column, mode)
        header.resizeSection(0, px(110))
        header.resizeSection(2, px(120))

        self._details = QTextEdit()
        self._details.setObjectName("Details")
        self._details.setReadOnly(True)
        self._details.setTabChangesFocus(True)
        self._details.document().setDocumentMargin(0)
        self._details.setPlaceholderText(i18n.t("gui.preview.detail.hint"))
        self._details.setFixedHeight(px(124))
        self._details.setVisible(False)
        selection = self._table.selectionModel()
        selection.currentChanged.connect(self._update_details)
        selection.selectionChanged.connect(self._update_details)
        self._filter_model.modelReset.connect(self._update_details)

        self._copy = QShortcut(QKeySequence.StandardKey.Copy, self._table)
        # Widget scope: Ctrl+C must stay usable in the other inputs of the window.
        self._copy.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._copy.activated.connect(self._copy_selection)
        self._update_copy_tooltip()

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(px(6))
        controls.addWidget(self._search, 1)
        controls.addWidget(self._filter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(px(6))
        layout.addLayout(controls)
        layout.addWidget(self._counter)
        layout.addWidget(self._table, 1)
        layout.addWidget(self._details)
        self._update_details()

    def set_rows(self, rows: list[PlanRow], total: int = 0) -> None:
        """Show new rows; ``total`` is the real count including dropped rows."""
        self._rows = list(rows)
        self._total = total if total else len(self._rows)
        self._table_model.set_rows(self._rows)
        self._fill_step_filter()
        self._update_counter()

    def clear(self) -> None:
        """Drop all rows and reset search and step filter."""
        self._search.blockSignals(True)
        self._search.clear()
        self._search.blockSignals(False)
        self._search_timer.stop()
        self._filter_model.set_search("")
        self.set_rows([], 0)

    def set_theme(self, theme: str) -> None:
        """Re-colour the table and the detail view after the palette changed."""
        self._theme = theme
        self._table_model.set_theme(theme)
        self._update_details()

    def retranslate(self) -> None:
        """Refresh every translated text after a language switch."""
        self._table_model.retranslate()
        self._search.setPlaceholderText(i18n.t("gui.preview.search"))
        for index in range(self._filter.count()):
            data = self._filter.itemData(index)
            key = "gui.preview.filter.all" if data is None else "gui.step." + str(data)
            self._filter.setItemText(index, i18n.t(key))
        self._update_copy_tooltip()
        self._update_counter()
        self._details.setPlaceholderText(i18n.t("gui.preview.detail.hint"))
        self._update_details()

    def selected_text(self) -> str:
        """Selected rows, tab separated, with the column titles first."""
        selection = self._table.selectionModel()
        if selection is None or not selection.hasSelection():
            return ""
        rows = sorted({index.row() for index in selection.selectedRows()})
        titles = [self._filter_model.headerData(column, Qt.Orientation.Horizontal)
                  for column in range(len(PlanTableModel.COLUMNS))]
        lines = ["\t".join(str(title) for title in titles)]
        for row in rows:
            cells = [self._filter_model.index(row, column).data(Qt.ItemDataRole.DisplayRole)
                     for column in range(len(PlanTableModel.COLUMNS))]
            lines.append("\t".join(str(cell) for cell in cells))
        return "\n".join(lines)

    def _current_index(self) -> QModelIndex:
        """The row whose details belong below the table: current or first."""
        selection = self._table.selectionModel()
        if selection is None:
            return QModelIndex()
        current = self._table.currentIndex()
        if current.isValid() and selection.isSelected(current):
            return current
        rows = selection.selectedRows()
        return rows[0] if rows else QModelIndex()

    def _update_details(self, *_args) -> None:
        """Show the complete values of the selected row below the table."""
        self._details.setVisible(bool(self._rows))
        index = self._current_index()
        if not index.isValid():
            self._details.clear()
            return
        values = [
            str(self._filter_model.index(index.row(), column)
                .data(Qt.ItemDataRole.DisplayRole) or "")
            for column in range(len(PlanTableModel.COLUMNS))
        ]
        step, path, field_name, old, new = values
        c = palette.colours(self._theme)
        empty = i18n.t("gui.preview.details.empty_value")
        lines = [
            self._detail_row(step, field_name, c),
            self._detail_line("gui.preview.detail.file", "path", path, c),
            self._detail_line("gui.preview.detail.old", "value", old or empty, c),
            self._detail_line("gui.preview.detail.new", "value", new or empty, c,
                              value_colour=c["GREEN"]),
        ]
        source = self._filter_model.mapToSource(index)
        plan_row = self._table_model.row_at(source.row())
        if plan_row.keep:
            lines.append(self._detail_line("gui.preview.keep", "path",
                                           plan_row.keep, c))
        self._details.setHtml('<p style="margin:0;">' + "<br>".join(lines) + "</p>")

    @staticmethod
    def _detail_row(step: str, field_name: str, c: dict[str, str]) -> str:
        """The step/field line: coloured step, quiet dot, bold field."""
        before, _, rest = i18n.t("gui.preview.detail.row").partition("{step}")
        between, _, after = rest.partition("{field}")
        return (
            f'{html.escape(before)}'
            f'<span style="color:{c["ACCENT"]}; font-weight:bold;">'
            f'{html.escape(step)}</span>'
            f'<span style="color:{c["TEXT_FAINT"]};">{html.escape(between)}</span>'
            f'<span style="font-weight:bold;">{html.escape(field_name)}</span>'
            f'{html.escape(after)}'
        )

    @staticmethod
    def _detail_line(key: str, name: str, value: str,
                     c: dict[str, str], value_colour: str | None = None) -> str:
        """One labelled detail line with a muted label and an escaped value."""
        prefix, _, suffix = i18n.t(key).partition("{" + name + "}")
        value = html.escape(value).replace("\n", "<br>")
        if value_colour:
            value = f'<span style="color:{value_colour};">{value}</span>'
        return (f'<span style="color:{c["TEXT_MUTED"]};">{html.escape(prefix)}</span>'
                f'{value}{html.escape(suffix)}')

    def _start_search(self, *_args) -> None:
        """Restart the debounce timer of the search field."""
        self._search_timer.start()

    def _apply_search(self) -> None:
        """Forward the search text to the filter model."""
        self._filter_model.set_search(self._search.text())

    def _apply_step_filter(self, *_args) -> None:
        """Forward the combo selection to the filter model."""
        self._filter_model.set_step(self._filter.currentData())

    def _fill_step_filter(self) -> None:
        """Rebuild the step combo, keeping the step if it is still present."""
        current = self._filter.currentData()
        self._filter.blockSignals(True)
        self._filter.clear()
        self._filter.addItem(i18n.t("gui.preview.filter.all"), None)
        steps: list[str] = []
        for row in self._rows:
            if row.step not in steps:
                steps.append(row.step)
        for step in steps:
            self._filter.addItem(i18n.t("gui.step." + step), step)
        index = self._filter.findData(current)
        self._filter.setCurrentIndex(index if index >= 0 else 0)
        self._filter.blockSignals(False)
        self._apply_step_filter()

    def _update_counter(self) -> None:
        """Show the change count, adjusted for the active filter."""
        if not self._rows:
            self._counter.setText("")
            return
        if self._filter_model.active:
            shown = self._filter_model.rowCount()
            text = i18n.t("gui.preview.filtered", shown=i18n.format_number(shown),
                          total=i18n.format_number(self._total))
        else:
            text = i18n.t_count("gui.preview.details.count", self._total)
        if self._total > len(self._rows):
            text += " " + i18n.t("gui.preview.details.truncated",
                                 shown=i18n.format_number(len(self._rows)),
                                 total=i18n.format_number(self._total))
        self._counter.setText(text)

    def _update_copy_tooltip(self) -> None:
        """Explain the copy shortcut on the table itself."""
        shortcut = QKeySequence(QKeySequence.StandardKey.Copy).toString(
            QKeySequence.SequenceFormat.NativeText)
        self._table.setToolTip(i18n.t("gui.preview.copy_rows", shortcut=shortcut))

    def _copy_selection(self) -> None:
        """Put the selected rows into the clipboard."""
        text = self.selected_text()
        if text:
            QGuiApplication.clipboard().setText(text)
