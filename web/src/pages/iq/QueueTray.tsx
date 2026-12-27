import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { useLayoutEffect, useRef, useState } from "react";
import type { QueueTrayProps } from "./workbenchTypes";

const PAUSE_REASONS = new Map([
  ["stopped", "The answer was stopped."],
  ["capped", "The answer reached its limit."],
  ["failed", "The answer ended with an error."],
  ["interrupted", "The previous answer was interrupted."],
]);

type Drafts = {
  drafts: ReadonlyMap<number, string>;
  onDraftChange: (id: number, text: string | null) => void;
};

type Props = QueueTrayProps & { editor?: Drafts };

function QueueRow({
  item,
  disabled,
  onCancel,
  onEdit,
  editor,
}: Pick<QueueTrayProps, "disabled" | "onCancel" | "onEdit"> & {
  item: QueueTrayProps["queue"]["items"][number];
  editor?: Drafts;
}) {
  const [localDraft, setLocalDraft] = useState<string | null>(null);
  const draft = editor ? (editor.drafts.get(item.id) ?? null) : localDraft;
  function setDraft(text: string | null) {
    if (editor) editor.onDraftChange(item.id, text);
    else setLocalDraft(text);
  }
  const row = useRef<HTMLLIElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const editButton = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  const editing = draft !== null && onEdit !== undefined;
  useLayoutEffect(() => {
    if (editing) field.current?.focus();
    else if (restoreFocus.current) {
      restoreFocus.current = false;
      const button = editButton.current;
      (button && !button.disabled ? button : row.current)?.focus();
    }
  }, [editing]);
  const position = String(item.position);
  if (draft !== null && onEdit) {
    const valid = draft.trim() && !draft.includes("\0") && Array.from(draft).length <= 32_000;
    return (
      <li>
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (!disabled && valid)
              void onEdit(item.id, draft).then((saved) => {
                if (saved) setDraft(null);
              });
          }}
        >
          <textarea
            ref={field}
            aria-label={`Edit follow-up ${position}`}
            className="min-w-0 flex-1 rounded-md border border-border-control bg-surface-card px-2 py-1 text-small focus-visible:outline-2 focus-visible:outline-focus"
            disabled={disabled}
            rows={2}
            value={draft}
            onChange={(event) => {
              setDraft(event.target.value);
            }}
          />
          <Button size="sm" type="submit" isDisabled={disabled || !valid}>
            Save
          </Button>
          <Button
            size="sm"
            color="tertiary"
            isDisabled={disabled}
            onPress={() => {
              setDraft(null);
            }}
          >
            Cancel
          </Button>
        </form>
      </li>
    );
  }
  return (
    <li ref={row} tabIndex={-1} className="flex items-center justify-between gap-2">
      <span className="min-w-0 flex-1 truncate text-small" title={item.body}>
        {item.body}
      </span>
      {onEdit && (
        <Button
          ref={editButton}
          size="sm"
          color="secondary"
          isDisabled={disabled}
          aria-label={`Edit follow-up ${position}`}
          onPress={() => {
            restoreFocus.current = true;
            setDraft(item.body);
          }}
        >
          Edit
        </Button>
      )}
      <Button
        size="sm"
        color="tertiary"
        className="border border-border-subtle text-error-text hover:bg-error-fill"
        isDisabled={disabled}
        aria-label={`Cancel follow-up ${position}`}
        onPress={() => {
          onCancel(item.id);
        }}
      >
        Cancel
      </Button>
    </li>
  );
}

export function QueueTray({ queue, disabled, onCancel, onEdit, onResume, editor }: Props) {
  if (!queue.items.length && !queue.paused) return null;

  const items = [...queue.items].sort((a, b) => a.position - b.position);
  return (
    <section
      aria-label="Queued follow-ups"
      className="mb-1 grid gap-2 rounded-xl border border-border-subtle bg-surface-raised p-2"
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
            <QueueRow
              key={item.id}
              item={item}
              disabled={disabled}
              onCancel={onCancel}
              onEdit={onEdit}
              editor={editor}
            />
          ))}
        </ol>
      )}
    </section>
  );
}
