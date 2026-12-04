// jsdom lacks matchMedia, scrollIntoView and layout (offsetParent); these stand in for them.
import { vi } from "vitest";

/** matchMedia that answers "(max-width: 959px)" with `narrow`; `set` flips it and tells the listeners. */
export function mockNarrow(narrow: boolean) {
  const listeners = new Set<() => void>();
  const mq = {
    get matches() {
      return narrow;
    },
    addEventListener: (_: string, f: () => void) => listeners.add(f),
    removeEventListener: (_: string, f: () => void) => listeners.delete(f),
  };
  window.matchMedia = vi.fn(() => mq) as unknown as typeof window.matchMedia;
  return {
    set(n: boolean) {
      narrow = n;
      listeners.forEach((f) => f());
    },
    listeners,
  };
}

/** Every element counts as laid out, so the focus trap finds its focusable items. */
export function mockLayout() {
  Object.defineProperty(HTMLElement.prototype, "offsetParent", {
    configurable: true,
    get(this: HTMLElement) {
      return this.parentNode;
    },
  });
  Element.prototype.scrollIntoView = vi.fn();
}
