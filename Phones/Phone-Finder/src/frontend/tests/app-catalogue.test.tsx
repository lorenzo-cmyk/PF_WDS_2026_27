// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BACK_KEY, Catalogue, type Initial } from "@/components/app/Catalogue";
import { item, response } from "./helpers/app-fixtures";
import { installLocalStorage, mockFetch, query, setNarrow } from "./helpers/app-env";
import { push } from "./helpers/app-next-navigation";

const chat = vi.hoisted(() => ({ open: false, setOpen: vi.fn() }));
vi.mock("next/navigation", () => import("./helpers/app-next-navigation"));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));
vi.mock("@/components/app/ChatProvider", () => ({ useChat: () => chat }));

const initial = (data = response(), qs = ""): Initial => ({ qs, data });
/** A backend that answers by the query string: the page asked for, `items=0` (the sheet's count), or anything. */
const backend = (over: (params: URLSearchParams) => Parameters<typeof response>[0] = () => ({})) =>
  mockFetch((url) => {
    const params = new URL(url, "http://x").searchParams;
    if (params.has("items")) return response({ total: 7, items: undefined });
    return response({ page: Number(params.get("page")) || 1, ...over(params) });
  });

function start(url = "/", opts: { initial?: Initial | null; narrow?: boolean } = {}) {
  window.history.replaceState(null, "", url);
  setNarrow(!!opts.narrow);
  return render(<Catalogue initial={opts.initial} />);
}

beforeEach(() => {
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  installLocalStorage();
  sessionStorage.clear();
  chat.open = false;
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  push.mockClear();
  chat.setOpen.mockClear();
});

const cards = () => screen.getAllByRole("link").filter((a) => a.className.includes("pf-card"));
const rail = () => screen.getByRole("complementary", { name: "Filters" });

describe("loading", () => {
  it("uses the server's answer without asking again", () => {
    const f = mockFetch(() => {
      throw new Error("not expected");
    });
    start("/", { initial: initial() });
    expect(f).not.toHaveBeenCalled();
    expect(cards()).toHaveLength(2);
    expect(screen.getByText("2 phones · lowest prices on idealo.it")).toBeTruthy();
    expect(screen.getByRole("searchbox", { name: "Search 2,295 phones" })).toBeTruthy();
  });

  it("shows placeholders, then the phones, when the server had no answer", async () => {
    backend();
    start("/");
    expect(screen.getByText("Loading phones…")).toBeTruthy();
    expect(document.querySelectorAll(".pf-card-loading")).toHaveLength(24);
    await screen.findByText("2 phones · lowest prices on idealo.it");
    expect(cards()).toHaveLength(2);
    expect(fetch).toHaveBeenCalledWith("/api/phones", expect.anything());
  });

  it("counts one phone in the singular and says how many a price sort leaves out", async () => {
    start("/", { initial: initial(response({ total: 1, items: [item("a-1")], hiddenBySort: 1500 })) });
    expect(
      screen.getByText(
        "1 phone · lowest prices on idealo.it · 1,500 without a € price are hidden while sorting by price",
      ),
    ).toBeTruthy();
  });

  it("shows an error with a retry when the backend is down", async () => {
    const user = userEvent.setup();
    let up = false;
    mockFetch(() => {
      if (!up) throw new Error("down");
      return response();
    });
    start("/");
    await screen.findByText("Couldn't load the phones");
    up = true;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText("2 phones · lowest prices on idealo.it");
  });

  it("does not take an aborted request for a failure", async () => {
    mockFetch((url, init) => {
      if (url === "/api/phones") {
        return new Promise((_, reject) =>
          init!.signal!.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))),
        );
      }
      return response();
    });
    start("/");
    act(() => window.history.pushState(null, "", "/?ram=8"));
    await screen.findByText("2 phones · lowest prices on idealo.it");
    expect(screen.queryByText("Couldn't load the phones")).toBeNull();
  });

  it("takes the server's answer when a navigation brings one", async () => {
    const f = mockFetch(() => {
      throw new Error("not expected");
    });
    const { rerender } = start("/", { initial: initial() });
    rerender(<Catalogue initial={initial(response({ total: 9, items: [item("z-9")] }), "ram=8")} />);
    act(() => window.history.pushState(null, "", "/?ram=8"));
    await screen.findByText("9 phones · lowest prices on idealo.it");
    expect(f).not.toHaveBeenCalled();
  });

  it("remembers where the catalogue was, for the datasheet's back button", () => {
    start("/?ram=8", { initial: initial(response(), "ram=8") });
    expect(sessionStorage.getItem(BACK_KEY)).toBe("/?ram=8");
  });

  it("copes with storage that throws", async () => {
    const user = userEvent.setup();
    for (const store of [localStorage, Storage.prototype])
      for (const m of ["getItem", "setItem"] as const)
        vi.spyOn(store, m).mockImplementation(() => {
          throw new Error("blocked");
        });
    start("/", { initial: initial() });
    await user.click(screen.getByRole("radio", { name: "Table" }));
    expect(screen.getByRole("region", { name: "Phones as a table" })).toBeTruthy();
  });
});

