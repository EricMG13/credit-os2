import { figureSource } from "../../overview/figureData";
import type { BentoSize } from "@/components/kit/Bento";
import type { ModuleSlot } from "../types";
import { tableUnder } from "../kit/tables";
import {
  capitalStructureLines,
  CapitalStructureView,
  hasCapitalStructureView,
} from "../../CapitalStructureView";
import { CashLadderTile } from "./CashLadder";
import { CapitalLadder } from "./DebtStack";
import { capitalLadder } from "../structureCardData";
import { EarningsDebtTile } from "./EarningsDebt";
import { foundationGaugeCollected, foundationGaugeCount, foundationGauges } from "./Gauges";
import { MarginTile, readMargins } from "./Margins";
import { MaturityTile } from "./Maturity";
import { cashLadder, debtStack, earningsAgainstDebt } from "./foundationData";
import { slotSections } from "./financialSlots";
import { firstShown, followingKind, foundationLabels, type Page, type Read } from "./periodKind";

const slotCaption = (id: string, title: string, size: BentoSize) => ({
  id,
  title,
  label: title,
  size,
});

// G-28: the cards that follow the page's chip, in page order. The chips sit in the first of them
// that has figures under the selected kind (`firstShown`).
const readGauges: Read = (lead) =>
  // G-5, nothing collected, nothing drawn: no gauge figure collected draws no card. The figures'
  // gap rows carry the gap, so moduleSlotRows does not also count this slot.
  foundationGaugeCollected(lead.entry) ? foundationGauges(lead) : null;

const readMarginsCard: Read = (lead, kind) => {
  const data = readMargins(lead, kind);
  return data
    ? {
        presentation: "tile",
        sectionLines: slotSections(lead.entry, [data.tableLine]),
        content: <MarginTile lead={lead} data={data} />,
      }
    : null;
};

const readEarningsDebt: Read = (lead) => {
  const data = earningsAgainstDebt(lead.entry);
  return data?.measures.length
    ? {
        presentation: "tile",
        sectionLines: slotSections(
          lead.entry,
          data.measures.map(({ line }) => line),
        ),
        content: <EarningsDebtTile lead={lead} keepLeverage={false} />,
      }
    : null;
};

const readCashConversion: Read = (lead) => {
  const data = cashLadder(lead.entry);
  return data
    ? {
        presentation: "tile",
        sectionLines: slotSections(lead.entry, [data.line, ...data.steps.map(({ line }) => line)]),
        content: <CashLadderTile lead={lead} />,
      }
    : null;
};

const CARRIERS = [readGauges, readMarginsCard, readEarningsDebt, readCashConversion];
const PAGE: Page = {
  labels: foundationLabels,
  cards: CARRIERS,
  score: (lead, kind) => [
    foundationGaugeCount(lead.entry),
    CARRIERS.filter((read) => read(lead, kind) !== null).length,
  ],
};
const follow = (read: Read) => followingKind(read, firstShown(read, PAGE), PAGE);

export const foundationSlots: readonly ModuleSlot[] = [
  {
    ...slotCaption("gauges", "Credit gauges", "table"), // G-6 gauges span the row
    // G-28: the page's one period control sits in its first card.
    read: follow(readGauges),
  },
  {
    ...slotCaption("margins", "Margins and KPIs", "table"),
    read: follow(readMarginsCard),
  },
  {
    ...slotCaption("earnings-debt", "Earnings and debt", "chart"),
    read: follow(readEarningsDebt),
  },
  {
    ...slotCaption("cash-conversion", "Cash conversion", "list"),
    read: follow(readCashConversion),
  },
  {
    ...slotCaption("debt-stack", "Capital structure", "chart"),
    read: (lead) => {
      const data = debtStack(lead.entry);
      const hasView = hasCapitalStructureView(lead.entry);
      const lines = slotSections(lead.entry, [
        data?.tableLine,
        ...capitalStructureLines(lead.entry),
      ]);
      if (data && capitalLadder(lead.view)) {
        return {
          sectionLines: lines,
          content: (
            <div className="grid grid-cols-1 min-w-0 gap-4">
              <CapitalLadder lead={lead} />
              <CapitalStructureView lead={lead} />
            </div>
          ),
        };
      }
      return hasView
        ? {
            sectionLines: lines,
            content: <CapitalStructureView lead={lead} />,
          }
        : null;
    },
  },
  {
    ...slotCaption("maturities", "Debt maturities", "chart"),
    read: (lead) => {
      const data = figureSource(lead.view, "CP-1", "Debt maturities", "Financial foundation");
      return data.state === "gap"
        ? null
        : {
            presentation: "tile",
            sectionLines: slotSections(lead.entry, [
              tableUnder(lead.entry, "Chart data: debt maturities")?.line,
            ]),
            content: <MaturityTile lead={lead} span={12} />,
          };
    },
  },
];
