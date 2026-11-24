// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChatDock } from "@/components/app/ChatDock";
import { ChatProvider, useChat } from "@/components/app/ChatProvider";
import type { ChatEvent } from "@/lib/chat";
import { controlled, installFetch, question, streamOf } from "./helpers/chat-fixtures";
import { mockLayout, mockNarrow } from "./helpers/pf-dom";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));

function SetPage({ name }: { name: string }) {
  const { setPage } = useChat();
  return <button onClick={() => setPage({ slug: "acme-one", name })}>set page</button>;
}

function mount(opts: { open?: boolean; items?: unknown[]; suggestions?: string[]; page?: string } = {}) {
  if (opts.open !== false || opts.items) {
    sessionStorage.setItem(
      "pf-chat",
      JSON.stringify({ open: opts.open ?? true, items: opts.items || [], suggestions: opts.suggestions || [] }),
    );
  }
  return render(
    <ChatProvider>
      {opts.page ? <SetPage name={opts.page} /> : null}
      <ChatDock />
    </ChatProvider>,
  );
}

const asst = (id: string, extra: object = {}) => ({ kind: "assistant", id, turn: "t", text: "", ...extra });

beforeEach(() => {
  sessionStorage.clear();
  push.mockClear();
  mockLayout();
  mockNarrow(false);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const launcher = () => document.querySelector(".pf-launcher") as HTMLElement;
const askSend = () => within(document.querySelector(".pf-ask") as HTMLElement).getByRole("button", { name: "Send" });
const composer = () => screen.getByRole("textbox", { name: "Message the assistant" });

describe("ChatDock: the launcher and the welcome", () => {
  it("shows only the launcher while closed, and opens on click", async () => {
    installFetch();
    mount({ open: false });
    expect(screen.queryByRole("complementary")).toBeNull();
    await userEvent.click(launcher());
    expect(screen.getByRole("complementary", { name: "Phone assistant" })).toBeTruthy();
    expect(launcher().style.display).toBe("none");
  });

  it("welcomes with the size, the demo notice and the starters", async () => {
    installFetch({ info: () => new Response(JSON.stringify({ mode: "stub" })) });
    mount();
    await screen.findByText(/catalogue of 2,295 phones\. This is a demo/);
    expect(screen.getByText("Answers from our catalogue of 2,295 phones")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Help me choose/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Best battery for my budget/ })).toBeTruthy();
  });

  it("before the size is known, and with a real model, it does not claim either", () => {
    installFetch({ phones: () => new Promise(() => {}) });
    mount();
    expect(screen.getByText("I answer from our catalogue.")).toBeTruthy();
    expect(screen.getByText("Answers from our catalogue")).toBeTruthy();
  });

  it("offers the phone being viewed as the first starter, and a starter sends its label", async () => {
    const srv = installFetch();
    mount({ page: "Acme One" });
    await userEvent.click(screen.getByText("set page"));
    await userEvent.click(screen.getByRole("button", { name: /Tell me about the Acme One/ }));
    await waitFor(() => expect(srv.chats.length).toBe(1));
    expect(srv.chats[0]).toMatchObject({ text: "Tell me about the Acme One", context: { slug: "acme-one" } });
  });
});

