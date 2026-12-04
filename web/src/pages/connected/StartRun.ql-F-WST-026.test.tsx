/**
 * D-WST-002 (T-WST-026-S06). The submit replies are the service's own refusals made before the
 * request body is read: auth_gate.check ("sign in first", 401) and `_require_run_preparer`
 * (PREPARATION_DENIAL, 403). The rest is a synthetic service as start/StartRun.finalAudit.test.tsx
 * serves it.
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { webcrypto } from "node:crypto";
import { StartRun } from "./StartRun";

Element.prototype.scrollIntoView = vi.fn();

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const summary = {
  documents: [{ source: "annual.txt", kind: "annual_report" }],
  ignored: [],
  error: "",
  digest: "approved",
  cap: "30",
  modules: ["CP-0"],
  items: [],
  omitted: [],
  changes: "first run",
  model: "gpt",
  effort: "balanced",
};

async function submitAnswered(status: number, error: string) {
  vi.stubGlobal("crypto", webcrypto);
  const replies: Record<string, unknown> = {
    "/connected/context": {
      run: { as_of: "", pathway: "credit_snapshot", case_kind: "synthetic" },
      identity: { issuer_name: "", issuer_id: "" },
      submission_caps_usd: { credit_snapshot: "30" },
    },
    "/api/submissions": { id: "draft" },
    "/api/submissions/draft/files?name=annual.txt": { name: "annual.txt" },
    "/api/submissions/draft/reading": { documents: summary.documents, ignored: [], error: "" },
    "/api/submissions/draft/summary": summary,
  };
  const fetch = vi.fn((...[path]: [string, RequestInit?]) => {
    if (path.startsWith("/api/issuers/"))
      return Promise.resolve(Response.json({ latest_run: "", runs: 0, latest_as_of: "" }));
    if (path.startsWith("/api/reference-portfolios"))
      return Promise.resolve(Response.json({ portfolios: [] }));
    if (path === "/api/submissions/draft/submit")
      return Promise.resolve(Response.json({ error }, { status }));
    if (!Object.hasOwn(replies, path)) throw new Error(`Unexpected request ${path}`);
    return Promise.resolve(Response.json(replies[path]));
  });
  vi.stubGlobal("fetch", fetch);
  render(<StartRun mode="synthetic" navigate={vi.fn()} />);
  fireEvent.change(await screen.findByLabelText("Issuer name"), {
    target: { value: "Northbridge" },
  });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });
  fireEvent.change(screen.getByLabelText("Documents"), {
    target: { files: [new File(["filing"], "annual.txt")] },
  });
  fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
  await screen.findByRole("heading", { name: "Purpose" });
  fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
  fireEvent.click(screen.getByRole("button", { name: "Review run" }));
  fireEvent.click(await screen.findByRole("checkbox", { name: /^Approve:/ }));
  fireEvent.click(screen.getByRole("button", { name: "Submit run" }));
  fireEvent.click(await screen.findByRole("button", { name: "Start no-cost test" }));
  await waitFor(() => {
    expect(fetch.mock.calls.map(([path]) => path)).toContain("/api/submissions/draft/submit");
  });
  await screen.findByRole("alert");
}

describe("F-WST-026 submit", () => {
  it.each([
    [401, "sign in first"],
    [403, "only an Analyst or Admin can prepare or submit a run"],
  ])("a 401 or 403 is a definite non-start (%i)", async (status, error) => {
    await submitAnswered(status, error);
    const alerts = screen
      .getAllByRole("alert")
      .map((node) => node.textContent)
      .join(" ");
    expect(alerts.toLowerCase()).toContain(error.toLowerCase());
    expect(document.body.textContent).not.toContain("may or may not have started");
    expect(alerts).toMatch(
      /(did|has) not (been )?start|was not (started|submitted)|nothing started/i,
    );
    // Step navigation is usable again: the stepper's Documents step, or an Edit control, can be
    // pressed.
    const ways = screen
      .queryAllByRole("button", { name: /Documents|^Edit|^Previous/ })
      .filter((button) => !(button as HTMLButtonElement).disabled);
    expect(ways.length).toBeGreaterThan(0);
  });
});
