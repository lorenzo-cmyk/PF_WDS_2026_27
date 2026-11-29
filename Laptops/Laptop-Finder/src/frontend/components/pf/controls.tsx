"use client";
// Button, Badge, SearchField, Select, Chip and the filter controls: RangeSlider, CheckboxList,
// Switch, SegmentedControl, FilterSection, FilterField, FilterPanel, ActiveFilters, FilterSheet.
// Ported from design/bundle.reference.js: same markup, classes and behaviour.
import { Fragment, useRef, useState, type ReactNode } from "react";
import { cx, fmtCount, icons, useOverlay } from "./base";
import type {
  ActiveFiltersProps,
  BadgeProps,
  ButtonProps,
  CheckboxListProps,
  ChipProps,
  FilterFieldProps,
  FilterPanelProps,
  FilterSectionProps,
  FilterSheetProps,
  RangeSliderProps,
  SearchFieldProps,
  SegmentedControlProps,
  SelectProps,
  SwitchProps,
} from "./types";

export function Button({ variant = "secondary", size, icon, className, children, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      className={cx("pf-btn", variant !== "secondary" && "pf-btn-" + variant, size === "sm" && "pf-btn-sm", className)}
    >
      {icon}
      {children}
    </button>
  );
}

export function Badge({ tone, children, className }: BadgeProps) {
  return (
    <span className={cx("pf-badge", tone && tone !== "neutral" && "pf-badge-" + tone, className)}>{children}</span>
  );
}

export function SearchField(p: SearchFieldProps) {
  const [own, setOwn] = useState(p.defaultValue || "");
  const value = p.value != null ? p.value : own;
  function set(v: string) {
    if (p.value == null) setOwn(v);
    p.onChange?.(v);
  }
  const label = p.placeholder || "Search laptops";
  return (
    <div className={cx("pf-search", p.className)} role="search">
      {icons.search()}
      <input type="search" value={value} placeholder={label} aria-label={label} onChange={(e) => set(e.target.value)} />
      {value ? (
        <button type="button" className="pf-search-clear" aria-label="Clear search" onClick={() => set("")}>
          {icons.x()}
        </button>
      ) : null}
    </div>
  );
}

export function Select({ label, options, className, ...rest }: SelectProps) {
  return (
    <label className={cx("pf-select", className)}>
      {label ? <span className="pf-select-label">{label}</span> : null}
      <span className="pf-select-box">
        <select {...rest}>
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        {icons.down()}
      </span>
    </label>
  );
}

export function Chip({ selected, className, children, ...rest }: ChipProps) {
  return (
    <button
      type="button"
      {...rest}
      className={cx("pf-chip", className)}
      aria-pressed={selected == null ? undefined : !!selected}
    >
      {selected ? icons.check() : null}
      {children}
    </button>
  );
}

// Piecewise-linear scale: `stops` are values at equal distances along the track,
// so dense parts of the catalogue get more room. Without stops the scale is linear.
export function makeScale(p: { stops?: number[]; min?: number; max?: number; step?: number }) {
  const stops = p.stops || [p.min as number, p.max as number];
  const n = stops.length - 1,
    per = 20,
    total = n * per;
  function nice(x: number) {
    const e = Math.pow(10, Math.floor(Math.log10(x))),
      m = x / e;
    return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * e;
  }
  function snap(v: number, seg: number) {
    const st = Math.max(p.step || 0, nice((stops[seg + 1] - stops[seg]) / per));
    return Math.round(Math.round(v / st) * st * 1e6) / 1e6;
  }
  function toValue(pos: number) {
    if (pos <= 0) return stops[0];
    if (pos >= total) return stops[n];
    const seg = Math.floor(pos / per),
      f = (pos - seg * per) / per;
    return Math.min(stops[n], Math.max(stops[0], snap(stops[seg] + f * (stops[seg + 1] - stops[seg]), seg)));
  }
  function toPos(v: number) {
    if (v <= stops[0]) return 0;
    if (v >= stops[n]) return total;
    for (let i = 0; i < n; i++)
      if (v <= stops[i + 1]) return i * per + ((v - stops[i]) / (stops[i + 1] - stops[i])) * per;
    return total;
  }
  return { total, toValue, toPos, min: stops[0], max: stops[n] };
}

