"""Configuration for the audit pipeline: rules, thresholds, and allowlist.

Only the standard library is used (``tomllib`` is available on Python 3.12+).
User supplied TOML is merged over the defaults in ``config/`` and then
validated, so a typo fails early instead of silently changing a policy.
"""

from __future__ import annotations

import copy
import tomllib
from pathlib import Path
from typing import Any

_REPO_CONFIG = Path(__file__).resolve().parents[2] / "config"

DEFAULT_RULES_PATH = _REPO_CONFIG / "audit_rules.default.toml"
DEFAULT_ALLOWLIST_PATH = _REPO_CONFIG / "audit_allowlist.default.toml"

_DEFAULT_RULES: dict[str, Any] = {
    "meta": {"schema_version": 1},
    "fs_sanitization": {
        "enabled": True,
        "unicode_norm": "NFC",
        "replace_map": {
            "/": "_", ":": "_", "*": "_", "?": "_", '"': "_",
            "<": "_", ">": "_", "\\": "_",
        },
        "multi_value_separators": [";", "|"],
        "canonical_separator": "; ",
        "preserve_spaces": True,
        "ignore_sanitized_diffs": True,
    },
    "conventions": {
        "multi_artist_separator": "; ",
        "feat_style": "feat.",
        "genre_case": "lower",
        "canonical_genres": {},
    },
    "thresholds": {
        "fuzzy_min_len": 5,
        "fuzzy_max_len_diff": 2,
        "fuzzy_strict_ratio": 0.90,
        "fuzzy_review_ratio": 0.80,
        "group_min_tracks": 2,
    },
    "unicode": {
        "enabled": True,
        "dedupe_by": ["field", "codepoint", "value"],
        "flag_invisible_control": True,
        "flag_mixed_script_word": True,
        "flag_atypical_punct": True,
        "force_review_typography": True,
        "max_cards_per_char_per_run": 20,
    },
    "routing": {
        "auto_suggest_p_fix_min": 0.85,
        "review_p_fix_min": 0.25,
        "force_review_rules": [
            "unicode_atypical", "unicode_typography", "unicode_invisible",
            "unicode_mixed_script", "fuzzy_review", "title_vs_filename",
            "genre_variant",
        ],
        "force_review_on_tie": True,
        "force_review_on_path_conflict": True,
        "multi_artist_separator_review_fields": ["album"],
        "cover_group_protect_refs": ["n"],
        "cover_group_review_alt_share_above": 0.2,
    },
    "juror": {
        "enabled": False,
        "endpoint": "",
        "base_url": "",
        "model": "juror",
        "api_key_env": "SORTITON_AUDIT_API_KEY",
        "timeout_s": 15,
        "max_retries": 0,
        "reasoning": False,
        "enable_thinking": False,
        "send_reasoning_params": True,
        "temperature": 0.0,
        "top_k": 1,
        "max_tokens": 128,
        "use_forced_prefix_logprobs": True,
        "on_error": "review_keep",
    },
}

_DEFAULT_ALLOWLIST: dict[str, Any] = {
    "artists": {"allow": []},
    "values": {
        "artist": [], "albumartist": [], "album": [],
        "title": [], "genre": [],
    },
    "unicode": {
        "allowed_codepoints": [],
        "allowed_in_value": [],
        "allowed_in_artist": [],
    },
    "pairs": {"allow": []},
    "albums": {"allow": []},
    "genres": {"allowed_variants": []},
}

_RULE_SECTIONS = ("meta", "fs_sanitization", "conventions", "thresholds",
                  "unicode", "routing", "juror")
_ALLOW_SECTIONS = ("artists", "values", "unicode", "pairs", "albums", "genres")


def _deep_merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _read_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _default_paths() -> tuple[Path, Path]:
    return DEFAULT_RULES_PATH, DEFAULT_ALLOWLIST_PATH


