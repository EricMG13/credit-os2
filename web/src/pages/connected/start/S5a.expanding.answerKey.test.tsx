import { readFileSync } from "node:fs";
import { URL } from "node:url";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import { fillInputs, plan, review, testingFetch } from "../ConnectedApp.support";
import { MarketFileSettings } from "../MarketFileSettings";
import { status } from "../MarketFileSettings.support";
import { setUpConnectedPage, toContext, toPurpose } from "./connectedTesting";
import { openHolders } from "./fields";
import { RowEditor } from "./RowEditor";
import { emptyRow } from "./rows";

setUpConnectedPage();

function disclosure(name: RegExp) {
  const button = screen.queryByRole("button", { name });
  if (!button) throw new Error("Missing disclosure button " + String(name));
  return button;
}

function checkState(button: HTMLElement, open: boolean) {
  expect(button.tagName).toBe("BUTTON");
  expect(button).toHaveAttribute("type", "button");
  const id = button.getAttribute("aria-controls");
  const panel = id ? document.getElementById(id) : null;
  if (!panel) throw new Error("Missing controlled panel for " + button.textContent);
  expect(button).toHaveAttribute("aria-expanded", String(open));
  if (open) expect(panel).not.toHaveAttribute("hidden");
  else expect(panel).toHaveAttribute("hidden", "until-found");
  return panel;
}

async function start() {
  const fetch = testingFetch();
  render(<ConnectedApp path="/start" mode="synthetic" />);
  await fillInputs();
  await toPurpose();
  await toContext();
  return fetch;
}

