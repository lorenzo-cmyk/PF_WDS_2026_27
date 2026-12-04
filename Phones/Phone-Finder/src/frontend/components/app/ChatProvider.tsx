"use client";
// One conversation across pages: the thread, the open state and the transport live here,
// above the catalogue and the datasheet. The thread is kept in sessionStorage so a reload
// doesn't lose it; "New chat" clears it.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { getCards, type CardData, type Facets } from "@/lib/api";
import {
  sendChat,
  UNREACHABLE,
  type ChatEvent,
  type ChatRequest,
  type ChartEvent,
  type CombosEvent,
  type CompareEvent,
  type MeterEvent,
  type PickItem,
  type QuestionEvent,
  type TableEvent,
  type VersionsEvent,
} from "@/lib/chat";

export type ThreadItem =
  | { kind: "user"; id: string; text: string }
  | {
      kind: "assistant";
      id: string;
      turn: string;
      text: string;
      typing?: boolean;
      error?: string;
      retry?: ChatRequest;
      picks?: PickItem[];
      more?: { count: number; href: string };
    }
  | { kind: "question"; id: string; turn: string; q: QuestionEvent; answered?: boolean }
  | { kind: "compare"; id: string; turn: string; data: CompareEvent }
  | { kind: "table"; id: string; turn: string; data: TableEvent }
  | { kind: "meter"; id: string; turn: string; data: MeterEvent }
  | { kind: "combos"; id: string; turn: string; data: CombosEvent }
  | { kind: "versions"; id: string; turn: string; data: VersionsEvent }
  | { kind: "chart"; id: string; turn: string; data: ChartEvent };

interface ChatState {
  open: boolean;
  setOpen: (open: boolean) => void;
  items: ThreadItem[];
  suggestions: string[];
  busy: boolean;
  cards: Record<string, CardData>;
  catalogueSize: number | null;
  facets: Facets | null;
  page: { slug: string; name: string } | null;
  setPage: (p: { slug: string; name: string } | null) => void;
  sendText: (text: string) => void;
  answer: (q: QuestionEvent, value: unknown, text: string, itemId: string) => void;
  /** Resends the turn that failed in this error message. */
  retry: (itemId: string) => void;
  /** "stub" while the scripted demo answers; the welcome says so. */
  mode: string | null;
  /** The model serving the chat, in llm mode. */
  model: string | null;
  reset: () => void;
}

const Ctx = createContext<ChatState | null>(null);
export function useChat(): ChatState {
  const c = useContext(Ctx);
  if (!c) throw new Error("useChat outside ChatProvider");
  return c;
}

const KEY = "pf-chat";
const SID_KEY = "pf-chat-session";
/** The server keeps the assistant's history per session; "New chat" starts a fresh one. */
function newSession(): string {
  const id = globalThis.crypto?.randomUUID?.() ?? uid() + Math.random().toString(36).slice(2);
  try {
    sessionStorage.setItem(SID_KEY, id);
  } catch {
    /* storage unavailable */
  }
  return id;
}
function currentSession(): string {
  try {
    return sessionStorage.getItem(SID_KEY) || newSession();
  } catch {
    return newSession();
  }
}
let seq = 0;
const uid = () => Date.now().toString(36) + "-" + (seq++).toString(36);

