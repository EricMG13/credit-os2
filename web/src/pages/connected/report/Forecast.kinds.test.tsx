// G-28 on Forward model: the chip restricts the model's own forecast columns to the selected kind.
// Synthetic model (FY2026E and Q1 2026E columns), built from the model contract; not a real handoff.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { markdownHandoff } from "./leads/lead.fixture";
import { Modules } from "./Modules";
import { PublishedTraceProvider } from "./PublishedTrace";

afterEach(cleanup);

const run = { folder: "run", issuer: "Issuer", asOf: "2025-03-31" } as PublishedRun;
const snapshot = { chips: {} } as Snapshot;
const cell = (exact: string) => ({ exact, display: exact, status: "value" });

function handoff(): OutputEntry {
  const entry = markdownHandoff(
    "CP-2G",
    [
      "## Findings",
      "### Bottom line",
      "Revenue grows in the published base case.",
      "### Forecast inputs (machine-readable)",
      "```json",
      JSON.stringify({
        years: [{ year: 2026, start: "2026-01-01", end: "2026-12-31" }],
        currency: "USD",
        base_drivers: { revenue_growth: { values: [0.1], rationale: "Written base" } },
      }),
      "```",
    ].join("\n"),
    { id: "run/a.md", href: "downloads/run/a/CP-2G.md", sha256: "a".repeat(64) },
  );
  return { ...entry, selected: true };
}

type Variant = { written?: boolean; ltm?: boolean };

function model(entry: OutputEntry, { written, ltm }: Variant = {}) {
  const withLtm = <T,>(values: T[], first: T) => (ltm ? [first, ...values] : values);
  return {
    id: entry.output.id,
    issuerKey: "issuer",
    runId: "run",
    runFolder: "run",
    href: "",
    download: entry.output.href.replace(/CP-2G\.md$/u, "annual.md"),
    sources: [{ output: entry.output.id, sha256: entry.output.sha256, role: "forecast" }],
    cashflow: {
      limits: [],
      units: "USD millions",
      columns: withLtm(
        [
          { label: "FY2026E", group: "Base case", start: "2026-01-01", end: "2026-12-31" },
          { label: "Q1 2026E", group: "Base case", start: "2026-01-01", end: "2026-03-31" },
        ],
        {
          label: "LTM Dec-2025",
          group: "Last twelve months",
          start: "2025-01-01",
          end: "2025-12-31",
        },
      ),
      rows: [
        {
          id: "revenue",
          label: "Revenue",
          band: "P&L",
          kind: "money",
          total: true,
          cells: withLtm(["400", "100"], "380").map(cell),
        },
        {
          id: "net_leverage",
          label: "Net leverage (net debt / EBITDA)",
          band: "Credit metrics",
          kind: "multiple",
          cells: withLtm(["3.0", "3.2"], "3.1").map(cell),
        },
      ],
      ...(written
        ? {
            written: {
              units: "USD millions",
              columns: [
                {
                  label: "FY2026E",
                  group: "Base case",
                  case: "BASE",
                  start: "2026-01-01",
                  end: "2026-12-31",
                },
                {
                  label: "Q1 2026E",
                  group: "Base case",
                  case: "BASE",
                  start: "2026-01-01",
                  end: "2026-03-31",
                },
              ],
              rows: [
                {
                  id: "revenue",
                  label: "Revenue",
                  band: "P&L",
                  kind: "money",
                  cells: ["401", "101"].map(cell),
                },
              ],
            },
          }
        : {}),
    },
  };
}

function open(variant: Variant = {}, custom?: (entry: OutputEntry) => unknown) {
  const entry = handoff();
  const view: ReportView = {
    entries: [entry],
    models: [custom ? custom(entry) : model(entry, variant)].flat() as ReturnType<typeof model>[],
    catalogue: undefined,
    lead: undefined,
    modules: [{ id: "CP-2G", name: "Forward credit model", state: "Delivered", outputs: [entry] }],
  };
  return render(
    <PublishedTraceProvider
      snapshot={snapshot}
      folder={run.folder}
      entries={[entry]}
      route="modules"
    >
      <Modules snapshot={snapshot} run={run} view={view} module="CP-2G" />
    </PublishedTraceProvider>,
  );
}

const grid = () => within(screen.getByRole("table", { name: "Forecast grid" }));
const chip = (name: string) => screen.getByRole("radio", { name });

it("offers FY and Quarter, FY selected: the grid draws FY2026E and not Q1 2026E", () => {
  open();
  expect(
    screen.getAllByRole("radio", { name: /^(FY|LTM|Quarter)$/ }).map((c) => c.textContent),
  ).toEqual(["FY", "Quarter"]);
  expect(chip("FY")).toHaveAttribute("aria-checked", "true");
  expect(grid().queryByText(/Q1-26/)).toBeNull();
  expect(grid().getByText(/FY26E/)).toBeVisible();
});

it("pressing Quarter draws Q1 2026E and not FY2026E", () => {
  open();
  fireEvent.click(chip("Quarter"));
  expect(chip("Quarter")).toHaveAttribute("aria-checked", "true");
  expect(grid().getByText(/Q1-26/)).toBeVisible();
  expect(grid().queryByText(/FY26E/)).toBeNull();
});

const GAP = /no unique ratio for this case and recorded date span/;

it("M1: under FY the grid, with the written figures, holds FY only, and no gap is drawn", () => {
  open({ written: true });
  expect(grid().queryByText(/Q1-26/)).toBeNull();
  expect(grid().getByText(/FY26E/)).toBeVisible();
  expect(screen.getAllByText(/\$401m/).length).toBeGreaterThan(0);
  expect(screen.queryAllByText(/\$101m/)).toHaveLength(0);
  expect(screen.queryAllByTitle(GAP)).toHaveLength(0);
});

