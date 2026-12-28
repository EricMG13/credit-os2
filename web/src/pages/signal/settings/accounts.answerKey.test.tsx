// B5 answer key: §13 and the B5 brief's name-in-use ruling. Fixtures follow the §6 replies.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { randomBytes } from "node:crypto";
import { expect, it, vi } from "vitest";
import * as key from "@/front/panelKey";
import { AccountsSection } from "./AccountsSection";

key.registerCleanup();

const expires = "2026-12-21T12:00:00+00:00";
const invitePath = "/auth/accounts";
const resetPath = "/auth/accounts/2/reset";
const resetQuestion = "Reset Ben Example's passcode?";

function account(id: number, name: string, state: string, profile_type = "analyst") {
  return {
    id,
    display_name: name,
    profile_type,
    disabled: state === "disabled",
    signed_in_at: state === "active" ? "2026-12-14T12:00:00+00:00" : null,
    email: key.address().replace("@example.org", "@Example.org"),
    state,
    invite_expires_at: state === "invited" ? expires : null,
  };
}

const ada = account(1, "Ada Example", "active", "admin");
const ben = account(2, "Ben Example", "active");

function directory(accounts: ReturnType<typeof account>[], write?: key.Handler) {
  return key.stubFetch((call) => {
    if (call.method === "GET" && call.path === "/auth/me") return key.reply(200, { account: ada });
    if (call.method === "GET" && call.path === invitePath) {
      return key.reply(200, { accounts });
    }
    if (call.method === "POST" && write) return write(call);
    throw new Error(`Unexpected ${call.method} ${call.path}`);
  });
}

const benRow = () => screen.findByRole("row", { name: /Ben Example/ });
type ScopedQueries = {
  getByRole: (role: string, options: { name: string | RegExp }) => HTMLElement;
  queryByRole: (role: string, options: { name: string | RegExp }) => HTMLElement | null;
  getByText: (text: string) => HTMLElement;
};
const scopeTo = (element: HTMLElement): ScopedQueries => within(element);
const resetButton = (scope: ScopedQueries) => scope.getByRole("button", { name: "Reset passcode" });
const newCode = () => [0, 1, 2].map(() => randomBytes(2).toString("hex").toUpperCase()).join("-");

async function fillInvite(email: string) {
  fireEvent.click(await screen.findByRole("button", { name: "Invite someone" }));
  const form = scopeTo(await screen.findByRole("dialog"));
  fireEvent.change(form.getByRole("textbox", { name: /^Full name(?:\s*\*)?$/ }), {
    target: { value: ben.display_name },
  });
  fireEvent.change(form.getByRole("textbox", { name: /^Work email(?:\s*\*)?$/ }), {
    target: { value: email },
  });
  return form;
}

async function openRowActions(row: ScopedQueries, name: string) {
  fireEvent.click(row.getByRole("button", { name: `Actions for ${name}` }));
  return scopeTo(await screen.findByRole("menu", { name: `Actions for ${name}` }));
}

async function openReset() {
  const menu = await openRowActions(scopeTo(await benRow()), ben.display_name);
  fireEvent.click(menu.getByRole("menuitem", { name: "Reset passcode" }));
  return screen.findByRole("dialog", { name: resetQuestion });
}

async function expectOneTimeCode(code: string) {
  expect(await screen.findByRole("heading", { name: "Invite code for Ben Example" })).toBeVisible();
  expect(screen.getByText(code)).toBeVisible();
  expect(
    screen.getByText(
      /^Valid until 21 Dec(?:ember)?\b[^.]*\. It works once and cannot be shown again\. Pass it to Ben Example yourself: Credit OS sends no email\.$/,
    ),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "Copy code" })).toBeVisible();
  key.press("Done");
  await waitFor(() => {
    expect(document.body.innerHTML.includes(code)).toBe(false);
  });
  expect(screen.queryByRole("heading", { name: "Invite code for Ben Example" })).toBeNull();
}

