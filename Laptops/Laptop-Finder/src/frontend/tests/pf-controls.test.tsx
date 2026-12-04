// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ActiveFilters,
  Badge,
  Button,
  CheckboxList,
  Chip,
  FilterField,
  FilterPanel,
  FilterSection,
  FilterSheet,
  RangeSlider,
  SearchField,
  SegmentedControl,
  Select,
  Switch,
} from "@/components/pf";
import { mockLayout, mockNarrow } from "./helpers/pf-dom";

afterEach(cleanup);

describe("Button, Badge, Chip", () => {
  it("Button has a variant, a size and an icon", () => {
    render(
      <Button variant="primary" size="sm" icon={<i data-testid="ic" />} className="x">
        Go
      </Button>,
    );
    const b = screen.getByRole("button", { name: "Go" });
    expect(b.className).toBe("pf-btn pf-btn-primary pf-btn-sm x");
    expect(screen.getByTestId("ic")).toBeTruthy();
    render(<Button>Plain</Button>);
    expect(screen.getByRole("button", { name: "Plain" }).className).toBe("pf-btn");
  });

  it("Badge tones", () => {
    render(
      <>
        <Badge>a</Badge>
        <Badge tone="neutral">b</Badge>
        <Badge tone="new" className="z">
          c
        </Badge>
      </>,
    );
    expect(screen.getByText("a").className).toBe("pf-badge");
    expect(screen.getByText("b").className).toBe("pf-badge");
    expect(screen.getByText("c").className).toBe("pf-badge pf-badge-new z");
  });

  it("Chip is pressed only when selected is given", () => {
    const { rerender } = render(<Chip>c</Chip>);
    expect(screen.getByRole("button").getAttribute("aria-pressed")).toBeNull();
    rerender(<Chip selected>c</Chip>);
    expect(screen.getByRole("button").getAttribute("aria-pressed")).toBe("true");
    rerender(<Chip selected={false}>c</Chip>);
    expect(screen.getByRole("button").getAttribute("aria-pressed")).toBe("false");
  });
});

describe("SearchField", () => {
  it("keeps its own value, tells onChange and clears", async () => {
    const onChange = vi.fn();
    render(<SearchField defaultValue="a" onChange={onChange} />);
    const input = screen.getByRole("searchbox", { name: "Search laptops" }) as HTMLInputElement;
    await userEvent.type(input, "b");
    expect(input.value).toBe("ab");
    expect(onChange).toHaveBeenLastCalledWith("ab");
    await userEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(input.value).toBe("");
    expect(screen.queryByRole("button", { name: "Clear search" })).toBeNull();
  });

  it("is controlled when given a value", () => {
    const onChange = vi.fn();
    render(<SearchField value="fixed" placeholder="Find" onChange={onChange} />);
    const input = screen.getByRole("searchbox", { name: "Find" }) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "x" } });
    expect(onChange).toHaveBeenCalledWith("x");
    expect(input.value).toBe("fixed");
  });
});

describe("Select", () => {
  it("renders the label and options", () => {
    render(
      <Select
        label="Sort"
        options={[
          { value: "a", label: "A" },
          { value: "b", label: "B" },
        ]}
        defaultValue="b"
      />,
    );
    expect((screen.getByRole("combobox") as HTMLSelectElement).value).toBe("b");
    expect(screen.getByText("Sort")).toBeTruthy();
    render(<Select options={[{ value: "a", label: "A" }]} />);
  });
});

