// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cx, fmtCount, icons, linkProps, useNarrow, useOverlay } from "@/components/pf/base";
import { mockLayout, mockNarrow } from "./helpers/pf-dom";

afterEach(() => {
  cleanup();
  document.body.style.overflow = "";
});

describe("cx and icons", () => {
  it("joins what is truthy", () => {
    expect(cx("a", false, null, undefined, "b")).toBe("a b");
  });

  it("every icon is an svg", () => {
    for (const [name, icon] of Object.entries(icons)) {
      const { container } = render(icon());
      expect(container.querySelector("svg"), name).toBeTruthy();
      cleanup();
    }
  });
});

describe("fmtCount", () => {
  it("formats a number, and nothing for null", () => {
    expect(fmtCount(null)).toBeNull();
    expect(fmtCount(undefined)).toBeNull();
    render(<>{fmtCount(12345)}</>);
    expect(screen.getByText("12,345")).toBeTruthy();
  });
});

describe("linkProps", () => {
  const click = (init: MouseEventInit) => {
    const onOpen = vi.fn();
    const props = linkProps({ href: "/x", onOpen }, "c", "label");
    const e = { preventDefault: vi.fn(), button: 0, ...init } as unknown as React.MouseEvent;
    props.onClick!(e as never);
    return { onOpen, e };
  };

  it("has the class, the label and the href", () => {
    expect(linkProps({ href: "/x" }, "c", "l")).toEqual({ className: "c", "aria-label": "l", href: "/x" });
    expect(linkProps({}, "c", "l").href).toBeUndefined();
    expect(linkProps({ href: "/x" }, "c", "l").onClick).toBeUndefined();
  });

  it("routes a plain click and leaves modified clicks to the browser", () => {
    const plain = click({});
    expect(plain.onOpen).toHaveBeenCalled();
    expect(plain.e.preventDefault).toHaveBeenCalled();
    for (const init of [{ metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { button: 1 }]) {
      const r = click(init);
      expect(r.onOpen).not.toHaveBeenCalled();
      expect(r.e.preventDefault).not.toHaveBeenCalled();
    }
  });
});

describe("useNarrow", () => {
  it("follows the media query and stops listening on unmount", () => {
    const mq = mockNarrow(false);
    const { result, unmount } = renderHook(() => useNarrow());
    expect(result.current).toBe(false);
    act(() => mq.set(true));
    expect(result.current).toBe(true);
    expect(mq.listeners.size).toBe(1);
    unmount();
    expect(mq.listeners.size).toBe(0);
  });
});

function Overlay(p: { active: boolean; modal: boolean; onClose?: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useOverlay(ref, p);
  return (
    <div ref={ref} tabIndex={-1} data-testid="ov">
      <button>first</button>
      <button data-autofocus>auto</button>
      <button>last</button>
    </div>
  );
}

describe("useOverlay", () => {
  it("does nothing while inactive", () => {
    render(<Overlay active={false} modal />);
    expect(document.body.style.overflow).toBe("");
    expect(document.activeElement).toBe(document.body);
  });

  it("focuses the data-autofocus element, or the first focusable, or the container", () => {
    render(<Overlay active modal={false} />);
    expect(document.activeElement).toBe(screen.getByText("auto"));
    cleanup();
    function Bare() {
      const ref = useRef<HTMLDivElement>(null);
      useOverlay(ref, { active: true, modal: false });
      return (
        <div ref={ref} tabIndex={-1} data-testid="bare">
          <button>one</button>
        </div>
      );
    }
    render(<Bare />);
    expect(document.activeElement).toBe(screen.getByText("one"));
    cleanup();
    function Empty() {
      const ref = useRef<HTMLDivElement>(null);
      useOverlay(ref, { active: true, modal: true });
      return <div ref={ref} tabIndex={-1} data-testid="empty" />;
    }
    mockLayout();
    render(<Empty />);
    expect(document.activeElement).toBe(screen.getByTestId("empty"));
    fireEvent.keyDown(screen.getByTestId("empty"), { key: "Tab" });
  });

  it("Esc closes (and stops there); a non-modal overlay leaves Tab alone and keeps scrolling", () => {
    const onClose = vi.fn();
    render(<Overlay active modal={false} onClose={onClose} />);
    expect(document.body.style.overflow).toBe("");
    const stop = vi.fn();
    const ev = new KeyboardEvent("keydown", { key: "Escape", bubbles: true });
    ev.stopPropagation = stop;
    screen.getByTestId("ov").dispatchEvent(ev);
    expect(onClose).toHaveBeenCalled();
    expect(stop).toHaveBeenCalled();
    fireEvent.keyDown(screen.getByTestId("ov"), { key: "Tab" });
  });

  it("Esc without onClose does nothing", () => {
    render(<Overlay active modal={false} />);
    fireEvent.keyDown(screen.getByTestId("ov"), { key: "Escape" });
  });

  it("a modal one locks scrolling, wraps Tab, and gives focus back to the opener", () => {
    mockLayout();
    document.body.style.overflow = "auto";
    const opener = document.createElement("button");
    document.body.appendChild(opener);
    opener.focus();
    const { unmount } = render(<Overlay active modal />);
    expect(document.body.style.overflow).toBe("hidden");
    const first = screen.getByText("first"),
      last = screen.getByText("last");
    last.focus();
    fireEvent.keyDown(last, { key: "Tab" });
    expect(document.activeElement).toBe(first);
    first.focus();
    fireEvent.keyDown(first, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);
    screen.getByText("auto").focus();
    fireEvent.keyDown(screen.getByText("auto"), { key: "Tab" });
    expect(document.activeElement).toBe(screen.getByText("auto"));
    unmount();
    expect(document.body.style.overflow).toBe("auto");
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });
});
