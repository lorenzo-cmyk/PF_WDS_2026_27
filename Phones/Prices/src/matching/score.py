"""
How well a GSMArena phone fits an idealo product: the name (how much of the device's name the
product's name holds, and what is left over), then the facts both sides give (display, battery,
chipset, memory, ...). Each fact agrees, conflicts, or is not given by one side and so is not
counted. Every figure that went into a score is kept as evidence.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .names import GENERATION_TOKEN, STORAGE_TOKEN, compact, model_name, tokens
from .pool import Device, chipset_tokens, size_mb
from .variants import is_variant_word

INCHES_TOLERANCE = 0.15
BATTERY_AGREE, BATTERY_CONFLICT = 0.07, 0.10  # between the two: neither
CAMERA_TOLERANCE = 1.0
FIRST_YEAR, LAST_YEAR = 2020, 2026  # announced years a product listed as 2023-2026 can have
NAME_POINTS = 3.0
NAME_CONFLICT = -6.0  # another model number: even all the facts agreeing leave it a close call
UNEXPLAINED_COST = 1.25  # per word of the product's name that is neither the model nor a variant
MODEL_WORD_COST = 2.5  # ... when it is a word like Pro or Ultra: a bigger or other model
NUMBERED_COST = 2.0  # ... when that word has a digit in it: "2", "3a" name another model
CONFLICT_FACTOR = 1.5  # a conflict weighs more than an agreement
CONFLICT_FACTORS = {"memory": 0.5}  # GSMArena lists the memory combinations only partly
WEIGHTS = {
    "inches": 2.0,
    "battery_mah": 2.0,
    "chipset": 2.0,
    "memory": 1.0,
    "camera_mp": 0.5,
    "generation": 1.0,
    "year": 1.0,
    "region": 0.5,
}


# words that make another model of a name, whatever GSMArena's names say (SE, FE, Pro ...)
MODEL_SUFFIXES = frozenset(
    "fe se xl xe mini max go edge note flip fold air neo lite pro plus ultra power play prime "
    "active turbo pad".split()
)


@dataclass(frozen=True)
class Vocabulary:
    """The words that tell a variant from a model: what idealo adds (colours, ...) and what
    GSMArena names have a lot of (Pro, Ultra, ...)."""

    variants: frozenset[str] = frozenset()
    model_words: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Fact:
    """One figure compared: what idealo says, what GSMArena says, and whether they fit."""

    name: str
    idealo: object
    gsmarena: object
    agrees: bool


@dataclass
class Candidate:
    """A GSMArena phone scored against an idealo product."""

    device: Device
    name_points: float
    left_over: list[str]  # the product's words that are not the model's
    missing: list[str]  # the device's words the product's name lacks
    facts: list[Fact] = field(default_factory=list)
    vocabulary: Vocabulary = Vocabulary()

    @property
    def unexplained(self) -> list[str]:
        """Words of the product's name that are neither the model nor a memory size, a network
        generation or a known colour."""
        return [w for w in self.left_over if not is_variant_word(w, self.vocabulary.variants)]

    @property
    def colour_only(self) -> bool:
        """What the name has over the phone's is plain words that are not a model's: a colour or
        an edition ('Frozen White'), not 'Pro', not a number."""
        stray = self.unexplained
        return all(w.isalpha() and w not in self.vocabulary.model_words for w in stray)

    @property
    def score(self) -> float:
        """Name points plus the weighted facts (a conflict counts more than an agreement)."""
        total = self.name_points
        for fact in self.facts:
            weight = WEIGHTS[fact.name]
            factor = CONFLICT_FACTORS.get(fact.name, CONFLICT_FACTOR)
            total += weight if fact.agrees else -weight * factor
        return round(total, 3)

    @property
    def agreements(self) -> int:
        """How many facts agree."""
        return sum(fact.agrees for fact in self.facts)


def _model_words(words: list[str]) -> list[str]:
    """`words` without the memory sizes and network generations, which are facts, not names."""
    return [w for w in words if not (STORAGE_TOKEN.match(w) or GENERATION_TOKEN.match(w))]


def _has_digit(word: str) -> bool:
    return any(c.isdigit() for c in word)


def _cost(word: str, vocabulary: Vocabulary) -> float:
    if _has_digit(word):
        return NUMBERED_COST
    return MODEL_WORD_COST if word in vocabulary.model_words else UNEXPLAINED_COST


def _exact(left: list[str], vocabulary: Vocabulary) -> float:
    """The name points of a device whose whole name the product holds: what is left over costs."""
    cost = sum(_cost(w, vocabulary) for w in left if not is_variant_word(w, vocabulary.variants))
    return max(NAME_POINTS - cost, 0.0)


def name_part(
    product_words: list[str], device_words: list[str], vocabulary: Vocabulary = Vocabulary()
) -> tuple[float, list[str], list[str]]:
    """(points, product words left over, device words missing) for two names without brands.

    A device whose words are all in the product's name is a fit, the better the less is left
    over. 'Red Magic' and 'Redmagic' are the same name. A device with a model number the product
    does not have, when the product has another one ('A14' against 'M13'), is another model.
    """
    mine = _model_words(product_words)
    wanted = _model_words(device_words)
    for size in range(1, len(mine) + 1):  # the same name written with other spaces
        if wanted and compact(mine[:size]) == compact(wanted):
            return _exact(mine[size:], vocabulary), mine[size:], []
    left = list(mine)
    missing = []
    for word in wanted:
        if word in left:
            left.remove(word)
        else:
            missing.append(word)
    if wanted and not missing:
        return _exact(left, vocabulary), left, missing
    if any(map(_has_digit, missing)) and any(map(_has_digit, left)):
        return NAME_CONFLICT, left, missing
    covered = len(wanted) - len(missing)
    return NAME_POINTS * 0.6 * covered / max(len(wanted), 1), left, missing


def shares_name(product_words: list[str], device_words: list[str]) -> bool:
    """Whether a device can be the product's at all: they share a word, or the product's first
    words are the device's name written with other spaces ('Fort1' and 'Fort 1')."""
    if set(device_words) & set(product_words):
        return True
    mine, wanted = _model_words(product_words), _model_words(device_words)
    return bool(wanted) and any(
        compact(mine[:size]) == compact(wanted) for size in range(1, len(mine) + 1)
    )


