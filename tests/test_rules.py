"""Cleaning rules and the custom-rule file."""

from __future__ import annotations

from _support import (
    Path,
    check,
    rules,
    tempfile,
)


def test_rules() -> None:
    rules.load_custom_rules()
    check("genre keeps J-Pop", rules.clean_genre("Jpop") == "J-Pop")
    check("genre splits at comma", rules.clean_genre("Rock,Pop") == "Rock; Pop")
    check("artist splits at &", rules.clean_artist("Sample Band & Guest") == "Sample Band; Guest")
    check("artist feat", rules.clean_artist("Sample Band feat. Guest") == "Sample Band; Guest")
    check("artist idempotent",
          rules.clean_artist(rules.clean_artist("Sample Band & Guest")) == "Sample Band; Guest")
    check("the default rules are active",
          "jpop = J-Pop" in rules.default_rules_text()
          and "nu{16,} = nunununununununu" in rules.default_rules_text())
    check("template contains all sections",
          all(section in rules.rules_template()
              for section in ("[Artist]", "[Artist Regex]", "[Genre]", "[Protected]")))


def test_custom_rules() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "my_rules.ini"
        path.write_text(
            "[Artist]\n"
            "DJ Example = Example DJ\n"
            "\n"
            "[Artist Regex]\n"
            "(?i)\\bexample\\s+group\\b = Example Group\n"
            "\n"
            "[Genre]\n"
            "junkgenre = \n"
            "\n"
            "[Protected]\n"
            "Demo & Co\n"
            "Foo/Bar = Foo / Bar\n",
            encoding="utf-8")

        warnings = rules.load_custom_rules(path)
        check("no warnings", not warnings, str(warnings))
        check("simple replacement", rules.clean_artist("dj example") == "Example DJ")
        check("regex replacement", rules.clean_artist("example  group") == "Example Group")
        check("protected is not split", rules.clean_artist("Demo & Co") == "Demo & Co")
        check("protected spelling", rules.clean_artist("Foo/Bar") == "Foo / Bar")
        check("empty genre deletes", rules.clean_genre("junkgenre") == "")
        snapshot = rules._custom_rules()
        defaults, _default_warnings = rules.parse_custom_rules(rules.default_rules_text())
        check("load swaps one consistent snapshot",
              len(snapshot.artists) == len(defaults.artists) + 1
              and len(snapshot.regex) == len(defaults.regex) + 1
              and snapshot.genres.get("junkgenre") == ""
              and snapshot.genres.get("jpop") == "J-Pop"
              and len(snapshot.protected) == 2,
              str((len(snapshot.artists), len(snapshot.regex), snapshot.genres,
                   len(snapshot.protected))))
        check("loading added the default rules to the file",
              rules.DEFAULT_RULES_MARKER in path.read_text(encoding="utf-8"))

    # parse_custom_rules does the same work without the file system.
    parsed, warnings = rules.parse_custom_rules("[Artist]\nDJ Example = Example DJ\n")
    check("parse_custom_rules is warning-free", not warnings, str(warnings))
    check("parse_custom_rules reads a rule", len(parsed.artists) == 1, str(parsed.artists))
    _parsed, warnings = rules.parse_custom_rules("[Genre]\njunkgenre\n")
    check("parse_custom_rules reports a missing '='", len(warnings) == 1, str(warnings))
    _parsed, warnings = rules.parse_custom_rules("this is = not an ini\n")
    check("parse_custom_rules reports broken INI", len(warnings) == 1, str(warnings))

    rules.load_custom_rules()


def test_separator_and_protected_order() -> None:
    """``|`` works like ``;`` in [Artist]; [Protected] wins over [Artist]."""
    parsed, warnings = rules.parse_custom_rules(
        "[Artist]\nMori Calliope | 森カリオペ = Mori Calliope\n")
    check("pipe rule matches the internal semicolon form",
          rules.clean_artist("Mori Calliope; 森カリオペ", parsed) == "Mori Calliope",
          rules.clean_artist("Mori Calliope; 森カリオペ", parsed))
    check("pipe rule matches the export spelling",
          rules.clean_artist("Mori Calliope | 森カリオペ", parsed) == "Mori Calliope",
          rules.clean_artist("Mori Calliope | 森カリオペ", parsed))
    check("pipe rule warns once", len(warnings) == 1, str(warnings))

    parsed, warnings = rules.parse_custom_rules("[Artist Regex]\n(A|B) = X\n")
    check("regex alternation is not reported as a separator", not warnings, str(warnings))

    parsed, _warnings = rules.parse_custom_rules("[Artist]\nK/DA = K／DA\n")
    check("artist rule replaces before the split",
          rules.clean_artist("K/DA", parsed) == "K／DA",
          rules.clean_artist("K/DA", parsed))

    parsed, _warnings = rules.parse_custom_rules("[Artist]\nK/DA = K/DA\n")
    check("a no-op rule does not protect a name",
          rules.clean_artist("K/DA", parsed) == "K; DA",
          rules.clean_artist("K/DA", parsed))

    parsed, warnings = rules.parse_custom_rules(
        "[Protected]\nK/DA\n[Artist]\nK/DA = K／DA\n")
    check("protected wins over artist", rules.clean_artist("K/DA", parsed) == "K/DA",
          rules.clean_artist("K/DA", parsed))
    check("the conflict is reported", len(warnings) == 1, str(warnings))

    parsed, _warnings = rules.parse_custom_rules("[Protected]\nK/DA = K／DA\n")
    check("protected can carry the wanted spelling",
          rules.clean_artist("K/DA", parsed) == "K／DA",
          rules.clean_artist("K/DA", parsed))

    check("genres split at the export separator",
          rules.clean_genre("Rock | Pop") == "Rock; Pop",
          rules.clean_genre("Rock | Pop"))


