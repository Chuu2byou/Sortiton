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


def test_selected_rows_stand_out_from_both_row_colours() -> None:
    """A selected row gets an accent tint, not the alternating row colour."""
    for name in ("light", "dark"):
        c = palette.colours(name)
        selected = theme.selection_background(name)
        assert selected not in (c["CARD"], c["SURFACE"])
        assert selected in theme.style_sheet(name)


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
    """Long preview values scroll inside the table instead of growing the window."""
    from sortiton.plan_rows import PlanRow

    long_text = "very-long-song-name-" * 40
    rows = [PlanRow("tags", long_text, "title", long_text, long_text, "")
            for _index in range(100)]
    before = window.size()
    window._preview_table.set_rows(rows)
    window._preview_table.setVisible(True)
    qt_app.processEvents()

    area = qt_app.primaryScreen().availableGeometry()
    assert window.size() == before
    assert window.width() <= area.width()
    assert window.height() <= area.height()
    assert window._preview_table.height() <= window._preview_card.height()
    assert window._preview_table._table.verticalScrollBar().maximum() > 0


def test_preview_rows_come_from_plan_events(qt_app, window) -> None:
    """Every planned change reaches the searchable table of the window."""
    from sortiton import preview
    from sortiton.output import FilePlanEvent, TagPlanEvent
    from sortiton.plan_rows import PlanRows

    window._job_page = "tags"
    window._plans["tags"] = preview.begin_plan("tags", "/music", "/out")
    window._plan_rows["tags"] = PlanRows("/music", "/out")
    window._absorb_plan(TagPlanEvent("tags", {}, "/music/a.mp3",
                                     {"artist": ("Old", "New")}))
    window._absorb_plan(FilePlanEvent("rename", {}, "/music/b.mp3", "/out/b.mp3"))
    window._render_preview("tags")

    assert window._preview_table.isVisible()
    assert window._preview_table._filter_model.rowCount() == 2
    assert window._preview_table._counter.text()


def test_folder_fields_accept_dropped_folders(qt_app, window) -> None:
    """The source and target fields of every page take a folder by drag & drop."""
    from sortiton.gui_qt.fields import PathEdit

    for widgets in window._pages.values():
        for name in ("source", "target"):
            field = widgets[name]
            assert isinstance(field, PathEdit)
            assert field._kind == "folder"


def test_tool_path_fields_follow_every_folder_role(qt_app) -> None:
    """Every folder role gets a folder field, only file roles get a file field."""
    from sortiton.features.base import Option
    from sortiton.gui_qt.fields import PathEdit
    from sortiton.gui_qt.tools import _path_field

    for role in ("source_folder", "target_folder", "optional_target_folder",
                 "output_folder"):
        field = _path_field(Option("path", "folder", path_role=role),
                            lambda: None)
        assert isinstance(field.input, PathEdit)
        assert field.input._kind == "folder"
    field = _path_field(Option("file", "text", path_role="input_file"),
                        lambda: None)
    assert isinstance(field.input, PathEdit)
    assert field.input._kind == "file"


def test_preview_fills_table_and_enables_write(qt_app, window, tmp_path) -> None:
    """A preview run reports its plan and unlocks the write button."""
    import unittest.mock as mock

    from sortiton.tasks import tags as tag_tasks

    source = tmp_path / "music"
    source.mkdir()
    (source / "track.mp3").write_bytes(b"not audio")
    tags = {"artist": "Artist ", "album_artist": "", "album": "",
            "title": "Song", "genre": ""}

    window._pages["tags"]["source"].setText(str(source))
    with mock.patch.object(tag_tasks, "probe_many", return_value=[dict(tags)]):
        run_and_wait(qt_app, window, "tags")

    assert window._preview_summary.text()
    assert window._pages["tags"]["execute"].isEnabled()


