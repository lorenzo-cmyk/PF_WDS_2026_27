# TODO — Prices

What is known to be missing or unchecked, as of the 2026-11-20 snapshot (2,958 products matched,
476 not, 0 ambiguous). Nothing here blocks using `matches.csv`.

## Matching: gaps in the data

- **Datasheets is behind GSMArena.** Its newest phone is id 15087; vivo Y21e (2026), id 15090,
  is not in it. The 5 idealo products (212302147, 212302175, 212302229, 212302205, 212302076)
  are unmatched for that reason only: refresh `../Datasheets/data/parsed/`, then
  `uv run python -m src.matching`; they should match by themselves. Do not add a `none`
  override for them (it would keep them from matching after the refresh).
- **After every Datasheets refresh, look at the `none` overrides again.** An override always
  wins, so a phone GSMArena adds later stays unmatched while its products are `none` in
  `overrides.tsv`. Two such overrides were wrong already (Doogee Blade 20 and nubia Flip 2:
  GSMArena has them as "Blade20" and "Flip2"); check that the algorithm, run without them,
  still finds nothing. The overrides concerned: BV4800 and BV4800 SE, BV5300 Plus, Doogee
  Blade10 Power, ZTE Blade A35e, Samsung Gusto 3, Emporia FLIP LTE, OPPO A60 5G, OPPO A6k 4G,
  TCL K70 5G, Oukitel WP53 Pro.

## Matching: decided by hand, to confirm

- **Moto G57** (208876727, 208876856, 210283988, 208876886, 208876885) stays on the Moto G57
  Power 5G: idealo shows 7,000 mAh and a 12 GB version, which only the Power has, but the name
  has no "Power". If Motorola Italy sells it as "G57", it is the plain G57 (id 14284, 5,200 mAh).
- **Idealo specs known to be wrong** (the name decided those matches, not the facts): Vivo Y28
  (the specs of the 2014 phone), Nothing Phone (4a) (Snapdragon 7 Gen 4, GSMArena says 7s Gen 4),
  Redmi Note 14 Pro 5G (the 4G's 5,500 mAh, the Global has 5,110).

## Checks not made

- **Python 3.10** is the floor (`requires-python`, black, pylint all say so, and every file parses
  as 3.10) but the suite has only run on 3.15 and 3.14 was not reachable offline. Run
  `uv run --python 3.10 pytest` once with a network.
- **Windows** is not in `uv.lock` (`environments` is Linux and macOS: it keeps the lock under 1000
  lines). Add `sys_platform == 'win32'` to `[tool.uv] environments` if it is ever needed.
- **`src/scraper/browser.py`** (the largest module) is outside the coverage figure: it needs a real
  Chrome. It is exercised only by running `fetch`.
- **The 420 products of brands GSMArena does not have** (Doro, Bea-Fon, Gigaset, AGM, SPC, ...)
  were only checked by brand, not one by one.

## Known limits of the source

- About a fifth of the idealo tiles have no link (a POST form); their `idealo_url` in
  `matches.csv` is empty. A product page can still be reached by its id.
- idealo's "Smartphone 4G"/"5G" category is wrong for many phones: it is used only when the
  product's name says 4G or 5G.
