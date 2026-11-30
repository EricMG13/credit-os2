import { useEffect, useMemo, useRef, useState } from "react";
import { BarChartSquare02, Upload01 } from "@untitledui/icons";
import { CleanEmptyState, InlineLimitation } from "../../../clean-sheet/Limitations";
import { Measured, SIZE, textWidth } from "../report/leads/kit/marks";
import { XScrollFrame, YGrid } from "../report/leads/kit/marks/parts";
import { getStandingPortfolios, type StandingPortfolio } from "../api";
import type { Coverage, Issuer } from "../coverageData";
import { ComputedBadge, IssuerLinks, RatioBar, StatusBadge } from "./cleanSheetParts";
import {
  buildSyntheticExampleHoldings,
  canonicalObligorKey,
  joinHoldingsWithCoverage,
  normalizeKey,
  parseHoldingsCsv,
  parseHoldingsJson,
  type HoldingInput,
} from "./portfolioCsv";
import {
  computeConcentration,
  computeMaturityWalls,
  computePortfolioHealth,
  DEFAULT_MANDATE_CAPS,
  rankVulnerableHoldings,
  simulateWhatIfTrade,
  type ConcentrationDimension,
  type CurrencyMaturityWall,
  type HeadroomStatus,
  type MandateCaps,
} from "./portfolioMath";

const DIMENSION_FILTERS: readonly ("All" | ConcentrationDimension)[] = [
  "All",
  "Single-Obligor",
  "Sector",
  "Rating Tier",
  "Seniority",
  "Currency",
];

function fmtPct(value: number): string {
  return `${value.toFixed(1)}%`;
}

function fmtRatio(value: number | null): string {
  return value === null ? "—" : `${value.toFixed(2)}x`;
}

function statusBadgeProps(status: HeadroomStatus): {
  tone: "computed" | "warning" | "breach";
  label: string;
} {
  if (status === "breach") return { tone: "breach", label: "Breach" };
  if (status === "warning") return { tone: "warning", label: "< 10% headroom" };
  return { tone: "computed", label: "Within cap" };
}

function parseCapInput(raw: string, fallback: number): number {
  const trimmed = raw.trim();
  if (!trimmed) return fallback;
  const n = Number(trimmed);
  return Number.isFinite(n) && n >= 0 ? n : fallback;
}

const WALL_TOP = 20;
const WALL_PLOT_H = 88;
const WALL_BASE = WALL_TOP + WALL_PLOT_H;
const WALL_HEIGHT = WALL_BASE + 24;
const WALL_MIN_SLOT = 56;

