import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import UsersGovernanceTab from "./UsersGovernanceTab";

const admin = { id: 1, profile_type: "admin", display_name: "Ari Admin", email: "ari@example.org" };
const analyst = { id: 2, profile_type: "analyst", display_name: "Sam Analyst", email: "s@x.test" };
const grants = "/admin/api/users/feature-grants";
const deals = "/admin/api/users/deal-entitlements";
type Replies = Record<string, () => Response | Promise<Response>>;
function stub(overrides: Replies = {}) {
  const replies: Replies = {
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
const rosterEntry = { ...desk, account_id: 2, roster_rev: 2 };
const member = { ...rosterEntry, updated_by: 1, updated_at: at };
const members = [
  { ...member, status: "active" },
  { ...member, account_id: 7, status: "removed" },
];
const audit = { ...rosterEntry, audit_id: 9, action: "add", actor_id: 1, recorded_at: at };
const deskDefault = { ...desk, app_id: "credit-app", approved_version: 1 };
const defaultRow = { ...deskDefault, approved_by: 1, reason: "Desk review", updated_at: at };
const remove = { ...desk, account_id: 2, action: "remove", expected_roster_rev: 2 };
const defaultsReply = (status = "active") =>
  Response.json({ rosterRev: 2, defaults: [{ ...defaultRow, status }] });
async function openDesk(overrides: Replies = {}, denied = false) {
  const fetch = stub({
    [`GET ${rosterPath}`]: () =>
      Response.json({ rosterRev: 2, members, audit: [{ ...audit, reason: "Joined credit desk" }] }),
    [`GET ${defaultsPath}`]: defaultsReply,
    ...overrides,
  });
  render(<UsersGovernanceTab />);
  press("Desk roster & defaults");
  expect(fetch).not.toHaveBeenCalled();
  press("Load directory & governance");
  expect(await screen.findByText(denied ? /Permission denied/ : "Roster rev 2")).toBeVisible();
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

it.each([200, 403, 501])("applies desk access with defaults HTTP %i", async (status) => {
  const reply = () => (status === 200 ? defaultsReply() : Response.json({}, { status }));
  await openDesk({ [`GET ${defaultsPath}`]: reply }, status === 403);
  if (status === 403) {
    expect(screen.queryAllByRole("grid", { name: /^Desk / })).toHaveLength(0);
    expect(screen.queryAllByRole("form", { name: /^Desk / })).toHaveLength(0);
    return;
  }
  const members = within(screen.getByRole("grid", { name: "Desk memberships" }));
  expect(members.getByText("Sam Analyst (s@x.test)")).toBeVisible();
  expect(members.getByText("Active")).toBeVisible();
  expect(members.getByText("Account 7")).toBeVisible();
  expect(members.getByText("Removed")).toBeVisible();
  expect(screen.getByText("Joined credit desk")).toBeVisible();
  expect(screen.getByRole("form", { name: "Desk membership" })).toBeVisible();
  if (status === 200) expect(screen.getByText("credit-app")).toBeVisible();
  else expect(screen.getByRole("alert")).toHaveTextContent("Desk defaults: Not available");
});

it.each([401, 403])("withholds all governance records on desk HTTP %i", async (status) => {
  let authorized = true;
  const denied = () => Response.json({ error: "forbidden" }, { status });
  const fetch = await openDesk({
    "GET /auth/me": () => (authorized ? Response.json({ account: admin }) : denied()),
    "GET /admin/api/users/audit-log": () =>
      Response.json({
        entries: [
          {
            id: 1,
            source: "adm_audit_log",
            actor_id: 1,
            action: "Grant updated",
            target: "Sam Analyst",
            reason: "Desk coverage",
            created_at: at,
          },
        ],
      }),
    [`GET ${defaultsPath}`]: () => (authorized || status === 401 ? defaultsReply() : denied()),
    [`POST ${rosterPath}`]: denied,
  });
  authorized = false;
  if (status === 401) {
    press("Remove");
    const form = screen.getByRole("form", { name: "Desk membership" });
    edit(form, /^Roster reason/, "Desk transfer");
    fireEvent.submit(form);
  } else {
    press("Refresh roster");
  }
  expect(await screen.findByRole("alert")).toHaveTextContent("Permission denied");
  const reads = fetch.mock.calls.length;
  press("Accounts & invites");
  expect(screen.queryByText("Sam Analyst")).toBeNull();
  press("Access & entitlements");
  expect(screen.queryByText("Enabled")).toBeNull();
  press("Audit log");
  expect(screen.queryByRole("grid", { name: "Governance audit log" })).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(reads);
  press("Retry");
  expect(await screen.findByRole("alert")).toHaveTextContent("Permission denied");
  authorized = true;
  press("Retry");
  expect(await screen.findByText("Desk coverage")).toBeVisible();
  press("Accounts & invites");
  expect(screen.getByText("Sam Analyst")).toBeVisible();
});

it.each([rosterPath, defaultsPath])(
  "clears the directory when %s denies access and its peer stalls",
  async (deniedPath) => {
    const peer = deniedPath === rosterPath ? defaultsPath : rosterPath;
    const fetch = await openDesk();
    const initialReads = fetch.mock.calls.length;
    fetch.mockImplementation((path) => {
      if (path === deniedPath) return Promise.resolve(Response.json({}, { status: 403 }));
      if (path === peer) return new Promise<Response>(() => {});
      throw new Error("Unexpected refresh request");
    });
    const members = within(screen.getByRole("grid", { name: "Desk memberships" }));
    expect(members.getByText("Sam Analyst (s@x.test)")).toBeVisible();
    press("Refresh roster");
    expect(await screen.findByRole("alert")).toHaveTextContent("Permission denied");
    expect(
      fetch.mock.calls.slice(initialReads).find(([path]) => path === peer)?.[1]?.signal?.aborted,
    ).toBe(true);
    expect(screen.queryByRole("grid", { name: "Desk memberships" })).toBeNull();
    press("Accounts & invites");
    expect(screen.queryByRole("grid", { name: "Account directory" })).toBeNull();
  },
);

it.each(["immediate", "pending"])("handles roster removal with a %s response", async (mode) => {
  let rev = 2;
  let release!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  const fetch = await openDesk({
    [`GET ${rosterPath}`]: () => {
      const status = rev === 2 ? "active" : "removed";
      return Response.json({ rosterRev: rev, members: [{ ...member, status }], audit: [] });
    },
    [`POST ${rosterPath}`]: async () => {
      if (rev !== 2) return Response.json({ error: "stale_roster_rev" }, { status: 409 });
      if (mode === "pending") await pending;
      return Response.json({ status: "removed", rosterRev: ++rev, revokedShares: 2 });
    },
  });
  press("Remove");
  const form = screen.getByRole("form", { name: "Desk membership" });
  edit(form, /^Roster reason/, "  ");
  fireEvent.submit(form);
  expect(posted(fetch, rosterPath)).toHaveLength(0);
  edit(form, /^Roster reason/, " Desk transfer ");
  fireEvent.submit(form);
  const sections = screen.getByRole("group", { name: "Governance sections" });
  const controls = within(sections).getAllByRole("button");
  controls.push(screen.getByRole("button", { name: "Refresh" }));
  if (mode === "pending") for (const control of controls) expect(control).toBeDisabled();
  release();
  expect(await screen.findByText("Roster rev 3")).toBeVisible();
  expect(screen.getByText("Removed")).toBeVisible();
  expect(screen.getByText(/Revoked shares: 2/)).toBeVisible();
  for (const control of controls) expect(control).toBeEnabled();
  expect(posted(fetch, rosterPath)).toEqual([{ ...remove, reason: "Desk transfer" }]);
  edit(form, /^Action$/, "add");
  edit(form, /^Roster reason/, "Rejoin desk");
  fireEvent.submit(form);
  expect(await screen.findByRole("alert")).toHaveTextContent("Refresh roster");
  const add = { ...remove, action: "add", reason: "Rejoin desk", expected_roster_rev: 3 };
  expect(posted(fetch, rosterPath)[1]).toEqual(add);
  expect(screen.queryByText(/Roster updated/)).toBeNull();
});

it.each([200, 503])("allows default withdrawal with roster HTTP %i", async (code) => {
  let status = "active";
  const fetch = await openDesk({
    ...(code === 503 && { [`GET ${rosterPath}`]: () => Response.json({}, { status: code }) }),
    [`GET ${defaultsPath}`]: () => defaultsReply(status),
    [`POST ${defaultsPath}`]: () =>
      status === "active"
        ? Response.json({ error: "sharing_held_pending_d04a" }, { status: 409 })
        : Response.json({ rosterRev: 2, status }),
  });
  if (code === 503) expect(screen.getByRole("alert")).toHaveTextContent("Desk roster: The service");
  const getForm = () => screen.getByRole("form", { name: "Desk default" });
  edit(getForm(), /^Desk ID/, "credit");
  edit(getForm(), /^App ID/, "credit-app");
  edit(getForm(), /^Version/, "1");
  edit(getForm(), /^Default reason/, "Approve after review");
  fireEvent.submit(getForm());
  expect(await screen.findByText(/held pending D04a approval/i)).toBeVisible();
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