def test_unreadable_files_do_not_unlock_the_write_button(qt_app, window,
                                                         tmp_path) -> None:
    """A run where no file could be read is a failure, not a clean library."""
    source = tmp_path / "music"
    source.mkdir()
    (source / "track.mp3").write_bytes(b"not audio")

    window._pages["tags"]["source"].setText(str(source))
    run_and_wait(qt_app, window, "tags")

    assert not window._pages["tags"]["execute"].isEnabled()
    assert window._last_result_values.get("unreadable") == 1
    assert window._last_result_values.get("errors") == 1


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
    """Switching the language updates every static label of the window."""
    from sortiton import feature_form, i18n
    from sortiton.gui_qt import tools as tools_module

    saved = i18n.get_language()
    try:
        for language in ("de", "en"):
            i18n.set_language(language)
            window._retranslate()
            assert window.tabs.itemText(0) == i18n.t("gui.tab.tags")
            assert window._pages["sort"]["source_label"].text() == i18n.t("gui.label.source_folder")
            assert window._pages["sort"]["mode"].itemText(1) == i18n.t("gui.mode.move")
            assert window._pages["tags"]["execute"].text() == i18n.t("gui.button.write_tags")
            assert window.tabs.itemText(len(window.tabs._buttons) - 1) == i18n.t("gui.tab.tools")
            assert window._tools_page._title.text() == i18n.t("gui.tab.tools")
            assert window._preview_heading.text() == i18n.t("gui.section.preview")
            assert window._result_title.text() == i18n.t("gui.section.result")
            assert window._recent_title.text() == i18n.t("gui.label.last_entries")
            assert window._log_title.text() == i18n.t("gui.label.log").upper()
            assert window._log_back.text() == i18n.t("gui.button.back")
            assert window._log_clear.text() == i18n.t("gui.button.clear")
            assert window._pages["sort"]["folders_heading"].text() == i18n.t("gui.section.folders")
            assert window._pages["sort"]["options_heading"].text() == i18n.t("gui.section.options")
            assert window._pages["tags"]["stats"].text() == i18n.t("gui.stats.unknown")
            for label, section in window._tools_page._section_headings:
                assert label.text() == feature_form.section_title(section)
            for label in window._tools_page._more_headings:
                assert label.text() == i18n.t("gui.tools.section.more_options")
            for button in window._tools_page._settings_buttons:
                assert button.text() == i18n.t("gui.button.open_settings")
            for fields in window._tools_page._fields.values():
                for field in fields.values():
                    if field.picker is None:
                        continue
                    key = ("gui.button.choose_folder"
                           if field.option.path_role in tools_module._FOLDER_ROLES
                           else "gui.button.choose_file")
                    assert field.picker.text() == i18n.t(key)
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
    """A plan of one tool never unlocks or fills the preview of another."""
    from sortiton.output import FilePlanEvent
    from sortiton.plan_rows import PlanRows

    source = tmp_path / "music"
    source.mkdir()
    window._show_page("tools")
    window._tools_page.set_feature("dedupe")
    window._tools_page.set_feature("dedupe")
    plan = {"kind": "tools", "files": 1, "changes_total": 1, "fields": {},
            "examples": [], "source": str(source), "target": "",
            "signature": window._signature("tools")}
    window._plans["tools"] = plan
    window._plan_rows["tools"] = PlanRows(str(source))
    window._plan_rows["tools"].absorb(FilePlanEvent(
        "dedupe", {}, str(source / "a.mp3"), str(source / ".duplicates/a.mp3")))
    window._render_preview("tools")
    assert window._tools_buttons["execute"].isEnabled()
    assert window._preview_table.isVisible()

    window._tools_page.set_feature("fixes")
    qt_app.processEvents()
    assert not window._tools_buttons["execute"].isEnabled()
    assert window._preview_summary.text() == ""
    assert not window._preview_table.isVisible()
    assert "tools" not in window._plans
    assert "tools" not in window._plan_rows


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


def test_every_page_has_a_signature(qt_app, window, tmp_path) -> None:
    """``_signature`` works for every tab, including rename and restore.

    The rename page has no mode field and the restore page has no form at all;
    the old positional protocol read a value the window never supplied and
    raised ``IndexError``/``StopIteration`` for both.
    """
    from sortiton.gui_qt.window import TAB_KEYS

    source = tmp_path / "music"
    source.mkdir()
    (source / "track.mp3").write_bytes(b"audio")
    target = tmp_path / "library"
    target.mkdir()

    for page_key in TAB_KEYS:
        if page_key == "tools":
            window._show_page("tools")
            window._tools_page.set_feature("dedupe")
            qt_app.processEvents()
        elif page_key == "audit":
            window._show_page("audit")
            qt_app.processEvents()
        else:
            widgets = window._pages[page_key]
            widgets["source"].setText(str(source))
            widgets["target"].setText(str(target))
            if "pattern" in widgets:
                widgets["pattern"].setText("%artist% - %title%")
        signature = window._signature(page_key)
        assert isinstance(signature, tuple) and signature, page_key
        assert signature[0] == page_key, (page_key, signature)

    window._job_source = str(tmp_path / "journal.log")
    assert window._signature("restore") == ("restore", str(tmp_path / "journal.log"))


