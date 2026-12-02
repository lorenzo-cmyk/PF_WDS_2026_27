"""
Match every idealo product to a GSMArena phone, or say why not.

Each product is scored against the phones of its brand (see score.py). The best candidate is a
match when it scores high enough and clearly beats the next different phone; a close call is
`ambiguous` and goes to a person, and a product with nothing close is `unmatched`. Phones that
differ only by region ('(China)') count as one when the product does not say which it is.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .names import BRAND_ALIASES, model_name, strip_leading, tokens
from .pool import Device
from .score import MODEL_SUFFIXES, Candidate, Vocabulary, score_candidate, shares_name
from .variants import learn_lexicon

ACCEPT = 5.0  # the best candidate must score at least this to be a match
# Below REVIEW a product is unmatched (review.tsv still lists those from REVIEW_FROM, in cli.py)
REVIEW = 3.0
MARGIN = 1.0  # ... and beat the next different phone by this much
SPARSE_ACCEPT, SPARSE_MARGIN = 3.0, 4.0  # a phone far ahead of all the others is a match even when
# little is known about it (a new phone: few facts to agree on), if the name is right
EXACT_ACCEPT = 1.0  # a phone with exactly the product's name needs only this much
# a phone with the product's name is not it if one of these contradicts it
# the regions GSMArena marks a phone with that are the one sold in Italy
IDEALO_REGIONS = frozenset({"global", "europe", "emea"})
CONTRADICTIONS = frozenset({"inches", "battery_mah", "chipset", "generation"})
HIGH_SCORE, HIGH_MARGIN = 8.0, 2.0
MODEL_WORD_NAMES = 60  # a word in this many GSMArena names is a model word (Pro, Ultra, ...)
KEPT = 3  # candidates kept for a close call


@dataclass
class Decision:
    """What the matching says about one product."""

    status: str  # matched | ambiguous | unmatched
    best: Candidate | None
    others: list[Candidate]
    margin: float | None
    confidence: str | None


class Matcher:
    """Matches idealo products against a pool of GSMArena phones."""

    def __init__(self, pool: list[Device], products: list[dict]):
        self.brand_words = self._brand_words(pool, products)
        counts = Counter(w for d in pool for w in set(tokens(d.full_name)))
        model_words = MODEL_SUFFIXES | {w for w, n in counts.items() if n >= MODEL_WORD_NAMES}
        self.vocabulary = Vocabulary(learn_lexicon(products, model_words), frozenset(model_words))
        self.index: dict[str, list[Device]] = defaultdict(list)
        self.words: dict[int, list[str]] = {}
        for device in pool:
            words = tokens(device.full_name)
            self.words[device.gsmarena_id] = strip_leading(words, self.brand_words)
            for word in set(self._lead(words)) | set(tokens(device.brand)):
                self.index[word].append(device)

    @staticmethod
    def _brand_words(pool: list[Device], products: list[dict]) -> frozenset[str]:
        found: set[str] = set()
        for device in pool:
            found.update(tokens(device.brand))
        for product in products:
            found.update(tokens(product["brand"]))
        return frozenset(found)

    def _lead(self, words: list[str]) -> list[str]:
        lead = []
        for word in words:
            if word not in self.brand_words:
                break
            lead.append(word)
        return lead

    def candidates(self, product: dict) -> list[Candidate]:
        """Every phone of the product's brand that shares a model word with it, best first."""
        words = tokens(model_name(product["name"]))
        found: dict[int, Device] = {}
        brand = set(self._lead(words)) | set(tokens(product["brand"]))
        for word in brand | {BRAND_ALIASES[w] for w in brand if w in BRAND_ALIASES}:
            for device in self.index.get(word, ()):
                found[device.gsmarena_id] = device
        mine = strip_leading(words, self.brand_words)
        scored = [
            score_candidate(
                product,
                mine,
                device,
                self.words[device.gsmarena_id],
                self.vocabulary,
            )
            for device in found.values()
            if shares_name(mine, self.words[device.gsmarena_id])
        ]
        return sorted(scored, key=lambda c: (-c.score, region_rank(c)))

    def score_one(self, product: dict, device: Device) -> Candidate:
        """The score of one given phone for the product (for a person's override)."""
        words = strip_leading(tokens(model_name(product["name"])), self.brand_words)
        return score_candidate(
            product,
            words,
            device,
            self.words[device.gsmarena_id],
            self.vocabulary,
        )

    def decide(self, product: dict) -> Decision:
        """Match, ambiguous or unmatched, with the candidates that mattered."""
        ranked = _one_per_model(self.candidates(product), product)
        ranked, by_name = _exact_name_first(ranked)
        if not ranked or (ranked[0].score < REVIEW and not by_name):
            return Decision("unmatched", None, ranked[:KEPT], None, None)
        best, others = ranked[0], ranked[1:]
        margin = best.score - others[0].score if others else None
        if by_name or self._accepted(best, margin):
            high = (
                best.score >= HIGH_SCORE
                and (margin is None or margin >= HIGH_MARGIN)
                and not best.missing  # the whole name of the phone is in the product's
                and not best.unexplained  # and the rest of it is memory, colour, generation
            )
            return Decision(
                "matched", best, others[: KEPT - 1], margin, "high" if high else "medium"
            )
        return Decision("ambiguous", best, others[: KEPT - 1], margin, None)

    @staticmethod
    def _accepted(best: Candidate, margin: float | None) -> bool:
        """Does the best candidate win clearly enough?"""
        lead = margin is None or margin >= MARGIN
        clean = not best.missing and not best.unexplained  # the name is the phone's, and no more
        if best.score >= ACCEPT and lead:
            return True
        return (
            clean and margin is not None and best.score >= SPARSE_ACCEPT and margin >= SPARSE_MARGIN
        )


def _is_exact(candidate: Candidate) -> bool:
    """The phone's name is the product's name (memory and colour aside), and the display, battery,
    chipset and network generation do not contradict it."""
    return (
        not candidate.missing
        and candidate.colour_only
        and candidate.name_points >= 0
        and candidate.score >= EXACT_ACCEPT
        and all(f.agrees for f in candidate.facts if f.name in CONTRADICTIONS)
    )


def _exact_name_first(ranked: list[Candidate]) -> tuple[list[Candidate], bool]:
    """When exactly one phone has the product's name, it is the one, whatever the facts of the
    phones with other names say ('Reno15 F' is not 'Reno15 FS' for having the same battery).
    -> (the candidates with that phone first, whether there was one)."""
    exact = [c for c in ranked if _is_exact(c)]
    if len(exact) != 1:
        return ranked, False
    return [exact[0]] + [c for c in ranked if c is not exact[0]], True


def region_rank(candidate: Candidate) -> int:
    """Which regional version is the better pick for an Italian shop: a global or European one,
    then one with no region in its name, then any other (China, India, ...)."""
    region = candidate.device.region
    if region is None:
        return 1
    return 0 if region in IDEALO_REGIONS else 2


def _one_per_model(ranked: list[Candidate], product: dict) -> list[Candidate]:
    """Phones with the same name are regional versions of one model: keep the best of them,
    preferring the version sold in Italy (see `region_rank`) unless the product says it is a
    regional version, or the better-ranked one scores clearly lower."""
    says_region = bool(product["specs"].get("market"))
    kept: dict[str, Candidate] = {}
    for candidate in ranked:
        key = candidate.device.full_name.lower()
        current = kept.get(key)
        if current is None or (
            not says_region
            and region_rank(candidate) < region_rank(current)
            and candidate.score >= current.score - 0.5
        ):
            kept[key] = candidate
    return sorted(kept.values(), key=lambda c: -c.score)
