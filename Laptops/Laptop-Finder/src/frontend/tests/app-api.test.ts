import { afterEach, describe, expect, it, vi } from "vitest";
import { getCards, getCatalogue } from "@/lib/api";

const answer = (body: unknown, status = 200) =>
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status })),
  );
const calls = () => (fetch as ReturnType<typeof vi.fn>).mock.calls;

afterEach(() => vi.unstubAllGlobals());

describe("getCatalogue", () => {
  it("asks /api/laptops with the query string", async () => {
    answer({ total: 1 });
    expect(await getCatalogue("ram=8&page=2")).toEqual({ total: 1 });
    expect(calls()[0][0]).toBe("/api/laptops?ram=8&page=2");
  });

  it("asks for the bare list without a query", async () => {
    answer({ total: 2 });
    await getCatalogue("");
    expect(calls()[0][0]).toBe("/api/laptops");
  });

  it("fails on an HTTP error", async () => {
    answer({}, 500);
    await expect(getCatalogue("")).rejects.toThrow("Couldn't load the laptops");
  });
});

describe("getCards", () => {
  it("does not ask for no slugs", async () => {
    answer([]);
    expect(await getCards([])).toEqual([]);
    expect(calls()).toHaveLength(0);
  });

  it("asks /api/cards with the slugs, encoded", async () => {
    answer([{ slug: "a" }]);
    expect(await getCards(["a", "b+c"])).toEqual([{ slug: "a" }]);
    expect(calls()[0][0]).toBe("/api/cards?slugs=a%2Cb%2Bc");
  });

  it("fails on an HTTP error", async () => {
    answer({}, 404);
    await expect(getCards(["a"])).rejects.toThrow("Couldn't load the laptops");
  });
});
