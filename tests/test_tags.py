"""Tag reading and writing (``sortiton/tags.py``).

Expected values come from the export golden (``alle_tags.jsonl``), keeping the
tag reader and report in sync. Tests that need real audio files generate them
with ffmpeg and are skipped otherwise.
"""

from __future__ import annotations

import json
import unittest.mock as mock

import pytest

from _support import (
    _INFO_TO_RECORD,
    Path,
    _load_export_helper,
    check,
    importlib,
    shutil,
    tempfile,
)

FIXTURE = _load_export_helper().FIXTURE_DIR
FLAC_SAMPLE = FIXTURE / "Artist A" / "Album One" / "01 - Song One.flac"

#: One fixture for each format the reader must support.
SAMPLES = ("Artist A/Album One/01 - Song One.flac",
           "Sampler/01.mp3",
           "Artist B/Album Two/01 Song (Official Video).ogg",
           "Artist B/Album Two/02 - snake_case_title.opus",
           "Artist B/Album Two/03 - Same Song (2).m4a")


@pytest.mark.skipif(importlib.util.find_spec("mutagen") is None, reason="mutagen not installed")
def test_tag_reader() -> None:
    """``read_info`` reads all eight fields for every supported format."""
    from sortiton.tags import TAG_FIELDS, TrackInfo, read_info

    helper = _load_export_helper()
    golden_file = helper.GOLDEN_DIR / "base" / "alle_tags.jsonl"
    if not FIXTURE.is_dir() or not golden_file.is_file():
        pytest.skip("fixture or golden missing")

    records = {}
    for line in golden_file.read_text(encoding="utf-8").splitlines():
        if line:
            record = json.loads(line)
            records[record["path"]] = record

    for rel in SAMPLES:
        info = read_info(FIXTURE / rel)
        ext = Path(rel).suffix.lstrip(".")
        check(f"read_info reads {ext}", isinstance(info, TrackInfo) and not info.error,
              info.error)
        if info.error:
            continue
        wrong = {field: (info.joined(field, " | "), records[rel][_INFO_TO_RECORD[field]])
                 for field in TAG_FIELDS
                 if info.joined(field, " | ") != records[rel][_INFO_TO_RECORD[field]]}
        check(f"read_info fills all eight fields ({ext})", not wrong, str(wrong))


@pytest.mark.skipif(importlib.util.find_spec("mutagen") is None, reason="mutagen not installed")
def test_probe_tags_keeps_its_five_text_fields() -> None:
    """``probe_tags`` keeps the five text fields and the ``"; "`` separator.

    Expected values were recorded before the readers were unified. This test
    protects tags/rename/sort/scan. The additional ``track``, ``disc`` and
    ``year`` fields are allowed; they populate ``%track%``, ``%disc%`` and
    ``%year%``.
    """
    from sortiton.tags import probe_tags

    if not FIXTURE.is_dir():
        pytest.skip("export fixture missing")

    expected = {
        "Artist A/Album One/01 - Song One.flac":
            {"artist": "Artist A", "album_artist": "Artist A", "album": "Album One",
             "title": "Song One", "genre": "Rock"},
        "Sampler/01.mp3":
            {"artist": "Alpha", "album_artist": "", "album": "Sampler",
             "title": "Alpha One", "genre": "Pop"},
        "Artist E/Album Five/01 - Cherry.flac":
            {"artist": "Artist E", "album_artist": "Artist E", "album": "Album Five",
             "title": "Cherry", "genre": "J-Pop; Rock"},
        "Ünïcode/ぼ.flac":
            {"artist": "Unicode", "album_artist": "Unicode", "album": "Ünïcode Album",
             "title": "ぼ", "genre": "J-Pop"},
    }
    for rel, want in expected.items():
        got = probe_tags(FIXTURE / rel)
        core = {name: got.get(name) for name in want}
        check(f"probe_tags keeps the five fields ({Path(rel).name})", core == want,
              f"{core} != {want}")


