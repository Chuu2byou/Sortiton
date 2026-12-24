"""Unit and regression tests for the read-only audit pipeline.

The tests are written with ``unittest`` so they run both under pytest and with
``python3 -m unittest tests.test_audit``.
"""

from __future__ import annotations

import io
import json
import os
import pathlib
import shutil
import tempfile
import unittest

if "SORTITON_LOG_DIR" not in os.environ:
    _TMP = pathlib.Path(tempfile.mkdtemp(prefix="sortiton-audit-tests-"))
    os.environ["SORTITON_SETTINGS"] = str(_TMP / "settings.ini")
    os.environ["SORTITON_RULES"] = str(_TMP / "my_rules.ini")
    os.environ["SORTITON_LOG_DIR"] = str(_TMP / "logs")
    os.environ["SORTITON_EXPORT_DIR"] = str(_TMP / "exports")
    os.environ["SORTITON_CACHE_DIR"] = str(_TMP / "cache")
    os.environ["SORTITON_BACKUP_DIR"] = str(_TMP / "backups")

from sortiton.audit.config import load_allowlist, load_rules
from sortiton.audit.inputs import detect_format
from sortiton.audit.juror import juror_decide, parse_juror_response
from sortiton.audit.models import (
    append_jsonl,
    make_feedback,
    make_review_item,
    validate_feedback,
    validate_review_item,
)
from sortiton.audit.pipeline import run_pipeline
from sortiton.audit.prefilter import analyze_chunk, enrich_candidate, extract_tsv
from sortiton.audit.review import calibrate, run_review
from sortiton.audit.routing import finalize_with_juror, is_allowlisted, route_candidate

DATASET = pathlib.Path(
    "/home/weiting/.local/share/sortiton/finetune/dataset-p8-plus-mb-v2-compact"
)


def make_row(path, artist="Artist", albumartist=None, album="Album",
             title="Title", track="1", disc="1", year="2020", genre="Pop",
             sek="180", kbps="320", codec="flac", cover="1", gruppe="A"):
    return {
        "path": path,
        "artist": artist,
        "albumartist": albumartist if albumartist is not None else artist,
        "album": album,
        "title": title,
        "track": track,
        "disc": disc,
        "year": year,
        "genre": genre,
        "sek": sek,
        "kbps": kbps,
        "codec": codec,
        "cover": cover,
        "gruppe": gruppe,
    }


def make_jsonl(path: pathlib.Path, rows: list[dict], chunk_index: int = 1):
    header = ("path\tartist\talbumartist\talbum\ttitle\ttrack\tdisc\tyear\t"
              "genre\tsek\tkbps\tcodec\tcover\tgruppe")
    content = "## Data (TSV)\n" + header + "\n" + "\n".join(
        "\t".join(str(row.get(col, "")) for col in header.split("\t")) for row in rows
    )
    record = {
        "messages": [{"role": "user", "content": content}],
        "meta": {"chunk_index": chunk_index, "split": "test"},
    }
    path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")


def empty_allowlist():
    allow = load_allowlist()
    allow["artists"]["allow"] = []
    allow["values"] = {k: [] for k in allow["values"]}
    allow["unicode"] = {"allowed_codepoints": [], "allowed_in_value": [],
                        "allowed_in_artist": []}
    allow["pairs"]["allow"] = []
    allow["albums"]["allow"] = []
    allow["genres"]["allowed_variants"] = []
    return allow


