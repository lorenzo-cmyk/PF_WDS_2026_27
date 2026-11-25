Phone Finder is a web app, on phones and laptops, for choosing a phone from our own catalogue: the phones announced 2023–2026 in our dataset that have a price on idealo.it (how many comes from the data, and changes with each price snapshot). It has three surfaces: the **catalogue**, the **datasheet** and the **chat**. The design reads like a good spec sheet: quiet surfaces, numbers that line up, one action color, and one signature color that belongs to the assistant alone.

## Structured and measured

- Every value has a label. Specs are shown as label–value rows or table columns, never as loose text or icons alone.
- Every number can be placed: filters show the catalogue's distribution, the datasheet shows where this phone sits ("Lighter than 91% of the 624 phones with a listed weight"), comparisons mark the better value where better is a fact.
- People answer with controls, not typing, wherever a control fits: sliders, checkboxes, switches, segmented choices, in the filters and in the chat alike. Typing always remains possible in the chat.
- One control per kind of data, the same everywhere: ranges are `RangeSlider`, lists are `CheckboxList`, yes/don't-care is `Switch`, "at least" thresholds are `SegmentedControl`.

## Only our data

- Everything the app shows comes from our dataset: `parsed/datasheets.jsonl` (one document per phone, shape in `schema/datasheet.schema.json`) and the one picture per phone in `images/`. Network combos come from `parsed/combos.jsonl` (`schema/phone-combos.schema.json`): the generic `capabilities` of the catalogue phones in that list. The price alone comes from idealo.it: each phone's lowest price there and the number of offers for it, from the newest price snapshot. Nothing else: no ratings, reviews, seller names, outside benchmark scores, extra photos or invented specs.
- When the dataset has no value, say so: "Not listed". Never fill a gap with a guess, a dash or a placeholder.
- The assistant answers only from the same dataset. It recommends phones that are in the catalogue, quotes their values exactly, and says "that isn't in our data" when asked about anything else.
- Examples in this design system use real records from the dataset.

## The three surfaces

1. **Catalogue** (home). Search field, a structured `FilterPanel` (left rail on laptop, inside a `FilterSheet` on phones), `ActiveFilters`, sort, result count, a grid of `PhoneCard`s or a sortable `PhoneTable` (Grid · Table switch), `Pagination` (24 per page), `EmptyState` when nothing matches.
2. **Datasheet.** Each card is a link to that phone's full datasheet, its own page (`/phone/<slug>`): picture, name, date, the lowest price on idealo.it with each memory version's price under it (`PriceVersions`), "At a glance" (`SpecMeter`s placing price, battery, screen, weight, wired charging and RAM in the catalogue: always three or six, so the rows are full), then every group of the dataset in its order, with "Network combos" (`NetworkCombos`) after Network for the phones in the combos list. A back button returns to the catalogue with the search, filters and page kept.
3. **Chat.** The volt `ChatLauncher` bottom-right, on the catalogue and on every datasheet, opens the `ChatPanel`: full screen on phones; on laptops docked to the right edge, 400px wide, with the page narrowing beside it so nothing is covered. One conversation across pages. The assistant asks with controls (`ChatQuestion`: a budget slider, a short list of choices), answers with phones as compact cards, compares them in a `CompareTable`, lists one phone's versions and their prices on a `VersionsCard`, and shows numbers across the catalogue (by brand, by year) in a `BarChart`; tapping a phone opens its datasheet. Comparing phones is done by asking the assistant; there is no compare feature in the catalogue.

## Content fundamentals

