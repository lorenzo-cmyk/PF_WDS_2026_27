// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChatProvider, useChat } from "@/components/app/ChatProvider";
import { UNREACHABLE, type ChatEvent } from "@/lib/chat";
import { cardOf, controlled, installFetch, question, streamOf } from "./helpers/chat-fixtures";

const wrapper = ({ children }: { children: ReactNode }) => <ChatProvider>{children}</ChatProvider>;
const setup = () => renderHook(() => useChat(), { wrapper });
const texts = (r: ReturnType<typeof setup>) =>
  r.result.current.items.map((i) =>
    i.kind === "user" ? "U:" + i.text : i.kind === "assistant" ? "A:" + i.text : i.kind,
  );

beforeEach(() => sessionStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("useChat", () => {
  it("must be used inside the provider", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => renderHook(() => useChat())).toThrow("useChat outside ChatProvider");
  });
});

describe("ChatProvider: loading", () => {
  it("reads the catalogue's size, its facets and the assistant's mode", async () => {
    installFetch({ info: () => new Response(JSON.stringify({ mode: "stub" })) });
    const r = setup();
    await waitFor(() => expect(r.result.current.catalogueSize).toBe(2295));
    expect(r.result.current.facets).toBeTruthy();
    await waitFor(() => expect(r.result.current.mode).toBe("stub"));
    expect(r.result.current.open).toBe(false);
  });

  it("survives a backend that is down", async () => {
    installFetch({
      phones: () => Promise.reject(new Error("down")),
      info: () => Promise.reject(new Error("down")),
    });
    const r = setup();
    await act(async () => {});
    expect(r.result.current.catalogueSize).toBeNull();
    expect(r.result.current.mode).toBeNull();
  });
});

describe("ChatProvider: a turn", () => {
  it("streams text, then picks (fetching their cards once), then done with suggestions", async () => {
    const live = controlled();
    const srv = installFetch({ chat: () => live.response });
    const r = setup();
    act(() => r.result.current.setPage({ slug: "acme-one", name: "One" }));
    act(() => r.result.current.sendText("hello"));
    expect(r.result.current.busy).toBe(true);
    expect(texts(r)).toEqual(["U:hello", "A:"]);
    await waitFor(() => expect(srv.chats.length).toBe(1));
    expect(srv.chats[0]).toMatchObject({ text: "hello", context: { slug: "acme-one", lastPicks: [] } });
    expect(typeof srv.chats[0].session).toBe("string");
    expect(srv.chats[0].resume).toBe(false);

    await act(async () => {
      live.push({ type: "typing" });
      live.push({ type: "text", delta: "Try " });
      live.push({ type: "text", delta: "these" });
      live.push({
        type: "picks",
        items: [
          { slug: "a", note: "n" },
          { slug: "b", note: "m" },
        ],
        more: { count: 9, href: "/?q=x" },
      });
      live.push({ type: "done", suggestions: ["Cheaper"] });
      live.end();
    });
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    expect(texts(r)).toEqual(["U:hello", "A:Try these"]);
    const a = r.result.current.items[1];
    expect(a.kind === "assistant" && a.picks?.length).toBe(2);
    expect(a.kind === "assistant" && a.more).toEqual({ count: 9, href: "/?q=x" });
    expect(r.result.current.suggestions).toEqual(["Cheaper"]);
    await waitFor(() => expect(Object.keys(r.result.current.cards)).toEqual(["a", "b"]));
    expect(srv.cards).toEqual([["a", "b"]]);

    // The next turn carries the last picks, and the same session.
    act(() => r.result.current.sendText("more"));
    await waitFor(() => expect(srv.chats.length).toBe(2));
    expect(srv.chats[1].context?.lastPicks).toEqual(["a", "b"]);
    expect(srv.chats[1].session).toBe(srv.chats[0].session);
    expect(srv.chats[1].resume).toBe(true);
    expect(srv.cards.length).toBe(1);
  });

  it("puts questions and tables below, starts a new message for later text, and drops empty ones", async () => {
    const events: ChatEvent[] = [
      { type: "typing" },
      question(),
      { type: "text", delta: "After" },
      { type: "compare", phones: [], rows: [] },
      { type: "table", items: [] },
      {
        type: "meter",
        slug: "s",
        brand: "A",
        name: "B",
        label: "L",
        value: "v",
        at: 1,
        min: 0,
        max: 2,
        bins: [1],
        sentence: "s",
      },
      { type: "combos", slug: "s", brand: "A", name: "B", capabilities: {} },
      { type: "versions", slug: "s", brand: "A", name: "B", href: "/phone/s", versions: [] },
      { type: "chart", title: "T", bars: [] },
      { type: "done" },
    ];
    installFetch({ chat: () => streamOf(events) });
    const r = setup();
    act(() => r.result.current.sendText("go"));
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    expect(texts(r)).toEqual([
      "U:go",
      "question",
      "A:After",
      "compare",
      "table",
      "meter",
      "combos",
      "versions",
      "chart",
    ]);
  });

  it("answers a question: marks it answered and sends the answer with its context", async () => {
    const q = question({ context: { step: 1 } });
    const srv = installFetch({
      chat: (req) =>
        streamOf(req.answer ? [{ type: "text", delta: "Thanks" }, { type: "done" }] : [q, { type: "done" }]),
    });
    const r = setup();
    act(() => r.result.current.sendText("help"));
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    const item = r.result.current.items.find((i) => i.kind === "question")!;
    act(() => r.result.current.answer(q, "a", "Apple", item.id));
    await waitFor(() => expect(srv.chats.length).toBe(2));
    expect(srv.chats[1]).toMatchObject({
      text: "Apple",
      answer: { questionId: "q1", value: "a", context: { step: 1 } },
    });
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    const after = r.result.current.items.find((i) => i.kind === "question");
    expect(after && after.kind === "question" && after.answered).toBe(true);
    expect(texts(r).slice(-2)).toEqual(["U:Apple", "A:Thanks"]);
  });
});

