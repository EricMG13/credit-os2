// One column per reference portfolio: the proposed recommendation and the analyst's own view.
import type { Dispatch, SetStateAction } from "react";
import { CheckCircle } from "@untitledui/icons";
import type {
  AnalystState,
  PortfolioOverride,
  RecommendationPortfolio,
  SnapshotPayload,
  ViewMode,
} from "../types";
import { QUIET_SELECT_CLASS } from "./EditableField";
import { BUTTON, FIELD, orDash, Panel, portfolioNotes } from "./Panel";
import { TraceButton } from "./TraceButton";

const VIEWS = ["Strong OW", "Modest OW", "MW", "Modest UW", "Strong UW", "Pass"] as const;
const NO_OVERRIDE: PortfolioOverride = { view: null, confirmed: false };
const SIGN_OFF = [
  { key: "analystName", label: "Analyst name", type: "text" },
  { key: "reviewDate", label: "Review date", type: "date" },
] as const;
const OUTLINE_BTN = "snap-no-print border border-border-container text-text-primary";

function statusOf(confirmed: boolean, contradicted: boolean, proposed: boolean): string {
  if (confirmed) return "Confirmed";
  if (!proposed) return "–";
  return contradicted ? "Proposed · to review" : "Proposed";
}

function Notes({ portfolio }: { portfolio: RecommendationPortfolio }) {
  const notes = portfolioNotes(portfolio);
  return notes.map((note) => (
    <p key={note} className="text-xs text-pastel-amber-ink">
      {note}
    </p>
  ));
}

function Portfolio({
  portfolio,
  override,
  contradicted,
  mode,
  onOverride,
}: {
  portfolio: RecommendationPortfolio;
  override: PortfolioOverride;
  contradicted: boolean;
  mode: ViewMode;
  onOverride: (next: PortfolioOverride) => void;
}) {
  const { name, proposedCode, proposedName } = portfolio;
  const view = override.view ?? (override.confirmed ? proposedName : null);
  const flagged = proposedName !== null || override.view !== null;
  const codeTone = proposedCode === null ? "text-text-secondary" : "text-text-primary";
  const warn = flagged && contradicted && !override.confirmed;
  const statusTone = warn ? "text-pastel-amber-ink" : "text-action";
  return (
    <div className="min-w-56 flex-1 space-y-1 px-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-medium text-text-primary">{name}</h3>
        <TraceButton traceId={portfolio.traceId} label={name} />
      </div>
      <p className="text-xs text-text-secondary">As of {orDash(portfolio.asOf)}</p>
      <p className={`text-lg font-medium ${codeTone}`}>
        {proposedCode === null ? "–" : `${String(proposedCode)} · ${orDash(proposedName)}`}
      </p>
      <p data-testid={`status-${portfolio.key}`} className={`text-xs font-medium ${statusTone}`}>
        {statusOf(override.confirmed, contradicted, flagged)}
      </p>
      <p className="text-xs text-text-secondary">
        Weight {orDash(portfolio.weight)} {portfolio.weightNote}
      </p>
      <Notes portfolio={portfolio} />
      {mode === "edit" ? (
        <div className="flex items-end gap-2 pt-1">
          <select
            aria-label={`Analyst view for ${name}`}
            className={QUIET_SELECT_CLASS}
            value={override.view ?? ""}
            onChange={(event) => {
              const chosen = VIEWS.find((item) => item === event.target.value) ?? null;
              onOverride({ view: chosen, confirmed: false });
            }}
          >
            <option value="">–</option>
            {VIEWS.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
          <button
            type="button"
            aria-label={`Confirm ${name}`}
            aria-pressed={override.confirmed}
            disabled={override.view === null && proposedName === null}
            className={`${BUTTON} ${OUTLINE_BTN} disabled:text-text-disabled`}
            onClick={() => {
              onOverride({ ...override, confirmed: !override.confirmed });
            }}
          >
            {override.confirmed && <CheckCircle className="h-4 w-4" aria-hidden="true" />}
            {override.confirmed ? "Confirmed" : "Confirm"}
          </button>
        </div>
      ) : (
        view !== null && <p className="text-sm text-text-primary">Analyst view: {view}</p>
      )}
    </div>
  );
}

export function RecommendationsStrip({
  recommendations,
  mode,
  analyst,
  setAnalyst,
}: {
  recommendations: SnapshotPayload["recommendations"];
  mode: ViewMode;
  analyst: AnalystState;
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
}) {
  const contradicted = recommendations.d666Review.contradictions.length > 0;
  const visibleSignOff = SIGN_OFF.filter(({ key }) => analyst[key].trim() !== "");
  return (
    <Panel title="Portfolio recommendations">
      <div className="flex flex-wrap gap-y-3 divide-x divide-border-hairline">
        {recommendations.portfolios.map((portfolio) => (
          <Portfolio
            key={portfolio.key}
            portfolio={portfolio}
            override={analyst.portfolios[portfolio.key] ?? NO_OVERRIDE}
            contradicted={contradicted}
            mode={mode}
            onOverride={(next) => {
              setAnalyst((state) => ({
                ...state,
                portfolios: { ...state.portfolios, [portfolio.key]: next },
              }));
            }}
          />
        ))}
        {mode === "edit" ? (
          <div className="min-w-48 space-y-2 px-3">
            {SIGN_OFF.map(({ key, label, type }) => (
              <label key={key} className="block text-xs text-text-secondary">
                {label}
                <input
                  type={type}
                  className={FIELD}
                  value={analyst[key]}
                  onChange={(event) => {
                    const { value } = event.target;
                    setAnalyst((state) => ({ ...state, [key]: value }));
                  }}
                />
              </label>
            ))}
          </div>
        ) : (
          visibleSignOff.length > 0 && (
            <div className="min-w-48 space-y-2 px-3">
              {visibleSignOff.map(({ key, label }) => (
                <div key={key} className="text-xs text-text-secondary">
                  {label}
                  <span className="block text-sm text-text-primary">{analyst[key]}</span>
                </div>
              ))}
            </div>
          )
        )}
      </div>
    </Panel>
  );
}
