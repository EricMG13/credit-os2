import { MissingValue } from "@/components/gap/MissingValue";
import { ExpandingPanel } from "@/components/kit/Expanding";
import { ChevronRight } from "@untitledui/icons";
import { useId, useState } from "react";
import type { OutputEntry, Row } from "../../publishedReport";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { tableUnder } from "./kit/tables";
import { datedSlot, slotPassages } from "./kit/slotContent";
import { Trace } from "./parts";
import { uniqueColumnOf, drawsNothing, leadHref, readerCell, registerTable } from "./read";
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

  const idAt = uniqueColumnOf(brief, "question_id");
  const textAt = uniqueColumnOf(brief, "text");
  const answerIdAt = uniqueColumnOf(results, "question_id");
  const answerAt = uniqueColumnOf(results, "answer");
  const stateAt = uniqueColumnOf(results, "answer_state");
  const contraryAt = uniqueColumnOf(results, "contrary");
  const uncertaintyAt = uniqueColumnOf(results, "uncertainty");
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
  const questionAt = uniqueColumnOf(table, "Question");
  const answerAt = uniqueColumnOf(table, "Answer");
  if (questionAt < 0 || answerAt < 0) return null;
  const questions = table.rows.flatMap((row): Question[] => {
    const text = value(row, questionAt);
    return text
      ? [{ line: row.line, text, answer: { line: row.line, text: value(row, answerAt) } }]
      : [];
  });
  return { questions, tables: questions.length === table.rows.length ? [table] : [] };
}

function WrittenAnswer({
  question: { text, line, answer },
  href,
}: {
  question: Question;
  href: ReturnType<typeof leadHref>;
}) {
  const id = useId();
  const panelId = `${id}-details`;
  const [open, setOpen] = useState(false);
  const hasDetails = Boolean(answer?.contrary || answer?.uncertainty);
  const question = <span className="min-w-0 wrap-anywhere">{text}</span>;
  return (
    <li className="grid min-w-0 gap-2 border-t border-border-hairline py-2">
      <div data-trace-item className="flex min-w-0 items-start gap-2">
        {hasDetails ? (
          <button
            id={id}
            type="button"
            aria-expanded={open}
            aria-controls={panelId}
            className="group/disclosure flex min-h-8 min-w-0 flex-1 cursor-pointer items-center gap-1 rounded-ds-xs text-left text-small font-medium text-text-primary outline-focus-ring focus-visible:outline-2"
            onClick={() => {
              setOpen((expanded) => !expanded);
            }}
          >
            <ChevronRight
              aria-hidden="true"
              className="size-3 shrink-0 group-aria-expanded/disclosure:rotate-90"
            />
            {question}
          </button>
        ) : (
          <p className="flex min-h-8 min-w-0 flex-1 items-center text-small font-medium text-text-primary">
            {question}
          </p>
        )}
        <Trace href={href(line)} name={text} />
      </div>
      <div data-trace-item className="flex min-w-0 items-start justify-between gap-2">
        <div className="reading-copy grid min-w-0 gap-1 text-body wrap-anywhere text-text-secondary">
          {answer?.text ? (
            <p>{answer.text}</p>
          ) : (
            <MissingValue
              subject="Research answer"
              reason="No answer is linked to this question."
            />
          )}
          {answer?.state && <p className="text-small font-medium">{answer.state}</p>}
        </div>
        {answer && answer.line !== line && (
          <Trace href={href(answer.line)} name={`Answer to ${text}`} />
        )}
      </div>
      {hasDetails && (
        <ExpandingPanel id={panelId} open={open} onOpenChange={setOpen} labelledBy={id}>
          <div className="reading-copy grid min-w-0 gap-2 text-body wrap-anywhere text-text-secondary">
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
        </ExpandingPanel>
      )}
    </li>
  );
}

function questionsOf(lead: LeadProps) {
  const written = lockedQuestions(lead.entry) ?? executiveQuestions(lead.entry);
  if (!written?.questions.length) return slotPassages(lead, ["research synthesis"]);
  return {
    sectionLines: slotSections(
      lead.entry,
      written.tables.map(({ line }) => line),
    ),
    content: (
      <ul className="grid min-w-0 gap-2">
        {written.questions.map((question) => (
          <WrittenAnswer key={question.line} question={question} href={leadHref(lead)} />
        ))}
      </ul>
    ),
  };
}

const slots: readonly ModuleSlot[] = [
  {
    id: "research-questions",
    size: "prose",
    title: "Research questions and answers",
    label: "Questions and answers",
    read: questionsOf,
  },
  {
    id: "causal-downside",
    size: "prose",
    title: "Causal downside and monitoring",
    label: "Causal downside",
    read: (lead) =>
      slotPassages(lead, ["causal downside and monitoring", "causal synthesis and scenarios"]),
  },
  {
    id: "research-catalysts",
    size: "table",
    title: CATALYSTS,
    label: "Catalysts",
    read: (lead) => datedSlot(lead, CATALYSTS, CATALYSTS, true),
  },
];

export const ResearchLead = withDraws(() => null, ["events"]);

ResearchLead.slots = slots.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
