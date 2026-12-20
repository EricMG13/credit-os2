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
const CZR = { cik: CIK, ticker: "CZR", name: "Caesars Entertainment, Inc." };
const ROUTES: Record<string, unknown> = {
  [`${BASE}/status`]: { available: true, message: "Filings are fetched from the SEC." },
  [`${BASE}/search?q=CZR`]: { matches: [CZR] },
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

const SECOND_ACCESSION = "0001590895-26-000034";
const secondRow = {
  ...row,
  accession: SECOND_ACCESSION,
  document: "czr-20260630.htm",
  preselected: false,
};
const docsBody = (accession: string, document: string) => ({
  accession,
  form: "10-Q",
  filed: "2026-10-27",
  documents: [
    {
      document,
      type: "10-Q",
      description: "10-Q",
      size: 1200,
      release: false,
      debt: false,
    },
  ],
});

type Deferred<T> = {
  promise: Promise<T>;
  resolve: (value: T) => void;
  reject: (reason?: unknown) => void;
};

function deferred<T>(): Deferred<T> {
  let resolve: (value: T) => void = () => {
    throw new Error("deferred resolve uninitialized");
  };
  let reject: (reason?: unknown) => void = () => {
    throw new Error("deferred reject uninitialized");
  };
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

type Call = { path: string; signal: AbortSignal | null | undefined; response: Deferred<Response> };

function recordedFetch(handler: (call: Call) => boolean, rows: unknown[] = [row]) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string, init?: RequestInit) => {
      const response = deferred<Response>();
      const call: Call = { path, signal: init?.signal, response };
      calls.push(call);
      if (handler(call)) return response.promise;
      if (path === `${BASE}/filings?cik=${CIK}&as_of=2026-11-30`) {
        return Promise.resolve(Response.json(listing("2026-11-30", rows)));
      }
      if (path.includes("/documents?")) {
        return Promise.resolve(Response.json(docsBody(QUARTER, "czr-20260930.htm")));
      }
      const body = ROUTES[path];
      return Promise.resolve(
        body === undefined
          ? Response.json({ error: `unknown path ${path}` }, { status: 404 })
          : Response.json(body),
      );
    }),
  );
  return calls;
}

function signalFor(calls: readonly Call[], match: string, index = 0) {
  const call = calls.filter((entry) => entry.path.includes(match))[index];
  if (!call) throw new Error(`missing call: ${match} [${String(index)}]`);
  if (!call.signal) throw new Error(`missing AbortSignal: ${match} [${String(index)}]`);
  return { call, signal: call.signal };
}

async function waitForListing(view: () => PublicFilingsView, asOf = "2026-11-30") {
  await waitFor(() => {
    expect(view().listing?.as_of).toBe(asOf);
  });
}

async function startReloadWithPendingDoc() {
  const calls = recordedFetch(
    (call) => call.path.includes("as_of=2026-10-01") || call.path.includes("/documents?"),
  );
  const mounted = mount(vi.fn<FetchAll>(() => Promise.resolve(true)));
  await chosen(() => mounted.result.current);
  await waitForListing(() => mounted.result.current);
  mounted.rerender({ asOf: "2026-10-01" });
  expect(mounted.result.current.working).toBe("Listing the filings…");
  const reload = signalFor(calls, "as_of=2026-10-01");
  act(() => {
    mounted.result.current.toggleDocuments(QUARTER);
  });
  const pendingDoc = signalFor(calls, "/documents?");
  expect(pendingDoc.signal.aborted).toBe(false);
  expect(mounted.result.current.documents[QUARTER]?.state).toBe("loading");
  return { result: mounted.result, reload, pendingDoc };
}

