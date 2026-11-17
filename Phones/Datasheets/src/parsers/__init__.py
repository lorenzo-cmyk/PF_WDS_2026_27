"""
Offline parsers of the saved pages in data/ (see README.md): typed JSON Lines in
data/parsed/, every document validated with Pydantic and the JSON Schemas in schema/.
Run them as modules, in this order:

    listings.py       brand pages -> brands, pages, devices   (models: listing_models.py)
    datasheets.py     spec pages  -> datasheets               (models: datasheet_models.py)
    combos.py         the CA / EN-DC combos list -> combos    (models: combo_models.py)
    schemas.py        schema/ from the models of the three above

The datasheet parser has one function per spec-table row, split by topic:

    datasheet_fields.py   network, launch, body, display, platform, memory, sound, comms, features
    field_camera.py       camera modules and video
    field_misc.py         battery, misc, our tests, EU label
    field_helpers.py      splitting that respects parentheses, items, scopes, dates, page links

Shared by the models and parsers:

    base_models.py    the base model and field types
    text.py           text helpers
"""
