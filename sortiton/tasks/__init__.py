"""The core operations: tags, rename, sort, all, rules, scan and restore.

The implementation lives in one module per operation; this package keeps the
names that the CLI, the GUI and the tests import.
"""

from __future__ import annotations

from .common import CmdArgs
from .pipeline import Step, _pipeline_steps, cmd_all
from .rename import cmd_rename
from .restore import _undo_step, cmd_restore
from .rules import cmd_rules
from .scan import cmd_scan
from .sort import _place_files, cmd_sort
from .tags import _normalise_number, cmd_tags

__all__ = [
    "CmdArgs",
    "Step",
    "_normalise_number",
    "_pipeline_steps",
    "_place_files",
    "_undo_step",
    "cmd_all",
    "cmd_rename",
    "cmd_restore",
    "cmd_rules",
    "cmd_scan",
    "cmd_sort",
    "cmd_tags",
]
