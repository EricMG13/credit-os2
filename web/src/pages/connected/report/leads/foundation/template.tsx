import { FindingParagraph, findingBlocks, readFinding } from "../../../ReportContent";
import { classifySections, evidencePath } from "../../../publishedReport";
import { traceKey } from "../../../reportView";
import { readableTitle } from "../../moduleRecordsModel";
import { figureSource } from "../../overview/figureData";
import { KEY_FINDINGS } from "../../moduleFrameModel";
import { LeadFindings } from "../../ModuleFrame";
import { PeriodControl } from "../../PeriodControl";
import type { BentoSize } from "@/components/kit/Bento";
import type { LeadProps, ModuleSlot } from "../types";
import { tableUnder } from "../kit/tables";
import { CashLadderTile } from "./CashLadder";
import { CapitalLadder } from "./DebtStack";
import { capitalLadder } from "../structureCardData";
import { EarningsDebtTile } from "./EarningsDebt";
import { foundationGauges } from "./Gauges";
import { MarginTile, readMargins } from "./Margins";
import { MaturityTile } from "./Maturity";
import { cashLadder, debtStack, earningsAgainstDebt, statedPeriods } from "./foundationData";
import { slotSections } from "./financialSlots";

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
          const useSectionLead =
            paragraphs.length > 1 && paragraphs.every(({ text }) => !("lead" in readFinding(text)));
          const content = paragraphs.map((block) => (
            <FindingParagraph
              key={block.line}
              block={block}
              trace={traceKey(lead.entry, block.line)}
              href={evidencePath(lead.run.folder, lead.entry, block.line)}
              pathway={lead.run.pathway}
              disclosure={useSectionLead ? undefined : heading}
            />
          ));
          return useSectionLead ? (
            <details key={line}>
              <summary className="min-h-8 cursor-pointer rounded-ds-xs py-1 text-body font-medium text-text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
                {heading}
              </summary>
              <div className="grid gap-2">{content}</div>
            </details>
          ) : (
            <div key={line} className="grid gap-2">
              {content}
            </div>
          );
        })}
      </div>
    ),
  };
}

export const foundationSlots: readonly ModuleSlot[] = [
  {
    ...slotCaption("gauges", "Credit gauges", "metric"),
    // G-28: the page's one period control sits in its first card.
    read: (lead) => {
      const gauges = foundationGauges(lead);
      return {
        ...gauges,
        content: (
          <>
            <PeriodControl
              periods={statedPeriods(lead.entry).labels.map((label) => ({ label }))}
              comparator
            />
            {gauges.content}
          </>
        ),
      };
    },
  },
  {
    ...slotCaption("margins", "Margins and KPIs", "table"),
    read: (lead) => {
      const data = readMargins(lead);
      return data
        ? {
            presentation: "tile",
            sectionLines: slotSections(lead.entry, [data.tableLine]),
            content: <MarginTile lead={lead} data={data} />,
          }
        : null;
    },
  },
  {
    ...slotCaption("earnings-debt", "Earnings and debt", "chart"),
    read: (lead) => {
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
    },
  },
  {
    ...slotCaption("cash-conversion", "Cash conversion", "list"),
    read: (lead) => {
      const data = cashLadder(lead.entry);
      return data
        ? {
            presentation: "tile",
            sectionLines: slotSections(lead.entry, [
              data.line,
              ...data.steps.map(({ line }) => line),
            ]),
            content: <CashLadderTile lead={lead} />,
          }
        : null;
    },
  },
  {
    ...slotCaption("debt-stack", "Capital structure", "chart"),
    read: (lead) => {
      const data = debtStack(lead.entry);
      return data && capitalLadder(lead.view)
        ? {
            sectionLines: slotSections(lead.entry, [data.tableLine]),
            content: <CapitalLadder lead={lead} />,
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
