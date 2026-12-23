"""Rules: your own rules (my_rules.ini) and the text cleanup."""

from __future__ import annotations

import configparser
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from . import config, i18n
from .config import INVISIBLE
from .fileops import atomic_write_text

MAX_CUSTOM_REGEX_LENGTH = 500
MAX_CUSTOM_REGEX_INPUT = 512

#: Marks a rules file that already contains the shipped default rules.
DEFAULT_RULES_MARKER = "# Sortiton default rules: v1"

#: Accepted section spellings per canonical rule group.  The highlighter and
#: the parser both read this table so they can never drift apart.
RULE_SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "artist": ("artist", "artists", "künstler", "kuenstler"),
    "artist_regex": ("artist regex", "artist-regex", "regex",
                     "künstler regex", "kuenstler regex",
                     "künstler-regex", "kuenstler-regex"),
    "genre": ("genre", "genres"),
    "protected": ("protected", "geschützt", "geschuetzt"),
}
SECTION_NAMES = {
    alias: group
    for group, aliases in RULE_SECTION_ALIASES.items()
    for alias in aliases
}


def default_rules_text(lang: str | None = None) -> str:
    """The shipped default rules as active INI entries."""
    return (DEFAULT_RULES_MARKER + "\n"
            + i18n.t_in(lang or i18n.get_language(), "rules.defaults.body").strip())


def rules_template(lang: str | None = None) -> str:
    """Template for my_rules.ini (GUI button and ``rules --template``)."""
    return (i18n.t_in(lang or i18n.get_language(), "rules.template.header").rstrip()
            + "\n\n" + default_rules_text(lang) + "\n")


def _with_default_rules(content: str, lang: str | None = None) -> tuple[str, bool]:
    """Add the default rules to a file that predates them.

    The defaults go first so that an existing rule with the same key keeps its
    own value.  The marker in the default block prevents a second insertion.
    """
    if DEFAULT_RULES_MARKER in content:
        return content, False
    return default_rules_text(lang) + "\n\n" + content.lstrip("\n"), True


def rules_summary() -> str:
    """Short description of the loaded custom rules (empty = none loaded)."""
    custom = _custom_rules()
    parts: list[str] = []
    if custom.artists:
        parts.append(i18n.t_count("rules.summary.artists", len(custom.artists)))
    if custom.regex:
        parts.append(i18n.t_count("rules.summary.regex", len(custom.regex)))
    if custom.genres:
        parts.append(i18n.t_count("rules.summary.genre", len(custom.genres)))
    if custom.protected:
        parts.append(i18n.t_count("rules.summary.protected", len(custom.protected)))
    return ", ".join(parts)


def rules_status() -> dict:
    """Counts of the active rules, from the last :func:`load_custom_rules` call."""
    custom = _custom_rules()
    return {
        "artist": len(custom.artists),
        "regex": len(custom.regex),
        "genre": len(custom.genres),
        "protected": len(custom.protected),
        "custom_total": (len(custom.artists) + len(custom.regex)
                         + len(custom.genres) + len(custom.protected)),
    }


@dataclass(frozen=True)
class CustomRules:
    """One parsed my_rules.ini - immutable so workers can share it safely."""
    artists: list[tuple[re.Pattern, str]]
    regex: list[tuple[re.Pattern, str]]
    genres: dict[str, str]
    protected: list[tuple[re.Pattern, str]]


_EMPTY_RULES = CustomRules([], [], {}, [])
_CUSTOM = _EMPTY_RULES
_custom_lock = threading.Lock()


def _custom_rules() -> CustomRules:
    """The active rule set as one consistent snapshot."""
    with _custom_lock:
        return _CUSTOM


def snapshot() -> CustomRules:
    """One rule set for a whole run (the GUI may reload rules mid-run)."""
    return _custom_rules()


def _set_custom_rules(rules: CustomRules) -> None:
    """Atomically replace the active rule set (readers see old or new, never partial)."""
    global _CUSTOM  # pylint: disable=global-statement
    with _custom_lock:
        _CUSTOM = rules


#: Characters that turn the preceding atom into a repetition.
_QUANTIFIER_CHARS = frozenset("*+?{")