it("KW5.1/KW5.4: shows status and email, with no Reset on the Admin's own row", async () => {
  const rows = [
    [ada, "Active"],
    [account(2, "Ben Example", "invited"), "Invited · until 21 Dec 2026, 12:00:00 UTC"],
    [account(3, "Cy Example", "needs_invite"), "Needs a new invite"],
    [account(4, "Dee Example", "disabled"), "Disabled"],
  ] as const;
  directory(rows.map(([entry]) => entry));
  render(<AccountsSection profileType="admin" />);
  expect(await screen.findByRole("columnheader", { name: "Status" })).toBeVisible();
  expect(screen.getByRole("columnheader", { name: "Email" })).toBeVisible();
  for (const [entry, status] of rows) {
    const row = scopeTo(screen.getByRole("row", { name: new RegExp(entry.display_name) }));
    expect(row.getByText(status)).toBeVisible();
    expect(row.getByText(entry.email)).toBeVisible();
  }
  const self = scopeTo(screen.getByRole("row", { name: /Ada Example/ }));
  const selfMenu = await openRowActions(self, ada.display_name);
  expect(selfMenu.queryByRole("menuitem", { name: "Reset passcode" })).toBeNull();
  fireEvent.keyDown(selfMenu.getByRole("menuitem", { name: "Set analyst name" }), {
    key: "Escape",
  });
  await waitFor(() => {
    expect(screen.queryByRole("menu")).toBeNull();
  });
  const otherMenu = await openRowActions(scopeTo(await benRow()), ben.display_name);
  expect(otherMenu.getByRole("menuitem", { name: "Reset passcode" })).toBeVisible();
});

