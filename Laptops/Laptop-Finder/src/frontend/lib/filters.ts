// Catalogue state, kept in the URL so back from a datasheet returns to the same search,
// filters, sort and page. The query parameters are the backend's (/api/laptops). Scales and thresholds come from
// lib/scales.json, a copy of src/shared/scales.json made by `npm run tokens` (the backend reads the same file).
import type { RangeSliderProps } from "@/components/pf";
import scales from "./scales.json";

export type Range = [number, number];
export interface Filters {
  q: string;
  price: Range;
  brand: string[];
  chip: string[]; // processor makers
  use: string[]; // uses: gaming creator ultraportable office 2in1 chromebook
  os: string[]; // system families
  screen: Range;
  weight: number; // kg, at most; the scale's end means no limit
  battery: Range; // Wh
  refresh: string; // "any" or a threshold
  ram: string; // GB
  storage: string; // GB
  cpu: string; // processor class, "any" or at least 2..4
  gpu: string; // graphics class, "any" or at least 2..4
  f: string[]; // switches: dgpu oled usb4 hdmi card wifi7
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
/** Ticks mark every other stop, so they sit evenly and never collide (the design system's RangeSlider guidelines). */
const everyOther = (s: number[]) => s.filter((_, i) => i % 2 === 0 || i === s.length - 1);

const end = (s: number[]): Range => [s[0], s[s.length - 1]];
export const DEFAULTS: Filters = {
  q: "",
  price: end(STOPS.price),
  brand: [],
  chip: [],
  use: [],
  os: [],
  screen: end(STOPS.screen),
  weight: top(STOPS.weight),
  battery: end(STOPS.battery),
  refresh: "any",
  ram: "any",
  storage: "any",
  cpu: "any",
  gpu: "any",
  f: [],
  sort: "offers",
  dir: "desc",
};

export const CPU_CLASSES: Record<string, string> = { "1": "Basic", "2": "Mainstream", "3": "Performance", "4": "Top" };
export const GPU_CLASSES: Record<string, string> = {
  "1": "Integrated",
  "2": "Entry dedicated",
  "3": "Mid dedicated",
  "4": "High-end dedicated",
};
/** A threshold that is a plain number (a bad one in the address would show as a tag the backend ignores). */
const numParam = (v: string | null) => (v && /^\d+$/.test(v) ? v : "any");
/** A class threshold from the URL: the panel's 2, 3 or 4; anything else (1 is every laptop, "7", "2.9") is "any". */
const classParam = (v: string | null) => (v === "2" || v === "3" || v === "4" ? v : "any");

/** The labels on the class selectors, short enough for four options in a narrow panel (the full names are above). */
export const CPU_SHORT: Record<string, string> = { "1": "Basic", "2": "Mid", "3": "Perf.", "4": "Top" };
export const GPU_SHORT: Record<string, string> = { "1": "Integr.", "2": "Entry", "3": "Mid", "4": "High" };
export const USES: Record<string, string> = {
  gaming: "Gaming",
  creator: "Creator",
  ultraportable: "Ultraportable",
  office: "Office",
  "2in1": "2-in-1",
  chromebook: "Chromebook",
};
/** Storage thresholds are in GB (1,000 GB is 1 TB, as the dataset counts). */
export const sizeText = (gb: number) => (gb >= 1000 ? gb / 1000 + " TB" : gb + " GB");

export const eur = (x: number) => "€" + Math.round(x).toLocaleString("en");
export const wh = (x: number) => x.toLocaleString("en") + " Wh";
export const inch = (x: number) => (Math.round(x * 100) / 100).toString() + '"';
export const kg = (x: number) => (Math.round(x * 100) / 100).toString() + " kg";

/** Slider settings shared by the filter panel and the chat's questions. */
export const SLIDERS: Record<"price" | "battery" | "screen" | "weight", RangeSliderProps> = {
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
    format: wh,
    anyLabel: "Any capacity",
    ticks: everyOther(STOPS.battery),
    tickFormat: (x) => x + (x === top(STOPS.battery) ? "+" : ""),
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
    format: kg,
    anyLabel: "Any weight",
    ticks: everyOther(STOPS.weight),
    tickFormat: (x) => (x === top(STOPS.weight) ? x + "+ kg" : String(x)),
  },
};