def test_rename_signature_tracks_the_pattern(qt_app, window, tmp_path) -> None:
    """Editing the rename pattern invalidates its preview instead of raising."""
    source = tmp_path / "music"
    source.mkdir()
    widgets = window._pages["rename"]
    widgets["source"].setText(str(source))
    widgets["pattern"].setText("%artist% - %title%")
    before = window._signature("rename")

    widgets["pattern"].setText("%title%")
    assert window._signature("rename") != before


def test_tools_signature_follows_a_rules_change(qt_app, window, tmp_path,
                                                monkeypatch) -> None:
    """A changed rule file invalidates the preview of a tool as well."""
    from sortiton import rules

    window._show_page("tools")
    window._tools_page.set_feature("dedupe")
    qt_app.processEvents()
    before = window._signature("tools")

    monkeypatch.setattr(rules, "rules_status",
                        lambda: {"custom_total": 99, "custom_active": 99})
    assert window._signature("tools") != before


def test_restore_run_does_not_raise_from_the_window(qt_app, window, tmp_path) -> None:
    """Undoing a journal from the window finishes without an exception."""
    from sortiton import journal

    work = tmp_path / "work"
    work.mkdir()
    original = work / "track.mp3"
    original.write_bytes(b"audio")
    moved = work / "library" / "Artist - Track.mp3"
    moved.parent.mkdir()
    original.replace(moved)

    log = work / "sortiton_2026-01-01_00-00-00.log"
    log.write_text("", encoding="utf-8")
    handle = journal.open_for(log)
    journal.record_move("rename", original, moved)
    journal.close()

    window._run_restore(handle, keep_copies=False)
    assert window.runner._thread is not None
    window.runner._thread.join(timeout=30)
    qt_app.processEvents()
    qt_app.processEvents()

    assert original.is_file()
    assert not moved.exists()
    assert window._job_page == "restore"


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


def test_footer_keeps_status_apart_from_buttons(qt_app, window) -> None:
    """Even a narrow window leaves a clear gap before the status dot."""
    from sortiton.gui_qt.window import _FOOTER_MIN_GAP

    window.cancel_button.show()
    window.progress.show()
    window.progress_label.show()
    for width in (540, 640, 760):
        window.resize(width, 800)
        qt_app.processEvents()
        right = window._rules_button.mapTo(
            window, window._rules_button.rect().topRight()).x()
        left = window._state_dot.mapTo(
            window, window._state_dot.rect().topLeft()).x()
        assert left - right >= theme.px(_FOOTER_MIN_GAP)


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
                 for shortcut in window.findChildren(QShortcut)
                 if shortcut.parent() is window}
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


def test_settings_dialog_loads_tool_versions_asynchronously(qt_app, window, monkeypatch):
    """Opening settings never waits for slow external version probes."""
    import threading
    import time

    from sortiton import external
    from sortiton.gui_qt.window import SettingsDialog

    seen: list[bool] = []
    release = threading.Event()

    def slow_version(_tool):
        seen.append(threading.current_thread() is threading.main_thread())
        release.wait(timeout=5)
        return "1.2.3"

    monkeypatch.setattr(external, "available", lambda _tool: True)
    monkeypatch.setattr(external, "version", slow_version)
    started = time.monotonic()
    dialog = SettingsDialog(window)
    elapsed = time.monotonic() - started
    try:
        assert elapsed < 2.0, elapsed
        deadline = time.monotonic() + 2.0
        while not seen and time.monotonic() < deadline:
            time.sleep(0.01)
        assert seen and not any(seen), seen
        release.set()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            qt_app.processEvents()
            pills = list(dialog._tool_pill_widgets.values())
            if pills and all("1.2.3" in pill.text() for pill in pills):
                break
            time.sleep(0.01)
        pills = list(dialog._tool_pill_widgets.values())
        assert pills
        assert all("1.2.3" in pill.text() for pill in pills)
    finally:
        release.set()
        dialog.deleteLater()


