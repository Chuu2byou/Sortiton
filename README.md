# Sortiton

<img src="assets/icon.png" width="64" alt="App icon">

Sortiton organises music on Linux: it cleans tags, renames files, and sorts them
into a library.

![Interface of Sortiton](assets/screenshot.png)

## Features

- Clean tags, rename files, and sort music, individually or together.
- Preview changes before applying them; undo runs when needed.
- Define artist and genre corrections in `my_rules.ini`.
- Find duplicates, apply CSV corrections, and export reports for an LLM.
- Avoid overwriting files: conflicting names get a numbered suffix; identical
  files are skipped.

## Installation

### Release files

The release files require no installation apart from ffmpeg.

| File | Usage |
| --- | --- |
| `Sortiton-<version>-x86_64.AppImage` | Make executable (`chmod +x`) and run. Requires `libfuse2`. |
| `sortiton-<version>-linux-x86_64.tar.gz` | Unpack and run `Sortiton/Sortiton`. The same folder contains `sortiton`, the command-line tool. |

Both are available under Releases; `SHA256SUMS` lists their checksums.
PySide6 and mutagen are bundled; ffmpeg is not. Logs, backups, `settings.ini`
and `my_rules.ini` are stored in `~/.local/share/sortiton/`.
The `SORTITON_DATA_DIR` variable changes this location.

### From source (Python 3.12 or newer)

```bash
sudo apt install ffmpeg          # Debian/Ubuntu
sudo pacman -S ffmpeg            # Arch/Manjaro
sudo dnf install ffmpeg          # Fedora

sudo apt install python3-mutagen # optional: faster tag writing

pipx install "git+https://github.com/Chuu2byou/Sortiton.git"
pipx inject sortiton mutagen     # optional: faster tag writing
```

This installs the commands `sortiton` (command line) and `sortiton-gui`
(graphical interface). `sortiton-qt` and `python -m sortiton.gui_qt` start the
same window. PySide6 is a normal package dependency, so pip installs it too;
in a virtual environment, `pip install ".[mutagen]"` adds mutagen. From a source
checkout, start the window with `python3 sortiton_qt.py`.

### Graphical interface

The window is built with Qt for Python (PySide6). It has underlined tabs with
preview/apply on the right, a configuration column beside the preview, a result
row with the counters and the newest log lines, and a footer with settings,
status, progress, undo and logs. All five pages are there - clean tags, rename,
sort, apply all and tools (export, fixes, duplicates) - with preview,
confirmation, folder scan, log view, the rules editor (template, reload, system
editor and conflict protection), settings, fine-tuning and the undo window.

The controls are comfortable and rounded (36 px inputs and buttons at 100 %,
8 px corners, flat surfaces) with a small icon on every button - the gear,
folder, refresh and undo marks are drawn by Qt itself at 1x to 4x, so they stay
sharp at every display scale and follow the light or dark theme. The interface
also follows the desktop scale and adds a little extra size on very large
desktops (WQHD, 4K, ultrawide), so it stays readable when such a monitor runs
at 100 %. The widgets are the native Qt ones: real check boxes, spin boxes and
combo boxes for the tool options, the platform file dialogs, and `Ctrl+1`…`Ctrl+5`
to switch tabs. The window uses the project icon and remembers its size and
position.

## Command line

Without `--apply`, every command runs as a preview only. Nothing is changed.

```bash
sortiton tags   ~/Downloads/Music              # clean tags (in-place)
sortiton tags   ~/Downloads/Music ~/Clean      # copy there, clean only the copies
sortiton rename ~/Downloads/Music --apply      # %artist% - %title% (in-place)
sortiton rename ~/Downloads/Music ~/Renamed    # copy there, rename only the copies
sortiton sort   ~/Downloads/Music ~/Music --move --apply
sortiton all    ~/Downloads/Music ~/Music --move --apply
sortiton scan   ~/Music                        # count files/albums/artists
sortiton export ~/Music                        # write reports for an LLM
sortiton fixes  changes.csv --root ~/Music     # preview CSV corrections
sortiton dedupe ~/Music                        # preview exact duplicates
sortiton dedupe ~/Music --apply                # move them to .duplicates
sortiton rules  --template                     # create my_rules.ini
sortiton restore --list                        # list runs that can be undone
sortiton restore --apply                       # undo the last run
```

In the source tree, the same commands run as `python3 sortiton.py …`.

Placeholders for file names: `%artist%`, `%albumartist%`, `%album%`, `%title%`.
The default is `%artist% - %title%`.

Use `sortiton --help` or `sortiton <command> --help` for all options. For example,
`--track-format` controls track and disc number formatting, and `--diff` shows
tag changes.

### Folders and targets

- For tag cleaning and renaming, an empty target means changes are made in
  the source folder. Sorting and the all-in-one operation require a target.
