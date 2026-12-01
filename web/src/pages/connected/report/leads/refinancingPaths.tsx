import { slotSections } from "./foundation/financialSlots";
import { tableUnder } from "./kit/tables";
import { Trace } from "./parts";
import { leadHref, readerCell, registerTable, rowName, uniqueColumnOf } from "./read";
import type { LeadProps, ModuleSlotContent } from "./types";

const LEVELS = ["Low", "Medium", "High"] as const;
type Level = (typeof LEVELS)[number];

type Path = {
  name: string;
  feasibility: string;
  likelihood: string;
  direction?: string;
  line: number;
};
type PlacedPath = Path & { x: Level; y: Level };

const levelOf = (text: string) =>
  LEVELS.find((level) => level.toLowerCase() === text.toLowerCase());

/** A direction written in the older register never supplies a level on the likelihood axis. */
function readPaths(lead: LeadProps) {
  const { entry } = lead;
  const typed = tableUnder(entry, "Refinancing paths");
  const typedColumns =
    typed && ["Path", "Feasibility", "Likelihood"].map((name) => uniqueColumnOf(typed, name));
  const legacy = registerTable(entry, "T3D.6", ["Path Type", "Feasibility"]);
  const useTyped = typed && typedColumns?.every((column) => column >= 0);
  const table = useTyped ? typed : legacy;
  if (!table?.rows.length) return null;
  const [name = -1, feasibility = -1, likelihood = -1] = useTyped
    ? (typedColumns ?? [])
    : ["Path Type", "Feasibility", "Likelihood Direction"].map((column) =>
        uniqueColumnOf(table, column),
      );
  if (name < 0 || feasibility < 0) return null;
  const paths = table.rows.map(({ cells, line }, index): Path => ({
    line,
    name: rowName(readerCell(cells[name] ?? ""), index),
    feasibility: readerCell(cells[feasibility] ?? ""),
    likelihood: useTyped ? readerCell(cells[likelihood] ?? "") : "",
    direction: useTyped ? undefined : readerCell(cells[likelihood] ?? ""),
  }));
  const placed: PlacedPath[] = [];
  const unplaced: Path[] = [];
  for (const path of paths) {
    const x = levelOf(path.feasibility);
    const y = levelOf(path.likelihood);
    if (x && y) placed.push({ ...path, x, y });
    else unplaced.push(path);
  }
  return { line: table.line, placed, unplaced };
}

const CONSENSUAL = /\b(?:consensual|amend (?:and|&) extend)\b/i;
const COERCIVE =
  /\b(?:coercive|uptier|drop[- ]down|distressed exchange|non[- ](?:pro[- ]rata|consensual)|j\.?crew|serta)\b/i;

function pathTone(name: string) {
  const consensual = CONSENSUAL.test(name.replace(/\bnon[- ]consensual\b/gi, ""));
  const coercive = COERCIVE.test(name);
  if (consensual === coercive) return "border-border-hairline bg-surface-subtle text-text-primary";
  return consensual
    ? "border-chart-1/30 bg-chart-1/10 text-text-primary"
    : "border-error-mark/30 bg-error-mark/10 text-text-primary";
}

function PathChip({ path, href, placed = false }: { path: Path; href: string; placed?: boolean }) {
  return (
    <div
      className={`flex min-w-0 items-center justify-between gap-1 rounded-ds-sm border pl-2 text-caption ${pathTone(path.name)} ${placed ? "@max-[36rem]:flex-col @max-[36rem]:items-stretch @max-[36rem]:gap-0" : ""}`}
    >
      <span className="min-w-0 py-1 font-medium wrap-anywhere">{path.name}</span>
      <div className="flex flex-none justify-end">
        <Trace href={href} name={path.name} />
      </div>
    </div>
  );
}

function PathsGrid({ paths, href }: { paths: PlacedPath[]; href: (line: number) => string }) {
  return (
    <table
      aria-label="Feasibility and likelihood of refinancing paths"
      className="w-full table-fixed border-collapse text-small"
    >
      <thead>
        <tr className="text-caption text-text-secondary">
          <th scope="col" rowSpan={2} className="w-20 p-1.5 text-left align-bottom">
            Likelihood
          </th>
          <th scope="colgroup" colSpan={3} className="p-1.5 text-center">
            Feasibility
          </th>
        </tr>
        <tr className="text-caption text-text-secondary">
          {LEVELS.map((level) => (
            <th key={level} scope="col" className="px-2 pb-2 text-left">
              {level}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {[...LEVELS].reverse().map((y) => (
          <tr key={y}>
            <th
              scope="row"
              className="border-t border-border-hairline px-1.5 py-2 text-left align-top"
            >
              {y}
            </th>
            {LEVELS.map((x) => (
              <td
                key={x}
                data-feasibility={x}
                data-likelihood={y}
                className="border border-border-hairline p-1.5 align-top"
              >
                <div className="flex min-w-0 flex-col gap-1.5">
                  {paths
                    .filter((path) => path.x === x && path.y === y)
                    .map((path) => (
                      <PathChip key={path.line} path={path} href={href(path.line)} placed />
                    ))}
                </div>
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Unassessed({ paths, href }: { paths: Path[]; href: (line: number) => string }) {
  return (
    <div className="flex min-w-0 flex-col gap-2 border-t border-border-hairline pt-3">
      <h4 className="text-small font-medium text-text-primary">Not assessed</h4>
      <ul
        aria-label="Paths without both assessed levels"
        className="grid grid-cols-1 gap-x-4 gap-y-2 @min-[38rem]:grid-cols-2 @min-[53rem]:grid-cols-3"
      >
        {paths.map((path) => (
          <li key={path.line} className="flex min-w-0 flex-col gap-1">
            <PathChip path={path} href={href(path.line)} />
            <div className="flex flex-wrap gap-x-3 gap-y-1 px-1 text-caption wrap-anywhere text-text-secondary">
              {path.feasibility && <span>Feasibility · {path.feasibility}</span>}
              {path.likelihood && <span>Likelihood · {path.likelihood}</span>}
              {path.direction && <span>Likelihood direction · {path.direction}</span>}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function refinancingPaths(lead: LeadProps): ModuleSlotContent | null {
  const paths = readPaths(lead);
  if (!paths) return null;
  const href = leadHref(lead);
  return {
    sectionLines: slotSections(lead.entry, [paths.line]),
    content: (
      <div className="@container grid min-w-0 gap-4">
        <PathsGrid paths={paths.placed} href={href} />
        {paths.unplaced.length > 0 && <Unassessed paths={paths.unplaced} href={href} />}
      </div>
    ),
  };
}