def idealo_storage_mb(size: dict | None) -> int | None:
    """Idealo writes 1 TB as '1.000 GB' and 2 TB as '2.000 GB'."""
    if size and size["unit"] == "GB" and size["amount"] in (1000, 2000):
        size = {"amount": size["amount"] // 1000, "unit": "TB"}
    return size_mb(size)


def _gb(megabytes: int) -> str:
    """8192 -> '8 GB', 1048576 -> '1024 GB'."""
    return f"{megabytes / 1024:g} GB"


def _close(first: float | None, second: float | None, tolerance: float) -> bool:
    return abs(first - second) <= tolerance


def _generation(product: dict) -> str | None:
    """'4G' or '5G' when the product's name says it. Idealo's category ('Smartphone 4G') does
    not count: it calls an iPhone 16e a 4G smartphone."""
    words = tokens(model_name(product["name"]))
    if "5g" in words:
        return "5G"
    if "4g" in words or "lte" in words:
        return "4G"
    return None


def _device_generation(device: Device, words: list[str]) -> str | None:
    """'4G' or '5G' as the device's name or datasheet says it."""
    if "5g" in words:
        return "5G"
    if "4g" in words or "lte" in words:
        return "4G"
    if device.has_5g is None:
        return None
    return "5G" if device.has_5g else "4G"


def _inches(specs: dict, device: Device) -> Fact | None:
    inches = specs.get("display", {}).get("inches")
    if inches and device.inches:
        return Fact(
            "inches", inches, device.inches, _close(inches, device.inches, INCHES_TOLERANCE)
        )
    return None


def _battery(specs: dict, device: Device) -> Fact | None:
    mah = specs.get("battery_mah")
    if not (mah and device.battery_mah):
        return None
    gap = abs(mah - device.battery_mah) / device.battery_mah
    if BATTERY_AGREE < gap <= BATTERY_CONFLICT:
        return None  # neither the same nor another battery
    return Fact("battery_mah", mah, device.battery_mah, gap <= BATTERY_AGREE)


def _chipset(specs: dict, device: Device) -> Fact | None:
    """The product's chipset against the phone's: any of them, for a phone sold with several."""
    mine = chipset_tokens(specs.get("chipset"))
    if not (mine and device.chipset):
        return None
    options = [device.chipset, *device.other_chipsets]
    fits = [theirs for theirs in options if mine <= theirs or theirs <= mine]
    shown = " ".join(sorted((fits or options)[0]))
    return Fact("chipset", specs["chipset"], shown, bool(fits))


def _camera(specs: dict, device: Device) -> Fact | None:
    mp = specs.get("camera_mp")
    if mp and device.camera_mp:
        return Fact(
            "camera_mp", mp, device.camera_mp, _close(mp, device.camera_mp, CAMERA_TOLERANCE)
        )
    return None


def _memory(specs: dict, device: Device) -> Fact | None:
    ram, storage = size_mb(specs.get("ram")), idealo_storage_mb(specs.get("storage"))
    if not (storage and device.memory):
        return None
    fits = (ram, storage) in device.memory if ram else storage in {s for _, s in device.memory}
    combos = ", ".join(f"{_gb(r)}/{_gb(s)}" for r, s in sorted(device.memory))
    return Fact("memory", f"{_gb(ram) if ram else '?'}/{_gb(storage)}", combos, fits)


def _year(year: int | None, device: Device) -> Fact | None:
    if not device.year:
        return None
    if year:
        # idealo's year can be a year early: a phone announced in January 2024 may be listed 2023
        return Fact("year", year, device.year, year - 2 <= device.year <= year + 1)
    return Fact("year", None, device.year, FIRST_YEAR <= device.year <= LAST_YEAR)


def _region(specs: dict, device: Device) -> Fact | None:
    market = tokens(specs.get("market", ""))
    if market and device.region:
        return Fact("region", specs["market"], device.region, device.region in market)
    return None


def compare(product: dict, device: Device, device_words: list[str] = ()) -> list[Fact]:
    """The facts both the product and the device give."""
    specs = product["specs"]
    year = product["occurrences"][0].get("year")  # the year of a slice split by year
    mine, theirs = _generation(product), _device_generation(device, device_words)
    generation = Fact("generation", mine, theirs, mine == theirs) if mine and theirs else None
    facts = [
        _inches(specs, device),
        _battery(specs, device),
        _chipset(specs, device),
        _camera(specs, device),
        _memory(specs, device),
        generation,
        _year(year, device),
        _region(specs, device),
    ]
    return [fact for fact in facts if fact]


def score_candidate(
    product: dict,
    product_words: list[str],
    device: Device,
    device_words: list[str],
    vocabulary: Vocabulary,
) -> Candidate:
    """The candidate for one device."""
    points, left, missing = name_part(product_words, device_words, vocabulary)
    facts = compare(product, device, device_words)
    return Candidate(device, points, left, missing, facts, vocabulary)
