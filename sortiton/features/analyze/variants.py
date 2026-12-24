"""Deterministic spelling variants and evidence for ``sortiton analyze``.

The library export is the only reliable source for metadata suggestions.  This
module makes the spellings that occur in the export visible to the language
model without inventing anything: counts per value, other spellings of the same
name (accents, punctuation, case), near spellings to double-check, active rule
targets and the matching folder names.  The model still decides; the evidence
is a hint, not an instruction.
"""

from __future__ import annotations

import configparser
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from ... import i18n, rules
from .export_reader import ExportData

_PART_SPLIT = re.compile(r"\s*[|;]\s*")
_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)
_MAX_LINES = 12
_MAX_CHARS = 1400
_MAX_VALUE_CHARS = 60
_MAX_NOTES = 3


def parts(text: str) -> list[str]:
    """Split a multi-value cell into its non-empty parts."""
    return [part for part in (item.strip()
                              for item in _PART_SPLIT.split(text)) if part]


def fold(value: str) -> str:
    """Comparison form that ignores accents, case, punctuation and spacing."""
    normal = unicodedata.normalize("NFKC", value)
    normal = unicodedata.normalize("NFD", normal)
    normal = "".join(char for char in normal
                     if unicodedata.category(char) != "Mn")
    normal = normal.casefold()
    normal = _NON_WORD.sub(" ", normal)
    return re.sub(r"\s+", " ", normal).strip()


def levenshtein(first: str, second: str) -> int:
    """Edit distance between two strings (early exit at the length gap)."""
    if first == second:
        return 0
    if not first:
        return len(second)
    if not second:
        return len(first)
    if len(first) < len(second):
        first, second = second, first
    previous = list(range(len(second) + 1))
    for row, char in enumerate(first, start=1):
        current = [row]
        for column, other in enumerate(second, start=1):
            cost = 0 if char == other else 1
            current.append(min(previous[column] + 1,
                               current[column - 1] + 1,
                               previous[column - 1] + cost))
        previous = current
    return previous[-1]


def allowed_distance(longer: str) -> int:
    """How many edits a near-variant pair of this length may have."""
    return 1 if len(longer) <= 7 else 2


def _within(first: str, second: str, limit: int) -> bool:
    """Bounded edit distance with an early exit once a row exceeds ``limit``."""
    if first == second:
        return True
    if abs(len(first) - len(second)) > limit:
        return False
    if len(first) < len(second):
        first, second = second, first
    previous = list(range(len(second) + 1))
    for row, char in enumerate(first, start=1):
        current = [row]
        best = row
        for column, other in enumerate(second, start=1):
            value = min(previous[column] + 1,
                        current[column - 1] + 1,
                        previous[column - 1] + (char != other))
            current.append(value)
            if value < best:
                best = value
        if best > limit:
            return False
        previous = current
    return previous[-1] <= limit


def is_near(first: str, second: str) -> bool:
    """Whether two folded forms are close spellings of the same name."""
    if not first or not second or first == second:
        return False
    if min(len(first), len(second)) < 4:
        return False
    limit = allowed_distance(first if len(first) >= len(second) else second)
    return _within(first, second, limit)


def is_variant(first: str, second: str) -> bool:
    """Whether two different strings are spellings of the same name.

    A pair counts as a variant when the folded forms are identical (case,
    accents, punctuation or spacing differ) or when the folded forms are very
    close and long enough to rule out accidental collisions.  Identical strings
    are not variants of themselves.
    """
    if first == second:
        return False
    folded_first, folded_second = fold(first), fold(second)
    return folded_first == folded_second or is_near(folded_first, folded_second)


def _active_links(text: str) -> dict[str, dict[str, str]]:
    """Exact old-to-new links of the active artist and genre rules.

    The result maps the section to keys/values as written (artist keys use
    casefolded lookup in :class:`LibraryEvidence`, genre keys lowercase).
    """
    result: dict[str, dict[str, str]] = {"artist": {}, "genre": {}}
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
        if section not in result:
            continue
        for raw_key, raw_value in parser[present].items():
            key = raw_key.strip()
            if not key or raw_value is None:
                continue
            value = raw_value.strip()
            if section == "artist":
                result[section][key.casefold()] = value
            else:
                result[section][key.lower()] = value
    return result


@dataclass(frozen=True)
class _Hit:
    """One counterpart spelling in the library."""

    value: str
    count: int
    strong: bool


