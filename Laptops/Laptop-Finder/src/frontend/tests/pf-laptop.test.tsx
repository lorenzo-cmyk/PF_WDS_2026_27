// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Datasheet, EmptyState, Pagination, LaptopCard, LaptopTable, Plate, SpecMeter } from "@/components/pf";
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

describe("LaptopCard variants", () => {
  it("loading is a skeleton", () => {
    render(<LaptopCard brand="" name="" loading />);
    expect(screen.getByLabelText("Loading laptop").getAttribute("aria-busy")).toBe("true");
  });

  it("compact shows the note and the price", () => {
    render(<LaptopCard brand="Acme" name="One" compact note="Big battery" price="€300" href="/p" />);
    expect(screen.getByText("Big battery")).toBeTruthy();
    expect(screen.getByText("€300")).toBeTruthy();
    render(<LaptopCard brand="Acme" name="Two" compact />);
    expect(screen.getByText("Price not listed")).toBeTruthy();
  });

  it("full shows the offers and spec details", () => {
    const { rerender } = render(
      <LaptopCard
        brand="Acme"
        name="One"
        offers={1}
        specs={{ cpu: { value: "Core 5", detail: "8c/12t" }, memory: { value: "16 GB RAM" } }}
      />,
    );
    expect(screen.getByText("1 offer")).toBeTruthy();
    expect(screen.getByText("8c/12t")).toBeTruthy();
    expect(screen.getByText("16 GB RAM")).toBeTruthy();
    rerender(<LaptopCard brand="Acme" name="One" offers={3} />);
    expect(screen.getByText("3 offers")).toBeTruthy();
  });
});

