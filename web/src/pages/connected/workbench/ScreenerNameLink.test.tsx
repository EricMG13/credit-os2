import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ScreenerLens } from "./ScreenerLens";
import type { QueryRow, SortSpec } from "./workbenchTypes";

afterEach(cleanup);

const NAME = "Northbridge Holdings";
const FOLDER = "northbridge-2026-11-30-full";
const props = {
  sort: [{ field: "issuer.name", dir: "asc" }] satisfies SortSpec[],
  columns: null,
  onModeChange: () => {},
  onViewStateChange: () => {},
};
const draw = (rows: QueryRow[], mode: "issuers" | "instruments" = "issuers") => {
  const onIssuer = vi.fn();
  render(
    <ScreenerLens
      {...props}
      mode={mode}
      rows={rows}
      totalCount={rows.length}
      onIssuer={onIssuer}
    />,
  );
  return onIssuer;
};
const base: QueryRow = {
  key: "nb",
  issuerKey: "nb",
  name: NAME,
  runSector: "Industrials",
  runFolder: FOLDER,
};

it("AK-X3: the name links to the report and the click does not open the drawer", () => {
  const onIssuer = draw([base]);
  const link = screen.getByRole("link", { name: NAME });
  expect(link).toHaveAttribute("href", `/report/${FOLDER}`);
  fireEvent.click(link);
  expect(onIssuer).not.toHaveBeenCalled();
});

it("AK-X4: a click on the row's Sector cell opens the drawer for that issuer", () => {
  const onIssuer = draw([base]);
  fireEvent.click(screen.getByRole("cell", { name: "Industrials" }));
  expect(onIssuer).toHaveBeenCalledTimes(1);
  expect(onIssuer.mock.calls[0]?.[0]).toBe("nb");
});

it("AK-X5: the details button is reachable by name and opens the drawer", () => {
  const onIssuer = draw([base]);
  const button = screen.getByRole("button", { name: `Open details for ${NAME}` });
  fireEvent.click(button);
  expect(onIssuer).toHaveBeenCalledTimes(1);
  expect(onIssuer.mock.calls[0]?.[0]).toBe("nb");
});

it("AK-X6: with no report the name is text plus No report yet and the row still opens the drawer", () => {
  const onIssuer = draw([{ ...base, runFolder: undefined }]);
  expect(screen.queryByRole("link", { name: NAME })).toBeNull();
  const cell = screen.getByText(NAME).closest('[role="rowheader"]'); // D645
  expect(cell).not.toBeNull();
  expect(within(cell as HTMLElement).getByText("No report yet")).toBeVisible();
  fireEvent.click(screen.getByRole("cell", { name: "Industrials" }));
  expect(onIssuer).toHaveBeenCalledTimes(1);
});

it("AK-X8: in instruments mode two tranches of one issuer link to the same report", () => {
  draw(
    [
      { ...base, key: "nb-gbp", currency: "GBP" },
      { ...base, key: "nb-usd", currency: "USD" },
    ],
    "instruments",
  );
  const links = screen.getAllByRole("link", { name: NAME });
  expect(links.map((l) => l.getAttribute("href"))).toEqual([
    `/report/${FOLDER}`,
    `/report/${FOLDER}`,
  ]);
});

it("U14-S02: same-issuer instruments expose distinct loan identities without leaking row keys", () => {
  const maturity = "2031-11-15";
  const loanName = "SYN1 TL B 1L USD";
  const onIssuer = draw(
    [
      {
        ...base,
        key: "nb-internal-leg-a",
        currency: "USD",
        rv: { Maturity: maturity, "Loan Name": loanName, "Loan Type": null },
      },
      {
        ...base,
        key: "nb-internal-leg-b",
        currency: "USD",
        rv: { Maturity: maturity, "Loan Name": null, "Loan Type": "B" },
      },
    ],
    "instruments",
  );

  const grid = screen.getByRole("table", { name: "Screener table" });
  expect(grid).not.toHaveTextContent(/nb-internal-leg-[ab]/u);
  const visibleRows = within(grid).getAllByRole("row").slice(1);
  expect(visibleRows).toHaveLength(2);
  const namedRow = visibleRows.find((row) => row.textContent.includes(loanName));
  const fallbackRow = visibleRows.find((row) => row !== namedRow);
  if (!namedRow || !fallbackRow) throw new Error("Expected named and loan-type fallback rows");
  expect(within(namedRow).getByText(/SYN1 TL B 1L USD/u)).toBeVisible();
  expect(within(fallbackRow).getByText(/\bB\b/u)).toBeVisible();

  const named = within(namedRow).getByRole("checkbox", { name: /SYN1 TL B 1L USD/u });
  const fallback = within(fallbackRow).getByRole("checkbox", { name: /\bB\b/u });
  for (const row of [namedRow, fallbackRow]) {
    expect(within(row).getByRole("link", { name: NAME })).toHaveAttribute(
      "href",
      `/report/${FOLDER}`,
    );
    expect(within(row).queryByRole("checkbox", { name: /nb-internal-leg-[ab]/u })).toBeNull();
  }

  named.focus();
  fireEvent.click(named);
  expect(named).toHaveFocus();
  expect(named).toBeChecked();
  expect(fallback).not.toBeChecked();
  expect(screen.getByRole("region", { name: "Selection actions" })).toHaveTextContent("1 selected");
  expect(onIssuer).not.toHaveBeenCalled();

  const details = within(fallbackRow).getByRole("button", { name: /^Open details for\b/u });
  fireEvent.click(details);
  expect(onIssuer).toHaveBeenCalledExactlyOnceWith("nb", { target: details });
  expect(named).toBeChecked();
  expect(fallback).not.toBeChecked();
});

it("AK-L2: a row click with text selected does not open the drawer", () => {
  const onIssuer = draw([base]);
  const sel = vi.spyOn(window, "getSelection").mockReturnValue({
    toString: () => "Industrials",
  } as unknown as Selection);
  fireEvent.click(screen.getByRole("cell", { name: "Industrials" }));
  sel.mockRestore();
  expect(onIssuer).not.toHaveBeenCalled();
});

it("leaves an instrument selectable when it lacks an issuer target", () => {
  const onIssuer = draw(
    [{ key: "no-issuer-leg", name: NAME, runSector: "Industrials", assetClass: "Loan" }],
    "instruments",
  );
  const grid = screen.getByRole("table", { name: "Screener table" });
  const row = within(grid).getByRole("row", { name: /Select Northbridge Holdings · Loan/u });
  expect(row).not.toHaveAttribute("aria-current");
  expect(within(row).queryByRole("button", { name: /^Open details for\b/u })).toBeNull();

  fireEvent.click(within(row).getByRole("cell", { name: "Industrials" }));
  const box = within(row).getByRole("checkbox", { name: "Select Northbridge Holdings · Loan" });
  fireEvent.click(box);
  expect(box).toBeChecked();
  expect(screen.getByRole("button", { name: "Inspect first" })).toBeDisabled();
  expect(onIssuer).not.toHaveBeenCalled();
});
