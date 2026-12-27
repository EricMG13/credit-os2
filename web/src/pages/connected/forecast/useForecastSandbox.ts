import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  evaluateDatedLiquidity,
  isDatedLiquidityDay,
  quantizeFourPlaces,
  type DatedCapex,
  type DatedLiquidityInput,
} from "@/snapshot/engines/datedRunway";
import { RequestError } from "../api";
import { errorText } from "../useResource";
import {
  clearDeclinedTransfer,
  clearPendingTransfer,
  getCheckpoint,
  getScenarioContext,
  getScenarioCsrf,
  isDeclinedTransfer,
  loadPendingTransfer,
  readBackSnapshot,
  saveCheckpoint,
  saveDeclinedTransfer,
  savePendingTransfer,
  transferCheckpoint,
  type CheckpointEdits,
  type BaselineRef,
  type DriverDelta,
  type PendingTransfer,
  type ScenarioCheckpoint,
} from "./scenarioApi";
import {
  compare,
  parseBigDecimal,
  quantizeHalfEven,
  sub,
  toExactString,
} from "@/snapshot/engines/bigDecimal";
import {
  cellKey,
  clampDriverDelta,
  DEFAULT_CASE_ASSUMPTIONS,
  evaluateModel,
} from "@/snapshot/engines/modelEngine";
import type { ForecastYearBaseline, ModelCell, ModelRow, SnapshotPayload } from "@/snapshot/types";
import { gridOf } from "../visuals/legacyForecastGrid";
import { fiscalYear, isForecastPeriod } from "../visuals/scenarioPeriods";
import { record, word } from "../visuals/visualData";
import type { SandboxControlsProps } from "./SandboxControls";

const ZERO_DELTAS = {
  revenueGrowthPp: 0,
  ebitdaMarginPp: 0,
  capexPctRevenuePp: 0,
  taxWcPp: 0,
  cashTaxPct: 0,
  workingCapitalPct: 0,
};
export type SandboxDriver = keyof typeof ZERO_DELTAS;

const DRIVER_LABELS = {
  revenueGrowthPp: "Revenue growth",
  ebitdaMarginPp: "EBITDA margin",
  capexPctRevenuePp: "Capex share of sales",
  taxWcPp: "Tax & working capital",
  cashTaxPct: "Cash tax",
  workingCapitalPct: "Working capital",
} satisfies Record<SandboxDriver, string>;
const DRIVER_UNIT = "pp";
type SandboxDriverDelta = DriverDelta & { driver: SandboxDriver };
type DriverEdit = { driver: SandboxDriver };
type WorkingCopy = {
  deltas: typeof ZERO_DELTAS;
  datedCapex: DatedCapex[];
  driverEdit?: DriverEdit;
};
const BASELINE: WorkingCopy = { deltas: ZERO_DELTAS, datedCapex: [] };

function validateCapex(capex: DatedCapex, schedule?: DatedLiquidityInput | null) {
  if (!capex.unit.trim()) return "Dated capex requires a unit.";
  if (!schedule || ![schedule.unit, `${schedule.currency} ${schedule.unit}`].includes(capex.unit)) {
    return "Dated capex must use the reporting unit.";
  }
  const lastQuarter = schedule.quarterlyFcf.reduce(
    (last, { date }) => (date > last ? date : last),
    "",
  );
  if (capex.date === null || !isDatedLiquidityDay(capex.date) || capex.date > lastQuarter) {
    return "Enter a calendar date within the forecast horizon.";
  }
  try {
    quantizeFourPlaces(capex.amount);
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
    return "Enter a valid dated capex amount.";
  }
  return "";
}