- The target cannot be the source or one of its subfolders; a parent folder
  is allowed. Export reports must also be outside the source. Dedupe
  (`.duplicates`) and CSV corrections intentionally modify the source.
- The GUI saves the most recently used folders for core pages and tools in
  `settings.ini`. `SORTITON_FOLDER` and `SORTITON_TARGET` take precedence on
  the next launch; an invalid target is left empty and must be selected again.
  Without a saved or explicitly configured target, the target for sorting and
  the all-in-one operation is empty.
- Relative paths are resolved from the process working directory. Before
  preview and execution, Sortiton checks whether the target folder exists or
  can be created; permissions may still change afterwards.

## Export for an LLM

`sortiton export ~/Music` creates reports and track lists for a large language
model, by default in `~/Downloads/Sortiton`. The export does not change music
files. Use `--fingerprint` for duplicate reports (requires `fpcalc`) or `--jsonl`
for raw tags.

`00_prompt.md` is the task text for the model. It embeds the rules that are
already active in `my_rules.ini`, so the model only adds what is missing. The
answer comes back as an INI block for `my_rules.ini` and as a
`path;field;old;new` CSV, which `sortiton fixes datei.csv --root ~/Music`
applies after a preview.

## Find duplicates (`dedupe`)

`sortiton dedupe ~/Music` scans a folder and previews which files it would
move. Nothing is deleted: every duplicate is moved into a hidden
`.duplicates/` folder below the scanned root, with its relative path preserved.
The next scan ignores that folder automatically.

```bash
sortiton dedupe ~/Music                 # preview
sortiton dedupe ~/Music --apply         # move the duplicates
sortiton restore                        # preview the undo
sortiton restore --apply                # move them back
```

By default, only byte-for-byte identical files are considered duplicates.
`--by tags` also matches artist, title, album, and duration; it requires mutagen
or ffprobe and can group different recordings. Review the preview carefully.

The same feature is available in the GUI under Tools → Duplicates.

## Custom rules (`my_rules.ini`)

Artist names and other collection-specific corrections belong in `my_rules.ini`
rather than in the code. The file is read on every run.

```ini
[Artist]                   # custom spellings (case-insensitive)
Sample Band = Sample Band Official

[Artist Regex]             # regular expressions; groups such as \1 work
(?i)\bsample\s+band\b = Sample Band

[Genre]                    # unify spellings; an empty value deletes the genre
synthpop = Synth-Pop
junkgenre =

[Protected]                # left unchanged and never split
Example & Co
Foo/Bar = Foo / Bar
```

- Create a template with `sortiton rules --template`, or use "Custom Rules"
  in the GUI.
- Run `sortiton rules` to check loaded rules and warnings.
- Every rule is in the file: the former built-in artist, regex and genre
  corrections are now ordinary entries there, so you can change or delete them.
- Use `[Protected]` to keep names containing separators together. Protected
  names take precedence over `[Artist]` rules; use `K/DA = K／DA` in
  `[Protected]` to also change the spelling.

## Logs, backup, and undo

Runs create logs and journals in `logs/`. Backups before tag changes are enabled
by default in the GUI; on the command line, use `--backup`. Restore uses the
journal to reverse changes, including duplicate moves.

```bash
sortiton restore --list            # list runs that can be undone
sortiton restore                   # preview the undo
sortiton restore --apply           # perform the undo
```

## Environment variables

| Variable | Meaning |
| --- | --- |
| `SORTITON_DATA_DIR` | Data folder of the released app (`~/.local/share/sortiton`) |
| `SORTITON_RULES` | Path to `my_rules.ini` |
| `SORTITON_LOG_DIR` | Folder for log files |
| `SORTITON_BACKUP_DIR` | Folder for backups |
| `SORTITON_SETTINGS` | Path to `settings.ini` |
| `SORTITON_EXPORT_DIR` | Folder for the export reports |
| `SORTITON_CACHE_DIR` | Folder for the fingerprint cache |
| `SORTITON_BACKUP` | `false` disables the backup |
| `SORTITON_JOURNAL` | `false` disables the run journal (restore then has nothing to work with) |
| `SORTITON_FOLDER` / `SORTITON_TARGET` | GUI source folder / library target for sorting and the all-in-one operation; override saved values |
| `SORTITON_QT_SCALE` | Extra UI scale of the Qt window, e.g. `1.25` (default: automatic for the desktop size) |

## Contributing

Bug reports and pull requests go through the issue tracker.
Before submitting a patch, run both of the following:

```bash
tools/checks.sh       # syntax, imports, pytest, pylint, CLI
tools/build_app.sh    # freeze the program (tar.gz, --appimage)
```

`CONTRIBUTING.md` describes the project layout, what the checks do,
and how a release is made.

## License

MIT. See `LICENSE`.
