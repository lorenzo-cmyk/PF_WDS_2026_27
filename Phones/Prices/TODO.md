# TODO — Prices

What is known to be missing or unchecked, as of the 2026-11-23 snapshot, the final one (3,428
products: 2,959 matched, 469 not, 0 ambiguous). Nothing here blocks using `matches.csv`.

## Matching: gaps in the data

- **After every Datasheets refresh, look at the `none` overrides again.** An override always
  wins, so a phone GSMArena adds later stays unmatched while its products are `none` in
  `overrides.tsv`. Two such overrides were wrong already (Doogee Blade 20 and nubia Flip 2:
  GSMArena has them as "Blade20" and "Flip2"); check that the algorithm, run without them,
  still finds nothing. The `none` overrides left are the ones the algorithm needs: OPPO A60 5G,
  TCL K70 5G and Oukitel WP53 Pro (it would match the A60, K70 and WP53, which are other phones)
  and Emporia FLIP LTE (without it the product is ambiguous and goes to `review.tsv`). Rechecked
  on 2026-11-23 after the refresh to GSMArena id 15093: all four are still needed. The same day
  the 17 `none` overrides the algorithm agreed with (BV4800 and BV4800 SE, BV5300 Plus, Doogee
  Blade10 Power, ZTE Blade A35e, Samsung Gusto 3, OPPO A6k 4G) were dropped, so a phone GSMArena
  adds later can match by itself.
- **Datasheets refresh of 2026-11-23** (newest phone id 15093, 5 new phones). Only vivo Y21e
  (2026), id 15090, has idealo products (5); the other four have none. The algorithm does not
  accept the Y21e by itself (idealo says 6,500 mAh, GSMArena 5,200, and the name has no 2026), so
  the 5 products are fixed by override, and so is Realme P4 lite 4G (211720159): the refresh made
  the P4 Lite 5G a close second because idealo gives it the 5G's Dimensity 6300. Those six
  overrides stay right whatever GSMArena adds.
- **One override names a product that left idealo.** 209609879 (a Nothing Phone (4a) variant) is
  not in the final snapshot; the matching prints a note and goes on. It is kept: the product may
  come back, and the other (4a) variants are unaffected.

## Matching: decided by hand

- **Moto G57** (208876727, 208876856, 210283988, 208876886, 208876885) stays on the Moto G57
  Power 5G. Confirmed on 2026-11-23: idealo shows 7,000 mAh and a 12 GB version, which only the
  Power has, so the facts decide it even though the name has no "Power".
- **Matches that rest on the specs, not on the name**, confirmed on 2026-11-23: Samsung Galaxy
  Z Fold8 (14 products) is GSMArena's Z Fold Wide 5G (7.6", 4,800 mAh, 50 MP; the Z Fold8 Ultra
  has 8.0", 5,000 mAh, 200 MP); ZTE Blade V80 Vita (3) is the V80 Design, as the V70 Vita is the
  V70 Design; Apple iPhone Air (13) is GSMArena's iPhone 17 Air and iPhone Duo (9) its iPhone
  Duo Fold. Look at them again if a refresh brings a phone with the idealo name.
- **Idealo specs known to be wrong** (the name decided those matches, not the facts): Vivo Y28
  (the specs of the 2014 phone), Nothing Phone (4a) (Snapdragon 7 Gen 4, GSMArena says 7s Gen 4),
  Redmi Note 14 Pro 5G (the 4G's 5,500 mAh, the Global has 5,110), Vivo Y21e (6,500 mAh, GSMArena
  5,200), Realme P4 lite 4G (the 5G's Dimensity 6300, the 4G has a Unisoc T7250).

## Checks not made

- **Python 3.10** is the floor (`requires-python`, black, pylint all say so, and every file parses
  as 3.10) but the suite has only run on 3.15. Decided on 2026-11-23 that this is not a problem:
  it stays unrun, nothing to do.
- **The 366 products of the 47 idealo brand names GSMArena does not have** (2026-11-23 snapshot:
  Doro, Bea-Fon, Gigaset, AGM, SPC, Hammer, myPhone, ...) are not matched, by decision
  (2026-11-23): those brands make dumbphones, phones for the elderly, or niche and rugged phones
  for business, which are not what Phone-Finder is for. The brand check was made twice, against
  `Datasheets/data/parsed/brands.jsonl` and the live GSMArena brand list. nubia, Redmagic, CMF,
  Telekom and Caterpillar are not in this count: idealo spells them differently, and they match
  under ZTE, Nothing, T-Mobile and Cat.
- **Brands GSMArena has, with no match at all** (Emporia 28 products, Panasonic 14, Thuraya 1)
  were checked one by one on 2026-11-23 (Emporia Smart 6, new in the final snapshot, is the same
  kind of phone and has no GSMArena page either): all correctly unmatched, nothing to do. They are the
  same kind of phone as the 47 brands above (senior phones, DECT-style handsets, a satellite
  phone), and GSMArena has none of these models. Its Emporia are the 2013-era ones, its Panasonic
  are Eluga and older plus only the KX-TU301 and KX-TU311, its Thuraya the One and the SG-2520.

## Known limits of the source

- About a fifth of the idealo tiles have no link (a POST form); their `idealo_url` in
  `matches.csv` is empty. A product page can still be reached by its id.
- idealo's "Smartphone 4G"/"5G" category is wrong for many phones: it is used only when the
  product's name says 4G or 5G.
