// A liveness check for the container's healthcheck: the Next.js server answers. Nothing else is checked here; the
// API has its own (/api/health).
export function GET(): Response {
  return new Response("ok", { headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" } });
}
