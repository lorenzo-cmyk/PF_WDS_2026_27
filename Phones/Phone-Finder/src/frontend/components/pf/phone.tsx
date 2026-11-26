"use client";
// PhoneCard, PhoneTable, Pagination, EmptyState, SpecMeter, NetworkCombos, PriceVersions, VersionsCard and Datasheet,
// ported from design/bundle.reference.js: same markup, classes and behaviour. PriceVersions is the one departure: it
// shows Amazon.it listings beside idealo's (see the README, "The design system's version").
/* eslint-disable @next/next/no-img-element -- the dataset's pictures are served by the backend and shown as they are */
import { Fragment, useState, type ReactNode } from "react";
import { cx, icons, linkProps } from "./base";
import { Badge, Button } from "./controls";
import type {
  Capabilities,
  VersionListing,
  AmazonVersion,
  DatasheetProps,
  PhoneVersion,
  EmptyStateProps,
  NetworkCombosProps,
  PaginationProps,
  PhoneCardProps,
  PhoneTableProps,
  Spec,
  SpecMeterProps,
  SortState,
  VersionsCardProps,
} from "./types";

const SPEC_ROWS: [keyof NonNullable<PhoneCardProps["specs"]>, string][] = [
  ["soc", "Chipset"],
  ["memory", "Memory"],
  ["rearCamera", "Rear camera"],
  ["frontCamera", "Front camera"],
  ["battery", "Battery"],
  ["screen", "Screen"],
];

export function dateLine(p: { released?: string; announced?: string }): string {
  return p.released ? "Released " + p.released : p.announced ? "Announced " + p.announced : "Date not listed";
}

function specParts(v?: Spec): [string | undefined, string | undefined] {
  return v && typeof v === "object" ? [v.value, v.detail] : [v, undefined];
}

export function Plate(p: { image?: string; brand: string; alt?: string; className?: string }) {
  return (
    <div className={cx("pf-plate", p.className)}>
      {/* A plain <img>: the dataset's JPEGs, shown at natural size or smaller. */}
      {p.image ? (
        <img src={p.image} alt={p.alt || ""} loading="lazy" />
      ) : (
        <span className="pf-plate-empty">{p.brand}</span>
      )}
    </div>
  );
}

export function PhoneCard(p: PhoneCardProps) {
  const specs = p.specs || {};
  const label = p.brand + " " + p.name;
  const price = p.price ? (
    <span className="pf-card-price">{p.price}</span>
  ) : (
    <span className="pf-card-missing">Price not listed</span>
  );
  if (p.loading) {
    return (
      <div className={cx("pf-card", "pf-card-loading", p.className)} aria-busy aria-label="Loading phone">
        <div className="pf-plate pf-skel" />
        <div className="pf-card-main">
          {[40, 70, 55, 90, 80, 60, 85, 75, 65, 30].map((w, i) => (
            <span key={i} className="pf-skel pf-skel-line" style={{ width: w + "%" }} />
          ))}
        </div>
      </div>
    );
  }
  if (p.compact) {
    return (
      <a {...linkProps(p, cx("pf-card", "pf-card-compact", p.className), label)}>
        <Plate image={p.image} brand={p.brand} />
        <div className="pf-card-main">
          <div>
            <div className="pf-card-brand">{p.brand}</div>
            <h3 className="pf-card-name">{p.name}</h3>
          </div>
          {p.note ? <p className="pf-card-note">{p.note}</p> : null}
          <div className="pf-card-foot">{price}</div>
        </div>
      </a>
    );
  }
  return (
    <a {...linkProps(p, cx("pf-card", "pf-card-full", p.className), label)}>
      <div className="pf-card-top">
        <Plate image={p.image} brand={p.brand} />
        <div className="pf-card-id">
          <div className="pf-card-brand">{p.brand}</div>
          <h3 className="pf-card-name">{p.name}</h3>
          <div className="pf-card-meta">
            <span>{dateLine(p)}</span>
            {p.new ? <Badge tone="new">New</Badge> : null}
            {p.status ? <Badge tone="warn">{p.status}</Badge> : null}
          </div>
          <div className="pf-card-pricebox">{price}</div>
        </div>
      </div>
      <dl className="pf-card-specs">
        {SPEC_ROWS.map(([key, label]) => {
          const [v, d] = specParts(specs[key]);
          return (
            <div key={key} className="pf-card-row">
              <dt>{label}</dt>
              <dd>
                {v ? (
                  <Fragment>
                    <span className="pf-card-val">{v}</span>
                    {d ? <span className="pf-card-detail">{d}</span> : null}
                  </Fragment>
                ) : (
                  <span className="pf-card-missing">Not listed</span>
                )}
              </dd>
            </div>
          );
        })}
      </dl>
    </a>
  );
}

