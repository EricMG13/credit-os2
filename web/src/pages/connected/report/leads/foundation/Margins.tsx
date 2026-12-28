import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { comparatorFor, type PeriodKind } from "@/components/kit/PeriodChips";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { CollapsedRows } from "@/components/gap/CollapsedRows";
import { decimalText, exactDifference, readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { evidencePath } from "../../../publishedReport";
import { changeSign, changeText, tone } from "../../../signal";
import { PublishedSource } from "../../PublishedTrace";
import { LeadTile } from "../parts";
import { MissingValue } from "@/components/gap/MissingValue";
import { changePeriodLabel, yearApart } from "../kit/changes";
import { allTables, columnOf, isReported, statementColumns } from "../kit/tables";
import type { LeadProps } from "../types";
import { labelPeriodKind } from "./periodKind";

const TITLE = "Margins and KPIs";
const DASH = "–";
const HEADINGS = ["T4.10 KPI dashboard", "KPI dashboard"];
const LABEL_PERCENT = /\((?:[^)]*,\s*)?%\)\s*$/u;

function percent(written: string, declaredPercent = false) {
  const amount = written.replace(/%(\)?)$/u, "$1");
  if (amount === written && !declaredPercent) return null;
  const parsed = readDecimal(amount);
  if (!parsed) return null;
  return { exact: decimalText(parsed.n, parsed.places) };
}

/**
 * The margins table's latest two reported periods. With a period `kind` (G-28) those are the
 * latest form's columns of that kind (FY, not a bare year), except for Quarter, which keeps every
 * column of the kind; with none, the annual ones.
 */
export function readMargins({ entry }: Pick<LeadProps, "entry">, kind: PeriodKind | null = null) {
  const matches = allTables(entry).filter(({ heading }) => HEADINGS.includes(heading));
  const table = matches.length === 1 ? matches[0]?.table : undefined;
  if (!table) return null;
  const category = columnOf(table, "KPI Category");
  const metric = columnOf(table, "Metric Name");
  const note = columnOf(table, "Analyst Note");
  const ordered = statementColumns(table);
  if (category < 0 || metric < 0 || "reason" in ordered) return null;
  const annual = ordered.periods.filter(({ period }) =>
    kind === null
      ? period.kind === "annual" && isReported(period.label)
      : labelPeriodKind(period.label) === kind && isReported(period.label),
  );
  // One form (FY, not a bare year) except for quarters, which keep every column of the kind.
  const form = annual.at(-1)?.period.form;
  const columns = (
    kind === "Quarter" ? annual : annual.filter(({ period }) => period.form === form)
  ).slice(-2);
  if (!columns.length) return null;
  const periods = columns.map(({ period }) => period.cell ?? period.label);
  const [earlier, current] = columns;
  // FY and LTM compare year on year; quarters compare with the quarter before them, or a year
  // apart when that is what the two are (G-28). Never across kinds: every column is of one.
  const comparator =
    kind === "Quarter"
      ? earlier && current && yearApart(earlier.period, current.period)
        ? "YoY"
        : earlier &&
            current &&
            changePeriodLabel(earlier.period.label, current.period.label) === "QoQ"
          ? "QoQ"
          : null
      : kind === null
        ? "YoY"
        : comparatorFor(kind);
  const comparable =
    earlier &&
    current &&
    (comparator === "YoY"
      ? yearApart(earlier.period, current.period)
      : comparator === "QoQ" &&
        changePeriodLabel(earlier.period.label, current.period.label) === "QoQ");
  const rows = table.rows.flatMap(({ cells, line }) => {
    const label = cells[metric]?.trim();
    if (cells[category]?.trim().toLowerCase() !== "margin" || !label) return [];
    const declaredPercent = LABEL_PERCENT.test(label);
    const levels = columns.map(({ item }) => {
      const written = cells[item]?.trim() ?? "";
      return { written, read: percent(written, declaredPercent) };
    });
    const [before, after] = levels.map(({ read }) => read);
    const exact = comparable && before && after ? exactDifference(after.exact, before.exact) : null;
    return [{ label, line, levels, note: cells[note]?.trim(), exact }];
  });
  return rows.length ? { periods, rows, tableLine: table.line, comparator } : null;
}

const CELL = "px-2 py-2";
/** The one margin row the owner's direction table judges: higher EBITDA margin is better. */
const EBITDA_MARGIN = /\bEBITDA margin\b/i;
type Margins = NonNullable<ReturnType<typeof readMargins>>;

function MarginTable({ lead, data }: { lead: LeadProps; data: Margins }) {
  const { periods, rows } = data;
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
          {data.comparator === null ? null : (
            <th scope="col" className={`${CELL} text-right`}>
              Δ {data.comparator}
            </th>
          )}
          <th scope="col" className="w-12">
            <span className="sr-only">Sources</span>
          </th>
        </tr>
      </thead>
      <tbody className="divide-y divide-border-hairline text-text-primary">
        {rows.map(({ label, line, levels, note, exact }) => {
          const text =
            exact === null
              ? null
              : changeText(exact, "%", { priorPeriod: periods[0], currentPeriod: periods[1] });
          const sign = exact === null ? null : changeSign(exact);
          return (
            <tr data-trace-item key={line}>
              <th scope="row" className={`${CELL} font-medium`}>
                {label}
              </th>
              {levels.map(({ read }, index) => (
                <td key={periods[index]} className={`${CELL} text-right tabular-nums`}>
                  {displayNumber(read?.exact, "%", "table")}
                </td>
              ))}
              {data.comparator === null ? null : (
                <td className={`${CELL} text-right tabular-nums`}>
                  {text !== null && sign !== null ? (
                    <DeltaBadge
                      {...deltaBadgeProps({
                        text,
                        sign,
                        tone: tone(
                          EBITDA_MARGIN.test(label) ? "ebitda_margin" : "margin",
                          exact ?? "",
                        ),
                      })}
                    />
                  ) : (
                    DASH
                  )}
                </td>
              )}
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
    <LeadTile span={12} label={TITLE} title={TITLE} tone={data ? "plain" : "gap"}>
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
    </LeadTile>
  );
}
