"""Chunking, prompt texts and the JSON schema for ``sortiton analyze``."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from ... import i18n
from ..export.report import TSV_HEAD
from .export_reader import ExportData, TrackRow

PROMPT_VERSION = "5"
"""Version of the prompt wording; bump it when any prompt text changes."""

MAX_OUTPUT_TOKENS = 2560
"""Upper bound for the model reply, also used by the context budget check."""

GROUP_COLUMN = "gruppe"
"""Extra TSV column that marks group boundaries inside a packed chunk."""

MAX_FIXES_PER_CHUNK = MAX_OUTPUT_TOKENS // 100
"""Fixes that realistically fit into ``MAX_OUTPUT_TOKENS`` (~100 tokens each)."""

TRUNCATION_MAX_TOKENS = 4096
"""Ceiling for the doubled output budget after a truncated reply."""

FINDING_CATEGORIES = ("genre", "artist", "album", "ordner", "cover", "track",
                      "duplikat", "sonstiges")
FINDING_FIELDS = ("artist", "albumartist", "album", "title", "track", "disc",
                  "year", "genre", "")
FIX_FIELDS = ("artist", "albumartist", "album", "title", "track", "disc",
              "year", "genre")
RULE_SECTIONS = ("artist", "artist_regex", "genre", "protected")


@dataclass(frozen=True)
class Chunk:
    """One request payload: either report texts (overview) or TSV rows."""

    chunk_index: int
    kind: str
    group_label: str
    rows: tuple[TrackRow, ...] = ()
    report_text: str = ""
    columns: tuple[str, ...] = tuple(TSV_HEAD)
    row_groups: tuple[str, ...] = ()

    @property
    def payload_columns(self) -> tuple[str, ...]:
        """The TSV columns of :attr:`payload`, including the group marker."""
        columns = self.columns or tuple(TSV_HEAD)
        return columns + (GROUP_COLUMN,) if self.kind == "rows" else columns

    @property
    def payload(self) -> str:
        """The exact user data block sent for this chunk."""
        if self.kind != "rows":
            return self.report_text
        columns = self.columns or tuple(TSV_HEAD)
        header = "\t".join(self.payload_columns)
        lines = []
        for position, row in enumerate(self.rows):
            cells = [row.cells.get(column, "") for column in columns]
            cells.append(self.row_groups[position] if position < len(self.row_groups)
                         else self.group_label)
            lines.append("\t".join(cells))
        return header + "\n" + "\n".join(lines) + "\n"

    @property
    def text(self) -> str:
        """Alias for :attr:`payload`."""
        return self.payload


def _group_key(row: TrackRow) -> str:
    """Group key: album artist, else artist, else the first path segment."""
    for column in ("albumartist", "artist"):
        value = (row.cells.get(column) or "").strip()
        if value:
            return value
    return (row.path.split("/")[0] if row.path else "").strip()


def _overview_text(export: ExportData, chunk_chars: int, lang: str) -> str:
    """Join the report texts and cut them at a line boundary if needed."""
    parts = [export.reports.get(name, "").strip()
             for name in ("summary", "anomalies", "duplicates")]
    text = "\n\n".join(part for part in parts if part)
    if not text or len(text) <= chunk_chars:
        return text
    hint = i18n.t_in(lang, "analyze.prompt.truncated")
    room = max(0, chunk_chars - len(hint))
    cut = text[:room]
    boundary = cut.rfind("\n")
    if boundary > 0:
        cut = cut[:boundary]
    return cut.rstrip() + hint


def _row_line(row: TrackRow, columns: tuple[str, ...]) -> str:
    return "\t".join(row.cells.get(column, "") for column in columns)


def build_chunks(export: ExportData, chunk_chars: int,
                 lang: str | None = None) -> list[Chunk]:
    """Build the deterministic overview and packed TSV chunks for one export.

    Rows are packed across groups up to ``chunk_chars``; the extra ``gruppe``
    column keeps group boundaries visible inside a packed chunk.
    """
    language = lang or export.lang or i18n.get_language()
    columns = tuple(export.columns or TSV_HEAD)
    chunks: list[Chunk] = []

    overview = _overview_text(export, chunk_chars, language)
    if overview:
        chunks.append(Chunk(0, "overview", "", (), overview, columns))

    grouped: dict[str, list[TrackRow]] = {}
    for row in export.rows:
        grouped.setdefault(_group_key(row), []).append(row)

    header = "\t".join(columns + (GROUP_COLUMN,))
    header_size = len(header) + 1
    current: list[TrackRow] = []
    labels: list[str] = []
    size = header_size
    for label in sorted(grouped, key=lambda key: (key.casefold(), key)):
        for row in grouped[label]:
            line = _row_line(row, columns)
            row_size = len(line) + 1 + len(label) + 1
            if current and size + row_size > chunk_chars:
                chunks.append(Chunk(0, "rows", labels[0], tuple(current), "",
                                    columns, tuple(labels)))
                current, labels, size = [], [], header_size
            current.append(row)
            labels.append(label)
            size += row_size
            if len(current) == 1 and size > chunk_chars:
                # A single overlong row gets its own chunk.
                chunks.append(Chunk(0, "rows", label, tuple(current), "",
                                    columns, tuple(labels)))
                current, labels, size = [], [], header_size
    if current:
        chunks.append(Chunk(0, "rows", labels[0], tuple(current), "", columns,
                            tuple(labels)))

    return [Chunk(index, chunk.kind, chunk.group_label, chunk.rows,
                  chunk.report_text, chunk.columns, chunk.row_groups)
            for index, chunk in enumerate(chunks, start=1)]


def build_schema(max_items: int, max_fixes: int) -> dict:
    """The JSON schema sent as ``response_format``; limits follow chunk size."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["befunde", "regeln", "korrekturen"],
        "properties": {
            "befunde": {
                "type": "array",
                "maxItems": int(max_items),
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["kategorie", "pfad", "feld", "beobachtung",
                                 "vorschlag"],
                    "properties": {
                        "kategorie": {"enum": list(FINDING_CATEGORIES)},
                        "pfad": {"type": "string", "maxLength": 500},
                        "feld": {"enum": list(FINDING_FIELDS)},
                        "beobachtung": {"type": "string", "maxLength": 400},
                        "vorschlag": {"type": "string", "maxLength": 400},
                    },
                },
            },
            "regeln": {
                "type": "object",
                "additionalProperties": False,
                "required": ["artist", "artist_regex", "genre", "protected"],
                "properties": {
                    "artist": {
                        "type": "object",
                        "additionalProperties": {"type": "string", "maxLength": 200},
                    },
                    "artist_regex": {
                        "type": "object",
                        "additionalProperties": {"type": "string", "maxLength": 200},
                    },
                    "genre": {
                        "type": "object",
                        "additionalProperties": {"type": "string", "maxLength": 200},
                    },
                    "protected": {
                        "type": "array",
                        "items": {"type": "string", "maxLength": 200},
                        "maxItems": 20,
                    },
                },
            },
            "korrekturen": {
                "type": "array",
                "maxItems": int(max_fixes),
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["path", "feld", "alt", "neu"],
                    "properties": {
                        "path": {"type": "string", "maxLength": 500},
                        "feld": {"enum": list(FIX_FIELDS)},
                        "alt": {"type": "string", "maxLength": 500},
                        "neu": {"type": "string", "maxLength": 500},
                    },
                },
            },
        },
    }


