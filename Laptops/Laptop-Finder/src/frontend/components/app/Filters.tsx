"use client";
// All catalogue filters as a structured panel, sections in a fixed order: Price, Brand, Use, Processor and graphics,
// Screen and weight, Battery, Memory, System, Features. Counts and histograms come from the backend, computed on the
// catalogue with every other filter in force.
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
import {
  CPU_SHORT,
  DEFAULTS,
  FEATURES,
  GPU_SHORT,
  SLIDERS,
  STOPS,
  sizeText,
  summaries,
  type Filters,
} from "@/lib/filters";

interface Props {
  value: Filters;
  facets: Facets | null;
  onChange: (f: Filters) => void;
  /** Narrow screens: sections other than Price and Brand start collapsed. */
  compact?: boolean;
  title?: string | false;
}

const seg = (counts: Record<string, number> | undefined, label: (t: string) => string) => [
  { value: "any", label: "Any" },
  ...Object.keys(counts || {}).map((t) => ({ value: t, label: label(t), count: counts?.[t] })),
];

/** "4 laptops without a known processor class are shown anyway." (the class filters keep what they cannot tell) */
function shown(n: number | undefined, what: string): string | null {
  if (!n) return null;
  return `${n.toLocaleString("en")} ${n === 1 ? "laptop" : "laptops"} without ${what} ${n === 1 ? "is" : "are"} shown anyway.`;
}

/** "149 laptops without a listed weight are hidden while a weight limit is set." */
function hidden(n: number | undefined, what: string, during: string): string | null {
  if (!n) return null;
  return `${n.toLocaleString("en")} ${n === 1 ? "laptop" : "laptops"} without ${what} ${n === 1 ? "is" : "are"} hidden while ${during}.`;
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
  const screenSet = f.screen[0] > DEFAULTS.screen[0] || f.screen[1] < DEFAULTS.screen[1];
  const batterySet = f.battery[0] > DEFAULTS.battery[0] || f.battery[1] < DEFAULTS.battery[1];
  // Checked brands stay in view above the top six, then the rest by count.
  const brands = [...(facets?.brand || [])].sort(
    (a, b) => Number(f.brand.includes(b.value)) - Number(f.brand.includes(a.value)),
  );

  const ps = (key: "use" | "os" | "chip", on: string[]) => set({ [key]: on });
  return (
    <FilterPanel title={title} onReset={touched ? reset : null}>
      <FilterSection title="Price" summary={s.price} onReset={() => set({ price: DEFAULTS.price })}>
        <RangeSlider
          {...SLIDERS.price}
          value={f.price}
          onChange={(price) => set({ price })}
          histogram={facets?.price.bins}
        />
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
      <FilterSection title="Use" summary={s.use} onReset={() => set({ use: [] })}>
        <CheckboxList options={facets?.use || []} value={f.use} onChange={(on) => ps("use", on)} />
      </FilterSection>
      <FilterSection
        title="Processor and graphics"
        summary={[s.cpu, s.gpu].filter(Boolean).join(", ") || null}
        onReset={() => set({ chip: [], cpu: "any", gpu: "any" })}
        defaultOpen={open}
      >
        <FilterField label="Processor maker">
          <CheckboxList options={facets?.vendor || []} value={f.chip} onChange={(on) => ps("chip", on)} />
        </FilterField>
        <FilterField
          label="Processor class, at least"
          note={[
            "A coarse class read off the model name (there are no benchmark scores in our data).",
            f.cpu !== "any" ? shown(miss?.cpu, "a known processor class") : null,
          ]
            .filter(Boolean)
            .join(" ")}
        >
          <SegmentedControl
            label="Processor class"
            value={f.cpu}
            onChange={(cpu) => set({ cpu })}
            options={seg(facets?.cpu, (t) => (CPU_SHORT[t] || t) + "+")}
          />
        </FilterField>
        <FilterField
          label="Graphics class, at least"
          note={[
            "Entry, Mid and High are dedicated graphics cards, by the model name.",
            f.gpu !== "any" ? shown(miss?.gpu, "a known graphics class") : null,
          ]
            .filter(Boolean)
            .join(" ")}
        >
          <SegmentedControl
            label="Graphics class"
            value={f.gpu}
            onChange={(gpu) => set({ gpu })}
            options={seg(facets?.gpu, (t) => (GPU_SHORT[t] || t) + "+")}
          />
        </FilterField>
      </FilterSection>
      <FilterSection
        title="Screen and weight"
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
            options={seg(facets?.refresh, (t) => t + " Hz")}
          />
        </FilterField>
      </FilterSection>
      <FilterSection
        title="Battery"
        summary={s.battery}
        onReset={() => set({ battery: DEFAULTS.battery })}
        defaultOpen={open}
      >
        <FilterField
          note={
            batterySet
              ? hidden(miss?.battery, "a listed capacity", "a battery range is set")
              : "Capacity in Wh, from Notebookcheck's datasheets only."
          }
        >
          <RangeSlider
            {...SLIDERS.battery}
            value={f.battery}
            onChange={(battery) => set({ battery })}
            histogram={facets?.battery.bins}
          />
        </FilterField>
      </FilterSection>
      <FilterSection
        title="Memory"
        summary={s.memory}
        onReset={() => set({ ram: "any", storage: "any" })}
        defaultOpen={open}
      >
        <FilterField
          label="RAM, at least"
          note={f.ram !== "any" ? hidden(miss?.ram, "listed RAM", "a minimum is set") : null}
        >
          <SegmentedControl
            label="RAM"
            value={f.ram}
            onChange={(ram) => set({ ram })}
            options={seg(facets?.ram, (t) => t + " GB")}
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
            options={seg(facets?.storage, (t) => sizeText(Number(t)))}
          />
        </FilterField>
      </FilterSection>
      <FilterSection title="System" summary={s.os} onReset={() => set({ os: [] })} defaultOpen={open}>
        <CheckboxList options={facets?.os || []} value={f.os} onChange={(on) => ps("os", on)} />
      </FilterSection>
      <FilterSection title="Features" summary={s.features} onReset={() => set({ f: [] })} defaultOpen={open}>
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
