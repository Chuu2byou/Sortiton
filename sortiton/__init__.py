"""Sortiton package: the logic behind the CLI and the GUI.

The names below are resolved on first access (PEP 562), so importing a single
module such as :mod:`sortiton.rules` does not pull in the whole application
core.  ``__all__`` stays the public contract.
"""

from __future__ import annotations

import importlib

__version__ = "2.0.2"

#: Public name -> module that defines it.
_EXPORTS: dict[str, str] = {
    "AUDIO_EXTENSIONS": "config",
    "FALLBACK_ARTIST": "config",
    "MAX_NAME_BYTES": "config",
    "MUTAGEN_AVAILABLE": "config",
    "build_name": "files",
    "free_path": "files",
    "free_target": "files",
    "iter_audio": "files",
    "safe_name": "files",
    "same_content": "files",
    "find_journals": "journal",
    "latest_journal": "journal",
    "read_journal": "journal",
    "resolve_journal": "journal",
    "summarize_journal": "journal",
    "FilePlanEvent": "output",
    "PlanEvent": "output",
    "RunContext": "output",
    "RunReport": "output",
    "TagPlanEvent": "output",
    "banner": "output",
    "bounded_submit": "output",
    "close_log_file": "output",
    "current_run_context": "output",
    "latest_log_file": "output",
    "message": "output",
    "open_log_file": "output",
    "progress": "output",
    "report_plan": "output",
    "report_stats": "output",
    "require_run_context": "output",
    "submit_with_context": "output",
    "use_run_context": "output",
    "clean_artist": "rules",
    "clean_genre": "rules",
    "clean_text_field": "rules",
    "load_custom_rules": "rules",
    "rules_status": "rules",
    "rules_summary": "rules",
    "rules_template": "rules",
    "probe_many": "tags",
    "probe_tags": "tags",
    "write_tags": "tags",
    "CmdArgs": "tasks",
    "cmd_all": "tasks",
    "cmd_rename": "tasks",
    "cmd_restore": "tasks",
    "cmd_rules": "tasks",
    "cmd_scan": "tasks",
    "cmd_sort": "tasks",
    "cmd_tags": "tasks",
    "cmd_analyze": "features.analyze",
    "cmd_dedupe": "features.dedupe",
    "cmd_export": "features.export",
    "cmd_fixes": "features.fixes",
}

#: Names that are exported under a different name than they are defined.
_ALIASES: dict[str, str] = {"summarize_journal": "summarize"}


def __getattr__(name: str) -> object:
    """Import the module that defines ``name`` and cache the result."""
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = importlib.import_module(f".{module_name}", __name__)
    value = getattr(module, _ALIASES.get(name, name))
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    """Include the lazily resolved names in ``dir(sortiton)``."""
    return sorted(set(globals()) | set(_EXPORTS))


__all__ = ["__version__", *_EXPORTS]
