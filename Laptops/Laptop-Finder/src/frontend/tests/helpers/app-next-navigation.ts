// A stand-in for `next/navigation` in jsdom: `useSearchParams` follows the History API (the catalogue changes
// the URL with pushState/replaceState and relies on Next to notice), and `router.push` is a spy.
import { useMemo, useSyncExternalStore } from "react";
import { vi } from "vitest";

export const push = vi.fn();
const router = { push, replace: vi.fn(), back: vi.fn(), refresh: vi.fn(), prefetch: vi.fn() };

const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
for (const method of ["pushState", "replaceState"] as const) {
  const original = window.history[method].bind(window.history);
  window.history[method] = (data: unknown, unused: string, url?: string | URL | null) => {
    original(data, unused, url);
    emit();
  };
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => listeners.delete(l);
};

export function useSearchParams() {
  const search = useSyncExternalStore(
    subscribe,
    () => window.location.search,
    () => "",
  );
  return useMemo(() => new URLSearchParams(search), [search]);
}
export const usePathname = () => "/";
export const useRouter = () => router;
