import { MissingValue } from "@/components/gap/MissingValue";
import { FindingParagraph, findingBlocks, readFinding } from "../../ReportContent";
import { evidencePath, type OutputEntry, type Row, type Section } from "../../publishedReport";
import { traceKey } from "../../reportView";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { tableUnder } from "./kit/tables";
import { LaneTile, statedGap, Trace } from "./parts";
import { columnOf, drawsNothing, eventsOf, leadHref, readerCell, registerTable } from "./read";
import type { LeadProps, ModuleSlot } from "./types";

type Answer = {
  line: number;
  text: string;
  state?: string;
  contrary?: string;
  uncertainty?: string;
};

type Question = {
  line: number;
  text: string;
  answer?: Answer;
};

const value = (row: Row, index: number) => {
  const text = readerCell(row.cells[index] ?? "");
  return /^[-–—]$/.test(text) ? "" : text;
};
const CATALYSTS = "Research catalysts";

function lockedQuestions(entry: OutputEntry) {
  const brief = registerTable(entry, "TDR.1", ["question_id", "text"]);
  const results = registerTable(entry, "TDR.3", ["question_id", "answer_state", "answer"]);
  if (!brief || !results) return null;

  const idAt = columnOf(brief, "question_id");
  const textAt = columnOf(brief, "text");
  const answerIdAt = columnOf(results, "question_id");
  const answerAt = columnOf(results, "answer");
  const stateAt = columnOf(results, "answer_state");
  const contraryAt = columnOf(results, "contrary");
  const uncertaintyAt = columnOf(results, "uncertainty");
  if ([idAt, textAt, answerIdAt, answerAt, stateAt].some((index) => index < 0)) return null;

  const indexed = new Map<string, Row | null>();
  for (const row of results.rows) {
    const id = row.cells[answerIdAt]?.trim();
    if (id && id !== "total") indexed.set(id, indexed.has(id) ? null : row);
  }
  const questions: Question[] = [];
  const seen = new Set<string>();
  for (const row of brief.rows) {
    const id = row.cells[idAt]?.trim();
    const text = value(row, textAt);
    if (!id || id === "total" || seen.has(id) || !text) return null;
    seen.add(id);
    const answer = indexed.get(id);
    questions.push({
      line: row.line,
      text,
      answer: answer
        ? {
            line: answer.line,
            text: value(answer, answerAt),
            state: value(answer, stateAt),
            contrary: value(answer, contraryAt),
            uncertainty: value(answer, uncertaintyAt),
          }
        : undefined,
    });
  }
  if (!questions.length) return null;
  const allResultsUsed = [...indexed].every(([id, row]) => row && seen.has(id));
  return {
    questions,
    tables: allResultsUsed ? [brief, results] : [brief],
  };
}

function executiveQuestions(entry: OutputEntry) {
  const table = tableUnder(entry, "Executive answer");
  if (!table) return null;
  const questionAt = columnOf(table, "Question");
  const answerAt = columnOf(table, "Answer");
  if (questionAt < 0 || answerAt < 0) return null;
  const questions = table.rows.flatMap((row): Question[] => {
    const text = value(row, questionAt);
    return text
      ? [{ line: row.line, text, answer: { line: row.line, text: value(row, answerAt) } }]
      : [];
  });
  return { questions, tables: questions.length === table.rows.length ? [table] : [] };
}

function WrittenAnswers({
  questions,
  href,
}: {
  questions: Question[];
  href: ReturnType<typeof leadHref>;
}) {
  return (
    <ul className="grid min-w-0 gap-2">
      {questions.map(({ text, line, answer }) => (
        <li
          key={line}
          className="flex min-w-0 items-start gap-2 border-t border-border-hairline pt-2"
        >
          <details className="min-w-0 flex-1">
            <summary className="min-h-8 cursor-pointer rounded-ds-xs py-1 font-medium wrap-anywhere text-text-primary focus-visible:outline-2 focus-visible:outline-focus">
              {text}
            </summary>
            <div className="flex min-w-0 items-start justify-between gap-2 py-2">
              <div className="reading-copy grid min-w-0 gap-2 text-body wrap-anywhere text-text-secondary">
                {answer?.state && <p className="text-small font-medium">{answer.state}</p>}
                {answer?.text ? (
                  <p>{answer.text}</p>
                ) : (
                  <MissingValue
                    subject="Research answer"
                    reason="No answer is linked to this question."
                  />
                )}
                {answer?.contrary && (
                  <p>
                    <strong>Contrary evidence</strong> {answer.contrary}
                  </p>
                )}
                {answer?.uncertainty && (
                  <p>
                    <strong>Uncertainty</strong> {answer.uncertainty}
                  </p>
                )}
              </div>
              {answer && answer.line !== line && (
                <Trace href={href(answer.line)} name={`Answer to ${text}`} />
              )}
            </div>
          </details>
          <Trace href={href(line)} name={text} />
        </li>
      ))}
    </ul>
  );
}

