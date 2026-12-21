# Contributing

There is no formal process. If you plan something bigger than a bug fix, an
issue first saves us both a rewrite; small patches can go straight in.

## Getting started

```bash
git clone https://github.com/Chuu2byou/Sortiton.git
cd Sortiton
pip install -r requirements.txt -r requirements-dev.txt  # runtime + tools
python3 sortiton.py scan ~/Music        # command line
python3 sortiton_qt.py                  # window
```

`requirements.txt` holds the runtime dependencies (PySide6 and optional
mutagen); the development tools live in `requirements-dev.txt`. In
`pyproject.toml` PySide6 is the `gui` extra, so `pip install sortiton` gives a
working command line on a headless machine.

## Checks

```bash
tools/checks.sh                # every check, summary at the end
tools/screenshot.sh            # regenerate the README screenshot
tools/build_app.sh             # freeze the program (tar.gz, --appimage)
tools/roundtrip.sh sortiton.py # write real tags, check them, undo them
```

`tools/checks.sh` runs all steps on its own and ends with a line like
`checks: 12 passed, 0 failed, 0 skipped`. The steps are:

```bash
python3 -m compileall -q $(git ls-files '*.py')   # syntax
python3 -c "import sortiton, sortiton.cli, sortiton.gui_qt.launch"
python3 -m pytest                                 # Qt interface runs offscreen
python3 sortiton.py --help
python3 sortiton.py rules
python3 sortiton.py export --help
tools/roundtrip.sh sortiton.py                    # needs ffmpeg/ffprobe
pylint sortiton sortiton_qt.py tests tools
pylint sortiton.py
bandit -r sortiton sortiton.py sortiton_qt.py tests tools -ll
pip-audit -r requirements.txt -r requirements-dev.txt --strict
detect-secrets scan  # exit is always 0; checks.sh inspects the report instead
npx markdownlint-cli2 README.md CONTRIBUTING.md
```

The Qt interface is tested with `QT_QPA_PLATFORM=offscreen`, so no display or
`xvfb-run` is needed.

Notes:

- Lint the package and the entry script in **two** calls
  (`pylint sortiton sortiton_qt.py tests tools` and `pylint sortiton.py`).
  Otherwise astroid resolves the name `sortiton` to the script `sortiton.py`
  and complains about a missing `__all__` in every `from . import …` line.
- `.pylintrc` disables warnings, conventions and refactorings (errors only), so
  naming and dead code are not checked.
- Markdown prose stays at 80 columns; tables and code blocks are exempt.
- CI: `.github/workflows/pylint.yml` runs Pylint on Python 3.14, the pytest
  suite on Python 3.12 and 3.14, and a PySide6 6.8 compatibility job that
  pins the oldest supported Qt line.
- Security: `.github/workflows/security.yml` runs bandit at medium severity and
  above, pip-audit over both requirement files and detect-secrets. No CodeQL -
  code scanning is not available for private repositories, so the tools report
  into the job log. Both workflows ask for `contents: read`; only the release
  job writes.

## Golden files

The export feature is pinned to a reference output of the old standalone
script. The fixture library lives in `tests/fixtures/export_library/`, the
reference in `tests/golden/export/`; `tests/test_export.py::test_export_golden`
runs the feature on the fixture and compares every file byte for byte after
normalising the two machine-dependent lines (source folder, timestamp).

The old `musik_export.py` no longer exists in the working tree (step 1.11).
To rebuild the reference, recover it from the commit that added it and pass
it explicitly:

```bash
git show "$(git log --format=%H --diff-filter=A -1 -- musik_export.py)":musik_export.py \
    > /tmp/musik_export.py
python3 tools/make_export_golden.py --reference /tmp/musik_export.py
```

Variant A (plain) lands in `tests/golden/export/base/`, variant B
(`--gross-klein`) in `tests/golden/export/case/`. Build them with `mutagen`
installed - otherwise the old script takes the slower ffprobe path.

A golden update is a commit of its own with the reason in the message
(`test: update export golden (reason)`). Never fold it into a feature commit,
otherwise the diff hides the real change.

## Layout

The scripts in the main folder are entry points; the logic lives in the
`sortiton/` package.

