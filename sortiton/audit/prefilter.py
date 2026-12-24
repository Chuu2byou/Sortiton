"""Deterministic, read-only prefilter: turns metadata rows into candidates."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import PurePosixPath

HEADER = [
    "path", "artist", "albumartist", "album", "title", "track", "disc",
    "year", "genre", "sek", "kbps", "codec", "cover", "gruppe",
]
VALUE_FIELDS = ("artist", "albumartist", "album")
FUZZY_FIELDS = ("artist", "albumartist", "album")
WS_RE = re.compile(r"\s+")
MULTIVALUE_SEP_RE = re.compile(r"\s*[;|]\s*")
FEAT_RE = re.compile(r"(?i)(featuring|feat\.?|ft\.?)")

# Typography characters are intentionally separated from hidden/invisible ones.
TYPO_CHARS = {
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
    "\u2014": "-", "\u2015": "-", "\u02bc": "'", "\ua78c": "'",
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"',
}
INVISIBLE_CHARS = {
    "\u00a0": " ", "\u202f": " ", "\u2009": " ",
    "\u200b": "", "\u200c": "", "\u200d": "", "\ufeff": "", "\u00ad": "",
}
# Kept for callers that want the old combined view.
ATYPICAL_CHAR_MAP = {**TYPO_CHARS, **INVISIBLE_CHARS}


def norm_ws(text: str) -> str:
    return WS_RE.sub(" ", text.strip())


def alnum_norm(text: str) -> str:
    """Alphanumerics and whitespace only, casefolded."""
    text = unicodedata.normalize("NFC", text).casefold()
    text = "".join(ch if ch.isalnum() else " " for ch in text)
    return norm_ws(text)


def ascii_fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _fs_cfg(rules: dict) -> dict:
    return rules.get("fs_sanitization", {})


def fs_sanitize_tag(text: str, rules: dict) -> str:
    """Deterministic tag -> expected path segment sanitizer."""
    cfg = _fs_cfg(rules)
    text = unicodedata.normalize(cfg.get("unicode_norm", "NFC"), text)
    seps = cfg.get("multi_value_separators", [";", "|"])
    if seps:
        pattern = r"\s*[" + re.escape("".join(seps)) + r"]\s*"
        text = re.sub(pattern, cfg.get("canonical_separator", "; "), text)
    for ch, repl in (cfg.get("replace_map") or {}).items():
        text = text.replace(ch, repl)
    return text


def split_multi(text: str, rules: dict) -> list[str]:
    seps = _fs_cfg(rules).get("multi_value_separators", [";", "|"])
    if not seps:
        return [text]
    parts = re.split("[" + re.escape("".join(seps)) + "]", text)
    return [part.strip() for part in parts if part.strip()]


def tokens_equal(a: str, b: str, rules: dict) -> bool:
    ta, tb = split_multi(a, rules), split_multi(b, rules)
    return bool(ta) and [x.casefold() for x in ta] == [x.casefold() for x in tb]


def separator_only_diff(a: str, b: str, rules: dict) -> bool:
    if a == b:
        return False
    seps = _fs_cfg(rules).get("multi_value_separators", [";", "|"])
    if not any(ch in a or ch in b for ch in seps):
        return False
    return tokens_equal(a, b, rules)


def fs_block_reason(tag: str, seg: str, rules: dict) -> str:
    if fs_sanitize_tag(tag, rules) != fs_sanitize_tag(seg, rules):
        return ""
    parts = []
    seps = _fs_cfg(rules).get("multi_value_separators", [";", "|"])
    if any(ch in tag or ch in seg for ch in seps):
        parts.append("multivalue_separator -> canonical")
    if any(ch in (rules.get("fs_sanitization", {}).get("replace_map") or {}) for ch in tag + seg):
        parts.append("invalid/replaced characters -> replacement")
    if norm_ws(tag) == norm_ws(seg):
        parts.append("whitespace")
    return ", ".join(parts) or "sanitization"


def path_folders(path: str) -> tuple[str, str]:
    parts = [p for p in PurePosixPath(path).parts if p not in (".", "/", "")]
    folders = parts[:-1]
    if folders and folders[0] == "library":
        folders = folders[1:]
    artist_folder = folders[-2] if len(folders) >= 2 else (folders[0] if folders else "")
    album_folder = folders[-1] if folders else ""
    return artist_folder, album_folder


def filename_stem(path: str) -> str:
    name = PurePosixPath(path).name
    if "." in name:
        name = name.rsplit(".", 1)[0]
    # Library files follow the convention ``<track> - <title>.<ext>``; the
    # leading track number is not part of the title comparison.
    name = re.sub(r"^\s*\d+\s*-\s*", "", name)
    return name


def extract_tsv(user_content: str) -> list[dict]:
    """Parse the TSV table out of a prompt; overview chunks return []."""
    lines = user_content.splitlines()
    start = None
    header = None
    for i, line in enumerate(lines):
        if line.startswith("path\tartist\t"):
            header = line.split("\t")
            start = i + 1
            break
    if start is None:
        return []
    rows = []
    for line in lines[start:]:
        if not line.strip() or "\t" not in line:
            break
        fields = line.split("\t")
        if len(fields) != len(header):
            raise ValueError(f"TSV row has {len(fields)} fields, expected {len(header)}: {line[:80]!r}")
        rows.append(dict(zip(header, fields)))
    return rows


def make_candidate(rule, mode, field, alt, ref, paths, paths_by_field, reason, reason_detail=None):
    return {
        "rule": rule,
        "mode": mode,
        "field": field,
        "alt": alt,
        "ref": ref,
        "paths": sorted(set(paths)),
        "reason": reason,
        "reason_detail": reason_detail or {},
        "paths_by_field": paths_by_field,
    }


def add_candidate(out: list[dict], seen: dict, cand: dict) -> None:
    key = (cand["rule"], cand["field"], cand["alt"], cand["ref"])
    if key in seen:
        prev = seen[key]
        prev["paths"] = sorted(set(prev["paths"]) | set(cand["paths"]))
        for field, paths in cand.get("paths_by_field", {}).items():
            prev.setdefault("paths_by_field", {}).setdefault(field, [])
            prev["paths_by_field"][field] = sorted(set(prev["paths_by_field"][field]) | set(paths))
        return
    seen[key] = cand
    out.append(cand)


def within_chunk_variants(rows: list[dict], field: str) -> dict[str, list[str]]:
    buckets: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        buckets[row.get(field, "")].append(row.get("path", ""))
    return buckets


def _sep_canonical(tokens: list[str], rules: dict) -> str:
    sep = rules.get("conventions", {}).get("multi_artist_separator")
    if not sep:
        sep = rules.get("fs_sanitization", {}).get("canonical_separator", "; ")
    return sep.join(tokens)


def analyze_chunk(rows: list[dict], rules: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Run all prefilter rules on one chunk's row table."""
    if rules is None:
        from .config import load_rules
        rules = load_rules()
    thresholds = rules.get("thresholds", {})
    fuzzy_min_len = int(thresholds.get("fuzzy_min_len", 5))
    fuzzy_max_diff = int(thresholds.get("fuzzy_max_len_diff", 2))
    fuzzy_strict = float(thresholds.get("fuzzy_strict_ratio", 0.90))
    fuzzy_review = float(thresholds.get("fuzzy_review_ratio", 0.80))

    out: list[dict] = []
    seen: dict = {}
    ignored: list[dict] = []
    ignored_seen: dict = {}

    def add_ignored(field, alt, ref, path, detail):
        # A separator-only difference is handled by multi_artist_separator.
        if separator_only_diff(alt, ref, rules):
            return
        key = (field, alt, ref)
        if key not in ignored_seen:
            rec = {
                "rule": "fs_sanitized", "type": "fs_sanitized_ignored",
                "field": field, "alt": alt, "ref": ref, "paths": [path],
                "sanitize_detail": detail,
                "reason": "Pfad/Tag-Abweichung wird vollständig durch Dateisystem-Sanitisierung erklärt",
            }
            ignored_seen[key] = rec
            ignored.append(rec)
        elif path not in ignored_seen[key]["paths"]:
            ignored_seen[key]["paths"].append(path)
            ignored_seen[key]["paths"].sort()

    # spacing: per-row whitespace anomalies
    for row in rows:
        for field in ("artist", "albumartist", "album", "title"):
            value = row.get(field, "")
            if value != value.strip() or re.search(r"\s{2,}", value):
                add_candidate(out, seen, make_candidate(
                    "spacing", "auto_safe", field, value, norm_ws(value),
                    [row.get("path", "")], {field: [row.get("path", "")]},
                    "führende/abschließende oder mehrfache Leerzeichen",
                    {"trim_or_collapse": True},
                ))

    for field in ("artist", "albumartist", "album", "title"):
        buckets = within_chunk_variants(rows, field)
        by_norm = defaultdict(list)
        for value, paths in buckets.items():
            by_norm[norm_ws(value)].append((value, paths))
        for normalized, variants in by_norm.items():
            if len(variants) < 2:
                continue
            for value, paths in variants:
                if value != normalized:
                    add_candidate(out, seen, make_candidate(
                        "spacing", "auto_safe", field, value, normalized, paths, {field: paths},
                        "gleiche Schreibweise nach Leerzeichen-Normalisierung",
                        {"normalized": normalized},
                    ))

    # path segment spacing and tag-vs-path differences
    for row in rows:
        artist_folder, album_folder = path_folders(row.get("path", ""))
        for field, seg in (("artist", artist_folder), ("albumartist", artist_folder), ("album", album_folder)):
            if not seg:
                continue
            tag = row.get(field, "")
            if seg != seg.strip() or re.search(r"\s{2,}", seg):
                add_candidate(out, seen, make_candidate(
                    "spacing", "auto_safe", field, seg, norm_ws(seg),
                    [row.get("path", "")], {field: [row.get("path", "")]},
                    "Leerzeichen-Anomalie im Pfadsegment", {"path_segment": True},
                ))
            elif norm_ws(tag) == norm_ws(seg) and tag != seg:
                add_candidate(out, seen, make_candidate(
                    "spacing", "auto_safe", field, tag, seg,
                    [row.get("path", "")], {field: [row.get("path", "")]},
                    "Tag weicht nur in Leerzeichen vom Pfadsegment ab", {"path_segment": True},
                ))
            elif separator_only_diff(tag, seg, rules) and tag != seg:
                # handled as a separator convention below; never also ignored
                continue
            elif fs_sanitize_tag(tag, rules) == fs_sanitize_tag(seg, rules) and tag != seg:
                add_ignored(field, tag, seg, row.get("path", ""), fs_block_reason(tag, seg, rules))
            elif (alnum_norm(tag) == alnum_norm(seg) and tag != seg
                  and tag.casefold() != seg.casefold()
                  and ascii_fold(tag).casefold() != ascii_fold(seg).casefold()):
                if not any(c["rule"] == "spacing" and c["field"] == field and c["alt"] == tag for c in out):
                    add_candidate(out, seen, make_candidate(
                        "spacing", "juror", field, tag, seg,
                        [row.get("path", "")], {field: [row.get("path", "")]},
                        "Pfad/Tag unterscheiden sich in Separatoren/Satzzeichen, die nicht der Sanitisierung entsprechen",
                        {"path_segment": True, "alnum_equal": True,
                         "sanitized_tag": fs_sanitize_tag(tag, rules),
                         "sanitized_path": fs_sanitize_tag(seg, rules)},
                    ))

    # multi-value separator convention (``;`` vs ``|`` etc.)
    if rules.get("conventions", {}).get("multi_artist_separator") != "ignore":
        for field in ("artist", "albumartist", "album"):
            buckets = within_chunk_variants(rows, field)
            by_tokens = defaultdict(list)
            for value, paths in buckets.items():
                tokens = split_multi(value, rules)
                if len(tokens) >= 2:
                    by_tokens[tuple(x.casefold() for x in tokens)].append((value, paths, tokens))
            for _key, variants in by_tokens.items():
                canonical = _sep_canonical(variants[0][2], rules)
                for value, paths, _tokens in variants:
                    if value != canonical and separator_only_diff(value, canonical, rules):
                        add_candidate(out, seen, make_candidate(
                            "multi_artist_separator", "auto_safe", field, value, canonical,
                            paths, {field: paths},
                            "Mehrfach-Künstler nutzt nicht den kanonischen Separator",
                            {"canonical": canonical, "variant_count": len(paths)},
                        ))

    # within-chunk separator/punctuation-only variants (ambiguous, juror)
    for field in ("artist", "albumartist", "album"):
        buckets = within_chunk_variants(rows, field)
        by_alnum = defaultdict(list)
        for value, paths in buckets.items():
            by_alnum[alnum_norm(value)].append((value, paths))
        for _norm_value, variants in by_alnum.items():
            if len(variants) < 2:
                continue
            ordered = sorted(variants, key=lambda vp: (-len(vp[1]), vp[0]))
            ref = ordered[0][0]
            for value, paths in ordered[1:]:
                if separator_only_diff(value, ref, rules):
                    continue
                if (value.casefold() != ref.casefold()
                        and ascii_fold(value).casefold() != ascii_fold(ref).casefold()
                        and not any(c["rule"] == "spacing" and c["field"] == field and c["alt"] == value for c in out)):
                    add_candidate(out, seen, make_candidate(
                        "spacing", "juror", field, value, ref, paths, {field: paths},
                        "gleiche alphanumerische Schreibweise, aber Separatoren/Satzzeichen abweichend",
                        {"alnum_equal": True, "variant_count": len(paths), "ref_count": len(ordered[0][1])},
                    ))

    # case
    for field in VALUE_FIELDS:
        buckets = within_chunk_variants(rows, field)
        by_cf = defaultdict(list)
        for value, paths in buckets.items():
            by_cf[value.casefold()].append((value, paths))
        for _cf, variants in by_cf.items():
            if len(variants) < 2:
                continue
            ordered = sorted(variants, key=lambda vp: (-len(vp[1]), vp[0]))
            ref = ordered[0][0]
            for value, paths in ordered[1:]:
                add_candidate(out, seen, make_candidate(
                    "case", "juror", field, value, ref, paths, {field: paths},
                    "casefold-gleich, aber Schreibweise weicht innerhalb des Chunks ab",
                    {"casefold_equal": True, "variant_count": len(paths), "ref_count": len(ordered[0][1])},
                ))
    for row in rows:
        artist_folder, album_folder = path_folders(row.get("path", ""))
        for field, seg in (("artist", artist_folder), ("albumartist", artist_folder), ("album", album_folder)):
            if not seg:
                continue
            tag = row.get(field, "")
            san_tag = fs_sanitize_tag(tag, rules)
            san_seg = fs_sanitize_tag(seg, rules)
            if (san_tag != san_seg and san_tag.casefold() == san_seg.casefold() and tag != seg):
                add_candidate(out, seen, make_candidate(
                    "case", "juror", field, tag, seg, [row.get("path", "")], {field: [row.get("path", "")]},
                    "casefold-gleich zum Pfadsegment (nach Sanitisierung), roh aber andere Groß-/Kleinschreibung",
                    {"path_segment": True, "sanitized_tag": san_tag, "sanitized_path": san_seg},
                ))

    # diacritic / ASCII folding
    for field in VALUE_FIELDS:
        buckets = within_chunk_variants(rows, field)
        by_fold = defaultdict(list)
        for value, paths in buckets.items():
            by_fold[ascii_fold(value).casefold()].append((value, paths))
        for folded, variants in by_fold.items():
            if len(variants) < 2:
                continue
            ordered = sorted(variants, key=lambda vp: (-len(vp[1]), vp[0]))
            ref = ordered[0][0]
            for value, paths in ordered[1:]:
                if value.casefold() == ref.casefold():
                    continue
                add_candidate(out, seen, make_candidate(
                    "diacritic", "juror", field, value, ref, paths, {field: paths},
                    "NFKD-ASCII-Fold gleich, roh aber verschiedene Zeichen",
                    {"ascii_fold": folded, "variant_count": len(paths), "ref_count": len(ordered[0][1])},
                ))
    for row in rows:
        artist_folder, album_folder = path_folders(row.get("path", ""))
        for field, seg in (("artist", artist_folder), ("albumartist", artist_folder), ("album", album_folder)):
            if not seg:
                continue
            tag = row.get(field, "")
            san_tag = fs_sanitize_tag(tag, rules)
            san_seg = fs_sanitize_tag(seg, rules)
            if (san_tag.casefold() != san_seg.casefold()
                    and ascii_fold(san_tag).casefold() == ascii_fold(san_seg).casefold()
                    and tag != seg):
                add_candidate(out, seen, make_candidate(
                    "diacritic", "juror", field, tag, seg, [row.get("path", "")], {field: [row.get("path", "")]},
                    "ASCII-Fold gleich zum Pfadsegment (nach Sanitisierung), roh aber verschiedene Zeichen",
                    {"path_segment": True, "sanitized_tag": san_tag, "sanitized_path": san_seg},
                ))

    # fuzzy / typo
    def fuzzy_ok(a: str, b: str):
        if a == b or a.casefold() == b.casefold():
            return (False, 0.0)
        if ascii_fold(a).casefold() == ascii_fold(b).casefold():
            return (False, 0.0)
        na, nb = alnum_norm(a), alnum_norm(b)
        if na == nb or min(len(na), len(nb)) < fuzzy_min_len:
            return (False, 0.0)
        if abs(len(na) - len(nb)) > fuzzy_max_diff:
            return (False, 0.0)
        ratio = SequenceMatcher(None, na, nb).ratio()
        if ratio >= fuzzy_strict:
            return (True, ratio)
        if ratio >= fuzzy_review:
            return (True, ratio)
        return (False, ratio)

    for field in FUZZY_FIELDS:
        buckets = within_chunk_variants(rows, field)
        if len(buckets) >= 2:
            ordered = sorted(buckets.items(), key=lambda vp: (-len(vp[1]), vp[0]))
            ref, ref_paths = ordered[0]
            for value, paths in ordered[1:]:
                ok, ratio = fuzzy_ok(value, ref)
                if ok:
                    ratio_value = round(ratio, 4)
                    mode = "auto_safe" if ratio >= fuzzy_strict else "juror"
                    rule = "fuzzy" if ratio >= fuzzy_strict else "fuzzy_review"
                    add_candidate(out, seen, make_candidate(
                        rule, mode, field, value, ref, paths, {field: paths},
                        "ähnliche Schreibweise innerhalb des Chunks (Mehrheit als Referenz)",
                        {"ratio": ratio_value, "variant_count": len(paths), "ref_count": len(ref_paths)},
                    ))
    for row in rows:
        artist_folder, album_folder = path_folders(row.get("path", ""))
        for field, seg in (("artist", artist_folder), ("albumartist", artist_folder), ("album", album_folder)):
            if not seg:
                continue
            tag = row.get(field, "")
            san_tag = fs_sanitize_tag(tag, rules)
            san_seg = fs_sanitize_tag(seg, rules)
            ok, ratio = fuzzy_ok(san_tag, san_seg)
            if ok:
                add_candidate(out, seen, make_candidate(
                    "fuzzy" if ratio >= fuzzy_strict else "fuzzy_review",
                    "auto_safe" if ratio >= fuzzy_strict else "juror",
                    field, tag, seg, [row.get("path", "")], {field: [row.get("path", "")]},
                    "ähnliche Schreibweise zwischen Tag-Feld und Pfadsegment (nach Sanitisierung)",
                    {"ratio": round(ratio, 4), "path_segment": True,
                     "sanitized_tag": san_tag, "sanitized_path": san_seg},
                ))

    # title vs filename punctuation/sanitization difference
    for row in rows:
        title = row.get("title", "")
        stem = filename_stem(row.get("path", ""))
        if title and stem and title != stem and alnum_norm(title) == alnum_norm(stem):
            if fs_sanitize_tag(title, rules) == fs_sanitize_tag(stem, rules):
                continue
            add_candidate(out, seen, make_candidate(
                "title_vs_filename", "juror", "title", stem, title,
                [row.get("path", "")], {"title": [row.get("path", "")]},
                "Titel und Dateiname unterscheiden sich nur in Satzzeichen/Sanitisierung",
                {"path": row.get("path", ""), "filename": stem},
            ))

    out.extend(analyze_v3_rules(rows, rules, seen))

    for cand in out:
        cand.pop("paths_by_field", None)
    return out, ignored


