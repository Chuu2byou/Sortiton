"""Qt styling: the shared palette as a Qt style sheet.

The colours come from :mod:`sortiton.palette`.  The metrics follow the VS
Code design language:
comfortable controls, soft corners, flat surfaces, underlined navigation tabs
and quiet secondary buttons.

Qt already scales logical pixels when the desktop scale is set.  On top of that
the window grows a little with very large desktops (WQHD, 4K, ultrawide) so it
does not look tiny when the desktop runs at 100 %.  ``SORTITON_QT_SCALE``
overrides that extra scale, for example ``1.25``.
"""

from __future__ import annotations

import math
import os

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

from .. import palette

#: Logical point sizes of the type scale at 100 %.
#: :func:`font_sizes` multiplies them by the UI scale.
BASE_FONT_SIZES = {"small": 10, "body": 11, "label": 10, "title": 15, "section": 12}
#: Kept for callers that only need the base type scale.
FONT_SIZES = BASE_FONT_SIZES

#: Height of buttons, inputs and dropdowns in logical pixels at 100 %.
CONTROL_HEIGHT = 36
#: Corner radius of controls, chips and cards at 100 %.
CONTROL_RADIUS = 8

#: Extra UI scale on top of the desktop scale (``1.0`` means unchanged).
SCALE_VARIABLE = "SORTITON_QT_SCALE"

#: Extra scale used by the automatic desktop-size detection.
UI_SCALE = 1.0

_MIN_SCALE, _MAX_SCALE = 1.0, 3.0
_MAX_AUTO_SCALE = 1.35
_REFERENCE_AREA = 1920 * 1080


def _clamp(value: float) -> float:
    """Keep a user or automatic scale inside the supported range."""
    return min(max(value, _MIN_SCALE), _MAX_SCALE)


def scale_for_desktop(width: int, height: int) -> float:
    """A modest extra scale for large logical desktops.

    The desktop scale is already applied by Qt, so this only looks at the
    remaining logical area.  A 1920 x 1080 desktop stays at ``1.0``; WQHD ends
    up near ``1.12`` and a 4K desktop at ``1.35``.  That keeps text comfortable
    when a large monitor runs at 100 % without scaling fonts twice on a desktop
    that already uses 150 % or 200 %.
    """
    if width <= 0 or height <= 0:
        return 1.0
    ratio = math.sqrt((width * height) / _REFERENCE_AREA)
    if ratio <= 1.0:
        return 1.0
    return min(1.0 + (ratio - 1.0) * 0.35, _MAX_AUTO_SCALE)


def _environment_scale() -> float:
    """The ``SORTITON_QT_SCALE`` override, or ``0.0`` when it is not set."""
    raw = os.environ.get(SCALE_VARIABLE, "").strip().replace(",", ".")
    if not raw:
        return 0.0
    try:
        value = float(raw)
    except ValueError:
        return 0.0
    return _clamp(value) if value > 0 else 0.0


def resolve_scale(app: QApplication | None = None) -> float:
    """The effective extra UI scale: environment override or desktop size."""
    override = _environment_scale()
    if override > 0:
        return override
    screen = app.primaryScreen() if app is not None else QApplication.primaryScreen()
    if screen is None:
        return 1.0
    area = screen.availableGeometry()
    return scale_for_desktop(area.width(), area.height())


def ui_scale(app: QApplication | None = None) -> float:
    """The scale installed by :func:`apply` (never ``0``)."""
    if app is not None:
        stored = app.property("sortiton_scale")
        if stored:
            return float(stored)
    return UI_SCALE


def pxf(value: float, scale: float | None = None) -> float:
    """A design pixel value as a float at the active UI scale."""
    return float(value) * (UI_SCALE if scale is None else float(scale))


def px(value: float, scale: float | None = None) -> int:
    """A design pixel value as a whole logical pixel (``px(12)`` at 125 % -> 15)."""
    if value == 0:
        return 0
    return max(1, int(round(pxf(value, scale))))


def font_sizes(scale: float | None = None) -> dict[str, float]:
    """The type scale in points, rounded to half a point."""
    factor = UI_SCALE if scale is None else float(scale)
    return {role: round(size * factor * 2) / 2
            for role, size in BASE_FONT_SIZES.items()}


