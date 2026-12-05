import { describe, expect, it } from "vitest";
import { GET } from "@/app/healthz/route";

describe("/healthz", () => {
  it("answers ok, never cached", async () => {
    const r = GET();
    expect(r.status).toBe(200);
    expect(await r.text()).toBe("ok");
    expect(r.headers.get("Cache-Control")).toBe("no-store");
  });
});
