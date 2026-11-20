// ESLint (flat config): Next.js + React + hooks rules and typescript-eslint; formatting is Prettier's.
import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";
import prettier from "eslint-config-prettier/flat";

export default defineConfig([
  ...nextVitals,
  ...nextTs,
  prettier,
  {
    rules: {
      // The project's limit per file.
      "max-lines": ["error", { max: 1000 }],
      // An unused name that starts with _ is deliberate (omitting a key while spreading).
      "@typescript-eslint/no-unused-vars": [
        "warn",
        { argsIgnorePattern: "^_", varsIgnorePattern: "^_", ignoreRestSiblings: true },
      ],
    },
  },
  // `design/` is the design system's sources, copied as they are; the rest is generated or built.
  globalIgnores([
    "design/**",
    ".next/**",
    "node_modules/**",
    "next-env.d.ts",
    "app/styles/tokens.css",
    "app/styles/components.css",
    "lib/api-schema.d.ts",
  ]),
]);
