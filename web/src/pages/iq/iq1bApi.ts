import { useEffect, useState } from "react";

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

async function call1b<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { cache: "no-store", ...init });
  } catch {
    throw new Iq1bError(0, "network", "The connection to the server failed.");
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok || body === null) {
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
const sess = (sid: string, s: string) =>
  `/connected/iq/sessions/${encodeURIComponent(sid)}/${s}`;

export const listMemory = (signal?: AbortSignal) =>
  get1b<{ rows: MemoryRow[]; privatePartExists: boolean }>("/connected/iq/memory", signal);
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

export function useSessionItems<T>(
  sessionId: string,
  reloadKey: number,
  load: (sid: string, signal: AbortSignal) => Promise<readonly T[]>,
  label: string,
): readonly T[] {
  const [loaded, setLoaded] = useState<{ sessionId: string; items: readonly T[] } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void load(sessionId, controller.signal).then(
      (items) => {
        if (!controller.signal.aborted) setLoaded({ sessionId, items });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        const expected =
          error instanceof Iq1bError && (error.status === 404 || error.error === "iq_unavailable");
        // Fail open when 1b session slices are absent or off so chat remains usable.
        if (!expected) console.warn(`Could not load IQ ${label}`, error);
        setLoaded({ sessionId, items: [] });
      },
    );
    return () => {
      controller.abort();
    };
  }, [sessionId, reloadKey, load, label]);
  return loaded?.sessionId === sessionId ? loaded.items : [];
}
