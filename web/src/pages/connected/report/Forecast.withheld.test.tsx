import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import { buildReportView } from "../reportView";
import { Forecast } from "./Forecast";
import { entry } from "./fixtures/chartEntry";

// D-ORC-016: the words the run records when it withholds a layer-1 model for a missing scale
// (`require_layer1_scale`, cpos_forecast.py), and the same words as a page draws them.
const RECORDED =
  "the forecast inputs state no `scale` or `currency`, so it is unknown whether their " +
  "amounts are millions or thousands";
const DRAWN =
  "the forecast inputs state no scale or currency, so it is unknown whether their " +
  "amounts are millions or thousands";

function drawn(forecastWithheld: string | undefined, forward = false) {
  const source = entry("CP-2G", "forecast");
  const run = {
    folder: "current",
    modules: forward ? { "CP-2G": { default: source.output.id, outputs: [source.output.id] } } : {},
    ...(forecastWithheld === undefined ? {} : { forecastWithheld }),
  } as unknown as PublishedRun;
  const snapshot: Snapshot = {
    catalogue: { real: [] },
    workspace: {
      runs: { current: run },
      outputs: forward ? { [source.output.id]: source.output } : {},
      handoffs: forward ? { [source.output.sha256]: source.sections } : {},
      models: [],
    },
    chips: {},
  };
  render(<Forecast view={buildReportView(snapshot, "current", run)} run={run} />);
  return screen.getByRole("region", { name: "Forecast" });
}

describe("a run that withheld its forward model", () => {
  it.each([
    ["without the forward module", false],
    ["with the forward module", true],
  ])("says so once, with the recorded reason, %s", (_, forward) => {
    const header = drawn(RECORDED, forward);
    expect(
      within(header).getAllByText(`The forward model was withheld from this run: ${DRAWN}.`),
    ).toHaveLength(1);
    expect(header).toHaveTextContent("Forward model withheld");
    expect(header).not.toHaveTextContent(/did not run in this run/u);
    expect(header).not.toHaveTextContent(/No forecast model was published|`/u);
  });

  it("keeps a reason that cites a file off the page and still says the model was withheld", () => {
    const header = drawn("the inputs in annual-report.pdf page 4 could not be read");
    expect(header).toHaveTextContent(
      "The forward model was withheld from this run. Its recorded reason cannot be shown here.",
    );
    expect(header).not.toHaveTextContent(/annual-report/u);
  });

  it("draws a many-line validation report as a reason that cannot be shown", () => {
    const header = drawn("1 validation error for Inputs\nbase.cash\n  Field required");
    expect(header).toHaveTextContent("Its recorded reason cannot be shown here.");
    expect(header).not.toHaveTextContent(/validation error/u);
  });

  it("leaves a run that records no withholding as it was", () => {
    const header = drawn(undefined);
    expect(header).toHaveTextContent("No forward model in this run");
    expect(header).toHaveTextContent("Forward credit model did not run in this run.");
    expect(header).toHaveTextContent("No forecast model was published for this run.");
    expect(header).not.toHaveTextContent(/withheld/u);
  });
});
