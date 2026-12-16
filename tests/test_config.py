"""Paths (``sortiton/config.py``) and user settings (``settings.ini``).

``settings.ini`` is editable by hand: preserve comments and ordering, keep
``%`` values intact, and do not crash on malformed content.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest.mock as mock

from _support import BASE, Path, check, settings, tempfile


def test_data_dir_environment_wins_in_checkout() -> None:
    """SORTITON_DATA_DIR also relocates the data folder in a source checkout."""
    with tempfile.TemporaryDirectory() as data:
        env = dict(os.environ)
        env["SORTITON_DATA_DIR"] = data
        result = subprocess.run(
            [sys.executable, "-c",
             "from sortiton.config import current_paths; print(current_paths().project_dir)"],
            cwd=str(BASE), env=env, capture_output=True, text=True, check=False)
    check("the import succeeds", result.returncode == 0, result.stderr[-300:])
    check("SORTITON_DATA_DIR is honoured", result.stdout.strip() == data, result.stdout)


def test_paths_are_resolved_and_injected_per_run(tmp_path) -> None:
    """Two runs can use independent paths after import."""
    from concurrent.futures import ThreadPoolExecutor

    from sortiton import config, journal, output, rules
    from sortiton.features.export.fingerprint import fp_cache_path

    def paths_for(name):
        base = tmp_path / name
        return config.production_paths(environ={"SORTITON_DATA_DIR": str(base),
                                                 "SORTITON_LOG_DIR": str(base / "logs"),
                                                 "SORTITON_EXPORT_DIR": str(base / "export"),
                                                 "SORTITON_CACHE_DIR": str(base / "cache")},
                                       home=tmp_path)

    first, second = paths_for("first"), paths_for("second")
    initial = config.selected_paths()
    with config.use_paths(first):
        assert settings.write_value("language", "de")
        assert settings.read_value("language") == "de"
        assert config.current_paths().rules_file == first.rules_file
        assert fp_cache_path(tmp_path).parent == first.cache_dir / "fingerprints"
        log = output.open_log_file("isoliert")
        try:
            assert log is not None and log.parent == first.log_dir
        finally:
            output.close_log_file()
        with config.use_paths(second):
            assert settings.write_value("language", "en")
            assert settings.read_value("language") == "en"
        assert settings.read_value("language") == "de"
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert output.submit_with_context(pool, config.current_paths).result() == first
        (first.log_dir / "sortiton_2026-01-01_00-00-00.jsonl").write_text("", encoding="utf-8")
        assert len(journal.find_journals()) == 1
        assert rules.parse_custom_rules("[Genre]\nbroken\n")[1]
    assert config.selected_paths() is initial
    assert first.settings_file != second.settings_file
    assert output.RunContext(paths=second).execute(
        lambda: 0 if config.current_paths() == second else 1).returncode == 0
    assert config.selected_paths() is initial


def test_paths_follow_environment_after_import(tmp_path, monkeypatch) -> None:
    """Environment changes made later apply to newly created configurations."""
    from dataclasses import FrozenInstanceError

    import pytest

    from sortiton import config

    folder = tmp_path / "Musikquelle"
    folder.mkdir()
    monkeypatch.setenv("SORTITON_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SORTITON_FOLDER", str(folder))
    monkeypatch.setenv("SORTITON_TARGET", str(tmp_path / "Ziel"))
    paths = config.production_paths()
    assert paths.project_dir == tmp_path
    assert paths.music_source_dir == folder
    assert paths.music_target_dir == tmp_path / "Ziel"
    assert config.current_paths().project_dir == tmp_path
    with pytest.raises(FrozenInstanceError):
        paths.project_dir = folder
    with pytest.raises(RuntimeError), config.use_paths(paths):
        raise RuntimeError("Abbruch")
    assert config.selected_paths() is None


def test_production_paths_resolve_xdg_and_frozen_install(tmp_path) -> None:
    """Resolve XDG user folders and package paths through the adapter."""
    from sortiton import config

    xdg = tmp_path / "konfiguration"
    xdg.mkdir()
    (xdg / "user-dirs.dirs").write_text('XDG_DOWNLOAD_DIR="$HOME/Heruntergeladen"\n',
                                        encoding="utf-8")
    paths = config.production_paths(environ={"XDG_CONFIG_HOME": str(xdg)},
                                    home=tmp_path, source_dir=tmp_path / "install",
                                    frozen=True, assets_base=tmp_path / "bundle")
    assert paths.frozen and not paths.in_source_tree
    assert paths.project_dir == tmp_path / ".local/share/sortiton"
    assert paths.downloads_dir == tmp_path / "Heruntergeladen"
    assert paths.export_dir == tmp_path / "Heruntergeladen/Sortiton"
    assert paths.assets_dir == tmp_path / "bundle/assets"


def test_track_format_setting() -> None:
    """track_format defaults to keep, accepts the three modes and ignores junk."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "settings.ini"
        path.write_text("[general]\nlanguage = en\n", encoding="utf-8")
        with mock.patch.object(settings, "SETTINGS_FILE", path):
            check("the default leaves numbers alone",
                  settings.resolve_track_format() == "keep",
                  settings.resolve_track_format())
            check("padded is stored", settings.save_track_format("padded"))
            check("padded is read back", settings.resolve_track_format() == "padded",
                  settings.resolve_track_format())
            check("junk falls back to keep", settings.save_track_format("bogus"))
            check("the fallback is visible", settings.resolve_track_format() == "keep",
                  settings.resolve_track_format())

        text = path.read_text(encoding="utf-8")
        check("the language survives", "language = en" in text, text)
        check("the setting is written", "track_format = keep" in text, text)