#: Group prefixes that only change how a group is matched, not what it is.
_GROUP_PREFIXES = ("?:", "?=", "?!", "?<=", "?<!", "?P<", "?>", "?P=")

#: Escapes that stand for a character class instead of a literal character.
_CLASS_ESCAPES = frozenset("dDwWsSbBAZz0123456789")


def _parse_regex(pattern: str) -> list[list[tuple]]:
    """Split a pattern into ``(kind, value)`` nodes; raises ``ValueError``.

    The pattern is tokenised here instead of through ``re``'s private parse
    tree, so the safety check keeps working when CPython reshuffles
    ``re._parser``.
    """
    pos = 0
    length = len(pattern)

    def parse_atom() -> tuple:
        nonlocal pos
        char = pattern[pos]
        if char == "\\":
            if pos + 1 >= length:
                raise ValueError("trailing backslash")
            escaped = pattern[pos + 1]
            pos += 2
            literal = "" if escaped in _CLASS_ESCAPES else escaped
            return ("atom", literal)
        if char == "[":
            pos += 1
            if pos < length and pattern[pos] == "^":
                pos += 1
            if pos < length and pattern[pos] == "]":
                pos += 1
            while pos < length and pattern[pos] != "]":
                pos += 2 if pattern[pos] == "\\" else 1
            if pos >= length:
                raise ValueError("unterminated character class")
            pos += 1
            return ("atom", "")
        if char == "(":
            pos += 1
            for prefix in _GROUP_PREFIXES:
                if pattern.startswith(prefix, pos):
                    pos += len(prefix)
                    if prefix == "?P<":
                        end = pattern.find(">", pos)
                        if end < 0:
                            raise ValueError("unterminated group name")
                        pos = end + 1
                    break
            alternatives = parse_alternatives(")")
            if pos >= length:
                raise ValueError("unterminated group")
            pos += 1
            return ("group", alternatives)
        pos += 1
        return ("atom", char)

    def parse_quantifier(atom: tuple) -> tuple:
        nonlocal pos
        if pos >= length or pattern[pos] not in _QUANTIFIER_CHARS:
            return atom
        if pattern[pos] == "{":
            end = pattern.find("}", pos)
            if end < 0 or not re.fullmatch(r"\d*(,\d*)?", pattern[pos + 1:end]):
                return atom
            pos = end + 1
        else:
            pos += 1
        if pos < length and pattern[pos] in "?+":
            pos += 1
        return ("repeat", atom)

    def parse_alternatives(stop: str) -> list[list[tuple]]:
        nonlocal pos
        alternatives: list[list[tuple]] = [[]]
        while pos < length and pattern[pos] not in stop:
            if pattern[pos] == "|":
                pos += 1
                alternatives.append([])
                continue
            alternatives[-1].append(parse_quantifier(parse_atom()))
        return alternatives

    alternatives = parse_alternatives("")
    if pos < length:
        raise ValueError("unbalanced pattern")
    return alternatives


def _contains_repeat(node: tuple) -> bool:
    """True when the node repeats anywhere inside itself."""
    if node[0] == "repeat":
        return True
    if node[0] == "group":
        return any(_contains_repeat(child) for sequence in node[1] for child in sequence)
    return False


def _literal_prefix(sequence: list[tuple]) -> str:
    """Literal text a sequence starts with; empty when it starts with a class."""
    text = []
    for node in sequence:
        if node[0] != "atom" or not node[1]:
            break
        text.append(node[1])
    return "".join(text)


def _overlapping(node: tuple) -> bool:
    """True when a group's alternatives share a literal prefix."""
    if node[0] != "group":
        return False
    prefixes = [_literal_prefix(sequence) for sequence in node[1]]
    for index, first in enumerate(prefixes):
        for second in prefixes[index + 1:]:
            if not first or not second:
                continue
            if first.startswith(second) or second.startswith(first):
                return True
    return False


def _risky(alternatives: list[list[tuple]]) -> bool:
    for sequence in alternatives:
        for node in sequence:
            if node[0] == "repeat" and (_contains_repeat(node[1])
                                        or _overlapping(node[1])):
                return True
            if node[0] == "group" and _risky(node[1]):
                return True
    return False


