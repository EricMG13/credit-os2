import { useEffect, useRef } from "react";

export type Failure = {
  status: number;
  error: string;
  message: string;
  cause?: string;
  reason?: string;
  current?: unknown;
};

export type SessionSummary = { id: string; label: string; state: string; rev: number; createdAt: string };
export type SessionReply = {
  id: string;
  label: string;
  state: string;
  rev: number;
  lastSeq: number;
  messages: MessageReply[];
  files: { id: number; name: string; mark: string; state: string }[];
  budget: BudgetReply;
  adminReads?: { name: string; at: string; reason: string }[];
};
export type MessageReply = {
  id: number;
  seq: number;
  role: string;
  kind: string;
  body: string;
  state: string;
  cause: string | null;
  draft: boolean;
  cites: unknown[];
  pins: unknown[];
  flags: string[];
};
export type BudgetReply = {
  percent: number | null;
  state: "OK" | "Warning" | "Stopped";
  cause: string | null;
  since: string | null;
  remedy: "clear" | "raise" | null;
};
export type EventReply = { seq: number; messageId: number | null; kind: string; body: string };
export type EventBatch = { events: EventReply[]; lastSeq: number; more: boolean };
export type ContinueReply = { messageId: number; rev: number; lastSeq: number } | { id: string; label: string; rev: number };

export class IqApiError extends Error implements Failure {
  constructor(
    readonly status: number,
    readonly error: string,
    message: string,
    readonly cause?: string,
    readonly reason?: string,
    readonly current?: unknown,
  ) {
    super(message);
    this.name = "IqApiError";
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { cache: "no-store", ...init });
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (body !== null && typeof body === "object" && "error" in body && typeof body.error === "string") {
    const reply = body as Record<string, unknown>;
    throw new IqApiError(
      response.status,
      reply.error,
      typeof reply.message === "string" ? reply.message : "The service could not complete this request.",
      typeof reply.cause === "string" ? reply.cause : undefined,
      typeof reply.reason === "string" ? reply.reason : undefined,
      reply.error === "revision_conflict" ? reply.current : undefined,
    );
  }
  if (!response.ok || body === null) {
    throw new IqApiError(response.status, "request_failed", "The service could not complete this request.");
  }
  return body as T;
}

function json(method: string, value?: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, ...(value === undefined ? {} : { body: JSON.stringify(value) }) };
}

export function createSession(): Promise<{ id: string; label: string; rev: number }> {
  return call("/connected/iq/sessions", json("POST"));
}
export function listSessions(): Promise<{ sessions: SessionSummary[] }> {
  return call("/connected/iq/sessions");
}
export function getSession(id: string): Promise<SessionReply> {
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}`);
}
export function readSession(id: string, reason: string): Promise<Omit<SessionReply, "adminReads">> {
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/read`, json("POST", { reason }));
}
export function sendMessage(id: string, message: { rev: number; text: string; topicIds?: string[]; acceptPrivate?: boolean }): Promise<{ rev: number; messageId: number; lastSeq: number }> {
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/messages`, json("POST", message));
}
export function stopAnswer(id: string): Promise<{ stopped: boolean }> {
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/stop`, json("POST"));
}
export function attachFile(id: string, file: Blob, name: string, mark: "public" | "private" | "", rev: number, replaces?: number, acceptPrivate = false): Promise<{ id: number; name: string; mark: string; state: string; rev: number }> {
  if (mark !== "public" && mark !== "private") return Promise.reject(new IqApiError(400, "unmarked", "Choose whether this file is public or private."));
  const headers = new Headers({
    "Content-Type": file.type || "application/octet-stream",
    "X-IQ-File-Name": encodeURIComponent(name),
    "X-IQ-File-Mark": mark,
    "X-IQ-Rev": String(rev),
  });
  if (replaces !== undefined) headers.set("X-IQ-Replaces", String(replaces));
  if (acceptPrivate) headers.set("X-IQ-Accept-Private", "true");
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/files`, { method: "POST", headers, body: file });
}
export function getEvents(id: string, after: number, wait = 25, signal?: AbortSignal): Promise<EventBatch> {
  const query = new URLSearchParams({ after: String(after), wait: String(wait) });
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/events?${query}`, { signal });
}
export function searchIssuers(query: string): Promise<{ issuers: { key: string; name: string; asOf: string }[] }> {
  return call(`/connected/iq/picker?q=${encodeURIComponent(query)}`);
}
export function getBudget(): Promise<BudgetReply> {
  return call("/connected/iq/budget");
}
export type AdminStopsReply = {
  stops: { id: number; account: { id: number; name: string }; cause: string; month: string | null; at: string; action: "clear" }[];
  unknown: { holdId: number; account: { id: number; name: string }; at: string; seenPercent: string }[];
  unattributed: number;
  analysts: { account: { id: number; name: string }; percent: number | null; state: string; cause: string | null; model: string }[];
  settings: { cap: number; allowance: number };
  highestRatio: string | null;
};
export function getStops(): Promise<AdminStopsReply> {
  return call("/connected/iq/admin/stops");
}
export function clearStop(id: number, reason: string): Promise<unknown> {
  return call(`/connected/iq/admin/stops/${id}/clear`, json("POST", { reason }));
}
export function putBudget(account: number, limitUsd: string, model?: string): Promise<unknown> {
  return call(`/connected/iq/admin/budgets/${account}`, json("PUT", { limitUsd, ...(model === undefined ? {} : { model }) }));
}
export function putSettings(cap: number, allowance: number): Promise<unknown> {
  return call("/connected/iq/admin/settings", json("PUT", { cap, allowance }));
}
export function settleHold(id: number, reason: string, percent: string): Promise<{ holdId: number; state: string }> {
  return call(`/connected/iq/admin/holds/${id}/settle`, json("POST", { reason, percent }));
}
export function continueChat(id: string, rev: number): Promise<ContinueReply> {
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/continue`, json("POST", { rev }));
}

export type EventCallbacks = { onEvent?: (event: EventReply) => void; onReload?: () => void };
export type EventPoller = { stop: () => void };

export function useEvents(sessionId: string, lastSeq: number, callbacks: EventCallbacks = {}): EventPoller {
  const callbacksRef = useRef(callbacks);
  const stopRef = useRef<(() => void) | null>(null);
  callbacksRef.current = callbacks;
  useEffect(() => {
    let stopped = false;
    let highest = lastSeq;
    let controller: AbortController | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const poll = async (): Promise<void> => {
      if (stopped) return;
      controller = new AbortController();
      try {
        const batch = await getEvents(sessionId, highest, 25, controller.signal);
        if (stopped) return;
        for (const event of batch.events) {
          if (event.seq <= highest) continue;
          if (event.seq > highest + 1) callbacksRef.current.onReload?.();
          highest = event.seq;
          callbacksRef.current.onEvent?.(event);
          if (event.kind === "state" && /^(complete|stopped|capped|interrupted|failed|refused)$/.test(event.body)) callbacksRef.current.onReload?.();
        }
        if (batch.more) void poll();
        else timer = setTimeout(() => void poll(), 0);
      } catch {
        if (!stopped && !controller.signal.aborted) timer = setTimeout(() => void poll(), 500);
      }
    };
    const stop = (): void => {
      stopped = true;
      controller?.abort();
      if (timer !== null) clearTimeout(timer);
    };
    stopRef.current = stop;
    void poll();
    return stop;
  }, [lastSeq, sessionId]);
  return { stop: () => stopRef.current?.() };
}
