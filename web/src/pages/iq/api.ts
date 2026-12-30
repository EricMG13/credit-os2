import type { TurnBinding } from "./selectionAdapter";
import type {
  SelectionNeedsIndependentReply,
  TerminalRefusalPoll,
  WorkspaceFlagsReply,
} from "./selectionTypes";
import { useEffect, useRef } from "react";
import type { iqEvidenceApi } from "../connected/api/iqEvidenceApi";
import type { EvidenceBreakdown } from "./EvidenceBreakdownCard";
import type { CompareResult, ProvenancePill, Staleness } from "./workbenchTypes";

type ToolEventsReply = Awaited<ReturnType<typeof iqEvidenceApi.listToolEvents>>;
export type ToolEventReply = ToolEventsReply["toolEvents"][number] & {
  evidenceBreakdown?: EvidenceBreakdown;
  comparison?: CompareResult;
};

export type Failure<Current = SessionReply> = {
  status: number;
  error: string;
  message: string;
  cause?: string;
  reason?: string;
  allowInternalOnly?: boolean;
  defaultAction?: string;
  candidates?: readonly { issuerKey: string; name: string }[];
  current?: Current;
  matchedCount?: number;
  scanIncomplete?: boolean;
  missingPoints?: readonly string[];
  topicKey?: string | null;
  topicLabel?: string | null;
  chain?: unknown;
};

type Label = "public" | "private";
export type SessionSummary = {
  id: string;
  label: Label;
  state: string;
  rev: number;
  createdAt: string;
  title?: string | null;
  titleSource?: "auto" | "user";
  preview?: string | null;
  updatedAt?: string;
  messageCount?: number;
  withheld?: boolean;
};
export type QueuedItemReply = {
  id: number;
  position: number;
  body: string;
  topicIds: string[];
  acceptPrivate: boolean;
  createdAt: string;
};
export type QueueStateReply = {
  items: QueuedItemReply[];
  paused: boolean;
  pauseCause: string | null;
};
export type MemoryNoticeReply = { activeCount: number; privatePartExists: boolean };
export type SessionCapabilitiesReply = {
  fork: boolean;
  memory: boolean;
  queue: boolean;
  webSearch?: boolean;
};
// The original full-message projection remains available to callers that require it.
export type SessionReply<Entry extends TranscriptEntry = MessageReply> = {
  id: string;
  label: Label;
  state: string;
  rev: number;
  lastSeq: number;
  messages: Entry[];
  files: { id: number; name: string; mark: string; state: string }[];
  budget: BudgetReply;
  adminReads: { name: string; at: string; reason: string }[];
  title?: string | null;
  titleSource?: "auto" | "user";
  pendingResults?: readonly TypedResultEnvelope[];
  toolEvents?: ToolEventReply[];
  queued?: QueueStateReply;
  capabilities?: SessionCapabilitiesReply;
  memoryNotice?: MemoryNoticeReply;
  ideaId?: number | null;
  cosDefault?: boolean;
  deskHistory?: boolean;
  retainedHistoryScope?: boolean;
  webLocked?: boolean;
  webLockReason?: string | null;
  staleness?: Staleness | null;
  withheld?: boolean;
};
export type RefusedTurnReceipt = TerminalRefusalPoll;
export type TranscriptEntry = MessageReply | RefusedTurnReceipt;
export type SessionTranscriptReply = SessionReply<TranscriptEntry>;
export type TranscriptFailure = Failure<SessionTranscriptReply>;

export function isRefusedTurn(entry: TranscriptEntry): entry is RefusedTurnReceipt {
  return entry.state === "refused" && "message" in entry;
}

