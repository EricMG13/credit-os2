import { ProgressBar } from "@/components/base/progress-indicators/progress-indicators";
import { StatusBadge } from "@/components/status/StatusBadge";
import { cx } from "@/utils/cx";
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
      className={cx("flex flex-wrap items-center gap-x-2 gap-y-1", className)}
    >
      <StatusBadge set="Status" state={badgeState(budget.state)} label={budget.state} />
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
      {budget.state === "Stopped" && budget.cause !== null && budget.cause !== "" && (
        <span className="text-small text-[var(--cs-ink)]">{budget.cause}</span>
      )}
      {budget.state === "Stopped" && budget.since !== null && budget.since !== "" && (
        <time dateTime={budget.since} className="text-small text-text-small-strong">
          {budget.since}
        </time>
      )}
      {remedy !== null && <span className="text-small text-text-small-strong">{remedy}</span>}
    </div>
  );
}
