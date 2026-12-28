import { cx } from "@/utils/cx";
import { periodLabel } from "@/utils/periodLabel";
import { TemperatureDot } from "../coverage/TemperatureDot";
import {
  creditDirectionMarker,
  evidencePath,
  type OutputEntry,
  type Table,
} from "../publishedReport";
import { PublishedSource } from "./PublishedTrace";
import { basisText } from "./leads/foundation/foundationData";
import { IN_EVIDENCE, safeText } from "./leads/kit/reader";
import { columnOf } from "./leads/kit/tables";
import type { LeadProps } from "./leads/types";

const scoreRe = (id: string, title: string) =>
  new RegExp(
    `^[*\`\\s]*(?:${id.replace(".", "\\.")}[*\`\\s]*[-–—:]?\\s*)?${title}(?:\\s*\\([^)]*\\))?[*\`\\s]*$`,
    "i",
  );
const SCORECARD_RE = scoreRe("T2.13", "Credit scorecard");
const ASSESSMENT_RE = scoreRe("T2.14", "Credit assessment");
const SC_COLS = ["Factor", "Level", "Basis"] as const;
const AS_COLS = ["Assessment", "View", "Basis"] as const;
const STEPS = [1, 2, 3, 4, 5] as const;
type ScoreRow = { key: string; val: string; basis: string; line: number };

function readTable(
  entry: OutputEntry,
  pattern: RegExp,
  cols: readonly [string, string, string],
  pw?: string | null,
): { line?: number; rows: ScoreRow[] } {
  const matches = entry.sections.filter((s) => pattern.test(s.heading));
  const table =
    matches.length === 1
      ? matches[0]?.blocks.find((b): b is Table => b.type === "table")
      : undefined;
  const [a = -1, b = -1, c = -1] = table ? cols.map((h) => columnOf(table, h)) : [-1, -1, -1];
  if (!table || a < 0 || b < 0) return { rows: [] };
  return {
    line: matches[0]?.line,
    rows: table.rows.map((r) => {
      const rawBasis = c >= 0 ? (r.cells[c] ?? "").trim() : "";
      const basis = rawBasis ? basisText(rawBasis) : null;
      return {
        key: safeText((r.cells[a] ?? "").trim(), pw) || "–",
        val: safeText((r.cells[b] ?? "").trim(), pw) || "–",
        basis: basis && basis !== IN_EVIDENCE ? basis : "",
        line: r.line,
      };
    }),
  };
}

const tables = (e: OutputEntry, pw?: string | null) =>
  [readTable(e, SCORECARD_RE, SC_COLS, pw), readTable(e, ASSESSMENT_RE, AS_COLS, pw)] as const;
const barFill = (s: number) =>
  s >= 5 ? "bg-pastel-red-ink" : s === 4 ? "bg-pastel-amber-ink" : "bg-pastel-blue-ink";
const dotFor = (s: number | null) =>
  s === 5
    ? ({ level: "hot", band: "5 · Poor (1–5 scale)" } as const)
    : s === 4
      ? ({ level: "warm", band: "4 · Weak (1–5 scale)" } as const)
      : null;

export const riskScoreSectionLines = (e: OutputEntry): number[] =>
  tables(e).flatMap((t) => (t.line !== undefined ? [t.line] : []));
export const hasRiskScores = (e: OutputEntry): boolean => tables(e).some((t) => t.rows.length > 0);

export function RiskScoreGauges({ lead }: { lead: LeadProps }) {
  const [sc, as] = tables(lead.entry, lead.run.pathway);
  if (!sc.rows.length && !as.rows.length) return null;
  const direction = as.rows.find(({ key }) => key.toLowerCase() === "credit direction");
  const cp8 = lead.view.entries.find((item) => item.selected && item.output.module === "CP-8");
  const { workspace } = lead.snapshot as Partial<LeadProps["snapshot"]>;
  const comparison = creditDirectionMarker(
    lead.run,
    workspace?.runs,
    lead.entry,
    direction?.val,
    cp8,
  );
  const src = (line: number, name: string) => (
    <PublishedSource href={evidencePath(lead.run.folder, lead.entry, line)} name={name}>
      Source
    </PublishedSource>
  );
  return (
    <div className="@container grid min-w-0 gap-4">
      {as.rows.length > 0 && (
        <div
          className="grid grid-cols-1 gap-2 @min-[22rem]:grid-cols-2 @min-[48rem]:grid-cols-4"
          aria-label="Credit assessment summary"
        >
          {as.rows.map((item) => (
            <div
              key={item.line}
              data-trace-item
              className="flex min-w-0 flex-col gap-1 rounded-ds-sm border border-border-hairline bg-surface-subtle p-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-1">
                <span className="wrap-anywhere text-caption font-medium text-text-secondary">
                  {item.key}
                </span>
                <div className="ml-auto flex shrink-0 gap-1">
                  {src(item.line, item.key)}
                  {item === direction && comparison && (
                    <PublishedSource href={comparison.href} name="Credit Direction comparison">
                      Source
                    </PublishedSource>
                  )}
                </div>
              </div>
              <span className="text-small font-semibold text-text-primary">
                {item.val}
                {item === direction && comparison
                  ? ` · vs ${periodLabel(comparison.date, { kind: "as-of" })}`
                  : ""}
              </span>
              {item.basis && <span className="text-caption text-text-secondary">{item.basis}</span>}
            </div>
          ))}
        </div>
      )}
      {sc.rows.length > 0 && (
        <ul
          aria-label="Credit scorecard factors"
          className="divide-y divide-border-hairline text-small"
        >
          {sc.rows.map((row) => {
            const score = /^[1-5]$/.test(row.val) ? Number(row.val) : null;
            const mark = dotFor(score);
            const aria =
              score !== null ? `${row.key}: ${String(score)} of 5` : `${row.key}: ${row.val}`;
            return (
              <li
                key={row.line}
                data-trace-item
                className="grid grid-cols-1 items-center gap-2 py-2 sm:grid-cols-[minmax(10rem,1.4fr)_8rem_auto_auto]"
              >
                <div className="min-w-0">
                  <span className="font-medium text-text-primary">{row.key}</span>
                  {row.basis && <p className="text-caption text-text-secondary">{row.basis}</p>}
                </div>
                <div role="img" aria-label={aria} className="grid grid-cols-5 gap-1">
                  {STEPS.map((s) => (
                    <span
                      key={s}
                      aria-hidden="true"
                      className={cx(
                        "h-2 rounded-ds-xs",
                        score !== null && s <= score ? barFill(score) : "bg-surface-subtle",
                      )}
                    />
                  ))}
                </div>
                <div className="flex items-center justify-end gap-1.5">
                  <span className="font-mono font-medium text-text-primary tabular-nums">
                    {row.val}
                  </span>
                  {mark && <TemperatureDot mark={mark} className="size-8" />}
                </div>
                {src(row.line, row.key)}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
