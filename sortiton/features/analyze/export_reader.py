"""Read a finished ``sortiton export`` folder for :mod:`sortiton.features.analyze`."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from ... import rules
from ..export.report import TSV_HEAD

REPORT_FILES: dict[str, str] = {
    "summary": "01_zusammenfassung.md",
    "anomalies": "02_auffaelligkeiten.md",
    "duplicates": "03_duplikate.md",
}


class ExportError(Exception):
    """An export folder that cannot be analysed; carries an i18n key and args."""

    def __init__(self, key: str, **params: object) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


@dataclass(frozen=True)
class TrackRow:
    """One data row of a ``tracks_part*.tsv`` file."""

    path: str
    cells: dict[str, str]
    line_no: int


@dataclass(frozen=True)
class ExportData:
    """Everything ``analyze`` reads from one export folder."""

    export_dir: Path
    lang: str
    active_rules: str
    reports: dict[str, str]
    columns: tuple[str, ...]
    rows: list[TrackRow]
    skipped_rows: int = 0


def _read_text(path: Path) -> str:
    """Read a report file as UTF-8, or return "" when it is missing/unreadable."""
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return ""


def _active_rules_from_prompt(export_dir: Path, lang: str) -> str:
    """The first ```ini block of ``00_prompt.md``, else the configured rules."""
    text = _read_text(export_dir / "00_prompt.md")
    if not text:
        return rules.active_rules_text(lang)
    lines: list[str] = []
    inside = False
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not inside:
            if stripped == "```ini" or stripped.startswith("```ini "):
                inside = True
            continue
        if stripped.startswith("```"):
            return "\n".join(lines).strip()
        lines.append(raw_line)
    return rules.active_rules_text(lang)


def _read_reports(export_dir: Path) -> dict[str, str]:
    """The optional report texts in the fixed order summary, anomalies, duplicates."""
    return {name: _read_text(export_dir / filename)
            for name, filename in REPORT_FILES.items()}


def _read_tsv(path: Path, columns: tuple[str, ...]) -> tuple[list[TrackRow], int]:
    """Read one TSV file; rows with the wrong cell count are skipped and counted."""
    rows: list[TrackRow] = []
    skipped = 0
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE)
            try:
                header = next(reader)
            except StopIteration:
                raise ExportError("analyze.error.columns", path=path,
                                  expected=", ".join(columns), found="") from None
            if [cell.lstrip("\ufeff") for cell in header] != list(columns):
                raise ExportError("analyze.error.columns", path=path,
                                  expected=", ".join(columns),
                                  found=", ".join(header))
            for line_no, cells in enumerate(reader, start=2):
                if not cells or (len(cells) == 1 and not cells[0]):
                    continue
                if len(cells) != len(columns):
                    skipped += 1
                    continue
                rows.append(TrackRow(cells[0], dict(zip(columns, cells)), line_no))
    except ExportError:
        raise
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise ExportError("analyze.error.export", path=path,
                          error=str(error)) from error
    return rows, skipped


def read_export(export_dir: Path, lang: str) -> ExportData:
    """Read all TSV parts, optional reports and active rules from ``export_dir``."""
    export_dir = Path(export_dir)
    if not export_dir.is_dir():
        raise ExportError("analyze.error.export", path=export_dir,
                          error="not a folder")
    parts = sorted((path for path in export_dir.glob("tracks_part*.tsv")
                    if path.is_file()), key=lambda path: path.name)
    if not parts:
        raise ExportError("analyze.error.no_tsv", path=export_dir)
    columns = tuple(TSV_HEAD)
    rows: list[TrackRow] = []
    skipped = 0
    for part in parts:
        part_rows, part_skipped = _read_tsv(part, columns)
        rows.extend(part_rows)
        skipped += part_skipped
    return ExportData(
        export_dir=export_dir,
        lang=lang,
        active_rules=_active_rules_from_prompt(export_dir, lang),
        reports=_read_reports(export_dir),
        columns=columns,
        rows=rows,
        skipped_rows=skipped,
    )