def test_probe_tags_includes_track_disc_and_year() -> None:
    """All supported name placeholders receive values from tag reading.

    Both the single-file reader and the parallel batch reader used by rename
    and sort must provide the three additional fields.
    """
    from sortiton import tags as tag_reader

    info = tag_reader.TrackInfo(track=["07"], disc=["2"], year=["2024"])
    with mock.patch.object(tag_reader, "read_info", return_value=info):
        single = tag_reader.probe_tags(Path("song.mp3"))
        batch = tag_reader.probe_many([Path("song.mp3")])[0]

    for label, values in (("probe_tags", single), ("probe_many", batch)):
        check(f"{label}: track is available", values.get("track") == "07",
              f"{label}: {values}")
        check(f"{label}: disc is available", values.get("disc") == "2",
              f"{label}: {values}")
        check(f"{label}: year is available", values.get("year") == "2024",
              f"{label}: {values}")


def test_probe_many_keeps_unreadable_order_and_context() -> None:
    """The batch reader fills ``unreadable`` deterministically and keeps context."""
    import contextvars

    from sortiton import output, tags

    paths = [Path("a.mp3"), Path("b.mp3"), Path("c.mp3"), Path("d.mp3")]

    def fake_read(path: Path):
        if path.name == "a.mp3":
            return tags.TrackInfo(error=tags.UNREADABLE)
        if path.name == "b.mp3":
            raise OSError("kaputt")
        if path.name == "c.mp3":
            return tags.TrackInfo(error=tags.UNREADABLE)
        return tags.TrackInfo(title=["Song"])

    unreadable: list[Path] = []
    with mock.patch.object(tags, "read_info", side_effect=fake_read):
        values = tags.probe_many(paths, unreadable=unreadable)
    check("unreadable keeps the input order",
          unreadable == [paths[0], paths[1], paths[2]], str(unreadable))
    check("the readable file still returns its tags",
          values[3]["title"] == "Song" and values[0]["title"] == "",
          str(values))

    marker = contextvars.ContextVar("marker", default="missing")
    seen: list[str] = []

    def read_context(_path: Path):
        seen.append(marker.get())
        return tags.TrackInfo()

    context = output.RunContext(log_to_file=False)

    def action() -> int:
        marker.set("inherited")
        tags.probe_many([Path("song.mp3")])
        return 0

    with mock.patch.object(tags, "read_info", side_effect=read_context):
        context.execute(action)
    check("pool workers inherit the run context", seen == ["inherited"], str(seen))


@pytest.mark.skipif(importlib.util.find_spec("mutagen") is None, reason="mutagen not installed")
def test_title_is_not_split_at_semicolons() -> None:
    """Split only multi-value fields on ``;``, never a title."""
    from sortiton.tags import read_info, write_tags

    if not FLAC_SAMPLE.is_file():
        pytest.skip("export fixture missing")

    with tempfile.TemporaryDirectory() as tmp:
        song = Path(tmp) / "song.flac"
        shutil.copy2(FLAC_SAMPLE, song)

        check("a title with a semicolon is written", write_tags(song, {"title": "Intro;Outro"}))
        check("the title stays one value", read_info(song).title == ["Intro;Outro"],
              str(read_info(song).title))

        check("a multi-value artist is written", write_tags(song, {"artist": "A; B"}))
        check("the artist still splits into two values",
              read_info(song).artist == ["A", "B"], str(read_info(song).artist))


def test_writer_mappings_cover_every_tag_field() -> None:
    """Every writer mapping includes every field the fixes feature can write."""
    from sortiton import tags

    fields = set(tags.TAG_FIELDS)
    check("ID3 mapping is complete", fields <= set(tags._ID3_FRAMES))
    check("ASF mapping is complete", fields <= set(tags._ASF_KEYS))
    check("Vorbis mapping is complete", fields <= set(tags._VORBIS_KEYS))
    check("MP4 mapping is complete",
          fields <= set(tags._MP4_TEXT_KEYS) | set(tags._MP4_PAIR_KEYS))


def test_write_tags_reports_a_missing_writer() -> None:
    """``write_tags`` raises RuntimeError without mutagen or ffmpeg."""
    from sortiton import tags

    with tempfile.TemporaryDirectory() as tmp:
        song = Path(tmp) / "song.unknown"
        song.write_bytes(b"\x00" * 16)
        with mock.patch.object(tags, "_write_mutagen",
                               side_effect=RuntimeError("no mutagen")), \
                mock.patch.object(tags.subprocess, "run",
                                  side_effect=FileNotFoundError("ffmpeg")):
            with pytest.raises(RuntimeError):
                tags.write_tags(song, {"artist": "X"})


