import { AlertCircle } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { isRefusedTurn, type MessageReply, type TranscriptEntry } from "./api";
import { UNAVAILABLE } from "./eventReducer";
import type { ForkRequest } from "./iq1bApi";
import { COULD_NOT_SEND } from "./selectionAdapter";
import { CopyTextButton, StructuredBody } from "./StructuredBody";
import { GrillStepDetails, ToolTimeline, type GrillAnswerBinding } from "./ToolTimeline";
import type { MessageListProps, ProvenancePill } from "./workbenchTypes";

const REPLACED_FLAG = "file replaced";
const TURN = "flex min-w-0 flex-col gap-2 text-text-primary";
const USER_TURN =
  "ms-auto w-fit max-w-[85%] rounded-lg border border-border-subtle bg-surface-subtle px-4 py-3";
const MODEL_TURN = "w-full max-w-[74ch] rounded-lg bg-surface-card px-4 py-3 tabular-nums";
const DEFERRED_TURN = "[content-visibility:auto] [contain-intrinsic-size:auto_12rem]";
const ACTION_BAR =
  "flex flex-wrap items-center gap-2 border-t border-border-subtle pt-2 " +
  "[&>button]:min-h-8 [&>button]:min-w-8";
const PILL = "inline-flex items-center justify-center rounded-full px-3 text-caption font-medium";
const PILL_BUTTON =
  "min-h-8 min-w-8 outline-focus focus-visible:outline-2 focus-visible:outline-solid " +
  "focus-visible:outline-offset-2 cursor-pointer hover:underline";
const PROVENANCE = {
  Cited: "bg-pastel-blue-fill text-pastel-blue-ink",
  Derived: "bg-pastel-violet-fill text-pastel-violet-ink",
  Analyst: "bg-pastel-teal-fill text-pastel-teal-ink",
};

interface TranscriptProps extends MessageListProps<TranscriptEntry> {
  branchEventIdsByMessageId?: ReadonlyMap<number, string>;
  onPillClick?: (pill: ProvenancePill) => void;
  onCopyMessage?: (messageId: string, text: string) => void;
  onPromoteToNote?: (messageId: string, text: string) => void;
  onKeepToNote?: (messageId: number) => void;
  provenanceByMessage?: Readonly<Record<string, readonly ProvenancePill[]>>;
  hasUncheckedProseByMessage?: Readonly<Record<string, boolean>>;
  needsReview?: ReadonlySet<number>;
  withheldMessageIds?: ReadonlySet<number>;
  grillAnswers?: ReadonlyMap<number, GrillAnswerBinding>;
  issuerNames?: Readonly<Record<string, string>>;
}

function MessageProvenance({
  pills,
  unchecked,
  owner,
  onPillClick,
}: {
  pills?: readonly ProvenancePill[];
  unchecked?: boolean;
  owner: boolean;
  onPillClick?: TranscriptProps["onPillClick"];
}) {
  const knownPills = pills?.filter((pill) => Object.hasOwn(PROVENANCE, pill.kind));
  if (!knownPills?.length && !unchecked) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      {knownPills?.map((pill) => {
        const badgeClass = `${PILL} ${PROVENANCE[pill.kind]}`;
        return owner && onPillClick ? (
          <button
            key={pill.id}
            type="button"
            className={`${badgeClass} ${PILL_BUTTON}`}
            onClick={() => {
              onPillClick(pill);
            }}
          >
            {pill.kind}
          </button>
        ) : (
          <span key={pill.id} className={`${badgeClass} py-1`}>
            {pill.kind}
          </span>
        );
      })}
      {unchecked && (
        <span className={`${PILL} bg-pastel-amber-fill py-1 text-pastel-amber-ink`}>
          Analyst prose — unchecked
        </span>
      )}
    </div>
  );
}

function forkActions(sourceMessageId: number, afterEventId?: string) {
  const actions: [string, ForkRequest][] = [
    ["Edit", { kind: "edit", sourceMessageId }],
    ["Regenerate", { kind: "regenerate", sourceMessageId }],
  ];
  if (afterEventId) actions.push(["Branch", { kind: "branch", afterEventId }]);
  return actions;
}

