// Audit E-SH-11: a 401 on a connected page's data request shows the session-ended card in the
// page region, rail drawn, no load-error alert. Texts come from SPEC-targets.md (SH-067).
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { sessionEndedStore } from "./api";
import { ConnectedApp } from "./ConnectedApp";

const ACCOUNT = { id: 7, display_name: "Ada L", profile_type: "admin" };
const ENDED = { name: "Your session has ended" };

/** `/auth/me` answers the account; every other `/connected/` read answers `answer`. */
function serve(options: { local?: boolean; status?: number; unreachable?: boolean } = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
      if (path === "/auth/me")
        return Promise.resolve(
          Response.json({ account: { ...ACCOUNT, ...(options.local ? { local: true } : {}) } }),
        );
      if (options.unreachable) return Promise.reject(new TypeError("Failed to fetch"));
      if (path.startsWith("/connected/"))
        return Promise.resolve(
          Response.json({ error: "sign in first" }, { status: options.status ?? 401 }),
        );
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
    expect(screen.getByRole("link", { name: "Sign in again" })).toHaveAttribute(
      "href",
      "/auth/start",
    );
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("navigation", { name: "Areas" })).toBeVisible();
  });

  it.each(PAGES)("%s in local work-PC mode offers Reload, no link to /auth/start", async (path) => {
    serve({ local: true });
    render(<ConnectedApp path={path} mode="live" signIn />);
    expect(await screen.findByRole("heading", ENDED)).toBeVisible();
    expect(await screen.findByRole("button", { name: "Reload" })).toBeVisible();
    expect(screen.getByText(/signs in automatically/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "Sign in again" })).toBeNull();
    expect(document.querySelector('a[href="/auth/start"]')).toBeNull();
    expect(screen.getByRole("navigation", { name: "Areas" })).toBeVisible();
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
