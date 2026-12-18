import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { pathwayName } from "./api";
import { ConnectedApp } from "./ConnectedApp";

const live = (over: Record<string, unknown> = {}) => ({
  id: "20261117-000000-01",
  issuer_name: "Alpha",
  pathway: "credit_snapshot",
  status: "running",
  reason: "",
  submitted_by: "",
  started_at: "2026-11-17T07:00:00Z",
  name_differs: false,
  stalled: false,
  files: 2,
  modules: [
    ["CP-0", "done"],
    ["CP-1", "running"],
    ["Report", "waiting"],
  ],
  ...over,
});
const stopped = (over: Record<string, unknown> = {}) => ({
  id: "20261117-000000-01",
  issuer_name: "Alpha",
  pathway: "credit_snapshot",
  status: "failed",
  reason: "",
  ended_at: "2026-11-17T08:00:04Z",
  submitted_by: "",
  ...over,
});
const list = (runs: unknown[], ended: unknown[] = [], updated = "2026-11-17T08:00:00Z") => ({
  updated,
  held: "",
  unreadable: 0,
  runs,
  ended,
  ended_total: ended.length,
});

type Answer = () => Response;
const ok = (body: unknown) => () => Response.json(body);
const refused = () => Response.json({ error: "boom" }, { status: 500 });

/** Serves `/connected/activity` from the answers in order, the last one again and again. */
function serve(...answers: Answer[]) {
  serveLists(answers, [ok({ reports: [] })]);
}

function serveLists(activity: Answer[], reports: Answer[]) {
  let calls = 0;
  let reportCalls = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      if (path === "/connected/reports") {
        const answer = reports[Math.min(reportCalls, reports.length - 1)];
        reportCalls += 1;
        if (!answer) throw new Error("No report answer given");
        return Promise.resolve(answer());
      }
      if (path !== "/connected/activity") throw new Error(`Unexpected request ${path}`);
      const answer = activity[Math.min(calls, activity.length - 1)];
      calls += 1;
      if (!answer) throw new Error("No answer given");
      return Promise.resolve(answer());
    }),
  );
}