| File | Description |
| --- | --- |
| `sortiton.py` | **CLI entry point** (`tags` / `rename` / `sort` / `all` / `scan` / `rules` / `restore` / `export` / `fixes` / `dedupe`) |
| `sortiton_qt.py` | **GUI entry point** (starts the Qt window) |
| `sortiton/config.py` | Constants and paths (project folder, `logs/`, `my_rules.ini`, `settings.ini`) |
| `sortiton/i18n.py` | Translation API (`t`, `t_in`, `t_count`, language switch) |
| `sortiton/locales/` | The catalogs, one module per language (`en.py`, `de.py`) |
| `sortiton/settings.py` | User settings (`settings.ini`: language, backup, fine-tuning) |
| `sortiton/output.py` | Run context, live output, progress and log file |
| `sortiton/journal.py` | Run journal: what a run changed, the basis for `restore` |
| `sortiton/rules.py` | Rule tables, `my_rules.ini`, text cleanup |
| `sortiton/files.py` | File names, target paths, content comparison |
| `sortiton/fileops.py` | Copy/move without overwriting and atomic state writes |
| `sortiton/paths.py` | Shared, side-effect-free path validation |
| `sortiton/backup.py` | Backup folders before writes and retention |
| `sortiton/cancel.py` | Cancel token and `Cancelled` exception |
| `sortiton/external.py` | External tools, requirements and version lookup |
| `sortiton/tags.py` | Read/write tags (mutagen or ffprobe/ffmpeg) |
| `sortiton/tasks/` | The tasks (`cmd_*`), one module per operation |
| `sortiton/tasks/common.py` | Shared helpers: path checks, copying, summaries |
| `sortiton/tasks/tags.py` | `cmd_tags` and the tag diff/CSV helpers |
| `sortiton/tasks/rename.py` | `cmd_rename` |
| `sortiton/tasks/sort.py` | `cmd_sort` and the library placement |
| `sortiton/tasks/pipeline.py` | `cmd_all`: tags -> rename -> sort |
| `sortiton/tasks/restore.py` | `cmd_restore` and the undo plan |
| `sortiton/tasks/rules.py` | `cmd_rules` |
| `sortiton/tasks/scan.py` | `cmd_scan` |
| `sortiton/core_features.py` | Options and path roles of the four core operations (no GUI toolkit) |
| `sortiton/palette.py` | Colour palettes and theme detection (no toolkit) |
| `sortiton/feature_form.py` | Sections, labels and grid placement of the tool forms (no toolkit) |
| `sortiton/core_pages.py` | Page details, button labels and path roles of the core operations |
| `sortiton/preview.py` | Preview aggregation, signatures and rendered rows |
| `sortiton/formatting.py` | Number and path display helpers |
| `sortiton/log_history.py` | Log history, recent lines and line colours |
| `sortiton/plan_rows.py` | Preview row aggregation for the Qt table |
| `sortiton/redact.py` | Redaction of secrets in logs and journals |
| `sortiton/features/base.py` | Feature interface (`Feature`, `Option`, argparse builder) |
| `sortiton/features/__init__.py` | Feature registry (`FEATURES`) |
| `sortiton/features/export/` | Read-only export for an LLM (`cmd_export`, readers, report, fingerprints) |
| `sortiton/features/fixes/` | CSV-driven single tag corrections (`cmd_fixes`) |
| `sortiton/features/dedupe/` | Duplicate finder and quarantine (`cmd_dedupe`) |
| `sortiton/cli.py` | Command line arguments |
| `sortiton/__init__.py` | Public interface (the stable names) |
| `sortiton/gui_qt/theme.py` | Qt style sheet built from `sortiton.palette` (VS Code metrics) |
| `sortiton/gui_qt/widgets.py` | Qt controls: segments, combo box, status dot, pills |
| `sortiton/gui_qt/icons.py` | Icons drawn with `QPainter` (gear, folder, refresh, undo) |
| `sortiton/gui_qt/tools.py` | Qt tools page and the tool fine-tuning of the settings window |
| `sortiton/gui_qt/fields.py` | Path edit with drag/drop and folder completion |
| `sortiton/gui_qt/preview_table.py` | Preview table, filter proxy model and details |
| `sortiton/gui_qt/dialogs.py` | Settings and restore dialogs |
| `sortiton/gui_qt/rules_dialog.py` | Rules editor dialog with search and reload |
| `sortiton/gui_qt/rules_highlighter.py` | Syntax highlighting for `my_rules.ini` |
| `sortiton/gui_qt/runner.py` | Qt worker for runs and folder scans (`RunContext` + signals) |
| `sortiton/gui_qt/window.py` | Qt window, settings state and undo flow |
| `sortiton/gui_qt/launch.py` | Qt start-up (checks PySide6) |
| `tools/checks.sh` | Runs every check (syntax, imports, pytest, pylint, security, CLI) |
| `tools/build_app.sh` | Freezes the program for the release (tar.gz, `--appimage`) |
| `tools/roundtrip.sh` | Writes real tags with a built program, checks them with `ffprobe` and undoes the run |
| `packaging/` | AppImage glue: `AppRun` and the `.desktop` entry |
| `tools/screenshot.sh` | Takes the README screenshot on a synthetic demo library |
| `tests/test_*.py` | Pytest modules, one per topic (public API, config, rules, CLI, i18n, file ops, tags, tasks, features, export, journal, redaction, the shared feature form and the Qt window) |
| `my_rules.ini` | Your own rules (read automatically) |
| `assets/` | Icons in three colours: `icon*.svg` (source) and `icon*.png`; copy one over `assets/icon.png` to switch, plus the screenshot |
| `requirements.txt` | Runtime dependencies (`PySide6`, optional `mutagen`); the wheel keeps PySide6 in the `gui` extra |
| `requirements-dev.txt` | Development tools (`pytest`, `pylint`, `pyinstaller`, `bandit`, `pip-audit`, `detect-secrets`) - not needed to run Sortiton |
| `.pylintrc` | Pylint configuration for the CI (errors only) |
| `.markdownlint.jsonc` | markdownlint configuration (allows the `<img>` app icon) |
| `CONTRIBUTING.md` | This file |

