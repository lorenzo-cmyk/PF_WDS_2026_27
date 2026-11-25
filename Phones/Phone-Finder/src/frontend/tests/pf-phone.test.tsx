// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  Datasheet,
  EmptyState,
  NetworkCombos,
  Pagination,
  PhoneCard,
  PhoneTable,
  Plate,
  SpecMeter,
} from "@/components/pf";
import type { TableColumn, TableRow } from "@/components/pf/types";

afterEach(cleanup);

describe("Plate", () => {
  it("shows the picture, or the brand when there is none", () => {
    const { container, rerender } = render(<Plate image="/a.jpg" brand="Acme" alt="Acme One" />);
    expect(container.querySelector("img")!.getAttribute("src")).toBe("/a.jpg");
    rerender(<Plate brand="Acme" />);
    expect(screen.getByText("Acme")).toBeTruthy();
    rerender(<Plate image="/a.jpg" brand="Acme" />);
    expect(container.querySelector("img")!.getAttribute("alt")).toBe("");
  });
});

describe("PhoneCard variants", () => {
  it("loading is a skeleton", () => {
    render(<PhoneCard brand="" name="" loading />);
    expect(screen.getByLabelText("Loading phone").getAttribute("aria-busy")).toBe("true");
  });

  it("compact shows the note and the price", () => {
    render(<PhoneCard brand="Acme" name="One" compact note="Big battery" price="€300" href="/p" />);
    expect(screen.getByText("Big battery")).toBeTruthy();
    expect(screen.getByText("€300")).toBeTruthy();
    render(<PhoneCard brand="Acme" name="Two" compact />);
    expect(screen.getByText("Price not listed")).toBeTruthy();
  });

  it("full shows status, announced date and spec details", () => {
    render(
      <PhoneCard
        brand="Acme"
        name="One"
        announced="1 May 2025"
        status="Coming soon"
        specs={{ soc: { value: "Chip", detail: "4 nm" }, memory: { value: "8 GB" } }}
      />,
    );
    expect(screen.getByText("Announced 1 May 2025")).toBeTruthy();
    expect(screen.getByText("Coming soon")).toBeTruthy();
    expect(screen.getByText("4 nm")).toBeTruthy();
    expect(screen.getByText("8 GB")).toBeTruthy();
  });
});

