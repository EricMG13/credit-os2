import { useEffect, useRef, type MouseEvent, type ReactNode, type RefObject } from "react";
import { Tab, TabList, TabPanel, Tabs } from "react-aria-components";
import { Badge } from "@/components/base/badges/badges";
import { useResource } from "../connected/useResource";
import { isRefusedTurn, type MessageReply, type SessionTranscriptReply } from "./api";
import { listSkills } from "./apiV2";
import { DraftsList } from "./DraftsList";
import { QueryNotices } from "./QueryNotices";
import type { InspectorTab } from "./workbenchTypes";

const PANE =
  "w-[min(340px,40%)] min-w-0 shrink-0 overflow-x-hidden overflow-y-auto border-l border-border-subtle bg-surface-card p-3";
const TAB =
  "cursor-pointer rounded-md px-2 py-1.5 text-xs whitespace-nowrap " +
  "outline-focus focus-visible:outline-2 " +
  "selected:bg-[var(--cs-accent-soft)] selected:text-[var(--cs-accent)]";
const TABS = [
  ["activity", "Activity & Workflow"],
  ["context", "Context & Files"],
  ["sources", "Sources"],
] as const;

const loadSkills = (signal: AbortSignal) => listSkills({ signal });

function MethodCatalogue() {
  const { value, error, retry } = useResource(loadSkills);
  if (error)
    return (
      <p className="text-small">
        Could not load skills.{" "}
        <button type="button" className="cs-quiet-link" onClick={retry}>
          Retry
        </button>
      </p>
    );
  if (!value?.verifiedMethods) return null;
  return (
    <section aria-label="Methods and skills" className="cs-ops-card grid gap-3 text-small">
      <h3 className="font-semibold">Methods and skills</h3>
      {value.verifiedMethods.length > 0 && (
        <ul className="grid gap-2">
          {value.verifiedMethods.map((method) => {
            const withheld = !method.callable || method.verificationStatus === "withheld";
            const verified =
              method.label === "verified" && method.verificationStatus === "verified";
            return (
              <li key={method.id} className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0 wrap-anywhere">
                  <p className="font-medium capitalize">{method.name.replace(/[-_]/gu, " ")}</p>
                  <p className="text-caption text-text-small-strong">{method.pluginName}</p>
                </div>
                <Badge size="sm" color={withheld ? "gray" : verified ? "success" : "warning"}>
                  {withheld ? "Withheld" : verified ? "Verified method" : "Unverified"}
                </Badge>
              </li>
            );
          })}
        </ul>
      )}
      {value.skills.length > 0 && (
        <details className="border-t border-border-subtle pt-2" open>
          <summary className="cursor-pointer font-medium">Stage skills</summary>
          <ul className="mt-2 grid max-h-64 gap-2 overflow-y-auto">
            {value.skills.map((skill) => {
              const callable = skill.catalogKind
                ? skill.catalogKind === "callable"
                : skill.available;
              return (
                <li key={skill.id} className="flex flex-wrap items-center justify-between gap-2">
                  <span className="min-w-0 wrap-anywhere">{skill.name}</span>
                  <Badge size="sm" color={callable ? "sky" : "gray"}>
                    {callable ? "Callable" : "Catalogue"}
                  </Badge>
                </li>
              );
            })}
          </ul>
        </details>
      )}
    </section>
  );
}

function sourceGroups(messages: readonly MessageReply[]) {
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
  preview?: boolean;
  tab: InspectorTab | null;
  setTab: (tab: InspectorTab) => void;
  session: SessionTranscriptReply | null;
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
  const sources = sourceGroups(
    (session?.messages ?? []).filter((message): message is MessageReply => !isRefusedTurn(message)),
  );
  const memory = session?.memoryNotice;
  const hasMemory = memory && (memory.activeCount > 0 || memory.privatePartExists);
  const reads = session?.adminReads ?? [];
  const reloadKey = (session?.rev ?? 0) + (session?.lastSeq ?? 0);
  return (
    <aside
      id={p.id}
      aria-label={p.preview ? undefined : "Chat inspector"}
      hidden={tab === null}
      className={p.preview ? "p-3" : PANE}
    >
      {!p.preview && (
        <button type="button" className="cs-util-btn mb-2" onClick={close}>
          Close inspector
        </button>
      )}
      <Tabs
        selectedKey={tab ?? "activity"}
        onSelectionChange={(key) => {
          if (key === "activity" || key === "context" || key === "sources") p.setTab(key);
        }}
      >
        <TabList
          aria-label="Inspector views"
          className={p.preview ? "hidden" : "mb-3 flex gap-1 overflow-x-auto p-1"}
        >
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
          {tab === "activity" && <MethodCatalogue />}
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
                <h3 className="text-caption font-medium text-text-small-strong">Admin reads</h3>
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
          <p className="hidden text-small peer-empty:block">No context or files yet.</p>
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