describe("RangeSlider", () => {
  const base = { stops: [0, 100, 1000], format: (n: number) => "€" + n, label: "Price" };
  const readout = (c: HTMLElement) => c.querySelector(".pf-range-readout")!.textContent;

  it("reads out any, up to, and up, and a span", () => {
    const { container, rerender } = render(<RangeSlider {...base} value={[0, 1000]} anyLabel="Any price" />);
    expect(readout(container)).toBe("Any price");
    rerender(<RangeSlider {...base} value={[0, 100]} />);
    expect(readout(container)).toBe("Up to €100");
    rerender(<RangeSlider {...base} value={[100, 1000]} />);
    expect(readout(container)).toBe("€100 and up");
    rerender(<RangeSlider {...base} value={[100, 1000]} openMax={false} />);
    expect(readout(container)).toBe("€100–€1000");
    rerender(<RangeSlider stops={[0, 10]} value={[0, 10]} />);
    expect(readout(container)).toBe("Any");
  });

  it("moves the thumbs: uncontrolled, never crossing", () => {
    const onChange = vi.fn();
    render(<RangeSlider {...base} onChange={onChange} />);
    const lo = screen.getByLabelText("Price minimum"),
      hi = screen.getByLabelText("Price maximum");
    fireEvent.change(lo, { target: { value: "20" } });
    expect(onChange).toHaveBeenLastCalledWith([100, 1000]);
    fireEvent.change(hi, { target: { value: "10" } });
    expect(onChange).toHaveBeenLastCalledWith([100, 100]);
    expect((lo as HTMLInputElement).value).toBe("20");
    fireEvent.change(lo, { target: { value: "40" } });
    expect(onChange).toHaveBeenLastCalledWith([100, 100]);
  });

  it("is controlled when given a value", () => {
    const onChange = vi.fn();
    render(<RangeSlider {...base} value={[100, 1000]} onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Price minimum"), { target: { value: "0" } });
    expect(onChange).toHaveBeenCalledWith([0, 1000]);
    expect((screen.getByLabelText("Price minimum") as HTMLInputElement).value).toBe("20");
  });

  it("Page Up and Down move ten positions on either thumb", () => {
    const onChange = vi.fn();
    render(<RangeSlider {...base} defaultValue={[100, 1000]} onChange={onChange} />);
    const lo = screen.getByLabelText("Price minimum"),
      hi = screen.getByLabelText("Price maximum");
    fireEvent.keyDown(lo, { key: "PageDown" });
    expect(onChange).toHaveBeenLastCalledWith([50, 1000]);
    fireEvent.keyDown(hi, { key: "PageDown" });
    expect(onChange).toHaveBeenLastCalledWith([50, 550]);
    fireEvent.keyDown(lo, { key: "PageUp" });
    expect(onChange).toHaveBeenCalledTimes(3);
    fireEvent.keyDown(lo, { key: "ArrowRight" });
    expect(onChange).toHaveBeenCalledTimes(3);
  });

  it("with single=max has one thumb and no minimum", () => {
    const onChange = vi.fn();
    const { container } = render(<RangeSlider {...base} single="max" defaultValue={[0, 100]} onChange={onChange} />);
    expect(screen.getAllByRole("slider").length).toBe(1);
    expect(readout(container)).toBe("Up to €100");
    fireEvent.change(screen.getByLabelText("Price"), { target: { value: "40" } });
    expect(onChange).toHaveBeenCalledWith([0, 1000]);
  });

  it("describes the open ends for assistive tech and draws histogram and ticks", () => {
    const { container } = render(
      <RangeSlider
        {...base}
        defaultValue={[0, 1000]}
        anyMinLabel="No min"
        histogram={[1, 5, 0, 2]}
        ticks={[0, 100, 1000]}
        tickFormat={(t) => "t" + t}
      />,
    );
    expect(screen.getByLabelText("Price minimum").getAttribute("aria-valuetext")).toBe("No min");
    expect(screen.getByLabelText("Price maximum").getAttribute("aria-valuetext")).toBe("No maximum");
    expect(container.querySelectorAll(".pf-hist i").length).toBe(4);
    expect(container.querySelectorAll(".pf-hist i.in").length).toBe(4);
    const ticks = Array.from(container.querySelectorAll(".pf-range-ticks span"));
    expect(ticks.map((t) => t.textContent)).toEqual(["t0", "t100", "t1000"]);
    expect(ticks[0].className).toBe("is-first");
    expect(ticks[2].className).toBe("is-last");
  });

  it("without a format shows plain numbers, and without open ends shows the values", () => {
    render(<RangeSlider min={0} max={10} defaultValue={[2, 8]} openMin={false} openMax={false} label="N" />);
    expect(screen.getByLabelText("N minimum").getAttribute("aria-valuetext")).toBe("2");
    expect(screen.getByLabelText("N maximum").getAttribute("aria-valuetext")).toBe("8");
  });
});

describe("CheckboxList", () => {
  const options = Array.from({ length: 10 }, (_, i) => ({
    value: "v" + i,
    label: "Brand " + i,
    count: i === 3 ? 0 : i,
  }));

  it("cuts the list, shows all on request, and toggles", async () => {
    const onChange = vi.fn();
    render(<CheckboxList options={options} limit={4} onChange={onChange} />);
    expect(screen.getAllByRole("checkbox").length).toBe(4);
    await userEvent.click(screen.getByRole("checkbox", { name: /Brand 1/ }));
    expect(onChange).toHaveBeenLastCalledWith(["v1"]);
    await userEvent.click(screen.getByRole("checkbox", { name: /Brand 1/ }));
    expect(onChange).toHaveBeenLastCalledWith([]);
    await userEvent.click(screen.getByRole("button", { name: "Show all 10" }));
    expect(screen.getAllByRole("checkbox").length).toBe(10);
    expect((screen.getByRole("checkbox", { name: /Brand 3/ }) as HTMLInputElement).disabled).toBe(true);
  });

  it("a selected option with no laptops stays enabled", () => {
    render(<CheckboxList options={options} value={["v3"]} limit={20} />);
    expect((screen.getByRole("checkbox", { name: /Brand 3/ }) as HTMLInputElement).disabled).toBe(false);
  });

  it("searches, and says when nothing matches", async () => {
    render(<CheckboxList options={options} searchable searchPlaceholder="Find a brand" defaultValue={["v0"]} />);
    const box = screen.getByRole("searchbox", { name: "Find a brand" });
    await userEvent.type(box, "brand 7");
    expect(screen.getAllByRole("checkbox").length).toBe(1);
    await userEvent.clear(box);
    await userEvent.type(box, "zzz");
    expect(screen.getByText("No match")).toBeTruthy();
  });

  it("searches with the default label", () => {
    render(<CheckboxList options={[]} searchable />);
    expect(screen.getByRole("searchbox", { name: "Find" })).toBeTruthy();
  });
});

describe("Switch", () => {
  it("flips on its own, shows hint and count, and tells onChange", async () => {
    const onChange = vi.fn();
    render(<Switch label="NFC" hint="Near field" count={1200} onChange={onChange} />);
    const sw = screen.getByRole("switch", { name: "NFC" });
    expect(sw.getAttribute("aria-checked")).toBe("false");
    expect(screen.getByText("Near field")).toBeTruthy();
    expect(screen.getByText("1,200")).toBeTruthy();
    await userEvent.click(sw);
    expect(sw.getAttribute("aria-checked")).toBe("true");
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it("is controlled, and does nothing when disabled", async () => {
    const onChange = vi.fn();
    const { rerender } = render(<Switch label="eSIM" checked={false} onChange={onChange} />);
    await userEvent.click(screen.getByRole("switch"));
    expect(onChange).toHaveBeenCalledWith(true);
    expect(screen.getByRole("switch").getAttribute("aria-checked")).toBe("false");
    rerender(<Switch label="eSIM" checked disabled onChange={onChange} />);
    fireEvent.click(screen.getByRole("switch"));
    expect(onChange).toHaveBeenCalledTimes(1);
  });
});

describe("SegmentedControl", () => {
  const options = [
    { value: "a", label: "A", count: 3 },
    { value: "b", label: "B" },
    { value: "c", label: "C" },
  ];

  it("selects by click and by arrows, wrapping around", async () => {
    const onChange = vi.fn();
    render(<SegmentedControl options={options} label="View" onChange={onChange} />);
    const radios = screen.getAllByRole("radio");
    expect(radios[0].getAttribute("aria-checked")).toBe("true");
    expect(radios[0].title).toBe("3 laptops");
    expect(radios[1].title).toBe("");
    await userEvent.click(radios[2]);
    expect(onChange).toHaveBeenLastCalledWith("c");
    fireEvent.keyDown(radios[2], { key: "ArrowRight" });
    expect(onChange).toHaveBeenLastCalledWith("a");
    fireEvent.keyDown(radios[0], { key: "ArrowUp" });
    expect(onChange).toHaveBeenLastCalledWith("c");
    fireEvent.keyDown(radios[0], { key: "ArrowDown" });
    fireEvent.keyDown(radios[0], { key: "ArrowLeft" });
    fireEvent.keyDown(radios[0], { key: "x" });
    expect(onChange).toHaveBeenCalledTimes(5);
  });

  it("is controlled or starts from defaultValue", () => {
    const { rerender } = render(<SegmentedControl options={options} defaultValue="b" />);
    expect(screen.getAllByRole("radio")[1].getAttribute("aria-checked")).toBe("true");
    rerender(<SegmentedControl options={options} value="c" />);
    expect(screen.getAllByRole("radio")[2].getAttribute("aria-checked")).toBe("true");
  });

  it("copes with no options", () => {
    render(<SegmentedControl options={[]} />);
    expect(screen.queryAllByRole("radio").length).toBe(0);
  });
});

describe("filter panel pieces", () => {
  it("FilterSection folds, and offers a reset only with a summary", async () => {
    const onReset = vi.fn();
    const { rerender } = render(
      <FilterSection title="Price" summary="Up to €400" onReset={onReset}>
        <p>body</p>
      </FilterSection>,
    );
    expect(screen.getByText("Up to €400")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Reset price" }));
    expect(onReset).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: /Price/ }));
    expect(screen.queryByText("body")).toBeNull();
    rerender(
      <FilterSection title="Price" onReset={onReset} defaultOpen>
        <p>body</p>
      </FilterSection>,
    );
    expect(screen.queryByRole("button", { name: "Reset price" })).toBeNull();
    rerender(
      <FilterSection title="Brand" defaultOpen={false}>
        <p>hidden</p>
      </FilterSection>,
    );
    expect(screen.queryByText("hidden")).toBeNull();
  });

  it("FilterField label and note", () => {
    render(
      <FilterField label="Range" note="n">
        <i />
      </FilterField>,
    );
    expect(screen.getByText("Range")).toBeTruthy();
    expect(screen.getByText("n")).toBeTruthy();
    render(
      <FilterField>
        <i />
      </FilterField>,
    );
  });

  it("FilterPanel has a title and a reset", async () => {
    const onReset = vi.fn();
    const { container, rerender } = render(<FilterPanel onReset={onReset}>x</FilterPanel>);
    expect(screen.getByText("Filters")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Reset all" }));
    expect(onReset).toHaveBeenCalled();
    rerender(<FilterPanel title="Mine">x</FilterPanel>);
    expect(screen.getByText("Mine")).toBeTruthy();
    rerender(<FilterPanel title={false}>x</FilterPanel>);
    expect(container.querySelector(".pf-fpanel-head")).toBeNull();
    rerender(
      <FilterPanel title={false} onReset={onReset}>
        x
      </FilterPanel>,
    );
    expect(container.querySelector(".pf-fpanel-head")).toBeTruthy();
  });

  it("ActiveFilters removes one or clears all, and renders nothing when empty", async () => {
    const onRemove = vi.fn(),
      onClear = vi.fn();
    const items = [{ key: "ram", label: "8+ GB RAM" }, { label: "NFC" }];
    const { container, rerender } = render(<ActiveFilters items={items} onRemove={onRemove} onClear={onClear} />);
    await userEvent.click(screen.getByRole("button", { name: "Remove filter 8+ GB RAM" }));
    expect(onRemove).toHaveBeenCalledWith(items[0]);
    await userEvent.click(screen.getByRole("button", { name: "Clear all" }));
    expect(onClear).toHaveBeenCalled();
    rerender(<ActiveFilters items={[]} />);
    expect(container.firstChild).toBeNull();
  });
});

describe("FilterSheet", () => {
  it("is a modal with a scrim, closes on Esc, scrim and button, and traps Tab", async () => {
    mockNarrow(true);
    mockLayout();
    const onClose = vi.fn(),
      onApply = vi.fn(),
      onClear = vi.fn();
    const { container } = render(
      <FilterSheet count={1} onClose={onClose} onApply={onApply} onClear={onClear}>
        <input aria-label="inside" />
      </FilterSheet>,
    );
    const dialog = screen.getByRole("dialog", { name: "Filters" });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(document.body.style.overflow).toBe("hidden");
    expect(document.activeElement).toBe(within(dialog).getByRole("button", { name: "Close filters" }));
    expect(screen.getByRole("button", { name: "Show 1 laptop" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Clear all" }));
    expect(onClear).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Show 1 laptop" }));
    expect(onApply).toHaveBeenCalled();
    // Tab from the last item wraps to the first, and Shift+Tab from the first to the last.
    const apply = screen.getByRole("button", { name: "Show 1 laptop" });
    apply.focus();
    fireEvent.keyDown(apply, { key: "Tab" });
    expect(document.activeElement).toBe(within(dialog).getByRole("button", { name: "Close filters" }));
    fireEvent.keyDown(document.activeElement!, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(apply);
    fireEvent.keyDown(dialog, { key: "a" });
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.click(container.querySelector(".pf-scrim")!);
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("counts: none disables apply, many are formatted", () => {
    const { rerender } = render(<FilterSheet count={0} />);
    expect((screen.getByRole("button", { name: "Show 0 laptops" }) as HTMLButtonElement).disabled).toBe(true);
    rerender(<FilterSheet count={1234} />);
    expect(screen.getByRole("button", { name: "Show 1,234 laptops" })).toBeTruthy();
    rerender(<FilterSheet />);
    expect(screen.getByRole("button", { name: "Show laptops" })).toBeTruthy();
  });

  it("is a plain section, without scrim, when not floating", () => {
    const { container } = render(<FilterSheet floating={false} />);
    expect(container.querySelector(".pf-scrim")).toBeNull();
    expect(screen.getByRole("dialog").getAttribute("aria-modal")).toBeNull();
    expect(screen.queryByRole("button", { name: "Close filters" })).toBeNull();
  });
});
