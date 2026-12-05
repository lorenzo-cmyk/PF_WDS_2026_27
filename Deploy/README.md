# Deploy

Phone Finder and Laptop Finder in containers, behind one Caddy that gives HTTPS and a login:

```
browser ── HTTPS ──► Caddy ─┬─► portal             <DOMAIN>           login, the two-choice page
                            ├─► phones-frontend    phones.<DOMAIN>    ──► phones-backend
                            └─► laptops-frontend   laptops.<DOMAIN>   ──► laptops-backend
```

Caddy asks the portal about the login cookie before it lets a request through to an app. Only Caddy is exposed;
each web app reaches only its own API, which goes out to the internet only to call the model.

## Setup

You touch only `config/` and `data/`.

1. **Settings.** In `config/`, copy each `*.env.example` to `*.env` (same name, without `.example`) and fill it in:

   | File          | Read by                         | What to fill in                                                                                                 |
   | ------------- | ------------------------------- | --------------------------------------------------------------------------------------------------------------- |
   | `proxy.env`   | Caddy, the portal               | the domain, the user and the hash of their password                                                             |
   | `phones.env`  | Phone Finder (API and web app)  | the assistant's provider, model and key; it is the app's own `.env` (the example is a link to the repository's) |
   | `laptops.env` | Laptop Finder (API and web app) | the same, for Laptop Finder                                                                                     |

   In `phones.env` and `laptops.env` leave the ports as they are (8080, 8085): the compose file and the Caddyfile
   point at them.

2. **Datasets.** Copy the finished datasets (the storage's `Final/` prefix) into `data/`, one folder per half.
   `sync` makes each folder the same as the storage's, old files removed (a superseded price snapshot, say);
   `--exclude .gitkeep` keeps the empty folders' placeholders:

   ```
   rclone sync <remote>:<bucket>/Final/Phones  data/Phones  --exclude .gitkeep
   rclone sync <remote>:<bucket>/Final/Laptops data/Laptops --exclude .gitkeep
   ```

   | Folder          | What the apps read                                                                                                                                                        |
   | --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
   | `data/Phones/`  | `Datasheets/data/parsed/{datasheets,combos}.jsonl` and `images/`; `Prices/data/parsed/<date>/` and `Prices/data/extra/amazon/parsed/` (`products.jsonl`, `matches.jsonl`) |
   | `data/Laptops/` | `Laptop-Finder/data/laptops.jsonl` and `images/`                                                                                                                          |

   The paths inside are the repository's, so the same folders work for development too. The storage's other
   prefixes (`Intermediate/`, `Evaluation/`) are not needed here.

3. **Start.** Point `<DOMAIN>`, `phones.<DOMAIN>` and `laptops.<DOMAIN>` at the machine, open ports 80 and 443
   (443 on UDP too, for HTTP/3), then

   ```
   docker compose up -d --build
   ```

   Caddy gets the certificates by itself. To try it on one machine: `DOMAIN=finders.localhost` and
   `CADDY_GLOBAL=local_certs` in `proxy.env` (Chrome resolves `*.localhost` to the machine; trust Caddy's local
   certificate when asked).

## Running it

- **New data:** sync `data/` as above and `docker compose restart phones-backend` (or `laptops-backend`):
  the APIs read the datasets once, at start.
- **New settings:** `docker compose up -d --force-recreate <services>`, the ones that read the file you changed (see
  Setup): the apps read their `.env` once, at start, and a recreated container is sure to see the new file.
- **New code:** `docker compose up -d --build`.
- **Logs:** `docker compose logs -f <service>`; they rotate at 10 MB, three files per container.

Every container runs on a read-only filesystem without Linux capabilities, and restarts by itself. All but Caddy run
as unprivileged users; Caddy stays root inside its container, with only the right to bind ports 80 and 443.

## What is where

- `compose.yaml`: the services, their networks and mounts.
- `config/`, `data/`: yours (see Setup); their contents are never committed, only the examples and the empty folders.
- `build/`: the images (one Dockerfile for both APIs, one for both web apps, the portal) and the Caddyfile. The
  images keep the repository's layout, so each app finds its `.env` and its data where it does outside a container.
  The portal (`build/portal/`) is a uv project like the APIs: `uv run pytest`, `uv run black .` and
  `uv run pylint portal tests` there.
