// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "@/components/app/AppShell";

const chat = vi.hoisted(() => ({ open: false }));
vi.mock("@/components/app/ChatProvider", () => ({ useChat: () => chat }));
vi.mock("@/components/app/ChatDock", () => ({ ChatDock: () => <aside>dock</aside> }));

afterEach(cleanup);

describe("AppShell", () => {
  it("shows the page and the dock, and narrows the page while the chat is open", () => {
    chat.open = false;
    const { rerender } = render(
      <AppShell>
        <p>page</p>
      </AppShell>,
    );
    expect(screen.getByText("dock")).toBeTruthy();
    expect(screen.getByText("page").parentElement!.className).toBe("pf-app");
    chat.open = true;
    rerender(
      <AppShell>
        <p>page</p>
      </AppShell>,
    );
    expect(screen.getByText("page").parentElement!.className).toBe("pf-with-chat pf-app has-chat");
  });
});