def test_theme_setting_and_resolution() -> None:
    """The theme choice persists and Auto resolves the detected system mode."""
    from sortiton import palette

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "settings.ini"
        path.write_text("[general]\nlanguage = en\n", encoding="utf-8")
        with mock.patch.object(settings, "SETTINGS_FILE", path), \
                mock.patch.dict(os.environ, {"SORTITON_THEME": ""}):
            check("theme defaults to system", settings.resolve_theme() == "auto",
                  settings.resolve_theme())
            check("dark mode is stored", settings.save_theme("dark"))
            check("dark mode is read", settings.resolve_theme() == "dark",
                  settings.resolve_theme())
            check("invalid theme falls back to system", settings.save_theme("invalid"))
            check("system mode is restored", settings.resolve_theme() == "auto",
                  settings.resolve_theme())

    with mock.patch.object(settings, "resolve_theme", return_value="auto"), \
            mock.patch.object(palette, "system_theme", return_value="dark"), \
            mock.patch.dict(os.environ, {"SORTITON_THEME": ""}):
        check("Auto follows the detected system theme",
              palette.resolve_theme() == "dark", palette.resolve_theme())
    with mock.patch.object(settings, "resolve_theme", return_value="light"), \
            mock.patch.dict(os.environ, {"SORTITON_THEME": "dark"}):
        check("environment theme override is preserved",
              palette.resolve_theme() == "dark", palette.resolve_theme())


def test_settings_keep_percent_values() -> None:
    """Ensure settings.ini round-trips values containing ``%``.

    With configparser's default interpolation, writing ``50%`` raised
    ValueError and a hand-edited file caused ``read_tool_values`` to crash.
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "settings.ini"
        with mock.patch.object(settings, "SETTINGS_FILE", path):
            check("a percent value is written", settings.write_value("language", "50%"))
            check("a percent value is read", settings.read_value("language") == "50%")
            check("tool values are saved",
                  settings.save_tool_values({"ratio": "50%"}))
            check("tool values are read",
                  settings.read_tool_values() == {"ratio": "50%"})


def test_settings_keep_comments_and_order() -> None:
    """Writing settings must preserve comments in settings.ini."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "settings.ini"
        path.write_text(
            "# meine Notizen\n"
            "[general]\n"
            "# Sprache der Oberfläche\n"
            "language = en\n"
            "backup = true\n"
            "\n"
            "[tools]\n"
            "export.chunk_chars = 40000\n"
            "export.veraltet = 1\n",
            encoding="utf-8")

        with mock.patch.object(settings, "SETTINGS_FILE", path):
            check("the language is stored", settings.save_language("de"))

        text = path.read_text(encoding="utf-8")
        check("the comments survive", "# meine Notizen" in text and "# Sprache" in text, text)
        check("the value is replaced", "language = de" in text, text)
        check("the other value is untouched", "backup = true" in text, text)

        with mock.patch.object(settings, "SETTINGS_FILE", path):
            check("tool values are replaced",
                  settings.save_tool_values({"export.chunk_chars": "50000",
                                             "export.examples": "10"}))
            check("the language is still readable", settings.read_value("language") == "de")

        text = path.read_text(encoding="utf-8")
        check("the tool value is replaced", "export.chunk_chars = 50000" in text, text)
        check("a new tool value is appended", "export.examples = 10" in text, text)
        check("a dropped tool value is gone", "export.veraltet" not in text, text)
        with mock.patch.object(settings, "SETTINGS_FILE", path):
            check("only the new tool values remain",
                  settings.read_tool_values() == {"export.chunk_chars": "50000",
                                                  "export.examples": "10"},
                  str(settings.read_tool_values()))


