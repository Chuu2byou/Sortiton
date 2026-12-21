"""The export report: goldens, fingerprints, output files and errors."""

from __future__ import annotations

import json
import re

import pytest

from _support import (
    BASE,
    Path,
    SimpleNamespace,
    _export_args,
    _export_columns,
    _export_texts,
    _first_difference,
    _genre_values,
    _load_export_helper,
    _tree_digest,
    check,
    importlib,
    ms,
    os,
    output,
    shutil,
    subprocess,
    sys,
    tempfile,
)

MANIFEST = ".sortiton-export.json"


def _reader_available() -> bool:
    """Whether export can run at all (mutagen or ffprobe)."""
    from sortiton import external

    return any(external.available(tool) for tool in (external.MUTAGEN, external.FFPROBE))


def _library() -> Path:
    """Return the fixture library or skip if it is missing."""
    fixture = _load_export_helper().FIXTURE_DIR
    if not fixture.is_dir():
        pytest.skip("export fixture missing")
    return fixture


def _foreign_report_files(directory: Path) -> dict[str, bytes]:
    """Files that look like reports but belong to the user.

    Exclude names written by a normal run (``01_*``/``02_*``/
    ``tracks_partNN.tsv``/``00_prompt.md``), where overwriting is unavoidable
    and not an ownership error.
    """
    personal = {
        "tracks_part_privat.tsv": b"meine\tnotizen\n",
        "03_duplikate.md": b"# meine eigene Notiz\n",
        "tracks_part_2024.tsv": b"archiv\n",
    }
    for name, content in personal.items():
        (directory / name).write_bytes(content)
    return personal


def _unchanged(directory: Path, personal: dict[str, bytes]) -> bool:
    return all((directory / name).read_bytes() == content
               for name, content in personal.items())


def test_export_public_api() -> None:
    """The export entry point and progress reporting are part of the public API."""
    check("ms.cmd_export is public", hasattr(ms, "cmd_export") and "cmd_export" in ms.__all__)
    check("ms.progress is public", hasattr(ms, "progress") and "progress" in ms.__all__)


def test_export_prompt_contract() -> None:
    """The prompt teaches a format that Sortiton can read back.

    The example block must be a real INI block (a bare fence is accepted too),
    it must contain at least one rule per section, and the active rules must be
    embedded so the LLM does not repeat them.
    """
    from sortiton import rules
    from sortiton.features.export import report

    for lang in ("en", "de"):
        text = report.prompt_text(lang, 41, 3, "[Artist]\nWrong = Right")
        check(f"prompt {lang} embeds the active rules",
              "[Artist]\nWrong = Right" in text, text[:200])
        check(f"prompt {lang} names the jsonl file", "alle_tags.jsonl" in text)
        check(f"prompt {lang} explains the truncation", "more" in text or "weitere" in text)
        check(f"prompt {lang} explains the exact CSV match",
              "exactly" in text or "exakt" in text)
        check(f"prompt {lang} explains the substring trap",
              "anywhere" in text or "überall" in text)
        check(f"prompt {lang} names the fixes command", "sortiton fixes" in text)

        # The example block itself must parse into real rules. The prompt has
        # two ini blocks (active rules first, then the format example).
        blocks = re.findall(r"```ini\r?\n(.*?)(?:```|\Z)", text, re.DOTALL)
        example = next((b for b in blocks if "[Artist Regex]" in b), "")
        check(f"prompt {lang} has a format example", bool(example), str(blocks))
        parsed, warnings = rules.parse_custom_rules(example, "my_rules.ini")
        check(f"prompt {lang} example parses without warnings", not warnings, str(warnings))
        check(f"prompt {lang} example has an artist rule", bool(parsed.artists))
        check(f"prompt {lang} example has a regex rule", bool(parsed.regex))
        check(f"prompt {lang} example has a genre rule", bool(parsed.genres))
        check(f"prompt {lang} example has a protected name", bool(parsed.protected))

    empty = report.prompt_text("en", 1, 1, "")
    check("prompt without rules says so", "no custom rules" in empty, empty[:200])


def test_export_fixture() -> None:
    fixture = BASE / "tests" / "fixtures" / "export_library"
    script = BASE / "tools" / "make_export_fixture.py"
    if not fixture.is_dir():
        pytest.skip("export fixture present", "missing - run tools/make_export_fixture.py")
        return
    total = sum(item.stat().st_size for item in fixture.rglob("*") if item.is_file())
    check("export fixture is under 300 kB", total < 300_000, f"{total} bytes")
    if importlib.util.find_spec("mutagen") is None:
        pytest.skip("export fixture matches the script", "mutagen is missing")
        return
    result = subprocess.run([sys.executable, str(script), "--check"],
                            capture_output=True, text=True, check=False)
    check("export fixture matches the script", result.returncode == 0,
          (result.stdout or result.stderr).strip().splitlines()[-1][:120])


def test_cover_report_sections() -> None:
    """Cover files are reported, never embedded; missing covers are grouped."""
    from sortiton.features.export.report import ReportOptions, _cover_lines

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with_cover = root / "Artist" / "Album"
        with_cover.mkdir(parents=True)
        (with_cover / "FRONT.PNG").write_bytes(b"image")
        without = root / "Other"
        without.mkdir()
        ok = [
            {"path": "Artist/Album/one.mp3", "cover": False},
            {"path": "Artist/Album/two.mp3", "cover": False},
            {"path": "Other/one.mp3", "cover": False},
            {"path": "Other/two.mp3", "cover": True},
        ]
        text = "\n".join(_cover_lines(ok, root, ReportOptions(max_examples=10), "en"))

    check("the section counts files without a cover",
          "Covers (3 files without an embedded cover)" in text, text)
    check("the folder image is found case-insensitively",
          "`Artist/Album` - FRONT.PNG (2 file(s))" in text, text)
    check("the unembedded heading counts files",
          "Cover file present, not embedded (1 folder(s), 2 file(s))" in text, text)
    check("the missing heading counts files",
          "Neither embedded nor a cover file (1 folder(s), 1 file(s))" in text, text)
    check("a folder with a partly embedded cover still lists the missing file",
          "`Other` (1 file(s))" in text, text)
    check("the note says nothing is embedded automatically",
          "nothing is embedded automatically" in text, text)


