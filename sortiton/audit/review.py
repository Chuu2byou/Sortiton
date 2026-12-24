"""Interactive review, append-only feedback, and calibration."""

from __future__ import annotations

import json
import tomllib
from collections import Counter
from pathlib import Path

from .config import DEFAULT_ALLOWLIST_PATH
from .models import (
    DECISIONS,
    append_jsonl,
    make_feedback,
    utc_now,
    validate_feedback,
    validate_review_item,
)

STATUS_OPEN = "open"
STATUS_DECIDED = "decided"
STATUS_DEFERRED = "deferred"

_DECIDED = frozenset({"accept_fix", "reject_keep", "allowlist_add"})
_DEFERRED = frozenset({"defer_review", "needs_context"})
_ALLOWLIST_SCOPES = ("artist", "value", "codepoint", "pair")


def read_jsonl(path: str | Path) -> list[dict]:
    rows = []
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_no}: ungültiges JSON: {exc}") from exc
        if not isinstance(record, dict):
            raise ValueError(f"{path}:{line_no}: erwartet JSON-Objekt")
        rows.append(record)
    return rows


def decision_status(decision: str | None) -> str:
    """``open`` / ``decided`` / ``deferred`` for one latest feedback decision."""
    if decision in _DECIDED:
        return STATUS_DECIDED
    if decision in _DEFERRED:
        return STATUS_DEFERRED
    return STATUS_OPEN


def _norm_codepoint(value: object) -> str:
    if isinstance(value, int):
        return f"U+{value:04X}"
    text = str(value).strip()
    if text.upper().startswith("U+"):
        return "U+" + text[2:].upper().zfill(4)
    if len(text) == 1:
        return f"U+{ord(text):04X}"
    try:
        return f"U+{int(text, 16):04X}"
    except ValueError:
        return text.upper()


def codepoints_in(text: str) -> list[str]:
    """Every non-ASCII codepoint of ``text`` in order of appearance."""
    found: list[str] = []
    for char in str(text or ""):
        if ord(char) > 0x7F:
            code = f"U+{ord(char):04X}"
            if code not in found:
                found.append(code)
    return found


def item_codepoints(item: dict) -> list[str]:
    """Codepoints that describe a card: flagged reason chars plus alt/ref."""
    found: list[str] = []
    detail = item.get("reason_detail") or {}
    for char in detail.get("chars") or []:
        code = _norm_codepoint(char)
        if code not in found:
            found.append(code)
    for value in (item.get("alt", ""), item.get("ref", "")):
        for code in codepoints_in(value):
            if code not in found:
                found.append(code)
    return found


def _toml_string(value: object) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def _is_forbidden_proposal_path(path: Path) -> bool:
    """The active allowlist must never be written by a proposal helper."""
    try:
        resolved = path.expanduser().resolve()
    except OSError:
        resolved = path
    if resolved == DEFAULT_ALLOWLIST_PATH.resolve():
        return True
    return path.name.lower() in {"allowlist.toml", "audit_allowlist.default.toml",
                                 "audit_allowlist.toml"}


def _empty_proposal() -> dict:
    return {
        "artists": {"allow": []},
        "values": {"artist": [], "albumartist": [], "album": [],
                   "title": [], "genre": []},
        "unicode": {"allowed_codepoints": [], "allowed_in_value": [],
                    "allowed_in_artist": []},
        "pairs": {"allow": []},
        "albums": {"allow": []},
        "genres": {"allowed_variants": []},
    }


def _proposal_strings(data: dict, section: str, key: str) -> list[str]:
    raw = (data.get(section) or {}).get(key) or []
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for value in raw:
        text = str(value)
        folded = text.casefold()
        if folded in seen:
            continue
        seen.add(folded)
        out.append(text)
    return out


