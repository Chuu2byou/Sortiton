"""Read-only input adapters: JSONL datasets, TSV exports, and sound folders."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .prefilter import HEADER, extract_tsv


def _jsonl_records(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_no}: ungültiges JSON: {exc}") from exc
            if isinstance(record, dict):
                rows.append(record)
    return rows


def _record_rows(record: dict) -> list[dict]:
    # Dataset prompts contain the authoritative TSV (the top-level ``rows``
    # field is often only a list of path strings).
    if "messages" in record:
        messages = record.get("messages") or []
        user = next((m for m in messages if isinstance(m, dict) and m.get("role") == "user"), None)
        if user is not None:
            content = user.get("content", "")
            if isinstance(content, dict):
                content = json.dumps(content, ensure_ascii=False)
            rows = extract_tsv(str(content))
            if rows:
                return rows
    if isinstance(record.get("rows"), list):
        dict_rows = [dict(row) for row in record["rows"] if isinstance(row, dict)]
        if dict_rows:
            return dict_rows
    if "path" in record:
        return [dict(record)]
    return []


def _normalize_rows(rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        clean = {key: ("" if row.get(key) is None else str(row.get(key))) for key in HEADER}
        for key, value in row.items():
            if key not in clean and value is not None:
                clean[key] = str(value)
        out.append(clean)
    return out


def _chunk_from_record(record: dict, split: str, fallback_index: int) -> dict | None:
    meta = record.get("meta") if isinstance(record.get("meta"), dict) else {}
    rows = _normalize_rows(_record_rows(record))
    if not rows:
        return None
    chunk_index = meta.get("chunk_index", fallback_index)
    return {
        "split": split,
        "chunk_index": chunk_index,
        "rows": rows,
        "meta": meta,
        "record": record,
        "source_kind": "jsonl",
    }


def _count_input(report: dict | None) -> None:
    if report is not None:
        report["input_chunks"] = int(report.get("input_chunks", 0)) + 1


def _count_skip(report: dict | None, reason: str = "empty_or_no_tsv") -> None:
    if report is not None:
        reasons = report.setdefault("skipped_chunk_reasons", {})
        reasons[reason] = int(reasons.get(reason, 0)) + 1


def load_jsonl(path: Path, split: str | None = None, report: dict | None = None) -> list[dict]:
    chunks = []
    for idx, record in enumerate(_jsonl_records(path)):
        _count_input(report)
        name = split or (record.get("meta") or {}).get("source") or path.stem
        chunk = _chunk_from_record(record, str(name), idx)
        if chunk:
            chunks.append(chunk)
        else:
            _count_skip(report)
    return chunks


def _read_tsv_file(path: Path) -> list[dict]:
    rows = []
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        return rows
    header = lines[0].split("\t")
    for line_no, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) != len(header):
            raise ValueError(f"{path}:{line_no}: {len(fields)} Felder, erwartet {len(header)}")
        rows.append(dict(zip(header, fields)))
    return rows


def load_tsv_dir(directory: Path, report: dict | None = None) -> list[dict]:
    files = sorted(directory.glob("tracks_part*.tsv"))
    if not files:
        files = sorted(directory.glob("*.tsv"))
    chunks = []
    for idx, file in enumerate(files, 1):
        rows = _normalize_rows(_read_tsv_file(file))
        _count_input(report)
        if rows:
            chunks.append({
                "split": directory.name, "chunk_index": idx, "rows": rows,
                "meta": {"chunk_index": idx, "source": "tsv"}, "record": None,
                "source_kind": "tsv",
            })
        else:
            _count_skip(report)
    return chunks


def summarize_tag_backends(records: list[dict]) -> dict:
    """Report which tag reader actually read the library records.

    ``mutagen`` is preferred; a missing mutagen silently switched every file
    to the ffprobe fallback and wrong candidate counts were the result. The
    summary therefore names the backend and carries a loud warning.
    """
    from .. import tags as tags_module

    counts = {"mutagen": 0, "ffprobe": 0}
    for record in records:
        backend = record.get("tag_backend")
        if backend in counts:
            counts[backend] += 1
    mutagen_available = bool(getattr(tags_module, "MUTAGEN_AVAILABLE", True))
    if counts["mutagen"] > 0:
        backend = "mutagen"
    elif counts["ffprobe"] > 0:
        backend = "ffprobe"
    else:
        backend = "mutagen" if mutagen_available else "ffprobe"
    warning = None
    if not mutagen_available:
        warning = (
            "mutagen ist nicht verfügbar — Tag-Reader-Fallback auf ffprobe aktiv. "
            "Andere Tag-Werte möglich; bitte mit einer Umgebung mit mutagen erneut prüfen."
        )
    return {
        "tag_backend": backend,
        "tag_backends_used": counts,
        "tag_backend_warning": warning,
        "mutagen_available": mutagen_available,
    }


def load_library(directory: Path, report: dict | None = None) -> list[dict]:
    from .. import config
    from ..features.export.reader import scan
    records = scan(directory, max(1, min(4, config.READ_WORKERS)),
                   include_backend=True)
    if report is not None:
        report.update(summarize_tag_backends(records))
    rows = []
    for rec in records:
        rows.append({
            "path": rec.get("path", ""),
            "artist": rec.get("artist", ""),
            "albumartist": rec.get("albumartist", ""),
            "album": rec.get("album", ""),
            "title": rec.get("title", ""),
            "track": rec.get("track", ""),
            "disc": rec.get("disc", ""),
            "year": rec.get("year", ""),
            "genre": rec.get("genre", ""),
            "sek": str(rec.get("dur", 0) or 0),
            "kbps": str(rec.get("kbps", 0) or 0),
            "codec": rec.get("codec", ""),
            "cover": "j" if rec.get("cover") else "n",
            "gruppe": "",
        })
    _count_input(report)
    if not rows:
        _count_skip(report)
        return []
    return [{
        "split": directory.name, "chunk_index": 1, "rows": _normalize_rows(rows),
        "meta": {"chunk_index": 1, "source": "library"}, "record": None,
        "source_kind": "library",
    }]


def detect_format(source: Path) -> str:
    if source.is_file():
        if source.suffix.lower() == ".jsonl":
            return "jsonl"
        if source.suffix.lower() == ".tsv":
            return "tsv"
        raise ValueError(f"Kein unterstütztes Eingabeformat: {source}")
    if source.is_dir():
        if any(source.glob("tracks_part*.tsv")) or any(source.glob("*.tsv")):
            return "tsv"
        if any(source.glob("*.jsonl")):
            return "jsonl"
        from .. import config
        for folder, subdirs, files in os.walk(source):
            subdirs[:] = [
                d for d in subdirs
                if not d.startswith(".") and not (Path(folder) / d).is_symlink()
            ]
            for name in files:
                if name.startswith("."):
                    continue
                candidate = Path(folder) / name
                if candidate.is_symlink():
                    continue
                if candidate.suffix.lower() in config.READ_EXTENSIONS:
                    return "library"
        return "jsonl"
    raise FileNotFoundError(str(source))


def load_input(source: str | Path, input_format: str = "auto", split: str | None = None,
               report: dict | None = None) -> list[dict]:
    path = Path(source).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Eingabe nicht gefunden: {path}")
    fmt = detect_format(path) if input_format == "auto" else input_format
    if fmt == "jsonl":
        if path.is_file():
            return load_jsonl(path, split, report)
        chunks = []
        files = sorted(path.glob("*.jsonl"))
        for file in files:
            chunks.extend(load_jsonl(file, split if len(files) == 1 else None, report))
        return chunks
    if fmt == "tsv":
        if path.is_file():
            _count_input(report)
            rows = _normalize_rows(_read_tsv_file(path))
            if not rows:
                _count_skip(report)
                return []
            return [{
                "split": split or path.stem, "chunk_index": 1, "rows": rows,
                "meta": {"chunk_index": 1, "source": "tsv"}, "record": None,
                "source_kind": "tsv",
            }]
        return load_tsv_dir(path, report)
    if fmt == "library":
        if not path.is_dir():
            raise ValueError("input-format library erwartet einen Ordner")
        return load_library(path, report)
    raise ValueError(f"Unbekanntes Eingabeformat: {fmt}")
