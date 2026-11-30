// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EmptyState, Pagination, LaptopCard } from "@/components/pf";

afterEach(cleanup);

const laptop = { brand: "Lenovo", name: "ThinkPad E14", offers: 12, price: "€899" };

describe("LaptopCard", () => {
  it("shows the offers, the price and a link to the datasheet", () => {
    render(<LaptopCard {...laptop} href="/laptop/lenovo-thinkpad-e14" />);
    expect(screen.getByText("12 offers")).toBeTruthy();
    expect(screen.getByText("€899")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Lenovo ThinkPad E14" }).getAttribute("href")).toBe(
      "/laptop/lenovo-thinkpad-e14",
    );
  });

  it("says so when there is no price and when a spec is missing", () => {
    render(<LaptopCard brand="Acme" name="One" specs={{ cpu: "Chip" }} />);
    expect(screen.getByText("Price not listed")).toBeTruthy();
    expect(screen.getAllByText("Not listed").length).toBe(5);
  });

  it("routes a plain click through onOpen and leaves a modified click to the browser", () => {
    const onOpen = vi.fn();
    render(<LaptopCard {...laptop} href="/laptop/x" onOpen={onOpen} />);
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
      <EmptyState title="No laptops" action={<button>Reset price</button>}>
        Nothing matches.
      </EmptyState>,
    );
    expect(screen.getByText("No laptops")).toBeTruthy();
    expect(screen.getByText("Nothing matches.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Reset price" })).toBeTruthy();
  });
});
