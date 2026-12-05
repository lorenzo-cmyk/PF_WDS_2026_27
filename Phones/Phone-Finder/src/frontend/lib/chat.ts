// The chat protocol. The assistant runs in the backend and streams one structured message per thing
// the UI renders, as Server-Sent Events; the request goes to /api/chat on the page's own origin, through
// the Next.js proxy like every other call.
import type { BarChartBar, Capabilities, CompareRow, PhoneVersion } from "@/components/pf";
import type { CardData } from "@/lib/api";

export interface ChatRequest {
  /** Identifies the conversation on the server (the assistant keeps its history there). */
  session?: string;
  /** The thread already holds earlier turns: the server says so with a notice when it no longer has them. */
  resume?: boolean;
  /** The user's message; with `answer`, the same answer in words, as shown in the thread. */
  text?: string;
  answer?: { questionId: string; value: unknown; context?: Record<string, unknown> };
  context?: { slug?: string; lastPicks?: string[] };
}

export interface PickItem {
  slug: string;
  note: string;
  /** The configuration the assistant recommends and its price, shown in place of the phone's cheapest. */
  version?: { label: string; price: string; amount: number };
}
/** A phone row of the chat's table: the card props plus the table cells. */
export type TableItem = CardData & { cells: Record<string, string | null | undefined> };
export type ChatEvent =
  | { type: "typing" }
  | { type: "text"; delta: string }
  | { type: "picks"; items: PickItem[]; more?: { count: number; href: string } }
  | {
      type: "question";
      id: string;
      kind: "range" | "choice";
      question: string;
      range?: { field: "price" | "battery" | "screen" | "weight"; value?: [number, number] };
      options?: { value: string; label: string; hint?: string }[];
      multiple?: boolean;
      context?: Record<string, unknown>;
    }
  | {
      type: "compare";
      phones: { slug: string; brand: string; name: string; image?: string; href: string }[];
      rows: CompareRow[];
      note?: string;
    }
  | { type: "table"; items: TableItem[] }
  | {
      type: "meter";
      slug: string;
      brand: string;
      name: string;
      label: string;
      value: string;
      at: number;
      min: number;
      max: number;
      bins: number[];
      sentence: string;
    }
  | { type: "combos"; slug: string; brand: string; name: string; capabilities: Capabilities }
  | { type: "versions"; slug: string; brand: string; name: string; href: string; versions: PhoneVersion[] }
  | { type: "chart"; title: string; bars: BarChartBar[]; note?: string }
  | { type: "notice"; message: string }
  | { type: "error"; message: string }
  | { type: "done"; suggestions?: string[] };

export type QuestionEvent = Extract<ChatEvent, { type: "question" }>;
export type CompareEvent = Extract<ChatEvent, { type: "compare" }>;
export type TableEvent = Extract<ChatEvent, { type: "table" }>;
export type MeterEvent = Extract<ChatEvent, { type: "meter" }>;
export type CombosEvent = Extract<ChatEvent, { type: "combos" }>;
export type VersionsEvent = Extract<ChatEvent, { type: "versions" }>;
export type ChartEvent = Extract<ChatEvent, { type: "chart" }>;

export const UNREACHABLE = "Couldn't reach the assistant. Search and filters still work.";

/** Sends one turn and calls onEvent for each event until "done" or "error": POST it, read the SSE body. */
export async function sendChat(req: ChatRequest, onEvent: (e: ChatEvent) => void, signal: AbortSignal): Promise<void> {
  const r = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(req),
    signal,
  });
  if (!r.ok || !r.body) throw new Error("HTTP " + r.status);
  const reader = r.body.getReader(),
    dec = new TextDecoder();
  let buf = "",
    finished = false;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      const data = chunk
        .split("\n")
        .filter((l) => l.startsWith("data:"))
        .map((l) => l.slice(5).trimStart())
        .join("\n");
      if (data) {
        const e = JSON.parse(data) as ChatEvent;
        if (e.type === "done" || e.type === "error") finished = true;
        onEvent(e);
      }
    }
  }
  // A stream that ends without "done" or "error" was cut off (the backend restarted or crashed).
  if (!finished && !signal.aborted) throw new Error("The stream ended early");
}
