// Boot of the standalone Credit Snapshot.
import { Component, StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { ReaderVerifyChrome } from "./ReaderVerifyChrome";
import { SnapshotApp } from "./SnapshotApp";
import { hasForbiddenKey, isForbiddenKey } from "./engines/editableFields";
import { DRIVER_IDS } from "./engines/modelEngine";
import { MAX_CHECKPOINTS } from "./engines/modelHistory";
import { CONNECTED_SNAPSHOT_ID, publishedAnalystBaseline } from "./engines/saveFinalizedHtml";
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

const isFiniteNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);

const VALID_DRIVERS = new Set<string>(DRIVER_IDS);
const VALID_PORTFOLIO_VIEWS = new Set<string>([
  "Strong OW",
  "Modest OW",
  "MW",
  "Modest UW",
  "Strong UW",
  "Pass",
]);
const YEAR_INDEX_KEY = /^(?:0|[1-9]\d{0,2})$/;
const MAX_CHECKPOINT_NAME = 120;

function validateDriverNumbers(map: unknown, path: string): Record<string, number> | undefined {
  if (map === undefined) return undefined;
  if (!isPlainObject(map) || hasForbiddenKey(map)) {
    throw new Error(`The saved analyst state has invalid ${path}`);
  }
  for (const [driver, value] of Object.entries(map)) {
    if (!VALID_DRIVERS.has(driver) || !isFiniteNumber(value)) {
      throw new Error(`The saved analyst state has invalid ${path}.${driver}`);
    }
  }
  return map as Record<string, number>;
}

function validateYearOverrides(
  map: unknown,
  path: string,
): Record<string, Record<string, number>> | undefined {
  if (map === undefined) return undefined;
  if (!isPlainObject(map) || hasForbiddenKey(map)) {
    throw new Error(`The saved analyst state has invalid ${path}`);
  }
  for (const [driver, years] of Object.entries(map)) {
    if (!VALID_DRIVERS.has(driver) || !isPlainObject(years) || hasForbiddenKey(years)) {
      throw new Error(`The saved analyst state has invalid ${path}.${driver}`);
    }
    for (const [yearKey, value] of Object.entries(years)) {
      if (!YEAR_INDEX_KEY.test(yearKey) || !isFiniteNumber(value)) {
        throw new Error(`The saved analyst state has invalid ${path}.${driver}.${yearKey}`);
      }
    }
  }
  return map as Record<string, Record<string, number>>;
}

interface ForecastYearCounts {
  base: number;
  downside: number;
}

