/**
 * The SEC filings panel's jsdom harness, shared by its tests: a synthetic service in the
 * service's shape, the panel drawn by its own hook as StartRun draws it, and the steps that find
 * Caesars. The registrant and filing numbers copy the retained Caesars filing list
 * (tests/fixtures/sec-edgar/README.md); every answer is SYNTHETIC.
 */
import { useState } from "react";
import { fireEvent, screen } from "@testing-library/react";
import { vi } from "vitest";
import type { PublicAsk } from "../api";
import { recorded, type Recorded } from "./connectedTesting";
import { PublicFilings } from "./PublicFilings";
import { usePublicFilings, type Held, type Outcome } from "./publicFilingsModel";

export const CIK = "0001590895";
export const QUARTER = "0001590895-26-000033";
export const RESULTS = "0001590895-26-000032";
export const RELEASE = "ex991-2026q3ceiearningsrel.htm";
export const BASE = "/api/public-filings";
const AVAILABLE = {
  available: true,
  message:
    "Filings are fetched from the SEC at most once a second, saying who is asking with the contact the owner set on the command line.",
};
const MATCHES = { matches: [{ cik: CIK, ticker: "CZR", name: "Caesars Entertainment, Inc." }] };
const filing = (over: Record<string, unknown>) => ({
  form: "8-K",
  filed: "2026-10-27",
  period: "2026-10-27",
  items: [],
  document: "",
  description: "8-K",
  release: false,
  agreements: false,
  preselected: false,
  ...over,
});
const LISTING = {
  cik: CIK,
  name: "Caesars Entertainment, Inc.",
  tickers: ["CZR"],
  as_of: "2026-11-30",
  later: 0,
  more: 134,
  rows: [
    filing({
      accession: QUARTER,
      form: "10-Q",
      period: "2026-09-30",
      document: "czr-20260930.htm",
      description: "10-Q",
      agreements: true,
      preselected: true,
    }),
    filing({
      accession: RESULTS,
      items: ["2.02", "9.01"],
      document: "czr-20261027.htm",
      release: true,
      preselected: true,
    }),
    filing({
      accession: "0001193125-26-242995",
      filed: "2026-05-28",
      period: "2026-05-27",
      items: ["1.01", "7.01", "9.01"],
      document: "d143382d8k.htm",
      agreements: true,
    }),
  ],
};
/** The Start run page's context for a public case, as its filing drives serve it. */
export const PUBLIC_TEMPLATE = {
  run: { as_of: "", pathway: "credit_snapshot", case_kind: "public" },
  identity: { issuer_name: "", issuer_id: "" },
};
export const STORED = "SEC 10-Q 2026-10-27 czr-20260930.htm";
/** A filing list holding the one quarterly report, as the Start run page's drives serve it. */
export const ONE_FILING_LISTING = {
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
export const DOCUMENTS = {
  accession: RESULTS,
  form: "8-K",
  filed: "2026-10-27",
  documents: [
    {
      document: "czr-20261027.htm",
      type: "8-K",
      description: "8-K",
      size: 23595,
      release: false,
      debt: false,
    },
    {
      document: RELEASE,
      type: "EX-99.1",
      description: "EX-99.1",
      size: 218054,
      release: true,
      debt: false,
    },
  ],
};

/** A fetch answering each `GET path` from `routes`; anything else is a 404. */
export function service(routes: Record<string, unknown>) {
  const log: Recorded[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: RequestInit) => {
      const entry = recorded(input, init, []);
      log.push(entry);
      const body = routes[`${entry.method} ${input}`];
      return Promise.resolve(
        body === undefined
          ? Response.json({ error: `unknown path ${input}` }, { status: 404 })
          : Response.json(body),
      );
    }),
  );
  return log;
}

export const paths = (log: readonly Recorded[]) =>
  log.map(({ method, path }) => `${method} ${path}`);

export function Panel({
  fetchAll,
  asOf = "2026-11-30",
}: {
  fetchAll: (
    asks: readonly PublicAsk[],
    report: (ask: PublicAsk, outcome: Outcome) => void,
  ) => Promise<boolean>;
  asOf?: string;
}) {
  // The form's own record of what the draft holds: each document reported added (as StartRun).
  const [held, setHeld] = useState<Held[]>([]);
  const view = usePublicFilings({
    asOf,
    busy: false,
    held,
    fetchAll: (asks, report) =>
      fetchAll(asks, (ask, outcome) => {
        if ("name" in outcome)
          setHeld((previous) => [...previous, { name: outcome.name, filed: "2026-10-27" }]);
        report(ask, outcome);
      }),
  });
  return <PublicFilings view={view} />;
}

export const ROUTES = {
  [`GET ${BASE}/status`]: AVAILABLE,
  [`GET ${BASE}/search?q=CZR`]: MATCHES,
  [`GET ${BASE}/filings?cik=${CIK}&as_of=2026-11-30`]: LISTING,
  [`GET ${BASE}/documents?cik=${CIK}&accession=${RESULTS}&as_of=2026-11-30`]: DOCUMENTS,
};

export async function chooseCaesars() {
  fireEvent.click(screen.getByRole("button", { name: "Add filings from the SEC" }));
  fireEvent.change(await screen.findByLabelText("Ticker, company name or CIK"), {
    target: { value: "CZR" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
  fireEvent.click(await screen.findByRole("button", { name: "Use Caesars Entertainment, Inc." }));
  return screen.findByRole("list", { name: "Filings" });
}
