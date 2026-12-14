"""Program start: Qt translations, the desktop file name and live theming.

Runs headless with the offscreen platform plugin; skipped when PySide6 is not
installed.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SORTITON_NO_WINDOW_STATE", "1")

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QLineEdit  # noqa: E402

from sortiton import palette, settings  # noqa: E402
from sortiton.gui_qt import launch, theme  # noqa: E402

from test_gui_qt import qt_app, window  # noqa: E402,F401  # pylint: disable=unused-import


@pytest.fixture
def german_qt(qt_app):
    """Install the German Qt base translation, or skip without the .qm file."""
    translator = launch.load_qt_translator(qt_app, "de")
    if translator is None:
        pytest.skip("qtbase_de.qm is not installed")
    yield qt_app
    qt_app.removeTranslator(translator)


def test_scheme_name_maps_qt_colours() -> None:
    """Dark and light map to the theme names; Qt's Unknown does not."""
    assert launch.scheme_name(Qt.ColorScheme.Dark) == "dark"
    assert launch.scheme_name(Qt.ColorScheme.Light) == "light"
    assert launch.scheme_name(Qt.ColorScheme.Unknown) is None


def test_startup_theme_keeps_fixed_mode(monkeypatch) -> None:
    """A theme chosen in the settings wins; Qt is not asked for the scheme."""
    monkeypatch.setattr(settings, "resolve_theme", lambda: "dark")
    assert launch.startup_theme(None) == "dark"


def test_startup_theme_prefers_qt_scheme(monkeypatch) -> None:
    """In auto mode the scheme Qt reports wins."""
    monkeypatch.setattr(settings, "resolve_theme", lambda: "auto")
    monkeypatch.setattr(launch, "system_scheme", lambda app: "dark")
    assert launch.startup_theme(None) == "dark"


def test_startup_theme_falls_back_to_palette(monkeypatch) -> None:
    """In auto mode without a Qt scheme the old detection decides."""
    monkeypatch.setattr(settings, "resolve_theme", lambda: "auto")
    monkeypatch.setattr(launch, "system_scheme", lambda app: None)
    monkeypatch.setattr(palette, "system_theme", lambda: "light")
    assert launch.startup_theme(None) == "light"


def test_load_qt_translator_speaks_german(qt_app, german_qt) -> None:
    """With qtbase_de installed, an edit field's context menu is German."""
    assert german_qt is qt_app
    field = QLineEdit()  # Keep both alive: the menu dies with its field.
    menu = field.createStandardContextMenu()
    texts = [action.text() for action in menu.actions()]
    assert any("Rückgängig" in text for text in texts)
    assert not any("Undo" in text for text in texts)


def test_load_qt_translator_ignores_unknown_language(qt_app) -> None:
    """A language Qt has no translation for loads nothing."""
    assert launch.load_qt_translator(qt_app, "xx") is None


def test_system_scheme_changed_follows_auto_mode(qt_app, window, monkeypatch) -> None:
    """In auto mode the window adopts the new desktop colour scheme."""
    try:
        monkeypatch.setattr(settings, "resolve_theme", lambda: "auto")
        window._theme = "dark"
        window.system_scheme_changed("light")
        assert window._theme == "light"
    finally:
        theme.apply(qt_app, "light")


def test_system_scheme_changed_keeps_fixed_mode(window, monkeypatch) -> None:
    """A fixed theme setting ignores desktop colour scheme changes."""
    monkeypatch.setattr(settings, "resolve_theme", lambda: "dark")
    before = window._theme
    window.system_scheme_changed("light")
    assert window._theme == before
