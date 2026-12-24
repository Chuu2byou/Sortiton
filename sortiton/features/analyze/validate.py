"""Deterministic validation of model suggestions against the export."""

from __future__ import annotations

import configparser
import re
from dataclasses import dataclass
from typing import Any

from ... import rules
from ...tags import MULTI_VALUE_FIELDS
from ..fixes import parse as fixes_parse
from . import prompt
from .export_reader import ExportData
from .variants import fold, is_variant

_VALUE_SPLIT = re.compile(r"\s*[|;]\s*")
_EXPORT_FIELD = {"album_artist": "albumartist"}
_COLUMN_FIELD = {"album_artist": "albumartist"}
_SECTION_ORDER = ("artist", "artist_regex", "genre", "protected")
_SECTION_TITLE = {
    "artist": "Artist",
    "artist_regex": "Artist Regex",
    "genre": "Genre",
    "protected": "Protected",
}


@dataclass(frozen=True)
class LibraryIndex:
    """All rows of the export, for validation and rule simulation."""

    paths: frozenset[str]
    cell: dict[tuple[str, str], str]
    artist_values: frozenset[str]
    genre_values: frozenset[str]


def build_index(export: ExportData) -> LibraryIndex:
    """Build the global validation index from the export rows."""
    paths: set[str] = set()
    cell: dict[tuple[str, str], str] = {}
    artists: set[str] = set()
    genres: set[str] = set()
    for row in export.rows:
        paths.add(row.path)
        for column, raw in row.cells.items():
            cell[(row.path, column)] = raw
        for column in ("artist", "albumartist"):
            value = row.cells.get(column, "")
            if value.strip():
                artists.add(value)
        genre = row.cells.get("genre", "")
        if genre.strip():
            genres.add(genre)
    return LibraryIndex(frozenset(paths), cell, frozenset(artists),
                        frozenset(genres))


@dataclass(frozen=True)
class AcceptedFix:
    """A validated correction, ready for ``fixes.vorschlag.csv``."""

    path: str
    field: str
    old: str
    new: str
    chunk: int


@dataclass(frozen=True)
class AcceptedRule:
    """A validated rule suggestion."""

    section: str
    key: str
    value: str
    chunk: int


@dataclass(frozen=True)
class RuleWarning:
    """A warning for a rule that changes more values than its key."""

    section: str
    key: str
    value: str
    chunk: int
    examples: tuple[str, ...]


@dataclass(frozen=True)
class Finding:
    """A cleaned finding."""

    chunk: int
    category: str
    path: str
    field: str
    observation: str
    suggestion: str


@dataclass(frozen=True)
class Rejected:
    """A rejected suggestion and the reason it was rejected."""

    kind: str
    chunk: int
    reason: str
    params: dict[str, Any]
    item: dict[str, str]
    source: str = "model"


@dataclass(frozen=True)
class ValidationResult:
    """Everything the output writers need."""

    fixes: list[AcceptedFix]
    rules: list[AcceptedRule]
    warnings: list[RuleWarning]
    findings: list[Finding]
    rejected: list[Rejected]


@dataclass
class _FixCandidate:
    chunk: int
    path: str
    internal: str
    field: str
    old: str
    new: str
    new_norm: tuple
    old_norm: tuple
    cell: str


@dataclass
class _RuleCandidate:
    section: str
    key: str
    value: str
    chunk: int
    block: str

    @property
    def key_norm(self) -> str:
        return _rule_key_norm(self.section, self.key)

    @property
    def value_norm(self) -> str:
        return self.value.strip()


def _value_list(text: str) -> list[str]:
    """Split a multi-value cell like ``fixes._value_list`` does."""
    return [part for part in (item.strip()
                              for item in _VALUE_SPLIT.split(text)) if part]


def _normalise_value(internal: str, text: str) -> tuple:
    """Comparison form of a tag value (list for multi-value fields)."""
    if internal in MULTI_VALUE_FIELDS:
        return ("multi", tuple(_value_list(text)))
    return ("single", text.strip())