describe("LaptopTable", () => {
  const columns: TableColumn[] = [
    { key: "price", label: "Price", numeric: true, sortable: true },
    { key: "cpu", label: "Processor" },
  ];
  const rows: TableRow[] = [
    { href: "/a", brand: "A", name: "Cheap", cells: { price: "€100", cpu: "x" }, num: { price: 100 } },
    { href: "/b", brand: "B", name: "Dear", cells: { price: "€900", cpu: "" }, num: { price: 900 } },
    { href: "/c", brand: "C", name: "None", image: "/c.jpg", cells: { price: null }, num: { price: null } },
    { href: "/d", brand: "D", name: "Also none", cells: {}, num: { price: null } },
  ];
  const names = () => screen.getAllByRole("rowheader").map((r) => r.textContent);

  it("sorts on its own: high to low first, then low to high, missing last", async () => {
    render(<LaptopTable columns={columns} rows={rows} />);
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
    render(<LaptopTable columns={columns} rows={rows} defaultSort={{ key: "price", dir: "asc" }} />);
    expect(names()[0]).toContain("Cheap");
    expect(names()[1]).toContain("Dear");
  });

  it("leaves sorting to the caller when onSort is given", async () => {
    const onSort = vi.fn();
    const { rerender } = render(<LaptopTable columns={columns} rows={rows} onSort={onSort} sort={null} />);
    await userEvent.click(screen.getByRole("button", { name: /Price/ }));
    expect(onSort).toHaveBeenCalledWith({ key: "price", dir: "desc" });
    expect(names()[0]).toContain("Cheap");
    rerender(<LaptopTable columns={columns} rows={rows} onSort={onSort} sort={{ key: "price", dir: "desc" }} />);
    await userEvent.click(screen.getByRole("button", { name: /Price/ }));
    expect(onSort).toHaveBeenLastCalledWith({ key: "price", dir: "asc" });
  });

  it("sorts two rows with no value as equal, and opens a row", () => {
    const onOpen = vi.fn();
    render(
      <LaptopTable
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
    render(<LaptopTable columns={columns} rows={[rows[2], rows[0]]} defaultSort={{ key: "price", dir: "asc" }} />);
    expect(names()[0]).toContain("Cheap");
  });

  it("works with nothing", () => {
    render(<LaptopTable columns={undefined as never} rows={undefined as never} />);
    expect(screen.getByRole("columnheader", { name: "Laptop" })).toBeTruthy();
  });
});

describe("SpecMeter", () => {
  it("places the laptop along the histogram and clamps outside", () => {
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
    expect(screen.getByText("41–50 of 195 laptops")).toBeTruthy();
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
    expect(screen.getByText("191–195 of 195 laptops")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Next page" }) as HTMLButtonElement).disabled).toBe(true);
    rerender(<Pagination page={undefined as never} pageCount={undefined as never} />);
    expect(screen.getByText("Page 1 of 1")).toBeTruthy();
    expect(screen.queryByText(/of .* laptops/)).toBeNull();
  });
});

describe("EmptyState", () => {
  it("renders only what it is given", () => {
    const { container } = render(<EmptyState title="None" />);
    expect(container.querySelector(".pf-empty-body")).toBeNull();
    expect(container.querySelector(".pf-empty-action")).toBeNull();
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
        price="€300"
        priceNote="Lowest price on idealo.it, 20 Nov 2026"
        useText="Office, Creator"
        catalogueSize="3,078"
        glance={[{ label: "Price", value: "€300", at: 5, min: 0, max: 10, bins: [1, 2], sentence: "Mid." }]}
        groups={[
          {
            title: "Display & Co.",
            rows: [
              { label: "Size", value: '14"' },
              { label: "Notch", value: null },
              { label: "Empty", value: "" },
            ],
          },
          { title: "Custom", content: <p>custom body</p> },
          { title: "Bare" },
        ]}
      />,
    );
    expect(screen.getByRole("heading", { level: 1, name: "One" })).toBeTruthy();
    expect(screen.getByText("Office, Creator")).toBeTruthy();
    expect(screen.getByText("Lowest price on idealo.it, 20 Nov 2026").tagName).toBe("DIV"); // no page: no link
    expect(screen.getByText(/against all 3,078 laptops/)).toBeTruthy();
    expect(screen.getByText('14"')).toBeTruthy();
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
        detail: "2 products on idealo.it",
        listings: [
          {
            name: "Acme One 256GB Sage",
            price: "€838",
            offers: "43 offers",
            href: "https://www.idealo.it/confronta-prezzi/1/sage.html",
          },
          { name: "Acme One 256GB White", price: "€847", offers: "1 offer", note: "Medium-confidence match" }, // no page, no link
        ],
      },
      { label: "1 TB · 12 GB RAM", price: "€900", detail: "1 product on idealo.it" },
      { label: "1 TB · 16 GB RAM", price: "€950", detail: "1 product on idealo.it" },
      { label: "2 TB · 16 GB RAM", price: "€990", detail: "1 product on idealo.it" },
      { label: "4 TB · 16 GB RAM", price: "€999", detail: "1 product on idealo.it" },
      {
        label: "Configuration not listed",
        price: "€900",
        detail: "1 product on idealo.it",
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
    expect(line?.textContent).toBe("256 GB · 8 GB RAM€8382 products on idealo.it");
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
    // a product with a medium-confidence match says so, small, under its name
    expect(screen.getByText("Medium-confidence match").className).toBe("pf-listing-note");
    // a version without products is a plain line, not a disclosure
    expect(screen.getByText("1 TB · 12 GB RAM").closest("summary")).toBeNull();
    expect(screen.getByText("2 more").tagName).toBe("SUMMARY");
    expect(screen.getByText("Configuration not listed").closest(".pf-versions-more")).toBeTruthy();
    expect(screen.getByText("1 TB · 16 GB RAM").closest(".pf-versions-more")).toBeNull();
  });

  it("keeps the line the price comes from in sight, even past the first few", () => {
    const v = (label: string, price = "€800", source?: boolean) => ({
      label,
      price,
      source,
      detail: "1 product on idealo.it",
    });
    // "a" and "Configuration not listed" both read €700; the backend marks the one the price comes from
    const marked = [
      v("a", "€700"),
      v("b"),
      v("c"),
      v("d"),
      v("e"),
      v("f"),
      v("Configuration not listed", "€700", true),
    ];
    const { unmount } = render(<Datasheet brand="Acme" name="One" price="€700" versions={marked} groups={[]} />);
    expect(screen.getByText("Configuration not listed").closest(".pf-versions-more")).toBeNull();
    expect(screen.getByText("e").closest(".pf-versions-more")).toBeTruthy();
    expect(screen.getByText("2 more").tagName).toBe("SUMMARY");
    unmount();
    const first = [v("a", "€700", true), v("b"), v("c"), v("d"), v("e"), v("f"), v("Configuration not listed", "€700")];
    render(<Datasheet brand="Acme" name="One" price="€700" versions={first} groups={[]} />);
    expect(screen.getByText("Configuration not listed").closest(".pf-versions-more")).toBeTruthy(); // the source is in sight
  });

  it("never hides a single line, even once the price's line is pulled into sight", () => {
    const v = (label: string, price = "€800", source?: boolean) => ({
      label,
      price,
      source,
      detail: "1 product on idealo.it",
    });
    // 4 shown, the 6th pulled up as the source: one line ("e") would be left hidden
    const six = [v("a", "€749"), v("b"), v("c"), v("d"), v("e"), v("Configuration not listed", "€700", true)];
    render(<Datasheet brand="Acme" name="One" price="€700" versions={six} groups={[]} />);
    expect(screen.queryByText(/more$/)).toBeNull();
    expect(screen.getByText("e").closest(".pf-versions-more")).toBeNull();
    const labels = Array.from(document.querySelectorAll(".pf-version-label")).map((e) => e.textContent);
    expect(labels).toEqual(["a", "b", "c", "d", "e", "Configuration not listed"]); // in their order
  });

  it("shows a fifth line rather than hiding it, and no list without versions", () => {
    const v = (label: string) => ({ label, price: "€800", detail: "1 product on idealo.it" });
    const { unmount } = render(
      <Datasheet brand="Acme" name="One" versions={["a", "b", "c", "d", "e"].map(v)} groups={[]} />,
    );
    expect(screen.queryByText(/more$/)).toBeNull();
    expect(screen.getByText("e").closest("details")).toBeNull();
    unmount();
    render(<Datasheet brand="Acme" name="One" versions={[]} groups={[]} />);
    expect(screen.queryByRole("region", { name: "Versions on idealo.it" })).toBeNull();
  });

  it("links Notebookcheck's review near the price note", () => {
    const { unmount } = render(
      <Datasheet brand="Acme" name="One" reviewHref="https://www.notebookcheck.net/a.html" groups={[]} />,
    );
    const a = screen.getByRole("link", { name: "Notebookcheck review" });
    expect(a.getAttribute("href")).toBe("https://www.notebookcheck.net/a.html");
    expect(a.getAttribute("target")).toBe("_blank");
    unmount();
    render(<Datasheet brand="Acme" name="One" groups={[]} />);
    expect(screen.queryByRole("link", { name: "Notebookcheck review" })).toBeNull();
  });

  it("copes with no price, no glance and no groups", () => {
    render(<Datasheet brand="Acme" name="One" groups={undefined as never} />);
    expect(screen.getByText("Not listed")).toBeTruthy();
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
    expect(screen.getByText(/against all laptops/)).toBeTruthy();
  });
});
