"""Shared descriptions of the four core operations for the CLI and GUI.

This module knows the domain only: which options an operation takes and what
role each path plays.  The GUI keeps its widget names in
:mod:`sortiton.gui.core_pages`, so nothing here depends on Tk.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import settings
from .features.base import Option, OptionKind

PATTERN_DEFAULT = "%artist% - %title%"


@dataclass(frozen=True)
class CoreFeature:
    """Options and path roles of one core operation."""

    key: str
    options: tuple[Option, ...]
    uses_rules: bool = False

    @property
    def target_required(self) -> bool:
        """Whether the shared path role makes the target mandatory."""
        return any(option.path_role == "target_folder" for option in self.options)


def _folder(page: str, name: str, optional: bool = False) -> Option:
    role = ("optional_target_folder" if optional else "target_folder") if name == "target" else "source_folder"
    return Option(name, "folder", help_key=f"cli.{page}.{name}",
                  positional=True, optional_positional=optional, path_role=role)


def _flag(page: str, name: str, kind: OptionKind = "bool", default=None,
          choices: tuple[str, ...] = ()) -> Option:
    return Option(name, kind, default=default, help_key=f"cli.{page}.{name}",
                  flags=("--" + name.replace("_", "-"),), choices=choices)


def _advanced(page: str) -> tuple[Option, ...]:
    return (_flag(page, "backup"),
            _flag(page, "track_format", "choice", choices=tuple(settings.TRACK_FORMATS)),
            _flag(page, "diff"), _flag(page, "diff_csv", "text"))


def _options(page: str, source: str, optional_target: bool,
             pattern: bool, advanced: bool, move: bool = True) -> tuple[Option, ...]:
    options = [_folder(page, source), _folder(page, "target", optional_target)]
    if pattern:
        options.append(_flag(page, "pattern", "text", PATTERN_DEFAULT))
    if move:
        options.append(_flag(page, "move"))
    options.append(_flag(page, "apply"))
    if advanced:
        options.extend(_advanced(page))
    return tuple(options)


CORE_FEATURES = (
    # The target of "tags" is a safety copy of the originals, never a sort
    # destination: cleaning tags must not move or re-sort any file.
    CoreFeature("tags", _options("tags", "folder", True, False, True, move=False)),
    CoreFeature("rename", _options("rename", "folder", True, True, False, move=False)),
    CoreFeature("sort", _options("sort", "source", False, True, False)),
    CoreFeature("all", _options("all", "source", False, True, True)),
)


def core_feature(key: str) -> CoreFeature:
    """Find a core operation description by its key."""
    return next(feature for feature in CORE_FEATURES if feature.key == key)