const INCOME = "Income statement";
const CASH_FLOW = "Cash flow";
export const COMBINED_TAX_WC_LABEL = "Cash taxes and working capital";
// Report labels are kept distinct from the row names used by the Snapshot engine.
const ROWS = [
  ["revenue", INCOME, "Revenue", ["Revenue"], "Revenue"],
  [
    "ebitda",
    INCOME,
    "EBITDA",
    ["EBITDA (as named in Financial foundation)", "Adj EBITDA (EBITDA As Defined)"],
    "EBITDA",
  ],
  ["interest", CASH_FLOW, "Cash interest", ["Interest", "Cash interest"], null],
  [
    "tax_wc",
    CASH_FLOW,
    "Cash taxes and working capital, combined",
    ["Cash taxes and working capital, combined"],
    COMBINED_TAX_WC_LABEL,
  ],
  ["cash_tax", CASH_FLOW, "Cash taxes", ["Cash tax", "Cash taxes"], "Cash tax"],
  [
    "working_capital",
    CASH_FLOW,
    "Change in working capital",
    ["Working capital", "Change in working capital"],
    "Working capital",
  ],
  ["cfo", CASH_FLOW, "CFO", ["Model cash from operations"], null],
  ["capex", CASH_FLOW, "Capex and intangibles", ["Capital expenditure (outflow)"], "Capex"],
  ["fcf", CASH_FLOW, "FCF", ["Cash proxy (not issuer free cash flow)"], "Cash proxy"],
] as const;

// The report supplies no Snapshot KPI links for this projection. No issuer KPI is synthesized.
const UNLINKED_KPI = {
  value: null,
  display: "–",
  unit: null,
  subline: [],
  modelRef: null,
  traceId: "",
};
const NO_SNAPSHOT_KPIS: SnapshotPayload["kpis"] = {
  creditScore: UNLINKED_KPI,
  valuation: UNLINKED_KPI,
  ltmAdjEbitda: UNLINKED_KPI,
  ltmNetLeverage: UNLINKED_KPI,
  ltmInterestCover: UNLINKED_KPI,
  liquidity: UNLINKED_KPI,
};

function exactAmount(value: unknown) {
  const exact = word(value);
  return /^[+-]?\d{1,38}(?:\.\d{1,38})?$/u.test(exact) ? exact : null;
}

function openingRevenue(input: Record<string, unknown> | undefined, currency: string) {
  const { base, scale, currency: stated } = input ?? {};
  if (stated != null && stated !== currency) return null;
  if (scale !== 1 && scale !== 1000) return null;
  const raw = exactAmount(record(record(base).revenue).amount);
  const amount = parseBigDecimal(raw);
  if (amount === null || amount.coef <= 0n) return null;
  return scale === 1000 ? toExactString({ ...amount, exp: amount.exp - 3 }) : raw;
}

