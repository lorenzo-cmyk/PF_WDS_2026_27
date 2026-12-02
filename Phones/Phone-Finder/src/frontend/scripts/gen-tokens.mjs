// Generates app/styles/tokens.css from design/tokens.json (the design system's single source
// of truth): CSS custom properties for the light theme on :root and the dark theme on
// [data-theme="dark"]. Run by `npm run dev`, `build` and `test`; never edit the output.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const t = JSON.parse(readFileSync(join(root, "design/tokens.json"), "utf8"));

const light = [],
  dark = [];
const alias = (v) => (typeof v === "string" && /^\{.+\}$/.test(v) ? `var(--${v.slice(1, -1)})` : v);
function put(name, value) {
  if (value && typeof value === "object") {
    light.push(`  --${name}: ${alias(value.light)};`);
    dark.push(`  --${name}: ${alias(value.dark)};`);
  } else light.push(`  --${name}: ${alias(value)};`);
}
for (const c of t.color.tokens) put(c.name, c.value);
for (const [k, v] of Object.entries(t.type.families)) light.push(`  --font-${k}-fallback: ${v};`);
for (const group of ["spacing", "radius", "shadow", "layout"]) for (const x of t[group].tokens) put(x.name, x.value);
for (const g of t.type.groups)
  for (const s of g.styles) {
    light.push(
      `  --type-${s.name}-size: ${s.fontSize};`,
      `  --type-${s.name}-line: ${s.lineHeight};`,
      `  --type-${s.name}-weight: ${s.fontWeight};`,
    );
    if (s.letterSpacing) light.push(`  --type-${s.name}-tracking: ${s.letterSpacing};`);
  }

const css = `/* Generated from design/tokens.json by scripts/gen-tokens.mjs. Do not edit. */
:root {
  color-scheme: light;
${light.join("\n")}
}
[data-theme="dark"] {
  color-scheme: dark;
${dark.join("\n")}
}
`;
writeFileSync(join(root, "app/styles/tokens.css"), css);
console.log("tokens.css: %d light, %d dark properties", light.length, dark.length);

// The component stylesheet, verbatim from the design system, minus its Google Fonts @import:
// Instrument Sans (400, 500, 600) is self-hosted by next/font in app/layout.tsx.
const bundle = readFileSync(join(root, "design/bundle.css"), "utf8").replace(/^@import url\([^)]*\);\s*/m, "");
writeFileSync(
  join(root, "app/styles/components.css"),
  "/* Copied from design/bundle.css by scripts/gen-tokens.mjs. Do not edit; change the design system. */\n" + bundle,
);

// Filter scales and thresholds, shared with the backend: ../shared/scales.json -> lib/scales.json.
writeFileSync(join(root, "lib/scales.json"), readFileSync(join(root, "../shared/scales.json"), "utf8"));