describe("S5a disclosure contracts", { timeout: 30_000 }, () => {
  it.each([
    "../MarketFileSettings.tsx",
    "./ReviewSheet.tsx",
    "./ContextStep.tsx",
    "./RowEditor.tsx",
    "./DocumentsStep.tsx",
    "./fields.tsx",
  ])("retires native disclosures and the motion exemption in %s", (file) => {
    const source = readFileSync(new URL(file, import.meta.url), "utf8");
    const native = source.match(/<details\b|\.closest\(["']details["']\)|\bmotion-none\b/u);
    expect(native?.[0]).toBeUndefined();
  });

  it("retains and sends all ten temperature band values when saved closed", async () => {
    const initial = status();
    const fetch = vi.fn<typeof globalThis.fetch>((url, init) => {
      expect(url).toBe("/connected/admin/market");
      if (init?.method === "POST") {
        if (typeof init.body !== "string") throw new Error("Market settings POST must send JSON");
        return Promise.resolve(
          Response.json({
            ...initial,
            options: JSON.parse(init.body) as typeof initial.options,
          }),
        );
      }
      return Promise.resolve(Response.json(initial));
    });
    vi.stubGlobal("fetch", fetch);
    render(<MarketFileSettings />);
    await screen.findByText("Credit temperature bands", { exact: true });
    const trigger = disclosure(/^Credit temperature bands$/u);
    const panel = checkState(trigger, false);
    const inputs = Array.from(panel.querySelectorAll<HTMLInputElement>('input[type="number"]'));
    expect(inputs.map((input) => input.valueAsNumber)).toEqual([
      5.5, 7, 2.5, 2, 5, 0, 1.5, 1, 15, 5,
    ]);
    expect(inputs.every((input) => input.required)).toBe(true);
    expect(within(panel).queryAllByRole("spinbutton")).toHaveLength(0);

    fireEvent.click(trigger);
    checkState(trigger, true);
    fireEvent.change(
      within(panel).getByRole("spinbutton", { name: "Gross or net leverage (x) hot" }),
      {
        target: { value: "7.25" },
      },
    );
    fireEvent.click(trigger);
    checkState(trigger, false);
    expect(inputs[1]).toHaveValue(7.25);
    expect(inputs.every((input) => panel.contains(input))).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    await screen.findByText("Market file settings saved.");
    const posts = fetch.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts).toHaveLength(1);
    expect(posts[0]?.[0]).toBe("/connected/admin/market");
    const body = posts[0]?.[1]?.body;
    if (typeof body !== "string") throw new Error("Missing market settings JSON");
    expect(JSON.parse(body)).toEqual({
      path: "/desk/rv-book.xlsx",
      interval_minutes: 60,
      enabled: true,
      bands: {
        leverage: [5.5, 7.25],
        cover: [2.5, 2],
        fcf_debt: [5, 0],
        liquidity: [1.5, 1],
        covenant_headroom: [15, 5],
      },
    });
  });

  it("keeps real headings, opens one context section at a time, and retains textarea edits", async () => {
    await start();
    for (const name of ["For the research", "Dates and periods", "Issuer details"]) {
      expect(
        screen.getByRole("heading", { level: 3, name, exact: true }).closest("button"),
      ).toBeNull();
    }
    const issuer = disclosure(/^Issuer details\b/u);
    const dates = disclosure(/^Dates and periods\b/u);
    const panel = checkState(issuer, false);
    const sponsors = within(panel).getByLabelText("Sponsors");
    expect(sponsors.tagName).toBe("TEXTAREA");
    fireEvent.click(issuer);
    checkState(issuer, true);
    fireEvent.change(sponsors, { target: { value: "Westfield Capital\nCedar Partners" } });

    fireEvent.click(dates);
    checkState(issuer, false);
    checkState(dates, true);
    expect(panel).toContainElement(sponsors);
    fireEvent.click(issuer);
    checkState(dates, false);
    checkState(issuer, true);
    expect(within(panel).getByRole("textbox", { name: "Sponsors" })).toBe(sponsors);
    expect(sponsors).toHaveValue("Westfield Capital\nCedar Partners");
  });

  it("reveals and focuses an invalid row through both closed panels and protects the second click", async () => {
    const fetch = await start();
    const outer = disclosure(/^Ratings, quotes and facilities\b/u);
    fireEvent.click(outer);
    const outerPanel = checkState(outer, true);
    fireEvent.click(screen.getByRole("button", { name: "Add facility" }));
    const row = disclosure(/^Facility 1\b/u);
    const rowPanel = checkState(row, true);
    const maturity = within(rowPanel).getByLabelText<HTMLInputElement>("Maturity");
    fireEvent.click(row);
    checkState(row, false);
    fireEvent.click(outer);
    checkState(outer, false);
    expect(maturity).not.toBeVisible();

    // This row has no page-authored message for native invalid events. Exercise form validation.
    const hiddenAtFocus: (string | null)[][] = [];
    maturity.addEventListener(
      "focus",
      () => {
        hiddenAtFocus.push([outerPanel, rowPanel].map((panel) => panel.getAttribute("hidden")));
      },
      { once: true },
    );
    maturity.setCustomValidity("Enter a valid maturity date.");
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    checkState(outer, true);
    checkState(row, true);
    expect(maturity).toBeVisible();
    await waitFor(() => expect(maturity).toHaveFocus());
    expect(hiddenAtFocus).toEqual([[null, null]]);
    for (const trigger of [row, outer]) {
      expect(fireEvent.mouseDown(trigger, { detail: 2 })).toBe(false);
      expect(fireEvent.click(trigger, { detail: 2 })).toBe(false);
      checkState(trigger, true);
    }
    expect(maturity).toHaveFocus();
    expect(fetch.mock.calls.some(([url]) => url.endsWith("/summary"))).toBe(false);

    fireEvent.click(row);
    checkState(row, false);
    act(() => {
      openHolders(maturity);
    });
    checkState(row, true);
    checkState(outer, true);
  });

  it("returns a missing comparison portfolio name to its closed Documents disclosure", async () => {
    const fetch = testingFetch();
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await fillInputs();
    const optional = disclosure(/^Optional portfolios\b/u);
    fireEvent.click(optional);
    fireEvent.change(
      within(checkState(optional, true)).getByLabelText("Comparison portfolio files"),
      {
        target: {
          files: [
            new File(["Borrower,Par\nNorthbridge,100"], "holdings.csv", { type: "text/csv" }),
          ],
        },
      },
    );
    fireEvent.click(optional);
    checkState(optional, false);
    await toPurpose();
    await toContext();
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByText("Give the comparison portfolio a name.")).toHaveRole("alert");
    const panel = checkState(disclosure(/^Optional portfolios\b/u), true);
    const name = within(panel).getByRole("textbox", { name: "Portfolio name" });
    await waitFor(() => expect(name).toHaveFocus());
    expect(name).toHaveAttribute("aria-invalid", "true");
    expect(fetch.mock.calls.some(([url]) => url.endsWith("/summary"))).toBe(false);
  });

  it("keeps each row's disclosure and values keyed when an earlier sibling is removed", () => {
    const [first, second, third] = ["Term A", "Term B", "Term C"].map((facility_id) => ({
      ...emptyRow("deal_terms"),
      facility_id,
    })) as [{ facility_id: string }, { facility_id: string }, { facility_id: string }];
    const onChange = vi.fn();
    const editor = (rows: (typeof first)[]) => (
      <RowEditor kind="deal_terms" rows={rows} onChange={onChange} primary />
    );
    const { rerender } = render(editor([first, second, third]));
    const target = disclosure(/^Facility 3\b/u);
    fireEvent.click(target);
    const panel = checkState(target, true);
    fireEvent.click(screen.getByRole("button", { name: "Remove Facility 1" }));
    expect(onChange).toHaveBeenCalledWith([second, third]);
    rerender(editor([second, third]));
    expect(checkState(disclosure(/^Facility 2\b/u), true)).toBe(panel);
    expect(within(panel).getByRole("textbox", { name: "Facility ID" })).toHaveValue("Term C");
    checkState(disclosure(/^Facility 1\b/u), false);
  });

  it("opens passive limits at full width and keeps the complete Submit inputs mounted", async () => {
    testingFetch({
      ...plan,
      items: [
        {
          id: "run:workbook-none",
          scope: "run",
          outcome: "information",
          reason: "No portfolio workbook was chosen.",
        },
      ],
    });
    render(<ConnectedApp path="/start" mode="synthetic" />);
    await review();
    await screen.findByText("Everything Submit sends", { exact: true });
    const limits = disclosure(/^No action needed \(1\)$/u);
    const limitPanel = checkState(limits, false);
    fireEvent.click(limits);
    checkState(limits, true);
    const fullWidth = limits.closest(
      '[class~="expanded:basis-full"], [class~="data-[expanded]:basis-full"]',
    );
    expect(fullWidth).toHaveAttribute("data-expanded");
    expect(fullWidth).toContainElement(limitPanel);
    expect(within(limitPanel).getByText("No portfolio workbook was chosen.")).toBeVisible();

    const inputs = disclosure(/^Everything Submit sends\b/u);
    const inputPanel = checkState(inputs, false);
    expect(inputs).toHaveTextContent(/\d+ groups of inputs/u);
    expect(within(inputPanel).queryByRole("region", { name: "What will run" })).toBeNull();
    fireEvent.click(inputs);
    checkState(inputs, true);
    const whatWillRun = within(inputPanel).getByRole("region", { name: "What will run" });
    expect(whatWillRun).toBeVisible();
    fireEvent.click(inputs);
    expect(checkState(inputs, false)).toContainElement(whatWillRun);
    expect(whatWillRun).not.toBeVisible();
  });
});
