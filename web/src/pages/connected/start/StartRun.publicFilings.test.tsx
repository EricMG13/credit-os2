/**
 * The Start run page with SEC filings fetched into its draft, against a synthetic service: the
 * fetch opens the draft, the fetched file is listed with the documents from the service's
 * reading, and removing it removes it on the service. The registrant and filing numbers copy the
 * retained Caesars filing list (tests/fixtures/sec-edgar/README.md); every answer is SYNTHETIC.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { webcrypto } from "node:crypto";
import { StartRun } from "../StartRun";

Element.prototype.scrollIntoView = vi.fn();

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const caps = { credit_snapshot: "30", credit_screening: "10" };
const template = {
  run: { as_of: "", pathway: "credit_snapshot", case_kind: "public" },
  identity: { issuer_name: "", issuer_id: "" },
};
const CIK = "0001590895";
const QUARTER = "0001590895-26-000033";
const STORED = "SEC 10-Q 2026-10-27 czr-20260930.htm";
const LISTING = {
  cik: CIK,
  name: "Caesars Entertainment, Inc.",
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
const ORIGIN = {
  sha256: "c".repeat(64),
  provider: "SEC EDGAR",
  url: `https://www.sec.gov/Archives/edgar/data/1590895/000159089526000033/czr-20260930.htm`,
  accession: QUARTER,
  form: "10-Q",
  filed: "2026-10-27",
  documentType: "10-Q",
  fetchedAt: "2026-11-30T09:15:00Z",
};

it("fetches a filing into the draft, lists it from the reading, and removes it on the service", async () => {
  vi.stubGlobal("crypto", webcrypto);
  const stored = new Set<string>();
  const sent: string[] = [];
  const json = (value: unknown, status = 200) => Promise.resolve(Response.json(value, { status }));
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string, init?: RequestInit) => {
      const url = new URL(path, "http://service.test");
      const method = init?.method ?? "GET";
      if (path === "/connected/context") return json({ ...template, submission_caps_usd: caps });
      if (path.startsWith("/api/issuers/"))
        return json({ latest_run: "", runs: 0, latest_as_of: "" });
      if (path.startsWith("/api/reference-portfolios")) return json({ portfolios: [] });
      sent.push(`${method} ${path}${typeof init?.body === "string" ? ` ${init.body}` : ""}`);
      if (path === "/api/public-filings/status")
        return json({ available: true, message: "Filings are fetched from the SEC." });
      if (path === "/api/public-filings/search?q=CZR")
        return json({ matches: [{ cik: CIK, ticker: "CZR", name: LISTING.name }] });
      if (path === `/api/public-filings/filings?cik=${CIK}&as_of=2026-11-30`) return json(LISTING);
      if (path === "/api/submissions" && method === "POST") return json({ id: "draft" });
      if (path === "/api/submissions/draft/public-filings" && method === "POST") {
        stored.add(STORED);
        return json({ name: STORED, origin: ORIGIN });
      }
      if (path === "/api/submissions/draft/reading")
        return json({
          documents: [...stored].map((name) => ({
            source: `${name}.jsonl`,
            kind: "financial_report",
            period_end: "2026-09-30",
          })),
          ignored: [],
          error: "",
        });
      if (url.pathname === "/api/submissions/draft/files" && method === "DELETE") {
        const name = url.searchParams.get("name") ?? "";
        if (!stored.delete(name)) return json({ error: `'${name}' is not stored` }, 400);
        return json({ name });
      }
      throw new Error(`Unexpected request ${method} ${path}`);
    }),
  );
  render(<StartRun mode="live" navigate={vi.fn()} />);
  fireEvent.change(await screen.findByLabelText(/As-of date/), {
    target: { value: "2026-11-30" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Add filings from the SEC" }));
  fireEvent.change(await screen.findByLabelText("Ticker, company name or CIK"), {
    target: { value: "CZR" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
  fireEvent.click(await screen.findByRole("button", { name: `Use ${LISTING.name}` }));
  fireEvent.click(await screen.findByRole("button", { name: "Add 1 selection" }));
  const documents = await screen.findByRole("list", { name: "Documents added" });
  expect(within(documents).getByText(STORED)).toBeVisible();
  expect(await screen.findByText(`Added as ${STORED}`)).toBeVisible();
  // A fetched file is a document of the draft: the step may continue with it alone.
  expect(screen.getByRole("button", { name: "Continue to purpose" })).toBeEnabled();
  expect(screen.queryByText("Add at least one document to continue.")).toBeNull();
  fireEvent.click(within(documents).getByRole("button", { name: `Remove ${STORED}` }));
  await waitFor(() => {
    expect(screen.queryByRole("list", { name: "Documents added" })).toBeNull();
  });
  expect(screen.queryByRole("alert")).toBeNull();
  expect(sent).toEqual([
    "GET /api/public-filings/status",
    "GET /api/public-filings/search?q=CZR",
    `GET /api/public-filings/filings?cik=${CIK}&as_of=2026-11-30`,
    "POST /api/submissions",
    `POST /api/submissions/draft/public-filings {"cik":"${CIK}","accession":"${QUARTER}","document":"czr-20260930.htm","as_of":"2026-11-30"}`,
    "GET /api/submissions/draft/reading",
    `DELETE /api/submissions/draft/files?name=${encodeURIComponent(STORED)}`,
  ]);
});
