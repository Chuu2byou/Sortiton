"""Icons drawn with Qt itself.

The Qt window needs a gear, a folder and a few other marks.  Drawing them with
:class:`QPainter` instead of shipping image files keeps them crisp at every
display scale and lets them take the colour of the active theme.

Each icon is rendered once per pixel ratio (1x to 4x) and added to the
``QIcon``.  Qt then picks the sharpest pixmap for the current screen and the
UI scale, so the marks stay crisp on WQHD and 4K displays as well.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

#: Logical edge length of every icon (drawn in a 16 x 16 box) at 100 %.
SIZE = 16
#: Transparent room on the right of a button icon so the label does not touch
#: the mark.  It is part of the icon pixmap, which is the only reliable way to
#: add icon/text spacing across Qt styles.
GAP = 6

#: Pixel ratios Qt may ask for.  Generating them up front avoids blurry
#: upscaling on 150 %, 200 % and 300 % screens.
_RATIOS = (1, 2, 3, 4)

_CACHE: dict[tuple[str, str, int, int], QIcon] = {}


def icon(name: str, colour: str, size: int = SIZE, gap: int = GAP) -> QIcon:
    """The ``name`` icon in ``colour`` as a ``#RRGGBB`` string.

    ``gap`` is transparent room added to the right of the glyph.  It lets a
    button reserve the mark and the breathing space as one icon box.
    """
    edge = max(1, int(round(size)))
    pad = max(0, int(round(gap)))
    key = (name, colour, edge, pad)
    cached = _CACHE.get(key)
    if cached is None:
        cached = QIcon()
        for ratio in _RATIOS:
            cached.addPixmap(_pixmap(name, colour, edge, pad, ratio))
        _CACHE[key] = cached
    return cached


def _pixmap(name: str, colour: str, size: int, gap: int,
            ratio: int) -> QPixmap:
    """Render one icon at ``size`` logical pixels and a pixel ratio."""
    pixmap = QPixmap((size + gap) * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(size / SIZE * ratio, size / SIZE * ratio)
    pen = QPen(QColor(colour))
    pen.setWidthF(1.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    _DRAW[name](painter, colour)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def _polar(centre: float, radius: float, degrees: float) -> QPointF:
    """A point on a circle around (centre, centre)."""
    angle = math.radians(degrees)
    return QPointF(centre + radius * math.cos(angle),
                   centre + radius * math.sin(angle))


def _fill(painter: QPainter, path: QPainterPath, colour: str) -> None:
    """Fill a path and restore the pen the other icons draw with."""
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colour))
    painter.drawPath(path)
    painter.restore()


def _screen_polar(centre: float, radius: float, degrees: float) -> QPointF:
    """A point for Qt's angle convention: 0° right, positive counter-clockwise."""
    angle = math.radians(degrees)
    return QPointF(centre + radius * math.cos(angle),
                   centre - radius * math.sin(angle))


def _gear(painter: QPainter, colour: str) -> None:
    """Solid cog: six teeth around a body with a hole in the middle."""
    teeth = 6
    step = 360.0 / teeth
    outer, inner = 7.0, 5.0
    path = QPainterPath()
    for index in range(teeth):
        start = index * step
        for angle, radius in ((start - 20, inner), (start - 12, outer),
                              (start + 12, outer), (start + 20, inner),
                              (start + step - 20, inner)):
            point = _polar(8.0, radius, angle)
            if index == 0 and angle == start - 20:
                path.moveTo(point)
            else:
                path.lineTo(point)
    path.closeSubpath()

    hole = QPainterPath()
    hole.addEllipse(QPointF(8.0, 8.0), 2.1, 2.1)
    _fill(painter, path.subtracted(hole), colour)


def _folder(painter: QPainter, colour: str) -> None:
    path = QPainterPath()
    path.moveTo(1.8, 4.2)
    path.lineTo(6.0, 4.2)
    path.lineTo(7.4, 6.0)
    path.lineTo(14.2, 6.0)
    path.lineTo(14.2, 12.2)
    path.lineTo(1.8, 12.2)
    path.closeSubpath()
    painter.drawPath(path)
    painter.drawLine(QPointF(1.8, 7.4), QPointF(14.2, 7.4))