def control_height(scale: float | None = None) -> int:
    """Height of buttons, inputs and dropdowns at the active UI scale."""
    return px(CONTROL_HEIGHT, scale)


def _family(candidates: tuple[str, ...], fallback: str) -> str:
    """The first installed font family of ``candidates``."""
    present = {name.lower() for name in QFontDatabase.families()}
    for name in candidates:
        if name.lower() in present:
            return name
    return fallback


def fonts(scale: float | None = None) -> dict[str, QFont]:
    """The font set of the window, resolved once per process."""
    family = _family(palette.FONT_CANDIDATES, QApplication.font().family())
    mono = _family(palette.MONO_CANDIDATES, "monospace")
    sizes = font_sizes(scale)
    result = {}
    for role, size in sizes.items():
        font = QFont(family)
        font.setPointSizeF(size)
        if role in ("label", "title", "section"):
            font.setBold(True)
        result[role] = font
    mono_font = QFont(mono)
    mono_font.setPointSizeF(sizes["small"])
    result["mono"] = mono_font
    return result


def _rgb(colour: str) -> tuple[int, int, int]:
    """``#RRGGBB`` as an ``(r, g, b)`` tuple."""
    text = colour.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def blend(base: str, tint: str, amount: float) -> str:
    """Mix ``tint`` into ``base`` (``amount`` 0..1) and return ``#RRGGBB``."""
    base_rgb, tint_rgb = _rgb(base), _rgb(tint)
    mixed = [round(b + (t - b) * amount) for b, t in zip(base_rgb, tint_rgb)]
    return "#{:02X}{:02X}{:02X}".format(*mixed)


def selection_background(theme: str) -> str:
    """A selected row: accent tint, clearly apart from card and alternate row."""
    c = palette.colours(theme)
    return blend(c["CARD"], c["ACCENT"], 0.24 if theme == "dark" else 0.12)


def diff_colours(theme: str) -> dict[str, str]:
    """Semantic background/foreground tints for inline character-level diffs."""
    c = palette.colours(theme)
    dark = theme == "dark"
    return {
        "del_bg": blend(c["CARD"], c["RED"], 0.30 if dark else 0.16),
        "del_fg": c["RED"],
        "add_bg": blend(c["CARD"], c["GREEN"], 0.28 if dark else 0.16),
        "add_fg": c["GREEN"],
        "space_bg": blend(c["CARD"], c["ACCENT"], 0.24 if dark else 0.13),
        "space_fg": c["ACCENT"],
        "ctrl_bg": blend(c["CARD"], c["RED"], 0.30 if dark else 0.16),
        "ctrl_fg": c["RED"],
        "warn_bg": blend(c["CARD"], c["YELLOW"], 0.24 if dark else 0.14),
        "warn_fg": c["YELLOW"],
        "ok_bg": blend(c["CARD"], c["GREEN"], 0.22 if dark else 0.14),
        "muted_bg": blend(c["CARD"], c["TEXT_MUTED"], 0.18 if dark else 0.10),
    }


