import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../connected/ConnectedApp";
import { IqAdmin } from "./IqAdmin";

type StopRow = {
  id: number;
  account: { id: number; name: string };
  cause: string;
  month: string | null;
  at: string;
  action: "clear";
};

type StopsPayload = {
  stops: StopRow[];
  unknown: {
    holdId: number;
    account: { id: number; name: string };
    at: string;
    seenPercent: string;
  }[];
  unattributed: number;
  analysts: {
    account: { id: number; name: string };
    percent: number | null;
    state: string;
    cause: string | null;
    model: string;
  }[];
  settings: { cap: number; allowance: number };
  highestRatio: string | null;
};

const NO_SPEND_MONEY = /[$£€]|\bUSD\b/i;

const emptyPayload = (stops: StopRow[] = []): StopsPayload => ({
  stops,
  unknown: [],
  unattributed: 0,
  analysts: [],
  settings: { cap: 20, allowance: 5 },
  highestRatio: null,
});

const urlOf = (i: RequestInfo | URL) =>
  typeof i === "string" ? i : i instanceof URL ? i.href : i.url;
const json = (data: unknown, status = 200) => Promise.resolve(Response.json(data, { status }));
const mockFetch = (fn: typeof fetch) => vi.stubGlobal("fetch", vi.fn<typeof fetch>(fn));