def _alt_matches(internal: str, alt: str, cell: str) -> bool:
    """Whether ``alt`` names the current TSV cell exactly enough."""
    if internal in MULTI_VALUE_FIELDS:
        if _value_list(alt) != _value_list(cell):
            return False
        # Deliberately strict: a TSV cell written with " | " must be copied
        # with " | ", not rewritten to "; ".
        if " | " in cell and " | " not in alt and alt.strip() != cell.strip():
            return False
        return True
    return alt.strip() == cell.strip()


def _rule_key_norm(section: str, key: str) -> str:
    """Normalised rule key for duplicate and conflict checks."""
    if section in ("artist", "protected"):
        return rules._artist_key_form(key)  # pylint: disable=protected-access
    if section == "genre":
        return key.strip().lower()
    return key.strip().casefold()


def _active_maps(text: str) -> dict[str, dict[str, tuple[str, str]]]:
    """Raw keys and values of the active rules, grouped by section."""
    result: dict[str, dict[str, tuple[str, str]]] = {
        section: {} for section in _SECTION_ORDER}
    if not text.strip():
        return result
    parser = configparser.ConfigParser(allow_no_value=True, interpolation=None,
                                       strict=False, delimiters=("=",))
    parser.optionxform = lambda optionstr: optionstr  # type: ignore[assignment]
    content = "\n".join(line.lstrip() for line in text.splitlines())
    try:
        parser.read_string(content)
    except configparser.Error:
        return result
    for present in parser.sections():
        section = rules.SECTION_NAMES.get(present.strip().lower())
        if section is None:
            continue
        for raw_key, raw_value in parser[present].items():
            key = raw_key.strip()
            if not key:
                continue
            if section == "genre":
                key = key.lower()
            value = "" if raw_value is None else raw_value
            result[section][_rule_key_norm(section, key)] = (key, value)
    return result