def test_mutagen_write_is_atomic_on_failure() -> None:
    """A failure while tagging leaves the original bytes untouched."""
    from sortiton import tags

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "song.mp3"
        original = b"original-bytes"
        path.write_bytes(original)

        def broken(temporary: Path, _updates: dict) -> None:
            temporary.write_bytes(b"half-written")
            raise RuntimeError("simulated save failure")

        with mock.patch.object(tags, "_write_mutagen_inplace", side_effect=broken):
            try:
                tags._write_mutagen(path, {"artist": "New"})
            except RuntimeError:
                pass
            else:
                raise AssertionError("the simulated failure was swallowed")

        check("the original is unchanged", path.read_bytes() == original)
        check("the temporary file was removed", not list(Path(tmp).glob(".sortiton-*")))


def test_mp4_pairs_rejects_invalid_numbers() -> None:
    """Malformed track/disc strings raise a clear ValueError, not raw int()."""
    from sortiton.tags import _mp4_pairs

    assert _mp4_pairs("3/12") == [(3, 12)]
    assert _mp4_pairs("3") == [(3, 0)]
    with pytest.raises(ValueError):
        _mp4_pairs("A1")
    with pytest.raises(ValueError):
        _mp4_pairs("3/abc")


def test_write_tags_wraps_any_writer_failure_in_runtime_error() -> None:
    """The documented contract is True or RuntimeError, never another error."""
    from sortiton import tags

    with tempfile.TemporaryDirectory() as tmp:
        song = Path(tmp) / "song.mp3"
        song.write_bytes(b"x")
        with mock.patch.object(tags, "_write_mutagen",
                               side_effect=RuntimeError("mutagen failed")), \
                mock.patch.object(tags, "_write_ffmpeg",
                                  side_effect=OSError("disk full")):
            with pytest.raises(RuntimeError):
                tags.write_tags(song, {"artist": "X"})


def test_ffprobe_command_has_double_dash_and_no_stdin() -> None:
    """A path starting with '-' is not an option; ffprobe cannot read stdin."""
    import subprocess

    from sortiton import tags

    calls = []

    def fake_run(command, **kwargs):
        calls.append((list(command), kwargs))
        return subprocess.CompletedProcess(
            command, 0, '{"streams": [], "format": {}}', "")

    with mock.patch.object(tags.subprocess, "run", side_effect=fake_run):
        tags._ffprobe_info(Path("-dash.mp3"))
    command, kwargs = calls[0]
    assert "--" in command
    assert command.index("--") < command.index("-dash.mp3")
    assert kwargs.get("stdin") is subprocess.DEVNULL


@pytest.mark.skipif(importlib.util.find_spec("mutagen") is None, reason="mutagen not installed")
def test_wav_tags_roundtrip_and_missing_value_is_not_success() -> None:
    """WAV tags are written through ID3, read back and verified."""
    import subprocess

    from sortiton import tags

    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "tone.wav"
        try:
            built = subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                 "sine=frequency=440:duration=0.2", "-ar", "8000", "-ac", "1",
                 str(wav)],
                capture_output=True, check=False)
        except OSError:
            pytest.skip("ffmpeg is missing")
        if built.returncode != 0 or not wav.is_file():
            pytest.skip("ffmpeg could not build a WAV")

        check("a WAV accepts title and disc", tags.write_tags(
            wav, {"title": "Titel", "disc": "2"}))
        info = tags.read_info(wav)
        check("the WAV title is readable", info.title == ["Titel"], str(info.title))
        check("the WAV disc is readable", info.disc == ["2"], str(info.disc))

        with mock.patch.object(tags, "_write_mutagen", return_value=True):
            with pytest.raises(RuntimeError):
                tags.write_tags(wav, {"title": "Nicht geschrieben"})


@pytest.mark.skipif(importlib.util.find_spec("mutagen") is None, reason="mutagen not installed")
def test_wav_without_ffprobe_is_readable_through_mutagen(tmp_path) -> None:
    """A WAV without ID3 tags is not unreadable just because ffprobe is missing."""
    from sortiton import tags
    from _support import _write_wav

    wav = tmp_path / "track.wav"
    _write_wav(wav)
    with mock.patch.object(tags.shutil, "which", return_value=None):
        info = tags.read_info(wav)
    check("the WAV is readable", not info.error, info.error)
    check("the WAV stream is read", info.codec == "WAVE", info.codec)


