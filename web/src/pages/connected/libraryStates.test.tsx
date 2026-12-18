import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";

const EMPTY = { catalogue: { real: [] }, workspace: { runs: {} } };
const ENTRY = {
  id: "alpha-2026-10",
  name: "Alpha Foods",
  issuer: "Alpha Foods",
  title: "Lite credit assessment",
  date: "2026-10-31",
  sector: "Food",
  period: "FY2026",
  metrics: {},
};
const FILLED = {
  catalogue: { real: [ENTRY] },
  workspace: {
    runs: { alpha: { folder: ENTRY.id, issuerKey: "alpha", pathway: "lite_credit_assessment" } },
  },
};

type Answer = () => Response;

/** Serves `/connected/library` from the answers in order, the last one again and again; counts requests. */
function serve(...answers: Answer[]) {
  const calls = { library: 0 };
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      if (path !== "/connected/library") throw new Error(`Unexpected request ${path}`);
      const answer = answers[Math.min(calls.library, answers.length - 1)];
      calls.library += 1;
      if (!answer) throw new Error("No answer given");
      return Promise.resolve(answer());
    }),
  );
  return calls;
}

const ok = (body: unknown) => () => Response.json(body);
const refused = () => Response.json({ error: "boom" }, { status: 500 });
const unreachable = () => {
  throw new TypeError("Failed to fetch");
};