describe("ChatProvider: failures", () => {
  it("shows an error from the server and retries the same turn", async () => {
    let n = 0;
    const srv = installFetch({
      chat: () =>
        streamOf(
          n++ === 0
            ? [{ type: "error", message: "Model overloaded" }]
            : [{ type: "text", delta: "ok" }, { type: "done" }],
        ),
    });
    const r = setup();
    act(() => r.result.current.sendText("hi"));
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    const bad = r.result.current.items[1];
    expect(bad.kind === "assistant" && bad.error).toBe("Model overloaded");
    act(() => r.result.current.retry(bad.id));
    await waitFor(() => expect(srv.chats.length).toBe(2));
    expect(srv.chats[1].text).toBe("hi");
    await waitFor(() => expect(texts(r)).toEqual(["U:hi", "A:ok"]));
  });

  it("an error after the reply started keeps its words; retry replaces the whole failed turn", async () => {
    let n = 0;
    const srv = installFetch({
      chat: () =>
        streamOf(
          n++ === 0
            ? [
                { type: "text", delta: "Here are" },
                { type: "meter", slug: "a" } as unknown as ChatEvent,
                { type: "error", message: "Model overloaded" },
              ]
            : [{ type: "text", delta: "ok" }, { type: "done" }],
        ),
    });
    const r = setup();
    act(() => r.result.current.sendText("hi"));
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    expect(texts(r)).toEqual(["U:hi", "A:Here are", "meter", "A:Model overloaded"]);
    const bad = r.result.current.items[3];
    act(() => r.result.current.retry(bad.id));
    await waitFor(() => expect(srv.chats.length).toBe(2));
    await waitFor(() => expect(texts(r)).toEqual(["U:hi", "A:ok"]));
  });

  it("an error with no message, or a network failure, says the assistant is unreachable", async () => {
    installFetch({ chat: () => streamOf([{ type: "error", message: "" }]) });
    const r = setup();
    act(() => r.result.current.sendText("hi"));
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    expect(texts(r)).toEqual(["U:hi", "A:" + UNREACHABLE]);
    cleanup();
    sessionStorage.clear();

    installFetch({ chat: () => Promise.reject(new TypeError("Failed to fetch")) });
    const r2 = setup();
    act(() => r2.result.current.sendText("hi"));
    await waitFor(() => expect(r2.result.current.busy).toBe(false));
    expect(texts(r2)).toEqual(["U:hi", "A:" + UNREACHABLE]);
  });

  it("retry ignores an unknown item and one that has nothing to retry", async () => {
    const srv = installFetch();
    const r = setup();
    act(() => r.result.current.sendText("hi"));
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    act(() => r.result.current.retry("nope"));
    act(() => r.result.current.retry(r.result.current.items[0].id));
    expect(srv.chats.length).toBe(1);
  });

  it("a card request that fails is asked again with the next update", async () => {
    let fail = true;
    const srv = installFetch({
      cards: (slugs) =>
        fail ? Promise.resolve(new Response(null, { status: 500 })) : new Response(JSON.stringify(slugs.map(cardOf))),
      chat: () => streamOf([{ type: "picks", items: [{ slug: "a", note: "" }] }, { type: "done" }]),
    });
    const r = setup();
    act(() => r.result.current.sendText("one"));
    await waitFor(() => expect(srv.cards.length).toBe(1));
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    fail = false;
    act(() => r.result.current.sendText("two"));
    await waitFor(() => expect(r.result.current.cards.a).toBeTruthy());
  });
});

