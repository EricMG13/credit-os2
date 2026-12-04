// D-WCV-001: the temperature bands an admin saves reach the report pages. The report reply carries
// them as `creditBands`; the expected marks and band words are worked by hand from the pairs here.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { deskBands, ReportBands, temperatureMark } from "@/utils/creditColour";
import { ReportReader } from "./ReportLibrary";
import { section, table } from "./report/overview/rows.fixture";
import { ForecastStatement } from "./visuals/ForecastStatement";

const SHA1 = "1".repeat(64);

function snapshot() {
  const leverage = [
    section(
      "Period table",
      10,
      table(11, ["Period", "Start", "End"], [["FY2024", "2023-10-01", "2024-09-30"]]),
    ),
    section(
      "Chart data: leverage",
      20,
      table(
        21,
        ["Period", "Total debt / EBITDA", "Net debt / EBITDA", "Reporting unit", "Basis"],
        [["FY2024", "3.50", "3.00", "x", "Reported"]],
      ),
    ),
  ];
  return {
    catalogue: {
      real: [{ id: "acme", name: "Acme Holdings", issuer: "Acme", metrics: {}, ratings: [] }],
    },
    workspace: {
      runs: {
        acmeKey: {
          folder: "acme",
          issuer: "Acme",
          asOf: "2026-03-31",
          pathway: "credit_snapshot",
          modules: { "CP-1": { outputs: ["acme/cp1"], default: "acme/cp1" } },
          record: { steps: [{ module: "CP-1" }] },
          publicationVerified: true,
          evidence: { sources: [], unused: [], unrecorded: [], handoffs: [], downloads: [] },
        },
      },
      outputs: {
        "acme/cp1": { id: "acme/cp1", run: "acmeKey", module: "CP-1", sha256: SHA1, label: "CP-1" },
      },
      handoffs: { [SHA1]: leverage },
      models: [],
    },
    chips: {},
    // Leverage warm 3.0, hot 4.0: 3.50x is warm; the built-in 5.5x would draw no mark.
    creditBands: { leverage: [3, 4] },
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("ql F-WCV-040", () => {
  it("Edited bands reach every page that draws a temperature", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(
          url === "/connected/snapshot?run=acme"
            ? Response.json(snapshot())
            : Response.json({ error: "not found" }, { status: 404 }),
        ),
      ),
    );
    window.history.replaceState(null, "", "/report/acme#overview");
    render(<ReportReader id="acme" mode="synthetic" />);

    const figure = await screen.findByText("3.50x");
    expect(figure.parentElement?.querySelector("[data-temperature]")).toHaveAttribute(
      "data-band",
      "3.0x–4.0x warm band",
    );
  });

  it("marks the forecast grid by the open report's bands", () => {
    const model = {
      cashflow: {
        units: "USD millions",
        columns: [{ label: "FY2026E", group: "Base case" }],
        rows: [
          {
            label: "Net leverage (net debt / EBITDA)",
            band: "Credit metrics",
            kind: "multiple",
            total: false,
            cells: [{ status: "value", exact: "3.50", display: "3.50x" }],
          },
        ],
      },
    };
    render(
      <ReportBands value={deskBands({ leverage: [3, 4] })}>
        <ForecastStatement model={model} caseMode="one" selectedRawGroup="Base case" />
      </ReportBands>,
    );
    expect(screen.getByText("Warm").parentElement).toHaveAttribute("data-temperature", "warm");
  });

  it("words the server's default pairs exactly as the built-in defaults", () => {
    // react_frontend/market.py DEFAULT_BANDS, as JSON delivers them.
    const sent = deskBands({
      leverage: [5.5, 7],
      cover: [2.5, 2],
      fcf_debt: [5, 0],
      liquidity: [1.5, 1],
      covenant_headroom: [15, 5],
    });
    for (const [metric, value] of [
      ["grossLeverage", "7.1"],
      ["netLeverage", "5.6"],
      ["interestCover", "1.9"],
      ["fcfDebt", "3"],
      ["liquidityCoverage", "0.9"],
      ["covenantHeadroom", "4"],
    ] as const)
      expect(temperatureMark(metric, value, sent)).toEqual(temperatureMark(metric, value));
  });
});
