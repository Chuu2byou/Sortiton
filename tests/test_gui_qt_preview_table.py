"""Qt preview table: model, filters, counter and copy support.

Runs headless with the offscreen platform plugin; skipped when PySide6 is not
installed.
"""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SORTITON_NO_WINDOW_STATE", "1")

pytest.importorskip("PySide6")

from PySide6.QtCore import QItemSelectionModel, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence  # noqa: E402

from sortiton import i18n, palette  # noqa: E402
from sortiton.gui_qt.preview_table import (  # noqa: E402
    PlanFilterModel, PlanTableModel, PreviewTable)
from sortiton.plan_rows import PlanRow  # noqa: E402
from test_gui_qt import qt_app  # noqa: F401  # pylint: disable=unused-import


@pytest.fixture(autouse=True)
def _english():
    """Start and leave every test in English; retranslate tests switch inside."""
    i18n.set_language("en")
    yield
    i18n.set_language("en")


def _rows() -> list[PlanRow]:
    """One preview's rows; the step order is deliberately not alphabetical."""
    return [
        PlanRow("rename", "folder/b.mp3", "file", "folder/b.mp3", "New/b.mp3", ""),
        PlanRow("tags", "folder/a.mp3", "artist", "Old Artist", "New Artist", ""),
        PlanRow("tags", "folder/c.mp3", "title", "Old Title", "New Title", ""),
        PlanRow("dedupe", "folder/d.mp3", "file", "folder/d.mp3",
                ".duplicates/d.mp3", "folder/keeper.mp3"),
    ]


def _select_row(table: PreviewTable, row: int) -> None:
    flags = QItemSelectionModel.SelectionFlag
    selection = table._table.selectionModel()
    selection.select(table._filter_model.index(row, 0),
                     flags.Select | flags.Rows)


def test_row_and_column_counts(qt_app):
    model = PlanTableModel()
    model.set_rows(_rows())
    assert model.rowCount() == 4
    assert model.columnCount() == len(PlanTableModel.COLUMNS) == 5
    assert model.row_at(2).field == "title"


def test_display_texts(qt_app):
    model = PlanTableModel()
    model.set_rows(_rows())
    assert model.index(0, 0).data(Qt.ItemDataRole.DisplayRole) == i18n.t("gui.step.rename")
    assert model.index(1, 0).data(Qt.ItemDataRole.DisplayRole) == i18n.t("gui.step.tags")
    assert model.index(1, 1).data(Qt.ItemDataRole.DisplayRole) == "folder/a.mp3"
    assert model.index(1, 2).data(Qt.ItemDataRole.DisplayRole) == i18n.t("gui.field.artist")
    assert model.index(1, 3).data(Qt.ItemDataRole.DisplayRole) == "Old Artist"
    assert model.index(1, 4).data(Qt.ItemDataRole.DisplayRole) == "New Artist"


def test_column_titles(qt_app):
    model = PlanTableModel()
    for column, name in enumerate(PlanTableModel.COLUMNS):
        assert (model.headerData(column, Qt.Orientation.Horizontal)
                == i18n.t("gui.preview.column." + name))
    assert model.headerData(0, Qt.Orientation.Vertical) is None


def test_tooltip_shows_full_text_and_keep(qt_app):
    model = PlanTableModel()
    model.set_rows(_rows())
    kept = model.index(3, 0).data(Qt.ItemDataRole.ToolTipRole)
    assert kept.startswith(i18n.t("gui.step.dedupe"))
    assert i18n.t("gui.preview.keep", path="folder/keeper.mp3") in kept
    assert model.index(1, 4).data(Qt.ItemDataRole.ToolTipRole) == "New Artist"


def test_new_column_is_green(qt_app):
    model = PlanTableModel("dark")
    model.set_rows(_rows())
    assert (model.index(0, 4).data(Qt.ItemDataRole.ForegroundRole)
            == QColor(palette.colours("dark")["GREEN"]))
    assert model.index(0, 3).data(Qt.ItemDataRole.ForegroundRole) is None
    model.set_theme("light")
    assert (model.index(0, 4).data(Qt.ItemDataRole.ForegroundRole)
            == QColor(palette.colours("light")["GREEN"]))


def test_sort_follows_step_order(qt_app):
    model = PlanTableModel()
    model.set_rows(_rows())
    assert model.index(0, 0).data(Qt.ItemDataRole.UserRole) == 0
    assert model.index(1, 0).data(Qt.ItemDataRole.UserRole) == 1
    proxy = PlanFilterModel()
    proxy.setSourceModel(model)
    proxy.sort(0, Qt.SortOrder.AscendingOrder)
    texts = [proxy.index(row, 0).data(Qt.ItemDataRole.DisplayRole)
             for row in range(proxy.rowCount())]
    assert texts == [i18n.t("gui.step.rename"), i18n.t("gui.step.tags"),
                     i18n.t("gui.step.tags"), i18n.t("gui.step.dedupe")]