def style_sheet(theme: str, scale: float | None = None) -> str:
    """Build the style sheet for ``theme`` (``light`` or ``dark``)."""
    c = palette.colours(theme)
    factor = UI_SCALE if scale is None else float(scale)

    def p(value: float) -> int:
        return px(value, factor)

    sizes = font_sizes(factor)
    radius = p(CONTROL_RADIUS)
    # Qt adds padding and the border to min-height, so subtract both to make
    # the complete control exactly CONTROL_HEIGHT tall at every scale.
    control_body = p(CONTROL_HEIGHT) - 2 * p(4) - 2
    ok_bg = blend(c["CARD"], c["GREEN"], 0.16)
    warn_bg = blend(c["CARD"], c["YELLOW"], 0.16)
    muted_bg = blend(c["CARD"], c["TEXT_MUTED"], 0.12)
    selected_bg = selection_background(theme)
    return f"""
    QWidget {{
        background: {c['BACKGROUND']};
        color: {c['TEXT']};
    }}
    QWidget#Card, QFrame#Card {{
        background: {c['CARD']};
        border: none;
    }}
    QWidget#Pane {{ background: {c['BACKGROUND']}; }}
    QLabel {{ background: transparent; }}
    QLabel#Muted {{ color: {c['TEXT_MUTED']}; }}
    QLabel#Faint {{ color: {c['TEXT_FAINT']}; }}
    QLabel#Section {{
        color: {c['TEXT']};
        font-weight: bold;
        font-size: {sizes['section']}pt;
    }}
    QFrame#AuditBox {{
        background: {c['SURFACE']};
        border: 1px solid {c['BORDER_SOFT']};
        border-radius: {radius}px;
    }}
    QFrame#AuditHeroBox {{
        background: {c['CARD']};
        border: 1px solid {c['BORDER']};
        border-radius: {radius}px;
    }}
    QFrame#AuditWarnBanner {{
        background: {warn_bg};
        border: 1px solid {c['YELLOW']};
        border-radius: {radius}px;
    }}
    QFrame#AuditSetupStrip {{
        background: {c['SURFACE']};
        border: 1px solid {c['BORDER_SOFT']};
        border-radius: {radius}px;
    }}
    QFrame#AuditFooter {{
        background: {c['CARD']};
        border-top: 1px solid {c['BORDER']};
    }}
    QFrame#AuditDivider {{ background: {c['BORDER_SOFT']}; border: none; max-height: 1px; }}
    QLabel#AuditAltTag {{
        background: {blend(c['CARD'], c['RED'], 0.26 if theme == 'dark' else 0.14)};
        color: {c['RED']};
        font-weight: bold;
        border-radius: {p(4)}px;
        padding: {p(2)}px {p(6)}px;
    }}
    QLabel#AuditRefTag {{
        background: {ok_bg};
        color: {c['GREEN']};
        font-weight: bold;
        border-radius: {p(4)}px;
        padding: {p(2)}px {p(6)}px;
    }}
    QLabel#AuditMetaChip {{
        background: {muted_bg};
        color: {c['TEXT_MUTED']};
        border-radius: {p(4)}px;
        padding: {p(2)}px {p(7)}px;
    }}
    QLabel#AuditWarnChip {{
        background: {warn_bg};
        color: {c['YELLOW']};
        border-radius: {p(4)}px;
        padding: {p(2)}px {p(7)}px;
    }}
    QLabel#AuditOkChip {{
        background: {ok_bg};
        color: {c['GREEN']};
        border-radius: {p(4)}px;
        padding: {p(2)}px {p(7)}px;
    }}
    QLabel#AuditCardTitle {{
        color: {c['TEXT_MUTED']};
        font-weight: bold;
        font-size: {sizes['label']}pt;
    }}
    QListWidget#AuditList {{
        background: {c['CARD']};
        border: 1px solid {c['BORDER_SOFT']};
        border-radius: {radius}px;
        outline: none;
        padding: {p(2)}px;
    }}
    QListWidget#AuditList::item {{
        border: none;
        padding: 0;
        background: transparent;
    }}
    QListWidget#AuditList::item:selected {{
        background: transparent;
        color: {c['TEXT']};
    }}
    QPushButton#Chip {{
        background: {c['SURFACE']};
        border: 1px solid {c['BORDER_SOFT']};
        border-radius: {p(6)}px;
        color: {c['TEXT_MUTED']};
        padding: {p(2)}px {p(6)}px;
        min-height: {p(24) - 2}px;
        font-size: {sizes['small']}pt;
    }}
    QPushButton#Chip:hover {{
        background: {c['FIELD_ACTIVE']};
        color: {c['TEXT']};
    }}
    QPushButton#Chip:checked {{
        background: {selection_background(theme)};
        border-color: {c['ACCENT']};
        color: {c['ACCENT']};
        font-weight: bold;
    }}
    QPushButton#Compact {{
        background: {c['SURFACE']};
        border: 1px solid {c['BORDER']};
        border-radius: {p(6)}px;
        color: {c['TEXT']};
        padding: {p(3)}px {p(8)}px;
        min-height: {p(28) - 2}px;
        font-size: {sizes['small']}pt;
    }}
    QPushButton#Compact:hover {{ background: {c['FIELD_ACTIVE']}; }}
    QPushButton#Compact:checked {{
        background: {selection_background(theme)};
        border-color: {c['ACCENT']};
        color: {c['ACCENT']};
    }}
    QPushButton#IconBtn {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: {p(6)}px;
        color: {c['TEXT_MUTED']};
        padding: {p(2)}px;
        min-height: {p(28) - 2}px;
    }}
    QPushButton#IconBtn:hover {{
        background: {c['SURFACE']};
        border-color: {c['BORDER_SOFT']};
        color: {c['TEXT']};
    }}
    QPushButton#IconBtn:checked {{
        background: {selection_background(theme)};
        border-color: {c['ACCENT']};
        color: {c['ACCENT']};
    }}
    QPushButton#IconBtn:disabled {{ color: {c['TEXT_DISABLED']}; }}
    QPushButton#KeyBtn {{
        background: {c['SURFACE']};
        border: 1px solid {c['BORDER']};
        border-radius: {radius}px;
        padding: {p(4)}px {p(8)}px;
        min-height: {control_body}px;
        color: {c['TEXT']};
    }}
    QPushButton#KeyBtn:hover {{ background: {c['FIELD_ACTIVE']}; }}
    QPushButton#KeyBtn:disabled {{
        color: {c['TEXT_DISABLED']};
        border-color: {c['BORDER_SOFT']};
    }}
    QPushButton#KeyBtn::menu-indicator {{ image: none; width: 0; }}
    QMenu {{
        background: {c['CARD']};
        color: {c['TEXT']};
        border: 1px solid {c['BORDER']};
        border-radius: {radius}px;
        padding: {p(4)}px;
    }}
    QMenu::item {{
        padding: {p(6)}px {p(14)}px;
        border-radius: {p(4)}px;
    }}
    QMenu::item:selected {{
        background: {selection_background(theme)};
        color: {c['TEXT']};
    }}
    QMenu::separator {{
        height: 1px;
        background: {c['BORDER_SOFT']};
        margin: {p(4)}px {p(6)}px;
    }}
    QProgressBar#AuditProgress {{
        background: {c['BORDER_SOFT']};
        border: none;
        border-radius: {p(4)}px;
        max-height: {p(8)}px;
    }}
    QProgressBar#AuditProgress::chunk {{
        background: {c['ACCENT']};
        border-radius: {p(4)}px;
    }}
    QLabel#Title {{
        color: {c['TEXT']};
        font-weight: bold;
        font-size: {sizes['title']}pt;
    }}
    QLabel#Status {{ color: {c['TEXT_MUTED']}; }}
    QLabel#NewValue {{ color: {c['GREEN']}; }}
    QLabel#Arrow {{ color: {c['TEXT_FAINT']}; }}

    /* Status chips: a tint of the signal colour instead of a border. */
    QLabel#Pill {{
        border-radius: {p(11)}px;
        padding: {p(3)}px {p(10)}px;
    }}
    QLabel#Pill[signal="ok"] {{ background: {ok_bg}; color: {c['GREEN']}; }}
    QLabel#Pill[signal="warn"] {{ background: {warn_bg}; color: {c['YELLOW']}; }}
    QLabel#Pill[signal="muted"] {{ background: {muted_bg}; color: {c['TEXT_MUTED']}; }}

    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background: {c['FIELD']};
        border: 1px solid {c['BORDER']};
        border-radius: {radius}px;
        padding: {p(4)}px {p(9)}px;
        min-height: {control_body}px;
        selection-background-color: {c['ACCENT']};
        selection-color: {c['ACCENT_TEXT']};
    }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
        border: 1px solid {c['ACCENT']};
    }}
    QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
        color: {c['TEXT_DISABLED']};
        background: {c['SURFACE']};
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: center right;
        width: {p(22)}px;
        border: none;
        background: transparent;
        border-top-right-radius: {radius}px;
        border-bottom-right-radius: {radius}px;
    }}
    QComboBox QAbstractItemView {{
        background: {c['FIELD']};
        border: 1px solid {c['BORDER']};
        selection-background-color: {c['ACCENT']};
        selection-color: {c['ACCENT_TEXT']};
        outline: none;
        padding: {p(2)}px;
    }}

    QPushButton {{
        background: {c['SURFACE']};
        border: 1px solid {c['BORDER']};
        border-radius: {radius}px;
        padding: {p(4)}px {p(12)}px;
        min-height: {control_body}px;
    }}
    QPushButton:hover {{ background: {c['FIELD_ACTIVE']}; }}
    QPushButton:pressed {{ background: {c['BORDER_SOFT']}; }}
    QPushButton:disabled {{
        color: {c['TEXT_DISABLED']};
        background: {c['SURFACE']};
        border-color: {c['BORDER_SOFT']};
    }}
    QPushButton#Quiet {{
        background: transparent;
        border: 1px solid transparent;
        color: {c['TEXT_MUTED']};
        padding: {p(4)}px {p(8)}px;
    }}
    QPushButton#Quiet:hover {{
        background: {c['SURFACE']};
        color: {c['TEXT']};
    }}
    QPushButton#Primary {{
        background: {c['ACCENT']};
        color: {c['ACCENT_TEXT']};
        border: 1px solid {c['ACCENT']};
        font-weight: bold;
    }}
    QPushButton#Primary:hover {{ background: {c['ACCENT_LIGHT']}; }}
    QPushButton#Primary:disabled {{
        background: {c['SURFACE']};
        color: {c['TEXT_DISABLED']};
        border-color: {c['BORDER_SOFT']};
    }}
    QPushButton#Apply {{
        background: {c['APPLY']};
        color: #FFFFFF;
        border: 1px solid {c['APPLY']};
        font-weight: bold;
    }}
    QPushButton#Apply:hover {{ background: {c['APPLY_LIGHT']}; }}
    QPushButton#Apply:disabled {{
        background: {c['SURFACE']};
        color: {c['TEXT_DISABLED']};
        border-color: {c['BORDER_SOFT']};
    }}
    QPushButton#Danger {{
        background: {c['DANGER']};
        color: #FFFFFF;
        border: 1px solid {c['DANGER']};
    }}
    QPushButton#Danger:hover {{ background: {c['DANGER_LIGHT']}; }}

    /* Navigation tabs: text with an underline. */
    QPushButton#Tab {{
        background: transparent;
        border: none;
        border-bottom: 2px solid transparent;
        border-radius: 0;
        color: {c['TEXT_MUTED']};
        padding: {p(6)}px {p(10)}px {p(5)}px {p(10)}px;
        font-weight: normal;
    }}
    QPushButton#Tab:hover {{ color: {c['TEXT']}; }}
    QPushButton#Tab:checked {{
        color: {c['ACCENT']};
        border-bottom: 2px solid {c['ACCENT']};
        font-weight: bold;
    }}

    /* Copy/move switch: one bordered control with a filled active segment. */
    QPushButton#Segment {{
        background: {c['FIELD']};
        border: 1px solid {c['BORDER']};
        border-radius: 0;
        color: {c['TEXT_MUTED']};
        padding: {p(4)}px {p(14)}px;
    }}
    QPushButton#Segment[segment="first"] {{
        border-top-left-radius: {radius}px;
        border-bottom-left-radius: {radius}px;
    }}
    QPushButton#Segment[segment="last"] {{
        border-top-right-radius: {radius}px;
        border-bottom-right-radius: {radius}px;
    }}
    QPushButton#Segment:hover {{ background: {c['FIELD_ACTIVE']}; color: {c['TEXT']}; }}
    QPushButton#Segment:checked {{
        background: {c['ACCENT']};
        border-color: {c['ACCENT']};
        color: {c['ACCENT_TEXT']};
        font-weight: bold;
    }}

    QPlainTextEdit#Log {{
        background: {c['LOG_BG']};
        color: {c['LOG_TEXT']};
        border: none;
        padding: {p(6)}px {p(8)}px;
    }}
    QPlainTextEdit#Editor {{
        background: {c['FIELD']};
        color: {c['TEXT']};
        border: 1px solid {c['BORDER']};
        border-radius: {radius}px;
        padding: {p(6)}px;
    }}
    QTextEdit#Details {{
        background: {c['FIELD']};
        color: {c['TEXT']};
        border: 1px solid {c['BORDER_SOFT']};
        border-radius: {radius}px;
        padding: {p(6)}px {p(8)}px;
    }}

    QTreeWidget, QTableWidget, QTableView, QListWidget {{
        background: {c['CARD']};
        alternate-background-color: {c['SURFACE']};
        border: none;
        gridline-color: transparent;
        outline: none;
    }}
    QTreeWidget::item, QTableWidget::item, QTableView::item, QListWidget::item {{
        padding: {p(3)}px {p(4)}px;
    }}
    QTreeWidget::item:selected, QTableWidget::item:selected, QTableView::item:selected, QListWidget::item:selected {{
        background: {selected_bg};
        color: {c['TEXT']};
    }}
    QTreeWidget::branch {{ background: transparent; }}
    QHeaderView::section {{
        background: {c['CARD']};
        color: {c['TEXT_MUTED']};
        border: none;
        border-bottom: 1px solid {c['BORDER_SOFT']};
        padding: {p(4)}px {p(6)}px;
        font-weight: bold;
    }}
    QTableCornerButton::section {{ background: {c['CARD']}; border: none; }}

    QProgressBar {{
        background: {c['SURFACE']};
        border: none;
        border-radius: {p(3)}px;
        height: {p(5)}px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background: {c['ACCENT']};
        border-radius: {p(3)}px;
    }}

    QScrollArea {{ border: none; background: {c['CARD']}; }}
    QScrollArea > QWidget > QWidget {{ background: {c['CARD']}; }}

    QScrollBar:vertical {{
        background: transparent;
        width: {p(10)}px;
        margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {c['SCROLLBAR']};
        border-radius: {p(5)}px;
        min-height: {p(24)}px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {c['SCROLLBAR_ACTIVE']}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
    QScrollBar:horizontal {{
        background: transparent;
        height: {p(10)}px;
        margin: 0;
    }}
    QScrollBar::handle:horizontal {{
        background: {c['SCROLLBAR']};
        border-radius: {p(5)}px;
        min-width: {p(24)}px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: none; }}

    QSplitter::handle {{ background: transparent; }}
    QSplitter::handle:horizontal {{
        width: {p(5)}px;
        background: transparent;
        border-left: 1px solid {c['BORDER_SOFT']};
    }}
    QSplitter::handle:horizontal:hover {{
        border-left: 2px solid {c['ACCENT']};
    }}
    QToolTip {{
        background: {c['CARD']};
        color: {c['TEXT']};
        border: 1px solid {c['BORDER']};
        border-radius: {radius}px;
        padding: {p(4)}px {p(7)}px;
    }}
    QCheckBox {{ background: transparent; spacing: {p(7)}px; }}
    """


