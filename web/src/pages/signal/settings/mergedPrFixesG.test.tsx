import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AccountsSection } from "./AccountsSection";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function invitedRow(expires: string) {
  return {
    id: 2,
    display_name: "Ben Example",
    profile_type: "analyst",
    disabled: false,
    signed_in_at: null,
    email: "ben@example.org",
    state: "invited",
    invite_expires_at: expires,
  };
}

function stub(accounts: unknown[], onPost?: () => Response) {
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string, init?: RequestInit) => {
      if (path === "/auth/accounts" && init?.method === "POST" && onPost)
        return Promise.resolve(onPost());
      if (path === "/auth/accounts") return Promise.resolve(Response.json({ accounts }));
      if (path === "/auth/me") return Promise.resolve(Response.json({ account: { id: 1 } }));
      throw new Error(`Unexpected request ${path}`);
    }),
  );
}

it.each(["2026-12-20 10:00:00", "2026-12-20T10:00Z"])(
  "keeps the directory readable when an invite expiry %s is not strict ISO",
  async (expires) => {
    stub([
      {
        id: 1,
        display_name: "Ada Admin",
        profile_type: "admin",
        disabled: false,
        signed_in_at: null,
        email: "ada@example.org",
        state: "active",
        invite_expires_at: null,
      },
      invitedRow(expires),
    ]);
    render(<AccountsSection profileType="admin" />);
    expect(await screen.findByText("Ben Example")).toBeVisible();
    expect(screen.getByText(`Invited · until ${expires}`)).toBeVisible();
    expect(screen.queryByText(/unreadable account data/u)).toBeNull();
  },
);

it("does not close the one-time invite code dialog on Escape", async () => {
  const expires = "2026-12-21T12:00:00+00:00";
  const issued = invitedRow(expires);
  stub([], () =>
    Response.json(
      { account: issued, invite: { code: "CODE-ONCE-1234", expires_at: expires } },
      { status: 201 },
    ),
  );
  render(<AccountsSection profileType="admin" />);
  fireEvent.click(await screen.findByRole("button", { name: "Invite someone" }));
  const form = within(await screen.findByRole("dialog"));
  fireEvent.change(form.getByRole("textbox", { name: /^Full name(?:\s*\*)?$/u }), {
    target: { value: "Ben Example" },
  });
  fireEvent.change(form.getByRole("textbox", { name: /^Work email(?:\s*\*)?$/u }), {
    target: { value: "ben@example.org" },
  });
  fireEvent.click(form.getByRole("button", { name: /\bProfile\b/u }));
  fireEvent.click(await screen.findByRole("option", { name: "Analyst" }));
  fireEvent.click(form.getByRole("button", { name: "Create invite" }));
  const dialog = await screen.findByRole("dialog", { name: "Invite code for Ben Example" });
  fireEvent.keyDown(dialog, { key: "Escape" });
  fireEvent.keyUp(dialog, { key: "Escape" });
  await waitFor(() => {
    expect(screen.getByText("CODE-ONCE-1234")).toBeVisible();
  });
});
