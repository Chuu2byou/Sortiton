"""Syntax highlighting for the ``my_rules.ini`` editor.

The line forms mirror :mod:`sortiton.rules`: comment markers and the ``=``
delimiter of the INI parser, every section name the parser evaluates, and the
regular expressions of ``[Artist Regex]``.  Invalid lines are underlined in red
while editing.
"""

from __future__ import annotations

import re

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QPlainTextEdit

from .. import palette

#: Full-line comment markers of :class:`configparser.ConfigParser`; this also
#: covers ``rules.DEFAULT_RULES_MARKER``.
COMMENT_MARKERS = ("#", ";")
#: The only option delimiter the rules parser configures.
ASSIGNMENT_DELIMITER = "="

#: Lower-case section aliases mapped to the canonical rule group.  Mirrors the
#: section lookups in :func:`sortiton.rules.parse_custom_rules`.
SECTION_NAMES: dict[str, str] = {
    "artist": "artist",
    "artists": "artist",
    "künstler": "artist",
    "kuenstler": "artist",
    "artist regex": "artist_regex",
    "artist-regex": "artist_regex",
    "regex": "artist_regex",
    "künstler regex": "artist_regex",
    "kuenstler regex": "artist_regex",
    "künstler-regex": "artist_regex",
    "kuenstler-regex": "artist_regex",
    "genre": "genre",
    "genres": "genre",
    "protected": "protected",
    "geschützt": "protected",
    "geschuetzt": "protected",
}

_STATE = {"artist": 0, "artist_regex": 1, "genre": 2, "protected": 3}
# ConfigParser's section pattern: ``[`` up to the last ``]`` on the line.
_SECTION_LINE = re.compile(r"^\[(.+)\]")


class RulesHighlighter(QSyntaxHighlighter):
    """Colour comments, sections and assignments; mark invalid lines."""

    def __init__(self, editor: QPlainTextEdit, theme: str = "light") -> None:
        super().__init__(editor.document())
        self._theme = theme
        self._build_formats()

    def set_theme(self, theme: str) -> None:
        """Take new colours from the palette and repaint the document."""
        self._theme = theme
        self._build_formats()
        self.rehighlight()

    def _build_formats(self) -> None:
        colours = palette.colours(self._theme)
        self._faint = _char_format(colours["TEXT_FAINT"], italic=True)
        self._section = _char_format(colours["ACCENT"], bold=True)
        self._key = _char_format(colours["TEXT"], bold=True)
        self._value = _char_format(colours["TEXT"])
        self._error = _char_format(colours["RED"], underline=True)
        self._key_error = _char_format(colours["RED"], bold=True, underline=True)

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt naming)
        state = self.previousBlockState()
        body = text.strip()
        self.setCurrentBlockState(state)
        if not body:
            return
        if body.startswith(COMMENT_MARKERS):
            self.setFormat(0, len(text), self._faint)
            return
        heading = _SECTION_LINE.match(body)
        if heading is not None:
            name = SECTION_NAMES.get(heading.group(1).strip().lower())
            if name is None:
                self.setFormat(0, len(text), self._key_error)
                self.setCurrentBlockState(-1)
            else:
                self.setFormat(0, len(text), self._section)
                self.setCurrentBlockState(_STATE[name])
            return

        offset = len(text) - len(text.lstrip())
        rule = text[offset:].rstrip()
        equals = rule.find(ASSIGNMENT_DELIMITER)
        if equals < 0:
            self.setFormat(offset, len(rule), self._error)
            return
        key_part = rule[:equals]
        value_part = rule[equals + 1:]
        key = key_part.strip()
        if not key:
            self.setFormat(offset, len(rule), self._error)
            return

        key_start = offset + len(key_part) - len(key_part.lstrip())
        self.setFormat(key_start, len(key), self._key)
        value = value_part.strip()
        if value:
            value_start = offset + equals + 1 + len(value_part) - len(value_part.lstrip())
            self.setFormat(value_start, len(value), self._value)
        if state == _STATE["artist_regex"] and not _compiles(key):
            self.setFormat(key_start, len(key), self._key_error)


def _char_format(colour: str, bold: bool = False, italic: bool = False,
                 underline: bool = False) -> QTextCharFormat:
    """One reusable character format from a palette colour."""
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(colour))
    fmt.setFontWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    fmt.setFontItalic(italic)
    fmt.setFontUnderline(underline)
    return fmt


def _compiles(pattern: str) -> bool:
    """True when ``pattern`` is a valid regular expression."""
    try:
        re.compile(pattern)
    except re.error:
        return False
    return True


__all__ = ["ASSIGNMENT_DELIMITER", "COMMENT_MARKERS", "SECTION_NAMES",
           "RulesHighlighter"]
