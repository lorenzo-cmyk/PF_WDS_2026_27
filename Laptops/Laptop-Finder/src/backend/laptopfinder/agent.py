"""The assistant: an LLM with read-only data tools and UI-component tools, as an async stream of
chat events. Used by the web API and by scripts (the regression suite, Evaluation) alike.

    agent = Assistant(store, model_name="anthropic/claude-sonnet-4.5", api_key=...)
    conv = Conversation()
    async for event in agent.run(conv, {"text": "best battery under €300"}):
        ...
    # or, from a script:
    result = agent.run_sync(conv, "best battery under €300")      # result.events, .usage, .tool_calls

The loop, tool schemas, retries, streaming and usage accounting come from Pydantic AI. The
model is anything Pydantic AI accepts: a model name on the configured provider (OpenRouter by default), or a model
object such as TestModel / FunctionModel for tests.
"""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Literal

# pylint: disable=wrong-import-position
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")  # before pydantic_ai is imported

from pydantic import ValidationError
from pydantic_ai import (
    Agent,
    AgentRunResultEvent,
    ModelRetry,
    OutputToolCallEvent,
    RunContext,
    ToolOutput,
)
from pydantic_ai.exceptions import (
    ModelHTTPError,
    ModelQuotaExceededError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
)
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models import Model, infer_model
from pydantic_ai.usage import UsageLimits

from . import components as ui
from . import config
from .opencode import session_settings
from .config import MODEL
from .store import Store
from .turn import Turn

logger = logging.getLogger(__name__)

# The system prompt is two files, read in this order: the role and the way of working (`system.md`) and the curated
# knowledge of laptops (`knowledge.md`: how to read the classes, what the data cannot say), which hold facts
# no tool returns. Evaluation builds its other arms from the same two parts, so the prompt is not copied anywhere.
PROMPTS = Path(__file__).parent / "prompts"
ROLE_PROMPT = (PROMPTS / "system.md").read_text(encoding="utf-8")
KNOWLEDGE_PROMPT = (PROMPTS / "knowledge.md").read_text(encoding="utf-8")
SYSTEM_PROMPT = ROLE_PROMPT + KNOWLEDGE_PROMPT
UNREACHABLE = "Couldn't reach the assistant. Search and filters still work."
NO_CREDIT = "The assistant is out of credit for now. Search and filters still work."
LIMITS = {"request_limit": 64, "total_tokens_limit": 512_000}
TURN_TIMEOUT_S = config.TURN_TIMEOUT_S
# The most a single model response may write, thinking included. OpenRouter holds a request's worst case against
# the key's credit while it runs: without a cap that is the model's whole output window (65,536 tokens for some), and
# a key with a few dollars left refuses every request.
MAX_OUTPUT_TOKENS = 16_000
# The assistant's sampling: the most likely answer every time, so the same question over the same data gets the same
# answer. Set on the assistant's agent, not in make_model: Evaluation's simulated users and extractors share that one.
TEMPERATURE = 0.0
# The history sent with every request: the last turns only, and never more than this much text, so a
# long conversation keeps fitting in a turn's token budget.
MAX_KEPT_TURNS = 8
MAX_HISTORY_CHARS = 150_000


def _turn_starts(messages: list[ModelMessage]) -> list[int]:
    return [
        i
        for i, m in enumerate(messages)
        if isinstance(m, ModelRequest) and any(isinstance(p, UserPromptPart) for p in m.parts)
    ]


def turn_cost(messages: list[ModelMessage]) -> float | None:
    """What the turn's model requests cost in USD, as OpenRouter reports it on each response (`usage.cost`,
    asked for with `openrouter_usage`; Pydantic AI puts it in `provider_details`). None when no response says.
    """
    costs = [
        m.provider_details["cost"]
        for m in messages
        if isinstance(m, ModelResponse) and isinstance((m.provider_details or {}).get("cost"), (int, float))
    ]
    return round(sum(costs), 6) if costs else None


def _history_chars(messages: list[ModelMessage]) -> int:
    """The size of the conversation itself: each request also carries the system prompt, which is sent once per
    request whatever the history is, so it is not counted (it would grow with the prompt and cut the history short)."""
    bare = [dataclasses.replace(m, instructions=None) if isinstance(m, ModelRequest) else m for m in messages]
    return len(ModelMessagesTypeAdapter.dump_json(bare))