function roleLabel(message: MessageReply, assistantLabel: string) {
  if (message.role === "analyst") return "You";
  if (message.role === "assistant") return assistantLabel;
  if (message.kind === "opening") return "Summary";
  return "Note";
}

function priorAnalysts(messages: readonly TranscriptEntry[]): Map<number, MessageReply> {
  const priors = new Map<number, MessageReply>();
  let prior: MessageReply | undefined;
  for (const message of messages) {
    if (isRefusedTurn(message)) prior = undefined;
    else if (message.role === "analyst") prior = message;
    else if (message.role === "assistant" && prior) priors.set(message.id, prior);
  }
  return priors;
}

function MessageSources({
  cites,
  owner,
  onNavigate,
}: {
  cites: MessageReply["cites"];
  owner: boolean;
  onNavigate?: MessageListProps["onNavigate"];
}) {
  if (!cites.length) return null;
  return (
    <ul
      aria-label="Sources cited"
      className="flex flex-col gap-1 border-t border-border-subtle pt-2"
    >
      {cites.map(({ source, run, asOf }, index) => {
        const href = owner && run ? `/report/${encodeURIComponent(run)}` : null;
        return (
          <li
            key={index}
            className="flex flex-wrap items-center gap-2 text-caption text-text-small-strong"
          >
            {href ? (
              <a
                href={href}
                className="inline-flex min-h-8 min-w-8 items-center wrap-anywhere
                  font-medium text-text-link underline"
                onClick={(event) => {
                  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                  if (!onNavigate) return;
                  event.preventDefault();
                  onNavigate(href);
                }}
              >
                {source}
              </a>
            ) : (
              <span className="wrap-anywhere font-medium">{source}</span>
            )}
            {run && <span className="wrap-anywhere">{run}</span>}
            {asOf && <span>{asOf}</span>}
          </li>
        );
      })}
    </ul>
  );
}

