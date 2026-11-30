/**
 * The task reviewer's probe (2026-11-30), kept as a test: the as-of date is cleared while the
 * filings are being listed, then set back; the panel is not left saying "Listing the filings…"
 * with its controls off. Expected values are the reviewer's; every answer is SYNTHETIC.
 */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PublicFilings } from "./PublicFilings";
import { usePublicFilings } from "./publicFilingsModel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const CIK = "0001590895";
const LISTING = {
  cik: CIK,
  name: "Caesars Entertainment, Inc.",
  tickers: ["CZR"],
  as_of: "2026-11-30",
  later: 0,
  more: 0,
  rows: [
    {
      accession: "0001590895-26-000033",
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

function Panel({ asOf }: { asOf: string }) {
  return (
    <PublicFilings
      view={usePublicFilings({ asOf, busy: false, fetchAll: () => Promise.resolve(true) })}
    />
  );
}

it("clearing the as-of date while filings are listed does not wedge the panel", async () => {
  let answer: (() => void) | undefined;
  const listings: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      if (path.endsWith("/status"))
        return Promise.resolve(Response.json({ available: true, message: "ok" }));
      if (path.includes("/search"))
        return Promise.resolve(
          Response.json({ matches: [{ cik: CIK, ticker: "CZR", name: LISTING.name }] }),
        );
      listings.push(path);
      return new Promise((resolve) => {
        answer = () => {
          resolve(Response.json(LISTING));
        };
      });
    }),
  );
  const { rerender } = render(<Panel asOf="2026-11-30" />);
  fireEvent.click(screen.getByRole("button", { name: "Add filings from the SEC" }));
  fireEvent.change(await screen.findByLabelText("Ticker, company name or CIK"), {
    target: { value: "CZR" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
  fireEvent.click(await screen.findByRole("button", { name: `Use ${LISTING.name}` }));
  await screen.findByText("Listing the filings…");
  // The date input reads "" while the analyst edits a segment, then the same date again.
  rerender(<Panel asOf="" />);
  rerender(<Panel asOf="2026-11-30" />);
  await act(async () => {
    answer?.();
    await Promise.resolve();
  });
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect({
    listings: listings.length,
    stillWorking: screen.queryByText("Listing the filings…") !== null,
    changeIssuerEnabled: !screen
      .getByRole("button", { name: "Change issuer" })
      .hasAttribute("disabled"),
  }).toEqual({ listings: listings.length, stillWorking: false, changeIssuerEnabled: true });
});