@pytest.mark.slow
def test_export_golden() -> None:
    """The German report matches the Phase 1 golden (``base``).

    Variant A is the basic run, with all output under
    ``tests/golden/export/base``. Variant B also enables ``check_case`` and
    stores only ``01_*``/``02_*``. Both use ``report_lang="de"`` to keep the
    unchanged German golden valid; the English counterpart is
    ``test_export_golden_en``. Comparison uses ``normalize_export_text`` to
    normalize folder paths and timestamps.
    """
    import unittest.mock as mock

    from sortiton import config as cfg, rules
    from sortiton.features.export import cmd_export

    helper = _load_export_helper()
    fixture = helper.FIXTURE_DIR
    if not fixture.is_dir():
        pytest.skip("export golden", "fixture missing")
        return
    if importlib.util.find_spec("mutagen") is None:
        pytest.skip("export golden", "mutagen not installed")
        return

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        # Keep the active-rules block independent of tests that ran before.
        cfg.current_paths().rules_file.write_text(rules.default_rules_text("de"),
                                                  encoding="utf-8")

        out = work / "base"
        with mock.patch.object(output, "message"):
            rc = cmd_export(_export_args(fixture, out, chunk_chars=1500,
                                         examples=5, jsonl=True, report_lang="de"))
        check("golden base run works", rc == 0, "" if rc == 0 else str(rc))
        produced = _export_texts(out, helper)
        golden = _export_texts(helper.GOLDEN_DIR / "base", helper)
        same_names = sorted(produced) == sorted(golden)
        check("golden base file list matches", same_names,
              "" if same_names else f"{sorted(produced)} != {sorted(golden)}")
        check("golden base output matches", produced == golden,
              _first_difference(produced, golden))
        for name in sorted(golden):
            check(f"golden base/{name}", produced.get(name) == golden.get(name))

        # Variant B: only the 01_* and 02_* files were stored.
        case_out = work / "case"
        with mock.patch.object(output, "message"):
            rc_case = cmd_export(_export_args(fixture, case_out, chunk_chars=1500,
                                              examples=5, jsonl=True, check_case=True,
                                              report_lang="de"))
        check("golden case run works", rc_case == 0, "" if rc_case == 0 else str(rc_case))
        case_produced = _export_texts(case_out, helper, ("01_", "02_"))
        case_golden = _export_texts(helper.GOLDEN_DIR / "case", helper)
        for name in sorted(case_golden):
            check(f"golden case/{name}", case_produced.get(name) == case_golden.get(name))


@pytest.mark.slow
def test_export_golden_en() -> None:
    """The English report is pinned to ``tests/golden/export/base_en``.

    Same run as the German base golden, only with ``report_lang="en"``.  A
    missing translation key would show up as the raw key name, so the golden
    also proves that the English catalog is complete.
    """
    import unittest.mock as mock

    from sortiton import config as cfg, rules
    from sortiton.features.export import cmd_export

    helper = _load_export_helper()
    fixture = helper.FIXTURE_DIR
    golden_dir = helper.EN_GOLDEN_DIR
    if not fixture.is_dir():
        pytest.skip("export golden english", "fixture missing")
        return
    if not golden_dir.is_dir():
        pytest.skip("export golden english", "tests/golden/export/base_en is missing")
        return
    if importlib.util.find_spec("mutagen") is None:
        pytest.skip("export golden english", "mutagen not installed")
        return

    with tempfile.TemporaryDirectory() as tmp:
        cfg.current_paths().rules_file.write_text(rules.default_rules_text("en"),
                                                  encoding="utf-8")
        out = Path(tmp) / "en"
        with mock.patch.object(output, "message"):
            rc = cmd_export(_export_args(fixture, out, chunk_chars=1500, examples=5,
                                         jsonl=True, report_lang="en"))
        check("golden english run works", rc == 0, "" if rc == 0 else str(rc))
        produced = _export_texts(out, helper)
        golden = _export_texts(golden_dir, helper)
        same_names = sorted(produced) == sorted(golden)
        check("golden english file list matches", same_names,
              "" if same_names else f"{sorted(produced)} != {sorted(golden)}")
        check("golden english output matches", produced == golden,
              _first_difference(produced, golden))
        for name in sorted(golden):
            check(f"golden english/{name}", produced.get(name) == golden.get(name))


@pytest.mark.external
@pytest.mark.slow
@pytest.mark.skipif(shutil.which("ffprobe") is None, reason="ffprobe not installed")
def test_export_ffprobe_loose() -> None:
    """The ffprobe reader returns the same tag columns without mutagen.

    Only the columns both readers fill from tags are compared; ``sek``,
    ``kbps``, ``codec`` and ``cover`` come from different tools and may differ.
    ``genre`` is compared as a set of values, because the two readers join
    several genres differently.
    """
    import unittest.mock as mock

    from sortiton import config as cfg
    from sortiton.features.export import cmd_export

    helper = _load_export_helper()
    fixture = helper.FIXTURE_DIR
    if not fixture.is_dir():
        pytest.skip("export ffprobe reader", "fixture missing")
        return
    if shutil.which("ffprobe") is None:
        pytest.skip("export ffprobe reader", "ffprobe not installed")
        return

    columns = ("path", "artist", "albumartist", "album", "title", "track",
               "disc", "year", "genre")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        with mock.patch.object(cfg, "MUTAGEN_AVAILABLE", False), \
                mock.patch.object(output, "message"):
            rc = cmd_export(_export_args(fixture, out, chunk_chars=1500, examples=5))
        check("ffprobe run works", rc == 0, "" if rc == 0 else str(rc))
        produced = _export_columns(out, columns)
        golden = _export_columns(helper.GOLDEN_DIR / "base", columns)

    check("ffprobe reads every file", sorted(produced) == sorted(golden),
          ", ".join(sorted(set(produced) ^ set(golden))[:3]))
    mismatched = []
    for key in sorted(set(produced) & set(golden)):
        for position, column in enumerate(columns):
            left, right = produced[key][position], golden[key][position]
            same = (_genre_values(left) == _genre_values(right) if column == "genre"
                    else left == right)
            if not same:
                mismatched.append(f"{key}: {column} {left!r} != {right!r}")
    check("ffprobe tag columns match the golden", not mismatched,
          "; ".join(mismatched[:3]))


