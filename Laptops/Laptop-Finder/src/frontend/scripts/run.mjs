// Runs `next` with the settings of Laptop-Finder/.env (the same file the backend reads):
//   node scripts/run.mjs dev | build | start
// LAPTOP_FINDER_HOST is the address the frontend listens on for `start`; LAPTOP_FINDER_PORT the port (8080, above
// 1024: no root needed). Left empty, the host is every address of the machine: `::` (IPv4 and IPv6 both) or,
// on a machine without IPv6, 0.0.0.0.
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import net from "node:net";

try {
  process.loadEnvFile(new URL("../../../.env", import.meta.url));
} catch {
  /* no .env: the defaults apply */
}

/** Whether the machine can listen on IPv6 at all. */
const hasIPv6 = () =>
  new Promise((resolve) => {
    const probe = net.createServer();
    probe.once("error", () => resolve(false));
    probe.listen(0, "::", () => probe.close(() => resolve(true)));
  });

const [command, ...rest] = process.argv.slice(2);
const port = process.env.LAPTOP_FINDER_PORT || "8080";
const args = [command, ...rest];
if (command === "dev") args.push("-p", port);
if (command === "start")
  args.push("-H", process.env.LAPTOP_FINDER_HOST || ((await hasIPv6()) ? "::" : "0.0.0.0"), "-p", port);

const next = createRequire(import.meta.url).resolve("next/dist/bin/next");
const child = spawn(process.execPath, [next, ...args], { stdio: "inherit" });
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => child.kill(signal));
child.on("exit", (code, signal) => process.exit(code ?? (signal ? 1 : 0)));
