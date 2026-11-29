"""
The part of a match document that is the matcher's decision: the figures it rests on, the entry,
the entries that came close. The document's own header (which product it is about, and how it
was decided) is cli.py's.
"""

from __future__ import annotations

from .match import Decision
from .pool import Notebook
from .score import Candidate


def facts(candidate: Candidate) -> list[dict]:
    """What was compared."""
    return [
        {"name": f.name, "idealo": f.idealo, "notebookcheck": f.notebookcheck, "agrees": f.agrees}
        for f in candidate.facts
    ]


def summary(candidate: Candidate) -> dict:
    """An entry that came close."""
    notebook = candidate.notebook
    return {
        "nbc_id": notebook.nbc_id,
        "url": notebook.url,
        "name": notebook.name,
        "score": candidate.score,
    }


def about(candidate: Candidate) -> dict:
    """The figures of the candidate a decision rests on."""
    return {
        "score": candidate.score,
        "name_points": candidate.name_points,
        "left_over": candidate.left_over,
        "missing": candidate.missing,
        "code": candidate.code,
        "facts": facts(candidate),
    }


def identity(notebook: Notebook) -> dict:
    """The entry a product was matched to."""
    return {
        "nbc_id": notebook.nbc_id,
        "url": notebook.url,
        "nbc_name": notebook.name,
        "nbc_date": notebook.date,
    }


def decided(decision: Decision) -> dict:
    """Everything in the document that the decision says, but its status."""
    fields: dict = {}
    best = decision.best
    if best:
        fields.update(about(best))
        fields["margin"] = None if decision.margin is None else round(decision.margin, 3)
    if decision.status == "matched":
        fields.update(identity(best.notebook))
        fields["confidence"] = decision.confidence
        fields["candidates"] = [summary(c) for c in decision.others]
    else:
        everyone = ([best] if best else []) + decision.others
        fields["candidates"] = [summary(c) for c in everyone]
        if decision.status == "unmatched":
            fields["reason"] = "low_score" if everyone else "no_candidate"
    return fields
