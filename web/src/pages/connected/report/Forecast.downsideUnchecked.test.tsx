import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FORECAST_INPUTS, type OutputEntry, type PublishedRun } from "../publishedReport";
import type { buildReportView } from "../reportView";
import type { Grid } from "../visuals/LegacyForecast";
import { Forecast } from "./Forecast";

it("shows the unchecked downside interest qualification among the first scope limits", () => {
  const sentence = "The downside's interest was not checked against the stress case.";
  const limits = [
    "Cash reflects scheduled payments.",
    "Debt uses the opening balance.",
    sentence,
    ...Array.from({ length: 7 }, (_, index) => `Forecast qualification ${String(index + 4)}.`),
  ];
  const sha256 = "a".repeat(64);
  const source: OutputEntry = {
    selected: true,
    output: {
      id: "forward",
      module: "CP-2G",
      sha256,
      label: "Forward credit model",
      href: "",
    },
    sections: [
      {
        heading: FORECAST_INPUTS,
        level: 3,
        line: 70,
        blocks: [
          {
            type: "text",
            line: 72,
            end: 74,
            text: `\x60\x60\x60json\n${JSON.stringify({ scope_limits: limits })}\n\x60\x60\x60`,
          },
        ],
      },
    ],
  };
  const cashflow: Grid & { units: string; notes: string[]; limits: string[] } = {
    units: "USD millions",
    notes: [],
    limits,
    columns: [{ label: "FY2026E", group: "Base case", start: "2025-04-01", end: "2026-03-31" }],
    rows: [
      {
        label: "Revenue",
        band: "Revenue",
        total: false,
        cells: [{ status: "value", exact: "1050", display: "1050" }],
      },
    ],
  };
  const view: ReturnType<typeof buildReportView> = {
    entries: [source],
    modules: [],
    models: [
      {
        id: "model",
        issuerKey: "issuer",
        runId: "run",
        runFolder: "run",
        href: "",
        download: "",
        sources: [{ output: "forward", sha256, role: "forecast" }],
        cashflow,
      },
    ],
    catalogue: undefined,
    lead: undefined,
  };
  const run = { folder: "run", asOf: "2025-03-31", modules: {} } as unknown as PublishedRun;
  render(<Forecast view={view} run={run} />);
  const scope = within(screen.getByRole("region", { name: "Scope and limits" }));
  expect(scope.getByText(sentence)).toBeVisible();
  expect(scope.queryByText(/This limit carries a reference/)).toBeNull();
});
