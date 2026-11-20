"""Starts the API with the settings of the .env, no flags: `uv run phonefinder-api`.

It listens on 127.0.0.1:8077, where the Next.js server reaches it (PHONE_FINDER_API_HOST and
PHONE_FINDER_API_PORT change that). One process: the conversations live in its memory.
"""

import uvicorn

from phonefinder import config

DEFAULT_HOST = "127.0.0.1"  # the frontend is the only client: the backend is not meant to be public
DEFAULT_PORT = 8077  # above 1024: no root needed


def main() -> None:
    host = config.env("PHONE_FINDER_API_HOST", DEFAULT_HOST)
    port = int(config.env("PHONE_FINDER_API_PORT", str(DEFAULT_PORT)))
    uvicorn.run("app.main:app", host=host, port=port)


if __name__ == "__main__":
    main()
