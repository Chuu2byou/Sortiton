"""Qt interface: window build, preview flow and theme wiring.

Runs headless with the offscreen platform plugin; skipped when PySide6 is not
installed.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SORTITON_NO_WINDOW_STATE", "1")

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sortiton import palette  # noqa: E402
from sortiton.gui_qt import theme  # noqa: E402


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    theme.apply(app, "light")
    yield app


#: Dialogs whose ``deleteLater()`` is still pending; see ``_rules_dialog``.
_PENDING_DELETE: list[tuple[object, object]] = []


@pytest.fixture
def window(qt_app, monkeypatch):
    from sortiton.gui_qt import window as window_module

    # The startup scan would read the real music folder of the machine.
    monkeypatch.setattr(window_module.MainWindow, "_refresh_folder_stats",
                        lambda self, page, manual=True: None)
    win = window_module.MainWindow()
    win.show()
    yield win
    win.close()
    win.deleteLater()


def run_and_wait(qt_app, window, page: str, execute: bool = False) -> None:
    """Start a run, wait for the worker and deliver its queued signals."""
    window._run_core(page, execute)
    assert window.runner._thread is not None
    window.runner._thread.join(timeout=30)
    qt_app.processEvents()
    qt_app.processEvents()


def test_style_sheet_uses_shared_palette() -> None:
    """Both themes come from sortiton.palette, not from a second copy."""
    light = theme.style_sheet("light")
    dark = theme.style_sheet("dark")
    assert palette.LIGHT["BACKGROUND"] in light
    assert palette.DARK["BACKGROUND"] in dark
    assert palette.LIGHT["ACCENT"] in light
    assert palette.DARK["ACCENT"] in dark


def test_scale_grows_for_large_desktops_only() -> None:
    """WQHD and 4K at 100 % get a modest extra scale; 1080p stays unchanged."""
    assert theme.scale_for_desktop(1920, 1080) == 1.0
    assert theme.scale_for_desktop(1366, 768) == 1.0
    wqhd = theme.scale_for_desktop(2560, 1440)
    uhd = theme.scale_for_desktop(3840, 2160)
    assert 1.0 < wqhd < uhd <= 1.35


def test_scale_environment_override(qt_app, monkeypatch) -> None:
    """SORTITON_QT_SCALE wins over the automatic desktop detection."""
    monkeypatch.setenv(theme.SCALE_VARIABLE, "1,5")
    assert theme.resolve_scale(qt_app) == 1.5
    monkeypatch.setenv(theme.SCALE_VARIABLE, "not a number")
    assert theme.resolve_scale(qt_app) >= 1.0


def test_apply_installs_scaled_fonts_and_metrics(qt_app) -> None:
    """The whole type scale and the controls follow the chosen UI scale."""
    try:
        theme.apply(qt_app, "light", scale=1.25)
        assert theme.ui_scale(qt_app) == 1.25
        assert qt_app.font().pointSizeF() == 14.0
        assert theme.font_sizes()["body"] == 14.0
        assert theme.control_height() == 45
        sheet = theme.style_sheet("light")
        assert "font-size: 15.0pt" in sheet  # section: 12 pt * 1.25
    finally:
        theme.apply(qt_app, "light")


def test_scaled_style_sheet_uses_scaled_metrics() -> None:
    """Radii and control bodies grow with the scale instead of staying fixed."""
    sheet = theme.style_sheet("light", scale=1.5)
    assert f"border-radius: {theme.px(theme.CONTROL_RADIUS, 1.5)}px" in sheet
    assert f"min-height: {theme.px(theme.CONTROL_HEIGHT, 1.5) - 2 * theme.px(4, 1.5) - 2}px" in sheet


def test_window_builds_all_core_pages(window) -> None:
    """One tab per core operation, each with source, target and buttons."""
    from sortiton.core_pages import CORE_PAGES

    assert list(window._pages) == [page.key for page in CORE_PAGES]
    for widgets in window._pages.values():
        assert widgets["source"].isEnabled()
    assert window._pages["tags"]["preview"].isEnabled()
    assert not window._pages["tags"]["execute"].isEnabled()


def test_initial_window_size_fits_the_available_screen(qt_app, window) -> None:
    """The computed start size never exceeds the usable desktop."""
    area = qt_app.primaryScreen().availableGeometry()
    size = window._initial_size()
    assert 0 < size.width() <= area.width()
    assert 0 < size.height() <= area.height()


def test_button_icons_leave_room_before_the_label(qt_app, window) -> None:
    """The button icon box includes a gap so labels do not touch the mark."""
    size = window._settings_button.iconSize()
    assert size.width() > size.height()


def test_preview_table_caps_long_content(qt_app, window) -> None:
    """Long preview values do not expand the table or window."""
    long_text = "very-long-song-name-" * 40
    rows = [("gui.field.title", long_text, long_text, "", (), 1)
            for _index in range(100)]
    before = window.size()
    window._fill_preview_table(rows)
    qt_app.processEvents()

    assert window._preview_table.height() <= window._preview_table.maximumHeight()
    area = qt_app.primaryScreen().availableGeometry()
    assert window.width() <= area.width()
    assert window.height() <= area.height()
    assert window.height() <= before.height()


def test_preview_fills_table_and_enables_write(qt_app, window, tmp_path) -> None:
    """A preview run reports its plan and unlocks the write button."""
    source = tmp_path / "music"
    source.mkdir()
    (source / "track.mp3").write_bytes(b"not audio")

    window._pages["tags"]["source"].setText(str(source))
    run_and_wait(qt_app, window, "tags")

    assert window._preview_summary.text()
    assert window._pages["tags"]["execute"].isEnabled()


def test_editing_inputs_invalidates_preview(qt_app, window, tmp_path) -> None:
    """Changing a field marks the preview stale and disables the write button."""
    from sortiton import i18n

    source = tmp_path / "music"
    source.mkdir()

    window._pages["tags"]["source"].setText(str(source))
    run_and_wait(qt_app, window, "tags")
    assert window._pages["tags"]["execute"].isEnabled()

    window._pages["tags"]["source"].setText(str(source) + "/")
    assert not window._pages["tags"]["execute"].isEnabled()
    assert window._preview_hint.text() == i18n.t("gui.preview.stale")


def test_runner_reports_log_and_finish(qt_app, window, tmp_path) -> None:
    """The worker's log lines reach the log widget and the run finishes."""
    from sortiton import i18n

    source = tmp_path / "music"
    source.mkdir()

    window._pages["tags"]["source"].setText(str(source))
    run_and_wait(qt_app, window, "tags")

    assert "TAG CLEANUP" in window.logbox.toPlainText()
    assert window.status_label.text() == i18n.t("gui.status.ready")


