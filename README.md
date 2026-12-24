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
| `sortiton-*.tar.gz` | Unpack, run `Sortiton-*/Sortiton/Sortiton` or `Sortiton-*/sortiton` |
| Source (Python 3.12+) | `pipx install "git+https://github.com/Chuu2byou/Sortiton.git"` |

Releases include PySide6 and mutagen; `ffmpeg` is required.
The command line needs no GUI toolkit: PySide6 lives in the `gui` extra, so a
headless machine installs without it and `sortiton-gui` then explains what is
missing. For the window from source: `pipx inject sortiton PySide6`.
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
| `analyze` | Evaluate an export folder with a local LLM |
| `audit` | Read-only prefilter, allowlist, optional juror and review queue (`run`, `review`, `calibrate`) |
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

### Audit (dry-run)

`sortiton audit run <input> --out audit-out --no-llm` erzeugt eine
Review-Queue, sichere Auto-Vorschläge, ignorierte FS-Sanitizer-Fälle und eine
Zusammenfassung. Die Queue lässt sich im Qt-Fenster im Tab **Audit Review**
prüfen (Resume über `feedback.jsonl`, Filter, Allowlist-Vorschlag,
Kalibrierung; nur lesend für Medien und aktive Allowlist). Details,
Konfiguration und Regressionstabelle stehen in
[`sortiton/audit/README.md`](sortiton/audit/README.md).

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
- A run that stops halfway names what it already did: the copies that exist in
  the target and the files that were already placed. A failed backup is
  reported as a partial effect with its paths, not as a harmless refusal.
- Files whose tags cannot be read are counted separately from files that need
  no change. A folder where nothing is readable is an error, not "nothing to
  do"; the GUI shows the count next to the other result counters.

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

The fingerprint cache is keyed by size and nanosecond timestamp plus a format
version, so a file rewritten within the same second is noticed and an older
cache is recomputed instead of trusted. In a duplicate report the percentage of
a group measures the weakest confirmed link in that group - not the similarity
of every pair inside it.

## Lokale Auswertung mit llama.cpp

`sortiton analyze` liest einen vorhandenen Export-Ordner (nur lesend), schickt
die Berichte und TSV-Chunks an ein lokales Modell hinter `llama-server` und
schreibt Vorschläge: `bericht.md`, `my_rules.vorschlag.ini`,
`fixes.vorschlag.csv`, `verworfen.md` und `vorschlaege.json`. Musikdateien und
`my_rules.ini` werden dabei nie verändert; Vorschläge werden nie automatisch
angewendet. Regeln übernimmst du von Hand, Fixes prüfst du zuerst als Vorschau.

```bash
sortiton export ~/Musik -o /tmp/export --fingerprint
llama-server -m modell.gguf --port 8080 --ctx-size 12288 --reasoning-budget 512 &
sortiton analyze /tmp/export -o /tmp/vorschlaege \
    --llm-url http://127.0.0.1:8080/v1
sortiton fixes /tmp/vorschlaege/fixes.vorschlag.csv --root ~/Musik  # Vorschau
# Regeln aus /tmp/vorschlaege/my_rules.vorschlag.ini in my_rules.ini übernehmen
```

Alternativ startet `--llm-gguf modell.gguf` den `llama-server` selbst auf
einem freien Port und beendet ihn am Ende; `--llm-url` und `--llm-gguf` lassen
sich nicht kombinieren. Die Daten gehen nur an die angegebene URL. Mit einem
lokalen Server (`--llm-url` auf `127.0.0.1` oder `--llm-gguf`) verlassen sie
den Rechner nicht; bei einem externen Server bist du selbst für Datenschutz und
die richtige `--ctx-size` verantwortlich. `analyze` aktiviert den Denkmodus
über `chat_template_kwargs: {"enable_thinking": true}` und begrenzt ihn beim
selbst gestarteten Server mit `--reasoning-budget` (Standard: 512 Tokens, `0`
schaltet Denken ab); bei `--llm-url` gilt weiterhin das Budget des laufenden
Servers, und `analyze` weist mit einem Hinweis darauf hin. Der Server sollte
dort ebenfalls ein positives `--reasoning-budget` (z. B. 512) erhalten.
Reicht das Budget nicht für eine Antwort, fragt `analyze` automatisch ohne
Denkmodus nach und verdoppelt danach das Ausgabebudget (bis 4096 Tokens), statt
dieselbe Anfrage zu wiederholen; Server, die `chat_template_kwargs` nicht kennen,
werden ohne dieses Feld erneut gefragt. Ältere llama.cpp-Builds ohne
`--reasoning-budget` müssen aktualisiert werden. Mit
`--max-chunks 2`
lassen sich Testläufe mit wenigen Chunks durchführen; Antworten werden pro
Chunk unter `cache_dir/llm` zwischengespeichert (`--no-cache` schaltet das ab).

## Duplicates

`sortiton dedupe ~/Music` previews exact duplicates; `--apply` moves them to
`.duplicates/` below the scanned root. Nothing is deleted. `--by tags` also
matches artist, title, album and duration and needs mutagen or ffprobe.
`sortiton restore --apply` moves them back.

Tag mode is a heuristic and says so before it moves anything: different
encodings of the same recording may be grouped, files that sound alike but
carry different tags are not. Nothing is deleted automatically - check the
preview before `--apply`.

## CSV corrections

`sortiton fixes corrections.csv --apply` re-reads every file right before it
writes: a value that changed since the preview is skipped and reported instead
of being overwritten. All rows of one file go into a single write and a single
journal entry, so a failure cannot leave a file half corrected.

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

`tools/roundtrip.sh <sortiton-command>` writes real tags, checks them with
`ffprobe` and undoes the run again. The release workflow runs it against the
frozen CLI, the wheel and the packed tarball, so a broken tag writer fails the
build instead of the user.

The window keeps the folder check off the GUI thread: typing in a path field
queues one background walk per path, and a change it finds invalidates the
preview. Pending worker jobs are bounded, so a huge library cannot queue
thousands of futures at once.

## License

MIT. See `LICENSE`.
