"""Core operations: tags, rename, sort, all and backups.

Tests use the ``cmd_*`` functions with patched readers/writers so they run
without audio tools and verify only behaviour: where files go, which return
code is produced and what the counters report.
"""

from __future__ import annotations

import unittest.mock as mock
from dataclasses import replace

import pytest

from _support import Path, SimpleNamespace, check, config, current_stats, tempfile


def test_all_pipeline(tmp_path: Path) -> None:
    """cmd_all runs tags -> rename -> sort, in this order."""
    from sortiton import tasks

    order: list[str] = []

    def recorder(name: str):
        def run(_args) -> int:
            order.append(name)
            return 0
        return run

    def all_args(**extra):
        data = dict(source=str(tmp_path), target=str(tmp_path.parent / "dst"),
                    pattern="%artist% - %title%",
                    move=False, apply=True, backup=False)
        data.update(extra)
        return SimpleNamespace(**data)

    from sortiton.tasks import pipeline

    with mock.patch.object(pipeline, "cmd_tags", recorder("tags")), \
            mock.patch.object(pipeline, "cmd_rename", recorder("rename")), \
            mock.patch.object(pipeline, "cmd_sort", recorder("sort")):
        rc = tasks.cmd_all(all_args())

    check("all returns 0", rc == 0, str(rc))
    check("all runs tags -> rename -> sort",
          order == ["tags", "rename", "sort"], str(order))
    keys = [step.title_key for step in tasks._pipeline_steps(all_args())]
    check("pipeline has the three stages",
          keys == ["task.step.tags", "task.step.rename", "task.step.sort"], str(keys))


def test_target_inside_source_stops_all_operations() -> None:
    """All core operations reject a target inside the source folder."""
    from sortiton import tasks

    with tempfile.TemporaryDirectory() as source_dir:
        source = Path(source_dir)
        (source / "a.mp3").write_bytes(b"audio")
        for target in (source, source / "sorted"):
            sort_args = SimpleNamespace(source=str(source), target=str(target),
                                        pattern="%title%", move=True, apply=True)
            sort_rc = tasks.cmd_sort(sort_args)

            all_args = SimpleNamespace(source=str(source), target=str(target),
                                       pattern="%title%", move=True, apply=True,
                                       backup=False)
            from sortiton.tasks import pipeline

            with mock.patch.object(pipeline, "cmd_tags") as tags, \
                    mock.patch.object(pipeline, "cmd_rename") as rename:
                all_rc = tasks.cmd_all(all_args)

            tags_rc = tasks.cmd_tags(SimpleNamespace(
                folder=str(source), target=str(target), apply=True,
                backup=False))
            rename_rc = tasks.cmd_rename(SimpleNamespace(
                folder=str(source), target=str(target), pattern="%title%",
                apply=True))

            check(f"sort refuses {target}", sort_rc == 2, str(sort_rc))
            check(f"all refuses {target}", all_rc == 2, str(all_rc))
            check(f"tags refuses {target}", tags_rc == 2, str(tags_rc))
            check(f"rename refuses {target}", rename_rc == 2, str(rename_rc))
            check(f"all starts no step for {target}",
                  not tags.called and not rename.called)
        check("the source file was not moved", (source / "a.mp3").exists())
        check("no nested target was created", not (source / "sorted").exists())


def test_all_preview_passes_cleaned_tags_and_renamed_paths_forward() -> None:
    """Rename and sort previews use the planned output of preceding stages."""
    from sortiton import output as out, tasks

    with tempfile.TemporaryDirectory() as source_dir, \
            tempfile.TemporaryDirectory() as target_dir:
        source = Path(source_dir)
        (source / "old.mp3").write_bytes(b"audio")
        tags = {"artist": "OldArtist", "album_artist": "", "album": "Album",
                "title": "Song", "genre": "", "track": "", "disc": "", "year": ""}
        plans = []
        args = SimpleNamespace(source=source_dir, target=target_dir,
                               pattern="%artist% - %title%", move=False,
                               apply=False, backup=False)
        context = out.RunContext(
            plan_sink=lambda event: plans.append((event.kind, event.data)))
        from sortiton.tasks import rename, sort, tags as tag_tasks

        with mock.patch.object(tag_tasks, "probe_many", return_value=[dict(tags)]), \
                mock.patch.object(rename, "probe_many", return_value=[dict(tags)]), \
                mock.patch.object(sort, "probe_many", return_value=[dict(tags)]), \
                mock.patch.object(tag_tasks, "clean_artist",
                                  side_effect=lambda value, _rules:
                                  "NewArtist" if value == "OldArtist" else value):
            rc = context.execute(lambda: tasks.cmd_all(args)).returncode

        rename_plan = next(data for kind, data in plans if kind == "rename")
        sort_plan = next(data for kind, data in plans if kind == "sort")
        check("pipeline preview succeeds", rc == 0, str(rc))
        check("rename preview uses cleaned tags",
              Path(rename_plan["target"]).name == "NewArtist - Song.mp3",
              str(rename_plan))
        check("sort preview uses the planned renamed source",
              Path(sort_plan["source"]).name == "NewArtist - Song.mp3",
              str(sort_plan))
        check("sort preview uses the cleaned artist folder",
              Path(sort_plan["target"]).parent.name == "Album"
              and Path(sort_plan["target"]).parent.parent.name == "NewArtist",
              str(sort_plan))


def test_all_preview_accounts_for_tag_changes_before_identical_check() -> None:
    """Preview and execution choose the same free target after tag changes."""
    from sortiton import output as out, tasks

    for dirty in (False, True):
        with tempfile.TemporaryDirectory() as source_dir, \
                tempfile.TemporaryDirectory() as target_dir:
            source = Path(source_dir) / "old.mp3"
            source.write_bytes(b"original")
            existing = Path(target_dir) / "Artist" / "Song.mp3"
            existing.parent.mkdir()
            existing.write_bytes(b"original")
            plans = []

            def probe(paths, **_kwargs):
                return [{"artist": "Artist " if dirty and path.read_bytes() == b"original"
                         else "Artist", "album_artist": "", "album": "", "title": "Song",
                         "genre": "", "track": "", "disc": "", "year": ""}
                        for path in paths]

            def write(path, _diff):
                path.write_bytes(b"cleaned")
                return True

            args = SimpleNamespace(source=source_dir, target=target_dir,
                                   pattern="%title%", move=False, apply=False, backup=False)
            context = out.RunContext(
                plan_sink=lambda event: plans.append((event.kind, event.data)))
            from sortiton.tasks import rename, sort, tags as tag_tasks

            with mock.patch.object(tag_tasks, "probe_many", side_effect=probe), \
                    mock.patch.object(rename, "probe_many", side_effect=probe), \
                    mock.patch.object(sort, "probe_many", side_effect=probe), \
                    mock.patch.object(tag_tasks, "write_tags", side_effect=write):
                preview_rc = context.execute(lambda: tasks.cmd_all(args)).returncode
                preview_targets = [data["target"] for kind, data in plans if kind == "sort"]
                plans.clear()
                args.apply = True
                apply_rc = context.execute(lambda: tasks.cmd_all(args)).returncode
                applied_targets = [data["target"] for kind, data in plans if kind == "sort"]

            expected = [existing.with_name("Song (2).mp3")] if dirty else []
            check("both pipeline runs succeed", preview_rc == apply_rc == 0)
            check("preview and apply agree about identical files",
                  preview_targets == applied_targets == expected,
                  str((preview_targets, applied_targets, dirty)))
            check("the identical old target survives", existing.read_bytes() == b"original")
            if dirty:
                check("the cleaned copy is placed", expected[0].read_bytes() == b"cleaned")


