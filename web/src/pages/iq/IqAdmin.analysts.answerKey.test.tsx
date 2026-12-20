import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AdminStopsReply } from "./api";
import { IqAdmin } from "./IqAdmin";

const NO_SPEND_MONEY = /[$£€]|\bUSD\b/i;

const payload = (overrides: Partial<AdminStopsReply> = {}): AdminStopsReply => ({
  stops: [],
  unknown: [],
  unattributed: 0,
  analysts: [],
  settings: { cap: 20, allowance: 5 },
  highestRatio: null,
  ...overrides,
});

const hold = (holdId: number, name: string, at: string, seenPercent = "6.25") => ({
  holdId,
  account: { id: holdId - 88, name },
  at,
  seenPercent,
});

const analyst = (
  id: number,
  name: string,
  model: string,
  percent: number | null = 10,
  state = "OK",
  cause: string | null = null,
) => ({ account: { id, name }, percent, state, cause, model });

const urlOf = (i: RequestInfo | URL) =>
  typeof i === "string" ? i : i instanceof URL ? i.href : i.url;
const json = (data: unknown, status = 200) => Promise.resolve(Response.json(data, { status }));
const mockFetch = (fn: typeof fetch) => vi.stubGlobal("fetch", vi.fn<typeof fetch>(fn));
const bodyOf = <T,>(init?: RequestInit): T =>
  JSON.parse(typeof init?.body === "string" ? init.body : "{}") as T;

