"""Starts the API with the settings of the .env, no flags: `uv run laptopfinder-api`.

It listens on [::1]:8085 (127.0.0.1:8085 on a machine without IPv6), where the Next.js server reaches it;
LAPTOP_FINDER_API_HOST and LAPTOP_FINDER_API_PORT change that. One process: the conversations live in its memory.
"""

import socket
import sys

import uvicorn

from laptopfinder import config

DEFAULT_PORT = 8085  # above 1024: no root needed


def default_host() -> str:
    """The IPv6 loopback, where the frontend is the one client (the backend is not meant to be public);
    the IPv4 loopback on a machine that has no IPv6."""
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind(("::1", 0))
        return "::1"
    except OSError:
        return "127.0.0.1"


def main() -> None:
    host = config.env("LAPTOP_FINDER_API_HOST") or default_host()
    raw = config.env("LAPTOP_FINDER_API_PORT", str(DEFAULT_PORT))
    if not raw.isdigit() or not 0 < int(raw) < 65536:
        sys.exit(f"Laptop Finder: LAPTOP_FINDER_API_PORT={raw!r} is not a port number (1-65535).")
    port = int(raw)
    uvicorn.run("app.main:app", host=host, port=port)


if __name__ == "__main__":
    main()
