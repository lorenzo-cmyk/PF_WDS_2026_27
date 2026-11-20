"use client";
// Shared pieces of the Phone Finder components, ported from design/bundle.reference.js:
// class joining, icons (Lucide-style, 1.75px stroke), overlay focus rules, the laptop breakpoint.
import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";

export function cx(...a: (string | false | null | undefined)[]): string {
  return a.filter(Boolean).join(" ");
}

type Shape = string | [string, Record<string, number | string>];
function svg(paths: Shape[]) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      {paths.map((d, i) => {
        if (typeof d === "string") return <path key={i} d={d} />;
        const [Tag, attrs] = d;
        return Tag === "circle" ? <circle key={i} {...attrs} /> : <rect key={i} {...attrs} />;
      })}
    </svg>
  );
}

export const icons = {
  check: () => svg(["M20 6 9 17l-5-5"]),
  send: () => svg(["M12 19V5", "m5 12 7-7 7 7"]),
  x: () => svg(["M18 6 6 18", "m6 6 12 12"]),
  search: () => svg([["circle", { cx: 11, cy: 11, r: 7 }], "m20 20-3.5-3.5"]),
  up: () => svg(["m18 15-6-6-6 6"]),
  sort: () => svg(["m7 15 5 5 5-5", "m7 9 5-5 5 5"]),
  grid: () =>
    svg([
      ["rect", { x: 3, y: 3, width: 7, height: 7, rx: 1 }],
      ["rect", { x: 14, y: 3, width: 7, height: 7, rx: 1 }],
      ["rect", { x: 3, y: 14, width: 7, height: 7, rx: 1 }],
      ["rect", { x: 14, y: 14, width: 7, height: 7, rx: 1 }],
    ]),
  table: () => svg(["M3 5h18", "M3 12h18", "M3 19h18", "M9 5v14"]),
  left: () => svg(["m15 18-6-6 6-6"]),
  right: () => svg(["m9 18 6-6-6-6"]),
  down: () => svg(["m6 9 6 6 6-6"]),
  back: () => svg(["m12 19-7-7 7-7", "M19 12H5"]),
  filters: () =>
    svg([
      "M4 6h10",
      "M4 12h4",
      "M12 12h8",
      "M4 18h12",
      ["circle", { cx: 16, cy: 6, r: 2 }],
      ["circle", { cx: 10, cy: 12, r: 2 }],
      ["circle", { cx: 18, cy: 18, r: 2 }],
    ]),
  phone: () => svg([["rect", { x: 6, y: 2.5, width: 12, height: 19, rx: 2.5 }], "M11 18.5h2"]),
  plus: () => svg(["M12 5v14", "M5 12h14"]),
};

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Overlay focus rules: on open, remember the opener and move focus inside; Esc closes;
 *  when modal, Tab cycles inside and the page behind doesn't scroll; on close, focus returns to the opener. */
export function useOverlay(
  ref: RefObject<HTMLElement | null>,
  opts: { active: boolean; modal: boolean; onClose?: () => void },
) {
  const onClose = useRef(opts.onClose);
  useEffect(() => {
    onClose.current = opts.onClose;
  });
  useEffect(() => {
    if (!opts.active) return;
    const el = ref.current;
    const opener = document.activeElement as HTMLElement | null;
    if (!el) return;
    const first = (el.querySelector("[data-autofocus]") || el.querySelector(FOCUSABLE)) as HTMLElement | null;
    (first || el).focus({ preventScroll: true });
    function key(e: KeyboardEvent) {
      if (e.key === "Escape" && onClose.current) {
        e.stopPropagation();
        onClose.current();
        return;
      }
      if (e.key !== "Tab" || !opts.modal || !el) return;
      const items = Array.from(el.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((x) => x.offsetParent !== null);
      if (!items.length) return;
      const a = items[0],
        z = items[items.length - 1];
      if (e.shiftKey && document.activeElement === a) {
        e.preventDefault();
        z.focus();
      } else if (!e.shiftKey && document.activeElement === z) {
        e.preventDefault();
        a.focus();
      }
    }
    el.addEventListener("keydown", key);
    const prevOverflow = document.body.style.overflow;
    if (opts.modal) document.body.style.overflow = "hidden";
    return () => {
      el.removeEventListener("keydown", key);
      if (opts.modal) document.body.style.overflow = prevOverflow;
      if (opener && opener.focus && document.contains(opener)) opener.focus({ preventScroll: true });
    };
  }, [ref, opts.active, opts.modal]); // onClose is read through a ref
}

/** Below bp-laptop (960px). False during server rendering. */
export function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const q = window.matchMedia("(max-width: 959px)");
    const f = () => setNarrow(q.matches);
    f();
    q.addEventListener("change", f);
    return () => q.removeEventListener("change", f);
  }, []);
  return narrow;
}

export function fmtCount(n?: number | null): ReactNode {
  return n == null ? null : <span className="pf-count">{n.toLocaleString("en")}</span>;
}

/** Props for a link that routes client-side on plain clicks; modified clicks fall through to the browser. */
export function linkProps(
  p: { href?: string; onOpen?: (e: React.MouseEvent) => void },
  className: string,
  label: string,
) {
  const a: React.AnchorHTMLAttributes<HTMLAnchorElement> = { className, "aria-label": label };
  if (p.href) a.href = p.href;
  if (p.onOpen) {
    const onOpen = p.onOpen;
    a.onClick = (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1) return;
      e.preventDefault();
      onOpen(e);
    };
  }
  return a;
}
