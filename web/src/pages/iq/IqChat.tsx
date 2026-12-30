import { DraftLink } from "../../clean-sheet/CleanShell";
import { ArrowLeft, ClockRewind, LayoutLeft, XClose } from "@untitledui/icons";
import {
  Suspense,
  useCallback,
  useEffect,
  useEffectEvent,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type ComponentProps,
} from "react";
import { useReducedMotionConfig } from "motion/react";
import type { Key } from "react-aria-components";
import { Tab, TabList, TabPanel, Tabs } from "@/components/application/tabs/tabs";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { PageNotFound } from "../../clean-sheet/RecoveryStates";
import { readAccountState, type Account } from "../connected/account";
import { RequestError } from "../connected/api";
import {
  editionGovernance,
  isRedactedReplay,
  notesApi,
  TERMINAL_EDITION_STATUSES,
  type Note,
  type NoteOperationReceipt,
} from "../connected/api/notesApi";
import { retryableLazy, TabLoadBoundary } from "../connected/retryableLazy";
import { selectionReturnDestination } from "../connected/selectionReturn";
import { useWide } from "../signal/parts/useWide";
import { useResource } from "../connected/useResource";
import {
  continueChat,
  createSession,
  getBudget,
  getEvents,
  getSession,
  isRefusedTurn,
  sendMessage,
  type SentMessage,
  stopAnswer,
  useEvents,
  type TranscriptFailure as Failure,
  type MessageReply,
  type RefusedTurnReceipt,
  type TranscriptEntry,
  type SessionTranscriptReply as SessionReply,
} from "./api";
import type { EventReply, ToolEventReply } from "./api";
import {
  applyLiveEvent,
  applySavedSession,
  applyWithholdingSignal,
  EMPTY_RESULTS,
  hiddenMessageIds,
  normalizeLegacyMessage,
  redactCachedSession,
  UNAVAILABLE,
  type TypedResultState,
} from "./eventReducer";
import * as V2 from "./apiV2";
import { IqWorkspacePreview } from "./IqWorkspacePreview";
import { SelectionUnavailable } from "./SelectionUnavailable";
import { DataSourceObservation, DataSourcePicker } from "./DataSourcePicker";
import { AppComposerPanel } from "./apps/AppComposerPanel";
import { BlankPicker } from "./BlankPicker";
import {
  LIBRARY_UNAVAILABLE,
  SAVE_VIEW_FIRST,
  createFromSavedView,
  refreshChangedSelection,
  refusedPoll,
  selectionMessage,
  selectionDetails,
  turnBinding,
} from "./selectionAdapter";
import type {
  SelectionCreateRequest,
  SelectionOutcomeReply,
  StarterItem,
  WorkspaceFlagsReply,
} from "./selectionTypes";
import { AdminRead } from "./AdminRead";
import { AttachFile } from "./AttachFile";
import { BudgetMeter } from "./BudgetMeter";
import { CommandMenus, type PickedSkill, type PickedTopic as MenuTopic } from "./CommandMenus";
import { Composer, type MenuAction } from "./Composer";
import { EvidenceBreakdownCard, type EvidenceBreakdown } from "./EvidenceBreakdownCard";
import { InspectorPane } from "./InspectorPane";
import { cancelQueued, editQueued, enqueueMessage, forkSession, resumeQueue } from "./iq1bApi";
import type { ForkRequest } from "./iq1bApi";
import { MessageList } from "./MessageList";
import { useBoundNote } from "./modes/useBoundNote";
import * as KeepQueue from "./modes/keepQueue";
import type CompareMatrixMode from "./modes/CompareMatrixMode";
import ModelMode from "./modes/ModelMode";
import type { default as NoteEditorMode, EditorNote, Promotion } from "./modes/NoteEditorMode";
import type PublishedMode from "./modes/PublishedMode";
import type { ClaimCheck } from "./PrePublishInspector";
import { QueueTray } from "./QueueTray";
import { PrivateCard } from "./PrivateCard";
import { SessionSidebar, SessionTitle } from "./SessionSidebar";
import { CopyTextButton } from "./StructuredBody";
import { hasIssuerDimensions, type GrillAnswerBinding } from "./ToolTimeline";
import type {
  CompareResult,
  InspectorTab,
  MessageRetryPayload,
  ProvenancePill,
  Staleness,
} from "./workbenchTypes";
import { WorkflowCards, type WorkflowAction } from "./WorkflowCards";
import {
  AMBIGUOUS_ISSUER,
  CLEAN_MODE_CHOICE,
  IQ_OFF_TITLE,
  OPENING_EMPTY_NOTICE,
  OPENING_SUMMARY_NOTICE,
  RELOAD_NOTICE,
  SUMMARISING_NOTICE,
  T8_HEADLINE,
  T8_REMEDY,
  WEB_LOCK_MESSAGES,
  WEB_UNAVAILABLE,
  continuedSessionId,
  immediateNotice,
  iqOffReason,
  isFailure,
  isPageMissingFailure,
  openingKindFromNotice,
  stoppedNotice,
  webRefusal,
  workflowRefusal,
  type Notice,
  type OpeningKind,
} from "./refusals";

const AskModeChunk = retryableLazy(() => import("./modes/AskMode"));
const NoteModeChunk = retryableLazy<NonNullable<ComponentProps<typeof NoteEditorMode>>>(
  () => import("./modes/NoteEditorMode"),
);
const CompareModeChunk = retryableLazy<NonNullable<ComponentProps<typeof CompareMatrixMode>>>(
  () => import("./modes/CompareMatrixMode"),
);
const PublishedModeChunk = retryableLazy<NonNullable<ComponentProps<typeof PublishedMode>>>(
  () => import("./modes/PublishedMode"),
);
const NOTE_MODES = [
  ["note", "Note", NoteModeChunk],
  ["compare", "Compare", CompareModeChunk],
  ["published", "Published", PublishedModeChunk],
] as const;
const ASK_PANEL = "flex min-h-0 min-w-0 flex-1";
const PANE_CONTROL = "cs-util-btn min-h-8 text-text-small-strong";
const HISTORY_PILL =
  "inline-flex w-fit max-w-full items-center gap-1.5 rounded-lg border border-border-subtle bg-surface-subtle px-2 py-1 text-small text-text-small-strong";
const WORK_OBJECTS = [
  ["context", "Note", "aria-pressed:bg-pastel-violet-fill"],
  ["sources", "Evidence", "aria-pressed:bg-pastel-teal-fill"],
  ["activity", "Tasks", "aria-pressed:bg-pastel-amber-fill"],
] as const;
const TRANSCRIPT_BOTTOM_TOLERANCE = 4;
type DeltaChunk = { seq: number; messageId: number; body: string };
type CreatedSession = Awaited<ReturnType<typeof createSession>>;
type SearchOptions = { cosEnabled: boolean; webEnabled?: boolean; retainHistory?: boolean };
type UnsentTurn = { text: string; picks: MessageRetryPayload; clearComposer: boolean };
type SourceRefusal = { text: string; retry?: UnsentTurn; candidates?: Failure["candidates"] };
type ResearchNote = EditorNote & {
  issuer_id?: string | null;
  claims?: readonly ClaimCheck[];
  hasUncheckedProse?: boolean;
  mnpiBlocked?: boolean;
  staleness?: Staleness | null;
};
type ReviewMetadata = Pick<Note, "id" | "rev" | "reviewStateToken" | "openReviewCount">;
type ComparisonRevocation = {
  sessionId: string;
  resultIds: readonly string[];
  messageIds: readonly number[];
  renewed?: boolean;
};
type Revocation = {
  sources?: readonly ComparisonRevocation[];
  noteIds?: readonly number[];
  expandInitialNotes?: boolean;
  confirmedNotes?: ReadonlySet<number>;
  directNoteDenial?: boolean;
  sticky?: boolean;
};

function withReviewMetadata<T extends ReviewMetadata>(item: T, metadata?: ReviewMetadata): T {
  if (metadata?.id !== item.id || metadata.rev !== item.rev) return item;
  const { reviewStateToken, openReviewCount } = metadata;
  return { ...item, reviewStateToken, openReviewCount };
}

function reconcileListedEdition(current: ResearchNote | undefined, listed?: Note) {
  if (
    !listed ||
    current?.id !== listed.id ||
    listed.rev < current.rev ||
    isRedactedReplay(current)
  ) {
    return current;
  }
  if (
    !TERMINAL_EDITION_STATUSES.has(current.status) ||
    !TERMINAL_EDITION_STATUSES.has(listed.status)
  )
    return withReviewMetadata(current, listed);
  return listed.rev === current.rev ? { ...current, ...editionGovernance(listed) } : listed;
}

function comparisonSource(
  sessionId: string,
  resultId?: string | null,
  messageId?: number | null,
): ComparisonRevocation {
  return {
    sessionId,
    resultIds: resultId ? [resultId] : [],
    messageIds: messageId == null ? [] : [messageId],
  };
}

function matchesRevocation(
  source: ComparisonRevocation,
  resultId: string | undefined,
  messageId: number | null,
) {
  return (
    (!source.resultIds.length && !source.messageIds.length) ||
    (resultId !== undefined && source.resultIds.includes(resultId)) ||
    (messageId !== null && source.messageIds.includes(messageId))
  );
}

function keptSources(note: ResearchNote): ComparisonRevocation[] {
  return (
    note.entries?.flatMap((entry) => {
      const linked = entry.typedResult ?? entry.typed_result;
      if (entry.source_session_id === null || (!linked && entry.source_message_id === null))
        return [];
      return [comparisonSource(entry.source_session_id, linked?.resultId, entry.source_message_id)];
    }) ?? []
  );
}

function isComparisonLink(
  link: ComparisonRevocation,
  results: ReadonlyMap<string, TypedResultState>,
  comparisons: ReadonlyMap<string, readonly V2.TypedComparisonItem[]>,
) {
  if (link.resultIds.length) return true;
  const matchesMessage = (item: { messageId: number | null }) =>
    item.messageId !== null && link.messageIds.includes(item.messageId);
  return (
    comparisons.get(link.sessionId)?.some(matchesMessage) ||
    Object.values(results.get(link.sessionId)?.byId ?? {}).some(
      (item) => item.available && item.kind === "comparison" && matchesMessage(item),
    )
  );
}

function deniedNoteSources(
  note: ResearchNote,
  live: ReadonlyMap<string, TypedResultState>,
  sticky: ReadonlyMap<string, TypedResultState>,
): ComparisonRevocation[] {
  return keptSources(note).flatMap((link) => {
    const states = [live.get(link.sessionId), sticky.get(link.sessionId)];
    if (states.some((state) => state?.unscopedWithholding)) {
      return [comparisonSource(link.sessionId)];
    }
    const resultIds = link.resultIds.filter((id) =>
      states.some((state) => state?.withheldIds.has(id)),
    );
    const messageIds = link.messageIds.filter((id) =>
      states.some((state) => state?.withheldMessageIds.has(id)),
    );
    return resultIds.length || messageIds.length
      ? [{ sessionId: link.sessionId, resultIds, messageIds }]
      : [];
  });
}

function hasDeniedNoteSource(
  note: ResearchNote,
  live: ReadonlyMap<string, TypedResultState>,
  sticky: ReadonlyMap<string, TypedResultState>,
) {
  return deniedNoteSources(note, live, sticky).length > 0;
}

function inferComparisonRevocations(
  initialNotes: readonly number[],
  noteLinks: ReadonlyMap<number, readonly ComparisonRevocation[]>,
  revisions: ReadonlyMap<number, number>,
  isComparison: (link: ComparisonRevocation) => boolean,
  confirmedNotes: ReadonlySet<number> | undefined,
  ambiguousPredecessors: ReadonlySet<number | undefined>,
) {
  const inferred: ComparisonRevocation[] = [];
  const unexpandedLinks: ComparisonRevocation[] = [];
  const comparisonMessages = new Set<string>();
  for (const links of noteLinks.values()) {
    for (const link of links) {
      if (!isComparison(link)) continue;
      for (const id of link.messageIds) comparisonMessages.add(`${link.sessionId}:${String(id)}`);
    }
  }
  for (const id of initialNotes) {
    const prior = revisions.get(id);
    const accessAmbiguous =
      ambiguousPredecessors.has(id) || (prior !== undefined && confirmedNotes?.has(prior));
    const distinctLinks = new Map<string, ComparisonRevocation>();
    for (const link of noteLinks.get(id) ?? []) {
      if (
        link.resultIds.length ||
        link.messageIds.some((mid) => comparisonMessages.has(`${link.sessionId}:${String(mid)}`))
      ) {
        const key = JSON.stringify([link.sessionId, link.resultIds[0], link.messageIds[0]]);
        distinctLinks.set(key, link);
      }
    }
    // With a visible relative, recheck whether the denial extends to the shared source.
    for (const link of distinctLinks.values()) {
      if (distinctLinks.size === 1 && !accessAmbiguous) inferred.push(link);
      else unexpandedLinks.push(link);
    }
  }
  return { inferred, unexpandedLinks };
}

function linkedRevocations(
  initialSources: readonly ComparisonRevocation[],
  initialNotes: readonly number[],
  noteLinks: ReadonlyMap<number, readonly ComparisonRevocation[]>,
  revisions: ReadonlyMap<number, number>,
  isComparison: (link: ComparisonRevocation) => boolean,
  {
    expandInitialNotes = !initialSources.length,
    confirmedNotes,
    publishedSuccessors,
  }: Pick<Revocation, "expandInitialNotes" | "confirmedNotes"> & {
    publishedSuccessors?: ReadonlySet<number>;
  },
) {
  // A direct denial leaves a cached successor's access unresolved. Recheck shared sources.
  const ambiguousPredecessors = new Set(
    publishedSuccessors
      ? revisions.values()
      : [...(confirmedNotes ?? [])].map((id) => revisions.get(id)),
  );
  const { inferred, unexpandedLinks } = expandInitialNotes
    ? inferComparisonRevocations(
        initialNotes,
        noteLinks,
        revisions,
        isComparison,
        confirmedNotes,
        ambiguousPredecessors,
      )
    : { inferred: [], unexpandedLinks: [] };
  const sources = new Set([...initialSources, ...inferred]);
  const notes = new Set(initialNotes);
  const currentSources = [...sources];
  for (const [id, links] of noteLinks) {
    if (
      !notes.has(id) &&
      links.some((link) =>
        currentSources.some(
          (source) =>
            link.sessionId === source.sessionId &&
            matchesRevocation(source, link.resultIds[0], link.messageIds[0] ?? null),
        ),
      )
    ) {
      notes.add(id);
    }
  }
  // A predecessor's detail denial is ambiguous for any published successors.
  // A fresh listing can confirm access to either side of the revision link.
  const protectedSuccessors = confirmedNotes ?? publishedSuccessors;
  for (const id of notes) {
    const prior = revisions.get(id);
    if (prior !== undefined && !confirmedNotes?.has(prior)) notes.add(prior);
    for (const [successor, predecessor] of revisions) {
      if (predecessor === id && !protectedSuccessors?.has(successor)) notes.add(successor);
    }
  }
  return { sources, notes, unexpandedLinks };
}

function comparisonMessageResult(message: MessageReply) {
  return (message.typedResults ?? (message.typedResult ? [message.typedResult] : [])).find(
    (result) => result.available && result.kind === "comparison",
  );
}
type PendingPrivate = UnsentTurn & {
  sessionId: string;
  rev: number;
  created: boolean;
  search: SearchOptions;
  warn?: { matchedCount: number; scanIncomplete: boolean };
};
type InspectorChoice = {
  basis: InspectorTab | null;
  tab: InspectorTab | null;
  attention?: string | object | null;
  focus?: boolean;
};
type PickedTopic = MenuTopic & { memberKeys?: readonly string[] };
type ReadinessTopic = Omit<PickedTopic, "name"> & { name?: string };
const READINESS_DIMENSION_KEYS = [
  "termsVersion",
  "instrument",
  "period",
  "event",
  "eventDate",
] as const;
type ReadinessDimensions = Pick<V2.ChainReq, (typeof READINESS_DIMENSION_KEYS)[number]>;
type BoundEv = NonNullable<Awaited<ReturnType<typeof checkTopicEvidence>>>;
type PlanContext = { skillsKey: string; rerunPrompt?: string };
type BoundPlan = {
  topicsKey: string | null;
  reply: V2.ChainPlanReply;
  request: V2.ChainReq;
} & PlanContext;
const UNPRINTABLE_NON_NEWLINE = /(?!\n)[\p{Cc}\p{Cf}\p{Cs}]/u;
const PURPOSE_BY_SKILL = new Map([
  ["earnings-refresh", "earnings_update"],
  ["earnings-quality", "earnings_update"],
  ["liquidity", "covenant_refinancing"],
  ["covenants", "covenant_refinancing"],
  ["relative-value", "relative_value"],
]);
const isDirect = (s: V2.SkillItem) =>
  s.available &&
  (s.mode === "read" || s.mode === "plan") &&
  !s.requiresEvidenceCheck &&
  !s.viewFirstPoints.length;
function sendPicks({ topicIds, skillIds, skillTopicId }: MessageRetryPayload) {
  const t = skillIds?.length && skillTopicId ? [skillTopicId] : topicIds;
  return { topicIds: t?.length ? t : undefined, skillIds: skillIds?.length ? skillIds : undefined };
}
function chainPrompt(
  cache: Map<string, string>,
  sid: string,
  cid: string,
  prompt?: string,
  field = "step-prompt",
) {
  const key = `iq-${field}:${sid}:${cid}`;
  try {
    if (prompt === undefined) return (cache.get(key) ?? sessionStorage.getItem(key)) || undefined;
    cache.set(key, prompt);
    if (prompt) sessionStorage.setItem(key, prompt);
    else sessionStorage.removeItem(key);
  } catch (error: unknown) {
    console.warn("IQ workflow prompt storage is unavailable", error);
  }
  return undefined;
}
type ContinuationConfirmation = {
  viewFirst?: Record<string, string>;
  viewFirstTarget?: Pick<V2.ViewFirstRequired, "chainId" | "stepIdx" | "rev" | "topicKey">;
  confirmStepIdx?: number;
  accept?: boolean;
  acknowledge?: boolean;
};
type SendAttempt = { key: string; id: string };
function newSendOperationId() {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}
const unconfirmedSend = (error: unknown) =>
  isFailure(error) && (error.status === 0 || error.status >= 500 || error.status < 300);
const INIT_WF = {
  chains: null as { id: string; items: readonly V2.ChainReply[] } | null,
  drafts: null as { id: string; items: readonly V2.RunDraftReply[] } | null,
  ev: null as BoundEv | null,
  termsVersion: "",
  requests: new Map<string, V2.ChainReq>(),
  plan: null as BoundPlan | null,
  mode: "auto" as V2.ChainMode,
  vf: null as V2.ViewFirstRequired | null,
  busy: false,
  err: null as string | null,
  priv: null as { action: WorkflowAction; decision: ContinuationConfirmation } | null,
  warning: null as
    | (NonNullable<PendingPrivate["warn"]> & {
        chain: V2.ChainReply;
        decision: ContinuationConfirmation;
      })
    | null,
};
type WfState = typeof INIT_WF;
const upsert = <T extends { id: string }>(
  p: { id: string; items: readonly T[] } | null,
  id: string,
  v: T,
) => ({ id, items: p?.id === id ? [...p.items.filter((x) => x.id !== v.id), v] : [v] });
type ReloadRequest = { id: string; nonce: number };
const workflowEpochReconciled = (state: TypedResultState) =>
  state.reconciledEpoch === state.entitlementEpoch;
const scopedTranscriptState = (state: TypedResultState) =>
  state.unscopedWithholding ? state : { ...state, reconciledEpoch: state.entitlementEpoch };

function snapshotWithholdsSession(snapshot: SessionReply) {
  if (!snapshot.withheld) return false;
  // Read the server's scope before local redaction can add result or message markers.
  return applySavedSession(EMPTY_RESULTS, snapshot, {
    requestEpoch: 0,
    authoritative: false,
  }).unscopedWithholding;
}

type SessionLoad = ReloadRequest & { requestEpoch: number } & (
    | { ok: true; session: SessionReply; unscopedWithholding: boolean }
    | { ok: false; failure: Failure }
  );

const EMPTY_BUDGET: SessionReply["budget"] = {
  percent: null,
  state: "OK",
  cause: null,
  since: null,
  remedy: null,
};
const defaultNavigate = (path: string) => {
  window.history.pushState(null, "", path);
};

const stripToken = (t: string, a: number, b: number) =>
  !t.slice(0, a).trim() && !t.slice(b) ? "" : t.slice(0, a) + t.slice(b);

const selectionKey = (keys: readonly string[]) =>
  [...new Set(keys.filter(Boolean))].sort().join("\0");

const READINESS_ORDER = ["use_run", "use_run_with_gap", "use_files", "draft_run"];
const NO_READINESS_ISSUERS = "Select an issuer or a group with members to check evidence.";
const isAggregateTopic = (key: string) => /^(watchlist|sector|industry|market):/u.test(key);

function readinessTopics(
  topics: readonly ReadinessTopic[],
  catalog: V2.TopicsReply,
): readonly ReadinessTopic[] {
  const groups = [...catalog.watchlists, ...catalog.sectors.items, ...catalog.industries.items];
  const byKey = new Map<string, ReadinessTopic>(
    [...topics, ...groups, ...catalog.issuers].map((topic) => [topic.key, topic]),
  );
  return topics.flatMap((picked) => {
    const topic = byKey.get(picked.key) ?? picked;
    return Array.isArray(topic.memberKeys)
      ? topic.memberKeys.map((key: string) => byKey.get(key) ?? { key })
      : [topic];
  });
}

async function checkTopicEvidence(
  sessionId: string,
  topics: readonly ReadinessTopic[],
  privateSession: boolean,
  dimensions: ReadinessDimensions,
  canProceed: () => boolean,
  loadCatalog: (refresh: boolean) => Promise<V2.TopicsReply>,
  reload = false,
) {
  const refresh = reload || topics.some(({ key }) => isAggregateTopic(key));
  const needsAlias = !privateSession && topics.some(({ publicKey }) => publicKey === undefined);
  const members =
    refresh || needsAlias ? readinessTopics(topics, await loadCatalog(refresh)) : topics;
  if (!canProceed() || !members.length || members.some(({ key }) => isAggregateTopic(key)))
    return null;
  const unique = [...new Map(members.map((member) => [member.key, member])).values()];
  const checked = await Promise.all(
    unique.map(async ({ key, name, publicKey }) => {
      const issuerKey = privateSession ? key : (publicKey ?? key);
      const reply = await V2.checkEvidence(sessionId, { issuerKey, ...dimensions });
      return { key, name, reply };
    }),
  );
  const receipts = Object.fromEntries(
    checked.flatMap(({ key, reply }) =>
      reply.readinessReceiptId ? [[key, reply.readinessReceiptId]] : [],
    ),
  );
  const { name: issuerName, reply } = checked.reduce((worst, next) =>
    READINESS_ORDER.indexOf(next.reply.outcome) > READINESS_ORDER.indexOf(worst.reply.outcome)
      ? next
      : worst,
  );
  return {
    sessionId,
    topicsKey: selectionKey(topics.map(({ key }) => key)),
    dimensions,
    issuerName,
    reply,
    receipts:
      unique.length === 1 && !topics.some(({ key }) => isAggregateTopic(key))
        ? { readinessReceiptId: reply.readinessReceiptId }
        : { readinessReceiptIds: Object.keys(receipts).length ? receipts : undefined },
  };
}

function isDraftTurn(message: TranscriptEntry): message is MessageReply & { draft: true } {
  return !isRefusedTurn(message) && message.draft;
}

function makeTurn(
  id: number,
  seq: number,
  role: string,
  body: string,
  draft: boolean,
): MessageReply {
  const base = { kind: "turn", cause: null, cites: [], pins: [], flags: [] };
  return { ...base, id, seq, role, body, state: draft ? "saved" : "complete", draft };
}

function sessionFromCreated(created: CreatedSession): SessionReply {
  return {
    id: created.id,
    label: created.label,
    state: "open",
    rev: created.rev,
    lastSeq: 0,
    messages: [],
    files: [],
    budget: EMPTY_BUDGET,
    adminReads: [],
  };
}

function sessionHasDeskHistory(session: SessionReply | null): boolean {
  return (
    session?.deskHistory ?? session?.messages.some((message) => !isRefusedTurn(message)) ?? false
  );
}

