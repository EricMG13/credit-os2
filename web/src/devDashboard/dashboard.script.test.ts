// The development dashboard's page script (tools/dev_dashboard/dashboard.js), run in jsdom against
// the markup tools/dev_dashboard.py writes. Rows U21-18 of the Unslop repair audit.
import { readFileSync } from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const SOURCE = readFileSync(
  path.join(import.meta.dirname, "../../../tools/dev_dashboard/dashboard.js"),
  "utf8",
);

const PAGE = `
<span id="refresh-status">Updates every 10 seconds</span>
<dd id="run-state">Active · Revision 1</dd>
<a id="progress-link" href="#progress-title">Run progress</a>
<div id="run-progress" data-refresh="/local/?run=run-1"><p>Worker one</p></div>
<button type="button" data-prompt="Draft change">Draft change request</button>
<textarea id="reply">For run run-1, decision D-01, explain the choice and evidence.</textarea>
<button id="copy" type="button">Copy prompt</button>
<span role="status" id="copy-status"></span>`;

const POLLED = `<dd id="run-state">Active · Revision 2</dd>
<a id="progress-link" href="#progress-title">Run progress</a>
<div id="run-progress"><p>Worker two</p></div>`;

const text = (selector: string) => document.querySelector(selector)?.textContent ?? "";

function start() {
  document.body.innerHTML = PAGE;
  // A function wrapper keeps the script's top-level `const`s from clashing across runs of the page.
  vm.runInThisContext(`(function () {\n${SOURCE}\n})();`);
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-17T10:00:00Z"));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

describe("U21-18 the copy confirmation belongs to the current draft", () => {
  it("U21-18 clears `Prompt copied` when the draft is edited and copies the edited text next", async () => {
    const written: string[] = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: {
        writeText: (value: string) => {
          written.push(value);
          return Promise.resolve();
        },
      },
    });
    start();
    const reply = document.querySelector<HTMLTextAreaElement>("#reply");
    const copy = document.querySelector<HTMLButtonElement>("#copy");
    if (reply === null || copy === null) throw new Error("the page has its prompt and Copy");

    copy.click();
    await vi.advanceTimersByTimeAsync(0);
    expect(text("#copy-status")).toBe("Prompt copied");

    reply.value = `${reply.value} Please also list the affected work.`;
    reply.dispatchEvent(new Event("input", { bubbles: true }));
    expect(text("#copy-status")).not.toContain("copied");

    copy.click();
    await vi.advanceTimersByTimeAsync(0);
    expect(written).toEqual([
      "For run run-1, decision D-01, explain the choice and evidence.",
      "For run run-1, decision D-01, explain the choice and evidence. Please also list the affected work.",
    ]);
  });
});

describe("U21-18 a failed progress poll keeps what the last good one showed", () => {
  it("U21-18 names the last successful time in UTC and the reason after a failed poll", async () => {
    const replies = [
      { ok: true, status: 200, text: () => Promise.resolve(POLLED) },
      { ok: false, status: 503, text: () => Promise.resolve("") },
    ];
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(replies.shift())),
    );
    start();

    await vi.advanceTimersByTimeAsync(10000);
    expect(text("#run-state")).toContain("Revision 2");

    await vi.advanceTimersByTimeAsync(10000);
    const status = text("#refresh-status");
    expect(text("#run-progress")).toBe("Worker two");
    expect(status).toContain("10:00");
    expect(status).toContain("UTC");
    expect(status).toMatch(/unavailable|503/iu);
  });
});
