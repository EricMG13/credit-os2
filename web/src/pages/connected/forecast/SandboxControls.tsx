import { useId, useRef, useState } from "react";

const MODES = [
  { key: "baseline", label: "Published Baseline (Locked)" },
  { key: "sandbox", label: "Analyst Sandbox (Editable)" },
] as const;
type SandboxMode = (typeof MODES)[number]["key"];

export type SandboxControlsProps = {
  mode: SandboxMode;
  dirty: boolean;
  isSavedToCheckpoint?: boolean;
  onModeChange: (mode: SandboxMode) => void;
  onReset: () => void;
  onOpenSnapshot?: () => void;
  showSnapshotWhenClean?: boolean;
};

const ACTION =
  "min-h-8 min-w-8 rounded-ds-sm border border-border-control bg-surface-card px-2 py-1 text-small font-medium text-text-primary outline-focus enabled:cursor-pointer enabled:hover:bg-surface-subtle focus-visible:outline-2 focus-visible:outline-offset-2 disabled:border-border-hairline disabled:text-text-disabled";
const COPY = "max-w-[74ch] text-small text-text-small-strong";

function OpenSnapshot({ onOpen }: { onOpen?: () => void }) {
  return (
    <button
      type="button"
      disabled={!onOpen}
      onClick={onOpen}
      className={`${ACTION} enabled:text-pastel-blue-ink`}
    >
      Open Snapshot
    </button>
  );
}

function CheckpointStatus({ saved }: { saved?: boolean }) {
  return (
    <span
      role="status"
      className="rounded-ds-xs border border-border-hairline bg-surface-subtle px-2 py-1 text-caption text-text-small-strong"
    >
      {saved ? "Saved to checkpoint" : "Unsaved sandbox edits"}
    </span>
  );
}

function SandboxEdits({
  isSavedToCheckpoint,
  onReset,
  onOpenSnapshot,
}: Pick<SandboxControlsProps, "isSavedToCheckpoint" | "onReset" | "onOpenSnapshot">) {
  const [confirming, setConfirming] = useState(false);
  const confirmationId = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <CheckpointStatus saved={isSavedToCheckpoint} />
        <OpenSnapshot onOpen={onOpenSnapshot} />
        <button
          type="button"
          ref={trigger}
          aria-expanded={confirming}
          aria-controls={confirmationId}
          className={ACTION}
          onClick={() => {
            setConfirming((open) => !open);
          }}
        >
          Reset to Baseline
        </button>
      </div>
      <div id={confirmationId} hidden={!confirming}>
        {confirming && (
          <div
            role="group"
            aria-label="Reset sandbox"
            className="flex flex-wrap items-center gap-2 rounded-ds-sm border border-border-hairline bg-surface-subtle p-2"
          >
            <p className={COPY}>Discard all sandbox edits and restore the published assumptions?</p>
            <button
              type="button"
              className={ACTION}
              onClick={() => {
                setConfirming(false);
                trigger.current?.focus();
              }}
            >
              Cancel
            </button>
            <button
              type="button"
              className={ACTION}
              onClick={() => {
                setConfirming(false);
                onReset();
              }}
            >
              Confirm reset
            </button>
          </div>
        )}
      </div>
    </>
  );
}

export function SandboxControls({
  mode,
  dirty,
  isSavedToCheckpoint,
  onModeChange,
  onReset,
  onOpenSnapshot,
  showSnapshotWhenClean,
}: SandboxControlsProps) {
  const sandboxButton = useRef<HTMLButtonElement>(null);
  return (
    <div className="grid min-w-0 gap-2">
      <div
        role="group"
        aria-label="Forecast mode"
        className="flex w-fit max-w-full flex-wrap gap-1 rounded-ds-md border border-border-hairline bg-surface-subtle p-1"
      >
        {MODES.map(({ key, label }) => (
          <button
            key={key}
            ref={key === "sandbox" ? sandboxButton : undefined}
            type="button"
            aria-pressed={mode === key}
            className="min-h-8 min-w-8 cursor-pointer rounded-ds-sm border border-transparent px-3 py-1 text-small font-medium text-text-small-strong outline-focus hover:bg-surface-card focus-visible:outline-2 focus-visible:outline-offset-2 aria-pressed:border-border-hairline aria-pressed:bg-surface-card aria-pressed:text-text-primary forced-colors:aria-pressed:border-[Highlight]"
            onClick={() => {
              if (mode !== key) onModeChange(key);
            }}
          >
            {label}
          </button>
        ))}
      </div>
      {mode === "baseline" ? (
        <div className="flex flex-wrap items-center gap-2">
          <p className={COPY}>The published forecast is read only.</p>
          <button type="button" disabled className={ACTION}>
            Reset to Baseline
          </button>
        </div>
      ) : dirty ? (
        <SandboxEdits
          isSavedToCheckpoint={isSavedToCheckpoint}
          onReset={() => {
            sandboxButton.current?.focus();
            onReset();
          }}
          onOpenSnapshot={onOpenSnapshot}
        />
      ) : showSnapshotWhenClean || isSavedToCheckpoint ? (
        <div className="flex flex-wrap items-center gap-2">
          {isSavedToCheckpoint && <CheckpointStatus saved />}
          {showSnapshotWhenClean && <OpenSnapshot onOpen={onOpenSnapshot} />}
        </div>
      ) : null}
    </div>
  );
}
