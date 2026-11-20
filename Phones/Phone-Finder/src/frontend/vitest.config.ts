// Vitest: unit tests of lib/ (no DOM needed) and component tests (jsdom, where a file asks for it with
// `// @vitest-environment jsdom`). The `@/` alias is tsconfig's.
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  esbuild: { jsx: "automatic" },
  resolve: { alias: { "@": fileURLToPath(new URL(".", import.meta.url)) } },
  test: {
    include: ["tests/**/*.test.{ts,tsx}"],
    environment: "node",
    coverage: {
      provider: "v8",
      include: ["lib/**/*.ts", "components/**/*.{ts,tsx}", "app/**/*.tsx"],
      // Types only, a re-export, and the root layout (next/font and the theme script, nothing to run in a test).
      exclude: ["lib/api-schema.d.ts", "components/pf/types.ts", "components/pf/index.ts", "app/layout.tsx"],
      reporter: ["text"],
      thresholds: { statements: 90, lines: 90, functions: 90, branches: 90 },
    },
  },
});
