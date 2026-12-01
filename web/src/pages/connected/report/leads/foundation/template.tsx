import { FindingParagraph, findingBlocks } from "../../../ReportContent";
import { classifySections, evidencePath } from "../../../publishedReport";
import { traceKey } from "../../../reportView";
import { figureSource } from "../../overview/figureData";
import type { LeadProps, ModuleSlot } from "../types";
import { tableUnder } from "../kit/tables";
import { CashLadderTile } from "./CashLadder";
import { DebtStackTile } from "./DebtStack";
import { EarningsDebtTile } from "./EarningsDebt";
import { foundationGauges } from "./Gauges";
import { MarginTile, readMargins } from "./Margins";
import { MaturityTile } from "./Maturity";
import { PeriodsTile } from "./Periods";
import { cashLadder, debtStack, earningsAgainstDebt } from "./foundationData";
import { periodStrip } from "./periodsData";

const slotCaption = (id: string, title: string) => ({ id, title, label: title });

function sectionLines(lead: LeadProps, tableLines: readonly (number | null | undefined)[]) {
  return lead.entry.sections.flatMap((section) =>
    section.blocks.some(
      (block) =>
        tableLines.includes(block.line) ||
        (block.type === "table" && block.rows.some(({ line }) => tableLines.includes(line))),
    )
      ? [section.line]
      : [],
  );
}

function prose(lead: LeadProps) {
  const written = new Set(
    classifySections(lead.entry.sections).flatMap(({ section, role }) =>
      role === "finding" || role === "passage" ? [section.line] : [],
    ),
  );
  const paragraphs = findingBlocks(lead.entry.sections, lead.entry, [], true)
    .filter(
      ({ heading, line }) => written.has(line) && !/^(?:Bottom line|Limitations)$/u.test(heading),
    )
    .flatMap(({ line, heading, blocks }) =>
      blocks.flatMap((block) => (block.type === "text" ? [{ line, heading, block }] : [])),
    );
  if (!paragraphs.length) return null;
  return {
    sectionLines: [...new Set(paragraphs.map(({ line }) => line))],
    content: (
      <div className="grid gap-2">
        {paragraphs.map(({ heading, block }) => (
          <FindingParagraph
            key={block.line}
            block={block}
            trace={traceKey(lead.entry, block.line)}
            href={evidencePath(lead.run.folder, lead.entry, block.line)}
            pathway={lead.run.pathway}
            disclosure={heading}
          />
        ))}
      </div>
    ),
  };
}

export const foundationSlots: readonly ModuleSlot[] = [
  {
    ...slotCaption("gauges", "Credit gauges"),
    read: foundationGauges,
  },
  {
    ...slotCaption("margins", "Margins and KPIs"),
    read: (lead) => {
      const data = readMargins(lead);
      return data
        ? {
            presentation: "tile",
            sectionLines: sectionLines(lead, [data.tableLine]),
            content: <MarginTile lead={lead} data={data} />,
          }
        : null;
    },
  },
  {
    ...slotCaption("earnings-debt", "Earnings and debt"),
    read: (lead) => {
      const data = earningsAgainstDebt(lead.entry);
      return data?.measures.length
        ? {
            presentation: "tile",
            sectionLines: sectionLines(
              lead,
              data.measures.map(({ line }) => line),
            ),
            content: <EarningsDebtTile lead={lead} keepLeverage={false} />,
          }
        : null;
    },
  },
  {
    ...slotCaption("cash-conversion", "Cash conversion"),
    read: (lead) => {
      const data = cashLadder(lead.entry);
      return data
        ? {
            presentation: "tile",
            sectionLines: sectionLines(lead, [data.line, ...data.steps.map(({ line }) => line)]),
            content: <CashLadderTile lead={lead} />,
          }
        : null;
    },
  },
  {
    ...slotCaption("debt-stack", "Debt stack"),
    read: (lead) => {
      const data = debtStack(lead.entry);
      return data
        ? {
            presentation: "tile",
            sectionLines: sectionLines(lead, [data.tableLine]),
            content: <DebtStackTile lead={lead} />,
          }
        : null;
    },
  },
  {
    ...slotCaption("maturities", "Debt maturities"),
    read: (lead) => {
      const data = figureSource(lead.view, "CP-1", "Debt maturities", "Financial foundation");
      return data.state === "gap"
        ? null
        : {
            presentation: "tile",
            sectionLines: sectionLines(lead, [
              tableUnder(lead.entry, "Chart data: debt maturities")?.line,
            ]),
            content: <MaturityTile lead={lead} span={12} />,
          };
    },
  },
  {
    ...slotCaption("periods", "Periods"),
    read: (lead) => {
      const data = periodStrip(lead.entry);
      return data.axis.length
        ? {
            presentation: "tile",
            sectionLines: sectionLines(lead, [data.line]),
            content: <PeriodsTile lead={lead} />,
          }
        : null;
    },
  },
  {
    ...slotCaption("findings", "Findings"),
    read: prose,
  },
];