function sandboxModel(
  cashflow: unknown,
  input: Record<string, unknown> | undefined,
  units: string,
) {
  const grid = gridOf(cashflow);
  const currency = /^([A-Z]{3}) millions$/u.exec(units)?.[1];
  if (!grid || !currency) return null;
  const columns = grid.columns.flatMap(({ label, group, end }, index) => {
    const year = fiscalYear(label);
    return group === "Base case" && isForecastPeriod(label) && year !== null
      ? [{ label, end, index, year }]
      : [];
  });
  columns.sort((first, second) => first.year - second.year);
  if (
    columns.length === 0 ||
    columns.some(({ year }, index) => index > 0 && columns[index - 1]?.year !== year - 1)
  )
    return null;

  const periods: SnapshotPayload["model"]["periods"] = columns.map(({ label, end }, yearIndex) => ({
    id: label,
    label,
    compactLabel: label,
    group: "base",
    endDate: end || null,
    yearIndex,
  }));
  const rows = ROWS.map(([id, title, engineLabel, aliases, comparisonLabel]) => {
    const matches = grid.rows.filter((row) => aliases.some((alias) => row.label === alias));
    const source = matches.length === 1 ? matches[0] : undefined;
    const label =
      id === "ebitda" && source?.label.startsWith("Adj EBITDA") ? "Adj. EBITDA" : engineLabel;
    const cells: Record<string, ModelCell> = {};
    for (const column of columns) {
      const cell = source?.cells[column.index];
      cells[column.label] = {
        value: cell?.status === "value" ? exactAmount(cell.exact) : null,
        display: word(cell?.display) || "Not recorded",
        reason: word(cell?.reason) || null,
        traceId: null,
      };
    }
    const row: ModelRow = {
      id,
      label,
      display: label,
      style: "",
      groupParentId: null,
      editable: false,
      formatKind: "money",
      unit: units,
      cells,
    };
    return { row, title, comparisonLabel, sourceLabel: source?.label };
  });

  const byId = new Map(rows.map(({ row }) => [row.id, row]));
  const base = record(input?.base);
  // Older reports can show component rows alongside the authoritative combined input.
  const explicitSplit =
    rows.find(({ row }) => row.id === "cash_tax")?.sourceLabel === "Cash tax" ||
    base.cash_tax_pct_revenue != null ||
    base.working_capital_pct_revenue != null;
  const base_years: ForecastYearBaseline[] = periods.map(({ id }) => {
    const value = (key: string) => byId.get(key)?.cells[id]?.value ?? null;
    const combined = value("tax_wc");
    const useSplit = explicitSplit || combined === null;
    return {
      period_id: id,
      revenue: value("revenue"),
      ebitda: value("ebitda"),
      interest: value("interest"),
      tax_wc: combined,
      cash_tax: useSplit ? value("cash_tax") : null,
      working_capital: useSplit ? value("working_capital") : null,
      cfo: value("cfo"),
      capex: value("capex"),
      fcf: value("fcf"),
      closing_debt: null,
      closing_cash: null,
      undrawn: null,
      liquidity: null,
      net_debt: null,
      drivers: {},
    };
  });
  const anchor = openingRevenue(input, currency);
  const hasSales = base_years.every(({ revenue }) => (parseBigDecimal(revenue)?.coef ?? 0n) > 0n);
  const available = {
    revenueGrowthPp: hasSales && anchor !== null,
    ebitdaMarginPp: hasSales && base_years.every(({ ebitda }) => ebitda !== null),
    capexPctRevenuePp: hasSales && base_years.every(({ capex }) => capex !== null),
    taxWcPp:
      hasSales &&
      base_years.every(
        ({ tax_wc, cash_tax, working_capital }) =>
          tax_wc !== null && cash_tax === null && working_capital === null,
      ),
    cashTaxPct: hasSales && base_years.every(({ cash_tax }) => cash_tax !== null),
    workingCapitalPct:
      hasSales && base_years.every(({ working_capital }) => working_capital !== null),
  };
  const model: SnapshotPayload["model"] = {
    unit: units,
    periods,
    sections: [INCOME, CASH_FLOW].map((title) => ({
      id: title,
      title,
      rows: rows.filter((entry) => entry.title === title).map(({ row }) => row),
    })),
    forecastEngine: {
      ebitda_basis: byId.get("ebitda")?.label === "Adj. EBITDA" ? "adj_ebitda" : "reported_ebitda",
      downside_mode: "none",
      outflow_signs: {},
      anchor_period_id: null,
      anchor_revenue: anchor,
      anchor_closing_debt: null,
      anchor_closing_cash: null,
      anchor_undrawn: null,
      base_years,
      downside_years: [],
    },
  };
  return { model, rows, available };
}

function truncateTitle(title: string, limit: number) {
  if (title.length <= limit) return title;
  const prefix = title.slice(0, limit - 1).replace(/[\uD800-\uDBFF]$/u, "");
  return `${prefix.trimEnd()}…`;
}

function checkpointTitle(
  issuer: string | undefined,
  driverDeltas: SandboxDriverDelta[],
  datedCapex: DatedCapex[],
) {
  const edits = [
    ...datedCapex.map(
      ({ date, amount, unit }) => `Capex ${date ?? "date unavailable"} (${amount} ${unit})`,
    ),
    ...driverDeltas.map(
      ({ driver, amount, unit }) =>
        `${DRIVER_LABELS[driver]} ${amount.startsWith("-") ? "" : "+"}${amount} ${unit}`,
    ),
  ];
  const name = issuer?.trim();
  if (edits.length === 0) {
    return name ? `${truncateTitle(name, 130)} scenario checkpoint` : "Scenario checkpoint";
  }
  const heading = name ? truncateTitle(name, 80) : "Scenario checkpoint";
  return truncateTitle([heading, ...edits].join(" · "), 160);
}