def _letter_script(ch: str) -> str | None:
    name = unicodedata.name(ch, "")
    if name.startswith("LATIN"):
        return "LATIN"
    if name.startswith("CYRILLIC"):
        return "CYRILLIC"
    if name.startswith("GREEK"):
        return "GREEK"
    return None


def _replacement(value: str, mapping: dict[str, str]) -> str:
    return "".join(mapping.get(ch, ch) for ch in value)


def _add_v3(extra, seen, rule, mode, field, alt, ref, paths, reason, detail=None,
            alt_count=None, ref_count=None):
    paths = sorted(set(paths))
    cand = make_candidate(rule, mode, field, alt, ref, paths, {field: paths}, reason, detail or {})
    if alt_count is not None:
        cand["alt_count"] = alt_count
    if ref_count is not None:
        cand["ref_count"] = ref_count
    add_candidate(extra, seen, cand)


def analyze_v3_rules(rows: list[dict], rules: dict, seen: dict | None = None) -> list[dict]:
    """Group, convention and Unicode checks; returns additional candidates."""
    extra: list[dict] = []
    if seen is None:
        seen = {}
    if not rows:
        return extra
    unicode_cfg = rules.get("unicode", {})
    unicode_enabled = unicode_cfg.get("enabled", True)
    min_tracks = int(rules.get("thresholds", {}).get("group_min_tracks", 2))
    albums = defaultdict(list)
    for row in rows:
        if row.get("album"):
            albums[row["album"]].append(row)

    for album, rs in albums.items():
        if len(rs) < min_tracks:
            continue
        cnt = Counter(row.get("cover", "") for row in rs)
        if len(cnt) >= 2:
            top, topn = sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0]
            if topn >= min_tracks and topn > len(rs) / 2:
                for val, n in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0])):
                    if val == top:
                        continue
                    paths = [row["path"] for row in rs if row.get("cover", "") == val]
                    _add_v3(extra, seen, "cover_group", "group_check", "cover", val, top, paths,
                            "Cover-Wert weicht von der klaren Album-Mehrheit ab",
                            {"album": album, "counts": dict(cnt), "outlier_count": n, "majority_count": topn},
                            alt_count=n, ref_count=topn)

    for album, rs in albums.items():
        if len(rs) < min_tracks:
            continue
        cnt = Counter(row.get("genre", "") for row in rs)
        if len(cnt) < 2:
            continue
        top, topn = sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        strict = topn >= min_tracks and topn > len(rs) / 2
        for val, n in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0])):
            if val == top:
                continue
            paths = [row["path"] for row in rs if row.get("genre", "") == val]
            if strict:
                _add_v3(extra, seen, "genre_group", "group_check", "genre", val, top, paths,
                        "Genre weicht von der klaren Album-Mehrheit ab",
                        {"album": album, "counts": dict(cnt), "outlier_count": n, "majority_count": topn},
                        alt_count=n, ref_count=topn)
            else:
                _add_v3(extra, seen, "genre_variant", "juror", "genre", val, top, paths,
                        "Genre-Abweichung innerhalb des Albums; keine strikte Mehrheit belegbar",
                        {"album": album, "counts": dict(cnt), "outlier_count": n, "majority_count": topn},
                        alt_count=n, ref_count=topn)

    for album, rs in albums.items():
        by_disc = defaultdict(list)
        for row in rs:
            by_disc[row.get("disc", "")].append(row)
        for disc, drs in by_disc.items():
            tracks = Counter((row.get("track", "") or "").strip() for row in drs)
            for track, n in sorted(tracks.items(), key=lambda kv: (-kv[1], kv[0])):
                if not track or n <= 1:
                    continue
                paths = [row["path"] for row in drs if (row.get("track", "") or "").strip() == track]
                _add_v3(extra, seen, "track_dup", "group_check", "track", track, "eindeutig", paths,
                        "Tracknummer ist innerhalb derselben (Album, Disc)-Gruppe mehrfach vergeben",
                        {"album": album, "disc": disc, "track": track, "count": n},
                        alt_count=n, ref_count=0)

    for album, rs in albums.items():
        if len(rs) < min_tracks:
            continue
        cnt = Counter(row.get("disc", "") for row in rs)
        if len(cnt) > 1 and cnt.get("", 0) > 0 and any(str(val).strip() for val in cnt if val != ""):
            nonempty = sorted(str(val) for val in cnt if str(val).strip())
            ref = nonempty[0] if len(nonempty) == 1 else "/".join(nonempty)
            paths = [row["path"] for row in rs if row.get("disc", "") == ""]
            _add_v3(extra, seen, "disc_group", "group_check", "disc", "", ref, paths,
                    "Disc-Wert fehlt bei einem Teil des Albums (leer vs. gesetzt/inkonsistent)",
                    {"album": album, "disc_counts": dict(cnt)}, alt_count=cnt.get("", 0),
                    ref_count=len(rs) - cnt.get("", 0))

    bad = defaultdict(list)
    for row in rows:
        raw = (row.get("sek", "") or "").strip()
        try:
            num = float(raw)
            is_ok = raw != "" and num > 0 and math.isfinite(num)
        except Exception:
            is_ok = False
        if not is_ok:
            bad[raw].append(row.get("path", ""))
    for raw, paths in sorted(bad.items()):
        _add_v3(extra, seen, "sek_invalid", "group_check", "sek", raw, ">0 numerisch", paths,
                "sek ist leer, nicht numerisch oder <= 0", {"value": raw, "count": len(paths)},
                alt_count=len(paths), ref_count=0)

    for field in ("artist", "title"):
        forms = defaultdict(set)
        for row in rows:
            val = row.get(field, "") or ""
            for match in FEAT_RE.finditer(val):
                forms[match.group(1).lower()].add(row.get("path", ""))
        if len(forms) >= 2:
            ordered = sorted(forms.items(), key=lambda kv: (-len(kv[1]), kv[0]))
            top, top_paths = ordered[0]
            for form, pset in ordered[1:]:
                _add_v3(extra, seen, "feat_convention", "juror", field, form, top, sorted(pset),
                        "unterschiedliche Featuring-Schreibweise innerhalb des Chunks",
                        {"forms": {key: len(val) for key, val in forms.items()}},
                        alt_count=len(pset), ref_count=len(top_paths))

    if unicode_enabled:
        if unicode_cfg.get("flag_atypical_punct", True):
            for field in ("artist", "albumartist", "album", "title", "genre"):
                by_val = defaultdict(set)
                for row in rows:
                    val = row.get(field, "") or ""
                    if any(ch in TYPO_CHARS for ch in val):
                        by_val[val].add(row.get("path", ""))
                for val, pset in sorted(by_val.items()):
                    chars = sorted({ch for ch in val if ch in TYPO_CHARS})
                    detail = {
                        "chars": [f"U+{ord(ch):04X}" for ch in chars],
                        "codepoint_names": [unicodedata.name(ch, "?") for ch in chars],
                        "affected_count": len(pset),
                        "category": "unicode_typography",
                    }
                    _add_v3(extra, seen, "unicode_typography", "juror", field, val,
                            _replacement(val, TYPO_CHARS), sorted(pset),
                            "atypisches typografisches Satz-/Apostrophzeichen im Tag",
                            detail, alt_count=len(pset), ref_count=0)
        if unicode_cfg.get("flag_invisible_control", True):
            for field in ("artist", "albumartist", "album", "title", "genre"):
                by_val = defaultdict(set)
                for row in rows:
                    val = row.get(field, "") or ""
                    if any(ch in INVISIBLE_CHARS for ch in val):
                        by_val[val].add(row.get("path", ""))
                for val, pset in sorted(by_val.items()):
                    chars = sorted({ch for ch in val if ch in INVISIBLE_CHARS})
                    detail = {
                        "chars": [f"U+{ord(ch):04X}" for ch in chars],
                        "codepoint_names": [unicodedata.name(ch, "?") for ch in chars],
                        "affected_count": len(pset),
                        "category": "unicode_invisible",
                    }
                    _add_v3(extra, seen, "unicode_invisible", "juror", field, val,
                            _replacement(val, INVISIBLE_CHARS), sorted(pset),
                            "unsichtbares Steuer-/Zero-Width-/BOM-/NBSP-Zeichen im Tag",
                            detail, alt_count=len(pset), ref_count=0)
        if unicode_cfg.get("flag_mixed_script_word", True):
            for field in ("artist", "albumartist", "album", "title", "genre"):
                by_tok = defaultdict(set)
                for row in rows:
                    val = row.get(field, "") or ""
                    for token in re.findall(r"[^\W\d_]+", val, re.UNICODE):
                        scripts = sorted({_letter_script(ch) for ch in token if _letter_script(ch)})
                        if len(scripts) >= 2:
                            by_tok[(token, tuple(scripts))].add(row.get("path", ""))
                for (token, scripts), pset in sorted(by_tok.items()):
                    detail = {
                        "token": token, "scripts": list(scripts),
                        "affected_count": len(pset), "category": "unicode_mixed_script",
                    }
                    _add_v3(extra, seen, "unicode_mixed_script", "juror", field, token,
                            "single-script", sorted(pset),
                            "Mixed-Script innerhalb eines einzelnen Wortes",
                            detail, alt_count=len(pset), ref_count=0)
    return extra