def test_all_copy_mode_cleans_only_the_copies() -> None:
    """Copy mode leaves source names and tags alone; the copies are cleaned."""
    from sortiton import output as out, tasks
    from sortiton.tasks import rename, sort, tags as tag_tasks

    def probe(paths, **_kwargs):
        return [{"artist": "OldArtist", "album_artist": "", "album": "Album",
                 "title": "Song", "genre": "", "track": "", "disc": "", "year": ""}
                for _ in paths]

    written: list[tuple[Path, dict]] = []

    def write(path, diff):
        written.append((Path(path), dict(diff)))
        return True

    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        source = Path(src)
        target = Path(dst)
        old = source / "old_name.mp3"
        old.write_bytes(b"original-bytes")
        args = SimpleNamespace(source=src, target=dst,
                               pattern="%artist% - %title%", move=False,
                               apply=True, backup=False)
        context = out.RunContext()
        with mock.patch.object(tag_tasks, "probe_many", side_effect=probe), \
                mock.patch.object(rename, "probe_many", side_effect=probe), \
                mock.patch.object(sort, "probe_many", side_effect=probe), \
                mock.patch.object(tag_tasks, "clean_artist",
                                  side_effect=lambda value, _rules:
                                  "NewArtist" if value == "OldArtist" else value), \
                mock.patch.object(tag_tasks, "write_tags", side_effect=write):
            report = context.execute(lambda: tasks.cmd_all(args))

        destination = target / "NewArtist" / "Album" / "NewArtist - Song.mp3"
        check("copy-mode all succeeds", report.returncode == 0, str(report.returncode))
        check("source keeps its name and content",
              old.is_file() and old.read_bytes() == b"original-bytes"
              and sorted(path.name for path in source.iterdir()) == ["old_name.mp3"],
              str(sorted(path.name for path in source.iterdir())))
        check("the cleaned copy is sorted into the target",
              destination.is_file(), str(destination))
        check("tags are written on the copy, never the source",
              written == [(destination, {"artist": "NewArtist"})], str(written))
        check("the run counts the cleaned copy",
              report.stats["all"]["tags_changed"] == 1, str(report.stats))


def test_stats_count_only_written_files() -> None:
    """A failed write counts as an error, not a change."""
    from sortiton import tasks

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        first = root / "one.mp3"
        second = root / "two.mp3"
        first.write_bytes(b"x")
        second.write_bytes(b"y")

        def fake_write(path, _updates):
            if path == second:
                raise OSError("disk full")
            return True

        # A trailing space makes the cleaned artist differ from the raw value,
        # so both files are included in the plan.
        tags = {"artist": "Old ", "album_artist": "", "album": "", "title": "T",
                "genre": ""}
        args = SimpleNamespace(folder=str(root), apply=True, backup=False)
        from sortiton.tasks import tags as tag_tasks

        with mock.patch.object(tag_tasks, "probe_many",
                               return_value=[dict(tags), dict(tags)]), \
                mock.patch.object(tag_tasks, "write_tags", fake_write):
            rc = tasks.cmd_tags(args)

    stats = current_stats("tags")
    check("the run reports the failed write", rc == 1, str(rc))
    check("only the written file counts as changed", stats.get("changed") == 1, str(stats))
    check("the failed file counts as an error", stats.get("errors") == 1, str(stats))


def test_tags_diff_and_diff_csv() -> None:
    """--diff groups changes; --diff-csv writes rows the fixes tool can read."""
    from sortiton import tasks
    from sortiton.features.fixes import parse

    with tempfile.TemporaryDirectory() as src:
        root = Path(src)
        first = root / "one.mp3"
        second = root / "two.mp3"
        first.write_bytes(b"one")
        second.write_bytes(b"two")
        csv_path = root / "changes.csv"
        tags = {"artist": "Artist ", "album_artist": "", "album": "", "title": "Title",
                "genre": "", "track": "", "disc": "", "year": ""}
        lines: list[str] = []
        args = SimpleNamespace(folder=src, apply=False, backup=False, diff=True,
                               diff_csv=str(csv_path))
        from sortiton.tasks import tags as tag_tasks

        with mock.patch.object(tag_tasks, "probe_many",
                               return_value=[dict(tags), dict(tags)]), \
                mock.patch.object(tag_tasks, "message",
                                  side_effect=lambda text="": lines.append(str(text))):
            rc = tasks.cmd_tags(args)

        text = "\n".join(lines)
        check("the diff run succeeds", rc == 0, str(rc))
        check("the diff has a heading", "Planned tag changes" in text, text)
        check("the diff groups by field", "  artist" in text, text)
        check("the diff counts both files", "(2)" in text, text)
        check("the diff names the file", "one.mp3" in text and "two.mp3" in text, text)
        check("the diff CSV is announced", "Diff CSV" in text, text)

        rows = parse.read_csv(csv_path.read_text(encoding="utf-8"))
        check("the CSV has two rows", len(rows) == 2, str(rows))
        # The fixes reader trims cells; the stripped current value still matches.
        check("the CSV rows are fixes-compatible",
              all(row.field == "artist" and row.old == "Artist"
                  and row.new == "Artist" for row in rows), str(rows))


def test_track_format_normalisation() -> None:
    """keep/number/padded only touch plain track and disc numbers."""
    from sortiton import tasks

    check("keep keeps the total",
          tasks._normalise_number("1/11", "keep") == "1/11")
    check("number drops the total",
          tasks._normalise_number("1/11", "number") == "1",
          tasks._normalise_number("1/11", "number"))
    check("number removes leading zeroes",
          tasks._normalise_number("07", "number") == "7",
          tasks._normalise_number("07", "number"))
    check("padded adds a leading zero",
          tasks._normalise_number("1/11", "padded") == "01",
          tasks._normalise_number("1/11", "padded"))
    check("padded leaves three digits alone",
          tasks._normalise_number("123", "padded") == "123")
    for value in ("", "A1", "1a", "1; 2", "-1"):
        check(f"{value!r} stays untouched",
              tasks._normalise_number(value, "padded") == value,
              tasks._normalise_number(value, "padded"))


