import { Edit03, LayoutLeft, MessageSquare01, Plus, SearchLg } from "@untitledui/icons";
import { useCallback, useEffect, useEffectEvent, useLayoutEffect, useRef, useState } from "react";
import type { MouseEvent, RefObject, SyntheticEvent } from "react";
import { useResource } from "../connected/useResource";
import {
  listSessions,
  renameSession,
  type SessionTranscriptReply,
  type SessionSummary,
} from "./api";
import { redactSidebarSessions } from "./eventReducer";

const DAYS = ["Today", "Yesterday", "Previous 7 days", "Older"] as const;
const OPEN = "flex w-[260px] shrink-0 flex-col gap-3 border-r border-border-subtle p-3";
const ACTIVE_ROW = "aria-[current=page]:bg-[var(--cs-accent-soft)]";
const SIDEBAR_INPUT =
  "w-full min-w-0 rounded-md border border-border-control bg-bg-primary px-2.5 py-1.5 " +
  "text-sm text-text-primary placeholder:text-placeholder";
const NOTE_FILTERS = [
  { status: "draft", label: "My Drafts" },
  { status: "in_review", label: "Review Due" },
  { status: "published", label: "Published" },
] as const;
const NOTE_FOCUS =
  "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus";
type NoteFilter = (typeof NOTE_FILTERS)[number]["status"];
type SidebarNote = {
  id: number;
  title: string;
  status: NoteFilter | "superseded" | "withdrawn";
  stale?: boolean;
  staleSummary?: string;
};
type Rename = (id: string, title: string) => void;
type EditState = "idle" | "closed" | "saved" | "edit" | "saving" | "failed" | "blank";
type TitleProps = {
  id: string;
  title: string;
  onRename: Rename;
  inline?: true;
  revealRename?: boolean;
  searchInputRef?: RefObject<HTMLInputElement | null>;
};

export function SessionTitle(p: TitleProps) {
  return <TitleEditor key={p.id} {...p} />;
}

function TitleEditor({ id, title, onRename, inline, revealRename, searchInputRef }: TitleProps) {
  const [state, setState] = useState<EditState>("idle");
  const input = useRef<HTMLInputElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const mounted = useRef(false);
  const bodyFocus = useRef(false);
  function focusInside() {
    const focus = document.activeElement;
    if (!focus) return false;
    if (focus === trigger.current || input.current?.form?.contains(focus)) return true;
    return bodyFocus.current && focus === document.body;
  }
  const restoreSearchFocus = useEffectEvent(() => {
    if (focusInside()) searchInputRef?.current?.focus();
  });
  useLayoutEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      restoreSearchFocus();
    };
  }, []);
  useLayoutEffect(() => {
    if (state === "edit") input.current?.focus();
    // Focus can move again between save settlement and this commit.
    if (state === "closed" || (state === "saved" && document.activeElement === document.body)) {
      trigger.current?.focus();
    }
    if (state !== "saving") {
      bodyFocus.current = false;
      return;
    }
    const onDown = (e: PointerEvent) => {
      if (!(e.target instanceof Node) || !input.current?.form?.contains(e.target))
        bodyFocus.current = false;
    };
    document.addEventListener("pointerdown", onDown, true);
    return () => {
      document.removeEventListener("pointerdown", onDown, true);
    };
  }, [state]);

  function save(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (state === "saving") return;
    const nextTitle = input.current?.value.trim();
    if (!nextTitle) {
      setState("blank");
      input.current?.focus();
      return;
    }
    const active = document.activeElement;
    bodyFocus.current = active !== input.current && event.currentTarget.contains(active);
    setState("saving");
    void renameSession(id, nextTitle).then(
      (result) => {
        if (!mounted.current) return;
        setState(focusInside() ? "saved" : "idle");
        onRename(result.id, result.title);
      },
      (error: unknown) => {
        console.warn("Failed to rename IQ session", error);
        if (!mounted.current) return;
        if (focusInside()) input.current?.focus();
        setState("failed");
      },
    );
  }
  return state !== "idle" && state !== "closed" && state !== "saved" ? (
    <form
      onSubmit={save}
      noValidate
      className="flex basis-full min-w-0 flex-wrap items-center gap-1"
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
        className={SIDEBAR_INPUT}
        defaultValue={title}
        maxLength={120}
        required
        readOnly={state === "saving"}
        onFocus={() => {
          bodyFocus.current = false;
        }}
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
      {state === "blank" && <p role="alert">Enter a chat title.</p>}
    </form>
  ) : (
    <button
      ref={trigger}
      type="button"
      className={
        revealRename
          ? `absolute end-0 top-0 grid size-9 place-items-center rounded-md text-text-small-strong opacity-0 hover:bg-surface-subtle group-hover:opacity-100 group-focus-within:opacity-100 motion-safe:transition-opacity pointer-coarse:opacity-100 ${NOTE_FOCUS}`
          : "cs-util-btn max-w-full"
      }
      aria-label={inline ? "Rename chat" : undefined}
      title="Rename chat"
      onClick={() => {
        setState("edit");
      }}
    >
      {revealRename ? (
        <Edit03 aria-hidden="true" className="size-4" />
      ) : (
        <span className="truncate">{inline ? "Rename" : title}</span>
      )}
    </button>
  );
}