def _validate_rules(rules: dict[str, Any]) -> None:
    for section in _RULE_SECTIONS:
        if not isinstance(rules.get(section), dict):
            raise ValueError(f"Regeldatei: Abschnitt [{section}] fehlt oder ist keine Tabelle")
    if not isinstance(rules["meta"].get("schema_version"), int):
        raise ValueError("Regeldatei: meta.schema_version muss eine Ganzzahl sein")
    fs = rules["fs_sanitization"]
    if fs.get("unicode_norm") not in ("NFC", "NFD", "NFKC", "NFKD"):
        raise ValueError("Regeldatei: fs_sanitization.unicode_norm ist ungültig")
    if not isinstance(fs.get("replace_map"), dict):
        raise ValueError("Regeldatei: fs_sanitization.replace_map muss eine Tabelle sein")
    for key, value in fs["replace_map"].items():
        if not isinstance(key, str) or not isinstance(value, str) or len(key) != 1:
            raise ValueError("Regeldatei: replace_map erwartet Einzelzeichen -> String")
    for key, lo, hi in (
        ("fuzzy_strict_ratio", 0.0, 1.0), ("fuzzy_review_ratio", 0.0, 1.0),
    ):
        value = rules["thresholds"].get(key)
        if not isinstance(value, (int, float)) or not lo <= float(value) <= hi:
            raise ValueError(f"Regeldatei: thresholds.{key} muss zwischen 0 und 1 liegen")
    if float(rules["thresholds"]["fuzzy_review_ratio"]) > float(rules["thresholds"]["fuzzy_strict_ratio"]):
        raise ValueError("Regeldatei: fuzzy_review_ratio darf fuzzy_strict_ratio nicht übersteigen")
    for key in ("auto_suggest_p_fix_min", "review_p_fix_min"):
        value = rules["routing"].get(key)
        if not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
            raise ValueError(f"Regeldatei: routing.{key} muss zwischen 0 und 1 liegen")
    if float(rules["routing"]["review_p_fix_min"]) > float(rules["routing"]["auto_suggest_p_fix_min"]):
        raise ValueError("Regeldatei: review_p_fix_min darf auto_suggest_p_fix_min nicht übersteigen")
    if not isinstance(rules["routing"].get("force_review_rules"), list):
        raise ValueError("Regeldatei: routing.force_review_rules muss eine Liste sein")
    if not isinstance(rules["routing"].get("multi_artist_separator_review_fields"), list):
        raise ValueError("Regeldatei: routing.multi_artist_separator_review_fields muss eine Liste sein")
    if not isinstance(rules["routing"].get("cover_group_protect_refs"), list):
        raise ValueError("Regeldatei: routing.cover_group_protect_refs muss eine Liste sein")
    share = rules["routing"].get("cover_group_review_alt_share_above")
    if not isinstance(share, (int, float)) or not 0.0 <= float(share) <= 1.0:
        raise ValueError("Regeldatei: routing.cover_group_review_alt_share_above muss zwischen 0 und 1 liegen")
    if not isinstance(rules["unicode"].get("max_cards_per_char_per_run"), int) or rules["unicode"]["max_cards_per_char_per_run"] < 0:
        raise ValueError("Regeldatei: unicode.max_cards_per_char_per_run muss >= 0 sein")
    juror = rules["juror"]
    for key in ("endpoint", "base_url", "model", "api_key_env"):
        if not isinstance(juror.get(key), str):
            raise ValueError(f"Regeldatei: juror.{key} muss Text sein")
    timeout = juror.get("timeout_s")
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError("Regeldatei: juror.timeout_s muss > 0 sein")
    retries = juror.get("max_retries")
    if not isinstance(retries, int) or retries < 0:
        raise ValueError("Regeldatei: juror.max_retries muss >= 0 sein")
    for key in ("use_forced_prefix_logprobs", "send_reasoning_params"):
        if not isinstance(juror.get(key), bool):
            raise ValueError(f"Regeldatei: juror.{key} muss bool sein")


def _validate_allowlist(allow: dict[str, Any]) -> None:
    for section in _ALLOW_SECTIONS:
        if not isinstance(allow.get(section), dict):
            raise ValueError(f"Allowlist: Abschnitt [{section}] fehlt oder ist keine Tabelle")
    if not isinstance(allow["artists"].get("allow"), list):
        raise ValueError("Allowlist: artists.allow muss eine Liste sein")
    for field in ("artist", "albumartist", "album", "title", "genre"):
        if not isinstance(allow["values"].get(field), list):
            raise ValueError(f"Allowlist: values.{field} muss eine Liste sein")
    for key in ("allowed_codepoints", "allowed_in_value", "allowed_in_artist"):
        if not isinstance(allow["unicode"].get(key), list):
            raise ValueError(f"Allowlist: unicode.{key} muss eine Liste sein")
    if not isinstance(allow["pairs"].get("allow"), list):
        raise ValueError("Allowlist: pairs.allow muss eine Liste sein")
    if not isinstance(allow["albums"].get("allow"), list):
        raise ValueError("Allowlist: albums.allow muss eine Liste sein")
    if not isinstance(allow["genres"].get("allowed_variants"), list):
        raise ValueError("Allowlist: genres.allowed_variants muss eine Liste sein")


def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    base_path, _ = _default_paths()
    rules = copy.deepcopy(_DEFAULT_RULES)
    if base_path.exists():
        rules = _deep_merge(rules, _read_toml(base_path))
    if path is not None:
        user_path = Path(path)
        if not user_path.exists():
            raise FileNotFoundError(f"Regeldatei nicht gefunden: {user_path}")
        rules = _deep_merge(rules, _read_toml(user_path))
    _validate_rules(rules)
    return rules


def load_allowlist(path: str | Path | None = None) -> dict[str, Any]:
    _, base_path = _default_paths()
    allow = copy.deepcopy(_DEFAULT_ALLOWLIST)
    if base_path.exists():
        allow = _deep_merge(allow, _read_toml(base_path))
    if path is not None:
        user_path = Path(path)
        if not user_path.exists():
            raise FileNotFoundError(f"Allowlist nicht gefunden: {user_path}")
        allow = _deep_merge(allow, _read_toml(user_path))
    _validate_allowlist(allow)
    return allow
