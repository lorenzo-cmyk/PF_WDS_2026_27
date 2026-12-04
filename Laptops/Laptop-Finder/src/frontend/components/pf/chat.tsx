"use client";
// ChatLauncher, ChatPanel, ChatWelcome, ChatMessage, ChatQuestion, CompareTable, BarChart, ChatComposer,
// ported from design/bundle.reference.js: same markup, classes and behaviour.
import { useRef, useState } from "react";
import { cx, icons, linkProps, useNarrow, useOverlay } from "./base";
import { Button, Chip, RangeSlider } from "./controls";
import { Plate } from "./laptop";
import type {
  BarChartProps,
  ChatComposerProps,
  ChatLauncherProps,
  ChatMessageProps,
  ChatPanelProps,
  ChatQuestionProps,
  ChatWelcomeProps,
  CompareRow,
  CompareTableProps,
} from "./types";

export function ChatLauncher({ floating, className, children, ...rest }: ChatLauncherProps) {
  return (
    <button
      type="button"
      {...rest}
      className={cx("pf-launcher", floating !== false && "pf-launcher-floating", className)}
      aria-label="Open the laptop assistant"
    >
      {icons.laptop()}
      <span>{children || "Ask"}</span>
    </button>
  );
}

export function ChatPanel(p: ChatPanelProps) {
  const ref = useRef<HTMLElement>(null),
    floating = p.floating !== false,
    narrow = useNarrow();
  // Narrow screens: a modal dialog. Wide ones: a side panel, not modal; Esc still closes it.
  useOverlay(ref, { active: floating, modal: floating && narrow, onClose: p.onClose });
  const modal = floating && narrow;
  return (
    <section
      ref={ref}
      className={cx("pf-chat", floating && "pf-chat-floating", p.className)}
      role={modal ? "dialog" : "complementary"}
      aria-modal={modal ? true : undefined}
      aria-label="Laptop assistant"
      tabIndex={-1}
    >
      <header className="pf-chat-head">
        <span className="pf-avatar">{icons.laptop()}</span>
        <div className="pf-chat-title">
          <div>{p.title || "Laptop assistant"}</div>
          {p.subtitle ? <div className="pf-chat-sub">{p.subtitle}</div> : null}
        </div>
        {p.actions}
        {p.onClose ? (
          <button type="button" className="pf-chat-close" aria-label="Close the assistant" onClick={p.onClose}>
            {icons.x()}
          </button>
        ) : null}
      </header>
      <div className="pf-chat-thread" role="log" aria-live="polite" aria-relevant="additions">
        {p.children}
      </div>
      {p.composer ? <div className="pf-chat-foot">{p.composer}</div> : null}
    </section>
  );
}

