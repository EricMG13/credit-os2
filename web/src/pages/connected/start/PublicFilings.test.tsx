/**
 * The Documents step's SEC filings panel, drawn by its own hook against a synthetic service
 * (publicFilingsTesting.tsx): it asks nothing until opened, says why filings cannot be fetched,
 * finds the registrant, lists its filings with the suggested ones chosen, resolves an earnings 8-K
 * to its release and hands the documents to the form's fetch one by one. Every expected request
 * and word is written by hand.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PublicAsk } from "../api";
import type { Outcome } from "./publicFilingsModel";
import {
  BASE,
  CIK,
  DOCUMENTS,
  Panel,
  QUARTER,
  RELEASE,
  RESULTS,
  ROUTES,
  chooseCaesars,
  paths,
  service,
} from "./publicFilingsTesting";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("the SEC filings panel", () => {
  it("asks the service nothing until it is opened", () => {
    const log = service(ROUTES);
    render(<Panel fetchAll={vi.fn(() => Promise.resolve(true))} />);
    expect(screen.getByRole("region", { name: "SEC filings" })).toBeVisible();
    expect(log).toEqual([]);
  });

  it("says why filings cannot be fetched, and offers no search", async () => {
    const message =
      "Filings are fetched from the SEC only in the live application, where Signal runs. Upload the files instead.";
    service({ [`GET ${BASE}/status`]: { available: false, message } });
    render(<Panel fetchAll={vi.fn(() => Promise.resolve(true))} />);
    fireEvent.click(screen.getByRole("button", { name: "Add filings from the SEC" }));
    expect(await screen.findByText(message)).toBeVisible();
    expect(screen.queryByLabelText("Ticker, company name or CIK")).toBeNull();
  });

  it("lists the registrant's filings with the suggested ones chosen", async () => {
    const log = service(ROUTES);
    render(<Panel fetchAll={vi.fn(() => Promise.resolve(true))} />);
    const list = await chooseCaesars();
    expect(
      within(list)
        .getAllByRole("checkbox")
        .map((box) => [box.getAttribute("aria-label"), (box as HTMLInputElement).checked]),
    ).toEqual([
      ["10-Q · filed 2026-10-27 · period to 2026-09-30 · Adds czr-20260930.htm", true],
      ["8-K · filed 2026-10-27 · Adds its earnings release (EX-99.1)", true],
    ]);
    expect(list).toHaveTextContent("Adds czr-20260930.htm");
    expect(list).toHaveTextContent("Adds its earnings release (EX-99.1)");
    expect(screen.getByText(/Filings by the as-of date 2026-11-30\./)).toHaveTextContent(
      "Filings by the as-of date 2026-11-30. The 134 oldest are not listed.",
    );
    fireEvent.click(screen.getByRole("button", { name: "May hold debt documents" }));
    expect(
      within(screen.getByRole("list", { name: "Filings" }))
        .getAllByRole("checkbox")
        .map((box) => box.getAttribute("aria-label")),
    ).toEqual([
      "10-Q · filed 2026-10-27 · period to 2026-09-30 · Adds czr-20260930.htm",
      "8-K · filed 2026-10-27 · Adds its earnings release (EX-99.1)",
      "8-K · filed 2026-05-28 · period to 2026-05-27 · Adds d143382d8k.htm",
    ]);
    expect(paths(log)).toEqual([
      `GET ${BASE}/status`,
      `GET ${BASE}/search?q=CZR`,
      `GET ${BASE}/filings?cik=${CIK}&as_of=2026-11-30`,
    ]);
  });

  it("resolves the earnings 8-K to its release and hands each document to the form in turn", async () => {
    const log = service(ROUTES);
    const fetchAll = vi.fn(
      (asks: readonly PublicAsk[], report: (ask: PublicAsk, outcome: Outcome) => void) => {
        const [quarter, release] = asks;
        if (quarter) report(quarter, { name: "SEC 10-Q 2026-10-27 czr-20260930.htm" });
        if (release)
          report(release, { problem: "The SEC sent no content type for the filing document." });
        return Promise.resolve(true);
      },
    );
    render(<Panel fetchAll={fetchAll} />);
    await chooseCaesars();
    fireEvent.click(screen.getByRole("button", { name: "Add 2 selections" }));
    await waitFor(() => {
      expect(fetchAll).toHaveBeenCalledTimes(1);
    });
    expect(fetchAll.mock.calls[0]?.[0]).toEqual([
      { cik: CIK, accession: QUARTER, document: "czr-20260930.htm", as_of: "2026-11-30" },
      { cik: CIK, accession: RESULTS, document: RELEASE, as_of: "2026-11-30" },
    ]);
    expect(await screen.findByText("Added as SEC 10-Q 2026-10-27 czr-20260930.htm")).toBeVisible();
    expect(screen.getByText("The SEC sent no content type for the filing document.")).toBeVisible();
    // The quarter was added, so it is no longer chosen; the release that failed still is.
    expect(await screen.findByRole("button", { name: "Add 1 selection" })).toBeVisible();
    expect(
      screen.getByRole("checkbox", {
        name: "10-Q · filed 2026-10-27 · period to 2026-09-30 · Adds czr-20260930.htm",
      }),
    ).not.toBeChecked();
    expect(paths(log).at(-1)).toBe(
      `GET ${BASE}/documents?cik=${CIK}&accession=${RESULTS}&as_of=2026-11-30`,
    );
  });

  it("lists a filing's documents and adds a debt exhibit chosen on its own", async () => {
    const agreement = "0001193125-26-242995";
    const exhibit = "d143382dex101.htm";
    service({
      ...ROUTES,
      [`GET ${BASE}/documents?cik=${CIK}&accession=${agreement}&as_of=2026-11-30`]: {
        accession: agreement,
        form: "8-K",
        filed: "2026-05-28",
        documents: [
          {
            document: exhibit,
            type: "EX-10.1",
            description: "CREDIT AGREEMENT",
            size: 900000,
            release: false,
            debt: true,
          },
        ],
      },
    });
    const fetchAll = vi.fn(() => Promise.resolve(true));
    render(<Panel fetchAll={fetchAll} />);
    await chooseCaesars();
    fireEvent.click(screen.getByRole("button", { name: "All filings" }));
    for (const box of within(screen.getByRole("list", { name: "Filings" })).getAllByRole(
      "checkbox",
    ))
      if ((box as HTMLInputElement).checked) fireEvent.click(box);
    fireEvent.click(
      screen.getByRole("button", {
        name: "Show the documents of 8-K · filed 2026-05-28 · period to 2026-05-27",
      }),
    );
    const documents = await screen.findByRole("list", {
      name: "Documents of 8-K · filed 2026-05-28 · period to 2026-05-27",
    });
    expect(documents).toHaveTextContent(
      "EX-10.1 · d143382dex101.htmCREDIT AGREEMENTAgreement exhibit",
    );
    // Every EX-4 and EX-10 is an agreement exhibit, not a claim that it is debt (a real 10-K's
    // EX-10.28 is a put-call right agreement).
    expect(documents).not.toHaveTextContent("Debt document");
    fireEvent.click(within(documents).getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Add 1 selection" }));
    await waitFor(() => {
      expect(fetchAll).toHaveBeenCalledWith(
        [{ cik: CIK, accession: agreement, document: exhibit, as_of: "2026-11-30" }],
        expect.any(Function),
      );
    });
  });

  it("says what an Add did, and says why an earnings filing with no release added nothing", async () => {
    service({
      ...ROUTES,
      [`GET ${BASE}/documents?cik=${CIK}&accession=${RESULTS}&as_of=2026-11-30`]: {
        ...DOCUMENTS,
        documents: DOCUMENTS.documents.filter((doc) => !doc.release),
      },
    });
    const fetchAll = vi.fn(
      (asks: readonly PublicAsk[], report: (ask: PublicAsk, outcome: Outcome) => void) => {
        for (const ask of asks) report(ask, { name: `SEC 10-Q 2026-10-27 ${ask.document}` });
        return Promise.resolve(true);
      },
    );
    render(<Panel fetchAll={fetchAll} />);
    await chooseCaesars();
    fireEvent.click(screen.getByRole("button", { name: "Add 2 selections" }));
    expect(await screen.findByRole("status")).toHaveTextContent("1 document added.");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "1 earnings filing lists no EX-99.1 release; show its documents to choose one.",
    );
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveFocus();
    });
  });
});

describe("a listing that keeps an older suggested filing", () => {
  it("does not call the filings left out the oldest", async () => {
    const route = `GET ${BASE}/filings?cik=${CIK}&as_of=2026-11-30`;
    service({ ...ROUTES, [route]: { ...(ROUTES[route] as object), more: 1, kept_older: 1 } });
    render(<Panel fetchAll={vi.fn(() => Promise.resolve(true))} />);
    await chooseCaesars();
    expect(screen.getByText(/Filings by the as-of date 2026-11-30\./)).toHaveTextContent(
      "Filings by the as-of date 2026-11-30. 1 filing is not listed; every suggested filing is, however old.",
    );
  });
});
