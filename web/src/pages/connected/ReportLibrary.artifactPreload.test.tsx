// S15 stillness: an Evidence address that opens Audit records draws the run's file list in the
// same render as its tile, so the open block does not grow after first paint.
import { cleanup, render, screen, within } from "@testing-library/react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { preloadArtifactList, preloadedArtifactList } from "./report/artifactList";
import { ArtifactDownloads } from "./report/ArtifactDownloads";
import { ReportReader } from "./ReportLibrary";
import type { PublishedRun, Snapshot } from "./publishedReport";

const snapshotFor = (folder: string) =>
  ({
    catalogue: {
      real: [
        {
          id: folder,
          name: "Acme",
          issuer: "Acme",
          title: "",
          date: "",
          period: "FY2026",
          sector: "",
          metrics: {},
        },
      ],
    },
    workspace: {
      runs: {
        acmeKey: {
          folder,
          issuer: "Acme",
          asOf: "2026-11-16",
          period: "FY2026",
          pathway: "credit_snapshot",
          modules: {},
          evidence: {
            sources: [],
            unused: [],
            unrecorded: [],
            noSourcesModules: [],
            handoffs: [],
            downloads: [{ label: "HTML Model", path: "model.html" }],
            zip: null,
            record: { hashes: [], instructions: [], calls: [], cap: null },
          },
        } as unknown as PublishedRun,
      },
      outputs: {},
      handoffs: {},
      models: [],
    },
    chips: {},
  }) as unknown as Snapshot;

// The list cache is per module, so each test reads its own run folder.
const artifactsOf = (folder: string) => `/connected/artifacts/${folder}`;
const files = { files: [{ label: "HTML Model", href: "/files/model.html" }] };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

// The report's snapshot, the run's file list (or `listing`), and no run record behind the report.
function reply(folder: string, url: string, listing = Response.json(files)) {
  if (url === artifactsOf(folder)) return listing;
  if (url.startsWith("/connected/activity/"))
    return Response.json({ error: "unknown run" }, { status: 404 });
  return Response.json(snapshotFor(folder));
}

function serve(folder: string) {
  const fetch = vi.fn((url: string) => Promise.resolve(reply(folder, url)));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

it("draws the file list with its tile when the address opens Audit records", async () => {
  const fetch = serve("preload-open");
  window.history.replaceState(null, "", "/#evidence/record/files");
  render(<ReportReader id="preload-open" mode="synthetic" />);
  const tile = await screen.findByRole(
    "region",
    { name: /Model and calculation files/u },
    { timeout: 10_000 },
  );
  // Checked in the render that first draws the tile: no loading line, the list already there.
  expect(within(tile).queryByText("Loading the model and calculation files…")).toBeNull();
  expect(within(tile).getByRole("link", { name: "HTML Model" })).toBeInTheDocument();
  expect(fetch.mock.calls.filter(([url]) => url === artifactsOf("preload-open"))).toHaveLength(1);
});

it("does not request the file list for an Evidence address that keeps Audit records closed", async () => {
  const fetch = serve("preload-closed");
  window.history.replaceState(null, "", "/#evidence/audit");
  render(<ReportReader id="preload-closed" mode="synthetic" />);
  await screen.findByRole("button", { name: "Audit records" }, { timeout: 10_000 });
  expect(fetch.mock.calls.some(([url]) => url === artifactsOf("preload-closed"))).toBe(false);
});

it("opens the report when the preloaded list fails, and the block says the files could not be listed", async () => {
  const errors = vi.spyOn(console, "error").mockImplementation(() => {});
  const fetch = vi.fn((url: string) =>
    Promise.resolve(
      reply("preload-failed", url, Response.json({ error: "unreadable" }, { status: 500 })),
    ),
  );
  vi.stubGlobal("fetch", fetch);
  window.history.replaceState(null, "", "/#evidence/record/files");
  try {
    render(<ReportReader id="preload-failed" mode="synthetic" />);
    const tile = await screen.findByRole(
      "region",
      { name: /Model and calculation files/u },
      { timeout: 10_000 },
    );
    expect(
      await within(tile).findByText(
        "The original model and calculation files could not be listed.",
      ),
    ).toBeInTheDocument();
    expect(fetch.mock.calls.filter(([url]) => url === artifactsOf("preload-failed"))).toHaveLength(
      2,
    );
    expect(errors).toHaveBeenCalledWith(
      "Could not preload the run's model and calculation files",
      expect.any(Error),
    );
  } finally {
    errors.mockRestore();
  }
});

it("renders the report without blocking when artifact preloading stays pending", async () => {
  const fetch = vi.fn((url: string) => {
    if (url === artifactsOf("preload-nonblock")) {
      return new Promise<Response>(() => undefined);
    }
    return Promise.resolve(reply("preload-nonblock", url));
  });
  vi.stubGlobal("fetch", fetch);
  window.history.replaceState(null, "", "/#evidence/record/files");
  render(<ReportReader id="preload-nonblock" mode="synthetic" />);
  const tile = await screen.findByRole(
    "region",
    { name: /Model and calculation files/u },
    { timeout: 10_000 },
  );
  expect(within(tile).getByText("Loading the model and calculation files…")).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1, name: "Acme" })).toBeVisible();
});

