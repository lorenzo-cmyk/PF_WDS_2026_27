# Datasets

The finished datasets the apps serve, one folder per half, mounted read-only in that half's backend where the app
looks for them by default; never committed (only the empty folders are). Fill them from the storage's `Final/` prefix, e.g.
`rclone copy <remote>:<bucket>/Final/Phones data/Phones` and the same for `Laptops`. The scrapers' intermediate files
and the Evaluation runs live under their own prefixes there (`Intermediate/`, `Evaluation/`): production needs neither.

| Folder     | What the apps read                                                                                                                                                                     |
| ---------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Phones/`  | `Datasheets/data/parsed/{datasheets,combos}.jsonl`, `Datasheets/data/images/`, `Prices/data/parsed/<date>/` and `Prices/data/extra/amazon/parsed/` (`products.jsonl`, `matches.jsonl`) |
| `Laptops/` | `Laptop-Finder/data/laptops.jsonl` and `Laptop-Finder/data/images/`                                                                                                                    |

The paths inside each folder are the repository's: `Final/Phones` copied into the repository's `Phones/` is a working
dataset for development too.