def test_tools_page_emits_feature_changed_once(qt_app, window):
    """Switching or retranslating emits one featureChanged only when needed."""
    page = window._tools_page
    seen: list[str] = []
    page.featureChanged.connect(seen.append)
    target = "dedupe" if page.feature().key != "dedupe" else "export"
    page.set_feature(target)
    assert seen == [target]
    seen.clear()
    page.retranslate()
    assert seen == []


def test_make_field_keeps_zero_and_negative_ranges_and_defaults(qt_app):
    """Spin boxes must not turn a zero/negative minimum or default into 0."""
    from sortiton.features.base import Feature, Option
    from sortiton.gui_qt.tools import make_field

    feature = Feature(key="probe", title_key="", help_key="",
                      run=lambda _args: 0, options=())
    integer = Option("level", "int", default=-5, minimum=-10, maximum=5)
    field = make_field(feature, integer, lambda: None)
    assert field.read() == -5
    field.write(0)
    assert field.read() == 0
    field.write(-3)
    assert field.read() == -3

    ratio = Option("ratio", "float", default=0.0, minimum=-1.0, maximum=1.0)
    field = make_field(feature, ratio, lambda: None)
    assert field.read() == 0.0
    field.write(-0.5)
    assert abs(field.read() + 0.5) < 1e-9


def test_restore_dialog_shows_paths_and_move_endpoints(qt_app, window, tmp_path,
                                                      monkeypatch):
    """The plan names both endpoints for moves/copies, not an empty path."""
    import json

    from sortiton import journal
    from sortiton.gui_qt.window import RestoreDialog

    path = tmp_path / "sortiton_2026-01-01_00-00-00.jsonl"
    song = tmp_path / "song.flac"
    original = tmp_path / "original.mp3"
    copy = tmp_path / "library" / "copy.mp3"
    events = [
        {"v": 1, "ts": "2026-01-01 00:00:00", "op": "run", "status": "start",
         "argv": [], "cwd": str(tmp_path)},
        {"v": 1, "op": "tags", "path": str(song),
         "before": {"artist": "Old"}, "after": {"artist": "New"}},
        {"v": 1, "op": "copy", "source": str(original), "target": str(copy),
         "mode": "copy"},
    ]
    path.write_text("\n".join(json.dumps(event) for event in events) + "\n",
                    encoding="utf-8")
    monkeypatch.setattr(journal, "find_journals", lambda limit=None: [path])
    dialog = RestoreDialog(window)
    dialog._show_plan(0)
    text = dialog.plan.toPlainText()
    assert f"tags  {song}" in text
    assert f"copy  {original}  ->  {copy}" in text
    assert dialog.undo_button.isEnabled()
    dialog.deleteLater()


def test_restore_dialog_refuses_a_newer_journal_schema(qt_app, window, tmp_path,
                                                       monkeypatch):
    """A journal from a newer schema cannot be undone from the dialog."""
    import json

    from sortiton import i18n, journal
    from sortiton.gui_qt.window import RestoreDialog

    path = tmp_path / "sortiton_2026-01-01_00-00-00.jsonl"
    events = [
        {"v": 99, "ts": "2026-01-01 00:00:00", "op": "run", "status": "start",
         "argv": [], "cwd": str(tmp_path)},
        {"v": 99, "op": "rename", "source": str(tmp_path / "a.mp3"),
         "target": str(tmp_path / "b.mp3")},
    ]
    path.write_text("\n".join(json.dumps(event) for event in events) + "\n",
                    encoding="utf-8")
    monkeypatch.setattr(journal, "find_journals", lambda limit=None: [path])
    dialog = RestoreDialog(window)
    dialog._show_plan(0)
    expected = i18n.t("restore.error.schema", version=99,
                      known=journal.SCHEMA).strip()
    assert dialog.summary.text() == expected
    assert expected in dialog.journals.item(0).text()
    assert dialog.plan.toPlainText() == ""
    assert not dialog.undo_button.isEnabled()
    dialog._undo()
    assert not dialog.undo_button.isEnabled()
    dialog.deleteLater()


def test_runner_reports_cancelled_as_130(qt_app, tmp_path):
    """Cancelled is not an unexpected crash (rc 99) but exit code 130."""
    from sortiton.cancel import Cancelled
    from sortiton.gui_qt.runner import TaskRunner

    def cancel(_args):
        raise Cancelled

    runner = TaskRunner()
    results: list[int] = []
    runner.finished.connect(results.append)
    assert runner.start("cancel", cancel, SimpleNamespace(), tmp_path / "run")
    assert runner.wait(5)
    qt_app.processEvents()
    qt_app.processEvents()
    assert results == [130], results
    runner.deleteLater()