def test_tags_apply_track_format() -> None:
    """The chosen mode reaches the tags diff written by cmd_tags."""
    from sortiton import tasks

    for mode, expected in (("number", ("7", "1")), ("padded", ("07", "01"))):
        with tempfile.TemporaryDirectory() as src:
            track = Path(src) / "track.mp3"
            track.write_bytes(b"audio-data")
            tags = {"artist": "Artist", "album_artist": "", "album": "Album",
                    "title": "Track", "genre": "", "track": "7/12", "disc": "1/2",
                    "year": ""}
            written: list[dict] = []
            args = SimpleNamespace(folder=src, apply=True, backup=False,
                                   track_format=mode)
            from sortiton.tasks import tags as tag_tasks

            with mock.patch.object(tag_tasks, "probe_many", return_value=[dict(tags)]), \
                    mock.patch.object(tag_tasks, "write_tags",
                                      side_effect=lambda _path, diff: written.append(dict(diff)) or True):
                rc = tasks.cmd_tags(args)

            check(f"{mode}: the run succeeds", rc == 0, str(rc))
            check(f"{mode}: the file is written", len(written) == 1, str(written))
            check(f"{mode}: the track is normalised",
                  written[0].get("track") == expected[0], str(written))
            check(f"{mode}: the disc is normalised",
                  written[0].get("disc") == expected[1], str(written))


def test_tags_preview_with_target_uses_copy_destination() -> None:
    """Tag preview reports the copy destination instead of the source path."""
    from sortiton import output as out, tasks
    from sortiton.tasks import tags as tag_tasks

    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        source = Path(src)
        target = Path(dst)
        track = source / "track.mp3"
        track.write_bytes(b"audio")
        tags = {"artist": "Artist ", "album_artist": "", "album": "Album",
                "title": "Track", "genre": "", "track": "", "disc": "", "year": ""}
        plans = []
        args = SimpleNamespace(folder=str(source), target=str(target),
                               apply=False, backup=False)
        context = out.RunContext(
            plan_sink=lambda event: plans.append((event.kind, event.data)))

        with mock.patch.object(tag_tasks, "probe_many", return_value=[dict(tags)]):
            rc = context.execute(lambda: tasks.cmd_tags(args)).returncode

        tag_plan = next(data for kind, data in plans if kind == "tags")
        check("tag preview succeeds", rc == 0, str(rc))
        check("tag preview uses target destination",
              Path(tag_plan["target"]) == target / "track.mp3")
        check("source tags stay untouched", track.read_bytes() == b"audio")


def test_tags_with_target_cleans_only_the_copy() -> None:
    """With a target the folder is copied there and only the copies are cleaned."""
    from sortiton import tasks

    tags = {"artist": "Artist ", "album_artist": "", "album": "Album",
            "title": "Track", "genre": ""}
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        track = Path(src) / "track.mp3"
        track.write_bytes(b"original")
        args = SimpleNamespace(folder=src, target=dst, apply=True, backup=False)

        def clean_file(path: Path, _diff: dict) -> bool:
            path.write_bytes(b"cleaned")
            return True

        from sortiton.tasks import tags as tag_tasks

        with mock.patch.object(tag_tasks, "probe_many", return_value=[dict(tags)]), \
                mock.patch.object(tag_tasks, "write_tags", side_effect=clean_file):
            rc = tasks.cmd_tags(args)
        check("tags with target returns 0", rc == 0, str(rc))
        check("the source keeps the original", track.read_bytes() == b"original")
        check("the copy holds the cleaned file",
              (Path(dst) / "track.mp3").read_bytes() == b"cleaned")
        check("no library folder is created", not (Path(dst) / "Artist").exists())


def test_tags_with_target_copies_every_file() -> None:
    """The whole folder is copied, not only the files with tag changes."""
    from sortiton import tasks

    tags = {"artist": "Artist", "album_artist": "", "album": "Album",
            "title": "Track", "genre": ""}
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        (Path(src) / "Sub").mkdir()
        clean = Path(src) / "clean.mp3"
        clean.write_bytes(b"clean")
        dirty = Path(src) / "Sub" / "dirty.mp3"
        dirty.write_bytes(b"dirty")
        args = SimpleNamespace(folder=src, target=dst, apply=True, backup=False)
        from sortiton.tasks import tags as tag_tasks

        with mock.patch.object(tag_tasks, "probe_many",
                               return_value=[dict(tags), dict(tags)]), \
                mock.patch.object(tag_tasks, "write_tags", lambda _path, _diff: True):
            rc = tasks.cmd_tags(args)
        check("tags with target returns 0", rc == 0, str(rc))
        check("the clean file is copied too", (Path(dst) / "clean.mp3").exists())
        check("the folder structure is kept",
              (Path(dst) / "Sub" / "dirty.mp3").exists())


def test_tags_target_never_overwrites_an_existing_copy() -> None:
    """A second run keeps the first copy and adds a numbered one."""
    from sortiton import tasks

    tags = {"artist": "Artist ", "album_artist": "", "album": "Album",
            "title": "Track", "genre": ""}
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        track = Path(src) / "track.mp3"
        track.write_bytes(b"audio-data")
        existing = Path(dst) / "track.mp3"
        existing.write_bytes(b"older-copy")
        args = SimpleNamespace(folder=src, target=dst, apply=True, backup=False)
        from sortiton.tasks import tags as tag_tasks

        with mock.patch.object(tag_tasks, "probe_many", return_value=[dict(tags)]), \
                mock.patch.object(tag_tasks, "write_tags", lambda _path, _diff: True):
            rc = tasks.cmd_tags(args)
        check("tags with an existing copy returns 0", rc == 0, str(rc))
        check("the old copy is preserved", existing.read_bytes() == b"older-copy")
        check("the new copy gets a free name",
              (Path(dst) / "track (2).mp3").read_bytes() == b"audio-data")


def test_tags_with_target_and_backup_keeps_every_copy() -> None:
    """Backing up a target run must not collide on equal file names.

    The plan holds the *copies*; backing them up relative to the untouched
    source flattened ``a/track.mp3`` and ``b/track.mp3`` to the same name, the
    second copy failed and the whole run aborted with rc 2.
    """
    from sortiton import config, tasks
    from sortiton.tasks import tags as tag_tasks

    tags = {"artist": "Artist ", "album_artist": "", "album": "Album",
            "title": "Track", "genre": ""}
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst, \
            tempfile.TemporaryDirectory() as backups:
        for folder in ("a", "b"):
            (Path(src) / folder).mkdir()
            (Path(src) / folder / "track.mp3").write_bytes(folder.encode())
        args = SimpleNamespace(folder=src, target=dst, apply=True, backup=True)
        paths = replace(config.current_paths(), backup_dir=Path(backups))

        with config.use_paths(paths), \
                mock.patch.object(tag_tasks, "probe_many",
                                  return_value=[dict(tags), dict(tags)]), \
                mock.patch.object(tag_tasks, "write_tags", lambda _path, _diff: True):
            rc = tasks.cmd_tags(args)

        check("the run succeeds", rc == 0, str(rc))
        folders = [path for path in Path(backups).glob("backup_*") if path.is_dir()]
        check("a backup folder was created", len(folders) == 1, str(folders))
        copies = sorted(path.relative_to(folders[0]).as_posix()
                        for path in folders[0].rglob("*.mp3"))
        check("both copies are in the backup",
              copies == ["a/track.mp3", "b/track.mp3"], str(copies))