def test_other_columns_sort_as_text(qt_app):
    model = PlanTableModel()
    model.set_rows(_rows())
    proxy = PlanFilterModel()
    proxy.setSourceModel(model)
    proxy.sort(1, Qt.SortOrder.AscendingOrder)
    paths = [proxy.index(row, 1).data(Qt.ItemDataRole.DisplayRole)
             for row in range(proxy.rowCount())]
    assert paths == sorted(paths)


def test_search_filter(qt_app):
    model = PlanTableModel()
    model.set_rows(_rows())
    proxy = PlanFilterModel()
    proxy.setSourceModel(model)
    proxy.set_search("NEW")  # case-insensitive, matches path/old/new
    assert proxy.rowCount() == 3
    proxy.set_search("keeper")  # the keep column is not searched
    assert proxy.rowCount() == 0
    proxy.set_search("")
    assert proxy.rowCount() == 4


def test_step_filter(qt_app):
    model = PlanTableModel()
    model.set_rows(_rows())
    proxy = PlanFilterModel()
    proxy.setSourceModel(model)
    proxy.set_step("tags")
    assert proxy.rowCount() == 2
    proxy.set_step(None)
    assert proxy.rowCount() == 4
    proxy.set_step("tags")
    proxy.set_search("b.mp3")  # only the rename row carries b.mp3
    assert proxy.rowCount() == 0


def test_widget_counter_states(qt_app):
    table = PreviewTable()
    assert table._counter.text() == ""
    table.set_rows(_rows())
    assert table._counter.text() == i18n.t_count("gui.preview.details.count", 4)
    table._filter.setCurrentIndex(1)  # first step in the combo: "rename"
    assert table._counter.text() == i18n.t("gui.preview.filtered",
                                           shown=i18n.format_number(1),
                                           total=i18n.format_number(4))
    table._filter.setCurrentIndex(0)
    assert table._counter.text() == i18n.t_count("gui.preview.details.count", 4)


def test_widget_counter_with_search(qt_app):
    table = PreviewTable()
    table.set_rows(_rows())
    table._search.setText("keeper")  # keep column is not searched: no match
    table._apply_search()
    assert table._counter.text() == i18n.t("gui.preview.filtered",
                                           shown=i18n.format_number(0),
                                           total=i18n.format_number(4))


def test_widget_counter_truncation(qt_app):
    table = PreviewTable()
    table.set_rows(_rows(), 9)
    truncated = (i18n.t("gui.preview.details.truncated", shown=i18n.format_number(4),
                        total=i18n.format_number(9)))
    assert table._counter.text() == i18n.t_count("gui.preview.details.count", 9) + " " + truncated
    table._filter.setCurrentIndex(2)  # "tags" -> 2 of 9 shown, still truncated
    assert table._counter.text() == (i18n.t("gui.preview.filtered",
                                            shown=i18n.format_number(2),
                                            total=i18n.format_number(9))
                                     + " " + truncated)


def test_selected_text(qt_app):
    table = PreviewTable()
    table.set_rows(_rows())
    assert table.selected_text() == ""
    _select_row(table, 0)
    lines = table.selected_text().split("\n")
    assert len(lines) == 2
    assert lines[0] == "\t".join(i18n.t("gui.preview.column." + name)
                                 for name in PlanTableModel.COLUMNS)
    assert lines[1].startswith(i18n.t("gui.step.rename") + "\t")
    assert "New/b.mp3" in lines[1]


def test_details_show_full_values_of_selected_row(qt_app):
    table = PreviewTable()
    table.set_rows(_rows())
    assert table._details.isVisibleTo(table)
    assert table._details.toPlainText() == ""
    assert table._details.placeholderText() == i18n.t("gui.preview.detail.hint")
    _select_row(table, 1)
    assert table._details.isVisibleTo(table)
    details = table._details.toPlainText()
    assert i18n.t("gui.preview.detail.row", step=i18n.t("gui.step.tags"),
                  field=i18n.t("gui.field.artist")) in details
    assert i18n.t("gui.preview.detail.file", path="folder/a.mp3") in details
    assert i18n.t("gui.preview.detail.old", value="Old Artist") in details
    assert i18n.t("gui.preview.detail.new", value="New Artist") in details
    table.clear()
    assert not table._details.isVisibleTo(table)


def test_details_include_kept_file_and_survive_retranslate(qt_app):
    table = PreviewTable()
    table.set_rows(_rows())
    flags = QItemSelectionModel.SelectionFlag
    selection = table._table.selectionModel()
    selection.setCurrentIndex(table._filter_model.index(3, 0),
                              flags.Select | flags.Rows)
    assert i18n.t("gui.preview.keep",
                  path="folder/keeper.mp3") in table._details.toPlainText()
    i18n.set_language("de")
    table.retranslate()
    details = table._details.toPlainText()
    assert i18n.t("gui.preview.detail.file", path="folder/d.mp3") in details
    assert table._details.placeholderText() == i18n.t("gui.preview.detail.hint")