export function useForecastSandbox(
  cashflow: unknown,
  input: Record<string, unknown> | undefined,
  units: string,
  runFolder?: string,
  issuer?: string,
  reportDeliveryDigest?: string | null,
) {
  const [mode, setMode] = useState<SandboxControlsProps["mode"]>("baseline");
  const [edits, setEdits] = useState<WorkingCopy[]>([BASELINE]);
  const activeDriverEdit = useRef<DriverEdit>(undefined);
  const [unitError, setUnitError] = useState("");
  const { deltas, datedCapex } = edits[edits.length - 1] ?? BASELINE;
  const dirty = Object.values(deltas).some((value) => value !== 0) || datedCapex.length > 0;
  const checkpoints = useScenarioCheckpoints(runFolder, reportDeliveryDigest);
  const driverDeltas = (Object.keys(ZERO_DELTAS) as SandboxDriver[]).flatMap(
    (driver): SandboxDriverDelta[] => {
      const value = deltas[driver];
      return value === 0 ? [] : [{ driver, amount: String(value), unit: DRIVER_UNIT }];
    },
  );
  const schedule = checkpoints.context?.datedLiquidityInput;
  const liquidity = useMemo(() => {
    if (!schedule) return null;
    try {
      return {
        baseline: evaluateDatedLiquidity(schedule),
        scenario: evaluateDatedLiquidity({
          ...schedule,
          datedCapex: [...schedule.datedCapex, ...datedCapex],
        }),
      };
    } catch (error) {
      if (!(error instanceof RangeError)) throw error;
      return { error: "The dated liquidity schedule could not be evaluated." };
    }
  }, [schedule, datedCapex]);
  const scenario = useMemo(
    () => (mode === "sandbox" ? sandboxModel(cashflow, input, units) : null),
    [mode, cashflow, input, units],
  );
  const available = scenario?.available;
  const comparison = useMemo(() => {
    if (!scenario) return null;
    const { model, rows, available } = scenario;
    const drivers = Object.entries(deltas).filter(
      ([driver, value]) => value !== 0 && available[driver as SandboxDriver],
    );
    const results =
      dirty && drivers.length
        ? evaluateModel(
            model,
            NO_SNAPSHOT_KPIS,
            {
              base: {
                ...DEFAULT_CASE_ASSUMPTIONS,
                deltas: Object.fromEntries(
                  drivers.map(([driver, value]) => [driver, model.periods.map(() => value)]),
                ),
              },
              downside: DEFAULT_CASE_ASSUMPTIONS,
            },
            {},
          )
        : null;
    return model.periods.flatMap((period, index) => {
      const year = model.forecastEngine.base_years[index];
      const split = year?.cash_tax != null || year?.working_capital != null;
      return rows.flatMap(({ row, comparisonLabel, sourceLabel }) => {
        if (!comparisonLabel) return [];
        const cell = row.cells[period.id];
        if (row.id === "tax_wc" && split) return [];
        if (row.id === "cash_tax" && year?.cash_tax == null) return [];
        if (row.id === "working_capital" && year?.working_capital == null) return [];
        const baseline = cell?.value == null ? "Not recorded" : cell.display;
        const evaluated = results?.cells[cellKey(row.id, period.id)];
        return [
          {
            period: period.label,
            label: comparisonLabel,
            sourceLabel,
            baseline,
            sandbox: evaluated?.isScrubbed ? evaluated.display : baseline,
            exact: evaluated?.exactText ?? cell?.value ?? null,
            difference: exactDifference(cell?.value, evaluated?.exactText ?? cell?.value),
          },
        ];
      });
    });
  }, [scenario, deltas, dirty]);

  function setDelta(driver: SandboxDriver, value: number, unit: string) {
    if (unit !== DRIVER_UNIT) {
      setUnitError(
        unit.trim()
          ? "Forecast driver must use percentage points."
          : `Forecast driver ${driver} requires a unit.`,
      );
      return;
    }
    if (!available?.[driver]) return;
    setUnitError("");
    const delta = clampDriverDelta(driver, value);
    const driverEdit =
      activeDriverEdit.current?.driver === driver ? activeDriverEdit.current : { driver };
    activeDriverEdit.current = driverEdit;
    setEdits((history) => {
      const current = history.at(-1) ?? BASELINE;
      if (current.deltas[driver] === delta) return history;
      const preceding = current.driverEdit === driverEdit ? history.slice(0, -1) : history;
      if (preceding.at(-1)?.deltas[driver] === delta) return preceding;
      return [
        ...preceding,
        { ...current, driverEdit, deltas: { ...current.deltas, [driver]: delta } },
      ];
    });
  }

  function finishDriverEdit() {
    activeDriverEdit.current = undefined;
  }

  function putCapex(capex: DatedCapex, index?: number) {
    finishDriverEdit();
    const error = validateCapex(capex, schedule);
    setUnitError(error);
    if (error) return;
    setEdits((history) => {
      const current = history.at(-1) ?? BASELINE;
      const datedCapex =
        index === undefined
          ? [...current.datedCapex, capex]
          : current.datedCapex.map((prior, position) => (position === index ? capex : prior));
      return [...history, { ...current, datedCapex }];
    });
  }

  function removeCapex(index: number) {
    finishDriverEdit();
    setUnitError("");
    setEdits((history) => {
      const current = history.at(-1) ?? BASELINE;
      const datedCapex = current.datedCapex.filter((_, position) => position !== index);
      return [...history, { ...current, datedCapex }];
    });
  }

  function undo() {
    finishDriverEdit();
    setEdits((history) => (history.length > 1 ? history.slice(0, -1) : history));
    setUnitError("");
  }

  function reset() {
    finishDriverEdit();
    setEdits([BASELINE]);
    setUnitError("");
  }

  function save() {
    finishDriverEdit();
    if ((!liquidity && !comparison) || (liquidity && "error" in liquidity)) return;
    const { reportBaselineStale } = checkpoints;
    const latestFirst = comparison?.slice().reverse();
    const tax = latestFirst?.find(({ label }) => label === "Cash tax");
    const workingCapital = latestFirst?.find(({ label }) => label === "Working capital");
    const combined = latestFirst?.find(({ label }) => label === COMBINED_TAX_WC_LABEL);
    const taxMode = tax || workingCapital ? "separate" : "combined";
    return checkpoints.save({
      title: checkpointTitle(issuer, driverDeltas, datedCapex),
      taxMode,
      driverDeltas,
      datedCapex,
      outputs: {
        ...(taxMode === "separate"
          ? {
              cash_tax: reportBaselineStale ? null : (tax?.exact ?? null),
              working_capital: reportBaselineStale ? null : (workingCapital?.exact ?? null),
            }
          : { tax_wc: reportBaselineStale ? null : (combined?.exact ?? null) }),
        annualComparison: reportBaselineStale ? [] : comparison,
        ...(reportBaselineStale ? { annualComparisonUnavailable: true } : {}),
      },
    });
  }

  return {
    mode,
    deltas,
    dirty,
    available,
    comparison,
    setMode,
    setDelta,
    finishDriverEdit,
    reset,
    ...checkpoints,
    save,
    liquidity,
    schedule,
    datedCapex,
    putCapex,
    removeCapex,
    unitError,
    canUndo: edits.length > 1,
    undo,
    isSavedToCheckpoint: matchesCheckpoint(
      checkpoints.savedCheckpoint,
      checkpoints.context?.baseline,
      driverDeltas,
      datedCapex,
    ),
    canSaveCheckpoint:
      checkpoints.canSaveCheckpoint &&
      ((liquidity !== null && !("error" in liquidity)) ||
        (liquidity === null && comparison !== null)),
  };
}