function initialQuestion() {
  const query = new URLSearchParams(window.location.search);
  return query.get("prompt") ?? "";
}

function initialNoteId(query: URLSearchParams, resumeDraft: boolean) {
  const value =
    query.get("mode") === "note" || resumeDraft ? query.get("noteId") : query.get("note");
  const id = value && /^\d+$/.test(value) ? Number(value) : 0;
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

function keepAnswer(
  {
    sourceSessionId,
    sourceMessageId,
    sourceResultId,
    sourceResultVersion,
    text,
  }: Pick<
    KeepQueue.KeepRequest,
    "sourceSessionId" | "sourceMessageId" | "sourceResultId" | "sourceResultVersion" | "text"
  >,
  enabled: boolean,
  target?: { id: number; rev: number },
) {
  const source = {
    operationId: crypto.randomUUID(),
    sourceSessionId,
    sourceMessageId,
    sourceResultId,
    sourceResultVersion,
    text,
  };
  return KeepQueue.enqueueKeep(
    target
      ? { ...source, targetNoteId: target.id, expectedRev: target.rev }
      : { ...source, targetNoteId: null },
    enabled,
  );
}

function KeepNotices({
  items,
  enabled,
  openNoteId,
}: {
  items: readonly KeepQueue.KeepItem[];
  enabled: boolean;
  openNoteId: number | null;
}) {
  const region = useRef<HTMLElement>(null);
  function dismiss(operationId: string) {
    region.current?.focus();
    KeepQueue.dismissItem(operationId);
  }
  return (
    <section
      ref={region}
      tabIndex={-1}
      aria-label="Keep to note"
      className="max-h-[30dvh] shrink-0 overflow-auto px-4"
    >
      {items.map((item) => {
        const { targetNoteId } = item;
        return (
          <div key={item.operationId} className="flex flex-wrap items-center gap-2 py-1 text-small">
            {item.status === "pending" && <p role="status">Keeping answer…</p>}
            {item.status === "completed" && (
              <p role="status">
                Answer kept.
                {openNoteId !== item.receipt.note.id && (
                  <>
                    {" "}
                    <DraftLink id={item.receipt.note.id}>Open draft</DraftLink>
                  </>
                )}
              </p>
            )}
            {item.status === "refused" && <p role="alert">{item.message}</p>}
            {item.status === "failed" && (
              <>
                <p role="alert">Couldn’t confirm the Keep.</p>
                <Button
                  size="sm"
                  color="secondary"
                  isDisabled={!enabled}
                  onPress={() => {
                    region.current?.focus();
                    void KeepQueue.retryKeep(item.operationId, enabled);
                  }}
                >
                  Retry Keep
                </Button>
              </>
            )}
            {item.status === "stale" && (
              <div className="grid gap-2">
                <p role="alert">The draft changed. Your answer is still here.</p>
                <p className="whitespace-pre-wrap wrap-anywhere">{item.text}</p>
                <details>
                  <summary>Compare with latest</summary>
                  <p className="whitespace-pre-wrap wrap-anywhere">{item.currentText}</p>
                </details>
                <div className="flex flex-wrap gap-2">
                  {item.text !== undefined && <CopyTextButton text={item.text} />}
                  {targetNoteId !== null && (
                    <Button
                      size="sm"
                      color="secondary"
                      isDisabled={!enabled}
                      onPress={() => {
                        void keepAnswer(item, enabled, { id: targetNoteId, rev: item.currentRev });
                        dismiss(item.operationId);
                      }}
                    >
                      Keep to latest revision
                    </Button>
                  )}
                  <Button
                    size="sm"
                    color="secondary"
                    isDisabled={!enabled}
                    onPress={() => {
                      void keepAnswer(item, enabled);
                      dismiss(item.operationId);
                    }}
                  >
                    Keep to a new note
                  </Button>
                </div>
              </div>
            )}
            {item.status !== "pending" && (
              <Button
                size="sm"
                color="tertiary"
                onPress={() => {
                  dismiss(item.operationId);
                }}
              >
                Dismiss
              </Button>
            )}
          </div>
        );
      })}
    </section>
  );
}

function compareText({ rows, median, metric }: CompareResult) {
  const figures = rows.map(
    ({ issuer, display, flag }) => `- ${issuer}: ${display}${flag ? ` (${flag})` : ""}`,
  );
  return [metric, ...figures, median === null ? null : `Cohort median: ${median}`]
    .filter(Boolean)
    .join("\n");
}

function stoppedRemedyText(remedy: "clear" | "raise" | null): string {
  if (remedy === "clear") return "An Admin can clear this";
  if (remedy === "raise") return "An Admin can raise the budget";
  return "Could not check which action is needed.";
}

function RefusalBanner({ notice }: { notice: Notice }) {
  if (notice.kind === "reload") {
    return (
      <div role="alert" className="cs-ops-card flex flex-col gap-1 shadow-none">
        <p className="text-body font-medium text-[var(--cs-ink)]">{RELOAD_NOTICE}</p>
      </div>
    );
  }
  if (notice.kind === "stopped") {
    const remedyText = stoppedRemedyText(notice.remedy);
    return (
      <div role="alert" className="cs-ops-card flex flex-col gap-1 shadow-none">
        <p className="text-body font-semibold text-[var(--color-error-text)]">Stopped</p>
        {notice.cause !== null && notice.cause !== "" && (
          <p className="text-small text-[var(--cs-ink)]">{notice.cause}</p>
        )}
        <p className="text-small text-text-small-strong">{remedyText}</p>
      </div>
    );
  }
  if (notice.kind === "stopped_dearer_model") {
    return (
      <div role="alert" className="cs-ops-card flex flex-col gap-1 shadow-none">
        <p className="text-body font-semibold text-[var(--color-error-text)]">{T8_HEADLINE}</p>
        <p className="text-small text-text-small-strong">{T8_REMEDY}</p>
      </div>
    );
  }
  if (notice.kind === "continue") {
    return (
      <div role="alert" className="cs-ops-card flex flex-col gap-1 shadow-none">
        <p className="text-body font-medium text-[var(--cs-ink)]">{notice.title}</p>
      </div>
    );
  }
  return (
    <div role="alert" className="cs-ops-card flex flex-col gap-1 shadow-none">
      <p className="text-body text-[var(--color-error-text)]">{notice.text}</p>
    </div>
  );
}

function activeTrigger() {
  const active = document.activeElement;
  return active instanceof HTMLElement && active !== document.body ? active : undefined;
}

function SelectionButton(props: ComponentProps<"button">) {
  return (
    <button
      type="button"
      className="inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg border border-border-control bg-surface-card px-3 py-1.5 text-small font-medium text-text-primary shadow-xs enabled:cursor-pointer enabled:hover:bg-surface-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-50 aria-pressed:border-[var(--cs-accent)] aria-pressed:bg-[var(--cs-accent-soft)] aria-pressed:text-[var(--cs-accent)]"
      {...props}
    />
  );
}

function SessionPoller(p: {
  session: SessionReply;
  pollSeq: number;
  retryReload: boolean;
  onToolEvents: (events: readonly ToolEventReply[]) => void;
  onDelta: (seq: number, messageId: number, body: string) => void;
  onNotice: (body: string) => void;
  onReload: (legacyWithholdingEnded?: true) => void;
  onRefused: (receipt: RefusedTurnReceipt) => void;
  onError: (failure: Failure) => void;
  onTypedResult: (id: string, event: EventReply) => void;
  onWithholding: (
    id: string,
    resultIds: readonly string[],
    messageIds: readonly number[],
    renewed: boolean,
  ) => void;
}) {
  const { id, queued, toolEvents } = p.session;
  const handlers = {
    onEvent: (ev: EventReply) => {
      if (ev.kind === "delta" && ev.messageId !== null) p.onDelta(ev.seq, ev.messageId, ev.body);
      if (ev.kind === "notice") p.onNotice(ev.body);
      if (ev.kind === "typed_result") p.onTypedResult(id, ev);
      if (ev.kind === "state") {
        const refused = refusedPoll(ev.body, ev.messageId);
        if (refused) p.onRefused(refused);
      }
      if (ev.kind === "state" && ev.body.includes('"state":"saved"')) p.onReload();
    },
    onReload: p.onReload,
    onWithholding: (
      resultIds: readonly string[],
      messageIds: readonly number[],
      renewed: boolean,
    ) => {
      p.onWithholding(id, resultIds, messageIds, renewed);
    },
    onIdle: p.retryReload || queued?.items.length || queued?.paused ? p.onReload : undefined,
    onError: p.onError,
    onToolEvents: p.onToolEvents,
  };
  useEvents(id, p.pollSeq, handlers, toolEvents?.at(-1)?.id ?? 0);
  return null;
}

type IqChatProps = Omit<ComponentProps<typeof IqChatWorkspace>, "notesOnly">;
type IqChatEntryProps = IqChatProps & { verifyAccount?: boolean; viewerAccount?: Account | null };
type QueueCancellation = { cancelled: true };
type QueueUpdate = SessionReply["queued"] | QueueCancellation;

function isQueueCancellation(queued: NonNullable<QueueUpdate>): queued is QueueCancellation {
  return "cancelled" in queued && !("items" in queued);
}

async function loadResearchAccount(signal: AbortSignal) {
  const result = await readAccountState(signal);
  if (result.kind === "unavailable") throw new Error("Could not verify research workspace access.");
  return result;
}

function AccountResearchWorkspace(props: IqChatProps) {
  const { value, error, retry } = useResource(loadResearchAccount);
  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === "visible") retry();
    };
    window.addEventListener("focus", retry);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("focus", retry);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [retry]);
  if (error && value === undefined) {
    return (
      <div className="p-4" role="alert">
        Could not verify research workspace access.{" "}
        <Button size="sm" color="secondary" onPress={retry}>
          Retry
        </Button>
      </div>
    );
  }
  if (value === undefined) return <p role="status">Loading research workspace…</p>;
  return renderResearchWorkspace(props, value.kind === "authenticated" ? value.account : null);
}

function renderResearchWorkspace(props: IqChatProps, account: Account | null) {
  if (account === null || account.id !== props.viewerId) {
    return <PageNotFound readOnly={Boolean(props.readOnly)} />;
  }
  if (account.profile_type === "admin" || account.local === true) {
    return <IqChatWorkspace key="chat" {...props} />;
  }
  if (account.capabilities?.iq_access !== true)
    return <PageNotFound readOnly={Boolean(props.readOnly)} />;
  return (
    <IqChatWorkspace
      {...props}
      key="notes"
      notesOnly
      sessionId={undefined}
      selectionRef={undefined}
      savedView={undefined}
    />
  );
}

export function IqChat({ verifyAccount = false, viewerAccount, ...props }: IqChatEntryProps) {
  // Verify the live route's initial viewer. Local mode can learn its ID after mounting.
  const [accountRoute] = useState(() => verifyAccount && props.viewerId !== undefined);
  const query = new URLSearchParams(props.search ?? window.location.search);
  const source = query.get("source");
  const obs = query.get("obs");
  if (source?.trim() && obs?.trim()) {
    return (
      <DataSourceObservation
        key={JSON.stringify([props.viewerId, props.readOnly, verifyAccount])}
        source={source}
        obs={obs}
      />
    );
  }
  // The connected shell owns profile refreshes for its verified viewer.
  if (!props.readOnly && viewerAccount !== undefined) {
    return renderResearchWorkspace(props, viewerAccount);
  }
  if (accountRoute && props.viewerId !== undefined && !props.readOnly) {
    return <AccountResearchWorkspace key={props.viewerId} {...props} />;
  }
  return <IqChatWorkspace key="chat" {...props} />;
}