def trim_history(messages: list[ModelMessage]) -> list[ModelMessage]:
    """Drops the oldest turns while there are too many or the history is too big. A turn is cut as a
    whole (from one user message to the next), so tool calls and their results stay paired."""
    while True:
        starts = _turn_starts(messages)
        too_many = len(starts) > MAX_KEPT_TURNS
        too_big = len(starts) > 1 and _history_chars(messages) > MAX_HISTORY_CHARS
        if not (too_many or too_big):
            return messages
        logger.debug("history trimmed: dropped the oldest of %d turns", len(starts))
        messages = messages[starts[1] :]


# The tools whose card says what the model wants to say about it: the sentence goes with them. The others that show
# something (`show_chart`, `show_versions`) hand back what they drew, and the model speaks after it has the figures.
SHOWS = frozenset({"show_picks", "compare", "show_table", "show_meter", "ask_range", "ask_choice"})
CHROME = "suggest_followups"  # quick replies: no part of what the model said
# What an answer shows once: some models call the same card again and again until the turn times out.
ONCE = frozenset({"picks", "compare", "table"})
REPEATED = (
    "Already shown in this answer, so not shown again. Your answer is complete: call no more tools, write nothing."
)


class Voice:
    """Which of the model's text reaches the user. A model writes a few words in every step of its tool loop ("I'll
    check the catalogue", "let me search again") and again after a card it has just shown. The prompt asks for none of
    that and not every model obeys, so the app decides, once a step's response is complete, from the tools it called:

    - only data tools (or a chart or the versions, whose figures the model has yet to see): narration, dropped;
    - a card (SHOWS): its text is the card's sentence, kept;
    - no tools: the final answer, kept, unless a card already had its sentence (what follows it is filler);
    - the same words twice: once.
    """

    def __init__(self) -> None:
        self.words: list[str] = []
        self.tools: set[str] = set()
        self.settled = False  # this step has been judged: its remaining tool calls are not a new step
        self.carded = False  # a card has had its sentence in this turn
        self.said: set[str] = set()

    def _step(self) -> None:
        if self.settled:
            self.words, self.tools, self.settled = [], set(), False

    def text(self, s: str) -> None:
        self._step()
        self.words.append(s)

    def tool(self, name: str) -> None:
        self._step()
        self.tools.add(name)

    def call(self, name: str) -> None:
        if not self.settled:  # a tool call that named itself late in the stream
            self.tools.add(name)

    def settle(self) -> str:
        """The step's words to show, once (a step's later tool calls settle nothing); empty for none."""
        if self.settled:
            return ""
        self.settled = True
        words = "".join(self.words).strip()
        tools = self.tools - {CHROME}
        shows = bool(tools & SHOWS)
        # pylint: disable-next=too-many-boolean-expressions
        silent = (tools and not shows) or (not tools and self.carded)  # tools that show nothing, or a card already out
        if not words or words in self.said or silent:
            return ""
        self.said.add(words)
        self.carded = self.carded or shows
        return words


@dataclass
class Conversation:
    """Everything the assistant remembers between turns. Plain data: store it however you like."""

    messages: list[ModelMessage] = field(default_factory=list)
    last_picks: list[str] = field(default_factory=list)
    pending_question: dict | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def dump(self) -> dict:
        return {
            "id": self.id,
            "last_picks": self.last_picks,
            "pending_question": self.pending_question,
            "messages": json.loads(ModelMessagesTypeAdapter.dump_json(self.messages)),
        }

    @classmethod
    def load(cls, d: dict) -> "Conversation":
        return cls(
            ModelMessagesTypeAdapter.validate_python(d["messages"]),
            d.get("last_picks", []),
            d.get("pending_question"),
            d.get("id") or uuid.uuid4().hex,
        )