def test_production_paths_ignore_blank_env_and_expand_tilde(tmp_path) -> None:
    """Whitespace-only environment values fall back; ``~`` paths are expanded."""
    from sortiton import config

    home = tmp_path / "home"
    home.mkdir()
    blank = {name: "   " for name in (
        "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
        "SORTITON_DATA_DIR", "SORTITON_FOLDER", "SORTITON_TARGET",
        "SORTITON_EXPORT_DIR", "SORTITON_RULES", "SORTITON_LOG_DIR",
        "SORTITON_SETTINGS", "SORTITON_BACKUP_DIR", "SORTITON_CACHE_DIR")}
    paths = config.production_paths(
        environ=blank, home=home, source_dir=tmp_path / "install", frozen=True)
    project = home / ".local" / "share" / "sortiton"
    assert paths.config_home == home / ".config"
    assert paths.data_home == home / ".local" / "share"
    assert paths.project_dir == project
    assert paths.legacy_cache_dir == home / ".cache" / "musik_export"
    assert paths.export_dir == home / "Downloads" / "Sortiton"
    assert paths.rules_file == project / "my_rules.ini"
    assert paths.log_dir == project / "logs"
    assert paths.settings_file == project / "settings.ini"
    assert paths.backup_dir == project / "backups"
    assert paths.cache_dir == project / "cache"
    assert not paths.legacy_cache_dir.is_relative_to(Path.cwd())

    with mock.patch.dict(os.environ, {"HOME": str(home)}):
        spelled = config.production_paths(
            environ={"SORTITON_EXPORT_DIR": "~/out",
                     "SORTITON_RULES": "  ~/rules.ini  ",
                     "SORTITON_LOG_DIR": "~/logs"},
            home=home, source_dir=tmp_path / "install", frozen=True)
    assert spelled.export_dir == home / "out"
    assert spelled.rules_file == home / "rules.ini"
    assert spelled.log_dir == home / "logs"


def test_settings_merge_ignores_indented_section_header() -> None:
    """An indented bracket line is content, not a section header."""
    import configparser

    from sortiton import settings

    parser = configparser.ConfigParser(interpolation=None)
    parser.add_section("general")
    parser.set("general", "language", "en")
    parser.add_section("tools")
    parser.set("tools", "export.examples", "5")

    merged = settings._merge_settings(
        "[general]\nlanguage = de\n  [tools]\n", parser)
    lines = merged.splitlines()
    assert lines.count("  [tools]") == 1
    assert lines.count("[tools]") == 1
    assert lines.index("  [tools]") < lines.index("[tools]")
    assert "language = en" in lines
    assert "export.examples = 5" in lines


def test_save_tool_values_skips_newlines() -> None:
    """A value or key with a line break must not inject extra settings lines."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "settings.ini"
        with mock.patch.object(settings, "SETTINGS_FILE", path):
            check("the save call succeeds",
                  settings.save_tool_values({"good": "1",
                                             "bad\nkey": "2",
                                             "victim": "x\n[general]" }))
            assert settings.read_tool_values() == {"good": "1"}
        text = path.read_text(encoding="utf-8")
        assert "victim" not in text and "bad" not in text