def test_mutagen_verifies_the_temporary_copy_before_replacing() -> None:
    """A failed read-back leaves the original bytes and no undo entry.

    The regression: the values were checked only after ``os.replace``, so a
    file could be changed while ``write_tags`` raised - and the caller then
    recorded no undo entry for the changed file.
    """
    from sortiton import tags

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "song.mp3"
        original = b"original-bytes"
        path.write_bytes(original)

        def writes_but_lies(temporary: Path, _updates: dict) -> None:
            temporary.write_bytes(b"changed-bytes")

        with mock.patch.object(tags, "_write_mutagen_inplace",
                               side_effect=writes_but_lies), \
                mock.patch.object(tags, "_verify_written",
                                  side_effect=RuntimeError("read-back failed")):
            with pytest.raises(RuntimeError):
                tags._write_mutagen(path, {"artist": "New"})

        check("the original bytes are unchanged", path.read_bytes() == original)
        check("no temporary file is left", not list(Path(tmp).glob(".sortiton-*")))


def test_ffmpeg_verifies_the_temporary_copy_before_replacing() -> None:
    """The ffmpeg fallback checks the remuxed copy before publishing it."""
    import subprocess

    from sortiton import tags

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "song.mp3"
        original = b"original-bytes"
        path.write_bytes(original)

        def fake_run(command, **_kwargs):
            Path(command[-1]).write_bytes(b"remuxed-bytes")
            return subprocess.CompletedProcess(command, 0, "", "")

        with mock.patch.object(tags.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(tags, "_verify_written",
                                  side_effect=RuntimeError("read-back failed")):
            with pytest.raises(RuntimeError):
                tags._write_ffmpeg(path, {"artist": "New"})

        check("the original bytes are unchanged", path.read_bytes() == original)
        check("no temporary file is left", not list(Path(tmp).glob(".sortiton-*")))


def test_write_tags_falls_back_when_mutagen_verification_fails() -> None:
    """A mutagen read-back failure falls back to ffmpeg instead of publishing."""
    from sortiton import tags

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "song.mp3"
        path.write_bytes(b"original-bytes")
        calls: list[str] = []

        def mutagen(path_arg: Path, _updates: dict) -> bool:
            calls.append("mutagen")
            raise RuntimeError("mutagen read-back failed")

        def ffmpeg(path_arg: Path, _updates: dict) -> bool:
            calls.append("ffmpeg")
            return True

        with mock.patch.object(tags, "_write_mutagen", side_effect=mutagen), \
                mock.patch.object(tags, "_write_ffmpeg", side_effect=ffmpeg), \
                mock.patch.object(tags, "_verify_written") as verify:
            check("the fallback reports success", tags.write_tags(path, {"artist": "X"}))
        check("both backends were tried", calls == ["mutagen", "ffmpeg"], str(calls))
        check("the published file is verified once", verify.call_count == 1,
              str(verify.call_count))


def test_ffmpeg_fallback_writes_stream_metadata_for_ogg() -> None:
    """Ogg/Opus keep Vorbis comments in the stream; the container form is ignored.

    The regression: the fallback wrote only ``-metadata``, so an Ogg file was
    reported as written while its tags stayed unchanged.
    """
    import subprocess

    from sortiton import tags

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "tone.ogg"
        try:
            built = subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                 "sine=frequency=440:duration=0.2", "-ar", "8000", "-ac", "1",
                 str(path)],
                capture_output=True, check=False)
        except OSError:
            pytest.skip("ffmpeg is missing")
        if built.returncode != 0 or not path.is_file():
            pytest.skip("ffmpeg could not build an Ogg file")

        # Existing tags are the interesting case: ffmpeg keeps the old
        # Vorbis comments when it only writes container metadata.
        check("the Ogg file starts with tags",
              tags.write_tags(path, {"artist": "Alt", "title": "Alt T"}))
        check("the Ogg file accepts new tags through ffmpeg",
              tags._write_ffmpeg(path, {"artist": "Fallback", "title": "Titel"}))
        info = tags.read_info(path)
        check("the artist is replaced", info.artist == ["Fallback"], str(info.artist))
        check("the title is replaced", info.title == ["Titel"], str(info.title))
