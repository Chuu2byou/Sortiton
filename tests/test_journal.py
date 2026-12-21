"""Run journal, log files and undo/restore."""

from __future__ import annotations

import json
import os
import threading
import time
import unittest.mock as mock

from _support import (
    Path,
    SimpleNamespace,
    _FrozenClock,
    _make_flac,
    _open_journal,
    _restore_args,
    check,
    cmd_restore,
    config,
    current_stats,
    journal,
    output,
    probe_tags,
    shutil,
    skip,
    tempfile,
    write_tags,
)


def test_journal() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        log = work / "sortiton_2026-01-01_00-00-00.log"
        log.write_text("", encoding="utf-8")

        journal.close()
        target = work / "a.mp3"
        target.write_bytes(b"x")

        opened = journal.open_for(log)
        check("journal is created next to the log",
              opened is not None and opened.suffix == ".jsonl", str(opened))
        check("journal knows it is open", journal.is_open())
        check("its path is remembered", journal.latest_path() == opened)
        if opened is None:
            return          # the checks above already failed - nothing to read

        journal.record_tags(target, {"artist": "Old"}, {"artist": "New"})
        journal.record_move("rename", target, work / "b.mp3")
        journal.close()

        events = list(journal.read_journal(opened))
        check("a header is written", bool(events) and events[0]["op"] == "run",
              str(events[:1]))
        check("events are readable",
              [event["op"] for event in events] == ["run", "tags", "rename"],
              str([event["op"] for event in events]))
        check("the header carries argv and cwd",
              "argv" in events[0] and "cwd" in events[0])
        check("schema version is stored",
              journal.schema_version(opened) == journal.SCHEMA)

        planned = journal.plan_restore(opened)
        check("undo runs newest first",
              [event["op"] for event in planned] == ["rename", "tags"],
              str([event["op"] for event in planned]))
        check("summary counts per operation",
              journal.summarize(planned) == {"rename": 1, "tags": 1},
              str(journal.summarize(planned)))

        # A preview must not leave a journal behind: record() on a closed
        # journal does nothing, so no file appears next to the log path.
        preview_log = work / "sortiton_2026-01-01_01-00-00.log"
        check("no journal while closed", not journal.is_open())
        journal.record("tags")      # must simply do nothing
        check("a closed journal writes nothing",
              not journal.journal_path_for(preview_log).exists())

        broken = work / "broken.jsonl"
        broken.write_text('{"v": 1, "op": "run"}\nnot json\n\n'
                          '{"v": 1, "op": "tags"}\n', encoding="utf-8")
        check("broken lines are skipped",
              len(list(journal.read_journal(broken))) == 2)
        check("a missing journal reads as empty",
              list(journal.read_journal(work / "nope.jsonl")) == [])
        check("unknown operations are named",
              journal.summarize([{"op": "rmfile"}]) == {"rmfile": 1})

        # A run must never be offered its own journal as "the last one to undo".
        older = journal.open_for(config.current_paths().log_dir / "sortiton_2026-01-01_02-00-00.log")
        journal.record_move("rename", target, work / "c.mp3")
        journal.close()
        newer = journal.open_for(config.current_paths().log_dir / "sortiton_2026-01-01_03-00-00.log")
        check("the journal of the running run is skipped",
              journal.latest_journal() == older, str(journal.latest_journal()))
        journal.record_move("rename", target, work / "d.mp3")
        journal.close()
        check("afterwards the newest journal is the last run",
              journal.latest_journal() == newer, str(journal.latest_journal()))


def test_logs() -> None:
    """Two runs in the same second get separate, complete journals."""
    output.close_log_file()

    # A second run in the same second must not cut the first log short.
    real_clock = output.datetime
    output.datetime = _FrozenClock
    try:
        first = output.open_log_file("first run")
        second = output.open_log_file("second run")
        output.close_log_file()
    finally:
        output.datetime = real_clock

    check("the second run gets a log of its own",
          first is not None and second is not None and first != second,
          f"{first} / {second}")
    first_text = first.read_text(encoding="utf-8") if first else ""
    second_text = second.read_text(encoding="utf-8") if second else ""
    check("the first log survives complete", "first run" in first_text)
    check("both logs name their own run",
          "second run" in second_text and "first run" not in second_text)