@pytest.mark.external
@pytest.mark.skipif(shutil.which("fpcalc") is None, reason="fpcalc not installed")
def test_export_fingerprint() -> None:
    """A fingerprint run groups the identical pair, not the other file.

    No byte comparison (fpcalc versions produce different fingerprints), only
    the grouping in ``03_duplikate.md``.  The default ``fp_seconds`` is used:
    the fixture chirp is 5.5 s and a shorter window would leave too few
    sub-fingerprints for the comparison.
    """
    import unittest.mock as mock

    from sortiton.features.export import cmd_export

    helper = _load_export_helper()
    fixture = helper.FIXTURE_DIR
    if not fixture.is_dir():
        pytest.skip("export fingerprint", "fixture missing")
        return
    if shutil.which("fpcalc") is None:
        pytest.skip("export fingerprint", "fpcalc not installed")
        return

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        with mock.patch.object(output, "message"):
            rc = cmd_export(_export_args(fixture, out, fingerprint=True))
        check("fingerprint run works", rc == 0, "" if rc == 0 else str(rc))
        report = out / "03_duplikate.md"
        check("03_duplikate.md exists", report.is_file())
        text = report.read_text(encoding="utf-8") if report.is_file() else ""
        paired = any("same_a.opus" in line and "same_b.mp3" in line
                     for line in text.splitlines())
        check("the identical pair shares one group", paired)
        check("the different file stays out of the groups", "other.opus" not in text)


@pytest.mark.slow
def test_export_source_untouched() -> None:
    """Export is read-only; the source tree remains untouched."""
    import unittest.mock as mock

    from sortiton.features.export import cmd_export

    helper = _load_export_helper()
    fixture = helper.FIXTURE_DIR
    if not fixture.is_dir():
        pytest.skip("export source untouched", "fixture missing")
        return
    if importlib.util.find_spec("mutagen") is None:
        pytest.skip("export source untouched", "mutagen not installed")
        return

    before = _tree_digest(fixture)
    with tempfile.TemporaryDirectory() as tmp:
        with mock.patch.object(output, "message"):
            rc = cmd_export(_export_args(fixture, Path(tmp) / "out", chunk_chars=1500,
                                         examples=5, jsonl=True))
    after = _tree_digest(fixture)
    check("export run over the fixture works", rc == 0, "" if rc == 0 else str(rc))
    check("the source tree is byte-identical afterwards", before == after,
          f"{len(before)} file(s) checked")


def test_export_errors() -> None:
    """Documented return codes from ``cmd_export``."""
    import unittest.mock as mock

    from sortiton import config as cfg, external
    from sortiton.features.export import cmd_export

    helper = _load_export_helper()
    fixture = helper.FIXTURE_DIR

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        out = work / "out"
        messages: list[str] = []

        with mock.patch.object(output, "message", side_effect=messages.append):
            rc = cmd_export(_export_args(fixture, out, fp_threshold=1.5))
        check("a threshold outside 0..1 is an input error", rc == 2, str(rc))

        with mock.patch.object(output, "message", side_effect=messages.append):
            rc = cmd_export(_export_args(work / "missing", out))
        check("a missing folder is an input error", rc == 2, str(rc))

        empty = work / "empty"
        empty.mkdir()
        with mock.patch.object(output, "message", side_effect=messages.append):
            rc = cmd_export(_export_args(empty, out))
        check("an empty folder reports no files", rc == 1, str(rc))
        check("the output folder created by this run is gone again", not out.exists())

        messages.clear()
        with mock.patch.object(cfg, "MUTAGEN_AVAILABLE", False), \
                mock.patch.object(external.shutil, "which", return_value=None), \
                mock.patch.object(output, "message", side_effect=messages.append):
            rc = cmd_export(_export_args(fixture, out))
        check("without mutagen and ffprobe it is an input error", rc == 2, str(rc))
        check("the missing-tool hint is printed",
              any("mutagen" in text for text in messages), str(messages[:1]))


def test_export_cli() -> None:
    """The ``export`` subcommand and localized option aliases."""
    script = BASE / "sortiton.py"
    fixture = _load_export_helper().FIXTURE_DIR
    command = [sys.executable, str(script), "export"]

    help_en = subprocess.run(command + ["--help"], capture_output=True, text=True,
                             check=False)
    check("export --help lists --fp-threshold", "--fp-threshold" in help_en.stdout)

    help_de = subprocess.run(command + ["--help"], capture_output=True, text=True,
                             env={**os.environ, "SORTITON_LANG": "de"}, check=False)
    check("export --help is German with SORTITON_LANG=de",
          "Ähnlichkeitsschwelle" in help_de.stdout)

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        run = subprocess.run(
            command + [str(fixture), "--ausgabe", str(out), "--quiet"],
            capture_output=True, text=True, check=False,
            env={**os.environ, "SORTITON_LOG_DIR": str(Path(tmp) / "logs")})
        check("export --ausgabe (alias) runs", run.returncode == 0,
              "" if run.returncode == 0 else (run.stderr or run.stdout)[-120:])
        check("export wrote its reports", (out / "01_zusammenfassung.md").is_file())


