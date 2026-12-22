import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useReducedMotionConfig } from "motion/react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { PageNotFound } from "../../clean-sheet/RecoveryStates";
import { useWide } from "../signal/parts/useWide";
import { useResource } from "../connected/useResource";
import {
  continueChat,
  createSession,
  getBudget,
  getEvents,
  getSession,
  sendMessage,
  stopAnswer,
  useEvents,
  type Failure,
  type SessionReply,
} from "./api";
import type { EventReply, ToolEventReply } from "./api";
import * as V2 from "./apiV2";
import { AdminRead } from "./AdminRead";
import { AttachFile } from "./AttachFile";
import { BudgetMeter } from "./BudgetMeter";
import { CommandMenus } from "./CommandMenus";
import type { PickedSkill, PickedTopic } from "./CommandMenus";
import { Composer } from "./Composer";
import type { MenuAction } from "./Composer";
import { InspectorPane } from "./InspectorPane";
import { cancelQueued, enqueueMessage, forkSession, resumeQueue } from "./iq1bApi";
import type { ForkRequest } from "./iq1bApi";
import { MessageList } from "./MessageList";
import { PrivateCard } from "./PrivateCard";
import { SessionSidebar, SessionTitle } from "./SessionSidebar";
import { WelcomeState } from "./WelcomeState";
import type { InspectorTab, MessageRetryPayload } from "./workbenchTypes";
import { WorkflowCards, type WorkflowAction } from "./WorkflowCards";
import {
  IQ_OFF_TITLE,
  OPENING_EMPTY_NOTICE,
  OPENING_SUMMARY_NOTICE,
  RELOAD_NOTICE,
  SUMMARISING_NOTICE,
  T8_HEADLINE,
  T8_REMEDY,
  continuedSessionId,
  immediateNotice,
  iqOffReason,
  isFailure,
  isPageMissingFailure,
  openingKindFromNotice,
  stoppedNotice,
  type Notice,
  type OpeningKind,
} from "./refusals";

type DeltaChunk = { seq: number; messageId: number; body: string };
type ChatMessage = SessionReply["messages"][number];
type CreatedSession = Awaited<ReturnType<typeof createSession>>;
type PendingPrivate = {
  sessionId: string;
  rev: number;
  text: string;
  picks: MessageRetryPayload;
  clearComposer: boolean;
  created: boolean;
  warn?: { matchedCount: number; scanIncomplete: boolean };
};
type InspectorChoice = { basis: InspectorTab | null; tab: InspectorTab | null };
type BoundEv = { topicsKey: string; reply: V2.EvidenceReply };
type BoundPlan = { topicsKey: string | null; reply: V2.ChainPlanReply };
type WorkflowWarning = NonNullable<PendingPrivate["warn"]> & { chain: V2.ChainReply };
const NEW_CAPABILITIES = { queue: true, fork: false, memory: true };
const PURPOSE_BY_SKILL = new Map([
  ["earnings-refresh", "earnings_update"],
  ["earnings-quality", "earnings_update"],
  ["liquidity", "covenant_refinancing"],
  ["covenants", "covenant_refinancing"],
  ["relative-value", "relative_value"],
]);
function isDirectSendEligible(skill: V2.SkillItem) {
  return (
    skill.available &&
    (skill.mode === "read" || skill.mode === "plan") &&
    !skill.requiresEvidenceCheck &&
    skill.viewFirstPoints.length === 0
  );
}
function sendPicks({ topicIds, skillIds, skillTopicId }: MessageRetryPayload) {
  const topics = skillIds?.length && skillTopicId ? [skillTopicId] : topicIds;
  return {
    ...(topics?.length ? { topicIds: topics } : {}),
    ...(skillIds?.length ? { skillIds } : {}),
  };
}
function promptKey(sid: string, chainId?: string) {
  return chainId ? `iq-step-prompt:${sid}:${chainId}` : `iq-step-prompt:${sid}`;
}
function promptStorage<T>(operation: () => T): T | undefined {
  try {
    return operation();
  } catch (error: unknown) {
    console.warn("IQ workflow prompt storage is unavailable", error);
    return undefined;
  }
}
function readPrompt(cache: Map<string, string | undefined>, key: string) {
  const value = cache.has(key) ? cache.get(key) : promptStorage(() => sessionStorage.getItem(key));
  return value ?? undefined;
}
function savePrompt(cache: Map<string, string | undefined>, key: string, text?: string) {
  cache.set(key, text);
  promptStorage(() => {
    if (text) sessionStorage.setItem(key, text);
    else sessionStorage.removeItem(key);
  });
}
const INIT_WF = {
  chains: null as { id: string; items: readonly V2.ChainReply[] } | null,
  drafts: null as { id: string; items: readonly V2.RunDraftReply[] } | null,
  ev: null as BoundEv | null,
  plan: null as BoundPlan | null,
  mode: "auto" as V2.ChainMode,
  vf: null as { chainId: string; missingPoints: readonly V2.ViewFirstPoint[] } | null,
  busy: false,
  err: null as string | null,
  priv: null as WorkflowAction | null,
  warning: null as WorkflowWarning | null,
};
type WfState = typeof INIT_WF;
const upsert = <T extends { id: string }>(
  p: { id: string; items: readonly T[] } | null,
  id: string,
  v: T,
) => ({ id, items: p?.id === id ? [...p.items.filter((x) => x.id !== v.id), v] : [v] });
type SessionLoad =
  { ok: true; id: string; session: SessionReply } | { ok: false; id: string; failure: Failure };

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