async function flush() {
  await act(async () => {
    for (let tick = 0; tick < 8; tick += 1) {
      await Promise.resolve();
    }
  });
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

  it("issues distinct AbortSignals for concurrent document loads", async () => {
    const calls = recordedFetch((call) => call.path.includes("/documents?"), [row, secondRow]);
    const { result } = mount(vi.fn<FetchAll>(() => Promise.resolve(true)));
    await chosen(() => result.current);
    await waitForListing(() => result.current);
    expect(result.current.listing?.rows).toHaveLength(2);
    act(() => {
      result.current.toggleDocuments(QUARTER);
      result.current.toggleDocuments(SECOND_ACCESSION);
    });
    const first = signalFor(calls, `accession=${QUARTER}`);
    const second = signalFor(calls, `accession=${SECOND_ACCESSION}`);
    expect(first.signal).not.toBe(second.signal);
    expect(first.signal.aborted).toBe(false);
    expect(second.signal.aborted).toBe(false);
    expect(result.current.documents[QUARTER]?.state).toBe("loading");
    expect(result.current.documents[SECOND_ACCESSION]?.state).toBe("loading");

    const secondBody = docsBody(SECOND_ACCESSION, "czr-20260630.htm");
    const firstBody = docsBody(QUARTER, "czr-20260930.htm");
    act(() => {
      second.call.response.resolve(Response.json(secondBody));
    });
    await waitFor(() => {
      expect(result.current.documents[SECOND_ACCESSION]).toEqual({
        state: "loaded",
        listing: secondBody,
      });
    });
    expect(first.signal.aborted).toBe(false);
    act(() => {
      first.call.response.resolve(Response.json(firstBody));
    });
    await waitFor(() => {
      expect(result.current.documents[QUARTER]).toEqual({
        state: "loaded",
        listing: firstBody,
      });
    });
  });

  it("aborts doc loads on valid -> invalid -> same valid as-of without wedging", async () => {
    const calls = recordedFetch((call) => call.path.includes("/documents?"), [row, secondRow]);
    const { result, rerender } = mount(vi.fn<FetchAll>(() => Promise.resolve(true)));
    await chosen(() => result.current);
    await waitForListing(() => result.current);
    expect(result.current.listing?.rows).toHaveLength(2);
    act(() => {
      result.current.toggleDocuments(QUARTER);
      result.current.toggleDocuments(SECOND_ACCESSION);
    });
    const first = signalFor(calls, `accession=${QUARTER}`);
    const second = signalFor(calls, `accession=${SECOND_ACCESSION}`);
    expect(result.current.documents[QUARTER]?.state).toBe("loading");
    expect(result.current.documents[SECOND_ACCESSION]?.state).toBe("loading");

    rerender({ asOf: "" });
    expect(first.signal.aborted).toBe(true);
    expect(second.signal.aborted).toBe(true);
    expect(result.current.documents[QUARTER]).toBeUndefined();
    expect(result.current.documents[SECOND_ACCESSION]).toBeUndefined();

    act(() => {
      first.call.response.resolve(Response.json(docsBody(QUARTER, "stale.htm")));
      second.call.response.reject(new DOMException("aborted", "AbortError"));
    });
    await flush();
    expect(result.current.documents[QUARTER]).toBeUndefined();
    expect(result.current.documents[SECOND_ACCESSION]).toBeUndefined();

    rerender({ asOf: "2026-11-30" });
    await waitFor(() => {
      expect(calls.filter((call) => call.path.includes("/filings?"))).toHaveLength(2);
      expect(result.current.working).toBe("");
      expect(result.current.expanded.size).toBe(0);
    });
    act(() => {
      result.current.toggleDocuments(QUARTER);
    });
    const reloaded = signalFor(calls, `accession=${QUARTER}`, 1);
    expect(reloaded.signal).not.toBe(first.signal);
    expect(reloaded.signal.aborted).toBe(false);
    const freshBody = docsBody(QUARTER, "fresh.htm");
    act(() => {
      reloaded.call.response.resolve(Response.json(freshBody));
    });
    await waitFor(() => {
      expect(result.current.documents[QUARTER]).toEqual({
        state: "loaded",
        listing: freshBody,
      });
    });
  });

  it("aborts search and resets prior state on choose with invalid as-of", async () => {
    let searchCount = 0;
    const calls = recordedFetch((call) => {
      if (call.path.includes("/search?")) {
        searchCount += 1;
        return searchCount === 2;
      }
      return false;
    });
    const { result, rerender } = mount(vi.fn<FetchAll>(() => Promise.resolve(true)));
    await chosen(() => result.current);
    await waitForListing(() => result.current);
    act(() => {
      result.current.changeFilter("all");
      result.current.toggleDocuments(QUARTER);
    });
    await waitFor(() => {
      expect(result.current.documents[QUARTER]?.state).toBe("loaded");
    });

    rerender({ asOf: "" });
    act(() => {
      result.current.search();
    });
    const secondSearch = signalFor(calls, "/search?", 1);
    expect(secondSearch.signal.aborted).toBe(false);
    expect(result.current.working).toBe("Searching…");

    const nextMatch = { cik: "0001234567", ticker: "ALT", name: "Alternate Co." };
    act(() => {
      result.current.choose(nextMatch);
    });
    expect(secondSearch.signal.aborted).toBe(true);
    expect(result.current.working).toBe("");
    expect(result.current.progress).toBeUndefined();
    expect(result.current.registrant).toEqual(nextMatch);
    expect(result.current.matches).toBeUndefined();
    expect(result.current.listing).toBeUndefined();
    expect(result.current.selected.size).toBe(0);
    expect(result.current.documents).toEqual({});
    expect(result.current.expanded.size).toBe(0);
    expect(result.current.outcomes).toEqual({});
    expect(result.current.result).toBe("");
    expect(result.current.problem).toBe("");
    expect(result.current.filter).toBe("suggested");

    act(() => {
      secondSearch.call.response.resolve(
        Response.json({
          matches: [{ cik: "0009999999", ticker: "LATE", name: "Late Match" }],
        }),
      );
    });
    await flush();
    expect(result.current.matches).toBeUndefined();
    expect(result.current.working).toBe("");
    expect(result.current.problem).toBe("");
  });

  it("aborts earnings doc load when changeRegistrant interrupts addSelected", async () => {
    const earningsRow = {
      ...row,
      form: "8-K",
      document: "",
      description: "Earnings release",
      release: true,
      agreements: false,
      preselected: true,
    };
    const calls = recordedFetch((call) => call.path.includes("/documents?"), [earningsRow]);
    const fetchAll = vi.fn<FetchAll>(() => Promise.resolve(true));
    const { result } = mount(fetchAll);
    await chosen(() => result.current);
    await waitForListing(() => result.current);
    act(() => {
      result.current.add();
    });
    await waitFor(() => {
      expect(calls.filter((call) => call.path.includes("/documents?"))).toHaveLength(1);
    });
    const doc = signalFor(calls, "/documents?");
    expect(doc.signal.aborted).toBe(false);
    expect(result.current.working).toBe("Listing the earnings releases…");

    act(() => {
      result.current.changeRegistrant();
    });
    expect(doc.signal.aborted).toBe(true);
    expect(result.current.working).toBe("");
    expect(result.current.progress).toBeUndefined();
    expect(result.current.registrant).toBeUndefined();
    expect(result.current.listing).toBeUndefined();

    act(() => {
      doc.call.response.resolve(
        Response.json({
          accession: QUARTER,
          form: "8-K",
          filed: "2026-10-27",
          documents: [
            {
              document: "ex99-1.htm",
              type: "EX-99.1",
              description: "Earnings release",
              size: 500,
              release: true,
              debt: false,
            },
          ],
        }),
      );
    });
    await flush();
    expect(fetchAll).not.toHaveBeenCalled();
    expect(result.current.documents).toEqual({});
    expect(result.current.working).toBe("");
    expect(result.current.progress).toBeUndefined();
    expect(result.current.problem).toBe("");
    expect(result.current.result).toBe("");
  });

  it("ignores late fetchAll callbacks and finally writes after changeRegistrant", async () => {
    const nextMatch = { cik: "0001234567", ticker: "ALT", name: "Alternate Co." };
    recordedFetch((call) => call.path.includes(`cik=${nextMatch.cik}`));
    const pendingFetch = deferred<boolean>();
    const reports: ((ask: PublicAsk, outcome: Outcome) => void)[] = [];
    const fetchAll = vi.fn<FetchAll>((_asks, report) => {
      reports.push(report);
      return pendingFetch.promise;
    });
    const { result } = mount(fetchAll);
    await chosen(() => result.current);
    await waitForListing(() => result.current);
    act(() => {
      result.current.add();
    });
    expect(result.current.working).toBe("Fetching from the SEC…");
    expect(result.current.progress).toEqual({ done: 0, total: 1 });
    const ask = fetchAll.mock.calls[0]?.[0][0];
    const report = reports[0];
    if (!ask || !report) throw new Error("missing fetchAll invocation");

    act(() => {
      result.current.changeRegistrant();
    });
    expect(result.current.working).toBe("");
    expect(result.current.progress).toBeUndefined();
    expect(result.current.registrant).toBeUndefined();
    expect(result.current.listing).toBeUndefined();
    expect(result.current.outcomes).toEqual({});

    act(() => {
      result.current.choose(nextMatch);
    });
    expect(result.current.working).toBe("Listing the filings…");

    act(() => {
      report(ask, { name: `SEC 10-Q 2026-10-27 ${ask.document}` });
      pendingFetch.resolve(true);
    });
    await flush();
    expect(result.current.working).toBe("Listing the filings…");
    expect(result.current.progress).toBeUndefined();
    expect(result.current.outcomes).toEqual({});
    expect(result.current.result).toBe("");
    expect(result.current.problem).toBe("");
    expect(result.current.selected.size).toBe(0);
  });

  it("aborts pending search when as-of transitions from invalid to valid", async () => {
    let searchCount = 0;
    const calls = recordedFetch((call) => {
      if (call.path.includes("/search?")) {
        searchCount += 1;
        return searchCount === 2;
      }
      return call.path.includes("/filings?");
    });
    const { result, rerender } = mount(
      vi.fn<FetchAll>(() => Promise.resolve(true)),
      "",
    );
    await chosen(() => result.current);
    expect(result.current.listing).toBeUndefined();
    expect(result.current.working).toBe("");

    act(() => {
      result.current.search();
    });
    const secondSearch = signalFor(calls, "/search?", 1);
    expect(secondSearch.signal.aborted).toBe(false);
    expect(result.current.working).toBe("Searching…");

    rerender({ asOf: "2026-11-30" });
    expect(secondSearch.signal.aborted).toBe(true);
    expect(result.current.working).toBe("Listing the filings…");
    expect(signalFor(calls, "/filings?").signal.aborted).toBe(false);

    act(() => {
      secondSearch.call.response.resolve(
        Response.json({
          matches: [{ cik: "0009999999", ticker: "LATE", name: "Late Match" }],
        }),
      );
    });
    await flush();
    expect(result.current.working).toBe("Listing the filings…");
    expect(result.current.matches).toBeUndefined();
    expect(result.current.problem).toBe("");
  });

  it("aborts doc loads started while filings reload and drops late settlement", async () => {
    const { result, reload, pendingDoc } = await startReloadWithPendingDoc();
    act(() => {
      reload.call.response.resolve(Response.json(listing("2026-10-01", [])));
    });
    await waitForListing(() => result.current, "2026-10-01");
    expect(pendingDoc.signal.aborted).toBe(true);
    act(() => {
      pendingDoc.call.response.resolve(Response.json(docsBody(QUARTER, "stale.htm")));
    });
    await flush();
    expect(result.current.documents).toEqual({});
  });

  it("aborts doc loads and drops loading state when filings reload fails", async () => {
    const { result, reload, pendingDoc } = await startReloadWithPendingDoc();
    act(() => {
      reload.call.response.resolve(
        Response.json({ error: "Service unavailable." }, { status: 503 }),
      );
    });
    await waitFor(() => {
      expect(result.current.listing).toBeUndefined();
      expect(result.current.working).toBe("");
    });
    expect(pendingDoc.signal.aborted).toBe(true);
    expect(result.current.documents).toEqual({});
    expect(result.current.problem).toBe("The filings could not be listed. Service unavailable.");
    act(() => {
      pendingDoc.call.response.resolve(Response.json(docsBody(QUARTER, "stale.htm")));
    });
    await flush();
    expect(result.current.documents).toEqual({});
  });

  it("reloads filings when choosing the same registrant CIK again", async () => {
    let filingsCount = 0;
    const calls = recordedFetch((call) => {
      if (call.path.includes("/filings?")) {
        filingsCount += 1;
        return filingsCount === 2;
      }
      return false;
    });
    const { result } = mount(vi.fn<FetchAll>(() => Promise.resolve(true)));
    await chosen(() => result.current);
    await waitForListing(() => result.current);

    act(() => {
      result.current.choose({ ...CZR });
    });
    const reloaded = signalFor(calls, "/filings?", 1);
    expect(reloaded.signal.aborted).toBe(false);
    expect(result.current.listing).toBeUndefined();
    expect(result.current.working).toBe("Listing the filings…");

    act(() => {
      reloaded.call.response.resolve(Response.json(listing("2026-11-30", [row])));
    });
    await waitForListing(() => result.current);
    expect(result.current.working).toBe("");
  });

  it("aborts in-flight filings, documents, and search signals on unmount", async () => {
    const cases = [
      {
        match: "/filings?",
        late: () => Response.json(listing("2026-11-30", [row])),
        start: async (view: () => PublicFilingsView) => {
          await chosen(view);
          await waitFor(() => {
            expect(view().working).toBe("Listing the filings…");
          });
        },
      },
      {
        match: "/documents?",
        late: () => Response.json(docsBody(QUARTER, "czr-20260930.htm")),
        start: async (view: () => PublicFilingsView) => {
          await chosen(view);
          await waitForListing(view);
          act(() => {
            view().toggleDocuments(QUARTER);
          });
        },
      },
      {
        match: "/search?",
        late: () => Response.json({ matches: [] }),
        start: async (view: () => PublicFilingsView) => {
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
        },
      },
    ];
    for (const item of cases) {
      const calls = recordedFetch((call) => call.path.includes(item.match));
      const mounted = mount(vi.fn<FetchAll>(() => Promise.resolve(true)));
      await item.start(() => mounted.result.current);
      const pending = signalFor(calls, item.match);
      expect(pending.signal.aborted).toBe(false);
      mounted.unmount();
      expect(pending.signal.aborted).toBe(true);
      act(() => {
        pending.call.response.resolve(item.late());
      });
      await flush();
    }
  });
});
