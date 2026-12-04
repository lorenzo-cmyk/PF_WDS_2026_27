// Answers of the backend, as the catalogue and the datasheet page receive them.
import type { CatalogueItem, CatalogueResponse, DatasheetData, Facets } from "@/lib/api";
import { STOPS } from "@/lib/filters";

const histogram = (stops: number[]) => ({ stops, bins: stops.slice(1).map((_, i) => i + 1) });

export function facets(over: Partial<Facets> = {}): Facets {
  return {
    price: histogram(STOPS.price),
    battery: histogram(STOPS.battery),
    screen: histogram(STOPS.screen),
    weight: histogram(STOPS.weight),
    brand: ["Lenovo", "HP", "ASUS", "Apple", "Acer", "Dell", "MSI", "Samsung"].map((b, i) => ({
      value: b,
      label: b,
      count: 40 - i,
    })),
    vendor: ["Intel", "AMD", "Apple", "Qualcomm"].map((v, i) => ({ value: v, label: v, count: 30 - i })),
    use: [
      { value: "office", label: "Office", count: 50 },
      { value: "gaming", label: "Gaming", count: 20 },
    ],
    os: [
      { value: "Windows", label: "Windows", count: 80 },
      { value: "macOS", label: "macOS", count: 10 },
    ],
    ram: { "8": 100, "16": 80 },
    storage: { "256": 90, "1000": 40 },
    refresh: { "90": 50, "120": 30 },
    cpu: { "2": 70, "3": 40, "4": 10 },
    gpu: { "2": 30, "3": 10 },
    features: { dgpu: 10, oled: 40, usb4: 60 },
    missing: { price: 0, screen: 2, weight: 2, refresh: 1, battery: 1, ram: 1, storage: 1, cpu: 1, gpu: 1 },
    ...over,
  };
}

export function item(slug: string, over: Partial<CatalogueItem> = {}): CatalogueItem {
  return {
    slug,
    href: `/laptop/${slug}`,
    brand: "Acme",
    name: slug,
    price: "€899",
    offers: 4,
    use: ["office"],
    specs: { cpu: "Core Ultra 5 225U" },
    cells: { price: "€899", cpu: "Core Ultra 5 225U" },
    ...over,
  };
}

export function response(over: Partial<CatalogueResponse> = {}): CatalogueResponse {
  return {
    total: 2,
    page: 1,
    pageCount: 1,
    perPage: 24,
    catalogueSize: 3078,
    facets: facets(),
    relax: {},
    items: [item("a-1"), item("b-2")],
    ...over,
  };
}

export function datasheet(over: Partial<DatasheetData> = {}): DatasheetData {
  return {
    slug: "acme-one-1",
    brand: "Acme",
    name: "One",
    fullName: "Acme One",
    price: "€899",
    priceNote: "Lowest price on idealo.it, 29 Nov 2026 · 4 offers",
    priceUrl: undefined,
    reviewUrl: "https://www.notebookcheck.net/Acme-One.1.0.html",
    use: ["office", "ultraportable"],
    versions: [
      {
        label: "Core Ultra 5 · 16 GB RAM · 512 GB SSD",
        price: "€899",
        detail: "2 products on idealo.it · tested by Notebookcheck",
        source: true,
        listings: [
          { name: "Acme One 16/512", price: "€899", offers: "4 offers", href: "https://www.idealo.it/a.html" },
          { name: "Acme One 16/512 White", price: "€919", offers: "1 offer", note: "Medium-confidence match" },
        ],
      },
    ],
    glance: [
      { label: "Price", value: "€899", at: 0.3, min: 0, max: 3500, bins: [1, 2, 3], sentence: "Cheaper than most." },
    ],
    catalogueSize: "3,078",
    groups: [
      { title: "Display", rows: [{ label: "Size", value: '14"' }] },
      { title: "Notebookcheck's review", rows: [{ label: "Score", value: "84% (good)" }] },
    ],
    ...over,
  };
}
