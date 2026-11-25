import { describe, expect, it } from "vitest";
import {
  DEFAULTS,
  activeItems,
  eur,
  filterCount,
  parse,
  rangeText,
  relaxWords,
  serialize,
  without,
  yearText,
  type Filters,
} from "@/lib/filters";

const qs = (s: string) => new URLSearchParams(s);

describe("parse and serialize", () => {
  it("an empty query is the defaults, and the defaults serialize to nothing", () => {
    expect(parse(qs(""))).toEqual(DEFAULTS);
    expect(serialize(DEFAULTS)).toBe("");
  });

  it("round-trips every filter", () => {
    const f: Filters = {
      ...DEFAULTS,
      q: "pixel",
      price: [200, 400],
      brand: ["Google", "Apple"],
      chip: ["Qualcomm", "MediaTek"],
      year: [2022, 2024],
      screen: [DEFAULTS.screen[0], 6.5],
      weight: 200,
      battery: [4000, DEFAULTS.battery[1]],
      refresh: "120",
      charging: "45",
      ram: "8",
      storage: "256",
      f: ["5g", "nfc", "oled"],
      sort: "price",
      dir: "asc",
    };
    expect(parse(qs(serialize(f)))).toEqual(f);
  });

  it("writes only what differs, and the page only past the first", () => {
    expect(serialize({ ...DEFAULTS, ram: "8" })).toBe("ram=8");
    expect(serialize(DEFAULTS, 1)).toBe("");
    expect(serialize(DEFAULTS, 3)).toBe("page=3");
  });

  it("leaves a bound open when it is at the scale's end", () => {
    expect(serialize({ ...DEFAULTS, price: [300, DEFAULTS.price[1]] })).toBe("price=300-");
    expect(serialize({ ...DEFAULTS, price: [DEFAULTS.price[0], 500] })).toBe("price=-500");
  });

  it("ignores garbage numbers and unknown directions", () => {
    const f = parse(qs("price=abc-xyz&dir=sideways"));
    expect(f.price).toEqual(DEFAULTS.price);
    expect(f.dir).toBe("desc");
  });

  it("trims the search text", () => {
    expect(serialize({ ...DEFAULTS, q: "  pixel  " })).toBe("q=pixel");
    expect(serialize({ ...DEFAULTS, q: "   " })).toBe("");
  });
});

describe("words", () => {
  it("formats euros without decimals", () => {
    expect(eur(278.6)).toBe("€279");
    expect(eur(1200)).toBe("€1,200");
  });

  it("describes a range like the slider readout", () => {
    const d: [number, number] = [0, 1000];
    expect(rangeText([0, 1000], d, eur)).toBeNull();
    expect(rangeText([0, 400], d, eur)).toBe("Up to €400");
    expect(rangeText([200, 1000], d, eur)).toBe("€200 and up");
    expect(rangeText([200, 400], d, eur)).toBe("€200–€400");
  });

  it("describes the announced years", () => {
    expect(yearText(DEFAULTS.year)).toBeNull();
    expect(yearText([2023, 2023])).toBe("2023");
    expect(yearText([2022, 2024])).toBe("2022–2024");
  });

  it("words the empty state's way out", () => {
    expect(relaxWords("price")).toEqual({ verb: "Reset the price", button: "Reset price" });
    expect(relaxWords("q")).toEqual({ verb: "Clear the search", button: "Clear search" });
    expect(relaxWords("nfc").button).toBe("Turn off NFC");
    expect(relaxWords("wireless").button).toBe("Turn off wireless charging");
    expect(relaxWords("oled").button).toBe("Turn off OLED");
    expect(relaxWords("chip").button).toBe("Reset chipset maker");
    expect(relaxWords("charging").button).toBe("Reset charging speed");
  });

  it("clears the new filters by the backend's names", () => {
    const f: Filters = { ...DEFAULTS, chip: ["Qualcomm"], charging: "65", f: ["oled", "nfc"] };
    expect(without(f, "chip").chip).toEqual([]);
    expect(without(f, "charging").charging).toBe("any");
    expect(without(f, "oled").f).toEqual(["nfc"]);
    expect(activeItems(f).map((i) => i.key)).toEqual(["chip", "charging", "f:nfc", "f:oled"]);
  });
});

describe("active filters", () => {
  it("has one tag per set filter and none for the defaults", () => {
    expect(activeItems(DEFAULTS)).toEqual([]);
    const f: Filters = { ...DEFAULTS, q: "pixel", ram: "8", f: ["nfc", "wireless"] };
    expect(activeItems(f).map((i) => i.key)).toEqual(["q", "f:wireless", "ram", "f:nfc"]);
  });

  it("does not count the search among the filters", () => {
    expect(filterCount({ ...DEFAULTS, q: "pixel", ram: "8" })).toBe(1);
  });

  it("removes one filter by its tag key or by a backend facet key", () => {
    const f: Filters = { ...DEFAULTS, q: "x", ram: "8", f: ["nfc", "5g"], weight: 150, price: [100, 200] };
    expect(without(f, "f:nfc").f).toEqual(["5g"]);
    expect(without(f, "5g").f).toEqual(["nfc"]);
    expect(without(f, "q").q).toBe("");
    expect(without(f, "ram").ram).toBe("any");
    expect(without(f, "weight").weight).toBe(DEFAULTS.weight);
    expect(without(f, "price").price).toEqual(DEFAULTS.price);
  });
});
