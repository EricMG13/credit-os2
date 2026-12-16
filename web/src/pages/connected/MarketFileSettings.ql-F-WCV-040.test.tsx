// D-WCV-001: the temperature bands an admin saves reach the report pages. The report reply carries
// them as `creditBands`; the expected marks and band words are worked by hand from the pairs here.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { deskBands, ReportBands, temperatureMark } from "@/utils/creditColour";
import { Coverage } from "./Coverage";
import { markdownHandoff } from "./report/leads/lead.fixture";
import { ReportReader } from "./ReportLibrary";
import { section, table } from "./report/overview/rows.fixture";
import { envelope, workbenchMeta } from "./workbench/invariantFixture";
import { ForecastStatement } from "./visuals/ForecastStatement";

const SHA1 = "1".repeat(64);
const SHA2 = "2".repeat(64);

const YEARS = [
  { year: 2025, start: "2024-04-01", end: "2025-03-31" },
  { year: 2026, start: "2025-04-01", end: "2026-03-31" },
];
const columns = (group: string) =>
  YEARS.map(({ year, start, end }) => ({ label: `FY${String(year)}E`, group, start, end }));

/** The forward model's handoff and its calculation: net leverage 3.33x in the base case. */
function forward() {
  const input = {
    years: YEARS,
    currency: "USD",
    base_drivers: { revenue_growth: { values: [0.1025, 0.07], rationale: "Written base" } },
  };
  const handoff = markdownHandoff(
    "CP-2G",
    [
      "## Findings",
      "### Bottom line",
      "Revenue grows.",
      "### Key findings",
      "Cash improves.",
      "### Forecast inputs (machine-readable)",
      "```json",
      JSON.stringify(input),
      "```",
    ].join("\n"),
    { id: "acme/cp2g", sha256: SHA2 },
  );
  const model = {
    id: "acme/cp2g",
    issuerKey: "acme",
    runId: "acmeKey",
    runFolder: "acme",
    href: "",
    download: "downloads/acme/annual.md",
    sources: [{ output: "acme/cp2g", sha256: SHA2, role: "forecast" }],
    cashflow: {
      limits: [],
      units: "USD millions",
      columns: [
        { label: "FY2024", group: "Actual", start: "2023-04-01", end: "2024-03-31" },
        ...columns("Base case"),
        ...columns("Downside case"),
      ],
      rows: [
        {
          label: "Net leverage (net debt / EBITDA)",
          band: "Credit metrics",
          kind: "multiple",
          total: true,
          cells: ["4.44", "3.33", "3.12", "7.10", "6.23"].map((exact) => ({
            status: "value",
            exact,
            display: exact,
          })),
        },
      ],
    },
  };
  return { sections: handoff.sections, model };
}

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
  const { sections, model } = forward();
  return {
    catalogue: {
      real: [{ id: "acme", name: "Acme Holdings", issuer: "Acme", metrics: {}, ratings: [] }],
    },
    workspace: {
      runs: {
        acmeKey: {
          folder: "acme",
          issuer: "Acme",
          issuerKey: "acme",
          asOf: "2026-03-31",
          pathway: "credit_snapshot",
          modules: {
            "CP-1": { outputs: ["acme/cp1"], default: "acme/cp1" },
            "CP-2G": { outputs: ["acme/cp2g"], default: "acme/cp2g" },
          },
          record: { steps: [{ module: "CP-1" }, { module: "CP-2G" }] },
          publicationVerified: true,
          evidence: { sources: [], unused: [], unrecorded: [], handoffs: [], downloads: [] },
        },
      },
      outputs: {
        "acme/cp1": { id: "acme/cp1", run: "acmeKey", module: "CP-1", sha256: SHA1, label: "CP-1" },
        "acme/cp2g": {
          id: "acme/cp2g",
          run: "acmeKey",
          module: "CP-2G",
          sha256: SHA2,
          label: "CP-2G",
          href: "",
        },
      },
      handoffs: { [SHA1]: leverage, [SHA2]: sections },
      models: [model],
    },
    chips: {},
    // Leverage warm 3.0, hot 4.0: 3.50x is warm; the built-in 5.5x would draw no mark.
    creditBands: { leverage: [3, 4] },
  };
}

