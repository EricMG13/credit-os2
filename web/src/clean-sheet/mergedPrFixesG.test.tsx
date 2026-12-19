import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AdminConsole } from "./AdminConsole";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("treats an absent copilot_models as an empty map, not an unreadable context", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const path =
        typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
      if (path !== "/connected/context")
        return Promise.resolve(new Response(null, { status: 404 }));
      return Promise.resolve(
        Response.json({
          run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
          identity: { issuer_name: "", issuer_id: "" },
          submission_caps_usd: { credit_snapshot: "30" },
          run_access: { can_prepare: true, analyst_name: "Eric G" },
        }),
      );
    }),
  );
  render(<AdminConsole mode="live" readOnly={false} signIn signal={false} />);
  expect(await screen.findByText(/Default service model routing is active/)).toBeVisible();
  expect(screen.queryByText("Runtime context could not be loaded")).toBeNull();
});
