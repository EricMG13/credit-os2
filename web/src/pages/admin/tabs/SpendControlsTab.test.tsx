import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import SpendControlsTab from "./SpendControlsTab";

const revealKey = "credit-os.admin.reveal-usd";
const totals = {
  settled_usd: "17.50",
  held_usd: "0.45",
  unknown_exposure_usd: "2.70",
  iq_budget_remaining_usd: "20.25",
  signal_budget_remaining_usd: "1.50",
};
const iq = { settled_usd: "3.100000000000000001", held_usd: "0.45", unknown_exposure_usd: "1.20" };
const cap = { pathway: "lite_credit_assessment", cap_usd: "20.00", ruled_ceiling_usd: "20" };
// Extended spend projection fixture for the P4-01 contract.
const details = {
  ...totals,
  settled_usd: "17.500000000000000001",
  by_service: {
    cpos: { settled_usd: "12.40", held_usd: "0", unknown_exposure_usd: "0" },
    iq,
    signal: { settled_usd: "2.00", held_usd: "0", unknown_exposure_usd: "1.50" },
  },
  by_analyst: [{ analyst_id: "2", analyst_name: "Ada", ...iq }],
  pathway_caps: [cap],
  unknown_iq_holds: [{ hold_id: "17", reserved_usd: "1.20", observed_usd: "0.22" }],
};

function stubFetch() {
  const fetch = vi.fn<typeof globalThis.fetch>();
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

function load() {
  fireEvent.click(screen.getByRole("button", { name: "Load spend and controls" }));
}

afterEach(() => {
  cleanup();
  window.sessionStorage.removeItem(revealKey);
  vi.unstubAllGlobals();
});

it("masks all amounts and unmounts the chart when USD is hidden, even after reveal", async () => {
  const fetch = stubFetch().mockResolvedValueOnce(Response.json(details));
  const { container, unmount } = render(<SpendControlsTab />);
  const hide = screen.getByRole("checkbox", { name: "Hide USD" });
  const amounts = /USD\s+\d|3\.100000000000000001|0\.22/u;
  expect(hide).toBeChecked();
  expect(hide).toBeEnabled();
  expect(fetch).not.toHaveBeenCalled();

  load();
  expect(await screen.findByText("USD chart masked while Hide USD is enabled")).toBeVisible();
  expect(container.innerHTML).not.toMatch(amounts);
  expect(container.querySelector(".recharts-responsive-container")).toBeNull();
  fireEvent.click(hide);
  expect(window.sessionStorage.getItem(revealKey)).toBe("true");
  expect(screen.getByText("USD 17.500000000000000001")).toBeVisible();
  expect(screen.getByText("USD 20.25")).toBeVisible();
  expect(screen.getAllByText("USD 3.100000000000000001")).toHaveLength(2);
  expect(screen.getByText("USD 0.22")).toBeVisible();
  expect(container.querySelector(".recharts-responsive-container")).toBeInTheDocument();
  expect(document.getElementById("recharts_measurement_span")).not.toBeNull();
  fireEvent.click(hide);
  expect(container.querySelector(".recharts-responsive-container")).toBeNull();
  expect(document.getElementById("recharts_measurement_span")).toBeNull();
  expect(container.innerHTML).not.toMatch(amounts);
  expect(document.body.innerHTML).not.toMatch(amounts);
  fireEvent.click(hide);
  unmount();
  render(<SpendControlsTab />);
  expect(screen.getByRole("checkbox", { name: "Hide USD" })).not.toBeChecked();
});

it.each([
  ["auth_required", /sign-in must be enabled/i],
  ["forbidden", /only authenticated admins/i],
])("explains a %s refusal and retries through the spend route", async (error, message) => {
  const fetch = stubFetch()
    .mockResolvedValueOnce(Response.json({ error }, { status: 403 }))
    .mockResolvedValueOnce(Response.json(totals));
  render(<SpendControlsTab />);
  load();
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("USD chart masked while Hide USD is enabled")).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("Current caps and ruled ceilings are unavailable.")).toBeVisible();
  expect(screen.getByText("Exact USD settlement is not available yet.")).toBeVisible();
  expect(screen.getByRole("link", { name: "Settle by percentage in IQ Admin" })).toHaveAttribute(
    "href",
    "/iq/admin",
  );
  expect(fetch.mock.calls.map(([path]) => path)).toEqual(["/admin/api/spend", "/admin/api/spend"]);
});

it.each([
  [200, 200],
  [200, 401],
  [200, 403],
  [401, 200],
  [403, 200],
])("handles cap PUT %i and spend refresh %i", async (status, refreshStatus) => {
  const nextCap = "15.000000000000000001";
  const updated = { ...details, pathway_caps: [{ ...cap, cap_usd: nextCap }] };
  const fetch = stubFetch()
    .mockResolvedValueOnce(Response.json(details))
    .mockResolvedValueOnce(
      status === 200
        ? Response.json({ updated: true })
        : Response.json({ error: "forbidden" }, { status }),
    )
    .mockResolvedValueOnce(
      refreshStatus === 200
        ? Response.json(updated)
        : Response.json({ error: "forbidden" }, { status: refreshStatus }),
    );
  render(<SpendControlsTab />);
  load();
  await screen.findByText("USD chart masked while Hide USD is enabled");
  const hide = screen.getByRole("checkbox", { name: "Hide USD" });
  fireEvent.click(hide);
  const name = "Edit cap for Lite credit assessment";
  fireEvent.click(screen.getByRole("button", { name }));
  const form = screen.getByRole("form", { name });
  const input = screen.getByRole("textbox", { name: "New cap in USD" });
  fireEvent.change(input, { target: { value: "20.000000000000000001" } });
  fireEvent.submit(form);
  expect(screen.getByRole("alert")).toHaveTextContent("the ruled ceiling");
  fireEvent.change(input, { target: { value: nextCap } });
  fireEvent.submit(form);
  expect(screen.getByRole("alert")).toHaveTextContent("Enter a reason");
  fireEvent.change(screen.getByRole("textbox", { name: "Reason" }), {
    target: { value: "Desk risk limit" },
  });
  fireEvent.submit(form);
  expect(screen.getByText(`New cap USD ${nextCap}`)).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(1);

  fireEvent.click(hide);
  expect(screen.queryByRole("form", { name })).toBeNull();
  expect(screen.queryByText(`New cap USD ${nextCap}`)).toBeNull();
  fireEvent.click(hide);
  fireEvent.submit(screen.getByRole("form", { name }));

  if (status === 200 && refreshStatus === 200) {
    expect(await screen.findByText(`USD ${nextCap}`)).toBeVisible();
    expect(screen.getByText("Cap update saved.")).toBeVisible();
  } else {
    const refused = status === 200 ? refreshStatus : status;
    const message = refused === 401 ? /sign in as an admin/i : /only authenticated admins/i;
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.queryByText("Cap update saved.")).toBeNull();
    expect(screen.queryByRole("form", { name })).toBeNull();
    expect(document.body.innerHTML).not.toMatch(/USD\s+\d/u);
  }
  expect(fetch).toHaveBeenCalledTimes(status === 200 ? 3 : 2);
  expect(fetch).toHaveBeenNthCalledWith(2, "/admin/api/caps/lite_credit_assessment", {
    cache: "no-store",
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: '{"cap_usd":"15.000000000000000001","reason":"Desk risk limit"}',
  });
});
