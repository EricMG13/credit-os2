import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import UsersGovernanceTab from "./UsersGovernanceTab";

const admin = { id: 1, profile_type: "admin", display_name: "Ari Admin", email: "ari@example.org" };
const analyst = { id: 2, profile_type: "analyst", display_name: "Sam Analyst", email: "s@x.test" };
const grants = "/admin/api/users/feature-grants";
const deals = "/admin/api/users/deal-entitlements";
function stub(overrides: Record<string, () => Response> = {}) {
  const replies: Record<string, () => Response> = {
    "GET /auth/me": () => Response.json({ account: admin }),
    "GET /auth/accounts": () =>
      Response.json({
        accounts: [admin, analyst].map((row) => ({ ...row, disabled: false, state: "active" })),
      }),
    [`GET ${grants}`]: () =>
      Response.json({ grants: [{ user_id: 2, feature: "iq_research_notes", enabled: true }] }),
    [`GET ${deals}`]: () => Response.json({ deal_entitlements: [] }),
    ...overrides,
  };
  const fetchMock = vi.fn<typeof fetch>((path, init) => {
    if (typeof path !== "string") throw new Error("Expected a relative request path");
    const reply = replies[`${init?.method ?? "GET"} ${path}`];
    return Promise.resolve(reply ? reply() : Response.json({}, { status: 404 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
function press(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}
afterEach(() => {
  vi.unstubAllGlobals();
});

it("opens without fetching and shows the directory and grants after an explicit load", async () => {
  const fetch = stub();
  render(<UsersGovernanceTab />);
  press("Coverage owners");
  press("Accounts & invites");
  expect(fetch).not.toHaveBeenCalled();
  press("Load directory & governance");
  expect(await screen.findByText("Sam Analyst")).toBeVisible();
  expect(screen.getByRole("columnheader", { name: "Work email" })).toBeVisible();
  press("Access & entitlements");
  expect(screen.getByText("Enabled")).toBeVisible();
});

it.each([
  [501, "Not available on this server"],
  [409, "The server refused this change: grant changed."],
] as const)("requires an audit reason and reports the refusal (%i)", async (status, message) => {
  const fetchMock = stub({
    [`POST ${grants}`]: () => Response.json({ error: "grant changed" }, { status }),
  });
  render(<UsersGovernanceTab />);
  press("Access & entitlements");
  press("Load directory & governance");
  fireEvent.click(await screen.findByRole("button", { name: "Disable access" }));
  const confirmation = screen.getByRole("form", { name: "Confirm change" });
  expect(within(confirmation).getByText("Before · Enabled")).toBeVisible();
  expect(within(confirmation).getByText("After · Disabled")).toBeVisible();
  const reason = within(confirmation).getByRole("textbox", { name: /^Audit reason/ });
  fireEvent.change(reason, { target: { value: "  " } });
  fireEvent.submit(confirmation);
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  fireEvent.change(reason, { target: { value: " Rollout complete " } });
  fireEvent.submit(confirmation);
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(fetchMock.mock.lastCall?.[0]).toBe(grants);
  const body = fetchMock.mock.lastCall?.[1]?.body;
  const submitted: unknown = JSON.parse(typeof body === "string" ? body : "null");
  expect(submitted).toEqual({
    user_id: 2,
    before: true,
    enabled: false,
    feature: "iq_research_notes",
    reason: "Rollout complete",
  });
  expect(screen.queryByText("Change saved")).toBeNull();
});

it.each(["auth_required", "forbidden"])("shows permission refusal (%s)", async (error) => {
  const fetch = stub({ "GET /auth/me": () => Response.json({ error }, { status: 403 }) });
  render(<UsersGovernanceTab />);
  press("Load directory & governance");
  expect(await screen.findByRole("alert")).toHaveTextContent("Permission denied");
  expect(fetch).toHaveBeenCalledTimes(1);
});

it.each([
  ["Coverage owners", "Not available on this server"],
  ["Access & entitlements", "The request could not be completed"],
] as const)("withholds editing for unreadable %s", async (section, message) => {
  const rows = [{ issuer_id: "issuer-1", user_id: 2, clearance: "admin" }];
  stub({ [`GET ${deals}`]: () => Response.json({ deal_entitlements: rows }) });
  render(<UsersGovernanceTab />);
  press(section);
  press("Load directory & governance");
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(screen.queryByRole("button", { name: "Review change" })).toBeNull();
});
