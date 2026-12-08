// F5 (C-b1b round 1): ConnectedApp feeds the role to the run page: only an Admin (or sign-in off)
// is shown a run's cap and spend (spec 6.3, C1, C8).
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";

const RUN = {
  id: "20261124-210000-01",
  status: "running",
  issuer_name: "Northbridge",
  as_of: "2025-03-31",
  pathway: "credit_snapshot",
  modules: [
    ["CP-0", "done"],
    ["CP-1", "running"],
    ["Report", "waiting"],
  ],
  cap: "30",
  spent: "8.38",
  settled_spent: "7.31",
  held: "1.07",
  started_at: "2026-11-24T21:00:00Z",
  observed_at: "2026-11-24T21:05:00Z",
  events: [],
};
const pathOf = (input: RequestInfo | URL) =>
  typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function serve(me: "analyst" | "admin" | "reader" | "pending" | "fail") {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  vi.stubGlobal("fetch", (input: RequestInfo | URL) => {
    const path = pathOf(input);
    if (path === "/auth/me") {
      if (me === "pending") return new Promise<Response>(() => undefined);
      if (me === "fail") return Promise.resolve(new Response("x", { status: 500 }));
      return Promise.resolve(
        Response.json({ account: { id: 7, display_name: "Ada L", profile_type: me } }),
      );
    }
    if (path === `/connected/activity/${RUN.id}`) return Promise.resolve(Response.json(RUN));
    return Promise.resolve(new Response(null, { status: 404 }));
  });
}

it.each(["analyst", "reader", "pending", "fail"] as const)(
  "signed in as %s: no spend block",
  async (me) => {
    serve(me);
    const { container } = render(<ConnectedApp path={`/run/${RUN.id}`} mode="live" signIn />);
    await screen.findByText("Module pipeline");
    await new Promise((r) => setTimeout(r, 50));
    for (const text of ["Spend against the cap", "8.38", "7.31", "1.07", "Cap usage"])
      expect(container.textContent).not.toContain(text);
  },
);

it("signed in as admin: spend block", async () => {
  serve("admin");
  render(<ConnectedApp path={`/run/${RUN.id}`} mode="live" signIn />);
  expect(await screen.findByText("Spend against the cap")).toBeVisible();
});

it("sign-in off: spend block (S-C1)", async () => {
  serve("analyst");
  render(<ConnectedApp path={`/run/${RUN.id}`} mode="live" />);
  expect(await screen.findByText("Spend against the cap")).toBeVisible();
});
