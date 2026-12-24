"""Schemas and stable identifiers for review queue and feedback records."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
# Legacy CLI decisions (needs_context, skip) stay valid for old feedback files;
# the GUI review queue stores once-scoped decisions and allowlist proposals.
DECISIONS = ("accept_fix", "reject_keep", "allowlist_add", "defer_review",
             "needs_context", "skip")
SCOPES = ("item", "once", "chunk", "artist", "album", "value", "codepoint",
          "pair", "global")
ZONES = ("auto_suggest", "review", "ignored", "allowlisted")
REVIEW_REQUIRED = (
    "schema_version", "candidate_id", "split", "chunk_index", "rule", "field",
    "alt", "ref", "paths", "zone", "p_fix", "card_text",
)
FEEDBACK_REQUIRED = (
    "schema_version", "timestamp", "run_id", "candidate_id", "rule", "field",
    "alt", "ref", "evidence", "juror_snapshot", "user_decision", "scope",
    "chosen_value", "note",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def candidate_id(candidate: dict) -> str:
    payload = {
        "split": candidate.get("split", ""),
        "chunk_index": candidate.get("chunk_index"),
        "rule": candidate.get("rule", ""),
        "field": candidate.get("field", ""),
        "alt": candidate.get("alt", ""),
        "ref": candidate.get("ref", ""),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def validate_review_item(item: dict) -> list[str]:
    errors = []
    if not isinstance(item, dict):
        return ["Review-Item ist kein Objekt"]
    for key in REVIEW_REQUIRED:
        if key not in item:
            errors.append(f"Pflichtfeld fehlt: {key}")
    if item.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version muss {SCHEMA_VERSION} sein")
    if item.get("zone") not in ZONES:
        errors.append(f"ungültige zone: {item.get('zone')!r}")
    if not isinstance(item.get("paths", []), list):
        errors.append("paths muss eine Liste sein")
    if not isinstance(item.get("p_fix", 0), (int, float)) or not 0.0 <= float(item.get("p_fix", 0)) <= 1.0:
        errors.append("p_fix muss zwischen 0 und 1 liegen")
    if not isinstance(item.get("card_text"), str):
        errors.append("card_text muss Text sein")
    if not isinstance(item.get("schema_version"), int):
        errors.append("schema_version muss eine Ganzzahl sein")
    return errors


def validate_feedback(record: dict) -> list[str]:
    errors = []
    if not isinstance(record, dict):
        return ["Feedback ist kein Objekt"]
    for key in FEEDBACK_REQUIRED:
        if key not in record:
            errors.append(f"Pflichtfeld fehlt: {key}")
    if record.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version muss {SCHEMA_VERSION} sein")
    if record.get("user_decision") not in DECISIONS:
        errors.append(f"ungültige user_decision: {record.get('user_decision')!r}")
    if record.get("scope") not in SCOPES:
        errors.append(f"ungültiger scope: {record.get('scope')!r}")
    if not isinstance(record.get("evidence", []), list):
        errors.append("evidence muss eine Liste sein")
    if not isinstance(record.get("juror_snapshot", {}), (dict, type(None))):
        errors.append("juror_snapshot muss Objekt oder null sein")
    return errors


def make_review_item(candidate: dict, zone: str, p_fix: float, force_review: bool,
                     juror: dict | None, rules: dict) -> dict:
    from .prefilter import card_text
    item = {
        "schema_version": SCHEMA_VERSION,
        "candidate_id": candidate_id(candidate),
        "split": candidate.get("split", ""),
        "chunk_index": candidate.get("chunk_index"),
        "rule": candidate.get("rule", ""),
        "mode": candidate.get("mode", ""),
        "field": candidate.get("field", ""),
        "alt": candidate.get("alt", ""),
        "ref": candidate.get("ref", ""),
        "paths": list(candidate.get("paths", [])),
        "example_paths": list(candidate.get("example_paths", candidate.get("paths", [])[:3])),
        "alt_count": candidate.get("alt_count", 0),
        "ref_count": candidate.get("ref_count", 0),
        "path_supports": candidate.get("path_supports", "n/a"),
        "context": candidate.get("context", {}),
        "reason": candidate.get("reason", ""),
        "reason_detail": candidate.get("reason_detail", {}),
        "zone": zone,
        "p_fix": float(p_fix),
        "force_review": bool(force_review),
        "juror": juror,
    }
    item["card_text"] = card_text(item)
    item["card_chars"] = len(item["card_text"])
    item["est_tokens"] = max(1, (len(item["card_text"]) + 3) // 4)
    return item


def append_jsonl(path: str | Path, record: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def make_feedback(item: dict, decision: str, scope: str = "item", chosen_value: str | None = None,
                  note: str = "", run_id: str = "") -> dict:
    record = {
        "schema_version": SCHEMA_VERSION,
        "timestamp": utc_now(),
        "run_id": run_id or item.get("run_id", ""),
        "candidate_id": item.get("candidate_id", ""),
        "rule": item.get("rule", ""),
        "field": item.get("field", ""),
        "alt": item.get("alt", ""),
        "ref": item.get("ref", ""),
        "evidence": item.get("paths", []),
        "juror_snapshot": item.get("juror"),
        "user_decision": decision,
        "scope": scope,
        "chosen_value": chosen_value if chosen_value is not None else (
            item.get("ref", "") if decision == "accept_fix" else item.get("alt", "")
        ),
        "note": note,
        "p_fix": item.get("p_fix"),
    }
    errors = validate_feedback(record)
    if errors:
        raise ValueError("; ".join(errors))
    return record
