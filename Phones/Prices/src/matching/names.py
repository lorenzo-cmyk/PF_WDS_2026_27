"""
Names as tokens: lowercase, accents and punctuation gone, '+' kept as the word 'plus', and the
brand words that open a name stripped, so that 'nubia Flip 2' (idealo) and 'ZTE nubia Flip 2'
(GSMArena) meet at 'flip 2'.
"""

from __future__ import annotations

import re
import unicodedata

PARENTHESIS_END = re.compile(r"\s*\(([^()]*)\)\s*$")
STORAGE_TOKEN = re.compile(r"^\d+(?:gb|tb|mb)$")  # '256gb', '1tb'
GENERATION_TOKEN = re.compile(r"^(?:[2-5]g|lte)$")  # '4g', '5g', 'lte'
# what GSMArena puts in parentheses to tell regional versions apart; other parentheses
# ("(3a)", "(2024)", "(2nd gen)") are part of the name
REGIONS = frozenset(
    "china india global usa asia russia idn japan korea europe taiwan brazil latam emea "
    "cdma".split()
)


# one brand that idealo and GSMArena name differently (the other spellings are found by the
# words of the model's name: 'nubia Red Magic', 'Telekom' -> 'T-Mobile' are handled there)
BRAND_ALIASES = {"caterpillar": "cat"}


def tokens(text: str) -> list[str]:
    """'Xiaomi Redmi Note 14 Pro+ 5G' -> ['xiaomi', 'redmi', 'note', '14', 'pro', 'plus', '5g']."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_text.replace("+", " plus ")).split()).split()


def model_name(name: str) -> str:
    """A product's name without what is sold with it: 'Vivo Y21 5G Black + Charger' -> the part
    before ' + ' ('Pro+' has no spaces round the plus)."""
    return name.split(" + ")[0]


def strip_leading(words: list[str], brand_words: frozenset[str]) -> list[str]:
    """`words` without the brand words it opens with."""
    start = 0
    while start < len(words) and words[start] in brand_words:
        start += 1
    return words[start:]


def compact(words: list[str]) -> str:
    """'magic 7' and 'magic7' are the same name: the words joined."""
    return "".join(words)


def split_region(full_name: str) -> tuple[str, str | None]:
    """'Xiaomi Redmi Note 14 Pro+ 5G (China)' -> ('Xiaomi Redmi Note 14 Pro+ 5G', 'china')."""
    found = PARENTHESIS_END.search(full_name)
    if not found:
        return full_name, None
    region = " ".join(tokens(found.group(1)))
    if region not in REGIONS:
        return full_name, None
    return full_name[: found.start()], region
