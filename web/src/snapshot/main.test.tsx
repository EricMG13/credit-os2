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
  ])("says the report could not be opened for %s", async (_, data, analyst) => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
    await boot(data, analyst);
    expect(document.querySelector('[role="alert"] h1')?.textContent).toBe(
      "This report could not be opened",
    );
    expect(logged).toHaveBeenCalledWith("Credit Snapshot could not be read", expect.any(Error));
  });
});
