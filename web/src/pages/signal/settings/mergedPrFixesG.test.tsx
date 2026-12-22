import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AccountsSection } from "./AccountsSection";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const adminRow = {
  id: 1,
  display_name: "Ada Admin",
  profile_type: "admin",
  disabled: false,
  signed_in_at: null,
  email: "ada@example.org",
  state: "active",
  invite_expires_at: null,
};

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

it.each(["2026-12-20 10:00:00", " 2026-12-20T10:00Z "])(
  "keeps the directory readable when an invite expiry %s is not strict ISO",
  async (expires) => {
    stub([adminRow, invitedRow(expires)]);
    render(<AccountsSection profileType="admin" />);
    expect(await screen.findByText("Ben Example")).toBeVisible();
    expect(screen.getByText(`Invited · until ${expires.trim()}`)).toBeVisible();
    expect(screen.queryByText(/unreadable account data/u)).toBeNull();
  },
);

it.each(["", "   "])("falls back safely when invite_expires_at is %j", async (expires) => {
  stub([adminRow, invitedRow(expires)]);
  render(<AccountsSection profileType="admin" />);
  expect(await screen.findByText("Ben Example")).toBeVisible();
  expect(screen.getByText("Invited · Invite expiry unavailable")).toBeVisible();
  expect(screen.queryByText(/^Invited · until\b/u)).toBeNull();
});

async function openInviteDialog(expires: string, code: string, pickProfile = false) {
  stub([adminRow], () =>
    Response.json(
      { account: invitedRow(expires), invite: { code, expires_at: expires } },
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
  if (pickProfile) {
    fireEvent.click(form.getByRole("button", { name: /\bProfile\b/u }));
    fireEvent.click(await screen.findByRole("option", { name: "Analyst" }));
  }
  fireEvent.click(form.getByRole("button", { name: "Create invite" }));
  return screen.findByRole("dialog", { name: "Invite code for Ben Example" });
}

it("keeps the invite dialog open on Escape and backdrop click, closes on Done", async () => {
  const dialog = await openInviteDialog("2026-12-21T12:00:00+00:00", "CODE-ONCE-1234", true);
  fireEvent.keyDown(dialog, { key: "Escape" });
  fireEvent.keyUp(dialog, { key: "Escape" });
  const overlay = dialog.closest("[class*='bg-overlay']");
  expect(overlay).toHaveClass("fixed", "inset-0");
  if (!overlay) throw new Error("Expected modal overlay");
  for (const ev of ["pointerDown", "mouseDown", "pointerUp", "mouseUp", "click"] as const)
    fireEvent[ev](overlay);
  // react-aria's useOverlay handles Escape and outside-interaction synchronously on keydown/click
  // (no delayed close timers); flush microtasks and a macrotask turn so any async close settles.
  await act(async () => {
    await Promise.resolve();
    await new Promise<void>((resolve) => {
      setTimeout(resolve, 0);
    });
  });
  expect(screen.getByText("CODE-ONCE-1234")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Done" }));
  await waitFor(() => {
    expect(screen.queryByRole("dialog", { name: "Invite code for Ben Example" })).toBeNull();
  });
});

it("shows Invite expiry unavailable in the invite dialog for whitespace", async () => {
  const dialog = await openInviteDialog("   ", "CODE-ONCE-9999");
  expect(within(dialog).getByText(/Invite expiry unavailable\./u)).toBeVisible();
  expect(within(dialog).queryByText(/Valid until\b/u)).toBeNull();
});
