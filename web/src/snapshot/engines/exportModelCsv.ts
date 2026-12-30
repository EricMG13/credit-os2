// Dependency-free RFC-4180 CSV export for the Credit Snapshot Model sheet (ICS-1: zero .xlsx).
// Guards text cells against spreadsheet formula injection while emitting plain finite numbers.
import type {
  CaseAssumptions,
  DriverId,
  ForecastEngineSpec,
  ModelAssumptionsState,
  ModelCell,
  ModelPeriod,
  ModelRow,
  SnapshotPayload,
} from "../types";
import {
  cellKey,
  countCaseChanges,
  DRIVER_IDS,
  parseFigure,
  readCaseMatrix,
  type EvaluatedCell,
  type EvaluatedModel,
} from "./modelEngine";
import { isIsoDate, sanitizeSlug, triggerDownload } from "./saveFinalizedHtml";

export interface ModelCsvInput {
  meta: SnapshotPayload["meta"];
  model: SnapshotPayload["model"];
  evaluated: EvaluatedModel;
  periods: readonly ModelPeriod[];
  scenarioLabel: string;
  assumptions: ModelAssumptionsState;
  manualOverrides: Readonly<Record<string, number>>;
}

const FORMULA_RISK = /^[\t\r\n ]*[=+\-@]|^[\t\r]/;
const PLAIN_DECIMAL = /^-?\d+(?:\.\d+)?$/;
const NEGATIVE_ZERO_TEXT = /^-0(?:\.0+)?$/;

const GROUP_TITLE: Record<ModelPeriod["group"], string> = {
  quarterly: "Quarterly",
  ytd: "YTD",
  historic: "Historic",
  ltm: "LTM",
  pf: "PF",
  base: "Base case",
  downside: "Downside case",
};

function driverLabel(driver: DriverId, basis: ForecastEngineSpec["ebitda_basis"]): string {
  if (driver === "ebitdaMarginPp") {
    return basis === "structuring_ebitda"
      ? "Structuring EBITDA margin"
      : basis === "reported_ebitda"
        ? "Reported EBITDA margin"
        : "Adj. EBITDA margin";
  }
  const labels: Record<Exclude<DriverId, "ebitdaMarginPp">, string> = {
    revenueGrowthPp: "Revenue growth",
    capexPctRevenuePp: "Capex % revenue",
    capexAmount: "Capex amount change",
    taxWcPp: "Cash taxes & WC",
    cashTaxPct: "Cash tax (pp)",
    workingCapitalPct: "Working capital (pp)",
    interestRateBps: "Effective interest rate",
    distributions: "Distributions / dividends",
    acquisitions: "Acquisitions / disposals",
    debtRepayment: "Voluntary debt repayment",
  };
  return labels[driver];
}

