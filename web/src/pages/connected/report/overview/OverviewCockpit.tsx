import { useEffect, useState, type MouseEvent } from "react";
import { CreditSnapshotReview, type Review } from "../../export/recommendationReview";
import type { QueryPayload } from "../../workbench/workbenchTypes";

type SignalSnapshot = Pick<QueryPayload, "signalState" | "signalStories">;
const EMPTY: SignalSnapshot = { signalState: null, signalStories: {} };
const STATES = new Set(["ok", "empty", "stale", "locked", "disconnected", "disabled"]);
const LINK =
  "inline-flex min-h-8 min-w-8 items-center justify-between gap-2 rounded-ds-sm px-2 py-1 text-small font-medium text-text-link outline-focus hover:bg-surface-subtle focus-visible:outline-2 focus-visible:outline-offset-2";

function focusDeliverable(id: string) {
  const cur: unknown = window.history.state;
  const base: Record<string, unknown> =
    typeof cur === "object" && cur !== null && !Array.isArray(cur) ? { ...cur } : {};
  if (id) base.reportDeliverableFocusId = id;
  else delete base.reportDeliverableFocusId;
  window.history.replaceState(base, "", window.location.href);
}

async function readSignal(issuerKey: string, signal: AbortSignal): Promise<SignalSnapshot> {
  const filter = { op: "eq", field: "issuer.key", value: issuerKey };
  const body = JSON.stringify({ filter, page: { offset: 0, limit: 1 }, includeUnverified: true });
  const res = await fetch("/connected/coverage/query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
    cache: "no-store",
    signal,
  });
  if (!res.ok) return EMPTY;
  const p = ((await res.json()) as { data?: Partial<QueryPayload> } | null)?.data;
  const st = p?.signalState;
  const s = typeof st === "string" && STATES.has(st) ? (st as QueryPayload["signalState"]) : null;
  if (!s) return EMPTY;
  const stories = p?.signalStories;
  const grp = stories && Object.hasOwn(stories, issuerKey) ? stories[issuerKey] : undefined;
  return { signalState: s, signalStories: grp ? { [issuerKey]: grp } : {} };
}

/** Fail-open read of the issuer's read-only Signal projection (<= 250 ms caller deadline). */
export function useIssuerSignal(issuerKey: string | null | undefined): SignalSnapshot {
  const [fetched, setFetched] = useState<{ key: string; data: SignalSnapshot } | null>(null);
  useEffect(() => {
    if (!issuerKey || typeof fetch !== "function") return;
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => {
      ctrl.abort();
    }, 250);
    readSignal(issuerKey, ctrl.signal)
      .then((data) => {
        setFetched({ key: issuerKey, data });
      })
      .catch((error: unknown) => {
        if (!ctrl.signal.aborted) {
          console.warn("Scoped signal projection unavailable on Overview", error);
          setFetched({ key: issuerKey, data: EMPTY });
        }
      })
      .finally(() => {
        window.clearTimeout(timer);
      });
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [issuerKey]);
  return issuerKey && fetched?.key === issuerKey ? fetched.data : EMPTY;
}

type RailProps = {
  workbookAvailable: boolean;
  options: readonly { id: string; name: string }[];
  recommendationReview?: Review;
  onDeliverable?: (id: string) => void;
};

export function ResourcesRail({
  workbookAvailable,
  options,
  recommendationReview,
  onDeliverable,
}: RailProps) {
  const items = [
    ...(workbookAvailable ? [{ id: "credit-snapshot", name: "Credit Snapshot", tag: "HTML" }] : []),
    ...options.map((o) => ({ ...o, tag: "Print" })),
    { id: "", name: "Open Deliverables", tag: "→" },
  ];
  const onPick = (id: string) => (event: MouseEvent<HTMLAnchorElement>) => {
    // A modified or non-primary click opens the link elsewhere and this tab does not navigate.
    const plain =
      event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
    const pick = plain ? id : "";
    focusDeliverable(pick);
    onDeliverable?.(pick);
  };
  return (
    <nav
      aria-label="Resources & downloads"
      className="grid min-w-0 gap-3 rounded-ds-lg border border-border-subtle bg-surface-card p-5"
    >
      <h3 className="text-small font-medium text-text-primary">Resources &amp; downloads</h3>
      <ul className="grid min-w-0 divide-y divide-border-hairline">
        {items.map(({ id, name, tag }) => (
          <li key={id || "all"} className="py-1">
            <a href="#deliverables" onClick={onPick(id)} className={LINK}>
              <span>{name}</span>
              <span className="text-caption text-text-small-strong" aria-hidden={!id}>
                {tag}
              </span>
            </a>
            {id === "credit-snapshot" && <CreditSnapshotReview review={recommendationReview} />}
          </li>
        ))}
      </ul>
    </nav>
  );
}
