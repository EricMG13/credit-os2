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
  reconciledEpoch: number;
  withheldIds: ReadonlySet<string>;
  withheldMessageIds: ReadonlySet<number>;
  unscopedWithholding: boolean;
  withheldSessionIds: ReadonlySet<string>;
};
export const EMPTY_RESULTS: TypedResultState = {
  byId: {},
  seenSeqs: new Set(),
  replayedSeqs: new Set(),
  entitlementEpoch: 0,
  reconciledEpoch: 0,
  withheldIds: new Set(),
  withheldMessageIds: new Set(),
  unscopedWithholding: false,
  withheldSessionIds: new Set(),
};
export const UNAVAILABLE = "Unavailable";

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function canonicalResult(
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
  if (prior && prior.resultVersion > next.resultVersion) {
    if (next.available) return state;
    next = { ...next, resultVersion: prior.resultVersion };
  }
  if (next.available && state.withheldIds.has(id) && !authoritative) return state;
  if (
    prior?.resultVersion === next.resultVersion &&
    prior.available === next.available &&
    (prior.available
      ? next.available && (prior.reviewState === "needs_review" || next.reviewState === "current")
      : prior.messageId !== null || next.messageId === null)
  ) {
    if (
      !authoritative ||
      !prior.available ||
      !next.available ||
      next.requiresFreshDecision === undefined ||
      prior.requiresFreshDecision === next.requiresFreshDecision
    )
      return state;
    next = { ...prior, requiresFreshDecision: next.requiresFreshDecision };
  }
  const withheldIds = new Set(state.withheldIds);
  if (next.available) withheldIds.delete(id);
  else withheldIds.add(id);
  return { ...state, withheldIds, byId: { ...state.byId, [id]: next } };
}

export function applyLiveEvent(
  state: TypedResultState,
  event: EventReply,
  sessionId?: string,
): TypedResultState {
  if (event.kind !== "typed_result" || state.seenSeqs.has(event.seq)) return state;
  let next: TypedResultRecord | undefined;
  try {
    next = canonicalResult(JSON.parse(event.body), event.messageId);
  } catch {
    // Malformed event bodies carry no result.
    return state;
  }
  if (!next) return state;
  const guarded = next.available
    ? state
    : applyWithholdingSignal(state, { sessionId, withheldResultIds: [next.resultId] });
  return {
    ...reconcile(guarded, next),
    seenSeqs: new Set([...state.seenSeqs, event.seq]),
    replayedSeqs: event.replayed ? new Set([...state.replayedSeqs, event.seq]) : state.replayedSeqs,
  };
}

function messageResults(message: MessageReply): TypedResultEnvelope[] {
  return message.typedResults ?? (message.typedResult ? [message.typedResult] : []);
}

export function applySavedSession(
  state: TypedResultState,
  session: SessionTranscriptReply,
  {
    requestEpoch,
    authoritative,
    clearUnscoped,
  }: {
    requestEpoch: number;
    authoritative: boolean;
    clearUnscoped?: boolean;
  },
): TypedResultState {
  if (requestEpoch < state.entitlementEpoch) return state;
  const messages = session.messages.filter((m): m is MessageReply => !isRefusedTurn(m));
  const records = [
    ...messages.flatMap((m) => messageResults(m).map((result) => canonicalResult(result, m.id))),
    ...(session.pendingResults ?? []).map((result) => canonicalResult(result)),
  ];
  const withheldResultIds = records.flatMap((r) => (r?.available === false ? [r.resultId] : []));
  const flaggedMessageIds = messages.flatMap((m) => (m.withheld === true ? [m.id] : []));
  const guarded =
    session.withheld || withheldResultIds.length || flaggedMessageIds.length
      ? applyWithholdingSignal(state, {
          sessionId: session.id,
          withheldResultIds,
          withheldMessageIds: flaggedMessageIds,
        })
      : state;
  const reconciled = authoritative && requestEpoch === guarded.entitlementEpoch;
  const next = records.reduce(
    (s, result) =>
      result && (!result.available || authoritative || guarded.entitlementEpoch === 0)
        ? reconcile(s, result, reconciled)
        : s,
    guarded,
  );
  if (!reconciled) return next;
  const withheldMessageIds = new Set(next.withheldMessageIds);
  for (const m of messages)
    if (
      !m.withheld &&
      m.typedResult?.available !== false &&
      messageResults(m).every((r) => r.available)
    )
      withheldMessageIds.delete(m.id);
  const unscopedWithholding = next.unscopedWithholding && !clearUnscoped;
  const withheld = next.withheldIds.size > 0 || withheldMessageIds.size > 0 || unscopedWithholding;
  if (
    withheld === next.withheldSessionIds.has(session.id) &&
    requestEpoch === next.reconciledEpoch &&
    withheldMessageIds.size === next.withheldMessageIds.size &&
    unscopedWithholding === next.unscopedWithholding
  )
    return next;
  return {
    ...next,
    reconciledEpoch: requestEpoch,
    withheldMessageIds,
    unscopedWithholding,
    withheldSessionIds: withheld ? new Set([session.id]) : new Set(),
  };
}