def _proposal_pairs(data: dict) -> list[dict]:
    raw = (data.get("pairs") or {}).get("allow") or []
    out: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        clean = {key: str(entry.get(key, "")) for key in ("field", "alt", "ref")}
        key = tuple(clean[name].casefold() for name in ("field", "alt", "ref"))
        if key in seen:
            continue
        seen.add(key)
        out.append(clean)
    return out


def read_proposal(path: str | Path) -> dict:
    """Read our generated proposal (or an older one) into the full schema."""
    path = Path(path)
    data = _empty_proposal()
    if not path.exists():
        return data
    try:
        loaded = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError):
        loaded = {}
    for section in ("artists", "albums", "genres"):
        key = "allowed_variants" if section == "genres" else "allow"
        data[section][key] = _proposal_strings(loaded, section, key)
    for field in data["values"]:
        data["values"][field] = _proposal_strings(loaded, "values", field)
    for key in data["unicode"]:
        data["unicode"][key] = _proposal_strings(loaded, "unicode", key)
    data["pairs"]["allow"] = _proposal_pairs(loaded)
    return data


def _inline_array(values: list[str]) -> str:
    return "[" + ", ".join(_toml_string(value) for value in values) + "]"


def write_proposal(path: str | Path, data: dict) -> None:
    """Write the full, loadable proposal TOML; never the active allowlist."""
    path = Path(path)
    if _is_forbidden_proposal_path(path):
        raise ValueError(f"Aktive Allowlist darf nicht als Vorschlag geschrieben werden: {path}")
    lines = [
        "# Generated by Sortiton audit review. Copy reviewed entries into the active",
        "# allowlist by hand; this file is never loaded automatically.",
        "",
        "[artists]",
        "allow = " + _inline_array(data["artists"]["allow"]),
        "",
        "[values]",
    ]
    for field, values in data["values"].items():
        lines.append(f"{field} = {_inline_array(values)}")
    lines.extend(["", "[unicode]"])
    for key, values in data["unicode"].items():
        lines.append(f"{key} = {_inline_array(values)}")
    lines.extend(["", "[pairs]", "allow = ["])
    for pair in data["pairs"]["allow"]:
        lines.append(
            "  { field = " + _toml_string(pair.get("field", ""))
            + ", alt = " + _toml_string(pair.get("alt", ""))
            + ", ref = " + _toml_string(pair.get("ref", "")) + " },")
    lines.extend([
        "]",
        "",
        "[albums]",
        "allow = " + _inline_array(data["albums"]["allow"]),
        "",
        "[genres]",
        "allowed_variants = " + _inline_array(data["genres"]["allowed_variants"]),
        "",
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _add_unique(values: list[str], value: str) -> bool:
    text = str(value)
    if not text.strip():
        return False
    if any(str(existing).casefold() == text.casefold() for existing in values):
        return False
    values.append(text)
    return True


def propose_allowlist(proposal_path: str | Path, item: dict, scope: str = "pair",
                      value: str | None = None) -> dict:
    """Add one reviewed allowlist entry to the proposal, idempotently."""
    if scope not in _ALLOWLIST_SCOPES:
        raise ValueError(f"Unbekannter Allowlist-Scope: {scope!r}")
    path = Path(proposal_path)
    data = read_proposal(path)
    chosen = item.get("alt", "") if value is None else value
    if scope == "artist":
        _add_unique(data["artists"]["allow"], chosen)
    elif scope == "value":
        field = str(item.get("field", ""))
        field = {"album_artist": "albumartist"}.get(field, field)
        if field not in data["values"]:
            field = "artist"
        _add_unique(data["values"][field], chosen)
    elif scope == "codepoint":
        codes = item_codepoints(item)
        if not codes:
            raise ValueError("Karte enthält keinen Unicode-Codepoint für Scope 'codepoint'")
        for code in codes:
            _add_unique(data["unicode"]["allowed_codepoints"], code)
    else:
        pair = {
            "field": str(item.get("field", "")),
            "alt": str(item.get("alt", "")),
            "ref": str(item.get("ref", "")),
        }
        key = tuple(pair[name].casefold() for name in ("field", "alt", "ref"))
        existing = {
            tuple(str(entry.get(name, "")).casefold() for name in ("field", "alt", "ref"))
            for entry in data["pairs"]["allow"]
        }
        if key not in existing:
            data["pairs"]["allow"].append(pair)
    write_proposal(path, data)
    return data


def _propose_allowlist(item: dict, proposal_path: Path) -> None:
    """Legacy CLI helper: keep a rejected pair as proposal, never auto-loaded."""
    propose_allowlist(proposal_path, item, scope="pair")


def run_review(queue_path: str | Path, feedback_path: str | Path | None = None,
               run_id: str = "", input_func=input, output_func=print,
               proposal_path: str | Path | None = None, interactive: bool = True) -> int:
    items = read_jsonl(queue_path)
    for item in items:
        errors = validate_review_item(item)
        if errors:
            raise ValueError(f"Review-Queue ungültig: {'; '.join(errors)}")
    feedback_path = Path(feedback_path) if feedback_path else Path(queue_path).with_name("feedback.jsonl")
    proposal_path = Path(proposal_path) if proposal_path else feedback_path.with_name("allowlist.proposed.toml")
    handled = 0
    for item in items:
        output_func("\n" + item.get("card_text", ""))
        if not interactive:
            handled += 1
            continue
        choice = ""
        while choice not in ("a", "k", "w", "s", "q"):
            try:
                choice = input_func("a=accept_fix  k=reject_keep  w=needs_context  s=skip  q=quit: ").strip().lower()
            except EOFError:
                return 0
            if not choice:
                choice = "s"
        if choice == "q":
            break
        mapping = {"a": "accept_fix", "k": "reject_keep", "w": "needs_context", "s": "skip"}
        decision = mapping[choice]
        if decision == "skip":
            continue
        note = ""
        if decision == "needs_context":
            try:
                note = input_func("Kontext/Notiz (optional): ").strip()
            except EOFError:
                note = ""
        record = make_feedback(item, decision, scope="item", note=note, run_id=run_id)
        append_jsonl(feedback_path, record)
        if decision == "reject_keep":
            _propose_allowlist(item, proposal_path)
        handled += 1
    return 0


def calibration_report(rows: list[dict]) -> dict:
    """Calibration counts over validated feedback rows (shared with the GUI)."""
    by_rule: dict[str, Counter] = {}
    buckets: dict[str, Counter] = {}
    decisions = Counter()
    for row in rows:
        rule = row.get("rule", "")
        by_rule.setdefault(rule, Counter())[row["user_decision"]] += 1
        decisions[row["user_decision"]] += 1
        p_fix = row.get("p_fix")
        if not isinstance(p_fix, (int, float)):
            snap = row.get("juror_snapshot") or {}
            p_fix = snap.get("p_fix") if isinstance(snap, dict) else None
        if isinstance(p_fix, (int, float)):
            if p_fix < 0.25:
                bucket = "low_0.00-0.25"
            elif p_fix < 0.85:
                bucket = "mid_0.25-0.85"
            else:
                bucket = "high_0.85-1.00"
            buckets.setdefault(bucket, Counter())[row["user_decision"]] += 1
    enough = len(rows) >= 30
    report = {
        "total": len(rows),
        "decisions": dict(decisions),
        "by_rule": {rule: dict(counts) for rule, counts in sorted(by_rule.items())},
        "p_fix_buckets": {bucket: dict(counts) for bucket, counts in sorted(buckets.items())},
        "insufficient_data": not enough,
        "message": "ausreichende Datenmenge" if enough else "<30 entries — zu wenige Daten für belastbare Kalibrierung",
    }
    return report


def _validated_feedback_rows(path: Path) -> list[dict]:
    rows = read_jsonl(path) if path.exists() else []
    for row in rows:
        errors = validate_feedback(row)
        if errors:
            raise ValueError(f"Feedback ungültig: {'; '.join(errors)}")
    return rows


def calibrate(feedback_path: str | Path) -> dict:
    rows = read_jsonl(feedback_path)
    for row in rows:
        errors = validate_feedback(row)
        if errors:
            raise ValueError(f"Feedback ungültig: {'; '.join(errors)}")
    return calibration_report(rows)


def format_calibration(report: dict) -> str:
    """Human-readable calibration lines (CLI and GUI show the same numbers)."""
    lines = [f"Kalibrierung: {report['total']} Feedback-Einträge"]
    if report.get("decisions"):
        lines.append("Entscheidungen: " + ", ".join(
            f"{k}={v}" for k, v in sorted(report["decisions"].items())))
    for rule, counts in report.get("by_rule", {}).items():
        lines.append(f"  {rule}: " + ", ".join(
            f"{k}={v}" for k, v in sorted(counts.items())))
    for bucket, counts in report.get("p_fix_buckets", {}).items():
        lines.append(f"  {bucket}: " + ", ".join(
            f"{k}={v}" for k, v in sorted(counts.items())))
    if report.get("message"):
        lines.append(str(report["message"]))
    return "\n".join(lines)


class ReviewSession:
    """Headless state of the audit review view: queue, resume, filters, writes.

    All file writes go to ``feedback.jsonl`` (append-only) and
    ``allowlist.proposed.toml``; the queue and the active allowlist stay
    untouched.
    """

    def __init__(self, queue_path: str | Path,
                 feedback_path: str | Path | None = None,
                 proposal_path: str | Path | None = None,
                 run_id: str = "") -> None:
        self.queue_path = Path(queue_path)
        self.feedback_path = (Path(feedback_path) if feedback_path
                              else self.queue_path.with_name("feedback.jsonl"))
        self.proposal_path = (Path(proposal_path) if proposal_path
                              else self.feedback_path.with_name("allowlist.proposed.toml"))
        self.run_id = run_id
        self.items: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self.feedback_rows: list[dict] = []
        self.latest: dict[str, dict] = {}
        self._order: dict[str, int] = {}
        self._undo: list[tuple[str, dict | None]] = []
        self._check_feedback_path(self.feedback_path)
        self._check_proposal_path(self.proposal_path)
        self.reload()

    # --- loading / resume -------------------------------------------------
    def reload(self) -> None:
        """Read the queue and resume from the latest feedback per card."""
        items = read_jsonl(self.queue_path)
        for item in items:
            errors = validate_review_item(item)
            if errors:
                raise ValueError(f"Review-Queue ungültig: {'; '.join(errors)}")
        self.items = items
        self.by_id = {}
        self._order = {}
        for index, item in enumerate(items):
            cid = item.get("candidate_id", "")
            self.by_id[cid] = item
            self._order[cid] = index
        self.reload_feedback()

    def reload_feedback(self) -> None:
        self._set_feedback_rows(_validated_feedback_rows(self.feedback_path))

    def _set_feedback_rows(self, rows: list[dict]) -> None:
        self.feedback_rows = rows
        self.latest = {}
        for row in rows:
            cid = row.get("candidate_id", "")
            if cid:
                self.latest[cid] = row

    @staticmethod
    def _same_path(first: str | Path, second: str | Path) -> bool:
        try:
            return Path(first).expanduser().resolve() == Path(second).expanduser().resolve()
        except OSError:
            return Path(first) == Path(second)

    def _check_feedback_path(self, path: str | Path) -> None:
        if self._same_path(path, self.queue_path):
            raise ValueError(
                f"Feedback darf die Review-Queue nicht überschreiben: {path}")

    def _check_proposal_path(self, path: str | Path) -> None:
        candidate = Path(path)
        if self._same_path(candidate, self.queue_path):
            raise ValueError(
                f"Allowlist-Vorschlag darf die Review-Queue nicht überschreiben: {candidate}")
        if self._same_path(candidate, self.feedback_path):
            raise ValueError(
                f"Allowlist-Vorschlag darf die Feedback-Datei nicht überschreiben: {candidate}")
        if _is_forbidden_proposal_path(candidate):
            raise ValueError(
                f"Aktive Allowlist darf nicht als Vorschlag geschrieben werden: {candidate}")

    def set_paths(self, feedback_path: str | Path | None = None,
                  proposal_path: str | Path | None = None) -> None:
        """Change the two output paths explicitly; keeps the old path on error."""
        new_feedback = (Path(feedback_path) if feedback_path is not None
                        else self.feedback_path)
        new_proposal = (Path(proposal_path) if proposal_path is not None
                        else self.proposal_path)
        rows = None
        if feedback_path is not None:
            self._check_feedback_path(new_feedback)
            rows = _validated_feedback_rows(new_feedback)
        if proposal_path is not None:
            if self._same_path(new_proposal, self.queue_path):
                raise ValueError(
                    f"Allowlist-Vorschlag darf die Review-Queue nicht überschreiben: {new_proposal}")
            if self._same_path(new_proposal, new_feedback):
                raise ValueError(
                    f"Allowlist-Vorschlag darf die Feedback-Datei nicht überschreiben: {new_proposal}")
            if _is_forbidden_proposal_path(new_proposal):
                raise ValueError(
                    f"Aktive Allowlist darf nicht als Vorschlag geschrieben werden: {new_proposal}")
        if rows is not None:
            self.feedback_path = new_feedback
            self._set_feedback_rows(rows)
        if proposal_path is not None:
            self.proposal_path = new_proposal

    @property
    def auto_suggest_path(self) -> Path:
        return self.queue_path.with_name("auto_suggest.jsonl")

    @property
    def summary_path(self) -> Path:
        return self.queue_path.with_name("summary.json")

    def auto_suggest_items(self) -> list[dict]:
        if not self.auto_suggest_path.exists():
            return []
        return read_jsonl(self.auto_suggest_path)

    # --- state ------------------------------------------------------------
    def record_for(self, candidate_id: str) -> dict | None:
        return self.latest.get(candidate_id)

    def decision_for(self, candidate_id: str) -> str:
        row = self.latest.get(candidate_id)
        return str(row.get("user_decision", "")) if row else ""

    def status(self, candidate_id: str) -> str:
        return decision_status(self.decision_for(candidate_id) or None)

    def counts(self) -> dict:
        counts = {
            "total": len(self.items),
            "accept_fix": 0, "reject_keep": 0, "allowlist_add": 0,
            "defer_review": 0, "needs_context": 0,
            "skip": 0, "open": 0, "decided": 0, "deferred": 0,
        }
        for item in self.items:
            decision = self.decision_for(item.get("candidate_id", ""))
            if not decision or decision not in counts:
                counts["open"] += 1
                continue
            counts[decision] += 1
            state = decision_status(decision)
            if state == STATUS_DECIDED:
                counts["decided"] += 1
            elif state == STATUS_DEFERRED:
                counts["deferred"] += 1
            else:
                counts["open"] += 1
        return counts

    def options(self) -> dict:
        rules: Counter = Counter()
        fields: Counter = Counter()
        codepoints: Counter = Counter()
        juror: Counter = Counter()
        for item in self.items:
            rules[item.get("rule", "")] += 1
            fields[item.get("field", "")] += 1
            for code in item_codepoints(item):
                codepoints[code] += 1
            decision = self.juror_decision(item)
            juror[decision or "none"] += 1
        return {
            "rules": sorted(rules.items(), key=lambda kv: (-kv[1], kv[0])),
            "fields": sorted(fields.items(), key=lambda kv: (-kv[1], kv[0])),
            "codepoints": sorted(codepoints.items(), key=lambda kv: (-kv[1], kv[0])),
            "juror": dict(juror),
        }

    # --- filtering / sorting ---------------------------------------------
    def juror_decision(self, item: dict) -> str:
        juror = item.get("juror")
        if not isinstance(juror, dict):
            return ""
        return str(juror.get("decision", "")).strip().lower()

    def _matches(self, item: dict, *, status: str, rule: str, field: str,
                 juror: str, codepoint: str, search: str) -> bool:
        cid = item.get("candidate_id", "")
        if status and status != "all" and self.status(cid) != status:
            return False
        if rule and item.get("rule", "") != rule:
            return False
        if field and item.get("field", "") != field:
            return False
        if juror and juror != "all":
            decision = self.juror_decision(item)
            if juror == "none":
                if decision:
                    return False
            elif decision != juror:
                return False
        if codepoint:
            wanted = _norm_codepoint(codepoint)
            if wanted not in item_codepoints(item):
                return False
        if search:
            needle = search.casefold()
            haystack = "\n".join([
                str(item.get("alt", "")), str(item.get("ref", "")),
                str(item.get("reason", "")), " ".join(
                    str(path) for path in (item.get("paths") or [])),
            ]).casefold()
            if needle not in haystack:
                return False
        return True

    def filtered(self, *, status: str = "all", rule: str = "", field: str = "",
                 juror: str = "all", codepoint: str = "", search: str = "",
                 sort: str = "queue") -> list[dict]:
        """Cards matching every active filter, in the requested order."""
        matches = [
            item for item in self.items
            if self._matches(item, status=status, rule=rule, field=field,
                             juror=juror, codepoint=codepoint, search=search)
        ]

        def p_fix(item: dict) -> float:
            value = item.get("p_fix")
            return float(value) if isinstance(value, (int, float)) else 0.5

        if sort == "p_fix_desc":
            matches.sort(key=lambda item: (-p_fix(item),
                                           self._order.get(item["candidate_id"], 0)))
        elif sort == "p_fix_asc":
            matches.sort(key=lambda item: (p_fix(item),
                                           self._order.get(item["candidate_id"], 0)))
        elif sort == "uncertain_first":
            matches.sort(key=lambda item: (abs(p_fix(item) - 0.5),
                                           self._order.get(item["candidate_id"], 0)))
        return matches

    # --- decisions --------------------------------------------------------
    def record(self, candidate_id: str, decision: str, *,
               chosen_value: str | None = None, note: str = "",
               scope: str = "once") -> dict:
        """Append one feedback record and update the allowlist proposal."""
        if decision not in DECISIONS:
            raise ValueError(f"ungültige user_decision: {decision!r}")
        item = self.by_id.get(candidate_id)
        if item is None:
            raise KeyError(f"candidate_id nicht in der Queue: {candidate_id}")
        self._check_feedback_path(self.feedback_path)
        if decision == "allowlist_add":
            if scope not in _ALLOWLIST_SCOPES:
                raise ValueError(f"Allowlist-Scope erwartet: {scope!r}")
            self._check_proposal_path(self.proposal_path)
            propose_allowlist(self.proposal_path, item, scope=scope,
                              value=chosen_value)
        previous = self.latest.get(candidate_id)
        row = make_feedback(item, decision, scope=scope, chosen_value=chosen_value,
                            note=note, run_id=self.run_id)
        append_jsonl(self.feedback_path, row)
        self.feedback_rows.append(row)
        self.latest[candidate_id] = row
        self._undo.append((candidate_id, dict(previous) if previous else None))
        return row

    def undo(self) -> dict | None:
        """Undo the last decision of this session by appending a record."""
        if not self._undo:
            return None
        candidate_id, previous = self._undo.pop()
        if previous is not None:
            row = dict(previous)
            row["timestamp"] = utc_now()
        else:
            item = self.by_id.get(candidate_id)
            if item is None:
                return None
            row = make_feedback(item, "defer_review", scope="once", note="undo")
        append_jsonl(self.feedback_path, row)
        self.feedback_rows.append(row)
        self.latest[candidate_id] = row
        return row

    def calibration(self) -> dict:
        """Calibration over the current feedback, same numbers as the CLI."""
        return calibration_report(self.feedback_rows)