def test_copy_preview_plans_free_target_paths() -> None:
    """Preview copy mappings use the same collisions as execution."""
    from sortiton.tasks.common import _copy_tree
    from sortiton.cancel import NO_CANCEL

    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        source = Path(src)
        target = Path(dst)
        first = source / "track.mp3"
        second = source / "Sub" / "track.mp3"
        second.parent.mkdir()
        first.write_bytes(b"one")
        second.write_bytes(b"two")
        (target / "track.mp3").write_bytes(b"old")

        mapping, errors = _copy_tree([first, second], source, target,
                                     False, NO_CANCEL)

        check("preview has no copy errors", errors == 0)
        check("existing target stays untouched",
              (target / "track.mp3").read_bytes() == b"old")
        check("the first copy gets a free name",
              mapping[first] == target / "track (2).mp3")
        check("the second copy keeps folder structure",
              mapping[second] == target / "Sub" / "track.mp3")


def test_rename_preview_with_target_does_not_report_unchanged_copy() -> None:
    """An already matching copied name is not reported as a rename."""
    from sortiton import output as out, tasks
    from sortiton.tasks import rename

    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        source = Path(src)
        target = Path(dst)
        track = source / "Artist - Song.mp3"
        track.write_bytes(b"audio")
        tags = {"artist": "Artist", "album_artist": "", "album": "Album",
                "title": "Song", "genre": "", "track": "", "disc": "", "year": ""}
        plans = []
        args = SimpleNamespace(folder=str(source), target=str(target),
                               pattern="%artist% - %title%", apply=False)
        context = out.RunContext(
            plan_sink=lambda event: plans.append((event.kind, event.data)))

        with mock.patch.object(rename, "probe_many", return_value=[dict(tags)]):
            rc = context.execute(lambda: tasks.cmd_rename(args)).returncode

        check("unchanged rename preview succeeds", rc == 0, str(rc))
        check("no rename plan is emitted",
              not [event for event in plans if event[0] == "rename"], str(plans))


def test_rename_preview_with_target_uses_copy_destination() -> None:
    """Rename preview reports the planned copy destination, not the source."""
    from sortiton import output as out, tasks
    from sortiton.tasks import rename

    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        source = Path(src)
        target = Path(dst)
        old = source / "old.mp3"
        old.write_bytes(b"audio")
        tags = {"artist": "Artist", "album_artist": "", "album": "Album",
                "title": "Song", "genre": "", "track": "", "disc": "", "year": ""}
        plans = []
        args = SimpleNamespace(folder=str(source), target=str(target),
                               pattern="%artist% - %title%", apply=False)
        context = out.RunContext(
            plan_sink=lambda event: plans.append((event.kind, event.data)))

        with mock.patch.object(rename, "probe_many", return_value=[dict(tags)]):
            rc = context.execute(lambda: tasks.cmd_rename(args)).returncode

        rename_plan = next(data for kind, data in plans if kind == "rename")
        check("rename preview succeeds", rc == 0, str(rc))
        check("rename preview uses target destination",
              Path(rename_plan["target"]) == target / "Artist - Song.mp3")
        check("source remains unchanged", old.exists())


def test_rename_with_target_renames_only_the_copy() -> None:
    """With a target the folder is copied there and only the copies are renamed."""
    from sortiton import tasks

    tags = {"artist": "Artist", "album_artist": "", "album": "Album",
            "title": "Song", "genre": ""}
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        track = Path(src) / "old.mp3"
        track.write_bytes(b"audio-data")
        args = SimpleNamespace(folder=src, target=dst, pattern="%artist% - %title%",
                               apply=True)
        from sortiton.tasks import rename

        with mock.patch.object(rename, "probe_many", return_value=[dict(tags)]):
            rc = tasks.cmd_rename(args)
        check("rename with target returns 0", rc == 0, str(rc))
        check("the copy is renamed", (Path(dst) / "Artist - Song.mp3").exists())
        check("the source keeps its name", track.exists())
        check("the source is not renamed",
              not (Path(src) / "Artist - Song.mp3").exists())
        check("no library folder is created", not (Path(dst) / "Artist").exists())


def test_rename_with_target_copies_every_file() -> None:
    """The whole folder is copied, not only the files that need a new name."""
    from sortiton import tasks

    tags = {"artist": "Artist", "album_artist": "", "album": "Album",
            "title": "Song", "genre": ""}
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        (Path(src) / "Sub").mkdir()
        already = Path(src) / "Artist - Song.mp3"
        already.write_bytes(b"already")
        other = Path(src) / "Sub" / "old.mp3"
        other.write_bytes(b"other")
        args = SimpleNamespace(folder=src, target=dst, pattern="%artist% - %title%",
                               apply=True)
        from sortiton.tasks import rename

        with mock.patch.object(rename, "probe_many",
                               return_value=[dict(tags), dict(tags)]):
            rc = tasks.cmd_rename(args)
        check("rename with target returns 0", rc == 0, str(rc))
        check("the already correct file is copied",
              (Path(dst) / "Artist - Song.mp3").exists())
        check("the folder structure is kept",
              (Path(dst) / "Sub" / "Artist - Song.mp3").exists())


def test_rename_does_not_replace_a_racing_destination() -> None:
    """A destination created after planning must survive the rename attempt."""
    from sortiton import fileops, tasks

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "old.mp3"
        target = root / "new.mp3"
        source.write_bytes(b"original")
        tags = {"artist": "Artist", "album_artist": "", "album": "",
                "title": "new", "genre": "", "track": "", "disc": "",
                "year": ""}

        def race_move(origin: Path, destination: Path) -> None:
            destination.write_bytes(b"foreign")
            fileops.move_no_clobber(origin, destination)

        args = SimpleNamespace(folder=str(root), pattern="%title%", apply=True)
        from sortiton.tasks import common, rename

        with mock.patch.object(rename, "probe_many", return_value=[tags]), \
                mock.patch.object(common, "move_no_clobber", side_effect=race_move):
            rc = tasks.cmd_rename(args)

        check("the colliding rename reports failure", rc == 1, str(rc))
        check("the racing destination is preserved",
              target.read_bytes() == b"foreign")
        check("the original file is preserved", source.read_bytes() == b"original")


