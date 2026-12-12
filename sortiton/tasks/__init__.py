"""The core operations: tags, rename, sort, all, rules, scan and restore.

The implementation lives in one module per operation; this package keeps the
names that the CLI, the GUI and the tests import.
"""

from __future__ import annotations

from .common import (CmdArgs, _SUMMARY_LINE, _STEP_LINE, _backup_files,
                     _check_task_paths, _copy_tree, _finish, _no_clobber_copy,
                     _no_clobber_move, _prune_backups, _target_name)
from .pipeline import Step, _pipeline_steps, cmd_all
from .rename import cmd_rename
from .restore import (_common_root, _list_journals, _shown_name, _step_files,
                      _undo_step, cmd_restore)
from .rules import cmd_rules
from .scan import cmd_scan
from .sort import _place_files, cmd_sort
from .tags import (_normalise_number, _print_tag_diff, _relative_name,
                   _write_diff_csv, cmd_tags)

__all__ = [
    "CmdArgs",
    "Step",
    "_SUMMARY_LINE",
    "_STEP_LINE",
    "_backup_files",
    "_check_task_paths",
    "_common_root",
    "_copy_tree",
    "_finish",
    "_list_journals",
    "_no_clobber_copy",
    "_no_clobber_move",
    "_normalise_number",
    "_pipeline_steps",
    "_place_files",
    "_print_tag_diff",
    "_prune_backups",
    "_relative_name",
    "_shown_name",
    "_step_files",
    "_target_name",
    "_undo_step",
    "_write_diff_csv",
    "cmd_all",
    "cmd_rename",
    "cmd_restore",
    "cmd_rules",
    "cmd_scan",
    "cmd_sort",
    "cmd_tags",
]