describe("cards and table", () => {
  it("opens a datasheet from a card", async () => {
    start("/", { initial: initial() });
    await userEvent.click(screen.getByRole("link", { name: "Acme a-1" }));
    expect(push).toHaveBeenCalledWith("/phone/a-1");
  });

  it("switches to the table, remembers it, sorts by a column and opens a row", async () => {
    const user = userEvent.setup();
    backend();
    start("/", { initial: initial() });
    await user.click(screen.getByRole("radio", { name: "Table" }));
    expect(localStorage.getItem("pf-view")).toBe("table");
    await user.click(
      within(screen.getByRole("region", { name: "Phones as a table" })).getByRole("button", { name: /^Price/ }),
    );
    expect(query()).toEqual({ sort: "price", dir: "desc" });
    await user.click(screen.getByRole("link", { name: "Acme b-2" }));
    expect(push).toHaveBeenCalledWith("/phone/b-2");
    await user.click(screen.getByRole("radio", { name: "Grid" }));
    expect(localStorage.getItem("pf-view")).toBe("grid");
  });

  it("opens in the table the browser last used", async () => {
    localStorage.setItem("pf-view", "table");
    start("/", { initial: initial() });
    expect(await screen.findByRole("region", { name: "Phones as a table" })).toBeTruthy();
  });
});

describe("search, sort and pages", () => {
  it("searches once typing rests, from page 1, and clears", async () => {
    const user = userEvent.setup();
    backend();
    start("/?page=2", { initial: initial(response({ page: 2, pageCount: 3, total: 50 }), "page=2") });
    await user.type(screen.getByRole("searchbox", { name: /^Search/ }), "pixel");
    await waitFor(() => expect(query()).toEqual({ q: "pixel" }));
    await user.click(screen.getByRole("button", { name: "Clear search" }));
    await waitFor(() => expect(query()).toEqual({}));
  });

  it("sorts from the menu, naming a sort the menu lacks", async () => {
    const user = userEvent.setup();
    backend();
    start("/?sort=ram&dir=desc", { initial: initial(response(), "sort=ram&dir=desc") });
    const [menu] = screen.getAllByRole("combobox", { name: "Sort" });
    expect(within(menu).getByRole("option", { name: "RAM max, high to low" })).toBeTruthy();
    await user.selectOptions(menu, "price:asc");
    expect(query()).toEqual({ sort: "price", dir: "asc" });
  });

  it("names the other sorts the table can set", () => {
    start("/?sort=released&dir=asc", { initial: initial(response(), "sort=released&dir=asc") });
    expect(screen.getAllByRole("option", { name: "Oldest first" }).length).toBeGreaterThan(0);
    cleanup();
    start("/?sort=weight&dir=asc", { initial: initial(response(), "sort=weight&dir=asc") });
    expect(screen.getAllByRole("option", { name: "Weight, low to high" }).length).toBeGreaterThan(0);
    cleanup();
    start("/?sort=mystery&dir=desc", { initial: initial(response(), "sort=mystery&dir=desc") });
    expect(screen.getAllByRole("option", { name: "mystery, high to low" }).length).toBeGreaterThan(0);
  });

  it("goes to the next page and scrolls up while it loads", async () => {
    const user = userEvent.setup();
    backend((p) => ({ page: Number(p.get("page")) || 1, pageCount: 3, total: 50 }));
    start("/", { initial: initial(response({ pageCount: 3, total: 50 })) });
    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(query()).toEqual({ page: "2" });
    expect(window.scrollTo).toHaveBeenCalled();
    await screen.findByText("Page 2 of 3");
  });

  it("returns to the unfiltered catalogue from the brand", async () => {
    const user = userEvent.setup();
    backend();
    start("/?ram=8", { initial: initial(response(), "ram=8") });
    await user.click(screen.getByRole("link", { name: "Phone Finder" }));
    expect(window.location.search).toBe("");
  });
});