export type MessageReply = {
  id: number;
  seq: number;
  role: string;
  kind: string;
  body: string;
  state: string;
  cause: string | null;
  draft: boolean;
  cites: { source: string; run: string | null; asOf: string | null; fileId: number | null }[];
  pins: { key: string; run: string; digest: string; label: Label }[];
  flags: string[];
  skillIds?: string[];
  isChainStep?: boolean;
  skillTopicId?: string | null;
  provenance?: readonly ProvenancePill[];
  hasUncheckedProse?: boolean;
  retainedHistoryScope?: boolean;
  withheld?: boolean;
  typedResult?: TypedResultEnvelope;
  typedResults?: TypedResultEnvelope[];
};
export type TypedResultEnvelope = {
  schemaVersion: 1;
  resultId: string;
  resultVersion: number;
} & (
  | {
      messageId: number | null;
      chainId?: string | null;
      stepId?: string | null;
      kind: "step_output" | "comparison" | "analysis" | "legacy_text";
      reviewState: "current" | "needs_review";
      requiresFreshDecision?: boolean;
      available: true;
      sourcePins: readonly Record<string, unknown>[];
      payload: Record<string, unknown>;
    }
  | { messageId?: number | null; available: false; status: "unavailable" }
);
export type BudgetReply = {
  percent: number | null;
  state: "OK" | "Warning" | "Stopped";
  cause: string | null;
  since: string | null;
  remedy: "clear" | "raise" | null;
};
export type EventReply = {
  seq: number;
  messageId: number | null;
  kind: string;
  body: string;
  replayed?: boolean;
};
export type EventBatch = {
  events: EventReply[];
  lastSeq: number;
  more: boolean;
  refreshRequired?: boolean;
  withheldResultIds?: readonly string[];
  withheldMessageIds?: number[];
};
type AuditReply = Pick<
  SessionTranscriptReply,
  "id" | "label" | "state" | "rev" | "lastSeq" | "messages" | "files" | "budget"
>;
type ContinueReply =
  { messageId: number; rev: number; lastSeq: number } | { id: string; label: Label; rev: number };

class IqApiError extends Error implements TranscriptFailure {
  declare readonly status: number;
  declare readonly error: string;
  // ES2022 types Error.cause as unknown; Failure.cause is the 402 text. declare emits no field.
  declare readonly cause?: string;

  constructor(failure: TranscriptFailure) {
    super();
    // Keep Error semantics and expose only the fields in the IQ failure contract.
    Reflect.deleteProperty(this, "stack");
    Object.assign(this, failure);
  }
}

const REQUEST_FAILED = "The service could not complete this request.";

function failureFor(status: number, body: unknown): IqApiError {
  const reply = body !== null && typeof body === "object" ? (body as Record<string, unknown>) : {};
  const error = typeof reply.error === "string" ? reply.error : "request_failed";
  const failure: TranscriptFailure = {
    status,
    error,
    message: typeof reply.message === "string" ? reply.message : REQUEST_FAILED,
  };
  if (status === 402 && typeof reply.cause === "string") failure.cause = reply.cause;
  if (status === 409) {
    if (
      (error === "iq_unavailable" ||
        error === "web_search_locked" ||
        error === "web_search_unavailable" ||
        error === "settings_unreadable") &&
      typeof reply.reason === "string"
    ) {
      failure.reason = reply.reason;
    }
    if (typeof reply.allowInternalOnly === "boolean")
      failure.allowInternalOnly = reply.allowInternalOnly;
    if (typeof reply.defaultAction === "string") failure.defaultAction = reply.defaultAction;
    if (error === "ambiguous_issuer" && Array.isArray(reply.candidates)) {
      failure.candidates = reply.candidates.filter(
        (candidate: unknown): candidate is NonNullable<Failure["candidates"]>[number] =>
          candidate !== null &&
          typeof candidate === "object" &&
          "issuerKey" in candidate &&
          typeof candidate.issuerKey === "string" &&
          "name" in candidate &&
          typeof candidate.name === "string",
      );
    }
  }
  if (status === 409 && error === "revision_conflict" && reply.current !== undefined) {
    failure.current = reply.current as SessionTranscriptReply;
  }
  if (status === 409 && error === "private_figure_warning") {
    if (typeof reply.matchedCount === "number") failure.matchedCount = reply.matchedCount;
    if (typeof reply.scanIncomplete === "boolean") failure.scanIncomplete = reply.scanIncomplete;
  }
  if (status === 409 && error === "view_first_required") {
    if (Array.isArray(reply.missingPoints))
      failure.missingPoints = reply.missingPoints.filter((x): x is string => typeof x === "string");
    for (const key of ["topicKey", "topicLabel"] as const) {
      if (typeof reply[key] === "string" || reply[key] === null) failure[key] = reply[key];
    }
  }
  if (
    ((status === 409 && (error === "view_first_required" || error === "revision_conflict")) ||
      (status === 402 && error === "stopped") ||
      (status === 413 && error === "will_not_fit")) &&
    reply.chain !== undefined
  ) {
    failure.chain = reply.chain;
  }
  return new IqApiError(failure);
}

