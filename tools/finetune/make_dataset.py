#!/usr/bin/env python3
"""Build a curated, runtime-identical SFT dataset for ``sortiton analyze``.

The dataset is derived deterministically from a real export folder:

* targeted in-chunk mutations produce ``korrekturen`` and ``regeln`` gold
  (so the model learns to repair without inventing values),
* real duplicates / mixed track formats produce ``befunde`` gold,
* clean chunks produce abstention gold (empty output),
* the overview chunk produces report-grounded findings.

Every gold answer is validated with the runtime validator before it is
accepted.  Splits assign every connected set of chunks (chunks that share any
group label, see ``assign_splits``) to one split, so no group leaks across
splits even when chunks pack rows of several groups.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from sortiton.features.analyze import prompt  # noqa: E402
from sortiton.features.analyze.export_reader import (  # noqa: E402
    ExportData, TrackRow, read_export,
)
from sortiton.features.analyze.validate import (  # noqa: E402
    Validator, _active_maps, build_index,
)

EMPTY_RULES = {"artist": {}, "artist_regex": {}, "genre": {}, "protected": []}
LATIN_ACCENT_RE = re.compile(r"[\u00c0-\u024f\u1e00-\u1eff]")
SLASH_RE = re.compile(r"^\d+/\d+$")
PLAIN_RE = re.compile(r"^\d+$")


def empty_gold() -> dict:
    return {"befunde": [], "regeln": _empty_rules(), "korrekturen": []}


def _empty_rules() -> dict:
    return {"artist": {}, "artist_regex": {}, "genre": {}, "protected": []}


def strip_latin_diacritics(value: str) -> str:
    """Remove combining marks from Latin letters, keep everything else."""
    out: list[str] = []
    last_base = ""
    for ch in unicodedata.normalize("NFD", value):
        if unicodedata.combining(ch) and last_base and \
                last_base.isascii() and last_base.isalpha():
            continue
        out.append(ch)
        if not unicodedata.combining(ch):
            last_base = ch
    return unicodedata.normalize("NFC", "".join(out))


def apply_rows(export: ExportData,
               changes: dict[str, dict[str, str]]) -> ExportData:
    rows = [dataclasses.replace(row, cells={**row.cells, **changes[row.path]})
            if row.path in changes else row
            for row in export.rows]
    return dataclasses.replace(export, rows=rows)


def mutated_chunk(chunk: prompt.Chunk,
                  changes: dict[str, dict[str, str]]) -> prompt.Chunk:
    rows = tuple(
        dataclasses.replace(row, cells={**row.cells, **changes[row.path]})
        if row.path in changes else row
        for row in chunk.rows)
    return dataclasses.replace(chunk, rows=rows)


def chunk_groups(chunk: prompt.Chunk) -> tuple[str, ...]:
    """All group labels of a chunk, in payload order."""
    labels = tuple(dict.fromkeys(chunk.row_groups))
    if labels:
        return labels
    return (chunk.group_label,) if chunk.group_label else ()


def split_for(groups: tuple[str, ...]) -> str:
    """Split of a group set; the same set always lands in the same split."""
    key = "\0".join(sorted(set(groups)))
    bucket = int(hashlib.sha1(key.encode("utf-8")).hexdigest()[:8], 16) % 10
    if bucket < 8:
        return "train"
    if bucket == 8:
        return "val"
    return "test"


def assign_splits(chunks: list[prompt.Chunk]) -> dict[int, str]:
    """Split per chunk, never separating chunks that share a group.

    Packed chunks can contain rows of several groups, so a split per
    ``group_label`` would leak groups across train/val/test. Chunks that share
    any group form one component and get one split.  With only ~45 packed
    chunks a plain hash bucket is badly skewed, so components are stratified
    (finding vs clean chunks) and assigned deterministically in 80/10/10
    proportions.
    """
    parent: dict[int, int] = {chunk.chunk_index: chunk.chunk_index
                              for chunk in chunks}

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    by_group: dict[str, list[int]] = defaultdict(list)
    for chunk in chunks:
        for label in chunk_groups(chunk):
            by_group[label].append(chunk.chunk_index)
    for indexes in by_group.values():
        for other in indexes[1:]:
            union(indexes[0], other)

    components: dict[int, list[prompt.Chunk]] = defaultdict(list)
    for chunk in chunks:
        components[find(chunk.chunk_index)].append(chunk)

    buckets: dict[str, list[tuple[str, list[prompt.Chunk]]]] = defaultdict(list)
    for members in components.values():
        groups = tuple(sorted({label for chunk in members
                               for label in chunk_groups(chunk)}))
        key = hashlib.sha1("\0".join(groups).encode("utf-8")).hexdigest()
        if any(chunk.kind == "overview" for chunk in members):
            bucket = "overview"
        elif any(has_real_anomaly(chunk) for chunk in members):
            bucket = "finding"
        else:
            bucket = "clean"
        buckets[bucket].append((key, members))

    splits: dict[int, str] = {}
    for bucket, entries in buckets.items():
        entries.sort(key=lambda entry: entry[0])
        count = len(entries)
        if bucket == "overview" or count < 3:
            share = 0
        elif count < 10:
            share = 1
        else:
            share = max(1, int(count * 0.1 + 0.5))
        share = min(share, max(0, (count - 1) // 2))
        assignments = (("train", count - 2 * share),
                       ("val", share), ("test", share))
        position = 0
        for split, amount in assignments:
            for _, members in entries[position:position + amount]:
                for chunk in members:
                    splits[chunk.chunk_index] = split
            position += amount
    return splits


@dataclass
class Instance:
    kind: str
    chunk: prompt.Chunk
    export: ExportData
    gold: dict
    group: str
    split: str
    detail: str
    base_chunk_index: int
    groups: tuple[str, ...] = ()


def validate_gold(inst: Instance) -> tuple[bool, str]:
    validator = Validator(build_index(inst.export), inst.export.active_rules)
    validator.add_chunk(inst.chunk.chunk_index, inst.gold)
    result = validator.finish()
    if result.rejected:
        return False, f"rejected: {result.rejected[0].reason}"
    if result.warnings:
        return False, f"warning: {result.warnings[0]}"
    expected_fixes = {
        (fix["path"], fix["feld"], fix["alt"], fix["neu"])
        for fix in inst.gold["korrekturen"]}
    got_fixes = {(f.path, f.field, f.old, f.new) for f in result.fixes}
    expected_rules = set()
    regeln = inst.gold["regeln"]
    for section in ("artist", "artist_regex", "genre"):
        for key, value in regeln.get(section, {}).items():
            expected_rules.add((section, key, value))
    got_rules = {(r.section, r.key, r.value) for r in result.rules}
    if got_fixes != expected_fixes:
        return False, f"fix mismatch: {got_fixes} != {expected_fixes}"
    if got_rules != expected_rules:
        return False, f"rule mismatch: {got_rules} != {expected_rules}"
    if len(result.findings) != len(inst.gold["befunde"]):
        return False, "finding count mismatch"
    return True, ""


# --------------------------------------------------------------------------
# chunk analysis
# --------------------------------------------------------------------------

def is_slash(value: str) -> bool:
    return bool(SLASH_RE.match(value.strip()))


def is_plain(value: str) -> bool:
    return bool(PLAIN_RE.match(value.strip()))


def detect_findings(chunk: prompt.Chunk, lang: str) -> list[dict]:
    """Deterministic findings for real anomalies visible in one chunk."""
    findings: list[dict] = []
    by_title: dict[tuple[str, str, str], list[TrackRow]] = defaultdict(list)
    for row in chunk.rows:
        title = row.cells.get("title", "").strip()
        if title:
            by_title[(row.cells.get("albumartist", ""),
                      row.cells.get("album", ""), title)].append(row)
    for (aa, album, title), rows in by_title.items():
        if len(rows) < 2:
            continue
        second = rows[1]
        if lang == "de":
            obs = (f"Titel '{title}' kommt im Album '{album}' mehrfach vor "
                   f"({len(rows)}×).")
            sug = "Prüfen, ob eine der Dateien ein Duplikat ist."
        else:
            obs = (f"Title '{title}' appears multiple times in album "
                   f"'{album}' ({len(rows)}×).")
            sug = "Check whether one of the files is a duplicate."
        findings.append({"kategorie": "duplikat", "pfad": second.path,
                         "feld": "title", "beobachtung": obs[:400],
                         "vorschlag": sug[:400]})

    by_album: dict[tuple[str, str], list[TrackRow]] = defaultdict(list)
    for row in chunk.rows:
        album = row.cells.get("album", "").strip()
        if album:
            by_album[(row.cells.get("albumartist", ""), album)].append(row)
    for (aa, album), rows in by_album.items():
        if len(rows) < 2:
            continue
        tracks = [row.cells.get("track", "").strip() for row in rows]
        if not all(tracks):
            continue
        slash_rows = [row for row, value in zip(rows, tracks) if is_slash(value)]
        plain_rows = [row for row, value in zip(rows, tracks) if is_plain(value)]
        if not slash_rows or not plain_rows:
            continue
        if len(slash_rows) <= len(plain_rows):
            minority, minority_kind = slash_rows, "n/t"
            majority_kind = "einfache Zahl"
        else:
            minority, minority_kind = plain_rows, "einfache Zahl"
            majority_kind = "n/t"
        chosen = minority[0]
        if lang == "de":
            obs = (f"Track-Format im Album '{album}' uneinheitlich: "
                   f"{len(slash_rows)}× 'n/t', {len(plain_rows)}× einfache Zahl.")
        else:
            obs = (f"Track format in album '{album}' inconsistent: "
                   f"{len(slash_rows)}× 'n/t', {len(plain_rows)}× plain number.")
        findings.append({"kategorie": "track", "pfad": chosen.path,
                         "feld": "track", "beobachtung": obs[:400],
                         "vorschlag": ("Einheitliches Format innerhalb des "
                                       "Albums verwenden." if lang == "de" else
                                       "Use one consistent format within the "
                                       "album.")})
    max_items, _ = prompt.schema_limits(chunk)
    return findings[:max_items]


def has_real_anomaly(chunk: prompt.Chunk) -> bool:
    return bool(detect_findings(chunk, "de"))


def existing_values(export: ExportData, field: str) -> set[str]:
    return {row.cells.get(field, "") for row in export.rows}


def active_keys(export: ExportData) -> dict[str, set[str]]:
    maps = _active_maps(export.active_rules)
    return {section: {key.casefold() for key in values}
            for section, values in maps.items()}


# --------------------------------------------------------------------------
# candidate generation
# --------------------------------------------------------------------------

def fix_gold(changes: list[tuple[str, str, str, str]]) -> dict:
    """changes: (path, field, old_current, new) where old_current is in chunk."""
    return {
        "befunde": [],
        "regeln": _empty_rules(),
        "korrekturen": [{"path": path, "feld": field, "alt": old, "neu": new}
                        for path, field, old, new in changes],
    }


def rule_gold(section: str, key: str, value: str) -> dict:
    regeln = _empty_rules()
    regeln[section][key] = value
    return {"befunde": [], "regeln": regeln, "korrekturen": []}


def make_instance(kind: str, export: ExportData, chunk: prompt.Chunk,
                  changes: dict[str, dict[str, str]], gold: dict,
                  detail: str, splits: dict[int, str]) -> Instance:
    return Instance(
        kind=kind,
        chunk=mutated_chunk(chunk, changes),
        export=apply_rows(export, changes),
        gold=gold,
        group=chunk.group_label,
        split=splits[chunk.chunk_index],
        detail=detail,
        base_chunk_index=chunk.chunk_index,
        groups=chunk_groups(chunk),
    )


def generate_candidates(export: ExportData,
                        chunks: list[prompt.Chunk]) -> tuple[list[Instance],
                                                             list[Instance]]:
    """Return (mutation/abstain instances, finding instances)."""
    splits = assign_splits(chunks)
    existing = {field: existing_values(export, field)
                for field in ("artist", "album", "genre", "title")}
    keys = active_keys(export)
    rng = random.Random(20261222)
    mutations: list[Instance] = []
    finding_instances: list[Instance] = []
    overview_chunks: list[prompt.Chunk] = []

    for chunk in chunks:
        if chunk.kind == "overview":
            overview_chunks.append(chunk)
            continue
        if has_real_anomaly(chunk):
            findings = detect_findings(chunk, "de")
            gold = {"befunde": findings, "regeln": _empty_rules(),
                    "korrekturen": []}
            finding_instances.append(Instance(
                kind="finding", chunk=chunk, export=export, gold=gold,
                group=chunk.group_label, split=splits[chunk.chunk_index],
                detail=";".join(f["kategorie"] for f in findings),
                base_chunk_index=chunk.chunk_index,
                groups=chunk_groups(chunk)))
            continue

        rows = chunk.rows
        # --- case fixes: one mutated row per repeated value ---------------
        for field in ("artist", "album", "genre"):
            by_value: dict[str, list[TrackRow]] = defaultdict(list)
            for row in rows:
                value = row.cells.get(field, "")
                if value.strip():
                    by_value[value].append(row)
            for value, same_rows in sorted(by_value.items()):
                if len(same_rows) < 2:
                    continue
                if field == "genre" and ("|" in value or ";" in value):
                    continue
                variant = value.lower()
                if variant == value or variant in existing[field]:
                    continue
                if field in ("artist", "genre") and \
                        variant.casefold() in keys.get(field, set()):
                    continue
                if field == "artist" and \
                        (value.casefold() in keys.get("protected", set()) or
                         variant.casefold() in keys.get("protected", set())):
                    continue
                chosen = same_rows[rng.randrange(len(same_rows))]
                changes = {chosen.path: {field: variant}}
                gold = fix_gold([(chosen.path, field, variant, value)])
                inst = make_instance(f"fix_case_{field}", export, chunk,
                                     changes, gold, f"{value!r}->{variant!r}",
                                     splits)
                ok, reason = validate_gold(inst)
                if ok:
                    mutations.append(inst)
                else:
                    print(f"skip fix_case_{field}: {reason}",
                          file=sys.stderr)

        # --- diacritic fixes: one mutated row per repeated value ----------
        for field in ("artist", "album"):
            by_value = defaultdict(list)
            for row in rows:
                value = row.cells.get(field, "")
                if value.strip():
                    by_value[value].append(row)
            for value, same_rows in sorted(by_value.items()):
                if len(same_rows) < 2 or not LATIN_ACCENT_RE.search(value):
                    continue
                variant = strip_latin_diacritics(value)
                if variant == value or variant in existing[field]:
                    continue
                chosen = same_rows[rng.randrange(len(same_rows))]
                changes = {chosen.path: {field: variant}}
                gold = fix_gold([(chosen.path, field, variant, value)])
                inst = make_instance(f"fix_diacritic_{field}", export, chunk,
                                     changes, gold, f"{value!r}->{variant!r}",
                                     splits)
                ok, reason = validate_gold(inst)
                if ok:
                    mutations.append(inst)
                else:
                    print(f"skip fix_diacritic_{field}: {reason}",
                          file=sys.stderr)

        # --- track / disc format fixes ------------------------------------
        by_album = defaultdict(list)
        for row in rows:
            album = row.cells.get("album", "").strip()
            if album:
                by_album[(row.cells.get("albumartist", ""), album)].append(row)
        for field in ("track", "disc"):
            for (aa, album), album_rows in by_album.items():
                if len(album_rows) < 2:
                    continue
                values = [row.cells.get(field, "").strip()
                          for row in album_rows]
                if not all(values) or not all(is_slash(v) for v in values):
                    continue
                chosen, current = album_rows[rng.randrange(len(album_rows))], \
                    values[rng.randrange(len(album_rows))]
                variant = current.split("/", 1)[0]
                changes = {chosen.path: {field: variant}}
                gold = fix_gold([(chosen.path, field, variant, current)])
                inst = make_instance(f"fix_{field}_format", export, chunk,
                                     changes, gold,
                                     f"{current!r}->{variant!r}", splits)
                ok, reason = validate_gold(inst)
                if ok:
                    mutations.append(inst)
                else:
                    print(f"skip fix_{field}_format: {reason}", file=sys.stderr)

        # --- rule gold: three mutated rows per repeated value -------------
        for field, section in (("artist", "artist"), ("genre", "genre")):
            by_value = defaultdict(list)
            for row in rows:
                value = row.cells.get(field, "")
                if value.strip():
                    by_value[value].append(row)
            for value, same_rows in sorted(by_value.items()):
                if len(same_rows) < 5:
                    continue
                if field == "genre" and ("|" in value or ";" in value):
                    continue
                variant = value.lower()
                if variant == value or variant in existing[field]:
                    continue
                if variant.casefold() in keys.get(field, set()):
                    continue
                if field == "artist" and value.casefold() in \
                        keys.get("protected", set()):
                    continue
                picked = same_rows[:]
                rng.shuffle(picked)
                picked = picked[:3]
                changes: dict[str, dict[str, str]] = {}
                for row in picked:
                    changes.setdefault(row.path, {})[field] = variant
                gold = rule_gold(section, variant, value)
                inst = make_instance(f"rule_{section}", export, chunk,
                                     changes, gold, f"{value!r}->{variant!r}",
                                     splits)
                ok, reason = validate_gold(inst)
                if ok:
                    mutations.append(inst)
                else:
                    print(f"skip rule_{section}: {reason}", file=sys.stderr)

    # --- abstention gold ---------------------------------------------------
    clean_chunks = [c for c in chunks
                    if c.kind == "rows" and not has_real_anomaly(c)]
    rng.shuffle(clean_chunks)
    for chunk in clean_chunks[:120]:
        inst = Instance(kind="abstain", chunk=chunk, export=export,
                        gold=empty_gold(), group=chunk.group_label,
                        split=splits[chunk.chunk_index], detail="clean",
                        base_chunk_index=chunk.chunk_index,
                        groups=chunk_groups(chunk))
        ok, reason = validate_gold(inst)
        if ok:
            mutations.append(inst)
        else:
            print(f"skip abstain: {reason}", file=sys.stderr)

    # --- overview gold -----------------------------------------------------
    for chunk in overview_chunks:
        missing = {
            "genre": sum(1 for r in export.rows
                         if not r.cells.get("genre", "").strip()),
            "cover": sum(1 for r in export.rows
                         if not r.cells.get("cover", "").strip()),
            "track": sum(1 for r in export.rows
                         if not r.cells.get("track", "").strip()),
        }
        findings = []
        if missing["genre"]:
            findings.append({
                "kategorie": "genre", "pfad": "", "feld": "genre",
                "beobachtung": (f"{missing['genre']} von {len(export.rows)} "
                                "Dateien haben kein Genre." if chunk.rows == ()
                                else f"{missing['genre']} Dateien ohne Genre.")[:400],
                "vorschlag": "Fehlende Genres prüfen und ergänzen.",
            })
        if missing["cover"]:
            findings.append({
                "kategorie": "cover", "pfad": "", "feld": "cover",
                "beobachtung": f"{missing['cover']} Dateien ohne Cover.",
                "vorschlag": "Fehlende Cover prüfen.",
            })
        if missing["track"]:
            findings.append({
                "kategorie": "track", "pfad": "", "feld": "track",
                "beobachtung": f"{missing['track']} Dateien ohne Tracknummer.",
                "vorschlag": "Fehlende Tracknummern prüfen.",
            })
        gold = {"befunde": findings[:20], "regeln": _empty_rules(),
                "korrekturen": []}
        inst = Instance(kind="overview", chunk=chunk, export=export, gold=gold,
                        group="overview", split="train", detail="overview",
                        base_chunk_index=chunk.chunk_index,
                        groups=chunk_groups(chunk))
        ok, reason = validate_gold(inst)
        if ok:
            mutations.append(inst)
        else:
            print(f"skip overview: {reason}", file=sys.stderr)

    return mutations, finding_instances


# --------------------------------------------------------------------------
# sampling / rendering
# --------------------------------------------------------------------------

DEFAULT_CAPS = {
    "fix_case_artist": 40,
    "fix_case_album": 30,
    "fix_case_genre": 30,
    "fix_diacritic_artist": 16,
    "fix_diacritic_album": 10,
    "fix_track_format": 40,
    "fix_disc_format": 30,
    "rule_artist": 20,
    "rule_genre": 20,
    "finding": 30,
    "abstain": 80,
    "overview": 1,
}


def localised_gold(gold: dict, lang: str) -> dict:
    """Translate deterministic finding texts for the English variants."""
    translated = json.loads(json.dumps(gold, ensure_ascii=False))
    if lang == "de":
        return translated
    for item in translated.get("befunde", []):
        obs = item.get("beobachtung", "")
        obs = re.sub(r"Titel '(.+?)' kommt im Album '(.+?)' mehrfach vor \((\d+)×\)\.",
                     lambda m: f"Title '{m.group(1)}' appears multiple times in album "
                               f"'{m.group(2)}' ({m.group(3)}×).", obs)
        obs = re.sub(r"Track-Format im Album '(.+?)' uneinheitlich: "
                     r"(\d+)× 'n/t', (\d+)× einfache Zahl\.",
                     lambda m: f"Track format in album '{m.group(1)}' inconsistent: "
                               f"{m.group(2)}× 'n/t', {m.group(3)}× plain number.", obs)
        obs = re.sub(r"(\d+) von (\d+) Dateien haben kein Genre\.",
                     lambda m: f"{m.group(1)} of {m.group(2)} files have no genre.", obs)
        obs = re.sub(r"(\d+) Dateien ohne Genre\.",
                     lambda m: f"{m.group(1)} files without genre.", obs)
        obs = re.sub(r"(\d+) Dateien ohne Cover\.",
                     lambda m: f"{m.group(1)} files without cover.", obs)
        obs = re.sub(r"(\d+) Dateien ohne Tracknummer\.",
                     lambda m: f"{m.group(1)} files without track number.", obs)
        item["beobachtung"] = obs
        sug = item.get("vorschlag", "")
        sug = sug.replace("Prüfen, ob eine der Dateien ein Duplikat ist.",
                          "Check whether one of the files is a duplicate.")
        sug = sug.replace("Einheitliches Format innerhalb des Albums verwenden.",
                          "Use one consistent format within the album.")
        sug = sug.replace("Fehlende Genres prüfen und ergänzen.",
                          "Check and add missing genres.")
        sug = sug.replace("Fehlende Cover prüfen.", "Check missing covers.")
        sug = sug.replace("Fehlende Tracknummern prüfen.",
                          "Check missing track numbers.")
        item["vorschlag"] = sug
    return translated


def render_example(inst: Instance, lang: str,
                   export_rows_lang: ExportData) -> dict:
    gold = localised_gold(inst.gold, lang)
    system = prompt.system_prompt(lang)
    user = prompt.user_prompt(export_rows_lang, inst.chunk, lang)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
        {"role": "assistant", "content": json.dumps(gold, ensure_ascii=False,
                                                    separators=(",", ":"))},
    ]
    return {
        "messages": messages,
        "meta": {
            "lang": lang,
            "group": inst.group,
            "groups": list(inst.groups),
            "chunk_index": inst.base_chunk_index,
            "kind": inst.kind,
            "split": inst.split,
            "detail": inst.detail,
            "prompt_version": prompt.PROMPT_VERSION,
            "source": "real-export",
            "mutation": inst.kind.startswith(("fix_", "rule_")),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--chunk-chars", type=int, default=8000)
    parser.add_argument("--stats-only", action="store_true")
    parser.add_argument("--seed", type=int, default=20261222)
    args = parser.parse_args()

    export_de = read_export(args.export, "de")
    export_en = read_export(args.export, "en")
    chunks = prompt.build_chunks(export_de, args.chunk_chars, "de")
    print(f"rows={len(export_de.rows)} chunks={len(chunks)}")
    mutations, findings = generate_candidates(export_de, chunks)
    counts = Counter((inst.kind, inst.split) for inst in mutations + findings)
    print("candidate counts:")
    for (kind, split), count in sorted(counts.items()):
        print(f"  {kind:24} {split:5} {count}")
    print("total per kind:")
    by_kind = Counter(inst.kind for inst in mutations + findings)
    for kind, count in sorted(by_kind.items()):
        print(f"  {kind:24} {count}")
    if args.stats_only:
        return 0

    rng = random.Random(args.seed)
    by_kind: dict[str, dict[str, list[Instance]]] = defaultdict(
        lambda: defaultdict(list))
    for inst in mutations + findings:
        by_kind[inst.kind][inst.split].append(inst)
    selected: list[Instance] = []
    for kind, cap in DEFAULT_CAPS.items():
        buckets = by_kind[kind]
        if kind == "overview":
            selected.extend(buckets["train"][:1])
            continue
        for split, share in (("train", 0.8), ("val", 0.1), ("test", 0.1)):
            pool = buckets[split][:]
            rng.shuffle(pool)
            limit = max(1, int(round(cap * share))) if pool else 0
            selected.extend(pool[:limit])

    args.out.mkdir(parents=True, exist_ok=True)
    written: dict[str, list[dict]] = {"train": [], "val": [], "test": []}
    for inst in selected:
        for lang in ("de", "en"):
            base_export = export_de if lang == "de" else export_en
            # mutations are keyed by path; rebuild the language export with
            # the mutated cell values taken from inst.chunk
            mutated_values = {row.path: row.cells for row in inst.chunk.rows}
            rows = [dataclasses.replace(row, cells=mutated_values[row.path])
                    if row.path in mutated_values else row
                    for row in base_export.rows]
            lang_export = dataclasses.replace(base_export, rows=rows)
            example = render_example(inst, lang, lang_export)
            example["meta"]["kind"] = inst.kind
            written[inst.split].append(example)
    for split, examples in written.items():
        path = args.out / f"{split}.jsonl"
        with path.open("w", encoding="utf-8") as handle:
            for example in examples:
                handle.write(json.dumps(example, ensure_ascii=False) + "\n")
        print(f"{path}: {len(examples)} examples")
    manifest = {
        "export": str(args.export),
        "chunk_chars": args.chunk_chars,
        "prompt_version": prompt.PROMPT_VERSION,
        "seed": args.seed,
        "caps": DEFAULT_CAPS,
        "counts": {split: len(examples)
                   for split, examples in written.items()},
        "kinds": dict(Counter(example["meta"]["kind"]
                              for examples in written.values()
                              for example in examples)),
    }
    (args.out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
