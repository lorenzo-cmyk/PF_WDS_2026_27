# Datasets

A copy of the datasets' storage, folder for folder; mounted read-only, never committed (only the empty folders
are). Copy the whole storage here (e.g. `rclone copy <remote>:<bucket> data`): each half's folder is mounted on
`/data` in all of that half's containers.

| Folder                      | Mounted in  | What the apps read                                                                                 |
| --------------------------- | ----------- | -------------------------------------------------------------------------------------------------- |
| `gsmarena-datasheets/`      | `phones-*`  | `Datasheets/data` (`parsed/`, `images/`), `Prices/data` (`parsed/<date>/`, `extra/amazon/parsed/`) |
| `notebookcheck-datasheets/` | `laptops-*` | `Laptop-Finder/data` (`laptops.jsonl`, `images/`)                                                  |

The rest (Evaluation runs, scraper snapshots, the laptops' build inputs) comes along with the copy and is not read.
