import { afterEach, describe, expect, it, vi } from "vitest";
import { sendChat, type ChatEvent } from "@/lib/chat";

/** A fetch that answers with `chunks` as the body of an event stream. */
function stream(chunks: string[], status = 200) {
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      const enc = new TextEncoder();
      for (const x of chunks) c.enqueue(enc.encode(x));
      c.close();
    },
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(status === 200 ? body : null, { status })),
  );
}
const sse = (e: ChatEvent) => `data: ${JSON.stringify(e)}\n\n`;

async function run(signal = new AbortController().signal) {
  const got: ChatEvent[] = [];
  await sendChat({ text: "hi" }, (e) => got.push(e), signal);
  return got;
}

afterEach(() => vi.unstubAllGlobals());

describe("sendChat", () => {
  it("posts the turn as JSON and reads the events in order", async () => {
    stream([sse({ type: "typing" }), sse({ type: "text", delta: "Hello" }), sse({ type: "done" })]);
    expect((await run()).map((e) => e.type)).toEqual(["typing", "text", "done"]);
    const [url, init] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/chat");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ text: "hi" });
  });

  it("puts together an event that arrives in pieces, and several in one chunk", async () => {
    const a = sse({ type: "text", delta: "one" });
    stream([a.slice(0, 10), a.slice(10) + sse({ type: "text", delta: "two" }) + sse({ type: "done" })]);
    const got = await run();
    expect(got.map((e) => (e.type === "text" ? e.delta : e.type))).toEqual(["one", "two", "done"]);
  });

  it("skips the server's keep-alive comments", async () => {
    stream([sse({ type: "typing" }), ": keep-alive\n\n", ": keep-alive\n\n" + sse({ type: "done" })]);
    expect((await run()).map((e) => e.type)).toEqual(["typing", "done"]);
  });

  it("finishes quietly on an error event", async () => {
    stream([sse({ type: "error", message: "boom" })]);
    expect(await run()).toEqual([{ type: "error", message: "boom" }]);
  });

  it("throws when the stream is cut before done", async () => {
    stream([sse({ type: "text", delta: "half" })]);
    await expect(run()).rejects.toThrow("ended early");
  });

  it("does not call a stream cut by the user an error", async () => {
    const ctl = new AbortController();
    ctl.abort();
    stream([sse({ type: "text", delta: "half" })]);
    await expect(run(ctl.signal)).resolves.toHaveLength(1);
  });

  it("throws on an HTTP error", async () => {
    stream([], 422);
    await expect(run()).rejects.toThrow("HTTP 422");
  });
});
