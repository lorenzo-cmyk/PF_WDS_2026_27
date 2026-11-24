// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasheetFailed, DatasheetLoading, DatasheetNotFound, DatasheetView } from "@/components/app/DatasheetView";
import { BACK_KEY } from "@/components/app/Catalogue";
import ErrorPage from "@/app/phone/[slug]/error";
import LoadingPage from "@/app/phone/[slug]/loading";
import { datasheet } from "./helpers/app-fixtures";
import { push } from "./helpers/app-next-navigation";

const chat = vi.hoisted(() => ({ setPage: vi.fn() }));
vi.mock("next/navigation", () => import("./helpers/app-next-navigation"));
vi.mock("@/components/app/ChatProvider", () => ({ useChat: () => chat }));

beforeEach(() => {
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  sessionStorage.clear();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  push.mockClear();
  chat.setPage.mockClear();
});

describe("DatasheetView", () => {
  it("shows the datasheet with its rows and the network combos", () => {
    render(<DatasheetView data={datasheet()} />);
    expect(screen.getByRole("heading", { name: "One" })).toBeTruthy();
    expect(screen.getByText("New")).toBeTruthy();
    expect(screen.getAllByText("€299").length).toBeGreaterThan(0);
    expect(screen.getByText("Released")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Network combos" })).toBeTruthy();
  });

  it("links the price to idealo.it when the backend gives its page", () => {
    const url = "https://www.idealo.it/confronta-prezzi/1/acme-one.html";
    render(<DatasheetView data={datasheet({ priceUrl: url })} />);
    expect(screen.getByRole("link", { name: /Lowest price on idealo\.it/ }).getAttribute("href")).toBe(url);
  });

  it("lists the versions on idealo.it under the price", () => {
    render(<DatasheetView data={datasheet()} />);
    expect(screen.getByRole("region", { name: "Versions on idealo.it" })).toBeTruthy();
    expect(screen.getByText("128 GB · 8 GB RAM")).toBeTruthy();
    expect(screen.getByText("1 listing on idealo.it")).toBeTruthy();
    expect(screen.getByText("Acme One 128GB Black")).toBeTruthy();
  });

  it("tells the chat which phone is open, and forgets it on leaving", () => {
    const { unmount } = render(<DatasheetView data={datasheet()} />);
    expect(chat.setPage).toHaveBeenCalledWith({ slug: "acme-one-1", name: "One" });
    expect(window.scrollTo).toHaveBeenCalledWith({ top: 0 });
    unmount();
    expect(chat.setPage).toHaveBeenLastCalledWith(null);
  });

  it("goes back to the catalogue as it was left", async () => {
    sessionStorage.setItem(BACK_KEY, "/?ram=8&page=2");
    render(<DatasheetView data={datasheet()} />);
    await userEvent.click(screen.getByRole("button", { name: "Catalogue" }));
    expect(push).toHaveBeenCalledWith("/?ram=8&page=2");
  });

  it("goes back to the plain catalogue when nothing was kept or storage fails", async () => {
    const user = userEvent.setup();
    render(<DatasheetView data={datasheet()} />);
    await user.click(screen.getByRole("button", { name: "Catalogue" }));
    expect(push).toHaveBeenLastCalledWith("/");
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    await user.click(screen.getByRole("button", { name: "Catalogue" }));
    expect(push).toHaveBeenLastCalledWith("/");
  });
});

describe("the datasheet's other states", () => {
  it("shows a skeleton with a way back", async () => {
    render(<DatasheetLoading />);
    expect(screen.getByLabelText("Loading datasheet").getAttribute("aria-busy")).toBe("true");
    await userEvent.click(screen.getByRole("button", { name: "Catalogue" }));
    expect(push).toHaveBeenCalledWith("/");
  });

  it("names the phone a dead link pointed to", async () => {
    const user = userEvent.setup();
    render(<DatasheetNotFound slug="acme-one%2B_5g-1234" />);
    expect(screen.getByText(/The link points to "Acme One\+ 5g"/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Search the catalogue" }));
    expect(push).toHaveBeenLastCalledWith("/?q=acme%20one%2B%205g");
    await user.click(screen.getByRole("button", { name: "Back to catalogue" }));
    expect(push).toHaveBeenLastCalledWith("/");
    await user.click(screen.getByRole("button", { name: "Catalogue" }));
    expect(push).toHaveBeenCalledTimes(3);
  });

  it("has a generic message when the link names nothing", () => {
    render(<DatasheetNotFound slug="-" />);
    expect(screen.getByText("This link doesn't point to a phone in our catalogue.")).toBeTruthy();
  });

  it("offers to try again when the datasheet failed", async () => {
    const onRetry = vi.fn();
    render(<DatasheetFailed onRetry={onRetry} />);
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalled();
  });

  it("wraps them in the route's loading and error pages", async () => {
    const reset = vi.fn();
    render(<LoadingPage />);
    expect(screen.getByLabelText("Loading datasheet")).toBeTruthy();
    cleanup();
    render(<ErrorPage error={new Error("boom")} reset={reset} />);
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(reset).toHaveBeenCalled();
  });
});
