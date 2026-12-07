"use client";

// Past conversations with the agents, searchable. Opening one shows every message and the steps the agent took.
import { MessagesSquare } from "lucide-react";
import { useState } from "react";
import { Markdown, SearchInput } from "@/components/platform/kit";
import { Badge, Card, Drawer, EmptyState, ErrorState, SkeletonRows } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useBrainSearch, useSession, useSessions } from "@/lib/brain-api";
import { scopeLabel } from "@/lib/brain-types";
import { useDebounced } from "@/lib/hooks";
import { ago, dateTime } from "@/lib/format";
import { useScopeOptions } from "./scopes";
import { ActionChips, StepList } from "./steps";

function SessionDrawer({ id, onClose, names }: { id: string | null; onClose: () => void; names: Record<string, string> }) {
  const session = useSession(id);
  if (!id) return null;
  return (
    <Drawer open onClose={onClose} width="w-[640px]" title={session.data?.session.title || "Conversation"}>
      {session.isPending ? (
        <SkeletonRows rows={6} />
      ) : session.isError ? (
        <p className="text-[13px] text-bad">{errorMessage(session.error)}</p>
      ) : (
        <div className="space-y-3">
          <p className="text-[12px] text-muted">
            {scopeLabel(session.data.session.scope, names)} · started {dateTime(session.data.session.created_at)}
          </p>
          {session.data.messages.map((m) =>
            m.role === "user" ? (
              <div key={m.id} className="flex justify-end">
                <p className="max-w-[85%] rounded-xl rounded-br-sm bg-accent-soft px-3 py-2 text-[13px] whitespace-pre-wrap text-ink">{m.content}</p>
              </div>
            ) : m.role === "assistant" ? (
              <div key={m.id} className="max-w-[95%]">
                <div className="rounded-xl rounded-bl-sm border border-line bg-surface-2 px-3 py-2">
                  <Markdown text={m.content || "(no answer)"} className="text-[13px] text-ink" />
                </div>
                <ActionChips actions={m.actions ?? []} />
                <StepList steps={m.steps ?? []} />
              </div>
            ) : (
              <p key={m.id} className="rounded-lg border border-line px-3 py-2 font-mono text-[11.5px] whitespace-pre-wrap text-muted">
                {m.role}: {m.content}
              </p>
            ),
          )}
          {!session.data.messages.length ? <p className="text-[12.5px] text-muted">No messages.</p> : null}
        </div>
      )}
    </Drawer>
  );
}

export function ConversationsTab() {
  const [q, setQ] = useState("");
  const term = useDebounced(q, 300);
  const sessions = useSessions();
  const search = useBrainSearch(term);
  const scopes = useScopeOptions();
  const [openId, setOpenId] = useState<string | null>(null);
  const searching = term.trim().length >= 2;

  return (
    <div className="space-y-4">
      <SearchInput value={q} onChange={setQ} placeholder="Search everything said in past conversations…" className="max-w-md" />
      {searching ? (
        search.isPending ? (
          <SkeletonRows rows={4} />
        ) : search.isError ? (
          <ErrorState error={search.error} onRetry={() => search.refetch()} />
        ) : !search.data.length ? (
          <p className="text-[13px] text-muted">Nothing found for &ldquo;{term.trim()}&rdquo;.</p>
        ) : (
          <Card>
            <ul className="divide-y divide-line">
              {search.data.map((h, i) => (
                <li key={`${h.session_id}-${h.message_id ?? i}`}>
                  <button type="button" onClick={() => setOpenId(h.session_id)} className="w-full px-4 py-3 text-left hover:bg-surface-2">
                    <p className="text-[12px] text-muted">
                      {h.title || "Conversation"}
                      {h.scope ? ` · ${scopeLabel(h.scope, scopes.names)}` : ""}
                      {h.created_at ? ` · ${ago(h.created_at)}` : ""}
                      {h.role ? ` · ${h.role}` : ""}
                    </p>
                    <p className="mt-0.5 line-clamp-2 text-[13px] text-ink">{h.snippet}</p>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        )
      ) : sessions.isPending ? (
        <SkeletonRows rows={5} />
      ) : sessions.isError ? (
        <ErrorState error={sessions.error} onRetry={() => sessions.refetch()} />
      ) : !sessions.data.length ? (
        <Card>
          <EmptyState
            icon={<MessagesSquare aria-hidden />}
            title="No conversations yet"
            body="Open a room or an agent and use “Ask …” to talk to it. Every conversation is kept here and can be searched."
          />
        </Card>
      ) : (
        <Card>
          <ul className="divide-y divide-line">
            {sessions.data.map((s) => (
              <li key={s.id}>
                <button type="button" onClick={() => setOpenId(s.id)} className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-surface-2">
                  <span className="min-w-0">
                    <span className="block truncate text-[13px] font-medium text-ink">{s.title || "Conversation"}</span>
                    <span className="text-[12px] text-muted">{scopeLabel(s.scope, scopes.names)}</span>
                  </span>
                  <span className="flex shrink-0 items-center gap-2">
                    {typeof s.message_count === "number" ? <Badge>{s.message_count} messages</Badge> : null}
                    <span className="text-[12px] text-muted">{ago(s.updated_at ?? s.created_at)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <SessionDrawer id={openId} onClose={() => setOpenId(null)} names={scopes.names} />
    </div>
  );
}
