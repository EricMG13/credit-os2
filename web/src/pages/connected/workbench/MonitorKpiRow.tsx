import type { ReactNode } from "react";
import { displayNumber } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { MonitorTrace } from "./IssuerInspector";
import type { QueryPayload, TraceAction } from "./workbenchTypes";

const ratings =
  "AAA AA+ AA AA- A+ A A- BBB+ BBB BBB- BB+ BB BB- B+ B B- CCC+ CCC CCC- CC C SD/RD D".split(" ");
const recs = ["Strong OW", "Modest OW", "MW", "Modest UW", "Strong UW", "Blank", "N/A"];
const delivery = ["Delivered", "Partial", "Unverified"];
const states = ["compliant", "watch", "breached", "unknown"];
const counts = (labels: string[], values: Record<string, number>) =>
  labels.map((l) => `${String(values[l] ?? 0)} ${serviceText(l)}`).join(" · ");

function KpiValue({ children }: { children: ReactNode }) {
  return (
    <span className="text-h2 whitespace-nowrap text-text-primary tabular-nums">{children}</span>
  );
}

function countValues(labels: readonly string[], values: Record<string, number>) {
  return labels.map((label, index) => (
    <span key={label}>
      {index > 0 && " · "}
      <span className="inline-block whitespace-nowrap">
        <KpiValue>{values[label] ?? 0}</KpiValue> {serviceText(label)}
      </span>
    </span>
  ));
}

export function MonitorKpiRow({
  data,
  showRec,
  onTrace,
}: {
  data: QueryPayload;
  showRec: boolean;
  onTrace?: TraceAction;
}) {
  const { monitor: m, portfolioSummary: fund, totalCount: total } = data;
  if (!m) return null;
  const stated = Object.values(m.outlooks).reduce((s, c) => s + c, 0);
  const hasPreview =
    data.excludedCounts.preview > 0 || data.rows.some((r) => r.runState === "Test preview");
  const scopeCount = `${String(total)} ${total === 1 ? "issuer" : "issuers"} in scope`;
  const rating = m.medianRank === null ? "–" : (ratings[m.medianRank - 1] ?? "–");
  const pulse = fund
    ? [
        <>
          {countValues(states, fund.complianceCounts)} (of {fund.limits.length})
        </>,
      ]
    : m.rvLoaded
      ? [
          <>
            Median mid 3Y DM <KpiValue>{displayNumber(m.medianDm, "bps")}</KpiValue>
            {m.medianDm != null && (
              <MonitorTrace id={m.medianDmTraceId} label="median Mid 3Y DM" onTrace={onTrace} />
            )}
          </>,
          <>
            Median Δ1M price change <KpiValue>{displayNumber(m.medianChange, "pts")}</KpiValue>
            {m.medianChange != null && (
              <MonitorTrace
                id={m.medianChangeTraceId}
                label="median monthly price change"
                onTrace={onTrace}
              />
            )}
          </>,
        ]
      : ["Spreads and price changes unavailable"];
  const coverage = fund
    ? countValues(["Covered", "Uncovered"], {
        Covered: fund.matchedPositions,
        Uncovered: fund.uncoveredHoldings.length,
      })
    : countValues(delivery, m.runStates);
  const tiles = [
    ["Scope coverage", coverage, fund?.weightLabel && serviceText(fund.weightLabel)],
    [
      "Composite rating & outlook",
      <>
        Median <KpiValue>{rating}</KpiValue>
        {m.medianRank != null && (
          <MonitorTrace
            id={m.medianRankTraceId}
            label="median composite rating"
            onTrace={onTrace}
          />
        )}
      </>,
      `Eligible rated: ${String(m.rated)} of ${scopeCount}`,
      hasPreview && "Test preview ratings are excluded from aggregates",
      counts(Object.keys(m.outlooks).sort(), m.outlooks) || "–",
      `${String(stated)} / ${String(m.rated)} outlook or watch stated`,
    ],
    [
      "Proposed rec mix",
      showRec ? countValues(recs, m.recommendations) : "No reference selected",
      showRec && `${String(m.cappedCount)} capped · Proposed`,
    ],
    [fund ? "Mandate pulse" : "Market pulse", ...pulse],
  ] as const;
  return (
    <div className="cs-cov-card grid grid-cols-4 divide-x divide-border-hairline">
      {tiles.map(([title, ...lines]) => (
        <section
          key={title}
          className="min-w-0 space-y-1.5 p-3 text-small text-text-small-strong tabular-nums"
        >
          <h2 className="font-semibold text-text-primary">{title}</h2>
          {lines.filter(Boolean).map((line, i) => (
            <p key={i}>{line}</p>
          ))}
        </section>
      ))}
    </div>
  );
}