def test_export_cache_migration() -> None:
    """Migrate the old fingerprint cache file, but never trust its entries.

    The legacy cache lives in ``$XDG_CACHE_HOME/musik_export``, the new one in
    ``SORTITON_CACHE_DIR/fingerprints``. The file is copied over, yet its
    entries carry a second-based timestamp and no version key: they are
    recomputed instead of being served as if they were current.
    """
    import hashlib
    import json
    import unittest.mock as mock
    from dataclasses import replace

    from sortiton import config as cfg
    from sortiton.features.export import fingerprint

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        root = work / "music"
        root.mkdir()
        recs = []
        entries = {}
        for name in ("a.flac", "b.flac"):
            file = root / name
            file.write_bytes(b"\x00" * 128)
            stat = file.stat()
            recs.append({"path": name})
            entries[name] = {"meta": [stat.st_size, int(stat.st_mtime)],
                             "k": "len3", "fp": [1, 2, 3]}

        # The old script kept its cache under $XDG_CACHE_HOME/musik_export.
        fake_xdg = work / "xdg-cache"
        legacy_dir = fake_xdg / "musik_export"
        legacy_dir.mkdir(parents=True)
        key = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]
        legacy = legacy_dir / f"fp_{key}.json"
        legacy.write_text(json.dumps(entries), encoding="utf-8")

        new_dir = work / "cache"
        calls: list[str] = []

        def fake_fpcalc(path, secs, cancel=None):
            calls.append(str(path))
            return [9, 9, 9], ""

        paths = replace(cfg.current_paths(), cache_dir=new_dir,
                        legacy_cache_dir=fake_xdg / "musik_export")
        with cfg.use_paths(paths), \
                mock.patch.object(fingerprint, "run_fpcalc", fake_fpcalc):
            fps = fingerprint.compute_fingerprints(recs, root, 3, 1, work)

        migrated = new_dir / "fingerprints" / f"fp_{key}.json"
        check("migration copies the legacy cache into the new place",
              migrated.is_file(), str(migrated))
        check("the legacy cache is kept (copy, not move)", legacy.is_file())
        check("legacy entries are not trusted", sorted(calls) == sorted(
            str(root / name) for name in ("a.flac", "b.flac")), str(calls))
        check("every file gets a fresh fingerprint", len(fps) == len(recs), str(fps))
        check("the recomputed fingerprints are used",
              all(fps.get(i) == [9, 9, 9] for i in range(len(recs))), str(fps))
        rewritten = json.loads(migrated.read_text(encoding="utf-8"))
        check("the migrated file is rewritten in the current format",
              all(entry["k"].startswith("v") for entry in rewritten.values()),
              str(rewritten))


def test_cancel() -> None:
    """A cancelled run stops ``cmd_export`` with code 130.

    The reader is patched to cancel the token after three files. ``scan`` has to
    notice it, drop the remaining reads and let ``cmd_export`` return 130
    without hanging; the half-finished output folder must stay on disk.
    """
    import unittest.mock as mock

    from sortiton import external
    from sortiton.cancel import Cancelled, CancelToken, NO_CANCEL
    from sortiton.features.export import cmd_export, reader

    check("NO_CANCEL is never set", not NO_CANCEL.is_set())

    token = CancelToken()
    raised = False
    try:
        token.check()
    except Cancelled:
        raised = True
    check("check() stays quiet before cancel()", not raised)

    token.cancel()
    raised = False
    try:
        token.check()
    except Cancelled:
        raised = True
    check("check() raises after cancel()", raised and token.is_set())

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        music = work / "music"
        music.mkdir()
        for index in range(10):
            (music / f"{index:02d}.mp3").write_bytes(b"\x00" * 64)

        token = CancelToken()
        calls = {"n": 0}

        def fake_read_file(root, path):
            calls["n"] += 1
            if calls["n"] >= 3:
                token.cancel()
            return {"path": path.relative_to(root).as_posix(), "error": ""}

        outdir = work / "out"
        messages: list[str] = []
        # No reader tool is needed: the reader itself is replaced below.
        with mock.patch.object(external, "missing", return_value=[]), \
                mock.patch.object(reader, "read_file", fake_read_file), \
                mock.patch.object(output, "message", side_effect=messages.append):
            rc = cmd_export(SimpleNamespace(folder=str(music), output=str(outdir),
                                            threads=1, cancel=token))

        check("a cancelled export returns 130", rc == 130, str(rc))
        check("the cancellation is reported",
              any("Cancell" in text or "Abgebroch" in text for text in messages),
              str(messages[:3]))
        check("the partial output is named in the message",
              any(str(outdir.resolve()) in text for text in messages), str(messages[:3]))
        check("the partial output folder is kept", outdir.is_dir())


@pytest.mark.slow
def test_export_write_error_is_a_clean_failure() -> None:
    """A write error reports a message and returns code 2, not a traceback."""
    import unittest.mock as mock

    from sortiton.features.export import cmd_export, report

    if not _reader_available():
        pytest.skip("no tag reader available")
    fixture = _library()

    def boom(_sections, _write):
        raise PermissionError(13, "Permission denied")

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        out.mkdir()
        with mock.patch.object(report, "write_report", boom), \
                mock.patch("sortiton.output.message") as say:
            rc = cmd_export(_export_args(fixture, out, chunk_chars=60000, examples=5))

        check("a write failure returns 2", rc == 2, str(rc))
        printed = " ".join(str(call.args[0]) for call in say.call_args_list)
        check("the failure is reported", "ERROR" in printed.upper() or "FEHLER" in printed,
              printed)
        check("no half-written report claims a name",
              not (out / "01_zusammenfassung.md").exists())


@pytest.mark.slow
def test_export_never_overwrites_a_foreign_report() -> None:
    """Preserve a user-owned ``01_zusammenfassung.md`` in the target folder.

    Previously, ``write_report`` used fixed names and replaced the file
    without asking, even though the sorting path's ``free_target`` promises
    not to overwrite anything.
    """
    import unittest.mock as mock

    from sortiton.features.export import cmd_export

    if not _reader_available():
        pytest.skip("no tag reader available")
    fixture = _library()

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        out.mkdir()
        mine = out / "01_zusammenfassung.md"
        mine.write_text("meine Notizen\n", encoding="utf-8")

        with mock.patch("sortiton.output.message"):
            rc = cmd_export(_export_args(fixture, out, chunk_chars=60000, examples=5))

        check("the export works", rc == 0, str(rc))
        check("the foreign report survives untouched",
              mine.read_text(encoding="utf-8") == "meine Notizen\n",
              mine.read_text(encoding="utf-8"))
        check("our report uses a free name",
              (out / "01_zusammenfassung (2).md").is_file(),
              str(sorted(p.name for p in out.iterdir())))


