import type { NextConfig } from "next";

// The FastAPI backend. Catalogue and datasheet requests and phone pictures go through these
// rewrites (same origin); the chat transports connect to the backend directly (see lib/chat).
const BACKEND = process.env.BACKEND_URL ?? "http://localhost:8077";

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
