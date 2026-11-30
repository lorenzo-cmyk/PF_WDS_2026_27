import { Catalogue, type Initial } from "@/components/app/Catalogue";
import { BACKEND } from "@/lib/api";
import { parse, serialize } from "@/lib/filters";

type SP = Record<string, string | string[] | undefined>;

/** The first page of results, rendered on the server; the catalogue takes over in the browser. */
async function first(sp: SP): Promise<Initial | null> {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(sp)) if (typeof v === "string") params.set(k, v);
  const page = Math.max(1, Math.trunc(Number(params.get("page"))) || 1);
  const qs = serialize(parse(params), page);
  try {
    const r = await fetch(`${BACKEND}/api/laptops${qs ? "?" + qs : ""}`, { cache: "no-store" });
    if (!r.ok) console.error("laptop-finder: the backend answered /api/laptops with", r.status);
    return r.ok ? { qs, data: await r.json() } : null;
  } catch (e) {
    console.error("laptop-finder: the backend is unreachable for /api/laptops:", e instanceof Error ? e.message : e);
    return null; // the browser retries and shows the error state if the backend is down
  }
}

export default async function Home({ searchParams }: { searchParams: Promise<SP> }) {
  const initial = await first(await searchParams);
  // Rendered per request (it reads searchParams), so useSearchParams needs no Suspense boundary.
  return <Catalogue initial={initial} />;
}