export function isNeedsIndependentReply(
  status: number,
  body: unknown,
): body is SelectionNeedsIndependentReply {
  if (status !== 409 || body === null || typeof body !== "object") return false;
  const reply = body as Record<string, unknown>;
  return (
    reply.outcome === "needsIndependentSelection" &&
    typeof reply.selectionRef === "string" &&
    typeof reply.selectionVersion === "number"
  );
}

type Reply<T> = { status: number; body: T };
export async function callStatus<T>(
  path: string,
  init?: RequestInit,
  acceptBody?: (status: number, body: unknown) => boolean,
): Promise<Reply<T>> {
  let response: Response;
  try {
    response = await fetch(path, { cache: "no-store", ...init });
  } catch {
    throw new IqApiError({
      status: 0,
      error: "network",
      message: "The connection to the server failed.",
    });
  }
  const body: unknown = await response.json().catch(() => null);
  if ((!response.ok || body === null) && !acceptBody?.(response.status, body)) {
    throw failureFor(response.status, body);
  }
  return { status: response.status, body: body as T };
}
export const call = async <T>(p: string, i?: RequestInit) => (await callStatus<T>(p, i)).body;

export function json(method: string, value?: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    ...(value === undefined ? {} : { body: JSON.stringify(value) }),
  };
}

export const getWorkspaceFlags = (signal?: AbortSignal) =>
  call<WorkspaceFlagsReply>("/connected/iq/workspace-flags", { signal });

export function createSession(): Promise<{ id: string; label: Label; rev: number }> {
  return call("/connected/iq/sessions", json("POST"));
}
export function listSessions(): Promise<{ sessions: SessionSummary[] }> {
  return call("/connected/iq/sessions");
}
export function getSession(id: string, signal?: AbortSignal): Promise<SessionTranscriptReply> {
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}`, { signal });
}
export function readSession(id: string, reason: string): Promise<AuditReply> {
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/read`, json("POST", { reason }));
}
export function renameSession(id: string, title: string): Promise<{ id: string; title: string }> {
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}`, json("PATCH", { title }));
}
export type SentMessage = {
  rev: number;
  messageId: number;
  lastSeq: number;
  retainedHistoryScope?: boolean;
};

export async function sendMessage(
  id: string,
  {
    cosEnabled,
    webEnabled,
    ...message
  }: {
    rev: number;
    text: string;
    topicIds?: string[];
    skillIds?: string[];
    acceptPrivate?: boolean;
    acknowledgePrivateWarning?: boolean;
    cosEnabled?: boolean;
    webEnabled?: boolean;
    retainHistory?: boolean;
    operationId?: string;
  } & TurnBinding,
): Promise<SentMessage | SelectionNeedsIndependentReply> {
  return (
    await callStatus<SentMessage | SelectionNeedsIndependentReply>(
      `/connected/iq/sessions/${encodeURIComponent(id)}/messages`,
      json("POST", {
        ...message,
        ...((cosEnabled ?? true) ? {} : { cosEnabled: false }),
        webEnabled,
      }),
      isNeedsIndependentReply,
    )
  ).body;
}
export function stopAnswer(id: string, messageId?: number): Promise<{ stopped: boolean }> {
  return call(
    `/connected/iq/sessions/${encodeURIComponent(id)}/stop`,
    json("POST", messageId === undefined ? undefined : { messageId }),
  );
}
export async function attachFile(
  id: string,
  file: Blob,
  name: string,
  mark: Label | "",
  rev: number,
  replaces?: number,
  acceptPrivate = false,
): Promise<{ id: number; name: string; mark: string; state: string; rev: number }> {
  if (mark !== "public" && mark !== "private") {
    throw new IqApiError({
      status: 400,
      error: "unmarked",
      message: "Choose whether this file is public or private.",
    });
  }
  const headers = new Headers({
    "Content-Type": file.type || "application/octet-stream",
    "X-IQ-File-Name": encodeURIComponent(name),
    "X-IQ-File-Mark": mark,
    "X-IQ-Rev": String(rev),
  });
  if (replaces !== undefined) headers.set("X-IQ-Replaces", String(replaces));
  if (acceptPrivate) headers.set("X-IQ-Accept-Private", "true");
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/files`, {
    method: "POST",
    headers,
    body: file,
  });
}
const POLL_WAIT_S = 25;
const POLL_WAIT_SLACK_MS = POLL_WAIT_S * 1000 - 2000;
const MAX_TOOL_PAGES = 5;
const TOOL_PAGE_LIMIT = 200;

