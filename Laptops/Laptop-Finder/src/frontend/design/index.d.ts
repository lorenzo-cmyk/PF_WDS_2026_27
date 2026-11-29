import type * as React from 'react';
export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  /** secondary (default) · primary: the one main action per view · ghost: inline and back actions */
  variant?: 'secondary' | 'primary' | 'ghost';
  size?: 'md' | 'sm';
  icon?: React.ReactNode;
}
export declare function Button(props: ButtonProps): React.ReactElement;
export interface BadgeProps {
  /** warn: launch status other than available · new: released in the last 90 days · danger: errors · neutral: a plain fact */
  tone?: 'neutral' | 'new' | 'warn' | 'danger';
  children?: React.ReactNode;
  className?: string;
}
export declare function Badge(props: BadgeProps): React.ReactElement;
export interface SearchFieldProps { value?: string; defaultValue?: string; onChange?: (value: string) => void; placeholder?: string; className?: string }
export declare function SearchField(props: SearchFieldProps): React.ReactElement;
export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> { label?: string; options: { value: string; label: string }[] }
export declare function Select(props: SelectProps): React.ReactElement;
export interface ChipProps extends React.ButtonHTMLAttributes<HTMLButtonElement> { selected?: boolean }
export declare function Chip(props: ChipProps): React.ReactElement;
export interface RangeSliderProps {
  /** Values at equal distances along the track (non-linear scale); or min + max for a linear one */
  stops?: number[]; min?: number; max?: number;
  /** Minimum step; grows with wide segments */
  step?: number;
  tickFormat?: (n: number) => string;
  /** [lo, hi]; a thumb at min/max means no limit on that side */
  value?: [number, number]; defaultValue?: [number, number]; onChange?: (value: [number, number]) => void;
  /** One thumb: "at most" */
  single?: 'max';
  format?: (n: number) => string; label?: string;
  /** Phone counts per equal bucket across [min, max] */
  histogram?: number[];
  ticks?: number[];
  /** Readout at the open ends, e.g. "€1,500+"; set openMin/openMax false for closed scales (years) */
  /** Readout while untouched (both ends open), e.g. "Any price" */
  anyLabel?: string;
  anyMinLabel?: string; anyMaxLabel?: string; openMin?: boolean; openMax?: boolean;
  className?: string;
}
export declare function RangeSlider(props: RangeSliderProps): React.ReactElement;
export interface Option { value: string; label: string; count?: number }
export interface CheckboxListProps { options: Option[]; value?: string[]; defaultValue?: string[]; onChange?: (value: string[]) => void; searchable?: boolean; searchPlaceholder?: string; limit?: number; className?: string }
export declare function CheckboxList(props: CheckboxListProps): React.ReactElement;
export interface SwitchProps { label: string; hint?: string; count?: number; checked?: boolean; defaultChecked?: boolean; onChange?: (on: boolean) => void; disabled?: boolean; className?: string }
export declare function Switch(props: SwitchProps): React.ReactElement;
export interface SegmentedControlProps { options: Option[]; value?: string; defaultValue?: string; onChange?: (value: string) => void; label?: string; className?: string }
export declare function SegmentedControl(props: SegmentedControlProps): React.ReactElement;
export interface FilterSectionProps { title: string; summary?: string | null; onReset?: () => void; defaultOpen?: boolean; children?: React.ReactNode; className?: string }
export declare function FilterSection(props: FilterSectionProps): React.ReactElement;
export interface FilterFieldProps { label?: string; note?: string; children?: React.ReactNode }
export declare function FilterField(props: FilterFieldProps): React.ReactElement;
export interface FilterPanelProps { title?: string | false; onReset?: (() => void) | null; children?: React.ReactNode; className?: string }
export declare function FilterPanel(props: FilterPanelProps): React.ReactElement;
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
  /** The lowest price on idealo.it, e.g. "€279" */
  price?: string;
  /** Released in the last 90 days: a `new` badge next to the date, on cards and the datasheet */
  new?: boolean;
}
export interface PhoneCardProps extends Phone {
  specs?: { soc?: Spec; memory?: Spec; rearCamera?: Spec; frontCamera?: Spec; battery?: Spec; screen?: Spec };
  /** Link to the datasheet, e.g. "/phone/motorola_edge_60_fusion-13752"; the card renders as <a>. */
  href?: string;
  /** Skeleton of the same size while a page loads. */
  loading?: boolean;
  /** Chat layout: picture, name, note, price. */
  compact?: boolean;
  /** The assistant's one-line reason, compact only. */
  note?: string;
  /** Client-side routing; modified clicks fall through to the browser. */
  onOpen?: (e: React.MouseEvent) => void;
  className?: string;
}
export declare function PhoneCard(props: PhoneCardProps): React.ReactElement;
export interface ActiveFiltersProps { items: { key?: string; label: string }[]; onRemove?: (item: { key?: string; label: string }) => void; onClear?: () => void; className?: string }
export declare function ActiveFilters(props: ActiveFiltersProps): React.ReactElement | null;
export interface FilterSheetProps { count?: number; onApply?: () => void; onClear?: () => void; onClose?: () => void; floating?: boolean; children?: React.ReactNode; className?: string }
export declare function FilterSheet(props: FilterSheetProps): React.ReactElement;
export interface EmptyStateProps { title: string; children?: React.ReactNode; action?: React.ReactNode; className?: string }
export declare function EmptyState(props: EmptyStateProps): React.ReactElement;
export interface TableColumn { key: string; label: string; numeric?: boolean; sortable?: boolean }
export interface TableRow { href?: string; brand: string; name: string; image?: string; cells: Record<string, React.ReactNode>; num?: Record<string, number | null> }
export interface PhoneTableProps { columns: TableColumn[]; rows: TableRow[]; sort?: { key: string; dir: 'asc' | 'desc' } | null; defaultSort?: { key: string; dir: 'asc' | 'desc' }; onSort?: (sort: { key: string; dir: 'asc' | 'desc' }) => void; onOpen?: (row: TableRow, e: React.MouseEvent) => void; className?: string }
export declare function PhoneTable(props: PhoneTableProps): React.ReactElement;
export interface SpecMeterProps { label: string; value: string; at: number; min: number; max: number; bins: number[]; sentence: string; className?: string }
export declare function SpecMeter(props: SpecMeterProps): React.ReactElement;
export interface NetworkCombosProps {
  /** The `capabilities` block from parsed/combos.jsonl, the only part read: supported features only, numbers are lower bounds */
  capabilities?: { lte_ca_max?: number; nr_nsa?: 'yes' | 'partial'; nr_bands?: number[]; nr_ca_intra?: boolean; nr_ca_inter?: boolean; endc_combos?: { nr: number[]; lte_cc?: number }[] };
  className?: string;
}
export declare function NetworkCombos(props: NetworkCombosProps): React.ReactElement;
export interface PaginationProps { page: number; pageCount: number; perPage?: number; total?: number; onChange?: (page: number) => void; className?: string }
export declare function Pagination(props: PaginationProps): React.ReactElement;
export interface DatasheetRow { label: string; value?: string | null }
export interface DatasheetGroup { title: string; rows?: DatasheetRow[]; /** Custom body instead of rows, e.g. NetworkCombos */ content?: React.ReactNode }
/** One idealo product of a configuration (a colour, an edition); its offers are on its page on idealo.it. */
export interface VersionListing { name: string; price: string; /** "43 offers" */ offers: string; /** Its page on idealo.it: the line links there, in a new tab */ href?: string }
/** One memory configuration of a phone, priced on idealo.it; or the listings whose configuration is unknown ("Other listings"). */
export interface PhoneVersion {
  /** "256 GB · 8 GB RAM", or "Other listings" */
  label: string;
  /** The lowest price of its listings; absent when idealo.it does not sell it */
  price?: string;
  /** "5 listings on idealo.it"; with no price "Not on idealo.it" or "No listing matched" */
  detail: string;
  /** The line holding the phone's cheapest product, where the price above comes from: never hidden behind "N more" */
  source?: boolean;
  /** Its products, cheapest first: tapping the line shows them */
  listings?: VersionListing[];
}
export interface PriceVersionsProps { versions?: PhoneVersion[]; className?: string }
export declare function PriceVersions(props: PriceVersionsProps): React.ReactElement | null;
export interface VersionsCardProps { brand: string; name: string; /** The phone's datasheet: makes the name a link */ href?: string; /** Client-side routing; modified clicks fall through to the browser */ onOpen?: (e: React.MouseEvent) => void; versions?: PhoneVersion[]; className?: string }
export declare function VersionsCard(props: VersionsCardProps): React.ReactElement;
export interface DatasheetProps extends Phone { /** Under the price, e.g. "Lowest price on idealo.it, 23 Nov 2026 · 8 offers" */ priceNote?: string; /** The phone's page on idealo.it: makes the price note a link, opened in a new tab */ priceHref?: string; /** The memory configurations priced on idealo.it, listed under the price note (see `PriceVersions`) */ versions?: PhoneVersion[]; /** Skeleton of the same layout */ loading?: boolean; groups: DatasheetGroup[]; glance?: SpecMeterProps[]; catalogueSize?: string; onBack?: () => void; className?: string }
export declare function Datasheet(props: DatasheetProps): React.ReactElement;
export interface ChatLauncherProps extends React.ButtonHTMLAttributes<HTMLButtonElement> { floating?: boolean }
export declare function ChatLauncher(props: ChatLauncherProps): React.ReactElement;
export interface ChatPanelProps { title?: string; subtitle?: string; onClose?: () => void; composer?: React.ReactNode; children?: React.ReactNode; floating?: boolean; className?: string }
export declare function ChatPanel(props: ChatPanelProps): React.ReactElement;
export interface ChatWelcomeProps { title?: string; children?: React.ReactNode; starters?: { label: string; hint?: string }[]; onStart?: (starter: { label: string; hint?: string }) => void; className?: string }
export declare function ChatWelcome(props: ChatWelcomeProps): React.ReactElement;
export interface ChatMessageProps { role?: 'assistant' | 'user'; typing?: boolean; error?: boolean; picks?: React.ReactNode; children?: React.ReactNode; className?: string }
export declare function ChatMessage(props: ChatMessageProps): React.ReactElement;
export interface ChatQuestionProps { question: string; kind: 'range' | 'choice'; range?: RangeSliderProps & { answer?: (v: [number, number]) => string }; options?: { value: string; label: string; hint?: string }[]; multiple?: boolean; name?: string; onAnswer?: (value: unknown, text: string) => void; onSkip?: () => void; className?: string }
export declare function ChatQuestion(props: ChatQuestionProps): React.ReactElement;
export interface CompareRow { label: string; values: (string | null)[]; raw?: (number | null)[]; better?: 'low' | 'high' }
export interface CompareTableProps { phones: { brand: string; name: string; image?: string; href?: string }[]; rows: CompareRow[]; note?: string; className?: string }
export declare function CompareTable(props: CompareTableProps): React.ReactElement;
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
export declare function BarChart(props: BarChartProps): React.ReactElement;
export interface ChatComposerProps { value?: string; defaultValue?: string; onChange?: (value: string) => void; onSend?: (text: string) => void; suggestions?: string[]; placeholder?: string; disabled?: boolean; className?: string }
export declare function ChatComposer(props: ChatComposerProps): React.ReactElement;
declare global { interface Window { PhoneFinder: { Button: typeof Button; Badge: typeof Badge; SearchField: typeof SearchField; Select: typeof Select; Chip: typeof Chip; RangeSlider: typeof RangeSlider; CheckboxList: typeof CheckboxList; Switch: typeof Switch; SegmentedControl: typeof SegmentedControl; FilterSection: typeof FilterSection; FilterField: typeof FilterField; FilterPanel: typeof FilterPanel; ActiveFilters: typeof ActiveFilters; FilterSheet: typeof FilterSheet; EmptyState: typeof EmptyState; PhoneCard: typeof PhoneCard; PhoneTable: typeof PhoneTable; SpecMeter: typeof SpecMeter; NetworkCombos: typeof NetworkCombos; ChatQuestion: typeof ChatQuestion; CompareTable: typeof CompareTable; BarChart: typeof BarChart; Pagination: typeof Pagination; Datasheet: typeof Datasheet; PriceVersions: typeof PriceVersions; VersionsCard: typeof VersionsCard; ChatLauncher: typeof ChatLauncher; ChatPanel: typeof ChatPanel; ChatWelcome: typeof ChatWelcome; ChatMessage: typeof ChatMessage; ChatComposer: typeof ChatComposer } } }
