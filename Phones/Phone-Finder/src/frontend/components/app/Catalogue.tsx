"use client";
// The catalogue (home): search, filters (left rail on laptop, FilterSheet on phones, a drawer
// while the chat is docked), active filters, sort, Grid · Table, cards or table, pagination.
// All state is in the URL, so back from a datasheet returns to the same view.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  ActiveFilters,
  Button,
  EmptyState,
  FilterSheet,
  icons,
  Pagination,
  PhoneCard,
  PhoneTable,
  SearchField,
  SegmentedControl,
  Select,
  useNarrow,
  useOverlay,
  type TableColumn,
} from "@/components/pf";
import { getCatalogue, type CatalogueResponse, type Facets } from "@/lib/api";
import {
  activeItems,
  DEFAULTS,
  filterCount,
  parse,
  relaxWords,
  serialize,
  SORTS,
  without,
  type Filters,
} from "@/lib/filters";
import { useChat } from "./ChatProvider";
import { FilterBody } from "./Filters";

export const COLUMNS: TableColumn[] = [
  { key: "released", label: "Released", sortable: true },
  { key: "price", label: "Price", numeric: true, sortable: true },
  { key: "soc", label: "Chipset" },
  { key: "ram", label: "RAM max", numeric: true, sortable: true },
  { key: "storage", label: "Storage max", numeric: true, sortable: true },
  { key: "battery", label: "Battery", numeric: true, sortable: true },
  { key: "charging", label: "Wired charging", numeric: true, sortable: true },
  { key: "screen", label: "Screen", numeric: true, sortable: true },
  { key: "refresh", label: "Refresh", numeric: true, sortable: true },
  { key: "weight", label: "Weight", numeric: true, sortable: true },
];
const VIEW_KEY = "pf-view";
export const BACK_KEY = "pf-catalogue";

export interface Initial {
  qs: string;
  data: CatalogueResponse;
}

/** Fetches the catalogue for a query string; keeps the last answer while the next loads.
 *  `initial` is the server-rendered answer for the first query, so the page doesn't refetch it. */
function useCatalogue(qs: string | null, initial?: Initial | null) {
  const first = initial && initial.qs === qs ? initial.data : null;
  const [data, setData] = useState<CatalogueResponse | null>(first);
  const [state, setState] = useState<"loading" | "ok" | "error">(first ? "ok" : "loading");
  const [nonce, setNonce] = useState(0);
  // The query and retry count of the answer on screen: nothing to fetch when they match.
  const loaded = useRef(first ? qs + "#0" : null);
  const used = useRef(first ? initial : null);
  useEffect(() => {
    if (qs == null) return;
    const key = qs + "#" + nonce;
    // A navigation to the catalogue (e.g. "Show all" in the chat) renders it on the server:
    // use that answer instead of asking again.
    if (initial && initial !== used.current && initial.qs === qs) {
      used.current = initial;
      loaded.current = key;
      setData(initial.data);
      setState("ok");
      return;
    }
    if (loaded.current === key) return;
    const ac = new AbortController();
    setState("loading");
    getCatalogue(qs, ac.signal)
      .then((d) => {
        loaded.current = key;
        setData(d);
        setState("ok");
      })
      .catch((e) => {
        if (e.name !== "AbortError") setState("error");
      });
    return () => ac.abort();
  }, [qs, nonce, initial]);
  return { data, state, retry: () => setNonce((n) => n + 1) };
}

