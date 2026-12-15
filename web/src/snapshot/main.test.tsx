import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makePayload } from "./components/payload.fixture";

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
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions non-boolean cashSweep",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{},"cashSweep":"yes"},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions non-array delta",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{"revenueGrowthPp":2},"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
    [
      "assumptions non-numeric delta item",
      DATA,
      '{"schema":"credit-snapshot-analyst/1","assumptions":{"base":{"deltas":{"revenueGrowthPp":["2"]},"cashSweep":false},"downside":{"deltas":{},"cashSweep":false}}}',
    ],
  ])("says the report could not be opened for %s", async (_, data, analyst) => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
    await boot(data, analyst);
    expect(document.querySelector('[role="alert"] h1')?.textContent).toBe(
      "This report could not be opened",
    );
    expect(logged).toHaveBeenCalledWith("Credit Snapshot could not be read", expect.any(Error));
  });
});
