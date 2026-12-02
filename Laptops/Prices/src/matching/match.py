"""
Match every idealo product to a Notebookcheck entry, or say why not.

Each product is scored against the entries of its brand (see score.py). The best candidate is a
match when it scores high enough and clearly beats the next one; a close call is `ambiguous` and
goes to a person, and a product with nothing close is `unmatched`: Notebookcheck reviews a part
of the notebooks idealo sells, so most unmatched products are simply not reviewed.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .names import MANUFACTURERS, is_code, is_memory, is_platform, tokens
from .pool import Notebook
from .score import (
    CHIP_WORD_RE,
    CODE_MISSING_COST,
    CONFIG_BASES,
    GPU_VARIANTS,
    LENOVO_SIZE_RE,
    MODEL_WORD_NAMES,
    STOP,
    TRAILING_NUMBER_RE,
    YEAR_RE,
    Candidate,
    align_codes,
    own_words,
    score_candidate,
    words_of,
)

ACCEPT = 3.0  # the best candidate must score at least this to be a match
# Below REVIEW a product is unmatched (review.tsv still lists those from REVIEW_FROM, in cli.py)
REVIEW = 1.0
MARGIN = 1.0  # ... and beat the next entry by this much
NAME_MATCH = 1.5  # ... and its name must be this good: the facts choose between names, they do not
# make one (two 14-inch notebooks with the same chip agree on every fact)
NAME_REVIEW = 0.5  # below this the name is not close enough to be worth a look at all
# a name that is the whole of the entry's, with nothing of the product's left over, is a match even
# when the score falls short (a processor that Notebookcheck did not review) or the name is short
EXACT_NAME = 1.0
HIGH_SCORE, HIGH_MARGIN, HIGH_NAME = 6.0, 2.0, 2.5
# an entry whose name is this much worse than the best's is no rival: its score is the facts', not
# the name's (a ThinkBook 14 with the same chip and weight as the ThinkPad E14 asked for)
RIVAL_NAME_GAP = 1.0
KEPT = 3  # candidates kept for a close call


@dataclass
class Decision:
    """What the matching says about one product."""

    status: str  # matched | ambiguous | unmatched
    best: Candidate | None
    others: list[Candidate]
    margin: float | None
    confidence: str | None


def manufacturer_key(name: str) -> str:
    """'GigaByte' and 'Gigabyte' are one manufacturer: the words of its name, joined."""
    return "".join(tokens(name))


def config_word(word: str) -> bool:
    """A word that says how a notebook is configured, not which model it is: an order code, a year,
    a size, a chip. A platform ('IRU', '15AMN7', '16AHP9') is not one: it is other hardware, and
    the screen size is in it."""
    return (
        (is_code(word) and not LENOVO_SIZE_RE.match(word))
        or is_memory(word)
        or bool(YEAR_RE.match(word) or CHIP_WORD_RE.match(word))
        or word in STOP
        or word in GPU_VARIANTS
        or (word.isdigit() and len(word) >= 3)
        or TRAILING_NUMBER_RE.sub("", word) in CONFIG_BASES
    )


def exact(candidate: Candidate) -> bool:
    """The entry's name is the product's: nothing of the product's model left over, and of the
    entry's only a code or a platform missing (the facts say whose platform it is). What the
    other words are worth is at least EXACT_NAME."""
    codes = [w for w in candidate.missing if is_code(w) or is_platform(w)]
    words = candidate.name_points + CODE_MISSING_COST * len(codes)
    return len(codes) == len(candidate.missing) and not candidate.left_over and words >= EXACT_NAME


class Matcher:
    """Matches idealo products against a pool of Notebookcheck entries."""

    def __init__(self, pool: list[Notebook], products: list[dict]):
        found: set[str] = set()
        for notebook in pool:
            found.update(tokens(notebook.manufacturer))
        for product in products:
            found.update(tokens(product["brand"]))
        self.brand_words = frozenset(found)
        self.by_manufacturer: dict[str, list[Notebook]] = defaultdict(list)
        self.words: dict[int, list[str]] = {}
        for notebook in pool:
            self.by_manufacturer[manufacturer_key(notebook.manufacturer)].append(notebook)
            self.words[notebook.nbc_id] = words_of(notebook.name, self.brand_words)
        # 'legion5' counts for 'legion': the number is stuck to the word, not part of its name
        counts = Counter(
            base
            for words in self.words.values()
            for base in {TRAILING_NUMBER_RE.sub("", w) for w in words}
        )
        self.vocabulary = frozenset(
            w
            for w, n in counts.items()
            if n >= MODEL_WORD_NAMES and w.isalpha() and len(w) >= 3 and w not in STOP
        )

    def same_model(self, first: Candidate, second: Candidate) -> bool:
        """Two entries that differ only in how the notebook was configured ('UX5406' and
        'UX5406 Core Ultra 9', 'T14s G6' and 'T14s Gen 6 21N10007GE') are one model."""
        one, other = set(self.words[first.notebook.nbc_id]), set(self.words[second.notebook.nbc_id])
        one, other, _ = align_codes(one, other)  # 'ux5406' is the family of 'ux5406sa'
        return all(config_word(w) for w in one ^ other)

    def pool_of(self, product: dict) -> list[Notebook]:
        """The entries listed under the product's manufacturer."""
        key = manufacturer_key(product["brand"])
        return [n for k in MANUFACTURERS.get(key, (key,)) for n in self.by_manufacturer.get(k, ())]

    def candidates(self, product: dict) -> list[Candidate]:
        """Every entry of the product's brand that shares a word of its name, best first."""
        mine = words_of(product["name"], self.brand_words)
        own = own_words(product)
        wanted = set(mine)
        scored = [
            score_candidate(mine, own, product, n, self.words[n.nbc_id], self.vocabulary)
            for n in self.pool_of(product)
            if wanted & set(self.words[n.nbc_id])
        ]
        return sorted(scored, key=lambda c: (-c.score, -c.notebook.year, c.notebook.nbc_id))

    def score_one(self, product: dict, notebook: Notebook) -> Candidate:
        """The score of one given entry for the product (for a person's override)."""
        return score_candidate(
            words_of(product["name"], self.brand_words),
            own_words(product),
            product,
            notebook,
            self.words[notebook.nbc_id],
            self.vocabulary,
        )

    def decide(self, product: dict) -> Decision:
        """Match, ambiguous or unmatched, with the candidates that mattered.

        Only entries no fact a model keeps (screen size, generation, model word, platform) rules out
        compete: an entry that is another model is never offered, however well the rest fits."""
        ranked = self.candidates(product)
        plausible = [c for c in ranked if not c.hard_conflicts]
        if not plausible or plausible[0].score < REVIEW or plausible[0].name_quality < NAME_REVIEW:
            return Decision("unmatched", None, ranked[:KEPT], None, None)
        best, others = plausible[0], plausible[1:]
        # entries that are the same model as the best (a second review of it, another configuration)
        # are not a rival: the margin is to the first entry that is another model
        rivals = [
            c
            for c in others
            if c.name_quality >= best.name_quality - RIVAL_NAME_GAP and not self.same_model(best, c)
        ]
        margin = best.score - rivals[0].score if rivals else None
        named = best.name_quality >= NAME_MATCH or exact(best)
        scored = best.score >= ACCEPT or exact(best)
        if named and scored and (margin is None or margin >= MARGIN):
            high = (
                best.score >= HIGH_SCORE
                and best.name_quality >= HIGH_NAME
                and (margin is None or margin >= HIGH_MARGIN)
                and not best.missing  # the whole name of the entry is in the product's
                and not best.conflicts
            )
            return Decision(
                "matched", best, others[: KEPT - 1], margin, "high" if high else "medium"
            )
        # what is offered besides the best are the entries that are another model, then the rest:
        # a second review of the best is no alternative, and the pages to download come from here
        alternatives = rivals + [c for c in others if c not in rivals]
        return Decision("ambiguous", best, alternatives[: KEPT - 1], margin, None)
