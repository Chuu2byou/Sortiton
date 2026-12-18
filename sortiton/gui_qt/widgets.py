"""Small Qt controls for the main window.

``SegmentedControl`` offers copy/move or language segments and keeps the
``QComboBox``-like API the window uses.  ``Pill`` is a tinted chip with a
coloured dot, used for the active rules and the tool badges.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QWidget,
)

from . import theme


class SegmentedControl(QWidget):
    """A row of checkable buttons; exactly one is active."""

    currentIndexChanged = Signal(int)

    def __init__(self, parent: QWidget | None = None,
                 variant: str = "segment") -> None:
        super().__init__(parent)
        self._variant = variant
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: list[QPushButton] = []
        self._data: list[object] = []
        self._index = 0
        self._group.idClicked.connect(self._on_clicked)

    def addItem(self, text: str, data: object = None) -> None:  # noqa: N802 (Qt naming)
        """Append one segment."""
        button = QPushButton(text)
        button.setCheckable(True)
        button.setObjectName("Tab" if self._variant == "tab" else "Segment")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        index = len(self._buttons)
        self._group.addButton(button, index)
        self._layout.addWidget(button)
        self._buttons.append(button)
        self._data.append(data)
        if index == 0:
            button.setChecked(True)
        self._refresh_edges()

    def _refresh_edges(self) -> None:
        """Only the outer corners are rounded, so the row reads as one control."""
        last = len(self._buttons) - 1
        for index, button in enumerate(self._buttons):
            button.setProperty("segment", "first" if index == 0
                               else "last" if index == last else "middle")
            button.style().unpolish(button)
            button.style().polish(button)

    def _on_clicked(self, index: int) -> None:
        if index != self._index:
            self._index = index
            self.currentIndexChanged.emit(index)

    def currentIndex(self) -> int:  # noqa: N802 (Qt naming)
        """Index of the active segment."""
        return self._index

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 (Qt naming)
        """Activate a segment; emits ``currentIndexChanged`` like ``QComboBox``."""
        if not 0 <= index < len(self._buttons) or index == self._index:
            return
        self._index = index
        self._buttons[index].setChecked(True)
        self.currentIndexChanged.emit(index)

    def currentData(self) -> object:  # noqa: N802 (Qt naming)
        """Value of the active segment."""
        return self._data[self._index] if self._data else None

    def itemText(self, index: int) -> str:  # noqa: N802 (Qt naming)
        """Label of one segment."""
        return self._buttons[index].text()

    def setItemText(self, index: int, text: str) -> None:  # noqa: N802 (Qt naming)
        """Replace one label (used by the language switch)."""
        if 0 <= index < len(self._buttons):
            self._buttons[index].setText(text)


class Combo(QComboBox):
    """A combo box with a chevron that is drawn, not taken from an image.

    Styling the drop-down subcontrol makes Qt skip its own arrow, so the mark
    is painted here - it follows the palette and stays sharp on every scale.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        colour = self.palette().color(QPalette.ColorRole.ButtonText)
        colour.setAlphaF(0.65)
        pen = QPen(QColor(colour))
        pen.setWidthF(max(1.0, theme.pxf(1.6)))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        scale = theme.ui_scale()
        x = self.width() - theme.pxf(15.0, scale)
        y = self.height() / 2.0 - theme.pxf(1.5, scale)
        arm = theme.pxf(3.5, scale)
        width = theme.pxf(7.0, scale)
        painter.drawPolyline([QPointF(x, y), QPointF(x + arm, y + arm),
                              QPointF(x + width, y)])
        painter.end()


class StatusDot(QWidget):
    """The small coloured dot in the footer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._edge = theme.px(8)
        self.setFixedSize(self._edge, self._edge)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._colour = "#9AA3AF"
        self._refresh()

    def set_colour(self, colour: str) -> None:
        """Colour the dot (idle / busy / problem)."""
        self._colour = colour
        self._refresh()

    def _refresh(self) -> None:
        self.setStyleSheet(
            f"background: {self._colour}; border-radius: {self._edge // 2}px;")


class Pill(QLabel):
    """A tinted status chip with a coloured dot."""

    def __init__(self, text: str = "", signal: str = "muted",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Pill")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.set_text(text, signal)

    def set_text(self, text: str, signal: str = "muted") -> None:
        """Replace the label and the signal colour (``ok``/``warn``/``muted``)."""
        self.setText(f"●  {text}" if text else "")
        self.setProperty("signal", signal)
        self.style().unpolish(self)
        self.style().polish(self)


class PillRow(QWidget):
    """A wrapping row of pills; rebuild it with :meth:`set_pills`."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(theme.px(6))
        self._layout.addStretch(1)
        self._pills: list[Pill] = []

    def set_pills(self, entries: list[tuple[str, str]]) -> None:
        """Show ``(text, signal)`` pairs; an empty list shows nothing."""
        for pill in self._pills:
            pill.setParent(None)
            pill.deleteLater()
        self._pills = []
        for text, signal in entries:
            pill = Pill(text, signal, self)
            self._layout.insertWidget(self._layout.count() - 1, pill)
            self._pills.append(pill)
        self.setVisible(bool(entries))


__all__ = ["Combo", "Pill", "PillRow", "SegmentedControl", "StatusDot"]
