import { useEffect, useId, useState } from "react";
import { Label, TextArea, TextField } from "react-aria-components";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { CleanEmptyState, CleanErrorState, InlineLimitation } from "../../clean-sheet/Limitations";
import { PageNotFound } from "../../clean-sheet/RecoveryStates";
import { createMemory, editMemory, Iq1bError, listMemory, removeMemory } from "./iq1bApi";
import type { IqLabel, MemoryRow } from "./iq1bApi";

const PRIVATE_BANNER = "Private memory exists and is not loaded in a public chat";
const CONFLICT_NOTICE = "This memory changed elsewhere and has been reloaded.";
const BOX_CLS =
  "w-full resize-y rounded-[var(--cs-radius-control)] border border-[var(--cs-border-control)] " +
  "bg-[var(--cs-surface)] px-3 py-2 text-body text-[var(--cs-ink)] " +
  "focus:border-[var(--cs-accent)] focus:outline-none";

type LoadState =
  | { status: "loading" }
  | { status: "error"; message: string; retryable: boolean }
  | { status: "ready"; rows: MemoryRow[]; privatePartExists: boolean };
type EditDraft = { id: number; rev: number; text: string; isPrivate: boolean };
type Notice = { kind: "conflict" | "added" | "error"; text: string } | null;

const MEMORY_LABELS = [
  ["public", "Public"],
  ["private", "Private"],
] as const;

const readyState = (rows: MemoryRow[]): LoadState => ({
  status: "ready",
  rows,
  privatePartExists: rows.some((row) => row.label === "private"),
});

function MemoryRowCard(p: {
  row: MemoryRow;
  draft: EditDraft | null;
  disabled: boolean;
  onDraft: (next: EditDraft | null) => void;
  onSave: () => void;
  onRemove: () => void;
}) {
  const { row, draft, disabled, onDraft } = p;
  const start = () => {
    onDraft({ id: row.id, rev: row.rev, text: row.text, isPrivate: row.label === "private" });
  };
  const stop = () => {
    onDraft(null);
  };
  return (
    <li className="cs-ops-card flex flex-col gap-3 shadow-none">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Badge size="sm" color={row.label === "private" ? "warning" : "gray"}>
          {row.label === "private" ? "Private" : "Public"}
        </Badge>
        <div className="flex items-center gap-2">
          {!draft && (
            <Button size="sm" color="secondary" isDisabled={disabled} onPress={start}>
              Edit
            </Button>
          )}
          <Button size="sm" color="secondary" isDisabled={disabled} onPress={p.onRemove}>
            Remove
          </Button>
        </div>
      </div>
      {draft ? (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            p.onSave();
          }}
        >
          <TextField
            value={draft.text}
            isDisabled={disabled}
            onChange={(text) => {
              onDraft({ ...draft, text });
            }}
            className="flex flex-col gap-1.5"
          >
            <Label className="text-sm font-medium text-text-small-strong">Memory text</Label>
            <TextArea rows={3} className={BOX_CLS} />
          </TextField>
          {row.label === "public" && (
            <label className="inline-flex min-h-8 items-center gap-2 text-small">
              <input
                type="checkbox"
                checked={draft.isPrivate}
                disabled={disabled}
                onChange={(e) => {
                  onDraft({ ...draft, isPrivate: e.target.checked });
                }}
              />
              <span>Mark as private</span>
            </label>
          )}
          <div className="flex flex-wrap items-center justify-end gap-2">
            <Button size="sm" color="secondary" isDisabled={disabled} onPress={stop}>
              Cancel
            </Button>
            <Button size="sm" type="submit" isDisabled={disabled}>
              Save
            </Button>
          </div>
        </form>
      ) : (
        <p className="whitespace-pre-wrap wrap-anywhere text-body text-[var(--cs-ink)]">
          {row.text}
        </p>
      )}
    </li>
  );
}