def apply_palette(app: QApplication, theme: str) -> None:
    """Give Qt's own painting the palette, not just the style sheet.

    Widgets that draw themselves (icons, arrows, native dialogs) read these
    colours instead of the style sheet.
    """
    c = palette.colours(theme)
    colors = app.palette()
    mapping = {
        QPalette.ColorRole.Window: "BACKGROUND",
        QPalette.ColorRole.WindowText: "TEXT",
        QPalette.ColorRole.Base: "FIELD",
        QPalette.ColorRole.AlternateBase: "SURFACE",
        QPalette.ColorRole.Text: "TEXT",
        QPalette.ColorRole.Button: "SURFACE",
        QPalette.ColorRole.ButtonText: "TEXT",
        QPalette.ColorRole.Highlight: "ACCENT",
        QPalette.ColorRole.HighlightedText: "ACCENT_TEXT",
        QPalette.ColorRole.ToolTipBase: "CARD",
        QPalette.ColorRole.ToolTipText: "TEXT",
        QPalette.ColorRole.PlaceholderText: "TEXT_FAINT",
    }
    for role, key in mapping.items():
        colors.setColor(role, QColor(c[key]))
    app.setPalette(colors)


def apply(app: QApplication, theme: str, scale: float | None = None) -> None:
    """Apply palette, fonts and the active UI scale to the whole application."""
    global UI_SCALE
    UI_SCALE = _clamp(float(scale)) if scale is not None else resolve_scale(app)
    app.setStyle("Fusion")
    apply_palette(app, theme)
    app.setStyleSheet(style_sheet(theme))
    resolved = fonts()
    app.setFont(resolved["body"])
    app.setProperty("sortiton_fonts", resolved)
    app.setProperty("sortiton_scale", UI_SCALE)


def app_fonts(app: QApplication) -> dict[str, QFont]:
    """The font set installed by :func:`apply`."""
    return app.property("sortiton_fonts") or fonts()


__all__ = ["CONTROL_HEIGHT", "CONTROL_RADIUS", "FONT_SIZES", "SCALE_VARIABLE",
           "apply", "apply_palette", "app_fonts", "blend", "control_height",
           "diff_colours", "font_sizes", "fonts", "px", "pxf", "resolve_scale",
           "scale_for_desktop", "selection_background", "style_sheet", "ui_scale"]
