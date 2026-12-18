"""The custom rules editor for the Qt interface.

The window starts with the template when the file is empty, can reload the
file, insert the template again, hand the file to the system editor, and
protects unsaved changes.  The editor highlights the INI syntax and offers a
search bar.  Saving checks whether the file changed on disk in the meantime and
keeps the default-rules marker.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QUrl
from PySide6.QtGui import (
    QDesktopServices, QGuiApplication, QKeySequence, QShortcut, QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QVBoxLayout,
)

from .. import config, i18n, palette, rules
from ..fileops import atomic_write_text
from . import theme
from .rules_highlighter import RulesHighlighter


class RulesDialog(QDialog):
    """Editor window for ``my_rules.ini``."""

    def __init__(self, parent, prefill: str | None = None,
                 restored: bool = False) -> None:
        super().__init__(parent)
        self._window = parent
        self._path: Path = config.current_paths().rules_file
        self._disk_text = ""
        self._prefill = prefill
        self._restored = restored
        self.setWindowTitle(i18n.t("gui.rules.editor.title"))
        self._build()
        self._load()
        if prefill is not None and not restored:
            self._set_status(i18n.t("gui.rules.status.prefilled"),
                             self._colour("YELLOW"))

    # --- construction -----------------------------------------------------
    def _build(self) -> None:
        self._resize_for_screen()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px(20), theme.px(16),
                                  theme.px(20), theme.px(16))
        layout.setSpacing(theme.px(8))

        heading = QLabel(i18n.t("gui.rules.editor.heading"))
        heading.setObjectName("Section")
        layout.addWidget(heading)

        hint = QLabel(i18n.t("gui.rules.editor.hint", path=self._path))
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        search_row = QHBoxLayout()
        search_row.setSpacing(theme.px(8))
        self._search_field = QLineEdit()
        self._search_field.setPlaceholderText(i18n.t("gui.rules.search"))
        self._search_field.installEventFilter(self)
        self._search_field.textChanged.connect(self._search_changed)
        search_row.addWidget(self._search_field, 1)
        previous = QPushButton(i18n.t("gui.search.previous"))
        previous.setObjectName("Quiet")
        previous.clicked.connect(self._search_previous)
        search_row.addWidget(previous)
        following = QPushButton(i18n.t("gui.search.next"))
        following.setObjectName("Quiet")
        following.clicked.connect(self._search_next)
        search_row.addWidget(following)
        self._search_none = QLabel("")
        self._search_none.setObjectName("Faint")
        search_row.addWidget(self._search_none)
        layout.addLayout(search_row)

        self.editor = QPlainTextEdit()
        self.editor.setObjectName("Editor")
        self.editor.setFont(theme.app_fonts(QApplication.instance())["mono"])
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.editor.setTabStopDistance(theme.pxf(32))
        # Keep the wrapper: the editor's document owns the highlighter.
        self._highlighter = RulesHighlighter(self.editor, self._theme_name())
        layout.addWidget(self.editor, 1)

        self._status = QLabel("")
        self._status.setObjectName("Faint")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        buttons = QHBoxLayout()
        buttons.setSpacing(theme.px(8))
        buttons.addStretch(1)
        template = QPushButton(i18n.t("gui.button.insert_template"))
        template.setObjectName("Quiet")
        template.clicked.connect(self._insert_template)
        buttons.addWidget(template)
        reload = QPushButton(i18n.t("gui.button.reload"))
        reload.setObjectName("Quiet")
        reload.clicked.connect(self._reload)
        buttons.addWidget(reload)
        system = QPushButton(i18n.t("gui.button.system_editor"))
        system.setObjectName("Quiet")
        system.clicked.connect(self._open_system_editor)
        buttons.addWidget(system)
        cancel = QPushButton(i18n.t("gui.button.cancel"))
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = QPushButton(i18n.t("gui.button.save"))
        save.setObjectName("Primary")
        save.clicked.connect(self._save_rules)
        buttons.addWidget(save)
        layout.addLayout(buttons)

        QShortcut(QKeySequence.StandardKey.Save, self, self._save_rules)
        QShortcut(QKeySequence.StandardKey.Find, self, self._focus_search)

    def _resize_for_screen(self) -> None:
        screen = self._window.screen() or QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen is not None else None
        width = theme.px(1080)
        height = theme.px(780)
        if area is not None:
            width = min(width, max(area.width() - theme.px(48), theme.px(720)))
            height = min(height, max(area.height() - theme.px(80), theme.px(520)))
        self.resize(width, height)
        self.setMinimumSize(min(theme.px(760), width),
                            min(theme.px(520), height))

    # --- loading and state ------------------------------------------------
    def _load(self) -> None:
        disk = self._read_file()
        self._disk_text = disk or ""
        content = self._prefill if self._prefill is not None else (disk or "")
        generated = not content.strip() and self._prefill is None
        if generated:
            content = rules.rules_template()
            # The template is a starting point, not an unsaved user change.
            self._disk_text = content
        self.editor.setPlainText(content)

    def _read_file(self) -> str | None:
        """Current file content, or None when it is missing/unreadable."""
        try:
            return self._path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return None

    def _editor_dirty(self) -> bool:
        """True when the editor differs from the last loaded/saved content."""
        return (self.editor.toPlainText().rstrip()
                != self._disk_text.rstrip())

    def _set_editor_text(self, text: str) -> None:
        self.editor.setPlainText(text)

    def _set_status(self, text: str, colour: str | None = None) -> None:
        self._status.setText(text)
        self._status.setStyleSheet(
            f"color: {colour};" if colour is not None else "")

    def _colour(self, key: str) -> str:
        return palette.colours(self._theme_name())[key]

    def _theme_name(self) -> str:
        """The window's theme, or the resolved mode when there is none."""
        mode = getattr(self._window, "_theme", None)
        return mode if mode is not None else palette.resolve_theme()

    # --- search -----------------------------------------------------------
    def _focus_search(self) -> None:
        self._search_field.setFocus()
        self._search_field.selectAll()

    def _search(self, backward: bool = False) -> None:
        """Find the next hit, wrapping around at the document edge."""
        text = self._search_field.text()
        if not text:
            self._search_none.setText("")
            return
        found = self._find(text, backward)
        if not found:
            self.editor.moveCursor(QTextCursor.MoveOperation.End if backward
                                   else QTextCursor.MoveOperation.Start)
            found = self._find(text, backward)
        self._search_none.setText("" if found else i18n.t("gui.search.none"))

    def _search_previous(self) -> None:
        self._search(backward=True)

    def _search_next(self) -> None:
        self._search()

    def _search_changed(self, _text: str) -> None:
        self._search()

    def _find(self, text: str, backward: bool) -> bool:
        if backward:
            return self.editor.find(text, QTextDocument.FindFlag.FindBackward)
        return self.editor.find(text)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        """Shift+Enter searches backward; plain Enter keeps searching."""
        if (watched is self._search_field
                and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            self._search(backward=bool(
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            return True
        return super().eventFilter(watched, event)

    # --- actions ----------------------------------------------------------
    def _insert_template(self) -> None:
        if self.editor.toPlainText().strip() and not self._ask_yes_no(
                i18n.t("gui.rules.confirm_template.title"),
                i18n.t("gui.rules.confirm_template.text"),
                i18n.t("gui.button.replace"),
                i18n.t("gui.button.cancel")):
            return
        self._set_editor_text(rules.rules_template())
        self._set_status(i18n.t("gui.rules.status.template"))

    def _reload(self) -> None:
        disk = self._read_file()
        if disk is None:
            self._set_status(i18n.t("gui.rules.status.missing"),
                             self._colour("YELLOW"))
            return
        if self._editor_dirty() and not self._ask_yes_no(
                i18n.t("gui.rules.confirm_discard.title"),
                i18n.t("gui.rules.confirm_discard.text"),
                i18n.t("gui.button.discard"),
                i18n.t("gui.button.keep_editing")):
            return
        self._set_editor_text(disk)
        self._disk_text = disk
        self._set_status(i18n.t("gui.rules.status.reloaded"),
                         self._colour("GREEN"))

    def _save_rules(self) -> bool:
        content = self.editor.toPlainText().rstrip() + "\n"
        # Keep the version marker even when the user replaced every line: it
        # tells the loader that the defaults were already offered.
        if rules.DEFAULT_RULES_MARKER not in content:
            content = rules.DEFAULT_RULES_MARKER + "\n" + content

        disk = self._read_file()
        if disk is not None and disk != self._disk_text:
            choice = self._ask_conflict()
            if choice == "cancel":
                return False
            if choice == "reload":
                self._set_editor_text(disk)
                self._disk_text = disk
                self._set_status(i18n.t("gui.rules.status.reloaded"),
                                 self._colour("YELLOW"))
                return False

        try:
            atomic_write_text(self._path, content)
        except OSError as error:
            QMessageBox.critical(
                self, i18n.t("gui.dialog.save_failed.title"),
                i18n.t("gui.dialog.save_failed.text", error=error))
            return False
        self._disk_text = content
        # Show exactly what was written (the marker may have been added).
        if self.editor.toPlainText().rstrip() != content.rstrip():
            self._set_editor_text(content)

        warnings = rules.load_custom_rules()
        for warning in warnings:
            self._window._log_line(i18n.t("gui.log.rule_warning", text=warning))
        summary = rules.rules_summary()
        self._window._log_line(i18n.t(
            "gui.log.rules", prefix=i18n.t("gui.rules.prefix_saved"),
            summary=summary or i18n.t("gui.log.no_rules"),
            file=self._path.name))
        if warnings:
            self._set_status(
                i18n.t("gui.rules.status.saved_warnings", count=len(warnings)),
                self._colour("YELLOW"))
        else:
            self._set_status(
                i18n.t("gui.rules.status.saved",
                       summary=summary or i18n.t("gui.rules.status.none")),
                self._colour("GREEN"))
        self._window._refresh_preview_states()
        return True

    def _open_system_editor(self) -> None:
        if not self._save_rules():
            return
        if self._path.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._path)))

    # --- prompts ----------------------------------------------------------
    def _ask_yes_no(self, title: str, text: str, accept: str,
                    cancel: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(title)
        box.setText(text)
        yes = box.addButton(accept, QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton(cancel, QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def _ask_conflict(self) -> str:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(i18n.t("gui.rules.conflict.title"))
        box.setText(i18n.t("gui.rules.conflict.text"))
        reload = box.addButton(i18n.t("gui.button.reload"),
                               QMessageBox.ButtonRole.AcceptRole)
        overwrite = box.addButton(i18n.t("gui.button.overwrite"),
                                  QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton(i18n.t("gui.button.cancel"),
                               QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked is reload:
            return "reload"
        if clicked is overwrite:
            return "overwrite"
        return "cancel"

    # --- close ------------------------------------------------------------
    def reject(self) -> None:  # noqa: N802 (Qt naming)
        """Cancel, asking first when unsaved changes would be lost."""
        if self._editor_dirty() and not self._ask_yes_no(
                i18n.t("gui.rules.confirm_discard.title"),
                i18n.t("gui.rules.confirm_discard.text"),
                i18n.t("gui.button.discard"),
                i18n.t("gui.button.keep_editing")):
            return
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._editor_dirty() and not self._ask_yes_no(
                i18n.t("gui.rules.confirm_discard.title"),
                i18n.t("gui.rules.confirm_discard.text"),
                i18n.t("gui.button.discard"),
                i18n.t("gui.button.keep_editing")):
            event.ignore()
            return
        event.accept()


__all__ = ["RulesDialog"]
