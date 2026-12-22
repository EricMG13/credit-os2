import { useEffect, useRef, type MouseEvent, type ReactNode, type RefObject } from "react";
import { Tab, TabList, TabPanel, Tabs } from "react-aria-components";
import type { SessionReply } from "./api";
import { DraftsList } from "./DraftsList";
import { QueryNotices } from "./QueryNotices";
import type { InspectorTab } from "./workbenchTypes";

const PANE =
  "w-[min(340px,40%)] shrink-0 overflow-y-auto border-l border-border-subtle bg-surface-card p-3";
const TAB =
  "cursor-pointer rounded-md px-2 py-1.5 text-small outline-focus focus-visible:outline-2 " +
  "selected:bg-[var(--cs-accent-soft)] selected:text-[var(--cs-accent)]";
const TABS = [
  ["activity", "Activity & Workflow"],
  ["context", "Context & Files"],
  ["sources", "Sources"],
] as const;

function sourceGroups(messages: SessionReply["messages"]) {
  const groups = new Map<string, { href: string; names: Set<string>; metadata: string[] }>();
  for (const message of messages) {
    if (message.role !== "assistant" || message.draft) continue;
    for (const { run, source, asOf } of message.cites) {
      const key = JSON.stringify([run, asOf]);
      const group = groups.get(key) ?? {
        href: run ? `/report/${encodeURIComponent(run)}` : "",
        names: new Set<string>(),
        metadata: [run ?? "", asOf ?? ""].filter(Boolean),
      };
      group.names.add(source);
      groups.set(key, group);
    }
  }
  return [...groups];
}

export function InspectorPane(p: {
  id?: string;
  tab: InspectorTab | null;
  setTab: (tab: InspectorTab) => void;
  session: SessionReply | null;
  workflow?: ReactNode;
  files?: ReactNode;
  onActivity: (activeId: string | null) => void;
  onNavigate: (path: string) => void;
  onClose: () => void;
  returnFocusRef?: RefObject<HTMLElement | null>;
}) {
  const { tab, session, onActivity } = p;
  const activity = useRef<HTMLDivElement>(null);
  const sid = session?.id;
  useEffect(() => {
    const node = activity.current;
    if (!node) return;
    const check = () => {
      onActivity(node.childElementCount > 0 ? (sid ?? null) : null);
    };
    const observer = new MutationObserver(check);
    observer.observe(node, { childList: true });
    check();
    return () => {
      observer.disconnect();
    };
  }, [sid, onActivity]);

  function follow(event: MouseEvent<HTMLAnchorElement>) {
    if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    p.onNavigate(event.currentTarget.pathname);
  }
  function close() {
    p.onClose();
    p.returnFocusRef?.current?.focus();
  }
  const sources = sourceGroups(session?.messages ?? []);
  const memory = session?.memoryNotice;
  const hasMemory = memory && (memory.activeCount > 0 || memory.privatePartExists);
  const reads = session?.adminReads ?? [];
  const reloadKey = (session?.rev ?? 0) + (session?.lastSeq ?? 0);
  return (
      <aside id={p.id} aria-label="Chat inspector" hidden={tab === null} className={PANE}>
        <button type="button" className="cs-util-btn mb-2" onClick={close}>
          Close inspector
        </button>
        <Tabs
          selectedKey={tab ?? "activity"}
          onSelectionChange={(key) => {
            if (key === "activity" || key === "context" || key === "sources") p.setTab(key);
          }}
        >
          <TabList aria-label="Inspector views" className="mb-3 flex flex-wrap gap-1">
            {TABS.map(([key, label]) => (
              <Tab key={key} id={key} className={TAB}>
                {label}
              </Tab>
            ))}
          </TabList>
          <TabPanel
            id="activity"
            shouldForceMount
            className={({ isInert }) => (isInert ? "hidden" : "grid gap-3")}
          >
            <div ref={activity} className="peer grid gap-3">
              {p.workflow}
              {sid && <QueryNotices sessionId={sid} reloadKey={reloadKey} />}
              {sid && <DraftsList sessionId={sid} reloadKey={reloadKey} />}
            </div>
            <p className="hidden text-small peer-empty:block">No activity yet.</p>
          </TabPanel>
          <TabPanel id="context" className="grid gap-3 text-small wrap-anywhere">
            <div className="peer empty:hidden flex flex-col gap-3">
              {hasMemory && (
                <p>
                  <a href="/iq/memory" className="cs-quiet-link" onClick={follow}>
                    Memory
                  </a>{" "}
                  · {memory.activeCount}{" "}
                  {memory.activeCount === 1 ? "active entry" : "active entries"}
                </p>
              )}
              {memory?.privatePartExists && session?.label === "public" && (
                <p>Private memory exists and is not loaded in a public chat.</p>
              )}
              {p.files}
              {reads.length > 0 && (
                <>
                  <h3 className="text-xs font-medium text-text-secondary">Admin reads</h3>
                  <ul aria-label="Admin reads">
                    {reads.map(({ name, at, reason }, index) => (
                      <li key={index}>
                        {name} · <time dateTime={at}>{at}</time> · {reason}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
            <p className="hidden peer-empty:block text-sm text-text-tertiary">
              No context or files yet.
            </p>
          </TabPanel>
          <TabPanel id="sources" className="grid gap-2 text-small wrap-anywhere">
            {sources.length === 0 && <p>No sources yet.</p>}
            {sources.map(([key, { href, names, metadata }]) => {
              const label = [...names, ...metadata].join(" · ");
              return href ? (
                <a key={key} href={href} className="cs-quiet-link" onClick={follow}>
                  {label}
                </a>
              ) : (
                <p key={key}>{label}</p>
              );
            })}
          </TabPanel>
        </Tabs>
      </aside>
  );
}
