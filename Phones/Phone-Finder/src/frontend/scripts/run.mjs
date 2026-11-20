// Runs `next` with the settings of Phone-Finder/.env (the same file the backend reads):
//   node scripts/run.mjs dev | build | start
// PHONE_FINDER_HOST is the address the frontend listens on for `start` (0.0.0.0 for every IPv4 address, :: for
// IPv6 as well, or the VPS's own IP); PHONE_FINDER_PORT the port. Left empty, they are 0.0.0.0 and 3077.
import { spawn } from "node:child_process";
import { createRequire } from "node:module";

try {
  process.loadEnvFile(new URL("../../../.env", import.meta.url));
} catch {
  /* no .env: the defaults apply */
}

const [command, ...rest] = process.argv.slice(2);
const port = process.env.PHONE_FINDER_PORT || "3077";
const args = [command, ...rest];
if (command === "dev") args.push("-p", port);
if (command === "start") args.push("-H", process.env.PHONE_FINDER_HOST || "0.0.0.0", "-p", port);

const next = createRequire(import.meta.url).resolve("next/dist/bin/next");
const child = spawn(process.execPath, [next, ...args], { stdio: "inherit" });
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => child.kill(signal));
child.on("exit", (code, signal) => process.exit(code ?? (signal ? 1 : 0)));