def _regex_risk(pattern: str) -> bool:
    """Reject the classic catastrophic-backtracking shapes.

    Rejected are a quantifier around something that already repeats
    (``(a+)+``) and a quantifier around alternatives that share a prefix
    (``(a|ab)+``).  A plain alternation such as ``(feat\\.|ft\\.)+`` is
    unambiguous and stays allowed.
    """
    try:
        return _risky(_parse_regex(pattern))
    except ValueError:
        return False


def _artist_key_pattern(key: str) -> re.Pattern:
    """Compile an ``[Artist]`` key; ``|`` and ``;`` both separate values.

    The tag reader joins multiple artists with ``"; "`` while the export shows
    them with ``" | "``.  A rule copied from a TSV therefore has to match both
    spellings.  ``[Artist Regex]`` is deliberately left alone: there ``|`` is
    the regular-expression alternation.
    """
    parts = [part.strip() for part in re.split(r"[|;]", key) if part.strip()]
    if not parts:
        return re.compile(r"(?!)")
    if len(parts) == 1:
        return re.compile(re.escape(parts[0]), re.IGNORECASE)
    return re.compile(r"\s*[;|]\s*".join(re.escape(part) for part in parts),
                      re.IGNORECASE)


def _sub_artist_rule(pattern: re.Pattern, replacement: str, value: str) -> str:
    """Apply one ``[Artist]`` rule without letting the value grow forever.

    Substring replacement is intended and documented in the prompt: ``Rock =
    Stone`` turns ``Rockstar`` into ``Stonestar``; use ``[Artist Regex]`` when
    only the whole name may match.  One shape defeats that: a replacement that
    still matches its own key, such as ``FAKE TYPE = FAKE TYPE.``.  The pattern
    matches the head of ``FAKE TYPE..``, replaces it and leaves the trailing dot
    behind, so every run appends another dot.

    Such a rule has no fixed point as a substring rule, because every result
    still matches and grows again.  The part that the rule appends is therefore
    treated as repetition: ``FAKE TYPE`` becomes ``FAKE TYPE.``, the already
    damaged ``FAKE TYPE..`` collapses back to ``FAKE TYPE.``, and further runs
    change nothing.
    """
    match = pattern.search(replacement)
    if match is None:
        return pattern.sub(lambda _inner: replacement, value)
    appended = replacement[match.end():]
    if not appended:
        return pattern.sub(lambda _inner: replacement, value, count=1)
    text = value
    if text.casefold().startswith(replacement.casefold()):
        rest = text[len(replacement):]
        repeat = set(appended)
        while rest and rest[0] in repeat:
            rest = rest[1:]
        if rest == "" or rest[0] in " \t;|/":
            return replacement + rest
        return value
    head = pattern.match(text)
    if head is not None and head.end() > 0:
        rest = text[head.end():]
        if rest == "" or rest[0] in " \t;|/":
            return replacement + rest
    return value


def _artist_key_form(key: str) -> str:
    """Comparison form of an artist/protected key, independent of the separator."""
    parts = [part.strip() for part in re.split(r"[|;]", key) if part.strip()]
    return "; ".join(parts).casefold()


