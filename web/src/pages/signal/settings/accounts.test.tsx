import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AccountsSection } from "./AccountsSection";

const signedInAt = "2026-11-26T10:00:00+00:00";

function account(
  id: number,
  display_name: string,
  profile_type: "reader" | "analyst" | "admin",
  disabled = false,
  signed_in_at: string | null = null,
) {
  return {
    id,
    display_name,
    profile_type,
    disabled,
    signed_in_at,
    email: `account${String(id)}@example.org`,
    state: disabled ? "disabled" : "active",
    invite_expires_at: null,
  };
}

function api(accounts: ReturnType<typeof account>[], self: number) {
  const calls: { path: string; method: string; body: string | null }[] = [];
  const fetchMock = vi.fn((path: string, init?: RequestInit) => {
    calls.push({
      path,
      method: init?.method ?? "GET",
      body: typeof init?.body === "string" ? init.body : null,
    });
    if (path === "/auth/accounts") return Promise.resolve(Response.json({ accounts }));
    if (path === "/auth/me") return Promise.resolve(Response.json({ account: { id: self } }));
    const profile = /^\/auth\/accounts\/(\d+)\/profile-type$/.exec(path);
    if (profile !== null) {
      const found = accounts.find((item) => item.id === Number(profile[1]));
      const body = init?.body;
      if (found === undefined || typeof body !== "string")
        return Promise.resolve(Response.json({ error: "missing" }, { status: 404 }));
      Object.assign(found, JSON.parse(body) as object);
      return Promise.resolve(Response.json({ account: found }));
    }
    const disable = /^\/auth\/accounts\/(\d+)\/(disable|enable)$/.exec(path);
    if (disable !== null) {
      const found = accounts.find((item) => item.id === Number(disable[1]));
      if (found === undefined)
        return Promise.resolve(Response.json({ error: "missing" }, { status: 404 }));
      found.disabled = disable[2] === "disable";
      found.state = found.disabled ? "disabled" : "active";
      return Promise.resolve(Response.json({ account: found }));
    }
    throw new Error(`Unexpected account request ${path}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock };
}

function stubLocalAuthMe(me: Record<string, unknown>) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      calls.push(path);
      if (path === "/auth/me") return Promise.resolve(Response.json({ account: me }));
      throw new Error(`Unexpected request ${path}`);
    }),
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function useRowAction(row: HTMLElement, action: string) {
  fireEvent.click(within(row).getByRole("button", { name: /^Actions for / }));
  fireEvent.click(await screen.findByRole("menuitem", { name: action }));
}

describe("Accounts settings", () => {
  it("shows a read-only directory with explicit sign-in time and null state", async () => {
    const { calls } = api(
      [
        account(1, "Alex Reader", "reader", false, signedInAt),
        account(2, "No Login Yet", "analyst"),
        account(3, "Unreadable Sign-in", "analyst", false, "2026-02-30T10:00:00Z"),
      ],
      1,
    );
    render(<AccountsSection profileType="reader" />);

    expect(await screen.findByText("Alex Reader")).toBeInTheDocument();
    expect(screen.getByText("26 Nov 2026, 10:00:00 UTC")).toHaveAttribute(
      "datetime",
      signedInAt,
    );
    const malformed = within(screen.getByRole("row", { name: /Unreadable Sign-in/ }));
    expect(malformed.getByText("Sign-in time unavailable")).toBeVisible();
    expect(malformed.queryByText("No recorded sign-in")).toBeNull();
    expect(screen.getByRole("columnheader", { name: "Last recorded sign-in" })).toBeInTheDocument();
    expect(screen.getByText("No recorded sign-in")).toBeInTheDocument();
    expect(
      within(await screen.findByRole("row", { name: /Alex Reader/ })).getByText("Enabled"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Actions for / })).toBeNull();
    expect(screen.queryByRole("button", { name: /Profile:/ })).toBeNull();
    expect(calls).toEqual([
      { path: "/auth/me", method: "GET", body: null },
      { path: "/auth/accounts", method: "GET", body: null },
    ]);
  });

  it("shows local work-PC mode without calling /auth/accounts when /auth/me has local: true", async () => {
    const calls = stubLocalAuthMe({
      id: 1,
      display_name: "Eric Green",
      profile_type: "admin",
      local: true,
    });

    render(<AccountsSection profileType="admin" />);

    expect(await screen.findByText(/Eric Green \(Admin\)/)).toBeInTheDocument();
    expect(screen.getByText(/Local work-PC mode/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Actions for / })).toBeNull();
    expect(screen.queryByRole("button", { name: /Profile:/ })).toBeNull();
    expect(calls).toEqual(["/auth/me"]);
  });

  it("fails closed as unreadable when /auth/me reports local: true with a non-positive or non-integer id", async () => {
    for (const badId of [0, -1, 1.5]) {
      const calls = stubLocalAuthMe({
        id: badId,
        display_name: "Eric",
        profile_type: "admin",
        local: true,
      });

      const { unmount } = render(<AccountsSection profileType="admin" />);

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "The account service returned unreadable account data.",
      );
      expect(screen.queryByText(/Local work-PC mode/i)).toBeNull();
      expect(screen.queryByRole("button", { name: /^Actions for / })).toBeNull();
      expect(calls).toEqual(["/auth/me"]);
      unmount();
    }
  });

  it("changes another account's profile and disables it through exact routes", async () => {
    const accounts = [
      account(1, "The long administrator display name for fidelity", "admin", false, signedInAt),
      account(2, "Casey Analyst", "analyst", false, signedInAt),
    ];
    const { calls } = api(accounts, 1);
    render(<AccountsSection profileType="admin" />);

    const row = await screen.findByRole("row", { name: /Casey Analyst/ });
    fireEvent.click(within(row).getByRole("button", { name: /Profile: Casey Analyst/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Reader" }));
    await waitFor(() => {
      expect(calls).toContainEqual({
        path: "/auth/accounts/2/profile-type",
        method: "POST",
        body: '{"profile_type":"reader"}',
      });
    });

    const refreshedRow = await screen.findByRole("row", { name: /Casey Analyst/ });
    await useRowAction(refreshedRow, "Disable");
    await waitFor(() => {
      expect(calls).toContainEqual({
        path: "/auth/accounts/2/disable",
        method: "POST",
        body: null,
      });
    });
    const disabledRow = await screen.findByRole("row", { name: /Casey Analyst/ });
    expect(within(disabledRow).getByText("Disabled")).toBeInTheDocument();
    await useRowAction(disabledRow, "Re-enable");
    expect(
      await screen.findByText("Casey Analyst can sign in again with their Reader profile."),
    ).toBeInTheDocument();
    expect(calls).toContainEqual({ path: "/auth/accounts/2/enable", method: "POST", body: null });
    expect(
      within(await screen.findByRole("row", { name: /Casey Analyst/ })).getByText("Active"),
    ).toBeInTheDocument();
  });

  it("keeps a rejected name editable and confirms the exact saved name for that account", async () => {
    const accounts = [account(1, "Directory Admin", "admin"), account(2, "Ana Reyes", "analyst")];
    const { fetchMock } = api(accounts, 1);
    render(<AccountsSection profileType="admin" />);
    const row = await screen.findByRole("row", { name: /Ana Reyes/ });
    await useRowAction(row, "Set analyst name");
    const field = screen.getByRole("textbox", { name: /Analyst name/i });
    fireEvent.change(field, { target: { value: "Ana Reyes" } });
    fetchMock.mockResolvedValueOnce(
      Response.json({ error: "invalid analyst name" }, { status: 400 }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Save name" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("one or two capital initials");
    expect(field).toHaveValue("Ana Reyes");
    fireEvent.change(field, { target: { value: "Ana R" } });
    fetchMock.mockResolvedValueOnce(
      Response.json({ account: { id: 2, analyst_name_override: "Ana R" } }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Save name" }));
    expect(
      await screen.findByText("Run preparation will use Ana R for Ana Reyes."),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/auth/accounts/2/analyst-name",
      expect.objectContaining({ method: "POST", body: '{"analyst_name":"Ana R"}' }),
    );
  });

  it("uses the live directory to hide Admin actions after a demotion", async () => {
    api([account(1, "Former Admin", "analyst"), account(2, "Disabled Reader", "reader", true)], 1);
    render(<AccountsSection profileType="admin" />);
    await screen.findByRole("row", { name: /Former Admin/ });
    expect(screen.queryByRole("button", { name: /^Actions for / })).toBeNull();
  });

  it("keeps the last Admin and reports the fixed refusal without changing the row", async () => {
    const accounts = [account(1, "Only Admin", "admin", false, signedInAt)];
    const { calls, fetchMock } = api(accounts, 1);
    fetchMock.mockImplementation((path: string, init?: RequestInit) => {
      calls.push({ path, method: init?.method ?? "GET", body: null });
      if (path === "/auth/accounts") return Promise.resolve(Response.json({ accounts }));
      if (path === "/auth/me") return Promise.resolve(Response.json({ account: { id: 1 } }));
      return Promise.resolve(
        Response.json({ error: "keep at least one enabled Admin" }, { status: 409 }),
      );
    });
    render(<AccountsSection profileType="admin" />);

    const row = await screen.findByRole("row", { name: /Only Admin/ });
    fireEvent.click(within(row).getByRole("button", { name: /Profile: Only Admin/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Analyst" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Keep at least one Admin who can sign in.",
    );
    expect(within(row).getByRole("button", { name: /Profile: Only Admin/ })).toHaveTextContent("Admin");
    expect(accounts[0]?.profile_type).toBe("admin");
  });

  it("sends a successful self-demotion through to the app refresh", async () => {
    const accounts = [
      account(1, "Admin One", "admin", false, signedInAt),
      account(2, "Admin Two", "admin", false, signedInAt),
    ];
    const { calls } = api(accounts, 1);
    const reload = vi.fn();
    const navigate = vi.fn();
    render(<AccountsSection profileType="admin" reload={reload} navigate={navigate} />);
    const row = await screen.findByRole("row", { name: /Admin One/ });
    fireEvent.click(within(row).getByRole("button", { name: /Profile: Admin One/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Analyst" }));
    await waitFor(() => {
      expect(reload).toHaveBeenCalledTimes(1);
    });
    expect(navigate).not.toHaveBeenCalled();
    expect(calls).toContainEqual({
      path: "/auth/accounts/1/profile-type",
      method: "POST",
      body: '{"profile_type":"analyst"}',
    });
  });

  it("returns a successfully disabled self to local sign-in", async () => {
    const accounts = [
      account(1, "Admin One", "admin", false, signedInAt),
      account(2, "Admin Two", "admin", false, signedInAt),
    ];
    const { calls } = api(accounts, 1);
    const navigate = vi.fn();
    render(<AccountsSection profileType="admin" navigate={navigate} />);
    const row = await screen.findByRole("row", { name: /Admin One/ });
    await useRowAction(row, "Disable");
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith("/sign-in");
    });
    expect(calls).toContainEqual({
      path: "/auth/accounts/1/disable",
      method: "POST",
      body: null,
    });
  });
});
