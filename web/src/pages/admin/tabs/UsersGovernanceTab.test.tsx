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

const rosterPath = "/admin/api/desk-roster";
const defaultsPath = "/admin/api/desk-defaults";
const at = "2026-12-30T12:00:00Z";
const desk = { desk_id: "credit" };
const member = { ...desk, account_id: 2, roster_rev: 2, updated_by: 1, updated_at: at };
const deskDefault = { ...desk, app_id: "credit-app", approved_version: 1 };
const defaultRow = { ...deskDefault, approved_by: 1, reason: "Desk review", updated_at: at };
const remove = { ...desk, account_id: 2, action: "remove", expected_roster_rev: 2 };

async function openDesk(overrides: Record<string, () => Response> = {}) {
  const fetch = stub({
    [`GET ${rosterPath}`]: () =>
      Response.json({
        rosterRev: 2,
        members: [
          { ...member, status: "active" },
          { ...member, account_id: 7, status: "removed" },
        ],
        audit: [
          {
            ...desk,
            audit_id: 9,
            account_id: 2,
            action: "add",
            roster_rev: 2,
            reason: "Joined credit desk",
            actor_id: 1,
            recorded_at: at,
          },
        ],
      }),
    [`GET ${defaultsPath}`]: () =>
      Response.json({ rosterRev: 2, defaults: [{ ...defaultRow, status: "active" }] }),
    ...overrides,
  });
  render(<UsersGovernanceTab />);
  press("Desk roster & defaults");
  expect(fetch).not.toHaveBeenCalled();
  press("Load directory & governance");
  expect(await screen.findByText("Roster rev 2")).toBeVisible();
  return fetch;
}

function edit(form: HTMLElement, name: RegExp, value: string) {
  fireEvent.change(within(form).getByLabelText(name), { target: { value } });
}

function posted(fetch: ReturnType<typeof stub>, path: string) {
  return fetch.mock.calls.flatMap(([url, init]) => {
    if (url !== path || init?.method !== "POST" || typeof init.body !== "string") return [];
    const body: unknown = JSON.parse(init.body);
    return [body];
  });
}

it("shows the roster, desk defaults and membership audit after loading", async () => {
  await openDesk();
  const members = within(screen.getByRole("grid", { name: "Desk memberships" }));
  expect(members.getByText("Sam Analyst (s@x.test)")).toBeVisible();
  expect(members.getByText("Active")).toBeVisible();
  expect(members.getByText("Account 7")).toBeVisible();
  expect(members.getByText("Removed")).toBeVisible();
  expect(screen.getByText("credit-app")).toBeVisible();
  expect(screen.getByText("Joined credit desk")).toBeVisible();
});

it("requires a roster reason, refreshes revocations and reports a stale revision", async () => {
  let rev = 2;
  const removed = { deskId: "credit", accountId: 2, action: "remove", status: "removed" };
  const fetch = await openDesk({
    [`GET ${rosterPath}`]: () => {
      const status = rev === 2 ? "active" : "removed";
      return Response.json({ rosterRev: rev, members: [{ ...member, status }], audit: [] });
    },
    [`POST ${rosterPath}`]: () =>
      rev === 2
        ? Response.json({ ...removed, rosterRev: ++rev, revokedShares: 2 })
        : Response.json({ error: "stale_roster_rev" }, { status: 409 }),
  });
  press("Remove");
  const form = screen.getByRole("form", { name: "Desk membership" });
  edit(form, /^Roster reason/, "  ");
  fireEvent.submit(form);
  expect(posted(fetch, rosterPath)).toHaveLength(0);
  edit(form, /^Roster reason/, " Desk transfer ");
  fireEvent.submit(form);
  expect(await screen.findByText("Roster rev 3")).toBeVisible();
  expect(screen.getByText(/Revoked shares: 2/)).toBeVisible();
  expect(posted(fetch, rosterPath)).toEqual([{ ...remove, reason: "Desk transfer" }]);
  edit(form, /^Action$/, "add");
  edit(form, /^Roster reason/, "Rejoin desk");
  fireEvent.submit(form);
  expect(await screen.findByRole("alert")).toHaveTextContent("Refresh roster");
  expect(posted(fetch, rosterPath)[1]).toEqual({
    ...remove,
    action: "add",
    reason: "Rejoin desk",
    expected_roster_rev: 3,
  });
  expect(screen.queryByText(/Roster updated/)).toBeNull();
});

it("explains the D04a activation hold and allows an existing default to be withdrawn", async () => {
  let status = "active";
  const receipt = { deskId: "credit", appId: "credit-app", approvedVersion: 1, rosterRev: 2 };
  const fetch = await openDesk({
    [`GET ${defaultsPath}`]: () =>
      Response.json({ rosterRev: 2, defaults: [{ ...defaultRow, status }] }),
    [`POST ${defaultsPath}`]: () =>
      status === "active"
        ? Response.json({ error: "sharing_held_pending_d04a" }, { status: 409 })
        : Response.json({ ...receipt, status }),
  });
  const getForm = () => screen.getByRole("form", { name: "Desk default" });
  edit(getForm(), /^Desk ID/, "credit");
  edit(getForm(), /^App ID/, "credit-app");
  edit(getForm(), /^Version/, "1");
  edit(getForm(), /^Default reason/, "Approve after review");
  fireEvent.submit(getForm());
  expect(await screen.findByRole("alert")).toHaveTextContent(/held pending D04a approval/i);
  expect(screen.queryByText("Desk default approved.")).toBeNull();
  press("Withdraw");
  edit(getForm(), /^Default reason/, "Retired");
  status = "withdrawn";
  fireEvent.submit(getForm());
  expect(await screen.findByText("Withdrawn")).toBeVisible();
  expect(posted(fetch, defaultsPath)).toEqual([
    { ...deskDefault, status: "active", reason: "Approve after review" },
    { ...deskDefault, status: "withdrawn", reason: "Retired" },
  ]);
});
