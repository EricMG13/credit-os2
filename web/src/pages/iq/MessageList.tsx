import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import type { MessageReply } from "./api";
import type { ForkRequest } from "./iq1bApi";
import { CopyTextButton, StructuredBody } from "./StructuredBody";
import { ToolTimeline } from "./ToolTimeline";
import type { MessageListProps } from "./workbenchTypes";

const REPLACED_FLAG = "file replaced";
const TURN = "flex min-w-0 flex-col gap-2 text-[var(--cs-ink)]";
const USER_TURN = "max-w-[85%] self-end rounded-2xl bg-[var(--cs-accent-soft)] px-4 py-3";

function forkActions(sourceMessageId: number, afterEventId?: string) {
  const actions: [string, ForkRequest][] = [
    ["Edit", { kind: "edit", sourceMessageId }],
    ["Regenerate", { kind: "regenerate", sourceMessageId }],
  ];
  if (afterEventId) actions.push(["Branch", { kind: "branch", afterEventId }]);
  return actions;
}

function roleLabel(message: MessageReply) {
  if (message.role === "analyst") return "You";
  if (message.role === "assistant") return "IQ";
  if (message.kind === "opening") return "Summary";
  return "Note";
}

function priorAnalysts(messages: readonly MessageReply[]): Map<number, MessageReply> {
  const priors = new Map<number, MessageReply>();
  let prior: MessageReply | undefined;
  for (const message of messages) {
    if (message.role === "analyst") prior = message;
    else if (message.role === "assistant" && prior) priors.set(message.id, prior);
  }
  return priors;
}

export function MessageList({
  messages,
  busy = false,
  viewMode = "admin-audit",
  toolEventsByMessageId,
  capabilities,
  onRetry,
  onFork,
  onNavigate,
  branchEventIdsByMessageId,
}: MessageListProps & { branchEventIdsByMessageId?: ReadonlyMap<number, string> }) {
  const visible = messages.filter((message) => message.kind !== "summary");
  if (visible.length === 0) return null;
  const owner = viewMode === "owner";
  const fork = owner && capabilities?.fork ? onFork : undefined;
  const priors = priorAnalysts(visible);
  return (
    <ol aria-label="Messages" className="flex min-w-0 flex-col gap-6">
      {visible.map((message) => {
        const cites = !message.draft && message.cites.length > 0 ? message.cites : [];
        const isAnalyst = message.role === "analyst";
        const isAssistant = message.role === "assistant";
        const prior = priors.get(message.id);
        const interrupted = message.state === "interrupted";
        const retry = owner && isAssistant && interrupted && !message.isChainStep && onRetry;
        const prompt = retry ? prior?.body.trim() : undefined;
        const tools = owner && isAssistant ? toolEventsByMessageId?.get(message.id) : undefined;
        const branchEventId = fork ? branchEventIdsByMessageId?.get(message.id) : undefined;
        return (
          <li key={message.id} className={`${TURN} ${isAnalyst ? USER_TURN : "w-full py-2"}`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-caption font-medium text-text-small-strong">
                {roleLabel(message)}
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
            </div>
            {tools && <ToolTimeline events={tools} />}
            {isAssistant ? (
              <StructuredBody body={message.body} viewMode={viewMode} />
            ) : (
              <p className="whitespace-pre-wrap wrap-anywhere text-body">{message.body}</p>
            )}
            {owner && isAssistant && !message.draft && (
              <div className="flex flex-wrap items-center gap-2">
                {message.body && <CopyTextButton text={message.body} />}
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
              </div>
            )}
            {message.flags.includes(REPLACED_FLAG) && (
              <p role="note" className="text-small font-medium text-[var(--color-warning-text)]">
                A file this answer used was replaced
              </p>
            )}
            {cites.length > 0 && (
              <ul
                aria-label="Sources cited"
                className="mt-1 flex flex-col gap-1 border-t border-[var(--cs-border)] pt-2"
              >
                {cites.map(({ source, run, asOf }, index) => {
                  const href = owner && run ? `/report/${encodeURIComponent(run)}` : null;
                  return (
                    <li key={index} className="flex flex-wrap gap-2 text-caption text-tertiary">
                      {href ? (
                        <a
                          href={href}
                          className="wrap-anywhere font-medium text-[var(--cs-accent)] underline"
                          onClick={(event) => {
                            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)
                              return;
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
            )}
          </li>
        );
      })}
    </ol>
  );
}
