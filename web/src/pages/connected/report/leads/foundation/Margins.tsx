import { CollapsedRows } from "@/components/gap/CollapsedRows";
import { decimalText, exactDifference, readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { evidencePath } from "../../../publishedReport";
import { changeText } from "../../../signal";
import { PublishedSource } from "../../PublishedTrace";
import { Tile } from "../../overview/Tile";
import { MissingValue } from "@/components/gap/MissingValue";
import { yearApart } from "../kit/changes";
import { allTables, columnOf, isReported, statementColumns } from "../kit/tables";
import type { LeadProps } from "../types";

const TITLE = "Margins and KPIs";
const DASH = "–";
const HEADINGS = ["T4.10 KPI dashboard", "KPI dashboard"];

function percent(written: string) {
  const amount = written.replace(/%(\)?)$/u, "$1");
  if (amount === written) return null;
  const parsed = readDecimal(amount);
  if (!parsed) return null;
  const exact = decimalText(parsed.n, parsed.places);
  const position = Number(exact);
  return { exact, position: Number.isFinite(position) ? position : null };
}

export function readMargins({ entry }: Pick<LeadProps, "entry">) {
  const matches = allTables(entry).filter(({ heading }) => HEADINGS.includes(heading));
  const table = matches.length === 1 ? matches[0]?.table : undefined;
  if (!table) return null;
  const category = columnOf(table, "KPI Category");
  const metric = columnOf(table, "Metric Name");
  const note = columnOf(table, "Analyst Note");
  const ordered = statementColumns(table);
  if (category < 0 || metric < 0 || "reason" in ordered) return null;
  const annual = ordered.periods.filter(
    ({ period }) => period.kind === "annual" && isReported(period.label),
  );
  const form = annual.at(-1)?.period.form;
  const columns = annual.filter(({ period }) => period.form === form).slice(-2);
  if (!columns.length) return null;
  const periods = columns.map(({ period }) => period.cell ?? period.label);
  const [earlier, current] = columns;
  const comparable = earlier && current && yearApart(earlier.period, current.period);
  const rows = table.rows.flatMap(({ cells, line }) => {
    const label = cells[metric]?.trim();
    if (cells[category]?.trim().toLowerCase() !== "margin" || !label) return [];
    const levels = columns.map(({ item }) => {
      const written = cells[item]?.trim() ?? "";
      return { written, read: percent(written) };
    });
    const [before, after] = levels.map(({ read }) => read);
    const exact = comparable && before && after ? exactDifference(after.exact, before.exact) : null;
    return [{ label, line, levels, note: cells[note]?.trim(), exact }];
  });
  return rows.length ? { periods, rows, tableLine: table.line } : null;
}

function MarginMark({
  label,
  positions: [earlier, current],
  axis: [low, high],
  changeScale,
}: {
  label: string;
  positions: [number, number];
  axis: [number, number];
  changeScale: number;
}) {
  const range = high - low;
  if (!Number.isFinite(range)) return null;
  const percentAt = (value: number) => ((value - low) / range) * 100;
  const from = percentAt(earlier);
  const to = percentAt(current);
  const width = Math.abs(to - from);
  if (width === 0) return null;
  if (width < 10)
    return (
      <span aria-hidden="true" className="grid h-2 w-12 items-center">
        <span
          data-margin-change-bar=""
          className="h-1 min-w-px rounded-full bg-text-secondary"
          style={{
            width: `${String(Math.min(100, (Math.abs(current - earlier) / changeScale) * 100))}%`,
          }}
        />
      </span>
    );
  return (
    <span
      role="img"
      aria-label={`${label}, earlier and current on the margin scale`}
      className="relative flex h-4 w-16 items-center"
    >
      <span className="absolute inset-x-0 h-px bg-border-hairline" />
      <span
        className="absolute h-0.5 bg-text-secondary"
        style={{ left: `${String(Math.min(from, to))}%`, width: `${String(width)}%` }}
      />
      <span
        className="absolute size-1.5 -translate-x-1/2 rounded-full border border-text-secondary bg-surface-card"
        style={{ left: `${String(from)}%` }}
      />
      <span
        className="absolute size-1.5 -translate-x-1/2 rounded-full bg-text-primary"
        style={{ left: `${String(to)}%` }}
      />
    </span>
  );
}

