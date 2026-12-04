// Prop types of the Phone Finder components, from design/index.d.ts.
import type * as React from "react";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  /** secondary (default) · primary: the one main action per view · ghost: inline and back actions */
  variant?: "secondary" | "primary" | "ghost";
  size?: "md" | "sm";
  icon?: React.ReactNode;
}
export interface BadgeProps {
  tone?: "neutral" | "new" | "warn" | "danger";
  children?: React.ReactNode;
  className?: string;
}
export interface SearchFieldProps {
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  placeholder?: string;
  className?: string;
}
export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  options: { value: string; label: string }[];
}
export interface ChipProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  selected?: boolean;
}
export interface RangeSliderProps {
  /** Values at equal distances along the track (non-linear scale); or min + max for a linear one */
  stops?: number[];
  min?: number;
  max?: number;
  /** Minimum step; grows with wide segments */
  step?: number;
  tickFormat?: (n: number) => string;
  /** [lo, hi]; a thumb at min/max means no limit on that side */
  value?: [number, number];
  defaultValue?: [number, number];
  onChange?: (value: [number, number]) => void;
  /** One thumb: "at most" */
  single?: "max";
  format?: (n: number) => string;
  label?: string;
  /** Phone counts per equal bucket across [min, max] */
  histogram?: number[];
  ticks?: number[];
  /** Readout while untouched (both ends open), e.g. "Any price" */
  anyLabel?: string;
  anyMinLabel?: string;
  anyMaxLabel?: string;
  openMin?: boolean;
  openMax?: boolean;
  className?: string;
}
export interface Option {
  value: string;
  label: string;
  count?: number;
}
export interface CheckboxListProps {
  options: Option[];
  value?: string[];
  defaultValue?: string[];
  onChange?: (value: string[]) => void;
  searchable?: boolean;
  searchPlaceholder?: string;
  limit?: number;
  className?: string;
}
export interface SwitchProps {
  label: string;
  hint?: string;
  count?: number;
  checked?: boolean;
  defaultChecked?: boolean;
  onChange?: (on: boolean) => void;
  disabled?: boolean;
  className?: string;
}
export interface SegmentedControlProps {
  options: Option[];
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  label?: string;
  className?: string;
}
export interface FilterSectionProps {
  title: string;
  summary?: string | null;
  onReset?: () => void;
  defaultOpen?: boolean;
  children?: React.ReactNode;
  className?: string;
}
export interface FilterFieldProps {
  label?: string;
  note?: string | null;
  children?: React.ReactNode;
}
export interface FilterPanelProps {
  title?: string | false;
  onReset?: (() => void) | null;
  children?: React.ReactNode;
  className?: string;
}

/** A value, plus an optional short detail shown after a middle dot. */
export type Spec = string | { value: string; detail?: string };
export interface Phone {
  brand: string;
  /** Model name without the brand. */
  name: string;
  /** launch.status.released, e.g. "9 April 2025" → "Released …" */
  released?: string;
  /** launch.announced.date, only when there is no release date → "Announced …" */
  announced?: string;
  /** Only when not available: "Coming soon" | "Discontinued" | "Cancelled" */
  status?: string;
  /** picture.file: 160×212 JPEG on white */
  image?: string;
  /** Lowest price on idealo.it in €, e.g. "€279"; omit when idealo has no offer for the phone */
  price?: string;
  /** Released in the last 90 days: shows the `new` badge next to the date */
  new?: boolean;
}
export interface PhoneCardProps extends Phone {
  specs?: { soc?: Spec; memory?: Spec; rearCamera?: Spec; frontCamera?: Spec; battery?: Spec; screen?: Spec };
  href?: string;
  loading?: boolean;
  compact?: boolean;
  note?: string;
  onOpen?: (e: React.MouseEvent) => void;
  className?: string;
}
export interface ActiveFilterItem {
  key?: string;
  label: string;
}
export interface ActiveFiltersProps {
  items: ActiveFilterItem[];
  onRemove?: (item: ActiveFilterItem) => void;
  onClear?: () => void;
  className?: string;
}
export interface FilterSheetProps {
  count?: number;
  onApply?: () => void;
  onClear?: () => void;
  onClose?: () => void;
  floating?: boolean;
  children?: React.ReactNode;
  className?: string;
}
export interface EmptyStateProps {
  title: string;
  children?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}
export interface TableColumn {
  key: string;
  label: string;
  numeric?: boolean;
  sortable?: boolean;
}
export interface TableRow {
  href?: string;
  brand: string;
  name: string;
  image?: string;
  cells: Record<string, React.ReactNode>;
  num?: Record<string, number | null>;
}
export type SortState = { key: string; dir: "asc" | "desc" };
export interface PhoneTableProps {
  columns: TableColumn[];
  rows: TableRow[];
  sort?: SortState | null;
  defaultSort?: SortState;
  onSort?: (sort: SortState) => void;
  onOpen?: (row: TableRow, e: React.MouseEvent) => void;
  className?: string;
}
export interface SpecMeterProps {
  label: string;
  value: string;
  at: number;
  min: number;
  max: number;
  bins: number[];
  sentence: string;
  className?: string;
}
export interface Capabilities {
  lte_ca_max?: number;
  nr_nsa?: "yes" | "partial";
  nr_bands?: number[];
  nr_ca_intra?: boolean;
  nr_ca_inter?: boolean;
  endc_combos?: { nr: number[]; lte_cc?: number }[];
}
export interface NetworkCombosProps {
  /** The `capabilities` block from parsed/combos.jsonl, the only part read: supported features only, numbers are lower bounds */
  capabilities?: Capabilities;
  className?: string;
}
export interface PaginationProps {
  page: number;
  pageCount: number;
  perPage?: number;
  total?: number;
  onChange?: (page: number) => void;
  className?: string;
}
export interface DatasheetRow {
  label: string;
  value?: string | null;
}
export interface DatasheetGroup {
  title: string;
  rows?: DatasheetRow[];
  /** Custom body instead of rows, e.g. NetworkCombos */ content?: React.ReactNode;
}
/** One idealo product of a configuration (a colour, an edition); its offers are on its page on idealo.it. */
export interface VersionListing {
  name: string;
  price: string;
  /** "43 offers" */
  offers: string;
  /** Its page on idealo.it, listing the offers: the line links there, in a new tab. */
  href?: string | null;
}
/**
 * One Amazon.it listing of a configuration, as the seller titles it. An extra beside idealo's, which the design system
 * does not have (the app's departure, see the README): the line shows the day it was scraped where idealo's shows offers.
 */
