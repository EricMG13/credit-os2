import type { iqEvidenceApi } from "../connected/api/iqEvidenceApi";
import { call, callStatus, json } from "./api";
import type { EvidenceBreakdown } from "./EvidenceBreakdownCard";

import { isFailure } from "./refusals";
import type * as Wire from "./selectionTypes";

const selectionApi = "/connected/iq/selections";
export const getStarters = (signal?: AbortSignal) =>
  call<Wire.StartersReply>("/connected/iq/starters", { signal });
export const activateStarter = (body: Wire.StarterActivateRequest) =>
  call<Wire.StarterActivateReply>("/connected/iq/starters/activate", json("POST", body));
export const discardStarter = (body: Wire.StarterDiscardRequest) =>
  call<Wire.StarterDiscardReply>("/connected/iq/starters/discard", json("POST", body));
export const createSelection = (body: Wire.SelectionCreateRequest) =>
  call<Wire.SelectionOutcomeReply>(`${selectionApi}/create`, json("POST", body));
export async function resolveSelection(selectionRef: string | undefined, signal: AbortSignal) {
  if (selectionRef === undefined) return;
  try {
    return await call<Wire.SelectionOutcomeReply>(`${selectionApi}/resolve`, {
      ...json("POST", { selectionRef }),
      signal,
    });
  } catch (error) {
    if (isFailure(error) && error.status === 404) return null;
    throw error;
  }
}
export const refreshSelection = (body: Wire.SelectionRefreshRequest) =>
  call<Wire.SelectionOutcomeReply>(`${selectionApi}/refresh`, json("POST", body));
export const returnSelection = (body: Wire.SelectionReturnRequest) =>
  call<Wire.SelectionReturnReply>(`${selectionApi}/return`, json("POST", body));
export const chooseSelection = (body: Wire.SelectionChooserRequest, signal?: AbortSignal) =>
  call<Wire.SelectionChooserReply>(`${selectionApi}/chooser`, { ...json("POST", body), signal });

type ReadinessDimensions = {
  termsVersion?: string;
  instrument?: string;
  period?: string;
  event?: string;
  eventDate?: string;
};
type EvidenceQuery = Parameters<typeof iqEvidenceApi.check>[0] &
  ReadinessDimensions & { eventId?: string };
type LegacyEvidenceReply = Awaited<ReturnType<typeof iqEvidenceApi.checkSession>>;
export type EvidenceReply = LegacyEvidenceReply & {
  dimensions?: EvidenceBreakdown["dimensions"];
  readinessReceiptId?: string;
  query?: Record<string, string | null | undefined>;
};

export type SkillItem = {
  id: string;
  stage: number;
  name: string;
  blurb: string;
  mode: "read" | "draft_run" | "files" | "plan";
  topicScope: "one" | "many";
  requiresEvidenceCheck: boolean;
  viewFirstPoints: readonly string[];
  available: boolean;
  slice: number;
  unavailableReason: string | null;
  catalogKind?: "callable" | "catalog_only";
};

export type VerifiedMethodItem = {
  id: string;
  pluginId: string;
  pluginName: string;
  name: string;
  method: string | null;
  callable: boolean;
  verificationStatus:
    "verified" | "not_verified" | "changed_since_verified" | "method_changed" | "withheld";
  label: "verified" | "unverified" | null;
  withheldReason: string | null;
};

type TopicItem = {
  key: string;
  name: string;
  count?: number;
  label?: "public" | "private";
  memberKeys?: readonly string[];
};
type TopicGroup = { status: "ready" | "unavailable"; items: readonly TopicItem[] };

export type TopicsReply = {
  issuers: readonly {
    key: string;
    name: string;
    asOf: string | null;
    hasRun: boolean;
    runLabel?: "public" | "private" | null;
    publicKey?: string | null;
    ticker?: string | null;
    aliases?: readonly string[];
    badge?: string | null;
  }[];
  watchlists: readonly TopicItem[];
  sectors: TopicGroup;
  industries: TopicGroup;
  markets: { available: boolean; reason: string | null; items: readonly TopicItem[] };
};

export function listSkills(o: {
  stage?: number;
  query?: string;
  signal?: AbortSignal;
}): Promise<{ skills: readonly SkillItem[]; verifiedMethods?: readonly VerifiedMethodItem[] }> {
  const q = new URLSearchParams();
  if (o.stage !== undefined) q.set("stage", String(o.stage));
  q.set("q", o.query ?? "");
  return call(`/connected/iq/skills?${q.toString()}`, { signal: o.signal });
}

export function listTopics(query: string, signal?: AbortSignal): Promise<TopicsReply> {
  return call(`/connected/iq/topics?q=${encodeURIComponent(query)}`, { signal });
}

