import { Button } from "@/components/base/buttons/button";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { ArrowRight } from "@untitledui/icons";
import { ForwardForecast } from "../Forecast";
import { FORWARD_SLOT, forwardSlotState } from "./cp2gSlots";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { CompactGap, Trace } from "./parts";
import { leadHref } from "./read";
import type { LeadProps, ModuleSlot } from "./types";

export { leadPath } from "./cp2gPath";

function forwardWorkspace(
  lead: LeadProps,
  state: NonNullable<ReturnType<typeof forwardSlotState>>,
) {
  const { entry, view, run } = lead;
  const key = JSON.stringify([run.folder, entry.output.id, entry.output.sha256]);
  const reason = state.withheld
    ? "The forward model was withheld for this output."
    : state.unreadable
      ? "The recorded forecast inputs could not be read."
      : "No forward model was published for this output.";
  return (
    <div className="min-w-0">
      {(!state.workspace || state.withheld) && (
        <div data-trace-item className="mb-3 flex min-w-0 flex-wrap items-center gap-2 last:mb-0">
          <CompactGap>{reason}</CompactGap>
          {state.withheld && (
            <LocalTrace
              trace={localTrace("Forward model withholding", { gaps: [state.withheld] })}
            />
          )}
          {state.unreadable && state.unreadableLine !== undefined && (
            <Trace href={leadHref(lead)(state.unreadableLine)} name="Forecast inputs" />
          )}
          {!state.workspace && (
            <Button href="#forecast" color="link-gray" size="sm" iconTrailing={ArrowRight}>
              Open full Forecast tab
            </Button>
          )}
        </div>
      )}
      {state.workspace && <ForwardForecast key={key} entry={entry} view={view} run={run} />}
    </div>
  );
}

export const ForwardLead = withDraws(function ForwardLead(lead: LeadProps) {
  const state = forwardSlotState(lead);
  return state && forwardWorkspace(lead, state);
}, []);

ForwardLead.slots = [
  {
    ...FORWARD_SLOT,
    read: (lead) => {
      const state = forwardSlotState(lead);
      if (!state) return null;
      return {
        presentation: "tile",
        sectionLines: slotSections(lead.entry, [state.inputLine]),
        indicator: state.unfilled || state.unreadable || state.withheld ? "gap" : undefined,
        unfilled: state.unfilled ? true : undefined,
        content: forwardWorkspace(lead, state),
      };
    },
  },
] satisfies readonly ModuleSlot[];
