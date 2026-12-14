"""Reusable path input field for the Qt interface.

``PathEdit`` is a ``QLineEdit`` for one folder or file path: it takes a single
matching address by drag & drop, completes typed paths from the file system
and has a clear button.  ``link_label`` ties a caption to such a field.
"""

from __future__ import annotations

from PySide6.QtCore import QDir, QFileInfo, QMimeData, QUrl, Qt, Signal
from PySide6.QtGui import (
    QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent,
)
from PySide6.QtWidgets import (
    QCompleter, QFileSystemModel, QLabel, QLineEdit, QWidget,
)

_KINDS = ("folder", "file")


class PathEdit(QLineEdit):
    """Path field: drops one local folder or file, completes paths, has a clear button.

    ``kind`` selects what a drop accepts - ``"folder"`` takes exactly one
    directory, ``"file"`` exactly one file.  Completion runs on a
    ``QFileSystemModel``, which fills itself in the background and does not
    understand tilde paths (``~``): only absolute paths suggest.
    """

    pathDropped = Signal(str)

    def __init__(self, kind: str = "folder", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        if kind not in _KINDS:
            raise ValueError(f"kind must be 'folder' or 'file', got {kind!r}")
        self._kind = kind
        self.setClearButtonEnabled(True)
        model = QFileSystemModel(self)
        model.setRootPath("")
        filters = QDir.Filter.Dirs | QDir.Filter.NoDotAndDotDot
        if kind == "file":
            filters |= QDir.Filter.Files
        model.setFilter(filters)
        completer = QCompleter(model, self)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setWrapAround(False)
        self.setCompleter(completer)

    # --- drag & drop -------------------------------------------------------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Accept only the one matching local address, ignore everything else."""
        if self._matching_url(event.mimeData()) is None:
            event.ignore()
        else:
            event.accept()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        """Keep the drop cursor only while the dragged address stays acceptable."""
        if self._matching_url(event.mimeData()) is None:
            event.ignore()
        else:
            event.accept()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        """Nothing to reset - the field keeps its text while a drag passes by."""
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        """Take the matching address into the field and report it."""
        url = self._matching_url(event.mimeData())
        if url is None:
            event.ignore()
            return
        event.accept()
        self.setText(url.toLocalFile())
        self.pathDropped.emit(url.toLocalFile())

    def _matching_url(self, mime: QMimeData) -> QUrl | None:
        """The single local address that matches the field's kind, or ``None``."""
        urls = mime.urls()
        if len(urls) != 1:
            return None
        url = urls[0]
        if not url.isLocalFile():
            return None
        info = QFileInfo(url.toLocalFile())
        if self._kind == "folder":
            return url if info.isDir() else None
        return url if info.isFile() else None


def link_label(label: QLabel, field: QWidget, name: str | None = None) -> None:
    """Make a mnemonic label point to ``field`` and name it for screen readers."""
    label.setBuddy(field)
    field.setAccessibleName(name or label.text())


__all__ = ["PathEdit", "link_label"]