export type ViewFirstPoint = "direction" | "call" | "order_of_names" | "what_would_change";
export type ViewFirstRequired = {
  chainId: string;
  missingPoints: readonly ViewFirstPoint[];
  topicKey?: string | null;
  topicLabel?: string | null;
  stepIdx?: number | null;
  rev?: number | null;
};
type EvidenceOutcome = EvidenceReply["outcome"];
export type ChainMode = "auto" | "guided" | "grill";
export type ChainStepState =
  "queued" | "running" | "needs_you" | "blocked" | "stopped" | "failed" | "ready";
type ChainHead = {
  planKey: string;
  mode: ChainMode;
  thesisVersionId: number | null;
  evidenceOutcome: EvidenceOutcome;
};
type StepBase = {
  idx: number;
  skillId: string;
  dependsOn: readonly number[];
  topicLabel?: string | null;
};
export type ChainPlanReply = ChainHead & {
  holdPercent: string | null;
  fitsBudget: boolean;
  steps: readonly (StepBase & { topicKey: string; stepHoldPercent: string | null })[];
};
export type ChainReply = ChainHead & {
  id: string;
  sessionId: string;
  state: ChainStepState;
  rev: number;
  steps: readonly (StepBase & { topicKey: string | null; state: ChainStepState })[];
  thesisDrift?: { pinnedN: number; latestN: number; stale: boolean; label: string | null };
};
export const nextWorkflowStep = (chain: ChainReply) =>
  chain.steps.find(
    (step) =>
      ["queued", "needs_you", "stopped"].includes(step.state) &&
      step.dependsOn.every((idx) => chain.steps[idx]?.state === "ready"),
  );
export type RunDraftReply = {
  id: string;
  sessionId: string;
  issuerKey?: string;
  issuerName: string;
  purpose: string;
  label: "public" | "private" | null;
  state: "draft" | "queued" | "running" | "stopped" | "ready";
  deepLink: string;
};
export type AuthorizedRunDraft = Pick<RunDraftReply, "id" | "issuerName" | "purpose"> & {
  issuerKey: string;
  label: "public" | "private";
  state: "draft" | "queued";
};
export type ChainReq = ReadinessDimensions & {
  skills: readonly string[];
  topics: readonly string[];
  mode: ChainMode;
  thesisVersionId?: number;
  evidenceOutcome?: EvidenceOutcome;
  readinessReceiptId?: string;
  readinessReceiptIds?: Record<string, string>;
};
const u = (id: string, sub: string) => `/connected/iq/sessions/${encodeURIComponent(id)}/${sub}`;
const hdr = { "Content-Type": "application/json" };
const post = <T>(p: string, b: unknown): Promise<T> =>
  call(p, { method: "POST", headers: hdr, body: JSON.stringify(b) });
export function checkEvidence(s: string, query: EvidenceQuery): Promise<EvidenceReply> {
  const { terms_version, event_date, event_id, ...canonical } = query;
  return post<EvidenceReply>(u(s, "evidence-check"), {
    ...canonical,
    termsVersion: canonical.termsVersion ?? terms_version,
    eventDate: canonical.eventDate ?? event_date,
    eventId: canonical.eventId ?? event_id,
  });
}
type VfReq = { point: ViewFirstPoint; text: string; chainId?: string; thesisVersionId?: number };
export const recordViewFirst = (s: string, b: VfReq) =>
  post<{ id: number; point: ViewFirstPoint }>(u(s, "view-first"), b);
export const planChain = (s: string, b: ChainReq) => post<ChainPlanReply>(u(s, "chains/plan"), b);
export const startChain = (s: string, b: ChainReq & { acceptPrivate?: boolean }) =>
  callStatus<ChainReply>(u(s, "chains"), { method: "POST", headers: hdr, body: JSON.stringify(b) });
export const listChains = (s: string, signal?: AbortSignal) =>
  call<{ chains: ChainReply[] }>(u(s, "chains"), { signal });
type ContReq = {
  rev: number;
  viewFirst?: Record<string, string>;
  confirmStepIdx?: number;
  acceptPrivate?: boolean;
  stepPrompt?: string;
  acknowledgePrivateWarning?: boolean;
};
type ContinueChainReply = { status: string; chain: ChainReply; messageId?: number | null };
export const continueChain = (s: string, c: string, b: ContReq) =>
  post<ContinueChainReply>(u(s, `chains/${encodeURIComponent(c)}/continue`), b);
export const createRunDraft = (s: string, b: { issuerKey: string; purpose: string }) =>
  post<RunDraftReply>(u(s, "run-drafts"), b);
export const listRunDrafts = (s: string, signal?: AbortSignal) =>
  call<{ drafts: RunDraftReply[] }>(u(s, "run-drafts"), { signal });
export async function getRunDraft(
  draftId: string,
  signal?: AbortSignal,
): Promise<AuthorizedRunDraft> {
  return call<AuthorizedRunDraft>(`/connected/iq/run-drafts/${encodeURIComponent(draftId)}`, {
    signal,
  });
}