function sameAmount(first: string, second: string) {
  const left = parseBigDecimal(first);
  const right = parseBigDecimal(second);
  return left !== null && right !== null && compare(left, right) === 0;
}

function matchesCheckpoint(
  checkpoint: ScenarioCheckpoint | undefined,
  baseline: BaselineRef | undefined,
  drivers: DriverDelta[],
  capex: DatedCapex[],
) {
  if (
    !checkpoint ||
    !baseline ||
    checkpoint.baseline.runFolder !== baseline.runFolder ||
    checkpoint.baseline.edition !== baseline.edition ||
    checkpoint.baseline.runDigest !== baseline.runDigest
  )
    return false;
  const { driver_deltas: savedDrivers = [], dated_capex: savedCapex } = checkpoint.assumptions;
  return (
    savedDrivers.length === drivers.length &&
    savedCapex.length === capex.length &&
    drivers.every(({ driver, unit, amount }) =>
      savedDrivers.some(
        (saved) =>
          saved.driver === driver && saved.unit === unit && sameAmount(saved.amount, amount),
      ),
    ) &&
    capex.every(({ date, unit, amount }, index) => {
      const saved = savedCapex[index];
      return saved?.date === date && saved.unit === unit && sameAmount(saved.amount, amount);
    })
  );
}

