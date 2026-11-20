import { cache } from "react";
import type { Metadata } from "next";
import { BACKEND, type DatasheetData } from "@/lib/api";
import { DatasheetNotFound, DatasheetView } from "@/components/app/DatasheetView";

// Once per request: the page and its metadata share the answer.
const load = cache(async (slug: string): Promise<DatasheetData | null> => {
  const r = await fetch(`${BACKEND}/api/phones/${encodeURIComponent(slug)}`, { cache: "no-store" });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error("Couldn't load this datasheet");
  return r.json();
});

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params;
  try {
    const d = await load(slug);
    return { title: d ? `${d.fullName} · Phone Finder` : "Phone not found · Phone Finder" };
  } catch {
    return { title: "Phone Finder" };
  }
}

export default async function PhonePage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const data = await load(slug);
  return <main className="app-sheet">{data ? <DatasheetView data={data} /> : <DatasheetNotFound slug={slug} />}</main>;
}
