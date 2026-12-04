import { cache } from "react";
import type { Metadata } from "next";
import { BACKEND, type DatasheetData } from "@/lib/api";
import { DatasheetNotFound, DatasheetView } from "@/components/app/DatasheetView";

/** Next hands the page its route parameter still percent-encoded ("pro%2B_5g" for "pro+_5g"), and the
 *  metadata function decoded: take both to the plain slug before encoding it again for the backend. */
function unescapeSlug(slug: string): string {
  try {
    return decodeURIComponent(slug);
  } catch {
    return slug;
  }
}

// Once per request: the page and its metadata share the answer.
const load = cache(async (slug: string): Promise<DatasheetData | null> => {
  const r = await fetch(`${BACKEND}/api/laptops/${encodeURIComponent(unescapeSlug(slug))}`, { cache: "no-store" });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error("Couldn't load this datasheet");
  return r.json();
});

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params;
  try {
    const d = await load(slug);
    return { title: d ? `${d.fullName} · Laptop Finder` : "Laptop not found · Laptop Finder" };
  } catch {
    return { title: "Laptop Finder" };
  }
}

export default async function LaptopPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const data = await load(slug);
  return <main className="app-sheet">{data ? <DatasheetView data={data} /> : <DatasheetNotFound slug={slug} />}</main>;
}
