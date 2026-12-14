import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportLibrary } from "./LibraryIndex";
import type { LibraryReply } from "./libraryTable/adapter";
import { usePinnedIssuers } from "./usePinnedIssuers";

type Watchlist = NonNullable<LibraryReply["watchlists"]>[number];

const name = "Pinned issuers";
const endpoint = "/connected/watchlists";
const primary = list("primary", ["alpha", "common"], 3);
const duplicate = list("duplicate", ["beta", "common"], 2);

function list(id: string, items: string[], revision?: number): Watchlist {
  return { id, name, kind: "issuers", items, revision };
}

function serve(...replies: (Response | Promise<Response>)[]) {
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    const reply = replies.shift();
    if (!reply) throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    return reply;
  });
  vi.stubGlobal("fetch", fetcher);
  return () =>
    fetcher.mock.calls.map(([url, init]) => [
      init?.method ?? "GET",
      url,
      ...(typeof init?.body === "string" ? [JSON.parse(init.body) as unknown] : []),
    ]);
}

function problem(status: number, error: string, message: string) {
  return Response.json({ error, message }, { status });
}

function put(id: string, items: string[], revision: number) {
  return ["PUT", `${endpoint}/${id}`, { name, kind: "issuers", items, shared: false, revision }];
}

function openPins(watchlists: Watchlist[]) {
  return renderHook(() => usePinnedIssuers({ watchlists, preview: false, readOnly: false }));
}

