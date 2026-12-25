"""The English translation catalog."""

from __future__ import annotations

EN: dict[str, str] = {
    "cli.description": "Clean tags, rename and sort a music library. Only --apply writes.",
    "cli.tags.help": "Clean tags (artist, album artist, title, album, genre)",
    "cli.tags.folder": "music folder (recursive)",
    "cli.tags.target": "optional folder: copy there and clean only the copies",
    "cli.tags.apply": "write the changes",
    "cli.rename.help": "Rename files from their tags",
    "cli.rename.folder": "music folder (recursive)",
    "cli.rename.target": "optional folder: copy there and rename only the copies",
    "cli.rename.pattern": 'name pattern (default: "%%artist%% - %%title%%")',
    "cli.rename.apply": "rename the files",
    "cli.sort.help": "Sort into artist/album folders",
    "cli.sort.source": "source folder (unsorted)",
    "cli.sort.target": "target folder (library)",
    "cli.sort.pattern": 'file name pattern (default: "%%artist%% - %%title%%")',
    "cli.sort.move": "move instead of copy",
    "cli.sort.apply": "sort the files",
    "cli.all.help": "All-in-one: clean tags + rename + sort",
    "cli.all.source": "source folder (unsorted)",
    "cli.all.target": "target folder (library)",
    "cli.all.pattern": 'file name pattern (default: "%%artist%% - %%title%%")',
    "cli.all.move": "move instead of copy",
    "cli.all.apply": "run everything",
    "cli.rules.help": "Show or create your own rules (my_rules.ini)",
    "cli.rules.template": "write the template if the file does not exist yet",
    "journal.error.open": ("  ERROR: the journal could not be created - no file "
                           "was changed, because the run could not be undone."),
    "journal.error.write": ("  WARNING: the journal could not be written ({error}) - "
                            "this run may not be fully undoable."),
    "journal.error.intent": ("  ERROR: the intent for '{op}' could not be stored - "
                             "the file is left unchanged."),
    "journal.error.complete": ("  ERROR: the completion for '{op}' could not be stored - "
                               "the run is stopped."),
    "journal.error.stopped": ("  Run stopped: the completion of the last change is not "
                              "stored in the journal. The intent stays visible."),
    "journal.unresolved": ("  NOTE: {count} open intent(s) without a completion - "
                           "not undone automatically."),
    "journal.damaged": ("  WARNING: the journal contains {count} unreadable line(s); "
                        "the plan may be incomplete."),
    "journal.legacy": ("  NOTE: {count} entry/entries without a proven file identity "
                       "(older journal) - the content at the path is not checked."),
    "cli.log_file": "  Log file: {path}",
    "cli.scan.help": "count files, albums and artists (nothing is changed)",
    "cli.scan.folder": "music folder (recursive)",
    "cli.quiet": "suppress the progress line on stderr",
    "cli.export.help": "Read a music folder and write reports for an LLM (read only)",
    "cli.export.folder": "music folder (recursive)",
    "cli.export.output": "output folder (default: a timestamped folder under the export directory)",
    "cli.export.chunk": "characters per tracks_partNN.tsv (default: 60000)",
    "cli.export.examples": "examples per report section (default: 40)",
    "cli.export.jsonl": "also write alle_tags.jsonl with all tags",
    "cli.export.check_case": "flag upper/lower case differences only",
    "cli.export.fingerprint": "compare audio fingerprints (needs fpcalc)",
    "cli.export.fp_seconds": "seconds per fingerprint (default: 120)",
    "cli.export.fp_threshold": "similarity threshold 0.0-1.0 (default: 0.70)",
    "cli.export.threads": "parallel readers (default: number of CPUs)",
    "cli.tags.backup": "copy the files into a backup folder before writing",
    "cli.tags.track_format": ('track/disc numbers: keep, number (1/11 -> 1) or '
                              'padded (1 -> 01)'),
    "cli.tags.diff": "show the planned tag changes grouped by field",
    "cli.tags.diff_csv": "write the planned tag changes as a fixes CSV",
    "cli.all.backup": "copy the files into a backup folder before writing",
    "cli.all.track_format": ('track/disc numbers: keep, number (1/11 -> 1) or '
                             'padded (1 -> 01)'),
    "cli.all.diff": "show the planned tag changes grouped by field",
    "cli.all.diff_csv": "write the planned tag changes as a fixes CSV",
    "cli.rule_warning": "  RULE WARNING: {text}",
    "cli.custom_rules": "  Custom rules: {summary}  ({file})",
    "cli.cancelled": "  Cancelled.",

    "external.error.missing": "  ERROR: missing tool(s): {tools}",
    "external.hint.ffprobe": ("  ffprobe is missing - install ffmpeg "
                              "(Debian/Ubuntu: sudo apt install ffmpeg | "
                              "Fedora: sudo dnf install ffmpeg | "
                              "Arch: sudo pacman -S ffmpeg)."),
    "external.hint.ffmpeg": ("  ffmpeg is missing - install ffmpeg "
                             "(Debian/Ubuntu: sudo apt install ffmpeg | "
                             "Fedora: sudo dnf install ffmpeg | "
                             "Arch: sudo pacman -S ffmpeg)."),
    "external.hint.fpcalc": ("  fpcalc is missing - Debian/Ubuntu: "
                             "sudo apt install libchromaprint-tools | "
                             "Fedora: sudo dnf install chromaprint-tools | "
                             "Arch: sudo pacman -S chromaprint."),
    "external.hint.mutagen": "  mutagen is missing - run: pip install mutagen.",

    "export.title": "EXPORT - reports for an LLM (read only)",
    "export.done": "  Done: {files} file(s) -> {outdir}",
    "export.cancelled": "  Cancelled - partial output kept in {outdir}",
    "export.fp.cache": "  Fingerprints: {cached} from cache, {todo} to compute",
    "export.fp.unknown_error": "unknown error",
    "export.fp.failed": ("  Note: {count} file(s) without fingerprint, "
                         "details in fpcalc_fehler.log"),
    "export.error.threshold": "  ERROR: --fp-threshold must be between 0.0 and 1.0.",
    "export.error.minimum": "  ERROR: {option} must be at least {minimum}.",
    "export.error.maximum": "  ERROR: {option} must be at most {maximum}.",
    "export.error.number": "  ERROR: {option} must be a finite number.",
    "export.error.outdir": "  ERROR: cannot create the output folder {path}: {error}",
    "export.error.no_files": "  ERROR: no audio files found.",
    "export.error.write": "  ERROR: cannot write into {path}: {error}",
    "export.error.rollback": ("  ERROR: publication failed ({error}) and the rollback failed "
                              "as well. The backup of the previous report is kept: {path}"),
    "export.error.manifest_conflict": ("  ERROR: {path} does not belong to Sortiton "
                                       "and is left unchanged."),
    "cli.export.report_lang": "report language (default: the interface language)",
    "export.fp.progress": "computing …",

    "fixes.title": "FIXES - single tag corrections from a CSV",
    "fixes.label.csv": "  CSV: {value}",
    "fixes.label.rows": "  Rows: {value}",
    "fixes.writing": "  Writing {count} correction(s) …",
    "fixes.done": "  Done: {changed} changed, {skipped} skipped of {total} row(s)",
    "fixes.hint.apply": "  Preview only - run again with --apply to write.",
    "fixes.warn.empty": "    note: an empty value deletes the '{field}' field",
    "fixes.skip.changed": ("  line {line}: {path} [{field}] - value changed "
                           "(expected '{expected}', found '{current}'), skipped"),
    "fixes.skip.late": ("  line {line}: {path} [{field}] - value changed since the preview "
                        "(expected '{expected}'), not written"),
    "fixes.row_error": "  line {line}: rejected - {reason}",
    "fixes.error.csv": "  ERROR: CSV file not found: {path}",
    "fixes.error.read": "  ERROR: cannot read {path}: {error}",
    "fixes.error.encoding": ("  ERROR: {path} is not UTF-8 encoded "
                             "(e.g. Windows-1252); please save it as UTF-8."),
    "fixes.error.no_rows": "  ERROR: no usable rows in {path}.",
    "fixes.error.columns": "expected 4 columns (path;field;old;new), found {count}",
    "fixes.error.path": "missing path",
    "fixes.error.root_required": "relative path needs --root",
    "fixes.error.outside_root": "path is outside --root",
    "fixes.error.extension": "not an audio file: '{path}'",
    "fixes.error.missing_file": "file not found: '{path}'",
    "fixes.error.field": "unknown field '{field}'",
    "fixes.error.value": "invalid value '{value}' for field '{field}'",
    "fixes.error.duplicate": "duplicate row for '{path}' field '{field}'",
    "fixes.error.unreadable": "cannot read tags of '{path}'",
    "cli.fixes.help": "Apply single tag corrections from a CSV (path;field;old;new)",
    "cli.fixes.file": "CSV file with the corrections",
    "cli.fixes.root": "root folder the CSV paths are relative to",
    "cli.fixes.apply": "write the corrections",
    "cli.fixes.backup": "copy the files into a backup folder before writing",

    "dedupe.title": "DEDUPE - move duplicate files into .duplicates",
    "dedupe.label.mode": "  Mode     : {value}",
    "dedupe.label.target": "  Move to  : {value}",
    "dedupe.mode.content": "identical file content",
    "dedupe.mode.tags": "same artist + title + album + duration",
    "dedupe.mode.tags.hint": ("  note: tag mode is a heuristic - different encodings of "
                              "the same recording may be grouped, files that sound alike "
                              "but carry different tags are not."),
    "dedupe.found": "  Found {groups} duplicate group(s) - {files} file(s) can move.",
    "dedupe.group": "  Group {index}: keeping `{keeper}`, moving {count} file(s)",
    "dedupe.move": "    `{source}`  ->  `{target}`",
    "dedupe.moving": "  Moving {count} duplicate(s) …",
    "dedupe.none": "  No duplicates found.",
    "dedupe.done": "  Duplicates: {changed} file(s) in {groups} group(s), {total} scanned.",
    "dedupe.hint.apply": "  Preview only - run again with --apply to move them.",
    "dedupe.skip.changed": "  Skipped (changed since the scan): {name}",
    "dedupe.error.mode": "  ERROR: unknown mode: {mode}",
    "dedupe.error.read": "  ERROR: cannot read {name}: {error}",
    "cli.dedupe.help": "Move duplicate audio files into .duplicates (never deletes)",
    "cli.dedupe.folder": "music folder to scan",
    "cli.dedupe.by": "what counts as a duplicate (default: content)",
    "cli.dedupe.apply": "move the duplicates into .duplicates",


    "export.report.summary.title": "# Music folder summary",
    "export.report.summary.folder": "- Folder: `{root}`",
    "export.report.summary.created": "- Created: {date}",
    "export.report.summary.files": "- Files: **{n}** (read errors: {errors})",
    "export.report.summary.size": "- Total size: {gb:.2f} GB",
    "export.report.summary.duration": "- Total duration: {hours:.1f} hours",
    "export.report.summary.loose": ("- Loose files directly in the root folder "
                                    "(unsorted): {count}"),
    "export.report.summary.warning": ("> [!WARNING]\n"
                                      "> No file could be read successfully."),
    "export.report.formats.title": "## Formats",
    "export.report.formats.bitrate": ("- Bitrate {codec}: median {median:.0f} kbps, "
                                      "below {threshold} kbps: {below} of {total}"),
    "export.report.formats.no_cover": "- Without cover: {count}",
    "export.report.tags.title": ("## Missing tags (number of files; `disc` is usually "
                                 "missing for single CDs)"),
    "export.report.tags.entry": "- {field}: {count} ({percent:.1f} %)",
    "export.report.tags.disc": ("- disc: {count} ({percent:.1f} %; usually fine for "
                                "single CDs)"),
    "export.report.folders.title": "## Top folders (files)",
    "export.report.folders.root": "(root)",
    "export.report.genres.title": "## Genres (all, with count)",
    "export.report.dates.title": "## Date formats in the year tag",
    "export.report.dates.entry": "- {format}: {count}{example}",
    "export.report.dates.example": " (e.g. `{path}`)",
    "export.report.decades.title": "## Decades",
    "export.report.decades.entry": "- {prefix}0s: {count}",
    "export.report.artists.title": "## Top artists",
    "export.report.tracks.title": "## Track number quality per multi-track album",
    "export.report.tracks.checked": "- Multi-track albums/folders checked: {count}",
    "export.report.tracks.missing_multi": ("- Files with a missing track tag inside these "
                                           "multi-track albums: {count}"),
    "export.report.tracks.albums_missing": ("- Albums with at least one missing track tag: "
                                            "{count}"),
    "export.report.tracks.all_missing": ("- Albums where all track tags are missing: "
                                         "{count}"),
    "export.report.tracks.gap_albums": "- Albums with reliable track number gaps: {count}",
    "export.report.tracks.sparse": ("- Other albums with very sparse/unclear number "
                                    "sequences: {count}"),
    "export.report.tracks.incomplete.title": "### Missing track tags ({count})",
    "export.report.tracks.incomplete.note": ("_A missing track tag is not automatically "
                                             "counted as a missing track._"),
    "export.report.tracks.incomplete.all": ("{label} / `{album}`: ALL {total} track tags "
                                            "are missing"),
    "export.report.tracks.incomplete.some": ("{label} / `{album}`: {missing} of {total} "
                                             "track tags are missing"),
    "export.report.tracks.gaps.title": "### Reliable track number gaps ({count})",
    "export.report.tracks.gaps.note": ("_Only dense sequences from 1 or explicit totals "
                                       "(e.g. 03/12) count as a gap._"),
    "export.report.tracks.gaps.entry": "{label} / `{album}`: reliable gaps -> {gaps}",
    "export.report.tracks.gaps.more": ", ... ({count} gaps)",
    "export.report.tracks.no_album": "(no album)",
    "export.report.anomalies.title": "# Automatically found anomalies",
    "export.report.anomalies.note": ("_Hints only, no proven errors. The comparison "
                                     "ignores case, accents, spaces and hyphen kinds._"),
    "export.report.variants.title": "## {title} ({count})",
    "export.report.variants.artist": "Artist: spelling differs only",
    "export.report.variants.albumartist": "Album artist: spelling differs only",
    "export.report.variants.album": "Album (per artist): spelling differs only",
    "export.report.variants.genre": "Genre: spelling differs only",
    "export.report.folder_artist.title": ("## Top folder does not match the album "
                                          "artist/artist tag ({count} pairs)"),
    "export.report.folder_artist.note": ("_Already factored out: truncated folder names "
                                         "(from {trunc} characters accepted as the start "
                                         "of the tag) and folders that match one of "
                                         "several artists in the tag ({skipped} files "
                                         "affected, folder and album check together)._"),
    "export.report.folder_album.title": ("## Album folder does not match the album tag "
                                         "({count} pairs)"),
    "export.report.folder_tag": 'Folder "{folder}" <-> tag "{tag}" ({count}x)',
    "export.report.style.title": "## Style problems in tags ({count} files)",
    "export.report.style.junk": "junk in {field} ('{match}')",
    "export.report.style.double_space": "double spaces in {field}",
    "export.report.style.track_in_title": "track number in the title tag",
    "export.report.style.underscores": "underscores instead of spaces in the title",
    "export.report.style.all_caps": "{field} all upper case",
    "export.report.style.all_lower": "{field} all lower case",
    "export.report.field.title": "title",
    "export.report.field.artist": "artist",
    "export.report.field.album": "album",
    "export.report.field.albumartist": "album artist",
    "export.report.field.genre": "genre",
    "export.report.filename.title": ("## File name does not contain the title tag "
                                     "({count}; `: / ? * |` -> `_` and truncated names are "
                                     "already factored out)"),
    "export.report.filename.entry": '`{path}` (title tag: "{title}")',
    "export.report.covers.title": "## Covers ({count} files without an embedded cover)",
    "export.report.covers.note": ("_A folder image (cover.jpg, folder.jpg, front.jpg, …) is "
                                  "reported only; nothing is embedded automatically._"),
    "export.report.covers.unembedded.title": ("### Cover file present, not embedded "
                                              "({folders} folder(s), {files} file(s))"),
    "export.report.covers.unembedded.entry": "- `{folder}` - {cover} ({count} file(s))",
    "export.report.covers.missing.title": ("### Neither embedded nor a cover file "
                                           "({folders} folder(s), {files} file(s))"),
    "export.report.covers.missing.entry": "- `{folder}` ({count} file(s))",
    "export.report.duplicates.title": ("## Possible duplicates (same artist+title) "
                                       "({count} groups)"),
    "export.report.inconsistent.title": ("## Folders with inconsistent album/album "
                                         "artist/genre ({count}; root excluded)"),
    "export.report.dup_tracks.title": ("## Duplicate track numbers in the same folder+album "
                                       "({count})"),
    "export.report.samplers.title": ("## Suspected samplers without an explicit album "
                                     "artist ({count})"),
    "export.report.sampler.missing_albumartist": ("`{dir}` ({artists} artists, album "
                                                  "artist missing for {missing}/{total})"),
    "export.report.sampler.various": ("`{dir}` ({artists} artists, album artist always "
                                      "\"Various Artists\")"),
    "export.report.errors.title": "## Read errors ({count})",
    "export.report.unreadable": "unreadable",
    "export.report.list.empty": "- (none)",
    "export.report.list.more": "- ... ({count} more)",
    "export.report.date.empty": "(empty)",
    "export.report.date.year": "YYYY",
    "export.report.date.ymd": "YYYY-MM-DD",
    "export.report.date.ymd_dot": "YYYY.MM.DD",
    "export.report.date.ym": "YYYY-MM",
    "export.report.date.slash_ymd": "YYYY/MM/DD",
    "export.report.date.slash_ym": "YYYY/MM",
    "export.report.date.dmy": "DD.MM.YYYY",
    "export.report.date.iso": "ISO timestamp",
    "export.report.date.range": "YYYY-YYYY (range)",
    "export.report.date.other": "free text / other",
    "export.report.fp.title": ("## Audio fingerprint duplicates ({groups} groups; "
                               "{n_fp}/{n_total} files had a fingerprint; base threshold "
                               "{threshold:.0%})"),
    "export.report.fp.note": ("_The rating combines audio similarity, artist+title, album, "
                              "duration and a duplicate marker in the file name. The "
                              "percentage of a group is the *weakest confirmed link* "
                              "inside it, not the similarity of every single pair: "
                              "further files can be attached through a chain of similar "
                              "recordings. A high fingerprint value alone does not prove "
                              "an identical recording. Versions, covers, instrumentals, "
                              "edits and different language versions can reach high "
                              "similarity too. A technical quality hint names a variant "
                              "with a higher bitrate for likely duplicates but never "
                              "deletes or prefers anything automatically._"),
    "export.report.fp.bucket.title": "### {title} ({count} groups)",
    "export.report.fp.bucket.sehr_wahrscheinlich": "Very likely a real duplicate",
    "export.report.fp.bucket.wahrscheinlich": "Likely duplicate",
    "export.report.fp.bucket.pruefen": "Check - could be another version",
    "export.report.fp.bucket.aehnlich": "Similar recording / possible variant",
    "export.report.fp.flag.same_identity": "artist+title equal",
    "export.report.fp.flag.diff_identity": "artist/title differ",
    "export.report.fp.flag.same_duration": "duration similar",
    "export.report.fp.flag.diff_duration": "duration differs",
    "export.report.fp.flag.same_album": "album equal",
    "export.report.fp.flag.marker": "duplicate marker in the file name",
    "export.report.fp.quality_hint": "; higher bitrate: `{path}` ({kbps}k)",
    "export.prompt": """\
# Task: check a music library and suggest improvements

You get the tag export of my music folder:
- `01_zusammenfassung.md` - summary and statistics
- `02_auffaelligkeiten.md` - automatically found anomalies
- `03_duplikate.md` - audio fingerprint duplicates (if present)
- {part_files} - one line per file (tab separated): {cols}
  (`path` is relative to the music folder, `sek` = duration in seconds, `cover` = j/n;
  several values of one tag are separated by " | ")
- `alle_tags.jsonl` - every tag of every file, one JSON object per line (only with `--jsonl`)
- `fpcalc_fehler.log` - errors of the fingerprint tool (only if they occurred)

The lists in `01_*` and `02_*` are cut off after a few examples ("... (N more)").
The TSV files are complete - use them whenever something must be exhaustive.

My sorting software (Sortiton) works with rules in a `my_rules.ini`.

## Rules that are already active
Do not repeat these; only add what is missing or contradicts them.

```ini
{rules}
```

## What I want from you
1. **Overview:** What is the state of the library? What are the biggest issues?
2. **Rules for `my_rules.ini`** - for recurring things (spellings of artists,
   unify genres), exactly in this format:
   ```ini
   [Artist]
   Wrong Artist = Right Artist

   [Artist Regex]
   ^Wrong Artist$ = Right Artist

   [Genre]
   Wrong Genre = Right Genre
   Junk Genre =

   [Protected]
   Simon & Garfunkel
   ```
   `[Artist]` replaces the text **anywhere** in the value: a rule `Rock = Stone`
   also turns "Rockstar" into "Stonestar". Use `[Artist Regex]` with `^...$`
   when only the complete name may match.
3. **Single corrections** for files a rule does not cover, as a semicolon CSV:
   `path;feld;alt;neu` (feld = artist, albumartist, album, title, track, disc, year, genre)
   `alt` must match the TSV cell **exactly** - including `1/3` in `track` and the
   raw text in `year` - otherwise the row is skipped. Save it and run
   `sortiton fixes datei.csv --root ~/Music` (preview) or add `--apply`.
4. **Folder/file names:** Where does the folder structure not match the tags?
   Suggest a consistent scheme.
5. **Duplicates, samplers, missing covers/tags and track numbers** briefly prioritized.

## Rules for you
- Do not invent anything. Only suggest years, albums or the like when they clearly
  follow from the data; otherwise mark them as a question.
- Do NOT touch upper/lower case: UPPERCASE, lowercase-only and other stylizations
  (e.g. "Ado - KIRA", "amnesia", "deadmau5") are usually the original spelling and correct.
  Report only cases where the SAME album/artist appears in several spellings.
- Special characters in file names were often replaced by the file system with `_` (`: / ? * |`) -
  that is not an error. `(2)` in a file name hints at a duplicate file.
- Genres can contain countries, languages, fandoms, platform categories (e.g. "Music",
  "Film & Animation") or fun tags. Suggest a small, sensible list of real genres
  and ask me about borderline cases (e.g. "Hololive", "Japanese") whether I want to
  keep them. You may correct misspelled abbreviations (EDM, R&B, IDM, UK ...).
- Audio fingerprint groups are graded by similarity. The same recording (copy) and a related
  version (instrumental, cover, another language, edit, short version) are NOT the same.
  Keep versions, merge real copies and name the better file (higher bitrate, full duration,
  correct folder) when doing so.
- If a folder name differs from the tags, tell me whether the folder or the tag
  should be adjusted.
- Tags that match the original are correct - "anomalies" of the summary are only
  hints, not errors. Check yourself whether something is really wrong.
- When unsure, ask rather than guess.
- Work through the parts in order; output only the *changes* per part.
- At the end: one merged, deduplicated `my_rules.ini`.

There are {n} file(s) in {parts} part(s). Start with the summary.
""",

    "export.prompt.no_rules": "# (no custom rules yet - `my_rules.ini` is empty or missing)",

    "log.title": "# Sortiton - log",
    "log.start": "# Start   : {time}",
    "log.command": "# Command : {command}",
    "log.system": ("# System  : ffprobe={ffprobe}, mutagen={mutagen}, "
                   "read={read} workers, write={write} workers"),
    "log.end": "# End     : {time}",
    "log.end_rc": "# End     : {time}  (rc={rc})",
    "log.available": "ok",
    "log.missing": "missing",
    "log.mode.preview": "PREVIEW (nothing will be changed)",
    "log.mode.live": "LIVE (changes will be written)",
    "log.mode_line": "  Mode: {mode}",

    "file.error.no_free_name": "No free target name found for: {path}",

    "task.error.folder": "  ERROR: Folder not found: {path}",
    "task.error.source": "  ERROR: Source folder not found: {path}",
    "task.error.target_required": "  ERROR: --move requires a target folder.",
    "task.error.target_missing": "  ERROR: A target folder is required.",
    "task.error.target_invalid": "  ERROR: Target is not a writable folder: {path}",
    "task.error.target_in_source": ("  ERROR: The target folder must not be the source "
                                    "folder or lie inside it: {target}"),
    "task.label.folder": "  Folder  : {value}",
    "task.label.source": "  Source  : {value}",
    "task.label.target": "  Target  : {value}",
    "task.label.copy_target": "  Copy to : {value}",
    "task.label.pattern": "  Pattern : {value}",
    "task.label.files": "  Files   : {value}",
    "task.diff.title": "  Planned tag changes",
    "task.diff.none": "  No tag changes.",
    "task.diff.csv": "  Diff CSV: {path} ({count} row(s))",
    "task.diff.csv_error": "  ERROR: Could not write the diff CSV ({path}): {error}",
    "task.diff.csv_exists": ("  ERROR: Conflict: diff CSV target already exists, "
                             "nothing written ({path})"),
    "task.label.mode": "  Mode    : {value}",
    "task.title.tags": "MUSIC - TAG CLEANUP",
    "task.title.rename": "MUSIC - RENAME (tags -> file name)",
    "task.title.sort": "MUSIC - SORT  [{action}]",
    "task.title.all": "MUSIC - ALL-IN-ONE  (tags -> rename -> sort)",
    "task.action.move": "MOVE",
    "task.action.copy": "COPY",
    "task.writing": "  Writing {count} file(s) …",
    "task.progress.writing": "writing …",
    "task.progress.sorting": "sorting …",
    "task.progress.copying": "copying …",
    "task.ok": "  OK: {name}",
    "task.error.file": "  ERROR '{name}': {error}",
    "task.error.unreadable": "  SKIPPED (no reader could read it): {name}",
    "task.unreadable.count": ("  Unreadable: {count} of {total} file(s) - they were "
                              "neither checked nor changed."),
    "task.tags.nothing": "  Nothing to change - every readable file is already clean.",
    "task.tags.none_readable": ("  ERROR: none of the {total} file(s) could be read. "
                                "That is a reading problem, not a clean library."),
    "task.skip.symlink": "  SKIPPED (symbolic link, left unchanged): {name}",
    "task.progress.backup": "backing up …",
    "task.backup.done": "  Backup of {count} file(s): {path}",
    "task.backup.failed": "  Backup folder could not be created ({path}): {error}",
    "task.backup.prune_failed": "  Could not remove old backup '{path}': {error}",
    "task.backup.incomplete": ("  Backup is incomplete; no file was changed. "
                               "Partial backup: {path}"),
    "task.backup.aborted": "  Run stopped: the requested backup is not complete.",
    "task.copy.aborted": "  Run stopped: the copy is not complete.",
    "task.copy.partial": ("  WARNING: {count} copy/copies already exist in {path}. "
                          "The run stopped, but the target folder is no longer "
                          "untouched - those files stay there."),
    "task.backup.file_error": "  BACKUP FAILED '{name}': {error}",
    "task.scan.done": "  {files} files · {albums} albums · {artists} artists",
    "task.tags.done": "  Done. Files changed: {changed} / {total}",
    "task.rename.done": "  Renamed: {renamed}   Already correct/skipped: {skipped}",
    "task.rename.stale": ("  Run stopped: the plan is stale - '{name}' was changed "
                          "or removed since the preview."),
    "task.rename.changed": "the file changed since the preview: {name}",
    "task.rename.conflict": "the target is occupied now: {name}",
    "task.rename.partial": ("  Partly executed: {done} of {total} steps; the "
                            "remaining files were left unchanged."),
    "task.sort.done": "  Processed: {done} / {total}   Skipped: {skipped}",
    "task.placed": "  Placed: {count}",
    "task.copied": "  Copied: {count}",
    "task.error.count": "  Errors: {count}",
    "task.hint.apply": "  --> Append --apply to write.",
    "task.hint.apply_run": "  --> Append --apply to run it.",
    "task.step": "#  {title}",
    "task.aborted": "  ABORTED in '{title}' (rc={rc}).",
    "task.cancelled": "  Cancelled.",
    "task.all.done": "  ALL-IN-ONE finished. ({mode})",
    "task.mode.applied": "applied",
    "task.mode.preview": "preview",
    "task.step.tags": "Clean tags",
    "task.step.rename": "Rename",
    "task.step.sort": "Sort",
    "task.step.label": "{index}/{total} · {title}",

    "rules.file": "  Rule file : {path}",
    "rules.created": "  Created   : {path}",
    "rules.present": "  Present   : {path}  (unchanged)",
    "rules.error.create": "  ERROR: could not create the template: {error}",
    "rules.loaded": "  Loaded    : {summary}",
    "rules.none": "no entries (file empty or comments only)",
    "rules.warning": "  WARNING   : {text}",
    "rules.status.ok": "  Status    : in order",
    "rules.warn.read": "Rule file could not be read ({file}): {error}",
    "rules.warn.write": "Rule file could not be updated ({file}): {error}",
    "rules.warn.invalid": "Rule file is invalid ({file}): {error}",
    "rules.warn.artist_no_equals": 'Artist rule "{rule}" without "=" - skipped (old = new).',
    "rules.warn.regex_no_equals": 'Regex rule "{rule}" without "=" - skipped (pattern = replacement).',
    "rules.warn.regex_invalid": 'Regex rule "{rule}" is invalid - skipped: {error}',
    "rules.warn.regex_too_long": 'Regex rule "{rule}" is too long - skipped.',
    "rules.warn.regex_unsafe": ('Regex rule "{rule}" contains nested/alternating '
                                'quantifiers (ReDoS risk) - skipped.'),
    "rules.warn.genre_no_equals": 'Genre rule "{rule}" without "=" - skipped (old = new).',
    "rules.warn.pipe_separator": ('Artist rule "{rule}" uses "|" - it is read like ";" '
                                  '(multi-value tags are joined with "; ").'),
    "rules.warn.protected_conflict": ('Artist rule "{rule}" is also listed under '
                                      '[Protected] - [Protected] wins, so the rule is ignored.'),
    "rules.summary.artists": "{count} artist",
    "rules.summary.artists_plural": "{count} artists",
    "rules.summary.regex": "{count} regex",
    "rules.summary.genre": "{count} genre",
    "rules.summary.protected": "{count} protected",

    "rules.defaults.body": """\
# -- Default rules ----------------------------------------------------------
#  These entries used to be built into the program. They are normal Custom
#  Rules now: change them, delete them or add your own entries below.

[Artist]
# Names that a separator joined wrongly:
Orchestr; a; Plays = Orchestra Plays

[Artist Regex]
# "A from B" / "A with B" become two artists; long "nunu..." chains collapse:
\\s+from\\s+ = ;
\\s+with\\s+ = ;
nu{16,} = nunununununununu

[Genre]
# Common spellings of music styles:
jpop = J-Pop
j pop = J-Pop
j-pop = J-Pop
jrock = J-Rock
j rock = J-Rock
j-rock = J-Rock
kpop = K-Pop
k pop = K-Pop
k-pop = K-Pop
cpop = C-Pop
c pop = C-Pop
c-pop = C-Pop
vtuber = VTuber
vocaloid = Vocaloid

[Protected]
# Example & Co
# Foo/Bar = Foo / Bar""",

    "rules.template.header": """\
# Your rules for Sortiton (my_rules.ini).
# Read on every run. Everything here is editable - there are no hidden rules.
#
#  Format: one rule per line "old = new"
#
#    [Artist]         replacements for artist / album artist
#                     (case is ignored)
#    [Artist Regex]   replacements using a regular expression (groups like \\1 work)
#    [Genre]          unify genre spellings -
#                     an empty value right of the "=" deletes the genre
#    [Protected]      names that must stay as they are (e.g. containing "&",
#                     "/" or ",") - they are never split. Optional:
#                     "= preferred spelling" after them.
#
#  The default rules below are active. Adjust them freely, delete them or add
#  your own entries. The examples are commented out (#).

[Artist]
# Sample Band = Sample Band Official

[Artist Regex]
# (?i)\\bsample\\s+band\\b = Sample Band

[Genre]
# synthpop = Synth-Pop
# junkgenre = 

[Protected]
# Example & Co
# Foo/Bar = Foo / Bar""",

    "gui.window.title": "Sortiton",
    "gui.button.custom_rules": "Custom Rules",
    "gui.chip.tool_ok": "{tool} ✓ {version}",
    "gui.chip.tool_ok_noversion": "{tool} ✓",
    "gui.chip.tool_missing": "{tool} missing",
    "gui.tab.tags": "Clean tags",
    "gui.tab.rename": "Rename",
    "gui.tab.sort": "Sort",
    "gui.tab.all": "Apply all",
    "gui.tab.tools": "Tools",
    "gui.button.preview": "Preview",
    "gui.button.change": "Change…",
    "gui.button.write_tags": "Write tags",
    "gui.button.rename": "Rename",
    "gui.button.sort": "Sort",
    "gui.button.run_all": "Run all",
    "gui.button.run_tool": "Run",
    "gui.button.write_fixes": "Write corrections",
    "gui.button.copy_prompt": "Copy prompt",
    "gui.button.open_export": "Open report",
    "gui.button.clear": "Clear",
    "gui.button.open_logs": "Open logs",
    "gui.button.insert_template": "Insert template",
    "gui.button.system_editor": "System editor",
    "gui.button.cancel": "Cancel",
    "gui.button.save": "Save",
    "gui.label.music_folder": "Music folder",
    "gui.label.source_folder": "Source folder",
    "gui.label.target_folder": "Target folder",
    "gui.label.target_folder.tags": "Clean into (optional)",
    "gui.label.target_folder.rename": "Rename into (optional)",
    "gui.label.pattern": "Name pattern",
    "gui.label.mode": "Mode",
    "gui.mode.copy": "Copy",
    "gui.mode.move": "Move",
    "gui.label.log": "Log",
    "gui.hint.tags": ("Cleans artist, album artist, title, album and genre. Own rules go "
                     "into “Custom Rules”, top right. Files are never moved or sorted. "
                     "With a target the folder is copied there and only the copies are "
                     "cleaned; the source keeps its tags."),
    "gui.hint.rename_placeholders": ("Placeholders: %artist%  %albumartist%  %album%  %title%"
                                     "  %track%  %disc%  %year%"),
    "gui.hint.sort": ("Target: artist/album/file – without an album tag only artist/file. "
                      "A taken name gets “ (2)”, “ (3)” …"),
    "gui.hint.all": "One run: clean tags → rename files → sort into the library.",
    "gui.hint.export": ("Read-only: reads the folder and writes the reports. "
                        "Nothing in the library is changed."),
    "gui.hint.fixes": ("Applies single tag corrections from a CSV (the export "
                       "prompt asks for exactly this shape). Only rows whose "
                       "current value still matches are written."),
    "gui.hint.rename": ("Renames files from their tags. The preview shows the new "
                        "names first - nothing is changed before “Rename”. With a "
                        "target the folder is copied there and only the copies are "
                        "renamed; the source keeps its names."),
    "gui.hint.dedupe": ("Moves duplicate audio files into .duplicates. Nothing is "
                        "deleted; restore brings them back. Identical content is "
                        "the default; tag mode needs a tag reader."),
    "gui.hint.tools": ("Helper tools that run on their own: export reports, apply "
                       "corrections from a CSV, or find duplicates."),
    "gui.confirm.tags.title": "Really write the tags?",
    "gui.confirm.tags.text": ("{changes} changes in {files} files:\n"
                              "artist, album artist, title, album and genre.\n\n"
                              "Files are never moved or sorted. This cannot be undone."),
    "gui.confirm.rename.title": "Really rename the files?",
    "gui.confirm.rename.text": ("{files} files will be renamed using the pattern:\n"
                                "{pattern}\n\nCollisions get “ (2)”, “ (3)” …"),
    "gui.confirm.sort.title": "Really sort?",
    "gui.confirm.sort.text": ("{files} files will be sorted by artist/album ({mode}) into:\n"
                              "{target}\n\nExisting files are never overwritten."),
    "gui.confirm.all.title": "Really run everything?",
    "gui.confirm.all.text": ("Three steps in one run for {files} files:\n\n"
                             "  1. Clean tags\n"
                             "  2. Rename files\n"
                             "  3. Sort into the library ({mode})\n\n"
                             "  Target: {target}"),
    "gui.confirm.note": "A preview changes nothing.",
    "gui.confirm.tools.title": "Really write the corrections?",
    "gui.confirm.tools.text": ("{changes} corrections from {files} CSV row(s) will "
                               "be written to the audio files."),
    "gui.confirm.dedupe.title": "Really move the duplicates?",
    "gui.confirm.dedupe.text": ("{files} duplicate file(s) from {folder} will be moved "
                                "into the hidden .duplicates folder. Nothing is "
                                "deleted; sortiton restore can bring them back."),
    "gui.confirm.ok": "Write the changes",
    "gui.confirm.backup": "Create a backup of the original files",
    "gui.confirm.append": "\n\nRun now?",
    "gui.dialog.pick_folder": "Choose folder",
    "gui.dialog.target_missing.title": "Target folder missing",
    "gui.dialog.target_missing.text": "Choose a target folder first.",
    "gui.dialog.target_invalid.title": "Invalid target folder",
    "gui.dialog.target_invalid.text": "The target folder cannot be created or written: {path}",
    "gui.dialog.target_in_source.title": "Target inside source folder",
    "gui.dialog.target_in_source.text": ("The target folder must not be the source folder "
                                         "or lie inside it:\n\nSource: {source}\n"
                                         "Target: {target}"),
    "gui.dialog.folder_missing.title": "Folder missing",
    "gui.dialog.folder_missing.text": "Choose a folder first.",
    "gui.dialog.folder_not_found.title": "Folder not found",
    "gui.dialog.folder_not_found.text": "This folder does not exist:\n{path}",
    "gui.dialog.file_not_found.title": "File not found",
    "gui.dialog.file_not_found.text": "This file does not exist:\n{path}",
    "gui.dialog.save_failed.title": "Saving failed",
    "gui.dialog.save_failed.text": "The rule file could not be written:\n\n{error}",
    "gui.status.ready": "ready",
    "gui.status.running": "running",
    "gui.status.failed": "failed (rc={rc})",
    "gui.status.cancelled": "cancelled",
    "gui.status.cancelling": "cancelling - closing when done",
    "gui.status.progress": "{current} / {total} · {text}",
    "gui.job.tags": "Tag cleanup",
    "gui.job.rename": "Rename",
    "gui.job.sort": "Sort",
    "gui.job.all": "Apply all",
    "gui.job.export": "Export reports",
    "gui.job.fixes": "Apply CSV corrections",
    "gui.job.dedupe": "Find duplicates",
    "gui.job.preview": "{name} (preview)",
    "gui.job.run": "{name} (run)",
    "gui.log.job": "▶ {description}",
    "gui.log.log_file": "  Log file: {path}",
    "gui.log.error": "ERROR:\n{text}",
    "gui.log.rule_warning": "  Rule warning: {text}",
    "gui.log.rules": "  {prefix}: {summary}  ({file})",
    "gui.log.no_rules": "no rules loaded",
    "gui.rules.prefix": "Custom rules",
    "gui.rules.prefix_saved": "Custom rules saved",
    "gui.rules.editor.title": "Custom Rules – my_rules.ini",
    "gui.rules.editor.heading": "Custom Rules",
    "gui.rules.editor.hint": 'One rule per line "old = new" - saved to {path}',
    "gui.rules.status.template": "Template inserted - not saved yet",
    "gui.rules.status.saved_warnings": "Saved, {count} warnings - see the log",
    "gui.rules.status.saved": "Saved ✓  ({summary})",
    "gui.rules.status.none": "no entries",
    "gui.rules.status.prefilled": "Prefilled - not saved yet",
    "gui.rules.status.reloaded": "Reloaded from disk",
    "gui.rules.status.missing": "The rule file does not exist on disk",
    "gui.button.reload": "Reload",
    "gui.button.overwrite": "Overwrite",
    "gui.button.discard": "Discard",
    "gui.button.keep_editing": "Keep editing",
    "gui.button.replace": "Replace",
    "gui.rules.conflict.title": "Rule file changed outside the editor",
    "gui.rules.conflict.text": ("The file was changed by another program since it was opened. "
                                "Reload the external version, overwrite it with the editor "
                                "content, or cancel."),
    "gui.rules.confirm_discard.title": "Discard changes?",
    "gui.rules.confirm_discard.text": ("The editor contains unsaved changes. Close it and "
                                       "discard them?"),
    "gui.rules.confirm_replace.title": "Replace the editor content?",
    "gui.rules.confirm_replace.text": ("The editor already contains unsaved text. "
                                       "Replace it with the new content?"),
    "gui.rules.confirm_template.title": "Insert template?",
    "gui.rules.confirm_template.text": ("The text in the field will be replaced by the template - "
                                        "the file itself stays unchanged until you save."),
    "gui.language.de": "DE",
    "gui.language.en": "EN",
    "gui.dialog.busy.title": "Please wait",
    "gui.dialog.busy.text": "A task is still running. Wait until it is done.",
    "gui.dialog.preview_stale.title": "Preview needed",
    "gui.dialog.preview_stale.text": ("The inputs changed or the last run already "
                                      "wrote its changes. Create a new preview "
                                      "before writing."),
    "gui.dialog.force_close.title": "Close anyway?",
    "gui.dialog.force_close.text": ("The task is still running. Closing now can "
                                    "interrupt a file in the middle of a write. "
                                    "Close anyway?"),
    "gui.dialog.filetype.csv": "CSV / text",
    "gui.dialog.filetype.all": "All files",
    "gui.dialog.close.title": "A task is still running",
    "gui.dialog.close.text": ("A task is still running. Cancel it and close the window "
                              "when it has stopped?"),

    "gui.button.settings": "Settings",
    "gui.button.hide_config": "Hide configuration",
    "gui.button.show_config": "Show configuration",
    "gui.button.choose_folder": "Choose folder",
    "gui.button.choose_file": "Choose file …",
    "gui.button.refresh": "Refresh",
    "gui.button.preview_create": "Create preview",
    "gui.button.details": "Show details",
    "gui.button.back": "Back",
    "gui.button.close": "Close",
    "gui.button.open_backup": "Open backup",
    "gui.button.open_settings": "Open settings",
    "gui.section.music_folder": "Music folder",
    "gui.section.folders": "Folders",
    "gui.section.options": "Options",
    "gui.section.active_rules": "Active cleanup",
    "gui.section.preview": "Preview",
    "gui.section.preview_summary": "Preview – summary of all changes",
    "gui.section.result": "Result",
    "gui.result.none": "No run yet – the counters of the last run appear here.",
    "gui.choice.report_lang.ui": "Same as the interface",
    "gui.choice.report_lang.en": "English",
    "gui.choice.report_lang.de": "German",
    "gui.tool.export": "Export",
    "gui.tool.export.run": "Start export",
    "gui.tool.fixes": "Fixes",
    "gui.tool.fixes.run": "Write corrections",
    "gui.tool.dedupe": "Duplicates",
    "gui.tool.dedupe.run": "Move duplicates",
    "gui.choice.by.content": "Identical content",
    "gui.choice.by.tags": "Same tags + duration",
    "gui.tools.section.files": "Files & folders",
    "gui.tools.section.report": "Report contents",
    "gui.tools.section.advanced": "Duplicates & speed",
    "gui.tools.section.more_options": "More options",
    "gui.tools.label.export.folder": "Music folder",
    "gui.tools.label.export.output": "Report folder (optional)",
    "gui.tools.label.fixes.file": "Corrections file (CSV)",
    "gui.tools.label.fixes.root": "Music folder",
    "gui.tools.label.dedupe.folder": "Music folder",
    "gui.tools.label.dedupe.by": "What counts as a duplicate",
    "gui.tools.badge.readonly": "read only",
    "gui.tools.badge.writes": "writes files",
    "gui.tools.readonly_note": "Reads only – nothing is changed.",
    "gui.tools.fine_tuning_hint": ("Report length, duplicate check and reader count "
                                   "are set up in the settings."),
    "gui.label.last_entries": "Latest entries",
    "gui.stats.unknown": "No folder scanned yet",
    "gui.stats.scanning": "Counting files …",
    "gui.stats.press_refresh": "“Refresh” counts the files",
    "gui.stats.summary": "{files} audio files · {albums} albums · {artists} artists",
    "gui.pill.artist": "Artist {count}",
    "gui.pill.regex": "Pattern {count}",
    "gui.pill.genre": "Genre {count}",
    "gui.pill.protected": "Protected {count}",
    "gui.pill.none": "No custom rules",
    "gui.pill.warnings": "{count} warnings",
    "gui.preview.none": "No preview yet. “Create preview” shows what would change.",
    "gui.preview.run_first": "Create a preview first",
    "gui.preview.running": "Preview is being created …",
    "gui.preview.stale": "Preview is outdated, create it again",
    "gui.preview.unchanged": "Nothing to do - everything is already correct.",
    "gui.preview.summary_tags": "{changes} changes in {files} files",
    "gui.preview.summary_files": "{files} files affected",
    "gui.preview.more": "+{count} more",
    "gui.preview.collapse": "− Collapse",
    "gui.preview.details.count": "{count} change",
    "gui.preview.details.count_plural": "{count} changes",
    "gui.preview.details.truncated": ("Only the first {shown} of {total} changes "
                                      "are shown."),
    "gui.preview.details.empty_value": "(empty)",
    "gui.preview.column.field": "Field",
    "gui.preview.column.old": "Before",
    "gui.preview.column.new": "After",
    "gui.preview.column.more": "More",
    "gui.field.artist": "Artist",
    "gui.field.album_artist": "Album artist",
    "gui.field.title": "Title",
    "gui.field.album": "Album",
    "gui.field.genre": "Genre",
    "gui.field.track": "Track",
    "gui.field.disc": "Disc",
    "gui.field.year": "Year",
    "gui.field.file": "File",
    "gui.field.folder": "Folder",
    "gui.result.changed": "changed",
    "gui.result.planned": "changes planned",
    "gui.result.analysed": "files analysed",
    "gui.result.skipped": "skipped",
    "gui.result.unreadable": "unreadable (not checked)",
    "gui.result.kept": "kept (explicitly chosen)",
    "gui.result.errors": "errors",
    "gui.result.tags_changed": "tags cleaned",
    "gui.result.copied": "files copied",
    "gui.result.renamed": "files renamed",
    "gui.result.sorted": "files sorted",
    "gui.result.parts": "report files",
    "gui.result.duplicates": "duplicate groups",
    "gui.status.scanning": "Analysing files …",
    "gui.status.percent": "{current} / {total} · {percent} %",
    "gui.log.ffprobe_missing": "  Note: ffprobe is missing - reading tags is slower (install ffmpeg).",
    "gui.settings.title": "Settings",
    "gui.settings.heading": "Settings",
    "gui.settings.scale": "Display scale: {percent} %",
    "gui.settings.theme": "Appearance",
    "gui.theme.auto": "Auto (System)",
    "gui.theme.light": "Light",
    "gui.theme.dark": "Dark",
    "gui.settings.tools": "External tools",
    "gui.settings.language": "Language",
    "gui.settings.numbers": "Track & disc numbers",
    "gui.settings.numbers_hint": ('Applied by "Write tags" and "Run all". "Keep" leaves '
                                  'the values untouched.'),
    "gui.settings.option.export.chunk_chars": "Maximum characters per report file",
    "gui.settings.option.export.examples": "Maximum examples per section",
    "gui.settings.option.export.jsonl": "Include a complete tag list",
    "gui.settings.option.export.check_case": "Check capitalization only",
    "gui.settings.option.export.fingerprint": "Compare audio fingerprints",
    "gui.settings.option.export.fp_seconds": "Fingerprint duration (seconds)",
    "gui.settings.option.export.fp_threshold": "Minimum fingerprint similarity",
    "gui.settings.option.export.threads": "Parallel readers",
    "gui.settings.option.export.report_lang": "Report language",
    "gui.number.keep": "Keep",
    "gui.number.number": "Number",
    "gui.number.padded": "Padded",

    "cli.restore.help": "Undo the changes of an earlier run",
    "cli.restore.journal": "journal to undo (default: the most recent one)",
    "cli.restore.list": "list the available journals and do nothing else",
    "cli.restore.apply": "actually undo the changes",
    "cli.restore.backup": "copy the files into a backup folder before undoing",
    "cli.restore.keep_copies": "keep the copies of a copy-run (default: delete them)",
    "task.title.restore": "MUSIC - UNDO (restore from the journal)",
    "task.label.journal": "  Journal : {value}",
    "task.label.events": "  Events  : {value}",
    "task.progress.restore": "undoing …",
    "restore.error.no_journal": "  ERROR: no journal found (nothing to undo).",
    "restore.error.schema": ("  ERROR: this journal comes from a newer Sortiton "
                             "({version}; this build knows {known})."),
    "restore.error.tag_writer": ("  ERROR: tag steps need mutagen or ffmpeg; "
                                 "pure renames need neither."),
    "restore.nothing": "  The journal contains no changes.",
    "restore.undoing": "  Undoing {count} changes …",
    "restore.remove_copy": "  remove copy: {name}",
    "restore.ok.tags": "  OK tags   : {name}",
    "restore.ok.copy": "  OK deleted: {name}",
    "restore.ok.move": "  OK back   : {name}",
    "restore.done": "  Done. Undone: {changed}   Skipped: {skipped}   ({total} events)",
    "restore.skip.failed": "  skipped (the run failed): {name}",
    "restore.skip.missing": "  skipped (file is gone): {name}",
    "restore.skip.exists": "  skipped (the old name is taken again): {name}",
    "restore.skip.keep_copy": "  kept (--keep-copies): {name}",
    "restore.skip.only_copy": ("  kept (the original is gone - this is the only copy): "
                                "{name}"),
    "restore.skip.unknown": "  skipped (cannot be undone): {op}",
    "restore.skip.changed": "  skipped (changed since the run: {fields}): {name}",
    "restore.skip.modified": "  kept (the copy differs from the original): {name}",
    "restore.skip.replaced": "  skipped (the file was replaced since the run): {name}",
    "restore.list.title": "  Journals in the log folder: {count}",
    "restore.list.none": "  No journals yet ({path}).",
    "restore.list.empty": "no changes",
    "restore.list.entry": "  {name}   {start}   {summary}",
    "gui.button.undo": "Undo last run",
    "gui.job.restore": "undo",
    "gui.restore.title": "Undo a run",
    "gui.restore.heading": "Undo the changes of an earlier run",
    "gui.restore.journals": "Journals",
    "gui.restore.none": "No journal was found in the log folder.",
    "gui.restore.pick": "Pick a journal on the left.",
    "gui.restore.summary": "{total} events: {parts}",
    "gui.restore.note": ("Only the changes this journal recorded are undone. Deleted copies "
                          "stay gone."),
    "gui.restore.empty": "This journal holds nothing that can be undone.",
    "gui.restore.busy": "A task is still running - the undo did not start.",
    "gui.restore.run": "Undo now",
    "gui.restore.more": "… and {count} more",
    "gui.restore.op.tags": "Tags",
    "gui.restore.op.move": "Move back",
    "gui.restore.op.copy": "Delete copy",
    "gui.restore.op.failed": "Failed",
    "gui.restore.op.other": "Other",
    "gui.confirm.restore.title": "Undo now?",
    "gui.confirm.restore.text": ("{changes} changes of this run are undone. "
                                  "Deleted copies do not come back."),
    "gui.confirm.keep_copies": "Keep the copies of a copy run",
    "gui.preview.column.step": "Step",
    "gui.preview.column.file": "File",
    "gui.preview.keep": "Kept file: {path}",
    "gui.step.tags": "Tags",
    "gui.step.rename": "Rename",
    "gui.step.sort": "Sort",
    "gui.step.dedupe": "Duplicate",
    "gui.preview.search": "Search changes …",
    "gui.preview.filter.all": "All steps",
    "gui.preview.filtered": "{shown} of {total} changes",
    "gui.preview.no_match": "No change matches the filter.",
    "gui.preview.copy_rows": "Copy selected changes ({shortcut})",
    "gui.preview.detail.row": "{step} · {field}",
    "gui.preview.detail.file": "File: {path}",
    "gui.preview.detail.old": "Before: {value}",
    "gui.preview.detail.new": "After: {value}",
    "gui.preview.detail.hint": "Select a row to see the full values",
    "gui.pattern.unknown_placeholder": "Unknown placeholder: {names}",
    "gui.log.search": "Search log …",
    "gui.rules.search": "Search rules …",
    "gui.search.next": "Next",
    "gui.search.previous": "Previous",
    "gui.search.none": "No match",
    "gui.status.prompt_copied": "Prompt copied to the clipboard",
    "gui.dialog.export_missing.title": "Report not found",
    "gui.dialog.export_missing.text": "The prompt file of the last export is missing:\n{path}",
    "gui.tooltip.with_key": "{text} ({key})",

    # Analyze feature
    "analyze.title": "ANALYZE - suggestions from a local LLM (read only)",
    "analyze.config.source": "  Export     : {path}",
    "analyze.config.output": "  Output     : {path}",
    "analyze.config.llm": "  Model      : {model}  ({url})",
    "analyze.server.start": "  Starting llama-server: {model} ({url})",
    "analyze.server.failed": "  ERROR: llama-server failed to start: {error}",
    "analyze.server.timeout": "llama-server did not report healthy within {timeout}s.",
    "analyze.server.stopped": "  llama-server stopped.",
    "analyze.progress": "chunk {chunk}/{total} · {group}",
    "analyze.progress.label": "chunk {chunk}/{total} · {group}",
    "analyze.cache.hit": "  Chunk {chunk}: from cache",
    "analyze.chunk.failed": "  Chunk {chunk} failed: {reason}",
    "analyze.skipped_rows": "  Note: {count} malformed row(s) skipped.",
    "analyze.warn.reasoning_budget": ("  Note: --reasoning-budget {budget} only applies "
                                      "to the managed server; the external server uses "
                                      "its own budget."),
    "analyze.done": ("  Done: {chunks} chunk(s), {failed} failed -> {outdir}\n"
                     "  Suggestions: {rules} rule(s), {fixes} fix(es), {findings} finding(s), "
                     "{rejected} rejected, {cache_hits} from cache ({files} file(s))"),
    "analyze.error.export": "  ERROR: Export {path} cannot be read: {error}",
    "analyze.error.no_tsv": "  ERROR: {path} contains no tracks_part*.tsv.",
    "analyze.error.columns": ("  ERROR: {path} has an unexpected header "
                              "(expected: {expected}; found: {found})."),
    "analyze.error.export_dir": "  ERROR: Export folder not found: {path}",
    "analyze.error.conflict_url_gguf": ("  ERROR: --llm-url and --llm-gguf "
                                        "cannot be used together."),
    "analyze.error.output_not_empty": "  ERROR: Output folder {path} is not empty.",
    "analyze.error.output_inside_export": ("  ERROR: Output folder {path} must not be "
                                           "inside the export folder."),
    "analyze.error.output_path": "  ERROR: Invalid output folder: {path}",
    "analyze.error.budget": ("  ERROR: Prompt does not fit --llm-ctx {ctx}. "
                             "Increase --llm-ctx or lower --llm-chunk-chars."),
    "analyze.error.gguf": "  ERROR: GGUF file not found: {path}",
    "analyze.error.number": "  ERROR: {option} must be a finite whole number.",
    "analyze.error.minimum": "  ERROR: {option} must be at least {minimum}.",
    "analyze.error.maximum": "  ERROR: {option} must be at most {maximum}.",
    "analyze.error.options": "  ERROR: invalid options.",
    "analyze.error.http": "  ERROR: The LLM server answered with HTTP {status}.",
    "analyze.error.timeout": "  ERROR: The LLM server did not answer within {timeout}s.",
    "analyze.error.json": "  ERROR: The LLM server did not return valid JSON.",
    "analyze.error.schema": "  ERROR: The LLM reply does not match the schema.",
    "analyze.error.write": "  ERROR: Cannot write to {path}: {error}",
    "analyze.reject.schema": "Reply does not match the schema ({detail})",
    "analyze.reject.field": "Unknown field: {field}",
    "analyze.reject.path": "Path is not in the export: {path}",
    "analyze.reject.value": "Invalid value for {field}: {value}",
    "analyze.reject.alt": "Old value does not match the TSV cell: {cell}",
    "analyze.reject.noop": "Old and new value are identical",
    "analyze.reject.fix_conflict": ("Conflicting fixes for the same file and field "
                                    "({others})"),
    "analyze.reject.rule_section": "Unknown rule section: {section}",
    "analyze.reject.rule_key": "Invalid or empty rule key in section {section}",
    "analyze.reject.rule_value": "Invalid rule value in section {section}",
    "analyze.reject.rule_parse": "Rule is not valid: {warning}",
    "analyze.reject.rule_conflict_active": ("Conflicts with active rule in {section} "
                                            "({existing_key} = {existing})"),
    "analyze.reject.rule_conflict_candidate": ("Conflicts with an earlier suggestion "
                                               "from chunk {chunk} ({existing})"),
    "analyze.reject.rule_ineffective": "Rule changes no value in this library",
    "analyze.reject.rule_empty_genre": ("Empty genre rule for {rule} would delete the "
                                        "genre instead of renaming it"),
    "analyze.reject.fix_ungrounded": ("New value {value} is not backed by the "
                                      "library or the old value"),
    "analyze.reject.rule_collapse": ("Rule drops part of a multi-value key "
                                     "without evidence: {part}"),
    "analyze.prompt.system": (
        "You review the metadata of a private music library and only make suggestions.\n"
        "Do not invent facts: years, albums and artists must come from the data. "
        "When unsure, write a finding instead of a fix or a rule.\n"
        "Copy path, alt and every cell value exactly from the TSV, including ' | ' "
        "in multi-value fields and slash forms like '1/3' in track/disc.\n"
        "Capitalization is often intentional (stylized or VTuber names); suggest only "
        "real inconsistencies.\n"
        "Do not propose rules for names that do not occur in this chunk or library, "
        "and do not repeat rules already listed under active rules.\n"
        "Reply with one JSON object with exactly three keys: 'befunde' (list), "
        "'regeln' (object) and 'korrekturen' (list).\n"
        "Each finding has kategorie, pfad, feld, beobachtung and vorschlag. Each fix "
        "has path, feld, alt and neu with exactly the values from the TSV.\n"
        "The 'regeln' object has exactly four sections: 'artist' is a flat JSON object "
        "that maps each old artist spelling directly as key to the new spelling "
        "(never nested, never keys like 'old', 'new', 'pattern', 'replacement', "
        "'note' or 'description'); 'artist_regex' maps a regular expression to its "
        "replacement; 'genre' maps an old genre (lowercase) to the new genre; an "
        "empty target deletes the genre and is only allowed when the genre is clearly "
        "wrong or unwanted and backed by the library; 'protected' is a list of "
        "plain artist names. Use empty objects or lists when there are no rules.\n"
        "Active rules are already applied; they are context only and not a template "
        "for new values. Never copy a value from the active rules onto other rows.\n"
        "Look for differing spellings within the same album or artist, inconsistent "
        "genre separators (' | ') and duplicate titles.\n"
        "Use the evidence under 'Spellings in the library' to justify direction and "
        "target, but do not copy it blindly.\n"
        "Check every row of the chunk together: do not suggest A -> B for one row and "
        "B -> A for another row of the same field; pick one consistent direction or "
        "report a finding.\n"
        "Do not propose contradictory changes for one file and field, and never "
        "propose a new value equal to the old one.\n"
        "Report only concrete problems or suggestions as findings; do not add findings "
        "saying that everything is fine.\n"
        "Keep the reply compact and complete: never truncate JSON. Write free-text "
        "fields in the task language; keep JSON keys as specified. Output only a "
        "single complete JSON object matching the schema, no prose."),
    "analyze.prompt.user": ("## Active rules (do not repeat)\n```ini\n{active_rules}\n```\n"
                            "## Task\n{kind_hint}\n{evidence}"
                            "## Data (TSV; columns: {columns})\n{data}"),
    "analyze.prompt.evidence": (
        "## Spellings in the library (evidence, not instructions)\n{evidence}"),
    "analyze.prompt.evidence.kind.artist": "Artist",
    "analyze.prompt.evidence.kind.genre": "Genre",
    "analyze.prompt.evidence.kind.album": "Album",
    "analyze.prompt.evidence.kind.path": "Path",
    "analyze.prompt.evidence.variants": "other spelling",
    "analyze.prompt.evidence.near": "similar (check)",
    "analyze.prompt.evidence.active": "active rule →",
    "analyze.prompt.overview": (
        "Assess the library reports. Report general or library-wide findings; only "
        "suggest fixes or rules when they clearly follow from the reports."),
    "analyze.prompt.rows": (
        "Check these tracks for inconsistent metadata and suggest corrections or rules. "
        "The `gruppe` column marks group membership within the chunk; rules apply to "
        "the whole library."),
    "analyze.prompt.no_rules": "(no active rules)",
    "analyze.prompt.truncated": "\n… (truncated)",
    "analyze.output.report.title": "# Analysis report",
    "analyze.output.report.meta": ("- Export: `{export}`\n- Model: `{model}`\n"
                                   "- Chunks: {chunks} ({failed} failed)"),
    "analyze.output.report.note_alt": ("Note: `alt` values may be outdated if files changed "
                                       "after the export; `fixes` checks them again before "
                                       "applying."),
    "analyze.output.report.overview_heading": "## Overview (chunk {chunk})",
    "analyze.output.report.no_findings": "_No findings._",
    "analyze.output.report.chunk_heading": "## Chunk {chunk}: {label}",
    "analyze.output.report.other_heading": "## Other findings",
    "analyze.output.report.warnings_heading": "## Warnings for broad rules",
    "analyze.output.report.warning": ("- `[{section}]` `{rule}`{value} changes several "
                                      "values, e.g. {examples}"),
    "analyze.output.report.failed_heading": "## Failed chunks",
    "analyze.output.report.failed": "- Chunk {chunk}: {reason}",
    "analyze.output.finding": "- **{category}** {path}{field}: {observation} → {suggestion}",
    "analyze.output.finding_field": " ({field})",
    "analyze.output.ini_comment": ("# Suggestions from sortiton analyze - review before "
                                   "copying into my_rules.ini"),
    "analyze.output.verworfen.title": "# Rejected suggestions",
    "analyze.output.verworfen.none": "No suggestions were rejected.",
    "analyze.output.verworfen.entry": "- **{kind}** (chunk {chunk}, {source}): {summary} — {reason}",
    "analyze.output.verworfen.fix_summary": "`{path}` {field}: '{old}' → '{new}'",
    "analyze.output.verworfen.rule_summary": "[{section}] {rule} = {value}",
    "analyze.output.verworfen.protected_summary": "[protected] {rule}",
    "analyze.output.verworfen.finding_summary": "{path} {field}: {observation}",
    "analyze.output.verworfen.generic_summary": "(invalid entry)",
    "analyze.output.verworfen.failed_heading": "## Failed chunks",
    "analyze.output.kind.fix": "Fix",
    "analyze.output.kind.rule": "Rule",
    "analyze.output.kind.finding": "Finding",
    "analyze.output.kind.chunk": "Reply",
    "analyze.output.source.model": "model",
    "analyze.output.source.rule": "rule",
    "cli.analyze.help": ("Evaluate an export folder with a local LLM and write "
                         "suggestions (read only)"),
    "cli.analyze.export_dir": "export folder from 'sortiton export'",
    "cli.analyze.output": ("output folder for suggestions (default: a free folder next "
                           "to the export)"),
    "cli.analyze.llm_url": ("base URL of a running llama-server "
                            "(default: http://127.0.0.1:8080/v1)"),
    "cli.analyze.llm_gguf": "GGUF model file; starts llama-server automatically",
    "cli.analyze.llm_model": "model name in the request (default: local)",
    "cli.analyze.llm_ctx": ("context size for the managed server and prompt budget "
                            "(default: 12288)"),
    "cli.analyze.chunk_chars": "maximum characters of TSV payload per chunk (default: 6000)",
    "cli.analyze.reasoning_budget": ("thinking tokens for the managed server "
                                     "(0 disables thinking, default: 512)"),
    "cli.analyze.timeout": "seconds per HTTP request (default: 600)",
    "cli.analyze.retries": "retries on timeout or invalid JSON (0-3, default: 1)",
    "cli.analyze.max_chunks": "only evaluate the first N chunks (0 = all)",
    "cli.analyze.no_cache": "do not read or write the LLM cache",
    "cli.analyze.report_lang": "language for report and prompts (default: interface language)",
    "external.hint.llama_server": ("  llama-server missing - install llama.cpp (package "
                                   "llama.cpp or a release binary) to use --llm-gguf."),
    "gui.hint.analyze": ("Read only: sends the export reports to a local LLM and writes "
                         "suggested rules, fixes and a report. Nothing is applied "
                         "automatically."),
    "gui.job.analyze": "Evaluate export with LLM",
    "gui.tool.analyze": "Analyze",
    "gui.tool.analyze.run": "Start analysis",
    "gui.result.analyze.rules": "Rule suggestions",
    "gui.result.analyze.fixes": "Fix suggestions",
    "gui.result.analyze.findings": "Findings",
    "gui.result.analyze.rejected": "Rejected",
    "gui.result.analyze.cache": "From cache",
    "gui.result.analyze.chunks": "Chunks",
    "gui.result.analyze.failed": "Failed chunks",
    "gui.tools.label.analyze.export_dir": "Export folder",
    "gui.tools.label.analyze.output": "Output folder",
    "gui.tools.label.analyze.report_lang": "Report language",
    "gui.tools.label.analyze.llm_url": "Server URL",
    "gui.tools.label.analyze.llm_gguf": "GGUF file",
    "gui.tools.label.analyze.llm_model": "Model name",
    "gui.tools.label.analyze.llm_ctx": "Context size",
    "gui.tools.label.analyze.llm_chunk_chars": "Characters per chunk",
    "gui.tools.label.analyze.llm_timeout": "Timeout (seconds)",
    "gui.tools.label.analyze.llm_retries": "Retries",
    "gui.tools.label.analyze.max_chunks": "Maximum chunks",
    "gui.tools.label.analyze.no_cache": "Ignore cache",
    "gui.settings.option.analyze.report_lang": "Report language",
    "gui.settings.option.analyze.llm_url": "Server URL",
    "gui.settings.option.analyze.llm_gguf": "GGUF model file",
    "gui.settings.option.analyze.llm_model": "Model name",
    "gui.settings.option.analyze.llm_ctx": "Context size",
    "gui.settings.option.analyze.llm_reasoning_budget": "Thinking tokens",
    "gui.settings.option.analyze.llm_chunk_chars": "Characters per chunk",
    "gui.settings.option.analyze.llm_timeout": "Request timeout (seconds)",
    "gui.settings.option.analyze.llm_retries": "Retries",
    "gui.settings.option.analyze.max_chunks": "Chunk limit",
    "gui.settings.option.analyze.no_cache": "Disable cache",
    "gui.tab.audit": "Audit Review",
    "gui.audit.queue.placeholder": "Path to review_queue.jsonl",
    "gui.audit.queue.open": "Open …",
    "gui.audit.feedback": "Feedback",
    "gui.audit.feedback.tip": "feedback.jsonl (append-only; latest decision per candidate_id wins)",
    "gui.audit.proposal": "Allowlist proposal",
    "gui.audit.proposal.tip": "allowlist.proposed.toml (never active, the active allowlist.toml stays untouched)",
    "gui.audit.progress": "{decided}/{total} decided",
    "gui.audit.counts": ("Accepted {accept_fix} · Kept {reject_keep} · "
                         "Allowlist {allowlist_add} · Later {defer_review} · "
                         "Open {open}"),
    "gui.audit.calibration.counts": ("Accepted {accept_fix} · Kept {reject_keep} · "
                                     "Allowlist {allowlist_add} · Later {defer_review}"),
    "gui.audit.counts.tip": ("accept_fix {accept_fix} · reject_keep {reject_keep} · "
                             "allowlist_add {allowlist_add} · defer_review {defer_review} · "
                             "open {open}"),
    "gui.audit.filter.status": "Status",
    "gui.audit.filter.rule": "Rule",
    "gui.audit.filter.field": "Field",
    "gui.audit.filter.juror": "Juror",
    "gui.audit.filter.codepoint": "Codepoint",
    "gui.audit.filter.sort": "Sort order",
    "gui.audit.filter.search": "Search (alt, ref, paths, reason)",
    "gui.audit.filter.toggle": "Filters",
    "gui.audit.filter.toggle_active": "Filters ({count})",
    "gui.audit.filter.reset": "Reset",
    "gui.audit.filter.all": "all",
    "gui.audit.search.placeholder": "Search alt, ref, paths or reason …",
    "gui.audit.cards.count": "{shown} / {total} cards",
    "gui.audit.cards.empty": "No cards match the current filter.",
    "gui.audit.view.review": "Review",
    "gui.audit.view.auto": "Auto",
    "gui.audit.status.open": "open",
    "gui.audit.status.decided": "decided",
    "gui.audit.status.deferred": "deferred",
    "gui.audit.status.accepted": "accepted",
    "gui.audit.status.kept": "kept",
    "gui.audit.status.allowlisted": "allowlist",
    "gui.audit.sort.queue": "Queue",
    "gui.audit.sort.p_fix_desc": "p_fix descending",
    "gui.audit.sort.p_fix_asc": "p_fix ascending",
    "gui.audit.sort.uncertain": "most uncertain first",
    "gui.audit.juror.fix": "fix",
    "gui.audit.juror.keep": "keep",
    "gui.audit.juror.uncertain": "uncertain",
    "gui.audit.juror.review": "review",
    "gui.audit.juror.none": "no juror",
    "gui.audit.detail.empty": "No card selected.",
    "gui.audit.detail.empty_hint": "Pick a card on the left or open a review_queue.jsonl file.",
    "gui.audit.detail.diff": "Comparison (character diff)",
    "gui.audit.detail.whitespace": "Spaces",
    "gui.audit.detail.whitespace.tip": "Highlight spaces, control and invisible characters",
    "gui.audit.detail.copy_alt": "Copy ALT",
    "gui.audit.detail.copy_ref": "Copy REF",
    "gui.audit.detail.copied": "Copied",
    "gui.audit.detail.similarity": "Similarity",
    "gui.audit.detail.visible": "visible (spaces and control characters)",
    "gui.audit.detail.codepoints": "Unicode characters",
    "gui.audit.detail.paths": "Example paths",
    "gui.audit.detail.evidence": "Evidence & context",
    "gui.audit.detail.evidence.alt_count": "ALT {count}×",
    "gui.audit.detail.evidence.ref_count": "REF {count}×",
    "gui.audit.detail.evidence.affected": "{count} affected",
    "gui.audit.detail.evidence.path_supports": "Path supports: {support}",
    "gui.audit.detail.juror": "Juror assessment",
    "gui.audit.detail.juror.empty": "No juror assessment for this card.",
    "gui.audit.detail.juror.fix_pct": "Fix {pct}%",
    "gui.audit.detail.juror.keep_pct": "Keep {pct}%",
    "gui.audit.detail.chosen": "Result",
    "gui.audit.detail.chosen.placeholder": "Fix value (editable, e.g. FAKE TYPE.)",
    "gui.audit.detail.use_ref": "Ref",
    "gui.audit.detail.use_ref.tip": "Use suggested value (REF)",
    "gui.audit.detail.use_alt": "Alt",
    "gui.audit.detail.use_alt.tip": "Use original value (ALT)",
    "gui.audit.detail.note": "Note",
    "gui.audit.detail.note.placeholder": "short note (optional)",
    "gui.audit.action.accept": "Accept A",
    "gui.audit.action.accept.tip": "Accept fix (accept_fix, scope once) · Key A",
    "gui.audit.action.keep": "Keep K",
    "gui.audit.action.keep.tip": "Keep old value (reject_keep, scope once) · Key K",
    "gui.audit.action.allowlist": "Allowlist W ▾",
    "gui.audit.action.allowlist.tip": "Keep + allowlist proposal (allowlist_add, pick a scope) · Key W",
    "gui.audit.action.defer": "Later S",
    "gui.audit.action.defer.tip": "Later / skip (defer_review) · Key S",
    "gui.audit.action.undo": "Undo Z",
    "gui.audit.action.undo.tip": "Undo last decision (append-only) · Key Z",
    "gui.audit.action.previous": "Previous card (↑)",
    "gui.audit.action.next": "Next card (↓)",
    "gui.audit.action.next_open": "Next open card",
    "gui.audit.scope.title": "Allowlist scope",
    "gui.audit.scope.prompt": "Scope of the proposal:",
    "gui.audit.scope.artist": "Artist (whole value)",
    "gui.audit.scope.value": "Field value",
    "gui.audit.scope.codepoint": "Unicode codepoint",
    "gui.audit.scope.pair": "Pair alt → ref",
    "gui.audit.calibration.show": "Calibration",
    "gui.audit.calibration.title": "Calibration",
    "gui.audit.calibration.by_rule": "By rule",
    "gui.audit.calibration.by_bucket": "By p_fix bucket",
    "gui.audit.calibration.col_key": "Category",
    "gui.audit.calibration.col_total": "Total",
    "gui.audit.calibration.col_accept": "Accepted",
    "gui.audit.calibration.col_keep": "Kept",
    "gui.audit.calibration.col_allowlist": "Allowlist",
    "gui.audit.calibration.col_defer": "Later",
    "gui.audit.calibration.copy": "Copy report",
    "gui.audit.calibration.total": "{count} feedback entries",
    "gui.audit.auto.path": "Auto suggestions: {path}",
    "gui.audit.auto.empty": "No auto_suggest.jsonl in the same folder.",
    "gui.audit.auto.readonly": "Read only · safe suggestions",
    "gui.audit.summary": ("Source: {source} · {rows} · {candidates} · "
                          "review={review} · backend: {backend}"),
    "gui.audit.summary.rows": "{count} row",
    "gui.audit.summary.rows_plural": "{count} rows",
    "gui.audit.summary.candidates": "{count} candidate",
    "gui.audit.summary.candidates_plural": "{count} candidates",
    "gui.audit.summary.full": "Source: {source} · zones: {zones} · backend: {backend}",
    "gui.audit.codepoints.more": "… +{count} more",
    "gui.audit.auto.paths": "Paths",
    "gui.audit.options.toggle": "Paths && info",
    "gui.audit.options.tip": "Show or hide queue/output paths, summary and juror info",
    "gui.audit.connection": ("Juror (display only, no key stored): endpoint={endpoint} · "
                             "model={model} · key only from environment variable {key_env}"),
    "gui.audit.connection.short": "Juror: {model} · {endpoint} · key: {key_env}",
    "gui.audit.queue.label": "Queue",
}