def test_sort_worker_stops_before_the_next_file_after_cancel() -> None:
    """A worker checks for cancellation immediately before each file operation."""
    from sortiton import fileops, tasks
    from sortiton.cancel import CancelToken

    with tempfile.TemporaryDirectory() as source_dir, \
            tempfile.TemporaryDirectory() as target_dir:
        source = Path(source_dir)
        first = source / "a.mp3"
        second = source / "b.mp3"
        first.write_bytes(b"a")
        second.write_bytes(b"b")
        cancel = CancelToken()
        tag_rows = [
            {"artist": "Artist", "album_artist": "", "album": "",
             "title": "a", "genre": "", "track": "", "disc": "", "year": ""},
            {"artist": "Artist", "album_artist": "", "album": "",
             "title": "b", "genre": "", "track": "", "disc": "", "year": ""},
        ]
        moved = []

        def cancel_after_move(origin: Path, destination: Path) -> None:
            fileops.move_no_clobber(origin, destination)
            moved.append(origin)
            cancel.cancel()

        args = SimpleNamespace(source=source_dir, target=target_dir,
                               pattern="%title%", move=True, apply=True,
                               cancel=cancel)
        from sortiton.tasks import common, sort

        with mock.patch.object(sort, "COPY_WORKERS", 1), \
                mock.patch.object(sort, "probe_many", return_value=tag_rows), \
                mock.patch.object(common, "move_no_clobber",
                                  side_effect=cancel_after_move):
            rc = tasks.cmd_sort(args)

        check("sort returns the cancellation code", rc == 130, str(rc))
        check("only one worker operation started", len(moved) == 1, str(moved))
        check("the other source remains", (first.exists() != second.exists()))


def test_tags_workers_stop_even_when_completion_observer_is_delayed() -> None:
    """Tag workers check cancellation independently of main-thread result handling."""
    from sortiton import tasks
    from sortiton.cancel import CancelToken

    with tempfile.TemporaryDirectory() as folder:
        sources = [Path(folder) / f"{name}.mp3" for name in ("a", "b", "c")]
        for path in sources:
            path.write_bytes(b"audio")
        tags = {"artist": "Artist ", "album_artist": "", "album": "",
                "title": "Song", "genre": ""}
        cancel = CancelToken()
        written = []

        def write_and_cancel(path, _diff):
            written.append(path)
            cancel.cancel()
            return True

        def delayed_observer(pool, function, items, limit=None):
            """Collect every result before the first one is handed to the caller."""
            real = output.bounded_submit(pool, function, items,
                                         limit or output.MAX_PENDING_JOBS)

            class _Delayed:
                def __iter__(self):
                    return iter(list(real))

                def cancel(self):
                    real.cancel()

            return _Delayed()

        args = SimpleNamespace(folder=folder, apply=True, backup=False, cancel=cancel)
        from sortiton import journal, output
        from sortiton.tasks import tags as tag_tasks

        with mock.patch.object(tag_tasks, "WRITE_WORKERS", 1), \
                mock.patch.object(tag_tasks, "probe_many",
                                  return_value=[dict(tags) for _path in sources]), \
                mock.patch.object(tag_tasks, "write_tags", side_effect=write_and_cancel), \
                mock.patch.object(tag_tasks, "bounded_submit", side_effect=delayed_observer), \
                mock.patch.object(journal, "record_failure") as failure:
            rc = tasks.cmd_tags(args)

        check("tag cancellation returns 130", rc == 130, str(rc))
        check("only the in-flight tag write completes", written == sources[:1], str(written))
        check("cancellation is not journaled as a file error", not failure.called)


def test_placement_cancellation_stops_queued_moves() -> None:
    """Do not start queued moves after cancellation."""
    from sortiton import tasks
    from sortiton.cancel import CancelToken, Cancelled

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        sources = [root / f"source-{index}.mp3" for index in range(3)]
        destinations = [root / "target" / source.name for source in sources]
        cancel = CancelToken()
        moved: list[Path] = []

        def cancel_after_first(source: Path, _destination: Path) -> None:
            moved.append(source)
            cancel.cancel()

        from sortiton import journal
        from sortiton.tasks import sort

        with mock.patch.object(sort, "COPY_WORKERS", 1), \
                mock.patch.object(sort, "_no_clobber_move", cancel_after_first), \
                mock.patch.object(journal, "record_move"):
            try:
                tasks._place_files(list(zip(sources, destinations)), root / "target",
                                   move=True, apply=True, cancel=cancel)
            except Cancelled:
                was_cancelled = True
            else:
                was_cancelled = False

    check("placement propagates cancellation", was_cancelled)
    check("only the in-flight move completes", moved == sources[:1], str(moved))


def test_scan_counts_files_and_can_be_cancelled() -> None:
    """``scan`` counts files, reports a missing folder and can be cancelled."""
    from sortiton.cancel import CancelToken
    from sortiton.tasks import cmd_scan

    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "track.mp3").write_bytes(b"\x00" * 64)
        rc = cmd_scan(SimpleNamespace(folder=tmp))
        check("scan runs", rc == 0)
        check("scan counts files", current_stats("scan").get("files") == 1,
              str(current_stats("scan")))
        check("scan of a missing folder fails",
              cmd_scan(SimpleNamespace(folder=str(Path(tmp) / "nope"))) == 2)

        token = CancelToken()
        token.cancel()
        rc = cmd_scan(SimpleNamespace(folder=tmp, cancel=token))
        check("a cancelled scan returns 130", rc == 130, str(rc))


def test_backup_deduplicates_paths_that_resolve_to_the_same_file() -> None:
    """Back up a CSV file only once even when multiple rows refer to it."""
    from sortiton.backup import backup_files

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "song.mp3"
        source.write_bytes(b"audio")
        alias = root / "unused" / ".." / "song.mp3"
        folder = backup_files(root, [source, alias, source])
        copies = list(folder.rglob("song.mp3")) if folder is not None else []

    check("backup succeeds with duplicate inputs", folder is not None, str(folder))
    check("the source is present exactly once", len(copies) == 1, str(copies))


def test_incomplete_backup_stops_before_writing() -> None:
    """A backup that could not copy every file does not provide protection."""
    from sortiton.backup import backup_files

    with tempfile.TemporaryDirectory() as tmp:
        missing = Path(tmp) / "gone.mp3"
        folder = backup_files(Path(tmp), [missing])
    check("an incomplete backup returns no folder", folder is None, str(folder))


def test_backup_retention_does_not_let_incomplete_evict_complete() -> None:
    """An incomplete backup must not displace the last usable one."""
    from sortiton.backup import backup_files, prune_backups

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "music"
        root.mkdir()
        source = root / "song.mp3"
        source.write_bytes(b"music")
        backups = Path(tmp) / "backups"
        backups.mkdir()

        paths = replace(config.current_paths(), backup_dir=backups)
        with config.use_paths(paths):
            complete = backup_files(root, [source])
            check("a complete backup was created", complete is not None)
            assert complete is not None
            check("the complete marker exists", (complete / ".complete").is_file())

            # Simulate a crash: a newer folder has an incomplete marker.
            incomplete = backups / "backup_2999-01-01_00-00-00"
            incomplete.mkdir()
            (incomplete / ".incomplete").write_text("incomplete\n", encoding="utf-8")

            prune_backups(keep=1)
            check("the complete backup survived", complete.is_dir())
            check("the incomplete folder left the backup namespace",
                  not incomplete.exists())
            check("the incomplete folder is kept as evidence",
                  (backups / "failed" / incomplete.name).is_dir())

            # A backup that fails during copying does not count either.
            failed = backup_files(root, [root / "missing.mp3"])
            check("a failed backup is not returned", failed is None)
            prune_backups(keep=1)
            check("the good backup still survived", complete.is_dir())


