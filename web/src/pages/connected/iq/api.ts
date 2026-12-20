import { useEffect, useState } from "react";
import { getContext, postJson, request, RequestError } from "../api";

const prefix = "/connected/iq";

/** The label drawn on a note whose figures the service has not checked. */
export const FIGURES_NOT_CHECKED = "figures not checked";
type InputId = number | `r${number}`;
type Author = { name: string; initials: string };
type InputState = "published" | "replaced" | "withdrawn";
type InputKind = "recommendation" | "research" | "note" | "reviewed";

type ReviewedInput = {
  id: InputId;
  rev: number;
  author: Author;
  committedAt: string;
  mine: boolean;
};

export type PublishedInput = ReviewedInput & {
  runAsOf: string | null;
  runAvailable: boolean;
  onThisRun: boolean;
  text: string | null;
  figuresUnchecked: boolean;
};

export type WithdrawnInput = {
  id: InputId;
  author: Author;
  committedAt: string;
  withdrawnBy: Author;
  withdrawnAt: string;
  reason: string | null;
};

export type Comparison =
  | { kind: "none"; text: string }
  | { kind: "agrees"; direction: string; text: string; computed: true }
  | { kind: "differs"; analyst: string; modelValue: string; text: string; computed: true };

export type PublishedRecommendation = ReviewedInput & {
  runAsOf: string | null;
  runAvailable: boolean;
  onThisRun: boolean;
  grade: string;
};

export type FollowerRecommendation = PublishedRecommendation & {
  agrees: boolean;
  label: string;
};

export type LeadingBlock = {
  leader: PublishedRecommendation | null;
  comparison: Comparison | null;
  followers: FollowerRecommendation[];
  withdrawn: WithdrawnInput[];
};

export type InputsReply = {
  run: { folder: string; asOf: string | null; latest: boolean };
  canWrite: boolean;
  canNote: boolean;
  notes: PublishedInput[];
  withdrawn: WithdrawnInput[];
  reviewed: ReviewedInput[];
  leading?: LeadingBlock | null;
};

type Badge = {
  kind: "recommendation" | "note" | "reviewed" | null;
  initials: string | null;
  name: string | null;
  dashed: boolean;
  others: number;
  differs?: boolean;
};

export type IssuerMark = Badge & { has: boolean; needs: boolean };
export type RunMark = Badge & { latestRun: string };
export type MarksReply = {
  issuers: Record<string, IssuerMark>;
  runs: Record<string, RunMark>;
};

type TopicRevision = { id: number; rev: number };
type AdminInput = { kind: InputKind } & (
  (PublishedInput & { state: "published" }) | (WithdrawnInput & { state: "withdrawn" })
);
export type UnmatchedReply = {
  topics: (TopicRevision & { key: string; inputs: AdminInput[] })[];
  issuers: {
    run: string;
    key: string;
    name: string;
    topic: (TopicRevision & { inputs: number }) | null;
  }[];
};

export type AssignBody = {
  run: string;
  reason: string;
  sourceRev: number;
  targetKey: string;
} & ({ targetTopicId: number; targetRev: number } | { targetTopicId: null; targetRev: null });

type InputRevision = { id: InputId; rev: number; state: InputState };
type MoveRevision = { source: TopicRevision; target: TopicRevision | null };
export type Conflict<Current = InputRevision | MoveRevision> = {
  error: "revision_conflict";
  message: string;
  current: Current;
};

const refusals = [
  "library_unavailable",
  "private_case",
  "source_matched",
  "iq_unavailable",
] as const;
type RefusalCode = (typeof refusals)[number];
export type Refusal = { error: RefusalCode; message: string; reason?: string };
export type WriteFailure<Current = InputRevision | MoveRevision> = Conflict<Current> | Refusal;

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isInputRevision(value: unknown): value is InputRevision {
  if (!record(value) || Object.keys(value).length !== 3) return false;
  const { id, rev, state } = value;
  return (
    (Number.isInteger(id) || (typeof id === "string" && /^r[1-9][0-9]*$/u.test(id))) &&
    Number.isInteger(rev) &&
    (state === "published" || state === "replaced" || state === "withdrawn")
  );
}