export function applyWithholdingSignal(
  state: TypedResultState,
  {
    sessionId,
    withheldResultIds,
    withheldMessageIds = [],
    renewed = false,
  }: {
    sessionId?: string;
    withheldResultIds: readonly string[];
    withheldMessageIds?: readonly number[];
    renewed?: boolean;
  },
): TypedResultState {
  const unscoped = !withheldResultIds.length && !withheldMessageIds.length;
  if (
    !renewed &&
    !withheldResultIds.some((id) => !state.withheldIds.has(id)) &&
    !withheldMessageIds.some((id) => !state.withheldMessageIds.has(id)) &&
    (!unscoped || state.unscopedWithholding)
  )
    return state;
  const byId = { ...state.byId };
  for (const id of withheldResultIds) {
    const record = byId[id];
    if (record) byId[id] = unavailable(record);
  }
  return {
    ...state,
    byId,
    entitlementEpoch: state.entitlementEpoch + 1,
    withheldIds: new Set([...state.withheldIds, ...withheldResultIds]),
    withheldMessageIds: new Set([...state.withheldMessageIds, ...withheldMessageIds]),
    unscopedWithholding: state.unscopedWithholding || unscoped,
    withheldSessionIds: sessionId ? new Set([sessionId]) : state.withheldSessionIds,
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
export function hiddenMessageIds(
  session: SessionTranscriptReply,
  state: TypedResultState,
  hideUnresolved = false,
) {
  const messages = session.messages.filter((entry): entry is MessageReply => !isRefusedTurn(entry));
  const hidden = new Set(state.withheldMessageIds);
  const availableMessages = new Set<number>();
  for (const result of Object.values(state.byId)) {
    if (result.messageId === null) continue;
    (result.available ? availableMessages : hidden).add(result.messageId);
  }
  const unresolved =
    hideUnresolved &&
    state.reconciledEpoch !== state.entitlementEpoch &&
    (state.unscopedWithholding ||
      (!state.withheldMessageIds.size && [...state.withheldIds].some((id) => !state.byId[id])));
  for (const m of messages) {
    const records = messageResults(m);
    if (
      (unresolved && !availableMessages.has(m.id)) ||
      records.some((r) => !r.available || state.withheldIds.has(r.resultId))
    )
      hidden.add(m.id);
  }
  const prompts = new Set(
    messages.filter((m) => hidden.has(m.id) && m.isChainStep).map((m) => m.seq - 1),
  );
  for (const m of messages) if (m.role === "analyst" && prompts.has(m.seq)) hidden.add(m.id);
  return hidden;
}

export function redactCachedSession(session: SessionTranscriptReply, state: TypedResultState) {
  if (
    !state.withheldSessionIds.has(session.id) &&
    !state.withheldIds.size &&
    !state.withheldMessageIds.size &&
    !state.unscopedWithholding
  )
    return session;
  const hidden = hiddenMessageIds(session, state, true);
  const unresolved = state.unscopedWithholding && state.reconciledEpoch !== state.entitlementEpoch;
  return {
    ...session,
    title: session.titleSource === "user" ? session.title : UNAVAILABLE,
    messages: session.messages.map((m) => {
      if (isRefusedTurn(m) || !hidden.has(m.id)) return m;
      const result = canonicalResult(m.typedResult, m.id);
      return {
        ...m,
        body: UNAVAILABLE,
        // Analyst prompts can also be hidden by association with the following step.
        ...(m.role === "assistant" || state.withheldMessageIds.has(m.id) ? { withheld: true } : {}),
        cites: [],
        pins: [],
        skillTopicId: null,
        provenance: [],
        typedResult: result && unavailable(result),
        typedResults: m.typedResults?.flatMap((entry) => {
          const sibling = canonicalResult(entry, m.id);
          return sibling ? [unavailable(sibling)] : [];
        }),
      };
    }),
    toolEvents: session.toolEvents?.filter(({ messageId }) => !hidden.has(messageId)),
    pendingResults: session.pendingResults?.map((r) =>
      state.withheldIds.has(r.resultId) || (unresolved && r.available !== false)
        ? unavailable({ ...r, messageId: null })
        : r,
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
