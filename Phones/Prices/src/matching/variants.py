"""
What idealo adds to a model's name to make a product: memory sizes, a network generation, a
colour. The colours are not listed anywhere: they are learned from idealo itself, as the words a
product adds to the shorter name of a product with the same display, battery and chipset.
"""

from __future__ import annotations

from collections import Counter

from .names import GENERATION_TOKEN, STORAGE_TOKEN, tokens

MIN_USES = 2  # a word added to at least this many products is a variant word


def _facts(product: dict) -> tuple:
    specs = product["specs"]
    return (
        specs.get("display", {}).get("inches"),
        specs.get("battery_mah"),
        tuple(sorted(tokens(specs.get("chipset", "")))) or None,
        specs.get("camera_mp"),
    )


def same_hardware(first: dict, second: dict) -> bool:
    """The two products agree on every one of display, battery, chipset and camera that both
    give, and on at least two of them."""
    shared = 0
    for one, other in zip(_facts(first), _facts(second)):
        if one is None or other is None:
            continue
        if one != other:
            return False
        shared += 1
    return shared >= 2


def learn_lexicon(
    products: list[dict], model_words: frozenset[str] = frozenset()
) -> frozenset[str]:
    """The words that make a variant of a model, learned from `products` (idealo documents);
    `model_words` (Pro, Ultra, ...) are never one."""
    by_brand: dict[str, list[tuple[list[str], dict]]] = {}
    for product in products:
        by_brand.setdefault(product["brand"], []).append((tokens(product["name"]), product))
    uses: Counter = Counter()
    for items in by_brand.values():
        for words, product in items:
            parents = [
                other
                for other, candidate in items
                if len(other) < len(words)
                and words[: len(other)] == other
                and same_hardware(product, candidate)
            ]
            if parents:
                uses.update(words[len(max(parents, key=len)) :])
    # a bare number is a model word ('Galaxy S24 5'), never a colour
    return frozenset(
        w
        for w, count in uses.items()
        if count >= MIN_USES and not w.isdigit() and w not in model_words
    )


def is_variant_word(word: str, lexicon: frozenset[str]) -> bool:
    """A memory size, a network generation, or a learned colour/edition word."""
    return bool(STORAGE_TOKEN.match(word) or GENERATION_TOKEN.match(word) or word in lexicon)
