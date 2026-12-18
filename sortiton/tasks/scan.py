"""The ``scan`` command: count files, albums and artists."""

from __future__ import annotations

from pathlib import Path

from .. import i18n
from ..cancel import NO_CANCEL, Cancelled
from ..files import iter_audio
from ..output import message, progress, report_stats, require_run_context
from ..tags import probe_many
from .common import CmdArgs


def cmd_scan(args: CmdArgs) -> int:
    """Count files, albums and artists below ``args.folder``."""
    require_run_context()
    cancel = getattr(args, "cancel", NO_CANCEL)
    root = Path(args.folder).expanduser()
    if not root.is_dir():
        message(i18n.t("task.error.folder", path=root))
        return 2

    try:
        files: list[Path] = []
        skipped_links: list[Path] = []
        for path in iter_audio(root, skipped=skipped_links):
            cancel.check()
            files.append(path)
        total = len(files)
        for path in skipped_links:
            message(i18n.t("task.skip.symlink", name=path.name))
        unreadable: list[Path] = []
        tags_list = probe_many(files,
                               report=lambda i, name: progress(i, total, name),
                               cancel=cancel, unreadable=unreadable)
    except Cancelled:
        message(i18n.t("task.cancelled"))
        return 130

    albums: set[tuple[str, str]] = set()
    artists: set[str] = set()
    for tags in tags_list:
        artist = (tags["album_artist"] or tags["artist"]).strip()
        for part in artist.split(";"):
            part = part.strip()
            if part:
                artists.add(part.casefold())
        album = tags["album"].strip()
        if album:
            albums.add((artist.casefold(), album.casefold()))

    for path in unreadable:
        message(i18n.t("task.error.unreadable", name=path.name))
    report_stats("scan", files=total, albums=len(albums), artists=len(artists),
                 unreadable=len(unreadable))
    message(i18n.t("task.scan.done", files=total, albums=len(albums),
                   artists=len(artists)))
    return 0
