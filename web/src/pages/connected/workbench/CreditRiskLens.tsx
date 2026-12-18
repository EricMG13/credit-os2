import { Expanding } from "@/components/kit/Expanding";
import { DownsideRecoveryRow } from "./DownsideRecoveryRow";
import { MaturityCovenantsCards } from "./MaturityCovenantsCards";
import { isEligibleRun } from "./workbenchApi";
import type { LocalTrace, QueryRow } from "./workbenchTypes";

type Props = {
  rows: readonly QueryRow[];
  snapshotRevision: string;
  onIssuer: (k: string, e: { target: Element }) => void;
  onTrace: (id: string, rev: string, trigger: Element, localTrace?: LocalTrace) => void;
};

export function CreditRiskLens({ rows, snapshotRevision, onIssuer, onTrace }: Props) {
  const ok = rows.filter(isEligibleRun);
  const miss = ok.length
    ? [
        !ok.some(
          (r) => r.maturities?.annual_bars.length || r.maturities?.total_liquidity != null,
        ) && "Maturity & liquidity not supplied",
        !ok.some((r) => r.covenants?.tests?.length) && "Covenants & headroom not supplied",
        !ok.some((r) =>
          r.downside?.dumbbells.some((d) => d.base_value != null || d.downside_value != null),
        ) && `Downside stress not supplied (0 of ${String(ok.length)} issuers)`,
        !ok.some((r) => Object.values(r.recovery?.scenarios ?? {}).some((s) => s.classes.length)) &&
          "Recovery by scenario not supplied",
      ].filter((x): x is string => Boolean(x))
    : [];
  const trace = (id: string, { target }: { target: Element }, localTrace?: LocalTrace) => {
    if (localTrace) onTrace(id, snapshotRevision, target, localTrace);
    else onTrace(id, snapshotRevision, target);
  };
  return (
    <div className="grid min-w-0 gap-4" role="region" aria-label="Credit risk workspace">
      {!ok.length ? (
        <p className="cs-cov-card text-small text-text-small-strong">
          No eligible issuers in scope for Credit Risk summaries (Unverified and Test preview runs
          are excluded).
        </p>
      ) : (
        <>
          <MaturityCovenantsCards rows={ok} onIssuer={onIssuer} onTrace={trace} />
          <DownsideRecoveryRow rows={ok} onIssuer={onIssuer} onTrace={trace} />
        </>
      )}
      {miss.length > 0 && (
        <Expanding
          defaultOpen
          className="justify-self-start text-small text-text-small-strong"
          summary={`What's missing · ${String(miss.length)}`}
          triggerClassName="cs-cov-flag inline-flex min-h-8 items-center rounded-[var(--cs-radius-chip)] px-1.5 text-caption text-text-small-strong"
        >
          <p className="px-3 py-1">{miss.join(" · ")}</p>
        </Expanding>
      )}
    </div>
  );
}
