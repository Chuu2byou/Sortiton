"""Chunking, prompt texts and the JSON schema for ``sortiton analyze``."""

from __future__ import annotations

from dataclasses import dataclass

from ... import i18n
from ..export.report import TSV_HEAD
from .export_reader import ExportData, TrackRow

PROMPT_VERSION = "4"
"""Version of the prompt wording; bump it when any prompt text changes."""

MAX_OUTPUT_TOKENS = 1536
"""Upper bound for the model reply, also used by the context budget check."""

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

    @property
    def payload(self) -> str:
        """The exact user data block sent for this chunk."""
        if self.kind != "rows":
            return self.report_text
        columns = self.columns or tuple(TSV_HEAD)
        header = "\t".join(columns)
        lines = ["\t".join(row.cells.get(column, "") for column in columns)
                 for row in self.rows]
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
    """Build the deterministic overview and TSV chunks for one export."""
    language = lang or export.lang or i18n.get_language()
    columns = tuple(export.columns or TSV_HEAD)
    chunks: list[Chunk] = []

    overview = _overview_text(export, chunk_chars, language)
    if overview:
        chunks.append(Chunk(0, "overview", "", (), overview, columns))

    grouped: dict[str, list[TrackRow]] = {}
    for row in export.rows:
        grouped.setdefault(_group_key(row), []).append(row)

    header = "\t".join(columns)
    header_size = len(header) + 1
    for label in sorted(grouped, key=lambda key: (key.casefold(), key)):
        rows = grouped[label]
        current: list[TrackRow] = []
        lines: list[str] = []
        size = header_size
        for row in rows:
            line = _row_line(row, columns)
            row_size = len(line) + 1
            if current and size + row_size > chunk_chars:
                chunks.append(Chunk(0, "rows", label, tuple(current),
                                    "", columns))
                current, lines, size = [], [], header_size
            current.append(row)
            lines.append(line)
            size += row_size
            if len(current) == 1 and size > chunk_chars:
                # A single overlong row gets its own chunk.
                chunks.append(Chunk(0, "rows", label, tuple(current),
                                    "", columns))
                current, lines, size = [], [], header_size
        if current:
            chunks.append(Chunk(0, "rows", label, tuple(current), "", columns))

    return [Chunk(index, chunk.kind, chunk.group_label, chunk.rows,
                  chunk.report_text, chunk.columns)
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
    """The ``maxItems`` limits for one chunk."""
    row_count = len(chunk.rows)
    max_items = min(20, max(4, row_count // 5))
    max_fixes = min(80, max(4, row_count))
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
    columns = ", ".join(export.columns)
    return i18n.t_in(
        language, "analyze.prompt.user",
        active_rules=rules_text, kind_hint=kind_hint,
        columns=columns, data=chunk.payload)


def prompt_budget(llm_ctx: int) -> int:
    """Maximum combined length of system + user prompt in characters."""
    return int(llm_ctx) * 2 - MAX_OUTPUT_TOKENS * 2


def fits_budget(system: str, user: str, llm_ctx: int) -> bool:
    """Whether a request fits the conservative context heuristic."""
    return len(system) + len(user) <= prompt_budget(llm_ctx)


build_system_prompt = system_prompt
build_user_prompt = user_prompt