export interface AmazonListing {
  /** The title as the seller wrote it: long, the line shows its first lines. */
  name: string;
  price: string;
  /** "24 Nov 2026": the day it was scraped. */
  seen: string;
  /** Its page on amazon.it: the line links there, in a new tab. */
  href: string;
}
/** The Amazon.it listings of a configuration. */
export interface AmazonVersion {
  /** The lowest price of its listings. */
  price: string;
  /** "2 listings on Amazon.it". */
  detail: string;
  /** Cheapest first: tapping the line shows them. */
  listings: AmazonListing[];
}
/** One memory configuration of the phone, priced on idealo.it; or the listings whose configuration is unknown. */
export interface PhoneVersion {
  /** "256 GB · 8 GB RAM", or "Other listings". */
  label: string;
  /** The lowest price of its listings; absent when idealo.it does not sell it. */
  price?: string | null;
  /** "5 listings on idealo.it"; with no price "Not on idealo.it" or "No listing matched". */
  detail: string;
  /** True on the line holding the phone's cheapest product, the price above: it is never hidden. */
  source?: boolean | null;
  /** Its products on idealo.it, cheapest first: tapping the line shows them. */
  listings?: VersionListing[] | null;
  /** Its listings on Amazon.it, when the phone has any: a second price on the line, never the one above. */
  amazon?: AmazonVersion | null;
}
export interface VersionsCardProps {
  brand: string;
  name: string;
  /** The phone's datasheet: makes the name a link. */
  href?: string;
  /** Client-side routing; modified clicks fall through to the browser. */
  onOpen?: (e: React.MouseEvent) => void;
  versions?: PhoneVersion[];
  className?: string;
}
export interface DatasheetProps extends Phone {
  priceNote?: string | null;
  /** Where the price comes from (the product's page on idealo.it): the note links there, in a new tab. */
  priceHref?: string | null;
  /** The memory configurations priced on idealo.it, listed under the price. */
  versions?: PhoneVersion[];
  loading?: boolean;
  groups: DatasheetGroup[];
  glance?: SpecMeterProps[];
  catalogueSize?: string;
  onBack?: () => void;
  className?: string;
}
export interface ChatLauncherProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  floating?: boolean;
}
export interface ChatPanelProps {
  title?: string;
  subtitle?: string;
  onClose?: () => void;
  composer?: React.ReactNode;
  children?: React.ReactNode;
  floating?: boolean;
  className?: string;
  actions?: React.ReactNode;
}
export interface Starter {
  label: string;
  hint?: string;
}
export interface ChatWelcomeProps {
  title?: string;
  children?: React.ReactNode;
  starters?: Starter[];
  onStart?: (starter: Starter) => void;
  className?: string;
}
export interface ChatMessageProps {
  role?: "assistant" | "user";
  typing?: boolean;
  error?: boolean;
  picks?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}
export interface ChatQuestionProps {
  question: string;
  kind: "range" | "choice";
  range?: RangeSliderProps & { answer?: (v: [number, number]) => string };
  options?: { value: string; label: string; hint?: string }[];
  multiple?: boolean;
  name?: string;
  onAnswer?: (value: unknown, text: string) => void;
  onSkip?: () => void;
  /** Already answered (restored conversation): locked. */
  done?: boolean;
  className?: string;
}
export interface CompareRow {
  label: string;
  values: (string | null)[];
  raw?: (number | null)[];
  better?: "low" | "high";
}
export interface ComparePhone {
  brand: string;
  name: string;
  image?: string;
  href?: string;
}
export interface CompareTableProps {
  phones: ComparePhone[];
  rows: CompareRow[];
  note?: string;
  onOpen?: (phone: ComparePhone, e: React.MouseEvent) => void;
  className?: string;
}
export interface BarChartBar {
  label: string;
  /** Draws the bar: from zero, against the largest value. */
  value: number;
  /** The value as written, with its unit: "€412", "5,100 mAh". */
  display: string;
}
export interface BarChartProps {
  /** What the bars measure, e.g. "Average lowest price by brand" */
  title: string;
  /** Two to twelve, in the order to draw */
  bars: BarChartBar[];
  /** What was counted, e.g. "Phones with a 120 Hz screen" */
  note?: string;
  className?: string;
}
export interface ChatComposerProps {
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  onSend?: (text: string) => void;
  suggestions?: string[];
  placeholder?: string;
  /** A small muted line under the field, e.g. the model serving the chat. */
  footnote?: string | null;
  disabled?: boolean;
  className?: string;
}
