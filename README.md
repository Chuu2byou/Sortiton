# Sortiton

<img src="assets/icon.png" width="64" alt="App icon">

Sortiton organises music on Linux: clean tags, rename files, sort into folders.

![Interface of Sortiton](assets/screenshot.png)

## Features

- Clean tags, rename files, sort, or do all three at once.
- Preview before applying; undo any run.
- Artist, genre and protected-name rules in `my_rules.ini`.
- Dedupe, CSV corrections and LLM export.
- Never overwrites: numbered suffixes, identical files skipped.

## Install

| Variant | Usage |
| --- | --- |
| `Sortiton-*.AppImage` | `chmod +x`, needs `libfuse2` |
| `sortiton-*.tar.gz` | Unpack, run `Sortiton/Sortiton` |
| Source (Python 3.12+) | `pipx install "git+https://github.com/Chuu2byou/Sortiton.git"` |

Releases include PySide6 and mutagen; `ffmpeg` is required.
Optional: `pipx inject sortiton mutagen` for faster tag writing.

Data lives in `~/.local/share/sortiton/`; `SORTITON_DATA_DIR` changes it.

## Start

```bash
sortiton-gui        # Qt window; sortiton-qt is the same
sortiton --help     # command line
```

From a checkout: `python3 sortiton_qt.py`.

## Commands

Without `--apply` every command is a preview.

| Command | Purpose |
| --- | --- |
| `tags` | Clean artist, album, title, genre |
| `rename` | Rename to `%artist% - %title%` |
| `sort` | Sort into `Artist/Album` |
| `all` | Tags + rename + sort |
| `scan` | Count files, albums, artists |
| `dedupe` | Find or move duplicates |
| `fixes` | Apply CSV corrections |
| `export` | Reports for an LLM |
| `rules` | Check or create `my_rules.ini` |
| `restore` | Undo a run |

```bash
sortiton tags   ~/Downloads/Music
sortiton tags   ~/Downloads/Music ~/Clean
sortiton rename ~/Downloads/Music --apply
sortiton sort   ~/Downloads/Music ~/Music --move --apply
sortiton all    ~/Downloads/Music ~/Music --move --apply
sortiton dedupe ~/Music --apply
sortiton restore --apply
```

Placeholders: `%artist%`, `%albumartist%`, `%album%`, `%title%`, `%track%`,
`%disc%`, `%year%`.
Default: `%artist% - %title%`. `sortiton <command> --help` lists all options.

### Folders and targets

- Empty target for `tags`/`rename`: change in place. With target: copy there,
  change only the copies.
- `sort` and `all` require a target outside the source.
- `all` without `--move` changes only the copies in the target; the source
  keeps its names and tags. With `--move` the source is sorted away.
- Target cannot be the source or a subfolder; a parent is allowed.
- `SORTITON_FOLDER` and `SORTITON_TARGET` preset the GUI folders.
- `rename` plans the whole run before it starts: the preview shows the same
  paths in the same order as the run, including names that an earlier step
  frees (`A -> C`, then `B -> A`). A file that changed after the preview stops
  the run instead of being renamed under the old plan.

## Custom rules (`my_rules.ini`)

```ini
[Artist]                   # custom spellings (case-insensitive)
Sample Band = Sample Band Official

[Artist Regex]             # regular expressions; groups such as \1 work
(?i)\bsample\s+band\b = Sample Band

[Genre]                    # unify spellings; empty value deletes the genre
synthpop = Synth-Pop
junkgenre =

[Protected]                # left unchanged and never split
Example & Co
Foo/Bar = Foo / Bar
```

- Create with `sortiton rules --template` or "Custom Rules" in the GUI.
- `sortiton rules` checks the loaded rules and warnings.
- `[Protected]` keeps names with separators together and takes precedence
  over `[Artist]`; `K/DA = K／DA` changes the spelling too.

## Export for an LLM

`sortiton export ~/Music` writes reports to `~/Downloads/Sortiton` without
changing music files. `00_prompt.md` contains the task text and active rules.
Use `--fingerprint` for duplicate reports (needs `fpcalc`) or `--jsonl` for
raw tags. The answer comes back as an INI block and a `path;field;old;new` CSV
for `sortiton fixes`.

Reports are staged first and published together with their manifest. A failed
publication restores the previous report set; if even that fails, the backup
folder is kept and its path is reported. A file that appears in the output
folder after the name was chosen keeps its bytes.

## Duplicates

`sortiton dedupe ~/Music` previews exact duplicates; `--apply` moves them to
`.duplicates/` below the scanned root. Nothing is deleted. `--by tags` also
matches artist, title, album and duration and needs mutagen or ffprobe.
`sortiton restore --apply` moves them back.

## Logs, backup and undo

Runs create logs and journals in `logs/`. Backups are on by default in the GUI;
use `--backup` on the CLI. `sortiton restore --list` lists undoable runs,
`sortiton restore --apply` reverses the last run that actually changed something.

Every change is announced in the journal before the file is touched and
confirmed afterwards. If the intent cannot be stored, the file stays unchanged;
if the completion cannot be stored, the run stops and reports it instead of
claiming success. An intent without a completion (a run that was killed in
between) is shown by `restore` but never undone automatically. Journals from
older versions stay readable; entries without a recorded file identity are
marked as such. A restore writes its own journal and is never offered as the
next normal undo.

## Environment variables

| Variable | Meaning |
| --- | --- |
| `SORTITON_DATA_DIR` | Data folder (`~/.local/share/sortiton`) |
| `SORTITON_RULES` | Path to `my_rules.ini` |
| `SORTITON_LOG_DIR` | Log folder |
| `SORTITON_BACKUP_DIR` | Backup folder |
| `SORTITON_SETTINGS` | Path to `settings.ini` |
| `SORTITON_EXPORT_DIR` | Export folder |
| `SORTITON_CACHE_DIR` | Fingerprint cache |
| `SORTITON_BACKUP` | `false` disables backups |
| `SORTITON_JOURNAL` | `false` disables the journal (undo then unavailable) |
| `SORTITON_FOLDER` / `SORTITON_TARGET` | GUI source / library target |
| `SORTITON_QT_SCALE` | Extra UI scale, e.g. `1.25` |

## Development

Run `tools/checks.sh` and `tools/build_app.sh`; see `CONTRIBUTING.md`.

## License

MIT. See `LICENSE`.
