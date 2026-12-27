import { isRefusedTurn } from "./api";
import type {
  EventReply,
  MessageReply,
  SessionSummary,
  SessionTranscriptReply,
  TypedResultEnvelope,
} from "./api";
export type TypedResultRecord = TypedResultEnvelope & { messageId: number | null };
export type TypedResultState = {
  byId: Readonly<Record<string, TypedResultRecord>>;
  seenSeqs: ReadonlySet<number>;
  replayedSeqs: ReadonlySet<number>;
  entitlementEpoch: number;
  withheldIds: ReadonlySet<string>;
  withheldSessionIds: ReadonlySet<string>;
};
export const EMPTY_RESULTS: TypedResultState = {
  byId: {},
  seenSeqs: new Set(),
  replayedSeqs: new Set(),
  entitlementEpoch: 0,
  withheldIds: new Set(),
  withheldSessionIds: new Set(),
};
export const UNAVAILABLE = "Unavailable";

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
export function canonicalResult(
  value: unknown,
  messageId: number | null = null,
): TypedResultRecord | undefined {
  if (
    !object(value) ||
    value.schemaVersion !== 1 ||
    typeof value.resultId !== "string" ||
    !/^[a-f0-9]{32}$/.test(value.resultId) ||
    typeof value.resultVersion !== "number" ||
    !Number.isSafeInteger(value.resultVersion) ||
    value.resultVersion < 1
  )
    return undefined;
  const head = {
    schemaVersion: 1 as const,
    resultId: value.resultId,
    resultVersion: value.resultVersion,
    messageId: Number.isSafeInteger(value.messageId) ? (value.messageId as number) : messageId,
  };
  if (value.available === false) return { ...head, available: false, status: "unavailable" };
  const { kind, reviewState, payload, sourcePins, chainId, stepId, requiresFreshDecision } = value;
  if (
    value.available !== true ||
    (kind !== "step_output" &&
      kind !== "comparison" &&
      kind !== "analysis" &&
      kind !== "legacy_text") ||
    (reviewState !== "current" && reviewState !== "needs_review") ||
    !object(payload) ||
    !Array.isArray(sourcePins) ||
    !sourcePins.every(object)
  )
    return undefined;
  return {
    ...head,
    available: true,
    kind,
    reviewState,
    payload,
    sourcePins,
    ...(typeof chainId === "string" && { chainId }),
    ...(typeof stepId === "string" && { stepId }),
    ...(typeof requiresFreshDecision === "boolean" && { requiresFreshDecision }),
  };
}

function unavailable(record: TypedResultRecord): TypedResultRecord {
  const { schemaVersion, resultId, resultVersion, messageId } = record;
  return {
    schemaVersion,
    resultId,
    resultVersion,
    messageId,
    available: false,
    status: "unavailable",
  };
}
function reconcile(state: TypedResultState, next: TypedResultRecord, authoritative = false) {
  const id = next.resultId;
  const prior = state.byId[id];
  if (prior && prior.resultVersion > next.resultVersion) return state;
  if (next.available && state.withheldIds.has(id) && !authoritative) return state;
  if (
    prior?.resultVersion === next.resultVersion &&
    prior.available === next.available &&
    (prior.available
      ? next.available && (prior.reviewState === "needs_review" || next.reviewState === "current")
      : prior.messageId !== null || next.messageId === null)
  )
    return state;
  const withheldIds = new Set(state.withheldIds);
  if (next.available) withheldIds.delete(id);
  else withheldIds.add(id);
  return { ...state, withheldIds, byId: { ...state.byId, [id]: next } };
}

export function applyLiveEvent(state: TypedResultState, event: EventReply): TypedResultState {
  if (event.kind !== "typed_result" || state.seenSeqs.has(event.seq)) return state;
  let next: TypedResultRecord | undefined;
  try {
    next = canonicalResult(JSON.parse(event.body), event.messageId);
  } catch {
    // Malformed event bodies carry no result.
    return state;
  }
  if (!next) return state;
  return {
    ...reconcile(state, next),
    seenSeqs: new Set([...state.seenSeqs, event.seq]),
    replayedSeqs: event.replayed ? new Set([...state.replayedSeqs, event.seq]) : state.replayedSeqs,
  };
}