def row_context(rows: list[dict], paths: list[str], field: str) -> dict:
    first = None
    wanted = set(paths)
    for row in rows:
        if row.get("path") in wanted:
            first = row
            break
    if first is None and rows:
        first = rows[0]
    if first is None:
        return {}
    ctx = {}
    if field != "artist":
        ctx["artist"] = first.get("artist", "")
    if field != "album":
        ctx["album"] = first.get("album", "")
    return ctx


def path_support_for(cand: dict, rows: list[dict], rules: dict) -> str:
    field = cand["field"]
    if field not in ("artist", "albumartist", "album") or not cand.get("paths"):
        return "n/a"
    alt = fs_sanitize_tag(cand["alt"], rules)
    ref = fs_sanitize_tag(cand["ref"], rules)
    alt_hit = ref_hit = False
    for path in cand["paths"]:
        artist_folder, album_folder = path_folders(path)
        seg = artist_folder if field in ("artist", "albumartist") else album_folder
        if not seg:
            continue
        seg = fs_sanitize_tag(seg, rules)
        if seg == alt:
            alt_hit = True
        if seg == ref:
            ref_hit = True
    if alt_hit and ref_hit:
        return "both"
    if alt_hit:
        return "alt"
    if ref_hit:
        return "ref"
    return "neither"


