// Catalogue state, kept in the URL so back from a datasheet returns to the same search,
// filters, sort and page. The query parameters are the backend's (/api/phones).
import type { RangeSliderProps } from "@/components/pf";
// Generated from src/shared/scales.json (the backend reads the same file).
import scales from "./scales.json";

export type Range = [number, number];
export interface Filters {
  q: string;
  price: Range;
  brand: string[];
  chip: string[]; // chipset vendors
  year: Range;
  screen: Range;
  weight: number; // at most; the scale's end means no limit
  battery: Range;
  refresh: string; // "any" or a threshold
  charging: string; // wired watts, "any" or a threshold
  ram: string;
  storage: string;
  f: string[]; // switches: 5g nfc esim wireless jack card ip68 oled
  sort: string;
  dir: "asc" | "desc";
}

export const STOPS = {
  price: scales.price.stops,
  battery: scales.battery.stops,
  screen: scales.screen.stops,
  weight: scales.weight.stops,
};
export const THRESHOLDS = scales.thresholds;
const top = (s: number[]) => s[s.length - 1];
/** Ticks mark every other stop, so they sit evenly and never collide (RangeSlider README). */
const everyOther = (s: number[]) => s.filter((_, i) => i % 2 === 0 || i === s.length - 1);
const years = () => Array.from({ length: scales.year.max - scales.year.min + 1 }, (_, i) => scales.year.min + i);

const end = (s: number[]): Range => [s[0], s[s.length - 1]];
export const DEFAULTS: Filters = {
  q: "",
  price: end(STOPS.price),
  brand: [],
  chip: [],
  year: [scales.year.min, scales.year.max],
  screen: end(STOPS.screen),
  weight: top(STOPS.weight),
  battery: end(STOPS.battery),
  refresh: "any",
  charging: "any",
  ram: "any",
  storage: "any",
  f: [],
  sort: "released",
  dir: "desc",
};

export const eur = (x: number) => "€" + Math.round(x).toLocaleString("en");
export const mah = (x: number) => x.toLocaleString("en") + " mAh";
export const inch = (x: number) => (Math.round(x * 100) / 100).toString() + '"';
export const grams = (x: number) => x.toLocaleString("en") + " g";

/** Slider settings shared by the filter panel and the chat's questions. */
export const SLIDERS: Record<"price" | "battery" | "screen" | "weight" | "year", RangeSliderProps> = {
  price: {
    label: "Price",
    stops: STOPS.price,
    step: scales.price.step,
    format: eur,
    anyLabel: "Any price",
    ticks: everyOther(STOPS.price),
    tickFormat: (x) => (x === top(STOPS.price) ? eur(x) + "+" : eur(x)),
  },
  battery: {
    label: "Battery",
    stops: STOPS.battery,
    step: scales.battery.step,
    format: mah,
    anyLabel: "Any capacity",
    ticks: everyOther(STOPS.battery),
    tickFormat: (x) => x.toLocaleString("en") + (x === top(STOPS.battery) ? "+" : ""),
  },
  screen: {
    label: "Screen size",
    stops: STOPS.screen,
    step: scales.screen.step,
    format: inch,
    anyLabel: "Any size",
    ticks: everyOther(STOPS.screen),
    tickFormat: (x) => inch(x) + (x === top(STOPS.screen) ? "+" : ""),
  },
  weight: {
    label: "Weight",
    single: "max",
    stops: STOPS.weight,
    step: scales.weight.step,
    format: grams,
    anyLabel: "Any weight",
    ticks: everyOther(STOPS.weight),
    tickFormat: (x) => (x === top(STOPS.weight) ? x + "+ g" : grams(x)),
  },
  year: {
    label: "Announced",
    min: scales.year.min,
    max: scales.year.max,
    step: 1,
    openMin: false,
    openMax: false,
    ticks: years(),
  },
};

export const FEATURES: { key: string; label: string; tag: string; hint?: string }[] = [
  { key: "5g", label: "5G", tag: "5G" },
  { key: "nfc", label: "NFC", tag: "NFC" },
  { key: "esim", label: "eSIM", tag: "eSIM" },
  { key: "jack", label: "3.5 mm headphone jack", tag: "3.5 mm jack" },
  { key: "card", label: "Memory card slot", tag: "Card slot" },
  { key: "ip68", label: "IP68 or better", tag: "IP68", hint: "Dust tight, survives immersion" },
  { key: "oled", label: "OLED display", tag: "OLED", hint: "AMOLED, LTPO, Super AMOLED and other OLEDs" },
];

