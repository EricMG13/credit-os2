/**
 * D-WST-001 (T-WST-007-E03). A synthetic service in the shape start/StartRun.publicFilings.test.tsx
 * serves, with an earlier run in the shape start/requests.golden.paths.test.tsx serves. Every
 * answer is synthetic.
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { webcrypto } from "node:crypto";
import { StartRun } from "./StartRun";

Element.prototype.scrollIntoView = vi.fn();

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const template = {
  run: { as_of: "", pathway: "credit_snapshot", case_kind: "public" },
  identity: { issuer_name: "", issuer_id: "" },
};
const CIK = "0001590895";
const QUARTER = "0001590895-26-000033";
const STORED = "SEC 10-Q 2026-10-27 czr-20260930.htm";
const NAME = "Caesars Entertainment, Inc.";
const LISTING = {
  cik: CIK,
  name: NAME,
  tickers: ["CZR"],
  as_of: "2026-11-30",
  later: 0,
  more: 0,
  rows: [
    {
      accession: QUARTER,
      form: "10-Q",
      filed: "2026-10-27",
      period: "2026-09-30",
      items: [],
      document: "czr-20260930.htm",
      description: "10-Q",
      release: false,
      agreements: true,
      preselected: true,
    },
  ],
};
const PRIOR = {
  issuer_id: "caesars",
  issuer_name: "Caesars",
  level: "basic",
  max_turns: 32,
  modules: [],
  context: { ...template, run: { ...template.run, as_of: "2026-11-30" } },
  files: [],
};
// A sentence telling the analyst the fetched filing is gone.
const SAID = /add the SEC filings? again|filings?[^.]*(dropped|removed|discarded|add[^.]*again)/i;

function start() {
  vi.stubGlobal("crypto", webcrypto);
  const json = (value: unknown, status = 200) => Promise.resolve(Response.json(value, { status }));
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (path === "/connected/context")
        return json({ ...template, submission_caps_usd: { credit_snapshot: "30" } });
      if (path.startsWith("/api/issuers/"))
        return json({ latest_run: "earlier", runs: 1, latest_as_of: "2026-06-30" });
      if (path.startsWith("/api/reference-portfolios")) return json({ portfolios: [] });
      if (path === "/api/runs/earlier/inputs") return json(PRIOR);
      if (path === "/api/public-filings/status")
        return json({ available: true, message: "Filings are fetched from the SEC." });
      if (path === "/api/public-filings/search?q=CZR")
        return json({ matches: [{ cik: CIK, ticker: "CZR", name: NAME }] });
      if (path === `/api/public-filings/filings?cik=${CIK}&as_of=2026-11-30`) return json(LISTING);
      if (path === "/api/submissions" && method === "POST") return json({ id: "draft" });
      if (path === "/api/submissions/draft/public-filings" && method === "POST")
        return json({
          name: STORED,
          origin: {
            sha256: "c".repeat(64),
            provider: "SEC EDGAR",
            url: "https://www.sec.gov/Archives/edgar/data/1590895/x/czr-20260930.htm",
            accession: QUARTER,
            form: "10-Q",
            filed: "2026-10-27",
            documentType: "10-Q",
            fetchedAt: "2026-11-30T09:15:00Z",
          },
        });
      if (path === "/api/submissions/draft/reading")
        return json({
          documents: [
            { source: `${STORED}.jsonl`, kind: "financial_report", period_end: "2026-09-30" },
          ],
          ignored: [],
          error: "",
        });
      throw new Error(`Unexpected request ${method} ${path}`);
    }),
  );
  render(<StartRun mode="live" navigate={vi.fn()} />);
}

async function identify() {
  fireEvent.change(await screen.findByLabelText("Issuer name"), { target: { value: "Caesars" } });
  fireEvent.change(screen.getByLabelText(/As-of date/), { target: { value: "2026-11-30" } });
}

async function fetchFiling() {
  fireEvent.click(screen.getByRole("button", { name: "Add filings from the SEC" }));
  fireEvent.change(await screen.findByLabelText("Ticker, company name or CIK"), {
    target: { value: "CZR" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
  fireEvent.click(await screen.findByRole("button", { name: `Use ${NAME}` }));
  fireEvent.click(await screen.findByRole("button", { name: "Add 1 selection" }));
  const added = await screen.findByRole("list", { name: "Documents added" });
  expect(within(added).getByText(STORED)).toBeVisible();
}

const fetchedRow = () => {
  const added = screen.queryByRole("list", { name: "Documents added" });
  return added ? within(added).queryByText(STORED) : null;
};

describe("F-WST-007 carry", () => {
  it("says fetched SEC filings were dropped (Use inputs from latest run)", async () => {
    start();
    await identify();
    await fetchFiling();
    expect(document.body.textContent).not.toMatch(SAID);
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    await screen.findByRole("button", { name: "This is a different issuer" });
    expect(fetchedRow()).toBeNull();
    expect(document.body.textContent).toMatch(SAID);
  });

  it("says fetched SEC filings were dropped (This is a different issuer)", async () => {
    start();
    await identify();
    fireEvent.click(screen.getByRole("button", { name: "Use inputs from latest run" }));
    await screen.findByRole("button", { name: "This is a different issuer" });
    // The carry leaves the new as-of date to the analyst.
    fireEvent.change(screen.getByLabelText(/As-of date/), { target: { value: "2026-11-30" } });
    await fetchFiling();
    expect(document.body.textContent).not.toMatch(SAID);
    fireEvent.click(screen.getByRole("button", { name: "This is a different issuer" }));
    await screen.findByRole("button", { name: "Use inputs from latest run" });
    expect(fetchedRow()).toBeNull();
    expect(document.body.textContent).toMatch(SAID);
  });
});
