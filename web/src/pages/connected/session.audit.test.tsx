// Audit E-SH-11: a 401 on a connected page's data request shows the session-ended card in the
// page region, rail drawn, no load-error alert. Texts come from SPEC-targets.md (SH-067).
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { sessionEndedStore, watchSessionEnd } from "./api";
import { ConnectedApp } from "./ConnectedApp";

const ENDED = { name: "Your session has ended" };

/**
 * The real service's answers once the session has ended: `/auth/me` is 401 as well as every other
 * read (the gate refuses before routing), and local work-PC mode says so in the 401 body.
 */
function serve(options: { local?: boolean; status?: number; unreachable?: boolean } = {}) {
  const refusal = { error: "sign in first", ...(options.local ? { mode: "local" } : {}) };
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
      if (options.unreachable) return Promise.reject(new TypeError("Failed to fetch"));
      if (path.startsWith("/connected/") || path === "/auth/me")
        return Promise.resolve(Response.json(refusal, { status: options.status ?? 401 }));
      return Promise.resolve(new Response(null, { status: 404 }));
    }),
  );
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
}

afterEach(() => {
  cleanup();
  sessionEndedStore.reset();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const PAGES = [
  "/",
  "/coverage",
  "/runs",
  "/run/20261117-000000-01",
  "/report/x",
  "/settings",
  "/admin",
];

describe("a 401 with sign-in on", () => {
  it.each(PAGES)("%s shows the session-ended card with a link that exists", async (path) => {
    serve();
    render(<ConnectedApp path={path} mode="live" signIn />);
    expect(await screen.findByRole("heading", ENDED)).toBeVisible();
    expect(screen.getByRole("link", { name: "Sign in again" })).toHaveAttribute("href", "/sign-in");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("navigation", { name: "Areas" })).toBeVisible();
  });

  it.each(PAGES)("%s in local work-PC mode offers Reload, no link to /sign-in", async (path) => {
    serve({ local: true });
    render(<ConnectedApp path={path} mode="live" signIn />);
    expect(await screen.findByRole("heading", ENDED)).toBeVisible();
    expect(await screen.findByRole("button", { name: "Reload" })).toBeVisible();
    expect(screen.getByText(/signs in automatically/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "Sign in again" })).toBeNull();
    expect(document.querySelector('a[href="/sign-in"]')).toBeNull();
    expect(screen.getByRole("navigation", { name: "Areas" })).toBeVisible();
  });
});

describe("the flag after the session is valid again", () => {
  it("clears when a restored page re-reads the account, so the card goes", async () => {
    serve();
    render(<ConnectedApp path="/runs" mode="live" signIn />);
    expect(await screen.findByRole("heading", ENDED)).toBeVisible();
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
        return Promise.resolve(
          path === "/auth/me"
            ? Response.json({ account: { id: 7, display_name: "Ada L", profile_type: "admin" } })
            : Response.json({ notifications: [], unread: 0 }),
        );
      }),
    );
    const restored = new Event("pageshow") as PageTransitionEvent;
    Object.defineProperty(restored, "persisted", { value: true });
    act(() => {
      window.dispatchEvent(restored);
    });
    await waitFor(() => {
      expect(screen.queryByRole("heading", ENDED)).toBeNull();
    });
  });
});

describe("what keeps its present handling", () => {
  it.each([
    ["a 401 with sign-in off", { status: 401 }, false],
    ["a 403 reply", { status: 403 }, true],
    ["a 404 reply", { status: 404 }, true],
    ["a 500 reply", { status: 500 }, true],
    ["a request that never reached the service", { unreachable: true }, true],
  ])("%s shows the load-error alert, not the session-ended card", async (_name, answer, signIn) => {
    serve(answer);
    render(<ConnectedApp path="/runs" mode="live" signIn={signIn} />);
    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeVisible();
    });
    expect(screen.queryByRole("heading", ENDED)).toBeNull();
  });
});

describe("the 401 watch (T0.4 R1, R2)", () => {
  it("ignores a 401 from another origin", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response("{}", { status: 401 }))),
    );
    watchSessionEnd();
    await globalThis.fetch("https://thirdparty.example/api/x");
    expect(sessionEndedStore.snapshot()).toBe(false);
  });

  it("keeps local once a concurrent 401 named it, even when a later 401 is not JSON", async () => {
    let n = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          ++n === 1
            ? Response.json({ mode: "local" }, { status: 401 })
            : new Response("<html>", { status: 401 }),
        ),
      ),
    );
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    watchSessionEnd();
    await Promise.all([globalThis.fetch("/connected/a"), globalThis.fetch("/connected/b")]);
    expect(sessionEndedStore.local()).toBe(true);
  });
});

describe("U12-R01 session recovery stands alone", () => {
  it.each([
    ["hosted", {}],
    ["local work-PC", { local: true }],
  ])("%s 401 on /runs draws no Start run beside the recovery", async (_mode, answer) => {
    serve(answer);
    render(<ConnectedApp path="/runs" mode="live" signIn />);
    expect(await screen.findByRole("heading", ENDED)).toBeVisible();
    expect(screen.queryAllByRole("link", { name: /Start run/ })).toHaveLength(0);
    expect(document.querySelector('a[href="/start"]')).toBeNull();
    expect(screen.getByRole("navigation", { name: "Areas" })).toBeVisible();
  });
});