class _FakeCheckBox:
    """Minimal check box for dialog tests without a real modal widget."""

    def __init__(self, _text: str = "") -> None:
        self._checked = False

    def setChecked(self, checked: bool) -> None:
        self._checked = bool(checked)

    def isChecked(self) -> bool:
        return self._checked


def _fake_message_box(on_exec):
    """A QMessageBox stand-in that runs ``on_exec(box)`` and returns its value."""
    class _Button:
        def setText(self, _text: str) -> None:
            pass

    class _MessageBox:
        class Icon:
            Question = "question"

        class StandardButton:
            Ok = 1
            Cancel = 0

        def __init__(self, _parent=None) -> None:
            self._checkbox = None

        def setIcon(self, _icon) -> None:
            pass

        def setWindowTitle(self, _title: str) -> None:
            pass

        def setText(self, _text: str) -> None:
            pass

        def setInformativeText(self, _text: str) -> None:
            pass

        def setStandardButtons(self, _buttons) -> None:
            pass

        def button(self, _which) -> "_Button":
            return _Button()

        def setCheckBox(self, box) -> None:
            self._checkbox = box

        def checkBox(self):
            return self._checkbox

        def exec(self) -> int:
            return on_exec(self)

    return _MessageBox


def test_tools_backup_checkbox_applies_to_the_same_run_both_directions(
        qt_app, window, tmp_path) -> None:
    """The backup value confirmed in the dialog reaches the job arguments."""
    import unittest.mock as mock
    from sortiton.gui_qt import window as window_module
    from _support import check

    root = tmp_path / "music"
    root.mkdir()
    csv_file = root / "fixes.csv"
    csv_file.write_text("path;field;old;new\n", encoding="utf-8")
    page = window._tools_page
    page.set_feature("fixes")
    page._fields["fixes"]["root"].write(str(root))
    page._fields["fixes"]["file"].write(str(csv_file))

    started: list[object] = []
    with mock.patch.object(window, "_preview_allowed", return_value=True), \
            mock.patch.object(window, "_start",
                              side_effect=lambda _page, _desc, _fn, args, *_rest:
                              started.append(args)), \
            mock.patch.object(window_module.settings, "save_backup"), \
            mock.patch.object(window_module, "QCheckBox", _FakeCheckBox):
        for toggled in (False, True):
            window._backup = not toggled

            def confirm(box, wanted=toggled):
                checkbox = box.checkBox()
                if checkbox is not None:
                    checkbox.setChecked(wanted)
                return box.StandardButton.Ok

            fake_box = _fake_message_box(confirm)
            with mock.patch.object(window_module, "QMessageBox", fake_box):
                window._run_tools(True)

            check(f"the job receives backup={toggled}",
                  bool(getattr(started[-1], "backup")) is toggled,
                  str(vars(started[-1])))
            check(f"the stored switch becomes {toggled}",
                  window._backup is toggled, str(window._backup))
            check("the run reached the runner",
                  len(started) == (1 if toggled is False else 2), str(len(started)))


def test_tools_write_aborts_when_csv_changes_during_confirmation(
        qt_app, window, tmp_path) -> None:
    """A CSV edited while the dialog is open needs a fresh preview."""
    import unittest.mock as mock
    from sortiton.gui_qt import window as window_module
    from _support import check

    root = tmp_path / "music"
    root.mkdir()
    csv_file = root / "fixes.csv"
    csv_file.write_text("path;field;old;new\n", encoding="utf-8")
    page = window._tools_page
    page.set_feature("fixes")
    page._fields["fixes"]["root"].write(str(root))
    page._fields["fixes"]["file"].write(str(csv_file))
    window._plans["tools"] = {"signature": window._signature("tools")}

    started: list[object] = []
    warnings: list[str] = []
    with mock.patch.object(window, "_start", side_effect=lambda *args: started.append(args)), \
            mock.patch.object(window, "_warn",
                              side_effect=lambda title, _text: warnings.append(title)), \
            mock.patch.object(window_module, "QCheckBox", _FakeCheckBox):
        def confirm(box):
            csv_file.write_text("path;field;old;new\nnew content row\n",
                                encoding="utf-8")
            return box.StandardButton.Ok

        fake_box = _fake_message_box(confirm)
        with mock.patch.object(window_module, "QMessageBox", fake_box):
            window._run_tools(True)

    check("nothing is executed with the stale plan", not started, str(started))
    check("the stale preview is reported", bool(warnings), str(warnings))
    check("the preview is marked stale again",
          not window._preview_ready("tools"))


