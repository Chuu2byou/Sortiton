"""Qt path field: drop rules, clear button, label link and path completion.

Runs headless with the offscreen platform plugin; skipped when PySide6 is not
installed.
"""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SORTITON_NO_WINDOW_STATE", "1")

pytest.importorskip("PySide6")

from PySide6.QtCore import QDir, QMimeData, QPoint, QPointF, QUrl, Qt  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDropEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QCompleter, QFileSystemModel, QLabel,
)

from sortiton.gui_qt.fields import PathEdit, link_label  # noqa: E402
from test_gui_qt import qt_app  # noqa: E402,F401  # pylint: disable=unused-import


_ENTER_POSITION = QPoint(5, 5)
_POSITION = QPointF(5, 5)


class _Drag:
    """One drag payload plus the events that carry it.

    The ``QMimeData`` has to outlive the events: Qt keeps a raw pointer to it,
    so a temporary would be collected while the event still reads it.
    """

    def __init__(self, urls: list[QUrl] | None = None,
                 text: str | None = None,
                 actions: Qt.DropAction = Qt.DropAction.CopyAction) -> None:
        self.mime = QMimeData()
        self.actions = actions
        if urls is not None:
            self.mime.setUrls(urls)
        if text is not None:
            self.mime.setText(text)

    def enter(self, field: PathEdit) -> QDragEnterEvent:
        """The drag entering the field."""
        event = QDragEnterEvent(_ENTER_POSITION, self.actions, self.mime,
                                Qt.MouseButton.LeftButton,
                                Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(field, event)
        return event

    def drop(self, field: PathEdit) -> QDropEvent:
        """The drag released over the field."""
        event = QDropEvent(_POSITION, self.actions, self.mime,
                           Qt.MouseButton.LeftButton,
                           Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(field, event)
        return event


def _drop(field: PathEdit, urls: list[QUrl] | None = None,
          text: str | None = None) -> tuple[bool, bool]:
    """Run a full drag onto ``field``; return (enter accepted, drop accepted).

    Qt only routes ``DragMove``/``Drop`` to the widget that accepted the
    preceding ``DragEnter``, so a bare ``QDropEvent`` never arrives.  The
    results are plain booleans: pytest would otherwise ``repr()`` the event
    while reporting a failure, which crashes inside Qt.
    """
    drag = _Drag(urls, text)
    entered = drag.enter(field).isAccepted()
    dropped = drag.drop(field).isAccepted()
    return entered, dropped


def test_folder_drop_fills_field_and_signals(qt_app, tmp_path) -> None:
    """One dropped folder lands in the field and fires pathDropped."""
    field = PathEdit("folder")
    dropped: list[str] = []
    field.pathDropped.connect(dropped.append)

    entered, accepted = _drop(field, urls=[QUrl.fromLocalFile(str(tmp_path))])

    assert entered
    assert accepted
    assert field.text() == str(tmp_path)
    assert dropped == [str(tmp_path)]


def test_folder_field_ignores_everything_else(qt_app, tmp_path) -> None:
    """Several addresses, files, remote URLs and text do not change the field."""
    folders = []
    for name in ("album", "second", "third"):
        folder = tmp_path / name
        folder.mkdir()
        folders.append(folder)
    track = tmp_path / "track.flac"
    track.write_text("x")
    field = PathEdit("folder")
    dropped: list[str] = []
    field.pathDropped.connect(dropped.append)

    three = [QUrl.fromLocalFile(str(folder)) for folder in folders]
    payloads = [
        {"urls": three},
        {"urls": [QUrl.fromLocalFile(str(track))]},
        {"urls": [QUrl("https://example.com/music")]},
        {"text": str(folders[0])},
    ]
    for payload in payloads:
        entered, accepted = _drop(field, **payload)
        assert not entered
        assert not accepted
        assert field.text() == ""
    assert dropped == []


def test_file_field_takes_files_not_folders(qt_app, tmp_path) -> None:
    """A file lands, a folder next to it is refused."""
    folder = tmp_path / "album"
    folder.mkdir()
    track = tmp_path / "track.flac"
    track.write_text("x")
    field = PathEdit("file")
    dropped: list[str] = []
    field.pathDropped.connect(dropped.append)

    entered, accepted = _drop(field, urls=[QUrl.fromLocalFile(str(track))])
    assert entered
    assert accepted
    assert field.text() == str(track)
    assert dropped == [str(track)]

    entered, accepted = _drop(field, urls=[QUrl.fromLocalFile(str(folder))])
    assert not entered
    assert not accepted
    assert field.text() == str(track)
    assert dropped == [str(track)]


def test_move_or_copy_drag_is_forced_to_copy(qt_app, tmp_path) -> None:
    """A file manager that proposes Move must not move the dropped folder."""
    field = PathEdit("folder")
    drag = _Drag(urls=[QUrl.fromLocalFile(str(tmp_path))],
                 actions=Qt.DropAction.MoveAction | Qt.DropAction.CopyAction)

    entered = drag.enter(field)
    assert entered.isAccepted()
    assert entered.dropAction() == Qt.DropAction.CopyAction

    dropped = drag.drop(field)
    assert dropped.isAccepted()
    assert dropped.dropAction() == Qt.DropAction.CopyAction
    assert field.text() == str(tmp_path)


def test_move_only_drag_is_refused(qt_app, tmp_path) -> None:
    """Without a Copy action the field refuses instead of moving the source."""
    field = PathEdit("folder")
    drag = _Drag(urls=[QUrl.fromLocalFile(str(tmp_path))],
                 actions=Qt.DropAction.MoveAction)

    assert not drag.enter(field).isAccepted()
    assert not drag.drop(field).isAccepted()
    assert field.text() == ""


def test_unknown_kind_is_refused(qt_app) -> None:
    """Only the two documented kinds exist; anything else fails loudly."""
    with pytest.raises(ValueError):
        PathEdit("playlist")


def test_clear_button_and_label_link(qt_app) -> None:
    """The field clears itself and a linked label names it for screen readers."""
    field = PathEdit()
    assert field.isClearButtonEnabled()
    label = QLabel("Source folder")
    link_label(label, field)
    assert label.buddy() is field
    assert field.accessibleName() == "Source folder"
    link_label(label, field, "source")
    assert field.accessibleName() == "source"


def test_completer_configuration(qt_app) -> None:
    """Both kinds complete through a popup on a filtered file system model."""
    expected = (QDir.Filter.Dirs | QDir.Filter.NoDotAndDotDot,
                QDir.Filter.Files | QDir.Filter.Dirs | QDir.Filter.NoDotAndDotDot)
    for kind, filters in zip(("folder", "file"), expected):
        field = PathEdit(kind)  # keep alive: the completer is owned by the field
        completer = field.completer()
        assert completer is not None
        assert completer.completionMode() == QCompleter.CompletionMode.PopupCompletion
        assert completer.caseSensitivity() == Qt.CaseSensitivity.CaseInsensitive
        assert not completer.wrapAround()
        model = completer.model()
        assert isinstance(model, QFileSystemModel)
        assert model.filter() == filters


def test_completer_suggests_the_one_subfolder(qt_app, tmp_path) -> None:
    """Typing the path prefix offers exactly the single subfolder."""
    parent = tmp_path / "library"
    parent.mkdir()
    (parent / "Ambient").mkdir()
    field = PathEdit("folder")
    model = field.completer().model()
    assert isinstance(model, QFileSystemModel)
    # QFileSystemModel fills lazily in its own thread: without fetchMore the row
    # count stays 0, and the answer arrives a few event loop passes later.
    index = model.index(str(parent))
    model.fetchMore(index)
    deadline = time.monotonic() + 10
    while model.rowCount(index) == 0 and time.monotonic() < deadline:
        qt_app.processEvents()
    if model.rowCount(index) != 1:
        pytest.skip("offscreen platform did not populate the file system model")

    QTest.keyClicks(field, f"{parent}/A")
    completer = field.completer()
    assert completer.completionPrefix() == f"{parent}/A"
    assert completer.completionCount() == 1
