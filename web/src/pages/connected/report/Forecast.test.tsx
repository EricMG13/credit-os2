import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import { buildReportView } from "../reportView";
import { Forecast } from "./Forecast";
import { entry } from "./fixtures/chartEntry";

type View = ReturnType<typeof buildReportView>;

const run = { folder: "current" } as PublishedRun;

it("confines a replay to the unpublished preview and its two selected handoff digests", () => {
  const financial = entry("CP-1", "foundation");
  const forward = entry("CP-2G", "forecast");
  const foundation = financial.output;
  const forecast = { ...forward.output, sha256: "f".repeat(64) };
  const retained: PublishedRun = {
    ...run,
    modules: {
      "CP-1": { default: foundation.id, outputs: [foundation.id] },
      "CP-2G": { default: forecast.id, outputs: [forecast.id] },
    },
    forecastReplay: {
      foundationDigest: foundation.sha256,
      forecastDigest: forecast.sha256,
      cashflow: {},
      reconciliation: "Retained handoff 4.17x. Deterministic replay 4.19x.",
      calculationLine: 286,
    },
  };
  const snapshot: Snapshot = {
    preview: { reason: "Partial historical test" },
    catalogue: { real: [] },
    workspace: {
      runs: { current: retained },
      outputs: { [foundation.id]: foundation, [forecast.id]: forecast },
      handoffs: { [foundation.sha256]: financial.sections, [forecast.sha256]: forward.sections },
      models: [],
    },
    chips: {},
  };
  const view = buildReportView(snapshot, "current", retained);
  expect(view.previewForecast?.handoff.output).toBe(forecast);
  expect(view.models).toEqual([]);
  expect(
    buildReportView({ ...snapshot, preview: undefined }, "current", retained).previewForecast,
  ).toBeUndefined();
  expect(
    buildReportView(snapshot, "current", { ...retained, publicationVerified: true })
      .previewForecast,
  ).toBeUndefined();
  const wrong = {
    ...snapshot,
    workspace: {
      ...snapshot.workspace,
      outputs: {
        [foundation.id]: { ...foundation, sha256: "e".repeat(64) },
        [forecast.id]: forecast,
      },
    },
  };
  expect(buildReportView(wrong, "current", retained).previewForecast).toBeUndefined();

  render(<Forecast view={view} run={retained} preview />);
  expect(screen.getByRole("region", { name: "Forecast calculation replay" })).toHaveTextContent(
    "Retained handoff 4.17x. Deterministic replay 4.19x.",
  );
  expect(screen.getByRole("link", { name: "Forecast handoff calculation" })).toHaveAttribute(
    "href",
    `/report/current#evidence/forecast~${forecast.sha256}-286`,
  );
  expect(screen.queryByRole("region", { name: "Published model" })).toBeNull();
});

it("draws the Forecast tiles for a published model in place of section jumps", () => {
  const model = {
    id: "model",
    issuerKey: "issuer",
    runId: "run",
    runFolder: "current",
    href: "",
    download: "",
    sources: [],
    cashflow: {
      units: "USD millions",
      columns: [
        { label: "FY2027E", group: "Base case" },
        { label: "FY2028E", group: "Base case" },
        { label: "FY2027E", group: "Downside case" },
        { label: "FY2028E", group: "Downside case" },
      ],
      rows: [
        {
          label: "Cash proxy (not issuer free cash flow)",
          band: "Cash",
          total: true,
          cells: [
            { status: "value", exact: "10", display: "10" },
            { status: "value", exact: "12", display: "12" },
            { status: "value", exact: "5", display: "5" },
            { status: "value", exact: "6", display: "6" },
          ],
        },
      ],
    },
    register: {
      heading: "Forecast assumptions",
      headers: ["Item"],
      intro: "Recorded assumption.",
      rows: [["Debt"]],
    },
  };
  const view: View = {
    catalogue: undefined,
    lead: undefined,
    entries: [],
    modules: [],
    models: [model as unknown as View["models"][number]],
  };
  render(<Forecast view={view} run={run} />);
  // Tiles replace the section jumps: each part of the page is a named region.
  expect(screen.queryByRole("navigation", { name: "Forecast sections" })).toBeNull();
  expect(screen.queryByLabelText("Jump to section")).toBeNull();
  for (const name of [
    "Forecast",
    "Net leverage path",
    "Forecast grid",
    "Assumptions by case",
    "Scope and limits",
  ])
    expect(screen.getByRole("region", { name })).toBeInTheDocument();
  expect(document.getElementById("forecast-run-charts")).toBeNull(); // G-31: chart tables moved to Evidence › Audit
  // The cases' figures and the model are drawn with their values: each case in the header's
  // switch, the selected case's cash proxy under it.
  const items = within(screen.getByRole("radiogroup", { name: "Case" })).getAllByRole("radio");
  expect(items.map((item) => item.textContent)).toEqual([
    "Base case",
    "Upside: not in this run", // G-10: a hatched chip carries its reason
    "Downside case",
    "All",
  ]); // G-10: chips draw the unique case name;
  expect(screen.getByLabelText("Selected case cash proxy")).toHaveTextContent("12");
  fireEvent.click(
    within(screen.getByRole("radiogroup", { name: "Case" })).getByRole("radio", {
      name: /^Downside case/u,
    }),
  );
  expect(screen.getByLabelText("Selected case cash proxy")).toHaveTextContent("6");
  expect(document.getElementById("forecast-model")).not.toBeNull();
  expect(window.location.hash).toBe("");
});

it("draws only the header and the run charts when no model was published", () => {
  const view: View = {
    catalogue: undefined,
    lead: undefined,
    entries: [],
    modules: [],
    models: [],
  };
  const { rerender } = render(<Forecast view={view} run={run} />);
  const header = screen.getByRole("region", { name: "Forecast" });
  expect(
    within(header).getByText("No forecast model was published for this run."),
  ).toBeInTheDocument();
  for (const name of [
    "Net leverage path",
    "Forecast grid",
    "Assumptions by case",
    "Scope and limits",
  ])
    expect(screen.queryByRole("region", { name })).toBeNull();
  expect(screen.queryByRole("navigation", { name: "Forecast sections" })).toBeNull();
  expect(screen.queryByLabelText("Jump to section")).toBeNull();
  expect(screen.queryByRole("list", { name: "Forecast cases" })).toBeNull();
  expect(document.getElementById("forecast-cases")).toBeNull();
  expect(document.getElementById("forecast-model")).toBeNull();
  expect(document.getElementById("forecast-assumptions")).toBeNull();
  expect(document.getElementById("forecast-run-charts")).toBeNull(); // G-31: chart tables moved to Evidence › Audit
  // The run's chart tables are no longer drawn here, deep-linked or not.
  const charts = () => screen.queryByRole("region", { name: "Chart tables from this run" });
  expect(charts()).toBeNull(); // G-31: chart tables moved to Evidence › Audit
  rerender(<Forecast view={view} run={run} section="run-charts" />);
  expect(charts()).toBeNull(); // G-31: chart tables moved to Evidence › Audit
});