export function safeCsvText(value: string): string {
  const guarded = FORMULA_RISK.test(value) ? `'${value}` : value;
  if (/[,;"\t\n\r]/.test(guarded)) {
    return `"${guarded.replaceAll('"', '""')}"`;
  }
  return guarded;
}

function plainNumber(value: number): string {
  return String(Object.is(value, -0) ? 0 : value);
}

function verbatimDecimal(text: string | null): string | null {
  if (text === null || !PLAIN_DECIMAL.test(text)) return null;
  return NEGATIVE_ZERO_TEXT.test(text) ? "0" : text;
}

function formatCsvCell(
  evalCell: EvaluatedCell | undefined,
  rawCell: ModelCell | undefined,
): string {
  if (evalCell !== undefined) {
    if (!evalCell.isOverridden) {
      const exact = verbatimDecimal(evalCell.exactText);
      if (exact !== null) return exact;
    }
    if (!evalCell.isScrubbed && evalCell.value !== null && Number.isFinite(evalCell.value)) {
      return plainNumber(evalCell.value);
    }
    if (evalCell.display.trim() !== "" && evalCell.display !== "–") {
      return safeCsvText(evalCell.display);
    }
    return "";
  }
  if (rawCell === undefined) return "";
  const exact = verbatimDecimal(rawCell.value);
  if (exact !== null) return exact;
  const parsed = parseFigure(rawCell.value);
  if (parsed !== null) return plainNumber(parsed);
  if (rawCell.display.trim() !== "" && rawCell.display !== "–") {
    return safeCsvText(rawCell.display);
  }
  return "";
}

function appendCaseAssumptions(
  lines: string[],
  caseName: string,
  side: CaseAssumptions,
  yearPeriods: readonly { period_id: string }[],
  periodById: ReadonlyMap<string, ModelPeriod>,
  basis: ForecastEngineSpec["ebitda_basis"],
): void {
  const yearCount = yearPeriods.length;
  if (countCaseChanges(side, yearCount) === 0) return;
  if (side.capexMode === "absolute") {
    lines.push([safeCsvText(caseName), "Capex mode", "Fixed amount"].join(","));
  }
  const { all, years } = readCaseMatrix(side, yearCount);
  for (const driver of DRIVER_IDS) {
    const label = driverLabel(driver, basis);
    const baseVal = all[driver];
    if (baseVal !== undefined && baseVal !== 0) {
      lines.push(
        [safeCsvText(caseName), safeCsvText(label), "All years", plainNumber(baseVal)].join(","),
      );
    }
    const pins = years[driver];
    if (pins !== undefined) {
      for (const [idxStr, pinVal] of Object.entries(pins)) {
        const idx = Number(idxStr);
        if (pinVal === 0 && (baseVal === undefined || baseVal === 0)) continue;
        const pid = yearPeriods[idx]?.period_id;
        const periodLabel =
          (pid !== undefined ? periodById.get(pid)?.compactLabel : undefined) ??
          `Y${String(idx + 1)}`;
        lines.push(
          [
            safeCsvText(caseName),
            safeCsvText(label),
            safeCsvText(periodLabel),
            plainNumber(pinVal),
          ].join(","),
        );
      }
    }
  }
  if (side.cashSweep) {
    lines.push([safeCsvText(caseName), "Automatic cash sweep", "On"].join(","));
  }
}

export function buildModelCsv({
  meta,
  model,
  evaluated,
  periods,
  scenarioLabel,
  assumptions,
  manualOverrides,
}: ModelCsvInput): string {
  const unit = model.unit ?? meta.unitLabel ?? "";
  const lines: string[] = [
    `Issuer,${safeCsvText(meta.issuer)}`,
    `As of,${safeCsvText(meta.asOf)}`,
    `Unit,${safeCsvText(unit)}`,
    `Scenario view,${safeCsvText(scenarioLabel)}`,
    "",
    ["", ...periods.map((p) => safeCsvText(GROUP_TITLE[p.group]))].join(","),
    ["Line item", ...periods.map((p) => safeCsvText(p.compactLabel))].join(","),
  ];

  for (const section of model.sections) {
    if (section.title === "As reported") continue;
    lines.push(safeCsvText(section.title));
    for (const row of section.rows) {
      const cells = periods.map((p) =>
        formatCsvCell(evaluated.cells[cellKey(row.id, p.id)], row.cells[p.id]),
      );
      lines.push([safeCsvText(row.display), ...cells].join(","));
    }
  }

  const spec = model.forecastEngine;
  const baseChanged = countCaseChanges(assumptions.base, spec.base_years.length) > 0;
  const downChanged = countCaseChanges(assumptions.downside, spec.downside_years.length) > 0;
  const periodById = new Map(model.periods.map((p) => [p.id, p]));

  if (baseChanged || downChanged) {
    lines.push("", "Active assumptions");
    appendCaseAssumptions(
      lines,
      "Base",
      assumptions.base,
      spec.base_years,
      periodById,
      spec.ebitda_basis,
    );
    appendCaseAssumptions(
      lines,
      "Downside",
      assumptions.downside,
      spec.downside_years,
      periodById,
      spec.ebitda_basis,
    );
  }

  const overrideEntries = Object.entries(manualOverrides);
  if (overrideEntries.length > 0) {
    const rowById = new Map<string, ModelRow>(
      model.sections.flatMap((s) => s.rows.map((r) => [r.id, r] as const)),
    );
    lines.push("", "Manual overrides");
    for (const [key, value] of overrideEntries) {
      if (!Number.isFinite(value)) continue;
      const matched =
        model.periods.find(
          (p) =>
            key.endsWith(`:${p.id}`) && rowById.has(key.slice(0, key.length - p.id.length - 1)),
        ) ?? model.periods.find((p) => key.endsWith(`:${p.id}`));
      let rowId: string;
      let periodId: string;
      if (matched !== undefined) {
        rowId = key.slice(0, key.length - matched.id.length - 1);
        periodId = matched.id;
      } else {
        const splitAt = key.lastIndexOf(":");
        rowId = splitAt >= 0 ? key.slice(0, splitAt) : key;
        periodId = splitAt >= 0 ? key.slice(splitAt + 1) : "";
      }
      const rowLabel = rowById.get(rowId)?.display ?? rowId;
      const periodLabel = periodById.get(periodId)?.compactLabel ?? periodId;
      lines.push([safeCsvText(rowLabel), safeCsvText(periodLabel), plainNumber(value)].join(","));
    }
  }

  return lines.join("\r\n");
}

export function downloadModelCsv(input: ModelCsvInput): string {
  const csv = buildModelCsv(input);
  const slug = sanitizeSlug(input.meta.issuerSlug);
  const datePart = isIsoDate(input.meta.asOf) ? input.meta.asOf : "snapshot";
  const filename = `${slug}-model-${datePart}.csv`;
  return triggerDownload(["\uFEFF", csv], "text/csv;charset=utf-8", filename);
}
