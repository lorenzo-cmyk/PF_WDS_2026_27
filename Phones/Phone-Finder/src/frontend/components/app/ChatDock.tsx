"use client";
// The assistant on every page: the volt launcher, and the panel with the thread.
// Phones: full screen, modal; tapping a phone closes the panel and opens its datasheet.
// Laptops: docked right (400px), not modal; the datasheet opens beside it.
import { useEffect, useRef, type MouseEvent } from "react";
import { useRouter } from "next/navigation";
import {
  BarChart,
  Button,
  ChatComposer,
  ChatLauncher,
  ChatMessage,
  ChatPanel,
  ChatQuestion,
  ChatWelcome,
  CompareTable,
  NetworkCombos,
  PhoneCard,
  PhoneTable,
  VersionsCard,
  SpecMeter,
  useNarrow,
  type Starter,
} from "@/components/pf";
import { rangeText, SLIDERS, DEFAULTS } from "@/lib/filters";
import { COLUMNS } from "./Catalogue";
import { useChat, type ThreadItem } from "./ChatProvider";

export function ChatDock() {
  const chat = useChat();
  const router = useRouter();
  const narrow = useNarrow();
  const end = useRef<HTMLDivElement>(null);

  // Keep the newest message in view.
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [chat.items, chat.open]);

  function openPhone(href: string, e?: MouseEvent) {
    e?.preventDefault();
    if (narrow) chat.setOpen(false);
    router.push(href);
  }

  const size = chat.catalogueSize != null ? chat.catalogueSize.toLocaleString("en") : null;
  const starters: Starter[] = [
    chat.page
      ? { label: "Tell me about the " + chat.page.name, hint: "Its key values, from our datasheet" }
      : { label: "Help me choose", hint: "Two questions, then three phones that fit" },
    { label: "Best battery for my budget", hint: "The biggest batteries in your price range" },
    { label: "Compare two phones", hint: "Side by side, the better value marked" },
  ];
  const lastQuestionOpen = (() => {
    const l = chat.items[chat.items.length - 1];
    return l?.kind === "question" && !l.answered;
  })();

  // Closing the chat returns focus to the launcher. The overlay can't record it as the opener:
  // the launcher is hidden as the panel opens, which drops its focus.
  const wasOpen = useRef(chat.open);
  useEffect(() => {
    if (wasOpen.current && !chat.open && (!document.activeElement || document.activeElement === document.body)) {
      document.querySelector<HTMLElement>(".pf-launcher")?.focus({ preventScroll: true });
    }
    wasOpen.current = chat.open;
  }, [chat.open]);
  // The launcher stays mounted, hidden while the chat is open.
  const launcher = (
    <ChatLauncher onClick={() => chat.setOpen(true)} style={chat.open ? { display: "none" } : undefined} />
  );
  if (!chat.open) return launcher;

  return (
    <>
      {launcher}
      <ChatPanel
        subtitle={size ? `Answers from our catalogue of ${size} phones` : "Answers from our catalogue"}
        onClose={() => chat.setOpen(false)}
        actions={
          chat.items.length ? (
            <Button variant="ghost" size="sm" onClick={chat.reset}>
              New chat
            </Button>
          ) : null
        }
        composer={
          <ChatComposer
            onSend={chat.sendText}
            disabled={chat.busy}
            suggestions={lastQuestionOpen || chat.busy ? [] : chat.suggestions}
            placeholder="What do you need in a phone?"
            footnote={chat.mode === "llm" ? chat.model : null}
          />
        }
      >
        {chat.items.length === 0 ? (
          <ChatWelcome starters={starters} onStart={(s) => chat.sendText(s.label)}>
            {(size ? `I answer from our catalogue of ${size} phones.` : "I answer from our catalogue.") +
              (chat.mode === "stub" ? " This is a demo for now: I understand only a few requests, like these." : "")}
          </ChatWelcome>
        ) : null}
        {chat.items.map((it) => (
          <Item key={it.id} it={it} openPhone={openPhone} />
        ))}
        <div ref={end} />
      </ChatPanel>
    </>
  );
}

const CHAT_COLUMNS = COLUMNS.filter((c) => ["released", "price", "battery", "screen", "weight"].includes(c.key));