def test_restore() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        # moves and copies; no audio file needed for these
        music = work / "music"
        music.mkdir()
        track = music / "track.mp3"
        track.write_bytes(b"\x00" * 64)

        moved_to = work / "library" / "Demo - Song.mp3"
        moved_to.parent.mkdir()
        shutil.move(str(track), str(moved_to))
        copied_to = work / "copies" / "Demo - Song.mp3"
        copied_to.parent.mkdir()
        shutil.copy2(moved_to, copied_to)

        jrn = _open_journal(work, 1)
        journal.record_move("rename", track, moved_to)
        journal.record_move("copy", moved_to, copied_to, mode="copy")
        journal.close()

        check("preview runs", cmd_restore(_restore_args(jrn)) == 0)
        check("preview changes nothing",
              moved_to.exists() and copied_to.exists() and not track.exists())
        check("preview counts both changes",
              current_stats("restore").get("changed") == 2,
              str(current_stats("restore")))
        check("preview does not write",
              not current_stats("restore").get("applied"))

        check("apply runs", cmd_restore(_restore_args(jrn, apply=True)) == 0)
        check("moved file is back", track.exists() and not moved_to.exists())
        check("the copy is gone", not copied_to.exists())
        stats = current_stats("restore")
        check("nothing was skipped", stats.get("skipped") == 0, str(stats))
        check("no errors", stats.get("errors") == 0, str(stats))
        check("apply is reported", bool(stats.get("applied")))

        # A combined run (tags -> rename -> sort/move) is undone as one chain.
        # Planning must not drop the steps that only work after an earlier undo
        # step has moved the file back.
        chain = work / "chain"
        chain.mkdir()
        first = chain / "first.mp3"
        second = chain / "second.mp3"
        third = chain / "library" / "third.mp3"
        first.write_bytes(b"\x02" * 64)
        first.rename(second)
        third.parent.mkdir()
        shutil.move(str(second), str(third))
        jrn_chain = _open_journal(work, 11)
        journal.record_move("rename", first, second)
        journal.record_move("sort", second, third, mode="move")
        journal.close()

        check("chain preview plans every step",
              cmd_restore(_restore_args(jrn_chain)) == 0
              and current_stats("restore").get("changed") == 2,
              str(current_stats("restore")))
        check("chain preview changes nothing", third.exists())
        check("chain undo runs", cmd_restore(_restore_args(jrn_chain, apply=True)) == 0)
        check("chain undo restores the first name",
              first.read_bytes() == b"\x02" * 64
              and not second.exists() and not third.exists(),
              str([path.name for path in chain.rglob("*.mp3")]))
        stats = current_stats("restore")
        check("chain undo counts both steps", stats.get("changed") == 2, str(stats))
        check("chain undo skips nothing", stats.get("skipped") == 0, str(stats))

        # --backup in a chain copies the file where it lies before the undo,
        # not at an intermediate name that does not exist yet.
        backup_chain = work / "chain_backup"
        backup_chain.mkdir()
        b_first = backup_chain / "first.mp3"
        b_second = backup_chain / "second.mp3"
        b_third = backup_chain / "library" / "third.mp3"
        b_first.write_bytes(b"\x03" * 64)
        b_first.rename(b_second)
        b_third.parent.mkdir()
        shutil.move(str(b_second), str(b_third))
        jrn_backup = _open_journal(work, 12)
        journal.record_move("rename", b_first, b_second)
        journal.record_move("sort", b_second, b_third, mode="move")
        journal.close()
        cmd_restore(_restore_args(jrn_backup, apply=True, backup=True))
        folder = Path(str(current_stats("restore").get("backup") or ""))
        copied = list(folder.rglob("*.mp3")) if folder.is_dir() else []
        check("--backup of a chain copies the file",
              len(copied) == 1 and copied[0].read_bytes() == b"\x03" * 64,
              str(copied))

        # The tags step of the same run is only possible after the renames:
        # its path must be planned virtually, not checked on disk.
        tag_chain = work / "chain_tags"
        tag_chain.mkdir()
        old_name = tag_chain / "01 - Song.flac"
        tag_renamed = tag_chain / "Demo - Song.flac"
        tag_sorted = tag_chain / "library" / "Demo" / "Demo - Song.flac"
        if not _make_flac(old_name):
            skip("undo/tags chain", "ffmpeg is missing - cannot build a test file")
        else:
            write_tags(old_name, {"artist": "Old Name"})
            jrn_chain_tags = _open_journal(work, 13)
            journal.record_tags(old_name, {"artist": "Old Name"},
                                {"artist": "New Name"})
            journal.record_move("rename", old_name, tag_renamed)
            journal.record_move("sort", tag_renamed, tag_sorted, mode="move")
            # The run itself: tags -> rename -> sort/move.
            write_tags(old_name, {"artist": "New Name"})
            old_name.rename(tag_renamed)
            tag_sorted.parent.mkdir(parents=True)
            shutil.move(str(tag_renamed), str(tag_sorted))
            journal.close()

            check("tag chain preview plans all three steps",
                  cmd_restore(_restore_args(jrn_chain_tags)) == 0
                  and current_stats("restore").get("changed") == 3,
                  str(current_stats("restore")))
            check("tag chain undo runs",
                  cmd_restore(_restore_args(jrn_chain_tags, apply=True)) == 0)
            check("tag chain restores the original name",
                  old_name.exists() and not tag_renamed.exists()
                  and not tag_sorted.exists(),
                  str([path.name for path in tag_chain.rglob("*.flac")]))
            check("tag chain restores the old tag",
                  probe_tags(old_name)["artist"] == "Old Name",
                  probe_tags(old_name)["artist"])
            check("tag chain reports no errors",
                  current_stats("restore").get("errors") == 0,
                  str(current_stats("restore")))

        # A name taken again between preview and apply is skipped, never
        # overwritten - and the counters show what really happened.
        late = work / "late"
        late.mkdir()
        late_old = late / "old.mp3"
        late_new = late / "new.mp3"
        late_old.write_bytes(b"\x04" * 8)
        shutil.move(str(late_old), str(late_new))
        jrn_late = _open_journal(work, 14)
        journal.record_move("rename", late_old, late_new)
        journal.close()
        cmd_restore(_restore_args(jrn_late))
        late_old.write_bytes(b"\x05" * 8)
        cmd_restore(_restore_args(jrn_late, apply=True))
        stats = current_stats("restore")
        check("a name taken after the preview is skipped",
              late_old.read_bytes() == b"\x05" * 8 and late_new.exists()
              and stats.get("skipped") == 1 and stats.get("changed") == 0,
              str(stats))

        # A cancelled undo never starts its first step.
        from sortiton.cancel import CancelToken
        cancel_dir = work / "cancel_restore"
        cancel_dir.mkdir()
        c_old = cancel_dir / "old.mp3"
        c_new = cancel_dir / "new.mp3"
        c_old.write_bytes(b"\x06" * 8)
        shutil.move(str(c_old), str(c_new))
        jrn_cancel = _open_journal(work, 15)
        journal.record_move("rename", c_old, c_new)
        journal.close()
        token = CancelToken()
        token.cancel()
        check("a cancelled undo returns 130",
              cmd_restore(_restore_args(jrn_cancel, apply=True,
                                        cancel=token)) == 130)
        check("a cancelled undo changes nothing", c_new.exists() and not c_old.exists())

        # --keep-copies: a copy run stays where it is
        keep_dir = work / "keep"
        keep_dir.mkdir()
        original = keep_dir / "orig.mp3"
        original.write_bytes(b"\x00" * 64)
        kept = keep_dir / "kept.mp3"
        shutil.copy2(original, kept)
        jrn_keep = _open_journal(work, 2)
        journal.record_move("copy", original, kept, mode="copy")
        journal.close()
        cmd_keep = cmd_restore(_restore_args(jrn_keep, apply=True, keep_copies=True))
        check("--keep-copies run works", cmd_keep == 0)
        check("--keep-copies keeps the copy", kept.exists())

        # the last copy is the only file left - do not delete it
        only = work / "only"
        only.mkdir()
        last_copy = only / "last.mp3"
        last_copy.write_bytes(b"\x00" * 64)
        jrn_only = _open_journal(work, 3)
        journal.record_move("copy", only / "gone.mp3", last_copy, mode="copy")
        journal.close()
        cmd_restore(_restore_args(jrn_only, apply=True))
        check("the only copy survives", last_copy.exists())
        check("that case is counted as skipped",
              current_stats("restore").get("skipped") == 1,
              str(current_stats("restore")))

        # the old name is taken again: nothing may be overwritten
        clash = work / "clash"
        clash.mkdir()
        old_name = clash / "old.mp3"
        new_name = clash / "new.mp3"
        new_name.write_bytes(b"\x00" * 64)
        old_name.write_bytes(b"\x01" * 64)     # something new took the name
        jrn_clash = _open_journal(work, 4)
        journal.record_move("rename", old_name, new_name)
        journal.close()
        cmd_restore(_restore_args(jrn_clash, apply=True))
        check("a taken name is not overwritten",
              new_name.read_bytes() == b"\x00" * 64 and old_name.exists())

        # for tags we need a real audio file
        tag_dir = work / "tags"
        tag_dir.mkdir()
        song = tag_dir / "song.flac"
        if not _make_flac(song):
            skip("undo/tags", "ffmpeg is missing - cannot build a test file")
        else:
            write_tags(song, {"artist": "Demo Orchestra"})
            jrn_tags = _open_journal(work, 5)
            journal.record_tags(song, {"artist": "Demo Orchestra"},
                                {"artist": "Demo"})
            journal.close()
            write_tags(song, {"artist": "Demo"})
            check("the tag was changed", probe_tags(song)["artist"] == "Demo",
                  probe_tags(song)["artist"])

            check("tag undo runs",
                  cmd_restore(_restore_args(jrn_tags, apply=True)) == 0)
            check("the old tag is back",
                  probe_tags(song)["artist"] == "Demo Orchestra",
                  probe_tags(song)["artist"])

        # a failed event is reported, not hidden
        jrn_missing = _open_journal(work, 6)
        journal.record_failure("tags", "boom", path=str(tag_dir / "x.flac"))
        journal.close()
        check("a failed event is skipped",
              cmd_restore(_restore_args(jrn_missing, apply=True)) == 0
              and current_stats("restore").get("skipped") == 1,
              str(current_stats("restore")))

        check("a missing journal is an error",
              cmd_restore(_restore_args(work / "nope.jsonl")) == 2)
        check("--list runs", cmd_restore(_restore_args(None, list_journals=True)) == 0)


