"""Tests for the audit review view state and the optional Qt page.

The review controller (``ReviewSession``) is pure Python and always runs. The
Qt page test needs PySide6 and runs headless with the offscreen platform.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import tempfile
import unittest
import unittest.mock as mock

if "SORTITON_LOG_DIR" not in os.environ:
    _TMP = pathlib.Path(tempfile.mkdtemp(prefix="sortiton-audit-gui-tests-"))
    os.environ["SORTITON_SETTINGS"] = str(_TMP / "settings.ini")
    os.environ["SORTITON_RULES"] = str(_TMP / "my_rules.ini")
    os.environ["SORTITON_LOG_DIR"] = str(_TMP / "logs")
    os.environ["SORTITON_EXPORT_DIR"] = str(_TMP / "exports")
    os.environ["SORTITON_CACHE_DIR"] = str(_TMP / "cache")
    os.environ["SORTITON_BACKUP_DIR"] = str(_TMP / "backups")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SORTITON_NO_WINDOW_STATE", "1")

from sortiton.audit.config import load_allowlist  # noqa: E402
from sortiton.audit.models import (  # noqa: E402
    append_jsonl,
    make_feedback,
    validate_feedback,
    validate_review_item,
)
from sortiton.audit.review import (  # noqa: E402
    ReviewSession,
    calibrate,
    format_calibration,
    propose_allowlist,
    read_proposal,
)

REAL_QUEUE = (pathlib.Path(tempfile.gettempdir()) / "sortiton_audit_check"
              / "v3_policy" / "real_musik_juror" / "review_queue.jsonl")


def make_item(cid: str, *, rule: str = "spacing", field: str = "artist",
              alt: str = "A  B", ref: str = "A B", p_fix: float = 0.9,
              juror: dict | None = None, reason: str = "reason",
              paths: list[str] | None = None,
              reason_detail: dict | None = None) -> dict:
    item = {
        "schema_version": 1,
        "candidate_id": cid,
        "split": "test",
        "chunk_index": 1,
        "rule": rule,
        "mode": "auto_safe",
        "field": field,
        "alt": alt,
        "ref": ref,
        "paths": paths or [f"library/A/Album/{cid}.flac"],
        "example_paths": paths or [f"library/A/Album/{cid}.flac"],
        "alt_count": 1,
        "ref_count": 0,
        "path_supports": "ref",
        "context": {"album": "Album", "artist": "A"},
        "reason": reason,
        "reason_detail": reason_detail or {},
        "zone": "review",
        "p_fix": p_fix,
        "force_review": True,
        "juror": juror,
        "card_text": f"[{rule}]\nalt: {alt}\nref: {ref}\n",
    }
    assert validate_review_item(item) == []
    return item


def write_queue(path: pathlib.Path, items: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(item, ensure_ascii=False)
                              for item in items) + "\n", encoding="utf-8")


class ReviewSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_resume_uses_latest_decision_and_stays_append_only(self):
        queue = self.tmp / "review_queue.jsonl"
        write_queue(queue, [
            make_item("c1", alt="A  B", ref="A B"),
            make_item("c2", alt="C  D", ref="C D"),
            make_item("c3", alt="E  F", ref="E F"),
        ])
        feedback = self.tmp / "feedback.jsonl"
        append_jsonl(feedback, make_feedback(make_item("c1"), "accept_fix", scope="once"))
        append_jsonl(feedback, make_feedback(make_item("c1"), "reject_keep", scope="once"))
        before = feedback.read_bytes()

        session = ReviewSession(queue)
        self.assertEqual(session.decision_for("c1"), "reject_keep")
        self.assertEqual(session.status("c1"), "decided")
        counts = session.counts()
        self.assertEqual((counts["accept_fix"], counts["reject_keep"],
                          counts["open"]), (0, 1, 2))
        self.assertEqual(feedback.read_bytes(), before)

        session.record("c2", "defer_review", scope="once")
        lines = feedback.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(feedback.read_bytes().startswith(before), True)
        self.assertEqual(session.counts()["defer_review"], 1)
        self.assertEqual(session.counts()["deferred"], 1)
        self.assertEqual(session.counts()["open"], 1)

    def test_filters_and_sorting(self):
        queue = self.tmp / "review_queue.jsonl"
        write_queue(queue, [
            make_item("c1", rule="spacing", field="artist", alt="FAKE TYPE..",
                      ref="FAKE TYPE", p_fix=0.9, reason="separator",
                      juror={"decision": "fix", "p_fix": 0.9},
                      paths=["FAKE TYPE/Album/FAKE TYPE - Song.flac"]),
            make_item("c2", rule="unicode_typography", field="album",
                      alt="Don\u2019t", ref="Don't", p_fix=0.6,
                      reason="typography", juror={"decision": "keep", "p_fix": 0.2}),
            make_item("c3", rule="genre_variant", field="genre", alt="hip hop",
                      ref="hip-hop", p_fix=0.5, reason="genre",
                      juror={"decision": "uncertain", "p_fix": 0.5}),
            make_item("c4", rule="spacing", field="album", alt="X", ref="Y",
                      p_fix=0.5, reason="other", juror=None),
        ])
        session = ReviewSession(queue)

        def ids(**filters):
            return [item["candidate_id"] for item in session.filtered(**filters)]

        self.assertEqual(ids(), ["c1", "c2", "c3", "c4"])
        self.assertEqual(ids(rule="unicode_typography"), ["c2"])
        self.assertEqual(ids(field="album"), ["c2", "c4"])
        self.assertEqual(ids(juror="fix"), ["c1"])
        self.assertEqual(ids(juror="keep"), ["c2"])
        self.assertEqual(ids(juror="uncertain"), ["c3"])
        self.assertEqual(ids(juror="none"), ["c4"])
        self.assertEqual(ids(juror="review"), [])
        self.assertEqual(ids(codepoint="U+2019"), ["c2"])
        self.assertEqual(ids(search="FAKE TYPE"), ["c1"])
        self.assertEqual(ids(search="hip-hop"), ["c3"])
        self.assertEqual(ids(search="typography"), ["c2"])
        self.assertEqual(ids(sort="p_fix_desc"), ["c1", "c2", "c3", "c4"])
        self.assertEqual(ids(sort="p_fix_asc"), ["c3", "c4", "c2", "c1"])
        self.assertEqual(ids(sort="uncertain_first"), ["c3", "c4", "c2", "c1"])

        session.record("c1", "accept_fix", scope="once")
        self.assertEqual(ids(status="open"), ["c2", "c3", "c4"])
        self.assertEqual(ids(status="decided"), ["c1"])
        session.record("c2", "defer_review", scope="once")
        self.assertEqual(ids(status="deferred"), ["c2"])
        self.assertEqual(ids(status="all", sort="queue"), ["c1", "c2", "c3", "c4"])

    def test_accept_fix_edited_value_and_allowlist_proposal_idempotent(self):
        queue = self.tmp / "review_queue.jsonl"
        items = [
            make_item("c1", rule="spacing", field="artist", alt="FAKE TYPE..",
                      ref="FAKE TYPE"),
            make_item("c2", rule="unicode_typography", field="artist",
                      alt="Artist\u2010X", ref="Artist-X",
                      reason_detail={"chars": ["U+2010"]}),
        ]
        write_queue(queue, items)
        active = self.tmp / "allowlist.toml"
        active.write_text("[artists]\nallow = []\n", encoding="utf-8")
        active_before = active.read_bytes()
        proposal = self.tmp / "allowlist.proposed.toml"
        session = ReviewSession(queue, feedback_path=self.tmp / "feedback.jsonl",
                                proposal_path=proposal)

        row = session.record("c1", "accept_fix", chosen_value="FAKE TYPE.",
                             note="Punkt behalten", scope="once")
        self.assertEqual(row["chosen_value"], "FAKE TYPE.")
        self.assertEqual(row["scope"], "once")
        self.assertEqual(validate_feedback(row), [])
        self.assertEqual(session.decision_for("c1"), "accept_fix")

        session.record("c1", "allowlist_add", scope="artist",
                       chosen_value="FAKE TYPE.")
        session.record("c1", "allowlist_add", scope="artist",
                       chosen_value="FAKE TYPE.")
        data = read_proposal(proposal)
        self.assertEqual(data["artists"]["allow"], ["FAKE TYPE."])
        self.assertEqual(read_proposal(proposal)["artists"]["allow"].count("FAKE TYPE."), 1)

        session.record("c1", "allowlist_add", scope="value",
                       chosen_value="FAKE TYPE.")
        session.record("c1", "allowlist_add", scope="pair")
        session.record("c2", "allowlist_add", scope="codepoint")
        data = read_proposal(proposal)
        self.assertEqual(data["values"]["artist"], ["FAKE TYPE."])
        self.assertEqual(len(data["pairs"]["allow"]), 1)
        self.assertEqual(data["unicode"]["allowed_codepoints"], ["U+2010"])
        loaded = load_allowlist(proposal)
        self.assertIn("FAKE TYPE.", loaded["artists"]["allow"])
        self.assertIn("U+2010", loaded["unicode"]["allowed_codepoints"])
        self.assertEqual(active.read_bytes(), active_before)

        with self.assertRaises(ValueError):
            propose_allowlist(active, items[0], scope="artist")
        self.assertEqual(active.read_bytes(), active_before)

    def test_undo_appends_previous_state(self):
        queue = self.tmp / "review_queue.jsonl"
        write_queue(queue, [make_item("c1"), make_item("c2")])
        session = ReviewSession(queue)
        session.record("c1", "accept_fix", scope="once")
        row = session.undo()
        self.assertEqual(row["user_decision"], "defer_review")
        lines = session.feedback_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(session.decision_for("c1"), "defer_review")

    def test_output_paths_cannot_overwrite_queue(self):
        queue = self.tmp / "review_queue.jsonl"
        write_queue(queue, [make_item("c1")])
        queue_before = queue.read_bytes()
        session = ReviewSession(queue)
        with self.assertRaises(ValueError):
            session.set_paths(feedback_path=queue)
        self.assertEqual(session.feedback_path, self.tmp / "feedback.jsonl")
        with self.assertRaises(ValueError):
            session.set_paths(proposal_path=queue)
        self.assertEqual(session.proposal_path, self.tmp / "allowlist.proposed.toml")

        session.proposal_path = queue
        with self.assertRaises(ValueError):
            session.record("c1", "allowlist_add", scope="pair")
        self.assertEqual(queue.read_bytes(), queue_before)
        self.assertFalse(session.feedback_path.exists())

    def test_calibration_matches_cli(self):
        queue = self.tmp / "review_queue.jsonl"
        write_queue(queue, [make_item("c1"), make_item("c2", rule="genre_variant")])
        feedback = self.tmp / "feedback.jsonl"
        session = ReviewSession(queue, feedback_path=feedback)
        self.assertTrue(session.calibration()["insufficient_data"])
        for index in range(30):
            session.record("c1" if index % 2 else "c2",
                           "accept_fix" if index % 3 else "reject_keep",
                           scope="once")
        session.reload_feedback()
        gui_report = session.calibration()
        cli_report = calibrate(feedback)
        self.assertEqual(gui_report, cli_report)
        self.assertEqual(gui_report["total"], 30)
        self.assertFalse(gui_report["insufficient_data"])
        self.assertIn("Kalibrierung: 30", format_calibration(gui_report))


@unittest.skipUnless(REAL_QUEUE.exists(), "real audit queue fixture not present")
class RealQueueTests(unittest.TestCase):
    def test_real_queue_120_cards_read_only(self):
        before = (REAL_QUEUE.stat().st_size, REAL_QUEUE.stat().st_mtime_ns,
                  REAL_QUEUE.read_bytes())
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            session = ReviewSession(
                REAL_QUEUE,
                feedback_path=tmp / "feedback.jsonl",
                proposal_path=tmp / "allowlist.proposed.toml",
            )
            self.assertEqual(len(session.items), 120)
            self.assertEqual(session.counts()["open"], 120)
            self.assertEqual(sum(session.options()["juror"].values()), 120)
            self.assertTrue(session.filtered(rule="spacing"))
            self.assertTrue(session.filtered(juror="fix"))
            unicode_cards = session.filtered(codepoint="U+2019")
            self.assertTrue(unicode_cards)
            ordered = session.filtered(sort="uncertain_first")
            distances = [abs(item["p_fix"] - 0.5) for item in ordered]
            self.assertEqual(distances, sorted(distances))
            fake = next(item for item in session.items
                        if item.get("alt") == "FAKE TYPE..")
            session.record(fake["candidate_id"], "accept_fix",
                           chosen_value="FAKE TYPE.", scope="once")
            self.assertEqual(session.record_for(fake["candidate_id"])["chosen_value"],
                             "FAKE TYPE.")
            self.assertFalse((REAL_QUEUE.parent / "feedback.jsonl").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        after = (REAL_QUEUE.stat().st_size, REAL_QUEUE.stat().st_mtime_ns,
                 REAL_QUEUE.read_bytes())
        self.assertEqual(after, before)


class AuditReviewPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import PySide6  # noqa: F401
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise unittest.SkipTest(f"PySide6 not installed: {exc}") from exc
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        from sortiton.gui_qt.audit_review import AuditReviewPage
        self.page = AuditReviewPage()

    def tearDown(self):
        self.page.deleteLater()
        self.app.processEvents()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_autoload_prefills_paths_and_loads_queue(self):
        queue = self.tmp / "review_queue.jsonl"
        write_queue(queue, [make_item("c1", ref="FAKE TYPE")])
        (self.tmp / "summary.json").write_text(
            json.dumps({"source": "/music", "rows": 2, "candidates_total": 1,
                        "zones": {"review": 1}, "tag_backend": "mutagen"}),
            encoding="utf-8")
        with mock.patch.dict(os.environ, {"SORTITON_AUDIT_QUEUE": str(queue)}):
            self.page._autoload_default_queue()
        self.assertIsNotNone(self.page.session)
        self.assertEqual(self.page._queue_edit.text(), str(queue))
        self.assertEqual(self.page._feedback_edit.text(),
                         str(self.tmp / "feedback.jsonl"))
        self.assertEqual(self.page._proposal_edit.text(),
                         str(self.tmp / "allowlist.proposed.toml"))
        self.assertEqual(self.page._feedback_edit.cursorPosition(), 0)
        self.assertEqual(self.page._feedback_edit.toolTip(),
                         str(self.tmp / "feedback.jsonl"))
        self.assertTrue(self.page._summary_label.isVisibleTo(self.page))
        self.assertIn("review=1", self.page._summary_label.text())
        self.assertIn("mutagen", self.page._summary_label.text())
        self.assertEqual(self.page._card_list.count(), 1)
        self.assertEqual(self.page.chosen_edit.text(), "FAKE TYPE")

    def test_options_collapse_in_small_window_and_keep_detail_usable(self):
        from PySide6.QtCore import QPoint
        queue = self.tmp / "review_queue.jsonl"
        write_queue(queue, [make_item("c1")])
        self.page.resize(820, 451)
        self.page.show()
        self.app.processEvents()
        self.assertTrue(self.page.load_queue(queue))
        self.app.processEvents()
        self.assertFalse(self.page._options_panel.isVisible())
        self.assertFalse(self.page._options_button.isChecked())
        self.assertGreaterEqual(self.page._detail_scroll.height(), 100)
        self.assertTrue(self.page.chosen_edit.isVisible())
        self.assertTrue(self.page.note_edit.isVisible())
        self.assertTrue(self.page.accept_button.isVisible())
        bottom = self.page.accept_button.mapTo(
            self.page, QPoint(0, self.page.accept_button.height())).y()
        self.assertLessEqual(bottom, self.page.height())
        self.page.resize(1100, 671)
        self.app.processEvents()
        self.assertTrue(self.page._options_panel.isVisible())
        self.assertTrue(self.page._options_button.isChecked())

    def test_connection_label_never_shows_the_api_key_value(self):
        secret = "test-secret-value-123"
        with mock.patch.dict(os.environ, {"SORTITON_AUDIT_API_KEY": secret}):
            self.page._update_connection_label()
        visible = (self.page._connection_label.text() + " "
                   + self.page._connection_label.toolTip())
        self.assertIn("SORTITON_AUDIT_API_KEY", visible)
        self.assertNotIn(secret, visible)

    def test_dark_theme_renders_readable_markup_colours(self):
        from sortiton import palette
        self.page.set_theme("dark")
        markup = self.page._visible_markup(" ")
        self.assertIn(palette.DARK["ACCENT"], markup)
        self.page.set_theme("light")
        markup = self.page._visible_markup(" ")
        self.assertIn(palette.LIGHT["ACCENT"], markup)

    def test_keyboard_accept_and_keep_shortcuts(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        queue = self.tmp / "review_queue.jsonl"
        write_queue(queue, [
            make_item("c1", alt="A  B", ref="A B"),
            make_item("c2", alt="C  D", ref="C D"),
        ])
        self.assertTrue(self.page.load_queue(queue))
        self.assertEqual(self.page._current_id, "c1")
        accept = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A,
                           Qt.KeyboardModifier.NoModifier, "a")
        self.app.sendEvent(self.page._card_list, accept)
        self.assertEqual(self.page.session.decision_for("c1"), "accept_fix")
        self.assertEqual(self.page._current_id, "c2")
        keep = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_K,
                         Qt.KeyboardModifier.NoModifier, "k")
        self.app.sendEvent(self.page._card_list, keep)
        self.assertEqual(self.page.session.decision_for("c2"), "reject_keep")

    def test_page_loads_filters_decides_and_calibrates(self):
        queue = self.tmp / "review_queue.jsonl"
        write_queue(queue, [
            make_item("c1", rule="spacing", field="artist", alt="FAKE TYPE..",
                      ref="FAKE TYPE", p_fix=0.9),
            make_item("c2", rule="unicode_typography", field="artist",
                      alt="Artist\u2010X", ref="Artist-X", p_fix=0.6,
                      reason_detail={"chars": ["U+2010"]},
                      juror={"decision": "uncertain", "p_fix": 0.5}),
        ])
        (self.tmp / "auto_suggest.jsonl").write_text(
            json.dumps(make_item("auto1", alt="A | B", ref="A; B")) + "\n",
            encoding="utf-8")
        active = self.tmp / "allowlist.toml"
        active.write_text("[artists]\nallow = []\n", encoding="utf-8")
        active_before = active.read_bytes()

        self.assertTrue(self.page.load_queue(queue))
        self.assertEqual(self.page._card_list.count(), 2)
        self.assertEqual(self.page._current_id, "c1")
        self.page.chosen_edit.setText("FAKE TYPE.")
        row = self.page.decide_current("accept_fix")
        self.assertEqual(row["chosen_value"], "FAKE TYPE.")
        self.assertEqual(self.page._current_id, "c2")
        self.assertEqual(self.page.session.counts()["decided"], 1)
        self.assertIn("accept_fix 1", self.page._counts_label.toolTip())
        self.assertIn("1", self.page._counts_label.text())

        rule_combo = self.page._rule_filter
        self.assertGreaterEqual(rule_combo.findData("spacing"), 0)
        rule_combo.setCurrentIndex(rule_combo.findData("spacing"))
        self.assertEqual([item["candidate_id"] for item in self.page._filtered],
                         ["c1"])
        self.page._reset_filters()
        self.page._search.setText("Artist\u2010X")
        self.assertEqual([item["candidate_id"] for item in self.page._filtered],
                         ["c2"])
        self.page._reset_filters()

        self.page._select_id("c2")
        row = self.page.decide_current("allowlist_add", scope="codepoint")
        self.assertEqual(row["user_decision"], "allowlist_add")
        self.assertTrue((self.tmp / "allowlist.proposed.toml").exists())
        self.assertIn("U+2010",
                      (self.tmp / "allowlist.proposed.toml").read_text(encoding="utf-8"))
        self.assertEqual(active.read_bytes(), active_before)

        self.assertIn("Kalibrierung: 2", self.page.calibration_text())
        self.page.undo_last()
        self.assertEqual(self.page.session.counts()["allowlist_add"], 0)

        self.page._view_switch.setCurrentIndex(1)
        self.assertEqual(len(self.page._auto_items), 1)

    def test_diff_markup_and_status_chips(self):
        from sortiton.gui_qt.audit_review import diff_markup
        alt_html, ref_html = diff_markup("FAKE  TYPE..", "FAKE TYPE", "light", True)
        self.assertIn("␣", alt_html)
        self.assertIn("font-weight:bold", alt_html)
        self.assertIn("FAKE", ref_html)

        queue = self.tmp / "review_queue.jsonl"
        write_queue(queue, [
            make_item("c1", alt="A  B", ref="A B"),
            make_item("c2", alt="C  D", ref="C D"),
        ])
        self.assertTrue(self.page.load_queue(queue))
        self.page.decide_current("accept_fix")
        self.assertEqual(len(self.page._filtered), 2)
        self.page._select_status_chip("open")
        self.assertEqual([item["candidate_id"] for item in self.page._filtered], ["c2"])
        self.page._select_status_chip("decided")
        self.assertEqual([item["candidate_id"] for item in self.page._filtered], ["c1"])
        self.page._select_status_chip("all")
        self.assertEqual(len(self.page._filtered), 2)

    def test_main_window_gets_audit_tab_without_changing_tools(self):
        from sortiton.gui_qt import window as window_module

        with mock.patch.object(window_module.MainWindow, "_refresh_folder_stats",
                               lambda self, page, manual=True: None):
            window = window_module.MainWindow()
        try:
            window.show()
            self.app.processEvents()
            self.assertIn("audit", window_module.TAB_KEYS)
            self.assertEqual(window_module.TAB_KEYS[-1], "tools")
            self.assertIn("audit", window._holders)
            window._show_page("audit")
            self.app.processEvents()
            self.assertTrue(window._holders["audit"].isVisible())
            self.assertIs(window._workspace.currentWidget(), window._holders["audit"])
            self.assertEqual(window._audit_page._theme, window._theme)
            self.assertFalse(window._preview_card.isVisible())
            window._show_page("tags")
            self.app.processEvents()
            self.assertTrue(window._preview_card.isVisible())
            self.assertIs(window._workspace.currentWidget(), window._splitter)
            signature = window._signature("audit")
            self.assertEqual(signature[0], "audit")
        finally:
            window.close()
            window.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
