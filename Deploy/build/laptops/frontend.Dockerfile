# Laptop-Finder's Next.js server. Build context: Laptops/Laptop-Finder/ (see compose.yaml).
FROM node:24-slim

# The repository's layout: the scripts find shared/ and the .env relative to src/frontend.
WORKDIR /Laptops/Laptop-Finder/src/frontend

COPY src/frontend/package.json src/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY src/frontend/ ./
COPY src/shared/ /Laptops/Laptop-Finder/src/shared/

# The proxy's target (the API) is fixed at build time: BACKEND_URL, the backend's name on the compose network.
ARG BACKEND_URL
ENV BACKEND_URL=$BACKEND_URL NEXT_TELEMETRY_DISABLED=1
RUN npm run build && npm prune --omit=dev

EXPOSE 8080
USER node
CMD ["npm", "start"]
