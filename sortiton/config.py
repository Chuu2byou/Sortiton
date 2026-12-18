"""Configuration: constants, paths and performance settings."""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    """Immutable paths for an application startup."""

    package_dir: Path
    source_dir: Path
    data_home: Path
    project_dir: Path
    assets_dir: Path
    config_home: Path
    downloads_dir: Path
    rules_file: Path
    log_dir: Path
    settings_file: Path
    backup_dir: Path
    export_dir: Path
    cache_dir: Path
    legacy_cache_dir: Path
    music_source_dir: Path
    music_target_dir: Path
    frozen: bool
    in_source_tree: bool


def _xdg_user_dir(variable: str, fallback: Path, config_home: Path | None = None,
                  home: Path | None = None) -> Path:
    """The XDG user directory for ``variable`` (for example, ``XDG_DOWNLOAD_DIR``).

    Read ``~/.config/user-dirs.dirs``; use ``fallback`` if the file or entry
    is missing. Resolve ``$HOME`` in the file.
    """
    try:
        directory = config_home if config_home is not None else current_paths().config_home
        text = (directory / "user-dirs.dirs").read_text(encoding="utf-8")
    except OSError:
        return fallback
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(f"{variable}="):
            continue
        value = line.split("=", 1)[1].strip().strip('"')
        if value:
            return Path(value.replace("$HOME", str(home or Path.home())))
    return fallback


def _env_path(env: Mapping[str, str], name: str, default: Path) -> Path:
    """An environment path, ignoring empty/whitespace values and expanding ``~``."""
    value = str(env.get(name, "") or "").strip()
    return Path(value).expanduser() if value else Path(default)


def production_paths(*, environ: Mapping[str, str] | None = None,
                     home: Path | None = None, source_dir: Path | None = None,
                     frozen: bool | None = None, assets_base: Path | None = None) -> AppPaths:
    """Resolve production paths from the environment and installation at call time."""
    env = os.environ if environ is None else environ
    home = Path.home() if home is None else Path(home)
    package = Path(__file__).resolve().parent
    source = package.parent if source_dir is None else Path(source_dir)
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    in_source = not is_frozen and (source / "sortiton.py").is_file()
    data_home = _env_path(env, "XDG_DATA_HOME", home / ".local" / "share")
    project = _env_path(env, "SORTITON_DATA_DIR",
                        source if in_source else data_home / "sortiton")
    config_home = _env_path(env, "XDG_CONFIG_HOME", home / ".config")
    downloads = _xdg_user_dir("XDG_DOWNLOAD_DIR", home / "Downloads", config_home, home)
    assets = Path(getattr(sys, "_MEIPASS", source) if assets_base is None else assets_base)
    assets /= "assets"
    music_source = _env_path(env, "SORTITON_FOLDER", project.parent / "Musik")
    if not music_source.is_dir():
        music_source = home / "Musik"
    music_target = _env_path(env, "SORTITON_TARGET", home / "Musik")
    export_dir = _env_path(env, "SORTITON_EXPORT_DIR", downloads / "Sortiton")
    cache_dir = _env_path(env, "XDG_CACHE_HOME", home / ".cache") / "musik_export"
    return AppPaths(
        package, source, data_home, project, assets, config_home, downloads,
        _env_path(env, "SORTITON_RULES", project / "my_rules.ini"),
        _env_path(env, "SORTITON_LOG_DIR", project / "logs"),
        _env_path(env, "SORTITON_SETTINGS", project / "settings.ini"),
        _env_path(env, "SORTITON_BACKUP_DIR", project / "backups"),
        export_dir,
        _env_path(env, "SORTITON_CACHE_DIR", project / "cache"),
        cache_dir,
        music_source, music_target, is_frozen, in_source,
    )


_paths_context: ContextVar[AppPaths | None] = ContextVar("sortiton_paths", default=None)


def selected_paths() -> AppPaths | None:
    """Return paths explicitly selected for the current execution context."""
    return _paths_context.get()


def current_paths() -> AppPaths:
    """Return selected paths or the current production configuration."""
    return selected_paths() or production_paths()


@contextmanager
def use_paths(paths: AppPaths) -> Iterator[None]:
    """Set paths for a run and restore the context afterwards."""
    token = _paths_context.set(paths)
    try:
        yield
    finally:
        _paths_context.reset(token)


AUDIO_EXTENSIONS = {
    ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".wav", ".wma",
    ".opus", ".ape", ".mpc", ".wv",
}

READ_EXTENSIONS = AUDIO_EXTENSIONS | {".oga", ".mp4", ".aiff", ".aif"}

FALLBACK_ARTIST = "_Unknown"
#: Longest file/folder name in *bytes*: the file systems limit bytes, not
#: characters, so a name of 120 CJK characters (360 bytes) would fail.
MAX_NAME_BYTES = 200

READ_WORKERS = min(8, os.cpu_count() or 4)
MUTAGEN_AVAILABLE = importlib.util.find_spec("mutagen") is not None
WRITE_WORKERS = 8 if MUTAGEN_AVAILABLE else 4
COPY_WORKERS = 4

INVISIBLE = re.compile(
    r"[\u00AD\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFE00-\uFE0F\uFEFF\uFFF0-\uFFFF]"
)

INVALID_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1F\x7F]')

DEFAULT_LANGUAGE = "en"

LOG_KEEP = 50
LOG_PREFIX = "sortiton"
LATEST_LOG_NAME = "latest.log"

JOURNAL_SUFFIX = ".jsonl"
LATEST_JOURNAL_NAME = "latest_journal.jsonl"
JOURNAL_KEEP = 20

BACKUP_KEEP = 10

OFF_VALUES = {"0", "false", "no", "off", "nein", "aus"}


def display_path(path: Path | str) -> str:
    """Format a path for display, replacing the home directory with ``~``.

    The UI then shows ``~/Downloads/Sortiton`` instead of a full
    user-specific path.
    """
    text = str(path or "").strip()
    if not text:
        return text
    try:
        home = Path.home()
        candidate = Path(text).expanduser()
        if candidate == home:
            return "~"
        if home in candidate.parents:
            return "~/" + str(candidate.relative_to(home))
    except (OSError, ValueError):
        pass
    return text