@pytest.mark.slow
def test_export_keeps_foreign_files_when_source_is_output() -> None:
    """Reject source = output without changing foreign files."""
    import unittest.mock as mock

    from sortiton.features.export import cmd_export

    fixture = _library()
    if not _reader_available():
        pytest.skip("no tag reader available")

    with tempfile.TemporaryDirectory() as tmp:
        music = Path(tmp) / "music"
        shutil.copytree(fixture, music)
        personal = _foreign_report_files(music)

        with mock.patch("sortiton.output.message"):
            rc = cmd_export(SimpleNamespace(folder=str(music), output=str(music),
                                            chunk_chars=1500, examples=5))
        check("export with source == output is refused", rc == 2, str(rc))
        check("foreign files survive the rejected export", _unchanged(music, personal))
        check("no provenance manifest is created", not (music / MANIFEST).exists())


@pytest.mark.slow
def test_export_replaces_only_manifest_files() -> None:
    """Replace files from an earlier run while preserving foreign files.

    The old manifest lists an extra TSV part and ``03_duplikate.md``; both
    were created by Sortiton and must be removed. The foreign file with a
    report-like name is not in any manifest and must remain.
    """
    import unittest.mock as mock

    from sortiton.features.export import cmd_export

    fixture = _library()
    if not _reader_available():
        pytest.skip("no tag reader available")

    with tempfile.TemporaryDirectory() as tmp:
        music = Path(tmp) / "music"
        shutil.copytree(fixture, music)
        out = Path(tmp) / "out"
        out.mkdir()
        personal = _foreign_report_files(out)

        stale = {"tracks_part99.tsv": b"alt\n", "03_duplikate.md.stale": b"alt\n"}
        for name, content in stale.items():
            (out / name).write_bytes(content)
        old_manifest = ["tracks_part99.tsv", "03_duplikate.md.stale"]
        (out / MANIFEST).write_text(json.dumps({"version": 1, "files": old_manifest}),
                                    encoding="utf-8")

        with mock.patch("sortiton.output.message"):
            first = cmd_export(SimpleNamespace(folder=str(music), output=str(out),
                                               chunk_chars=1000, examples=5))
            check("the first run works", first == 0, str(first))
            check("the stale report of the earlier run is gone",
                  not (out / "tracks_part99.tsv").exists()
                  and not (out / "03_duplikate.md.stale").exists())

            second = cmd_export(SimpleNamespace(folder=str(music), output=str(out),
                                                chunk_chars=60000, examples=5))
        check("the second run works", second == 0, str(second))
        check("only one TSV part remains after the smaller run",
              sorted(p.name for p in out.glob("tracks_part[0-9]*.tsv"))
              == ["tracks_part01.tsv"],
              str(sorted(p.name for p in out.glob("tracks_part*.tsv"))))
        check("the stale manifest is replaced, not appended",
              json.loads((out / MANIFEST).read_text(encoding="utf-8"))["files"]
              == ["01_zusammenfassung.md", "02_auffaelligkeiten.md",
                  "tracks_part01.tsv", "00_prompt.md"],
              (out / MANIFEST).read_text(encoding="utf-8"))
        check("foreign files survive the second run", _unchanged(out, personal))


@pytest.mark.slow
def test_export_without_manifest_deletes_nothing() -> None:
    """A missing manifest is not permission to delete files.

    The difference appears only when a run stops before writing its reports:
    an old manifest allows old reports to be removed, but without a usable
    manifest all files remain untouched.
    """
    import unittest.mock as mock

    from sortiton.features.export import cmd_export, report

    fixture = _library()
    if not _reader_available():
        pytest.skip("no tag reader available")

    with tempfile.TemporaryDirectory() as tmp:
        music = Path(tmp) / "music"
        shutil.copytree(fixture, music)

        broken = Path(tmp) / "broken"
        broken.mkdir()
        personal = _foreign_report_files(broken)
        corrupt = Path(tmp) / "corrupt"
        corrupt.mkdir()
        corrupt_personal = _foreign_report_files(corrupt)
        (corrupt / MANIFEST).write_text("{kein json", encoding="utf-8")

        def boom(*_args, **_kwargs):
            raise RuntimeError("Schreibfehler")

        for out, files in ((broken, personal), (corrupt, corrupt_personal)):
            with mock.patch("sortiton.output.message"), \
                    mock.patch.object(report, "write_report", boom):
                try:
                    cmd_export(SimpleNamespace(folder=str(music), output=str(out),
                                               chunk_chars=60000, examples=5))
                except RuntimeError:
                    pass
            check(f"foreign files survive without a usable manifest ({out.name})",
                  _unchanged(out, files))


def test_export_manifest_is_atomic_and_reports_commit() -> None:
    """A failed manifest write keeps the old manifest; old reports survive until commit."""
    import unittest.mock as mock

    from sortiton.features import export as export_feature

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        old_report = out / "01_zusammenfassung.md"
        old_report.write_text("alt\n", encoding="utf-8")
        stale = out / "tracks_part99.tsv"
        stale.write_text("stale\n", encoding="utf-8")
        manifest = out / export_feature.MANIFEST_NAME
        manifest.write_text(json.dumps({
            "version": 1, "files": ["01_zusammenfassung.md", "tracks_part99.tsv"],
        }), encoding="utf-8")

        with mock.patch("sortiton.fileops.os.replace", side_effect=OSError("kaputt")):
            export_feature._write_manifest(out, ["x.txt"])
        check("a failed write keeps the old manifest",
              json.loads(manifest.read_text(encoding="utf-8"))["files"]
              == ["01_zusammenfassung.md", "tracks_part99.tsv"],
              manifest.read_text(encoding="utf-8"))
        check("no temporary manifest file is left behind",
              sorted(path.name for path in out.iterdir())
              == [".sortiton-export.json", "01_zusammenfassung.md",
                  "tracks_part99.tsv"],
              str(sorted(path.name for path in out.iterdir())))

        writer = export_feature._Output(out)
        writer.write("01_zusammenfassung.md", "neu\n")
        writer.write("tracks_part01.tsv", "neu\n")
        check("the old report stays until commit",
              old_report.read_text(encoding="utf-8") == "alt\n")
        check("stale reports survive until commit", stale.is_file())
        during = json.loads(manifest.read_text(encoding="utf-8"))["files"]
        check("the manifest is untouched while staging",
              during == ["01_zusammenfassung.md", "tracks_part99.tsv"], str(during))
        writer.commit()
        check("commit replaces the owned report atomically",
              old_report.read_text(encoding="utf-8") == "neu\n")
        check("commit removes superseded reports", not stale.exists())
        check("commit writes the final manifest in claim order",
              json.loads(manifest.read_text(encoding="utf-8"))["files"]
              == ["01_zusammenfassung.md", "tracks_part01.tsv"])
        check("the staging folder is removed after commit",
              not list(out.glob(".sortiton-stage-*")), str(list(out.iterdir())))