export function PhoneTable(p: PhoneTableProps) {
  const cols = p.columns || [],
    rows = p.rows || [];
  const [own, setOwn] = useState<SortState | null>(p.defaultSort || null);
  const sort = p.sort !== undefined ? p.sort : own;
  function setSort(key: string) {
    // The first click sorts high to low, the second low to high.
    const dir: SortState["dir"] = sort && sort.key === key && sort.dir === "desc" ? "asc" : "desc";
    const ns = { key, dir };
    if (p.sort === undefined) setOwn(ns);
    p.onSort?.(ns);
  }
  const sorted = rows.slice();
  if (sort && !p.onSort) {
    sorted.sort((a, b) => {
      const x = a.num?.[sort.key],
        y = b.num?.[sort.key];
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      return sort.dir === "asc" ? x - y : y - x;
    });
  }
  return (
    <div className={cx("pf-table-wrap", p.className)} role="region" aria-label="Phones as a table" tabIndex={0}>
      <table className="pf-table">
        <thead>
          <tr>
            <th scope="col" className="pf-table-phone">
              Phone
            </th>
            {cols.map((c) => {
              const on = sort && sort.key === c.key;
              return (
                <th
                  key={c.key}
                  scope="col"
                  className={c.numeric ? "is-num" : undefined}
                  aria-sort={on ? (sort!.dir === "asc" ? "ascending" : "descending") : undefined}
                >
                  {c.sortable ? (
                    <button type="button" onClick={() => setSort(c.key)}>
                      {c.label}
                      <span className={cx("pf-sort", on && "is-on", on && sort!.dir === "asc" && "is-asc")}>
                        {on ? icons.down() : icons.sort()}
                      </span>
                    </button>
                  ) : (
                    c.label
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => (
            <tr key={r.href || r.name}>
              <th scope="row" className="pf-table-phone">
                <a
                  {...linkProps(
                    { href: r.href, onOpen: p.onOpen && ((e) => p.onOpen!(r, e)) },
                    "pf-table-link",
                    r.brand + " " + r.name,
                  )}
                >
                  <Plate image={r.image} brand={r.brand} className="pf-plate-xs" />
                  <span>
                    <span className="pf-card-brand">{r.brand}</span>
                    <span className="pf-table-name">{r.name}</span>
                  </span>
                </a>
              </th>
              {cols.map((c) => {
                const v = r.cells?.[c.key];
                return (
                  <td key={c.key} className={c.numeric ? "is-num" : undefined}>
                    {v == null || v === "" ? <span className="pf-card-missing">Not listed</span> : v}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function SpecMeter(p: SpecMeterProps) {
  const bins = p.bins || [],
    top = Math.max(...bins, 1),
    n = bins.length;
  const at = Math.min(Math.max(p.at, p.min), p.max),
    idx = Math.min(n - 1, Math.floor(((at - p.min) / (p.max - p.min)) * n));
  return (
    <div className={cx("pf-meter", p.className)}>
      <div className="pf-meter-head">
        <span className="pf-meter-label">{p.label}</span>
        <span className="pf-meter-value">{p.value}</span>
      </div>
      <div className="pf-meter-hist" aria-hidden>
        {bins.map((c, i) => (
          <i
            key={i}
            className={i === idx ? "at" : ""}
            style={{ height: Math.max(2, Math.round((c / top) * 100)) + "%" }}
          />
        ))}
        <b style={{ left: ((at - p.min) / (p.max - p.min)) * 100 + "%" }} />
      </div>
      <p className="pf-meter-text">{p.sentence}</p>
    </div>
  );
}

function pages(cur: number, n: number): (number | string)[] {
  const keep = new Set<number>(),
    out: (number | string)[] = [];
  [1, cur - 1, cur, cur + 1, n].forEach((x) => {
    if (x >= 1 && x <= n) keep.add(x);
  });
  Array.from(keep)
    .sort((a, b) => a - b)
    .forEach((x, i, a) => {
      if (i && x - a[i - 1] > 1) out.push("gap" + x);
      out.push(x);
    });
  return out;
}

export function Pagination(p: PaginationProps) {
  const cur = p.page || 1,
    n = p.pageCount || 1,
    per = p.perPage || 24,
    total = p.total;
  function go(x: number) {
    if (x >= 1 && x <= n && x !== cur) p.onChange?.(x);
  }
  const from = (cur - 1) * per + 1,
    to = total != null ? Math.min(cur * per, total) : cur * per;
  return (
    <nav className={cx("pf-pages", p.className)} aria-label="Pages">
      {total != null ? (
        <p className="pf-pages-count">
          {from.toLocaleString("en") + "–" + to.toLocaleString("en") + " of " + total.toLocaleString("en") + " phones"}
        </p>
      ) : null}
      <div className="pf-pages-row">
        <button
          type="button"
          className="pf-page pf-page-step"
          disabled={cur <= 1}
          onClick={() => go(cur - 1)}
          aria-label="Previous page"
        >
          {icons.left()}
        </button>
        <span className="pf-pages-short">{"Page " + cur + " of " + n}</span>
        <span className="pf-pages-list">
          {pages(cur, n).map((x) =>
            typeof x === "string" ? (
              <span key={x} className="pf-page-gap">
                …
              </span>
            ) : (
              <button
                key={x}
                type="button"
                className="pf-page"
                aria-current={x === cur ? "page" : undefined}
                onClick={() => go(x)}
              >
                {x}
              </button>
            ),
          )}
        </span>
        <button
          type="button"
          className="pf-page pf-page-step"
          disabled={cur >= n}
          onClick={() => go(cur + 1)}
          aria-label="Next page"
        >
          {icons.right()}
        </button>
      </div>
    </nav>
  );
}

export function EmptyState(p: EmptyStateProps) {
  return (
    <div className={cx("pf-empty", p.className)} role="status">
      <h2 className="pf-empty-title">{p.title}</h2>
      {p.children ? <p className="pf-empty-body">{p.children}</p> : null}
      {p.action ? <div className="pf-empty-action">{p.action}</div> : null}
    </div>
  );
}

const STATE: Record<string, string> = { yes: "Yes", no: "No", partial: "Partly", to_check: "To be checked" };
function stateText(v?: string | null): ReactNode {
  if (v == null) return <span className="pf-card-missing">Not listed</span>;
  return (
    <span className={"pf-combo-state is-" + v}>
      {v === "yes" ? icons.check() : v === "no" ? icons.x() : null}
      {STATE[v] || v}
    </span>
  );
}
function bandList(nr: number[]) {
  return nr.map((b) => "n" + b).join(" + ") + (nr.length > 1 && nr.every((b) => b === nr[0]) ? " (same band)" : "");
}

// The datasheet's "Network combos" group. Reads only the generic `capabilities` block of the
// combos list: only supported features are listed there and its numbers are lower bounds,
// so absence reads "Not listed", never "No".
export function NetworkCombos(p: NetworkCombosProps) {
  const c: Capabilities = p.capabilities || {},
    combos = (c.endc_combos || []).slice();
  combos.sort((a, b) => a.nr.length - b.nr.length || a.nr[0] - b.nr[0] || (a.nr[1] || 0) - (b.nr[1] || 0));
  const nrCa =
    c.nr_ca_intra && c.nr_ca_inter
      ? "In one band and across bands"
      : c.nr_ca_intra
        ? "In one band"
        : c.nr_ca_inter
          ? "Across bands"
          : null;
  const rows: [string, ReactNode][] = [
    [
      "LTE carrier aggregation",
      c.lte_ca_max ? (
        <span>
          <b>{c.lte_ca_max}</b> carriers
        </span>
      ) : null,
    ],
    ["5G with LTE (EN-DC)", c.nr_nsa ? stateText(c.nr_nsa) : null],
    ["5G bands with LTE", c.nr_bands && c.nr_bands.length ? c.nr_bands.map((b) => "n" + b).join(", ") : null],
    ["5G carrier aggregation", nrCa],
  ];
  return (
    <div className={cx("pf-combos", p.className)}>
      <dl className="pf-combo-dl">
        {rows.map(([label, v]) => (
          <div key={label} className="pf-spec-row">
            <dt>{label}</dt>
            <dd className={v == null ? "pf-spec-missing" : undefined}>{v == null ? "Not listed" : v}</dd>
          </div>
        ))}
      </dl>
      {combos.length ? (
        <div className="pf-combo-wrap" role="region" aria-label="5G and LTE combinations" tabIndex={0}>
          <table className="pf-combo">
            <thead>
              <tr>
                <th scope="col">5G bands</th>
                <th scope="col" className="is-num">
                  LTE carriers alongside
                </th>
              </tr>
            </thead>
            <tbody>
              {combos.map((x) => (
                <tr key={x.nr.join("+")}>
                  <th scope="row" className="pf-combo-bands">
                    {bandList(x.nr)}
                  </th>
                  <td className="is-num">{x.lte_cc ? x.lte_cc : <span className="pf-card-missing">Not given</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <p className="pf-combo-note">Figures are minimums: the phone may support more.</p>
    </div>
  );
}

function anchor(s: string) {
  return (
    "pf-g-" +
    String(s)
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
  );
}

/** How many versions show before "N more". */
export const VERSIONS_SHOWN = 4;

/** A configuration's products: each one's lowest price and offers, linked to its page on idealo.it (in a new tab). The
 * Amazon.it listings are the same lines with the seller's title, which is long: it shows two lines, all of it on hover. */
function Listings({ items, amazon }: { items: VersionListing[]; amazon?: boolean }) {
  return (
    <ul className={cx("pf-listing-list", amazon && "pf-listing-list-amazon")}>
      {items.map((l, i) => {
        const body = (
          <>
            <span className="pf-listing-name" title={amazon ? l.name : undefined}>
              {l.name}
            </span>
            <span className="pf-listing-price">{l.price}</span>
            <span className="pf-listing-offers">{l.offers}</span>
          </>
        );
        return (
          <li key={i}>
            {l.href ? (
              <a className="pf-listing" href={l.href} target="_blank" rel="noopener noreferrer">
                {body}
              </a>
            ) : (
              <div className="pf-listing">{body}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** The Amazon.it listings as lines like the products': where idealo's say their offers, theirs say the day they were
 * scraped. */
function amazonLines(a: AmazonVersion): VersionListing[] {
  return a.listings.map((l) => ({ name: l.name, price: l.price, offers: l.seen, href: l.href }));
}

/** A configuration: its lowest price on idealo.it and, where it has listings, on Amazon.it; tapped, the products and the
 * listings open below it, each shop under its name. */
function VersionRow({ v }: { v: PhoneVersion }) {
  const shop = v.amazon;
  const body = (
    <>
      <span className="pf-version-label">{v.label}</span>
      {v.price ? <span className="pf-version-price">{v.price}</span> : null}
      <span className="pf-version-detail">{v.detail}</span>
      {shop ? (
        <>
          <span className="pf-version-detail pf-version-amazon">{shop.detail}</span>
          <span className="pf-version-price pf-version-amazon-price">{shop.price}</span>
        </>
      ) : null}
    </>
  );
  const products = v.listings ?? [];
  if (!products.length && !shop?.listings.length) {
    return (
      <li>
        <div className={cx("pf-version", !v.price && !shop && "pf-version-none")}>{body}</div>
      </li>
    );
  }
  return (
    <li>
      <details className="pf-version-item">
        <summary className="pf-version">
          {body}
          <span className="pf-version-chevron">{icons.down()}</span>
        </summary>
        {shop ? (
          <>
            {products.length ? (
              <>
                <div className="pf-listing-source">idealo.it</div>
                <Listings items={products} />
              </>
            ) : null}
            <div className="pf-listing-source">Amazon.it</div>
            <Listings items={amazonLines(shop)} amazon />
          </>
        ) : (
          <Listings items={products} />
        )}
      </details>
    </li>
  );
}

/** Under the price: the memory configurations, each with its lowest price on idealo.it and, where the phone has
 * listings there, on Amazon.it; past the first few, behind a disclosure. */
export function PriceVersions({ versions }: { versions?: PhoneVersion[] }) {
  if (!versions || !versions.length) return null;
  const title = versions.some((v) => v.amazon) ? "Versions on idealo.it and Amazon.it" : "Versions on idealo.it";
  let head = versions.slice(0, VERSIONS_SHOWN);
  let rest = versions.slice(VERSIONS_SHOWN);
  // The line the price above comes from stays in sight, even when it is a late one ("Other listings").
  const source = rest.find((v) => v.source);
  if (source) {
    head = [...head, source];
    rest = rest.filter((v) => v !== source);
  }
  // Never "1 more": a single hidden line is shown instead, all of them in their order.
  if (rest.length === 1) {
    head = versions;
    rest = [];
  }
  const list = (items: PhoneVersion[]) => (
    <ul className="pf-version-list">
      {items.map((v, i) => (
        <VersionRow key={i} v={v} />
      ))}
    </ul>
  );
  return (
    <section className="pf-versions" aria-label={title}>
      <div className="pf-label">{title}</div>
      {list(head)}
      {rest.length ? (
        <details className="pf-versions-more">
          <summary>{rest.length} more</summary>
          {list(rest)}
        </details>
      ) : null}
    </section>
  );
}

/** The same list in the chat, on a card of its own; the phone's name opens its datasheet. */
export function VersionsCard(p: VersionsCardProps) {
  const name = p.brand + " " + p.name;
  return (
    <div className={cx("pf-versions-card", p.className)}>
      <p className="pf-versions-card-name">
        {p.href ? (
          <a href={p.href} onClick={p.onOpen}>
            {name}
          </a>
        ) : (
          name
        )}
      </p>
      <PriceVersions versions={p.versions} />
    </div>
  );
}

export function Datasheet(p: DatasheetProps) {
  const groups = p.groups || [];
  const back = p.onBack ? (
    <div className="pf-sheet-back">
      <Button variant="ghost" icon={icons.back()} onClick={p.onBack}>
        Catalogue
      </Button>
    </div>
  ) : null;
  if (p.loading) {
    const line = (w: string, k: string | number) => (
      <span key={k} className="pf-skel pf-skel-line" style={{ width: w }} />
    );
    return (
      <article className={cx("pf-sheet", p.className)} aria-busy aria-label="Loading datasheet">
        {back}
        <div className="pf-sheet-layout">
          <header className="pf-sheet-head">
            <div className="pf-plate pf-plate-lg pf-skel" />
            <div className="pf-sheet-id">
              {line("30%", 1)}
              <span className="pf-skel" style={{ display: "block", height: 32, width: "80%", margin: "6px 0" }} />
              {line("50%", 2)}
            </div>
          </header>
          <div className="pf-sheet-body">
            <div className="pf-glance">
              {line("35%", 3)}
              <div className="pf-skel" style={{ height: 96, marginTop: 12 }} />
            </div>
            <div className="pf-spec">
              {[1, 2, 3, 4, 5, 6, 7, 8].map((i) => (
                <div key={i} className="pf-spec-row">
                  {line("60%", "a")}
                  {line(40 + ((i * 7) % 50) + "%", "b")}
                </div>
              ))}
            </div>
          </div>
        </div>
      </article>
    );
  }
  return (
    <article className={cx("pf-sheet", p.className)}>
      {back}
      <div className="pf-sheet-layout">
        <header className="pf-sheet-head">
          <Plate image={p.image} brand={p.brand} alt={p.brand + " " + p.name} className="pf-plate-lg" />
          <div className="pf-sheet-id">
            <div className="pf-card-brand">{p.brand}</div>
            <h1 className="pf-sheet-name">{p.name}</h1>
            <div className="pf-card-meta">
              <span>{dateLine(p)}</span>
              {p.new ? <Badge tone="new">New</Badge> : null}
              {p.status ? <Badge tone="warn">{p.status}</Badge> : null}
            </div>
            <div className="pf-sheet-price">
              <div className="pf-label">Price</div>
              <div className="pf-sheet-amount">{p.price || "Not listed"}</div>
              {p.priceNote ? (
                <div className="pf-sheet-pnote">
                  {p.priceHref ? (
                    <a
                      href={p.priceHref}
                      target="_blank"
                      rel="noopener noreferrer"
                      title="Opens idealo.it in a new tab"
                    >
                      {p.priceNote}
                    </a>
                  ) : (
                    p.priceNote
                  )}
                </div>
              ) : null}
              <PriceVersions versions={p.versions} />
            </div>
          </div>
        </header>
        <div className="pf-sheet-body">
          {p.glance && p.glance.length ? (
            <section className="pf-glance" aria-label="At a glance">
              <h2 className="pf-glance-title">
                At a glance<span>{"against all " + (p.catalogueSize || "") + " phones in the catalogue"}</span>
              </h2>
              <div className="pf-glance-grid">
                {p.glance.map((m) => (
                  <SpecMeter key={m.label} {...m} />
                ))}
              </div>
            </section>
          ) : null}
          <nav className="pf-sheet-nav" aria-label="Datasheet sections">
            {groups.map((g) => (
              <a key={g.title} href={"#" + anchor(g.title)} className="pf-chip">
                {g.title}
              </a>
            ))}
          </nav>
          <div className="pf-spec">
            {groups.map((g) => (
              <section key={g.title} id={anchor(g.title)} className="pf-spec-group">
                <h2>{g.title}</h2>
                {g.content ? (
                  <div className="pf-spec-content">{g.content}</div>
                ) : (
                  <dl>
                    {(g.rows || []).map((r, i) => {
                      const missing = r.value == null || r.value === "";
                      return (
                        <div key={i} className="pf-spec-row">
                          <dt>{r.label}</dt>
                          <dd className={missing ? "pf-spec-missing" : undefined}>
                            {missing ? "Not listed" : r.value}
                          </dd>
                        </div>
                      );
                    })}
                  </dl>
                )}
              </section>
            ))}
          </div>
        </div>
      </div>
    </article>
  );
}
