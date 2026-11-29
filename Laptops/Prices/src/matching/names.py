"""
Names as tokens: lowercase, accents and punctuation gone, '+' kept as the word 'plus', and the
spellings of one model that differ between the two sites made equal: 'Gen 6' is 'g6' ('ThinkPad E14
Gen 6' and 'E14 G6'), 'V 16' is 'v16' ('Nitro V 16' and 'Nitro V16'), 'Book 5' is 'book5'. The
brand words that open a name are stripped, so that 'Lenovo ThinkPad E14' (idealo) and 'ThinkPad E14'
meet.
"""

from __future__ import annotations

import re
import unicodedata

# what idealo's brand is called on Notebookcheck, when that is not the same word: the manufacturers
# whose notebooks are listed under another heading
MANUFACTURERS = {
    "gigabyte": ("gigabyte", "aorus"),
    "monsternotebook": ("monster",),
}
SKU_RE = re.compile(r"^(?=.*\d)(?=.*[a-z])[a-z0-9]{6,}$")  # 'a3xwhg', '83gw0087ix', '21m3002kge'
# a size and a platform that Lenovo, HP and Asus write after the name: '15amn7', '14iml9', '16iph11'
PLATFORM_RE = re.compile(r"^\d{2}[a-z][a-z0-9]{2,5}$")
MEMORY_RE = re.compile(r"^\d+(?:gb|tb|mb)$")  # '16gb', '1tb'


def tokens(text: str) -> list[str]:
    """'Lenovo ThinkPad E14 Gen 6 (Intel)' -> ['lenovo', 'thinkpad', 'e14', 'g6', 'intel'];
    'Nitro V 16' -> ['nitro', 'v16']; 'Galaxy Book 5 360' -> ['galaxy', 'book5', '360'];
    'Pro+' -> ['pro', 'plus']."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    ascii_text = re.sub(r"(?<=\d)[.,](?=\d)", "", ascii_text)  # '13.8' and '13,8' are '138'
    # 'Full HD+' and 'Full HD Plus' name a resolution, not a model line
    ascii_text = re.sub(
        r"\b(hd|fhd|qhd|uhd|wuxga|wqxga|wqhd|2k|4k)\s*(?:\+|plus\b)", r"\1 ", ascii_text
    )
    ascii_text = re.sub(r"\b2[- ]?in[- ]?1\b", "2in1", ascii_text)  # one word, not a number
    ascii_text = re.sub(
        r"\bgen[- ]?(\d+)\b", r"g\1", ascii_text
    )  # 'Gen 6', 'Gen6', 'Gen-6' are 'g6'
    ascii_text = re.sub(r"(?<=\d) (?=[gt]b\b)", "", ascii_text)  # '256 GB' is '256gb'
    ascii_text = re.sub(
        r"\bddc(?=\d{5})", "dc", ascii_text
    )  # Dell's 'DDC15250-7605BLK' is 'DC15250'
    # Lenovo writes 'Legion 5 Pro 16' and 'Legion Pro 5 16' for one notebook
    ascii_text = re.sub(r"\blegion\s+(\d{1,2}i?)\s+pro\b", r"legion pro \1", ascii_text)
    # 'Slim 5a' (AMD) is 'Slim 5 14AGP11' for Notebookcheck, 'Legion 5a 15AGP11' is its own entry:
    # the 'a' is a word of its own ('amd'), which an entry that has it gets credit for
    ascii_text = re.sub(r"\b([2-9])a\b", r"\1 amd", ascii_text)
    words = re.sub(r"[^a-z0-9]+", " ", ascii_text.replace("+", " plus ")).split()
    found: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        following = words[index + 1] if index + 1 < len(words) else ""
        if word == "gen" and following.isdigit():
            found.append("g" + following)
            index += 2
        elif word.isalpha() and len(following) == 1 and following.isdigit() and word != "pro":
            found.append(word + following)  # 'v 16', 'book 5': one number joins the word before
            index += 2
        elif len(word) == 1 and word.isalpha() and following.isdigit():
            found.append(word + following)
            index += 2
        else:
            found.append(word)
            index += 1
    return found


def model_name(name: str) -> str:
    """A name without what is sold with it and without the configuration after a comma:
    'Acer Aspire 3 + Mouse' -> 'Acer Aspire 3' ('Pro+' has no spaces round the plus);
    'Lenovo IdeaPad 3 15ITL6, i3-1115G4' -> 'Lenovo IdeaPad 3 15ITL6'."""
    return name.split(" + ")[0].split(", ")[0]


def strip_leading(words: list[str], brand_words: frozenset[str]) -> list[str]:
    """`words` without the brand words it opens with."""
    start = 0
    while start < len(words) and words[start] in brand_words:
        start += 1
    return words[start:]


MERGED_RE = re.compile(r"^[a-z]{5,}\d$")  # 'laptop7', 'precision7': a word and its number


def is_merged(word: str) -> bool:
    """A model word with the number stuck to it (`tokens` joins 'Laptop 7'): not a code."""
    return MERGED_RE.match(word) is not None


def is_code(word: str) -> bool:
    """A retail or order code ('83GW0087IX', 'A3XWHG-057IT' -> 'a3xwhg'): letters and digits
    together, six or more. A model name's own words ('g6', 'x1', '16p') are shorter, and
    'precision7' is a word with its number."""
    return SKU_RE.match(word) is not None and not is_merged(word)


# the platforms Lenovo writes after a name without the screen size ('V15 G4 AMN', 'ThinkBook 16 G7
# IML'): the letters say whose chip it is, so they are what a configuration is, not a model
LENOVO_PLATFORMS = frozenset(
    "iru irl iah iax iap iml imh irh iau ial ian ahp akp abp amn arp arb aba acl ach alc itl ith "
    "itg ipl ihu abr arh agp irx".split()
)


def is_platform(word: str) -> bool:
    """'15amn7', '14iml9' (the screen size and the platform some makers write after the name), or
    Lenovo's bare 'amn', 'iru'."""
    return (PLATFORM_RE.match(word) is not None and not is_memory(word)) or (
        word in LENOVO_PLATFORMS
    )


def is_memory(word: str) -> bool:
    """'16gb', '512gb', '1tb': a size in a name, not a model."""
    return MEMORY_RE.match(word) is not None
