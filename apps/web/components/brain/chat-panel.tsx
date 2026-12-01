"use client";

// Talk to a room or an agent. Every answer comes from the backend chat agent, which works with real tools (start a
// run, read the last run, read the keyword map or leads, remember something, use a skill); the steps it took are
// shown under the answer. Nothing is simulated here.
import { MessagesSquare, Plus, Send } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Markdown } from "@/components/platform/kit";
import { Button, Card, Textarea, cn } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useChat } from "@/lib/brain-api";
import type { ChatAction, ChatStep } from "@/lib/brain-types";
import { ActionChips, StepList } from "./steps";

interface ChatLine {
  id: string;
  role: "user" | "assistant" | "error";
  text: string;
  steps?: ChatStep[];
  actions?: ChatAction[];
}

let lineSeq = 0;
const nextLineId = () => `line-${++lineSeq}`;

function TypingDots() {
  return (
    <span className="inline-flex items-center gap-1" aria-label="Thinking" role="status">
      {[0, 150, 300].map((delay) => (
        <span key={delay} className="size-1.5 animate-bounce rounded-full bg-muted motion-reduce:animate-none" style={{ animationDelay: `${delay}ms` }} />
      ))}
    </span>
  );
}

export function ChatPanel({ scope, title, suggestions }: { scope: string; title: string; suggestions?: string[] }) {
  const [lines, setLines] = useState<ChatLine[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const chat = useChat();
  const listRef = useRef<HTMLDivElement>(null);

  // A new room / agent starts a new conversation.
  useEffect(() => {
    setLines([]);
    setSessionId(null);
  }, [scope]);

  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [lines, chat.isPending]);

  const send = (text: string) => {
    const message = text.trim();
    if (!message || chat.isPending) return;
    setLines((l) => [...l, { id: nextLineId(), role: "user", text: message }]);
    setDraft("");
    chat.mutate(
      { scope, message, session_id: sessionId },
      {
        onSuccess: (r) => {
          setSessionId(r.session_id);
          setLines((l) => [...l, { id: nextLineId(), role: "assistant", text: r.reply, steps: r.steps ?? [], actions: r.actions ?? [] }]);
        },
        onError: (e) => setLines((l) => [...l, { id: nextLineId(), role: "error", text: errorMessage(e) }]),
      },
    );
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send(draft);
    }
  };

  const reset = () => {
    setLines([]);
    setSessionId(null);
    setDraft("");
  };

  return (
    <Card className="flex flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
        <div className="flex min-w-0 items-center gap-2">
          <MessagesSquare className="size-4 shrink-0 text-muted" aria-hidden />
          <h2 className="truncate text-[13.5px] font-semibold text-ink">{title}</h2>
        </div>
        {lines.length ? (
          <Button size="xs" variant="ghost" icon={<Plus className="size-3.5" />} onClick={reset} disabled={chat.isPending}>
            New conversation
          </Button>
        ) : null}
      </div>

      <div ref={listRef} className="max-h-[440px] min-h-[180px] flex-1 space-y-3 overflow-y-auto px-4 py-3" aria-live="polite">
        {!lines.length ? (
          <div className="py-2">
            <p className="text-[12.5px] text-ink-2">
              Ask what it did, start work, or teach it something to remember. It uses the same tools and approvals as its runs.
            </p>
            {suggestions?.length ? (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {suggestions.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => send(s)}
                    disabled={chat.isPending}
                    className="rounded-lg border border-line bg-surface-2 px-2.5 py-1.5 text-left text-[12px] text-ink-2 transition-colors hover:border-line-strong hover:text-ink disabled:opacity-50"
                  >
                    {s}
                  </button>
                ))}
              </div>
            ) : null}
          </div>
        ) : (
          lines.map((l) =>
            l.role === "user" ? (
              <div key={l.id} className="flex justify-end">
                <p className="max-w-[85%] rounded-xl rounded-br-sm bg-accent-soft px-3 py-2 text-[13px] whitespace-pre-wrap text-ink">{l.text}</p>
              </div>
            ) : l.role === "error" ? (
              <div key={l.id} className="rounded-lg border border-bad/30 bg-bad-soft px-3 py-2 text-[12.5px] text-bad" role="alert">
                Could not answer: {l.text}
              </div>
            ) : (
              <div key={l.id} className="max-w-[95%]">
                <div className="rounded-xl rounded-bl-sm border border-line bg-surface-2 px-3 py-2">
                  <Markdown text={l.text || "(no answer)"} className="text-[13px] text-ink" />
                </div>
                <ActionChips actions={l.actions ?? []} />
                <StepList steps={l.steps ?? []} />
              </div>
            ),
          )
        )}
        {chat.isPending ? (
          <div className="inline-flex items-center gap-2 rounded-xl border border-line bg-surface-2 px-3 py-2 text-[12px] text-muted">
            <TypingDots /> Working on it…
          </div>
        ) : null}
      </div>

      <form
        className="flex items-end gap-2 border-t border-line p-3"
        onSubmit={(e) => {
          e.preventDefault();
          send(draft);
        }}
      >
        <Textarea
          rows={2}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKey}
          placeholder="Type a message · Enter to send, Shift+Enter for a new line"
          aria-label={title}
          className={cn("min-h-[44px] resize-none")}
        />
        <Button type="submit" variant="primary" size="md" icon={<Send className="size-3.5" />} loading={chat.isPending} disabled={!draft.trim()}>
          Send
        </Button>
      </form>
    </Card>
  );
}