def _file(painter: QPainter, colour: str) -> None:
    path = QPainterPath()
    path.moveTo(3.6, 2.2)
    path.lineTo(9.6, 2.2)
    path.lineTo(12.4, 5.0)
    path.lineTo(12.4, 13.8)
    path.lineTo(3.6, 13.8)
    path.closeSubpath()
    painter.drawPath(path)
    painter.drawLine(QPointF(9.6, 2.2), QPointF(9.6, 5.0))
    painter.drawLine(QPointF(9.6, 5.0), QPointF(12.4, 5.0))


def _refresh(painter: QPainter, colour: str) -> None:
    """Clockwise reload arrow: an almost closed ring with a filled head."""
    radius = 5.2
    head = 130.0
    angle = math.radians(head)
    painter.drawArc(QRectF(8.0 - radius, 8.0 - radius, radius * 2, radius * 2),
                    70 * 16, -300 * 16)
    tangent = QPointF(math.sin(angle), math.cos(angle))
    point = _screen_polar(8.0, radius, head)
    tip = QPointF(point.x() + tangent.x() * 2.5,
                  point.y() + tangent.y() * 2.5)
    base = QPointF(tip.x() - tangent.x() * 4.2,
                   tip.y() - tangent.y() * 4.2)
    normal = QPointF(-tangent.y(), tangent.x())
    path = QPainterPath(tip)
    path.lineTo(QPointF(base.x() + normal.x() * 2.1,
                        base.y() + normal.y() * 2.1))
    path.lineTo(QPointF(base.x() - normal.x() * 2.1,
                        base.y() - normal.y() * 2.1))
    path.closeSubpath()
    _fill(painter, path, colour)


def _undo(painter: QPainter, colour: str) -> None:
    """Turn-back arrow: a left-pointing head on a curved tail."""
    painter.drawLine(QPointF(8.4, 5.2), QPointF(4.6, 8.8))
    painter.drawLine(QPointF(8.4, 12.4), QPointF(4.6, 8.8))
    path = QPainterPath(QPointF(4.6, 8.8))
    path.lineTo(10.6, 8.8)
    path.cubicTo(13.6, 8.8, 13.6, 13.5, 10.6, 13.5)
    painter.drawPath(path)


def _list(painter: QPainter, colour: str) -> None:
    for row in (4.0, 8.0, 12.0):
        painter.drawLine(QPointF(2.6, row), QPointF(13.4, row))


def _edit(painter: QPainter, colour: str) -> None:
    painter.drawLine(QPointF(2.6, 2.6), QPointF(2.6, 13.4))
    painter.drawLine(QPointF(2.6, 2.6), QPointF(12.4, 2.6))
    painter.drawLine(QPointF(2.6, 13.4), QPointF(12.4, 13.4))
    path = QPainterPath()
    path.moveTo(5.6, 10.6)
    path.lineTo(6.2, 7.6)
    path.lineTo(11.2, 2.6)
    path.lineTo(13.2, 4.6)
    path.lineTo(8.2, 9.6)
    path.closeSubpath()
    painter.drawPath(path)


def _arrow_up(painter: QPainter, colour: str) -> None:
    painter.drawLine(QPointF(8.0, 12.8), QPointF(8.0, 3.4))
    painter.drawLine(QPointF(4.4, 7.0), QPointF(8.0, 3.4))
    painter.drawLine(QPointF(11.6, 7.0), QPointF(8.0, 3.4))


def _arrow_down(painter: QPainter, colour: str) -> None:
    painter.drawLine(QPointF(8.0, 3.2), QPointF(8.0, 12.6))
    painter.drawLine(QPointF(4.4, 9.0), QPointF(8.0, 12.6))
    painter.drawLine(QPointF(11.6, 9.0), QPointF(8.0, 12.6))


def _skip_forward(painter: QPainter, colour: str) -> None:
    path = QPainterPath()
    path.moveTo(3.2, 3.8)
    path.lineTo(9.4, 8.0)
    path.lineTo(3.2, 12.2)
    path.closeSubpath()
    painter.drawPath(path)
    painter.drawLine(QPointF(12.2, 3.8), QPointF(12.2, 12.2))


def _sliders(painter: QPainter, colour: str) -> None:
    for y, knob in ((4.2, 6.2), (8.0, 10.2), (11.8, 5.4)):
        painter.drawLine(QPointF(2.4, y), QPointF(13.6, y))
        painter.save()
        painter.setBrush(QColor(colour))
        painter.drawEllipse(QPointF(knob, y), 1.4, 1.4)
        painter.restore()


