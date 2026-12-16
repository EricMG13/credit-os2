// The issuer's profile as written, and the four qualitative assessments.
import type { Dispatch, SetStateAction } from "react";
import {
  assessmentKey,
  profileKey,
  resetFieldOverride,
  resolveField,
  setFieldOverride,
  shareholderKey,
} from "../engines/editableFields";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import { EditableText } from "./EditableField";
import { Panel } from "./Panel";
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
  inputKey: string;
  mode: ViewMode;
  inputs: Readonly<Record<string, string>>;
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
}) {
  const field = resolveField(inputs, inputKey, value);
  return (
    <div className="flex items-start justify-between gap-2 border-t border-border-hairline py-1">
      <div className="min-w-0 flex-1">
        <dt className="text-xs text-text-secondary">{term}</dt>
        <dd className="text-sm text-text-primary">
          <EditableText
            label={term}
            field={field}
            mode={mode}
            onChange={(next) => {
              setAnalyst((state) => ({
                ...state,
                inputs: setFieldOverride(state.inputs, inputKey, next, value),
              }));
            }}
            onReset={() => {
              setAnalyst((state) => ({
                ...state,
                inputs: resetFieldOverride(state.inputs, inputKey),
              }));
            }}
          />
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
    { term: "Company", ...company, inputKey: profileKey("company") },
    { term: "Sector", ...sector, inputKey: profileKey("sector") },
    { term: "Country", ...country, inputKey: profileKey("country") },
    { term: "Sponsors", ...sponsors, inputKey: profileKey("sponsors") },
    ...header.shareholders.map((holder, index) => ({
      term: `Shareholder ${String(index + 1)}`,
      ...holder,
      inputKey: shareholderKey(index),
    })),
    { term: "Moody's", ...ratings.moodys, inputKey: profileKey("moodys") },
    { term: "S&P", ...ratings.sp, inputKey: profileKey("sp") },
    { term: "Fitch", ...ratings.fitch, inputKey: profileKey("fitch") },
    { term: "Issuer FIGI", ...issuerFigi, inputKey: profileKey("issuerFigi") },
  ];
  return (
    <Panel title="Issuer profile">
      <dl className="grid grid-cols-2 gap-x-6 lg:grid-cols-4">
        {terms.map((item) => (
          <Term
            key={item.inputKey}
            term={item.term}
            value={item.value}
            traceId={item.traceId}
            inputKey={item.inputKey}
            mode={mode}
            inputs={inputs}
            setAnalyst={setAnalyst}
          />
        ))}
      </dl>
      <dl className="grid grid-cols-4 gap-x-6 pt-2">
        {header.assessments.map((item) => (
          <Term
            key={assessmentKey(item.label)}
            term={item.label}
            value={item.value}
            traceId={item.traceId}
            inputKey={assessmentKey(item.label)}
            mode={mode}
            inputs={inputs}
            setAnalyst={setAnalyst}
          />
        ))}
      </dl>
    </Panel>
  );
}