@dataclass
class Deps:
    store: Store
    context: dict
    emit: Any  # callable(event: dict)
    today: dt.date = field(default_factory=dt.date.today)  # what "this year", "new", "just out" are relative to
    followups: list[str] = field(default_factory=list)
    picks: list[str] = field(default_factory=list)
    tool_calls: list[dict] = field(default_factory=list)
    shown: set[str] = field(default_factory=set)  # the kinds of event this turn has shown

    @property
    def cat(self):
        return self.store.catalogue

    def ui(self, build) -> str:
        """Run a component builder and show its event. A bad call is sent back to the model to fix."""
        ev = _guard(build)()
        if ev["type"] in ONCE and ev["type"] in self.shown:
            return REPEATED
        self.shown.add(ev["type"])
        self.emit(ev)
        if ev["type"] == "picks":
            self.picks = [i["slug"] for i in ev["items"]]
        named = [f"{i['slug']}: {i['version']['label']}, {i['version']['price']}" for i in _shown(ev) if "version" in i]
        return "Shown to the user." + (" Products shown: " + "; ".join(named) + "." if named else "")


def _shown(ev: dict) -> list[dict]:
    """The laptops of a card, a table or a comparison."""
    return ev.get("laptops", []) if ev["type"] == "compare" else ev.get("items", [])


def _guard(fn):
    """A UiError from a builder becomes a ModelRetry: the model sees the message and corrects the call."""

    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except ui.UiError as e:
            logger.debug("refused, sent back to the model: %s", e)
            raise ModelRetry(str(e)) from None

    return wrapper


def _ask(ctx: RunContext[Deps], build) -> dict:
    """Show a question and end the turn. How many to ask is the model's call (the prompt only guides)."""
    ev = _guard(build)()
    ctx.deps.emit(ev)
    return ev


def _ask_range(
    ctx: RunContext[Deps],
    question: str,
    field: ui.RangeField,
    low: float | None = None,
    high: float | None = None,
) -> dict:
    return _ask(ctx, lambda: ui.range_question(question, field, low, high, uuid.uuid4().hex[:8]))


def _ask_choice(ctx: RunContext[Deps], question: str, options: list[ui.Option], multiple: bool = False) -> dict:
    return _ask(ctx, lambda: ui.choice_question(question, options, multiple, uuid.uuid4().hex[:8]))


def sampling_settings(model: Model) -> dict:
    """Temperature 0, unless the model's profile says it takes none: one that reasons with no way to stop (OpenAI's
    gpt-5 and o-series; Pydantic AI would drop it with a warning on every request), or a Claude that refuses sampling
    settings (Opus 4.7 and the 5.5 family answer a request with one with an error). A temperature the model was built
    with (make_model's `settings`) is left to it: the agent's would override it."""
    profile = model.profile
    reasoning = profile.get("openai_supports_reasoning") and (
        profile.get("thinking_enabled_by_default") or not profile.get("openai_supports_reasoning_effort_none")
    )
    refused = profile.get("anthropic_disallows_sampling_settings")
    own = "temperature" in (model.settings or {})
    return {} if reasoning or refused or own else {"temperature": TEMPERATURE}