def test_language_switch_retranslates_window(qt_app, window) -> None:
    """Switching the language updates tabs, labels, hints and buttons."""
    from sortiton import i18n

    saved = i18n.get_language()
    try:
        i18n.set_language("de")
        window._retranslate()
        assert window.tabs.itemText(0) == i18n.t("gui.tab.tags")
        assert window._pages["sort"]["source_label"].text() == i18n.t("gui.label.source_folder")
        assert window._pages["sort"]["mode"].itemText(1) == i18n.t("gui.mode.move")
        assert window._pages["tags"]["execute"].text() == i18n.t("gui.button.write_tags")
        assert window.tabs.itemText(len(window.tabs._buttons) - 1) == i18n.t("gui.tab.tools")
        assert window._tools_page._title.text() == i18n.t("gui.tab.tools")
    finally:
        i18n.set_language(saved)
        window._retranslate()


def test_close_saves_folders(qt_app, window, tmp_path, monkeypatch) -> None:
    """Closing the window persists the folder fields."""
    from sortiton import settings

    source = tmp_path / "music"
    source.mkdir()
    target = tmp_path / "library"
    saved: dict[str, str] = {}
    monkeypatch.setattr(settings, "save_folder_values", lambda values: saved.update(values))

    window._pages["sort"]["source"].setText(str(source))
    window._pages["sort"]["target"].setText(str(target))
    window.close()

    assert saved["sort_source"] == str(source)
    assert saved["sort_target"] == str(target)