function deferred() {
  let resolve!: (r: Response | PromiseLike<Response>) => void;
  const promise = new Promise<Response>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("IqAdmin stops (1a-5, Q-7, R-24, P15)", () => {
  it("1a-5 lists one stop row, requires a reason for Clear, clears, and reloads", async () => {
    const row: StopRow = {
      id: 41,
      account: { id: 3, name: "Alice Chen" },
      cause: "charge above its hold",
      month: null,
      at: "2026-12-20T10:00:00Z",
      action: "clear",
    };
    let gets = 0;
    let clearedBody: { reason: string } | undefined;
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === "/connected/iq/admin/stops") {
        gets += 1;
        return json(emptyPayload(gets === 1 ? [row] : []));
      }
      if (url === "/connected/iq/admin/stops/41/clear") {
        const raw = typeof init?.body === "string" ? init.body : "{}";
        clearedBody = JSON.parse(raw) as { reason: string };
        return json({ cleared: true });
      }
      return json({ error: "not_found", message: "Not found." }, 404);
    });

    const { container } = render(<IqAdmin />);
    expect(await screen.findByText("Alice Chen")).toBeVisible();
    expect(screen.getByText("charge above its hold")).toBeVisible();
    expect(screen.getByText("2026-12-20T10:00:00Z")).toBeVisible();

    const bodyRows = container.querySelectorAll<HTMLTableRowElement>("tbody tr");
    expect(bodyRows).toHaveLength(1);
    const firstRow = bodyRows[0];
    if (!firstRow) throw new Error("Expected one stop row");

    const rowButtons = within(firstRow).getAllByRole("button");
    expect(rowButtons).toHaveLength(1);
    const clearButton = rowButtons[0];
    if (!clearButton) throw new Error("Expected Clear button");
    expect(clearButton).toHaveTextContent("Clear");
    expect(clearButton).toBeDisabled();

    const reasonInput = within(firstRow).getByRole("textbox");
    fireEvent.change(reasonInput, { target: { value: "   " } });
    expect(clearButton).toBeDisabled();

    fireEvent.change(reasonInput, { target: { value: "  Verified hold overrun  " } });
    expect(clearButton).toBeEnabled();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);

    fireEvent.click(clearButton);
    await waitFor(() => {
      expect(clearedBody).toEqual({ reason: "Verified hold overrun" });
    });
    expect(await screen.findByText("No active stops.")).toBeVisible();
    expect(gets).toBe(2);
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("Q-7 renders two monthly stops for the same analyst with each month", async () => {
    const stops: StopRow[] = [
      {
        id: 11,
        account: { id: 3, name: "Alice Chen" },
        cause: "monthly budget",
        month: "2026-11",
        at: "2026-11-30T23:00:00Z",
        action: "clear",
      },
      {
        id: 12,
        account: { id: 3, name: "Alice Chen" },
        cause: "monthly budget",
        month: "2026-12",
        at: "2026-12-20T08:00:00Z",
        action: "clear",
      },
    ];
    mockFetch((input) =>
      urlOf(input) === "/connected/iq/admin/stops" ? json(emptyPayload(stops)) : json({}, 404),
    );

    const { container } = render(<IqAdmin />);
    expect(await screen.findByText("2026-11")).toBeVisible();
    expect(screen.getByText("2026-12")).toBeVisible();
    expect(container.querySelectorAll("tbody tr")).toHaveLength(2);
    expect(screen.getAllByText("Alice Chen")).toHaveLength(2);
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it.each([
    [
      "not_this_build",
      "The analyst inputs store was not made by this build. Analyst inputs are off",
    ],
    [
      "unknown_version",
      "The analyst inputs store has a version this build does not know. Analyst inputs are off",
    ],
    [
      "not_private",
      "The analyst inputs folder or file is open to other users. Analyst inputs are off",
    ],
    ["cannot_open", "The analyst inputs store could not be opened. Analyst inputs are off"],
  ])("R-24 draws IQ-off title and Slice 0 sentence for %s", async (reason, sentence) => {
    mockFetch(() =>
      json(
        {
          error: "iq_unavailable",
          message: "Analyst inputs are switched off on this service.",
          reason,
        },
        409,
      ),
    );
    render(<IqAdmin />);
    expect(await screen.findByText("IQ is switched off on this service")).toBeVisible();
    expect(screen.getByText(sentence)).toBeVisible();
  });

  it("shows server refusal alert when Clear fails and keeps the row", async () => {
    const row: StopRow = {
      id: 41,
      account: { id: 3, name: "Alice Chen" },
      cause: "charge above its hold",
      month: null,
      at: "2026-12-20T10:00:00Z",
      action: "clear",
    };
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/admin/stops") return json(emptyPayload([row]));
      if (url === "/connected/iq/admin/stops/41/clear") {
        return json({ error: "clear_failed", message: "Stop could not be cleared." }, 409);
      }
      return json({}, 404);
    });
    render(<IqAdmin />);
    const input = await screen.findByRole("textbox");
    fireEvent.change(input, { target: { value: "Approved" } });
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Stop could not be cleared.");
    expect(screen.getByText("Alice Chen")).toBeVisible();
  });

  it("draws PageNotFound for an analyst on /iq/admin without requesting stops", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    let meCalls = 0;
    let stopsCalls = 0;
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/auth/me") {
        meCalls += 1;
        return json({ account: { id: 7, display_name: "Ada", profile_type: "analyst" } });
      }
      if (url === "/connected/iq/admin/stops") {
        stopsCalls += 1;
        return json(emptyPayload());
      }
      return json({ catalogue: { real: [] }, workspace: { runs: {} }, runs: [] });
    });

    render(<ConnectedApp path="/iq/admin" mode="live" signIn />);
    expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
    await waitFor(() => {
      expect(meCalls).toBe(1);
    });
    await new Promise<void>((resolve) => {
      setTimeout(resolve, 30);
    });
    expect(stopsCalls).toBe(0);
    expect(screen.queryByRole("heading", { name: "IQ administration" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Stops" })).toBeNull();
  });

  it("renders IqAdmin on /iq/admin for Admin and PageNotFound on 403", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/auth/me") {
        return json({ account: { id: 1, display_name: "Admin", profile_type: "admin" } });
      }
      if (url === "/connected/iq/admin/stops") {
        return json(emptyPayload());
      }
      return json({ catalogue: { real: [] }, workspace: { runs: {} }, runs: [] });
    });

    render(<ConnectedApp path="/iq/admin" mode="live" signIn />);
    expect(
      await screen.findByRole("heading", { level: 1, name: "IQ administration" }),
    ).toBeVisible();
    expect(await screen.findByText("No active stops.")).toBeVisible();

    cleanup();
    mockFetch(() => json({ error: "forbidden", message: "Admin access required." }, 403));
    render(<IqAdmin />);
    expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
  });

  it("tracks concurrent Clear requests per row without re-enabling either", async () => {
    const row1: StopRow = {
      id: 11,
      account: { id: 3, name: "Alice Chen" },
      cause: "charge above its hold",
      month: null,
      at: "2026-12-20T09:00:00Z",
      action: "clear",
    };
    const row2: StopRow = {
      id: 12,
      account: { id: 4, name: "Bob Patel" },
      cause: "monthly budget",
      month: "2026-12",
      at: "2026-12-20T10:00:00Z",
      action: "clear",
    };
    const clear1 = deferred();
    const clear2 = deferred();
    const cleared = new Set<number>();
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/admin/stops") {
        return json(emptyPayload([row1, row2].filter((r) => !cleared.has(r.id))));
      }
      if (url === "/connected/iq/admin/stops/11/clear") return clear1.promise;
      if (url === "/connected/iq/admin/stops/12/clear") return clear2.promise;
      return json({}, 404);
    });

    const { container } = render(<IqAdmin />);
    expect(await screen.findByText("Alice Chen")).toBeVisible();
    const rows = container.querySelectorAll<HTMLTableRowElement>("tbody tr");
    expect(rows).toHaveLength(2);
    const first = rows[0];
    const second = rows[1];
    if (!first || !second) throw new Error("Expected two stop rows");

    const input1 = within(first).getByRole("textbox");
    const button1 = within(first).getByRole("button", { name: "Clear" });
    const input2 = within(second).getByRole("textbox");
    const button2 = within(second).getByRole("button", { name: "Clear" });
    expect(input1).toHaveAccessibleName(
      "Reason to clear stop for Alice Chen (2026-12-20T09:00:00Z)",
    );
    expect(input2).toHaveAccessibleName("Reason to clear stop for Bob Patel (2026-12)");

    fireEvent.change(input1, { target: { value: "Cleared row 1" } });
    fireEvent.change(input2, { target: { value: "Cleared row 2" } });
    fireEvent.click(button1);
    await waitFor(() => {
      expect(button1).toBeDisabled();
    });

    fireEvent.click(button2);
    await waitFor(() => {
      expect(button2).toBeDisabled();
    });
    expect(button1).toBeDisabled();

    cleared.add(11);
    clear1.resolve(Response.json({ cleared: true }));
    await waitFor(() => {
      expect(screen.queryByText("Alice Chen")).toBeNull();
    });
    expect(button2).toBeDisabled();

    cleared.add(12);
    clear2.resolve(Response.json({ cleared: true }));
    expect(await screen.findByText("No active stops.")).toBeVisible();
  });
});
