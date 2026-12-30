import { useEffect, useId, useMemo, useRef, useState } from "react";
import { startConnectedAutosave } from "./ConnectedAutosaveController";
import type { AutosaveStatus } from "./ConnectedAutosaveController";
import { BUTTON } from "./components/Panel";
import { analystSignature } from "./engines/saveFinalizedHtml";
import type { AnalystState, SnapshotPayload } from "./types";

const SAVE_NOTICE: Record<AutosaveStatus, string> = {
  pending: "Unsaved changes",
  saving: "Saving draft",
  saved: "Draft saved",
  conflict: "A newer revision exists. Save HTML to keep your edits, then reload.",
  stale: "The source run changed. Reload to open the current run.",
  forbidden: "This draft can no longer be saved. Sign in again or check your access.",
  unavailable: "Connected autosave is unavailable.",
  error: "The save could not be confirmed.",
};
const SAVE_PROGRESS = new Set<AutosaveStatus>(["pending", "saving", "saved"]);
const CHROME_BUTTON = `${BUTTON} border border-border-container hover:bg-surface-subtle`;

function overrideRows(model: SnapshotPayload["model"], overrides: AnalystState["manualOverrides"]) {
  const rows = new Map(
    Object.entries(overrides).map(([id, value]) => [
      id,
      { label: "Model row unavailable", value, baseline: "Not recorded" },
    ]),
  );
  if (rows.size === 0) return rows;

  for (const section of model.sections) {
    for (const row of section.rows) {
      for (const [period, cell] of Object.entries(row.cells)) {
        const override = rows.get(`${row.id}:${period}`);
        if (override === undefined) continue;
        override.label = `${row.label}, ${period}`;
        override.baseline = cell.value ?? "Not recorded";
      }
    }
  }
  return rows;
}

interface VerifyProps {
  model: SnapshotPayload["model"];
  initialAnalyst: AnalystState | null;
  asOf: string;
  publishedBaseline: string | null;
  edition: Element | null;
}

declare global {
  interface WindowEventMap {
    "credit-snapshot-analyst-change": CustomEvent<AnalystState | null>;
  }
}

export function ReaderVerifyChrome({
  model,
  initialAnalyst,
  asOf,
  publishedBaseline,
  edition,
}: VerifyProps) {
  const detailsId = useId();
  const [open, setOpen] = useState(false);
  const [analyst, setAnalyst] = useState(initialAnalyst);
  const [status, setStatus] = useState<AutosaveStatus | null>(null);
  const autosave = useRef<ReturnType<typeof startConnectedAutosave>>(null);
  const chrome = useRef<HTMLElement>(null);

  useEffect(() => {
    const controller = startConnectedAutosave(setStatus);
    autosave.current = controller;
    const shell = chrome.current?.nextElementSibling;
    // The report shell goes inert while its Trace drawer is open.
    const inert = new MutationObserver(() => {
      chrome.current?.toggleAttribute("inert", shell?.hasAttribute("inert") ?? false);
    });
    if (shell != null) inert.observe(shell, { attributeFilter: ["inert"] });
    const fallback = edition?.querySelector<HTMLElement>(".snapshot-verify") ?? null;
    const wasHidden = fallback?.hidden ?? false;
    if (fallback !== null) fallback.hidden = true;
    const onChange = (event: WindowEventMap["credit-snapshot-analyst-change"]) => {
      const edited = event.detail;
      if (edited?.schema !== "credit-snapshot-analyst/1") return;
      controller?.change(edited);
      setAnalyst(edited);
    };
    window.addEventListener("credit-snapshot-analyst-change", onChange);
    return () => {
      inert.disconnect();
      window.removeEventListener("credit-snapshot-analyst-change", onChange);
      if (fallback !== null) fallback.hidden = wasHidden;
      controller?.dispose();
      autosave.current = null;
    };
  }, [edition]);

  const modified = useMemo(
    () => publishedBaseline !== null && analystSignature(analyst, asOf) !== publishedBaseline,
    [analyst, asOf, publishedBaseline],
  );
  useEffect(() => {
    const banner = document.getElementById("snapshot-modified-copy");
    if (banner === null) return;
    banner.hidden = !modified;
    return () => {
      banner.hidden = true;
    };
  }, [modified]);

  const rows = open ? [...overrideRows(model, analyst?.manualOverrides ?? {})] : [];
  const notice = status === null ? null : SAVE_NOTICE[status];
  const alert = status !== null && !SAVE_PROGRESS.has(status);
  const verifyTone = open ? "bg-surface-selected text-action" : "text-text-primary";
  return (
    <section
      ref={chrome}
      aria-label="Snapshot verification"
      className="snap-no-print border-b border-border-hairline bg-surface-card px-4 py-2"
    >
      <div className="flex flex-wrap items-center gap-2 text-sm text-text-secondary">
        <button
          type="button"
          aria-pressed={open}
          aria-controls={detailsId}
          className={`${CHROME_BUTTON} ${verifyTone}`}
          onClick={() => {
            setOpen((value) => !value);
          }}
        >
          Verify
        </button>
        <div role="status">
          {modified ? (
            <p>
              <span className="font-medium text-text-primary">Modified copy</span>
              {" \u2014 "}Edits differ from the published edition. This is a local comparison only.
            </p>
          ) : null}
          {alert ? null : notice}
        </div>
        {alert ? (
          <div className="flex flex-wrap items-center gap-2 text-error-text">
            <p role="alert">{notice}</p>
            {status === "conflict" || status === "stale" ? (
              <button
                type="button"
                className={CHROME_BUTTON}
                onClick={() => {
                  window.location.reload();
                }}
              >
                Reload
              </button>
            ) : null}
            {status === "error" ? (
              <button
                type="button"
                className={CHROME_BUTTON}
                onClick={() => {
                  autosave.current?.retry();
                }}
              >
                Retry save
              </button>
            ) : null}
          </div>
        ) : null}
      </div>
      <div id={detailsId} hidden={!open} className="max-w-[74ch] pt-2 text-sm text-text-secondary">
        {rows.length === 0 ? (
          <p>No model overrides were saved in this file</p>
        ) : (
          <ul className="space-y-1">
            {rows.map(([id, { label, value, baseline }]) => (
              <li key={id}>
                {label}: {value}. Analyst override {"\u2014"} Model baseline: {baseline}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
