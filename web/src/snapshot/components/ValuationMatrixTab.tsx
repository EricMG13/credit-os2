// Tab 3: the Credit Score x Valuation matrix with a what-if preview, each reference portfolio's
// limits, and the 17-factor rubric as a table.
import { useState } from "react";
import { lookupMatrix } from "../engines/recommendationEngine";
import type { RecommendationPortfolio, SnapshotPayload } from "../types";
import { BUTTON, orDash, Panel, SELECTED, Table } from "./Panel";
import { TraceButton } from "./TraceButton";

const LEVELS = [1, 2, 3, 4, 5] as const;

function Matrix({ payload }: { payload: SnapshotPayload }) {
  const { matrixRules: rules, creditScore } = payload.recommendations;
  const [preview, setPreview] = useState<readonly [number, number] | null>(null);
  const valuation = Number(payload.kpis.valuation.value);
  const nameOf = (code: number | null) =>
    code === null ? "–" : `${String(code)} · ${rules.recommendationNames[code - 1] ?? "–"}`;
  const rowName = (level: number) => rules.scoreNames[level - 1] ?? String(level);
  const [previewScore, previewValuation] = preview ?? [0, 0];
  return (
    <Panel
      title="Recommendation matrix"
      action={
        preview !== null && (
          <button
            type="button"
            className={`${BUTTON} text-action hover:bg-action-subtle`}
            onClick={() => {
              setPreview(null);
            }}
          >
            Reset preview
          </button>
        )
      }
    >
      <table className="w-full text-center text-sm text-text-primary">
        <thead>
          <tr className="text-xs text-text-secondary">
            <th scope="col" className="text-left font-medium">
              Credit score
            </th>
            {LEVELS.map((level) => (
              <th key={level} scope="col" className="font-medium">
                Valuation {level}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {LEVELS.map((score) => (
            <tr
              key={score}
              className={`border-t border-border-hairline ${score === creditScore.score ? SELECTED : ""}`}
            >
              <th scope="row" className="py-1 text-left font-medium">
                {rowName(score)}
              </th>
              {LEVELS.map((level) => {
                const label = nameOf(lookupMatrix(score, level));
                return (
                  <td key={level} className={level === valuation ? "bg-surface-subtle" : ""}>
                    <button
                      type="button"
                      aria-label={`${rowName(score)}, valuation ${String(level)}: ${label}`}
                      aria-pressed={score === previewScore && level === previewValuation}
                      className={`${BUTTON} w-full hover:bg-surface-subtle aria-pressed:outline-2 aria-pressed:outline-focus aria-pressed:outline-solid`}
                      onClick={() => {
                        setPreview([score, level]);
                      }}
                    >
                      {label}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {preview !== null && (
        <p className="pt-2 text-sm text-text-primary">
          Preview: {rowName(previewScore)} with valuation {previewValuation} gives{" "}
          {nameOf(lookupMatrix(previewScore, previewValuation))}
        </p>
      )}
    </Panel>
  );
}

function Rules({ rules }: { rules: SnapshotPayload["recommendations"]["matrixRules"] }) {
  const lines = [
    `A credit score needs ${String(rules.minScored)} scored factors.`,
    `${rules.floorFactors.join(" or ")} at level 5 holds the score to at least ${String(rules.floorLevel)}; a mean between two scores rounds to the weaker.`,
    `Valuation band edges against the rating-bucket median (bps): ${rules.bandEdges.join(", ")}.`,
    `A rating bucket needs ${String(rules.minNames)} names.`,
  ];
  return (
    <Panel title="Matrix rules">
      <ul className="text-sm text-text-primary">
        {lines.map((line) => (
          <li key={line} className="border-t border-border-hairline py-1">
            {line}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function Limits({ portfolio }: { portfolio: RecommendationPortfolio }) {
  const notes = [
    portfolio.heldToMw ? "Held to 3 · MW" : "",
    portfolio.breachedLimits.length > 0
      ? `Limits breached: ${portfolio.breachedLimits.join(", ")}`
      : "",
    portfolio.notReadLimits.length > 0
      ? `Limits not read: ${portfolio.notReadLimits.join(", ")}`
      : "",
    portfolio.message,
  ].filter(Boolean);
  return (
    <section aria-label={portfolio.name} className="space-y-2 border-t border-border-hairline py-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-medium text-text-primary">{portfolio.name}</h3>
        <TraceButton traceId={portfolio.traceId} label={portfolio.name} />
      </div>
      <p className="text-xs text-text-secondary">
        As of {orDash(portfolio.asOf)} · {portfolio.state} · weight {orDash(portfolio.weight)}{" "}
        {portfolio.weightNote} · eligible {portfolio.eligible.join(", ") || "–"} · proposed{" "}
        {orDash(portfolio.proposedName)}
      </p>
      {notes.map((note) => (
        <p key={note} className="text-xs text-pastel-amber-ink">
          {note}
        </p>
      ))}
      {portfolio.medians.length > 0 && (
        <Table
          heads={["Asset type", "Bucket", "Median", "Names", "Measure"]}
          rows={portfolio.medians.map((m) => [
            m.assetType,
            m.bucket,
            orDash(m.median),
            m.names,
            <span key="m">
              {orDash(m.measure)}
              {m.underFive && <span className="text-pastel-amber-ink"> · &lt; 5 names</span>}
            </span>,
          ])}
        />
      )}
      {portfolio.ratingLimits.length > 0 && (
        <Table
          heads={["Parameter", "Bucket outcomes"]}
          rows={portfolio.ratingLimits.map((limit) => [
            limit.parameter,
            limit.outcomes.map((o) => `${o.bucket}: ${o.outcome}`).join(" · "),
          ])}
        />
      )}
      {portfolio.priceFloors.length > 0 && (
        <Table
          heads={["Price floor", "Floor"]}
          rows={portfolio.priceFloors.map((f) => [f.parameter, f.floor])}
        />
      )}
    </section>
  );
}

export function ValuationMatrixTab({ payload }: { payload: SnapshotPayload }) {
  const { scorecard, recommendations } = payload;
  return (
    <>
      <Matrix payload={payload} />
      <Rules rules={recommendations.matrixRules} />
      <Panel title="Portfolio reference limits">
        {recommendations.portfolios.map((portfolio) => (
          <Limits key={portfolio.key} portfolio={portfolio} />
        ))}
      </Panel>
      <Panel title="Risk rubric factors">
        <Table
          heads={["Factor", "Level", "Basis", ""]}
          rows={scorecard.factors.map((f) => [
            f.factor,
            f.level ?? "–",
            orDash(f.basis),
            <TraceButton key="t" traceId={f.traceId} label={f.factor} />,
          ])}
        />
        {scorecard.assessments.length > 0 && (
          <Table
            heads={["Assessment", "View", ""]}
            rows={scorecard.assessments.map((a) => [
              a.label,
              orDash(a.value),
              <TraceButton key="t" traceId={a.traceId} label={a.label} />,
            ])}
          />
        )}
      </Panel>
    </>
  );
}
