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
import { SECURITY_COMPARABLES_TITLE, SECURITY_MATRIX_TITLE } from "./cp3Slots";
import { slotSections } from "./foundation/financialSlots";
import { LeadGap, statedGap, Trace } from "./parts";
import { leadHref, drawsNothing } from "./read";
import { instrumentRows } from "./instrumentRows";
import { Comparables, securityComparables } from "./securityComparables";
import { InstrumentMatrix, instrumentMatrix } from "./securityMatrix";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";

const COMPARABLES = SECURITY_COMPARABLES_TITLE;
const MATRIX = SECURITY_MATRIX_TITLE;

type Comparison = NonNullable<ReturnType<typeof securityComparables>>;
type ComparisonRow = Comparison["unbound"][number];
const JOIN_FIELDS = new Set([
  "Comparator",
  "Kind",
  "Reference",
  "Source",
  "Size unit",
  "Quote date",
]);

function compactFields(raw: ComparisonRow["fields"]) {
  const fields = { ...raw };
  for (const key of Object.keys(fields) as (keyof typeof fields)[]) {
    const value = fields[key]?.trim() ?? "";
    if (
      !JOIN_FIELDS.has(key) &&
      (statedGap(value)?.word === "Not supplied" || /^#N\/A(?:\s+N\/A)?$/i.test(value))
    ) {
      fields[key] = "";
    }
  }
  return fields;
}

/** Compact the presentation after the reference scopes are resolved; the trace reads the handoff. */
export function compactComparison({ scopes, unbound, ...data }: Comparison): Comparison {
  const compact = (row: ComparisonRow) => ({ ...row, fields: compactFields(row.fields) });
  return {
    ...data,
    scopes: scopes.map((scope) => {
      const rows = scope.rows.map(compact);
      const issuer = rows[scope.rows.findIndex(({ fields }) => fields === scope.issuer)]?.fields;
      return { ...scope, rows, issuer: issuer ?? compactFields(scope.issuer) };
    }),
    unbound: unbound.map(compact),
  };
}

function ComparableTable({ data, href }: { data: Comparison; href: (line: number) => string }) {
  return (
    <div className="min-w-0 [&_.cs-mod-table-wrap_table]:min-w-[58rem] [&_.cs-mod-table-wrap_table]:table-fixed [&_.cs-mod-table-wrap_th]:wrap-break-word [&_.cs-mod-table-wrap_td]:wrap-break-word [&_.cs-mod-table-wrap_:is(th,td)]:px-1.5 [&_.cs-mod-table-wrap_thead_th:first-child]:w-[18%] [&_.cs-mod-table-wrap_thead_th:nth-last-child(2)]:w-[12%] [&_.cs-mod-table-wrap_thead_th:last-child]:w-11 [&_.cs-mod-table-wrap]:text-text-primary [&_.cs-mod-table-wrap_.text-text-secondary]:text-text-small-strong [&_label.text-small]:text-text-small-strong [&_select]:border-border-control">
      <p className="mb-2 text-caption text-text-small-strong">
        A dash indicates an unavailable value. Open the row source for details.
      </p>
      <Comparables data={compactComparison(data)} href={href} />
    </div>
  );
}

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
        <ComparableTable data={typed} href={href} />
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
        {typedRows && typedRows.length > 0 && !matrix?.gap && (
          <InstrumentDecisions entry={entry} rows={typedRows} href={href} />
        )}
        {decisions && <InstrumentTable data={decisions} href={href} />}
        {matrix && <InstrumentMatrix data={matrix} href={href} />}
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

// Keep cp3Slots.ts (SECURITY_SLOTS_FOR_GAPS) in sync if any slot changes or starts returning null.
const SLOTS: readonly ModuleSlot[] = [
  {
    id: "instrument-matrix",
    size: "table",
    label: "Instruments",
    title: MATRIX,
    read: instruments,
  },
  { id: "comparables", size: "table", label: COMPARABLES, title: COMPARABLES, read: comparisons },
];

export const SecurityLead = withDraws(() => null, ["figures"]);
SecurityLead.slots = SLOTS.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
