import { useEffect, useRef, useState, type MouseEvent, type SyntheticEvent } from "react";
import { useResource } from "../connected/useResource";
import { listSessions, renameSession, type SessionReply, type SessionSummary } from "./api";

const DAYS = ["Today", "Yesterday", "Previous 7 days", "Older"] as const;
const OPEN = "flex w-[260px] shrink-0 flex-col gap-3 border-r border-border-subtle p-3";
const ACTIVE_ROW = "aria-[current=page]:bg-[var(--cs-accent-soft)]";
type Rename = (id: string, title: string) => void;

export function SessionTitle(p: { id: string; title: string; onRename: Rename; inline?: true }) {
  const [state, setState] = useState<"closed" | "editing" | "saving" | "failed">("closed");
  const input = useRef<HTMLInputElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const restore = useRef(false);
  const editing = state !== "closed";
  useEffect(() => {
    if (editing) input.current?.focus();
    else if (restore.current) {
      restore.current = false;
      trigger.current?.focus();
    }
  }, [editing]);

  function save(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const title = input.current?.value.trim();
    if (state === "saving" || !title) return;
    setState("saving");
    void renameSession(p.id, title).then(
      (result) => {
        setState("closed");
        p.onRename(result.id, result.title);
      },
      () => {
        setState("failed");
      },
    );
  }
  return editing ? (
    <form
      onSubmit={save}
      className="flex min-w-0 flex-wrap items-center gap-1"
      onKeyDownCapture={(event) => {
        if (event.key !== "Escape" || event.nativeEvent.isComposing || state === "saving") return;
        event.preventDefault();
        event.stopPropagation();
        setState("closed");
      }}
    >
      <input
        ref={input}
        aria-label="Chat title"
        className="cs-util-btn min-w-0 flex-1"
        defaultValue={p.title}
        maxLength={120}
        required
        readOnly={state === "saving"}
      />
      <button type="submit" className="cs-util-btn" disabled={state === "saving"}>
        Save
      </button>
      <button
        type="button"
        className="cs-util-btn"
        disabled={state === "saving"}
        onClick={() => {
          setState("closed");
        }}
      >
        Cancel
      </button>
      {state === "failed" && <p role="alert">Could not rename this chat.</p>}
    </form>
  ) : (
    <button
      ref={trigger}
      type="button"
      className="cs-util-btn min-w-0"
      aria-label={p.inline ? `Rename ${p.title}` : undefined}
      title="Rename chat"
      onClick={() => {
        restore.current = true;
        setState("editing");
      }}
    >
      <span className="truncate">{p.inline ? "Rename" : p.title}</span>
    </button>
  );
}

export function SessionSidebar(p: {
  id?: string;
  open: boolean;
  activeId?: string | null;
  session: SessionReply | null;
  onClose: () => void;
  onNavigate: (path: string) => void;
  onRenamed: Rename;
  refreshKey?: number;
}) {
  const { activeId, refreshKey, session, onNavigate } = p;
  const [search, setSearch] = useState("");
  const { value, error, retry } = useResource(listSessions, { keepPreviousValue: true });
  const last = useRef({ activeId, refreshKey });
  useEffect(() => {
    if (last.current.activeId === activeId && last.current.refreshKey === refreshKey) return;
    last.current = { activeId, refreshKey };
    retry();
  }, [activeId, refreshKey, retry]);
  useEffect(() => {
    if (error) console.warn("Failed to load IQ sessions", error);
  }, [error]);

  function openChat(event: MouseEvent<HTMLAnchorElement>) {
    if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    onNavigate(event.currentTarget.pathname);
  }
  function renamed(id: string, title: string) {
    p.onRenamed(id, title);
    retry();
  }
  const query = search.trim().toLowerCase();
  const today = new Date();
  const cutoffs = [0, 1, 7].map((days) =>
    new Date(today.getFullYear(), today.getMonth(), today.getDate() - days).getTime(),
  );
  const groups = new Map(DAYS.map((day) => [day, [] as (SessionSummary & { title: string })[]]));
  for (const row of value?.sessions ?? []) {
    const activeTitle = session && row.id === session.id ? session.title : null;
    const title = activeTitle ?? row.title ?? row.preview ?? "Untitled chat";
    if (![title, row.preview ?? ""].some((text) => text.toLowerCase().includes(query))) continue;
    const at = Date.parse(row.updatedAt ?? row.createdAt);
    const day = DAYS[cutoffs.findIndex((cutoff) => at >= cutoff)] ?? "Older";
    groups.get(day)?.push({ ...row, title });
  }
  const visible = [...groups].filter(([, items]) => items.length > 0);

  return (
    <nav id={p.id} aria-label="Chat sessions" className={p.open ? OPEN : "hidden"} hidden={!p.open}>
      <div className="flex items-center justify-between gap-2">
        <a href="/iq" className="cs-primary-cta" onClick={openChat}>
          + New chat
        </a>
        <button type="button" className="cs-util-btn" onClick={p.onClose}>
          Close chats
        </button>
      </div>
      <input
        type="search"
        aria-label="Search chats"
        className="cs-util-btn"
        placeholder="Search chats"
        onChange={(event) => {
          setSearch(event.target.value);
        }}
      />
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto">
        {error && <p role="alert">Could not load chats.</p>}
        {!error && value && visible.length === 0 && (
          <p className="text-small">{query ? "No matching chats." : "No chats yet."}</p>
        )}
        {visible.map(([day, items]) => (
          <section key={day}>
            <h2 className="px-2 text-caption font-semibold text-text-small-strong">{day}</h2>
            {items.map(({ id, title, label }) => (
              <div key={id} className="flex min-w-0 items-center gap-1">
                <a
                  href={`/iq/s/${encodeURIComponent(id)}`}
                  aria-current={id === activeId ? "page" : undefined}
                  className={`min-w-0 flex-1 truncate rounded-lg p-2 text-small ${ACTIVE_ROW}`}
                  onClick={openChat}
                >
                  {title}
                </a>
                {label === "private" && <span className="text-caption">Private</span>}
                <SessionTitle id={id} title={title} inline onRename={renamed} />
              </div>
            ))}
          </section>
        ))}
      </div>
      <div className="flex justify-between border-t border-border-subtle px-2 pt-3 text-small">
        <a href="/iq/memory" className="cs-quiet-link" onClick={openChat}>
          Memory
        </a>
        <a href="/iq/admin" className="cs-quiet-link" onClick={openChat}>
          IQ Admin
        </a>
      </div>
    </nav>
  );
}