// The page is a lazy chunk; load it once so the tests wait for the service, not the chunk.
beforeAll(async () => {
  await import("./LibraryIndex");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

function open() {
  render(<ConnectedApp path="/" mode="synthetic" />);
}

/** The empty state the page shows: its root holds the icon, the title, the sentence and the action. */
async function emptyState() {
  const title = await screen.findByRole("heading", { level: 2, name: "No reports yet" });
  const root = title.parentElement?.parentElement;
  if (!root) throw new Error("The empty state has no root");
  return root;
}

describe.each([
  ["an index with no report", ok(EMPTY)],
  ["no index at all", ok(null)],
])("a library with nothing in it (%s)", (_name, answer) => {
  it("is the empty state: icon, title, one sentence and the next action", async () => {
    serve(answer);
    open();
    const root = await emptyState();
    expect(root.querySelector("svg")).not.toBeNull();
    expect(within(root).getByText(/Reports appear here after they’re published/)).toBeVisible();
    expect(within(root).getAllByRole("link", { name: "Start run" })).toHaveLength(1);
    const start = within(root).getByRole("link", { name: "Start run" });
    expect(start).toHaveAttribute("href", "/start");
    // The one action on the page is the primary button, not an outline.
    expect(start.className).toContain("bg-brand-solid");
  });

  it("offers no filter or layout control, because there is nothing to filter", async () => {
    serve(answer);
    open();
    await emptyState();
    expect(screen.queryByRole("button", { name: /Sector L1/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Pathway/ })).toBeNull();
    expect(screen.queryByRole("searchbox", { name: "Search the library" })).toBeNull(); // G-19
  });
});

describe("a library with a report", () => {
  it("keeps its search and filter chips and draws no empty state", async () => {
    serve(ok(FILLED));
    open();
    // G-19: the issuer is a cell of the Library table, and each filter is a select menu.
    expect(await screen.findByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible();
    expect(screen.getByRole("button", { name: /Sector L1/ })).toBeVisible();
    expect(screen.getByRole("button", { name: /Pathway/ })).toBeVisible();
    expect(screen.getByRole("button", { name: /Period/ })).toBeVisible();
    expect(screen.queryByRole("button", { name: /State/ })).toBeNull(); // G-18
    expect(screen.getByRole("searchbox", { name: "Search the library" })).toBeVisible();
    expect(screen.queryByRole("radio")).toBeNull();
    expect(screen.queryByRole("heading", { name: "No reports yet" })).toBeNull();
    // G-19: the table draws no committee decision, so the list's decision note is gone.
    expect(screen.queryByText(/committee decision only with a recorded clearance/)).toBeNull();
    expect(screen.queryByText("1 issuer · 1 published")).toBeNull(); // G-18
  });

  it("keeps an unavailable saved filter explicit and clears back to an unfiltered library", async () => {
    window.history.replaceState(null, "", "/?sector=Mining&layout=list&pathway=Old+review");
    serve(ok(FILLED));
    open();

    const clear = await screen.findByRole("button", { name: "Clear filters" });
    expect(screen.queryByText("0 of 1 issuer match")).toBeNull(); // G-18
    // G-19: the filters are select menus; a saved choice the library lacks is named unavailable.
    expect(screen.getByRole("button", { name: /Sector L1/ })).toHaveTextContent(
      "Mining (unavailable)",
    );
    expect(screen.getByRole("button", { name: /Pathway/ })).toHaveTextContent(
      "Old review (unavailable)",
    );
    expect(
      screen.getByText("No issuers match these filters.").closest('[role="status"]'),
    ).not.toBeNull();

    fireEvent.click(clear);
    expect(screen.getByRole("searchbox", { name: "Search the library" })).toHaveFocus();
    expect(screen.getByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible(); // G-19
    expect(window.location.search).toBe("");
  });

  it("restores filters from the URL on browser Back (popstate)", async () => {
    const beta = {
      ...ENTRY,
      id: "beta-2026",
      name: "Beta Rail",
      issuer: "Beta Rail",
      sector: "Rail",
    };
    // G-19: Sector is the RV book's, not the run's, so the saved address filters by search.
    window.history.replaceState(null, "", "/?q=Alpha");
    serve(
      ok({
        catalogue: { real: [ENTRY, beta] },
        workspace: {
          runs: {
            ...FILLED.workspace.runs,
            beta: { folder: beta.id, issuerKey: "beta", pathway: "lite_credit_assessment" },
          },
        },
      }),
    );
    open();
    expect(await screen.findByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible(); // G-19
    act(() => {
      window.history.replaceState(null, "", "/?q=Beta");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(await screen.findByRole("rowheader", { name: /Beta Rail/ })).toBeVisible();
    expect(screen.queryByRole("rowheader", { name: /Alpha Foods/ })).toBeNull();
  });
});

describe("a library address", () => {
  it("clearing the filters leaves the address's other parameters alone", async () => {
    window.history.replaceState(null, "", "/?sector=Mining&ref=mail"); // G-18
    serve(ok(FILLED));
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Clear filters" }));
    expect(window.location.search).toBe("?ref=mail");
  });

  it("says an unpublished run has no report and links nothing for it", async () => {
    serve(
      ok({
        catalogue: { real: [ENTRY] },
        workspace: { runs: {} },
      }),
    );
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Status & schedule" }));
    const row = within(screen.getByRole("row", { name: /Alpha Foods/ }));
    expect(row.getByText("No report published")).toBeVisible();
    expect(row.queryByRole("link")).toBeNull();
  });

  it("keeps the preview reason on screen above its rows", async () => {
    serve(ok({ ...FILLED, preview: { reason: "Retained test record." } }));
    open();
    expect(await screen.findByText("Retained test record.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Status & schedule" }));
    expect(
      within(screen.getByRole("row", { name: /Alpha Foods/ })).getByText("Test preview"),
    ).toBeVisible();
  });
});

describe("a library that cannot be read", () => {
  it("says so in an alert with an icon and a Try again action, not a plain line", async () => {
    window.history.replaceState(null, "", "/?sector=Food");
    serve(refused);
    open();
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("The library could not be loaded")).toBeVisible();
    expect(alert.querySelector("svg")).not.toBeNull();
    expect(within(alert).getByRole("button", { name: "Try again" })).toBeVisible();
    expect(screen.queryByText("The published library could not be loaded.")).toBeNull();
    expect(screen.queryByText("No reports yet")).toBeNull();
    expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();
    expect(window.location.search).toBe("?sector=Food");
  });

  it("names a service that cannot be reached, never the browser's own word", async () => {
    serve(unreachable);
    open();
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("The service cannot be reached")).toBeVisible();
    expect(within(alert).getByRole("button", { name: "Try again" })).toBeVisible();
    expect(document.body).not.toHaveTextContent("Failed to fetch");
  });

  it("asks again on Try again, keeps the alert until the answer, then shows the library", async () => {
    const calls = serve(refused, ok(FILLED));
    open();
    const alert = await screen.findByRole("alert");
    expect(calls.library).toBe(1);
    await act(async () => {
      within(alert).getByRole("button", { name: "Try again" }).click();
      await Promise.resolve();
    });
    expect(await screen.findByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible(); // G-19
    expect(calls.library).toBe(2);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the alert when the second answer is a failure too", async () => {
    const calls = serve(refused, refused);
    open();
    const alert = await screen.findByRole("alert");
    await act(async () => {
      within(alert).getByRole("button", { name: "Try again" }).click();
      await Promise.resolve();
    });
    expect(calls.library).toBe(2);
    expect(screen.getByRole("alert")).toHaveTextContent("The library could not be loaded");
    expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
  });
});

describe("U12 Library recovery conditions", () => {
  /** Serves the library from `answers` in order, the last again; the Evidence Hub holds no documents. */
  function serveWithEvidence(...answers: (Answer | Promise<Response>)[]) {
    let reads = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) => {
        if (path.startsWith("/connected/library/evidence"))
          return Promise.resolve(Response.json({ totalCount: 0, documents: [] }));
        if (path !== "/connected/library") throw new Error(`Unexpected request ${path}`);
        const answer = answers[Math.min(reads, answers.length - 1)];
        reads += 1;
        if (!answer) throw new Error("No answer given");
        return typeof answer === "function" ? Promise.resolve(answer()) : answer;
      }),
    );
  }

  it("U12-L04 shows one failure and no earlier issuer rows once a later read of the library fails", async () => {
    serveWithEvidence(ok(FILLED), refused);
    open();
    expect(await screen.findByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "Evidence Hub" }));
    await screen.findByText(/Showing 0 of 0 documents/);
    fireEvent.click(screen.getByRole("tab", { name: "Issuers" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The library could not be loaded");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(screen.queryByRole("rowheader", { name: /Alpha Foods/ })).toBeNull();
  });

  it("U12-R02 announces one pending message while Try again is locked and the library is read again", async () => {
    let answer!: (reply: Response) => void;
    const second = new Promise<Response>((resolve) => {
      answer = resolve;
    });
    serveWithEvidence(refused, second);
    open();
    const alert = await screen.findByRole("alert");
    await act(async () => {
      within(alert).getByRole("button", { name: "Try again" }).click();
      await Promise.resolve();
    });
    expect(within(screen.getByRole("alert")).getByRole("button")).toBeDisabled();
    // One visible message, and it sits in the live region that announces it.
    const pending = screen.getAllByText(/Retrying/);
    expect(pending).toHaveLength(1);
    expect(pending[0]?.closest('[aria-live="polite"], [role="status"]')).not.toBeNull();
    await act(async () => {
      answer(Response.json(FILLED));
      await second;
    });
    expect(await screen.findByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible();
    expect(screen.queryByText(/Retrying/)).toBeNull();
  });
});
