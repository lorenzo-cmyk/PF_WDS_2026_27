# Laptop-Finder's API. Build context: Laptops/Laptop-Finder/ (see compose.yaml).
FROM ghcr.io/astral-sh/uv:python3.15-trixie-slim

# The repository's layout, so the app's defaults hold: its .env and its data sit where the app looks for them,
# mounted by compose.
WORKDIR /Laptops/Laptop-Finder/src/backend
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# Dependencies first (cached until pyproject.toml or uv.lock change), then the code.
COPY src/backend/pyproject.toml src/backend/uv.lock src/backend/.python-version ./
RUN uv sync --frozen --no-default-groups --group api --no-install-project
COPY src/backend/ ./
COPY src/shared/ /Laptops/Laptop-Finder/src/shared/
RUN uv sync --frozen --no-default-groups --group api

# The one container setting: listen on every interface (the app's default is the loopback, out of the frontend's
# reach); it wins over the empty LAPTOP_FINDER_API_HOST of the .env.
ENV LAPTOP_FINDER_API_HOST=0.0.0.0
EXPOSE 8085
CMD ["/Laptops/Laptop-Finder/src/backend/.venv/bin/laptopfinder-api"]
