import { FORECAST_INPUTS } from "../../publishedReport";
import { forecastHandoff, forecastInput } from "../ForecastRecord";
import { drawsNothing } from "./read";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";

const PRESENT_MODEL: ModuleSlotContent = {
  presentation: "tile",
  sectionLines: [],
  content: null,
};

export const FORWARD_SLOT = {
  id: "forward-model",
  size: "table",
  label: "Model",
  title: "Forward model",
} as const;

type ForwardSlotProps = {
  entry: LeadProps["entry"];
  // EvidenceGaps can supply just the handoff entries. Slot callers can also lack a run manifest.
  view: Pick<LeadProps["view"], "entries" | "previewForecast"> &
    Partial<Pick<LeadProps["view"], "models">>;
  run: Pick<LeadProps["run"], "folder" | "forecastWithheld"> &
    Partial<Pick<LeadProps["run"], "modules">>;
};

/** Resolve presence against the output that actually owns the forecast or retained preview. */
export function forwardSlotState({ entry, view, run }: ForwardSlotProps) {
  if (drawsNothing(entry)) return null;
  const published =
    view.models?.some((model) => forecastHandoff(model, view.entries, run.folder) === entry) ??
    false;
  const replay = view.previewForecast;
  const hasModel =
    published || (replay?.handoff === entry && replay.forecastDigest === entry.output.sha256);
  const input = forecastInput(entry);
  const inputSections = entry.sections.filter(({ heading }) => heading === FORECAST_INPUTS);
  // The reason belongs to the run's delivered default, even while another saved version is open.
  const withheld =
    !hasModel && run.modules?.["CP-2G"]?.default === entry.output.id
      ? run.forecastWithheld
      : undefined;
  return {
    workspace: hasModel || input !== null,
    inputLine: input?.line,
    withheld,
    unreadable: !hasModel && !input && inputSections.length !== 0,
    unreadableLine: inputSections.length === 1 ? inputSections[0]?.line : undefined,
    unfilled: !hasModel && !input && !withheld && inputSections.length === 0,
  };
}

/** Slot accounting without importing the Forecast workspace or its charts. */
export const FORWARD_SLOTS_FOR_GAPS: readonly ModuleSlot[] = [
  {
    ...FORWARD_SLOT,
    read: (lead) => {
      const state = forwardSlotState(lead);
      return state && { ...PRESENT_MODEL, unfilled: state.unfilled ? true : undefined };
    },
  },
];
