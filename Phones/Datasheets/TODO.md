# Parser TODO

Found while building Phone Finder (`../Phone-Finder`), which shows
`data/parsed/*.jsonl` as they are. Each item below is visible in the app. Checked on the parsed data of
2026-11-15.

## src/parsers/combos.py: one phone matched by two rows

`gsmarena_slug` should be unique among rows with `capabilities`. Three catalogue phones get two rows,
from a variant name in the source sheet matching the same GSMArena page:

| gsmarena_slug | source models |
| --- | --- |
| `nothing_phone_(3a)_pro-13649` | "Nothing Phone(3a) Pro", "Nothing Phone(3a) Pro(未上市)" |
| `asus_rog_phone_9_pro-13469` | "ROG Phone 9 Pro Edition", "ROG Phone 9 Pro" |
| `sony_xperia_1_v-12263` | "Xperia 1 V", "Xperia 1 V XQ-DQ72" |

Decide per case: merge the capabilities (union of combos, max of the lower bounds), keep the
non-variant row, or match the variant to nothing. Then fail validation on duplicate slugs. The app
currently takes the first row.

## src/parsers/datasheet_fields.py: trailing commas left in list items

A comma is left at the end of an item when the cell's comma-split runs into a line break or a footnote:

- `main_camera.modules[].other`: `"dual pixel PDAF,"` (google_pixel_10_pro_xl_5g-13988, google_pixel_9_pro_xl-13217)
- `battery.charging[].other`: `"100% in 46 min,"` (oppo_reno12-13133, oppo_reno12_pro-13132, xiaomi_poco_f8_pro_5g-14303); "100% in 46 min" is also a time, so it belongs in `times`
- `misc.colors`: `"Black,"` (oukitel_wp36-12894)

Strip separators from items and drop empty ones, then rerun the parse.

## src/parsers/datasheet_fields.py: dimensions with the inch conversion on its own line

`nokia_6310_(2024)-12926`: the inch conversion and the volume were read as a second dimensions entry:

```json
[{"height_mm": 135.5, "width_mm": 56, "thickness_mm": [14.1]},
 {"height_mm": 5.33, "width_mm": 2.2, "thickness_mm": [0.56], "notes": [", 44.8 cc ("]},
 {"notes": ["in)"]}]
```

Expected: one entry, 135.5 x 56 x 14.1 mm, with the volume (44.8 cc) as a note or a field. The inch
figures should be checked and dropped as elsewhere.