def test_all_pipeline_scans_and_probes_only_once(tmp_path: Path) -> None:
    """Tags, rename and sort share one scan/probe result in every mode."""
    from sortiton import output as out, tasks
    from sortiton.tasks import rename, sort, tags as tag_tasks

    source = tmp_path / "src"
    target = tmp_path / "dst"
    source.mkdir()
    (source / "old.mp3").write_bytes(b"audio")
    tags = {"artist": "Old ", "album_artist": "", "album": "Album",
            "title": "Song", "genre": "", "track": "", "disc": "", "year": ""}
    calls: list[list[Path]] = []

    def probe(paths, **_kwargs):
        calls.append([Path(path) for path in paths])
        return [dict(tags) for _ in paths]

    for apply in (False, True):
        calls.clear()
        args = SimpleNamespace(source=str(source), target=str(target),
                               pattern="%artist% - %title%", move=False,
                               apply=apply, backup=False)
        context = out.RunContext()
        with mock.patch.object(tag_tasks, "probe_many", side_effect=probe), \
                mock.patch.object(rename, "probe_many",
                                  side_effect=AssertionError("rename probed again")), \
                mock.patch.object(sort, "probe_many",
                                  side_effect=AssertionError("sort probed again")), \
                mock.patch.object(rename, "iter_audio",
                                  side_effect=AssertionError("rename walked again")), \
                mock.patch.object(sort, "iter_audio",
                                  side_effect=AssertionError("sort walked again")), \
                mock.patch.object(tag_tasks, "write_tags", return_value=True):
            report = context.execute(lambda: tasks.cmd_all(args))
        check(f"pipeline apply={apply} succeeds", report.returncode == 0,
              str(report.returncode))
        check(f"pipeline apply={apply} probes once", len(calls) == 1, str(calls))
    destination = target / "Old" / "Album" / "Old - Song.mp3"
    check("the copied file is sorted", destination.is_file(), str(destination))


def test_all_move_apply_uses_old_tags_when_tag_write_fails(tmp_path: Path) -> None:
    """A failed tag write must not feed unwritten tags to rename or sort."""
    from sortiton import output as out, tasks
    from sortiton.tasks import tags as tag_tasks

    source = tmp_path / "src"
    target = tmp_path / "dst"
    source.mkdir()
    track = source / "old.mp3"
    track.write_bytes(b"audio")
    tags = {"artist": "Old,Artist", "album_artist": "", "album": "Album",
            "title": "Song", "genre": "", "track": "", "disc": "", "year": ""}
    args = SimpleNamespace(source=str(source), target=str(target),
                           pattern="%artist% - %title%", move=True, apply=True,
                           backup=False)
    context = out.RunContext()
    with mock.patch.object(tag_tasks, "probe_many", return_value=[dict(tags)]), \
            mock.patch.object(tag_tasks, "write_tags",
                              side_effect=OSError("disk full")):
        report = context.execute(lambda: tasks.cmd_all(args))

    destination = target / "Old,Artist" / "Album" / "Old,Artist - Song.mp3"
    check("the failed tag write makes the run fail", report.returncode == 1,
          str(report.returncode))
    check("rename and sort use the unwritten old tags", destination.is_file(),
          str(sorted(path.relative_to(target) for path in target.rglob("*"))))
    check("the cleaned-tag folder was not used", not (target / "Old; Artist").exists())


def test_backup_cancellation_retires_the_incomplete_folder(tmp_path: Path) -> None:
    """A cancelled backup raises Cancelled and leaves no regular backup folder."""
    from sortiton.backup import backup_files
    from sortiton.cancel import Cancelled, CancelToken

    source = tmp_path / "music"
    source.mkdir()
    first = source / "one.mp3"
    second = source / "two.mp3"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    backups = tmp_path / "backups"
    token = CancelToken()
    paths = replace(config.current_paths(), backup_dir=backups)

    def copy_then_cancel(origin: Path, destination: Path) -> None:
        destination.write_bytes(origin.read_bytes())
        token.cancel()

    with config.use_paths(paths), \
            mock.patch("sortiton.backup.copy_new", side_effect=copy_then_cancel), \
            mock.patch("sortiton.output.message"):
        with pytest.raises(Cancelled):
            backup_files(source, [first, second], token)

    check("no incomplete folder stays in the backup namespace",
          not list(backups.glob("backup_*")), str(list(backups.glob("*"))))
    retired = list((backups / "failed").glob("backup_*"))
    check("the incomplete folder is retired for evidence", len(retired) == 1,
          str(retired))


def test_diff_csv_never_overwrites_an_existing_file() -> None:
    """An occupied --diff-csv target is a conflict; existing bytes stay intact."""
    from sortiton import tasks
    from sortiton.tasks import tags as tag_tasks

    with tempfile.TemporaryDirectory() as src:
        root = Path(src)
        (root / "one.mp3").write_bytes(b"one")
        csv_path = root / "changes.csv"
        original = b"keep these bytes\n"
        csv_path.write_bytes(original)
        tags = {"artist": "Artist ", "album_artist": "", "album": "", "title": "Title",
                "genre": "", "track": "", "disc": "", "year": ""}
        lines: list[str] = []
        args = SimpleNamespace(folder=src, apply=False, backup=False, diff=False,
                               diff_csv=str(csv_path))
        with mock.patch.object(tag_tasks, "probe_many", return_value=[dict(tags)]), \
                mock.patch.object(tag_tasks, "message",
                                  side_effect=lambda text="": lines.append(str(text))):
            rc = tasks.cmd_tags(args)
        check("an occupied target is a conflict", rc == 2, str(rc))
        check("the existing file is byte-identical", csv_path.read_bytes() == original)
        check("the conflict is reported", "ERROR" in "\n".join(lines), "\n".join(lines))

        fresh = root / "new.csv"
        args = SimpleNamespace(folder=src, apply=False, backup=False, diff=False,
                               diff_csv=str(fresh))
        with mock.patch.object(tag_tasks, "probe_many", return_value=[dict(tags)]):
            rc = tasks.cmd_tags(args)
        check("a new target is created", rc == 0 and fresh.is_file(), str(rc))


