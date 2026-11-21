// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EmptyState, Pagination, PhoneCard } from "@/components/pf";

afterEach(cleanup);

const phone = { brand: "Google", name: "Pixel 9", released: "13 August 2024", price: "€899" };

describe("PhoneCard", () => {
  it("shows the date, the price and a link to the datasheet", () => {
    render(<PhoneCard {...phone} href="/phone/google-pixel-9" />);
    expect(screen.getByText("Released 13 August 2024")).toBeTruthy();
    expect(screen.getByText("€899")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Google Pixel 9" }).getAttribute("href")).toBe("/phone/google-pixel-9");
  });

  it("shows the New badge only for a new phone", () => {
    const { rerender } = render(<PhoneCard {...phone} />);
    expect(screen.queryByText("New")).toBeNull();
    rerender(<PhoneCard {...phone} new />);
    expect(screen.getByText("New")).toBeTruthy();
  });

  it("says so when there is no price and when a spec is missing", () => {
    render(<PhoneCard brand="Acme" name="One" specs={{ soc: "Chip" }} />);
    expect(screen.getByText("Price not listed")).toBeTruthy();
    expect(screen.getAllByText("Not listed").length).toBe(5);
  });

  it("routes a plain click through onOpen and leaves a modified click to the browser", () => {
    const onOpen = vi.fn();
    render(<PhoneCard {...phone} href="/phone/x" onOpen={onOpen} />);
    const link = screen.getByRole("link");
    fireEvent.click(link);
    expect(onOpen).toHaveBeenCalledTimes(1);
    // The browser would follow a modified click; jsdom cannot, so the default is cancelled to keep it quiet.
    link.addEventListener("click", (e) => e.preventDefault());
    fireEvent.click(link, { ctrlKey: true });
    expect(onOpen).toHaveBeenCalledTimes(1);
  });
});

describe("Pagination", () => {
  it("goes to the page clicked", () => {
    const onChange = vi.fn();
    render(<Pagination page={2} pageCount={5} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    expect(onChange).toHaveBeenCalledWith(3);
  });
});

describe("EmptyState", () => {
  it("shows the title, the text and the action", () => {
    render(
      <EmptyState title="No phones" action={<button>Reset price</button>}>
        Nothing matches.
      </EmptyState>,
    );
    expect(screen.getByText("No phones")).toBeTruthy();
    expect(screen.getByText("Nothing matches.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Reset price" })).toBeTruthy();
  });
});
