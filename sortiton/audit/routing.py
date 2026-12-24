"""Policy and allowlist routing: deterministic prefilter -> review queue."""

from __future__ import annotations

import re

_RULE_P_FIX = {
    "spacing": 0.99,
    "multi_artist_separator": 0.95,
    "cover_group": 0.90,
    "track_dup": 0.90,
    "disc_group": 0.85,
    "sek_invalid": 0.95,
    "genre_group": 0.80,
    "fuzzy": 0.50,
    "fuzzy_review": 0.50,
    "case": 0.60,
    "diacritic": 0.60,
    "feat_convention": 0.55,
    "genre_variant": 0.50,
    "title_vs_filename": 0.50,
    "unicode_typography": 0.60,
    "unicode_invisible": 0.60,
    "unicode_mixed_script": 0.55,
    "unicode_atypical": 0.60,
}


def _list_match(value: str, values: list) -> bool:
    value_cf = str(value).casefold()
    for allowed in values:
        if isinstance(allowed, dict):
            if str(allowed.get("value", "")).casefold() == value_cf:
                return True
        elif str(allowed).casefold() == value_cf:
            return True
    return False


def _codepoints(value: str) -> set[str]:
    return {f"U+{ord(ch):04X}" for ch in value}


def _norm_cp(value) -> str:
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


def is_allowlisted(candidate: dict, allowlist: dict) -> bool:
    field = candidate.get("field", "")
    alt = str(candidate.get("alt", ""))
    ref = str(candidate.get("ref", ""))
    rule = candidate.get("rule", "")
    artists = allowlist.get("artists", {}).get("allow", [])
    if field in ("artist", "albumartist") and (_list_match(alt, artists) or _list_match(ref, artists)):
        return True
    values = allowlist.get("values", {})
    if field in values and (_list_match(alt, values[field]) or _list_match(ref, values[field])):
        return True
    pairs = allowlist.get("pairs", {}).get("allow", [])
    for pair in pairs:
        if not isinstance(pair, dict):
            continue
        if (pair.get("field", field) == field
                and str(pair.get("alt", "")).casefold() == alt.casefold()
                and str(pair.get("ref", "")).casefold() == ref.casefold()):
            return True
    albums = allowlist.get("albums", {}).get("allow", [])
    album = (candidate.get("context") or {}).get("album", "")
    if field == "album" and (_list_match(alt, albums) or _list_match(ref, albums)):
        return True
    if album and _list_match(album, albums):
        return True
    genres = allowlist.get("genres", {}).get("allowed_variants", [])
    if field == "genre" and (_list_match(alt, genres) or _list_match(ref, genres)):
        return True
    if rule.startswith("unicode"):
        uni = allowlist.get("unicode", {})
        allowed = {_norm_cp(x) for x in uni.get("allowed_codepoints", [])}
        in_val = {_norm_cp(x) for x in uni.get("allowed_in_value", [])}
        in_art = {_norm_cp(x) for x in uni.get("allowed_in_artist", [])}
        detail_chars = (candidate.get("reason_detail") or {}).get("chars") or []
        chars = {_norm_cp(x) for x in detail_chars} if detail_chars else _codepoints(alt)
        if chars and chars.issubset(allowed):
            return True
        if chars and chars.issubset(in_val):
            return True
        if field in ("artist", "albumartist") and chars and chars.issubset(in_art):
            return True
    return False


def _p_fix(candidate: dict, rules: dict) -> float:
    rule = candidate.get("rule", "")
    mode = candidate.get("mode", "")
    if rule == "spacing" and mode != "auto_safe":
        base = 0.50
    elif rule == "fuzzy_review":
        base = 0.50
    else:
        base = _RULE_P_FIX.get(rule, 0.50)
    detail = candidate.get("reason_detail") or {}
    ratio = detail.get("ratio")
    if rule in ("fuzzy", "fuzzy_review") and isinstance(ratio, (int, float)):
        # Keep the deterministic probability informative, but stay in review.
        base = min(0.84, max(0.50, float(ratio)))
    return round(base, 4)


def route_candidate(candidate: dict, rules: dict, allowlist: dict) -> dict:
    """Return route metadata without mutating the candidate."""
    routing = rules.get("routing", {})
    if is_allowlisted(candidate, allowlist):
        return {"zone": "allowlisted", "p_fix": _p_fix(candidate, rules),
                "force_review": False, "allowlisted": True}
    p_fix = _p_fix(candidate, rules)
    rule = candidate.get("rule", "")
    mode = candidate.get("mode", "")
    force_rules = set(routing.get("force_review_rules", []))
    force = rule in force_rules or mode == "juror" or bool(candidate.get("force_review"))
    if routing.get("force_review_on_tie", True):
        alt_count = candidate.get("alt_count", 0)
        ref_count = candidate.get("ref_count", 0)
        if alt_count and ref_count and alt_count == ref_count:
            force = True
    if rule == "multi_artist_separator":
        review_fields = set(routing.get("multi_artist_separator_review_fields", ["album"]))
        if candidate.get("field", "") in review_fields:
            force = True
    if rule == "cover_group":
        ref_value = str(candidate.get("ref", ""))
        protect_refs = {str(v) for v in routing.get("cover_group_protect_refs", ["n"])}
        if ref_value in protect_refs:
            force = True
        alt_count = int(candidate.get("alt_count", 0) or 0)
        ref_count = int(candidate.get("ref_count", 0) or 0)
        total = alt_count + ref_count
        threshold = float(routing.get("cover_group_review_alt_share_above", 0.2))
        if total > 0 and alt_count / total > threshold:
            force = True
    if routing.get("force_review_on_path_conflict", True) and candidate.get("path_supports") == "alt":
        force = True
    auto_min = float(routing.get("auto_suggest_p_fix_min", 0.85))
    review_min = float(routing.get("review_p_fix_min", 0.25))
    if p_fix < review_min:
        zone = "ignored"
    elif force:
        zone = "review"
    elif p_fix >= auto_min:
        zone = "auto_suggest"
    else:
        zone = "review"
    return {"zone": zone, "p_fix": p_fix, "force_review": force, "allowlisted": False}


def finalize_with_juror(route: dict, candidate: dict, juror_result: dict | None) -> dict:
    if not juror_result:
        return route
    p_fix = juror_result.get("p_fix")
    if isinstance(p_fix, (int, float)):
        route = dict(route)
        route["p_fix"] = round(float(p_fix), 4)
        # Juror output never turns a human-reviewed candidate into auto-fix.
        if route.get("zone") == "auto_suggest" and juror_result.get("decision") == "uncertain":
            route["zone"] = "review"
            route["force_review"] = True
    if juror_result.get("decision") in ("uncertain", "keep", "review"):
        route = dict(route)
        if route.get("zone") != "allowlisted":
            route["zone"] = "review"
            route["force_review"] = True
    return route
