// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FilterBody } from "@/components/app/Filters";
import { DEFAULTS, type Filters } from "@/lib/filters";
import { facets } from "./helpers/app-fixtures";

afterEach(cleanup);

const touched: Filters = {
  ...DEFAULTS,
  q: "pixel",
  price: [100, 400],
  brand: ["Apple"],
  chip: ["Qualcomm"],
  year: [2024, 2025],
  screen: [5.5, 7],
  weight: 200,
  refresh: "120",
  charging: "65",
  battery: [3000, 6000],
  f: ["wireless", "nfc"],
  ram: "8",
  storage: "128",
  sort: "price",
  dir: "asc",
};

function setup(value: Filters = DEFAULTS, props: Partial<Parameters<typeof FilterBody>[0]> = {}) {
  const onChange = vi.fn();
  render(<FilterBody value={value} facets={facets()} onChange={onChange} {...props} />);
  return onChange;
}
const last = (fn: ReturnType<typeof vi.fn>): Filters => fn.mock.calls[fn.mock.calls.length - 1][0];

describe("FilterBody controls", () => {
  it("changes each slider's value", () => {
    const onChange = setup();
    fireEvent.change(screen.getByLabelText("Price maximum"), { target: { value: "60" } });
    expect(last(onChange).price[1]).toBeLessThan(DEFAULTS.price[1]);
    fireEvent.change(screen.getByLabelText("Price minimum"), { target: { value: "40" } });
    expect(last(onChange).price[0]).toBeGreaterThan(DEFAULTS.price[0]);
    fireEvent.change(screen.getByLabelText("Announced minimum"), { target: { value: "10" } });
    expect(last(onChange).year[0]).toBeGreaterThan(DEFAULTS.year[0]);
    fireEvent.change(screen.getByLabelText("Screen size maximum"), { target: { value: "70" } });
    expect(last(onChange).screen[1]).toBeLessThan(DEFAULTS.screen[1]);
    fireEvent.change(screen.getByLabelText("Weight"), { target: { value: "50" } });
    expect(last(onChange).weight).toBeLessThan(DEFAULTS.weight);
    fireEvent.change(screen.getByLabelText("Battery minimum"), { target: { value: "50" } });
    expect(last(onChange).battery[0]).toBeGreaterThan(DEFAULTS.battery[0]);
  });

  it("picks and drops brands, and finds them by name", async () => {
    const user = userEvent.setup();
    const onChange = setup();
    await user.click(screen.getByRole("checkbox", { name: /Apple/ }));
    expect(last(onChange).brand).toEqual(["Apple"]);
    expect(screen.queryByRole("checkbox", { name: /Oppo/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Show all 8" }));
    expect(screen.getByRole("checkbox", { name: /Oppo/ })).toBeTruthy();
    await user.type(screen.getByRole("searchbox", { name: "Find a brand" }), "son");
    expect(screen.getByRole("checkbox", { name: /Sony/ })).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: /Oppo/ })).toBeNull();
  });

  it("lists the checked brands first", () => {
    setup({ ...DEFAULTS, brand: ["Oppo"] });
    expect(screen.getAllByRole("checkbox")[0].closest("label")!.textContent).toContain("Oppo");
  });

  it("turns switches on and off", async () => {
    const user = userEvent.setup();
    const onChange = setup();
    await user.click(screen.getByRole("switch", { name: "NFC" }));
    expect(last(onChange).f).toEqual(["nfc"]);
    await user.click(screen.getByRole("switch", { name: "Wireless charging" }));
    expect(last(onChange).f).toEqual(["wireless"]);
  });

  it("switches off a feature that is on", async () => {
    const user = userEvent.setup();
    const onChange = setup({ ...DEFAULTS, f: ["nfc", "5g"] });
    await user.click(screen.getByRole("switch", { name: "NFC" }));
    expect(last(onChange).f).toEqual(["5g"]);
  });

  it("chooses RAM, storage and refresh thresholds from the facets", async () => {
    const user = userEvent.setup();
    const onChange = setup();
    await user.click(screen.getByRole("radio", { name: "8 GB" }));
    expect(last(onChange).ram).toBe("8");
    await user.click(screen.getByRole("radio", { name: "128 GB" }));
    expect(last(onChange).storage).toBe("128");
    await user.click(screen.getByRole("radio", { name: "120 Hz" }));
    expect(last(onChange).refresh).toBe("120");
  });

  it("chooses a wired charging speed and chipset makers, and turns OLED on", async () => {
    const user = userEvent.setup();
    const onChange = setup();
    await user.click(screen.getByRole("radio", { name: "65 W" }));
    expect(last(onChange).charging).toBe("65");
    await user.click(screen.getByRole("checkbox", { name: /MediaTek/ }));
    expect(last(onChange).chip).toEqual(["MediaTek"]);
    await user.click(screen.getByRole("switch", { name: /OLED display/ }));
    expect(last(onChange).f).toEqual(["oled"]);
  });
});

