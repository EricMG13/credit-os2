import type { TurnBinding } from "./selectionAdapter";
import type { SelectionNeedsIndependentReply } from "./selectionTypes";
import { useEffect, useState } from "react";
import { isNeedsIndependentReply } from "./api";
import type { QueuedItemReply, QueueStateReply } from "./api";

export type IqLabel = "public" | "private";
export type MemoryRow = {
  id: number;
  label: IqLabel;
  text: string;
  state: "active" | "removed";
  rev: number;
  writtenInSession: string | null;
  createdAt: string;
  changedAt: string;
};
export type QueryNotice = {
  id: number;
  tool: string;
  toolName: string;
  label: IqLabel;
  outcome: string;
  noticeKind: string;
  shown: string;
  at: string;
};
export type DraftItem = {
  id: number;
  name: string;
  sha256: string;
  label: IqLabel;
  origin: "model" | "sandbox";
  replaces: number | null;
  madeAt: string;
};
export type McpServer = {
  id: number;
  name: string;
  url: string;
  host: string;
  label: IqLabel;
  state: "approved" | "removed";
  rev: number;
};

export class Iq1bError extends Error {
  constructor(
    readonly status: number,
    readonly error: string,
    message: string,
    readonly current?: { id: number; rev: number; state: string },
    readonly reason?: string,
  ) {
    super(message);
  }
}

async function call1b<T>(
  path: string,
  init?: RequestInit,
  acceptBody?: (status: number, body: unknown) => boolean,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { cache: "no-store", ...init });
  } catch {
    throw new Iq1bError(0, "network", "The connection to the server failed.");
  }
  const body: unknown = await response.json().catch(() => null);
  if ((!response.ok || body === null) && !acceptBody?.(response.status, body)) {
    const r = body !== null && typeof body === "object" ? (body as Record<string, unknown>) : {};
    const err = typeof r.error === "string" ? r.error : "request_failed";
    const msg =
      typeof r.message === "string" ? r.message : "The service could not complete this request.";
    const isConflict =
      response.status === 409 &&
      err === "revision_conflict" &&
      typeof r.current === "object" &&
      r.current !== null;
    const cur = isConflict ? (r.current as { id: number; rev: number; state: string }) : undefined;
    const isOff = response.status === 409 && err === "iq_unavailable";
    const reason = isOff && typeof r.reason === "string" ? r.reason : undefined;
    throw new Iq1bError(response.status, err, msg, cur, reason);
  }
  return body as T;
}

const JSON_CT = { "Content-Type": "application/json" };
const get1b = <T>(p: string, signal?: AbortSignal) => call1b<T>(p, signal ? { signal } : undefined);
const send1b = <T>(p: string, v: unknown, method = "POST") =>
  call1b<T>(p, { method, headers: JSON_CT, body: JSON.stringify(v) });
const mem = (id: number, s = "") => `/connected/iq/memory/${encodeURIComponent(String(id))}${s}`;
const sess = (sid: string, s: string) => `/connected/iq/sessions/${encodeURIComponent(sid)}/${s}`;

export const listMemory = (signal?: AbortSignal) =>
  get1b<{ rows: MemoryRow[]; privatePartExists: boolean }>("/connected/iq/memory", signal);
export const createMemory = (body: { text: string; label: IqLabel }) =>
  send1b<MemoryRow>("/connected/iq/memory", body);
export const editMemory = (id: number, edit: { rev: number; text: string; label?: IqLabel }) =>
  send1b<MemoryRow>(mem(id), edit, "PATCH");
export const removeMemory = (id: number, rev: number) =>
  send1b<MemoryRow>(mem(id, "/remove"), { rev });
export const listQueries = (sid: string, signal?: AbortSignal) =>
  get1b<{ queries: QueryNotice[] }>(sess(sid, "queries"), signal);
export const listDrafts = (sid: string, signal?: AbortSignal) =>
  get1b<{ drafts: DraftItem[] }>(sess(sid, "drafts"), signal);
export const listMcpServers = (signal?: AbortSignal) =>
  get1b<{ servers: McpServer[] }>("/connected/iq/admin/mcp-servers", signal);