function monotonicNow(): number {
  return typeof performance !== "undefined" && typeof performance.now === "function"
    ? performance.now()
    : Date.now();
}

export function getEvents(
  id: string,
  after: number,
  wait = POLL_WAIT_S,
  signal?: AbortSignal,
): Promise<EventBatch> {
  const query = new URLSearchParams({ after: String(after), wait: String(wait) }).toString();
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/events?${query}`, { signal });
}
export function listToolEvents(
  id: string,
  after = 0,
  limit = TOOL_PAGE_LIMIT,
  signal?: AbortSignal,
): Promise<{ toolEvents: ToolEventReply[]; lastId: number; more: boolean }> {
  const query = new URLSearchParams({ after: String(after), limit: String(limit) }).toString();
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/tool-events?${query}`, { signal });
}
export function searchIssuers(
  query: string,
): Promise<{ issuers: { key: string; name: string; asOf: string }[] }> {
  return call(`/connected/iq/picker?q=${encodeURIComponent(query)}`);
}
export function getBudget(): Promise<BudgetReply> {
  return call("/connected/iq/budget");
}
export type AdminStopsReply = {
  stops: {
    id: number;
    account: { id: number; name: string };
    cause: string;
    month: string | null;
    at: string;
    action: "clear";
  }[];
  unknown: {
    holdId: number;
    account: { id: number; name: string };
    at: string;
    seenPercent: string;
  }[];
  unattributed: number;
  analysts: {
    account: { id: number; name: string };
    percent: number | null;
    state: string;
    cause: string | null;
    model: string;
  }[];
  settings: { cap: number; allowance: number };
  highestRatio: string | null;
};
export function getStops(): Promise<AdminStopsReply> {
  return call("/connected/iq/admin/stops");
}
export function clearStop(id: number, reason: string): Promise<unknown> {
  return call(`/connected/iq/admin/stops/${String(id)}/clear`, json("POST", { reason }));
}
export function putBudget(account: number, limitUsd: string, model?: string): Promise<unknown> {
  return call(
    `/connected/iq/admin/budgets/${String(account)}`,
    json("PUT", { limitUsd, ...(model === undefined ? {} : { model }) }),
  );
}
export function putSettings(cap: number, allowance: number): Promise<unknown> {
  return call("/connected/iq/admin/settings", json("PUT", { cap, allowance }));
}
export function settleHold(
  id: number,
  reason: string,
  percent: string,
): Promise<{ holdId: number; state: string }> {
  return call(`/connected/iq/admin/holds/${String(id)}/settle`, json("POST", { reason, percent }));
}
export function continueChat(id: string, rev: number): Promise<ContinueReply> {
  return call(`/connected/iq/sessions/${encodeURIComponent(id)}/continue`, json("POST", { rev }));
}