function isTopicRevision(value: unknown): value is TopicRevision {
  return (
    record(value) &&
    Object.keys(value).length === 2 &&
    Number.isInteger(value.id) &&
    Number.isInteger(value.rev)
  );
}

function isMoveRevision(value: unknown): value is MoveRevision {
  return (
    record(value) &&
    Object.keys(value).length === 2 &&
    isTopicRevision(value.source) &&
    (value.target === null || isTopicRevision(value.target))
  );
}

function isRefusalCode(value: unknown): value is RefusalCode {
  return refusals.some((code) => code === value);
}

function parseFailure<Current>(
  body: Record<string, unknown>,
  isCurrent?: (value: unknown) => value is Current,
): WriteFailure<Current> | undefined {
  const { error, message, current, reason } = body;
  const fields = Object.keys(body).length;
  if (typeof message !== "string") return undefined;
  if (error === "revision_conflict" && fields === 3 && isCurrent?.(current)) {
    return { error, message, current };
  }
  if (!isRefusalCode(error) || "current" in body) return undefined;
  if (fields === 2) return { error, message };
  if (fields === 3 && error === "iq_unavailable" && typeof reason === "string") {
    return { error, message, reason };
  }
  return undefined;
}

export class IqRequestError extends RequestError {
  constructor(
    message: string,
    status: number,
    readonly hasJsonError = false,
  ) {
    super(message, status);
  }
}

async function requestIq<Reply, Current = never>(
  route: string,
  init: RequestInit,
  isCurrent?: (value: unknown) => value is Current,
): Promise<Reply | WriteFailure<Current>> {
  const response = await fetch(prefix + route, { cache: "no-store", ...init });
  const body: unknown = await response.json().catch(() => null);
  if (record(body)) {
    if (response.ok && !("error" in body)) return body as Reply;
    if (response.status === 409) {
      const failure = parseFailure(body, isCurrent);
      if (failure) return failure;
    } else if (typeof body.error === "string") {
      throw new IqRequestError(body.error, response.status, true);
    }
  }
  throw new IqRequestError(
    `The service could not complete this request (${String(response.status)}).`,
    response.status,
    false,
  );
}

export const getInputs = (run: string, signal: AbortSignal) =>
  request<InputsReply>(`${prefix}/inputs?run=${encodeURIComponent(run)}`, { signal });

export const getMarks = (signal: AbortSignal) => request<MarksReply>(`${prefix}/marks`, { signal });

type NoteBody = { kind: "note"; run: string; text: string; publicConfirmed: boolean };
type ReviewedBody = { kind: "reviewed"; run: string };

export function postInput(body: NoteBody): Promise<PublishedInput | WriteFailure<InputRevision>>;
export function postInput(body: ReviewedBody): Promise<ReviewedInput | WriteFailure<InputRevision>>;
export function postInput(body: NoteBody | ReviewedBody) {
  return requestIq<PublishedInput | ReviewedInput, InputRevision>(
    "/inputs",
    postJson(body),
    isInputRevision,
  );
}

type WithdrawBody = { rev: number; reason?: string; run?: string };

export async function withdrawInput(
  ...[id, body]:
    [id: number, body: WithdrawBody] | [id: InputId, body: WithdrawBody & { run: string }]
) {
  if (typeof id === "string" && !body.run) {
    throw new Error("A run is required to withdraw a private Reviewed mark.");
  }
  return requestIq<WithdrawnInput, InputRevision>(
    `/inputs/${encodeURIComponent(id)}/withdraw`,
    postJson(body),
    isInputRevision,
  );
}

export const getUnmatched = (signal: AbortSignal) =>
  requestIq<UnmatchedReply>("/unmatched", { signal });

export const assignTopic = (id: number, body: AssignBody) =>
  requestIq<{ target: number; rev: number }, MoveRevision>(
    `/unmatched/${encodeURIComponent(id)}/assign`,
    postJson(body),
    isMoveRevision,
  );