export function ChatProvider({ children }: { children: ReactNode }) {
  const [open, setOpenState] = useState(false);
  const [items, setItems] = useState<ThreadItem[]>([]);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [cards, setCards] = useState<Record<string, CardData>>({});
  const [catalogueSize, setSize] = useState<number | null>(null);
  const [facets, setFacets] = useState<Facets | null>(null);
  const [page, setPage] = useState<{ slug: string; name: string } | null>(null);
  const [mode, setMode] = useState<string | null>(null);
  const [model, setModel] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const [hydrated, setHydrated] = useState(false);
  const itemsRef = useRef<ThreadItem[]>([]);
  useEffect(() => {
    itemsRef.current = items;
  });

  // Restore the conversation after a reload; save it as it changes.
  useEffect(() => {
    try {
      const s = JSON.parse(sessionStorage.getItem(KEY) || "null");
      if (s) {
        // A reply cut off by the reload can't resume: drop its typing state.
        // eslint-disable-next-line react-hooks/set-state-in-effect -- restored after mount: sessionStorage does not exist on the server
        setItems(
          (s.items || [])
            .filter((i: ThreadItem) => !(i.kind === "assistant" && i.typing && !i.text))
            .map((i: ThreadItem) => (i.kind === "question" ? { ...i, answered: true } : i)),
        );
        setSuggestions(s.suggestions || []);
        setOpenState(!!s.open);
      }
    } catch {
      /* storage unavailable */
    }
    setHydrated(true);
  }, []);
  // Saving starts only once the restored state is in place.
  useEffect(() => {
    if (!hydrated) return;
    try {
      sessionStorage.setItem(KEY, JSON.stringify({ items, suggestions, open }));
    } catch {
      /* ignore */
    }
  }, [hydrated, items, suggestions, open]);

  // The catalogue's size (welcome text, subtitle) and distributions (budget slider histogram).
  useEffect(() => {
    fetch("/api/phones?items=0")
      .then((r) => r.json())
      .then((d) => {
        setSize(d.catalogueSize);
        setFacets(d.facets);
      })
      .catch(() => {});
    fetch("/api/chat/info")
      .then((r) => r.json())
      .then((d) => {
        setMode(d.mode);
        setModel(d.model ?? null);
      })
      .catch(() => {});
  }, []);

  // Card data for every phone the thread mentions. Each slug is asked for once: one the catalogue no
  // longer has (a thread restored after a new parse) must not be asked for again on every update.
  const asked = useRef(new Set<string>());
  useEffect(() => {
    const need = new Set<string>();
    for (const i of items)
      if (i.kind === "assistant") for (const p of i.picks || []) if (!asked.current.has(p.slug)) need.add(p.slug);
    if (!need.size) return;
    need.forEach((s) => asked.current.add(s));
    getCards(Array.from(need))
      .then((list) => setCards((c) => ({ ...c, ...Object.fromEntries(list.map((x) => [x.slug, x])) })))
      .catch(() => need.forEach((s) => asked.current.delete(s))); // a failed request may be retried by the next update
  }, [items]);

  const lastPicks = useCallback((list: ThreadItem[]) => {
    for (let i = list.length - 1; i >= 0; i--) {
      const it = list[i];
      if (it.kind === "assistant" && it.picks?.length) return it.picks.map((p) => p.slug);
    }
    return [];
  }, []);

  const run = useCallback((req: ChatRequest) => {
    abort.current?.abort();
    const ac = new AbortController();
    abort.current = ac;
    const turn = uid();
    let current: string | null = uid();
    setBusy(true);
    setSuggestions([]);
    // A turn this one cuts off (a question answered or a retry while a reply was coming) stops typing: its empty
    // placeholder goes, and what it had written stays.
    setItems((list) => [
      ...list
        .filter((i) => !(i.kind === "assistant" && i.typing && !i.text && !i.picks && !i.error))
        .map((i) => (i.kind === "assistant" && i.typing ? { ...i, typing: false } : i)),
      { kind: "assistant", id: current!, turn, text: "", typing: true },
    ]);

    // The target message is fixed when the event arrives: updaters run later, at render.
    const patchCurrent = (
      f: (i: Extract<ThreadItem, { kind: "assistant" }>) => Extract<ThreadItem, { kind: "assistant" }>,
    ) => {
      if (!current) current = uid();
      const id = current;
      setItems((list) => {
        if (!list.some((i) => i.id === id)) list = [...list, { kind: "assistant", id, turn, text: "" }];
        return list.map((i) => (i.id === id && i.kind === "assistant" ? f(i) : i));
      });
    };
    const dropEmpty = (list: ThreadItem[]) =>
      list.filter((i) => !(i.kind === "assistant" && i.turn === turn && !i.text && !i.picks && !i.error));

    function onEvent(e: ChatEvent) {
      if (ac.signal.aborted) return;
      switch (e.type) {
        case "typing":
          break;
        case "notice": {
          // Its own message, above the reply being typed.
          const note: ThreadItem = { kind: "assistant", id: uid(), turn, text: e.message };
          const before = current;
          setItems((list) => {
            const at = list.findIndex((i) => i.id === before);
            return at < 0 ? [...list, note] : [...list.slice(0, at), note, ...list.slice(at)];
          });
          break;
        }
        case "text":
          patchCurrent((i) => ({ ...i, typing: false, text: i.text + e.delta }));
          break;
        case "picks":
          patchCurrent((i) => ({ ...i, typing: false, picks: e.items, more: e.more }));
          break;
        case "question":
        case "compare":
        case "table":
        case "meter":
        case "combos":
        case "versions":
        case "chart": {
          const item: ThreadItem =
            e.type === "question"
              ? { kind: "question", id: uid(), turn, q: e }
              : e.type === "compare"
                ? { kind: "compare", id: uid(), turn, data: e }
                : e.type === "table"
                  ? { kind: "table", id: uid(), turn, data: e }
                  : e.type === "meter"
                    ? { kind: "meter", id: uid(), turn, data: e }
                    : e.type === "chart"
                      ? { kind: "chart", id: uid(), turn, data: e }
                      : e.type === "versions"
                        ? { kind: "versions", id: uid(), turn, data: e }
                        : { kind: "combos", id: uid(), turn, data: e };
          setItems((list) => [...dropEmpty(list), item]);
          current = null; // later text starts a new message below
          break;
        }
        case "error": {
          // The error takes the place of an empty reply; a reply that had started keeps its words, with the error
          // as its own message below.
          const message = e.message || UNREACHABLE;
          const failed = { typing: false, text: message, error: message, retry: req };
          const id = current;
          setItems((list) => {
            const cur = list.find((i) => i.id === id);
            if (cur?.kind === "assistant" && !cur.text && !cur.picks)
              return list.map((i) => (i.id === id ? { ...cur, ...failed } : i));
            return [
              ...list.map((i) => (i.kind === "assistant" && i.turn === turn ? { ...i, typing: false } : i)),
              { kind: "assistant", id: uid(), turn, ...failed },
            ];
          });
          current = null;
          break;
        }
        case "done":
          setSuggestions(e.suggestions || []);
          setItems((list) =>
            dropEmpty(list).map((i) => (i.kind === "assistant" && i.turn === turn ? { ...i, typing: false } : i)),
          );
          break;
      }
    }

    sendChat(req, onEvent, ac.signal)
      .catch((err) => {
        if (err?.name === "AbortError") return;
        console.error("phone-finder: the chat request failed:", err instanceof Error ? err.message : err);
        onEvent({ type: "error", message: UNREACHABLE });
      })
      .finally(() => {
        if (abort.current === ac) {
          setBusy(false);
          setItems((list) => dropEmpty(list));
        }
      });
  }, []);

  const withContext = useCallback(
    (req: ChatRequest, list: ThreadItem[]): ChatRequest => ({
      ...req,
      session: currentSession(),
      // An earlier turn got an answer, which the server may have lost since (restart, idle). A turn that only failed
      // left nothing on the server, so it does not count.
      resume: list.slice(0, -1).some((i) => i.kind !== "user" && !(i.kind === "assistant" && i.error)),
      context: { slug: page?.slug, lastPicks: lastPicks(list) },
    }),
    [page, lastPicks],
  );

  const sendText = useCallback(
    (text: string) => {
      const next: ThreadItem[] = [...itemsRef.current, { kind: "user", id: uid(), text }];
      itemsRef.current = next;
      setItems(next);
      run(withContext({ text }, next));
    },
    [run, withContext],
  );

  const answer = useCallback(
    (q: QuestionEvent, value: unknown, text: string, itemId: string) => {
      const next: ThreadItem[] = [
        ...itemsRef.current.map((i) => (i.id === itemId && i.kind === "question" ? { ...i, answered: true } : i)),
        { kind: "user", id: uid(), text },
      ];
      itemsRef.current = next;
      setItems(next);
      run(withContext({ answer: { questionId: q.id, value, context: q.context }, text }, next));
    },
    [run, withContext],
  );

  const retry = useCallback(
    (itemId: string) => {
      const it = itemsRef.current.find((i) => i.id === itemId);
      if (!it || it.kind !== "assistant" || !it.retry) return;
      // The failed turn goes as a whole (what it had shown too): the retry shows it again.
      const next = itemsRef.current.filter((i) => i.kind === "user" || i.turn !== it.turn);
      itemsRef.current = next;
      setItems(next);
      run(it.retry);
    },
    [run],
  );

  const reset = useCallback(() => {
    abort.current?.abort();
    newSession();
    setItems([]);
    setSuggestions([]);
    setBusy(false);
  }, []);

  const value = useMemo<ChatState>(
    () => ({
      open,
      setOpen: setOpenState,
      items,
      suggestions,
      busy,
      cards,
      catalogueSize,
      facets,
      page,
      setPage,
      sendText,
      answer,
      retry,
      reset,
      mode,
      model,
    }),
    [open, items, suggestions, busy, cards, catalogueSize, facets, page, sendText, answer, retry, reset, mode, model],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