export function Catalogue({ initial }: { initial?: Initial | null }) {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const narrow = useNarrow();
  const chat = useChat();
  const filters = useMemo(() => parse(new URLSearchParams(sp.toString())), [sp]);
  const page = Math.max(1, Number(sp.get("page")) || 1);
  const qs = serialize(filters, page);
  const { data, state, retry } = useCatalogue(qs, initial);
  const top = useRef<HTMLDivElement>(null);

  // Grid · Table, remembered per browser.
  const [view, setView] = useState<"grid" | "table">("grid");
  useEffect(() => {
    try {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- read after mount: localStorage does not exist on the server
      if (localStorage.getItem(VIEW_KEY) === "table") setView("table");
    } catch {
      /* ignore */
    }
  }, []);
  const chooseView = (v: string) => {
    setView(v as "grid" | "table");
    try {
      localStorage.setItem(VIEW_KEY, v);
    } catch {
      /* ignore */
    }
  };

  // Remember where the catalogue was, for the datasheet's back button.
  useEffect(() => {
    try {
      sessionStorage.setItem(BACK_KEY, qs ? "/?" + qs : "/");
    } catch {
      /* ignore */
    }
  }, [qs]);

  const pending = useRef<ReturnType<typeof setTimeout> | null>(null);
  const go = useCallback(
    (f: Filters, p = 1, push = false) => {
      if (pending.current) {
        clearTimeout(pending.current);
        pending.current = null;
      }
      const s = serialize(f, p);
      const url = (pathname || "/") + (s ? "?" + s : "");
      // The History API, not the router: Next keeps useSearchParams in sync without rendering the
      // page on the server again, so each change costs one request (the browser's), not two.
      if (push) window.history.pushState(null, "", url);
      else window.history.replaceState(null, "", url);
    },
    [pathname],
  );

  // The rail and the drawer apply filters as they change: the panel shows the draft at once,
  // the URL (and the request) follow once the control rests, so dragging a slider sends one request.
  const [draft, setDraft] = useState(filters);
  const draftRef = useRef(filters);
  useEffect(() => {
    draftRef.current = filters;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the panel's draft follows the URL (back, "Clear all") as well as the user
    setDraft(filters);
  }, [filters]);
  const change = useCallback(
    (f: Filters) => {
      draftRef.current = f;
      setDraft(f);
      if (pending.current) clearTimeout(pending.current);
      pending.current = setTimeout(() => go(f), 250);
    },
    [go],
  );
  useEffect(
    () => () => {
      if (pending.current) clearTimeout(pending.current);
    },
    [],
  );

  // Search: debounced 200ms, back to page 1.
  const [q, setQ] = useState(filters.q);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the search box follows the URL as well as the typing
    setQ(filters.q);
  }, [filters.q]);
  useEffect(() => {
    if (q === filters.q) return;
    const t = setTimeout(() => go({ ...draftRef.current, q }), 200);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only typing schedules a search
  }, [q]);

  const [sheet, setSheet] = useState(false);
  const [drawer, setDrawer] = useState(false);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the drawer only exists beside the docked chat
    if (!chat.open) setDrawer(false);
  }, [chat.open]);

  const setPage = (p: number) => {
    go(filters, p, true);
    const el = top.current;
    if (el) window.scrollTo({ top: Math.max(0, el.getBoundingClientRect().top + window.scrollY - 16) });
  };
  const sortValue = filters.sort + ":" + filters.dir;
  const sortOptions = SORTS.some((o) => o.value === sortValue)
    ? SORTS
    : [
        ...SORTS,
        {
          value: sortValue,
          label:
            filters.sort === "released"
              ? "Oldest first"
              : (COLUMNS.find((c) => c.key === filters.sort)?.label || filters.sort) +
                (filters.dir === "desc" ? ", high to low" : ", low to high"),
        },
      ];
  const onSort = (v: string) => {
    const [sort, dir] = v.split(":");
    go({ ...filters, sort, dir: dir as "asc" | "desc" });
  };
  const sortSelect = (cls: string) => (
    <Select
      className={cls}
      label={narrow ? undefined : "Sort"}
      aria-label="Sort"
      value={sortValue}
      onChange={(e) => onSort(e.target.value)}
      options={sortOptions}
    />
  );

  const items = activeItems(filters);
  const nSet = filterCount(filters);
  const filtersLabel = "Filters" + (nSet ? " · " + nSet : "");
  const openPhone = (href: string) => router.push(href);

  const size = data?.catalogueSize;
  const loadingPage = state === "loading" && (!data || data.page !== page || !data.items);
  const results = data?.items || [];

  let body: React.ReactNode;
  if (state === "error" && !data) {
    body = (
      <EmptyState
        title="Couldn't load the phones"
        action={
          <Button variant="primary" onClick={retry}>
            Try again
          </Button>
        }
      >
        Check that the backend is running, then try again.
      </EmptyState>
    );
  } else if (loadingPage) {
    body = (
      <div className="pf-grid" aria-busy>
        {Array.from({ length: 24 }, (_, i) => (
          <PhoneCard key={i} brand="" name="" loading />
        ))}
      </div>
    );
  } else if (data && data.total === 0) {
    body = <Empty filters={filters} data={data} go={go} onAsk={() => chat.setOpen(true)} />;
  } else if (view === "table") {
    body = (
      <PhoneTable
        columns={COLUMNS}
        sort={{ key: filters.sort, dir: filters.dir }}
        onSort={(s) => go({ ...filters, sort: s.key, dir: s.dir })}
        onOpen={(r) => openPhone(r.href!)}
        rows={results.map((r) => ({ href: r.href, brand: r.brand, name: r.name, image: r.image, cells: r.cells }))}
      />
    );
  } else {
    body = (
      <div className="pf-grid">
        {results.map((c) => (
          <PhoneCard key={c.slug} {...c} onOpen={() => openPhone(c.href)} />
        ))}
      </div>
    );
  }

  const count = data ? (
    <p className="app-count" aria-live="polite">
      {data.total.toLocaleString("en") + (data.total === 1 ? " phone" : " phones") + " · lowest prices on idealo.it"}
      {data.hiddenBySort
        ? ` · ${data.hiddenBySort.toLocaleString("en")} without a € price are hidden while sorting by price`
        : ""}
    </p>
  ) : (
    <p className="app-count">Loading phones…</p>
  );

  return (
    <>
      <h1 className="pf-sr">Phone Finder: the phone catalogue</h1>
      <header className="app-top">
        <div className="app-top-in">
          <Link
            className="app-brand"
            href="/"
            onClick={(e) => {
              e.preventDefault();
              go({ ...DEFAULTS });
            }}
          >
            Phone Finder
          </Link>
          <SearchField
            className="app-q"
            value={q}
            onChange={setQ}
            placeholder={size ? `Search ${size.toLocaleString("en")} phones` : "Search phones"}
          />
          {sortSelect("app-sort")}
        </div>
      </header>
      <div className="app-cols">
        <aside className="app-rail" aria-label="Filters">
          <h2 className="pf-sr">Filters</h2>
          <FilterBody value={draft} facets={data?.facets || null} onChange={change} />
        </aside>
        <main className="app-main" ref={top}>
          <div className="app-bar-tools">
            <Button icon={icons.filters()} onClick={() => setSheet(true)} aria-haspopup="dialog">
              {filtersLabel}
            </Button>
            {sortSelect("app-sort")}
          </div>
          <div className="app-bar">
            <Button
              className="app-wide-filters"
              icon={icons.filters()}
              onClick={() => setDrawer(true)}
              aria-haspopup="dialog"
            >
              {filtersLabel}
            </Button>
            {count}
            <SegmentedControl
              className="app-view"
              label="View"
              value={view}
              onChange={chooseView}
              options={[
                { value: "grid", label: "Grid" },
                { value: "table", label: "Table" },
              ]}
            />
          </div>
          <h2 className="pf-sr">Phones</h2>
          <ActiveFilters
            items={items}
            onRemove={(it) => go(without(filters, it.key!))}
            onClear={() => go({ ...DEFAULTS, sort: filters.sort, dir: filters.dir })}
          />
          {body}
          {data && data.total > 0 && !loadingPage ? (
            <Pagination
              className="app-pages"
              page={data.page}
              pageCount={data.pageCount}
              perPage={data.perPage}
              total={data.total}
              onChange={setPage}
            />
          ) : null}
        </main>
      </div>
      {sheet && narrow ? (
        <Sheet
          initial={filters}
          onClose={() => setSheet(false)}
          onApply={(f) => {
            setSheet(false);
            go(f);
          }}
        />
      ) : null}
      {drawer && !narrow ? (
        <Drawer filters={draft} facets={data?.facets || null} onChange={change} onClose={() => setDrawer(false)} />
      ) : null}
    </>
  );
}

