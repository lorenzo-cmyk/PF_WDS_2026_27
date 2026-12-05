# Laptop-Finder's API. Build context: Laptops/Laptop-Finder/ (see compose.yaml).
FROM ghcr.io/astral-sh/uv:python3.15-trixie-slim

# The code finds the project root three folders above config.py, so the layout stays /app/src/backend.
WORKDIR /app/src/backend
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# Dependencies first (cached until pyproject.toml or uv.lock change), then the code.
COPY src/backend/pyproject.toml src/backend/uv.lock src/backend/.python-version ./
RUN uv sync --frozen --no-default-groups --group api --no-install-project
COPY src/backend/ ./
COPY src/shared/ /app/src/shared/
RUN uv sync --frozen --no-default-groups --group api

# Listens on every interface of the container: the compose network is its only client. The laptops' storage folder
# is mounted on /data as it is. Set here, these win over the .env mounted on /app/.env.
ENV LAPTOP_FINDER_API_HOST=0.0.0.0 LAPTOP_FINDER_API_PORT=8085 \
    LAPTOP_FINDER_DATA_DIR=/data/Laptop-Finder/data
EXPOSE 8085
CMD ["/app/src/backend/.venv/bin/laptopfinder-api"]