function exactDifference(baseline: string | null | undefined, adjusted: string | null | undefined) {
  const left = parseBigDecimal(baseline);
  const right = parseBigDecimal(adjusted);
  return left === null || right === null
    ? null
    : toExactString(quantizeHalfEven(sub(right, left), 4));
}

type Context = Awaited<ReturnType<typeof getScenarioContext>>;
type TransferResult = Awaited<ReturnType<typeof transferCheckpoint>>;
type ConfirmedSnapshot = Awaited<ReturnType<typeof readBackSnapshot>>;
// The signal can change during an await even when TypeScript keeps its earlier narrowing.
const isAborted = (signal: AbortSignal): boolean => signal.aborted;

type TransferState =
  | {
      status:
        | "idle"
        | "checking"
        | "checkpoint_only"
        | "unavailable"
        | "unconfirmed"
        | "retryable"
        | "version_conflict";
    }
  | { status: "baseline_changed"; conflict: Extract<TransferResult, { error: "baseline_changed" }> }
  | { status: "transferred"; snapshot: ConfirmedSnapshot };

async function recoverTransfer(
  checkpoint: ScenarioCheckpoint,
  operation: PendingTransfer | undefined,
  signal: AbortSignal,
  runFolder: string,
) {
  const current = await getCheckpoint(checkpoint.id, signal);
  const record = operation
    ? current.transfers?.find(({ operationId }) => operationId === operation.operationId)
    : current.transfers?.at(-1);
  if (!record) {
    return {
      state: { status: operation?.versionConflict ? "version_conflict" : "retryable" } as const,
      operation,
    };
  }
  if (record.status === "transferred") {
    const acceptedBaseline = operation ? (operation.acceptedRebase ?? current.baseline) : undefined;
    const snapshot = await readBackSnapshot(record, current, signal, acceptedBaseline);
    return {
      state: { status: "transferred", snapshot } as const,
      operation: undefined,
    };
  }
  if (record.status !== "checkpoint_only") return { state: { status: record.status }, operation };
  if (!operation && isDeclinedTransfer(runFolder, current.id, record.operationId)) {
    return { state: { status: "idle" } as const, operation: undefined };
  }
  return {
    state: { status: operation?.versionConflict ? "version_conflict" : "checkpoint_only" } as const,
    operation: operation ?? {
      checkpointId: current.id,
      operationId: record.operationId,
      sourceSnapshotRevisionId: record.sourceSnapshotRevisionId,
      expectedSnapshotVersion: record.expectedSnapshotVersion,
    },
  };
}

function updateWritableSnapshot(context: Context | undefined, snapshot: ConfirmedSnapshot) {
  if (!context?.writableSnapshot || context.writableSnapshot.version > snapshot.version) {
    return context;
  }
  const { id, version, receipt, state } = snapshot;
  return {
    ...context,
    writableSnapshot:
      state === "draft" ? { id, version, runDigest: receipt.baseline.runDigest } : null,
  };
}

