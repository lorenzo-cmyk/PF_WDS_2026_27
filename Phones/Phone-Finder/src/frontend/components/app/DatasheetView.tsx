"use client";
// The datasheet page and its states: loading (same layout as blocks), not found, failed.
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Button, Datasheet, EmptyState, icons, NetworkCombos } from "@/components/pf";
import type { DatasheetData } from "@/lib/api";
import { useChat } from "./ChatProvider";
import { BACK_KEY } from "./Catalogue";

/** Back to the catalogue with search, filters and page kept. */
function useBack() {
  const router = useRouter();
  return () => {
    let url = "/";
    try {
      url = sessionStorage.getItem(BACK_KEY) || "/";
    } catch {
      /* ignore */
    }
    router.push(url);
  };
}

export function DatasheetView({ data }: { data: DatasheetData }) {
  const back = useBack();
  const { setPage } = useChat();
  // Opening the assistant from here suggests "Tell me about the <name>".
  useEffect(() => {
    setPage({ slug: data.slug, name: data.name });
    return () => setPage(null);
  }, [data.slug, data.name, setPage]);
  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [data.slug]);
  const groups = data.groups.map((g) =>
    g.combos
      ? { title: g.title, content: <NetworkCombos capabilities={g.combos} /> }
      : { title: g.title, rows: g.rows },
  );
  return (
    <Datasheet
      brand={data.brand}
      name={data.name}
      released={data.released}
      announced={data.announced}
      status={data.status}
      new={data.new}
      image={data.image}
      price={data.price}
      priceNote={data.priceNote}
      priceHref={data.priceUrl}
      versions={data.versions}
      glance={data.glance}
      catalogueSize={data.catalogueSize}
      groups={groups}
      onBack={back}
    />
  );
}

export function DatasheetLoading() {
  const back = useBack();
  return <Datasheet brand="" name="" groups={[]} loading onBack={back} />;
}

function BackRow() {
  const back = useBack();
  return (
    <div className="pf-sheet-back">
      <Button variant="ghost" icon={icons.back()} onClick={back}>
        Catalogue
      </Button>
    </div>
  );
}

/** A wrong or old link: name the model if the link says it. */
export function DatasheetNotFound({ slug }: { slug: string }) {
  const router = useRouter();
  const back = useBack();
  const words = decodeURIComponent(slug).replace(/-\d+$/, "").replace(/[_-]+/g, " ").trim();
  const name = words.replace(/\b\w/g, (c) => c.toUpperCase());
  return (
    <>
      <BackRow />
      <EmptyState
        title="We couldn't find that phone"
        action={
          <>
            <Button variant="primary" onClick={back}>
              Back to catalogue
            </Button>
            <Button onClick={() => router.push("/?q=" + encodeURIComponent(words))}>Search the catalogue</Button>
          </>
        }
      >
        {name
          ? `The link points to "${name}", which isn't in our catalogue.`
          : "This link doesn't point to a phone in our catalogue."}
      </EmptyState>
    </>
  );
}

export function DatasheetFailed({ onRetry }: { onRetry: () => void }) {
  return (
    <>
      <BackRow />
      <EmptyState
        title="Couldn't load this datasheet"
        action={
          <Button variant="primary" onClick={onRetry}>
            Try again
          </Button>
        }
      >
        Check your connection, then try again.
      </EmptyState>
    </>
  );
}
