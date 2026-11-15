"""
Offline parsers of the saved pages in data/ (see README.md): typed JSON Lines in
data/parsed/, every document validated with Pydantic and the JSON Schemas in schema/.

    listings.py       brand pages -> brands, pages, devices   (models: listing_models.py)
    datasheets.py     spec pages  -> datasheets               (models: datasheet_models.py,
                      one parser per row in datasheet_fields.py)
    schemas.py        schema/ from the models
    base_models.py    shared base model and field types
    text.py           shared text helpers
"""