describe("PhoneTable", () => {
  const columns: TableColumn[] = [
    { key: "price", label: "Price", numeric: true, sortable: true },
    { key: "soc", label: "Chipset" },
  ];
  const rows: TableRow[] = [
    { href: "/a", brand: "A", name: "Cheap", cells: { price: "€100", soc: "x" }, num: { price: 100 } },
    { href: "/b", brand: "B", name: "Dear", cells: { price: "€900", soc: "" }, num: { price: 900 } },
    { href: "/c", brand: "C", name: "None", image: "/c.jpg", cells: { price: null }, num: { price: null } },
    { href: "/d", brand: "D", name: "Also none", cells: {}, num: { price: null } },
  ];
  const names = () => screen.getAllByRole("rowheader").map((r) => r.textContent);

  it("sorts on its own: high to low first, then low to high, missing last", async () => {
    render(<PhoneTable columns={columns} rows={rows} />);
    expect(names()[0]).toContain("Cheap");
    await userEvent.click(screen.getByRole("button", { name: /Price/ }));
    expect(names()[0]).toContain("Dear");
    expect(names()[2]).toContain("None");
    expect(screen.getByRole("columnheader", { name: /Price/ }).getAttribute("aria-sort")).toBe("descending");
    await userEvent.click(screen.getByRole("button", { name: /Price/ }));
    expect(names()[0]).toContain("Cheap");
    expect(screen.getByRole("columnheader", { name: /Price/ }).getAttribute("aria-sort")).toBe("ascending");
    expect(screen.getAllByText("Not listed").length).toBeGreaterThan(0);
  });

  it("starts from defaultSort", () => {
    render(<PhoneTable columns={columns} rows={rows} defaultSort={{ key: "price", dir: "asc" }} />);
    expect(names()[0]).toContain("Cheap");
    expect(names()[1]).toContain("Dear");
  });

  it("leaves sorting to the caller when onSort is given", async () => {
    const onSort = vi.fn();
    const { rerender } = render(<PhoneTable columns={columns} rows={rows} onSort={onSort} sort={null} />);
    await userEvent.click(screen.getByRole("button", { name: /Price/ }));
    expect(onSort).toHaveBeenCalledWith({ key: "price", dir: "desc" });
    expect(names()[0]).toContain("Cheap");
    rerender(<PhoneTable columns={columns} rows={rows} onSort={onSort} sort={{ key: "price", dir: "desc" }} />);
    await userEvent.click(screen.getByRole("button", { name: /Price/ }));
    expect(onSort).toHaveBeenLastCalledWith({ key: "price", dir: "asc" });
  });

  it("sorts two rows with no value as equal, and opens a row", () => {
    const onOpen = vi.fn();
    render(
      <PhoneTable
        columns={columns}
        rows={[rows[2], rows[3]]}
        defaultSort={{ key: "price", dir: "desc" }}
        onOpen={onOpen}
      />,
    );
    fireEvent.click(screen.getByRole("link", { name: "C None" }));
    expect(onOpen).toHaveBeenCalledWith(rows[2], expect.anything());
  });

  it("sorts a row without a number after one with it, whichever comes first", () => {
    render(<PhoneTable columns={columns} rows={[rows[2], rows[0]]} defaultSort={{ key: "price", dir: "asc" }} />);
    expect(names()[0]).toContain("Cheap");
  });

  it("works with nothing", () => {
    render(<PhoneTable columns={undefined as never} rows={undefined as never} />);
    expect(screen.getByRole("columnheader", { name: "Phone" })).toBeTruthy();
  });
});

describe("SpecMeter", () => {
  it("places the phone along the histogram and clamps outside", () => {
    const m = {
      label: "Battery",
      value: "5,000 mAh",
      min: 0,
      max: 100,
      bins: [1, 4, 2, 0],
      sentence: "More than most.",
    };
    const { container, rerender } = render(<SpecMeter {...m} at={60} />);
    expect(container.querySelector("i.at")).toBeTruthy();
    expect(screen.getByText("More than most.")).toBeTruthy();
    rerender(<SpecMeter {...m} at={500} />);
    expect(container.querySelectorAll("i")[3].className).toBe("at");
    rerender(<SpecMeter {...m} at={-5} />);
    expect(container.querySelectorAll("i")[0].className).toBe("at");
  });
});

describe("Pagination", () => {
  it("shows counts, steps, jumps, gaps, and disables the ends", () => {
    const onChange = vi.fn();
    render(<Pagination page={5} pageCount={20} perPage={10} total={195} onChange={onChange} />);
    expect(screen.getByText("41–50 of 195 phones")).toBeTruthy();
    expect(screen.getByText("Page 5 of 20")).toBeTruthy();
    expect(screen.getAllByText("…").length).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "Previous page" }));
    expect(onChange).toHaveBeenLastCalledWith(4);
    fireEvent.click(screen.getByRole("button", { name: "20" }));
    expect(onChange).toHaveBeenLastCalledWith(20);
    fireEvent.click(screen.getByRole("button", { name: "5" }));
    expect(onChange).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("button", { name: "5" }).getAttribute("aria-current")).toBe("page");
  });

  it("caps the last page's count at the total, and defaults to one page", () => {
    const { rerender } = render(<Pagination page={20} pageCount={20} perPage={10} total={195} />);
    expect(screen.getByText("191–195 of 195 phones")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Next page" }) as HTMLButtonElement).disabled).toBe(true);
    rerender(<Pagination page={undefined as never} pageCount={undefined as never} />);
    expect(screen.getByText("Page 1 of 1")).toBeTruthy();
    expect(screen.queryByText(/of .* phones/)).toBeNull();
  });
});