def test_rename_write_uses_the_confirmed_plan(qt_app, window, tmp_path) -> None:
    """The window hands the previewed rename steps to the run.

    The regression: the run planned again from the form values, so it could
    pick other paths than the preview the user confirmed.
    """
    import unittest.mock as mock

    source = tmp_path / "music"
    source.mkdir()
    (source / "A.mp3").write_bytes(b"first")
    (source / "B.mp3").write_bytes(b"second")
    widgets = window._pages["rename"]
    widgets["source"].setText(str(source))
    widgets["pattern"].setText("%title%")

    from sortiton.tasks import rename as rename_module
    tags = [{"artist": "Artist", "album_artist": "", "album": "", "title": "C",
             "genre": "", "track": "", "disc": "", "year": ""},
            {"artist": "Artist", "album_artist": "", "album": "", "title": "A",
             "genre": "", "track": "", "disc": "", "year": ""}]
    with mock.patch.object(rename_module, "probe_many", return_value=tags):
        run_and_wait(qt_app, window, "rename")

    steps = window._plan_steps["rename"]
    assert [(os.path.basename(step["source"]), os.path.basename(step["target"]))
            for step in steps] == [("A.mp3", "C.mp3"), ("B.mp3", "A.mp3")]

    started: list[object] = []
    with mock.patch.object(window, "_start",
                           side_effect=lambda *args: started.append(args)), \
            mock.patch.object(window, "_confirm_write", return_value=True):
        window._run_core("rename", True)

    assert started, "the run was not started"
    args = started[0][3]
    assert args.plan == steps


def test_rename_write_is_refused_when_a_file_changed_after_the_preview(
        qt_app, window, tmp_path) -> None:
    """A file changed in a subfolder stops the run despite the cached signature.

    The regression: the write permission rested on a cached folder
    fingerprint, so a change inside the tree could stay unnoticed.
    """
    import unittest.mock as mock

    source = tmp_path / "music"
    sub = source / "sub"
    sub.mkdir(parents=True)
    track = sub / "old.mp3"
    track.write_bytes(b"original")
    widgets = window._pages["rename"]
    widgets["source"].setText(str(source))
    widgets["pattern"].setText("%title%")

    from sortiton.tasks import rename as rename_module
    tags = [{"artist": "Artist", "album_artist": "", "album": "", "title": "new",
             "genre": "", "track": "", "disc": "", "year": ""}]
    with mock.patch.object(rename_module, "probe_many", return_value=tags):
        run_and_wait(qt_app, window, "rename")
    assert window._preview_ready("rename")

    # The folder's own timestamp stays the same; only the file inside changes.
    folder_stat = source.stat()
    track.write_bytes(b"changed-content")
    os.utime(track, ns=(track.stat().st_atime_ns, track.stat().st_mtime_ns))
    os.utime(source, ns=(folder_stat.st_atime_ns, folder_stat.st_mtime_ns))

    started: list[object] = []
    warnings: list[str] = []
    with mock.patch.object(window, "_start",
                           side_effect=lambda *args: started.append(args)), \
            mock.patch.object(window, "_warn",
                              side_effect=lambda title, _text: warnings.append(title)):
        window._run_core("rename", True)

    assert not started, "the stale preview started a run"
    assert warnings, "the stale preview was not reported"


