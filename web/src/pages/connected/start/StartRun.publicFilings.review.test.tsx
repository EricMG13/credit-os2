/**
 * The task reviewer's probes (2026-11-30), kept as tests: a file fetched from the SEC stays a
 * document of the draft until it is removed; Add says so when it could not run; a draft the
 * service lost takes its "Added as" lines with it. Expected values are the reviewer's, written
 * from the spec; every answer is SYNTHETIC.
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
const RESULTS = "0001590895-26-000032";
const STORED = "SEC 10-Q 2026-10-27 czr-20260930.htm";
const row = (over: Record<string, unknown>) => ({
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
  ...over,
});
const LISTING = {
  cik: CIK,
  name: "Caesars Entertainment, Inc.",
  tickers: ["CZR"],
  as_of: "2026-11-30",
  later: 0,
  more: 0,
  rows: [row({})],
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

type Hold = { release?: () => void; upload?: () => void; holdUpload?: boolean };

function serve(listing: typeof LISTING, hold: Hold = {}) {
  const stored = new Set<string>();
  const sent: string[] = [];
  const json = (value: unknown, status = 200) => Promise.resolve(Response.json(value, { status }));
  vi.stubGlobal("crypto", webcrypto);
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string, init?: RequestInit) => {
      const url = new URL(path, "http://service.test");
      const method = init?.method ?? "GET";
      if (path === "/connected/context") return json({ ...template, submission_caps_usd: caps });
      if (path.startsWith("/api/issuers/"))
        return json({ latest_run: "", runs: 0, latest_as_of: "" });
      if (path.startsWith("/api/reference-portfolios")) return json({ portfolios: [] });
      sent.push(`${method} ${path}`);
      if (path === "/api/public-filings/status")
        return json({ available: true, message: "Filings are fetched from the SEC." });
      if (path === "/api/public-filings/search?q=CZR")
        return json({ matches: [{ cik: CIK, ticker: "CZR", name: LISTING.name }] });
      if (path === `/api/public-filings/filings?cik=${CIK}&as_of=2026-11-30`) return json(listing);
      if (path.startsWith(`/api/public-filings/documents?cik=${CIK}&accession=${RESULTS}`)) {
        const answer = {
          accession: RESULTS,
          form: "8-K",
          filed: "2026-10-27",
          documents: [
            {
              document: "ex991.htm",
              type: "EX-99.1",
              description: "",
              size: 1,
              release: true,
              debt: false,
            },
          ],
        };
        return new Promise((resolve) => {
          hold.release = () => {
            resolve(Response.json(answer));
          };
        });
      }
      if (path === "/api/submissions" && method === "POST") return json({ id: "draft" });
      if (path === "/api/submissions/draft/public-filings" && method === "POST") {
        const ask = JSON.parse(typeof init?.body === "string" ? init.body : "{}") as {
          document: string;
        };
        const name = ask.document === "ex991.htm" ? "SEC 8-K 2026-10-27 EX-99.1 ex991.htm" : STORED;
        stored.add(name);
        return json({ name, origin: ORIGIN });
      }
      if (path.startsWith("/api/submissions/draft/files") && method === "POST") {
        const name = url.searchParams.get("name") ?? "notes.pdf";
        stored.add(name);
        if (hold.holdUpload)
          return new Promise((resolve) => {
            hold.upload = () => {
              resolve(Response.json({ name }));
            };
          });
        return json({ name });
      }
      if (path === "/api/submissions/draft/reading")
        return json({
          documents: [...stored].map((name) => ({
            source: name.endsWith(".htm") ? `${name}.jsonl` : name,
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
  return { stored, sent };
}

async function openCaesars() {
  render(<StartRun mode="live" navigate={vi.fn()} />);
  fireEvent.change(await screen.findByLabelText(/As-of date/), { target: { value: "2026-11-30" } });
  fireEvent.click(screen.getByRole("button", { name: "Add filings from the SEC" }));
  fireEvent.change(await screen.findByLabelText("Ticker, company name or CIK"), {
    target: { value: "CZR" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
  fireEvent.click(await screen.findByRole("button", { name: `Use ${LISTING.name}` }));
}

it("a fetched filing stays listed and the step can continue after a local file is added and removed", async () => {
  const { stored } = serve(LISTING);
  await openCaesars();
  fireEvent.click(await screen.findByRole("button", { name: "Add 1 selection" }));
  const documents = await screen.findByRole("list", { name: "Documents added" });
  expect(within(documents).getByText(STORED)).toBeVisible();
  // The analyst drops a local file, then thinks better of it before Continue.
  const local = new File(["x"], "notes.pdf", { type: "application/pdf" });
  fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [local] } });
  const after = await screen.findByRole("list", { name: "Documents added" });
  fireEvent.click(within(after).getByRole("button", { name: /Remove notes\.pdf/ }));
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: /Remove notes\.pdf/ })).toBeNull();
  });
  // The service still holds the fetched filing.
  expect([...stored]).toEqual([STORED]);
  // Expected: it is still listed and the step may continue with it.
  expect(screen.getByRole("list", { name: "Documents added" })).toHaveTextContent(STORED);
  expect(screen.getByRole("button", { name: "Continue to purpose" })).toBeEnabled();
});

it("Add says so when another action of the form takes the draft while releases are listed", async () => {
  const hold: Hold = {};
  const results = row({
    accession: RESULTS,
    form: "8-K",
    period: "2026-10-27",
    document: "czr-20261027.htm",
    items: ["2.02"],
    release: true,
    agreements: false,
  });
  hold.holdUpload = true;
  const { sent } = serve({ ...LISTING, rows: [results] }, hold);
  await openCaesars();
  // A local file makes Inspect available.
  const local = new File(["x"], "notes.pdf", { type: "application/pdf" });
  fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [local] } });
  fireEvent.click(await screen.findByRole("button", { name: "Add 1 selection" }));
  await screen.findByText("Listing the earnings releases…");
  // While the 8-K's documents are listed (SEC paced, one a second), the analyst inspects.
  fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
  await waitFor(() => {
    expect(hold.upload).toBeDefined();
  });
  hold.release?.();
  await waitFor(() => {
    expect(screen.queryByText("Listing the earnings releases…")).toBeNull();
  });
  hold.upload?.();
  await waitFor(() => {
    expect(screen.queryByText("Reading documents…")).toBeNull();
  });
  const fetches = sent.filter((line) => line.endsWith("/public-filings"));
  // Expected: either the release was fetched, or the panel says it was not.
  const told = screen.queryAllByRole("alert").map((node) => node.textContent);
  expect({ fetches: fetches.length, told }).not.toEqual({ fetches: 0, told: [] });
});

it("after the draft expires, the panel does not still say the filing was added", async () => {
  const { stored } = serve(LISTING);
  await openCaesars();
  fireEvent.click(await screen.findByRole("button", { name: "Add 1 selection" }));
  await screen.findByText(`Added as ${STORED}`);
  // The service forgets the draft (expiry); the next read answers 404 unknown submission.
  const real = globalThis.fetch;
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string, init?: RequestInit) =>
      path === "/api/submissions/draft/reading"
        ? Promise.resolve(Response.json({ error: "unknown submission" }, { status: 404 }))
        : real(path, init),
    ),
  );
  stored.clear();
  fireEvent.click(screen.getByRole("button", { name: "Inspect documents" }));
  await screen.findByText(/This draft is unavailable/);
  expect(screen.queryByText(`Added as ${STORED}`)).toBeNull();
  // The error says the fetched filings went with the draft.
  expect(screen.getByText(/This draft is unavailable/)).toHaveTextContent(
    /re-upload the documents\. Add the SEC filings again\.$/,
  );
});