function IqChatWorkspace({
  sessionId,
  readOnly = false,
  selectionRef,
  search,
  navigationNonce = 0,
  savedView,
  flags,
  iqNoteWritesEnabled = false,
  notesOnly = false,
  viewerId,
  navigate = defaultNavigate,
}: {
  sessionId?: string;
  selectionRef?: string;
  search?: string;
  navigationNonce?: number;
  savedView?: { request: SelectionCreateRequest; savedRevision?: string };
  flags?: WorkspaceFlagsReply;
  iqNoteWritesEnabled?: boolean;
  notesOnly?: boolean;
  viewerId?: number;
  readOnly?: boolean;
  navigate?: (path: string) => void;
}) {
  const workspace = !readOnly && flags?.workspacePreview === true ? flags : undefined;
  const sendBlocked = Boolean(workspace) && flags?.previewSendEnabled !== true;
  const selectionWritesEnabled = workspace?.selectionWritesEnabled === true;
  const noteWritesEnabled = (Boolean(workspace) || notesOnly) && iqNoteWritesEnabled;
  const keepItems = useSyncExternalStore(KeepQueue.subscribe, KeepQueue.getItems);
  const [replacement, setReplacement] = useState<{
    route?: string;
    reply: SelectionOutcomeReply | null;
  }>();
  const [lookup, setLookup] = useState<{ ref?: string; route?: string }>();
  const [pickerOpen, setPickerOpen] = useState(false);
  const [dataSourcesOpen, setDataSourcesOpen] = useState(false);
  const [appsOpen, setAppsOpen] = useState(false);
  const [starter, setStarter] = useState<string>();
  const [lastPane, setLastPane] = useState("nav");
  const resolution = useResource(
    useCallback(
      (signal) => {
        const ref = lookup?.route === selectionRef ? (lookup?.ref ?? selectionRef) : selectionRef;
        return V2.resolveSelection(workspace ? ref : undefined, signal);
      },
      [workspace, selectionRef, lookup],
    ),
  );
  const selection = workspace
    ? replacement && replacement.route === selectionRef
      ? replacement.reply
      : resolution.value
    : undefined;
  const [usePinned, setUsePinned] = useState<SelectionOutcomeReply>();
  const handoff = workspace && !selection && selectionRef === undefined ? savedView : undefined;
  const selectionScope = useMemo(
    () => ({ selection, handoff, sessionId }),
    [selection, handoff, sessionId],
  );
  const selectionRequest = useRef<typeof selectionScope | null>(null);
  const [selectionAction, setSelectionAction] = useState<{
    scope: typeof selectionScope;
    error: string;
  }>();
  useLayoutEffect(
    () => () => {
      selectionRequest.current = null;
    },
    [selectionScope],
  );
  const actionState = selectionAction?.scope === selectionScope ? selectionAction : undefined;
  const selectionBusy = actionState?.error === "";
  const selectionPending =
    selectionBusy ||
    Boolean(handoff) ||
    (selection !== undefined && selection?.outcome !== "ready" && selection !== usePinned) ||
    (Boolean(workspace) && (selectionRef !== undefined || !!lookup?.ref) && !selection);
  const [sidebar, setSidebar] = useState<boolean>();
  const wideRail = useWide("(min-width: 1280px)");
  const wideCanvas = useWide("(min-width: 1440px)");
  const [inspector, setInspector] = useState<InspectorChoice>();
  const [activity, setActivity] = useState<string | null>(null);
  const inspectorId = useId();
  const sidebarId = useId();
  const navigationTrigger = useRef<HTMLButtonElement>(null);
  const navigationRail = useRef<HTMLDivElement>(null);
  const inspectorTrigger = useRef<HTMLButtonElement>(null);
  const workTrigger = useRef<HTMLElement | null>(null);
  const researchSearch = useRef<HTMLInputElement>(null);
  const returnNavigationFocus = useRef(false);
  const inspectorFrame = useRef<HTMLDivElement>(null);
  const drawerWasVisible = useRef(false);
  const drawerReturnFocus = useRef<HTMLElement | null>(null);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const prefersReduced = useReducedMotionConfig();
  const [attachment, setAttachment] = useState<File | true | null>(null);
  const ensured = useRef<Promise<CreatedSession> | null>(null);
  const [cursorPos, setCursorPos] = useState<number>();
  const [liveTools, setLiveTools] = useState<readonly ToolEventReply[]>([]);
  const [queueBusy, setQueueBusy] = useState(false);
  const [queueDrafts, setQueueDrafts] = useState<ReadonlyMap<number, string>>(() => new Map());
  const stepPrompts = useRef(new Map<string, string>());
  const forkBusy = useRef(false);
  const [justCreatedId, setJustCreatedId] = useState<string | null>(null);
  const epochRef = useRef(0);
  const topicVerRef = useRef(0);
  const readinessCatalog = useRef<V2.TopicsReply | undefined>(undefined);
  const inflightRef = useRef<"send" | "wf" | null>(null);
  const sendAttempt = useRef<SendAttempt | null>(null);
  useEffect(() => {
    return () => {
      epochRef.current += 1;
      inflightRef.current = null;
      topicVerRef.current += 1;
      readinessCatalog.current = undefined;
      ensured.current = null;
      forkBusy.current = false;
    };
  }, [sessionId]);
  const [prevSessionId, setPrevSessionId] = useState(sessionId);
  const [selectedNoteId, setSelectedNoteId] = useState<number | null>(null);
  const [boundNoteDirty, setBoundNoteDirty] = useState(false);
  const boundNoteDirtyRef = useRef(false);
  const [basisLocked, setBasisLocked] = useState(false);
  const basisLockRef = useRef(false);
  const handleBoundNoteDirtyChange = useCallback((dirty: boolean) => {
    boundNoteDirtyRef.current = dirty;
    setBoundNoteDirty(dirty);
  }, []);
  const handleBasisLockChange = useCallback((basisLock: boolean) => {
    basisLockRef.current = basisLock;
    setBasisLocked(basisLock);
  }, []);
  const routeQuery = new URLSearchParams(search ?? window.location.search);
  const resumeDraft = Boolean(
    workspace && sessionId && routeQuery.get("mode") === "ask" && routeQuery.has("noteId"),
  );
  const routeNoteId = initialNoteId(routeQuery, resumeDraft);
  const defaultMode = notesOnly || routeQuery.get("mode") === "published" ? "published" : "ask";
  const routeMode = routeNoteId === null ? defaultMode : resumeDraft ? "ask" : "note";
  const [queryNoteId, setQueryNoteId] = useState(routeNoteId);
  const [previousRouteMode, setPreviousRouteMode] = useState(routeMode);
  const [prevNavigationNonce, setPrevNavigationNonce] = useState(navigationNonce);
  const [noteMode, setNoteMode] = useState<Key>(routeMode);
  const [visitedModes, setVisitedModes] = useState(() => new Set<Key>([routeMode]));
  const askPanelRef = useRef<HTMLDivElement>(null);
  const returnFocusSession = useRef<string>(undefined);
  useLayoutEffect(() => {
    if (!sessionId || returnFocusSession.current !== sessionId || noteMode !== "ask") return;
    returnFocusSession.current = undefined;
    const panel = askPanelRef.current;
    const question = panel?.querySelector<HTMLElement>(
      'section[aria-label="Composer"] textarea:enabled',
    );
    (question ?? panel)?.focus();
  }, [noteMode, sessionId]);
  if (!workspace && noteMode === "model") {
    setNoteMode("ask");
    if (!visitedModes.has("ask")) setVisitedModes(new Set([...visitedModes, "ask"]));
  }
  const [splitEnabled, setSplitEnabled] = useState(false);
  const split = !workspace && wideCanvas && splitEnabled && noteMode === "note";
  const [cachedSession, setSession] = useState<SessionReply | null>(null);
  const [results, setResults] = useState(() => new Map<string, TypedResultState>());
  const resultsRef = useRef(results);
  const revocationEpoch = useRef(0);
  const [revokedNoteIds, setRevokedNoteIds] = useState<ReadonlySet<number>>(() => new Set());
  const noteSources = useRef(new Map<number, ComparisonRevocation[]>());
  const revokedNotes = useRef(new Set<number>());
  const revisedFrom = useRef(new Map<number, number>());
  const processedWithholding = useRef(new Map<string, number>());
  const deniedComparisons = useRef(new Map<string, TypedResultState>());
  const [stickyWithholding, setStickyWithholding] = useState(
    () => new Map<string, TypedResultState>(),
  );
  const comparisonIndex = useRef(new Map<string, readonly V2.TypedComparisonItem[]>());
  const pendingReconcileLinks = useRef(new Map<string, readonly ComparisonRevocation[]>());
  const [comparisonCache, setComparisonCache] = useState(
    () => new Map<string, readonly V2.TypedComparisonItem[]>(),
  );
  const [unavailableComparisons, setUnavailableComparisons] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const [comparisonSelection, setComparisonSelection] = useState<{ sid: string; rid: string }>();
  const legacyWithholdingEndedFor = useRef<string | null>(null);
  const activeSessionRef = useRef(sessionId);
  useLayoutEffect(() => {
    resultsRef.current = results;
  }, [results]);
  const sessionResults = (cachedSession && results.get(cachedSession.id)) || EMPTY_RESULTS;
  const withheldSessionIds = new Set<string>();
  for (const [id, r] of results)
    if (r.withheldSessionIds.size || r.withheldIds.size) withheldSessionIds.add(id);
  const sessionWithheld =
    !!cachedSession &&
    (Boolean(cachedSession.withheld) || withheldSessionIds.has(cachedSession.id));
  const transcriptResults = useMemo(() => {
    const denied = cachedSession && stickyWithholding.get(cachedSession.id);
    // Explicit local denials can hide their named results while the workflow awaits a fresh GET.
    return denied &&
      [...sessionResults.withheldIds].every(
        (id) => denied.withheldIds.has(id) || sessionResults.byId[id],
      )
      ? scopedTranscriptState(sessionResults)
      : sessionResults;
  }, [cachedSession, sessionResults, stickyWithholding]);
  const session = useMemo(
    () => cachedSession && redactCachedSession(cachedSession, transcriptResults),
    [cachedSession, transcriptResults],
  );
  const withheldMessageIds = useMemo(() => {
    if (!cachedSession) return EMPTY_RESULTS.withheldMessageIds;
    const hidden = hiddenMessageIds(cachedSession, transcriptResults, true);
    for (const message of cachedSession.messages)
      if (!isRefusedTurn(message) && message.withheld) hidden.add(message.id);
    return hidden;
  }, [cachedSession, transcriptResults]);
  const [cosChoice, setCosChoice] = useState<boolean>();
  const [historyChoice, setHistoryChoice] = useState(false);
  const [keepHistory, setKeepHistory] = useState(false);
  const [cleanChatId, setCleanChatId] = useState<string | null>(null);
  const [sourceRefusal, setSourceRefusal] = useState<SourceRefusal | null>(null);
  const [webChoice, setWebChoice] = useState(false);
  const webAvailabilityVersion = useRef(0);
  const [attachmentRefresh, setAttachmentRefresh] = useState(false);
  const [promotion, setPromotion] = useState<Promotion | null>(null);
  const clearPromotion = useCallback(
    (applied: Promotion) => {
      setPromotion((current) => (current === applied ? null : current));
    },
    [setPromotion],
  );
  const [syncedValue, setSyncedValue] = useState<SessionLoad | null>(null);
  const [pollCheckpoint, setPollCheckpoint] = useState<{ id: string; seq: number }>();
  const [deltas, setDeltas] = useState<readonly DeltaChunk[]>([]);
  const [sending, setSending] = useState(false);
  const [stoppingMessageId, setStoppingMessageId] = useState<number | null>(null);
  const [continuing, setContinuing] = useState(false);
  const [summarisingState, setSummarisingState] = useState(false);
  const [continueRefused, setContinueRefused] = useState(false);
  const [openingNotice, setOpeningNotice] = useState<OpeningKind | null>(null);
  const [prefill, setPrefill] = useState(initialQuestion);
  const [composerText, setComposerText] = useState(prefill);
  const composerTextRef = useRef(composerText);
  const [pickedTopics, setPickedTopics] = useState<readonly PickedTopic[]>([]);
  const topicNames = useMemo(() => {
    const names = new Map<string, string>();
    for (const { key, name, publicKey } of pickedTopics) {
      names.set(key, name);
      if (publicKey) names.set(publicKey, name);
    }
    return names;
  }, [pickedTopics]);
  const pickedTopicsRef = useRef<readonly PickedTopic[]>([]);
  const [pickedSkills, setPickedSkills] = useState<readonly PickedSkill[]>([]);
  useLayoutEffect(() => {
    composerTextRef.current = composerText;
    pickedTopicsRef.current = pickedTopics;
  }, [composerText, pickedTopics]);
  const [menuState, setMenuState] = useState<{ open: boolean; activeOptionId?: string }>({
    open: false,
  });
  const menuActionRef = useRef<((action: MenuAction) => boolean) | null>(null);
  const menuListId = useId();
  const [pendingPrivate, setPendingPrivate] = useState<PendingPrivate | null>(null);
  const [wf, setWf] = useState<WfState>(INIT_WF);
  const wfVerRef = useRef({ chains: 0, drafts: 0, files: 0 });
  const [notFound, setNotFound] = useState(false);
  const [adminReadNeeded, setAdminReadNeeded] = useState(false);
  const [iqOff, setIqOff] = useState<{ reason?: string } | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [reloadReq, setReloadReq] = useState<ReloadRequest | null>(() =>
    sessionId ? { id: sessionId, nonce: 0 } : null,
  );
  const sessionPending = !session && (sessionId !== undefined || reloadReq !== null);

  const navigated = navigationNonce !== prevNavigationNonce;
  if (navigated) setPrevNavigationNonce(navigationNonce);
  if (
    queryNoteId !== routeNoteId ||
    previousRouteMode !== routeMode ||
    (navigated && (routeNoteId !== null || routeMode === "published"))
  ) {
    setQueryNoteId(routeNoteId);
    setPreviousRouteMode(routeMode);
    if (
      routeMode === "ask" &&
      routeNoteId === null &&
      justCreatedId &&
      (!sessionId || sessionId === justCreatedId)
    ) {
      setSelectedNoteId(selectedNoteId ?? queryNoteId);
    } else {
      setSelectedNoteId(null);
      setNoteMode(routeMode);
      setVisitedModes(new Set([routeMode]));
      setPromotion(null);
    }
  }
  if (prevSessionId !== sessionId) {
    setPrevSessionId(sessionId);
    if (!sessionId || sessionId !== justCreatedId) {
      setStarter(undefined);
      setReplacement(undefined);
      setLookup(undefined);
      setUsePinned(undefined);
      setPickerOpen(false);
      setSelectedNoteId(null);
      setNoteMode(routeMode);
      setVisitedModes(new Set([routeMode]));
      setPromotion(null);
      setCosChoice(undefined);
      setHistoryChoice(false);
      setKeepHistory(false);
      setSourceRefusal(null);
      setWebChoice(false);
      setAttachmentRefresh(false);
      setJustCreatedId(null);
      setSession(null);
      setSyncedValue(null);
      setPollCheckpoint(undefined);
      setDeltas([]);
      setLiveTools([]);
      setAttachment(null);
      setInspector(undefined);
      setActivity(null);
      setCursorPos(undefined);
      setQueueBusy(false);
      setQueueDrafts(new Map());
      setSending(false);
      setStoppingMessageId(null);
      setContinuing(false);
      setSummarisingState(false);
      setContinueRefused(false);
      setOpeningNotice(null);
      const question = initialQuestion();
      setPrefill(question);
      setComposerText(question);
      setPickedTopics([]);
      setPickedSkills([]);
      setPendingPrivate(null);
      setWf(INIT_WF);
      setNotFound(false);
      setAdminReadNeeded(false);
      setIqOff(null);
      setNotice(null);
      setReloadReq(sessionId ? { id: sessionId, nonce: 0 } : null);
    }
  }

  const loadSession = useCallback(
    async (signal: AbortSignal): Promise<SessionLoad | null> => {
      if (!reloadReq) return null;
      const request = {
        ...reloadReq,
        requestEpoch: resultsRef.current.get(reloadReq.id)?.entitlementEpoch ?? 0,
      };
      try {
        const snapshot = await getSession(reloadReq.id, signal);
        const unscopedWithholding = snapshotWithholdsSession(snapshot);
        const denied = unscopedWithholding
          ? applyWithholdingSignal(EMPTY_RESULTS, { sessionId: snapshot.id, withheldResultIds: [] })
          : deniedComparisons.current.get(reloadReq.id);
        return {
          ...request,
          ok: true,
          unscopedWithholding,
          session: denied ? redactCachedSession(snapshot, scopedTranscriptState(denied)) : snapshot,
        };
      } catch (error: unknown) {
        if (signal.aborted) return null;
        if (isFailure(error)) return { ...request, ok: false, failure: error };
        console.warn("IQ session reload failed", error);
        const fallback = { status: 0, error: "network", message: "Could not refresh this chat." };
        return { ...request, ok: false, failure: fallback };
      }
    },
    [reloadReq],
  );
  const resource = useResource(loadSession);
  const loaded = resource.value;
  if (
    reloadReq !== null &&
    loaded?.id === reloadReq.id &&
    loaded.nonce === reloadReq.nonce &&
    loaded.requestEpoch >= (results.get(loaded.id)?.entitlementEpoch ?? 0) &&
    loaded !== syncedValue
  ) {
    setSyncedValue(loaded);
    const previous = results.get(loaded.id) ?? EMPTY_RESULTS;
    if (loaded.ok) {
      const incoming = loaded.session;
      const accept = session === null || session.id !== incoming.id || incoming.rev >= session.rev;
      const next = loaded.unscopedWithholding
        ? applyWithholdingSignal(previous, { sessionId: incoming.id, withheldResultIds: [] })
        : applySavedSession(previous, incoming, {
            requestEpoch: loaded.requestEpoch,
            authoritative: accept,
            clearUnscoped: legacyWithholdingEndedFor.current === incoming.id,
          });
      if (next !== previous) setResults(new Map(results).set(incoming.id, next));
      applyEntitlementBoundary(loaded.id, previous, next, accept ? incoming : cachedSession);
      if (accept) {
        setSession(incoming);
        setPollCheckpoint((prev) =>
          workflowEpochReconciled(next) || prev?.id !== incoming.id
            ? { id: incoming.id, seq: incoming.lastSeq }
            : prev,
        );
        const hidden = hiddenMessageIds(incoming, next);
        setDeltas((prev) =>
          prev.filter((item) => item.seq > incoming.lastSeq && !hidden.has(item.messageId)),
        );
        const lastToolId = incoming.toolEvents?.at(-1)?.id ?? 0;
        setLiveTools((prev) => prev.filter(({ id }) => id > lastToolId));
        setAttachmentRefresh(false);
        if (!incoming.messages.some(isDraftTurn)) setStoppingMessageId(null);
        if (!incoming.messages.some((msg) => isDraftTurn(msg) && msg.kind === "summary")) {
          setSummarisingState(false);
        }
      }
      const err = syncedValue && !syncedValue.ok ? syncedValue.failure.message : null;
      if (err !== null) setNotice((p) => (p?.kind === "message" && p.text === err ? null : p));
    } else if (loaded.failure.error === "iq_unavailable") {
      setIqOff({ reason: loaded.failure.reason });
    } else if (loaded.failure.status === 403 && loaded.failure.error === "read_not_logged") {
      setAdminReadNeeded(true);
    } else if (session && !isPageMissingFailure(loaded.failure)) {
      setNotice({ kind: "message", text: loaded.failure.message });
    } else {
      setNotFound(true);
    }
  }

  const activeId = session?.id ?? sessionId;
  useLayoutEffect(() => {
    activeSessionRef.current = activeId;
  }, [activeId]);
  const entitlementEpoch = sessionResults.entitlementEpoch;
  const comparisonSessionId = readOnly ? undefined : session?.id;
  const comparisonResults = comparisonCache.get(comparisonSessionId ?? "");
  const comparisonCandidate =
    (comparisonSelection?.sid === comparisonSessionId &&
      comparisonResults?.find((item) => item.resultId === comparisonSelection?.rid)) ||
    comparisonResults?.at(-1);
  const comparisonUnavailable =
    comparisonSessionId !== undefined &&
    !comparisonCandidate &&
    (unavailableComparisons.has(comparisonSessionId) ||
      sessionResults.unscopedWithholding ||
      sessionResults.withheldIds.size > 0 ||
      sessionResults.withheldMessageIds.size > 0);
  const activeComparison = comparisonUnavailable ? undefined : comparisonCandidate;
  const loadComparisonSnapshot = useCallback(async (sid: string, signal: AbortSignal) => {
    const epoch = revocationEpoch.current;
    const knownIds = new Set(comparisonIndex.current.get(sid)?.map((item) => item.resultId));
    const linked = pendingReconcileLinks.current.get(sid);
    const pendingLinks = linked ? [...linked] : [];
    if (linked) {
      for (const item of Object.values(resultsRef.current.get(sid)?.byId ?? {})) {
        if (!item.available || item.kind !== "comparison" || item.payload.state === "pending")
          continue;
        // The list omits legacy transcript comparisons even when access is unchanged.
        const listable =
          item.stepId === "W-J"
            ? "parentResults" in item.payload
            : item.stepId === undefined && "rows" in item.payload;
        if (
          listable &&
          !linked.some(
            (link) =>
              link.resultIds[0] === item.resultId &&
              (link.messageIds[0] ?? null) === item.messageId,
          )
        ) {
          pendingLinks.push(comparisonSource(sid, item.resultId, item.messageId));
        }
      }
      pendingReconcileLinks.current.set(sid, pendingLinks);
    }
    const request = { sid, epoch, knownIds, pendingLinks };
    try {
      const { results: items } = await V2.listSessionResults(sid, signal);
      return Array.isArray(items)
        ? { ...request, items: items.filter(V2.isCompletedComparison) }
        : null;
    } catch (error) {
      if (isFailure(error) && error.status === 404) return { ...request, items: null };
      throw error;
    }
  }, []);
  const comparisonList = useResource(
    useCallback(
      async (signal: AbortSignal) => {
        if (comparisonSessionId === undefined) return null;
        return loadComparisonSnapshot(comparisonSessionId, signal);
      },
      [comparisonSessionId, loadComparisonSnapshot],
    ),
  );
  const retryComparisons = comparisonList.retry;
  const refreshLinkedComparisons = useRef<(sessionIds: ReadonlySet<string>) => void>(undefined);
  const comparisonResultId = noteMode === "compare" ? activeComparison?.resultId : undefined;
  const comparisonDetail = useResource(
    useCallback(
      async (signal: AbortSignal) => {
        if (comparisonSessionId === undefined || comparisonResultId === undefined) return null;
        const sid = comparisonSessionId;
        const rid = comparisonResultId;
        const epoch = revocationEpoch.current;
        try {
          const detail = await V2.getSessionResult(sid, rid, signal);
          return { sid, rid, epoch, detail };
        } catch (error) {
          if (isFailure(error) && error.status === 404) return { sid, rid, epoch, detail: null };
          throw error;
        }
      },
      [comparisonResultId, comparisonSessionId],
    ),
  );
  const workflowReady = workflowEpochReconciled(sessionResults);
  useLayoutEffect(() => {
    if (!activeId || workflowReady) return;
    topicVerRef.current += 1;
    readinessCatalog.current = undefined;
    for (const key of stepPrompts.current.keys())
      if (
        key.startsWith(`iq-step-prompt:${activeId}:`) ||
        key.startsWith(`iq-terms-version:${activeId}:`)
      )
        stepPrompts.current.delete(key);
  }, [activeId, entitlementEpoch, workflowReady]);
  const summarising =
    summarisingState ||
    (session?.messages.some((msg) => isDraftTurn(msg) && msg.kind === "summary") ?? false);
  const locked = continuing || summarising || Boolean(pendingPrivate || wf.priv || wf.warning);
  const ready =
    pickedSkills.length && pickedTopics.length && !locked
      ? { mode: wf.mode, skills: pickedSkills }
      : null;
  const warning = pendingPrivate?.warn ?? wf.warning;
  // A compact drawer blocks the composer. Open it automatically for feedback shown only there.
  const attention = wideRail ? null : (wf.err ?? (workspace ? wf.warning : warning));
  const needsAttention = !!attention && inspector?.attention !== attention;
  const autoTab: InspectorTab | null =
    ready || wf.err || warning || (session && activity === session.id)
      ? "activity"
      : session?.files.length || session?.adminReads.length
        ? "context"
        : null;
  const chosenTab = inspector && (workspace || !wideRail || inspector.basis === autoTab);
  const tab = needsAttention
    ? "activity"
    : chosenTab
      ? inspector.tab
      : wideRail && !workspace
        ? autoTab
        : null;
  const sidebarOpen =
    (sidebar ?? (workspace ? wideCanvas : wideRail && !split)) &&
    (!workspace || wideCanvas || (!needsAttention && (!tab || lastPane === "nav")));
  const compactNav = Boolean(workspace && wideRail && !sidebarOpen);
  const workVisible = !!workspace && tab !== null && (wideCanvas || !sidebarOpen);
  const inspectorOpen = workspace ? workVisible : tab !== null;
  const inspectorDrawerOpen = inspectorOpen && !wideRail;
  const transcriptVisible = split || noteMode === "ask";
  const searchResearch = useCallback(() => {
    setLastPane("nav");
    if (sidebarOpen) researchSearch.current?.focus();
    else setSidebar(true);
  }, [sidebarOpen]);
  useLayoutEffect(() => {
    if (workspace && sidebarOpen && sidebar === true) researchSearch.current?.focus();
  }, [sidebarOpen, sidebar, workspace]);
  useLayoutEffect(() => {
    if (!sidebarOpen && returnNavigationFocus.current) {
      if (workVisible && !wideRail) inspectorFrame.current?.querySelector("h2")?.focus();
      else if (compactNav) navigationRail.current?.querySelector("button")?.focus();
      else navigationTrigger.current?.focus();
    }
    returnNavigationFocus.current = false;
  }, [sidebarOpen, sidebar, wideRail, workVisible, compactNav]);
  useEffect(() => {
    if (!workspace || noteMode !== "ask") return;
    function shortcut(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || event.altKey) return;
      const slash = event.key === "/" && !event.ctrlKey && !event.metaKey;
      const command = event.key.toLowerCase() === "k" && (event.ctrlKey || event.metaKey);
      if (
        slash &&
        event.target instanceof Element &&
        event.target.closest('input,textarea,select,[contenteditable],[role="dialog"]')
      )
        return;
      if (
        (!slash && !command) ||
        document.querySelector('[role="dialog"]:not([hidden]), dialog[open]')
      )
        return;
      event.preventDefault();
      event.stopPropagation();
      searchResearch();
    }
    document.addEventListener("keydown", shortcut);
    return () => {
      document.removeEventListener("keydown", shortcut);
    };
  }, [workspace, noteMode, searchResearch]);
  const noteId = selectedNoteId ?? queryNoteId ?? session?.ideaId ?? null;
  const noteUnavailable = noteId !== null && revokedNoteIds.has(noteId);
  const requestedNoteId =
    !readOnly &&
    !noteUnavailable &&
    (noteWritesEnabled || visitedModes.has("note") || (workVisible && tab === "context"))
      ? noteId
      : null;
  const noteRequestOrder = useRef(0);
  const noteResource = useResource(
    useCallback(
      async (signal: AbortSignal) => {
        if (requestedNoteId === null) return null;
        const epoch = revocationEpoch.current;
        const order = ++noteRequestOrder.current;
        try {
          const value: ResearchNote = await notesApi.get(requestedNoteId, signal);
          if (signal.aborted || revokedNotes.current.has(requestedNoteId)) return null;
          return { epoch, order, id: requestedNoteId, value };
        } catch (error) {
          if (error instanceof RequestError && (error.status === 403 || error.status === 404))
            return { epoch, order, id: requestedNoteId, value: null };
          throw error;
        }
      },
      [requestedNoteId],
    ),
  );
  const [updatedNote, setUpdatedNote] = useState<ResearchNote>();
  if (updatedNote && updatedNote.id !== requestedNoteId) setUpdatedNote(undefined);
  const redactedNoteId = updatedNote && isRedactedReplay(updatedNote) ? updatedNote.id : undefined;
  const [authorizedNote, setAuthorizedNote] = useState<ResearchNote>();
  if (authorizedNote && authorizedNote.id !== requestedNoteId) setAuthorizedNote(undefined);
  const fetchedNote = authorizedNote?.id === requestedNoteId ? authorizedNote : undefined;
  const note = noteUnavailable
    ? undefined
    : updatedNote?.id === requestedNoteId && updatedNote.rev >= (fetchedNote?.rev ?? 0)
      ? updatedNote
      : (fetchedNote ?? undefined);
  const reviewMetadata = useRef(new Map<number, ReviewMetadata & { order: number }>());

  function acceptReviewMetadata<T extends ReviewMetadata>(item: T, order: number): T {
    const { id, rev, reviewStateToken, openReviewCount } = item;
    const previous = reviewMetadata.current.get(id);
    if (previous?.rev === rev && previous.order > order) return withReviewMetadata(item, previous);
    if (!previous || rev >= previous.rev)
      reviewMetadata.current.set(id, { id, rev, reviewStateToken, openReviewCount, order });
    return item;
  }
  const keptRevision = keepItems.reduce(
    (rev, item) =>
      item.status === "completed" && item.receipt.note.id === requestedNoteId
        ? Math.max(rev, item.receipt.note.rev)
        : rev,
    0,
  );
  const noteRev = note?.rev;
  const retryNote = noteResource.retry;
  useEffect(() => {
    if (noteRev !== undefined && keptRevision > noteRev) retryNote();
  }, [keptRevision, noteRev, retryNote]);
  const welcomeNote = useBoundNote(noteWritesEnabled, openBoundNote);
  const isLinkedToSession = session?.ideaId != null && noteId === session.ideaId;
  const noteStaleness = (isLinkedToSession ? session.staleness : undefined) ?? note?.staleness;
  const isPrivate = session?.label === "private" || note?.mnpi_label === "private";
  const confirmedWebLock = (session?.webLocked ?? false) || isPrivate;
  const webLocked = confirmedWebLock || attachmentRefresh;
  const reason = session?.webLockReason?.trim() || (isPrivate ? "private_session" : "");
  const fallback = !reason || /^\w+_\w+$/.test(reason) ? "Web search locked" : reason;
  const webLockReason = WEB_LOCK_MESSAGES.get(reason) ?? fallback;
  const scanLockReason = attachmentRefresh ? "Checking attachment scans" : null;
  const publicNoteWebLocked =
    isLinkedToSession && note?.mnpi_label === "public" && confirmedWebLock;
  const persistedRetainedScope =
    session?.retainedHistoryScope === true ||
    (session?.messages.some((message) => !isRefusedTurn(message) && message.retainedHistoryScope) ??
      false);
  const retainedScope = keepHistory || persistedRetainedScope;
  const hasDeskHistory = sessionHasDeskHistory(session);
  const cosEnabled = cosChoice ?? (!retainedScope && (session?.cosDefault ?? true));
  const deskActionsBlocked = !cosEnabled || historyChoice;
  const deskActionsBlockedRef = useRef(deskActionsBlocked);
  const fileKey = JSON.stringify(session?.files.map(({ id, state }) => [id, state]) ?? []);
  const invalidateReadiness = useCallback(() => {
    wfVerRef.current.files += 1;
    setWf((current) =>
      current.ev || current.plan ? { ...current, ev: null, plan: null } : current,
    );
  }, []);
  useLayoutEffect(() => {
    deskActionsBlockedRef.current = deskActionsBlocked;
  }, [deskActionsBlocked]);
  useLayoutEffect(invalidateReadiness, [fileKey, invalidateReadiness]);
  const webAvailable = session?.capabilities?.webSearch === true;
  const composerWebReason = scanLockReason ?? (webAvailable ? null : WEB_UNAVAILABLE);
  const webEnabled = webChoice && webAvailable && !webLocked;
  const customSearch = !cosEnabled || webEnabled;
  if ((!webAvailable || confirmedWebLock) && webChoice) setWebChoice(false);
  if (!webAvailable && pendingPrivate?.warn && pendingPrivate.search.webEnabled) {
    setPendingPrivate({
      ...pendingPrivate,
      search: { ...pendingPrivate.search, webEnabled: undefined },
    });
  }
  useLayoutEffect(() => {
    // In-flight sends cannot restore a Web choice after availability drops.
    if (!webAvailable) webAvailabilityVersion.current += 1;
  }, [webAvailable]);
  const [deniedPredecessor, setDeniedPredecessor] = useState<number>();
  const loadNotes =
    !readOnly &&
    (sidebarOpen ||
      visitedModes.has("published") ||
      note !== undefined ||
      noteId === deniedPredecessor);
  const listedNoteIds = useRef<readonly number[]>([]);
  const displayedNote = useRef<ResearchNote | undefined>(undefined);
  const publishedLineage = useRef(new Map<number, number>());
  useLayoutEffect(() => {
    displayedNote.current = note;
    // Retain a viewed link while navigation clears the old detail and cancels its list request.
    if (note?.status === "published" && note.supersedes_id != null) {
      publishedLineage.current.set(note.id, note.supersedes_id);
    } else if (note) {
      publishedLineage.current.delete(note.id);
    }
  }, [note]);
  const notesResource = useResource(
    useCallback(
      async (signal: AbortSignal) => {
        if (!loadNotes) return null;
        const epoch = revocationEpoch.current;
        const knownIds = new Set([...listedNoteIds.current, ...publishedLineage.current.keys()]);
        const displayed = displayedNote.current;
        if (displayed && (displayed.status === "published" || keptSources(displayed).length > 0)) {
          knownIds.add(displayed.id);
        }
        const request = { epoch, knownIds, order: ++noteRequestOrder.current };
        try {
          return { ...request, list: await notesApi.listOptional(signal) };
        } catch (error) {
          if (error instanceof RequestError && error.status === 404)
            return { ...request, list: null };
          throw error;
        }
      },
      [loadNotes],
    ),
  );
  const retryNotes = notesResource.retry;
  const [notesList, setNotesList] = useState<Awaited<ReturnType<typeof notesApi.listOptional>>>();
  function acceptDetailReviewMetadata<T extends ReviewMetadata>(detail: T, order: number): T {
    const merged = acceptReviewMetadata(detail, order);
    const apply = (item: Note) => withReviewMetadata(item, merged);
    setNotesList((list) => list && { ...list, notes: list.notes.map(apply) });
    return merged;
  }

  function invalidateRevocation({
    sources = [],
    noteIds = [],
    expandInitialNotes,
    confirmedNotes,
    directNoteDenial = false,
    sticky = false,
  }: Revocation) {
    const queuedKeeps = KeepQueue.getItems();
    const candidates = [
      ...(notesList?.notes ?? []),
      authorizedNote,
      updatedNote,
      ...queuedKeeps.flatMap((item) => (item.status === "completed" ? [item.receipt.note] : [])),
    ];
    const knownSources = new Map(noteSources.current);
    const revisions = new Map([...publishedLineage.current, ...revisedFrom.current]);
    const publishedSuccessors = new Set(publishedLineage.current.keys());
    for (const candidate of candidates) {
      if (!candidate) continue;
      const links = keptSources(candidate);
      if (links.length) {
        knownSources.set(candidate.id, [...(knownSources.get(candidate.id) ?? []), ...links]);
      }
      if (candidate.supersedes_id != null) {
        revisions.set(candidate.id, candidate.supersedes_id);
        if (candidate.status === "published") publishedSuccessors.add(candidate.id);
      }
    }
    for (const item of queuedKeeps) {
      if (item.status !== "completed") continue;
      const { sourceSessionId, sourceResultId, sourceMessageId } = item;
      const id = item.receipt.note.id;
      knownSources.set(id, [
        ...(knownSources.get(id) ?? []),
        comparisonSource(sourceSessionId, sourceResultId, sourceMessageId),
      ]);
    }
    const {
      notes: affectedNotes,
      sources: affectedSources,
      unexpandedLinks,
    } = linkedRevocations(
      sources,
      noteIds,
      knownSources,
      revisions,
      (link) => isComparisonLink(link, resultsRef.current, comparisonIndex.current),
      {
        expandInitialNotes,
        confirmedNotes,
        publishedSuccessors: directNoteDenial ? publishedSuccessors : undefined,
      },
    );

    revocationEpoch.current += 1;
    const deniedPrior = directNoteDenial
      ? [...revisions.values()].find((prior) => noteIds.includes(prior))
      : undefined;
    if (deniedPrior !== undefined) {
      setDeniedPredecessor(deniedPrior);
      if (loadNotes) retryNotes();
    }
    const recheckSessions = new Set<string>();
    for (const link of unexpandedLinks) {
      const pending = pendingReconcileLinks.current.get(link.sessionId) ?? [];
      pendingReconcileLinks.current.set(link.sessionId, [...pending, { ...link }]);
      recheckSessions.add(link.sessionId);
    }
    if (comparisonSessionId !== undefined && recheckSessions.delete(comparisonSessionId))
      retryComparisons();
    if (recheckSessions.size) refreshLinkedComparisons.current?.(recheckSessions);
    for (const id of affectedNotes) {
      revokedNotes.current.add(id);
      publishedLineage.current.delete(id);
      noteSources.current.delete(id);
      reviewMetadata.current.delete(id);
      KeepQueue.clearKeepForNote(id);
    }
    if (affectedNotes.size) {
      listedNoteIds.current = listedNoteIds.current.filter((id) => !affectedNotes.has(id));
      setRevokedNoteIds(new Set(revokedNotes.current));
      setNotesList(
        (list) =>
          list && { ...list, notes: list.notes.filter((item) => !affectedNotes.has(item.id)) },
      );
      setAuthorizedNote((current) =>
        current && affectedNotes.has(current.id) ? undefined : current,
      );
      setUpdatedNote((current) => (current && affectedNotes.has(current.id) ? undefined : current));
    }

    const bySession = new Map<
      string,
      { results: Set<string>; messages: Set<number>; unscoped: boolean; renewed: boolean }
    >();
    for (const source of affectedSources) {
      const denied = bySession.get(source.sessionId) ?? {
        results: new Set<string>(),
        messages: new Set<number>(),
        unscoped: false,
        renewed: false,
      };
      denied.renewed ||= source.renewed === true;
      denied.unscoped ||= !source.resultIds.length && !source.messageIds.length;
      source.resultIds.forEach((id) => denied.results.add(id));
      source.messageIds.forEach((id) => denied.messages.add(id));
      bySession.set(source.sessionId, denied);
    }
    const active = activeSessionRef.current;
    let closeTrace = noteId !== null && affectedNotes.has(noteId);
    for (const [sid, denied] of bySession) {
      const previous = resultsRef.current.get(sid) ?? EMPTY_RESULTS;
      const known = comparisonIndex.current.get(sid) ?? [];
      const matching = known.filter(
        (item) =>
          denied.unscoped ||
          denied.results.has(item.resultId) ||
          (item.messageId !== null && denied.messages.has(item.messageId)),
      );
      for (const item of matching) {
        denied.results.add(item.resultId);
        if (item.messageId !== null) denied.messages.add(item.messageId);
      }
      for (const item of Object.values(previous.byId)) {
        if (
          item.available &&
          item.kind === "comparison" &&
          item.messageId !== null &&
          denied.messages.has(item.messageId)
        ) {
          denied.results.add(item.resultId);
        }
      }
      for (const id of denied.results) KeepQueue.clearKeepForResult(id);
      if (matching.length || (sticky && denied.results.size > 0)) {
        replaceComparisons(
          sid,
          known.filter((item) => !denied.results.has(item.resultId)),
        );
        setUnavailableComparisons((current) => new Set(current).add(sid));
        closeTrace ||= sid === active;
      }
      const signal = {
        sessionId: sid,
        renewed: denied.renewed,
        withheldResultIds: denied.unscoped ? [] : [...denied.results],
        withheldMessageIds: denied.unscoped ? [] : [...denied.messages],
      };
      if (sticky) {
        deniedComparisons.current.set(
          sid,
          applyWithholdingSignal(deniedComparisons.current.get(sid) ?? EMPTY_RESULTS, signal),
        );
      }
      const next = applyWithholdingSignal(previous, signal);
      processedWithholding.current.set(sid, next.entitlementEpoch);
      publishResults(sid, previous, next);
    }
    if (sticky && bySession.size) setStickyWithholding(new Map(deniedComparisons.current));
    if (closeTrace) {
      setInspector(undefined);
      setPromotion(null);
    }
  }

  const revokeFromEditor = useRef<typeof invalidateRevocation | undefined>(undefined);
  useLayoutEffect(() => {
    revokeFromEditor.current = invalidateRevocation;
    return () => {
      revokeFromEditor.current = undefined;
    };
  });

  const acceptSessionDenial = useEffectEvent((sid: string) => {
    if (sid !== activeSessionRef.current || deniedComparisons.current.get(sid)?.unscopedWithholding)
      return;
    invalidateRevocation({ sources: [comparisonSource(sid)], sticky: true });
  });
  const acceptSessionWithholding = useEffectEvent((sid: string, state: TypedResultState) => {
    if (state.entitlementEpoch <= (processedWithholding.current.get(sid) ?? 0)) return;
    processedWithholding.current.set(sid, state.entitlementEpoch);
    invalidateRevocation({
      sources: [
        {
          sessionId: sid,
          resultIds: state.unscopedWithholding ? [] : [...state.withheldIds],
          messageIds: state.unscopedWithholding ? [] : [...state.withheldMessageIds],
        },
      ],
    });
  });

  function replaceComparisons(sid: string, items: readonly V2.TypedComparisonItem[]) {
    comparisonIndex.current.set(sid, items);
    setComparisonCache(new Map(comparisonIndex.current));
  }

  type ResultListReply = NonNullable<typeof comparisonList.value>;
  const acceptComparisonList = useEffectEvent((reply: ResultListReply, linkedRecheck = false) => {
    if (!linkedRecheck && reply.sid !== activeSessionRef.current) return;
    const stale = reply.epoch !== revocationEpoch.current;
    if (stale && !linkedRecheck) retryComparisons();
    const previous = comparisonIndex.current.get(reply.sid) ?? [];
    const next = reply.items ?? [];
    const nextIds = new Set(next.map((item) => item.resultId));
    const missing = previous.filter(
      (item) =>
        (reply.items === null || reply.knownIds.has(item.resultId)) && !nextIds.has(item.resultId),
    );
    const refusals = missing.map((item) =>
      comparisonSource(reply.sid, item.resultId, item.messageId),
    );
    // Settle only the links captured by this request, even if another note has since been omitted.
    const captured = new Set(reply.pendingLinks);
    const remaining = (pendingReconcileLinks.current.get(reply.sid) ?? []).filter((link) => {
      if (!captured.has(link)) return true;
      if (reply.items === null || link.resultIds.some((id) => !nextIds.has(id)))
        refusals.push(link);
      return reply.items === null;
    });
    if (remaining.length) pendingReconcileLinks.current.set(reply.sid, remaining);
    else pendingReconcileLinks.current.delete(reply.sid);
    if (reply.items === null) {
      setUnavailableComparisons((current) => new Set(current).add(reply.sid));
      refusals.push(
        ...Object.values(resultsRef.current.get(reply.sid)?.byId ?? {})
          .filter((item) => item.available && item.kind === "comparison")
          .map((item) => comparisonSource(reply.sid, item.resultId, item.messageId)),
      );
    }
    if (refusals.length) invalidateRevocation({ sources: refusals, sticky: true });
    // A linked recheck can withhold cached results without replacing a session's list.
    if (linkedRecheck || stale || reply.items === null) return;
    const denied = resultsRef.current.get(reply.sid);
    if (
      deniedComparisons.current.get(reply.sid)?.unscopedWithholding ||
      (denied?.unscopedWithholding && !workflowEpochReconciled(denied))
    )
      return;
    const permitted = next.filter(
      (item) =>
        !denied?.withheldIds.has(item.resultId) &&
        (item.messageId === null || !denied?.withheldMessageIds.has(item.messageId)),
    );
    replaceComparisons(
      reply.sid,
      permitted.map(
        (item) =>
          previous.find(
            (old) => old.resultId === item.resultId && old.resultVersion > item.resultVersion,
          ) ?? item,
      ),
    );
    if (permitted.length) {
      setUnavailableComparisons((current) => {
        const next = new Set(current);
        next.delete(reply.sid);
        return next;
      });
    }
  });
  const acceptComparisonDetail = useEffectEvent(
    (reply: NonNullable<typeof comparisonDetail.value>) => {
      if (reply.sid !== activeSessionRef.current) return;
      const previous = comparisonIndex.current.get(reply.sid) ?? [];
      const existing = previous.find((item) => item.resultId === reply.rid);
      if (!existing) return;
      const stale = reply.epoch !== revocationEpoch.current;
      if (stale) comparisonDetail.retry();
      const { detail } = reply;
      if (detail === null || !V2.isCompletedComparison(detail)) {
        invalidateRevocation({
          sources: [comparisonSource(reply.sid, reply.rid, existing.messageId)],
          sticky: true,
        });
        return;
      }
      if (stale) return;
      if (detail.resultId === reply.rid && detail.resultVersion >= existing.resultVersion) {
        replaceComparisons(
          reply.sid,
          previous.map((item) => (item === existing ? detail : item)),
        );
      }
    },
  );
  const acceptNote = useEffectEvent((reply: NonNullable<typeof noteResource.value>) => {
    if (reply.id !== requestedNoteId || revokedNotes.current.has(reply.id)) return;
    if (reply.value === null) {
      invalidateRevocation({ noteIds: [reply.id], directNoteDenial: true, sticky: true });
      return;
    }
    const { value } = reply;
    const deniedSources = deniedNoteSources(value, resultsRef.current, deniedComparisons.current);
    if (deniedSources.length) {
      noteSources.current.set(reply.id, keptSources(value));
      invalidateRevocation({ sources: deniedSources, noteIds: [reply.id], sticky: true });
      return;
    }
    if (reply.epoch !== revocationEpoch.current) {
      retryNote();
      return;
    }
    if (reply.id === redactedNoteId) {
      // A confirmed replacement permission does not restore redacted edition content.
      setUpdatedNote((current) =>
        current?.id === reply.id && current.canCreateReplacement !== value.canCreateReplacement
          ? {
              ...current,
              author_id: value.author_id,
              canCreateReplacement: value.canCreateReplacement,
            }
          : current,
      );
      return;
    }
    noteSources.current.set(reply.id, keptSources(value));
    const detail = acceptDetailReviewMetadata(value, reply.order);
    const listed = notesList?.notes.find((item) => item.id === value.id);
    setAuthorizedNote(reconcileListedEdition(detail, listed && withReviewMetadata(listed, detail)));
    setUpdatedNote((current) =>
      current && !isRedactedReplay(current) ? withReviewMetadata(current, detail) : current,
    );
  });
  const acceptNotes = useEffectEvent((reply: NonNullable<typeof notesResource.value>) => {
    const stale = reply.epoch !== revocationEpoch.current;
    if (stale) retryNotes();
    const { list } = reply;
    if (list?.available === false) {
      if (!stale) setNotesList(list);
      return;
    }
    const returnedIds = new Set(list?.notes.map((item) => item.id));
    // Only omissions for identities known when this request started can revoke a note.
    const missingIds = new Set(
      [...reply.knownIds].filter((id) => !revokedNotes.current.has(id) && !returnedIds.has(id)),
    );
    if (list === null && note && !revokedNotes.current.has(note.id)) missingIds.add(note.id);
    if (missingIds.size) {
      invalidateRevocation({
        noteIds: [...missingIds],
        confirmedNotes: returnedIds,
        sticky: true,
      });
    }
    if (stale) return;
    const authorized =
      list?.notes.filter(
        (item) =>
          item.id !== redactedNoteId &&
          !revokedNotes.current.has(item.id) &&
          !hasDeniedNoteSource(item, resultsRef.current, deniedComparisons.current),
      ) ?? [];
    for (const item of authorized) noteSources.current.set(item.id, keptSources(item));
    const merged = authorized.map((item) => acceptReviewMetadata(item, reply.order));
    const listedEdition = merged.find((item) => item.id === requestedNoteId);
    if (listedEdition) {
      setAuthorizedNote((current) => reconcileListedEdition(current, listedEdition));
      setUpdatedNote((current) => reconcileListedEdition(current, listedEdition));
    }
    listedNoteIds.current = authorized.map((item) => item.id);
    setNotesList(list === null ? undefined : { ...list, notes: merged });
  });
  const revokeKeep = useEffectEvent(
    (event: Parameters<Parameters<typeof KeepQueue.subscribeRevocations>[0]>[0]) => {
      invalidateRevocation({
        sources: [comparisonSource(event.sessionId, event.resultId, event.messageId)],
        noteIds: event.noteId == null ? [] : [event.noteId],
        expandInitialNotes: event.noteId != null,
        sticky: true,
      });
    },
  );
  useLayoutEffect(
    () =>
      KeepQueue.subscribeRevocations((event) => {
        revokeKeep(event);
      }),
    [],
  );
  useLayoutEffect(() => {
    if (loaded?.ok === false && loaded.failure.status === 404 && loaded === syncedValue)
      acceptSessionDenial(loaded.id);
  }, [loaded, syncedValue]);
  useLayoutEffect(() => {
    if (activeId) acceptSessionWithholding(activeId, sessionResults);
  }, [activeId, sessionResults]);
  useLayoutEffect(() => {
    if (comparisonList.value) acceptComparisonList(comparisonList.value);
  }, [comparisonList.value]);
  useLayoutEffect(() => {
    if (notesOnly) return;
    const controller = new AbortController();
    refreshLinkedComparisons.current = (sessionIds) => {
      for (const sid of sessionIds) {
        void loadComparisonSnapshot(sid, controller.signal).then(
          (reply) => {
            if (!controller.signal.aborted && reply) acceptComparisonList(reply, true);
          },
          () => {
            if (!controller.signal.aborted)
              console.warn("Could not refresh comparison results for a linked session.");
          },
        );
      }
    };
    return () => {
      refreshLinkedComparisons.current = undefined;
      controller.abort();
    };
  }, [loadComparisonSnapshot, notesOnly]);
  useLayoutEffect(() => {
    if (comparisonDetail.value) acceptComparisonDetail(comparisonDetail.value);
  }, [comparisonDetail.value]);
  useLayoutEffect(() => {
    if (noteResource.value) acceptNote(noteResource.value);
  }, [noteResource.value]);
  useLayoutEffect(() => {
    if (notesResource.value) acceptNotes(notesResource.value);
  }, [notesResource.value]);
  useEffect(() => {
    const refresh = () => {
      if (redactedNoteId !== undefined) retryNote();
      if (comparisonSessionId) retryComparisons();
      if (loadNotes) retryNotes();
    };
    window.addEventListener("focus", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
    };
  }, [redactedNoteId, retryNote, comparisonSessionId, retryComparisons, loadNotes, retryNotes]);

  const notesError = notesResource.error;
  useEffect(() => {
    if (notesError) console.warn("Failed to load Research Notes", notesError);
  }, [notesError]);
  const notes = notesList?.available === true ? notesList.notes : undefined;
  const [reviewedEdition, setReviewedEdition] = useState<number>();
  if (reviewedEdition !== undefined && reviewedEdition !== noteId) setReviewedEdition(undefined);
  const reviewPredecessor =
    note?.status === "draft"
      ? notes?.find(
          (item) =>
            item.id === note.supersedes_id &&
            (item.status === "published" || item.status === "superseded") &&
            item.publicationStatus === "published",
        )
      : undefined;
  const reviewSubject =
    note?.status === "draft"
      ? reviewPredecessor
      : note && !isRedactedReplay(note)
        ? note
        : undefined;
  const reviewToken = notesList?.available !== false ? reviewSubject?.reviewStateToken : undefined;
  const reviewId = reviewedEdition === noteId && reviewToken ? reviewSubject?.id : undefined;
  const [reviewAttempt, setReviewAttempt] = useState(0);
  const reviewGeneration = useRef(0);
  useLayoutEffect(() => {
    reviewGeneration.current += 1;
    return () => {
      reviewGeneration.current += 1;
    };
  }, [reviewId, reviewToken, reviewAttempt]);
  const reviews = useResource(
    useCallback(
      async (signal: AbortSignal) => {
        if (reviewId === undefined) return null;
        const generation = ++reviewGeneration.current;
        try {
          const summary = await notesApi.listReviews(reviewId, signal);
          if (signal.aborted || generation !== reviewGeneration.current) return null;
          if (summary.noteId !== reviewId || summary.reviewStateToken !== reviewToken)
            throw new Error("Edition reviews changed. Refresh to see the current reviews.");
          return { summary, attempt: reviewAttempt };
        } catch (error) {
          if (signal.aborted || generation !== reviewGeneration.current) return null;
          throw error;
        }
      },
      [reviewAttempt, reviewId, reviewToken],
    ),
  );
  function refreshReviews() {
    setReviewAttempt((current) => current + 1);
    retryNotes();
  }
  const sidebarNotes = useMemo(() => {
    if (readOnly) return undefined;
    return notes?.map(({ id, title, status }) => ({ id, title, status }));
  }, [notes, readOnly]);
  const visibleDrafts = notesOnly
    ? sidebarNotes?.filter(({ status }) => status === "draft" || status === "in_review")
    : undefined;
  useLayoutEffect(() => {
    if (!wideRail || !inspector?.focus) return;
    if (inspector.tab === null) {
      const trigger = workspace ? workTrigger.current : inspectorTrigger.current;
      if (trigger?.isConnected && !trigger.closest("[hidden], [inert]")) trigger.focus();
      else (researchSearch.current ?? navigationTrigger.current)?.focus();
    } else {
      inspectorFrame.current
        ?.querySelector<HTMLElement>(workspace ? "h2" : '[role="tab"][aria-selected="true"]')
        ?.focus();
    }
  }, [inspector, wideRail, workspace]);
  useLayoutEffect(() => {
    const visible = inspectorDrawerOpen && transcriptVisible;
    if (visible === drawerWasVisible.current) return;
    drawerWasVisible.current = visible;
    const frame = inspectorFrame.current;
    if (visible) {
      const active = activeTrigger();
      const trigger = needsAttention ? active : (workTrigger.current ?? active);
      drawerReturnFocus.current = frame?.contains(trigger ?? null) ? null : (trigger ?? null);
      frame?.querySelector<HTMLElement>(workspace ? "h2" : "button")?.focus();
    } else {
      const trigger = drawerReturnFocus.current;
      drawerReturnFocus.current = null;
      if (!transcriptVisible || inspectorOpen) return;
      if (
        trigger?.isConnected &&
        !trigger.matches(':disabled, [aria-disabled="true"]') &&
        !trigger.closest("[hidden], [inert]")
      )
        trigger.focus();
      else {
        const navigation = sidebarOpen ? researchSearch.current : null;
        (navigation ?? inspectorTrigger.current ?? navigationTrigger.current)?.focus();
      }
    }
  }, [
    inspectorDrawerOpen,
    inspectorOpen,
    needsAttention,
    sidebarOpen,
    transcriptVisible,
    workspace,
  ]);

  const savedTools = session?.toolEvents;
  const visibleLiveTools = sessionWithheld ? null : liveTools;
  const { toolEventsByMessageId, evidenceBreakdowns, latestComparison } = useMemo(() => {
    const toolEventsByMessageId = new Map<number, ToolEventReply[]>();
    const breakdowns = new Map<string, EvidenceBreakdown>();
    let latestComparison: ToolEventReply | undefined;
    const events = new Map(
      [...(savedTools ?? []), ...(visibleLiveTools ?? [])].map((event) => [event.id, event]),
    );
    for (const event of events.values()) {
      if (withheldMessageIds.has(event.messageId)) continue;
      const group = toolEventsByMessageId.get(event.messageId);
      if (group) group.push(event);
      else toolEventsByMessageId.set(event.messageId, [event]);
      if (event.phase === "end" && event.outcome === "ok") {
        if (event.evidenceBreakdown) breakdowns.set(event.seqKey, event.evidenceBreakdown);
        if (event.toolName === "compare_figures" && event.comparison) latestComparison = event;
      }
    }
    return {
      toolEventsByMessageId,
      evidenceBreakdowns: Object.fromEntries(breakdowns),
      latestComparison,
    };
  }, [savedTools, visibleLiveTools, withheldMessageIds]);
  const comparison = latestComparison?.comparison;
  const skillsKey = selectionKey(pickedSkills.map((s) => s.id));
  const activePlan =
    wf.plan && (wf.plan.topicsKey === null || wf.plan.skillsKey === skillsKey) ? wf.plan : null;
  const chains = workflowReady && session && wf.chains?.id === session.id ? wf.chains.items : [];
  const runDrafts = workflowReady && session && wf.drafts?.id === session.id ? wf.drafts.items : [];
  const wfSid = session?.id ?? null;
  const wfKey = session ? session.rev + session.lastSeq : 0;
  useEffect(() => {
    if (!wfSid || !workflowReady) return;
    const ac = new AbortController();
    const { chains: cv, drafts: dv } = wfVerRef.current;
    const current = (key: "chains" | "drafts", version: number) =>
      !ac.signal.aborted &&
      activeSessionRef.current === wfSid &&
      (resultsRef.current.get(wfSid)?.entitlementEpoch ?? 0) === entitlementEpoch &&
      wfVerRef.current[key] === version;
    const get = async <T,>(k: "chains" | "drafts", v: number, p: Promise<T>, f: (r: T) => void) => {
      try {
        const r = await p;
        if (current(k, v)) f(r);
      } catch (e: unknown) {
        if (!current(k, v)) return;
        if (!isFailure(e) || (e.status !== 404 && e.error !== "iq_unavailable")) console.warn(k, e);
        setWf((w) => ({ ...w, [k]: { id: wfSid, items: [] } }));
      }
    };
    void get("chains", cv, V2.listChains(wfSid, ac.signal), (r) => {
      setWf((w) => ({ ...w, chains: { id: wfSid, items: r.chains } }));
    });
    void get("drafts", dv, V2.listRunDrafts(wfSid, ac.signal), (r) => {
      setWf((w) => ({ ...w, drafts: { id: wfSid, items: r.drafts } }));
    });
    return () => {
      ac.abort();
    };
  }, [wfSid, wfKey, entitlementEpoch, workflowReady]);
  const hasOpeningMessage =
    session?.messages.some((msg) => !isRefusedTurn(msg) && msg.kind === "opening") ?? false;
  const effectiveOpening: OpeningKind | null = hasOpeningMessage ? "summary" : openingNotice;
  const running =
    sending ||
    (session?.messages.some((msg) => isDraftTurn(msg) && msg.kind !== "summary") ?? false);
  const runningMessageId =
    session?.messages.find(
      (msg) => isDraftTurn(msg) && msg.role === "assistant" && msg.kind !== "summary" && msg.id > 0,
    )?.id ?? null;
  const stopping = runningMessageId !== null && stoppingMessageId === runningMessageId;
  const canContinue =
    session !== null &&
    (session.state === "archived" || session.state === "closed" || continueRefused);
  const checkOpeningForId =
    session && session.messages.length === 0 && session.lastSeq > 0 && openingNotice === null
      ? session.id
      : null;

  useEffect(() => {
    if (!checkOpeningForId) return;
    const controller = new AbortController();
    void getEvents(checkOpeningForId, 0, 0, controller.signal)
      .then((batch) => {
        if (controller.signal.aborted) return;
        for (const ev of batch.events) {
          if (ev.kind !== "notice") continue;
          const kind = openingKindFromNotice(ev.body);
          if (kind !== null) {
            setOpeningNotice(kind);
            return;
          }
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) console.warn("IQ opening notice check failed", error);
      });
    return () => {
      controller.abort();
    };
  }, [checkOpeningForId]);
  const renderedMessages = useMemo(
    () =>
      (session?.messages ?? []).map((message) => {
        if (isRefusedTurn(message)) return message;
        if (withheldMessageIds.has(message.id)) return message;
        const extra = deltas
          .filter((d) => d.messageId === message.id && d.seq > (session?.lastSeq ?? 0))
          .slice()
          .sort((a, b) => a.seq - b.seq)
          .map((d) => d.body)
          .join("");
        const body = message.typedResult ? message.body : normalizeLegacyMessage(message).body;
        return extra ? { ...message, body: body + extra } : message;
      }),
    [session, deltas, withheldMessageIds],
  );
  const needsReviewMessages = new Set<number>();
  const grillChains = new Map(
    chains.filter((chain) => chain.mode === "grill").map((chain) => [chain.id, chain]),
  );
  const grillAnswers = new Map<number, GrillAnswerBinding>();
  const pendingReview = Object.values(sessionResults.byId).flatMap((result) => {
    if (
      !result.available ||
      (result.messageId !== null && withheldMessageIds.has(result.messageId))
    )
      return [];
    if (result.kind === "step_output" && result.messageId !== null && result.chainId) {
      const step = grillChains
        .get(result.chainId)
        ?.steps.find(
          (candidate) =>
            candidate.state === "ready" && `step-${String(candidate.idx)}` === result.stepId,
        );
      if (step)
        grillAnswers.set(result.messageId, {
          stepNumber: step.idx + 1,
          topicLabel: step.topicLabel,
          dimensions: result.payload.dimensions,
        });
    }
    if (result.reviewState !== "needs_review") return [];
    if (result.messageId === null) return [result];
    needsReviewMessages.add(result.messageId);
    return [];
  });
  const lastTurnRefused = useMemo(
    () =>
      renderedMessages.reduce((refused, entry) => {
        if (isRefusedTurn(entry)) return true;
        return entry.role === "assistant" && entry.kind === "turn" && entry.state === "complete"
          ? false
          : refused;
      }, false),
    [renderedMessages],
  );
  const messageCount = renderedMessages.length;
  const transcriptSessionId = session?.id ?? null;
  const jointComparisonNeedsNames =
    noteMode === "compare" && activeComparison?.variant === "joint" && !activeComparison.matrix;
  const jointNoteNeedsNames =
    noteMode === "note" &&
    note?.entries?.some((entry) => {
      const payload = (entry.typedResult ?? entry.typed_result)?.structured;
      return payload && "parentResults" in payload && payload.comparison === null;
    });
  const catalogScope =
    !notesOnly &&
    (jointComparisonNeedsNames ||
      jointNoteNeedsNames ||
      [...grillAnswers.values()].some(({ dimensions }) => hasIssuerDimensions(dimensions)))
      ? `${transcriptSessionId ?? ""}:${String(entitlementEpoch)}`
      : null;
  const { value: grillCatalog } = useResource(
    useCallback(
      (signal: AbortSignal) =>
        catalogScope ? V2.listTopics("", signal) : Promise.resolve(undefined),
      [catalogScope],
    ),
  );
  const issuerNames = useMemo(() => {
    const issuers = grillCatalog?.issuers;
    if (!issuers) return undefined;
    const names = new Map(issuers.map(({ key, name }) => [key, name]));
    for (const { publicKey, name } of issuers)
      if (publicKey && !names.has(publicKey)) names.set(publicKey, name);
    return Object.fromEntries(names);
  }, [grillCatalog]);
  const { provenanceByMessage, hasUncheckedProseByMessage } = useMemo(() => {
    const provenance = new Map<string, readonly ProvenancePill[]>();
    const unchecked = new Map<string, boolean>();
    for (const message of renderedMessages) {
      if (isRefusedTurn(message)) continue;
      if (message.provenance?.length) provenance.set(String(message.id), message.provenance);
      if (message.hasUncheckedProse) unchecked.set(String(message.id), true);
    }
    return {
      provenanceByMessage: Object.fromEntries(provenance),
      hasUncheckedProseByMessage: Object.fromEntries(unchecked),
    };
  }, [renderedMessages]);
  const scrollContent = useMemo(
    () => ({
      transcriptSessionId,
      messageCount,
      notice,
      pendingPrivate,
      privateAction: wf.priv,
      canContinue,
    }),
    [transcriptSessionId, messageCount, notice, pendingPrivate, wf.priv, canContinue],
  );
  const grillAnswerCount = grillAnswers.size;
  const grillCatalogReady = issuerNames !== undefined;
  const scrollTarget = useMemo(
    () => ({ scrollContent, grillAnswerCount, grillCatalogReady }),
    [scrollContent, grillAnswerCount, grillCatalogReady],
  );
  const lastScroll = useRef<{
    target: typeof scrollTarget;
    bottom: number;
    awayFromBottom: boolean;
  } | null>(null);
  useLayoutEffect(() => {
    const el = transcriptRef.current;
    const { scrollContent } = scrollTarget;
    const hasContent =
      scrollContent.messageCount ||
      scrollContent.notice ||
      scrollContent.pendingPrivate ||
      scrollContent.privateAction ||
      scrollContent.canContinue;
    const previous = lastScroll.current;
    if (!el || !hasContent || !transcriptVisible || previous?.target === scrollTarget) return;
    const firstScroll =
      previous?.target.scrollContent.transcriptSessionId !== scrollContent.transcriptSessionId;
    const metadataOnly = previous?.target.scrollContent === scrollContent;
    const height = el.scrollHeight;
    // The new details already contribute to scrollHeight, so compare with the prior bottom.
    const awayFromBottom =
      metadataOnly &&
      (previous.awayFromBottom || el.scrollTop < previous.bottom - TRANSCRIPT_BOTTOM_TOLERANCE);
    lastScroll.current = { target: scrollTarget, bottom: height - el.clientHeight, awayFromBottom };
    if (awayFromBottom) return;
    if (firstScroll || metadataOnly || prefersReduced || typeof el.scrollTo !== "function")
      el.scrollTop = height;
    else el.scrollTo({ top: height, behavior: "smooth" });
  }, [scrollTarget, transcriptVisible, prefersReduced]);

  const handleDelta = useCallback((seq: number, messageId: number, body: string) => {
    setDeltas((prev) =>
      prev.some((i) => i.seq === seq) ? prev : [...prev, { seq, messageId, body }],
    );
  }, []);
  const handleNotice = useCallback(
    (body: string) => {
      const destId = continuedSessionId(body);
      if (destId !== null) {
        navigate(`/iq/s/${encodeURIComponent(destId)}`);
        return;
      }
      const opening = openingKindFromNotice(body);
      if (opening !== null) setOpeningNotice(opening);
    },
    [navigate],
  );
  const handleReload = useCallback(
    (legacyWithholdingEnded?: true) => {
      if (!activeId) return;
      if (legacyWithholdingEnded) legacyWithholdingEndedFor.current = activeId;
      if (comparisonSessionId) retryComparisons();
      setReloadReq((prev) => ({ id: activeId, nonce: (prev?.nonce ?? 0) + 1 }));
    },
    [activeId, retryComparisons, comparisonSessionId],
  );
  function handleTypedResult(id: string, event: EventReply) {
    if (id !== activeSessionRef.current) return;
    const previous = resultsRef.current.get(id) ?? EMPTY_RESULTS;
    const next = applyLiveEvent(previous, event, id);
    if (next === previous) return;
    if (next.entitlementEpoch !== previous.entitlementEpoch) {
      invalidateRevocation({
        sources: [
          {
            sessionId: id,
            resultIds: [...next.withheldIds].filter((rid) => !previous.withheldIds.has(rid)),
            messageIds: event.messageId === null ? [] : [event.messageId],
          },
        ],
      });
    } else if (comparisonSessionId === id) {
      comparisonList.retry();
    }
    const current = resultsRef.current.get(id) ?? EMPTY_RESULTS;
    publishResults(id, current, current === previous ? next : applyLiveEvent(current, event, id));
  }
  function handleWithholding(
    id: string,
    withheldResultIds: readonly string[],
    withheldMessageIds: readonly number[],
    renewed: boolean,
  ) {
    if (id !== activeSessionRef.current) return;
    if (!withheldResultIds.length && !withheldMessageIds.length)
      legacyWithholdingEndedFor.current = null;
    const previous = resultsRef.current.get(id) ?? EMPTY_RESULTS;
    const next = applyWithholdingSignal(previous, {
      sessionId: id,
      withheldResultIds,
      withheldMessageIds,
      renewed,
    });
    if (next !== previous) {
      invalidateRevocation({
        sources: [
          { sessionId: id, resultIds: withheldResultIds, messageIds: withheldMessageIds, renewed },
        ],
      });
    } else if (
      !workflowEpochReconciled(next) &&
      syncedValue?.id === id &&
      syncedValue.nonce === reloadReq?.nonce
    ) {
      handleReload();
    }
  }
  function publishResults(id: string, previous: TypedResultState, next: TypedResultState) {
    if (next === previous) return;
    const states = new Map(resultsRef.current).set(id, next);
    resultsRef.current = states;
    setResults(states);
    if (id === activeSessionRef.current)
      applyEntitlementBoundary(id, previous, next, cachedSession);
  }
  function applyEntitlementBoundary(
    id: string,
    previous: TypedResultState,
    next: TypedResultState,
    snapshot: SessionReply | null,
  ) {
    if (next.entitlementEpoch === previous.entitlementEpoch) return;
    setReloadReq((prev) => ({ id, nonce: prev?.id === id ? prev.nonce + 1 : 0 }));
    setWf((w) => ({ ...INIT_WF, busy: w.busy }));
    setPickedTopics([]);
    setMenuState({ open: false });
    setPendingPrivate(null);
    setSourceRefusal(null);
    if (!snapshot) return;
    const hidden = hiddenMessageIds(snapshot, next);
    setDeltas((items) => items.filter((item) => !hidden.has(item.messageId)));
    setLiveTools((items) => items.filter((item) => !hidden.has(item.messageId)));
  }
  function handleEventError(failure: Failure) {
    if (failure.error === "iq_unavailable") {
      setIqOff({ reason: failure.reason });
      return;
    }
    if (isPageMissingFailure(failure)) {
      const sid = activeSessionRef.current;
      if (sid && failure.status === 404) {
        invalidateRevocation({ sources: [comparisonSource(sid)], sticky: true });
      }
      setNotFound(true);
      return;
    }
    setNotice(immediateNotice(failure));
  }

  function reloadSelection() {
    setLookup({ route: selectionRef, ref: selection?.selectionRef });
    setReplacement(undefined);
    setUsePinned(undefined);
  }

  function handleRefused(receipt: RefusedTurnReceipt) {
    const { id } = receipt;
    reloadSelection();
    setDeltas((items) => items.filter((item) => item.messageId !== id));
    setSession((current) => {
      if (!current || current.messages.some((item) => item.id === id && isRefusedTurn(item)))
        return current;
      const messages = current.messages.filter(
        (item, i, rows) =>
          item.id !== id &&
          item.id !== -id &&
          (isRefusedTurn(item) || item.role !== "analyst" || rows[i + 1]?.id !== id),
      );
      return { ...current, messages: [...messages, receipt] };
    });
  }

  function applySelection(reply: SelectionOutcomeReply) {
    setPendingPrivate(null);
    setReplacement({ route: selectionRef, reply });
    setPickerOpen(reply.outcome === "needsIndependentSelection");
  }

  async function actOnSelection(
    action: () => Promise<SelectionOutcomeReply | string>,
    returning = false,
  ) {
    if (selectionRequest.current) return;
    selectionRequest.current = selectionScope;
    setSelectionAction({ scope: selectionScope, error: "" });
    try {
      const reply = await action();
      if (selectionRequest.current !== selectionScope) return;
      setSelectionAction(undefined);
      if (typeof reply === "string") navigate(reply);
      else applySelection(reply);
    } catch (error: unknown) {
      if (selectionRequest.current !== selectionScope) return;
      if (
        isFailure(error) &&
        ((error.status === 404 && !(returning && selection?.outcome === "ready")) ||
          (returning && error.status === 409 && error.error === "library_unavailable"))
      ) {
        setPendingPrivate(null);
        setUsePinned(undefined);
        setReplacement({ route: selectionRef, reply: null });
      } else {
        setSelectionAction({
          scope: selectionScope,
          error: selectionMessage(error, LIBRARY_UNAVAILABLE),
        });
      }
    } finally {
      if (selectionRequest.current === selectionScope) selectionRequest.current = null;
    }
  }

  function returnSelection(ref: string) {
    return actOnSelection(() => selectionReturnDestination(ref), true);
  }

  async function applySendFailure(
    error: unknown,
    token: number,
    fallbackSession?: SessionReply,
  ): Promise<boolean> {
    if (!isFailure(error)) {
      console.warn("IQ chat request failed", error);
      setNotFound(true);
      return false;
    }
    if (error.error === "iq_unavailable") {
      setIqOff({ reason: error.reason });
      return false;
    }
    if (isPageMissingFailure(error)) {
      setNotFound(true);
      return false;
    }
    if (error.error === "revision_conflict") {
      const current = error.current;
      const reloadId = activeSessionRef.current ?? fallbackSession?.id;
      const previous = (reloadId && resultsRef.current.get(reloadId)) || EMPTY_RESULTS;
      const next =
        current &&
        current.id === reloadId &&
        sessionResults.entitlementEpoch === previous.entitlementEpoch
          ? applySavedSession(previous, current, {
              requestEpoch: sessionResults.entitlementEpoch,
              authoritative: false,
            })
          : undefined;
      if (current && next) publishResults(current.id, previous, next);
      // After an entitlement boundary, only a successful GET can replace the transcript.
      if (current && next && next.entitlementEpoch === 0) {
        setSession(current);
        const hidden = hiddenMessageIds(current, next);
        setDeltas((prev) =>
          prev.filter((item) => item.seq > current.lastSeq && !hidden.has(item.messageId)),
        );
        if (!current.messages.some(isDraftTurn)) setStoppingMessageId(null);
        if (!current.messages.some((msg) => isDraftTurn(msg) && msg.kind === "summary")) {
          setSummarisingState(false);
        }
      } else {
        if (fallbackSession) setSession((prev) => prev ?? fallbackSession);
        if (reloadId && (!next || next.entitlementEpoch === previous.entitlementEpoch)) {
          setReloadReq((prev) => ({
            id: reloadId,
            nonce: prev?.id === reloadId ? prev.nonce + 1 : 0,
          }));
        }
      }
      setNotice({ kind: "reload" });
      return true;
    }
    if (error.error === "stopped") {
      try {
        const budget = await getBudget();
        if (epochRef.current !== token) return false;
        setSession((prev) => {
          const base = prev ?? fallbackSession;
          return base ? { ...base, budget } : null;
        });
        setNotice(stoppedNotice(error, budget));
        return true;
      } catch (budgetError: unknown) {
        if (epochRef.current !== token) return false;
        if (isFailure(budgetError) && budgetError.error === "iq_unavailable") {
          setIqOff({ reason: budgetError.reason });
          return false;
        }
        if (isFailure(budgetError) && isPageMissingFailure(budgetError)) {
          setNotFound(true);
          return false;
        }
        console.warn("IQ budget reload failed", budgetError);
        if (fallbackSession) setSession((prev) => prev ?? fallbackSession);
        setNotice({ kind: "stopped", cause: error.cause ?? null, remedy: null });
        return true;
      }
    }
    if (fallbackSession) setSession((prev) => prev ?? fallbackSession);
    if (error.error === "will_not_fit" || error.error === "session_closed") {
      setContinueRefused(true);
    }
    setNotice(
      workspace || starter
        ? { kind: "message", text: selectionMessage(error) }
        : immediateNotice(error),
    );
    return true;
  }

  function updatePickedTopics(derive: (prev: readonly PickedTopic[]) => readonly PickedTopic[]) {
    const next = derive(pickedTopicsRef.current);
    if (next === pickedTopicsRef.current) return;
    setSourceRefusal(null);
    pickedTopicsRef.current = next;
    topicVerRef.current += 1;
    const nextTopicsKey = selectionKey(next.map((t) => t.key));
    setPickedTopics(next);
    setWf((w) => {
      const ev = w.ev && w.ev.topicsKey === nextTopicsKey ? w.ev : null;
      const plan =
        w.plan && (w.plan.topicsKey === null || w.plan.topicsKey === nextTopicsKey) ? w.plan : null;
      return ev === w.ev && plan === w.plan ? w : { ...w, ev, plan };
    });
  }

  function openCreatedSession(id: string) {
    if (selection && selection.outcome !== "needsIndependentSelection")
      setReplacement({ reply: selection });
    inflightRef.current = null;
    setSending(false);
    setJustCreatedId(id);
    navigate(`/iq/s/${encodeURIComponent(id)}`);
  }

  function changeCreditOs(enabled: boolean) {
    setCosChoice(enabled);
    if (enabled && !persistedRetainedScope) setKeepHistory(false);
    setSourceRefusal(null);
    setHistoryChoice(!enabled && !retainedScope && hasDeskHistory);
  }

  async function startCleanChat() {
    if (inflightRef.current || sendBlocked || queueBusy) return;
    function blockDirtyNote(renderedDirty = false) {
      if (!boundNoteDirtyRef.current && !renderedDirty) return false;
      setNotice({
        kind: "message",
        text: "Save or discard your note edits before starting a clean chat.",
      });
      return true;
    }
    if (blockDirtyNote(boundNoteDirty)) return;
    const token = epochRef.current;
    inflightRef.current = "send";
    setSending(true);
    setNotice(null);
    try {
      const created = await createSession();
      if (epochRef.current !== token) return;
      if (blockDirtyNote()) return;
      ensured.current = null;
      setCosChoice(false);
      setWebChoice(false);
      setHistoryChoice(false);
      setKeepHistory(false);
      setCleanChatId(created.id);
      setQueueDrafts(new Map());
      setSourceRefusal(null);
      setSession(sessionFromCreated(created));
      setReloadReq({ id: created.id, nonce: 0 });
      setDeltas([]);
      setLiveTools([]);
      setAttachment(null);
      setAttachmentRefresh(false);
      setPendingPrivate(null);
      setContinueRefused(false);
      setOpeningNotice(null);
      setStarter(undefined);
      setReplacement(undefined);
      setLookup(undefined);
      setUsePinned(undefined);
      setPickerOpen(false);
      setSelectedNoteId(null);
      setQueryNoteId(null);
      setNoteMode("ask");
      setVisitedModes(new Set(["ask"]));
      setPromotion(null);
      setInspector(undefined);
      updatePickedTopics((prev) => (prev.length ? [] : prev));
      setPickedSkills([]);
      setWf(INIT_WF);
      setJustCreatedId(created.id);
      returnFocusSession.current = created.id;
      navigate(`/iq/s/${encodeURIComponent(created.id)}`);
    } catch (error: unknown) {
      if (epochRef.current === token) await applySendFailure(error, token);
    } finally {
      if (epochRef.current === token) {
        inflightRef.current = null;
        setSending(false);
      }
    }
  }

  function takeSourceRefusal(error: unknown, turn: UnsentTurn): boolean {
    if (!isFailure(error) || error.status !== 409) return false;
    if (error.error === "clean_mode_choice_required") {
      setHistoryChoice(true);
      return true;
    }
    const text = webRefusal(error);
    if (text) {
      setSourceRefusal({ text, retry: error.allowInternalOnly === true ? turn : undefined });
      return true;
    }
    if (error.error === "ambiguous_issuer") {
      setSourceRefusal({ text: AMBIGUOUS_ISSUER, candidates: error.candidates });
      return true;
    }
    return false;
  }

  function applySentTurn(
    nextId: string,
    text: string,
    sent: SentMessage,
    opts: {
      clearComposer: boolean;
      cosEnabled: boolean;
      createdLabel?: SessionReply["label"];
      forcePrivate?: boolean;
      navigateToCreated?: boolean;
    },
  ) {
    setPendingPrivate(null);
    setContinueRefused(false);
    setStarter(undefined);
    if (opts.clearComposer) {
      setComposerText((prev) => (prev.trim() === text ? "" : prev));
      updatePickedTopics((prev) => (prev.length ? [] : prev));
      setPickedSkills([]);
    }
    setSession((prev) => {
      const same = prev?.id === nextId ? prev : null;
      const msgs = same?.messages ?? [];
      const found = same?.messages.some(
        (msg) => msg.id === sent.messageId || msg.id === -sent.messageId,
      )
        ? same
        : null;
      const fallbackLabel = same?.label ?? opts.createdLabel ?? "public";
      const label = opts.forcePrivate ? "private" : fallbackLabel;
      return {
        ...same,
        id: nextId,
        label,
        deskHistory: opts.cosEnabled || sessionHasDeskHistory(same),
        retainedHistoryScope: same?.retainedHistoryScope || sent.retainedHistoryScope,
        state: found ? found.state : "open",
        rev: same ? Math.max(same.rev, sent.rev) : sent.rev,
        lastSeq: same?.lastSeq ?? 0,
        messages: found
          ? msgs
          : [
              ...msgs,
              makeTurn(-sent.messageId, msgs.length + 1, "analyst", text, false),
              makeTurn(sent.messageId, msgs.length + 2, "assistant", "", true),
            ],
        files: same?.files ?? [],
        budget: same?.budget ?? EMPTY_BUDGET,
        adminReads: same?.adminReads ?? [],
        capabilities: same?.capabilities ?? { queue: true, fork: false, memory: true },
      };
    });
    if (opts.navigateToCreated) openCreatedSession(nextId);
  }

  async function sendWithOperation(id: string, body: Parameters<typeof sendMessage>[1]) {
    const key = JSON.stringify([id, { ...body, rev: undefined }]);
    const previous = sendAttempt.current;
    const attempt = previous?.key === key ? previous : { key, id: newSendOperationId() };
    sendAttempt.current = attempt;
    try {
      const reply = await sendMessage(id, { ...body, operationId: attempt.id });
      if (sendAttempt.current === attempt) sendAttempt.current = null;
      return reply;
    } catch (error) {
      if (!unconfirmedSend(error) && sendAttempt.current === attempt) sendAttempt.current = null;
      throw error;
    }
  }

  async function sendTurn(
    text: string,
    picks: MessageRetryPayload,
    {
      clearComposer = true,
      internalOnly = false,
      freshOperation = false,
    }: { clearComposer?: boolean; internalOnly?: boolean; freshOperation?: boolean } = {},
  ) {
    if (
      sendBlocked ||
      selectionPending ||
      inflightRef.current !== null ||
      sending ||
      queueBusy ||
      wf.busy ||
      sessionPending ||
      historyChoice
    )
      return;
    const token = epochRef.current;
    const webVersion = webAvailabilityVersion.current;
    const requestedWeb = internalOnly ? false : webEnabled || undefined;
    inflightRef.current = "send";
    setSending(true);
    setNotice(null);
    setSourceRefusal(null);
    const retainHistory = !cosEnabled && retainedScope ? true : undefined;
    let created: CreatedSession | null = null;
    let sentRev: number | undefined;
    try {
      created = session ? null : await ensureProvisionalSession();
      if (epochRef.current !== token) return;
      const nextId = created?.id ?? session?.id;
      const rev = created?.rev ?? session?.rev;
      if (!nextId || rev === undefined) return;
      sentRev = rev;
      if (freshOperation) sendAttempt.current = null;
      const sent = await sendWithOperation(nextId, {
        rev,
        text,
        ...sendPicks(picks),
        ...(cosEnabled ? turnBinding(selection ?? undefined, starter) : {}),
        cosEnabled,
        webEnabled: requestedWeb,
        retainHistory,
      });
      if (epochRef.current !== token) return;
      if ("outcome" in sent) applySelection(sent);
      else
        applySentTurn(nextId, text, sent, {
          clearComposer,
          cosEnabled,
          createdLabel: created?.label,
          navigateToCreated: created !== null,
        });
    } catch (error: unknown) {
      if (epochRef.current !== token) return;
      const fallbackSession = created ? sessionFromCreated(created) : undefined;
      if (
        isFailure(error) &&
        error.status === 409 &&
        (error.error === "label_would_rise" || error.error === "private_figure_warning") &&
        sentRev !== undefined
      ) {
        const targetId = created?.id ?? session?.id;
        if (targetId) {
          const isWarn = error.error === "private_figure_warning";
          if (isWarn) setInspector(undefined);
          const { matchedCount = 0, scanIncomplete = false } = error;
          setPendingPrivate({
            sessionId: targetId,
            rev: sentRev,
            text,
            picks,
            clearComposer,
            created: created !== null,
            search: {
              cosEnabled,
              webEnabled:
                isWarn && webVersion !== webAvailabilityVersion.current ? undefined : requestedWeb,
              retainHistory,
            },
            warn: isWarn ? { matchedCount, scanIncomplete } : undefined,
          });
          if (fallbackSession) setSession((prev) => prev ?? fallbackSession);
          if (fallbackSession && isWarn) openCreatedSession(targetId);
          return;
        }
      }
      if (sentRev !== undefined && takeSourceRefusal(error, { text, picks, clearComposer })) {
        if (created && fallbackSession) {
          setSession((prev) => prev ?? fallbackSession);
          openCreatedSession(created.id);
        }
        return;
      }
      const kept = await applySendFailure(error, token, fallbackSession);
      if (created && kept && epochRef.current === token) openCreatedSession(created.id);
    } finally {
      if (epochRef.current === token) {
        inflightRef.current = null;
        setSending(false);
      }
    }
  }

  async function confirmPrivate() {
    if (
      sendBlocked ||
      selectionPending ||
      !pendingPrivate ||
      inflightRef.current !== null ||
      sending ||
      wf.busy
    )
      return;
    const current = pendingPrivate;
    if (current.clearComposer && composerText.trim() !== current.text.trim()) {
      setPendingPrivate(null);
      setNotice({ kind: "message", text: "Message text changed. Review and send again." });
      return;
    }
    const isWarn = current.warn !== undefined;
    const token = epochRef.current;
    inflightRef.current = "send";
    setSending(true);
    setNotice(null);
    try {
      const sent = await sendWithOperation(current.sessionId, {
        rev: current.rev,
        text: current.text,
        ...sendPicks(current.picks),
        ...(current.search.cosEnabled ? turnBinding(selection ?? undefined, starter) : {}),
        cosEnabled: current.search.cosEnabled,
        webEnabled: isWarn && (!webAvailable || webLocked) ? undefined : current.search.webEnabled,
        retainHistory: current.search.retainHistory,
        ...(isWarn ? { acknowledgePrivateWarning: true } : { acceptPrivate: true }),
      });
      if (epochRef.current !== token) return;
      if ("outcome" in sent) applySelection(sent);
      else
        applySentTurn(current.sessionId, current.text, sent, {
          clearComposer: current.clearComposer,
          cosEnabled: current.search.cosEnabled,
          ...(!isWarn ? { forcePrivate: true } : {}),
          navigateToCreated: !isWarn && current.created,
        });
    } catch (error: unknown) {
      if (epochRef.current !== token) return;
      if (!unconfirmedSend(error)) setPendingPrivate(null);
      const kept = takeSourceRefusal(error, current) || (await applySendFailure(error, token));
      if (
        !unconfirmedSend(error) &&
        !isWarn &&
        current.created &&
        kept &&
        epochRef.current === token
      )
        openCreatedSession(current.sessionId);
    } finally {
      if (epochRef.current === token) {
        inflightRef.current = null;
        setSending(false);
      }
    }
  }

  function startSeparateChat() {
    ensured.current = null;
    const wasCreatedInline =
      pendingPrivate !== null && !pendingPrivate.warn && pendingPrivate.created;
    setPendingPrivate(null);
    setWf((w) => ({ ...w, priv: null }));
    setNotice(null);
    if (wasCreatedInline && !sessionId) {
      setSession(null);
      setDeltas([]);
      setComposerText("");
      updatePickedTopics((prev) => (prev.length ? [] : prev));
      setPickedSkills([]);
    }
    navigate("/iq");
  }

  async function runWfAct(
    a: WorkflowAction,
    {
      accept = false,
      acknowledge = false,
      viewFirst,
      viewFirstTarget = a.kind === "vf" && a.stepIdx !== undefined ? a : undefined,
      confirmStepIdx = a.kind === "continue" ? a.confirmStepIdx : undefined,
    }: ContinuationConfirmation = {},
  ) {
    if (
      deskActionsBlockedRef.current ||
      sendBlocked ||
      !workflowReady ||
      selectionPending ||
      inflightRef.current !== null ||
      wf.busy ||
      sending
    )
      return;
    const tok = epochRef.current;
    const chainVersion = wfVerRef.current.chains;
    const workflowCurrent = () =>
      epochRef.current === tok &&
      wfVerRef.current.chains === chainVersion &&
      (!sid0 || (resultsRef.current.get(sid0)?.entitlementEpoch ?? 0) === entitlementEpoch);
    if (a.kind === "start" && activePlan?.reply !== a.plan) return;
    const filesVer = wfVerRef.current.files;
    const canProceed = () =>
      workflowCurrent() && !deskActionsBlockedRef.current && wfVerRef.current.files === filesVer;
    const loadCatalog = async (refresh: boolean) => {
      if (!refresh && readinessCatalog.current) return readinessCatalog.current;
      const catalog = await V2.listTopics("");
      if (workflowCurrent()) readinessCatalog.current = catalog;
      return catalog;
    };
    const selVer = topicVerRef.current;
    const selTopics = pickedTopicsRef.current;
    const selSkills = pickedSkills;
    const selTopicsKey = selectionKey(selTopics.map((t) => t.key));
    const planning = a.kind === "plan" || a.kind === "files" || a.kind === "gap";
    const termsVersion = selSkills.some(({ id }) => id === "covenants")
      ? wf.termsVersion.trim() || undefined
      : undefined;
    const cache = stepPrompts.current;
    const draftPrompt = composerText.trim();
    let stepPrompt = planning ? draftPrompt : undefined;
    if (a.kind === "rerun") stepPrompt = chainPrompt(cache, a.chain.sessionId, a.chain.id);
    if (a.kind === "start" && activePlan?.reply === a.plan)
      stepPrompt = activePlan.topicsKey === selTopicsKey ? draftPrompt : activePlan.rerunPrompt;
    const put = (u: Partial<WfState> | ((w: WfState) => WfState)) => {
      if (epochRef.current === tok) setWf((w) => (typeof u === "function" ? u(w) : { ...w, ...u }));
    };
    const upCh = (ch: V2.ChainReply, clr = false) => {
      if (!workflowCurrent()) return;
      wfVerRef.current.chains += 1;
      put((w) => ({
        ...w,
        priv: null,
        plan: clr ? null : w.plan,
        vf: w.vf?.chainId === ch.id ? null : w.vf,
        chains: upsert(w.chains, ch.sessionId, ch),
      }));
    };
    const cont = async (c: V2.ChainReply) => {
      const r = await V2.continueChain(c.sessionId, c.id, {
        rev: c.rev,
        viewFirst,
        confirmStepIdx:
          c.mode === "grill" && confirmStepIdx === V2.nextWorkflowStep(c)?.idx
            ? confirmStepIdx
            : undefined,
        acceptPrivate: accept || undefined,
        stepPrompt: chainPrompt(cache, c.sessionId, c.id),
        acknowledgePrivateWarning: acknowledge || undefined,
      });
      if (workflowCurrent() && (r.status === "running" || r.messageId != null)) {
        if (accept) setSession((p) => (p ? { ...p, label: "private" } : p));
        setReloadReq((prev) => ({
          id: c.sessionId,
          nonce: prev?.id === c.sessionId ? prev.nonce + 1 : 0,
        }));
      }
      return r.chain;
    };
    const vfChainId = viewFirstTarget?.chainId ?? (a.kind === "vf" ? a.chainId : undefined);
    const vfCh = vfChainId ? chains.find((x) => x.id === vfChainId) : undefined;
    const vfStep = vfCh && V2.nextWorkflowStep(vfCh);
    if (
      viewFirstTarget
        ? !vfCh ||
          vfCh.rev !== viewFirstTarget.rev ||
          !vfStep ||
          vfStep.idx !== viewFirstTarget.stepIdx ||
          (vfStep.topicKey ?? null) !== (viewFirstTarget.topicKey ?? null)
        : a.kind === "vf" && vfStep
    ) {
      put({
        vf: null,
        priv: null,
        warning: null,
        err: "The workflow step changed. Continue the current step to enter your view.",
      });
      return;
    }
    const t0 = selTopics[0];
    const dk = t0?.key;
    const sid0 = "chain" in a ? a.chain.sessionId : (vfCh?.sessionId ?? session?.id);
    if (!sid0 && (sessionPending || a.kind === "vf")) return;
    if (a.kind === "check" && !t0) {
      put({ err: "Select an issuer or group to check evidence." });
      return;
    }
    if (a.kind === "draft" && (!dk || selTopics.length > 1)) {
      put({ err: `Select ${dk ? "a single issuer" : "an issuer"} to draft a run.` });
      return;
    }
    if (planning && (!selSkills.length || !selTopics.length)) {
      put({ err: "Select at least one skill and topic first." });
      return;
    }
    const chars = stepPrompt ? Array.from(stepPrompt).length : 0;
    if (chars > 2000 || (stepPrompt && UNPRINTABLE_NON_NEWLINE.test(stepPrompt))) {
      put({ err: "Use up to 2,000 printable characters for workflow instructions, without tabs." });
      return;
    }
    const vfAct: WorkflowAction | null = vfCh ? { kind: "continue", chain: vfCh } : null;
    const priv = a.kind === "start" || a.kind === "continue" ? a : a.kind === "vf" ? vfAct : null;
    const cid = a.kind === "continue" ? a.chain.id : a.kind === "vf" ? a.chainId : undefined;
    inflightRef.current = "wf";
    put({ busy: true, err: null, warning: null });
    let created: CreatedSession | null = null;
    let shouldNav = false;
    try {
      let sid = sid0;
      if (!sid) {
        created = await ensureProvisionalSession();
        if (!canProceed()) return;
        sid = created.id;
      }
      if (a.kind === "continue") upCh(await cont(vfCh ?? a.chain));
      else if (a.kind === "check") {
        if (topicVerRef.current !== selVer) {
          shouldNav = true;
          return;
        }
        const ev = await checkTopicEvidence(
          sid,
          selTopics,
          session?.label === "private",
          { termsVersion },
          canProceed,
          loadCatalog,
        );
        if (!canProceed()) return;
        if (topicVerRef.current === selVer)
          put({ ev, plan: null, err: ev ? null : NO_READINESS_ISSUERS });
      } else if (a.kind === "draft" && dk) {
        if (topicVerRef.current !== selVer) {
          shouldNav = true;
          return;
        }
        const purpose =
          selSkills.map(({ id }) => PURPOSE_BY_SKILL.get(id)).find(Boolean) ??
          "lite_credit_assessment";
        const d = await V2.createRunDraft(sid, { issuerKey: dk, purpose });
        if (!workflowCurrent()) return;
        wfVerRef.current.drafts += 1;
        put((w) => ({ ...w, drafts: upsert(w.drafts, d.sessionId, d) }));
      } else if (a.kind === "vf") {
        if (vfStep) viewFirst = a.values;
        else {
          // A chain without a runnable step can still save a standalone analyst view.
          const tv = vfCh?.thesisVersionId ?? undefined;
          for (const [point, text] of Object.entries(a.values) as [V2.ViewFirstPoint, string][]) {
            await V2.recordViewFirst(sid, { point, text, chainId: a.chainId, thesisVersionId: tv });
            if (!canProceed()) return;
          }
        }
        put({ vf: null });
        if (vfCh) upCh(await cont(vfCh));
      } else {
        if (a.kind !== "start" && a.kind !== "rerun" && topicVerRef.current !== selVer) {
          shouldNav = true;
          return;
        }
        const src = a.kind === "start" ? a.plan : a.kind === "rerun" ? a.chain : null;
        const prior = a.kind === "rerun" ? wf.requests.get(a.chain.id) : undefined;
        const ev = a.kind === "files" ? "use_files" : a.kind === "gap" ? "use_run_with_gap" : null;
        const st = src?.steps;
        const tp = st ? st.map((s) => s.topicKey ?? "") : selTopics.map((t) => t.key);
        const topics = prior?.topics ?? [...new Set(tp.filter(Boolean))];
        const skills = [...new Set(st ? st.map((s) => s.skillId) : selSkills.map((s) => s.id))];
        const planTopicsKey = selectionKey(topics);
        const rerunning = a.kind === "rerun";
        const covenantRerun = rerunning && skills.includes("covenants");
        let targetTermsVersion = rerunning ? prior?.termsVersion : termsVersion;
        if (covenantRerun)
          targetTermsVersion =
            wf.termsVersion.trim() ||
            targetTermsVersion ||
            chainPrompt(cache, sid, a.chain.id, undefined, "terms-version");
        const { instrument, period, event, eventDate } = prior ?? {};
        const dimensions = {
          termsVersion: targetTermsVersion,
          instrument,
          period,
          event,
          eventDate,
        };
        const evidence = wf.ev;
        let evForTopic =
          evidence?.sessionId === sid &&
          evidence.topicsKey === planTopicsKey &&
          READINESS_DIMENSION_KEYS.every((key) => evidence.dimensions[key] === dimensions[key])
            ? evidence
            : null;
        if (rerunning && (!covenantRerun || !evForTopic)) {
          const needsEvidence =
            covenantRerun ||
            READINESS_DIMENSION_KEYS.some((key) => dimensions[key] !== undefined) ||
            prior?.readinessReceiptId ||
            prior?.readinessReceiptIds ||
            (await V2.listSkills({})).skills.some(
              (skill) => skill.requiresEvidenceCheck && skills.includes(skill.id),
            );
          if (!canProceed()) return;
          if (!needsEvidence) {
            evForTopic = null;
          } else if (!evForTopic) {
            evForTopic = await checkTopicEvidence(
              sid,
              topics.map((key) => ({ key })),
              session?.label === "private",
              dimensions,
              canProceed,
              loadCatalog,
              true,
            );
            if (!canProceed()) return;
            if (!evForTopic) {
              put({ err: NO_READINESS_ISSUERS });
              return;
            }
            if (planTopicsKey === selTopicsKey && topicVerRef.current === selVer)
              put({ ev: evForTopic });
          }
        }
        const receipts = evForTopic?.receipts;
        const b: V2.ChainReq =
          a.kind === "start" && activePlan?.reply === a.plan
            ? activePlan.request
            : {
                skills,
                topics,
                mode: src?.mode ?? wf.mode,
                ...dimensions,
                readinessReceiptId: receipts?.readinessReceiptId,
                readinessReceiptIds: receipts?.readinessReceiptIds,
                evidenceOutcome:
                  receipts?.readinessReceiptId || receipts?.readinessReceiptIds
                    ? undefined
                    : (ev ?? src?.evidenceOutcome ?? evForTopic?.reply.outcome),
              };
        if (a.kind === "start") {
          const tv = a.plan.thesisVersionId ?? undefined;
          const ap = accept || undefined;
          const res = await V2.startChain(sid, { ...b, thesisVersionId: tv, acceptPrivate: ap });
          if (!workflowCurrent()) return;
          if (res.status === 201) chainPrompt(cache, sid, res.body.id, stepPrompt ?? "");
          if (b.termsVersion) chainPrompt(cache, sid, res.body.id, b.termsVersion, "terms-version");
          put((w) => ({ ...w, requests: new Map(w.requests).set(res.body.id, b) }));
          upCh(res.body, true);
        } else {
          const plan = await V2.planChain(sid, b);
          if (!canProceed()) return;
          if (a.kind === "rerun" || topicVerRef.current === selVer) {
            put({
              plan: {
                topicsKey: a.kind === "rerun" ? null : planTopicsKey,
                skillsKey,
                rerunPrompt: a.kind === "rerun" ? stepPrompt : undefined,
                reply: plan,
                request: b,
              },
            });
          }
        }
      }
      shouldNav = true;
    } catch (e: unknown) {
      if (!workflowCurrent()) return;
      if (!isFailure(e)) {
        console.warn("IQ workflow request failed", e);
        put({ err: "The workflow request could not be completed." });
      } else {
        if (e.chain) upCh(e.chain as V2.ChainReply);
        const er = e.error;
        const chain =
          (e.chain as V2.ChainReply | undefined) ??
          vfCh ??
          (a.kind === "continue" ? a.chain : null);
        const decision = { viewFirst, viewFirstTarget, confirmStepIdx, accept, acknowledge };
        if (er === "private_figure_warning" && chain) {
          setInspector(undefined);
          const { matchedCount = 0, scanIncomplete = false } = e;
          put({ priv: null, warning: { chain, matchedCount, scanIncomplete, decision } });
        } else if (er === "label_would_rise" && priv) {
          put({
            priv: {
              action: priv.kind === "continue" && chain ? { ...priv, chain } : priv,
              decision,
            },
          });
        } else if (er === "view_first_required" && cid) {
          const missingPoints = (e.missingPoints ?? []) as V2.ViewFirstPoint[];
          const step = chain && V2.nextWorkflowStep(chain);
          put({
            vf: {
              chainId: cid,
              missingPoints,
              topicLabel: e.topicLabel ?? step?.topicLabel,
              ...(step
                ? { stepIdx: step.idx, rev: chain.rev, topicKey: e.topicKey ?? step.topicKey }
                : {}),
            },
          });
        } else if (
          er === "iq_unavailable" ||
          er === "stopped" ||
          er === "will_not_fit" ||
          isPageMissingFailure(e)
        ) {
          const fb = created ? sessionFromCreated(created) : undefined;
          shouldNav = await applySendFailure(e, tok, fb);
          return;
        } else if (er.startsWith("readiness_")) {
          put((w) => ({
            ...w,
            err: workflowRefusal(e),
            plan: null,
            priv: null,
            ev: er === "readiness_stale" ? null : w.ev,
          }));
        } else put({ err: e.message });
      }
      shouldNav = true;
    } finally {
      if (epochRef.current === tok) {
        inflightRef.current = null;
        put({ busy: false });
        if (shouldNav && created) {
          const cs = created;
          setJustCreatedId(cs.id);
          setSession((p) => p ?? sessionFromCreated(cs));
          navigate(`/iq/s/${encodeURIComponent(cs.id)}`);
        }
      }
    }
  }

  function changeMode(mode: V2.ChainMode) {
    setWf((w) => ({ ...w, mode }));
  }
  function handleWfAction(a: WorkflowAction) {
    if (a.kind === "warn_send") {
      const warning = wf.warning;
      if (pendingPrivate?.warn) void confirmPrivate();
      else if (warning)
        void runWfAct(
          { kind: "continue", chain: warning.chain },
          { ...warning.decision, acknowledge: true },
        );
    } else if (a.kind === "warn_cancel") {
      setPendingPrivate(null);
      setWf((w) => ({ ...w, warning: null }));
    } else if (a.kind === "mode") changeMode(a.mode);
    else if (!wf.busy && !sending && pendingPrivate === null) void runWfAct(a);
  }

  function handlePick(item: PickedTopic | PickedSkill, a: number, b: number) {
    if ("stage" in item) {
      setPickedSkills((prev) => (prev.some((x) => x.id === item.id) ? prev : [...prev, item]));
    } else {
      updatePickedTopics((prev) => (prev.some((x) => x.key === item.key) ? prev : [...prev, item]));
    }
    setComposerText((prev) => stripToken(prev, a, b));
    setCursorPos(a);
  }

  async function stopTurn() {
    if (!activeId || runningMessageId === null || stopping) return;
    const token = epochRef.current;
    const clear = () => {
      setStoppingMessageId((current) => (current === runningMessageId ? null : current));
    };
    setStoppingMessageId(runningMessageId);
    try {
      const res = await stopAnswer(activeId, runningMessageId);
      if (epochRef.current !== token) return;
      if (!res.stopped) {
        clear();
        setReloadReq((prev) => ({
          id: activeId,
          nonce: prev?.id === activeId ? prev.nonce + 1 : 0,
        }));
      }
    } catch (error: unknown) {
      if (epochRef.current !== token) return;
      clear();
      if (isFailure(error) && error.error === "iq_unavailable") {
        setIqOff({ reason: error.reason });
        return;
      }
      if (isFailure(error) && isPageMissingFailure(error)) {
        setNotFound(true);
        return;
      }
      console.warn("IQ stop failed", error);
      setNotice(
        isFailure(error)
          ? immediateNotice(error)
          : { kind: "message", text: "Could not stop the answer." },
      );
    }
  }

  async function handleContinue() {
    if (sendBlocked || !session || continuing || summarising || running || stopping) return;
    const token = epochRef.current;
    setContinuing(true);
    setNotice(null);
    try {
      const reply = await continueChat(session.id, session.rev);
      if (epochRef.current !== token) return;
      if ("id" in reply) {
        setContinueRefused(false);
        navigate(`/iq/s/${encodeURIComponent(reply.id)}`);
        return;
      }
      setSummarisingState(true);
      setSession((prev) => (prev ? { ...prev, rev: reply.rev } : prev));
    } catch (error: unknown) {
      if (epochRef.current !== token) return;
      await applySendFailure(error, token);
    } finally {
      if (epochRef.current === token) setContinuing(false);
    }
  }

  function handleFileUploaded(
    r: SessionReply["files"][number] & { rev: number; replaces?: number },
  ) {
    invalidateReadiness();
    setAttachmentRefresh(true);
    setSession((prev) => {
      if (!prev) return prev;
      const files = prev.files.map((row) =>
        row.id === r.replaces ? { ...row, state: "replaced" } : row,
      );
      if (!files.some((row) => row.id === r.id)) {
        files.push({ id: r.id, name: r.name, mark: r.mark, state: r.state });
      }
      const rev = Math.max(prev.rev, r.rev);
      return { ...prev, rev, label: r.mark === "private" ? "private" : prev.label, files };
    });
    handleReload();
  }

  function handleAttachError(failure: Failure): boolean {
    if (failure.error === "revision_conflict") {
      ensured.current = null;
      if (!session) return false;
    }
    const known = failure.error === "iq_unavailable" || failure.error === "revision_conflict";
    if (!known && !isPageMissingFailure(failure)) return false;
    void applySendFailure(failure, epochRef.current);
    return true;
  }

  function ensureProvisionalSession() {
    if (ensured.current) return ensured.current;
    const pending = createSession().catch((error: unknown) => {
      if (ensured.current === pending) ensured.current = null;
      throw error;
    });
    return (ensured.current = pending);
  }
  function handleWorkbenchError(error: unknown, token: number) {
    if (epochRef.current !== token) return;
    console.warn("IQ workbench action failed", error);
    const text =
      workspace || starter
        ? selectionMessage(error)
        : isFailure(error)
          ? error.message
          : "The request could not be completed.";
    setNotice({ kind: "message", text });
    handleReload();
  }
  async function runQueue(request: (sid: string) => Promise<QueueUpdate>) {
    if (!session || queueBusy) return false;
    const token = epochRef.current;
    setQueueBusy(true);
    try {
      const queued = await request(session.id);
      if (epochRef.current !== token || !queued) return false;
      // The cancel endpoint can acknowledge a write after access to the queue has ended.
      const queueState = isQueueCancellation(queued)
        ? { items: [], paused: false, pauseCause: null }
        : queued;
      setSession((prev) => prev && { ...prev, queued: queueState });
      handleReload();
      return true;
    } catch (error: unknown) {
      handleWorkbenchError(error, token);
      return false;
    } finally {
      if (epochRef.current === token) setQueueBusy(false);
    }
  }
  function queueMessage(text: string) {
    if (
      deskActionsBlockedRef.current ||
      sendBlocked ||
      selectionPending ||
      !text ||
      !running ||
      stopping ||
      pickedSkills.length
    )
      return;
    const token = epochRef.current;
    const topicVer = topicVerRef.current;
    void runQueue(async (sid) => {
      const topicIds = pickedTopicsRef.current.map((topic) => topic.key);
      const reply = await enqueueMessage(sid, {
        text,
        topicIds,
        ...turnBinding(selection ?? undefined, starter),
      });
      if ("outcome" in reply) {
        if (epochRef.current === token) applySelection(reply);
        return;
      }
      if (epochRef.current !== token) return;
      setStarter((current) => (current === starter ? undefined : current));
      const sameDraft = composerTextRef.current.trim() === text && topicVerRef.current === topicVer;
      if (sameDraft) {
        setComposerText("");
        updatePickedTopics((prev) => (prev.length ? [] : prev));
      }
      return reply.queue;
    });
  }
  function onCancel(id: number) {
    void runQueue((sid) => cancelQueued(sid, id));
  }
  function onEdit(id: number, text: string) {
    return runQueue(async (sid) => (await editQueued(sid, id, text)).queued);
  }
  function onResume() {
    if (deskActionsBlockedRef.current || sendBlocked) return;
    void runQueue(async (sid) => (await resumeQueue(sid)).queue);
  }
  function forkFrom(request: ForkRequest) {
    if (sendBlocked || !session || forkBusy.current) return;
    forkBusy.current = true;
    const epoch = epochRef.current;
    void forkSession(session.id, request)
      .then(({ targetSessionId }) => {
        if (epochRef.current === epoch) navigate(`/iq/s/${encodeURIComponent(targetSessionId)}`);
      })
      .catch((error: unknown) => {
        handleWorkbenchError(error, epoch);
      })
      .finally(() => {
        if (epochRef.current === epoch) forkBusy.current = false;
      });
  }
  function renameChat(id: string, title: string) {
    setSession((previous) =>
      previous?.id === id ? { ...previous, title, titleSource: "user" } : previous,
    );
  }
  if (notFound || resource.error) return <PageNotFound readOnly={readOnly} />;
  if (iqOff !== null) {
    const reasonSentence = iqOffReason(iqOff.reason);
    return (
      <div className="cs-ops-page mx-auto w-full max-w-4xl gap-6 p-6">
        <header className="cs-ops-header items-center">
          <h1 className="cs-heading font-display text-h1 text-[var(--cs-ink)]">IQ</h1>
        </header>
        <section
          role="alert"
          aria-label="IQ unavailable"
          className="cs-ops-card flex flex-col gap-2 shadow-none"
        >
          <p className="text-body font-semibold text-[var(--cs-ink)]">{IQ_OFF_TITLE}</p>
          {reasonSentence !== null && (
            <p className="text-small text-text-small-strong">{reasonSentence}</p>
          )}
        </section>
      </div>
    );
  }
  if ((selectionRef !== undefined && !workspace) || selection === null)
    return <SelectionUnavailable />;

  if (adminReadNeeded && sessionId) {
    return <AdminRead key={sessionId} sessionId={sessionId} readOnly={readOnly} />;
  }
  function selectInspector(tab: InspectorTab | null = null, trigger?: HTMLElement) {
    if (trigger || (tab !== null && !inspectorOpen)) workTrigger.current = trigger ?? null;
    if (tab !== null) setLastPane("work");
    setInspector({
      basis: autoTab,
      tab,
      attention,
      focus: Boolean(trigger || tab === null || tab === "sources" || workVisible),
    });
  }
  function selectMode(mode: Key) {
    const refreshNotes =
      !readOnly &&
      ((noteMode === "note" && mode !== "note") ||
        (mode === "published" && loadNotes && notesList?.available === true));
    if (refreshNotes && notesList?.available !== false) retryNotes();
    if (mode === "compare" && comparisonSessionId) retryComparisons();
    setNoteMode(mode);
    setVisitedModes((previous) => (previous.has(mode) ? previous : new Set([...previous, mode])));
  }
  function openBoundNote({ note, sessionId: boundId }: NoteOperationReceipt) {
    if (!boundId) return;
    setSelectedNoteId(note.id);
    selectMode("note");
    if (!notesOnly) {
      setReloadReq((previous) => ({ id: boundId, nonce: (previous?.nonce ?? 0) + 1 }));
    }
    const path = notesOnly ? "/iq" : `/iq/s/${encodeURIComponent(boundId)}`;
    navigate(`${path}?mode=note&noteId=${String(note.id)}`);
  }
  function selectEdition(id: number) {
    setPromotion(null);
    setSelectedNoteId(id);
    selectMode("note");
    const path = activeId ? `/iq/s/${encodeURIComponent(activeId)}` : "/iq";
    navigate(`${path}?mode=note&noteId=${String(id)}`);
  }
  function backToPublished() {
    selectMode("published");
    const path = activeId ? `/iq/s/${encodeURIComponent(activeId)}` : "/iq";
    navigate(`${path}?mode=published`);
  }
  function backToSession(boundSessionId: string, targetNoteId: number) {
    returnFocusSession.current = boundSessionId;
    setSelectedNoteId(targetNoteId);
    selectMode("ask");
    navigate(`/iq/s/${encodeURIComponent(boundSessionId)}?mode=ask&noteId=${String(targetNoteId)}`);
  }
  const hasKeepDestination = noteId === null || note !== undefined;
  const canKeep = !basisLocked && noteWritesEnabled && session !== null && hasKeepDestination;
  const keepTarget =
    note?.status === "draft" ? { id: note.id, rev: Math.max(note.rev, keptRevision) } : undefined;
  function keepComparison(result: V2.TypedComparisonItem, sid = comparisonSessionId) {
    if (!canKeep || basisLockRef.current || !sid || sid !== activeSessionRef.current) return;
    const denied = resultsRef.current.get(sid);
    if (
      denied?.withheldIds.has(result.resultId) ||
      (result.messageId !== null && denied?.withheldMessageIds.has(result.messageId))
    )
      return;
    return keepAnswer(
      {
        sourceSessionId: sid,
        sourceMessageId: result.messageId,
        sourceResultId: result.resultId,
        sourceResultVersion: result.resultVersion,
      },
      noteWritesEnabled,
      keepTarget,
    );
  }
  async function keepMessage(messageId: number) {
    if (!canKeep || basisLockRef.current) return;
    const sid = session.id;
    const message = session.messages.find(
      (entry) => !isRefusedTurn(entry) && entry.id === messageId,
    );
    if (!message || isRefusedTurn(message) || withheldMessageIds.has(messageId)) return;
    const comparison = comparisonResults?.find((item) => item.messageId === messageId);
    if (comparison) {
      await keepComparison(comparison, sid);
      return;
    }
    const transcriptResult = comparisonMessageResult(message);
    if (transcriptResult) {
      const epoch = revocationEpoch.current;
      try {
        const detail = await V2.getSessionResult(sid, transcriptResult.resultId);
        if (
          epoch === revocationEpoch.current &&
          activeSessionRef.current === sid &&
          displayedNote.current?.id === note?.id &&
          displayedNote.current?.rev === note?.rev &&
          detail.resultId === transcriptResult.resultId &&
          detail.messageId === messageId &&
          V2.isCompletedComparison(detail)
        ) {
          await keepComparison(detail, sid);
        }
      } catch (error) {
        if (isFailure(error) && error.status === 404) {
          invalidateRevocation({
            sources: [comparisonSource(sid, transcriptResult.resultId, messageId)],
            sticky: true,
          });
        } else {
          console.warn("Could not confirm the comparison for Keep.");
        }
      }
      return;
    }
    if (message.body.trim()) {
      await keepAnswer(
        { sourceSessionId: sid, sourceMessageId: message.id, text: message.body },
        noteWritesEnabled,
        keepTarget,
      );
    }
  }

  function adoptNoteRevision(successor: Awaited<ReturnType<typeof notesApi.createDraft>>) {
    if (
      successor.supersedes_id === null ||
      revokedNotes.current.has(successor.supersedes_id) ||
      revokedNotes.current.has(successor.id)
    )
      return;
    revisedFrom.current.set(successor.id, successor.supersedes_id);
    noteSources.current.set(successor.id, keptSources(successor));
    if (hasDeniedNoteSource(successor, resultsRef.current, deniedComparisons.current)) {
      invalidateRevocation({ noteIds: [successor.id], sticky: true });
      return;
    }
    // Discard list snapshots taken before the new edition existed.
    revocationEpoch.current += 1;
    selectEdition(successor.id);
    if (reviewedEdition === successor.supersedes_id) setReviewedEdition(successor.id);
    setUpdatedNote(successor);
    setNotesList((list) => ({
      available: true,
      notes: [successor, ...(list?.notes ?? []).filter((item) => item.id !== successor.id)],
    }));
    if (loadNotes) retryNotes();
  }
  function focusSources() {
    if (noteMode !== "ask" && !split) selectMode("ask");
    selectInspector("sources", activeTrigger());
  }
  const canPromote =
    !readOnly && noteId !== null && !noteUnavailable && (!workspace || noteWritesEnabled);
  function promoteToNote(text: string) {
    if (!canPromote || !session) return;
    setPromotion({ text, label: session.label });
    selectMode("note");
  }
  function assessImpact() {
    if (note && reviewToken) {
      setReviewedEdition(note.id);
      return;
    }
    if (!noteStaleness) return;
    setComposerText((text) =>
      [text, `Assess how this update affects the note’s conclusions: ${noteStaleness.summary}`]
        .filter(Boolean)
        .join("\n\n"),
    );
    selectMode("ask");
  }
  function focusQuestion() {
    document.querySelector<HTMLTextAreaElement>('section[aria-label="Composer"] textarea')?.focus();
  }

  async function setStartingPoint(item?: StarterItem) {
    if (inflightRef.current || queueBusy) return;
    const token = epochRef.current;
    inflightRef.current = "send";
    setSending(true);
    try {
      const sessionId = activeId ?? (await ensureProvisionalSession()).id;
      if (token !== epochRef.current) return;
      const reply = item
        ? await V2.activateStarter({ sessionId, starterHandle: item.starterHandle })
        : await V2.discardStarter({ sessionId });
      if (token !== epochRef.current) return;
      setStarter("starterHandle" in reply ? reply.starterHandle : undefined);
      if (item) setComposerText(item.text);
      setNotice(null);
    } catch (failure) {
      if (token === epochRef.current)
        setNotice({ kind: "message", text: selectionMessage(failure) });
    } finally {
      if (token === epochRef.current) {
        inflightRef.current = null;
        setSending(false);
      }
    }
  }

  function selectLegacyStarter(prompt: string, topic?: PickedTopic) {
    setComposerText(prompt);
    setCursorPos(prompt.length);
    if (topic) updatePickedTopics((prev) => [...prev.filter((p) => p.key !== topic.key), topic]);
  }

  function submit(text: string) {
    const [skill] = pickedSkills;
    const single = pickedSkills.length === 1;
    const topicIds = pickedTopics.map(({ key }) => key);
    if (!cosEnabled || !skill || (single && topicIds.length <= 1 && isDirect(skill))) {
      void sendTurn(text, { topicIds, skillIds: cosEnabled && skill ? [skill.id] : [] });
      return;
    }
    selectInspector("activity");
    void runWfAct({ kind: single && skill.mode === "draft_run" ? "draft" : "plan" });
  }
  function closeNavigation() {
    if (workspace) returnNavigationFocus.current = true;
    setSidebar(false);
  }
  function paneToggle(label: "Chats" | "Inspector") {
    const chats = label === "Chats";
    return (
      <button
        type="button"
        ref={chats ? navigationTrigger : inspectorTrigger}
        className={
          workspace && chats
            ? "inline-flex min-h-9 items-center gap-1.5 rounded-md border border-border-control bg-surface-card px-2.5 text-small font-medium whitespace-nowrap text-text-small-strong hover:bg-surface-subtle focus-visible:outline-2 focus-visible:outline-focus motion-safe:transition-colors"
            : PANE_CONTROL
        }
        aria-controls={chats ? sidebarId : inspectorId}
        aria-expanded={chats ? sidebarOpen : tab !== null}
        onClick={(event) => {
          if (chats) {
            setLastPane("nav");
            setSidebar(!sidebarOpen);
          } else
            selectInspector(tab === null ? (autoTab ?? "activity") : null, event.currentTarget);
        }}
      >
        {workspace && chats ? (
          <>
            <LayoutLeft aria-hidden="true" className="size-4" />
            Research navigation
          </>
        ) : (
          label
        )}
      </button>
    );
  }
  const workControls = (
    <div
      role="group"
      aria-label="Work area objects"
      className="ml-auto flex min-w-0 flex-wrap gap-1"
    >
      {WORK_OBJECTS.map(([object, label, accent]) => (
        <button
          key={object}
          type="button"
          className={`${PANE_CONTROL} min-h-9 ${accent}`}
          aria-controls={inspectorId}
          aria-pressed={workVisible && tab === object}
          onClick={(event) => {
            const trigger = event.currentTarget;
            const inside = trigger.closest("[data-iq-work]");
            if (!inside && workVisible && tab === object) selectInspector();
            else selectInspector(object, inside ? undefined : trigger);
          }}
        >
          {label}
        </button>
      ))}
    </div>
  );
  const dataSourcesToggle = (
    <Button
      size="sm"
      color="secondary"
      aria-expanded={dataSourcesOpen}
      onPress={() => {
        setDataSourcesOpen((open) => !open);
      }}
    >
      Data sources
    </Button>
  );
  const appsToggle = (
    <Button
      size="sm"
      color="secondary"
      aria-expanded={appsOpen}
      onPress={() => {
        setAppsOpen((open) => !open);
      }}
    >
      Apps
    </Button>
  );
  const header = (
    <div className="shrink-0 border-b border-border-subtle">
      <header
        className={`flex min-w-0 flex-wrap items-start gap-2 px-4 py-2 ${
          wideRail
            ? "min-[1280px]:max-[1399px]:items-center min-[1280px]:max-[1399px]:gap-x-1.5 min-[1280px]:max-[1399px]:px-2.5"
            : ""
        }`}
      >
        {(!workspace || !wideRail) && paneToggle("Chats")}
        <h1 className="cs-heading flex min-h-8 items-center font-display text-h4 text-[var(--cs-ink)]">
          IQ
        </h1>
        {session && (
          <div className="flex min-h-8 min-w-0 flex-[1_1_auto] flex-wrap items-center gap-2 min-[1280px]:max-[1399px]:flex-[1_1_12rem] min-[1280px]:max-[1399px]:gap-1">
            {session.title &&
              (sessionWithheld ? (
                <span className="min-w-0 text-small wrap-anywhere">{session.title}</span>
              ) : (
                <SessionTitle id={session.id} title={session.title} onRename={renameChat} />
              ))}
            {(!sessionWithheld || session.label === "private") && (
              <Badge size="sm" color={session.label === "private" ? "warning" : "gray"}>
                {session.label === "private" ? "Private" : "Public"}
              </Badge>
            )}
            {!(workspace && session.budget.state === "OK" && lastTurnRefused) && (
              <BudgetMeter budget={session.budget} showLabel={Boolean(workspace)} />
            )}
          </div>
        )}
        {workspace ? workControls : paneToggle("Inspector")}
        {dataSourcesToggle}
        {appsToggle}
      </header>
      {dataSourcesOpen && <DataSourcePicker viewerId={viewerId} />}
      {appsOpen && <AppComposerPanel viewerId={viewerId} />}
    </div>
  );
  const transcript = (
    <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-5 px-5 py-6">
      {effectiveOpening !== null && (
        <div role="status" className="cs-ops-card flex flex-col gap-1 shadow-none">
          <p className="text-small text-text-small-strong">
            {effectiveOpening === "summary" ? OPENING_SUMMARY_NOTICE : OPENING_EMPTY_NOTICE}
          </p>
        </div>
      )}
      {sessionPending ? (
        <div role="status" aria-label="Loading chat">
          <Skeleton lines={3} />
        </div>
      ) : !session && prefill ? null : !session ? (
        <TabLoadBoundary
          onRetry={() => {
            AskModeChunk.reset();
          }}
        >
          <Suspense fallback={<Skeleton lines={3} />}>
            <AskModeChunk.Loaded
              loadStarters={Boolean(workspace)}
              onSelectStarter={(item) => void setStartingPoint(item)}
              onSelectLegacyStarter={workspace ? undefined : selectLegacyStarter}
              onAsk={workspace ? focusQuestion : undefined}
              onNote={
                workspace
                  ? () => {
                      if (noteWritesEnabled) void welcomeNote.start();
                      else selectMode("note");
                    }
                  : undefined
              }
            />
            {welcomeNote.state === "pending" && <p role="status">Starting note…</p>}
            {(welcomeNote.state === "failed" || welcomeNote.state === "rejected") && (
              <p role="alert">
                Couldn’t {welcomeNote.state === "failed" ? "confirm" : "start"} the draft.{" "}
                <SelectionButton
                  disabled={!noteWritesEnabled}
                  onClick={() => void welcomeNote.start()}
                >
                  Retry starting note
                </SelectionButton>
              </p>
            )}
          </Suspense>
        </TabLoadBoundary>
      ) : (
        <MessageList
          viewMode="owner"
          messages={renderedMessages}
          assistantLabel={workspace ? "IQ" : undefined}
          busy={running || stopping || continuing || summarising || wf.busy}
          toolEventsByMessageId={toolEventsByMessageId}
          evidenceBreakdowns={evidenceBreakdowns}
          provenanceByMessage={provenanceByMessage}
          hasUncheckedProseByMessage={hasUncheckedProseByMessage}
          needsReview={needsReviewMessages}
          withheldMessageIds={withheldMessageIds}
          grillAnswers={grillAnswers}
          issuerNames={issuerNames}
          capabilities={session.capabilities}
          onNavigate={navigate}
          onFork={forkFrom}
          onPillClick={focusSources}
          onKeepToNote={
            canKeep
              ? (messageId) => {
                  void keepMessage(messageId);
                }
              : undefined
          }
          onPromoteToNote={
            canPromote && !noteWritesEnabled
              ? (_id, text) => {
                  promoteToNote(text);
                }
              : undefined
          }
          onRetry={
            sendBlocked
              ? undefined
              : (prompt, meta) => {
                  void sendTurn(prompt, meta ?? {}, { clearComposer: false, freshOperation: true });
                }
          }
        />
      )}
      {pendingReview.map((r) => (
        <div
          key={r.resultId}
          className="flex flex-wrap items-center gap-2 rounded-lg border border-border-subtle bg-surface-subtle px-3 py-2 text-small text-text-small-strong"
        >
          <Badge size="sm" color="warning">
            {r.kind === "comparison" ? "Joint analysis" : "Pending result"} — Needs review
          </Badge>
          <span>A source behind this chat’s joint analysis changed.</span>
        </div>
      ))}
      {Object.values(sessionResults.byId).some((r) => !r.available && r.messageId === null) && (
        <p>{UNAVAILABLE}</p>
      )}
      {summarising && (
        <div role="status" className="cs-ops-card flex flex-col gap-1 shadow-none">
          <p className="text-body font-medium text-[var(--cs-ink)]">{SUMMARISING_NOTICE}</p>
        </div>
      )}
      {notice !== null && <RefusalBanner notice={notice} />}
    </div>
  );
  function renderWorkflow() {
    return (
      <WorkflowCards
        busy={sendBlocked || sending || wf.busy}
        locked={locked || attachment !== null || sessionPending || !workflowReady}
        deskActionsBlocked={deskActionsBlocked}
        evidence={wf.ev?.reply}
        evidenceScope={
          wf.ev ? { issuer: wf.ev.issuerName, period: wf.ev.dimensions.period } : undefined
        }
        plan={activePlan?.reply}
        chains={chains}
        runDrafts={runDrafts}
        topicNames={topicNames}
        viewFirstTarget={wf.vf}
        privateWarning={workspace ? wf.warning : warning}
        workflowError={wf.err}
        ready={ready}
        onAction={handleWfAction}
      />
    );
  }
  const privateActions = (
    <div className="mx-auto w-full max-w-3xl px-5">
      {workspace && pendingPrivate?.warn && (
        <WorkflowCards
          busy={sendBlocked || sending}
          deskActionsBlocked={deskActionsBlocked}
          privateWarning={pendingPrivate.warn}
          onAction={handleWfAction}
        />
      )}
      {((pendingPrivate !== null && !pendingPrivate.warn) || wf.priv !== null) && (
        <PrivateCard
          busy={sending || wf.busy || (deskActionsBlocked && pendingPrivate === null)}
          onAcceptPrivate={() => {
            if (pendingPrivate !== null && !pendingPrivate.warn) void confirmPrivate();
            else if (wf.priv !== null)
              void runWfAct(wf.priv.action, { ...wf.priv.decision, accept: true });
          }}
          onStartSeparate={startSeparateChat}
        />
      )}
      {canContinue && (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            color="secondary"
            isDisabled={sendBlocked || continuing || summarising || running || stopping}
            onPress={() => {
              void handleContinue();
            }}
          >
            Continue in a new chat
          </Button>
        </div>
      )}
    </div>
  );
  const attachProps = {
    sessionId: session?.id,
    rev: session?.rev,
    droppedFile: typeof attachment === "boolean" ? null : attachment,
    onEnsureSession: ensureProvisionalSession,
    onAttached: (id: string) => {
      invalidateReadiness();
      setAttachmentRefresh(true);
      setReloadReq((prev) => ({ id, nonce: (prev?.nonce ?? 0) + 1 }));
      if (id !== session?.id) {
        setJustCreatedId(id);
        navigate(`/iq/s/${encodeURIComponent(id)}`);
      }
      if (wideRail) selectInspector("context");
    },
    onClose: () => {
      ensured.current = null;
      setAttachment(null);
    },
    onNavigate: startSeparateChat,
    onSessionError: handleAttachError,
  };
  const composerDisabled = locked || sending;
  const attachBlocked = (!session && wf.busy) || sessionPending;
  const queue = session?.queued;
  const queueInTasks = workspace && workVisible && tab === "activity";
  const resumeBlocked = deskActionsBlocked && queue?.paused;
  const queuePausedNotice = resumeBlocked && (
    <div className="flex flex-wrap items-center gap-2">
      <p role="status" className="text-small text-text-small-strong">
        Queue paused. Turn Credit OS on to resume.
      </p>
      <Button size="sm" color="secondary" isDisabled>
        Resume queue
      </Button>
    </div>
  );
  const queueProps = queue
    ? {
        queue: resumeBlocked ? { ...queue, paused: false } : queue,
        disabled: queueBusy || sendBlocked,
        onCancel,
        onEdit,
        onResume,
        editor: workspace
          ? {
              drafts: queueDrafts,
              onDraftChange: (id: number, text: string | null) => {
                setQueueDrafts((current) => {
                  const next = new Map(current);
                  if (text === null) next.delete(id);
                  else next.set(id, text);
                  return next;
                });
              },
            }
          : undefined,
      }
    : undefined;
  const canQueue = session?.capabilities?.queue && !customSearch;
  const needsPicker = selection?.outcome === "needsIndependentSelection";
  const dock = (
    <section
      aria-label="Composer"
      className="relative mx-auto grid w-full max-w-3xl shrink-0 gap-1 px-4 pt-2 pb-3"
    >
      <div className="grid gap-2">
        {running && session?.capabilities?.queue && customSearch && (
          <p role="status" className="text-small text-text-small-strong">
            Custom search settings can’t be queued. Send after the current turn finishes.
          </p>
        )}
        {resolution.error && <p role="alert">{LIBRARY_UNAVAILABLE}</p>}
        {handoff &&
          (handoff.savedRevision ? (
            <SelectionButton
              disabled={selectionBusy || !selectionWritesEnabled}
              onClick={() => {
                void actOnSelection(() =>
                  createFromSavedView(handoff.request, handoff.savedRevision),
                );
              }}
            >
              Create selection
            </SelectionButton>
          ) : (
            <p role="status">{SAVE_VIEW_FIRST}</p>
          ))}
        {actionState?.error && (
          <div role="alert">
            {actionState.error}
            {selection && (
              <SelectionButton onClick={reloadSelection}>Reload selection</SelectionButton>
            )}
          </div>
        )}
        {selection && (
          <section aria-label="Selection context" className="grid gap-1 text-small wrap-anywhere">
            {selection.outcome !== "needsIndependentSelection" && (
              <>
                <ul className="flex flex-wrap gap-x-3" aria-label="Pinned members">
                  {selection.summary.members.map(({ issuerId, displayName, instrumentIds }) => (
                    <li key={issuerId}>{[displayName, ...instrumentIds].join(" · ")}</li>
                  ))}
                </ul>
                <p>{selectionDetails(selection.summary)}</p>
              </>
            )}
            {(selection.outcome === "changed" || selection.canReturn !== false) && (
              <fieldset disabled={selectionBusy} className="flex flex-wrap gap-2">
                {selection.outcome === "changed" && (
                  <>
                    <span role="status" className="self-center">
                      This changed elsewhere.
                    </span>
                    <SelectionButton
                      aria-pressed={selection === usePinned}
                      onClick={() => {
                        setUsePinned(selection);
                      }}
                    >
                      Use pinned
                    </SelectionButton>
                    <SelectionButton
                      disabled={!selectionWritesEnabled || !selection.refreshOperationId}
                      onClick={() => {
                        void actOnSelection(() => refreshChangedSelection(selection));
                      }}
                    >
                      Refresh
                    </SelectionButton>
                  </>
                )}
                {selection.canReturn !== false && (
                  <SelectionButton onClick={() => void returnSelection(selection.selectionRef)}>
                    <ArrowLeft aria-hidden="true" className="size-4" />
                    Return
                  </SelectionButton>
                )}
              </fieldset>
            )}
          </section>
        )}
        {starter && (
          <Button
            size="sm"
            color="tertiary"
            isDisabled={sending}
            onPress={() => {
              void setStartingPoint();
            }}
          >
            Discard starting point
          </Button>
        )}
        {needsPicker && !resolution.error && (
          <p className="text-small text-text-small-strong">
            Returned from a linked view. Choose the issuers to work with in IQ.
          </p>
        )}
        {(needsPicker || resolution.error) && (
          <Button
            size="sm"
            color="secondary"
            onPress={resolution.error ? resolution.retry : setPickerOpen.bind(null, true)}
          >
            {resolution.error ? "Retry" : "Choose an independent selection"}
          </Button>
        )}
        <Composer
          workspace={workspace}
          running={running}
          stopping={stopping}
          disabled={composerDisabled}
          sendDisabled={
            sendBlocked ||
            selectionPending ||
            queueBusy ||
            wf.busy ||
            attachment !== null ||
            sessionPending ||
            historyChoice ||
            sourceRefusal !== null
          }
          value={composerText}
          onChange={(value) => {
            setComposerText(value);
            setSourceRefusal(null);
          }}
          menuOpen={attachment === null && menuState.open}
          menuListId={menuListId}
          activeOptionId={menuState.activeOptionId}
          onMenuAction={(action) => !attachment && (menuActionRef.current?.(action) ?? false)}
          onSend={submit}
          onStop={
            runningMessageId !== null
              ? () => {
                  void stopTurn();
                }
              : undefined
          }
          onCursorChange={setCursorPos}
          pickedSkillCount={pickedSkills.length}
          mode={tab === "activity" && ready ? undefined : wf.mode}
          onModeChange={changeMode}
          cosEnabled={cosEnabled}
          onCosToggle={changeCreditOs}
          webEnabled={webEnabled}
          onWebToggle={(enabled) => {
            setWebChoice(enabled);
            setSourceRefusal(null);
          }}
          sourceNotice={
            <>
              {retainedScope && (
                <p role="status" className={HISTORY_PILL}>
                  <ClockRewind aria-hidden="true" className="size-4 shrink-0" />
                  Retained desk history in scope — not a clean chat
                </p>
              )}
              {!retainedScope &&
                !cosEnabled &&
                !historyChoice &&
                !hasDeskHistory &&
                cleanChatId !== null &&
                cleanChatId === activeId && (
                  <p role="status" className={HISTORY_PILL}>
                    Clean chat — prior history excluded
                  </p>
                )}
              {!queueInTasks && queuePausedNotice}
              {!cosEnabled && historyChoice && (
                <div className="grid gap-2 rounded-lg bg-surface-subtle p-2 text-small">
                  <p role="status">{CLEAN_MODE_CHOICE}</p>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      isDisabled={composerDisabled || sendBlocked || wf.busy}
                      onPress={() => void startCleanChat()}
                    >
                      Start clean
                    </Button>
                    <Button
                      size="sm"
                      color="secondary"
                      isDisabled={composerDisabled || sendBlocked}
                      onPress={() => {
                        setKeepHistory(true);
                        setHistoryChoice(false);
                        focusQuestion();
                      }}
                    >
                      Keep history
                    </Button>
                  </div>
                </div>
              )}
              {sourceRefusal && (
                <div className="grid gap-2 rounded-lg bg-surface-subtle p-2 text-small">
                  <p role="alert">{sourceRefusal.text}</p>
                  <div className="flex flex-wrap gap-2 empty:hidden">
                    {cosEnabled && sourceRefusal.retry && (
                      <Button
                        size="sm"
                        color="secondary"
                        isDisabled={composerDisabled || sendBlocked || wf.busy || !!attachment}
                        onPress={() => {
                          const turn = sourceRefusal.retry;
                          if (!turn) return;
                          setWebChoice(false);
                          void sendTurn(turn.text, turn.picks, {
                            clearComposer: turn.clearComposer,
                            internalOnly: true,
                          });
                        }}
                      >
                        Send using Credit OS only
                      </Button>
                    )}
                    {sourceRefusal.candidates?.map(({ issuerKey, name }) => (
                      <Button
                        key={issuerKey}
                        size="sm"
                        color="secondary"
                        isDisabled={composerDisabled}
                        onPress={() => {
                          const publicKey = readinessCatalog.current?.issuers.find(
                            ({ key }) => key === issuerKey,
                          )?.publicKey;
                          updatePickedTopics(() => [{ key: issuerKey, name, publicKey }]);
                          focusQuestion();
                        }}
                      >
                        {name}
                      </Button>
                    ))}
                  </div>
                </div>
              )}
            </>
          }
          webLocked={webLocked || !webAvailable}
          webLockReason={confirmedWebLock ? webLockReason : composerWebReason}
          queuedCount={queue?.items.length ?? 0}
          onOpenAttach={() => {
            if (!attachBlocked) setAttachment((file) => file ?? true);
          }}
          onDropFile={(file) => {
            if (!attachBlocked) setAttachment(file);
          }}
          attachment={attachment ? attachProps : undefined}
          onQueue={canQueue && !sendBlocked && !selectionPending ? queueMessage : undefined}
          queueTray={queueInTasks ? undefined : queueProps}
        />
        <CommandMenus
          key={entitlementEpoch}
          listId={menuListId}
          text={composerText}
          cursorPos={cursorPos}
          pickedTopics={pickedTopics}
          pickedSkills={pickedSkills}
          disabled={
            !!attachment ||
            !workflowReady ||
            stopping ||
            composerDisabled ||
            (running && !canQueue) ||
            (Boolean(prefill) && cursorPos === undefined)
          }
          actionRef={menuActionRef}
          onMenuStateChange={setMenuState}
          onPick={handlePick}
          onRemove={(kind, k) => {
            if (kind === "skill") {
              setSourceRefusal(null);
              setPickedSkills((p) => p.filter((x) => x.id !== k));
            } else {
              updatePickedTopics((prev) =>
                prev.some((x) => x.key === k) ? prev.filter((x) => x.key !== k) : prev,
              );
            }
          }}
          onSessionError={handleAttachError}
        />
      </div>
    </section>
  );
  const files = (
    <>
      {session && session.files.length > 0 && attachment === null && (
        <AttachFile
          key={session.id}
          sessionId={session.id}
          rev={session.rev}
          files={session.files}
          disabled={locked}
          onUploaded={handleFileUploaded}
          onSessionError={handleAttachError}
          onNavigate={navigate}
        />
      )}
      {session && session.adminReads.length > 0 && (
        <section aria-labelledby="iq-admin-reads-title" className="cs-ops-card flex flex-col gap-3">
          <h2 id="iq-admin-reads-title" className="text-h4 font-semibold text-[var(--cs-ink)]">
            Admin reads
          </h2>
          <ul className="flex flex-col gap-2">
            {session.adminReads.map((entry, idx) => (
              <li
                key={`${entry.name}-${entry.at}-${String(idx)}`}
                className="flex flex-wrap items-baseline justify-between gap-4 text-small"
              >
                <span className="font-medium text-[var(--cs-ink)]">{entry.name}</span>
                <span className="text-text-small-strong">{entry.reason}</span>
                <time dateTime={entry.at} className="text-xs text-text-small-strong">
                  {entry.at}
                </time>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
  const noteStatus =
    noteId === null
      ? "No note selected."
      : noteUnavailable
        ? "This note is unavailable."
        : "Loading note…";
  const notePreview = note ? (
    <article>
      <h3 className="font-semibold">{note.title}</h3>
      <p className="whitespace-pre-wrap">{note.text}</p>
    </article>
  ) : (
    <p>{noteResource.error ? "Could not load note." : noteStatus}</p>
  );
  const railLayout = split || workspace ? "" : "min-[1280px]:static";
  const workflowEvidence = wf.ev?.reply;
  const Frame = workspace ? IqWorkspacePreview : "div";
  const ask = (
    <Frame className="relative flex min-w-0 flex-1">
      <div
        data-iq-nav=""
        ref={navigationRail}
        role="presentation"
        className={`absolute inset-y-0 start-0 z-20 bg-surface-card [&>nav]:h-full ${railLayout}`}
        data-compact={compactNav || undefined}
        hidden={!sidebarOpen && !compactNav}
        inert={inspectorDrawerOpen}
        onKeyDown={(event) => {
          if (workspace && sidebarOpen && event.key === "Escape" && !event.defaultPrevented)
            closeNavigation();
        }}
      >
        <SessionSidebar
          id={sidebarId}
          open={sidebarOpen}
          workspace={Boolean(workspace)}
          compact={compactNav}
          onSearch={searchResearch}
          workspaceSearchRef={workspace ? researchSearch : undefined}
          activeId={activeId}
          session={session}
          withheldSessionIds={withheldSessionIds}
          entitlementKey={entitlementEpoch * 2 + Number(sessionWithheld)}
          notes={sidebarNotes}
          activeNoteId={note?.id ?? noteId}
          onSelectNote={(id) => {
            if (id !== noteId) setPromotion(null);
            setSelectedNoteId(id);
            if (workspace) selectInspector("context", activeTrigger());
            else selectMode("note");
          }}
          onRenamed={renameChat}
          onNavigate={(path) => {
            if (workspace && !wideCanvas) closeNavigation();
            if (path === "/iq") {
              setQueryNoteId(null);
              setSelectedNoteId(null);
              setUpdatedNote(undefined);
              setPromotion(null);
              selectMode("ask");
            }
            navigate(path);
          }}
          onClose={closeNavigation}
        />
      </div>
      <div
        className="flex min-w-0 flex-1 flex-col bg-[var(--cs-surface)]"
        inert={inspectorDrawerOpen || Boolean(workspace && !wideRail && sidebarOpen)}
      >
        {header}
        <div
          ref={transcriptRef}
          className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4"
          onScroll={({ currentTarget: el }) => {
            const previous = lastScroll.current;
            if (!previous || !transcriptVisible) return;
            // Native scroll anchoring can move scrollTop when Grill details are inserted.
            previous.bottom = el.scrollHeight - el.clientHeight;
            previous.awayFromBottom = el.scrollTop < previous.bottom - TRANSCRIPT_BOTTOM_TOLERANCE;
          }}
        >
          {transcript}
          {privateActions}
        </div>
        {(!sessionPending || sessionId === justCreatedId) && dock}
        {workspace && pickerOpen && selection?.outcome === "needsIndependentSelection" && (
          <BlankPicker
            selection={selection}
            writesEnabled={selectionWritesEnabled}
            onClose={setPickerOpen.bind(null, false)}
            onPick={applySelection}
            onReturn={() => void returnSelection(selection.selectionRef)}
            returning={selectionBusy}
          />
        )}
      </div>
      {inspectorDrawerOpen && (
        <div
          aria-hidden="true"
          data-iq-scrim=""
          className="absolute inset-0 z-20 bg-overlay/40 backdrop-blur-[1px]"
          onClick={() => {
            selectInspector();
          }}
        />
      )}
      <div
        data-iq-work={workspace ? "" : undefined}
        ref={inspectorFrame}
        role={workspace ? "region" : "presentation"}
        aria-label={workspace ? "Work area" : undefined}
        hidden={!inspectorOpen}
        className={`absolute inset-y-0 end-0 z-20 w-[min(340px,calc(100%_-_2rem))] min-w-0 shrink-0
          bg-surface-card shadow-xl min-[1280px]:static min-[1280px]:w-[min(340px,36%)]
          min-[1280px]:shadow-none [&>aside]:w-full
          ${workspace ? "self-stretch overflow-x-hidden overflow-y-auto border-l border-border-subtle" : "[&>aside]:h-full"}`}
        onKeyDown={(event) => {
          if (event.key !== "Escape" || event.defaultPrevented) return;
          event.stopPropagation();
          selectInspector();
        }}
      >
        {workspace && (
          <header className="flex flex-wrap items-center justify-between gap-2 p-3 pb-0">
            <h2 tabIndex={-1} className="font-display text-h4">
              {WORK_OBJECTS.find(([object]) => tab === object)?.[1]}
            </h2>
            <button
              type="button"
              aria-label="Close panel"
              className={`${PANE_CONTROL} gap-1.5`}
              onClick={() => {
                selectInspector();
              }}
            >
              <XClose aria-hidden="true" className="size-4" />
              Close
            </button>
            {!wideRail && workControls}
          </header>
        )}
        <InspectorPane
          id={inspectorId}
          preview={Boolean(workspace)}
          tab={tab}
          setTab={selectInspector}
          session={
            session && (session.adminReads.length || withheldMessageIds.size)
              ? {
                  ...session,
                  adminReads: [],
                  messages: session.messages.filter(({ id }) => !withheldMessageIds.has(id)),
                }
              : session
          }
          onActivity={setActivity}
          workflow={
            <>
              {workspace && running && <p role="status">IQ is working on this question.</p>}
              {workspace && queueProps && (
                <>
                  {queuePausedNotice}
                  <QueueTray {...queueProps} />
                </>
              )}
              {((ready && pickedSkills.some(({ id }) => id === "covenants")) ||
                chains.some(
                  (chain) =>
                    chain.thesisDrift?.stale && chain.steps.some((s) => s.skillId === "covenants"),
                )) && (
                <label className="mb-3 grid gap-1 text-small text-text-small-strong">
                  Terms version
                  <input
                    className="min-w-0 rounded-lg border border-border-control bg-surface-card px-2 py-1"
                    value={wf.termsVersion}
                    disabled={sendBlocked || sending || wf.busy || deskActionsBlocked}
                    onChange={(event) => {
                      const termsVersion = event.currentTarget.value;
                      setWf((w) => ({ ...w, termsVersion, ev: null, plan: null }));
                    }}
                  />
                </label>
              )}
              {renderWorkflow()}
              {workflowEvidence?.dimensions && (
                <EvidenceBreakdownCard
                  breakdown={{
                    dimensions: workflowEvidence.dimensions,
                    gaps: workflowEvidence.gaps,
                  }}
                />
              )}
            </>
          }
          files={
            <>
              {workspace && notePreview}
              {files}
            </>
          }
          onNavigate={navigate}
          onClose={selectInspector}
          returnFocusRef={wideRail ? inspectorTrigger : undefined}
        />
      </div>
      {session && (
        <SessionPoller
          key={session.id}
          session={session}
          pollSeq={pollCheckpoint?.id === session.id ? pollCheckpoint.seq : 0}
          retryReload={syncedValue?.id === session.id && !syncedValue.ok}
          onToolEvents={(events) => {
            setLiveTools((previous) => [...previous, ...events]);
          }}
          onDelta={handleDelta}
          onNotice={handleNotice}
          onReload={handleReload}
          onRefused={handleRefused}
          onError={handleEventError}
          onTypedResult={handleTypedResult}
          onWithholding={handleWithholding}
        />
      )}
    </Frame>
  );
  return (
    <Tabs
      selectedKey={noteMode}
      onSelectionChange={selectMode}
      className="h-[calc(100dvh-var(--cs-topbar-h))] min-h-96 bg-surface-card"
    >
      {notesOnly && (
        <div className="shrink-0 border-b border-border-subtle">
          <header className="flex flex-wrap items-center gap-2 px-4 py-2">
            <h1 className="cs-heading font-display text-h4">IQ</h1>
            {dataSourcesToggle}
            {appsToggle}
          </header>
          {dataSourcesOpen && <DataSourcePicker viewerId={viewerId} />}
          {appsOpen && <AppComposerPanel viewerId={viewerId} />}
        </div>
      )}
      <TabList aria-label="Research Notes modes" className="shrink-0 overflow-x-auto px-4 pt-1">
        {!notesOnly && (
          <Tab id="ask" className="min-h-8 px-3">
            Ask
          </Tab>
        )}
        <Tab id="note" className="min-h-8 px-3">
          Note
        </Tab>
        {!notesOnly && (
          <Tab id="compare" className="min-h-8 px-3">
            Compare
          </Tab>
        )}
        {!notesOnly && workspace && (
          <Tab id="model" className="min-h-8 px-3">
            Model
          </Tab>
        )}
        <Tab id="published" className="min-h-8 px-3">
          Published
        </Tab>
      </TabList>
      {workspace && (
        <KeepNotices
          items={keepItems}
          enabled={noteWritesEnabled && !basisLocked}
          openNoteId={noteMode === "note" ? noteId : null}
        />
      )}
      <div
        className={
          split
            ? "grid min-h-0 flex-1 grid-cols-[minmax(0,55fr)_minmax(0,45fr)] grid-rows-1"
            : ASK_PANEL
        }
      >
        {!notesOnly && (
          <TabPanel
            id="ask"
            ref={askPanelRef}
            shouldForceMount={split || visitedModes.has("ask")}
            hidden={!split && noteMode !== "ask"}
            className={({ isInert }) => (isInert ? "hidden" : ASK_PANEL)}
            render={(props) =>
              split ? (
                <div
                  {...props}
                  inert={false}
                  data-inert={undefined}
                  className={`${ASK_PANEL} col-start-2 row-start-1 border-s border-border-hairline`}
                  role="region"
                  aria-labelledby={undefined}
                  aria-label="Ask alongside note"
                />
              ) : (
                <div {...props} tabIndex={props.tabIndex ?? -1} />
              )
            }
          >
            {ask}
          </TabPanel>
        )}
        {NOTE_MODES.filter(([id]) => !notesOnly || id !== "compare").map(([id, label, chunk]) => (
          <TabPanel
            key={id}
            id={id}
            shouldForceMount={visitedModes.has(id)}
            hidden={noteMode !== id}
            className={({ isInert }) =>
              isInert ? "hidden" : "col-start-1 row-start-1 min-h-0 min-w-0 flex-1 overflow-y-auto"
            }
          >
            {id === "note" && !workspace && !notesOnly && (
              <div className="hidden justify-end px-5 pt-3 min-[1440px]:flex">
                <button
                  type="button"
                  className={PANE_CONTROL}
                  aria-pressed={splitEnabled}
                  onClick={() => {
                    setSplitEnabled(!splitEnabled);
                  }}
                >
                  Show Ask beside note
                </button>
              </div>
            )}
            <TabLoadBoundary
              onRetry={() => {
                chunk.reset();
              }}
            >
              <Suspense
                fallback={
                  <div role="status" aria-label={`Loading ${label.toLowerCase()}`} className="p-4">
                    <Skeleton lines={3} />
                  </div>
                }
              >
                {id === "note" && (
                  <>
                    {noteId === null && visibleDrafts && visibleDrafts.length > 0 && (
                      <ul aria-label="Draft notes" className="flex flex-wrap gap-2 px-5 pt-5">
                        {visibleDrafts.map(({ id, title }) => (
                          <li key={id}>
                            <Button
                              size="sm"
                              color="secondary"
                              onPress={() => {
                                selectEdition(id);
                              }}
                            >
                              {title}
                            </Button>
                          </li>
                        ))}
                      </ul>
                    )}
                    {(note || noteId === null || (noteUnavailable && noteMode === "note")) && (
                      <NoteModeChunk.Loaded
                        key={noteId ?? activeId}
                        note={note}
                        unavailable={noteUnavailable && noteMode === "note"}
                        viewerId={viewerId}
                        noteWritesEnabled={noteWritesEnabled}
                        publishPreviewEnabled={noteWritesEnabled}
                        allowPublish={flags === undefined || noteWritesEnabled}
                        policyHoldDisabled={Boolean(workspace)}
                        boundSessionId={activeId}
                        onBoundNoteCreated={openBoundNote}
                        onBackToSession={workspace && !notesOnly ? backToSession : undefined}
                        onBackToPublished={backToPublished}
                        onSelectNote={selectEdition}
                        onNoteUpdated={(edition) => {
                          if (revokedNotes.current.has(edition.id)) return;
                          if (
                            hasDeniedNoteSource(
                              edition,
                              resultsRef.current,
                              deniedComparisons.current,
                            )
                          ) {
                            invalidateRevocation({ noteIds: [edition.id], sticky: true });
                          } else {
                            if (isRedactedReplay(edition)) {
                              const existing =
                                authorizedNote?.id === edition.id
                                  ? keptSources(authorizedNote)
                                  : [];
                              noteSources.current.set(edition.id, [
                                ...(noteSources.current.get(edition.id) ?? []),
                                ...existing,
                              ]);
                              setAuthorizedNote((current) =>
                                current?.id === edition.id ? undefined : current,
                              );
                              setNotesList(
                                (list) =>
                                  list && {
                                    ...list,
                                    notes: list.notes.filter((item) => item.id !== edition.id),
                                  },
                              );
                            } else {
                              noteSources.current.set(edition.id, keptSources(edition));
                              acceptDetailReviewMetadata(edition, ++noteRequestOrder.current);
                              if (TERMINAL_EDITION_STATUSES.has(edition.status) && loadNotes) {
                                revocationEpoch.current += 1;
                                retryNotes();
                              }
                            }
                            setUpdatedNote(edition);
                          }
                        }}
                        onNoteRevised={adoptNoteRevision}
                        onNoteUnavailable={(id) => {
                          revokeFromEditor.current?.({
                            noteIds: [id],
                            directNoteDenial: true,
                            sticky: true,
                          });
                        }}
                        onDirtyChange={handleBoundNoteDirtyChange}
                        onBasisLockChange={handleBasisLockChange}
                        issuerId={note?.issuer_id ?? undefined}
                        issuerNames={issuerNames}
                        claims={note?.claims}
                        mnpiBlocked={(note?.mnpiBlocked ?? false) || publicNoteWebLocked}
                        mnpiDetail={publicNoteWebLocked ? webLockReason : undefined}
                        uncheckedProse={note?.hasUncheckedProse}
                        pendingPromotion={promotion}
                        onPromotionApplied={clearPromotion}
                        staleness={noteStaleness ?? undefined}
                        onAssessImpact={
                          reviewToken ||
                          (!notesOnly && (isLinkedToSession || note?.mnpi_label === "public"))
                            ? assessImpact
                            : undefined
                        }
                        review={
                          reviewToken
                            ? {
                                summary:
                                  reviews.value?.attempt === reviewAttempt
                                    ? reviews.value.summary
                                    : undefined,
                                requested: reviewId !== undefined,
                                error: reviews.error,
                                onRefresh: refreshReviews,
                              }
                            : undefined
                        }
                      />
                    )}
                    {!note && noteId !== null && !noteUnavailable && !noteResource.error && (
                      <p role="status">{noteStatus}</p>
                    )}
                    {!noteUnavailable && noteResource.error && (
                      <button type="button" className={PANE_CONTROL} onClick={noteResource.retry}>
                        Could not load note. Retry
                      </button>
                    )}
                  </>
                )}
                {id === "compare" && (
                  <>
                    {!comparisonUnavailable &&
                      comparisonResults &&
                      comparisonResults.length > 1 && (
                        <label className="flex flex-wrap items-center gap-2 px-5 pt-5 text-small">
                          Comparison
                          <select
                            className="min-h-8 max-w-full rounded-ds-sm border border-border-control bg-surface-card px-2"
                            value={activeComparison?.resultId ?? ""}
                            onChange={(event) => {
                              if (comparisonSessionId !== undefined)
                                setComparisonSelection({
                                  sid: comparisonSessionId,
                                  rid: event.currentTarget.value,
                                });
                            }}
                          >
                            {comparisonResults.map((item) => (
                              <option key={item.resultId} value={item.resultId}>
                                {item.matrix
                                  ? `${item.matrix.basis.metric} · ${item.matrix.basis.period}`
                                  : "Joint Cohort Synthesis"}{" "}
                                · v{item.resultVersion}
                              </option>
                            ))}
                          </select>
                        </label>
                      )}
                    <CompareModeChunk.Loaded
                      workspace={Boolean(workspace)}
                      typedResult={activeComparison}
                      unavailable={comparisonUnavailable}
                      hasSession={comparisonSessionId !== undefined}
                      issuerNames={issuerNames}
                      loading={
                        !comparison &&
                        (sessionPending ||
                          (comparisonSessionId !== undefined &&
                            comparisonResults === undefined &&
                            comparisonList.value !== null &&
                            comparisonList.error === ""))
                      }
                      error={Boolean(comparisonList.error || comparisonDetail.error)}
                      onRetry={
                        comparisonDetail.error && !comparisonList.error
                          ? comparisonDetail.retry
                          : retryComparisons
                      }
                      noteWritesEnabled={noteWritesEnabled}
                      onKeepComparison={
                        canKeep
                          ? (result) => {
                              void keepComparison(result);
                            }
                          : undefined
                      }
                      matrix={comparison}
                      metric={comparison?.metric}
                      onSelectCell={
                        session?.messages.some(
                          (message) =>
                            !isRefusedTurn(message) &&
                            message.id === latestComparison?.messageId &&
                            message.cites.length,
                        )
                          ? focusSources
                          : undefined
                      }
                      onPromoteMatrix={
                        comparison && canPromote
                          ? () => {
                              promoteToNote(compareText(comparison));
                            }
                          : undefined
                      }
                    />
                  </>
                )}
                {id === "published" && (
                  <PublishedModeChunk.Loaded
                    viewerId={viewerId}
                    listing={{
                      notes,
                      unavailable:
                        readOnly ||
                        notesList?.available === false ||
                        notesResource.value?.list === null ||
                        Boolean(notesError),
                    }}
                    onSelectNote={selectEdition}
                  />
                )}
                {id === "published" && notesError && (
                  <button type="button" className={PANE_CONTROL} onClick={retryNotes}>
                    Could not load published notes. Retry
                  </button>
                )}
              </Suspense>
            </TabLoadBoundary>
          </TabPanel>
        ))}
        {!notesOnly && workspace && (
          <TabPanel id="model" className="min-h-0 min-w-0 flex-1 overflow-y-auto">
            <ModelMode workspace={workspace} />
          </TabPanel>
        )}
      </div>
    </Tabs>
  );
}
