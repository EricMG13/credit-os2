import type { TrancheProposal } from "@/pages/connected/publishedReport";
import { Badge } from "./base/badges/badges";

// Matches _MIN_PROVISIONAL_SCORED in recommendation.py.
const MIN_PROVISIONAL_SCORED = 8;

export function TrancheProposalRows({ proposals }: { proposals: readonly TrancheProposal[] }) {
  const badge = "bg-surface-subtle text-caption text-text-small-strong";
  return (
    <ul
      aria-label="Tranche proposals"
      className="divide-y divide-border-hairline text-small tabular-nums"
    >
      {proposals.map((proposal) => {
        const { credit_score: score, mandate_adjusted_call: adjusted, valuation } = proposal;
        const indicative = proposal.indicative_badge ?? valuation.indicative_badge;
        const provisionalScore = score.status === "Provisional";
        const total = score.total_factors === undefined ? "" : ` of ${String(score.total_factors)}`;
        const scoreValue = score.composite_score ? ` · ${score.composite_score}` : "";
        const provisionalLabel = provisionalScore
          ? `Provisional credit score${scoreValue}`
          : "Provisional";
        return (
          <li key={proposal.instrument_id} className="grid min-w-0 gap-2 py-2">
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span className="min-w-0 font-medium wrap-break-word text-text-primary">
                {proposal.instrument_id}
              </span>
              {provisionalScore || proposal.provisional ? (
                <Badge size="sm" className={badge}>
                  {provisionalLabel}
                </Badge>
              ) : null}
              {indicative ? (
                <Badge size="sm" className={badge}>
                  {indicative}
                </Badge>
              ) : null}
            </div>
            <dl className="flex flex-wrap gap-x-6 gap-y-1 text-text-small-strong">
              <div className="flex flex-wrap items-baseline gap-x-2">
                <dt>{adjusted ? "Uncapped call" : "Proposed call"}</dt>
                <dd className="font-medium text-text-primary">{proposal.uncapped_call}</dd>
              </div>
              {adjusted ? (
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <dt>Mandate-adjusted call</dt>
                  <dd className="font-medium text-text-primary">{adjusted}</dd>
                </div>
              ) : null}
            </dl>
            <p className="text-caption text-text-small-strong">
              <span>
                {score.status} · {score.scored_count}
                {total} factors scored
              </span>
              {score.status === "Full" ? scoreValue : null}
            </p>
            {score.status === "Not Scored" ? (
              <p className="text-caption text-text-small-strong">
                A provisional score needs at least {MIN_PROVISIONAL_SCORED} scored factors.
              </p>
            ) : null}
            {proposal.mandate_cap_reason ? (
              <p className="text-caption text-text-small-strong">
                Mandate cap: {proposal.mandate_cap_reason}
              </p>
            ) : null}
            {valuation.withheld_reason ? (
              <p className="text-caption text-text-small-strong">
                Valuation withheld:{" "}
                {valuation.withheld_reason === "Missing Spread"
                  ? "No usable price talk or spread was supplied for this tranche."
                  : valuation.withheld_reason}
              </p>
            ) : null}
            {score.missing_core_factors?.length ? (
              <p className="text-caption text-text-small-strong">
                Unscored core factors: {score.missing_core_factors.join(", ")}
              </p>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
