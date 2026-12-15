// The issuer's profile as written, and the four qualitative assessments.
import type { Dispatch, SetStateAction } from "react";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import { FIELD_BASE, orDash, Panel } from "./Panel";
import { TraceButton } from "./TraceButton";

function Term({
  term,
  value,
  traceId,
  inputKey,
  mode,
  inputs,
  setAnalyst,
}: {
  term: string;
  value: string | null;
  traceId: string;
  inputKey?: string;
  mode: ViewMode;
  inputs: Readonly<Record<string, string>>;
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
}) {
  const editable = inputKey !== undefined && mode === "edit" && value === null;
  const entered = inputKey !== undefined && inputs[inputKey]?.trim() ? inputs[inputKey] : null;
  return (
    <div className="flex items-start justify-between gap-2 border-t border-border-hairline py-1">
      <div className="min-w-0 flex-1">
        <dt className="text-xs text-text-secondary">{term}</dt>
        <dd className="text-sm text-text-primary">
          {editable ? (
            <input
              aria-label={term}
              className={`${FIELD_BASE} w-full`}
              value={inputs[inputKey] ?? ""}
              onChange={(event) => {
                const next = event.currentTarget.value;
                setAnalyst((state) => ({
                  ...state,
                  inputs: { ...state.inputs, [inputKey]: next },
                }));
              }}
            />
          ) : (
            orDash(value ?? entered)
          )}
        </dd>
      </div>
      <TraceButton traceId={traceId} label={term} />
    </div>
  );
}

export function ProfileAssessments({
  header,
  mode,
  inputs,
  setAnalyst,
}: {
  header: SnapshotPayload["header"];
  mode: ViewMode;
  inputs: Readonly<Record<string, string>>;
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
}) {
  const { company, sector, country, sponsors, ratings, issuerFigi } = header;
  const terms = [
    { term: "Company", ...company },
    { term: "Sector", ...sector },
    { term: "Country", ...country },
    { term: "Sponsors", ...sponsors },
    ...header.shareholders.map((holder, index) => ({
      term: `Shareholder ${String(index + 1)}`,
      ...holder,
    })),
    { term: "Moody's", ...ratings.moodys, inputKey: "profile:moodys" },
    { term: "S&P", ...ratings.sp, inputKey: "profile:sp" },
    { term: "Fitch", ...ratings.fitch, inputKey: "profile:fitch" },
    { term: "Issuer FIGI", ...issuerFigi, inputKey: "profile:issuerFigi" },
  ];
  return (
    <Panel title="Issuer profile">
      <dl className="grid grid-cols-2 gap-x-6 lg:grid-cols-4">
        {terms.map((item) => (
          <Term
            key={item.term}
            term={item.term}
            value={item.value}
            traceId={item.traceId}
            inputKey={"inputKey" in item ? item.inputKey : undefined}
            mode={mode}
            inputs={inputs}
            setAnalyst={setAnalyst}
          />
        ))}
      </dl>
      <dl className="grid grid-cols-4 gap-x-6 pt-2">
        {header.assessments.map((item) => (
          <Term
            key={item.label}
            term={item.label}
            value={item.value}
            traceId={item.traceId}
            mode={mode}
            inputs={inputs}
            setAnalyst={setAnalyst}
          />
        ))}
      </dl>
    </Panel>
  );
}
