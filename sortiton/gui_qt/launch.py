"""Start the Qt interface."""

from __future__ import annotations

import sys


def pyside_problem() -> str | None:
    """Return the message for the user when PySide6 cannot be imported."""
    try:
        import PySide6  # noqa: F401  # pylint: disable=unused-import
    except ImportError as error:
        return (
            "ERROR: PySide6 is not available.\n"
            "Install it with:\n"
            "  pip install PySide6\n"
            f"Details: {error}"
        )
    return None


def main(argv: list[str] | None = None) -> int:
    """Start the Qt window; the return value is the exit code."""
    problem = pyside_problem()
    if problem:
        print(problem)
        return 1

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtWidgets import QApplication

    from .. import config, palette, settings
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
    app.setApplicationName("Sortiton")
    app.setApplicationDisplayName("Sortiton")
    icon_path = config.current_paths().assets_dir / "icon.png"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    theme.apply(app, palette.resolve_theme())
    window = MainWindow()
    window.show()
    return app.exec()


__all__ = ["main", "pyside_problem"]
