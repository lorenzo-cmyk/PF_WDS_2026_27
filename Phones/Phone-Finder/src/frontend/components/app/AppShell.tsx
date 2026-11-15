"use client";
// While the chat is open, the page takes .pf-with-chat: on laptops it narrows beside the
// docked panel so nothing is covered (on phones the panel is full screen).
import type { ReactNode } from "react";
import { ChatDock } from "./ChatDock";
import { useChat } from "./ChatProvider";

export function AppShell({ children }: { children: ReactNode }) {
  const { open } = useChat();
  return (
    <>
      <div className={open ? "pf-with-chat pf-app has-chat" : "pf-app"}>{children}</div>
      <ChatDock />
    </>
  );
}
