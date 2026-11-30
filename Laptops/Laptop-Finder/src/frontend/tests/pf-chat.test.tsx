// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  BarChart,
  ChatComposer,
  ChatLauncher,
  ChatMessage,
  ChatPanel,
  ChatQuestion,
  ChatWelcome,
  CompareTable,
} from "@/components/pf";
import { mockLayout, mockNarrow } from "./helpers/pf-dom";

afterEach(cleanup);

describe("ChatLauncher", () => {
  it("is floating by default, and says Ask", () => {
    const { rerender } = render(<ChatLauncher />);
    const b = screen.getByRole("button", { name: "Open the laptop assistant" });
    expect(b.className).toBe("pf-launcher pf-launcher-floating");
    expect(b.textContent).toBe("Ask");
    rerender(
      <ChatLauncher floating={false} className="x">
        Chat
      </ChatLauncher>,
    );
    expect(screen.getByRole("button").className).toBe("pf-launcher x");
    expect(screen.getByRole("button").textContent).toBe("Chat");
  });
});

describe("ChatPanel", () => {
  it("is a side panel on wide screens with a title, actions, close and composer", () => {
    mockNarrow(false);
    mockLayout();
    const onClose = vi.fn();
    render(
      <ChatPanel
        subtitle="Sub"
        onClose={onClose}
        actions={<button>New chat</button>}
        composer={<i data-testid="cmp" />}
      >
        <p>thread</p>
      </ChatPanel>,
    );
    expect(screen.getByRole("complementary", { name: "Laptop assistant" })).toBeTruthy();
    expect(screen.getByText("Laptop assistant")).toBeTruthy();
    expect(screen.getByText("Sub")).toBeTruthy();
    expect(screen.getByTestId("cmp")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Close the assistant" }));
    expect(onClose).toHaveBeenCalled();
  });

  it("is a modal dialog on narrow screens", () => {
    mockNarrow(true);
    mockLayout();
    render(<ChatPanel title="Mine">x</ChatPanel>);
    const d = screen.getByRole("dialog", { name: "Laptop assistant" });
    expect(d.getAttribute("aria-modal")).toBe("true");
    expect(screen.getByText("Mine")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Close the assistant" })).toBeNull();
  });

  it("not floating is a plain complementary section", () => {
    mockNarrow(true);
    render(<ChatPanel floating={false}>x</ChatPanel>);
    expect(screen.getByRole("complementary")).toBeTruthy();
  });
});

describe("ChatWelcome", () => {
  it("shows the title, body and starters", async () => {
    const onStart = vi.fn();
    const starters = [{ label: "Help me choose", hint: "Two questions" }, { label: "Compare" }];
    const { rerender } = render(
      <ChatWelcome title="Hello" starters={starters} onStart={onStart}>
        Body
      </ChatWelcome>,
    );
    expect(screen.getByText("Hello")).toBeTruthy();
    expect(screen.getByText("Body")).toBeTruthy();
    expect(screen.getByText("Two questions")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /Compare/ }));
    expect(onStart).toHaveBeenCalledWith(starters[1]);
    rerender(<ChatWelcome starters={[]} />);
    expect(screen.getByText("What matters most in your next laptop?")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("a starter without onStart does nothing", async () => {
    render(<ChatWelcome starters={[{ label: "x" }]} />);
    await userEvent.click(screen.getByRole("button"));
  });
});

describe("ChatMessage", () => {
  it("renders roles, errors, picks and the typing indicator", () => {
    const { container, rerender } = render(<ChatMessage role="user">hi</ChatMessage>);
    expect(container.querySelector(".pf-msg-user")).toBeTruthy();
    rerender(
      <ChatMessage error picks={<i data-testid="pk" />}>
        oops
      </ChatMessage>,
    );
    expect(container.querySelector(".pf-msg-assistant.pf-msg-error")).toBeTruthy();
    expect(screen.getByTestId("pk")).toBeTruthy();
    rerender(<ChatMessage typing>never shown</ChatMessage>);
    expect(screen.getByLabelText("Assistant is typing")).toBeTruthy();
    expect(screen.queryByText("never shown")).toBeNull();
  });
});

describe("ChatQuestion: range", () => {
  const range = { stops: [0, 100, 1000], format: (n: number) => "€" + n, label: "Budget" };

  it("starts open, sends the range with its words", async () => {
    const onAnswer = vi.fn();
    render(
      <ChatQuestion
        question="Budget?"
        kind="range"
        range={{ ...range, answer: ([a, b]) => `${a}-${b}` }}
        onAnswer={onAnswer}
      />,
    );
    fireEvent.change(screen.getByLabelText("Budget maximum"), { target: { value: "20" } });
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(onAnswer).toHaveBeenCalledWith([0, 100], "0-100");
    expect(screen.getByRole("button", { name: "Sent" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Budget maximum"), { target: { value: "40" } });
    expect((screen.getByLabelText("Budget maximum") as HTMLInputElement).value).toBe("20");
  });

  it("starts from the given default, joins with a dash when no words are given, and uses min/max", async () => {
    const onAnswer = vi.fn();
    render(
      <ChatQuestion question="q" kind="range" range={{ ...range, defaultValue: [100, 1000] }} onAnswer={onAnswer} />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(onAnswer).toHaveBeenCalledWith([100, 1000], "100–1000");
    cleanup();
    render(<ChatQuestion question="q" kind="range" range={{ min: 2, max: 9, label: "N" }} onAnswer={onAnswer} />);
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(onAnswer).toHaveBeenLastCalledWith([2, 9], "2–9");
  });

  it("Skip sends nothing but calls onSkip, and a restored answer is locked", async () => {
    const onSkip = vi.fn();
    const { rerender } = render(<ChatQuestion question="q" kind="range" range={range} onSkip={onSkip} />);
    await userEvent.click(screen.getByRole("button", { name: "Skip" }));
    expect(onSkip).toHaveBeenCalled();
    expect((screen.getByRole("button", { name: "Sent" }) as HTMLButtonElement).disabled).toBe(true);
    rerender(<ChatQuestion question="q" kind="range" range={range} done />);
    expect(screen.queryByRole("button", { name: "Skip" })).toBeNull();
  });

  it("works without onAnswer", async () => {
    render(<ChatQuestion question="q" kind="range" range={range} />);
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
  });
});

describe("ChatQuestion: choice", () => {
  const options = [
    { value: "a", label: "Apple", hint: "red" },
    { value: "b", label: "Banana" },
  ];

  it("single: needs a pick, then sends its label", async () => {
    const onAnswer = vi.fn();
    render(<ChatQuestion question="Fruit?" kind="choice" options={options} onAnswer={onAnswer} name="f" />);
    const send = screen.getByRole("button", { name: "Send" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    expect(screen.getByText("red")).toBeTruthy();
    await userEvent.click(screen.getByRole("radio", { name: /Banana/ }));
    expect(send.disabled).toBe(false);
    await userEvent.click(send);
    expect(onAnswer).toHaveBeenCalledWith("b", "Banana");
  });

  it("multiple: toggles, joins the labels, and falls back to the value for an unknown one", async () => {
    const onAnswer = vi.fn();
    render(<ChatQuestion question="Fruit?" kind="choice" options={options} multiple onAnswer={onAnswer} />);
    await userEvent.click(screen.getByRole("checkbox", { name: /Apple/ }));
    await userEvent.click(screen.getByRole("checkbox", { name: /Banana/ }));
    await userEvent.click(screen.getByRole("checkbox", { name: /Apple/ }));
    await userEvent.click(screen.getByRole("checkbox", { name: /Apple/ }));
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(onAnswer).toHaveBeenCalledWith(["b", "a"], "Banana, Apple");
  });

  it("without a choice cannot send, and a locked one cannot be changed", () => {
    render(<ChatQuestion question="q" kind="choice" options={options} multiple done onSkip={() => {}} />);
    expect((screen.getByRole("checkbox", { name: /Apple/ }) as HTMLInputElement).disabled).toBe(true);
  });

  it("a multiple choice with no pick cannot send", () => {
    render(<ChatQuestion question="q" kind="choice" options={options} multiple />);
    expect((screen.getByRole("button", { name: "Send" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("CompareTable", () => {
  const laptops = [
    { brand: "A", name: "One", href: "/a", image: "/a.jpg" },
    { brand: "B", name: "Two", href: "/b" },
    { brand: "C", name: "Three", href: "/c" },
  ];

  it("marks the single best value, high or low, and not a tie or a missing one", () => {
    const { container } = render(
      <CompareTable
        laptops={laptops}
        note="Notes"
        rows={[
          { label: "Battery", values: ["4,000", "5,000", null], raw: [4000, 5000, null], better: "high" },
          { label: "Weight", values: ["190 g", "170 g", ""], raw: [190, 170, null], better: "low" },
          { label: "Tie", values: ["1", "1", "0"], raw: [1, 1, 0], better: "high" },
          { label: "Lonely", values: ["1", null, null], raw: [1, null, null], better: "high" },
          { label: "Unranked", values: ["x", "y", "z"] },
          { label: "No raw", values: ["x", "y", "z"], better: "low" },
        ]}
      />,
    );
    const best = Array.from(container.querySelectorAll("td.is-best")).map((c) => c.textContent);
    expect(best).toEqual(["5,000higher", "170 glower"]);
    expect(screen.getByText("higher")).toBeTruthy();
    expect(screen.getByText("lower")).toBeTruthy();
    expect(screen.getAllByText("Not listed").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText("Notes")).toBeTruthy();
  });

  it("opens a laptop through onOpen", () => {
    const onOpen = vi.fn();
    render(<CompareTable laptops={laptops} rows={[]} onOpen={onOpen} />);
    fireEvent.click(screen.getByRole("link", { name: "B Two" }));
    expect(onOpen).toHaveBeenCalledWith(laptops[1], expect.anything());
  });

  it("copes with nothing", () => {
    render(<CompareTable laptops={undefined as never} rows={undefined as never} />);
    expect(screen.getByRole("region", { name: "Comparison" })).toBeTruthy();
  });
});

describe("BarChart", () => {
  it("draws bars from zero against the largest value, with the title, the values and the note", () => {
    const { container } = render(
      <BarChart
        title="Average price by brand"
        note="Lowest price on idealo.it"
        bars={[
          { label: "Apple", value: 800, display: "€800" },
          { label: "Fairphone", value: 400, display: "€400" },
          { label: "Tiny", value: 1, display: "€1" },
          { label: "Free", value: 0, display: "€0" },
        ]}
      />,
    );
    expect(screen.getByText("Average price by brand").tagName).toBe("FIGCAPTION");
    const widths = Array.from(container.querySelectorAll<HTMLElement>(".pf-bars-track i")).map((i) => i.style.width);
    expect(widths).toEqual(["100%", "50%", "1%", "0%"]); // a tiny value still shows; zero shows nothing
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Apple€800",
      "Fairphone€400",
      "Tiny€1",
      "Free€0",
    ]);
    expect(screen.getByTitle("Fairphone")).toBeTruthy();
    expect(screen.getByText("Lowest price on idealo.it")).toBeTruthy();
  });

  it("copes with nothing", () => {
    const { container } = render(<BarChart title="Empty" bars={undefined as never} />);
    expect(container.querySelectorAll("li").length).toBe(0);
    expect(container.querySelector(".pf-bars-note")).toBeNull();
  });
});

describe("ChatComposer", () => {
  it("sends trimmed text on Enter or the button, clears, and ignores Shift+Enter and empty", async () => {
    const onSend = vi.fn();
    render(<ChatComposer onSend={onSend} />);
    const box = screen.getByRole("textbox", { name: "Message the assistant" }) as HTMLTextAreaElement;
    const send = screen.getByRole("button", { name: "Send" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    await userEvent.type(box, "  hello  ");
    await userEvent.keyboard("{Shift>}{Enter}{/Shift}");
    expect(onSend).not.toHaveBeenCalled();
    await userEvent.click(send);
    expect(onSend).toHaveBeenLastCalledWith("hello");
    expect(box.value).toBe("");
    await userEvent.type(box, "again{Enter}");
    expect(onSend).toHaveBeenLastCalledWith("again");
    await userEvent.type(box, "   {Enter}");
    expect(onSend).toHaveBeenCalledTimes(2);
  });

  it("is controlled, shows suggestions, and is disabled while busy", async () => {
    const onSend = vi.fn(),
      onChange = vi.fn();
    const { rerender } = render(
      <ChatComposer
        value="typed"
        onChange={onChange}
        onSend={onSend}
        suggestions={["Cheaper", "Smaller"]}
        placeholder="Ask"
      />,
    );
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).placeholder).toBe("Ask");
    await userEvent.click(screen.getByRole("button", { name: "Cheaper" }));
    expect(onSend).toHaveBeenCalledWith("Cheaper");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(onSend).toHaveBeenLastCalledWith("typed");
    expect(onChange).toHaveBeenLastCalledWith("");
    rerender(<ChatComposer value="typed" disabled onSend={onSend} suggestions={["Cheaper"]} />);
    expect((screen.getByRole("button", { name: "Cheaper" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter" });
    expect(onSend).toHaveBeenCalledTimes(2);
  });

  it("starts from defaultValue and copes with no onSend", async () => {
    render(<ChatComposer defaultValue="x" />);
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
  });
});
