"""Public interface, version, entry points and wheel contents."""

from __future__ import annotations

from _support import (
    BASE,
    check,
    config,
    importlib,
    ms,
    re,
)


def test_import() -> None:
    check("__all__ is not empty", bool(ms.__all__))
    missing = [name for name in ms.__all__ if not hasattr(ms, name)]
    check("__all__ names exist", not missing, ", ".join(missing))


def test_version() -> None:
    text = (BASE / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
    check("pyproject.toml names a version", match is not None)
    if match:
        # The release workflow compares the git tag with __version__ and puts it
        # into the file names, so both must say the same.
        found = match.group(1)
        check("version matches sortiton.__version__", found == ms.__version__,
              "" if found == ms.__version__ else f"{found} != {ms.__version__}")

    # Every console script of the wheel points at something that exists.
    for module_name in ("sortiton.cli", "sortiton.gui_qt.launch"):
        spec = importlib.util.find_spec(module_name)
        check(f"entry point module {module_name}",
              spec is not None and hasattr(importlib.import_module(module_name), "main"))


def test_packages_complete() -> None:
    """Every ``sortiton`` package is included in the wheel package list."""
    import tomllib

    text = (BASE / "pyproject.toml").read_text(encoding="utf-8")
    listed = set(tomllib.loads(text)["tool"]["setuptools"]["packages"])
    needed = {path.parent.relative_to(BASE).as_posix().replace("/", ".")
              for path in (BASE / "sortiton").rglob("__init__.py")}
    missing = sorted(needed - listed)
    check("pyproject lists every package with an __init__.py", not missing,
          ", ".join(missing))


def test_read_extensions() -> None:
    """Reading supports more formats than writing."""
    check("AUDIO_EXTENSIONS keeps the read-only formats out",
          not {".mp4", ".oga", ".aif"} & config.AUDIO_EXTENSIONS,
          str(sorted(config.AUDIO_EXTENSIONS)))


def test_cli_does_not_need_the_gui_toolkit() -> None:
    """The command line imports without PySide6; only the window needs it."""
    import subprocess
    import sys

    code = (
        "import sys\n"
        "sys.modules['PySide6'] = None\n"
        "import sortiton.cli\n"
        "from sortiton.gui_qt import launch\n"
        "problem = launch.pyside_problem()\n"
        "assert problem and 'gui' in problem, problem\n"
        "print('ok')\n"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=BASE,
                            capture_output=True, text=True, timeout=120,
                            check=False)
    check("the CLI imports without PySide6", result.returncode == 0,
          result.stderr.strip()[-400:])
    check("the window explains the missing extra", "ok" in result.stdout,
          result.stdout)


def test_gui_extra_is_declared_and_optional() -> None:
    """PySide6 is an extra, not a hard dependency of the package."""
    import tomllib

    data = tomllib.loads((BASE / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    check("PySide6 is not a hard dependency",
          not any("PySide6" in item for item in project.get("dependencies", [])),
          str(project.get("dependencies")))
    extras = project.get("optional-dependencies", {})
    check("the gui extra installs PySide6",
          any("PySide6" in item for item in extras.get("gui", [])),
          str(extras.get("gui")))
