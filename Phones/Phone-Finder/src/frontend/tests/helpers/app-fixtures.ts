// Answers of the backend, as the catalogue and the datasheet page receive them.
import type { CatalogueItem, CatalogueResponse, DatasheetData, Facets } from "@/lib/api";
import { STOPS } from "@/lib/filters";

const histogram = (stops: number[]) => ({ stops, bins: stops.slice(1).map((_, i) => i + 1) });

export function facets(over: Partial<Facets> = {}): Facets {
  return {
    price: { ...histogram(STOPS.price), unpriced: 5 },
    battery: histogram(STOPS.battery),
    screen: histogram(STOPS.screen),
    weight: histogram(STOPS.weight),
    brand: ["Apple", "Google", "Samsung", "Xiaomi", "Nokia", "Sony", "Honor", "Oppo"].map((b, i) => ({
      value: b,
      label: b,
      count: 40 - i,
    })),
    vendor: ["Qualcomm", "MediaTek", "Unisoc"].map((v, i) => ({ value: v, label: v, count: 30 - i })),
    charging: { "30": 70, "65": 20 },
    ram: { "4": 100, "8": 80 },
    storage: { "128": 90 },
    refresh: { "90": 50, "120": 30 },
    features: { wireless: 10, nfc: 40, "5g": 60 },
    missing: { price: 3, year: 1, screen: 2, weight: 2, refresh: 1, charging: 1, battery: 1, ram: 1, storage: 1 },
    ...over,
  };
}

export function item(slug: string, over: Partial<CatalogueItem> = {}): CatalogueItem {
  return {
    slug,
    href: `/phone/${slug}`,
    brand: "Acme",
    name: slug,
    released: "1 May 2025",
    price: "€299",
    specs: { soc: "Chip" },
    cells: { released: "1 May 2025", price: "€299", soc: "Chip" },
    ...over,
  };
}

export function response(over: Partial<CatalogueResponse> = {}): CatalogueResponse {
  return {
    total: 2,
    page: 1,
    pageCount: 1,
    perPage: 24,
    catalogueSize: 2295,
    facets: facets(),
    relax: {},
    hiddenBySort: 0,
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
    released: "1 May 2025",
    price: "€299",
    priceNote: "Lowest price on idealo.it, 20 Nov 2026",
    versions: [
      {
        label: "128 GB · 8 GB RAM",
        price: "€299",
        detail: "1 listing on idealo.it",
        listings: [{ name: "Acme One 128GB Black", price: "€299", offers: "12 offers" }],
      },
    ],
    new: true,
    glance: [
      { label: "Price", value: "€299", at: 0.3, min: 0, max: 1500, bins: [1, 2, 3], sentence: "Cheaper than most." },
    ],
    catalogueSize: "2,295",
    groups: [
      { title: "Launch", rows: [{ label: "Released", value: "1 May 2025" }] },
      { title: "Network combos", combos: { lte_ca_max: 4, nr_nsa: "yes", nr_bands: [78] } },
    ],
    ...over,
  };
}
