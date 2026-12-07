/**
 * Test helpers shared by the Start run page's jsdom drives: the browser the connected page needs,
 * the record of each request a drive sends, and the steps every drive takes.
 */
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { webcrypto } from "node:crypto";
import type { Summary } from "../api";

/** Registers what the connected page needs in jsdom: crypto, scrollIntoView, a clean page. */
export function setUpConnectedPage() {
  Element.prototype.scrollIntoView = vi.fn();
  beforeEach(() => {
    vi.stubGlobal("crypto", webcrypto);
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });
}

export type Recorded = {
  method: string;
  path: string;
  headers?: Record<string, string>;
  /** A JSON body exactly as sent; a file body as the name of the File object handed to fetch. */
  body?: string | { file: string };
};

/** One call to fetch as the goldens record it; a File body by the name of the known File. */
export function recorded(
  input: string,
  init: RequestInit | undefined,
  files: readonly File[],
): Recorded {
  const method = init?.method ?? "GET";
  const headers = init?.headers as Record<string, string> | undefined;
  const body = init?.body;
  const entry: Recorded = { method, path: input };
  if (headers) entry.headers = headers;
  if (typeof body === "string") entry.body = body;
  else if (body instanceof File) {
    const at = files.indexOf(body);
    entry.body = { file: at < 0 ? "an unknown File object" : (files[at]?.name ?? "") };
  }
  return entry;
}

/** The standing portfolios a drive is shown: every set stored, so no first fetch is asked for. */
const STANDING_LISTING = {
  portfolios: [
    ["clo", "CLO portfolio", "2026-10-31", 7, false],
    ["lvln", "Loan index fund (LVLN)", "2026-11-24", 5, true],
    ["jnk", "High-yield bond fund (JNK)", "2026-11-23", 2, true],
  ].map(([key, name, asOf, positions, fetchable]) => ({
    key,
    name,
    as_of: asOf,
    stored_at: "2026-11-25T09:30:00+00:00",
    positions,
    failure: null,
    error: null,
    fetchable,
  })),
};

/**
 * A page's fetch with the standing portfolios' own routes (`/api/reference-portfolios…`) answered
 * apart: with `STANDING_LISTING`, recorded in `apart` when one is given, and never passed to
 * `inner`. A drive's own record, and so its golden file, holds the run-start requests alone, as it
 * did before the Documents step showed the standing portfolios; `StandingPortfolios.test.tsx`
 * holds what is sent on their routes.
 */
export function standingApart(
  inner: (input: string, init?: RequestInit) => unknown,
  apart?: Recorded[],
) {
  return (input: string, init?: RequestInit) => {
    if (!input.startsWith("/api/reference-portfolios")) return inner(input, init);
    apart?.push(recorded(input, init, []));
    return Promise.resolve(Response.json(STANDING_LISTING));
  };
}

export const issuerReads = (log: readonly Recorded[]) =>
  log.filter(({ path }) => path.startsWith("/api/issuers/")).length;

/** The BICS list as `/connected/context` serves it (`bics_sectors.BICS`), for the launcher's selects. */
export const BICS_FIXTURE = {
  l1: [
    "Communications",
    "Consumer Discretionary",
    "Consumer Staples",
    "Energy",
    "Financials",
    "Health Care",
    "Industrials",
    "Materials",
    "Real Estate",
    "Technology",
    "Utilities",
  ],
  l2ByL1: {
    Communications: ["Media", "Telecommunications"],
    "Consumer Discretionary": [
      "Consumer Discretionary Products",
      "Consumer Discretionary Services",
      "Retail & Wholesale - Discretionary",
    ],
    "Consumer Staples": ["Consumer Staple Products", "Retail & Wholesale - Staples"],
    Energy: ["Oil & Gas", "Renewable Energy"],
    Financials: ["Banking", "Financial Services", "Insurance"],
    "Health Care": ["Health Care", "Pharmaceuticals & Biotechnology"],
    Industrials: ["Industrial Products", "Industrial Services", "Transportation & Logistics"],
    Materials: ["Materials"],
    "Real Estate": ["Real Estate"],
    Technology: ["Software & Tech Services", "Tech Hardware & Semiconductors"],
    Utilities: ["Utilities"],
  },
};

/** The context of a synthetic Credit Snapshot run, with its cap. */
export const SNAPSHOT_CONTEXT = {
  bics: BICS_FIXTURE,
  run: { as_of: "", pathway: "credit_snapshot", case_kind: "synthetic" },
  identity: { issuer_name: "", issuer_id: "" },
  submission_caps_usd: { credit_snapshot: "30" },
};

/** The service's summary of a draft holding the one annual report. */
export const ANNUAL_SUMMARY: Summary = {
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

/** Fills the Documents step for Northbridge with one file. */
export async function fillDocuments(filing: File, asOf = "2026-10-31") {
  fireEvent.change(await screen.findByLabelText("Issuer name"), {
    target: { value: "Northbridge" },
  });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: asOf } });
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });
  fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [filing] } });
}

export async function toPurpose() {
  fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
  await screen.findByRole("heading", { name: "Purpose" });
}

export async function toContext() {
  fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
  await screen.findByRole("heading", { name: "More context" });
}

/** A drive's requests as its golden file holds them. */
export function golden(log: readonly Recorded[]) {
  return `${JSON.stringify(log, null, 1)}\n`;
}
