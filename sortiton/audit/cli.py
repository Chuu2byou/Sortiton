"""CLI handlers for ``sortiton audit run|review|calibrate``."""

from __future__ import annotations

from .pipeline import run_pipeline
from .review import calibrate, run_review


def cmd_audit(args) -> int:
    sub = getattr(args, "audit_command", None)
    if sub == "run":
        result = run_pipeline(
            args.input, args.out, input_format=args.input_format, split=args.split,
            rules_path=args.rules, allowlist_path=args.allowlist,
            use_llm=not args.no_llm, juror_url=args.juror_url,
        )
        summary = result["summary"]
        zones = summary.get("zones", {})
        print(f"Audit dry-run: {summary['chunks']} Chunks, {summary['rows']} Zeilen, "
              f"{summary['candidates_total']} Kandidaten")
        print("Zonen: " + ", ".join(f"{key}={value}" for key, value in sorted(zones.items())))
        rules = sorted(summary.get("by_rule", {}).items(), key=lambda kv: (-kv[1], kv[0]))
        if rules:
            shown = ", ".join(f"{rule}={count}" for rule, count in rules[:5])
            extra = rules[5:]
            if extra:
                shown += f" (+{len(extra)} weitere Regeln: {sum(count for _, count in extra)})"
            print("Regeln: " + shown)
        print(f"FS-sanitisiert ignoriert: {summary['fs_sanitized_ignored']}; "
              f"Karten-Cap unterdrückt: {summary['suppressed_cards']}; "
              f"Juror-Aufrufe: {summary['juror_calls']}")
        if summary.get("tag_backend"):
            print(f"Tag-Reader-Backend: {summary['tag_backend']}"
                  + (f" {summary.get('tag_backends_used')}"
                     if summary.get("tag_backends_used") else ""))
        warning = summary.get("tag_backend_warning")
        if warning:
            import sys
            print(f"WARNUNG: {warning}", file=sys.stderr)
        usage = summary.get("juror_usage") or {}
        if usage.get("calls_with_usage"):
            print(f"Juror-Tokens: prompt={usage.get('prompt_tokens', 0)}, "
                  f"completion={usage.get('completion_tokens', 0)}, "
                  f"total={usage.get('total_tokens', 0)}")
        if summary.get("injections", {}).get("total"):
            print(f"Injektionen: {summary['injections']['found']}/{summary['injections']['total']} gefunden")
        print(f"Outputs: {args.out}/review_queue.jsonl, auto_suggest.jsonl, allowlisted.jsonl, "
              "fs_sanitized_ignored.jsonl, summary.json")
        return 0
    if sub == "review":
        return run_review(
            args.queue, feedback_path=args.feedback, run_id=args.run_id,
            proposal_path=args.proposal,
        )
    if sub == "calibrate":
        report = calibrate(args.feedback)
        print(f"Kalibrierung: {report['total']} Feedback-Einträge")
        print("Entscheidungen: " + ", ".join(f"{k}={v}" for k, v in sorted(report["decisions"].items())))
        for rule, counts in report["by_rule"].items():
            print(f"  {rule}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
        for bucket, counts in report["p_fix_buckets"].items():
            print(f"  {bucket}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
        print(report["message"])
        return 0
    print("Unbekanntes audit-Unterkommando")
    return 2
