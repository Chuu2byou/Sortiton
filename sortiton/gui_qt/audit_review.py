"""The Qt "Audit Review" page: modern master-detail triage for review queues.

The page is a thin view over :class:`sortiton.audit.review.ReviewSession`.
That class owns all parsing, filtering, feedback appends and the allowlist
proposal, so the CLI and the GUI show the same numbers and nobody writes to
audio files or the active allowlist.
"""

from __future__ import annotations

import difflib
import html
import json
import os
import tempfile
import unicodedata
from pathlib import Path

from PySide6.QtCore import (
    QEvent, QModelIndex, QPoint, QRectF, QSettings, QSize, Qt, QTimer,
)
from PySide6.QtGui import (
    QAction, QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea,
    QSizePolicy, QSplitter, QStackedWidget, QStyle, QStyledItemDelegate,
    QStyleOptionViewItem, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import i18n, palette
from ..audit.config import load_rules
from ..audit.review import (
    ReviewSession,
    format_calibration,
    item_codepoints,
)
from . import icons, theme
from .fields import PathEdit
from .widgets import Combo, Pill, SegmentedControl

_STATE_VARIABLE = "SORTITON_NO_WINDOW_STATE"
_QUEUE_ENV = "SORTITON_AUDIT_QUEUE"
_QUEUE_SETTING = "audit/queue_path"

#: A local dry-run output that was used while developing the review flow.
#: It is only prefilled while the file exists and passes the local owner checks;
#: saved paths win.
_KNOWN_QUEUE = (Path(tempfile.gettempdir()) / "sortiton_audit_check"
                / "v3_policy" / "real_musik_juror" / "review_queue.jsonl")

#: Visible symbols for spaces and control characters in the review view.
_VISIBLE_SPACE = "␣"
_VISIBLE_TAB = "⇥"
_VISIBLE_LF = "⏎"
_VISIBLE_CR = "␍"
_VISIBLE_NBSP = "⍽"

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

_STATUS_CHIPS = (
    ("all", "gui.audit.filter.all"),
    ("open", "gui.audit.status.open"),
    ("decided", "gui.audit.status.decided"),
    ("deferred", "gui.audit.status.deferred"),
)

_ITEM_ROLE_DATA = Qt.ItemDataRole.UserRole + 1


# --- text & diff helpers --------------------------------------------------
def _visible_char(char: str) -> tuple[str, str]:
    """Visible symbol and category (``space``/``control``/``text``) for one char."""
    if char == " ":
        return _VISIBLE_SPACE, "space"
    if char == "\t":
        return _VISIBLE_TAB, "control"
    if char == "\n":
        return _VISIBLE_LF, "control"
    if char == "\r":
        return _VISIBLE_CR, "control"
    if char == "\u00a0":
        return _VISIBLE_NBSP, "space"
    if char.isprintable():
        return char, "text"
    return f"⟨U+{ord(char):04X}⟩", "control"


def visible_text(value: object) -> str:
    """Show spaces/control characters visibly without changing normal text."""
    return "".join(_visible_char(char)[0] for char in str(value or ""))


def _compact_value(value: object, limit: int = 40) -> str:
    """Compact single-line preview keeping normal spaces, exposing controls."""
    parts: list[str] = []
    for char in str(value or ""):
        symbol, kind = _visible_char(char)
        if char == " ":
            parts.append(" ")
        elif kind == "space":
            parts.append(symbol)
        else:
            parts.append(symbol)
    text = "".join(parts)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _codepoint_name(char: str) -> str:
    if char == "\n":
        return "LINE FEED"
    if char == "\r":
        return "CARRIAGE RETURN"
    if char == "\t":
        return "CHARACTER TABULATION"
    return unicodedata.name(char, "UNNAMED")


def special_codepoints(item: dict) -> list[tuple[str, str, str]]:
    """Return ``(code, name, visible_glyph)`` tuples for flagged/special chars."""
    alt = str(item.get("alt", ""))
    ref = str(item.get("ref", ""))
    flagged = {str(char).upper() for char in item_codepoints(item)}
    chars: list[str] = []
    for char in alt + ref:
        code = f"U+{ord(char):04X}"
        special = (code in flagged or not char.isprintable()
                   or char in {"\t", "\n", "\r", "\u00a0"})
        if special and char not in chars:
            chars.append(char)
    if not chars:
        for char in alt + ref:
            if ord(char) > 0x7F and char not in chars:
                chars.append(char)
    chars.sort(key=ord)
    return [(f"U+{ord(ch):04X}", _codepoint_name(ch), visible_text(ch))
            for ch in chars]


def codepoint_lines(item: dict) -> list[str]:
    """Unicode codepoints worth showing for a card: flagged + special chars."""
    alt = str(item.get("alt", ""))
    ref = str(item.get("ref", ""))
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
    lines = [f"U+{ord(ch):04X} {_codepoint_name(ch)}  [{visible_text(ch)}]"
             for ch in chars[:16]]
    if len(chars) > 16:
        lines.append(i18n.t("gui.audit.codepoints.more", count=len(chars) - 16))
    return lines


def _format_span(text: str, *, changed: bool, kind: str, theme_name: str,
                 show_spaces: bool) -> str:
    """Render one diff segment as escaped HTML with subtle token highlighting."""
    if not text:
        return ""
    dc = theme.diff_colours(theme_name)
    bg = dc["del_bg"] if kind == "del" else dc["add_bg"]
    fg = dc["del_fg"] if kind == "del" else dc["add_fg"]
    parts: list[str] = []
    for char in text:
        symbol, cat = _visible_char(char)
        if cat == "control":
            parts.append(
                f'<span style="background:{dc["ctrl_bg"]}; color:{dc["ctrl_fg"]};'
                f' font-weight:bold;">{html.escape(symbol)}</span>')
        elif char == "\u00a0":
            parts.append(
                f'<span style="background:{dc["space_bg"]}; color:{dc["space_fg"]};'
                f' font-weight:bold;">{html.escape(symbol)}</span>')
        elif char == " " and (show_spaces or changed):
            style_bg = bg if changed else "transparent"
            style_fg = fg if changed else dc["space_fg"]
            parts.append(
                f'<span style="background:{style_bg}; color:{style_fg};">'
                f"{html.escape(symbol)}</span>")
        else:
            escaped = html.escape(char)
            if changed:
                parts.append(
                    f'<span style="background:{bg}; color:{fg};'
                    f' font-weight:bold;">{escaped}</span>')
            else:
                parts.append(escaped)
    return "".join(parts)


def diff_markup(alt: str, ref: str, theme_name: str,
                show_spaces: bool = True) -> tuple[str, str]:
    """Character-level inline diff returning ``(alt_html, ref_html)``."""
    if not alt and not ref:
        return "–", "–"
    matcher = difflib.SequenceMatcher(None, alt, ref, autojunk=False)
    alt_parts: list[str] = []
    ref_parts: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        a_seg, b_seg = alt[i1:i2], ref[j1:j2]
        if tag == "equal":
            alt_parts.append(_format_span(a_seg, changed=False, kind="del",
                                          theme_name=theme_name,
                                          show_spaces=show_spaces))
            ref_parts.append(_format_span(b_seg, changed=False, kind="add",
                                          theme_name=theme_name,
                                          show_spaces=show_spaces))
        elif tag == "delete":
            alt_parts.append(_format_span(a_seg, changed=True, kind="del",
                                          theme_name=theme_name,
                                          show_spaces=show_spaces))
        elif tag == "insert":
            ref_parts.append(_format_span(b_seg, changed=True, kind="add",
                                          theme_name=theme_name,
                                          show_spaces=show_spaces))
        else:  # replace
            alt_parts.append(_format_span(a_seg, changed=True, kind="del",
                                          theme_name=theme_name,
                                          show_spaces=show_spaces))
            ref_parts.append(_format_span(b_seg, changed=True, kind="add",
                                          theme_name=theme_name,
                                          show_spaces=show_spaces))
    return ("".join(alt_parts) or "–", "".join(ref_parts) or "–")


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


def _safe_local_queue(path: Path) -> bool:
    """A regular, non-symlink queue owned by the current user in a safe folder."""
    try:
        if path.is_symlink() or not path.is_file():
            return False
        getuid = getattr(os, "getuid", None)
        if getuid is None:
            return True
        uid = getuid()
        if path.stat().st_uid != uid:
            return False
        for parent in path.parents[:3]:
            if parent.is_symlink() or parent.stat().st_uid != uid:
                return False
        return True
    except OSError:
        return False


def _status_text(session: ReviewSession, candidate_id: str) -> tuple[str, str]:
    """Human status label and pill signal for one card."""
    decision = session.decision_for(candidate_id)
    state = session.status(candidate_id)
    if state == "open":
        return i18n.t("gui.audit.status.open"), "muted"
    if state == "deferred":
        return i18n.t("gui.audit.status.deferred"), "warn"
    if decision == "accept_fix":
        return i18n.t("gui.audit.status.accepted"), "ok"
    if decision == "allowlist_add":
        return i18n.t("gui.audit.status.allowlisted"), "ok"
    if decision == "reject_keep":
        return i18n.t("gui.audit.status.kept"), "muted"
    return i18n.t("gui.audit.status.decided"), "ok"


# --- compact visual widgets -----------------------------------------------
class _SegmentedProgress(QWidget):
    """Thin stacked bar showing accepted/kept/allowlisted/deferred/open counts."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = "light"
        self._counts: dict[str, int] = {}
        self.setFixedHeight(theme.px(8))
        self.setMinimumWidth(theme.px(72))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self.update()

    def set_counts(self, counts: dict[str, int]) -> None:
        self._counts = dict(counts)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        c = palette.colours(self._theme)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        radius = rect.height() / 2.0
        track = QPainterPath()
        track.addRoundedRect(rect, radius, radius)
        painter.setClipPath(track)
        painter.fillRect(rect, QColor(c["BORDER_SOFT"]))

        total = int(self._counts.get("total", 0) or 0)
        if total > 0:
            x = rect.left()
            segments = (
                ("accept_fix", c["GREEN"]),
                ("allowlist_add", c["ACCENT"]),
                ("reject_keep", c["TEXT_MUTED"]),
                ("defer_review", c["YELLOW"]),
            )
            for key, colour in segments:
                count = int(self._counts.get(key, 0) or 0)
                if count <= 0:
                    continue
                width = rect.width() * (count / total)
                painter.fillRect(QRectF(x, rect.top(), width, rect.height()),
                                 QColor(colour))
                x += width
        painter.end()


class _SplitBar(QWidget):
    """Horizontal ratio bar (used for juror p_fix vs p_keep and fuzzy ratio)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = "light"
        self._value = 0.0
        self._mode = "confidence"
        self.setFixedHeight(theme.px(7))
        self.setMinimumWidth(theme.px(60))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self.update()

    def set_value(self, value: float, mode: str = "confidence") -> None:
        self._value = max(0.0, min(1.0, float(value)))
        self._mode = mode
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        c = palette.colours(self._theme)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        radius = rect.height() / 2.0
        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        painter.setClipPath(clip)
        if self._mode == "similarity":
            painter.fillRect(rect, QColor(c["BORDER_SOFT"]))
            colour = c["ACCENT"] if self._value >= 0.85 else c["YELLOW"]
            painter.fillRect(QRectF(rect.left(), rect.top(),
                                    rect.width() * self._value, rect.height()),
                             QColor(colour))
        else:
            fill_bg = c["RED"] if self._value < 0.35 else (
                c["YELLOW"] if self._value < 0.70 else c["GREEN"])
            painter.fillRect(rect, QColor(c["BORDER_SOFT"]))
            painter.fillRect(QRectF(rect.left(), rect.top(),
                                    rect.width() * self._value, rect.height()),
                             QColor(fill_bg))
        painter.end()


class _QueueItemDelegate(QStyledItemDelegate):
    """Custom card delegate for the review queue and auto-suggestion lists."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = "light"

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name

    def sizeHint(self, _option: QStyleOptionViewItem, _index: QModelIndex) -> QSize:  # noqa: N802
        return QSize(0, theme.px(60))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,  # noqa: N802
              index: QModelIndex) -> None:
        data = index.data(_ITEM_ROLE_DATA)
        if not isinstance(data, dict):
            super().paint(painter, option, index)
            return

        c = palette.colours(self._theme)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        state = str(data.get("state", "open"))
        decision = str(data.get("decision", ""))
        p_fix = data.get("p_fix")
        rule = str(data.get("rule", ""))
        field = str(data.get("field", ""))
        alt = _compact_value(data.get("alt", ""), 34)
        ref = _compact_value(data.get("ref", ""), 34)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        pad_x = theme.px(4)
        pad_y = theme.px(2)
        card = QRectF(option.rect.adjusted(pad_x, pad_y, -pad_x, -pad_y))
        radius = theme.px(6)

        if selected:
            bg = QColor(theme.selection_background(self._theme))
            border = QColor(c["ACCENT"])
            painter.setBrush(bg)
            painter.setPen(QPen(border, 1.0))
            painter.drawRoundedRect(card, radius, radius)
        elif hovered:
            painter.setBrush(QColor(c["SURFACE"]))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(card, radius, radius)
        else:
            # Subtle bottom separator between rows
            painter.setPen(QPen(QColor(c["BORDER_SOFT"]), 1.0))
            painter.drawLine(QRectF(card.left() + theme.px(12), card.bottom() + 1,
                                    card.right() - theme.px(8), card.bottom() + 1).topLeft(),
                             QRectF(card.left() + theme.px(12), card.bottom() + 1,
                                    card.right() - theme.px(8), card.bottom() + 1).topRight())

        # Left status stripe
        stripe_colour = None
        if decision == "accept_fix":
            stripe_colour = c["GREEN"]
        elif decision == "allowlist_add":
            stripe_colour = c["ACCENT"]
        elif decision == "reject_keep":
            stripe_colour = c["TEXT_MUTED"]
        elif state == "deferred":
            stripe_colour = c["YELLOW"]
        elif selected:
            stripe_colour = c["ACCENT"]

        if stripe_colour:
            bar_w = theme.px(3)
            bar = QRectF(card.left() + theme.px(3), card.top() + theme.px(9),
                         bar_w, card.height() - theme.px(18))
            painter.setBrush(QColor(stripe_colour))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(bar, bar_w / 2.0, bar_w / 2.0)

        left = card.left() + theme.px(13)
        right = card.right() - theme.px(10)
        avail_w = max(40.0, right - left)

        # Typography
        app = option.widget.window() if option.widget is not None else None
        base_font = QFont(option.font)
        sizes = theme.font_sizes()
        title_font = QFont(base_font)
        title_font.setPointSizeF(sizes["body"])
        if state == "open" or selected:
            title_font.setBold(True)
        meta_font = QFont(base_font)
        meta_font.setPointSizeF(max(8.5, sizes["small"] - 0.5))

        # Line 1: alt → ref
        painter.setFont(title_font)
        fm_title = QFontMetrics(title_font)
        line1_y = card.top() + theme.px(7)
        line1_h = fm_title.height()
        arrow = " → "
        arrow_w = fm_title.horizontalAdvance(arrow)
        side_max = max(24.0, (avail_w - arrow_w) / 2.0)
        alt_el = fm_title.elidedText(alt, Qt.TextElideMode.ElideRight, int(side_max))
        ref_el = fm_title.elidedText(ref, Qt.TextElideMode.ElideRight, int(side_max))
        alt_w = fm_title.horizontalAdvance(alt_el)

        text_colour = c["TEXT"] if (state == "open" or selected) else c["TEXT_MUTED"]
        ref_colour = c["GREEN"] if (state == "open" and not selected) else text_colour
        if state == "open" and selected:
            ref_colour = c["TEXT"]

        painter.setPen(QColor(text_colour))
        painter.drawText(QRectF(left, line1_y, alt_w + 2, line1_h),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         alt_el)
        painter.setPen(QColor(c["TEXT_FAINT"]))
        painter.drawText(QRectF(left + alt_w, line1_y, arrow_w + 2, line1_h),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         arrow)
        painter.setPen(QColor(ref_colour))
        ref_x = left + alt_w + arrow_w
        painter.drawText(QRectF(ref_x, line1_y, max(10.0, right - ref_x), line1_h),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         ref_el)

        # Line 2: rule · field [status badge]    [mini bar] 88%
        painter.setFont(meta_font)
        fm_meta = QFontMetrics(meta_font)
        line2_y = card.bottom() - fm_meta.height() - theme.px(8)
        line2_h = fm_meta.height()

        p_text = f"{round(float(p_fix) * 100)}%" if isinstance(p_fix, (int, float)) else "–"
        p_w = fm_meta.horizontalAdvance("100%") + theme.px(2)
        bar_w = theme.px(26)
        meter_total = p_w + bar_w + theme.px(6)
        meta_avail = max(40.0, avail_w - meter_total - theme.px(8))

        status_label = str(data.get("status_label", ""))
        badge_str = f" · {status_label}" if (status_label and state != "open") else ""
        meta_text = f"{rule} · {field}{badge_str}"
        meta_el = fm_meta.elidedText(meta_text, Qt.TextElideMode.ElideRight,
                                     int(meta_avail))
        painter.setPen(QColor(c["TEXT_FAINT"]))
        painter.drawText(QRectF(left, line2_y, meta_avail, line2_h),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         meta_el)

        # Right mini confidence bar + percentage
        if isinstance(p_fix, (int, float)):
            p_val = max(0.0, min(1.0, float(p_fix)))
            bar_x = right - p_w - bar_w - theme.px(4)
            bar_h = theme.px(4)
            bar_y = line2_y + (line2_h - bar_h) / 2.0
            track = QRectF(bar_x, bar_y, bar_w, bar_h)
            painter.setBrush(QColor(c["BORDER_SOFT"]))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(track, bar_h / 2.0, bar_h / 2.0)
            fill_colour = c["RED"] if p_val < 0.35 else (
                c["YELLOW"] if p_val < 0.70 else c["GREEN"])
            painter.setBrush(QColor(fill_colour))
            painter.drawRoundedRect(QRectF(bar_x, bar_y, bar_w * p_val, bar_h),
                                    bar_h / 2.0, bar_h / 2.0)

        painter.setPen(QColor(c["TEXT_MUTED"]))
        painter.drawText(QRectF(right - p_w, line2_y, p_w, line2_h),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         p_text)

        painter.restore()
        _ = app


# --- visual calibration dialog -------------------------------------------
class _CalibrationDialog(QDialog):
    """Structured calibration summary matching the CLI numbers."""

    def __init__(self, report: dict, raw_text: str, theme_name: str,
                 mono_font: QFont, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._raw_text = raw_text
        self._theme = theme_name
        self.setWindowTitle(i18n.t("gui.audit.calibration.title"))
        self.resize(theme.px(660), theme.px(520))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px(16), theme.px(16),
                                  theme.px(16), theme.px(14))
        layout.setSpacing(theme.px(12))

        header = QHBoxLayout()
        title = QLabel(i18n.t("gui.audit.calibration.total",
                              count=i18n.format_number(report.get("total", 0))))
        title.setObjectName("Title")
        header.addWidget(title, 1)
        copy_btn = QPushButton(i18n.t("gui.audit.calibration.copy"))
        copy_btn.setObjectName("Compact")
        c = palette.colours(theme_name)
        copy_btn.setIcon(icons.icon("copy", c["TEXT_MUTED"], theme.px(14), theme.px(4)))
        copy_btn.clicked.connect(lambda: QGuiApplication.clipboard().setText(self._raw_text))
        header.addWidget(copy_btn)
        layout.addLayout(header)

        if report.get("insufficient_data"):
            banner = QFrame()
            banner.setObjectName("AuditWarnBanner")
            b_layout = QHBoxLayout(banner)
            b_layout.setContentsMargins(theme.px(12), theme.px(8),
                                        theme.px(12), theme.px(8))
            icon_lbl = QLabel()
            icon_lbl.setPixmap(icons.icon("warning", c["YELLOW"], theme.px(16), 0).pixmap(16, 16))
            b_layout.addWidget(icon_lbl)
            msg = QLabel(str(report.get("message", "")))
            msg.setWordWrap(True)
            b_layout.addWidget(msg, 1)
            layout.addWidget(banner)

        decisions = report.get("decisions") or {}
        bar = _SegmentedProgress()
        bar.set_theme(theme_name)
        bar.set_counts({
            "total": report.get("total", 0),
            "accept_fix": decisions.get("accept_fix", 0),
            "allowlist_add": decisions.get("allowlist_add", 0),
            "reject_keep": decisions.get("reject_keep", 0),
            "defer_review": decisions.get("defer_review", 0),
        })
        layout.addWidget(bar)

        summary_line = QLabel(i18n.t(
            "gui.audit.calibration.counts",
            accept_fix=i18n.format_number(decisions.get("accept_fix", 0)),
            reject_keep=i18n.format_number(decisions.get("reject_keep", 0)),
            allowlist_add=i18n.format_number(decisions.get("allowlist_add", 0)),
            defer_review=i18n.format_number(decisions.get("defer_review", 0)),
        ))
        summary_line.setObjectName("Muted")
        layout.addWidget(summary_line)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(theme.px(12))

        for label_key, data_key in (
            ("gui.audit.calibration.by_rule", "by_rule"),
            ("gui.audit.calibration.by_bucket", "p_fix_buckets"),
        ):
            mapping = report.get(data_key) or {}
            if not mapping:
                continue
            section = QLabel(i18n.t(label_key))
            section.setObjectName("Section")
            body_layout.addWidget(section)
            table = self._build_table(mapping, mono_font)
            body_layout.addWidget(table)

        body_layout.addStretch(1)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(
            i18n.t("gui.button.close"))
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    @staticmethod
    def _build_table(mapping: dict[str, dict], mono_font: QFont) -> QTableWidget:
        table = QTableWidget(len(mapping), 6)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.verticalHeader().setVisible(False)
        table.setHorizontalHeaderLabels([
            i18n.t("gui.audit.calibration.col_key"),
            i18n.t("gui.audit.calibration.col_total"),
            i18n.t("gui.audit.calibration.col_accept"),
            i18n.t("gui.audit.calibration.col_keep"),
            i18n.t("gui.audit.calibration.col_allowlist"),
            i18n.t("gui.audit.calibration.col_defer"),
        ])
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, 6):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        for row_idx, (key, counts) in enumerate(mapping.items()):
            total = sum(int(v) for v in counts.values())
            vals = (
                key,
                str(total),
                str(counts.get("accept_fix", 0)),
                str(counts.get("reject_keep", 0)),
                str(counts.get("allowlist_add", 0)),
                str(counts.get("defer_review", 0)),
            )
            for col_idx, text in enumerate(vals):
                item = QTableWidgetItem(text)
                if col_idx == 0:
                    item.setFont(mono_font)
                else:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                          | Qt.AlignmentFlag.AlignVCenter)
                table.setItem(row_idx, col_idx, item)
        row_h = theme.px(28)
        table.verticalHeader().setDefaultSectionSize(row_h)
        table.setFixedHeight(min(theme.px(220),
                                 theme.px(32) + row_h * max(1, len(mapping))))
        return table


# --- main page ------------------------------------------------------------
class AuditReviewPage(QWidget):
    """Review queue, auto-suggestion view and calibration, read-only on media."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._theme = palette.resolve_theme()
        self.session: ReviewSession | None = None
        self._filtered: list[dict] = []
        self._current_id = ""
        self._chosen_prefill = ""
        self._auto_items: list[dict] = []
        self._translations: list[tuple[QWidget, str, str]] = []
        self._symbol_buttons: list[tuple[QPushButton, str]] = []
        self._iconed_buttons: list[tuple[QPushButton, str, int, int, str]] = []
        self._options_manual = False
        self._options_expanded = True
        self._filters_expanded = False
        self._show_spaces = True
        self._build()
        self.retranslate()
        self._refresh_icons()
        if not os.environ.get(_STATE_VARIABLE):
            QTimer.singleShot(0, self._autoload_default_queue)

    # --- construction -----------------------------------------------------
    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.px(8))

        # Slim single-line top toolbar
        header = QHBoxLayout()
        header.setSpacing(theme.px(10))
        self._title = self._tlabel("gui.tab.audit", "Title")
        self._title.setSizePolicy(QSizePolicy.Policy.Fixed,
                                  QSizePolicy.Policy.Preferred)
        header.addWidget(self._title)

        self._view_switch = SegmentedControl(variant="segment")
        self._view_switch.addItem(i18n.t("gui.audit.view.review"), "review")
        self._view_switch.addItem(i18n.t("gui.audit.view.auto"), "auto")
        self._view_switch.setSizePolicy(QSizePolicy.Policy.Fixed,
                                        QSizePolicy.Policy.Fixed)
        self._view_switch.setMinimumWidth(self._view_switch.sizeHint().width())
        self._view_switch.currentIndexChanged.connect(self._on_view_changed)
        header.addWidget(self._view_switch)

        header.addStretch(1)

        self._open_button = self._tbutton("gui.audit.queue.open", "Compact")
        self._decorate(self._open_button, "folder", 14, 4)
        self._open_button.setToolTip(i18n.t("gui.audit.queue.placeholder"))
        self._open_button.clicked.connect(self._choose_queue)
        header.addWidget(self._open_button)

        self._reload_button = self._icon_button("refresh", "gui.button.refresh")
        self._reload_button.clicked.connect(self._reload_from_fields)
        header.addWidget(self._reload_button)

        self.calibration_button = self._tbutton("gui.audit.calibration.show", "Compact")
        self._decorate(self.calibration_button, "chart", 14, 4)
        self.calibration_button.clicked.connect(self.show_calibration_dialog)
        header.addWidget(self.calibration_button)

        self._options_button = self._tbutton("gui.audit.options.toggle", "Compact")
        self._options_button.setCheckable(True)
        self._options_button.setChecked(True)
        self._decorate(self._options_button, "sliders", 14, 4)
        self._options_button.clicked.connect(self._toggle_options)
        header.addWidget(self._options_button)
        layout.addLayout(header)

        progress_row = QHBoxLayout()
        progress_row.setSpacing(theme.px(10))
        self._progress_bar = _SegmentedProgress()
        self._progress_bar.set_theme(self._theme)
        self._progress_bar.setMinimumWidth(theme.px(80))
        self._progress_bar.setMaximumWidth(theme.px(200))
        progress_row.addWidget(self._progress_bar)
        self._progress_label = QLabel("")
        self._progress_label.setObjectName("Muted")
        progress_row.addWidget(self._progress_label)
        self._counts_label = QLabel("")
        self._counts_label.setObjectName("Faint")
        self._counts_label.setWordWrap(True)
        progress_row.addWidget(self._counts_label, 1)
        layout.addLayout(progress_row)

        self._error_label = QLabel("")
        self._error_label.setObjectName("Muted")
        self._error_label.setWordWrap(True)
        self._error_label.setVisible(False)
        layout.addWidget(self._error_label)

        # Collapsible compact setup/info strip (paths + summary + juror info)
        self._options_panel = self._build_setup_strip()
        layout.addWidget(self._options_panel)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_review_view())
        self._stack.addWidget(self._build_auto_view())
        layout.addWidget(self._stack, 1)

    def _build_setup_strip(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("AuditSetupStrip")
        grid = QVBoxLayout(panel)
        grid.setContentsMargins(theme.px(12), theme.px(8),
                                theme.px(12), theme.px(8))
        grid.setSpacing(theme.px(6))

        paths_row = QHBoxLayout()
        paths_row.setSpacing(theme.px(10))
        self._queue_edit = PathEdit("file")
        self._feedback_edit = PathEdit("file")
        self._proposal_edit = PathEdit("file")
        self._queue_edit.setPlaceholderText(i18n.t("gui.audit.queue.placeholder"))
        self._queue_edit.returnPressed.connect(self._reload_from_fields)
        self._feedback_edit.editingFinished.connect(self._apply_output_paths)
        self._proposal_edit.editingFinished.connect(self._apply_output_paths)

        for edit, key, tip_key in (
            (self._queue_edit, "gui.audit.queue.label", "gui.audit.queue.placeholder"),
            (self._feedback_edit, "gui.audit.feedback", "gui.audit.feedback.tip"),
            (self._proposal_edit, "gui.audit.proposal", "gui.audit.proposal.tip"),
        ):
            edit.setMinimumWidth(theme.px(90))
            edit.setFixedHeight(theme.px(30))
            cell = QVBoxLayout()
            cell.setSpacing(theme.px(2))
            lbl = self._tlabel(key, "Faint")
            lbl.setToolTip(i18n.t(tip_key))
            cell.addWidget(lbl)
            cell.addWidget(edit)
            paths_row.addLayout(cell, 1)
        grid.addLayout(paths_row)

        info_row = QHBoxLayout()
        info_row.setSpacing(theme.px(12))
        self._summary_label = QLabel("")
        self._summary_label.setObjectName("Faint")
        self._summary_label.setWordWrap(True)
        self._summary_label.setVisible(False)
        info_row.addWidget(self._summary_label, 1)

        self._connection_label = QLabel("")
        self._connection_label.setObjectName("Faint")
        self._connection_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._connection_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._connection_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        info_row.addWidget(self._connection_label, 1)
        grid.addLayout(info_row)
        return panel

    def _build_review_view(self) -> QWidget:
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(theme.px(5))
        splitter.setChildrenCollapsible(False)

        # Left master pane: search + status chips + collapsible filters + cards
        left = QWidget()
        left.setObjectName("Card")
        left.setMinimumWidth(theme.px(268))
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, theme.px(8), 0)
        left_layout.setSpacing(theme.px(6))

        self._search = QLineEdit()
        self._search.setClearButtonEnabled(True)
        self._search.setFixedHeight(theme.px(32))
        self._search.setPlaceholderText(i18n.t("gui.audit.search.placeholder"))
        self._search_action = QAction(self._search)
        self._search.addAction(self._search_action,
                               QLineEdit.ActionPosition.LeadingPosition)
        self._search.textChanged.connect(self._refresh_list)
        left_layout.addWidget(self._search)

        # Quick status filter chips
        chip_row = QHBoxLayout()
        chip_row.setSpacing(theme.px(3))
        self._status_chips: dict[str, QPushButton] = {}
        for value, key in _STATUS_CHIPS:
            btn = QPushButton(i18n.t(key))
            btn.setObjectName("Chip")
            btn.setCheckable(True)
            btn.setChecked(value == "all")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, v=value: self._select_status_chip(v))
            chip_row.addWidget(btn)
            self._status_chips[value] = btn
        chip_row.addStretch(1)
        left_layout.addLayout(chip_row)

        # Compact filter drawer toggle + reset + card count
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(theme.px(6))
        self._filter_toggle = QPushButton(i18n.t("gui.audit.filter.toggle"))
        self._filter_toggle.setObjectName("Quiet")
        self._filter_toggle.setCheckable(True)
        self._filter_toggle.setChecked(False)
        self._filter_toggle.setFixedHeight(theme.px(26))
        self._filter_toggle.clicked.connect(self._toggle_filters_drawer)
        filter_bar.addWidget(self._filter_toggle)

        self._reset_button = self._tbutton("gui.audit.filter.reset", "Quiet")
        self._reset_button.setFixedHeight(theme.px(26))
        self._reset_button.clicked.connect(self._reset_filters)
        self._reset_button.setVisible(False)
        filter_bar.addWidget(self._reset_button)

        filter_bar.addStretch(1)
        self._list_count = QLabel("")
        self._list_count.setObjectName("Faint")
        filter_bar.addWidget(self._list_count)
        left_layout.addLayout(filter_bar)

        # Collapsible 2x3 filter grid inside the left pane
        self._filter_drawer = QFrame()
        self._filter_drawer.setObjectName("AuditBox")
        drawer_grid = QGridLayout(self._filter_drawer)
        drawer_grid.setContentsMargins(theme.px(8), theme.px(8),
                                       theme.px(8), theme.px(8))
        drawer_grid.setHorizontalSpacing(theme.px(8))
        drawer_grid.setVerticalSpacing(theme.px(6))

        self._status_filter = Combo()
        self._rule_filter = Combo()
        self._field_filter = Combo()
        self._juror_filter = Combo()
        self._codepoint_filter = Combo()
        self._sort_filter = Combo()

        filter_cells = (
            (0, 0, "gui.audit.filter.status", self._status_filter),
            (0, 1, "gui.audit.filter.sort", self._sort_filter),
            (1, 0, "gui.audit.filter.rule", self._rule_filter),
            (1, 1, "gui.audit.filter.field", self._field_filter),
            (2, 0, "gui.audit.filter.juror", self._juror_filter),
            (2, 1, "gui.audit.filter.codepoint", self._codepoint_filter),
        )
        for r, col, key, widget in filter_cells:
            widget.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            widget.setMinimumContentsLength(6)
            widget.setFixedHeight(theme.px(30))
            widget.currentIndexChanged.connect(self._on_filter_combo_changed)
            widget.currentTextChanged.connect(widget.setToolTip)
            cell = QVBoxLayout()
            cell.setSpacing(theme.px(2))
            cell.addWidget(self._tlabel(key, "Faint"))
            cell.addWidget(widget)
            drawer_grid.addLayout(cell, r, col)
        drawer_grid.setColumnStretch(0, 1)
        drawer_grid.setColumnStretch(1, 1)
        self._filter_drawer.setVisible(False)
        left_layout.addWidget(self._filter_drawer)

        self._card_delegate = _QueueItemDelegate(self)
        self._card_delegate.set_theme(self._theme)
        self._card_list = QListWidget()
        self._card_list.setObjectName("AuditList")
        self._card_list.setItemDelegate(self._card_delegate)
        self._card_list.setAlternatingRowColors(False)
        self._card_list.setUniformItemSizes(True)
        self._card_list.setMouseTracking(True)
        self._card_list.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._card_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._card_list.currentItemChanged.connect(self._on_current_changed)
        self._card_list.installEventFilter(self)
        left_layout.addWidget(self._card_list, 1)

        self._empty_list_label = QLabel("")
        self._empty_list_label.setObjectName("Faint")
        self._empty_list_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_list_label.setWordWrap(True)
        self._empty_list_label.setVisible(False)
        left_layout.addWidget(self._empty_list_label)

        splitter.addWidget(left)
        splitter.addWidget(self._build_detail_pane())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([theme.px(330), theme.px(750)])
        layout.addWidget(splitter, 1)
        return view

    def _build_detail_pane(self) -> QWidget:
        pane = QWidget()
        pane.setObjectName("Card")
        outer = QVBoxLayout(pane)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._detail_scroll = QScrollArea()
        self._detail_scroll.setWidgetResizable(True)
        self._detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._detail_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        detail = QWidget()
        detail.setObjectName("Card")
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(theme.px(16), theme.px(4),
                                         theme.px(10), theme.px(12))
        detail_layout.setSpacing(theme.px(10))

        # Header: rule + field chip + status pill + navigation icons
        head_row = QHBoxLayout()
        head_row.setSpacing(theme.px(8))
        self._detail_title = QLabel("")
        self._detail_title.setObjectName("Title")
        self._detail_title.setWordWrap(True)
        self._detail_field_chip = QLabel("")
        self._detail_field_chip.setObjectName("AuditMetaChip")
        self._detail_field_chip.setVisible(False)
        self._detail_pill = Pill("", "muted")
        self.prev_button = self._icon_button("arrow_up", "gui.audit.action.previous")
        self.prev_button.clicked.connect(lambda: self.step(-1))
        self.next_button = self._icon_button("arrow_down", "gui.audit.action.next")
        self.next_button.clicked.connect(lambda: self.step(1))
        self.next_open_button = self._icon_button(
            "skip_forward", "gui.audit.action.next_open")
        self.next_open_button.clicked.connect(self.jump_to_next_open)
        head_row.addWidget(self._detail_title)
        head_row.addWidget(self._detail_field_chip)
        head_row.addStretch(1)
        head_row.addWidget(self._detail_pill)
        head_row.addWidget(self.prev_button)
        head_row.addWidget(self.next_button)
        head_row.addWidget(self.next_open_button)
        detail_layout.addLayout(head_row)

        self._detail_meta = QLabel("")
        self._detail_meta.setObjectName("Muted")
        self._detail_meta.setWordWrap(True)
        self._detail_meta.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self._detail_meta)

        # Hero Diff Card (character-level inline diff)
        diff_box = QFrame()
        diff_box.setObjectName("AuditHeroBox")
        diff_layout = QVBoxLayout(diff_box)
        diff_layout.setContentsMargins(theme.px(14), theme.px(12),
                                       theme.px(14), theme.px(12))
        diff_layout.setSpacing(theme.px(8))

        diff_head = QHBoxLayout()
        diff_head.setSpacing(theme.px(6))
        diff_head.addWidget(self._tlabel("gui.audit.detail.diff", "AuditCardTitle"))
        diff_head.addStretch(1)
        self._ws_toggle = self._tbutton("gui.audit.detail.whitespace", "Chip")
        self._ws_toggle.setCheckable(True)
        self._ws_toggle.setChecked(True)
        self._ws_toggle.setToolTip(i18n.t("gui.audit.detail.whitespace.tip"))
        self._ws_toggle.clicked.connect(self._toggle_spaces)
        diff_head.addWidget(self._ws_toggle)
        diff_layout.addLayout(diff_head)

        alt_row = QHBoxLayout()
        alt_row.setSpacing(theme.px(10))
        alt_tag = QLabel("ALT")
        alt_tag.setObjectName("AuditAltTag")
        alt_tag.setFixedWidth(theme.px(42))
        alt_tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._detail_alt = QLabel("")
        self._detail_alt.setTextFormat(Qt.TextFormat.RichText)
        self._detail_alt.setWordWrap(True)
        self._detail_alt.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._copy_alt_btn = self._icon_button("copy", "gui.audit.detail.copy_alt")
        self._copy_alt_btn.clicked.connect(lambda: self._copy_field("alt"))
        alt_row.addWidget(alt_tag, 0, Qt.AlignmentFlag.AlignTop)
        alt_row.addWidget(self._detail_alt, 1)
        alt_row.addWidget(self._copy_alt_btn, 0, Qt.AlignmentFlag.AlignTop)
        diff_layout.addLayout(alt_row)

        ref_row = QHBoxLayout()
        ref_row.setSpacing(theme.px(10))
        ref_tag = QLabel("REF")
        ref_tag.setObjectName("AuditRefTag")
        ref_tag.setFixedWidth(theme.px(42))
        ref_tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._detail_ref = QLabel("")
        self._detail_ref.setTextFormat(Qt.TextFormat.RichText)
        self._detail_ref.setWordWrap(True)
        self._detail_ref.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._copy_ref_btn = self._icon_button("copy", "gui.audit.detail.copy_ref")
        self._copy_ref_btn.clicked.connect(lambda: self._copy_field("ref"))
        ref_row.addWidget(ref_tag, 0, Qt.AlignmentFlag.AlignTop)
        ref_row.addWidget(self._detail_ref, 1)
        ref_row.addWidget(self._copy_ref_btn, 0, Qt.AlignmentFlag.AlignTop)
        diff_layout.addLayout(ref_row)

        # Kept for compatibility; hidden visually since diff lines already show spaces
        self._detail_visible = QLabel("")
        self._detail_visible.setVisible(False)

        self._diff_divider = QFrame()
        self._diff_divider.setObjectName("AuditDivider")
        self._diff_divider.setFixedHeight(1)
        diff_layout.addWidget(self._diff_divider)

        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(theme.px(10))
        self._similarity_title = self._tlabel("gui.audit.detail.similarity", "Faint")
        self._similarity_bar = _SplitBar()
        self._similarity_bar.set_theme(self._theme)
        self._similarity_bar.setMaximumWidth(theme.px(140))
        self._detail_ratio = QLabel("")
        self._detail_ratio.setObjectName("Muted")
        metrics_row.addWidget(self._similarity_title)
        metrics_row.addWidget(self._similarity_bar)
        metrics_row.addWidget(self._detail_ratio)
        metrics_row.addStretch(1)
        self._pfix_chip = QLabel("")
        self._pfix_chip.setObjectName("AuditMetaChip")
        metrics_row.addWidget(self._pfix_chip)
        diff_layout.addLayout(metrics_row)

        self._codepoint_section = QWidget()
        self._codepoint_section.setStyleSheet("background: transparent;")
        cp_layout = QVBoxLayout(self._codepoint_section)
        cp_layout.setContentsMargins(0, theme.px(2), 0, 0)
        cp_layout.setSpacing(theme.px(4))
        cp_layout.addWidget(self._tlabel("gui.audit.detail.codepoints", "Faint"))
        self._detail_diff = QLabel("")
        self._detail_diff.setTextFormat(Qt.TextFormat.RichText)
        self._detail_diff.setWordWrap(True)
        self._detail_diff.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        cp_layout.addWidget(self._detail_diff)
        diff_layout.addWidget(self._codepoint_section)

        detail_layout.addWidget(diff_box)

        # Juror assessment card
        self._juror_box = QFrame()
        self._juror_box.setObjectName("AuditBox")
        juror_layout = QVBoxLayout(self._juror_box)
        juror_layout.setContentsMargins(theme.px(14), theme.px(10),
                                        theme.px(14), theme.px(10))
        juror_layout.setSpacing(theme.px(6))

        juror_head = QHBoxLayout()
        juror_head.setSpacing(theme.px(8))
        juror_head.addWidget(self._tlabel("gui.audit.detail.juror", "AuditCardTitle"))
        self._juror_pill = Pill("", "muted")
        self._juror_pill.setVisible(False)
        juror_head.addWidget(self._juror_pill)
        juror_head.addStretch(1)
        self._juror_model = QLabel("")
        self._juror_model.setObjectName("AuditMetaChip")
        self._juror_model.setVisible(False)
        juror_head.addWidget(self._juror_model)
        juror_layout.addLayout(juror_head)

        self._juror_meter_row = QWidget()
        self._juror_meter_row.setStyleSheet("background: transparent;")
        meter_layout = QHBoxLayout(self._juror_meter_row)
        meter_layout.setContentsMargins(0, 0, 0, 0)
        meter_layout.setSpacing(theme.px(8))
        self._juror_fix_lbl = QLabel("")
        self._juror_fix_lbl.setObjectName("Muted")
        self._juror_bar = _SplitBar()
        self._juror_bar.set_theme(self._theme)
        self._juror_keep_lbl = QLabel("")
        self._juror_keep_lbl.setObjectName("Faint")
        meter_layout.addWidget(self._juror_fix_lbl)
        meter_layout.addWidget(self._juror_bar, 1)
        meter_layout.addWidget(self._juror_keep_lbl)
        juror_layout.addWidget(self._juror_meter_row)

        self._detail_juror = QLabel("")
        self._detail_juror.setWordWrap(True)
        self._detail_juror.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        juror_layout.addWidget(self._detail_juror)

        self._juror_tech = QLabel("")
        self._juror_tech.setObjectName("Faint")
        self._juror_tech.setWordWrap(True)
        self._juror_tech.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        juror_layout.addWidget(self._juror_tech)
        detail_layout.addWidget(self._juror_box)

        # Evidence & context card
        evidence_box = QFrame()
        evidence_box.setObjectName("AuditBox")
        evidence_layout = QVBoxLayout(evidence_box)
        evidence_layout.setContentsMargins(theme.px(14), theme.px(10),
                                            theme.px(14), theme.px(10))
        evidence_layout.setSpacing(theme.px(6))
        evidence_layout.addWidget(
            self._tlabel("gui.audit.detail.evidence", "AuditCardTitle"))

        self._evidence_chips = QHBoxLayout()
        self._evidence_chips.setSpacing(theme.px(6))
        self._chip_alt_cnt = QLabel("")
        self._chip_alt_cnt.setObjectName("AuditMetaChip")
        self._chip_ref_cnt = QLabel("")
        self._chip_ref_cnt.setObjectName("AuditMetaChip")
        self._chip_affected = QLabel("")
        self._chip_affected.setObjectName("AuditMetaChip")
        self._chip_support = QLabel("")
        self._chip_support.setObjectName("AuditMetaChip")
        for chip in (self._chip_alt_cnt, self._chip_ref_cnt,
                     self._chip_affected, self._chip_support):
            self._evidence_chips.addWidget(chip)
        self._evidence_chips.addStretch(1)
        evidence_layout.addLayout(self._evidence_chips)

        self._detail_evidence = QLabel("")
        self._detail_evidence.setObjectName("Muted")
        self._detail_evidence.setWordWrap(True)
        self._detail_evidence.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        evidence_layout.addWidget(self._detail_evidence)
        detail_layout.addWidget(evidence_box)
        detail_layout.addStretch(1)

        self._detail_scroll.setWidget(detail)
        outer.addWidget(self._detail_scroll, 1)

        # Properly padded sticky decision footer
        self._footer = QFrame()
        self._footer.setObjectName("AuditFooter")
        footer = self._footer
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(theme.px(12), theme.px(9),
                                         theme.px(12), theme.px(9))
        footer_layout.setSpacing(theme.px(7))

        decision_row = QHBoxLayout()
        decision_row.setSpacing(theme.px(6))
        chosen_label = self._tlabel("gui.audit.detail.chosen", "Faint")
        self.chosen_edit = QLineEdit()
        self.chosen_edit.setFixedHeight(theme.px(32))
        self.chosen_edit.setPlaceholderText(
            i18n.t("gui.audit.detail.chosen.placeholder"))

        self._use_ref_btn = self._tbutton("gui.audit.detail.use_ref", "Chip")
        self._use_ref_btn.setToolTip(i18n.t("gui.audit.detail.use_ref.tip"))
        self._use_ref_btn.clicked.connect(lambda: self._fill_chosen("ref"))
        self._use_alt_btn = self._tbutton("gui.audit.detail.use_alt", "Chip")
        self._use_alt_btn.setToolTip(i18n.t("gui.audit.detail.use_alt.tip"))
        self._use_alt_btn.clicked.connect(lambda: self._fill_chosen("alt"))

        note_label = self._tlabel("gui.audit.detail.note", "Faint")
        self.note_edit = QLineEdit()
        self.note_edit.setFixedHeight(theme.px(32))
        self.note_edit.setPlaceholderText(i18n.t("gui.audit.detail.note.placeholder"))
        decision_row.addWidget(chosen_label)
        decision_row.addWidget(self.chosen_edit, 2)
        decision_row.addWidget(self._use_ref_btn)
        decision_row.addWidget(self._use_alt_btn)
        decision_row.addSpacing(theme.px(6))
        decision_row.addWidget(note_label)
        decision_row.addWidget(self.note_edit, 1)
        footer_layout.addLayout(decision_row)

        actions = QHBoxLayout()
        actions.setSpacing(theme.px(5))
        self.accept_button = self._tbutton("gui.audit.action.accept", "Primary")
        self._decorate(self.accept_button, "check", 13, 3, role="accent_text")
        self.accept_button.clicked.connect(
            lambda: self.decide_current("accept_fix"))

        self.keep_button = self._tbutton("gui.audit.action.keep", "KeyBtn")
        self._decorate(self.keep_button, "close", 13, 3)
        self.keep_button.clicked.connect(
            lambda: self.decide_current("reject_keep"))

        self.allowlist_button = self._tbutton("gui.audit.action.allowlist", "KeyBtn")
        self._decorate(self.allowlist_button, "shield", 13, 3)
        self.allowlist_button.clicked.connect(self._prompt_allowlist_scope)

        self.defer_button = self._tbutton("gui.audit.action.defer", "Quiet")
        self._decorate(self.defer_button, "clock", 13, 3)
        self.defer_button.clicked.connect(
            lambda: self.decide_current("defer_review"))

        self.undo_button = self._tbutton("gui.audit.action.undo", "Quiet")
        self._decorate(self.undo_button, "undo", 13, 3)
        self.undo_button.clicked.connect(self.undo_last)

        for button in (self.accept_button, self.keep_button,
                       self.allowlist_button, self.defer_button, self.undo_button):
            button.setSizePolicy(QSizePolicy.Policy.Preferred,
                                 QSizePolicy.Policy.Fixed)
        self._compact_footer = False
        actions.addWidget(self.accept_button)
        actions.addWidget(self.keep_button)
        actions.addWidget(self.allowlist_button)
        actions.addWidget(self.defer_button)
        actions.addStretch(1)
        actions.addWidget(self.undo_button)
        footer_layout.addLayout(actions)
        outer.addWidget(footer)
        return pane

    def _build_auto_view(self) -> QWidget:
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.px(8))
        row = QHBoxLayout()
        row.setSpacing(theme.px(8))
        badge = QLabel(i18n.t("gui.audit.auto.readonly"))
        badge.setObjectName("AuditOkChip")
        row.addWidget(badge)
        self._auto_path_label = QLabel("")
        self._auto_path_label.setObjectName("Faint")
        self._auto_path_label.setWordWrap(True)
        self._auto_reload_button = self._icon_button("refresh", "gui.button.refresh")
        self._auto_reload_button.clicked.connect(self.load_auto_suggest)
        row.addWidget(self._auto_path_label, 1)
        row.addWidget(self._auto_reload_button)
        layout.addLayout(row)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(theme.px(5))
        splitter.setChildrenCollapsible(False)

        self._auto_delegate = _QueueItemDelegate(self)
        self._auto_delegate.set_theme(self._theme)
        self._auto_list = QListWidget()
        self._auto_list.setObjectName("AuditList")
        self._auto_list.setItemDelegate(self._auto_delegate)
        self._auto_list.setUniformItemSizes(True)
        self._auto_list.setMouseTracking(True)
        self._auto_list.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._auto_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._auto_list.currentRowChanged.connect(self._show_auto_detail)

        auto_scroll = QScrollArea()
        auto_scroll.setWidgetResizable(True)
        auto_scroll.setFrameShape(QFrame.Shape.NoFrame)
        auto_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        auto_body = QWidget()
        auto_body.setObjectName("Card")
        auto_layout = QVBoxLayout(auto_body)
        auto_layout.setContentsMargins(theme.px(16), theme.px(4),
                                       theme.px(10), theme.px(12))
        auto_layout.setSpacing(theme.px(10))

        self._auto_title = QLabel("")
        self._auto_title.setObjectName("Title")
        self._auto_title.setWordWrap(True)
        auto_layout.addWidget(self._auto_title)

        auto_diff_box = QFrame()
        auto_diff_box.setObjectName("AuditHeroBox")
        ad_layout = QVBoxLayout(auto_diff_box)
        ad_layout.setContentsMargins(theme.px(14), theme.px(12),
                                     theme.px(14), theme.px(12))
        ad_layout.setSpacing(theme.px(8))
        ad_alt_row = QHBoxLayout()
        a_tag = QLabel("ALT")
        a_tag.setObjectName("AuditAltTag")
        a_tag.setFixedWidth(theme.px(42))
        a_tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._auto_alt = QLabel("")
        self._auto_alt.setTextFormat(Qt.TextFormat.RichText)
        self._auto_alt.setWordWrap(True)
        self._auto_alt.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        ad_alt_row.addWidget(a_tag, 0, Qt.AlignmentFlag.AlignTop)
        ad_alt_row.addWidget(self._auto_alt, 1)
        ad_layout.addLayout(ad_alt_row)
        ad_ref_row = QHBoxLayout()
        r_tag = QLabel("REF")
        r_tag.setObjectName("AuditRefTag")
        r_tag.setFixedWidth(theme.px(42))
        r_tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._auto_ref = QLabel("")
        self._auto_ref.setTextFormat(Qt.TextFormat.RichText)
        self._auto_ref.setWordWrap(True)
        self._auto_ref.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        ad_ref_row.addWidget(r_tag, 0, Qt.AlignmentFlag.AlignTop)
        ad_ref_row.addWidget(self._auto_ref, 1)
        ad_layout.addLayout(ad_ref_row)
        auto_layout.addWidget(auto_diff_box)

        auto_ev = QFrame()
        auto_ev.setObjectName("AuditBox")
        ae_layout = QVBoxLayout(auto_ev)
        ae_layout.setContentsMargins(theme.px(14), theme.px(10),
                                     theme.px(14), theme.px(10))
        self._auto_detail = QLabel("")
        self._auto_detail.setObjectName("Muted")
        self._auto_detail.setWordWrap(True)
        self._auto_detail.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        ae_layout.addWidget(self._auto_detail)
        auto_layout.addWidget(auto_ev)
        auto_layout.addStretch(1)

        auto_scroll.setWidget(auto_body)
        splitter.addWidget(self._auto_list)
        splitter.addWidget(auto_scroll)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([theme.px(330), theme.px(750)])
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
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._translations.append((button, key, "button"))
        return button

    def _icon_button(self, icon_name: str, tip_key: str) -> QPushButton:
        button = QPushButton("")
        button.setObjectName("IconBtn")
        button.setFixedSize(theme.px(30), theme.px(30))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(i18n.t(tip_key))
        button.setAccessibleName(i18n.t(tip_key))
        self._symbol_buttons.append((button, tip_key))
        self._iconed_buttons.append((button, icon_name, 14, 0, "muted"))
        return button

    def _decorate(self, button: QPushButton, icon_name: str,
                  size: int = 14, gap: int = 5, role: str = "muted") -> None:
        self._iconed_buttons.append((button, icon_name, size, gap, role))

    def _refresh_icons(self) -> None:
        c = palette.colours(self._theme)
        for button, name, size, gap, role in self._iconed_buttons:
            colour = c["ACCENT_TEXT"] if role == "accent_text" else c["TEXT_MUTED"]
            edge = theme.px(size)
            pad = theme.px(gap)
            button.setIcon(icons.icon(name, colour, edge, pad))
            button.setIconSize(QSize(edge + pad, edge))
        if hasattr(self, "_search_action"):
            self._search_action.setIcon(
                icons.icon("search", c["TEXT_FAINT"], theme.px(14), 0))

    @staticmethod
    def _mono_font(role: str = "body") -> QFont:
        app = QApplication.instance()
        fonts = theme.app_fonts(app) if app is not None else theme.fonts()
        font = QFont(fonts["mono"])
        sizes = theme.font_sizes()
        font.setPointSizeF(sizes.get(role, sizes["small"]))
        return font

    def _apply_fonts(self) -> None:
        app = QApplication.instance()
        fonts = theme.app_fonts(app) if app is not None else theme.fonts()
        self._title.setFont(fonts["title"])
        self._detail_title.setFont(fonts["title"])
        self._auto_title.setFont(fonts["title"])
        mono = self._mono_font("body")
        for label in (self._detail_alt, self._detail_ref,
                      self._auto_alt, self._auto_ref):
            label.setFont(mono)
        self._detail_diff.setFont(self._mono_font("small"))

    def _set_error(self, message: str) -> None:
        self._error_label.setText(message)
        self._error_label.setVisible(bool(message))

    def _clear_error(self) -> None:
        self._error_label.setText("")
        self._error_label.setVisible(False)

    def _update_options_button(self) -> None:
        self._options_button.setText(i18n.t("gui.audit.options.toggle"))
        self._options_button.setToolTip(i18n.t("gui.audit.options.tip"))
        self._view_switch.setMinimumWidth(0)
        self._view_switch.setMinimumWidth(self._view_switch.sizeHint().width())

    def _set_options_visible(self, expanded: bool) -> None:
        self._options_expanded = bool(expanded)
        self._options_panel.setVisible(self._options_expanded)
        self._options_button.blockSignals(True)
        self._options_button.setChecked(self._options_expanded)
        self._options_button.blockSignals(False)
        self._update_options_button()

    def _toggle_options(self, checked: bool) -> None:
        self._options_manual = True
        self._set_options_visible(checked)

    def _toggle_filters_drawer(self, checked: bool) -> None:
        self._filters_expanded = bool(checked)
        self._filter_drawer.setVisible(self._filters_expanded)
        self._update_filter_toggle_label()

    def _toggle_spaces(self, checked: bool) -> None:
        self._show_spaces = bool(checked)
        self._show_current_detail()

    def _fill_chosen(self, which: str) -> None:
        item = self.current_item()
        if item is None:
            return
        self.chosen_edit.setText(str(item.get(which, "") or ""))

    def _copy_field(self, field: str) -> None:
        item = self.current_item()
        if item is None:
            return
        QGuiApplication.clipboard().setText(str(item.get(field, "") or ""))

    def _update_action_labels(self) -> None:
        compact = (hasattr(self, "_footer") and self._footer.width() > 0
                   and self._footer.width() < theme.px(520))
        pairs = (
            (self.accept_button, "gui.audit.action.accept", " A"),
            (self.keep_button, "gui.audit.action.keep", " K"),
            (self.allowlist_button, "gui.audit.action.allowlist", " W"),
            (self.defer_button, "gui.audit.action.defer", " S"),
            (self.undo_button, "gui.audit.action.undo", " Z"),
        )
        for button, key, suffix in pairs:
            text = i18n.t(key)
            if compact:
                text = text.replace(suffix, "")
            button.setText(text)
        self._compact_footer = compact

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        if (not self._options_manual and hasattr(self, "_options_panel")
                and hasattr(self, "_options_button") and self.height() > 0):
            want = self.height() >= theme.px(560)
            if want != self._options_expanded:
                self._set_options_visible(want)
        if hasattr(self, "_footer"):
            self._update_action_labels()

    def set_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self._progress_bar.set_theme(theme_name)
        self._similarity_bar.set_theme(theme_name)
        self._juror_bar.set_theme(theme_name)
        self._card_delegate.set_theme(theme_name)
        self._auto_delegate.set_theme(theme_name)
        self._card_list.viewport().update()
        self._auto_list.viewport().update()
        self._apply_fonts()
        self._refresh_icons()
        self._show_current_detail()
        if self._auto_items and self._auto_list.currentRow() >= 0:
            self._show_auto_detail(self._auto_list.currentRow())

    # --- loading / defaults ----------------------------------------------
    @staticmethod
    def _settings_store() -> QSettings:
        return QSettings("Sortiton", "SortitonQt")

    def _stored_queue_path(self) -> str:
        if os.environ.get(_STATE_VARIABLE):
            return ""
        value = self._settings_store().value(_QUEUE_SETTING, "")
        return str(value).strip() if value is not None else ""

    def _save_queue_path(self, path: Path) -> None:
        if os.environ.get(_STATE_VARIABLE):
            return
        self._settings_store().setValue(_QUEUE_SETTING, str(path))

    def _default_queue_path(self) -> Path | None:
        env = os.environ.get(_QUEUE_ENV, "").strip()
        if env:
            return Path(env).expanduser()
        stored = self._stored_queue_path()
        if stored:
            return Path(stored).expanduser()
        repo = Path(__file__).resolve().parents[2]
        candidates = (
            (repo / "audit-out" / "review_queue.jsonl", False),
            (Path.cwd() / "audit-out" / "review_queue.jsonl", False),
            (Path.cwd() / "review_queue.jsonl", False),
            (Path.home() / "Musik" / "review_queue.jsonl", False),
            (_KNOWN_QUEUE, True),
        )
        for candidate, local_only in candidates:
            if local_only:
                if _safe_local_queue(candidate):
                    return candidate
            elif candidate.is_file():
                return candidate
        return None

    @staticmethod
    def _set_path_text(edit: QLineEdit, path: str | Path) -> None:
        text = str(path)
        edit.setText(text)
        edit.setCursorPosition(0)
        edit.setToolTip(text)

    def _prefill_queue_paths(self, path: Path) -> None:
        self._set_path_text(self._queue_edit, path)
        parent = path.parent
        self._set_path_text(self._feedback_edit, parent / "feedback.jsonl")
        self._set_path_text(self._proposal_edit,
                            parent / "allowlist.proposed.toml")

    def _autoload_default_queue(self) -> None:
        if self.session is not None:
            return
        path = self._default_queue_path()
        if path is None:
            return
        self._prefill_queue_paths(path)
        if path.is_file():
            self.load_queue(path)

    def load_queue(self, path: str | Path) -> bool:
        """Open one review queue and resume from the sibling feedback file."""
        candidate = Path(str(path)).expanduser()
        try:
            session = ReviewSession(candidate)
        except (OSError, ValueError) as exc:
            self._set_error(str(exc))
            return False
        self.session = session
        self._set_path_text(self._queue_edit, candidate)
        self._set_path_text(self._feedback_edit, session.feedback_path)
        self._set_path_text(self._proposal_edit, session.proposal_path)
        self._auto_path_label.setText(i18n.t("gui.audit.auto.path",
                                             path=str(session.auto_suggest_path)))
        self._clear_error()
        self._current_id = ""
        self._populate_filter_options()
        self._refresh_list()
        self._update_progress()
        self._update_summary_label()
        self._update_connection_label()
        self._save_queue_path(candidate)
        self._auto_items = []
        self._auto_list.clear()
        self._auto_title.setText("")
        self._auto_alt.setText("–")
        self._auto_ref.setText("–")
        self._auto_detail.setText("")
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
            new_feedback = Path(feedback).expanduser() if feedback else None
            new_proposal = Path(proposal).expanduser() if proposal else None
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
        self._set_path_text(self._feedback_edit, self.session.feedback_path)
        self._set_path_text(self._proposal_edit, self.session.proposal_path)
        if changed:
            chosen = self.chosen_edit.text()
            prefill = self._chosen_prefill
            note = self.note_edit.text()
            current = self._current_id
            self._refresh_list()
            if current and self._current_id == current:
                self._chosen_prefill = prefill
                self.chosen_edit.setText(chosen)
                self.note_edit.setText(note)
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
            entry = QListWidgetItem()
            entry.setData(Qt.ItemDataRole.UserRole, index)
            entry.setData(_ITEM_ROLE_DATA, {
                "state": "open",
                "decision": "",
                "status_label": "",
                "p_fix": item.get("p_fix"),
                "rule": item.get("rule", ""),
                "field": item.get("field", ""),
                "alt": item.get("alt", ""),
                "ref": item.get("ref", ""),
            })
            entry.setToolTip(
                f"{item.get('rule', '')} · {item.get('field', '')}\n"
                f"alt: {item.get('alt', '')}\nref: {item.get('ref', '')}")
            self._auto_list.addItem(entry)
        self._auto_list.blockSignals(False)
        if self._auto_items:
            self._auto_list.setCurrentRow(0)
            self._show_auto_detail(0)
        else:
            self._auto_title.setText("")
            self._auto_alt.setText("–")
            self._auto_ref.setText("–")
            self._auto_detail.setText(i18n.t("gui.audit.auto.empty"))

    def _show_auto_detail(self, row: int) -> None:
        if row < 0 or row >= len(self._auto_items):
            self._auto_title.setText("")
            self._auto_alt.setText("–")
            self._auto_ref.setText("–")
            self._auto_detail.setText("")
            return
        item = self._auto_items[row]
        self._auto_title.setText(f"{item.get('rule', '')} · {item.get('field', '')}")
        alt_html, ref_html = diff_markup(
            str(item.get("alt", "")), str(item.get("ref", "")),
            self._theme, show_spaces=self._show_spaces)
        self._auto_alt.setText(alt_html)
        self._auto_ref.setText(ref_html)
        paths = "\n".join(f"• {path}" for path in item.get("paths", [])[:5]) or "–"
        p_fix = item.get("p_fix")
        p_str = f"{round(float(p_fix) * 100)}%" if isinstance(p_fix, (int, float)) else "–"
        self._auto_detail.setText(
            f"p_fix: {p_str}\n"
            f"{item.get('reason', '')}\n\n"
            f"{i18n.t('gui.audit.auto.paths')}:\n{paths}".strip())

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
        self._sync_status_chips()
        self._update_filter_toggle_label()

    def _active_filter_count(self) -> int:
        count = 0
        if (self._rule_filter.currentData() or ""):
            count += 1
        if (self._field_filter.currentData() or ""):
            count += 1
        if (self._juror_filter.currentData() or "all") != "all":
            count += 1
        if (self._codepoint_filter.currentData() or ""):
            count += 1
        if (self._sort_filter.currentData() or "queue") != "queue":
            count += 1
        return count

    def _update_filter_toggle_label(self) -> None:
        active = self._active_filter_count()
        arrow = " ▾" if self._filters_expanded else " ▸"
        if active:
            self._filter_toggle.setText(
                i18n.t("gui.audit.filter.toggle_active", count=active) + arrow)
        else:
            self._filter_toggle.setText(i18n.t("gui.audit.filter.toggle") + arrow)
        any_filter = bool(active or (self._status_filter.currentData() or "all") != "all"
                          or self._search.text().strip())
        self._reset_button.setVisible(any_filter)

    def _select_status_chip(self, status: str) -> None:
        idx = self._status_filter.findData(status)
        if idx >= 0:
            self._status_filter.blockSignals(True)
            self._status_filter.setCurrentIndex(idx)
            self._status_filter.blockSignals(False)
        self._sync_status_chips()
        self._refresh_list()

    def _sync_status_chips(self) -> None:
        current = str(self._status_filter.currentData() or "all")
        counts = self.session.counts() if self.session is not None else {}
        for value, key in _STATUS_CHIPS:
            btn = self._status_chips[value]
            btn.blockSignals(True)
            btn.setChecked(value == current)
            btn.blockSignals(False)
            label = i18n.t(key)
            if self.session is not None and value in ("open", "decided", "deferred"):
                num = counts.get(value, 0)
                if num > 0 or value == "open":
                    label = f"{label} {num}"
            btn.setText(label)

    def _on_filter_combo_changed(self, _index: int) -> None:
        self._sync_status_chips()
        self._refresh_list()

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
        self._sync_status_chips()
        self._refresh_list()

    def _refresh_list(self) -> None:
        self._update_filter_toggle_label()
        if self.session is None:
            self._filtered = []
            self._card_list.clear()
            self._list_count.setText("")
            self._empty_list_label.setVisible(False)
            self._show_current_detail()
            return
        self._filtered = self.session.filtered(**self._filter_values())
        previous = self._current_id
        self._card_list.blockSignals(True)
        self._card_list.clear()
        for item in self._filtered:
            cid = item.get("candidate_id", "")
            state = self.session.status(cid)
            decision = self.session.decision_for(cid)
            status_label, _sig = _status_text(self.session, cid)
            p_fix = item.get("p_fix")
            p_text = f"{round(float(p_fix) * 100)}%" if isinstance(p_fix, (int, float)) else "–"
            entry = QListWidgetItem()
            entry.setData(Qt.ItemDataRole.UserRole, cid)
            entry.setData(_ITEM_ROLE_DATA, {
                "state": state,
                "decision": decision,
                "status_label": status_label,
                "p_fix": p_fix,
                "rule": item.get("rule", ""),
                "field": item.get("field", ""),
                "alt": item.get("alt", ""),
                "ref": item.get("ref", ""),
            })
            tip = (f"{item.get('rule', '')} · {item.get('field', '')} · p_fix={p_text}\n"
                   f"ALT: {item.get('alt', '')}\nREF: {item.get('ref', '')}\n"
                   f"{item.get('reason', '')}")
            if state != "open":
                tip = f"{status_label} ({decision}) · {tip}"
            entry.setToolTip(tip)
            self._card_list.addItem(entry)
        self._card_list.blockSignals(False)
        self._list_count.setText(i18n.t(
            "gui.audit.cards.count",
            shown=i18n.format_number(len(self._filtered)),
            total=i18n.format_number(len(self.session.items))))
        has_rows = bool(self._filtered)
        self._empty_list_label.setText(i18n.t("gui.audit.cards.empty"))
        self._empty_list_label.setVisible(bool(self.session.items) and not has_rows)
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

    def _visible_markup(self, value: object) -> str:
        text = str(value or "")
        if not text:
            return "–"
        colours = palette.colours(self._theme)
        accent = colours["ACCENT"]
        danger = colours["DANGER"]
        parts: list[str] = []
        for char in text:
            symbol, kind = _visible_char(char)
            if kind == "text":
                parts.append(html.escape(symbol))
                continue
            colour = accent if kind == "space" else danger
            parts.append(
                f'<span style="color:{colour}; font-weight:bold">'
                f"{html.escape(symbol)}</span>")
        return "".join(parts)

    def _codepoints_markup(self, item: dict) -> str:
        entries = special_codepoints(item)
        if not entries:
            return ""
        dc = theme.diff_colours(self._theme)
        c = palette.colours(self._theme)
        rows: list[str] = []
        for code, name, glyph in entries[:12]:
            rows.append(
                f'<span style="background:{dc["muted_bg"]}; color:{c["TEXT"]};'
                f' font-weight:bold;">&nbsp;{html.escape(code)}&nbsp;</span>'
                f'&nbsp;<span style="color:{c["TEXT_MUTED"]};">'
                f'{html.escape(name)}</span>'
                f'&nbsp;&nbsp;<span style="background:{dc["warn_bg"]};'
                f' color:{dc["warn_fg"]}; font-weight:bold;">'
                f'&nbsp;{html.escape(glyph)}&nbsp;</span>')
        if len(entries) > 12:
            rows.append(
                f'<span style="color:{c["TEXT_FAINT"]};">'
                f'{html.escape(i18n.t("gui.audit.codepoints.more", count=len(entries) - 12))}'
                f'</span>')
        return "<br>".join(rows)

    def _show_current_detail(self) -> None:
        item = self.current_item()
        has_item = self.session is not None and item is not None
        for button in (self.accept_button, self.keep_button,
                       self.allowlist_button, self.defer_button,
                       self._use_ref_btn, self._use_alt_btn,
                       self._copy_alt_btn, self._copy_ref_btn):
            button.setEnabled(has_item)
        self.chosen_edit.setEnabled(has_item)
        self.note_edit.setEnabled(has_item)
        self.undo_button.setEnabled(bool(self.session and self.session.feedback_rows))

        if not has_item:
            self._detail_title.setText(i18n.t("gui.audit.detail.empty"))
            self._detail_field_chip.setVisible(False)
            self._detail_pill.set_text("", "muted")
            self._detail_meta.setText(i18n.t("gui.audit.detail.empty_hint"))
            self._detail_alt.setText("–")
            self._detail_ref.setText("–")
            self._detail_visible.setText("–")
            self._diff_divider.setVisible(False)
            self._similarity_title.setVisible(False)
            self._similarity_bar.setVisible(False)
            self._detail_ratio.setText("")
            self._pfix_chip.setVisible(False)
            self._codepoint_section.setVisible(False)
            self._detail_diff.setText("")
            self._juror_pill.setVisible(False)
            self._juror_model.setVisible(False)
            self._juror_meter_row.setVisible(False)
            self._detail_juror.setText(i18n.t("gui.audit.detail.juror.empty"))
            self._detail_juror.setObjectName("Faint")
            self._juror_tech.setVisible(False)
            for chip in (self._chip_alt_cnt, self._chip_ref_cnt,
                         self._chip_affected, self._chip_support):
                chip.setVisible(False)
            self._detail_evidence.setText("")
            self._chosen_prefill = ""
            self.chosen_edit.clear()
            self.note_edit.clear()
            return

        assert self.session is not None and item is not None
        cid = item.get("candidate_id", "")
        status_text, signal = _status_text(self.session, cid)
        self._detail_title.setText(str(item.get("rule", "")))
        self._detail_field_chip.setText(str(item.get("field", "")))
        self._detail_field_chip.setVisible(bool(item.get("field")))
        self._detail_pill.set_text(status_text, signal)

        reason = str(item.get("reason", "") or "").strip()
        zone = str(item.get("zone", "") or "")
        meta_parts = []
        if reason:
            meta_parts.append(reason)
        meta_bits = []
        if zone:
            meta_bits.append(f"zone: {zone}")
        meta_bits.append(f"id: {cid[:12]}")
        self._detail_meta.setText(
            (" · ".join(meta_parts) + "   " if meta_parts else "")
            + f"({' · '.join(meta_bits)})")
        self._detail_meta.setToolTip(f"candidate_id: {cid}\nzone: {zone}\n{reason}")

        alt = str(item.get("alt", ""))
        ref = str(item.get("ref", ""))
        alt_html, ref_html = diff_markup(
            alt, ref, self._theme, show_spaces=self._show_spaces)
        self._detail_alt.setText(alt_html)
        self._detail_ref.setText(ref_html)
        self._detail_visible.setText(
            f"ALT: {self._visible_markup(alt)}<br>"
            f"REF: {self._visible_markup(ref)}")

        ratio = fuzzy_ratio(item)
        p_fix = item.get("p_fix")
        has_metrics = (ratio is not None) or isinstance(p_fix, (int, float))
        if ratio is not None:
            self._similarity_title.setVisible(True)
            self._similarity_bar.setVisible(True)
            self._similarity_bar.set_value(ratio, mode="similarity")
            self._detail_ratio.setText(f"{ratio * 100:.1f}%")
        else:
            self._similarity_title.setVisible(False)
            self._similarity_bar.setVisible(False)
            self._detail_ratio.setText("")
        if isinstance(p_fix, (int, float)):
            self._pfix_chip.setText(f"p_fix {round(float(p_fix) * 100)}%")
            self._pfix_chip.setVisible(True)
        else:
            self._pfix_chip.setVisible(False)

        cp_html = self._codepoints_markup(item)
        self._detail_diff.setText(cp_html)
        self._codepoint_section.setVisible(bool(cp_html))
        self._diff_divider.setVisible(bool(has_metrics or cp_html))

        # Juror card
        juror = item.get("juror")
        c = palette.colours(self._theme)
        if isinstance(juror, dict) and juror:
            decision = str(juror.get("decision", "") or "").lower()
            j_sig = {"fix": "ok", "keep": "warn",
                     "uncertain": "muted", "review": "warn"}.get(decision, "muted")
            self._juror_pill.set_text(decision or "–", j_sig)
            self._juror_pill.setVisible(True)

            raw = juror.get("raw") if isinstance(juror.get("raw"), dict) else {}
            model = str(juror.get("model") or raw.get("model") or "")
            self._juror_model.setText(model)
            self._juror_model.setVisible(bool(model))

            jp_fix = juror.get("p_fix")
            jp_keep = juror.get("p_keep")
            if jp_keep is None and isinstance(jp_fix, (int, float)):
                jp_keep = max(0.0, min(1.0, 1.0 - float(jp_fix)))
            if isinstance(jp_fix, (int, float)):
                fix_pct = round(float(jp_fix) * 100)
                keep_pct = round(float(jp_keep) * 100) if isinstance(jp_keep, (int, float)) else 100 - fix_pct
                self._juror_fix_lbl.setText(
                    i18n.t("gui.audit.detail.juror.fix_pct", pct=fix_pct))
                self._juror_keep_lbl.setText(
                    i18n.t("gui.audit.detail.juror.keep_pct", pct=keep_pct))
                self._juror_bar.set_value(float(jp_fix), mode="confidence")
                self._juror_meter_row.setVisible(True)
            else:
                self._juror_meter_row.setVisible(False)

            j_reason = str(juror.get("reason", "") or "").strip()
            j_error = juror.get("error")
            if j_reason:
                self._detail_juror.setText(f"„{j_reason}“" if i18n.get_language() == "de"
                                           else f"“{j_reason}”")
                self._detail_juror.setObjectName("")
            else:
                self._detail_juror.setText("")
            self._detail_juror.style().unpolish(self._detail_juror)
            self._detail_juror.style().polish(self._detail_juror)

            tech_bits = []
            if juror.get("preferred") or raw.get("preferred"):
                tech_bits.append(f"preferred: {juror.get('preferred', raw.get('preferred'))}")
            if juror.get("probability_source"):
                tech_bits.append(f"source: {juror.get('probability_source')}")
            if juror.get("log_margin") is not None:
                tech_bits.append(f"log_margin: {juror.get('log_margin')}")
            usage = juror.get("usage") if isinstance(juror.get("usage"), dict) else None
            if usage:
                tech_bits.append(
                    f"tokens: {usage.get('total_tokens', '–')} "
                    f"({usage.get('prompt_tokens', '–')}/{usage.get('completion_tokens', '–')})")
            tech_text = " · ".join(tech_bits)
            if j_error:
                tech_text += (f"\n" if tech_text else "") + f"error: {j_error}"
                self._juror_tech.setStyleSheet(f"color: {c['RED']};")
            else:
                self._juror_tech.setStyleSheet("")
            self._juror_tech.setText(tech_text)
            self._juror_tech.setVisible(bool(tech_text))
        else:
            self._juror_pill.setVisible(False)
            self._juror_model.setVisible(False)
            self._juror_meter_row.setVisible(False)
            self._juror_tech.setVisible(False)
            self._detail_juror.setObjectName("Faint")
            self._detail_juror.setText(i18n.t("gui.audit.detail.juror.empty"))
            self._detail_juror.style().unpolish(self._detail_juror)
            self._detail_juror.style().polish(self._detail_juror)

        # Evidence chips & paths
        affected = item.get("affected_count", len(item.get("paths") or []))
        support = str(item.get("path_supports", "n/a"))
        self._chip_alt_cnt.setText(
            i18n.t("gui.audit.detail.evidence.alt_count",
                   count=item.get("alt_count", 0)))
        self._chip_ref_cnt.setText(
            i18n.t("gui.audit.detail.evidence.ref_count",
                   count=item.get("ref_count", 0)))
        self._chip_affected.setText(
            i18n.t("gui.audit.detail.evidence.affected", count=affected))
        self._chip_support.setText(
            i18n.t("gui.audit.detail.evidence.path_supports", support=support))
        support_name = (
            "AuditOkChip" if support == "ref"
            else "AuditWarnChip" if support == "alt"
            else "AuditMetaChip"
        )
        self._chip_support.setObjectName(support_name)
        self._chip_support.style().unpolish(self._chip_support)
        self._chip_support.style().polish(self._chip_support)
        for chip in (self._chip_alt_cnt, self._chip_ref_cnt,
                     self._chip_affected, self._chip_support):
            chip.setVisible(True)

        context = item.get("context") or {}
        context_text = " · ".join(f"{key}: {value}"
                                  for key, value in sorted(context.items()))
        paths = item.get("example_paths") or item.get("paths") or []
        path_lines = "\n".join(f"• {path}" for path in paths[:5]) or "–"
        ev_parts = []
        if context_text:
            ev_parts.append(context_text)
        ev_parts.append(f"{i18n.t('gui.audit.detail.paths')}:\n{path_lines}")
        self._detail_evidence.setText("\n\n".join(ev_parts))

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

    # --- progress / connection -------------------------------------------
    def _update_progress(self) -> None:
        if self.session is None:
            self._progress_bar.set_counts({})
            self._progress_label.setText("")
            self._counts_label.setText("")
            self._counts_label.setToolTip("")
            self._sync_status_chips()
            return
        counts = self.session.counts()
        self._progress_bar.set_counts(counts)
        self._progress_label.setText(i18n.t(
            "gui.audit.progress",
            decided=i18n.format_number(counts["decided"]),
            total=i18n.format_number(counts["total"])))
        fmt = {
            "accept_fix": i18n.format_number(counts["accept_fix"]),
            "reject_keep": i18n.format_number(counts["reject_keep"]),
            "allowlist_add": i18n.format_number(counts["allowlist_add"]),
            "defer_review": i18n.format_number(counts["defer_review"]),
            "open": i18n.format_number(counts["open"]),
        }
        self._counts_label.setText(i18n.t("gui.audit.counts", **fmt))
        self._counts_label.setToolTip(i18n.t("gui.audit.counts.tip", **fmt))
        self._sync_status_chips()
        self.undo_button.setEnabled(bool(self.session.feedback_rows))

    def _update_summary_label(self) -> None:
        if self.session is None:
            self._summary_label.setText("")
            self._summary_label.setToolTip("")
            self._summary_label.setVisible(False)
            return
        try:
            data = json.loads(self.session.summary_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        if not isinstance(data, dict):
            self._summary_label.setText("")
            self._summary_label.setToolTip("")
            self._summary_label.setVisible(False)
            return
        zones = data.get("zones")
        zones = zones if isinstance(zones, dict) else {}
        zone_text = ", ".join(
            f"{key}={i18n.format_number(value) if isinstance(value, int) else value}"
            for key, value in zones.items()) or "–"
        source = _short(data.get("source", "–"), 28)
        backend = data.get("tag_backend") or "–"
        review = i18n.format_number(zones.get("review", 0))
        text = i18n.t(
            "gui.audit.summary",
            source=source,
            rows=i18n.t_count("gui.audit.summary.rows", data.get("rows", 0)),
            candidates=i18n.t_count("gui.audit.summary.candidates",
                                    data.get("candidates_total", 0)),
            review=review,
            backend=backend,
        )
        warning = data.get("tag_backend_warning")
        if warning:
            text += " · ! " + str(warning)
        full = i18n.t(
            "gui.audit.summary.full",
            source=data.get("source", "–"),
            zones=zone_text,
            backend=backend,
        )
        if warning:
            full += " · ! " + str(warning)
        self._summary_label.setText(text)
        self._summary_label.setToolTip(full)
        self._summary_label.setVisible(True)

    def _update_connection_label(self) -> None:
        try:
            rules = load_rules()
        except (OSError, ValueError):
            self._connection_label.setText("")
            self._connection_label.setToolTip("")
            return
        cfg = rules.get("juror", {})
        endpoint = cfg.get("endpoint") or cfg.get("base_url") or "–"
        model = cfg.get("model", "–")
        key_env = cfg.get("api_key_env", "–")
        full = i18n.t(
            "gui.audit.connection",
            endpoint=endpoint, model=model, key_env=key_env)
        self._connection_label.setText(i18n.t(
            "gui.audit.connection.short",
            endpoint=endpoint, model=model, key_env=key_env))
        self._connection_label.setToolTip(full)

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
        target_id = self._current_id
        chosen_text = self.chosen_edit.text()
        prefill = self._chosen_prefill
        note = self.note_edit.text().strip()
        if not self._apply_output_paths():
            return None
        item = self.session.by_id.get(target_id)
        if item is None:
            return None
        chosen = self._chosen_value_for(decision, item, chosen_text, prefill)
        try:
            row = self.session.record(target_id, decision,
                                      chosen_value=chosen, note=note, scope=scope)
        except (OSError, ValueError, KeyError) as exc:
            self._set_error(str(exc))
            return None
        self._clear_error()
        self._refresh_list()
        self._update_progress()
        self._select_next_open(target_id)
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
        """Open a clean styled dropdown menu to pick the allowlist scope."""
        if self.current_item() is None:
            return
        menu = QMenu(self)
        title = QAction(i18n.t("gui.audit.scope.prompt"), menu)
        title.setEnabled(False)
        menu.addAction(title)
        menu.addSeparator()
        for idx, (value, key) in enumerate(_SCOPE_KEYS, start=1):
            action = menu.addAction(f"&{idx}  {i18n.t(key)}")
            action.setData(value)
        pos = self.allowlist_button.mapToGlobal(
            QPoint(0, -menu.sizeHint().height()))
        chosen = menu.exec(pos)
        if chosen is not None and chosen.data():
            self.decide_current("allowlist_add", scope=str(chosen.data()))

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
        report = self.session.calibration()
        dialog = _CalibrationDialog(
            report, format_calibration(report), self._theme,
            self._mono_font("small"), self)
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
        self._apply_fonts()
        self._view_switch.setItemText(0, i18n.t("gui.audit.view.review"))
        self._view_switch.setItemText(1, i18n.t("gui.audit.view.auto"))
        for widget, key, _kind in self._translations:
            widget.setText(i18n.t(key))
        self._update_options_button()
        self._update_filter_toggle_label()
        self._update_action_labels()
        for button, key in self._symbol_buttons:
            button.setToolTip(i18n.t(key))
            button.setAccessibleName(i18n.t(key))
        self.accept_button.setToolTip(i18n.t("gui.audit.action.accept.tip"))
        self.keep_button.setToolTip(i18n.t("gui.audit.action.keep.tip"))
        self.allowlist_button.setToolTip(i18n.t("gui.audit.action.allowlist.tip"))
        self.defer_button.setToolTip(i18n.t("gui.audit.action.defer.tip"))
        self.undo_button.setToolTip(i18n.t("gui.audit.action.undo.tip"))
        self._ws_toggle.setToolTip(i18n.t("gui.audit.detail.whitespace.tip"))
        self._use_ref_btn.setToolTip(i18n.t("gui.audit.detail.use_ref.tip"))
        self._use_alt_btn.setToolTip(i18n.t("gui.audit.detail.use_alt.tip"))
        self._queue_edit.setPlaceholderText(i18n.t("gui.audit.queue.placeholder"))
        self._search.setPlaceholderText(i18n.t("gui.audit.search.placeholder"))
        self.chosen_edit.setPlaceholderText(i18n.t("gui.audit.detail.chosen.placeholder"))
        self.note_edit.setPlaceholderText(i18n.t("gui.audit.detail.note.placeholder"))
        self._populate_filter_options()
        self._refresh_list()
        self._update_progress()
        self._update_summary_label()
        self._update_connection_label()
        if self.session is not None:
            self._auto_path_label.setText(i18n.t(
                "gui.audit.auto.path", path=str(self.session.auto_suggest_path)))


__all__ = ["AuditReviewPage", "codepoint_lines", "diff_markup", "fuzzy_ratio",
           "special_codepoints", "visible_text"]