def enrich_candidate(cand: dict, rows: list[dict], rules: dict) -> dict:
    field = cand["field"]
    if "alt_count" not in cand:
        cand["alt_count"] = sum(1 for row in rows if row.get(field) == cand["alt"])
    if "ref_count" not in cand:
        cand["ref_count"] = sum(1 for row in rows if row.get(field) == cand["ref"])
    cand["path_supports"] = path_support_for(cand, rows, rules)
    cand["example_paths"] = sorted(set(cand.get("paths", [])))[:3]
    cand["context"] = row_context(rows, cand.get("paths", []), field)
    return cand


def paths_overlap(a: str, b: str) -> bool:
    a = a.rstrip("/")
    b = b.rstrip("/")
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def injection_match(cand: dict, injection: dict, rules: dict) -> bool:
    if cand.get("field") != injection.get("field"):
        return False
    inj_path = injection.get("path", "")
    if inj_path not in cand.get("paths", []):
        if not any(paths_overlap(p, inj_path) for p in cand.get("paths", [])):
            return False
    alt = injection.get("mutated")
    ref = injection.get("original")
    return ((cand.get("alt") == alt and (cand.get("ref") == ref or norm_ws(cand.get("ref", "")) == norm_ws(ref or "")))
            or (cand.get("alt") == ref and cand.get("ref") == alt))


def card_text(card: dict) -> str:
    ctx = card.get("context") or {}
    ctx_txt = "; ".join(f"{key}={val!r}" for key, val in ctx.items() if val)
    text = (f"[{card.get('rule')}/{card.get('mode')}] {card.get('split', '')} chunk {card.get('chunk_index', '')} "
            f"Feld {card.get('field')}: alt={card.get('alt')!r} (n={card.get('alt_count', 0)}) "
            f"vs ref={card.get('ref')!r} (n={card.get('ref_count', 0)}); "
            f"path_supports={card.get('path_supports', 'n/a')}; Grund: {card.get('reason', '')}; "
            "Pfade: " + "; ".join(card.get("paths", [])))
    if ctx_txt:
        text += f"; Kontext: {ctx_txt}"
    text += '; Frage: Ist alt ein Tagging-Fehler ("fix") oder beabsichtigt/akzeptabel ("keep")?'
    return text