function deferred() {
  let resolve!: (r: Response | PromiseLike<Response>) => void;
  const promise = new Promise<Response>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

function assertNoSpendMoneyInDom(container: HTMLElement) {
  expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  for (const field of container.querySelectorAll<HTMLElement>("input, select, textarea, button")) {
    if (field instanceof HTMLInputElement) {
      expect(field.value).not.toMatch(NO_SPEND_MONEY);
      expect(field.placeholder).not.toMatch(NO_SPEND_MONEY);
    }
    expect(field.getAttribute("aria-label") ?? "").not.toMatch(NO_SPEND_MONEY);
  }
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("IqAdmin unknown holds, analysts, and settings (1a-16, 1a-12, R-10, R-11)", () => {
  it("1a-16 settles unknown hold, enforces both inputs, and shows 400 refusal", async () => {
    let gets = 0;
    const settledBodies: { reason: string; percent: string }[] = [];
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === "/connected/iq/admin/stops") {
        gets += 1;
        return json(
          payload({ unknown: gets === 1 ? [hold(91, "Alice Chen", "2026-12-20T10:30:00Z")] : [] }),
        );
      }
      if (url === "/connected/iq/admin/holds/91/settle") {
        const body = bodyOf<{ reason: string; percent: string }>(init);
        settledBodies.push(body);
        return body.percent === "6.24"
          ? json({ error: "invalid_amount", message: "Enter a valid decimal amount." }, 400)
          : json({ holdId: 91, state: "settled" });
      }
      return json({ error: "not_found", message: "Not found." }, 404);
    });

    const { container } = render(<IqAdmin />);
    const section = await screen.findByRole("region", { name: "Unknown holds" });
    expect(within(section).getByText("Alice Chen")).toBeVisible();
    expect(within(section).getByText("2026-12-20T10:30:00Z")).toBeVisible();
    expect(within(section).getByText("charges seen: 6.25% of the hold")).toBeVisible();

    const row = within(section).getAllByRole("row")[1];
    if (!row) throw new Error("Expected one unknown hold row");
    const buttons = within(row).getAllByRole("button");
    expect(buttons).toHaveLength(1);
    const settleBtn = buttons[0];
    if (!settleBtn) throw new Error("Expected Settle button");
    expect(settleBtn).toHaveTextContent("Settle");
    expect(settleBtn).toBeDisabled();

    const pct = within(row).getByPlaceholderText("Percent");
    const rsn = within(row).getByPlaceholderText("Reason to settle");
    expect(pct).toHaveAccessibleName("Settlement percent for Alice Chen (2026-12-20T10:30:00Z)");
    expect(rsn).toHaveAccessibleName("Reason to settle hold for Alice Chen (2026-12-20T10:30:00Z)");

    fireEvent.change(pct, { target: { value: "6.24" } });
    expect(settleBtn).toBeDisabled();
    fireEvent.change(rsn, { target: { value: "   " } });
    expect(settleBtn).toBeDisabled();
    fireEvent.change(rsn, { target: { value: "  Confirmed usage  " } });
    expect(settleBtn).toBeEnabled();

    fireEvent.click(settleBtn);
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter a valid decimal amount.");
    expect(pct).toHaveValue("6.24");
    expect(rsn).toHaveValue("  Confirmed usage  ");

    fireEvent.change(pct, { target: { value: "10" } });
    fireEvent.click(settleBtn);
    await waitFor(() => {
      expect(settledBodies).toEqual([
        { reason: "Confirmed usage", percent: "6.24" },
        { reason: "Confirmed usage", percent: "10" },
      ]);
      expect(gets).toBe(2);
    });
    expect(await within(section).findByText("No unknown holds.")).toBeVisible();
    assertNoSpendMoneyInDom(container);
  });

  it("tracks concurrent Settle requests per row without re-enabling either", async () => {
    const holds = [hold(91, "Alice Chen", "T1", "6.25"), hold(92, "Bob Patel", "T2", "12.5")];
    const [d1, d2] = [deferred(), deferred()];
    const settled = new Set<number>();
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/admin/stops") {
        return json(payload({ unknown: holds.filter((h) => !settled.has(h.holdId)) }));
      }
      if (url === "/connected/iq/admin/holds/91/settle") return d1.promise;
      return url === "/connected/iq/admin/holds/92/settle" ? d2.promise : json({}, 404);
    });

    render(<IqAdmin />);
    const section = await screen.findByRole("region", { name: "Unknown holds" });
    const [, row1, row2] = within(section).getAllByRole("row");
    if (!row1 || !row2) throw new Error("Expected two unknown hold rows");

    const btn1 = within(row1).getByRole("button", { name: "Settle" });
    const btn2 = within(row2).getByRole("button", { name: "Settle" });
    for (const [r, p, msg] of [
      [row1, "10", "R1"],
      [row2, "20", "R2"],
    ] as const) {
      fireEvent.change(within(r).getByPlaceholderText("Percent"), { target: { value: p } });
      fireEvent.change(within(r).getByPlaceholderText("Reason to settle"), {
        target: { value: msg },
      });
    }

    fireEvent.click(btn1);
    await waitFor(() => {
      expect(btn1).toBeDisabled();
    });
    fireEvent.click(btn2);
    await waitFor(() => {
      expect(btn2).toBeDisabled();
      expect(btn1).toBeDisabled();
    });
    settled.add(91);
    d1.resolve(Response.json({ holdId: 91, state: "settled" }));
    await waitFor(() => {
      expect(within(section).queryByText("Alice Chen")).toBeNull();
    });
    expect(btn2).toBeDisabled();
    settled.add(92);
    d2.resolve(Response.json({ holdId: 92, state: "settled" }));
    expect(await within(section).findByText("No unknown holds.")).toBeVisible();
  });

  it("1a-12 Q-16 R-11 saves all five models, clears budget, and shows metrics", async () => {
    const models = [
      ["copilot-luna-xhigh", "Luna xhigh"],
      ["copilot-sol-medium", "Sol medium"],
      ["copilot-sol-high", "Sol high"],
      ["copilot-opus-medium", "Opus medium"],
      ["copilot-opus-high", "Opus high"],
    ] as const;

    let currentModel = "copilot-luna-xhigh";
    const sentSaves: { limitUsd: string; model?: string }[] = [];
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === "/connected/iq/admin/stops") {
        return json(
          payload({
            highestRatio: "1.10",
            unattributed: 2,
            analysts: [
              analyst(7, "Ada Lovelace", currentModel, 45),
              analyst(8, "Grace Hopper", "copilot-sol-medium", null, "Stopped", "monthly budget"),
            ],
          }),
        );
      }
      if (url === "/connected/iq/admin/budgets/7") {
        const body = bodyOf<{ limitUsd: string; model?: string }>(init);
        sentSaves.push(body);
        if (body.model) currentModel = body.model;
        return json({ ok: true });
      }
      return json({}, 404);
    });

    const { container } = render(<IqAdmin />);
    const section = await screen.findByRole("region", { name: "Analysts" });
    for (const txt of ["1.10", "2", "45%", "No budget set", "Stopped", "monthly budget"]) {
      expect(within(section).getByText(txt)).toBeVisible();
    }

    const adaRow = within(section).getAllByRole("row")[1];
    if (!adaRow) throw new Error("Expected Ada analyst row");
    const select = within(adaRow).getByLabelText("Model for Ada Lovelace");
    expect(
      within(select)
        .getAllByRole("option")
        .map((opt) => [opt.getAttribute("value"), opt.textContent]),
    ).toEqual(models.map(([id, label]) => [id, label]));

    const budgetInput = within(adaRow).getByLabelText("Monthly budget for Ada Lovelace");
    const saveButton = within(adaRow).getByRole("button", { name: "Save" });
    expect(saveButton).toBeDisabled();

    for (const [id] of models) {
      fireEvent.change(select, { target: { value: id } });
      fireEvent.change(budgetInput, { target: { value: "200.00" } });
      expect(saveButton).toBeEnabled();
      fireEvent.click(saveButton);
      await waitFor(() => {
        expect(sentSaves.at(-1)).toEqual({ limitUsd: "200.00", model: id });
        expect(budgetInput).toHaveValue("");
        expect(select).toHaveValue(id);
      });
      assertNoSpendMoneyInDom(container);
    }
  });

  it("shows 409 model_unavailable and 400 budget_below_one_hold refusals on Save", async () => {
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === "/connected/iq/admin/stops") {
        return json(payload({ analysts: [analyst(7, "Ada Lovelace", "copilot-luna-xhigh")] }));
      }
      if (url === "/connected/iq/admin/budgets/7") {
        const body = bodyOf<{ limitUsd: string; model?: string }>(init);
        return body.model === "copilot-opus-high"
          ? json(
              { error: "model_unavailable", message: "The selected model is not available." },
              409,
            )
          : json(
              { error: "budget_below_one_hold", message: "The budget is below one hold." },
              400,
            );
      }
      return json({}, 404);
    });

    render(<IqAdmin />);
    const section = await screen.findByRole("region", { name: "Analysts" });
    expect(within(section).getByText("—")).toBeVisible();
    expect(within(section).getByText("0")).toBeVisible();
    const select = within(section).getByLabelText("Model for Ada Lovelace");
    const budgetInput = within(section).getByLabelText("Monthly budget for Ada Lovelace");
    const saveButton = within(section).getByRole("button", { name: "Save" });

    for (const [value, errMsg, expectedVal] of [
      ["200.00", "The selected model is not available.", "200.00"],
      ["5.73", "The budget is below one hold.", "5.73"],
    ] as const) {
      const model = value === "200.00" ? "copilot-opus-high" : "copilot-luna-xhigh";
      fireEvent.change(select, { target: { value: model } });
      fireEvent.change(budgetInput, { target: { value } });
      fireEvent.click(saveButton);
      expect(await screen.findByRole("alert")).toHaveTextContent(errMsg);
      expect(budgetInput).toHaveValue(expectedVal);
    }
  });

  it("R-10 saves settings cap and allowance and shows 400 invalid_settings refusal", async () => {
    let savedSettings = { cap: 20, allowance: 5 };
    const calls: { cap: number; allowance: number }[] = [];
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === "/connected/iq/admin/stops") return json(payload({ settings: savedSettings }));
      if (url === "/connected/iq/admin/settings") {
        const body = bodyOf<{ cap: number; allowance: number }>(init);
        calls.push(body);
        if (body.cap < 2 || body.allowance < 1) {
          return json(
            { error: "invalid_settings", message: "Enter valid cap and allowance integers." },
            400,
          );
        }
        savedSettings = body;
        return json({ ok: true });
      }
      return json({}, 404);
    });

    const { container } = render(<IqAdmin />);
    const section = await screen.findByRole("region", { name: "Settings" });
    const capInput = within(section).getByLabelText("Cap");
    const allowanceInput = within(section).getByLabelText("Allowance");
    const saveButton = within(section).getByRole("button", { name: "Save" });

    expect(capInput).toHaveValue(20);
    expect(allowanceInput).toHaveValue(5);

    for (const [c, a, msg] of [
      ["1", "0", "Enter valid cap and allowance integers."],
      ["4", "3", null],
    ] as const) {
      fireEvent.change(capInput, { target: { value: c } });
      fireEvent.change(allowanceInput, { target: { value: a } });
      fireEvent.click(saveButton);
      if (msg !== null) expect(await screen.findByRole("alert")).toHaveTextContent(msg);
    }
    await waitFor(() => {
      expect(calls).toEqual([
        { cap: 1, allowance: 0 },
        { cap: 4, allowance: 3 },
      ]);
      expect(capInput).toHaveValue(4);
      expect(allowanceInput).toHaveValue(3);
    });
    assertNoSpendMoneyInDom(container);
  });
});
