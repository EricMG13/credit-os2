// Model history toolbar controls (Undo, Redo, Checkpoints) and accessible Checkpoints modal.
import { useEffect, useRef, useState } from "react";
import { Bookmark, ReverseLeft, ReverseRight, Trash01, XClose } from "@untitledui/icons";
import { MAX_CHECKPOINTS } from "../engines/modelHistory";
import type { ModelCheckpoint } from "../types";
import { BUTTON } from "./Panel";

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), input:not([disabled]), [href], select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
// A scrolling list is a named landmark the keyboard can focus to scroll it.
const SCROLL_FOCUS = { tabIndex: 0 };

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("en-GB", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function ModelHistoryControls({
  canUndo,
  canRedo,
  readOnly,
  modalDisabled = false,
  checkpoints,
  onUndo,
  onRedo,
  onSaveCheckpoint,
  onRestoreCheckpoint,
  onDeleteCheckpoint,
}: {
  canUndo: boolean;
  canRedo: boolean;
  readOnly: boolean;
  modalDisabled?: boolean;
  checkpoints: readonly ModelCheckpoint[];
  onUndo: () => void;
  onRedo: () => void;
  onSaveCheckpoint: (name: string) => void;
  onRestoreCheckpoint: (id: string) => void;
  onDeleteCheckpoint: (id: string) => void;
}) {
  const [modalOpen, setModalOpen] = useState(false);
  const [draftName, setDraftName] = useState("");
  const triggerRef = useRef<HTMLButtonElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const nameInputRef = useRef<HTMLInputElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const wasOpenRef = useRef(false);
  const pendingDeleteRef = useRef<{ index: number; deletedId: string } | null>(null);

  const isOpen = modalOpen && !modalDisabled;

  useEffect(() => {
    if (isOpen) {
      wasOpenRef.current = true;
      if (!readOnly && nameInputRef.current !== null) {
        nameInputRef.current.focus();
      } else {
        closeBtnRef.current?.focus();
      }
      return;
    }
    if (wasOpenRef.current) {
      wasOpenRef.current = false;
      if (!modalDisabled && triggerRef.current?.isConnected === true) {
        triggerRef.current.focus();
      }
    }
  }, [isOpen, modalDisabled, readOnly]);

  useEffect(() => {
    if (!isOpen) return;
    const onDocKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setModalOpen(false);
        return;
      }
      if (event.key !== "Tab") return;
      const dialog = dialogRef.current;
      if (dialog === null) return;
      const nodes = [...dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)];
      if (nodes.length === 0) {
        event.preventDefault();
        return;
      }
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      if (first === undefined || last === undefined) return;
      const active = dialog.ownerDocument.activeElement;
      if (event.shiftKey) {
        if (active === first || !dialog.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !dialog.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onDocKeyDown);
    return () => {
      document.removeEventListener("keydown", onDocKeyDown);
    };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) {
      pendingDeleteRef.current = null;
      return;
    }
    const pending = pendingDeleteRef.current;
    if (pending === null || checkpoints.some((cp) => cp.id === pending.deletedId)) return;
    pendingDeleteRef.current = null;
    if (checkpoints.length > 0) {
      const targetIdx = Math.min(pending.index, checkpoints.length - 1);
      const row = listRef.current?.children.item(targetIdx);
      const target = row?.querySelector<HTMLButtonElement>("button:not([disabled])");
      if (target !== null && target !== undefined) {
        target.focus();
        return;
      }
    }
    if (!readOnly && nameInputRef.current !== null) {
      nameInputRef.current.focus();
    } else {
      closeBtnRef.current?.focus();
    }
  }, [isOpen, checkpoints, readOnly]);

  const submitSave = () => {
    const trimmed = draftName.trim();
    if (trimmed.length === 0) return;
    pendingDeleteRef.current = null;
    onSaveCheckpoint(trimmed);
    setDraftName("");
  };

  const iconBtn = `${BUTTON} border border-border-container px-2 text-text-primary hover:bg-surface-subtle disabled:cursor-not-allowed disabled:bg-action-disabled disabled:text-text-secondary`;
  const showCheckpointsBtn = !readOnly || checkpoints.length > 0;

  return (
    <>
      <div role="group" aria-label="Model history" className="inline-flex items-center gap-1">
        <button
          type="button"
          aria-label="Undo"
          title="Undo (⌘Z / Ctrl+Z)"
          disabled={!canUndo || readOnly}
          className={iconBtn}
          onClick={onUndo}
        >
          <ReverseLeft className="h-4 w-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          aria-label="Redo"
          title="Redo (⌘⇧Z / Ctrl+Y)"
          disabled={!canRedo || readOnly}
          className={iconBtn}
          onClick={onRedo}
        >
          <ReverseRight className="h-4 w-4" aria-hidden="true" />
        </button>
        {showCheckpointsBtn && (
          <button
            ref={triggerRef}
            type="button"
            disabled={modalDisabled}
            className={iconBtn}
            onClick={() => {
              setModalOpen(true);
            }}
          >
            <Bookmark className="h-4 w-4" aria-hidden="true" />
            <span>Checkpoints</span>
            {checkpoints.length > 0 && (
              <span className="rounded-ds-xs bg-surface-subtle px-1.5 font-mono text-xs text-text-secondary">
                {checkpoints.length}
              </span>
            )}
          </button>
        )}
      </div>

      {isOpen && (
        <div className="fixed inset-0 z-40 flex items-center justify-center p-4 snap-no-print print:hidden">
          <button
            type="button"
            tabIndex={-1}
            aria-label="Dismiss checkpoints"
            className="absolute inset-0 bg-surface-inverse/20"
            onClick={() => {
              setModalOpen(false);
            }}
          />
          <div
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-label="Model checkpoints"
            className="relative z-10 w-full max-w-md space-y-3 rounded-ds-sm border border-border-container bg-surface-card p-4 shadow-2"
          >
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-text-primary">Model checkpoints</h2>
              <button
                ref={closeBtnRef}
                type="button"
                aria-label="Close checkpoints"
                className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-ds-xs text-text-secondary hover:bg-surface-subtle"
                onClick={() => {
                  setModalOpen(false);
                }}
              >
                <XClose className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>

            {!readOnly && (
              <form
                className="space-y-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  submitSave();
                }}
              >
                <div className="flex items-center gap-2">
                  <input
                    ref={nameInputRef}
                    type="text"
                    aria-label="Checkpoint name"
                    placeholder="Checkpoint name"
                    maxLength={120}
                    value={draftName}
                    onChange={(event) => {
                      setDraftName(event.currentTarget.value);
                    }}
                    className="min-h-8 min-w-0 flex-1 rounded-ds-xs border border-border-control bg-surface-card px-2 text-xs text-text-primary"
                  />
                  <button
                    type="submit"
                    disabled={draftName.trim().length === 0}
                    className={`${BUTTON} bg-action px-3 text-xs text-text-on-action hover:bg-action-hover disabled:cursor-not-allowed disabled:bg-action-disabled disabled:text-text-secondary`}
                  >
                    Save
                  </button>
                </div>
                <p className="text-xs text-text-secondary">
                  Capped at {MAX_CHECKPOINTS} checkpoints; the oldest drops off. Saved with Save
                  HTML.
                </p>
              </form>
            )}

            {checkpoints.length === 0 ? (
              <p className="py-2 text-xs text-text-secondary">No saved checkpoints yet.</p>
            ) : (
              <ul
                ref={listRef}
                {...SCROLL_FOCUS}
                aria-label="Saved checkpoints"
                className="max-h-[45vh] divide-y divide-border-hairline overflow-y-auto border-t border-border-hairline"
              >
                {checkpoints.map((cp, idx) => (
                  <li key={cp.id} className="flex items-center justify-between gap-2 py-2">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-text-primary" title={cp.name}>
                        {cp.name}
                      </p>
                      <p className="text-xs text-text-secondary">{formatTimestamp(cp.at)}</p>
                    </div>
                    {!readOnly && (
                      <div className="flex shrink-0 items-center gap-1">
                        <button
                          type="button"
                          aria-label={`Restore ${cp.name}`}
                          className={`${BUTTON} border border-border-container px-2 text-xs text-text-primary hover:bg-surface-subtle`}
                          onClick={() => {
                            pendingDeleteRef.current = null;
                            onRestoreCheckpoint(cp.id);
                            setModalOpen(false);
                          }}
                        >
                          Restore
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete ${cp.name}`}
                          className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-ds-xs border border-border-container text-text-secondary hover:bg-error-fill hover:text-error-text"
                          onClick={() => {
                            pendingDeleteRef.current = { index: idx, deletedId: cp.id };
                            onDeleteCheckpoint(cp.id);
                          }}
                        >
                          <Trash01 className="h-4 w-4" aria-hidden="true" />
                        </button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </>
  );
}