def build_pydantic_agent(model: Model | str) -> Agent[Deps, str | dict]:
    # A model by name ("test", "openai:gpt-5") is built here, as the agent would: its profile decides the temperature.
    model = infer_model(model) if isinstance(model, str) else model
    # The two questions are output tools: calling one ends the turn, so the assistant stops
    # and waits for the user's answer (the text it wrote before is already streamed).
    agent: Agent[Deps, str | dict] = Agent(
        model,
        deps_type=Deps,
        instructions=SYSTEM_PROMPT,
        model_settings=sampling_settings(model),
        retries=3,
        output_type=[
            str,
            ToolOutput(
                _ask_range,
                name="ask_range",
                description=(
                    "Ask the user for a range with a slider (budget in €, battery in Wh, screen in inches, weight in "
                    "kg); `low` and `high` set the starting position. "
                    "This ends your turn: the answer comes as the next message."
                ),
            ),
            ToolOutput(
                _ask_choice,
                name="ask_choice",
                description=(
                    "Ask the user to pick from two to five options (each a real filter or priority). "
                    "This ends your turn: the answer comes as the next message."
                ),
            ),
        ],
    )

    @agent.instructions
    def page_context(ctx: RunContext[Deps]) -> str:
        # The page context comes from the browser: only slugs that are in the catalogue get through.
        c = ctx.deps.context or {}
        known = ctx.deps.cat.by_slug
        bits = []
        if c.get("slug") in known:
            bits.append(
                f"The user is looking at the datasheet of the laptop with slug {c['slug']!r}; \"this laptop\" means it."
            )
        picks = [s for s in c.get("lastPicks") or [] if s in known]
        if picks:
            bits.append("Laptops you suggested last (slugs): " + ", ".join(picks) + ".")
        n = len(ctx.deps.cat.laptops)
        bits.append(
            f"Today is {ctx.deps.today.isoformat()}. The catalogue has {n:,} laptops, "
            f"with the idealo.it prices of {ctx.deps.cat.snapshot}."
        )
        return " ".join(bits)

    # ---- data tools
    @agent.tool
    def describe_schema(ctx: RunContext[Deps], table: str | None = None) -> str:
        """Describe the queryable tables. With no argument: laptops (one flat row per laptop), skus (each laptop's
        products on idealo.it, with their configuration and price) and the top-level columns of datasheets (the
        full nested records). With a table name ("skus") or a datasheets column name
        (e.g. "specs"): that one."""
        return ctx.deps.store.schema(table)

    @agent.tool
    def run_sql(ctx: RunContext[Deps], sql: str) -> dict:
        """Run one read-only SELECT (DuckDB SQL) on the catalogue and get the rows as JSON (at most 100).
        Aggregate or LIMIT large results."""
        return ctx.deps.store.query(sql).to_json()

    @agent.tool
    def get_datasheet(ctx: RunContext[Deps], slug: str, groups: list[str] | None = None) -> dict:
        """One laptop's datasheet as the app shows it (formatted rows by group), its versions first ("Versions on
        idealo.it": the lowest price of each configuration). Pass `groups` (e.g. ["Display", "Processor"]) to get
        only those."""
        return _guard(ui.datasheet_rows)(ctx.deps.cat, slug, groups)

    # ---- UI tools
    @agent.tool
    def show_picks(ctx: RunContext[Deps], items: list[ui.Pick], more_filters: ui.Filters | None = None) -> str:
        """Show one to three recommended laptops as cards, each with a one-line note. A card's price is the laptop's
        cheapest product, whatever its configuration, unless the pick names a product (`idealo_id`). `more_filters`
        adds a "Show all N in the catalogue" link when more laptops match."""
        return ctx.deps.ui(lambda: ui.picks_event(ctx.deps.cat, items, more_filters))

    @agent.tool
    def compare(ctx: RunContext[Deps], slugs: list[str], versions: list[ui.Version] | None = None) -> str:
        """Compare two or three laptops in a table. Its price is each laptop's cheapest product, unless `versions`
        names the product of that laptop to compare (its price, RAM and storage)."""
        return ctx.deps.ui(lambda: ui.compare(ctx.deps.cat, slugs, versions))

    @agent.tool
    def show_table(
        ctx: RunContext[Deps],
        slugs: list[str],
        sort: ui.SortKey | None = None,
        # pylint: disable-next=redefined-builtin  # the tool's argument name
        dir: Literal["asc", "desc"] = "asc",
        versions: list[ui.Version] | None = None,
    ) -> str:
        """Show up to ten laptops as rows of a sortable table with the key specs. A row's price is the laptop's
        cheapest product, unless `versions` names that laptop's product (its price, RAM and storage)."""
        return ctx.deps.ui(lambda: ui.table_event(ctx.deps.cat, slugs, sort, dir, versions))

    @agent.tool
    def show_meter(ctx: RunContext[Deps], slug: str, field: ui.RangeField) -> str:
        """Show where one laptop sits in the whole catalogue for price, battery, screen or weight."""
        return ctx.deps.ui(lambda: ui.meter_event(ctx.deps.cat, slug, field))

    @agent.tool
    def show_chart(ctx: RunContext[Deps], title: str, sql: str, unit: ui.ChartUnit, note: str | None = None) -> str:
        """Show a bar chart of one SELECT's result: two columns, a label then a number, 2 to 12 rows, in the order
        to draw (sort it). The query runs on the same tables as run_sql, the bars take their values from it, and
        the bars drawn come back to you, to quote.
        `title` says what the bars measure ("Average lowest price by brand"); `note`, optional, what was counted
        ("Laptops with a 120 Hz screen")."""
        drawn: list[dict] = []

        def build() -> dict:
            ev = ui.chart_event(ctx.deps.store, title, sql, unit, note)
            drawn.extend(ev["bars"])
            return ev

        ctx.deps.ui(build)
        return "Shown to the user: " + "; ".join(f"{b['label']}: {b['display']}" for b in drawn)

    @agent.tool
    def show_versions(ctx: RunContext[Deps], slug: str) -> str:
        """Show one laptop's configurations on idealo.it as under its datasheet's price: each with its lowest price
        and its products (colours, editions), each with its own price, offers and a link to its page on idealo.it.
        What was shown comes back to you, to quote."""
        shown: list[dict] = []

        def build() -> dict:
            ev = ui.versions_event(ctx.deps.cat, slug)
            shown.append(ev)
            return ev

        ctx.deps.ui(build)
        return ui.versions_summary(shown[0])

    @agent.tool
    def suggest_followups(ctx: RunContext[Deps], suggestions: list[str]) -> str:
        """Two or three short things the user may want next, shown as quick replies."""
        if ctx.deps.followups:
            return REPEATED
        ctx.deps.followups = [s.strip()[:80] for s in suggestions if s.strip()][:3]
        return "Shown."

    return agent