def parse_custom_rules(text: str,
                       file_name: str | None = None) -> tuple[CustomRules, list[str]]:
    """Parse the content of a my_rules.ini - without touching the file system."""
    if file_name is None:
        file_name = config.current_paths().rules_file.name
    artists: list[tuple[re.Pattern, str]] = []
    artist_regex: list[tuple[re.Pattern, str]] = []
    genres: dict[str, str] = {}
    protected_rules: list[tuple[re.Pattern, str]] = []
    artist_keys: list[str] = []
    protected_keys: list[str] = []
    warnings: list[str] = []

    content = "\n".join(line.lstrip() for line in text.splitlines())

    parser = configparser.ConfigParser(allow_no_value=True, interpolation=None,
                                       strict=False, delimiters=("=",))
    parser.optionxform = lambda optionstr: optionstr
    try:
        parser.read_string(content)
    except configparser.Error as error:
        warnings.append(i18n.t("rules.warn.invalid", file=file_name, error=error))
        return CustomRules(artists, artist_regex, genres, protected_rules), warnings

    def section(group: str) -> configparser.SectionProxy | None:
        aliases = RULE_SECTION_ALIASES[group]
        for present in parser.sections():
            if present.strip().lower() in aliases:
                return parser[present]
        return None

    simple = section("artist")
    if simple is not None:
        for old, new in simple.items():
            old = old.strip()
            if not old:
                continue
            if new is None:
                warnings.append(i18n.t("rules.warn.artist_no_equals", rule=old))
                continue
            if "|" in old:
                warnings.append(i18n.t("rules.warn.pipe_separator", rule=old))
            artist_keys.append(old)
            artists.append((_artist_key_pattern(old), new))

    regex = section("artist_regex")
    if regex is not None:
        for pattern, new in regex.items():
            pattern = pattern.strip()
            if not pattern:
                continue
            if new is None:
                warnings.append(i18n.t("rules.warn.regex_no_equals", rule=pattern))
                continue
            if len(pattern) > MAX_CUSTOM_REGEX_LENGTH:
                warnings.append(i18n.t("rules.warn.regex_too_long", rule=pattern))
                continue
            if _regex_risk(pattern):
                warnings.append(i18n.t("rules.warn.regex_unsafe", rule=pattern))
                continue
            try:
                checker = re.compile(pattern)
                checker.sub(new, "")
            except re.error as error:
                warnings.append(i18n.t("rules.warn.regex_invalid", rule=pattern, error=error))
                continue
            artist_regex.append((checker, new))

    genre = section("genre")
    if genre is not None:
        for old, new in genre.items():
            old = old.strip().lower()
            if not old:
                continue
            if new is None:
                warnings.append(i18n.t("rules.warn.genre_no_equals", rule=old))
                continue
            genres[old] = new

    protected = section("protected")
    if protected is not None:
        for word, wanted in protected.items():
            word = word.strip()
            if not word:
                continue
            protected_keys.append(word)
            protected_rules.append(
                (re.compile(re.escape(word), re.IGNORECASE),
                 str(wanted).strip() if wanted else ""))

    protected_forms = {_artist_key_form(key) for key in protected_keys}
    for key in artist_keys:
        if _artist_key_form(key) in protected_forms:
            warnings.append(i18n.t("rules.warn.protected_conflict", rule=key))

    return CustomRules(artists, artist_regex, genres, protected_rules), warnings


def active_rules_text(path: Path | None = None, lang: str | None = None) -> str:
    """The active rules as INI text, for the export prompt.

    Every rule lives in the user's file - there are no hidden built-in rules.
    A missing file yields the shipped defaults, because the next load creates
    the file with them.  An unreadable file yields an empty string.
    """
    file = Path(path) if path is not None else config.current_paths().rules_file
    try:
        content = file.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return default_rules_text(lang)
    except (OSError, UnicodeDecodeError):
        return ""
    content, _migrated = _with_default_rules(content, lang)
    return content.strip()


def load_custom_rules(path: Path | None = None) -> list[str]:
    """Read the rules file, adding the defaults on first use, and load it."""
    file = Path(path) if path is not None else config.current_paths().rules_file
    warnings: list[str] = []
    try:
        content = file.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        content = rules_template()
        try:
            atomic_write_text(file, content)
        except OSError as error:
            warnings.append(i18n.t("rules.warn.write", file=file.name, error=error))
    except (OSError, UnicodeDecodeError) as error:
        _set_custom_rules(_EMPTY_RULES)
        return [i18n.t("rules.warn.read", file=file.name, error=error)]

    content, migrated = _with_default_rules(content)
    if migrated:
        try:
            atomic_write_text(file, content)
        except OSError as error:
            warnings.append(i18n.t("rules.warn.write", file=file.name, error=error))

    parsed, parse_warnings = parse_custom_rules(content, file.name)
    _set_custom_rules(parsed)
    return warnings + parse_warnings


