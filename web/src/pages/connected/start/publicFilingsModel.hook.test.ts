/**
 * The SEC filings panel's hook (`usePublicFilings`) on its own, against a synthetic service: it
 * asks nothing until opened, lists a registrant's filings for the as-of date shown, lists them
 * again when that date changes, and hands the chosen documents to the form's fetch. The
 * registrant and filing numbers copy the retained Caesars filing list
 * (tests/fixtures/sec-edgar/README.md); every answer is SYNTHETIC and every expected request and
 * value is written by hand.
 */
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PublicAsk } from "../api";
import {
  usePublicFilings,
  type FilingFilter,
  type Held,
  type Outcome,
  type PublicFilingsView,
} from "./publicFilingsModel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const CIK = "0001590895";
const QUARTER = "0001590895-26-000033";
const BASE = "/api/public-filings";
const row = {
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
};
const listing = (asOf: string, rows: unknown[]) => ({
  cik: CIK,
  name: "Caesars Entertainment, Inc.",
  tickers: ["CZR"],
  as_of: asOf,
  later: 0,
  more: 0,
  rows,
});
const ROUTES: Record<string, unknown> = {
  [`${BASE}/status`]: { available: true, message: "Filings are fetched from the SEC." },
  [`${BASE}/search?q=CZR`]: {
    matches: [{ cik: CIK, ticker: "CZR", name: "Caesars Entertainment, Inc." }],
  },
  [`${BASE}/filings?cik=${CIK}&as_of=2026-11-30`]: listing("2026-11-30", [row]),
  [`${BASE}/filings?cik=${CIK}&as_of=2026-10-01`]: listing("2026-10-01", []),
};

function service() {
  const paths: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      paths.push(path);
      const body = ROUTES[path];
      return Promise.resolve(
        body === undefined
          ? Response.json({ error: `unknown path ${path}` }, { status: 404 })
          : Response.json(body),
      );
    }),
  );
  return paths;
}

type FetchAll = (
  asks: readonly PublicAsk[],
  report: (ask: PublicAsk, outcome: Outcome) => void,
) => Promise<boolean>;

function mount(fetchAll: FetchAll, asOf = "2026-11-30") {
  return renderHook(
    (props: { asOf: string }) => usePublicFilings({ asOf: props.asOf, busy: false, fetchAll }),
    { initialProps: { asOf } },
  );
}

async function chosen(view: () => PublicFilingsView) {
  act(() => {
    view().openPanel();
  });
  await waitFor(() => {
    expect(view().status?.available).toBe(true);
  });
  act(() => {
    view().changeQuery("CZR");
  });
  act(() => {
    view().search();
  });
  await waitFor(() => {
    expect(view().matches).toHaveLength(1);
  });
  const [match] = view().matches ?? [];
  if (!match) throw new Error("no match");
  act(() => {
    view().choose(match);
  });
}

describe("the SEC filings hook", () => {
  it("asks nothing until the panel is opened", () => {
    const paths = service();
    const { result } = mount(vi.fn(() => Promise.resolve(true)));
    expect(result.current.open).toBe(false);
    expect(paths).toEqual([]);
  });

  it("draws the fetched files the form says the draft holds", () => {
    service();
    const held: Held[] = [{ name: "SEC 10-Q 2026-10-27 czr-20260930.htm", filed: "2026-10-27" }];
    const { result } = renderHook(() =>
      usePublicFilings({
        asOf: "2026-11-30",
        busy: false,
        held,
        fetchAll: () => Promise.resolve(true),
      }),
    );
    expect(result.current.held).toEqual(held);
  });

  it("lists the filings for the as-of date shown, and again when it changes", async () => {
    const paths = service();
    const { result, rerender } = mount(vi.fn(() => Promise.resolve(true)));
    await chosen(() => result.current);
    await waitFor(() => {
      expect(result.current.listing?.as_of).toBe("2026-11-30");
    });
    expect([...result.current.selected]).toEqual([`f:${QUARTER}`]);
    rerender({ asOf: "2026-10-01" });
    await waitFor(() => {
      expect(result.current.listing?.as_of).toBe("2026-10-01");
    });
    expect(result.current.selected.size).toBe(0);
    const filter: FilingFilter = "all";
    act(() => {
      result.current.changeFilter(filter);
    });
    expect(result.current.filter).toBe("all");
    expect(paths).toEqual([
      `${BASE}/status`,
      `${BASE}/search?q=CZR`,
      `${BASE}/filings?cik=${CIK}&as_of=2026-11-30`,
      `${BASE}/filings?cik=${CIK}&as_of=2026-10-01`,
    ]);
  });

  it("hands the chosen document to the form and clears it from the selection once added", async () => {
    service();
    const fetchAll = vi.fn<FetchAll>((asks, report) => {
      for (const ask of asks) report(ask, { name: `SEC 10-Q 2026-10-27 ${ask.document}` });
      return Promise.resolve(true);
    });
    const { result } = mount(fetchAll);
    await chosen(() => result.current);
    await waitFor(() => {
      expect(result.current.listing).toBeDefined();
    });
    act(() => {
      result.current.add();
    });
    await waitFor(() => {
      expect(result.current.selected.size).toBe(0);
    });
    expect(fetchAll.mock.calls[0]?.[0]).toEqual([
      { cik: CIK, accession: QUARTER, document: "czr-20260930.htm", as_of: "2026-11-30" },
    ]);
    expect(result.current.outcomes).toEqual({
      [`d:${QUARTER}/czr-20260930.htm`]: { name: "SEC 10-Q 2026-10-27 czr-20260930.htm" },
    });
    expect(result.current.working).toBe("");
  });
});