def test_unsafe_regex_rules_are_rejected() -> None:
    """Reject nested/overlapping quantifiers and patterns that are too long."""
    text = ("[Artist Regex]\n"
            "(a+)+$ = nested\n"
            "(a|ab)+$ = overlapping\n"
            + "a" * 501 + " = too_long\n"
            "safe = done\n")
    parsed, warnings = rules.parse_custom_rules(text)

    check("only the safe rule was loaded",
          len(parsed.regex) == 1, str([pattern.pattern for pattern, _ in parsed.regex]))
    check("all three unsafe rules were reported", len(warnings) == 3, str(warnings))
    check("the safe rule is the expected one",
          parsed.regex[0][0].pattern == "safe", parsed.regex[0][0].pattern)


def test_unambiguous_alternation_is_not_flagged() -> None:
    """``(ab|cd)+`` and ``(feat\\.|ft\\.)+`` cannot backtrack catastrophically."""
    text = ("[Artist Regex]\n"
            "(ab|cd)+$ = disjoint\n"
            "(feat\\.|ft\\.)+ = feat\n")
    parsed, warnings = rules.parse_custom_rules(text)

    check("both rules were loaded", len(parsed.regex) == 2,
          str([pattern.pattern for pattern, _ in parsed.regex]))
    check("no warning was raised", not warnings, str(warnings))


def test_artist_and_genre_deduplicate_case_insensitively() -> None:
    """The same value in another case is not repeated after cleanup."""
    check("artist duplicates keep the first spelling",
          rules.clean_artist("Band; band; BAND") == "Band",
          rules.clean_artist("Band; band; BAND"))
    check("artist separators deduplicate too",
          rules.clean_artist("Sample Band & sample band") == "Sample Band",
          rules.clean_artist("Sample Band & sample band"))
    check("genre duplicates keep the first spelling",
          rules.clean_genre("Rock, rock, ROCK") == "Rock",
          rules.clean_genre("Rock, rock, ROCK"))


def test_section_alias_table_covers_every_group() -> None:
    """The parser and the highlighter share one complete alias table."""
    assert set(rules.RULE_SECTION_ALIASES) == {
        "artist", "artist_regex", "genre", "protected"}
    for group, aliases in rules.RULE_SECTION_ALIASES.items():
        for alias in aliases:
            assert rules.SECTION_NAMES[alias] == group
    assert rules.SECTION_NAMES["künstler"] == "artist"
    assert rules.SECTION_NAMES["geschützt"] == "protected"


def test_self_matching_artist_rule_converges() -> None:
    """A rule whose replacement matches its own key must not grow the value.

    ``FAKE TYPE = FAKE TYPE.`` matched the head of ``FAKE TYPE..``, replaced it
    and left the dot behind, so every run appended another dot.  Such a rule is
    a whole-value rule: it appends its suffix once and collapses repeats.
    """
    parsed, _warnings = rules.parse_custom_rules(
        "[Artist]\nFAKE TYPE = FAKE TYPE.\n"
        "[Artist]\nt.A.T.u = t.A.T.u.\n")

    for value in ("FAKE TYPE", "FAKE TYPE.", "FAKE TYPE..", "FAKE TYPE..."):
        first = rules.clean_artist(value, parsed)
        second = rules.clean_artist(first, parsed)
        check(f"{value!r} becomes the plain form",
              first == "FAKE TYPE.", first)
        check(f"{value!r} is stable on a second run",
              second == first, second)
    for value in ("t.A.T.u", "t.A.T.u..", "t.A.T.u...."):
        check(f"{value!r} collapses its dots",
              rules.clean_artist(value, parsed) == "t.A.T.u.", value)

    check("the suffix does not leak into the next artist",
          rules.clean_artist("FAKE TYPE | Guest", parsed) == "FAKE TYPE. | Guest",
          rules.clean_artist("FAKE TYPE | Guest", parsed))
    check("a longer name is not cut",
          rules.clean_artist("FAKE TYPEX", parsed) == "FAKE TYPEX",
          rules.clean_artist("FAKE TYPEX", parsed))
    check("the repeated form in a real value is repaired",
          rules.clean_artist("FAKE TYPE.. | P丸様。", parsed) == "FAKE TYPE. | P丸様。",
          rules.clean_artist("FAKE TYPE.. | P丸様。", parsed))


def test_substring_artist_rule_stays_documented_behaviour() -> None:
    """``[Artist]`` replaces anywhere; only ``[Artist Regex]`` is anchored."""
    parsed, _warnings = rules.parse_custom_rules("[Artist]\nRock = Stone\n")
    check("substring replacement still reaches a longer name",
          rules.clean_artist("Rockstar", parsed) == "Stonestar",
          rules.clean_artist("Rockstar", parsed))
    check("the plain name is replaced",
          rules.clean_artist("Rock", parsed) == "Stone",
          rules.clean_artist("Rock", parsed))