const CAPABILITY_RETRY_BASE_MS = 1000;
const CAPABILITY_RETRY_MAX_MS = 8000;
const CAPABILITY_MAX_RETRIES = 3;

let capability: boolean | undefined;
let capabilityRead: Promise<boolean | undefined> | undefined;
let capabilityRetries = 0;
let capabilityRetryTimer: ReturnType<typeof setTimeout> | undefined;
let onlineListening = false;
const capabilityListeners = new Set<(value: boolean | undefined) => void>();

function clearCapabilityRetry() {
  if (capabilityRetryTimer !== undefined) {
    clearTimeout(capabilityRetryTimer);
    capabilityRetryTimer = undefined;
  }
}

function onCapabilityOnline() {
  if (capability !== undefined || capabilityListeners.size === 0) return;
  capabilityRetries = 0;
  clearCapabilityRetry();
  void readCapability();
}

function syncCapabilitySubscriptions() {
  const want = capabilityListeners.size > 0 && capability === undefined;
  if (typeof window !== "undefined") {
    if (want && !onlineListening) {
      window.addEventListener("online", onCapabilityOnline);
      onlineListening = true;
    } else if (!want && onlineListening) {
      window.removeEventListener("online", onCapabilityOnline);
      onlineListening = false;
    }
  }
  if (capabilityListeners.size === 0) {
    clearCapabilityRetry();
  }
}

function scheduleCapabilityRetry() {
  if (
    capability !== undefined ||
    capabilityRead !== undefined ||
    capabilityRetryTimer !== undefined ||
    capabilityListeners.size === 0 ||
    capabilityRetries >= CAPABILITY_MAX_RETRIES
  ) {
    return;
  }
  const delay = Math.min(
    CAPABILITY_RETRY_MAX_MS,
    CAPABILITY_RETRY_BASE_MS * 2 ** capabilityRetries,
  );
  capabilityRetries += 1;
  capabilityRetryTimer = setTimeout(() => {
    capabilityRetryTimer = undefined;
    if (capability === undefined && capabilityListeners.size > 0) {
      void readCapability();
    }
  }, delay);
}

/** Test-only: forgets the cached analyst-inputs capability so the next mount reads it again. */
export function resetIqCapabilityForTests() {
  capability = undefined;
  capabilityRead = undefined;
  capabilityRetries = 0;
  clearCapabilityRetry();
  capabilityListeners.clear();
  syncCapabilitySubscriptions();
}

function readCapability() {
  if (capabilityRead === undefined) {
    clearCapabilityRetry();
    const pending: Promise<boolean | undefined> = getContext(new AbortController().signal)
      .then(({ iqInputs }) => {
        if (capabilityRead !== pending) return iqInputs;
        capability = iqInputs;
        capabilityRetries = 0;
        clearCapabilityRetry();
        syncCapabilitySubscriptions();
        capabilityListeners.forEach((listener) => {
          listener(iqInputs);
        });
        return iqInputs;
      })
      .catch((error: unknown) => {
        console.error("Could not load the analyst inputs capability", error);
        if (capabilityRead === pending) {
          capabilityRead = undefined;
          scheduleCapabilityRetry();
        }
        // The failure is logged above and undefined keeps the IQ block hidden.
        return undefined;
      });
    capabilityRead = pending;
  }
  return capabilityRead;
}

export function useIqInputs(): boolean | undefined {
  const [enabled, setEnabled] = useState(capability);
  useEffect(() => {
    let mounted = true;
    const listener = (value: boolean | undefined) => {
      if (mounted) setEnabled(value);
    };
    if (
      capabilityListeners.size === 0 &&
      capability === undefined &&
      capabilityRead === undefined &&
      capabilityRetryTimer === undefined
    ) {
      capabilityRetries = 0;
    }
    capabilityListeners.add(listener);
    syncCapabilitySubscriptions();
    void (capability !== undefined ? Promise.resolve(capability) : readCapability()).then(listener);
    return () => {
      mounted = false;
      capabilityListeners.delete(listener);
      syncCapabilitySubscriptions();
    };
  }, []);
  return enabled;
}
