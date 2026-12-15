// Boot of the standalone Credit Snapshot.
import { Component, StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { SnapshotApp } from "./SnapshotApp";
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
function unreadable(error: unknown) {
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

// Run data of the right schema can still be malformed further down, which only shows when it is
// drawn. React logs nothing of ours then, so this logs and shows the same page.
class DrawBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  override state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  override componentDidCatch(error: Error) {
    console.error("Credit Snapshot could not be read", error);
  }
  override render() {
    return this.state.error === null ? this.props.children : unreadable(this.state.error);
  }
}

function app(pristineDocHtml: string) {
  try {
    const payload = readPayload();
    const saved = readAnalyst();
    return (
      <SnapshotApp payload={payload} initialAnalyst={saved} pristineDocHtml={pristineDocHtml} />
    );
  } catch (error) {
    console.error("Credit Snapshot could not be read", error);
    return unreadable(error);
  }
}

function boot() {
  // Taken before React draws, so that Save HTML writes back the document as it was delivered.
  const pristineDocHtml = "<!doctype html>\n" + document.documentElement.outerHTML;
  const rootEl = document.getElementById("root");
  if (rootEl === null) throw new Error("The document has no #root element");
  createRoot(rootEl).render(
    <StrictMode>
      <DrawBoundary>{app(pristineDocHtml)}</DrawBoundary>
    </StrictMode>,
  );
}

// An inline script can run before the elements after it are parsed.
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", boot, { once: true });
} else {
  boot();
}
