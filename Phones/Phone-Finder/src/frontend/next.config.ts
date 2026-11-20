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
// 127.0.0.1, not localhost: the backend listens on IPv4 only, and localhost may resolve to ::1 first.
const BACKEND = process.env.BACKEND_URL || `http://127.0.0.1:${process.env.PHONE_FINDER_API_PORT || 8077}`;

const config: NextConfig = {
  // Don't write an AGENTS.md into the project on `next dev`.
  agentRules: false,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${BACKEND}/api/:path*` },
      { source: "/images/:path*", destination: `${BACKEND}/images/:path*` },
    ];
  },
};

export default config;