/** Moves the fake clock on and lets the page's promises settle inside act. */
async function wait(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function open() {
  render(<ConnectedApp path="/runs" mode="synthetic" />);
  return wait(50);
}

// The page is a lazy chunk; load it once, on the real clock, so the fake clock never waits for it.
beforeAll(async () => {
  await import("./RunActivity");
});

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["setTimeout", "clearTimeout", "Date", "requestAnimationFrame", "cancelAnimationFrame"],
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("a poll that fails", () => {
  it("warns when completed runs are unavailable even when the activity endpoint is healthy", async () => {
    serveLists([ok(list([]))], [refused, ok({ reports: [] })]);
    await open();

    expect(screen.getByRole("alert")).toHaveTextContent("Completed runs could not be loaded");
    expect(screen.queryByText("No run in progress")).toBeNull();
    await wait(5000);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("No run in progress")).toBeVisible();
  });

  it("keeps completed run links on a malformed refresh and clears the warning after recovery", async () => {
    const completed = {
      id: "20261116-000000-01",
      issuer: "Beta",
      asOf: "2026-11-15",
      pathway: "credit_snapshot",
    };
    serveLists(
      [ok(list([live()]))],
      [ok({ reports: [completed] }), ok({ reports: [{}] }), ok({ reports: [] })],
    );
    await open();
    const details = () =>
      within(screen.getByRole("region", { name: "Completed" })).getByRole("link", {
        name: /Run details/,
      });
    expect(details()).toHaveAttribute("href", `/run/${completed.id}`);
    await wait(5000);
    expect(screen.getByRole("alert")).toHaveTextContent("Completed runs could not be loaded");
    expect(details()).toHaveAttribute("href", `/run/${completed.id}`);
    expect(screen.getByRole("link", { name: "Alpha" })).toBeVisible();
    await wait(5000);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("region", { name: "Completed" })).toBeNull();
  });

  it("on the first read is an alert with a way to the library, not the empty state", async () => {
    serve(refused);
    await open();
    const alert = screen.getByRole("alert");
    expect(within(alert).getByText("Run activity could not be read")).toBeVisible();
    expect(within(alert).getByText(/This page retries every few seconds/)).toBeVisible();
    expect(within(alert).getByRole("link", { name: "Open the library" })).toHaveAttribute(
      "href",
      "/",
    );
    expect(alert.querySelector("svg")).not.toBeNull();
    expect(screen.queryByRole("heading", { name: "Run activity could not be read" })).toBeNull();
    expect(screen.queryByText("No run in progress")).toBeNull();
  });

  it("after a good read keeps the list and the counts, and says it could not refresh", async () => {
    serve(ok(list([live()])), refused, ok(list([live()])));
    await open();
    await wait(5000);
    expect(screen.getByRole("link", { name: "Alpha" })).toBeVisible();
    expect(screen.getByText("Running", { selector: "dt" }).nextElementSibling).toHaveTextContent(
      "1",
    );
    expect(screen.getByText("Updated 17 Nov 2026, 08:00 UTC")).toBeVisible();
    const alert = screen.getByRole("alert");
    expect(within(alert).getByText("Run activity could not be refreshed")).toBeVisible();
    expect(alert).toHaveTextContent("Showing the list from 17 Nov 2026, 08:00 UTC");
    expect(within(alert).getByRole("link", { name: "Open the library" })).toBeVisible();
    await wait(5000);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("link", { name: "Alpha" })).toBeVisible();
  });

  it("reads an answer without a list as a failed read, not as an empty list", async () => {
    serve(ok(list([live()])), ok({ updated: "2026-11-17T08:00:05Z", held: "" }));
    await open();
    await wait(5000);
    expect(screen.getByRole("alert")).toHaveTextContent("Run activity could not be refreshed");
    expect(screen.getByRole("link", { name: "Alpha" })).toBeVisible();
    expect(screen.queryByText("No run in progress")).toBeNull();
  });

  it("keeps polling after a malformed ended list while a run has focus", async () => {
    serve(
      ok({ ...list([live()]), ended: undefined }),
      ok({ ...list([]), ended: {} }),
      ok(list([], [stopped()])),
    );
    await open();
    const link = screen.getByRole("link", { name: "Alpha" });
    act(() => {
      link.focus();
    });

    await wait(5000);
    expect(screen.getByRole("alert")).toHaveTextContent("Run activity could not be refreshed");
    expect(link).toHaveFocus();

    await wait(5000);
    await wait(32);
    expect(screen.queryByRole("alert")).toBeNull();
    const ended = screen.getByRole("region", { name: "Ended without a report" });
    expect(within(ended).getByRole("link", { name: "Alpha" })).toHaveFocus();
  });
});