def test_journals_in_the_same_second_are_ordered() -> None:
    """The " (2)" journal from the same second is newer than the base journal."""
    config.current_paths().log_dir.mkdir(parents=True, exist_ok=True)
    base = config.current_paths().log_dir / "sortiton_2026-01-01_00-00-00.jsonl"
    later = config.current_paths().log_dir / "sortiton_2026-01-01_00-00-00 (2).jsonl"
    base.write_text("{}\n", encoding="utf-8")
    later.write_text("{}\n", encoding="utf-8")
    os.utime(base, ns=(1_000_000_000, 1_000_000_000))
    os.utime(later, ns=(2_000_000_000, 2_000_000_000))
    try:
        order = journal.find_journals(limit=None)
        check("the newer journal comes first",
              order.index(later) < order.index(base), str(order))
    finally:
        base.unlink(missing_ok=True)
        later.unlink(missing_ok=True)


def test_journal_paths_are_absolute_and_legacy_paths_use_recorded_cwd() -> None:
    """Restore resolves legacy relative entries against the run's recorded folder."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        original = root / "original"
        original.mkdir()
        target = original / "song.mp3"
        legacy = root / "legacy.jsonl"
        legacy.write_text(
            json.dumps({"op": "run", "cwd": str(original)}) + "\n"
            + json.dumps({"op": "tags", "path": "song.mp3",
                          "before": {"artist": "Old"},
                          "after": {"artist": "New"}}) + "\n",
            encoding="utf-8")

        check("legacy relative paths use the recorded cwd",
              journal.plan_restore(legacy)[0]["path"] == str(target),
              str(journal.plan_restore(legacy)))

        log = root / "run.log"
        journal.close()
        opened = journal.open_for(log)
        journal.record_tags(Path("relative-song.mp3"), {"artist": "A"},
                            {"artist": "B"})
        journal.close()
        events = list(journal.read_journal(opened)) if opened else []
        check("newly recorded paths are absolute",
              len(events) == 2 and Path(events[1]["path"]).is_absolute(),
              str(events))


def test_journal_write_failure_is_reported_once() -> None:
    """A failing journal does not stop the run, but warns exactly once."""
    class Broken:
        def write(self, _line: str) -> None:
            raise OSError("disk full")

        def flush(self) -> None:
            pass

    old = (journal._file, journal._path, journal._write_error_reported)
    try:
        journal._file = Broken()
        journal._path = Path("broken.jsonl")
        journal._write_error_reported = False
        with mock.patch.object(journal.output, "message") as warning:
            journal.record("tags", path="song.mp3")
            journal.record("tags", path="other.mp3")
        check("the failure is reported exactly once", warning.call_count == 1,
              str(warning.call_count))
    finally:
        journal._file, journal._path, journal._write_error_reported = old


def test_log_prune_uses_the_real_timestamp() -> None:
    """A ``... (2).log`` from the same second is newer than the base file."""
    with tempfile.TemporaryDirectory() as tmp:
        logs = Path(tmp)
        base = logs / f"{output.LOG_PREFIX}_2026-01-01_00-00-00.log"
        later = logs / f"{output.LOG_PREFIX}_2026-01-01_00-00-00 (2).log"
        base.write_text("old\n", encoding="utf-8")
        later.write_text("new\n", encoding="utf-8")
        os.utime(base, ns=(1_000_000_000, 1_000_000_000))
        os.utime(later, ns=(2_000_000_000, 2_000_000_000))

        with mock.patch.object(output, "_log_dir", lambda: logs):
            output._prune_old_logs(keep=1)

        check("the older log was removed", not base.exists())
        check("the newer log survived", later.is_file())


def test_record_never_writes_after_close() -> None:
    """``record`` checks ``_file`` under the lock that ``close`` uses to clear it.

    Before the fix, a ``record()`` call that had just passed the check could
    write to ``None`` and raise ``AttributeError``.
    """
    class _NeverUsed:
        def write(self, _text):
            raise AssertionError("record wrote after close()")

        def flush(self):
            raise AssertionError("record flushed after close()")

    original_lock, original_file = journal._lock, journal._file
    journal._lock = threading.Lock()
    errors: list[BaseException] = []

    def record_worker() -> None:
        try:
            journal.record("regression")
        except BaseException as error:      # noqa: BLE001 - collected by the test
            errors.append(error)

    try:
        journal._lock.acquire()
        journal._file = _NeverUsed()
        worker = threading.Thread(target=record_worker)
        worker.start()
        time.sleep(0.1)                     # Let the worker pass the check.
        journal._file = None                # What close() does under the lock.
        journal._lock.release()
        worker.join(timeout=2)
    finally:
        journal._lock = original_lock
        journal._file = original_file
    check("record() never writes after close()", not errors, repr(errors))


def test_undo_keeps_a_modified_copy() -> None:
    """Undo may delete a copy only while it still matches its original."""
    from sortiton import tasks

    with tempfile.TemporaryDirectory() as tmp:
        original = Path(tmp) / "original.mp3"
        copy = Path(tmp) / "copy.mp3"
        original.write_bytes(b"same")
        copy.write_bytes(b"different")
        outcome = tasks._undo_step({"op": "copy", "target": copy, "original": original})
        check("the modified copy is skipped", outcome == "skipped", outcome)
        check("the modified copy is kept", copy.exists())


def test_restore_copy_mode_undoes_tags_before_deleting_clean_copy() -> None:
    """Cleaning a copied FLAC and undoing both steps keeps the original only."""
    from sortiton import tasks

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        source = work / "src"
        target = work / "dst"
        source.mkdir()
        original = source / "old_name.flac"
        if not _make_flac(original):
            skip("copy-mode restore", "ffmpeg could not build a FLAC")
            return
        write_tags(original, {"artist": "Old,Artist", "title": "Song",
                              "album": "Album"})
        jrn = _open_journal(work, 9)
        args = SimpleNamespace(source=str(source), target=str(target),
                               pattern="%artist% - %title%", move=False,
                               apply=True, backup=False)
        rc = tasks.cmd_all(args)
        journal.close()
        copies = list(target.rglob("*.flac"))
        check("copy-mode all succeeds", rc == 0, str(rc))
        check("the cleaned copy exists", len(copies) == 1, str(copies))

        rc = cmd_restore(_restore_args(jrn, apply=True))
        stats = current_stats("restore")
        check("restore succeeds", rc == 0, str(rc))
        check("the cleaned copy is deleted", not copies[0].exists(), str(copies[0]))
        check("the original stays untouched", original.is_file())
        check("nothing was skipped or failed",
              stats.get("skipped") == 0 and stats.get("errors") == 0, str(stats))


def test_undo_keeps_a_modified_same_size_wav_copy(tmp_path) -> None:
    """Different audio with equal size and metadata is not proven equal."""
    import subprocess

    from sortiton import tasks

    original = tmp_path / "original.wav"
    copy = tmp_path / "copy.wav"
    try:
        built = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
             "sine=frequency=440:duration=0.2", "-ar", "8000", "-ac", "1",
             str(original)],
            capture_output=True, check=False)
    except OSError:
        skip("wav undo", "ffmpeg is missing")
        return
    if built.returncode != 0 or not original.is_file():
        skip("wav undo", "ffmpeg could not build a WAV")
        return
    shutil.copy2(original, copy)
    check("the copies start identical", original.read_bytes() == copy.read_bytes())
    # Replace the copy with different audio of the same size and no tags.
    copy.unlink()
    altered = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
         "sine=frequency=880:duration=0.2", "-ar", "8000", "-ac", "1",
         str(copy)],
        capture_output=True, check=False)
    if altered.returncode != 0 or not copy.is_file():
        skip("wav undo", "ffmpeg could not build the altered WAV")
        return
    check("the regression setup has equal sizes",
          original.stat().st_size == copy.stat().st_size)

    outcome = tasks._undo_step({"op": "copy", "target": copy, "original": original})
    check("the altered copy is a conflict", outcome == "skipped", outcome)
    check("the altered copy is not deleted", copy.is_file())


def test_default_restore_picks_newest_journal_with_undoable_events(tmp_path) -> None:
    """An empty run after a real run must not hide the real run from undo."""
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    work = tmp_path
    source = work / "original.mp3"
    copy = work / "copy.mp3"
    source.write_bytes(b"audio")
    shutil.copy2(source, copy)
    paths = config.current_paths()
    from dataclasses import replace
    with config.use_paths(replace(paths, log_dir=log_dir)):
        older_log = log_dir / "sortiton_2026-01-01_00-00-00.log"
        older_log.write_text("", encoding="utf-8")
        older = journal.open_for(older_log)
        journal.record_move("copy", source, copy, mode="copy")
        journal.close()
        newer_log = log_dir / "sortiton_2026-01-01_00-00-01.log"
        newer_log.write_text("", encoding="utf-8")
        newer = journal.open_for(newer_log)
        journal.close()
        os.utime(older, ns=(1_000_000_000, 1_000_000_000))
        os.utime(newer, ns=(2_000_000_000, 2_000_000_000))

        check("the empty newer journal is ignored",
              journal.latest_journal() == older, str(journal.latest_journal()))
        rc = cmd_restore(_restore_args(None, apply=True))
        check("the restore works", rc == 0, str(rc))
        check("the real change was undone", not copy.exists())
        check("the source is kept", source.read_bytes() == b"audio")


def test_undo_move_refuses_a_replaced_target(tmp_path) -> None:
    """A different file at the target path is never moved back to the source."""
    work = tmp_path
    old = work / "old.mp3"
    target = work / "new.mp3"
    old.write_bytes(b"original-audio")
    shutil.move(str(old), str(target))
    jrn = _open_journal(work, 20)
    journal.record_move("sort", old, target, mode="move")
    journal.close()

    recorded_mtime = target.stat().st_mtime_ns
    target.write_bytes(b"foreign-audio!")
    os.utime(target, ns=(recorded_mtime, recorded_mtime))

    rc = cmd_restore(_restore_args(jrn, apply=True))
    check("the restore finishes", rc == 0, str(rc))
    check("the replaced target is not moved", target.read_bytes() == b"foreign-audio!")
    check("the old source stays empty", not old.exists())
    check("the conflict is counted as skipped",
          current_stats("restore").get("skipped") == 1,
          str(current_stats("restore")))


def test_journal_intent_is_stored_before_the_change(tmp_path) -> None:
    """A failing intent stops the change; the source stays untouched."""
    from sortiton import tasks
    from sortiton.tasks import rename

    work = tmp_path
    track = work / "old.mp3"
    track.write_bytes(b"original")
    jrn = _open_journal(work, 21)
    args = SimpleNamespace(folder=str(work), pattern="%title%", apply=True)
    tags = {"artist": "A", "album_artist": "", "album": "", "title": "new",
            "genre": "", "track": "", "disc": "", "year": ""}

    with mock.patch.object(rename, "probe_many", return_value=[tags]), \
            mock.patch.object(journal, "begin",
                              side_effect=journal.JournalWriteError("disk full")):
        rc = tasks.cmd_rename(args)
    journal.close()

    check("the run reports the failure", rc == 1, str(rc))
    check("the source is unchanged", track.read_bytes() == b"original")
    check("no target was created", not (work / "new.mp3").exists())
    events = list(journal.read_journal(jrn))
    check("no completed change was recorded",
          not [event for event in events if event.get("status") == "ok"],
          str(events))


def test_journal_completion_failure_stops_the_run(tmp_path) -> None:
    """A change whose completion cannot be stored is reported, never as success."""
    from sortiton import tasks
    from sortiton.tasks import rename

    work = tmp_path
    first = work / "one.mp3"
    second = work / "two.mp3"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    jrn = _open_journal(work, 22)
    args = SimpleNamespace(folder=str(work), pattern="%title%", apply=True)
    tags = [{"artist": "A", "album_artist": "", "album": "", "title": "first",
             "genre": "", "track": "", "disc": "", "year": ""},
            {"artist": "A", "album_artist": "", "album": "", "title": "second",
             "genre": "", "track": "", "disc": "", "year": ""}]

    with mock.patch.object(rename, "probe_many", return_value=tags), \
            mock.patch.object(journal, "complete",
                              side_effect=journal.JournalCompletionError("disk full")):
        rc = tasks.cmd_rename(args)
    journal.close()

    check("the run does not report success", rc == 1, str(rc))
    events = list(journal.read_journal(jrn))
    intents = [event for event in events if event.get("status") == journal.INTENT]
    check("the intent stays visible", bool(intents), str(events))
    check("the intent names the operation",
          all(event.get("op_id") for event in intents), str(intents))


def test_unresolved_intent_is_not_undone_automatically(tmp_path) -> None:
    """An intent without a completion is reported, not planned as a change."""
    work = tmp_path
    track = work / "song.mp3"
    track.write_bytes(b"audio")
    jrn = _open_journal(work, 23)
    journal.begin("rename", source=str(track), target=str(work / "new.mp3"))
    journal.close()

    check("the intent is reported as unresolved",
          len(journal.unresolved(jrn)) == 1, str(journal.unresolved(jrn)))
    check("the intent is not planned for undo",
          journal.plan_restore(jrn) == [], str(journal.plan_restore(jrn)))
    check("the journal is not offered as an undo candidate",
          not journal.has_undoable_events(jrn))


def test_damaged_journal_is_reported(tmp_path) -> None:
    """A broken line between valid events is visible, not silently dropped."""
    work = tmp_path
    track = work / "song.mp3"
    track.write_bytes(b"audio")
    jrn = work / "damaged.jsonl"
    jrn.write_text(
        json.dumps({"v": 2, "op": "run", "cwd": str(work)}) + "\n"
        + json.dumps({"v": 2, "op": "rename", "status": "ok",
                      "source": str(track), "target": str(work / "new.mp3")}) + "\n"
        + "{broken\n"
        + json.dumps({"v": 2, "op": "tags", "status": "ok", "path": str(track),
                      "before": {"artist": "Old"}, "after": {"artist": "New"}}) + "\n",
        encoding="utf-8")

    check("the damage is detected", len(journal.damage(jrn)) == 1,
          str(journal.damage(jrn)))
    check("the readable events are still planned",
          len(journal.plan_restore(jrn)) == 2, str(journal.plan_restore(jrn)))


def test_restore_journal_is_not_an_undo_candidate(tmp_path) -> None:
    """A restore run's own journal is never offered as the next undo."""
    work = tmp_path
    track = work / "song.mp3"
    track.write_bytes(b"audio")
    jrn = _open_journal(work, 24)
    journal.mark_restore(work / "earlier.jsonl")
    journal.record_move("rename", track, work / "new.mp3")
    journal.close()

    check("the restore journal is recognised", journal.is_restore_journal(jrn))
    check("it is not an undo candidate", not journal.has_undoable_events(jrn))
    check("its events are still readable",
          len(journal.plan_restore(jrn)) == 1, str(journal.plan_restore(jrn)))


