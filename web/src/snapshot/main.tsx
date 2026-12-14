// Boot of the standalone Credit Snapshot. A minimal shell until SnapshotApp is wired in.
import { StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import type { AnalystState, SnapshotPayload } from "./types";
import "./snapshot.css";

function readJson(id: string): unknown {
  const element = document.getElementById(id);
  if (element === null) throw new Error(`#${id} is missing`);
  return JSON.parse(element.textContent) as unknown;
}

function readPayload(): SnapshotPayload {
  const data = readJson("credit-snapshot-data") as Partial<SnapshotPayload> | null;
  if (data?.schema !== "credit-snapshot-html/1" || typeof data.meta?.issuer !== "string") {
    throw new Error("The run data is not credit-snapshot-html/1");
  }
  return data as SnapshotPayload;
}

// The generated file carries {}: no analyst state yet.
function readAnalyst(): AnalystState | null {
  const data = readJson("credit-snapshot-analyst") as Partial<AnalystState> | null;
  if (
    typeof data === "object" &&
    data !== null &&
    !Array.isArray(data) &&
    Object.keys(data).length === 0
  ) {
    return null;
  }
  if (data?.schema !== "credit-snapshot-analyst/1") {
    throw new Error("The saved analyst state is not credit-snapshot-analyst/1");
  }
  return data as AnalystState;
}

// A file that cannot be read says so on the page and in the console; nothing is drawn from it.
function shell() {
  try {
    const { meta, schema } = readPayload();
    const saved = readAnalyst();
    return (
      <main className="p-6">
        <h1 className="snap-display-title text-2xl text-text-primary">{meta.issuer}</h1>
        <p className="text-sm text-text-secondary">
          Data ready ({schema}){saved === null ? "" : ", with saved analyst edits"}
        </p>
      </main>
    );
  } catch (error) {
    console.error("Credit Snapshot could not be read", error);
    return (
      <main className="p-6" role="alert">
        <h1 className="snap-display-title text-2xl text-text-primary">
          This report could not be opened
        </h1>
        <p className="text-sm text-text-secondary">
          {error instanceof Error ? error.message : String(error)}
        </p>
      </main>
    );
  }
}

// Holds the delivered document for Save HTML; SnapshotApp takes this prop when it is wired in.
function BootShell({ children }: { pristineDocHtml: string; children: ReactNode }) {
  return children;
}

function boot() {
  // Taken before React draws, so that Save HTML writes back the document as it was delivered.
  const pristineDocHtml = "<!doctype html>\n" + document.documentElement.outerHTML;
  const rootEl = document.getElementById("root");
  if (rootEl === null) throw new Error("The document has no #root element");
  createRoot(rootEl).render(
    <StrictMode>
      <BootShell pristineDocHtml={pristineDocHtml}>{shell()}</BootShell>
    </StrictMode>,
  );
}

// An inline script can run before the elements after it are parsed.
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", boot, { once: true });
} else {
  boot();
}
