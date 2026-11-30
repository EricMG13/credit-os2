import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { BarChartSquare02, RefreshCw01, Upload01 } from "@untitledui/icons";
import { CleanEmptyState, InlineLimitation } from "../../../clean-sheet/Limitations";
import { getStandingPortfolios } from "../api";
import {
  evidenceLink,
  factsOf,
  latestRun,
  type Coverage,
  type CoverageRun,
  type Fact,
  type Issuer,
} from "../coverageData";
import { writtenUnit } from "../moneyUnits";
import { ComputedBadge, IssuerLinks, RatioBar, StatusBadge } from "./cleanSheetParts";
import { parseCsvRows } from "./portfolioCsv";

const YIELD_FIELD = "cp-3d/yield-against-maturity/yield";

const DAILY_HIT_CAP = 500_000;
const DAILY_HIT_SAFE = 400_000; // 80% safety floor
const REALTIME_SUB_CAP = 3_500;
const REALTIME_SUB_WARN = 3_000;
const MONTHLY_ID_LOW = 4_000;
const MONTHLY_ID_HIGH = 7_000;

type RefreshCadence = "manual" | "eod" | "2x" | "4x";
const CADENCE_META: Record<RefreshCadence, { label: string; runsPerDay: number; note: string }> = {
  manual: { label: "Manual only (on-demand)", runsPerDay: 1, note: "1 manual pull on demand" },
  eod: { label: "EOD (1×/day)", runsPerDay: 1, note: "Bounded end-of-day loop (1×/day)" },
  "2x": { label: "2×/day", runsPerDay: 2, note: "Bounded twice-daily loop" },
  "4x": { label: "4×/day", runsPerDay: 4, note: "Bounded 4× daily loop" },
};

type RvRow = {
  issuer: Issuer;
  run: CoverageRun;
  fact: Fact;
  tranche: string;
  identifier: string;
  currency: string;
  yieldDisplay: string;
  maturity: string;
  quoteDate: string | null;
};

type CsvInspection = {
  fileName: string;
  kind: "csv" | "xlsx";
  bytes: number;
  rowCount: number | null;
  formulaCells: number | null;
  realtimeBdpCells: number | null;
  uniquePairs: number | null;
  bloombergErrors: string[];
  note: string;
};

function inferCurrency(unit?: string): string {
  const trimmed = unit?.trim();
  if (!trimmed) return "Not stated";
  const m = /\b(USD|EUR|GBP|CHF|CAD|AUD)\b|\b(US\$)/i.exec(trimmed);
  if (m?.[2]) return "USD";
  if (m?.[1]) return m[1].toUpperCase();
  return /^%(?:\s|$)|\bbps\b/i.test(trimmed) ? "Unspecified" : trimmed;
}

function extractIdentifier(fact: Fact): string {
  const combined = `${fact.row ?? ""} ${fact.basis ?? ""}`;
  const figi = /\bBBG[A-Z0-9]{9}\b/.exec(combined)?.[0];
  if (figi) return figi;
  const ticker = /\b[A-Z0-9]{2,8}\s+\d+(?:\.\d+)?\s+\d{2}\/\d{2}\/\d{2,4}\b/.exec(combined)?.[0];
  return ticker ?? "Not stated in snapshot";
}

function writtenMaturity(fact: Fact): string {
  const year = /\b(?:due|matures|maturing)\s+(20\d{2})$/i.exec(fact.row?.trim() ?? "")?.[1];
  return year && fact.row?.match(/\b(?:due|matures|maturing)\b/gi)?.length === 1
    ? `${year} (from row label)`
    : "Not typed";
}