export const FEATURES: { key: string; label: string; tag: string; hint?: string }[] = [
  { key: "dgpu", label: "Dedicated graphics", tag: "Dedicated GPU" },
  { key: "oled", label: "OLED display", tag: "OLED", hint: "Only laptops with a Notebookcheck datasheet say" },
  { key: "usb4", label: "USB4 or Thunderbolt", tag: "USB4", hint: "From the Notebookcheck datasheet" },
  { key: "hdmi", label: "HDMI port", tag: "HDMI", hint: "From the Notebookcheck datasheet" },
  { key: "card", label: "Card reader", tag: "Card reader", hint: "From the Notebookcheck datasheet" },
  { key: "wifi7", label: "Wi-Fi 7", tag: "Wi-Fi 7", hint: "From the Notebookcheck datasheet" },
];

export const SORTS = [
  { value: "price:asc", label: "Price low to high" },
  { value: "price:desc", label: "Price high to low" },
  { value: "perf:desc", label: "Performance high to low" },
  { value: "weight:asc", label: "Lightest first" },
  { value: "battery:desc", label: "Battery high to low" },
  { value: "offers:desc", label: "Most offers" },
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
  const dir = sp.get("dir") ? (sp.get("dir") === "desc" ? "desc" : "asc") : sp.get("sort") ? "asc" : DEFAULTS.dir;
  return {
    q: sp.get("q") || "",
    price: parseRange(sp.get("price"), DEFAULTS.price),
    brand: list(sp.get("brand")),
    chip: list(sp.get("chip")),
    use: list(sp.get("use")),
    os: list(sp.get("os")),
    screen: parseRange(sp.get("screen"), DEFAULTS.screen),
    weight: Number.isFinite(Number(sp.get("weight"))) && sp.get("weight") ? Number(sp.get("weight")) : DEFAULTS.weight,
    battery: parseRange(sp.get("battery"), DEFAULTS.battery),
    refresh: numParam(sp.get("refresh")),
    ram: numParam(sp.get("ram")),
    storage: numParam(sp.get("storage")),
    cpu: classParam(sp.get("cpu")),
    gpu: classParam(sp.get("gpu")),
    f: list(sp.get("f")),
    sort: sp.get("sort") || DEFAULTS.sort,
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
  if (f.use.length) p.set("use", f.use.join(","));
  if (f.os.length) p.set("os", f.os.join(","));
  r("screen", f.screen, DEFAULTS.screen);
  if (f.weight < DEFAULTS.weight) p.set("weight", String(f.weight));
  r("battery", f.battery, DEFAULTS.battery);
  if (f.refresh !== "any") p.set("refresh", f.refresh);
  if (f.ram !== "any") p.set("ram", f.ram);
  if (f.storage !== "any") p.set("storage", f.storage);
  if (f.cpu !== "any") p.set("cpu", f.cpu);
  if (f.gpu !== "any") p.set("gpu", f.gpu);
  if (f.f.length) p.set("f", f.f.join(","));
  if (f.sort !== DEFAULTS.sort || f.dir !== DEFAULTS.dir) {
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

const labels = (keys: string[], names: Record<string, string>) => keys.map((k) => names[k] || k).join(", ");
const classText = (v: string, names: Record<string, string>) => (v === "any" ? null : (names[v] || v) + " or better");

export const summaries = (f: Filters) => {
  const features = f.f.length;
  return {
    price: rangeText(f.price, DEFAULTS.price, eur),
    brand: f.brand.length ? f.brand.join(", ") : null,
    use: f.use.length ? labels(f.use, USES) : null,
    cpu:
      [
        f.chip.length ? f.chip.join(", ") : null,
        f.cpu !== "any" ? "Processor " + classText(f.cpu, CPU_CLASSES)!.toLowerCase() : null,
      ]
        .filter(Boolean)
        .join(", ") || null,
    gpu: f.gpu !== "any" ? classText(f.gpu, GPU_CLASSES) : null,
    size:
      [
        rangeText(f.screen, DEFAULTS.screen, inch),
        f.weight < DEFAULTS.weight ? "Up to " + kg(f.weight) : null,
        f.refresh !== "any" ? f.refresh + "+ Hz" : null,
      ]
        .filter(Boolean)
        .join(", ") || null,
    battery: rangeText(f.battery, DEFAULTS.battery, wh),
    memory:
      [
        f.ram !== "any" ? f.ram + "+ GB RAM" : null,
        f.storage !== "any" ? sizeText(Number(f.storage)) + "+ storage" : null,
      ]
        .filter(Boolean)
        .join(", ") || null,
    os: f.os.length ? f.os.join(", ") : null,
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
  if (s.use) out.push({ key: "use", label: s.use });
  if (f.chip.length) out.push({ key: "chip", label: f.chip.join(", ") });
  if (f.cpu !== "any") out.push({ key: "cpu", label: "Processor " + classText(f.cpu, CPU_CLASSES)!.toLowerCase() });
  if (f.gpu !== "any") out.push({ key: "gpu", label: "Graphics: " + classText(f.gpu, GPU_CLASSES)!.toLowerCase() });
  const sc = rangeText(f.screen, DEFAULTS.screen, inch);
  if (sc) out.push({ key: "screen", label: sc });
  if (f.weight < DEFAULTS.weight) out.push({ key: "weight", label: "Up to " + kg(f.weight) });
  if (f.refresh !== "any") out.push({ key: "refresh", label: f.refresh + "+ Hz" });
  if (s.battery) out.push({ key: "battery", label: s.battery });
  if (f.ram !== "any") out.push({ key: "ram", label: f.ram + "+ GB RAM" });
  if (f.storage !== "any") out.push({ key: "storage", label: sizeText(Number(f.storage)) + "+ storage" });
  if (s.os) out.push({ key: "os", label: s.os });
  for (const x of FEATURES) if (f.f.includes(x.key)) out.push({ key: "f:" + x.key, label: x.tag });
  return out;
}

/** Remove one filter (by ActiveItem key, or a backend facet key from `relax`). */
export function without(f: Filters, key: string): Filters {
  if (key.startsWith("f:")) return { ...f, f: f.f.filter((x) => x !== key.slice(2)) };
  if (key === "q") return { ...f, q: "" };
  if (key === "weight") return { ...f, weight: DEFAULTS.weight };
  if (FEATURES.some((x) => x.key === key)) return { ...f, f: f.f.filter((x) => x !== key) };
  return { ...f, [key]: (DEFAULTS as unknown as Record<string, unknown>)[key] } as Filters;
}

/** How many filters are set (search not counted): "Filters · 3". */
export const filterCount = (f: Filters) => activeItems(f).filter((i) => i.key !== "q").length;

/** Words for a backend facet key in the empty state: "Reset the price", "Turn off NFC". */
export function relaxWords(key: string): { verb: string; button: string } {
  const sw = FEATURES.find((x) => x.key === key);
  if (sw) return { verb: "Turn off " + sw.tag, button: "Turn off " + sw.tag };
  const names: Record<string, string> = {
    q: "search",
    price: "price",
    brand: "brand",
    chip: "processor maker",
    use: "uses",
    os: "system",
    cpu: "processor class",
    gpu: "graphics class",
    screen: "screen size",
    weight: "weight",
    battery: "battery",
    refresh: "refresh rate",
    ram: "RAM",
    storage: "storage",
  };
  const n = names[key] || key;
  return key === "q"
    ? { verb: "Clear the search", button: "Clear search" }
    : { verb: "Reset the " + n, button: "Reset " + n };
}
