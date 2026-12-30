import { afterEach, describe, expect, it, vi } from "vitest";
import { makePayload } from "../components/payload.fixture";
import type { ModelPeriod, ModelRow, SnapshotPayload } from "../types";
import {
  DEFAULT_CASE_ASSUMPTIONS,
  DEFAULT_MODEL_ASSUMPTIONS,
  evaluateModel,
  setAllDriverDelta,
  setYearDriverDelta,
  type EvaluatedModel,
} from "./modelEngine";
import { buildModelCsv, downloadModelCsv, safeCsvText } from "./exportModelCsv";

type Model = SnapshotPayload["model"];

const period = (id: string, group: ModelPeriod["group"], compactLabel: string): ModelPeriod => ({
  id,
  label: compactLabel,
  compactLabel,
  group,
  endDate: null,
  yearIndex: null,
});

function sampleModel(): Model {
  const periods: ModelPeriod[] = [
    period("FY25", "historic", "FY25"),
    period("LTM", "ltm", "LTM"),
    period("B1", "base", "FY26E"),
    period("D1", "downside", "FY26D"),
  ];
  const makeRow = (
    id: string,
    label: string,
    cells: Record<string, { value: string | null; display: string }>,
    editable = true,
  ): ModelRow => ({
    id,
    label,
    display: label,
    style: "plain",
    groupParentId: null,
    editable,
    formatKind: "money",
    unit: null,
    cells: Object.fromEntries(
      periods.map((p) => {
        const c = cells[p.id] ?? { value: null, display: "–" };
        return [p.id, { value: c.value, display: c.display, traceId: null, reason: null }];
      }),
    ),
  });

  return {
    unit: "USD millions",
    periods,
    sections: [
      {
        id: "is",
        title: "Income statement",
        rows: [
          makeRow("Income statement|Revenue", "Revenue", {
            FY25: { value: "1000", display: "1,000.0" },
            LTM: { value: "1050", display: "1,050.0" },
            B1: { value: "1100", display: "1,100.0" },
            D1: { value: "980", display: "980.0" },
          }),
          makeRow("Income statement|Adj. EBITDA", "Adj. EBITDA", {
            FY25: { value: "-0", display: "0.0" },
            LTM: { value: "-42.5", display: "(42.5)" },
            B1: { value: "220", display: "220.0" },
            D1: { value: "180", display: "180.0" },
          }),
        ],
      },
      {
        id: "cf",
        title: "Cash flow",
        rows: [
          makeRow(
            "Cash flow|CFO",
            "CFO",
            {
              FY25: { value: null, display: "212.0m" },
              LTM: { value: null, display: "–" },
              B1: { value: "105", display: "105.0" },
              D1: { value: "70", display: "70.0" },
            },
            false,
          ),
        ],
      },
      {
        id: "rep",
        title: "As reported",
        rows: [
          makeRow(
            "As reported|Raw line",
            "Raw line",
            {
              FY25: { value: "999", display: "999.0" },
              LTM: { value: "999", display: "999.0" },
              B1: { value: "999", display: "999.0" },
              D1: { value: "999", display: "999.0" },
            },
            false,
          ),
        ],
      },
    ],
    forecastEngine: {
      ebitda_basis: "adj_ebitda",
      downside_mode: "drivers",
      outflow_signs: {},
      anchor_period_id: "LTM",
      anchor_revenue: "1050",
      anchor_closing_debt: "1000",
      anchor_closing_cash: "100",
      anchor_undrawn: "100",
      base_years: [
        {
          period_id: "B1",
          revenue: "1100",
          ebitda: "220",
          interest: "60",
          tax_wc: "55",
          cfo: "105",
          capex: "44",
          fcf: "61",
          closing_debt: "1000",
          closing_cash: "161",
          undrawn: "100",
          liquidity: "261",
          net_debt: "839",
          drivers: {},
        },
      ],
      downside_years: [
        {
          period_id: "D1",
          revenue: "980",
          ebitda: "180",
          interest: "60",
          tax_wc: "50",
          cfo: "70",
          capex: "40",
          fcf: "30",
          closing_debt: "1000",
          closing_cash: "130",
          undrawn: "100",
          liquidity: "230",
          net_debt: "870",
          drivers: {},
        },
      ],
    },
  };
}

