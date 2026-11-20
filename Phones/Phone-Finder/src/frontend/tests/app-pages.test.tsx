// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import Home from "@/app/page";
import PhonePage, { generateMetadata } from "@/app/phone/[slug]/page";
import { BACKEND } from "@/lib/api";
import { DatasheetNotFound, DatasheetView } from "@/components/app/DatasheetView";
import { datasheet, response } from "./helpers/app-fixtures";

const answer = (body: unknown, status = 200) =>
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status })),
  );
const url = () => (fetch as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
const params = (slug: string) => ({ params: Promise.resolve({ slug }) });

afterEach(() => vi.unstubAllGlobals());

describe("the catalogue page", () => {
  it("renders the first page on the server", async () => {
    const data = response();
    answer(data);
    const el = await Home({ searchParams: Promise.resolve({ q: "x", page: "2", junk: ["a", "b"] }) });
    expect(url()).toBe(`${BACKEND}/api/phones?q=x&page=2`);
    expect(el.props.initial).toEqual({ qs: "q=x&page=2", data });
  });

  it("asks for the bare list with no query, and page 1 for a bad page", async () => {
    answer(response());
    const el = await Home({ searchParams: Promise.resolve({ page: "-4" }) });
    expect(url()).toBe(`${BACKEND}/api/phones`);
    expect(el.props.initial.qs).toBe("");
  });

  it("leaves the browser to retry when the backend fails or is down", async () => {
    answer({}, 500);
    expect((await Home({ searchParams: Promise.resolve({}) })).props.initial).toBeNull();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new Error("down");
      }),
    );
    expect((await Home({ searchParams: Promise.resolve({}) })).props.initial).toBeNull();
  });
});

describe("the datasheet page", () => {
  it("fetches the phone by its plain slug, decoding what Next hands over", async () => {
    answer(datasheet());
    const el = await PhonePage(params("pro%2B_5g"));
    expect(url()).toBe(`${BACKEND}/api/phones/pro%2B_5g`);
    expect(el.props.children.type).toBe(DatasheetView);
    expect(el.props.children.props.data.name).toBe("One");
  });

  it("copes with a slug that is not valid percent-encoding", async () => {
    answer(datasheet());
    await PhonePage(params("%E0%A4%A"));
    expect(url()).toBe(`${BACKEND}/api/phones/${encodeURIComponent("%E0%A4%A")}`);
  });

  it("shows 'not found' for an unknown phone and fails on a backend error", async () => {
    answer({}, 404);
    const el = await PhonePage(params("nope-1"));
    expect(el.props.children.type).toBe(DatasheetNotFound);
    expect(el.props.children.props.slug).toBe("nope-1");
    answer({}, 500);
    await expect(PhonePage(params("x"))).rejects.toThrow("Couldn't load this datasheet");
  });

  it("titles the page with the phone's name", async () => {
    answer(datasheet());
    expect(await generateMetadata(params("acme-one-1"))).toEqual({ title: "Acme One · Phone Finder" });
    answer({}, 404);
    expect(await generateMetadata(params("nope"))).toEqual({ title: "Phone not found · Phone Finder" });
    answer({}, 500);
    expect(await generateMetadata(params("boom"))).toEqual({ title: "Phone Finder" });
  });
});