function validateCaseAssumptions(side: unknown, path: string, yearCount: number): void {
  if (!isPlainObject(side) || hasForbiddenKey(side)) {
    throw new Error(`The saved analyst state has invalid ${path}`);
  }
  if (typeof side["cashSweep"] !== "boolean") {
    throw new Error(`The saved analyst state has invalid ${path}.cashSweep`);
  }
  const capexMode = side["capexMode"];
  if (capexMode !== undefined && capexMode !== "percent" && capexMode !== "absolute") {
    throw new Error(`The saved analyst state has invalid ${path}.capexMode`);
  }
  const deltas = side["deltas"];
  if (!isPlainObject(deltas) || hasForbiddenKey(deltas)) {
    throw new Error(`The saved analyst state has invalid ${path}.deltas`);
  }
  for (const [driver, list] of Object.entries(deltas)) {
    if (!VALID_DRIVERS.has(driver)) {
      throw new Error(`The saved analyst state has invalid ${path}.deltas.${driver}`);
    }
    if (list === undefined) continue;
    if (!Array.isArray(list) || !list.every(isFiniteNumber)) {
      throw new Error(`The saved analyst state has invalid ${path}.deltas.${driver}`);
    }
    if (yearCount > 0 && list.length !== yearCount) {
      throw new Error(`The saved analyst state has inconsistent ${path}.${driver}`);
    }
  }
  const allDeltas = validateDriverNumbers(side["allDeltas"], `${path}.allDeltas`);
  const yearOverrides = validateYearOverrides(side["yearOverrides"], `${path}.yearOverrides`);
  const fixedAmounts = deltas["capexAmount"] as readonly number[] | undefined;
  if (
    capexMode !== "absolute" &&
    ((fixedAmounts?.some((value) => value !== 0) ?? false) ||
      (allDeltas?.["capexAmount"] ?? 0) !== 0 ||
      Object.values(yearOverrides?.["capexAmount"] ?? {}).some((value) => value !== 0))
  ) {
    throw new Error(`The saved analyst state has inconsistent ${path}.capexMode`);
  }
  if (allDeltas === undefined && yearOverrides === undefined) return;

  for (const driver of VALID_DRIVERS) {
    const list = Object.hasOwn(deltas, driver)
      ? (deltas[driver] as readonly number[] | undefined)
      : undefined;
    const hasAll = allDeltas !== undefined && Object.hasOwn(allDeltas, driver);
    const baseVal = hasAll ? (allDeltas[driver] ?? 0) : 0;
    const pins =
      yearOverrides !== undefined && Object.hasOwn(yearOverrides, driver)
        ? yearOverrides[driver]
        : undefined;
    if (
      yearCount > 0 &&
      pins !== undefined &&
      Object.keys(pins).some((yr) => Number(yr) >= yearCount)
    ) {
      throw new Error(`The saved analyst state has out-of-range ${path}.yearOverrides.${driver}`);
    }
    if (yearCount > 0 && (hasAll || pins !== undefined)) {
      const nonZeroEffective = Array.from({ length: yearCount }, (_, i) => {
        const key = String(i);
        return pins !== undefined && Object.hasOwn(pins, key) ? (pins[key] ?? baseVal) : baseVal;
      }).some((val) => val !== 0);
      if (nonZeroEffective && (list === undefined || list.length !== yearCount)) {
        throw new Error(`The saved analyst state has inconsistent ${path}.${driver}`);
      }
    }
    if (list === undefined) {
      const hasNonZeroPin = pins !== undefined && Object.values(pins).some((val) => val !== 0);
      if (baseVal !== 0 || hasNonZeroPin) {
        throw new Error(`The saved analyst state has inconsistent ${path}.${driver}`);
      }
      continue;
    }
    for (let i = 0; i < list.length; i += 1) {
      const key = String(i);
      const expected =
        pins !== undefined && Object.hasOwn(pins, key) ? (pins[key] ?? baseVal) : baseVal;
      if (Math.abs((list[i] ?? 0) - expected) > 1e-9) {
        throw new Error(`The saved analyst state has inconsistent ${path}.${driver}`);
      }
    }
    if (pins !== undefined && Object.keys(pins).some((yr) => Number(yr) >= list.length)) {
      throw new Error(`The saved analyst state has out-of-range ${path}.yearOverrides.${driver}`);
    }
  }
}

function validateManualOverrides(value: unknown, path: string): void {
  if (
    !isPlainObject(value) ||
    hasForbiddenKey(value) ||
    !Object.values(value).every(isFiniteNumber)
  ) {
    throw new Error(`The saved analyst state has invalid ${path}`);
  }
}

function validateAssumptions(value: unknown, path: string, yearCounts: ForecastYearCounts): void {
  if (!isPlainObject(value) || hasForbiddenKey(value)) {
    throw new Error(`The saved analyst state has invalid ${path}`);
  }
  validateCaseAssumptions(value["base"], `${path}.base`, yearCounts.base);
  validateCaseAssumptions(value["downside"], `${path}.downside`, yearCounts.downside);
}

