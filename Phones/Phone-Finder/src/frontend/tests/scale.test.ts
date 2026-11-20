import { describe, expect, it } from "vitest";
import { makeScale } from "@/components/pf/controls";
import { dateLine } from "@/components/pf/phone";
import { SLIDERS } from "@/lib/filters";

describe("makeScale", () => {
  const sc = makeScale({ stops: [0, 100, 1000] });

  it("gives every segment the same room, so dense parts get more", () => {
    expect(sc.toPos(100)).toBe(sc.total / 2);
    expect(sc.toValue(sc.total / 2)).toBe(100);
    expect(sc.toValue(0)).toBe(0);
    expect(sc.toValue(sc.total)).toBe(1000);
  });

  it("clamps outside the scale", () => {
    expect(sc.toPos(-5)).toBe(0);
    expect(sc.toPos(5000)).toBe(sc.total);
    expect(sc.toValue(-3)).toBe(0);
    expect(sc.toValue(sc.total + 3)).toBe(1000);
  });

  it("is linear without stops", () => {
    const lin = makeScale({ min: 0, max: 10, step: 1 });
    expect(lin.toValue(lin.total / 2)).toBe(5);
    expect(lin.toPos(5)).toBe(lin.total / 2);
  });

  it("round-trips the real filter scales at their stops", () => {
    for (const { stops, step } of [SLIDERS.price, SLIDERS.battery, SLIDERS.screen, SLIDERS.weight]) {
      const s = makeScale({ stops, step });
      for (const v of stops!) expect(s.toValue(s.toPos(v))).toBe(v);
    }
  });
});

describe("dateLine", () => {
  it("prefers the release date, then the announcement", () => {
    expect(dateLine({ released: "9 April 2025", announced: "2 March 2025" })).toBe("Released 9 April 2025");
    expect(dateLine({ announced: "2 March 2025" })).toBe("Announced 2 March 2025");
    expect(dateLine({})).toBe("Date not listed");
  });
});