- **Voice:** plain, specific, second person. "The Pixel 9a has the bigger battery: 5,100 mAh against 4,005 mAh."
- **Casing:** sentence case everywhere, including buttons ("Show 428 phones") and spec groups ("Main camera"). Labels in `label` are uppercased by style, never typed in caps.
- **Names:** brand above, model below, the model without the brand: "Motorola" / "Edge 60 Fusion".
- **Numbers:** always with units and a space: `5,200 mAh`, `68 W`, `120 Hz`, `177.5 g`; inches as `6.67"`. Ranges with an en dash: `8–12 GB RAM`. Thousands with a comma: `5,200 mAh`, `€1,099`.
- **Dates:** "Released 9 April 2025" (in the table, where space is short: "9 Apr 2025") from `launch.status.released`. With no release date, "Announced 21 October 2026" from the announcement; never call an announcement a release. Month and year when the day is missing; "Date not listed" when there is neither.
- **Prices:** euros only. A phone's price is the lowest price on idealo.it for it (the cheapest of its idealo products, on the day the prices were collected), in whole units: `€279`. Call it "the lowest price on idealo.it" or "from €279", never "approximate", MSRP or "the price". The datasheet says once, under the price, where it comes from, the day and the offers ("Lowest price on idealo.it, 23 Nov 2026 · 8 offers"); no qualifier on each card. A phone with no idealo offer is not in the catalogue, so every phone has a price. The datasheet has no "Price" row of its own (Misc): GSMArena's price is a different figure, from another date and source, and two prices on one page would contradict each other. Never another currency.
- **Status:** only when not available: "Coming soon", "Discontinued", "Cancelled", as a `warn` badge.
- **The assistant** asks one question at a time, at most three before it suggests phones. Each suggestion carries a one-line, checkable reason built from data ("6.3", 186 g, 5,100 mAh"). No superlatives it can't back with the catalogue, no emoji.
- **Empty states** say what happened and what to do, with real counts: "No phones match. Reset the price to see <n> phones."

## Color

- Pages on `surface`; cards, the spec table, fields, the chat header and assistant messages on `surface-raised`; table group headers and the user's chat bubbles on `surface-sunken`.
- Phone pictures always sit on `photo-ground`: white in light theme to match the dataset's JPEGs; in dark theme #ebebeb with the picture dimmed to match, so it doesn't glare.
- Text in `ink`; secondary text, spec labels and icons in `ink-muted`. Both read on all surfaces in both themes.
- `pine` is the only action color: primary buttons (label `on-pine`), checked checkboxes, switches that are on, the selected segment, the slider range and in-range histogram bars, the current page, links, the focus ring. One primary button per view.
- `volt` belongs to the assistant: the launcher and its avatar. Always a fill with `on-volt` content and a 1px `on-volt` outline, so its edge reads on light surfaces.
- `warn` for status caveats, `danger` for errors, always with words, on their `-soft` grounds.
- Dark theme mirrors light token for token: `data-theme="dark"` on `<html>`, following `prefers-color-scheme` by default.

## Type

- One family, sans serif only: Instrument Sans (`--font-sans`) from Google Fonts at 400, 500, 600. No serif or monospace anywhere.
- `display`: the phone's name on the datasheet. `title`: screen titles, the chat greeting. `heading`: phone names on cards. `body`: chat and UI text. `body-sm`: card spec lines, metadata, counts. `label`: group headers, badges.
- Every number with `font-variant-numeric: tabular-nums` (`spec`, `spec-lg`) so values line up.

## Layout

- **Phones (below `bp-laptop`, 960px):** side gutter `space-4`. Catalogue: search on top; a row with the "Filters" button (showing the active count, "Filters · 3") and Sort; a row with the result count and the Grid · Table switch; `ActiveFilters`; one column of cards or the table, pagination as "Page 3 of 90" with previous and next. Datasheet: picture and name stacked above the table, section chips sticky on top. Chat: full screen. Pages keep 88px of bottom padding for the launcher.
- **Laptops (960px and up):** gutter `space-6`, content max 1200px. Catalogue: search and sort in a top bar, the `FilterPanel` in a 280px sticky left rail, a grid of cards (`.pf-grid`, `card-min` 340px: two to three columns), numbered pagination. Datasheet: picture, name and price in a sticky 280px column on the left, the table on the right. Chat: docked right at `chat-panel` (400px), full height; the page takes `.pf-with-chat` so the grid reflows, and the filter rail folds into a "Filters" button that opens the `FilterPanel` as a 320px drawer from the left.
- Cards and panels `radius-lg`; buttons, fields, segmented controls, bubbles and picture plates `radius-md`; chips, switches, slider thumbs, the launcher and the avatar `radius-pill`; badges and checkboxes `radius-sm`.
- Flat: `shadow-card` at rest, `shadow-sheet` for what floats (chat panel, launcher, filter sheet). Hairlines (`line`) separate; `line-strong` outlines controls.

## Catalogue filters

Filters are structured controls, never chips. Each spec gets the control that fits its data:

- **Ranges** (`RangeSlider`, with the catalogue's distribution drawn above): price €0–€1,500+, battery 2,000–10,000+ mAh, screen 4–7.5", weight "at most" (one thumb), all on **non-linear scales** whose stops follow the data, so the crowded middle gets the room and the long tail is compressed; announced 2023–2026 is linear. A thumb at either end means no limit.
- **Lists** (`CheckboxList`, counts): brand, every one in the catalogue (searchable); chipset maker (Qualcomm, MediaTek, Unisoc, Google Tensor, Samsung Exynos, Apple Silicon, Huawei Kirin), named as a buyer knows it, not as the datasheet's vendor field has it.
- **Thresholds** (`SegmentedControl`, "at least"): RAM, storage, refresh rate, wired charging (30 / 45 / 65 / 100 W).
- **Yes/don't care** (`Switch`): 5G, NFC, eSIM, wireless charging, 3.5 mm jack, memory card slot, IP68 or better, OLED display (any OLED panel: AMOLED, Super AMOLED, LTPO...).

They live in `FilterSection`s in a fixed order: Price, Brand, Announced, Size and display, Battery (capacity, wired charging at least 30 / 45 / 65 / 100 W, wireless charging), Memory, Chipset (the maker: Qualcomm, MediaTek, Unisoc…), Features (5G, NFC, eSIM, headphone jack, card slot, IP68 or better, OLED display). Each section header shows what is set ("€200–€400"), so collapsed sections hide nothing. Every count and histogram is computed from the dataset and reflects the other filters in force. Sort: Newest, Price low to high, Price high to low (the table's column headers sort by any other spec); phones without the sorted value go last. Search matches brand and model name.

## Keyboard and focus

- Everything works with a keyboard; focus is always visible (2px `focus` ring, offset 2px, keyboard only).
- **Overlays** follow one rule set: on open, focus moves inside (to the first control, or the composer in the chat); Esc closes; on close, focus returns to what opened it.
- **Modal overlays** (the `FilterSheet`, the chat on phones, the filters drawer on laptop while the chat is open) dim the page, keep Tab inside, and stop the page behind from scrolling.
- **The chat on laptop** is a side panel, not modal: Tab moves freely between catalogue and chat; Esc closes it.
- Sliders move with arrows (one step) and Page Up/Down (ten); segmented controls and choices with arrows; sections open with Enter or Space.
- Screen readers: new chat messages are announced (`role="log"`); sorting announces through `aria-sort`; every control has a visible or accessible label.

## States and motion

- Hover (laptop): cards and table rows lift (border to `line-strong`, row to `surface-sunken`); secondary controls fill `surface-sunken`; primary at 90% opacity.
- Loading: `PhoneCard loading` keeps the card's size, with `surface-sunken` blocks, no shimmer.
- Nothing matches: `EmptyState`, naming the filter to remove and the real count it would bring back.
- Datasheet loading, not found or failed: see `DatasheetStates`. First chat open: `ChatWelcome`.
- Motion: 150ms ease-out for hovers, switches and sections, 240ms for the chat panel and filter sheet. With `prefers-reduced-motion`, fade only. The assistant's typing indicator is three `ink-muted` dots.

## Imagery

- One picture per phone, `picture.file`: a 160×212 px JPEG on white. Show it centred on `photo-ground`, `object-fit: contain`, never cropped and never above its natural size (it blurs). No gallery.
- No picture: the plate shows the brand name. No lifestyle photography, illustrations or gradients.

## Iconography

- Lucide-style outline icons, 1.75px stroke, in `currentColor`, 18–20px in controls. No icon set came with the brief; this is a recommendation, not a brand asset.
- Specs are labelled with words, not icons: cards, tables and the datasheet all use label–value rows or columns. Icons appear only on controls (search, close, sort, send, back).
- The assistant is a `volt` disc with a phone outline, never a sparkle or a robot.

## Components

`Button`, `Badge`, `SearchField`, `Select`, `Chip`, `RangeSlider`, `CheckboxList`, `Switch`, `SegmentedControl`, `FilterSection` (with `FilterField` to name each control inside), `FilterPanel`, `ActiveFilters`, `FilterSheet`, `PhoneCard`, `PhoneTable`, `Pagination`, `EmptyState`, `Datasheet`, `PriceVersions`, `SpecMeter`, `NetworkCombos`, `ChatLauncher`, `ChatPanel`, `ChatWelcome`, `ChatMessage`, `ChatQuestion`, `CompareTable`, `VersionsCard`, `BarChart`, `ChatComposer`, all under `window.PhoneFinder` (React 18), each with guidelines and a live preview. `CatalogueScreen`, `CatalogueChat` (laptop, chat open), `CataloguePhone`, `CataloguePhoneTable` and `DatasheetStates` show them together.