export function ChatWelcome(p: ChatWelcomeProps) {
  return (
    <div className={cx("pf-welcome", p.className)}>
      <span className="pf-avatar pf-avatar-lg">{icons.laptop()}</span>
      <h2 className="pf-welcome-title">{p.title || "What matters most in your next laptop?"}</h2>
      {p.children ? <p className="pf-welcome-body">{p.children}</p> : null}
      {p.starters && p.starters.length ? (
        <div className="pf-welcome-starters">
          {p.starters.map((s, i) => (
            <button key={i} type="button" className="pf-starter" onClick={() => p.onStart?.(s)}>
              <span className="pf-starter-label">{s.label}</span>
              {s.hint ? <span className="pf-starter-hint">{s.hint}</span> : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function ChatMessage(p: ChatMessageProps) {
  const user = p.role === "user";
  return (
    <div className={cx("pf-msg", user ? "pf-msg-user" : "pf-msg-assistant", p.error && "pf-msg-error", p.className)}>
      <div className="pf-msg-body">
        <div className="pf-bubble">
          {p.typing ? (
            <span className="pf-typing" aria-label="Assistant is typing">
              <i />
              <i />
              <i />
            </span>
          ) : (
            p.children
          )}
        </div>
        {p.picks ? <div className="pf-msg-picks">{p.picks}</div> : null}
      </div>
    </div>
  );
}

export function ChatQuestion(p: ChatQuestionProps) {
  const [v, setV] = useState<unknown>(
    p.kind === "range"
      ? p.range!.defaultValue || [
          p.range!.min ?? p.range!.stops![0],
          p.range!.max ?? p.range!.stops![p.range!.stops!.length - 1],
        ]
      : p.multiple
        ? []
        : null,
  );
  const [sent, setSent] = useState(false);
  const done = sent || !!p.done;
  function answer() {
    const text =
      p.kind === "range"
        ? p.range!.answer
          ? p.range!.answer(v as [number, number])
          : (v as number[]).join("–")
        : p.multiple
          ? (v as string[]).map((x) => p.options!.find((o) => o.value === x)?.label || x).join(", ")
          : (p.options!.find((o) => o.value === v) || { label: "" }).label;
    setSent(true);
    p.onAnswer?.(v, text);
  }
  const ready = p.kind === "range" ? true : p.multiple ? (v as string[]).length > 0 : v != null;
  return (
    <div className={cx("pf-ask", done && "is-done", p.className)}>
      <p className="pf-ask-q">{p.question}</p>
      {p.kind === "range" ? (
        <RangeSlider
          {...p.range}
          value={v as [number, number]}
          onChange={(nv) => {
            if (!done) setV(nv);
          }}
        />
      ) : (
        <div className="pf-ask-opts" role={p.multiple ? "group" : "radiogroup"} aria-label={p.question}>
          {p.options!.map((o) => {
            const on = p.multiple ? (v as string[]).includes(o.value) : v === o.value;
            return (
              <label key={o.value} className={cx("pf-ask-opt", on && "is-on")}>
                <input
                  type={p.multiple ? "checkbox" : "radio"}
                  name={p.name || "q"}
                  checked={on}
                  disabled={done}
                  onChange={() =>
                    setV(
                      p.multiple
                        ? on
                          ? (v as string[]).filter((x) => x !== o.value)
                          : (v as string[]).concat([o.value])
                        : o.value,
                    )
                  }
                />
                <span>
                  <span className="pf-ask-label">{o.label}</span>
                  {o.hint ? <span className="pf-ask-hint">{o.hint}</span> : null}
                </span>
              </label>
            );
          })}
        </div>
      )}
      <div className="pf-ask-foot">
        {p.onSkip ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setSent(true);
              p.onSkip!();
            }}
            disabled={done}
          >
            Skip
          </Button>
        ) : null}
        <Button variant="primary" size="sm" onClick={answer} disabled={!ready || done}>
          {done ? "Sent" : "Send"}
        </Button>
      </div>
    </div>
  );
}

function best(r: CompareRow): number {
  if (!r.better || !r.raw) return -1;
  const vals = r.raw.filter((x): x is number => x != null);
  if (vals.length < 2) return -1;
  const target = r.better === "low" ? Math.min(...vals) : Math.max(...vals);
  const hits = r.raw.filter((x) => x === target).length;
  return hits === 1 ? r.raw.indexOf(target) : -1;
}

export function CompareTable(p: CompareTableProps) {
  const laptops = p.laptops || [],
    rows = p.rows || [];
  return (
    <div className={cx("pf-compare", p.className)} role="region" aria-label="Comparison" tabIndex={0}>
      <table>
        <thead>
          <tr>
            <td />
            {laptops.map((ph, i) => (
              <th key={i} scope="col">
                <a
                  {...linkProps(
                    { href: ph.href, onOpen: p.onOpen && ((e) => p.onOpen!(ph, e)) },
                    "pf-compare-phone",
                    ph.brand + " " + ph.name,
                  )}
                >
                  <Plate image={ph.image} brand={ph.brand} className="pf-plate-xs" />
                  <span>
                    <span className="pf-card-brand">{ph.brand}</span>
                    <span className="pf-table-name">{ph.name}</span>
                  </span>
                </a>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const b = best(r);
            return (
              <tr key={r.label}>
                <th scope="row">{r.label}</th>
                {r.values.map((v, i) => (
                  <td key={i} className={i === b ? "is-best" : undefined}>
                    {v == null || v === "" ? <span className="pf-card-missing">Not listed</span> : v}
                    {i === b ? <span className="pf-best">{r.better === "low" ? "lower" : "higher"}</span> : null}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
      {p.note ? <p className="pf-compare-note">{p.note}</p> : null}
    </div>
  );
}

export function BarChart(p: BarChartProps) {
  const bars = p.bars || [],
    top = Math.max(...bars.map((b) => b.value), 0);
  return (
    <figure className={cx("pf-bars", p.className)}>
      <figcaption className="pf-bars-title">{p.title}</figcaption>
      <ol className="pf-bars-list">
        {bars.map((b, i) => {
          const w = top > 0 && b.value > 0 ? Math.max(1, (b.value / top) * 100) : 0;
          return (
            <li key={i} className="pf-bars-row">
              <span className="pf-bars-label" title={b.label}>
                {b.label}
              </span>
              <span className="pf-bars-track" aria-hidden>
                <i style={{ width: w + "%" }} />
              </span>
              <span className="pf-bars-value">{b.display}</span>
            </li>
          );
        })}
      </ol>
      {p.note ? <p className="pf-bars-note">{p.note}</p> : null}
    </figure>
  );
}

export function ChatComposer(p: ChatComposerProps) {
  const [own, setOwn] = useState(p.defaultValue || "");
  const value = p.value != null ? p.value : own;
  const ta = useRef<HTMLTextAreaElement>(null);
  function set(v: string) {
    if (p.value == null) setOwn(v);
    p.onChange?.(v);
    // A growing text field, up to the stylesheet's max-height.
    const el = ta.current;
    if (el) {
      el.style.height = "auto";
      el.style.height = el.scrollHeight + "px";
    }
  }
  function send() {
    const v = value.trim();
    if (!v || p.disabled) return;
    p.onSend?.(v);
    set("");
  }
  return (
    <div className={cx("pf-composer", p.className)}>
      {p.suggestions && p.suggestions.length ? (
        <div className="pf-suggest">
          {p.suggestions.map((s, i) => (
            <Chip key={i} disabled={p.disabled} onClick={() => p.onSend?.(s)}>
              {s}
            </Chip>
          ))}
        </div>
      ) : null}
      <div className="pf-composer-box">
        <textarea
          ref={ta}
          rows={1}
          value={value}
          placeholder={p.placeholder || "What do you need in a laptop?"}
          aria-label="Message the assistant"
          data-autofocus
          onChange={(e) => set(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
        />
        <button
          type="button"
          className="pf-icon-btn"
          aria-label="Send"
          disabled={p.disabled || !value.trim()}
          onClick={send}
        >
          {icons.send()}
        </button>
      </div>
      {p.footnote ? (
        <p className="pf-composer-note">
          <span>AI model:</span>
          <code title={p.footnote}>{p.footnote}</code>
        </p>
      ) : null}
    </div>
  );
}