function inspectCsvText(fileName: string, bytes: number, text: string): CsvInspection {
  const { rows, unclosedQuote } = parseCsvRows(text);
  const formulaRx = /^=\s*(?:_xlfn\.)?(BDP|BDH|BDS|BQL)\s*\(/i;
  const errRx = /#N\/A\s+(?:Daily Capacity|Limit:\s*Real-time|Limit|Review|N\/A)/gi;
  let formulaCells = 0;
  let realtimeBdpCells = 0;
  const pairs = new Set<string>();
  // Only standalone calls with scalar literal IDs and fields establish a pair.
  const literalPair =
    /^\s*"([^"]+)"\s*,\s*"\s*([A-Z0-9_]+)\s*"\s*(?:,\s*(?:"[^"]*"|[A-Z0-9_.$-]+)\s*)*\)$/i;
  let allPairsKnown = !unclosedQuote;
  const errors = new Set<string>();
  for (const cells of rows) {
    for (const cell of cells) {
      const trimmedCell = cell.trim();
      const fm = formulaRx.exec(trimmedCell);
      if (fm?.[1]) {
        formulaCells += 1;
        if (fm[1].toUpperCase() === "BDP") realtimeBdpCells += 1;
        const pair = literalPair.exec(trimmedCell.slice(fm[0].length));
        const security = pair?.[1]?.trim().replace(/\s+/g, " ").toUpperCase();
        if (fm[1].toUpperCase() === "BQL" || !security || !pair?.[2]) allPairsKnown = false;
        else pairs.add(JSON.stringify([security, pair[2].toUpperCase()]));
      }
      for (const em of trimmedCell.matchAll(errRx)) errors.add(em[0]);
    }
  }
  return {
    fileName,
    kind: "csv",
    bytes,
    rowCount: Math.max(0, rows.length - 1),
    formulaCells,
    realtimeBdpCells,
    uniquePairs: allPairsKnown ? pairs.size : null,
    bloombergErrors: [...errors],
    note: unclosedQuote
      ? `Parsed ${String(rows.length)} CSV rows with an unclosed quote.`
      : `Parsed ${String(rows.length)} CSV rows in browser.`,
  };
}

type QuotaCardSpec = {
  title: string;
  tone: "accent" | "warning" | "breach";
  badgeLabel: string;
  inputLabel: string;
  ariaLabel: string;
  value: number | null;
  onChange: (next: number) => void;
  percent: number | null;
  barLabel: string;
  help: ReactNode;
};

function QuotaMeterCard({ card }: { card: QuotaCardSpec }) {
  return (
    <div className="grid gap-2 rounded-[var(--cs-radius-control)] border border-[var(--cs-border)] bg-[var(--cs-surface-muted)] p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-small font-semibold text-[var(--cs-ink)]">{card.title}</span>
        <StatusBadge
          tone={card.tone === "accent" ? "computed" : card.tone}
          label={card.badgeLabel}
        />
      </div>
      <label className="grid gap-1 text-caption text-[var(--cs-ink-secondary)]">
        {card.inputLabel}
        <input
          type="number"
          min={0}
          aria-label={card.ariaLabel}
          value={card.value ?? ""}
          onChange={(e) => {
            card.onChange(parseNonNegInt(e.currentTarget.value, 0));
          }}
          className="cs-cov-input cs-num"
        />
      </label>
      {card.percent !== null && <RatioBar percent={card.percent} tone={card.tone} label={card.barLabel} />}
      <p className="m-0 text-caption text-[var(--cs-ink-secondary)]">{card.help}</p>
    </div>
  );
}

function parseNonNegInt(raw: string, fallback: number): number {
  const trimmed = raw.trim();
  if (!trimmed) return fallback;
  const n = Number(trimmed);
  return Number.isFinite(n) && n >= 0 ? Math.floor(n) : fallback;
}

type Props = {
  data: Coverage;
  issuers: readonly Issuer[];
  selected: string | null;
  onSelect: (issuer: string) => void;
};