describe("EmptyState", () => {
  it("renders only what it is given", () => {
    const { container } = render(<EmptyState title="None" />);
    expect(container.querySelector(".pf-empty-body")).toBeNull();
    expect(container.querySelector(".pf-empty-action")).toBeNull();
  });
});

describe("NetworkCombos", () => {
  it("says Not listed for what the capabilities lack", () => {
    render(<NetworkCombos />);
    expect(screen.getAllByText("Not listed").length).toBe(4);
    expect(screen.getByText(/minimums/)).toBeTruthy();
  });

  it("lists capabilities and combos in order, with same-band and missing carriers", () => {
    render(
      <NetworkCombos
        capabilities={{
          lte_ca_max: 5,
          nr_nsa: "partial",
          nr_bands: [1, 78],
          nr_ca_intra: true,
          nr_ca_inter: true,
          endc_combos: [
            { nr: [78, 78], lte_cc: 2 },
            { nr: [1] },
            { nr: [1, 78], lte_cc: 1 },
            { nr: [1, 3], lte_cc: 1 },
          ],
        }}
      />,
    );
    expect(screen.getByText("Partly")).toBeTruthy();
    expect(screen.getByText("n1, n78")).toBeTruthy();
    expect(screen.getByText("In one band and across bands")).toBeTruthy();
    expect(screen.getByText("n78 + n78 (same band)")).toBeTruthy();
    expect(screen.getByText("Not given")).toBeTruthy();
    const rowHeads = within(screen.getByRole("region", { name: "5G and LTE combinations" }))
      .getAllByRole("rowheader")
      .map((r) => r.textContent);
    expect(rowHeads).toEqual(["n1", "n1 + n3", "n1 + n78", "n78 + n78 (same band)"]);
  });

  it("words the other aggregation and the states", () => {
    const { rerender } = render(<NetworkCombos capabilities={{ nr_ca_intra: true, nr_nsa: "yes" }} />);
    expect(screen.getByText("In one band")).toBeTruthy();
    expect(screen.getByText("Yes")).toBeTruthy();
    rerender(<NetworkCombos capabilities={{ nr_ca_inter: true }} />);
    expect(screen.getByText("Across bands")).toBeTruthy();
  });
});