function mockCoverageBands(value: string) {
  const creditBands = { leverage: [3, 4] };
  const rows = [
    {
      key: "acme",
      name: "Acme",
      runFolder: "2026-06-30",
      runState: "Delivered",
      cp1: { ratio: { net_debt_to_ebitda: { value, unit: "x" } } },
    },
  ];
  const fetcher = vi.fn<typeof fetch>((address, init) => {
    if (address === "/connected/coverage/meta")
      return Promise.resolve(envelope({ ...workbenchMeta, totalCount: 1, creditBands }));
    if (address !== "/connected/coverage/query" || typeof init?.body !== "string")
      throw new Error("Expected a Coverage query with a JSON body");
    const updated = init.body.includes('"snapshotRevision":"updated"');
    const data = {
      rows,
      totalCount: 1,
      excludedCounts: { unverified: 0, preview: 0, missing: 0 },
      creditBands: updated ? { leverage: [5.5, 7] } : creditBands,
    };
    return Promise.resolve(
      Response.json({
        schemaVersion: 2,
        snapshotRevision: updated ? "updated" : "fixture",
        warnings: [],
        data,
      }),
    );
  });
  vi.stubGlobal("fetch", fetcher);
  window.history.replaceState(null, "", "/coverage");
  return fetcher;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("ql F-WCV-040", () => {
  const serve = (address: string, reply: unknown) => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(
          url === address ? Response.json(reply) : Response.json({}, { status: 404 }),
        ),
      ),
    );
  };
  const open = (hash: string) => {
    cleanup();
    serve("/connected/snapshot?run=acme", snapshot());
    window.history.replaceState(null, "", `/report/acme${hash}`);
    render(<ReportReader id="acme" mode="synthetic" />);
  };
  /** The bands marked beside the gauge figure 3.50x. */
  const gaugeBands = async () =>
    (await screen.findAllByText("3.50x")).map((figure) =>
      figure.parentElement?.querySelector("[data-temperature]")?.getAttribute("data-band"),
    );
  const gridMark = async () => {
    const grid = within(await screen.findByRole("table", { name: "Forecast grid" }));
    return grid.getByText("3.33x").closest("[data-temperature]");
  };

  it("Edited bands reach every page that draws a temperature", async () => {
    // The report overview's gauges, then the Financial foundation module's.
    for (const hash of ["#overview", "#modules/CP-1"]) {
      open(hash);
      expect(await gaugeBands(), hash).toContain("3.0x–4.0x warm band");
    }
    // The Forecast tab's grid, then the same grid on the forward model's module page.
    for (const hash of ["#forecast", "#modules/CP-2G"]) {
      open(hash);
      const mark = (await gridMark())?.getAttribute("data-temperature") ?? null;
      expect([hash, mark]).toEqual([hash, "warm"]);
    }
  });

  it("shows edited bands with the first rendered Monitor and Screener rows", async () => {
    mockCoverageBands("3.50");
    render(<Coverage readOnly />);
    const monitorRow = await screen.findByRole("row", { name: /Acme/ });
    expect(within(monitorRow).getByText("3.50x")).toBeVisible();
    expect(monitorRow.querySelector("[data-temperature]")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Screener" }));
    const screener = await screen.findByRole("table", { name: "Screener table" });
    const screenerRow = await within(screener).findByRole("row", { name: /Acme/ });
    expect(screenerRow.querySelector("[data-temperature]")).toBeNull();
    const netLev = within(screener).getByRole("button", { name: "Net leverage" });
    expect(netLev).toHaveAccessibleDescription(/3\.0x–4\.0x \(amber\).*4\.0x and above \(red\)/);
    const cell = within(screenerRow).getByText("3.50x").closest('[role="cell"]');
    expect(cell).not.toHaveClass("bg-pastel-amber-fill");
    fireEvent.click(screen.getByRole("button", { name: "Display" }));
    fireEvent.click(screen.getByRole("switch", { name: "Pastel Shading" }));
    expect(cell).toHaveClass("bg-pastel-amber-fill");
  });

  it("updates Screener pastel shading and bands after a 410 revision hint", async () => {
    const fetcher = mockCoverageBands("6.0");
    render(<Coverage readOnly />);
    const monitorRow = await screen.findByRole("row", { name: /Acme/ });
    expect(within(monitorRow).getByText("6.00x")).toBeVisible();
    expect(monitorRow.querySelector("[data-temperature]")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Screener" }));
    const screener = within(await screen.findByRole("table", { name: "Screener table" }));
    const cell = () => screener.getByText("6.00x").closest('[role="cell"]');
    expect(cell()?.querySelector("[data-temperature]")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Display" }));
    fireEvent.click(screen.getByRole("switch", { name: "Pastel Shading" }));
    expect(cell()).toHaveClass("bg-pastel-red-fill");
    expect(screener.getByRole("button", { name: "Net leverage" })).toHaveAccessibleDescription(
      /4\.0x and above \(red\)/,
    );

    fetcher.mockClear();
    fetcher.mockImplementationOnce(() =>
      Promise.resolve(
        Response.json({ error: "snapshot_expired", currentRevision: "updated" }, { status: 410 }),
      ),
    );
    fireEvent.click(screener.getByRole("button", { name: "Net leverage" }));
    await screen.findByText("Coverage snapshot refreshed");
    expect(cell()).toHaveClass("bg-pastel-amber-fill");
    expect(cell()).not.toHaveClass("bg-pastel-red-fill");
    expect(screener.getByRole("button", { name: "Net leverage" })).toHaveAccessibleDescription(
      /5\.5x–7\.0x \(amber\)/,
    );
    expect(
      fetcher.mock.calls.map(([address, init]) => [address, init?.method, init?.body]),
    ).toEqual([
      [
        "/connected/coverage/query",
        "POST",
        expect.stringContaining('"snapshotRevision":"fixture"'),
      ],
      [
        "/connected/coverage/query",
        "POST",
        expect.stringContaining('"snapshotRevision":"updated"'),
      ],
    ]);

    fireEvent.click(screen.getByRole("button", { name: "Monitor" }));
    const monitor = await screen.findByRole("row", { name: /Acme/ });
    expect(within(monitor).getByText("6.00x")).toBeVisible();
    expect(monitor.querySelector("[data-temperature]")).toBeNull();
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