function useScenarioCheckpoints(runFolder?: string, reportDeliveryDigest?: string | null) {
  const [loadedContext, setContext] = useState<Context>();
  const [loadedBaseline, setLoadedBaseline] = useState<BaselineRef>();
  const [scenarioContextError, setScenarioContextError] = useState<string | null>(null);
  const [csrf, setCsrf] = useState("");
  const [savedCheckpoint, setSavedCheckpoint] = useState<ScenarioCheckpoint>();
  const [transfer, setTransfer] = useState<TransferState>({ status: "idle" });
  const [operation, setOperation] = useState<PendingTransfer>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const lifecycle = useRef<AbortController | null>(null);
  const saveIntent = useRef<{ key: string; operationId: string } | null>(null);
  const context = loadedContext?.baseline.runFolder === runFolder ? loadedContext : undefined;
  const reportBaselineStale = Boolean(
    context &&
    ((reportDeliveryDigest !== undefined && context.baseline.runDigest !== reportDeliveryDigest) ||
      (loadedBaseline?.runFolder === context.baseline.runFolder &&
        (context.baseline.runDigest !== loadedBaseline.runDigest ||
          context.baseline.edition !== loadedBaseline.edition))),
  );
  const writableSnapshot = context?.writableSnapshot ?? null;
  const canSaveCheckpoint = Boolean(
    csrf &&
    context &&
    (!operation ||
      transfer.status === "version_conflict" ||
      transfer.status === "baseline_changed" ||
      transfer.status === "unavailable" ||
      ((transfer.status === "checkpoint_only" || transfer.status === "retryable") &&
        !writableSnapshot)),
  );

  const refreshContext = useCallback(async (folder: string, signal: AbortSignal) => {
    try {
      const live = await getScenarioContext(folder, signal);
      if (isAborted(signal)) return;
      // The report's selectable models all come from the same loaded publication.
      setLoadedBaseline((baseline) => (baseline?.runFolder === folder ? baseline : live.baseline));
      setContext(live);
      setScenarioContextError(null);
      return live;
    } catch (failure) {
      if (!isAborted(signal)) setScenarioContextError(errorText(failure));
    }
  }, []);

  useEffect(() => {
    if (!runFolder) return;
    const controller = new AbortController();
    const { signal } = controller;
    lifecycle.current = controller;

    async function load(folder: string) {
      const live = await refreshContext(folder, signal);
      if (!live || isAborted(signal)) return;
      let pending = loadPendingTransfer(folder) ?? undefined;
      let checkpoint = live.checkpoints[0];
      const requestedId =
        pending || typeof window === "undefined"
          ? null
          : new URLSearchParams(window.location.search).get("checkpoint");
      const selectedId = pending?.checkpointId ?? requestedId;
      if (selectedId) {
        let selected: ScenarioCheckpoint | undefined;
        try {
          selected =
            live.checkpoints.find(({ id }) => id === selectedId) ??
            (await getCheckpoint(selectedId, signal));
        } catch (failure) {
          if (!(failure instanceof RequestError) || failure.status !== 404) throw failure;
        }
        if (isAborted(signal)) return;
        if (selected?.baseline.runFolder === folder) {
          checkpoint = selected;
        } else if (pending) {
          clearPendingTransfer(folder);
          pending = undefined;
        }
      }
      if (isAborted(signal)) return;
      setSavedCheckpoint(checkpoint);
      if (checkpoint && (pending || checkpoint.transfers?.length)) {
        setOperation(pending);
        setTransfer({ status: "checking" });
        try {
          const recovered = await recoverTransfer(checkpoint, pending, signal, folder);
          if (isAborted(signal)) return;
          if (recovered.state.status === "transferred") {
            const { snapshot } = recovered.state;
            clearPendingTransfer(folder);
            setContext((current) => updateWritableSnapshot(current, snapshot));
          }
          setOperation(recovered.operation);
          setTransfer(recovered.state);
        } catch (failure) {
          if (isAborted(signal)) return;
          setTransfer({ status: "unconfirmed" });
          setError(errorText(failure));
        }
      }
      const token = await getScenarioCsrf(signal);
      if (!isAborted(signal)) setCsrf(token);
    }
    void load(runFolder).catch((failure: unknown) => {
      if (!isAborted(signal)) setError(errorText(failure));
    });
    return () => {
      controller.abort();
      lifecycle.current = null;
    };
  }, [refreshContext, runFolder]);

  async function perform(action: (signal: AbortSignal) => Promise<void>) {
    const signal = lifecycle.current?.signal;
    if (lock.current || !signal || isAborted(signal)) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await action(signal);
    } catch (failure) {
      if (!isAborted(signal)) setError(errorText(failure));
    } finally {
      lock.current = false;
      if (!isAborted(signal)) setBusy(false);
    }
  }

  function save(edits: CheckpointEdits) {
    if (!runFolder || !context || !canSaveCheckpoint) return;
    if (reportBaselineStale && edits.driverDeltas.length > 0) {
      setError(
        "The report baseline changed since this page loaded. Reload the report to recalculate annual drivers against the latest baseline before saving.",
      );
      return;
    }
    const payload = { ...edits, baseline: context.baseline };
    const key = JSON.stringify(payload);
    return perform(async (signal) => {
      if (saveIntent.current?.key !== key) {
        saveIntent.current = { key, operationId: crypto.randomUUID() };
      }
      const checkpoint = await saveCheckpoint(
        { ...payload, operationId: saveIntent.current.operationId },
        csrf,
      );
      if (isAborted(signal)) return;
      setSavedCheckpoint(checkpoint);
      setTransfer({ status: "idle" });
      if (operation) {
        clearPendingTransfer(runFolder);
        setOperation(undefined);
      }
      if (typeof window !== "undefined") {
        const nextUrl = new URL(window.location.href);
        nextUrl.searchParams.set("checkpoint", checkpoint.id);
        window.history.replaceState(window.history.state, "", nextUrl);
      }
    });
  }

  function declineRebase() {
    if (!runFolder || lock.current || transfer.status !== "baseline_changed") return;
    if (operation) {
      const { checkpointId, operationId } = operation;
      saveDeclinedTransfer(runFolder, { checkpointId, operationId });
    }
    clearPendingTransfer(runFolder);
    setOperation(undefined);
    setTransfer({ status: "idle" });
  }

  function send(acceptedRebase?: BaselineRef) {
    if (!runFolder || !csrf || !savedCheckpoint || !writableSnapshot) return;
    const checkpoint = savedCheckpoint;
    return perform(async (signal) => {
      const start = operation ?? {
        checkpointId: checkpoint.id,
        operationId: crypto.randomUUID(),
        sourceSnapshotRevisionId: writableSnapshot.id,
        expectedSnapshotVersion: writableSnapshot.version,
      };
      const pending = { ...start, ...(acceptedRebase ? { acceptedRebase } : {}) };
      if (!operation) clearDeclinedTransfer(runFolder, checkpoint.id);
      savePendingTransfer(runFolder, pending);
      setOperation(pending);
      setTransfer({ status: "checking" });

      try {
        const result = await transferCheckpoint(checkpoint.id, pending, csrf);
        if (isAborted(signal)) return;
        if ("error" in result) {
          if (result.error === "baseline_changed") {
            setTransfer({ status: "baseline_changed", conflict: result });
          } else {
            const conflict = { ...pending, versionConflict: true } as const;
            setOperation(conflict);
            setTransfer({ status: "version_conflict" });
            savePendingTransfer(runFolder, conflict);
          }
          await refreshContext(runFolder, signal);
          return;
        }
        if (result.status !== "transferred") {
          setTransfer({ status: result.status });
          return;
        }
        if (
          result.operationId !== pending.operationId ||
          String(result.sourceSnapshotRevisionId) !== String(pending.sourceSnapshotRevisionId) ||
          result.committedSnapshotVersion !== pending.expectedSnapshotVersion + 1
        ) {
          throw new Error("The Snapshot transfer did not match this request.");
        }
        const snapshot = await readBackSnapshot(
          result,
          checkpoint,
          signal,
          pending.acceptedRebase ?? checkpoint.baseline,
        );
        if (isAborted(signal)) return;
        clearPendingTransfer(runFolder);
        setOperation(undefined);
        setTransfer({ status: "transferred", snapshot });
        setContext((current) => updateWritableSnapshot(current, snapshot));
      } catch (failure) {
        if (isAborted(signal)) return;
        setTransfer({ status: "unconfirmed" });
        throw failure;
      }
    });
  }

  function checkTransfer() {
    if (!runFolder || !savedCheckpoint) return;
    const checkpoint = savedCheckpoint;
    return perform(async (signal) => {
      const recovered = await recoverTransfer(checkpoint, operation, signal, runFolder);
      if (isAborted(signal)) return;
      if (recovered.state.status === "transferred") {
        const { snapshot } = recovered.state;
        clearPendingTransfer(runFolder);
        setContext((current) => updateWritableSnapshot(current, snapshot));
      }
      setOperation(recovered.operation);
      setTransfer(recovered.state);
    });
  }

  return {
    context,
    reportBaselineStale,
    scenarioContextError,
    savedCheckpoint,
    transfer,
    error,
    busy,
    canSaveCheckpoint,
    canTransfer: Boolean(csrf && writableSnapshot),
    canRetryTransfer: Boolean(csrf && operation),
    save,
    send,
    declineRebase,
    checkTransfer,
  };
}
