import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { RunProgress } from "./RunProgress";
import { CostRolePending, CostVisibility } from "./costVisibility";

const RUN_ID = "20261124-210000-01";
const NEW_RUN_ID = "20261124-220000-02";

const run = {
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
};
const preview = {
  run_id: RUN_ID,
  issuer_id: "northbridge",
  issuer_name: "Northbridge",
  as_of: "2025-03-31",
  pathway: "credit_snapshot",
  model: "gpt-5.4",
  effort: "medium",
  status: "failed",
  reason: "Draft rejected for CP-2.",
  accepted_modules: ["CP-0"],
  remaining_modules: ["CP-2"],
  ordered_modules: ["CP-0", "CP-2"],
  cap: "20",
  cap_ceiling: "30",
  previous_cap: "30",
  hold: "2.5",
  estimated_remaining: "6.25",
  estimate_note: "",
  previous_spent: "6.4",
  previous_unsettled: "0",
  prior: null,
  prior_choice: "auto",
  web_lookup: true,
  web_search: true,
  actor_locked: true,
  submitted_by: "Eric G",
  digest: "sha256:abc123",
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** The account's role, as ConnectedApp provides it: read pending, then an Admin. */
function Role({
  pending,
  admin,
  children,
}: {
  pending: boolean;
  admin: boolean;
  children: ReactNode;
}) {
  return (
    <CostVisibility.Provider value={admin}>
      <CostRolePending.Provider value={pending}>{children}</CostRolePending.Provider>
    </CostVisibility.Provider>
  );
}

it("an Admin's resume approval waits for the role read and then sends the cap shown", async () => {
  let posted: Headers | undefined;
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url =
        typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url === `/connected/activity/${RUN_ID}`) return Promise.resolve(Response.json(run));
      if (url === `/api/runs/${RUN_ID}/resume` && init?.method === "POST") {
        posted = new Headers(init.headers);
        return Promise.resolve(
          Response.json({
            run: NEW_RUN_ID,
            status: "queued",
            resumed_from: RUN_ID,
            retained_modules: [],
            cap: "20",
          }),
        );
      }
      if (url === `/api/runs/${RUN_ID}/resume`) return Promise.resolve(Response.json(preview));
      throw new Error(`Unexpected fetch ${url}`);
    }),
  );
  const onNavigate = vi.fn();
  const view = (pending: boolean, admin: boolean) => (
    <Role pending={pending} admin={admin}>
      <RunProgress id={RUN_ID} mode="live" onNavigate={onNavigate} />
    </Role>
  );
  const { rerender } = render(view(true, false));
  fireEvent.click(await screen.findByRole("button", { name: "Resume stopped run" }));
  const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
  fireEvent.click(await within(dialog).findByRole("checkbox"));
  const approve = within(dialog).getByRole("button", { name: "Approve and resume run" });
  expect(approve).toBeDisabled();
  expect(within(dialog).getByText(/Checking your account/)).toBeVisible();

  rerender(view(false, true));
  await waitFor(() => {
    expect(approve).toBeEnabled();
  });
  fireEvent.click(approve);
  await waitFor(() => {
    expect(onNavigate).toHaveBeenCalledWith(`/run/${NEW_RUN_ID}`);
  });
  expect(posted?.get("X-Shown-Cap")).toBe("20");
});
