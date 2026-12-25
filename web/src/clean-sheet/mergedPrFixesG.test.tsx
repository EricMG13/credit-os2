import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { resetIqCapabilityForTests } from "../pages/connected/iq/api";
import { AdminConsole } from "./AdminConsole";

afterEach(() => {
  cleanup();
  resetIqCapabilityForTests();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function stubContext(extra: Record<string, unknown> = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const path =
        typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
      if (path === "/auth/me")
        return Promise.resolve(
          Response.json({ account: { id: 1, display_name: "Eric G", profile_type: "admin" } }),
        );
      if (path === "/connected/iq/unmatched")
        return Promise.resolve(new Response(null, { status: 404 }));
      if (path !== "/connected/context") throw new Error(`Unexpected request ${path}`);
      return Promise.resolve(
        Response.json({
          run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
          identity: { issuer_name: "", issuer_id: "" },
          submission_caps_usd: { credit_snapshot: "30" },
          run_access: { can_prepare: true, analyst_name: "Eric G" },
          ...extra,
        }),
      );
    }),
  );
}

it("treats an absent copilot_models as an empty map, not an unreadable context", async () => {
  const warn = vi.spyOn(console, "warn");
  stubContext();
  render(<AdminConsole mode="live" readOnly={false} signIn signal={false} />);
  expect(await screen.findByText(/Default service model routing is active/)).toBeVisible();
  expect(screen.queryByText("Runtime context could not be loaded")).toBeNull();
  expect(await screen.findByText(/Use the Account menu/)).toBeVisible();
  expect(screen.queryByText("Your account could not be loaded.")).toBeNull();
  await waitFor(() => {
    expect(fetch).toHaveBeenCalledWith("/connected/iq/unmatched", expect.anything());
  });
  expect(warn).not.toHaveBeenCalled();
});

it("rejects explicit copilot_models: null instead of coercing it to an empty map", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  stubContext({ copilot_models: null });
  render(<AdminConsole mode="live" readOnly={false} signIn signal={false} />);
  expect(await screen.findByText("Runtime context could not be loaded")).toBeVisible();
  expect(screen.queryByText(/Default service model routing is active/)).toBeNull();
});