const shortReviewEmail = "ada@example.org";
const longReviewEmail = "benjamin.long.department.testing+eu-04@credit-operations.example.org";
const offsetSignIn = "2026-12-20T23:45:37.125-02:00";
const exactOffsetUTC = /\b21 Dec(?:ember)? 2026[, ·]+01:45:37\.125[, ·]+\(?UTC\b/u;
const exactExpiryUTC = /\b21 Dec(?:ember)? 2026[, ·]+(?:12:00(?::00)?|noon)[, ·]+\(?UTC\b/u;

it("U11-A01 binds both complete emails and the You marker to the correct account rows", async () => {
  const calls = directory([
    { ...ada, email: shortReviewEmail },
    { ...ben, email: longReviewEmail },
  ]);
  render(<AccountsSection profileType="admin" />);

  const self = within(await screen.findByRole("row", { name: /Ada Example/ }));
  const other = within(await benRow());
  expect(self.getByText(shortReviewEmail, { exact: true })).toBeVisible();
  expect(other.getByText(longReviewEmail, { exact: true })).toBeVisible();
  expect(self.getByText("You", { exact: true })).toBeVisible();
  expect(other.queryByText("You", { exact: true })).toBeNull();
  expect(self.queryByRole("button", { name: "Reset passcode" })).toBeNull();
  expect(key.posts(calls)).toHaveLength(0);
});

it.each(["admin", "reader"] as const)(
  "U11-A02 shows the exact offset sign-in as a human-readable UTC instant for %s",
  async (profileType) => {
    const rows = [
      { ...ada, profile_type: profileType, signed_in_at: offsetSignIn },
      { ...ben, signed_in_at: null },
    ];
    const accounts =
      profileType === "admin"
        ? rows
        : rows.map(({ id, display_name, profile_type, disabled, signed_in_at }) => ({
            id,
            display_name,
            profile_type,
            disabled,
            signed_in_at,
          }));
    const calls = key.stubFetch((call) => {
      if (call.method === "GET" && call.path === "/auth/me")
        return key.reply(200, { account: { id: ada.id, profile_type: profileType } });
      if (call.method === "GET" && call.path === invitePath) return key.reply(200, { accounts });
      throw new Error("Unexpected account request");
    });
    render(<AccountsSection profileType={profileType} />);

    const self = within(await screen.findByRole("row", { name: /Ada Example/ }));
    expect(self.getByText(exactOffsetUTC)).toBeVisible();
    expect(self.queryByText(offsetSignIn, { exact: true })).toBeNull();
    const other = within(await benRow());
    expect(other.getByText("No recorded sign-in", { exact: true })).toBeVisible();
    if (profileType === "reader") {
      expect(screen.queryByRole("button", { name: "Invite someone" })).toBeNull();
      expect(other.queryByRole("button", { name: "Reset passcode" })).toBeNull();
    }
    expect(key.posts(calls)).toHaveLength(0);
  },
);

it("U11-A02 shows the full invite expiry in the one-time dialog and the invited row", async () => {
  const invited = { ...ben, state: "invited", invite_expires_at: expires, signed_in_at: null };
  const code = newCode();
  const accounts = [ada];
  const calls = directory(accounts, (call) => {
    expect(call.path).toBe(invitePath);
    expect(call.body).toEqual({
      name: ben.display_name,
      email: invited.email,
      profile_type: "analyst",
    });
    accounts.push(invited);
    return key.reply(201, { account: invited, invite: { code, expires_at: expires } });
  });
  render(<AccountsSection profileType="admin" />);

  const form = await fillInvite(invited.email);
  fireEvent.click(form.getByRole("button", { name: /\bProfile\b/u }));
  fireEvent.click(await screen.findByRole("option", { name: "Analyst" }));
  key.press("Create invite");
  const dialog = within(await screen.findByRole("dialog", { name: "Invite code for Ben Example" }));
  expect(dialog.getByText(code, { exact: true })).toBeVisible();
  expect(dialog.getByText(exactExpiryUTC)).toBeVisible();
  expect(dialog.getByText(/works once and cannot be shown again/u)).toBeVisible();
  expect(dialog.getByText(/Credit OS sends no email/u)).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Done" }));

  const row = within(await benRow());
  const expiry = row.getByText(exactExpiryUTC);
  expect(expiry).toBeVisible();
  expect(expiry).toHaveTextContent(/Invited/u);
  await waitFor(() => {
    expect(screen.queryByText(code, { exact: true })).toBeNull();
  });
  expect(key.posts(calls)).toHaveLength(1);
});

it("A4 and KW5.2: creates an invite and clears its code on Done", async () => {
  const invited = { ...ben, state: "invited", invite_expires_at: expires, signed_in_at: null };
  const code = newCode();
  const accounts = [ada];
  const calls = directory(accounts, () => {
    accounts.push(invited);
    return key.reply(201, { account: invited, invite: { code, expires_at: expires } });
  });
  render(<AccountsSection profileType="admin" />);
  expect(await screen.findByText("No one else has been invited yet.")).toBeVisible();
  const form = await fillInvite(invited.email);
  expect(form.getByRole("button", { name: "Cancel" })).toBeVisible();
  fireEvent.click(form.getByRole("button", { name: /\bProfile\b/ }));
  expect(await screen.findByRole("option", { name: "Reader" })).toBeVisible();
  expect(screen.getByRole("option", { name: "Admin" })).toBeVisible();
  fireEvent.click(screen.getByRole("option", { name: "Analyst" }));
  key.press("Create invite");
  await expectOneTimeCode(code);
  expect(key.posts(calls).map(({ path, body }) => [path, body])).toEqual([
    [invitePath, { name: ben.display_name, email: invited.email, profile_type: "analyst" }],
  ]);
  expect(
    scopeTo(await benRow()).getByText("Invited · until 21 Dec 2026, 12:00:00 UTC"),
  ).toBeVisible();
  expect(document.body.innerHTML.includes(code)).toBe(false);
});

it("KW5.3: Cancel sends nothing and confirming Reset produces a new code", async () => {
  const code = newCode();
  const accounts = [ada, ben];
  const calls = directory(accounts, () => {
    const target = { ...ben, state: "invited", invite_expires_at: expires, signed_in_at: null };
    accounts[1] = target;
    return key.reply(200, { account: target, invite: { code, expires_at: expires } });
  });
  render(<AccountsSection profileType="admin" />);
  const question = await openReset();
  expect(
    scopeTo(question).getByText(
      "Their passcode and sessions stop working now. You will get a new invite code to pass on.",
    ),
  ).toBeVisible();
  expect(key.posts(calls)).toHaveLength(0);
  key.press("Cancel");
  await waitFor(() => {
    expect(screen.queryByRole("dialog", { name: resetQuestion })).toBeNull();
  });
  expect(key.posts(calls)).toHaveLength(0);
  fireEvent.click(resetButton(scopeTo(await openReset())));
  await expectOneTimeCode(code);
  expect(key.posts(calls)).toMatchObject([{ path: resetPath, body: undefined }]);
});

it.each([
  [400, "invalid name", "Enter the person's name, at most 60 characters."],
  [400, "invalid email", "Enter a work email such as name@company.com."],
  [409, "email in use", "An account already uses that email."],
  [409, "name in use", "Too many accounts share that name. Add a middle name or initial."],
  [500, "the service failed; see its log", "The change could not be saved. Try again."],
] as const)("KW5.1: invite %i %s draws the approved refusal", async (status, error, words) => {
  const calls = directory([ada], () => key.reply(status, { error }));
  render(<AccountsSection profileType="admin" />);
  await fillInvite(ben.email);
  key.press("Create invite");
  expect(await screen.findByText(words)).toBeVisible();
  expect(key.posts(calls)).toMatchObject([{ path: invitePath }]);
});

// A stale directory can disagree with the actor or target the service sees on Reset.
it.each([
  [
    409,
    "reset yourself",
    "You cannot reset your own passcode here. Ask another Admin, or use the host command.",
  ],
  [409, "account disabled", "Enable the account before resetting its passcode."],
  [
    409,
    "email unusable",
    "This account's email cannot be used to sign in. Disable it and invite the person again.",
  ],
  [403, "only an Admin can do this", "Your account permissions changed."],
  [404, "account not found", "That account is no longer available."],
] as const)("KW5.1: reset %i %s draws the approved refusal", async (status, error, words) => {
  const calls = directory([ada, ben], () => key.reply(status, { error }));
  render(<AccountsSection profileType="admin" />);
  fireEvent.click(resetButton(scopeTo(await openReset())));
  expect(await screen.findByText(words)).toBeVisible();
  expect(key.posts(calls)).toMatchObject([{ path: resetPath }]);
});

it("A11: draws the same last-Admin refusal on disable and demote", async () => {
  const calls = directory([ada, ben], () =>
    key.reply(409, { error: "keep at least one enabled Admin" }),
  );
  render(<AccountsSection profileType="admin" />);
  const self = scopeTo(await screen.findByRole("row", { name: /Ada Example/ }));
  const selfMenu = await openRowActions(self, ada.display_name);
  fireEvent.click(selfMenu.getByRole("menuitem", { name: "Disable" }));
  expect(await screen.findByText("Keep at least one Admin who can sign in.")).toBeVisible();
  fireEvent.click(self.getByRole("button", { name: /Profile: Ada Example/ }));
  fireEvent.click(await screen.findByRole("option", { name: "Analyst" }));
  expect(await screen.findByText("Keep at least one Admin who can sign in.")).toBeVisible();
  expect(key.posts(calls)).toMatchObject([
    { path: "/auth/accounts/1/disable" },
    { path: "/auth/accounts/1/profile-type", body: { profile_type: "analyst" } },
  ]);
});

it("returns an Admin with an ended session to sign-in", async () => {
  directory([ada, ben], () => key.reply(401, { error: "sign in first" }));
  const navigate = vi.fn();
  render(<AccountsSection profileType="admin" navigate={navigate} />);
  fireEvent.click(resetButton(scopeTo(await openReset())));
  await waitFor(() => {
    expect(navigate).toHaveBeenCalledWith("/sign-in");
  });
});

it("KW5.1: explains local work-PC mode without fetching a directory", async () => {
  const calls = key.stubFetch(() => key.reply(200, { account: { ...ada, local: true } }));
  render(<AccountsSection profileType="admin" />);
  expect(
    await screen.findByText("Accounts are managed here only when sign-in is on."),
  ).toBeVisible();
  expect(calls).toMatchObject([{ method: "GET", path: "/auth/me" }]);
});