# ---------------------------------------------------------------------------------------------


def make_model(
    model_name: str | None = None,
    api_key: str | None = None,
    settings: dict | None = None,
    provider: str | None = None,
) -> Model:
    """The model `model_name` (default: LAPTOP_FINDER_MODEL) on `provider` (default: LAPTOP_FINDER_PROVIDER)."""
    name = model_name or MODEL
    provider = provider or config.PROVIDER
    logger.info("model %s on %s", name, provider)  # never the key
    if provider == "ollama":
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.ollama import OllamaProvider

        return OpenAIChatModel(
            name,
            provider=OllamaProvider(base_url=config.OLLAMA_BASE_URL),
            settings={
                "max_tokens": MAX_OUTPUT_TOKENS,
                "extra_body": {
                    "options": {
                        "num_ctx": 12288,
                    }
                },
                **(settings or {}),
            },
        )
    if provider == "alibaba":  # Model Studio: its own key and URL, none of OpenRouter's settings
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.alibaba import AlibabaProvider

        key = api_key or config.alibaba_api_key()
        if not key:
            raise RuntimeError("ALIBABA_API_KEY is not set")
        return OpenAIChatModel(
            name,
            provider=AlibabaProvider(api_key=key, base_url=config.ALIBABA_BASE_URL),
            settings={"max_tokens": MAX_OUTPUT_TOKENS, **(settings or {})},
        )
    if provider == "opencode":  # OpenCode Go: its own key, URL and per-model settings (see opencode.py)
        from .opencode import opencode_model

        return opencode_model(name, api_key, {"max_tokens": MAX_OUTPUT_TOKENS, **(settings or {})})
    if provider != "openrouter":
        raise RuntimeError(f"unknown provider {provider!r}: use one of {', '.join(config.PROVIDERS)}")

    from pydantic_ai.models.openrouter import OpenRouterModel
    from pydantic_ai.providers.openrouter import OpenRouterProvider

    key = api_key or config.openrouter_api_key()
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY is not set")
    s = {
        "max_tokens": MAX_OUTPUT_TOKENS,
        "openrouter_usage": {"include": True},
        # Prompt caching where the model takes the marks (Claude needs them; others cache on their own and get none):
        # the tool definitions, the fixed system prompt (up to the per-turn page context), and the conversation up to
        # its last message, which every further request of a turn's tool loop starts with.
        # Five-minute entries: a turn's requests, and a user's next message, usually come well within that.
        "openrouter_cache_tool_definitions": True,
        "openrouter_cache_instructions": True,
        "openrouter_cache_messages": True,
        "openrouter_provider": {
            "data_collection": config.DATA_COLLECTION,
            **({"zdr": True} if config.ZDR else {}),
        },
        **(settings or {}),
    }
    return OpenRouterModel(
        name,
        provider=OpenRouterProvider(api_key=key, base_url=config.OPENROUTER_BASE_URL, app_title="Laptop Finder"),
        settings=s,
    )


@dataclass
class RunResult:
    events: list[dict]
    text: str
    usage: dict
    tool_calls: list[dict]
    error: str | None = None
    seconds: float = 0.0


