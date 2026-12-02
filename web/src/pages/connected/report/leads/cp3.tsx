import { runMoneyUnit } from "../../reportView";
import {
  InstrumentDecisions,
  InstrumentTable,
  PeerLevels,
  SecurityBasis,
  hasRelativeValueNarrative,
  peerLevels,
  quotedInstruments,
  recommendationInstruments,
  securityView,
} from "../Securities";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { slotPassages } from "./kit/slotContent";
import { LeadGap, Trace } from "./parts";
import { leadHref, drawsNothing } from "./read";
import { instrumentRows } from "./instrumentRows";
import { Comparables, securityComparables } from "./securityComparables";
import { InstrumentMatrix, instrumentMatrix } from "./securityMatrix";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";

const COMPARABLES = "Comparables";
const MATRIX = "Instrument matrix";

function comparisons(lead: LeadProps): ModuleSlotContent {
  const { entry, run } = lead;
  const href = leadHref(lead);
  const typed = securityComparables(entry, run.asOf);
  if (typed) {
    const { gap } = typed;
    return {
      presentation: "tile",
      indicator: gap ? "gap" : undefined,
      sectionLines: slotSections(entry, [typed.table.line]),
      content: gap ? (
        <LeadGap
          span={12}
          label={COMPARABLES}
          title={COMPARABLES}
          reason={gap.reason}
          trace={<Trace href={href(gap.line)} name="No comparable assessed" />}
        >
          <SecurityBasis notes={typed.notes} href={href} label="Comparison basis" />
        </LeadGap>
      ) : (
        <Comparables data={typed} href={href} />
      ),
    };
  }
  const peers = peerLevels(entry);
  if (peers) {
    return {
      presentation: "tile",
      sectionLines: slotSections(entry, [peers.table.line]),
      content: <PeerLevels peers={peers} href={href} />,
    };
  }
  return {
    presentation: "tile",
    indicator: "gap",
    sectionLines: [],
    content: (
      <LeadGap
        span={12}
        label={COMPARABLES}
        title={COMPARABLES}
        reason={
          hasRelativeValueNarrative(entry)
            ? "No separate peer-level table is included; the module reports comparisons in its relative-value findings."
            : "No peer-level table or relative-value findings are included in this module."
        }
      />
    ),
  };
}

function instruments(lead: LeadProps): ModuleSlotContent {
  const { entry, run, view } = lead;
  const href = leadHref(lead);
  const legacy = securityView(entry, run.asOf);
  const matrix = instrumentMatrix(entry, legacy?.outcomes);
  const typedRows = instrumentRows(entry);
  const decisions =
    typedRows === null && (matrix?.table === legacy?.outcomes || !matrix)
      ? ((legacy && quotedInstruments(legacy, runMoneyUnit(view.catalogue))) ??
        recommendationInstruments(entry))
      : null;
  return {
    presentation: "tile",
    indicator: matrix?.gap || (!matrix && !decisions) ? "gap" : undefined,
    sectionLines: slotSections(entry, [matrix?.table.line, decisions?.line]),
    content: (
      <div className="flex min-w-0 flex-col gap-4">
        {matrix && <InstrumentMatrix data={matrix} href={href} />}
        {typedRows && typedRows.length > 0 && !matrix?.gap && (
          <InstrumentDecisions entry={entry} rows={typedRows} href={href} />
        )}
        {decisions && <InstrumentTable data={decisions} href={href} />}
        {!matrix && !decisions && (
          <LeadGap
            span={12}
            label={MATRIX}
            title={MATRIX}
            reason="This page could not read the instrument decisions."
          />
        )}
      </div>
    ),
  };
}

const SLOTS: readonly ModuleSlot[] = [
  { id: "comparables", size: "table", label: COMPARABLES, title: COMPARABLES, read: comparisons },
  {
    id: "instrument-matrix",
    size: "table",
    label: "Instruments",
    title: MATRIX,
    read: instruments,
  },
  {
    id: "findings",
    size: "prose",
    label: "Findings",
    title: "Findings",
    read: (lead) =>
      slotPassages(lead, [
        "key findings",
        "contrary evidence",
        "contrary evidence and what would change the view",
        "relative value",
        "portfolio fit",
      ]),
  },
];

export const SecurityLead = withDraws(() => null, ["figures"]);
SecurityLead.slots = SLOTS.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
