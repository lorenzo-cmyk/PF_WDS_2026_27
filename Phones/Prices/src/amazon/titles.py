"""
Reading an Amazon listing's title: the phone's name, and the memory, display and battery the
title states.

Amazon titles are marketing sentences written by sellers, in any of five languages ("Samsung
Galaxy S26 FE, 128GB, Blueberry [Versione Italiana]", "vivo Smartphone V70 FE 5G, fotocamera
principale 200 MP OIS, 256GB di ROM, 8 GB di RAM, ..."). The matching to GSMArena compares names,
and a name that carries the whole sentence cannot be compared, so this module cuts the model's name
out of the title and reads the figures separately. Nothing here is certain: it is what a person
reading the title would take it to say, and the sellers are sometimes wrong.
"""

from __future__ import annotations

import re
import unicodedata

from ..parsers.text import squash

# --- the name ----------------------------------------------------------------------------------

# What ends a name: a separator, a parenthesis (unless it is part of a name: "Phone (3)", "(4a)"),
# or the first figure of the description (memory "8+256", "256 GB", "6G RAM"; display, "6,67" or
# '6.7"'; refresh rate; battery; camera)
_END = re.compile(
    r"""
    [,;|:]
    | \s[-–—]\s
    | \s\+\s
    | \s*[(\[](?!\s*\d[0-9a-z]{0,3}\s*[)\]])
    | (?<![\w.])\d{1,3}\s*(?:gb|go|tb)?\s*[+/]\s*\d{1,4}\s*(?:gb|go|tb)?(?![a-z])
    | (?<![\w.])\d{1,4}\s*(?:gb|go|tb)(?![a-z])
    | (?<![\w.])\d{1,3}\s*g\s*(?:ram|rom)\b
    | (?<![\w.])\d{1,2},\d{1,2}(?![\w.])
    | (?<![\w.])\d{1,2}[.,]\d{1,2}\s*(?:"|pollici|inch|zoll|pouces)
    | (?<![\w.])\d{2,3}\s*hz\b
    | (?<![\w.])\d{1,2}[.,]?\d{3}\s*mah\b
    | (?<![\w.])\d{1,3}\s*mp\b
    """,
    re.IGNORECASE | re.VERBOSE,
)
# words that start the description of a phone, never its name
_STOP = frozenset(
    "con with mit avec per for da di display schermo dual dual-sim doppia double sim android "
    "sbloccato unlocked senza offerta version versione batteria battery batterie snapdragon "
    "mediatek dimensity helio handy".split()
)
# words that say what the thing is, in the middle of the name as often as at its end ("vivo
# Smartphone V70 FE"), or a claim of the seller's: dropped
_DROP = frozenset("smartphone cellulare telefono mobile ai".split())
# a manufacturer's model code, which GSMArena has no use for: Samsung "SM-A176", Motorola
# "XT2503-4", Oppo "CPH2683", Realme "RMX3830"; where the name says the maker, also Samsung's
# "A176" and "A366B/DS" before "Galaxy", and OnePlus's "BE2013" and "GM1913"
_CODE = re.compile(r"^(?:sm-[a-z0-9/]+|xt\d{4}(?:-\d)?|cph\d{4}|rmx\d{4})$", re.IGNORECASE)
_SAMSUNG_CODE = re.compile(r"^[a-z]\d{3}[a-z]?(?:/[a-z]{1,3})?$", re.IGNORECASE)
_ONEPLUS_CODE = re.compile(r"^[a-z]{2}\d{4}$", re.IGNORECASE)
_QUOTES = re.compile(r"''|’’|´´|[”“″]")


def normalize(title: str) -> str:
    """The title with one kind of space and of quote (NFKC turns '（' into '(', but a quote
    written as '´´' into a space and an accent: the quotes go first)."""
    return squash(unicodedata.normalize("NFKC", _QUOTES.sub('"', title)))


def _words(text: str) -> list[str]:
    """The words of a name without what says what the thing is, a word twice in a row ('Xiaomi
    Smartphone Xiaomi Redmi 12'), or a manufacturer's model code."""
    words: list[str] = []
    lower_text = text.lower()
    makers = {
        _SAMSUNG_CODE: "galaxy" in lower_text,
        _ONEPLUS_CODE: "oneplus" in lower_text,
    }
    for word in text.split():
        lower = word.lower()
        if lower in _DROP or (words and words[-1].lower() == lower):
            continue
        if _CODE.match(word) or (words and any(m and p.match(word) for p, m in makers.items())):
            continue
        words.append(word)
    return words


def model_name(title: str) -> str:
    """The phone's name as the title opens with it: 'Xiaomi Poco X7 Pro 5G Handy 1.5K 120Hz AMOLED
    Display,8+256GB Smartphone' -> 'Xiaomi Poco X7 Pro 5G'. '' where the title has none."""
    text = normalize(title)
    found = _END.search(text)
    head = text[: found.start()] if found else text
    words = _words(head)
    for index, word in enumerate(words):
        if index and word.lower() in _STOP:
            words = words[:index]
            break
    return " ".join(words).rstrip(" -–—")


# --- the figures -------------------------------------------------------------------------------

