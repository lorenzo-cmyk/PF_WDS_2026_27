# syntax=docker/dockerfile:1
# A finder's Next.js server, Phone Finder's or Laptop Finder's: one Dockerfile for both, the app chosen by the build
# arguments (compose.yaml sets them). Build context: the app's folder (Phones/Phone-Finder or Laptops/Laptop-Finder).
#
# The image keeps the repository's layout (APP_DIR): the app's scripts find shared/ and the .env relative to
# src/frontend, and compose mounts the .env there.

ARG NODE_VERSION=24.23.0

# --- build: dependencies, the production build, then only the runtime dependencies
FROM node:${NODE_VERSION}-slim AS build
ARG APP_DIR
# The proxy's target, the API: Next.js fixes it at build time (the backend's name on the compose network).
ARG BACKEND_URL
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR ${APP_DIR}/src/frontend
# Dependencies first: cached until package.json or package-lock.json change.
COPY src/frontend/package.json src/frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY src/frontend/ ./
COPY src/shared/ ${APP_DIR}/src/shared/
RUN npm run build && npm prune --omit=dev

# --- runtime: Node, the build and its runtime dependencies; not root
FROM node:${NODE_VERSION}-slim
ARG APP_DIR
ARG BACKEND_URL
LABEL org.opencontainers.image.title="Finder web" \
      org.opencontainers.image.description="A finder's web app (Next.js)"
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 BACKEND_URL=${BACKEND_URL}
WORKDIR ${APP_DIR}/src/frontend
COPY --from=build ${APP_DIR}/src/frontend/package.json ${APP_DIR}/src/frontend/next.config.ts ./
COPY --from=build ${APP_DIR}/src/frontend/scripts/run.mjs scripts/run.mjs
COPY --from=build ${APP_DIR}/src/frontend/node_modules node_modules
COPY --from=build ${APP_DIR}/src/frontend/.next .next
USER 1000:1000
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:8080/').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]
# Straight to Node, not through npm: run.mjs passes the stop signal on to Next.js.
CMD ["node", "scripts/run.mjs", "start"]