def test_tools_tab_offers_every_feature(qt_app, window) -> None:
    """The tools tab exists and its picker lists all registered features."""
    from sortiton import i18n
    from sortiton.features import FEATURES
    from sortiton.gui_qt.window import TAB_KEYS

    labels = [window.tabs.itemText(index) for index in range(len(TAB_KEYS))]
    assert labels[-1] == i18n.t("gui.tab.tools")
    assert i18n.t("gui.tab.tags") in labels
    window._show_page("tools")
    qt_app.processEvents()
    assert window._holders["tools"].isVisible()
    assert not window._pages["tags"]["title"].parentWidget().isVisible()
    for feature in FEATURES:
        window._tools_page.set_feature(feature.key)
        assert window._tools_page.feature().key == feature.key


def test_tools_form_reads_back_typed_values(qt_app, window) -> None:
    """Tool options arrive in the types the feature expects."""
    window._show_page("tools")
    window._tools_page.set_feature("dedupe")
    values = window._tools_page.values()
    assert values["by"] == "content"
    assert isinstance(values["folder"], str)

    window._tools_page.set_feature("export")
    export = window._tools_page.values()
    assert set(export) == {"folder", "output"}
    assert all(isinstance(value, str) for value in export.values())


def test_read_only_tool_runs_with_a_single_button(qt_app, window) -> None:
    """Export has no write step, so the header shows one action and no write."""
    window._show_page("tools")
    window._tools_page.set_feature("export")
    qt_app.processEvents()
    assert set(window._tools_buttons) == {"preview"}
    assert window._tools_buttons["preview"].isEnabled()

    window._tools_page.set_feature("dedupe")
    qt_app.processEvents()
    assert set(window._tools_buttons) == {"preview", "execute"}
    assert not window._tools_buttons["execute"].isEnabled()


def test_switching_tool_invalidates_its_preview(qt_app, window, tmp_path) -> None:
    """A plan of one tool never unlocks the write button of another."""
    source = tmp_path / "music"
    source.mkdir()
    window._show_page("tools")
    window._tools_page.set_feature("dedupe")
    window._tools_page.set_feature("dedupe")
    plan = {"kind": "tools", "files": 1, "changes_total": 1, "fields": {},
            "examples": [], "source": str(source), "target": "",
            "signature": window._signature("tools")}
    window._plans["tools"] = plan
    window._render_preview("tools")
    assert window._tools_buttons["execute"].isEnabled()

    window._tools_page.set_feature("fixes")
    qt_app.processEvents()
    assert not window._tools_buttons["execute"].isEnabled()


def test_external_csv_change_invalidates_tool_preview(qt_app, window, tmp_path) -> None:
    """Changing an input CSV outside the form makes the preview stale."""
    window._show_page("tools")
    window._tools_page.set_feature("fixes")
    csv_path = tmp_path / "fixes.csv"
    csv_path.write_text("track.mp3;artist;Old;New\n", encoding="utf-8")

    fields = window._tools_page._fields["fixes"]
    fields["file"].write(str(csv_path))
    qt_app.processEvents()
    before = window._signature("tools")

    csv_path.write_text("track.mp3;artist;Changed;New\n", encoding="utf-8")
    after = window._signature("tools")
    assert before != after


def test_replaced_audio_with_same_size_and_mtime_invalidates_preview(
        qt_app, window, tmp_path) -> None:
    """Replacing an external audio file is detected despite the same basic stat."""
    source = tmp_path / "music"
    source.mkdir()
    track = source / "track.mp3"
    track.write_bytes(b"old")
    timestamp = track.stat().st_mtime_ns

    window._pages["tags"]["source"].setText(str(source))
    qt_app.processEvents()
    before = window._signature("tags")

    replacement = tmp_path / "replacement.mp3"
    replacement.write_bytes(b"new")
    os.utime(replacement, ns=(timestamp, timestamp))
    os.replace(replacement, track)
    os.utime(track, ns=(timestamp, timestamp))
    after = window._signature("tags")

    assert before != after