const CELL = "px-2 py-2";
type Margins = NonNullable<ReturnType<typeof readMargins>>;

function MarginTable({ lead, data }: { lead: LeadProps; data: Margins }) {
  const { periods, rows } = data;
  const plotted = rows.flatMap(({ levels }) =>
    levels.flatMap(({ read }) => (read?.position == null ? [] : [read.position])),
  );
  const axis: [number, number] = [Math.min(0, ...plotted), Math.max(100, ...plotted)];
  const changes = rows.map(({ exact }) => Math.abs(Number(exact))).filter(Number.isFinite);
  const changeScale = Math.max(1, ...changes);
  return (
    <table className="w-full border-collapse text-left text-small">
      <thead className="border-b border-border-hairline text-text-secondary">
        <tr>
          <th scope="col" className={CELL}>
            Metric
          </th>
          {periods.map((period) => (
            <th key={period} scope="col" className={`${CELL} text-right`}>
              {periodLabel(period)}
            </th>
          ))}
          <th scope="col" className={`${CELL} text-right`}>
            Δ YoY
          </th>
          <th scope="col" className="w-12">
            <span className="sr-only">Sources</span>
          </th>
        </tr>
      </thead>
      <tbody className="divide-y divide-border-hairline text-text-primary">
        {rows.map(({ label, line, levels, note, exact }) => {
          const [before, after] = levels;
          const text =
            exact === null
              ? null
              : changeText(exact, "%", {
                  priorPeriod: periods[0],
                  currentPeriod: periods[1],
                })?.replace(/ YoY$/u, "");
          return (
            <tr key={line}>
              <th scope="row" className={`${CELL} font-medium`}>
                {label}
              </th>
              {levels.map(({ read }, index) => (
                <td key={periods[index]} className={`${CELL} text-right tabular-nums`}>
                  {displayNumber(read?.exact, "%", "table")}
                </td>
              ))}
              <td className={`${CELL} text-right tabular-nums`}>
                <span className="inline-flex items-center gap-3">
                  {text ?? DASH}
                  {exact !== null &&
                    before?.read?.position != null &&
                    after?.read?.position != null && (
                      <MarginMark
                        label={label}
                        axis={axis}
                        changeScale={changeScale}
                        positions={[before.read.position, after.read.position]}
                      />
                    )}
                </span>
              </td>
              <td className="px-2 text-right">
                <PublishedSource
                  href={evidencePath(lead.run.folder, lead.entry, line)}
                  name={label}
                  linkLabel={`Source for ${label}`}
                  context={{
                    heading: label,
                    statement: "",
                    details: [],
                    notes: {
                      recorded: levels.flatMap(({ written, read }, index) =>
                        read ? [{ label: periods[index] ?? "", value: written }] : [],
                      ),
                      gaps: levels.flatMap(({ written, read }, index) =>
                        read
                          ? []
                          : [{ label: periods[index] ?? "", value: written || "not in this run" }],
                      ),
                      basis: note ? [note] : [],
                    },
                  }}
                >
                  Source
                </PublishedSource>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function MarginTile({ lead, data }: { lead: LeadProps; data: Margins | null }) {
  return (
    <Tile span={12} label={TITLE} title={TITLE} tone={data ? "plain" : "gap"}>
      {data ? (
        <CollapsedRows
          present={data.rows.map(({ levels }) => levels.some(({ read }) => read !== null))}
          singular="margin"
          plural="margins"
          description="no percentages supplied"
        >
          <MarginTable lead={lead} data={data} />
        </CollapsedRows>
      ) : (
        <MissingValue
          subject={TITLE}
          reason="not in this run"
          evidenceHref={evidencePath(lead.run.folder, lead.entry)}
        />
      )}
    </Tile>
  );
}