function validateCheckpoints(checkpoints: unknown, yearCounts: ForecastYearCounts): void {
  if (!Array.isArray(checkpoints) || checkpoints.length > MAX_CHECKPOINTS) {
    throw new Error("The saved analyst state has invalid checkpoints");
  }
  const seenIds = new Set<string>();
  checkpoints.forEach((entry, index) => {
    const itemPath = `checkpoints[${String(index)}]`;
    if (!isPlainObject(entry) || hasForbiddenKey(entry)) {
      throw new Error(`The saved analyst state has invalid ${itemPath}`);
    }
    const id = entry["id"];
    if (typeof id !== "string" || id.trim().length === 0 || seenIds.has(id)) {
      throw new Error(`The saved analyst state has invalid ${itemPath}.id`);
    }
    seenIds.add(id);
    if (
      typeof entry["name"] !== "string" ||
      entry["name"].trim().length === 0 ||
      entry["name"].length > MAX_CHECKPOINT_NAME
    ) {
      throw new Error(`The saved analyst state has invalid ${itemPath}.name`);
    }
    if (typeof entry["at"] !== "string") {
      throw new Error(`The saved analyst state has invalid ${itemPath}.at`);
    }
    validateAssumptions(entry["assumptions"], `${itemPath}.assumptions`, yearCounts);
    validateManualOverrides(entry["manualOverrides"], `${itemPath}.manualOverrides`);
  });
}

function validateAnalystFields(
  data: Record<string, unknown>,
  yearCounts: ForecastYearCounts,
): void {
  if (hasForbiddenKey(data)) {
    throw new Error("The saved analyst state has invalid keys");
  }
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
      if (
        isForbiddenKey(key) ||
        !isPlainObject(entry) ||
        hasForbiddenKey(entry) ||
        typeof entry["confirmed"] !== "boolean"
      ) {
        throw new Error(`The saved analyst state has invalid portfolios.${key}`);
      }
      const view = entry["view"];
      if (
        view !== undefined &&
        view !== null &&
        (typeof view !== "string" || !VALID_PORTFOLIO_VIEWS.has(view))
      ) {
        throw new Error(`The saved analyst state has invalid portfolios.${key}.view`);
      }
    }
  }
  if (data["inputs"] !== undefined) {
    if (
      !isPlainObject(data["inputs"]) ||
      hasForbiddenKey(data["inputs"]) ||
      !Object.values(data["inputs"]).every((value) => typeof value === "string")
    ) {
      throw new Error("The saved analyst state has invalid inputs");
    }
  }
  if (data["manualOverrides"] !== undefined) {
    validateManualOverrides(data["manualOverrides"], "manualOverrides");
  }
  for (const key of ["evMultiple", "equityValue"] as const) {
    const value = data[key];
    if (value !== undefined && value !== null && !isFiniteNumber(value)) {
      throw new Error(`The saved analyst state has an invalid ${key}`);
    }
  }
  if (data["assumptions"] !== undefined) {
    validateAssumptions(data["assumptions"], "assumptions", yearCounts);
  }
  if (data["checkpoints"] !== undefined) {
    validateCheckpoints(data["checkpoints"], yearCounts);
  }
}

// The generated file carries {}: no analyst state yet.
function readAnalyst(payload: SnapshotPayload): AnalystState | null {
  const data = readJson("credit-snapshot-analyst");
  if (isPlainObject(data) && Object.keys(data).length === 0) {
    return null;
  }
  if (!isPlainObject(data) || data["schema"] !== "credit-snapshot-analyst/1") {
    throw new Error("The saved analyst state is not credit-snapshot-analyst/1");
  }
  const engine = (payload as Partial<SnapshotPayload>).model?.forecastEngine;
  const yearCounts: ForecastYearCounts = {
    base: Array.isArray(engine?.base_years) ? engine.base_years.length : 0,
    downside: Array.isArray(engine?.downside_years) ? engine.downside_years.length : 0,
  };
  validateAnalystFields(data, yearCounts);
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
    const saved = readAnalyst(payload);
    const edition = document.querySelector(".snapshot-edition");
    const asOf = payload.meta.asOf;
    const publishedBaseline =
      document.getElementById(CONNECTED_SNAPSHOT_ID) === null
        ? publishedAnalystBaseline(document, saved, asOf)
        : null;
    return (
      <>
        <ReaderVerifyChrome
          model={payload.model}
          initialAnalyst={saved}
          asOf={asOf}
          publishedBaseline={publishedBaseline}
          edition={edition}
        />
        <SnapshotApp payload={payload} initialAnalyst={saved} pristineDocHtml={pristineDocHtml} />
      </>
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