export function Memory({ readOnly = false }: { readOnly?: boolean }) {
  const [nonce, setNonce] = useState(0);
  const [loadState, setLoadState] = useState<LoadState>({ status: "loading" });
  const [editing, setEditing] = useState<EditDraft | null>(null);
  const [newText, setNewText] = useState("");
  const [newLabel, setNewLabel] = useState<IqLabel>("public");
  const [busy, setBusy] = useState(false);
  const [reloading, setReloading] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const privacyHintId = useId();
  const mutationDisabled = busy || reloading;
  const canAdd = !mutationDisabled && newText.trim() !== "";

  useEffect(() => {
    if (readOnly) return;
    const controller = new AbortController();
    void listMemory(controller.signal).then(
      (reply) => {
        if (controller.signal.aborted) return;
        setLoadState({ status: "ready", ...reply });
        setReloading(false);
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        const retryable = !(error instanceof Iq1bError && error.error === "iq_unavailable");
        const message = error instanceof Error ? error.message : "Memory could not be loaded.";
        setLoadState({ status: "error", message, retryable });
        setReloading(false);
      },
    );
    return () => {
      controller.abort();
    };
  }, [nonce, readOnly]);

  const reload = () => {
    setReloading(true);
    setNonce((value) => value + 1);
  };
  const patchRows = (fn: (rows: MemoryRow[]) => MemoryRow[]) => {
    setLoadState((prev) => (prev.status === "ready" ? readyState(fn(prev.rows)) : prev));
  };

  async function addMemory() {
    if (!canAdd) return;
    setBusy(true);
    setNotice(null);
    try {
      const created = await createMemory({ text: newText, label: newLabel });
      patchRows((rows) => [created, ...rows.filter(({ id }) => id !== created.id)]);
      setNewText("");
      setNewLabel("public");
      setNotice({ kind: "added", text: "Memory added." });
    } catch (error: unknown) {
      const detail = error instanceof Iq1bError ? error.message : "Please try again.";
      setNotice({ kind: "error", text: `Could not add memory. ${detail}` });
    } finally {
      setBusy(false);
    }
  }

  async function runMutation(fallback: string, task: () => Promise<void>) {
    if (mutationDisabled) return;
    setBusy(true);
    setNotice(null);
    try {
      await task();
    } catch (error: unknown) {
      if (!(error instanceof Iq1bError)) {
        setNotice({ kind: "error", text: error instanceof Error ? error.message : fallback });
      } else if (error.error === "revision_conflict" || error.status === 404) {
        const conflict = error.error === "revision_conflict";
        const text = conflict ? CONFLICT_NOTICE : error.message;
        setNotice({ kind: conflict ? "conflict" : "error", text });
        setEditing(null);
        reload();
      } else {
        setNotice({ kind: "error", text: error.message });
      }
    } finally {
      setBusy(false);
    }
  }

  function saveEdit(row: MemoryRow, draft: EditDraft) {
    const label = row.label === "public" && draft.isPrivate ? ("private" as const) : undefined;
    const body = { rev: draft.rev, text: draft.text, ...(label ? { label } : {}) };
    void runMutation("Could not save memory.", async () => {
      const updated = await editMemory(row.id, body);
      patchRows((rows) => rows.map((item) => (item.id === updated.id ? updated : item)));
      setEditing(null);
    });
  }

  function removeRow(row: MemoryRow) {
    void runMutation("Could not remove memory.", async () => {
      await removeMemory(row.id, row.rev);
      patchRows((rows) => rows.filter((item) => item.id !== row.id));
      if (editing?.id === row.id) setEditing(null);
    });
  }

  if (readOnly) return <PageNotFound readOnly={readOnly} />;
  if (loadState.status !== "ready") {
    return (
      <div className="cs-ops-page mx-auto w-full max-w-4xl">
        {loadState.status === "loading" ? (
          <div role="status" aria-label="Loading memory">
            <Skeleton lines={3} />
          </div>
        ) : (
          <CleanErrorState
            title="Memory could not be loaded."
            description={loadState.message}
            onRetry={loadState.retryable ? reload : undefined}
          />
        )}
      </div>
    );
  }

  const hasActiveEdit = editing !== null && loadState.rows.some((row) => row.id === editing.id);
  const header = (
    <header className="cs-ops-header items-center">
      <h1 className="cs-heading font-display text-h1 text-[var(--cs-ink)]">Memory</h1>
      <a href="/iq" className="cs-quiet-link">
        Back to IQ chat
      </a>
    </header>
  );
  return (
    <div className="cs-ops-page mx-auto w-full max-w-4xl gap-6">
      {header}
      {loadState.privatePartExists && (
        <InlineLimitation tone="warning" role="status" ariaLabel="Private memory notice">
          {PRIVATE_BANNER}
        </InlineLimitation>
      )}
      {notice?.kind === "conflict" && (
        <InlineLimitation tone="warning" role="status" ariaLabel="Revision conflict notice">
          {notice.text}
        </InlineLimitation>
      )}
      {notice?.kind === "error" && (
        <p role="alert" className="text-small font-medium text-[var(--color-error-text)]">
          {notice.text}
        </p>
      )}
      {notice?.kind === "added" && (
        <p role="status" className="text-small text-text-small-strong">
          {notice.text}
        </p>
      )}
      {!hasActiveEdit && (
        <form
          aria-label="Add memory"
          className="cs-ops-card flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            void addMemory();
          }}
        >
          <TextField
            value={newText}
            isDisabled={mutationDisabled}
            onChange={setNewText}
            className="flex flex-col gap-1.5"
          >
            <Label className="text-sm font-medium text-text-small-strong">New memory</Label>
            <TextArea
              rows={3}
              placeholder="Enter a preference for IQ, such as how to report net leverage."
              className={BOX_CLS}
            />
          </TextField>
          <fieldset disabled={mutationDisabled} aria-describedby={privacyHintId}>
            <legend className="text-sm font-medium text-text-small-strong">Memory label</legend>
            <div className="flex flex-wrap gap-x-4">
              {MEMORY_LABELS.map(([value, label]) => (
                <label key={value} className="inline-flex min-h-8 items-center gap-2 text-small">
                  <input
                    type="radio"
                    name="new-memory-label"
                    value={value}
                    checked={newLabel === value}
                    className="accent-[var(--cs-accent)]"
                    onChange={() => {
                      setNewLabel(value);
                    }}
                  />
                  {label}
                </label>
              ))}
            </div>
            <p id={privacyHintId} className="text-small text-text-small-strong">
              Private memories load only in private chats.
            </p>
          </fieldset>
          <div className="flex justify-end">
            <Button type="submit" isDisabled={!canAdd}>
              Add memory
            </Button>
          </div>
        </form>
      )}
      {loadState.rows.length === 0 ? (
        <CleanEmptyState title="No saved memory" description="Saved preferences appear here." />
      ) : (
        <ul aria-label="Saved memories" className="flex flex-col gap-3">
          {loadState.rows.map((row) => (
            <MemoryRowCard
              key={row.id}
              row={row}
              draft={editing?.id === row.id ? editing : null}
              disabled={mutationDisabled}
              onDraft={(next) => {
                if (next !== null && mutationDisabled) return;
                setEditing(next);
                if (next === null || editing?.id !== row.id) setNotice(null);
              }}
              onSave={() => {
                if (editing?.id === row.id) saveEdit(row, editing);
              }}
              onRemove={() => {
                removeRow(row);
              }}
            />
          ))}
        </ul>
      )}
    </div>
  );
}