def _chart(painter: QPainter, colour: str) -> None:
    painter.drawLine(QPointF(2.4, 13.0), QPointF(13.6, 13.0))
    painter.drawLine(QPointF(4.8, 13.0), QPointF(4.8, 8.4))
    painter.drawLine(QPointF(8.0, 13.0), QPointF(8.0, 4.0))
    painter.drawLine(QPointF(11.2, 13.0), QPointF(11.2, 6.4))


def _search(painter: QPainter, colour: str) -> None:
    painter.drawEllipse(QPointF(7.0, 7.0), 4.2, 4.2)
    painter.drawLine(QPointF(10.2, 10.2), QPointF(13.4, 13.4))


def _copy(painter: QPainter, colour: str) -> None:
    painter.drawRoundedRect(QRectF(5.6, 5.6, 7.8, 8.0), 1.2, 1.2)
    path = QPainterPath()
    path.moveTo(4.0, 10.4)
    path.lineTo(3.2, 10.4)
    path.cubicTo(2.7, 10.4, 2.4, 10.0, 2.4, 9.4)
    path.lineTo(2.4, 3.4)
    path.cubicTo(2.4, 2.8, 2.8, 2.4, 3.4, 2.4)
    path.lineTo(9.4, 2.4)
    path.cubicTo(10.0, 2.4, 10.4, 2.8, 10.4, 3.4)
    path.lineTo(10.4, 4.0)
    painter.drawPath(path)


def _check(painter: QPainter, colour: str) -> None:
    painter.drawLine(QPointF(2.8, 8.4), QPointF(6.4, 12.0))
    painter.drawLine(QPointF(6.4, 12.0), QPointF(13.2, 4.2))


def _close(painter: QPainter, colour: str) -> None:
    painter.drawLine(QPointF(4.0, 4.0), QPointF(12.0, 12.0))
    painter.drawLine(QPointF(12.0, 4.0), QPointF(4.0, 12.0))


def _shield(painter: QPainter, colour: str) -> None:
    path = QPainterPath()
    path.moveTo(8.0, 2.2)
    path.lineTo(13.0, 4.2)
    path.lineTo(13.0, 8.4)
    path.cubicTo(13.0, 11.4, 10.6, 13.0, 8.0, 14.0)
    path.cubicTo(5.4, 13.0, 3.0, 11.4, 3.0, 8.4)
    path.lineTo(3.0, 4.2)
    path.closeSubpath()
    painter.drawPath(path)


def _clock(painter: QPainter, colour: str) -> None:
    painter.drawEllipse(QPointF(8.0, 8.0), 5.6, 5.6)
    painter.drawLine(QPointF(8.0, 4.8), QPointF(8.0, 8.2))
    painter.drawLine(QPointF(8.0, 8.2), QPointF(10.6, 9.8))


def _warning(painter: QPainter, colour: str) -> None:
    path = QPainterPath()
    path.moveTo(8.0, 2.4)
    path.lineTo(14.0, 13.0)
    path.lineTo(2.0, 13.0)
    path.closeSubpath()
    painter.drawPath(path)
    painter.drawLine(QPointF(8.0, 6.2), QPointF(8.0, 9.4))
    painter.drawPoint(QPointF(8.0, 11.2))


def _chevron_down(painter: QPainter, colour: str) -> None:
    painter.drawLine(QPointF(4.0, 6.2), QPointF(8.0, 10.2))
    painter.drawLine(QPointF(8.0, 10.2), QPointF(12.0, 6.2))


def _chevron_right(painter: QPainter, colour: str) -> None:
    painter.drawLine(QPointF(6.2, 4.0), QPointF(10.2, 8.0))
    painter.drawLine(QPointF(10.2, 8.0), QPointF(6.2, 12.0))


_DRAW = {
    "arrow_down": _arrow_down,
    "arrow_up": _arrow_up,
    "chart": _chart,
    "check": _check,
    "chevron_down": _chevron_down,
    "chevron_right": _chevron_right,
    "clock": _clock,
    "close": _close,
    "copy": _copy,
    "edit": _edit,
    "file": _file,
    "folder": _folder,
    "gear": _gear,
    "list": _list,
    "refresh": _refresh,
    "search": _search,
    "shield": _shield,
    "skip_forward": _skip_forward,
    "sliders": _sliders,
    "undo": _undo,
    "warning": _warning,
}

__all__ = ["GAP", "SIZE", "icon"]
