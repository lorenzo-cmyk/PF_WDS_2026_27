# Laptop-Finder's Next.js server. Build context: Laptops/Laptop-Finder/ (see compose.yaml).
FROM node:24-slim

# The scripts find shared/ and the .env relative to src/frontend.
WORKDIR /app/src/frontend

COPY src/frontend/package.json src/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY src/frontend/ ./
COPY src/shared/ /app/src/shared/

# The proxy's target (the API) is fixed at build time: BACKEND_URL, the backend's name on the compose network.
ARG BACKEND_URL
ENV BACKEND_URL=$BACKEND_URL NEXT_TELEMETRY_DISABLED=1
RUN npm run build && npm prune --omit=dev

# Set here, this wins over the .env mounted on /app/.env.
ENV LAPTOP_FINDER_PORT=8080
EXPOSE 8080
USER node
CMD ["npm", "start"]
