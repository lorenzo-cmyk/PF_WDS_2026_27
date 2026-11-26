"""
The part of a match document that is the matcher's decision, whichever site the product is from:
the figures the decision rests on, the phone and its memory configuration, the phones that came
close. The document's own header (which product it is about, and how it was decided) is each
source's: idealo's in cli.py, Amazon's in ../amazon/matching.py.
"""

from __future__ import annotations

from ..common.tables import cell, memory_cell
from .match import Decision
from .memory import as_doc, configuration
from .pool import Device
from .score import Candidate


def facts(candidate: Candidate, side: str) -> list[dict]:
    """What was compared; `side` is the key of what the product says ('idealo', 'amazon')."""
    return [
        {"name": f.name, side: f.idealo, "gsmarena": f.gsmarena, "agrees": f.agrees}
        for f in candidate.facts
    ]


def summary(candidate: Candidate) -> dict:
    """A phone that came close."""
    device = candidate.device
    return {
        "gsmarena_id": device.gsmarena_id,
        "slug": device.slug,
        "name": device.full_name,
        "score": candidate.score,
    }


def about(candidate: Candidate, side: str) -> dict:
    """The figures of the candidate a decision rests on."""
    return {
        "score": candidate.score,
        "left_over": candidate.left_over,
        "missing": candidate.missing,
        "facts": facts(candidate, side),
    }


def identity(device: Device, product: dict) -> dict:
    """The phone, and which of its datasheet's memory configurations the product is."""
    return {
        "gsmarena_id": device.gsmarena_id,
        "slug": device.slug,
        "gsmarena_name": device.full_name,
        "memory": as_doc(configuration(product, device)),
    }


def decided(decision: Decision, product: dict, side: str) -> dict:
    """Everything in the document that the decision says, but its status."""
    fields: dict = {}
    best = decision.best
    if best:
        fields.update(about(best, side))
        fields["margin"] = None if decision.margin is None else round(decision.margin, 3)
    if decision.status == "matched":
        fields.update(identity(best.device, product))
        fields["confidence"] = decision.confidence
        fields["candidates"] = [summary(c) for c in decision.others]
    else:
        everyone = ([best] if best else []) + decision.others
        fields["candidates"] = [summary(c) for c in everyone]
        if decision.status == "unmatched":
            fields["reason"] = "low_score" if everyone else "no_candidate"
    return fields


def phone_columns(doc: dict) -> dict:
    """The cells of a match document's CSV row that are about the phone it was matched to."""
    slug = doc.get("slug")
    return {
        "confidence": doc.get("confidence", ""),
        "score": doc.get("score", ""),
        "gsmarena_id": doc.get("gsmarena_id", ""),
        "gsmarena_name": cell(doc.get("gsmarena_name", "")),
        "gsmarena_memory": memory_cell(doc.get("memory")),
        "gsmarena_url": f"https://www.gsmarena.com/{slug}.php" if slug else "",
        "reason": doc.get("reason", ""),
    }