describe("filters", () => {
  it("shows the active filters and removes or clears them", async () => {
    const user = userEvent.setup();
    backend();
    start("/?ram=8&f=nfc&q=pixel&sort=price&dir=asc", {
      initial: initial(response(), "q=pixel&ram=8&f=nfc&sort=price&dir=asc"),
    });
    const active = within(screen.getByRole("group", { name: "Active filters" }));
    await user.click(active.getByRole("button", { name: "Remove filter 8+ GB RAM" }));
    expect(query()).toEqual({ q: "pixel", f: "nfc", sort: "price", dir: "asc" });
    await user.click(
      within(await screen.findByRole("group", { name: "Active filters" })).getByRole("button", { name: "Clear all" }),
    );
    expect(query()).toEqual({ sort: "price", dir: "asc" });
  });

  it("counts the filters on the button", () => {
    start("/?ram=8&f=nfc", { initial: initial(response(), "ram=8&f=nfc") });
    expect(screen.getAllByRole("button", { name: "Filters · 2" })).toHaveLength(2);
  });

  it("applies a change from the rail once it rests", async () => {
    const user = userEvent.setup();
    backend();
    start("/", { initial: initial() });
    await user.click(within(rail()).getByRole("switch", { name: "NFC" }));
    expect(within(rail()).getByRole("switch", { name: "NFC" }).getAttribute("aria-checked")).toBe("true");
    expect(query()).toEqual({});
    await waitFor(() => expect(query()).toEqual({ f: "nfc" }));
  });

  it("applies the sheet's filters when 'Show' is chosen", async () => {
    const user = userEvent.setup();
    backend();
    start("/", { initial: initial(), narrow: true });
    await user.click(screen.getAllByRole("button", { name: "Filters" })[0]);
    const sheet = within(screen.getByRole("dialog", { name: "Filters" }));
    // Phones: only Price and Brand are open at first.
    expect(sheet.queryByRole("switch", { name: "NFC" })).toBeNull();
    await user.click(sheet.getByRole("button", { name: "Features" }));
    await user.click(sheet.getByRole("switch", { name: "NFC" }));
    await user.click(await sheet.findByRole("button", { name: "Show 7 phones" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(query()).toEqual({ f: "nfc" });
  });

  it("clears the sheet's draft but keeps the search, and drops it when closed", async () => {
    const user = userEvent.setup();
    backend();
    start("/?q=pixel&ram=8", { initial: initial(response(), "q=pixel&ram=8"), narrow: true });
    await user.click(screen.getAllByRole("button", { name: "Filters · 1" })[0]);
    const sheet = within(screen.getByRole("dialog", { name: "Filters" }));
    await user.click(sheet.getByRole("button", { name: "Clear all" }));
    await user.click(sheet.getByRole("button", { name: "Close filters" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(query()).toEqual({ q: "pixel", ram: "8" });
    await user.click(screen.getAllByRole("button", { name: "Filters · 1" })[0]);
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Clear all" }));
    await user.click(await screen.findByRole("button", { name: "Show 7 phones" }));
    expect(query()).toEqual({ q: "pixel" });
  });
});

describe("the drawer beside the chat", () => {
  const openDrawer = async (user: ReturnType<typeof userEvent.setup>) => {
    await user.click(screen.getAllByRole("button", { name: /^Filters/ })[1]);
    return screen.getByRole("dialog", { name: "Filters" });
  };

  it("opens, filters and closes by button, scrim and Escape", async () => {
    const user = userEvent.setup();
    backend();
    chat.open = true;
    start("/", { initial: initial() });
    let drawer = await openDrawer(user);
    await user.click(within(drawer).getByRole("switch", { name: "NFC" }));
    await waitFor(() => expect(query()).toEqual({ f: "nfc" }));
    await user.click(within(drawer).getByRole("button", { name: "Close filters" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    drawer = await openDrawer(user);
    await user.click(document.querySelector(".app-drawer-scrim")!);
    expect(screen.queryByRole("dialog")).toBeNull();
    await openDrawer(user);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("goes away when the chat closes", async () => {
    const user = userEvent.setup();
    chat.open = true;
    const { rerender } = start("/", { initial: initial() });
    await openDrawer(user);
    chat.open = false;
    rerender(<Catalogue initial={initial()} />);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("when nothing matches", () => {
  const none = (over: Parameters<typeof response>[0] = {}) => response({ total: 0, items: [], ...over });
  const status = () => within(screen.getByRole("status"));

  it("offers the corrected search, with the count", async () => {
    const user = userEvent.setup();
    backend();
    start("/?q=pixle", { initial: initial(none({ didYouMean: { q: "pixel", count: 3 } }), "q=pixle") });
    expect(screen.getByText("Nothing called 'pixle'. Did you mean 'pixel'?")).toBeTruthy();
    await user.click(status().getByRole("button", { name: "Show 3 phones for 'pixel'" }));
    expect(query()).toEqual({ q: "pixel" });
  });

  it("clears a misspelt search, in the singular too", async () => {
    const user = userEvent.setup();
    backend();
    start("/?q=pixle", { initial: initial(none({ didYouMean: { q: "pixel", count: 1 } }), "q=pixle") });
    expect(status().getByRole("button", { name: "Show 1 phone for 'pixel'" })).toBeTruthy();
    await user.click(status().getByRole("button", { name: "Clear search" }));
    expect(query()).toEqual({});
  });

  it("sends a search that only found nothing to the assistant or back", async () => {
    const user = userEvent.setup();
    backend();
    start("/?q=zzz", { initial: initial(none(), "q=zzz") });
    expect(screen.getByText(/Check the spelling, or ask the assistant/)).toBeTruthy();
    await user.click(status().getByRole("button", { name: "Ask the assistant" }));
    expect(chat.setOpen).toHaveBeenCalledWith(true);
    await user.click(status().getByRole("button", { name: "Clear search" }));
    expect(query()).toEqual({});
  });

  it("names the filter that would bring the most phones back", async () => {
    const user = userEvent.setup();
    backend();
    start("/?ram=16&f=nfc", { initial: initial(none({ relax: { ram: 12, nfc: 3 } }), "ram=16&f=nfc") });
    expect(screen.getByText("Reset the RAM to see 12 phones.")).toBeTruthy();
    await user.click(status().getByRole("button", { name: "Reset RAM" }));
    expect(query()).toEqual({ f: "nfc" });
  });

  it("says 'phone' for one, and clears everything on request", async () => {
    const user = userEvent.setup();
    backend();
    start("/?ram=16&f=nfc&sort=price&dir=asc", {
      initial: initial(none({ relax: { ram: 1 } }), "ram=16&f=nfc&sort=price&dir=asc"),
    });
    expect(screen.getByText("Reset the RAM to see 1 phone.")).toBeTruthy();
    await user.click(status().getByRole("button", { name: "Clear all" }));
    expect(query()).toEqual({ sort: "price", dir: "asc" });
  });

  it("admits that no single change helps", async () => {
    const user = userEvent.setup();
    backend();
    start("/?ram=16&f=nfc", { initial: initial(none({ relax: { ram: 0 } }), "ram=16&f=nfc") });
    expect(screen.getByText("No single change brings phones back. Clear all to see 2,295 phones.")).toBeTruthy();
    await user.click(status().getByRole("button", { name: "Clear all" }));
    expect(query()).toEqual({});
  });
});
