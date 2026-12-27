import { ProgressBar } from "@/components/base/progress-indicators/progress-indicators";
import { StatusBadge } from "@/components/status/StatusBadge";
import { cx } from "@/utils/cx";
import type { ReactNode } from "react";
import type { BudgetReply } from "./api";

function badgeState(state: BudgetReply["state"]): "Success" | "Warning" | "Error" {
  if (state === "Stopped") return "Error";
  return state === "Warning" ? "Warning" : "Success";
}

function remedyText(remedy: BudgetReply["remedy"]): string | null {
  if (remedy === "clear") return "An Admin can clear this";
  if (remedy === "raise") return "An Admin can raise the budget";
  return null;
}

function BudgetSegment({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-w-0 items-center gap-2">
      <span aria-hidden="true" className="text-text-small-strong">
        ·
      </span>
      {children}
    </div>
  );
}

export function BudgetMeter({
  budget,
  className,
  showLabel = false,
}: {
  budget: BudgetReply | null;
  className?: string;
  showLabel?: boolean;
}) {
  if (budget === null) {
    return (
      <div
        role="group"
        aria-label="Account budget"
        className={cx("flex flex-wrap items-center gap-2", className)}
      >
        <StatusBadge set="Status" state="Info" label="No budget set" />
      </div>
    );
  }
  const remedy = budget.state === "Stopped" ? remedyText(budget.remedy) : null;
  const clamped =
    budget.percent !== null && Number.isFinite(budget.percent)
      ? Math.min(Math.max(budget.percent, 0), 100)
      : null;

  return (
    <div
      role="group"
      aria-label="Account budget"
      className={cx("flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 tabular-nums", className)}
    >
      <span title={budget.state === "OK" ? "Account monthly budget status" : undefined}>
        <StatusBadge set="Status" state={badgeState(budget.state)} label={budget.state} />
      </span>
      <BudgetSegment>
        {clamped === null || budget.percent === null ? (
          <span className="text-small text-text-small-strong">No budget set</span>
        ) : (
          <ProgressBar
            value={clamped}
            max={100}
            label={`${showLabel ? "Budget used " : ""}${String(budget.percent)}%`}
            className="w-24"
          />
        )}
      </BudgetSegment>
      {budget.state === "Stopped" && budget.cause !== null && budget.cause !== "" && (
        <BudgetSegment>
          <span className="text-small text-[var(--cs-ink)]">{budget.cause}</span>
        </BudgetSegment>
      )}
      {budget.state === "Stopped" && budget.since !== null && budget.since !== "" && (
        <BudgetSegment>
          <time dateTime={budget.since} className="text-small text-text-small-strong">
            {budget.since}
          </time>
        </BudgetSegment>
      )}
      {remedy !== null && (
        <BudgetSegment>
          <span className="text-small text-text-small-strong">{remedy}</span>
        </BudgetSegment>
      )}
    </div>
  );
}