function Item({ it, openPhone }: { it: ThreadItem; openPhone: (href: string, e?: MouseEvent) => void }) {
  const chat = useChat();
  if (it.kind === "user") return <ChatMessage role="user">{it.text}</ChatMessage>;
  if (it.kind === "compare") {
    return (
      <CompareTable
        phones={it.data.phones}
        rows={it.data.rows}
        note={it.data.note}
        onOpen={(ph, e) => openPhone(ph.href!, e)}
      />
    );
  }
  if (it.kind === "chart") return <BarChart title={it.data.title} bars={it.data.bars} note={it.data.note} />;
  if (it.kind === "table") {
    return (
      <PhoneTable
        columns={CHAT_COLUMNS}
        onOpen={(r, e) => openPhone(r.href!, e)}
        rows={it.data.items.map((r) => ({
          href: r.href,
          brand: r.brand,
          name: r.name,
          image: r.image,
          cells: r.cells,
        }))}
      />
    );
  }
  if (it.kind === "meter") {
    const { brand, name, slug: _s, type: _t, ...m } = it.data;
    return (
      <div>
        <p className="app-count">{brand + " " + name}</p>
        <SpecMeter {...m} />
      </div>
    );
  }
  if (it.kind === "combos") {
    return (
      <div>
        <p className="app-count">{it.data.brand + " " + it.data.name}</p>
        <NetworkCombos capabilities={it.data.capabilities} />
      </div>
    );
  }
  if (it.kind === "versions") {
    // A phone's versions on idealo.it, as under its datasheet's price; the name opens the datasheet.
    const d = it.data;
    return (
      <VersionsCard
        brand={d.brand}
        name={d.name}
        href={d.href}
        onOpen={(e) => openPhone(d.href, e)}
        versions={d.versions}
      />
    );
  }
  if (it.kind === "question") {
    const q = it.q;
    if (q.kind === "range" && q.range) {
      const field = q.range.field;
      const base = SLIDERS[field];
      const d = DEFAULTS[field] as [number, number];
      const hist = chat.facets?.[field]?.bins;
      return (
        <ChatQuestion
          question={q.question}
          kind="range"
          done={it.answered}
          range={{
            ...base,
            histogram: hist,
            defaultValue: q.range.value,
            answer: (v) => sentence(rangeText(v, d, base.format!) || base.anyLabel || "Any"),
          }}
          onAnswer={(v, text) => chat.answer(q, v, text, it.id)}
          onSkip={() => chat.answer(q, d, base.anyLabel || "Any", it.id)}
        />
      );
    }
    return (
      <ChatQuestion
        question={q.question}
        kind="choice"
        options={q.options}
        multiple={q.multiple}
        name={it.id}
        done={it.answered}
        onAnswer={(v, text) => chat.answer(q, v, text, it.id)}
        onSkip={() => chat.answer(q, q.multiple ? [] : null, "Skip", it.id)}
      />
    );
  }
  const picks = it.picks?.length ? (
    <>
      {it.picks.map((p) => {
        const c = chat.cards[p.slug];
        return c ? (
          <PhoneCard
            key={p.slug}
            {...c}
            price={p.version ? `${p.version.price} (${p.version.label})` : c.price}
            compact
            note={p.note}
            onOpen={(e) => openPhone(c.href, e)}
          />
        ) : (
          <PhoneCard key={p.slug} brand="" name="" loading />
        );
      })}
      {it.more ? (
        <div>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => openPhone(it.more!.href)}
          >{`Show all ${it.more.count.toLocaleString("en")} in the catalogue`}</Button>
        </div>
      ) : null}
    </>
  ) : null;
  return (
    <>
      <ChatMessage typing={it.typing && !it.text} error={!!it.error} picks={picks}>
        {it.text}
      </ChatMessage>
      {it.error && it.retry ? (
        <div>
          <Button size="sm" onClick={() => chat.retry(it.id)}>
            Try again
          </Button>
        </div>
      ) : null}
    </>
  );
}

/** "€200–€500" -> "Between €200 and €500"; "Up to €500" stays. */
function sentence(s: string): string {
  const m = s.match(/^(.+)–(.+)$/);
  return m ? `Between ${m[1]} and ${m[2]}` : s;
}