def test_restore_keeps_an_explicit_keep_copies_apart_from_a_conflict(tmp_path) -> None:
    """``--keep-copies`` is counted as kept, a conflict as skipped."""
    work = tmp_path
    original = work / "orig.mp3"
    copy = work / "copy.mp3"
    original.write_bytes(b"audio")
    shutil.copy2(original, copy)
    jrn = _open_journal(work, 25)
    journal.record_move("copy", original, copy, mode="copy")
    journal.close()

    rc = cmd_restore(_restore_args(jrn, apply=True, keep_copies=True))
    stats = current_stats("restore")
    check("the run succeeds", rc == 0, str(rc))
    check("the copy is kept", copy.exists())
    check("the kept copy is counted as kept", stats.get("kept") == 1, str(stats))
    check("it is not counted as a conflict", stats.get("skipped") == 0, str(stats))


def test_restore_move_undo_needs_no_tag_writer(tmp_path) -> None:
    """A pure move undo works without mutagen and ffmpeg."""
    from sortiton import external

    work = tmp_path
    old = work / "old.mp3"
    new = work / "new.mp3"
    old.write_bytes(b"audio")
    shutil.move(str(old), str(new))
    jrn = _open_journal(work, 26)
    journal.record_move("rename", old, new)
    journal.close()

    with mock.patch.object(external, "available", return_value=False):
        rc = cmd_restore(_restore_args(jrn, apply=True))
    check("the move undo runs", rc == 0, str(rc))
    check("the file is back", old.exists() and not new.exists())


