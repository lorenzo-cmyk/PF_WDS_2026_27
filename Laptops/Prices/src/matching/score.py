"""
How well a Notebookcheck entry fits an idealo product: the name (how much of the entry's name
the product's name holds, and what is left over), then the facts both sides give (screen size,
processor, graphics, weight). A fact agrees, conflicts, or is not given by one side and so is not
counted. Every figure that went into a score is kept as evidence.

Notebookcheck reviews one configuration of a model and idealo lists them all, so the processor and
the graphics disagree for notebooks that are the same model: they are soft facts, and the screen
size, which a model does not change, is the hard one. A retail code in both names ('21M3002KGE')
is the strongest sign there is.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from .names import is_code, is_memory, is_merged, is_platform, model_name, strip_leading, tokens
from .pool import Notebook

INCHES_TOLERANCE = 0.5  # idealo rounds ('14') what Notebookcheck measures ('13.60')
INCHES_EXACT = 0.15  # an agreement this close is worth more than one that is only a rounding
INCHES_EXACT_POINTS = 1.5
WEIGHT_AGREE, WEIGHT_CONFLICT = 0.12, 0.20  # between the two: neither
EXTRA_COST = 0.7  # per model-like word of the product's name that the entry's name lacks
CODE_MISSING_COST = 0.3  # an order code or platform of the entry that the product lacks
CODE_POINTS = 3.0  # a retail or order code that both names have
# the points of a fact that agrees, and of one that conflicts
POINTS = {
    "inches": (1.0, -3.0),
    "cpu": (1.5, -1.0),
    "gpu": (1.0, -0.5),
    "weight": (0.5, -0.5),
    "generation": (0.5, -3.0),  # 'G4' and 'G5' are two models
    "model": (0.5, -3.0),  # so are 'L14' and 'T14', 'M5' and 'M6', 'Laptop 6' and 'Laptop 7'
    "number": (0.5, -3.0),  # and 'ProBook 460' and 'ProBook 465', 'Latitude 5550' and '5531'
    "code": (0.5, -3.0),  # and 'B5605' and 'B5602CBA', 'TMP216' and 'TMP215'
    "variant": (0.5, -3.0),  # 'TMP215-75' and 'TMP215-55', 'A315-44' and 'A315-59'
    "vendor": (0.5, -2.5),  # a platform that is AMD's ('AMN', 'G1a') is not Intel's ('IRU', 'G1i')
    "year": (0.5, -1.5),
}
# a model's own code ('b5605', 'ux5406sa', 'tmp216', 'fx608jpr'): letters, then 3 to 5 digits, then
# a few more letters. Its start (letters and digits) names the model, the end the configuration.
# the number of a code and the one after its dash ('tmp215-75', 'a315-59', 'anv16-42m'): which model
# of the family. The letters before are not compared (Acer writes 'P416-52' and 'TMP416-52'), nor
# the ones after the second number ('AG16-71P' is 'AG16-71').
VARIANT_RE = re.compile(r"\b[a-z]{1,4}(\d{2,4})-(\d{2})[a-z]?(?![a-z0-9])")
MODEL_CODE_RE = re.compile(r"^([a-z]{1,3})(\d{3,5})[a-z]{0,4}$")
# the facts that a model does not change: a conflict makes it another model (a processor or a
# graphics chip does: Notebookcheck reviewed one configuration of it)
HARD = frozenset({"inches", "generation", "model", "number", "code", "variant", "vendor", "year"})
# words of a name that are what the notebook has, not which model it is
STOP = frozenset(
    "notebook laptop ultrabook windows win home intel amd core ryzen nvidia geforce rtx gtx ssd "
    "ram ddr4 ddr5 lpddr5 lpddr5x fhd wuxga oled touch ips qwerty zoll full hd mit und with black "
    "grey gray silver blue white schwarz grau pc computer".split()
)
# words that tell one chip from another of the same number: 'M5 Pro' and 'M5 Max', 'RTX 5070 Ti'
CHIP_VARIANTS = frozenset("pro max ultra ti super xt plus".split())
APPLE_VARIANTS = frozenset({"pro", "max", "ultra"})  # 'M5', 'M5 Pro' and 'M5 Max' are three chips
GPU_VARIANTS = frozenset({"ti", "super", "xt"})  # so are 'RTX 5070' and 'RTX 5070 Ti'
YEAR_RE = re.compile(r"^20\d\d$")
GENERATION_RE = re.compile(
    r"^g\d{1,2}[a-z]{0,2}$"
)  # 'g6': what 'Gen 6' becomes; HP's 'g1i', 'g1ah'
# the short words that name a model ('e14', 'm5', 'laptop7', 'slim5', '16p'), not a code or a number
MODEL_RE = re.compile(r"^(?:[a-z]\d{1,2}[a-z]?|[a-z]{3,12}\d[a-z]?|\d{2}[a-z])$")
TRAILING_NUMBER_RE = re.compile(r"\d+[a-z]?$")
MODEL_WORD_NAMES = 4  # a word in this many entries' names is a model word ('yoga', 'slim', 'plus')
APPLE_RE = re.compile(r"^m\d$")  # 'm5': too short for the rule below, and what tells the chip
# Lenovo writes the screen size and the platform after the name ('15IRX10', 'V15 G4 AMN'): the
# first letter says whose chip, the number at the end which generation
SIZED_PLATFORM_RE = re.compile(r"^\d{2}([a-z])[a-z]{2,3}(\d{1,2})$")
QUALCOMM_PLATFORM_RE = re.compile(r"^\d{2}q\d[a-z]\d$")  # '14q8x9': Snapdragon X, no generation
BARE_PLATFORM_RE = re.compile(r"^([a-z])[a-z]{2}(\d{1,2})?$")
PLATFORM_VENDORS = {"i": "intel", "a": "amd", "q": "qualcomm"}
NOT_PLATFORMS = frozenset({"qhd", "ips", "air", "aio", "iot", "app", "ice", "all", "add"})
HP_GENERATION_RE = re.compile(r"^g\d{1,2}([a-z]{1,2})$")  # 'g1i' is Intel's, 'g1a' AMD's
# a word that is a configuration of a notebook, not which model it is (see `same_model`)
CONFIG_BASES = frozenset({"ultra", "core", "ryzen", "i", "r", "rtx", "gtx"})
CHIP_WORD_RE = re.compile(r"^(?:i[3579]|r[3579])$")


@dataclass(frozen=True)
class Fact:
    """One figure compared: what idealo says, what Notebookcheck says, and whether they fit."""

    name: str
    idealo: object
    notebookcheck: object
    agrees: bool


@dataclass
class Candidate:  # pylint: disable=too-many-instance-attributes
    """A Notebookcheck entry scored against an idealo product."""

    notebook: Notebook
    score: float
    name_points: float
    left_over: list[str]  # the product's model-like words that are not the entry's
    missing: list[str]  # the entry's words that the product lacks
    code: list[str] = field(default_factory=list)  # retail codes both names have
    facts: list[Fact] = field(default_factory=list)
    code_points: float = 0.0

    @property
    def conflicts(self) -> list[Fact]:
        """The facts that disagree."""
        return [fact for fact in self.facts if not fact.agrees]

    @property
    def hard_conflicts(self) -> list[Fact]:
        """The facts that disagree and that a model does not change."""
        return [fact for fact in self.facts if not fact.agrees and fact.name in HARD]

    @property
    def name_quality(self) -> float:
        """How well the names fit: the words, and the codes both have."""
        return self.name_points + self.code_points


def weight(word: str, vocabulary: frozenset[str] = frozenset()) -> float:
    """A word with a digit names a model ('g6', '16', 'x1'), and so does a word that names models in
    the library ('yoga', 'slim'); another word does so less."""
    return 1.0 if re.search(r"\d", word) or word in vocabulary else 0.5


def size_words(size: dict | None) -> list[str]:
    """{'amount': 16, 'unit': 'GB'} -> ['16gb', '16', 'gb']: how a name writes a size."""
    if not size:
        return []
    amount = f"{size['amount']:g}"
    return [f"{amount}{size['unit'].lower()}", amount, size["unit"].lower()]


def numbered(words: frozenset[str]) -> frozenset[str]:
    """The words with a digit: what a processor or a size is called ('155h', '5080', '16')."""
    return frozenset(w for w in words if re.search(r"\d", w))


def own_words(product: dict) -> frozenset[str]:
    """The words of a product's name that its own specs account for: processor, graphics,
    system, resolution, screen size, memory. They say what the notebook has, not its model."""
    specs = product["specs"]
    display = specs.get("display", {})
    words: set[str] = set()
    for text in (
        specs.get("processor"),
        specs.get("graphics"),
        specs.get("os"),
        display.get("resolution"),
        f"{display['inches']:g}" if "inches" in display else None,
    ):
        words.update(tokens(text or ""))
    if "inches" in display:  # '15.6' is also written '156' and '15'
        words.update({f"{display['inches']:g}".replace(".", ""), str(int(display["inches"]))})
    for key in ("ram", "ssd", "hdd", "video_memory"):
        words.update(size_words(specs.get(key)))
    return frozenset(words)


def chip(text: str | None) -> tuple[set[str], set[str]]:
    """The words that identify a processor or a graphics chip, and its variant words: from
    'Raptor Lake-H i7-13620H' ({'13620h'}, {}) and 'NVIDIA GeForce RTX 5070 Ti' ({'5070'}, {'ti'}).
    Short ones ('i7') are in too many chips to tell one from another."""
    words = tokens(text or "")
    named = {w for w in words if (len(w) >= 3 and re.search(r"\d", w)) or APPLE_RE.match(w)}
    return named, {w for w in words if w in CHIP_VARIANTS}


def chip_fact(name: str, idealo: str | None, notebookcheck: str | None) -> Fact | None:
    """Do the two name the same chip? None when one side does not say, or says no number."""
    ours, theirs = chip(idealo), chip(notebookcheck)
    if not ours[0] or not theirs[0]:
        return None
    shared = ours[0] & theirs[0]
    same = bool(shared)
    if same and any(APPLE_RE.match(w) for w in shared):  # 'M5' is not 'M5 Pro'
        same = ours[1] & APPLE_VARIANTS == theirs[1] & APPLE_VARIANTS
    elif same and name == "gpu":  # 'RTX 5070' is not 'RTX 5070 Ti'
        same = ours[1] & GPU_VARIANTS == theirs[1] & GPU_VARIANTS
    elif same and ours[1] and theirs[1]:  # both name a variant: it must be the same one
        same = ours[1] == theirs[1]
    return Fact(name, idealo, notebookcheck, same)


def platform_vendor(words: set[str], brand: str) -> str | None:
    """Whose chip the platform in a name says: Lenovo's '15IRX10' and 'AMN', HP's 'G1i' and
    'G1a'. None when the name has no platform."""
    for word in sorted(words):
        if word in ("intel", "amd"):  # 'ThinkPad P14s G7 (Intel)'
            return word
        if QUALCOMM_PLATFORM_RE.match(word):
            return "qualcomm"
        if found := SIZED_PLATFORM_RE.match(word):
            return PLATFORM_VENDORS.get(found.group(1))
        if (
            brand == "lenovo"
            and word not in NOT_PLATFORMS
            and (found := BARE_PLATFORM_RE.match(word))
        ):
            if vendor := PLATFORM_VENDORS.get(found.group(1)):
                return vendor
        if brand == "hp" and (found := HP_GENERATION_RE.match(word)):
            if vendor := PLATFORM_VENDORS.get(found.group(1)[0]):
                return vendor
    return None


def processor_vendor(processor: str | None) -> str | None:
    """'AMD Ryzen 7 7840HS' -> 'amd'; None when the product does not say."""
    words = set(tokens(processor or ""))
    for vendor, marks in (
        ("intel", {"intel"}), ("amd", {"amd", "ryzen"}), ("qualcomm", {"qualcomm", "snapdragon"})
    ):  # fmt: skip
        if words & marks:
            return vendor
    return None


def derived_generations(words: set[str], brand: str) -> set[str]:
    """The generation a platform code ends with, as the name writes it: '15irx10' is 'g10'."""
    found = set()
    for word in words:
        if match := SIZED_PLATFORM_RE.match(word):
            found.add(f"g{int(match.group(2))}")
        elif (
            brand == "lenovo"
            and word not in NOT_PLATFORMS
            and (match := BARE_PLATFORM_RE.match(word))
        ):
            if match.group(2) and match.group(1) in PLATFORM_VENDORS:
                found.add(f"g{int(match.group(2))}")
    return found


def is_model_word(word: str) -> bool:
    """A short word that names a model ('e14', 'm5', 'laptop7'): not a generation, not a code, not a
    chip ('ultra9'), not a piece of an order code ('rz09')."""
    return (
        MODEL_RE.match(word) is not None
        and not is_memory(word)  # '16gb' is a size
        and not GENERATION_RE.match(word)
        and TRAILING_NUMBER_RE.sub("", word) not in CONFIG_BASES
    )


def name_fact(
    name: str, kind: Callable[[str], bool], ours: set[str], theirs: set[str]
) -> Fact | None:
    """A fact of the names: the words of a kind ('g6', '2025') that both have must be the same."""
    mine = sorted(w for w in ours if kind(w))
    other = sorted(w for w in theirs if kind(w))
    if not mine or not other:
        return None
    return Fact(name, " ".join(mine), " ".join(other), bool(set(mine) & set(other)))


def model_numbers(words: set[str], chips: frozenset[str]) -> set[str]:
    """The numbers of 3 or 4 digits that name a model ('460', '5550'): not a year, not a chip."""
    return {
        w for w in words if w.isdigit() and 3 <= len(w) <= 4 and w not in chips
        and not YEAR_RE.match(w) and not w.startswith("19")
    }  # fmt: skip


def compare(product: dict, notebook: Notebook) -> list[Fact]:
    """The facts both sides give (those of the names are added by score_candidate)."""
    specs = product["specs"]
    facts: list[Fact] = []
    inches = specs.get("display", {}).get("inches")
    if inches and notebook.inches:
        facts.append(
            Fact(
                "inches", inches, notebook.inches, abs(inches - notebook.inches) <= INCHES_TOLERANCE
            )
        )
    for name, ours, theirs in (
        ("cpu", specs.get("processor"), notebook.cpu),
        ("gpu", specs.get("graphics"), notebook.gpu),
    ):
        if fact := chip_fact(name, ours, theirs):
            facts.append(fact)
    mass = specs.get("weight_kg")
    if mass and notebook.weight_kg:
        gap = abs(mass - notebook.weight_kg) / mass
        if gap <= WEIGHT_AGREE or gap > WEIGHT_CONFLICT:  # in between, neither
            facts.append(Fact("weight", mass, notebook.weight_kg, gap <= WEIGHT_AGREE))
    return facts


def left_over_words(
    theirs: set[str], ours: set[str], own: frozenset[str], vocabulary: frozenset[str]
) -> list[str]:
    """The product's words that name a model and the entry's name lacks: a short word with a digit
    ('g6', 'x1', '16p'), or a word that names models in the library ('yoga', 'slim'); not a code,
    a size, a year, a chip number or something its own specs account for."""
    left = set()
    for word in ours - theirs - own - STOP:
        # 'elitebook6' is the model word 'elitebook' with its number; so is 'laptop7'
        if word in vocabulary or TRAILING_NUMBER_RE.sub("", word) in vocabulary or is_merged(word):
            left.add(word)
        elif (
            re.search(r"\d", word)
            and len(word) <= 4
            and not (word.isdigit() and len(word) >= 3)  # a number of 3 digits or more: a chip
            and not is_memory(word)
            and not YEAR_RE.match(word)
        ):
            left.add(word)
    return sorted(left)


def name_points(
    ours: set[str], theirs: set[str], own: frozenset[str], vocabulary: frozenset[str],
    derived: frozenset[str] = frozenset(),
) -> tuple[float, list[str], list[str]]:  # fmt: skip
    """How much of the entry's name the product's name has: (points, the product's model words
    that the entry's name lacks, the entry's words that the product's name lacks). `derived` is
    the generations the entry's platform codes end with: the product's 'Gen 10' finds '16IRH10'."""
    # a chip number in the entry's name is there if the product has it, and so is a variant that
    # the product's specs say ('Max', 'Ti')
    present = ours | numbered(own) | (own & (APPLE_VARIANTS | GPU_VARIANTS))
    # a year, or a word that only says which platform ('Intel'), costs nothing when it is lacking
    missing = sorted(
        w
        for w in theirs - present
        if w not in STOP and w not in GPU_VARIANTS and not YEAR_RE.match(w) and not is_memory(w)
    )
    left = left_over_words(theirs | derived, ours, own, vocabulary)
    cost = sum(
        CODE_MISSING_COST if is_code(w) or is_platform(w) else weight(w, vocabulary)
        for w in missing
    )
    gain = sum(weight(w, vocabulary) for w in (theirs | derived) & present)
    return gain - cost - EXTRA_COST * len(left), left, missing


def fact_points(fact: Fact) -> float:
    """What a fact adds to the score; a screen size that is the same is worth more than one that
    is within a rounding ('15.6' and '15.60' against '16.00')."""
    if fact.name == "inches" and fact.agrees:
        close = abs(fact.idealo - fact.notebookcheck) <= INCHES_EXACT
        return INCHES_EXACT_POINTS if close else POINTS["inches"][0] / 2
    return POINTS[fact.name][0 if fact.agrees else 1]


def starts_the_code(short: str, long_: str) -> bool:
    """`short` is the family of the model `long_` ('gu605' of 'gu605cw'): the start of it, with
    letters and digits in both, and enough more in `long_` that it is not another model ('phn16' and
    'phn16s' are two). A code of 3 characters needs 4 more."""
    if not long_.startswith(short) or len(short) < 3:
        return False
    more = 4 if len(short) == 3 else 2
    mixed = all(re.search(r"\d", w) and re.search(r"[a-z]", w) for w in (short, long_))
    return mixed and len(long_) >= len(short) + more and (len(short) >= 4 or len(long_) >= 8)


def align_codes(ours: set[str], theirs: set[str]) -> tuple[set[str], set[str], list[str]]:
    """Codes that are the start of one another ('gu605' in idealo, 'gu605cw' in Notebookcheck: the
    family and one of its models) are the same word. -> (ours, theirs, the longer of each pair)."""
    mine, other, aligned = set(ours), set(theirs), []
    for ours_word in sorted(ours - theirs):
        for theirs_word in sorted(theirs - ours):
            short, long_ = sorted((ours_word, theirs_word), key=len)
            if starts_the_code(short, long_):
                mine.add(theirs_word)
                other.add(ours_word)
                aligned.append(long_)
    return mine, other, sorted(set(aligned))


def model_codes(words: set[str]) -> set[tuple[str, str]]:
    """The letters and the number of each model code in a name: 'b5602cba' -> ('b', '5602')."""
    return {(f.group(1), f.group(2)) for w in words if (f := MODEL_CODE_RE.match(w))}


def codes_agree(mine: set[tuple[str, str]], theirs: set[tuple[str, str]]) -> bool:
    """Do the model codes of two names name one model? The number does ('TMP416' is Acer's 'P416',
    'PM1403' ASUS's 'P1403'); a number that ends in 000 is Notebookcheck's way of writing a whole
    family ('16-ak0000' for '16-ak1002nc'), and then the letters do."""
    for letters, number in mine:
        for other_letters, other_number in theirs:
            if number == other_number:
                return True
            if letters == other_letters and "000" in (number[-3:], other_number[-3:]):
                return True
    return False


def variants(name: str) -> set[str]:
    """The family number and variant of every 'TMP215-75' in a name: {'215-75'}."""
    return {f"{f.group(1)}-{f.group(2)}" for f in VARIANT_RE.finditer(model_name(name).lower())}


def name_facts(  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
    product: dict, notebook: Notebook, ours: set[str], theirs: set[str], own: frozenset[str]
) -> list[Fact]:
    """The facts of the names: generation, year, model word, model number, whose platform."""
    brand = product["brand"].lower()
    ours_gen = ours | derived_generations(ours, brand)
    theirs_gen = theirs | derived_generations(theirs, brand)
    chips = frozenset(tokens(f"{notebook.cpu or ''} {notebook.gpu or ''}")) | own
    mine, other = model_numbers(ours, chips), model_numbers(theirs, chips)
    facts = [
        name_fact("generation", GENERATION_RE.match, ours_gen, theirs_gen),
        name_fact("year", YEAR_RE.match, ours, theirs),
        name_fact("model", is_model_word, ours, theirs),
        (
            Fact("number", " ".join(sorted(mine)), " ".join(sorted(other)), bool(mine & other))
            if mine and other
            else None
        ),
    ]
    mine_codes, other_codes = model_codes(ours), model_codes(theirs)
    if mine_codes and other_codes:
        facts.append(
            Fact(
                "code",
                " ".join("".join(c) for c in sorted(mine_codes)),
                " ".join("".join(c) for c in sorted(other_codes)),
                codes_agree(mine_codes, other_codes),
            )
        )
    mine_variants, other_variants = variants(product["name"]), variants(notebook.name)
    if mine_variants and other_variants:
        facts.append(
            Fact(
                "variant",
                " ".join(sorted(mine_variants)),
                " ".join(sorted(other_variants)),
                bool(mine_variants & other_variants),
            )
        )
    whose = processor_vendor(product["specs"].get("processor")) or platform_vendor(ours, brand)
    theirs_whose = platform_vendor(theirs, brand)
    if whose and theirs_whose:
        facts.append(Fact("vendor", whose, theirs_whose, whose == theirs_whose))
    return [fact for fact in facts if fact]


def score_candidate(  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
    product_words: list[str], own: frozenset[str], product: dict, notebook: Notebook,
    notebook_words: list[str], vocabulary: frozenset[str] = frozenset(),
) -> Candidate:  # fmt: skip
    """The score of one entry for the product (see the module's docstring).
    `product_words` and `notebook_words` are the names as tokens, the brand words stripped;
    `vocabulary` is the words that name models in the library."""
    ours, theirs = set(product_words), set(notebook_words)
    ours, theirs, aligned = align_codes(ours, theirs)
    derived = frozenset(derived_generations(theirs, product["brand"].lower()))
    points, left, missing = name_points(ours, theirs, own, vocabulary, derived)
    exact = sorted(w for w in ours & theirs if is_code(w) and w not in aligned)
    code = sorted(set(exact) | set(aligned))
    code_points = CODE_POINTS if exact else CODE_POINTS / 2 if aligned else 0.0
    facts = compare(product, notebook) + name_facts(product, notebook, ours, theirs, own)
    total = points + code_points + sum(fact_points(f) for f in facts)
    return Candidate(
        notebook, round(total, 3), round(points, 3), left, missing, code, facts, code_points
    )


def words_of(name: str, brand_words: frozenset[str]) -> list[str]:
    """A name as tokens without what is sold with it and without the brand words it opens with."""
    return strip_leading(tokens(model_name(name)), brand_words)
