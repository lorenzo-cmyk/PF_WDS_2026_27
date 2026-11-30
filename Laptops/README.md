# notebookcheck-datasheets

The laptop counterpart of `gsmarena-datasheets`: datasheets and prices of notebooks, kept as
reproducible snapshots of the sources, parsed offline into validated JSON Lines.

| Subproject | What |
|---|---|
| [`Datasheets/`](Datasheets/README.md) | notebookcheck.net: raw snapshot of its pages with SOCKS5 proxy support and a Wayback Machine fallback, a proxy checker. The Notebook Library index and each notebook's page (specifications, reviews, scores), parsed into typed JSON Lines, and a command that downloads the pages of the notebooks the matching names |
| [`Prices/`](Prices/README.md) | idealo.it notebook catalogue (<https://www.idealo.it/cat/3751/notebook.html>): raw HTML snapshot, parsers to typed JSON Lines, and the matching of its products to Notebookcheck's library, which says which Notebookcheck pages to download |
| [`Evaluation/`](Evaluation/README.md) | Does Laptop Finder's harness lead a person to the right laptop, compared with the same LLM without it? Simulated users, hand-written oracles, three arms (the assistant, a plain LLM with the curated knowledge, a plain LLM), paired comparison |

`Prices/` reuses the scraper and parsers of the smartphone project's `Prices/` (same site, same
page markup); what differs is the category, the product description (a labelled list of notebook
specs) and the sponsored tile some listings carry.
