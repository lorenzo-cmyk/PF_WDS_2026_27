"""
Which maker an Amazon listing is of, in GSMArena's words.

The scraper's `brand` is the title's first word: 'Redmi', 'POCO', 'Pixel', 'Note', 'Smartphone'.
The matching looks for a listing's phone among the phones of one maker, so 'POCO C95 Pro' has to
be found under Xiaomi, where GSMArena has it. The makers and the lines of phones that only one of
them makes ('Poco', 'Redmi' -> Xiaomi; 'Pixel' -> Google) are learned from GSMArena's own names.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from ..matching.names import tokens
from ..matching.pool import Device

MIN_PHONES = 3  # a line is a word that opens the names of this many phones
ONE_MAKER = 0.95  # ... of which this share is one maker's: 'Note' is Infinix's, Tecno's, ... so no


class Makers:
    """The makers of GSMArena's phones, and the lines of phones named without their maker."""

    def __init__(self, pool: list[Device]):
        self.names: dict[str, str] = {}  # a maker's first word -> its name on GSMArena
        lines: dict[str, Counter] = defaultdict(Counter)
        for device in pool:
            brand = tokens(device.brand)
            if not brand:
                continue
            self.names.setdefault(brand[0], device.brand)
            rest = tokens(device.full_name)
            while rest and rest[0] in brand:
                rest = rest[1:]
            if rest:
                lines[rest[0]][device.brand] += 1
        self.lines: dict[str, str] = {}  # the first word of a phone's name -> its maker
        for word, makers in lines.items():
            maker, phones = makers.most_common(1)[0]
            if sum(makers.values()) >= MIN_PHONES and phones / sum(makers.values()) >= ONE_MAKER:
                self.lines[word] = maker

    def of(self, name: str, fallback: str) -> str:
        """The maker the name opens with ('OPPO Reno15' -> 'Oppo') or the line it opens with
        ('POCO C95 Pro' -> 'Xiaomi'); `fallback` (the scraper's) where it is neither."""
        words = tokens(name)[:1]
        if not words:
            return fallback
        return self.names.get(words[0]) or self.lines.get(words[0]) or fallback