def schema_limits(chunk: Chunk) -> tuple[int, int]:
    """The ``maxItems`` limits for one chunk, bounded by the output budget."""
    row_count = len(chunk.rows)
    max_items = min(20, max(4, row_count // 5))
    max_fixes = min(MAX_FIXES_PER_CHUNK, max(4, row_count))
    return max_items, max_fixes


def system_prompt(lang: str | None = None) -> str:
    """The system prompt in ``lang``."""
    return i18n.t_in(lang or i18n.get_language(), "analyze.prompt.system")


def user_prompt(export: ExportData, chunk: Chunk,
                lang: str | None = None) -> str:
    """The user prompt with active rules, task hint and chunk data."""
    language = lang or export.lang or i18n.get_language()
    rules_text = export.active_rules.strip() or i18n.t_in(
        language, "analyze.prompt.no_rules")
    kind_hint = i18n.t_in(language, f"analyze.prompt.{chunk.kind}")
    columns = ", ".join(chunk.payload_columns)
    return i18n.t_in(
        language, "analyze.prompt.user",
        active_rules=rules_text, kind_hint=kind_hint,
        columns=columns, data=chunk.payload)


def output_token_cap(llm_ctx: int) -> int:
    """Ceiling for the doubled output budget after a truncated reply.

    The cap is limited to a third of the context window, but never below
    ``MAX_OUTPUT_TOKENS`` and never above ``TRUNCATION_MAX_TOKENS``.
    """
    return min(TRUNCATION_MAX_TOKENS, max(MAX_OUTPUT_TOKENS, int(llm_ctx) // 3))


def estimate_tokens(text: str) -> int:
    """Conservative token estimate without a tokenizer.

    ASCII text is counted at four characters per token, CJK characters at one
    token each and other non-ASCII characters at two characters per token.
    That keeps Japanese/Korean data from being underestimated.
    """
    ascii_chars = cjk_chars = other_chars = 0
    for char in text:
        if char.isascii():
            ascii_chars += 1
        elif _is_cjk(char):
            cjk_chars += 1
        else:
            other_chars += 1
    return ascii_chars // 4 + cjk_chars + other_chars // 2 + 1


def _is_cjk(char: str) -> bool:
    """Whether ``char`` belongs to a script that costs about one token."""
    name = unicodedata.name(char, "")
    return any(marker in name for marker in
               ("CJK", "HIRAGANA", "KATAKANA", "HANGUL", "IDEOGRAPH"))


def fits_budget(system: str, user: str, llm_ctx: int) -> bool:
    """Whether a request fits the context window, estimated per script."""
    return (estimate_tokens(system) + estimate_tokens(user)
            + output_token_cap(llm_ctx) <= int(llm_ctx))


build_system_prompt = system_prompt
build_user_prompt = user_prompt