def test_progress_label_does_not_move_layout(qt_app, window) -> None:
    """A long filename is elided without changing footer widget geometry."""
    window.progress.show()
    window.progress_label.show()
    window._set_status("running...", "running")
    window._set_progress(1, 1973, "short.mp3")
    qt_app.processEvents()
    assert window.status_label.alignment() & Qt.AlignmentFlag.AlignLeft
    progress_geometry = window.progress.geometry()
    status_geometry = window.status_label.geometry()

    window._set_progress(339, 1973, "Creepy Nuts - " + ("A very long song title " * 20) + ".mp3")
    qt_app.processEvents()

    assert window.progress.geometry() == progress_geometry
    assert window.status_label.geometry() == status_geometry
    assert window.progress_label.width() == window.progress_label.maximumWidth()

    window._finish(0)
    assert window.progress_label.toolTip() == ""
    assert not window.progress.isVisible()
    assert not window.progress_label.isVisible()
    assert window.status_label.toolTip() == window.status_label.text()

    window.resize(540, 800)
    qt_app.processEvents()
    assert window.status_label.width() <= theme.px(70)

    area = qt_app.primaryScreen().availableGeometry()
    window.move(area.right() - 10, area.top())
    qt_app.processEvents()
    frame = window.frameGeometry()
    assert frame.left() >= area.left()
    assert frame.right() <= area.right()


def test_runner_wait_stops_after_worker_finishes(qt_app, window, tmp_path) -> None:
    """The runner exposes a bounded join for window shutdown."""
    from sortiton.gui_qt.runner import TaskRunner

    runner = TaskRunner(window)
    args = SimpleNamespace()
    started = runner.start("test", lambda _args: 0, args, tmp_path)
    assert started
    assert runner.wait(5.0)
    runner.deleteLater()


def test_scan_runner_reports_exception(qt_app, window, monkeypatch) -> None:
    """A scan exception reaches the GUI instead of becoming a silent rc."""
    from sortiton.gui_qt import runner

    def failing_scan(_args):
        raise RuntimeError("scan broke")

    monkeypatch.setattr(runner, "cmd_scan", failing_scan)
    scan_runner = runner.ScanRunner(window)
    received: list[str] = []
    scan_runner.error.connect(received.append)
    assert scan_runner.start(str(window._app().applicationDirPath()))
    assert scan_runner.wait(5.0)
    qt_app.processEvents()
    assert received
    assert "RuntimeError: scan broke" in received[0]


def test_settings_dialog_edits_fine_tuning(qt_app, window) -> None:
    """The settings window carries the report/duplicate/speed options."""
    from sortiton.gui_qt.window import SettingsDialog

    dialog = SettingsDialog(window)
    values = dialog.tool_values()
    assert values["export.chunk_chars"] == "60000"
    assert values["export.jsonl"] in ("true", "false")

    dialog.fine_tuning._fields[("export", "chunk_chars")].write(1234)
    assert dialog.tool_values()["export.chunk_chars"] == "1234"
    dialog.deleteLater()


def _rules_dialog(qt_app, monkeypatch, tmp_path):
    """A rules dialog that writes to ``tmp_path`` instead of the real file."""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QWidget

    from sortiton.gui_qt import rules_dialog

    path = tmp_path / "my_rules.ini"
    monkeypatch.setattr(rules_dialog.config, "current_paths",
                        lambda: SimpleNamespace(rules_file=path))

    class FakeWindow(QWidget):
        _theme = "light"

        def __init__(self):
            super().__init__()
            self.logged: list[str] = []
            self.refreshed = 0

        def _log_line(self, line: str) -> None:
            self.logged.append(line)

        def _refresh_preview_states(self) -> None:
            self.refreshed += 1

    parent = FakeWindow()
    dialog = rules_dialog.RulesDialog(parent)
    # ``deleteLater()`` posts an event that fires in a later event loop spin.
    # Dropping the Python wrappers before that leaves the posted event pointing
    # at freed memory (segfault in the next ``processEvents``/``qWait``), so the
    # pair stays referenced until the process ends.
    _PENDING_DELETE.append((dialog, parent))
    return dialog, path, parent


def test_rules_dialog_has_the_tk_actions(qt_app, monkeypatch, tmp_path) -> None:
    """Insert template, reload and system editor are present, not just Save."""
    from PySide6.QtWidgets import QPushButton

    from sortiton import i18n

    dialog, _path, _parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    labels = {button.text() for button in dialog.findChildren(QPushButton)}
    assert i18n.t("gui.button.insert_template") in labels
    assert i18n.t("gui.button.reload") in labels
    assert i18n.t("gui.button.system_editor") in labels
    assert i18n.t("gui.button.save") in labels
    dialog.deleteLater()


