import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { webcrypto } from "node:crypto";
import { StartRun } from "../StartRun";
import type { Context, PriorInputs } from "../api";
import { ANNUAL_SUMMARY as summary, fillDocuments } from "./connectedTesting";

Element.prototype.scrollIntoView = vi.fn();
beforeEach(() => {
  vi.stubGlobal("crypto", webcrypto);
});

const caps = {
  credit_snapshot: "30",
  lite_credit_assessment: "20",
  deep_credit_assessment: "50",
  earnings_update: "20",
  relative_value: "20",
  covenant_refinancing: "20",
  distressed_restructuring: "20",
  portfolio_decision: "20",
};
const context: Context = {
  run: { as_of: "", pathway: "credit_snapshot", case_kind: "synthetic" },
  identity: { issuer_name: "", issuer_id: "" },
};
const filing = new File(["filing"], "annual.txt");

const filledDocuments = () => fillDocuments(filing);

function setup(
  overrides: Record<string, unknown> = {},
  prior?: PriorInputs,
  mode: "synthetic" | "live" = "synthetic",
) {
  const replies: Record<string, unknown> = {
    "/connected/context": { ...context, submission_caps_usd: caps },
    "/api/submissions": { id: "draft" },
    "/api/submissions/draft/files?name=annual.txt": { name: "annual.txt" },
    "/api/submissions/draft/reading": { documents: summary.documents, ignored: [], error: "" },
    "/api/submissions/draft/summary": summary,
    ...(prior ? { "/api/runs/earlier/inputs": prior } : {}),
    ...overrides,
  };
  const fetchMock = vi.fn((...[path]: [string, RequestInit?]) => {
    if (path.startsWith("/api/issuers/"))
      return Promise.resolve(
        Response.json(replies[path] ?? { latest_run: "", runs: 0, latest_as_of: "" }),
      );
    if (!Object.hasOwn(replies, path)) throw new Error(`Unexpected request ${path}`);
    return Promise.resolve(Response.json(replies[path]));
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<StartRun mode={mode} navigate={vi.fn()} from={prior ? "earlier" : undefined} />);
  return fetchMock;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("tells the analyst to review again once when the refusal already says so", async () => {
  const fetchMock = setup();
  const served = fetchMock.getMockImplementation();
  if (!served) throw new Error("Missing synthetic service");
  fetchMock.mockImplementation((...request) =>
    request[0] === "/api/submissions/draft/submit"
      ? Promise.resolve(
          Response.json(
            { error: "The run limit changed since this summary. Review the run again." },
            { status: 400 },
          ),
        )
      : served(...request),
  );
  await filledDocuments();
  fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
  await screen.findByRole("heading", { name: "Purpose" });
  fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
  fireEvent.click(screen.getByRole("button", { name: "Review run" }));
  fireEvent.click(await screen.findByRole("checkbox", { name: /^Approve:/ }));
  fireEvent.click(screen.getByRole("button", { name: "Submit run" }));
  fireEvent.click(await screen.findByRole("button", { name: "Start no-cost test" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The run limit changed since this summary.");
  expect(alert.textContent.match(/Review the run again/gi)).toHaveLength(1);
});
