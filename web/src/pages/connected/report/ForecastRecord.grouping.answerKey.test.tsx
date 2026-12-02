// Answer key T7b (spec 02-spec-amendments §1.3, ruling G-8): the pane groups caveats by figure.
// One entry per figure, then each distinct reason once, then the periods it covers.
//
// Today's count (recorded before the component changes): the tracked proof/handoffs/CP-2G.md
// writes "No independently stated amount in this proof case." for Dividends in all six
// case/year cells (`dividends` in each forecast_lines entry, lines ~99-199: REFERENCE and DOWNSIDE, FY2026,
// FY2027, FY2028). writtenTrace emits one detail per period, each carrying the reason, so the
// reason appears 7 times (6 details plus once in notes.gaps) and every period label once. No Dividends period carries a written
// value in CP-2G, so the written-value check below is exercised by an added column only if CP-2G
// ever writes one.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";
import { forecastTraceContext, type ForecastModel } from "./ForecastRecord";

const REASON = "No independently stated amount in this proof case.";

type Line = { amount: string | null; reason?: string };
type Entry = { case: string; year: number; lines: Record<string, Line> };

function cp2gForecastLines(): Entry[] {
  const text = readFileSync(resolve(__dirname, "../../../../../proof/handoffs/CP-2G.md"), "utf8");
  const block = text.split("```json")[1]?.split("```")[0];
  if (!block) throw new Error("CP-2G.md has no json block");
  const parsed = JSON.parse(block) as { forecast_lines: Entry[] };
  return parsed.forecast_lines;
}

function dividendsModel() {
  const entries = cp2gForecastLines();
  const columns = entries.map(({ case: key, year }) => ({
    label: `FY${String(year)}`,
    group: key === "REFERENCE" ? "Base case" : "Downside case",
    case: key,
    start: `${String(year)}-04-01`,
    end: `${String(year + 1)}-03-31`,
  }));
  const cells = entries.map(({ lines }) => {
    const line = lines.dividends;
    if (!line) throw new Error("CP-2G entry lacks dividends");
    return line.amount === null
      ? { status: "na", exact: null, display: "n.a.", reason: line.reason }
      : { status: "value", exact: line.amount, display: line.amount };
  });
  const model = {
    cashflow: {
      units: "USD millions",
      columns,
      rows: [{ id: "dividends", label: "Dividends", band: "Cash", cells: [] }],
      written: {
        units: "USD millions",
        columns,
        rows: [{ id: "dividends", label: "Dividends", band: "Cash", cells }],
      },
    },
  } as unknown as ForecastModel;
  return { model, columns, cells };
}

it("names the figure once, the reason once and each period it covers once", () => {
  const { model, columns, cells } = dividendsModel();
  const trace = forecastTraceContext(model, { years: [] }, "Dividends", {
    writtenRowId: "dividends",
  });
  const text = [
    ...trace.details.map(({ label, value }) => `${label} ${value ?? ""}`),
    ...((trace.notes?.gaps ?? []) as string[]),
  ].join("\n");
  const count = (needle: string) => text.split(needle).length - 1;

  expect(count(REASON)).toBe(1);
  const labels = columns.map(
    ({ label, group, start, end }) => `${group} · ${label} (${start} to ${end})`,
  );
  for (const label of labels) expect(count(label)).toBe(1);
  const entry = trace.details.find(({ value }) => value?.includes(REASON));
  expect(entry?.label).toBe("Dividends");
  for (const label of labels) expect(entry?.value).toContain(label);
  const positions = labels.map((label) => entry?.value?.indexOf(label) ?? -1);
  expect(positions).toEqual([...positions].sort((a, b) => a - b));
  expect(trace.details.filter(({ label }) => label === "Dividends")).toHaveLength(1);

  // A period with a written value keeps it as written (none in CP-2G today).
  cells.forEach((cell, index) => {
    const exact = (cell as { exact: string | null }).exact;
    if (exact) expect(text).toContain(`${exact} USD millions`);
    else expect(labels[index]).toBeDefined();
  });
});