class ConfigTests(unittest.TestCase):
    def test_defaults_load_and_validate(self):
        rules = load_rules()
        allow = load_allowlist()
        self.assertEqual(rules["meta"]["schema_version"], 1)
        self.assertLessEqual(rules["routing"]["review_p_fix_min"],
                             rules["routing"]["auto_suggest_p_fix_min"])
        self.assertIn("unicode_typography", rules["routing"]["force_review_rules"])
        self.assertNotIn("multi_artist_separator", rules["routing"]["force_review_rules"])
        self.assertEqual(rules["routing"]["multi_artist_separator_review_fields"], ["album"])
        self.assertIn("artists", allow)
        self.assertIsInstance(allow["artists"]["allow"], list)

    def test_invalid_ratio_rejected(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            bad = tmp / "bad.toml"
            bad.write_text("[thresholds]\nfuzzy_strict_ratio = 2.0\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_rules(bad)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class InputFormatTests(unittest.TestCase):
    def test_detect_format_finds_nested_audio(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            nested = tmp / "sub" / "album"
            nested.mkdir(parents=True)
            (nested / "song.m4a").write_bytes(b"")
            self.assertEqual(detect_format(tmp), "library")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_detect_format_ignores_hidden_audio_and_dirs(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            hidden_dir = tmp / ".hidden"
            hidden_dir.mkdir()
            (hidden_dir / "song.flac").write_bytes(b"")
            (tmp / ".song.m4a").write_bytes(b"")
            self.assertEqual(detect_format(tmp), "jsonl")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_summary_reports_input_processed_and_skipped_chunks(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            inp = tmp / "in.jsonl"
            make_jsonl(inp, [make_row("library/A/Album/1 - A.flac")])
            with inp.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "messages": [{"role": "user", "content": "## Task overview"}],
                    "meta": {"chunk_index": 2, "kind": "overview"},
                }, ensure_ascii=False) + "\n")
            res = run_pipeline(inp, tmp / "out")
            summary = res["summary"]
            self.assertEqual((summary["input_chunks"], summary["processed_chunks"],
                              summary["skipped_chunks"]), (2, 1, 1))
            self.assertEqual(summary["skipped_chunk_reasons"], {"empty_or_no_tsv": 1})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class PrefilterTests(unittest.TestCase):
    def setUp(self):
        self.rules = load_rules()

    def test_fs_sanitized_gap_is_ignored_not_auto_fix(self):
        rows = [
            make_row("library/A/A_B/1 - Title.flac", album="A:B"),
            make_row("library/A/A_B/2 - Other.flac", album="A:B"),
        ]
        candidates, ignored = analyze_chunk(rows, self.rules)
        self.assertFalse([c for c in candidates if c["field"] == "album"
                          and c["rule"] == "fs_sanitized"])
        fs = [i for i in ignored if i["rule"] == "fs_sanitized"]
        self.assertTrue(fs)

    def test_multi_artist_separator_artist_routes_to_auto_suggest(self):
        rows = [
            make_row("library/A; B/Album/1 - A.flac", artist="A | B"),
            make_row("library/A; B/Album/2 - B.flac", artist="A | B"),
        ]
        candidates, _ = analyze_chunk(rows, self.rules)
        sep = next(c for c in candidates if c["rule"] == "multi_artist_separator")
        enrich_candidate(sep, rows, self.rules)
        self.assertEqual(sep["path_supports"], "both")
        route = route_candidate(sep, self.rules, empty_allowlist())
        self.assertEqual(route["zone"], "auto_suggest")

    def test_multi_artist_separator_album_stays_review(self):
        rows = [
            make_row("library/A/Album/1 - A.flac", album="A | B"),
            make_row("library/A/Album/2 - B.flac", album="A | B"),
        ]
        candidates, _ = analyze_chunk(rows, self.rules)
        sep = next(c for c in candidates if c["rule"] == "multi_artist_separator")
        enrich_candidate(sep, rows, self.rules)
        route = route_candidate(sep, self.rules, empty_allowlist())
        self.assertEqual(route["zone"], "review")

    def test_multi_artist_separator_missing_space_artist_is_auto(self):
        for field in ("artist", "albumartist"):
            rows = [
                make_row("library/A;B/Album/1 - A.flac", track="1"),
                make_row("library/A;B/Album/2 - B.flac", track="2"),
            ]
            for row in rows:
                row[field] = "A;B"
            candidates, _ = analyze_chunk(rows, self.rules)
            sep = next(c for c in candidates if c["rule"] == "multi_artist_separator")
            enrich_candidate(sep, rows, self.rules)
            route = route_candidate(sep, self.rules, empty_allowlist())
            self.assertEqual(route["zone"], "auto_suggest", field)

    def test_cover_group_protects_cover_removal_and_minority(self):
        rows = [make_row(f"library/A/Album/{i} - T{i}.flac", track=str(i))
                for i in range(1, 36)]
        for row in rows:
            row["cover"] = "j"
        rows[0]["cover"] = "n"
        candidates, _ = analyze_chunk(rows, self.rules)
        clear = next(c for c in candidates
                     if c["rule"] == "cover_group" and c["alt"] == "n" and c["ref"] == "j")
        enrich_candidate(clear, rows, self.rules)
        self.assertEqual(route_candidate(clear, self.rules, empty_allowlist())["zone"],
                         "auto_suggest")

        rows = [make_row(f"library/A/Album/{i} - T{i}.flac", track=str(i))
                for i in range(1, 13)]
        for row in rows:
            row["cover"] = "n"
        for row in rows[:5]:
            row["cover"] = "j"
        candidates, _ = analyze_chunk(rows, self.rules)
        minority = next(c for c in candidates
                        if c["rule"] == "cover_group" and c["alt"] == "j" and c["ref"] == "n")
        enrich_candidate(minority, rows, self.rules)
        self.assertEqual(route_candidate(minority, self.rules, empty_allowlist())["zone"],
                         "review")

    def test_multi_artist_separator_can_be_disabled(self):
        rules = json.loads(json.dumps(self.rules))
        rules["conventions"]["multi_artist_separator"] = "ignore"
        rows = [
            make_row("library/A; B/Album/1 - A.flac", artist="A | B"),
            make_row("library/A; B/Album/2 - B.flac", artist="A | B"),
        ]
        candidates, _ = analyze_chunk(rows, rules)
        self.assertFalse([c for c in candidates if c["rule"] == "multi_artist_separator"])

    def test_fs_and_separator_do_not_double_hit(self):
        rows = [
            make_row("library/Sān‐Z; HOYO‐MiX/Album/1 - A.flac",
                     artist="Sān‐Z | HOYO‐MiX"),
            make_row("library/Sān‐Z; HOYO‐MiX/Album/2 - B.flac",
                     artist="Sān‐Z | HOYO‐MiX"),
        ]
        candidates, ignored = analyze_chunk(rows, self.rules)
        sep = [c for c in candidates if c["rule"] == "multi_artist_separator"]
        self.assertTrue(sep)
        self.assertFalse([i for i in ignored if i["field"] == "artist"])

    def test_unicode_typography_dedup_and_force_review(self):
        rows = [
            make_row("library/A/Album/1 - A.flac", artist="Artist\u2010X", albumartist="Album Artist"),
            make_row("library/A/Album/2 - B.flac", artist="Artist\u2010X", albumartist="Album Artist"),
        ]
        candidates, _ = analyze_chunk(rows, self.rules)
        typo = [c for c in candidates if c["rule"] == "unicode_typography"]
        self.assertEqual(len(typo), 1)
        self.assertEqual(typo[0]["alt"], "Artist\u2010X")
        self.assertEqual(typo[0]["ref"], "Artist-X")
        self.assertGreaterEqual(len(typo[0]["paths"]), 2)
        route = route_candidate(typo[0], self.rules, empty_allowlist())
        self.assertEqual(route["zone"], "review")

    def test_allowlist_suppresses_typography(self):
        rows = [make_row("library/A/Album/1 - A.flac", artist="Artist\u2010X")]
        candidates, _ = analyze_chunk(rows, self.rules)
        item = next(c for c in candidates if c["rule"] == "unicode_typography")
        allow = empty_allowlist()
        allow["unicode"]["allowed_codepoints"] = ["U+2010"]
        self.assertTrue(is_allowlisted(item, allow))
        self.assertEqual(route_candidate(item, self.rules, allow)["zone"], "allowlisted")

    def test_fuzzy_sayori_ratio_and_review(self):
        rows = [
            make_row("library/Sayuri/Album/1 - A.flac", artist="Sayuri"),
            make_row("library/Sayuri/Album/2 - B.flac", artist="Sayuri"),
            make_row("library/Sayori/Album/3 - C.flac", artist="Sayori"),
        ]
        candidates, _ = analyze_chunk(rows, self.rules)
        fuzzy = [c for c in candidates if c["rule"] in ("fuzzy", "fuzzy_review")]
        self.assertTrue(fuzzy)
        cand = fuzzy[0]
        self.assertAlmostEqual(cand["reason_detail"]["ratio"], 5 / 6, places=3)
        self.assertEqual(cand["mode"], "juror")
        route = route_candidate(cand, self.rules, empty_allowlist())
        self.assertEqual(route["zone"], "review")

    def test_fuzzy_current_album_unaffected(self):
        rows = [
            make_row("library/Floating Points/Calculating Infinity/1 - A.flac",
                     artist="Floating Points", album="Calculating Infinity"),
            make_row("library/Floating Points/Calculating Infinity/2 - B.flac",
                     artist="Floating Points", album="Calculating Infinity"),
        ]
        candidates, _ = analyze_chunk(rows, self.rules)
        self.assertFalse([c for c in candidates if c["field"] == "album"])

    def test_title_vs_filename_force_review(self):
        rows = [
            make_row("library/Artist/Album/4 - _#.flac", title="*#..",
                     track="4"),
        ]
        candidates, _ = analyze_chunk(rows, self.rules)
        title = [c for c in candidates if c["rule"] == "title_vs_filename"]
        self.assertTrue(title)
        self.assertIn("*#..", title[0]["ref"])
        self.assertIn("#", title[0]["ref"])
        route = route_candidate(title[0], self.rules, empty_allowlist())
        self.assertEqual(route["zone"], "review")

    def test_unseen_group_gets_no_allow_variant(self):
        rows = [
            make_row("library/A/Album/1 - A.flac", artist="A1", album="Shared"),
            make_row("library/B/Album/2 - B.flac", artist="B1", album="Shared"),
        ]
        candidates, _ignored = analyze_chunk(rows, self.rules)
        self.assertFalse([c for c in candidates if c["field"] in ("artist", "albumartist")])

    def test_unicode_card_cap_per_codepoint_per_run(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            inp = tmp / "in.jsonl"
            make_jsonl(inp, [
                make_row("library/A/Album/1 - A.flac", artist="Foo\u2010Bar",
                         albumartist="Album Artist"),
                make_row("library/A/Album/2 - B.flac", artist="Baz\u2010Qux",
                         albumartist="Album Artist"),
            ])
            rules = tmp / "rules.toml"
            rules.write_text("[unicode]\nmax_cards_per_char_per_run = 1\n", encoding="utf-8")
            res = run_pipeline(inp, tmp / "out", rules_path=rules)
            self.assertGreaterEqual(res["summary"]["suppressed_cards"], 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_cross_field_genre_variant_review(self):
        rows = [
            make_row("library/A/Album/1 - A.flac", genre="hip hop", track="1"),
            make_row("library/A/Album/2 - B.flac", genre="hip-hop", track="2"),
        ]
        candidates, _ = analyze_chunk(rows, self.rules)
        gv = [c for c in candidates if c["rule"] == "genre_variant"]
        self.assertTrue(gv)
        route = route_candidate(gv[0], self.rules, empty_allowlist())
        self.assertEqual(route["zone"], "review")


class JurorTests(unittest.TestCase):
    def setUp(self):
        self.rules = load_rules()
        rows = [
            make_row("library/A/Album/1 - A.flac", artist="Artist\u2010X",
                     title="Title"),
        ]
        candidates, _ = analyze_chunk(rows, self.rules)
        self.cand = next(c for c in candidates if c["rule"] == "unicode_typography")
        self.item = make_review_item(self.cand, "review", 0.5, False, None, self.rules)

    def test_parse_accepts_strict_json_only(self):
        ok = parse_juror_response({"choices": [{"message": {
            "content": '{"decision":"fix","p_fix":0.9,"reason":"test"}'}}]})
        self.assertEqual(ok["decision"], "fix")
        with self.assertRaises(ValueError):
            parse_juror_response({"choices": [{"message": {
                "content": "here think first then json"}}]})

    def test_timeout_invalid_json_fail_safe_review(self):
        def timeout(_url, _payload, _timeout):
            raise TimeoutError("boom")

        def bad_json(_url, _payload, _timeout):
            return {"choices": [{"message": {"content": "kein json"}}]}

        for transport in (timeout, bad_json):
            res = juror_decide(self.cand, self.item["card_text"], self.rules,
                               "http://127.0.0.1:1/v1/chat/completions", transport)
            self.assertEqual(res["decision"], "uncertain")
            self.assertEqual(res["p_fix"], 0.5)
            final = finalize_with_juror({"zone": "review"}, self.cand, res)
            self.assertEqual(final["zone"], "review")

    def test_valid_juror_never_auto_fixes(self):
        def ok(_url, payload, _timeout):
            self.assertIn("logprobs", payload)
            self.assertEqual(payload["chat_template_kwargs"], {"enable_thinking": False})
            return {"choices": [{"message": {
                "content": '{"decision":"fix","p_fix":0.99,"reason":"ok"}',
                "logprobs": {"content": []}}}]}

        res = juror_decide(self.cand, self.item["card_text"], self.rules,
                           "http://127.0.0.1:1/v1/chat/completions", ok)
        self.assertEqual(res["decision"], "fix")
        final = finalize_with_juror({"zone": "review"}, self.cand, res)
        self.assertEqual(final["zone"], "review")

    def test_allowlist_suppresses_juror_call(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            inp = tmp / "in.jsonl"
            make_jsonl(inp, [
                make_row("library/Sayuri/Album/1 - A.flac", artist="Sayuri"),
                make_row("library/Sayuri/Album/2 - B.flac", artist="Sayuri"),
                make_row("library/Sayori/Album/3 - C.flac", artist="Sayori"),
            ])
            allow = tmp / "allow.toml"
            allow.write_text('[artists]\nallow = ["Sayori", "Sayuri"]\n', encoding="utf-8")

            def must_not_call(*_args):
                raise AssertionError("Juror must not be called for allowlisted candidate")

            res = run_pipeline(inp, tmp / "out", rules_path=None, allowlist_path=allow,
                               use_llm=True, juror_url="http://127.0.0.1:1/v1/chat/completions",
                               juror_transport=must_not_call)
            self.assertEqual(res["summary"]["juror_calls"], 0)
            self.assertGreaterEqual(res["summary"]["zones"].get("allowlisted", 0), 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.rules = load_rules()
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.inp = self.tmp / "in.jsonl"
        make_jsonl(self.inp, [
            make_row("library/Sayuri/Album/1 - A.flac", artist="Sayuri"),
            make_row("library/Sayuri/Album/2 - B.flac", artist="Sayuri"),
            make_row("library/Sayori/Album/3 - C.flac", artist="Sayori"),
        ])
        self.out = self.tmp / "out"
        self.res = run_pipeline(self.inp, self.out)
        self.queue = self.out / "review_queue.jsonl"
        self.items = [json.loads(line) for line in self.queue.read_text(encoding="utf-8").splitlines() if line.strip()]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_review_queue_schema(self):
        self.assertTrue(self.items)
        for item in self.items:
            self.assertEqual(validate_review_item(item), [])

    def test_accept_feedback_and_30_entry_calibration(self):
        feedback = self.out / "feedback.jsonl"
        run_review(self.queue, feedback, run_id="test", input_func=lambda _p: "a",
                   output_func=lambda _s: None, interactive=True, proposal_path=self.out / "proposal.toml")
        rows = [json.loads(l) for l in feedback.read_text(encoding="utf-8").splitlines() if l.strip()]
        self.assertTrue(rows)
        self.assertEqual(rows[0]["user_decision"], "accept_fix")
        self.assertEqual(validate_feedback(rows[0]), [])
        self.assertTrue(rows[0].get("candidate_id"))
        self.assertIn("p_fix", rows[0])
        # pad to 30 entries and calibrate
        for _ in range(30 - len(rows)):
            append_jsonl(feedback, make_feedback(self.items[0], "accept_fix", run_id="test"))
        report = calibrate(feedback)
        self.assertEqual(report["total"], 30)
        self.assertFalse(report["insufficient_data"])
        self.assertIn("by_rule", report)
        self.assertIn("p_fix_buckets", report)

    def test_reject_creates_proposal_but_never_edits_active_allowlist(self):
        allow = self.tmp / "allow.toml"
        allow.write_text("[artists]\nallow = []\n", encoding="utf-8")
        proposal = self.out / "allowlist.proposed.toml"
        feedback = self.out / "feedback_reject.jsonl"
        run_review(self.queue, feedback, run_id="test", input_func=lambda _p: "k",
                   output_func=lambda _s: None, interactive=True, proposal_path=proposal)
        self.assertTrue(proposal.exists())
        text = proposal.read_text(encoding="utf-8")
        self.assertIn("Sayori", text)
        self.assertEqual(allow.read_text(encoding="utf-8"), "[artists]\nallow = []\n")

    def test_no_allowlist_entry_for_single_substring_or_unseen_pair(self):
        rows = [
            make_row("library/A/Album/1 - A.flac", albumartist="A", artist="A"),
            make_row("library/B/Album/2 - B.flac", albumartist="B", artist="B"),
        ]
        candidates, _ignored = analyze_chunk(rows, self.rules)
        self.assertFalse([c for c in candidates if c["field"] == "albumartist"])


@unittest.skipUnless(DATASET.exists(), "MB regression dataset not present")
class RegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp())
        cls.rules = load_rules()
        cls.mangled = run_pipeline(DATASET / "val_mb_mangled.jsonl", cls.tmp / "mangled",
                                   split="val_mb_mangled")
        cls.mb = run_pipeline(DATASET / "val_mb.jsonl", cls.tmp / "mb", split="val_mb")
        cls.p8 = run_pipeline(DATASET / "val_p8.jsonl", cls.tmp / "p8", split="val_p8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_mangled_recalls_all_seven_injections(self):
        self.assertEqual(self.mangled["summary"]["injections"], {"total": 7, "found": 7})
        self.assertTrue(all(r["found"] for r in self.mangled["summary"]["injection_report"]))
        self.assertGreater(self.mangled["summary"]["fs_sanitized_ignored"], 0)

    def test_val_mb_chunk35_has_zero_candidates(self):
        cands = [c for c in self.mb["candidates"] if c["chunk_index"] == 35]
        self.assertEqual(cands, [])

    def test_val_p8_summary_chunk_counts(self):
        summary = self.p8["summary"]
        self.assertEqual((summary["input_chunks"], summary["processed_chunks"],
                          summary["skipped_chunks"]), (8, 7, 1))
        self.assertEqual(summary["skipped_chunk_reasons"], {"empty_or_no_tsv": 1})

    def test_val_p8_separator_candidates_and_no_double_hit(self):
        c5 = [c for c in self.p8["candidates"]
              if c["chunk_index"] == 5 and c["rule"] == "multi_artist_separator"]
        c45 = [c for c in self.p8["candidates"]
               if c["chunk_index"] == 45 and c["rule"] == "multi_artist_separator"]
        self.assertTrue(c5)
        self.assertTrue(c45)
        self.assertTrue(any(c["alt"] == "AKINO | bless4" and c["ref"] == "AKINO; bless4" for c in c5))
        self.assertTrue(any("Sān‐Z | HOYO‐MiX" in c["alt"] for c in c45))
        auto_sep = [c for c in self.p8["auto_suggest"] if c["rule"] == "multi_artist_separator"]
        review_sep = [c for c in self.p8["review"] if c["rule"] == "multi_artist_separator"]
        self.assertEqual(len(auto_sep), 15)
        self.assertEqual(len(review_sep), 2)
        self.assertTrue(all(c["field"] in ("artist", "albumartist") for c in auto_sep))
        self.assertTrue(all(c["alt_count"] == c["ref_count"] for c in review_sep))
        self.assertTrue(auto_sep)
        ignored45 = [i for i in self.p8["ignored"]
                     if i["chunk_index"] == 45 and "HOYO" in str(i.get("alt", ""))]
        self.assertEqual(ignored45, [])

    def test_unicode_typography_candidates_are_typography_only(self):
        typo = [c for c in self.mb["candidates"] if c["rule"] == "unicode_typography"]
        self.assertTrue(typo)
        for c in typo:
            self.assertNotIn("…", c["alt"])
            self.assertNotIn("ö", c["alt"])

    def test_allowlist_for_unseen_genre_variant_is_not_global(self):
        cands, _ = analyze_chunk([
            make_row("library/A/Album/1 - A.flac", genre="hip hop", track="1"),
            make_row("library/A/Album/2 - B.flac", genre="hip-hop", track="2"),
        ], self.rules)
        gv = [c for c in cands if c["rule"] == "genre_variant"]
        self.assertTrue(gv)
        self.assertFalse(is_allowlisted(gv[0], empty_allowlist()))

    def test_dry_run_does_not_touch_input(self):
        src = self.tmp / "input.jsonl"
        src.write_bytes((DATASET / "val_mb_mangled.jsonl").read_bytes())
        before = src.read_bytes()
        out = self.tmp / "run_out"
        run_pipeline(src, out, split="val_mb_mangled")
        self.assertEqual(src.read_bytes(), before)
        for name in ("review_queue.jsonl", "auto_suggest.jsonl", "allowlisted.jsonl",
                     "fs_sanitized_ignored.jsonl", "summary.json"):
            self.assertTrue((out / name).exists(), name)
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["zones"].get("allowlisted", 0), 0)


if __name__ == "__main__":
    unittest.main()