def _mask_protected(text: str,
                    custom: CustomRules | None = None) -> tuple[str, dict[str, str]]:
    """Swap protected names for placeholders and return the restore table."""
    custom = custom or _custom_rules()
    table: dict[str, str] = {}
    for index, (pattern, wanted) in enumerate(custom.protected):
        counter = 0

        def replace(m: re.Match, index: int = index, wanted: str = wanted) -> str:
            nonlocal counter
            placeholder = f"\uE000{index}.{counter}\uE001"
            counter += 1
            table[placeholder] = wanted or m.group(0)
            return placeholder

        text = pattern.sub(replace, text)
    return text, table


CV_REGEX = re.compile(r"([^();,&/、＆；，\s][^();,&/、＆；，]*?)\(([^)]+)\)")


def clean_text_field(value: str) -> str:
    """Tidy one field: no invisible characters, no double spaces."""
    if not value:
        return value or ""
    value = INVISIBLE.sub("", value)
    value = re.sub(r"  +", " ", value)
    return value.strip()


def strip_cv_notation(value: str) -> str:
    """Resolve bracket notation, e.g. "Character (CV: Actor)" -> "Actor"."""
    if not value:
        return value

    def replacement(m: re.Match) -> str:
        outside = m.group(1).strip()
        inside = m.group(2).strip()

        match = re.match(r"^(?i:CV[_.:：]?)\s*(.*)$", inside)
        if match:
            return match.group(1).strip()

        match = re.match(r"^(?i:featuring|feat\.?|ft\.?)(?=\s|$)\s*(.*)$", inside)
        if match:
            return f"{outside}; {match.group(1).strip()}"

        if re.search(r"\d+$", inside):
            return f"{outside}; {inside}"

        return inside

    return CV_REGEX.sub(replacement, value)


def clean_artist(value: str, custom: CustomRules | None = None) -> str:
    """Artist / album artist cleanup (idempotent)."""
    if not value:
        return value or ""

    custom = custom or _custom_rules()
    new = strip_cv_notation(value)

    new, protect_table = _mask_protected(new, custom)

    new = re.sub(r"[\u200B-\u200F\u202A-\u202E\u2066-\u2069\uFEFF]", "", new)

    new = new.replace("\uFF06", "&")
    new = new.replace("\uFF1B", ";")
    new = new.replace("\uFF0C", ",")
    new = new.replace("\u3001", "; ")

    if not re.match(r"^[A-Za-z0-9\u3040-\u30FF]{1,3}(·|・)[A-Za-z0-9\u3040-\u30FF]", new):
        new = new.replace("\u30FB", "; ")

    for pattern, replacement in custom.artists:
        new = _sub_artist_rule(pattern, replacement, new)
    if len(new) <= MAX_CUSTOM_REGEX_INPUT:
        for pattern, replacement in custom.regex:
            new = pattern.sub(replacement, new)

    new = re.sub(r"\s*/\s*", "; ", new)
    new = re.sub(r"\s+&\s+", "; ", new)
    new = re.sub(r"\s+[xX×]\s+", "; ", new)
    new = re.sub(r"\s*,\s*", "; ", new)
    new = re.sub(r"(?i)\s+(feat\.?|ft\.?|featuring|meets)\s+", "; ", new)

    if ";" in new:
        parts: list[str] = []
        seen: set[str] = set()
        for part in new.split(";"):
            part = part.strip()
            key = part.casefold()
            if part and key not in seen:
                seen.add(key)
                parts.append(part)
        new = "; ".join(parts)

    for placeholder, original in protect_table.items():
        new = new.replace(placeholder, original)

    new = re.sub(r"\s*;\s*", "; ", new)
    new = re.sub(r"  +", " ", new)
    new = new.strip()

    return new


def clean_genre(value: str, custom: CustomRules | None = None) -> str:
    """Genre cleanup: normalise spellings, never split at "-"."""
    if not value:
        return value or ""

    new = clean_text_field(value)
    custom = custom or _custom_rules()

    parts: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[;,，、|]\s*", new):
        part = part.strip()
        if not part:
            continue
        key = part.lower()
        if key in custom.genres:
            part = custom.genres[key]
            if not part:
                continue
        folded = part.casefold()
        if folded not in seen:
            seen.add(folded)
            parts.append(part)

    return "; ".join(parts)