export const SORTS = [
  { value: "released:desc", label: "Newest" },
  { value: "price:asc", label: "Price low to high" },
  { value: "price:desc", label: "Price high to low" },
  { value: "battery:desc", label: "Battery" },
  { value: "screen:desc", label: "Screen size" },
];

function parseRange(s: string | null, d: Range): Range {
  if (!s || !s.includes("-")) return d;
  const [a, b] = s.split("-");
  const lo = a ? Number(a) : d[0],
    hi = b ? Number(b) : d[1];
  return [Number.isFinite(lo) ? lo : d[0], Number.isFinite(hi) ? hi : d[1]];
}
const list = (s: string | null) => (s ? s.split(",").filter(Boolean) : []);

export function parse(sp: URLSearchParams): Filters {
  const dir = sp.get("dir") === "asc" ? "asc" : "desc";
  return {
    q: sp.get("q") || "",
    price: parseRange(sp.get("price"), DEFAULTS.price),
    brand: list(sp.get("brand")),
    chip: list(sp.get("chip")),
    year: parseRange(sp.get("year"), DEFAULTS.year),
    screen: parseRange(sp.get("screen"), DEFAULTS.screen),
    weight: sp.get("weight") ? Number(sp.get("weight")) : DEFAULTS.weight,
    battery: parseRange(sp.get("battery"), DEFAULTS.battery),
    refresh: sp.get("refresh") || "any",
    charging: sp.get("charging") || "any",
    ram: sp.get("ram") || "any",
    storage: sp.get("storage") || "any",
    f: list(sp.get("f")),
    sort: sp.get("sort") || "released",
    dir,
  };
}

function rangeParam(v: Range, d: Range): string | null {
  if (v[0] <= d[0] && v[1] >= d[1]) return null;
  return (v[0] > d[0] ? String(v[0]) : "") + "-" + (v[1] < d[1] ? String(v[1]) : "");
}

/** Filters (plus page) to the query string: only what differs from the defaults. */
export function serialize(f: Filters, page = 1): string {
  const p = new URLSearchParams();
  if (f.q.trim()) p.set("q", f.q.trim());
  const r = (k: string, v: Range, d: Range) => {
    const s = rangeParam(v, d);
    if (s) p.set(k, s);
  };
  r("price", f.price, DEFAULTS.price);
  if (f.brand.length) p.set("brand", f.brand.join(","));
  if (f.chip.length) p.set("chip", f.chip.join(","));
  if (f.year[0] !== DEFAULTS.year[0] || f.year[1] !== DEFAULTS.year[1]) p.set("year", f.year[0] + "-" + f.year[1]);
  r("screen", f.screen, DEFAULTS.screen);
  if (f.weight < DEFAULTS.weight) p.set("weight", String(f.weight));
  r("battery", f.battery, DEFAULTS.battery);
  if (f.refresh !== "any") p.set("refresh", f.refresh);
  if (f.charging !== "any") p.set("charging", f.charging);
  if (f.ram !== "any") p.set("ram", f.ram);
  if (f.storage !== "any") p.set("storage", f.storage);
  if (f.f.length) p.set("f", f.f.join(","));
  if (f.sort !== "released" || f.dir !== "desc") {
    p.set("sort", f.sort);
    p.set("dir", f.dir);
  }
  if (page > 1) p.set("page", String(page));
  return p.toString();
}

/** "€200–€400", "Up to €400", "€200 and up"; null when untouched. Same words as the slider readout. */
export function rangeText(v: Range, d: Range, fmt: (n: number) => string): string | null {
  const lo = v[0] > d[0],
    hi = v[1] < d[1];
  if (!lo && !hi) return null;
  if (!lo) return "Up to " + fmt(v[1]);
  if (!hi) return fmt(v[0]) + " and up";
  return fmt(v[0]) + "–" + fmt(v[1]);
}

export function yearText(v: Range): string | null {
  if (v[0] === DEFAULTS.year[0] && v[1] === DEFAULTS.year[1]) return null;
  return v[0] === v[1] ? String(v[0]) : v[0] + "–" + v[1];
}