/** Vertical SVG column chart for one single-currency maturity wall (years on the X-axis). */
function CurrencyMaturityChart({ wall }: { wall: CurrencyMaturityWall }) {
  const sorted = [...wall.buckets].sort((a, b) => a.year - b.year);
  const maxWeight = Math.max(0, ...sorted.map((bucket) => bucket.weightPct));
  const yTicks =
    maxWeight > 0
      ? [
          { value: 0, label: "0%", at: WALL_BASE },
          { value: maxWeight / 2, label: fmtPct(maxWeight / 2), at: WALL_TOP + WALL_PLOT_H / 2 },
          { value: maxWeight, label: fmtPct(maxWeight), at: WALL_TOP },
        ]
      : [{ value: 0, label: "0%", at: WALL_BASE }];
  const gutter = Math.max(36, ...yTicks.map((tick) => textWidth(tick.label, SIZE.tick) + 10));

  return (
    <div className="grid min-w-0 gap-2">
      <Measured fallback={260}>
        {(measured) => {
          const requiredWidth = gutter + sorted.length * WALL_MIN_SLOT + 8;
          const plotWidth = Math.max(measured, requiredWidth);
          const scrolls = requiredWidth > measured + 1;
          const slot = (plotWidth - gutter - 8) / Math.max(1, sorted.length);
          const barWidth = Math.min(36, slot * 0.56);
          return (
            <XScrollFrame
              scrolls={scrolls}
              label={`${wall.currency} maturity wall, scrolls sideways`}
            >
              <svg
                viewBox={`0 0 ${String(plotWidth)} ${String(WALL_HEIGHT)}`}
                width={scrolls ? plotWidth : "100%"}
                role="img"
                aria-label={`${wall.currency} maturity wall by year`}
                className="block"
              >
                <YGrid ticks={yTicks} from={gutter} to={plotWidth - 8} strong={0} />
                <line
                  x1={gutter}
                  y1={WALL_BASE}
                  x2={plotWidth - 8}
                  y2={WALL_BASE}
                  className="stroke-connector"
                />
                {sorted.map((bucket, idx) => {
                  const centre = gutter + (idx + 0.5) * slot;
                  const height =
                    maxWeight > 0 ? (Math.max(0, bucket.weightPct) / maxWeight) * WALL_PLOT_H : 0;
                  const y = WALL_BASE - height;
                  const label = `${wall.currency} ${String(bucket.year)}: ${fmtPct(bucket.weightPct)} (${bucket.issuers.join(", ")})`;
                  return (
                    <g key={bucket.year} data-maturity-year={bucket.year}>
                      <rect
                        x={centre - barWidth / 2}
                        y={y}
                        width={barWidth}
                        height={height}
                        rx={Math.min(3, height / 2)}
                        className="fill-[var(--cs-accent)]"
                      >
                        <title>{label}</title>
                      </rect>
                      <text
                        data-part="value"
                        x={centre}
                        y={y - 5}
                        textAnchor="middle"
                        fontSize={SIZE.value}
                        className="fill-[var(--cs-ink)] font-mono"
                      >
                        {fmtPct(bucket.weightPct)}
                      </text>
                      <text
                        data-part="year"
                        x={centre}
                        y={WALL_BASE + 16}
                        textAnchor="middle"
                        fontSize={SIZE.tick}
                        className="fill-[var(--cs-ink-secondary)] font-mono"
                      >
                        {String(bucket.year)}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </XScrollFrame>
          );
        }}
      </Measured>
      <ul className="m-0 grid list-none gap-1 p-0 text-caption text-[var(--cs-ink-secondary)]">
        {sorted.map((bucket) => (
          <li key={bucket.year} className="flex flex-wrap items-baseline justify-between gap-2">
            <span className="font-mono font-semibold text-[var(--cs-ink)]">
              {String(bucket.year)}
            </span>
            <span className="cs-num">
              {fmtPct(bucket.weightPct)} ({bucket.issuers.join(", ")})
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

type Props = {
  data: Coverage;
  issuers: readonly Issuer[];
  issuerFilterActive?: boolean;
  selected: string | null;
  onSelect: (issuer: string) => void;
};

/** Page #5 — Portfolio Holdings & Mandate Command Center with deterministic look-through analytics. */
export function PortfolioCommandCenter({
  data,
  issuers,
  issuerFilterActive = issuers.length !== data.issuers.length,
  selected,
  onSelect,
}: Props) {
  const uploadVersion = useRef(0);
  const [holdings, setHoldings] = useState<HoldingInput[]>([]);
  const [sourceLabel, setSourceLabel] = useState<string | null>(null);
  const [isSyntheticSource, setIsSyntheticSource] = useState(false);
  const [parseErrors, setParseErrors] = useState<string[]>([]);
  const [caps, setCaps] = useState<MandateCaps>(DEFAULT_MANDATE_CAPS);
  const [dimension, setDimension] = useState<"All" | ConcentrationDimension>("All");
  const [standing, setStanding] = useState<StandingPortfolio[]>([]);
  const [standingNote, setStandingNote] = useState<string | null>(null);
  const [sellIssuer, setSellIssuer] = useState("");
  const [buyIssuer, setBuyIssuer] = useState("");
  const [tradePctText, setTradePctText] = useState("1.0");

  useEffect(() => {
    const controller = new AbortController();
    getStandingPortfolios(controller.signal).then(
      (res) => {
        if (controller.signal.aborted) return;
        setStanding(res.portfolios);
        setStandingNote(null);
      },
      (err: unknown) => {
        if (controller.signal.aborted) return;
        console.warn("Standing portfolios unavailable:", err);
        setStandingNote(
          "Standing portfolio metadata (/api/reference-portfolios) is offline; upload CSV/JSON holdings or explore with the Synthetic Example Portfolio.",
        );
      },
    );
    return () => {
      controller.abort();
    };
  }, []);

  const joined = useMemo(() => joinHoldingsWithCoverage(holdings, data), [holdings, data]);
  const health = useMemo(() => computePortfolioHealth(joined), [joined]);
  const concentration = useMemo(() => computeConcentration(joined, caps), [joined, caps]);
  const maturityWalls = useMemo(() => computeMaturityWalls(joined), [joined]);
  const vulnerable = useMemo(() => {
    const visible = new Set(issuers.map((issuer) => issuer.key));
    const rows = issuerFilterActive
      ? joined.filter((row) => row.matchedIssuer && visible.has(row.matchedIssuer.key))
      : joined;
    return rankVulnerableHoldings(rows);
  }, [joined, issuers, issuerFilterActive]);

  const issuerLabels = useMemo(() => {
    const labels = new Map<string, string>();
    const names = new Map<string, number>();
    for (const issuer of data.issuers) {
      const name = normalizeKey(issuer.name);
      names.set(name, (names.get(name) ?? 0) + 1);
    }
    for (const issuer of data.issuers) {
      const label =
        (names.get(normalizeKey(issuer.name)) ?? 0) > 1
          ? `${issuer.name} (${issuer.key})`
          : issuer.name;
      labels.set(normalizeKey(issuer.key), label);
    }
    for (const row of joined) {
      const key = canonicalObligorKey(row.input.issuer, data.issuers);
      if (!labels.has(key)) labels.set(key, row.input.issuer);
    }
    return labels;
  }, [data.issuers, joined]);
  const trimCandidates = concentration.filter((entry) => entry.dimension === "Single-Obligor");
  const effectiveSell = trimCandidates.some((entry) => entry.key === sellIssuer)
    ? sellIssuer
    : canonicalObligorKey(joined[0]?.input.issuer ?? "", data.issuers);
  const allCandidateBuyers = [...issuerLabels.keys()].filter((key) => key !== effectiveSell);
  const effectiveBuy = allCandidateBuyers.includes(buyIssuer)
    ? buyIssuer
    : (allCandidateBuyers[0] ?? "");
  const parsedTradePct = tradePctText.trim() === "" ? 0 : Number(tradePctText);
  const whatIf = useMemo(
    () =>
      joined.length > 0 && effectiveSell && effectiveBuy
        ? simulateWhatIfTrade(joined, data, caps, {
            sellIssuer: effectiveSell,
            buyIssuer: effectiveBuy,
            amountPct: Number.isFinite(parsedTradePct) ? parsedTradePct : 0,
          })
        : null,
    [joined, data, caps, effectiveSell, effectiveBuy, parsedTradePct],
  );

  const handleUpload = async (file: File | undefined) => {
    if (!file) return;
    const version = ++uploadVersion.current;
    try {
      const text = await file.text();
      if (version !== uploadVersion.current) return;
      const result = file.name.toLowerCase().endsWith(".json")
        ? parseHoldingsJson(text)
        : parseHoldingsCsv(text);
      const ambiguousNames = [...new Set(result.holdings.map((row) => row.issuer))].flatMap(
        (name) => {
          if (data.issuers.some((issuer) => normalizeKey(issuer.key) === normalizeKey(name)))
            return [];
          const matches = data.issuers.filter(
            (issuer) => normalizeKey(issuer.name) === normalizeKey(name),
          );
          return matches.length > 1
            ? [
                `${name} matches multiple records. Use an issuer key: ${matches.map((issuer) => issuer.key).join(", ")}.`,
              ]
            : [];
        },
      );
      if (ambiguousNames.length > 0) {
        setParseErrors([`${file.name} was not loaded.`, ...ambiguousNames, ...result.errors]);
        return;
      }
      setParseErrors(result.errors);
      if (result.holdings.length > 0) {
        setHoldings(result.holdings);
        setSourceLabel(`Uploaded file: ${file.name}`);
        setIsSyntheticSource(false);
      }
    } catch (err: unknown) {
      if (version !== uploadVersion.current) return;
      console.warn("PortfolioCommandCenter failed to read uploaded holdings file:", err);
      setParseErrors(["Could not read the uploaded holdings file."]);
    }
  };

  const handleLoadSynthetic = () => {
    uploadVersion.current++;
    const example = buildSyntheticExampleHoldings(issuers.length > 0 ? issuers : data.issuers);
    setHoldings(example);
    setParseErrors([]);
    setSourceLabel("Synthetic Example Portfolio (Exploration Only)");
    setIsSyntheticSource(true);
  };

  const filteredConcentration =
    dimension === "All"
      ? concentration
      : concentration.filter((entry) => entry.dimension === dimension);
  const breachCount = concentration.filter((e) => e.status === "breach").length;
  const warningCount = concentration.filter((e) => e.status === "warning").length;

  return (
    <section aria-label="Portfolio" className="grid min-w-0 gap-4">
      <section
        aria-label="Holdings intake and standing portfolios"
        className="cs-cov-card grid gap-3"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-display text-h4 text-[var(--cs-ink)]">
                Holdings intake &amp; standing reference portfolios
              </h3>
              {sourceLabel && (
                <StatusBadge
                  tone={isSyntheticSource ? "warning" : "computed"}
                  label={sourceLabel}
                />
              )}
            </div>
            <p className="m-0 text-small text-[var(--cs-ink-secondary)]">
              Joins uploaded CSV/JSON holdings deterministically to published Coverage runs. Every
              weighted ratio, concentration bar, and What-If trade output is computed transparently
              from explicit inputs.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="cs-util-btn cursor-pointer">
              <Upload01 aria-hidden className="size-4" />
              <span>Upload CSV / JSON</span>
              <input
                type="file"
                accept=".csv,.json"
                aria-label="Upload holdings CSV or JSON"
                onChange={(e) => {
                  void handleUpload(e.currentTarget.files?.[0]);
                }}
                className="sr-only"
              />
            </label>
            {holdings.length > 0 && (
              <>
                <button type="button" onClick={handleLoadSynthetic} className="cs-util-btn">
                  Load Synthetic Example Portfolio
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setHoldings([]);
                    setSourceLabel(null);
                    setIsSyntheticSource(false);
                    setParseErrors([]);
                  }}
                  className="cs-util-btn"
                >
                  Clear holdings
                </button>
              </>
            )}
          </div>
        </div>

        {parseErrors.length > 0 && (
          <InlineLimitation tone="warning" label="Holdings validation">
            {parseErrors.join(" ")}
          </InlineLimitation>
        )}

        {standing.length > 0 ? (
          <div className="flex flex-wrap items-center gap-2 border-t border-[var(--cs-border)] pt-3 text-caption text-[var(--cs-ink-secondary)]">
            <span className="font-semibold text-[var(--cs-ink)]">
              Standing reference portfolios:
            </span>
            {standing.map((item) => (
              <StatusBadge
                key={item.key}
                tone={item.error || item.failure ? "warning" : "neutral"}
                label={`${item.name}: ${item.positions !== null ? `${String(item.positions)} pos` : "empty"}${item.as_of ? ` (${item.as_of})` : ""}`}
                title={item.error ?? item.failure?.message ?? undefined}
              />
            ))}
          </div>
        ) : (
          standingNote && (
            <p className="m-0 border-t border-[var(--cs-border)] pt-2 text-caption text-[var(--cs-ink-muted)]">
              {standingNote}
            </p>
          )
        )}
      </section>

      {holdings.length === 0 ? (
        <CleanEmptyState
          title="No portfolio holdings loaded"
          description="Upload a CSV or JSON holdings file (issuer, weightPct, rating, seniority, currency, sector, maturityYear), or load the explicitly badged Synthetic Example Portfolio matched to loaded Coverage issuers."
          action={{ label: "Load Synthetic Example Portfolio", onPress: handleLoadSynthetic }}
          icon={BarChartSquare02}
        />
      ) : (
        <>
          <div className="cs-cov-kpi-grid">
            <div className="cs-cov-kpi">
              <span className="cs-cov-kpi-label">Weighted Net Leverage</span>
              <span className="cs-cov-kpi-value">{fmtRatio(health.weightedNetLeverage)}</span>
              <span className="cs-cov-kpi-sub">
                <ComputedBadge formula="Σ(weightPct × Net Leverage) / leverageCoveredWeightPct" />{" "}
                over {fmtPct(health.leverageCoveredWeightPct)} NAV
              </span>
            </div>
            <div className="cs-cov-kpi">
              <span className="cs-cov-kpi-label">Weighted Interest Cover</span>
              <span className="cs-cov-kpi-value">{fmtRatio(health.weightedInterestCover)}</span>
              <span className="cs-cov-kpi-sub">
                <ComputedBadge formula="Σ(weightPct × Interest Cover) / coverCoveredWeightPct" />{" "}
                over {fmtPct(health.coverCoveredWeightPct)} NAV
              </span>
            </div>
            <div className="cs-cov-kpi">
              <span className="cs-cov-kpi-label">Assessment Coverage</span>
              <span className="cs-cov-kpi-value">{fmtPct(health.coveredWeightPct)}</span>
              <span className="cs-cov-kpi-sub">
                <ComputedBadge formula="Σ(weightPct where status = covered) vs total NAV weight" />{" "}
                of {fmtPct(health.totalWeightPct)} NAV · Partial {fmtPct(health.partialWeightPct)} ·
                Missing {fmtPct(health.missingWeightPct)} · Stale {fmtPct(health.staleWeightPct)}
              </span>
            </div>
            <div className="cs-cov-kpi">
              <span className="cs-cov-kpi-label">Mandate Headroom Alerts</span>
              <span className="cs-cov-kpi-value">
                {String(breachCount)} breach · {String(warningCount)} &lt;10%
              </span>
              <span className="cs-cov-kpi-sub">
                <ComputedBadge formula="breach: weight > cap; warning: (cap - weight) / cap < 10%" />
              </span>
            </div>
          </div>

          {health.actionList.length > 0 && (
            <section
              aria-label="Coverage gaps and stale assessment action list"
              className="cs-cov-card grid gap-2"
            >
              <h4 className="font-display text-h4 text-[var(--cs-ink)]">
                Immediate PM Action List — Missing, Partial, or Stale Coverage
              </h4>
              <ul className="m-0 grid list-none gap-1.5 p-0 text-small">
                {health.actionList.map((item, idx) => (
                  <li
                    key={`${item.issuer}-${String(idx)}`}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--cs-radius-chip)] bg-[var(--cs-surface-muted)] px-3 py-2"
                  >
                    <span className="font-medium text-[var(--cs-ink)]">{item.issuer}</span>
                    <span className="text-[var(--cs-ink-secondary)]">{item.detail}</span>
                    <StatusBadge tone="warning" label={item.status} />
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section
            aria-label="Mandate concentration and headroom"
            className="cs-cov-card grid gap-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <h4 className="font-display text-h4 text-[var(--cs-ink)]">
                  Multi-Dimensional Mandate &amp; Concentration Bars
                </h4>
                <ComputedBadge formula="sum(weightPct) by dimension vs cap; <10% remaining triggers warning" />
              </div>
              <div
                role="group"
                aria-label="Concentration dimension"
                className="flex flex-wrap gap-1.5"
              >
                {DIMENSION_FILTERS.map((item) => (
                  <button
                    key={item}
                    type="button"
                    aria-pressed={dimension === item}
                    onClick={() => {
                      setDimension(item);
                    }}
                    className="cs-util-btn"
                  >
                    {item}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6">
              {(
                [
                  ["Single-Obligor cap %", "singleObligorMaxPct"],
                  ["Sector cap %", "sectorMaxPct"],
                  ["CCC & Below cap %", "cccMaxPct"],
                  ["Unrated cap %", "unratedMaxPct"],
                  ["Currency cap %", "currencyMaxPct"],
                  ["Seniority cap %", "seniorityMaxPct"],
                ] as const
              ).map(([label, key]) => (
                <label key={key} className="grid gap-1 text-caption text-[var(--cs-ink-secondary)]">
                  {label}
                  <input
                    type="number"
                    min={0}
                    step="0.5"
                    aria-label={label}
                    value={String(caps[key])}
                    onChange={(e) => {
                      const raw = e.currentTarget.value;
                      setCaps((prev) => ({
                        ...prev,
                        [key]: parseCapInput(raw, prev[key]),
                      }));
                    }}
                    className="cs-cov-input cs-num"
                  />
                </label>
              ))}
            </div>

            <div className="grid gap-2 md:grid-cols-2">
              {filteredConcentration.map((entry) => {
                const badge =
                  entry.capPct === null
                    ? { tone: "neutral" as const, label: "No cap set" }
                    : statusBadgeProps(entry.status);
                const pctOfCap =
                  entry.capPct === null
                    ? entry.weightPct
                    : entry.capPct > 0
                      ? (entry.weightPct / entry.capPct) * 100
                      : entry.weightPct > 0
                        ? 100
                        : 0;
                const barTone =
                  entry.status === "breach"
                    ? "breach"
                    : entry.status === "warning"
                      ? "warning"
                      : "accent";
                return (
                  <div
                    key={`${entry.dimension}-${entry.key}`}
                    className="grid gap-1.5 rounded-[var(--cs-radius-control)] border border-[var(--cs-border)] bg-[var(--cs-surface-muted)] p-3"
                  >
                    <div className="flex items-center justify-between gap-2 text-small">
                      <span className="font-semibold text-[var(--cs-ink)]">
                        <span className="text-caption font-normal text-[var(--cs-ink-muted)]">
                          {entry.dimension} ·{" "}
                        </span>
                        {entry.dimension === "Single-Obligor"
                          ? issuerLabels.get(entry.key)
                          : entry.label}
                      </span>
                      <StatusBadge tone={badge.tone} label={badge.label} />
                    </div>
                    <RatioBar
                      percent={pctOfCap}
                      tone={barTone}
                      label={`${entry.dimension} ${entry.label} ${fmtPct(entry.weightPct)}`}
                    />
                    <div className="flex items-center justify-between text-caption text-[var(--cs-ink-secondary)]">
                      <span className="cs-num">Held: {fmtPct(entry.weightPct)}</span>
                      <span className="cs-num">
                        {entry.capPct !== null && entry.headroomPct !== null
                          ? `Cap: ${fmtPct(entry.capPct)} · Headroom: ${fmtPct(entry.headroomPct)}`
                          : "Uncapped dimension"}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          <section
            aria-label="Portfolio single-currency maturity walls"
            className="cs-cov-card grid min-w-0 gap-4"
          >
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="font-display text-h4 text-[var(--cs-ink)]">
                Single-Currency Maturity Walls
              </h4>
              <ComputedBadge formula="Sum of held weightPct per maturity year within one currency; currencies never mixed" />
            </div>
            <div className="grid min-w-0 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {maturityWalls.map((wall) => (
                <div
                  key={wall.currency}
                  className="grid min-w-0 gap-2 rounded-[var(--cs-radius-control)] border border-[var(--cs-border)] bg-[var(--cs-surface-muted)] p-3"
                >
                  <div className="flex items-center justify-between">
                    <strong className="text-small text-[var(--cs-ink)]">
                      {wall.currency} book
                    </strong>
                    <span className="cs-num text-caption text-[var(--cs-ink-secondary)]">
                      Total: {fmtPct(wall.totalWeightPct)}
                    </span>
                  </div>
                  {wall.buckets.length === 0 ? (
                    <p className="m-0 text-caption text-[var(--cs-ink-muted)]">
                      No maturity years supplied for {wall.currency} holdings.
                    </p>
                  ) : (
                    <CurrencyMaturityChart wall={wall} />
                  )}
                  {wall.unscheduledWeightPct > 0 && (
                    <p className="m-0 text-caption text-[var(--cs-ink-muted)]">
                      Unscheduled maturity: {fmtPct(wall.unscheduledWeightPct)}
                    </p>
                  )}
                </div>
              ))}
            </div>
          </section>

          <section
            aria-label="Downside and vulnerability ranking"
            className="cs-cov-card grid gap-3"
          >
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="font-display text-h4 text-[var(--cs-ink)]">
                Downside &amp; Vulnerability Ranking
              </h4>
              <ComputedBadge formula="Sorted by highest Net Leverage, tightest Interest Cover, nearest maturity" />
            </div>
            {issuerFilterActive && (
              <p className="text-small text-text-secondary">
                {vulnerable.length} matching holdings. Portfolio totals and mandate checks use all
                holdings.
              </p>
            )}
            <div className="cs-cov-table-wrap">
              <table aria-label="Portfolio vulnerability ranking" className="cs-cov-table">
                <thead>
                  <tr>
                    <th>Rank</th>
                    <th>Issuer</th>
                    <th>Weight (% NAV)</th>
                    <th>Net Leverage</th>
                    <th>Interest Cover</th>
                    <th>Maturity Year</th>
                    <th>Rating · Currency</th>
                    <th>Coverage</th>
                    <th>Library</th>
                  </tr>
                </thead>
                <tbody>
                  {vulnerable.map((row, idx) => {
                    const matched = joined.find(
                      (j) => j.input.issuer === row.issuer,
                    )?.matchedIssuer;
                    return (
                      <tr key={`${row.issuer}-${String(idx)}`}>
                        <td className="cs-num font-mono">{String(idx + 1)}</td>
                        <th scope="row" className="font-semibold text-[var(--cs-ink)]">
                          {matched ? (
                            <button
                              type="button"
                              aria-pressed={matched.key === selected}
                              onClick={() => {
                                onSelect(matched.key);
                              }}
                              className="cursor-pointer text-left hover:text-[var(--cs-accent)]"
                            >
                              {issuerLabels.get(normalizeKey(matched.key))}
                            </button>
                          ) : (
                            row.issuer
                          )}
                        </th>
                        <td className="cs-num font-mono">{fmtPct(row.weightPct)}</td>
                        <td className="cs-num font-mono">{fmtRatio(row.netLeverage)}</td>
                        <td className="cs-num font-mono">{fmtRatio(row.interestCover)}</td>
                        <td className="cs-num font-mono">
                          {row.maturityYear !== null ? String(row.maturityYear) : "—"}
                        </td>
                        <td>
                          {row.rating} · {row.currency}
                        </td>
                        <td>
                          <StatusBadge
                            tone={row.coverageStatus === "covered" ? "computed" : "warning"}
                            label={row.coverageStatus}
                          />
                        </td>
                        <td>
                          <IssuerLinks
                            name={matched?.name ?? row.issuer}
                            folder={row.reportFolder}
                          />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section aria-label="What-If trade impact sandbox" className="cs-cov-card grid gap-4">
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="font-display text-h4 text-[var(--cs-ink)]">
                Interactive What-If Trade Impact Sandbox
              </h4>
              <ComputedBadge
                whatIf
                formula="Weight-conserving trim/add swap recomputing obligor, sector, mandate headroom & weighted Net Leverage"
              />
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="grid gap-1 text-caption text-[var(--cs-ink-secondary)]">
                Trim issuer (held)
                <select
                  aria-label="Trim issuer"
                  value={effectiveSell}
                  onChange={(e) => {
                    setSellIssuer(e.currentTarget.value);
                  }}
                  className="cs-cov-input"
                >
                  {trimCandidates.map((row) => (
                    <option key={row.key} value={row.key}>
                      {issuerLabels.get(row.key)} ({fmtPct(row.weightPct)})
                    </option>
                  ))}
                </select>
              </label>
              <label className="grid gap-1 text-caption text-[var(--cs-ink-secondary)]">
                Trim / Add weight (% NAV)
                <input
                  type="number"
                  min={0}
                  step="0.25"
                  aria-label="What-If trade weight percent"
                  value={tradePctText}
                  onChange={(e) => {
                    setTradePctText(e.currentTarget.value);
                  }}
                  className="cs-cov-input cs-num"
                />
              </label>
              <label className="grid gap-1 text-caption text-[var(--cs-ink-secondary)]">
                Add issuer (held or Coverage)
                <select
                  aria-label="Add issuer"
                  value={effectiveBuy}
                  onChange={(e) => {
                    setBuyIssuer(e.currentTarget.value);
                  }}
                  className="cs-cov-input"
                >
                  {allCandidateBuyers.map((key) => (
                    <option key={key} value={key}>
                      {issuerLabels.get(key)}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {whatIf &&
              Number.isFinite(parsedTradePct) &&
              parsedTradePct > whatIf.appliedPct + 1e-9 && (
                <InlineLimitation tone="warning" label="Trade clamped">
                  Requested trim {fmtPct(parsedTradePct)} exceeded held weight{" "}
                  {fmtPct(whatIf.sellBeforePct)}; simulation clamped to {fmtPct(whatIf.appliedPct)}.
                </InlineLimitation>
              )}

            {whatIf && whatIf.buyBeforePct === 0 && (
              <p className="m-0 text-caption text-[var(--cs-ink-secondary)]">
                Unheld watchlist buy defaults to {whatIf.buyRating} rating · {whatIf.buySeniority}{" "}
                seniority · {whatIf.buyCurrency} currency for mandate checks.
              </p>
            )}

            {whatIf ? (
              <div className="cs-cov-table-wrap">
                <table aria-label="What-If before and after impact" className="cs-cov-table">
                  <thead>
                    <tr>
                      <th>Metric / Dimension</th>
                      <th>Before</th>
                      <th>After (computed · what-if)</th>
                      <th>Headroom / Delta</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <th scope="row">{issuerLabels.get(effectiveSell)} (Single-Obligor)</th>
                      <td className="cs-num font-mono">{fmtPct(whatIf.sellBeforePct)}</td>
                      <td className="cs-num font-mono">{fmtPct(whatIf.sellAfterPct)}</td>
                      <td>
                        <StatusBadge {...statusBadgeProps(whatIf.sellObligorAfterStatus)} />
                      </td>
                    </tr>
                    <tr>
                      <th scope="row">{issuerLabels.get(effectiveBuy)} (Single-Obligor)</th>
                      <td className="cs-num font-mono">{fmtPct(whatIf.buyBeforePct)}</td>
                      <td className="cs-num font-mono">{fmtPct(whatIf.buyAfterPct)}</td>
                      <td>
                        <StatusBadge {...statusBadgeProps(whatIf.buyObligorAfterStatus)} />
                      </td>
                    </tr>
                    {whatIf.sectorImpacts.map((sec) => (
                      <tr key={sec.sector}>
                        <th scope="row">Sector: {sec.sector}</th>
                        <td className="cs-num font-mono">{fmtPct(sec.beforePct)}</td>
                        <td className="cs-num font-mono">{fmtPct(sec.afterPct)}</td>
                        <td>
                          <StatusBadge {...statusBadgeProps(sec.statusAfter)} />
                        </td>
                      </tr>
                    ))}
                    <tr>
                      <th scope="row">Portfolio-Weighted Net Leverage</th>
                      <td className="cs-num font-mono">
                        {fmtRatio(whatIf.beforeNetLeverage)} (
                        {fmtPct(whatIf.beforeLeverageCoveredPct)})
                      </td>
                      <td className="cs-num font-mono">
                        {fmtRatio(whatIf.afterNetLeverage)} (
                        {fmtPct(whatIf.afterLeverageCoveredPct)})
                      </td>
                      <td className="cs-num font-mono">
                        {whatIf.leverageDelta === null
                          ? "—"
                          : `${whatIf.leverageDelta >= 0 ? "+" : ""}${whatIf.leverageDelta.toFixed(2)}x`}
                      </td>
                    </tr>
                    <tr>
                      <th scope="row">Mandate Alerts (Breaches / &lt;10% Warnings)</th>
                      <td className="cs-num font-mono">
                        {String(whatIf.beforeBreaches)} / {String(whatIf.beforeWarnings)}
                      </td>
                      <td className="cs-num font-mono">
                        {String(whatIf.afterBreaches)} / {String(whatIf.afterWarnings)}
                      </td>
                      <td>
                        <StatusBadge
                          tone={whatIf.weightConserved ? "computed" : "warning"}
                          label={`Weight ${fmtPct(whatIf.afterTotalWeightPct)}`}
                        />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="m-0 text-small text-[var(--cs-ink-muted)]">
                Select two distinct issuers and a positive trade weight (≤ trimmed holding weight)
                to simulate before/after mandate &amp; leverage impact.
              </p>
            )}
          </section>
        </>
      )}
    </section>
  );
}