describe("ChatDock: the thread", () => {
  const items = [
    { kind: "user", id: "u1", text: "Compare them" },
    {
      kind: "compare",
      id: "c1",
      turn: "t",
      data: {
        type: "compare",
        phones: [
          { slug: "a", brand: "A", name: "One", href: "/phone/a" },
          { slug: "b", brand: "B", name: "Two", href: "/phone/b" },
        ],
        rows: [{ label: "Battery", values: ["4,000", "5,000"], raw: [4000, 5000], better: "high" }],
        note: "Close call",
      },
    },
    {
      kind: "table",
      id: "t1",
      turn: "t",
      data: {
        type: "table",
        items: [
          {
            slug: "a",
            href: "/phone/a",
            brand: "A",
            name: "One",
            cells: { released: "May 2025", price: "€300", battery: "4,000 mAh" },
          },
        ],
      },
    },
    {
      kind: "meter",
      id: "m1",
      turn: "t",
      data: {
        type: "meter",
        slug: "a",
        brand: "A",
        name: "One",
        label: "Battery",
        value: "5,000 mAh",
        at: 5000,
        min: 2000,
        max: 10000,
        bins: [1, 2, 3],
        sentence: "More than most.",
      },
    },
    {
      kind: "combos",
      id: "k1",
      turn: "t",
      data: { type: "combos", slug: "a", brand: "A", name: "One", capabilities: { lte_ca_max: 4 } },
    },
    {
      kind: "versions",
      id: "v1",
      turn: "t",
      data: {
        type: "versions",
        slug: "c",
        brand: "C",
        name: "Three",
        href: "/phone/c",
        versions: [
          {
            label: "512 GB · 8 GB RAM",
            price: "€1,159",
            detail: "1 listing on idealo.it",
            listings: [
              {
                name: "C Three 512GB Black",
                price: "€1,159",
                offers: "23 offers",
                href: "https://www.idealo.it/x.html",
              },
            ],
          },
        ],
      },
    },
    {
      kind: "chart",
      id: "c1",
      turn: "t",
      data: {
        type: "chart",
        title: "Phones by year",
        bars: [
          { label: "2025", value: 300, display: "300" },
          { label: "2026", value: 120, display: "120" },
        ],
      },
    },
  ];

  it("renders every kind of item and opens a phone from them", async () => {
    installFetch();
    mount({ items });
    expect(screen.getByText("Compare them")).toBeTruthy();
    expect(screen.getByText("Close call")).toBeTruthy();
    expect(screen.getByText("€300")).toBeTruthy();
    expect(screen.getByText("More than most.")).toBeTruthy();
    expect(screen.getAllByText("A One", { selector: "p" }).length).toBe(2);
    expect(screen.getAllByText("4").length).toBeGreaterThan(0);
    expect(screen.getByText("Phones by year").closest("figure")?.textContent).toBe("Phones by year20253002026120");
    fireEvent.click(screen.getByRole("link", { name: "B Two" }));
    expect(push).toHaveBeenLastCalledWith("/phone/b");
    fireEvent.click(
      within(screen.getByRole("region", { name: "Phones as a table" })).getByRole("link", { name: "A One" }),
    );
    expect(push).toHaveBeenLastCalledWith("/phone/a");
  });

  it("shows a phone's versions on idealo.it, its name opening the datasheet", async () => {
    installFetch();
    mount({ items });
    const card = screen.getByRole("region", { name: "Versions on idealo.it" }).closest(".app-chat-versions");
    expect(card).toBeTruthy();
    const line = within(card as HTMLElement)
      .getByText("512 GB · 8 GB RAM")
      .closest("summary");
    expect(line?.textContent).toBe("512 GB · 8 GB RAM€1,1591 listing on idealo.it");
    fireEvent.click(line as HTMLElement);
    const listing = screen.getByRole("link", { name: /C Three 512GB Black/ });
    expect(listing.getAttribute("href")).toBe("https://www.idealo.it/x.html");
    expect(listing.getAttribute("target")).toBe("_blank");
    fireEvent.click(within(card as HTMLElement).getByRole("link", { name: "C Three" }));
    expect(push).toHaveBeenLastCalledWith("/phone/c");
  });

  it("shows picks as cards, a skeleton for one not yet loaded, and Show all", async () => {
    installFetch();
    mount({
      items: [
        asst("a1", {
          text: "Try these",
          picks: [
            { slug: "a", note: "Great battery" },
            { slug: "b", note: "" },
          ],
          more: { count: 1234, href: "/?q=x" },
        }),
      ],
    });
    expect(screen.getAllByLabelText("Loading phone").length).toBe(2);
    await screen.findByText("Great battery");
    expect(screen.queryByLabelText("Loading phone")).toBeNull();
    fireEvent.click(screen.getByRole("link", { name: "Acme A" }));
    expect(push).toHaveBeenLastCalledWith("/phone/a");
    await userEvent.click(screen.getByRole("button", { name: "Show all 1,234 in the catalogue" }));
    expect(push).toHaveBeenLastCalledWith("/?q=x");
  });

  it("picks without a Show all button, and an empty pick list", async () => {
    installFetch();
    mount({
      items: [asst("a1", { text: "One", picks: [{ slug: "a", note: "n" }] }), asst("a2", { text: "Two", picks: [] })],
    });
    await screen.findByText("n");
    expect(screen.queryByRole("button", { name: /Show all/ })).toBeNull();
  });

  it("a typing reply shows the indicator", async () => {
    installFetch({ chat: () => controlled().response });
    mount();
    await userEvent.type(composer(), "hi{Enter}");
    expect(await screen.findByLabelText("Assistant is typing")).toBeTruthy();
  });

  it("on a phone, opening a phone closes the chat first", async () => {
    mockNarrow(true);
    installFetch();
    mount({ items });
    fireEvent.click(
      within(screen.getByRole("region", { name: "Phones as a table" })).getByRole("link", { name: "A One" }),
    );
    expect(push).toHaveBeenCalledWith("/phone/a");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("the New chat button clears the thread", async () => {
    installFetch();
    mount({ items });
    await userEvent.click(screen.getByRole("button", { name: "New chat" }));
    expect(screen.queryByText("Compare them")).toBeNull();
    expect(screen.getByRole("button", { name: /Help me choose/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "New chat" })).toBeNull();
  });
});

describe("ChatDock: a conversation", () => {
  async function say(text: string) {
    await userEvent.type(composer(), text + "{Enter}");
  }

  it("asks a choice question, sends the answer, and shows follow-up suggestions", async () => {
    const srv = installFetch({
      chat: (req) =>
        streamOf(
          req.answer
            ? [
                { type: "text", delta: "Got it" },
                { type: "done", suggestions: ["Cheaper"] },
              ]
            : [question({ context: { step: 1 } }), { type: "done" }],
        ),
    });
    mount();
    await say("help");
    await screen.findByText("Which one?");
    expect(screen.queryByRole("button", { name: "Cheaper" })).toBeNull();
    await userEvent.click(screen.getByRole("radio", { name: /Banana/ }));
    await userEvent.click(askSend());
    await screen.findByText("Got it");
    expect(srv.chats[1]).toMatchObject({
      text: "Banana",
      answer: { questionId: "q1", value: "b", context: { step: 1 } },
    });
    expect(await screen.findByRole("button", { name: "Cheaper" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Cheaper" }));
    await waitFor(() => expect(srv.chats.length).toBe(3));
    expect(srv.chats[2].text).toBe("Cheaper");
  });

  it("skips a single choice with null, a multiple one with an empty list", async () => {
    for (const [multiple, value] of [
      [false, null],
      [true, []],
    ] as const) {
      cleanup();
      sessionStorage.clear();
      const srv = installFetch({
        chat: (req) => streamOf(req.answer ? [{ type: "done" }] : [question({ multiple }), { type: "done" }]),
      });
      mount();
      await say("help");
      await screen.findByText("Which one?");
      await userEvent.click(screen.getByRole("button", { name: "Skip" }));
      await waitFor(() => expect(srv.chats.length).toBe(2));
      expect(srv.chats[1]).toMatchObject({ text: "Skip", answer: { value } });
    }
  });

  it("asks a range question with the catalogue's histogram, and sends the range in words", async () => {
    const srv = installFetch({
      chat: (req) =>
        streamOf(
          req.answer
            ? [{ type: "done" }]
            : [
                question({
                  kind: "range",
                  question: "Budget?",
                  options: undefined,
                  range: { field: "price", value: [100, 400] },
                }),
                { type: "done" },
              ],
        ),
    });
    const { container } = mount();
    await say("budget");
    await screen.findByText("Budget?");
    await waitFor(() => expect(container.querySelectorAll(".pf-hist i").length).toBe(3));
    await userEvent.click(askSend());
    await waitFor(() => expect(srv.chats.length).toBe(2));
    expect(srv.chats[1].text).toBe("Between €100 and €400");
    expect(srv.chats[1].answer?.value).toEqual([100, 400]);
  });

  it("a range question can be skipped (any), and one without a start has its words 'Up to' or 'Any'", async () => {
    const srv = installFetch({
      chat: (req) =>
        streamOf(
          req.answer
            ? [{ type: "done" }]
            : [
                question({ kind: "range", question: "Weight?", options: undefined, range: { field: "weight" } }),
                { type: "done" },
              ],
        ),
    });
    mount();
    await say("weight");
    await screen.findByText("Weight?");
    await userEvent.click(askSend());
    await waitFor(() => expect(srv.chats.length).toBe(2));
    expect(srv.chats[1].text).toBe("Any weight");
    cleanup();
    sessionStorage.clear();
    const srv2 = installFetch({
      chat: (req) =>
        streamOf(
          req.answer
            ? [{ type: "done" }]
            : [
                question({ kind: "range", question: "Battery?", options: undefined, range: { field: "battery" } }),
                { type: "done" },
              ],
        ),
    });
    mount();
    await say("battery");
    await screen.findByText("Battery?");
    await userEvent.click(screen.getByRole("button", { name: "Skip" }));
    await waitFor(() => expect(srv2.chats.length).toBe(2));
    expect(srv2.chats[1].text).toBe("Any capacity");
  });

  it("a range question with no range falls back to a choice question", async () => {
    installFetch({
      chat: () => streamOf([question({ kind: "range", options: [{ value: "x", label: "Ex" }] }), { type: "done" }]),
    });
    mount();
    await say("go");
    expect(await screen.findByRole("radio", { name: /Ex/ })).toBeTruthy();
  });

  it("shows an error with Try again, and retries", async () => {
    let n = 0;
    const srv = installFetch({
      chat: () =>
        streamOf(
          n++ === 0 ? [{ type: "error", message: "Overloaded" }] : [{ type: "text", delta: "Fine" }, { type: "done" }],
        ),
    });
    mount();
    await say("hi");
    await screen.findByText("Overloaded");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText("Fine");
    expect(srv.chats.length).toBe(2);
  });

  it("an error with no retry has no button", () => {
    installFetch();
    mount({ items: [asst("a1", { text: "Boom", error: "Boom" })] });
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("disables the composer while the assistant answers, and hides suggestions", async () => {
    const live = controlled();
    installFetch({ chat: () => live.response });
    mount({ suggestions: ["Older idea"] });
    expect(screen.getByRole("button", { name: "Older idea" })).toBeTruthy();
    await say("hi");
    await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeTruthy());
    expect(screen.queryByRole("button", { name: "Older idea" })).toBeNull();
    await act(async () => {
      live.push({ type: "done" });
      live.end();
    });
  });

  it("an unanswered question hides the suggestions", async () => {
    const live: ChatEvent[] = [question(), { type: "done", suggestions: ["Hidden while asking"] }];
    installFetch({ chat: () => streamOf(live) });
    mount();
    await say("go");
    await screen.findByText("Which one?");
    expect(screen.queryByRole("button", { name: "Hidden while asking" })).toBeNull();
  });
});

describe("ChatDock: closing", () => {
  it("closes with the X and gives focus back to the launcher", async () => {
    installFetch();
    mount();
    await userEvent.click(screen.getByRole("button", { name: "Close the assistant" }));
    expect(screen.queryByRole("complementary")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(launcher()));
  });

  it("does not steal focus when it was somewhere else", async () => {
    installFetch();
    const other = document.createElement("input");
    document.body.appendChild(other);
    mount();
    other.focus();
    fireEvent.keyDown(screen.getByRole("complementary"), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("complementary")).toBeNull());
    expect(document.activeElement).toBe(other);
    other.remove();
  });
});
