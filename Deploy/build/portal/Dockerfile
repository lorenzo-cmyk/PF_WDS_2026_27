# The login and the landing page; also the check Caddy asks before it proxies the apps (forward_auth).
# The look is the finders' design system, taken from the repository at build time (compose.yaml's
# `additional_contexts: design`): the same tokens and component stylesheet the apps are built from, so a change
# there reaches this page too. Instrument Sans comes from Fontsource, self-hosted like the apps' next/font.
FROM node:24-slim AS assets
WORKDIR /w/frontend
COPY --from=design frontend/design design
COPY --from=design frontend/scripts/gen-tokens.mjs scripts/gen-tokens.mjs
COPY --from=design shared/scales.json ../shared/scales.json
RUN mkdir -p app/styles lib && node scripts/gen-tokens.mjs
WORKDIR /fonts
RUN npm pack --silent @fontsource/instrument-sans@5.2.8 && tar xzf fontsource-instrument-sans-*.tgz package/files/instrument-sans-latin-400-normal.woff2 package/files/instrument-sans-latin-500-normal.woff2 package/files/instrument-sans-latin-600-normal.woff2

FROM python:3.13-slim
RUN pip install --no-cache-dir bcrypt==4.3.0
WORKDIR /app
COPY app.py .
COPY --from=assets /w/frontend/app/styles/tokens.css /w/frontend/app/styles/components.css static/
COPY --from=assets /fonts/package/files/*.woff2 static/
USER nobody
EXPOSE 8000
CMD ["python", "-u", "app.py"]
