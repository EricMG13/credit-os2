import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makePayload } from "./components/payload.fixture";
import { DEFAULT_CASE_ASSUMPTIONS, setAllDriverDelta } from "./engines/modelEngine";
import { SCENARIO_PRESETS, applyPresetToCase } from "./engines/scenarioEngine";

const DATA = JSON.stringify(makePayload());

async function boot(data: string, analyst: string): Promise<void> {
  document.body.innerHTML =
    '<div id="root"></div>' +
    `<script id="credit-snapshot-data" type="application/json">${data}</script>` +
    `<script id="credit-snapshot-analyst" type="application/json">${analyst}</script>`;
  vi.resetModules();
  await act(async () => {
    await import("./main");
  });
}

describe("standalone boot", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  it("draws the report from the run data with no analyst state", async () => {
    await boot(DATA, "{}");
    expect(document.querySelector("h1")?.textContent).toBe("Northbridge Energy");
    expect(document.querySelector("textarea")?.value).toBe("");
  });

  it("opens with the saved analyst edits", async () => {
    await boot(
      DATA,
      '{"schema":"credit-snapshot-analyst/1","initialMode":"reader","thesis":"Kept view"}',
    );
    expect(document.body.textContent).toContain("Kept view");
    expect(document.querySelector("textarea")).toBeNull();
  });

  it("says so when run data of the right schema cannot be drawn", async () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
    await boot('{"schema":"credit-snapshot-html/1","meta":{"issuer":"Northbridge Energy"}}', "{}");
    expect(document.querySelector('[role="alert"] h1')?.textContent).toBe(
      "This report could not be opened",
    );
    expect(logged).toHaveBeenCalledWith("Credit Snapshot could not be read", expect.any(Error));
  });

  it.each([
    ["malformed run data", "{", "{}"],
    ["run data of another schema", '{"schema":"other"}', "{}"],
    ["malformed analyst state", DATA, "{"],
    ["an analyst state that is a list", DATA, "[]"],
    ["an analyst state of another schema", DATA, '{"schema":"other"}'],
    ["invalid initialMode", DATA, '{"schema":"credit-snapshot-analyst/1","initialMode":"admin"}'],
    ["non-string thesis", DATA, '{"schema":"credit-snapshot-analyst/1","thesis":123}'],
    ["non-string analystName", DATA, '{"schema":"credit-snapshot-analyst/1","analystName":null}'],
    ["non-string reviewDate", DATA, '{"schema":"credit-snapshot-analyst/1","reviewDate":[]}'],
    ["array portfolios", DATA, '{"schema":"credit-snapshot-analyst/1","portfolios":[]}'],
    ["array inputs", DATA, '{"schema":"credit-snapshot-analyst/1","inputs":[]}'],
    ["non-string input slot", DATA, '{"schema":"credit-snapshot-analyst/1","inputs":{"x":1}}'],
    ["array manualOverrides", DATA, '{"schema":"credit-snapshot-analyst/1","manualOverrides":[]}'],
    [
      "non-numeric manualOverride",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","manualOverrides":{"r:p":"bad"}}',
    ],
    ["string evMultiple", DATA, '{"schema":"credit-snapshot-analyst/1","evMultiple":"8"}'],
    ["string equityValue", DATA, '{"schema":"credit-snapshot-analyst/1","equityValue":"600"}'],
    ["array assumptions", DATA, '{"schema":"credit-snapshot-analyst/1","assumptions":[]}'],
    [
      "assumptions missing downside",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":' +
        '{"base":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions non-boolean cashSweep",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},' +
        '"cashSweep":"yes"},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions non-array delta",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":' +
        '{"revenueGrowthPp":2},"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions non-numeric delta item",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":' +
        '{"revenueGrowthPp":["2"]},"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions unknown driver in deltas",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{"bogus":[1]},' +
        '"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions array allDeltas",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},"allDeltas":[],' +
        '"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions unknown driver in allDeltas",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},' +
        '"allDeltas":{"bogus":1},"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions __proto__ key in allDeltas",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},' +
        '"allDeltas":{"__proto__":1},"cashSweep":false},' +
        '"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions non-numeric allDeltas entry",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},"allDeltas":' +
        '{"revenueGrowthPp":"2"},"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions unknown driver in yearOverrides",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},' +
        '"yearOverrides":{"bogus":{"0":1}},"cashSweep":false},' +
        '"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions leading-zero yearOverrides key",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":' +
        '{"revenueGrowthPp":[0,2]},"yearOverrides":{"revenueGrowthPp":{"01":2}},' +
        '"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions out-of-range yearOverrides key 1000",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},' +
        '"yearOverrides":{"revenueGrowthPp":{"1000":2}},"cashSweep":false},' +
        '"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions negative yearOverrides key",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},' +
        '"yearOverrides":{"revenueGrowthPp":{"-1":2}},"cashSweep":false},' +
        '"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions non-numeric yearOverrides entry",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":' +
        '{"revenueGrowthPp":[1]},"yearOverrides":{"revenueGrowthPp":{"0":"1"}},' +
        '"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions deltas contradicts allDeltas",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":' +
        '{"revenueGrowthPp":[2.5,1,2.5]},"allDeltas":{"revenueGrowthPp":2.5},' +
        '"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions missing deltas entry when allDeltas is non-zero",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},' +
        '"allDeltas":{"revenueGrowthPp":2.5},"cashSweep":false},' +
        '"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions deltas contradicts yearOverrides",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":' +
        '{"revenueGrowthPp":[2.5,2.5,2.5]},"allDeltas":{"revenueGrowthPp":2.5},' +
        '"yearOverrides":{"revenueGrowthPp":{"1":4}},"cashSweep":false},' +
        '"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions yearOverrides index beyond deltas length",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":' +
        '{"revenueGrowthPp":[0,0]},"yearOverrides":{"revenueGrowthPp":{"2":4}},' +
        '"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    ["non-array checkpoints", DATA, '{"schema":"credit-snapshot-analyst/1","checkpoints":{}}'],
    [
      "oversized checkpoints list (> 10)",
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        checkpoints: Array.from({ length: 11 }, (_, i) => ({
          id: `cp-${String(i)}`,
          name: `Checkpoint ${String(i)}`,
          at: "2026-12-15T12:00:00Z",
          assumptions: {
            base: { deltas: {}, cashSweep: false },
            downside: { deltas: {}, cashSweep: false },
          },
          manualOverrides: {},
        })),
      }),
    ],
    [
      "duplicate checkpoint ids",
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        checkpoints: [
          {
            id: "dup-1",
            name: "First",
            at: "2026-12-15T12:00:00Z",
            assumptions: {
              base: { deltas: {}, cashSweep: false },
              downside: { deltas: {}, cashSweep: false },
            },
            manualOverrides: {},
          },
          {
            id: "dup-1",
            name: "Second",
            at: "2026-12-15T12:01:00Z",
            assumptions: {
              base: { deltas: {}, cashSweep: false },
              downside: { deltas: {}, cashSweep: false },
            },
            manualOverrides: {},
          },
        ],
      }),
    ],
    [
      "invalid portfolio view literal",
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        portfolios: { clo: { view: "Hold", confirmed: true } },
      }),
    ],
    [
      "non-object checkpoint entry",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","checkpoints":["bad"]}',
    ],
    [
      "blank checkpoint id",
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        checkpoints: [
          {
            id: "   ",
            name: "Base case",
            at: "2026-12-15T12:00:00Z",
            assumptions: {
              base: { deltas: {}, cashSweep: false },
              downside: { deltas: {}, cashSweep: false },
            },
            manualOverrides: {},
          },
        ],
      }),
    ],
    [
      "blank checkpoint name",
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        checkpoints: [
          {
            id: "cp-1",
            name: "   ",
            at: "2026-12-15T12:00:00Z",
            assumptions: {
              base: { deltas: {}, cashSweep: false },
              downside: { deltas: {}, cashSweep: false },
            },
            manualOverrides: {},
          },
        ],
      }),
    ],
    [
      "oversized checkpoint name (> 120 chars)",
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        checkpoints: [
          {
            id: "cp-1",
            name: "x".repeat(121),
            at: "2026-12-15T12:00:00Z",
            assumptions: {
              base: { deltas: {}, cashSweep: false },
              downside: { deltas: {}, cashSweep: false },
            },
            manualOverrides: {},
          },
        ],
      }),
    ],
    [
      "non-string checkpoint timestamp",
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        checkpoints: [
          {
            id: "cp-1",
            name: "Valid",
            at: 123,
            assumptions: {
              base: { deltas: {}, cashSweep: false },
              downside: { deltas: {}, cashSweep: false },
            },
            manualOverrides: {},
          },
        ],
      }),
    ],
    [
      "malformed checkpoint assumptions",
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        checkpoints: [
          {
            id: "cp-1",
            name: "Valid",
            at: "2026-12-15T12:00:00Z",
            assumptions: { base: { deltas: {}, cashSweep: false } },
            manualOverrides: {},
          },
        ],
      }),
    ],
    [
      "malformed checkpoint manualOverrides",
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        checkpoints: [
          {
            id: "cp-1",
            name: "Valid",
            at: "2026-12-15T12:00:00Z",
            assumptions: {
              base: { deltas: {}, cashSweep: false },
              downside: { deltas: {}, cashSweep: false },
            },
            manualOverrides: { "r:p": "bad" },
          },
        ],
      }),
    ],
    ...(["__proto__", "constructor", "prototype"] as const).flatMap(
      (k): [string, string, string][] => {
        const s = '{"deltas":{},"cashSweep":false}';
        const a = `{"base":${s},"downside":${s}}`;
        const cp = `{"id":"cp-1","name":"Valid","at":"2026-12-15T12:00:00Z","assumptions":${a}`;
        const w = (body: string) => `{"schema":"credit-snapshot-analyst/1",${body}}`;
        const b = (base: string) => w(`"assumptions":{"base":${base},"downside":${s}}`);
        const y = `{"revenueGrowthPp":{"${k}":1}}`;
        const cases: readonly (readonly [string, string])[] = [
          ["inputs", w(`"inputs":{"${k}":"x"}`)],
          ["portfolios", w(`"portfolios":{"${k}":{"confirmed":true}}`)],
          ["manualOverrides", w(`"manualOverrides":{"${k}":1}`)],
          ["assumptions", w(`"assumptions":{"base":${s},"downside":${s},"${k}":1}`)],
          ["assumptions.base", b(`{"deltas":{},"cashSweep":false,"${k}":1}`)],
          [
            "assumptions.downside",
            w(`"assumptions":{"base":${s},"downside":{"deltas":{},"cashSweep":false,"${k}":1}}`),
          ],
          ["assumptions.base.deltas", b(`{"deltas":{"${k}":[1]},"cashSweep":false}`)],
          [
            "assumptions.base.allDeltas",
            b(`{"deltas":{},"allDeltas":{"${k}":1},"cashSweep":false}`),
          ],
          [
            "assumptions.base.yearOverrides",
            b(`{"deltas":{},"yearOverrides":{"${k}":{"0":1}},"cashSweep":false}`),
          ],
          [
            "assumptions.base.yearOverrides.revenueGrowthPp",
            b(`{"deltas":{},"yearOverrides":${y},"cashSweep":false}`),
          ],
          ["checkpoint entry", w(`"checkpoints":[${cp},"manualOverrides":{},"${k}":1}]`)],
          ["checkpoint manualOverrides", w(`"checkpoints":[${cp},"manualOverrides":{"${k}":1}}]`)],
        ];
        return cases.map(([slot, json]) => [`${k} key in ${slot}`, DATA, json]);
      },
    ),
  ])("says the report could not be opened for %s", async (_, data, analyst) => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
    await boot(data, analyst);
    expect(document.querySelector('[role="alert"] h1')?.textContent).toBe(
      "This report could not be opened",
    );
    expect(logged).toHaveBeenCalledWith("Credit Snapshot could not be read", expect.any(Error));
  });

  it("accepts consistent allDeltas, yearOverrides, and valid checkpoints on boot", async () => {
    await boot(
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        initialMode: "reader",
        thesis: "Checked round-trip",
        assumptions: {
          base: {
            deltas: { revenueGrowthPp: [0, 4, 2.5] },
            allDeltas: { revenueGrowthPp: 2.5 },
            yearOverrides: { revenueGrowthPp: { 0: 0, 1: 4 } },
            cashSweep: true,
          },
          downside: { deltas: {}, cashSweep: false },
        },
        checkpoints: [
          {
            id: "cp-1",
            name: "a".repeat(120),
            at: "2026-12-15T12:00:00Z",
            assumptions: {
              base: {
                deltas: { ebitdaMarginPp: [-1, -1] },
                allDeltas: { ebitdaMarginPp: -1 },
                cashSweep: false,
              },
              downside: { deltas: {}, cashSweep: false },
            },
            manualOverrides: { "Income statement|Revenue:ltm": 1200 },
          },
        ],
      }),
    );
    expect(document.querySelector('[role="alert"]')).toBeNull();
    expect(document.body.textContent).toContain("Checked round-trip");
  });

  const makeForecastData = (baseCount: number, downsideCount: number): string => {
    const payload = makePayload();
    const mkYear = (id: string) => ({
      period_id: id,
      revenue: "100",
      ebitda: "20",
      interest: "5",
      tax_wc: "3",
      working_capital: null,
      cfo: "12",
      capex: "4",
      fcf: "8",
      closing_debt: "100",
      closing_cash: "20",
      undrawn: "10",
      liquidity: "30",
      net_debt: "80",
      drivers: { working_capital_pct_revenue: "0.00" },
    });
    payload.model.forecastEngine = {
      ...payload.model.forecastEngine,
      base_years: Array.from({ length: baseCount }, (_, i) => mkYear(`B${String(i + 1)}`)),
      downside_years: Array.from({ length: downsideCount }, (_, i) => mkYear(`D${String(i + 1)}`)),
    };
    return JSON.stringify(payload);
  };

  const DATA_3Y = makeForecastData(3, 2);

  it("reopens fixed Capex with the applied Capex surge available to clear", async () => {
    const preset = SCENARIO_PRESETS.find((scenario) => scenario.id === "capex-surge");
    if (preset === undefined) throw new Error("Capex surge is missing");
    const absolute = { ...DEFAULT_CASE_ASSUMPTIONS, capexMode: "absolute" as const };
    const fixed = setAllDriverDelta(absolute, "capexAmount", 10, 3);
    const adjusted = setAllDriverDelta(fixed, "workingCapitalPct", 1, 3);
    const base = applyPresetToCase(adjusted, preset.deltas, 3);
    const previousUrl = window.location.href;
    window.history.replaceState(null, "", "#model");
    try {
      const assumptions = { base, downside: DEFAULT_CASE_ASSUMPTIONS };
      await boot(DATA_3Y, JSON.stringify({ schema: "credit-snapshot-analyst/1", assumptions }));
      expect(document.querySelector("h1")?.textContent).toBe("Northbridge Energy");
      const clear = document.querySelector('button[aria-label="Clear all — Capex % revenue"]');
      expect(clear).not.toBeNull();
      const workingCapital = document.querySelector<HTMLInputElement>(
        'input[aria-label="Working capital — B1"]',
      );
      expect(workingCapital?.disabled).toBe(true);
    } finally {
      window.history.replaceState(null, "", previousUrl);
    }
  });

  it("rejects a nonzero fixed Capex amount in percent mode", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const fixed = setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "capexAmount", 10, 3);
    const base = { ...fixed, capexMode: "percent" };
    const assumptions = { base, downside: DEFAULT_CASE_ASSUMPTIONS };
    await boot(DATA_3Y, JSON.stringify({ schema: "credit-snapshot-analyst/1", assumptions }));
    const alert = document.querySelector('[role="alert"] p');
    expect(alert?.textContent).toContain("inconsistent assumptions.base.capexMode");
  });

  it.each([
    [
      "empty base deltas array when allDeltas is non-zero on a 3-year model",
      {
        schema: "credit-snapshot-analyst/1",
        assumptions: {
          base: {
            deltas: { revenueGrowthPp: [] },
            allDeltas: { revenueGrowthPp: 5 },
            cashSweep: false,
          },
          downside: { deltas: {}, cashSweep: false },
        },
      },
    ],
    [
      "short base deltas array [5] when allDeltas is 5 on a 3-year model",
      {
        schema: "credit-snapshot-analyst/1",
        assumptions: {
          base: {
            deltas: { revenueGrowthPp: [5] },
            allDeltas: { revenueGrowthPp: 5 },
            cashSweep: false,
          },
          downside: { deltas: {}, cashSweep: false },
        },
      },
    ],
    [
      "short base deltas array when yearOverrides has a non-zero pin on a 3-year model",
      {
        schema: "credit-snapshot-analyst/1",
        assumptions: {
          base: {
            deltas: { revenueGrowthPp: [0, 4] },
            yearOverrides: { revenueGrowthPp: { 1: 4 } },
            cashSweep: false,
          },
          downside: { deltas: {}, cashSweep: false },
        },
      },
    ],
    [
      "short downside deltas array on a 2-year downside model",
      {
        schema: "credit-snapshot-analyst/1",
        assumptions: {
          base: { deltas: {}, cashSweep: false },
          downside: {
            deltas: { interestRateBps: [100] },
            allDeltas: { interestRateBps: 100 },
            cashSweep: false,
          },
        },
      },
    ],
    [
      "checkpoint with short base deltas array on a 3-year model",
      {
        schema: "credit-snapshot-analyst/1",
        assumptions: {
          base: { deltas: {}, cashSweep: false },
          downside: { deltas: {}, cashSweep: false },
        },
        checkpoints: [
          {
            id: "cp-short",
            name: "Crafted checkpoint",
            at: "2026-12-15T12:00:00Z",
            assumptions: {
              base: {
                deltas: { ebitdaMarginPp: [-1] },
                allDeltas: { ebitdaMarginPp: -1 },
                cashSweep: false,
              },
              downside: { deltas: {}, cashSweep: false },
            },
            manualOverrides: {},
          },
        ],
      },
    ],
    [
      "out-of-range zero-valued yearOverrides pin when deltas is undefined",
      {
        schema: "credit-snapshot-analyst/1",
        assumptions: {
          base: {
            deltas: {},
            yearOverrides: { revenueGrowthPp: { 5: 0 } },
            cashSweep: false,
          },
          downside: { deltas: {}, cashSweep: false },
        },
      },
    ],
    [
      "all-zero deltas array whose length mismatches yearCount",
      {
        schema: "credit-snapshot-analyst/1",
        assumptions: {
          base: {
            deltas: { revenueGrowthPp: [0, 0] },
            yearOverrides: { revenueGrowthPp: { 0: 0 } },
            cashSweep: false,
          },
          downside: { deltas: {}, cashSweep: false },
        },
      },
    ],
    [
      "all-zero deltas array without allDeltas/yearOverrides whose length mismatches yearCount",
      {
        schema: "credit-snapshot-analyst/1",
        assumptions: {
          base: {
            deltas: { revenueGrowthPp: [0, 0] },
            cashSweep: false,
          },
          downside: { deltas: {}, cashSweep: false },
        },
      },
    ],
  ])("rejects %s", async (_, analystState) => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
    await boot(DATA_3Y, JSON.stringify(analystState));
    expect(document.querySelector('[role="alert"] h1')?.textContent).toBe(
      "This report could not be opened",
    );
    expect(logged).toHaveBeenCalledWith("Credit Snapshot could not be read", expect.any(Error));
  });

  it("accepts matching year counts across assumptions and checkpoints (3Y/2Y)", async () => {
    await boot(
      DATA_3Y,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        initialMode: "reader",
        thesis: "Exact lengths",
        assumptions: {
          base: {
            deltas: { revenueGrowthPp: [0, 4, 2.5] },
            allDeltas: { revenueGrowthPp: 2.5 },
            yearOverrides: { revenueGrowthPp: { 0: 0, 1: 4 } },
            cashSweep: false,
          },
          downside: {
            deltas: { interestRateBps: [100, 100] },
            allDeltas: { interestRateBps: 100 },
            cashSweep: false,
          },
        },
        checkpoints: [
          {
            id: "cp-ok",
            name: "Exact checkpoint",
            at: "2026-12-15T12:00:00Z",
            assumptions: {
              base: {
                deltas: { ebitdaMarginPp: [-1, -1, -1] },
                allDeltas: { ebitdaMarginPp: -1 },
                cashSweep: false,
              },
              downside: { deltas: {}, cashSweep: false },
            },
            manualOverrides: {},
          },
        ],
        portfolios: {
          clo: { view: "Pass", confirmed: true },
          hy: { view: null, confirmed: false },
        },
      }),
    );
    expect(document.querySelector('[role="alert"]')).toBeNull();
    expect(document.body.textContent).toContain("Exact lengths");
  });

  it("accepts up to 10 unique checkpoints on boot", async () => {
    await boot(
      DATA,
      JSON.stringify({
        schema: "credit-snapshot-analyst/1",
        initialMode: "reader",
        thesis: "Ten checkpoints",
        checkpoints: Array.from({ length: 10 }, (_, i) => ({
          id: `cp-${String(i)}`,
          name: `Checkpoint ${String(i)}`,
          at: "2026-12-15T12:00:00Z",
          assumptions: {
            base: { deltas: {}, cashSweep: false },
            downside: { deltas: {}, cashSweep: false },
          },
          manualOverrides: {},
        })),
      }),
    );
    expect(document.querySelector('[role="alert"]')).toBeNull();
    expect(document.body.textContent).toContain("Ten checkpoints");
  });
});
