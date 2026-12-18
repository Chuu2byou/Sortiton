"""Rules editor: syntax highlighting and the search bar.

Runs headless with the offscreen platform plugin; skipped when PySide6 is not
installed.
"""

from __future__ import annotations

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SORTITON_NO_WINDOW_STATE", "1")

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFont, QTextCharFormat  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QPushButton  # noqa: E402

from sortiton import i18n, palette, rules  # noqa: E402
from sortiton.gui_qt import rules_highlighter  # noqa: E402
from test_gui_qt import _rules_dialog, qt_app  # noqa: E402,F401  # pylint: disable=unused-import

BOLD = int(QFont.Weight.Bold)


def _editor(qt_app, text: str, theme: str = "light"):
    """A plain editor with the highlighter and delivered formats."""
    editor = QPlainTextEdit()
    editor.setPlainText(text)
    highlighter = rules_highlighter.RulesHighlighter(editor, theme)
    highlighter.rehighlight()
    QTest.qWait(20)
    qt_app.processEvents()
    return editor, highlighter


def _formats(editor, line: int) -> list[tuple[int, int, QTextCharFormat]]:
    """The syntax format ranges of one block as (start, length, format)."""
    block = editor.document().findBlockByNumber(line)
    return [(item.start, item.length, QTextCharFormat(item.format))
            for item in block.layout().formats()]


def _format_at(editor, line: int, column: int) -> QTextCharFormat:
    """The syntax format that covers one character."""
    for start, length, fmt in _formats(editor, line):
        if start <= column < start + length:
            return fmt
    raise AssertionError(f"no format at line {line}, column {column}")


def _colour(fmt: QTextCharFormat) -> str:
    return fmt.foreground().color().name().lower()


def test_template_has_no_error_formats(qt_app) -> None:
    """The shipped template parses cleanly, so nothing is marked as an error."""
    editor, _highlighter = _editor(qt_app, rules.rules_template("en"))
    for line in range(editor.document().blockCount()):
        for _start, _length, fmt in _formats(editor, line):
            assert _colour(fmt) != palette.LIGHT["RED"].lower()
            assert not fmt.fontUnderline()


def test_unknown_section_is_an_error(qt_app) -> None:
    """A section name the parser ignores is underlined in red."""
    editor, _highlighter = _editor(qt_app, "[Artist]\nFoo = Bar\n[Bogus]\nBaz = Qux\n")
    fmt = _format_at(editor, 2, 0)
    assert _colour(fmt) == palette.LIGHT["RED"].lower()
    assert fmt.fontUnderline()
    assert fmt.fontWeight() == BOLD


def test_line_without_equals_is_an_error(qt_app) -> None:
    """A line without the parser's delimiter cannot become a rule."""
    editor, _highlighter = _editor(qt_app, "[Genre]\nnot a rule\n")
    fmt = _format_at(editor, 1, 4)
    assert _colour(fmt) == palette.LIGHT["RED"].lower()
    assert fmt.fontUnderline()


def test_invalid_regex_in_artist_regex_is_an_error(qt_app) -> None:
    """An uncompilable key in [Artist Regex] is marked at the key."""
    editor, _highlighter = _editor(qt_app, "[Artist Regex]\n(unclosed = X\n")
    fmt = _format_at(editor, 1, 0)
    assert _colour(fmt) == palette.LIGHT["RED"].lower()
    assert fmt.fontUnderline()
    assert fmt.fontWeight() == BOLD


def test_comment_and_section_colours(qt_app) -> None:
    """Comments are faint italics and known sections use the accent colour."""
    editor, _highlighter = _editor(qt_app, "# note\n; also a note\n[Genre]\n")
    for line in (0, 1):
        fmt = _format_at(editor, line, 0)
        assert _colour(fmt) == palette.LIGHT["TEXT_FAINT"].lower()
        assert fmt.fontItalic()
    section = _format_at(editor, 2, 0)
    assert _colour(section) == palette.LIGHT["ACCENT"].lower()
    assert section.fontWeight() == BOLD


def test_default_rules_marker_is_a_comment(qt_app) -> None:
    """The marker rules.py writes is highlighted as an ordinary comment."""
    editor, _highlighter = _editor(qt_app, rules.DEFAULT_RULES_MARKER + "\n")
    fmt = _format_at(editor, 0, 0)
    assert _colour(fmt) == palette.LIGHT["TEXT_FAINT"].lower()
    assert fmt.fontItalic()
    assert not fmt.fontUnderline()


def test_set_theme_switches_the_colours(qt_app) -> None:
    """A theme change repaints sections with the dark palette."""
    editor, highlighter = _editor(qt_app, "[Genre]\n")
    assert _colour(_format_at(editor, 0, 0)) == palette.LIGHT["ACCENT"].lower()
    highlighter.set_theme("dark")
    QTest.qWait(20)
    qt_app.processEvents()
    assert _colour(_format_at(editor, 0, 0)) == palette.DARK["ACCENT"].lower()