describe("FilterBody resets", () => {
  it("resets everything but the search and the sort", async () => {
    const user = userEvent.setup();
    const onChange = setup(touched);
    await user.click(screen.getByRole("button", { name: "Reset all" }));
    expect(last(onChange)).toEqual({ ...DEFAULTS, q: "pixel", sort: "price", dir: "asc" });
  });

  it("resets one section at a time", async () => {
    const user = userEvent.setup();
    const onChange = setup(touched);
    const reset = async (name: string) => {
      await user.click(screen.getByRole("button", { name }));
      return last(onChange);
    };
    expect((await reset("Reset price")).price).toEqual(DEFAULTS.price);
    expect((await reset("Reset brand")).brand).toEqual([]);
    expect((await reset("Reset announced")).year).toEqual(DEFAULTS.year);
    const size = await reset("Reset size and display");
    expect([size.screen, size.weight, size.refresh]).toEqual([DEFAULTS.screen, DEFAULTS.weight, "any"]);
    const battery = await reset("Reset battery");
    expect([battery.battery, battery.charging, battery.f]).toEqual([DEFAULTS.battery, "any", ["nfc"]]);
    const memory = await reset("Reset memory");
    expect([memory.ram, memory.storage]).toEqual(["any", "any"]);
    expect((await reset("Reset chipset")).chip).toEqual([]);
    expect((await reset("Reset features")).f).toEqual(["wireless"]);
  });
});

describe("FilterBody notes", () => {
  it("says how many phones a set filter hides", () => {
    setup(touched);
    const text = document.body.textContent!;
    expect(text).toContain("3 phones without a € price are hidden while a price range is set.");
    expect(text).toContain("1 phone without an announcement date is hidden while years are set.");
    expect(text).toContain("2 phones without a listed weight are hidden while a weight limit is set.");
    expect(text).toContain("The largest configuration counts. 1 phone without listed RAM is hidden");
  });

  it("is silent while the filters are untouched or the facets absent", () => {
    setup();
    expect(document.body.textContent).not.toContain("are hidden");
    cleanup();
    render(<FilterBody value={touched} facets={null} onChange={() => {}} />);
    expect(document.body.textContent).not.toContain("hidden while");
  });

  it("offers only 'Any' while the facets are absent", () => {
    render(<FilterBody value={DEFAULTS} facets={null} onChange={() => {}} />);
    const ram = screen.getByRole("radiogroup", { name: "RAM" });
    expect(within(ram).getAllByRole("radio")).toHaveLength(1);
  });
});

describe("FilterBody layout", () => {
  it("collapses all but Price and Brand when compact", () => {
    setup(DEFAULTS, { compact: true, title: false });
    expect(screen.queryByRole("switch", { name: "NFC" })).toBeNull();
    expect(screen.getByLabelText("Price maximum")).toBeTruthy();
    expect(screen.queryByText("Filters")).toBeNull();
  });

  it("titles the panel", () => {
    setup(DEFAULTS, { title: "Narrow it down" });
    expect(screen.getByText("Narrow it down")).toBeTruthy();
  });
});