def test_sort_skips_symlinks_and_keeps_them_unchanged(tmp_path: Path) -> None:
    """A relative symlink is skipped explicitly and stays untouched; undo still works."""
    from sortiton import tasks
    from sortiton.tasks import sort as sort_tasks

    source = tmp_path / "source"
    source.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    real = outside / "real.mp3"
    real.write_bytes(b"history")
    link = source / "link.mp3"
    link.symlink_to(Path("..") / "outside" / "real.mp3")
    track = source / "track.mp3"
    track.write_bytes(b"track")

    target = tmp_path / "library"
    tags = {"artist": "Artist", "album_artist": "", "album": "Album",
            "title": "Title", "genre": "", "track": "", "disc": "", "year": ""}
    lines: list[str] = []
    args = SimpleNamespace(source=str(source), target=str(target),
                           pattern="%artist% - %title%", move=True, apply=True,
                           backup=False)
    with mock.patch.object(sort_tasks, "probe_many", return_value=[dict(tags)]) as probe, \
            mock.patch.object(sort_tasks, "message",
                              side_effect=lambda text="": lines.append(str(text))):
        rc = tasks.cmd_sort(args)

    check("the sort succeeds", rc == 0, str(rc))
    check("the symlink was not probed", probe.call_count == 1, str(probe.call_count))
    check("the symlink is still a symlink", link.is_symlink())
    check("the relative link text is unchanged",
          link.readlink() == Path("..") / "outside" / "real.mp3", str(link.readlink()))
    check("the link target still exists", real.read_bytes() == b"history")
    check("the regular file was moved", not track.exists())
    check("the skip is reported",
          any("link.mp3" in line and "SKIPPED" in line for line in lines),
          "\n".join(lines))


def test_prune_backups_protects_an_active_backup(tmp_path: Path) -> None:
    """An incomplete folder with a held lock is active and is never retired."""
    from sortiton import backup

    backups = tmp_path / "backups"
    backups.mkdir()
    active = backups / "backup_2026-01-01_00-00-00"
    active.mkdir()
    (active / ".incomplete").write_text("incomplete\n", encoding="utf-8")
    paths = replace(config.current_paths(), backup_dir=backups)
    with config.use_paths(paths):
        lock = backup._try_lock(active)
        check("the test can hold the backup lock", lock is not None)
        try:
            backup.prune_backups(keep=1)
            check("the active backup stays in the backup namespace", active.is_dir())
            check("the active backup is not moved to failed",
                  not (backups / "failed" / active.name).exists())
        finally:
            backup._unlock(lock)
        backup.prune_backups(keep=1)
        check("an orphaned incomplete backup is retired",
              not active.exists()
              and (backups / "failed" / active.name).is_dir())


def test_path_check_and_execution_use_the_exact_same_path(tmp_path: Path) -> None:
    """A trailing space is a real part of the folder name, not whitespace to strip."""
    from sortiton import tasks
    from sortiton.tasks import sort as sort_tasks

    spaced = tmp_path / "music "
    spaced.mkdir()
    plain = tmp_path / "music"
    plain.mkdir()
    (spaced / "spaced.mp3").write_bytes(b"one")
    (plain / "plain.mp3").write_bytes(b"two")
    target = tmp_path / "library"
    tags = {"artist": "A", "album_artist": "", "album": "", "title": "T",
            "genre": "", "track": "", "disc": "", "year": ""}
    lines: list[str] = []
    args = SimpleNamespace(source=str(spaced), target=str(target),
                           pattern="%artist% - %title%", move=False, apply=False,
                           backup=False)
    with mock.patch.object(sort_tasks, "probe_many", return_value=[dict(tags)]), \
            mock.patch.object(sort_tasks, "message",
                              side_effect=lambda text="": lines.append(str(text))):
        rc = tasks.cmd_sort(args)
    output_text = "\n".join(lines)
    check("the spaced folder is accepted", rc == 0, output_text)
    check("only the spaced folder is processed",
          "spaced.mp3" in output_text and "plain.mp3" not in output_text, output_text)

    missing_spaced = tmp_path / "missing "
    args = SimpleNamespace(source=str(missing_spaced), target=str(target),
                           pattern="%artist% - %title%", move=False, apply=False,
                           backup=False)
    with mock.patch.object(sort_tasks, "message"):
        rc = tasks.cmd_sort(args)
    check("a missing spaced path is not silently stripped", rc == 2, str(rc))

    plain_only = tmp_path / "plain-only"
    plain_only.mkdir()
    (plain_only / "a.mp3").write_bytes(b"x")
    args = SimpleNamespace(source=str(plain_only) + " ", target=str(target),
                           pattern="%artist% - %title%", move=False, apply=False,
                           backup=False)
    with mock.patch.object(sort_tasks, "probe_many"), \
            mock.patch.object(sort_tasks, "message"):
        rc = tasks.cmd_sort(args)
    check("an existing unstripped neighbour does not validate another path",
          rc == 2, str(rc))


def _rename_tags(title: str) -> dict:
    """Tag set for a rename test: only the title matters."""
    return {"artist": "Artist", "album_artist": "", "album": "", "title": title,
            "genre": "", "track": "", "disc": "", "year": ""}


def test_rename_preview_and_apply_use_the_same_ordered_plan(tmp_path: Path) -> None:
    """A -> C and B -> A: the preview shows the paths the run really uses.

    The regression: the preview numbered ``B`` because ``A`` was still on
    disk, while the run freed ``A`` in its first step and used it.  Preview
    and apply must agree, without an unnecessary number suffix.
    """
    from sortiton import output as out, tasks
    from sortiton.tasks import rename

    source = tmp_path / "music"
    source.mkdir()
    first = source / "A.mp3"
    second = source / "B.mp3"
    first.write_bytes(b"first")
    second.write_bytes(b"second")

    plans: list[tuple[str, dict]] = []
    args = SimpleNamespace(folder=str(source), pattern="%title%", apply=False)
    context = out.RunContext(plan_sink=lambda event: plans.append((event.kind, event.data)))
    with mock.patch.object(rename, "probe_many",
                           return_value=[_rename_tags("C"), _rename_tags("A")]):
        rc = context.execute(lambda: tasks.cmd_rename(args)).returncode
    check("the preview succeeds", rc == 0, str(rc))
    preview = [(Path(data["source"]).name, Path(data["target"]).name)
               for kind, data in plans if kind == "rename"]
    check("the preview plans both steps in order",
          preview == [("A.mp3", "C.mp3"), ("B.mp3", "A.mp3")], str(preview))

    args = SimpleNamespace(folder=str(source), pattern="%title%", apply=True)
    with mock.patch.object(rename, "probe_many",
                           return_value=[_rename_tags("C"), _rename_tags("A")]):
        rc = tasks.cmd_rename(args)
    check("the run succeeds", rc == 0, str(rc))
    check("the run used the previewed paths",
          (source / "C.mp3").read_bytes() == b"first"
          and (source / "A.mp3").read_bytes() == b"second",
          str(sorted(path.name for path in source.iterdir())))
    check("no number suffix was needed",
          not list(source.glob("* (2).mp3")), str(sorted(source.iterdir())))


