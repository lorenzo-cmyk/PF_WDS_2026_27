"use client";
// All catalogue filters as a structured panel, sections in the fixed order of the brand book:
// Price, Brand, Announced, Size and display, Battery, Memory, Chipset, Features. Counts and histograms
// come from the backend, computed on the catalogue with every other filter in force.
import {
  CheckboxList,
  FilterField,
  FilterPanel,
  FilterSection,
  RangeSlider,
  SegmentedControl,
  Switch,
} from "@/components/pf";
import type { Facets } from "@/lib/api";
import { DEFAULTS, FEATURES, SLIDERS, STOPS, summaries, type Filters } from "@/lib/filters";

interface Props {
  value: Filters;
  facets: Facets | null;
  onChange: (f: Filters) => void;
  /** Phones: sections other than Price and Brand start collapsed. */
  compact?: boolean;
  title?: string | false;
}

const seg = (label: string, counts: Record<string, number> | undefined, unit: string) => [
  { value: "any", label: "Any" },
  ...Object.keys(counts || {}).map((t) => ({ value: t, label: `${t} ${unit}`, count: counts?.[t] })),
];

/** "149 phones without a listed weight are hidden while a weight limit is set." */
function hidden(n: number | undefined, what: string, during: string): string | null {
  if (!n) return null;
  return `${n.toLocaleString("en")} ${n === 1 ? "phone" : "phones"} without ${what} ${n === 1 ? "is" : "are"} hidden while ${during}.`;
}

