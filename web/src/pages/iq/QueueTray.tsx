import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import type { QueueTrayProps } from "./workbenchTypes";

const PAUSE_REASONS = new Map([
  ["stopped", "The answer was stopped."],
  ["capped", "The answer reached its limit."],
  ["failed", "The answer ended with an error."],
  ["interrupted", "The previous answer was interrupted."],
]);

export function QueueTray({ queue, disabled, onCancel, onResume }: QueueTrayProps) {
  if (!queue.items.length && !queue.paused) return null;

  const items = [...queue.items].sort((a, b) => a.position - b.position);
  return (
    <section
      aria-label="Queued follow-ups"
      className="mb-2 grid gap-2 rounded-xl border border-border-subtle bg-surface-raised p-2"
    >
      {queue.paused && (
        <div className="flex flex-wrap items-center gap-2">
          <p role="status" className="flex flex-wrap items-center gap-2 text-small">
            <Badge size="sm" color="warning">
              Queue paused
            </Badge>
            {queue.pauseCause === null
              ? "Resume to send queued follow-ups."
              : (PAUSE_REASONS.get(queue.pauseCause) ?? "A follow-up could not be sent.")}
          </p>
          <Button size="sm" color="secondary" isDisabled={disabled} onPress={onResume}>
            Resume queue
          </Button>
        </div>
      )}
      {items.length > 0 && (
        <ol className="grid max-h-36 gap-1 overflow-y-auto">
          {items.map((item) => (
            <li key={item.id} className="flex items-center justify-between gap-2">
              <span className="min-w-0 truncate text-small" title={item.body}>
                {item.body}
              </span>
              <Button
                size="sm"
                color="tertiary"
                isDisabled={disabled}
                aria-label={`Cancel follow-up ${String(item.position)}`}
                onPress={() => {
                  onCancel(item.id);
                }}
              >
                Cancel
              </Button>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