describe("ChatProvider: aborting", () => {
  it("a new message aborts the running one, whose late events are ignored", async () => {
    const lives: ReturnType<typeof controlled>[] = [];
    installFetch({
      chat: (_req, init) => {
        const c = controlled(init.signal);
        lives.push(c);
        return c.response;
      },
    });
    const r = setup();
    act(() => r.result.current.sendText("first"));
    await waitFor(() => expect(lives.length).toBe(1));
    act(() => r.result.current.sendText("second"));
    await waitFor(() => expect(lives.length).toBe(2));
    await act(async () => {
      try {
        lives[0].push({ type: "text", delta: "STALE" });
      } catch {
        /* already errored by the abort */
      }
      lives[1].push({ type: "text", delta: "fresh" });
      lives[1].push({ type: "done" });
      lives[1].end();
    });
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    expect(texts(r).join("|")).not.toContain("STALE");
    expect(texts(r).join("|")).toContain("A:fresh");
    expect(texts(r).join("|")).not.toContain(UNREACHABLE);
    expect(texts(r)).toEqual(["U:first", "U:second", "A:fresh"]); // no empty bubble left from the first turn
    expect(r.result.current.items.some((i) => i.kind === "assistant" && i.typing)).toBe(false);
  });

  it("a turn cut off after its first words keeps them and stops typing", async () => {
    const lives: ReturnType<typeof controlled>[] = [];
    installFetch({
      chat: (_req, init) => {
        const c = controlled(init.signal);
        lives.push(c);
        return c.response;
      },
    });
    const r = setup();
    act(() => r.result.current.sendText("first"));
    await waitFor(() => expect(lives.length).toBe(1));
    await act(async () => lives[0].push({ type: "text", delta: "Looking" }));
    await waitFor(() => expect(texts(r)).toEqual(["U:first", "A:Looking"]));
    act(() => r.result.current.sendText("second"));
    await waitFor(() => expect(lives.length).toBe(2));
    const old = r.result.current.items[1];
    expect(old.kind === "assistant" && old.typing).toBe(false);
  });

  it("reset aborts, clears the thread, and starts a new session", async () => {
    let signal: AbortSignal | null | undefined;
    const srv = installFetch({
      chat: (_req, init) => {
        signal = init.signal;
        return controlled(init.signal).response;
      },
    });
    const r = setup();
    act(() => r.result.current.sendText("hi"));
    await waitFor(() => expect(srv.chats.length).toBe(1));
    const before = sessionStorage.getItem("pf-chat-session");
    act(() => r.result.current.reset());
    expect(signal?.aborted).toBe(true);
    expect(r.result.current.items).toEqual([]);
    expect(r.result.current.busy).toBe(false);
    expect(sessionStorage.getItem("pf-chat-session")).not.toBe(before);
  });
});

