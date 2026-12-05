# syntax=docker/dockerfile:1
# The portal: the login, the landing page with the two apps, and the check Caddy asks before it proxies them
# (forward_auth). A uv project, built like the finders' APIs. Build context: this folder.
#
# The look is the finders' design system, taken from the repository at build time (compose.yaml's
# `additional_contexts: design`): the same tokens and component stylesheet the apps are built from, so a change
# there reaches the portal too. Instrument Sans comes from Fontsource, self-hosted like the apps' next/font.

ARG PYTHON_VERSION=3.15.2
ARG UV_VERSION=0.13.13
ARG NODE_VERSION=24.23.0
ARG FONTSOURCE_VERSION=5.2.8

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# --- assets: the design system's tokens.css and components.css, and the three weights of the font
FROM node:${NODE_VERSION}-slim AS assets
ARG FONTSOURCE_VERSION
WORKDIR /design/frontend
COPY --from=design frontend/design design
COPY --from=design frontend/scripts/gen-tokens.mjs scripts/gen-tokens.mjs
COPY --from=design shared/scales.json ../shared/scales.json
RUN mkdir -p app/styles lib && node scripts/gen-tokens.mjs \
    && mkdir /static && cp app/styles/tokens.css app/styles/components.css /static/
WORKDIR /fonts
RUN npm pack --silent "@fontsource/instrument-sans@${FONTSOURCE_VERSION}" \
    && tar xzf fontsource-instrument-sans-*.tgz --strip-components=2 -C /static \
       package/files/instrument-sans-latin-400-normal.woff2 \
       package/files/instrument-sans-latin-500-normal.woff2 \
       package/files/instrument-sans-latin-600-normal.woff2

# --- build: the virtual environment, next to the code it runs
FROM python:${PYTHON_VERSION}-slim-trixie AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /portal
# Dependencies first: cached until pyproject.toml or uv.lock change. --locked stops the build when uv.lock no
# longer matches pyproject.toml.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --locked --no-dev --no-install-project
COPY . ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# --- runtime: Python, the code and its environment; no uv, no Node, not root
FROM python:${PYTHON_VERSION}-slim-trixie
LABEL org.opencontainers.image.title="Finders portal" \
      org.opencontainers.image.description="Login and landing page for Phone Finder and Laptop Finder"
RUN groupadd --gid 10001 portal \
    && useradd --uid 10001 --gid portal --no-create-home --shell /usr/sbin/nologin portal
COPY --from=build /portal /portal
COPY --from=assets /static/ /portal/portal/static/
WORKDIR /portal
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/portal/.venv/bin:${PATH}"
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"]
CMD ["portal"]
