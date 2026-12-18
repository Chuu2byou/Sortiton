"""Translations (English / German)."""

from __future__ import annotations

from .locales.de import DE as _DE
from .locales.en import EN as _EN

LANGUAGES: tuple[str, ...] = ("en", "de")
DEFAULT_LANGUAGE = "en"


_CATALOGS: dict[str, dict[str, str]] = {"en": _EN, "de": _DE}

_language = DEFAULT_LANGUAGE


def available() -> tuple[str, ...]:
    """Language codes that can be selected."""
    return LANGUAGES


def get_language() -> str:
    """Currently active language code."""
    return _language


def set_language(code: str) -> str:
    """Activate a language; unknown codes keep the current one."""
    global _language
    code = (code or "").strip().lower()
    if code in _CATALOGS:
        _language = code
    return _language


def t_in(lang: str, key: str, **fmt: object) -> str:
    """Translate ``key`` in ``lang`` without touching the active language."""
    text = _CATALOGS.get(lang, {}).get(key)
    if text is None:
        text = _EN.get(key)
    if text is None:
        return key
    if fmt:
        try:
            return text.format(**fmt)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def t(key: str, **fmt: object) -> str:
    """Translate ``key`` in the active language; fall back to English, then key."""
    return t_in(_language, key, **fmt)


def format_number(value: object, *, lang: str | None = None) -> str:
    """Eine Zahl mit den Gruppierungstrennzeichen der Sprache formatieren."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return str(value)
    text = f"{number:,}"
    return text.replace(",", ".") if (lang or _language) == "de" else text


def t_count(key: str, count: int, *, lang: str | None = None, **fmt: object) -> str:
    """Eine Anzahl einschließlich passender Pluralform und Zahlformat übersetzen."""
    language = lang or _language
    plural_key = f"{key}_plural"
    if count != 1 and (plural_key in _CATALOGS.get(language, {}) or plural_key in _EN):
        key = plural_key
    return t_in(language, key, count=format_number(count, lang=language), **fmt)


def catalog(code: str) -> dict[str, str]:
    """Raw translation table for ``code`` (empty if unknown)."""
    return dict(_CATALOGS.get(code, {}))
