import { FindingParagraph, findingBlocks } from "../../ReportContent";
import { evidencePath } from "../../publishedReport";
import { traceKey } from "../../reportView";
import { ForwardForecast } from "../Forecast";
import { forecastInput } from "../ForecastRecord";
import { forecastMeasure } from "../forecastData";
import { forwardPath, NET_LEVERAGE, unbased } from "../overview/stressData";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { drawsNothing, readerCell } from "./read";
import type { LeadProps, ModuleSlot } from "./types";

type Path = NonNullable<ReturnType<typeof forwardPath>>;

/**
 * The path with every case the model publishes: `forwardPath` reads only the main grid (base and
 * one downside), and the model holds its other cases (the upside) in the `other` grid, which
 * `forecastMeasure` reads. A case the path already draws is kept as it is; the others follow it.
 */
function withOtherCases(path: Path, model: unknown): Path {
  const drawn = new Set(path.cases.map(({ group }) => group));
  const extra = (forecastMeasure(model, NET_LEVERAGE)?.cases ?? [])
    .filter(({ group }) => !drawn.has(group))
    .map(({ group, cells }) => ({
      group,
      points: [...cells.values()].map(({ period, display, value, reason }) => ({
        period,
        display,
        value,
        reason,
      })),
    }))
    .filter(({ points }) => points.length > 0);
  return extra.length ? { ...path, cases: [...path.cases, ...extra] } : path;
}

/**
 * The path a lead draws: the main grid's, with the model's other cases after it; when the main grid
 * states no figure but another case does (an upside beside a base and downside that are n.m.), the
 * cases the model publishes alone. Null when no published case states a figure.
 */
export function leadPath(model: unknown): Path | null {
  const base = forwardPath(model);
  if (base) return withOtherCases(base, model);
  const measure = forecastMeasure(model, NET_LEVERAGE);
  if (!measure) return null;
  const grouped = withOtherCases(
    { measure: measure.label, cases: [], based: false, unbased: null, limits: [] },
    model,
  );
  const cases = [...grouped.cases].sort(
    (a, b) => Number(hasFigure(b.points)) - Number(hasFigure(a.points)),
  );
  if (!cases.some(({ points }) => hasFigure(points))) return null;
  const groups = cases.map(({ group }) => group);
  const based = cases[0]?.group === "Base case";
  return { ...grouped, cases, based, unbased: based ? null : unbased(groups) };
}

const hasFigure = (points: readonly { value: number | null }[]) =>
  points.some(({ value }) => value !== null);

function forwardWorkspace({ entry, view, run }: LeadProps) {
  const key = JSON.stringify([run.folder, entry.output.id, entry.output.sha256]);
  return <ForwardForecast key={key} entry={entry} view={view} run={run} />;
}

function findings({ entry, run }: LeadProps) {
  const sections = findingBlocks(entry.sections, entry).filter(({ heading }) =>
    /^(?:Key findings|Against the view|What would change it|Contrary evidence and what would change the view)$/iu.test(
      heading,
    ),
  );
  const written = sections.flatMap(({ blocks, heading, line }) => {
    const prose = blocks.filter((block) => block.type === "text");
    return prose.length ? [{ heading, line, prose }] : [];
  });
  if (!written.length) return null;
  return {
    sectionLines: slotSections(
      entry,
      written.flatMap(({ prose }) => prose.map((block) => block.line)),
    ),
    content: (
      <div className="grid gap-4">
        {written.map(({ heading, line, prose }) => (
          <section key={line} className="grid min-w-0 gap-2">
            <h4 className="text-small font-medium text-text-primary">{readerCell(heading)}</h4>
            {prose.map((block) => (
              <FindingParagraph
                key={block.line}
                block={block}
                trace={traceKey(entry, block.line)}
                href={evidencePath(run.folder, entry, block.line)}
                pathway={run.pathway}
                disclosure={readerCell(heading)}
              />
            ))}
          </section>
        ))}
      </div>
    ),
  };
}

export const ForwardLead = withDraws(function ForwardLead(lead: LeadProps) {
  return drawsNothing(lead.entry) ? null : forwardWorkspace(lead);
}, []);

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
  { id: "findings", size: "prose", label: "Findings", title: "Findings", read: findings },
];

ForwardLead.slots = slots.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
