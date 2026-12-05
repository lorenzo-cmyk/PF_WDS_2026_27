# syntax=docker/dockerfile:1
# A finder's API, Phone Finder's or Laptop Finder's: one Dockerfile for both, the app chosen by the build arguments
# (compose.yaml sets them). Build context: the app's folder (Phones/Phone-Finder or Laptops/Laptop-Finder).
#
# The image keeps the repository's layout (APP_DIR), so the app finds its .env and its data where it does outside a
# container; compose mounts them there.

ARG PYTHON_VERSION=3.15.2
ARG UV_VERSION=0.13.13

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# --- build: the virtual environment (web API dependencies only), next to the code it runs
FROM python:${PYTHON_VERSION}-slim-trixie AS build
ARG APP_DIR
ARG APP_COMMAND
# The build arguments have no defaults: without one the image would build, and break at run time.
RUN : "${APP_DIR:?build argument missing}" "${APP_COMMAND:?build argument missing}"
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR ${APP_DIR}/src/backend
# Dependencies first: cached until pyproject.toml or uv.lock change. --locked stops the build when uv.lock no
# longer matches pyproject.toml.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=src/backend/pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=src/backend/uv.lock,target=uv.lock \
    uv sync --locked --no-default-groups --group api --no-install-project
COPY src/backend/ ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --group api \
    && ln -s "${APP_DIR}/src/backend/.venv/bin/${APP_COMMAND}" /usr/local/bin/finder-api

# --- runtime: Python, the code and its environment; no uv, no build tools, not root
FROM python:${PYTHON_VERSION}-slim-trixie
ARG APP_NAME
ARG APP_DIR
ARG APP_PREFIX
LABEL org.opencontainers.image.title="${APP_NAME} API" \
      org.opencontainers.image.description="${APP_NAME}'s catalogue, datasheets and assistant (FastAPI)"
RUN : "${APP_NAME:?build argument missing}" "${APP_PREFIX:?build argument missing}" \
    && groupadd --gid 10001 finder \
    && useradd --uid 10001 --gid finder --no-create-home --shell /usr/sbin/nologin finder
COPY --from=build ${APP_DIR}/src/backend ${APP_DIR}/src/backend
COPY --from=build /usr/local/bin/finder-api /usr/local/bin/finder-api
COPY src/shared/ ${APP_DIR}/src/shared/
WORKDIR ${APP_DIR}/src/backend
# The one container setting: listen on every interface (the app's default is the loopback, out of the frontend's
# reach). It wins over the empty <PREFIX>_API_HOST of the app's .env.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 ${APP_PREFIX}_API_HOST=0.0.0.0
USER 10001:10001
EXPOSE 8085
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8085/api/health', timeout=3)"]
CMD ["finder-api"]
