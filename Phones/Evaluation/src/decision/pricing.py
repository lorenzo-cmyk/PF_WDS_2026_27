"""The equivalent list price of what an interface read and wrote: its tokens at a price list (`pricing.json`, dollars
per million tokens). A subscription such as OpenCode Go bills nothing per call and reports no cost, so the records
have none; this is what the same tokens would cost at the list, request by request (the saved conversation has the
usage of each, with its time). A request over a tier's threshold is priced by the tier, and one made in the peak hours
by the peak price; a model of no list has no cost (`None`), a free one costs 0."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

PRICES = ("input", "output", "cache_read", "cache_write")


class Pricing:
    def __init__(self, data: dict):
        self.source = data.get("source")
        self.retrieved = data.get("retrieved")
        self.models: dict[str, dict] = data["models"]

    @classmethod
    def load(cls, path: Path) -> "Pricing | None":
        """The list in `path`, or None where there is none."""
        if not path.exists():
            return None
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    @staticmethod
    def _peak(rule: dict, when: str | None) -> bool:
        if not when:
            return False
        at = datetime.fromisoformat(when.replace("Z", "+00:00"))
        return at.weekday() in rule["days"] and any(a <= at.hour < b for a, b in rule["hours"])

    def rates(self, model: str, input_tokens: int, when: str | None = None) -> dict | None:
        """The prices ($ per million) of one request of `model` with that many input tokens, made at `when` (UTC)."""
        entry = self.models.get(model)
        if entry is None:
            return None
        rates = {k: entry[k] for k in PRICES}
        for tier in sorted(entry.get("tiers", []), key=lambda t: t["over"]):
            if input_tokens > tier["over"]:
                rates = {k: tier[k] for k in PRICES}
        if entry.get("peak") and self._peak(entry["peak"], when):
            rates = {k: entry["peak"][k] for k in PRICES}
        return rates

    def request_cost(self, model: str, usage: dict, when: str | None = None) -> float | None:
        """One request: what it read uncached, from the cache and wrote to it, and what it wrote out (reasoning too)."""
        total = usage.get("input_tokens", 0)
        rates = self.rates(model, total, when)
        if rates is None:
            return None
        read, wrote = usage.get("cache_read_tokens") or 0, usage.get("cache_write_tokens") or 0
        fresh = max(total - read - wrote, 0)
        write_price = rates["input"] if rates["cache_write"] is None else rates["cache_write"]
        return (
            fresh * rates["input"]
            + read * rates["cache_read"]
            + wrote * write_price
            + (usage.get("output_tokens") or 0) * rates["output"]
        ) / 1e6

    def cost(self, r: dict) -> float | None:
        """The list price of a dialogue's interface: the sum of its requests, from the saved conversation, else from the
        totals of `interface_usage` as one request. None for a model with no list, or a dialogue with no usage."""
        model = r["arm"].split(":", 1)[-1]
        if model not in self.models:
            return None
        sent = [
            m
            for m in (r.get("messages") or {}).get("interface") or []
            if isinstance(m, dict) and m.get("kind") == "response" and m.get("usage")
        ]
        if sent:
            return sum(
                self.request_cost(model, m["usage"], m.get("request_timestamp") or m.get("timestamp"))  # type: ignore
                for m in sent
            )
        usage = r.get("interface_usage") or {}
        return self.request_cost(model, usage) if usage.get("input_tokens") is not None else None