# memory that is not the phone's: a card, or what it can take
_CARD = re.compile(
    r"(?:micro\s*sd|\bsd\b|\btf\b|fino a|up to|espandibil\w*|expandable|extend\w*)[^,;()]{0,15}?"
    r"\d+\s*(?:gb|tb|go)",
    re.IGNORECASE,
)
_PAIR = re.compile(  # '8+256', '8GB+256GB', '12 + 512 GB', '8/256GB', '4/128'
    r"(?<![\w.])(\d{1,2})\s*(?:gb|go)?\s*[+/]\s*(\d{1,4})\s*(gb|tb|go)?(?![\w.])", re.IGNORECASE
)
_RAM = (  # '4 GB RAM', '8 GB di RAM', '6G RAM', 'RAM 4 GB'
    re.compile(
        r"(?<![\w.])(\d{1,2})\s*(?:gb|go|g)\s*(?:di\s+)?(?:memoria\s+)?ram\b", re.IGNORECASE
    ),
    re.compile(r"\bram\s*:?\s*(\d{1,2})\s*(?:gb|go)\b", re.IGNORECASE),
)
_ROM = (  # '256G ROM', '512GB Storage', '512 GB di memoria', 'ROM 128 GB'
    re.compile(
        r"(?<![\w.])(\d{1,4})\s*(gb|tb|go|g)\s*(?:di\s+)?"
        r"(?:rom|storage|memoria|archiviazione)\b(?!\s*ram)",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:rom|storage|memoria)\s*:?\s*(\d{1,4})\s*(gb|tb|go)\b", re.IGNORECASE),
)
_SIZE = re.compile(r"(?<![\w.])(\d{1,4})\s*(gb|tb|go)\b", re.IGNORECASE)
_INCHES = (
    re.compile(r'(?<![\w.])(\d{1,2}[.,]\d{1,2})\s*(?:"|pollici|inch|zoll|pouces)', re.IGNORECASE),
    re.compile(r"\[(\d{1,2}[.,]\d{1,2})\]"),
)
_MAH = re.compile(r"(?<![\w.])(\d{1,2}[.,]?\d{3})\s*mah\b", re.IGNORECASE)
MIN_STORAGE_GB = 32  # a single size below this is the RAM ('Moto G85 12GB')


STORAGES_GB = frozenset({16, 32, 64, 128, 256, 512, 1000, 1024, 2000, 2048})  # in a pair: '8+256'


def _size(amount: str, unit: str) -> dict:
    """{'amount': 256, 'unit': 'GB'}; 'Go' is the French GB; a 'G' is a GB."""
    return {"amount": int(amount), "unit": "TB" if unit.lower() == "tb" else "GB"}


def _gb(size: dict) -> int:
    return size["amount"] * (1024 if size["unit"] == "TB" else 1)


def _plausible_pair(ram: str, storage: str, unit: str | None) -> bool:
    """'8+256' is a RAM and a storage, '50+50+8MP' and '8+12GB RAM' are not."""
    if unit and unit.lower() == "tb":
        return int(storage) in (1, 2, 4)
    return int(storage) in STORAGES_GB and int(ram) <= 64


def _take(found: dict, text: str, patterns, slot: str, unit_group: int | None) -> str:
    """Read `slot` with whichever of `patterns` finds it first in `text`, and take that out."""
    matches = [m for pattern in patterns if (m := pattern.search(text))]
    if not matches:
        return text
    match = min(matches, key=lambda m: m.start())
    unit = match.group(unit_group) if unit_group else "gb"
    found[slot] = _size(match.group(1), unit)
    return text[: match.start()] + " " + text[match.end() :]


def sizes(title: str) -> dict:
    """{'ram': Size, 'storage': Size} as far as the title says them (either may be missing).

    Memory is written with a label ('256 GB ROM', '6G RAM'), as a pair ('8+256', '8/256GB'), or as
    plain sizes, of which the smaller is the RAM. A card or an upper limit ('fino a 1TB') is not
    the phone's memory. More plain sizes than are missing cannot be told apart: none is believed."""
    text = _CARD.sub(" ", normalize(title))
    found: dict = {}
    text = _take(found, text, _ROM, "storage", 2)
    text = _take(found, text, _RAM, "ram", None)
    pair = _PAIR.search(text) if not found else None
    if pair and _plausible_pair(*pair.groups()):
        ram, storage, unit = pair.groups()
        found["ram"], found["storage"] = _size(ram, "gb"), _size(storage, unit or "gb")
        return found
    rest = [_size(amount, unit) for amount, unit in _SIZE.findall(text)]
    if len(rest) > 2 - len(found):
        return found
    if len(rest) == 2:
        rest.sort(key=_gb)
        found["ram"], found["storage"] = rest
    elif len(rest) == 1:
        slot = "storage" if _gb(rest[0]) >= MIN_STORAGE_GB else "ram"
        found.setdefault(slot, rest[0])
    return found


def inches(title: str) -> float | None:
    """The display's size: '6,7"' -> 6.7, 'da 7,3 pollici' -> 7.3."""
    text = normalize(title)
    for pattern in _INCHES:
        if match := pattern.search(text):
            value = float(match.group(1).replace(",", "."))
            if 1.5 <= value <= 10:
                return value
    return None


def battery_mah(title: str) -> int | None:
    """The battery's capacity: '7000mAh' -> 7000, '7.000 mAh' -> 7000."""
    match = _MAH.search(normalize(title))
    if not match:
        return None
    value = int(re.sub(r"[.,]", "", match.group(1)))
    return value if 500 <= value <= 30000 else None