export const approveMcpServer = (server: { name: string; url: string; label: IqLabel }) =>
  send1b<McpServer>("/connected/iq/admin/mcp-servers", server);
export const removeMcpServer = (id: number, body: { rev: number; reason: string }) =>
  send1b<McpServer>(
    `/connected/iq/admin/mcp-servers/${encodeURIComponent(String(id))}/remove`,
    body,
  );

export const listQueue = (sid: string, signal?: AbortSignal) =>
  get1b<QueueStateReply>(sess(sid, "queue"), signal);
export const enqueueMessage = (
  sid: string,
  body: { text: string; topicIds?: string[]; acceptPrivate?: boolean } & TurnBinding,
) =>
  call1b<{ item: QueuedItemReply; queue: QueueStateReply } | SelectionNeedsIndependentReply>(
    sess(sid, "queue"),
    { method: "POST", headers: JSON_CT, body: JSON.stringify(body) },
    isNeedsIndependentReply,
  );
export const cancelQueued = (sid: string, qid: number) =>
  call1b<QueueStateReply>(sess(sid, `queue/${encodeURIComponent(String(qid))}`), {
    method: "DELETE",
  });
export const editQueued = (sid: string, qid: number, text: string) =>
  send1b<{ item: QueuedItemReply; queued: QueueStateReply }>(
    sess(sid, `queue/${encodeURIComponent(String(qid))}`),
    { text },
    "PATCH",
  );
export const resumeQueue = (sid: string) =>
  call1b<{ queue: QueueStateReply; dispatchedMessageId: number | null }>(
    sess(sid, "queue/resume"),
    { method: "POST" },
  );
export type ForkRequest =
  | { kind: "edit" | "regenerate"; sourceMessageId: number; afterEventId?: never }
  | { kind: "branch"; afterEventId: string; sourceMessageId?: never };

export const forkSession = (sid: string, body: ForkRequest) =>
  send1b<{
    id: number;
    sourceSessionId: string;
    targetSessionId: string;
    kind: string;
    state: string;
    label: IqLabel;
  }>(sess(sid, "fork"), body);

export type SessionItemsState<T> = {
  items: readonly T[];
  status: "loading" | "ready" | "hidden" | "error";
  error: Iq1bError | null;
};
const ITEMS_LOADING: SessionItemsState<never> = { items: [], status: "loading", error: null };
const ITEMS_HIDDEN: SessionItemsState<never> = { items: [], status: "hidden", error: null };

export function useSessionItemsState<T>(
  sessionId: string,
  reloadKey: number,
  load: (sid: string, signal: AbortSignal) => Promise<readonly T[]>,
  label = "session items",
): SessionItemsState<T> {
  const [loaded, setLoaded] = useState<{
    sessionId: string;
    reloadKey: number;
    state: SessionItemsState<T>;
  } | null>(null);
  useEffect(() => {
    return () => {
      setLoaded(null);
    };
  }, [sessionId]);
  useEffect(() => {
    const controller = new AbortController();
    function finish(state: SessionItemsState<T>) {
      if (!controller.signal.aborted) setLoaded({ sessionId, reloadKey, state });
    }
    void load(sessionId, controller.signal).then(
      (items) => {
        finish({ items, status: "ready", error: null });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        const failure =
          error instanceof Iq1bError
            ? error
            : new Iq1bError(0, "request_failed", "The service could not complete this request.");
        if (failure.status === 404 || (failure.status === 409 && failure.error === "feature_off")) {
          finish(ITEMS_HIDDEN);
          return;
        }
        const message = `Could not load IQ ${label}`;
        if (error instanceof Iq1bError) console.warn(message);
        else console.warn(message, error);
        finish({ items: [], status: "error", error: failure });
      },
    );
    return () => {
      controller.abort();
    };
  }, [sessionId, reloadKey, load, label]);
  if (loaded?.sessionId !== sessionId) return ITEMS_LOADING;
  return loaded.reloadKey === reloadKey
    ? loaded.state
    : { ...ITEMS_LOADING, items: loaded.state.items };
}