def _g(x: Any) -> str:
    try:
        return f"{float(x):g}"
    except TypeError, ValueError, OverflowError:
        return str(x)


def answer_text(answer: dict, pending: dict | None) -> str:
    """The user's answer to a question, in words, when the client did not send its own text."""
    v = answer.get("value")
    q = pending or {}
    if q.get("kind") == "range" and isinstance(v, (list, tuple)) and len(v) == 2:
        field = (q.get("range") or {}).get("field", "price")
        unit = {"price": "€", "battery": " Wh", "screen": '"', "weight": " kg"}.get(field, "")
        lo, hi = v

        def f(x: Any) -> str:
            return f"€{_g(x)}" if unit == "€" else f"{_g(x)}{unit}"

        return f"Between {f(lo)} and {f(hi)}" if lo is not None and hi is not None else f"Range {v}"
    if q.get("kind") == "choice":
        labels = {o["value"]: o["label"] for o in q.get("options", [])}
        vals = v if isinstance(v, list) else [v]
        return ", ".join(labels.get(x, str(x)) if isinstance(x, str) else str(x) for x in vals) or "No preference"
    return str(v)


def log_turn(conv: Conversation, model: str, usage: dict, seconds: float, error: str | None) -> None:
    """One line per turn, to the console: what it cost (tokens in/out; of the input, read from/written to the cache)
    and whether it failed ("ClientGone" when the browser or a proxy closed the stream first). Never what was said: no
    user text, no answer, no tool arguments, and no browser session id (the conversation's own random id, cut).
    """
    logger.info(
        "turn conv=%s model=%s requests=%s tokens=%s/%s cache=%s/%s tools=%s cost=%s seconds=%.1f%s",
        conv.id[:8],
        model,
        usage.get("requests", 0),
        usage.get("input_tokens", 0),
        usage.get("output_tokens", 0),
        usage.get("cache_read_tokens", 0),
        usage.get("cache_write_tokens", 0),
        usage.get("tool_calls", 0),
        "-" if usage.get("cost") is None else f"${usage['cost']:.4f}",
        seconds,
        f" error={error.split('(')[0]}" if error else "",
    )