class LibraryEvidence:
    """Counts, variants and active-rule targets from one export."""

    def __init__(self, export: ExportData) -> None:
        self._artists: Counter[str] = Counter()
        self._genres: Counter[str] = Counter()
        self._albums: Counter[str] = Counter()
        self._paths: Counter[str] = Counter()
        for row in export.rows:
            for column in ("artist", "albumartist"):
                for part in parts(row.cells.get(column, "")):
                    self._artists[part] += 1
            for part in parts(row.cells.get("genre", "")):
                self._genres[part] += 1
            album = (row.cells.get("album") or "").strip()
            if album:
                self._albums[album] += 1
            for segment in row.path.split("/")[:-1]:
                segment = segment.strip()
                if segment:
                    self._paths[segment] += 1
        self._counters = {"artist": self._artists, "genre": self._genres,
                          "album": self._albums, "path": self._paths}
        self._folded = {kind: {value: fold(value) for value in counter}
                        for kind, counter in self._counters.items()}
        self._by_fold: dict[str, dict[str, list[tuple[str, int]]]] = {}
        self._by_length: dict[str, dict[int, list[str]]] = {}
        for kind, counter in self._counters.items():
            groups: dict[str, list[tuple[str, int]]] = {}
            lengths: dict[int, list[str]] = {}
            for value, count in counter.items():
                folded = self._folded[kind][value]
                groups.setdefault(folded, []).append((value, count))
                lengths.setdefault(len(folded), []).append(value)
            self._by_fold[kind] = groups
            self._by_length[kind] = lengths
        self._variant_cache: dict[tuple[str, str], list[_Hit]] = {}
        self._near_cache: dict[tuple[str, str], bool] = {}
        self._cross_cache: dict[tuple[str, tuple[str, ...]],
                                list[tuple[str, _Hit]]] = {}
        self._line_cache: dict[tuple[str, str, str], tuple[int, str] | None] = {}
        links = _active_links(export.active_rules)
        self._artist_whole = links["artist"]
        self._genre_whole = links["genre"]
        self._artist_parts: dict[str, str] = {}
        self._genre_parts: dict[str, str] = {}
        for key, value in self._artist_whole.items():
            key_parts, value_parts = parts(key), parts(value)
            if len(key_parts) > 1 and len(key_parts) == len(value_parts):
                for old, new in zip(key_parts, value_parts):
                    self._artist_parts[old.casefold()] = new
        for key, value in self._genre_whole.items():
            key_parts, value_parts = parts(key), parts(value)
            if len(key_parts) > 1 and len(key_parts) == len(value_parts):
                for old, new in zip(key_parts, value_parts):
                    self._genre_parts[old.lower()] = new

    # --- active rule links ------------------------------------------------
    def _map_active(self, kind: str, value: str) -> str | None:
        if kind == "artist":
            whole = self._artist_whole.get(value.casefold())
            if whole is not None:
                return whole
            pieces = parts(value)
            if len(pieces) > 1:
                mapped = [self._artist_parts.get(piece.casefold(), piece)
                          for piece in pieces]
                return "; ".join(mapped) if mapped != pieces else None
            return self._artist_parts.get(value.casefold())
        if kind == "genre":
            whole = self._genre_whole.get(value.lower())
            if whole is not None:
                return whole
            pieces = parts(value)
            if len(pieces) > 1:
                mapped = [self._genre_parts.get(piece.lower(), piece)
                          for piece in pieces]
                return "; ".join(mapped) if mapped != pieces else None
            return self._genre_parts.get(value.lower())
        return None

    def active_target(self, kind: str, value: str) -> str | None:
        """The active rule target for a value of ``kind`` (or None)."""
        if kind == "path":
            for other in ("artist", "genre"):
                target = self._map_active(other, value)
                if target is not None:
                    return target
            return None
        return self._map_active(kind, value)

    def canonical(self, label: str) -> str:
        """Follow active rule links so related spellings sort together."""
        target = self._map_active("artist", label)
        if target is None:
            target = self._map_active("genre", label)
        return target or label

    def sort_key(self, label: str) -> tuple[str, str, str]:
        """Sort key that brings variant spellings next to each other."""
        return (fold(self.canonical(label)), label.casefold(), label)

    # --- evidence lines ---------------------------------------------------
    def _near(self, first: str, second: str) -> bool:
        key = (first, second) if first <= second else (second, first)
        cached = self._near_cache.get(key)
        if cached is None:
            cached = is_near(first, second)
            self._near_cache[key] = cached
        return cached

    def _variants(self, kind: str, value: str) -> list[_Hit]:
        key = (kind, value)
        cached = self._variant_cache.get(key)
        if cached is not None:
            return cached
        counter = self._counters[kind]
        folded = fold(value)
        hits: list[_Hit] = []
        for other, count in self._by_fold[kind].get(folded, ()):
            if other != value:
                hits.append(_Hit(other, count, True))
        if len(folded) >= 4:
            for length in range(len(folded) - 2, len(folded) + 3):
                for other in self._by_length[kind].get(length, ()):
                    other_folded = self._folded[kind][other]
                    if other == value or other_folded == folded:
                        continue
                    if self._near(folded, other_folded):
                        hits.append(_Hit(other, counter[other], False))
        hits.sort(key=lambda hit: (not hit.strong, -hit.count,
                                   hit.value.casefold()))
        self._variant_cache[key] = hits
        return hits

    def _cross(self, value: str, kinds: tuple[str, ...]) -> list[tuple[str, _Hit]]:
        key = (value, kinds)
        cached = self._cross_cache.get(key)
        if cached is not None:
            return cached
        found: list[tuple[str, _Hit]] = []
        folded = fold(value)
        for kind in kinds:
            counter = self._counters[kind]
            for other, count in self._by_fold[kind].get(folded, ()):
                if other != value:
                    found.append((kind, _Hit(other, count, True)))
            if len(folded) >= 4:
                for length in range(len(folded) - 2, len(folded) + 3):
                    for other in self._by_length[kind].get(length, ()):
                        other_folded = self._folded[kind][other]
                        if other == value or other_folded == folded:
                            continue
                        if self._near(folded, other_folded):
                            found.append((kind, _Hit(other, counter[other], False)))
        found.sort(key=lambda pair: (not pair[1].strong, -pair[1].count,
                                     pair[0], pair[1].value.casefold()))
        self._cross_cache[key] = found
        return found

    @staticmethod
    def _quote(value: str) -> str:
        shown = value if len(value) <= _MAX_VALUE_CHARS else value[:_MAX_VALUE_CHARS] + "…"
        return f"„{shown}“"

    def _counterpart_note(self, lang: str, kind: str, hit: _Hit) -> str:
        label = i18n.t_in(lang, f"analyze.prompt.evidence.kind.{kind}")
        return f"{label} {self._quote(hit.value)} ({hit.count}×)"

    def _line(self, kind: str, value: str, lang: str) -> tuple[int, str] | None:
        key = (kind, value, lang)
        if key in self._line_cache:
            return self._line_cache[key]
        counter = self._counters[kind]
        count = counter.get(value, 0)
        notes: list[str] = []
        priority = 2
        target = self.active_target(kind, value)
        if target is not None:
            label = i18n.t_in(lang, "analyze.prompt.evidence.active")
            notes.append(f"{label} {self._quote(target)}")
            priority = 0
        hits = self._variants(kind, value)
        for hit in hits[:2]:
            label = i18n.t_in(
                lang, "analyze.prompt.evidence.variants" if hit.strong
                else "analyze.prompt.evidence.near")
            notes.append(f"{label} {self._quote(hit.value)} ({hit.count}×)")
            if hit.strong:
                priority = 0
            elif priority > 1:
                priority = 1
        if kind == "path":
            cross = self._cross(value, ("artist", "genre", "album"))
        else:
            cross = self._cross(value, ("path",))
        for other_kind, hit in cross[:_MAX_NOTES - len(notes)]:
            notes.append(self._counterpart_note(lang, other_kind, hit))
            if hit.strong and kind == "path":
                priority = min(priority, 1)
        if not notes:
            self._line_cache[key] = None
            return None
        if len(notes) > _MAX_NOTES:
            notes = notes[:_MAX_NOTES]
        label = i18n.t_in(lang, f"analyze.prompt.evidence.kind.{kind}")
        line = (f"- {label} {self._quote(value)} ({count}×): "
                + "; ".join(notes))
        result = (priority, line)
        self._line_cache[key] = result
        return result

    def for_chunk(self, chunk, lang: str) -> str:
        """The evidence block for one chunk (empty when nothing is known)."""
        if chunk.kind != "rows" or not chunk.rows:
            return ""
        values: dict[str, list[str]] = {"artist": [], "genre": [],
                                        "album": [], "path": []}
        seen: dict[str, set[str]] = {kind: set() for kind in values}
        for row in chunk.rows:
            for column in ("artist", "albumartist"):
                for part in parts(row.cells.get(column, "")):
                    if part not in seen["artist"]:
                        seen["artist"].add(part)
                        values["artist"].append(part)
            for part in parts(row.cells.get("genre", "")):
                if part not in seen["genre"]:
                    seen["genre"].add(part)
                    values["genre"].append(part)
            album = (row.cells.get("album") or "").strip()
            if album and album not in seen["album"]:
                seen["album"].add(album)
                values["album"].append(album)
            for segment in row.path.split("/")[:-1]:
                segment = segment.strip()
                if segment and segment not in seen["path"]:
                    seen["path"].add(segment)
                    values["path"].append(segment)
        found: list[tuple[int, str, str, str]] = []
        for kind in ("path", "artist", "genre", "album"):
            for value in values[kind]:
                line = self._line(kind, value, lang)
                if line is not None:
                    priority, text = line
                    found.append((priority, kind, text, value.casefold()))
        found.sort(key=lambda item: (item[0], item[1], item[3]))
        lines: list[str] = []
        total = 0
        for _priority, _kind, text, _sort in found:
            if len(lines) >= _MAX_LINES:
                break
            if total + len(text) + 1 > _MAX_CHARS:
                continue
            lines.append(text)
            total += len(text) + 1
        if not lines:
            return ""
        heading = i18n.t_in(lang, "analyze.prompt.evidence")
        return heading.format(evidence="\n".join(lines)) + "\n\n"