def test_fingerprint_cache_rejects_invalid_entries() -> None:
    """Lists and invalid types in the cache must not crash export.

    The cache is JSON from disk: a list entry caused ``c.get`` to raise
    ``AttributeError``, while invalid ``meta``/``fp`` types reached processing
    without validation.
    """
    import hashlib
    import unittest.mock as mock
    from dataclasses import replace

    from sortiton import config as cfg
    from sortiton.features.export import fingerprint

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        root = work / "music"
        root.mkdir()
        recs = []
        for name in ("a.flac", "b.flac", "c.flac"):
            (root / name).write_bytes(b"\x00" * 64)
            recs.append({"path": name})

        cache_dir = work / "cache"
        fp_dir = cache_dir / "fingerprints"
        fp_dir.mkdir(parents=True)
        key = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]
        cache_file = fp_dir / f"fp_{key}.json"
        stat = (root / "c.flac").stat()
        cache_file.write_text(json.dumps({
            "a.flac": ["kein", "dict"],
            "b.flac": {"meta": [64, 0], "k": "v2-len3", "fp": "kein liste"},
            "c.flac": {"meta": [stat.st_size, stat.st_mtime_ns],
                       "k": "v2-len3", "fp": [7, 7, 7]},
        }), encoding="utf-8")

        calls: list[str] = []

        def fake_fpcalc(path, _secs, _cancel=None):
            calls.append(Path(path).name)
            return [1, 2, 3], ""

        paths = replace(cfg.current_paths(), cache_dir=cache_dir)
        with cfg.use_paths(paths), \
                mock.patch.object(fingerprint, "run_fpcalc", fake_fpcalc), \
                mock.patch("sortiton.output.message"), \
                mock.patch("sortiton.output.progress"):
            fps = fingerprint.compute_fingerprints(recs, root, 3, 1, work)

        check("invalid entries are recomputed", sorted(calls) == ["a.flac", "b.flac"],
              str(calls))
        check("the valid entry is served from the cache",
              fps.get(2) == [7, 7, 7], str(fps))
        check("the recomputed files have fingerprints",
              fps.get(0) == [1, 2, 3] and fps.get(1) == [1, 2, 3], str(fps))

        written = json.loads(cache_file.read_text(encoding="utf-8"))
        check("the cache holds only dictionaries",
              all(isinstance(value, dict) for value in written.values()), str(written))
        check("the recomputed entries are stored",
              written["a.flac"]["fp"] == [1, 2, 3]
              and written["b.flac"]["fp"] == [1, 2, 3], str(written))


def test_fingerprint_cache_notices_a_rewrite_in_the_same_second() -> None:
    """A file rewritten within one second must not be served from the cache.

    The regression: the cache compared ``int(st_mtime)``, so a same-size
    rewrite inside the same second looked unchanged and the old fingerprint
    was reused for a different recording.
    """
    import unittest.mock as mock
    from dataclasses import replace

    from sortiton import config as cfg
    from sortiton.features.export import fingerprint

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        root = work / "music"
        root.mkdir()
        track = root / "a.flac"
        track.write_bytes(b"\x00" * 64)
        recs = [{"path": "a.flac"}]
        calls: list[str] = []

        def fake_fpcalc(path, _secs, _cancel=None):
            calls.append(Path(path).name)
            return [len(calls), 2, 3], ""

        paths = replace(cfg.current_paths(), cache_dir=work / "cache")
        with cfg.use_paths(paths), \
                mock.patch.object(fingerprint, "run_fpcalc", fake_fpcalc), \
                mock.patch("sortiton.output.message"), \
                mock.patch("sortiton.output.progress"):
            first = fingerprint.compute_fingerprints(recs, root, 3, 1, work)
            check("the first run computes the fingerprint",
                  first.get(0) == [1, 2, 3] and calls == ["a.flac"], str(first))

            # Same size, same second, different content: only the nanosecond
            # part of the timestamp tells the two writes apart.
            stat = track.stat()
            track.write_bytes(b"\x01" * 64)
            os.utime(track, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1000))
            second = fingerprint.compute_fingerprints(recs, root, 3, 1, work)

        check("the rewrite is noticed", calls == ["a.flac", "a.flac"], str(calls))
        check("the new fingerprint is used", second.get(0) == [2, 2, 3], str(second))


def test_fingerprint_index_drops_common_values() -> None:
    """Discard a sub-fingerprint found in too many files instead of keeping it forever."""
    import unittest.mock as mock

    from sortiton.features.export import fingerprint

    fps = {0: [7, 8, 9], 1: [7, 8], 2: [7, 8]}
    with mock.patch.object(fingerprint, "FP_MAX_POSTINGS", 2):
        index = fingerprint._build_index(fps)

    check("the common values are gone", 7 not in index and 8 not in index, str(index))
    check("the rare value is kept", list(index.get(9, [])) == [2], str(index))


