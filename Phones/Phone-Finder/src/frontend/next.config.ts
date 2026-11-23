import type { NextConfig } from "next";

// The settings live in Phone-Finder/.env (also read by the backend); `npm run build` and `npm start` load it
// through scripts/run.mjs, this covers anything else that loads the config. Variables already set win.
try {
  process.loadEnvFile(new URL("../../.env", import.meta.url));
} catch {
  /* no .env: the defaults apply */
}

// The FastAPI backend. Everything the browser asks for (the catalogue, datasheets, pictures and the chat
// stream) goes through these rewrites, on the page's own origin: the backend is not exposed.
// localhost: the backend is on ::1 or on 127.0.0.1, and Node tries both addresses.
const BACKEND = process.env.BACKEND_URL || `http://localhost:${process.env.PHONE_FINDER_API_PORT || 8085}`;

const config: NextConfig = {
  // Don't write an AGENTS.md into the project on `next dev`.
  agentRules: false,
  // The proxy drops a request after this long without data (Next's default: 30 s). A chat turn may wait longer for
  // the model's first token; the backend allows a turn 90 s and sends a keep-alive every 10 s, so this is a backstop.
  experimental: { proxyTimeout: 120_000 },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${BACKEND}/api/:path*` },
      { source: "/images/:path*", destination: `${BACKEND}/images/:path*` },
    ];
  },
};

export default config;