describe("ChatProvider: the session and storage", () => {
  it("shows the server's notice as its own message, above the reply", async () => {
    const live = controlled();
    installFetch({ chat: () => live.response });
    const r = setup();
    act(() => r.result.current.sendText("and the cheaper one?"));
    await act(async () => {
      live.push({ type: "notice", message: "I no longer remember." });
      live.push({ type: "text", delta: "The cheapest is" });
      live.push({ type: "done", suggestions: [] });
      live.end();
    });
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    expect(texts(r)).toEqual(["U:and the cheaper one?", "A:I no longer remember.", "A:The cheapest is"]);
  });

  it("does not claim a conversation to resume when the only earlier turn failed", async () => {
    const srv = installFetch({ chat: () => streamOf([{ type: "error", message: "down" }]) });
    const r = setup();
    act(() => r.result.current.sendText("first"));
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    act(() => r.result.current.sendText("second"));
    await waitFor(() => expect(srv.chats.length).toBe(2));
    expect(srv.chats.map((c) => c.resume)).toEqual([false, false]);
  });

  it("appends the notice when the reply's placeholder is already gone", async () => {
    const live = controlled();
    installFetch({ chat: () => live.response });
    const r = setup();
    act(() => r.result.current.sendText("x"));
    await act(async () => {
      live.push(question());
      live.push({ type: "notice", message: "Note" });
      live.push({ type: "done", suggestions: [] });
      live.end();
    });
    await waitFor(() => expect(r.result.current.busy).toBe(false));
    expect(texts(r)).toEqual(["U:x", "question", "A:Note"]);
  });

  it("keeps the thread in sessionStorage and restores it, locking questions and dropping a cut-off reply", async () => {
    sessionStorage.setItem("pf-chat-session", "sid-1");
    sessionStorage.setItem(
      "pf-chat",
      JSON.stringify({
        open: true,
        suggestions: ["More"],
        items: [
          { kind: "user", id: "u", text: "hi" },
          { kind: "assistant", id: "a1", turn: "t", text: "", typing: true },
          { kind: "assistant", id: "a2", turn: "t", text: "done", picks: [{ slug: "x", note: "" }] },
          { kind: "question", id: "q", turn: "t", q: question() },
        ],
      }),
    );
    const srv = installFetch();
    const r = setup();
    await waitFor(() => expect(r.result.current.open).toBe(true));
    expect(texts(r)).toEqual(["U:hi", "A:done", "question"]);
    const q = r.result.current.items[2];
    expect(q.kind === "question" && q.answered).toBe(true);
    expect(r.result.current.suggestions).toEqual(["More"]);
    await waitFor(() => expect(r.result.current.cards.x).toBeTruthy());
    act(() => r.result.current.sendText("again"));
    await waitFor(() => expect(srv.chats.length).toBe(1));
    expect(srv.chats[0].session).toBe("sid-1");
    expect(srv.chats[0].resume).toBe(true); // a restored thread: the server may have lost it
    expect(srv.chats[0].context?.lastPicks).toEqual(["x"]);
    act(() => r.result.current.setOpen(false));
    await waitFor(() => expect(JSON.parse(sessionStorage.getItem("pf-chat")!).open).toBe(false));
    expect(JSON.parse(sessionStorage.getItem("pf-chat")!).items.length).toBeGreaterThan(3);
  });

  it("restores a stored state that has no items or suggestions, and ignores broken storage", async () => {
    sessionStorage.setItem("pf-chat", JSON.stringify({}));
    installFetch();
    const r = setup();
    await act(async () => {});
    expect(r.result.current.items).toEqual([]);
    cleanup();
    sessionStorage.setItem("pf-chat", "{not json");
    const r2 = setup();
    await act(async () => {});
    expect(r2.result.current.items).toEqual([]);
  });

  it("works with storage unavailable, and without crypto.randomUUID", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("denied");
    });
    vi.stubGlobal("crypto", undefined);
    const srv = installFetch();
    const r = setup();
    act(() => r.result.current.sendText("hi"));
    await waitFor(() => expect(srv.chats.length).toBe(1));
    expect(srv.chats[0].session).toMatch(/\w+/);
    act(() => r.result.current.reset());
  });
});