export function MessageList({
  messages,
  busy = false,
  viewMode = "admin-audit",
  assistantLabel = "Credit OS",
  toolEventsByMessageId,
  evidenceBreakdowns,
  capabilities,
  onRetry,
  onFork,
  onNavigate,
  branchEventIdsByMessageId,
  onPillClick,
  onCopyMessage,
  onPromoteToNote,
  onKeepToNote,
  provenanceByMessage,
  hasUncheckedProseByMessage,
  needsReview,
  withheldMessageIds,
  grillAnswers,
  issuerNames,
}: TranscriptProps) {
  const visible = messages.filter(
    (message) => isRefusedTurn(message) || message.kind !== "summary",
  );
  if (visible.length === 0) return null;
  const owner = viewMode === "owner";
  const fork = owner && capabilities?.fork ? onFork : undefined;
  const priors = priorAnalysts(visible);
  return (
    <ol aria-label="Messages" className="flex min-w-0 flex-col gap-6">
      {visible.map((message, index) => {
        if (isRefusedTurn(message))
          return (
            <li key={message.id} className="min-w-0">
              <p
                role="status"
                aria-live="polite"
                className="inline-flex items-center gap-2 rounded-lg border border-border-subtle
                  bg-surface-subtle px-3 py-2 text-small text-text-small-strong"
              >
                <AlertCircle aria-hidden="true" className="size-4 shrink-0 text-pastel-amber-ink" />
                {COULD_NOT_SEND}
              </p>
            </li>
          );
        const messageId = String(message.id);
        const isAnalyst = message.role === "analyst";
        const isAssistant = message.role === "assistant";
        const withheld =
          Boolean(message.withheld) ||
          message.typedResult?.available === false ||
          message.typedResults?.some((result) => !result.available) ||
          withheldMessageIds?.has(message.id);
        const grill =
          !withheld &&
          isAssistant &&
          message.isChainStep &&
          !message.draft &&
          message.state === "complete"
            ? grillAnswers?.get(message.id)
            : undefined;
        const surface = isAnalyst ? USER_TURN : isAssistant ? MODEL_TURN : "w-full py-2";
        // Keep the opening exchange and the latest exchange eager for both transcript entry points.
        const deferred = isAssistant && index >= 2 && index < visible.length - 2;
        const prior = priors.get(message.id);
        const interrupted = message.state === "interrupted";
        const retry = owner && isAssistant && interrupted && !message.isChainStep && onRetry;
        const prompt = retry ? prior?.body.trim() : undefined;
        const tools =
          owner && isAssistant && !withheld ? toolEventsByMessageId?.get(message.id) : undefined;
        const branchEventId = fork ? branchEventIdsByMessageId?.get(message.id) : undefined;
        const showActions =
          owner &&
          isAssistant &&
          !withheld &&
          !message.draft &&
          (message.body || prompt || (fork && prior));
        return (
          <li key={message.id} className="min-w-0">
            <article className={`${TURN} ${surface}${deferred ? ` ${DEFERRED_TURN}` : ""}`}>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-caption font-medium text-text-small-strong">
                  {roleLabel(message, assistantLabel)}
                </span>
                {message.draft && (
                  <Badge size="sm" color="sky">
                    Draft
                  </Badge>
                )}
                {interrupted && (
                  <Badge size="sm" color="warning">
                    Interrupted
                  </Badge>
                )}
                {!withheld && needsReview?.has(message.id) && (
                  <span title="A source changed since this answer">
                    <Badge size="sm" color="warning">
                      Needs review
                    </Badge>
                  </span>
                )}
              </div>
              {grill && <GrillStepDetails {...grill} issuerNames={issuerNames} />}
              {tools && <ToolTimeline events={tools} evidenceBreakdowns={evidenceBreakdowns} />}
              {withheld ? (
                <div className="grid gap-1">
                  <p className="text-body">{UNAVAILABLE}</p>
                  <p className="text-small text-text-small-strong">
                    Access to an underlying source was removed.
                  </p>
                </div>
              ) : isAssistant ? (
                <StructuredBody body={message.body} viewMode={viewMode} />
              ) : (
                <p className="whitespace-pre-wrap wrap-anywhere text-body">{message.body}</p>
              )}
              {isAssistant && !withheld && (
                <MessageProvenance
                  pills={provenanceByMessage?.[messageId]}
                  unchecked={hasUncheckedProseByMessage?.[messageId]}
                  owner={owner}
                  onPillClick={onPillClick}
                />
              )}
              {!withheld && message.flags.includes(REPLACED_FLAG) && (
                <p role="note" className="text-small font-medium text-warning-text">
                  A file this answer used was replaced
                </p>
              )}
              {!withheld && !message.draft && (
                <MessageSources cites={message.cites} owner={owner} onNavigate={onNavigate} />
              )}
              {showActions ? (
                <footer className={ACTION_BAR}>
                  {message.body &&
                    (onCopyMessage ? (
                      <Button
                        type="button"
                        size="sm"
                        color="tertiary"
                        onPress={() => {
                          onCopyMessage(messageId, message.body);
                        }}
                      >
                        Copy
                      </Button>
                    ) : (
                      <CopyTextButton text={message.body} />
                    ))}
                  {message.body && onPromoteToNote && (
                    <Button
                      type="button"
                      size="sm"
                      color="tertiary"
                      onPress={() => {
                        onPromoteToNote(messageId, message.body);
                      }}
                    >
                      Add to note
                    </Button>
                  )}
                  {onKeepToNote &&
                    message.kind === "turn" &&
                    message.state === "complete" &&
                    message.body.trim() && (
                      <Button
                        type="button"
                        size="sm"
                        color="tertiary"
                        onPress={() => {
                          onKeepToNote(message.id);
                        }}
                      >
                        Keep to note
                      </Button>
                    )}
                  {retry && prompt && (
                    <Button
                      size="sm"
                      color="secondary"
                      isDisabled={busy}
                      onPress={() => {
                        retry(prompt, {
                          topicIds: message.pins.map(({ key }) => key),
                          skillIds: message.skillIds,
                          skillTopicId: message.skillTopicId,
                        });
                      }}
                    >
                      Retry
                    </Button>
                  )}
                  {fork &&
                    prior &&
                    forkActions(prior.id, branchEventId).map(([label, req]) => (
                      <Button
                        key={label}
                        size="sm"
                        color="tertiary"
                        isDisabled={busy}
                        onPress={() => {
                          fork(req);
                        }}
                      >
                        {label}
                      </Button>
                    ))}
                </footer>
              ) : null}
            </article>
          </li>
        );
      })}
    </ol>
  );
}
