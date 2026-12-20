import { useCallback, useMemo, useRef, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Skeleton } from "@/components/gap/Skeleton";
import { PageNotFound } from "../../clean-sheet/RecoveryStates";
import { useResource } from "../connected/useResource";
import {
  createSession,
  getSession,
  sendMessage,
  stopAnswer,
  useEvents,
  type SessionReply,
} from "./api";
import { Composer } from "./Composer";
import { MessageList } from "./MessageList";

type DeltaChunk = { seq: number; messageId: number; body: string };
type ChatMessage = SessionReply["messages"][number];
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

function SessionPoller(p: {
  sessionId: string;
  lastSeq: number;
  onDelta: (seq: number, messageId: number, body: string) => void;
  onReload: () => void;
  onError: () => void;
}) {
  useEvents(p.sessionId, p.lastSeq, {
    onEvent: (ev) => {
      if (ev.kind === "delta" && ev.messageId !== null) p.onDelta(ev.seq, ev.messageId, ev.body);
    },
    onReload: p.onReload,
    onError: p.onError,
  });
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
  const createdIdRef = useRef<string | null>(null);
  const [prevSessionId, setPrevSessionId] = useState(sessionId);
  const [session, setSession] = useState<SessionReply | null>(null);
  const [syncedValue, setSyncedValue] = useState<SessionReply | null>(null);
  const [deltas, setDeltas] = useState<readonly DeltaChunk[]>([]);
  const [sending, setSending] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [composerText, setComposerText] = useState("");
  const [actionFailed, setActionFailed] = useState(false);
  const [reloadReq, setReloadReq] = useState<{ id: string; nonce: number } | null>(() =>
    sessionId ? { id: sessionId, nonce: 0 } : null,
  );

  if (prevSessionId !== sessionId) {
    setPrevSessionId(sessionId);
    if (!sessionId || sessionId !== createdIdRef.current) {
      createdIdRef.current = null;
      setSession(null);
      setSyncedValue(null);
      setDeltas([]);
      setSending(false);
      setStopping(false);
      setActionFailed(false);
      setReloadReq(sessionId ? { id: sessionId, nonce: 0 } : null);
    }
  }

  const loadSession = useCallback(
    () => (reloadReq ? getSession(reloadReq.id) : Promise.resolve(null)),
    [reloadReq],
  );
  const resource = useResource(loadSession, { keepPreviousValue: true });
  const loaded = resource.value;
  if (loaded && loaded !== syncedValue) {
    setSyncedValue(loaded);
    setSession(loaded);
    setDeltas((prev) => prev.filter((item) => item.seq > loaded.lastSeq));
    if (!loaded.messages.some((msg) => msg.draft)) setStopping(false);
  }

  const activeId = session?.id ?? sessionId;
  const running = sending || (session?.messages.some((msg) => msg.draft) ?? false);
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

  const handleDelta = useCallback((seq: number, messageId: number, body: string) => {
    setDeltas((prev) =>
      prev.some((i) => i.seq === seq) ? prev : [...prev, { seq, messageId, body }],
    );
  }, []);
  const handleReload = useCallback(() => {
    if (activeId) setReloadReq((prev) => ({ id: activeId, nonce: (prev?.nonce ?? 0) + 1 }));
  }, [activeId]);
  const handleEventError = useCallback(() => {
    setActionFailed(true);
  }, []);

  async function sendTurn(text: string) {
    setSending(true);
    try {
      let targetId = session?.id;
      let rev = session?.rev;
      let label = session?.label ?? "public";
      const existing = session?.messages ?? [];
      if (!targetId || rev === undefined) {
        const created = await createSession();
        targetId = created.id;
        rev = created.rev;
        label = created.label;
        createdIdRef.current = created.id;
        navigate(`/iq/s/${encodeURIComponent(created.id)}`);
      }
      const sent = await sendMessage(targetId, { rev, text });
      setComposerText("");
      setSession({
        id: targetId,
        label,
        state: "open",
        rev: sent.rev,
        lastSeq: Math.max(session?.lastSeq ?? 0, sent.lastSeq),
        messages: [
          ...existing,
          makeTurn(-sent.messageId, existing.length + 1, "analyst", text, false),
          makeTurn(sent.messageId, existing.length + 2, "assistant", "", true),
        ],
        files: session?.files ?? [],
        budget: session?.budget ?? EMPTY_BUDGET,
        adminReads: session?.adminReads ?? [],
      });
    } catch (error: unknown) {
      console.warn("IQ chat request failed", error);
      setActionFailed(true);
    } finally {
      setSending(false);
    }
  }

  async function stopTurn() {
    if (!activeId || stopping) return;
    setStopping(true);
    try {
      await stopAnswer(activeId);
    } catch (error: unknown) {
      console.warn("IQ stop failed", error);
      setStopping(false);
      setActionFailed(true);
    }
  }

  if (actionFailed || resource.error) return <PageNotFound readOnly={readOnly} />;
  if (sessionId && !session) {
    return (
      <div role="status" aria-label="Loading chat" className="cs-ops-page mx-auto w-full max-w-4xl">
        <Skeleton lines={3} />
      </div>
    );
  }

  return (
    <div className="cs-ops-page mx-auto w-full max-w-4xl gap-6">
      <header className="cs-ops-header items-center">
        <h1 className="cs-heading font-display text-h1 text-[var(--cs-ink)]">IQ</h1>
        {session && (
          <Badge size="sm" color={session.label === "private" ? "warning" : "gray"}>
            {session.label === "private" ? "Private" : "Public"}
          </Badge>
        )}
      </header>
      {session && renderedMessages.length > 0 && <MessageList messages={renderedMessages} />}
      <Composer
        running={running}
        stopping={stopping}
        value={composerText}
        onChange={setComposerText}
        onSend={(text) => {
          void sendTurn(text);
        }}
        onStop={
          session
            ? () => {
                void stopTurn();
              }
            : undefined
        }
      />
      {session && (
        <SessionPoller
          sessionId={session.id}
          lastSeq={session.lastSeq}
          onDelta={handleDelta}
          onReload={handleReload}
          onError={handleEventError}
        />
      )}
    </div>
  );
}