function ResearchPassage({ lead, section }: { lead: LeadProps; section: Section }) {
  const { entry, run } = lead;
  const paragraphs = section.blocks.filter((block) => block.type === "text");
  // A legacy section gives all its paragraphs the same disclosure name. Open that section once.
  const grouped =
    paragraphs.length > 1 && paragraphs.every(({ text }) => !("lead" in readFinding(text)));
  const content = paragraphs.map((block) => (
    <FindingParagraph
      key={block.line}
      block={block}
      disclosure={grouped ? undefined : section.heading}
      href={evidencePath(run.folder, entry, block.line)}
      trace={traceKey(entry, block.line)}
      pathway={run.pathway}
    />
  ));
  return grouped ? (
    <details>
      <summary className="min-h-8 cursor-pointer rounded-ds-xs py-1 text-body font-medium text-text-primary focus-visible:outline-2 focus-visible:outline-focus">
        {section.heading}
      </summary>
      <div className="grid gap-3 py-2">{content}</div>
    </details>
  ) : (
    content
  );
}

function researchProse(lead: LeadProps, headings: readonly string[]) {
  const { entry } = lead;
  const sections = findingBlocks(entry.sections, entry).filter(
    ({ heading, blocks }) =>
      headings.includes(heading.toLowerCase()) && blocks.some((block) => block.type === "text"),
  );
  if (!sections.length) return null;
  return {
    sectionLines: entry.sections.flatMap(({ line, blocks }) =>
      sections.some((section) => section.line === line) &&
      blocks.every((block) => block.type === "text")
        ? [line]
        : [],
    ),
    content: (
      <div className="grid min-w-0 gap-2">
        {sections.map((section) => (
          <ResearchPassage key={section.line} lead={lead} section={section} />
        ))}
      </div>
    ),
  };
}

function questionsOf(lead: LeadProps) {
  const written = lockedQuestions(lead.entry) ?? executiveQuestions(lead.entry);
  if (!written?.questions.length) return researchProse(lead, ["research synthesis"]);
  return {
    sectionLines: slotSections(
      lead.entry,
      written.tables.map(({ line }) => line),
    ),
    content: <WrittenAnswers questions={written.questions} href={leadHref(lead)} />,
  };
}

function researchLane(entry: OutputEntry) {
  const lane = eventsOf(entry, CATALYSTS);
  if (lane?.state !== "ready" || lane.events.length || lane.unplaced.length !== 1) return lane;
  const [row] = lane.unplaced;
  if (!row || row.date !== row.event) return lane;
  const gap = statedGap(row.event);
  return gap ? { state: "gap" as const, line: row.line, reason: gap.reason } : lane;
}

const slots: readonly ModuleSlot[] = [
  {
    id: "research-questions",
    title: "Research questions and answers",
    label: "Questions and answers",
    read: questionsOf,
  },
  {
    id: "causal-downside",
    title: "Causal downside and monitoring",
    label: "Causal downside",
    read: (lead) =>
      researchProse(lead, ["causal downside and monitoring", "causal synthesis and scenarios"]),
  },
  {
    id: "research-catalysts",
    title: CATALYSTS,
    label: "Catalysts",
    read: (lead) => {
      const lane = researchLane(lead.entry);
      if (!lane) return researchProse(lead, ["events: research catalysts"]);
      return {
        presentation: "tile",
        sectionLines: slotSections(lead.entry, [lane.line]),
        indicator: lane.state === "gap" ? "gap" : undefined,
        content: (
          <LaneTile
            lane={lane}
            span={12}
            label={CATALYSTS}
            title={CATALYSTS}
            href={leadHref(lead)}
            asOf={lead.run.asOf}
          />
        ),
      };
    },
  },
  {
    id: "research-findings",
    title: "Findings",
    label: "Findings",
    read: (lead) =>
      researchProse(lead, ["key findings", "contrary evidence and what would change the view"]),
  },
];

export const ResearchLead = withDraws(() => null, ["events"]);

ResearchLead.slots = slots.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