def test_export_validates_finite_and_bounded_numbers(tmp_path) -> None:
    """NaN/inf, invalid numbers, minima and the thread cap are rejected."""
    import unittest.mock as mock

    from sortiton.features import export
    from sortiton.features.export import cmd_export

    music = tmp_path / "music"
    music.mkdir()
    out = tmp_path / "out"
    cases = [
        {"fp_threshold": float("nan")},
        {"fp_threshold": float("inf")},
        {"fp_threshold": -0.1},
        {"threads": 0},
        {"threads": export.MAX_THREADS + 1},
        {"chunk_chars": float("inf")},
        {"examples": "not-a-number"},
    ]
    for overrides in cases:
        messages: list[str] = []
        with mock.patch.object(output, "message", side_effect=messages.append):
            rc = cmd_export(_export_args(music, out, **overrides))
        check(f"{overrides} is rejected", rc == 2, str(rc))
        check(f"{overrides} prints an error", bool(messages), str(messages))
    check("no output folder was created", not out.exists(), str(out))

    messages = []
    with mock.patch.object(output, "message", side_effect=messages.append):
        rc = cmd_export(_export_args(music, out, threads=export.MAX_THREADS + 1))
    check("the thread maximum is named", rc == 2
          and any(str(export.MAX_THREADS) in text for text in messages),
          str(messages))


def test_export_rejects_blank_folder_without_using_cwd(tmp_path) -> None:
    """A blank folder is an input error, never the current directory."""
    import unittest.mock as mock

    from sortiton.features import export
    from sortiton.features.export import cmd_export

    messages: list[str] = []
    with mock.patch.object(export.external, "missing", return_value=[]), \
            mock.patch.object(export, "canonical_path") as canonical, \
            mock.patch.object(output, "message", side_effect=messages.append):
        rc = cmd_export(SimpleNamespace(folder="   ",
                                        output=str(tmp_path / "out")))
    check("blank folder returns input error", rc == 2, str(rc))
    check("canonical_path is not called", not canonical.called)
    check("an error is printed", bool(messages), str(messages))


@pytest.mark.slow
def test_failed_followup_export_keeps_the_previous_report_complete() -> None:
    """A write error in the second export leaves every old file untouched."""
    import unittest.mock as mock

    from sortiton.features.export import cmd_export, report

    if not _reader_available():
        pytest.skip("no tag reader available")
    fixture = _library()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        with mock.patch("sortiton.output.message"):
            first = cmd_export(_export_args(fixture, out, chunk_chars=1500,
                                            examples=5, report_lang="en"))
        check("the first export works", first == 0, str(first))
        before = {path.name: path.read_bytes() for path in out.iterdir()
                  if not path.name.startswith(".")}
        manifest_before = (out / MANIFEST).read_bytes()

        def broken(*_args, **_kwargs):
            raise OSError("simulierter Schreibfehler")

        with mock.patch.object(report, "write_chunks", broken), \
                mock.patch("sortiton.output.message"):
            second = cmd_export(_export_args(fixture, out, chunk_chars=1500,
                                             examples=5, report_lang="de"))

        check("the second export fails with 2", second == 2, str(second))
        after = {path.name: path.read_bytes() for path in out.iterdir()
                 if not path.name.startswith(".")}
        check("the old report and prompt are byte-identical", after == before,
              f"{sorted(after)} != {sorted(before)}")
        check("the old manifest is untouched", (out / MANIFEST).read_bytes()
              == manifest_before)
        check("no staging folder is left behind",
              not list(out.glob(".sortiton-stage-*")), str(list(out.iterdir())))


@pytest.mark.slow
def test_export_refuses_a_foreign_manifest_file() -> None:
    """A foreign ``.sortiton-export.json`` is never replaced."""
    import unittest.mock as mock

    from sortiton.features.export import cmd_export

    if not _reader_available():
        pytest.skip("no tag reader available")
    fixture = _library()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        out.mkdir()
        foreign = out / MANIFEST
        foreign.write_text("meine eigene Datei\n", encoding="utf-8")
        with mock.patch("sortiton.output.message"):
            rc = cmd_export(_export_args(fixture, out, chunk_chars=1500, examples=5))
        check("the export treats it as a conflict", rc == 2, str(rc))
        check("the foreign file is unchanged",
              foreign.read_text(encoding="utf-8") == "meine eigene Datei\n")
        check("no report was written",
              sorted(path.name for path in out.iterdir()) == [MANIFEST],
              str(sorted(path.name for path in out.iterdir())))


def test_write_chunks_respects_limit_and_isolates_an_overlong_row() -> None:
    """Large folders are split; header counts; one huge row gets its own chunk."""
    from sortiton.features.export.report import TSV_HEAD, write_chunks

    def record(path: str, title: str) -> dict:
        return {"path": path, "artist": "Artist", "albumartist": "",
                "album": "Album", "title": title, "track": "1", "disc": "",
                "year": "2024", "genre": "Rock", "dur": 3, "kbps": 128,
                "codec": "MP3", "cover": False}

    recs = [record(f"One/Album/{index:02d} - Track.flac", f"Track {index}")
            for index in range(1, 42)]
    written: dict[str, str] = {}

    def capture(name: str, text: str) -> str:
        written[name] = text
        return name

    names = write_chunks(recs, capture, 1000)
    check("the folder is split into several parts", len(names) > 1, str(names))
    for name in names:
        check(f"the part stays within the limit ({name})",
              len(written[name]) <= 1000, str(len(written[name])))
    rows = sum(len(written[name].splitlines()) - 1 for name in names)
    check("every row is present", rows == 41, str(rows))
    check("the header is in every part",
          all(written[name].startswith("\t".join(TSV_HEAD)) for name in names))

    huge = record("One/Album/huge.flac", "X" * 1200)
    solo: dict[str, str] = {}
    names = write_chunks([record("One/Album/a.flac", "A"), huge,
                          record("One/Album/b.flac", "B")],
                         lambda name, text: (solo.__setitem__(name, text), name)[1],
                         1000)
    overlong = [text for text in solo.values() if "X" * 1200 in text]
    check("the overlong row is in exactly one chunk", len(overlong) == 1, str(solo))
    check("its chunk contains only that row",
          len(overlong[0].splitlines()) == 2, str(overlong[0].splitlines()))


