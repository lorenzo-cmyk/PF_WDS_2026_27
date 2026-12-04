"""Regression suite for the assistant: scenarios, checks computed against the data, a runner over models.

    python -m phonefinder.regression run -m anthropic/claude-sonnet-4.5,openai/gpt-5 -n 3
    python -m phonefinder.regression run -m test            # no network: a stand-in model, to try the plumbing

From Python:

    from phonefinder.regression import load_scenarios, run_matrix
    report = asyncio.run(run_matrix(store, ["anthropic/claude-sonnet-4.5"], load_scenarios(), n=3))
"""

from .checks import CHECKS, run_checks
from .runner import ScenarioRun, load_scenarios, run_matrix, run_scenario, stale_scenarios, summarize

__all__ = [
    "CHECKS",
    "run_checks",
    "ScenarioRun",
    "load_scenarios",
    "run_matrix",
    "run_scenario",
    "stale_scenarios",
    "summarize",
]