def test_rename_plan_never_overwrites_a_shared_target(tmp_path: Path) -> None:
    """Two files that want the same name get reproducible, distinct targets."""
    from sortiton import tasks
    from sortiton.tasks import rename

    source = tmp_path / "music"
    source.mkdir()
    (source / "one.mp3").write_bytes(b"one")
    (source / "two.mp3").write_bytes(b"two")

    args = SimpleNamespace(folder=str(source), pattern="%title%", apply=True)
    with mock.patch.object(rename, "probe_many",
                           return_value=[_rename_tags("Same"), _rename_tags("Same")]):
        rc = tasks.cmd_rename(args)
    check("the run succeeds", rc == 0, str(rc))
    names = sorted(path.name for path in source.iterdir())
    check("both files survive with distinct names",
          names == ["Same (2).mp3", "Same.mp3"], str(names))
    check("no file was overwritten",
          sorted(path.read_bytes() for path in source.iterdir()) == [b"one", b"two"],
          str(names))


def test_rename_refuses_a_confirmed_plan_whose_file_changed(tmp_path: Path) -> None:
    """A file edited after the preview is not renamed under the old plan."""
    from sortiton import tasks
    from sortiton.tasks import rename

    source = tmp_path / "music"
    source.mkdir()
    track = source / "old.mp3"
    track.write_bytes(b"original")

    args = SimpleNamespace(folder=str(source), pattern="%title%", apply=False)
    with mock.patch.object(rename, "probe_many", return_value=[_rename_tags("new")]):
        check("the preview succeeds", tasks.cmd_rename(args) == 0)

    # The GUI hands the confirmed plan back; the file changed in between, so
    # the recorded state no longer matches and the run must refuse.
    plan = [{"source": str(track), "target": str(source / "new.mp3"),
             "expected": {"size": 8, "mtime_ns": 1, "ino": 1}}]
    track.write_bytes(b"changed-content")
    args = SimpleNamespace(folder=str(source), pattern="%title%", apply=True,
                           plan=plan)
    rc = tasks.cmd_rename(args)
    check("the changed file is not renamed", track.exists(), str(rc))
    check("the run reports the stale plan", rc == 1, str(rc))
    check("no target was created", not (source / "new.mp3").exists())


def test_rename_executes_the_confirmed_plan_instead_of_replanning(tmp_path: Path) -> None:
    """The GUI's confirmed plan is executed as it is, not planned again."""
    from sortiton import tasks

    source = tmp_path / "music"
    source.mkdir()
    track = source / "old.mp3"
    track.write_bytes(b"original")
    stat = track.stat()
    plan = [{"source": str(track), "target": str(source / "chosen.mp3"),
             "expected": {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
                          "ino": stat.st_ino}}]

    args = SimpleNamespace(folder=str(source), pattern="%title%", apply=True,
                           plan=plan)
    rc = tasks.cmd_rename(args)
    check("the confirmed plan runs", rc == 0, str(rc))
    check("the confirmed target is used", (source / "chosen.mp3").exists())
    check("the source name is gone", not track.exists())


def test_rename_reports_a_target_that_appeared_during_the_run(tmp_path: Path) -> None:
    """A target created after planning is a conflict, not a silent rename."""
    from sortiton import tasks
    from sortiton.tasks import common, rename

    source = tmp_path / "music"
    source.mkdir()
    track = source / "old.mp3"
    track.write_bytes(b"original")
    target = source / "new.mp3"

    def race_move(origin: Path, destination: Path) -> None:
        destination.write_bytes(b"foreign")
        common.move_no_clobber(origin, destination)

    args = SimpleNamespace(folder=str(source), pattern="%title%", apply=True)
    with mock.patch.object(rename, "probe_many", return_value=[_rename_tags("new")]), \
            mock.patch.object(rename, "_no_clobber_move", side_effect=race_move):
        rc = tasks.cmd_rename(args)
    check("the conflict is reported", rc == 1, str(rc))
    check("the foreign file is preserved", target.read_bytes() == b"foreign")
    check("the source is preserved", track.read_bytes() == b"original")


def test_failed_backup_after_copies_reports_the_partial_effect(tmp_path: Path) -> None:
    """A backup that fails after the copies exist must not look like a refusal.

    The regression: ``tags --apply --backup`` copied the files first and then
    aborted with "the backup is not complete" - the target folder already held
    the copies, but nothing said so.
    """
    from sortiton import tasks
    from sortiton.tasks import common, tags as tag_tasks

    source = tmp_path / "music"
    target = tmp_path / "library"
    source.mkdir()
    target.mkdir()
    (source / "track.mp3").write_bytes(b"audio")
    tags = {"artist": "Artist ", "album_artist": "", "album": "",
            "title": "Song", "genre": ""}
    lines: list[str] = []

    args = SimpleNamespace(folder=str(source), target=str(target), apply=True,
                           backup=True)
    with mock.patch.object(tag_tasks, "probe_many", return_value=[dict(tags)]), \
            mock.patch.object(tag_tasks, "backup_files", return_value=None), \
            mock.patch.object(common, "message",
                              side_effect=lambda text="": lines.append(text)):
        rc = tasks.cmd_tags(args)

    check("the run stops with an input error", rc == 2, str(rc))
    check("the copy really exists", (target / "track.mp3").is_file())
    check("the partial effect is named",
          any("track.mp3" in line or "library" in line for line in lines), str(lines))
    check("the message is not just the bare abort",
          any("already" in line or "bereits" in line for line in lines), str(lines))


def test_sort_backup_failure_reports_the_placed_files(tmp_path: Path) -> None:
    """``all`` in copy mode: a failed tag backup keeps the placed copies visible."""
    from sortiton import tasks
    from sortiton.tasks import common, sort

    source = tmp_path / "music"
    target = tmp_path / "library"
    source.mkdir()
    target.mkdir()
    (source / "track.mp3").write_bytes(b"audio")
    tags = {"artist": "Artist", "album_artist": "", "album": "Album",
            "title": "Song", "genre": "", "track": "", "disc": "", "year": ""}
    state = {"files": [source / "track.mp3"], "tags": {}, "paths": {},
             "tag_diffs": {}, "original_tags": {}, "current": {},
             "unreadable": []}
    state["tags"][source / "track.mp3"] = dict(tags)
    state["original_tags"][source / "track.mp3"] = dict(tags)
    state["tag_diffs"][source / "track.mp3"] = ({"artist": "Artist"},
                                                {"artist": "Artist"})
    lines: list[str] = []

    args = SimpleNamespace(source=str(source), target=str(target),
                           pattern="%artist% - %title%", move=False, apply=True,
                           backup=True, pipeline_state=state)
    with mock.patch.object(sort, "probe_many", return_value=[dict(tags)]), \
            mock.patch.object(sort, "backup_files", return_value=None), \
            mock.patch.object(common, "message",
                              side_effect=lambda text="": lines.append(text)):
        rc = tasks.cmd_sort(args)

    placed = target / "Artist" / "Album" / "Artist - Song.mp3"
    check("the run stops with an input error", rc == 2, str(rc))
    check("the copy was placed before the backup failed", placed.is_file())
    check("the partial effect is reported",
          any("already" in line or "bereits" in line for line in lines), str(lines))
    check("the counters name the placed file",
          current_stats("sort").get("changed") == 1, str(current_stats("sort")))