@pytest.mark.slow
def test_export_prompt_names_only_the_generated_tsv_files() -> None:
    """A foreign ``tracks_part01.tsv`` is preserved and never named in the prompt."""
    import unittest.mock as mock

    from sortiton.features.export import cmd_export

    if not _reader_available():
        pytest.skip("no tag reader available")
    fixture = _library()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        out.mkdir()
        foreign = out / "tracks_part01.tsv"
        foreign.write_bytes(b"fremd\n")
        with mock.patch("sortiton.output.message"):
            rc = cmd_export(_export_args(fixture, out, chunk_chars=1500, examples=5))
        check("the export works", rc == 0, str(rc))
        check("the foreign TSV survives", foreign.read_bytes() == b"fremd\n")
        prompt = (out / "00_prompt.md").read_text(encoding="utf-8")
        generated = sorted(path.name for path in out.glob("tracks_part[0-9]*.tsv")
                           if path.name != foreign.name)
        check("the export generated TSVs", len(generated) >= 2, str(generated))
        check("the prompt has no TSV wildcard",
              "tracks_part*" not in prompt, prompt[:400])
        for name in generated:
            check(f"the prompt names {name}", f"`{name}`" in prompt, prompt[:400])
        check("the prompt does not name the foreign file",
              "`tracks_part01.tsv`" not in prompt, prompt[:400])


def test_export_manifest_failure_keeps_the_previous_report(tmp_path) -> None:
    """A manifest that cannot be stored publishes nothing and keeps the old set."""
    import unittest.mock as mock

    from sortiton.features import export as export_feature

    out = tmp_path / "out"
    out.mkdir()
    old_report = out / "01_zusammenfassung.md"
    old_report.write_text("alt\n", encoding="utf-8")
    manifest = out / export_feature.MANIFEST_NAME
    manifest.write_text(json.dumps({"version": 1,
                                    "files": ["01_zusammenfassung.md"]}),
                        encoding="utf-8")

    writer = export_feature._Output(out)
    writer.write("01_zusammenfassung.md", "neu\n")
    writer.write("tracks_part01.tsv", "neu\n")
    with mock.patch.object(export_feature, "_write_manifest_strict",
                           side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            writer.commit()
    writer.discard()

    check("the previous report is restored",
          old_report.read_text(encoding="utf-8") == "alt\n",
          old_report.read_text(encoding="utf-8"))
    check("no new report was published", not (out / "tracks_part01.tsv").exists())
    check("the old manifest is untouched",
          json.loads(manifest.read_text(encoding="utf-8"))["files"]
          == ["01_zusammenfassung.md"],
          manifest.read_text(encoding="utf-8"))
    check("no staging folder is left behind",
          not list(out.glob(".sortiton-stage-*")), str(list(out.iterdir())))


def test_export_keeps_a_file_that_appears_during_publication(tmp_path) -> None:
    """A foreign file created after the name was chosen keeps its bytes."""
    from sortiton.features import export as export_feature

    out = tmp_path / "out"
    out.mkdir()
    writer = export_feature._Output(out)
    writer.write("01_zusammenfassung.md", "neu\n")
    foreign = out / "01_zusammenfassung.md"
    foreign.write_text("fremd\n", encoding="utf-8")

    with pytest.raises(FileExistsError):
        writer.commit()
    writer.discard()

    check("the foreign file is unchanged",
          foreign.read_text(encoding="utf-8") == "fremd\n",
          foreign.read_text(encoding="utf-8"))
    check("no manifest was published",
          not (out / export_feature.MANIFEST_NAME).exists())


def test_export_keeps_the_backup_when_the_rollback_fails(tmp_path) -> None:
    """A failed rollback keeps the backup and reports its path."""
    import unittest.mock as mock

    from sortiton.features import export as export_feature

    out = tmp_path / "out"
    out.mkdir()
    old_report = out / "01_zusammenfassung.md"
    old_report.write_text("alt\n", encoding="utf-8")
    (out / export_feature.MANIFEST_NAME).write_text(
        json.dumps({"version": 1, "files": ["01_zusammenfassung.md"]}),
        encoding="utf-8")

    writer = export_feature._Output(out)
    writer.write("01_zusammenfassung.md", "neu\n")
    real_replace = os.replace

    def failing_replace(source, target):
        if str(source).endswith(".old/01_zusammenfassung.md"):
            raise OSError("rollback failed")
        return real_replace(source, target)

    with mock.patch.object(export_feature, "_write_manifest_strict",
                           side_effect=OSError("disk full")), \
            mock.patch.object(export_feature.os, "replace",
                              side_effect=failing_replace):
        with pytest.raises(export_feature.ExportRollbackError) as caught:
            writer.commit()
    writer.discard()

    backup = caught.value.backup_dir
    check("the backup folder is reported", backup.is_dir(), str(backup))
    check("the backup still holds the previous report",
          (backup / "01_zusammenfassung.md").read_text(encoding="utf-8") == "alt\n",
          str(sorted(path.name for path in backup.iterdir())))
    check("the backup is not deleted by the cleanup", backup.is_dir())


def test_export_cancel_before_commit_publishes_nothing(tmp_path) -> None:
    """A cancel in the last analysis phase returns 130 and publishes nothing."""
    import unittest.mock as mock

    from sortiton.cancel import CancelToken
    from sortiton.features.export import cmd_export

    if not _reader_available():
        pytest.skip("no tag reader available")
    fixture = _library()
    out = tmp_path / "out"
    token = CancelToken()

    def cancel_at_the_end(*_args, **_kwargs):
        token.cancel()
        return []

    with mock.patch("sortiton.features.export.report.write_chunks",
                    side_effect=cancel_at_the_end), \
            mock.patch("sortiton.output.message"):
        rc = cmd_export(_export_args(fixture, out, chunk_chars=1500, examples=5,
                                     cancel=token))

    check("the cancel returns 130", rc == 130, str(rc))
    check("no report was published",
          not list(out.glob("*.md")) and not list(out.glob("*.tsv")),
          str(sorted(path.name for path in out.iterdir())))
    check("no manifest was published",
          not (out / MANIFEST).exists(), str(sorted(path.name for path in out.iterdir())))