function makeTurn(
  id: number,
  seq: number,
  role: string,
  body: string,
  draft: boolean,
): ChatMessage {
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

function SessionPoller(p: {
  sessionId: string;
  lastSeq: number;
  initialToolLastId: number;
  onToolEvents: (events: readonly ToolEventReply[]) => void;
  onDelta: (seq: number, messageId: number, body: string) => void;
  onNotice: (body: string) => void;
  onReload: () => void;
  onError: (failure: Failure) => void;
}) {
  const handlers = {
    onEvent: (ev: EventReply) => {
      if (ev.kind === "delta" && ev.messageId !== null) p.onDelta(ev.seq, ev.messageId, ev.body);
      if (ev.kind === "notice") p.onNotice(ev.body);
      if (ev.kind === "state" && ev.body.includes('"state":"saved"')) p.onReload();
    },
    onReload: p.onReload,
    onError: p.onError,
    onToolEvents: p.onToolEvents,
  };
  useEvents(p.sessionId, p.lastSeq, handlers, p.initialToolLastId);
  return null;
}

export function IqChat({
  sessionId,
  readOnly = false,
  navigate = defaultNavigate,
}: {
  sessionId?: string;
  readOnly?: boolean;
  navigate?: (path: string) => void;
}) {
  const [sidebar, setSidebar] = useState<boolean>();
  const [sidebarRefresh, refreshSidebar] = useState(0);
  const wide = useWide("(min-width: 1360px)");
  const sidebarOpen = sidebar ?? wide;
  const [inspector, setInspector] = useState<InspectorChoice>();
  const [activity, setActivity] = useState<string | null>(null);
  const inspectorId = useId();
  const sidebarId = useId();
  const inspectorTrigger = useRef<HTMLButtonElement>(null);
  const scrollEndRef = useRef<HTMLDivElement>(null);
  const prefersReduced = useReducedMotionConfig();
  const [attachment, setAttachment] = useState<File | true | null>(null);
  const ensured = useRef<Promise<CreatedSession> | null>(null);
  const [cursorPos, setCursorPos] = useState<number>();
  const [liveTools, setLiveTools] = useState<readonly ToolEventReply[]>([]);
  const [queueBusy, setQueueBusy] = useState(false);
  const stepPrompts = useRef(new Map<string, string | undefined>());
  const [justCreatedId, setJustCreatedId] = useState<string | null>(null);
  const epochRef = useRef(0);
  const topicVerRef = useRef(0);
  const inflightRef = useRef<"send" | "wf" | null>(null);
  useEffect(() => {
    return () => {
      epochRef.current += 1;
      inflightRef.current = null;
      topicVerRef.current += 1;
      ensured.current = null;
    };
  }, [sessionId]);
  const [prevSessionId, setPrevSessionId] = useState(sessionId);
  const [session, setSession] = useState<SessionReply | null>(null);
  const [syncedValue, setSyncedValue] = useState<SessionLoad | null>(null);
  const [deltas, setDeltas] = useState<readonly DeltaChunk[]>([]);
  const [sending, setSending] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [continuing, setContinuing] = useState(false);
  const [summarisingState, setSummarisingState] = useState(false);
  const [continueRefused, setContinueRefused] = useState(false);
  const [openingNotice, setOpeningNotice] = useState<OpeningKind | null>(null);
  const [composerText, setComposerText] = useState("");
  const [pickedTopics, setPickedTopics] = useState<readonly PickedTopic[]>([]);
  const pickedTopicsRef = useRef<readonly PickedTopic[]>([]);
  const [pickedSkills, setPickedSkills] = useState<readonly PickedSkill[]>([]);
  useEffect(() => {
    pickedTopicsRef.current = pickedTopics;
  }, [pickedTopics]);
  const [menuState, setMenuState] = useState<{ open: boolean; activeOptionId?: string }>({
    open: false,
  });
  const menuActionRef = useRef<((action: MenuAction) => boolean) | null>(null);
  const menuListId = useId();
  const [pendingPrivate, setPendingPrivate] = useState<PendingPrivate | null>(null);
  const [wf, setWf] = useState<WfState>(INIT_WF);
  const wfVerRef = useRef({ chains: 0, drafts: 0 });
  const [notFound, setNotFound] = useState(false);
  const [adminReadNeeded, setAdminReadNeeded] = useState(false);
  const [iqOff, setIqOff] = useState<{ reason?: string } | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [reloadReq, setReloadReq] = useState<{ id: string; nonce: number } | null>(() =>
    sessionId ? { id: sessionId, nonce: 0 } : null,
  );

  if (prevSessionId !== sessionId) {
    setPrevSessionId(sessionId);
    setJustCreatedId(null);
    if (!sessionId || sessionId !== justCreatedId) {
      setSession(null);
      setSyncedValue(null);
      setDeltas([]);
      setLiveTools([]);
      setAttachment(null);
      setInspector(undefined);
      setActivity(null);
      setCursorPos(undefined);
      setQueueBusy(false);
      setSending(false);
      setStopping(false);
      setContinuing(false);
      setSummarisingState(false);
      setContinueRefused(false);
      setOpeningNotice(null);
      setComposerText("");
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

  const loadSession = useCallback(async (): Promise<SessionLoad | null> => {
    if (!reloadReq) return null;
    try {
      return { ok: true, id: reloadReq.id, session: await getSession(reloadReq.id) };
    } catch (error: unknown) {
      if (isFailure(error)) return { ok: false, id: reloadReq.id, failure: error };
      throw error;
    }
  }, [reloadReq]);
  const resource = useResource(loadSession, { keepPreviousValue: true });
  const loaded = resource.value;
  if (reloadReq !== null && loaded && loaded.id === reloadReq.id && loaded !== syncedValue) {
    setSyncedValue(loaded);
    if (loaded.ok) {
      const incoming = loaded.session;
      const isFresh = session === null || session.id !== incoming.id || incoming.rev >= session.rev;
      if (isFresh) {
        setSession((prev) =>
          prev !== null && prev.id === incoming.id && incoming.rev < prev.rev ? prev : incoming,
        );
        setDeltas((prev) => prev.filter((item) => item.seq > incoming.lastSeq));
        const lastToolId = incoming.toolEvents?.at(-1)?.id ?? 0;
        setLiveTools((prev) => prev.filter(({ id }) => id > lastToolId));
        if (!incoming.messages.some((msg) => msg.draft)) setStopping(false);
        if (!incoming.messages.some((msg) => msg.kind === "summary" && msg.draft)) {
          setSummarisingState(false);
        }
      }
    } else if (loaded.failure.error === "iq_unavailable") {
      setIqOff({ reason: loaded.failure.reason });
    } else if (loaded.failure.status === 403 && loaded.failure.error === "read_not_logged") {
      setAdminReadNeeded(true);
    } else {
      setNotFound(true);
    }
  }

  const savedTools = session?.toolEvents;
  const toolEventsByMessageId = useMemo(() => {
    const groups = new Map<number, ToolEventReply[]>();
    const seen = new Set<number>();
    for (const event of [...(savedTools ?? []), ...liveTools]) {
      if (seen.has(event.id)) continue;
      seen.add(event.id);
      const group = groups.get(event.messageId);
      if (group) group.push(event);
      else groups.set(event.messageId, [event]);
    }
    return groups;
  }, [savedTools, liveTools]);
  const activeId = session?.id ?? sessionId;
  const chains = session && wf.chains?.id === session.id ? wf.chains.items : [];
  const runDrafts = session && wf.drafts?.id === session.id ? wf.drafts.items : [];
  const wfSid = session?.id ?? null;
  const wfKey = session ? session.rev + session.lastSeq : 0;
  useEffect(() => {
    if (!wfSid) return;
    const ac = new AbortController();
    const { chains: cv, drafts: dv } = wfVerRef.current;
    const get = async <T,>(k: "chains" | "drafts", v: number, p: Promise<T>, f: (r: T) => void) => {
      try {
        const r = await p;
        if (!ac.signal.aborted && wfVerRef.current[k] === v) f(r);
      } catch (e: unknown) {
        if (ac.signal.aborted || wfVerRef.current[k] !== v) return;
        if (!isFailure(e) || (e.status !== 404 && e.error !== "iq_unavailable")) console.warn(k, e);
        setWf((w) => ({ ...w, [k]: { id: wfSid, items: [] } }));
      }
    };
    void get("chains", cv, V2.listChains(wfSid, ac.signal), (r) => {
      for (const chain of r.chains) {
        if (chain.state !== "ready" && chain.state !== "failed") continue;
        const key = promptKey(wfSid, chain.id);
        if (readPrompt(stepPrompts.current, key)) savePrompt(stepPrompts.current, key);
      }
      setWf((w) => ({ ...w, chains: { id: wfSid, items: r.chains } }));
    });
    void get("drafts", dv, V2.listRunDrafts(wfSid, ac.signal), (r) => {
      setWf((w) => ({ ...w, drafts: { id: wfSid, items: r.drafts } }));
    });
    return () => {
      ac.abort();
    };
  }, [wfSid, wfKey]);
  const hasOpeningMessage = session?.messages.some((msg) => msg.kind === "opening") ?? false;
  const effectiveOpening: OpeningKind | null = hasOpeningMessage ? "summary" : openingNotice;
  const summarising =
    summarisingState ||
    (session?.messages.some((msg) => msg.kind === "summary" && msg.draft) ?? false);
  const running =
    sending || (session?.messages.some((msg) => msg.kind !== "summary" && msg.draft) ?? false);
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
        const extra = deltas
          .filter((d) => d.messageId === message.id && d.seq > (session?.lastSeq ?? 0))
          .slice()
          .sort((a, b) => a.seq - b.seq)
          .map((d) => d.body)
          .join("");
        return extra ? { ...message, body: `${message.body}${extra}` } : message;
      }),
    [session, deltas],
  );
  const messageCount = renderedMessages.length;
  useEffect(() => {
    const el = scrollEndRef.current;
    if (messageCount && typeof el?.scrollIntoView === "function") {
      el.scrollIntoView({ behavior: prefersReduced ? "auto" : "smooth", block: "end" });
    }
  }, [activeId, messageCount, prefersReduced]);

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
  const handleReload = useCallback(() => {
    if (activeId) setReloadReq((prev) => ({ id: activeId, nonce: (prev?.nonce ?? 0) + 1 }));
  }, [activeId]);
  const handleEventError = useCallback((failure: Failure) => {
    if (failure.error === "iq_unavailable") {
      setIqOff({ reason: failure.reason });
      return;
    }
    if (isPageMissingFailure(failure)) {
      setNotFound(true);
      return;
    }
    setNotice(immediateNotice(failure));
  }, []);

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
      if (current) {
        setSession(current);
        setDeltas((prev) => prev.filter((item) => item.seq > current.lastSeq));
        if (!current.messages.some((msg) => msg.draft)) setStopping(false);
        if (!current.messages.some((msg) => msg.kind === "summary" && msg.draft)) {
          setSummarisingState(false);
        }
      } else {
        if (fallbackSession) setSession((prev) => prev ?? fallbackSession);
        const reloadId = activeId ?? fallbackSession?.id;
        if (reloadId) {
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
    setNotice(immediateNotice(error));
    return true;
  }

  function updatePickedTopics(derive: (prev: readonly PickedTopic[]) => readonly PickedTopic[]) {
    const next = derive(pickedTopicsRef.current);
    if (next === pickedTopicsRef.current) return;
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

  function applySentTurn(
    nextId: string,
    text: string,
    sent: { rev: number; messageId: number; lastSeq: number },
    opts: {
      clearComposer: boolean;
      createdLabel?: SessionReply["label"];
      forcePrivate?: boolean;
      navigateToCreated?: boolean;
    },
  ) {
    setPendingPrivate(null);
    setContinueRefused(false);
    if (opts.navigateToCreated) {
      inflightRef.current = null;
      setSending(false);
      setJustCreatedId(nextId);
    }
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
        state: found ? found.state : "open",
        rev: same ? Math.max(same.rev, sent.rev) : sent.rev,
        lastSeq: Math.max(same?.lastSeq ?? 0, sent.lastSeq),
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
        capabilities: same?.capabilities ?? NEW_CAPABILITIES,
      };
    });
    if (opts.navigateToCreated) navigate(`/iq/s/${encodeURIComponent(nextId)}`);
  }

  async function sendTurn(text: string, picks: MessageRetryPayload, clearComposer = true) {
    if (inflightRef.current !== null || sending || wf.busy) return;
    const token = epochRef.current;
    inflightRef.current = "send";
    setSending(true);
    setNotice(null);
    let created: CreatedSession | null = null;
    let sentRev: number | undefined;
    try {
      created = session ? null : await createSession();
      if (epochRef.current !== token) return;
      const nextId = created?.id ?? session?.id;
      const rev = created?.rev ?? session?.rev;
      if (!nextId || rev === undefined) return;
      sentRev = rev;
      const sent = await sendMessage(nextId, {
        rev,
        text,
        ...sendPicks(picks),
      });
      if (epochRef.current !== token) return;
      applySentTurn(nextId, text, sent, {
        clearComposer,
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
            warn: isWarn ? { matchedCount, scanIncomplete } : undefined,
          });
          if (fallbackSession) setSession((prev) => prev ?? fallbackSession);
          if (fallbackSession && isWarn) {
            inflightRef.current = null;
            setSending(false);
            setJustCreatedId(targetId);
            navigate(`/iq/s/${encodeURIComponent(targetId)}`);
          }
          return;
        }
      }
      const kept = await applySendFailure(error, token, fallbackSession);
      if (created && kept && epochRef.current === token) {
        inflightRef.current = null;
        setSending(false);
        setJustCreatedId(created.id);
        navigate(`/iq/s/${encodeURIComponent(created.id)}`);
      }
    } finally {
      if (epochRef.current === token) {
        if (inflightRef.current === "send") inflightRef.current = null;
        setSending(false);
      }
    }
  }

  async function confirmPrivate() {
    if (!pendingPrivate || inflightRef.current !== null || sending || wf.busy) return;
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
      const sent = await sendMessage(current.sessionId, {
        rev: current.rev,
        text: current.text,
        ...sendPicks(current.picks),
        ...(isWarn ? { acknowledgePrivateWarning: true } : { acceptPrivate: true }),
      });
      if (epochRef.current !== token) return;
      applySentTurn(current.sessionId, current.text, sent, {
        clearComposer: current.clearComposer,
        ...(!isWarn ? { forcePrivate: true } : {}),
        navigateToCreated: !isWarn && current.created,
      });
    } catch (error: unknown) {
      if (epochRef.current !== token) return;
      setPendingPrivate(null);
      const kept = await applySendFailure(error, token);
      if (!isWarn && current.created && kept && epochRef.current === token) {
        inflightRef.current = null;
        setSending(false);
        setJustCreatedId(current.sessionId);
        navigate(`/iq/s/${encodeURIComponent(current.sessionId)}`);
      }
    } finally {
      if (epochRef.current === token) {
        if (inflightRef.current === "send") inflightRef.current = null;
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

  async function runWfAct(a: WorkflowAction, accept: boolean, acknowledge = false) {
    if (inflightRef.current !== null || wf.busy || sending) return;
    const tok = epochRef.current;
    const selVer = topicVerRef.current;
    const selTopics = pickedTopicsRef.current;
    const selSkills = pickedSkills;
    const selTopicsKey = selectionKey(selTopics.map((t) => t.key));
    const planning = a.kind === "plan" || a.kind === "files" || a.kind === "gap";
    const cache = stepPrompts.current;
    const stepPrompt =
      (planning && (composerText.trim() || (activeId && readPrompt(cache, promptKey(activeId))))) ||
      undefined;
    const put = (u: Partial<WfState> | ((w: WfState) => WfState)) => {
      if (epochRef.current === tok) setWf((w) => (typeof u === "function" ? u(w) : { ...w, ...u }));
    };
    const upCh = (ch: V2.ChainReply, clr = false) => {
      if (epochRef.current !== tok) return;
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
      const key = promptKey(c.sessionId, c.id);
      const idx = c.steps.find(
        (s) =>
          ["queued", "needs_you", "stopped"].includes(s.state) &&
          s.dependsOn.every((d) => c.steps[d]?.state === "ready"),
      )?.idx;
      const body = {
        rev: c.rev,
        confirmStepIdx: c.mode === "grill" ? idx : undefined,
        acceptPrivate: accept || undefined,
        stepPrompt: readPrompt(cache, key),
        acknowledgePrivateWarning: acknowledge || undefined,
      };
      const r = await V2.continueChain(c.sessionId, c.id, body);
      if (epochRef.current === tok && (r.status === "running" || r.messageId != null)) {
        if (accept) setSession((p) => (p ? { ...p, label: "private" } : p));
        setReloadReq((prev) => ({
          id: c.sessionId,
          nonce: prev?.id === c.sessionId ? prev.nonce + 1 : 0,
        }));
      }
      return r.chain;
    };
    const vfCh = a.kind === "vf" ? chains.find((x) => x.id === a.chainId) : undefined;
    const t0 = selTopics[0];
    const dk = t0?.key ?? chains[0]?.steps[0]?.topicKey;
    const sid0 = "chain" in a ? a.chain.sessionId : (vfCh?.sessionId ?? session?.id);
    if (a.kind === "vf" && !sid0) return;
    if (a.kind === "check" && selTopics.length !== 1) {
      put({ err: "Select one topic to check evidence." });
      return;
    }
    const drafting = a.kind === "draft";
    const draftSelected = selSkills.some((s) => s.mode === "draft_run");
    if ((drafting && !dk) || (selTopics.length > 1 && (drafting || draftSelected))) {
      put({ err: "Select a single issuer to draft a run." });
      return;
    }
    if (planning && (!selSkills.length || !selTopics.length)) {
      put({ err: "Select at least one skill and topic first." });
      return;
    }
    if (
      stepPrompt &&
      ([...stepPrompt].length > 2000 ||
        composerText.includes("\t") ||
        /[\p{Cc}\p{Cf}\p{Cs}]/u.test(stepPrompt.replaceAll("\n", "")))
    ) {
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
        created = await (ensured.current ?? createSession());
        if (epochRef.current !== tok) return;
        sid = created.id;
      }
      if (a.kind === "continue") upCh(await cont(a.chain));
      else if (a.kind === "check" && t0) {
        if (topicVerRef.current !== selVer) {
          shouldNav = true;
          return;
        }
        const issuerKey = session?.label === "private" ? t0.key : (t0.publicKey ?? t0.key);
        const ev = await V2.checkEvidence(sid, { issuerKey });
        if (epochRef.current !== tok) return;
        if (topicVerRef.current === selVer) {
          put({ ev: { topicsKey: selTopicsKey, reply: ev }, plan: null });
        }
      } else if (a.kind === "draft" && dk) {
        if (t0 && topicVerRef.current !== selVer) {
          shouldNav = true;
          return;
        }
        const purpose =
          selSkills.map(({ id }) => PURPOSE_BY_SKILL.get(id)).find(Boolean) ??
          "lite_credit_assessment";
        const d = await V2.createRunDraft(sid, { issuerKey: dk, purpose });
        if (epochRef.current !== tok) return;
        wfVerRef.current.drafts += 1;
        put((w) => ({ ...w, drafts: upsert(w.drafts, d.sessionId, d) }));
      } else if (a.kind === "vf") {
        const tv = vfCh?.thesisVersionId ?? undefined;
        for (const [point, text] of Object.entries(a.values) as [V2.ViewFirstPoint, string][]) {
          await V2.recordViewFirst(sid, { point, text, chainId: a.chainId, thesisVersionId: tv });
          if (epochRef.current !== tok) return;
        }
        put({ vf: null });
        if (vfCh) upCh(await cont(vfCh));
      } else {
        if (a.kind !== "start" && a.kind !== "rerun" && topicVerRef.current !== selVer) {
          shouldNav = true;
          return;
        }
        const src = a.kind === "start" ? a.plan : a.kind === "rerun" ? a.chain : null;
        const ev = a.kind === "files" ? "use_files" : a.kind === "gap" ? "use_run_with_gap" : null;
        const st = src?.steps;
        const tp = st ? st.map((s) => s.topicKey ?? "") : selTopics.map((t) => t.key);
        const topics = [...new Set(tp.filter(Boolean))];
        const planTopicsKey = selectionKey(topics);
        const evForTopic = wf.ev && wf.ev.topicsKey === planTopicsKey ? wf.ev.reply : null;
        const b = {
          skills: [...new Set(st ? st.map((s) => s.skillId) : selSkills.map((s) => s.id))],
          topics,
          mode: src?.mode ?? wf.mode,
          evidenceOutcome: ev ?? src?.evidenceOutcome ?? evForTopic?.outcome,
        };
        if (a.kind === "start") {
          const tv = a.plan.thesisVersionId ?? undefined;
          const ap = accept || undefined;
          const chain = await V2.startChain(sid, { ...b, thesisVersionId: tv, acceptPrivate: ap });
          if (epochRef.current !== tok) return;
          const key = promptKey(sid);
          const text = readPrompt(cache, key);
          if (text) {
            savePrompt(cache, promptKey(sid, chain.id), text);
            savePrompt(cache, key);
          }
          upCh(chain, true);
        } else {
          const req = { ...b, stepPrompt };
          savePrompt(cache, promptKey(sid), stepPrompt);
          const plan = await V2.planChain(sid, req);
          if (epochRef.current !== tok) return;
          if (a.kind === "rerun" || topicVerRef.current === selVer) {
            put({
              plan: {
                topicsKey: a.kind === "rerun" ? null : planTopicsKey,
                reply: plan,
              },
            });
          }
        }
      }
      shouldNav = true;
    } catch (e: unknown) {
      if (epochRef.current !== tok) return;
      if (!isFailure(e)) {
        console.warn("IQ workflow request failed", e);
        put({ err: "The workflow request could not be completed." });
      } else {
        if (e.chain) upCh(e.chain as V2.ChainReply);
        const er = e.error;
        const chain = a.kind === "continue" ? a.chain : vfCh;
        if (er === "private_figure_warning" && chain) {
          setInspector(undefined);
          put({
            priv: null,
            warning: {
              chain: (e.chain as V2.ChainReply | undefined) ?? chain,
              matchedCount: e.matchedCount ?? 0,
              scanIncomplete: e.scanIncomplete ?? false,
            },
          });
        } else if (er === "label_would_rise" && priv) put({ priv });
        else if (er === "view_first_required" && cid) {
          const missingPoints = (e.missingPoints ?? []) as V2.ViewFirstPoint[];
          put({ vf: { chainId: cid, missingPoints } });
        } else if (
          er === "iq_unavailable" ||
          er === "stopped" ||
          er === "will_not_fit" ||
          isPageMissingFailure(e)
        ) {
          const fb = created ? sessionFromCreated(created) : undefined;
          shouldNav = await applySendFailure(e, tok, fb);
          return;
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
  function handleWfAction(a: WorkflowAction, accept = false) {
    if (a.kind === "warn_send") {
      const warning = wf.warning;
      if (warning) {
        void runWfAct({ kind: "continue", chain: warning.chain }, false, true);
      } else void confirmPrivate();
    } else if (a.kind === "warn_cancel") {
      setPendingPrivate(null);
      setWf((w) => ({ ...w, warning: null }));
    } else if (a.kind === "mode") changeMode(a.mode);
    else if (!wf.busy && !sending && (accept || pendingPrivate === null)) void runWfAct(a, accept);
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
    if (!activeId || stopping) return;
    const token = epochRef.current;
    setStopping(true);
    try {
      const res = await stopAnswer(activeId);
      if (epochRef.current !== token) return;
      if (!res.stopped) {
        setStopping(false);
        setReloadReq((prev) => ({
          id: activeId,
          nonce: prev?.id === activeId ? prev.nonce + 1 : 0,
        }));
      }
    } catch (error: unknown) {
      if (epochRef.current !== token) return;
      setStopping(false);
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
    if (!session || continuing || summarising || running || stopping) return;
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
      setSession((prev) =>
        prev ? { ...prev, rev: reply.rev, lastSeq: Math.max(prev.lastSeq, reply.lastSeq) } : prev,
      );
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
    const pageError =
      failure.error === "iq_unavailable" ||
      isPageMissingFailure(failure) ||
      failure.error === "revision_conflict";
    if (!pageError) return false;
    void applySendFailure(failure, epochRef.current);
    return true;
  }

  function ensureAttachmentSession() {
    const epoch = epochRef.current;
    ensured.current ??= createSession().catch((error: unknown) => {
      if (epochRef.current === epoch) ensured.current = null;
      throw error;
    });
    return ensured.current;
  }
  function handleAttached(id: string) {
    setReloadReq((prev) => ({ id, nonce: (prev?.nonce ?? 0) + 1 }));
    if (id !== session?.id) {
      setJustCreatedId(id);
      navigate(`/iq/s/${encodeURIComponent(id)}`);
    }
    selectInspector("context");
  }
  async function handleWorkbenchError(error: unknown, token: number) {
    console.warn("IQ workbench request failed", error);
    if (epochRef.current !== token) return;
    if (isFailure(error)) {
      const { status, message, reason } = error;
      await applySendFailure({ status, error: error.error, message, reason }, token);
    } else setNotice({ kind: "message", text: "The request could not be completed." });
  }
  async function updateQueue(action?: number | string) {
    if (!session || queueBusy) return;
    const text = typeof action === "string" ? action : null;
    if (text !== null && (!text || !running || stopping || pickedSkills.length)) return;
    const token = epochRef.current;
    setQueueBusy(true);
    try {
      const sid = session.id;
      const topicIds = pickedTopics.map(({ key }) => key);
      const queued = text
        ? (await enqueueMessage(sid, { text, topicIds })).queue
        : typeof action === "number"
          ? await cancelQueued(sid, action)
          : (await resumeQueue(sid)).queue;
      if (epochRef.current !== token) return;
      setSession((prev) => prev && { ...prev, queued });
      if (text) {
        setComposerText((prev) => (prev.trim() === text ? "" : prev));
        updatePickedTopics(() => []);
      }
      handleReload();
    } catch (error: unknown) {
      await handleWorkbenchError(error, token);
    } finally {
      if (epochRef.current === token) setQueueBusy(false);
    }
  }
  function queueAction(action?: number | string) {
    void updateQueue(action);
  }
  function forkFrom(request: ForkRequest) {
    if (!session) return;
    const epoch = epochRef.current;
    void forkSession(session.id, request)
      .then(({ targetSessionId }) => {
        if (epochRef.current === epoch) navigate(`/iq/s/${encodeURIComponent(targetSessionId)}`);
      })
      .catch((error: unknown) => handleWorkbenchError(error, epoch));
  }
  function renameChat(id: string, title: string) {
    setSession((previous) => (previous?.id === id ? { ...previous, title } : previous));
  }
  if (notFound || resource.error) {
    return (
      <div className="p-6">
        <PageNotFound readOnly={readOnly} />
      </div>
    );
  }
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
  if (adminReadNeeded && sessionId)
    return (
      <div className="p-6">
        <AdminRead key={sessionId} sessionId={sessionId} readOnly={readOnly} />
      </div>
    );
  const loading = sessionId !== undefined && !session;
  const locked = continuing || summarising || Boolean(pendingPrivate || wf.priv || wf.warning);
  const activeTopicsKey = selectionKey(pickedTopics.map((t) => t.key));
  const activeEv = wf.ev && wf.ev.topicsKey === activeTopicsKey ? wf.ev.reply : null;
  const activePlan =
    wf.plan && (wf.plan.topicsKey === null || wf.plan.topicsKey === activeTopicsKey)
      ? wf.plan.reply
      : null;
  const ready =
    pickedSkills.length && pickedTopics.length && !locked
      ? { mode: wf.mode, skills: pickedSkills }
      : null;
  const autoTab =
    ready || wf.err || pendingPrivate?.warn || wf.warning || activity === session?.id
      ? "activity"
      : session?.files.length || session?.adminReads.length
        ? "context"
        : null;
  const tab = inspector && inspector.basis === autoTab ? inspector.tab : autoTab;
  function selectInspector(tab: InspectorTab | null = null) {
    setInspector({ basis: autoTab, tab });
  }
  function submit(text: string) {
    const [skill] = pickedSkills;
    const single = pickedSkills.length === 1;
    const topicIds = pickedTopics.map(({ key }) => key);
    if (!skill || (single && topicIds.length <= 1 && isDirectSendEligible(skill))) {
      void sendTurn(text, { topicIds, skillIds: skill ? [skill.id] : [] });
      return;
    }
    selectInspector("activity");
    void runWfAct({ kind: single && skill.mode === "draft_run" ? "draft" : "plan" }, false);
  }
  function paneToggle(label: "Chats" | "Inspector") {
    const chats = label === "Chats";
    return (
      <button
        type="button"
        ref={chats ? undefined : inspectorTrigger}
        className="cs-util-btn"
        aria-controls={chats ? sidebarId : inspectorId}
        aria-expanded={chats ? sidebarOpen : tab !== null}
        onClick={() => {
          if (chats) setSidebar(!sidebarOpen);
          else selectInspector(tab === null ? (autoTab ?? "activity") : null);
        }}
      >
        {label}
      </button>
    );
  }
  const header = (
    <div className="shrink-0 border-b border-border-subtle">
      <header className="flex min-w-0 flex-wrap items-center gap-2 px-4 py-2">
        {paneToggle("Chats")}
        <h1 className="cs-heading font-display text-h4 text-[var(--cs-ink)]">IQ</h1>
        {session && (
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
            {session.title && (
              <SessionTitle
                key={session.id}
                id={session.id}
                title={session.title}
                onRename={(id, title) => {
                  renameChat(id, title);
                  refreshSidebar((value) => value + 1);
                }}
              />
            )}
            <Badge size="sm" color={session.label === "private" ? "warning" : "gray"}>
              {session.label === "private" ? "Private" : "Public"}
            </Badge>
            <BudgetMeter budget={session.budget} />
          </div>
        )}
        {paneToggle("Inspector")}
      </header>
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
      {loading ? (
        <div role="status" aria-label="Loading chat">
          <Skeleton lines={3} />
        </div>
      ) : !session ? (
        <WelcomeState
          onSelectStarter={(prompt, topic) => {
            setComposerText(prompt);
            setCursorPos(prompt.length);
            if (topic)
              updatePickedTopics((prev) => [...prev.filter((p) => p.key !== topic.key), topic]);
          }}
        />
      ) : (
        <MessageList
          viewMode="owner"
          messages={renderedMessages}
          busy={running || stopping || continuing || summarising || wf.busy}
          toolEventsByMessageId={toolEventsByMessageId}
          capabilities={session.capabilities}
          onNavigate={navigate}
          onFork={forkFrom}
          onRetry={(prompt, meta) => {
            void sendTurn(prompt, meta ?? {}, false);
          }}
        />
      )}
      {summarising && (
        <div role="status" className="cs-ops-card flex flex-col gap-1 shadow-none">
          <p className="text-body font-medium text-[var(--cs-ink)]">{SUMMARISING_NOTICE}</p>
        </div>
      )}
      {notice !== null && <RefusalBanner notice={notice} />}
    </div>
  );
  const workflow = (
    <>
      <WorkflowCards
        busy={sending || wf.busy}
        locked={locked || attachment !== null}
        evidence={activeEv}
        plan={activePlan}
        chains={chains}
        runDrafts={runDrafts}
        viewFirstTarget={wf.vf}
        privateWarning={pendingPrivate?.warn ?? wf.warning}
        workflowError={wf.err}
        ready={ready}
        onAction={handleWfAction}
      />
    </>
  );
  const privateActions = (
    <>
      {((pendingPrivate !== null && !pendingPrivate.warn) || wf.priv !== null) && (
        <PrivateCard
          busy={sending || wf.busy}
          onAcceptPrivate={() => {
            if (pendingPrivate !== null && !pendingPrivate.warn) void confirmPrivate();
            else if (wf.priv !== null) handleWfAction(wf.priv, true);
          }}
          onStartSeparate={startSeparateChat}
        />
      )}
      {canContinue && (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            color="secondary"
            isDisabled={continuing || summarising || running || stopping}
            onPress={() => {
              void handleContinue();
            }}
          >
            Continue in a new chat
          </Button>
        </div>
      )}
    </>
  );
  const attachmentProps = attachment
    ? {
        sessionId: session?.id,
        rev: session?.rev,
        droppedFile: attachment === true ? null : attachment,
        onEnsureSession: ensureAttachmentSession,
        onAttached: handleAttached,
        onClose: () => {
          setAttachment(null);
        },
        onNavigate: startSeparateChat,
        onSessionError: handleAttachError,
      }
    : undefined;
  function stop() {
    void stopTurn();
  }
  const dock = (
    <section
      aria-label="Composer"
      className="relative mx-auto grid w-full max-w-3xl shrink-0 gap-2 px-4 py-3"
    >
      <div className="grid gap-2">
        <Composer
          running={running}
          stopping={stopping}
          disabled={locked || sending}
          sendDisabled={wf.busy || attachment !== null}
          value={composerText}
          onChange={setComposerText}
          menuOpen={attachment === null && menuState.open}
          menuListId={menuListId}
          activeOptionId={menuState.activeOptionId}
          onMenuAction={(action) => !attachment && (menuActionRef.current?.(action) ?? false)}
          onSend={submit}
          onCursorChange={setCursorPos}
          pickedSkillCount={pickedSkills.length}
          mode={tab === "activity" && ready ? undefined : wf.mode}
          onModeChange={changeMode}
          onOpenAttach={() => {
            setAttachment((file) => file ?? true);
          }}
          onDropFile={setAttachment}
          attachment={attachmentProps}
          onQueue={session?.capabilities?.queue ? queueAction : undefined}
          queueTray={
            session?.queued
              ? {
                  queue: session.queued,
                  disabled: queueBusy,
                  onCancel: queueAction,
                  onResume: queueAction,
                }
              : undefined
          }
          onStop={session ? stop : undefined}
        />
        <CommandMenus
          listId={menuListId}
          text={composerText}
          cursorPos={cursorPos}
          pickedTopics={pickedTopics}
          pickedSkills={pickedSkills}
          disabled={
            attachment !== null ||
            stopping ||
            locked ||
            sending ||
            (running && !session?.capabilities?.queue)
          }
          actionRef={menuActionRef}
          onMenuStateChange={setMenuState}
          onPick={handlePick}
          onRemove={(kind, k) => {
            if (kind === "skill") setPickedSkills((p) => p.filter((x) => x.id !== k));
            else {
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
  return (
    <div className="flex h-[calc(100dvh-var(--cs-topbar-h))] min-h-96 bg-surface-card">
      <SessionSidebar
        id={sidebarId}
        open={sidebarOpen}
        activeId={activeId}
        session={session}
        refreshKey={sidebarRefresh}
        onRenamed={renameChat}
        onNavigate={navigate}
        onClose={() => {
          setSidebar(false);
        }}
      />
      <div className="flex min-w-0 flex-1 flex-col bg-[var(--cs-surface)]">
        {header}
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4">
          {transcript}
          {privateActions}
          <div ref={scrollEndRef} />
        </div>
        {!loading && dock}
      </div>
      <InspectorPane
        id={inspectorId}
        tab={tab}
        setTab={selectInspector}
        session={session?.adminReads.length ? { ...session, adminReads: [] } : session}
        onActivity={setActivity}
        workflow={workflow}
        files={files}
        onNavigate={navigate}
        onClose={selectInspector}
        returnFocusRef={inspectorTrigger}
      />
      {session && (
        <SessionPoller
          sessionId={session.id}
          lastSeq={session.lastSeq}
          initialToolLastId={savedTools?.at(-1)?.id ?? 0}
          onToolEvents={(events) => {
            setLiveTools((previous) => [...previous, ...events]);
          }}
          onDelta={handleDelta}
          onNotice={handleNotice}
          onReload={handleReload}
          onError={handleEventError}
        />
      )}
    </div>
  );
}