/** Page #4 — RV Book & Market Data Hub with Bloomberg Desktop quota guardrails. */
export function RvBookHub({ data, issuers, selected, onSelect }: Props) {
  const [cadence, setCadence] = useState<RefreshCadence>("eod");
  const [formulaCells, setFormulaCells] = useState(450);
  const [realtimeSubs, setRealtimeSubs] = useState(180);
  const [monthlyIds, setMonthlyIds] = useState<number | null>(620);
  const [inspection, setInspection] = useState<CsvInspection | null>(null);
  const [checkingRefresh, setCheckingRefresh] = useState(false);
  const [refreshReport, setRefreshReport] = useState<{
    tone: "neutral" | "warning" | "breach";
    summary: string;
    detail: string;
  } | null>(null);
  const uploadSequence = useRef(0);
  const refreshAbortRef = useRef<AbortController | null>(null);

  useEffect(
    () => () => {
      refreshAbortRef.current?.abort();
    },
    [],
  );

  const rvRows = useMemo<RvRow[]>(() => {
    const rows: RvRow[] = [];
    for (const issuer of issuers) {
      const run = latestRun(issuer);
      if (!run) continue;
      const facts = factsOf(data, run.key, YIELD_FIELD);
      for (const fact of facts) {
        const yieldDisplay =
          fact.at === null || fact.gap ? fact.text : writtenUnit(fact.text, fact.unit);
        rows.push({
          issuer,
          run,
          fact,
          tranche: fact.row ?? fact.heading ?? "Not stated",
          identifier: extractIdentifier(fact),
          currency: inferCurrency(fact.unit),
          yieldDisplay,
          maturity: writtenMaturity(fact),
          quoteDate: fact.quoteDate?.trim() || null,
        });
      }
    }
    return rows;
  }, [data, issuers]);

  const meta = CADENCE_META[cadence];
  const plannedDailyHits = formulaCells * meta.runsPerDay;
  const dailyPct = (plannedDailyHits / DAILY_HIT_CAP) * 100;
  const dailyTone =
    plannedDailyHits > DAILY_HIT_CAP
      ? "breach"
      : plannedDailyHits > DAILY_HIT_SAFE
        ? "warning"
        : "accent";
  const subPct = (realtimeSubs / REALTIME_SUB_CAP) * 100;
  const subTone =
    realtimeSubs > REALTIME_SUB_CAP
      ? "breach"
      : realtimeSubs > REALTIME_SUB_WARN
        ? "warning"
        : "accent";
  const monthlyPct = monthlyIds === null ? null : (monthlyIds / MONTHLY_ID_HIGH) * 100;
  const monthlyTone =
    monthlyIds !== null && monthlyIds > MONTHLY_ID_HIGH
      ? "breach"
      : monthlyIds === null || monthlyIds >= MONTHLY_ID_LOW
        ? "warning"
        : "accent";

  const handleFileInspect = async (file: File | undefined) => {
    const sequence = ++uploadSequence.current;
    if (!file) return;
    if (file.name.toLowerCase().endsWith(".csv")) {
      try {
        const text = await file.text();
        if (sequence !== uploadSequence.current) return;
        const parsed = inspectCsvText(file.name, file.size, text);
        setInspection(parsed);
        if (parsed.formulaCells !== null) {
          setFormulaCells(parsed.formulaCells);
        }
        if (parsed.realtimeBdpCells !== null) {
          setRealtimeSubs(parsed.realtimeBdpCells);
        }
        setMonthlyIds(parsed.uniquePairs);
      } catch (err: unknown) {
        if (sequence !== uploadSequence.current) return;
        setMonthlyIds(null);
        console.warn("RvBookHub failed to read CSV file:", err);
        setInspection({
          fileName: file.name,
          kind: "csv",
          bytes: file.size,
          rowCount: null,
          formulaCells: null,
          realtimeBdpCells: null,
          uniquePairs: null,
          bloombergErrors: [],
          note: "Could not read CSV file text in browser.",
        });
      }
      return;
    }
    setMonthlyIds(null);
    setInspection({
      fileName: file.name,
      kind: "xlsx",
      bytes: file.size,
      rowCount: null,
      formulaCells: null,
      realtimeBdpCells: null,
      uniquePairs: null,
      bloombergErrors: [],
      note: "XLSX workbook attached. Browser inspection reads file size only; export sheet as CSV for formula-cell counting or trigger Work PC runner via CREDIT_OS_SECTOR_RV_REFRESH_CMD.",
    });
  };

  const handleRefreshCheck = async () => {
    if (checkingRefresh) return;
    refreshAbortRef.current?.abort();
    const controller = new AbortController();
    refreshAbortRef.current = controller;
    setCheckingRefresh(true);
    try {
      const [contextRes, portfoliosRes] = await Promise.allSettled([
        fetch("/connected/context", { cache: "no-store", signal: controller.signal }),
        getStandingPortfolios(controller.signal),
      ]);
      if (controller.signal.aborted) return;
      const contextStatus =
        contextRes.status === "fulfilled"
          ? `HTTP ${String(contextRes.value.status)}`
          : "unreachable";
      const standingCount =
        portfoliosRes.status === "fulfilled" ? portfoliosRes.value.portfolios.length : null;
      if (contextRes.status === "rejected") {
        console.warn("RvBookHub context readiness check failed:", contextRes.reason);
      }
      if (portfoliosRes.status === "rejected") {
        console.warn("RvBookHub standing portfolio check failed:", portfoliosRes.reason);
      }
      setRefreshReport({
        tone: "warning",
        summary: `Work PC Bloomberg runner (CREDIT_OS_SECTOR_RV_REFRESH_CMD) is not configured on this web server — zero market figures were modified.`,
        detail: `Server check: /connected/context (${contextStatus}); standing portfolios (${standingCount !== null ? `${String(standingCount)} registered` : "unavailable"}). Planned loop (${meta.note}) requires ${plannedDailyHits.toLocaleString("en-US")} hits/day against the 500,000/day Desktop API limit.`,
      });
    } finally {
      if (!controller.signal.aborted) setCheckingRefresh(false);
    }
  };

  const quotaCards: QuotaCardSpec[] = [
    {
      title: "Daily Hit Cap (500,000/day)",
      tone: dailyTone,
      badgeLabel:
        dailyTone === "breach"
          ? "#N/A Daily Capacity risk"
          : dailyTone === "warning"
            ? "> 80% floor (400k+)"
            : "Within 80% floor",
      inputLabel: "Formula cells (security × field)",
      ariaLabel: "Formula cells count",
      value: formulaCells,
      onChange: setFormulaCells,
      percent: dailyPct,
      barLabel: `Daily API hit usage ${dailyPct.toFixed(1)}%`,
      help: (
        <>
          <span className="cs-num">{plannedDailyHits.toLocaleString("en-US")}</span> / 500,000
          hits/day ({String(meta.runsPerDay)}× {meta.label}). Warns above 400,000 hits/day (80%).
        </>
      ),
    },
    {
      title: "Real-Time BDP Subs (3,500 max)",
      tone: subTone,
      badgeLabel:
        subTone === "breach"
          ? "#N/A Limit: Real-time"
          : subTone === "warning"
            ? "> 3,000 subs warning"
            : "Safe concurrency",
      inputLabel: "Active real-time BDP cells",
      ariaLabel: "Active real-time BDP subscriptions",
      value: realtimeSubs,
      onChange: setRealtimeSubs,
      percent: subPct,
      barLabel: `Real-time BDP subscription usage ${subPct.toFixed(1)}%`,
      help: (
        <>
          Above 3,000 subs: prefer Paste-Values snapshots or ≥ 120,000 ms BDP throttle to prevent{" "}
          <code className="font-mono">#N/A Limit: Real-time</code>.
        </>
      ),
    },
    {
      title: "Monthly Unique IDs (~4k–7k/mo)",
      tone: monthlyTone,
      badgeLabel:
        monthlyIds === null
          ? "Unknown from file"
          : monthlyTone === "breach"
            ? "#N/A Limit / Review"
            : monthlyTone === "warning"
              ? "In 4k–7k band"
              : "Below 4,000/mo",
      inputLabel: "Unique (FIGI / ID, field) pairs / mo",
      ariaLabel: "Monthly unique ID pairs",
      value: monthlyIds,
      onChange: setMonthlyIds,
      percent: monthlyPct,
      barLabel: `Monthly unique ID quota ${monthlyPct?.toFixed(1) ?? "unknown"}%`,
      help: (
        <>
          Guarding against <code className="font-mono">#N/A Limit</code> and{" "}
          <code className="font-mono">#N/A Review</code> across monthly security universe refreshes.
        </>
      ),
    },
  ];

  return (
    <section aria-label="RV Book" className="grid min-w-0 gap-4">
      <div className="cs-cov-kpi-grid">
        <div className="cs-cov-kpi">
          <span className="cs-cov-kpi-label">Snapshot RV / market rows</span>
          <span className="cs-cov-kpi-value">{String(rvRows.length)}</span>
          <span className="cs-cov-kpi-sub">
            Across {String(new Set(rvRows.map((r) => r.issuer.key)).size)} of{" "}
            {String(issuers.length)} issuers
          </span>
        </div>
        <div className="cs-cov-kpi">
          <span className="cs-cov-kpi-label">Planned daily hits</span>
          <span className="cs-cov-kpi-value">{plannedDailyHits.toLocaleString("en-US")}</span>
          <span className="cs-cov-kpi-sub">
            <ComputedBadge formula="formulaCells × planned daily refreshes" /> {dailyPct.toFixed(1)}
            % of 500k cap
          </span>
        </div>
        <div className="cs-cov-kpi">
          <span className="cs-cov-kpi-label">Real-time BDP subs</span>
          <span className="cs-cov-kpi-value">{realtimeSubs.toLocaleString("en-US")}</span>
          <span className="cs-cov-kpi-sub">Ceiling: 3,500 active subscriptions</span>
        </div>
        <div className="cs-cov-kpi">
          <span className="cs-cov-kpi-label">Monthly unique pairs</span>
          <span className="cs-cov-kpi-value">{monthlyIds?.toLocaleString("en-US") ?? "Unknown"}</span>
          <span className="cs-cov-kpi-sub">Quota band: ~4,000–7,000 / month</span>
        </div>
      </div>

      <section
        aria-label="Bloomberg Desktop API Quota Guardrails"
        className="cs-cov-card grid gap-4"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-display text-h4 text-[var(--cs-ink)]">
                Bloomberg Desktop API Quota Guardrail &amp; Bounded Refresh
              </h3>
              <ComputedBadge formula="1 hit = 1 security × 1 field" />
            </div>
            <p className="m-0 text-small text-[var(--cs-ink-secondary)]">
              Recommended cadence:{" "}
              <strong>on-demand manual refresh or bounded EOD / 1–4× daily loop</strong> with static
              Paste-Values snapshots. Runner env:{" "}
              <code className="font-mono text-caption">CREDIT_OS_SECTOR_RV_REFRESH_CMD</code>.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="inline-flex items-center gap-2 text-small font-medium text-[var(--cs-ink-secondary)]">
              <span>Loop cadence</span>
              <select
                aria-label="Bounded refresh cadence"
                value={cadence}
                onChange={(e) => {
                  setCadence(e.currentTarget.value as RefreshCadence);
                }}
                className="cs-cov-input w-auto"
              >
                {Object.entries(CADENCE_META).map(([key, item]) => (
                  <option key={key} value={key}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              onClick={() => {
                void handleRefreshCheck();
              }}
              disabled={checkingRefresh}
              className="cs-util-btn"
            >
              <RefreshCw01 aria-hidden className="size-4" />
              <span>{checkingRefresh ? "Checking runner…" : "Refresh Bloomberg Formulas"}</span>
            </button>
          </div>
        </div>

        {refreshReport && (
          <InlineLimitation
            tone={refreshReport.tone === "neutral" ? "scope" : "warning"}
            label="Refresh status"
          >
            {refreshReport.summary} {refreshReport.detail}
          </InlineLimitation>
        )}

        <div className="grid gap-3 md:grid-cols-3">
          {quotaCards.map((card) => (
            <QuotaMeterCard key={card.title} card={card} />
          ))}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--cs-border)] pt-3">
          <label className="inline-flex cursor-pointer items-center gap-2 text-small font-medium text-[var(--cs-ink)]">
            <Upload01 aria-hidden className="size-4 text-[var(--cs-accent)]" />
            <span>Inspect local RV book (.csv / .xlsx)</span>
            <input
              type="file"
              accept=".csv,.xlsx"
              aria-label="Inspect local RV book file"
              onChange={(e) => {
                void handleFileInspect(e.currentTarget.files?.[0]);
              }}
              className="text-caption text-[var(--cs-ink-secondary)]"
            />
          </label>
          {inspection && (
            <div className="text-caption text-[var(--cs-ink-secondary)]">
              <strong>{inspection.fileName}</strong> (
              {String(Math.max(1, Math.round(inspection.bytes / 1024)))} KB) · {inspection.note}
              {inspection.formulaCells !== null &&
                ` Formulas: ${String(inspection.formulaCells)} (${String(inspection.realtimeBdpCells ?? 0)} BDP), unique pairs: ${String(inspection.uniquePairs ?? "unknown")}.`}
              {inspection.bloombergErrors.length > 0 &&
                ` Detected errors: ${inspection.bloombergErrors.join(", ")}.`}
            </div>
          )}
        </div>
      </section>

      {rvRows.length === 0 ? (
        <CleanEmptyState
          title="No RV book or market rows in this snapshot"
          description="Coverage found no typed market yields or RV book instruments in the loaded issuer runs. Publish a run with Market-implied risk or Sector RV book data, or use the Bloomberg Quota Guardrail & CSV inspector above."
          action={{ label: "Open Library", href: "/" }}
          icon={BarChartSquare02}
        />
      ) : (
        <div className="cs-cov-table-wrap">
          <table
            aria-label="RV book instruments and identifier reconciliation"
            className="cs-cov-table"
          >
            <thead>
              <tr>
                <th>Issuer</th>
                <th>Tranche / Facility</th>
                <th>FIGI / Bloomberg ID</th>
                <th>Currency</th>
                <th>Margin / Yield</th>
                <th>Maturity</th>
                <th>Quote date</th>
                <th>Library Report</th>
              </tr>
            </thead>
            <tbody>
              {rvRows.map((row, idx) => (
                <tr
                  key={`${row.issuer.key}-${row.fact.output}-${String(row.fact.line)}-${String(idx)}`}
                >
                  <th scope="row" className="font-semibold text-[var(--cs-ink)]">
                    <button
                      type="button"
                      aria-pressed={row.issuer.key === selected}
                      onClick={() => {
                        onSelect(row.issuer.key);
                      }}
                      className="cursor-pointer text-left hover:text-[var(--cs-accent)]"
                    >
                      {row.issuer.name}
                    </button>
                  </th>
                  <td>{row.tranche}</td>
                  <td className="font-mono text-caption">{row.identifier}</td>
                  <td>{row.currency}</td>
                  <td className="cs-num font-mono">
                    {row.yieldDisplay}{" "}
                    <a
                      href={evidenceLink(row.run, row.fact)}
                      className="text-caption font-sans text-[var(--cs-accent)] underline-offset-2 hover:underline"
                    >
                      Trace
                    </a>
                  </td>
                  <td>{row.maturity}</td>
                  <td className="cs-num">{row.quoteDate ?? "Date not recorded"}</td>
                  <td>
                    <IssuerLinks name={row.issuer.name} folder={row.run.folder} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
