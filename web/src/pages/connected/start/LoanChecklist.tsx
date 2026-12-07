import type { LoanId } from "../api";
import { useId } from "react";
import { LOANS_TITLE } from "./plain";
import type { RvMatchView } from "./intake";
import { loanKey, type LoanRow } from "./sector";

const CHECK = "flex items-center gap-2 text-small text-text-primary max-[480px]:min-h-11";

/** One row's words: loan type, ranking, maturity, then the two ids as written. */
const words = (loan: LoanRow | LoanId) =>
  [
    "loanType" in loan && loan.loanType,
    "ranking" in loan && loan.ranking,
    "maturity" in loan && loan.maturity,
    loan.bloomberg_id && `Bloomberg ID ${loan.bloomberg_id}`,
    loan.figi && `FIGI ${loan.figi}`,
  ]
    .filter(Boolean)
    .join(" · ");

/**
 * The issuer's loans from the RV Book match, each ticked or not, no free-text entry. A loan the
 * context holds that the match did not list (an earlier run's) is drawn too, so it can be unticked.
 */
export function LoanChecklist({
  loans,
  matchState,
  ticked,
  onChange,
}: {
  loans: readonly LoanRow[];
  /** The lookup's answer; undefined while it is pending. */
  matchState?: RvMatchView["matchState"];
  ticked: readonly LoanId[];
  onChange: (ids: LoanId[]) => void;
}) {
  const titleId = useId();
  const listed = new Set(loans.map(loanKey));
  const rows: (LoanRow | LoanId)[] = [
    ...loans,
    ...ticked.filter((loan) => !listed.has(loanKey(loan))),
  ];
  const held = new Set(ticked.map(loanKey));
  const toggle = (loan: LoanRow | LoanId, on: boolean) => {
    const key = loanKey(loan);
    const next = rows.filter((row) => (loanKey(row) === key ? on : held.has(loanKey(row))));
    onChange(next.map(({ bloomberg_id, figi }) => ({ bloomberg_id, figi })));
  };
  return (
    <div role="group" aria-labelledby={titleId} className="col-span-full grid min-w-0 gap-1">
      <p id={titleId} className="mb-1 text-small font-medium text-text-primary">
        {LOANS_TITLE}
      </p>
      {rows.length === 0
        ? matchState !== undefined && (
            <p className="text-caption text-text-secondary">
              {matchState === "unique" || matchState === "stale"
                ? "The matched RV Book rows carry no loan id."
                : "No RV Book match."}
            </p>
          )
        : rows.map((loan) => (
            <label key={loanKey(loan)} className={CHECK}>
              <input
                type="checkbox"
                checked={held.has(loanKey(loan))}
                onChange={(event) => {
                  toggle(loan, event.target.checked);
                }}
              />
              {words(loan)}
            </label>
          ))}
    </div>
  );
}