it("aborts in-flight artifact preloading when the report reader unmounts", () => {
  const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
  let preloadSignal: AbortSignal | undefined;
  const fetch = vi.fn((url: string, init?: RequestInit) => {
    if (url === artifactsOf("preload-abort")) {
      preloadSignal = init?.signal ?? undefined;
      return new Promise<Response>(() => undefined);
    }
    return Promise.resolve(reply("preload-abort", url));
  });
  vi.stubGlobal("fetch", fetch);
  window.history.replaceState(null, "", "/#evidence/record/files");
  try {
    const view = render(<ReportReader id="preload-abort" mode="synthetic" />);
    expect(preloadSignal).toBeInstanceOf(AbortSignal);
    expect(preloadSignal?.aborted).toBe(false);
    view.unmount();
    expect(preloadSignal?.aborted).toBe(true);
    expect(errors).not.toHaveBeenCalled();
  } finally {
    errors.mockRestore();
  }
});

it("preserves verbatim folder cache keys and bounds cached runs to 20 entries", async () => {
  const fetch = vi.fn((url: string) =>
    Promise.resolve(
      Response.json({
        files: [{ label: "HTML Model", href: `/files/${url.split("/").pop() ?? "m"}.html` }],
      }),
    ),
  );
  vi.stubGlobal("fetch", fetch);
  await preloadArtifactList(" leading-trailing ");
  expect(fetch).toHaveBeenCalledWith("/connected/artifacts/%20leading-trailing%20", {
    signal: undefined,
  });
  expect(preloadedArtifactList(" leading-trailing ")).toEqual([
    { label: "HTML Model", href: "/files/%20leading-trailing%20.html" },
  ]);
  expect(preloadedArtifactList("leading-trailing")).toBeUndefined();

  for (let index = 0; index < 21; index += 1) {
    await preloadArtifactList(`lru-${String(index)}`);
  }
  expect(preloadedArtifactList("lru-0")).toBeUndefined();
  expect(preloadedArtifactList("lru-1")).toBeDefined();
  expect(preloadedArtifactList("lru-20")).toBeDefined();
});

it("draws the list in first paint when /artifacts answers 50 ms after the report", async () => {
  const folder = "preload-slow-50ms";
  const fetch = vi.fn((url: string) => {
    if (url === artifactsOf(folder)) {
      return new Promise<Response>((resolve) => {
        setTimeout(() => {
          resolve(Response.json(files));
        }, 50);
      });
    }
    return Promise.resolve(reply(folder, url));
  });
  vi.stubGlobal("fetch", fetch);
  window.history.replaceState(null, "", "/#evidence/record/files");
  render(<ReportReader id={folder} mode="synthetic" />);
  const tile = await screen.findByRole(
    "region",
    { name: /Model and calculation files/u },
    { timeout: 10_000 },
  );
  expect(within(tile).queryByText("Loading the model and calculation files…")).toBeNull();
  expect(within(tile).getByRole("link", { name: "HTML Model" })).toBeInTheDocument();
  expect(fetch.mock.calls.filter(([url]) => url === artifactsOf(folder))).toHaveLength(1);
});

it("renders after the preload grace window on a hung /artifacts response and reuses the in-flight request", async () => {
  const folder = "preload-hung-reuse";
  let answerList: ((response: Response) => void) | undefined;
  const fetch = vi.fn((url: string) => {
    if (url === artifactsOf(folder)) {
      return new Promise<Response>((resolve) => {
        answerList = resolve;
      });
    }
    return Promise.resolve(reply(folder, url));
  });
  vi.stubGlobal("fetch", fetch);
  window.history.replaceState(null, "", "/#evidence/record/files");
  render(<ReportReader id={folder} mode="synthetic" />);
  const tile = await screen.findByRole(
    "region",
    { name: /Model and calculation files/u },
    { timeout: 10_000 },
  );
  expect(within(tile).getByText("Loading the model and calculation files…")).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1, name: "Acme" })).toBeVisible();
  expect(fetch.mock.calls.filter(([url]) => url === artifactsOf(folder))).toHaveLength(1);

  answerList?.(Response.json(files));
  expect(await within(tile).findByRole("link", { name: "HTML Model" })).toBeInTheDocument();
  expect(within(tile).queryByText("Loading the model and calculation files…")).toBeNull();
  expect(fetch.mock.calls.filter(([url]) => url === artifactsOf(folder))).toHaveLength(1);
});

it("sends one request when the shared preload settles between the tile's commit and its effect", async () => {
  const folder = "preload-settles-before-effect";
  let answerList: ((response: Pick<Response, "ok" | "json">) => void) | undefined;
  const fetch = vi.fn<(url: string) => Promise<Pick<Response, "ok" | "json">>>(
    () =>
      new Promise((resolve) => {
        answerList = resolve;
      }),
  );
  vi.stubGlobal("fetch", fetch);
  const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
  const previousEnv = env.IS_REACT_ACT_ENVIRONMENT;
  env.IS_REACT_ACT_ENVIRONMENT = false;
  const host = document.createElement("div");
  document.body.append(host);
  // The tile's commit queues this callback as a microtask, ahead of the macrotask that runs the
  // tile's passive effect, so the request settles in between with only microtasks in the way.
  const observer = new MutationObserver(() => {
    if (!host.textContent.includes("Loading the model and calculation files…")) return;
    observer.disconnect();
    answerList?.({ ok: true, json: () => Promise.resolve(files) });
  });
  observer.observe(host, { childList: true, subtree: true });
  const root = createRoot(host);
  try {
    void preloadArtifactList(folder);
    root.render(<ArtifactDownloads folder={folder} />);
    expect(await screen.findByRole("link", { name: "HTML Model" })).toBeInTheDocument();
    expect(fetch.mock.calls.filter(([url]) => url === artifactsOf(folder))).toHaveLength(1);
  } finally {
    observer.disconnect();
    root.unmount();
    host.remove();
    env.IS_REACT_ACT_ENVIRONMENT = previousEnv;
  }
});
