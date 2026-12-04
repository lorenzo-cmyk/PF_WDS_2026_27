import { describe, expect, it } from "vitest";
import {
  DEFAULTS,
  activeItems,
  eur,
  kg,
  sizeText,
  summaries,
  filterCount,
  parse,
  rangeText,
  relaxWords,
  serialize,
  without,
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
      q: "zenbook",
      price: [800, 1300],
      brand: ["ASUS", "Apple"],
      chip: ["Intel", "AMD"],
      use: ["gaming", "2in1"],
      os: ["Windows"],
      screen: [DEFAULTS.screen[0], 15.6],
      weight: 1.6,
      battery: [55, DEFAULTS.battery[1]],
      refresh: "120",
      ram: "16",
      storage: "1000",
      cpu: "3",
      gpu: "2",
      f: ["dgpu", "usb4", "oled"],
      sort: "weight",
      dir: "desc",
    };
    expect(parse(qs(serialize(f)))).toEqual(f);
  });

  it("takes a class threshold of 2, 3 or 4 from the URL, and anything else as any", () => {
    expect(parse(qs("cpu=3&gpu=4"))).toMatchObject({ cpu: "3", gpu: "4" });
    for (const v of ["1", "7", "2.9", "abc", "0"]) {
      expect(parse(qs(`cpu=${v}&gpu=${v}`))).toMatchObject({ cpu: "any", gpu: "any" });
    }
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
    expect(f.dir).toBe("asc");
  });

  it("trims the search text", () => {
    expect(serialize({ ...DEFAULTS, q: "  zenbook  " })).toBe("q=zenbook");
    expect(serialize({ ...DEFAULTS, q: "   " })).toBe("");
  });
});

describe("a link with a bad number", () => {
  it("falls back to the defaults for a weight that is not a number", () => {
    expect(parse(qs("weight=abc")).weight).toBe(DEFAULTS.weight);
    expect(parse(qs("weight=1.6")).weight).toBe(1.6);
  });
});

describe("words", () => {
  it("formats euros without decimals", () => {
    expect(eur(278.6)).toBe("€279");
    expect(eur(1200)).toBe("€1,200");
    expect(kg(1.2345)).toBe("1.23 kg");
    expect(sizeText(512)).toBe("512 GB");
    expect(sizeText(2000)).toBe("2 TB");
  });

  it("describes a range like the slider readout", () => {
    const d: [number, number] = [0, 1000];
    expect(rangeText([0, 1000], d, eur)).toBeNull();
    expect(rangeText([0, 400], d, eur)).toBe("Up to €400");
    expect(rangeText([200, 1000], d, eur)).toBe("€200 and up");
    expect(rangeText([200, 400], d, eur)).toBe("€200–€400");
  });

  it("words the empty state's way out", () => {
    expect(relaxWords("price")).toEqual({ verb: "Reset the price", button: "Reset price" });
    expect(relaxWords("q")).toEqual({ verb: "Clear the search", button: "Clear search" });
    expect(relaxWords("usb4").button).toBe("Turn off USB4");
    expect(relaxWords("oled").button).toBe("Turn off OLED");
    expect(relaxWords("chip").button).toBe("Reset processor maker");
    expect(relaxWords("cpu").button).toBe("Reset processor class");
  });

  it("clears the new filters by the backend's names", () => {
    const f: Filters = { ...DEFAULTS, chip: ["Intel"], gpu: "3", use: ["gaming"], os: ["macOS"], f: ["oled", "hdmi"] };
    expect(without(f, "chip").chip).toEqual([]);
    expect(without(f, "gpu").gpu).toBe("any");
    expect(without(f, "use").use).toEqual([]);
    expect(without(f, "os").os).toEqual([]);
    expect(without(f, "oled").f).toEqual(["hdmi"]);
    expect(activeItems(f).map((i) => i.key)).toEqual(["use", "chip", "gpu", "os", "f:oled", "f:hdmi"]);
  });

  it("summarises each section", () => {
    const f: Filters = {
      ...DEFAULTS,
      brand: ["ASUS"],
      use: ["2in1", "gaming"],
      chip: ["AMD"],
      cpu: "4",
      gpu: "3",
      weight: 1.4,
      refresh: "120",
      battery: [60, DEFAULTS.battery[1]],
      ram: "16",
      storage: "1000",
      os: ["Windows"],
      f: ["oled"],
    };
    const s = summaries(f);
    expect(s.use).toBe("2-in-1, Gaming");
    expect(s.cpu).toBe("AMD, Processor top or better");
    expect(s.gpu).toBe("Mid dedicated or better");
    expect(s.size).toBe("Up to 1.4 kg, 120+ Hz");
    expect(s.battery).toBe("60 Wh and up");
    expect(s.memory).toBe("16+ GB RAM, 1 TB+ storage");
    expect(s.os).toBe("Windows");
    expect(s.features).toBe("1 on");
    expect(summaries(DEFAULTS)).toEqual({
      price: null,
      brand: null,
      use: null,
      cpu: null,
      gpu: null,
      size: null,
      battery: null,
      memory: null,
      os: null,
      features: null,
    });
  });
});

describe("active filters", () => {
  it("has one tag per set filter and none for the defaults", () => {
    expect(activeItems(DEFAULTS)).toEqual([]);
    const f: Filters = {
      ...DEFAULTS,
      q: "zenbook",
      ram: "8",
      storage: "512",
      screen: [12, 16],
      battery: [30, 60],
      f: ["hdmi"],
    };
    expect(activeItems(f).map((i) => i.key)).toEqual(["q", "screen", "battery", "ram", "storage", "f:hdmi"]);
  });

  it("does not count the search among the filters", () => {
    expect(filterCount({ ...DEFAULTS, q: "zenbook", ram: "8" })).toBe(1);
  });

  it("removes one filter by its tag key or by a backend facet key", () => {
    const f: Filters = { ...DEFAULTS, q: "x", ram: "8", f: ["hdmi", "dgpu"], weight: 1.5, price: [100, 200] };
    expect(without(f, "f:hdmi").f).toEqual(["dgpu"]);
    expect(without(f, "dgpu").f).toEqual(["hdmi"]);
    expect(without(f, "q").q).toBe("");
    expect(without(f, "ram").ram).toBe("any");
    expect(without(f, "weight").weight).toBe(DEFAULTS.weight);
    expect(without(f, "price").price).toEqual(DEFAULTS.price);
  });
});
