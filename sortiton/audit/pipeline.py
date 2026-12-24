"""Dry-run audit pipeline orchestration."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from .config import load_allowlist, load_rules
from .inputs import load_input
from .juror import juror_decide
from .models import SCHEMA_VERSION, make_review_item
from .prefilter import analyze_chunk, card_text, enrich_candidate, injection_match
from .routing import finalize_with_juror, route_candidate


def _unicode_codepoints(candidate: dict) -> set[str]:
    detail = candidate.get("reason_detail") or {}
    chars = detail.get("chars") or []
    if chars:
        return set(chars)
    return {f"U+{ord(ch):04X}" for ch in str(candidate.get("alt", "")) if ord(ch) > 0x7F}


def run_pipeline(source: str | Path, out_dir: str | Path, input_format: str = "auto",
                 split: str | None = None, rules_path: str | Path | None = None,
                 allowlist_path: str | Path | None = None, use_llm: bool = False,
                 juror_url: str | None = None, juror_transport=None) -> dict:
    rules = load_rules(rules_path)
    allowlist = load_allowlist(allowlist_path)
    if input_format == "tsv-jsonl":
        input_format = "auto"
    input_report = {"input_chunks": 0, "skipped_chunk_reasons": Counter()}
    juror_url = juror_url or rules.get("juror", {}).get("endpoint") or rules.get("juror", {}).get("base_url")
    chunks = load_input(source, input_format=input_format, split=split, report=input_report)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    review_items: list[dict] = []
    auto_items: list[dict] = []
    ignored_items: list[dict] = []
    allowlisted_items: list[dict] = []
    suppressed_cards = 0
    max_cards = int(rules.get("unicode", {}).get("max_cards_per_char_per_run", 20))
    char_counts: Counter = Counter()
    juror_calls = 0
    juror_usage: Counter = Counter()
    juror_usage_calls = 0
    all_candidates = []
    per_chunk = []
    injection_report = []
    by_rule = Counter()
    by_mode = Counter()
    zones = Counter()

    for chunk in chunks:
        rows = chunk["rows"]
        candidates, ignored = analyze_chunk(rows, rules)
        for cand in candidates:
            cand["split"] = chunk["split"]
            cand["chunk_index"] = chunk["chunk_index"]
            enrich_candidate(cand, rows, rules)
        for ig in ignored:
            ig["split"] = chunk["split"]
            ig["chunk_index"] = chunk["chunk_index"]
            if ig.get("type") != "fs_sanitized_ignored":
                # defensive: ignored records are never routed as candidates
                continue
            ignored_items.append(ig)
        per_chunk.append({
            "split": chunk["split"], "chunk_index": chunk["chunk_index"],
            "rows": len(rows), "candidates": len(candidates),
            "fs_sanitized_ignored": len(ignored),
            "rules": dict(Counter(c["rule"] for c in candidates)),
        })
        for cand in candidates:
            all_candidates.append(cand)
            by_rule[cand["rule"]] += 1
            by_mode[cand["mode"]] += 1
            route = route_candidate(cand, rules, allowlist)
            # cap Unicode review cards per codepoint per run
            if cand["rule"].startswith("unicode") and route["zone"] != "allowlisted":
                chars = _unicode_codepoints(cand)
                if max_cards >= 0 and any(char_counts[cp] >= max_cards for cp in chars):
                    suppressed_cards += 1
                    zones["card_capped"] += 1
                    continue
                for cp in chars:
                    char_counts[cp] += 1
            juror_result = None
            if (use_llm and juror_url and route["zone"] == "review"
                    and not route.get("allowlisted")):
                item0 = make_review_item(cand, route["zone"], route["p_fix"],
                                         route["force_review"], None, rules)
                juror_result = juror_decide(cand, item0["card_text"], rules, juror_url,
                                            transport=juror_transport)
                juror_calls += 1
                usage = juror_result.get("usage") if isinstance(juror_result, dict) else None
                if isinstance(usage, dict):
                    juror_usage_calls += 1
                    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                        if isinstance(usage.get(key), (int, float)):
                            juror_usage[key] += int(usage[key])
                route = finalize_with_juror(route, cand, juror_result)
            item = make_review_item(cand, route["zone"], route["p_fix"],
                                    route["force_review"], juror_result, rules)
            zones[route["zone"]] += 1
            if route.get("allowlisted"):
                allowlisted_items.append(item)
            elif route["zone"] == "auto_suggest":
                auto_items.append(item)
            elif route["zone"] == "ignored":
                pass
            elif route["zone"] == "review":
                review_items.append(item)

    # Injection matching against a sibling manifest, when present.
    source_path = Path(source)
    manifest = None
    if source_path.is_file():
        candidate_manifest = source_path.with_name(source_path.stem + "_manifest.json")
        if candidate_manifest.exists():
            manifest = candidate_manifest
    elif source_path.is_dir():
        manifest_path = source_path / "val_mb_mangled_manifest.json"
        if manifest_path.exists():
            manifest = manifest_path
    if manifest is not None:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        injections = data.get("injections", [])
        mangled_cands = [c for c in all_candidates if "mangled" in str(c.get("split", ""))]
        for inj in injections:
            matches = [c for c in mangled_cands if injection_match(c, inj, rules)]
            injection_report.append({
                "kind": inj.get("kind"), "field": inj.get("field"),
                "path": inj.get("path"), "alt": inj.get("mutated"),
                "original": inj.get("original"), "found": bool(matches),
                "matches": [{"rule": m["rule"], "mode": m["mode"],
                             "alt": m["alt"], "ref": m["ref"]} for m in matches],
            })

    def write_jsonl(name: str, records: list[dict]) -> None:
        with (out / name).open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    write_jsonl("review_queue.jsonl", review_items)
    write_jsonl("auto_suggest.jsonl", auto_items)
    write_jsonl("allowlisted.jsonl", allowlisted_items)
    write_jsonl("fs_sanitized_ignored.jsonl", ignored_items)
    sorted_rules = sorted(by_rule.items(), key=lambda kv: (-kv[1], kv[0]))
    summary = {
        "schema_version": SCHEMA_VERSION,
        "source": str(source_path),
        "input_format": input_format,
        "chunks": len(chunks),
        "input_chunks": int(input_report.get("input_chunks", 0)),
        "processed_chunks": len(chunks),
        "skipped_chunks": sum(int(v) for v in input_report.get("skipped_chunk_reasons", {}).values()),
        "skipped_chunk_reasons": dict(input_report.get("skipped_chunk_reasons", {})),
        "rows": sum(len(c["rows"]) for c in chunks),
        "candidates_total": len(all_candidates),
        "zones": dict(zones),
        "by_rule": dict(by_rule),
        "by_mode": dict(by_mode),
        "fs_sanitized_ignored": len(ignored_items),
        "suppressed_cards": suppressed_cards,
        "juror_calls": juror_calls,
        "juror_usage": {
            "prompt_tokens": int(juror_usage.get("prompt_tokens", 0)),
            "completion_tokens": int(juror_usage.get("completion_tokens", 0)),
            "total_tokens": int(juror_usage.get("total_tokens", 0)),
            "calls_with_usage": juror_usage_calls,
        },
        "injections": {
            "total": len(injection_report),
            "found": sum(1 for item in injection_report if item["found"]),
        },
        "injection_report": injection_report,
        "top_rules": sorted_rules[:5],
        "per_chunk": per_chunk,
        "rules_meta": rules.get("meta", {}),
    }
    if "tag_backend" in input_report:
        summary["tag_backend"] = input_report["tag_backend"]
        summary["tag_backends_used"] = dict(input_report.get("tag_backends_used", {}))
        summary["tag_backend_warning"] = input_report.get("tag_backend_warning")
        summary["mutagen_available"] = input_report.get("mutagen_available")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")
    return {
        "summary": summary,
        "review": review_items,
        "auto_suggest": auto_items,
        "ignored": ignored_items,
        "allowlisted": allowlisted_items,
        "candidates": all_candidates,
    }
