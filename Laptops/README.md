# notebookcheck-datasheets

The laptop counterpart of `gsmarena-datasheets`: datasheets and prices of notebooks, kept as
reproducible snapshots of the sources, parsed offline into validated JSON Lines.

| Subproject | What |
|---|---|
| [`Prices/`](Prices/README.md) | idealo.it notebook catalogue (<https://www.idealo.it/cat/3751/notebook.html>): raw HTML snapshot, parsers to typed JSON Lines |

`Prices/` reuses the scraper and parsers of the smartphone project's `Prices/` (same site, same
page markup); what differs is the category, the product description (a labelled list of notebook
specs) and the sponsored tile some listings carry.
