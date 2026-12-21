"""Start the Qt interface."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtCore import Qt, QTranslator


def pyside_problem() -> str | None:
    """Return the message for the user when PySide6 cannot be imported."""
    try:
        import PySide6  # noqa: F401  # pylint: disable=unused-import
    except ImportError as error:
        return (
            "ERROR: PySide6 is not available.\n"
            "The command line works without it; the window needs the GUI extra:\n"
            "  pip install 'sortiton[gui]'\n"
            "or directly:\n"
            "  pip install PySide6\n"
            f"Details: {error}"
        )
    return None


def scheme_name(value: Qt.ColorScheme) -> str | None:
    """The theme name for a Qt colour scheme; ``None`` when Qt does not know."""
    from PySide6.QtCore import Qt

    if value == Qt.ColorScheme.Dark:
        return "dark"
    if value == Qt.ColorScheme.Light:
        return "light"
    return None


def system_scheme(app) -> str | None:
    """The colour scheme Qt reports for the desktop, or ``None``."""
    return scheme_name(app.styleHints().colorScheme())


def startup_theme(app) -> str:
    """The theme at start: the fixed mode, else the live desktop appearance."""
    from .. import palette, settings

    mode = settings.resolve_theme()
    if mode != "auto":
        return mode
    return system_scheme(app) or palette.system_theme()


def load_qt_translator(app, language: str) -> QTranslator | None:
    """Install Qt's own translation (context menus and friends) for ``language``.

    A frozen app additionally looks into a ``translations`` folder next to its
    executable, because the system Qt folder is not shipped with it.  Returns
    the installed translator, or ``None`` when nothing could be loaded.
    """
    from PySide6.QtCore import QLibraryInfo, QTranslator

    translator = QTranslator(app)
    directory = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    loaded = translator.load(f"qtbase_{language}", directory)
    if not loaded and getattr(sys, "frozen", False):
        fallback = Path(sys.executable).parent / "translations"
        loaded = translator.load(f"qtbase_{language}", str(fallback))
    if not loaded:
        return None
    app.installTranslator(translator)
    return translator


def main(argv: list[str] | None = None) -> int:
    """Start the Qt window; the return value is the exit code."""
    problem = pyside_problem()
    if problem:
        print(problem)
        return 1

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtWidgets import QApplication

    from .. import config, i18n, settings
    from . import theme
    from .window import MainWindow

    settings.apply_language()

    # Keep fractional desktop scales (125 %, 150 %, ...) instead of rounding
    # them to whole factors.  Qt 6 defaults to this, but setting it explicitly
    # also covers setups that configure a different policy globally.  It must
    # happen before the application object exists.
    app = QApplication.instance()
    if app is None:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        app = QApplication(argv if argv is not None else sys.argv)
    app.setDesktopFileName("sortiton")
    app.setApplicationName("Sortiton")
    app.setApplicationDisplayName("Sortiton")
    load_qt_translator(app, i18n.get_language())
    icon_path = config.current_paths().assets_dir / "icon.png"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    theme.apply(app, startup_theme(app))
    window = MainWindow()

    def follow_scheme(scheme) -> None:
        """Adopt a desktop scheme change whenever Qt can name it."""
        name = scheme_name(scheme)
        if name:
            window.system_scheme_changed(name)

    app.styleHints().colorSchemeChanged.connect(follow_scheme)
    window.show()
    return app.exec()


__all__ = ["load_qt_translator", "main", "pyside_problem", "scheme_name",
           "startup_theme", "system_scheme"]
