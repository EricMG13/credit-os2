/**
 * The SEC filings panel's pure rules: the words of a filing, the rows each filter shows, the
 * starting selection and what a selection asks the service to fetch. The listing is SYNTHETIC in
 * the service's shape; its rows copy four of the retained Caesars filing list's
 * (tests/fixtures/sec-edgar/README.md). Every expected value is written by hand.
 */
import { describe, expect, it } from "vitest";
import type { PublicDocuments, PublicFiling, PublicFilings } from "../api";
import {
  asksFor,
  documentKey,
  filingKey,
  filingWords,
  shownRows,
  addedWords,
  filedAfter,
  startingSelection,
  withoutAdded,
} from "./publicFilingsModel";

const row = (over: Partial<PublicFiling> & Pick<PublicFiling, "accession">): PublicFiling => ({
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

// Document names held apart from the filing numbers they pair with in a selection key.
const TEN_Q = "czr-20260930.htm";
const COVER = "czr-20261027.htm";
const RELEASE_FILE = "ex991-2026q3ceiearningsrel.htm";

const QUARTER = row({ accession: "0001590895-26-000033" });
const RESULTS = row({
  accession: "0001590895-26-000032",
  form: "8-K",
  period: "2026-10-27",
  items: ["2.02", "9.01"],
  document: "czr-20261027.htm",
  description: "8-K",
  release: true,
  agreements: false,
});
const VOTE = row({
  accession: "0001193125-26-398606",
  form: "8-K",
  filed: "2026-09-23",
  period: "2026-09-22",
  items: ["5.07"],
  document: "d743488d8k.htm",
  description: "8-K",
  agreements: false,
  preselected: false,
});
const AGREEMENT = row({
  accession: "0001193125-26-242995",
  form: "8-K",
  filed: "2026-05-28",
  period: "2026-05-27",
  items: ["1.01", "7.01", "9.01"],
  document: "d143382d8k.htm",
  description: "8-K",
  preselected: false,
});

const LISTING: PublicFilings = {
  cik: "0001590895",
  name: "Caesars Entertainment, Inc.",
  tickers: ["CZR"],
  as_of: "2026-11-30",
  later: 0,
  more: 0,
  rows: [QUARTER, RESULTS, VOTE, AGREEMENT],
};

const RELEASE_DOCUMENTS: PublicDocuments = {
  accession: RESULTS.accession,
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
      document: "ex991-2026q3ceiearningsrel.htm",
      type: "EX-99.1",
      description: "EX-99.1",
      size: 218054,
      release: true,
      debt: false,
    },
  ],
};

describe("a filing's words", () => {
  it("names its form, its filing date and the period it covers", () => {
    expect(filingWords(QUARTER)).toBe("10-Q · filed 2026-10-27 · period to 2026-09-30");
  });

  it("leaves the period out when it is the filing date or not stated", () => {
    expect(filingWords(RESULTS)).toBe("8-K · filed 2026-10-27");
    expect(filingWords({ ...QUARTER, period: "" })).toBe("10-Q · filed 2026-10-27");
  });
});

describe("the rows a filter shows", () => {
  it("shows the suggested filings, those that may hold debt documents, or all", () => {
    const none = new Set<string>();
    expect(shownRows(LISTING, "suggested", none)).toEqual([QUARTER, RESULTS]);
    expect(shownRows(LISTING, "debt", none)).toEqual([QUARTER, AGREEMENT]);
    expect(shownRows(LISTING, "all", none)).toEqual([QUARTER, RESULTS, VOTE, AGREEMENT]);
  });

  it("keeps a chosen filing in view whatever the filter", () => {
    expect(shownRows(LISTING, "suggested", new Set([filingKey(VOTE.accession)]))).toEqual([
      QUARTER,
      RESULTS,
      VOTE,
    ]);
  });
});

describe("what a selection asks the service to fetch", () => {
  it("starts with the preselected filings", () => {
    expect(startingSelection(LISTING)).toEqual(
      new Set([`f:${QUARTER.accession}`, `f:${RESULTS.accession}`]),
    );
  });

  it("waits for an earnings filing's documents before it can ask for its release", () => {
    expect(asksFor(LISTING, startingSelection(LISTING), {})).toEqual({
      asks: [
        {
          cik: "0001590895",
          accession: QUARTER.accession,
          document: "czr-20260930.htm",
          as_of: "2026-11-30",
        },
      ],
      waiting: [RESULTS.accession],
      without: [],
    });
  });

  it("asks for the release, then any document chosen on its own, each once", () => {
    const selected = new Set([
      filingKey(RESULTS.accession),
      documentKey(RESULTS.accession, RELEASE_FILE),
      documentKey(RESULTS.accession, COVER),
    ]);
    const loaded = {
      [RESULTS.accession]: { state: "loaded" as const, listing: RELEASE_DOCUMENTS },
    };
    expect(asksFor(LISTING, selected, loaded).asks.map((ask) => ask.document)).toEqual([
      "ex991-2026q3ceiearningsrel.htm",
      "czr-20261027.htm",
    ]);
    expect(asksFor(LISTING, selected, loaded).waiting).toEqual([]);
  });

  it("asks for nothing that is not chosen", () => {
    expect(asksFor(LISTING, new Set(), {})).toEqual({ asks: [], waiting: [], without: [] });
  });

  it("names an earnings filing whose documents hold no release", () => {
    const bare = { ...RELEASE_DOCUMENTS, documents: RELEASE_DOCUMENTS.documents.slice(0, 1) };
    const loaded = { [RESULTS.accession]: { state: "loaded" as const, listing: bare } };
    expect(asksFor(LISTING, new Set([filingKey(RESULTS.accession)]), loaded)).toEqual({
      asks: [],
      waiting: [],
      without: [RESULTS.accession],
    });
  });
});

describe("the selection after an Add", () => {
  it("drops each filing and document added and keeps the rest", () => {
    const loaded = {
      [RESULTS.accession]: { state: "loaded" as const, listing: RELEASE_DOCUMENTS },
    };
    const chosen = new Set([
      filingKey(QUARTER.accession),
      filingKey(RESULTS.accession),
      documentKey(RESULTS.accession, COVER),
    ]);
    const added = new Set([
      documentKey(QUARTER.accession, TEN_Q),
      documentKey(RESULTS.accession, COVER),
    ]);
    // The 8-K's cover was added on its own, but not its release: the filing stays chosen.
    expect(withoutAdded(chosen, LISTING, loaded, added)).toEqual(
      new Set([filingKey(RESULTS.accession)]),
    );
    added.add(documentKey(RESULTS.accession, RELEASE_FILE));
    expect(withoutAdded(chosen, LISTING, loaded, added)).toEqual(new Set());
  });
});

describe("what an Add and the as-of date say", () => {
  it("counts what was added and what was not, in words", () => {
    expect(addedWords(1, 0)).toBe("1 document added.");
    expect(addedWords(2, 1)).toBe("2 documents added; 1 could not be fetched.");
    expect(addedWords(0, 2)).toBe("No document was added; 2 could not be fetched.");
  });

  it("names the fetched files filed after the as-of date, and none without a date", () => {
    const held = [
      { name: "SEC 10-K 2026-02-17 czr-20251231.htm", filed: "2026-02-17" },
      { name: "SEC 8-K 2026-10-27 EX-99.1 ex991.htm", filed: "2026-10-27" },
    ];
    expect(filedAfter(held, "2026-10-27")).toEqual([]);
    expect(filedAfter(held, "2026-03-01")).toEqual([held[1]]);
    expect(filedAfter(held, "")).toEqual([]);
  });
});