class Assistant:
    def __init__(
        self,
        store: Store,
        model: Model | str | None = None,
        *,
        model_name: str | None = None,
        api_key: str | None = None,
        settings: dict | None = None,
        limits: dict | None = None,
        today: dt.date | None = None,
    ):
        """`today` is the date the assistant is told each turn: by default the day of the turn (the web app); a script
        that must mean the same whenever it runs (Evaluation) fixes it, to the day of the prices for example.
        """
        self.store = store
        self.today = today
        self.model = model if model is not None else make_model(model_name, api_key, settings)
        self.agent = build_pydantic_agent(self.model)
        self.limits = UsageLimits(**{**LIMITS, **(limits or {})})
        self.model_name = model_name or (
            self.model if isinstance(self.model, str) else getattr(self.model, "model_name", "custom")
        )

    async def run(self, conv: Conversation, turn: Turn | dict, sink: RunResult | None = None) -> AsyncIterator[dict]:
        """One user turn as chat events: typing, text deltas, UI events, then done (or error).
        `turn` is a Turn, or a dict that must validate as one (a bad one is an error event)."""
        t0 = time.monotonic()
        try:
            t = turn if isinstance(turn, Turn) else Turn.model_validate(turn)
        except ValidationError:
            if sink is not None:
                sink.error = "invalid request"
            yield {"type": "error", "message": "The request is not valid."}
            return
        ctx = t.context.model_dump()
        text = (t.text or "").strip()
        if not text and t.answer:
            text = answer_text(t.answer.model_dump(), conv.pending_question)
        conv.pending_question = None
        out: list[dict] = []
        yield {"type": "typing"}
        if not text:
            yield {"type": "done", "suggestions": []}
            return

        queue: list[dict] = []
        deps = Deps(self.store, ctx, queue.append, today=self.today or dt.date.today())
        say = []
        voice = Voice()
        usage: dict = {}
        error = None
        try:
            async with asyncio.timeout(TURN_TIMEOUT_S):
                async with self.agent.run_stream_events(
                    text,
                    deps=deps,
                    message_history=conv.messages,
                    usage_limits=self.limits,
                    model_settings=session_settings(self.model, conv.id) or None,  # OpenCode: its session id
                ) as stream:
                    async for ev in stream:
                        if isinstance(ev, (OutputToolCallEvent, FunctionToolCallEvent, AgentRunResultEvent)):
                            # The model's response is complete: only now can its text be judged (see Voice).
                            if not isinstance(ev, AgentRunResultEvent):
                                voice.call(ev.part.tool_name)
                            if words := voice.settle():
                                words = ("\n\n" if say else "") + words  # a later step's words: a new paragraph
                                say.append(words)
                                yield {"type": "text", "delta": words}
                        if isinstance(ev, PartStartEvent) and isinstance(ev.part, TextPart):
                            voice.text(ev.part.content)
                        elif isinstance(ev, PartStartEvent) and isinstance(ev.part, ToolCallPart):
                            voice.tool(ev.part.tool_name)
                        elif isinstance(ev, PartDeltaEvent) and isinstance(ev.delta, TextPartDelta):
                            voice.text(ev.delta.content_delta)
                        elif isinstance(ev, (OutputToolCallEvent, FunctionToolCallEvent)):
                            logger.debug("tool call: %s", ev.part.tool_name)  # the name only, never its arguments
                            deps.tool_calls.append(
                                {
                                    "id": ev.part.tool_call_id,
                                    "tool": ev.part.tool_name,
                                    "args": ev.part.args_as_dict(),
                                }
                            )
                        elif isinstance(ev, FunctionToolResultEvent):
                            rec = next(
                                (
                                    c
                                    for c in reversed(deps.tool_calls)
                                    if c.get("id") == getattr(ev.part, "tool_call_id", None)
                                ),
                                {},
                            )
                            res = getattr(ev.part, "content", None)
                            rec["result"] = res if isinstance(res, (str, dict, list)) else str(res)
                        elif isinstance(ev, AgentRunResultEvent):
                            res = ev.result
                            conv.messages = trim_history(res.all_messages())
                            u = res.usage
                            usage = {
                                "requests": u.requests,
                                "input_tokens": u.input_tokens,
                                "output_tokens": u.output_tokens,
                                "tool_calls": u.tool_calls,
                                "cache_read_tokens": u.cache_read_tokens,
                                "cache_write_tokens": u.cache_write_tokens,
                                "cost": turn_cost(res.new_messages()),
                            }
                        while queue:
                            e = queue.pop(0)
                            out.append(e)
                            yield e
        except ModelQuotaExceededError as e:  # the key's credit: retrying won't help, and the user should know why
            logger.warning("assistant turn failed: %r", e)
            error = repr(e)
            yield {"type": "error", "message": NO_CREDIT}
        except (
            ModelHTTPError,
            UnexpectedModelBehavior,
            UsageLimitExceeded,
            TimeoutError,
            OSError,
        ) as e:
            logger.warning("assistant turn failed: %r", e)
            error = repr(e)
            yield {"type": "error", "message": UNREACHABLE}
        except asyncio.CancelledError, GeneratorExit:
            error = "ClientGone()"  # the browser left (or the proxy cut it off): the turn stops here
            raise
        # pylint: disable-next=broad-exception-caught  # never leave the stream hanging
        except Exception as e:
            logger.exception("assistant turn crashed")
            error = repr(e)
            yield {"type": "error", "message": UNREACHABLE}
        else:
            if deps.picks:
                conv.last_picks = deps.picks
            q = next((e for e in out if e["type"] == "question"), None)
            conv.pending_question = q
            yield {"type": "done", "suggestions": [] if q else deps.followups}
        finally:
            seconds = time.monotonic() - t0
            log_turn(conv, self.model_name, usage, seconds, error)
            if sink is not None:
                sink.events = out
                sink.text = "".join(say)
                sink.usage = usage
                sink.tool_calls = deps.tool_calls
                sink.error = error
                sink.seconds = seconds

    def run_sync(self, conv: Conversation, text: str, context: dict | None = None) -> RunResult:
        """For scripts: one turn, all events collected."""

        async def go() -> RunResult:
            res = RunResult([], "", {}, [])
            events = [e async for e in self.run(conv, {"text": text, "context": context or {}}, res)]
            res.events = events
            return res

        return asyncio.run(go())
