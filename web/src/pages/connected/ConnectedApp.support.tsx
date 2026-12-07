import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { webcrypto } from "node:crypto";
import { ConnectedApp } from "./ConnectedApp";
// The start page is a lazy chunk. Load it with the file, as the single file did through its static
// StartRun import, so the first test does not wait on a cold import inside findBy*'s 1,000 ms.
import "./StartRun";
import { type Summary } from "./api";
import { BICS_FIXTURE, standingApart } from "./start/connectedTesting";

export const scrollIntoView = vi.fn();
Element.prototype.scrollIntoView = scrollIntoView;
beforeEach(() => {
  vi.stubGlobal("crypto", webcrypto);
});

export const context = {
  run: { as_of: "", pathway: "credit_snapshot", case_kind: "synthetic", reporting_currency: "USD" },
  identity: { issuer_name: "", issuer_id: "" },
};
export const submissionCaps = {
  credit_snapshot: "30",
  lite_credit_assessment: "20",
  deep_credit_assessment: "50",
  earnings_update: "20",
  relative_value: "20",
  covenant_refinancing: "20",
  distressed_restructuring: "20",
  portfolio_decision: "20",
  credit_screening: "10",
  short_snapshot: "20",
};
export const file = new File(["sample input"], "Credit & facts.html", { type: "text/html" });
export const plan = {
  digest: "server-approved",
  cap: "30",
  error: "",
  documents: [{ source: file.name, kind: "annual_report" }],
  modules: ["CP-0"],
  items: [] as { id: string; scope: string; outcome: string; reason: string }[],
  ignored: [],
  omitted: [] as string[],
  changes: "first run",
  model: "gpt",
  effort: "balanced",
};

export function testingFetch(
  summary: typeof plan & {
    lookup?: string[];
    web_search?: boolean;
    web_lookup?: boolean;
    omitted_titles?: string[];
    prior?: Summary["prior"];
  } = plan,
  submitResponse?: Response | (() => Response),
  overrides: Record<string, unknown> = {},
) {
  const entries: Record<string, unknown> = {
    "/connected/context": { ...context, bics: BICS_FIXTURE, submission_caps_usd: submissionCaps },
    "/api/submissions": { id: "sub-1" },
    "/api/submissions/sub-1/files?name=Credit%20%26%20facts.html": { name: file.name },
    "/api/submissions/sub-1/reading": { documents: plan.documents, ignored: [], error: "" },
    "/api/submissions/sub-1/summary": summary,
    "/api/submissions/sub-1/submit": { run: "test-run", status: "queued" },
    ...overrides,
  };
  const fetchMock = vi.fn((...[path]: [string, RequestInit?]) => {
    if (path.endsWith("/submit") && submitResponse)
      return Promise.resolve(
        typeof submitResponse === "function" ? submitResponse() : submitResponse,
      );
    if (!Object.hasOwn(entries, path)) throw new Error(`Unexpected request ${path}`);
    const entry = entries[path];
    if (entry instanceof Response) return Promise.resolve(entry);
    if (typeof entry === "function") return (entry as () => Promise<Response>)();
    return Promise.resolve(Response.json(entry));
  });
  vi.stubGlobal("fetch", standingApart(fetchMock));
  return fetchMock;
}

export async function fillInputs() {
  const name = await screen.findByLabelText("Issuer name");
  fireEvent.change(name, { target: { value: "Synthetic Générale" } });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
  fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [file] } });
  typeName();
}

/** A run carried from an earlier one comes back with its dates blank; the analyst enters the case date. */
export function typeDate() {
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
}

export function typeName() {
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });
}

export async function review() {
  await fillInputs();
  await advanceToPurpose();
  advanceToContext();
  fireEvent.click(screen.getByRole("button", { name: "Review run" }));
}

export async function advanceToPurpose() {
  fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
  await screen.findByRole("heading", { name: "Purpose" });
}

export function advanceToContext() {
  const button = screen.getByRole("button", { name: "Continue to context" });
  button.focus();
  fireEvent.click(button);
}

export function approve() {
  fireEvent.click(screen.getByRole("checkbox", { name: /Approve: I have read this summary/ }));
}

export async function confirmSynthetic(submit: HTMLElement) {
  fireEvent.click(submit);
  fireEvent.click(await screen.findByRole("button", { name: "Start no-cost test" }));
}

export async function reviewSheet(
  summary: Parameters<typeof testingFetch>[0],
  mode: "live" | "synthetic" = "synthetic",
) {
  testingFetch(
    summary,
    undefined,
    mode === "live"
      ? {
          "/connected/context": {
            ...context,
            run: { ...context.run, case_kind: "public" },
            submission_caps_usd: submissionCaps,
          },
        }
      : {},
  );
  render(<ConnectedApp path="/start" mode={mode} />);
  await review();
  await screen.findByRole("button", { name: /^Submit/ });
  return screen.getByRole("region", { name: "What will run" });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  scrollIntoView.mockClear();
});

export function sentSummary(fetchMock: ReturnType<typeof testingFetch>) {
  const body = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"))?.[1]?.body;
  return JSON.parse(typeof body === "string" ? body : "null") as {
    context: Record<string, unknown>;
  };
}

export const FIX = "Add the executed agreement and declare it.";
export const cascade = [
  {
    id: "CP-4:declared-none",
    scope: "CP-4",
    outcome: "will_refuse",
    reason: "Legal documents declared none.",
    fix: FIX,
    inherited_from: [],
  },
  {
    id: "CP-2A:from:CP-4",
    scope: "CP-2A",
    outcome: "limited",
    reason: "Expected to be limited because it reads CP-4.",
    fix: "",
    inherited_from: ["CP-4"],
  },
  {
    id: "CP-5:from:CP-2A",
    scope: "CP-5",
    outcome: "limited",
    reason: "Expected to be limited because it reads CP-2A.",
    fix: "",
    inherited_from: ["CP-2A"],
  },
  {
    id: "run:section-omitted-x",
    scope: "run",
    outcome: "information",
    reason: "This pathway does not produce the x report section.",
  },
];

/** An earlier Northbridge run as the service describes it to a new form, and the lookups that find it. */
export const earlierRun = {
  issuer_id: "northbridge",
  issuer_name: "Northbridge",
  level: "basic",
  max_turns: 32,
  modules: [],
  context: { ...context, run: { ...context.run, as_of: "" } },
  files: [{ name: file.name, size: file.size }],
};
export const latestRun = {
  "/api/issuers/northbridge": { latest_run: "latest-case", runs: 1, latest_as_of: "2025-03-31" },
  "/api/runs/latest-case/inputs": earlierRun,
};
