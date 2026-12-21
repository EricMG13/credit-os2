import { Fragment } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import type { SessionReply } from "./api";

type ChatMessage = SessionReply["messages"][number];

const REPLACED_FLAG = "file replaced";

function roleLabel(message: ChatMessage) {
  if (message.role === "analyst") return "You";
  if (message.role === "assistant") return "IQ";
  if (message.kind === "opening") return "Summary";
  return "Note";
}

function precedingPrompt(messages: readonly ChatMessage[], index: number): string | null {
  for (let pos = index - 1; pos >= 0; pos -= 1) {
    const prior = messages[pos];
    if (prior?.role === "analyst") return prior.body.trim() || null;
  }
  return null;
}

export function MessageList({
  messages,
  busy = false,
  onRetry,
}: {
  messages: readonly ChatMessage[];
  busy?: boolean;
  onRetry?: (prompt: string) => void;
}) {
  const visible = messages.filter((message) => message.kind !== "summary");
  if (visible.length === 0) return null;
  return (
    <ol aria-label="Messages" className="flex flex-col gap-4">
      {visible.map((message, messageIndex) => {
        const cites = !message.draft && message.cites.length > 0 ? message.cites : [];
        const interrupted = message.state === "interrupted";
        const retryPrompt = interrupted && onRetry ? precedingPrompt(visible, messageIndex) : null;
        return (
          <li key={message.id} className="cs-ops-card flex flex-col gap-2 shadow-none">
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
            <p className="whitespace-pre-wrap wrap-anywhere text-body text-[var(--cs-ink)]">
              {message.body}
            </p>
            {retryPrompt !== null && onRetry && (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  color="secondary"
                  isDisabled={busy}
                  onPress={() => {
                    onRetry(retryPrompt);
                  }}
                >
                  Retry
                </Button>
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
                {cites.map((cite, index) => (
                  <li
                    key={`${cite.source}-${cite.run ?? ""}-${cite.asOf ?? ""}-${String(index)}`}
                    className="flex flex-wrap items-center gap-x-2 gap-y-1 text-caption text-text-small-strong"
                  >
                    <span className="min-w-0 wrap-anywhere font-medium text-[var(--cs-ink)]">
                      {cite.source}
                    </span>
                    {[cite.run, cite.asOf].map((part, index) =>
                      part ? (
                        <Fragment key={`${String(index)}-${part}`}>
                          <span aria-hidden="true">·</span>
                          <span>{part}</span>
                        </Fragment>
                      ) : null,
                    )}
                  </li>
                ))}
              </ul>
            )}
          </li>
        );
      })}
    </ol>
  );
}
