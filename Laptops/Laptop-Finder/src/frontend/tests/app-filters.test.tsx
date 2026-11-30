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
  q: "zenbook",
  price: [600, 1300],
  brand: ["Apple"],
  use: ["gaming"],
  os: ["Windows"],
  chip: ["Intel"],
  cpu: "3",
  gpu: "2",
  screen: [13, 16],
  weight: 1.6,
  refresh: "120",
  battery: [45, 95],
  f: ["usb4", "hdmi"],
  ram: "16",
  storage: "512",
  sort: "weight",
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
    await user.click(screen.getByRole("checkbox", { name: /Lenovo/ }));
    expect(last(onChange).brand).toEqual(["Lenovo"]);
    expect(screen.queryByRole("checkbox", { name: /Samsung/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Show all 8" }));
    expect(screen.getByRole("checkbox", { name: /Samsung/ })).toBeTruthy();
    await user.type(screen.getByRole("searchbox", { name: "Find a brand" }), "del");
    expect(screen.getByRole("checkbox", { name: /Dell/ })).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: /Samsung/ })).toBeNull();
  });

  it("lists the checked brands first", () => {
    setup({ ...DEFAULTS, brand: ["Samsung"] });
    expect(screen.getAllByRole("checkbox")[0].closest("label")!.textContent).toContain("Samsung");
  });

  it("turns switches on and off", async () => {
    const user = userEvent.setup();
    const onChange = setup();
    await user.click(screen.getByRole("switch", { name: "USB4 or Thunderbolt" }));
    expect(last(onChange).f).toEqual(["usb4"]);
    await user.click(screen.getByRole("switch", { name: "Dedicated graphics" }));
    expect(last(onChange).f).toEqual(["dgpu"]);
  });

  it("switches off a feature that is on", async () => {
    const user = userEvent.setup();
    const onChange = setup({ ...DEFAULTS, f: ["usb4", "hdmi"] });
    await user.click(screen.getByRole("switch", { name: "USB4 or Thunderbolt" }));
    expect(last(onChange).f).toEqual(["hdmi"]);
  });

  it("chooses RAM, storage and refresh thresholds from the facets", async () => {
    const user = userEvent.setup();
    const onChange = setup();
    await user.click(screen.getByRole("radio", { name: "16 GB" }));
    expect(last(onChange).ram).toBe("16");
    await user.click(screen.getByRole("radio", { name: "1 TB" }));
    expect(last(onChange).storage).toBe("1000");
    await user.click(screen.getByRole("radio", { name: "120 Hz" }));
    expect(last(onChange).refresh).toBe("120");
  });

  it("chooses classes, uses, systems and processor makers, and turns OLED on", async () => {
    const user = userEvent.setup();
    const onChange = setup();
    await user.click(screen.getByRole("radio", { name: "Perf.+" }));
    expect(last(onChange).cpu).toBe("3");
    await user.click(
      within(screen.getByRole("radiogroup", { name: "Graphics class" })).getByRole("radio", { name: "Mid+" }),
    );
    expect(last(onChange).gpu).toBe("3");
    await user.click(screen.getByRole("checkbox", { name: /Gaming/ }));
    expect(last(onChange).use).toEqual(["gaming"]);
    await user.click(screen.getByRole("checkbox", { name: /macOS/ }));
    expect(last(onChange).os).toEqual(["macOS"]);
    await user.click(screen.getByRole("checkbox", { name: /AMD/ }));
    expect(last(onChange).chip).toEqual(["AMD"]);
    await user.click(screen.getByRole("switch", { name: /OLED display/ }));
    expect(last(onChange).f).toEqual(["oled"]);
  });
});

describe("FilterBody resets", () => {
  it("resets everything but the search and the sort", async () => {
    const user = userEvent.setup();
    const onChange = setup(touched);
    await user.click(screen.getByRole("button", { name: "Reset all" }));
    expect(last(onChange)).toEqual({ ...DEFAULTS, q: "zenbook", sort: "weight", dir: "asc" });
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
    expect((await reset("Reset use")).use).toEqual([]);
    const proc = await reset("Reset processor and graphics");
    expect([proc.chip, proc.cpu, proc.gpu]).toEqual([[], "any", "any"]);
    const size = await reset("Reset screen and weight");
    expect([size.screen, size.weight, size.refresh]).toEqual([DEFAULTS.screen, DEFAULTS.weight, "any"]);
    const battery = await reset("Reset battery");
    expect(battery.battery).toEqual(DEFAULTS.battery);
    const memory = await reset("Reset memory");
    expect([memory.ram, memory.storage]).toEqual(["any", "any"]);
    expect((await reset("Reset system")).os).toEqual([]);
    expect((await reset("Reset features")).f).toEqual([]);
  });
});

describe("FilterBody notes", () => {
  it("says how many laptops a set filter hides", () => {
    setup(touched);
    const text = document.body.textContent!;
    expect(text).toContain("2 laptops without a listed weight are hidden while a weight limit is set.");
    expect(text).toContain("1 laptop without listed RAM is hidden");
    expect(text).toContain("1 laptop without a listed capacity is hidden while a battery range is set.");
    expect(text).toContain("1 laptop without a known processor class is shown anyway");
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
    expect(screen.queryByRole("switch", { name: "USB4 or Thunderbolt" })).toBeNull();
    expect(screen.getByLabelText("Price maximum")).toBeTruthy();
    expect(screen.queryByText("Filters")).toBeNull();
  });

  it("titles the panel", () => {
    setup(DEFAULTS, { title: "Narrow it down" });
    expect(screen.getByText("Narrow it down")).toBeTruthy();
  });
});