function deferredReply() {
  let resolve!: (reply: Response) => void;
  const promise = new Promise<Response>((respond) => {
    resolve = respond;
  });
  return { promise, resolve };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

it("shows confirmed pins from every matching list in one Library filter option", () => {
  const calls = serve();
  const third = list("third", ["delta", "alpha"], 1);
  const otherLists: Watchlist[] = [
    { ...list("shared", ["shared"], 1), shared: true },
    { ...list("desk", ["desk"], 1), deskDefault: true },
    { ...list("preset", ["preset"], 1), preset: true },
    { ...list("instruments", ["instruments"], 1), kind: "instruments" },
    { ...list("other", ["other"], 1), name: "Other issuers" },
  ];
  const { result } = openPins([
    ...otherLists.slice(0, 1),
    { ...primary, issuerKeys: primary.items },
    ...otherLists.slice(1),
    duplicate,
    third,
  ]);
  const merged = ["alpha", "common", "beta", "delta"];
  expect(result.current.pinnedKeys).toEqual(merged);
  expect(result.current.isPinned("beta")).toBe(true);
  expect(result.current.watchlists?.map(({ id }) => id)).toEqual([
    "shared",
    "primary",
    "desk",
    "preset",
    "instruments",
    "other",
  ]);
  const option = result.current.watchlists?.find(({ id }) => id === primary.id);
  expect(option?.issuerKeys ?? option?.items).toEqual(merged);
  expect(calls()).toEqual([]);
});

it("saves the merged membership before removing duplicates and tolerates an already removed list", async () => {
  const saved = list("primary", ["new", "alpha", "common", "beta", "delta"], 4);
  const write = deferredReply();
  const calls = serve(
    write.promise,
    problem(404, "not_found", "Watchlist not found."),
    Response.json({ deleted: "third" }),
  );
  const { result } = openPins([primary, duplicate, list("third", ["delta"], 1)]);

  let pending: Promise<boolean> | undefined;
  act(() => {
    pending = result.current.pin("new");
  });
  expect(calls()).toEqual([put("primary", saved.items, 3)]);
  await act(async () => {
    write.resolve(Response.json(saved));
    expect(await pending).toBe(true);
  });
  expect(calls()).toEqual([
    put("primary", saved.items, 3),
    ["DELETE", `${endpoint}/duplicate`],
    ["DELETE", `${endpoint}/third`],
  ]);
  expect(result.current.watchlists).toEqual([saved]);
  expect(result.current.error).toBeNull();
});

it.each(["missing revision", "revision conflict"])(
  "reapplies an unpin from a duplicate after loading the latest lists on %s",
  async (reason) => {
    const latest = list("replacement", ["gamma", "common"], 5);
    const saved = list("replacement", ["gamma", "common", "alpha", "delta"], 6);
    const tries =
      reason === "revision conflict"
        ? [problem(409, "revision_conflict", "Watchlist changed.")]
        : [];
    const calls = serve(
      ...tries,
      Response.json({
        watchlists: [latest, list("duplicate", ["beta", "alpha", "delta"], 3)],
      }),
      Response.json(saved),
      Response.json({ deleted: "duplicate" }),
    );
    const { result } = openPins([
      reason === "missing revision" ? { ...primary, revision: undefined } : primary,
      duplicate,
    ]);
    await act(async () => {
      expect(await result.current.toggle("beta")).toBe(true);
    });
    expect(calls()).toEqual([
      ...(tries.length ? [put("primary", ["alpha", "common"], 3)] : []),
      ["GET", endpoint],
      put("replacement", saved.items, 5),
      ["DELETE", `${endpoint}/duplicate`],
    ]);
    expect(result.current.pinnedKeys).toEqual(saved.items);
    expect(result.current.watchlists).toEqual([saved]);
  },
);

it("keeps a confirmed save when duplicate cleanup fails and tries every duplicate", async () => {
  const saved = list("primary", ["alpha", "common", "delta"], 4);
  const calls = serve(
    Response.json(saved),
    problem(500, "internal_error", "Could not delete watchlist."),
    Response.json({ deleted: "third" }),
  );
  const { result } = openPins([primary, duplicate, list("third", ["delta"], 1)]);
  await act(async () => {
    expect(await result.current.unpin("beta")).toBe(true);
  });
  expect(calls()).toEqual([
    put("primary", saved.items, 3),
    ["DELETE", `${endpoint}/duplicate`],
    ["DELETE", `${endpoint}/third`],
  ]);
  expect(result.current.pinnedKeys).toEqual(saved.items);
  expect(result.current.watchlists).toEqual([saved]);
  expect(result.current.error).toMatch(/duplicate/i);
  expect(result.current.pending).toBe(false);
});

it("keeps action callbacks stable when the parent rerenders with the same collection", () => {
  const { result, rerender } = openPins([primary, duplicate]);
  const before = result.current;
  rerender();
  for (const action of ["isPinned", "pin", "unpin", "toggle", "clearError"] as const) {
    expect(result.current[action]).toBe(before[action]);
  }
});

function library() {
  const catalogue = ["Alpha Foods", "Beta Rail", "Gamma Oil"].map((issuerName) => {
    const issuer = issuerName.slice(0, issuerName.indexOf(" ")).toLowerCase();
    return {
      id: `${issuer}-run`,
      name: issuerName,
      issuer,
      title: "Full credit assessment",
      date: "2026-11-30",
      sector: "",
      period: "FY2026",
      metrics: {},
    };
  });
  return {
    catalogue: { real: catalogue },
    workspace: {
      runs: Object.fromEntries(
        catalogue.map(({ id, issuer }) => [
          issuer,
          {
            folder: id,
            issuerKey: issuer,
            pathway: "full_credit_assessment",
            publicationVerified: true,
            publishedAt: "2026-12-01T09:00:00Z",
          },
        ]),
      ),
    },
    rv: { desk: "configured", issuers: {} },
    watchlists: [primary, duplicate],
  };
}

it("preserves confirmed Library filter membership while an unpin is pending and after failure", async () => {
  const write = deferredReply();
  const calls = serve(Response.json(library()), write.promise);
  render(<ReportLibrary />);
  fireEvent.click(await screen.findByRole("button", { name: /Watchlist/ }));
  const option = await screen.findByRole("option", { name });
  fireEvent.click(option);

  expect(screen.getByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible();
  expect(screen.getByRole("rowheader", { name: /Beta Rail/ })).toBeVisible();
  expect(screen.queryByRole("rowheader", { name: /Gamma Oil/ })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Unpin Beta Rail" }));
  const pending = screen.getByRole("button", { name: "Pin Beta Rail" });
  expect(pending).toHaveAttribute("aria-disabled", "true");
  expect(pending).toHaveAttribute("aria-pressed", "false");
  expect(screen.getByRole("rowheader", { name: /Beta Rail/ })).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
  fireEvent.click(pending);
  expect(calls()).toEqual([["GET", "/connected/library"], put("primary", ["alpha", "common"], 3)]);

  await act(async () => {
    write.resolve(problem(500, "internal_error", "The watchlist store could not write."));
    await write.promise;
  });
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The watchlist store could not write.",
  );
  expect(screen.getByRole("button", { name: "Unpin Beta Rail" })).toHaveAttribute(
    "aria-disabled",
    "false",
  );
  expect(screen.getByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible();
  expect(screen.getByRole("rowheader", { name: /Beta Rail/ })).toBeVisible();
  expect(screen.queryByRole("rowheader", { name: /Gamma Oil/ })).toBeNull();
  expect(calls()).toEqual([["GET", "/connected/library"], put("primary", ["alpha", "common"], 3)]);
});
