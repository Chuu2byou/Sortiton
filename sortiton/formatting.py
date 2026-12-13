"""Small display helpers shared by the graphical interface."""

from __future__ import annotations

from . import config, i18n

_MAX_PATH_CHARS = 52


def fmt_number(value) -> str:
    """Format a count in the active language."""
    return i18n.format_number(value)


def pretty_path(path) -> str:
    """Shorten a path for display.

    The home directory becomes ``~``; very long paths lose their front so a
    field stays readable and screenshots stay free of long local paths.
    """
    text = config.display_path(path)
    if len(text) > _MAX_PATH_CHARS:
        text = "…" + text[-(_MAX_PATH_CHARS - 1):]
    return text


__all__ = ["fmt_number", "pretty_path"]
