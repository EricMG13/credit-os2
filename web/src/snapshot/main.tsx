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

const isPlainObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

function validateCaseAssumptions(side: unknown, label: string): void {
  if (!isPlainObject(side)) {
    throw new Error(`The saved analyst state has invalid assumptions.${label}`);
  }
  if (typeof side["cashSweep"] !== "boolean") {
    throw new Error(`The saved analyst state has invalid assumptions.${label}.cashSweep`);
  }
  const deltas = side["deltas"];
  if (!isPlainObject(deltas)) {
    throw new Error(`The saved analyst state has invalid assumptions.${label}.deltas`);
  }
  for (const [driver, list] of Object.entries(deltas)) {
    if (list === undefined) continue;
    if (!Array.isArray(list) || !list.every((n) => typeof n === "number" && Number.isFinite(n))) {
      throw new Error(`The saved analyst state has invalid assumptions.${label}.deltas.${driver}`);
    }
  }
}

function validateAnalystFields(data: Record<string, unknown>): void {
  if (
    data["initialMode"] !== undefined &&
    data["initialMode"] !== "edit" &&
    data["initialMode"] !== "reader"
  ) {
    throw new Error("The saved analyst state has an invalid initialMode");
  }
  for (const key of ["thesis", "analystName", "reviewDate"] as const) {
    if (data[key] !== undefined && typeof data[key] !== "string") {
      throw new Error(`The saved analyst state has an invalid ${key}`);
    }
  }
  if (data["portfolios"] !== undefined) {
    if (!isPlainObject(data["portfolios"])) {
      throw new Error("The saved analyst state has invalid portfolios");
    }
    for (const [key, entry] of Object.entries(data["portfolios"])) {
      if (!isPlainObject(entry) || typeof entry["confirmed"] !== "boolean") {
        throw new Error(`The saved analyst state has invalid portfolios.${key}`);
      }
      const view = entry["view"];
      if (view !== undefined && view !== null && typeof view !== "string") {
        throw new Error(`The saved analyst state has invalid portfolios.${key}.view`);
      }
    }
  }
  if (data["inputs"] !== undefined) {
    if (
      !isPlainObject(data["inputs"]) ||
      !Object.values(data["inputs"]).every((value) => typeof value === "string")
    ) {
      throw new Error("The saved analyst state has invalid inputs");
    }
  }
  if (data["manualOverrides"] !== undefined) {
    if (
      !isPlainObject(data["manualOverrides"]) ||
      !Object.values(data["manualOverrides"]).every(
        (value) => typeof value === "number" && Number.isFinite(value),
      )
    ) {
      throw new Error("The saved analyst state has invalid manualOverrides");
    }
  }
  for (const key of ["evMultiple", "equityValue"] as const) {
    const value = data[key];
    if (
      value !== undefined &&
      value !== null &&
      (typeof value !== "number" || !Number.isFinite(value))
    ) {
      throw new Error(`The saved analyst state has an invalid ${key}`);
    }
  }
  if (data["assumptions"] !== undefined) {
    if (!isPlainObject(data["assumptions"])) {
      throw new Error("The saved analyst state has invalid assumptions");
    }
    validateCaseAssumptions(data["assumptions"]["base"], "base");
    validateCaseAssumptions(data["assumptions"]["downside"], "downside");
  }
}

// The generated file carries {}: no analyst state yet.
function readAnalyst(): AnalystState | null {
  const data = readJson("credit-snapshot-analyst");
  if (isPlainObject(data) && Object.keys(data).length === 0) {
    return null;
  }
  if (!isPlainObject(data) || data["schema"] !== "credit-snapshot-analyst/1") {
    throw new Error("The saved analyst state is not credit-snapshot-analyst/1");
  }
  validateAnalystFields(data);
  return data as unknown as AnalystState;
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