export function applySavedSession(
  state: TypedResultState,
  session: SessionTranscriptReply,
  { requestEpoch, authoritative }: { requestEpoch: number; authoritative: boolean },
): TypedResultState {
  if (requestEpoch < state.entitlementEpoch) return state;
  const records = [
    ...session.messages.flatMap((m) =>
      isRefusedTurn(m) ? [] : [canonicalResult(m.typedResult, m.id)],
    ),
    ...(session.pendingResults ?? []).map((result) => canonicalResult(result)),
  ];
  const next = records.reduce(
    (s, result) => (result ? reconcile(s, result, authoritative) : s),
    state,
  );
  const withheld =
    next.withheldIds.size > 0 ||
    (next.withheldSessionIds.has(session.id) &&
      (!authoritative || !records.some((r) => r?.available)));
  if (withheld === next.withheldSessionIds.has(session.id)) return next;
  return { ...next, withheldSessionIds: withheld ? new Set([session.id]) : new Set() };
}

export function applyWithholdingSignal(
  state: TypedResultState,
  { sessionId, withheldResultIds }: { sessionId: string; withheldResultIds: readonly string[] },
): TypedResultState {
  const byId = { ...state.byId };
  const ids = withheldResultIds.length ? withheldResultIds : Object.keys(byId);
  for (const [id, record] of Object.entries(byId))
    if (ids.includes(id)) byId[id] = unavailable(record);
  return {
    ...state,
    byId,
    entitlementEpoch: state.entitlementEpoch + 1,
    withheldIds: new Set([...state.withheldIds, ...ids]),
    withheldSessionIds: new Set([...state.withheldSessionIds, sessionId]),
  };
}

export function normalizeLegacyMessage(message: MessageReply) {
  return {
    body: message.body,
    kind: "legacy_text" as const,
    verification: "limited" as const,
    sourcePins: [],
  };
}
export function redactCachedSession(session: SessionTranscriptReply, state: TypedResultState) {
  if (!state.withheldSessionIds.has(session.id) && !state.withheldIds.size) return session;
  const messages = session.messages.filter((entry): entry is MessageReply => !isRefusedTurn(entry));
  const hidden = new Set(
    Object.values(state.byId).flatMap((r) =>
      !r.available && r.messageId !== null ? [r.messageId] : [],
    ),
  );
  const unresolved =
    !state.withheldIds.size || [...state.withheldIds].some((id) => !state.byId[id]);
  for (const m of messages)
    if (unresolved || (m.typedResult && state.withheldIds.has(m.typedResult.resultId)))
      hidden.add(m.id);
  const prompts = new Set(
    messages.filter((m) => hidden.has(m.id) && m.isChainStep).map((m) => m.seq - 1),
  );
  return {
    ...session,
    title: session.titleSource === "user" ? session.title : UNAVAILABLE,
    messages: session.messages.map((m) => {
      if (isRefusedTurn(m) || (!hidden.has(m.id) && !(m.role === "analyst" && prompts.has(m.seq))))
        return m;
      hidden.add(m.id);
      const result = canonicalResult(m.typedResult, m.id);
      return {
        ...m,
        body: UNAVAILABLE,
        cites: [],
        pins: [],
        skillTopicId: null,
        provenance: [],
        typedResult: result && unavailable(result),
      };
    }),
    toolEvents: session.toolEvents?.filter(({ messageId }) => !hidden.has(messageId)),
    pendingResults: session.pendingResults?.map((r) =>
      state.withheldIds.has(r.resultId) ? unavailable({ ...r, messageId: null }) : r,
    ),
  };
}
export function redactSidebarSessions(
  sessions: readonly SessionSummary[],
  withheldSessionIds?: ReadonlySet<string>,
) {
  return sessions.map((row) => {
    if (!withheldSessionIds?.has(row.id)) return row;
    const title = row.titleSource === "user" ? row.title : UNAVAILABLE;
    return { ...row, title, preview: UNAVAILABLE };
  });
}
