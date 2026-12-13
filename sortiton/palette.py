"""Colour palettes and theme resolution for the graphical interface.

The Qt theme (:mod:`sortiton.gui_qt.theme`) reads its colours from here.
"""

from __future__ import annotations

import configparser
import os
import subprocess
import sys
from pathlib import Path

from . import settings

# --- Colour palettes --------------------------------------------------------
# Light (default): background #F4F5F7 / cards #FFFFFF, text #20242B / #545D6B,
# lines #D8DDE4, primary teal accent #006B68 with white text.
LIGHT: dict[str, str] = {
    "BACKGROUND": "#F4F5F7",
    "CARD":       "#FFFFFF",
    "SURFACE":    "#F7F8FA",
    "FIELD":      "#FFFFFF",
    "FIELD_ACTIVE": "#E8ECEF",
    "BORDER":     "#D8DDE4",
    "BORDER_SOFT": "#E3E7ED",
    "TEXT":       "#20242B",
    "TEXT_MUTED": "#545D6B",
    "TEXT_FAINT": "#6E7786",
    "TEXT_DISABLED": "#9AA3AF",
    "ACCENT":     "#006B68",
    "ACCENT_LIGHT": "#0A7F7B",
    "ACCENT_TEXT": "#FFFFFF",
    "APPLY":      "#187346",
    "APPLY_LIGHT": "#1B8651",
    "DANGER":     "#B42318",
    "DANGER_LIGHT": "#C43A2E",
    "RED":        "#B42318",
    "GREEN":      "#187346",
    "YELLOW":     "#875400",
    "LOG_BG":     "#FFFFFF",
    "LOG_TEXT":   "#20242B",
    "SCROLLBAR":  "#C7CDD5",
    "SCROLLBAR_ACTIVE": "#ADB5BF",
}

# Dark (equivalent setting, with the same roles as the light theme).
DARK: dict[str, str] = {
    "BACKGROUND": "#141819",
    "CARD":       "#1D2325",
    "SURFACE":    "#252D30",
    "FIELD":      "#252D30",
    "FIELD_ACTIVE": "#303A3D",
    "BORDER":     "#3D484C",
    "BORDER_SOFT": "#303A3D",
    "TEXT":       "#e9ecf2",
    "TEXT_MUTED": "#98a1b3",
    "TEXT_FAINT": "#A0AAAE",
    "TEXT_DISABLED": "#5c6370",
    "ACCENT":     "#70D5C9",
    "ACCENT_LIGHT": "#94E2D8",
    "ACCENT_TEXT": "#102C29",
    "APPLY":      "#2f9e5f",
    "APPLY_LIGHT": "#39b76f",
    "DANGER":     "#c4453d",
    "DANGER_LIGHT": "#d5584f",
    "RED":        "#ff6b6b",
    "GREEN":      "#5fd68a",
    "YELLOW":     "#f5c451",
    "LOG_BG":     "#0c0e13",
    "LOG_TEXT":   "#d9dde5",
    "SCROLLBAR":  "#39404f",
    "SCROLLBAR_ACTIVE": "#4a5468",
}

THEME_VARIABLE = "SORTITON_THEME"

#: Font families in order of preference; the first installed one wins.
FONT_CANDIDATES = ("Cantarell", "Noto Sans", "Ubuntu", "Open Sans", "DejaVu Sans")
MONO_CANDIDATES = ("JetBrains Mono", "Fira Code", "Cascadia Code",
                   "Noto Sans Mono", "DejaVu Sans Mono")


def _command_output(command: list[str]) -> str:
    """Return a short system setting, or an empty string if unavailable."""
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=1, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip().strip("'\"").lower() if result.returncode == 0 else ""


def system_theme() -> str:
    """Best-effort system appearance detection with a light fallback."""
    if sys.platform == "darwin":
        value = _command_output(["defaults", "read", "-g", "AppleInterfaceStyle"])
        return "dark" if value == "dark" else "light"
    if sys.platform == "win32":
        value = _command_output([
            "reg", "query",
            r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            "/v", "AppsUseLightTheme",
        ])
        return "dark" if "0x0" in value else "light"

    color_scheme = _command_output([
        "gsettings", "get", "org.gnome.desktop.interface", "color-scheme",
    ])
    if "prefer-dark" in color_scheme:
        return "dark"
    if "prefer-light" in color_scheme:
        return "light"

    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(Path.home() / ".config" / "kdeglobals", encoding="utf-8")
        kde_scheme = parser.get("General", "ColorScheme", fallback="").lower()
    except (configparser.Error, OSError, UnicodeError):
        kde_scheme = ""
    if kde_scheme:
        return "dark" if "dark" in kde_scheme else "light"

    gtk_theme = os.environ.get("GTK_THEME", "").lower()
    if "dark" in gtk_theme:
        return "dark"
    if "light" in gtk_theme:
        return "light"
    return "light"


def resolve_theme() -> str:
    """Resolve the environment override or saved theme mode."""
    raw = os.environ.get(THEME_VARIABLE, "").strip().lower()
    if raw in ("light", "dark"):
        return raw
    mode = settings.resolve_theme()
    return system_theme() if mode == "auto" else mode


def colours(theme: str) -> dict[str, str]:
    """The palette of ``theme`` (``light`` or ``dark``)."""
    return LIGHT if theme == "light" else DARK


__all__ = ["DARK", "FONT_CANDIDATES", "LIGHT", "MONO_CANDIDATES", "THEME_VARIABLE",
           "colours", "resolve_theme", "system_theme"]