/** Nothing matches: say what happened and what would bring phones back, with the real count. */
function Empty({
  filters,
  data,
  go,
  onAsk,
}: {
  filters: Filters;
  data: CatalogueResponse;
  go: (f: Filters) => void;
  onAsk: () => void;
}) {
  const clear = () => go({ ...DEFAULTS, sort: filters.sort, dir: filters.dir });
  const onlySearch = filters.q.trim() && activeItems(filters).length === 1;
  const dym = data.didYouMean;
  if (dym) {
    return (
      <EmptyState
        title="No phones match"
        action={
          <>
            <Button
              variant="primary"
              onClick={() => go({ ...filters, q: dym.q })}
            >{`Show ${dym.count.toLocaleString("en")} ${dym.count === 1 ? "phone" : "phones"} for '${dym.q}'`}</Button>
            <Button onClick={() => go({ ...filters, q: "" })}>Clear search</Button>
          </>
        }
      >
        {`Nothing called '${filters.q.trim()}'. Did you mean '${dym.q}'?`}
      </EmptyState>
    );
  }
  if (onlySearch) {
    return (
      <EmptyState
        title="No phones match"
        action={
          <>
            <Button variant="primary" onClick={() => go({ ...filters, q: "" })}>
              Clear search
            </Button>
            <Button onClick={onAsk}>Ask the assistant</Button>
          </>
        }
      >
        {`Nothing called '${filters.q.trim()}'. Check the spelling, or ask the assistant.`}
      </EmptyState>
    );
  }
  const best = Object.entries(data.relax).sort((a, b) => b[1] - a[1])[0];
  if (best && best[1] > 0) {
    const w = relaxWords(best[0]);
    return (
      <EmptyState
        title="No phones match"
        action={
          <>
            <Button variant="primary" onClick={() => go(without(filters, best[0]))}>
              {w.button}
            </Button>
            <Button onClick={clear}>Clear all</Button>
          </>
        }
      >
        {`${w.verb} to see ${best[1].toLocaleString("en")} ${best[1] === 1 ? "phone" : "phones"}.`}
      </EmptyState>
    );
  }
  return (
    <EmptyState
      title="No phones match"
      action={
        <Button variant="primary" onClick={clear}>
          Clear all
        </Button>
      }
    >
      {`No single change brings phones back. Clear all to see ${data.catalogueSize.toLocaleString("en")} phones.`}
    </EmptyState>
  );
}