describe("safeCsvText", () => {
  it.each([
    ["=1+1", "'=1+1"],
    ["+cmd", "'+cmd"],
    ["-cmd", "'-cmd"],
    ["@SUM(A1)", "'@SUM(A1)"],
    ["\t=1", '"\'\t=1"'],
    ["\r=1", '"\'\r=1"'],
    [" =1+1", "' =1+1"],
    ["\n=1+1", '"\'\n=1+1"'],
    ["\tplain", '"\'\tplain"'],
    ["\rplain", '"\'\rplain"'],
  ])("guards formula injection for %j", (input, expected) => {
    expect(safeCsvText(input)).toBe(expected);
  });

  it("applies RFC-4180 quoting for commas, semicolons, tabs, quotes, and newlines", () => {
    expect(safeCsvText('Northbridge, "Holdings"')).toBe('"Northbridge, ""Holdings"""');
    expect(safeCsvText("line1\nline2")).toBe('"line1\nline2"');
    expect(safeCsvText("=A1,B1")).toBe('"\'=A1,B1"');
    expect(safeCsvText("Acme;=1+1")).toBe('"Acme;=1+1"');
    expect(safeCsvText("=A;B")).toBe('"\'=A;B"');
    expect(safeCsvText("A\tB")).toBe('"A\tB"');
    expect(safeCsvText("Revenue")).toBe("Revenue");
  });
});