def test_details_clear_when_filter_hides_the_selected_row(qt_app):
    table = PreviewTable()
    table.set_rows(_rows())
    _select_row(table, 1)
    assert "Old Artist" in table._details.toPlainText()
    table._search.setText("b.mp3")  # only the rename row remains
    table._apply_search()
    assert table._filter_model.rowCount() == 1
    assert table._details.toPlainText() == ""


def test_details_colours_step_labels_and_new_value(qt_app):
    """The detail box uses theme colours to separate step from content."""
    table = PreviewTable("dark")
    table.set_theme("dark")
    table.set_rows(_rows())
    _select_row(table, 1)
    dark = palette.colours("dark")
    markup = table._details.toHtml().lower()
    assert dark["ACCENT"].lower() in markup
    assert dark["GREEN"].lower() in markup
    assert dark["TEXT_MUTED"].lower() in markup
    table.set_theme("light")
    light = palette.colours("light")
    markup = table._details.toHtml().lower()
    assert light["ACCENT"].lower() in markup
    assert light["GREEN"].lower() in markup
    assert dark["ACCENT"].lower() not in markup


def test_copy_shortcut_fills_clipboard(qt_app):
    table = PreviewTable()
    table.set_rows(_rows())
    clipboard = QGuiApplication.clipboard()
    clipboard.setText("")
    _select_row(table, 1)
    assert table._copy.key() == QKeySequence(QKeySequence.StandardKey.Copy)
    table._copy.activated.emit()
    assert clipboard.text() == table.selected_text()
    assert "New Artist" in clipboard.text()


def test_search_is_debounced(qt_app):
    table = PreviewTable()
    table.set_rows(_rows())
    assert table._search_timer.interval() == 150
    assert table._search_timer.isSingleShot()
    table._search.setText("keeper")
    assert table._filter_model.rowCount() == 4  # the debounce has not fired yet
    table._search_timer.timeout.emit()
    assert table._filter_model.rowCount() == 0


def test_retranslate_switches_titles(qt_app):
    table = PreviewTable()
    table.set_rows(_rows())
    titles_en = [table._table_model.headerData(column, Qt.Orientation.Horizontal)
                 for column in range(len(PlanTableModel.COLUMNS))]
    i18n.set_language("de")
    try:
        table.retranslate()
        titles_de = [table._table_model.headerData(column, Qt.Orientation.Horizontal)
                     for column in range(len(PlanTableModel.COLUMNS))]
        assert titles_de == [i18n.t("gui.preview.column." + name)
                             for name in PlanTableModel.COLUMNS]
        assert titles_de != titles_en and titles_de[0] == "Schritt"
        assert table._table_model.index(1, 2).data(Qt.ItemDataRole.DisplayRole) \
            == i18n.t("gui.field.artist")
        assert table._search.placeholderText() == i18n.t("gui.preview.search")
        assert table._filter.itemText(0) == i18n.t("gui.preview.filter.all")
        assert table._filter.itemText(1) == i18n.t("gui.step.rename")
        assert table._counter.text() == i18n.t_count("gui.preview.details.count", 4)
    finally:
        i18n.set_language("en")


def test_ten_thousand_rows_stay_fast_and_small(qt_app):
    rows = [PlanRow("tags", f"folder/track {index:05}.mp3", "artist",
                    f"Old Artist {index}", f"New Artist {index}", "")
            for index in range(10_000)]
    table = PreviewTable()
    start = time.perf_counter()
    table.set_rows(rows)
    table._search.setText("track 00042")
    table._apply_search()  # without the debounce wait: only filter time counts
    elapsed = time.perf_counter() - start
    assert table._filter_model.rowCount() == 1
    assert elapsed < 3.0
    assert table._table.minimumSizeHint().height() < 200


def test_hundred_thousand_rows_do_not_grow(qt_app):
    rows = [PlanRow("sort", f"folder/{index}.mp3", "file", f"folder/{index}.mp3",
                    f"Artist {index}/Album {index}/track {index}.mp3", "")
            for index in range(100_000)]
    table = PreviewTable()
    table.set_rows(rows)
    assert table._filter_model.rowCount() == 100_000
    assert table._table.minimumSizeHint().height() < 200


def test_filter_falls_back_to_invalidate_filter_on_qt_68(qt_app, monkeypatch):
    """Without begin/endFilterChange (Qt 6.8), filters call invalidateFilter."""
    model = PlanTableModel()
    model.set_rows(_rows())
    proxy = PlanFilterModel()
    proxy.setSourceModel(model)
    monkeypatch.setattr(PlanFilterModel, "beginFilterChange", None, raising=False)
    monkeypatch.setattr(PlanFilterModel, "endFilterChange", None, raising=False)
    invalidated: list[bool] = []
    original = proxy.invalidateFilter

    def record():
        invalidated.append(True)
        original()

    monkeypatch.setattr(proxy, "invalidateFilter", record)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        proxy.set_search("NEW")
        proxy.set_step("tags")
    assert proxy.rowCount() == 2
    assert len(invalidated) == 2