/** Phones: the filters in a bottom sheet, applied with "Show <n> phones"; closing discards. */
function Sheet({
  initial,
  onClose,
  onApply,
}: {
  initial: Filters;
  onClose: () => void;
  onApply: (f: Filters) => void;
}) {
  const [draft, setDraft] = useState(initial);
  const [qs, setQs] = useState<string | null>(serialize(initial) + "&items=0");
  useEffect(() => {
    const t = setTimeout(() => setQs(serialize(draft) + "&items=0"), 150);
    return () => clearTimeout(t);
  }, [draft]);
  const { data } = useCatalogue(qs);
  return (
    <FilterSheet
      count={data?.total}
      onClose={onClose}
      onApply={() => onApply(draft)}
      onClear={() => setDraft({ ...DEFAULTS, q: draft.q, sort: draft.sort, dir: draft.dir })}
    >
      <FilterBody value={draft} facets={data?.facets || null} onChange={setDraft} compact title={false} />
    </FilterSheet>
  );
}

/** Laptop with the chat docked: the FilterPanel as a 320px drawer from the left (modal). */
function Drawer({
  filters,
  facets,
  onChange,
  onClose,
}: {
  filters: Filters;
  facets: Facets | null;
  onChange: (f: Filters) => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLElement>(null);
  useOverlay(ref, { active: true, modal: true, onClose });
  return (
    <>
      <div className="pf-scrim app-drawer-scrim" onClick={onClose} aria-hidden />
      <section
        ref={ref}
        className="app-drawer"
        role="dialog"
        aria-modal
        aria-labelledby="app-drawer-title"
        tabIndex={-1}
      >
        <header className="app-drawer-head">
          <h2 className="pf-fsheet-title" id="app-drawer-title">
            Filters
          </h2>
          <button type="button" className="pf-chat-close" aria-label="Close filters" onClick={onClose}>
            {icons.x()}
          </button>
        </header>
        <div className="app-drawer-body">
          <FilterBody value={filters} facets={facets} onChange={onChange} title={false} />
        </div>
      </section>
    </>
  );
}