describe("buildModelCsv", () => {
  it("exports the exact scrubbed decimal beyond six places and binary precision", () => {
    const { meta, kpis } = makePayload();
    const model = sampleModel();
    const revenue = model.sections[0]?.rows[0];
    if (revenue === undefined) throw new Error("Missing fixture revenue row");
    revenue.cells = {
      ...revenue.cells,
      B1: {
        value: "1100.1234567890123456789012345678901234",
        display: "1,100.1",
        traceId: null,
        reason: null,
      },
    };
    const assumptions = {
      ...DEFAULT_MODEL_ASSUMPTIONS,
      base: setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "revenueGrowthPp", 1, 1),
    };
    const evaluated = evaluateModel(model, kpis, assumptions, {});
    const csv = buildModelCsv({
      meta,
      model,
      evaluated,
      assumptions,
      periods: model.periods,
      scenarioLabel: "Base",
      manualOverrides: {},
    });
    expect(csv).toContain("Revenue,1000,1050,1110.6234567890123456789012345678901234,980");
  });

  it("writes clean headers, excludes As reported, normalizes -0, keeps negative numbers plain, and preserves unparsed display", () => {
    const basePayload = makePayload();
    const model = sampleModel();
    const evaluated = evaluateModel(model, basePayload.kpis, DEFAULT_MODEL_ASSUMPTIONS, {});
    // Explicitly test -0 cell value normalization even if evaluateModel cleaned it.
    const tweakedEval: EvaluatedModel = {
      ...evaluated,
      cells: {
        ...evaluated.cells,
        "Income statement|Adj. EBITDA:FY25": {
          value: -0,
          exactText: "0",
          display: "0.0",
          isOverridden: false,
          isScrubbed: false,
          traceId: null,
          reason: null,
        },
      },
    };

    const csv = buildModelCsv({
      meta: { ...basePayload.meta, issuer: "=Evil Corp", asOf: "2026-12-01" },
      model,
      evaluated: tweakedEval,
      periods: model.periods,
      scenarioLabel: "Base + Downside",
      assumptions: DEFAULT_MODEL_ASSUMPTIONS,
      manualOverrides: {},
    });

    const lines = csv.split("\r\n");
    expect(csv).toContain("\r\n");
    expect(csv).not.toMatch(/[^\r]\n/);
    expect(lines[0]).toBe("Issuer,'=Evil Corp");
    expect(lines[1]).toBe("As of,2026-12-01");
    expect(lines[2]).toBe("Unit,USD millions");
    expect(lines[3]).toBe("Scenario view,Base + Downside");
    expect(lines[4]).toBe("");
    expect(lines[5]).toBe(",Historic,LTM,Base case,Downside case");
    expect(lines[6]).toBe("Line item,FY25,LTM,FY26E,FY26D");
    expect(csv).toContain("Adj. EBITDA,0,-42.5,220,180");
    expect(csv).toContain("CFO,212.0m,,105,70");
    expect(csv).not.toContain("As reported");
    expect(csv).not.toContain("Raw line");
    expect(csv).not.toMatch(/,-0(?:,|\r?\n|$)/);
    expect(csv).not.toContain("Active assumptions");
    expect(csv).not.toContain("Manual overrides");
    expect(csv).not.toMatch(/CP-\w+|20261201-101500-01/);

    const semiCsv = buildModelCsv({
      meta: { ...basePayload.meta, issuer: "Acme;=1+1", asOf: "2026-12-01" },
      model,
      evaluated: tweakedEval,
      periods: model.periods,
      scenarioLabel: "Base + Downside",
      assumptions: DEFAULT_MODEL_ASSUMPTIONS,
      manualOverrides: {},
    });
    expect(semiCsv.split("\r\n")[0]).toBe('Issuer,"Acme;=1+1"');
  });

  it("includes active assumptions and manual overrides appendices when present", () => {
    const basePayload = makePayload();
    const model = sampleModel();
    const base = setYearDriverDelta(
      setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "revenueGrowthPp", 2.5, 1),
      "ebitdaMarginPp",
      0,
      -1.5,
      1,
    );
    const assumptions = {
      base: { ...base, cashSweep: true },
      downside: DEFAULT_CASE_ASSUMPTIONS,
    };
    const manualOverrides = { "Income statement|Revenue:B1": 1250 };
    const evaluated = evaluateModel(model, basePayload.kpis, assumptions, manualOverrides);

    const csv = buildModelCsv({
      meta: basePayload.meta,
      model,
      evaluated,
      periods: model.periods,
      scenarioLabel: "Base + Downside",
      assumptions,
      manualOverrides,
    });

    expect(csv).toContain("Active assumptions");
    expect(csv).toContain("Base,Revenue growth,All years,2.5");
    expect(csv).toContain("Base,Adj. EBITDA margin,FY26E,-1.5");
    expect(csv).toContain("Base,Automatic cash sweep,On");
    expect(csv).toContain("Manual overrides");
    expect(csv).toContain("Revenue,FY26E,1250");
  });

  it("L1 + I-1: preserves 38-digit exactText verbatim, normalizes -0.00, keeps tiny negatives, and splits periodId containing colons", () => {
    const basePayload = makePayload();
    const model = sampleModel();
    const colonPeriod = period("FY:26", "historic", "FY:26");
    model.periods = [...model.periods, colonPeriod];
    const precise = "123456789012345678901234567890.12345678";
    const tinyNeg = "-0.000000000000000000000000000000000001";
    const revRow = model.sections[0]?.rows[0];
    const ebitdaRow = model.sections[0]?.rows[1];
    if (revRow !== undefined) {
      revRow.cells = {
        ...revRow.cells,
        FY25: { value: precise, display: "1.2e+29", traceId: null, reason: null },
        LTM: { value: "-0.00", display: "0.0", traceId: null, reason: null },
        "FY:26": { value: "500", display: "500.0", traceId: null, reason: null },
      };
    }
    if (ebitdaRow !== undefined) {
      ebitdaRow.cells = {
        ...ebitdaRow.cells,
        FY25: { value: tinyNeg, display: "0.0", traceId: null, reason: null },
        "FY:26": { value: "100", display: "100.0", traceId: null, reason: null },
      };
    }
    const manualOverrides = { "Income statement|Revenue:FY:26": 777 };
    const evaluated = evaluateModel(
      model,
      basePayload.kpis,
      DEFAULT_MODEL_ASSUMPTIONS,
      manualOverrides,
    );

    const csv = buildModelCsv({
      meta: basePayload.meta,
      model,
      evaluated,
      periods: model.periods,
      scenarioLabel: "Base + Downside",
      assumptions: DEFAULT_MODEL_ASSUMPTIONS,
      manualOverrides,
    });

    expect(csv).toContain(`Revenue,${precise},0,`);
    expect(csv).toContain(`Adj. EBITDA,${tinyNeg},-42.5,`);
    expect(csv).toContain("Revenue,FY:26,777");
  });
});