it("M1: pressing Quarter holds Q1 only, and no gap is drawn", () => {
  open({ written: true });
  fireEvent.click(chip("Quarter"));
  expect(grid().getByText(/Q1-26/)).toBeVisible();
  expect(screen.getAllByText(/\$101m/).length).toBeGreaterThan(0);
  expect(grid().queryByText(/FY26E/)).toBeNull();
  expect(screen.queryAllByText(/\$401m/)).toHaveLength(0);
  expect(screen.queryAllByTitle(GAP)).toHaveLength(0);
});

it("defect A: an LTM history column no chip offers stays under FY and under Quarter", () => {
  open({ ltm: true });
  expect(screen.getAllByText(/\$380m/).length).toBeGreaterThan(0);
  fireEvent.click(chip("Quarter"));
  expect(screen.getAllByText(/\$380m/).length).toBeGreaterThan(0);
});

it("defect B: Sources and uses is drawn under FY and not drawn under Quarter, with no false gap", () => {
  open();
  expect(screen.getByRole("region", { name: "Sources and uses" })).toBeVisible();
  fireEvent.click(chip("Quarter"));
  expect(screen.queryByRole("region", { name: "Sources and uses" })).toBeNull();
  expect(screen.queryByText(/publishes no forecast year/)).toBeNull();
});

it("LOW 2b: a Q1 column only in the other grid is not offered as a chip, and the grid stays readable", () => {
  open({}, (entry) => {
    const base = model(entry);
    return {
      ...base,
      cashflow: {
        ...base.cashflow,
        columns: [base.cashflow.columns[0]],
        rows: base.cashflow.rows.map((row) => ({ ...row, cells: [row.cells[0]] })),
        other: {
          columns: [
            { label: "Q1 2026E", group: "Upside case", start: "2026-01-01", end: "2026-03-31" },
          ],
          rows: [
            {
              id: "revenue",
              label: "Revenue",
              band: "P&L",
              kind: "money",
              total: true,
              cells: [cell("120")],
            },
          ],
        },
      },
    };
  });
  expect(
    screen.queryAllByRole("radio", { name: /^(FY|LTM|Quarter)$/ }).map((c) => c.textContent),
  ).toEqual(["FY"]);
  expect(screen.queryByText(/no readable calculation record/)).toBeNull();
});

function withUpside(kinds: ("FY" | "Q1")[]) {
  const spec = {
    FY: { label: "FY2026E", end: "2026-12-31", value: "440" },
    Q1: { label: "Q1 2026E", end: "2026-03-31", value: "110" },
  };
  return (entry: OutputEntry) => {
    const base = model(entry);
    return {
      ...base,
      cashflow: {
        ...base.cashflow,
        other: {
          columns: kinds.map((k) => ({
            label: spec[k].label,
            group: "Upside case",
            start: "2026-01-01",
            end: spec[k].end,
          })),
          rows: [
            {
              id: "revenue",
              label: "Revenue",
              band: "P&L",
              kind: "money",
              total: true,
              cells: kinds.map((k) => cell(spec[k].value)),
            },
          ],
        },
      },
    };
  };
}

const caseRadios = () => screen.queryAllByRole("radio", { name: /^Upside/ });

it("S3-T9c: a case written only in FY is offered under FY, not offered under Quarter, and not called absent", () => {
  open({}, withUpside(["FY"]));
  expect(caseRadios().length).toBeGreaterThan(0);
  fireEvent.click(chip("Quarter"));
  expect(caseRadios()).toHaveLength(0);
  expect(screen.queryByText(/Upside.*not in this run/)).toBeNull();
});

it("S3-T9c: a case written in both kinds stays offered under both", () => {
  open({}, withUpside(["FY", "Q1"]));
  expect(caseRadios().length).toBeGreaterThan(0);
  fireEvent.click(chip("Quarter"));
  expect(caseRadios().length).toBeGreaterThan(0);
});

it("E-RP-05: a chosen case the next published model lacks falls back; one enabled chip is checked, no gap state", () => {
  open({}, (entry) => [withUpside(["FY", "Q1"])(entry), { ...model(entry), id: "run/b.md" }]);
  const upside = screen.getByRole("radio", { name: /^Upside/ });
  fireEvent.click(upside);
  expect(screen.getByRole("radio", { name: /^Upside/ })).toHaveAttribute("aria-checked", "true");
  fireEvent.change(screen.getByLabelText("Published model"), { target: { value: "1" } });
  const cases = screen
    .getAllByRole("radio")
    .filter((c) => /^(Base|Upside|Downside|All)/.test(c.textContent));
  const checked = cases.filter((c) => c.getAttribute("aria-checked") === "true");
  expect(checked.map((c) => c.textContent)).toEqual(["Base case"]);
  expect(checked[0]).not.toHaveAttribute("aria-disabled", "true");
  // The chip label may say "not in this run"; the panel kicker must not.
  expect(screen.queryByText(/ · not in this run/)).toBeNull();
});

it("E-RP-05: a chosen case that the period kind drops falls back to Base, one chip checked", () => {
  open({}, withUpside(["FY"]));
  fireEvent.click(screen.getByRole("radio", { name: /^Upside/ }));
  fireEvent.click(chip("Quarter"));
  const checked = screen
    .getAllByRole("radio", { name: /case$|^All$/ })
    .filter((c) => c.getAttribute("aria-checked") === "true");
  expect(checked.map((c) => c.textContent)).toEqual(["Base case"]);
  expect(screen.queryByText(/ · not in this run/)).toBeNull();
});
