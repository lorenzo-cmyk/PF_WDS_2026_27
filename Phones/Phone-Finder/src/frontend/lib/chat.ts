// The chat protocol and its transports. The assistant runs in the backend and streams one
// structured message per thing the UI renders. HTTP streaming (SSE) and WebSocket carry the
// same events; pick one with NEXT_PUBLIC_CHAT_TRANSPORT ("sse", the default, or "ws").
import type { Capabilities, CompareRow } from "@/components/pf";
import type { CardData } from "@/lib/api";

export interface ChatRequest {
  /** Identifies the conversation on the server (the assistant keeps its history there). */
  session?: string;
  /** The user's message; with `answer`, the same answer in words, as shown in the thread. */
  text?: string;
  answer?: { questionId: string; value: unknown; context?: Record<string, unknown> };
  context?: { slug?: string; lastPicks?: string[] };
}

export interface PickItem {
  slug: string;
  note: string;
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
  | { type: "error"; message: string }
  | { type: "done"; suggestions?: string[] };

export type QuestionEvent = Extract<ChatEvent, { type: "question" }>;
export type CompareEvent = Extract<ChatEvent, { type: "compare" }>;
export type TableEvent = Extract<ChatEvent, { type: "table" }>;
export type MeterEvent = Extract<ChatEvent, { type: "meter" }>;
export type CombosEvent = Extract<ChatEvent, { type: "combos" }>;

export interface ChatTransport {
  /** Sends one turn and calls onEvent for each event until "done" or "error". */
  send(req: ChatRequest, onEvent: (e: ChatEvent) => void, signal: AbortSignal): Promise<void>;
}

// "" means the same origin as the page (production, behind one proxy); unset means the local backend.
const CHAT_URL = (process.env.NEXT_PUBLIC_CHAT_URL ?? "http://localhost:8077").replace(/\/$/, "");
const chatBase = () => CHAT_URL || window.location.origin;
export const UNREACHABLE = "Couldn't reach the assistant. Search and filters still work.";

/** HTTP streaming: POST the turn, read Server-Sent Events from the response body. */
export const sseTransport: ChatTransport = {
  async send(req, onEvent, signal) {
    const r = await fetch(CHAT_URL + "/api/chat", {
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
  },
};

/** WebSocket: one socket kept open across turns; each turn ends with "done" or "error". */
export function wsTransport(): ChatTransport {
  let ws: WebSocket | null = null;
  function open(): Promise<WebSocket> {
    if (ws && ws.readyState === WebSocket.OPEN) return Promise.resolve(ws);
    return new Promise((resolve, reject) => {
      const s = new WebSocket(chatBase().replace(/^http/, "ws") + "/api/chat/ws");
      s.onopen = () => {
        ws = s;
        resolve(s);
      };
      s.onerror = () => reject(new Error("WebSocket failed"));
      s.onclose = () => {
        if (ws === s) ws = null;
      };
    });
  }
  return {
    async send(req, onEvent, signal) {
      const s = await open();
      await new Promise<void>((resolve, reject) => {
        const abort = () => {
          s.close();
          reject(new DOMException("Aborted", "AbortError"));
        };
        signal.addEventListener("abort", abort, { once: true });
        s.onmessage = (m) => {
          const e = JSON.parse(String(m.data)) as ChatEvent;
          onEvent(e);
          if (e.type === "done" || e.type === "error") {
            signal.removeEventListener("abort", abort);
            resolve();
          }
        };
        s.onclose = () => {
          ws = null;
          reject(new Error("WebSocket closed"));
        };
        s.send(JSON.stringify(req));
      });
    },
  };
}

export function makeTransport(): ChatTransport {
  return process.env.NEXT_PUBLIC_CHAT_TRANSPORT === "ws" ? wsTransport() : sseTransport;
}
