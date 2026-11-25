"""What every stage does to the documents it writes: drop what is not given, validate with the
Pydantic model, say what is wrong."""

from __future__ import annotations

import json
import logging

from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)


def prune(v, flags: frozenset[str] | set[str]):
    """Drop what the page does not give: null values, empty lists/objects, and flags
    that are false. A field is either absent or set, never null."""
    if isinstance(v, dict):
        v = {k: prune(x, flags) for k, x in v.items()}
        return {
            k: x
            for k, x in v.items()
            if x is not None and x not in ([], {}) and not (k in flags and x is False)
        }
    if isinstance(v, list):
        return [prune(x, flags) for x in v]
    return v


def validate(docs: list[dict], model: type[BaseModel], label: str) -> tuple[list[dict], list[str]]:
    """Every document through its model, which must not change it. `label` names the kind in the
    messages. -> (the documents as the model dumps them, in field order; error messages)."""
    valid, errors = [], []
    for doc in docs:
        key = (
            doc.get("id")
            or doc.get("idealo_id")
            or doc.get("asin")
            or doc.get("file")
            or doc.get("key")
        )
        try:
            dumped = model.model_validate(doc).model_dump(by_alias=True, exclude_none=True)
        except ValidationError as error:
            logger.debug("%s %s is invalid: %s", label, key, error)
            errors.append(f"{label} {key}: {error}")
            continue
        if json.dumps(dumped, sort_keys=True) != json.dumps(doc, sort_keys=True):
            logger.debug("%s %s was changed by the model", label, key)
            errors.append(f"{label} {key}: changed by the model (types coerced?)")
        valid.append(dumped)
    return valid, errors


def report_validation(errors: list[str], what: str) -> bool:
    """Print the validation errors of a run (the first twenty); True when there are any."""
    print(f"validation errors ({what}): {len(errors)}")
    for error in errors[:20]:
        print("  ", error)
    if errors:
        print("nothing written")
    return bool(errors)