type SessionSidebarProps = {
  id?: string;
  open: boolean;
  workspace?: boolean;
  compact?: boolean;
  onSearch?: () => void;
  workspaceSearchRef?: RefObject<HTMLInputElement | null>;
  activeId?: string | null;
  session: SessionTranscriptReply | null;
  onClose: () => void;
  onNavigate: (path: string) => void;
  onRenamed: Rename;
  refreshKey?: number;
  entitlementKey?: number;
  withheldSessionIds?: ReadonlySet<string>;
  notes?: readonly SidebarNote[];
  onSelectNote?: (noteId: number) => void;
  activeNoteId?: number | null;
};

function SidebarNotes({
  notes,
  activeNoteId,
  onSelectNote,
}: Pick<SessionSidebarProps, "activeNoteId" | "onSelectNote"> & {
  notes: readonly SidebarNote[];
}) {
  const [filter, setFilter] = useState<NoteFilter>("draft");
  const groups: Record<NoteFilter, SidebarNote[]> = { draft: [], in_review: [], published: [] };
  for (const note of notes) {
    if (note.status === "superseded" || note.status === "withdrawn") continue;
    groups[note.status].push(note);
  }
  const filtered = groups[filter];

  return (
    <div className="space-y-2">
      <div
        role="group"
        aria-label="Research note filters"
        className={
          "grid grid-cols-3 gap-1 rounded-ds-md border border-border-hairline " +
          "bg-surface-subtle p-1"
        }
      >
        {NOTE_FILTERS.map(({ status, label }) => (
          <button
            key={status}
            type="button"
            aria-pressed={status === filter}
            className={
              "flex min-h-8 min-w-8 flex-col items-center justify-center rounded-ds-sm " +
              "border border-transparent px-1 text-caption font-medium text-text-small-strong " +
              "hover:bg-surface-card aria-pressed:border-border-hairline " +
              `aria-pressed:bg-surface-card ${NOTE_FOCUS}`
            }
            onClick={() => {
              setFilter(status);
            }}
          >
            <span>{label}</span> <span className="tabular-nums">{groups[status].length}</span>
          </button>
        ))}
      </div>
      {filtered.length > 0 ? (
        <ul aria-label="Research notes">
          {filtered.map((note) => (
            <li key={note.id}>
              <button
                type="button"
                aria-current={note.id === activeNoteId ? true : undefined}
                disabled={!onSelectNote}
                className={
                  "flex min-h-8 w-full items-center gap-2 rounded-ds-sm p-2 text-start " +
                  "text-small text-text-small-strong enabled:hover:bg-surface-subtle " +
                  `aria-[current=true]:bg-surface-selected ${NOTE_FOCUS}`
                }
                onClick={() => {
                  onSelectNote?.(note.id);
                }}
              >
                <span className="min-w-0 flex-1 wrap-anywhere">{note.title}</span>{" "}
                {note.stale && (
                  <span
                    title={note.staleSummary}
                    className={
                      "shrink-0 rounded-ds-xs bg-pastel-amber-fill px-1 text-caption " +
                      "text-pastel-amber-ink"
                    }
                  >
                    Review suggested{" "}
                    {note.staleSummary && <span className="sr-only">{note.staleSummary}</span>}
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-2 text-small text-text-small-strong">No notes in this view</p>
      )}
    </div>
  );
}

export function SessionSidebar(p: SessionSidebarProps) {
  const { activeId, refreshKey, entitlementKey, session, onNavigate } = p;
  const [search, setSearch] = useState("");
  const localSearchRef = useRef<HTMLInputElement>(null);
  const searchInputRef = p.workspaceSearchRef ?? localSearchRef;
  const load = useCallback(
    async () => ({
      ...(await listSessions()),
      activeId,
      refreshKey,
      entitlementKey,
    }),
    [activeId, refreshKey, entitlementKey],
  );
  const { value, error, retry } = useResource(load, { keepPreviousValue: true });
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
  const withheldIds = new Set(p.withheldSessionIds);
  if (
    activeId &&
    entitlementKey &&
    (value?.activeId !== activeId || value.entitlementKey !== entitlementKey)
  )
    withheldIds.add(activeId);
  const sessions = redactSidebarSessions(value?.sessions ?? [], withheldIds);
  const activeTitle =
    activeId && p.withheldSessionIds?.has(activeId) && session?.titleSource !== "user"
      ? null
      : session?.title;
  for (const row of sessions) {
    const title =
      (row.id === session?.id ? activeTitle : null) ?? row.title ?? row.preview ?? "Untitled chat";
    if (![title, row.preview ?? ""].some((text) => text.toLowerCase().includes(query))) continue;
    const at = Date.parse(row.updatedAt ?? row.createdAt);
    const day = DAYS[cutoffs.findIndex((cutoff) => at >= cutoff)] ?? "Older";
    groups.get(day)?.push({ ...row, title });
  }
  const visible = [...groups].filter(([, items]) => items.length > 0);
  const pinned = p.workspace && p.notes?.find((note) => note.id === session?.ideaId);
  const notes = pinned ? p.notes?.filter((note) => note.id !== pinned.id) : p.notes;
  if (p.compact) {
    const active = sessions.find(({ id }) => id === activeId);
    const title = activeTitle ?? active?.title ?? active?.preview ?? "Current research";
    const target =
      "relative flex size-10 shrink-0 items-center justify-center rounded-md hover:bg-surface-subtle " +
      "before:pointer-events-none before:absolute before:start-full before:z-30 before:ms-1 " +
      "before:hidden before:w-max before:max-w-48 before:rounded before:bg-surface-inverse before:px-2 " +
      "before:py-1 before:text-caption before:text-white before:content-[attr(aria-label)] " +
      "hover:before:block focus-visible:before:block " +
      NOTE_FOCUS;
    return (
      <nav
        id={p.id}
        aria-label="Chat sessions"
        className="grid content-start justify-items-center gap-2 border-r border-border-subtle py-3"
      >
        <button
          type="button"
          className={target}
          aria-label="Expand research navigation"
          title="Expand research navigation"
          onClick={p.onSearch}
        >
          <LayoutLeft aria-hidden="true" className="size-4" />
        </button>
        <a
          href="/iq"
          className={target}
          aria-label="New research"
          title="New research"
          onClick={openChat}
        >
          <Plus aria-hidden="true" className="size-4" />
        </a>
        <button
          type="button"
          className={target}
          aria-label="Search research"
          title="Search research"
          aria-keyshortcuts="Control+K Meta+K /"
          onClick={p.onSearch}
        >
          <SearchLg aria-hidden="true" className="size-4" />
        </button>
        {activeId && (
          <a
            href={`/iq/s/${encodeURIComponent(activeId)}`}
            aria-current="page"
            aria-label={title}
            title={title}
            className={`${target} ${ACTIVE_ROW}`}
            onClick={openChat}
          >
            <MessageSquare01 aria-hidden="true" className="size-4" />
          </a>
        )}
      </nav>
    );
  }

  return (
    <nav
      id={p.id}
      aria-label="Chat sessions"
      className={p.open ? (p.workspace ? `${OPEN} w-full!` : OPEN) : "hidden"}
      hidden={!p.open}
    >
      <div
        className={p.workspace ? "flex flex-col gap-2" : "flex items-center justify-between gap-2"}
      >
        <a href="/iq" className="cs-primary-cta" onClick={openChat}>
          {p.workspace ? "New research" : "+ New chat"}
        </a>
        <button
          type="button"
          className={p.workspace ? "cs-util-btn justify-center gap-1.5" : "cs-util-btn"}
          aria-label={p.workspace ? "Collapse research navigation" : undefined}
          onClick={p.onClose}
        >
          {p.workspace && <LayoutLeft aria-hidden="true" className="size-4" />}
          {p.workspace ? "Collapse" : "Close chats"}
        </button>
      </div>
      <input
        ref={searchInputRef}
        type="search"
        aria-label={p.workspace ? "Search research" : "Search chats"}
        className={SIDEBAR_INPUT}
        placeholder={p.workspace ? "Search research" : "Search chats"}
        value={search}
        onChange={(event) => {
          setSearch(event.target.value);
        }}
      />
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto">
        {pinned && (
          <button
            type="button"
            className="cs-util-btn max-w-full wrap-anywhere"
            onClick={p.onSelectNote?.bind(null, pinned.id)}
          >
            Pinned note · {pinned.title}
          </button>
        )}
        {notes && notes.length > 0 && (
          <SidebarNotes notes={notes} activeNoteId={p.activeNoteId} onSelectNote={p.onSelectNote} />
        )}
        {error && <p role="alert">Could not load chats.</p>}
        {!error && value && visible.length === 0 && (
          <p className="text-small">{query ? "No matching chats." : "No chats yet."}</p>
        )}
        {p.workspace && visible.length > 0 && (
          <h2 className="text-small font-semibold">Recent sessions</h2>
        )}
        {visible.map(([day, items]) => (
          <section key={day}>
            <h2 className="px-2 text-caption font-semibold text-text-small-strong">{day}</h2>
            <ul>
              {items.map(({ id, title, label, withheld }) => {
                const canRename =
                  !withheld && !withheldIds.has(id) && !(id === session?.id && session.withheld);
                return (
                  <li
                    key={id}
                    className={`flex flex-wrap items-center gap-1.5 ${p.workspace ? "group relative" : ""}`}
                  >
                    <div
                      className={
                        p.workspace
                          ? `flex min-w-0 flex-1 items-center gap-1.5${canRename ? " pe-10" : ""}`
                          : "contents"
                      }
                    >
                      <a
                        href={`/iq/s/${encodeURIComponent(id)}`}
                        title={title}
                        aria-current={id === activeId ? "page" : undefined}
                        className={`min-w-0 flex-1 truncate rounded-lg p-2 text-small ${ACTIVE_ROW}`}
                        onClick={openChat}
                      >
                        {title}
                      </a>
                      {label === "private" && (
                        <span className="shrink-0 text-caption">Private</span>
                      )}
                    </div>
                    {canRename && (
                      <SessionTitle
                        {...{ id, title, searchInputRef }}
                        inline
                        revealRename={p.workspace}
                        onRename={renamed}
                      />
                    )}
                  </li>
                );
              })}
            </ul>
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
