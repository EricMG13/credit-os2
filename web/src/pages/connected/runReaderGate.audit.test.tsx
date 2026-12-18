import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunActivity } from "./RunActivity";
import { RunProgress } from "./RunProgress";

const RUN_ID = "20261124-210000-01";
const NEW_RUN_ID = "20261124-220000-02";

function setSignIn(on: boolean) {
  for (const old of document.head.querySelectorAll('meta[name="credit-os-sign-in"]')) old.remove();
  if (on)
    document.head.insertAdjacentHTML("beforeend", '<meta name="credit-os-sign-in" content="on">');
}

const activity = (over: Record<string, unknown> = {}) => ({
  updated: "2026-11-24T21:05:00Z",
  held: "",
  unreadable: 0,
  runs: [],
  ended: [],
  ended_total: 0,
  ...over,
});

const endedRow = (over: Record<string, unknown> = {}) => ({
  id: RUN_ID,
  issuer_name: "Northbridge",
  pathway: "credit_snapshot",
  status: "failed",
  reason: "Stopped at CP-2.",
  ended_at: "2026-11-24T21:05:00Z",
  submitted_by: "Eric G",
  ...over,
});

const run = (over: Record<string, unknown> = {}) => ({
  id: RUN_ID,
  status: "failed",
  issuer_name: "Northbridge",
  as_of: "2025-03-31",
  pathway: "credit_snapshot",
  modules: [
    ["CP-0", "done"],
    ["CP-2", "stopped"],
  ],
  cap: "30",
  spent: "6.4",
  settled_spent: "5.2",
  held: "1.2",
  started_at: "2026-11-24T21:00:00Z",
  ended_at: "2026-11-24T21:05:00Z",
  observed_at: "2026-11-24T21:05:00Z",
  stopped_by: "checker",
  reason: "Draft rejected for CP-2.",
  events: [],
  resumable: true,
  ...over,
});

type Access = "reader" | "preparer" | "fails" | "never";

function stub(access: Access, routes: Record<string, unknown>) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url =
        typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url === "/connected/context") {
        if (access === "never") return new Promise<Response>(() => undefined);
        if (access === "fails") return Promise.resolve(new Response("{}", { status: 500 }));
        return Promise.resolve(
          Response.json({
            run: { as_of: "2026-11-24", pathway: "credit_snapshot", case_kind: "credit" },
            identity: { issuer_name: "", issuer_id: "" },
            run_access: { can_prepare: access === "preparer", analyst_name: "Casey" },
          }),
        );
      }
      if (url in routes) return Promise.resolve(Response.json(routes[url]));
      throw new Error(`Unexpected fetch ${url}`);
    }),
  );
}

afterEach(() => {
  cleanup();
  setSignIn(false);
  vi.unstubAllGlobals();
});

describe("E-RN-01 empty Run activity card", () => {
  // RunActivity also reads completed reports; an empty card needs that read to succeed empty.
  const empty = { "/connected/activity": activity(), "/connected/reports": { reports: [] } };
  it("Reader: no Start run button, Open the library stays", async () => {
    setSignIn(true);
    stub("reader", empty);
    render(<RunActivity mode="live" />);
    await screen.findByText("No run in progress");
    await waitFor(() => {
      expect(screen.getByRole("link", { name: "Open the library" })).toBeVisible();
    });
    expect(screen.queryByRole("link", { name: "Start run" })).toBeNull();
  });
  it("hidden while the profile loads and when the context read fails", async () => {
    setSignIn(true);
    stub("never", empty);
    const first = render(<RunActivity mode="live" />);
    await screen.findByText("No run in progress");
    expect(screen.queryByRole("link", { name: "Start run" })).toBeNull();
    first.unmount();
    stub("fails", empty);
    render(<RunActivity mode="live" />);
    await screen.findByText("No run in progress");
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole("link", { name: "Start run" })).toBeNull();
  });
  it("Analyst sees the button; so does sign-in off", async () => {
    setSignIn(true);
    stub("preparer", empty);
    const first = render(<RunActivity mode="live" />);
    expect(await screen.findByRole("link", { name: "Start run" })).toBeVisible();
    first.unmount();
    setSignIn(false);
    stub("reader", empty);
    render(<RunActivity mode="live" />);
    expect(await screen.findByRole("link", { name: "Start run" })).toBeVisible();
  });
});

describe("E-RN-06 Start new run from these files", () => {
  const ended = activity({
    ended: [
      endedRow({ id: "plain", issuer_name: "Plain Co", resumable: true }),
      endedRow({
        id: "ended-active",
        issuer_name: "Active Co",
        resumable: true,
        active_resume: NEW_RUN_ID,
      }),
    ],
    ended_total: 2,
  });
  it("Reader sees none, including on a row with an active resume; Open resumed run stays", async () => {
    setSignIn(true);
    stub("reader", { "/connected/activity": ended });
    render(<RunActivity mode="live" />);
    await screen.findByRole("link", { name: "Active Co" });
    expect(screen.getByRole("link", { name: "Open resumed run" })).toBeVisible();
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole("link", { name: "Start new run from these files" })).toBeNull();
  });
  it("Analyst sees it on both rows", async () => {
    setSignIn(true);
    stub("preparer", { "/connected/activity": ended });
    render(<RunActivity mode="live" />);
    await waitFor(() => {
      expect(screen.getAllByRole("link", { name: "Start new run from these files" })).toHaveLength(
        2,
      );
    });
  });
});

describe("E-RN-07 Use this run's inputs", () => {
  const routes = { [`/connected/activity/${RUN_ID}`]: run() };
  it("Reader sees no button on an ended run page", async () => {
    setSignIn(true);
    stub("reader", routes);
    render(<RunProgress id={RUN_ID} mode="live" />);
    await screen.findByRole("alert");
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole("link", { name: "Use this run's inputs" })).toBeNull();
  });
  it("hidden while the profile loads", async () => {
    setSignIn(true);
    stub("never", routes);
    render(<RunProgress id={RUN_ID} mode="live" />);
    await screen.findByRole("alert");
    expect(screen.queryByRole("link", { name: "Use this run's inputs" })).toBeNull();
  });
  it("Analyst sees it", async () => {
    setSignIn(true);
    stub("preparer", routes);
    render(<RunProgress id={RUN_ID} mode="live" />);
    expect(await screen.findByRole("link", { name: "Use this run's inputs" })).toBeVisible();
  });
});