def test_section_names_cover_the_template() -> None:
    """Every section of the shipped template is known to the highlighter."""
    sections = re.findall(r"^\[(.+?)\]$", rules.rules_template("en"), re.MULTILINE)
    assert sections
    for name in sections:
        assert name.strip().lower() in rules_highlighter.SECTION_NAMES


def test_dialog_editor_uses_the_highlighter(qt_app, monkeypatch, tmp_path) -> None:
    """The rules window highlights its editor without extra wiring."""
    dialog, _path, _parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    dialog.editor.setPlainText("# note\n[Genre]\n")
    QTest.qWait(20)
    qt_app.processEvents()
    assert _colour(_format_at(dialog.editor, 0, 0)) == palette.LIGHT["TEXT_FAINT"].lower()
    assert _colour(_format_at(dialog.editor, 1, 0)) == palette.LIGHT["ACCENT"].lower()


def test_search_finds_and_wraps_forward(qt_app, monkeypatch, tmp_path) -> None:
    """Typing finds the first hit; Enter moves on and wraps at the end."""
    dialog, _path, _parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    dialog.editor.setPlainText("foo one\nfoo two\n")
    dialog._search_field.setText("foo")
    qt_app.processEvents()
    assert dialog.editor.textCursor().selectedText() == "foo"
    assert dialog.editor.textCursor().blockNumber() == 0
    assert dialog._search_none.text() == ""

    QTest.keyClick(dialog._search_field, Qt.Key.Key_Return)
    assert dialog.editor.textCursor().blockNumber() == 1
    QTest.keyClick(dialog._search_field, Qt.Key.Key_Return)
    assert dialog.editor.textCursor().blockNumber() == 0


def test_shift_enter_searches_backward_and_wraps(qt_app, monkeypatch, tmp_path) -> None:
    """Shift+Enter walks backwards and wraps from the first hit to the last."""
    dialog, _path, _parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    dialog.editor.setPlainText("foo one\nfoo two\n")
    dialog._search_field.setText("foo")
    qt_app.processEvents()
    assert dialog.editor.textCursor().blockNumber() == 0

    QTest.keyClick(dialog._search_field, Qt.Key.Key_Return,
                   Qt.KeyboardModifier.ShiftModifier)
    assert dialog.editor.textCursor().blockNumber() == 1
    QTest.keyClick(dialog._search_field, Qt.Key.Key_Return,
                   Qt.KeyboardModifier.ShiftModifier)
    assert dialog.editor.textCursor().blockNumber() == 0


def test_search_buttons_step_through_matches(qt_app, monkeypatch, tmp_path) -> None:
    """The quiet buttons find the next and previous occurrence."""
    dialog, _path, _parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    assert dialog._search_field.placeholderText() == i18n.t("gui.rules.search")
    dialog.editor.setPlainText("foo one\nfoo two\n")
    dialog._search_field.setText("foo")
    qt_app.processEvents()
    assert dialog.editor.textCursor().blockNumber() == 0

    buttons = {button.text(): button for button in dialog.findChildren(QPushButton)}
    following = buttons[i18n.t("gui.search.next")]
    previous = buttons[i18n.t("gui.search.previous")]
    assert following.objectName() == "Quiet"
    assert previous.objectName() == "Quiet"

    following.click()
    assert dialog.editor.textCursor().blockNumber() == 1
    previous.click()
    assert dialog.editor.textCursor().blockNumber() == 0


def test_search_without_a_hit_shows_no_match(qt_app, monkeypatch, tmp_path) -> None:
    """The status label only appears when the text is not in the file."""
    dialog, _path, _parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    dialog.editor.setPlainText("[Genre]\njpop = J-Pop\n")
    dialog._search_field.setText("missing")
    qt_app.processEvents()
    assert dialog._search_none.text() == i18n.t("gui.search.none")

    dialog._search_field.setText("jpop")
    qt_app.processEvents()
    assert dialog._search_none.text() == ""
    assert dialog.editor.textCursor().selectedText() == "jpop"


def test_ctrl_f_focuses_the_search_field(qt_app, monkeypatch, tmp_path) -> None:
    """The Find shortcut moves the focus from the editor to the search box."""
    dialog, _path, _parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    dialog.show()
    dialog.activateWindow()
    QTest.qWait(20)
    dialog.editor.setFocus()
    qt_app.processEvents()
    assert dialog.editor.hasFocus()

    QTest.keyClick(dialog, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    qt_app.processEvents()
    assert dialog._search_field.hasFocus()
    assert isinstance(dialog._search_field, QLineEdit)


def test_section_names_are_shared_with_the_parser() -> None:
    """The highlighter uses the parser's alias table instead of a copy."""
    assert rules_highlighter.SECTION_NAMES is rules.SECTION_NAMES