### Where to change what

| Goal | File |
| --- | --- |
| Fix your own artist/genre | **`my_rules.ini`** (no code change needed) |
| Change the shipped default rules | `sortiton/locales/en.py` and `de.py` (`rules.defaults.body`) |
| Change command behaviour | `sortiton/tasks/<operation>.py` |
| Change a visible text / add a language | `sortiton/locales/<lang>.py` |
| Appearance (colours/fonts) | `sortiton/palette.py`, `sortiton/gui_qt/theme.py` |
| New option for a core operation | `sortiton/core_features.py` |
| Page details of a core operation | `sortiton/core_pages.py` |
| New field or new page in the GUI | `sortiton/gui_qt/window.py` |
| New control | `sortiton/gui_qt/widgets.py` |
| New tool field or section | `sortiton/feature_form.py` |
| Qt-specific behaviour | `sortiton/gui_qt/` |

## Conventions

- Target Python 3.12 or newer; the minimum supported version is declared in
  `pyproject.toml`. The supported Qt range starts at PySide6 6.8; the main
  test job uses the newest release while CI also checks the 6.8 pin.
- Every visible text lives in `sortiton/locales/`, in `en.py` **and** `de.py`
  (keep the lines aligned); `tests/test_i18n.py` enforces both catalogs and
  every `i18n.t("literal")`.
- Output goes through `output.message()`, progress through `progress()`, and
  structured results through `report_plan()` and `report_stats()`. Each run
  needs its own `RunContext`; its adapters send events live to the GUI queue,
  and `RunContext.execute()` returns a `RunReport` with the counters. Pool tasks
  inherit the context through `submit_with_context()`.
  Calling `report_plan()`, `report_stats()` or `clear_stats()` without an
  active context raises `RuntimeError`; each `cmd_*` function checks this with
  `require_run_context()` before accessing files. Without a context,
  `message()` writes to the console. The former global `set_*` functions and
  `last_stats()` no longer exist; read counters from `RunReport.stats` or
  `RunContext.last_stats()`. The log file and journal remain global and do not
  support arbitrary concurrent write runs.
- The `cmd_*` functions in `sortiton/tasks/` take an `argparse.Namespace`
  (CLI) or a `SimpleNamespace` (GUI) with the same field names.
- `sortiton/core_features.py` describes the domain only. Page details and
  button labels live in `sortiton/core_pages.py`, so the domain never imports
  a GUI toolkit.
- `sortiton/__init__.py` resolves its public names lazily (PEP 562). Import
  the module you need (`from sortiton import rules`) instead of relying on
  the package to load everything.
- Every user path can be overridden with an environment variable
  (`SORTITON_RULES`, `SORTITON_LOG_DIR`, `SORTITON_SETTINGS`, …).
  For isolated calls, `config.production_paths()` creates an immutable
  `AppPaths` value; `config.use_paths(paths)` or `RunContext(paths=paths)`
  binds it to the current context. Pool tasks require `submit_with_context()`.
- Count labels use `i18n.t_count()` and numbers use `i18n.format_number()`;
  plural forms use the catalog key with the `_plural` suffix.
- A preview is the default and `--apply` writes; existing files stay untouched
  (`sortiton/files.py::free_path()` appends `(2)`, `(3)`, …).
- `sortiton/__init__.py::__all__` is the stable interface; new public names
  belong there (`tests/test_public_api.py::test_import` checks every name).

## Releasing

The version lives in `sortiton/__init__.py` (`__version__`); the packaging
version in `pyproject.toml` must match (a test keeps the two together). A tag
that matches starts `.github/workflows/release.yml`, which builds the AppImage,
the tar.gz, the wheel and the sdist and hangs them onto the release:

```bash
git tag v2.0.0
git push origin v2.0.0
```

`tools/build_app.sh --appimage` builds the same files on this machine - the way
to see a broken build before pushing the tag. `dist/sortiton export --help`
after a build proves that the frozen CLI carries the export feature (imported
statically, so no plugin loader is needed). The workflow runs on
ubuntu-22.04: a binary linked against a newer glibc refuses to start on an
older distribution. A manual run (`workflow_dispatch`) only stores the files as
workflow artifacts, without a release.