def test_rename_apply_from_the_window_uses_the_previewed_paths(
        qt_app, window, tmp_path) -> None:
    """End to end: preview, confirm, run - the files land on the previewed names."""
    import unittest.mock as mock

    source = tmp_path / "music"
    source.mkdir()
    (source / "A.mp3").write_bytes(b"first")
    (source / "B.mp3").write_bytes(b"second")
    widgets = window._pages["rename"]
    widgets["source"].setText(str(source))
    # A target left over from another test would turn this into a copy run.
    widgets["target"].setText("")
    widgets["pattern"].setText("%title%")

    from sortiton.tasks import rename as rename_module
    tags = [{"artist": "Artist", "album_artist": "", "album": "", "title": "C",
             "genre": "", "track": "", "disc": "", "year": ""},
            {"artist": "Artist", "album_artist": "", "album": "", "title": "A",
             "genre": "", "track": "", "disc": "", "year": ""}]
    with mock.patch.object(rename_module, "probe_many", return_value=tags):
        run_and_wait(qt_app, window, "rename")
    previewed = [(os.path.basename(step["source"]),
                  os.path.basename(step["target"]))
                 for step in window._plan_steps["rename"]]
    assert previewed == [("A.mp3", "C.mp3"), ("B.mp3", "A.mp3")]

    with mock.patch.object(window, "_confirm_write", return_value=True):
        run_and_wait(qt_app, window, "rename", execute=True)

    assert (source / "C.mp3").read_bytes() == b"first"
    assert (source / "A.mp3").read_bytes() == b"second"
    assert not list(source.glob("* (2).mp3"))


def test_signature_does_not_walk_the_folder_on_the_gui_thread(
        qt_app, window, tmp_path) -> None:
    """Typing in a path field must not walk the library in the GUI thread.

    The regression: ``_signature`` hashed the whole folder on every keystroke,
    which made typing lag by hundreds of milliseconds on a large library.
    """
    import unittest.mock as mock

    import threading

    source = tmp_path / "music"
    source.mkdir()
    (source / "track.mp3").write_bytes(b"audio")
    window._pages["tags"]["source"].setText(str(source))
    qt_app.processEvents()
    # The field change already queued a walk; let it finish before measuring.
    assert window._fingerprints.wait_idle(10)
    qt_app.processEvents()

    # A folder the window has not seen yet: the next signature must queue it.
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    (fresh / "track.mp3").write_bytes(b"audio")
    threads: list[str] = []
    with mock.patch.object(
            window, "_hash_folder",
            side_effect=lambda folder: threads.append(
                threading.current_thread().name) or "x"):
        window._pages["tags"]["source"].setText(str(fresh))
        window._signature("tags")
        window._signature("tags")
        assert threading.current_thread().name not in threads, \
            "the folder was walked in the GUI thread"
        assert window._fingerprints.wait_idle(10)

    # The walk happens in the background and reports back through a signal.
    assert window._fingerprints.wait_idle(10)
    qt_app.processEvents()
    assert threads, "the folder was never walked"


def test_background_fingerprint_invalidates_a_preview_of_a_changed_subfolder(
        qt_app, window, tmp_path) -> None:
    """A change the cheap stat cannot see still invalidates the preview."""
    source = tmp_path / "music"
    sub = source / "sub"
    sub.mkdir(parents=True)
    track = sub / "track.mp3"
    track.write_bytes(b"original")
    window._pages["tags"]["source"].setText(str(source))
    qt_app.processEvents()
    # The first signature queues the walk; the second one sees its result.
    window._signature("tags")
    assert window._fingerprints.wait_idle(10)
    qt_app.processEvents()
    before = window._signature("tags")

    # Same folder timestamp, same file size - only the content differs.
    folder_stat = source.stat()
    track.write_bytes(b"modified")
    os.utime(track, ns=(track.stat().st_atime_ns, track.stat().st_mtime_ns))
    os.utime(source, ns=(folder_stat.st_atime_ns, folder_stat.st_mtime_ns))

    window._fingerprints.request("folder", str(source), window._hash_folder)
    assert window._fingerprints.wait_idle(10)
    qt_app.processEvents()
    assert window._signature("tags") != before


def test_fingerprint_runner_coalesces_a_burst_of_requests(qt_app) -> None:
    """One walk per distinct path, not one per keystroke."""
    import threading

    from sortiton.gui_qt.runner import FingerprintRunner

    runner = FingerprintRunner()
    seen: list[str] = []
    runner.done.connect(lambda _kind, path, _value: seen.append(path))
    started = threading.Event()
    release = threading.Event()

    def walk(path: str) -> str:
        started.set()
        assert release.wait(10)
        return "x"

    assert runner.request("folder", "/music", walk)
    assert started.wait(10)
    # The burst arrives while the first walk is still running.
    for _ in range(19):
        assert not runner.request("folder", "/music", walk)
    release.set()
    assert runner.wait_idle(10)
    qt_app.processEvents()
    assert seen == ["/music"], seen
    runner.stop()