def test_restore_refuses_a_tag_step_without_a_writer(tmp_path) -> None:
    """A tag step without mutagen or ffmpeg is refused before anything changes."""
    from sortiton import external

    work = tmp_path
    song = work / "song.flac"
    song.write_bytes(b"audio")
    jrn = _open_journal(work, 27)
    journal.record_tags(song, {"artist": "Old"}, {"artist": "New"})
    journal.close()

    with mock.patch.object(external, "available", return_value=False):
        rc = cmd_restore(_restore_args(jrn, apply=True))
    check("the run is refused", rc == 2, str(rc))
    check("the file is unchanged", song.read_bytes() == b"audio")


def test_restore_reports_entries_without_file_identity(tmp_path) -> None:
    """An old journal without a recorded state is shown with its limitation."""
    work = tmp_path
    old = work / "old.mp3"
    new = work / "new.mp3"
    old.write_bytes(b"audio")
    shutil.move(str(old), str(new))
    jrn = work / "legacy.jsonl"
    jrn.write_text(
        json.dumps({"v": 1, "op": "run", "cwd": str(work)}) + "\n"
        + json.dumps({"v": 1, "op": "rename", "source": str(old),
                      "target": str(new)}) + "\n",
        encoding="utf-8")

    check("the missing identity is counted", journal.identity_gaps(jrn) == 1,
          str(journal.identity_gaps(jrn)))
    from sortiton.tasks import restore as restore_module

    lines: list[str] = []
    with mock.patch.object(restore_module, "message",
                           side_effect=lambda text="": lines.append(str(text))):
        rc = cmd_restore(_restore_args(jrn, apply=True))
    check("the undo still runs", rc == 0, str(rc))
    check("the limitation is reported",
          any("Dateiidentität" in line or "file identity" in line for line in lines),
          "\n".join(lines))