export const summaries = (f: Filters) => {
  const features = f.f.filter((k) => k !== "wireless").length;
  return {
    price: rangeText(f.price, DEFAULTS.price, eur),
    brand: f.brand.length ? f.brand.join(", ") : null,
    chip: f.chip.length ? f.chip.join(", ") : null,
    year: yearText(f.year),
    size:
      [
        rangeText(f.screen, DEFAULTS.screen, inch),
        f.weight < DEFAULTS.weight ? "Up to " + grams(f.weight) : null,
        f.refresh !== "any" ? f.refresh + "+ Hz" : null,
      ]
        .filter(Boolean)
        .join(", ") || null,
    battery:
      [
        rangeText(f.battery, DEFAULTS.battery, mah),
        f.charging !== "any" ? f.charging + "+ W charging" : null,
        f.f.includes("wireless") ? "Wireless charging" : null,
      ]
        .filter(Boolean)
        .join(", ") || null,
    memory:
      [f.ram !== "any" ? f.ram + "+ GB RAM" : null, f.storage !== "any" ? f.storage + "+ GB storage" : null]
        .filter(Boolean)
        .join(", ") || null,
    features: features ? features + " on" : null,
  };
};

export interface ActiveItem {
  key: string;
  label: string;
}

/** One tag per set filter, worded like its section summary. */
export function activeItems(f: Filters): ActiveItem[] {
  const out: ActiveItem[] = [];
  if (f.q.trim()) out.push({ key: "q", label: "“" + f.q.trim() + "”" });
  const s = summaries(f);
  if (s.price) out.push({ key: "price", label: s.price });
  if (s.brand) out.push({ key: "brand", label: s.brand });
  if (s.chip) out.push({ key: "chip", label: s.chip });
  if (s.year) out.push({ key: "year", label: "Announced " + s.year });
  const sc = rangeText(f.screen, DEFAULTS.screen, inch);
  if (sc) out.push({ key: "screen", label: sc });
  if (f.weight < DEFAULTS.weight) out.push({ key: "weight", label: "Up to " + grams(f.weight) });
  if (f.refresh !== "any") out.push({ key: "refresh", label: f.refresh + "+ Hz" });
  const b = rangeText(f.battery, DEFAULTS.battery, mah);
  if (b) out.push({ key: "battery", label: b });
  if (f.charging !== "any") out.push({ key: "charging", label: f.charging + "+ W charging" });
  if (f.f.includes("wireless")) out.push({ key: "f:wireless", label: "Wireless charging" });
  if (f.ram !== "any") out.push({ key: "ram", label: f.ram + "+ GB RAM" });
  if (f.storage !== "any") out.push({ key: "storage", label: f.storage + "+ GB storage" });
  for (const x of FEATURES) if (f.f.includes(x.key)) out.push({ key: "f:" + x.key, label: x.tag });
  return out;
}

/** Remove one filter (by ActiveItem key, or a backend facet key from `relax`). */
export function without(f: Filters, key: string): Filters {
  if (key.startsWith("f:")) return { ...f, f: f.f.filter((x) => x !== key.slice(2)) };
  if (key === "q") return { ...f, q: "" };
  if (key === "weight") return { ...f, weight: DEFAULTS.weight };
  if (["5g", "nfc", "esim", "wireless", "jack", "card", "ip68", "oled"].includes(key))
    return { ...f, f: f.f.filter((x) => x !== key) };
  return { ...f, [key]: (DEFAULTS as unknown as Record<string, unknown>)[key] } as Filters;
}

/** How many filters are set (search not counted): "Filters · 3". */
export const filterCount = (f: Filters) => activeItems(f).filter((i) => i.key !== "q").length;

/** Words for a backend facet key in the empty state: "Reset the price", "Turn off NFC". */
export function relaxWords(key: string): { verb: string; button: string } {
  const sw = FEATURES.find((x) => x.key === key) || (key === "wireless" ? { tag: "wireless charging" } : null);
  if (sw) return { verb: "Turn off " + sw.tag, button: "Turn off " + sw.tag };
  const names: Record<string, string> = {
    q: "search",
    price: "price",
    brand: "brand",
    chip: "chipset maker",
    year: "announced years",
    screen: "screen size",
    weight: "weight",
    battery: "battery",
    refresh: "refresh rate",
    charging: "charging speed",
    ram: "RAM",
    storage: "storage",
  };
  const n = names[key] || key;
  return key === "q"
    ? { verb: "Clear the search", button: "Clear search" }
    : { verb: "Reset the " + n, button: "Reset " + n };
}
