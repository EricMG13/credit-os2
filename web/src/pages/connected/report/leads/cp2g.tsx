import { ForwardForecast } from "../Forecast";
import { forecastInput } from "../ForecastRecord";
import { forwardFindings } from "./cp2gSlots";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { drawsNothing } from "./read";
import type { LeadProps, ModuleSlot } from "./types";

export { leadPath } from "./cp2gPath";

function forwardWorkspace({ entry, view, run }: LeadProps) {
  const key = JSON.stringify([run.folder, entry.output.id, entry.output.sha256]);
  return <ForwardForecast key={key} entry={entry} view={view} run={run} />;
}

export const ForwardLead = withDraws(function ForwardLead(lead: LeadProps) {
  return drawsNothing(lead.entry) ? null : forwardWorkspace(lead);
}, []);

// Keep cp2gSlots.ts (FORWARD_SLOTS_FOR_GAPS) in sync if any slot changes or starts returning null.
const slots: readonly ModuleSlot[] = [
  {
    id: "forward-model",
    size: "table",
    label: "Model",
    title: "Forward model",
    read: (lead) => ({
      presentation: "tile",
      sectionLines: slotSections(lead.entry, [forecastInput(lead.entry)?.line]),
      content: forwardWorkspace(lead),
    }),
  },
  { id: "findings", size: "prose", label: "Findings", title: "Findings", read: forwardFindings },
];

ForwardLead.slots = slots.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
