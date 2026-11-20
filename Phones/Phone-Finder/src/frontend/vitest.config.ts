// Vitest: unit tests of lib/ (no DOM needed) and component tests (jsdom, where a file asks for it with
// `// @vitest-environment jsdom`). The `@/` alias is tsconfig's.
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  esbuild: { jsx: "automatic" },
  resolve: { alias: { "@": fileURLToPath(new URL(".", import.meta.url)) } },
  test: { include: ["tests/**/*.test.{ts,tsx}"], environment: "node" },
});