export function RangeSlider(p: RangeSliderProps) {
  const sc = makeScale(p),
    min = sc.min,
    max = sc.max,
    single = p.single;
  const [own, setOwn] = useState<[number, number]>(p.defaultValue || [min, max]);
  const v = p.value || own;
  const fmt = p.format || ((x: number) => String(x));
  function set(nv: [number, number]) {
    if (!p.value) setOwn(nv);
    p.onChange?.(nv);
  }
  const lo = single === "max" ? min : v[0],
    hi = v[1];
  const open = p.openMin !== false && p.openMax !== false;
  const loOpen = open && lo <= min,
    hiOpen = open && hi >= max;
  const readout =
    loOpen && hiOpen
      ? p.anyLabel || "Any"
      : loOpen
        ? "Up to " + fmt(hi)
        : hiOpen
          ? fmt(lo) + " and up"
          : fmt(lo) + "–" + fmt(hi);
  const pct = (x: number) => (sc.toPos(x) / sc.total) * 100;
  const lp = sc.toPos(lo),
    hp = sc.toPos(hi),
    hist = p.histogram;
  function text(x: number, end: "lo" | "hi") {
    return open && end === "lo" && x <= min
      ? p.anyMinLabel || "No minimum"
      : open && end === "hi" && x >= max
        ? p.anyMaxLabel || "No maximum"
        : fmt(x);
  }
  const top = hist ? Math.max(...hist, 1) : 1;
  // Arrows move one step (native); Page Up/Down move ten.
  function page(e: React.KeyboardEvent<HTMLInputElement>, end: "lo" | "hi") {
    if (e.key !== "PageUp" && e.key !== "PageDown") return;
    e.preventDefault();
    const pos = Math.min(sc.total, Math.max(0, Number(e.currentTarget.value) + (e.key === "PageUp" ? 10 : -10)));
    const x = sc.toValue(pos);
    set(end === "lo" ? [Math.min(x, hi), hi] : [lo, Math.max(x, lo)]);
  }
  return (
    <div className={cx("pf-range", p.className)}>
      <div className={cx("pf-range-readout", loOpen && hiOpen && "is-any")} aria-hidden>
        {readout}
      </div>
      {hist ? (
        <div className="pf-hist" aria-hidden>
          {hist.map((c, i) => {
            const x0 = (i / hist.length) * sc.total,
              x1 = ((i + 1) / hist.length) * sc.total;
            return (
              <i
                key={i}
                className={x1 > lp && x0 < hp ? "in" : ""}
                style={{ height: Math.max(2, Math.round((c / top) * 100)) + "%" }}
              />
            );
          })}
        </div>
      ) : null}
      <div className="pf-range-track" style={{ ["--lo" as string]: pct(lo) + "%", ["--hi" as string]: pct(hi) + "%" }}>
        {single === "max" ? null : (
          <input
            type="range"
            min={0}
            max={sc.total}
            step={1}
            value={Math.round(lp)}
            aria-label={(p.label || "") + " minimum"}
            aria-valuetext={text(lo, "lo")}
            onKeyDown={(e) => page(e, "lo")}
            onChange={(e) => set([Math.min(sc.toValue(Number(e.target.value)), hi), hi])}
          />
        )}
        <input
          type="range"
          min={0}
          max={sc.total}
          step={1}
          value={Math.round(hp)}
          aria-label={(p.label || "") + (single === "max" ? "" : " maximum")}
          aria-valuetext={text(hi, "hi")}
          onKeyDown={(e) => page(e, "hi")}
          onChange={(e) => set([lo, Math.max(sc.toValue(Number(e.target.value)), lo)])}
        />
      </div>
      {p.ticks ? (
        <div className="pf-range-ticks" aria-hidden>
          {p.ticks.map((t, i) => {
            const last = i === p.ticks!.length - 1,
              first = i === 0;
            return (
              <span
                key={t}
                className={first ? "is-first" : last ? "is-last" : undefined}
                style={{ left: pct(t) + "%" }}
              >
                {(p.tickFormat || fmt)(t)}
              </span>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}

export function CheckboxList(p: CheckboxListProps) {
  const opts = p.options || [];
  const [own, setOwn] = useState<string[]>(p.defaultValue || []);
  const selected = p.value || own;
  const [q, setQ] = useState("");
  const [all, setAll] = useState(false);
  function toggle(val: string) {
    const n = selected.includes(val) ? selected.filter((x) => x !== val) : selected.concat([val]);
    if (!p.value) setOwn(n);
    p.onChange?.(n);
  }
  let shown = opts.filter((o) => !q || o.label.toLowerCase().includes(q.toLowerCase()));
  const limit = p.limit || 8,
    cut = !q && !all && shown.length > limit;
  if (cut) shown = shown.slice(0, limit);
  return (
    <div className={cx("pf-checks", p.className)}>
      {p.searchable ? (
        <div className="pf-checks-search">
          {icons.search()}
          <input
            type="search"
            placeholder={p.searchPlaceholder || "Find"}
            aria-label={p.searchPlaceholder || "Find"}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
      ) : null}
      <ul role="list">
        {shown.map((o) => {
          const on = selected.includes(o.value),
            disabled = o.count === 0 && !on;
          return (
            <li key={o.value}>
              <label className={cx("pf-check", disabled && "is-disabled")}>
                <input type="checkbox" checked={on} disabled={disabled} onChange={() => toggle(o.value)} />
                <span className="pf-check-label">{o.label}</span>
                {fmtCount(o.count)}
              </label>
            </li>
          );
        })}
      </ul>
      {cut ? (
        <Button variant="ghost" size="sm" onClick={() => setAll(true)}>
          {"Show all " + opts.length}
        </Button>
      ) : null}
      {q && !shown.length ? <p className="pf-checks-none">No match</p> : null}
    </div>
  );
}

export function Switch(p: SwitchProps) {
  const [own, setOwn] = useState(!!p.defaultChecked);
  const on = p.checked != null ? p.checked : own;
  function flip() {
    if (p.disabled) return;
    if (p.checked == null) setOwn(!on);
    p.onChange?.(!on);
  }
  return (
    <label className={cx("pf-switch-row", p.disabled && "is-disabled", p.className)}>
      <span className="pf-switch-label">
        {p.label}
        {p.hint ? <span className="pf-switch-hint">{p.hint}</span> : null}
      </span>
      {fmtCount(p.count)}
      <button
        type="button"
        role="switch"
        aria-checked={on}
        disabled={p.disabled}
        className="pf-switch"
        onClick={flip}
        aria-label={p.label}
      >
        <i />
      </button>
    </label>
  );
}

export function SegmentedControl(p: SegmentedControlProps) {
  const [own, setOwn] = useState(p.defaultValue != null ? p.defaultValue : (p.options[0] || { value: "" }).value);
  const val = p.value != null ? p.value : own;
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  function choose(v: string) {
    if (p.value == null) setOwn(v);
    p.onChange?.(v);
  }
  // Works as a radio group: arrow keys move the selection.
  function onKey(e: React.KeyboardEvent, i: number) {
    const d =
      e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const j = (i + d + p.options.length) % p.options.length;
    choose(p.options[j].value);
    refs.current[j]?.focus();
  }
  return (
    <div className={cx("pf-seg", p.className)} role="radiogroup" aria-label={p.label}>
      {p.options.map((o, i) => {
        const on = o.value === val;
        return (
          <button
            key={o.value}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            className="pf-seg-opt"
            title={o.count != null ? o.count.toLocaleString("en") + " laptops" : undefined}
            onClick={() => choose(o.value)}
            onKeyDown={(e) => onKey(e, i)}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

export function FilterSection(p: FilterSectionProps) {
  const [open, setOpen] = useState(p.defaultOpen !== false);
  return (
    <section className={cx("pf-fsec", open && "is-open", p.className)}>
      <h3 className="pf-fsec-h">
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
          <span className="pf-fsec-title">{p.title}</span>
          {p.summary ? <span className="pf-fsec-sum">{p.summary}</span> : null}
          {icons.down()}
        </button>
      </h3>
      {open ? (
        <div className="pf-fsec-body">
          {p.children}
          {p.summary && p.onReset ? (
            <div>
              <Button variant="ghost" size="sm" onClick={p.onReset}>
                {"Reset " + p.title.toLowerCase()}
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

export function FilterField(p: FilterFieldProps) {
  return (
    <div className="pf-ffield">
      {p.label ? <div className="pf-ffield-label">{p.label}</div> : null}
      {p.children}
      {p.note ? <p className="pf-ffield-note">{p.note}</p> : null}
    </div>
  );
}

export function FilterPanel(p: FilterPanelProps) {
  return (
    <div className={cx("pf-fpanel", p.className)}>
      {p.onReset || p.title !== false ? (
        <div className="pf-fpanel-head">
          <span className="pf-fpanel-title">{p.title || "Filters"}</span>
          {p.onReset ? (
            <Button variant="ghost" size="sm" onClick={p.onReset}>
              Reset all
            </Button>
          ) : null}
        </div>
      ) : null}
      {p.children}
    </div>
  );
}

export function ActiveFilters(p: ActiveFiltersProps) {
  const items = p.items || [];
  if (!items.length) return null;
  return (
    <div className={cx("pf-active", p.className)} role="group" aria-label="Active filters">
      {items.map((it) => (
        <button
          key={it.key || it.label}
          type="button"
          className="pf-chip pf-chip-remove"
          aria-pressed
          aria-label={"Remove filter " + it.label}
          onClick={() => p.onRemove?.(it)}
        >
          {it.label}
          {icons.x()}
        </button>
      ))}
      <Button variant="ghost" size="sm" onClick={p.onClear}>
        Clear all
      </Button>
    </div>
  );
}

export function FilterSheet(p: FilterSheetProps) {
  const ref = useRef<HTMLElement>(null),
    floating = p.floating !== false;
  useOverlay(ref, { active: floating, modal: true, onClose: p.onClose });
  const sheet = (
    <section
      ref={ref}
      className={cx("pf-fsheet", floating && "pf-fsheet-floating", p.className)}
      role="dialog"
      aria-modal={floating ? true : undefined}
      aria-labelledby="pf-fsheet-title"
      tabIndex={-1}
    >
      <header className="pf-fsheet-head">
        <h2 className="pf-fsheet-title" id="pf-fsheet-title">
          Filters
        </h2>
        {p.onClose ? (
          <button type="button" className="pf-chat-close" aria-label="Close filters" onClick={p.onClose}>
            {icons.x()}
          </button>
        ) : null}
      </header>
      <div className="pf-fsheet-body">{p.children}</div>
      <footer className="pf-fsheet-foot">
        <Button onClick={p.onClear}>Clear all</Button>
        <Button variant="primary" onClick={p.onApply} disabled={p.count === 0}>
          {"Show " +
            (p.count != null ? p.count.toLocaleString("en") + " " : "") +
            (p.count === 1 ? "laptop" : "laptops")}
        </Button>
      </footer>
    </section>
  );
  return floating ? (
    <Fragment>
      <div className="pf-scrim" onClick={p.onClose} aria-hidden />
      {sheet}
    </Fragment>
  ) : (
    sheet
  );
}

export type { ReactNode };
