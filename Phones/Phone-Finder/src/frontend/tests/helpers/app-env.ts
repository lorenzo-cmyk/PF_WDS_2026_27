// Browser pieces jsdom lacks, and the fetch stand-in.
import { vi } from "vitest";

/** `matchMedia` for the laptop breakpoint: narrow is a phone. */
export function setNarrow(narrow: boolean) {
  window.matchMedia = ((query: string) => ({
    matches: narrow,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  })) as unknown as typeof window.matchMedia;
}

type Handler = (url: string, init?: RequestInit) => unknown;

/** Replaces `fetch`: the handler's value is sent as JSON, a Response as it is, a throw as a network error. */
export function mockFetch(handler: Handler) {
  const f = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const out = await handler(String(input), init);
    return out instanceof Response ? out : new Response(JSON.stringify(out), { status: 200 });
  });
  vi.stubGlobal("fetch", f);
  return f;
}

/** The page's query string as a plain object. */
export const query = () => Object.fromEntries(new URLSearchParams(window.location.search));

/** Node's own `localStorage` global shadows jsdom's (and is missing without a file): use a plain in-memory one. */
export function installLocalStorage() {
  const data = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, String(v)),
    removeItem: (k: string) => void data.delete(k),
    clear: () => data.clear(),
  });
}