def test_rules_dialog_starts_with_the_template(qt_app, monkeypatch, tmp_path) -> None:
    """A missing or empty rule file opens with the template, not an empty box."""
    from sortiton import rules

    dialog, path, _parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    assert not path.exists()
    assert dialog.editor.toPlainText() == rules.rules_template()
    assert not dialog._editor_dirty()
    dialog.deleteLater()


def test_rules_dialog_saves_marker_and_refreshes_preview(
        qt_app, monkeypatch, tmp_path) -> None:
    """Save writes atomically, keeps the marker and invalidates the preview."""
    from sortiton import rules

    dialog, path, parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    dialog.editor.setPlainText("[Künstler]\nFoo = Bar\n")
    assert dialog._save_rules()

    content = path.read_text(encoding="utf-8")
    assert rules.DEFAULT_RULES_MARKER in content
    assert "Foo = Bar" in content
    assert not dialog._editor_dirty()
    assert parent.refreshed == 1
    assert parent.logged
    dialog.deleteLater()


def test_rules_dialog_reloads_when_the_file_changed(
        qt_app, monkeypatch, tmp_path) -> None:
    """An external change offers reload and replaces the editor content."""
    from sortiton import i18n

    dialog, path, _parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    dialog.editor.setPlainText("mine\n")
    path.write_text("[Genre]\njpop = J-Pop\n", encoding="utf-8")
    monkeypatch.setattr(dialog, "_ask_conflict", lambda: "reload")

    assert not dialog._save_rules()
    assert dialog.editor.toPlainText() == "[Genre]\njpop = J-Pop\n"
    assert dialog._status.text() == i18n.t("gui.rules.status.reloaded")
    dialog.deleteLater()


def test_rules_dialog_protects_unsaved_changes(
        qt_app, monkeypatch, tmp_path) -> None:
    """Cancel keeps the window open while the user wants to keep editing."""
    dialog, _path, _parent = _rules_dialog(qt_app, monkeypatch, tmp_path)
    dialog.editor.setPlainText("changed\n")
    dialog.show()
    qt_app.processEvents()

    monkeypatch.setattr(dialog, "_ask_yes_no", lambda *_args: False)
    dialog.reject()
    qt_app.processEvents()
    assert dialog.isVisible()

    monkeypatch.setattr(dialog, "_ask_yes_no", lambda *_args: True)
    dialog.reject()
    qt_app.processEvents()
    assert not dialog.isVisible()
    dialog.deleteLater()


def test_every_tab_has_a_shortcut(qt_app, window) -> None:
    """Ctrl+1…5 reach all five pages."""
    from sortiton.gui_qt.window import TAB_KEYS

    from PySide6.QtGui import QShortcut

    sequences = {shortcut.key().toString()
                 for shortcut in window.findChildren(QShortcut)}
    assert sequences == {f"Ctrl+{position}" for position in range(1, len(TAB_KEYS) + 1)}


def test_tabs_and_pages_stay_in_sync(qt_app, window) -> None:
    """Switching a tab shows its page and swaps the header action buttons."""
    from sortiton import i18n

    window.tabs.setCurrentIndex(2)
    qt_app.processEvents()
    assert window.tabs.currentIndex() == 2
    assert window._pages["sort"]["title"].parentWidget().isVisible()
    assert not window._pages["tags"]["title"].parentWidget().isVisible()
    assert window._actions.itemAt(1).widget().text() == i18n.t("gui.button.sort")

    window._show_page("all")
    qt_app.processEvents()
    assert window.tabs.currentIndex() == 3
    assert window._pages["all"]["title"].parentWidget().isVisible()


def test_switching_pages_drops_stale_action_buttons(qt_app, window) -> None:
    """Only the visible page keeps references to the header buttons."""
    window._show_page("tags")
    window._show_page("all")
    window._set_buttons(False)  # must not touch the deleted tags buttons
    assert "preview" not in window._pages["tags"]
    assert "preview" in window._pages["all"]


def test_log_view_replaces_the_result_row(qt_app, window) -> None:
    """Show details swaps the counters for the log and Back returns."""
    window._show_log_view()
    qt_app.processEvents()
    assert window._log_view.isVisible()
    assert not window._result_area.isVisible()

    window._show_result_view()
    qt_app.processEvents()
    assert not window._log_view.isVisible()