export function FilterBody({ value: f, facets, onChange, compact, title }: Props) {
  const s = summaries(f);
  const set = (patch: Partial<Filters>) => onChange({ ...f, ...patch });
  const sw = (k: string) => f.f.includes(k);
  const toggle = (k: string, on: boolean) => set({ f: on ? [...f.f, k] : f.f.filter((x) => x !== k) });
  const touched = Object.values(s).some(Boolean);
  const reset = () => onChange({ ...DEFAULTS, q: f.q, sort: f.sort, dir: f.dir });
  const open = !compact;
  const miss = facets?.missing;
  const yearSet = !!s.year,
    screenSet = f.screen[0] > DEFAULTS.screen[0] || f.screen[1] < DEFAULTS.screen[1];
  const batterySet = f.battery[0] > DEFAULTS.battery[0] || f.battery[1] < DEFAULTS.battery[1];
  // Checked brands stay in view above the top six, then the rest by count.
  const brands = [...(facets?.brand || [])].sort(
    (a, b) => Number(f.brand.includes(b.value)) - Number(f.brand.includes(a.value)),
  );

  return (
    <FilterPanel title={title} onReset={touched ? reset : null}>
      <FilterSection title="Price" summary={s.price} onReset={() => set({ price: DEFAULTS.price })}>
        <FilterField note={s.price ? hidden(miss?.price, "a € price", "a price range is set") : null}>
          <RangeSlider
            {...SLIDERS.price}
            value={f.price}
            onChange={(price) => set({ price })}
            histogram={facets?.price.bins}
          />
        </FilterField>
      </FilterSection>
      <FilterSection title="Brand" summary={s.brand} onReset={() => set({ brand: [] })}>
        <CheckboxList
          options={brands}
          value={f.brand}
          onChange={(brand) => set({ brand })}
          searchable
          searchPlaceholder="Find a brand"
          limit={6}
        />
      </FilterSection>
      <FilterSection title="Announced" summary={s.year} onReset={() => set({ year: DEFAULTS.year })} defaultOpen={open}>
        <FilterField note={yearSet ? hidden(miss?.year, "an announcement date", "years are set") : null}>
          <RangeSlider {...SLIDERS.year} value={f.year} onChange={(year) => set({ year })} />
        </FilterField>
      </FilterSection>
      <FilterSection
        title="Size and display"
        summary={s.size}
        onReset={() => set({ screen: DEFAULTS.screen, weight: DEFAULTS.weight, refresh: "any" })}
        defaultOpen={open}
      >
        <FilterField
          label="Screen size"
          note={screenSet ? hidden(miss?.screen, "a listed screen size", "a size range is set") : null}
        >
          <RangeSlider
            {...SLIDERS.screen}
            value={f.screen}
            onChange={(screen) => set({ screen })}
            histogram={facets?.screen.bins}
          />
        </FilterField>
        <FilterField
          label="Weight, at most"
          note={f.weight < DEFAULTS.weight ? hidden(miss?.weight, "a listed weight", "a weight limit is set") : null}
        >
          <RangeSlider
            {...SLIDERS.weight}
            value={[STOPS.weight[0], f.weight]}
            onChange={(v) => set({ weight: v[1] })}
            histogram={facets?.weight.bins}
          />
        </FilterField>
        <FilterField
          label="Refresh rate, at least"
          note={f.refresh !== "any" ? hidden(miss?.refresh, "a listed refresh rate", "a minimum is set") : null}
        >
          <SegmentedControl
            label="Refresh rate"
            value={f.refresh}
            onChange={(refresh) => set({ refresh })}
            options={seg("Refresh", facets?.refresh, "Hz")}
          />
        </FilterField>
      </FilterSection>
      <FilterSection
        title="Battery"
        summary={s.battery}
        onReset={() => set({ battery: DEFAULTS.battery, charging: "any", f: f.f.filter((x) => x !== "wireless") })}
        defaultOpen={open}
      >
        <FilterField note={batterySet ? hidden(miss?.battery, "a listed battery", "a battery range is set") : null}>
          <RangeSlider
            {...SLIDERS.battery}
            value={f.battery}
            onChange={(battery) => set({ battery })}
            histogram={facets?.battery.bins}
          />
        </FilterField>
        <FilterField
          label="Wired charging, at least"
          note={f.charging !== "any" ? hidden(miss?.charging, "a listed charging speed", "a minimum is set") : null}
        >
          <SegmentedControl
            label="Wired charging"
            value={f.charging}
            onChange={(charging) => set({ charging })}
            options={seg("Charging", facets?.charging, "W")}
          />
        </FilterField>
        <Switch
          label="Wireless charging"
          count={facets?.features.wireless}
          checked={sw("wireless")}
          onChange={(on) => toggle("wireless", on)}
        />
      </FilterSection>
      <FilterSection
        title="Memory"
        summary={s.memory}
        onReset={() => set({ ram: "any", storage: "any" })}
        defaultOpen={open}
      >
        <FilterField
          label="RAM, at least"
          note={[
            "The largest configuration counts.",
            f.ram !== "any" ? hidden(miss?.ram, "listed RAM", "a minimum is set") : null,
          ]
            .filter(Boolean)
            .join(" ")}
        >
          <SegmentedControl
            label="RAM"
            value={f.ram}
            onChange={(ram) => set({ ram })}
            options={seg("RAM", facets?.ram, "GB")}
          />
        </FilterField>
        <FilterField
          label="Storage, at least"
          note={f.storage !== "any" ? hidden(miss?.storage, "listed storage", "a minimum is set") : null}
        >
          <SegmentedControl
            label="Storage"
            value={f.storage}
            onChange={(storage) => set({ storage })}
            options={seg("Storage", facets?.storage, "GB")}
          />
        </FilterField>
      </FilterSection>
      <FilterSection title="Chipset" summary={s.chip} onReset={() => set({ chip: [] })} defaultOpen={open}>
        <CheckboxList options={facets?.vendor || []} value={f.chip} onChange={(chip) => set({ chip })} />
      </FilterSection>
      <FilterSection
        title="Features"
        summary={s.features}
        onReset={() => set({ f: f.f.filter((x) => x === "wireless") })}
        defaultOpen={open}
      >
        {FEATURES.map((x) => (
          <Switch
            key={x.key}
            label={x.label}
            hint={x.hint}
            count={facets?.features[x.key]}
            checked={sw(x.key)}
            onChange={(on) => toggle(x.key, on)}
          />
        ))}
      </FilterSection>
    </FilterPanel>
  );
}