type EventCallbacks = {
  onEvent?: (event: EventReply) => void;
  onToolEvents?: (events: readonly ToolEventReply[]) => void;
  onReload?: (legacyWithholdingEnded?: true) => void;
  onWithholding?: (
    resultIds: readonly string[],
    messageIds: readonly number[],
    renewed: boolean,
  ) => void;
  onIdle?: () => void;
  onError?: (failure: Failure<never>) => void;
};
type EventPoller = { stop: () => void };
type ToolCursor = { sessionId: string; lastId: number; seen: Set<number> };

const LEGACY_WITHHOLDING = "legacy";
const TERMINAL_STATES = new Set([
  "complete",
  "stopped",
  "capped",
  "failed",
  "interrupted",
  "refused",
]);

function isTerminal(event: EventReply): boolean {
  if (event.kind !== "state") return false;
  try {
    const parsed: unknown = JSON.parse(event.body);
    if (typeof parsed !== "object" || parsed === null) return false;
    const state = (parsed as { state?: unknown }).state;
    return typeof state === "string" && TERMINAL_STATES.has(state);
  } catch {
    // Malformed state event JSON is logged and treated as non-terminal so polling can continue.
    console.warn("Ignoring malformed IQ state event");
    return false;
  }
}

export function useEvents(
  sessionId: string,
  lastSeq: number,
  callbacks: EventCallbacks = {},
  initialToolLastId = 0,
): EventPoller {
  const callbacksRef = useRef(callbacks);
  const cursorRef = useRef({ sessionId, highest: lastSeq });
  const toolCursorRef = useRef<ToolCursor | null>(null);
  const stopRef = useRef<(() => void) | null>(null);
  useEffect(() => {
    callbacksRef.current = callbacks;
  }, [callbacks]);
  useEffect(() => {
    const cursor = cursorRef.current;
    if (cursor.sessionId === sessionId) {
      cursor.highest = Math.max(cursor.highest, lastSeq);
    } else {
      cursorRef.current = { sessionId, highest: lastSeq };
    }
    const tools = toolCursorRef.current;
    if (tools?.sessionId === sessionId) {
      tools.lastId = Math.max(tools.lastId, initialToolLastId);
    } else {
      toolCursorRef.current = { sessionId, lastId: initialToolLastId, seen: new Set<number>() };
    }
  }, [sessionId, lastSeq, initialToolLastId]);
  useEffect(() => {
    const cursor = cursorRef.current;
    const controller = new AbortController();
    const { signal } = controller;
    const active = () => !signal.aborted;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let retryMs = 500;
    // An empty batch that returns before the server's wait is a rejected long-poll: back off.
    let idleMs = 0;
    let signalled = new Set<string | number>();
    // IDs that left the signal. If one returns, any reload already in flight may predate it.
    const released = new Set<string | number>();
    let startedAt = 0;
    let toolInFlight = false;
    let toolPending = false;

    function stop() {
      controller.abort();
      clearTimeout(timer);
    }

    async function scheduleToolFetch() {
      const tools = toolCursorRef.current;
      if (!active() || tools?.sessionId !== sessionId) return;
      if (toolInFlight) {
        toolPending = true;
        return;
      }
      toolInFlight = true;
      try {
        for (let page = 0; page < MAX_TOOL_PAGES && active(); page += 1) {
          const requestedAfter = tools.lastId;
          let reply: Awaited<ReturnType<typeof listToolEvents>>;
          try {
            reply = await listToolEvents(sessionId, requestedAfter, TOOL_PAGE_LIMIT, signal);
          } catch (error) {
            if (!active()) return;
            const status = error instanceof IqApiError ? error.status : 0;
            console.warn("Could not load IQ tool activity", status);
            return;
          }
          const onToolEvents = callbacksRef.current.onToolEvents;
          if (!active() || !onToolEvents) return;
          const freshIds = new Set<number>();
          const fresh = reply.toolEvents.filter(({ id }) => {
            if (id <= tools.lastId || tools.seen.has(id) || freshIds.has(id)) return false;
            freshIds.add(id);
            return true;
          });
          try {
            if (fresh.length > 0) onToolEvents(fresh);
          } catch {
            if (!active()) return;
            stop();
            callbacksRef.current.onError?.({
              status: 0,
              error: "event_failed",
              message: "Could not process IQ events.",
            });
            return;
          }
          if (!active()) return;
          for (const id of freshIds) tools.seen.add(id);
          tools.lastId = Math.max(tools.lastId, reply.lastId);
          for (const id of tools.seen) if (id <= tools.lastId) tools.seen.delete(id);
          if (!reply.more || tools.lastId <= requestedAfter) return;
        }
      } finally {
        toolInFlight = false;
        const hadPending = toolPending;
        toolPending = false;
        if (hadPending && active() && callbacksRef.current.onToolEvents) void scheduleToolFetch();
      }
    }

    function deliver(batch: EventBatch) {
      if (!active()) return;
      retryMs = 500;
      const { withheldResultIds = [], withheldMessageIds = [] } = batch;
      const scoped = withheldResultIds.length > 0 || withheldMessageIds.length > 0;
      const legacy = batch.refreshRequired === true && !scoped;
      const withheld = scoped || legacy;
      const signal = new Set<string | number>([
        ...withheldResultIds,
        ...withheldMessageIds,
        ...(legacy ? [LEGACY_WITHHOLDING] : []),
      ]);
      const legacyEnded = signalled.has(LEGACY_WITHHOLDING) && !legacy;
      const removed = [...signalled].filter((id) => !signal.has(id));
      const renewed = [...signal].some((id) => released.has(id));
      for (const id of removed) released.add(id);
      for (const id of signal) released.delete(id);
      signalled = signal;
      let reload = removed.length > 0;
      if (withheld)
        callbacksRef.current.onWithholding?.(withheldResultIds, withheldMessageIds, renewed);
      let toolActivity = false;
      const beforeHighest = cursor.highest;
      for (const event of batch.events) {
        if (!active()) return;
        if (event.seq <= cursor.highest) continue;
        const gap = event.seq > cursor.highest + 1;
        const terminal = isTerminal(event);
        callbacksRef.current.onEvent?.(event);
        cursor.highest = Math.max(cursor.highest, event.seq);
        reload ||= gap || terminal;
        toolActivity ||= event.kind === "notice" && event.body === "tool_activity";
      }
      const progressed = cursor.highest > beforeHighest;
      if (active() && reload) callbacksRef.current.onReload?.(legacyEnded || undefined);
      if (active() && !withheld && !reload && batch.events.length === 0)
        callbacksRef.current.onIdle?.();
      if (active() && toolActivity && callbacksRef.current.onToolEvents) void scheduleToolFetch();
      if (!active()) return;
      if (batch.more) {
        if (progressed) {
          idleMs = 0;
          poll();
          return;
        }
      } else if (progressed) {
        idleMs = 0;
        timer = setTimeout(poll, 0);
        return;
      }
      if (monotonicNow() - startedAt >= POLL_WAIT_SLACK_MS) {
        idleMs = 0;
        timer = setTimeout(poll, 0);
        return;
      }
      idleMs = Math.min(Math.max(idleMs * 2, 1000), withheld ? 2000 : 30000);
      timer = setTimeout(poll, idleMs);
    }

    function failed(error: unknown) {
      if (!active()) return;
      if (!(error instanceof IqApiError)) throw error;
      if (error.status === 0 || error.status >= 500) {
        timer = setTimeout(poll, retryMs);
        retryMs = Math.min(retryMs * 2, 8000);
        return;
      }
      stop();
      callbacksRef.current.onError?.(error);
    }

    function poll() {
      if (!active()) return;
      // Request failures feed the retry path; a callback exception stops polling, reported once.
      startedAt = monotonicNow();
      void getEvents(sessionId, cursor.highest, POLL_WAIT_S, signal)
        .then(deliver, failed)
        .catch((error: unknown) => {
          if (!active()) throw error;
          stop();
          callbacksRef.current.onError?.({
            status: 0,
            error: "event_failed",
            message: "Could not process IQ events.",
          });
        });
    }

    stopRef.current = stop;
    poll();
    return stop;
  }, [sessionId]);
  return {
    stop: () => {
      stopRef.current?.();
    },
  };
}