describe("the lists of waiting and ended runs", () => {
  it("follows a focused waiting row to the same run in Running", async () => {
    const queued = live({ status: "queued" });
    const other = live({ id: "20261117-000000-02", issuer_name: "Beta", status: "queued" });
    serve(ok(list([queued, other])), ok(list([live(), other])));
    await open();
    const waiting = screen.getByRole("region", { name: "Waiting" });
    const row = within(waiting).getByRole("link", { name: "Alpha" });
    act(() => {
      row.focus();
    });
    expect(row).toHaveFocus();

    await wait(5000);
    await wait(32);
    expect(
      within(screen.getByRole("region", { name: "Running" })).getByRole("link", {
        name: "Alpha",
      }),
    ).toHaveFocus();
    expect(within(waiting).getByRole("link", { name: "Beta" })).toBeVisible();
  });

  it("preserves a reader's focus outside the lists across a poll", async () => {
    serve(ok(list([live({ status: "queued" })])), ok(list([live()])));
    await open();
    const start = screen.getByRole("link", { name: "Start run" });
    act(() => {
      start.focus();
    });
    await wait(5000);
    await wait(32);
    expect(start).toHaveFocus();
  });

  it("leaves focus on another control if the reader moved there during the refresh", async () => {
    serve(ok(list([live({ status: "queued" })])), ok(list([live()])));
    await open();
    const row = within(screen.getByRole("region", { name: "Waiting" })).getByRole("link", {
      name: "Alpha",
    });
    act(() => {
      row.focus();
    });
    await wait(5000);
    const start = screen.getByRole("link", { name: "Start run" });
    act(() => {
      start.focus();
    });
    await wait(32);
    expect(start).toHaveFocus();
  });

  it("keeps a keyboard target when the focused run leaves the activity", async () => {
    serve(ok(list([live()])), ok(list([])));
    await open();
    act(() => {
      screen.getByRole("link", { name: "Alpha" }).focus();
    });
    await wait(5000);
    await wait(32);
    expect(screen.getByRole("region", { name: "Runs" })).toHaveFocus();
  });

  it("are not cut off by a panel that hides overflow", async () => {
    serve(
      ok(
        list(
          [live(), live({ id: "20261117-000000-02", issuer_name: "Beta", status: "queued" })],
          [stopped({ id: "20261110-000000-03", issuer_name: "Gamma" })],
        ),
      ),
    );
    await open();
    for (const [name, issuer] of [
      ["Waiting", "Beta"],
      ["Ended without a report", "Gamma"],
    ] as const) {
      const group = screen.getByRole("region", { name }).closest("[data-run-group]");
      for (
        let node = screen.getByRole("link", { name: issuer }).parentElement;
        node && node !== group;
        node = node.parentElement
      )
        expect(node.className, `${name}: ${node.className}`).not.toMatch(/overflow-hidden/);
    }
  });
});

it("U20-06 uses the same order for the run counts and their displayed groups", async () => {
  const completed = {
    id: "20261116-000000-01",
    issuer: "Beta",
    asOf: "2026-11-15",
    pathway: "credit_snapshot",
  };
  const activity = {
    ...list(
      [live(), live({ id: "20261117-000001-02", issuer_name: "Waiting credit", status: "queued" })],
      [stopped({ id: "20261117-000002-03", issuer_name: "Ended credit" })],
    ),
    ended_total: 24,
  };
  serveLists([ok(activity)], [ok({ reports: [completed] })]);
  await open();
  const order = ["Running", "Ended without a report", "Completed", "Waiting"];
  const runs = within(screen.getByRole("region", { name: /^Runs$/u }));
  const terms = runs.getAllByRole("term");
  expect(terms.map((term) => term.textContent)).toEqual(order);
  expect(terms.map((term) => term.nextElementSibling?.textContent)).toEqual(["1", "24", "1", "1"]);
  const groups = order.map((name) =>
    runs.getByRole("region", { name: new RegExp("^" + name + "$") }),
  );
  for (const [index, current] of groups.entries()) {
    const next = groups[index + 1];
    if (next)
      expect(current.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  }
  expect(
    within(runs.getByRole("region", { name: "Completed" })).getByRole("link", {
      name: /Run details/,
    }),
  ).toHaveAttribute("href", "/run/20261116-000000-01");
});

it("U20-06 uses one announcement and no duplicate unknown card on a first read refusal", async () => {
  serve(refused);
  await open();
  const alert = screen.getByRole("alert");
  expect(alert).toHaveTextContent("Run activity could not be read");
  expect(within(alert).getByRole("link", { name: "Open the library" })).toHaveAttribute(
    "href",
    "/",
  );
  expect(screen.queryByRole("region", { name: /^Runs unknown$/u })).toBeNull();
  expect(screen.queryByText("No run in progress")).toBeNull();
});

it("U20-06 leads a running row's badges with its state, ahead of the pathway", async () => {
  serve(ok(list([live()])));
  await open();
  const running = screen.getByRole("region", { name: "Running" });
  const row = within(running).getByRole("link", { name: "Alpha" }).closest("li") as HTMLElement;
  const text = row.textContent;
  const pathway = text.indexOf(pathwayName("credit_snapshot"));
  expect(pathway).toBeGreaterThan(-1);
  const state = text.indexOf("Running");
  expect(state).toBeGreaterThan(-1);
  expect(state).toBeLessThan(pathway);
});
