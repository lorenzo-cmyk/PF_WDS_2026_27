// The backend's response shapes, from its OpenAPI schema (src/shared/openapi.json -> lib/api-schema.d.ts;
// `npm run api-types` regenerates it), and how to reach it.
import type { components } from "./api-schema";

/** The backend leaves out what the dataset lacks and never sends null, so `x?: T | null` is `x?: T`. */
type NoNull<T> = T extends null
  ? never
  : T extends (infer U)[]
    ? NoNull<U>[]
    : T extends object
      ? { [K in keyof T]: NoNull<T[K]> }
      : T;
type Schema<K extends keyof components["schemas"]> = NoNull<components["schemas"][K]>;

export type CardData = Schema<"Card">;
export type CatalogueItem = Schema<"CatalogueItem">;
export type Histogram = Schema<"Histogram">;
export type Facets = Schema<"Facets">;
export type CatalogueResponse = Schema<"CatalogueResponse">;
export type DatasheetGroupData = Schema<"Group">;
export type DatasheetData = Schema<"Datasheet">;

/** Server-side calls go straight to the backend; the browser goes through the Next.js rewrites. */
export const BACKEND = process.env.BACKEND_URL || `http://localhost:${process.env.LAPTOP_FINDER_API_PORT || 8085}`;

export async function getCatalogue(qs: string, signal?: AbortSignal): Promise<CatalogueResponse> {
  const r = await fetch("/api/laptops" + (qs ? "?" + qs : ""), { signal });
  if (!r.ok) throw new Error("Couldn't load the laptops");
  return r.json();
}

export async function getCards(slugs: string[]): Promise<CardData[]> {
  if (!slugs.length) return [];
  const r = await fetch("/api/cards?slugs=" + encodeURIComponent(slugs.join(",")));
  if (!r.ok) throw new Error("Couldn't load the laptops");
  return r.json();
}
