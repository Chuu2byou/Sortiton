"""Two-stage, dry-run metadata audit.

The package is deliberately read-only: it never writes audio tags, file names,
or folders.  Everything lands in an output directory chosen by the caller.
"""

from .config import load_allowlist, load_rules
from .pipeline import run_pipeline

__all__ = ["load_allowlist", "load_rules", "run_pipeline"]
