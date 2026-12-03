"""Helpers for hadith numbers as sources write them.

sunnah.com numbers are kept verbatim: "1", "8 a" (Muslim variants) and
grouped entries such as "958, 959, 960, 961" (Bukhari, several numbers in
one entry). These helpers derive the forms used for display and linking;
the stored value never changes.
"""

import re

_SPLIT = re.compile(r"\s*,\s*")


def number_parts(hadith_number: str) -> list[str]:
    """Individual numbers of an entry, without spaces: "8 a" -> ["8a"]."""
    return [p.replace(" ", "") for p in _SPLIT.split(hadith_number.strip()) if p.strip()]


def display_number(hadith_number: str) -> str:
    """Compact reader form: "8 a" -> "8a", "958, 959, 960, 961" -> "958-961",
    a non-consecutive group keeps its commas."""
    parts = number_parts(hadith_number)
    if len(parts) <= 1:
        return parts[0] if parts else hadith_number
    if all(p.isdigit() for p in parts):
        values = [int(p) for p in parts]
        if values == list(range(values[0], values[0] + len(values))):
            return f"{values[0]}-{values[-1]}"
    return ", ".join(parts)


def first_number(hadith_number: str) -> str:
    parts = number_parts(hadith_number)
    return parts[0] if parts else hadith_number


def lookup_key(requested: str) -> str:
    """The number a URL carries ("958-961", "8a", "8 a") reduced to the
    first individual number, to match against number_parts()."""
    requested = requested.replace(" ", "")
    return requested.split("-")[0].split(",")[0]
