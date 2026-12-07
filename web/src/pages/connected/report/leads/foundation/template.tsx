import { FindingParagraph, findingBlocks } from "../../../ReportContent";
import { classifySections, evidencePath } from "../../../publishedReport";
import { traceKey } from "../../../reportView";
import { readableTitle } from "../../moduleRecordsModel";
import { figureSource } from "../../overview/figureData";
import { KEY_FINDINGS } from "../../moduleFrameModel";
import { LeadFindings } from "../../ModuleFrame";
import type { BentoSize } from "@/components/kit/Bento";
import type { LeadProps, ModuleSlot } from "../types";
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
import { foundationGaugeCollected, foundationGauges } from "./Gauges";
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

function prose(lead: LeadProps) {
  const written = new Set(
    classifySections(lead.entry.sections).flatMap(({ section, role }) =>
      role === "finding" || role === "passage" ? [section.line] : [],
    ),
  );
  const sections = findingBlocks(lead.entry.sections, lead.entry, [], true)
    .filter(
      ({ heading, line }) => written.has(line) && !/^(?:Bottom line|Limitations)$/u.test(heading),
    )
    .flatMap(({ line, heading, blocks }) => {
      const paragraphs = blocks.filter((block) => block.type === "text");
      return paragraphs.length
        ? [
            {
              line,
              heading: readableTitle(heading, "Finding", lead.run.pathway),
              keyFindings: heading.toLowerCase() === KEY_FINDINGS.toLowerCase(),
              paragraphs,
            },
          ]
        : [];
    });
  if (!sections.length) return null;
  return {
    sectionLines: sections.map(({ line }) => line),
    content: (
      <div className="grid gap-2">
        {sections.map(({ line, heading, keyFindings, paragraphs }) => {
          // Ruling 17: Key findings are the numbered lead list every module draws.
          if (keyFindings)
            return (
              <LeadFindings
                key={line}
                blocks={paragraphs}
                entry={lead.entry}
                folder={lead.run.folder}
                pathway={lead.run.pathway}
                heading={heading}
              />
            );
          return (
            <section key={line} className="grid min-w-0 gap-2">
              <h4 className="text-small font-medium text-text-primary">{heading}</h4>
              {paragraphs.map((block) => (
                <FindingParagraph
                  key={block.line}
                  block={block}
                  trace={traceKey(lead.entry, block.line)}
                  href={evidencePath(lead.run.folder, lead.entry, block.line)}
                  pathway={lead.run.pathway}
                  disclosure={heading}
                />
              ))}
            </section>
          );
        })}
      </div>
    ),
  };
}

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
const PAGE: Page = { labels: foundationLabels, cards: CARRIERS };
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
            <div className="grid min-w-0 gap-4">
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
  {
    ...slotCaption("findings", "Findings", "prose"),
    read: prose,
  },
];