function readBlobBytes(blob: Blob): Promise<Uint8Array> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      resolve(new Uint8Array(reader.result as ArrayBuffer));
    };
    reader.onerror = () => {
      reject(reader.error ?? new Error("FileReader failed"));
    };
    reader.readAsArrayBuffer(blob);
  });
}

describe("downloadModelCsv", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  function capture() {
    const blobs: Blob[] = [];
    const clicked: { download: string; href: string }[] = [];
    const revoke = vi.fn();
    vi.stubGlobal(
      "URL",
      Object.assign(class extends URL {}, {
        createObjectURL: (blob: Blob) => {
          blobs.push(blob);
          return "blob:csv-test";
        },
        revokeObjectURL: revoke,
      }),
    );
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicked.push({ download: this.download, href: this.href });
    });
    return { blobs, clicked, revoke };
  }

  it("downloads sanitized CSV filename with UTF-8 BOM, valid ISO date, and revokes URL in finally", async () => {
    const { blobs, clicked, revoke } = capture();
    const payload = makePayload();
    const model = sampleModel();
    const evaluated = evaluateModel(model, payload.kpis, DEFAULT_MODEL_ASSUMPTIONS, {});
    const input = {
      meta: { ...payload.meta, issuerSlug: "Northbridge Holdings!", asOf: "2026-12-01" },
      model,
      evaluated,
      periods: model.periods,
      scenarioLabel: "Base + Downside",
      assumptions: DEFAULT_MODEL_ASSUMPTIONS,
      manualOverrides: {},
    };
    const rawCsv = buildModelCsv(input);
    expect(rawCsv.startsWith("\uFEFF")).toBe(false);

    const name = downloadModelCsv(input);

    expect(name).toBe("northbridge-holdings-model-2026-12-01.csv");
    expect(clicked).toEqual([{ download: name, href: "blob:csv-test" }]);
    expect(blobs[0]?.type).toBe("text/csv;charset=utf-8");
    const bytes = await readBlobBytes(blobs[0] as Blob);
    expect(Array.from(bytes.slice(0, 3))).toEqual([0xef, 0xbb, 0xbf]);
    expect(new TextDecoder().decode(bytes.slice(3))).toBe(rawCsv);
    expect(revoke).toHaveBeenCalledWith("blob:csv-test");
    expect(document.querySelector("a[download]")).toBeNull();
  });

  it("uses snapshot fallback for invalid asOf and cleans up URL if click throws", () => {
    const { revoke } = capture();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {
      throw new Error("blocked");
    });
    const payload = makePayload();
    const model = sampleModel();
    const evaluated = evaluateModel(model, payload.kpis, DEFAULT_MODEL_ASSUMPTIONS, {});

    expect(() =>
      downloadModelCsv({
        meta: { ...payload.meta, issuerSlug: "acme", asOf: "01/12/2026" },
        model,
        evaluated,
        periods: model.periods,
        scenarioLabel: "Base only",
        assumptions: DEFAULT_MODEL_ASSUMPTIONS,
        manualOverrides: {},
      }),
    ).toThrow("blocked");
    expect(revoke).toHaveBeenCalledWith("blob:csv-test");
    expect(document.querySelector("a[download]")).toBeNull();

    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const fallbackName = downloadModelCsv({
      meta: { ...payload.meta, issuerSlug: "acme", asOf: "2026-02-30" },
      model,
      evaluated,
      periods: model.periods,
      scenarioLabel: "Base only",
      assumptions: DEFAULT_MODEL_ASSUMPTIONS,
      manualOverrides: {},
    });
    expect(fallbackName).toBe("acme-model-snapshot.csv");
  });
});