describe("Datasheet", () => {
  it("loading is a skeleton, with the back button when asked", () => {
    const onBack = vi.fn();
    render(<Datasheet brand="" name="" groups={[]} loading onBack={onBack} />);
    expect(screen.getByLabelText("Loading datasheet").getAttribute("aria-busy")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Catalogue" }));
    expect(onBack).toHaveBeenCalled();
  });

  it("shows the head, the glance meters and every group", () => {
    render(
      <Datasheet
        brand="Acme"
        name="One"
        released="1 May 2025"
        price="€300"
        priceNote="Lowest price on idealo.it, 20 Nov 2026"
        status="Discontinued"
        new
        catalogueSize="2,295"
        glance={[{ label: "Price", value: "€300", at: 5, min: 0, max: 10, bins: [1, 2], sentence: "Mid." }]}
        groups={[
          {
            title: "Display & Co.",
            rows: [
              { label: "Size", value: "6.1 in" },
              { label: "Notch", value: null },
              { label: "Empty", value: "" },
            ],
          },
          { title: "Network combos", content: <p>custom body</p> },
          { title: "Bare" },
        ]}
      />,
    );
    expect(screen.getByRole("heading", { level: 1, name: "One" })).toBeTruthy();
    expect(screen.getByText("New")).toBeTruthy();
    expect(screen.getByText("Discontinued")).toBeTruthy();
    expect(screen.getByText("Lowest price on idealo.it, 20 Nov 2026").tagName).toBe("DIV"); // no page: no link
    expect(screen.getByText(/against all 2,295 phones/)).toBeTruthy();
    expect(screen.getByText("6.1 in")).toBeTruthy();
    expect(screen.getAllByText("Not listed").length).toBe(2);
    expect(screen.getByText("custom body")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Display & Co." }).getAttribute("href")).toBe("#pf-g-display-co-");
    expect(screen.queryByRole("button", { name: "Catalogue" })).toBeNull();
  });

  it("links the price note to the product's page on idealo.it, in a new tab", () => {
    render(
      <Datasheet
        brand="Acme"
        name="One"
        price="€300"
        priceNote="Lowest price on idealo.it, 23 Nov 2026 · 8 offers"
        priceHref="https://www.idealo.it/confronta-prezzi/1/acme-one.html"
        groups={[]}
      />,
    );
    const a = screen.getByRole("link", { name: "Lowest price on idealo.it, 23 Nov 2026 · 8 offers" });
    expect(a.getAttribute("href")).toBe("https://www.idealo.it/confronta-prezzi/1/acme-one.html");
    expect(a.getAttribute("target")).toBe("_blank");
    expect(a.getAttribute("rel")).toBe("noopener noreferrer");
  });

  it("lists the configurations under the price; tapping one shows its listings, each linked to idealo.it", () => {
    const versions = [
      {
        label: "256 GB · 8 GB RAM",
        price: "€838",
        detail: "2 listings on idealo.it",
        listings: [
          {
            name: "Acme One 256GB Sage",
            price: "€838",
            offers: "43 offers",
            href: "https://www.idealo.it/confronta-prezzi/1/sage.html",
          },
          { name: "Acme One 256GB White", price: "€847", offers: "1 offer" }, // no page: no link
        ],
      },
      { label: "1 TB · 12 GB RAM", detail: "Not on idealo.it" },
      { label: "1 TB · 16 GB RAM", detail: "Not on idealo.it" },
      { label: "2 TB · 16 GB RAM", detail: "Not on idealo.it" },
      { label: "4 TB · 16 GB RAM", detail: "Not on idealo.it" },
      {
        label: "Other listings",
        price: "€900",
        detail: "1 listing, configuration unknown",
        listings: [{ name: "Acme One", price: "€900", offers: "2 offers" }],
      },
    ];
    render(<Datasheet brand="Acme" name="One" price="€838" versions={versions} groups={[]} />);
    expect(screen.getByRole("region", { name: "Versions on idealo.it" }).textContent).toContain(
      "Versions on idealo.it",
    );
    // a configuration with listings is a disclosure: its line is the summary, its listings inside
    const line = screen.getByText("256 GB · 8 GB RAM").closest("summary");
    expect(line?.className).toContain("pf-version");
    expect(line?.textContent).toBe("256 GB · 8 GB RAM€8382 listings on idealo.it");
    const item = line?.closest("details");
    expect(item?.className).toBe("pf-version-item");
    expect(item?.open).toBe(false);
    fireEvent.click(line as HTMLElement);
    expect(item?.open).toBe(true);
    const sage = screen.getByRole("link", { name: /Acme One 256GB Sage/ });
    expect(sage.getAttribute("href")).toBe("https://www.idealo.it/confronta-prezzi/1/sage.html");
    expect(sage.getAttribute("target")).toBe("_blank");
    expect(sage.getAttribute("rel")).toBe("noopener noreferrer");
    expect(sage.textContent).toBe("Acme One 256GB Sage€83843 offers");
    expect(screen.getByText("Acme One 256GB White").closest("a")).toBeNull();
    expect(screen.getByText("1 offer")).toBeTruthy();
    // with none, a plain greyed line
    const none = screen.getByText("1 TB · 12 GB RAM").closest(".pf-version");
    expect(none?.tagName).toBe("DIV");
    expect(none?.className).toContain("pf-version-none");
    expect(none?.textContent).toBe("1 TB · 12 GB RAMNot on idealo.it");
    expect(screen.getByText("2 more").tagName).toBe("SUMMARY");
    expect(screen.getByText("Other listings").closest(".pf-versions-more")).toBeTruthy();
    expect(screen.getByText("1 TB · 16 GB RAM").closest(".pf-versions-more")).toBeNull();
  });

  it("shows Amazon.it beside idealo on a configuration's line, and each shop's listings under its name", () => {
    const amazon = {
      price: "€949",
      detail: "2 listings on Amazon.it",
      listings: [
        {
          name: "Acme One 256 GB: display 6,3 con ProMotion, chip A19, fotocamera frontale, Nero",
          price: "€949",
          seen: "24 Nov 2026",
          href: "https://www.amazon.it/dp/B000000001",
        },
        { name: "Acme One 256GB Blu", price: "€959", seen: "23 Nov 2026", href: "https://www.amazon.it/dp/B000000002" },
      ],
    };
    const versions = [
      {
        label: "256 GB · 8 GB RAM",
        price: "€838",
        detail: "1 listing on idealo.it",
        listings: [{ name: "Acme One 256GB Sage", price: "€838", offers: "43 offers" }],
        amazon,
      },
      {
        label: "1 TB · 12 GB RAM",
        detail: "No listing matched",
        amazon: { ...amazon, listings: [amazon.listings[0]] },
      },
      { label: "2 TB · 16 GB RAM", detail: "Not on idealo.it" },
    ];
    render(<Datasheet brand="Acme" name="One" price="€838" versions={versions} groups={[]} />);
    // the heading names both shops, as soon as one line has Amazon.it
    expect(screen.getByRole("region", { name: "Versions on idealo.it and Amazon.it" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Versions on idealo.it" })).toBeNull();
    const line = screen.getByText("256 GB · 8 GB RAM").closest("summary");
    // idealo's price and count as before, then Amazon.it's count and price on a line of their own
    expect(line?.textContent).toBe("256 GB · 8 GB RAM€8381 listing on idealo.it2 listings on Amazon.it€949");
    expect(line?.querySelector(".pf-version-amazon")?.textContent).toBe("2 listings on Amazon.it");
    expect(line?.querySelector(".pf-version-amazon-price")?.textContent).toBe("€949");
    fireEvent.click(line as HTMLElement);
    const item = line?.closest("details") as HTMLElement;
    const sources = Array.from(item.querySelectorAll(".pf-listing-source")).map((e) => e.textContent);
    expect(sources).toEqual(["idealo.it", "Amazon.it"]);
    const lists = item.querySelectorAll(".pf-listing-list");
    expect(lists[0].className).toBe("pf-listing-list"); // idealo's lines are as they were
    expect(lists[1].className).toContain("pf-listing-list-amazon");
    // an Amazon.it line says the day it was scraped where idealo's says its offers, and links to amazon.it
    const first = within(item).getByRole("link", { name: /Acme One 256 GB: display/ });
    expect(first.getAttribute("href")).toBe("https://www.amazon.it/dp/B000000001");
    expect(first.getAttribute("target")).toBe("_blank");
    expect(first.getAttribute("rel")).toBe("noopener noreferrer");
    expect(first.querySelector(".pf-listing-offers")?.textContent).toBe("24 Nov 2026");
    expect(first.querySelector(".pf-listing-name")?.getAttribute("title")).toBe(amazon.listings[0].name); // all of it
    expect(screen.getByText("Acme One 256GB Sage").getAttribute("title")).toBeNull(); // idealo's are not clamped
    // sold on Amazon.it only: no idealo price, but not greyed out as sold nowhere; opened, its own shop alone
    const only = screen.getByText("1 TB · 12 GB RAM").closest("summary");
    expect(only?.textContent).toBe("1 TB · 12 GB RAMNo listing matched2 listings on Amazon.it€949");
    fireEvent.click(only as HTMLElement);
    const alone = only?.closest("details") as HTMLElement;
    expect(Array.from(alone.querySelectorAll(".pf-listing-source")).map((e) => e.textContent)).toEqual(["Amazon.it"]);
    expect(alone.querySelectorAll("a.pf-listing").length).toBe(1);
    // with neither, as before
    const none = screen.getByText("2 TB · 16 GB RAM").closest(".pf-version");
    expect(none?.className).toContain("pf-version-none");
  });

  it("keeps the line the price comes from in sight, even past the first few", () => {
    const v = (label: string, price?: string, source?: boolean) => ({
      label,
      price,
      source,
      detail: price ? "1 listing" : "No listing matched",
    });
    // "a" and "Other listings" both read €700; the backend marks the one the price comes from
    const marked = [v("a", "€700"), v("b"), v("c"), v("d"), v("e"), v("f"), v("Other listings", "€700", true)];
    const { unmount } = render(<Datasheet brand="Acme" name="One" price="€700" versions={marked} groups={[]} />);
    expect(screen.getByText("Other listings").closest(".pf-versions-more")).toBeNull();
    expect(screen.getByText("e").closest(".pf-versions-more")).toBeTruthy();
    expect(screen.getByText("2 more").tagName).toBe("SUMMARY");
    unmount();
    const first = [v("a", "€700", true), v("b"), v("c"), v("d"), v("e"), v("f"), v("Other listings", "€700")];
    render(<Datasheet brand="Acme" name="One" price="€700" versions={first} groups={[]} />);
    expect(screen.getByText("Other listings").closest(".pf-versions-more")).toBeTruthy(); // the source is in sight
  });

  it("never hides a single line, even once the price's line is pulled into sight", () => {
    const v = (label: string, price?: string, source?: boolean) => ({
      label,
      price,
      source,
      detail: price ? "1 listing" : "No listing matched",
    });
    // 4 shown, the 6th pulled up as the source: one line ("e") would be left hidden
    const six = [v("a", "€749"), v("b"), v("c"), v("d"), v("e"), v("Other listings", "€700", true)];
    render(<Datasheet brand="Acme" name="One" price="€700" versions={six} groups={[]} />);
    expect(screen.queryByText(/more$/)).toBeNull();
    expect(screen.getByText("e").closest(".pf-versions-more")).toBeNull();
    const labels = Array.from(document.querySelectorAll(".pf-version-label")).map((e) => e.textContent);
    expect(labels).toEqual(["a", "b", "c", "d", "e", "Other listings"]); // in their order
  });

  it("shows a fifth line rather than hiding it, and no list without versions", () => {
    const v = (label: string) => ({ label, detail: "Not on idealo.it" });
    const { unmount } = render(
      <Datasheet brand="Acme" name="One" versions={["a", "b", "c", "d", "e"].map(v)} groups={[]} />,
    );
    expect(screen.queryByText(/more$/)).toBeNull();
    expect(screen.getByText("e").closest("details")).toBeNull();
    unmount();
    render(<Datasheet brand="Acme" name="One" versions={[]} groups={[]} />);
    expect(screen.queryByRole("region", { name: "Versions on idealo.it" })).toBeNull();
  });

  it("copes with no price, no glance and no groups", () => {
    render(<Datasheet brand="Acme" name="One" groups={undefined as never} />);
    expect(screen.getByText("Not listed")).toBeTruthy();
    expect(screen.getByText("Date not listed")).toBeTruthy();
    expect(screen.queryByLabelText("At a glance")).toBeNull();
  });

  it("the glance heading copes with no catalogue size", () => {
    render(
      <Datasheet
        brand="A"
        name="B"
        groups={[]}
        glance={[{ label: "Price", value: "€1", at: 1, min: 0, max: 2, bins: [1], sentence: "s" }]}
      />,
    );
    expect(screen.getByText(/against all phones/)).toBeTruthy();
  });
});
