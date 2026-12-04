import type { NextConfig } from "next";

// The settings live in Laptop-Finder/.env (also read by the backend); `npm run dev`, `build` and `start` load it
// through scripts/run.mjs, this covers anything else that loads the config. Variables already set win.
try {
  process.loadEnvFile(new URL("../../.env", import.meta.url));
} catch {
  /* no .env: the defaults apply */
}

// The FastAPI backend. Everything the browser asks for (the catalogue, datasheets, pictures and the chat
// stream) goes through these rewrites, on the page's own origin: the backend is not exposed.
// localhost: the backend is on ::1 or on 127.0.0.1, and Node tries both addresses.
const BACKEND = process.env.BACKEND_URL || `http://localhost:${process.env.LAPTOP_FINDER_API_PORT || 8085}`;

// A chat turn may take LAPTOP_FINDER_TURN_TIMEOUT seconds (backend, default 90): the proxy waits longer than that, or it
// would cut a turn the backend still allows. A malformed value falls back to the default.
const turnSeconds = Number(process.env.LAPTOP_FINDER_TURN_TIMEOUT);
const TURN_TIMEOUT_S = Number.isFinite(turnSeconds) && turnSeconds > 0 ? turnSeconds : 90;
const PROXY_MARGIN_S = 30;

const config: NextConfig = {
  // Don't write an AGENTS.md into the project on `next dev`.
  agentRules: false,
  // The proxy drops a request after this long (Next's default: 30 s). A chat turn may wait longer for the model's
  // first token; the backend allows a turn TURN_TIMEOUT_S and sends a keep-alive every 10 s, so this stays above it.
  experimental: { proxyTimeout: (TURN_TIMEOUT_S + PROXY_MARGIN_S) * 1000 },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${BACKEND}/api/:path*` },
      { source: "/images/:path*", destination: `${BACKEND}/images/:path*` },
    ];
  },
};

export default config;
