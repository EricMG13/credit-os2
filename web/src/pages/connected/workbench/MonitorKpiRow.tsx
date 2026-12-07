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
  const rating = m.medianRank === null ? "–" : (ratings[m.medianRank - 1] ?? "–");
  const pulse = fund
    ? [`${counts(states, fund.complianceCounts)} (of ${String(fund.limits.length)})`]
    : m.rvLoaded
      ? [
          <>
            {`Median Mid 3Y DM ${displayNumber(m.medianDm, "bps")}`}
            {m.medianDm != null && (
              <MonitorTrace id={m.medianDmTraceId} label="median Mid 3Y DM" onTrace={onTrace} />
            )}
          </>,
          <>
            {`Median Δ1M Price Change ${displayNumber(m.medianChange, "pts")}`}
            {m.medianChange != null && (
              <MonitorTrace
                id={m.medianChangeTraceId}
                label="median monthly price change"
                onTrace={onTrace}
              />
            )}
          </>,
          "computed",
        ]
      : ["RV Book not loaded"];
  const coverage = fund ? (
    <>
      <span>{String(fund.matchedPositions)} Covered</span> ·{" "}
      <span>{String(fund.uncoveredHoldings.length)} Uncovered</span>
    </>
  ) : (
    counts(delivery, m.runStates)
  );
  const tiles = [
    [
      "Scope Coverage",
      coverage,
      fund?.weightLabel && serviceText(fund.weightLabel),
      `Rated: ${String(m.rated)} of ${String(total)}`,
    ],
    [
      "Composite Rating & Outlook",
      <>
        {`Median ${rating} · computed · ${String(m.rated)} / ${String(total)} rated`}
        {m.medianRank != null && (
          <MonitorTrace
            id={m.medianRankTraceId}
            label="median composite rating"
            onTrace={onTrace}
          />
        )}
      </>,
      counts(Object.keys(m.outlooks).sort(), m.outlooks) || "–",
      `${String(stated)} / ${String(m.rated)} outlook or watch stated`,
    ],
    [
      "Proposed Rec Mix",
      showRec ? counts(recs, m.recommendations) : "Select a recommendation reference",
      showRec && `${String(m.cappedCount)} capped · Proposed`,
    ],
    [fund ? "Mandate Pulse" : "Market Pulse", ...pulse],
  ] as const;
  return (
    <div className="cs-cov-card grid grid-cols-4 divide-x divide-border-hairline">
      {tiles.map(([title, ...lines]) => (
        <section key={title} className="min-w-0 space-y-1.5 p-3 text-small tabular-nums">
          <h3 className="font-semibold text-text-primary">{title}</h3>
          {lines.filter(Boolean).map((line, i) => (
            <p key={i} className={i === 2 && !fund ? "text-text-small-strong" : undefined}>
              {line}
            </p>
          ))}
        </section>
      ))}
    </div>
  );
}