class Validator:
    """Collects chunk results, validates them and resolves conflicts."""

    def __init__(self, index: LibraryIndex, active_rules: str) -> None:
        self.index = index
        self.active_rules = active_rules
        self.active_maps = _active_maps(active_rules)
        self._before, _warnings = rules.parse_custom_rules(active_rules)
        self._fix_groups: dict[tuple[str, str], list[_FixCandidate]] = {}
        self._fix_order: list[tuple[str, str]] = []
        self._rule_map: dict[tuple[str, str], AcceptedRule] = {}
        self._accepted_rules: list[AcceptedRule] = []
        self._warnings: list[RuleWarning] = []
        self._findings: list[Finding] = []
        self._rejected: list[Rejected] = []
        self._accepted_blocks: list[str] = []
        # Observed values and multi-value parts of the whole library, used to
        # reject invented fix targets.
        self._observed: dict[str, set[str]] = {}
        self._observed_parts: dict[str, set[str]] = {}
        for (_path, column), raw in index.cell.items():
            value = raw.strip()
            if not value:
                continue
            self._observed.setdefault(column, set()).add(value)
        for column in ("artist", "albumartist", "genre"):
            for value in self._observed.get(column, ()):
                for part in _value_list(value):
                    self._observed_parts.setdefault(column, set()).add(part)

    def add_chunk(self, chunk: int, data: object) -> None:
        """Process one parsed model reply."""
        if not isinstance(data, dict):
            self._reject("chunk", chunk, "analyze.reject.schema",
                         {"detail": "reply is not an object"}, {})
            return
        # Rules first: a fix may rely on a rule accepted in the same reply.
        self._add_rules(chunk, data.get("regeln", {}))
        self._add_fixes(chunk, data.get("korrekturen", []))
        self._add_findings(chunk, data.get("befunde", []))

    def finish(self) -> ValidationResult:
        """Resolve fix conflicts and return the complete result."""
        accepted_fixes: list[AcceptedFix] = []
        for key in self._fix_order:
            candidates = self._fix_groups[key]
            distinct: list[_FixCandidate] = []
            for candidate in candidates:
                if not any(other.new_norm == candidate.new_norm
                           for other in distinct):
                    distinct.append(candidate)
            if len(distinct) == 1:
                first = candidates[0]
                accepted_fixes.append(AcceptedFix(
                    first.path, first.field, first.old, first.new, first.chunk))
                continue
            others = "; ".join(
                f"chunk {item.chunk}: '{item.new}'" for item in distinct)
            for candidate in candidates:
                self._reject(
                    "fix", candidate.chunk, "analyze.reject.fix_conflict",
                    {"others": others},
                    self._fix_item(candidate.field, candidate.path,
                                   candidate.old, candidate.new))
        return ValidationResult(
            fixes=accepted_fixes,
            rules=self._accepted_rules,
            warnings=self._warnings,
            findings=self._findings,
            rejected=self._rejected,
        )

    # --- fixes ------------------------------------------------------------
    @staticmethod
    def _fix_item(field: str, path: str, old: str, new: str) -> dict[str, str]:
        return {"path": path, "field": field, "old": old, "new": new}

    @staticmethod
    def _raw_fix_item(entry: object) -> dict[str, str]:
        if not isinstance(entry, dict):
            return {"path": "", "field": "", "old": "", "new": ""}

        def text(value: object) -> str:
            return value if isinstance(value, str) else ""

        return {"path": text(entry.get("path")),
                "field": text(entry.get("feld", entry.get("field"))),
                "old": text(entry.get("alt", entry.get("old"))),
                "new": text(entry.get("neu", entry.get("new")))}

    def _add_fixes(self, chunk: int, fixes: object) -> None:
        if not isinstance(fixes, list):
            self._reject("fix", chunk, "analyze.reject.schema",
                         {"detail": "korrekturen is not a list"},
                         self._raw_fix_item(fixes))
            return
        for entry in fixes:
            raw = self._raw_fix_item(entry)
            if not isinstance(entry, dict):
                self._reject("fix", chunk, "analyze.reject.schema",
                             {"detail": "entry is not an object"}, raw)
                continue
            missing = [name for name in ("path", "feld", "alt", "neu")
                       if name not in entry]
            if missing or not all(isinstance(entry[name], str)
                                  for name in ("path", "feld", "alt", "neu")):
                self._reject("fix", chunk, "analyze.reject.schema",
                             {"detail": ", ".join(missing) or "non-string value"},
                             raw)
                continue
            path, field_text = entry["path"], entry["feld"]
            old, new = entry["alt"], entry["neu"]
            internal = fixes_parse.canonical_field(field_text)
            if not internal:
                self._reject("fix", chunk, "analyze.reject.field",
                             {"field": field_text}, raw)
                continue
            field_out = _EXPORT_FIELD.get(internal, internal)
            raw["field"] = field_out
            if path not in self.index.paths:
                self._reject("fix", chunk, "analyze.reject.path",
                             {"path": path}, raw)
                continue
            if not fixes_parse.value_ok(internal, new):
                self._reject("fix", chunk, "analyze.reject.value",
                             {"field": field_out, "value": new}, raw)
                continue
            column = _COLUMN_FIELD.get(internal, internal)
            cell = self.index.cell.get((path, column), "")
            if not _alt_matches(internal, old, cell):
                self._reject("fix", chunk, "analyze.reject.alt",
                             {"cell": cell}, raw)
                continue
            old_norm = _normalise_value(internal, old)
            new_norm = _normalise_value(internal, new)
            if old_norm == new_norm:
                self._reject("fix", chunk, "analyze.reject.noop", {}, raw)
                continue
            if not self._is_grounded(internal, old, new):
                self._reject("fix", chunk, "analyze.reject.fix_ungrounded",
                             {"value": new}, raw)
                continue
            key = (path, internal)
            if key not in self._fix_groups:
                self._fix_groups[key] = []
                self._fix_order.append(key)
            self._fix_groups[key].append(_FixCandidate(
                chunk, path, internal, field_out, old, new,
                new_norm, old_norm, cell))

    # --- grounding --------------------------------------------------------
    def _combined_rules_text(self) -> str:
        parts = [self.active_rules.rstrip()]
        parts.extend(block.rstrip() for block in self._accepted_blocks)
        return "\n".join(part for part in parts if part.strip())

    def _rules_after(self) -> rules.CustomRules:
        parsed, _warnings = rules.parse_custom_rules(
            self._combined_rules_text() + "\n",
            file_name="my_rules.vorschlag.ini")
        return parsed

    def _is_grounded(self, internal: str, old: str, new: str) -> bool:
        """Whether ``new`` is backed by the library or by ``old``."""
        if not new.strip():
            return True
        if internal in ("artist", "albumartist", "genre"):
            return self._grounded_tag(internal, old, new)
        if internal in ("album", "title"):
            if (new.strip() in self._observed.get(internal, ())
                    or fold(old) == fold(new)):
                return True
            stripped = old.strip()
            if len(new.strip()) < len(stripped) and \
                    stripped.startswith(new.strip()):
                rest = stripped[len(new.strip()):]
                return bool(rest) and rest[0] in " ([【（-"
            return False
        if internal == "year":
            old_digits = re.sub(r"\D", "", old)
            new_digits = re.sub(r"\D", "", new)
            return (new.strip() in self._observed.get("year", ())
                    or bool(old_digits and old_digits == new_digits))
        if internal in ("track", "disc"):
            if new.strip() in self._observed.get(internal, ()):
                return True
            old_num = re.match(r"\s*(\d+)", old)
            new_num = re.match(r"\s*(\d+)", new)
            return bool(old_num and new_num
                        and old_num.group(1) == new_num.group(1))
        return True

    def _grounded_tag(self, internal: str, old: str, new: str) -> bool:
        """Grounding for multi-value artist and genre fixes."""
        old_parts = _value_list(old)
        new_parts = _value_list(new)
        if not new_parts:
            return True
        after_rules = self._rules_after()
        cleaner = rules.clean_genre if internal == "genre" else rules.clean_artist
        if _value_list(cleaner(old, after_rules)) == new_parts:
            return True
        observed = self._observed_parts.get(internal, set())
        for part in new_parts:
            if not (part in observed or part in old_parts
                    or any(is_variant(part, other) for other in old_parts)):
                return False
        # Do not lose a part without evidence (variant or rule cleanup).
        if len(new_parts) < len(old_parts):
            for part in old_parts:
                if part in new_parts:
                    continue
                if any(is_variant(part, other) for other in new_parts):
                    continue
                return False
        return True

    # --- findings ---------------------------------------------------------
    def _add_findings(self, chunk: int, findings: object) -> None:
        if not isinstance(findings, list):
            self._reject("finding", chunk, "analyze.reject.schema",
                         {"detail": "befunde is not a list"}, {})
            return
        for entry in findings:
            if not isinstance(entry, dict):
                self._reject("finding", chunk, "analyze.reject.schema",
                             {"detail": "entry is not an object"}, {})
                continue

            def text(name: str, limit: int) -> str:
                value = entry.get(name, "")
                return value.strip()[:limit] if isinstance(value, str) else ""

            category = entry.get("kategorie", "")
            if not isinstance(category, str) or \
                    category not in prompt.FINDING_CATEGORIES:
                category = "sonstiges"
            tag_field = entry.get("feld", "")
            if not isinstance(tag_field, str) or \
                    tag_field not in prompt.FINDING_FIELDS:
                tag_field = ""
            self._findings.append(Finding(
                chunk, category, text("pfad", 500), tag_field,
                text("beobachtung", 400), text("vorschlag", 400)))

    # --- rules ------------------------------------------------------------
    def _add_rules(self, chunk: int, regeln: object) -> None:
        if not isinstance(regeln, dict):
            self._reject("rule", chunk, "analyze.reject.schema",
                         {"detail": "regeln is not an object"}, {})
            return
        for name in regeln:
            if name not in _SECTION_ORDER:
                self._reject("rule", chunk, "analyze.reject.rule_section",
                             {"section": str(name)},
                             {"section": str(name), "key": "", "value": ""})
        for section in _SECTION_ORDER:
            if section not in regeln:
                continue
            value = regeln[section]
            if section == "protected":
                self._add_protected(chunk, value)
            else:
                self._add_rule_section(chunk, section, value)

    def _add_protected(self, chunk: int, value: object) -> None:
        if not isinstance(value, list):
            self._reject("rule", chunk, "analyze.reject.schema",
                         {"detail": "protected is not a list"},
                         {"section": "protected", "key": "", "value": ""})
            return
        for entry in value:
            if not isinstance(entry, str):
                self._reject("rule", chunk, "analyze.reject.rule_value",
                             {"section": "protected"},
                             {"section": "protected", "key": "", "value": ""})
                continue
            block = f"[Protected]\n{entry.strip()}\n"
            self._validate_rule(chunk, "protected", entry.strip(), "", block)

    def _add_rule_section(self, chunk: int, section: str, value: object) -> None:
        title = _SECTION_TITLE[section]
        if not isinstance(value, dict):
            self._reject("rule", chunk, "analyze.reject.schema",
                         {"detail": f"{section} is not an object"},
                         {"section": section, "key": "", "value": ""})
            return
        for raw_key, raw_value in value.items():
            item = {"section": section, "key": str(raw_key),
                    "value": raw_value if isinstance(raw_value, str) else ""}
            if not isinstance(raw_key, str) or not raw_key.strip():
                self._reject("rule", chunk, "analyze.reject.rule_key",
                             {"section": section}, item)
                continue
            if not isinstance(raw_value, str):
                self._reject("rule", chunk, "analyze.reject.rule_value",
                             {"section": section}, item)
                continue
            block = f"[{title}]\n{raw_key.strip()} = {raw_value.strip()}\n"
            self._validate_rule(chunk, section, raw_key.strip(),
                                raw_value.strip(), block)

    def _validate_rule(self, chunk: int, section: str, key: str, value: str,
                       block: str) -> None:
        item = {"section": section, "key": key, "value": value}
        if (not key or "\n" in key or "\r" in key or "=" in key
                or key.startswith("[")):
            self._reject("rule", chunk, "analyze.reject.rule_key",
                         {"section": section}, item)
            return
        if "\n" in value or "\r" in value:
            self._reject("rule", chunk, "analyze.reject.rule_value",
                         {"section": section}, item)
            return
        parsed, warnings = rules.parse_custom_rules(
            block + "\n", file_name="my_rules.vorschlag.ini")
        if warnings:
            self._reject("rule", chunk, "analyze.reject.rule_parse",
                         {"warning": "; ".join(warnings)}, item)
            return
        if section == "artist":
            if len(parsed.artists) != 1:
                self._reject("rule", chunk, "analyze.reject.rule_key",
                             {"section": section}, item)
                return
            value = parsed.artists[0][1]
        elif section == "artist_regex":
            if len(parsed.regex) != 1:
                self._reject("rule", chunk, "analyze.reject.rule_parse",
                             {"warning": "pattern was not accepted"}, item)
                return
            value = parsed.regex[0][1]
        elif section == "genre":
            if len(parsed.genres) != 1:
                self._reject("rule", chunk, "analyze.reject.rule_key",
                             {"section": section}, item)
                return
            key, value = next(iter(parsed.genres.items()))
        else:
            if len(parsed.protected) != 1 or parsed.protected[0][1] != "":
                self._reject("rule", chunk, "analyze.reject.rule_value",
                             {"section": section}, item)
                return
            value = ""
        if section in ("artist", "genre") and value.strip():
            key_parts = _value_list(key)
            value_parts = _value_list(value)
            if len(value_parts) < len(key_parts):
                dropped = [part for part in key_parts
                           if not any(fold(part) == fold(other)
                                      or is_variant(part, other)
                                      for other in value_parts)]
                if dropped:
                    self._reject("rule", chunk, "analyze.reject.rule_collapse",
                                 {"part": dropped[0]}, item)
                    return
        candidate = _RuleCandidate(section, key, value, chunk, block)
        status = self._check_active(candidate, item)
        if status == "skip":
            return
        if status == "reject":
            return
        if not self._check_cross_section(candidate, chunk, item):
            return
        key_norm = (candidate.section, candidate.key_norm)
        existing = self._rule_map.get(key_norm)
        if existing is not None:
            if existing.value.strip() == candidate.value.strip():
                return
            self._reject("rule", chunk, "analyze.reject.rule_conflict_candidate",
                         {"chunk": existing.chunk, "existing": existing.value},
                         item)
            return
        changed = self._simulate(candidate, item)
        if changed is None:
            return
        accepted = AcceptedRule(candidate.section, candidate.key,
                                candidate.value, chunk)
        self._rule_map[key_norm] = accepted
        self._accepted_rules.append(accepted)
        self._accepted_blocks.append(candidate.block)
        if len(changed) > 1:
            self._warnings.append(RuleWarning(
                candidate.section, candidate.key, candidate.value, chunk,
                tuple(changed[:5])))

    def _check_active(self, candidate: _RuleCandidate,
                      item: dict[str, str]) -> str:
        """Return ``ok``, ``skip`` (identical active) or ``reject``."""
        existing = self.active_maps[candidate.section].get(candidate.key_norm)
        if existing is None:
            return "ok"
        existing_key, existing_value = existing
        if existing_value.strip() == candidate.value.strip():
            return "skip"
        self._reject("rule", candidate.chunk,
                     "analyze.reject.rule_conflict_active",
                     {"existing": existing_value, "existing_key": existing_key,
                      "section": candidate.section},
                     item, source="rule")
        return "reject"

    def _check_cross_section(self, candidate: _RuleCandidate, chunk: int,
                             item: dict[str, str]) -> bool:
        if candidate.section not in ("artist", "protected"):
            return True
        other = "protected" if candidate.section == "artist" else "artist"
        key_norm = candidate.key_norm
        active = self.active_maps[other].get(key_norm)
        if active is not None:
            self._reject("rule", chunk, "analyze.reject.rule_conflict_active",
                         {"existing": active[1], "existing_key": active[0],
                          "section": other}, item, source="rule")
            return False
        for accepted in self._accepted_rules:
            if accepted.section != other:
                continue
            if _rule_key_norm(accepted.section, accepted.key) == key_norm:
                self._reject("rule", chunk,
                             "analyze.reject.rule_conflict_candidate",
                             {"chunk": accepted.chunk,
                              "existing": accepted.value}, item)
                return False
        return True

    def _simulate(self, candidate: _RuleCandidate,
                  item: dict[str, str]) -> list[str] | None:
        """Return the values changed by the rule, or None when rejected."""
        base = self._combined_rules_text()
        before = self._before
        if base:
            before, _warnings = rules.parse_custom_rules(
                base + "\n", file_name="my_rules.vorschlag.ini")
        combined = ((base + "\n" + candidate.block) if base
                    else candidate.block)
        after, _warnings = rules.parse_custom_rules(
            combined + "\n", file_name="my_rules.vorschlag.ini")
        if candidate.section == "genre":
            values = self.index.genre_values
            cleaner = rules.clean_genre
        else:
            values = self.index.artist_values
            cleaner = rules.clean_artist
        changed: list[str] = []
        for value in sorted(values, key=lambda text_value: (text_value.casefold(),
                                                            text_value)):
            before_value = cleaner(value, before)
            after_value = cleaner(value, after)
            if before_value != after_value:
                changed.append(value)
        if not changed:
            self._reject("rule", candidate.chunk,
                         "analyze.reject.rule_ineffective", {}, item)
            return None
        return changed

    # --- helpers ----------------------------------------------------------
    def _reject(self, kind: str, chunk: int, reason: str,
                params: dict[str, Any], item: dict[str, str],
                source: str = "model") -> None:
        self._rejected.append(Rejected(kind, chunk, reason, params,
                                       dict(item), source))


def format_rules_ini(accepted: list[AcceptedRule], comment: str) -> str:
    """Write accepted rules as a warning-free INI block with a comment line."""
    lines = [comment]
    for section in _SECTION_ORDER:
        entries = [rule for rule in accepted if rule.section == section]
        if not entries:
            continue
        lines.append(f"[{_SECTION_TITLE[section]}]")
        for rule in entries:
            if section == "protected":
                lines.append(rule.key)
            else:
                lines.append(f"{rule.key} = {rule.value}")
        lines.append("")
    if lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + "\n"
