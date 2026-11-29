// A fake backend for the chat tests: /api/laptops?items=0, /api/chat/info, /api/cards and /api/chat (SSE).
import { vi } from "vitest";
import type { ChatEvent, ChatRequest } from "@/lib/chat";

const enc = new TextEncoder();
const sse = (e: ChatEvent) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);

/** A finished event stream. */
export function streamOf(events: ChatEvent[]): Response {
  return new Response(
    new ReadableStream<Uint8Array>({
      start(c) {
        for (const e of events) c.enqueue(sse(e));
        c.close();
      },
    }),
    { status: 200 },
  );
}

/** A stream the test feeds by hand; an abort of `signal` fails it with an AbortError, as fetch does. */
export function controlled(signal?: AbortSignal | null) {
  let ctl!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      ctl = c;
    },
  });
  signal?.addEventListener("abort", () => {
    try {
      ctl.error(new DOMException("aborted", "AbortError"));
    } catch {
      /* already closed */
    }
  });
  return {
    response: new Response(body, { status: 200 }),
    push: (e: ChatEvent) => ctl.enqueue(sse(e)),
    end: () => ctl.close(),
  };
}

export const FACETS = { price: { bins: [1, 5, 2] }, battery: { bins: [3, 1] } };

export interface Routes {
  chat?: (req: ChatRequest, init: RequestInit) => Response | Promise<Response>;
  laptops?: () => Response | Promise<Response>;
  info?: () => Response | Promise<Response>;
  cards?: (slugs: string[]) => Response | Promise<Response>;
}

export const cardOf = (slug: string) => ({
  slug,
  href: "/laptop/" + slug,
  brand: "Acme",
  name: slug.toUpperCase(),
  price: "€300",
  offers: 3,
  datasheet: true,
  match: "matched" as const,
  use: [],
  specs: {},
});

const json = (x: unknown) => new Response(JSON.stringify(x), { status: 200 });

/** Stubs fetch; returns what the app asked for. */
export function installFetch(routes: Routes = {}) {
  const chats: ChatRequest[] = [],
    cards: string[][] = [];
  const f = vi.fn(async (url: string, init: RequestInit = {}) => {
    if (url.startsWith("/api/laptops"))
      return routes.laptops ? routes.laptops() : json({ catalogueSize: 3078, facets: FACETS });
    if (url.startsWith("/api/chat/info")) return routes.info ? routes.info() : json({ mode: "llm" });
    if (url.startsWith("/api/cards")) {
      const slugs = decodeURIComponent(url.split("slugs=")[1]).split(",");
      cards.push(slugs);
      return routes.cards ? routes.cards(slugs) : json(slugs.map(cardOf));
    }
    if (url === "/api/chat") {
      const req = JSON.parse(String(init.body)) as ChatRequest;
      chats.push(req);
      return routes.chat ? routes.chat(req, init) : streamOf([{ type: "done" }]);
    }
    throw new Error("unexpected fetch " + url);
  });
  vi.stubGlobal("fetch", f);
  return { fetch: f, chats, cards };
}

export const question = (over: Partial<Extract<ChatEvent, { type: "question" }>> = {}) =>
  ({
    type: "question",
    id: "q1",
    kind: "choice",
    question: "Which one?",
    options: [
      { value: "a", label: "Apple" },
      { value: "b", label: "Banana" },
    ],
    ...over,
  }) as Extract<ChatEvent, { type: "question" }>;
