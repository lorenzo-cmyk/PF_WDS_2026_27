// Shapes of the FastAPI backend's responses, and how to reach it.
import type { Capabilities, Option, PhoneCardProps, SpecMeterProps } from "@/components/pf";

export interface CardData extends Omit<PhoneCardProps, "onOpen" | "loading" | "compact" | "note"> {
  slug: string;
  href: string;
}
export interface CatalogueItem extends CardData {
  cells: Record<string, string>;
}
export interface Histogram {
  stops: number[];
  bins: number[];
}
export interface Facets {
  price: Histogram & { unpriced: number };
  battery: Histogram;
  screen: Histogram;
  weight: Histogram;
  brand: Option[];
  ram: Record<string, number>;
  storage: Record<string, number>;
  refresh: Record<string, number>;
  features: Record<string, number>;
  /** Phones matching every other filter but without this spec's value: left out while it is set. */
  missing: Record<"price" | "battery" | "screen" | "weight" | "year" | "ram" | "storage" | "refresh", number>;
}
export interface CatalogueResponse {
  total: number;
  page: number;
  pageCount: number;
  perPage: number;
  catalogueSize: number;
  facets: Facets;
  /** Phones each filter would bring back if removed alone (for the empty state). */
  relax: Record<string, number>;
  hiddenBySort: number;
  /** A search that found nothing, with misspelt words fixed, when that finds phones. */
  didYouMean: { q: string; count: number } | null;
  items?: CatalogueItem[];
}
export interface DatasheetGroupData {
  title: string;
  rows?: { label: string; value: string }[];
  combos?: Capabilities;
}
export interface DatasheetData {
  slug: string;
  brand: string;
  name: string;
  fullName: string;
  released?: string;
  announced?: string;
  status?: string;
  image?: string;
  price?: string;
  priceNote?: string | null;
  glance: SpecMeterProps[];
  catalogueSize: string;
  groups: DatasheetGroupData[];
}

/** Server-side calls go straight to the backend; the browser goes through the Next.js rewrites. */
export const BACKEND = process.env.BACKEND_URL ?? "http://localhost:8077";

export async function getCatalogue(qs: string, signal?: AbortSignal): Promise<CatalogueResponse> {
  const r = await fetch("/api/phones" + (qs ? "?" + qs : ""), { signal });
  if (!r.ok) throw new Error("Couldn't load the phones");
  return r.json();
}

export async function getCards(slugs: string[]): Promise<CardData[]> {
  if (!slugs.length) return [];
  const r = await fetch("/api/cards?slugs=" + encodeURIComponent(slugs.join(",")));
  if (!r.ok) throw new Error("Couldn't load the phones");
  return r.json();
}
